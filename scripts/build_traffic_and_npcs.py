#!/usr/bin/env python3
"""
V3 AAA VEHICLES, PORTLAND TRIMET #75 TRANSIT BUSES, & ARTICULATED NPCs
(Firefighters, Officers, Pedestrians, Cyclists & Indoor Residents!)

Built for realistic FMA familiarization & first-person firefighter training:
  - Hero SE Cesar E Chavez Blvd Street Traffic:
    * Iconic Portland TriMet Route 75 Transit Bus (sky-blue/white/orange livery,
      destination display, passenger windows with seats & riders inside!)
    * Sculpted sloped-windshield metallic-clearcoat cars, SUVs, Subaru wagons,
      delivery van & pickup truck stopped at the red emergency preemption signal
      yielding to Engine 9 (with glowing red brake lights & warm headlights!)
    * PF&R Battalion Chief SUV & crew cars in the rear drive-through yard
  - 650+ Oriented FMA 09 Traffic & Parked Vehicles aligned precisely to real OSM
    road vectors & USGS DEM terrain slopes via O(N) NumPy vectorization!
  - 16 Custom-Posed Articulated Fire Station 9 Crew & Officer NPCs (in full
    yellow/tan PF&R turnout gear + reflective striping + helmets + SCBA packs
    around Engine 9 & bay lockers, plus navy station uniforms inside Watch Office,
    Kitchen/Dining, Dayroom, Gym, and 2nd-floor Bunk/Training rooms!)
  - 30+ Hero Block Pedestrians, Cyclists on bikes, TriMet bus commuters, and
    indoor residents inside Cesar Apartments & 1722 Craftsman!
  - 500+ FMA 09 Sidewalk Pedestrians, Park Walkers (Laurelhurst & Mt. Tabor) &
    Indoor Residents populated inside the open 600m furnished buildings!
"""

import json
import math
import random
import time
from pathlib import Path

import bpy
import bmesh
from mathutils import Matrix, Vector
from geo_utils import (
    make_material,
    make_car_paint_material,
    build_vectorized_mesh_rot,
    point_in_poly_xy,
)

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def _add_box(bm, cx, cy, cz, sx, sy, sz, mat_idx=0, rot_x=0.0, rot_y=0.0, rot_z=0.0):
    m = Matrix.Translation((cx, cy, cz))
    if rot_z != 0.0:
        m = m @ Matrix.Rotation(rot_z, 4, "Z")
    if rot_y != 0.0:
        m = m @ Matrix.Rotation(rot_y, 4, "Y")
    if rot_x != 0.0:
        m = m @ Matrix.Rotation(rot_x, 4, "X")
    m = m @ Matrix.Diagonal((sx, sy, sz, 1.0))
    ret = bmesh.ops.create_cube(bm, size=1.0, matrix=m)
    for f in {f for v in ret["verts"] for f in v.link_faces}:
        f.material_index = mat_idx


def _add_cyl(bm, cx, cy, cz, r1, r2, h, segs=12, mat_idx=0, axis="Z", smooth=True, rot_x=0.0, rot_y=0.0, rot_z=0.0):
    m = Matrix.Translation((cx, cy, cz))
    if rot_z != 0.0:
        m = m @ Matrix.Rotation(rot_z, 4, "Z")
    if rot_y != 0.0:
        m = m @ Matrix.Rotation(rot_y, 4, "Y")
    if rot_x != 0.0:
        m = m @ Matrix.Rotation(rot_x, 4, "X")
    if axis == "X":
        m = m @ Matrix.Rotation(math.pi / 2.0, 4, "Y")
    elif axis == "Y":
        m = m @ Matrix.Rotation(math.pi / 2.0, 4, "X")
    ret = bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=segs, radius1=r1, radius2=r2, depth=h, matrix=m)
    for f in {f for v in ret["verts"] for f in v.link_faces}:
        f.material_index = mat_idx
        f.smooth = smooth


def _add_sphere(bm, cx, cy, cz, rx, ry, rz, mat_idx=0, subdiv=2, rot_z=0.0):
    m = Matrix.Translation((cx, cy, cz))
    if rot_z != 0.0:
        m = m @ Matrix.Rotation(rot_z, 4, "Z")
    m = m @ Matrix.Diagonal((rx, ry, rz, 1.0))
    ret = bmesh.ops.create_icosphere(bm, subdivisions=subdiv, radius=1.0, matrix=m)
    for f in {f for v in ret["verts"] for f in v.link_faces}:
        f.material_index = mat_idx
        f.smooth = True


def _add_limb(bm, p0, p1, r0, r1, segs=8, mat_idx=0, smooth=True):
    """Connect exact 3D joint p0 -> p1 with a seamless tapered limb segment (zero joint gaps!)."""
    v0, v1 = Vector(p0), Vector(p1)
    dv = v1 - v0
    length = dv.length
    if length < 1e-4:
        return
    mid = (v0 + v1) * 0.5
    q = dv.normalized().to_track_quat("Z", "Y")
    m = Matrix.Translation(mid) @ q.to_matrix().to_4x4()
    ret = bmesh.ops.create_cone(
        bm, cap_ends=True, cap_tris=False, segments=segs,
        radius1=r0, radius2=r1, depth=length, matrix=m
    )
    for f in {f for v in ret["verts"] for f in v.link_faces}:
        f.material_index = mat_idx
        f.smooth = smooth


# =============================================================================
# 1. SCULPTED AAA VEHICLES (TriMet #75 Bus, Hero Cars, Vectorized FMA Fleet)
# =============================================================================

def _build_trimet_bus(col, name, x, y, z, yaw, mats):
    """Build iconic Portland TriMet Route 75 Transit Bus (12.2m x 2.55m x 3.1m)."""
    bm = bmesh.new()
    # 0=white, 1=trimet_blue, 2=trimet_orange, 3=glass, 4=dark_rubber, 5=chrome, 6=headlight, 7=taillight, 8=amber_sign, 9=seat_blue
    # Local +X = FORWARD!
    _add_box(bm, 0.0, 0.0, 0.56, 11.8, 2.38, 0.42, 4)        # chassis
    _add_box(bm, 0.0, 0.0, 1.12, 12.1, 2.52, 0.96, 1)        # TriMet sky-blue lower body
    _add_box(bm, 0.0, 0.0, 2.32, 12.0, 2.50, 1.46, 0)        # crisp white upper body
    _add_box(bm, 0.0, 0.0, 1.62, 12.14, 2.55, 0.16, 2)       # signature TriMet orange stripe!
    # Interior transit seats visible through side windows
    for sx in (-4.4, -3.2, -2.0, -0.8, 0.4, 1.6, 2.8, 4.0):
        _add_box(bm, sx, -0.82, 1.55, 0.55, 0.65, 0.85, 9)
        _add_box(bm, sx, 0.82, 1.55, 0.55, 0.65, 0.85, 9)
    # Recessed side passenger windows + dark wraparound windshield + destination LED sign!
    for wx in (-4.5, -2.8, -1.1, 0.6, 2.3, 4.0):
        _add_box(bm, wx, 0.0, 2.22, 1.48, 2.53, 0.96, 3)
    _add_box(bm, 6.02, 0.0, 2.10, 0.12, 2.32, 1.18, 3)       # front panoramic windshield
    _add_box(bm, 6.05, 0.0, 2.82, 0.08, 1.75, 0.24, 8)       # glowing amber LED "75 CESAR CHAVEZ" headsign!
    _add_box(bm, -6.02, 0.0, 2.25, 0.10, 2.10, 0.72, 3)      # rear window
    # Roof HVAC & hybrid battery pods
    _add_box(bm, -0.5, 0.0, 3.22, 5.2, 1.85, 0.34, 0)
    _add_box(bm, 3.6, 0.0, 3.16, 1.8, 1.55, 0.24, 4)
    # Front headlights, bumper, bike rack on front (classic TriMet!) & rear brake lights!
    _add_box(bm, 6.12, 0.0, 0.62, 0.30, 2.54, 0.28, 4)       # front bumper
    _add_box(bm, 6.45, 0.0, 0.72, 0.45, 1.65, 0.08, 4)       # TriMet front 2-bike rack!
    for hy in (-0.98, 0.98):
        _add_box(bm, 6.06, hy, 0.95, 0.08, 0.38, 0.20, 6)    # headlights
        _add_box(bm, -6.06, hy, 1.05, 0.08, 0.36, 0.28, 7)   # glowing red brake lights!
        _add_box(bm, 5.85, hy * 1.38, 2.25, 0.14, 0.14, 0.42, 4)  # bus side mirrors
    # Heavy transit wheels
    for wx in (-3.6, 3.8):
        for wy in (-1.18, 1.18):
            _add_cyl(bm, wx, wy, 0.52, 0.50, 0.50, 0.34, segs=16, mat_idx=4, axis="Y")
            _add_cyl(bm, wx, wy + (0.04 if wy > 0 else -0.04), 0.52, 0.28, 0.28, 0.30, segs=12, mat_idx=5, axis="Y")

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name + "_Mesh")
    bm.to_mesh(mesh)
    bm.free()
    for m in (
        mats["white"], mats["trimet_blue"], mats["trimet_orange"], mats["glass_bus"],
        mats["rubber"], mats["chrome"], mats["headlight"], mats["brake_red"], mats["amber_led"], mats["trimet_blue"]
    ):
        mesh.materials.append(m)
    obj = bpy.data.objects.new(name, mesh)
    obj.location = (x, y, z)
    obj.rotation_euler = (0.0, 0.0, yaw)
    col.objects.link(obj)
    return obj


