#!/usr/bin/env python3
"""
V4 AAA ASSET PREPARATION PIPELINE (Runs headless inside Blender 5.3 — 100% offline/sandboxed!)

1. Generates crisp high-res custom RGBA PNG textures using NumPy + bpy.data.images:
   - douglas_fir_bough.png     (1024x1024 RGBA — realistic woody twig + dense Pacific NW Douglas Fir needles!)
   - bigleaf_maple_branch.png  (1024x1024 RGBA — realistic branching twig + veined serrated Maple/Oak leaves!)
   - engine9_dash_gauges.png   (1024x512  RGBA — authentic Pierce speedometer, tach, dual air PSI, water tank LED!)
   - engine9_mdt_cad.png       (1024x768  RGBA — authentic PF&R BOEC MDT tactical CAD screen!)
   - trimet_headsign.png       (1024x256  RGBA — glowing amber LED "75  CESAR CHAVEZ / MILWAUKIE"!)
2. Builds 2 TRUE AAA Game-Engine Branching PNW Trees using Poly Haven `knotted_pine_bark` PBR maps
   + hundreds of 3D-angled botanical needle/leaf bough cards (1,600-2,200 tris each -> locked 60 FPS MultiMesh!):
   - tree_pnw_douglas_fir.glb  (real conical tapering fir with ragged drooping needle boughs!)
   - tree_pnw_maple_oak.glb    (real multi-forked curved hardwood limbs + layered sunlit leaf canopy!)
3. Normalizes ALL curated Mint.gg CC0 20K-tri PBR .glb assets to EXACT real-world metric dimensions,
   aligns forward axis cleanly to Godot -Z (Blender +Y), AND shifts EVERY vertex so exact min_z = 0.000
   (ZERO tire or boot clipping into asphalt/sidewalks!):
   - Real Modern Cars (Tesla EV SUV, White Coupe SUV, Black Sedan, Green Subaru/RAV4, Teal Hatchback, Delivery Van)
   - Authentic Portland TriMet Bus (re-skins bus_electric_city lower trim to TriMet Navy Blue + Orange Stripe
     + front glowing amber "75 CESAR CHAVEZ" LED headsign!)
   - Pierce Heavy Rescue / Fire Engine Exterior (heavy_rescue_truck.glb -> 9.4m exact, tires at Y=0.000!)
   - AAA Hollow Drivable Engine 9 Cockpit Interior (Poly Haven brown_leather dash + real gauges + MDT CAD +
     smooth leather steering wheel + thin A-pillars + crystal-clear glass + chrome West-Coast mirror housings!)
   - Realistic Firefighters (male/female), Hanging Turnout Gear, Fire Helmet, Fire Extinguisher, Fire Hydrant
   - Realistic Portland Pedestrians (4 models), Realistic Woman Cyclist + Commuter Bicycle
   - Official PBOT Streetlight (modern LED cobra-head), 3-Lamp Traffic Signal, Bus Stop Shelter, Gym Bench!
4. Copies Poly Haven 2K HDRI skies & 12 full 4-map PBR texture sets directly into `godot_sim/textures/` & `godot_sim/hdri/`.
"""

import json
import math
import random
import shutil
import sys
import time
from pathlib import Path

import bpy
import bmesh
import numpy as np
from mathutils import Matrix, Vector

ROOT = Path(__file__).resolve().parent.parent
AAA_DIR = ROOT / "aaa_assets"
MOD_DIR = AAA_DIR / "models"
SIM_DIR = ROOT / "godot_sim"
OUT_ASSETS = SIM_DIR / "assets_v4"
OUT_TEX = SIM_DIR / "textures"
OUT_HDRI = SIM_DIR / "hdri"
for d in (OUT_ASSETS, OUT_TEX, OUT_HDRI):
    d.mkdir(parents=True, exist_ok=True)


def _clear_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def _save_rgba_png(arr: np.ndarray, filepath: Path):
    """Save (H, W, 4) float32 [0..1] array (top-to-bottom row 0=top) as crisp PNG via Blender."""
    h, w, _ = arr.shape
    flipped = np.flipud(np.clip(arr, 0.0, 1.0)).astype(np.float32)
    img = bpy.data.images.new(filepath.stem, width=w, height=h, alpha=True)
    img.pixels.foreach_set(flipped.ravel())
    img.filepath_raw = str(filepath)
    img.file_format = "PNG"
    img.save()
    bpy.data.images.remove(img)


def _export_glb(objs, filepath: Path):
    bpy.ops.object.select_all(action="DESELECT")
    valid = []
    for o in objs:
        if o and o.name in bpy.data.objects and o.type in ("MESH", "FONT"):
            o.hide_viewport = False
            o.hide_set(False)
            o.select_set(True)
            valid.append(o)
    if not valid:
        return
    bpy.ops.export_scene.gltf(
        filepath=str(filepath),
        export_format="GLB",
        use_selection=True,
        export_apply=True,
        export_yup=True,
        export_materials="EXPORT",
    )


def _load_image_material(name: str, albedo_path: Path, normal_path: Path = None, rough_path: Path = None,
                         alpha_blend=False, alpha_clip=False, roughness=0.75, metallic=0.0,
                         emission_path: Path = None, emission_strength=0.0, tint=(1, 1, 1)):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = metallic
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    if albedo_path and albedo_path.exists():
        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.image = bpy.data.images.load(str(albedo_path), check_existing=True)
        if tint != (1, 1, 1):
            mix = nt.nodes.new("ShaderNodeMix")
            mix.data_type = "RGBA"
            mix.blend_type = "MULTIPLY"
            mix.inputs["Factor"].default_value = 1.0
            mix.inputs["B"].default_value = (*tint, 1.0)
            nt.links.new(tex.outputs["Color"], mix.inputs["A"])
            nt.links.new(mix.outputs["Result"], bsdf.inputs["Base Color"])
        else:
            nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
        if alpha_blend or alpha_clip:
            nt.links.new(tex.outputs["Alpha"], bsdf.inputs["Alpha"])
    if normal_path and normal_path.exists():
        ntex = nt.nodes.new("ShaderNodeTexImage")
        ntex.image = bpy.data.images.load(str(normal_path), check_existing=True)
        ntex.image.colorspace_settings.name = "Non-Color"
        nmap = nt.nodes.new("ShaderNodeNormalMap")
        nmap.inputs["Strength"].default_value = 0.85
        nt.links.new(ntex.outputs["Color"], nmap.inputs["Color"])
        nt.links.new(nmap.outputs["Normal"], bsdf.inputs["Normal"])
    if rough_path and rough_path.exists():
        rtex = nt.nodes.new("ShaderNodeTexImage")
        rtex.image = bpy.data.images.load(str(rough_path), check_existing=True)
        rtex.image.colorspace_settings.name = "Non-Color"
        nt.links.new(rtex.outputs["Color"], bsdf.inputs["Roughness"])
    if emission_path and emission_path.exists():
        etex = nt.nodes.new("ShaderNodeTexImage")
        etex.image = bpy.data.images.load(str(emission_path), check_existing=True)
        nt.links.new(etex.outputs["Color"], bsdf.inputs["Emission Color"])
        bsdf.inputs["Emission Strength"].default_value = emission_strength
    return mat


# =============================================================================
# 1. GENERATE HIGH-RES BOTANICAL LEAF/NEEDLE BOUGH CARDS & ENGINE 9 / TRIMET TEXTURES!
# =============================================================================

def _draw_thick_line(img, x0, y0, x1, y1, width, rgba):
    """Fast antialiased thick line stamp onto float32 RGBA canvas (H,W,4)."""
    h, w, _ = img.shape
    minx = max(0, int(min(x0, x1) - width - 2))
    maxx = min(w - 1, int(max(x0, x1) + width + 2))
    miny = max(0, int(min(y0, y1) - width - 2))
    maxy = min(h - 1, int(max(y0, y1) + width + 2))
    if maxx <= minx or maxy <= miny:
        return
    yy, xx = np.mgrid[miny:maxy+1, minx:maxx+1]
    dx, dy = x1 - x0, y1 - y0
    l2 = dx * dx + dy * dy + 1e-6
    t = np.clip(((xx - x0) * dx + (yy - y0) * dy) / l2, 0.0, 1.0)
    px = x0 + t * dx
    py = y0 + t * dy
    dist = np.hypot(xx - px, yy - py)
    alpha = np.clip(1.0 - (dist - width * 0.5) / 1.5, 0.0, 1.0) * rgba[3]
    patch = img[miny:maxy+1, minx:maxx+1]
    a = alpha[..., None]
    patch[..., :3] = patch[..., :3] * (1.0 - a) + np.array(rgba[:3], dtype=np.float32) * a
    patch[..., 3] = np.clip(patch[..., 3] + alpha * (1.0 - patch[..., 3]), 0.0, 1.0)


def _draw_ellipse(img, cx, cy, rx, ry, angle, rgba, vein_col=None):
    h, w, _ = img.shape
    rad = max(rx, ry) + 2
    minx = max(0, int(cx - rad)); maxx = min(w - 1, int(cx + rad))
    miny = max(0, int(cy - rad)); maxy = min(h - 1, int(cy + rad))
    if maxx <= minx or maxy <= miny:
        return
    yy, xx = np.mgrid[miny:maxy+1, minx:maxx+1]
    ca, sa = math.cos(-angle), math.sin(-angle)
    lx = (xx - cx) * ca - (yy - cy) * sa
    ly = (xx - cx) * sa + (yy - cy) * ca
    # Pointed serrated leaf profile (tapers at tips!)
    u = lx / max(rx, 1.0)
    v = ly / max(ry, 1.0)
    serr = 0.08 * np.sin(u * 16.0)
    d = np.sqrt(u * u + (v / np.clip(1.0 - 0.35 * np.abs(u), 0.15, 1.0)) ** 2) + serr
    alpha = np.clip((1.0 - d) * 6.5, 0.0, 1.0) * rgba[3]
    # Natural leaf shading gradient (brighter center/tip, deeper edges + subtle midrib vein!)
    shade = np.clip(0.84 + 0.24 * (1.0 - np.abs(v)) + 0.12 * u, 0.55, 1.25)
    col = np.clip(np.array(rgba[:3], dtype=np.float32)[None, None, :] * shade[..., None], 0.0, 1.0)
    if vein_col is not None:
        vmask = np.exp(-((v * 14.0) ** 2)) * np.clip(1.0 - np.abs(u), 0.0, 1.0) * 0.45
        col = col * (1.0 - vmask[..., None]) + np.array(vein_col, dtype=np.float32) * vmask[..., None]
    patch = img[miny:maxy+1, minx:maxx+1]
    a = alpha[..., None]
    patch[..., :3] = patch[..., :3] * (1.0 - a) + col * a
    patch[..., 3] = np.clip(patch[..., 3] + alpha * (1.0 - patch[..., 3]), 0.0, 1.0)


