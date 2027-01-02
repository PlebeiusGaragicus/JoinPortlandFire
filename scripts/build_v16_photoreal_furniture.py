"""
V16 PHOTOREALISTIC 3D SCULPTED INTERIOR FURNITURE KIT (Blender 5.3 BMesh + NumPy)
Zero Lego blocks: every hero piece features curved/subdivided silhouettes, beveled edges,
recessed Shaker cabinetry, sculpted plush cushions & pillows, organic draped bedding,
contoured porcelain bath fixtures, stainless appliances, and a 2048px packed PBR atlas.

Run:
  /Applications/Blender.app/Contents/MacOS/Blender --background --python-exit-code 1 \
      --python scripts/build_v16_photoreal_furniture.py
  Optional 4-angle hero inspection sheet:
      -- --render /tmp/v16_furniture_sheet

Writes ONLY:
  godot_sim/assets_v4/v16_photoreal_furniture_kit.glb

Coordinate & Scale Contract (Godot space, metres, +Y up, +Z front-facing):
  * Every mesh node matches exact archetype names & FOOTPRINT bounds in
    godot_sim/scripts/detailed_building_interiors.gd.
  * Grounded pieces have exact min_y = 0.000; paired/mounted pieces (TVScreens, LampShades,
    UpperCabinets, SinkFixtures, StoveKettles, Mattresses, Blankets, VanityTops,
    CoffeeMakers, Microwaves, KettleToasters, TableLamps) sit at their exact mounted Y.
  * Single shared 2048px PBR atlas material (Albedo + ORM + Normal) packed via save->reload->pack
    so ZERO textures embed black and each MultiMesh archetype is 1 draw call citywide.
  * Total triangle budget strictly <= 32,000 tris across all 39 sculpted archetypes.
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
from mathutils import Euler, Matrix, Vector

sys.dont_write_bytecode = True

REPO = Path(__file__).resolve().parent.parent
OUT = REPO / "godot_sim" / "assets_v4" / "v16_photoreal_furniture_kit.glb"
if "--out" in sys.argv:
    OUT = Path(sys.argv[sys.argv.index("--out") + 1])
RENDER = Path(sys.argv[sys.argv.index("--render") + 1]) if "--render" in sys.argv else None

TMP = Path(tempfile.mkdtemp(prefix="v16_furn_", dir="/tmp"))

ATLAS = 2048
GRID = 4
CELL = ATLAS // GRID          # 512 px per tile
GUTTER = 16                   # mip-safe border padding
MAX_TRIS = 32000
MIN_PEAK = 200
PI = math.pi
TAU = math.tau

# Tile lookup: key -> (col, row, uv_world_scale_m)
TILES = {
    "fabric_weave":  (0, 0, 0.35),   # neutral-bright boucle/linen (multiplies with TINTS)
    "fabric_pillow": (1, 0, 0.30),   # lighter heathered linen accent (throw pillows, cuff)
    "linen_quilted": (2, 0, 0.55),   # diamond-quilted cotton/linen (mattresses, blankets)
    "rug_woven":     (3, 0, 1.40),   # neutral-bright woven rug with geometric rib pattern
    "wood_tintable": (0, 1, 0.65),   # pale bleached oak grain (multiplies with wood TINTS)
    "wood_walnut":   (1, 1, 0.65),   # rich American walnut (TV credenza, bookshelves, lamps)
    "wood_oak_warm": (2, 1, 0.65),   # honey Craftsman oak (desks, butcher-block island top)
    "stone_counter": (3, 1, 0.50),   # speckled dark charcoal quartz/granite countertop
    "stainless":     (0, 2, 0.45),   # brushed stainless steel (fridges, stoves, sinks, pulls)
    "chrome":        (1, 2, 0.35),   # polished chrome (faucets, showerheads, bar handles)
    "brass":         (2, 2, 0.35),   # satin mid-century brass (pulls, lamp stems/collars)
    "porcelain":     (3, 2, 0.60),   # glazed white porcelain (tubs, toilets, vanities, mugs)
    "matte_black":   (0, 3, 0.40),   # powder-coated black metal/cast iron (TV, grates, ovens)
    "dark_glass":    (1, 3, 0.50),   # smoked dark glass (oven/microwave/washer windows)
    "books_atlas":   (2, 3, 0.55),   # multi-colored hardcover book spines with foil bands
    "lamp_linen":    (3, 3, 0.40),   # warm woven drum-shade linen
}

# Exact archetype order (all 39 archetypes)
GROUNDED_PARTS = {
    "Sofas", "Loveseats", "Armchairs", "CoffeeTables", "TVs", "FloorLamps",
    "Bookshelves", "ConsoleTables", "DiningTables", "CafeTables", "Chairs", "Stools",
    "KitchenCounters", "KitchenSinks", "KitchenIslands", "Fridges", "Stoves",
    "Beds", "Nightstands", "Dressers", "Desks", "Bathtubs", "Vanities",
    "Toilets", "WasherDryers", "UtilityShelves", "Rugs",
}
MOUNTED_PARTS = {
    "TVScreens", "TableLamps", "LampShades", "SinkFixtures", "UpperCabinets",
    "StoveKettles", "Mattresses", "Blankets", "VanityTops",
    "CoffeeMakers", "Microwaves", "KettleToasters",
}


# =============================================================================
# 1. PROCEDURAL 2048px PBR TEXTURE ATLAS (NumPy, seamless tiles, save->reload->pack)
# =============================================================================

def _perlin_periodic(n, freq_y, freq_x, seed):
    """Smooth periodic Gaussian noise via FFT (zero mean, ~unit std)."""
    rng = np.random.default_rng(seed)
    spec = np.fft.rfft2(rng.standard_normal((n, n)))
    ky = np.fft.fftfreq(n)[:, None] * (n / max(freq_y, 1.0))
    kx = np.fft.rfftfreq(n)[None, :] * (n / max(freq_x, 1.0))
    spec *= np.exp(-2.0 * (ky * ky + kx * kx))
    spec[0, 0] = 0.0
    out = np.fft.irfft2(spec, s=(n, n))
    return out / max(float(out.std()), 1e-8)


def _fbm(n, freqs, seed):
    acc = np.zeros((n, n), dtype=np.float64)
    w_tot = 0.0
    for k, f in enumerate(freqs):
        w = 0.5 ** k
        acc += w * _perlin_periodic(n, f, f, seed + k * 17)
        w_tot += w
    return acc / max(w_tot, 1e-8)


def _lerp3(c0, c1, t):
    t = np.clip(t, 0.0, 1.0)[..., None]
    return np.array(c0, dtype=np.float64) * (1.0 - t) + np.array(c1, dtype=np.float64) * t


def _wood_tile(n, c_light, c_dark, rough_base, seed):
    y, x = np.mgrid[0:n, 0:n].astype(np.float64)
    u = x / n
    v = y / n
    warp = 0.065 * _perlin_periodic(n, 3.0, 10.0, seed) + 0.018 * _perlin_periodic(n, 8.0, 28.0, seed + 1)
    rings = np.sin(TAU * (u * 7.0 + warp * 4.5) + 1.4 * np.sin(TAU * v * 2.0 + warp * 3.0))
    grain = 0.5 + 0.5 * rings
    grain = np.power(np.clip(grain, 0.0, 1.0), 1.65)
    pores = _perlin_periodic(n, 10.0, 95.0, seed + 2)
    fine = _perlin_periodic(n, 24.0, 140.0, seed + 3)
    t = np.clip(grain * 0.72 + 0.16 * (pores * 0.5 + 0.5) + 0.08 * fine, 0.0, 1.0)
    alb = _lerp3(c_light, c_dark, t)
    h = 0.35 * (1.0 - grain) - 0.22 * np.clip(pores, 0.0, 2.0) + 0.12 * fine
    ro = np.clip(rough_base + 0.10 * grain - 0.04 * pores, 0.18, 0.85)
    me = np.zeros((n, n), dtype=np.float64)
    return alb, h, ro, me


def _make_tile(key):
    n = CELL
    y, x = np.mgrid[0:n, 0:n].astype(np.float64)
    u = x / n
    v = y / n

    if key == "fabric_weave":
        # Crisp woven upholstery linen/boucle (bright neutral so TINTS multiply cleanly)
        warp = np.sin(TAU * x / 5.5)
        weft = np.sin(TAU * y / 5.5)
        over = ((np.floor(x / 5.5) + np.floor(y / 5.5)) % 2) == 0
        weave = np.where(over, 0.5 + 0.5 * warp, 0.5 + 0.5 * weft)
        slub = _fbm(n, (6.0, 18.0, 48.0), 101)
        h = 0.55 * weave + 0.22 * slub
        lum = np.clip(0.87 + 0.085 * weave + 0.025 * slub, 0.76, 0.98)
        alb = np.dstack([lum * 1.00, lum * 0.99, lum * 0.97])
        ro = np.clip(0.91 - 0.05 * weave + 0.04 * slub, 0.78, 0.98)
        me = np.zeros((n, n))
        return alb, h, ro, me

    if key == "fabric_pillow":
        # Fine diagonal herringbone weave in lighter cream for contrast
        diag = np.sin(TAU * (x + y * np.where(((x // 16) % 2) == 0, 1.0, -1.0)) / 7.0)
        soft = _fbm(n, (8.0, 24.0), 109)
        h = 0.35 * (0.5 + 0.5 * diag) + 0.18 * soft
        lum = np.clip(0.93 + 0.045 * diag + 0.018 * soft, 0.85, 0.99)
        alb = np.dstack([lum, lum * 0.985, lum * 0.955])
        ro = np.clip(0.88 - 0.04 * diag, 0.76, 0.96)
        return alb, h, ro, np.zeros((n, n))

    if key == "linen_quilted":
        # Diamond quilted bedding / mattress ticking with soft puffy lozenges & stitch channels
        d1 = np.abs(np.sin(PI * (u * 8.0 + v * 8.0)))
        d2 = np.abs(np.sin(PI * (u * 8.0 - v * 8.0)))
        stitch = np.minimum(d1, d2)
        puff = np.power(np.clip(stitch, 0.0, 1.0), 0.45)
        weave = 0.5 + 0.5 * np.sin(TAU * x / 4.0) * np.sin(TAU * y / 4.0)
        wrinkle = _fbm(n, (4.0, 12.0), 123)
        h = 0.72 * puff + 0.10 * weave + 0.18 * wrinkle
        lum = np.clip(0.88 + 0.09 * puff + 0.02 * wrinkle, 0.78, 0.99)
        alb = np.dstack([lum, lum * 0.99, lum * 0.965])
        ro = np.clip(0.89 - 0.06 * puff, 0.76, 0.97)
        return alb, h, ro, np.zeros((n, n))

    if key == "rug_woven":
        # Woven berber/kilim rib pattern with subtle geometric stripes (bright neutral for TINTS)
        rib = 0.5 + 0.5 * np.sin(TAU * y / 5.0)
        knot = 0.5 + 0.5 * np.sin(TAU * x / 6.0 + np.pi * (np.floor(y / 5.0) % 2))
        stripe = 0.5 + 0.5 * np.cos(TAU * v * 4.0)
        diamond = np.abs(((u * 6.0) % 1.0) - 0.5) + np.abs(((v * 6.0) % 1.0) - 0.5)
        motif = (diamond < 0.32).astype(np.float64) * 0.12
        slub = _fbm(n, (10.0, 32.0), 137)
        h = 0.50 * rib * knot + 0.25 * slub + 0.15 * motif
        lum = np.clip(0.84 + 0.08 * rib * knot + 0.06 * stripe - motif + 0.03 * slub, 0.68, 0.98)
        alb = np.dstack([lum * 1.00, lum * 0.98, lum * 0.94])
        ro = np.clip(0.94 - 0.04 * rib, 0.85, 0.99)
        return alb, h, ro, np.zeros((n, n))

    if key == "wood_tintable":
        return _wood_tile(n, (0.94, 0.92, 0.89), (0.76, 0.73, 0.69), 0.46, 201)

    if key == "wood_walnut":
        return _wood_tile(n, (0.48, 0.31, 0.19), (0.24, 0.14, 0.08), 0.40, 211)

    if key == "wood_oak_warm":
        return _wood_tile(n, (0.76, 0.58, 0.38), (0.52, 0.36, 0.20), 0.44, 223)

    if key == "stone_counter":
        # Speckled dark quartz/granite countertop
        vein = _fbm(n, (4.0, 12.0, 36.0), 307)
        fleck_hi = (_perlin_periodic(n, 60.0, 60.0, 309) > 1.15).astype(np.float64)
        fleck_lo = (_perlin_periodic(n, 72.0, 72.0, 311) < -1.10).astype(np.float64)
        base = _lerp3((0.22, 0.23, 0.25), (0.34, 0.35, 0.37), 0.5 + 0.35 * vein)
        alb = np.clip(base + 0.18 * fleck_hi[..., None] - 0.09 * fleck_lo[..., None], 0.08, 0.72)
        h = 0.08 * vein + 0.05 * fleck_hi
        ro = np.clip(0.24 + 0.08 * vein - 0.06 * fleck_hi, 0.12, 0.45)
        me = np.full((n, n), 0.04)
        return alb, h, ro, me

    if key == "stainless":
        # Fine sleek brushed stainless steel (subtle horizontal anisotropic sheen)
        streak = _perlin_periodic(n, 220.0, 6.0, 401)
        macro = _fbm(n, (4.0, 10.0), 403)
        lum = np.clip(0.83 + 0.014 * streak + 0.010 * macro, 0.76, 0.90)
        alb = np.dstack([lum * 0.98, lum * 0.99, lum * 1.01])
        h = 0.032 * streak + 0.012 * macro
        ro = np.clip(0.24 + 0.020 * streak + 0.015 * macro, 0.16, 0.34)
        me = np.full((n, n), 0.90)
        return alb, h, ro, me

    if key == "chrome":
        micro = _perlin_periodic(n, 80.0, 80.0, 419)
        lum = np.clip(0.90 + 0.02 * micro, 0.84, 0.96)
        alb = np.dstack([lum * 0.98, lum * 0.99, lum * 1.01])
        h = 0.03 * micro
        ro = np.clip(0.12 + 0.03 * micro, 0.06, 0.22)
        me = np.full((n, n), 0.96)
        return alb, h, ro, me

    if key == "brass":
        streak = _perlin_periodic(n, 120.0, 8.0, 431)
        tone = 1.0 + 0.05 * streak
        alb = np.clip(np.array((0.84, 0.68, 0.34))[None, None] * tone[..., None], 0.0, 1.0)
        h = 0.10 * streak
        ro = np.clip(0.26 + 0.05 * streak, 0.14, 0.40)
        me = np.full((n, n), 0.92)
        return alb, h, ro, me

    if key == "porcelain":
        # Glazed porcelain enamel (bright crisp white with ultra-subtle ceramic undulation)
        glaze = _fbm(n, (4.0, 14.0), 503)
        lum = np.clip(0.955 + 0.012 * glaze, 0.92, 0.99)
        alb = np.dstack([lum * 1.00, lum * 0.995, lum * 0.98])
        h = 0.04 * glaze
        ro = np.clip(0.14 + 0.025 * glaze, 0.08, 0.24)
        return alb, h, ro, np.zeros((n, n))

    if key == "matte_black":
        # Fine matte anodized / powder-coated black metal / cast iron
        pebble = _fbm(n, (16.0, 56.0), 601)
        lum = np.clip(0.085 + 0.015 * pebble, 0.045, 0.14)
        alb = np.dstack([lum * 0.98, lum * 1.00, lum * 1.06])
        h = 0.14 * pebble
        ro = np.clip(0.42 + 0.06 * pebble, 0.28, 0.58)
        me = np.full((n, n), 0.18)
        return alb, h, ro, me

    if key == "dark_glass":
        tint = _fbm(n, (4.0, 12.0), 613)
        alb = _lerp3((0.035, 0.045, 0.062), (0.065, 0.080, 0.105), 0.5 + 0.3 * tint)
        h = 0.01 * tint
        ro = np.full((n, n), 0.08)
        me = np.full((n, n), 0.14)
        return alb, h, ro, me

    if key == "books_atlas":
        # 8 rich hardcover book spine bands side-by-side with cloth texture & gold foil bands
        palette = [
            (0.56, 0.16, 0.14),  # burgundy
            (0.16, 0.26, 0.42),  # navy
            (0.20, 0.34, 0.24),  # forest
            (0.76, 0.58, 0.32),  # ochre
            (0.84, 0.80, 0.72),  # cream linen
            (0.32, 0.22, 0.34),  # plum
            (0.64, 0.32, 0.18),  # rust
            (0.22, 0.36, 0.38),  # teal
        ]
        alb = np.zeros((n, n, 3), dtype=np.float64)
        h = np.zeros((n, n), dtype=np.float64)
        ro = np.full((n, n), 0.78)
        me = np.zeros((n, n))
        cloth = 0.5 + 0.5 * np.sin(TAU * x / 3.5) * np.sin(TAU * y / 3.5)
        bw = n // len(palette)
        for i, col in enumerate(palette):
            x0, x1 = i * bw, (i + 1) * bw if i < len(palette) - 1 else n
            alb[:, x0:x1] = np.array(col)[None, None] * (0.90 + 0.14 * cloth[:, x0:x1, None])
            # Spine edge shadow + gold-foil title bands
            edge = np.minimum(np.arange(x1 - x0), (x1 - x0 - 1) - np.arange(x1 - x0))
            seam = np.clip(edge / 4.0, 0.45, 1.0)
            alb[:, x0:x1] *= seam[None, :, None]
            h[:, x0:x1] = 0.25 * cloth[:, x0:x1] + 0.35 * seam[None, :]
            for band_y in (0.18, 0.24, 0.76, 0.80):
                m = np.abs(v[:, x0:x1] - band_y) < 0.012
                alb[:, x0:x1][m] = (0.86, 0.72, 0.36)
                ro[:, x0:x1][m] = 0.26
                me[:, x0:x1][m] = 0.85
        return alb, h, ro, me

    # lamp_linen: warm translucent woven drum shade fabric
    slub = _perlin_periodic(n, 14.0, 90.0, 701)
    weft = 0.5 + 0.5 * np.sin(TAU * y / 4.5)
    h = 0.25 * weft + 0.18 * slub
    lum = np.clip(0.94 + 0.03 * weft + 0.02 * slub, 0.86, 0.99)
    alb = np.dstack([lum * 1.00, lum * 0.96, lum * 0.88])
    ro = np.clip(0.86 - 0.04 * weft, 0.74, 0.94)
    return alb, h, ro, np.zeros((n, n))


def packed_image(name, rgb, is_data):
    """Blender 5.3 embeds a black PNG if packed directly after foreach_set; save->reload->pack."""
    path = TMP / f"{name}.png"
    h, w, _ = rgb.shape
    gen = bpy.data.images.new(name + "_gen", w, h, alpha=False)
    px = np.ones((h, w, 4), dtype=np.float32)
    px[..., :3] = np.flipud(np.clip(rgb, 0.0, 1.0))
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


def build_pbr_atlas():
    """Builds 2048x2048 Albedo, Normal (OpenGL +Y), and ORM (AO/Roughness/Metallic) maps."""
    alb = np.full((ATLAS, ATLAS, 3), 0.5, dtype=np.float64)
    height = np.zeros((ATLAS, ATLAS), dtype=np.float64)
    rough = np.full((ATLAS, ATLAS), 0.5, dtype=np.float64)
    metal = np.zeros((ATLAS, ATLAS), dtype=np.float64)

    for key, (cx, cy, _scale) in TILES.items():
        a, h, ro, me = _make_tile(key)
        y0, x0 = cy * CELL, cx * CELL
        alb[y0:y0 + CELL, x0:x0 + CELL] = a
        height[y0:y0 + CELL, x0:x0 + CELL] = h
        rough[y0:y0 + CELL, x0:x0 + CELL] = ro
        metal[y0:y0 + CELL, x0:x0 + CELL] = me

    # Per-tile normals & AO so tile borders never create false edge spikes
    nrm = np.zeros((ATLAS, ATLAS, 3), dtype=np.float64)
    ao = np.ones((ATLAS, ATLAS), dtype=np.float64)
    for _key, (cx, cy, _scale) in TILES.items():
        y0, x0 = cy * CELL, cx * CELL
        ht = height[y0:y0 + CELL, x0:x0 + CELL]
        dx = (np.roll(ht, -1, 1) - np.roll(ht, 1, 1)) * 0.65
        dy = (np.roll(ht, -1, 0) - np.roll(ht, 1, 0)) * 0.65
        nt = np.dstack([-dx, dy, np.ones_like(ht)])
        nt = nt / np.linalg.norm(nt, axis=2, keepdims=True) * 0.5 + 0.5
        nrm[y0:y0 + CELL, x0:x0 + CELL] = nt
        blur = (
            np.roll(ht, -3, 0) + np.roll(ht, 3, 0) +
            np.roll(ht, -3, 1) + np.roll(ht, 3, 1)
        ) * 0.25
        ao[y0:y0 + CELL, x0:x0 + CELL] = np.clip(1.0 - 0.55 * np.clip(blur - ht, 0.0, 1.0), 0.55, 1.0)

    orm = np.dstack([ao, np.clip(rough, 0.04, 1.0), np.clip(metal, 0.0, 1.0)])
    return {
        "albedo": packed_image("v16_furniture_albedo", alb, False),
        "normal": packed_image("v16_furniture_normal", nrm, True),
        "orm":    packed_image("v16_furniture_orm", orm, True),
    }


def make_atlas_material(images, name="V16_Furniture_Atlas"):
    m = bpy.data.materials.new(name)
    m.use_backface_culling = True
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    def tex_node(k):
        t = nt.nodes.new("ShaderNodeTexImage")
        t.image = images[k]
        return t

    t_alb = tex_node("albedo")
    t_orm = tex_node("orm")
    t_nrm = tex_node("normal")

    nt.links.new(t_alb.outputs["Color"], bsdf.inputs["Base Color"])

    sep = nt.nodes.new("ShaderNodeSeparateColor")
    nt.links.new(t_orm.outputs["Color"], sep.inputs["Color"])
    nt.links.new(sep.outputs["Green"], bsdf.inputs["Roughness"])
    nt.links.new(sep.outputs["Blue"], bsdf.inputs["Metallic"])

    nm = nt.nodes.new("ShaderNodeNormalMap")
    nm.inputs["Strength"].default_value = 0.85
    nt.links.new(t_nrm.outputs["Color"], nm.inputs["Color"])
    nt.links.new(nm.outputs["Normal"], bsdf.inputs["Normal"])

    # glTF AO output group
    grp = bpy.data.node_groups.new("glTF Material Output", "ShaderNodeTree")
    grp.interface.new_socket("Occlusion", in_out="INPUT", socket_type="NodeSocketFloat")
    gnode = nt.nodes.new("ShaderNodeGroup")
    gnode.node_tree = grp
    nt.links.new(sep.outputs["Red"], gnode.inputs["Occlusion"])
    return m


# =============================================================================
# 2. SCULPTED BMESH GEOMETRY ENGINE (Godot coords: +X right, +Y up, +Z front)
# =============================================================================

def g2b(v):
    """Convert Godot (x, y, z) to Blender (x, -z, y)."""
    return Vector((v[0], -v[2], v[1]))


def rot_xyz(rx=0.0, ry=0.0, rz=0.0):
    """Godot-space rotation matrix (radians around X, Y, Z)."""
    return Euler((rx, ry, rz), "YXZ").to_matrix().to_4x4()


class SculptMesh:
    """High-craft BMesh accumulator working natively in Godot meters (+Y up, +Z front)."""

    def __init__(self, name):
        self.name = name
        self.bm = bmesh.new()
        self.uv_layer = self.bm.loops.layers.uv.new("UVMap")
        self.tile_names = []
        self.tile_idx = {}

    def _tid(self, tile):
        if tile not in self.tile_idx:
            self.tile_idx[tile] = len(self.tile_names)
            self.tile_names.append(tile)
        return self.tile_idx[tile]

    def _merge(self, tmp, tile, smooth=False, custom_uv=False, uv_scale_override=None, recalc=True):
        """Merge a Godot-space temporary BMesh into self.bm (converted to Blender coords)."""
        tid = self._tid(tile)
        if recalc:
            bmesh.ops.recalc_face_normals(tmp, faces=tmp.faces[:])
        tmp_uv = tmp.loops.layers.uv.active if custom_uv else None
        vmap = {}
        for v in tmp.verts:
            vmap[v] = self.bm.verts.new(g2b(v.co))
        cx, cy, tscale = TILES[tile]
        if uv_scale_override is not None:
            tscale = uv_scale_override
        span = (CELL - 2 * GUTTER) / ATLAS
        u0 = (cx * CELL + GUTTER) / ATLAS
        v0 = 1.0 - (cy * CELL + CELL - GUTTER) / ATLAS

        for f in tmp.faces:
            try:
                nf = self.bm.faces.new([vmap[v] for v in f.verts])
            except ValueError:
                continue
            nf.smooth = smooth
            nf.material_index = tid
            if custom_uv and tmp_uv is not None:
                for lp, src_lp in zip(nf.loops, f.loops):
                    u, v_coord = src_lp[tmp_uv].uv
                    u = max(0.0, min(1.0, u))
                    v_coord = max(0.0, min(1.0, v_coord))
                    lp[self.uv_layer].uv = (u0 + u * span, v0 + v_coord * span)
            else:
                # Box-projected UVs in Godot space mapped cleanly inside tile gutter
                fn = f.normal
                ax = max(range(3), key=lambda i: abs(fn[i]))
                iu, iv = ((2, 1), (0, 2), (0, 1))[ax]
                pts = [(v.co[iu] / tscale, v.co[iv] / tscale) for v in f.verts]
                umin = min(p[0] for p in pts)
                vmin = min(p[1] for p in pts)
                us = [p[0] - math.floor(umin) for p in pts]
                vs = [p[1] - math.floor(vmin) for p in pts]
                umax = max(us)
                vmax = max(vs)
                if umax > 1.0:
                    um = min(us)
                    us = [(val - um) / max(1.0, umax - um) for val in us]
                if vmax > 1.0:
                    vm = min(vs)
                    vs = [(val - vm) / max(1.0, vmax - vm) for val in vs]
                for lp, uu, vv in zip(nf.loops, us, vs):
                    lp[self.uv_layer].uv = (
                        u0 + max(0.0, min(1.0, uu)) * span,
                        v0 + max(0.0, min(1.0, vv)) * span,
                    )
        tmp.free()

    # ------------------------------------------------------------------ primitives

    def bevel_box(self, c, s, tile, bevel=0.010, segs=1, rot=None, smooth=False):
        """Chamfered/beveled box — ZERO razor-sharp Lego corners."""
        tmp = bmesh.new()
        bmesh.ops.create_cube(tmp, size=1.0)
        sx, sy, sz = s
        for v in tmp.verts:
            v.co.x *= sx
            v.co.y *= sy
            v.co.z *= sz
        bev = min(bevel, min(sx, sy, sz) * 0.42)
        if bev > 1e-4:
            bmesh.ops.bevel(
                tmp, geom=tmp.edges[:], offset=bev, offset_type="OFFSET",
                segments=segs, profile=0.5, affect="EDGES", clamp_overlap=True,
            )
        xf = Matrix.Translation(Vector(c)) @ (rot if rot is not None else Matrix.Identity(4))
        bmesh.ops.transform(tmp, matrix=xf, verts=tmp.verts[:])
        self._merge(tmp, tile, smooth=smooth or segs > 1)

    def raw_quad_box(self, c, s, tile, rot=None):
        """Ultra-low-poly flat pane (used only for TVScreens active glass)."""
        tmp = bmesh.new()
        bmesh.ops.create_cube(tmp, size=1.0)
        for v in tmp.verts:
            v.co.x *= s[0]
            v.co.y *= s[1]
            v.co.z *= s[2]
        xf = Matrix.Translation(Vector(c)) @ (rot if rot is not None else Matrix.Identity(4))
        bmesh.ops.transform(tmp, matrix=xf, verts=tmp.verts[:])
        self._merge(tmp, tile, smooth=False)

    def cushion(self, c, s, tile, puff=0.11, pinch=0.055, segs=(4, 2, 4), rot=None, crown=0.045, shape_p=6.2):
        """True 3D plump tailored upholstered cushion / pillow / mattress with soft domed top & clean seams."""
        nx, ny, nz = segs
        hx, hy, hz = s[0] * 0.5, s[1] * 0.5, s[2] * 0.5
        tmp = bmesh.new()
        # Construct surface grid vertices for all 6 faces, then remove doubles
        grid_v = {}

        def get_v(ix, iy, iz):
            key = (ix, iy, iz)
            if key not in grid_v:
                u = -1.0 + 2.0 * ix / nx
                v = -1.0 + 2.0 * iy / ny
                w = -1.0 + 2.0 * iz / nz
                # Tailored superellipsoid softening (high p = plush boxy-rounded cushion, no marshmallow oval gap!)
                r2 = u * u + v * v + w * w
                if r2 > 1e-8:
                    p = shape_p
                    denom = (abs(u) ** p + abs(v) ** p + abs(w) ** p) ** (1.0 / p)
                    su, sv, sw = u / denom, v / denom, w / denom
                else:
                    su, sv, sw = u, v, w
                # Plump center dome + subtle tailored equator welt
                dome_xz = max(0.0, 1.0 - 0.72 * (su * su + sw * sw))
                dome_xy = max(0.0, 1.0 - 0.72 * (su * su + sv * sv))
                dome_yz = max(0.0, 1.0 - 0.72 * (sv * sv + sw * sw))
                welt = 1.0 - pinch * math.exp(-((sv / 0.22) ** 2))
                px = su * hx * (1.0 + puff * 0.22 * dome_yz) * welt
                py = sv * hy * (1.0 + puff * 0.85 * dome_xz) + (crown * hy * dome_xz if sv >= 0.0 else 0.0)
                pz = sw * hz * (1.0 + puff * 0.22 * dome_xy) * welt
                grid_v[key] = tmp.verts.new((px, py, pz))
            return grid_v[key]

        # +Y and -Y faces
        for iy, flip in ((ny, False), (0, True)):
            for ix in range(nx):
                for iz in range(nz):
                    vs = [get_v(ix, iy, iz), get_v(ix + 1, iy, iz), get_v(ix + 1, iy, iz + 1), get_v(ix, iy, iz + 1)]
                    if flip:
                        vs.reverse()
                    tmp.faces.new(vs)
        # +Z and -Z faces
        for iz, flip in ((nz, False), (0, True)):
            for ix in range(nx):
                for iy in range(ny):
                    vs = [get_v(ix, iy, iz), get_v(ix + 1, iy, iz), get_v(ix + 1, iy + 1, iz), get_v(ix, iy + 1, iz)]
                    if flip:
                        vs.reverse()
                    tmp.faces.new(vs)
        # +X and -X faces
        for ix, flip in ((nx, False), (0, True)):
            for iy in range(ny):
                for iz in range(nz):
                    vs = [get_v(ix, iy, iz), get_v(ix, iy + 1, iz), get_v(ix, iy + 1, iz + 1), get_v(ix, iy, iz + 1)]
                    if flip:
                        vs.reverse()
                    tmp.faces.new(vs)

        xf = Matrix.Translation(Vector(c)) @ (rot if rot is not None else Matrix.Identity(4))
        bmesh.ops.transform(tmp, matrix=xf, verts=tmp.verts[:])
        self._merge(tmp, tile, smooth=True)

    def tapered_leg(self, p0, p1, r0, r1, tile, segs=8):
        """Splayed tapered leg from bottom p0=(x,y,z) to top p1=(x,y,z)."""
        v0, v1 = Vector(p0), Vector(p1)
        d = v1 - v0
        length = d.length
        if length < 1e-5:
            return
        up = d / length
        ref = Vector((1, 0, 0)) if abs(up.x) < 0.85 else Vector((0, 0, 1))
        tx = up.cross(ref).normalized()
        tz = tx.cross(up).normalized()
        tmp = bmesh.new()
        ring0, ring1 = [], []
        for k in range(segs):
            a = TAU * k / segs
            ca, sa = math.cos(a), math.sin(a)
            dir_v = tx * ca + tz * sa
            ring0.append(tmp.verts.new(v0 + dir_v * r0))
            ring1.append(tmp.verts.new(v1 + dir_v * r1))
        for k in range(segs):
            kn = (k + 1) % segs
            tmp.faces.new([ring0[k], ring0[kn], ring1[kn], ring1[k]])
        tmp.faces.new(list(reversed(ring0)))
        tmp.faces.new(ring1)
        self._merge(tmp, tile, smooth=True)

    def lathe(self, profile, c, tile, segs=16, axis="Y", cap_bot=True, cap_top=True,
              rx_scale=1.0, rz_scale=1.0, rot=None, closed_loop=False):
        """Revolves [(r, h), ...] around Y (or Z/X) centered at c=(cx, cy, cz)."""
        tmp = bmesh.new()
        rings = []
        for r, h in profile:
            if r < 1e-5:
                rings.append([tmp.verts.new((0.0, h, 0.0))])
                continue
            ring = []
            for k in range(segs):
                a = TAU * k / segs
                ring.append(tmp.verts.new((r * rx_scale * math.cos(a), h, r * rz_scale * math.sin(a))))
            rings.append(ring)

        n_spans = len(rings) if closed_loop else len(rings) - 1
        for i in range(n_spans):
            rA, rB = rings[i], rings[(i + 1) % len(rings)]
            if len(rA) == 1 and len(rB) == 1:
                continue
            if len(rA) == 1:
                for k in range(segs):
                    tmp.faces.new([rA[0], rB[(k + 1) % segs], rB[k]])
            elif len(rB) == 1:
                for k in range(segs):
                    tmp.faces.new([rA[k], rA[(k + 1) % segs], rB[0]])
            else:
                for k in range(segs):
                    kn = (k + 1) % segs
                    tmp.faces.new([rA[k], rA[kn], rB[kn], rB[k]])

        if not closed_loop:
            if cap_bot and len(rings[0]) > 2:
                tmp.faces.new(list(reversed(rings[0])))
            if cap_top and len(rings[-1]) > 2:
                tmp.faces.new(rings[-1])

        ax_rot = Matrix.Identity(4)
        if axis == "Z":
            ax_rot = rot_xyz(PI * 0.5, 0.0, 0.0)
        elif axis == "X":
            ax_rot = rot_xyz(0.0, 0.0, -PI * 0.5)
        xf = Matrix.Translation(Vector(c)) @ (rot if rot is not None else Matrix.Identity(4)) @ ax_rot
        bmesh.ops.transform(tmp, matrix=xf, verts=tmp.verts[:])
        self._merge(tmp, tile, smooth=True)

    def super_loft(self, sections, tile, segs=16, cap_bot=True, cap_top=True, rot=None, origin=(0.0, 0.0, 0.0), smooth=True):
        """
        Loft a stack of superelliptical cross-sections along Y.
        Each section: (cx, cy, cz, rx, rz, power) where power=2 is ellipse, power=4..6 is rounded rect.
        """
        tmp = bmesh.new()
        rings = []
        for cx, cy, cz, rx, rz, pw in sections:
            ring = []
            for k in range(segs):
                a = TAU * k / segs
                ca, sa = math.cos(a), math.sin(a)
                sx = math.copysign(abs(ca) ** (2.0 / pw), ca) * rx
                sz = math.copysign(abs(sa) ** (2.0 / pw), sa) * rz
                ring.append(tmp.verts.new((cx + sx, cy, cz + sz)))
            rings.append(ring)
        for i in range(len(rings) - 1):
            rA, rB = rings[i], rings[i + 1]
            for k in range(segs):
                kn = (k + 1) % segs
                tmp.faces.new([rA[k], rA[kn], rB[kn], rB[k]])
        if cap_bot and len(rings[0]) > 2:
            tmp.faces.new(list(reversed(rings[0])))
        if cap_top and len(rings[-1]) > 2:
            tmp.faces.new(rings[-1])
        if rot is not None or origin != (0.0, 0.0, 0.0):
            xf = Matrix.Translation(Vector(origin)) @ (rot if rot is not None else Matrix.Identity(4))
            bmesh.ops.transform(tmp, matrix=xf, verts=tmp.verts[:])
        self._merge(tmp, tile, smooth=smooth)

    def tube(self, pts, radius, tile, segs=8, r_end=None, cap_ends=True):
        """Sweeps a smooth circular tube along 3D polyline pts in Godot space."""
        if len(pts) < 2:
            return
        pvecs = [Vector(p) for p in pts]
        tmp = bmesh.new()
        rings = []
        prev_t = None
        prev_n = None
        for i, p in enumerate(pvecs):
            if i == 0:
                t = (pvecs[1] - pvecs[0]).normalized()
            elif i == len(pvecs) - 1:
                t = (pvecs[-1] - pvecs[-2]).normalized()
            else:
                t = (pvecs[i + 1] - pvecs[i - 1]).normalized()
            if t.length < 1e-6:
                t = Vector((0, 1, 0))
            if prev_n is None:
                ref = Vector((1, 0, 0)) if abs(t.x) < 0.85 else Vector((0, 0, 1))
                n = t.cross(ref).normalized()
            else:
                # Parallel transport frame to avoid twist
                n = (prev_n - t * prev_n.dot(t))
                if n.length < 1e-6:
                    ref = Vector((1, 0, 0)) if abs(t.x) < 0.85 else Vector((0, 0, 1))
                    n = t.cross(ref).normalized()
                else:
                    n.normalize()
            b_vec = t.cross(n).normalized()
            prev_t, prev_n = t, n
            frac = i / max(1, len(pvecs) - 1)
            r = radius if r_end is None else (radius * (1.0 - frac) + r_end * frac)
            ring = []
            for k in range(segs):
                a = TAU * k / segs
                ring.append(tmp.verts.new(p + (n * math.cos(a) + b_vec * math.sin(a)) * r))
            rings.append(ring)

        for i in range(len(rings) - 1):
            rA, rB = rings[i], rings[i + 1]
            for k in range(segs):
                kn = (k + 1) % segs
                tmp.faces.new([rA[k], rA[kn], rB[kn], rB[k]])
        if cap_ends:
            tmp.faces.new(list(reversed(rings[0])))
            tmp.faces.new(rings[-1])
        self._merge(tmp, tile, smooth=True)

    def shaker_door(self, cx, cy, cz, w, h, thickness, frame_w, tile_frame, tile_pull=None, pull=None, facing_z=1.0):
        """True 3D recessed Shaker-style cabinet door / drawer front (seamless single-mesh inset, ~28 tris) + pull."""
        s_w = min(frame_w, w * 0.24)
        r_h = min(frame_w, h * 0.24)
        dz = facing_z
        hw, hh, ht = w * 0.5, h * 0.5, thickness * 0.5
        iw, ih = max(0.01, hw - s_w), max(0.01, hh - r_h)
        recess_z = dz * (ht - min(thickness * 0.48, 0.008))
        front_z = dz * ht
        back_z = -dz * ht

        tmp = bmesh.new()
        # Back 4 corners, front outer 4 corners, front inner frame 4 corners, recessed panel 4 corners
        pts = [(-1, -1), (1, -1), (1, 1), (-1, 1)]
        vb = [tmp.verts.new((cx + sx * hw, cy + sy * hh, cz + back_z)) for sx, sy in pts]
        vf = [tmp.verts.new((cx + sx * hw, cy + sy * hh, cz + front_z)) for sx, sy in pts]
        vi = [tmp.verts.new((cx + sx * iw, cy + sy * ih, cz + front_z)) for sx, sy in pts]
        vr = [tmp.verts.new((cx + sx * iw, cy + sy * ih, cz + recess_z)) for sx, sy in pts]

        # Back face, 4 outer edges, 4 mitered front rails/stiles, 4 inner recess walls, 1 recessed center panel
        tmp.faces.new(list(reversed(vb)))
        for k in range(4):
            kn = (k + 1) % 4
            tmp.faces.new([vb[k], vb[kn], vf[kn], vf[k]])
            tmp.faces.new([vf[k], vf[kn], vi[kn], vi[k]])
            tmp.faces.new([vi[k], vi[kn], vr[kn], vr[k]])
        tmp.faces.new(vr)
        self._merge(tmp, tile_frame, smooth=False)

        # Optional sculpted bar pull or knob
        if tile_pull and pull:
            kind, px, py, plen = pull
            pz = cz + dz * (ht + 0.014)
            if kind == "bar_h":
                self.tube([(px - plen * 0.5, py, pz - dz * 0.014), (px - plen * 0.5, py, pz),
                           (px + plen * 0.5, py, pz), (px + plen * 0.5, py, pz - dz * 0.014)], 0.0055, tile_pull, segs=6)
            elif kind == "bar_v":
                self.tube([(px, py - plen * 0.5, pz - dz * 0.014), (px, py - plen * 0.5, pz),
                           (px, py + plen * 0.5, pz), (px, py + plen * 0.5, pz - dz * 0.014)], 0.0055, tile_pull, segs=6)
            elif kind == "knob":
                self.lathe([(0.004, 0.0), (0.005, 0.010), (0.012, 0.014), (0.012, 0.020), (0.006, 0.022)],
                           (px, py, cz + dz * ht), tile_pull, segs=8, axis="Z",
                           rot=rot_xyz(0.0, PI if dz < 0 else 0.0, 0.0))

    def book_box(self, c, s, spine_slot, rot=None):
        """Hardcover book mapped to a specific colored spine band (0..7) in books_atlas (lean 16 tris w/ rounded spine)."""
        tmp = bmesh.new()
        hx, hy, hz = s[0] * 0.5, s[1] * 0.5, s[2] * 0.5
        # 5-point cross-section (flat back + slightly rounded front spine along +Z)
        prof = [(-hx, -hz), (hx, -hz), (hx, hz * 0.88), (0.0, hz * 1.04), (-hx, hz * 0.88)]
        vb = [tmp.verts.new((px, -hy, pz)) for px, pz in prof]
        vt = [tmp.verts.new((px,  hy, pz)) for px, pz in prof]
        tmp.faces.new(list(reversed(vb)))
        tmp.faces.new(vt)
        for k in range(len(prof)):
            kn = (k + 1) % len(prof)
            tmp.faces.new([vb[k], vb[kn], vt[kn], vt[k]])
        uv_lay = tmp.loops.layers.uv.new("UVMap")
        u_lo = (spine_slot % 8) / 8.0 + 0.015
        u_hi = ((spine_slot % 8) + 1) / 8.0 - 0.015
        for f in tmp.faces:
            for lp in f.loops:
                u = u_lo + (u_hi - u_lo) * (lp.vert.co.x / max(s[0], 1e-4) + 0.5)
                v = lp.vert.co.y / max(s[1], 1e-4) + 0.5
                lp[uv_lay].uv = (max(u_lo, min(u_hi, u)), max(0.02, min(0.98, v)))
        xf = Matrix.Translation(Vector(c)) @ (rot if rot is not None else Matrix.Identity(4))
        bmesh.ops.transform(tmp, matrix=xf, verts=tmp.verts[:])
        self._merge(tmp, "books_atlas", smooth=False, custom_uv=True)

    def finalize(self, mat, ground_min_y=False):
        """Triangulates, sets sharp edge splits, optionally snaps min_y=0.0, returns Blender Object."""
        if ground_min_y and len(self.bm.verts) > 0:
            # Blender Z == Godot Y
            low_z = min(v.co.z for v in self.bm.verts)
            for v in self.bm.verts:
                v.co.z -= low_z
        self.bm.normal_update()
        bmesh.ops.triangulate(self.bm, faces=self.bm.faces[:])
        for f in self.bm.faces:
            f.material_index = 0
        tris = len(self.bm.faces)

        me = bpy.data.meshes.new(self.name)
        self.bm.to_mesh(me)
        self.bm.free()
        me.materials.append(mat)
        me.validate()

        ob = bpy.data.objects.new(self.name, me)
        bpy.context.scene.collection.objects.link(ob)
        return ob, tris


# =============================================================================
# 3. ALL 39 SCULPTED PHOTOREALISTIC FURNITURE ARCHETYPES
# =============================================================================

def build_sofa():
    """L-shaped mid-century sectional sofa: plump cushions, angled backs, throw pillows, oak plinth & splayed legs."""
    m = SculptMesh("Sofas")
    # Recessed oak base plinth under L-footprint (y: 0.11..0.19)
    m.bevel_box((0.0, 0.155, -0.32), (2.20, 0.09, 0.84), "wood_walnut", bevel=0.012)
    m.bevel_box((-0.72, 0.155, 0.38), (0.76, 0.09, 0.68), "wood_walnut", bevel=0.012)
    # 6 splayed tapered oak legs (min_y = 0.0)
    leg_pts = [
        ((-1.06, 0.0, -0.71), (-1.01, 0.13, -0.66)),
        (( 1.06, 0.0, -0.71), ( 1.01, 0.13, -0.66)),
        (( 1.06, 0.0,  0.07), ( 1.01, 0.13,  0.03)),
        ((-0.34, 0.0,  0.71), (-0.37, 0.13,  0.66)),
        ((-1.06, 0.0,  0.71), (-1.01, 0.13,  0.66)),
        (( 0.00, 0.0, -0.71), ( 0.00, 0.13, -0.66)),
    ]
    for p0, p1 in leg_pts:
        m.tapered_leg(p0, p1, 0.018, 0.028, "wood_walnut", segs=8)

    # Upholstered lower deck frame (beveled softly)
    m.bevel_box((0.0, 0.27, -0.315), (2.24, 0.16, 0.88), "fabric_weave", bevel=0.028, segs=2, smooth=True)
    m.bevel_box((-0.72, 0.27, 0.41), (0.80, 0.16, 0.66), "fabric_weave", bevel=0.028, segs=2, smooth=True)

    # Sculpted curved/flared outer backrest shell (slightly reclined)
    m.bevel_box((0.0, 0.56, -0.67), (2.24, 0.52, 0.17), "fabric_weave", bevel=0.038, segs=2,
                rot=rot_xyz(-0.11, 0.0, 0.0), smooth=True)

    # Sculpted rolled/flared armrests (left chaise side + right side)
    m.bevel_box((-1.05, 0.49, -0.01), (0.17, 0.34, 1.48), "fabric_weave", bevel=0.048, segs=2,
                rot=rot_xyz(0.0, 0.0, 0.06), smooth=True)
    m.bevel_box((1.05, 0.49, -0.315), (0.17, 0.34, 0.88), "fabric_weave", bevel=0.048, segs=2,
                rot=rot_xyz(0.0, 0.0, -0.06), smooth=True)

    # 3 plump multi-cushion seats with crisp gaps & welting seams
    m.cushion((-0.65, 0.43, 0.09), (0.66, 0.17, 1.30), "fabric_weave", puff=0.14, pinch=0.16, segs=(4, 2, 5))
    m.cushion(( 0.02, 0.43, -0.21), (0.64, 0.17, 0.70), "fabric_weave", puff=0.15, pinch=0.16, segs=(4, 2, 4))
    m.cushion(( 0.66, 0.43, -0.21), (0.62, 0.17, 0.70), "fabric_weave", puff=0.15, pinch=0.16, segs=(4, 2, 4))

    # 3 plush angled back cushions
    back_rot = rot_xyz(-0.20, 0.0, 0.0)
    m.cushion((-0.65, 0.67, -0.52), (0.63, 0.39, 0.18), "fabric_weave", puff=0.16, pinch=0.14, segs=(4, 3, 2), rot=back_rot)
    m.cushion(( 0.02, 0.67, -0.52), (0.63, 0.39, 0.18), "fabric_weave", puff=0.16, pinch=0.14, segs=(4, 3, 2), rot=back_rot)
    m.cushion(( 0.66, 0.67, -0.52), (0.61, 0.39, 0.18), "fabric_weave", puff=0.16, pinch=0.14, segs=(4, 3, 2), rot=back_rot)

    # 2 sculpted angled plush throw pillows tucked into the corners
    m.cushion((-0.82, 0.64, -0.35), (0.34, 0.32, 0.13), "fabric_pillow", puff=0.22, pinch=0.20, segs=(3, 3, 2),
              rot=rot_xyz(-0.24, 0.52, 0.12))
    m.cushion(( 0.82, 0.64, -0.35), (0.34, 0.32, 0.13), "fabric_pillow", puff=0.22, pinch=0.20, segs=(3, 3, 2),
              rot=rot_xyz(-0.24, -0.52, -0.12))
    return m


def build_loveseat():
    """2-seat mid-century loveseat: twin plump cushions, plush backs, flared arms, throw pillows, splayed legs."""
    m = SculptMesh("Loveseats")
    m.bevel_box((0.0, 0.16, 0.0), (1.50, 0.08, 0.80), "wood_walnut", bevel=0.010)
    for sx in (-1.0, 1.0):
        for sz in (-1.0, 1.0):
            m.tapered_leg((sx * 0.72, 0.0, sz * 0.38), (sx * 0.67, 0.14, sz * 0.34), 0.017, 0.026, "wood_walnut", segs=8)
    m.bevel_box((0.0, 0.27, 0.0), (1.54, 0.16, 0.84), "fabric_weave", bevel=0.026, segs=2, smooth=True)
    m.bevel_box((0.0, 0.56, -0.34), (1.54, 0.50, 0.16), "fabric_weave", bevel=0.036, segs=2,
                rot=rot_xyz(-0.12, 0.0, 0.0), smooth=True)
    for sx in (-1.0, 1.0):
        m.bevel_box((sx * 0.70, 0.49, 0.0), (0.16, 0.33, 0.84), "fabric_weave", bevel=0.046, segs=2,
                    rot=rot_xyz(0.0, 0.0, -sx * 0.06), smooth=True)
    for sx in (-1.0, 1.0):
        m.cushion((sx * 0.31, 0.43, 0.06), (0.60, 0.16, 0.68), "fabric_weave", puff=0.15, pinch=0.16, segs=(4, 2, 4))
        m.cushion((sx * 0.31, 0.66, -0.21), (0.58, 0.37, 0.17), "fabric_weave", puff=0.16, pinch=0.14, segs=(3, 3, 2),
                  rot=rot_xyz(-0.20, 0.0, 0.0))
        m.cushion((sx * 0.50, 0.62, -0.05), (0.28, 0.28, 0.12), "fabric_pillow", puff=0.22, pinch=0.20, segs=(3, 2, 2),
                  rot=rot_xyz(-0.22, -sx * 0.55, -sx * 0.12))
    return m


def build_armchair():
    """Sculpted mid-century lounge armchair with contoured flared arms, plump cushion, pillow & tapered legs."""
    m = SculptMesh("Armchairs")
    m.bevel_box((0.0, 0.165, 0.0), (0.76, 0.075, 0.76), "wood_walnut", bevel=0.010)
    for sx in (-1.0, 1.0):
        for sz in (-1.0, 1.0):
            m.tapered_leg((sx * 0.37, 0.0, sz * 0.37), (sx * 0.32, 0.15, sz * 0.32), 0.016, 0.025, "wood_walnut", segs=8)
    m.bevel_box((0.0, 0.27, 0.0), (0.80, 0.15, 0.80), "fabric_weave", bevel=0.026, segs=2, smooth=True)
    m.bevel_box((0.0, 0.57, -0.32), (0.80, 0.52, 0.16), "fabric_weave", bevel=0.038, segs=2,
                rot=rot_xyz(-0.14, 0.0, 0.0), smooth=True)
    for sx in (-1.0, 1.0):
        m.bevel_box((sx * 0.34, 0.49, 0.0), (0.15, 0.32, 0.80), "fabric_weave", bevel=0.045, segs=2,
                    rot=rot_xyz(0.0, 0.0, -sx * 0.08), smooth=True)
    m.cushion((0.0, 0.43, 0.05), (0.54, 0.16, 0.64), "fabric_weave", puff=0.16, pinch=0.16, segs=(4, 2, 4))
    m.cushion((0.0, 0.66, -0.20), (0.53, 0.38, 0.17), "fabric_weave", puff=0.16, pinch=0.14, segs=(3, 3, 2),
              rot=rot_xyz(-0.22, 0.0, 0.0))
    m.cushion((-0.14, 0.60, -0.06), (0.26, 0.24, 0.11), "fabric_pillow", puff=0.22, pinch=0.20, segs=(3, 2, 2),
              rot=rot_xyz(-0.25, 0.38, 0.14))
    return m


def build_coffee_table():
    """Mid-century beveled walnut coffee table with chamfered surfboard top, lower shelf, splayed legs & tabletop decor."""
    m = SculptMesh("CoffeeTables")
    # Rounded-corner chamfered top (y: 0.385..0.425)
    m.super_loft([
        (0.0, 0.385, 0.0, 0.505, 0.255, 5.0),
        (0.0, 0.398, 0.0, 0.525, 0.275, 5.0),
        (0.0, 0.418, 0.0, 0.525, 0.275, 5.0),
        (0.0, 0.425, 0.0, 0.515, 0.265, 5.0),
    ], "wood_tintable", segs=20)
    # Recessed underside apron & lower slatted magazine shelf
    m.bevel_box((0.0, 0.360, 0.0), (0.86, 0.048, 0.38), "wood_tintable", bevel=0.006)
    m.bevel_box((0.0, 0.155, 0.0), (0.84, 0.022, 0.36), "wood_tintable", bevel=0.006)
    # 4 splayed tapered legs
    for sx in (-1.0, 1.0):
        for sz in (-1.0, 1.0):
            m.tapered_leg((sx * 0.46, 0.0, sz * 0.22), (sx * 0.40, 0.39, sz * 0.18), 0.015, 0.024, "wood_tintable", segs=8)
    # Art book stack + sculpted ceramic mug with handle on top
    m.book_box((-0.20, 0.440, 0.03), (0.26, 0.028, 0.19), 1, rot=rot_xyz(0.0, 0.12, 0.0))
    m.book_box((-0.19, 0.466, 0.02), (0.22, 0.022, 0.16), 3, rot=rot_xyz(0.0, -0.08, 0.0))
    # Ceramic mug + saucer
    m.lathe([(0.0, 0.0), (0.042, 0.002), (0.052, 0.012), (0.042, 0.012), (0.040, 0.010)],
            (0.24, 0.425, -0.02), "porcelain", segs=12)
    m.lathe([(0.032, 0.010), (0.039, 0.028), (0.041, 0.085), (0.038, 0.095), (0.034, 0.092), (0.033, 0.022)],
            (0.24, 0.425, -0.02), "porcelain", segs=12)
    m.tube([(0.278, 0.498, -0.02), (0.302, 0.494, -0.02), (0.304, 0.466, -0.02), (0.278, 0.456, -0.02)],
           0.0055, "porcelain", segs=6)
    return m


def build_tv():
    """Mid-century walnut credenza (slatted doors, brass pulls, open media bay, receiver, soundbar) + 55" 4K flatscreen on V-stand."""
    m = SculptMesh("TVs")
    # Credenza body (y: 0.13..0.46, w=1.48, d=0.42)
    # 4 splayed tapered legs with brass foot ferrules
    for sx in (-1.0, 1.0):
        for sz in (-1.0, 1.0):
            m.tapered_leg((sx * 0.68, 0.0, sz * 0.17), (sx * 0.665, 0.042, sz * 0.16), 0.014, 0.017, "brass", segs=8)
            m.tapered_leg((sx * 0.665, 0.040, sz * 0.16), (sx * 0.63, 0.14, sz * 0.14), 0.017, 0.024, "wood_walnut", segs=8)
    # Top, bottom, back, outer sides, inner dividers (leaving open center media bay!)
    m.bevel_box((0.0, 0.448, 0.0), (1.48, 0.026, 0.42), "wood_walnut", bevel=0.006)
    m.bevel_box((0.0, 0.142, 0.0), (1.46, 0.024, 0.40), "wood_walnut", bevel=0.005)
    m.bevel_box((0.0, 0.295, -0.19), (1.44, 0.29, 0.020), "wood_walnut", bevel=0.003)
    for sx in (-1.0, 1.0):
        m.bevel_box((sx * 0.722, 0.295, 0.0), (0.024, 0.29, 0.40), "wood_walnut", bevel=0.005)
        m.bevel_box((sx * 0.255, 0.295, 0.0), (0.020, 0.28, 0.38), "wood_walnut", bevel=0.003)
        # Beveled cabinet doors with vertical fluted slats & brass bar pull
        door_x = sx * 0.488
        m.shaker_door(door_x, 0.295, 0.198, 0.435, 0.275, 0.018, 0.036, "wood_walnut", "brass",
                      ("bar_v", door_x - sx * 0.165, 0.295, 0.095), facing_z=1.0)
        for k in (-1, 0, 1):
            m.bevel_box((door_x + k * 0.075, 0.295, 0.205), (0.012, 0.21, 0.008), "wood_walnut", bevel=0.002)
    # Center open shelf + matte-black AV receiver / console
    m.bevel_box((0.0, 0.295, -0.01), (0.49, 0.018, 0.36), "wood_walnut", bevel=0.003)
    m.bevel_box((0.0, 0.202, 0.02), (0.41, 0.088, 0.29), "matte_black", bevel=0.008)
    m.bevel_box((-0.14, 0.202, 0.168), (0.034, 0.034, 0.012), "chrome", bevel=0.005)
    m.bevel_box((0.14, 0.202, 0.168), (0.034, 0.034, 0.012), "chrome", bevel=0.005)
    m.bevel_box((0.0, 0.205, 0.167), (0.14, 0.032, 0.006), "dark_glass", bevel=0.002)

    # Sleek cylindrical soundbar sitting at front of credenza top
    m.lathe([(0.028, -0.34), (0.031, -0.32), (0.031, 0.32), (0.028, 0.34)],
            (0.0, 0.488, 0.115), "matte_black", segs=12, axis="X")

    # Sculpted V-stand pedestal supporting the 55" 4K flatscreen
    m.bevel_box((0.0, 0.468, -0.055), (0.42, 0.014, 0.19), "matte_black", bevel=0.005)
    m.tube([(-0.22, 0.468, 0.02), (-0.11, 0.505, -0.055), (0.0, 0.545, -0.065),
            (0.11, 0.505, -0.055), (0.22, 0.468, 0.02)], 0.012, "matte_black", segs=6)
    m.bevel_box((0.0, 0.555, -0.068), (0.12, 0.16, 0.022), "matte_black", bevel=0.005)

    # Ultra-thin-bezel 55" 4K flatscreen TV (screen front plane matches TVScreens: x -0.61..0.61, y 0.54..1.23, z=-0.021)
    # Chamfered contoured rear electronics housing (slim upper panel + tapered lower bulge)
    m.bevel_box((0.0, 0.885, -0.039), (1.258, 0.728, 0.024), "matte_black", bevel=0.006)
    m.bevel_box((0.0, 0.760, -0.062), (0.98, 0.36, 0.030), "matte_black", bevel=0.012)
    # 4 crisp ultra-thin front bezel rails framing the active glass (leaving front recess at z=-0.024)
    m.bevel_box((0.0, 1.240, -0.025), (1.258, 0.020, 0.010), "matte_black", bevel=0.003)
    m.bevel_box((0.0, 0.526, -0.025), (1.258, 0.028, 0.010), "matte_black", bevel=0.003)
    for sx in (-1.0, 1.0):
        m.bevel_box((sx * 0.620, 0.885, -0.025), (0.018, 0.710, 0.010), "matte_black", bevel=0.003)
    # Dark glass backing behind TVScreens (sits at z=-0.026 so TVScreens at z=-0.021 never z-fights)
    m.raw_quad_box((0.0, 0.885, -0.027), (1.222, 0.692, 0.004), "dark_glass")
    return m


