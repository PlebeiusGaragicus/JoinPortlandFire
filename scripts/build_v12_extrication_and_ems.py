"""
V12-B2 HOLMATRO PENTHEON SPREADER-CUTTER & STRYKER POWER-PRO XT STRETCHER (Blender 5.3 BMesh + NumPy)

Run:
  /Applications/Blender.app/Contents/MacOS/Blender --background --python-exit-code 1 \
      --python scripts/build_v12_extrication_and_ems.py            (other folder:  -- --out /some/dir)

Writes ONLY:
  godot_sim/assets_v4/v12_holmatro_spreader.glb   Body (origin in the rear grip), JawL, JawR (origins on the hinge pins)
  godot_sim/assets_v4/v12_stryker_stretcher.glb   Stretcher

Conventions (Godot space, metres, min Y = 0.000)
  * Spreader: jaws point to -Z, +Y up. Open with JawL.rotation.y = +a, JawR.rotation.y = -a (a up to 0.62 rad).
  * Stretcher: length along Z, head end +Z, mattress top at Y = MATTRESS_Y, casters on Y = 0.
  * Each GLB uses one material with one 1024 px atlas (albedo, normal, ORM, emission), so every mesh is one draw call.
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
from mathutils import Vector

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_v8_pfr_gear as g8  # noqa: E402
from build_v8_pfr_gear import FONT_BLACK, FONT_SANS, G2B, PI, R, T, raster_text, smooth_path  # noqa: E402

OUT = g8.OUT_GLB
if "--out" in sys.argv:
    OUT = Path(sys.argv[sys.argv.index("--out") + 1])
TMP = Path(tempfile.mkdtemp(prefix="v12b2_", dir="/tmp"))

ATLAS = 1024
CELL = 256                 # 4 columns x 2 rows of surface tiles in the top half, decals in the bottom half
GUTTER = 10
TILE_M = 0.22              # metres covered by one surface tile
MIN_PEAK = 180             # an embedded PNG darker than this came out black


# =============================================================================
# ATLAS
# =============================================================================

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


def surface(rgb, rough, metal, kind, seed=1, emit=0.0):
    """One 256 px tile: (albedo, height, roughness, metallic, emission). rgb is display-space."""
    n = CELL
    y, x = np.mgrid[0:n, 0:n]
    g = np.random.default_rng(seed).random((n, n))
    big = 0.6 * noise(n, 5, seed) + 0.4 * noise(n, 17, seed + 1)
    tone, h, ro = 1.0 + 0.10 * (big - 0.5), 0.1 * big, rough + 0.14 * (big - 0.5)
    if kind == "paint":                                     # orange peel and a few fine scratches
        h = 0.10 * noise(n, 64, seed + 2)
        s = noise(n, 40, seed + 3) > 0.93
        tone = tone + 0.10 * s
        ro = ro + 0.12 * s
    elif kind == "composite":                               # moulded, fine stipple
        h = 0.35 * noise(n, 120, seed + 2)
        tone = tone + 0.05 * (g - 0.5)
    elif kind == "forged":                                  # machining streaks over hammered scale
        streak = np.repeat(np.random.default_rng(seed + 4).random((n, 1)), n, 1)
        h = 0.14 * streak + 0.5 * noise(n, 26, seed + 2)
        tone = tone + 0.06 * (streak - 0.5) + 0.10 * (noise(n, 26, seed + 2) - 0.5)
        ro = ro + 0.10 * (streak - 0.5)
    elif kind == "knurl":
        h = 0.5 * (np.sin(2 * PI * (x + y) / 16) * np.sin(2 * PI * (x - y) / 16)) + 0.5
        tone = tone * (0.80 + 0.28 * h)
    elif kind == "web":                                     # seat-belt weave with stitched edges
        a, b = np.sin(2 * PI * (x + y) / 16), np.sin(2 * PI * (x - y) / 16)
        h = 0.5 + 0.5 * np.maximum(a, b)
        tone = tone * (0.80 + 0.22 * h)
    elif kind == "vinyl":                                   # leather-grain cover
        c = noise(n, 46, seed + 2)
        h = 0.55 * np.clip(np.abs(c - 0.5) * 5, 0, 1)
        tone = tone * (0.90 + 0.12 * h)
    alb = np.clip(np.array(rgb)[None, None] * tone[..., None], 0, 1)
    em = np.repeat((np.full((n, n), emit))[..., None], 3, 2) * np.array(rgb)
    return alb, h, np.clip(ro, 0.04, 1), np.full((n, n), metal), em


def decal(w, h, base, draw, rough, metal=0.0):
    """Rasterised at 2x then reduced. draw(img) paints into an (H, W, 3) array and returns an emission mask or None."""
    big = np.ones((h * 2, w * 2, 3)) * np.array(base)
    glow = draw(big)
    img = g8.downsample(big, 2)
    em = g8.downsample(big * glow[..., None], 2) if glow is not None else np.zeros_like(img)
    return img, np.zeros((h, w)), np.full((h, w), rough), np.full((h, w), metal), em


def put(img, s, cx, cy, font, col, width=None, height=None):
    img[raster_text(img.shape[:2], s, cx, cy, font, width=width, height=height)] = col


WHITE, BLACK = (0.96, 0.97, 0.95), (0.045, 0.047, 0.05)
GREEN = (0.36, 0.80, 0.10)
YELLOW = (0.98, 0.80, 0.05)


def decal_holmatro(img):
    H, W, _ = img.shape
    y, x = np.mgrid[0:H, 0:W]
    img[y > H * 0.60] = BLACK
    img[np.abs(y - H * 0.60) < H * 0.016] = WHITE
    put(img, "HOLMATRO", W * 0.50, H * 0.31, FONT_BLACK, BLACK, width=W * 0.90, height=H * 0.44)
    put(img, "PF&R E9", W * 0.32, H * 0.80, FONT_BLACK, WHITE, width=W * 0.52, height=H * 0.24)
    put(img, "PENTHEON", W * 0.80, H * 0.80, FONT_SANS, GREEN, width=W * 0.30, height=H * 0.13)


def decal_battery(img):
    H, W, _ = img.shape
    y, x = np.mgrid[0:H, 0:W]
    glow = np.zeros((H, W))
    put(img, "Li-Ion 28V", W * 0.5, H * 0.26, FONT_SANS, WHITE, width=W * 0.80, height=H * 0.26)
    for k in range(4):
        m = (np.abs(x - W * (0.23 + 0.18 * k)) < W * 0.065) & (np.abs(y - H * 0.68) < H * 0.11)
        img[m] = (0.20, 1.0, 0.30)
        glow[m] = 0.55
    return glow


def decal_stryker(img):
    H, W, _ = img.shape
    y, x = np.mgrid[0:H, 0:W]
    img[(x > W * 0.60)] = BLACK
    put(img, "stryker", W * 0.30, H * 0.50, FONT_BLACK, BLACK, width=W * 0.50, height=H * 0.74)
    put(img, "Power-PRO XT", W * 0.80, H * 0.50, FONT_SANS, YELLOW, width=W * 0.34, height=H * 0.52)


def decal_amr(img):
    H, W, _ = img.shape
    y, x = np.mgrid[0:H, 0:W]
    img[np.abs(y - H / 2) > H * 0.44] = (0.80, 0.06, 0.06)
    put(img, "AMR MEDIC 309", W * 0.5, H * 0.5, FONT_BLACK, (0.05, 0.14, 0.42), width=W * 0.88, height=H * 0.60)


def decal_panel(img):
    """Foot-end control pad: raise, lower, battery bar."""
    H, W, _ = img.shape
    y, x = np.mgrid[0:H, 0:W]
    glow = np.zeros((H, W))
    for cx, up, col in ((0.18, True, (0.15, 0.95, 0.30)), (0.42, False, (1.0, 0.62, 0.08))):
        u = (y / H - 0.5) * (1 if up else -1)
        m = (np.abs(u) < 0.26) & (np.abs(x - W * cx) < (u + 0.26) * H * 0.62)
        img[m] = col
        glow[m] = 0.95
    for k in range(4):
        m = (np.abs(x - W * (0.64 + 0.09 * k)) < W * 0.032) & (np.abs(y - H * 0.5) < H * 0.24)
        img[m] = (0.20, 1.0, 0.30)
        glow[m] = 0.9
    return glow


# key -> ((column, row), surface arguments)
SPREADER_TILES = {
    "green":   ((0, 0), (GREEN, 0.34, 0.0, "composite", 3)),
    "black":   ((1, 0), ((0.085, 0.088, 0.094), 0.62, 0.0, "composite", 5)),
    "forged":  ((2, 0), ((0.63, 0.64, 0.66), 0.36, 0.92, "forged", 7)),
    "chrome":  ((3, 0), ((0.86, 0.87, 0.89), 0.12, 1.0, "paint", 9)),
    "rubber":  ((0, 1), ((0.10, 0.10, 0.105), 0.85, 0.0, "knurl", 11)),
    "gunmetal": ((1, 1), ((0.27, 0.28, 0.30), 0.40, 0.85, "forged", 13)),
    "led":     ((2, 1), ((0.95, 0.98, 1.0), 0.20, 0.0, "plain", 15, 1.0)),
    "red":     ((3, 1), ((0.80, 0.07, 0.05), 0.42, 0.0, "composite", 17)),
}
# key -> ((x, y, w, h) in pixels from the top left, base colour, painter, roughness)
SPREADER_DECALS = {
    "d_side": ((0, 512, 768, 288), GREEN, decal_holmatro, 0.30),
    "d_batt": ((768, 512, 256, 128), BLACK, decal_battery, 0.40),
}
STRETCHER_TILES = {
    "yellow":  ((0, 0), (YELLOW, 0.33, 0.0, "paint", 23)),
    "black":   ((1, 0), ((0.085, 0.088, 0.094), 0.58, 0.0, "composite", 25)),
    "vinyl":   ((2, 0), ((0.15, 0.18, 0.26), 0.56, 0.0, "vinyl", 27)),
    "chrome":  ((3, 0), ((0.84, 0.85, 0.87), 0.16, 1.0, "paint", 29)),
    "strap_red": ((0, 1), ((0.84, 0.06, 0.06), 0.74, 0.0, "web", 31)),
    "strap_yellow": ((1, 1), ((0.98, 0.80, 0.06), 0.74, 0.0, "web", 33)),
    "rubber":  ((2, 1), ((0.12, 0.12, 0.125), 0.84, 0.0, "composite", 35)),
    "aluminum": ((3, 1), ((0.66, 0.67, 0.69), 0.38, 0.9, "forged", 37)),
}
STRETCHER_DECALS = {
    "d_side": ((0, 512, 1024, 112), YELLOW, decal_stryker, 0.32),
    "d_amr":  ((0, 640, 512, 96), WHITE, decal_amr, 0.35),
    "d_panel": ((512, 640, 256, 96), BLACK, decal_panel, 0.35),
}


def build_atlas(stem, tiles, decals):
    """Composes the atlas. Returns {suffix: image} with every image written to disk, reloaded, then packed."""
    n = ATLAS
    alb, height = np.full((n, n, 3), 0.5), np.zeros((n, n))
    rough, metal, emit = np.full((n, n), 0.5), np.zeros((n, n)), np.zeros((n, n, 3))

    def paste(x, y, parts):
        h, w = parts[1].shape
        for dst, src in zip((alb, height, rough, metal, emit), parts):
            dst[y:y + h, x:x + w] = src
    for (cx, cy), args in tiles.values():
        paste(cx * CELL, cy * CELL, surface(*args))
    for (x, y, w, h), base, draw, ro in decals.values():
        paste(x, y, decal(w, h, base, draw, ro))

    dx = (np.roll(height, -1, 1) - np.roll(height, 1, 1)) * 0.42
    dy = (np.roll(height, -1, 0) - np.roll(height, 1, 0)) * 0.42
    nrm = np.dstack([-dx, dy, np.ones_like(height)])        # row 0 is the top, so +dy is OpenGL green-up
    nrm = nrm / np.linalg.norm(nrm, axis=2, keepdims=True) * 0.5 + 0.5
    blur = sum(np.roll(height, s, a) for a in (0, 1) for s in (-3, 3)) / 4
    ao = np.clip(1.0 - 0.7 * np.clip(blur - height, 0, 1), 0, 1)
    maps = {"albedo": alb, "normal": nrm, "orm": np.dstack([ao, rough, metal]), "emission": emit}
    return {k: packed_image(f"{stem}_{k}", v, k in ("normal", "orm")) for k, v in maps.items()}


def packed_image(name, rgb, data):
    """Blender 5.3 embeds a black PNG when a generated image is packed straight after foreach_set, so go through disk."""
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
    if data:
        img.colorspace_settings.name = "Non-Color"
    img.pack()
    return img


def atlas_material(stem, images, emit_strength):
    m = bpy.data.materials.new(stem)
    m.use_backface_culling = True
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out, b = nt.nodes.new("ShaderNodeOutputMaterial"), nt.nodes.new("ShaderNodeBsdfPrincipled")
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
    nt.links.new(tex("emission"), b.inputs["Emission Color"])
    b.inputs["Emission Strength"].default_value = emit_strength
    grp = bpy.data.node_groups.new("glTF Material Output", "ShaderNodeTree")     # the exporter reads occlusion from here
    grp.interface.new_socket("Occlusion", in_out="INPUT", socket_type="NodeSocketFloat")
    g = nt.nodes.new("ShaderNodeGroup")
    g.node_tree = grp
    nt.links.new(sep.outputs["Red"], g.inputs["Occlusion"])
    return m


def atlas_uvs(b, tiles, decals):
    """Moves every face into its atlas cell. Surface tiles get box-projected UVs, decals keep the UVs they were built with."""
    for f in b.bm.faces:
        key = b.mats[f.material_index]
        if key in decals:
            x, y, w, h = decals[key][0]
            for lp in f.loops:
                u, v = lp[b.uv].uv
                lp[b.uv].uv = ((x + 1.5 + u * (w - 3)) / ATLAS, 1 - (y + h - 1.5 - v * (h - 3)) / ATLAS)
            continue
        cx, cy = tiles[key][0]
        ax = max(range(3), key=lambda i: abs(f.normal[i]))
        iu, iv = ((1, 2), (0, 2), (0, 1))[ax]
        q = np.array([(lp.vert.co[iu], lp.vert.co[iv]) for lp in f.loops]) / TILE_M
        lo = q.min(0)
        q = q - np.floor(lo)
        over = q.max(0) > 1.0
        q = np.where(over, q - q.min(0), q)
        q = q / max(1.0, q.max())
        span = CELL - 2 * GUTTER
        for lp, (u, v) in zip(f.loops, q):
            lp[b.uv].uv = ((cx * CELL + GUTTER + u * span) / ATLAS, 1 - (cy * CELL + GUTTER + (1 - v) * span) / ATLAS)


class LeanBuilder(g8.Builder):
    """Same shapes on a game budget: single-chamfer boxes, and round parts with `detail` times the segments asked for."""
    def __init__(self, name, detail):
        super().__init__(name)
        self.detail = detail

    def _segs(self, n):
        return max(6, 2 * round(n * self.detail / 2))

    def box(self, c, s, mat, rot=None, bevel=0.002, uv_scale=1.0):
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
        with self.at(T(*c) @ (rot or R())):
            self._merge(tmp, mat, uv_scale)

    def sweep(self, path, rx, mat, **kw):
        kw["segs"] = self._segs(kw.get("segs", 12))
        return super().sweep(path, rx, mat, **kw)

    def lathe(self, profile, origin, axis, mat, segs=20, **kw):
        return super().lathe(profile, origin, axis, mat, segs=segs if "rfn" in kw else self._segs(segs), **kw)


# =============================================================================
# HOLMATRO PENTHEON SPREADER-CUTTER
# =============================================================================

AX_Y = 0.150                            # tool centreline
GRIP = (0.0, AX_Y + 0.020, 0.300)
HINGE_X, HINGE_Z = 0.034, -0.205


def rrect(w, h, r, n=5):
    out = []
    for cx, cy, a0 in ((1, 1, 0), (-1, 1, 90), (-1, -1, 180), (1, -1, 270)):
        for k in range(n + 1):
            a = math.radians(a0 + 90 * k / n)
            out.append((cx * (w / 2 - r) + r * math.cos(a), cy * (h / 2 - r) + r * math.sin(a)))
    return out


def loft_z(b, secs, mat, n=5):
    """secs: (z, centre y, width, height, corner radius)."""
    b.rings([[(x, cy + y, z) for x, y in rrect(w, h, r, n)] for z, cy, w, h, r in secs], mat)


def bolt(b, p, axis, r, mat="chrome"):
    b.lathe([(r, 0.0), (r, r * 0.55), (r * 0.80, r * 0.80)], p, axis, mat, segs=10)


def emit_spreader_body(b):
    c = AX_Y
    # Hydraulic cylinder housing in bright green, black motor section behind it
    loft_z(b, [(-0.100, c, 0.128, 0.128, 0.050), (-0.088, c, 0.146, 0.146, 0.052), (0.000, c, 0.154, 0.150, 0.046),
               (0.120, c, 0.152, 0.150, 0.040), (0.138, c, 0.142, 0.140, 0.040)], "green", 6)
    loft_z(b, [(0.130, c, 0.134, 0.134, 0.040), (0.140, c, 0.146, 0.142, 0.040), (0.196, c, 0.138, 0.136, 0.036), (0.212, c, 0.118, 0.118, 0.034)], "black", 6)
    for z in (-0.078, 0.118):                                                      # shut lines
        loft_z(b, [(z - 0.003, c, 0.1575, 0.1540, 0.046), (z + 0.003, c, 0.1575, 0.1540, 0.046)], "black", 6)
    for s in (-1, 1):
        for k in range(6):                                                         # motor cooling fins
            b.box((s * 0.0705, c, 0.150 + 0.0085 * k), (0.008, 0.078, 0.0042), "gunmetal", bevel=0.0012)
        for z in (-0.082, 0.124):
            for y in (-0.048, 0.048):
                bolt(b, (s * 0.0730, c + y, z), (s, 0, 0), 0.0058)
        x = s * 0.0782
        b.patch([[(x, c - 0.028, s * 0.070 + 0.042), (x, c - 0.028, -s * 0.070 + 0.042)],
                 [(x, c + 0.025, s * 0.070 + 0.042), (x, c + 0.025, -s * 0.070 + 0.042)]],
                "d_side", [[(0, 0), (1, 0)], [(0, 1), (1, 1)]], (s, 0, 0))

    # Steel yoke: front flange, two cheek plates around the jaw roots, hinge pins
    b.lathe([(0.056, 0.0), (0.066, 0.006), (0.066, 0.022), (0.050, 0.034)], (0, c, -0.098), (0, 0, -1), "gunmetal", segs=32)
    poly = [(-0.060, 0.0), (0.060, 0.0), (0.072, 0.050), (0.070, 0.088), (0.046, 0.112), (-0.046, 0.112), (-0.070, 0.088), (-0.072, 0.050)]
    for y0, y1 in ((-0.041, -0.024), (0.024, 0.041)):
        with b.at(T(0, c, -0.122) @ R(-90, 0, 0)):
            b.prism(poly, y0, y1, "gunmetal", bevel=0.003)
    for s in (-1, 1):
        b.lathe([(0.0, -0.050), (0.013, -0.050), (0.015, -0.046), (0.015, 0.046), (0.013, 0.050), (0.0, 0.050)],
                (s * HINGE_X, c, HINGE_Z), (0, 1, 0), "chrome", segs=20)
        for e in (-1, 1):
            b.lathe([(0.021, 0.0), (0.021, 0.006), (0.016, 0.009)], (s * HINGE_X, c + e * 0.040, HINGE_Z), (0, e, 0), "forged", segs=6)
    b.lathe([(0.018, 0.0), (0.018, 0.050), (0.014, 0.054)], (0, c, -0.120), (0, 0, -1), "chrome", segs=20)   # piston rod

    # LED work-light ring: dark bezel with twelve lenses
    b.lathe([(0.066, 0.0), (0.083, 0.002), (0.085, 0.014), (0.080, 0.022), (0.066, 0.022)], (0, c, -0.084), (0, 0, -1), "black", segs=40)
    for k in range(12):
        a = 2 * PI * (k + 0.5) / 12
        b.lathe([(0.0066, 0.0), (0.0066, 0.0022), (0.0040, 0.0040)], (0.0745 * math.cos(a), c + 0.0745 * math.sin(a), -0.1055), (0, 0, -1), "led", segs=10)

    # Wrap-around carrying handle: a hoop that stands off both sides and the top
    hoop = smooth_path([(-0.078, c - 0.040, -0.052), (-0.112, c - 0.022, -0.054), (-0.126, c + 0.030, -0.050), (-0.108, c + 0.098, -0.036), (-0.050, c + 0.136, -0.026),
                        (0.050, c + 0.136, -0.026), (0.108, c + 0.098, -0.036), (0.126, c + 0.030, -0.050), (0.112, c - 0.022, -0.054), (0.078, c - 0.040, -0.052)], 6)
    b.sweep(hoop, 0.0125, "black", segs=12)
    n = len(hoop)
    b.sweep(hoop[n // 2 - 9:n // 2 + 10], 0.0160, "rubber", segs=14)
    for s in (-1, 1):
        b.box((s * 0.080, c - 0.040, -0.050), (0.020, 0.044, 0.036), "black", bevel=0.006)
        b.box((s * 0.118, c + 0.048, -0.046), (0.020, 0.030, 0.006), "green", rot=R(0, 0, s * 20), bevel=0.002)

    # Rear D-handle with dead-man twist control
    d = smooth_path([(0, c + 0.050, 0.200), (0, c + 0.072, 0.246), (0, c + 0.070, 0.300), (0, c + 0.050, 0.366), (0, c - 0.004, 0.388),
                     (0, c - 0.050, 0.366), (0, c - 0.060, 0.300), (0, c - 0.052, 0.200)], 6)
    b.sweep(d, 0.0150, "black", segs=12)
    b.sweep(d[7:19], 0.0185, "rubber", segs=14)
    b.lathe([(0.030, 0.0), (0.034, 0.004), (0.034, 0.024), (0.028, 0.030)], (0, c + 0.064, 0.214), (0, 0.30, 1), "red", segs=24,
            rfn=lambda q: 1.0 + 0.07 * math.cos(8 * q))
    b.box((0, c + 0.046, 0.292), (0.014, 0.022, 0.034), "green", rot=R(-14, 0, 0), bevel=0.004)

    # Battery pack slung under the rear handle, with latch and charge window
    loft_z(b, [(0.208, c - 0.050, 0.086, 0.076, 0.012), (0.214, c - 0.050, 0.094, 0.084, 0.014), (0.338, c - 0.050, 0.094, 0.084, 0.014), (0.346, c - 0.050, 0.086, 0.076, 0.012)], "black")
    loft_z(b, [(0.226, c - 0.050, 0.098, 0.088, 0.014), (0.238, c - 0.050, 0.098, 0.088, 0.014)], "green")
    b.box((0, c - 0.006, 0.330), (0.040, 0.012, 0.024), "red", bevel=0.003)
    for s in (-1, 1):
        x = s * 0.0476
        b.patch([[(x, c - 0.072, 0.288 + s * 0.040), (x, c - 0.072, 0.288 - s * 0.040)], [(x, c - 0.030, 0.288 + s * 0.040), (x, c - 0.030, 0.288 - s * 0.040)]],
                "d_batt", [[(0, 0), (1, 0)], [(0, 1), (1, 1)]], (s, 0, 0))
        for k in range(4):
            b.box((s * 0.0475, c - 0.086, 0.262 + 0.018 * k), (0.004, 0.010, 0.010), "gunmetal", bevel=0.001)

    # Feet so the tool stands level on the ground
    for z in (-0.050, 0.100):
        b.box((0, c - 0.087, z), (0.110, 0.026, 0.026), "rubber", bevel=0.006)


def emit_jaw(s):
    """One forged spreader arm. s = -1 left, +1 right. Shape is laid out as (outward, forward) from the hinge pin."""
    def emit(b):
        inner = -HINGE_X + 0.0022                                                  # clearance to the other arm when shut
        outer = [(0.030, -0.016), (0.040, 0.010), (0.052, 0.060), (0.056, 0.120), (0.046, 0.200), (0.026, 0.280), (0.000, 0.345), (-0.018, 0.372)]
        edge = [(inner, 0.376)]
        teeth, z0, z1 = 20, 0.366, 0.190
        for k in range(teeth):                                                     # serrated gripping edge
            z = z0 + (z1 - z0) * k / teeth
            dz = (z1 - z0) / teeth
            edge += [(inner + 0.0042, z + dz * 0.5), (inner, z + dz)]
        # Cutter recess: a hooked blade between the serrations and the hinge
        edge += [(inner + 0.006, 0.182), (inner + 0.022, 0.162), (inner + 0.032, 0.130), (inner + 0.030, 0.096), (inner + 0.016, 0.066), (inner + 0.002, 0.052),
                 (inner + 0.002, 0.020), (-0.016, -0.018), (0.008, -0.026)]
        poly = [(s * x, z) for x, z in outer + edge]
        with b.at(T(s * HINGE_X, AX_Y, HINGE_Z) @ R(-90, 0, 0)):
            b.prism(poly, 0.0, 0.0215, "forged", bevel=0.0022)
            with b.at(R(0, 180, 0)):
                b.prism([(-x, z) for x, z in poly], 0.0, 0.0215, "forged", bevel=0.0022)
            # Raised rib on both faces, tip pad and ground cutting bevel
            rib = smooth_path([(s * 0.006, 0.020), (s * 0.026, 0.070), (s * 0.032, 0.120), (s * 0.024, 0.195), (s * 0.008, 0.265), (-s * 0.008, 0.315)], 3)
            for e in (-1, 1):
                b.sweep([(p.x, p.y, e * 0.0205) for p in rib], [0.0095 - 0.0050 * i / (len(rib) - 1) for i in range(len(rib))], "gunmetal",
                        ry=[0.0060 - 0.0025 * i / (len(rib) - 1) for i in range(len(rib))], segs=10)
                blade = smooth_path([(s * (inner + 0.007), 0.180, e * 0.010), (s * (inner + 0.024), 0.160, e * 0.010), (s * (inner + 0.034), 0.130, e * 0.010),
                                     (s * (inner + 0.032), 0.096, e * 0.010), (s * (inner + 0.018), 0.066, e * 0.010)], 2)
                b.sweep(blade, 0.0035, "chrome", segs=8)
                b.lathe([(0.024, 0.0), (0.024, 0.0024), (0.018, 0.0026)], (0, 0, e * 0.0212), (0, 0, e), "chrome", segs=24)
                for k in range(3):                                                 # recessed tip bolts
                    bolt(b, (-s * (0.002 + 0.006 * k), 0.292 + 0.022 * k, e * 0.0212), (0, 0, e), 0.0036)
    return emit


# =============================================================================
# STRYKER POWER-PRO XT
# =============================================================================

MATTRESS_Y = 0.800
HALF_W = 0.285
RAIL_Y = 0.665


def tube(b, pts, r, mat, segs=10, n=0):
    b.sweep(smooth_path(pts, n) if n else pts, r, mat, segs=segs)


def loop_xz(b, x, z0, z1, y, r, mat, corner=0.07, segs=10):
    """Closed rounded rectangle of tube in the horizontal plane."""
    zc, h = (z0 + z1) / 2, z1 - z0
    b.sweep([(px, y, zc + pz) for px, pz in rrect(2 * x, h, corner, 5)], r, mat, segs=segs, loop=True)


def emit_caster(b, x, z, brake):
    r = 0.076
    s = 1 if x > 0 else -1
    with b.at(T(x, r, z)):
        b.lathe([(0.052, -0.017), (r - 0.006, -0.017), (r, -0.010), (r, 0.010), (r - 0.006, 0.017), (0.052, 0.017)], (0, 0, 0), (1, 0, 0), "rubber", segs=28)
        b.lathe([(0.053, -0.013), (0.046, -0.015), (0.018, -0.011), (0.016, -0.020), (0.016, 0.020), (0.018, 0.011), (0.046, 0.015), (0.053, 0.013)], (0, 0, 0), (1, 0, 0), "aluminum", segs=20)
        for e in (-1, 1):
            b.box((e * 0.026, 0.044, 0.010), (0.006, 0.112, 0.036), "aluminum", rot=R(10, 0, 0), bevel=0.002)
            bolt(b, (e * 0.029, 0, 0), (e, 0, 0), 0.010)
        b.box((0, 0.100, 0.020), (0.060, 0.012, 0.050), "aluminum", bevel=0.003)
        b.lathe([(0.022, 0.0), (0.022, 0.022), (0.016, 0.030)], (0, 0.104, 0.020), (0, 1, 0), "black", segs=16)
        if brake:
            b.box((s * 0.004, 0.088, -0.046), (0.046, 0.010, 0.060), "strap_red", rot=R(-20, 0, 0), bevel=0.003)


def pad(b, z0, z1, bolster, rise0=0.0, rise1=0.0):
    """One contoured mattress section: crowned top with side bolsters and rounded ends."""
    n = 14
    ends = (0.0, 0.007, 0.020, 0.045)
    cuts = [q / (z1 - z0) for q in ends]
    rings = []
    for t in cuts + [0.35, 0.5, 0.65] + [1 - q for q in reversed(cuts)]:
        z = z0 + (z1 - z0) * t
        end = min(t, 1 - t) * (z1 - z0)
        k = math.sqrt(max(0.0, 1 - max(0.0, 1 - end / 0.045) ** 2))                # rounded ends
        quilt = 0.0035 * math.cos(2 * PI * t * max(1, round((z1 - z0) / 0.14)))
        top, lift = [], rise0 + (rise1 - rise0) * t
        for j in range(n + 1):
            u = -1 + 2 * j / n
            edge = math.sqrt(max(0.0, 1 - max(0.0, (abs(u) - 0.86) / 0.14) ** 2))
            y = 0.070 + bolster * max(0.0, 1 - ((abs(u) - 0.84) / 0.30) ** 2) * 0.42 - quilt * (1 - u * u)
            top.append((u * 0.262, 0.728 + lift + (y * (0.45 + 0.55 * edge)) * (0.45 + 0.55 * k), z))
        bottom = [(0.240, 0.724 + lift, z), (-0.240, 0.724 + lift, z)]
        rings.append(top + bottom)
    b.rings(rings, "vinyl")


def strap(b, z, mat, buckle=True):
    """Belt across the mattress, hanging down both sides to its anchor."""
    w = 0.024
    path = [(-0.290, 0.690, z), (-0.285, 0.760, z), (-0.262, 0.818, z), (-0.225, 0.817, z), (-0.15, 0.806, z), (0, 0.804, z),
            (0.15, 0.806, z), (0.225, 0.817, z), (0.262, 0.818, z), (0.285, 0.760, z), (0.290, 0.690, z)]
    pts = smooth_path(path, 2)
    rings = []
    for i, p in enumerate(pts):
        t = (pts[min(i + 1, len(pts) - 1)] - pts[max(i - 1, 0)]).normalized()
        q = Vector((-t.y, t.x, 0)) * 0.0018
        rings.append([(p.x + e * q.x, p.y + e * q.y, z + f * w) for e, f in ((1, -1), (1, 1), (-1, 1), (-1, -1))])
    b.rings(rings, mat)
    if buckle:
        b.box((0.030, 0.812, z), (0.070, 0.014, 0.056), "black", bevel=0.004)
        b.box((0.048, 0.820, z), (0.022, 0.006, 0.030), "strap_red", bevel=0.002)
        b.box((-0.020, 0.811, z), (0.034, 0.005, 0.050), "chrome", bevel=0.0015)
    for s in (-1, 1):
        b.box((s * 0.290, 0.684, z), (0.012, 0.030, 0.052), "chrome", bevel=0.003)


def emit_stretcher(b):
    for x in (-0.245, 0.245):
        for z in (-0.72, 0.72):
            emit_caster(b, x, z, z < 0)
    # Undercarriage
    by = 0.222
    loop_xz(b, 0.245, -0.765, 0.765, by, 0.019, "yellow", 0.06, 12)
    for z in (-0.60, 0.0, 0.60):
        tube(b, [(-0.245, by, z), (0.245, by, z)], 0.015, "yellow", 12)
    # Two nested X-frames
    for s in (-1, 1):
        for x, za, zb, mat in ((0.205, -0.60, 0.52, "yellow"), (0.165, 0.60, -0.52, "yellow")):
            d = Vector((0, RAIL_Y - 0.035 - by, zb - za)).normalized()
            b.sweep([(s * x, by, za), (s * x, RAIL_Y - 0.035, zb)], 0.0125, mat, ry=0.024, up=tuple(d.cross(Vector((1, 0, 0)))), rect=True)
            for y, z in ((by, za), (RAIL_Y - 0.035, zb)):
                b.lathe([(0.026, -0.018), (0.028, -0.014), (0.028, 0.014), (0.026, 0.018)], (s * x, y, z), (1, 0, 0), "black", segs=18)
                bolt(b, (s * (x + 0.017), y, z), (s, 0, 0), 0.012)
        mid = (by + RAIL_Y - 0.035) / 2
        b.lathe([(0.026, 0.0), (0.030, 0.004), (0.030, 0.058), (0.024, 0.064)], (s * 0.150, mid + 0.001, 0.0), (s, 0, 0), "chrome", segs=22)
        b.box((s * 0.150, RAIL_Y - 0.036, 0.0), (0.030, 0.030, 1.20), "aluminum", bevel=0.004)          # slider track
    tube(b, [(-0.19, (by + RAIL_Y - 0.035) / 2, 0), (0.19, (by + RAIL_Y - 0.035) / 2, 0)], 0.014, "chrome", 14)
    for z in (-0.52, 0.52):
        tube(b, [(-0.205, RAIL_Y - 0.035, z), (0.205, RAIL_Y - 0.035, z)], 0.014, "yellow", 12)

    # Hydraulic lift: pump and motor on the base, chromed ram up to the litter
    a, e = Vector((0, by + 0.030, -0.40)), Vector((0, RAIL_Y - 0.040, 0.16))
    ax = e - a
    L = ax.length
    b.lathe([(0.030, 0.0), (0.036, 0.008), (0.036, L * 0.56), (0.030, L * 0.60)], a, ax, "black", segs=24)
    b.lathe([(0.038, L * 0.50), (0.040, L * 0.51), (0.040, L * 0.55), (0.038, L * 0.56)], a, ax, "yellow", segs=24)
    b.lathe([(0.017, L * 0.58), (0.017, L * 0.96), (0.024, L * 0.97), (0.024, L)], a, ax, "chrome", segs=20)
    b.box((0, by + 0.028, -0.475), (0.210, 0.090, 0.150), "black", bevel=0.014)
    b.lathe([(0.034, 0.0), (0.038, 0.005), (0.038, 0.120), (0.032, 0.126)], (0.020, by + 0.060, -0.36), (1, 0, 0), "aluminum", segs=22)
    for s in (-1, 1):                                                                # pressure lines
        tube(b, [(s * 0.030, by + 0.070, -0.44), (s * 0.058, by + 0.130, -0.36), (s * 0.046, by + 0.170, -0.25), (s * 0.034, by + 0.150, -0.20)], 0.0055, "rubber", 8, 5)

    # Litter frame, deck and telescoping head section
    loop_xz(b, HALF_W, -0.94, 0.80, RAIL_Y, 0.020, "yellow", 0.085, 14)
    loop_xz(b, 0.235, 0.52, 1.00, RAIL_Y + 0.004, 0.016, "black", 0.085, 12)
    for z in (-0.70, -0.35, 0.02, 0.38, 0.70):
        tube(b, [(-HALF_W, RAIL_Y, z), (HALF_W, RAIL_Y, z)], 0.012, "aluminum", 10)
    for z0, z1 in ((-0.91, -0.30), (-0.29, 0.13), (0.14, 0.96)):
        b.box((0, 0.712, (z0 + z1) / 2), (0.500, 0.020, z1 - z0), "black", bevel=0.006)
        for s in (-1, 1):
            b.box((s * 0.215, 0.694, (z0 + z1) / 2), (0.020, 0.022, z1 - z0 - 0.06), "aluminum", bevel=0.003)
    pad(b, -0.925, -0.305, 0.055)
    pad(b, -0.300, 0.135, 0.055)
    pad(b, 0.140, 0.700, 0.055)
    pad(b, 0.705, 0.970, 0.085, 0.004, 0.022)                                         # head cushion
    for z in (-0.3025, 0.1375, 0.7025):
        b.box((0, 0.735, z), (0.490, 0.026, 0.012), "black", bevel=0.002)
    strap(b, -0.66, "strap_yellow")
    strap(b, -0.14, "strap_red")
    strap(b, 0.30, "strap_yellow")
    for s in (-1, 1):                                                                # shoulder harness
        pts = [(s * 0.075, 0.806, 0.30), (s * 0.085, 0.8045, 0.42), (s * 0.110, 0.8055, 0.56), (s * 0.140, 0.809, 0.68)]
        b.sweep(smooth_path(pts, 4), 0.022, "strap_red", ry=0.0020, up=(0, 1, 0), rect=True)
        b.box((s * 0.080, 0.811, 0.36), (0.052, 0.008, 0.032), "chrome", bevel=0.002)

    # Hinged side rails
    for s in (-1, 1):
        x = s * 0.318
        tube(b, [(x, 0.690, -0.02), (x, 0.850, 0.005), (x, 0.892, 0.05), (x, 0.898, 0.12), (x, 0.898, 0.44), (x, 0.892, 0.51), (x, 0.850, 0.555), (x, 0.690, 0.58)], 0.0125, "yellow", 12, 4)
        tube(b, [(x, 0.770, -0.008), (x, 0.770, 0.568)], 0.009, "yellow", 10)
        for z in (0.12, 0.28, 0.44):
            tube(b, [(x, 0.690, z), (x, 0.898, z)], 0.008, "chrome", 10)
        tube(b, [(x, 0.690, -0.05), (x, 0.690, 0.61)], 0.013, "black", 12)
        for z in (0.0, 0.28, 0.56):                                                  # hinge knuckles
            b.lathe([(0.020, -0.022), (0.022, -0.018), (0.022, 0.018), (0.020, 0.022)], (x, 0.690, z), (0, 0, 1), "chrome", segs=16)
            b.box((s * 0.302, 0.680, z), (0.040, 0.016, 0.036), "black", bevel=0.003)
        b.box((x + s * 0.004, 0.708, 0.36), (0.018, 0.020, 0.060), "strap_red", bevel=0.004)        # release latch
        # Markings on a plate along the frame rail
        b.box((s * 0.300, RAIL_Y - 0.002, -0.46), (0.014, 0.058, 0.560), "yellow", bevel=0.003)
        xd = s * 0.3076
        b.patch([[(xd, RAIL_Y - 0.030, -0.46 + s * 0.270), (xd, RAIL_Y - 0.030, -0.46 - s * 0.270)], [(xd, RAIL_Y + 0.026, -0.46 + s * 0.270), (xd, RAIL_Y + 0.026, -0.46 - s * 0.270)]],
                "d_side", [[(0, 0), (1, 0)], [(0, 1), (1, 1)]], (s, 0, 0))
        b.box((s * 0.266, by, 0.30), (0.008, 0.052, 0.270), "black", bevel=0.002)
        xd = s * 0.2708
        b.patch([[(xd, by - 0.022, 0.30 + s * 0.125), (xd, by - 0.022, 0.30 - s * 0.125)], [(xd, by + 0.022, 0.30 + s * 0.125), (xd, by + 0.022, 0.30 - s * 0.125)]],
                "d_amr", [[(0, 0), (1, 0)], [(0, 1), (1, 1)]], (s, 0, 0))

    # Foot end: lift bar with red grips, control pad and battery
    for y, z in ((RAIL_Y + 0.002, -1.010), (RAIL_Y - 0.085, -0.985)):
        tube(b, [(-0.215, RAIL_Y, -0.925), (-0.222, y, z + 0.03), (-0.190, y, z), (0.190, y, z), (0.222, y, z + 0.03), (0.215, RAIL_Y, -0.925)], 0.013, "black", 12, 4)
        for s in (-1, 1):
            b.lathe([(0.016, 0.0), (0.019, 0.004), (0.019, 0.106), (0.016, 0.110)], (s * 0.060, y, z), (s, 0, 0), "strap_red", segs=18)
    b.box((0, RAIL_Y - 0.030, -0.960), (0.120, 0.050, 0.030), "black", bevel=0.006)
    b.patch([[(0.052, RAIL_Y - 0.050, -0.9758), (-0.052, RAIL_Y - 0.050, -0.9758)], [(0.052, RAIL_Y - 0.011, -0.9758), (-0.052, RAIL_Y - 0.011, -0.9758)]],
            "d_panel", [[(0, 0), (1, 0)], [(0, 1), (1, 1)]], (0, 0, -1))
    b.box((0, RAIL_Y - 0.062, -0.840), (0.150, 0.076, 0.170), "black", bevel=0.010)
    b.box((0, RAIL_Y - 0.062, -0.929), (0.110, 0.050, 0.014), "yellow", bevel=0.004)

    # IV pole stub, right of the head
    px, pz = 0.262, 0.745
    b.lathe([(0.020, 0.0), (0.022, 0.005), (0.022, 0.085), (0.017, 0.092)], (px, RAIL_Y - 0.010, pz), (0, 1, 0), "black", segs=16)
    b.lathe([(0.0115, 0.0), (0.0115, 0.250)], (px, RAIL_Y + 0.070, pz), (0, 1, 0), "chrome", segs=14)
    b.lathe([(0.016, 0.0), (0.018, 0.004), (0.018, 0.030), (0.013, 0.036)], (px, RAIL_Y + 0.310, pz), (0, 1, 0), "black", segs=16)
    b.lathe([(0.008, 0.0), (0.008, 0.190)], (px, RAIL_Y + 0.340, pz), (0, 1, 0), "chrome", segs=12)
    top = RAIL_Y + 0.530
    for s in (-1, 1):
        tube(b, [(px, top - 0.010, pz), (px + s * 0.040, top + 0.006, pz), (px + s * 0.070, top - 0.006, pz), (px + s * 0.078, top + 0.022, pz)], 0.0045, "chrome", 8, 4)

    # Head-end monitor bracket (Lifepak): arms, tray, back plate, clamp jaws
    for s in (-1, 1):
        tube(b, [(s * 0.150, RAIL_Y + 0.004, 0.990), (s * 0.150, RAIL_Y + 0.060, 1.035), (s * 0.150, RAIL_Y + 0.150, 1.045)], 0.011, "aluminum", 10, 4)
        b.box((s * 0.168, RAIL_Y + 0.172, 1.085), (0.014, 0.070, 0.120), "black", bevel=0.004)
        b.lathe([(0.015, 0.0), (0.018, 0.004), (0.018, 0.016), (0.012, 0.022)], (s * 0.175, RAIL_Y + 0.180, 1.095), (s, 0, 0), "strap_red", segs=14)
    b.box((0, RAIL_Y + 0.142, 1.085), (0.350, 0.012, 0.130), "aluminum", bevel=0.003)
    b.box((0, RAIL_Y + 0.215, 1.026), (0.300, 0.150, 0.010), "black", bevel=0.004)
    for k in range(5):
        b.box((-0.10 + 0.05 * k, RAIL_Y + 0.150, 1.090), (0.012, 0.006, 0.110), "rubber", bevel=0.002)


# =============================================================================
# EXPORT & CHECKS
# =============================================================================

def export(fname, parts, tiles, decals, emit_strength, detail):
    """parts: [(object name, emitter, pivot in Godot space)]. The whole set is moved so its lowest point is Y = 0."""
    g8.new_scene()
    stem = Path(fname).stem
    mat = atlas_material(stem, build_atlas(stem, tiles, decals), emit_strength)
    built = []
    for name, emit, pivot in parts:
        b = LeanBuilder(name, detail)
        emit(b)
        b.bm.normal_update()
        atlas_uvs(b, tiles, decals)
        built.append((name, b, Vector(pivot)))
    low = min(v.co.z for _, b, _ in built for v in b.bm.verts)
    root = bpy.data.objects.new(stem, None)
    bpy.context.scene.collection.objects.link(root)
    for name, b, pivot in built:
        p = (G2B @ pivot) - Vector((0, 0, low))
        for e in b.bm.edges:
            if len(e.link_faces) == 2 and e.calc_face_angle(0.0) > g8.SHARP_ANGLE:
                e.smooth = False
        for f in b.bm.faces:
            f.material_index = 0
        bmesh.ops.triangulate(b.bm, faces=b.bm.faces[:])                            # tangents need triangles
        print(f"    {name}: {len(b.bm.faces):,} tris")
        for v in b.bm.verts:
            v.co.z -= low
            v.co -= p
        me = bpy.data.meshes.new(name)
        b.bm.to_mesh(me)
        b.bm.free()
        me.materials.append(mat)
        ob = bpy.data.objects.new(name, me)
        ob.location = p
        ob.parent = root
        bpy.context.scene.collection.objects.link(ob)
    OUT.mkdir(parents=True, exist_ok=True)
    bpy.ops.export_scene.gltf(filepath=str(OUT / fname), export_format="GLB", export_yup=True, export_materials="EXPORT", export_tangents=True)


def check_glb(path, tri_range, want_nodes):
    """Reads the finished file back. Everything reported here comes from the GLB itself."""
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
        assert rgb.max() >= MIN_PEAK, f"{path.name}: {im['name']} is black (max {rgb.max():.0f})"
        bpy.data.images.remove(img)
    assert abs(lo[1]) < 5e-4, f"{path.name}: min_y = {lo[1]}"
    assert tri_range[0] <= tris <= tri_range[1], f"{path.name}: {tris} triangles, wanted {tri_range}"
    assert surfs <= 8, f"{path.name}: {surfs} surfaces"
    assert len(g["scenes"][0]["nodes"]) == 1
    missing = set(want_nodes) - {n["name"] for n in g["nodes"]}
    assert not missing, f"{path.name}: missing nodes {missing}"


def main():
    o = (0, 0, 0)
    export("v12_holmatro_spreader.glb", [("Body", emit_spreader_body, GRIP), ("JawL", emit_jaw(-1), (-HINGE_X, AX_Y, HINGE_Z)), ("JawR", emit_jaw(1), (HINGE_X, AX_Y, HINGE_Z))],
           SPREADER_TILES, SPREADER_DECALS, 4.0, 0.85)
    check_glb(OUT / "v12_holmatro_spreader.glb", (6000, 12000), ("Body", "JawL", "JawR"))
    export("v12_stryker_stretcher.glb", [("Stretcher", emit_stretcher, o)], STRETCHER_TILES, STRETCHER_DECALS, 1.6, 0.58)
    check_glb(OUT / "v12_stryker_stretcher.glb", (8000, 14000), ("Stretcher",))
    for f in TMP.iterdir():
        f.unlink()
    TMP.rmdir()
    print("\n  2 GLBs verified")


if __name__ == "__main__":
    main()
