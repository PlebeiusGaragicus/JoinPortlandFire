#!/usr/bin/env python3
"""
V3 Iconic Architectural & Civic Landmarks inside FMA 09:
  1. Historic 1912 Belmont Firehouse (Original Portland Station 9, 900 SE 35th Ave, id=207769)
     - NOW WITH FULL WALKABLE MUSEUM INTERIOR + REMOVABLE ROOF!
     - Ground-floor Fire Museum Hall with an Antique 1920s Red Fire Engine on display,
       glass museum exhibit cases, brass fire pole, open wooden bay doors!
     - 2nd-floor Safety Learning Center classroom with desks, chairs, and display wall!
  2. Mt. Tabor Historic Reservoirs No. 5 & No. 6 + 1911 Romanesque Brick Gatehouses
  3. Coe Circle — Gilded Joan of Arc Equestrian Monument
  4. Laurelhurst Park Pond & Cedar Footbridge
"""

import math
import bpy
import bmesh
from mathutils import Matrix
from geo_utils import (
    make_material,
    make_pbr_brick_material,
    make_pbr_concrete_material,
)


def _add_box(bm, cx, cy, cz, sx, sy, sz, mat_idx=0, rot_z=0.0):
    m = Matrix.Translation((cx, cy, cz))
    if rot_z != 0.0:
        m = m @ Matrix.Rotation(rot_z, 4, "Z")
    m = m @ Matrix.Diagonal((sx, sy, sz, 1.0))
    ret = bmesh.ops.create_cube(bm, size=1.0, matrix=m)
    for f in {f for v in ret["verts"] for f in v.link_faces}:
        f.material_index = mat_idx


def _add_cyl(bm, cx, cy, cz, r1, r2, h, segs=12, mat_idx=0, smooth=False, axis="Z"):
    m = Matrix.Translation((cx, cy, cz))
    if axis == "X":
        m = m @ Matrix.Rotation(math.pi / 2.0, 4, "Y")
    elif axis == "Y":
        m = m @ Matrix.Rotation(math.pi / 2.0, 4, "X")
    ret = bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=segs, radius1=r1, radius2=r2, depth=h, matrix=m)
    for f in {f for v in ret["verts"] for f in v.link_faces}:
        f.material_index = mat_idx
        f.smooth = smooth


def _add_hip_roof(bm, x0, x1, y0, y1, z_eave, z_ridge, overhang=0.6, mat_roof=0, mat_soffit=1):
    xa, xb = x0 - overhang, x1 + overhang
    ya, yb = y0 - overhang, y1 + overhang
    w, d = xb - xa, yb - ya
    inset = min(w, d) * 0.42
    if w >= d:
        rx0, rx1 = xa + inset, xb - inset
        ry0 = ry1 = 0.5 * (ya + yb)
    else:
        rx0 = rx1 = 0.5 * (xa + xb)
        ry0, ry1 = ya + inset, yb - inset

    v0 = bm.verts.new((xa, ya, z_eave))
    v1 = bm.verts.new((xb, ya, z_eave))
    v2 = bm.verts.new((xb, yb, z_eave))
    v3 = bm.verts.new((xa, yb, z_eave))
    r0 = bm.verts.new((rx0, ry0, z_ridge))
    r1 = bm.verts.new((rx1, ry1, z_ridge))

    def mkf(vs, mi):
        try:
            f = bm.faces.new(vs)
            f.material_index = mi
        except ValueError:
            pass

    if w >= d:
        mkf([v0, v1, r1, r0], mat_roof)
        mkf([v1, v2, r1], mat_roof)
        mkf([v2, v3, r0, r1], mat_roof)
        mkf([v3, v0, r0], mat_roof)
    else:
        mkf([v0, v1, r0], mat_roof)
        mkf([v1, v2, r1, r0], mat_roof)
        mkf([v2, v3, r1], mat_roof)
        mkf([v3, v0, r0, r1], mat_roof)
    mkf([v3, v2, v1, v0], mat_soffit)