def build_tv_screen():
    """Exact active broadcast screen quad matching TV_SHADER UV formula in detailed_building_interiors.gd."""
    m = SculptMesh("TVScreens")
    m.raw_quad_box((0.0, 0.885, -0.021), (1.22, 0.69, 0.004), "dark_glass")
    return m


def build_floor_lamp():
    """Turned walnut & satin brass floor lamp with stepped weighted base, slender stem & socket collar."""
    m = SculptMesh("FloorLamps")
    # Stepped turned weighted base (y: 0..0.06)
    m.lathe([
        (0.155, 0.000), (0.155, 0.014), (0.145, 0.024), (0.115, 0.030),
        (0.088, 0.042), (0.042, 0.052), (0.024, 0.064), (0.016, 0.075),
    ], (0.0, 0.0, 0.0), "wood_walnut", segs=18)
    # Brass collar accents & slender stem up to socket inside shade (y: 0.07..1.44)
    m.lathe([
        (0.022, 0.072), (0.026, 0.086), (0.014, 0.105),
        (0.012, 0.720), (0.019, 0.735), (0.019, 0.755), (0.012, 0.770),
        (0.012, 1.300), (0.022, 1.325), (0.024, 1.370), (0.018, 1.390),
    ], (0.0, 0.0, 0.0), "brass", segs=12)
    # Warm frosted bulb inside shade
    m.lathe([(0.016, 1.390), (0.030, 1.415), (0.032, 1.445), (0.020, 1.468), (0.0, 1.474)],
            (0.0, 0.0, 0.0), "porcelain", segs=10)
    return m