def generate_custom_aaa_textures():
    print("\n=== 1. Generating Crisp 1024px Botanical Foliage Cards + Engine 9 Dash/MDT + TriMet LED Textures ===", flush=True)
    rng = random.Random(1706)

    # A. DOUGLAS FIR CONIFER BOUGH CARD (1024x1024 RGBA — woody spine + 14 side twigs + ~1,400 individual needles!)
    fir_path = OUT_TEX / "douglas_fir_bough.png"
    if not fir_path.exists():
        img = np.zeros((1024, 1024, 4), dtype=np.float32)
        # Main woody branch from bottom center (512, 990) up to (512, 80)
        _draw_thick_line(img, 512, 995, 512, 90, 16, (0.22, 0.14, 0.08, 1.0))
        twigs = []
        for i in range(14):
            frac = i / 13.0
            sy = 930 - frac * 790
            span = (1.0 - frac * 0.68) * 390 + 60
            for side in (-1.0, 1.0):
                ang = side * (0.68 + rng.uniform(-0.14, 0.14))
                ex = 512 + math.sin(ang) * span
                ey = sy - math.cos(ang) * span * 0.62
                _draw_thick_line(img, 512, sy, ex, ey, max(4, 10 - frac * 6), (0.24, 0.16, 0.09, 1.0))
                twigs.append((512, sy, ex, ey, frac))
        # Stamp ~1,300 crisp conifer needles radiating forward along every twig + central leader!
        twigs.append((512, 940, 512, 70, 0.5))
        for (x0, y0, x1, y1, frac) in twigs:
            ang_t = math.atan2(y1 - y0, x1 - x0)
            n_needles = 46
            for k in range(n_needles):
                t = k / float(n_needles - 1)
                bx = x0 + (x1 - x0) * t
                by = y0 + (y1 - y0) * t
                for s in (-1.0, 1.0):
                    na = ang_t + s * rng.uniform(0.45, 1.15)
                    nlen = rng.uniform(34, 62) * (1.0 - 0.30 * t)
                    nx = bx + math.cos(na) * nlen
                    ny = by + math.sin(na) * nlen
                    # Deep evergreen interior -> brighter sunlit Pacific NW green tips!
                    g_val = rng.uniform(0.15, 0.28) + 0.08 * frac + 0.05 * t
                    r_val = g_val * rng.uniform(0.32, 0.46)
                    b_val = g_val * rng.uniform(0.24, 0.38)
                    _draw_thick_line(img, bx, by, nx, ny, rng.uniform(4.5, 7.5), (r_val, g_val, b_val, 0.98))
        _save_rgba_png(img, fir_path)
        print(f"  Generated {fir_path.name}", flush=True)

    # B. BIGLEAF MAPLE / OREGON OAK BRANCH LEAF CARD (1024x1024 RGBA — branching stems + ~110 detailed veined leaves!)
    maple_path = OUT_TEX / "bigleaf_maple_branch.png"
    if not maple_path.exists():
        img = np.zeros((1024, 1024, 4), dtype=np.float32)
        _draw_thick_line(img, 512, 995, 512, 160, 16, (0.24, 0.17, 0.11, 1.0))
        stems = [(512, 960, 512, 180)]
        for i in range(8):
            frac = i / 7.0
            sy = 890 - frac * 620
            for side in (-1.0, 1.0):
                ang = side * rng.uniform(0.55, 1.05)
                slen = rng.uniform(190, 350) * (1.0 - frac * 0.38)
                ex = 512 + math.sin(ang) * slen
                ey = sy - math.cos(ang) * slen * 0.72
                _draw_thick_line(img, 512, sy, ex, ey, max(4, 10 - frac * 5), (0.26, 0.19, 0.12, 1.0))
                stems.append((512, sy, ex, ey))
        # Clustered overlapping serrated leaves with dark shadow base -> vibrant sunlit canopy leaves!
        for pass_i in range(2):
            for (x0, y0, x1, y1) in stems:
                for k in range(5):
                    t = rng.uniform(0.22, 1.0)
                    lx = x0 + (x1 - x0) * t + rng.uniform(-45, 45)
                    ly = y0 + (y1 - y0) * t + rng.uniform(-45, 45)
                    if not (90 < lx < 934 and 90 < ly < 934): continue
                    la = rng.uniform(0, math.tau)
                    rx = rng.uniform(46, 78)
                    ry = rx * rng.uniform(0.52, 0.72)
                    bright = 0.78 if pass_i == 0 else 1.12
                    g_c = rng.uniform(0.24, 0.38) * bright
                    r_c = g_c * rng.uniform(0.46, 0.64)
                    b_c = g_c * rng.uniform(0.22, 0.34)
                    _draw_ellipse(img, lx, ly, rx, ry, la, (r_c, g_c, b_c, 0.98), vein_col=(r_c*1.25, g_c*1.25, b_c*1.1))
        _save_rgba_png(img, maple_path)
        print(f"  Generated {maple_path.name}", flush=True)

    # C. ENGINE 9 PIERCE INSTRUMENT GAUGE CLUSTER (1024x512 RGBA — Speedometer, Tach, Dual Air PSI, Water Tank!)
    gauge_path = OUT_TEX / "engine9_dash_gauges.png"
    img_g = np.zeros((512, 1024, 4), dtype=np.float32)
    img_g[..., :3] = (0.04, 0.045, 0.052)
    img_g[..., 3] = 1.0
    yy, xx = np.mgrid[0:512, 0:1024]
    dials = [
        (200, 260, 140, (0.14, 0.88, 0.52), -0.65),   # Speedometer 0-80 MPH (needle at 0)
        (512, 260, 140, (0.14, 0.88, 0.52), -0.35),   # Diesel Tachometer (idle 750 RPM)
        (785, 175, 76,  (0.95, 0.72, 0.12),  0.45),   # Primary Air PSI (120 PSI green!)
        (785, 355, 76,  (0.95, 0.72, 0.12),  0.40),   # Secondary Air PSI
        (930, 175, 62,  (0.18, 0.72, 0.98),  0.70),   # Water Temp
        (930, 355, 62,  (0.18, 0.72, 0.98),  0.55),   # Oil Pressure
    ]
    for cx, cy, rad, tick_col, needle_ang in dials:
        d = np.hypot(xx - cx, yy - cy)
        # Chrome bezel ring
        bezel = (d >= rad - 10) & (d <= rad + 4)
        img_g[bezel, :3] = (0.72, 0.74, 0.78)
        face = d < rad - 10
        img_g[face, :3] = (0.025, 0.032, 0.042)
        # Illuminated tick marks around dial
        for ti in range(13):
            a = math.radians(140 + ti * (260.0 / 12.0))
            _draw_thick_line(img_g, cx + math.cos(a)*(rad-28), cy + math.sin(a)*(rad-28),
                             cx + math.cos(a)*(rad-14), cy + math.sin(a)*(rad-14), 4.0, (*tick_col, 1.0))
        # Red-orange glowing gauge needle!
        na = math.radians(270) + needle_ang * 1.9
        _draw_thick_line(img_g, cx, cy, cx + math.cos(na)*(rad-24), cy + math.sin(na)*(rad-24), 5.5, (1.0, 0.22, 0.08, 1.0))
        hub = d < 12
        img_g[hub, :3] = (0.85, 0.85, 0.88)
    # Glowing indicator LEDs along top bezel (Emerg Master, Park Brake, Tank Full 500 GAL!)
    for idx_l, (lx, lcol) in enumerate(((120, (1.0, 0.14, 0.08)), (220, (0.98, 0.72, 0.06)), (320, (0.14, 0.94, 0.44)), (420, (0.14, 0.94, 0.44)), (620, (0.16, 0.78, 1.0)))):
        m = (xx >= lx) & (xx <= lx + 54) & (yy >= 32) & (yy <= 58)
        img_g[m, :3] = lcol
    _save_rgba_png(img_g, gauge_path)
    print(f"  Generated {gauge_path.name}", flush=True)

    # D. ENGINE 9 PF&R BOEC MDT / CAD TACTICAL SCREEN (1024x768 RGBA!)
    mdt_path = OUT_TEX / "engine9_mdt_cad.png"
    img_m = np.zeros((768, 1024, 4), dtype=np.float32)
    img_m[..., :3] = (0.04, 0.07, 0.11); img_m[..., 3] = 1.0
    # Top red PF&R dispatch header bar
    img_m[0:78, :, :3] = (0.68, 0.08, 0.06)
    # Right status panel
    img_m[84:760, 690:1016, :3] = (0.07, 0.11, 0.17)
    # Left tactical FMA 09 grid map (Chavez Blvd, Hawthorne, Belmont, Division + Station 9 marker + cyan water mains!)
    img_m[84:760, 12:680, :3] = (0.06, 0.10, 0.14)
    for gx in range(50, 680, 64):
        img_m[84:760, gx:gx+2, :3] = (0.12, 0.24, 0.34)
    for gy in range(110, 760, 64):
        img_m[gy:gy+2, 12:680, :3] = (0.12, 0.24, 0.34)
    # Highlighted major arterials & cyan optimal dispatch route
    img_m[84:760, 324:338, :3] = (0.95, 0.72, 0.14)  # SE Cesar E Chavez Blvd
    img_m[370:384, 12:680, :3] = (0.16, 0.90, 1.0)   # SE Hawthorne Blvd
    img_m[210:222, 12:680, :3] = (0.16, 0.90, 1.0)   # SE Belmont St
    # Glowing FMA 09 boundary box + Station 9 red pulse square
    img_m[120:720, 60:64, :3] = (1.0, 0.34, 0.24)
    img_m[120:720, 630:634, :3] = (1.0, 0.34, 0.24)
    img_m[120:124, 60:634, :3] = (1.0, 0.34, 0.24)
    img_m[716:720, 60:634, :3] = (1.0, 0.34, 0.24)
    img_m[405:440, 344:379, :3] = (1.0, 0.16, 0.10)  # Station 9 HQ icon
    # Status indicator bars on right panel (EN ROUTE / HYDRANTS / NFPA 1710 / FMA 09)
    for bi, bcol in enumerate(((0.18, 0.92, 0.54), (0.98, 0.74, 0.12), (0.16, 0.78, 1.0), (1.0, 0.28, 0.20), (0.20, 0.88, 0.56))):
        y0 = 110 + bi * 115
        img_m[y0:y0+26, 712:994, :3] = bcol
        img_m[y0+36:y0+84, 712:994, :3] = (0.11, 0.16, 0.24)
    _save_rgba_png(img_m, mdt_path)
    print(f"  Generated {mdt_path.name}", flush=True)

    # E. PORTLAND TRIMET ROUTE 75 AMBER LED HEADSIGN (1024x192 RGBA!)
    led_path = OUT_TEX / "trimet_headsign_75.png"
    img_l = np.zeros((192, 1024, 4), dtype=np.float32)
    img_l[..., :3] = (0.03, 0.03, 0.035); img_l[..., 3] = 1.0
    # Crisp glowing amber LED dot-matrix "75  CESAR CHAVEZ" glyph blocks!
    # Simple 5x7 bitmap font for "75 CESAR CHAVEZ"
    FONT5X7 = {
        "7": ["11111","00001","00010","00100","01000","01000","01000"],
        "5": ["11111","10000","11110","00001","00001","10001","01110"],
        "C": ["01110","10001","10000","10000","10000","10001","01110"],
        "E": ["11111","10000","11110","10000","10000","10000","11111"],
        "S": ["01111","10000","10000","01110","00001","00001","11110"],
        "A": ["01110","10001","10001","11111","10001","10001","10001"],
        "R": ["11110","10001","10001","11110","10100","10010","10001"],
        "H": ["10001","10001","10001","11111","10001","10001","10001"],
        "V": ["10001","10001","10001","10001","10001","01010","00100"],
        "Z": ["11111","00001","00010","00100","01000","10000","11111"],
        " ": ["00000","00000","00000","00000","00000","00000","00000"],
    }
    text = "75  CESAR CHAVEZ"
    cell = 10
    start_x = 32
    start_y = 60
    for ci, ch in enumerate(text):
        rows = FONT5X7.get(ch, FONT5X7[" "])
        ox = start_x + ci * (6 * cell)
        for ry, rstr in enumerate(rows):
            for rx, bit in enumerate(rstr):
                if bit == "1":
                    px0 = ox + rx * cell + 1
                    py0 = start_y + ry * cell + 1
                    img_l[py0:py0+cell-2, px0:px0+cell-2, :3] = (1.0, 0.66, 0.06)
    _save_rgba_png(img_l, led_path)
    print(f"  Generated {led_path.name}", flush=True)

    # F. REALISTIC PORTLAND ARCHITECTURAL ASPHALT COMPOSITION SHINGLES (1024x1024 Albedo + Normal + Roughness!)
    sh_alb_p = OUT_TEX / "roof_shingles_arch_albedo.png"
    sh_nor_p = OUT_TEX / "roof_shingles_arch_normal.png"
    sh_rgh_p = OUT_TEX / "roof_shingles_arch_rough.png"
    rng_np = np.random.default_rng(97214)
    H, W = 1024, 1024
    yy_s, xx_s = np.mgrid[0:H, 0:W]
    row_h = 64
    tab_w = 128
    row_idx = yy_s // row_h
    row_y = (yy_s % row_h).astype(np.float32) / float(row_h)
    x_off = (row_idx % 2) * (tab_w // 2) + ((row_idx * 37) % 41)
    col_idx = ((xx_s + x_off) // tab_w)
    col_x = ((xx_s + x_off) % tab_w).astype(np.float32) / float(tab_w)
    # Per-tab slight architectural slate/granule tone variation
    tab_hash = ((row_idx * 73856093) ^ (col_idx * 19349663)) & 255
    tab_var = 0.84 + (tab_hash.astype(np.float32) / 255.0) * 0.30
    # Fine asphalt mineral granule noise
    gran = rng_np.normal(0.0, 0.045, (H, W)).astype(np.float32)
    # Crisp horizontal course overlap shadow (dark line at bottom of each shingle row) & vertical tab slot
    h_shadow = np.clip(row_y * 7.5, 0.38, 1.0)
    v_slot = np.where((col_x < 0.03) | (col_x > 0.97), 0.52, 1.0).astype(np.float32)
    # Subtle dimensional double-layer architectural shadow on alternate tabs
    dim_layer = np.where((tab_hash % 3) == 0, 0.90, 1.04).astype(np.float32)
    val = np.clip(0.36 * tab_var * h_shadow * v_slot * dim_layer + gran, 0.08, 0.72)
    alb = np.ones((H, W, 4), dtype=np.float32)
    alb[..., 0] = val * 0.96
    alb[..., 1] = val * 0.98
    alb[..., 2] = val * 1.03
    _save_rgba_png(alb, sh_alb_p)
    # Matching tangent-space OpenGL normal map (crisp horizontal shingle step + vertical tab grooves + fine grit!)
    nor = np.ones((H, W, 4), dtype=np.float32)
    nx_m = np.where(col_x < 0.03, -0.35, np.where(col_x > 0.97, 0.35, 0.0)).astype(np.float32) + rng_np.normal(0.0, 0.06, (H, W)).astype(np.float32)
    ny_m = np.where(row_y < 0.12, -0.58, 0.06).astype(np.float32) + rng_np.normal(0.0, 0.06, (H, W)).astype(np.float32)
    nz_m = np.sqrt(np.clip(1.0 - nx_m * nx_m - ny_m * ny_m, 0.1, 1.0))
    nor[..., 0] = nx_m * 0.5 + 0.5
    nor[..., 1] = ny_m * 0.5 + 0.5
    nor[..., 2] = nz_m * 0.5 + 0.5
    _save_rgba_png(nor, sh_nor_p)
    rgh = np.ones((H, W, 4), dtype=np.float32)
    rv = np.clip(0.86 + rng_np.normal(0.0, 0.04, (H, W)).astype(np.float32), 0.72, 0.98)
    rgh[..., 0] = rv; rgh[..., 1] = rv; rgh[..., 2] = rv
    _save_rgba_png(rgh, sh_rgh_p)
    print("  Generated 1024px Architectural Asphalt Shingle PBR set (albedo + normal + roughness)!", flush=True)

    # G. RICH DAMP OREGON SOIL / DIRT / BARK MULCH PBR (1024x1024 Albedo + Normal for terrain_pbr_detail.gdshader!)
    d_alb_p = OUT_TEX / "dirt_oregon_albedo.png"
    d_nor_p = OUT_TEX / "dirt_oregon_normal.png"
    # Multi-frequency damp Pacific NW dark loam + scattered bark chips + fine pebbles
    def _tile_noise(sz, grid, rng_g):
        g = rng_g.random((grid, grid), dtype=np.float32)
        yy, xx = np.mgrid[0:sz, 0:sz]
        fy = (yy / float(sz)) * grid
        fx = (xx / float(sz)) * grid
        y0 = np.floor(fy).astype(np.int32) % grid; y1 = (y0 + 1) % grid
        x0 = np.floor(fx).astype(np.int32) % grid; x1 = (x0 + 1) % grid
        ty = (fy - np.floor(fy)); ty = ty * ty * (3.0 - 2.0 * ty)
        tx = (fx - np.floor(fx)); tx = tx * tx * (3.0 - 2.0 * tx)
        return (g[y0, x0]*(1-tx)*(1-ty) + g[y0, x1]*tx*(1-ty) + g[y1, x0]*(1-tx)*ty + g[y1, x1]*tx*ty)

    h_dirt = (_tile_noise(512, 8, rng_np) * 0.40 + _tile_noise(512, 24, rng_np) * 0.32 +
              _tile_noise(512, 64, rng_np) * 0.18 + rng_np.random((512, 512), dtype=np.float32) * 0.10)
    d_alb = np.ones((512, 512, 4), dtype=np.float32)
    # Rich dark damp Oregon loam / cedar mulch tones
    d_alb[..., 0] = np.clip(0.14 + h_dirt * 0.22, 0.08, 0.44)
    d_alb[..., 1] = np.clip(0.10 + h_dirt * 0.16, 0.05, 0.34)
    d_alb[..., 2] = np.clip(0.06 + h_dirt * 0.10, 0.03, 0.24)
    # Scattered small tan pebbles & cedar bark flecks
    peb = (h_dirt > 0.78).astype(np.float32) * 0.14
    d_alb[..., 0] += peb; d_alb[..., 1] += peb * 0.85; d_alb[..., 2] += peb * 0.65
    _save_rgba_png(d_alb, d_alb_p)
    gx_d = (np.roll(h_dirt, -1, axis=1) - np.roll(h_dirt, 1, axis=1)) * 2.8
    gy_d = (np.roll(h_dirt, -1, axis=0) - np.roll(h_dirt, 1, axis=0)) * 2.8
    nz_d = np.sqrt(np.clip(1.0 - gx_d*gx_d - gy_d*gy_d, 0.15, 1.0))
    d_nor = np.ones((512, 512, 4), dtype=np.float32)
    d_nor[..., 0] = np.clip(-gx_d * 0.5 + 0.5, 0.0, 1.0)
    d_nor[..., 1] = np.clip(-gy_d * 0.5 + 0.5, 0.0, 1.0)
    d_nor[..., 2] = np.clip(nz_d * 0.5 + 0.5, 0.0, 1.0)
    _save_rgba_png(d_nor, d_nor_p)

    # H. PORTLAND CRAFTSMAN HORIZONTAL BEVEL CLAPBOARD LAP SIDING PBR (512x512 Albedo + Normal!)
    s_alb_p = OUT_TEX / "siding_lap_albedo.png"
    s_nor_p = OUT_TEX / "siding_lap_normal.png"
    yy_l, xx_l = np.mgrid[0:512, 0:512]
    board_h = 32  # 16 crisp horizontal clapboard courses!
    by_f = (yy_l % board_h).astype(np.float32) / float(board_h)
    b_idx = yy_l // board_h
    b_tone = 0.94 + (((b_idx * 47) % 13) / 12.0) * 0.08
    grain = _tile_noise(512, 32, rng_np) * 0.05
    lap_ao = np.clip(by_f * 9.0, 0.48, 1.0)  # Crisp horizontal bevel shadow under each clapboard!
    val_l = np.clip((0.86 + 0.10 * by_f) * b_tone * lap_ao + grain, 0.35, 1.0)
    s_alb = np.ones((512, 512, 4), dtype=np.float32)
    s_alb[..., 0] = val_l; s_alb[..., 1] = val_l; s_alb[..., 2] = val_l
    _save_rgba_png(s_alb, s_alb_p)
    s_nor = np.ones((512, 512, 4), dtype=np.float32)
    ny_l = np.where(by_f < 0.10, -0.78, 0.14).astype(np.float32)
    nz_l = np.sqrt(np.clip(1.0 - ny_l * ny_l, 0.1, 1.0))
    s_nor[..., 0] = 0.5; s_nor[..., 1] = ny_l * 0.5 + 0.5; s_nor[..., 2] = nz_l * 0.5 + 0.5
    _save_rgba_png(s_nor, s_nor_p)

    # I. 3D PNW GRASS BLADE TUFT CARD (512x512 RGBA — lush arching grass blades for planting strips & lawns!)
    gt_p = OUT_TEX / "grass_tuft_pnw.png"
    gt = np.zeros((512, 512, 4), dtype=np.float32)
    for bi in range(44):
        bx = rng.uniform(48, 464)
        bh = rng.uniform(190, 420)
        lean = rng.uniform(-95, 95)
        bw = rng.uniform(11, 20)
        g_base = rng.uniform(0.24, 0.42)
        for seg in range(5):
            t0, t1 = seg / 5.0, (seg + 1) / 5.0
            x0 = bx + lean * (t0 * t0)
            y0 = 508 - bh * t0
            x1 = bx + lean * (t1 * t1)
            y1 = 508 - bh * t1
            shade = 0.58 + 0.62 * t1
            col_b = (g_base * 0.48 * shade, g_base * 1.12 * shade, g_base * 0.30 * shade, 1.0)
            _draw_thick_line(gt, x0, y0, x1, y1, bw * (1.0 - 0.72 * t0), col_b)
    _save_rgba_png(gt, gt_p)

    # J. PBOT PAVEMENT STENCIL ATLAS (1024x1024 RGBA 2x2: Left Arrow | Straight Arrow | Bike+Sharrow | BUS ONLY)
    st_p = OUT_TEX / "pbot_stencils_atlas.png"
    st = np.zeros((1024, 1024, 4), dtype=np.float32)
    WHT = (0.94, 0.94, 0.92, 0.95)
    # Q0 (Top-Left [0..512, 0..512]): White Left-Turn Arrow!
    _draw_thick_line(st, 300, 465, 300, 215, 58, WHT)
    _draw_thick_line(st, 300, 235, 160, 175, 54, WHT)
    _draw_thick_line(st, 110, 165, 225, 110, 46, WHT)
    _draw_thick_line(st, 110, 165, 200, 250, 46, WHT)
    # Q1 (Top-Right [512..1024, 0..512]): White Straight Arrow!
    _draw_thick_line(st, 768, 465, 768, 145, 58, WHT)
    _draw_thick_line(st, 768, 70, 660, 215, 52, WHT)
    _draw_thick_line(st, 768, 70, 876, 215, 52, WHT)
    # Q2 (Bottom-Left [0..512, 512..1024]): Official Portland PBOT Bicycle + Sharrow Chevron Stencil!
    # Twin sharrow chevrons above bicycle
    for cy_c in (570, 635):
        _draw_thick_line(st, 256, cy_c, 165, cy_c + 48, 22, WHT)
        _draw_thick_line(st, 256, cy_c, 347, cy_c + 48, 22, WHT)
    # Crisp bicycle icon (front/rear wheels + diamond frame + rider)
    yy_b, xx_b = np.mgrid[512:1024, 0:512]
    for wx, wy in ((256, 760), (256, 935)):
        # Elongated top-down road-perspective wheels
        d_w = np.hypot((xx_b - wx) * 2.2, (yy_b - wy) * 0.9)
        ring_m = (d_w >= 34) & (d_w <= 54)
        st[512:1024, 0:512][ring_m] = WHT
    _draw_thick_line(st, 256, 755, 256, 940, 20, WHT)
    _draw_thick_line(st, 205, 785, 307, 785, 18, WHT)   # handlebars
    _draw_thick_line(st, 222, 845, 290, 845, 22, WHT)   # rider/seat
    # Q3 (Bottom-Right [512..1024, 512..1024]): Crisp White "ONLY" Pavement Word!
    FONT_W = {
        "O": ["01110","10001","10001","10001","10001","10001","01110"],
        "N": ["10001","11001","10101","10011","10001","10001","10001"],
        "L": ["10000","10000","10000","10000","10000","10000","11111"],
        "Y": ["10001","10001","01010","00100","00100","00100","00100"],
    }
    for ci, ch in enumerate("ONLY"):
        ox = 548 + ci * 112
        for ry, row in enumerate(FONT_W[ch]):
            for rx, bit in enumerate(row):
                if bit == "1":
                    st[620 + ry*40 : 620 + (ry+1)*40 - 3, ox + rx*18 : ox + (rx+1)*18 - 2] = WHT
    _save_rgba_png(st, st_p)

    # K. OFFICIAL PORTLAND PBOT SIGN ATLAS (1024x512 RGBA — STOP | SPEED 20 | PED/BIKE | GREEN STREET + TRIMET 75)
    sg_p = OUT_TEX / "pbot_signs_atlas.png"
    sg = np.zeros((512, 1024, 4), dtype=np.float32)
    yy_sg, xx_sg = np.mgrid[0:512, 0:1024]
    # [0..256, 0..256]: Red Octagonal STOP Sign!
    dx0, dy0 = np.abs(xx_sg[:256, :256] - 128), np.abs(yy_sg[:256, :256] - 128)
    oct_d = np.maximum(np.maximum(dx0, dy0), (dx0 + dy0) * 0.7071)
    sg[:256, :256][oct_d <= 118] = (0.95, 0.95, 0.95, 1.0)
    sg[:256, :256][oct_d <= 108] = (0.76, 0.04, 0.04, 1.0)
    # Crisp white "STOP" band
    sg[106:150, 42:214] = (0.96, 0.96, 0.96, 1.0)
    sg[114:142, 48:208] = (0.76, 0.04, 0.04, 1.0)
    for bi in range(4):
        sg[110:146, 52 + bi*38 : 80 + bi*38] = (0.96, 0.96, 0.96, 1.0)
    # [256..512, 0..256]: White "SPEED LIMIT 20" Portland Neighborhood Sign!
    sg[12:244, 290:478] = (0.95, 0.95, 0.94, 1.0)
    sg[22:234, 300:468] = (0.08, 0.08, 0.09, 1.0)
    sg[30:226, 308:460] = (0.95, 0.95, 0.94, 1.0)
    sg[52:74, 328:440] = (0.08, 0.08, 0.09, 1.0)    # SPEED
    sg[84:102, 338:430] = (0.08, 0.08, 0.09, 1.0)   # LIMIT
    sg[124:204, 326:376] = (0.08, 0.08, 0.09, 1.0)  # "2"
    sg[124:204, 392:442] = (0.08, 0.08, 0.09, 1.0)  # "0"
    sg[140:188, 406:428] = (0.95, 0.95, 0.94, 1.0)
    # [512..768, 0..256]: Fluorescent Yellow-Green Portland Ped/Bike Crossing Diamond!
    dx2, dy2 = np.abs(xx_sg[:256, 512:768] - 640), np.abs(yy_sg[:256, 512:768] - 128)
    dia = dx2 + dy2
    sg[:256, 512:768][dia <= 116] = (0.76, 0.95, 0.10, 1.0)
    sg[:256, 512:768][(dia <= 108) & (dia >= 100)] = (0.08, 0.08, 0.09, 1.0)
    sg[84:174, 622:658] = (0.08, 0.08, 0.09, 1.0)   # Ped silhouette
    # [768..1024, 0..256]: TriMet Portland Blue/White/Orange Bus Stop Flag!
    sg[14:242, 816:976] = (0.96, 0.96, 0.96, 1.0)
    sg[14:110, 816:976] = (0.04, 0.24, 0.56, 1.0)   # TriMet Navy top
    sg[110:136, 816:976] = (0.96, 0.36, 0.04, 1.0)  # TriMet Orange band
    sg[154:218, 844:948] = (0.04, 0.24, 0.56, 1.0)  # Route number block
    # [0..1024, 256..512]: Classic Portland PBOT Green Street-Name Blade!
    sg[280:488, 24:1000] = (0.94, 0.95, 0.94, 1.0)
    sg[294:474, 38:986] = (0.03, 0.34, 0.16, 1.0)   # MUTCD Portland Sign Green!
    for wi in range(12):
        sg[344:424, 90 + wi*70 : 142 + wi*70] = (0.95, 0.96, 0.95, 1.0)
    _save_rgba_png(sg, sg_p)

    # L. V8 1:1 PORTLAND STREET-VIEW BOTANICAL, FLOWER, BARK DUST, STONE WALL, FENCE & WATER METER TEXTURES!
    # L1. Lush PNW Evergreen Shrub Card (512x512 RGBA — rhododendron/laurel glossy leaves!)
    bush_p = OUT_TEX / "bush_pnw_shrub.png"
    bm_i = np.zeros((512, 512, 4), dtype=np.float32)
    for pass_i in range(3):
        n_l = 55 if pass_i == 0 else (65 if pass_i == 1 else 40)
        for _ in range(n_l):
            ang_c = rng.uniform(0, math.tau)
            rad_c = rng.uniform(0.0, 178.0) * (0.95 if pass_i == 0 else 0.85)
            lx = 256.0 + math.cos(ang_c) * rad_c
            ly = 278.0 + math.sin(ang_c) * rad_c * 0.86
            if not (48 < lx < 464 and 48 < ly < 490): continue
            shade = 0.62 if pass_i == 0 else (0.95 if pass_i == 1 else 1.24)
            gc = rng.uniform(0.22, 0.36) * shade
            _draw_ellipse(bm_i, lx, ly, rng.uniform(22, 44), rng.uniform(13, 25), rng.uniform(0, math.tau),
                          (gc * 0.44, gc * 1.06, gc * 0.28, 1.0), vein_col=(gc * 0.65, gc * 1.25, gc * 0.40))
    _save_rgba_png(bm_i, bush_p)

    # L2. White Flowering Hydrangea / Mock-Orange Bush Card (matches 1705 & 1713 SE 39th Ave!)
    fwh_p = OUT_TEX / "flower_white_hydrangea.png"
    fw_i = bm_i.copy()
    for _ in range(26):
        cx_f = rng.uniform(96, 416); cy_f = rng.uniform(86, 360)
        for _ in range(11):
            px_f = cx_f + rng.uniform(-28, 28); py_f = cy_f + rng.uniform(-24, 24)
            br = rng.uniform(0.84, 0.99)
            _draw_ellipse(fw_i, px_f, py_f, rng.uniform(9, 16), rng.uniform(8, 15), rng.uniform(0, math.tau),
                          (br, br * 0.99, br * 0.95, 1.0))
    _save_rgba_png(fw_i, fwh_p)

    # L3. PNW Pink Rose & Bluebell-Lavender Garden Flower Cluster Card (matches 1705 arbor & SE Portland yards!)
    fcl_p = OUT_TEX / "flower_pnw_blooms.png"
    fc_i = bm_i.copy()
    flower_pal = [(0.92, 0.34, 0.54), (0.96, 0.62, 0.76), (0.36, 0.44, 0.90), (0.58, 0.46, 0.92), (0.98, 0.82, 0.22)]
    for bi in range(28):
        col_f = flower_pal[bi % len(flower_pal)]
        cx_f = rng.uniform(88, 424); cy_f = rng.uniform(82, 372)
        for _ in range(7):
            px_f = cx_f + rng.uniform(-22, 22); py_f = cy_f + rng.uniform(-20, 20)
            sh = rng.uniform(0.84, 1.06)
            _draw_ellipse(fc_i, px_f, py_f, rng.uniform(8, 15), rng.uniform(7, 13), rng.uniform(0, math.tau),
                          (min(1.0, col_f[0]*sh), min(1.0, col_f[1]*sh), min(1.0, col_f[2]*sh), 1.0))
    _save_rgba_png(fc_i, fcl_p)

    # L4. Manicured Boxwood Hedge PBR (512x512 tightly packed small dark emerald boxwood leaves!)
    bx_alb_p = OUT_TEX / "hedge_boxwood_albedo.png"
    bx_nor_p = OUT_TEX / "hedge_boxwood_normal.png"
    h_bx = (_tile_noise(512, 32, rng_np) * 0.45 + _tile_noise(512, 80, rng_np) * 0.35 + rng_np.random((512, 512), dtype=np.float32) * 0.20)
    bx_alb = np.ones((512, 512, 4), dtype=np.float32)
    bx_alb[..., 0] = np.clip(0.06 + h_bx * 0.14, 0.03, 0.26)
    bx_alb[..., 1] = np.clip(0.16 + h_bx * 0.28, 0.08, 0.48)
    bx_alb[..., 2] = np.clip(0.04 + h_bx * 0.10, 0.02, 0.18)
    _save_rgba_png(bx_alb, bx_alb_p)
    gxb = (np.roll(h_bx, -1, axis=1) - np.roll(h_bx, 1, axis=1)) * 3.2
    gyb = (np.roll(h_bx, -1, axis=0) - np.roll(h_bx, 1, axis=0)) * 3.2
    nzb = np.sqrt(np.clip(1.0 - gxb*gxb - gyb*gyb, 0.15, 1.0))
    bx_nor = np.ones((512, 512, 4), dtype=np.float32)
    bx_nor[..., 0] = np.clip(-gxb*0.5 + 0.5, 0, 1); bx_nor[..., 1] = np.clip(-gyb*0.5 + 0.5, 0, 1); bx_nor[..., 2] = np.clip(nzb*0.5 + 0.5, 0, 1)
    _save_rgba_png(bx_nor, bx_nor_p)

    # L5. Conical Emerald Arborvitae Foliage Card (512x512 RGBA — matches 5-shrub row at 1713 SE 39th Ave!)
    arb_p = OUT_TEX / "arborvitae_foliage.png"
    ar_i = np.zeros((512, 512, 4), dtype=np.float32)
    for row_a in range(18):
        yf = row_a / 17.0
        cy_a = 492 - yf * 442
        half_w = 185 * (1.0 - yf * 0.86) + 18
        n_fr = max(4, int(half_w / 14))
        for _ in range(n_fr):
            fx = 256 + rng.uniform(-half_w, half_w)
            fy = cy_a + rng.uniform(-16, 16)
            shade = 0.72 + 0.42 * yf + rng.uniform(-0.10, 0.10)
            _draw_ellipse(ar_i, fx, fy, rng.uniform(14, 24), rng.uniform(22, 38), rng.uniform(-0.4, 0.4),
                          (0.11 * shade, 0.34 * shade, 0.08 * shade, 1.0))
    _save_rgba_png(ar_i, arb_p)

    # L6. Mossy Portland Basalt Fieldstone Retaining Wall PBR (512x512 Albedo + Normal!)
    sw_alb_p = OUT_TEX / "stone_wall_albedo.png"
    sw_nor_p = OUT_TEX / "stone_wall_normal.png"
    yy_w, xx_w = np.mgrid[0:512, 0:512]
    row_st = yy_w // 64
    ry_st = (yy_w % 64).astype(np.float32) / 64.0
    col_off = (row_st % 2) * 58 + ((row_st * 29) % 37)
    col_st = (xx_w + col_off) // 116
    rx_st = ((xx_w + col_off) % 116).astype(np.float32) / 116.0
    st_h = ((row_st * 9187) ^ (col_st * 3571)) & 255
    mortar = (ry_st < 0.10) | (ry_st > 0.92) | (rx_st < 0.06) | (rx_st > 0.94)
    n_st = _tile_noise(512, 24, rng_np)
    moss = np.clip((_tile_noise(512, 10, rng_np) - 0.56) * 3.4, 0.0, 0.75)
    base_v = 0.24 + (st_h.astype(np.float32) / 255.0) * 0.22 + n_st * 0.10
    sw_alb = np.ones((512, 512, 4), dtype=np.float32)
    r_s = np.where(mortar, 0.14, base_v * 1.04)
    g_s = np.where(mortar, 0.15, base_v * 1.00)
    b_s = np.where(mortar, 0.13, base_v * 0.92)
    sw_alb[..., 0] = r_s * (1 - moss) + 0.14 * moss
    sw_alb[..., 1] = g_s * (1 - moss) + 0.28 * moss
    sw_alb[..., 2] = b_s * (1 - moss) + 0.09 * moss
    _save_rgba_png(sw_alb, sw_alb_p)
    h_st = np.where(mortar, 0.15, 0.72 + n_st * 0.25).astype(np.float32)
    gxs = (np.roll(h_st, -1, axis=1) - np.roll(h_st, 1, axis=1)) * 2.4
    gys = (np.roll(h_st, -1, axis=0) - np.roll(h_st, 1, axis=0)) * 2.4
    nzs = np.sqrt(np.clip(1.0 - gxs*gxs - gys*gys, 0.15, 1.0))
    sw_nor = np.ones((512, 512, 4), dtype=np.float32)
    sw_nor[..., 0] = np.clip(-gxs*0.5 + 0.5, 0, 1); sw_nor[..., 1] = np.clip(-gys*0.5 + 0.5, 0, 1); sw_nor[..., 2] = np.clip(nzs*0.5 + 0.5, 0, 1)
    _save_rgba_png(sw_nor, sw_nor_p)

    # L7. Weathered Western Red Cedar Vertical Fence Boards PBR (512x512 Albedo + Normal!)
    cf_alb_p = OUT_TEX / "cedar_fence_albedo.png"
    cf_nor_p = OUT_TEX / "cedar_fence_normal.png"
    bw_c = 64
    b_ix = xx_w // bw_c
    bx_f = (xx_w % bw_c).astype(np.float32) / float(bw_c)
    btone = 0.78 + (((b_ix * 53) % 11) / 10.0) * 0.30
    grain_v = _tile_noise(512, 48, rng_np) * 0.08
    gap_c = (bx_f < 0.05) | (bx_f > 0.95)
    cf_alb = np.ones((512, 512, 4), dtype=np.float32)
    cf_alb[..., 0] = np.where(gap_c, 0.08, np.clip(0.46 * btone + grain_v, 0.12, 0.75))
    cf_alb[..., 1] = np.where(gap_c, 0.06, np.clip(0.31 * btone + grain_v * 0.7, 0.09, 0.55))
    cf_alb[..., 2] = np.where(gap_c, 0.04, np.clip(0.20 * btone + grain_v * 0.5, 0.06, 0.38))
    _save_rgba_png(cf_alb, cf_alb_p)
    cf_nor = np.ones((512, 512, 4), dtype=np.float32)
    nxc = np.where(bx_f < 0.06, -0.65, np.where(bx_f > 0.94, 0.65, 0.0)).astype(np.float32)
    nzc = np.sqrt(np.clip(1.0 - nxc*nxc, 0.1, 1.0))
    cf_nor[..., 0] = nxc*0.5 + 0.5; cf_nor[..., 1] = 0.5; cf_nor[..., 2] = nzc*0.5 + 0.5
    _save_rgba_png(cf_nor, cf_nor_p)

    # L8. Dark Oregon Hemlock Bark Dust Mulch PBR (512x512 Albedo + Normal — darker, richer fibrous mulch!)
    bk_alb_p = OUT_TEX / "bark_dust_albedo.png"
    bk_nor_p = OUT_TEX / "bark_dust_normal.png"
    h_bk = (_tile_noise(512, 20, rng_np) * 0.35 + _tile_noise(512, 64, rng_np) * 0.40 + rng_np.random((512, 512), dtype=np.float32) * 0.25)
    bk_alb = np.ones((512, 512, 4), dtype=np.float32)
    bk_alb[..., 0] = np.clip(0.11 + h_bk * 0.17, 0.05, 0.32)
    bk_alb[..., 1] = np.clip(0.065 + h_bk * 0.10, 0.03, 0.20)
    bk_alb[..., 2] = np.clip(0.040 + h_bk * 0.06, 0.02, 0.13)
    _save_rgba_png(bk_alb, bk_alb_p)
    gxbk = (np.roll(h_bk, -1, axis=1) - np.roll(h_bk, 1, axis=1)) * 3.4
    gybk = (np.roll(h_bk, -1, axis=0) - np.roll(h_bk, 1, axis=0)) * 3.4
    nzbk = np.sqrt(np.clip(1.0 - gxbk*gxbk - gybk*gybk, 0.15, 1.0))
    bk_nor = np.ones((512, 512, 4), dtype=np.float32)
    bk_nor[..., 0] = np.clip(-gxbk*0.5 + 0.5, 0, 1); bk_nor[..., 1] = np.clip(-gybk*0.5 + 0.5, 0, 1); bk_nor[..., 2] = np.clip(nzbk*0.5 + 0.5, 0, 1)
    _save_rgba_png(bk_nor, bk_nor_p)

    # L9. Galvanized Chain-Link Diamond Wire Mesh Texture (256x256 RGBA alpha!)
    cl_p = OUT_TEX / "chainlink_wire.png"
    cl = np.zeros((256, 256, 4), dtype=np.float32)
    for k in range(-256, 512, 24):
        _draw_thick_line(cl, k, 0, k + 256, 256, 2.2, (0.68, 0.71, 0.74, 0.92))
        _draw_thick_line(cl, k + 256, 0, k, 256, 2.2, (0.62, 0.65, 0.68, 0.92))
    _save_rgba_png(cl, cl_p)

    print("  Generated Oregon Dirt, Bark Dust, Lap Siding, Bushes, Flowers, Boxwood, Arborvitae, Stone Wall, Cedar Fence, Chainlink & PBOT Atlases!", flush=True)


# =============================================================================
# 2. BUILD 2 TRUE AAA BRANCHING ALPHA-LEAF-CARD PNW TREES (60 FPS MULTIMESH!)
# =============================================================================

def _add_branch_tube(bm, uv_layer, p0: Vector, p1: Vector, r0: float, r1: float, segs: int, mat_idx: int, v_scale: float = 0.5):
    dv = p1 - p0
    length = dv.length
    if length < 0.05:
        return
    q = dv.normalized().to_track_quat("Z", "Y")
    rot_m = q.to_matrix()
    ring0, ring1 = [], []
    for k in range(segs):
        a = math.tau * k / segs
        n_loc = Vector((math.cos(a), math.sin(a), 0.0))
        n_w = rot_m @ n_loc
        ring0.append(bm.verts.new(p0 + n_w * r0))
        ring1.append(bm.verts.new(p1 + n_w * r1))
    for k in range(segs):
        nk = (k + 1) % segs
        f = bm.faces.new((ring0[k], ring0[nk], ring1[nk], ring1[k]))
        f.material_index = mat_idx
        f.smooth = True
        u0, u1 = k / float(segs), (k + 1) / float(segs)
        v1 = length * v_scale
        f.loops[0][uv_layer].uv = (u0, 0.0)
        f.loops[1][uv_layer].uv = (u1, 0.0)
        f.loops[2][uv_layer].uv = (u1, v1)
        f.loops[3][uv_layer].uv = (u0, v1)


def _add_foliage_card(bm, uv_layer, origin: Vector, forward: Vector, up_hint: Vector, width: float, length: float, mat_idx: int, bend: float = 0.14):
    """Add a gently curved 2-segment botanical leaf/needle bough card with exact [0..1] UV mapping!"""
    fwd = forward.normalized()
    right = fwd.cross(up_hint)
    if right.length < 1e-4:
        right = fwd.cross(Vector((1, 0, 0)))
    right = right.normalized()
    up = right.cross(fwd).normalized()

    hw = width * 0.5
    p0l = origin - right * hw
    p0r = origin + right * hw
    pm_c = origin + fwd * (length * 0.52) + up * (length * bend * 0.5)
    pml = pm_c - right * (hw * 1.05)
    pmr = pm_c + right * (hw * 1.05)
    pt_c = origin + fwd * length - up * (length * bend)
    ptl = pt_c - right * (hw * 0.72)
    ptr = pt_c + right * (hw * 0.72)

    v0l, v0r = bm.verts.new(p0l), bm.verts.new(p0r)
    vml, vmr = bm.verts.new(pml), bm.verts.new(pmr)
    vtl, vtr = bm.verts.new(ptl), bm.verts.new(ptr)

    for vs, uvs in (
        ((v0l, v0r, vmr, vml), ((0, 0), (1, 0), (1, 0.5), (0, 0.5))),
        ((vml, vmr, vtr, vtl), ((0, 0.5), (1, 0.5), (1, 1.0), (0, 1.0))),
    ):
        f = bm.faces.new(vs)
        f.material_index = mat_idx
        f.smooth = True
        for lp, uv in zip(f.loops, uvs):
            lp[uv_layer].uv = uv


def build_aaa_pnw_trees():
    print("\n=== 2. Building AAA Branching Alpha-Leaf-Card PNW Trees (Douglas Fir & Bigleaf Maple/Oak) ===", flush=True)
    bark_dir = AAA_DIR / "textures" / "tree_bark"
    bark_alb = next(bark_dir.glob("albedo.*"), None)
    bark_nor = next(bark_dir.glob("normal.*"), None)
    bark_rgh = next(bark_dir.glob("roughness.*"), None)

    # --- A. PACIFIC NORTHWEST DOUGLAS FIR (Unit height ~14m, scaled per real GIS DBH in Godot MultiMesh!) ---
    _clear_scene()
    rng = random.Random(4551)
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    H = 14.0
    # Slight natural organic trunk curve (5 segments from Z=0.0 to Z=13.6!)
    pts = [Vector((0, 0, 0)), Vector((0.08, -0.05, 3.2)), Vector((0.12, 0.06, 6.8)), Vector((0.04, 0.04, 10.4)), Vector((0.0, 0.0, 13.8))]
    rads = [0.34, 0.25, 0.18, 0.11, 0.03]
    for i in range(len(pts) - 1):
        _add_branch_tube(bm, uv, pts[i], pts[i+1], rads[i], rads[i+1], 8, 0, v_scale=0.35)

    # 12 irregular whorls of drooping real needle boughs (crossed 3D cards so full volume from EVERY angle!)
    for tier in range(13):
        frac = tier / 12.0
        z = 2.6 + frac * 11.0
        n_boughs = max(4, int(9 - frac * 5))
        b_len = (1.0 - frac * 0.78) * 3.1 + 0.55
        b_wid = b_len * 0.72
        for bi in range(n_boughs):
            ang = math.tau * (bi + rng.uniform(-0.22, 0.22)) / n_boughs + tier * 0.65
            droop = -0.28 + frac * 0.52 + rng.uniform(-0.10, 0.10)
            fwd = Vector((math.cos(ang), math.sin(ang), droop)).normalized()
            orig = Vector((0.06 * (1.0 - frac), 0.02, z + rng.uniform(-0.25, 0.25)))
            # Horizontal drooping bough + tilted crossed volumetric card!
            _add_foliage_card(bm, uv, orig, fwd, Vector((0, 0, 1)), b_wid, b_len, 1, bend=0.18)
            side_up = Vector((-math.sin(ang)*0.55, math.cos(ang)*0.55, 0.84)).normalized()
            _add_foliage_card(bm, uv, orig + fwd * 0.25, fwd, side_up, b_wid * 0.85, b_len * 0.92, 1, bend=0.12)
    # Crown spire needle cards
    for k in range(4):
        ang = k * math.pi * 0.5
        _add_foliage_card(bm, uv, Vector((0, 0, 12.6)), Vector((math.cos(ang)*0.25, math.sin(ang)*0.25, 1.0)), Vector((-math.sin(ang), math.cos(ang), 0.0)), 1.0, 1.7, 1, bend=0.05)

    me = bpy.data.meshes.new("Tree_PNW_DouglasFir_Mesh")
    bm.to_mesh(me); bm.free()
    m_bark = _load_image_material("Mat_PNW_Bark", bark_alb, bark_nor, bark_rgh, roughness=0.92)
    m_fir = _load_image_material("Mat_PNW_FirNeedles", OUT_TEX / "douglas_fir_bough.png", alpha_clip=True, roughness=0.68)
    me.materials.append(m_bark); me.materials.append(m_fir)
    ob = bpy.data.objects.new("Tree_PNW_DouglasFir", me)
    bpy.context.scene.collection.objects.link(ob)
    _export_glb([ob], OUT_ASSETS / "tree_pnw_douglas_fir.glb")
    print(f"  Built tree_pnw_douglas_fir.glb ({len(me.polygons)} polys, { (OUT_ASSETS / 'tree_pnw_douglas_fir.glb').stat().st_size/1e6:.2f} MB)", flush=True)

    # --- B. PACIFIC NORTHWEST BIGLEAF MAPLE / OREGON OAK (Unit height ~11m, curved multi-limbs + sunlit leaf clusters!) ---
    _clear_scene()
    rng = random.Random(97214)
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    # Curved main trunk up to fork at Z=3.4m
    _add_branch_tube(bm, uv, Vector((0, 0, 0)), Vector((0.08, -0.04, 1.8)), 0.32, 0.24, 8, 0, 0.4)
    _add_branch_tube(bm, uv, Vector((0.08, -0.04, 1.8)), Vector((0.05, 0.06, 3.5)), 0.24, 0.19, 8, 0, 0.4)
    # 6 Primary spreading structural limbs + secondary branches + rich crossed foliage cluster cards!
    branch_tips = []
    for i in range(6):
        ang = math.tau * i / 6.0 + rng.uniform(-0.22, 0.22)
        pitch = rng.uniform(0.45, 0.85)
        l1 = rng.uniform(2.8, 3.8)
        p_start = Vector((0.05, 0.04, 3.2 + (i % 2) * 0.45))
        p_mid = p_start + Vector((math.cos(ang) * l1 * math.cos(pitch), math.sin(ang) * l1 * math.cos(pitch), l1 * math.sin(pitch)))
        _add_branch_tube(bm, uv, p_start, p_mid, 0.14, 0.075, 6, 0, 0.5)
        branch_tips.append((p_mid, Vector((math.cos(ang), math.sin(ang), 0.35)).normalized()))
        for sub in (-0.55, 0.55):
            sang = ang + sub + rng.uniform(-0.18, 0.18)
            l2 = rng.uniform(1.8, 2.7)
            p_end = p_mid + Vector((math.cos(sang) * l2 * 0.82, math.sin(sang) * l2 * 0.82, l2 * rng.uniform(0.35, 0.72)))
            _add_branch_tube(bm, uv, p_mid, p_end, 0.07, 0.03, 5, 0, 0.5)
            branch_tips.append((p_end, (p_end - p_mid).normalized()))
    # Central upper crown leader
    _add_branch_tube(bm, uv, Vector((0.05, 0.06, 3.5)), Vector((-0.05, 0.08, 7.6)), 0.16, 0.06, 6, 0, 0.4)
    branch_tips.append((Vector((-0.05, 0.08, 7.6)), Vector((0.0, 0.0, 1.0))))
    branch_tips.append((Vector((0.6, -0.5, 6.8)), Vector((0.3, -0.2, 0.9)).normalized()))
    branch_tips.append((Vector((-0.7, 0.5, 6.9)), Vector((-0.3, 0.2, 0.9)).normalized()))

    # Place rich multi-angled crossed botanical Maple/Oak leaf clusters around EVERY limb tip!
    for tip, tdir in branch_tips:
        for ci in range(7):
            a = rng.uniform(0, math.tau)
            elev = rng.uniform(-0.25, 0.65)
            fdir = Vector((math.cos(a) * math.cos(elev), math.sin(a) * math.cos(elev), math.sin(elev))).normalized()
            orig = tip + fdir * rng.uniform(-0.6, 0.4)
            up_h = Vector((rng.uniform(-0.5, 0.5), rng.uniform(-0.5, 0.5), 1.0)).normalized()
            _add_foliage_card(bm, uv, orig, fdir, up_h, rng.uniform(1.8, 2.7), rng.uniform(2.0, 3.0), 1, bend=0.14)

    me = bpy.data.meshes.new("Tree_PNW_MapleOak_Mesh")
    bm.to_mesh(me); bm.free()
    m_bark2 = _load_image_material("Mat_PNW_MapleBark", bark_alb, bark_nor, bark_rgh, roughness=0.90)
    m_leaf = _load_image_material("Mat_PNW_MapleLeaves", OUT_TEX / "bigleaf_maple_branch.png", alpha_clip=True, roughness=0.62)
    me.materials.append(m_bark2); me.materials.append(m_leaf)
    ob = bpy.data.objects.new("Tree_PNW_MapleOak", me)
    bpy.context.scene.collection.objects.link(ob)
    _export_glb([ob], OUT_ASSETS / "tree_pnw_maple_oak.glb")
    print(f"  Built tree_pnw_maple_oak.glb ({len(me.polygons)} polys, {(OUT_ASSETS / 'tree_pnw_maple_oak.glb').stat().st_size/1e6:.2f} MB)", flush=True)

    # --- C. ULTRA-LIGHT 26-TRI DISTANT LOD TREES (360m-1800m: lush Mt. Tabor & Laurelhurst canopy at 60 FPS!) ---
    for lod_name, h_tot, rad_w, z_base, tex_p, is_con in (
        ("tree_pnw_douglas_fir_lod.glb", 14.0, 2.7, 2.2, OUT_TEX / "douglas_fir_bough.png", True),
        ("tree_pnw_maple_oak_lod.glb",   11.0, 3.6, 2.8, OUT_TEX / "bigleaf_maple_branch.png", False),
    ):
        _clear_scene()
        bm_l = bmesh.new()
        uv_l = bm_l.loops.layers.uv.new("UVMap")
        _add_branch_tube(bm_l, uv_l, Vector((0, 0, 0)), Vector((0, 0, h_tot * 0.65)), 0.30, 0.08, 5, 0, 0.35)
        # 3 intersecting vertical volumetric foliage planes (60° spacing) + 1 top cap plane -> full 360° & aerial silhouette!
        for k in range(3):
            ang = k * (math.pi / 3.0)
            ca, sa = math.cos(ang), math.sin(ang)
            w_bot = rad_w
            w_top = rad_w * (0.18 if is_con else 0.78)
            v0 = bm_l.verts.new((-ca * w_bot, -sa * w_bot, z_base))
            v1 = bm_l.verts.new(( ca * w_bot,  sa * w_bot, z_base))
            v2 = bm_l.verts.new(( ca * w_top,  sa * w_top, h_tot))
            v3 = bm_l.verts.new((-ca * w_top, -sa * w_top, h_tot))
            f = bm_l.faces.new((v0, v1, v2, v3))
            f.material_index = 1
            for lp, uvc in zip(f.loops, ((0, 0), (1, 0), (1, 1), (0, 1))):
                lp[uv_l].uv = uvc
        # Horizontal crown plane so trees look lush & solid from Superman sky view!
        zc = h_tot * (0.62 if is_con else 0.74)
        wc = rad_w * (0.68 if is_con else 0.92)
        hvs = [bm_l.verts.new((-wc, -wc, zc)), bm_l.verts.new((wc, -wc, zc)),
               bm_l.verts.new((wc, wc, zc)), bm_l.verts.new((-wc, wc, zc))]
        fh = bm_l.faces.new(hvs); fh.material_index = 1
        for lp, uvc in zip(fh.loops, ((0, 0), (1, 0), (1, 1), (0, 1))):
            lp[uv_l].uv = uvc
        me_l = bpy.data.meshes.new(lod_name.replace(".glb", "_Mesh"))
        bm_l.to_mesh(me_l); bm_l.free()
        mb_l = _load_image_material("Mat_LOD_Bark", bark_alb, None, None, roughness=0.92)
        mf_l = _load_image_material("Mat_LOD_Foliage_" + ("Fir" if is_con else "Maple"), tex_p, alpha_clip=True, roughness=0.65)
        me_l.materials.append(mb_l); me_l.materials.append(mf_l)
        ob_l = bpy.data.objects.new(lod_name.replace(".glb", ""), me_l)
        bpy.context.scene.collection.objects.link(ob_l)
        _export_glb([ob_l], OUT_ASSETS / lod_name)
        print(f"  Built {lod_name:30s} ({len(me_l.polygons)} polys — 30x faster distant LOD!)", flush=True)


def build_razor_smooth_street_props():
    """
    Build razor-smooth, architecturally authentic Portland PBOT Cobra-Head LED Streetlight (~320 tris)
    and Portland Water Bureau Mueller Super Centurion Fire Hydrant (~420 tris) with ZERO jagged decimation!
    """
    print("\n=== 2B. Building Razor-Smooth Procedural Portland PBOT Streetlight & Water Bureau Hydrant ===", flush=True)

    # 1. PORTLAND PBOT COBRA-HEAD LED STREETLIGHT (8.40m tall, smooth tapered steel pole + upswept mast arm + LED head!)
    _clear_scene()
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    # Bolted octagonal concrete base + steel flange (Z=0.000 -> 0.42m)
    bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=12, radius1=0.22, radius2=0.19, depth=0.36,
                          matrix=Matrix.Translation((0, 0, 0.18)))
    for f in bm.faces:
        f.material_index = 2; f.smooth = False
    # Smooth 12-sided tapered galvanized steel pole (Z=0.34 -> 8.15m)
    prev_n = len(bm.faces)
    _add_branch_tube(bm, uv, Vector((0, 0, 0.34)), Vector((0, 0, 8.18)), 0.115, 0.068, 12, 0, v_scale=0.25)
    # Graceful curved upswept mast arm overhanging roadway (+Y direction, Z=7.60 -> 8.38m, Y=0.0 -> 2.15m!)
    arm_pts = [
        (Vector((0, 0.06, 7.62)), 0.058),
        (Vector((0, 0.65, 8.02)), 0.048),
        (Vector((0, 1.38, 8.28)), 0.040),
        (Vector((0, 2.08, 8.36)), 0.034),
    ]
    for i in range(len(arm_pts) - 1):
        _add_branch_tube(bm, uv, arm_pts[i][0], arm_pts[i+1][0], arm_pts[i][1], arm_pts[i+1][1], 10, 0, v_scale=0.4)
    # Sleek modern die-cast aluminum LED cobra-head luminaire housing
    ret = bmesh.ops.create_cube(bm, size=1.0, matrix=Matrix.Translation((0, 2.34, 8.36)) @ Matrix.Diagonal((0.30, 0.64, 0.11, 1.0)))
    for f in {f for v in ret["verts"] for f in v.link_faces}:
        f.material_index = 0; f.smooth = False
    # Glowing 4000K warm-white LED diffuser lens on underside of cobra head
    ret_l = bmesh.ops.create_cube(bm, size=1.0, matrix=Matrix.Translation((0, 2.36, 8.298)) @ Matrix.Diagonal((0.22, 0.44, 0.02, 1.0)))
    for f in {f for v in ret_l["verts"] for f in v.link_faces}:
        f.material_index = 1; f.smooth = False
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new("PBOT_Streetlight_LED_Mesh")
    bm.to_mesh(me); bm.free()
    m_steel = bpy.data.materials.new("PBOT_GalvanizedSteel"); m_steel.use_nodes = True
    bsdf = m_steel.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = (0.34, 0.37, 0.40, 1.0)
    bsdf.inputs["Metallic"].default_value = 0.78; bsdf.inputs["Roughness"].default_value = 0.34
    m_led = bpy.data.materials.new("PBOT_LED_Lens"); m_led.use_nodes = True
    bsdf2 = m_led.node_tree.nodes["Principled BSDF"]
    bsdf2.inputs["Base Color"].default_value = (1.0, 0.94, 0.82, 1.0)
    bsdf2.inputs["Emission Color"].default_value = (1.0, 0.90, 0.72, 1.0)
    bsdf2.inputs["Emission Strength"].default_value = 2.4; bsdf2.inputs["Roughness"].default_value = 0.15
    m_conc = bpy.data.materials.new("PBOT_ConcretePedestal"); m_conc.use_nodes = True
    m_conc.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.62, 0.61, 0.59, 1.0)
    m_conc.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = 0.88
    me.materials.append(m_steel); me.materials.append(m_led); me.materials.append(m_conc)
    ob = bpy.data.objects.new("PBOT_Streetlight_LED_Smooth", me)
    bpy.context.scene.collection.objects.link(ob)
    _export_glb([ob], OUT_ASSETS / "pbot_streetlight_led.glb")
    print(f"  Built razor-smooth pbot_streetlight_led.glb ({len(me.polygons)} polys, zero decimation artifacts!)", flush=True)

    # 2. PORTLAND WATER BUREAU MUELLER SUPER CENTURION FIRE HYDRANT (0.90m tall, smooth red/chrome cast iron!)
    _clear_scene()
    bm = bmesh.new()
    def add_cyl(pos, r1, r2, h, segs, mi, rot_m=Matrix.Identity(4), smooth=True):
        ret = bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=segs, radius1=r1, radius2=r2, depth=h,
                                    matrix=Matrix.Translation(pos) @ rot_m)
        for f in {f for v in ret["verts"] for f in v.link_faces}:
            f.material_index = mi; f.smooth = smooth
    # Base flange + main hydrant barrel + collar + domed bonnet + pentagon operating nut
    add_cyl((0, 0, 0.04),  0.19, 0.18, 0.08, 12, 0, smooth=False)
    add_cyl((0, 0, 0.38),  0.135, 0.125, 0.62, 14, 0, smooth=True)
    add_cyl((0, 0, 0.70),  0.155, 0.155, 0.06, 14, 1, smooth=True)   # silver bonnet flange (Portland Water Bureau!)
    add_cyl((0, 0, 0.79),  0.135, 0.065, 0.13, 14, 1, smooth=True)   # domed silver bonnet
    add_cyl((0, 0, 0.875), 0.032, 0.028, 0.06, 5,  1, smooth=False)  # pentagon operating nut
    # Front 4.5" Steamer Nozzle (+Y) & Twin 2.5" Side Hose Nozzles (±X) with hex brass/silver caps!
    add_cyl((0, 0.14, 0.46), 0.072, 0.072, 0.12, 12, 1, Matrix.Rotation(math.pi * 0.5, 4, "X"), smooth=True)
    add_cyl((0, 0.21, 0.46), 0.078, 0.078, 0.04, 6,  1, Matrix.Rotation(math.pi * 0.5, 4, "X"), smooth=False)
    for sx in (-1.0, 1.0):
        add_cyl((sx * 0.135, 0, 0.52), 0.048, 0.048, 0.11, 10, 1, Matrix.Rotation(math.pi * 0.5, 4, "Y"), smooth=True)
        add_cyl((sx * 0.195, 0, 0.52), 0.054, 0.054, 0.035, 6, 1, Matrix.Rotation(math.pi * 0.5, 4, "Y"), smooth=False)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me_h = bpy.data.meshes.new("Portland_FireHydrant_Mesh")
    bm.to_mesh(me_h); bm.free()
    m_hred = bpy.data.materials.new("Hydrant_FireRed"); m_hred.use_nodes = True
    b_r = m_hred.node_tree.nodes["Principled BSDF"]
    b_r.inputs["Base Color"].default_value = (0.72, 0.06, 0.04, 1.0)
    b_r.inputs["Metallic"].default_value = 0.25; b_r.inputs["Roughness"].default_value = 0.34
    m_hsil = bpy.data.materials.new("Hydrant_ChromeSilver"); m_hsil.use_nodes = True
    b_s = m_hsil.node_tree.nodes["Principled BSDF"]
    b_s.inputs["Base Color"].default_value = (0.82, 0.84, 0.86, 1.0)
    b_s.inputs["Metallic"].default_value = 0.82; b_s.inputs["Roughness"].default_value = 0.26
    me_h.materials.append(m_hred); me_h.materials.append(m_hsil)
    ob_h = bpy.data.objects.new("Portland_FireHydrant_Smooth", me_h)
    bpy.context.scene.collection.objects.link(ob_h)
    _export_glb([ob_h], OUT_ASSETS / "fire_hydrant_real.glb")
    print(f"  Built razor-smooth fire_hydrant_real.glb ({len(me_h.polygons)} polys, zero decimation artifacts!)", flush=True)

    # 3. 3D PNW GRASS BLADE TUFT (12 tris — lush wind-swaying planting strips, bioswales & residential lawns!)
    _clear_scene()
    bm_g = bmesh.new(); uv_g = bm_g.loops.layers.uv.new("UVMap")
    for k in range(3):
        ang = k * (math.pi / 3.0)
        ca, sa = math.cos(ang) * 0.42, math.sin(ang) * 0.42
        v0 = bm_g.verts.new((-ca, -sa, -0.02)); v1 = bm_g.verts.new((ca, sa, -0.02))
        v2 = bm_g.verts.new(( ca,  sa,  0.34)); v3 = bm_g.verts.new((-ca, -sa, 0.34))
        f = bm_g.faces.new((v0, v1, v2, v3)); f.material_index = 0
        for lp, uvc in zip(f.loops, ((0, 0), (1, 0), (1, 1), (0, 1))):
            lp[uv_g].uv = uvc
    me_g = bpy.data.meshes.new("GrassTuft_PNW_Mesh"); bm_g.to_mesh(me_g); bm_g.free()
    m_gt = _load_image_material("Mat_PNW_GrassTuft", OUT_TEX / "grass_tuft_pnw.png", alpha_clip=True, roughness=0.72)
    me_g.materials.append(m_gt)
    ob_g = bpy.data.objects.new("GrassTuft_PNW", me_g); bpy.context.scene.collection.objects.link(ob_g)
    _export_glb([ob_g], OUT_ASSETS / "grass_tuft_pnw.glb")

    # 4. OFFICIAL PORTLAND PBOT SIGNS (STOP, SPEED 20, PED/BIKE, GREEN STREET BLADE) & TRIMET BUS STOP POLE!
    def _build_sign_glb(fname, uv_box, w_s, h_s, z_c, pole_h, two_sided=False):
        _clear_scene()
        bm_s = bmesh.new(); uv_s = bm_s.loops.layers.uv.new("UVMap")
        # Galvanized U-channel steel post (Z=0.000 -> pole_h)
        ret = bmesh.ops.create_cube(bm_s, size=1.0, matrix=Matrix.Translation((0, 0, pole_h * 0.5)) @ Matrix.Diagonal((0.055, 0.055, pole_h, 1.0)))
        for f in {f for v in ret["verts"] for f in v.link_faces}:
            f.material_index = 0
        # Sign blade plate (+Y face!)
        u0, v0, u1, v1 = uv_box
        hw, hh = w_s * 0.5, h_s * 0.5
        for side_y, flip in ((0.035, False), (-0.035, True)) if two_sided else ((0.035, False),):
            if not flip:
                vs = [bm_s.verts.new((-hw, side_y, z_c - hh)), bm_s.verts.new((hw, side_y, z_c - hh)),
                      bm_s.verts.new(( hw, side_y, z_c + hh)), bm_s.verts.new((-hw, side_y, z_c + hh))]
            else:
                vs = [bm_s.verts.new(( hw, side_y, z_c - hh)), bm_s.verts.new((-hw, side_y, z_c - hh)),
                      bm_s.verts.new((-hw, side_y, z_c + hh)), bm_s.verts.new(( hw, side_y, z_c + hh))]
            f = bm_s.faces.new(vs); f.material_index = 1
            for lp, uvc in zip(f.loops, ((u0, v0), (u1, v0), (u1, v1), (u0, v1))):
                lp[uv_s].uv = uvc
        if not two_sided:
            # Aluminum backing face
            vs_b = [bm_s.verts.new(( hw, 0.030, z_c - hh)), bm_s.verts.new((-hw, 0.030, z_c - hh)),
                    bm_s.verts.new((-hw, 0.030, z_c + hh)), bm_s.verts.new(( hw, 0.030, z_c + hh))]
            bm_s.faces.new(vs_b).material_index = 0
        me_s = bpy.data.meshes.new(fname + "_Mesh"); bm_s.to_mesh(me_s); bm_s.free()
        m_p = bpy.data.materials.new("PBOT_SignPost_Steel"); m_p.use_nodes = True
        m_p.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.58, 0.60, 0.62, 1.0)
        m_p.node_tree.nodes["Principled BSDF"].inputs["Metallic"].default_value = 0.78
        m_p.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = 0.36
        m_face = _load_image_material("PBOT_SignFace", OUT_TEX / "pbot_signs_atlas.png", alpha_clip=True, roughness=0.30)
        me_s.materials.append(m_p); me_s.materials.append(m_face)
        ob_s = bpy.data.objects.new(fname, me_s); bpy.context.scene.collection.objects.link(ob_s)
        _export_glb([ob_s], OUT_ASSETS / fname)

    # Note: PNG y=0 is TOP, Blender UV v=1 is TOP!
    _build_sign_glb("pbot_sign_stop.glb",       (0.00, 0.50, 0.25, 1.00), 0.76, 0.76, 2.35, 2.72)
    _build_sign_glb("pbot_sign_speed20.glb",    (0.25, 0.50, 0.50, 1.00), 0.60, 0.76, 2.30, 2.68)
    _build_sign_glb("pbot_sign_pedbike.glb",    (0.50, 0.50, 0.75, 1.00), 0.76, 0.76, 2.35, 2.72)
    _build_sign_glb("trimet_bus_stop_pole.glb", (0.75, 0.50, 1.00, 1.00), 0.44, 0.64, 2.55, 2.95, two_sided=True)
    _build_sign_glb("pbot_sign_streetname.glb", (0.00, 0.00, 1.00, 0.50), 0.96, 0.24, 3.05, 3.22, two_sided=True)

    # 5. PORTLAND INVERTED-U STAPLE BIKE RACK (Galvanized blue/steel — exact PBOT_Assets/96 coordinates!)
    _clear_scene()
    bm_rk = bmesh.new(); uv_rk = bm_rk.loops.layers.uv.new("UVMap")
    pts_u = [Vector((-0.36, 0, 0.0)), Vector((-0.36, 0, 0.76)), Vector((-0.26, 0, 0.86)),
             Vector(( 0.26, 0, 0.86)), Vector(( 0.36, 0, 0.76)), Vector(( 0.36, 0, 0.0))]
    for i in range(len(pts_u) - 1):
        _add_branch_tube(bm_rk, uv_rk, pts_u[i], pts_u[i+1], 0.026, 0.026, 8, 0, 0.5)
    me_rk = bpy.data.meshes.new("PBOT_BikeStaple_Mesh"); bm_rk.to_mesh(me_rk); bm_rk.free()
    m_rk = bpy.data.materials.new("PBOT_BikeStaple_BlueSteel"); m_rk.use_nodes = True
    m_rk.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.14, 0.34, 0.56, 1.0)
    m_rk.node_tree.nodes["Principled BSDF"].inputs["Metallic"].default_value = 0.75
    m_rk.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = 0.32
    me_rk.materials.append(m_rk)
    ob_rk = bpy.data.objects.new("PBOT_BikeStaple", me_rk); bpy.context.scene.collection.objects.link(ob_rk)
    _export_glb([ob_rk], OUT_ASSETS / "pbot_bike_rack_staple.glb")

    # 6. COMPLETE PORTLAND TRAFFIC SIGNAL CANTILEVER POLE + 3-LAMP SIGNAL HEADS (exact PBOT_Assets/199 intersections!)
    _clear_scene()
    bm_ts = bmesh.new(); uv_ts = bm_ts.loops.layers.uv.new("UVMap")
    _add_branch_tube(bm_ts, uv_ts, Vector((0, 0, 0.0)), Vector((0, 0, 7.6)), 0.16, 0.11, 10, 0, 0.3)
    _add_branch_tube(bm_ts, uv_ts, Vector((0, 0.0, 6.2)), Vector((0, 7.5, 6.45)), 0.11, 0.065, 8, 0, 0.3)
    for hy_s in (3.2, 6.4):
        ret_b = bmesh.ops.create_cube(bm_ts, size=1.0, matrix=Matrix.Translation((0, hy_s, 5.75)) @ Matrix.Diagonal((0.36, 0.42, 1.06, 1.0)))
        for f in {f for v in ret_b["verts"] for f in v.link_faces}: f.material_index = 1
        # Glowing Red / Amber / Green LED signal lenses!
        for l_idx, (lz, lmi) in enumerate(((6.08, 2), (5.75, 3), (5.42, 4))):
            for sx_l in (-0.19, 0.19):
                ret_l = bmesh.ops.create_cube(bm_ts, size=1.0, matrix=Matrix.Translation((sx_l, hy_s, lz)) @ Matrix.Diagonal((0.04, 0.24, 0.24, 1.0)))
                for f in {f for v in ret_l["verts"] for f in v.link_faces}: f.material_index = lmi
    me_ts = bpy.data.meshes.new("PBOT_SignalGantry_Mesh"); bm_ts.to_mesh(me_ts); bm_ts.free()
    def _mk_sig_mat(nm, col, met=0.0, rgh=0.4, em=0.0):
        m = bpy.data.materials.new(nm); m.use_nodes = True; b = m.node_tree.nodes["Principled BSDF"]
        b.inputs["Base Color"].default_value = (*col, 1.0); b.inputs["Metallic"].default_value = met; b.inputs["Roughness"].default_value = rgh
        if em > 0:
            b.inputs["Emission Color"].default_value = (*col, 1.0); b.inputs["Emission Strength"].default_value = em
        return m
    me_ts.materials.append(_mk_sig_mat("Sig_PoleDarkSteel", (0.16, 0.18, 0.20), 0.78, 0.36))
    me_ts.materials.append(_mk_sig_mat("Sig_YellowHousing", (0.90, 0.68, 0.04), 0.10, 0.38))
    me_ts.materials.append(_mk_sig_mat("Sig_RedLens",       (0.95, 0.08, 0.05), 0.0,  0.15, 0.4))
    me_ts.materials.append(_mk_sig_mat("Sig_AmberLens",     (0.98, 0.62, 0.04), 0.0,  0.15, 0.2))
    me_ts.materials.append(_mk_sig_mat("Sig_GreenLens",     (0.08, 0.94, 0.42), 0.0,  0.15, 3.8))
    ob_ts = bpy.data.objects.new("PBOT_SignalGantry", me_ts); bpy.context.scene.collection.objects.link(ob_ts)
    _export_glb([ob_ts], OUT_ASSETS / "pbot_traffic_signal_gantry.glb")

    # 7. NW NATURAL GAS METER & QUARTER-TURN SHUTOFF VALVE (Firefighter critical utility training prop!)
    _clear_scene()
    bm_gm = bmesh.new(); uv_gm = bm_gm.loops.layers.uv.new("UVMap")
    # Vertical ground riser pipe + yellow quarter-turn gas shutoff valve + gray meter body + building feed pipe!
    _add_branch_tube(bm_gm, uv_gm, Vector((-0.24, 0.16, 0.0)), Vector((-0.24, 0.16, 0.88)), 0.022, 0.022, 8, 0, 1.0)
    _add_branch_tube(bm_gm, uv_gm, Vector(( 0.20, 0.16, 0.62)), Vector(( 0.20, 0.00, 0.62)), 0.022, 0.022, 8, 0, 1.0)
    # High-visibility safety yellow quarter-turn gas shutoff valve cock on riser!
    ret_v = bmesh.ops.create_cube(bm_gm, size=1.0, matrix=Matrix.Translation((-0.24, 0.19, 0.52)) @ Matrix.Diagonal((0.11, 0.05, 0.04, 1.0)))
    for f in {f for v in ret_v["verts"] for f in v.link_faces}: f.material_index = 1
    # Gray aluminum diaphragm gas meter housing + black dial register face
    ret_m = bmesh.ops.create_cube(bm_gm, size=1.0, matrix=Matrix.Translation((0.0, 0.18, 0.72)) @ Matrix.Diagonal((0.30, 0.20, 0.34, 1.0)))
    for f in {f for v in ret_m["verts"] for f in v.link_faces}: f.material_index = 0
    ret_d = bmesh.ops.create_cube(bm_gm, size=1.0, matrix=Matrix.Translation((0.0, 0.285, 0.76)) @ Matrix.Diagonal((0.14, 0.02, 0.09, 1.0)))
    for f in {f for v in ret_d["verts"] for f in v.link_faces}: f.material_index = 2
    me_gm = bpy.data.meshes.new("NW_Natural_GasMeter_Mesh"); bm_gm.to_mesh(me_gm); bm_gm.free()
    m_ggray = bpy.data.materials.new("NWN_MeterGray"); m_ggray.use_nodes = True
    m_ggray.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.48, 0.52, 0.56, 1.0)
    m_ggray.node_tree.nodes["Principled BSDF"].inputs["Metallic"].default_value = 0.55
    m_ggray.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = 0.42
    m_gshut = bpy.data.materials.new("NWN_ShutoffYellow"); m_gshut.use_nodes = True
    m_gshut.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.98, 0.76, 0.04, 1.0)
    m_gshut.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = 0.28
    m_gdial = bpy.data.materials.new("NWN_DialBlack"); m_gdial.use_nodes = True
    m_gdial.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.06, 0.07, 0.08, 1.0)
    me_gm.materials.append(m_ggray); me_gm.materials.append(m_gshut); me_gm.materials.append(m_gdial)
    ob_gm = bpy.data.objects.new("NW_Natural_GasMeter", me_gm); bpy.context.scene.collection.objects.link(ob_gm)
    _export_glb([ob_gm], OUT_ASSETS / "utility_gas_meter_nwn.glb")
    print("  Built grass_tuft_pnw, 5 PBOT signs/TriMet pole, bike rack, traffic signal gantry & NW Natural gas meter!", flush=True)


