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
    ear_clip_triangulate,
    point_in_poly_xy,
    points_in_poly_np,
    make_material,
    build_vectorized_mesh_rot,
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
        "St9_PBR_RoofMembrane":      ("metal_ribbed",  (0.64, 0.67, 0.72), 0.72, 0.45, 0.65),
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
        # Depress HD ortho cleanly -0.22m beneath Station 9's flat hero apron/streetscape pad so ZERO terrain pokes through!
        for v in hd_ortho.data.vertices:
            if -45.5 <= v.co.x <= 18.5 and -24.5 <= v.co.y <= 24.5:
                v.co.z -= 0.22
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

    terr_objs = upgrade_col("03_Terrain_and_HD_Ortho", 0.25) + upgrade_col("06_Roads_WetAsphalt", 0.28) + [
        o for o in upgrade_col("07_Parks_Water_UrbanForest", 0.20) if o.name.startswith(("Parks_", "Water_"))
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

    m_sf_siding = _make_lap_siding_mat("V6_Bldg_CraftsmanCream", (0.88, 0.84, 0.74))
    m_sf_sage   = _make_lap_siding_mat("V6_Bldg_CraftsmanSage",  (0.56, 0.68, 0.58))
    m_sf_ochre  = _make_lap_siding_mat("V6_Bldg_CraftsmanOchre", (0.82, 0.70, 0.52))
    m_sf_slate  = _make_lap_siding_mat("V6_Bldg_CraftsmanBlue",  (0.52, 0.60, 0.68))
    m_mf_stucco = _make_pbr_tex_mat("V4_Bldg_MF_SlateBlue",   "plaster_wall", (0.64, 0.70, 0.76), 0.90, 0.0, 0.55)
    m_cm_brick  = _make_pbr_tex_mat("V4_Bldg_Comm_Brick",     "brick_red",    (0.88, 0.74, 0.66), 0.92, 0.0, 0.85)
    m_int_wall  = _make_pbr_tex_mat("V4_Bldg_Int_Drywall",    "plaster_wall", (0.91, 0.89, 0.84), 0.95, 0.0, 0.28)
    m_int_floor = _make_pbr_tex_mat("V4_Bldg_Int_Oak",        "oak_floor",    (0.88, 0.82, 0.73), 0.78, 0.0, 0.60)
    m_trim_wh   = make_material(bpy, "V5_Bldg_WindowTrim",    (0.94, 0.93, 0.90), roughness=0.45)
    m_found_c   = _make_pbr_tex_mat("V6_Bldg_FoundationConc", "concrete_walk", (0.66, 0.65, 0.62), 0.94, 0.0, 0.75)
    m_door_wood = make_material(bpy, "V6_Bldg_FrontDoorWood", (0.36, 0.16, 0.09), roughness=0.42)
    m_awning    = make_material(bpy, "V6_Bldg_AwningForest",  (0.11, 0.26, 0.18), roughness=0.78)
    m_glass     = make_material(bpy, "V4_Bldg_Glass", (0.09, 0.16, 0.24), roughness=0.05, metallic=0.28, alpha=0.38)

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

    wall_mats = [m_sf_siding, m_sf_sage, m_mf_stucco, m_cm_brick, m_int_wall, m_int_floor, m_trim_wh, m_sf_ochre, m_sf_slate, m_found_c, m_door_wood, m_awning]
    roof_mats = [m_sh_char, m_sh_cedar, m_sh_slate, m_flat_epdm, m_flat_grav, m_fascia, m_chimney, m_hvac]

    # Spatial 4x4 grid for BOTH inner walk-in buildings AND outer FMA 09 buildings -> instant frustum culling!
    IGRID = 4
    in_w = [[bmesh.new() for _ in range(IGRID)] for _ in range(IGRID)]
    in_g = [[bmesh.new() for _ in range(IGRID)] for _ in range(IGRID)]
    in_r = [[bmesh.new() for _ in range(IGRID)] for _ in range(IGRID)]
    GRID = 4
    chunk_w = [[bmesh.new() for _ in range(GRID)] for _ in range(GRID)]
    chunk_r = [[bmesh.new() for _ in range(GRID)] for _ in range(GRID)]

    furniture_list = []
    building_obbs = []      # ALL FMA 09 buildings: [gx, gz, lu, lv, yaw_godot, y_bot, y_top]
    walkin_colliders = []   # Nearest walk-in buildings with 4 solid wall slabs + open front doorway!
    gas_meters = []         # NW Natural Gas Meter & Yellow Shutoff Valve GPS coords on core building sides!

    def _add_box_r(bm_r, cx, cy, cz, sx, sy, sz, ux, uy, vx, vy, mi):
        hx, hy, hz = sx * 0.5, sy * 0.5, sz * 0.5
        pts_l = [(-hx,-hy,-hz),(hx,-hy,-hz),(hx,hy,-hz),(-hx,hy,-hz),(-hx,-hy,hz),(hx,-hy,hz),(hx,hy,hz),(-hx,hy,hz)]
        vs = [bm_r.verts.new((cx + pu * ux + pv * vx, cy + pu * uy + pv * vy, cz + pz)) for pu, pv, pz in pts_l]
        for fids in ((0,3,2,1),(4,5,6,7),(0,1,5,4),(2,3,7,6),(1,2,6,5),(3,0,4,7)):
            try: bm_r.faces.new((vs[fids[0]], vs[fids[1]], vs[fids[2]], vs[fids[3]])).material_index = mi
            except ValueError: pass

    def add_realistic_roof(bm_r, ring_xy, obx, oby, lu, lv, ux, uy, vx, vy, poly_area, z_eave, z_peak, is_pitched, roof_mi, is_detailed):
        n = len(ring_xy)
        if is_pitched:
            # REAL ARCHITECTURAL HIPPED / GABLED OVERHANGING ROOF (NO pointy pyramid cones!)
            eave_ov = 0.42 if is_detailed else 0.32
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
                hip_inset = min(hu * 0.45, hv * 0.72) if (int(abs(obx * 7 + oby * 11)) % 3 != 0) else 0.08
                r_u = max(0.25, hu - hip_inset)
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
                # Realistic Portland Brick Chimney on ~55% of detailed Craftsman roofs!
                if is_detailed and (int(abs(obx * 13 + oby * 5)) % 10 < 6) and lu > 6.5:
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
            if is_detailed or poly_area > 180.0:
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
                # Realistic 3D Rooftop Mechanical HVAC Units on detailed / large commercial roofs!
                if (is_detailed and poly_area > 110.0) or poly_area > 420.0:
                    n_hvac = min(4 if is_detailed else 2, max(1, int(poly_area / 240.0)))
                    for hi in range(n_hvac):
                        fu = (((hi + 0.5) / n_hvac) - 0.5) * lu * 0.56
                        fv = (0.18 if (hi % 2 == 0) else -0.18) * lv
                        hx_w = obx + fu * ux + fv * vx
                        hy_w = oby + fu * uy + fv * vy
                        if point_in_poly_xy(hx_w, hy_w, in_ring):
                            uw = 2.1 if (hi == 0 and poly_area > 350.0) else 1.45
                            vw = 1.6 if (hi == 0 and poly_area > 350.0) else 1.15
                            hh = 1.25 if (hi == 0 and poly_area > 350.0) else 0.78
                            _add_box_r(bm_r, hx_w, hy_w, z_eave + 0.04 + hh * 0.5, uw, vw, hh, ux, uy, vx, vy, 7)
                            _add_box_r(bm_r, hx_w, hy_w, z_eave + 0.04 + hh + 0.04, uw * 0.92, vw * 0.92, 0.08, ux, uy, vx, vy, 5)

    inner_cnt, outer_cnt = 0, 0
    for feat in feats:
        if feat.get("id") in excluded: continue
        g = feat.get("geometry")
        if not g or g.get("type") != "Polygon": continue
        ring_xy = clean_ring_xy([proj.ll_to_xy(c[0], c[1]) for c in g["coordinates"][0]], min_edge=0.28)
        if len(ring_xy) < 3: continue
        ring_xy = _ensure_ccw(ring_xy)
        cx = sum(x for x, y in ring_xy) / len(ring_xy); cy = sum(y for x, y in ring_xy) / len(ring_xy)
        if -27.0 <= cx <= 5.0 and -10.0 <= cy <= 16.0: continue
        if any(not (xmin + 10 <= vx <= xmax - 10 and ymin + 10 <= vy <= ymax - 10) for vx, vy in ring_xy): continue

        p = feat.get("properties", {})
        avg_h_ft, max_h_ft, stories = p.get("AVG_HEIGHT"), p.get("MAX_HEIGHT"), p.get("NUM_STORY")
        avg_h = float(avg_h_ft) * FT_TO_M if (avg_h_ft and avg_h_ft > 3.0) else (float(stories) * 3.2 if (stories and stories > 0) else 5.0)
        max_h = min(float(max_h_ft) * FT_TO_M if (max_h_ft and max_h_ft > 3.0) else avg_h, avg_h + 6.5)
        roof_type = (p.get("ROOF_TYPE") or "").lower()
        use = (p.get("BLDG_USE") or "").lower()
        is_sf = ("single family" in use) or ("residential" in use and "multi" not in use)
        is_pitched = ("pitch" in roof_type or "shingle" in roof_type or (is_sf and max_h <= 11.5)) and max_h >= 3.2
        z_eave_h = max(2.8, avg_h * 0.88) if is_pitched else max(3.0, avg_h)
        z_peak_h = max(z_eave_h + 1.35, min(max_h + 0.5, z_eave_h + 3.6)) if is_pitched else z_eave_h
        corner_zs = [dem.sample(x, y) for x, y in ring_xy]
        z_ground = sum(corner_zs) / len(corner_zs)
        z_base = min(corner_zs) - 2.2
        z_eave, z_peak = z_ground + z_eave_h, z_ground + z_peak_h

        h_hash = int(abs(cx * 3.7 + cy * 7.3))
        bldg_id_str = str(p.get("BLDG_ID") or feat.get("id"))
        ovr = bldg_overrides.get(bldg_id_str, {})
        if is_sf:
            # 4 authentic Portland Craftsman clapboard siding palettes (or explicit override palette!)
            sf_palette = (0, 1, 7, 8)
            ext_mi = int(ovr.get("siding_slot", sf_palette[h_hash % 4]))
            roof_mi = int(ovr.get("roof_slot", h_hash % 3))
        elif "multi family" in use:
            ext_mi = int(ovr.get("siding_slot", 2 if (h_hash % 3 != 0) else 3))
            roof_mi = int(ovr.get("roof_slot", (h_hash % 3) if is_pitched else (3 if (h_hash % 2 == 0) else 4)))
        else:
            ext_mi = int(ovr.get("siding_slot", 3))
            roof_mi = int(ovr.get("roof_slot", (h_hash % 3) if is_pitched else (3 if (h_hash % 2 == 0) else 4)))

        obx, oby, lu, lv, ux, uy, vx, vy, best_edge, poly_area = _compute_obb(ring_xy)
        # Convert OBB yaw from Blender (+X=E, +Y=N) to Godot (+X=E, -Z=N): direction (ux, 0, -uy) -> rotation_y = atan2(uy, ux)
        yaw_godot = math.atan2(uy, ux)
        dist_st9 = math.hypot(obx, oby)
        n = len(ring_xy)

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

            st_n = max(1, min(5, int(stories) if (stories and stories > 0) else int(round((z_eave - z_ground) / 3.1))))
            sh = max(2.6, (z_eave - z_ground) / st_n)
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
            # Mount NW Natural Gas Meter & Yellow Shutoff Valve cleanly on side foundation wall for buildings within 240m!
            if dist_st9 < 240.0 and n >= 3:
                gm_edge = (best_edge + 1) % n
                gx0, gy0 = ring_xy[gm_edge]; gx1, gy1 = ring_xy[(gm_edge + 1) % n]
                gmx, gmy = 0.5 * (gx0 + gx1), 0.5 * (gy0 + gy1)
                gdx, gdy = gx1 - gx0, gy1 - gy0
                gl = max(math.hypot(gdx, gdy), 1e-4)
                # Outward normal (+gdy/gl, -gdx/gl) -> offset 0.06m outside wall; yaw faces outward!
                gnx, gny = gdy / gl, -gdx / gl
                gyaw_godot = math.atan2(-gnx, gny)
                gas_meters.append([round(gmx + gnx * 0.04, 2), round(z_ground + 0.02, 2), round(-(gmy + gny * 0.04), 2), round(gyaw_godot, 2)])

            # Interior hardwood floors + solid top ceiling slab (NEVER see sky from inside!)
            inset = [(obx + (x - obx) * 0.92, oby + (y - oby) * 0.92) for x, y in ring_xy]
            tris = ear_clip_triangulate(inset)
            for fl in range(st_n):
                zf = z_ground + fl * sh + 0.08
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
            for i in range(n):
                ni = (i + 1) % n
                x0, y0 = ring_xy[i]; x1, y1 = ring_xy[ni]
                dx, dy = x1 - x0, y1 - y0
                elen = math.hypot(dx, dy)
                if elen < 0.2: continue
                # CCW polygon -> inward normal is (-dy/elen, +dx/elen)!
                inx, iny = -dy / elen, dx / elen
                if elen >= 3.0:
                    n_w = max(1, min(4, int(elen / 4.2)))
                    for fl in range(st_n):
                        zb = z_ground + fl * sh; zt = z_ground + (fl + 1) * sh
                        ws0, ws1 = zb + sh * 0.28, zb + sh * 0.78
                        door_wall = (fl == 0 and i == best_edge)
                        # Top lintel band above windows/door
                        _add_solid_wall_panel(bmw, x0, y0, x1, y1, ws1, zt, inx, iny, w_thick, ext_mi, 4, 6, cap_bot=True)
                        ct = 0.0
                        for wi in range(n_w):
                            tc = (wi + 0.5) / n_w
                            hw = min(0.22 / n_w * 1.35, 0.68 / max(elen, 0.1))
                            ta, tb = max(ct + 0.05, tc - hw), min(0.95, tc + hw)
                            if ta > ct + 0.008:
                                pa = (x0 + dx * ct, y0 + dy * ct); pb = (x0 + dx * ta, y0 + dy * ta)
                                _add_solid_wall_panel(bmw, pa[0], pa[1], pb[0], pb[1], zb, ws1, inx, iny, w_thick, ext_mi, 4, 6, cap_right=True)
                            ga = (x0 + dx * ta, y0 + dy * ta); gb = (x0 + dx * tb, y0 + dy * tb)
                            if not (door_wall and wi == 0):
                                # Solid spandrel below window + recessed 3D sill + crisp WHITE Craftsman window frame/mullions + glass!
                                _add_solid_wall_panel(bmw, ga[0], ga[1], gb[0], gb[1], zb, ws0, inx, iny, w_thick, ext_mi, 4, 6, cap_top=True)
                                # Projecting crisp white exterior window sill + top casing + center horizontal sash rail!
                                wx_o, wy_o = -inx * 0.075, -iny * 0.075
                                _add_solid_wall_panel(bmw, ga[0]+wx_o, ga[1]+wy_o, gb[0]+wx_o, gb[1]+wy_o, ws0-0.08, ws0+0.02, inx, iny, 0.11, 6, 6, 6, True, True, True, True)
                                _add_solid_wall_panel(bmw, ga[0]+wx_o, ga[1]+wy_o, gb[0]+wx_o, gb[1]+wy_o, ws1-0.02, ws1+0.09, inx, iny, 0.10, 6, 6, 6, True, True, True, True)
                                w_mid = 0.5 * (ws0 + ws1)
                                _add_solid_wall_panel(bmw, ga[0]-inx*0.03, ga[1]-iny*0.03, gb[0]-inx*0.03, gb[1]-iny*0.03, w_mid-0.03, w_mid+0.03, inx, iny, 0.08, 6, 6, 6)
                                gx0, gy0 = ga[0] + inx * (w_thick * 0.5), ga[1] + iny * (w_thick * 0.5)
                                gx1, gy1 = gb[0] + inx * (w_thick * 0.5), gb[1] + iny * (w_thick * 0.5)
                                try:
                                    bmg.faces.new((bmg.verts.new((gx0,gy0,ws0)), bmg.verts.new((gx1,gy1,ws0)),
                                                   bmg.verts.new((gx1,gy1,ws1)), bmg.verts.new((gx0,gy0,ws1)))).material_index = 0
                                    bmg.faces.new((bmg.verts.new((gx1,gy1,ws0)), bmg.verts.new((gx0,gy0,ws0)),
                                                   bmg.verts.new((gx0,gy0,ws1)), bmg.verts.new((gx1,gy1,ws1)))).material_index = 0
                                except ValueError: pass
                            else:
                                # AUTHENTIC PORTLAND FRONT ENTRY PORCH: Concrete steps + Porch awning/canopy + Twin Craftsman Columns!
                                ox_p, oy_p = -inx, -iny
                                pmx, pmy = 0.5 * (ga[0] + gb[0]), 0.5 * (ga[1] + gb[1])
                                tx_p, ty_p = dx / elen, dy / elen
                                pw_h = max(0.85, math.hypot(gb[0]-ga[0], gb[1]-ga[1]) * 0.72)
                                pd_p = 1.15
                                # Concrete entry stoop + steps (mi=9)
                                _add_box_r(bmw, pmx + ox_p*(pd_p*0.5), pmy + oy_p*(pd_p*0.5), zb + 0.14, pw_h*2.0, pd_p, 0.28, tx_p, ty_p, ox_p, oy_p, 9)
                                # Overhanging Porch Canopy (Craftsman roof/awning mi=11 or trim mi=6)
                                can_mi = 11 if not is_sf else 6
                                _add_box_r(bmw, pmx + ox_p*(pd_p*0.55), pmy + oy_p*(pd_p*0.55), ws1 + 0.14, pw_h*2.15, pd_p + 0.22, 0.18, tx_p, ty_p, ox_p, oy_p, can_mi)
                                # Twin Square White Porch Columns flanking entry steps!
                                if is_sf:
                                    for side_c in (-0.82, 0.82):
                                        cx_c = pmx + tx_p * (pw_h * side_c) + ox_p * (pd_p - 0.14)
                                        cy_c = pmy + ty_p * (pw_h * side_c) + oy_p * (pd_p - 0.14)
                                        _add_box_r(bmw, cx_c, cy_c, zb + 0.28 + (ws1 - zb - 0.20)*0.5, 0.16, 0.16, max(1.2, ws1 - zb - 0.20), tx_p, ty_p, ox_p, oy_p, 6)
                                # White door trim casing around open walkable doorway
                                _add_solid_wall_panel(bmw, ga[0]+ox_p*0.07, ga[1]+oy_p*0.07, gb[0]+ox_p*0.07, gb[1]+oy_p*0.07, ws1-0.03, ws1+0.11, inx, iny, 0.11, 6, 6, 6, True, True, True, True)
                            ct = tb
                        if ct < 0.992:
                            pa = (x0 + dx * ct, y0 + dy * ct)
                            _add_solid_wall_panel(bmw, pa[0], pa[1], x1, y1, zb, ws1, inx, iny, w_thick, ext_mi, 4, 6, cap_left=True)
                else:
                    _add_solid_wall_panel(bmw, x0, y0, x1, y1, z_ground, z_eave, inx, iny, w_thick, ext_mi, 4, 6)

            add_realistic_roof(bmr, ring_xy, obx, oby, lu, lv, ux, uy, vx, vy, poly_area, z_eave, z_peak, is_pitched, roof_mi, True)
            inner_cnt += 1
        else:
            # Outer FMA 09 & context -> assigned to 4x4 spatial grid chunk with REALISTIC ROOFS!
            gx = min(GRID - 1, max(0, int((obx - xmin) / max(xmax - xmin, 1.0) * GRID)))
            gy = min(GRID - 1, max(0, int((oby - ymin) / max(ymax - ymin, 1.0) * GRID)))
            bmw, bmr = chunk_w[gy][gx], chunk_r[gy][gx]
            bv = [bmw.verts.new((x, y, z_base)) for x, y in ring_xy]
            tv = [bmw.verts.new((x, y, z_eave)) for x, y in ring_xy]
            for i in range(n):
                ni = (i + 1) % n
                try: bmw.faces.new((bv[i], bv[ni], tv[ni], tv[i])).material_index = ext_mi
                except ValueError: pass
            add_realistic_roof(bmr, ring_xy, obx, oby, lu, lv, ux, uy, vx, vy, poly_area, z_eave, z_peak, is_pitched, roof_mi, False)
            outer_cnt += 1

    col = bpy.context.scene.collection
    def fin(bm, nm, mats, uv_s=0.35, planar_roof_uv=False):
        me = bpy.data.meshes.new(nm + "_Mesh"); bm.to_mesh(me); bm.free()
        if planar_roof_uv:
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
    outer_wall_mats = [m_sf_siding, m_sf_sage, m_mf_stucco, m_cm_brick, m_int_wall, m_int_floor, m_trim_wh, m_sf_ochre, m_sf_slate]
    for r in range(GRID):
        for c in range(GRID):
            if len(chunk_w[r][c].faces) > 0:
                chunk_wall_objs.append(fin(chunk_w[r][c], f"ChunkWall_{r}_{c}", outer_wall_mats, 0.25))
            if len(chunk_r[r][c].faces) > 0:
                chunk_roof_objs.append(fin(chunk_r[r][c], f"ChunkRoof_{r}_{c}", roof_mats, 0.36, planar_roof_uv=True))
    _export_glb(chunk_wall_objs, OUT_ASSETS / "buildings_outer_chunks_v4.glb")
    _export_glb(chunk_roof_objs, OUT_ASSETS / "buildings_outer_roofs_v4.glb")
    print(f"  Built {inner_cnt} V6 ARCHITECTURAL walk-in buildings (lap siding, window frames, porches, {len(gas_meters)} NW Natural gas meters) "
          f"+ {outer_cnt} outer buildings in {time.time()-t0:.2f}s!", flush=True)
    return building_obbs, walkin_colliders, gas_meters


# =============================================================================
# 4. EXPORT EXACT GPS MULTIMESH INSTANCE TABLES (REAL TREES, PBOT STREETLIGHTS, HYDRANTS, SIGNALS!)
# =============================================================================

def export_v4_multimesh_instances(dem: DEMSampler, proj: LocalProjection, fma9_poly: list, study_xy_bounds: tuple, bldg_obbs: list, walkin_cols: list, gas_meters: list, grass_tufts: list, pbot_furniture: dict):
    print("\n=== 4. Exporting GPU MultiMesh Tables + OBB/Walk-In Colliders + 193x193 Jolt DEM HeightMap ===", flush=True)
    t0 = time.time()
    xmin, ymin, xmax, ymax = study_xy_bounds
    rng = random.Random(2026)

    conifers, broadleaves = [], []  # [gx, gy, gz, scale_h, yaw]

    # Hand-curated mature Station 9 hero block trees (exact GPS / aerial positions!)
    for bx, by, h, is_con in (
        (-27.8, -11.8, 8.2, False), (-21.5, -13.2, 8.8, False), (2.5, -12.8, 10.6, False),
        (10.5, -12.5, 11.2, False), (8.8, 15.6, 9.4, False), (-7.5, 16.2, 6.8, False),
        (-48.5, 29.5, 11.8, False), (-47.5, -6.5, 9.8, False), (-2.5, 36.0, 8.5, False), (-2.0, 44.0, 9.2, False),
        (20.5, 11.5, 18.5, True), (22.5, 2.0, 20.0, True), (19.5, -7.0, 17.5, True), (26.0, -3.5, 19.5, True),
    ):
        tz = dem.sample(bx, by, use_local=True)
        rec = [round(bx, 1), round(tz - 0.12, 2), round(-by, 1), round(h, 1), round(rng.uniform(0, 6.28), 2)]
        (conifers if is_con else broadleaves).append(rec)

    # Real Portland Urban Forestry Park & Street & Heritage Trees!
    for fn, max_dist, stride in (("trees_heritage.geojson", 2000, 1), ("trees_park.geojson", 2000, 1), ("trees_street.geojson", 1200, 2)):
        fp = DATA_DIR / fn
        if not fp.exists(): continue
        feats = json.loads(fp.read_text()).get("features", [])
        for idx_t, feat in enumerate(feats):
            if idx_t % stride != 0: continue
            g = feat.get("geometry")
            if not g or g.get("type") != "Point": continue
            x, y = proj.ll_to_xy(*g["coordinates"])
            if -58.0 <= x <= 32.0 and -35.0 <= y <= 72.0: continue
            if abs(x - (-36.03)) < 7.2 and abs(y) < 420.0: continue  # Keep Chavez Blvd lanes 100% clear!
            if math.hypot(x, y) > max_dist: continue
            if not (xmin + 20 <= x <= xmax - 20 and ymin + 20 <= y <= ymax - 20): continue
            props = feat.get("properties", {})
            dbh = float(props.get("diameter") or 14.0)
            ft = (props.get("species_functional_type") or "").lower()
            is_con = ("conifer" in ft) or ("pine" in ft) or ("fir" in ft)
            h = max(7.0, min(24.0, 6.5 + dbh * 0.35)) if is_con else max(5.5, min(16.0, 4.8 + dbh * 0.28))
            tz = dem.sample(x, y)
            rec = [round(x, 1), round(tz - 0.12, 2), round(-y, 1), round(h, 1), round(rng.uniform(0, 6.28), 2)]
            if is_con and len(conifers) < 3500:
                conifers.append(rec)
            elif not is_con and len(broadleaves) < 4800:
                broadleaves.append(rec)

    # Real Official PortlandMaps PBOT Streetlights (oriented perpendicular to Chavez Blvd where along Chavez!)
    streetlights = []
    sl_path = DATA_DIR / "pbot_streetlights.geojson"
    if sl_path.exists():
        raw_sl = []
        for feat in json.loads(sl_path.read_text()).get("features", []):
            g = feat.get("geometry")
            if not g or g.get("type") != "Point": continue
            x, y = proj.ll_to_xy(*g["coordinates"])
            if abs(x - (-36.03)) < 6.5 and abs(y) < 420.0: continue  # Keep Chavez roadway clear!
            d = math.hypot(x, y)
            if d > 1100.0: continue
            raw_sl.append((d, x, y))
        raw_sl.sort(key=lambda t: t[0])
        for d, x, y in raw_sl[:950]:
            tz = dem.sample(x, y, use_local=(d < 80.0))
            # Point cobra-head mast arm cleanly over Chavez Blvd if near Chavez!
            if abs(x - (-36.03)) < 14.0:
                yaw_sl = math.pi * 0.5 if x < -36.03 else -math.pi * 0.5
            else:
                yaw_sl = round(rng.uniform(0, 6.28), 2)
            streetlights.append([round(x, 1), round(tz, 2), round(-y, 1), round(yaw_sl, 2)])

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

    # Real Official Fire Hydrants (sorted by distance to Station 9 for nearby 3D MultiMesh!)
    hyds_3d = []
    for feat in json.loads((DATA_DIR / "hydrants.geojson").read_text()).get("features", []):
        g = feat.get("geometry")
        if not g or g.get("type") != "Point": continue
        x, y = proj.ll_to_xy(*g["coordinates"])
        if abs(x - (-36.03)) < 6.4 and abs(y) < 420.0: continue
        if point_in_poly_xy(x, y, fma9_poly):
            hyds_3d.append((math.hypot(x, y), round(x, 1), round(dem.sample(x, y) + 0.14, 2), round(-y, 1)))
    hyds_3d.sort(key=lambda t: t[0])
    hydrants_inst = [[h[1], h[2], h[3]] for h in hyds_3d[:320]]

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

    out_p = OUT_DATA / "sim_v4_instances.json"
    out_p.write_text(json.dumps({
        "conifers": conifers,
        "broadleaves": broadleaves,
        "streetlights": streetlights,
        "signals": signals,
        "trimet_stops": stops,
        "hydrants_3d": hydrants_inst,
        "building_obbs": bldg_obbs,
        "walkin_colliders": walkin_cols,
        "gas_meters": gas_meters,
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
    }))
    print(f"  Saved {out_p.name} ({out_p.stat().st_size/1e6:.2f} MB) in {time.time()-t0:.2f}s -> "
          f"{len(conifers)} conifers, {len(broadleaves)} broadleaf, {len(streetlights)} streetlights, "
          f"{len(grass_tufts)} 3D grass tufts, {len(gas_meters)} NW Natural gas meters, "
          f"{len(pbot_furniture.get('signs_stop',[]))} STOP signs, {len(pbot_furniture.get('signs_streetname',[]))} street-name signs, "
          f"{len(pbot_furniture.get('bike_racks',[]))} bike racks, {len(pbot_furniture.get('trimet_poles',[]))} TriMet poles!", flush=True)


def main():
    from build_v6_pbot_roads_and_streetscape import (
        build_pbot_road_markings_glb,
        build_pbot_curbs_sidewalks_bioswales_glb,
        extract_pbot_street_furniture_tables,
    )
    t_all = time.time()
    sa = json.loads((DATA_DIR / "study_area.json").read_text())
    st = sa["station"]
    proj = LocalProjection(st["lat"], st["lon"])
    pb = sa["padded_bbox"]
    study_xy_bounds = (*proj.ll_to_xy(pb[0], pb[1]), *proj.ll_to_xy(pb[2], pb[3]))
    fma9_raw = json.loads((DATA_DIR / "fma9.geojson").read_text())["features"][0]["geometry"]["coordinates"][0]
    fma9_poly = clean_ring_xy([proj.ll_to_xy(c[0], c[1]) for c in fma9_raw], min_edge=0.5)

    # 1. Upgrade Station 9, Terrain, Roads & Landmarks with Real Poly Haven PBR Maps & ZERO Z-Fighting
    export_pbr_upgraded_hero_and_terrain()

    # 2. Load DEM cleanly for 1:1 Official PBOT Road Markings, Curbs/Sidewalks/Bioswales, Architectural Buildings & MultiMesh!
    _clear_scene()
    dem = DEMSampler(bpy, DATA_DIR / "dem_fma9.tif", proj, DATA_DIR / "dem_station9.tif")
    build_pbot_road_markings_glb(DATA_DIR, SIM_DIR / "textures", OUT_ASSETS / "pbot_road_markings_v6.glb", dem, proj)
    grass_tufts = build_pbot_curbs_sidewalks_bioswales_glb(
        DATA_DIR, AAA_TEX, SIM_DIR / "textures", OUT_ASSETS / "pbot_sidewalks_v4.glb", dem, proj, _box_project_uvs, _make_pbr_tex_mat
    )
    pbot_furniture = extract_pbot_street_furniture_tables(DATA_DIR, dem, proj)
    bldg_obbs, walkin_cols, gas_meters = build_pbr_chunked_buildings(dem, proj, fma9_poly, study_xy_bounds)
    export_v4_multimesh_instances(dem, proj, fma9_poly, study_xy_bounds, bldg_obbs, walkin_cols, gas_meters, grass_tufts, pbot_furniture)
    print(f"\n=== V6 1:1 PBOT ROADS, GRASS/DIRT STREETSCAPE & ARCHITECTURAL BUILDINGS COMPLETE IN {time.time()-t_all:.1f}s ===", flush=True)


if __name__ == "__main__":
    main()