def build_table_lamp():
    """Turned glazed ceramic gourd bedside lamp resting flush on Nightstands at (-0.09, 0.5525, -0.05)."""
    m = SculptMesh("TableLamps")
    ox, oy, oz = -0.09, 0.5525, -0.05
    # Small walnut plinth ring
    m.lathe([(0.056, 0.0), (0.056, 0.012), (0.048, 0.018)], (ox, oy, oz), "wood_walnut", segs=14)
    # Turned sculptural ceramic gourd body (neutral bright porcelain so TINTS["TableLamps"] colors it richly!)
    m.lathe([
        (0.044, 0.016), (0.062, 0.045), (0.072, 0.082), (0.068, 0.118),
        (0.048, 0.148), (0.026, 0.168), (0.022, 0.180),
    ], (ox, oy, oz), "porcelain", segs=16)
    # Satin brass neck collar & socket stem
    m.lathe([(0.024, 0.178), (0.020, 0.195), (0.011, 0.210), (0.011, 0.255), (0.018, 0.275), (0.014, 0.295)],
            (ox, oy, oz), "brass", segs=10)
    return m


def build_lamp_shade():
    """Tapered woven fabric empire/drum lamp shade (bottom at y=1.32, height=0.27) with rolled rims."""
    m = SculptMesh("LampShades")
    # Closed manifold double-walled drum shade (outer + inner surface so normals never flip)
    m.lathe([
        (0.200, 1.320), (0.204, 1.326), (0.198, 1.334),
        (0.146, 1.580), (0.148, 1.586), (0.142, 1.590),
        (0.138, 1.584), (0.192, 1.330), (0.196, 1.320),
    ], (0.0, 0.0, 0.0), "lamp_linen", segs=18, closed_loop=True)
    # 3 slim brass spider spokes near top
    for k in range(3):
        a = TAU * k / 3.0
        m.tube([(0.0, 1.535, 0.0), (0.148 * math.cos(a), 1.535, 0.148 * math.sin(a))], 0.003, "brass", segs=4, cap_ends=False)
    return m