def build_streetview_yard_and_utility_details():
    """
    V8 1:1 GOOGLE STREET VIEW MICRO-DETAIL ASSETS (Bushes, Flowers, Hedges, Bark Dust Beds,
    Red Picket Fence + Red Lattice Arbor, Cedar/Wire & Privacy & Chainlink Fences, Mossy Stone
    Retaining Walls, Portland Water Bureau Curb Water Meters, PGE Electric Meters & PGE Power Poles!)
    """
    print("\n=== 2C. Building 15 V8 Street-View-Matched Yard, Flower, Fence, Water Meter & PGE Power Pole Assets ===", flush=True)

    def _mk_solid_mat(nm, col, rgh=0.65, met=0.0):
        m = bpy.data.materials.new(nm); m.use_nodes = True; b = m.node_tree.nodes["Principled BSDF"]
        b.inputs["Base Color"].default_value = (*col, 1.0); b.inputs["Roughness"].default_value = rgh; b.inputs["Metallic"].default_value = met
        return m

    def _box_uv_bm(bm, uv, scale=0.8):
        for f in bm.faces:
            n = f.normal
            for lp in f.loops:
                co = lp.vert.co
                if abs(n.z) > 0.7: lp[uv].uv = (co.x * scale, co.y * scale)
                elif abs(n.x) > 0.7: lp[uv].uv = (co.y * scale, co.z * scale)
                else: lp[uv].uv = (co.x * scale, co.z * scale)

    def _add_box(bm, cx, cy, cz, sx, sy, sz, mi, rx=0.0, ry=0.0, rz=0.0):
        m = Matrix.Translation((cx, cy, cz)) @ Matrix.Rotation(rz, 4, "Z") @ Matrix.Rotation(ry, 4, "Y") @ Matrix.Rotation(rx, 4, "X") @ Matrix.Diagonal((sx, sy, sz, 1.0))
        ret = bmesh.ops.create_cube(bm, size=1.0, matrix=m)
        for f in {f for v in ret["verts"] for f in v.link_faces}:
            f.material_index = mi

    # 1-3. CROSSED BOTANICAL SHRUB / FLOWER CLUSTERS (Lush PNW Shrub, White Hydrangea, Pink/Blue Garden Blooms!)
    for fname, tex_name, w_s, h_s, mat_nm in (
        ("bush_pnw_shrub.glb",         "bush_pnw_shrub.png",         1.45, 1.18, "Mat_Foliage_PNWShrub"),
        ("flower_white_hydrangea.glb", "flower_white_hydrangea.png", 1.32, 1.05, "Mat_Foliage_WhiteHydrangea"),
        ("flower_pnw_blooms.glb",      "flower_pnw_blooms.png",      1.15, 0.78, "Mat_Foliage_PNWFlowers"),
    ):
        _clear_scene()
        bm = bmesh.new(); uv = bm.loops.layers.uv.new("UVMap")
        for k in range(4):
            ang = k * (math.pi / 4.0)
            ca, sa = math.cos(ang) * (w_s * 0.5), math.sin(ang) * (w_s * 0.5)
            tilt = 0.08 if (k % 2 == 0) else -0.08
            v0 = bm.verts.new((-ca, -sa, -0.03)); v1 = bm.verts.new((ca, sa, -0.03))
            v2 = bm.verts.new(( ca + sa*tilt,  sa - ca*tilt, h_s)); v3 = bm.verts.new((-ca + sa*tilt, -sa - ca*tilt, h_s))
            f = bm.faces.new((v0, v1, v2, v3)); f.material_index = 0
            for lp, uvc in zip(f.loops, ((0, 0), (1, 0), (1, 1), (0, 1))): lp[uv].uv = uvc
        # Crown canopy card on top so shrubs look lush from above too!
        r_t = w_s * 0.44
        vt = [bm.verts.new((-r_t, -r_t, h_s*0.64)), bm.verts.new((r_t, -r_t, h_s*0.64)),
              bm.verts.new(( r_t,  r_t, h_s*0.64)), bm.verts.new((-r_t,  r_t, h_s*0.64))]
        ft = bm.faces.new(vt); ft.material_index = 0
        for lp, uvc in zip(ft.loops, ((0, 0), (1, 0), (1, 1), (0, 1))): lp[uv].uv = uvc
        me = bpy.data.meshes.new(fname + "_Mesh"); bm.to_mesh(me); bm.free()
        me.materials.append(_load_image_material(mat_nm, OUT_TEX / tex_name, alpha_clip=True, roughness=0.68))
        ob = bpy.data.objects.new(fname[:-4], me); bpy.context.scene.collection.objects.link(ob)
        _export_glb([ob], OUT_ASSETS / fname)

    # 4. MANICURED BOXWOOD HEDGE SEGMENT (2.40m x 0.72m x 0.90m — Station 9 south L-hedge & Cesar Apts!)
    _clear_scene()
    bm = bmesh.new(); uv = bm.loops.layers.uv.new("UVMap")
    _add_box(bm, 0.0, 0.0, 0.44, 2.38, 0.72, 0.88, 0)
    bmesh.ops.bevel(bm, geom=list(bm.edges), offset=0.11, segments=1, affect="EDGES")
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    _box_uv_bm(bm, uv, 1.35)
    me = bpy.data.meshes.new("Hedge_Boxwood_Mesh"); bm.to_mesh(me); bm.free()
    me.materials.append(_load_image_material("Mat_Boxwood_Hedge", OUT_TEX / "hedge_boxwood_albedo.png", OUT_TEX / "hedge_boxwood_normal.png", roughness=0.78))
    ob = bpy.data.objects.new("Hedge_Boxwood_Row", me); bpy.context.scene.collection.objects.link(ob)
    _export_glb([ob], OUT_ASSETS / "hedge_boxwood_row.glb")

    # 5. CONICAL EMERALD ARBORVITAE SHRUB (0.88m wide x 1.78m tall — exact match to 5-row at 1713 SE 39th & Laurelhurst Park!)
    _clear_scene()
    bm = bmesh.new(); uv = bm.loops.layers.uv.new("UVMap")
    for k in range(4):
        ang = k * (math.pi / 4.0)
        ca, sa = math.cos(ang) * 0.46, math.sin(ang) * 0.46
        v0 = bm.verts.new((-ca, -sa, -0.02)); v1 = bm.verts.new((ca, sa, -0.02))
        v2 = bm.verts.new(( ca,  sa,  1.80)); v3 = bm.verts.new((-ca, -sa, 1.80))
        f = bm.faces.new((v0, v1, v2, v3)); f.material_index = 0
        for lp, uvc in zip(f.loops, ((0, 0), (1, 0), (1, 1), (0, 1))): lp[uv].uv = uvc
    me = bpy.data.meshes.new("Hedge_Arborvitae_Mesh"); bm.to_mesh(me); bm.free()
    me.materials.append(_load_image_material("Mat_Foliage_Arborvitae", OUT_TEX / "arborvitae_foliage.png", alpha_clip=True, roughness=0.70))
    ob = bpy.data.objects.new("Hedge_Arborvitae", me); bpy.context.scene.collection.objects.link(ob)
    _export_glb([ob], OUT_ASSETS / "hedge_arborvitae.glb")

    # 6. OREGON HEMLOCK BARK DUST MULCH BED (2.8m x 1.5m x 0.14m mounded garden/tree-ring bark mulch bed!)
    _clear_scene()
    bm = bmesh.new(); uv = bm.loops.layers.uv.new("UVMap")
    n_seg = 12
    c_v = bm.verts.new((0.0, 0.0, 0.14))
    mid_vs, out_vs = [], []
    for i in range(n_seg):
        a = math.tau * i / n_seg
        mid_vs.append(bm.verts.new((math.cos(a) * 1.15, math.sin(a) * 0.62, 0.11)))
        out_vs.append(bm.verts.new((math.cos(a) * 1.48, math.sin(a) * 0.80, -0.04)))
    for i in range(n_seg):
        ni = (i + 1) % n_seg
        bm.faces.new((c_v, mid_vs[i], mid_vs[ni])).material_index = 0
        bm.faces.new((mid_vs[i], out_vs[i], out_vs[ni], mid_vs[ni])).material_index = 0
    for f in bm.faces:
        f.smooth = True
        for lp in f.loops: lp[uv].uv = (lp.vert.co.x * 0.9, lp.vert.co.y * 0.9)
    me = bpy.data.meshes.new("BarkDust_Bed_Mesh"); bm.to_mesh(me); bm.free()
    me.materials.append(_load_image_material("Mat_Oregon_BarkDust", OUT_TEX / "bark_dust_albedo.png", OUT_TEX / "bark_dust_normal.png", roughness=0.95))
    ob = bpy.data.objects.new("BarkDust_Mulch_Bed", me); bpy.context.scene.collection.objects.link(ob)
    _export_glb([ob], OUT_ASSETS / "bark_mulch_bed.glb")

    # 7. ICONIC RED WOODEN PICKET FENCE (2.40m wide x 1.08m tall — exact match to 1705 SE 39th across from Station 9!)
    _clear_scene()
    bm = bmesh.new(); uv = bm.loops.layers.uv.new("UVMap")
    # Twin horizontal rails + end posts + 13 pointed red pickets
    _add_box(bm, 0.0, 0.0, 0.28, 2.40, 0.045, 0.075, 0)
    _add_box(bm, 0.0, 0.0, 0.80, 2.40, 0.045, 0.075, 0)
    for px in (-1.18, 1.18): _add_box(bm, px, 0.0, 0.56, 0.09, 0.09, 1.12, 0)
    for pi in range(13):
        px = -1.08 + pi * 0.18
        _add_box(bm, px, 0.032, 0.52, 0.095, 0.022, 0.98, 0)
        _add_box(bm, px, 0.032, 1.04, 0.065, 0.022, 0.09, 0, ry=math.radians(45))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces); _box_uv_bm(bm, uv, 0.8)
    me = bpy.data.meshes.new("Fence_PicketRed_Mesh"); bm.to_mesh(me); bm.free()
    me.materials.append(_mk_solid_mat("Mat_Fence_BarnRed", (0.52, 0.12, 0.11), 0.72))
    ob = bpy.data.objects.new("Fence_Picket_Red", me); bpy.context.scene.collection.objects.link(ob)
    _export_glb([ob], OUT_ASSETS / "fence_picket_red.glb")

    # 8. ICONIC RED WOODEN LATTICE GARDEN ARBOR ARCHWAY (1.55m wide x 2.28m tall — exact match to 1705 SE 39th!)
    _clear_scene()
    bm = bmesh.new(); uv = bm.loops.layers.uv.new("UVMap")
    for sx in (-0.72, 0.72):
        for sy in (-0.34, 0.34): _add_box(bm, sx, sy, 1.10, 0.09, 0.09, 2.20, 0)
        # Side lattice rungs
        for rz in (0.35, 0.70, 1.05, 1.40, 1.75):
            _add_box(bm, sx, 0.0, rz, 0.04, 0.68, 0.04, 0)
        _add_box(bm, sx, 0.0, 1.05, 0.035, 0.04, 1.85, 0, rx=math.radians(22))
        _add_box(bm, sx, 0.0, 1.05, 0.035, 0.04, 1.85, 0, rx=math.radians(-22))
    # Overhead arched pergola beams
    for py in (-0.34, 0.0, 0.34): _add_box(bm, 0.0, py, 2.22, 1.82, 0.07, 0.10, 0)
    for px in (-0.56, -0.28, 0.0, 0.28, 0.56): _add_box(bm, px, 0.0, 2.30, 0.06, 0.92, 0.06, 0)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces); _box_uv_bm(bm, uv, 0.8)
    me = bpy.data.meshes.new("Arbor_LatticeRed_Mesh"); bm.to_mesh(me); bm.free()
    me.materials.append(_mk_solid_mat("Mat_Arbor_BarnRed", (0.50, 0.11, 0.10), 0.72))
    ob = bpy.data.objects.new("Arbor_Lattice_Red", me); bpy.context.scene.collection.objects.link(ob)
    _export_glb([ob], OUT_ASSETS / "arbor_lattice_red.glb")

    # 9. PORTLAND CEDAR POST + HOG-WIRE GARDEN FENCE (2.40m wide x 1.05m tall — exact match to 1719 SE 39th!)
    _clear_scene()
    bm = bmesh.new(); uv = bm.loops.layers.uv.new("UVMap")
    for px in (-1.18, 0.0, 1.18): _add_box(bm, px, 0.0, 0.54, 0.095, 0.095, 1.08, 0)
    _add_box(bm, 0.0, 0.0, 1.03, 2.42, 0.09, 0.055, 0)   # top cedar rail
    _add_box(bm, 0.0, 0.0, 0.12, 2.42, 0.06, 0.055, 0)   # bottom cedar rail
    # Crisp dark metal hog-wire grid bars inside panels
    for wz in (0.30, 0.48, 0.66, 0.84): _add_box(bm, 0.0, 0.0, wz, 2.34, 0.012, 0.012, 1)
    for wi in range(11):
        wx = -1.00 + wi * 0.20
        if abs(wx) > 0.06: _add_box(bm, wx, 0.0, 0.57, 0.012, 0.012, 0.88, 1)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces); _box_uv_bm(bm, uv, 0.8)
    me = bpy.data.meshes.new("Fence_CedarWire_Mesh"); bm.to_mesh(me); bm.free()
    me.materials.append(_load_image_material("Mat_Fence_CedarRail", OUT_TEX / "cedar_fence_albedo.png", OUT_TEX / "cedar_fence_normal.png", roughness=0.82))
    me.materials.append(_mk_solid_mat("Mat_Fence_HogWire", (0.24, 0.26, 0.28), 0.45, 0.72))
    ob = bpy.data.objects.new("Fence_Cedar_Wire", me); bpy.context.scene.collection.objects.link(ob)
    _export_glb([ob], OUT_ASSETS / "fence_cedar_wire.glb")

    # 10. 6-FT WESTERN RED CEDAR PRIVACY FENCE (2.40m wide x 1.82m tall!)
    _clear_scene()
    bm = bmesh.new(); uv = bm.loops.layers.uv.new("UVMap")
    _add_box(bm, 0.0, 0.0, 0.90, 2.38, 0.06, 1.76, 0)
    _add_box(bm, 0.0, 0.0, 1.80, 2.42, 0.11, 0.055, 0)   # cap rail
    for px in (-1.18, 1.18): _add_box(bm, px, 0.0, 0.92, 0.10, 0.10, 1.84, 0)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces); _box_uv_bm(bm, uv, 0.75)
    me = bpy.data.meshes.new("Fence_CedarPrivacy_Mesh"); bm.to_mesh(me); bm.free()
    me.materials.append(_load_image_material("Mat_Fence_CedarPrivacy", OUT_TEX / "cedar_fence_albedo.png", OUT_TEX / "cedar_fence_normal.png", roughness=0.84))
    ob = bpy.data.objects.new("Fence_Wood_Cedar", me); bpy.context.scene.collection.objects.link(ob)
    _export_glb([ob], OUT_ASSETS / "fence_wood_cedar.glb")

    # 11. GALVANIZED CHAIN-LINK YARD FENCE (2.40m wide x 1.25m tall — exact match to 1800 SE 39th Ave!)
    _clear_scene()
    bm = bmesh.new(); uv = bm.loops.layers.uv.new("UVMap")
    for px in (-1.18, 1.18): _add_branch_tube(bm, uv, Vector((px, 0, 0)), Vector((px, 0, 1.26)), 0.028, 0.028, 8, 0, 0.5)
    _add_branch_tube(bm, uv, Vector((-1.18, 0, 1.22)), Vector((1.18, 0, 1.22)), 0.022, 0.022, 8, 0, 0.5)
    vs_cl = [bm.verts.new((-1.18, 0, 0.04)), bm.verts.new((1.18, 0, 0.04)), bm.verts.new((1.18, 0, 1.21)), bm.verts.new((-1.18, 0, 1.21))]
    f_cl = bm.faces.new(vs_cl); f_cl.material_index = 1
    for lp, uvc in zip(f_cl.loops, ((0, 0), (3.0, 0), (3.0, 1.5), (0, 1.5))): lp[uv].uv = uvc
    me = bpy.data.meshes.new("Fence_Chainlink_Mesh"); bm.to_mesh(me); bm.free()
    me.materials.append(_mk_solid_mat("Mat_Galv_Pipe", (0.64, 0.67, 0.70), 0.34, 0.82))
    me.materials.append(_load_image_material("Mat_Chainlink_Wire", OUT_TEX / "chainlink_wire.png", alpha_clip=True, roughness=0.38, metallic=0.75))
    ob = bpy.data.objects.new("Fence_Chainlink", me); bpy.context.scene.collection.objects.link(ob)
    _export_glb([ob], OUT_ASSETS / "fence_chainlink.glb")

    # 12. MOSSY PORTLAND BASALT FIELDSTONE RETAINING WALL (2.40m x 0.36m x 0.58m — 1705, 1713, 1719, 1737 & Laurelhurst!)
    _clear_scene()
    bm = bmesh.new(); uv = bm.loops.layers.uv.new("UVMap")
    _add_box(bm, 0.0, 0.0, 0.24, 2.40, 0.36, 0.54, 0)
    _add_box(bm, 0.0, 0.0, 0.53, 2.42, 0.40, 0.07, 0)  # capstone lip
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces); _box_uv_bm(bm, uv, 0.95)
    me = bpy.data.meshes.new("RetainingWall_Stone_Mesh"); bm.to_mesh(me); bm.free()
    me.materials.append(_load_image_material("Mat_Portland_StoneWall", OUT_TEX / "stone_wall_albedo.png", OUT_TEX / "stone_wall_normal.png", roughness=0.90))
    ob = bpy.data.objects.new("RetainingWall_Stone", me); bpy.context.scene.collection.objects.link(ob)
    _export_glb([ob], OUT_ASSETS / "retaining_wall_stone.glb")

    # 13. PORTLAND WATER BUREAU FLUSH CURB WATER METER BOX (concrete vault collar + cast-iron ribbed WATER lid!)
    _clear_scene()
    bm = bmesh.new(); uv = bm.loops.layers.uv.new("UVMap")
    _add_box(bm, 0.0, 0.0, 0.015, 0.54, 0.38, 0.05, 0)   # flush concrete collar
    _add_box(bm, 0.0, 0.0, 0.036, 0.44, 0.28, 0.02, 1)   # cast-iron ribbed WATER lid
    _add_box(bm, 0.14, 0.0, 0.048, 0.04, 0.04, 0.01, 2)  # brass pentagon bolt slot
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces); _box_uv_bm(bm, uv, 1.5)
    me = bpy.data.meshes.new("WaterMeter_Box_Mesh"); bm.to_mesh(me); bm.free()
    me.materials.append(_mk_solid_mat("Mat_WM_Concrete", (0.68, 0.67, 0.64), 0.92))
    me.materials.append(_mk_solid_mat("Mat_WM_CastIron", (0.18, 0.19, 0.21), 0.62, 0.65))
    me.materials.append(_mk_solid_mat("Mat_WM_BrassBolt", (0.72, 0.58, 0.24), 0.35, 0.85))
    ob = bpy.data.objects.new("WaterMeter_Box_PWB", me); bpy.context.scene.collection.objects.link(ob)
    _export_glb([ob], OUT_ASSETS / "water_meter_box.glb")

    # 14. PGE ELECTRICAL METER SOCKET & CONDUIT MAST (Firefighter utility shutoff training companion to NW Natural gas meter!)
    _clear_scene()
    bm = bmesh.new(); uv = bm.loops.layers.uv.new("UVMap")
    _add_box(bm, 0.0, 0.09, 1.38, 0.26, 0.14, 0.36, 0)   # gray steel meter socket box
    _add_branch_tube(bm, uv, Vector((0, 0.16, 1.40)), Vector((0, 0.26, 1.40)), 0.082, 0.076, 12, 1, 1.0)  # glass watt-hour dome
    _add_branch_tube(bm, uv, Vector((0, 0.08, 1.55)), Vector((0, 0.08, 3.10)), 0.025, 0.025, 8, 0, 0.5)   # galvanized mast conduit
    _add_branch_tube(bm, uv, Vector((0, 0.08, 0.00)), Vector((0, 0.08, 1.22)), 0.020, 0.020, 8, 0, 0.5)   # ground conduit
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new("PGE_ElectricMeter_Mesh"); bm.to_mesh(me); bm.free()
    me.materials.append(_mk_solid_mat("Mat_PGE_MeterGray", (0.54, 0.57, 0.60), 0.42, 0.65))
    me.materials.append(_mk_solid_mat("Mat_PGE_MeterGlass", (0.72, 0.84, 0.90), 0.08, 0.25))
    ob = bpy.data.objects.new("PGE_ElectricMeter", me); bpy.context.scene.collection.objects.link(ob)
    _export_glb([ob], OUT_ASSETS / "utility_electric_meter.glb")

    # 15. PGE WOODEN UTILITY POWER POLE (11.4m weathered creosote cedar pole + twin crossarms + 6 ceramic insulators + gray transformer drum!)
    _clear_scene()
    bm = bmesh.new(); uv = bm.loops.layers.uv.new("UVMap")
    _add_branch_tube(bm, uv, Vector((0, 0, -0.30)), Vector((0, 0, 11.40)), 0.19, 0.125, 10, 0, 0.22)
    # Upper 3-phase high-voltage wooden crossarm @ Z=10.65m (spans X = -1.15 .. +1.15m!)
    _add_box(bm, 0.0, 0.14, 10.65, 2.45, 0.12, 0.14, 0)
    # Diagonal steel V-braces supporting crossarm
    _add_box(bm, -0.42, 0.14, 10.30, 0.03, 0.02, 0.92, 1, ry=math.radians(42))
    _add_box(bm,  0.42, 0.14, 10.30, 0.03, 0.02, 0.92, 1, ry=math.radians(-42))
    # 3 Ceramic bell pin insulators atop crossarm (at X = -1.05, 0.0, +1.05, Z = 10.82m -> wire attach points!)
    for ix in (-1.05, 0.0, 1.05):
        _add_branch_tube(bm, uv, Vector((ix, 0.14, 10.72)), Vector((ix, 0.14, 10.88)), 0.055, 0.035, 8, 2, 1.0)
    # Secondary wooden crossarm @ Z=9.25m + insulators
    _add_box(bm, 0.0, 0.13, 9.25, 1.65, 0.10, 0.12, 0)
    for ix in (-0.68, 0.68):
        _add_branch_tube(bm, uv, Vector((ix, 0.13, 9.31)), Vector((ix, 0.13, 9.43)), 0.042, 0.028, 8, 2, 1.0)
    # Iconic PGE cylindrical gray pole-mounted distribution transformer drum @ Z=8.35m!
    _add_branch_tube(bm, uv, Vector((0.36, -0.18, 7.85)), Vector((0.36, -0.18, 8.85)), 0.25, 0.25, 12, 3, 0.6)
    _add_branch_tube(bm, uv, Vector((0.36, -0.18, 8.85)), Vector((0.36, -0.18, 9.10)), 0.04, 0.03, 6, 2, 1.0)
    # Vertical galvanized riser conduit & streetlight mast bracket detail
    _add_branch_tube(bm, uv, Vector((-0.17, 0.0, 0.0)), Vector((-0.17, 0.0, 8.0)), 0.032, 0.032, 6, 1, 0.4)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new("PGE_PowerPole_Mesh"); bm.to_mesh(me); bm.free()
    bark_dir = AAA_DIR / "textures" / "tree_bark"
    me.materials.append(_load_image_material("Mat_PGE_CreosoteWood", next(bark_dir.glob("albedo.*"), None), next(bark_dir.glob("normal.*"), None), roughness=0.90, tint=(0.48, 0.40, 0.33)))
    me.materials.append(_mk_solid_mat("Mat_PGE_GalvSteel", (0.52, 0.55, 0.58), 0.38, 0.78))
    me.materials.append(_mk_solid_mat("Mat_PGE_CeramicInsul", (0.34, 0.20, 0.14), 0.22, 0.12))
    me.materials.append(_mk_solid_mat("Mat_PGE_TransformerGray", (0.48, 0.52, 0.55), 0.44, 0.42))
    ob = bpy.data.objects.new("PGE_PowerPole", me); bpy.context.scene.collection.objects.link(ob)
    _export_glb([ob], OUT_ASSETS / "power_pole_pge.glb")

    print("  Built ALL 15 V8 Street-View micro-detail assets (bushes, flowers, hedges, bark dust, fences, arbor, stone wall, water meter, electric meter & PGE power pole)!", flush=True)


