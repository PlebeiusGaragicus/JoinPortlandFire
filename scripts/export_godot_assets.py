#!/usr/bin/env python3
"""
EXPORT MODULAR GAME-ENGINE PBR GLB PACKS + HOLLOW DRIVABLE ENGINE 9 CAB +
RUNTIME GIS/DEM/ROUTING DATA FOR THE GODOT 4 (AND FUTURE UE5) FMA 09 SIMULATOR!

Produces `/Users/anon/Documents/Station9FMA/godot_sim/assets/*.glb` and
`/Users/anon/Documents/Station9FMA/godot_sim/data/sim_runtime.json`:
  1. engine9_body.glb           — Hollow AAA drivable Engine 9 cab (crystal-clear split
                                  windshield, open side windows, illuminated dash & gauges,
                                  MDT CAD laptop, air-brake knobs, twin seats, West-Coast
                                  left/right side mirror housings, pump panel, crosslays,
                                  deck gun, ladders, lightbar, chevrons!)
  2. engine9_steering_wheel.glb — Centered rotatable fire-engine steering wheel
  3. engine9_wheel.glb          — Centered heavy apparatus tire + chrome wheel hub
  4. station9_bay1_door.glb     — Separate interactive open/close Bay 1 overhead glass door
  5. station9_hero.glb          — Walkable 2-story Station 9 (Floor1/Floor2/Roof/Site +
                                  Mobile Command 9 + Furnished Cesar Apts & 1722 Craftsman
                                  + crew NPCs & signs — WITHOUT static Engine 9!)
  6. firefighter_player.glb     — Articulated player firefighter (for 3rd-person view!)
  7. vehicle_trimet_bus.glb     — Reusable Portland TriMet Route 75 transit bus (front = -Z)
  8. vehicle_car_sedan.glb      — Reusable sculpted car for live AI traffic (front = -Z)
  9. vehicle_car_suv.glb        — Reusable sculpted SUV/wagon for live AI traffic (front = -Z)
 10. terrain_and_roads.glb      — 4km x 4km USGS 3DEP DEM terrain + draped ESRI & 20cm/px
                                  Summer 2024 orthophotos + wet-asphalt roads + parks/water
 11. buildings_inner_600m.glb   — 2,217 hollow inner-core buildings WITH WALK-IN FRONT
                                  DOORWAYS, punched clear windows, floors, partitions &
                                  11,288 3D furniture pieces (+ separate toggleable roofs!)
 12. buildings_outer_fma9.glb   — 12,898 outer FMA 09 hollow buildings + context skyline
 13. fma9_landmarks.glb         — Walkable 1912 Belmont Firehouse + antique engine,
                                  Mt. Tabor Reservoirs 5 & 6 Gatehouses, Coe Circle
 14. fma9_trees.glb             — 21,394 real Urban Forestry GPS trees
 15. fma9_tactical.glb          — FMA 09 boundary, 30 Fire Blocks, 641 Hydrants,
                                  10,290 Portland Water Bureau mains, target hazards,
                                  NFPA 1710 Dijkstra travel-time isochrones!
 16. sim_runtime.json           — 256x256 USGS DEM elevation grid, OSM road driving graph
                                  for live AI traffic & Dijkstra routing, 641 hydrants,
                                  30 BOEC Fire Block polygons, real FMA 09 dispatch targets!
"""

import json
import math
import random
import sys
import time
from pathlib import Path

import bpy
import bmesh
import numpy as np
from mathutils import Matrix

SCRIPT_DIR = Path(__file__).resolve().parent
ROOT = SCRIPT_DIR.parent
DATA_DIR = ROOT / "data"
SIM_DIR = ROOT / "godot_sim"
ASSETS_DIR = SIM_DIR / "assets"
SIM_DATA_DIR = SIM_DIR / "data"
ASSETS_DIR.mkdir(parents=True, exist_ok=True)
SIM_DATA_DIR.mkdir(parents=True, exist_ok=True)

sys.path.insert(0, str(SCRIPT_DIR))
from geo_utils import (
    FT_TO_M,
    LocalProjection,
    DEMSampler,
    clean_ring_xy,
    ear_clip_triangulate,
    point_in_poly_xy,
    points_in_poly_np,
    make_material,
    build_vectorized_mesh_rot,
)
from build_traffic_and_npcs import _add_articulated_person, _add_box, _add_cyl, _add_sphere


def _clear_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def _export_objs(objs, filepath: Path, apply_mods=True):
    bpy.ops.object.select_all(action="DESELECT")
    valid = []
    for o in objs:
        if o and o.name in bpy.data.objects and o.type in ("MESH", "FONT"):
            o.hide_viewport = False
            o.hide_set(False)
            o.select_set(True)
            valid.append(o)
    if not valid:
        print(f"  [warn] No objects to export for {filepath.name}", flush=True)
        return
    t0 = time.time()
    bpy.ops.export_scene.gltf(
        filepath=str(filepath),
        export_format="GLB",
        use_selection=True,
        export_apply=apply_mods,
        export_yup=True,
        export_materials="EXPORT",
    )
    print(f"  Exported {filepath.name} ({filepath.stat().st_size / 1e6:.2f} MB, {len(valid)} objs, {time.time()-t0:.2f}s)", flush=True)


def _flatten_procedural_materials_for_gltf():
    """
    Ensure every procedural Blender material has clean direct PBR Base Color / Roughness / Metallic
    values so glTF export preserves crisp albedo/metallic/roughness without losing procedural colors!
    (Texture-backed materials like ESRI/PortlandMaps ortho stay untouched!)
    """
    fixed_colors = {
        "St9_PBR_Brick": ((0.36, 0.11, 0.072, 1.0), 0.78, 0.0),
        "St9_PBR_ConcreteBase": ((0.44, 0.43, 0.40, 1.0), 0.86, 0.0),
        "St9_PBR_MetalSiding": ((0.27, 0.30, 0.34, 1.0), 0.38, 0.56),
        "St9_PBR_FiberCement": ((0.58, 0.55, 0.49, 1.0), 0.74, 0.0),
        "St9_PBR_RoofMembrane": ((0.45, 0.47, 0.50, 1.0), 0.64, 0.0),
        "St9_PBR_ApronConcrete": ((0.50, 0.49, 0.46, 1.0), 0.84, 0.0),
        "St9_PBR_Asphalt": ((0.085, 0.092, 0.102, 1.0), 0.52, 0.04),
        "St9_Bay_Interior_Wall": ((0.64, 0.62, 0.59, 1.0), 0.82, 0.0),
        "St9_PBR_Foliage_Evergreen": ((0.055, 0.145, 0.052, 1.0), 0.74, 0.0),
        "St9_PBR_Foliage_Deciduous": ((0.095, 0.215, 0.068, 1.0), 0.70, 0.0),
        "UF_PBR_Conifer_DouglasFir": ((0.048, 0.135, 0.048, 1.0), 0.76, 0.0),
        "UF_PBR_Broadleaf_SummerGreen": ((0.095, 0.210, 0.068, 1.0), 0.70, 0.0),
        "UF_PBR_Broadleaf_OliveSage": ((0.130, 0.220, 0.075, 1.0), 0.72, 0.0),
        "UF_PBR_Heritage_DeepEmerald": ((0.068, 0.185, 0.078, 1.0), 0.70, 0.0),
        "Road_Arterial_PBR_WetAsphalt": ((0.082, 0.088, 0.098, 1.0), 0.42, 0.05),
        "Road_Neighborhood_PBR_Asphalt": ((0.145, 0.152, 0.162, 1.0), 0.76, 0.0),
        "Bldg_SF_Wall_Varied": ((0.60, 0.56, 0.49, 1.0), 0.84, 0.0),
        "Bldg_MF_Wall_Varied": ((0.54, 0.46, 0.39, 1.0), 0.78, 0.0),
        "Bldg_Comm_Wall_Varied": ((0.49, 0.36, 0.28, 1.0), 0.74, 0.0),
        "Bldg_MF_Outer_Windows": ((0.53, 0.45, 0.38, 1.0), 0.76, 0.0),
        "Bldg_Comm_Outer_Windows": ((0.48, 0.36, 0.28, 1.0), 0.72, 0.0),
        "Bldg_SF_Roof_Varied": ((0.22, 0.20, 0.20, 1.0), 0.84, 0.0),
        "Belmont_PBR_Brick": ((0.38, 0.13, 0.085, 1.0), 0.78, 0.0),
        "Belmont_PBR_Sandstone": ((0.66, 0.62, 0.54, 1.0), 0.80, 0.0),
        "Tabor_PBR_Concrete": ((0.52, 0.50, 0.46, 1.0), 0.86, 0.0),
    }
    for m in bpy.data.materials:
        if not m.use_nodes or not m.node_tree:
            continue
        # Keep image-textured materials (ESRI & PortlandMaps orthophotos!) untouched!
        if any(n.type == "TEX_IMAGE" for n in m.node_tree.nodes):
            continue
        bsdf = m.node_tree.nodes.get("Principled BSDF")
        if not bsdf:
            continue
        if m.name in fixed_colors:
            col, rough, met = fixed_colors[m.name]
            # Unlink procedural nodes that glTF can't export cleanly, set clean PBR inputs!
            for inp_name in ("Base Color", "Roughness", "Normal", "Coat Roughness"):
                inp = bsdf.inputs.get(inp_name)
                if inp and inp.is_linked:
                    for lk in list(inp.links):
                        m.node_tree.links.remove(lk)
            bsdf.inputs["Base Color"].default_value = col
            bsdf.inputs["Roughness"].default_value = rough
            bsdf.inputs["Metallic"].default_value = met
        elif m.name in ("Terrain_FMA9_Inside", "Terrain_FMA9_Outside"):
            # Unlink contour procedural ramp so clean sage-green ground exports cleanly
            for inp_name in ("Base Color", "Roughness"):
                inp = bsdf.inputs.get(inp_name)
                if inp and inp.is_linked:
                    for lk in list(inp.links):
                        m.node_tree.links.remove(lk)
            bsdf.inputs["Base Color"].default_value = (0.20, 0.27, 0.17, 1.0) if "Inside" in m.name else (0.19, 0.21, 0.23, 1.0)
            bsdf.inputs["Roughness"].default_value = 0.92