def build_bookshelf():
    """Crown-molded walnut bookcase packed with varied-height, varied-depth tilted hardcover books & ceramic decor."""
    m = SculptMesh("Bookshelves")
    # Base plinth + crown-molded top cornice (w=0.95, d=0.34, h=1.92)
    m.bevel_box((0.0, 0.045, 0.0), (0.93, 0.09, 0.32), "wood_walnut", bevel=0.006)
    m.bevel_box((0.0, 1.885, 0.005), (0.95, 0.042, 0.34), "wood_walnut", bevel=0.009)
    m.bevel_box((0.0, 1.912, 0.008), (0.95, 0.020, 0.34), "wood_walnut", bevel=0.005)
    # Beveled side stiles & recessed back panel
    for sx in (-1.0, 1.0):
        m.bevel_box((sx * 0.445, 0.96, 0.0), (0.036, 1.82, 0.31), "wood_walnut", bevel=0.006)
    m.bevel_box((0.0, 0.96, -0.145), (0.87, 1.82, 0.018), "wood_walnut", bevel=0.002)

    # 5 shelves with varied tilted hardcover books + sculpted ceramic vases & framed decor
    shelf_ys = [0.09, 0.45, 0.81, 1.17, 1.53]
    for sh, sy in enumerate(shelf_ys):
        m.bevel_box((0.0, sy, 0.005), (0.87, 0.028, 0.305), "wood_walnut", bevel=0.005)
        y_top = sy + 0.014
        x_cur = -0.395
        idx = 0
        while x_cur < 0.365:
            h_hash = (sh * 13 + idx * 7) % 11
            if (idx + sh * 2) % 6 == 4 and x_cur < 0.28:
                # Ceramic decor vase or bowl gap
                if (sh + idx) % 2 == 0:
                    m.lathe([(0.028, 0.0), (0.052, 0.055), (0.046, 0.125), (0.026, 0.165), (0.032, 0.185)],
                            (x_cur + 0.065, y_top, 0.02), "porcelain", segs=10)
                else:
                    # Horizontal stacked books
                    m.book_box((x_cur + 0.08, y_top + 0.018, 0.01), (0.14, 0.034, 0.19), (sh + idx) % 8)
                    m.book_box((x_cur + 0.08, y_top + 0.050, 0.02), (0.12, 0.028, 0.17), (sh + idx + 3) % 8,
                               rot=rot_xyz(0.0, 0.12, 0.0))
                x_cur += 0.175
            else:
                bw = 0.036 + 0.016 * (h_hash % 3)
                bh = 0.19 + 0.022 * (h_hash % 5)
                bd = 0.17 + 0.018 * ((h_hash + sh) % 4)
                tilt = 0.18 if (idx == 0 and sh % 2 == 1) else (-0.16 if (x_cur > 0.30 and sh % 2 == 0) else 0.0)
                bx = x_cur + bw * 0.5 + (0.02 if tilt != 0.0 else 0.0)
                if bx + bw * 0.5 < 0.41:
                    m.book_box((bx, y_top + bh * 0.5, -0.01 + 0.015 * ((idx + sh) % 3)),
                               (bw, bh, bd), (idx * 3 + sh * 2) % 8, rot=rot_xyz(0.0, 0.0, tilt))
                x_cur += bw + 0.008 + (0.03 if tilt != 0.0 else 0.0)
            idx += 1
    return m


def build_console_table():
    """Mid-century entryway console table with beveled top, twin drawers, brass knobs, lower shelf & glazed ceramic vase."""
    m = SculptMesh("ConsoleTables")
    m.bevel_box((0.0, 0.768, 0.0), (1.00, 0.028, 0.34), "wood_walnut", bevel=0.008)
    m.bevel_box((0.0, 0.692, 0.0), (0.93, 0.124, 0.29), "wood_walnut", bevel=0.006)
    m.bevel_box((0.0, 0.220, 0.0), (0.88, 0.022, 0.25), "wood_walnut", bevel=0.005)
    for sx in (-1.0, 1.0):
        m.shaker_door(sx * 0.225, 0.692, 0.148, 0.42, 0.105, 0.014, 0.022, "wood_walnut", "brass",
                      ("knob", sx * 0.225, 0.692, 0.0), facing_z=1.0)
        for sz in (-1.0, 1.0):
            m.tapered_leg((sx * 0.46, 0.0, sz * 0.135), (sx * 0.43, 0.755, sz * 0.12), 0.013, 0.021, "wood_walnut", segs=8)
    # Sculpted porcelain vase & brass catch-all tray
    m.lathe([(0.042, 0.0), (0.072, 0.075), (0.064, 0.155), (0.034, 0.205), (0.042, 0.225)],
            (0.29, 0.782, -0.02), "porcelain", segs=14)
    m.lathe([(0.0, 0.0), (0.085, 0.002), (0.105, 0.018), (0.082, 0.016)],
            (-0.26, 0.782, 0.02), "brass", segs=14, rx_scale=1.25, rz_scale=0.80)
    return m


def build_dining_table():
    """Solid-wood chamfered dining table with beveled underside, recessed apron, tapered legs & stoneware centerpiece bowl."""
    m = SculptMesh("DiningTables")
    # Chamfered beveled solid-wood tabletop (y: 0.718..0.760)
    m.super_loft([
        (0.0, 0.718, 0.0, 0.725, 0.405, 7.0),
        (0.0, 0.735, 0.0, 0.750, 0.430, 7.0),
        (0.0, 0.754, 0.0, 0.750, 0.430, 7.0),
        (0.0, 0.760, 0.0, 0.742, 0.422, 7.0),
    ], "wood_tintable", segs=24)
    # Recessed apron frame
    m.bevel_box((0.0, 0.678, 0.0), (1.32, 0.080, 0.68), "wood_tintable", bevel=0.008)
    # 4 tapered slightly splayed solid-wood legs
    for sx in (-1.0, 1.0):
        for sz in (-1.0, 1.0):
            m.tapered_leg((sx * 0.66, 0.0, sz * 0.35), (sx * 0.62, 0.72, sz * 0.31), 0.022, 0.036, "wood_tintable", segs=8)
    # Sculpted stoneware centerpiece bowl
    m.lathe([
        (0.0, 0.0), (0.075, 0.0), (0.125, 0.030), (0.155, 0.078),
        (0.146, 0.082), (0.112, 0.036), (0.060, 0.012), (0.0, 0.012),
    ], (0.0, 0.760, 0.0), "porcelain", segs=16)
    return m


def build_cafe_table():
    """Beveled round bistro cafe table on turned cast-iron pedestal column with sculpted cup & saucer."""
    m = SculptMesh("CafeTables")
    # Beveled round wooden tabletop (r=0.35, y=0.715..0.752)
    m.lathe([
        (0.325, 0.715), (0.350, 0.726), (0.350, 0.746), (0.342, 0.752),
    ], (0.0, 0.0, 0.0), "wood_tintable", segs=24)
    # Turned cast-iron pedestal base & fluted column
    m.lathe([
        (0.220, 0.000), (0.220, 0.018), (0.185, 0.038), (0.085, 0.075),
        (0.048, 0.115), (0.032, 0.150), (0.030, 0.675), (0.065, 0.700), (0.130, 0.715),
    ], (0.0, 0.0, 0.0), "matte_black", segs=16)
    # Ceramic espresso cup & saucer
    m.lathe([(0.0, 0.0), (0.055, 0.004), (0.068, 0.014), (0.048, 0.012)], (0.08, 0.752, 0.05), "porcelain", segs=12)
    m.lathe([(0.030, 0.010), (0.040, 0.045), (0.042, 0.080), (0.036, 0.082), (0.028, 0.024)],
            (0.08, 0.752, 0.05), "porcelain", segs=12)
    return m


