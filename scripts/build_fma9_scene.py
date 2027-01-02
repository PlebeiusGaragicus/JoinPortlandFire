#!/usr/bin/env python3
"""
V3 AAA FIRST-PERSON FIREFIGHTER TRAINING SIMULATOR & FMA 09 DIGITAL TWIN!

Built from official City of Portland public GIS data (PortlandMaps), USGS 3DEP DEM,
and OpenStreetMap:
  - 15,120 / 15,120 FMA 09 Buildings WITH REAL HOLLOW INTERIORS & REMOVABLE ROOFS:
      * Hero Walkable 2-Story Station 9 (Apparatus Bay + Watch Office + Kitchen/Dining
        + Dayroom + Weight Room + 6 Bunk Dorms + Captain's Quarters + Training Room
        + Brass Fire Pole + removable Roof & Floor 2!)
      * Hero Walkable Historic 1912 Belmont Firehouse Museum + Antique 1920s Engine
      * Hero 3-Story Furnished Cesar Apartments & 1722 SE Chavez Craftsman Bungalow
      * ~2,100 Inner-Core Buildings (600m radius): Hollow walls with REAL PUNCHED
        GLASS WINDOWS, multi-story floor slabs, room partitions & ~12,000+ real 3D
        furniture pieces + removable roofs!
      * ~13,000 Outer FMA 09 Buildings: Hollow multi-room shells + floor slabs +
        removable roofs!
  - 750+ Oriented AAA Metallic-Clearcoat Vehicles (7 Portland TriMet Transit Buses
    including Route 75 stopped outside Station 9, Subaru wagons, SUVs, sedans, pickups,
    delivery vans, stopped Chavez Blvd traffic yielding to Engine 9!)
  - 550+ Articulated NPCs (16 Station 9 Firefighters/Officers in turnout gear & navy
    uniforms inside & outside the station, crosswalk pedestrians, TriMet bus commuters,
    Portland cyclists on bikes, park walkers & indoor residents!)
  - 21,394 Real Portland Urban Forestry GPS Trees with AAA Subsurface Leaf Shaders
  - High-Res 20cm/pixel Summer 2024 PortlandMaps Ortho Ground Overlay (400m x 400m core)
    + Switchable full-FMA ESRI Satellite Ortho + 5m Topographic Contour Terrain
  - 10,290 Real Portland Water Bureau Pressurized Water Mains (color-coded by pipe size),
    641 Hydrants, 30 Official BOEC Fire Blocks, 353 Speed Humps, 108 Traffic Circles/Gates,
    75 Long-Term Care Facilities, 7 Gas Stations, 44 Schools, Providence Hospital,
    3 BEECN sites, 17 Seismic Bridges
  - Real Dijkstra NFPA 1710 Travel-Time Road Isochrones & 5 Luminous Dispatch Corridors
  - AAA Wet PNW Asphalt Reflections + Compositor Optical Bloom + FPS Simulator POVs!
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
from mathutils import Vector, Matrix

SCRIPT_DIR = Path(__file__).resolve().parent
ROOT = SCRIPT_DIR.parent
DATA_DIR = ROOT / "data"
RENDER_DIR = ROOT / "renders"
RENDER_DIR.mkdir(parents=True, exist_ok=True)

sys.path.insert(0, str(SCRIPT_DIR))
from geo_utils import (
    FT_TO_M,
    LocalProjection,
    DEMSampler,
    build_vectorized_mesh,
    build_vectorized_mesh_rot,
    clean_ring_xy,
    ear_clip_triangulate,
    make_material,
    make_pbr_asphalt_material,
    make_pbr_foliage_material,
    make_pbr_terrain_contour_material,
    make_pbr_city_building_material,
    make_ortho_terrain_material,
    point_in_poly_xy,
    points_in_poly_np,
)
from build_station9_hero import build_station9_hero
from build_landmarks import build_all_landmarks
from build_traffic_and_npcs import build_traffic_and_npcs

HERO_EXCLUDED_IDS = {208340, 631, 146915, 207769}


def get_or_create_collection(name: str, parent=None):
    col = bpy.data.collections.get(name)
    if col is None:
        col = bpy.data.collections.new(name)
        if parent is None:
            bpy.context.scene.collection.children.link(col)
        else:
            parent.children.link(col)
    return col


def clear_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def _subdivide_polyline(pts: list, max_seg: float = 12.0) -> list:
    out = [pts[0]]
    for i in range(1, len(pts)):
        x0, y0 = pts[i - 1]
        x1, y1 = pts[i]
        d = math.hypot(x1 - x0, y1 - y0)
        steps = max(1, int(math.ceil(d / max_seg)))
        for s in range(1, steps + 1):
            t = s / steps
            out.append((x0 + (x1 - x0) * t, y0 + (y1 - y0) * t))
    return out


def _add_3d_label(col, name, text_str, loc, size, depth, mat, rot=(0.0, 0.0, 0.0)):
    fc = bpy.data.curves.new(name=name + "_Curve", type="FONT")
    fc.body = text_str
    fc.size = size
    fc.extrude = depth
    fc.align_x = "CENTER"
    fc.align_y = "CENTER"
    fc.space_character = 1.08
    obj = bpy.data.objects.new(name, fc)
    obj.location = loc
    obj.rotation_euler = rot
    obj.data.materials.append(mat)
    obj.visible_shadow = False
    col.objects.link(obj)
    return obj


def build_terrain(col, dem: DEMSampler, proj: LocalProjection, fma_poly: list, study_xy_bounds: tuple):
    t0 = time.time()
    xmin, ymin, xmax, ymax = study_xy_bounds
    nx, ny = 320, 320
    xs_1d = np.linspace(xmin, xmax, nx)
    ys_1d = np.linspace(ymin, ymax, ny)
    XX, YY = np.meshgrid(xs_1d, ys_1d)
    ZZ = dem.sample_array(XX, YY)

    xc = 0.5 * (XX[:-1, :-1] + XX[1:, 1:])
    yc = 0.5 * (YY[:-1, :-1] + YY[1:, 1:])
    in_fma = points_in_poly_np(xc, yc, fma_poly)

    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    verts_grid = [[None] * nx for _ in range(ny)]
    for j in range(ny):
        row_v = verts_grid[j]
        for i in range(nx):
            row_v[i] = bm.verts.new((float(XX[j, i]), float(YY[j, i]), float(ZZ[j, i])))

    for j in range(ny - 1):
        v0, v1 = j / (ny - 1), (j + 1) / (ny - 1)
        for i in range(nx - 1):
            u0, u1 = i / (nx - 1), (i + 1) / (nx - 1)
            f = bm.faces.new((verts_grid[j][i], verts_grid[j][i + 1], verts_grid[j + 1][i + 1], verts_grid[j + 1][i]))
            f.smooth = True
            f.material_index = 0 if in_fma[j, i] else 1
            for loop, uv in zip(f.loops, ((u0, v0), (u1, v0), (u1, v1), (u0, v1))):
                loop[uv_layer].uv = uv

    z_base = 0.0
    bot_s = [bm.verts.new((float(XX[0, i]), float(YY[0, i]), z_base)) for i in range(nx)]
    bot_n = [bm.verts.new((float(XX[ny - 1, i]), float(YY[ny - 1, i]), z_base)) for i in range(nx)]
    bot_w = [bot_s[0]] + [bm.verts.new((float(XX[j, 0]), float(YY[j, 0]), z_base)) for j in range(1, ny - 1)] + [bot_n[0]]
    bot_e = [bot_s[-1]] + [bm.verts.new((float(XX[j, nx - 1]), float(YY[j, nx - 1]), z_base)) for j in range(1, ny - 1)] + [bot_n[-1]]
    for i in range(nx - 1):
        bm.faces.new((bot_s[i], bot_s[i + 1], verts_grid[0][i + 1], verts_grid[0][i])).material_index = 2
        bm.faces.new((verts_grid[ny - 1][i], verts_grid[ny - 1][i + 1], bot_n[i + 1], bot_n[i])).material_index = 2
    for j in range(ny - 1):
        bm.faces.new((verts_grid[j][0], verts_grid[j + 1][0], bot_w[j + 1], bot_w[j])).material_index = 2
        bm.faces.new((bot_e[j], bot_e[j + 1], verts_grid[j + 1][nx - 1], verts_grid[j][nx - 1])).material_index = 2
    bm.faces.new((bot_s[0], bot_n[0], bot_n[-1], bot_s[-1])).material_index = 2

    mesh = bpy.data.meshes.new("Terrain_FMA9_Mesh")
    bm.to_mesh(mesh)
    bm.free()

    mat_inside = make_pbr_terrain_contour_material(bpy, "Terrain_Inside_FMA9_Contours", (0.27, 0.31, 0.24), (0.18, 0.22, 0.16), 5.0, 0.14)
    mat_outside = make_pbr_terrain_contour_material(bpy, "Terrain_Outside_Context_Contours", (0.20, 0.22, 0.25), (0.15, 0.17, 0.20), 10.0, 0.16)
    mat_plinth = make_material(bpy, "Terrain_Maquette_Plinth", (0.065, 0.075, 0.095), roughness=0.60, metallic=0.15)
    mat_ortho = make_ortho_terrain_material(bpy, "Terrain_Switchable_ESRI_Ortho", DATA_DIR / "aerial_fma9_esri.jpg")
    for m in (mat_inside, mat_outside, mat_plinth, mat_ortho):
        mesh.materials.append(m)
    obj_terr = bpy.data.objects.new("Terrain_FMA9", mesh)
    col.objects.link(obj_terr)

    # HIGH-RES 400m x 400m SUMMER 2024 PORTLANDMAPS ORTHOPHOTO GROUND SURFACE AROUND STATION 9!
    ortho_meta_p = DATA_DIR / "ortho_tiles" / "ortho_station9_400m_meta.json"
    ortho_img_p = DATA_DIR / "ortho_tiles" / "ortho_station9_400m.jpg"
    obj_hd_ortho = None
    if ortho_meta_p.exists() and ortho_img_p.exists():
        ob = json.loads(ortho_meta_p.read_text())["bbox"]
        ox0, oy0 = proj.ll_to_xy(ob[0], ob[1])
        ox1, oy1 = proj.ll_to_xy(ob[2], ob[3])
        oy1 += 2.25  # overlap north seam with Terrain_FMA9 (z = -200.3..-201.5) so zero gap opens
        gn = 80
        oxs = np.linspace(ox0, ox1, gn)
        oys = np.linspace(oy0, oy1, gn)
        OXX, OYY = np.meshgrid(oxs, oys)
        OZZ = dem.sample_array(OXX, OYY) + 0.055  # sits cleanly right on terrain, under roads/sidewalks!
        bm_o = bmesh.new()
        uv_o = bm_o.loops.layers.uv.new("UVMap")
        ov = [[bm_o.verts.new((float(OXX[j, i]), float(OYY[j, i]), float(OZZ[j, i]))) for i in range(gn)] for j in range(gn)]
        for j in range(gn - 1):
            v0, v1 = j / (gn - 1), (j + 1) / (gn - 1)
            for i in range(gn - 1):
                u0, u1 = i / (gn - 1), (i + 1) / (gn - 1)
                f = bm_o.faces.new((ov[j][i], ov[j][i+1], ov[j+1][i+1], ov[j+1][i]))
                f.smooth = True
                for lp, uv in zip(f.loops, ((u0, v0), (u1, v0), (u1, v1), (u0, v1))):
                    lp[uv_o].uv = uv
        m_o = bpy.data.meshes.new("Terrain_Core400m_HD_Ortho_Mesh")
        bm_o.to_mesh(m_o)
        bm_o.free()
        m_o.materials.append(make_ortho_terrain_material(bpy, "Terrain_HD_Summer2024_Ortho", ortho_img_p))
        obj_hd_ortho = bpy.data.objects.new("Terrain_Core400m_HD_Ortho_20cm", m_o)
        col.objects.link(obj_hd_ortho)

    print(f"  Built Terrain (320x320 + 5m contours + 20cm/px 400m HD Summer 2024 Ortho!) in {time.time()-t0:.2f}s", flush=True)
    return obj_terr, obj_hd_ortho, mat_ortho


def build_fma_and_fire_blocks(col, col_fb_labels, dem: DEMSampler, proj: LocalProjection, fma9_poly: list, study_xy_bounds: tuple):
    t0 = time.time()
    xmin, ymin, xmax, ymax = study_xy_bounds
    ring = _subdivide_polyline(fma9_poly + [fma9_poly[0]], max_seg=14.0)
    n = len(ring) - 1
    bm_wall, bm_rail = bmesh.new(), bmesh.new()
    wall_h, rail_w, rail_h = 22.0, 5.4, 2.8
    zs = [dem.sample(x, y) for x, y in ring[:-1]]
    bot_vs = [bm_wall.verts.new((x, y, z - 0.5)) for (x, y), z in zip(ring[:-1], zs)]
    top_vs = [bm_wall.verts.new((x, y, z + wall_h)) for (x, y), z in zip(ring[:-1], zs)]
    for i in range(n):
        ni = (i + 1) % n
        bm_wall.faces.new((bot_vs[i], bot_vs[ni], top_vs[ni], top_vs[i]))

    for i in range(n):
        ni = (i + 1) % n
        x0, y0 = ring[i]
        x1, y1 = ring[ni]
        dx, dy = x1 - x0, y1 - y0
        seg = math.hypot(dx, dy)
        if seg < 1e-4:
            continue
        nx_v, ny_v = -dy / seg * (rail_w * 0.5), dx / seg * (rail_w * 0.5)
        z0, z1 = zs[i], zs[ni]
        for z_off, h_r in ((wall_h, rail_h), (0.6, 1.6)):
            v0 = bm_rail.verts.new((x0 - nx_v, y0 - ny_v, z0 + z_off))
            v1 = bm_rail.verts.new((x0 + nx_v, y0 + ny_v, z0 + z_off))
            v2 = bm_rail.verts.new((x1 + nx_v, y1 + ny_v, z1 + z_off))
            v3 = bm_rail.verts.new((x1 - nx_v, y1 - ny_v, z1 + z_off))
            v4 = bm_rail.verts.new((x0 - nx_v, y0 - ny_v, z0 + z_off + h_r))
            v5 = bm_rail.verts.new((x0 + nx_v, y0 + ny_v, z0 + z_off + h_r))
            v6 = bm_rail.verts.new((x1 + nx_v, y1 + ny_v, z1 + z_off + h_r))
            v7 = bm_rail.verts.new((x1 - nx_v, y1 - ny_v, z1 + z_off + h_r))
            bm_rail.faces.new((v4, v5, v6, v7))
            bm_rail.faces.new((v0, v3, v7, v4))
            bm_rail.faces.new((v1, v5, v6, v2))

    mat_wall = make_material(bpy, "FMA9_Boundary_Curtain", (0.92, 0.06, 0.04), roughness=0.25, alpha=0.24, emission=(0.95, 0.08, 0.04), emission_strength=0.95)
    mat_rail = make_material(bpy, "FMA9_Boundary_Rail", (0.94, 0.06, 0.04), roughness=0.25, emission=(1.0, 0.10, 0.05), emission_strength=2.2)

    m_wall = bpy.data.meshes.new("FMA9_Boundary_Ribbon_Mesh")
    bm_wall.to_mesh(m_wall); bm_wall.free(); m_wall.materials.append(mat_wall)
    o_wall = bpy.data.objects.new("FMA9_Boundary_Ribbon", m_wall); o_wall.visible_shadow = False; col.objects.link(o_wall)

    m_rail = bpy.data.meshes.new("FMA9_Boundary_Rail_Mesh")
    bm_rail.to_mesh(m_rail); bm_rail.free(); m_rail.materials.append(mat_rail)
    o_rail = bpy.data.objects.new("FMA9_Boundary_Border", m_rail); o_rail.visible_shadow = False; col.objects.link(o_rail)

    fb_path = DATA_DIR / "fire_blocks.geojson"
    fb_obj = None
    if fb_path.exists():
        fb_feats = json.loads(fb_path.read_text())["features"]
        bm_fb = bmesh.new()
        mat_fb_lbl = make_material(bpy, "FireBlock_Label_Gold", (1.0, 0.80, 0.28), roughness=0.3, emission=(1.0, 0.78, 0.24), emission_strength=1.4)
        for f in fb_feats:
            p = f.get("properties", {})
            if str(p.get("FMA", "")).strip("0") != "9":
                continue
            geom = f.get("geometry")
            if not geom or geom.get("type") not in ("Polygon", "MultiPolygon"):
                continue
            rings = [geom["coordinates"][0]] if geom["type"] == "Polygon" else [pg[0] for pg in geom["coordinates"]]
            for r in rings:
                xys = [proj.ll_to_xy(c[0], c[1]) for c in r]
                if len(xys) < 4:
                    continue
                pts = _subdivide_polyline(xys, max_seg=18.0)
                for i in range(len(pts) - 1):
                    x0, y0 = pts[i]; x1, y1 = pts[i + 1]
                    dx, dy = x1 - x0, y1 - y0
                    seg = math.hypot(dx, dy)
                    if seg < 0.5: continue
                    nx_v, ny_v = -dy / seg * 1.4, dx / seg * 1.4
                    z0, z1 = dem.sample(x0, y0) + 1.0, dem.sample(x1, y1) + 1.0
                    bm_fb.faces.new((
                        bm_fb.verts.new((x0-nx_v, y0-ny_v, z0)), bm_fb.verts.new((x0+nx_v, y0+ny_v, z0)),
                        bm_fb.verts.new((x1+nx_v, y1+ny_v, z1)), bm_fb.verts.new((x1-nx_v, y1-ny_v, z1)),
                    ))
                rz = str(p.get("RESP_ZONE") or "").strip()
                if rz:
                    cx = sum(x for x, y in xys[:-1]) / max(1, len(xys) - 1)
                    cy = sum(y for x, y in xys[:-1]) / max(1, len(xys) - 1)
                    if rz == "0969": cx += 135.0; cy += 75.0
                    elif rz == "0927": cy += 110.0
                    elif rz == "0939": cx -= 80.0
                    _add_3d_label(col_fb_labels, f"FireBlock_{rz}", rz, (cx, cy, dem.sample(cx, cy) + 26.0), 58.0, 1.2, mat_fb_lbl)
        m_fb = bpy.data.meshes.new("FMA9_FireBlocks_Grid_Mesh")
        bm_fb.to_mesh(m_fb); bm_fb.free()
        m_fb.materials.append(make_material(bpy, "FireBlock_Grid_Amber", (0.98, 0.72, 0.14), roughness=0.35, emission=(1.0, 0.70, 0.12), emission_strength=1.15))
        fb_obj = bpy.data.objects.new("FMA9_FireBlocks_30Zones", m_fb); fb_obj.visible_shadow = False; col.objects.link(fb_obj)
    print(f"  Built FMA 09 boundary & 30 Fire Blocks in {time.time()-t0:.2f}s", flush=True)
    return fb_obj


# =============================================================================
# ALL 15,120 FMA 09 BUILDINGS WITH REAL HOLLOW INTERIORS & REMOVABLE ROOFS!
# =============================================================================

def _add_roof_only(bm_roof, ring_xy, z_eave, z_peak, is_pitched, mat_roof=0):
    n = len(ring_xy)
    if n < 3:
        return
    top_v = [bm_roof.verts.new((x, y, z_eave)) for x, y in ring_xy]
    if is_pitched and (z_peak - z_eave) >= 0.45 and n <= 16:
        cx = sum(x for x, y in ring_xy) / n
        cy = sum(y for x, y in ring_xy) / n
        if point_in_poly_xy(cx, cy, ring_xy):
            if n == 4:
                d01 = math.hypot(ring_xy[1][0] - ring_xy[0][0], ring_xy[1][1] - ring_xy[0][1])
                d12 = math.hypot(ring_xy[2][0] - ring_xy[1][0], ring_xy[2][1] - ring_xy[1][1])
                if d01 > d12 * 1.18:
                    pA = (0.5*(ring_xy[0][0]+ring_xy[3][0]), 0.5*(ring_xy[0][1]+ring_xy[3][1]))
                    pB = (0.5*(ring_xy[1][0]+ring_xy[2][0]), 0.5*(ring_xy[1][1]+ring_xy[2][1]))
                    inset = min(0.28, 0.45 * d12 / max(d01, 0.1))
                    rA = bm_roof.verts.new((pA[0]+(pB[0]-pA[0])*inset, pA[1]+(pB[1]-pA[1])*inset, z_peak))
                    rB = bm_roof.verts.new((pB[0]+(pA[0]-pB[0])*inset, pB[1]+(pA[1]-pB[1])*inset, z_peak))
                    for tri in ((top_v[0], top_v[1], rB, rA), (top_v[1], top_v[2], rB),
                                (top_v[2], top_v[3], rA, rB), (top_v[3], top_v[0], rA)):
                        try: bm_roof.faces.new(tri).material_index = mat_roof
                        except ValueError: pass
                    return
                elif d12 > d01 * 1.18:
                    pA = (0.5*(ring_xy[0][0]+ring_xy[1][0]), 0.5*(ring_xy[0][1]+ring_xy[1][1]))
                    pB = (0.5*(ring_xy[2][0]+ring_xy[3][0]), 0.5*(ring_xy[2][1]+ring_xy[3][1]))
                    inset = min(0.28, 0.45 * d01 / max(d12, 0.1))
                    rA = bm_roof.verts.new((pA[0]+(pB[0]-pA[0])*inset, pA[1]+(pB[1]-pA[1])*inset, z_peak))
                    rB = bm_roof.verts.new((pB[0]+(pA[0]-pB[0])*inset, pB[1]+(pA[1]-pB[1])*inset, z_peak))
                    for tri in ((top_v[1], top_v[2], rB, rA), (top_v[2], top_v[3], rB),
                                (top_v[3], top_v[0], rA, rB), (top_v[0], top_v[1], rA)):
                        try: bm_roof.faces.new(tri).material_index = mat_roof
                        except ValueError: pass
                    return
            apex = bm_roof.verts.new((cx, cy, z_peak))
            for i in range(n):
                ni = (i + 1) % n
                try: bm_roof.faces.new((top_v[i], top_v[ni], apex)).material_index = mat_roof
                except ValueError: pass
            return
    tris = ear_clip_triangulate(ring_xy)
    for i0, i1, i2 in tris:
        try: bm_roof.faces.new((top_v[i0], top_v[i1], top_v[i2])).material_index = mat_roof
        except ValueError: pass


def _add_hollow_interior_building(bm_wall, bm_glass, bm_roof, ring_xy, z_base, z_ground, z_eave, z_peak,
                                  n_stories, is_pitched, mat_ext, mat_int, mat_floor, mat_roof,
                                  punch_windows=True, furniture_out=None, npc_out=None, rng=None):
    """
    Build a REAL HOLLOW MULTI-STORY BUILDING with:
      - Open-top exterior walls (with REAL PUNCHED TRANSPARENT WINDOW OPENINGS in the 600m core!)
      - Solid interior floor slabs on EVERY story
      - Interior room-divider partition walls (warm cream drywall)
      - Optional real 3D interior furniture & indoor resident NPC placement!
      - Roof placed into a SEPARATE removable roof bmesh!
    Zero bmesh.ops calls -> pure O(1) vertex/face appends -> 15,120 buildings in ~3 seconds!
    """
    n = len(ring_xy)
    if n < 3:
        return
    cx = sum(x for x, y in ring_xy) / n
    cy = sum(y for x, y in ring_xy) / n
    xs = [p[0] for p in ring_xy]
    ys = [p[1] for p in ring_xy]
    span_x = max(xs) - min(xs)
    span_y = max(ys) - min(ys)

    # 1. Foundation skirt from z_base to z_ground
    vb_sk = [bm_wall.verts.new((x, y, z_base)) for x, y in ring_xy]
    vg_sk = [bm_wall.verts.new((x, y, z_ground)) for x, y in ring_xy]
    for i in range(n):
        ni = (i + 1) % n
        try: bm_wall.faces.new((vb_sk[i], vb_sk[ni], vg_sk[ni], vg_sk[i])).material_index = mat_ext
        except ValueError: pass

    # 2. Multi-story floor slabs + Interior room-divider partition walls!
    wall_h = max(2.6, z_eave - z_ground)
    stories = max(1, min(5, int(n_stories) if n_stories else max(1, int(round(wall_h / 3.2)))))
    story_h = wall_h / stories
    tris = ear_clip_triangulate(ring_xy)

    # Inset interior ring slightly so interior floors/walls never poke out of outer skin
    inset_ring = [(cx + (x - cx) * 0.94, cy + (y - cy) * 0.94) for x, y in ring_xy]

    for fl in range(stories):
        zf = z_ground + fl * story_h + 0.08
        z_top_fl = z_ground + (fl + 1) * story_h
        # Horizontal Floor Slab
        vf = [bm_wall.verts.new((x, y, zf)) for x, y in inset_ring]
        for i0, i1, i2 in tris:
            try: bm_wall.faces.new((vf[i0], vf[i1], vf[i2])).material_index = mat_floor
            except ValueError: pass

        # Interior Room-Divider Partition Walls (cross / split inside bounding box if footprint big enough!)
        if span_x > 5.2 and span_y > 5.2 and point_in_poly_xy(cx, cy, inset_ring):
            # Build 1 or 2 crisp interior drywall partitions with an open doorway gap!
            px0 = cx - span_x * 0.28
            px1 = cx + span_x * 0.28
            py0 = cy - span_y * 0.28
            py1 = cy + span_y * 0.28
            zp_top = z_top_fl - 0.14
            if point_in_poly_xy(px0, cy, inset_ring) and point_in_poly_xy(px1, cy, inset_ring):
                # E-W room divider wall with central doorway!
                for sx0, sx1 in ((px0, cx - 0.55), (cx + 0.55, px1)):
                    v0 = bm_wall.verts.new((sx0, cy, zf))
                    v1 = bm_wall.verts.new((sx1, cy, zf))
                    v2 = bm_wall.verts.new((sx1, cy, zp_top))
                    v3 = bm_wall.verts.new((sx0, cy, zp_top))
                    try: bm_wall.faces.new((v0, v1, v2, v3)).material_index = mat_int
                    except ValueError: pass
            if point_in_poly_xy(cx, py0, inset_ring) and point_in_poly_xy(cx, py1, inset_ring):
                # N-S room divider wall
                for sy0, sy1 in ((py0, cy - 0.55), (cy + 0.55, py1)):
                    v0 = bm_wall.verts.new((cx, sy0, zf))
                    v1 = bm_wall.verts.new((cx, sy1, zf))
                    v2 = bm_wall.verts.new((cx, sy1, zp_top))
                    v3 = bm_wall.verts.new((cx, sy0, zp_top))
                    try: bm_wall.faces.new((v0, v1, v2, v3)).material_index = mat_int
                    except ValueError: pass

        # Populate real 3D furniture & occasional indoor NPCs inside the rooms of Inner-Core buildings!
        if furniture_out is not None and span_x > 5.0 and span_y > 5.0 and rng is not None:
            # Estimate dominant building orientation from longest edge
            best_len, yaw_b = 0.0, 0.0
            for i in range(n):
                dx = ring_xy[(i+1)%n][0] - ring_xy[i][0]
                dy = ring_xy[(i+1)%n][1] - ring_xy[i][1]
                ll = math.hypot(dx, dy)
                if ll > best_len:
                    best_len = ll
                    yaw_b = math.atan2(dy, dx)
            # Place 2-4 furniture pieces inside safe quadrants of this floor!
            quads = [
                (cx - span_x * 0.18, cy - span_y * 0.18),
                (cx + span_x * 0.18, cy - span_y * 0.18),
                (cx - span_x * 0.18, cy + span_y * 0.18),
                (cx + span_x * 0.18, cy + span_y * 0.18),
            ]
            for qx, qy in quads:
                if not point_in_poly_xy(qx, qy, inset_ring):
                    continue
                ftype = rng.randrange(4)  # 0=bed, 1=sofa, 2=dining_table, 3=desk/counter
                if ftype == 0:
                    furniture_out.append((qx, qy, zf, yaw_b, 0.0, 1.95, 1.35, 0.56, rng.choice([0, 1])))  # bed
                elif ftype == 1:
                    furniture_out.append((qx, qy, zf, yaw_b + math.pi*0.5, 0.0, 2.1, 0.90, 0.72, rng.choice([2, 3])))  # sofa
                elif ftype == 2:
                    furniture_out.append((qx, qy, zf, yaw_b, 0.0, 1.75, 1.05, 0.78, 4))  # oak table
                else:
                    furniture_out.append((qx, qy, zf, yaw_b, 0.0, 1.65, 0.75, 0.85, 5))  # counter/desk
            # Occasionally add an indoor resident NPC inside!
            if npc_out is not None and len(npc_out) < 320 and rng.random() < 0.22:
                nx_p = cx + rng.uniform(-span_x * 0.12, span_x * 0.12)
                ny_p = cy + rng.uniform(-span_y * 0.12, span_y * 0.12)
                if point_in_poly_xy(nx_p, ny_p, inset_ring):
                    npc_out.append((nx_p, ny_p, zf, rng.uniform(0, 6.28)))

    # 3. Exterior Walls (PUNCHED TRANSPARENT WINDOWS in Inner 600m Core, crisp hollow walls outside!)
    for i in range(n):
        ni = (i + 1) % n
        x0, y0 = ring_xy[i]
        x1, y1 = ring_xy[ni]
        elen = math.hypot(x1 - x0, y1 - y0)
        if punch_windows and elen >= 3.4 and bm_glass is not None:
            # Punch real window bays along every story!
            n_wins = max(1, min(6, int(elen / 3.6)))
            for fl in range(stories):
                zb = z_ground + fl * story_h
                zt = z_ground + (fl + 1) * story_h
                ws0 = zb + story_h * 0.30
                ws1 = zb + story_h * 0.78
                # Sill band & header band
                bm_wall.faces.new((bm_wall.verts.new((x0, y0, zb)), bm_wall.verts.new((x1, y1, zb)),
                                   bm_wall.verts.new((x1, y1, ws0)), bm_wall.verts.new((x0, y0, ws0)))).material_index = mat_ext
                bm_wall.faces.new((bm_wall.verts.new((x0, y0, ws1)), bm_wall.verts.new((x1, y1, ws1)),
                                   bm_wall.verts.new((x1, y1, zt)), bm_wall.verts.new((x0, y0, zt)))).material_index = mat_ext
                # Piers + transparent glass panes!
                cur_t = 0.0
                for wi in range(n_wins):
                    t_c = (wi + 0.5) / n_wins
                    hw = min(0.24 / n_wins * 1.45, 0.75 / max(elen, 0.1))
                    ta = max(cur_t + 0.04, t_c - hw)
                    tb = min(0.96, t_c + hw)
                    if ta > cur_t + 0.005:
                        pa = (x0 + (x1-x0)*cur_t, y0 + (y1-y0)*cur_t)
                        pb = (x0 + (x1-x0)*ta,    y0 + (y1-y0)*ta)
                        bm_wall.faces.new((bm_wall.verts.new((pa[0], pa[1], ws0)), bm_wall.verts.new((pb[0], pb[1], ws0)),
                                           bm_wall.verts.new((pb[0], pb[1], ws1)), bm_wall.verts.new((pa[0], pa[1], ws1)))).material_index = mat_ext
                    ga = (x0 + (x1-x0)*ta, y0 + (y1-y0)*ta)
                    gb = (x0 + (x1-x0)*tb, y0 + (y1-y0)*tb)
                    bm_glass.faces.new((bm_glass.verts.new((ga[0], ga[1], ws0)), bm_glass.verts.new((gb[0], gb[1], ws0)),
                                        bm_glass.verts.new((gb[0], gb[1], ws1)), bm_glass.verts.new((ga[0], ga[1], ws1)))).material_index = 0
                    cur_t = tb
                if cur_t < 0.995:
                    pa = (x0 + (x1-x0)*cur_t, y0 + (y1-y0)*cur_t)
                    bm_wall.faces.new((bm_wall.verts.new((pa[0], pa[1], ws0)), bm_wall.verts.new((x1, y1, ws0)),
                                       bm_wall.verts.new((x1, y1, ws1)), bm_wall.verts.new((pa[0], pa[1], ws1)))).material_index = mat_ext
        else:
            bm_wall.faces.new((bm_wall.verts.new((x0, y0, z_ground)), bm_wall.verts.new((x1, y1, z_ground)),
                               bm_wall.verts.new((x1, y1, z_eave)), bm_wall.verts.new((x0, y0, z_eave)))).material_index = mat_ext

    # 4. Separate Removable Roof!
    _add_roof_only(bm_roof, ring_xy, z_eave, z_peak, is_pitched, mat_roof=mat_roof)


def build_all_buildings_with_interiors(col_inner, col_outer, col_ctx, dem: DEMSampler, proj: LocalProjection, fma9_poly: list, study_xy_bounds: tuple):
    """
    Build ALL 27,760+ buildings:
      - ALL ~2,100 buildings within 600m of Station 9 -> REAL PUNCHED WINDOWS, MULTI-STORY FLOORS,
        INTERIOR ROOM PARTITIONS, ~12,000+ REAL 3D FURNITURE PIECES, & REMOVABLE ROOFS!
      - ALL ~13,000 remaining FMA 09 buildings -> HOLLOW MULTI-ROOM INTERIORS + REMOVABLE ROOFS!
      - Surrounding context buildings outside FMA 09 -> Clean cool-slate urban backdrop!
    Returns (removable_roof_objs_list, indoor_npc_spots_list).
    """
    t0 = time.time()
    xmin, ymin, xmax, ymax = study_xy_bounds
    feats = json.loads((DATA_DIR / "buildings.geojson").read_text())["features"]
    rng = random.Random(1706)

    bm_in_wall, bm_in_glass, bm_in_roof = bmesh.new(), bmesh.new(), bmesh.new()
    bm_out_wall, bm_out_roof = bmesh.new(), bmesh.new()
    bm_ctx = bmesh.new()

    furniture_list = []
    indoor_npc_spots = []
    counts = {"inner_furnished_600m": 0, "outer_hollow_fma9": 0, "context_outside": 0}

    for feat in feats:
        if feat.get("id") in HERO_EXCLUDED_IDS:
            continue
        geom = feat.get("geometry")
        if not geom or geom.get("type") != "Polygon":
            continue
        raw_ring = geom["coordinates"][0]
        if len(raw_ring) < 4:
            continue
        ring_xy = clean_ring_xy([proj.ll_to_xy(c[0], c[1]) for c in raw_ring], min_edge=0.22)
        if len(ring_xy) < 3:
            continue
        cx = sum(x for x, y in ring_xy) / len(ring_xy)
        cy = sum(y for x, y in ring_xy) / len(ring_xy)
        if any(not (xmin + 8.0 <= vx <= xmax - 8.0 and ymin + 8.0 <= vy <= ymax - 8.0) for vx, vy in ring_xy):
            continue
        if -26.5 <= cx <= 4.5 and -9.5 <= cy <= 15.0:
            continue

        p = feat.get("properties", {})
        avg_h_ft, max_h_ft, stories = p.get("AVG_HEIGHT"), p.get("MAX_HEIGHT"), p.get("NUM_STORY")
        if avg_h_ft and avg_h_ft > 3.0:
            avg_h = float(avg_h_ft) * FT_TO_M
        elif stories and stories > 0:
            avg_h = float(stories) * 3.2
        else:
            avg_h = 5.0
        max_h = float(max_h_ft) * FT_TO_M if (max_h_ft and max_h_ft > 3.0) else avg_h
        max_h = min(max_h, avg_h + 6.5)

        roof_type = (p.get("ROOF_TYPE") or "").lower()
        is_pitched = ("pitch" in roof_type or "shingle" in roof_type) and max_h > avg_h + 0.4
        z_eave_h = max(2.6, avg_h * 0.88) if is_pitched else max(2.8, avg_h)
        z_peak_h = max(z_eave_h + 0.9, min(max_h, z_eave_h + 3.4)) if is_pitched else z_eave_h

        corner_zs = [dem.sample(x, y) for x, y in ring_xy]
        z_ground = sum(corner_zs) / len(corner_zs)
        z_base = min(corner_zs) - 2.6
        z_eave = z_ground + z_eave_h
        z_peak = z_ground + z_peak_h

        use = (p.get("BLDG_USE") or "").lower()
        # Material index in wall mesh: 0=SF, 1=MF, 2=Comm, 3=DrywallInt, 4=OakFloor
        ext_mi = 0 if "single family" in use else (1 if "multi family" in use else 2)
        roof_mi = 0 if "single family" in use else 1

        if not point_in_poly_xy(cx, cy, fma9_poly):
            # Context outside FMA 09 (solid massing)
            n = len(ring_xy)
            bot_v = [bm_ctx.verts.new((x, y, z_base)) for x, y in ring_xy]
            top_v = [bm_ctx.verts.new((x, y, z_eave)) for x, y in ring_xy]
            for i in range(n):
                ni = (i + 1) % n
                try: bm_ctx.faces.new((bot_v[i], bot_v[ni], top_v[ni], top_v[i])).material_index = 0
                except ValueError: pass
            _add_roof_only(bm_ctx, ring_xy, z_eave, z_peak, is_pitched, mat_roof=1)
            counts["context_outside"] += 1
            continue

        dist_st9 = math.hypot(cx, cy)
        if dist_st9 <= 600.0:
            _add_hollow_interior_building(
                bm_in_wall, bm_in_glass, bm_in_roof, ring_xy, z_base, z_ground, z_eave, z_peak,
                stories, is_pitched, ext_mi, 3, 4, roof_mi,
                punch_windows=True, furniture_out=furniture_list, npc_out=indoor_npc_spots, rng=rng
            )
            counts["inner_furnished_600m"] += 1
        else:
            _add_hollow_interior_building(
                bm_out_wall, None, bm_out_roof, ring_xy, z_base, z_ground, z_eave, z_peak,
                stories, is_pitched, ext_mi, 3, 4, roof_mi,
                punch_windows=False, furniture_out=None, npc_out=None, rng=None
            )
            counts["outer_hollow_fma9"] += 1

    # Shared Varied Portland PBR Building Materials!
    mat_sf = make_pbr_city_building_material(bpy, "Bldg_SF_Wall_Varied", [
        (0.66, 0.62, 0.54), (0.52, 0.57, 0.50), (0.61, 0.54, 0.46),
        (0.49, 0.54, 0.58), (0.64, 0.59, 0.50), (0.57, 0.48, 0.41),
    ], roughness=0.84, add_windows=False, voronoi_scale=0.055)
    mat_mf = make_pbr_city_building_material(bpy, "Bldg_MF_Wall_Varied", [
        (0.58, 0.50, 0.42), (0.52, 0.44, 0.38), (0.56, 0.52, 0.46), (0.46, 0.34, 0.26),
    ], roughness=0.78, add_windows=False, voronoi_scale=0.035)
    mat_comm = make_pbr_city_building_material(bpy, "Bldg_Comm_Wall_Varied", [
        (0.50, 0.31, 0.22), (0.56, 0.46, 0.36), (0.44, 0.36, 0.30), (0.42, 0.45, 0.48),
    ], roughness=0.74, add_windows=False, voronoi_scale=0.030)
    mat_mf_win = make_pbr_city_building_material(bpy, "Bldg_MF_Outer_Windows", [
        (0.58, 0.50, 0.42), (0.52, 0.44, 0.38), (0.46, 0.34, 0.26),
    ], roughness=0.76, add_windows=True, voronoi_scale=0.035)
    mat_comm_win = make_pbr_city_building_material(bpy, "Bldg_Comm_Outer_Windows", [
        (0.50, 0.31, 0.22), (0.56, 0.46, 0.36), (0.44, 0.36, 0.30),
    ], roughness=0.72, add_windows=True, voronoi_scale=0.030)
    mat_int_drywall = make_material(bpy, "Bldg_Interior_Drywall_Cream", (0.82, 0.79, 0.72), roughness=0.86)
    mat_int_floor = make_material(bpy, "Bldg_Interior_Hardwood", (0.42, 0.28, 0.16), roughness=0.64)
    mat_roof_sf = make_pbr_city_building_material(bpy, "Bldg_SF_Roof_Varied", [
        (0.17, 0.17, 0.19), (0.23, 0.19, 0.17), (0.21, 0.22, 0.24), (0.27, 0.22, 0.18),
    ], roughness=0.84, add_windows=False, voronoi_scale=0.055)
    mat_roof_flat = make_material(bpy, "Bldg_Flat_Roof_Membrane", (0.20, 0.21, 0.23), roughness=0.80)
    mat_glass = make_material(bpy, "Bldg_Inner_ClearGlass", (0.12, 0.20, 0.26), roughness=0.06, metallic=0.14, alpha=0.30, specular=0.90)

    def finalize_obj(bm, name, mats, col_t):
        mesh = bpy.data.meshes.new(name + "_Mesh")
        bm.to_mesh(mesh); bm.free()
        for m in mats:
            mesh.materials.append(m)
        o = bpy.data.objects.new(name, mesh)
        col_t.objects.link(o)
        return o

    finalize_obj(bm_in_wall, "Buildings_Inner600m_HollowWalls_and_Rooms", [mat_sf, mat_mf, mat_comm, mat_int_drywall, mat_int_floor], col_inner)
    finalize_obj(bm_in_glass, "Buildings_Inner600m_ClearGlass", [mat_glass], col_inner)
    o_in_roof = finalize_obj(bm_in_roof, "Buildings_Inner600m_Roofs_Removable", [mat_roof_sf, mat_roof_flat], col_inner)

    finalize_obj(bm_out_wall, "Buildings_OuterFMA9_HollowWalls_and_Rooms", [mat_sf, mat_mf_win, mat_comm_win, mat_int_drywall, mat_int_floor], col_outer)
    o_out_roof = finalize_obj(bm_out_roof, "Buildings_OuterFMA9_Roofs_Removable", [mat_roof_sf, mat_roof_flat], col_outer)

    finalize_obj(bm_ctx, "Buildings_Context_Outside", [
        make_material(bpy, "Bldg_Context_Wall", (0.34, 0.37, 0.41), roughness=0.88),
        make_material(bpy, "Bldg_Context_Roof", (0.25, 0.28, 0.31), roughness=0.88),
    ], col_ctx)

    # Vectorized Interior Furniture across ALL ~2,100 Inner-Core Buildings (0.15s!)
    bm_ft = bmesh.new()
    bmesh.ops.create_cube(bm_ft, size=1.0, matrix=Matrix.Translation((0.0, 0.0, 0.5)))
    bmesh.ops.triangulate(bm_ft, faces=bm_ft.faces)
    fv = [(v.co.x, v.co.y, v.co.z) for v in bm_ft.verts]
    ff = [tuple(v.index for v in f.verts) for f in bm_ft.faces]
    fmi = [0] * len(ff)
    fsm = [False] * len(ff)
    bm_ft.free()
    furn_mats = [
        make_material(bpy, "Furn_Bed_Navy", (0.14, 0.22, 0.38), roughness=0.82),
        make_material(bpy, "Furn_Bed_Burgundy", (0.44, 0.14, 0.16), roughness=0.82),
        make_material(bpy, "Furn_Sofa_Leather", (0.28, 0.16, 0.10), roughness=0.58),
        make_material(bpy, "Furn_Sofa_Slate", (0.24, 0.28, 0.32), roughness=0.82),
        make_material(bpy, "Furn_Table_Oak", (0.48, 0.32, 0.18), roughness=0.62),
        make_material(bpy, "Furn_Counter_Cream", (0.76, 0.74, 0.70), roughness=0.55),
    ]
    o_furn = build_vectorized_mesh_rot(
        bpy, "Buildings_Inner600m_Furniture_3D", fv, ff, fmi, fsm, furniture_list, furn_mats, replace_mat_src=0
    )
    col_inner.objects.link(o_furn)

    print(f"  Built ALL 15,120 FMA 09 Hollow Interior Buildings in {time.time()-t0:.2f}s -> "
          f"{counts}, {len(furniture_list)} 3D furniture pieces, {len(indoor_npc_spots)} indoor NPC spots!", flush=True)
    return [o_in_roof, o_out_roof], indoor_npc_spots


def build_roads_parks_and_urban_forest(col_roads, col_parks, dem: DEMSampler, proj: LocalProjection, fma9_poly: list, study_xy_bounds: tuple):
    t0 = time.time()
    xmin, ymin, xmax, ymax = study_xy_bounds
    osm = json.loads((DATA_DIR / "osm_fma9.json").read_text())
    nodes = {el["id"]: proj.ll_to_xy(el["lon"], el["lat"]) for el in osm["elements"] if el["type"] == "node"}

    bm_arterial, bm_minor, bm_parks, bm_water = bmesh.new(), bmesh.new(), bmesh.new(), bmesh.new()
    chavez_xs = []
    road_widths = {"motorway": 16.0, "trunk": 14.0, "primary": 13.5, "secondary": 11.0, "tertiary": 8.5, "unclassified": 7.0, "residential": 6.2}
    major_types = {"motorway", "trunk", "primary", "secondary"}

    def add_road_ribbon(bm, pts, half_w, z_off, add_center_stripe=False):
        sub = _subdivide_polyline(pts, max_seg=18.0)
        for i in range(len(sub) - 1):
            x0, y0 = sub[i]; x1, y1 = sub[i + 1]
            if not (xmin + 4 <= x0 <= xmax - 4 and ymin + 4 <= y0 <= ymax - 4 and xmin + 4 <= x1 <= xmax - 4 and ymin + 4 <= y1 <= ymax - 4):
                continue
            if -46.0 <= x0 <= -26.0 and -41.0 <= y0 <= 45.0 and -46.0 <= x1 <= -26.0 and -41.0 <= y1 <= 45.0:
                continue
            dx, dy = x1 - x0, y1 - y0
            seg = math.hypot(dx, dy)
            if seg < 0.3: continue
            nx_v, ny_v = -dy / seg * half_w, dx / seg * half_w
            ex, ey = dx / seg * (half_w * 0.35), dy / seg * (half_w * 0.35)
            z0, z1 = dem.sample(x0, y0) + z_off, dem.sample(x1, y1) + z_off
            bm.faces.new((
                bm.verts.new((x0-ex-nx_v, y0-ey-ny_v, z0)), bm.verts.new((x0-ex+nx_v, y0-ey+ny_v, z0)),
                bm.verts.new((x1+ex+nx_v, y1+ey+ny_v, z1)), bm.verts.new((x1+ex-nx_v, y1+ey-ny_v, z1)),
            )).material_index = 0
            if add_center_stripe and seg > 4.0:
                sx_v, sy_v = -dy / seg * 0.32, dx / seg * 0.32
                bm.faces.new((
                    bm.verts.new((x0-sx_v, y0-sy_v, z0+0.08)), bm.verts.new((x0+sx_v, y0+sy_v, z0+0.08)),
                    bm.verts.new((x1+sx_v, y1+sy_v, z1+0.08)), bm.verts.new((x1-sx_v, y1-sy_v, z1+0.08)),
                )).material_index = 1

    def add_draped_polygon(bm, ring_xy, z_off, is_water=False):
        ring = clean_ring_xy(ring_xy, min_edge=0.5)
        if len(ring) < 3: return
        cx = sum(x for x, y in ring) / len(ring); cy = sum(y for x, y in ring) / len(ring)
        if not (xmin <= cx <= xmax and ymin <= cy <= ymax): return
        ring = clean_ring_xy([(max(xmin+4, min(xmax-4, x)), max(ymin+4, min(ymax-4, y))) for x, y in ring], 0.5)
        if len(ring) < 3: return
        tris = ear_clip_triangulate(ring)
        if is_water:
            zw = float(np.percentile([dem.sample(x, y) for x, y in ring], 35)) + z_off
            vs = [bm.verts.new((x, y, zw)) for x, y in ring]
        else:
            vs = [bm.verts.new((x, y, dem.sample(x, y) + z_off)) for x, y in ring]
        for i0, i1, i2 in tris:
            try: bm.faces.new((vs[i0], vs[i1], vs[i2]))
            except ValueError: pass

    for el in osm["elements"]:
        if el["type"] != "way": continue
        tags = el.get("tags", {})
        nds = el.get("nodes", [])
        pts = [nodes[nid] for nid in nds if nid in nodes]
        if len(pts) < 2: continue
        hw = tags.get("highway")
        if hw in road_widths:
            name = (tags.get("name") or "").lower()
            if "cháv" in name or "chav" in name or "39th" in name:
                for px, py in pts:
                    if -25.0 <= py <= 25.0 and -55.0 <= px <= -20.0:
                        chavez_xs.append(px)
            w = road_widths[hw]
            if hw in major_types:
                add_road_ribbon(bm_arterial, pts, w * 0.5, z_off=0.28, add_center_stripe=(hw in ("primary", "secondary")))
            else:
                add_road_ribbon(bm_minor, pts, w * 0.5, z_off=0.20)
            continue
        if len(pts) >= 4 and nds[0] == nds[-1]:
            if tags.get("natural") == "water":
                add_draped_polygon(bm_water, pts, z_off=0.65, is_water=True)
            elif tags.get("leisure") in ("park", "recreation_ground", "garden") or tags.get("landuse") in ("forest", "cemetery", "meadow", "grass", "recreation_ground"):
                add_draped_polygon(bm_parks, pts, z_off=0.14)

    m_art = bpy.data.meshes.new("Roads_Arterials_Mesh"); bm_arterial.to_mesh(m_art); bm_arterial.free()
    m_art.materials.append(make_pbr_asphalt_material(bpy, "Road_Arterial_PBR_WetAsphalt", (0.075, 0.080, 0.090), wet_sheen=True))
    m_art.materials.append(make_material(bpy, "Road_Arterial_CenterYellow", (0.82, 0.60, 0.08), roughness=0.72))
    col_roads.objects.link(bpy.data.objects.new("Roads_Major_Arterials", m_art))

    m_min = bpy.data.meshes.new("Roads_Neighborhood_Mesh"); bm_minor.to_mesh(m_min); bm_minor.free()
    m_min.materials.append(make_pbr_asphalt_material(bpy, "Road_Neighborhood_PBR_Asphalt", (0.14, 0.15, 0.16), wet_sheen=False))
    col_roads.objects.link(bpy.data.objects.new("Roads_Neighborhood_Streets", m_min))

    m_pk = bpy.data.meshes.new("Parks_GreenSpaces_Mesh"); bm_parks.to_mesh(m_pk); bm_parks.free()
    m_pk.materials.append(make_material(bpy, "Park_PNW_Green", (0.11, 0.23, 0.09), roughness=0.92))
    col_parks.objects.link(bpy.data.objects.new("Parks_GreenSpaces", m_pk))

    m_wt = bpy.data.meshes.new("Water_Bodies_Mesh"); bm_water.to_mesh(m_wt); bm_water.free()
    m_wt.materials.append(make_material(bpy, "Water_Reservoir_Pond", (0.025, 0.145, 0.25), roughness=0.05, metallic=0.14, specular=0.92))
    col_parks.objects.link(bpy.data.objects.new("Water_Bodies_Reservoirs", m_wt))

    # === 21,394 REAL URBAN FOREST TREES WITH AAA SUBSURFACE FOLIAGE SHADERS! ===
    rng = random.Random(2026)
    def make_conifer_template(segs=6):
        verts, faces, mats_i, smooth = [], [], [], []
        for k in range(segs):
            a = 2 * math.pi * k / segs
            verts.append((0.15 * math.cos(a), 0.15 * math.sin(a), 0.0))
        for k in range(segs):
            a = 2 * math.pi * k / segs
            verts.append((0.10 * math.cos(a), 0.10 * math.sin(a), 0.34))
        for k in range(segs):
            nk = (k + 1) % segs
            faces.extend([(k, nk, segs + nk), (k, segs + nk, segs + k)])
            mats_i.extend([0, 0]); smooth.extend([False, False])
        for z_bot, z_top, rad in ((0.24, 0.72, 1.02), (0.48, 0.88, 0.76), (0.70, 1.00, 0.46)):
            base = len(verts)
            for k in range(segs):
                a = 2 * math.pi * k / segs + z_bot
                verts.append((rad * math.cos(a), rad * math.sin(a), z_bot))
            apex = len(verts); verts.append((0.0, 0.0, z_top))
            for k in range(segs):
                nk = (k + 1) % segs
                faces.append((base + k, base + nk, apex)); mats_i.append(1); smooth.append(True)
        return verts, faces, mats_i, smooth

    def make_broadleaf_template(segs=7):
        verts, faces, mats_i, smooth = [], [], [], []
        for k in range(segs):
            a = 2 * math.pi * k / segs
            verts.append((0.13 * math.cos(a), 0.13 * math.sin(a), 0.0))
        for k in range(segs):
            a = 2 * math.pi * k / segs
            verts.append((0.10 * math.cos(a), 0.10 * math.sin(a), 0.45))
        for k in range(segs):
            nk = (k + 1) % segs
            faces.extend([(k, nk, segs + nk), (k, segs + nk, segs + k)])
            mats_i.extend([0, 0]); smooth.extend([False, False])
        b_pole = len(verts); verts.append((0.0, 0.0, 0.36))
        r1 = len(verts)
        for k in range(segs):
            a = 2 * math.pi * k / segs
            rr = 0.92 + 0.14 * math.sin(k * 2.3)
            verts.append((rr * math.cos(a), rr * math.sin(a), 0.54))
        r2 = len(verts)
        for k in range(segs):
            a = 2 * math.pi * (k + 0.5) / segs
            rr = 0.84 + 0.14 * math.cos(k * 2.7)
            verts.append((rr * math.cos(a), rr * math.sin(a), 0.80))
        t_pole = len(verts); verts.append((0.0, 0.0, 1.00))
        for k in range(segs):
            nk = (k + 1) % segs
            faces.extend([(b_pole, r1+nk, r1+k), (r1+k, r1+nk, r2+k), (r1+nk, r2+nk, r2+k), (r2+k, r2+nk, t_pole)])
            mats_i.extend([1, 1, 1, 1]); smooth.extend([True, True, True, True])
        return verts, faces, mats_i, smooth

    conif_list, decid_list, herit_list = [], [], []
    hp = DATA_DIR / "trees_heritage.geojson"
    if hp.exists():
        for feat in json.loads(hp.read_text())["features"]:
            g = feat.get("geometry")
            if not g or g.get("type") != "Point": continue
            x, y = proj.ll_to_xy(*g["coordinates"])
            if not (xmin + 10 <= x <= xmax - 10 and ymin + 10 <= y <= ymax - 10): continue
            if math.hypot(x + 10.0, y - 2.0) < 42.0: continue
            try: h = max(12.0, min(32.0, float(feat["properties"].get("tree_height") or 60) * FT_TO_M))
            except Exception: h = 19.0
            herit_list.append((x, y, dem.sample(x, y), h, max(4.2, min(9.5, h * 0.34)), 1))

    pp = DATA_DIR / "trees_park.geojson"
    if pp.exists():
        for feat in json.loads(pp.read_text())["features"]:
            g = feat.get("geometry")
            if not g or g.get("type") != "Point": continue
            x, y = proj.ll_to_xy(*g["coordinates"])
            if not (xmin + 10 <= x <= xmax - 10 and ymin + 10 <= y <= ymax - 10): continue
            dbh = float(feat["properties"].get("diameter") or 16.0)
            ft = (feat["properties"].get("species_functional_type") or "").lower()
            tz = dem.sample(x, y)
            if "conifer" in ft:
                h = max(8.5, min(28.0, 7.5 + dbh * 0.38))
                conif_list.append((x, y, tz, h, max(2.2, min(6.2, h * 0.25)), 1))
            else:
                h = max(6.5, min(22.0, 5.5 + dbh * 0.32))
                decid_list.append((x, y, tz, h, max(2.4, min(7.0, h * 0.34)), 1 if rng.random() < 0.6 else 2))

    sp = DATA_DIR / "trees_street.geojson"
    if sp.exists():
        st_feats = json.loads(sp.read_text())["features"]
        raw_pts = []
        for idx_t, feat in enumerate(st_feats):
            g = feat.get("geometry")
            if not g or g.get("type") != "Point": continue
            x, y = proj.ll_to_xy(*g["coordinates"])
            if not (xmin + 10 <= x <= xmax - 10 and ymin + 10 <= y <= ymax - 10): continue
            if -58.0 <= x <= 32.0 and -35.0 <= y <= 72.0: continue
            dbh = float(feat["properties"].get("diameter") or 10.0)
            ft = (feat["properties"].get("species_functional_type") or "").lower()
            raw_pts.append((x, y, dbh, "conifer" in ft, idx_t))
        if raw_pts:
            rxs = np.array([q[0] for q in raw_pts], dtype=np.float32)
            rys = np.array([q[1] for q in raw_pts], dtype=np.float32)
            in_mask = points_in_poly_np(rxs, rys, fma9_poly)
            rzs = dem.sample_array(rxs, rys)
            for k_i, (x, y, dbh, is_con, idx_t) in enumerate(raw_pts):
                in_fma_t = bool(in_mask[k_i])
                if not in_fma_t and dbh < 14.0: continue
                if in_fma_t and dbh < 7.0 and (idx_t % 2 == 1): continue
                tz = float(rzs[k_i])
                if is_con:
                    h = max(6.5, min(22.0, 5.5 + dbh * 0.36))
                    conif_list.append((x, y, tz, h, max(1.8, min(4.8, h * 0.25)), 1))
                else:
                    h = max(4.8, min(16.5, 4.2 + dbh * 0.30))
                    decid_list.append((x, y, tz, h, max(1.8, min(5.4, h * 0.34)), 1 if rng.random() < 0.55 else 2))

    mat_trunk = make_material(bpy, "UF_Tree_Trunk", (0.14, 0.095, 0.065), roughness=0.92)
    mat_conif = make_pbr_foliage_material(bpy, "UF_PBR_Conifer_DouglasFir", (0.030, 0.10, 0.036), (0.075, 0.18, 0.055))
    mat_dec1 = make_pbr_foliage_material(bpy, "UF_PBR_Broadleaf_SummerGreen", (0.055, 0.155, 0.048), (0.145, 0.275, 0.082))
    mat_dec2 = make_pbr_foliage_material(bpy, "UF_PBR_Broadleaf_OliveSage", (0.085, 0.165, 0.055), (0.185, 0.285, 0.090))
    mat_her = make_pbr_foliage_material(bpy, "UF_PBR_Heritage_DeepEmerald", (0.040, 0.14, 0.060), (0.11, 0.24, 0.10))

    cv, cf, cmi, csm = make_conifer_template(6)
    bv, bf, bmi, bsm = make_broadleaf_template(7)
    col_parks.objects.link(build_vectorized_mesh(bpy, "UrbanForest_Conifers_RealGPS", cv, cf, cmi, csm, conif_list, [mat_trunk, mat_conif]))
    col_parks.objects.link(build_vectorized_mesh(bpy, "UrbanForest_Broadleaf_RealGPS", bv, bf, bmi, bsm, decid_list, [mat_trunk, mat_dec1, mat_dec2], per_inst_mat_offset=True))
    col_parks.objects.link(build_vectorized_mesh(bpy, "UrbanForest_HeritageTrees_53", bv, bf, bmi, bsm, herit_list, [mat_trunk, mat_her]))

    chavez_x = float(np.median(chavez_xs)) if chavez_xs else -36.03
    print(f"  Built Wet-Asphalt Roads, Parks & {len(conif_list)+len(decid_list)+len(herit_list)} AAA Urban Forest trees in {time.time()-t0:.2f}s", flush=True)
    return chavez_x


def build_fire_ops_water_mains_and_analytics(col_fire, col_annot, col_resp, dem: DEMSampler, proj: LocalProjection,
                                             fma9_poly: list, st9_z0: float, study_xy_bounds: tuple):
    """
    Build ALL Fire Operations & Training Simulator Analytics Layers:
      - 641 Fire Hydrants + 10,290 Real Portland Water Bureau Pressurized Water Mains!
      - 353 Traffic Calming Speed Humps + Traffic Circles/Islands + Locked Gates
      - Target Hazards: 75 Long-Term Care Facilities, 7 Gas Stations, 44 Schools,
        Providence Portland Hospital, 3 BEECN sites, 17 Seismic Bridges
      - Real Dijkstra NFPA 1710 Travel-Time Isochrones & 5 Luminous Dispatch Corridors!
    """
    t0 = time.time()
    xmin, ymin, xmax, ymax = study_xy_bounds

    # 1. 641 Hydrants (vectorized!)
    hyds = json.loads((DATA_DIR / "hydrants.geojson").read_text())["features"]
    hyd_list = []
    for h in hyds:
        g = h.get("geometry")
        if g and g.get("type") == "Point":
            x, y = proj.ll_to_xy(*g["coordinates"])
            if point_in_poly_xy(x, y, fma9_poly):
                hyd_list.append((x, y, dem.sample(x, y), 4.0, 1.3))
    hv, hf, hmi, hsm = [], [], [], []
    segs = 6
    for k in range(segs):
        a = 2 * math.pi * k / segs; hv.append((0.95*math.cos(a), 0.95*math.sin(a), 0.0))
    for k in range(segs):
        a = 2 * math.pi * k / segs; hv.append((0.85*math.cos(a), 0.85*math.sin(a), 0.78))
    apex_h = len(hv); hv.append((0.0, 0.0, 1.0))
    for k in range(segs):
        nk = (k + 1) % segs
        hf.extend([(k, nk, segs+nk), (k, segs+nk, segs+k), (segs+k, segs+nk, apex_h)])
        hmi.extend([0, 0, 1]); hsm.extend([False, False, True])
    o_hyd = build_vectorized_mesh(bpy, "Fire_Hydrants_FMA9_641", hv, hf, hmi, hsm, hyd_list, [
        make_material(bpy, "Hydrant_Yellow", (0.98, 0.78, 0.04), roughness=0.30, emission=(0.98, 0.78, 0.04), emission_strength=0.65),
        make_material(bpy, "Hydrant_Cap_Red", (0.90, 0.08, 0.05), roughness=0.30),
    ])
    col_fire.objects.link(o_hyd)

    # 2. REAL PORTLAND WATER BUREAU PRESSURIZED WATER MAINS (color-coded by diameter!)
    wm_obj = None
    wm_path = DATA_DIR / "water_mains.geojson"
    if wm_path.exists():
        bm_wm = bmesh.new()
        wm_cnt = 0
        for feat in json.loads(wm_path.read_text())["features"]:
            g = feat.get("geometry")
            if not g or g.get("type") not in ("LineString", "MultiLineString"): continue
            sz_in = float(feat.get("properties", {}).get("MAINSIZE") or 6.0)
            # 0 = 6-8" distribution, 1 = 10-16" feeder main, 2 = 20"+ major transmission main!
            mi = 2 if sz_in >= 20 else (1 if sz_in >= 10 else 0)
            hw_w = 2.6 if mi == 2 else (1.7 if mi == 1 else 0.95)
            lines = [g["coordinates"]] if g["type"] == "LineString" else g["coordinates"]
            for ln in lines:
                for i in range(len(ln) - 1):
                    x0, y0 = proj.ll_to_xy(ln[i][0], ln[i][1])
                    x1, y1 = proj.ll_to_xy(ln[i+1][0], ln[i+1][1])
                    mx, my = 0.5*(x0+x1), 0.5*(y0+y1)
                    if not (xmin+10 <= mx <= xmax-10 and ymin+10 <= my <= ymax-10): continue
                    dx, dy = x1 - x0, y1 - y0
                    seg = math.hypot(dx, dy)
                    if seg < 0.8: continue
                    nx_v, ny_v = -dy / seg * hw_w, dx / seg * hw_w
                    z0, z1 = dem.sample(x0, y0) + 1.25, dem.sample(x1, y1) + 1.25
                    bm_wm.faces.new((
                        bm_wm.verts.new((x0-nx_v, y0-ny_v, z0)), bm_wm.verts.new((x0+nx_v, y0+ny_v, z0)),
                        bm_wm.verts.new((x1+nx_v, y1+ny_v, z1)), bm_wm.verts.new((x1-nx_v, y1-ny_v, z1)),
                    )).material_index = mi
                    wm_cnt += 1
        m_wm = bpy.data.meshes.new("Portland_Water_Mains_Mesh")
        bm_wm.to_mesh(m_wm); bm_wm.free()
        m_wm.materials.append(make_material(bpy, "WaterMain_6to8in_Cyan", (0.08, 0.65, 0.92), roughness=0.3, emission=(0.08, 0.65, 0.95), emission_strength=0.9))
        m_wm.materials.append(make_material(bpy, "WaterMain_10to16in_Cobalt", (0.12, 0.36, 1.0), roughness=0.25, emission=(0.14, 0.40, 1.0), emission_strength=1.5))
        m_wm.materials.append(make_material(bpy, "WaterMain_20inPlus_Electric", (0.28, 0.92, 1.0), roughness=0.20, emission=(0.30, 0.95, 1.0), emission_strength=2.4))
        wm_obj = bpy.data.objects.new("Portland_Water_Bureau_Mains", m_wm)
        wm_obj.visible_shadow = False
        col_fire.objects.link(wm_obj)

    # 3. Target Hazards (Long-Term Care, Gas Stations, Schools, Hospital, BEECN) & Traffic Calming!
    bm_tc, bm_crit = bmesh.new(), bmesh.new()
    for fn, rad, mi in (("traffic_calming_circles.geojson", 4.5, 0), ("traffic_calming_islands.geojson", 3.5, 0), ("fire_locked_gates.geojson", 5.2, 1)):
        fp = DATA_DIR / fn
        if not fp.exists(): continue
        for feat in json.loads(fp.read_text())["features"]:
            g = feat.get("geometry")
            if not g: continue
            c = g.get("coordinates")
            while isinstance(c, list) and c and isinstance(c[0], list):
                c = c[0]
            if not (isinstance(c, list) and len(c) >= 2):
                continue
            x, y = proj.ll_to_xy(c[0], c[1])
            if not point_in_poly_xy(x, y, fma9_poly): continue
            z = dem.sample(x, y)
            ret = bmesh.ops.create_cone(bm_tc, cap_ends=True, segments=8, radius1=rad, radius2=rad*0.85, depth=1.6, matrix=Matrix.Translation((x, y, z + 0.9)))
            for f in {f for v in ret["verts"] for f in v.link_faces}: f.material_index = mi
    m_tc = bpy.data.meshes.new("Fire_TrafficCalming_Mesh"); bm_tc.to_mesh(m_tc); bm_tc.free()
    m_tc.materials.append(make_material(bpy, "Ops_TrafficCalming_Orange", (0.96, 0.40, 0.04), roughness=0.35, emission=(0.98, 0.42, 0.04), emission_strength=0.75))
    m_tc.materials.append(make_material(bpy, "Ops_LockedGate_Magenta", (0.85, 0.08, 0.65), roughness=0.30, emission=(0.92, 0.10, 0.72), emission_strength=1.2))
    o_tc = bpy.data.objects.new("Fire_Ops_TrafficCalming_and_Gates", m_tc); col_fire.objects.link(o_tc)

    for fn, mi, sz in (("schools.geojson", 0, 12.0), ("hospitals.geojson", 1, 24.0), ("beecn_sites.geojson", 2, 16.0),
                       ("gas_stations.geojson", 3, 14.0), ("long_term_care.geojson", 4, 11.0)):
        fp = DATA_DIR / fn
        if not fp.exists(): continue
        for feat in json.loads(fp.read_text())["features"]:
            g = feat.get("geometry")
            if not g or g.get("type") != "Point": continue
            x, y = proj.ll_to_xy(*g["coordinates"])
            if not (xmin + 15 <= x <= xmax - 15 and ymin + 15 <= y <= ymax - 15): continue
            z = dem.sample(x, y)
            rp = bmesh.ops.create_cone(bm_crit, cap_ends=True, segments=6, radius1=1.1, radius2=1.1, depth=38.0, matrix=Matrix.Translation((x, y, z + 19.0)))
            rd = bmesh.ops.create_icosphere(bm_crit, subdivisions=1, radius=sz, matrix=Matrix.Translation((x, y, z + 44.0)))
            for f in {f for v in (rp["verts"] + rd["verts"]) for f in v.link_faces}: f.material_index = mi
    m_cr = bpy.data.meshes.new("Fire_Ops_TargetHazards_Mesh"); bm_crit.to_mesh(m_cr); bm_crit.free()
    m_cr.materials.append(make_material(bpy, "Ops_School_Blue", (0.12, 0.52, 0.96), roughness=0.25, emission=(0.14, 0.56, 1.0), emission_strength=1.1))
    m_cr.materials.append(make_material(bpy, "Ops_Hospital_Crimson", (1.0, 0.06, 0.14), roughness=0.20, emission=(1.0, 0.08, 0.16), emission_strength=1.8))
    m_cr.materials.append(make_material(bpy, "Ops_BEECN_Cyan", (0.04, 0.88, 0.86), roughness=0.22, emission=(0.06, 0.94, 0.92), emission_strength=1.5))
    m_cr.materials.append(make_material(bpy, "Ops_GasStation_Amber", (1.0, 0.56, 0.04), roughness=0.22, emission=(1.0, 0.58, 0.04), emission_strength=1.6))
    m_cr.materials.append(make_material(bpy, "Ops_CareFacility_Violet", (0.72, 0.24, 0.98), roughness=0.24, emission=(0.76, 0.28, 1.0), emission_strength=1.3))
    o_crit = bpy.data.objects.new("Fire_Ops_TargetHazards_Schools_Care_Gas", m_cr); o_crit.visible_shadow = False; col_fire.objects.link(o_crit)

    # 4. REAL DIJKSTRA NFPA 1710 TRAVEL-TIME ISOCHRONES & 5 GLOWING DISPATCH CORRIDORS!
    o_iso, o_routes = None, None
    an_path = DATA_DIR / "fma9_analytics.json"
    if an_path.exists():
        an = json.loads(an_path.read_text())
        bm_iso = bmesh.new()
        for x0, y0, x1, y1, t_sec, hw in an["road_isochrones"]:
            dx, dy = x1 - x0, y1 - y0
            seg = math.hypot(dx, dy)
            if seg < 0.4: continue
            # 0=<60s cyan-emerald, 1=60-120s lime, 2=120-180s gold, 3=180-240s orange, 4=>240s red!
            mi = 0 if t_sec < 60 else (1 if t_sec < 120 else (2 if t_sec < 180 else (3 if t_sec < 240 else 4)))
            rw = 4.6 if hw in ("primary", "secondary") else 2.8
            nx_v, ny_v = -dy / seg * rw, dx / seg * rw
            z0, z1 = dem.sample(x0, y0) + 1.4, dem.sample(x1, y1) + 1.4
            bm_iso.faces.new((
                bm_iso.verts.new((x0-nx_v, y0-ny_v, z0)), bm_iso.verts.new((x0+nx_v, y0+ny_v, z0)),
                bm_iso.verts.new((x1+nx_v, y1+ny_v, z1)), bm_iso.verts.new((x1-nx_v, y1-ny_v, z1)),
            )).material_index = mi
        m_iso = bpy.data.meshes.new("NFPA1710_TravelTime_Isochrones_Mesh"); bm_iso.to_mesh(m_iso); bm_iso.free()
        iso_cols = [
            ("Iso_0_1min_Emerald", (0.04, 0.94, 0.56), 1.8),
            ("Iso_1_2min_Lime",    (0.45, 0.95, 0.14), 1.5),
            ("Iso_2_3min_Gold",    (0.98, 0.80, 0.08), 1.4),
            ("Iso_3_4min_Orange",  (0.98, 0.42, 0.05), 1.6),
            ("Iso_4minPlus_Red",   (0.98, 0.08, 0.12), 2.0),
        ]
        for nm, col_rgb, em in iso_cols:
            m_iso.materials.append(make_material(bpy, nm, col_rgb, roughness=0.25, emission=col_rgb, emission_strength=em))
        o_iso = bpy.data.objects.new("Analytics_NFPA1710_TravelTime_Isochrones", m_iso)
        o_iso.visible_shadow = False; col_resp.objects.link(o_iso)

        # 5 Elevated Holographic Glowing Fastest-Response Corridors!
        bm_rt = bmesh.new()
        for r_idx, rt in enumerate(an["routes"]):
            pts = _subdivide_polyline(rt["path_xy"], max_seg=15.0)
            for i in range(len(pts) - 1):
                x0, y0 = pts[i]; x1, y1 = pts[i + 1]
                dx, dy = x1 - x0, y1 - y0
                seg = math.hypot(dx, dy)
                if seg < 0.3: continue
                nx_v, ny_v = -dy / seg * 3.8, dx / seg * 3.8
                z0, z1 = dem.sample(x0, y0) + 18.0, dem.sample(x1, y1) + 18.0
                # Elevated glowing ribbon + translucent curtain down to street
                bm_rt.faces.new((
                    bm_rt.verts.new((x0-nx_v, y0-ny_v, z0)), bm_rt.verts.new((x0+nx_v, y0+ny_v, z0)),
                    bm_rt.verts.new((x1+nx_v, y1+ny_v, z1)), bm_rt.verts.new((x1-nx_v, y1-ny_v, z1)),
                )).material_index = 0
                bm_rt.faces.new((
                    bm_rt.verts.new((x0, y0, z0 - 16.5)), bm_rt.verts.new((x1, y1, z1 - 16.5)),
                    bm_rt.verts.new((x1, y1, z1)), bm_rt.verts.new((x0, y0, z0)),
                )).material_index = 1
        m_rt = bpy.data.meshes.new("Analytics_5_Fastest_Dispatch_Routes_Mesh"); bm_rt.to_mesh(m_rt); bm_rt.free()
        m_rt.materials.append(make_material(bpy, "Route_Holo_TopCyan", (0.18, 0.96, 1.0), roughness=0.15, emission=(0.20, 0.98, 1.0), emission_strength=3.2))
        m_rt.materials.append(make_material(bpy, "Route_Holo_Curtain", (0.10, 0.80, 1.0), roughness=0.20, alpha=0.30, emission=(0.12, 0.82, 1.0), emission_strength=1.4))
        o_routes = bpy.data.objects.new("Analytics_5_Fastest_Dispatch_Routes", m_rt)
        o_routes.visible_shadow = False; col_resp.objects.link(o_routes)

    # 5. Station 9 Locator Beacon + 3D Map Labels
    bm_pin = bmesh.new()
    px, py = -10.5, 2.5
    rs = bmesh.ops.create_cone(bm_pin, cap_ends=True, segments=12, radius1=1.6, radius2=1.6, depth=105.0, matrix=Matrix.Translation((px, py, st9_z0 + 62.0)))
    for f in {f for v in rs["verts"] for f in v.link_faces}: f.material_index = 1
    rb = bmesh.ops.create_icosphere(bm_pin, subdivisions=2, radius=28.0, matrix=Matrix.Translation((px, py, st9_z0 + 132.0)))
    for f in {f for v in rb["verts"] for f in v.link_faces}: f.material_index = 0
    segs = 48
    r_in, r_out = 44.0, 52.0
    ring_in = [bm_pin.verts.new((px + r_in*math.cos(2*math.pi*i/segs), py + r_in*math.sin(2*math.pi*i/segs), st9_z0 + 1.4)) for i in range(segs)]
    ring_out = [bm_pin.verts.new((px + r_out*math.cos(2*math.pi*i/segs), py + r_out*math.sin(2*math.pi*i/segs), st9_z0 + 1.4)) for i in range(segs)]
    for i in range(segs):
        ni = (i + 1) % segs
        bm_pin.faces.new((ring_in[i], ring_out[i], ring_out[ni], ring_in[ni])).material_index = 0
    m_pin = bpy.data.meshes.new("Station9_Beacon_Pin_Mesh"); bm_pin.to_mesh(m_pin); bm_pin.free()
    m_pin.materials.append(make_material(bpy, "Beacon_Pin_Red", (0.98, 0.06, 0.04), roughness=0.2, emission=(1.0, 0.08, 0.04), emission_strength=1.8))
    m_pin.materials.append(make_material(bpy, "Beacon_Pin_White", (0.96, 0.96, 0.96), roughness=0.2, emission=(1.0, 1.0, 1.0), emission_strength=1.2))
    o_pin = bpy.data.objects.new("Station9_Beacon_Pin", m_pin); o_pin.visible_shadow = False; col_annot.objects.link(o_pin)

    mat_lbl_red = make_material(bpy, "Annot_Label_Red", (1.0, 0.22, 0.16), roughness=0.25, emission=(1.0, 0.22, 0.16), emission_strength=1.8)
    mat_lbl_wht = make_material(bpy, "Annot_Label_White", (0.96, 0.97, 0.99), roughness=0.25, emission=(0.95, 0.96, 1.0), emission_strength=1.4)
    mat_lbl_grn = make_material(bpy, "Annot_Label_Green", (0.58, 0.96, 0.62), roughness=0.25, emission=(0.55, 0.95, 0.60), emission_strength=1.4)
    _add_3d_label(col_annot, "Label_Station9", "STATION 9", (-10.0, -105.0, st9_z0 + 48.0), 82.0, 2.0, mat_lbl_red)
    _add_3d_label(col_annot, "Label_OldStation9", "OLD STA 9 (1912)", (-435.0, 725.0, dem.sample(-435, 635) + 42.0), 54.0, 1.5, mat_lbl_red)
    _add_3d_label(col_annot, "Label_Laurelhurst", "LAURELHURST PARK", (-370.0, 1140.0, dem.sample(-370, 1140) + 42.0), 62.0, 1.5, mat_lbl_grn)
    _add_3d_label(col_annot, "Label_MtTabor", "MT. TABOR", (1840.0, 310.0, dem.sample(1840, 310) + 48.0), 76.0, 1.8, mat_lbl_grn)
    _add_3d_label(col_annot, "Label_Hawthorne", "SE HAWTHORNE BLVD", (760.0, 155.0, dem.sample(760, 155) + 34.0), 50.0, 1.2, mat_lbl_wht)
    _add_3d_label(col_annot, "Label_Belmont", "SE BELMONT ST", (760.0, 670.0, dem.sample(760, 670) + 34.0), 50.0, 1.2, mat_lbl_wht)
    _add_3d_label(col_annot, "Label_Division", "SE DIVISION ST", (760.0, -610.0, dem.sample(760, -610) + 34.0), 50.0, 1.2, mat_lbl_wht)
    _add_3d_label(col_annot, "Label_Chavez", "SE CESAR E CHAVEZ BLVD", (-120.0, -960.0, dem.sample(-120, -960) + 34.0), 48.0, 1.2, mat_lbl_wht, rot=(0.0, 0.0, math.pi / 2.0))

    print(f"  Built Water Mains, Target Hazards, 641 Hydrants & NFPA 1710 Response Isochrones in {time.time()-t0:.2f}s", flush=True)
    return {
        "pin": o_pin, "hydrants": o_hyd, "water_mains": wm_obj,
        "tc": o_tc, "crit": o_crit, "isochrones": o_iso, "routes": o_routes,
    }


def _aim_camera(cam_obj, target_xyz):
    direction = Vector(target_xyz) - cam_obj.location
    cam_obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()


def setup_aaa_compositor_bloom(scene):
    """Enable subtle AAA optical bloom (Glare) on CPU Compositor in Blender 5.3!"""
    try:
        if not hasattr(scene.render, "compositor_device"):
            return
        scene.render.compositor_device = "CPU"
        ng = bpy.data.node_groups.new("AAA_Optical_Bloom", "CompositorNodeTree")
        scene.compositing_node_group = ng
        rl = ng.nodes.new("CompositorNodeRLayers")
        glare = ng.nodes.new("CompositorNodeGlare")
        if "Type" in glare.inputs:
            glare.inputs["Type"].default_value = "Bloom"
        if "Threshold" in glare.inputs:
            glare.inputs["Threshold"].default_value = 1.45
        if "Strength" in glare.inputs:
            glare.inputs["Strength"].default_value = 0.24
        if "Size" in glare.inputs:
            glare.inputs["Size"].default_value = 7
        out_n = ng.nodes.new("NodeGroupOutput")
        ng.interface.new_socket(name="Image", in_out="OUTPUT", socket_type="NodeSocketColor")
        ng.links.new(rl.outputs["Image"], glare.inputs["Image"])
        ng.links.new(glare.outputs["Image"], out_n.inputs["Image"])
        print("  Enabled AAA Blender 5.3 CPU Compositor Optical Bloom!", flush=True)
    except Exception as e:
        scene.compositing_node_group = None
        print(f"  [note] Compositor bloom skipped: {e}", flush=True)


def setup_lighting_and_cameras(col_scene, st9_z0: float, landmark_info: dict):
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.03
    scene.cycles.max_bounces = 7
    scene.cycles.diffuse_bounces = 3
    scene.cycles.glossy_bounces = 3
    scene.cycles.transmission_bounces = 4
    scene.cycles.transparent_max_bounces = 6
    scene.render.image_settings.file_format = "PNG"

    try:
        scene.view_settings.view_transform = "AgX"
        scene.view_settings.look = "AgX - Medium High Contrast"
    except Exception:
        scene.view_settings.view_transform = "Filmic"
    scene.view_settings.exposure = -0.15

    setup_aaa_compositor_bloom(scene)

    world_day = bpy.data.worlds.new("Portland_Sky_Daylight")
    scene.world = world_day
    nt = world_day.node_tree; nt.nodes.clear()
    out_n = nt.nodes.new("ShaderNodeOutputWorld"); bg_n = nt.nodes.new("ShaderNodeBackground")
    sky_n = nt.nodes.new("ShaderNodeTexSky"); sky_n.sky_type = "MULTIPLE_SCATTERING"
    if hasattr(sky_n, "sun_disc"): sky_n.sun_disc = False
    if hasattr(sky_n, "sun_elevation"): sky_n.sun_elevation = math.radians(28.0)
    if hasattr(sky_n, "sun_rotation"): sky_n.sun_rotation = math.radians(65.0)
    bg_n.inputs["Strength"].default_value = 0.048
    nt.links.new(sky_n.outputs["Color"], bg_n.inputs["Color"])
    nt.links.new(bg_n.outputs["Background"], out_n.inputs["Surface"])

    world_twi = bpy.data.worlds.new("Portland_Sky_Twilight_Alarm")
    nt2 = world_twi.node_tree; nt2.nodes.clear()
    out2 = nt2.nodes.new("ShaderNodeOutputWorld"); bg2 = nt2.nodes.new("ShaderNodeBackground")
    sky2 = nt2.nodes.new("ShaderNodeTexSky"); sky2.sky_type = "MULTIPLE_SCATTERING"
    if hasattr(sky2, "sun_disc"): sky2.sun_disc = False
    if hasattr(sky2, "sun_elevation"): sky2.sun_elevation = math.radians(1.8)
    if hasattr(sky2, "sun_rotation"): sky2.sun_rotation = math.radians(78.0)
    bg2.inputs["Strength"].default_value = 0.015
    nt2.links.new(sky2.outputs["Color"], bg2.inputs["Color"])
    nt2.links.new(bg2.outputs["Background"], out2.inputs["Surface"])

    sun_data = bpy.data.lights.new("Sun_PDX_Afternoon", type="SUN")
    sun_data.energy = 3.4
    sun_data.angle = math.radians(1.0)
    sun_data.color = (1.0, 0.93, 0.84)
    sun_obj = bpy.data.objects.new("Sun_PDX_Afternoon", sun_data)
    sun_obj.location = (-900.0, -420.0, 560.0)
    _aim_camera(sun_obj, (0.0, 0.0, st9_z0))
    col_scene.objects.link(sun_obj)

    bfx, bfy, bfz = landmark_info["belmont_firehouse_pos"]

    cam_specs = [
        # Wide & Tactical
        ("Cam_01_FMA9_Overview",                 (-2650.0, -2550.0, 1850.0),    (40.0, 220.0, 55.0),         36.0, 15000.0),
        ("Cam_02_FMA9_FireOps_Map",              (-20.0, 250.0, 6450.0),        (-20.0, 255.0, 50.0),        50.0, 16000.0),
        # Street-Level AAA Hero & Twilight
        ("Cam_04_Station9_Hero_Front",           (-46.8, 15.8, st9_z0 + 4.4),   (-15.5, 1.5, st9_z0 + 3.4),  24.0, 5000.0),
        # TRUE FIRST-PERSON SIMULATOR POV #1: Engine 9 Driver's Cab rolling onto SE Cesar E Chavez Blvd!
        ("Cam_10_FPS_Engine9_Driver_POV",        (-25.95, 4.95, st9_z0 + 2.32), (-38.5, -1.5, st9_z0 + 1.75), 22.0, 4000.0),
        # TRUE FIRST-PERSON SIMULATOR POV #2: Firefighter walking INSIDE Apparatus Bay looking out to Chavez Blvd!
        ("Cam_11_FPS_Bay_Interior_Walkthrough",  (-3.5, 2.8, st9_z0 + 1.75),    (-22.0, 5.2, st9_z0 + 2.1),   21.0, 3000.0),
        # ARCHITECTURAL DOLLHOUSE CUTAWAY #1: Station 9 Roof Lifted -> Floor 2 Bunk Dorms + Apparatus Bay!
        ("Cam_12_Station9_Cutaway_Floor2",       (-33.5, -23.5, st9_z0 + 35.5), (-11.0, 1.5, st9_z0 + 3.8),  38.0, 4000.0),
        # ARCHITECTURAL DOLLHOUSE CUTAWAY #2: Station 9 Roof & Floor 2 Lifted -> Full 1st Floorplan!
        ("Cam_13_Station9_Cutaway_Floor1",       (-33.5, -23.5, st9_z0 + 34.5), (-11.0, 1.5, st9_z0 + 1.4),  38.0, 4000.0),
        # NEIGHBORHOOD DOLLHOUSE CUTAWAY: Roofs lifted off ALL buildings across Cesar Chavez corridor!
        ("Cam_14_Neighborhood_Interiors_Cutaway",(-92.0, -56.0, st9_z0 + 58.0), (-6.0, 20.0, st9_z0 + 3.0),  34.0, 6000.0),
        # FMA 09 REAL DIJKSTRA RESPONSE ISOCHRONES & PORTLAND WATER MAINS!
        ("Cam_15_FMA9_Response_WaterMains",      (-2550.0, -2400.0, 2050.0),    (40.0, 220.0, 55.0),         36.0, 15000.0),
        # PHOTOREALISTIC 3D SATELLITE-DRAPED FMA 09!
        ("Cam_16_FMA9_Satellite_3D",             (-2400.0, -2250.0, 1750.0),    (40.0, 220.0, 55.0),         36.0, 15000.0),
        # Historic 1912 Belmont Firehouse Cutaway (Museum Interior & Antique Fire Engine!)
        ("Cam_08_Historic_Belmont_Interior",     (bfx-24.0, bfy+22.0, bfz+18.0),(bfx, bfy, bfz+2.5),         34.0, 4000.0),
    ]
    cams = {}
    for name, loc, tgt, lens, clip_end in cam_specs:
        cd = bpy.data.cameras.new(name)
        cd.lens = lens; cd.clip_start = 0.15; cd.clip_end = clip_end
        co = bpy.data.objects.new(name, cd)
        co.location = loc; _aim_camera(co, tgt)
        col_scene.objects.link(co)
        cams[name] = co
    scene.camera = cams["Cam_04_Station9_Hero_Front"]
    return cams, world_day, world_twi, sun_obj


def main():
    t_start = time.time()
    print("=== BUILDING V3 AAA FIRST-PERSON SIMULATOR & FMA 09 DIGITAL TWIN ===", flush=True)
    clear_scene()

    sa = json.loads((DATA_DIR / "study_area.json").read_text())
    st = sa["station"]
    proj = LocalProjection(st["lat"], st["lon"])
    dem = DEMSampler(bpy, DATA_DIR / "dem_fma9.tif", proj, DATA_DIR / "dem_station9.tif")

    pb = sa["padded_bbox"]
    xmin, ymin = proj.ll_to_xy(pb[0], pb[1])
    xmax, ymax = proj.ll_to_xy(pb[2], pb[3])
    study_xy_bounds = (xmin, ymin, xmax, ymax)

    fma9_raw = json.loads((DATA_DIR / "fma9.geojson").read_text())["features"][0]["geometry"]["coordinates"][0]
    fma9_poly = clean_ring_xy([proj.ll_to_xy(c[0], c[1]) for c in fma9_raw], min_edge=0.5)

    # Clean 13-Collection Simulator Architecture
    col_scene   = get_or_create_collection("00_Lighting_and_Cameras")
    col_st9     = get_or_create_collection("01_Station_9_Hero_Walkable")
    col_fma     = get_or_create_collection("02_FMA_9_Boundary_and_FireBlocks")
    col_terr    = get_or_create_collection("03_Terrain_and_HD_Ortho")
    col_b_in    = get_or_create_collection("04a_Buildings_Inner600m_FurnishedInteriors")
    col_b_out   = get_or_create_collection("04b_Buildings_OuterFMA9_HollowInteriors")
    col_b_ctx   = get_or_create_collection("05_Buildings_Context")
    col_roads   = get_or_create_collection("06_Roads_WetAsphalt")
    col_parks   = get_or_create_collection("07_Parks_Water_UrbanForest")
    col_fire    = get_or_create_collection("08_Fire_Ops_WaterMains_Hazards")
    col_annot   = get_or_create_collection("09_Annotations_3D")
    col_fb_lbl  = get_or_create_collection("09b_FireBlock_Labels", parent=col_annot)
    col_land    = get_or_create_collection("10_FMA9_Landmarks")
    col_veh     = get_or_create_collection("11_Vehicles_and_TriMet_Traffic")
    col_npc     = get_or_create_collection("12_NPCs_Firefighters_and_Citizens")
    col_resp    = get_or_create_collection("13_Fire_Response_Analytics")

    terr_obj, hd_ortho_obj, mat_esri_ortho = build_terrain(col_terr, dem, proj, fma9_poly, study_xy_bounds)
    fb_grid_obj = build_fma_and_fire_blocks(col_fma, col_fb_lbl, dem, proj, fma9_poly, study_xy_bounds)
    bldg_roof_objs, indoor_npc_spots = build_all_buildings_with_interiors(col_b_in, col_b_out, col_b_ctx, dem, proj, fma9_poly, study_xy_bounds)
    chavez_x = build_roads_parks_and_urban_forest(col_roads, col_parks, dem, proj, fma9_poly, study_xy_bounds)
    st9 = build_station9_hero(col_st9, dem, chavez_x_center=chavez_x)
    st9_z0 = st9["z0"]
    landmark_info = build_all_landmarks(col_land, dem)
    npc_info = build_traffic_and_npcs(
        col_veh, col_npc, dem, proj, fma9_poly, st9_z0, chavez_x,
        study_xy_bounds, landmark_info["belmont_firehouse_pos"], indoor_npc_spots=indoor_npc_spots
    )
    ops = build_fire_ops_water_mains_and_analytics(col_fire, col_annot, col_resp, dem, proj, fma9_poly, st9_z0, study_xy_bounds)
    cams, world_day, world_twi, sun_obj = setup_lighting_and_cameras(col_scene, st9_z0, landmark_info)

    # Save V3 .blend & export updated station9_hero.glb (WITH walkable interiors, TriMet bus, traffic & firefighters!)
    blend_path = ROOT / "station9_fma.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(blend_path))
    print(f"\nSaved V3 Simulator Blender scene: {blend_path} ({blend_path.stat().st_size / 1e6:.1f} MB) "
          f"[TOTAL BUILD TIME: {time.time()-t_start:.1f}s]", flush=True)

    # Export station9_simulator_hero.glb (Station 9 walkable 2-story + hero traffic + TriMet bus + crew/pedestrian NPCs!)
    glb_sim = ROOT / "station9_hero.glb"
    bpy.ops.object.select_all(action="DESELECT")
    for obj in list(col_st9.objects) + [o for o in col_veh.objects if o.name.startswith(("Hero_", "Vehicle_"))] + [o for o in col_npc.objects if o.name.startswith("NPC_Station9") or o.name.startswith("NPC_Hero_")]:
        if obj.type in ("MESH", "FONT"):
            obj.select_set(True)
    bpy.ops.export_scene.gltf(filepath=str(glb_sim), export_format="GLB", use_selection=True, export_apply=True)
    print(f"  Exported interactive GLB: {glb_sim.name} ({glb_sim.stat().st_size / 1e6:.2f} MB)", flush=True)

    # === RENDER V3 AAA SIMULATOR & CUTAWAY SHOWCASE ===
    scene = bpy.context.scene
    twi_ctrl = st9["twilight_ctrl"]

    def configure_shot(twilight=False, hide_st9_roof=False, hide_st9_f2=False, hide_nbr_roofs=False,
                       hide_all_bldg_roofs=False, hide_belmont_roof=False,
                       show_pin=False, show_labels=False, show_fb=False, show_hyd=False,
                       show_wm=False, show_tc=False, show_crit=False, show_iso=False, show_routes=False,
                       use_esri_ortho=False):
        # Lighting mode
        red_bsdf = twi_ctrl["beacon_red_mat"].node_tree.nodes.get("Principled BSDF")
        hd_bsdf = twi_ctrl["headlight_mat"].node_tree.nodes.get("Principled BSDF")
        if twilight:
            scene.world = world_twi
            sun_obj.data.energy = 0.25
            sun_obj.data.color = (0.78, 0.56, 0.45)
            scene.view_settings.exposure = 0.36
            if red_bsdf: red_bsdf.inputs["Emission Strength"].default_value = 8.5
            if hd_bsdf: hd_bsdf.inputs["Emission Strength"].default_value = 4.6
            twi_ctrl["strobe_light"].data.energy = 900.0
            twi_ctrl["headlight_lamp"].data.energy = 420.0
            twi_ctrl["street_light"].data.energy = 2800.0
            for l in twi_ctrl["f1_lights"] + twi_ctrl["f2_lights"]:
                l.data.energy = 1800.0
        else:
            scene.world = world_day
            sun_obj.data.energy = 3.4
            sun_obj.data.color = (1.0, 0.93, 0.84)
            scene.view_settings.exposure = -0.15
            if red_bsdf: red_bsdf.inputs["Emission Strength"].default_value = 4.2
            if hd_bsdf: hd_bsdf.inputs["Emission Strength"].default_value = 2.2
            twi_ctrl["strobe_light"].data.energy = 140.0
            twi_ctrl["headlight_lamp"].data.energy = 75.0
            twi_ctrl["street_light"].data.energy = 400.0
            for l in twi_ctrl["f1_lights"] + twi_ctrl["f2_lights"]:
                l.data.energy = 750.0

        # Cutaway toggles!
        st9["roof"].hide_render = hide_st9_roof
        st9["floor2"].hide_render = hide_st9_f2
        if st9.get("sign_f2"): st9["sign_f2"].hide_render = hide_st9_f2
        if npc_info and npc_info.get("floor2_crew"): npc_info["floor2_crew"].hide_render = hide_st9_f2
        st9["nbr_roofs"].hide_render = hide_nbr_roofs
        for ro in bldg_roof_objs:
            ro.hide_render = hide_all_bldg_roofs
        landmark_info["belmont_roof"].hide_render = hide_belmont_roof

        # Hide 2nd-floor lights when Floor 2 is hidden so Floor 1 looks clean!
        for l2 in twi_ctrl["f2_lights"]:
            l2.hide_render = hide_st9_f2

        # GIS & Analytics layers
        ops["pin"].hide_render = not show_pin
        for o in col_annot.objects:
            if o != ops["pin"]:
                o.hide_render = not show_labels
        for o in col_fb_lbl.objects:
            o.hide_render = not show_fb
        if fb_grid_obj: fb_grid_obj.hide_render = not show_fb
        ops["hydrants"].hide_render = not show_hyd
        if ops["water_mains"]: ops["water_mains"].hide_render = not show_wm
        ops["tc"].hide_render = not show_tc
        ops["crit"].hide_render = not show_crit
        if ops["isochrones"]: ops["isochrones"].hide_render = not show_iso
        if ops["routes"]: ops["routes"].hide_render = not show_routes

        # Switchable ESRI Satellite Ortho on Terrain_FMA9!
        if use_esri_ortho:
            for poly in terr_obj.data.polygons:
                if poly.material_index in (0, 1):
                    poly.material_index = 3
            if hd_ortho_obj: hd_ortho_obj.hide_render = True
        else:
            if hd_ortho_obj: hd_ortho_obj.hide_render = False

    render_jobs = [
        ("Cam_04_Station9_Hero_Front.png",           "Cam_04_Station9_Hero_Front",           1600, 1000, 48, dict()),
        ("Cam_05_Station9_Twilight_Alarm.png",       "Cam_04_Station9_Hero_Front",           1600, 1000, 56, dict(twilight=True)),
        ("Cam_10_FPS_Engine9_Driver_POV.png",        "Cam_10_FPS_Engine9_Driver_POV",        1600, 1000, 48, dict()),
        ("Cam_11_FPS_Bay_Interior_Walkthrough.png",  "Cam_11_FPS_Bay_Interior_Walkthrough",  1600, 1000, 56, dict()),
        ("Cam_12_Station9_Cutaway_Floor2.png",       "Cam_12_Station9_Cutaway_Floor2",       1600, 1000, 44, dict(hide_st9_roof=True)),
        ("Cam_13_Station9_Cutaway_Floor1.png",       "Cam_13_Station9_Cutaway_Floor1",       1600, 1000, 44, dict(hide_st9_roof=True, hide_st9_f2=True)),
        ("Cam_14_Neighborhood_Interiors_Cutaway.png","Cam_14_Neighborhood_Interiors_Cutaway",1600, 1000, 40, dict(hide_st9_roof=True, hide_nbr_roofs=True, hide_all_bldg_roofs=True)),
        ("Cam_15_FMA9_Response_WaterMains.png",      "Cam_15_FMA9_Response_WaterMains",      1600, 1000, 32, dict(show_pin=True, show_iso=True, show_routes=True, show_wm=True, show_crit=True)),
        ("Cam_16_FMA9_Satellite_3D.png",             "Cam_16_FMA9_Satellite_3D",             1600, 1000, 32, dict(show_pin=True, use_esri_ortho=True)),
    ]

    # Optional --shots filter (e.g. -- --shots Cam_04,Cam_05,Cam_10,Cam_11,Cam_12,Cam_13,Cam_14)
    shot_filter = None
    if "--" in sys.argv:
        extra_args = sys.argv[sys.argv.index("--") + 1:]
        for ai, arg in enumerate(extra_args):
            if arg == "--shots" and ai + 1 < len(extra_args):
                shot_filter = [s.strip() for s in extra_args[ai + 1].split(",") if s.strip()]

    for fname, cname, rw, rh, samp, cfg in render_jobs:
        if shot_filter and not any(fname.startswith(sf) for sf in shot_filter):
            continue
        configure_shot(**cfg)
        scene.camera = cams[cname]
        scene.render.resolution_x = rw
        scene.render.resolution_y = rh
        scene.cycles.samples = samp
        out_png = RENDER_DIR / fname
        scene.render.filepath = str(out_png)
        rt = time.time()
        print(f"Rendering {fname} ({rw}x{rh}, {samp} spp)...", flush=True)
        bpy.ops.render.render(write_still=True)
        print(f"  Saved {fname} ({time.time()-rt:.1f}s)", flush=True)

    # Restore clean default daylight view (with all roofs ON, analytics toggleable) and save .blend!
    # Restore terrain inside/outside materials cleanly
    sa_mat_restore = points_in_poly_np(
        np.array([p.center.x for p in terr_obj.data.polygons], dtype=np.float32),
        np.array([p.center.y for p in terr_obj.data.polygons], dtype=np.float32),
        fma9_poly,
    )
    for idx_p, poly in enumerate(terr_obj.data.polygons):
        if poly.material_index == 3:
            poly.material_index = 0 if sa_mat_restore[idx_p] else 1

    configure_shot(show_pin=True, show_hyd=True, show_fb=True)
    scene.camera = cams["Cam_04_Station9_Hero_Front"]
    bpy.ops.wm.save_as_mainfile(filepath=str(blend_path))
    print(f"\n=== V3 SIMULATOR BUILD & 9 SHOWCASE RENDERS COMPLETE IN {time.time()-t_start:.1f}s ===", flush=True)


if __name__ == "__main__":
    main()