def _build_hero_car(col, name, x, y, z, yaw, body_mat, mats, style="suv", braking=False, fire_suv=False):
    """
    Sculpted AAA automotive model (+X = forward) with sloped windshield, tapered hood,
    bumpers, alloy wheels, headlights, brake lights & clearcoat paint!
    """
    bm = bmesh.new()
    # 0=body, 1=rubber/trim, 2=glass, 3=chrome, 4=headlight, 5=brake/tail, 6=beacon
    if style == "sedan":
        L, W, h_hood, h_roof, cab_x0, cab_x1 = 4.65, 1.84, 0.88, 1.44, -1.35, 1.05
    elif style == "wagon":  # classic Portland Subaru Outback!
        L, W, h_hood, h_roof, cab_x0, cab_x1 = 4.82, 1.88, 0.96, 1.64, -1.95, 1.15
    elif style == "pickup":
        L, W, h_hood, h_roof, cab_x0, cab_x1 = 5.45, 2.02, 1.12, 1.84, -0.35, 1.35
    elif style == "van":
        L, W, h_hood, h_roof, cab_x0, cab_x1 = 5.55, 2.04, 1.10, 2.32, -2.55, 1.65
    else:  # suv
        L, W, h_hood, h_roof, cab_x0, cab_x1 = 4.85, 1.94, 1.04, 1.78, -2.05, 1.15

    # Lower sculpted body prism (clean ground clearance above wheels!)
    _add_box(bm, 0.0, 0.0, 0.39 + (h_hood - 0.35) * 0.5, L, W, h_hood - 0.33, 0)
    # Dark rocker panels & front/rear bumpers
    _add_box(bm, 0.0, 0.0, 0.35, L + 0.08, W - 0.04, 0.12, 1)
    _add_box(bm, L * 0.49, 0.0, 0.48, 0.16, W + 0.02, 0.24, 1)
    _add_box(bm, -L * 0.49, 0.0, 0.48, 0.16, W + 0.02, 0.24, 1)

    # Sculpted greenhouse / cabin with SLOPED front windshield & rear glass!
    # Build as a custom 8-vertex frustum prism so windshield angles back smoothly!
    cab_h = h_roof - h_hood
    y_bot = W * 0.46
    y_top = W * 0.38
    ws_slope = 0.58 if style != "van" else 0.36
    rr_slope = 0.46 if style == "sedan" else (0.14 if style in ("van", "pickup") else 0.28)
    vb = [
        bm.verts.new((cab_x0, -y_bot, h_hood)),
        bm.verts.new((cab_x1, -y_bot, h_hood)),
        bm.verts.new((cab_x1,  y_bot, h_hood)),
        bm.verts.new((cab_x0,  y_bot, h_hood)),
    ]
    vt = [
        bm.verts.new((cab_x0 + rr_slope, -y_top, h_roof)),
        bm.verts.new((cab_x1 - ws_slope, -y_top, h_roof)),
        bm.verts.new((cab_x1 - ws_slope,  y_top, h_roof)),
        bm.verts.new((cab_x0 + rr_slope,  y_top, h_roof)),
    ]
    # Glass sides/front/rear + body-colored roof!
    for f_vs, mi in (
        ((vt[0], vt[1], vt[2], vt[3]), 0),  # roof
        ((vb[1], vb[2], vt[2], vt[1]), 2),  # sloped front windshield!
        ((vb[3], vb[0], vt[0], vt[3]), 2),  # sloped rear window!
        ((vb[0], vb[1], vt[1], vt[0]), 2),  # right side glass
        ((vb[2], vb[3], vt[3], vt[2]), 2),  # left side glass
    ):
        bm.faces.new(f_vs).material_index = mi

    # Roof rack rails on wagon / SUV (classic Portland detail!)
    if style in ("wagon", "suv"):
        for ry in (-y_top * 0.85, y_top * 0.85):
            _add_box(bm, 0.5*(cab_x0+cab_x1), ry, h_roof + 0.05, (cab_x1-cab_x0)*0.68, 0.06, 0.07, 1)
    # Pickup truck bed cutout wall illusion
    if style == "pickup":
        _add_box(bm, -1.55, 0.0, h_hood + 0.02, 2.05, W - 0.24, 0.08, 1)

    # Side mirrors, front grille, glowing headlights & red brake lights!
    for my in (-W * 0.54, W * 0.54):
        _add_box(bm, cab_x1 - 0.35, my, h_hood + 0.14, 0.14, 0.18, 0.12, 0)
    _add_box(bm, L * 0.50, 0.0, 0.66, 0.06, W * 0.50, 0.22, 1)  # grille
    for ly in (-W * 0.37, W * 0.37):
        _add_box(bm, L * 0.50, ly, 0.72, 0.07, 0.34, 0.16, 4)   # headlights
        _add_box(bm, -L * 0.50, ly, 0.78, 0.07, 0.36, 0.18, 5)  # brake lights
    if braking:
        # 3rd high-mount brake light glowing!
        _add_box(bm, cab_x0 + rr_slope - 0.04, 0.0, h_roof - 0.06, 0.06, 0.48, 0.06, 5)
    if fire_suv:
        _add_box(bm, 0.0, 0.0, 0.78, L + 0.04, W + 0.04, 0.11, 3)
        _add_box(bm, cab_x1 - ws_slope - 0.35, 0.0, h_roof + 0.09, 0.26, 1.24, 0.12, 6)

    # 4 Wheels with alloy rims
    w_rad = 0.36 if style in ("sedan", "wagon") else 0.42
    for wx in (-L * 0.31, L * 0.31):
        for wy in (-W * 0.46, W * 0.46):
            _add_cyl(bm, wx, wy, w_rad, w_rad, w_rad, 0.24, segs=16, mat_idx=1, axis="Y")
            _add_cyl(bm, wx, wy + (0.03 if wy > 0 else -0.03), w_rad, w_rad * 0.56, w_rad * 0.56, 0.22, segs=12, mat_idx=3, axis="Y")

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name + "_Mesh")
    bm.to_mesh(mesh)
    bm.free()
    for m in (body_mat, mats["rubber"], mats["glass_car"], mats["chrome"], mats["headlight"], mats["brake_red" if braking else "tail_dim"], mats["beacon_red"]):
        mesh.materials.append(m)
    obj = bpy.data.objects.new(name, mesh)
    obj.location = (x, y, z)
    obj.rotation_euler = (0.0, 0.0, yaw)
    col.objects.link(obj)
    return obj