# =============================================================================
# 1. BUILD HOLLOW DRIVABLE AAA ENGINE 9 CAB + SEPARATE STEERING WHEEL & WHEELS!
#    Orientation in Blender: Front = +Y, Right = +X, Up = +Z
#    -> Exports to Godot as: Front = -Z, Right = +X, Up = +Y (Standard Godot!)
# =============================================================================

def build_drivable_engine9_assets():
    print("\n=== Building Hollow Drivable AAA Engine 9 Cab + Steering Wheel + Wheels ===", flush=True)
    _clear_scene()
    col = bpy.context.scene.collection

    mats = [
        make_material(bpy, "E9_FireRed_Paint", (0.60, 0.028, 0.020), roughness=0.18, metallic=0.35),               # 0
        make_material(bpy, "E9_CabWhite_Enamel", (0.88, 0.89, 0.91), roughness=0.22, metallic=0.08),             # 1
        make_material(bpy, "E9_Chrome_Trim", (0.82, 0.84, 0.88), roughness=0.12, metallic=0.96),                 # 2
        make_material(bpy, "E9_Chassis_Dark", (0.075, 0.080, 0.088), roughness=0.72, metallic=0.20),             # 3
        make_material(bpy, "E9_Dash_Charcoal", (0.11, 0.115, 0.125), roughness=0.68, metallic=0.05),             # 4
        make_material(bpy, "E9_CabGlass_Clear", (0.18, 0.28, 0.34), roughness=0.03, metallic=0.10, alpha=0.11),  # 5
        make_material(bpy, "E9_Gold_Stripe", (0.90, 0.68, 0.08), roughness=0.28, metallic=0.45),                 # 6
        make_material(bpy, "E9_Strobe_Red", (1.0, 0.05, 0.03), roughness=0.15, emission=(1.0, 0.06, 0.03), emission_strength=4.5),  # 7
        make_material(bpy, "E9_Headlight_LED", (0.98, 0.98, 1.0), roughness=0.12, emission=(0.98, 0.98, 1.0), emission_strength=3.5),  # 8
        make_material(bpy, "E9_Seat_RedVinyl", (0.42, 0.06, 0.05), roughness=0.52),                              # 9
        make_material(bpy, "E9_Gauge_Glow", (0.15, 0.88, 0.55), roughness=0.20, emission=(0.15, 0.92, 0.58), emission_strength=2.4),  # 10
        make_material(bpy, "E9_MDT_CAD_Screen", (0.08, 0.58, 0.92), roughness=0.15, emission=(0.10, 0.66, 0.98), emission_strength=2.6),  # 11
        make_material(bpy, "E9_Brake_Yellow", (0.95, 0.72, 0.04), roughness=0.30),                               # 12
        make_material(bpy, "E9_Headliner_Grey", (0.28, 0.29, 0.31), roughness=0.84),                             # 13
        make_material(bpy, "E9_Tire_Rubber", (0.055, 0.058, 0.062), roughness=0.90),                             # 14
    ]
    (m_red, m_white, m_chrome, m_dark, m_dash, m_glass, m_gold, m_strobe,
     m_head, m_seat, m_gauge, m_mdt, m_yel, m_headliner, m_rubber) = range(15)

    bm = bmesh.new()

    # --- HEAVY CHASSIS FRAME & EXTENDED FRONT CHROME BUMPER (+Y = FORWARD!) ---
    _add_box(bm, 0.0, -0.10, 0.62, 2.08, 8.90, 0.32, m_dark)                  # chassis rails
    _add_box(bm, 0.0, +4.62, 0.64, 2.54, 0.62, 0.34, m_chrome)                # front chrome bumper
    _add_cyl(bm, -0.68, +4.78, 0.86, 0.11, 0.10, 0.26, segs=12, mat_idx=m_chrome)  # iconic front bell!
    _add_box(bm, +0.70, +4.74, 0.78, 0.45, 0.30, 0.24, m_chrome)              # front trash-line hose box
    _add_box(bm, 0.0, -4.60, 0.64, 2.52, 0.42, 0.20, m_chrome)                # rear chrome tailboard step

    # --- HOLLOW WALK-IN / SIT-IN DRIVER & CREW CAB (Y in [+1.65, +4.42]) ---
    # Cab floor + doghouse center tunnel + interior floor mats
    _add_box(bm, 0.0, +3.04, 0.94, 2.44, 2.74, 0.12, m_dark)                  # cab floor
    _add_box(bm, 0.0, +3.30, 1.18, 0.56, 2.05, 0.42, m_dash)                  # engine doghouse tunnel
    # Lower front nose cowl (stops cleanly at Z=1.60 so windshield is 100% OPEN & CLEAR!)
    _add_box(bm, 0.0, +4.35, 1.24, 2.46, 0.24, 0.72, m_red)                   # lower front wall
    _add_box(bm, 0.0, +4.34, 1.56, 2.46, 0.22, 0.10, m_white)                 # white stripe beltline on nose
    # Front chrome radiator grille + quad LED headlights + front strobes
    _add_box(bm, 0.0, +4.48, 1.18, 1.28, 0.06, 0.54, m_chrome)
    for gz in (1.00, 1.12, 1.24, 1.36):
        _add_box(bm, 0.0, +4.51, gz, 1.16, 0.04, 0.04, m_dark)
    for hx in (-0.94, +0.94):
        _add_box(bm, hx, +4.48, 1.12, 0.36, 0.07, 0.20, m_head)               # headlights
        _add_box(bm, hx, +4.48, 1.40, 0.32, 0.07, 0.14, m_strobe)             # front warning strobes
        _add_box(bm, hx * 1.32, +4.10, 1.04, 0.05, 0.22, 0.14, m_strobe)      # intersection warning strobes

    # Sculpted hollow cab pillars (thin A-pillars, split windshield center mullion, B-pillars, C-pillars!)
    for sx in (-1.20, +1.20):
        _add_box(bm, sx, +4.36, 2.12, 0.08, 0.10, 1.08, m_white)              # A-pillar (front left/right)
        _add_box(bm, sx, +2.86, 2.12, 0.08, 0.16, 1.08, m_white)              # B-pillar (between front/crew doors)
        _add_box(bm, sx, +1.72, 2.12, 0.08, 0.18, 1.08, m_white)              # C-pillar (rear of cab)
        # Lower solid red side doors (stops cleanly at window sill Z=1.64!)
        _add_box(bm, sx, +3.04, 1.28, 0.10, 2.66, 0.68, m_red)
        _add_box(bm, sx + (0.04 if sx > 0 else -0.04), +3.04, 1.44, 0.04, 2.68, 0.18, m_white)
        _add_box(bm, sx + (0.05 if sx > 0 else -0.05), +3.04, 1.54, 0.03, 2.68, 0.04, m_gold)
        _add_box(bm, sx + (0.05 if sx > 0 else -0.05), +3.04, 1.34, 0.03, 2.68, 0.04, m_gold)
        # Upper door header rail above windows (Z=2.50..2.66)
        _add_box(bm, sx, +3.04, 2.58, 0.10, 2.74, 0.16, m_white)
        # Interior door armrest panel
        _add_box(bm, sx + (-0.07 if sx > 0 else 0.07), +3.55, 1.46, 0.08, 1.15, 0.18, m_dash)
        # Exterior chrome vertical grab handle behind front door!
        _add_cyl(bm, sx + (0.08 if sx > 0 else -0.08), +2.84, 1.75, 0.018, 0.018, 0.68, segs=8, mat_idx=m_chrome)

    # Center split-windshield mullion + upper windshield header + twin interior sun visors!
    _add_box(bm, 0.0, +4.39, 2.08, 0.055, 0.07, 0.96, m_dark)                 # thin center mullion
    _add_box(bm, 0.0, +4.36, 2.59, 2.46, 0.14, 0.16, m_white)                 # upper windshield brow
    _add_box(bm, -0.58, +4.22, 2.53, 0.72, 0.16, 0.03, m_dash, rot_x=math.radians(22))  # driver sun visor
    _add_box(bm, +0.58, +4.22, 2.53, 0.72, 0.16, 0.03, m_dash, rot_x=math.radians(22))  # officer sun visor

    # Cab roof + interior headliner + rear bulkhead wall
    _add_box(bm, 0.0, +3.04, 2.71, 2.48, 2.76, 0.10, m_white)                 # outer white roof
    _add_box(bm, 0.0, +3.04, 2.65, 2.34, 2.62, 0.03, m_headliner)             # interior grey headliner
    _add_box(bm, 0.0, +1.68, 1.82, 2.42, 0.12, 1.72, m_red)                   # rear cab wall (solid into pump)
    _add_box(bm, 0.0, +1.76, 1.82, 2.34, 0.04, 1.66, m_dash)                  # interior rear cab liner

    # Ultra-clear subtle glass panes for split windshield & crew side windows (front door windows ultra-subtle!)
    _add_box(bm, -0.59, +4.39, 2.06, 1.12, 0.02, 0.88, m_glass)               # left windshield pane
    _add_box(bm, +0.59, +4.39, 2.06, 1.12, 0.02, 0.88, m_glass)               # right windshield pane
    for sx in (-1.21, +1.21):
        _add_box(bm, sx, +3.60, 2.06, 0.015, 1.32, 0.84, m_glass)             # driver/officer clear window
        _add_box(bm, sx, +2.30, 2.06, 0.015, 0.92, 0.84, m_glass)             # rear crew cab clear window

    # --- REALISTIC DRIVER COCKPIT INTERIOR (DASH, GAUGES, MDT, AIR BRAKES, SEATS!) ---
    # Full-width angled dashboard cowl
    _add_box(bm, 0.0, +4.06, 1.48, 2.32, 0.52, 0.26, m_dash)
    _add_box(bm, 0.0, +4.12, 1.61, 2.30, 0.44, 0.05, m_dark)                  # non-glare dash top pad
    # Driver instrument binnacle hood + softly glowing speedometer / air-pressure gauges!
    _add_box(bm, -0.62, +4.06, 1.66, 0.62, 0.26, 0.14, m_dark)                # gauge hood
    _add_box(bm, -0.62, +3.94, 1.63, 0.54, 0.03, 0.11, m_gauge, rot_x=math.radians(-18))  # glowing gauges!
    # Steering column shaft (meets steering wheel hub at (-0.62, +3.72, +1.68)!)
    _add_cyl(bm, -0.62, +3.92, 1.56, 0.048, 0.042, 0.48, segs=10, mat_idx=m_dark, axis="Y", rot_x=math.radians(-26))
    # Pedals (accelerator & brake)
    _add_box(bm, -0.48, +4.08, 1.06, 0.08, 0.04, 0.16, m_chrome)
    _add_box(bm, -0.64, +4.06, 1.08, 0.12, 0.04, 0.14, m_dark)
    # Center Console MDT / CAD Tactical Toughbook mounted angled toward Driver!
    _add_box(bm, +0.06, +3.80, 1.54, 0.08, 0.08, 0.34, m_dark)                # steel RAM mount post
    _add_box(bm, +0.06, +3.76, 1.72, 0.36, 0.04, 0.26, m_dark, rot_z=math.radians(20), rot_x=math.radians(-12))
    _add_box(bm, +0.05, +3.74, 1.72, 0.32, 0.02, 0.22, m_mdt, rot_z=math.radians(20), rot_x=math.radians(-12))  # glowing CAD screen!
    # Yellow Diamond Parking Brake + Red Emergency Lightbar Switch Bank!
    _add_box(bm, -0.18, +3.86, 1.55, 0.06, 0.06, 0.06, m_yel)                 # yellow air parking brake knob
    _add_box(bm, -0.08, +3.86, 1.55, 0.05, 0.05, 0.05, m_strobe)              # red emergency master switch!
    # Overhead Rearview Backup Monitor housing (above center windshield)
    _add_box(bm, 0.0, +4.18, 2.48, 0.28, 0.05, 0.16, m_dark)
    # Twin High-Back Air-Ride Captain Seats (Driver X=-0.62, Officer X=+0.62) + Rear Crew Seats
    for sx_s in (-0.62, +0.62):
        _add_box(bm, sx_s, +3.22, 1.12, 0.44, 0.44, 0.28, m_dark)             # air-ride pedestal
        _add_box(bm, sx_s, +3.26, 1.32, 0.56, 0.54, 0.14, m_seat)             # seat cushion
        _add_box(bm, sx_s, +2.96, 1.74, 0.54, 0.14, 0.78, m_seat, rot_x=math.radians(-8))  # backrest
        _add_box(bm, sx_s, +2.92, 2.18, 0.32, 0.12, 0.20, m_dark)             # headrest
    # Rear crew seats facing forward (Y=+2.05)
    for sx_r in (-0.75, +0.75):
        _add_box(bm, sx_r, +2.10, 1.30, 0.54, 0.52, 0.14, m_seat)
        _add_box(bm, sx_r, +1.84, 1.72, 0.52, 0.14, 0.74, m_seat)

    # --- EXTERIOR WEST-COAST STAINLESS SIDE MIRROR HOUSINGS (LEFT & RIGHT!) ---
    # Exact positions matched by Godot's live SubViewport Mirror Screens!
    # Left (Driver) mirror center:  Blender (-1.48, +3.96, +2.06), yaw = +18 deg (angled toward driver eye!)
    # Right (Officer) mirror center: Blender (+1.48, +3.96, +2.06), yaw = -28 deg (angled toward driver eye!)
    for side, yaw_m in ((-1.0, math.radians(18.0)), (1.0, math.radians(-28.0))):
        mx, my, mz = side * 1.48, +3.96, +2.06
        # Upper & lower stainless C-arms bolting to A-pillar/door frame
        _add_cyl(bm, side * 1.35, +4.04, 2.34, 0.016, 0.016, 0.34, segs=8, mat_idx=m_chrome, axis="X")
        _add_cyl(bm, side * 1.35, +4.04, 1.76, 0.016, 0.016, 0.34, segs=8, mat_idx=m_chrome, axis="X")
        _add_cyl(bm, side * 1.48, +4.04, 2.05, 0.016, 0.016, 0.62, segs=8, mat_idx=m_chrome)
        # Main West-Coast mirror housing back shell (faces +Y slightly, mirror glass goes on -Y face in Godot!)
        _add_box(bm, mx + math.sin(yaw_m)*0.02, my + math.cos(yaw_m)*0.02, mz, 0.24, 0.05, 0.48, m_chrome, rot_z=yaw_m)
        # Lower round convex spotter mirror housing
        _add_cyl(bm, mx, my - 0.01, mz - 0.34, 0.095, 0.095, 0.04, segs=14, mat_idx=m_chrome, axis="Y", rot_z=yaw_m)

    # --- ROOF LIGHTBAR, TWIN CHROME AIR HORNS & BROW SCENE LIGHT! ---
    _add_box(bm, 0.0, +4.02, 2.84, 2.04, 0.32, 0.16, m_strobe)                # red LED lightbar
    _add_box(bm, 0.0, +4.02, 2.84, 0.56, 0.34, 0.17, m_head)                  # center white opticom/takedown
    _add_box(bm, 0.0, +4.32, 2.68, 1.44, 0.14, 0.09, m_head)                  # front brow scene light
    for ax in (-0.82, +0.82):
        _add_cyl(bm, ax, +3.35, 2.82, 0.04, 0.075, 0.56, segs=10, mat_idx=m_chrome, axis="Y")  # twin chrome air horns!

    # --- MID-SHIP PUMP PANEL + CROSSLAY HOSES + DECK GUN (Y in [+0.45, +1.64]) ---
    _add_box(bm, 0.0, +1.06, 1.72, 2.48, 1.18, 1.80, m_chrome)
    _add_box(bm, 0.0, +1.06, 2.26, 2.52, 0.45, 0.22, m_gold)                  # yellow crosslay 1
    _add_box(bm, 0.0, +1.06, 2.50, 2.52, 0.45, 0.18, m_strobe)                # red crosslay 2
    for px in (-1.27, +1.27):
        _add_cyl(bm, px, +1.06, 1.15, 0.16, 0.16, 0.16, segs=12, mat_idx=m_gold, axis="X")
        _add_box(bm, px, +1.06, 1.82, 0.05, 0.86, 0.56, m_dark)               # pump gauge panel
    _add_cyl(bm, 0.0, +1.05, 2.90, 0.11, 0.11, 0.58, segs=10, mat_idx=m_chrome)
    _add_cyl(bm, 0.0, +1.25, 3.16, 0.08, 0.08, 0.65, segs=10, mat_idx=m_gold, axis="Y")  # brass deck gun!

    # --- REAR APPARATUS BODY + ROLL-UP COMPARTMENTS + LADDERS + CHEVRONS (Y in [-4.45, +0.46]) ---
    _add_box(bm, 0.0, -1.96, 1.82, 2.48, 4.92, 2.04, m_red)
    _add_box(bm, 0.0, -1.96, 1.44, 2.51, 4.94, 0.18, m_white)                 # continuous side stripe
    _add_box(bm, 0.0, -1.96, 1.54, 2.52, 4.94, 0.04, m_gold)
    _add_box(bm, 0.0, -1.96, 1.34, 2.52, 4.94, 0.04, m_gold)
    for ry in (-0.38, -2.06, -3.65):
        _add_box(bm, 0.0, ry, 1.56, 2.52, 1.28, 1.26, m_chrome)               # roll-up aluminum doors
        for rz in (1.10, 1.35, 1.60, 1.85, 2.05):
            _add_box(bm, 0.0, ry, rz, 2.54, 1.26, 0.03, m_dark)
    _add_box(bm, 0.0, -2.02, 2.92, 1.75, 4.65, 0.24, m_dark)                  # hose bed tarp
    _add_cyl(bm, -0.95, -2.02, 2.98, 0.12, 0.12, 4.75, segs=10, mat_idx=m_dark, axis="Y")  # suction hose
    _add_box(bm, +0.96, -2.02, 2.96, 0.24, 4.85, 0.30, m_chrome)              # extension ladder rack
    # Rear safety chevrons & rear warning lights
    _add_box(bm, 0.0, -4.43, 1.68, 2.24, 0.06, 1.56, m_strobe)
    for cx_ch in (-0.85, -0.35, 0.15, 0.65):
        _add_box(bm, cx_ch, -4.46, 1.68, 0.22, 0.04, 1.52, m_gold)
    for rx_l in (-1.06, +1.06):
        _add_box(bm, rx_l, -4.43, 2.75, 0.22, 0.18, 0.22, m_strobe)           # rear amber/red beacons

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    m_e9 = bpy.data.meshes.new("Engine9_Body_Mesh")
    bm.to_mesh(m_e9); bm.free()
    for m in mats: m_e9.materials.append(m)
    o_e9 = bpy.data.objects.new("Engine9_Body", m_e9)
    col.objects.link(o_e9)
    _export_objs([o_e9], ASSETS_DIR / "engine9_body.glb")

    # --- SEPARATE ROTATABLE SMOOTH LEATHER STEERING WHEEL (true 28x12 smooth torus in XZ plane!) ---
    _clear_scene()
    col = bpy.context.scene.collection
    m_sw_grip = make_material(bpy, "E9_Steering_Grip", (0.055, 0.058, 0.064), roughness=0.46)
    m_sw_chr = make_material(bpy, "E9_Steering_Chrome", (0.78, 0.80, 0.84), roughness=0.18, metallic=0.92)
    m_sw_red = make_material(bpy, "E9_Steering_Badge", (0.68, 0.04, 0.03), roughness=0.25)
    bm_sw = bmesh.new()
    # True smooth-shaded torus ring in XZ plane (axis = Y in Blender -> Z shaft in Godot!)
    n_maj, n_min = 32, 12
    R, r = 0.23, 0.022
    ring_verts = []
    for i in range(n_maj):
        u = 2.0 * math.pi * i / n_maj
        cu, su = math.cos(u), math.sin(u)
        col_v = []
        for j in range(n_min):
            v = 2.0 * math.pi * j / n_min
            rr = R + r * math.cos(v)
            col_v.append(bm_sw.verts.new((rr * cu, r * math.sin(v), rr * su)))
        ring_verts.append(col_v)
    for i in range(n_maj):
        ni = (i + 1) % n_maj
        for j in range(n_min):
            nj = (j + 1) % n_min
            f = bm_sw.faces.new((ring_verts[i][j], ring_verts[ni][j], ring_verts[ni][nj], ring_verts[i][nj]))
            f.material_index = 0
            f.smooth = True
    # 3 crisp spokes + center horn hub + PF&R red center emblem
    for ang_sp in (math.radians(210), math.radians(330), math.radians(90)):
        _add_box(bm_sw, 0.11 * math.cos(ang_sp), 0.0, 0.11 * math.sin(ang_sp), 0.20, 0.022, 0.032, 1, rot_y=-ang_sp)
    _add_cyl(bm_sw, 0.0, -0.01, 0.0, 0.068, 0.062, 0.055, segs=18, mat_idx=0, axis="Y", smooth=True)
    _add_cyl(bm_sw, 0.0, -0.04, 0.0, 0.038, 0.038, 0.012, segs=16, mat_idx=2, axis="Y", smooth=True)
    bmesh.ops.recalc_face_normals(bm_sw, faces=bm_sw.faces)
    msw = bpy.data.meshes.new("Engine9_SteeringWheel_Mesh")
    bm_sw.to_mesh(msw); bm_sw.free()
    for m in (m_sw_grip, m_sw_chr, m_sw_red): msw.materials.append(m)
    osw = bpy.data.objects.new("Engine9_SteeringWheel", msw)
    col.objects.link(osw)
    _export_objs([osw], ASSETS_DIR / "engine9_steering_wheel.glb")

    # --- SEPARATE HEAVY APPARATUS WHEEL (axle along X, centered at origin, radius = 0.52m!) ---
    _clear_scene()
    col = bpy.context.scene.collection
    m_rub = make_material(bpy, "E9_Wheel_Rubber", (0.055, 0.058, 0.062), roughness=0.90)
    m_rim = make_material(bpy, "E9_Wheel_AlcoaChrome", (0.82, 0.84, 0.88), roughness=0.14, metallic=0.96)
    bm_w = bmesh.new()
    _add_cyl(bm_w, 0.0, 0.0, 0.0, 0.52, 0.52, 0.36, segs=20, mat_idx=0, axis="X", smooth=True)
    _add_cyl(bm_w, 0.0, 0.0, 0.0, 0.29, 0.29, 0.38, segs=16, mat_idx=1, axis="X", smooth=True)
    _add_cyl(bm_w, 0.0, 0.0, 0.0, 0.12, 0.11, 0.42, segs=12, mat_idx=1, axis="X", smooth=True)
    bmesh.ops.recalc_face_normals(bm_w, faces=bm_w.faces)
    mw = bpy.data.meshes.new("Engine9_Wheel_Mesh")
    bm_w.to_mesh(mw); bm_w.free()
    for m in (m_rub, m_rim): mw.materials.append(m)
    ow = bpy.data.objects.new("Engine9_Wheel", mw)
    col.objects.link(ow)
    _export_objs([ow], ASSETS_DIR / "engine9_wheel.glb")

    # --- SEPARATE INTERACTIVE BAY 1 GLASS OVERHEAD DOOR (centered in X/Y, bottom at Z=0!) ---
    _clear_scene()
    col = bpy.context.scene.collection
    m_frame = make_material(bpy, "BayDoor_Aluminum", (0.50, 0.53, 0.56), roughness=0.28, metallic=0.84)
    m_bglass = make_material(bpy, "BayDoor_Glass", (0.14, 0.22, 0.28), roughness=0.06, metallic=0.18, alpha=0.38)
    bm_d = bmesh.new()
    bay_h = 4.42
    _add_box(bm_d, 0.0, 0.0, bay_h * 0.5, 0.05, 4.30, bay_h - 0.06, 1)
    _add_box(bm_d, 0.0, 0.0, 0.42, 0.10, 4.32, 0.80, 0)
    for rz in (0.84, 1.55, 2.26, 2.97, 3.68, 4.38):
        _add_box(bm_d, 0.0, 0.0, rz, 0.11, 4.34, 0.09, 0)
    for sy_off in (-2.12, -1.06, 0.0, 1.06, 2.12):
        _add_box(bm_d, 0.0, sy_off, bay_h * 0.5, 0.11, 0.09, bay_h - 0.04, 0)
    bmesh.ops.recalc_face_normals(bm_d, faces=bm_d.faces)
    md = bpy.data.meshes.new("Bay1_Door_Mesh")
    bm_d.to_mesh(md); bm_d.free()
    for m in (m_frame, m_bglass): md.materials.append(m)
    od = bpy.data.objects.new("Station9_Bay1_Door", md)
    col.objects.link(od)
    _export_objs([od], ASSETS_DIR / "station9_bay1_door.glb")