def build_chair():
    """Mid-century ergonomic dining chair: scooped seat pan, curved arched backrest, splayed legs & rungs."""
    m = SculptMesh("Chairs")
    # Slightly scooped rounded seat pan (y: 0.43..0.465)
    m.cushion((0.0, 0.448, 0.015), (0.43, 0.044, 0.43), "wood_tintable", puff=0.05, pinch=0.10, segs=(4, 2, 4), crown=-0.12)
    # 4 splayed tapered legs
    m.tapered_leg((-0.185, 0.0,  0.195), (-0.165, 0.44,  0.165), 0.013, 0.020, "wood_tintable", segs=8)
    m.tapered_leg(( 0.185, 0.0,  0.195), ( 0.165, 0.44,  0.165), 0.013, 0.020, "wood_tintable", segs=8)
    m.tapered_leg((-0.195, 0.0, -0.215), (-0.165, 0.44, -0.175), 0.013, 0.020, "wood_tintable", segs=8)
    m.tapered_leg(( 0.195, 0.0, -0.215), ( 0.165, 0.44, -0.175), 0.013, 0.020, "wood_tintable", segs=8)
    # Side & rear H-stretchers
    for sx in (-1.0, 1.0):
        m.tapered_leg((sx * 0.18, 0.18, -0.19), (sx * 0.175, 0.18, 0.175), 0.010, 0.010, "wood_tintable", segs=6)
    m.tapered_leg((-0.175, 0.18, 0.0), (0.175, 0.18, 0.0), 0.010, 0.010, "wood_tintable", segs=6)
    # Swept rear stiles rising smoothly behind the seat
    for sx in (-1.0, 1.0):
        m.tube([
            (sx * 0.165, 0.44, -0.175),
            (sx * 0.172, 0.68, -0.205),
            (sx * 0.180, 0.90, -0.228),
        ], 0.016, "wood_tintable", segs=8, r_end=0.013)
    # Curved ergonomic arched upper & lower backrest slats
    for y_bar, z_bar, r_bar in ((0.86, -0.225, 0.022), (0.69, -0.205, 0.018)):
        pts = []
        for k in range(7):
            t = -1.0 + 2.0 * k / 6.0
            pts.append((t * 0.185, y_bar + 0.014 * (1.0 - t * t), z_bar + 0.036 * (t * t)))
        m.tube(pts, r_bar, "wood_tintable", segs=8)
    return m


def build_stool():
    """Contoured mid-century bar/counter stool: dished round seat, 4 splayed oak legs & dark steel foot ring."""
    m = SculptMesh("Stools")
    # Rounded contoured dished circular seat (y: 0.635..0.680)
    m.lathe([
        (0.155, 0.635), (0.185, 0.648), (0.188, 0.670), (0.175, 0.680),
        (0.120, 0.675), (0.045, 0.670), (0.0, 0.669),
    ], (0.0, 0.0, 0.0), "wood_tintable", segs=18)
    # 4 splayed tapered wooden legs
    for k in range(4):
        a = PI * 0.25 + k * PI * 0.5
        ca, sa = math.cos(a), math.sin(a)
        m.tapered_leg((ca * 0.185, 0.0, sa * 0.185), (ca * 0.125, 0.645, sa * 0.125), 0.013, 0.020, "wood_tintable", segs=8)
    # Dark steel circular foot-rest ring
    ring_pts = [(0.162 * math.cos(TAU * k / 16), 0.23, 0.162 * math.sin(TAU * k / 16)) for k in range(17)]
    m.tube(ring_pts, 0.009, "matte_black", segs=6, cap_ends=False)
    return m


def build_kitchen_counter():
    """60cm Shaker kitchen base cabinet: overhanging beveled stone lip, backsplash, recessed drawer + door & pulls."""
    m = SculptMesh("KitchenCounters")
    # Toe-kick plinth (recessed front)
    m.bevel_box((0.0, 0.050, -0.035), (0.596, 0.100, 0.51), "matte_black", bevel=0.004)
    # Cabinet carcass (y: 0.10..0.86)
    m.bevel_box((0.0, 0.480, -0.015), (0.598, 0.760, 0.55), "wood_tintable", bevel=0.005)
    # Recessed Shaker top drawer + lower door with brushed stainless bar pulls
    m.shaker_door(0.0, 0.765, 0.268, 0.562, 0.148, 0.018, 0.028, "wood_tintable", "stainless",
                  ("bar_h", 0.0, 0.765, 0.12), facing_z=1.0)
    m.shaker_door(0.0, 0.395, 0.268, 0.562, 0.555, 0.018, 0.045, "wood_tintable", "stainless",
                  ("bar_v", 0.215, 0.54, 0.12), facing_z=1.0)
    # Overhanging beveled stone countertop (EXACT top y = 0.900!) + backsplash
    m.bevel_box((0.0, 0.880, 0.0), (0.600, 0.040, 0.620), "stone_counter", bevel=0.006)
    m.bevel_box((0.0, 0.950, -0.298), (0.600, 0.100, 0.022), "stone_counter", bevel=0.004)
    return m


def build_kitchen_sink():
    """90cm Shaker sink base cabinet with dual doors & beveled stone countertop featuring true 3D cutout for recessed basin."""
    m = SculptMesh("KitchenSinks")
    m.bevel_box((0.0, 0.050, -0.035), (0.896, 0.100, 0.51), "matte_black", bevel=0.004)
    # Lower carcass stops at y=0.70 so recessed stainless basin (SinkFixtures y=0.728..0.90) drops cleanly inside!
    m.bevel_box((0.0, 0.400, -0.015), (0.898, 0.600, 0.55), "wood_tintable", bevel=0.005)
    # Side & back upper walls around open sink bay (y: 0.70..0.86)
    for sx in (-1.0, 1.0):
        m.bevel_box((sx * 0.415, 0.780, -0.015), (0.068, 0.160, 0.55), "wood_tintable", bevel=0.004)
    m.bevel_box((0.0, 0.780, -0.255), (0.896, 0.160, 0.070), "wood_tintable", bevel=0.004)
    # False top apron panel + twin recessed Shaker doors
    m.bevel_box((0.0, 0.785, 0.258), (0.86, 0.130, 0.032), "wood_tintable", bevel=0.004)
    for sx in (-1.0, 1.0):
        m.shaker_door(sx * 0.218, 0.415, 0.268, 0.422, 0.595, 0.018, 0.045, "wood_tintable", "stainless",
                      ("bar_v", sx * 0.055, 0.58, 0.12), facing_z=1.0)
    # Overhanging beveled stone countertop built as 4 perimeter slabs framing the recessed sink opening (x:-0.28..0.28, z:-0.16..0.20)
    m.bevel_box((0.0, 0.880, -0.235), (0.900, 0.040, 0.150), "stone_counter", bevel=0.005)
    m.bevel_box((0.0, 0.880,  0.255), (0.900, 0.040, 0.110), "stone_counter", bevel=0.005)
    for sx in (-1.0, 1.0):
        m.bevel_box((sx * 0.365, 0.880, 0.020), (0.170, 0.040, 0.370), "stone_counter", bevel=0.005)
    m.bevel_box((0.0, 0.950, -0.298), (0.900, 0.100, 0.022), "stone_counter", bevel=0.004)
    return m


def build_sink_fixture():
    """True 3D recessed stainless steel sink basin with drain strainer + arched gooseneck chrome faucet & lever."""
    m = SculptMesh("SinkFixtures")
    # Closed manifold drop-in brushed stainless rim + true sunken basin cavity (y: 0.728..0.905)
    m.super_loft([
        (0.0, 0.722, 0.02, 0.255, 0.155, 6.0),
        (0.0, 0.896, 0.02, 0.305, 0.205, 8.0),
        (0.0, 0.905, 0.02, 0.305, 0.205, 8.0),
        (0.0, 0.905, 0.02, 0.275, 0.175, 8.0),
        (0.0, 0.735, 0.02, 0.250, 0.150, 6.0),
    ], "stainless", segs=20, cap_bot=True, cap_top=True)
    # Drain basket
    m.lathe([(0.048, 0.732), (0.048, 0.738), (0.025, 0.736)], (0.0, 0.0, 0.02), "chrome", segs=12)
    # Faucet deck escutcheon plate
    m.bevel_box((0.0, 0.908, -0.225), (0.20, 0.016, 0.058), "chrome", bevel=0.005)
    # Arched gooseneck chrome faucet spout
    spout_pts = [
        (0.0, 0.912, -0.225), (0.0, 1.075, -0.225), (0.0, 1.155, -0.210),
        (0.0, 1.205, -0.155), (0.0, 1.212, -0.095), (0.0, 1.175, -0.052), (0.0, 1.125, -0.042),
    ]
    m.tube(spout_pts, 0.013, "chrome", segs=10, r_end=0.011)
    # Side mixer handle & nozzle aerator ring
    m.lathe([(0.022, 0.912), (0.020, 0.985), (0.016, 0.995)], (0.0, 0.0, -0.225), "chrome", segs=10)
    m.tube([(0.020, 0.960, -0.225), (0.072, 0.960, -0.225), (0.088, 0.995, -0.200)], 0.007, "chrome", segs=6)
    return m


def build_upper_cabinet():
    """Wall-mounted upper Shaker kitchen cabinet (y: 1.44..2.18) with crown molding & twin beveled doors."""
    m = SculptMesh("UpperCabinets")
    m.bevel_box((0.0, 1.80, 0.0), (0.598, 0.72, 0.31), "wood_tintable", bevel=0.005)
    # Crown molding top & subtle under-cabinet light rail
    m.bevel_box((0.0, 2.172, 0.010), (0.600, 0.030, 0.34), "wood_tintable", bevel=0.006)
    m.bevel_box((0.0, 1.434, 0.004), (0.598, 0.018, 0.32), "wood_tintable", bevel=0.004)
    for sx in (-1.0, 1.0):
        m.shaker_door(sx * 0.146, 1.80, 0.160, 0.282, 0.688, 0.016, 0.036, "wood_tintable", "stainless",
                      ("bar_v", sx * 0.032, 1.54, 0.10), facing_z=1.0)
    return m


def build_kitchen_island():
    """Butcher-block overhanging kitchen island with 3 recessed Shaker cabinets, side paneling & ceramic fruit bowl."""
    m = SculptMesh("KitchenIslands")
    m.bevel_box((0.0, 0.050, 0.0), (1.40, 0.100, 0.56), "matte_black", bevel=0.004)
    m.bevel_box((0.0, 0.480, 0.0), (1.48, 0.760, 0.60), "wood_tintable", bevel=0.006)
    # 3 Shaker doors on kitchen-facing side (-Z)
    for k in (-1, 0, 1):
        dx = k * 0.475
        m.shaker_door(dx, 0.480, -0.305, 0.445, 0.68, 0.016, 0.042, "wood_tintable", "stainless",
                      ("bar_v", dx + 0.155, 0.58, 0.11), facing_z=-1.0)
    # Overhanging chamfered butcher-block oak countertop (y: 0.865..0.915)
    m.bevel_box((0.0, 0.890, 0.0), (1.60, 0.050, 0.80), "wood_oak_warm", bevel=0.010, segs=2, smooth=True)
    # Sculpted ceramic fruit bowl on top
    m.lathe([
        (0.0, 0.0), (0.068, 0.0), (0.118, 0.034), (0.140, 0.075),
        (0.132, 0.079), (0.105, 0.038), (0.055, 0.014), (0.0, 0.014),
    ], (0.36, 0.915, 0.0), "porcelain", segs=16)
    return m


def build_fridge():
    """Stainless steel French-door refrigerator: beveled dual doors, recessed ice/water alcove, bottom freezer & chrome handles."""
    m = SculptMesh("Fridges")
    # Main insulated steel cabinet body (w=0.84, h=1.76, d=0.66)
    m.bevel_box((0.0, 0.885, -0.04), (0.845, 1.77, 0.64), "matte_black", bevel=0.014)
    # Top hinge caps
    for sx in (-1.0, 1.0):
        m.bevel_box((sx * 0.37, 1.775, 0.24), (0.075, 0.024, 0.10), "matte_black", bevel=0.005)
    # Bottom pull-out freezer drawer (y: 0.05..0.64)
    m.bevel_box((0.0, 0.345, 0.312), (0.845, 0.590, 0.068), "stainless", bevel=0.016, segs=2, smooth=True)
    # Dual French upper doors (y: 0.66..1.76)
    m.bevel_box(( 0.214, 1.210, 0.312), (0.415, 1.100, 0.068), "stainless", bevel=0.016, segs=2, smooth=True)
    # Left French door built around recessed ice/water dispenser alcove (x:-0.214, y:1.10..1.38)
    m.bevel_box((-0.214, 1.575, 0.312), (0.415, 0.370, 0.068), "stainless", bevel=0.014, segs=2, smooth=True)
    m.bevel_box((-0.214, 0.875, 0.312), (0.415, 0.430, 0.068), "stainless", bevel=0.014, segs=2, smooth=True)
    m.bevel_box((-0.360, 1.240, 0.312), (0.123, 0.310, 0.068), "stainless", bevel=0.010)
    m.bevel_box((-0.068, 1.240, 0.312), (0.123, 0.310, 0.068), "stainless", bevel=0.010)
    # Recessed dark water/ice dispenser alcove, paddle & drip tray
    m.bevel_box((-0.214, 1.240, 0.292), (0.185, 0.310, 0.024), "matte_black", bevel=0.004)
    m.bevel_box((-0.214, 1.225, 0.308), (0.075, 0.120, 0.014), "dark_glass", bevel=0.003)
    m.bevel_box((-0.214, 1.355, 0.326), (0.140, 0.044, 0.010), "dark_glass", bevel=0.002)
    m.bevel_box((-0.214, 1.095, 0.322), (0.170, 0.014, 0.042), "stainless", bevel=0.003)

    # Dual vertical tubular chrome French-door handles + horizontal freezer bar handle
    for sx in (-1.0, 1.0):
        hx = sx * 0.042
        m.tube([(hx, 0.88, 0.342), (hx, 0.88, 0.376), (hx, 1.48, 0.376), (hx, 1.48, 0.342)], 0.011, "chrome", segs=8)
    m.tube([(-0.29, 0.565, 0.342), (-0.29, 0.565, 0.376), (0.29, 0.565, 0.376), (0.29, 0.565, 0.342)], 0.011, "chrome", segs=8)
    return m


def build_stove():
    """Freestanding stainless range: 4 circular cast-iron burner grates, oven window + tubular chrome handle, rear backsplash with 5 rotary dials."""
    m = SculptMesh("Stoves")
    # Main stainless/enamel chassis (w=0.755, d=0.61, y: 0..0.90)
    m.bevel_box((0.0, 0.450, -0.015), (0.752, 0.900, 0.595), "stainless", bevel=0.010)
    # Recessed black enamel cooktop pan (y: 0.896..0.908)
    m.bevel_box((0.0, 0.902, -0.010), (0.715, 0.014, 0.545), "matte_black", bevel=0.004)
    # 4 circular cast-iron burner grates (ring + cross bars + center burner cap, top at y=0.917 for StoveKettles!)
    for sx in (-1.0, 1.0):
        for sz, r_b in ((-0.16, 0.098), (0.14, 0.088)):
            bx = sx * 0.18
            # Outer cast-iron grate ring
            ring = [(bx + r_b * math.cos(TAU * k / 10), 0.914, sz + r_b * math.sin(TAU * k / 10)) for k in range(11)]
            m.tube(ring, 0.0055, "matte_black", segs=4, cap_ends=False)
            # Cross grate fingers
            m.raw_quad_box((bx, 0.914, sz), (r_b * 2.1, 0.007, 0.010), "matte_black")
            m.raw_quad_box((bx, 0.914, sz), (0.010, 0.007, r_b * 2.1), "matte_black")
            # Center gas burner head & dark cap
            m.lathe([(0.036, 0.905), (0.036, 0.914), (0.040, 0.916), (0.034, 0.918)], (bx, 0.0, sz), "matte_black", segs=10)

    # Angled rear control backsplash (y: 0.90..1.11, z=-0.285)
    m.bevel_box((0.0, 1.005, -0.292), (0.754, 0.215, 0.068), "stainless", bevel=0.010)
    m.bevel_box((0.0, 1.020, -0.256), (0.20, 0.068, 0.012), "dark_glass", bevel=0.003)
    # 5 sculpted rotary control dials across front bevel fascia (y=0.835, z=0.295)
    m.bevel_box((0.0, 0.840, 0.288), (0.746, 0.105, 0.036), "stainless", bevel=0.006, rot=rot_xyz(-0.18, 0.0, 0.0))
    for k in range(5):
        kx = -0.28 + 0.14 * k
        m.lathe([(0.022, 0.0), (0.021, 0.018), (0.017, 0.024)], (kx, 0.838, 0.302), "matte_black", segs=10, axis="Z")
        m.bevel_box((kx, 0.838, 0.324), (0.007, 0.032, 0.010), "chrome", bevel=0.002)

    # Oven door with recessed dark glass viewing window + tubular chrome bar handle
    m.bevel_box((0.0, 0.485, 0.292), (0.730, 0.560, 0.030), "stainless", bevel=0.008)
    m.bevel_box((0.0, 0.465, 0.305), (0.560, 0.355, 0.010), "matte_black", bevel=0.004)
    m.bevel_box((0.0, 0.465, 0.309), (0.500, 0.295, 0.006), "dark_glass", bevel=0.002)
    m.tube([(-0.30, 0.725, 0.304), (-0.30, 0.725, 0.342), (0.30, 0.725, 0.342), (0.30, 0.725, 0.304)], 0.011, "chrome", segs=8)
    # Lower storage/broiler drawer
    m.bevel_box((0.0, 0.105, 0.292), (0.730, 0.180, 0.026), "stainless", bevel=0.007)
    return m