def _make_vectorized_car_template():
    """Clean sloped-windshield sculpted car template (triangles only, +X forward, unit 1x1x1 scaled by L,W,H)."""
    bm = bmesh.new()
    # Body (mat 0 = paint, swapped per instance!), trim/wheels (mat 1), glass (mat 2), headlights (mat 3), taillights (mat 4)
    _add_box(bm, 0.0, 0.0, 0.38, 1.0, 1.0, 0.42, 0)
    # Sloped greenhouse
    vb = [
        bm.verts.new((-0.36, -0.45, 0.58)), bm.verts.new((0.24, -0.45, 0.58)),
        bm.verts.new((0.24,  0.45, 0.58)),  bm.verts.new((-0.36, 0.45, 0.58)),
    ]
    vt = [
        bm.verts.new((-0.26, -0.37, 1.00)), bm.verts.new((0.10, -0.37, 1.00)),
        bm.verts.new((0.10,  0.37, 1.00)),  bm.verts.new((-0.26, 0.37, 1.00)),
    ]
    for f_vs, mi in (
        ((vt[0], vt[1], vt[2], vt[3]), 0),
        ((vb[1], vb[2], vt[2], vt[1]), 2),
        ((vb[3], vb[0], vt[0], vt[3]), 2),
        ((vb[0], vb[1], vt[1], vt[0]), 2),
        ((vb[2], vb[3], vt[3], vt[2]), 2),
    ):
        bm.faces.new(f_vs).material_index = mi
    # Wheels
    for wx in (-0.31, 0.31):
        for wy in (-0.46, 0.46):
            _add_cyl(bm, wx, wy, 0.21, 0.09, 0.09, 0.14, segs=8, mat_idx=1, axis="Y", smooth=False)
    # Headlights & taillights
    _add_box(bm, 0.50, -0.35, 0.44, 0.03, 0.18, 0.10, 3)
    _add_box(bm, 0.50,  0.35, 0.44, 0.03, 0.18, 0.10, 3)
    _add_box(bm, -0.50, -0.35, 0.46, 0.03, 0.18, 0.10, 4)
    _add_box(bm, -0.50,  0.35, 0.46, 0.03, 0.18, 0.10, 4)

    bmesh.ops.triangulate(bm, faces=bm.faces)
    verts = [(v.co.x, v.co.y, v.co.z) for v in bm.verts]
    faces = [tuple(v.index for v in f.verts) for f in bm.faces]
    mat_idxs = [f.material_index for f in bm.faces]
    smooth = [False] * len(faces)
    bm.free()
    return verts, faces, mat_idxs, smooth


# =============================================================================
# 2. ARTICULATED AAA NPCs (Firefighters, Officers, Pedestrians, Cyclists!)
# =============================================================================

