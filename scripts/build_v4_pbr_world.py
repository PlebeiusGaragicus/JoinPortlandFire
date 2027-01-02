#!/usr/bin/env python3
"""
V4 AAA PBR-TEXTURED WORLD BUILDER & 60 FPS CHUNKED EXPORTER (Blender 5.3 — 100% offline!)

Rebuilds the entire world with REAL Poly Haven 4-Map PBR Textures (Albedo + Normal_GL + Roughness)
and crisp world-space box-projected meter UVs:
  1. station9_v4_pbr.glb          — Walkable 2-story Station 9 (NO blocky trees/NPCs/cars/coats!
                                    Replaced with real Poly Haven PBR brick/concrete/metal/oak/stucco
                                    + clean open-frame welded steel turnout locker racks ready for
                                    our 20K-tri hanging bunker gear & fire helmets!)
  2. pbot_sidewalks_v4.glb        — 1,655 OFFICIAL PortlandMaps PBOT Sidewalks + 1,463 ADA Curb Ramps
                                    textured with real brushed concrete PBR maps & raised curb edges!
  3. terrain_roads_v4.glb         — 4km x 4km USGS 3DEP DEM terrain + ESRI satellite + 20cm/px Summer 2024
                                    HD ortho + real Poly Haven cracked wet-asphalt PBR roads + parks/water!
  4. buildings_inner_v4.glb       — Walk-in 450m core hollow buildings with real Poly Haven clapboard siding,
     + buildings_inner_roofs_v4     brick, stucco, oak floors, architectural shingles & open front doorways!
  5. buildings_chunk_{r}_{c}.glb  — 4x4 spatially chunked outer FMA 09 buildings (enables true frustum &
                                    distance culling in Godot 4.8 for locked 60 FPS!)
  6. landmarks_v4.glb             — PBR-textured 1912 Belmont Firehouse, Mt. Tabor Gatehouses, Coe Circle
  7. tactical_v4.glb              — Clean toggleable FMA 09 boundary, Fire Blocks, 10,290 Water Mains, Isochrones
  8. sim_v4_instances.json        — Exact GPS GPU MultiMesh instance tables for:
                                      * ~7,500 real Portland Urban Forestry GPS Trees (Conifer & Broadleaf)
                                      * ~1,100 real PortlandMaps PBOT Streetlights (cobra-head LED poles!)
                                      * 93 real PBOT Traffic Signals & 317 TriMet Bus Stops
                                      * 641 real Fire Hydrants
                                      * Clean non-trapping Box Colliders for inner buildings!

Wave 7: every footprint centered in a V16 hero `shell_cut(s)` (parsed live from portland_v16_hero_landmarks.gd) is
dropped; shells take YEAR_BUILT-keyed Portland era styles (`ARCH_STYLES`: Victorian / Foursquare, Craftsman with 3D
dormers and tapered porch columns on piers, Tudor with brick chimneys, brick courtyard apartments, mid-century ranches,
modern flat-parapet infill); hillside stem walls, porches and steps are founded below the lowest sampled grade.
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
AAA_TEX = ROOT / "aaa_assets" / "textures"
SIM_DIR = ROOT / "godot_sim"
OUT_ASSETS = SIM_DIR / "assets_v4"
OUT_DATA = SIM_DIR / "data"
OUT_ASSETS.mkdir(parents=True, exist_ok=True)
OUT_DATA.mkdir(parents=True, exist_ok=True)

sys.path.insert(0, str(SCRIPT_DIR))
from geo_utils import (
    FT_TO_M,
    LocalProjection,
    DEMSampler,
    clean_ring_xy,
    signed_area_2d,
    ear_clip_triangulate,
    point_in_poly_xy,
    points_in_poly_np,
    make_material,
    build_vectorized_mesh_rot,
)
# The packer decides which walls get an AI panel and how tall they are; the shell follows the same rules.
from v10_facade_atlas_packer import (
    DEFAULT_QC_MIN,
    building_heights,
    collect_verified_facades,
    is_in_hero_cut,
    load_hero_exclusions,
    load_hero_shell_cuts,
    panel_edge_indices,
)


def _clear_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def _box_project_uvs(mesh, uv_scale: float = 0.45):
    """Apply clean world-space triplanar/box meter UVs to every polygon so PBR brick/concrete/asphalt scales accurately!"""
    if not mesh.uv_layers:
        mesh.uv_layers.new(name="UVMap")
    uv_data = mesh.uv_layers.active.data
    verts = mesh.vertices
    for poly in mesh.polygons:
        nx, ny, nz = abs(poly.normal.x), abs(poly.normal.y), abs(poly.normal.z)
        for li in poly.loop_indices:
            co = verts[mesh.loops[li].vertex_index].co
            if nz >= nx and nz >= ny:
                uv_data[li].uv = (co.x * uv_scale, co.y * uv_scale)
            elif nx >= ny:
                uv_data[li].uv = (co.y * uv_scale, co.z * uv_scale)
            else:
                uv_data[li].uv = (co.x * uv_scale, co.z * uv_scale)


def _make_pbr_tex_mat(name: str, folder: str, tint=(1.0, 1.0, 1.0), rough_mult=1.0, metallic=0.0, normal_str=0.85):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Metallic"].default_value = metallic
    bsdf.inputs["Roughness"].default_value = min(1.0, 0.78 * rough_mult)
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    tdir = AAA_TEX / folder
    alb = next(tdir.glob("albedo.*"), None) if tdir.exists() else None
    nor = next(tdir.glob("normal.*"), None) if tdir.exists() else None
    rgh = next(tdir.glob("roughness.*"), None) if tdir.exists() else None

    if alb:
        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.image = bpy.data.images.load(str(alb), check_existing=True)
        if tint != (1.0, 1.0, 1.0):
            mix = nt.nodes.new("ShaderNodeMix")
            mix.data_type = "RGBA"
            mix.blend_type = "MULTIPLY"
            mix.inputs["Factor"].default_value = 1.0
            mix.inputs["B"].default_value = (*tint, 1.0)
            nt.links.new(tex.outputs["Color"], mix.inputs["A"])
            nt.links.new(mix.outputs["Result"], bsdf.inputs["Base Color"])
        else:
            nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    else:
        bsdf.inputs["Base Color"].default_value = (*tint, 1.0)

    if nor:
        ntex = nt.nodes.new("ShaderNodeTexImage")
        ntex.image = bpy.data.images.load(str(nor), check_existing=True)
        ntex.image.colorspace_settings.name = "Non-Color"
        nmap = nt.nodes.new("ShaderNodeNormalMap")
        nmap.inputs["Strength"].default_value = normal_str
        nt.links.new(ntex.outputs["Color"], nmap.inputs["Color"])
        nt.links.new(nmap.outputs["Normal"], bsdf.inputs["Normal"])

    if rgh:
        rtex = nt.nodes.new("ShaderNodeTexImage")
        rtex.image = bpy.data.images.load(str(rgh), check_existing=True)
        rtex.image.colorspace_settings.name = "Non-Color"
        if abs(rough_mult - 1.0) > 0.05:
            math_n = nt.nodes.new("ShaderNodeMath")
            math_n.operation = "MULTIPLY"
            math_n.use_clamp = True
            math_n.inputs[1].default_value = rough_mult
            nt.links.new(rtex.outputs["Color"], math_n.inputs[0])
            nt.links.new(math_n.outputs["Value"], bsdf.inputs["Roughness"])
        else:
            nt.links.new(rtex.outputs["Color"], bsdf.inputs["Roughness"])
    return mat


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
    print(f"  Exported {filepath.name:30s} ({filepath.stat().st_size / 1e6:.2f} MB, {len(valid)} objs)", flush=True)


# =============================================================================
# 1. UPGRADE STATION 9 + TERRAIN/ROADS + LANDMARKS WITH REAL POLY HAVEN PBR MAPS!
# =============================================================================

def export_pbr_upgraded_hero_and_terrain():
    print("\n=== 1. Upgrading Station 9, Terrain, Roads & Landmarks with Real Poly Haven PBR Maps ===", flush=True)
    bpy.ops.wm.open_mainfile(filepath=str(ROOT / "station9_fma.blend"))

    # Replace flat procedural materials with REAL Poly Haven 4-map PBR textures!
    pbr_map = {
        "St9_PBR_Brick":             ("brick_red",     (0.86, 0.72, 0.68), 1.0, 0.0, 0.90),
        "Belmont_PBR_Brick":         ("brick_red",     (0.84, 0.68, 0.62), 1.0, 0.0, 0.90),
        "St9_PBR_ConcreteBase":      ("concrete_walk", (0.78, 0.77, 0.74), 1.0, 0.0, 0.75),
        "St9_PBR_ApronConcrete":     ("concrete_walk", (0.90, 0.89, 0.86), 0.95, 0.0, 0.70),
        "Tabor_PBR_Concrete":        ("concrete_walk", (0.82, 0.81, 0.78), 1.0, 0.0, 0.75),
        "St9_PBR_MetalSiding":       ("metal_ribbed",  (0.55, 0.60, 0.66), 0.65, 0.62, 0.85),
        "St9_PBR_FiberCement":       ("plaster_wall",  (0.84, 0.80, 0.74), 0.95, 0.0, 0.60),
        "St9_Interior_Drywall":      ("plaster_wall",  (0.92, 0.90, 0.86), 1.0, 0.0, 0.35),
        "St9_Bay_Interior_Wall":     ("concrete_walk", (0.88, 0.86, 0.83), 0.95, 0.0, 0.45),
        "St9_Interior_OakWood":      ("oak_floor",     (0.92, 0.86, 0.78), 0.78, 0.0, 0.65),
        "St9_PBR_Asphalt":           ("asphalt_road",  (0.68, 0.70, 0.74), 0.75, 0.04, 0.90),
        "Road_Arterial_PBR_WetAsphalt": ("asphalt_road", (0.64, 0.66, 0.70), 0.62, 0.06, 0.92),
        "Road_Neighborhood_PBR_Asphalt":("asphalt_road", (0.82, 0.84, 0.86), 0.88, 0.02, 0.80),
        "St9_PBR_RoofMembrane":      ("metal_ribbed",  (0.76, 0.78, 0.81), 0.44, 0.58, 0.55),
        "St9_Landscaping_Turf":      ("grass_pnw",     (0.88, 0.96, 0.85), 1.0, 0.0, 0.75),
        "Park_PNW_Green":            ("grass_pnw",     (0.82, 0.92, 0.80), 1.0, 0.0, 0.75),
        "Nbr_CesarApt_Siding":       ("plaster_wall",  (0.84, 0.80, 0.74), 0.95, 0.0, 0.60),
        "Nbr_CesarApt_DarkRoof":     ("roof_shingles", (0.28, 0.30, 0.34), 0.92, 0.0, 0.80),
        "Nbr_Craftsman_Sage":        ("plaster_wall",  (0.64, 0.74, 0.66), 0.92, 0.0, 0.55),
        "Nbr_Craftsman_LightRoof":   ("roof_shingles", (0.34, 0.36, 0.40), 0.92, 0.0, 0.80),
        "Belmont_PBR_Sandstone":     ("plaster_wall",  (0.86, 0.81, 0.72), 0.95, 0.0, 0.70),
    }

    new_mats = {}
    for old_nm, (folder, tint, rmult, met, nstr) in pbr_map.items():
        if old_nm in bpy.data.materials:
            if folder == "roof_shingles" and (SIM_DIR / "textures" / "roof_shingles_arch_albedo.png").exists():
                m_s = bpy.data.materials.new(old_nm + "_PBR4"); m_s.use_nodes = True
                nt = m_s.node_tree; nt.nodes.clear()
                o_n = nt.nodes.new("ShaderNodeOutputMaterial"); b_n = nt.nodes.new("ShaderNodeBsdfPrincipled")
                b_n.inputs["Roughness"].default_value = 0.88; nt.links.new(b_n.outputs["BSDF"], o_n.inputs["Surface"])
                ta = nt.nodes.new("ShaderNodeTexImage"); ta.image = bpy.data.images.load(str(SIM_DIR / "textures" / "roof_shingles_arch_albedo.png"), check_existing=True)
                mx = nt.nodes.new("ShaderNodeMix"); mx.data_type = "RGBA"; mx.blend_type = "MULTIPLY"
                mx.inputs["Factor"].default_value = 1.0; mx.inputs["B"].default_value = (*tint, 1.0)
                nt.links.new(ta.outputs["Color"], mx.inputs["A"]); nt.links.new(mx.outputs["Result"], b_n.inputs["Base Color"])
                tn = nt.nodes.new("ShaderNodeTexImage"); tn.image = bpy.data.images.load(str(SIM_DIR / "textures" / "roof_shingles_arch_normal.png"), check_existing=True)
                tn.image.colorspace_settings.name = "Non-Color"
                nm_n = nt.nodes.new("ShaderNodeNormalMap"); nm_n.inputs["Strength"].default_value = 0.85
                nt.links.new(tn.outputs["Color"], nm_n.inputs["Color"]); nt.links.new(nm_n.outputs["Normal"], b_n.inputs["Normal"])
                new_mats[old_nm] = m_s
            else:
                new_mats[old_nm] = _make_pbr_tex_mat(old_nm + "_PBR4", folder, tint, rmult, met, nstr)

    # Fix Bay 1 floor drain grate material so it looks like dark matte cast iron (ZERO bright white Z-fighting strip!)
    if "St9_Drain_Grate_Iron" in bpy.data.materials:
        dg = bpy.data.materials["St9_Drain_Grate_Iron"]
        if dg.use_nodes and "Principled BSDF" in dg.node_tree.nodes:
            bs = dg.node_tree.nodes["Principled BSDF"]
            bs.inputs["Base Color"].default_value = (0.13, 0.14, 0.15, 1.0)
            bs.inputs["Roughness"].default_value = 0.72
            bs.inputs["Metallic"].default_value = 0.35

    # Also ensure Terrain_FMA9 uses draped ESRI Satellite Ortho (slot 3) AND remove overlapping inner HD-ortho faces!
    terr = bpy.data.objects.get("Terrain_FMA9")
    hd_ortho = bpy.data.objects.get("Terrain_Core400m_HD_Ortho_20cm")
    if terr and len(terr.data.materials) >= 4:
        for poly in terr.data.polygons:
            if poly.material_index in (0, 1):
                poly.material_index = 3
    if terr and hd_ortho:
        # Compute exact HD ortho XY bounds and delete coplanar Terrain_FMA9 polygons strictly inside (ZERO ground Z-fighting!)
        hxs = [v.co.x for v in hd_ortho.data.vertices]
        hys = [v.co.y for v in hd_ortho.data.vertices]
        hx0, hx1, hy0, hy1 = min(hxs) + 4.0, max(hxs) - 4.0, min(hys) + 4.0, max(hys) - 4.0
        bm_t = bmesh.new(); bm_t.from_mesh(terr.data)
        dead_t = [f for f in bm_t.faces if hx0 <= f.calc_center_median().x <= hx1 and hy0 <= f.calc_center_median().y <= hy1]
        if dead_t:
            bmesh.ops.delete(bm_t, geom=dead_t, context="FACES")
            bm_t.to_mesh(terr.data)
        bm_t.free()
        # Depress visual terrain -0.16m below exact DEM (and -0.26m under Station 9 hero pad) so:
        #   * Roads sit at exact DEM (+0.02..0.06m) -> +18..22cm ABOVE visual grass on EVERY Laurelhurst/Mt.Tabor hill!
        #   * Engine 9 tires, AI traffic tires, & Player boots match exact DEM/Jolt HeightMap with ZERO sinking!
        for v in terr.data.vertices:
            if v.co.z > 1.0:
                v.co.z -= 0.16
        terr.data.update()
        for v in hd_ortho.data.vertices:
            if -45.5 <= v.co.x <= 18.5 and -24.5 <= v.co.y <= 24.5:
                v.co.z -= 0.28
            else:
                v.co.z -= 0.16
        hd_ortho.data.update()

    # Raise arterial & neighborhood roads cleanly +0.10m above terrain outside Station 9 hero pad,
    # and depress them -0.24m inside Station 9 hero pad so Station9_Site_and_Streetscape sits 100% clean (ZERO Z-fighting!)
    for rname in ("Roads_Arterial_WetAsphalt", "Roads_Neighborhood_Streets"):
        rob = bpy.data.objects.get(rname)
        if rob and rob.type == "MESH":
            for v in rob.data.vertices:
                if -45.5 <= v.co.x <= 18.5 and -24.5 <= v.co.y <= 24.5:
                    v.co.z -= 0.24
                else:
                    v.co.z += 0.08
            rob.data.update()

    # Strip old blocky site trees, old blocky hydrant, old blocky streetlight, old blocky bus shelter,
    # AND old blocky hanging turnout coat cubes inside Station 9 so our REAL 20K-tri CC0 assets replace them!
    site_obj = bpy.data.objects.get("Station9_Site_and_Streetscape")
    if site_obj:
        # Remove polygons belonging to old blocky trees (St9_Tree_Bark, St9_PBR_Foliage_*),
        # keeping crisp concrete apron, Chavez Blvd KEEP CLEAR box, crosswalk, preemption gantry & brick planters!
        drop_mat_idxs = {i for i, m in enumerate(site_obj.data.materials) if m and ("Tree_Bark" in m.name or "Foliage_" in m.name)}
        if drop_mat_idxs:
            bm = bmesh.new(); bm.from_mesh(site_obj.data)
            dead = [f for f in bm.faces if f.material_index in drop_mat_idxs]
            bmesh.ops.delete(bm, geom=dead, context="FACES")
            bm.to_mesh(site_obj.data); bm.free()

    # Strip old blocky courtyard trees from Neighbors AND old blocky coat/helmet boxes inside Bay 1 lockers!
    nbr_obj = bpy.data.objects.get("Station9_Neighbors_Furnished_Interiors")
    if nbr_obj:
        drop_ni = {i for i, m in enumerate(nbr_obj.data.materials) if m and ("Tree_Bark" in m.name or "Foliage_" in m.name)}
        if drop_ni:
            bm = bmesh.new(); bm.from_mesh(nbr_obj.data)
            bmesh.ops.delete(bm, geom=[f for f in bm.faces if f.material_index in drop_ni], context="FACES")
            bm.to_mesh(nbr_obj.data); bm.free()

    st9_f1 = bpy.data.objects.get("Portland_Fire_Station_9_Floor1_and_Bay")
    if st9_f1:
        # Delete ALL old blocky locker filler geometry (tan coats, yellow stripes, old boots, old helmets)
        # inside the 10 locker cubbies (X in [-15.2, -3.5], Y in [1.32, 1.90], Z < z0 + 2.08)
        # while keeping the sleek red open steel locker frames 100% intact for our real 20K-tri gear!
        red_idxs = {i for i, m in enumerate(st9_f1.data.materials) if m and m.name == "St9_Fire_Red"}
        bm = bmesh.new(); bm.from_mesh(st9_f1.data)
        dead_lk = []
        for f in bm.faces:
            c = f.calc_center_median()
            if -15.3 <= c.x <= -3.6 and 1.32 <= c.y <= 1.95 and 48.85 <= c.z <= 50.70:
                if f.material_index not in red_idxs:
                    dead_lk.append(f)
                elif c.z > 50.34 and c.z < 50.62:
                    # Also remove old red cylindrical placeholder helmets on shelf!
                    dead_lk.append(f)
        if dead_lk:
            bmesh.ops.delete(bm, geom=dead_lk, context="FACES")
        # Separate Bay 1 safety yellow lines & dark drain grate cleanly +0.016m above bay concrete floor (ZERO Z-fighting!)
        sep_idxs = {i for i, m in enumerate(st9_f1.data.materials) if m and m.name in ("St9_Drain_Grate_Iron", "St9_Safety_Yellow")}
        if sep_idxs:
            for f in bm.faces:
                if f.material_index in sep_idxs:
                    c = f.calc_center_median()
                    if -18.0 <= c.x <= 4.0 and 0.5 <= c.y <= 14.0 and 48.74 <= c.z <= 48.79:
                        for v in f.verts:
                            if v.co.z < 48.776:
                                v.co.z = 48.776
        bm.to_mesh(st9_f1.data)
        bm.free()

    # Swap materials & generate crisp meter-scale Box UVs on ALL Station 9, Roads & Landmark meshes!
    def upgrade_col(cname, uv_scale=0.45):
        c = bpy.data.collections.get(cname)
        if not c: return []
        objs = list(c.objects)
        for o in objs:
            if o.type != "MESH": continue
            # Don't overwrite ortho UVs on Terrain_FMA9 or Terrain_Core400m_HD_Ortho!
            if "Terrain_" not in o.name:
                _box_project_uvs(o.data, uv_scale=uv_scale)
            for i, m in enumerate(o.data.materials):
                if m and m.name in new_mats:
                    o.data.materials[i] = new_mats[m.name]
        return objs

    st9_objs = [o for o in upgrade_col("01_Station_9_Hero_Walkable", 0.42)
                if o.name not in ("Apparatus_Engine_9", "Apparatus_Mobile_Command_9")]
    _export_glb(st9_objs, OUT_ASSETS / "station9_v4_pbr.glb")

    # Export CLEAN terrain (Terrain_FMA9 + Terrain_Core400m_HD_Ortho + Water_Bodies ONLY!
    # Drops flat-triangulated Parks_GreenSpaces that clipped through Laurelhurst Park's 15m bowl hill,
    # AND drops old narrow un-subdivided roads — replaced by V7 full-width crowned terrain-matched roads!)
    terr_objs = upgrade_col("03_Terrain_and_HD_Ortho", 0.25) + [
        o for o in upgrade_col("07_Parks_Water_UrbanForest", 0.20) if o.name.startswith("Water_")
    ]
    _export_glb(terr_objs, OUT_ASSETS / "terrain_roads_v4.glb")

    land_objs = upgrade_col("10_FMA9_Landmarks", 0.42)
    _export_glb(land_objs, OUT_ASSETS / "landmarks_v4.glb")

    tact_objs = (
        list(bpy.data.collections["02_FMA_9_Boundary_and_FireBlocks"].objects)
        + [o for o in bpy.data.collections["08_Fire_Ops_WaterMains_Hazards"].objects if o.name != "Fire_Hydrants_FMA9_641"]
        + list(bpy.data.collections["13_Fire_Response_Analytics"].objects)
    )
    _export_glb(tact_objs, OUT_ASSETS / "tactical_v4.glb")
    return bpy.data.objects.get("Terrain_FMA9"), bpy.data.objects.get("Terrain_Core400m_HD_Ortho_20cm")


# =============================================================================
# 2. BUILD OFFICIAL PORTLANDMAPS PBOT SIDEWALKS & ADA CURB RAMPS (REAL CONCRETE PBR!)
# =============================================================================

def build_official_pbot_sidewalks(dem: DEMSampler, proj: LocalProjection, study_xy_bounds: tuple):
    print("\n=== 2. Building Official PortlandMaps PBOT Solid 3D Curbed Sidewalks & ADA Ramps (ZERO Z-Fighting!) ===", flush=True)
    t0 = time.time()
    _clear_scene()
    xmin, ymin, xmax, ymax = study_xy_bounds
    bm = bmesh.new()

    chavez_x = -36.03
    sw_path = DATA_DIR / "pbot_sidewalks.geojson"
    sw_cnt = 0
    if sw_path.exists():
        feats = json.loads(sw_path.read_text()).get("features", [])
        for feat in feats:
            g = feat.get("geometry")
            if not g: continue
            gtype = g.get("type")
            if gtype in ("Polygon", "MultiPolygon"):
                polys = [g["coordinates"]] if gtype == "Polygon" else g["coordinates"]
                for poly in polys:
                    ring = clean_ring_xy([proj.ll_to_xy(c[0], c[1]) for c in poly[0]], min_edge=0.35)
                    if len(ring) < 3: continue
                    cx = sum(x for x, y in ring) / len(ring); cy = sum(y for x, y in ring) / len(ring)
                    # Keep Station 9 hero apron & Chavez Blvd travel lanes 100% clear!
                    if -48.0 <= cx <= 20.0 and -26.0 <= cy <= 26.0: continue
                    if abs(cx - chavez_x) < 6.5 and abs(cy) < 320.0: continue
                    if math.hypot(cx, cy) > 620.0: continue
                    tris = ear_clip_triangulate(ring)
                    top_vs = [bm.verts.new((x, y, dem.sample(x, y) + 0.25)) for x, y in ring]
                    bot_vs = [bm.verts.new((x, y, dem.sample(x, y) - 0.22)) for x, y in ring]
                    for i0, i1, i2 in tris:
                        try: bm.faces.new((top_vs[i0], top_vs[i1], top_vs[i2])).material_index = 0
                        except ValueError: pass
                    n = len(ring)
                    for i in range(n):
                        ni = (i + 1) % n
                        try: bm.faces.new((bot_vs[i], bot_vs[ni], top_vs[ni], top_vs[i])).material_index = 0
                        except ValueError: pass
                    sw_cnt += 1
            elif gtype in ("LineString", "MultiLineString"):
                lines = [g["coordinates"]] if gtype == "LineString" else g["coordinates"]
                for ln in lines:
                    pts = [proj.ll_to_xy(c[0], c[1]) for c in ln]
                    for i in range(len(pts) - 1):
                        x0, y0 = pts[i]; x1, y1 = pts[i+1]
                        dx, dy = x1 - x0, y1 - y0
                        seg = math.hypot(dx, dy)
                        if seg < 0.4: continue
                        # Subdivide every <= 5.0m so curbed sidewalks hug sloped hills smoothly with ZERO diagonal ground slicing!
                        n_sub = max(1, int(math.ceil(seg / 5.0)))
                        hw = 0.88
                        nx, ny = -dy / seg * hw, dx / seg * hw
                        for si in range(n_sub):
                            ta, tb = si / float(n_sub), (si + 1) / float(n_sub)
                            ax, ay = x0 + dx * ta, y0 + dy * ta
                            bx, by = x0 + dx * tb, y0 + dy * tb
                            mx, my = 0.5 * (ax + bx), 0.5 * (ay + by)
                            if -48.0 <= mx <= 20.0 and -26.0 <= my <= 26.0: continue
                            if abs(mx - chavez_x) < 6.6 and abs(my) < 320.0: continue
                            if math.hypot(mx, my) > 620.0: continue
                            za = dem.sample(ax, ay) + 0.26
                            zb = dem.sample(bx, by) + 0.26
                            zab, zbb = za - 0.42, zb - 0.42
                            v0t = bm.verts.new((ax-nx, ay-ny, za)); v1t = bm.verts.new((ax+nx, ay+ny, za))
                            v2t = bm.verts.new((bx+nx, by+ny, zb)); v3t = bm.verts.new((bx-nx, by-ny, zb))
                            v0b = bm.verts.new((ax-nx, ay-ny, zab)); v1b = bm.verts.new((ax+nx, ay+ny, zab))
                            v2b = bm.verts.new((bx+nx, by+ny, zbb)); v3b = bm.verts.new((bx-nx, by-ny, zbb))
                            for fvs in ((v0t, v1t, v2t, v3t), (v0b, v0t, v3t, v3b), (v1t, v1b, v2b, v2t)):
                                try: bm.faces.new(fvs).material_index = 0
                                except ValueError: pass
                    sw_cnt += 1

    # Yellow ADA tactile detectable warning pads at official PBOT Curb Ramp GPS coordinates!
    cr_path = DATA_DIR / "pbot_curb_ramps.geojson"
    cr_cnt = 0
    if cr_path.exists():
        for feat in json.loads(cr_path.read_text()).get("features", []):
            g = feat.get("geometry")
            if not g or g.get("type") != "Point": continue
            x, y = proj.ll_to_xy(*g["coordinates"])
            if -48.0 <= x <= 20.0 and -26.0 <= y <= 26.0: continue
            if abs(x - chavez_x) < 6.4 and abs(y) < 320.0: continue
            if math.hypot(x, y) > 450.0: continue
            z = dem.sample(x, y) + 0.285
            ret = bmesh.ops.create_cube(bm, size=1.0, matrix=Matrix.Translation((x, y, z)) @ Matrix.Diagonal((1.05, 0.72, 0.035, 1.0)))
            for f in {f for v in ret["verts"] for f in v.link_faces}:
                f.material_index = 1
            cr_cnt += 1

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new("PBOT_Sidewalks_Mesh")
    bm.to_mesh(me); bm.free()
    _box_project_uvs(me, uv_scale=0.55)
    m_walk = _make_pbr_tex_mat("PBOT_Concrete_Sidewalk", "concrete_walk", (0.90, 0.89, 0.86), 0.92, 0.0, 0.72)
    m_ada = make_material(bpy, "PBOT_ADA_YellowPad", (0.92, 0.68, 0.04), roughness=0.45)
    me.materials.append(m_walk); me.materials.append(m_ada)
    ob = bpy.data.objects.new("PBOT_Official_Sidewalks", me)
    bpy.context.scene.collection.objects.link(ob)
    _export_glb([ob], OUT_ASSETS / "pbot_sidewalks_v4.glb")
    print(f"  Built {sw_cnt} solid curbed PBOT sidewalks + {cr_cnt} ADA curb ramps in {time.time()-t0:.2f}s!", flush=True)


# =============================================================================
# 3. BUILD PBR-TEXTURED WALK-IN CORE BUILDINGS + 4x4 SPATIALLY CHUNKED OUTER FMA 09!
# =============================================================================

def _ensure_ccw(ring):
    area = 0.0
    n = len(ring)
    for i in range(n):
        x0, y0 = ring[i]; x1, y1 = ring[(i + 1) % n]
        area += x0 * y1 - x1 * y0
    return list(reversed(ring)) if area < 0.0 else list(ring)


def _compute_obb(ring):
    """Compute exact Oriented Bounding Box aligned to longest footprint edge."""
    n = len(ring)
    best_l, best_i = -1.0, 0
    for i in range(n):
        x0, y0 = ring[i]; x1, y1 = ring[(i + 1) % n]
        ll = math.hypot(x1 - x0, y1 - y0)
        if ll > best_l:
            best_l, best_i = ll, i
    x0, y0 = ring[best_i]; x1, y1 = ring[(best_i + 1) % n]
    inv = 1.0 / max(best_l, 1e-6)
    ux, uy = (x1 - x0) * inv, (y1 - y0) * inv
    vx, vy = -uy, ux
    cx0 = sum(x for x, y in ring) / n
    cy0 = sum(y for x, y in ring) / n
    us = [(x - cx0) * ux + (y - cy0) * uy for x, y in ring]
    vs = [(x - cx0) * vx + (y - cy0) * vy for x, y in ring]
    umin, umax = min(us), max(us)
    vmin, vmax = min(vs), max(vs)
    lu, lv = max(1.0, umax - umin), max(1.0, vmax - vmin)
    uc, vc = 0.5 * (umin + umax), 0.5 * (vmin + vmax)
    # Ensure u is ALWAYS the longer axis so roof ridges run lengthwise!
    if lv > lu * 1.05:
        ux, uy, vx, vy = vx, vy, -ux, -uy
        us = [(x - cx0) * ux + (y - cy0) * uy for x, y in ring]
        vs = [(x - cx0) * vx + (y - cy0) * vy for x, y in ring]
        umin, umax = min(us), max(us)
        vmin, vmax = min(vs), max(vs)
        lu, lv = max(1.0, umax - umin), max(1.0, vmax - vmin)
        uc, vc = 0.5 * (umin + umax), 0.5 * (vmin + vmax)
    obx = cx0 + uc * ux + vc * vx
    oby = cy0 + uc * uy + vc * vy
    poly_area = 0.5 * abs(sum(ring[i][0] * ring[(i + 1) % n][1] - ring[(i + 1) % n][0] * ring[i][1] for i in range(n)))
    return obx, oby, lu, lv, ux, uy, vx, vy, best_i, poly_area


# =============================================================================
# WAVE 7: YEAR_BUILT-KEYED PORTLAND ARCHITECTURAL STYLES (all 8 FMA 09 neighborhoods)
# =============================================================================
# Per style: inner `wall_mats` slots, outer windowed-atlas slots (+ plain short-wall slots), pitched / flat `roof_mats`
# slots, ridge change (m), roof form, eave overhang (inner, outer; None = default 0.42 / 0.32) and front porch kind.
ARCH_STYLES = {
    # 1885-1911 Old Portland Victorians & Foursquares: steep hip/gable, painted clapboard, full-width verandas
    "victorian":     {"in": (0, 8, 1, 12, 14), "out": (0, 3, 1, 4, 6), "plain": (11, 12), "roof": (0, 2), "flat_roof": (3, 4),
                      "ridge": 0.30, "form": "victorian", "eave": (0.42, 0.32), "porch": "full"},
    # 1910-1932 Portland Craftsman bungalows: side gables, deep eaves, front dormers, piers + tapered columns
    "craftsman":     {"in": (0, 1, 7, 13, 14, 8), "out": (7, 0, 1, 2, 7, 5, 6), "plain": (11, 12), "roof": (0, 1, 2), "flat_roof": (3, 4),
                      "ridge": 0.0, "form": "gable", "eave": (0.48, 0.36), "porch": "craftsman"},
    # 1920-1938 Tudor Revival (Laurelhurst, Mt. Tabor): steep tight-eaved gables, brick / warm stucco, big chimney
    "tudor":         {"in": (3, 16, 16, 3, 16), "out": (9, 2, 9, 0), "plain": (14, 11), "roof": (1, 0), "flat_roof": (3, 4),
                      "ridge": 0.35, "form": "gable", "eave": (0.30, 0.24), "porch": "stoop"},
    # 1905-1945 courtyard / walk-up brick apartments: red-ochre tapestry brick, parapet copings
    "courtyard_apt": {"in": (3,), "out": (9,), "plain": (14,), "roof": (0, 2), "flat_roof": (4, 3),
                      "ridge": 0.0, "form": "hash", "eave": (None, None), "porch": "stoop"},
    # 1945-1978 mid-century ranches: low wide hips, warm ochre / cream / cedar, picture windows
    "ranch":         {"in": (7, 0, 15), "out": (2, 0, 7), "plain": (11, 12), "roof": (1, 0, 2), "flat_roof": (3, 4),
                      "ridge": 0.0, "form": "hip", "eave": (0.55, 0.40), "porch": "stoop"},
    # 2005-2026 modern eastside mixed-use & townhouses: flat parapets, slate / espresso / cedar, rooftop HVAC
    "modern":        {"in": (8, 13, 15), "out": (10,), "plain": (13,), "roof": (2, 0), "flat_roof": (3, 4),
                      "ridge": 0.0, "form": "hash", "eave": (0.30, 0.24), "porch": "stoop"},
}


def fma9_neighborhood(obx: float, oby: float) -> str:
    """
    Approximate FMA 09 neighborhood of a local point (+X east, +Y north of Station 9 at SE 39th & Hawthorne): Buckman
    west of ~SE 28th, Tabor east of ~SE 50th (North above Stark, South below Division), Laurelhurst north of Stark,
    Sunnyside Stark-Hawthorne, Richmond Hawthorne-Powell, Creston-Kenilworth south of Powell.
    """
    if obx < -950.0:
        return "Buckman"
    if obx > 880.0:
        return "North Tabor" if oby > 950.0 else ("South Tabor" if oby < -650.0 else "Mt. Tabor")
    if oby >= 950.0:
        return "Laurelhurst" if obx >= -650.0 else "Buckman"
    if oby >= 150.0:
        return "Sunnyside"
    return "Richmond" if oby >= -1500.0 else "Creston-Kenilworth"


def portland_arch_style(props: dict, use: str, is_sf: bool, is_pitched: bool, poly_area: float, obx: float, oby: float) -> str:
    """ARCH_STYLES key (or "default") from YEAR_BUILT, BLDG_USE, roof form, footprint and neighborhood."""
    try:
        yb = int(props.get("YEAR_BUILT") or 0)
    except (TypeError, ValueError):
        yb = 0
    if not 1850 <= yb <= 2030:
        return "default"
    is_mf = "multi family" in use
    if yb >= 2005:
        return "modern"
    # Old multi-family: big or flat-roofed = brick courtyard / walk-up block; small pitched = a converted house
    if is_mf and yb <= 1945 and (not is_pitched or poly_area >= 300.0):
        return "courtyard_apt"
    if not (is_sf or (is_mf and is_pitched)):
        return "default"
    if is_sf and 1945 <= yb <= 1978:
        return "ranch"
    h = int(abs(obx * 5.3 + oby * 9.1))
    if yb <= 1909:
        return "victorian"
    if yb <= 1911:
        return "victorian" if h % 2 == 0 else "craftsman"
    if 1920 <= yb <= 1938:
        p_tudor = 42 if fma9_neighborhood(obx, oby) in ("Laurelhurst", "Mt. Tabor") else 16
        if yb >= 1933:
            p_tudor += 25
        if h % 100 < p_tudor:
            return "tudor"
    return "craftsman" if yb <= 1932 else "default"


# Front porch footprints of the walk-in core (deck center x, y, wall tangent tx, ty, half width, half depth): the yard
# enrichment keeps foundation bushes and bark beds off them.
PORCH_KEEP_OUT: list = []


def _add_solid_wall_panel(bm, ax, ay, bx, by, zb, zt, inx, iny, thick, ext_mi, int_mi, jamb_mi, cap_left=False, cap_right=False, cap_bot=False, cap_top=False):
    """Build a TRUE 3D solid double-sided wall segment (outer facade + inner drywall + window/door jamb reveals!)."""
    if zt <= zb + 0.02:
        return
    aix, aiy = ax + inx * thick, ay + iny * thick
    bix, biy = bx + inx * thick, by + iny * thick
    o0 = bm.verts.new((ax, ay, zb));   o1 = bm.verts.new((bx, by, zb))
    o2 = bm.verts.new((bx, by, zt));   o3 = bm.verts.new((ax, ay, zt))
    i0 = bm.verts.new((aix, aiy, zb)); i1 = bm.verts.new((bix, biy, zb))
    i2 = bm.verts.new((bix, biy, zt)); i3 = bm.verts.new((aix, aiy, zt))
    try: bm.faces.new((o0, o1, o2, o3)).material_index = ext_mi   # Outer facade (normal = outward!)
    except ValueError: pass
    try: bm.faces.new((i1, i0, i3, i2)).material_index = int_mi   # Inner drywall (normal = inward!)
    except ValueError: pass
    if cap_left:
        try: bm.faces.new((i0, o0, o3, i3)).material_index = jamb_mi
        except ValueError: pass
    if cap_right:
        try: bm.faces.new((o1, i1, i2, o2)).material_index = jamb_mi
        except ValueError: pass
    if cap_bot:
        try: bm.faces.new((i0, i1, o1, o0)).material_index = jamb_mi
        except ValueError: pass
    if cap_top:
        try: bm.faces.new((o3, o2, i2, i3)).material_index = jamb_mi
        except ValueError: pass


def _add_window_surround(bm, ga, gb, ws0, ws1, inx, iny, vertical_bar, mi=6):
    """
    Trim of one window opening from ga to gb (outer wall plane, left to right): side casings, sloped sill, drip cap and
    the bars in front of the glass, which sits 0.12 m behind the wall face. 34 triangles, 36 with a vertical bar.
    """
    w = math.hypot(gb[0] - ga[0], gb[1] - ga[1])
    tx, ty = (gb[0] - ga[0]) / w, (gb[1] - ga[1]) / w

    def quad(*pts):    # pts = (along the wall, out of the wall, height), counter-clockwise seen from the visible side
        f = bm.faces.new([bm.verts.new((ga[0] + tx * t - inx * d, ga[1] + ty * t - iny * d, z)) for t, d, z in pts])
        f.material_index = mi

    def extrude(t0, t1, prof):    # prof: bottom inner, bottom outer, top outer, top inner
        for (d0, z0), (d1, z1) in zip(prof, prof[1:]):
            quad((t0, d0, z0), (t1, d0, z0), (t1, d1, z1), (t0, d1, z1))
        quad(*((t0, d, z) for d, z in prof))
        quad(*((t1, d, z) for d, z in reversed(prof)))

    cw, proud = 0.09, 0.03
    for t0, t1 in ((-cw, 0.0), (w, w + cw)):
        quad((t0, proud, ws0), (t1, proud, ws0), (t1, proud, ws1), (t0, proud, ws1))
        quad((t0, 0.0, ws0), (t0, proud, ws0), (t0, proud, ws1), (t0, 0.0, ws1))
        quad((t1, proud, ws0), (t1, 0.0, ws0), (t1, 0.0, ws1), (t1, proud, ws1))
    # The sill slopes from the glass down to a nose 0.075 m proud of the wall
    extrude(-cw - 0.02, w + cw + 0.02, ((0.0, ws0 - 0.065), (0.075, ws0 - 0.065), (0.075, ws0 - 0.008), (-0.12, ws0 + 0.024)))
    extrude(-cw - 0.02, w + cw + 0.02, ((0.0, ws1), (0.045, ws1), (0.070, ws1 + 0.090), (0.0, ws1 + 0.120)))

    zm = 0.5 * (ws0 + ws1)
    bars = [(0.0, w, zm - 0.022, zm + 0.022)]
    if vertical_bar:
        bars.append((0.5 * w - 0.022, 0.5 * w + 0.022, ws0, ws1))
    for k, (t0, t1, z0, z1) in enumerate(bars):    # single quads: the trim material exports double-sided
        d = -0.104 - 0.003 * k
        quad((t0, d, z0), (t1, d, z0), (t1, d, z1), (t0, d, z1))


def build_pbr_chunked_buildings(dem: DEMSampler, proj: LocalProjection, fma9_poly: list, study_xy_bounds: tuple):
    print("\n=== 3. Building SOLID-WALL Walk-In Core + REALISTIC ROOFS (Gabled/Hipped/Parapet+HVAC) + OBB Colliders ===", flush=True)
    t0 = time.time()
    _clear_scene()
    xmin, ymin, xmax, ymax = study_xy_bounds
    feats = json.loads((DATA_DIR / "buildings.geojson").read_text())["features"]
    rng = random.Random(1706)
    excluded = {208340, 631, 146915, 207769}

    # V6 AUTHENTIC PORTLAND CRAFTSMAN HORIZONTAL LAP SIDING + ARCHITECTURAL TRIM + DOORS + AWNINGS!
    def _make_lap_siding_mat(nm, tint):
        mat = bpy.data.materials.new(nm); mat.use_nodes = True
        nt = mat.node_tree; nt.nodes.clear()
        out = nt.nodes.new("ShaderNodeOutputMaterial"); bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
        bsdf.inputs["Roughness"].default_value = 0.84; nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
        ta = nt.nodes.new("ShaderNodeTexImage"); ta.image = bpy.data.images.load(str(SIM_DIR / "textures" / "siding_lap_albedo.png"), check_existing=True)
        mx = nt.nodes.new("ShaderNodeMix"); mx.data_type = "RGBA"; mx.blend_type = "MULTIPLY"
        mx.inputs["Factor"].default_value = 1.0; mx.inputs["B"].default_value = (*tint, 1.0)
        nt.links.new(ta.outputs["Color"], mx.inputs["A"]); nt.links.new(mx.outputs["Result"], bsdf.inputs["Base Color"])
        tn = nt.nodes.new("ShaderNodeTexImage"); tn.image = bpy.data.images.load(str(SIM_DIR / "textures" / "siding_lap_normal.png"), check_existing=True)
        tn.image.colorspace_settings.name = "Non-Color"
        nm_n = nt.nodes.new("ShaderNodeNormalMap"); nm_n.inputs["Strength"].default_value = 0.92
        nt.links.new(tn.outputs["Color"], nm_n.inputs["Color"]); nt.links.new(nm_n.outputs["Normal"], bsdf.inputs["Normal"])
        return mat

    m_sf_siding = _make_lap_siding_mat("V6_Bldg_CraftsmanCream", (0.89, 0.86, 0.78))
    m_sf_sage   = _make_lap_siding_mat("V6_Bldg_CraftsmanSage",  (0.56, 0.67, 0.55))
    m_sf_ochre  = _make_lap_siding_mat("V6_Bldg_CraftsmanOchre", (0.82, 0.72, 0.54))
    m_sf_slate  = _make_lap_siding_mat("V6_Bldg_CraftsmanBlue",  (0.50, 0.60, 0.70))
    m_sf_navy   = _make_lap_siding_mat("V8_Bldg_CraftsmanNavy",  (0.24, 0.28, 0.44))
    m_sf_espr   = _make_lap_siding_mat("V8_Bldg_CraftsmanDark",  (0.27, 0.24, 0.21))
    m_sf_terra  = _make_lap_siding_mat("V8_Bldg_CraftsmanTerra", (0.64, 0.36, 0.28))
    m_mf_stucco = _make_pbr_tex_mat("V4_Bldg_MF_SlateBlue",   "plaster_wall", (0.64, 0.70, 0.76), 0.90, 0.0, 0.55)
    m_cm_brick  = _make_pbr_tex_mat("V4_Bldg_Comm_Brick",     "brick_red",    (0.84, 0.64, 0.54), 0.92, 0.0, 0.85)
    m_int_wall  = _make_pbr_tex_mat("V4_Bldg_Int_Drywall",    "plaster_wall", (0.91, 0.89, 0.84), 0.95, 0.0, 0.28)
    m_int_floor = _make_pbr_tex_mat("V4_Bldg_Int_Oak",        "oak_floor",    (0.88, 0.82, 0.73), 0.78, 0.0, 0.60)
    m_trim_wh   = make_material(bpy, "V5_Bldg_WindowTrim",    (0.76, 0.74, 0.69), roughness=0.68)
    m_found_c   = _make_pbr_tex_mat("V6_Bldg_FoundationConc", "concrete_walk", (0.66, 0.65, 0.62), 0.94, 0.0, 0.75)
    m_door_wood = make_material(bpy, "V6_Bldg_FrontDoorWood", (0.36, 0.16, 0.09), roughness=0.42)
    m_awning    = make_material(bpy, "V6_Bldg_AwningForest",  (0.11, 0.26, 0.18), roughness=0.78)
    m_glass     = make_material(bpy, "V4_Bldg_Glass", (0.09, 0.16, 0.24), roughness=0.05, metallic=0.28, alpha=0.38)
    # Wave 7 era materials (appended, so every existing slot index stays put)
    m_sf_cedar  = _make_lap_siding_mat("V16_Bldg_CraftsmanCedar", (0.58, 0.40, 0.27))   # cedar-stained upper storeys, ranches
    m_tudor_st  = _make_pbr_tex_mat("V16_Bldg_TudorStucco",  "plaster_wall", (0.90, 0.84, 0.72), 0.92, 0.0, 0.55)  # warm Tudor stucco
    PORCH_KEEP_OUT.clear()

    # Load any per-building 1:1 street-level override JSONs from data/building_overrides/*.json!
    ovr_dir = DATA_DIR / "building_overrides"
    bldg_overrides = {}
    if ovr_dir.exists():
        for jf in ovr_dir.glob("*.json"):
            try:
                od = json.loads(jf.read_text())
                if isinstance(od, dict):
                    bldg_overrides[jf.stem] = od
            except Exception:
                pass
    if bldg_overrides:
        print(f"  Loaded {len(bldg_overrides)} per-building 1:1 street-level override JSON(s)!", flush=True)

    # Walls behind an AI panel (0.065 m proud) get no sills, casings or porches: those would poke through it.
    # Footprints of the 3D heroes stay bare on every side, because their own models replace this shell.
    ai_facades, _ = collect_verified_facades(DEFAULT_QC_MIN)
    hero_ids = load_hero_exclusions()
    ai_facade_dirs = {bid: rec[1] for bid, rec in ai_facades.items()}
    for bid in hero_ids:
        ai_facade_dirs.setdefault(bid, "ALL")
    print(f"  {len(set(ai_facades) - set(hero_ids))} AI-facade buildings get flush street walls, {len(hero_ids)} 3D-hero footprints stay bare!", flush=True)
    # Every shell footprint centered inside a mounted V16 hero's shell_cut(s) is dropped at bake time (shell, roof, OBB)
    hero_rects = load_hero_shell_cuts()
    print(f"  {len(hero_rects)} V16 hero shell_cut Rect2s parsed from portland_v16_hero_landmarks.gd: no generic shell inside them!", flush=True)

    # Storey levels the furnished interiors, stairs and colliders are already placed on (walk-in core only)
    plan_floors = {}
    plan_path = DATA_DIR / "interior_floorplans.json"
    if plan_path.exists():
        for b in json.loads(plan_path.read_text()).get("buildings", []):
            plan_floors[(str(b["id"]), b["gx"], b["gz"])] = [fy - b["floor_y"][0] for fy in b["floor_y"]]

    def _ai_face_matches(nx: float, ny: float, mode: str, thresh: float = 0.45) -> bool:
        if not mode:
            return False
        if mode == "ALL":
            return True
        if mode == "E":  return nx > thresh
        if mode == "W":  return nx < -thresh
        if mode == "S":  return ny < -thresh
        if mode == "N":  return ny > thresh
        diag_t = max(0.35, thresh - 0.10)
        if mode == "SE": return (ny < -diag_t) or (nx > diag_t)
        if mode == "SW": return (ny < -diag_t) or (nx < -diag_t)
        if mode == "NE": return (ny > diag_t) or (nx > diag_t)
        if mode == "NW": return (ny > diag_t) or (nx < -diag_t)
        return False

    # REALISTIC PNW ROOF MATERIALS (Architectural Dimensional Asphalt Shingles + Flat EPDM/Gravel + Fascia + Chimney + HVAC!)
    def _make_shingle_mat(nm, tint):
        mat = bpy.data.materials.new(nm); mat.use_nodes = True
        nt = mat.node_tree; nt.nodes.clear()
        out = nt.nodes.new("ShaderNodeOutputMaterial"); bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
        bsdf.inputs["Roughness"].default_value = 0.88; nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
        t_a = nt.nodes.new("ShaderNodeTexImage"); t_a.image = bpy.data.images.load(str(SIM_DIR / "textures" / "roof_shingles_arch_albedo.png"), check_existing=True)
        mix = nt.nodes.new("ShaderNodeMix"); mix.data_type = "RGBA"; mix.blend_type = "MULTIPLY"
        mix.inputs["Factor"].default_value = 1.0; mix.inputs["B"].default_value = (*tint, 1.0)
        nt.links.new(t_a.outputs["Color"], mix.inputs["A"]); nt.links.new(mix.outputs["Result"], bsdf.inputs["Base Color"])
        t_n = nt.nodes.new("ShaderNodeTexImage"); t_n.image = bpy.data.images.load(str(SIM_DIR / "textures" / "roof_shingles_arch_normal.png"), check_existing=True)
        t_n.image.colorspace_settings.name = "Non-Color"
        nmap = nt.nodes.new("ShaderNodeNormalMap"); nmap.inputs["Strength"].default_value = 0.90
        nt.links.new(t_n.outputs["Color"], nmap.inputs["Color"]); nt.links.new(nmap.outputs["Normal"], bsdf.inputs["Normal"])
        t_r = nt.nodes.new("ShaderNodeTexImage"); t_r.image = bpy.data.images.load(str(SIM_DIR / "textures" / "roof_shingles_arch_rough.png"), check_existing=True)
        t_r.image.colorspace_settings.name = "Non-Color"
        nt.links.new(t_r.outputs["Color"], bsdf.inputs["Roughness"])
        return mat

    m_sh_char   = _make_shingle_mat("V5_Roof_ShingleCharcoal", (0.58, 0.60, 0.64))   # Deep Portland charcoal slate!
    m_sh_cedar  = _make_shingle_mat("V5_Roof_ShingleCedar",    (0.76, 0.64, 0.56))   # Weathered warm cedar-brown!
    m_sh_slate  = _make_shingle_mat("V5_Roof_ShingleSlate",    (0.68, 0.72, 0.76))   # Cool weathered gray slate!
    m_flat_epdm = _make_pbr_tex_mat("V5_Roof_FlatEPDM",        "concrete_walk", (0.36, 0.38, 0.41), 0.90, 0.0, 0.65)
    m_flat_grav = _make_pbr_tex_mat("V5_Roof_FlatGravel",      "concrete_walk", (0.50, 0.48, 0.45), 0.95, 0.0, 0.75)
    m_fascia    = make_material(bpy, "V5_Roof_FasciaCoping", (0.20, 0.21, 0.23), roughness=0.52, metallic=0.22)
    m_chimney   = _make_pbr_tex_mat("V5_Roof_BrickChimney",    "brick_red",     (0.76, 0.48, 0.40), 0.92, 0.0, 0.85)
    m_hvac      = make_material(bpy, "V5_Roof_HVAC_Galv",    (0.66, 0.68, 0.71), roughness=0.40, metallic=0.68)

    # Outer-building V9 1024px Windowed PBR Facade Atlases (godot_sim/textures/outer_facades/)
    # 1.0 UV tile = 6.4m wide x 3.2m tall (2 window bays x 1 storey); u=0, 0.5, 1.0 is ALWAYS solid wall!
    out_fac_dir = SIM_DIR / "textures" / "outer_facades"
    def _make_outer_windowed_mat(nm: str, alb_file: str, nor_file: str, rgh_file: str):
        mat = bpy.data.materials.new(nm); mat.use_nodes = True
        nt = mat.node_tree; nt.nodes.clear()
        out = nt.nodes.new("ShaderNodeOutputMaterial"); bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
        bsdf.inputs["Roughness"].default_value = 0.78
        nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
        ap = out_fac_dir / alb_file
        np_p = out_fac_dir / nor_file
        rp = out_fac_dir / rgh_file
        if ap.exists():
            ta = nt.nodes.new("ShaderNodeTexImage"); ta.image = bpy.data.images.load(str(ap), check_existing=True)
            nt.links.new(ta.outputs["Color"], bsdf.inputs["Base Color"])
        if np_p.exists():
            tn = nt.nodes.new("ShaderNodeTexImage"); tn.image = bpy.data.images.load(str(np_p), check_existing=True)
            tn.image.colorspace_settings.name = "Non-Color"
            nm_n = nt.nodes.new("ShaderNodeNormalMap"); nm_n.inputs["Strength"].default_value = 0.90
            nt.links.new(tn.outputs["Color"], nm_n.inputs["Color"]); nt.links.new(nm_n.outputs["Normal"], bsdf.inputs["Normal"])
        if rp.exists():
            tr = nt.nodes.new("ShaderNodeTexImage"); tr.image = bpy.data.images.load(str(rp), check_existing=True)
            tr.image.colorspace_settings.name = "Non-Color"
            nt.links.new(tr.outputs["Color"], bsdf.inputs["Roughness"])
        return mat

    outer_wall_mats = [
        _make_outer_windowed_mat("V9_OutWin_Cream",     "craftsman_light_albedo_cream.png",      "craftsman_light_normal.png",   "craftsman_light_roughness.png"),  # 0
        _make_outer_windowed_mat("V9_OutWin_Sage",      "craftsman_light_albedo_sage.png",       "craftsman_light_normal.png",   "craftsman_light_roughness.png"),  # 1
        _make_outer_windowed_mat("V9_OutWin_Ochre",     "craftsman_light_albedo_ochre.png",      "craftsman_light_normal.png",   "craftsman_light_roughness.png"),  # 2
        _make_outer_windowed_mat("V9_OutWin_Blue",      "craftsman_light_albedo_blue.png",       "craftsman_light_normal.png",   "craftsman_light_roughness.png"),  # 3
        _make_outer_windowed_mat("V9_OutWin_Navy",      "craftsman_light_albedo_navy.png",       "craftsman_light_normal.png",   "craftsman_light_roughness.png"),  # 4
        _make_outer_windowed_mat("V9_OutWin_Espresso",  "craftsman_light_albedo_espresso.png",   "craftsman_light_normal.png",   "craftsman_light_roughness.png"),  # 5
        _make_outer_windowed_mat("V9_OutWin_Terra",     "craftsman_light_albedo_terracotta.png", "craftsman_light_normal.png",   "craftsman_light_roughness.png"),  # 6
        _make_outer_windowed_mat("V9_OutWin_Shingle",   "craftsman_shingle_albedo.png",          "craftsman_shingle_normal.png", "craftsman_shingle_roughness.png"),# 7
        _make_outer_windowed_mat("V9_OutWin_MultiFam",  "multifamily_apt_albedo.png",            "multifamily_apt_normal.png",   "multifamily_apt_roughness.png"),  # 8
        _make_outer_windowed_mat("V9_OutWin_CommBrick", "commercial_brick_albedo.png",           "commercial_brick_normal.png",  "commercial_brick_roughness.png"), # 9
        _make_outer_windowed_mat("V9_OutWin_Townhouse", "modern_townhouse_albedo.png",           "modern_townhouse_normal.png",  "modern_townhouse_roughness.png"), # 10
        m_sf_siding,  # 11: plain lap siding fallback for walls < 2.0m
        m_sf_sage,    # 12: plain sage fallback for walls < 2.0m
        m_mf_stucco,  # 13: plain multifamily stucco fallback for walls < 2.0m
        m_cm_brick,   # 14: plain commercial brick fallback for walls < 2.0m
    ]

    wall_mats = [m_sf_siding, m_sf_sage, m_mf_stucco, m_cm_brick, m_int_wall, m_int_floor, m_trim_wh, m_sf_ochre, m_sf_slate, m_found_c, m_door_wood, m_awning, m_sf_navy, m_sf_espr, m_sf_terra,
                 m_sf_cedar, m_tudor_st]   # 15: cedar lap, 16: warm Tudor stucco
    roof_mats = [m_sh_char, m_sh_cedar, m_sh_slate, m_flat_epdm, m_flat_grav, m_fascia, m_chimney, m_hvac]

    # Spatial 4x4 grid for BOTH inner walk-in buildings AND outer FMA 09 buildings -> instant frustum culling!
    IGRID = 4
    in_w = [[bmesh.new() for _ in range(IGRID)] for _ in range(IGRID)]
    in_g = [[bmesh.new() for _ in range(IGRID)] for _ in range(IGRID)]
    in_r = [[bmesh.new() for _ in range(IGRID)] for _ in range(IGRID)]
    GRID = 4
    chunk_w = [[bmesh.new() for _ in range(GRID)] for _ in range(GRID)]
    chunk_uv = [[chunk_w[r][c].loops.layers.uv.verify() for c in range(GRID)] for r in range(GRID)]
    chunk_r = [[bmesh.new() for _ in range(GRID)] for _ in range(GRID)]

    furniture_list = []
    building_obbs = []      # ALL FMA 09 buildings: [gx, gz, lu, lv, yaw_godot, y_bot, y_top]
    walkin_colliders = []   # Nearest walk-in buildings with 4 solid wall slabs + open front doorway!
    ai_facade_footprints = []  # All AI-facade-covered buildings: [gx, gz, lu, lv, yaw_godot, fdir]
    gas_meters = []         # NW Natural Gas Meter & Yellow Shutoff Valve GPS coords on core building sides!
    electric_meters = []    # PGE Electric Meter Socket & Mast Conduit coords on core building sides!
    core_house_yards = []   # (obx, oby, lu, lv, ux, uy, vx, vy, z_ground, is_sf) for procedural yard enrichment!

    def _add_box_r(bm_r, cx, cy, cz, sx, sy, sz, ux, uy, vx, vy, mi):
        hx, hy, hz = sx * 0.5, sy * 0.5, sz * 0.5
        pts_l = [(-hx,-hy,-hz),(hx,-hy,-hz),(hx,hy,-hz),(-hx,hy,-hz),(-hx,-hy,hz),(hx,-hy,hz),(hx,hy,hz),(-hx,hy,hz)]
        vs = [bm_r.verts.new((cx + pu * ux + pv * vx, cy + pu * uy + pv * vy, cz + pz)) for pu, pv, pz in pts_l]
        for fids in ((0,3,2,1),(4,5,6,7),(0,1,5,4),(2,3,7,6),(1,2,6,5),(3,0,4,7)):
            try: bm_r.faces.new((vs[fids[0]], vs[fids[1]], vs[fids[2]], vs[fids[3]])).material_index = mi
            except ValueError: pass

    def _add_gutter(bm_r, ax, ay, bx, by, z_top):
        """Aluminum rain gutter, open at the top, hung on the fascia from a to b (outward = right of a->b)."""
        el = math.hypot(bx - ax, by - ay)
        if el < 1.2: return
        nx, ny = (by - ay) / el, -(bx - ax) / el
        prof = ((0.0, z_top - 0.115), (0.075, z_top - 0.115), (0.115, z_top))
        a = [bm_r.verts.new((ax + nx * d, ay + ny * d, z)) for d, z in prof]
        b = [bm_r.verts.new((bx + nx * d, by + ny * d, z)) for d, z in prof]
        for k in range(2):
            bm_r.faces.new((a[k], b[k], b[k + 1], a[k + 1])).material_index = 7
        bm_r.faces.new(a).material_index = 7
        bm_r.faces.new(b[::-1]).material_index = 7

    def _face_out(bm_x, pts, out_dir, mi, uv_lay=None, uvs=None):
        """One planar polygon wound so its normal points along out_dir, with optional per-corner UVs. Returns tris."""
        nx = ny = nz = 0.0
        m = len(pts)
        for k in range(m):
            (x0, y0, z0), (x1, y1, z1) = pts[k], pts[(k + 1) % m]
            nx += (y0 - y1) * (z0 + z1); ny += (z0 - z1) * (x0 + x1); nz += (x0 - x1) * (y0 + y1)
        if nx * out_dir[0] + ny * out_dir[1] + nz * out_dir[2] < 0.0:
            pts = pts[::-1]
            uvs = uvs[::-1] if uvs else uvs
        try:
            f = bm_x.faces.new([bm_x.verts.new(pt) for pt in pts])
        except ValueError:
            return 0
        f.material_index = mi
        if uv_lay is not None and uvs:
            for loop, uv in zip(f.loops, uvs):
                loop[uv_lay].uv = uv
        return m - 2

    def _add_frustum_r(bm_r, cx, cy, z0, z1, s0, s1, ux, uy, vx, vy, mi):
        """Square Craftsman column tapering from side s0 at z0 to s1 at z1: 4 battered sides + top (10 tris)."""
        b, t = ([bm_r.verts.new((cx + pu * ux + pv * vx, cy + pu * uy + pv * vy, z)) for pu, pv in ((-s, -s), (s, -s), (s, s), (-s, s))]
                for z, s in ((z0, s0 * 0.5), (z1, s1 * 0.5)))
        for k in range(4):
            nk = (k + 1) % 4
            try: bm_r.faces.new((b[k], b[nk], t[nk], t[k])).material_index = mi
            except ValueError: pass
        try: bm_r.faces.new((t[0], t[1], t[2], t[3])).material_index = mi
        except ValueError: pass

    def _add_gable_dormer(bm_r, bm_w, bm_g, info, obx, oby, ux, uy, vx, vy, side, roof_mi, wall_mi, uv_lay=None):
        """
        True 3D front-gabled Craftsman dormer on the `side` (-1 / +1 along v) slope of a rectangular pitched roof: window
        wall + gable, two cheek walls, a planar roof slope each side dying into the main roof (both meet it exactly along
        one line), barge boards. Walk-in core (`bm_g`): real glass pane + casing; outer chunks (`uv_lay`): one window bay
        of the house's own V9 atlas. 13 tris outer, 25 inner; 0 when the roof is too flat or short for one.
        """
        hv, z_drop, z_pk, r_u, lu = info["hv"], info["z_drop"], info["z_peak"], info["r_u"], info["lu"]
        s = (z_pk - z_drop) / max(hv, 0.5)           # rise per metre from the eave line toward the ridge
        ov = 0.12
        wd = min(1.25, 0.16 * lu, 0.22 * lu - 0.51)   # half width, always clear of the 0.22*lu chimney
        if s < 0.42 or wd < 0.75 or r_u < wd + 0.45:
            return 0
        d_f = max(0.25 * hv, info["eave_ov"] + 0.35)  # front wall stands on the roof 0.35 m inside the house wall line
        z_b = z_drop + d_f * s
        g_h = wd * 0.62                              # ~32 deg Craftsman dormer gable
        dh = min(1.05, z_pk - 0.20 - g_h - z_b)      # window storey; the dormer ridge stays 0.20 m under the main ridge
        if dh < 0.72:
            return 0
        z_de, z_dr = z_b + dh, z_b + dh + g_h
        z_ed = z_de - ov * g_h / wd
        d_of = lambda z: (z - z_drop) / s

        def W(u, d, z):
            v = side * (hv - d)
            return (obx + u * ux + v * vx, oby + u * uy + v * vy, z)

        fwd = (side * vx, side * vy, 0.0)
        tris = 0
        rect = [W(-wd, d_f, z_b), W(wd, d_f, z_b), W(wd, d_f, z_de), W(-wd, d_f, z_de)]
        gab = [W(-wd, d_f, z_de), W(wd, d_f, z_de), W(0.0, d_f, z_dr)]
        d_e = d_of(z_de)
        cheeks = [([W(su * wd, d_f, z_b), W(su * wd, d_f, z_de), W(su * wd, d_e, z_de)], (su * ux, su * uy, 0.0)) for su in (-1.0, 1.0)]
        if uv_lay is None:
            tris += _face_out(bm_w, rect, fwd, wall_mi) + _face_out(bm_w, gab, fwd, wall_mi)
            for pts, out in cheeks:
                tris += _face_out(bm_w, pts, out, wall_mi)
        else:
            # Atlas tile: u 0..0.5 = one 3.2 m bay with its window centred at u 0.25 (frame v 0.22-0.81); siding only
            # between the two windows (u 0.415-0.585) and above the header (v > 0.83)
            k = min(wd / 6.4, 0.17)
            tris += _face_out(bm_w, rect, fwd, wall_mi, uv_lay, [(0.25 - k, 0.20), (0.25 + k, 0.20), (0.25 + k, 0.83), (0.25 - k, 0.83)])
            tris += _face_out(bm_w, gab, fwd, wall_mi, uv_lay, [(0.25 - k, 0.83), (0.25 + k, 0.83), (0.25, 0.83 + g_h / 3.2)])
            for pts, out in cheeks:
                tris += _face_out(bm_w, pts, out, wall_mi, uv_lay, [(0.415, 0.02), (0.415, 0.02 + dh / 3.2), (0.585, 0.02 + dh / 3.2)])
        d_r, d_ee = d_of(z_dr), d_of(z_ed)
        for su in (-1.0, 1.0):
            a = W(su * (wd + ov), d_f - ov, z_ed); b = W(0.0, d_f - ov, z_dr)
            c = W(0.0, d_r, z_dr); d = W(su * (wd + ov), d_ee, z_ed)
            tris += _face_out(bm_r, [a, b, c, d], (su * ux * 0.6, su * uy * 0.6, 1.0), roof_mi)
            tris += _face_out(bm_r, [a, b, (b[0], b[1], b[2] - 0.13), (a[0], a[1], a[2] - 0.13)], fwd, 5)   # barge board
        if bm_g is not None:
            gw, g0, g1 = wd * 0.62, z_b + 0.20, z_de - 0.14
            glass = [W(-gw, d_f - 0.015, g0), W(gw, d_f - 0.015, g0), W(gw, d_f - 0.015, g1), W(-gw, d_f - 0.015, g1)]
            tris += _face_out(bm_g, glass, fwd, 0) + _face_out(bm_g, glass, (-fwd[0], -fwd[1], 0.0), 0)
            dt, cw = d_f - 0.03, 0.08
            for ua, ub, za, zb2 in ((-gw - cw, gw + cw, g0 - cw, g0), (-gw - cw, gw + cw, g1, g1 + cw), (-gw - cw, -gw, g0, g1), (gw, gw + cw, g0, g1)):
                tris += _face_out(bm_w, [W(ua, dt, za), W(ub, dt, za), W(ub, dt, zb2), W(ua, dt, zb2)], fwd, 6)
        return tris

    def _add_tudor_chimney(bm_r, obx, oby, lu, lv, ux, uy, vx, vy, z_ground, z_eave, z_peak, end_sign, exterior, is_detailed):
        """Prominent Tudor brick chimney: exterior gable-end stack founded below grade, or a tall ridge-side stack."""
        if exterior:
            cu, cv = end_sign * (lu * 0.5 + 0.30), end_sign * 0.28 * lv
            cx, cy = obx + cu * ux + cv * vx, oby + cu * uy + cv * vy
            zb = min(z_ground, dem.sample(cx, cy)) - 0.5    # never floats over a downhill side yard
            zt = z_peak + 0.75
            _add_box_r(bm_r, cx, cy, 0.5 * (zb + zt), 0.54, 0.92, zt - zb, ux, uy, vx, vy, 6)
            _add_box_r(bm_r, cx, cy, zt + 0.05, 0.66, 1.04, 0.10, ux, uy, vx, vy, 5)
            cap_w = 0.92
        else:
            cu, cv = end_sign * 0.24 * lu, 0.20 * lv
            cx, cy = obx + cu * ux + cv * vx, oby + cu * uy + cv * vy
            zt = z_peak + 1.10
            _add_box_r(bm_r, cx, cy, 0.5 * (z_eave + zt), 0.80, 0.62, zt - z_eave, ux, uy, vx, vy, 6)
            _add_box_r(bm_r, cx, cy, zt + 0.05, 0.92, 0.74, 0.10, ux, uy, vx, vy, 5)
            cap_w = 0.62
        if is_detailed:   # clay flue pot
            _add_box_r(bm_r, cx, cy, zt + 0.27, 0.20, min(0.20, cap_w * 0.3), 0.34, ux, uy, vx, vy, 6)

    def add_realistic_roof(bm_r, ring_xy, obx, oby, lu, lv, ux, uy, vx, vy, poly_area, z_eave, z_peak, is_pitched, roof_mi, is_detailed, arch=None):
        """
        Pitched (hipped / gabled) or flat parapet roof. `arch` (Wave 7 era styling): eave_ov, form ("hash" | "gable" |
        "hip"), chimney, force_coping, coping_lip, hvac_small. Returns the rectangular roof frame for dormers, else None.
        """
        arch = arch or {}
        info = None
        n = len(ring_xy)
        if is_pitched:
            # REAL ARCHITECTURAL HIPPED / GABLED OVERHANGING ROOF (NO pointy pyramid cones!)
            eave_ov = arch.get("eave_ov") or (0.42 if is_detailed else 0.32)
            z_drop = z_eave - 0.14
            z_fas_b = z_drop - 0.18
            rect_ratio = poly_area / max(lu * lv, 1.0)
            if n <= 8 and rect_ratio >= 0.70 and lv >= 2.6:
                hu = lu * 0.5 + eave_ov
                hv = lv * 0.5 + eave_ov
                # 4 overhanging eave corners (CCW in u,v!)
                c_uv = [(-hu, -hv), (hu, -hv), (hu, hv), (-hu, hv)]
                e_top = [bm_r.verts.new((obx + pu * ux + pv * vx, oby + pu * uy + pv * vy, z_drop)) for pu, pv in c_uv]
                e_bot = [bm_r.verts.new((obx + pu * ux + pv * vx, oby + pu * uy + pv * vy, z_fas_b)) for pu, pv in c_uv]
                # Proper horizontal ridge beam running along the long axis u!
                form = arch.get("form", "hash")
                if form == "gable":
                    hip_inset = 0.08
                elif form == "hip":
                    hip_inset = min(hu * 0.45, hv * 0.72)
                else:
                    hip_inset = min(hu * 0.45, hv * 0.72) if (int(abs(obx * 7 + oby * 11)) % 3 != 0) else 0.08
                r_u = max(0.25, hu - hip_inset)
                info = {"hu": hu, "hv": hv, "lu": lu, "z_drop": z_drop, "z_peak": z_peak, "r_u": r_u, "rect_ratio": rect_ratio, "eave_ov": eave_ov}
                r0 = bm_r.verts.new((obx - r_u * ux, oby - r_u * uy, z_peak))
                r1 = bm_r.verts.new((obx + r_u * ux, oby + r_u * uy, z_peak))
                # 2 Long main sloped roof planes + 2 Hipped/Gabled end roof planes!
                for fvs in ((e_top[0], e_top[1], r1, r0), (e_top[2], e_top[3], r0, r1),
                            (e_top[1], e_top[2], r1),     (e_top[3], e_top[0], r0)):
                    try: bm_r.faces.new(fvs).material_index = roof_mi
                    except ValueError: pass
                # Crisp dark fascia band around overhanging eaves (+ underside soffit on near detailed roofs!)
                if is_detailed:
                    for k in range(4):
                        nk = (k + 1) % 4
                        try: bm_r.faces.new((e_bot[k], e_bot[nk], e_top[nk], e_top[k])).material_index = 5
                        except ValueError: pass
                    try: bm_r.faces.new((e_bot[3], e_bot[2], e_bot[1], e_bot[0])).material_index = 5
                    except ValueError: pass
                    # Rain gutters along the eaves; gable ends (rake edges) have none
                    for k in ((0, 2) if hip_inset < 0.1 else range(4)):
                        pa, pb = e_top[k].co, e_top[(k + 1) % 4].co
                        _add_gutter(bm_r, pa[0], pa[1], pb[0], pb[1], z_drop - 0.015)
                # Realistic Portland Brick Chimney on ~55% of detailed Craftsman roofs!
                if arch.get("chimney", True) and is_detailed and (int(abs(obx * 13 + oby * 5)) % 10 < 6) and lu > 6.5:
                    ch_u = (0.22 if (int(abs(obx)) % 2 == 0) else -0.22) * lu
                    ch_v = 0.20 * lv
                    ch_x = obx + ch_u * ux + ch_v * vx
                    ch_y = oby + ch_u * uy + ch_v * vy
                    ch_h = (z_peak - z_eave) + 0.88
                    _add_box_r(bm_r, ch_x, ch_y, z_eave + ch_h * 0.5, 0.68, 0.54, ch_h, ux, uy, vx, vy, 6)
                    _add_box_r(bm_r, ch_x, ch_y, z_eave + ch_h + 0.05, 0.80, 0.66, 0.10, ux, uy, vx, vy, 5)
            else:
                # Complex L-shaped / polygonal pitched roof
                top_v = [bm_r.verts.new((obx + (x - obx) * 1.045, oby + (y - oby) * 1.045, z_drop)) for x, y in ring_xy]
                apex = bm_r.verts.new((obx, oby, z_peak))
                for i in range(n):
                    ni = (i + 1) % n
                    try: bm_r.faces.new((top_v[i], top_v[ni], apex)).material_index = roof_mi
                    except ValueError: pass
                if is_detailed:
                    bot_v = [bm_r.verts.new((obx + (x - obx) * 1.045, oby + (y - oby) * 1.045, z_fas_b)) for x, y in ring_xy]
                    for i in range(n):
                        ni = (i + 1) % n
                        try: bm_r.faces.new((bot_v[i], bot_v[ni], top_v[ni], top_v[i])).material_index = 5
                        except ValueError: pass
                        pa, pb = top_v[i].co, top_v[ni].co
                        _add_gutter(bm_r, pa[0], pa[1], pb[0], pb[1], z_drop - 0.015)
                    for i0, i1, i2 in ear_clip_triangulate(ring_xy):
                        try: bm_r.faces.new((bot_v[i2], bot_v[i1], bot_v[i0])).material_index = 5
                        except ValueError: pass
        else:
            # REALISTIC FLAT COMMERCIAL / APARTMENT ROOF (Recessed EPDM/Gravel deck + Parapet Coping + HVAC RTUs!)
            par_h = 0.55 if (lu * lv > 85.0) else 0.34
            z_par = z_eave + par_h
            deck_v = [bm_r.verts.new((x, y, z_eave + 0.04)) for x, y in ring_xy]
            for i0, i1, i2 in ear_clip_triangulate(ring_xy):
                try: bm_r.faces.new((deck_v[i0], deck_v[i1], deck_v[i2])).material_index = roof_mi
                except ValueError: pass
            if is_detailed or poly_area > 180.0 or arch.get("force_coping"):
                inset_f = max(0.84, min(0.96, 1.0 - 0.55 / max(min(lu, lv), 2.5)))
                in_ring = [(obx + (x - obx) * inset_f, oby + (y - oby) * inset_f) for x, y in ring_xy]
                vo_b = [bm_r.verts.new((x, y, z_eave - 0.05)) for x, y in ring_xy]
                vo_t = [bm_r.verts.new((x, y, z_par)) for x, y in ring_xy]
                vi_t = [bm_r.verts.new((x, y, z_par)) for x, y in in_ring]
                for i in range(n):
                    ni = (i + 1) % n
                    try: bm_r.faces.new((vo_b[i], vo_b[ni], vo_t[ni], vo_t[i])).material_index = 5
                    except ValueError: pass
                    try: bm_r.faces.new((vo_t[i], vo_t[ni], vi_t[ni], vi_t[i])).material_index = 5
                    except ValueError: pass
                if arch.get("coping_lip"):
                    # Crisp overhanging parapet coping: 0.05 m drip lip, 0.09 m deep, mitred at every corner
                    lip = []
                    for i in range(n):
                        (xp, yp), (xc, yc), (xn, yn) = ring_xy[i - 1], ring_xy[i], ring_xy[(i + 1) % n]
                        l0 = max(math.hypot(xc - xp, yc - yp), 1e-4); l1 = max(math.hypot(xn - xc, yn - yc), 1e-4)
                        mx_o, my_o = (yc - yp) / l0 + (yn - yc) / l1, -(xc - xp) / l0 - (xn - xc) / l1
                        ml = math.hypot(mx_o, my_o)
                        sc = min(0.12, 0.05 * 2.0 / max(ml * ml, 1e-3)) if ml > 1e-3 else 0.0
                        lip.append((xc + mx_o * sc, yc + my_o * sc))
                    lt = [bm_r.verts.new((x, y, z_par)) for x, y in lip]
                    lb = [bm_r.verts.new((x, y, z_par - 0.09)) for x, y in lip]
                    wb = [bm_r.verts.new((x, y, z_par - 0.09)) for x, y in ring_xy]
                    for i in range(n):
                        ni = (i + 1) % n
                        for fv in ((vo_t[i], lt[i], lt[ni], vo_t[ni]), (lt[i], lb[i], lb[ni], lt[ni]), (lb[i], wb[i], wb[ni], lb[ni])):
                            try: bm_r.faces.new(fv).material_index = 5
                            except ValueError: pass
                # Realistic 3D Rooftop Mechanical HVAC Units on detailed / large commercial roofs (+ modern townhouse condensers)
                if (is_detailed and poly_area > 110.0) or poly_area > 420.0 or (arch.get("hvac_small") and poly_area > 40.0):
                    n_hvac = min(4 if is_detailed else 2, max(1, int(poly_area / 240.0)))
                    for hi in range(n_hvac):
                        fu = (((hi + 0.5) / n_hvac) - 0.5) * lu * 0.56
                        fv = (0.18 if (hi % 2 == 0) else -0.18) * lv
                        hx_w = obx + fu * ux + fv * vx
                        hy_w = oby + fu * uy + fv * vy
                        if point_in_poly_xy(hx_w, hy_w, in_ring):
                            small = poly_area < 110.0
                            uw = 2.1 if (hi == 0 and poly_area > 350.0) else (1.05 if small else 1.45)
                            vw = 1.6 if (hi == 0 and poly_area > 350.0) else (0.85 if small else 1.15)
                            hh = 1.25 if (hi == 0 and poly_area > 350.0) else (0.72 if small else 0.78)
                            _add_box_r(bm_r, hx_w, hy_w, z_eave + 0.04 + hh * 0.5, uw, vw, hh, ux, uy, vx, vy, 7)
                            _add_box_r(bm_r, hx_w, hy_w, z_eave + 0.04 + hh + 0.04, uw * 0.92, vw * 0.92, 0.08, ux, uy, vx, vy, 5)
        return info

    inner_cnt, outer_cnt, raised_cnt = 0, 0, 0
    hero_cut_cnt, slope_cnt, dormer_in, dormer_out, chimney_cnt, porch_cnt, step_cnt = 0, 0, 0, 0, 0, 0, 0
    style_cnt = {}
    nbhd_style = {}
    for feat in feats:
        if feat.get("id") in excluded: continue
        g = feat.get("geometry")
        if not g or g.get("type") != "Polygon": continue
        ring_xy = clean_ring_xy([proj.ll_to_xy(c[0], c[1]) for c in g["coordinates"][0]], min_edge=0.28)
        if len(ring_xy) < 3: continue
        ring_xy = _ensure_ccw(ring_xy)
        cx = sum(x for x, y in ring_xy) / len(ring_xy); cy = sum(y for x, y in ring_xy) / len(ring_xy)
        if -27.0 <= cx <= 5.0 and -10.0 <= cy <= 16.0: continue
        if is_in_hero_cut(cx, cy, hero_rects):
            hero_cut_cnt += 1
            continue
        if any(not (xmin + 10 <= vx <= xmax - 10 and ymin + 10 <= vy <= ymax - 10) for vx, vy in ring_xy): continue

        p = feat.get("properties", {})
        bldg_id_str = str(p.get("BLDG_ID") or feat.get("id"))
        ovr = bldg_overrides.get(bldg_id_str, {})
        stories = p.get("NUM_STORY")
        use = (p.get("BLDG_USE") or "").lower()
        heights = building_heights(p, abs(signed_area_2d(ring_xy)), ovr)
        is_sf, is_pitched = heights["is_sf"], heights["is_pitched"]
        z_eave_h, z_peak_h = heights["eave"], heights["peak"]
        raised_cnt += z_eave_h > heights["lidar_eave"] + 0.01
        corner_zs = [dem.sample(x, y) for x, y in ring_xy]
        z_ground = sum(corner_zs) / len(corner_zs)
        # Hillside lots (Mt. Tabor, Laurelhurst, South Tabor...): sink the stem wall deeper so no downhill corner floats
        lot_slope = max(corner_zs) - min(corner_zs)
        z_base = min(corner_zs) - (2.6 if lot_slope > 0.6 else 2.2)
        slope_cnt += lot_slope > 0.6
        z_eave, z_peak = z_ground + z_eave_h, z_ground + z_peak_h

        h_hash = int(abs(cx * 3.7 + cy * 7.3))
        if is_sf:
            # 7 authentic SE Portland Craftsman house paint colors (or exact 1:1 Street View override!)
            sf_palette = (0, 1, 7, 8, 12, 13, 14)
            ext_mi = int(ovr.get("siding_slot", sf_palette[h_hash % len(sf_palette)]))
            roof_mi = int(ovr.get("roof_slot", h_hash % 3))
        elif "multi family" in use:
            ext_mi = int(ovr.get("siding_slot", 2 if (h_hash % 3 != 0) else 7))
            roof_mi = int(ovr.get("roof_slot", (h_hash % 3) if is_pitched else (3 if (h_hash % 2 == 0) else 4)))
        else:
            ext_mi = int(ovr.get("siding_slot", 3))
            roof_mi = int(ovr.get("roof_slot", (h_hash % 3) if is_pitched else (3 if (h_hash % 2 == 0) else 4)))
        ext_mi = max(0, min(len(wall_mats) - 1, ext_mi))
        roof_mi = max(0, min(len(roof_mats) - 1, roof_mi))

        obx, oby, lu, lv, ux, uy, vx, vy, best_edge, poly_area = _compute_obb(ring_xy)

        # WAVE 7: YEAR_BUILT-keyed Portland era styling (palette, ridge, roof form, eaves, porch); 1:1 overrides win
        style = portland_arch_style(p, use, is_sf, is_pitched, poly_area, obx, oby)
        arch_sp = ARCH_STYLES.get(style)
        style_cnt[style] = style_cnt.get(style, 0) + 1
        s_hash = int(abs(obx * 5.3 + oby * 9.1))
        roof_form, ext_mi_up, porch_kind = "hash", None, "stoop"
        arch_in = arch_out = None
        if arch_sp:
            nb_k = (fma9_neighborhood(obx, oby), style)
            nbhd_style[nb_k] = nbhd_style.get(nb_k, 0) + 1
            if "siding_slot" not in ovr:
                ext_mi = arch_sp["in"][s_hash % len(arch_sp["in"])]
            if style == "modern" and is_pitched and "flat" in (p.get("ROOF_TYPE") or "").lower():
                is_pitched, z_peak = False, z_eave   # GIS says flat: a modern eastside box gets its parapet, not a fake gable
            if "roof_slot" not in ovr:
                pal = arch_sp["roof"] if is_pitched else arch_sp["flat_roof"]
                roof_mi = pal[s_hash % len(pal)]
            if is_pitched:
                if style == "ranch":
                    z_peak = z_eave + max(1.05, (z_peak - z_eave) * 0.62)   # low mid-century pitch
                else:
                    z_peak += arch_sp["ridge"]                               # steeper Victorian / Tudor ridge
                roof_form = arch_sp["form"]
                if roof_form == "victorian":   # boxy 2+ storey = Foursquare hip, else steep Queen Anne / Folk gable
                    roof_form = "hip" if ((stories or 0) >= 2 and lu < 1.3 * lv) else "gable"
            if style == "craftsman" and (stories or 0) >= 2 and s_hash % 3 != 0 and "siding_slot" not in ovr:
                ext_mi_up = 15   # cedar-stained upper storey over painted lap siding
            porch_kind = arch_sp["porch"]
            base_arch = {"form": roof_form, "chimney": style != "tudor", "force_coping": style in ("courtyard_apt", "modern"),
                         "coping_lip": style == "courtyard_apt", "hvac_small": style == "modern"}
            arch_in = dict(base_arch, eave_ov=arch_sp["eave"][0])
            arch_out = dict(base_arch, eave_ov=arch_sp["eave"][1])
        ext_mi = max(0, min(len(wall_mats) - 1, ext_mi))
        roof_mi = max(0, min(len(roof_mats) - 1, roof_mi))
        is_hero_bldg = bldg_id_str in hero_ids
        # Craftsman dormer candidates: pitched 1.5-2 storey bungalows big enough for one
        want_dormer = (style == "craftsman" and is_pitched and lu >= 7.5 and lv >= 5.5 and not is_hero_bldg
                       and ((stories or 0) == 2 or ((stories or 0) == 1 and z_peak - z_eave >= 2.0)))
        bx0_e, by0_e = ring_xy[best_edge]; bx1_e, by1_e = ring_xy[(best_edge + 1) % len(ring_xy)]
        be_len = max(math.hypot(bx1_e - bx0_e, by1_e - by0_e), 1e-4)
        # Dormers face the same side as the front door (the longest wall)
        dormer_side = 1.0 if ((by1_e - by0_e) * vx - (bx1_e - bx0_e) * vy) > 0.0 else -1.0
        door_on_long_side = abs((bx1_e - bx0_e) * ux + (by1_e - by0_e) * uy) / be_len > 0.7
        # Convert OBB yaw from Blender (+X=E, +Y=N) to Godot (+X=E, -Z=N): direction (ux, 0, -uy) -> rotation_y = atan2(uy, ux)
        yaw_godot = math.atan2(uy, ux)
        dist_st9 = math.hypot(obx, oby)
        n = len(ring_xy)

        ai_fdir = ai_facade_dirs.get(bldg_id_str, "")
        if ai_fdir:
            ai_facade_footprints.append([
                round(obx, 1), round(-oby, 1), round(lu, 1), round(lv, 1),
                round(yaw_godot, 3), ai_fdir
            ])

        # Record exact rotated OBB for EVERY building in FMA 09 (streamed efficiently by CollisionStreamer!)
        # Note: skip buildings closer than 9.0m to Chavez Blvd centerline so roadway stays 100% clear!
        if not (abs(obx - (-36.03)) < 8.5 and abs(oby) < 400.0):
            if dist_st9 < 220.0 and point_in_poly_xy(obx, oby, fma9_poly) and lu >= 4.0 and lv >= 4.0:
                # Walk-in core building -> hollow 4-wall + open doorway + solid floor & roof collider!
                walkin_colliders.append([
                    round(obx, 1), round(-oby, 1), round(lu, 1), round(lv, 1),
                    round(yaw_godot, 3), round(z_ground, 1), round(z_eave, 1), round(z_peak, 1)
                ])
            else:
                building_obbs.append([
                    round(obx, 1), round(-oby, 1), round(lu, 1), round(lv, 1),
                    round(yaw_godot, 3), round(z_ground - 0.5, 1), round(z_eave + (0.6 if not is_pitched else (z_peak - z_eave) * 0.45), 1)
                ])

        if dist_st9 <= 390.0 and point_in_poly_xy(obx, oby, fma9_poly):
            # Assign inner building to 4x4 sub-chunk for instant hardware frustum culling!
            icx = min(IGRID - 1, max(0, int((obx + 420.0) / 840.0 * IGRID)))
            icy = min(IGRID - 1, max(0, int((oby + 420.0) / 840.0 * IGRID)))
            bmw = in_w[icy][icx]
            bmg = in_g[icy][icx]
            bmr = in_r[icy][icx]

            # Storey bottoms above grade always end at z_eave, where the AI panels end too
            wall_h = max(2.6, z_eave - z_ground)
            max_fit_stories = max(1, int(wall_h / 2.35))
            raw_stories = int(ovr.get("num_stories") or (stories if (stories and stories > 0) else round(wall_h / 3.1)))
            st_n = max(1, min(5, raw_stories, max_fit_stories))
            floor_zs = plan_floors.get((bldg_id_str, round(obx, 1), round(-oby, 1))) if dist_st9 < 220.0 else None
            if floor_zs:
                st_n = len(floor_zs)
            elif heights["is_commercial"] and st_n > 1:
                unit = wall_h / (4.1 + 3.3 * (st_n - 1))
                floor_zs = [0.0] + [unit * (4.1 + 3.3 * k) for k in range(st_n - 1)]
            else:
                floor_zs = [wall_h * k / st_n for k in range(st_n)]
            storey_tops = floor_zs[1:] + [wall_h]
            w_thick = 0.24

            # Concrete Foundation Plinth (below ground up to +0.52m above grade — authentic Portland house stem wall!)
            for i in range(n):
                ni = (i + 1) % n
                x0, y0 = ring_xy[i]; x1, y1 = ring_xy[ni]
                dx_f, dy_f = x1 - x0, y1 - y0
                el_f = max(math.hypot(dx_f, dy_f), 1e-4)
                ox_f, oy_f = dy_f / el_f * 0.04, -dx_f / el_f * 0.04
                try:
                    bmw.faces.new((bmw.verts.new((x0+ox_f,y0+oy_f,z_base)), bmw.verts.new((x1+ox_f,y1+oy_f,z_base)),
                                   bmw.verts.new((x1+ox_f,y1+oy_f,z_ground + 0.50)), bmw.verts.new((x0+ox_f,y0+oy_f,z_ground + 0.50)))).material_index = 9
                except ValueError: pass
            # Mount NW Natural Gas Meter & PGE Electric Meter cleanly on non-AI side foundation wall within 240m!
            if dist_st9 < 240.0 and n >= 3:
                gm_edge = (best_edge + 1) % n
                if ai_fdir:
                    for off_e in range(1, n + 1):
                        cand_e = (best_edge + off_e) % n
                        cx0, cy0 = ring_xy[cand_e]; cx1, cy1 = ring_xy[(cand_e + 1) % n]
                        cl = math.hypot(cx1 - cx0, cy1 - cy0)
                        if cl < 2.2:
                            continue
                        if not _ai_face_matches((cy1 - cy0) / cl, -(cx1 - cx0) / cl, ai_fdir, thresh=0.45):
                            gm_edge = cand_e
                            break
                gx0, gy0 = ring_xy[gm_edge]; gx1, gy1 = ring_xy[(gm_edge + 1) % n]
                gmx, gmy = 0.5 * (gx0 + gx1), 0.5 * (gy0 + gy1)
                gdx, gdy = gx1 - gx0, gy1 - gy0
                gl = max(math.hypot(gdx, gdy), 1e-4)
                gnx, gny = gdy / gl, -gdx / gl
                gyaw_godot = math.atan2(-gnx, gny)
                gas_meters.append([round(gmx + gnx * 0.04, 2), round(z_ground + 0.02, 2), round(-(gmy + gny * 0.04), 2), round(gyaw_godot, 2)])
                # Place PGE Electric Meter socket + conduit mast 0.75m along wall beside gas meter!
                if gl >= 2.2:
                    ex_m = gmx + (gdx / gl) * 0.75 + gnx * 0.03
                    ey_m = gmy + (gdy / gl) * 0.75 + gny * 0.03
                    electric_meters.append([round(ex_m, 2), round(z_ground + 0.02, 2), round(-ey_m, 2), round(gyaw_godot, 2)])
            if dist_st9 < 360.0 and lu >= 4.2 and lv >= 4.2:
                core_house_yards.append((obx, oby, lu, lv, ux, uy, vx, vy, z_ground, is_sf))

            # Interior hardwood floors + solid top ceiling slab (NEVER see sky from inside!)
            inset = [(obx + (x - obx) * 0.92, oby + (y - oby) * 0.92) for x, y in ring_xy]
            tris = ear_clip_triangulate(inset)
            for fl in range(st_n):
                zf = z_ground + floor_zs[fl] + 0.08
                fvs = [bmw.verts.new((x, y, zf)) for x, y in inset]
                for i0, i1, i2 in tris:
                    try: bmw.faces.new((fvs[i0], fvs[i1], fvs[i2])).material_index = 5
                    except ValueError: pass
            # Solid interior top ceiling facing downward (blocks sky even before roof!)
            cvs = [bmw.verts.new((x, y, z_eave - 0.10)) for x, y in inset]
            for i0, i1, i2 in tris:
                try: bmw.faces.new((cvs[i2], cvs[i1], cvs[i0])).material_index = 4
                except ValueError: pass

            # REAL 0.24m SOLID DOUBLE-SIDED WALLS WITH RECESSED WINDOW JAMBS & OPEN FRONT DOORWAY!
            has_ai_facade = bool(ai_fdir)
            if bldg_id_str in hero_ids:
                flush_edges = set(range(n))
            elif bldg_id_str in ai_facades:
                flush_edges = panel_edge_indices(ring_xy, ai_fdir, ai_facades[bldg_id_str][2])
            else:
                flush_edges = set()
            for i in range(n):
                ni = (i + 1) % n
                x0, y0 = ring_xy[i]; x1, y1 = ring_xy[ni]
                dx, dy = x1 - x0, y1 - y0
                elen = math.hypot(dx, dy)
                if elen < 0.2: continue
                # CCW polygon -> inward normal is (-dy/elen, +dx/elen), outward is (+dy/elen, -dx/elen)!
                inx, iny = -dy / elen, dx / elen
                is_ai_wall = i in flush_edges

                # On ANY AI-facade-covered wall, keep the outer wall 100% flush (zero protruding procedural
                # sills/casings/glass/porch boxes fighting ai_city_facades_v10.glb at +0.065m!).
                # Preserve the flush open walkable doorway cutout on walk-in buildings if best_edge lies here.
                if is_ai_wall:
                    if i == best_edge and elen >= 3.0 and dist_st9 < 220.0:
                        door_top = min(z_eave - 0.30, z_ground + max(2.20, min(storey_tops[0] * 0.78, 2.30)))
                        corner_pad_t = min(0.20, 0.42 / max(elen, 0.1))
                        n_w_d = max(1, min(4, int(elen / 4.2)))
                        tc_d = 0.5 / n_w_d
                        hw_d = min(0.22 / n_w_d * 1.35, 0.62 / max(elen, 0.1))
                        ta_d = max(corner_pad_t, tc_d - hw_d)
                        tb_d = min(1.0 - corner_pad_t, tc_d + hw_d)
                        if tb_d > ta_d + 0.04 and door_top > z_ground + 1.85:
                            _add_solid_wall_panel(bmw, x0, y0, x1, y1, door_top, z_eave, inx, iny, w_thick, ext_mi, 4, 6, cap_bot=True)
                            _add_solid_wall_panel(bmw, x0, y0, x0 + dx * ta_d, y0 + dy * ta_d, z_ground, door_top, inx, iny, w_thick, ext_mi, 4, 6, cap_right=True)
                            _add_solid_wall_panel(bmw, x0 + dx * tb_d, y0 + dy * tb_d, x1, y1, z_ground, door_top, inx, iny, w_thick, ext_mi, 4, 6, cap_left=True)
                        else:
                            _add_solid_wall_panel(bmw, x0, y0, x1, y1, z_ground, z_eave, inx, iny, w_thick, ext_mi, 4, 6)
                    else:
                        _add_solid_wall_panel(bmw, x0, y0, x1, y1, z_ground, z_eave, inx, iny, w_thick, ext_mi, 4, 6)
                    continue

                if elen >= 3.0:
                    n_w = max(1, min(4, int(elen / 4.2)))
                    # Guarantee >= 0.42m solid corner pier so window sills/headers NEVER clip or extend past wall corners!
                    corner_pad_t = min(0.20, 0.42 / max(elen, 0.1))
                    for fl in range(st_n):
                        zb = z_ground + floor_zs[fl]
                        zt = z_eave if (fl == st_n - 1) else (z_ground + storey_tops[fl])
                        ext_fl = ext_mi_up if (ext_mi_up is not None and fl >= 1) else ext_mi
                        # Mid-century ranch: the front wall trades its small sashes for a wide picture-window bay
                        pic_wall = style == "ranch" and fl == 0 and i == best_edge and elen >= 5.0
                        n_w_fl = max(2, n_w) if pic_wall else n_w
                        fl_h = max(0.5, zt - zb)
                        ws0 = zb + min(fl_h * 0.28, 1.05)
                        door_wall = (fl == 0 and i == best_edge)
                        # Tall storeys get taller windows; the walk-in door stays between 2.20 m and 2.45 m
                        if door_wall:
                            head = max(2.20, min(fl_h * 0.78, 2.45))
                        else:
                            head = min(fl_h * 0.78, 2.45 + 0.5 * min(1.0, max(0.0, fl_h - 3.3)))
                        ws1 = min(zt - 0.35, zb + head)
                        if ws1 <= ws0 + 0.45:
                            _add_solid_wall_panel(bmw, x0, y0, x1, y1, zb, zt, inx, iny, w_thick, ext_fl, 4, 6)
                            continue
                        # Top lintel band above windows/door
                        _add_solid_wall_panel(bmw, x0, y0, x1, y1, ws1, zt, inx, iny, w_thick, ext_fl, 4, 6, cap_bot=True)
                        ct = 0.0
                        for wi in range(n_w_fl):
                            tc = (wi + 0.5) / n_w_fl
                            if pic_wall and not (door_wall and wi == 0):
                                hw = min(0.46 / n_w_fl, 1.15 / max(elen, 0.1))   # up to 2.3 m picture window
                            else:
                                hw = min(0.22 / n_w_fl * 1.35, 0.68 / max(elen, 0.1))
                            min_ta = corner_pad_t if wi == 0 else (ct + 0.06)
                            ta = max(min_ta, tc - hw)
                            tb = min(1.0 - corner_pad_t, tc + hw)
                            if tb <= ta + 0.04:
                                continue
                            if ta > ct + 0.008:
                                pa = (x0 + dx * ct, y0 + dy * ct); pb = (x0 + dx * ta, y0 + dy * ta)
                                _add_solid_wall_panel(bmw, pa[0], pa[1], pb[0], pb[1], zb, ws1, inx, iny, w_thick, ext_fl, 4, 6, cap_left=(ct > 0.0), cap_right=True)
                            ga = (x0 + dx * ta, y0 + dy * ta); gb = (x0 + dx * tb, y0 + dy * tb)
                            if not (door_wall and wi == 0):
                                # Solid spandrel below the window, then trim, sill and bars around the recessed glass
                                _add_solid_wall_panel(bmw, ga[0], ga[1], gb[0], gb[1], zb, ws0, inx, iny, w_thick, ext_fl, 4, 6, cap_top=True)
                                _add_window_surround(bmw, ga, gb, ws0, ws1, inx, iny, vertical_bar=(tb - ta) * elen >= 1.15)
                                gx0, gy0 = ga[0] + inx * (w_thick * 0.5), ga[1] + iny * (w_thick * 0.5)
                                gx1, gy1 = gb[0] + inx * (w_thick * 0.5), gb[1] + iny * (w_thick * 0.5)
                                try:
                                    bmg.faces.new((bmg.verts.new((gx0,gy0,ws0)), bmg.verts.new((gx1,gy1,ws0)),
                                                   bmg.verts.new((gx1,gy1,ws1)), bmg.verts.new((gx0,gy0,ws1)))).material_index = 0
                                    bmg.faces.new((bmg.verts.new((gx1,gy1,ws0)), bmg.verts.new((gx0,gy0,ws0)),
                                                   bmg.verts.new((gx0,gy0,ws1)), bmg.verts.new((gx1,gy1,ws1)))).material_index = 0
                                except ValueError: pass
                            else:
                                ox_p, oy_p = -inx, -iny
                                pmx, pmy = 0.5 * (ga[0] + gb[0]), 0.5 * (ga[1] + gb[1])
                                tx_p, ty_p = dx / elen, dy / elen
                                # Keep porch strictly inside wall corners so canopies/railings never jut past building sides!
                                max_corner_h = max(0.55, min(0.5 * (ta + tb), 1.0 - 0.5 * (ta + tb)) * elen - 0.25)
                                pw_h = min(max_corner_h, max(0.85, math.hypot(gb[0]-ga[0], gb[1]-ga[1]) * 0.72))
                                if not has_ai_facade:
                                    # AUTHENTIC PORTLAND FRONT ENTRY PORCH on non-AI procedural houses, sized by era: Victorian
                                    # full-width veranda, Craftsman wide porch on masonry piers, everything else stoop + canopy
                                    door_m = 0.5 * (ta + tb) * elen
                                    a_m, b_m, pd_p = door_m - pw_h, door_m + pw_h, 1.15
                                    if porch_kind == "full" and elen >= 5.0:
                                        a_m, b_m, pd_p = 0.30, elen - 0.30, 1.65
                                    elif porch_kind == "craftsman" and elen >= 5.0:
                                        half_c = min(0.5 * elen - 0.30, max(pw_h, 0.32 * elen))
                                        a_m, b_m = door_m - half_c, door_m + half_c
                                        shift_c = max(0.0, 0.30 - a_m) - max(0.0, b_m - (elen - 0.30))
                                        a_m, b_m, pd_p = max(0.30, a_m + shift_c), min(elen - 0.30, b_m + shift_c), 1.55
                                    ph = 0.5 * (b_m - a_m)
                                    pcx, pcy = x0 + tx_p * (a_m + ph), y0 + ty_p * (a_m + ph)
                                    # Concrete deck / stoop whose skirt runs 0.65 m under the LOWEST lawn point in front of it:
                                    # on Mt. Tabor / Laurelhurst / South Tabor slopes a porch never hovers over the yard
                                    top_p = zb + 0.28
                                    fx_p, fy_p = pcx + ox_p * pd_p, pcy + oy_p * pd_p
                                    porch_ground = min(dem.sample(fx_p, fy_p), dem.sample(fx_p - tx_p * ph, fy_p - ty_p * ph),
                                                       dem.sample(fx_p + tx_p * ph, fy_p + ty_p * ph),
                                                       dem.sample(pcx - tx_p * ph, pcy - ty_p * ph), dem.sample(pcx + tx_p * ph, pcy + ty_p * ph))
                                    bot_p = min(zb, porch_ground) - 0.65
                                    _add_box_r(bmw, pcx + ox_p*(pd_p*0.5), pcy + oy_p*(pd_p*0.5), 0.5 * (top_p + bot_p), ph*2.0, pd_p, top_p - bot_p, tx_p, ty_p, ox_p, oy_p, 9)
                                    # Front steps down to a lower lawn, every riser founded below grade
                                    g_step = dem.sample(pmx + ox_p * (pd_p + 0.45), pmy + oy_p * (pd_p + 0.45))
                                    drop_s = top_p - g_step
                                    n_st = min(5, int(math.ceil((drop_s - 0.05) / 0.19))) if drop_s > 0.40 else 0
                                    st_w = min(1.30, 2.0 * ph)
                                    for k_s in range(1, n_st + 1):
                                        d_s = pd_p + (k_s - 0.5) * 0.28
                                        sx_s, sy_s = pmx + ox_p * d_s, pmy + oy_p * d_s
                                        zt_s = top_p - k_s * drop_s / (n_st + 1)
                                        g_tread = min(dem.sample(sx_s + tx_p * e_t * st_w * 0.5 + ox_p * e_o * 0.14, sy_s + ty_p * e_t * st_w * 0.5 + oy_p * e_o * 0.14)
                                                      for e_t in (-1.0, 1.0) for e_o in (-1.0, 1.0))
                                        zb_s = min(zt_s, g_tread) - 0.65
                                        _add_box_r(bmw, sx_s, sy_s, 0.5 * (zt_s + zb_s), st_w, 0.28, zt_s - zb_s, tx_p, ty_p, ox_p, oy_p, 9)
                                    step_cnt += n_st > 0
                                    porch_cnt += 1
                                    PORCH_KEEP_OUT.append((pcx + ox_p * (pd_p * 0.5 + 0.5), pcy + oy_p * (pd_p * 0.5 + 0.5), tx_p, ty_p,
                                                           ph + 0.6, pd_p * 0.5 + 1.1 + n_st * 0.28))
                                    # Overhanging Porch Canopy (Craftsman roof/awning mi=11 or trim mi=6)
                                    can_mi = 6 if (is_sf or porch_kind in ("full", "craftsman")) else 11
                                    can_z = min(zt - 0.16, ws1 + 0.12)
                                    col_top = can_z - 0.08
                                    _add_box_r(bmw, pcx + ox_p*(pd_p*0.55), pcy + oy_p*(pd_p*0.55), can_z, 2.0 * (ph + min(0.05 * ph, 0.20)), pd_p + 0.20, 0.16, tx_p, ty_p, ox_p, oy_p, can_mi)
                                    pier_t = top_p + 0.82
                                    if porch_kind == "craftsman" and pd_p > 1.2 and col_top - pier_t > 0.75:
                                        # Tapered Craftsman columns on brick / concrete piers under a heavy beam
                                        pier_mi = 3 if (s_hash % 2 == 0) else 9
                                        dp_c = pd_p - 0.26
                                        for side_c in (-1.0, 1.0):
                                            cx_c = pcx + tx_p * (side_c * (ph - 0.26)) + ox_p * dp_c
                                            cy_c = pcy + ty_p * (side_c * (ph - 0.26)) + oy_p * dp_c
                                            _add_box_r(bmw, cx_c, cy_c, 0.5 * (top_p + pier_t), 0.44, 0.44, pier_t - top_p, tx_p, ty_p, ox_p, oy_p, pier_mi)
                                            _add_box_r(bmw, cx_c, cy_c, pier_t + 0.035, 0.52, 0.52, 0.07, tx_p, ty_p, ox_p, oy_p, 6)
                                            _add_frustum_r(bmw, cx_c, cy_c, pier_t + 0.07, col_top, 0.34, 0.22, tx_p, ty_p, ox_p, oy_p, 6)
                                        _add_box_r(bmw, pcx + ox_p * dp_c, pcy + oy_p * dp_c, col_top - 0.11, 2.0 * ph, 0.22, 0.22, tx_p, ty_p, ox_p, oy_p, 6)
                                    elif porch_kind == "full" and pd_p > 1.2 and col_top - top_p > 1.5:
                                        # Victorian veranda: slim turned posts with brackets, frieze board, balustrade open at the steps
                                        dp_v = pd_p - 0.14
                                        door_off = door_m - (a_m + ph)
                                        n_posts = max(2, min(6, int(2.0 * ph / 2.2) + 1))
                                        posts = [-(ph - 0.15) + k_p * 2.0 * (ph - 0.15) / (n_posts - 1) for k_p in range(n_posts)]
                                        posts = [q for q in posts if abs(q) >= ph - 0.2 or abs(q - door_off) > 0.75]
                                        for q in posts:
                                            cx_c, cy_c = pcx + tx_p * q + ox_p * dp_v, pcy + ty_p * q + oy_p * dp_v
                                            _add_box_r(bmw, cx_c, cy_c, 0.5 * (top_p + col_top), 0.14, 0.14, col_top - top_p, tx_p, ty_p, ox_p, oy_p, 6)
                                            for sb in (-1.0, 1.0):
                                                if abs(q + sb * 0.24) <= ph - 0.05:
                                                    _add_box_r(bmw, cx_c + tx_p * sb * 0.20, cy_c + ty_p * sb * 0.20, col_top - 0.30, 0.30, 0.06, 0.16, tx_p, ty_p, ox_p, oy_p, 6)
                                        _add_box_r(bmw, pcx + ox_p * dp_v, pcy + oy_p * dp_v, col_top - 0.10, 2.0 * ph, 0.08, 0.20, tx_p, ty_p, ox_p, oy_p, 6)
                                        for qa, qb in zip(posts, posts[1:]):
                                            if qa - 0.1 < door_off < qb + 0.1 or qb - qa < 0.5:
                                                continue
                                            q_m, q_l = 0.5 * (qa + qb), qb - qa - 0.14
                                            rx_c, ry_c = pcx + tx_p * q_m + ox_p * dp_v, pcy + ty_p * q_m + oy_p * dp_v
                                            _add_box_r(bmw, rx_c, ry_c, top_p + 0.64, q_l, 0.08, 0.07, tx_p, ty_p, ox_p, oy_p, 6)
                                            _add_box_r(bmw, rx_c, ry_c, top_p + 0.32, q_l, 0.05, 0.56, tx_p, ty_p, ox_p, oy_p, 6)
                                        for q in (posts[0], posts[-1]):
                                            rx_c, ry_c = pcx + tx_p * q + ox_p * (dp_v * 0.5), pcy + ty_p * q + oy_p * (dp_v * 0.5)
                                            _add_box_r(bmw, rx_c, ry_c, top_p + 0.64, 0.08, dp_v - 0.07, 0.07, tx_p, ty_p, ox_p, oy_p, 6)
                                            _add_box_r(bmw, rx_c, ry_c, top_p + 0.32, 0.05, dp_v - 0.10, 0.56, tx_p, ty_p, ox_p, oy_p, 6)
                                    elif is_sf:
                                        # Twin Square Porch Columns + Craftsman Balustrade Railing (matches 1722 SE 39th!)
                                        for side_c in (-0.82, 0.82):
                                            cx_c = pcx + tx_p * (ph * side_c) + ox_p * (pd_p - 0.14)
                                            cy_c = pcy + ty_p * (ph * side_c) + oy_p * (pd_p - 0.14)
                                            _add_box_r(bmw, cx_c, cy_c, zb + 0.28 + (ws1 - zb - 0.20)*0.5, 0.16, 0.16, max(1.2, ws1 - zb - 0.20), tx_p, ty_p, ox_p, oy_p, 6)
                                        if ovr.get("porch_railing", (h_hash % 2 == 0)):
                                            for side_r in (-0.84, 0.84):
                                                rx_c = pcx + tx_p * (ph * side_r) + ox_p * (pd_p * 0.5)
                                                ry_c = pcy + ty_p * (ph * side_r) + oy_p * (pd_p * 0.5)
                                                _add_box_r(bmw, rx_c, ry_c, zb + 0.92, 0.08, pd_p, 0.07, tx_p, ty_p, ox_p, oy_p, 6)
                                                _add_box_r(bmw, rx_c, ry_c, zb + 0.60, 0.05, pd_p * 0.92, 0.56, tx_p, ty_p, ox_p, oy_p, 6)
                                else:
                                    # AI-facade building side/rear walk-in door: compact concrete step only (no overhanging side-yard
                                    # canopy!), founded 0.65 m under the lawn in front of it
                                    g_s = min(dem.sample(pmx + ox_p * e_o + tx_p * e_t * pw_h * 0.7, pmy + oy_p * e_o + ty_p * e_t * pw_h * 0.7)
                                              for e_o in (0.0, 0.64) for e_t in (-1.0, 1.0))
                                    bot_s = min(zb, g_s) - 0.65
                                    _add_box_r(bmw, pmx + ox_p*0.32, pmy + oy_p*0.32, 0.5 * (zb + 0.24 + bot_s), pw_h*1.4, 0.64, zb + 0.24 - bot_s, tx_p, ty_p, ox_p, oy_p, 9)
                                # Refined door trim header around open walkable doorway (0.028m proud, 0.055m deep, top = ws1 + 0.075)
                                _add_solid_wall_panel(bmw, ga[0]+ox_p*0.028, ga[1]+oy_p*0.028, gb[0]+ox_p*0.028, gb[1]+oy_p*0.028, ws1-0.015, ws1+0.075, inx, iny, 0.055, 6, 6, 6, True, True, True, True)
                            ct = tb
                        if ct < 0.992:
                            pa = (x0 + dx * ct, y0 + dy * ct)
                            _add_solid_wall_panel(bmw, pa[0], pa[1], x1, y1, zb, ws1, inx, iny, w_thick, ext_fl, 4, 6, cap_left=True)
                else:
                    _add_solid_wall_panel(bmw, x0, y0, x1, y1, z_ground, z_eave, inx, iny, w_thick, ext_mi, 4, 6)

            roof_info = add_realistic_roof(bmr, ring_xy, obx, oby, lu, lv, ux, uy, vx, vy, poly_area, z_eave, z_peak, is_pitched, roof_mi, True, arch=arch_in)
            if want_dormer and roof_info:
                dormer_in += _add_gable_dormer(bmr, bmw, bmg, roof_info, obx, oby, ux, uy, vx, vy, dormer_side, roof_mi,
                                               ext_mi_up if ext_mi_up is not None else ext_mi) > 0
            if style == "tudor" and roof_info and lu > 5.5 and not is_hero_bldg:
                ext_ch = roof_info["rect_ratio"] >= 0.85 and lv >= 5.5 and not ai_fdir and door_on_long_side
                _add_tudor_chimney(bmr, obx, oby, lu, lv, ux, uy, vx, vy, z_ground, z_eave, z_peak, 1.0 if s_hash % 2 == 0 else -1.0, ext_ch, True)
                chimney_cnt += 1
            inner_cnt += 1
        else:
            # Outer FMA 09 & context -> assigned to 4x4 spatial grid chunk with V9 1024px WINDOWED PBR FACADES & REALISTIC ROOFS!
            gx = min(GRID - 1, max(0, int((obx - xmin) / max(xmax - xmin, 1.0) * GRID)))
            gy = min(GRID - 1, max(0, int((oby - ymin) / max(ymax - ymin, 1.0) * GRID)))
            bmw, bmr = chunk_w[gy][gx], chunk_r[gy][gx]
            uv_lay = chunk_uv[gy][gx]
            if is_sf:
                win_mi = (h_hash % 8)  # 0..6 painted Craftsman clapboard + 7 cedar shingle!
                plain_mi = 11 if (h_hash % 2 == 0) else 12
            elif "multi family" in use:
                win_mi = 8 if (h_hash % 4 != 0) else 10
                plain_mi = 13
            else:
                win_mi = 9 if (h_hash % 5 != 0) else 10
                plain_mi = 14
            if arch_sp and "siding_slot" not in ovr:
                win_mi = arch_sp["out"][s_hash % len(arch_sp["out"])]
                plain_mi = arch_sp["plain"][s_hash % len(arch_sp["plain"])]
            bv = [bmw.verts.new((x, y, z_base)) for x, y in ring_xy]
            tv = [bmw.verts.new((x, y, z_eave)) for x, y in ring_xy]
            H_wall = max(2.4, z_eave - z_ground)
            floors_uv = max(1, int(round(H_wall / 3.2)))
            v0_win = ((z_base - z_ground) / H_wall) * floors_uv
            v1_win = float(floors_uv)
            for i in range(n):
                ni = (i + 1) % n
                L_wall = math.hypot(ring_xy[ni][0] - ring_xy[i][0], ring_xy[ni][1] - ring_xy[i][1])
                try:
                    f = bmw.faces.new((bv[i], bv[ni], tv[ni], tv[i]))
                    if L_wall < 2.0 or H_wall < 2.5:
                        f.material_index = plain_mi
                        u0, u1 = 0.0, L_wall * 0.28
                        v0, v1 = (z_base - z_ground) * 0.28, H_wall * 0.28
                    else:
                        f.material_index = win_mi
                        bays = max(1, int(round(L_wall / 3.2)))
                        u0, u1 = 0.0, bays * 0.5   # u = 0, 0.5, 1.0 is ALWAYS solid wall (ZERO clipped windows!)
                        v0, v1 = v0_win, v1_win
                    loops = f.loops
                    loops[0][uv_lay].uv = (u0, v0)
                    loops[1][uv_lay].uv = (u1, v0)
                    loops[2][uv_lay].uv = (u1, v1)
                    loops[3][uv_lay].uv = (u0, v1)
                except ValueError:
                    pass
            # Also enrich outer residential yards out to 1,150m (every 2nd house keeps instance budget lean & fast!)
            if dist_st9 <= 1150.0 and is_sf and lu >= 4.2 and lv >= 4.2 and (outer_cnt % 2 == 0) and point_in_poly_xy(obx, oby, fma9_poly):
                core_house_yards.append((obx, oby, lu, lv, ux, uy, vx, vy, z_ground, is_sf))
            roof_info = add_realistic_roof(bmr, ring_xy, obx, oby, lu, lv, ux, uy, vx, vy, poly_area, z_eave, z_peak, is_pitched, roof_mi, False, arch=arch_out)
            # Craftsman dormers out to 1,150 m inside FMA 09, where the engine and the player actually drive
            if want_dormer and roof_info and win_mi <= 7 and dist_st9 <= 1150.0 and point_in_poly_xy(obx, oby, fma9_poly):
                dormer_out += _add_gable_dormer(bmr, bmw, None, roof_info, obx, oby, ux, uy, vx, vy, dormer_side, roof_mi, win_mi, uv_lay) > 0
            if style == "tudor" and roof_info and lu > 5.5 and not is_hero_bldg:
                ext_ch = roof_info["rect_ratio"] >= 0.85 and lv >= 5.5 and not ai_fdir and door_on_long_side
                _add_tudor_chimney(bmr, obx, oby, lu, lv, ux, uy, vx, vy, z_ground, z_eave, z_peak, 1.0 if s_hash % 2 == 0 else -1.0, ext_ch, False)
                chimney_cnt += 1
            outer_cnt += 1

    col = bpy.context.scene.collection
    def fin(bm, nm, mats, uv_s=0.35, planar_roof_uv=False, keep_existing_uv=False):
        me = bpy.data.meshes.new(nm + "_Mesh"); bm.to_mesh(me); bm.free()
        if keep_existing_uv:
            pass
        elif planar_roof_uv:
            if not me.uv_layers: me.uv_layers.new(name="UVMap")
            uvd = me.uv_layers.active.data; vs = me.vertices
            for poly in me.polygons:
                # Planar XY projection for roof slopes & decks -> crisp unstretched shingles from sky & street!
                if abs(poly.normal.z) > 0.28:
                    for li in poly.loop_indices:
                        co = vs[me.loops[li].vertex_index].co
                        uvd[li].uv = (co.x * uv_s, co.y * uv_s)
                else:
                    nx, ny = abs(poly.normal.x), abs(poly.normal.y)
                    for li in poly.loop_indices:
                        co = vs[me.loops[li].vertex_index].co
                        uvd[li].uv = (co.y * uv_s, co.z * uv_s) if nx >= ny else (co.x * uv_s, co.z * uv_s)
        else:
            _box_project_uvs(me, uv_scale=uv_s)
        for m in mats: me.materials.append(m)
        o = bpy.data.objects.new(nm, me); col.objects.link(o); return o

    in_wall_objs, in_roof_objs = [], []
    for r in range(IGRID):
        for c in range(IGRID):
            if len(in_w[r][c].faces) > 0:
                in_wall_objs.append(fin(in_w[r][c], f"InnerWall_{r}_{c}", wall_mats, 0.38))
            if len(in_g[r][c].faces) > 0:
                in_wall_objs.append(fin(in_g[r][c], f"InnerGlass_{r}_{c}", [m_glass], 0.50))
            if len(in_r[r][c].faces) > 0:
                in_roof_objs.append(fin(in_r[r][c], f"InnerRoof_{r}_{c}", roof_mats, 0.42, planar_roof_uv=True))
    _export_glb(in_wall_objs, OUT_ASSETS / "buildings_inner_v4.glb")
    _export_glb(in_roof_objs, OUT_ASSETS / "buildings_inner_roofs_v4.glb")

    chunk_wall_objs, chunk_roof_objs = [], []
    for r in range(GRID):
        for c in range(GRID):
            if len(chunk_w[r][c].faces) > 0:
                chunk_wall_objs.append(fin(chunk_w[r][c], f"ChunkWall_{r}_{c}", outer_wall_mats, keep_existing_uv=True))
            if len(chunk_r[r][c].faces) > 0:
                chunk_roof_objs.append(fin(chunk_r[r][c], f"ChunkRoof_{r}_{c}", roof_mats, 0.36, planar_roof_uv=True))
    _export_glb(chunk_wall_objs, OUT_ASSETS / "buildings_outer_chunks_v4.glb")
    _export_glb(chunk_roof_objs, OUT_ASSETS / "buildings_outer_roofs_v4.glb")
    print(f"  Built {inner_cnt} V8 ARCHITECTURAL walk-in buildings (9 paint colors, porch railings, {len(gas_meters)} gas + {len(electric_meters)} electric meters, {len(ai_facade_footprints)} AI-facade-flush footprints, {raised_cnt} eaves raised to full storeys) "
          f"+ {outer_cnt} outer buildings in {time.time()-t0:.2f}s!", flush=True)
    print(f"  Wave 7: {hero_cut_cnt} footprints dropped inside V16 hero shell_cuts, {slope_cnt} hillside stem walls sunk to -2.6 m, "
          f"{porch_cnt} era porches ({step_cnt} with grade-founded steps), {dormer_in}+{dormer_out} Craftsman dormers (inner+outer), "
          f"{chimney_cnt} Tudor chimneys", flush=True)
    print("  Wave 7 styles: " + ", ".join(f"{k}={v}" for k, v in sorted(style_cnt.items(), key=lambda kv: -kv[1])), flush=True)
    for nb in ("Buckman", "Sunnyside", "Richmond", "Laurelhurst", "North Tabor", "Mt. Tabor", "South Tabor", "Creston-Kenilworth"):
        row = {st_k: c for (nb_k, st_k), c in nbhd_style.items() if nb_k == nb}
        if row:
            print(f"    {nb:18s} " + ", ".join(f"{k}={v}" for k, v in sorted(row.items(), key=lambda kv: -kv[1])), flush=True)
    return building_obbs, walkin_colliders, gas_meters, electric_meters, core_house_yards, ai_facade_footprints


# =============================================================================
# 4. EXPORT EXACT GPS MULTIMESH INSTANCE TABLES (REAL TREES, PBOT STREETLIGHTS, HYDRANTS, SIGNALS!)
# =============================================================================

def export_v4_multimesh_instances(
    dem: DEMSampler, proj: LocalProjection, fma9_poly: list, study_xy_bounds: tuple,
    bldg_obbs: list, walkin_cols: list, gas_meters: list, electric_meters: list,
    core_house_yards: list, grass_tufts: list, pbot_furniture: dict, power_poles: list,
    ai_facade_footprints: list | None = None
):
    print("\n=== 4. Exporting V8 GPU MultiMesh Tables (Massive Trees, Road-Snapped Streetlights, Power Poles, Street-View Yard Microdetails & HeightMap!) ===", flush=True)
    from collections import defaultdict
    t0 = time.time()
    xmin, ymin, xmax, ymax = study_xy_bounds
    rng = random.Random(2026)

    # Fast Spatial Grid of OSM Street Centerline Samples -> aligns ALL PBOT streetlights over streets + keeps yard props 100% off roadways!
    road_grid = defaultdict(list)
    HW_HRW = {"primary": 7.35, "primary_link": 5.5, "secondary": 6.15, "secondary_link": 4.8,
              "tertiary": 5.35, "tertiary_link": 4.4, "residential": 4.55, "unclassified": 4.55, "living_street": 4.0}
    osm_raw = json.loads((DATA_DIR / "osm_fma9.json").read_text())
    osm_nodes = {el["id"]: proj.ll_to_xy(el["lon"], el["lat"]) for el in osm_raw.get("elements", []) if el.get("type") == "node"}
    for el in osm_raw.get("elements", []):
        if el.get("type") != "way": continue
        hw = (el.get("tags") or {}).get("highway", "")
        if hw not in HW_HRW: continue
        hrw = HW_HRW[hw]
        pts = [osm_nodes[nid] for nid in el.get("nodes", []) if nid in osm_nodes]
        for i in range(len(pts) - 1):
            x0, y0 = pts[i]; x1, y1 = pts[i + 1]
            seg = math.hypot(x1 - x0, y1 - y0)
            n_s = max(1, int(math.ceil(seg / 6.0)))
            for k in range(n_s + 1):
                t = k / float(n_s)
                rx, ry = x0 + (x1 - x0) * t, y0 + (y1 - y0) * t
                if math.hypot(rx, ry) < 2150.0:
                    road_grid[(int(rx // 24), int(ry // 24))].append((rx, ry, hrw))

    def _nearest_road(x: float, y: float):
        gx, gy = int(x // 24), int(y // 24)
        best_d2, best = 1e18, None
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for rx, ry, hrw in road_grid.get((gx + dx, gy + dy), ()):
                    d2 = (x - rx) * (x - rx) + (y - ry) * (y - ry)
                    if d2 < best_d2:
                        best_d2 = d2; best = (rx, ry, hrw, math.sqrt(d2))
        return best

    def _is_yard_clear(x: float, y: float, pad_m: float = 2.6) -> bool:
        if -44.5 <= x <= 14.0 and -14.5 <= y <= 14.5: return False
        if abs(x - (-36.03)) < 8.6 and abs(y) < 1200.0: return False
        nr = _nearest_road(x, y)
        if nr is not None and nr[3] < nr[2] + pad_m:
            return False
        return True

    def _in_porch(x: float, y: float) -> bool:
        """True on a Wave 7 era porch / its steps (walk-in core), where no foundation bush or bark bed may grow."""
        for px, py, tx, ty, hw, hd in PORCH_KEEP_OUT:
            ddx, ddy = x - px, y - py
            if abs(ddx * tx + ddy * ty) <= hw and abs(ddx * ty - ddy * tx) <= hd:
                return True
        return False

    conifers, broadleaves = [], []  # [gx, gy, gz, scale_h, yaw]

    # Hand-curated MASSIVE Station 9 & Chavez Blvd hero block trees (verified from May 2025 Street View!)
    hero_trees_list = [
        (-24.8, -14.8, 14.2, False), (-21.5, -15.5, 11.5, False), (2.5, -14.8, 13.6, False),
        (10.5, -13.5, 14.2, False), (8.8, 15.6, 12.4, False), (-7.5, 16.2, 9.8, False),
        (-48.5, 29.5, 16.5, False), (-49.0, 9.5, 17.5, False), (-50.5, 4.2, 15.5, False),
        (-48.8, -1.8, 22.5, True),  (-48.6, -10.5, 23.0, True), (-49.2, -16.2, 21.5, True),
        (-25.6, 32.0, 14.0, False), (-25.6, 46.0, 15.2, False), (-25.6, 58.0, 14.5, False),
        (-19.5, -42.5, 12.5, True), (-48.5, 43.0, 16.8, False), (-48.5, 53.0, 16.2, False),
        (20.5, 11.5, 22.5, True), (22.5, 2.0, 24.5, True), (19.5, -7.0, 21.5, True), (26.0, -3.5, 23.5, True),
    ]
    # Merge any extra hero_trees + ALL 1:1 micro-details from Street View Mapper (`data/streetview_microdetails.json`)!
    sv_micro = {}
    sv_path = DATA_DIR / "streetview_microdetails.json"
    if sv_path.exists():
        try:
            sv_micro = json.loads(sv_path.read_text())
            print(f"  Loaded 1:1 Street View microdetails from {sv_path.name}!", flush=True)
        except Exception:
            sv_micro = {}
    for ht in sv_micro.get("hero_trees", []):
        if len(ht) >= 4 and abs(float(ht[0]) - (-36.03)) >= 8.4:
            hero_trees_list.append((float(ht[0]), float(ht[1]), float(ht[2]), bool(ht[3])))

    seen_ht = set()
    for bx, by, h, is_con in hero_trees_list:
        cell = (int(bx // 3), int(by // 3))
        if cell in seen_ht: continue
        seen_ht.add(cell)
        tz = dem.sample(bx, by, use_local=(math.hypot(bx, by) < 80.0))
        rec = [round(bx, 1), round(tz - 0.14, 2), round(-by, 1), round(h, 1), round(rng.uniform(0, 6.28), 2)]
        (conifers if is_con else broadleaves).append(rec)

    # Real Portland Urban Forestry Park, Heritage & Street Trees (MASSIVE PNW Canopy + 100% curved-road clear!)
    for fn, max_dist in (("trees_heritage.geojson", 2100), ("trees_park.geojson", 2100), ("trees_street.geojson", 1850)):
        fp = DATA_DIR / fn
        if not fp.exists(): continue
        feats = json.loads(fp.read_text()).get("features", [])
        is_street_file = (fn == "trees_street.geojson")
        for idx_t, feat in enumerate(feats):
            g = feat.get("geometry")
            if not g or g.get("type") != "Point": continue
            x, y = proj.ll_to_xy(*g["coordinates"])
            dist_c = math.hypot(x, y)
            if dist_c > max_dist: continue
            if is_street_file and dist_c > 650.0 and (idx_t % 2 != 0): continue
            if -27.5 <= x <= 15.0 and -14.5 <= y <= 14.5: continue          # Station 9 building & open apron clear!
            if abs(x - (-36.03)) < 8.1 and abs(y) < 300.0: continue          # Station 9 hero Chavez pad clear!
            nr_t = _nearest_road(x, y)
            if nr_t is not None and nr_t[3] < nr_t[2] + 0.90: continue       # ZERO trees in ANY curved road across 4km!
            if not (xmin + 20 <= x <= xmax - 20 and ymin + 20 <= y <= ymax - 20): continue
            props = feat.get("properties", {})
            dbh = float(props.get("diameter") or 16.0)
            ft = (props.get("species_functional_type") or "").lower()
            is_con = ("conifer" in ft) or ("pine" in ft) or ("fir" in ft) or ("cedar" in ft)
            # Real Portland big trees! (Conifers 11-28m, Street/Park Broadleaves 8.5-19.5m!)
            h = max(10.5, min(28.5, 9.5 + dbh * 0.44)) if is_con else max(8.0, min(19.5, 7.2 + dbh * 0.34))
            tz = dem.sample(x, y)
            rec = [round(x, 1), round(tz - 0.14, 2), round(-y, 1), round(h, 1), round(rng.uniform(0, 6.28), 2)]
            if is_con and len(conifers) < 5500:
                conifers.append(rec)
            elif not is_con and len(broadleaves) < 8500:
                broadleaves.append(rec)

    # Real Official PortlandMaps PBOT Streetlights — EVERY cobra-head arm rotated accurately OVER its curved street out to 1,850m!
    streetlights = []
    sl_path = DATA_DIR / "pbot_streetlights.geojson"
    if sl_path.exists():
        raw_sl = []
        for feat in json.loads(sl_path.read_text()).get("features", []):
            g = feat.get("geometry")
            if not g or g.get("type") != "Point": continue
            x, y = proj.ll_to_xy(*g["coordinates"])
            nr_sl = _nearest_road(x, y)
            if nr_sl is not None and nr_sl[3] < nr_sl[2] + 0.30: continue  # Keep EVERY curved road 100% clear!
            d = math.hypot(x, y)
            if d > 1850.0: continue
            raw_sl.append((d, x, y, nr_sl))
        raw_sl.sort(key=lambda t: t[0])
        for d, x, y, nr_sl in raw_sl[:2400]:
            tz = dem.sample(x, y, use_local=(d < 80.0))
            if nr_sl is not None and nr_sl[3] > 0.5:
                yaw_sl = round(math.atan2(-(nr_sl[0] - x), (nr_sl[1] - y)), 2)
            else:
                yaw_sl = 0.0
            streetlights.append([round(x, 1), round(tz, 2), round(-y, 1), round(yaw_sl, 2)])

    # V8 1:1 STREET-VIEW + CORE NEIGHBORHOOD MICRO-DETAILS (Bushes, Flowers, Hedges, Bark Dust, Fences, Stone Walls & Water Meters!)
    yard_keys = (
        "bushes", "flowers_white", "flowers_color", "hedges_boxwood", "hedges_arborvitae",
        "bark_beds", "fences_picket_red", "arbors_red", "fences_cedar_wire",
        "fences_cedar", "fences_chainlink", "retaining_walls"
    )
    yard_out = {k: [] for k in yard_keys}
    water_meters = []

    def _add_yard(key: str, bx: float, by: float, yaw_deg: float, sc: float = 1.0, z_add: float = 0.04):
        tz = dem.sample(bx, by, use_local=(math.hypot(bx, by) < 80.0)) + z_add
        # Blender rotation_z -> Godot rotation_y is IDENTICAL (+yaw CCW around vertical up axis!)
        yard_out[key].append([round(bx, 2), round(tz, 2), round(-by, 2), round(math.radians(yaw_deg), 2), round(sc, 2)])

    # 1. Load ALL 1:1 Street-View-verified micro-details from `data/streetview_microdetails.json`!
    for k in yard_keys:
        z_a = 0.10 if k in ("retaining_walls", "bark_beds") else 0.04
        for item in sv_micro.get(k, []):
            if len(item) >= 3:
                _add_yard(k, float(item[0]), float(item[1]), float(item[2]), float(item[3]) if len(item) > 3 else 1.0, z_a)
    for wm in sv_micro.get("water_meters", []):
        if len(wm) >= 2:
            wx, wy = float(wm[0]), float(wm[1])
            wyaw = math.radians(float(wm[2])) if len(wm) > 2 else 0.0
            water_meters.append([round(wx, 2), round(dem.sample(wx, wy, use_local=(math.hypot(wx, wy) < 80.0)) + 0.15, 2), round(-wy, 2), round(wyaw, 2)])

    # 2. Guaranteed 1:1 Hero Station 9 & Immediate Chavez Block Details (if streetview_microdetails wasn't yet written!)
    if len(yard_out["fences_picket_red"]) == 0:
        # Station 9 South L-Shaped Boxwood Hedge (bldg_01)
        for hx in (-24.6, -22.2, -19.8): _add_yard("hedges_boxwood", hx, -15.2, 0.0, 0.95, 0.08)
        _add_yard("hedges_boxwood", -25.4, -13.6, 90.0, 0.90, 0.08)
        _add_yard("bushes", -26.2, 1.4, 35.0, 1.05, 0.08)
        # 1705 SE 39th Ave: Iconic Red Picket Fence + Red Lattice Arbor + Stone Retaining Wall + White/Pink Flowers!
        for fy in (3.8, 6.2, 11.4, 13.8):
            _add_yard("fences_picket_red", -46.8, fy, 90.0, 1.0, 0.14)
            _add_yard("retaining_walls",   -46.3, fy, 90.0, 1.0, 0.02)
        _add_yard("arbors_red", -46.8, 8.8, 90.0, 1.0, 0.14)
        _add_yard("flowers_color", -47.2, 7.6, 20.0, 1.15, 0.18)
        _add_yard("flowers_white", -47.1, 10.6, 40.0, 1.05, 0.16)
        _add_yard("flowers_white", -47.1, 12.6, 80.0, 0.95, 0.16)
        # 1713 SE 39th Ave: Mossy Stone Retaining Wall + 5 Conical Emerald Arborvitae + White Hydrangea!
        for ay in (-9.6, -7.8, -6.0, -4.2, -2.4):
            _add_yard("hedges_arborvitae", -47.4, ay, 0.0, 0.95, 0.14)
        for wy in (-9.2, -6.8, -4.4, -2.0):
            _add_yard("retaining_walls", -46.3, wy, 90.0, 1.0, 0.02)
        _add_yard("flowers_white", -47.5, -1.2, 15.0, 1.25, 0.14)
        _add_yard("bushes", -49.5, -6.0, 45.0, 1.35, 0.14)
        # 1719 SE 39th Ave: Cedar-Post Hog-Wire Garden Fence!
        for fy in (-20.4, -18.0, -15.6, -13.2):
            _add_yard("fences_cedar_wire", -46.8, fy, 90.0, 1.0, 0.14)
            _add_yard("retaining_walls",   -46.3, fy, 90.0, 1.0, 0.02)
        # 1616 SE 39th (Cesar Apts): Bark Dust Strip + Boxwood Foundation Hedges + Green Shrubs!
        for cy in range(34, 64, 5):
            _add_yard("bark_beds", -27.5, float(cy), 90.0, 1.05, 0.14)
            _add_yard("hedges_boxwood", -22.2, float(cy), 90.0, 0.95, 0.10)
            _add_yard("bushes", -22.5, float(cy) + 2.2, rng.uniform(0, 360), 1.05, 0.10)
        # Laurelhurst Park Chavez Edge: Stone Retaining Wall + Arborvitae Privacy Hedge Row + Bark Dust Island!
        for ly in range(1038, 1086, 3):
            _add_yard("hedges_arborvitae", -47.6, float(ly), 0.0, 1.25, 0.12)
        for ly in range(1038, 1086, 2):
            if ly % 2 == 0:
                _add_yard("retaining_walls", -46.4, float(ly), 90.0, 1.0, 0.02)
        _add_yard("bark_beds", -48.2, 1060.0, 0.0, 1.6, 0.10)

    # 3. Procedurally Enrich Residential Yards out to 1,150m (skipping Chavez hero strip & commercial Hawthorne/Belmont/Division fronts!)
    for (obx, oby, lu, lv, ux, uy, vx, vy, z_g, is_sf) in core_house_yards:
        # Skip immediate Chavez hero strip already hand-mapped 1:1 from Street View
        if -62.0 <= obx <= 15.0 and -65.0 <= oby <= 65.0:
            continue
        # Never place residential picket fences/hedges on commercial Hawthorne, Belmont, or Division shopfronts!
        if not is_sf:
            continue
        if (128.0 <= oby <= 192.0 and -700.0 <= obx <= 400.0):
            continue
        if (622.0 <= oby <= 685.0 and -700.0 <= obx <= 400.0):
            continue
        if (-685.0 <= oby <= -618.0 and -700.0 <= obx <= 450.0):
            continue
        nr = _nearest_road(obx, oby)
        if nr is None or nr[3] > 38.0:
            continue
        # Direction pointing from house center toward its nearest street!
        rx, ry, hrw, rdist = nr
        dx_s, dy_s = (rx - obx) / max(rdist, 0.1), (ry - oby) / max(rdist, 0.1)
        # Sideways tangent parallel to street
        tx_s, ty_s = -dy_s, dx_s
        street_yaw_deg = math.degrees(math.atan2(ty_s, tx_s))
        h_id = int(abs(obx * 11 + oby * 17))

        # Front yard foundation offset (~max(lu,lv)*0.45 + 1.5m toward street!)
        f_off = min(rdist - hrw - 4.2, 0.45 * min(lu, lv) + 1.6)
        if f_off > 1.8:
            fx = obx + dx_s * f_off
            fy = oby + dy_s * f_off
            # Lush PNW foundation bushes + white hydrangeas / colorful flowers + bark dust bed!
            for side_b in (-2.2, 2.2):
                bx_p = fx + tx_s * side_b; by_p = fy + ty_s * side_b
                if _is_yard_clear(bx_p, by_p, 2.4) and not _in_porch(bx_p, by_p):
                    if (h_id % 3 == 0) and side_b > 0:
                        _add_yard("flowers_white", bx_p, by_p, rng.uniform(0, 360), rng.uniform(0.85, 1.15))
                    elif (h_id % 4 == 1) and side_b < 0:
                        _add_yard("flowers_color", bx_p, by_p, rng.uniform(0, 360), rng.uniform(0.85, 1.15))
                    else:
                        _add_yard("bushes", bx_p, by_p, rng.uniform(0, 360), rng.uniform(0.82, 1.22))
            if (h_id % 2 == 0) and _is_yard_clear(fx, fy, 2.4) and not _in_porch(fx, fy):
                _add_yard("bark_beds", fx, fy, street_yaw_deg, rng.uniform(0.85, 1.15), 0.04)

        # Front sidewalk border (fences, low stone retaining wall, or boxwood/arborvitae hedge + Water Bureau curb water meter!)
        sw_d = rdist - hrw - 3.35
        if sw_d > 2.8:
            sx_b = obx + dx_s * sw_d
            sy_b = oby + dy_s * sw_d
            if _is_yard_clear(sx_b, sy_b, 2.2):
                # Flush Portland Water Bureau curb water meter right beside sidewalk!
                wm_x = obx + dx_s * (rdist - hrw - 2.35) + tx_s * 1.4
                wm_y = oby + dy_s * (rdist - hrw - 2.35) + ty_s * 1.4
                water_meters.append([round(wm_x, 2), round(dem.sample(wm_x, wm_y) + 0.15, 2), round(-wm_y, 2), round(math.radians(street_yaw_deg), 2)])
                # Front fence / retaining wall / hedge variety!
                fkind = h_id % 6
                if fkind == 0:
                    for off_t in (-2.4, 2.4):
                        px_f, py_f = sx_b + tx_s * off_t, sy_b + ty_s * off_t
                        if _is_yard_clear(px_f, py_f, 2.0):
                            _add_yard("retaining_walls", px_f, py_f, street_yaw_deg, 1.0, 0.02)
                            _add_yard("hedges_arborvitae" if (h_id % 2 == 0) else "flowers_color", px_f - dx_s * 0.7, py_f - dy_s * 0.7, street_yaw_deg, 0.95)
                elif fkind == 1:
                    for off_t in (-2.4, 2.4):
                        px_f, py_f = sx_b + tx_s * off_t, sy_b + ty_s * off_t
                        if _is_yard_clear(px_f, py_f, 2.0):
                            _add_yard("fences_cedar_wire", px_f, py_f, street_yaw_deg, 1.0, 0.08)
                elif fkind == 2:
                    for off_t in (-2.4, 2.4):
                        px_f, py_f = sx_b + tx_s * off_t, sy_b + ty_s * off_t
                        if _is_yard_clear(px_f, py_f, 2.0):
                            _add_yard("hedges_boxwood", px_f, py_f, street_yaw_deg, 0.95, 0.06)
                elif fkind == 3:
                    for off_t in (-2.4, 2.4):
                        px_f, py_f = sx_b + tx_s * off_t, sy_b + ty_s * off_t
                        if _is_yard_clear(px_f, py_f, 2.0):
                            _add_yard("fences_picket_red", px_f, py_f, street_yaw_deg, 1.0, 0.08)
                # Side-yard 6ft cedar privacy fence between lots!
                if is_sf and (h_id % 3 != 0):
                    sf_x = obx + tx_s * (0.5 * max(lu, lv) + 1.4)
                    sf_y = oby + ty_s * (0.5 * max(lu, lv) + 1.4)
                    if _is_yard_clear(sf_x, sf_y, 3.0):
                        _add_yard("fences_cedar", sf_x, sf_y, street_yaw_deg + 90.0, 1.0, 0.06)

    # Real Official PBOT Traffic Signals!
    signals = []
    sig_path = DATA_DIR / "pbot_signals.geojson"
    if sig_path.exists():
        for feat in json.loads(sig_path.read_text()).get("features", []):
            g = feat.get("geometry")
            if not g or g.get("type") != "Point": continue
            x, y = proj.ll_to_xy(*g["coordinates"])
            if math.hypot(x, y) > 1500.0: continue
            signals.append([round(x, 1), round(dem.sample(x, y), 2), round(-y, 1)])

    # Real Official TriMet Bus Stops!
    stops = []
    st_path = DATA_DIR / "trimet_stops.geojson"
    if st_path.exists():
        for feat in json.loads(st_path.read_text()).get("features", []):
            g = feat.get("geometry")
            if not g or g.get("type") != "Point": continue
            x, y = proj.ll_to_xy(*g["coordinates"])
            if math.hypot(x, y) > 1200.0: continue
            stops.append([round(x, 1), round(dem.sample(x, y), 2), round(-y, 1)])

    # Real Official Fire Hydrants — ALL 641 FMA 09 hydrants (curved-road clear)!
    hyds_3d = []
    for feat in json.loads((DATA_DIR / "hydrants.geojson").read_text()).get("features", []):
        g = feat.get("geometry")
        if not g or g.get("type") != "Point": continue
        x, y = proj.ll_to_xy(*g["coordinates"])
        nr_h = _nearest_road(x, y)
        if nr_h is not None and nr_h[3] < nr_h[2] + 0.35: continue
        if point_in_poly_xy(x, y, fma9_poly):
            hyds_3d.append((math.hypot(x, y), round(x, 1), round(dem.sample(x, y) + 0.14, 2), round(-y, 1)))
    hyds_3d.sort(key=lambda t: t[0])
    hydrants_inst = [[h[1], h[2], h[3]] for h in hyds_3d]

    # 193x193 Continuous USGS DEM HeightMap Grid for Jolt HeightMapShape3D (covers entire 4km x 4km FMA 09!)
    HM_N = 193
    hm_min_x, hm_max_x = -2100.0, 2100.0
    hm_min_z, hm_max_z = -2100.0, 2100.0   # Godot Z = -Blender Y!
    hm_heights = []
    for iz in range(HM_N):
        gz = hm_min_z + (hm_max_z - hm_min_z) * (iz / float(HM_N - 1))
        by = -gz
        for ix in range(HM_N):
            gx = hm_min_x + (hm_max_x - hm_min_x) * (ix / float(HM_N - 1))
            hm_heights.append(round(float(dem.sample(gx, by)), 2))

    out_dict = {
        "conifers": conifers,
        "broadleaves": broadleaves,
        "streetlights": streetlights,
        "power_poles": power_poles,
        "signals": signals,
        "trimet_stops": stops,
        "hydrants_3d": hydrants_inst,
        "building_obbs": bldg_obbs,
        "walkin_colliders": walkin_cols,
        "ai_facade_footprints": ai_facade_footprints or [],
        "gas_meters": gas_meters,
        "electric_meters": electric_meters,
        "water_meters": water_meters,
        "grass_tufts": grass_tufts,
        "signs_stop": pbot_furniture.get("signs_stop", []),
        "signs_speed20": pbot_furniture.get("signs_speed20", []),
        "signs_pedbike": pbot_furniture.get("signs_pedbike", []),
        "signs_streetname": pbot_furniture.get("signs_streetname", []),
        "bike_racks": pbot_furniture.get("bike_racks", []),
        "trimet_poles": pbot_furniture.get("trimet_poles", []),
        "signal_gantries": pbot_furniture.get("signal_gantries", []),
        "dem_heightmap": {
            "n": HM_N,
            "min_x": hm_min_x, "max_x": hm_max_x,
            "min_z": hm_min_z, "max_z": hm_max_z,
            "heights": hm_heights,
        },
    }
    out_dict.update(yard_out)
    out_p = OUT_DATA / "sim_v4_instances.json"
    out_p.write_text(json.dumps(out_dict))
    tot_yard = sum(len(yard_out[k]) for k in yard_keys)
    print(f"  Saved {out_p.name} ({out_p.stat().st_size/1e6:.2f} MB) in {time.time()-t0:.2f}s -> "
          f"{len(conifers)} conifers, {len(broadleaves)} broadleaf, {len(streetlights)} road-snapped streetlights, "
          f"{len(power_poles)} PGE power poles, {len(water_meters)} curb water meters, {len(electric_meters)} electric meters, "
          f"{len(gas_meters)} gas meters, {tot_yard} yard bushes/flowers/bark/fences/walls!", flush=True)


def main():
    buildings_only = "--buildings-only" in sys.argv
    t_all = time.time()
    sa = json.loads((DATA_DIR / "study_area.json").read_text())
    st = sa["station"]
    proj = LocalProjection(st["lat"], st["lon"])
    pb = sa["padded_bbox"]
    study_xy_bounds = (*proj.ll_to_xy(pb[0], pb[1]), *proj.ll_to_xy(pb[2], pb[3]))
    fma9_raw = json.loads((DATA_DIR / "fma9.geojson").read_text())["features"][0]["geometry"]["coordinates"][0]
    fma9_poly = clean_ring_xy([proj.ll_to_xy(c[0], c[1]) for c in fma9_raw], min_edge=0.5)

    if buildings_only:
        dem = DEMSampler(bpy, DATA_DIR / "dem_fma9.tif", proj, DATA_DIR / "dem_station9.tif")
        bldg_obbs, walkin_cols, _gas, _elec, _yards, ai_facade_footprints = build_pbr_chunked_buildings(
            dem, proj, fma9_poly, study_xy_bounds
        )
        out_p = OUT_DATA / "sim_v4_instances.json"
        if out_p.exists():
            cur = json.loads(out_p.read_text())
            cur["building_obbs"] = bldg_obbs
            cur["walkin_colliders"] = walkin_cols
            cur["ai_facade_footprints"] = ai_facade_footprints or []
            out_p.write_text(json.dumps(cur))
            print(
                f"  [--buildings-only] Updated building_obbs ({len(bldg_obbs)}), "
                f"walkin_colliders ({len(walkin_cols)}), ai_facade_footprints ({len(ai_facade_footprints or [])}) "
                f"in {out_p.name} (preserved hydrants/signs/trees/station9) in {time.time()-t_all:.1f}s",
                flush=True,
            )
        return

    from build_v6_pbot_roads_and_streetscape import (
        TerrainMeshSampler,
        build_v7_seamless_roads_and_sidewalks,
        build_pbot_road_markings_glb,
        extract_pbot_street_furniture_tables,
        build_pge_powerlines_and_poles,
    )

    # 1. Upgrade Station 9 (silver bay roof!), Clean Terrain (NO Laurelhurst Parks polygon clipping!) & Landmarks
    terr_obj, hd_obj = export_pbr_upgraded_hero_and_terrain()

    # 2. Construct Exact TerrainMeshSampler directly from rendered terrain mesh vertices BEFORE clearing scene!
    dem = DEMSampler(bpy, DATA_DIR / "dem_fma9.tif", proj, DATA_DIR / "dem_station9.tif")
    tsamp = TerrainMeshSampler(dem, terr_obj, hd_obj)

    # 3. Build Seamless Full-Width Crowned Roads + Curbs + Gutters + Grass Verges + Continuous Sidewalks!
    grass_tufts = build_v7_seamless_roads_and_sidewalks(
        DATA_DIR, SIM_DIR / "textures", OUT_ASSETS / "roads_v7_seamless.glb", OUT_ASSETS / "pbot_sidewalks_v4.glb",
        tsamp, proj, study_xy_bounds, _box_project_uvs, _make_pbr_tex_mat
    )
    build_pbot_road_markings_glb(DATA_DIR, SIM_DIR / "textures", OUT_ASSETS / "pbot_road_markings_v6.glb", tsamp, proj)
    pbot_furniture = extract_pbot_street_furniture_tables(DATA_DIR, tsamp, proj)
    power_poles = build_pge_powerlines_and_poles(DATA_DIR, OUT_ASSETS / "powerlines_fma9_v8.glb", tsamp, proj)
    bldg_obbs, walkin_cols, gas_meters, electric_meters, core_house_yards, ai_facade_footprints = build_pbr_chunked_buildings(dem, proj, fma9_poly, study_xy_bounds)
    export_v4_multimesh_instances(
        dem, proj, fma9_poly, study_xy_bounds, bldg_obbs, walkin_cols,
        gas_meters, electric_meters, core_house_yards, grass_tufts, pbot_furniture, power_poles,
        ai_facade_footprints
    )
    print(f"\n=== V8 GTA-GRADE STREETSCAPE, POWERLINES, 1:1 YARDS & MASSIVE FOREST COMPLETE IN {time.time()-t_all:.1f}s ===", flush=True)


if __name__ == "__main__":
    main()