def build_stove_kettle():
    """Sculpted enamel dome stovetop whistling kettle seated on rear-left stove burner (-0.18, 0.917, -0.16)."""
    m = SculptMesh("StoveKettles")
    ox, oy, oz = -0.18, 0.917, -0.16
    # Rounded dome enamel body (porcelain tile -> tints cleanly with TINTS["StoveKettles"]!)
    m.lathe([
        (0.088, 0.000), (0.098, 0.022), (0.095, 0.062), (0.078, 0.095),
        (0.046, 0.118), (0.044, 0.126),
    ], (ox, oy, oz), "porcelain", segs=16)
    # Chrome lid & dark phenolic lid knob
    m.lathe([(0.044, 0.122), (0.036, 0.132), (0.012, 0.136)], (ox, oy, oz), "chrome", segs=12)
    m.lathe([(0.008, 0.134), (0.015, 0.146), (0.012, 0.156)], (ox, oy, oz), "matte_black", segs=10)
    # Curved pouring spout + whistle cap
    m.tube([(ox + 0.078, oy + 0.052, oz), (ox + 0.108, oy + 0.088, oz), (ox + 0.125, oy + 0.128, oz)],
           0.014, "porcelain", segs=8, r_end=0.010)
    m.lathe([(0.013, 0.0), (0.013, 0.016), (0.008, 0.022)], (ox + 0.126, oy + 0.128, oz), "matte_black", segs=8)
    # Arched ergonomic top handle
    m.tube([
        (ox - 0.072, oy + 0.082, oz), (ox - 0.078, oy + 0.155, oz),
        (ox - 0.030, oy + 0.192, oz), (ox + 0.030, oy + 0.192, oz),
        (ox + 0.074, oy + 0.155, oz), (ox + 0.068, oy + 0.090, oz),
    ], 0.009, "matte_black", segs=6)
    return m


def build_bed():
    """Craftsman solid-wood bed frame: beveled corner posts, slatted headboard & footboard, beveled side rails."""
    m = SculptMesh("Beds")
    # 4 corner posts (headboard posts rise to 1.14, footboard posts rise to 0.54)
    for sx in (-1.0, 1.0):
        m.bevel_box((sx * 0.755, 0.570, -1.015), (0.068, 1.140, 0.068), "wood_tintable", bevel=0.009)
        m.bevel_box((sx * 0.755, 0.270,  1.015), (0.068, 0.540, 0.068), "wood_tintable", bevel=0.009)
        # Beveled post finials/caps
        m.bevel_box((sx * 0.755, 1.148, -1.015), (0.080, 0.024, 0.080), "wood_tintable", bevel=0.006)
        m.bevel_box((sx * 0.755, 0.548,  1.015), (0.080, 0.024, 0.080), "wood_tintable", bevel=0.006)
        # Solid-wood beveled side rails (y: 0.16..0.34)
        m.bevel_box((sx * 0.755, 0.250, 0.0), (0.042, 0.180, 1.98), "wood_tintable", bevel=0.007)
    # Headboard stepped cap rail, bottom rail & 9 Craftsman vertical slats
    m.bevel_box((0.0, 1.095, -1.015), (1.50, 0.068, 0.060), "wood_tintable", bevel=0.009)
    m.bevel_box((0.0, 0.360, -1.015), (1.46, 0.060, 0.048), "wood_tintable", bevel=0.006)
    for k in range(9):
        kx = -0.60 + 0.15 * k
        m.bevel_box((kx, 0.730, -1.015), (0.078, 0.690, 0.024), "wood_tintable", bevel=0.004)
    # Footboard rail & recessed panel
    m.bevel_box((0.0, 0.495, 1.015), (1.50, 0.056, 0.056), "wood_tintable", bevel=0.008)
    m.bevel_box((0.0, 0.320, 1.015), (1.44, 0.310, 0.032), "wood_tintable", bevel=0.005)
    # Recessed mattress platform deck (y: 0.28..0.31)
    m.bevel_box((0.0, 0.295, 0.0), (1.48, 0.032, 1.94), "wood_tintable", bevel=0.004)
    return m


def build_mattress():
    """Rounded-corner quilted pillow-top mattress (y: 0.31..0.56) + 4 sculpted puffy pillows propped against headboard."""
    m = SculptMesh("Mattresses")
    # Thick rounded-corner quilted mattress with piped welt edge
    m.cushion((0.0, 0.435, 0.005), (1.49, 0.255, 1.93), "linen_quilted", puff=0.07, pinch=0.09, segs=(5, 2, 6), crown=0.05)
    # 2 large rear pillows propped steeply against headboard
    for sx in (-1.0, 1.0):
        m.cushion((sx * 0.35, 0.69, -0.78), (0.64, 0.36, 0.16), "fabric_pillow", puff=0.22, pinch=0.20, segs=(4, 3, 2),
                  rot=rot_xyz(-0.34, sx * 0.04, 0.0))
        # 2 slightly angled front accent/sleeping pillows
        m.cushion((sx * 0.33, 0.63, -0.57), (0.56, 0.26, 0.14), "fabric_pillow", puff=0.24, pinch=0.22, segs=(4, 2, 2),
                  rot=rot_xyz(-0.68, -sx * 0.08, sx * 0.04))
    return m


def build_blanket():
    """Draped folded duvet/comforter with organic 3D surface folds, soft draped side skirts & turned-down top cuff."""
    m = SculptMesh("Blankets")

    # Build a true organic draped cloth shell over the mattress (x: -0.77..0.77, z: -0.34..0.99, y: 0.33..0.59)
    def build_cloth_sheet(z_start, z_end, y_base_top, thickness, tile, nx=14, nz=12, fold_amp=0.016, is_cuff=False):
        tmp = bmesh.new()
        # Cross-section profile parameter u in [-1, 1]: wraps down left side (-1..-0.78), across top (-0.78..0.78), down right side (0.78..1)
        top_verts = []
        bot_verts = []
        for iz in range(nz + 1):
            vz = iz / nz
            z = z_start + (z_end - z_start) * vz
            # Slight drape down the foot edge at z_end
            foot_drop = 0.0
            if not is_cuff and vz > 0.86:
                t_f = (vz - 0.86) / 0.14
                foot_drop = 0.19 * (t_f * t_f)
                z = z_start + (z_end - z_start) * (0.86 + 0.14 * math.sin(t_f * PI * 0.5))
            row_t, row_b = [], []
            for ix in range(nx + 1):
                u = -1.0 + 2.0 * ix / nx
                au = abs(u)
                if au <= 0.78:
                    x = (u / 0.78) * 0.745
                    # Gentle mattress dome + organic diagonal cloth folds
                    dome = 0.022 * max(0.0, 1.0 - (u / 0.78) ** 2)
                    folds = fold_amp * (
                        math.sin(u * 5.2 + vz * 4.5) * 0.6 +
                        math.cos(u * 8.5 - vz * 6.0) * 0.4
                    )
                    y = y_base_top + dome + folds - foot_drop
                    nx_off, ny_off = 0.0, -thickness
                else:
                    # Soft curved shoulder draping down the mattress side
                    ts = (au - 0.78) / 0.22
                    ang = ts * PI * 0.5
                    sign_u = 1.0 if u > 0 else -1.0
                    ripple = 0.008 * math.sin(vz * 11.0 + sign_u * 1.4) * ts
                    x = sign_u * (0.745 + 0.040 * math.sin(ang) + ripple)
                    y = y_base_top - 0.22 * (1.0 - math.cos(ang)) - foot_drop * 0.4
                    nx_off, ny_off = -sign_u * thickness * math.sin(ang), -thickness * math.cos(ang)
                row_t.append(tmp.verts.new((x, y, z)))
                row_b.append(tmp.verts.new((x + nx_off, y + ny_off, z)))
            top_verts.append(row_t)
            bot_verts.append(row_b)

        # Top surface faces (explicit +Y outward winding; keep recalc=False since open underside)
        for iz in range(nz):
            for ix in range(nx):
                tmp.faces.new([top_verts[iz][ix], top_verts[iz + 1][ix], top_verts[iz + 1][ix + 1], top_verts[iz][ix + 1]])
        # Perimeter thickness skirt (front, back, left, right edges)
        for ix in range(nx):
            tmp.faces.new([top_verts[0][ix], top_verts[0][ix + 1], bot_verts[0][ix + 1], bot_verts[0][ix]])
            tmp.faces.new([top_verts[nz][ix + 1], top_verts[nz][ix], bot_verts[nz][ix], bot_verts[nz][ix + 1]])
        for iz in range(nz):
            tmp.faces.new([top_verts[iz + 1][0], top_verts[iz][0], bot_verts[iz][0], bot_verts[iz + 1][0]])
            tmp.faces.new([top_verts[iz][nx], top_verts[iz + 1][nx], bot_verts[iz + 1][nx], bot_verts[iz][nx]])
        m._merge(tmp, tile, smooth=True, recalc=False)

    # Main quilted duvet draped from z=-0.20 to foot z=0.98
    build_cloth_sheet(-0.20, 0.98, 0.568, 0.036, "linen_quilted", nx=14, nz=10, fold_amp=0.014, is_cuff=False)
    # Turned-down top cuff band (contrasting softer linen) from z=-0.36 to -0.10
    build_cloth_sheet(-0.36, -0.10, 0.584, 0.030, "fabric_pillow", nx=12, nz=4, fold_amp=0.011, is_cuff=True)
    return m


def build_nightstand():
    """Mid-century bedside nightstand: exact tabletop y=0.5525, twin recessed drawers, splayed legs & hardcover novel."""
    m = SculptMesh("Nightstands")
    # 4 splayed tapered legs (y: 0..0.115)
    for sx in (-1.0, 1.0):
        for sz in (-1.0, 1.0):
            m.tapered_leg((sx * 0.19, 0.0, sz * 0.165), (sx * 0.17, 0.115, sz * 0.145), 0.012, 0.019, "wood_tintable", segs=8)
    # Cabinet body (y: 0.105..0.528)
    m.bevel_box((0.0, 0.316, -0.005), (0.432, 0.422, 0.372), "wood_tintable", bevel=0.006)
    # Beveled tabletop (EXACT top at y = 0.5525 so TableLamps rests flush!)
    m.bevel_box((0.0, 0.540, 0.0), (0.440, 0.025, 0.400), "wood_tintable", bevel=0.006)
    # Twin recessed Shaker drawers with brushed brass knobs
    for dy in (0.215, 0.420):
        m.shaker_door(0.0, dy, 0.184, 0.388, 0.182, 0.014, 0.026, "wood_tintable", "brass",
                      ("knob", 0.0, dy, 0.0), facing_z=1.0)
    # Hardcover novel resting on right side (leaving left side x=-0.09, z=-0.05 clear for TableLamps!)
    m.book_box((0.095, 0.567, 0.035), (0.145, 0.028, 0.205), 0, rot=rot_xyz(0.0, -0.14, 0.0))
    return m


def build_dresser():
    """6-drawer mid-century double dresser: chamfered overhanging top, 6 Shaker drawers, brass pulls, tapered legs & decor."""
    m = SculptMesh("Dressers")
    for sx in (-1.0, 1.0):
        for sz in (-1.0, 1.0):
            m.tapered_leg((sx * 0.54, 0.0, sz * 0.19), (sx * 0.51, 0.11, sz * 0.17), 0.014, 0.022, "wood_tintable", segs=8)
    m.bevel_box((0.0, 0.465, -0.008), (1.16, 0.725, 0.44), "wood_tintable", bevel=0.008)
    m.bevel_box((0.0, 0.840, 0.0), (1.20, 0.030, 0.48), "wood_tintable", bevel=0.008)
    # 6 recessed Shaker drawers (3 rows x 2 columns) with brushed brass bar pulls
    for row in range(3):
        dy = 0.228 + 0.232 * row
        for sx in (-1.0, 1.0):
            dx = sx * 0.282
            m.shaker_door(dx, dy, 0.214, 0.535, 0.208, 0.016, 0.030, "wood_tintable", "brass",
                          ("bar_h", dx, dy, 0.12), facing_z=1.0)
    # Tabletop framed photo + ceramic catch-all dish
    m.bevel_box((-0.34, 0.960, -0.10), (0.17, 0.21, 0.020), "wood_walnut", bevel=0.004, rot=rot_xyz(-0.18, 0.22, 0.0))
    m.lathe([(0.0, 0.0), (0.065, 0.002), (0.088, 0.022), (0.062, 0.020)], (0.34, 0.855, 0.04), "porcelain", segs=14)
    return m


def build_desk():
    """Home office desk: beveled oak desktop, twin Shaker drawer pedestals, sculpted widescreen monitor, keyboard & mouse."""
    m = SculptMesh("Desks")
    # Chamfered desktop (y: 0.725..0.760)
    m.bevel_box((0.0, 0.742, 0.0), (1.25, 0.036, 0.62), "wood_oak_warm", bevel=0.008)
    # Dual drawer pedestals with recessed drawers & brushed pulls
    for sx in (-1.0, 1.0):
        px = sx * 0.43
        m.bevel_box((px, 0.365, 0.0), (0.35, 0.71, 0.52), "wood_oak_warm", bevel=0.006)
        for row in range(3):
            dy = 0.155 + 0.215 * row
            m.shaker_door(px, dy, 0.262, 0.315, 0.190, 0.014, 0.024, "wood_oak_warm", "brass",
                          ("bar_h", px, dy, 0.095), facing_z=1.0)
    # Sculpted widescreen monitor on angled aluminum neck stand
    m.bevel_box((0.0, 0.766, -0.175), (0.20, 0.010, 0.14), "stainless", bevel=0.004)
    m.tube([(0.0, 0.768, -0.20), (0.0, 0.865, -0.215), (0.0, 0.960, -0.185)], 0.014, "stainless", segs=6)
    m.bevel_box((0.0, 0.985, -0.175), (0.56, 0.335, 0.022), "matte_black", bevel=0.006)
    m.raw_quad_box((0.0, 0.985, -0.163), (0.535, 0.310, 0.003), "dark_glass")
    # Slim angled keyboard & contoured wireless mouse
    m.bevel_box((-0.05, 0.768, 0.10), (0.38, 0.014, 0.13), "matte_black", bevel=0.004, rot=rot_xyz(0.06, 0.0, 0.0))
    m.cushion((0.24, 0.772, 0.11), (0.062, 0.028, 0.105), "matte_black", puff=0.18, pinch=0.12, segs=(3, 2, 3))
    return m


def build_bathtub():
    """Sculpted glazed porcelain alcove/oval bathtub with real 3D hollowed basin, sloped backrest, chrome spout & shower riser."""
    m = SculptMesh("Bathtubs")
    # Outer contoured alcove apron (x: -0.77..0.77, z: -0.375..0.375, y: 0..0.545) with rounded rolled rim
    # Loft outer wall UP to rim, roll over top lip, then loft inner cavity DOWN with sloped ergonomic backrest on +X!
    m.super_loft([
        (0.00, 0.000, 0.0, 0.755, 0.365, 5.5),
        (0.00, 0.495, 0.0, 0.770, 0.375, 5.5),
        (0.00, 0.545, 0.0, 0.765, 0.372, 5.0),
        (0.00, 0.550, 0.0, 0.705, 0.320, 4.0),
        (-0.02, 0.480, 0.0, 0.650, 0.275, 3.2),
        (-0.06, 0.280, 0.0, 0.575, 0.245, 2.8),
        (-0.08, 0.095, 0.0, 0.495, 0.215, 2.5),
    ], "porcelain", segs=24, cap_bot=True, cap_top=True)
    # Chrome drain & overflow cover
    m.lathe([(0.032, 0.094), (0.032, 0.100)], (-0.48, 0.0, 0.0), "chrome", segs=10)
    m.lathe([(0.028, 0.0), (0.028, 0.012)], (-0.645, 0.41, 0.0), "chrome", segs=10, axis="X")
    # Curved chrome tub filler spout + hot/cold lever valves + vertical shower riser & tilted showerhead at -X
    m.tube([(-0.74, 0.65, 0.0), (-0.64, 0.65, 0.0), (-0.59, 0.63, 0.0)], 0.015, "chrome", segs=8)
    for sz in (-0.11, 0.11):
        m.lathe([(0.024, 0.0), (0.020, 0.035)], (-0.74, 0.74, sz), "chrome", segs=8, axis="X")
        m.tube([(-0.705, 0.74, sz), (-0.705, 0.74, sz + (0.055 if sz > 0 else -0.055))], 0.007, "chrome", segs=6)
    # Vertical shower riser pipe & curved gooseneck shower arm + bell showerhead
    m.tube([(-0.75, 0.54, 0.0), (-0.75, 1.84, 0.0), (-0.72, 1.90, 0.0), (-0.63, 1.90, 0.0), (-0.59, 1.85, 0.0)],
           0.011, "chrome", segs=8)
    m.lathe([(0.014, 0.0), (0.052, -0.048), (0.048, -0.056)], (-0.59, 1.85, 0.0), "chrome", segs=12,
            rot=rot_xyz(0.0, 0.0, 0.45))
    return m