def _add_articulated_person(bm, x, y, z, yaw, pose="stand", outfit="civilian",
                            m_skin=0, m_hair=1, m_top=2, m_pants=3, m_shoes=4,
                            m_helmet=5, m_stripe=6, m_scba=7, has_backpack=False):
    """
    Build a naturally proportioned 1.76m articulated humanoid NPC directly into `bm`.
    Uses exact hip->knee->ankle and shoulder->elbow->hand joint segments (zero gaps!).
    Local +X = facing forward! Supports poses: 'stand', 'walk', 'sit', 'point', 'cycle'.
    """
    c, s = math.cos(yaw), math.sin(yaw)

    def to_world(lx, ly, lz):
        return (x + lx * c - ly * s, y + lx * s + ly * c, z + lz)

    def put_part(lx, ly, lz, fn, *args, **kwargs):
        wx, wy, wz = to_world(lx, ly, lz)
        if "rot_z" in kwargs:
            kwargs["rot_z"] += yaw
        else:
            kwargs["rot_z"] = yaw
        fn(bm, wx, wy, wz, *args, **kwargs)

    def put_limb(p0, p1, r0, r1, mat_idx):
        _add_limb(bm, to_world(*p0), to_world(*p1), r0, r1, segs=8, mat_idx=mat_idx, smooth=True)

    # Legs (exact hip -> knee -> ankle joints connected seamlessly to pelvis!)
    if pose == "sit":
        hip_z = 0.50
        for side in (-0.105, 0.105):
            put_limb((0.0, side, hip_z), (0.38, side, hip_z), 0.080, 0.066, m_pants)
            put_part(0.38, side, hip_z, _add_sphere, 0.066, 0.066, 0.066, mat_idx=m_pants, subdiv=1)
            put_limb((0.38, side, hip_z), (0.41, side, 0.08), 0.064, 0.052, m_pants)
            put_part(0.47, side, 0.045, _add_box, 0.22, 0.10, 0.085, mat_idx=m_shoes)
    elif pose == "walk":
        hip_z = 0.88
        # Left leg striding forward (bent knee!)
        put_limb((0.0,  0.10, hip_z), (0.14,  0.10, 0.48), 0.082, 0.065, m_pants)
        put_part(0.14,  0.10, 0.48, _add_sphere, 0.065, 0.065, 0.065, mat_idx=m_pants, subdiv=1)
        put_limb((0.14,  0.10, 0.48), (0.21,  0.10, 0.08), 0.063, 0.050, m_pants)
        put_part(0.26,  0.10, 0.045, _add_box, 0.23, 0.10, 0.085, mat_idx=m_shoes)
        # Right leg pushing back
        put_limb((0.0, -0.10, hip_z), (-0.07, -0.10, 0.48), 0.082, 0.065, m_pants)
        put_part(-0.07, -0.10, 0.48, _add_sphere, 0.065, 0.065, 0.065, mat_idx=m_pants, subdiv=1)
        put_limb((-0.07, -0.10, 0.48), (-0.20, -0.10, 0.09), 0.063, 0.050, m_pants)
        put_part(-0.15, -0.10, 0.05, _add_box, 0.23, 0.10, 0.085, mat_idx=m_shoes)
    elif pose == "cycle":
        hip_z = 0.94
        put_limb((-0.04,  0.12, hip_z), (0.22,  0.13, 0.64), 0.078, 0.062, m_pants)
        put_limb((0.22,  0.13, 0.64),   (0.18,  0.13, 0.34), 0.060, 0.048, m_pants)
        put_part(0.22,  0.13, 0.32, _add_box, 0.21, 0.09, 0.08, mat_idx=m_shoes)
        put_limb((-0.04, -0.12, hip_z), (0.12, -0.13, 0.54), 0.078, 0.062, m_pants)
        put_limb((0.12, -0.13, 0.54),   (-0.06, -0.13, 0.22), 0.060, 0.048, m_pants)
        put_part(-0.03, -0.13, 0.20, _add_box, 0.21, 0.09, 0.08, mat_idx=m_shoes)
    else:  # stand / point
        hip_z = 0.88
        for side in (-0.10, 0.10):
            put_limb((0.0, side, hip_z), (0.02, side, 0.47), 0.082, 0.064, m_pants)
            put_limb((0.02, side, 0.47), (0.0, side, 0.08),  0.062, 0.050, m_pants)
            put_part(0.05, side, 0.045, _add_box, 0.23, 0.10, 0.085, mat_idx=m_shoes)

    # Seamless pelvis & waist connecting legs cleanly into torso!
    pelv_x = -0.04 if pose == "cycle" else 0.0
    put_part(pelv_x, 0.0, hip_z + 0.02, _add_sphere, 0.115, 0.175, 0.105, mat_idx=m_pants, subdiv=2)

    # Natural rounded torso (tapered chest + shoulders!)
    lean = math.radians(20) if pose == "cycle" else 0.0
    torso_z = hip_z + 0.30
    tx_off = 0.05 if pose == "cycle" else 0.0
    put_part(tx_off, 0.0, torso_z, _add_box, 0.22, 0.36, 0.52, mat_idx=m_top, rot_y=lean)
    put_part(tx_off + (0.05 if pose == "cycle" else 0.0), 0.0, hip_z + 0.52, _add_sphere, 0.125, 0.215, 0.095, mat_idx=m_top, subdiv=2)

    # Firefighter turnout coat reflective lime-silver striping + SCBA pack!
    if outfit == "turnout":
        # Turnout coat hem flare over upper thighs
        put_part(0.0, 0.0, hip_z + 0.01, _add_box, 0.25, 0.39, 0.18, mat_idx=m_top)
        put_part(0.0, 0.0, hip_z + 0.06, _add_box, 0.265, 0.405, 0.065, mat_idx=m_stripe)
        put_part(0.0, 0.0, hip_z + 0.38, _add_box, 0.25, 0.39, 0.06, mat_idx=m_stripe)
        put_part(-0.18, 0.0, torso_z + 0.03, _add_cyl, 0.082, 0.082, 0.46, segs=10, mat_idx=m_scba)
    elif has_backpack:
        put_part(-0.16, 0.0, torso_z, _add_box, 0.15, 0.27, 0.36, mat_idx=m_scba, rot_y=lean)

    # Articulated Arms (exact shoulder -> elbow -> hand!)
    sh_z = hip_z + 0.53
    sh_x = 0.09 if pose == "cycle" else 0.0
    for side in (-0.21, 0.21):
        put_part(sh_x, side, sh_z, _add_sphere, 0.062, 0.062, 0.062, mat_idx=m_top, subdiv=1)

    if pose == "point":
        # Left arm relaxed at side, right arm raised pointing onto Chavez Blvd!
        put_limb((0.0,  0.21, sh_z), (0.02,  0.23, sh_z - 0.26), 0.056, 0.048, m_top)
        put_limb((0.02,  0.23, sh_z - 0.26), (0.06,  0.22, sh_z - 0.50), 0.046, 0.038, m_top)
        put_part(0.07,  0.22, sh_z - 0.53, _add_sphere, 0.042, 0.042, 0.042, mat_idx=m_skin, subdiv=1)
        put_limb((0.0, -0.21, sh_z), (0.20, -0.24, sh_z + 0.07), 0.056, 0.048, m_top)
        put_limb((0.20, -0.24, sh_z + 0.07), (0.43, -0.23, sh_z + 0.20), 0.046, 0.038, m_top)
        put_part(0.46, -0.23, sh_z + 0.22, _add_sphere, 0.046, 0.046, 0.046, mat_idx=m_skin, subdiv=1)
    elif pose == "cycle":
        for side in (-0.21, 0.21):
            put_limb((sh_x, side, sh_z), (sh_x + 0.20, side * 1.1, sh_z - 0.14), 0.052, 0.044, m_top)
            put_limb((sh_x + 0.20, side * 1.1, sh_z - 0.14), (sh_x + 0.36, side * 1.15, sh_z - 0.24), 0.042, 0.036, m_top)
            put_part(sh_x + 0.38, side * 1.15, sh_z - 0.25, _add_sphere, 0.040, 0.040, 0.040, mat_idx=m_skin, subdiv=1)
    elif pose == "walk":
        # Opposite arm swing (left back, right forward)
        put_limb((0.0,  0.21, sh_z), (-0.08,  0.23, sh_z - 0.25), 0.054, 0.046, m_top)
        put_limb((-0.08,  0.23, sh_z - 0.25), (-0.11,  0.22, sh_z - 0.48), 0.044, 0.036, m_top)
        put_part(-0.11,  0.22, sh_z - 0.51, _add_sphere, 0.042, 0.042, 0.042, mat_idx=m_skin, subdiv=1)
        put_limb((0.0, -0.21, sh_z), (0.08, -0.23, sh_z - 0.25), 0.054, 0.046, m_top)
        put_limb((0.08, -0.23, sh_z - 0.25), (0.17, -0.21, sh_z - 0.45), 0.044, 0.036, m_top)
        put_part(0.19, -0.21, sh_z - 0.47, _add_sphere, 0.042, 0.042, 0.042, mat_idx=m_skin, subdiv=1)
    elif pose == "sit":
        for side in (-0.21, 0.21):
            put_limb((0.0, side, sh_z), (0.08, side * 1.05, sh_z - 0.24), 0.052, 0.044, m_top)
            put_limb((0.08, side * 1.05, sh_z - 0.24), (0.28, side * 0.85, sh_z - 0.30), 0.042, 0.036, m_top)
            put_part(0.31, side * 0.82, sh_z - 0.30, _add_sphere, 0.040, 0.040, 0.040, mat_idx=m_skin, subdiv=1)
    else:
        for side in (-0.21, 0.21):
            put_limb((0.0, side, sh_z), (0.02, side * 1.08, sh_z - 0.26), 0.054, 0.046, m_top)
            put_limb((0.02, side * 1.08, sh_z - 0.26), (0.07, side * 1.04, sh_z - 0.50), 0.044, 0.036, m_top)
            put_part(0.08, side * 1.04, sh_z - 0.53, _add_sphere, 0.042, 0.042, 0.042, mat_idx=m_skin, subdiv=1)

    # Neck & Head
    hx_off = 0.12 if pose == "cycle" else 0.0
    head_z = hip_z + 0.74
    put_part(hx_off, 0.0, hip_z + 0.63, _add_cyl, 0.048, 0.045, 0.10, segs=8, mat_idx=m_skin)
    put_part(hx_off, 0.0, head_z, _add_sphere, 0.105, 0.098, 0.118, mat_idx=m_skin, subdiv=2)

    # Headgear: Sculpted Firefighter Helmet (with extended rear nape brim + front brass shield!) OR hair/bike helmet!
    if outfit == "turnout":
        put_part(hx_off, 0.0, head_z + 0.07, _add_sphere, 0.125, 0.12, 0.09, mat_idx=m_helmet, subdiv=2)
        put_part(hx_off - 0.04, 0.0, head_z + 0.02, _add_box, 0.30, 0.24, 0.03, mat_idx=m_helmet)  # brim + rear ducktail!
        put_part(hx_off + 0.12, 0.0, head_z + 0.09, _add_box, 0.03, 0.07, 0.09, mat_idx=m_stripe)  # front helmet shield!
    elif pose == "cycle":
        put_part(hx_off, 0.0, head_z + 0.07, _add_sphere, 0.13, 0.11, 0.08, mat_idx=m_helmet, subdiv=2)
    else:
        put_part(hx_off - 0.01, 0.0, head_z + 0.05, _add_sphere, 0.108, 0.102, 0.092, mat_idx=m_hair, subdiv=2)