# =============================================================================
# 2. PLAYER FIREFIGHTER + REUSABLE TRAFFIC VEHICLE GLBs (front = +Y -> Godot -Z!)
# =============================================================================

def build_player_and_traffic_templates():
    print("\n=== Building Player Firefighter & Reusable AI Traffic Vehicle GLBs ===", flush=True)
    # 1. Articulated Firefighter Player (feet at Z=0, facing +Y -> Godot -Z!)
    _clear_scene()
    col = bpy.context.scene.collection
    npc_mats = [
        make_material(bpy, "FF_Skin", (0.76, 0.56, 0.44), roughness=0.58),          # 0
        make_material(bpy, "FF_Hair", (0.10, 0.08, 0.06), roughness=0.80),          # 1
        make_material(bpy, "FF_TurnoutTan", (0.68, 0.52, 0.24), roughness=0.80),    # 2
        make_material(bpy, "FF_Boots", (0.06, 0.06, 0.07), roughness=0.68),         # 3
        make_material(bpy, "FF_HelmetYel", (0.95, 0.74, 0.04), roughness=0.22),     # 4
        make_material(bpy, "FF_StripeLime", (0.85, 0.98, 0.14), roughness=0.22, emission=(0.85, 0.98, 0.14), emission_strength=0.8),  # 5
        make_material(bpy, "FF_SCBA_Silver", (0.70, 0.72, 0.76), roughness=0.26, metallic=0.80),  # 6
    ]
    bm_ff = bmesh.new()
    # yaw = pi/2 makes +X local face +Y Blender -> -Z Godot!
    _add_articulated_person(bm_ff, 0.0, 0.0, 0.0, math.pi * 0.5, "stand", "turnout", 0, 1, 2, 2, 3, 4, 5, 6)
    bmesh.ops.recalc_face_normals(bm_ff, faces=bm_ff.faces)
    mff = bpy.data.meshes.new("Player_Firefighter_Mesh")
    bm_ff.to_mesh(mff); bm_ff.free()
    for m in npc_mats: mff.materials.append(m)
    off = bpy.data.objects.new("Player_Firefighter", mff)
    col.objects.link(off)
    _export_objs([off], ASSETS_DIR / "firefighter_player.glb")

    # 2. Reusable AI Traffic Vehicles (TriMet Bus, Sedan, SUV/Subaru — centered at origin, front = +Y -> Godot -Z!)
    from build_traffic_and_npcs import _build_trimet_bus, _build_hero_car
    from geo_utils import make_car_paint_material
    _clear_scene()
    col = bpy.context.scene.collection
    vmats = {
        "white": make_car_paint_material(bpy, "AI_White", (0.84, 0.85, 0.86), 0.25, 0.18),
        "subaru_green": make_car_paint_material(bpy, "AI_SubieGreen", (0.09, 0.24, 0.15), 0.48, 0.22),
        "slate_blue": make_car_paint_material(bpy, "AI_SlateBlue", (0.16, 0.28, 0.44), 0.50, 0.20),
        "trimet_blue": make_car_paint_material(bpy, "AI_TriMetBlue", (0.04, 0.24, 0.54), 0.22, 0.24),
        "trimet_orange": make_material(bpy, "AI_TriMetOrange", (0.94, 0.36, 0.04), roughness=0.26),
        "rubber": make_material(bpy, "AI_TireRubber", (0.06, 0.065, 0.07), roughness=0.88),
        "chrome": make_material(bpy, "AI_AlloyChrome", (0.78, 0.80, 0.83), roughness=0.16, metallic=0.94),
        "glass_car": make_material(bpy, "AI_GlassCar", (0.06, 0.11, 0.15), roughness=0.05, metallic=0.18),
        "glass_bus": make_material(bpy, "AI_GlassBus", (0.08, 0.15, 0.20), roughness=0.05, alpha=0.45),
        "headlight": make_material(bpy, "AI_Headlight", (0.98, 0.98, 0.92), roughness=0.12, emission=(0.98, 0.96, 0.88), emission_strength=3.0),
        "brake_red": make_material(bpy, "AI_BrakeRed", (0.98, 0.04, 0.02), roughness=0.15, emission=(1.0, 0.05, 0.02), emission_strength=3.5),
        "tail_dim": make_material(bpy, "AI_TailDim", (0.65, 0.04, 0.03), roughness=0.20, emission=(0.85, 0.04, 0.02), emission_strength=1.4),
        "amber_led": make_material(bpy, "AI_TriMetLED", (1.0, 0.62, 0.05), roughness=0.20, emission=(1.0, 0.62, 0.05), emission_strength=3.0),
        "beacon_red": make_material(bpy, "AI_Strobe", (1.0, 0.05, 0.03), roughness=0.15, emission=(1.0, 0.06, 0.03), emission_strength=4.0),
    }
    # yaw = pi/2 aligns +X forward of _build_trimet_bus / _build_hero_car to +Y Blender (= -Z Godot!)
    o_bus = _build_trimet_bus(col, "AI_TriMet_Bus", 0.0, 0.0, 0.0, math.pi * 0.5, vmats)
    _export_objs([o_bus], ASSETS_DIR / "vehicle_trimet_bus.glb")

    o_sed = _build_hero_car(col, "AI_Car_Sedan", 0.0, 0.0, 0.0, math.pi * 0.5, vmats["slate_blue"], vmats, style="sedan", braking=False)
    _export_objs([o_sed], ASSETS_DIR / "vehicle_car_sedan.glb")

    o_suv = _build_hero_car(col, "AI_Car_Wagon", 0.0, 0.0, 0.0, math.pi * 0.5, vmats["subaru_green"], vmats, style="wagon", braking=False)
    _export_objs([o_suv], ASSETS_DIR / "vehicle_car_wagon.glb")