# =============================================================================
# 3. NORMALIZE ALL CURATED CC0 20K-TRI .GLB MODELS TO EXACT METERS + ZERO CLIPPING!
#    Every model: exact real-world length/height, centered X/Y, exact min_z = 0.000!
# =============================================================================

def _import_normalize_export(src_glb: Path, dst_glb: Path, target_dim: float, dim_axis: str = "H",
                             rot_z_deg: float = 0.0, trimet_skin: bool = False, max_tris: int = 0):
    """
    Import a downloaded CC0 GLB, apply transforms, align forward axis to Blender +Y (= Godot -Z!),
    scale to exact real-world meters (dim_axis='L' length along Y, or 'H' height along Z),
    optionally decimate cleanly (preserving UVs & PBR textures!) for locked 60 FPS GPU rendering,
    and translate so exact bottom vertex sits at Z = 0.000 (ZERO tire/boot ground clipping!).
    """
    if not src_glb.exists():
        print(f"  [skip missing] {src_glb.name}", flush=True)
        return
    _clear_scene()
    bpy.ops.import_scene.gltf(filepath=str(src_glb))
    meshes = [o for o in bpy.context.scene.objects if o.type == "MESH"]
    if not meshes:
        return

    # Bake full parent hierarchy transforms into mesh vertices cleanly!
    bpy.context.view_layer.update()
    for o in meshes:
        mw = o.matrix_world.copy()
        o.parent = None
        o.matrix_world = Matrix.Identity(4)
        o.data.transform(mw)

    # Clean welded vertices + smooth shading + Seam/UV-delimited Decimate (ZERO jagged jigsaw tearing!)
    for o in meshes:
        bm_c = bmesh.new()
        bm_c.from_mesh(o.data)
        bmesh.ops.remove_doubles(bm_c, verts=bm_c.verts, dist=0.0005)
        bmesh.ops.recalc_face_normals(bm_c, faces=bm_c.faces)
        for f in bm_c.faces:
            f.smooth = True
        bm_c.to_mesh(o.data)
        bm_c.free()
        o.data.update()

    if max_tris > 0:
        tot_tris = sum(len(o.data.polygons) for o in meshes)
        if tot_tris > max_tris:
            ratio = max(0.22, min(0.95, float(max_tris) / float(tot_tris)))
            for o in meshes:
                mod = o.modifiers.new(name="Decimate_60FPS", type="DECIMATE")
                mod.decimate_type = "COLLAPSE"
                mod.ratio = ratio
                mod.delimit = {"UV", "SEAM"}
                mod.use_collapse_triangulate = True
                bpy.context.view_layer.objects.active = o
                bpy.ops.object.modifier_apply(modifier=mod.name)
                if len(o.data.polygons) > 0:
                    o.data.polygons.foreach_set("use_smooth", [True] * len(o.data.polygons))
                o.data.update()

    # Rotate around Z if needed so front faces Blender +Y (= Godot -Z!)
    if abs(rot_z_deg) > 0.01:
        rm = Matrix.Rotation(math.radians(rot_z_deg), 4, "Z")
        for o in meshes:
            o.data.transform(rm)

    # Compute exact world bounding box across all mesh vertices
    xs, ys, zs = [], [], []
    for o in meshes:
        for v in o.data.vertices:
            xs.append(v.co.x); ys.append(v.co.y); zs.append(v.co.z)
    minx, maxx = min(xs), max(xs)
    miny, maxy = min(ys), max(ys)
    minz, maxz = min(zs), max(zs)
    sx, sy, sz = maxx - minx, maxy - miny, maxz - minz

    # Auto-orient elongated vehicles so longest horizontal axis runs along Y (front = +Y)!
    if dim_axis == "L" and sx > sy * 1.15:
        rm90 = Matrix.Rotation(math.pi * 0.5, 4, "Z")
        for o in meshes:
            o.data.transform(rm90)
        xs, ys, zs = [], [], []
        for o in meshes:
            for v in o.data.vertices:
                xs.append(v.co.x); ys.append(v.co.y); zs.append(v.co.z)
        minx, maxx = min(xs), max(xs)
        miny, maxy = min(ys), max(ys)
        minz, maxz = min(zs), max(zs)
        sx, sy, sz = maxx - minx, maxy - miny, maxz - minz

    cur_dim = sy if dim_axis == "L" else sz
    scale = target_dim / max(cur_dim, 1e-4)
    cx, cy = 0.5 * (minx + maxx), 0.5 * (miny + maxy)

    # Center X/Y, place exact bottom vertex at Z = 0.000, scale to exact real-world meters!
    tm = Matrix.Diagonal((scale, scale, scale, 1.0)) @ Matrix.Translation((-cx, -cy, -minz))
    for o in meshes:
        o.data.transform(tm)
        o.data.update()

    # Optional: Upgrade Portland TriMet Bus livery & glowing amber "75 CESAR CHAVEZ" LED headsign!
    if trimet_skin:
        # Re-tint lower green strip pixels in bus texture -> Portland TriMet Navy Blue!
        for img in bpy.data.images:
            if img.size[0] > 0 and img.size[1] > 0:
                px = np.array(img.pixels[:], dtype=np.float32).reshape((-1, 4))
                # Detect bright green bus trim pixels (g > r*1.25 and g > b*1.25) -> TriMet Navy Blue (0.04, 0.22, 0.56)!
                is_green = (px[:, 1] > px[:, 0] * 1.25) & (px[:, 1] > px[:, 2] * 1.25) & (px[:, 1] > 0.18)
                if np.any(is_green):
                    px[is_green, 0] = 0.04
                    px[is_green, 1] = 0.24
                    px[is_green, 2] = 0.56
                    img.pixels.foreach_set(px.ravel())
                    img.pack()
        # Add glowing amber "75 CESAR CHAVEZ" LED headsign bar + signature TriMet orange accent stripe!
        bm_t = bmesh.new()
        uv_t = bm_t.loops.layers.uv.new("UVMap")
        new_sy = sy * scale
        new_sx = sx * scale
        new_sz = sz * scale
        # Glowing LED header plaque on front windshield brow (+Y front! Clean dark frame + zero Z-fighting!)
        y_f = new_sy * 0.506
        z_h0, z_h1 = new_sz * 0.80, new_sz * 0.90
        hx = new_sx * 0.36
        v0 = bm_t.verts.new(( hx, y_f, z_h0)); v1 = bm_t.verts.new((-hx, y_f, z_h0))
        v2 = bm_t.verts.new((-hx, y_f, z_h1)); v3 = bm_t.verts.new(( hx, y_f, z_h1))
        f = bm_t.faces.new((v0, v1, v2, v3))
        f.material_index = 0
        for lp, uvc in zip(f.loops, ((0, 0), (1, 0), (1, 1), (0, 1))):
            lp[uv_t].uv = uvc
        # Iconic TriMet bright orange horizontal belt stripe along both sides (offset +0.025m clear of bus body!)
        z_o0, z_o1 = new_sz * 0.31, new_sz * 0.365
        for side_x in (-new_sx * 0.514, new_sx * 0.514):
            va = bm_t.verts.new((side_x, -new_sy * 0.45, z_o0))
            vb = bm_t.verts.new((side_x,  new_sy * 0.45, z_o0))
            vc = bm_t.verts.new((side_x,  new_sy * 0.45, z_o1))
            vd = bm_t.verts.new((side_x, -new_sy * 0.45, z_o1))
            fs = bm_t.faces.new((va, vb, vc, vd) if side_x > 0 else (vb, va, vd, vc))
            fs.material_index = 1
        me_t = bpy.data.meshes.new("TriMet_Livery_Overlay")
        bm_t.to_mesh(me_t); bm_t.free()
        m_led = _load_image_material("TriMet_Headsign_75", OUT_TEX / "trimet_headsign_75.png",
                                     emission_path=OUT_TEX / "trimet_headsign_75.png", emission_strength=3.2, roughness=0.2)
        m_org = bpy.data.materials.new("TriMet_Orange_Stripe")
        m_org.use_nodes = True
        m_org.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.96, 0.34, 0.03, 1.0)
        m_org.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = 0.25
        me_t.materials.append(m_led); me_t.materials.append(m_org)
        o_t = bpy.data.objects.new("TriMet_Overlay", me_t)
        bpy.context.scene.collection.objects.link(o_t)
        meshes.append(o_t)

    _export_glb(meshes, dst_glb)
    print(f"  Normalized {dst_glb.name:28s} -> {sx*scale:.2f}x{sy*scale:.2f}x{sz*scale:.2f}m (min_z=0.000, {dst_glb.stat().st_size/1e6:.2f} MB)", flush=True)