def _add_bicycle(bm, x, y, z, yaw, m_frame, m_rubber, m_chrome):
    c, s = math.cos(yaw), math.sin(yaw)
    def put(lx, ly, lz, fn, *args, **kwargs):
        if "rot_z" in kwargs:
            kwargs["rot_z"] += yaw
        else:
            kwargs["rot_z"] = yaw
        fn(bm, x + lx*c - ly*s, y + lx*s + ly*c, z + lz, *args, **kwargs)
    # Two wheels (r=0.34m)
    put(-0.56, 0.0, 0.34, _add_cyl, 0.34, 0.34, 0.05, segs=14, mat_idx=m_rubber, axis="Y")
    put( 0.56, 0.0, 0.34, _add_cyl, 0.34, 0.34, 0.05, segs=14, mat_idx=m_rubber, axis="Y")
    put(-0.56, 0.0, 0.34, _add_cyl, 0.24, 0.24, 0.06, segs=10, mat_idx=m_chrome, axis="Y")
    put( 0.56, 0.0, 0.34, _add_cyl, 0.24, 0.24, 0.06, segs=10, mat_idx=m_chrome, axis="Y")
    # Diamond frame, seat & handlebars
    put( 0.0,  0.0, 0.72, _add_box, 0.72, 0.04, 0.05, mat_idx=m_frame)
    put(-0.18, 0.0, 0.58, _add_box, 0.05, 0.04, 0.54, mat_idx=m_frame, rot_y=math.radians(-18))
    put( 0.44, 0.0, 0.64, _add_box, 0.05, 0.04, 0.68, mat_idx=m_frame, rot_y=math.radians(-16))
    put( 0.36, 0.0, 0.96, _add_box, 0.05, 0.54, 0.05, mat_idx=m_chrome)  # handlebars!
    put(-0.24, 0.0, 0.88, _add_box, 0.24, 0.14, 0.06, mat_idx=m_rubber)  # saddle


def _make_vectorized_npc_template():
    """Articulated walking/standing NPC template (triangles only, unit Z=1.75m, mat 0 = jacket swapped per instance!)."""
    bm = bmesh.new()
    # 0=jacket (per-instance color!), 1=pants, 2=skin, 3=hair/shoes
    _add_limb(bm, (0.0,  0.09, 0.88), (0.14,  0.09, 0.04), 0.075, 0.052, segs=6, mat_idx=1, smooth=True)
    _add_limb(bm, (0.0, -0.09, 0.88), (-0.12, -0.09, 0.04), 0.075, 0.052, segs=6, mat_idx=1, smooth=True)
    _add_sphere(bm, 0.0, 0.0, 0.89, 0.11, 0.16, 0.09, mat_idx=1, subdiv=1)
    _add_box(bm, 0.0, 0.0, 1.18, 0.22, 0.36, 0.52, 0)  # torso jacket
    _add_limb(bm, (0.0,  0.22, 1.40), (-0.06,  0.23, 0.92), 0.050, 0.038, segs=6, mat_idx=0, smooth=True)
    _add_limb(bm, (0.0, -0.22, 1.40), (0.08, -0.23, 0.92), 0.050, 0.038, segs=6, mat_idx=0, smooth=True)
    _add_sphere(bm, 0.0, 0.0, 1.62, 0.105, 0.098, 0.118, mat_idx=2, subdiv=1)
    _add_sphere(bm, -0.01, 0.0, 1.67, 0.108, 0.100, 0.085, mat_idx=3, subdiv=1)
    bmesh.ops.triangulate(bm, faces=bm.faces)
    verts = [(v.co.x, v.co.y, v.co.z) for v in bm.verts]
    faces = [tuple(v.index for v in f.verts) for f in bm.faces]
    mat_idxs = [f.material_index for f in bm.faces]
    smooth = [True] * len(faces)
    bm.free()
    return verts, faces, mat_idxs, smooth


# =============================================================================
# MAIN ENTRYPOINT: POPULATE ALL VEHICLES & NPCs ACROSS STATION 9 & FMA 09!
# =============================================================================