# =============================================================================
# 3. REBUILD INNER-600M HOLLOW BUILDINGS WITH REAL WALK-IN FRONT DOORWAYS!
# =============================================================================

def rebuild_inner_buildings_with_doorways(dem: DEMSampler, proj: LocalProjection, fma9_poly: list, study_xy_bounds: tuple):
    """
    Re-generate the 2,217 Inner-600m Hollow Buildings with REAL OPEN WALK-IN FRONT DOORWAYS
    (1.3m wide x 2.35m tall ground-floor openings) so the player can walk straight off the
    sidewalk inside neighborhood homes, apartments & businesses!
    """
    t0 = time.time()
    xmin, ymin, xmax, ymax = study_xy_bounds
    feats = json.loads((DATA_DIR / "buildings.geojson").read_text())["features"]
    rng = random.Random(1706)
    excluded = {208340, 631, 146915, 207769}

    bm_wall, bm_glass, bm_roof = bmesh.new(), bmesh.new(), bmesh.new()
    furniture_list = []

    def add_roof(bm_r, ring_xy, z_eave, z_peak, is_pitched, mat_r):
        n = len(ring_xy)
        cx = sum(x for x, y in ring_xy) / n
        cy = sum(y for x, y in ring_xy) / n
        top_v = [bm_r.verts.new((x, y, z_eave)) for x, y in ring_xy]
        if is_pitched and n <= 8:
            apex = bm_r.verts.new((cx, cy, z_peak))
            for i in range(n):
                ni = (i + 1) % n
                try: bm_r.faces.new((top_v[i], top_v[ni], apex)).material_index = mat_r
                except ValueError: pass
        else:
            for i0, i1, i2 in ear_clip_triangulate(ring_xy):
                try: bm_r.faces.new((top_v[i0], top_v[i1], top_v[i2])).material_index = mat_r
                except ValueError: pass

    count = 0
    for feat in feats:
        if feat.get("id") in excluded: continue
        g = feat.get("geometry")
        if not g or g.get("type") != "Polygon": continue
        ring_xy = clean_ring_xy([proj.ll_to_xy(c[0], c[1]) for c in g["coordinates"][0]], min_edge=0.22)
        if len(ring_xy) < 3: continue
        cx = sum(x for x, y in ring_xy) / len(ring_xy)
        cy = sum(y for x, y in ring_xy) / len(ring_xy)
        if -26.5 <= cx <= 4.5 and -9.5 <= cy <= 15.0: continue
        if math.hypot(cx, cy) > 600.0: continue
        if not point_in_poly_xy(cx, cy, fma9_poly): continue
        if any(not (xmin + 8 <= vx <= xmax - 8 and ymin + 8 <= vy <= ymax - 8) for vx, vy in ring_xy): continue

        p = feat.get("properties", {})
        avg_h_ft, max_h_ft, stories = p.get("AVG_HEIGHT"), p.get("MAX_HEIGHT"), p.get("NUM_STORY")
        avg_h = float(avg_h_ft) * FT_TO_M if (avg_h_ft and avg_h_ft > 3.0) else (float(stories) * 3.2 if (stories and stories > 0) else 5.0)
        max_h = min(float(max_h_ft) * FT_TO_M if (max_h_ft and max_h_ft > 3.0) else avg_h, avg_h + 6.5)
        roof_type = (p.get("ROOF_TYPE") or "").lower()
        is_pitched = ("pitch" in roof_type or "shingle" in roof_type) and max_h > avg_h + 0.4
        z_eave_h = max(2.6, avg_h * 0.88) if is_pitched else max(2.8, avg_h)
        z_peak_h = max(z_eave_h + 0.9, min(max_h, z_eave_h + 3.4)) if is_pitched else z_eave_h
        corner_zs = [dem.sample(x, y) for x, y in ring_xy]
        z_ground = sum(corner_zs) / len(corner_zs)
        z_base = min(corner_zs) - 2.2
        z_eave, z_peak = z_ground + z_eave_h, z_ground + z_peak_h
        use = (p.get("BLDG_USE") or "").lower()
        ext_mi = 0 if "single family" in use else (1 if "multi family" in use else 2)
        roof_mi = 0 if "single family" in use else 1

        n = len(ring_xy)
        stories = max(1, min(6, int(stories) if (stories and stories > 0) else int(round((z_eave - z_ground) / 3.1))))
        story_h = max(2.5, (z_eave - z_ground) / stories)
        # Foundation skirt
        for i in range(n):
            ni = (i + 1) % n
            x0, y0 = ring_xy[i]; x1, y1 = ring_xy[ni]
            try:
                bm_wall.faces.new((
                    bm_wall.verts.new((x0, y0, z_base)), bm_wall.verts.new((x1, y1, z_base)),
                    bm_wall.verts.new((x1, y1, z_ground)), bm_wall.verts.new((x0, y0, z_ground))
                )).material_index = ext_mi
            except ValueError: pass

        # Floor slabs + room dividers + 3D furniture
        inset_ring = [(cx + (x - cx) * 0.90, cy + (y - cy) * 0.90) for x, y in ring_xy]
        tris = ear_clip_triangulate(inset_ring)
        xs = [x for x, y in inset_ring]; ys = [y for x, y in inset_ring]
        span_x, span_y = max(xs) - min(xs), max(ys) - min(ys)
        best_len, best_edge, yaw_b = 0.0, 0, 0.0
        for i in range(n):
            dx = ring_xy[(i+1)%n][0] - ring_xy[i][0]
            dy = ring_xy[(i+1)%n][1] - ring_xy[i][1]
            ll = math.hypot(dx, dy)
            if ll > best_len:
                best_len, best_edge, yaw_b = ll, i, math.atan2(dy, dx)

        for fl in range(stories):
            zf = z_ground + fl * story_h + 0.06
            fvs = [bm_wall.verts.new((x, y, zf)) for x, y in inset_ring]
            for i0, i1, i2 in tris:
                try: bm_wall.faces.new((fvs[i0], fvs[i1], fvs[i2])).material_index = 4
                except ValueError: pass
            if span_x > 5.8 and span_y > 5.8:
                zp_top = zf + story_h - 0.16
                px0, px1 = cx - span_x * 0.34, cx + span_x * 0.34
                py0, py1 = cy - span_y * 0.34, cy + span_y * 0.34
                if point_in_poly_xy(px0, cy, inset_ring) and point_in_poly_xy(px1, cy, inset_ring):
                    for sx0, sx1 in ((px0, cx - 0.65), (cx + 0.65, px1)):
                        try:
                            bm_wall.faces.new((
                                bm_wall.verts.new((sx0, cy, zf)), bm_wall.verts.new((sx1, cy, zf)),
                                bm_wall.verts.new((sx1, cy, zp_top)), bm_wall.verts.new((sx0, cy, zp_top))
                            )).material_index = 3
                        except ValueError: pass
                if point_in_poly_xy(cx, py0, inset_ring) and point_in_poly_xy(cx, py1, inset_ring):
                    for sy0, sy1 in ((py0, cy - 0.65), (cy + 0.65, py1)):
                        try:
                            bm_wall.faces.new((
                                bm_wall.verts.new((cx, sy0, zf)), bm_wall.verts.new((cx, sy1, zf)),
                                bm_wall.verts.new((cx, sy1, zp_top)), bm_wall.verts.new((cx, sy0, zp_top))
                            )).material_index = 3
                        except ValueError: pass
            if span_x > 5.0 and span_y > 5.0:
                for qx, qy in ((cx-span_x*0.18, cy-span_y*0.18), (cx+span_x*0.18, cy-span_y*0.18),
                               (cx-span_x*0.18, cy+span_y*0.18), (cx+span_x*0.18, cy+span_y*0.18)):
                    if not point_in_poly_xy(qx, qy, inset_ring): continue
                    ft = rng.randrange(4)
                    if ft == 0: furniture_list.append((qx, qy, zf, yaw_b, 0.0, 1.95, 1.35, 0.56, rng.choice([0, 1])))
                    elif ft == 1: furniture_list.append((qx, qy, zf, yaw_b + math.pi*0.5, 0.0, 2.1, 0.90, 0.72, rng.choice([2, 3])))
                    elif ft == 2: furniture_list.append((qx, qy, zf, yaw_b, 0.0, 1.75, 1.05, 0.78, 4))
                    else: furniture_list.append((qx, qy, zf, yaw_b, 0.0, 1.65, 0.75, 0.85, 5))

        # Exterior walls WITH REAL WALK-IN FRONT DOORWAY ON LONGEST EDGE (fl == 0, wi == 0)!
        for i in range(n):
            ni = (i + 1) % n
            x0, y0 = ring_xy[i]; x1, y1 = ring_xy[ni]
            elen = math.hypot(x1 - x0, y1 - y0)
            if elen >= 3.2:
                n_wins = max(1, min(6, int(elen / 3.6)))
                for fl in range(stories):
                    zb = z_ground + fl * story_h
                    zt = z_ground + (fl + 1) * story_h
                    ws0 = zb + story_h * 0.30
                    ws1 = zb + story_h * 0.78
                    is_door_wall = (fl == 0 and i == best_edge)
                    door_z1 = min(zt - 0.25, zb + 2.35)
                    # Header band across entire edge
                    bm_wall.faces.new((bm_wall.verts.new((x0, y0, ws1)), bm_wall.verts.new((x1, y1, ws1)),
                                       bm_wall.verts.new((x1, y1, zt)), bm_wall.verts.new((x0, y0, zt)))).material_index = ext_mi
                    cur_t = 0.0
                    for wi in range(n_wins):
                        t_c = (wi + 0.5) / n_wins
                        hw = min(0.24 / n_wins * 1.45, 0.72 / max(elen, 0.1))
                        ta = max(cur_t + 0.04, t_c - hw)
                        tb = min(0.96, t_c + hw)
                        is_door = (is_door_wall and wi == 0)
                        if ta > cur_t + 0.005:
                            pa = (x0 + (x1-x0)*cur_t, y0 + (y1-y0)*cur_t)
                            pb = (x0 + (x1-x0)*ta,    y0 + (y1-y0)*ta)
                            bm_wall.faces.new((bm_wall.verts.new((pa[0], pa[1], zb)), bm_wall.verts.new((pb[0], pb[1], zb)),
                                               bm_wall.verts.new((pb[0], pb[1], ws1)), bm_wall.verts.new((pa[0], pa[1], ws1)))).material_index = ext_mi
                        ga = (x0 + (x1-x0)*ta, y0 + (y1-y0)*ta)
                        gb = (x0 + (x1-x0)*tb, y0 + (y1-y0)*tb)
                        if not is_door:
                            # Sill below window + clear glass pane
                            bm_wall.faces.new((bm_wall.verts.new((ga[0], ga[1], zb)), bm_wall.verts.new((gb[0], gb[1], zb)),
                                               bm_wall.verts.new((gb[0], gb[1], ws0)), bm_wall.verts.new((ga[0], ga[1], ws0)))).material_index = ext_mi
                            bm_glass.faces.new((bm_glass.verts.new((ga[0], ga[1], ws0)), bm_glass.verts.new((gb[0], gb[1], ws0)),
                                                bm_glass.verts.new((gb[0], gb[1], ws1)), bm_glass.verts.new((ga[0], ga[1], ws1)))).material_index = 0
                        else:
                            # OPEN WALK-IN FRONT DOORWAY from zb to door_z1!
                            if ws1 > door_z1 + 0.05:
                                bm_wall.faces.new((bm_wall.verts.new((ga[0], ga[1], door_z1)), bm_wall.verts.new((gb[0], gb[1], door_z1)),
                                                   bm_wall.verts.new((gb[0], gb[1], ws1)), bm_wall.verts.new((ga[0], ga[1], ws1)))).material_index = ext_mi
                        cur_t = tb
                    if cur_t < 0.995:
                        pa = (x0 + (x1-x0)*cur_t, y0 + (y1-y0)*cur_t)
                        bm_wall.faces.new((bm_wall.verts.new((pa[0], pa[1], zb)), bm_wall.verts.new((x1, y1, zb)),
                                           bm_wall.verts.new((x1, y1, ws1)), bm_wall.verts.new((pa[0], pa[1], ws1)))).material_index = ext_mi
            else:
                bm_wall.faces.new((bm_wall.verts.new((x0, y0, z_ground)), bm_wall.verts.new((x1, y1, z_ground)),
                                   bm_wall.verts.new((x1, y1, z_eave)), bm_wall.verts.new((x0, y0, z_eave)))).material_index = ext_mi
        add_roof(bm_roof, ring_xy, z_eave, z_peak, is_pitched, roof_mi)
        count += 1

    col = bpy.context.scene.collection
    m_sf = make_material(bpy, "Bldg_SF_Wall", (0.60, 0.56, 0.49), roughness=0.84)
    m_mf = make_material(bpy, "Bldg_MF_Wall", (0.54, 0.46, 0.39), roughness=0.78)
    m_cm = make_material(bpy, "Bldg_Comm_Wall", (0.49, 0.36, 0.28), roughness=0.74)
    m_dw = make_material(bpy, "Bldg_Int_Drywall", (0.82, 0.79, 0.72), roughness=0.86)
    m_fl = make_material(bpy, "Bldg_Int_Hardwood", (0.42, 0.28, 0.16), roughness=0.62)
    m_gl = make_material(bpy, "Bldg_Inner_Glass", (0.14, 0.22, 0.28), roughness=0.05, metallic=0.14, alpha=0.25)
    m_rsf = make_material(bpy, "Bldg_Roof_Pitch", (0.22, 0.20, 0.20), roughness=0.84)
    m_rfl = make_material(bpy, "Bldg_Roof_Flat", (0.20, 0.21, 0.23), roughness=0.80)

    def mk_o(bm, nm, mats):
        me = bpy.data.meshes.new(nm + "_Mesh"); bm.to_mesh(me); bm.free()
        for m in mats: me.materials.append(m)
        o = bpy.data.objects.new(nm, me); col.objects.link(o); return o

    ow = mk_o(bm_wall, "Inner600m_WalkIn_Walls_and_Rooms", [m_sf, m_mf, m_cm, m_dw, m_fl])
    og = mk_o(bm_glass, "Inner600m_ClearGlass", [m_gl])
    or_ = mk_o(bm_roof, "Inner600m_Roofs_Removable", [m_rsf, m_rfl])

    bm_ft = bmesh.new()
    bmesh.ops.create_cube(bm_ft, size=1.0, matrix=Matrix.Translation((0.0, 0.0, 0.5)))
    bmesh.ops.triangulate(bm_ft, faces=bm_ft.faces)
    fv = [(v.co.x, v.co.y, v.co.z) for v in bm_ft.verts]
    ff = [tuple(v.index for v in f.verts) for f in bm_ft.faces]
    fmi, fsm = [0]*len(ff), [False]*len(ff)
    bm_ft.free()
    furn_mats = [
        make_material(bpy, "Furn_Bed_Navy", (0.14, 0.22, 0.38), roughness=0.82),
        make_material(bpy, "Furn_Bed_Burgundy", (0.44, 0.14, 0.16), roughness=0.82),
        make_material(bpy, "Furn_Sofa_Leather", (0.28, 0.16, 0.10), roughness=0.58),
        make_material(bpy, "Furn_Sofa_Slate", (0.24, 0.28, 0.32), roughness=0.82),
        make_material(bpy, "Furn_Table_Oak", (0.48, 0.32, 0.18), roughness=0.62),
        make_material(bpy, "Furn_Counter_Cream", (0.76, 0.74, 0.70), roughness=0.55),
    ]
    of = build_vectorized_mesh_rot(bpy, "Inner600m_Furniture_3D", fv, ff, fmi, fsm, furniture_list, furn_mats, replace_mat_src=0)
    col.objects.link(of)

    print(f"  Built {count} Inner-600m WALK-IN buildings with front doorways & {len(furniture_list)} furniture in {time.time()-t0:.2f}s", flush=True)
    _export_objs([ow, og, of], ASSETS_DIR / "buildings_inner_600m.glb")
    _export_objs([or_], ASSETS_DIR / "buildings_inner_roofs.glb")