def normalize_all_cc0_models():
    print("\n=== 3. Normalizing ALL Curated Realistic CC0 Models (Exact Real-World Meters + Zero Clipping!) ===", flush=True)
    # Note: Mint frontImageUrl looks from -Y (or +Z in glTF -> -Y in Blender after import!).
    # Wait: glTF +Z imports into Blender as -Y! So rotating rot_z_deg=180 maps Mint's front to Blender +Y (= Godot -Z forward)!
    specs = [
        # (src_key, dst_name, target_m, axis, rot_z_deg, trimet_skin, max_tris)
        # Keep hero apparatus & buses crisp & smooth-shaded (NO jagged jigsaw collapse!)
        ("heavy_rescue_truck",  "engine9_exterior_pierce.glb", 9.40, "L", 180.0, False, 17500),
        ("fire_truck_hero",     "engine_backup_pierce.glb",    9.30, "L", 180.0, False, 12000),
        ("ambulance_box",       "amr_ambulance.glb",           7.10, "L", 180.0, False, 9500),
        ("bus_electric_city",   "portland_trimet_bus.glb",    12.20, "L", 180.0, True,  11500),
        ("car_tesla_ev_suv",    "car_tesla_y.glb",             4.75, "L", 180.0, False, 6500),
        ("car_white_coupe_suv", "car_white_suv.glb",           4.72, "L", 180.0, False, 6500),
        ("car_black_sedan",     "car_black_sedan.glb",         4.82, "L", 180.0, False, 6500),
        ("car_green_crossover", "car_green_subaru.glb",        4.68, "L", 180.0, False, 6500),
        ("car_teal_hatchback",  "car_teal_hatchback.glb",      4.45, "L", 180.0, False, 6500),
        ("car_delivery_van",    "car_delivery_van.glb",        5.90, "L", 180.0, False, 6500),
        ("cyclist_woman",       "cyclist_portland.glb",        1.78, "H", 180.0, False, 7500),
        ("bicycle_commuter",    "bicycle_commuter.glb",        1.10, "H", 180.0, False, 6000),
        ("bicycle_mountain",    "bicycle_mountain.glb",        1.08, "H", 180.0, False, 6000),
        ("firefighter_male",    "firefighter_male.glb",        1.82, "H", 180.0, False, 7500),
        ("firefighter_female",  "firefighter_female.glb",      1.74, "H", 180.0, False, 7500),
        ("firefighter_turnout", "firefighter_turnout.glb",     1.62, "H", 180.0, False, 4800),
        ("firefighter_helmet",  "firefighter_helmet.glb",      0.28, "H", 180.0, False, 3200),
        ("fire_extinguisher",   "fire_extinguisher.glb",       0.68, "H", 0.0,   False, 2800),
        ("npc_man_jeans",       "npc_man_jeans.glb",           1.78, "H", 180.0, False, 6000),
        ("npc_man_beanie",      "npc_man_beanie.glb",          1.76, "H", 180.0, False, 6000),
        ("npc_woman_puffer",    "npc_woman_puffer.glb",        1.68, "H", 180.0, False, 6000),
        ("npc_woman_sweater",   "npc_woman_sweater.glb",       1.66, "H", 180.0, False, 6000),
        ("traffic_signal_3",    "pbot_traffic_signal.glb",     1.20, "H", 180.0, False, 3200),
        ("bus_stop_shelter",    "trimet_bus_shelter.glb",      2.55, "H", 180.0, False, 5200),
        ("stop_sign",           "pbot_stop_sign.glb",          2.45, "H", 180.0, False, 2400),
        ("bench_park",          "park_bench.glb",              0.86, "H", 0.0,   False, 3200),
        ("gym_bench_press",     "gym_bench_press.glb",         1.25, "H", 0.0,   False, 4500),
    ]
    for src_k, dst_n, tdim, axis, rdeg, tskin, mtris in specs:
        _import_normalize_export(MOD_DIR / f"{src_k}.glb", OUT_ASSETS / dst_n, tdim, axis, rdeg, tskin, mtris)