def build_vanity():
    """Shaker bathroom vanity base cabinet (y: 0..0.81) with recessed twin doors, pulls, toe-kick & open basin bay."""
    m = SculptMesh("Vanities")
    m.bevel_box((0.0, 0.050, -0.030), (0.75, 0.100, 0.40), "matte_black", bevel=0.004)
    # Lower carcass stops at y=0.71 so recessed oval porcelain basin (VanityTops y=0.735..0.854) never clips!
    m.bevel_box((0.0, 0.405, -0.010), (0.76, 0.610, 0.44), "wood_tintable", bevel=0.006)
    for sx in (-1.0, 1.0):
        m.bevel_box((sx * 0.325, 0.762, -0.010), (0.110, 0.106, 0.44), "wood_tintable", bevel=0.002)
    m.bevel_box((0.0, 0.762, -0.195), (0.76, 0.106, 0.070), "wood_tintable", bevel=0.002)
    m.bevel_box((0.0, 0.762,  0.190), (0.76, 0.106, 0.040), "wood_tintable", bevel=0.002)
    for sx in (-1.0, 1.0):
        m.shaker_door(sx * 0.184, 0.455, 0.215, 0.352, 0.650, 0.016, 0.038, "wood_tintable", "chrome",
                      ("bar_v", sx * 0.045, 0.58, 0.11), facing_z=1.0)
    return m


def build_vanity_top():
    """Beveled porcelain vanity top with recessed oval sink basin, arched chrome faucet & wood-framed wall mirror."""
    m = SculptMesh("VanityTops")
    # Countertop slabs framing oval sink opening (y: 0.81..0.85)
    m.bevel_box((0.0, 0.830, -0.185), (0.80, 0.040, 0.130), "porcelain", bevel=0.006)
    m.bevel_box((0.0, 0.830,  0.200), (0.80, 0.040, 0.100), "porcelain", bevel=0.006)
    for sx in (-1.0, 1.0):
        m.bevel_box((sx * 0.305, 0.830, 0.015), (0.190, 0.040, 0.290), "porcelain", bevel=0.006)
    m.bevel_box((0.0, 0.885, -0.240), (0.80, 0.072, 0.018), "porcelain", bevel=0.004)
    # Closed manifold sculpted recessed oval porcelain sink basin (y: 0.728..0.854)
    m.super_loft([
        (0.0, 0.728, 0.02, 0.165, 0.108, 2.0),
        (0.0, 0.846, 0.02, 0.225, 0.155, 2.2),
        (0.0, 0.854, 0.02, 0.225, 0.155, 2.2),
        (0.0, 0.848, 0.02, 0.202, 0.136, 2.1),
        (0.0, 0.775, 0.02, 0.160, 0.104, 2.0),
        (0.0, 0.735, 0.02, 0.080, 0.055, 2.0),
    ], "porcelain", segs=18, cap_bot=True, cap_top=True)
    m.lathe([(0.024, 0.736), (0.024, 0.742)], (0.0, 0.0, 0.02), "chrome", segs=10)
    # Arched bathroom chrome faucet + dual lever handles
    m.tube([(0.0, 0.85, -0.175), (0.0, 0.96, -0.175), (0.0, 1.01, -0.135), (0.0, 0.985, -0.075)],
           0.011, "chrome", segs=8, r_end=0.009)
    for sx in (-0.075, 0.075):
        m.lathe([(0.018, 0.85), (0.014, 0.895)], (sx, 0.0, -0.175), "chrome", segs=8)
        m.tube([(sx, 0.885, -0.175), (sx + (0.032 if sx > 0 else -0.032), 0.888, -0.165)], 0.0055, "chrome", segs=6)
    # Beveled walnut-framed wall mirror above vanity (y: 1.12..1.98, z=-0.235)
    m.bevel_box((0.0, 1.55, -0.236), (0.68, 0.86, 0.026), "wood_walnut", bevel=0.006)
    m.bevel_box((0.0, 1.55, -0.222), (0.58, 0.76, 0.006), "chrome", bevel=0.002)
    return m


def build_toilet():
    """Sculpted glazed porcelain toilet: contoured S-trap pedestal, tapered oval bowl, oval seat & lid, separate cistern tank & chrome flush lever."""
    m = SculptMesh("Toilets")
    # Sculpted curved pedestal foot & flared tapered oval porcelain bowl (y: 0..0.405)
    m.super_loft([
        (0.0, 0.000, 0.04, 0.135, 0.220, 2.4),
        (0.0, 0.045, 0.04, 0.125, 0.205, 2.3),
        (0.0, 0.140, 0.03, 0.098, 0.175, 2.1),
        (0.0, 0.240, 0.06, 0.135, 0.210, 2.1),
        (0.0, 0.345, 0.08, 0.185, 0.252, 2.2),
        (0.0, 0.402, 0.08, 0.192, 0.260, 2.2),
    ], "porcelain", segs=20, cap_bot=True, cap_top=True)
    # S-trap porcelain neck connecting pedestal to rear
    m.bevel_box((0.0, 0.220, -0.14), (0.19, 0.34, 0.18), "porcelain", bevel=0.035, segs=2, smooth=True)
    # Contoured oval toilet seat ring + layered closed beveled lid (y: 0.405..0.455)
    m.super_loft([
        (0.0, 0.402, 0.08, 0.188, 0.256, 2.2),
        (0.0, 0.418, 0.08, 0.192, 0.260, 2.2),
        (0.0, 0.425, 0.08, 0.184, 0.250, 2.2),
    ], "porcelain", segs=20)
    m.super_loft([
        (0.0, 0.425, 0.08, 0.180, 0.245, 2.2),
        (0.0, 0.446, 0.08, 0.172, 0.236, 2.2),
        (0.0, 0.454, 0.08, 0.140, 0.200, 2.1),
    ], "porcelain", segs=20)
    # Separate sculpted rear cistern tank + overhanging beveled tank lid
    m.bevel_box((0.0, 0.615, -0.245), (0.395, 0.385, 0.175), "porcelain", bevel=0.024, segs=2, smooth=True)
    m.bevel_box((0.0, 0.822, -0.245), (0.420, 0.034, 0.195), "porcelain", bevel=0.012, segs=2, smooth=True)
    # Chrome flush lever on left front corner of cistern
    m.lathe([(0.012, 0.0), (0.010, 0.022)], (-0.155, 0.745, -0.155), "chrome", segs=8, axis="Z")
    m.tube([(-0.155, 0.745, -0.138), (-0.095, 0.742, -0.134)], 0.006, "chrome", segs=6)
    return m


def build_washer_dryer():
    """Side-by-side front-load washer & dryer pair with recessed circular glass drum doors, chrome bezels & control dials."""
    m = SculptMesh("WasherDryers")
    for idx, sx in enumerate((-1.0, 1.0)):
        cx = sx * 0.342
        # Beveled white enamel cabinet (w=0.66, h=0.895, d=0.66)
        m.bevel_box((cx, 0.448, -0.015), (0.655, 0.895, 0.645), "porcelain", bevel=0.016, segs=2, smooth=True)
        # Angled upper control console fascia (y: 0.76..0.89)
        m.bevel_box((cx, 0.820, 0.312), (0.625, 0.130, 0.024), "stainless", bevel=0.006)
        # Sculpted central rotary cycle selector dial
        m.lathe([(0.036, 0.0), (0.034, 0.018), (0.028, 0.024)], (cx, 0.820, 0.322), "chrome", segs=12, axis="Z")
        # Digital LED display & soap dispenser pull
        m.bevel_box((cx + 0.17, 0.820, 0.324), (0.14, 0.052, 0.008), "dark_glass", bevel=0.002)
        m.bevel_box((cx - 0.18, 0.820, 0.322), (0.16, 0.082, 0.014), "porcelain", bevel=0.004)
        # Sculpted circular chrome/stainless drum door bezel ring + concave dark glass porthole (centered y=0.435)
        m.lathe([
            (0.228, 0.000), (0.232, 0.020), (0.212, 0.038),
            (0.172, 0.038), (0.162, 0.022), (0.162, 0.002),
        ], (cx, 0.435, 0.304), "chrome" if idx == 0 else "stainless", segs=20, axis="Z", closed_loop=True)
        # Curved smoked glass drum window with recessed inner drum depth
        m.lathe([
            (0.164, 0.000), (0.164, 0.024), (0.142, 0.034), (0.105, 0.010), (0.085, -0.028), (0.0, -0.032),
        ], (cx, 0.435, 0.304), "dark_glass", segs=16, axis="Z", cap_bot=True, cap_top=True)
    return m


def build_utility_shelf():
    """Slotted brushed-steel utility rack with flanged metal shelves & rounded lidded storage totes."""
    m = SculptMesh("UtilityShelves")
    # 4 slotted steel corner posts
    for sx in (-1.0, 1.0):
        for sz in (-1.0, 1.0):
            m.raw_quad_box((sx * 0.535, 0.95, sz * 0.195), (0.030, 1.90, 0.030), "stainless")
    # 5 flanged metal shelves + rounded plastic storage totes with overhanging lids
    for sh in range(5):
        sy = 0.08 + 0.44 * sh
        m.bevel_box((0.0, sy, 0.0), (1.08, 0.028, 0.40), "stainless", bevel=0.004)
        if sh < 4:
            for k in (-1, 0, 1):
                if (sh + k) % 4 == 2:
                    continue
                tx = k * 0.34
                tile_bin = "matte_black" if (sh + k) % 2 == 0 else "fabric_weave"
                m.super_loft([
                    (tx, sy + 0.015, 0.0, 0.132, 0.155, 6.0),
                    (tx, sy + 0.215, 0.0, 0.148, 0.170, 6.0),
                ], tile_bin, segs=12)
                m.bevel_box((tx, sy + 0.228, 0.0), (0.312, 0.026, 0.356), "matte_black", bevel=0.006)
    return m


def build_rug():
    """Soft beveled low-pile woven area rug (2.60 x 1.80) with rolled hem & sculpted tasseled fringe ends."""
    m = SculptMesh("Rugs")
    # Soft beveled main woven rug body (2.48 x 1.80, thickness 0.014)
    m.super_loft([
        (0.0, 0.000, 0.0, 1.245, 0.900, 10.0),
        (0.0, 0.010, 0.0, 1.240, 0.895, 10.0),
        (0.0, 0.015, 0.0, 1.215, 0.870, 10.0),
    ], "rug_woven", segs=24)
    # Sculpted braided fringe tufts on both short ends (+X/-X)
    for sx in (-1.0, 1.0):
        for k in range(11):
            fz = -0.80 + 0.16 * k
            m.raw_quad_box((sx * 1.272, 0.004, fz), (0.054, 0.008, 0.068), "fabric_pillow")
    return m


def build_coffee_maker():
    """Sculpted countertop drip coffee maker (y >= 0.90) with tapered glass carafe, D-handle & 2 ceramic mugs."""
    m = SculptMesh("CoffeeMakers")
    y0 = 0.900
    # Curved warming plate base, vertical reservoir tower & overhanging brew head
    m.bevel_box((0.0, y0 + 0.016, -0.09), (0.20, 0.032, 0.26), "matte_black", bevel=0.008)
    m.bevel_box((0.0, y0 + 0.165, -0.175), (0.195, 0.275, 0.10), "porcelain", bevel=0.014, segs=2, smooth=True)
    m.bevel_box((0.0, y0 + 0.295, -0.095), (0.195, 0.072, 0.255), "porcelain", bevel=0.014, segs=2, smooth=True)
    m.bevel_box((0.0, y0 + 0.295,  0.032), (0.095, 0.030, 0.006), "dark_glass", bevel=0.002)
    # Tapered glass carafe with dark brewed coffee & curved D-handle
    m.lathe([(0.062, 0.032), (0.076, 0.062), (0.072, 0.125), (0.052, 0.165), (0.056, 0.180)],
            (0.0, y0, -0.055), "dark_glass", segs=14)
    m.tube([(0.0, y0 + 0.162, -0.005), (0.0, y0 + 0.155, 0.032), (0.0, y0 + 0.075, 0.032), (0.0, y0 + 0.068, 0.008)],
           0.008, "matte_black", segs=6)
    # 2 ceramic mugs beside the machine
    for sx, mz in ((-0.185, 0.06), (0.185, 0.02)):
        m.lathe([(0.032, 0.0), (0.039, 0.025), (0.040, 0.088), (0.035, 0.092), (0.030, 0.016)],
                (sx, y0, mz), "porcelain", segs=12)
        m.tube([(sx + 0.038, y0 + 0.072, mz), (sx + 0.058, y0 + 0.066, mz),
                (sx + 0.058, y0 + 0.032, mz), (sx + 0.038, y0 + 0.026, mz)], 0.005, "porcelain", segs=5)
    return m


def build_microwave():
    """Chamfered stainless countertop microwave (y >= 0.90) with recessed dark glass door, curved chrome handle & LED clock."""
    m = SculptMesh("Microwaves")
    y0 = 0.900
    # Rubber feet
    for sx in (-0.20, 0.20):
        for sz in (-0.21, 0.01):
            m.lathe([(0.016, 0.0), (0.016, 0.010)], (sx, y0, sz), "matte_black", segs=8)
    # Chamfered brushed stainless body
    m.bevel_box((0.0, y0 + 0.148, -0.10), (0.495, 0.278, 0.34), "stainless", bevel=0.012, segs=2, smooth=True)
    # Door frame + recessed smoked glass window
    m.bevel_box((-0.055, y0 + 0.148, 0.072), (0.365, 0.246, 0.014), "matte_black", bevel=0.005)
    m.bevel_box((-0.055, y0 + 0.148, 0.078), (0.285, 0.168, 0.006), "dark_glass", bevel=0.002)
    # Curved tubular chrome door handle
    m.tube([(0.105, y0 + 0.055, 0.076), (0.105, y0 + 0.055, 0.102),
            (0.105, y0 + 0.240, 0.102), (0.105, y0 + 0.240, 0.076)], 0.0075, "chrome", segs=6)
    # Right keypad fascia + glowing dark clock screen
    m.bevel_box((0.184, y0 + 0.148, 0.072), (0.100, 0.246, 0.012), "matte_black", bevel=0.004)
    m.bevel_box((0.184, y0 + 0.228, 0.078), (0.072, 0.032, 0.004), "dark_glass", bevel=0.002)
    return m


def build_kettle_toaster():
    """Retro rounded chrome 2-slot toaster beside sculpted tapered electric kettle on power base (y >= 0.90)."""
    m = SculptMesh("KettleToasters")
    y0 = 0.900
    # Rounded retro 2-slot toaster (right side x=0.13, z=-0.10)
    m.bevel_box((0.13, y0 + 0.010, -0.10), (0.255, 0.020, 0.155), "matte_black", bevel=0.005)
    m.super_loft([
        (0.13, y0 + 0.018, -0.10, 0.135, 0.082, 4.5),
        (0.13, y0 + 0.145, -0.10, 0.132, 0.080, 4.2),
        (0.13, y0 + 0.186, -0.10, 0.118, 0.070, 3.8),
    ], "stainless", segs=18)
    for z_slot in (-0.128, -0.072):
        m.bevel_box((0.13, y0 + 0.186, z_slot), (0.195, 0.008, 0.024), "matte_black", bevel=0.002)
    # Toaster side lever + browning dial
    m.tube([(0.258, y0 + 0.125, -0.10), (0.282, y0 + 0.125, -0.10)], 0.008, "matte_black", segs=6)
    m.lathe([(0.016, 0.0), (0.014, 0.012)], (0.258, y0 + 0.068, -0.10), "chrome", segs=8, axis="X")

    # Sculpted tapered electric kettle on power base (left side x=-0.15, z=-0.09)
    m.lathe([(0.084, 0.0), (0.082, 0.018), (0.076, 0.024)], (-0.15, y0, -0.09), "matte_black", segs=14)
    m.lathe([
        (0.078, 0.022), (0.082, 0.068), (0.074, 0.145), (0.058, 0.212),
    ], (-0.15, y0, -0.09), "porcelain", segs=14)
    m.lathe([(0.058, 0.212), (0.052, 0.228), (0.026, 0.236)], (-0.15, y0, -0.09), "matte_black", segs=12)
    # Curved kettle C-handle & triangular spout
    m.tube([(-0.218, y0 + 0.192, -0.09), (-0.256, y0 + 0.182, -0.09),
            (-0.256, y0 + 0.078, -0.09), (-0.226, y0 + 0.064, -0.09)], 0.0085, "matte_black", segs=6)
    m.tube([(-0.084, y0 + 0.165, -0.09), (-0.056, y0 + 0.205, -0.09)], 0.013, "porcelain", segs=6, r_end=0.009)
    return m


BUILDERS = {
    "Sofas":           build_sofa,
    "Loveseats":       build_loveseat,
    "Armchairs":       build_armchair,
    "CoffeeTables":    build_coffee_table,
    "TVs":             build_tv,
    "TVScreens":       build_tv_screen,
    "FloorLamps":      build_floor_lamp,
    "TableLamps":      build_table_lamp,
    "LampShades":      build_lamp_shade,
    "Bookshelves":     build_bookshelf,
    "ConsoleTables":   build_console_table,
    "DiningTables":    build_dining_table,
    "CafeTables":      build_cafe_table,
    "Chairs":          build_chair,
    "Stools":          build_stool,
    "KitchenCounters": build_kitchen_counter,
    "KitchenSinks":    build_kitchen_sink,
    "SinkFixtures":    build_sink_fixture,
    "UpperCabinets":   build_upper_cabinet,
    "KitchenIslands":  build_kitchen_island,
    "Fridges":         build_fridge,
    "Stoves":          build_stove,
    "StoveKettles":    build_stove_kettle,
    "Beds":            build_bed,
    "Mattresses":      build_mattress,
    "Blankets":        build_blanket,
    "Nightstands":     build_nightstand,
    "Dressers":        build_dresser,
    "Desks":           build_desk,
    "Bathtubs":        build_bathtub,
    "Vanities":        build_vanity,
    "VanityTops":      build_vanity_top,
    "Toilets":         build_toilet,
    "WasherDryers":    build_washer_dryer,
    "UtilityShelves":  build_utility_shelf,
    "Rugs":            build_rug,
    "CoffeeMakers":    build_coffee_maker,
    "Microwaves":      build_microwave,
    "KettleToasters":  build_kettle_toaster,
}