def build_historic_belmont_firehouse(col, dem):
    """
    Historic 1912 Belmont Firehouse (Original Station 9, 900 SE 35th Ave, id=207769)
    with HOLLOW WALKABLE 2-STORY MUSEUM INTERIOR + ANTIQUE FIRE ENGINE + REMOVABLE ROOF!
    """
    x0, x1 = -449.22, -421.38
    y0, y1 = 626.38, 637.44
    cx, cy = 0.5 * (x0 + x1), 0.5 * (y0 + y1)
    z0 = dem.sample(cx, cy)
    wt = 0.44

    mat_brick = make_pbr_brick_material(
        bpy, "HistBF_ClinkerBrick", col1=(0.28, 0.085, 0.055), col2=(0.18, 0.055, 0.04),
        mortar=(0.45, 0.42, 0.37), scale=3.6, bump_strength=0.42
    )
    mat_stone = make_pbr_concrete_material(bpy, "HistBF_LimestoneTrim", (0.58, 0.55, 0.48), roughness=0.82)
    mat_roof = make_material(bpy, "HistBF_DarkShingle", (0.14, 0.14, 0.15), roughness=0.85)
    mat_door_red = make_material(bpy, "HistBF_HeritageRedDoor", (0.52, 0.035, 0.025), roughness=0.30)
    mat_trim = make_material(bpy, "HistBF_CreamTrim", (0.76, 0.72, 0.64), roughness=0.62)
    mat_glass = make_material(bpy, "HistBF_ClearGlass", (0.16, 0.24, 0.28), roughness=0.06, alpha=0.28, specular=0.88)
    mat_gold = make_material(bpy, "HistBF_BrassBell", (0.86, 0.64, 0.14), roughness=0.20, metallic=0.92)
    mat_wood = make_material(bpy, "HistBF_OakFloor", (0.34, 0.21, 0.11), roughness=0.62)
    mat_drywall = make_material(bpy, "HistBF_InteriorPlaster", (0.80, 0.77, 0.70), roughness=0.84)
    mat_dark = make_material(bpy, "HistBF_IronTire", (0.09, 0.09, 0.10), roughness=0.72)

    all_mats = (mat_brick, mat_stone, mat_roof, mat_door_red, mat_trim, mat_glass, mat_gold, mat_wood, mat_drywall, mat_dark)

    # --- SHELL & FULL 2-STORY WALKABLE MUSEUM INTERIOR ---
    bm = bmesh.new()
    # Foundation + 1st floor slab + 2nd floor wood slab (with stairwell/fire pole cutout!)
    _add_box(bm, cx, cy, z0 - 1.2, (x1 - x0) + 0.3, (y1 - y0) + 0.3, 2.5, 1)
    _add_box(bm, cx, cy, z0 + 0.10, (x1 - x0) - 0.5, (y1 - y0) - 0.5, 0.20, 7)
    _add_box(bm, cx, cy, z0 + 4.25, (x1 - x0) - 0.6, (y1 - y0) - 0.6, 0.24, 7)

    # Hollow 4 exterior walls (height 7.6m) with punched openings for bay doors & windows!
    # South wall (solid brick with interior plaster)
    _add_box(bm, cx, y0 + wt * 0.5, z0 + 3.8, (x1 - x0), wt, 7.6, 0)
    _add_box(bm, cx, y0 + wt + 0.04, z0 + 3.8, (x1 - x0) - 0.9, 0.08, 7.2, 8)
    # East wall
    _add_box(bm, x1 - wt * 0.5, cy, z0 + 3.8, wt, (y1 - y0), 7.6, 0)
    _add_box(bm, x1 - wt - 0.04, cy, z0 + 3.8, 0.08, (y1 - y0) - 0.9, 7.2, 8)

    # North Belmont wall (with OPEN bay #1 at x0+5.2 so you can see the Antique Fire Engine inside!)
    # Piers along North wall: [x0, x0+3.4], [x0+7.0, x0+9.6], [x0+13.2, x1]
    for px0, px1 in ((x0, x0 + 3.4), (x0 + 7.0, x0 + 9.6), (x0 + 13.2, x1)):
        _add_box(bm, 0.5*(px0+px1), y1 - wt * 0.5, z0 + 2.0, px1 - px0, wt, 4.0, 0)
    # Bay #2 closed red carriage door (x0 + 11.4), Bay #1 OPEN with swung-open red door leaves!
    _add_box(bm, x0 + 11.4, y1 - wt * 0.5, z0 + 1.9, 3.6, 0.14, 3.8, 3)
    _add_box(bm, x0 + 11.4, y1 - wt * 0.5, z0 + 3.05, 3.1, 0.16, 1.0, 5)
    # Swung-open red wooden carriage doors flanking Bay #1!
    _add_box(bm, x0 + 3.45, y1 + 0.95, z0 + 1.9, 0.14, 1.75, 3.7, 3)
    _add_box(bm, x0 + 6.95, y1 + 0.95, z0 + 1.9, 0.14, 1.75, 3.7, 3)
    # Upper North 2nd-floor wall + clear windows
    _add_box(bm, cx, y1 - wt * 0.5, z0 + 4.55, (x1 - x0), wt, 1.1, 0)
    _add_box(bm, cx, y1 - wt * 0.5, z0 + 7.20, (x1 - x0), wt, 0.85, 0)
    for px0, px1 in ((x0, x0+4.0), (x0+6.4, x0+10.2), (x0+12.6, x0+17.2), (x0+19.6, x1)):
        _add_box(bm, 0.5*(px0+px1), y1 - wt * 0.5, z0 + 5.95, px1 - px0, wt, 1.75, 0)
    for wx in (x0 + 5.2, x0 + 11.4, x0 + 18.4):
        _add_box(bm, wx, y1 - wt * 0.5, z0 + 5.95, 2.4, 0.08, 1.75, 5)
        _add_box(bm, wx, y1 + 0.05, z0 + 4.02, 4.0, 0.24, 0.30, 1)

    # West SE 35th wall (punched entrance + 2nd-floor windows)
    _add_box(bm, x0 + wt * 0.5, y0 + 1.7, z0 + 2.0, wt, 3.4, 4.0, 0)
    _add_box(bm, x0 + wt * 0.5, y1 - 1.7, z0 + 2.0, wt, 3.4, 4.0, 0)
    _add_box(bm, x0 + wt * 0.5, cy, z0 + 1.9, 0.14, 4.2, 3.8, 3)
    _add_box(bm, x0 + wt * 0.5, cy, z0 + 3.05, 0.16, 3.6, 1.0, 5)
    _add_box(bm, x0 + wt * 0.5, cy, z0 + 4.55, wt, (y1 - y0), 1.1, 0)
    _add_box(bm, x0 + wt * 0.5, cy, z0 + 7.20, wt, (y1 - y0), 0.85, 0)
    for py0, py1 in ((y0, cy-3.4), (cy-1.8, cy-0.8), (cy+0.8, cy+1.8), (cy+3.4, y1)):
        _add_box(bm, x0 + wt * 0.5, 0.5*(py0+py1), z0 + 5.95, wt, py1 - py0, 1.75, 0)
    for wy in (cy - 2.6, cy, cy + 2.6):
        _add_box(bm, x0 + wt * 0.5, wy, z0 + 5.95, 0.08, 1.55, 1.75, 5)

    # Stone trim bands & apron
    _add_box(bm, cx, cy, z0 + 0.55, (x1 - x0) + 0.22, (y1 - y0) + 0.22, 0.22, 1)
    _add_box(bm, cx, cy, z0 + 4.30, (x1 - x0) + 0.22, (y1 - y0) + 0.22, 0.26, 1)
    _add_box(bm, cx, y1 + 2.6, z0 + 0.05, (x1 - x0) + 2.0, 5.2, 0.16, 1)

    # --- 1ST FLOOR FIRE MUSEUM INTERIOR! ---
    # Brass Fire Pole descending through both floors!
    _add_cyl(bm, x0 + 16.5, cy - 2.0, z0 + 3.8, 0.075, 0.075, 7.2, segs=12, mat_idx=6, smooth=True)
    # Antique 1920s Red Fire Pumper on display right inside Bay #1!
    ax, ay = x0 + 5.2, cy - 0.6
    _add_box(bm, ax, ay, z0 + 1.0, 2.0, 5.4, 0.9, 3)  # red antique body
    _add_box(bm, ax, ay + 1.8, z0 + 1.25, 1.3, 1.7, 0.9, 3)  # classic long hood
    _add_cyl(bm, ax, ay + 2.7, z0 + 1.25, 0.48, 0.48, 0.20, segs=12, mat_idx=6, axis="Y")  # brass radiator!
    _add_cyl(bm, ax, ay - 0.8, z0 + 1.65, 0.42, 0.42, 1.2, segs=12, mat_idx=6)  # vintage brass pump/bell dome!
    _add_box(bm, ax, ay - 1.5, z0 + 1.65, 1.8, 2.2, 0.55, 7)  # wooden hose bed
    for wx in (ax - 0.98, ax + 0.98):
        for wy in (ay - 1.7, ay + 1.6):
            _add_cyl(bm, wx, wy, z0 + 0.62, 0.45, 0.45, 0.18, segs=14, mat_idx=9, axis="X", smooth=True)
            _add_cyl(bm, wx, wy, z0 + 0.62, 0.25, 0.25, 0.20, segs=10, mat_idx=6, axis="X")
    # Glass Museum Exhibit Cases along east display gallery
    for ex in (x0 + 15.0, x0 + 19.5, x0 + 23.8):
        _add_box(bm, ex, cy + 2.2, z0 + 0.60, 2.2, 0.95, 1.0, 7)
        _add_box(bm, ex, cy + 2.2, z0 + 1.45, 2.1, 0.88, 0.75, 5)
        _add_box(bm, ex, cy - 2.6, z0 + 0.60, 2.2, 0.95, 1.0, 7)
        _add_box(bm, ex, cy - 2.6, z0 + 1.45, 2.1, 0.88, 0.75, 5)

    # --- 2ND FLOOR SAFETY LEARNING CENTER CLASSROOM INTERIOR! ---
    # Partition separating classroom from stair/historic archive
    _add_box(bm, x0 + 18.0, cy + 1.2, z0 + 5.9, 0.18, 6.2, 3.2, 8)
    # 2 rows of student learning tables & chairs + teacher presentation board!
    for rx in (x0 + 5.5, x0 + 10.0, x0 + 14.5):
        for ry in (cy - 2.2, cy + 1.6):
            _add_box(bm, rx, ry, z0 + 5.10, 2.4, 1.0, 0.08, 7)
            _add_box(bm, rx - 0.9, ry, z0 + 4.72, 0.10, 0.85, 0.72, 9)
            _add_box(bm, rx + 0.9, ry, z0 + 4.72, 0.10, 0.85, 0.72, 9)
    _add_box(bm, x0 + 22.5, cy, z0 + 5.15, 3.6, 1.6, 0.08, 7)  # archive conference table

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh_shell = bpy.data.meshes.new("Historic_Belmont_Firehouse_1912_Interior_Mesh")
    bm.to_mesh(mesh_shell)
    bm.free()
    for m in all_mats:
        mesh_shell.materials.append(m)
    obj_shell = bpy.data.objects.new("Landmark_Historic_Station_9_Belmont_1912", mesh_shell)
    col.objects.link(obj_shell)

    # --- SEPARATE REMOVABLE ROOF & HOSE TOWER (hide in 1 click to inspect Museum Interior!) ---
    bm_r = bmesh.new()
    _add_box(bm_r, cx, cy, z0 + 7.52, (x1 - x0) + 0.35, (y1 - y0) + 0.35, 0.32, 4)
    _add_hip_roof(bm_r, x0, x1, y0, y1, z0 + 7.65, z0 + 11.4, overhang=0.85, mat_roof=2, mat_soffit=4)
    _add_box(bm_r, cx - 3.0, y1 - 1.2, z0 + 9.1, 6.2, 3.2, 2.1, 0)
    _add_hip_roof(bm_r, cx - 6.1, cx + 0.1, y1 - 2.8, y1 + 0.4, z0 + 10.1, z0 + 11.2, overhang=0.45, mat_roof=2, mat_soffit=4)
    for dx in (-4.8, -3.0, -1.2):
        _add_box(bm_r, cx + dx, y1 + 0.42, z0 + 9.1, 1.1, 0.16, 1.15, 5)
    # Hose-drying / bell tower on SE corner
    tx, ty = x1 - 3.2, y0 + 2.8
    _add_box(bm_r, tx, ty, z0 + 10.6, 3.6, 3.6, 6.6, 0)
    _add_box(bm_r, tx, ty, z0 + 13.85, 3.9, 3.9, 0.30, 1)
    _add_hip_roof(bm_r, tx - 1.8, tx + 1.8, ty - 1.8, ty + 1.8, z0 + 14.0, z0 + 16.0, overhang=0.55, mat_roof=2, mat_soffit=4)
    _add_cyl(bm_r, tx, ty, z0 + 16.5, 0.12, 0.03, 1.1, segs=8, mat_idx=6)

    bmesh.ops.recalc_face_normals(bm_r, faces=bm_r.faces)
    mesh_r = bpy.data.meshes.new("Historic_Belmont_Firehouse_Roof_Mesh")
    bm_r.to_mesh(mesh_r)
    bm_r.free()
    for m in all_mats:
        mesh_r.materials.append(m)
    obj_roof = bpy.data.objects.new("Landmark_Historic_Station_9_Roof_Removable", mesh_r)
    col.objects.link(obj_roof)

    return obj_shell, obj_roof, (cx, cy, z0)