# =============================================================================
# 4. EXPORT MODULAR GLB PACKS FROM EXISTING VERIFIED station9_fma.blend!
# =============================================================================

def export_modular_packs_from_blend():
    print("\n=== Exporting Modular PBR GLB Packs from station9_fma.blend ===", flush=True)
    bpy.ops.wm.open_mainfile(filepath=str(ROOT / "station9_fma.blend"))
    _flatten_procedural_materials_for_gltf()

    # Switch Terrain_FMA9 to ESRI Satellite Ortho (slot 3) so the entire 4km x 4km ground looks REAL in Godot!
    terr = bpy.data.objects.get("Terrain_FMA9")
    if terr and len(terr.data.materials) >= 4:
        for poly in terr.data.polygons:
            if poly.material_index in (0, 1):
                poly.material_index = 3

    def col_objs(cname):
        c = bpy.data.collections.get(cname)
        return list(c.objects) if c else []

    # 1. Station 9 Walkable Hero Environment (WITHOUT static Apparatus_Engine_9 since Engine 9 is LIVE DRIVABLE!)
    st9_objs = [o for o in col_objs("01_Station_9_Hero_Walkable") if o.name != "Apparatus_Engine_9"]
    # Also include stationary crew cars & firefighters inside Station 9 + hero pedestrians/cyclists!
    st9_extras = [o for o in col_objs("11_Vehicles_and_TriMet_Traffic") if o.name.startswith("Vehicle_")]
    st9_npcs = [o for o in col_objs("12_NPCs_Firefighters_and_Citizens") if o.name.startswith(("NPC_Station9", "NPC_Hero_"))]
    _export_objs(st9_objs + st9_extras + st9_npcs, ASSETS_DIR / "station9_hero.glb")

    # 2. Terrain + HD 20cm/px Summer 2024 Ortho + Roads + Parks + Water Reservoirs
    terr_objs = col_objs("03_Terrain_and_HD_Ortho") + col_objs("06_Roads_WetAsphalt") + [
        o for o in col_objs("07_Parks_Water_UrbanForest") if o.name.startswith(("Parks_", "Water_"))
    ]
    _export_objs(terr_objs, ASSETS_DIR / "terrain_and_roads.glb")

    # 3. Outer FMA 09 Buildings (walls + separate roofs + context skyline!)
    outer_walls = [o for o in col_objs("04b_Buildings_OuterFMA9_HollowInteriors") if "Roofs" not in o.name] + col_objs("05_Buildings_Context")
    outer_roofs = [o for o in col_objs("04b_Buildings_OuterFMA9_HollowInteriors") if "Roofs" in o.name]
    _export_objs(outer_walls, ASSETS_DIR / "buildings_outer_fma9.glb")
    _export_objs(outer_roofs, ASSETS_DIR / "buildings_outer_roofs.glb")

    # 4. Walkable Landmarks (1912 Belmont Firehouse, Mt. Tabor Gatehouses, Coe Circle)
    _export_objs(col_objs("10_FMA9_Landmarks"), ASSETS_DIR / "fma9_landmarks.glb")

    # 5. 21,394 Real Urban Forestry GPS Trees
    tree_objs = [o for o in col_objs("07_Parks_Water_UrbanForest") if o.name.startswith("UrbanForest_")]
    _export_objs(tree_objs, ASSETS_DIR / "fma9_trees.glb")

    # 6. Tactical Firefighter Overlays (FMA boundary, Fire Blocks, 641 Hydrants, 10,290 Water Mains, Hazards, Isochrones!)
    tact_objs = (
        col_objs("02_FMA_9_Boundary_and_FireBlocks")
        + col_objs("08_Fire_Ops_WaterMains_Hazards")
        + col_objs("13_Fire_Response_Analytics")
    )
    _export_objs(tact_objs, ASSETS_DIR / "fma9_tactical.glb")