# =============================================================================
# 4. BUILD AAA HIGH-DETAIL ENGINE 9 HOLLOW COCKPIT INTERIOR (REAL LEATHER + GAUGES + MDT!)
# =============================================================================

def build_aaa_engine9_cockpit():
    print("\n=== 4. Building AAA Textured Hollow Engine 9 Cockpit (Poly Haven Leather + Real Gauges + MDT CAD!) ===", flush=True)
    _clear_scene()
    col = bpy.context.scene.collection

    leath_dir = AAA_DIR / "textures" / "leather_dark"
    metal_dir = AAA_DIR / "textures" / "metal_plate"
    m_leather = _load_image_material("Cab_Leather_Dash", next(leath_dir.glob("albedo.*"), None),
                                     next(leath_dir.glob("normal.*"), None), next(leath_dir.glob("roughness.*"), None),
                                     roughness=0.52, tint=(0.075, 0.080, 0.090))
    m_steel = _load_image_material("Cab_Brushed_Steel", next(metal_dir.glob("albedo.*"), None),
                                   next(metal_dir.glob("normal.*"), None), next(metal_dir.glob("roughness.*"), None),
                                   roughness=0.28, metallic=0.88, tint=(0.82, 0.84, 0.88))
    m_gauges = _load_image_material("Cab_Pierce_Gauges", OUT_TEX / "engine9_dash_gauges.png",
                                    emission_path=OUT_TEX / "engine9_dash_gauges.png", emission_strength=1.5, roughness=0.18)
    m_mdt = _load_image_material("Cab_BOEC_MDT", OUT_TEX / "engine9_mdt_cad.png",
                                 emission_path=OUT_TEX / "engine9_mdt_cad.png", emission_strength=1.4, roughness=0.15)
    m_red = bpy.data.materials.new("Cab_FireRed_Interior"); m_red.use_nodes = True
    m_red.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.58, 0.03, 0.02, 1.0)
    m_red.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = 0.22
    m_red.node_tree.nodes["Principled BSDF"].inputs["Metallic"].default_value = 0.35
    m_white = bpy.data.materials.new("Cab_Pillar_Trim"); m_white.use_nodes = True
    m_white.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.28, 0.30, 0.33, 1.0)
    m_white.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = 0.42
    m_white.node_tree.nodes["Principled BSDF"].inputs["Metallic"].default_value = 0.25
    m_headliner = bpy.data.materials.new("Cab_Headliner"); m_headliner.use_nodes = True
    m_headliner.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.18, 0.19, 0.21, 1.0)
    m_headliner.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = 0.88
    m_seat = bpy.data.materials.new("Cab_RedVinylSeat"); m_seat.use_nodes = True
    m_seat.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.38, 0.05, 0.04, 1.0)
    m_seat.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = 0.52
    m_yel = bpy.data.materials.new("Cab_AirBrakeYellow"); m_yel.use_nodes = True
    m_yel.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.96, 0.72, 0.04, 1.0)
    m_yel.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = 0.28

    mats = [m_leather, m_steel, m_gauges, m_mdt, m_red, m_white, m_headliner, m_seat, m_yel]
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")

    def add_uv_box(cx, cy, cz, sx, sy, sz, mi, rx=0.0, ry=0.0, rz=0.0, uv_scale=1.0):
        m = Matrix.Translation((cx, cy, cz)) @ Matrix.Rotation(rz, 4, "Z") @ Matrix.Rotation(ry, 4, "Y") @ Matrix.Rotation(rx, 4, "X") @ Matrix.Diagonal((sx, sy, sz, 1.0))
        ret = bmesh.ops.create_cube(bm, size=1.0, matrix=m)
        for f in {f for v in ret["verts"] for f in v.link_faces}:
            f.material_index = mi
            n = f.normal
            for lp in f.loops:
                co = lp.vert.co
                if abs(n.z) > 0.7: lp[uv].uv = (co.x * uv_scale, co.y * uv_scale)
                elif abs(n.x) > 0.7: lp[uv].uv = (co.y * uv_scale, co.z * uv_scale)
                else: lp[uv].uv = (co.x * uv_scale, co.z * uv_scale)

    def add_screen_quad(cx, cy, cz, w, h, mi, rx=0.0, rz=0.0):
        # Faces -Y in Blender (= +Z toward driver eye in Godot!) with exact [0..1] UVs!
        m = Matrix.Translation((cx, cy, cz)) @ Matrix.Rotation(rz, 4, "Z") @ Matrix.Rotation(rx, 4, "X")
        hw, hh = w * 0.5, h * 0.5
        vs = [bm.verts.new(m @ Vector((-hw, 0, -hh))), bm.verts.new(m @ Vector((hw, 0, -hh))),
              bm.verts.new(m @ Vector((hw, 0, hh))),  bm.verts.new(m @ Vector((-hw, 0, hh)))]
        f = bm.faces.new(vs)
        f.material_index = mi
        for lp, uvc in zip(f.loops, ((0, 0), (1, 0), (1, 1), (0, 1))):
            lp[uv].uv = uvc

    # Hollow cab shell (+Y = Forward -> Godot -Z, aligned to 9.4m Pierce Fire Engine!)
    add_uv_box(0.0, +3.10, 0.96, 2.38, 2.65, 0.10, 1, uv_scale=1.2)          # diamond-plate floor
    add_uv_box(0.0, +3.35, 1.18, 0.58, 1.95, 0.40, 0, uv_scale=1.5)          # leather doghouse
    add_uv_box(0.0, +4.36, 1.24, 2.42, 0.20, 0.68, 4)                        # lower front firewall
    add_uv_box(0.0, +4.62, 0.72, 2.50, 0.52, 0.28, 1)                        # visible chrome bumper lip!
    add_uv_box(0.0, +3.10, 2.66, 2.42, 2.68, 0.08, 6)                        # dark interior headliner
    add_uv_box(0.0, +1.76, 1.82, 2.38, 0.10, 1.66, 0)                        # rear cab bulkhead
    # Thin sculpted A-pillars, B-pillars, center split mullion & visors
    for sx in (-1.18, +1.18):
        add_uv_box(sx, +4.36, 2.12, 0.08, 0.10, 1.08, 5)                     # A-pillar
        add_uv_box(sx, +2.88, 2.12, 0.08, 0.14, 1.08, 5)                     # B-pillar
        add_uv_box(sx, +3.10, 1.28, 0.09, 2.60, 0.68, 4)                     # lower red door panel
        add_uv_box(sx, +3.10, 2.59, 0.09, 2.66, 0.14, 5)                     # door top header
        add_uv_box(sx + (-0.06 if sx > 0 else 0.06), +3.55, 1.48, 0.07, 1.10, 0.16, 0, uv_scale=2.0)  # leather armrest
    add_uv_box(0.0, +4.38, 2.08, 0.055, 0.07, 0.96, 6)                       # split windshield center post
    add_uv_box(0.0, +4.36, 2.60, 2.42, 0.12, 0.14, 5)                        # windshield top brow
    add_uv_box(-0.58, +4.22, 2.53, 0.70, 0.15, 0.025, 0, rx=math.radians(22))
    add_uv_box(+0.58, +4.22, 2.53, 0.70, 0.15, 0.025, 0, rx=math.radians(22))
    # Dashboard + Real Pierce Illuminated Gauge Cluster + Real BOEC MDT Laptop!
    add_uv_box(0.0, +4.08, 1.48, 2.28, 0.50, 0.24, 0, uv_scale=1.8)          # leather dashboard
    add_uv_box(-0.62, +4.06, 1.66, 0.64, 0.24, 0.16, 0, uv_scale=2.0)        # gauge binnacle hood
    add_screen_quad(-0.62, +3.93, 1.64, 0.56, 0.22, 2, rx=math.radians(-16)) # REAL SPEEDO/TACH/PSI GAUGES!
    # Center Console BOEC MDT Toughbook (screen offset cleanly along rotated -Y normal toward Driver!)
    add_uv_box(+0.06, +3.80, 1.54, 0.07, 0.07, 0.34, 1)
    add_uv_box(+0.06, +3.79, 1.73, 0.38, 0.032, 0.28, 0, rz=math.radians(22), rx=math.radians(-12))
    add_screen_quad(+0.069, +3.766, 1.73, 0.34, 0.24, 3, rx=math.radians(-12), rz=math.radians(22))  # REAL FMA 09 MDT CAD!
    # Yellow Diamond Air Brake Knob + Overhead Backup Camera Housing
    add_uv_box(-0.18, +3.86, 1.55, 0.055, 0.055, 0.055, 8)
    add_uv_box(0.0, +4.18, 2.48, 0.28, 0.045, 0.16, 0)
    # Twin High-Back Air-Ride Seats
    for sx_s in (-0.62, +0.62):
        add_uv_box(sx_s, +3.24, 1.32, 0.56, 0.54, 0.14, 7)
        add_uv_box(sx_s, +2.94, 1.74, 0.54, 0.14, 0.78, 7, rx=math.radians(-8))
        add_uv_box(sx_s, +2.90, 2.18, 0.32, 0.12, 0.20, 0)
    # Stainless West-Coast Side Mirror Brackets & Back Shells (matched to Godot SubViewport mirror quads!)
    for side, yaw_m in ((-1.0, math.radians(18.0)), (1.0, math.radians(-28.0))):
        mx, my, mz = side * 1.48, +3.96, +2.06
        add_uv_box(side * 1.34, +4.04, 2.34, 0.32, 0.03, 0.03, 1)
        add_uv_box(side * 1.34, +4.04, 1.76, 0.32, 0.03, 0.03, 1)
        add_uv_box(side * 1.48, +4.04, 2.05, 0.03, 0.03, 0.62, 1)
        add_uv_box(mx + math.sin(yaw_m)*0.025, my + math.cos(yaw_m)*0.025, mz, 0.25, 0.045, 0.49, 1, rz=yaw_m)

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new("Engine9_Cockpit_AAA_Mesh")
    bm.to_mesh(me); bm.free()
    for m in mats: me.materials.append(m)
    ob = bpy.data.objects.new("Engine9_Cockpit_AAA", me)
    col.objects.link(ob)
    _export_glb([ob], OUT_ASSETS / "engine9_cockpit_aaa.glb")
    print(f"  Built engine9_cockpit_aaa.glb ({(OUT_ASSETS / 'engine9_cockpit_aaa.glb').stat().st_size/1e6:.2f} MB)", flush=True)