def build_traffic_and_npcs(col_veh, col_npc, dem, proj, fma9_poly, st9_z0, chavez_x,
                           study_xy_bounds, belmont_pos, indoor_npc_spots=None):
    t0 = time.time()
    xmin, ymin, xmax, ymax = study_xy_bounds
    rng = random.Random(909)

    # --- Automotive & NPC Materials ---
    vmats = {
        "white": make_car_paint_material(bpy, "Veh_PearlWhite", (0.84, 0.85, 0.86), metallic=0.25, roughness=0.18),
        "silver": make_car_paint_material(bpy, "Veh_PacificSilver", (0.58, 0.60, 0.64), metallic=0.72, roughness=0.20),
        "charcoal": make_car_paint_material(bpy, "Veh_CharcoalMet", (0.14, 0.15, 0.17), metallic=0.58, roughness=0.20),
        "subaru_green": make_car_paint_material(bpy, "Veh_PortlandSubieGreen", (0.09, 0.22, 0.14), metallic=0.48, roughness=0.22),
        "navy": make_car_paint_material(bpy, "Veh_DeepNavy", (0.07, 0.14, 0.28), metallic=0.55, roughness=0.20),
        "burgundy": make_car_paint_material(bpy, "Veh_Burgundy", (0.36, 0.06, 0.07), metallic=0.52, roughness=0.20),
        "slate_blue": make_car_paint_material(bpy, "Veh_SlateBlue", (0.18, 0.29, 0.42), metallic=0.48, roughness=0.22),
        "bronze": make_car_paint_material(bpy, "Veh_BronzeMet", (0.38, 0.28, 0.18), metallic=0.56, roughness=0.22),
        "fire_red": make_car_paint_material(bpy, "Veh_PFR_Red", (0.58, 0.03, 0.02), metallic=0.32, roughness=0.18),
        "trimet_blue": make_car_paint_material(bpy, "Veh_TriMetBlue", (0.04, 0.24, 0.54), metallic=0.22, roughness=0.24),
        "trimet_orange": make_material(bpy, "Veh_TriMetOrange", (0.94, 0.36, 0.04), roughness=0.26),
        "rubber": make_material(bpy, "Veh_TireRubber", (0.06, 0.065, 0.07), roughness=0.88),
        "chrome": make_material(bpy, "Veh_AlloyChrome", (0.78, 0.80, 0.83), roughness=0.16, metallic=0.94),
        "glass_car": make_material(bpy, "Veh_TintedGlass", (0.05, 0.09, 0.13), roughness=0.04, metallic=0.18, specular=0.94),
        "glass_bus": make_material(bpy, "Veh_BusGlass", (0.08, 0.14, 0.18), roughness=0.05, alpha=0.45, specular=0.90),
        "headlight": make_material(bpy, "Veh_HeadlightLED", (0.98, 0.98, 0.92), roughness=0.12, emission=(0.98, 0.96, 0.88), emission_strength=3.6),
        "brake_red": make_material(bpy, "Veh_BrakeLightGlow", (0.98, 0.04, 0.02), roughness=0.15, emission=(1.0, 0.05, 0.02), emission_strength=4.5),
        "tail_dim": make_material(bpy, "Veh_Taillight", (0.58, 0.04, 0.03), roughness=0.20, emission=(0.8, 0.04, 0.02), emission_strength=1.2),
        "amber_led": make_material(bpy, "Veh_TriMetHeadsign", (1.0, 0.62, 0.05), roughness=0.20, emission=(1.0, 0.62, 0.05), emission_strength=3.2),
        "beacon_red": make_material(bpy, "Veh_EmergencyStrobe", (1.0, 0.05, 0.03), roughness=0.15, emission=(1.0, 0.06, 0.03), emission_strength=5.0),
    }

    # =========================================================================
    # A. HERO STREET TRAFFIC ON SE CESAR E CHAVEZ BLVD + STATION 9 CREW YARD!
    # =========================================================================
    road_z = st9_z0 + 0.08
    # Iconic Portland TriMet Route 75 Bus stopped northbound south of crosswalk yielding to Engine 9!
    _build_trimet_bus(col_veh, "Hero_TriMet_Bus_Route75", chavez_x + 4.9, -12.5, road_z, math.pi * 0.5, vmats)

    # Cars queued behind crosswalk & southbound on SE Cesar E Chavez Blvd!
    hero_cars = [
        # (name, x, y, yaw, paint, style, braking, fire_suv)
        ("Hero_Car_NB_Yield_Subaru",   chavez_x + 1.8,  -7.2,  math.pi*0.5, "subaru_green", "wagon",  True,  False),
        ("Hero_Car_NB_Queue_Sedan",    chavez_x + 1.8, -14.8,  math.pi*0.5, "silver",       "sedan",  True,  False),
        ("Hero_Car_NB_Queue_Van",      chavez_x + 4.9, -24.5,  math.pi*0.5, "white",        "van",    True,  False),
        ("Hero_Car_SB_Yield_SUV",      chavez_x - 1.8,  20.5, -math.pi*0.5, "navy",         "suv",    True,  False),
        ("Hero_Car_SB_Yield_Pickup",   chavez_x - 5.0,  22.0, -math.pi*0.5, "burgundy",     "pickup", True,  False),
        ("Hero_Car_SB_Passing_Sedan",  chavez_x - 1.8, -15.5, -math.pi*0.5, "charcoal",     "sedan",  False, False),
        ("Hero_Car_SB_Passing_Blue",   chavez_x - 5.0,  -4.0, -math.pi*0.5, "slate_blue",   "wagon",  False, False),
        ("Hero_Car_NB_Cleared_Bronze", chavez_x + 1.8,  34.0,  math.pi*0.5, "bronze",       "suv",    False, False),
    ]
    for nm, cx, cy, yaw, pkey, sty, brk, fsuv in hero_cars:
        cz = max(st9_z0 + 0.11, dem.sample(cx, cy, use_local=True) + 0.11) if -38.0 <= cy <= 42.0 else dem.sample(cx, cy, use_local=True) + 0.11
        _build_hero_car(col_veh, nm, cx, cy, cz, yaw, vmats[pkey], vmats, style=sty, braking=brk, fire_suv=fsuv)

    # Rear Station 9 Crew Parking Lot + Cesar Apartments Courtyard!
    _build_hero_car(col_veh, "Vehicle_PFR_Battalion_SUV", 13.5, -5.2, st9_z0 + 0.10, math.pi, vmats["fire_red"], vmats, style="suv", fire_suv=True)
    _build_hero_car(col_veh, "Vehicle_Crew_Subaru", 13.5, -2.4, st9_z0 + 0.10, math.pi, vmats["subaru_green"], vmats, style="wagon")
    _build_hero_car(col_veh, "Vehicle_Crew_Pickup", 13.5,  0.4, st9_z0 + 0.10, math.pi, vmats["silver"], vmats, style="pickup")
    cz_apt = dem.sample(-3.0, 42.0, use_local=True) + 0.13
    _build_hero_car(col_veh, "Vehicle_Cesar_1", 5.5, 34.0, cz_apt, 0.0, vmats["slate_blue"], vmats, style="sedan")
    _build_hero_car(col_veh, "Vehicle_Cesar_2", 5.5, 42.0, cz_apt, 0.0, vmats["charcoal"], vmats, style="suv")
    _build_hero_car(col_veh, "Vehicle_Cesar_3", -9.5, 46.0, cz_apt, math.pi, vmats["white"], vmats, style="wagon")

    # =========================================================================
    # B. 650+ ORIENTED FMA 09 TRAFFIC & PARKED CARS + MORE TRIMET BUSES!
    # =========================================================================
    osm = json.loads((DATA_DIR / "osm_fma9.json").read_text())
    nodes = {el["id"]: proj.ll_to_xy(el["lon"], el["lat"]) for el in osm["elements"] if el["type"] == "node"}

    car_paints = [vmats["white"], vmats["silver"], vmats["charcoal"], vmats["subaru_green"],
                  vmats["navy"], vmats["burgundy"], vmats["slate_blue"], vmats["bronze"]]
    car_instances = []
    bus_count = 0
    ped_sidewalk_spots = []

    for el in osm["elements"]:
        if el["type"] != "way":
            continue
        tags = el.get("tags", {})
        hw = tags.get("highway")
        if hw not in ("primary", "secondary", "tertiary", "residential"):
            continue
        nds = el.get("nodes", [])
        pts = [nodes[nid] for nid in nds if nid in nodes]
        if len(pts) < 2:
            continue
        for i in range(len(pts) - 1):
            x0, y0 = pts[i]
            x1, y1 = pts[i + 1]
            mx, my = 0.5*(x0+x1), 0.5*(y0+y1)
            if not (xmin + 25 <= mx <= xmax - 25 and ymin + 25 <= my <= ymax - 25):
                continue
            # Keep immediate hero Chavez Blvd stretch exclusive to hero traffic!
            if -50.0 <= mx <= -22.0 and -38.0 <= my <= 42.0:
                continue
            seg = math.hypot(x1 - x0, y1 - y0)
            if seg < 12.0:
                continue
            dist_st9 = math.hypot(mx, my)
            # Higher traffic density closer to Station 9 & on major arterials!
            if hw in ("primary", "secondary"):
                prob = 0.72 if dist_st9 < 700 else 0.35
                lane_off = 2.6
            elif hw == "tertiary":
                prob = 0.45 if dist_st9 < 600 else 0.18
                lane_off = 2.1
            else:
                prob = 0.32 if dist_st9 < 550 else 0.08
                lane_off = 2.3  # curb-parked residential cars!

            if rng.random() > prob:
                continue
            if len(car_instances) >= 720:
                continue

            t_frac = rng.uniform(0.22, 0.78)
            vx = x0 + (x1 - x0) * t_frac
            vy = y0 + (y1 - y0) * t_frac
            dx, dy = (x1 - x0) / seg, (y1 - y0) / seg
            direction = 1.0 if rng.random() < 0.5 else -1.0
            fdx, fdy = dx * direction, dy * direction
            # Right-hand offset perpendicular to travel direction: (fdy, -fdx)
            rx, ry = fdy * lane_off, -fdx * lane_off
            cx, cy = vx + rx, vy + ry
            yaw = math.atan2(fdy, fdx)
            z_front = dem.sample(cx + fdx * 2.0, cy + fdy * 2.0)
            z_back = dem.sample(cx - fdx * 2.0, cy - fdy * 2.0)
            pitch = -math.atan2(z_front - z_back, 4.0)
            cz = 0.5 * (z_front + z_back) + 0.28

            # Place 6 extra Portland TriMet Buses along major corridors (Hawthorne, Belmont, Chavez, Division)!
            if hw in ("primary", "secondary") and bus_count < 6 and dist_st9 > 140 and dist_st9 < 1400 and rng.random() < 0.04:
                _build_trimet_bus(col_veh, f"TriMet_Bus_{bus_count+2}", cx, cy, cz, yaw, vmats)
                bus_count += 1
                continue

            # Random vehicle proportions (sedan / SUV / pickup / van)
            r_t = rng.random()
            if r_t < 0.45:
                sx, sy, sz = rng.uniform(4.4, 4.8), 1.84, 1.46
            elif r_t < 0.80:
                sx, sy, sz = rng.uniform(4.7, 5.1), 1.94, 1.78
            elif r_t < 0.92:
                sx, sy, sz = 5.4, 2.00, 1.86
            else:
                sx, sy, sz = 5.5, 2.04, 2.25
            paint_idx = rng.randrange(len(car_paints))
            car_instances.append((cx, cy, cz, yaw, pitch, sx, sy, sz, paint_idx))

            # Collect sidewalk pedestrian candidate spots near inner-core streets
            if dist_st9 < 850 and len(ped_sidewalk_spots) < 350 and rng.random() < 0.45:
                sw_off = lane_off + 3.8
                ped_sidewalk_spots.append((vx + fdy * sw_off, vy - fdx * sw_off, yaw))

    cv, cf, cmi, csm = _make_vectorized_car_template()
    # Template mat 0 -> swapped to car_paints[0..7]; append fixed mats at indices 8,9,10,11!
    cmi_remapped = [0 if m == 0 else (m + len(car_paints) - 1) for m in cmi]
    fleet_mats = car_paints + [vmats["rubber"], vmats["glass_car"], vmats["headlight"], vmats["tail_dim"]]
    o_fleet = build_vectorized_mesh_rot(
        bpy, "Traffic_FMA9_Vehicles_Fleet", cv, cf, cmi_remapped, csm,
        car_instances, fleet_mats, replace_mat_src=0
    )
    col_veh.objects.link(o_fleet)

    # =========================================================================
    # C. HERO ARTICULATED FIREFIGHTERS, OFFICERS, PEDESTRIANS & CYCLISTS!
    # =========================================================================
    npc_mats = [
        make_material(bpy, "NPC_Skin_Warm", (0.76, 0.56, 0.44), roughness=0.58),          # 0
        make_material(bpy, "NPC_Skin_Deep", (0.42, 0.27, 0.19), roughness=0.58),          # 1
        make_material(bpy, "NPC_Hair_Dark", (0.10, 0.08, 0.06), roughness=0.80),          # 2
        make_material(bpy, "NPC_Turnout_Tan", (0.66, 0.50, 0.22), roughness=0.82),        # 3
        make_material(bpy, "NPC_PFR_NavyUniform", (0.06, 0.10, 0.20), roughness=0.78),    # 4
        make_material(bpy, "NPC_Pants_Charcoal", (0.12, 0.13, 0.15), roughness=0.84),     # 5
        make_material(bpy, "NPC_Shoes_Black", (0.06, 0.06, 0.07), roughness=0.68),        # 6
        make_material(bpy, "NPC_Helmet_Yellow", (0.94, 0.72, 0.04), roughness=0.25),      # 7
        make_material(bpy, "NPC_Helmet_RedCaptain", (0.78, 0.05, 0.04), roughness=0.22),  # 8
        make_material(bpy, "NPC_Reflective_Lime", (0.82, 0.96, 0.12), roughness=0.22, emission=(0.82, 0.96, 0.12), emission_strength=0.65),  # 9
        make_material(bpy, "NPC_SCBA_Silver", (0.68, 0.70, 0.74), roughness=0.30, metallic=0.75),  # 10
        make_material(bpy, "NPC_Jacket_Teal", (0.08, 0.34, 0.36), roughness=0.80),        # 11
        make_material(bpy, "NPC_Jacket_Rust", (0.56, 0.18, 0.10), roughness=0.80),        # 12
        make_material(bpy, "NPC_Jacket_Mustard", (0.74, 0.52, 0.10), roughness=0.80),     # 13
        make_material(bpy, "NPC_Jacket_Olive", (0.20, 0.30, 0.16), roughness=0.80),       # 14
        make_material(bpy, "NPC_Jacket_Denim", (0.14, 0.24, 0.42), roughness=0.82),       # 15
        make_material(bpy, "NPC_Jacket_Plum", (0.38, 0.14, 0.28), roughness=0.80),        # 16
        make_material(bpy, "NPC_Bike_Red", (0.72, 0.08, 0.06), roughness=0.25, metallic=0.60),  # 17
    ]

    bm_crew = bmesh.new()
    f1z = st9_z0 + 0.16
    f2z = st9_z0 + 4.18

    # --- 16 HERO PORTLAND FIRE STATION 9 CREW & OFFICERS (INSIDE & OUTSIDE!) ---
    # 1. Engineer in full turnout gear + yellow helmet inspecting Engine 9 pump panel!
    _add_articulated_person(bm_crew, -22.2, 2.75, st9_z0 + 0.11, math.pi*0.55, "stand", "turnout", 0, 2, 3, 3, 6, 7, 9, 10)
    # 2. Captain in turnout gear + RED Captain helmet spotting Engine 9 onto Chavez Blvd!
    _add_articulated_person(bm_crew, -26.2, 6.40, st9_z0 + 0.11, math.pi*0.95, "point", "turnout", 1, 2, 3, 3, 6, 8, 9, 10)
    # 3. Firefighter gearing up at turnout lockers inside Bay 1!
    _add_articulated_person(bm_crew, -11.5, 2.35, f1z, -math.pi*0.45, "stand", "turnout", 0, 2, 3, 3, 6, 7, 9, 10)
    # 4. Firefighter striding across Bay 1 toward Engine 9!
    _add_articulated_person(bm_crew, -15.2, 6.20, f1z, math.pi*1.05, "walk", "turnout", 0, 2, 3, 3, 6, 7, 9, 10)
    # 5. Watch Officer seated at Watch Office CAD desk (visible through front lobby window!)
    _add_articulated_person(bm_crew, -22.8, -2.0, f1z, math.pi, "sit", "uniform", 1, 2, 4, 5, 6, 8, 9, 10)
    # 6-7. Two crew members seated at Firehouse Dining Table (visible through front SW windows!)
    _add_articulated_person(bm_crew, -20.7, -5.2, f1z, -math.pi*0.5, "sit", "uniform", 0, 2, 4, 5, 6, 7, 9, 10)
    _add_articulated_person(bm_crew, -19.6, -7.0, f1z,  math.pi*0.5, "sit", "uniform", 1, 2, 4, 5, 6, 7, 9, 10)
    # 8. Firefighter cooking at the commercial stainless range!
    _add_articulated_person(bm_crew, -13.0, -6.7, f1z, -math.pi*0.5, "stand", "uniform", 0, 2, 4, 5, 6, 7, 9, 10)
    # 9-10. Two crew members relaxing on Dayroom sectional sofa!
    _add_articulated_person(bm_crew, -7.6, -6.3, f1z, math.pi*0.5, "sit", "uniform", 0, 2, 4, 5, 6, 7, 9, 10)
    _add_articulated_person(bm_crew, -6.4, -6.3, f1z, math.pi*0.5, "sit", "uniform", 1, 2, 4, 5, 6, 7, 9, 10)
    # 11. Firefighter exercising in Fitness Weight Room!
    _add_articulated_person(bm_crew, -0.3, -5.2, f1z, -math.pi*0.7, "stand", "uniform", 0, 2, 4, 5, 6, 7, 9, 10)
    # 15-16. Museum Docent & Visitor inside Historic 1912 Belmont Firehouse!
    bfx, bfy, bfz = belmont_pos
    _add_articulated_person(bm_crew, bfx - 4.0, bfy + 1.2, bfz + 0.20, math.pi*0.8, "stand", "uniform", 0, 2, 4, 5, 6, 8, 9, 10)
    _add_articulated_person(bm_crew, bfx - 6.2, bfy + 2.4, bfz + 0.20, -math.pi*0.2, "stand", "civilian", 1, 2, 11, 5, 6, 7, 9, 10)

    bmesh.ops.recalc_face_normals(bm_crew, faces=bm_crew.faces)
    m_crew = bpy.data.meshes.new("NPC_Firefighters_and_Crew_Mesh")
    bm_crew.to_mesh(m_crew)
    bm_crew.free()
    for m in npc_mats:
        m_crew.materials.append(m)
    col_npc.objects.link(bpy.data.objects.new("NPC_Station9_Firefighters_and_Crew", m_crew))

    # --- SEPARATE FLOOR 2 CREW OBJECT (hides cleanly when Floor 2 cutaway is toggled!) ---
    bm_crew_f2 = bmesh.new()
    # 12. Captain upstairs on Floor 2 at desk overlooking Chavez Blvd!
    _add_articulated_person(bm_crew_f2, -22.2, -1.6, f2z, math.pi, "sit", "uniform", 0, 2, 4, 5, 6, 8, 9, 10)
    # 13. Firefighter on Floor 2 walking down central corridor!
    _add_articulated_person(bm_crew_f2, -10.5, -3.6, f2z, 0.0, "walk", "uniform", 1, 2, 4, 5, 6, 7, 9, 10)
    # 14. Firefighter on Floor 2 in Training Room beside Brass Fire Pole!
    _add_articulated_person(bm_crew_f2, 0.8, -2.5, f2z, math.pi*0.4, "stand", "uniform", 0, 2, 4, 5, 6, 7, 9, 10)
    bmesh.ops.recalc_face_normals(bm_crew_f2, faces=bm_crew_f2.faces)
    m_crew_f2 = bpy.data.meshes.new("NPC_Station9_Floor2_Crew_Mesh")
    bm_crew_f2.to_mesh(m_crew_f2)
    bm_crew_f2.free()
    for m in npc_mats:
        m_crew_f2.materials.append(m)
    obj_crew_f2 = bpy.data.objects.new("NPC_Station9_Floor2_Crew", m_crew_f2)
    col_npc.objects.link(obj_crew_f2)

    # --- HERO STREET PEDESTRIANS, CYCLISTS ON BIKES & CESAR APTS / 1722 RESIDENTS! ---
    bm_ped = bmesh.new()
    curb_e = chavez_x + 7.0
    curb_w = chavez_x - 7.0

    # Crosswalk pedestrians crossing SE Cesar E Chavez Blvd!
    street_npcs = [
        (chavez_x + 2.4, -0.7,  math.pi,       "walk",  11, True),
        (chavez_x - 1.2, -1.1,  0.0,           "walk",  12, False),
        (chavez_x - 4.0, -0.5,  0.05,          "walk",  13, True),
        # Commuters waiting at TriMet #75 Bus Shelter!
        (curb_e + 1.5, -13.5,   math.pi,       "sit",   14, False),
        (curb_e + 1.1, -11.8,  -math.pi*0.85,  "stand", 15, True),
        (curb_e + 1.3, -15.2,   math.pi*0.9,   "stand", 16, False),
        # Sidewalk pedestrians strolling along Chavez Blvd!
        (curb_e + 1.5,  22.5,  -math.pi*0.5,   "walk",  12, True),
        (curb_e + 1.8,  26.0,   math.pi*0.5,   "walk",  11, False),
        (curb_w - 1.4,   8.0,  -math.pi*0.5,   "walk",  13, False),
        (curb_w - 1.4, -14.0,   math.pi*0.5,   "walk",  15, True),
        # Residents inside 1722 SE Chavez Craftsman!
        (-13.8, -20.5, -math.pi*0.5, "sit",   16, False),
        (-7.8,  -22.2,  math.pi*0.3, "stand", 14, False),
    ]
    for px, py, pyaw, pose, jmat, bp in street_npcs:
        pz = dem.sample(px, py, use_local=True) + 0.14
        _add_articulated_person(bm_ped, px, py, pz, pyaw, pose, "civilian", rng.choice([0, 1]), 2, jmat, 5, 6, 7, 9, 10, has_backpack=bp)

    # Residents inside Cesar Apartments 3 floors (visible when roofs removed & through windows!)
    for fl in range(3):
        afz = cz_apt + fl * 3.10
        for ax, ay, ayaw, apose in (
            (-24.0, 32.0, 0.0, "stand"), (-18.0, 40.0, math.pi*0.5, "sit"),
            (-24.0, 50.0, -math.pi*0.5, "stand"), (14.5, 28.0, math.pi, "sit"),
            (18.0, 44.0, 0.0, "stand"), (-8.0, 62.0, -math.pi*0.5, "sit"),
            (6.0, 62.0, math.pi*0.5, "stand"),
        ):
            _add_articulated_person(bm_ped, ax, ay, afz, ayaw, apose, "civilian", rng.choice([0, 1]), 2, rng.randint(11, 16), 5, 6, 7, 9, 10)

    # 2 Iconic Portland Cyclists riding bicycles past Station 9!
    for bx, by, byaw, jmat in ((curb_w + 1.1, 14.0, -math.pi*0.5, 13), (curb_e - 1.0, 29.0, math.pi*0.5, 11)):
        bz = dem.sample(bx, by, use_local=True) + 0.08
        _add_bicycle(bm_ped, bx, by, bz, byaw, 17, 6, 10)
        _add_articulated_person(bm_ped, bx - 0.1*math.cos(byaw), by - 0.1*math.sin(byaw), bz, byaw, "cycle", "civilian", 0, 2, jmat, 5, 6, 7, 9, 10, has_backpack=True)

    bmesh.ops.recalc_face_normals(bm_ped, faces=bm_ped.faces)
    m_ped = bpy.data.meshes.new("NPC_Hero_Street_and_Residents_Mesh")
    bm_ped.to_mesh(m_ped)
    bm_ped.free()
    for m in npc_mats:
        m_ped.materials.append(m)
    col_npc.objects.link(bpy.data.objects.new("NPC_Hero_Pedestrians_Cyclists_Residents", m_ped))

    # --- 500+ FMA 09 SIDEWALK CITIZENS, PARK WALKERS & INDOOR NEIGHBORHOOD RESIDENTS! ---
    crowd_jackets = [npc_mats[11], npc_mats[12], npc_mats[13], npc_mats[14], npc_mats[15], npc_mats[16]]
    crowd_instances = []

    # 1. Sidewalk pedestrians
    for sx, sy, syaw in ped_sidewalk_spots:
        if xmin + 15 <= sx <= xmax - 15 and ymin + 15 <= sy <= ymax - 15:
            sz = dem.sample(sx, sy) + 0.16
            crowd_instances.append((sx, sy, sz, syaw + rng.uniform(-0.3, 0.3), 0.0, 1.0, 1.0, rng.uniform(0.92, 1.06), rng.randrange(len(crowd_jackets))))

    # 2. Park walkers / joggers in Laurelhurst Park & Mt. Tabor Reservoir 6 promenade!
    for _ in range(45):
        px = rng.uniform(-520, -180)
        py = rng.uniform(1100, 1300)
        crowd_instances.append((px, py, dem.sample(px, py) + 0.16, rng.uniform(0, 6.28), 0.0, 1.0, 1.0, rng.uniform(0.94, 1.05), rng.randrange(len(crowd_jackets))))
    for _ in range(30):
        side = rng.choice([1638.5, 1835.5])
        py = rng.uniform(-55, 205)
        crowd_instances.append((side, py, dem.sample(side, py) + 2.4, math.pi*0.5 if rng.random()<0.5 else -math.pi*0.5, 0.0, 1.0, 1.0, rng.uniform(0.94, 1.05), rng.randrange(len(crowd_jackets))))

    # 3. Indoor residents populated right inside the open furnished rooms of the 600m neighborhood!
    if indoor_npc_spots:
        for ix, iy, iz, iyaw in indoor_npc_spots[:320]:
            crowd_instances.append((ix, iy, iz, iyaw, 0.0, 1.0, 1.0, rng.uniform(0.94, 1.05), rng.randrange(len(crowd_jackets))))

    nv, nf, nmi, nsm = _make_vectorized_npc_template()
    nmi_remap = [0 if m == 0 else (m + len(crowd_jackets) - 1) for m in nmi]
    crowd_mats = crowd_jackets + [npc_mats[5], npc_mats[0], npc_mats[2]]
    o_crowd = build_vectorized_mesh_rot(
        bpy, "NPC_FMA9_Citizens_and_IndoorResidents", nv, nf, nmi_remap, nsm,
        crowd_instances, crowd_mats, replace_mat_src=0
    )
    col_npc.objects.link(o_crowd)

    print(f"  Built Traffic & NPCs in {time.time()-t0:.2f}s: "
          f"{len(car_instances) + len(hero_cars) + 7 + bus_count} vehicles ({bus_count+1} TriMet buses), "
          f"{16 + len(street_npcs) + 21 + 2 + len(crowd_instances)} articulated NPCs!", flush=True)
    return {"floor2_crew": obj_crew_f2}
