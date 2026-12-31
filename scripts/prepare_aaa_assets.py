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
    generate_custom_aaa_textures()
    build_aaa_pnw_trees()
    build_razor_smooth_street_props()
    normalize_all_cc0_models()
    build_aaa_engine9_cockpit()
    copy_hdri_and_pbr_textures()
    print(f"\n=== V5 AAA ASSET PREP COMPLETE IN {time.time()-t0:.1f}s ===", flush=True)


if __name__ == "__main__":
    main()