# =============================================================================
# 5. EXPORT COMPACT RUNTIME GIS / DEM / OSM DRIVING & DISPATCH JSON FOR GODOT!
# =============================================================================

def export_sim_runtime_json(dem: DEMSampler, proj: LocalProjection, fma9_poly: list, study_xy_bounds: tuple):
    print("\n=== Exporting Godot 4 Runtime DEM, OSM Traffic Lanes, Hydrants, Fire Blocks & Dispatch Targets ===", flush=True)
    t0 = time.time()
    xmin, ymin, xmax, ymax = study_xy_bounds

    # 1. 256x256 USGS 3DEP DEM grid (rounded to 0.01m -> tiny ~400 KB JSON!)
    nx, ny = 200, 200
    xs = np.linspace(xmin, xmax, nx)
    ys = np.linspace(ymin, ymax, ny)
    gx, gy = np.meshgrid(xs, ys)  # shape (ny, nx)
    gz = dem.sample_array(gx.ravel(), gy.ravel()).reshape(ny, nx)
    dem_heights = [round(float(v), 2) for v in gz.ravel()]

    # 2. OSM Drivable Road Paths for LIVE AI Traffic (major + collector roads inside study area!)
    osm = json.loads((DATA_DIR / "osm_fma9.json").read_text())
    nodes = {el["id"]: proj.ll_to_xy(el["lon"], el["lat"]) for el in osm["elements"] if el["type"] == "node"}
    traffic_lanes = []
    street_names = []
    for el in osm["elements"]:
        if el["type"] != "way": continue
        tags = el.get("tags", {})
        hw = tags.get("highway")
        if hw not in ("primary", "secondary", "tertiary"): continue
        pts = [nodes[nid] for nid in el.get("nodes", []) if nid in nodes]
        if len(pts) < 2: continue
        # Clip to inside bounds & keep meaningful segments
        clean_pts = [[round(x, 1), round(-y, 1)] for x, y in pts if xmin+30 <= x <= xmax-30 and ymin+30 <= y <= ymax-30]
        if len(clean_pts) < 2: continue
        total_len = sum(math.hypot(clean_pts[i+1][0]-clean_pts[i][0], clean_pts[i+1][1]-clean_pts[i][1]) for i in range(len(clean_pts)-1))
        if total_len < 35.0: continue
        name = tags.get("name") or hw.title()
        traffic_lanes.append({"name": name, "hw": hw, "pts": clean_pts})
        mid = clean_pts[len(clean_pts)//2]
        street_names.append([mid[0], mid[1], name])

    # 3. 641 Real Fire Hydrants inside FMA 09 (Godot X, Z, Y_ground!)
    hydrants = []
    for h in json.loads((DATA_DIR / "hydrants.geojson").read_text())["features"]:
        g = h.get("geometry")
        if not g or g.get("type") != "Point": continue
        x, y = proj.ll_to_xy(*g["coordinates"])
        if point_in_poly_xy(x, y, fma9_poly):
            hydrants.append([round(x, 1), round(-y, 1), round(dem.sample(x, y), 2)])

    # 4. 30 Official BOEC Fire Blocks (for live HUD Fire Block lookup!)
    fire_blocks = []
    fb_p = DATA_DIR / "fire_blocks.geojson"
    if fb_p.exists():
        for f in json.loads(fb_p.read_text())["features"]:
            g = f.get("geometry")
            if not g: continue
            ring = g["coordinates"][0] if g["type"] == "Polygon" else g["coordinates"][0][0]
            xy = [[round(x, 1), round(-y, 1)] for x, y in [proj.ll_to_xy(c[0], c[1]) for c in ring]]
            code = str(f.get("properties", {}).get("RESP_ZONE") or f.get("properties", {}).get("FIREBLOCK") or "0909")
            fire_blocks.append({"code": code, "poly": xy})

    # 5. Real FMA 09 Dispatch Callout Targets + Precomputed Analytics Routes!
    an = json.loads((DATA_DIR / "fma9_analytics.json").read_text())
    dispatch_targets = []
    for rt in an.get("routes", []):
        # Convert Blender (x, y) -> Godot (x, -y)
        path_g = [[round(p[0], 1), round(-p[1], 1)] for p in rt["path_xy"]]
        end_g = path_g[-1]
        dispatch_targets.append({
            "name": rt["label"],
            "category": "Priority FMA 09 Landmark",
            "x": end_g[0],
            "z": end_g[1],
            "y": round(dem.sample(end_g[0], -end_g[1]), 2),
            "eta_min": rt["travel_min"],
            "dist_km": round(rt["distance_m"] / 1000.0, 2),
            "path": path_g,
        })

    # Add real schools, care facilities & gas stations inside FMA 09 as live training callouts!
    for fn, cat in (("schools.geojson", "School Alarm"), ("gas_stations.geojson", "Fuel / HazMat"), ("long_term_care.geojson", "Life Safety Care Facility")):
        fp = DATA_DIR / fn
        if not fp.exists(): continue
        added = 0
        for f in json.loads(fp.read_text())["features"]:
            if added >= 8: break
            g = f.get("geometry")
            if not g or g.get("type") != "Point": continue
            x, y = proj.ll_to_xy(*g["coordinates"])
            if not point_in_poly_xy(x, y, fma9_poly): continue
            props = f.get("properties", {})
            nm = props.get("NAME") or props.get("FACILITY") or props.get("SITE_NAME") or props.get("ADDRESS") or f"{cat} #{added+1}"
            dispatch_targets.append({
                "name": str(nm),
                "category": cat,
                "x": round(x, 1),
                "z": round(-y, 1),
                "y": round(dem.sample(x, y), 2),
                "eta_min": round(max(0.8, math.hypot(x, y) / 520.0), 2),
                "dist_km": round(math.hypot(x, y) * 1.28 / 1000.0, 2),
                "path": [[round(-26.0, 1), round(-4.55, 1)], [round(-36.0, 1), round(-4.55, 1)], [round(-36.0, 1), round(-y, 1)], [round(x, 1), round(-y, 1)]],
            })
            added += 1

    runtime = {
        "st9_z0": round(dem.sample(-10.0, 2.0, use_local=True), 3),
        "chavez_x": -36.03,
        "dem": {
            "xmin": round(xmin, 2), "xmax": round(xmax, 2),
            "ymin": round(ymin, 2), "ymax": round(ymax, 2),
            "nx": nx, "ny": ny,
            "heights": dem_heights,
        },
        "hydrants": hydrants,
        "fire_blocks": fire_blocks,
        "traffic_lanes": traffic_lanes[:140],
        "street_names": street_names[:260],
        "dispatch_targets": dispatch_targets,
        "summary": an.get("summary", {}),
    }
    out_p = SIM_DATA_DIR / "sim_runtime.json"
    out_p.write_text(json.dumps(runtime))
    print(f"  Saved {out_p.name} ({out_p.stat().st_size / 1e6:.2f} MB) in {time.time()-t0:.2f}s "
          f"[{len(hydrants)} hydrants, {len(fire_blocks)} blocks, {len(traffic_lanes[:140])} AI road lanes, {len(dispatch_targets)} callouts]", flush=True)


def main():
    t_all = time.time()
    sa = json.loads((DATA_DIR / "study_area.json").read_text())
    st = sa["station"]
    proj = LocalProjection(st["lat"], st["lon"])
    pb = sa["padded_bbox"]
    xmin, ymin = proj.ll_to_xy(pb[0], pb[1])
    xmax, ymax = proj.ll_to_xy(pb[2], pb[3])
    study_xy_bounds = (xmin, ymin, xmax, ymax)
    fma9_raw = json.loads((DATA_DIR / "fma9.geojson").read_text())["features"][0]["geometry"]["coordinates"][0]
    fma9_poly = clean_ring_xy([proj.ll_to_xy(c[0], c[1]) for c in fma9_raw], min_edge=0.5)

    # 1. Build hollow drivable Engine 9 + steering wheel + wheel + Bay 1 door
    build_drivable_engine9_assets()
    # 2. Build player firefighter + reusable AI traffic vehicles
    build_player_and_traffic_templates()
    # 3. Rebuild inner-600m buildings with REAL WALK-IN FRONT DOORWAYS + export!
    _clear_scene()
    dem = DEMSampler(bpy, DATA_DIR / "dem_fma9.tif", proj, DATA_DIR / "dem_station9.tif")
    rebuild_inner_buildings_with_doorways(dem, proj, fma9_poly, study_xy_bounds)
    # 4. Export runtime JSON (DEM grid, OSM lanes, 641 hydrants, 30 Fire Blocks, Dispatch callouts!)
    export_sim_runtime_json(dem, proj, fma9_poly, study_xy_bounds)
    # 5. Export modular packs directly from verified station9_fma.blend
    export_modular_packs_from_blend()

    print(f"\n=== ALL GODOT 4 MODULAR ASSETS & RUNTIME GIS EXPORTED IN {time.time()-t_all:.1f}s ===", flush=True)


if __name__ == "__main__":
    main()