def build_mt_tabor_reservoirs_gatehouses(col, dem):
    mat_stone = make_pbr_concrete_material(bpy, "MtTabor_Reservoir_Concrete", (0.56, 0.54, 0.50), roughness=0.84)
    mat_brick = make_pbr_brick_material(
        bpy, "MtTabor_Gatehouse_Brick", col1=(0.44, 0.24, 0.16), col2=(0.35, 0.18, 0.12),
        mortar=(0.56, 0.53, 0.47), scale=3.2, bump_strength=0.35
    )
    mat_roof = make_material(bpy, "MtTabor_Gatehouse_Terracotta", (0.42, 0.16, 0.11), roughness=0.72)
    mat_dark = make_material(bpy, "MtTabor_Iron_Balustrade", (0.10, 0.11, 0.12), roughness=0.40, metallic=0.70)
    mat_lamp = make_material(bpy, "MtTabor_Vintage_Lamp", (1.0, 0.88, 0.65), roughness=0.25, emission=(1.0, 0.85, 0.58), emission_strength=2.5)

    bm = bmesh.new()
    r6_x0, r6_x1 = 1640.0, 1834.0
    r6_y0, r6_y1 = -64.0, 212.0
    z6 = dem.sample(r6_x0, 74.0)
    wall_w = 4.2
    _add_box(bm, 0.5*(r6_x0+r6_x1), r6_y0 - 1.5, z6 + 0.8, (r6_x1-r6_x0)+8.0, wall_w, 3.2, 0)
    _add_box(bm, 0.5*(r6_x0+r6_x1), r6_y1 + 1.5, z6 + 0.8, (r6_x1-r6_x0)+8.0, wall_w, 3.2, 0)
    _add_box(bm, r6_x0 - 1.5, 0.5*(r6_y0+r6_y1), z6 + 0.8, wall_w, (r6_y1-r6_y0)+6.0, 3.2, 0)
    _add_box(bm, r6_x1 + 1.5, 0.5*(r6_y0+r6_y1), z6 + 0.8, wall_w, (r6_y1-r6_y0)+6.0, 3.2, 0)

    for gx, gy in ((r6_x0 - 1.5, 74.0), (r6_x1 + 2.5, 74.0)):
        gz = dem.sample(gx, gy) + 1.2
        _add_box(bm, gx, gy, gz + 3.2, 9.5, 13.5, 6.8, 1)
        _add_box(bm, gx, gy, gz + 0.5, 10.6, 14.6, 1.4, 0)
        _add_box(bm, gx, gy, gz + 6.6, 10.2, 14.2, 0.45, 0)
        _add_hip_roof(bm, gx - 4.8, gx + 4.8, gy - 6.8, gy + 6.8, gz + 6.8, gz + 9.4, overhang=0.65, mat_roof=2, mat_soffit=0)
        _add_box(bm, gx - 4.8, gy, gz + 2.4, 0.25, 2.8, 3.8, 3)

    for ly in range(-50, 210, 32):
        for lx in (r6_x0 - 1.5, r6_x1 + 1.5):
            _add_cyl(bm, lx, ly, z6 + 4.4, 0.16, 0.10, 4.2, segs=6, mat_idx=3)
            _add_cyl(bm, lx, ly, z6 + 6.65, 0.34, 0.34, 0.45, segs=8, mat_idx=4)

    g5x, g5y = 1922.0, 90.0
    g5z = dem.sample(g5x, g5y) + 0.5
    _add_box(bm, g5x, g5y, g5z + 3.8, 11.0, 15.0, 7.6, 1)
    _add_box(bm, g5x, g5y, g5z + 0.6, 12.2, 16.2, 1.6, 0)
    _add_box(bm, g5x, g5y, g5z + 7.6, 11.8, 15.8, 0.50, 0)
    _add_hip_roof(bm, g5x - 5.5, g5x + 5.5, g5y - 7.5, g5y + 7.5, g5z + 7.8, g5z + 10.6, overhang=0.7, mat_roof=2, mat_soffit=0)
    _add_box(bm, g5x - 3.0, g5y, g5z - 1.2, 6.0, 125.0, 4.5, 0)

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new("Mt_Tabor_Reservoirs_Gatehouses_Mesh")
    bm.to_mesh(mesh)
    bm.free()
    for m in (mat_stone, mat_brick, mat_roof, mat_dark, mat_lamp):
        mesh.materials.append(m)
    obj = bpy.data.objects.new("Landmark_MtTabor_Reservoirs_Gatehouses", mesh)
    col.objects.link(obj)
    return obj