def copy_hdri_and_pbr_textures():
    print("\n=== 5. Copying Poly Haven 4K HDRIs & 12 4-Map PBR Texture Sets into Godot Project ===", flush=True)
    for hdr in (AAA_DIR / "hdri").glob("*.hdr"):
        dst = OUT_HDRI / hdr.name
        if not dst.exists():
            shutil.copy2(hdr, dst)
    for tdir in (AAA_DIR / "textures").iterdir():
        if tdir.is_dir():
            dst_d = OUT_TEX / tdir.name
            dst_d.mkdir(parents=True, exist_ok=True)
            for f in tdir.iterdir():
                dst = dst_d / f.name
                if not dst.exists():
                    shutil.copy2(f, dst)
    print(f"  Synced {len(list(OUT_HDRI.glob('*.hdr')))} HDRIs + {len([d for d in OUT_TEX.iterdir() if d.is_dir()])} PBR texture folders!", flush=True)


def main():
    t0 = time.time()
    yard_only = "--yard-only" in sys.argv
    generate_custom_aaa_textures()
    if not yard_only:
        build_aaa_pnw_trees()
        build_razor_smooth_street_props()
        normalize_all_cc0_models()
        build_aaa_engine9_cockpit()
        copy_hdri_and_pbr_textures()
    build_streetview_yard_and_utility_details()
    print(f"\n=== V8 AAA ASSET PREP COMPLETE IN {time.time()-t0:.1f}s ===", flush=True)


if __name__ == "__main__":
    main()