# =============================================================================
# 4. GLB VERIFICATION (Tris <= 32k, Non-black PNGs, Node Names & Grounding)
# =============================================================================

def verify_glb(path):
    data = path.read_bytes()
    jl = struct.unpack_from("<I", data, 12)[0]
    g = json.loads(data[20:20 + jl])
    blob = data[20 + jl + 8:]
    nodes = {n["name"]: n for n in g["nodes"] if "mesh" in n}
    missing = set(BUILDERS.keys()) - set(nodes.keys())
    assert not missing, f"Missing GLB nodes: {sorted(missing)}"

    total_tris = 0
    for name in BUILDERS:
        node = nodes[name]
        prims = g["meshes"][node["mesh"]]["primitives"]
        assert len(prims) == 1, f"{name}: expected 1 surface, got {len(prims)}"
        p = prims[0]
        assert "TANGENT" in p["attributes"], f"{name}: missing TANGENT"
        tris = g["accessors"][p["indices"]]["count"] // 3
        acc = g["accessors"][p["attributes"]["POSITION"]]
        sz = [b - a for a, b in zip(acc["min"], acc["max"])]
        min_y = acc["min"][1]
        total_tris += tris
        if name in GROUNDED_PARTS:
            assert abs(min_y) < 1e-3, f"{name}: grounded piece has min_y = {min_y:+.4f}"
        print(f"  {name:18s} {tris:5d} tris   size {sz[0]:.3f} x {sz[1]:.3f} x {sz[2]:.3f} m   min_y {min_y:+.4f}")

    print(f"\n  [V16 Furniture Kit] {path.name}: {len(data) / 1e6:.2f} MB, {total_tris:,} / {MAX_TRIS:,} tris, "
          f"{len(nodes)} archetypes, {len(g['materials'])} material, {len(g['images'])} images")
    assert total_tris <= MAX_TRIS, f"Triangle budget exceeded: {total_tris} > {MAX_TRIS}"
    assert len(g["materials"]) == 1, f"Expected 1 shared atlas material, got {len(g['materials'])}"
    assert len(g["images"]) >= 3, f"Expected 3 PBR images (albedo/ORM/normal), got {len(g['images'])}"

    for i, im in enumerate(g["images"]):
        bv = g["bufferViews"][im["bufferView"]]
        raw = blob[bv.get("byteOffset", 0):bv.get("byteOffset", 0) + bv["byteLength"]]
        assert raw[:8] == b"\x89PNG\r\n\x1a\n", f"Image {i} is not a PNG"
        p = TMP / f"verify_img_{i}.png"
        p.write_bytes(raw)
        img = bpy.data.images.load(str(p))
        img.colorspace_settings.name = "Non-Color"
        px = np.empty(len(img.pixels), dtype=np.float32)
        img.pixels.foreach_get(px)
        rgb = px.reshape(-1, img.channels)[:, :3] * 255.0
        print(f"  PNG {im.get('name', i):26s} {img.size[0]}x{img.size[1]}  max RGB {rgb.max():5.1f}  mean {rgb.mean():5.1f}")
        assert rgb.max() >= MIN_PEAK, f"Image {im.get('name', i)} embedded black (max RGB {rgb.max():.1f})"
        bpy.data.images.remove(img)


# =============================================================================
# 5. OPTIONAL 4-ANGLE HERO INSPECTION SHEET (--render /tmp/v16_furniture_sheet)
# =============================================================================

def _make_tinted_preview_mat(base_mat, tint_rgb, emit_strength=0.0):
    """Creates a tinted preview duplicate of base_mat ONLY for the Blender inspection sheet."""
    m = base_mat.copy()
    nt = m.node_tree
    bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    if tint_rgb != (1.0, 1.0, 1.0):
        src_sock = bsdf.inputs["Base Color"].links[0].from_socket
        mix = nt.nodes.new("ShaderNodeMix")
        mix.data_type = "RGBA"
        mix.blend_type = "MULTIPLY"
        mix.inputs["Factor"].default_value = 1.0
        rgba_in = [s for s in mix.inputs if s.type == "RGBA"]
        rgba_out = [s for s in mix.outputs if s.type == "RGBA"]
        rgba_in[1].default_value = (tint_rgb[0], tint_rgb[1], tint_rgb[2], 1.0)
        nt.links.new(src_sock, rgba_in[0])
        nt.links.new(rgba_out[0], bsdf.inputs["Base Color"])
    if emit_strength > 0.0:
        bsdf.inputs["Emission Color"].default_value = (1.0, 0.78, 0.46, 1.0)
        bsdf.inputs["Emission Strength"].default_value = emit_strength
    return m


def _place_copy(src_obj, loc_godot, yaw_deg=0.0, scale=1.0, mat_override=None):
    """Places a linked duplicate of src_obj at Godot (x, y, z) rotated around Y."""
    dup = src_obj.copy()
    dup.data = src_obj.data.copy()
    dup.hide_render = False
    dup.hide_viewport = False
    dup.location = g2b(loc_godot)
    dup.rotation_euler = (0.0, 0.0, math.radians(yaw_deg))
    dup.scale = (scale, scale, scale)
    if mat_override is not None:
        dup.data.materials[0] = mat_override
    bpy.context.scene.collection.objects.link(dup)
    return dup


def render_inspection_sheet(objs, base_mat):
    """Arranges 5 hero room vignettes and renders a crisp 4-angle 2x2 Cycles inspection sheet."""
    sc = bpy.context.scene
    # Hide the raw origin-stacked export objects (keep them untouched; stage clean copies)
    for ob in objs.values():
        ob.hide_render = True
        ob.hide_viewport = True

    # Studio backdrop floor
    bpy.ops.mesh.primitive_plane_add(size=42.0, location=(0.0, 0.0, -0.002))
    floor = bpy.context.active_object
    fmat = bpy.data.materials.new("StudioFloor")
    fmat.use_nodes = True
    fmat.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.58, 0.56, 0.53, 1.0)
    fmat.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = 0.78
    floor.data.materials.append(fmat)

    # Preview room palette tints (matching detailed_building_interiors.gd TINTS!)
    m_sofa = _make_tinted_preview_mat(base_mat, (0.30, 0.42, 0.40))       # Portland sage-teal
    m_chair_acc = _make_tinted_preview_mat(base_mat, (0.62, 0.38, 0.24))  # warm cognac
    m_rug = _make_tinted_preview_mat(base_mat, (0.56, 0.34, 0.28))        # terracotta rug
    m_wood_wal = _make_tinted_preview_mat(base_mat, (0.56, 0.38, 0.24))   # warm walnut
    m_wood_oak = _make_tinted_preview_mat(base_mat, (0.72, 0.54, 0.36))   # honey oak
    m_cab_sage = _make_tinted_preview_mat(base_mat, (0.52, 0.60, 0.55))   # sage cabinets
    m_blanket = _make_tinted_preview_mat(base_mat, (0.66, 0.40, 0.32))    # terracotta duvet
    m_lamp_glow = _make_tinted_preview_mat(base_mat, (1.0, 1.0, 1.0), emit_strength=1.1)
    m_kettle = _make_tinted_preview_mat(base_mat, (0.78, 0.22, 0.18))     # red whistling kettle
    m_tlamp = _make_tinted_preview_mat(base_mat, (0.34, 0.50, 0.54))      # teal ceramic lamp

    # ---- Vignette 1: Living Room (centered around x=-4.0, z=0.0)
    _place_copy(objs["Rugs"],         (-4.0, 0.0,  0.4),   0, 1.0, m_rug)
    _place_copy(objs["Sofas"],        (-4.0, 0.0, -0.5),   0, 1.0, m_sofa)
    _place_copy(objs["CoffeeTables"], (-3.8, 0.0,  0.85),  0, 1.0, m_wood_wal)
    _place_copy(objs["TVs"],          (-3.9, 0.0,  2.15), 180, 1.0)
    _place_copy(objs["TVScreens"],    (-3.9, 0.0,  2.15), 180, 1.0)
    _place_copy(objs["FloorLamps"],   (-5.45, 0.0, -0.85), 0, 1.0)
    _place_copy(objs["LampShades"],   (-5.45, 0.0, -0.85), 0, 1.0, m_lamp_glow)
    _place_copy(objs["Armchairs"],    (-2.25, 0.0,  0.65), -55, 1.0, m_chair_acc)
    _place_copy(objs["Bookshelves"],  (-5.45, 0.0,  1.25), 90, 1.0)

    # ---- Vignette 2: Bedroom (centered around x=0.0, z=-0.4)
    _place_copy(objs["Beds"],         (0.0, 0.0, -0.3),  0, 1.0, m_wood_wal)
    _place_copy(objs["Mattresses"],   (0.0, 0.0, -0.3),  0, 1.0)
    _place_copy(objs["Blankets"],     (0.0, 0.0, -0.3),  0, 1.0, m_blanket)
    _place_copy(objs["Nightstands"],  (1.12, 0.0, -1.05), 0, 1.0, m_wood_wal)
    _place_copy(objs["TableLamps"],   (1.12, 0.0, -1.05), 0, 1.0, m_tlamp)
    _place_copy(objs["LampShades"],   (1.12 - 0.09, 0.5525 + 0.17 - 1.32 * 0.62, -1.05 - 0.05), 0, 0.62, m_lamp_glow)
    _place_copy(objs["Dressers"],     (0.0, 0.0,  1.95), 180, 1.0, m_wood_wal)

    # ---- Vignette 3: Dining & Study (centered around x=3.8, z=0.4)
    _place_copy(objs["DiningTables"], (3.8, 0.0,  0.2),   0, 1.0, m_wood_oak)
    for cx, cz, cyaw in ((3.35, -0.45, 0), (4.25, -0.45, 0), (3.35, 0.85, 180), (4.25, 0.85, 180)):
        _place_copy(objs["Chairs"], (cx, 0.0, cz), cyaw, 1.0, m_wood_oak)
    _place_copy(objs["CafeTables"],   (3.15, 0.0,  2.15), 0, 1.0, m_wood_oak)
    _place_copy(objs["Stools"],       (3.75, 0.0,  2.15), 0, 1.0, m_wood_oak)
    _place_copy(objs["Desks"],        (5.05, 0.0,  2.05), 180, 1.0)

    # ---- Vignette 4: Kitchen Run (x=-3.2..+0.6, z=-4.2)
    _place_copy(objs["Fridges"],         (-3.10, 0.0, -4.15), 0, 1.0)
    _place_copy(objs["KitchenCounters"], (-2.30, 0.0, -4.20), 0, 1.0, m_cab_sage)
    _place_copy(objs["CoffeeMakers"],    (-2.30, 0.0, -4.20), 0, 1.0)
    _place_copy(objs["Stoves"],          (-1.60, 0.0, -4.18), 0, 1.0)
    _place_copy(objs["StoveKettles"],    (-1.60, 0.0, -4.18), 0, 1.0, m_kettle)
    _place_copy(objs["KitchenCounters"], (-0.90, 0.0, -4.20), 0, 1.0, m_cab_sage)
    _place_copy(objs["Microwaves"],      (-0.90, 0.0, -4.20), 0, 1.0)
    _place_copy(objs["KitchenSinks"],    (-0.15, 0.0, -4.20), 0, 1.0, m_cab_sage)
    _place_copy(objs["SinkFixtures"],    (-0.15, 0.0, -4.20), 0, 1.0)
    _place_copy(objs["UpperCabinets"],   (-2.30, 0.0, -4.34), 0, 1.0, m_cab_sage)
    _place_copy(objs["UpperCabinets"],   (-0.90, 0.0, -4.34), 0, 1.0, m_cab_sage)
    _place_copy(objs["KitchenIslands"],  (-1.35, 0.0, -2.85), 0, 1.0, m_cab_sage)

    # ---- Vignette 5: Bathroom & Laundry (x=2.2..5.5, z=-4.2)
    _place_copy(objs["Bathtubs"],     (2.35, 0.0, -4.10), 0, 1.0)
    _place_copy(objs["Toilets"],      (3.55, 0.0, -4.12), 0, 1.0)
    _place_copy(objs["Vanities"],     (4.35, 0.0, -4.22), 0, 1.0, m_cab_sage)
    _place_copy(objs["VanityTops"],   (4.35, 0.0, -4.22), 0, 1.0)
    _place_copy(objs["WasherDryers"], (5.60, 0.0, -4.12), 0, 1.0)

    # Studio 3-point lighting + neutral bright world
    w = bpy.data.worlds.new("StudioWorld")
    w.use_nodes = True
    w.node_tree.nodes["Background"].inputs[0].default_value = (0.48, 0.50, 0.54, 1.0)
    w.node_tree.nodes["Background"].inputs[1].default_value = 0.85
    sc.world = w

    sun = bpy.data.objects.new("KeySun", bpy.data.lights.new("KeySun", "SUN"))
    sun.data.energy = 3.2
    sun.data.angle = math.radians(6.0)
    sun.rotation_euler = (math.radians(48), math.radians(16), math.radians(-35))
    sc.collection.objects.link(sun)

    fill = bpy.data.objects.new("FillSun", bpy.data.lights.new("FillSun", "SUN"))
    fill.data.energy = 1.1
    fill.data.color = (0.85, 0.92, 1.0)
    fill.rotation_euler = (math.radians(55), math.radians(-12), math.radians(145))
    sc.collection.objects.link(fill)

    cam = bpy.data.objects.new("SheetCam", bpy.data.cameras.new("SheetCam"))
    cam.data.lens = 38.0
    sc.collection.objects.link(cam)
    sc.camera = cam

    sc.render.engine = "CYCLES"
    sc.cycles.samples = 40
    sc.cycles.use_denoising = False
    sc.render.resolution_x = 1280
    sc.render.resolution_y = 720
    try:
        sc.view_settings.view_transform = "AgX"
    except Exception:
        sc.view_settings.view_transform = "Standard"

    # 4 crisp angles covering every hero vignette (Godot cam_pos -> Godot look_at)
    views = [
        ("angle1_living_hero",   (-1.3, 1.85, 3.65),  (-3.85, 0.55, 0.15)),
        ("angle2_bedroom_dining",( 2.1, 2.25, 3.85),  ( 1.65, 0.55, 0.10)),
        ("angle3_kitchen_run",   ( 0.3, 1.85, -1.15), (-1.55, 0.78, -3.95)),
        ("angle4_bath_laundry",  ( 2.8, 1.75, -1.50), ( 3.95, 0.65, -4.05)),
    ]

    if RENDER.suffix.lower() == ".png":
        out_dir = RENDER.parent
        sheet_paths = [RENDER]
    else:
        out_dir = RENDER
        out_dir.mkdir(parents=True, exist_ok=True)
        sheet_paths = [out_dir / "sheet_4angle.png", RENDER.with_suffix(".png")]
    out_dir.mkdir(parents=True, exist_ok=True)

    tiles_rgba = []
    for tag, cam_g, tgt_g in views:
        cam.location = g2b(cam_g)
        direction = g2b(tgt_g) - cam.location
        cam.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
        fp = out_dir / f"{tag}.png"
        sc.render.filepath = str(fp)
        bpy.ops.render.render(write_still=True)
        img = bpy.data.images.load(str(fp))
        px = np.empty(len(img.pixels), dtype=np.float32)
        img.pixels.foreach_get(px)
        arr = px.reshape(img.size[1], img.size[0], img.channels)
        tiles_rgba.append(arr)
        bpy.data.images.remove(img)

    # Composite 2x2 contact sheet (in Blender bottom-up image coordinates: top row = tiles 0,1; bottom row = tiles 2,3)
    h, w, c = tiles_rgba[0].shape
    sheet = np.zeros((h * 2, w * 2, c), dtype=np.float32)
    sheet[h:2 * h, 0:w] = tiles_rgba[0]
    sheet[h:2 * h, w:2 * w] = tiles_rgba[1]
    sheet[0:h, 0:w] = tiles_rgba[2]
    sheet[0:h, w:2 * w] = tiles_rgba[3]

    comp = bpy.data.images.new("v16_furniture_sheet", w * 2, h * 2, alpha=(c == 4))
    comp.pixels.foreach_set(sheet.ravel())
    comp.update()
    comp.file_format = "PNG"
    for sp in sheet_paths:
        comp.filepath_raw = str(sp)
        comp.save()
        print(f"  [Inspection Sheet] wrote {sp}")
    bpy.data.images.remove(comp)


# =============================================================================
# 6. MAIN ENTRYPOINT
# =============================================================================

def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    images = build_pbr_atlas()
    mat = make_atlas_material(images)

    objs = {}
    total_tris = 0
    for name, fn in BUILDERS.items():
        sm = fn()
        ob, tris = sm.finalize(mat, ground_min_y=(name in GROUNDED_PARTS))
        objs[name] = ob
        total_tris += tris

    OUT.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.export_scene.gltf(
        filepath=str(OUT),
        export_format="GLB",
        export_yup=True,
        export_materials="EXPORT",
        export_tangents=True,
    )
    print(f"\n[build_v16_photoreal_furniture] Exported {OUT} ({total_tris:,} raw tris)")
    verify_glb(OUT)

    if RENDER is not None:
        render_inspection_sheet(objs, mat)


if __name__ == "__main__":
    try:
        main()
    finally:
        shutil.rmtree(TMP, ignore_errors=True)