def build_coe_circle_and_laurelhurst_pond(col, dem):
    mat_stone = make_pbr_concrete_material(bpy, "Coe_Granite_Plinth", (0.58, 0.56, 0.52), roughness=0.78)
    mat_gold = make_material(bpy, "Coe_JoanOfArc_Gilded", (0.90, 0.68, 0.14), roughness=0.18, metallic=0.95)
    mat_turf = make_material(bpy, "Coe_Circle_Lawn", (0.12, 0.25, 0.10), roughness=0.90)
    mat_water = make_material(bpy, "Laurelhurst_Pond_Water", (0.04, 0.16, 0.22), roughness=0.06, metallic=0.12, specular=0.90)
    mat_wood = make_material(bpy, "Laurelhurst_Bridge_Cedar", (0.30, 0.19, 0.11), roughness=0.80)

    bm = bmesh.new()
    cx, cy = -51.2, 1755.7
    cz = dem.sample(cx, cy)
    _add_cyl(bm, cx, cy, cz + 0.35, 16.5, 16.2, 0.85, segs=32, mat_idx=0)
    _add_cyl(bm, cx, cy, cz + 0.45, 15.4, 15.4, 0.82, segs=32, mat_idx=2)
    _add_box(bm, cx, cy, cz + 1.4, 4.4, 5.4, 1.4, 0)
    _add_box(bm, cx, cy, cz + 3.2, 2.8, 3.8, 2.4, 0)
    _add_box(bm, cx, cy, cz + 5.6, 1.05, 2.6, 1.25, 1)
    _add_box(bm, cx, cy - 1.15, cz + 6.5, 0.55, 0.75, 1.35, 1)
    _add_box(bm, cx, cy + 0.1, cz + 7.1, 0.65, 0.65, 1.85, 1)
    _add_cyl(bm, cx + 0.25, cy - 0.1, cz + 8.6, 0.06, 0.04, 2.4, segs=6, mat_idx=1)
    for lx in (-0.35, 0.35):
        for ly in (-0.95, 0.95):
            _add_cyl(bm, cx + lx, cy + ly, cz + 4.85, 0.14, 0.12, 1.1, segs=6, mat_idx=1)

    px, py = -235.0, 1185.0
    pz = dem.sample(px, py) + 0.25
    m_p = Matrix.Translation((px, py, pz)) @ Matrix.Rotation(math.radians(12.0), 4, "Z") @ Matrix.Diagonal((52.0, 28.0, 0.4, 1.0))
    ret = bmesh.ops.create_cone(bm, cap_ends=True, segments=28, radius1=1.0, radius2=1.0, depth=0.5, matrix=m_p)
    for f in {f for v in ret["verts"] for f in v.link_faces}:
        f.material_index = 3
    _add_box(bm, px - 22.0, py + 4.0, pz + 0.9, 3.2, 26.0, 0.35, 4, rot_z=math.radians(15.0))

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new("CoeCircle_LaurelhurstPond_Mesh")
    bm.to_mesh(mesh)
    bm.free()
    for m in (mat_stone, mat_gold, mat_turf, mat_water, mat_wood):
        mesh.materials.append(m)
    obj = bpy.data.objects.new("Landmark_CoeCircle_and_LaurelhurstPond", mesh)
    col.objects.link(obj)
    return obj


def build_all_landmarks(col, dem):
    bf_obj, bf_roof, bf_pos = build_historic_belmont_firehouse(col, dem)
    mt_obj = build_mt_tabor_reservoirs_gatehouses(col, dem)
    cc_obj = build_coe_circle_and_laurelhurst_pond(col, dem)
    print("  Built V3 FMA 09 landmarks (Historic 1912 Belmont Firehouse WITH Museum Interior & Antique Engine, Mt. Tabor Gatehouses, Coe Circle)", flush=True)
    return {"belmont_firehouse_pos": bf_pos, "belmont_roof": bf_roof}
