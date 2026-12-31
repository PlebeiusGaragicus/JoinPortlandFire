#!/usr/bin/env python3
"""
V3 FULL WALKABLE 2-STORY INTERIOR + ARCHITECTURAL HERO MODEL OF
PORTLAND FIRE STATION 9 (1706 SE Cesar E Chavez Blvd) & IMMEDIATE BLOCK!

Separate toggleable objects so you can inspect EVERY floor & interior room in 1 click:
  - Portland_Fire_Station_9_Floor1_and_Bay : Full 1st floor with REAL punched window
      openings & transparent glass! Includes complete Drive-Through Apparatus Bay
      (open Front & Rear Bay 1, trench drains, steel trusses, Plymovent exhaust,
      10 turnout gear lockers, SCBA cascade station, tool chest/workbench, hose rack,
      shiny brass Fire Pole, interior stairs) + Watch Office (monitors & FMA map),
      Public Lobby, Firehouse Kitchen (commercial range, hood, fridge, island, 8-seat
      oak dining table), Crew Dayroom (L-sectional, TV, coffee table, rug), & Gym
      (squat rack, bench, treadmills)!
  - Portland_Fire_Station_9_Floor2 : Separate toggleable 2nd floor with real punched
      windows, central corridor, 6 furnished Firefighter Bunk Dorms, Captain's
      Quarters & Office overlooking Chavez Blvd, Training Room, Bathroom/Lockers,
      and Brass Fire Pole drop railing!
  - Portland_Fire_Station_9_Roof_Removable : Standing-seam roofs, clerestory spine,
      rooftop HVAC & PF&R comms antenna mast!
  - Station9_Site_and_Streetscape : Apron, Chavez Blvd markings, Emergency Preemption
      Signal Gantry, TriMet Route 75 Bus Stop Shelter, crosswalk, trees, curb hydrant!
  - Cesar_Apartments_Interiors + Cesar_Apartments_Roof_Removable : 3-story U-shaped
      furnished courtyard apartments with clear windows, hallways, & apartment furniture!
  - Neighbor_1722_Interior + Neighbor_1722_Roof_Removable : 1926 Portland Craftsman
      bungalow with furnished living room, kitchen, bedroom & clear windows!
"""

import math
import bpy
import bmesh
from mathutils import Matrix
from geo_utils import (
    make_material,
    make_pbr_brick_material,
    make_pbr_metal_rib_material,
    make_pbr_concrete_material,
    make_pbr_asphalt_material,
    make_pbr_foliage_material,
)


def _add_box(bm, cx, cy, cz, sx, sy, sz, mat_idx=0, rot_z=0.0, rot_y=0.0):
    m = Matrix.Translation((cx, cy, cz))
    if rot_z != 0.0:
        m = m @ Matrix.Rotation(rot_z, 4, "Z")
    if rot_y != 0.0:
        m = m @ Matrix.Rotation(rot_y, 4, "Y")
    m = m @ Matrix.Diagonal((sx, sy, sz, 1.0))
    ret = bmesh.ops.create_cube(bm, size=1.0, matrix=m)
    for f in {f for v in ret["verts"] for f in v.link_faces}:
        f.material_index = mat_idx


def _add_cylinder(bm, cx, cy, cz, r, h, segs=14, mat_idx=0, axis="Z", r2=None, smooth=False):
    m = Matrix.Translation((cx, cy, cz))
    if axis == "X":
        m = m @ Matrix.Rotation(math.pi / 2.0, 4, "Y")
    elif axis == "Y":
        m = m @ Matrix.Rotation(math.pi / 2.0, 4, "X")
    ret = bmesh.ops.create_cone(
        bm, cap_ends=True, cap_tris=False, segments=segs,
        radius1=r, radius2=(r if r2 is None else r2), depth=h, matrix=m
    )
    for f in {f for v in ret["verts"] for f in v.link_faces}:
        f.material_index = mat_idx
        f.smooth = smooth


def _add_punched_wall_y(bm, x_center, y0, y1, z_bot, z_top, wt, win_spans, win_z0, win_z1,
                        mat_ext, mat_int, mat_glass, mat_frame, ext_is_neg_x=True,
                        mat_sill=None, add_sunshade_mat=None):
    """Build an exterior wall running along Y with REAL punched window holes & transparent glass!"""
    # Wall below sills
    if win_z0 > z_bot + 0.02:
        _add_box(bm, x_center, 0.5*(y0+y1), 0.5*(z_bot+win_z0), wt, y1 - y0, win_z0 - z_bot, mat_ext)
    # Wall above headers
    if z_top > win_z1 + 0.02:
        _add_box(bm, x_center, 0.5*(y0+y1), 0.5*(win_z1+z_top), wt, y1 - y0, z_top - win_z1, mat_ext)

    # Piers between punched windows
    cur_y = y0
    for wy0, wy1 in sorted(win_spans):
        if wy0 > cur_y + 0.02:
            _add_box(bm, x_center, 0.5*(cur_y+wy0), 0.5*(win_z0+win_z1), wt, wy0 - cur_y, win_z1 - win_z0, mat_ext)
        # Clear glass pane & crisp mullions inside the actual opening!
        ym = 0.5 * (wy0 + wy1)
        zm = 0.5 * (win_z0 + win_z1)
        ww = wy1 - wy0
        wh = win_z1 - win_z0
        _add_box(bm, x_center, ym, zm, 0.04, ww - 0.08, wh - 0.08, mat_glass)
        # Frame perimeter + center vertical mullions
        _add_box(bm, x_center, ym, win_z1 - 0.04, wt + 0.06, ww + 0.08, 0.10, mat_frame)
        _add_box(bm, x_center, ym, win_z0 + 0.04, wt + 0.06, ww + 0.08, 0.10, mat_sill if mat_sill is not None else mat_frame)
        _add_box(bm, x_center, wy0 + 0.04, zm, wt + 0.04, 0.08, wh, mat_frame)
        _add_box(bm, x_center, wy1 - 0.04, zm, wt + 0.04, 0.08, wh, mat_frame)
        for frac in (0.33, 0.67):
            _add_box(bm, x_center, wy0 + ww * frac, zm, 0.08, 0.06, wh - 0.08, mat_frame)
        if add_sunshade_mat is not None:
            sx_off = -0.45 if ext_is_neg_x else 0.45
            _add_box(bm, x_center + sx_off, ym, win_z1 + 0.06, 0.68, ww + 0.16, 0.07, add_sunshade_mat)
        cur_y = wy1
    if y1 > cur_y + 0.02:
        _add_box(bm, x_center, 0.5*(cur_y+y1), 0.5*(win_z0+win_z1), wt, y1 - cur_y, win_z1 - win_z0, mat_ext)


def _add_punched_wall_x(bm, y_center, x0, x1, z_bot, z_top, wt, win_spans, win_z0, win_z1,
                        mat_ext, mat_glass, mat_frame, mat_sill=None):
    """Build an exterior wall running along X with REAL punched window holes & transparent glass!"""
    if win_z0 > z_bot + 0.02:
        _add_box(bm, 0.5*(x0+x1), y_center, 0.5*(z_bot+win_z0), x1 - x0, wt, win_z0 - z_bot, mat_ext)
    if z_top > win_z1 + 0.02:
        _add_box(bm, 0.5*(x0+x1), y_center, 0.5*(win_z1+z_top), x1 - x0, wt, z_top - win_z1, mat_ext)

    cur_x = x0
    for wx0, wx1 in sorted(win_spans):
        if wx0 > cur_x + 0.02:
            _add_box(bm, 0.5*(cur_x+wx0), y_center, 0.5*(win_z0+win_z1), wx0 - cur_x, wt, win_z1 - win_z0, mat_ext)
        xm = 0.5 * (wx0 + wx1)
        zm = 0.5 * (win_z0 + win_z1)
        ww = wx1 - wx0
        wh = win_z1 - win_z0
        _add_box(bm, xm, y_center, zm, ww - 0.08, 0.04, wh - 0.08, mat_glass)
        _add_box(bm, xm, y_center, win_z1 - 0.04, ww + 0.08, wt + 0.06, 0.10, mat_frame)
        _add_box(bm, xm, y_center, win_z0 + 0.04, ww + 0.08, wt + 0.06, 0.10, mat_sill if mat_sill is not None else mat_frame)
        _add_box(bm, wx0 + 0.04, y_center, zm, 0.08, wt + 0.04, wh, mat_frame)
        _add_box(bm, wx1 - 0.04, y_center, zm, 0.08, wt + 0.04, wh, mat_frame)
        _add_box(bm, xm, y_center, zm, 0.06, 0.08, wh - 0.08, mat_frame)
        cur_x = wx1
    if x1 > cur_x + 0.02:
        _add_box(bm, 0.5*(cur_x+x1), y_center, 0.5*(win_z0+win_z1), x1 - cur_x, wt, win_z1 - win_z0, mat_ext)


def _add_prism_gable_ew(bm, x0, x1, y0, y1, z_eave, z_ridge, overhang=0.48,
                        mat_roof=0, mat_fascia=1, mat_gable=2, add_standing_seams=True):
    xa, xb = x0 - overhang, x1 + overhang
    ya, yb = y0 - overhang, y1 + overhang
    ym = 0.5 * (y0 + y1)
    t = 0.24

    w_sb = bm.verts.new((xa, ya, z_eave - t))
    w_st = bm.verts.new((xa, ya, z_eave))
    w_rb = bm.verts.new((xa, ym, z_ridge - t))
    w_rt = bm.verts.new((xa, ym, z_ridge))
    w_nb = bm.verts.new((xa, yb, z_eave - t))
    w_nt = bm.verts.new((xa, yb, z_eave))
    e_sb = bm.verts.new((xb, ya, z_eave - t))
    e_st = bm.verts.new((xb, ya, z_eave))
    e_rb = bm.verts.new((xb, ym, z_ridge - t))
    e_rt = bm.verts.new((xb, ym, z_ridge))
    e_nb = bm.verts.new((xb, yb, z_eave - t))
    e_nt = bm.verts.new((xb, yb, z_eave))

    def mkface(vs, mi):
        try:
            f = bm.faces.new(vs)
            f.material_index = mi
        except ValueError:
            pass

    mkface([w_st, e_st, e_rt, w_rt], mat_roof)
    mkface([w_rt, e_rt, e_nt, w_nt], mat_roof)
    mkface([w_rb, e_rb, e_sb, w_sb], mat_fascia)
    mkface([w_nb, e_nb, e_rb, w_rb], mat_fascia)
    mkface([w_sb, e_sb, e_st, w_st], mat_fascia)
    mkface([e_nb, w_nb, w_nt, e_nt], mat_fascia)
    mkface([w_sb, w_st, w_rt, w_rb], mat_fascia)
    mkface([w_rb, w_rt, w_nt, w_nb], mat_fascia)
    mkface([e_st, e_sb, e_rb, e_rt], mat_fascia)
    mkface([e_rt, e_rb, e_nb, e_nt], mat_fascia)

    wg_s = bm.verts.new((x0, y0, z_eave - t))
    wg_n = bm.verts.new((x0, y1, z_eave - t))
    wg_r = bm.verts.new((x0, ym, z_ridge - t))
    mkface([wg_s, wg_r, wg_n], mat_gable)
    eg_s = bm.verts.new((x1, y0, z_eave - t))
    eg_n = bm.verts.new((x1, y1, z_eave - t))
    eg_r = bm.verts.new((x1, ym, z_ridge - t))
    mkface([eg_s, eg_n, eg_r], mat_gable)

    _add_box(bm, 0.5*(xa+xb), ym, z_ridge + 0.04, (xb - xa) + 0.04, 0.24, 0.08, mat_fascia)
    if add_standing_seams:
        half_span = 0.5 * (yb - ya)
        slope_len = math.hypot(half_span, z_ridge - z_eave)
        slope_ang = math.atan2(z_ridge - z_eave, half_span)
        n_ribs = max(4, int((xb - xa) / 1.45))
        for i in range(1, n_ribs):
            rx = xa + (xb - xa) * (i / n_ribs)
            for y_s, ang_s in ((0.5*(ya+ym), slope_ang), (0.5*(ym+yb), -slope_ang)):
                m_s = (
                    Matrix.Translation((rx, y_s, 0.5*(z_eave+z_ridge) + 0.03))
                    @ Matrix.Rotation(ang_s, 4, "X")
                    @ Matrix.Diagonal((0.045, slope_len - 0.1, 0.055, 1.0))
                )
                ret = bmesh.ops.create_cube(bm, size=1.0, matrix=m_s)
                for f in {f for v in ret["verts"] for f in v.link_faces}:
                    f.material_index = mat_fascia


def _add_cone_tree(bm, x, y, z, trunk_h, crown_r, crown_h, mat_trunk, mat_foliage, broadleaf=False):
    import random as _rnd
    rng = _rnd.Random(int((x * 137 + y * 293) * 10))
    _add_cylinder(bm, x, y, z + trunk_h * 0.5, crown_r * 0.12, trunk_h, segs=10, mat_idx=mat_trunk, r2=crown_r * 0.075, smooth=True)
    if broadleaf:
        # AAA organic irregular multi-bough leaf canopy (14 organic jittered foliage lobes!)
        # Visible structural main boughs branching into crown
        for b_ang in (0.4, 2.5, 4.6):
            bx = x + math.cos(b_ang) * crown_r * 0.25
            by = y + math.sin(b_ang) * crown_r * 0.25
            _add_cylinder(bm, bx, by, z + trunk_h + crown_h * 0.18, crown_r * 0.055, crown_h * 0.42, segs=6, mat_idx=mat_trunk, r2=crown_r * 0.03, smooth=True)
        for ci in range(13):
            if ci == 0:
                ox, oy, oz, rr = 0.0, 0.0, 0.55, 0.56
            else:
                ang = (ci - 1) * (2.0 * math.pi / 12.0) + rng.uniform(-0.22, 0.22)
                dist = rng.uniform(0.28, 0.62)
                ox, oy = math.cos(ang) * dist, math.sin(ang) * dist
                oz = rng.uniform(0.26, 0.72)
                rr = rng.uniform(0.32, 0.50)
            m = (
                Matrix.Translation((x + ox * crown_r, y + oy * crown_r, z + trunk_h + crown_h * oz))
                @ Matrix.Diagonal((crown_r * rr, crown_r * rr * rng.uniform(0.85, 1.15), crown_h * rr * rng.uniform(0.65, 0.90), 1.0))
            )
            ret = bmesh.ops.create_icosphere(bm, subdivisions=2, radius=1.0, matrix=m)
            # Subtle vertex displacement for organic leafy silhouette (zero plastic sphere look!)
            for v in ret["verts"]:
                v.co.x += rng.uniform(-0.18, 0.18)
                v.co.y += rng.uniform(-0.18, 0.18)
                v.co.z += rng.uniform(-0.14, 0.14)
            for f in {f for v in ret["verts"] for f in v.link_faces}:
                f.material_index = mat_foliage
                f.smooth = True
    else:
        # AAA Pacific Northwest Douglas Fir: 7 irregular ragged bough whorls!
        tiers = [(0.0, 1.05, 0.28), (0.14, 0.94, 0.26), (0.28, 0.82, 0.25), (0.42, 0.70, 0.24),
                 (0.56, 0.56, 0.23), (0.70, 0.40, 0.22), (0.83, 0.24, 0.20)]
        for frac_z, frac_r, frac_h in tiers:
            m = Matrix.Translation((x, y, z + trunk_h + crown_h * (frac_z + frac_h * 0.5))) @ Matrix.Rotation(rng.uniform(0, 6.28), 4, "Z")
            ret = bmesh.ops.create_cone(
                bm, cap_ends=True, cap_tris=False, segments=14,
                radius1=crown_r * frac_r, radius2=0.05, depth=crown_h * frac_h, matrix=m
            )
            for v in ret["verts"]:
                if v.co.z < z + trunk_h + crown_h * (frac_z + frac_h * 0.5):
                    v.co.x += rng.uniform(-0.26, 0.26)
                    v.co.y += rng.uniform(-0.26, 0.26)
                    v.co.z += rng.uniform(-0.18, 0.18)
            for f in {f for v in ret["verts"] for f in v.link_faces}:
                f.material_index = mat_foliage
                f.smooth = True


def _add_bed(bm, cx, cy, z_floor, rot_z, m_wood, m_sheet, m_blanket):
    """Detailed single/queen firehouse bunk bed with frame, mattress, blanket & pillow."""
    def put(lx, ly, lz, sx, sy, sz, mi):
        c, s = math.cos(rot_z), math.sin(rot_z)
        _add_box(bm, cx + lx*c - ly*s, cy + lx*s + ly*c, z_floor + lz, sx, sy, sz, mi, rot_z=rot_z)
    put(0.0, 0.0, 0.24, 2.05, 1.15, 0.24, m_wood)     # frame
    put(-0.98, 0.0, 0.56, 0.10, 1.18, 0.88, m_wood)   # headboard
    put(0.0, 0.0, 0.44, 1.94, 1.06, 0.20, m_sheet)    # mattress/sheet
    put(0.28, 0.0, 0.48, 1.32, 1.09, 0.18, m_blanket) # folded firehouse quilt
    put(-0.70, 0.0, 0.59, 0.36, 0.72, 0.14, m_sheet)  # pillow


def _add_desk_chair(bm, cx, cy, z_floor, rot_z, m_wood, m_dark, m_screen):
    def put(lx, ly, lz, sx, sy, sz, mi):
        c, s = math.cos(rot_z), math.sin(rot_z)
        _add_box(bm, cx + lx*c - ly*s, cy + lx*s + ly*c, z_floor + lz, sx, sy, sz, mi, rot_z=rot_z)
    put(0.0, 0.0, 0.74, 1.45, 0.72, 0.06, m_wood)     # desktop
    put(-0.65, 0.0, 0.37, 0.08, 0.66, 0.72, m_dark)   # leg L
    put(0.65, 0.0, 0.37, 0.08, 0.66, 0.72, m_dark)    # leg R
    put(-0.12, -0.18, 1.02, 0.56, 0.05, 0.34, m_screen)  # monitor
    put(0.0, 0.55, 0.45, 0.52, 0.50, 0.08, m_dark)    # chair seat
    put(0.0, 0.78, 0.75, 0.50, 0.08, 0.54, m_dark)    # chair back
    put(0.0, 0.55, 0.22, 0.10, 0.10, 0.42, m_dark)    # chair stem


def _add_sofa(bm, cx, cy, z_floor, rot_z, length, m_fabric, m_wood):
    def put(lx, ly, lz, sx, sy, sz, mi):
        c, s = math.cos(rot_z), math.sin(rot_z)
        _add_box(bm, cx + lx*c - ly*s, cy + lx*s + ly*c, z_floor + lz, sx, sy, sz, mi, rot_z=rot_z)
    put(0.0, 0.0, 0.26, length, 0.92, 0.36, m_fabric)
    put(0.0, -0.36, 0.62, length, 0.22, 0.54, m_fabric)
    put(-length*0.46, 0.0, 0.48, 0.20, 0.92, 0.42, m_fabric)
    put(length*0.46, 0.0, 0.48, 0.20, 0.92, 0.42, m_fabric)


def _build_fire_engine(collection, name, x, y, z, yaw, mats):
    """V3 Portland Fire & Rescue Engine 9 Pumper with crosslay hoses, air horns & 3D E-9 badge!"""
    bm = bmesh.new()
    m_red, m_white, m_chrome, m_dark, m_glass, m_strobe_r, m_headlight, m_gold = range(8)

    _add_box(bm, 0.0, 0.0, 0.60, 9.0, 2.15, 0.36, m_dark)
    _add_box(bm, -4.60, 0.0, 0.62, 0.62, 2.54, 0.34, m_chrome)
    _add_cylinder(bm, -4.78, 0.68, 0.85, 0.12, 0.30, segs=10, mat_idx=m_chrome)
    _add_box(bm, -4.72, -0.70, 0.78, 0.30, 0.45, 0.26, m_chrome)

    # Cab
    _add_box(bm, -3.05, 0.0, 1.48, 2.78, 2.46, 1.38, m_red)
    _add_box(bm, -3.02, 0.0, 2.43, 2.72, 2.44, 0.54, m_white)
    _add_box(bm, 0.22, 0.0, 1.40, 8.50, 2.51, 0.18, m_white)
    _add_box(bm, 0.22, 0.0, 1.52, 8.50, 2.52, 0.045, m_gold)
    _add_box(bm, 0.22, 0.0, 1.28, 8.50, 2.52, 0.045, m_gold)

    # Split windshield, mirrors, twin chrome air horns on roof!
    _add_box(bm, -4.40, -0.56, 2.02, 0.12, 1.02, 0.78, m_glass)
    _add_box(bm, -4.40, 0.56, 2.02, 0.12, 1.02, 0.78, m_glass)
    _add_box(bm, -4.42, 0.0, 2.02, 0.14, 0.10, 0.82, m_dark)
    _add_box(bm, -3.55, 0.0, 2.02, 0.96, 2.48, 0.72, m_glass)
    _add_box(bm, -2.35, 0.0, 2.02, 0.76, 2.48, 0.72, m_glass)
    for my in (-1.40, 1.40):
        _add_box(bm, -4.15, my, 1.98, 0.10, 0.14, 0.44, m_chrome)
        _add_box(bm, -4.15, my * 0.90, 2.18, 0.05, 0.28, 0.04, m_chrome)
        _add_box(bm, -4.15, my * 0.90, 1.78, 0.05, 0.28, 0.04, m_chrome)
    for ay in (-0.82, 0.82):
        _add_cylinder(bm, -3.1, ay, 2.78, 0.07, 0.55, segs=8, mat_idx=m_chrome, axis="X", r2=0.04)

    # Grille, quad LED headlights, strobes & roof lightbar
    _add_box(bm, -4.45, 0.0, 1.22, 0.08, 1.26, 0.58, m_chrome)
    for gz in (1.02, 1.14, 1.26, 1.38):
        _add_box(bm, -4.49, 0.0, gz, 0.04, 1.16, 0.04, m_dark)
    for hy in (-0.94, 0.94):
        _add_box(bm, -4.46, hy, 1.14, 0.08, 0.36, 0.22, m_headlight)
        _add_box(bm, -4.46, hy, 1.42, 0.08, 0.32, 0.14, m_strobe_r)
        _add_box(bm, -4.05, hy * 1.31, 1.05, 0.24, 0.06, 0.14, m_strobe_r)
    _add_box(bm, -3.90, 0.0, 2.80, 0.32, 2.02, 0.16, m_strobe_r)
    _add_box(bm, -3.90, 0.0, 2.80, 0.34, 0.58, 0.17, m_headlight)
    _add_box(bm, -4.25, 0.0, 2.66, 0.16, 1.45, 0.10, m_headlight)

    # Mid-ship pump panel + pre-connect yellow/red crosslay attack hoses + deck gun!
    _add_box(bm, -1.08, 0.0, 1.72, 1.18, 2.48, 1.80, m_chrome)
    _add_box(bm, -1.08, 0.0, 2.25, 0.45, 2.52, 0.22, m_gold)      # yellow crosslay 1
    _add_box(bm, -1.08, 0.0, 2.48, 0.45, 2.52, 0.18, m_strobe_r)  # red crosslay 2
    for py in (-1.27, 1.27):
        _add_cylinder(bm, -1.08, py, 1.15, 0.16, 0.16, segs=12, mat_idx=m_gold, axis="Y")
        _add_box(bm, -1.08, py, 1.82, 0.85, 0.05, 0.55, m_dark)
    _add_cylinder(bm, -1.05, 0.0, 2.88, 0.11, 0.58, segs=10, mat_idx=m_chrome)
    _add_cylinder(bm, -1.25, 0.0, 3.15, 0.08, 0.65, segs=10, mat_idx=m_gold, axis="X")

    # Rear apparatus body + roll-up compartments + ladders + chevrons
    _add_box(bm, 1.92, 0.0, 1.82, 4.98, 2.48, 2.04, m_red)
    for rx in (0.35, 2.05, 3.65):
        _add_box(bm, rx, 0.0, 1.56, 1.28, 2.52, 1.26, m_chrome)
        for rz in (1.10, 1.35, 1.60, 1.85, 2.05):
            _add_box(bm, rx, 0.0, rz, 1.26, 2.54, 0.03, m_dark)
    _add_box(bm, 1.98, 0.0, 2.92, 4.65, 1.75, 0.24, m_dark)
    _add_cylinder(bm, 2.0, -0.95, 2.98, 0.12, 4.8, segs=10, mat_idx=m_dark, axis="X")
    _add_box(bm, 2.0, 0.96, 2.96, 4.90, 0.24, 0.30, m_chrome)
    _add_box(bm, 4.55, 0.0, 0.64, 0.40, 2.50, 0.18, m_chrome)
    _add_box(bm, 4.43, 0.0, 1.68, 0.06, 2.24, 1.56, m_strobe_r)
    for cy_off in (-0.85, -0.35, 0.15, 0.65):
        _add_box(bm, 4.46, cy_off, 1.68, 0.04, 0.22, 1.52, m_gold)
    for ry in (-1.06, 1.06):
        _add_box(bm, 4.42, ry, 2.75, 0.18, 0.22, 0.22, m_strobe_r)
    for wx in (-3.25, 2.05):
        for wy in (-1.12, 1.12):
            _add_cylinder(bm, wx, wy, 0.54, 0.52, 0.38, segs=18, mat_idx=m_dark, axis="Y", smooth=True)
            _add_cylinder(bm, wx, wy + (0.04 if wy > 0 else -0.04), 0.54, 0.28, 0.34, segs=14, mat_idx=m_chrome, axis="Y", smooth=True)

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    for m in [
        mats["engine_red"], mats["sign_white"], mats["chrome"], mats["asphalt_dark"],
        mats["glass_solid"], mats["beacon_red"], mats["headlight_white"], mats["bollard_yellow"]
    ]:
        mesh.materials.append(m)
    obj = bpy.data.objects.new(name, mesh)
    obj.location = (x, y, z)
    obj.rotation_euler = (0.0, 0.0, yaw)
    collection.objects.link(obj)
    return obj


def _build_command_vehicle(collection, name, x, y, z, yaw, mats):
    bm = bmesh.new()
    m_white, m_red, m_chrome, m_dark, m_glass, m_strobe = range(6)
    _add_box(bm, 0.0, 0.0, 0.60, 7.9, 2.1, 0.34, m_dark)
    _add_box(bm, -2.85, 0.0, 1.72, 2.28, 2.38, 1.88, m_white)
    _add_box(bm, 1.15, 0.0, 1.94, 5.80, 2.46, 2.36, m_white)
    _add_box(bm, 0.0, 0.0, 1.48, 8.02, 2.50, 0.28, m_red)
    _add_box(bm, -3.98, 0.0, 2.02, 0.10, 2.10, 0.80, m_glass)
    _add_box(bm, -2.95, 0.0, 2.02, 1.15, 2.42, 0.72, m_glass)
    _add_cylinder(bm, 0.7, 0.0, 3.25, 0.56, 0.30, segs=16, mat_idx=m_white, smooth=True)
    _add_cylinder(bm, 2.8, 0.45, 3.70, 0.09, 1.25, segs=10, mat_idx=m_chrome)
    _add_box(bm, 2.8, 0.45, 4.35, 0.28, 0.35, 0.22, m_dark)
    _add_box(bm, -3.55, 0.0, 2.75, 0.28, 1.88, 0.14, m_strobe)
    for wx in (-2.9, 1.85):
        for wy in (-1.10, 1.10):
            _add_cylinder(bm, wx, wy, 0.50, 0.48, 0.34, segs=16, mat_idx=m_dark, axis="Y", smooth=True)
            _add_cylinder(bm, wx, wy + (0.04 if wy > 0 else -0.04), 0.50, 0.26, 0.30, segs=14, mat_idx=m_chrome, axis="Y", smooth=True)

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    for m in [mats["sign_white"], mats["engine_red"], mats["chrome"], mats["asphalt_dark"], mats["glass_solid"], mats["beacon_red"]]:
        mesh.materials.append(m)
    obj = bpy.data.objects.new(name, mesh)
    obj.location = (x, y, z)
    obj.rotation_euler = (0.0, 0.0, yaw)
    collection.objects.link(obj)
    return obj


def _build_detailed_neighbors_with_interiors(collection, dem, z0, mats):
    """
    Build Cesar Apartments (1616 SE Chavez, id=631) AND 1722 SE Chavez Craftsman (id=146915)
    WITH COMPLETE FURNISHED MULTI-STORY INTERIORS, PUNCHED CLEAR WINDOWS & REMOVABLE ROOFS!
    """
    mat_cesar_siding = make_material(bpy, "Nbr_CesarApt_Siding", (0.54, 0.50, 0.44), roughness=0.78)
    mat_cesar_roof = make_material(bpy, "Nbr_CesarApt_DarkRoof", (0.13, 0.14, 0.15), roughness=0.84)
    mat_craft_siding = make_material(bpy, "Nbr_Craftsman_Sage", (0.44, 0.50, 0.45), roughness=0.80)
    mat_craft_roof = make_material(bpy, "Nbr_Craftsman_LightRoof", (0.64, 0.65, 0.66), roughness=0.82)

    nbr_mats = [
        mat_cesar_siding, mat_cesar_roof, mats["brick"], mats["glass_clear"], mats["fascia_dark"],
        mats["apron_concrete"], mat_craft_siding, mat_craft_roof, mats["trunk"], mats["foliage_mid"],
        mats["drywall_warm"], mats["oak_floor"], mats["sofa_leather"], mats["bed_navy"], mats["sign_white"],
    ]
    # Indices: 0=cesar_siding, 1=cesar_roof, 2=brick, 3=glass_clear, 4=fascia, 5=concrete,
    # 6=craft_siding, 7=craft_roof, 8=trunk, 9=foliage, 10=drywall, 11=oak_floor, 12=sofa, 13=bed_navy, 14=white

    bm_in = bmesh.new()
    bm_rf = bmesh.new()

    # === 1. CESAR APARTMENTS (3-STORY FURNISHED U-SHAPED COMPLEX!) ===
    cz0 = dem.sample(-3.0, 42.0, use_local=True)
    eave_c = cz0 + 9.4
    ridge_c = cz0 + 11.4
    wt = 0.36

    # Courtyard paving & trees
    _add_box(bm_in, -2.5, 38.0, cz0 + 0.05, 30.0, 40.0, 0.16, 5)
    for tx, ty, cr, ch in ((-2.5, 36.0, 3.0, 6.2), (-2.0, 44.0, 3.4, 7.0), (-11.5, 25.0, 2.8, 5.4)):
        _add_cone_tree(bm_in, tx, ty, cz0, 2.2, cr, ch, 8, 9, broadleaf=True)

    wings = [
        ("N", -27.6, 22.2, 57.2, 68.1),
        ("W", -27.6, -15.4, 24.5, 57.2),
        ("E", 10.2, 22.2, 18.6, 57.2),
    ]
    for wtag, wx0, wx1, wy0, wy1 in wings:
        _add_box(bm_in, 0.5*(wx0+wx1), 0.5*(wy0+wy1), cz0 - 1.0, (wx1-wx0)+0.2, (wy1-wy0)+0.2, 2.0, 2)
        # 3 Real floor slabs!
        for fl in range(3):
            fz = cz0 + 0.10 + fl * 3.10
            _add_box(bm_in, 0.5*(wx0+wx1), 0.5*(wy0+wy1), fz, (wx1-wx0)-0.3, (wy1-wy0)-0.3, 0.18, 11)
            z_b, z_t = fz + 0.09, fz + 3.02
            m_ext = 2 if fl == 0 else 0
            # Hollow exterior walls with punched clear windows!
            if wtag in ("W", "E"):
                wspans = [(wy0 + 2.2 + k * 5.2, wy0 + 4.4 + k * 5.2) for k in range(int((wy1 - wy0 - 3) / 5.2))]
                _add_punched_wall_y(bm_in, wx0 + wt*0.5, wy0, wy1, z_b, z_t, wt, wspans, z_b+0.85, z_b+2.35, m_ext, 10, 3, 4)
                _add_punched_wall_y(bm_in, wx1 - wt*0.5, wy0, wy1, z_b, z_t, wt, wspans, z_b+0.85, z_b+2.35, m_ext, 10, 3, 4)
                # South end cap with punched window
                _add_punched_wall_x(bm_in, wy0 + wt*0.5, wx0, wx1, z_b, z_t, wt, [(wx0+2.0, wx0+4.4), (wx1-4.4, wx1-2.0)], z_b+0.85, z_b+2.35, m_ext, 3, 4)
                # Central hallway walls + unit divider partitions + beds/sofas/tables inside EVERY unit!
                xm = 0.5 * (wx0 + wx1)
                _add_box(bm_in, xm - 1.1, 0.5*(wy0+wy1), 0.5*(z_b+z_t), 0.14, (wy1-wy0)-2.0, 2.85, 10)
                _add_box(bm_in, xm + 1.1, 0.5*(wy0+wy1), 0.5*(z_b+z_t), 0.14, (wy1-wy0)-2.0, 2.85, 10)
                for uy in [wy0 + 5.5 + k * 5.4 for k in range(int((wy1 - wy0 - 4) / 5.4))]:
                    _add_box(bm_in, 0.5*(wx0+xm-1.1), uy, 0.5*(z_b+z_t), (xm-1.1-wx0)-0.3, 0.14, 2.85, 10)
                    _add_box(bm_in, 0.5*(xm+1.1+wx1), uy, 0.5*(z_b+z_t), (wx1-xm-1.1)-0.3, 0.14, 2.85, 10)
                    # Furniture in West & East units on EVERY floor!
                    _add_bed(bm_in, wx0 + 2.4, uy - 2.6, fz + 0.09, 0.0, 11, 14, 13)
                    _add_sofa(bm_in, wx1 - 2.4, uy - 2.6, fz + 0.09, math.pi * 0.5, 2.1, 12, 11)
            else:
                # North wing (runs E-W)
                xspans = [(wx0 + 2.5 + k * 5.8, wx0 + 4.9 + k * 5.8) for k in range(int((wx1 - wx0 - 4) / 5.8))]
                _add_punched_wall_x(bm_in, wy1 - wt*0.5, wx0, wx1, z_b, z_t, wt, xspans, z_b+0.85, z_b+2.35, m_ext, 3, 4)
                _add_punched_wall_x(bm_in, wy0 + wt*0.5, wx0, wx1, z_b, z_t, wt, xspans, z_b+0.85, z_b+2.35, m_ext, 3, 4)
                _add_box(bm_in, wx0 + wt*0.5, 0.5*(wy0+wy1), 0.5*(z_b+z_t), wt, wy1-wy0, z_t-z_b, m_ext)
                _add_box(bm_in, wx1 - wt*0.5, 0.5*(wy0+wy1), 0.5*(z_b+z_t), wt, wy1-wy0, z_t-z_b, m_ext)
                ym = 0.5 * (wy0 + wy1)
                _add_box(bm_in, 0.5*(wx0+wx1), ym - 1.0, 0.5*(z_b+z_t), (wx1-wx0)-2.0, 0.14, 2.85, 10)
                _add_box(bm_in, 0.5*(wx0+wx1), ym + 1.0, 0.5*(z_b+z_t), (wx1-wx0)-2.0, 0.14, 2.85, 10)
                for ux in [wx0 + 6.0 + k * 6.0 for k in range(7)]:
                    _add_box(bm_in, ux, 0.5*(wy0+ym-1.0), 0.5*(z_b+z_t), 0.14, (ym-1.0-wy0)-0.3, 2.85, 10)
                    _add_box(bm_in, ux, 0.5*(ym+1.0+wy1), 0.5*(z_b+z_t), 0.14, (wy1-ym-1.0)-0.3, 2.85, 10)
                    _add_bed(bm_in, ux - 2.8, wy1 - 2.2, fz + 0.09, math.pi*0.5, 11, 14, 13)
                    _add_sofa(bm_in, ux - 2.8, wy0 + 2.2, fz + 0.09, 0.0, 2.2, 12, 11)

    # Cesar Apartments SEPARATE REMOVABLE DARK HIPPED ROOF!
    _add_prism_gable_ew(bm_rf, -27.6, 22.2, 57.2, 68.1, eave_c, ridge_c, overhang=0.5, mat_roof=1, mat_fascia=4, mat_gable=0, add_standing_seams=False)
    for wx0, wx1, wy0, wy1 in ((-27.6, -15.4, 24.5, 58.2), (10.2, 22.2, 18.6, 58.2)):
        xm = 0.5 * (wx0 + wx1)
        xa, xb, ya, yb = wx0 - 0.5, wx1 + 0.5, wy0 - 0.5, wy1 + 0.5
        v_sw, v_se = bm_rf.verts.new((xa, ya, eave_c)), bm_rf.verts.new((xb, ya, eave_c))
        v_nw, v_ne = bm_rf.verts.new((xa, yb, eave_c)), bm_rf.verts.new((xb, yb, eave_c))
        r_s, r_n = bm_rf.verts.new((xm, ya + 2.5, ridge_c)), bm_rf.verts.new((xm, yb - 1.5, ridge_c))
        for vs in ([v_sw, v_nw, r_n, r_s], [v_se, r_s, r_n, v_ne], [v_sw, r_s, v_se], [v_nw, v_ne, r_n]):
            try:
                bm_rf.faces.new(vs).material_index = 1
            except ValueError:
                pass

    # === 2. 1722 SE CHAVEZ CRAFTSMAN BUNGALOW (FULL FURNISHED INTERIOR + REMOVABLE ROOF!) ===
    hz0 = dem.sample(-8.0, -23.0, use_local=True)
    hx0, hx1, hy0, hy1 = -17.2, 0.8, -27.3, -18.7
    _add_box(bm_in, -8.2, -23.0, hz0 - 0.8, 19.8, 9.3, 1.8, 5)
    _add_box(bm_in, -8.2, -23.0, hz0 + 0.14, 17.6, 8.2, 0.16, 11)  # hardwood floor
    # Punched Craftsman walls
    _add_punched_wall_y(bm_in, hx0 + 0.15, hy0, hy1, hz0 + 0.20, hz0 + 4.20, 0.30, [(hy0+1.2, hy0+3.0), (hy1-3.0, hy1-1.2)], hz0+1.1, hz0+2.8, 6, 10, 3, 4)
    _add_punched_wall_y(bm_in, hx1 - 0.15, hy0, hy1, hz0 + 0.20, hz0 + 4.20, 0.30, [(hy0+2.5, hy1-2.5)], hz0+1.1, hz0+2.8, 6, 10, 3, 4)
    _add_punched_wall_x(bm_in, hy1 - 0.15, hx0, hx1, hz0 + 0.20, hz0 + 4.20, 0.30, [(-15.2,-13.4), (-11.2,-9.4), (-7.2,-5.4), (-3.2,-1.4)], hz0+1.1, hz0+2.8, 6, 3, 4)
    _add_punched_wall_x(bm_in, hy0 + 0.15, hx0, hx1, hz0 + 0.20, hz0 + 4.20, 0.30, [(-15.2,-13.4), (-11.2,-9.4), (-7.2,-5.4), (-3.2,-1.4)], hz0+1.1, hz0+2.8, 6, 3, 4)
    # Interior rooms & Craftsman furniture (Living, Kitchen/Dining, 2 Bedrooms!)
    _add_box(bm_in, -10.5, -23.0, hz0 + 2.05, 0.14, 6.2, 3.6, 10)
    _add_box(bm_in, -5.2, -23.0, hz0 + 2.05, 0.14, 6.2, 3.6, 10)
    _add_box(bm_in, -2.2, -23.0, hz0 + 2.05, 5.6, 0.14, 3.6, 10)
    _add_sofa(bm_in, -13.8, -20.5, hz0 + 0.22, 0.0, 2.4, 12, 11)
    _add_box(bm_in, -13.8, -22.2, hz0 + 0.55, 1.3, 0.75, 0.42, 11)  # coffee table
    _add_box(bm_in, -7.8, -20.8, hz0 + 0.92, 2.2, 1.1, 0.08, 11)    # dining table
    _add_box(bm_in, -7.8, -26.2, hz0 + 0.65, 4.4, 0.85, 0.88, 14)   # kitchen counter
    _add_bed(bm_in, -2.5, -20.8, hz0 + 0.22, 0.0, 11, 14, 13)       # bedroom 1
    _add_bed(bm_in, -2.5, -25.2, hz0 + 0.22, 0.0, 11, 14, 13)       # bedroom 2
    # Porch
    _add_box(bm_in, -18.3, -23.0, hz0 + 0.55, 2.4, 6.2, 1.1, 5)
    for py in (-25.6, -20.4):
        _add_box(bm_in, -19.2, py, hz0 + 2.0, 0.35, 0.35, 2.9, 6)
    # Removable Craftsman Roof!
    _add_prism_gable_ew(bm_rf, hx0, hx1, hy0, hy1, hz0 + 4.25, hz0 + 6.4, overhang=0.6, mat_roof=7, mat_fascia=4, mat_gable=6, add_standing_seams=False)
    _add_box(bm_rf, -18.3, -23.0, hz0 + 3.45, 2.6, 6.6, 0.25, 7)

    bmesh.ops.recalc_face_normals(bm_in, faces=bm_in.faces)
    m_in = bpy.data.meshes.new("Station9_Neighbors_Interiors_Mesh")
    bm_in.to_mesh(m_in)
    bm_in.free()
    for m in nbr_mats:
        m_in.materials.append(m)
    o_in = bpy.data.objects.new("Station9_Neighbors_Furnished_Interiors", m_in)
    collection.objects.link(o_in)

    bmesh.ops.recalc_face_normals(bm_rf, faces=bm_rf.faces)
    m_rf = bpy.data.meshes.new("Station9_Neighbors_Roofs_Mesh")
    bm_rf.to_mesh(m_rf)
    bm_rf.free()
    for m in nbr_mats:
        m_rf.materials.append(m)
    o_rf = bpy.data.objects.new("Station9_Neighbors_Roofs_Removable", m_rf)
    collection.objects.link(o_rf)
    return o_in, o_rf


def _add_3d_text(collection, name, text_str, loc, rot, size, depth, mat, align_x="CENTER"):
    font_curve = bpy.data.curves.new(name=name + "_Curve", type="FONT")
    font_curve.body = text_str
    font_curve.size = size
    font_curve.extrude = depth
    font_curve.align_x = align_x
    font_curve.align_y = "CENTER"
    font_curve.space_character = 1.06
    obj = bpy.data.objects.new(name, font_curve)
    obj.location = loc
    obj.rotation_euler = rot
    obj.data.materials.append(mat)
    collection.objects.link(obj)
    return obj


def build_station9_hero(collection, dem, chavez_x_center=-36.03):
    """
    Construct V3 Portland Fire Station 9 with FULL WALKABLE 2-STORY FURNISHED INTERIOR,
    separately toggleable Roof & 2nd Floor, TriMet #75 Bus Shelter, and Furnished Neighbors!
    """
    z0 = dem.sample(-10.0, 2.0, use_local=True)
    print(f"Building V3 Station 9 (Full 2-Story Walkable Interior + Removable Roof/Floor2) at z0 = {z0:.2f}m...", flush=True)

    mats = {
        "brick": make_pbr_brick_material(bpy, "St9_PBR_Brick", col1=(0.35, 0.105, 0.070), col2=(0.25, 0.075, 0.050), mortar=(0.50, 0.48, 0.43), scale=3.8, bump_strength=0.38),
        "concrete_base": make_pbr_concrete_material(bpy, "St9_PBR_ConcreteBase", (0.44, 0.43, 0.40), roughness=0.86),
        "metal_panel": make_pbr_metal_rib_material(bpy, "St9_PBR_MetalSiding", base_color=(0.27, 0.30, 0.34), metallic=0.56, roughness=0.38, rib_scale=4.5),
        "stucco_warm": make_pbr_concrete_material(bpy, "St9_PBR_FiberCement", (0.58, 0.55, 0.49), roughness=0.74, bump_strength=0.08),
        "fascia_dark": make_material(bpy, "St9_Fascia_BronzeCharcoal", (0.075, 0.085, 0.095), roughness=0.34, metallic=0.70),
        "roof_membrane": make_pbr_concrete_material(bpy, "St9_PBR_RoofMembrane", (0.45, 0.47, 0.50), roughness=0.64, bump_strength=0.06),
        # TRUE TRANSPARENT ARCHITECTURAL GLASS so interiors are clearly visible from outside!
        "glass_clear": make_material(bpy, "St9_Clear_Architectural_Glass", (0.12, 0.22, 0.28), roughness=0.05, metallic=0.12, alpha=0.28, specular=0.92),
        "glass_solid": make_material(bpy, "St9_Vehicle_Tinted_Glass", (0.06, 0.13, 0.19), roughness=0.05, metallic=0.20, specular=0.92),
        "bay_glass": make_material(bpy, "St9_BayDoor_Glass", (0.10, 0.17, 0.22), roughness=0.08, metallic=0.22, alpha=0.45, specular=0.88),
        "bay_frame": make_material(bpy, "St9_BayDoor_Aluminum", (0.48, 0.51, 0.54), roughness=0.28, metallic=0.84),
        "engine_red": make_material(bpy, "St9_Fire_Red", (0.58, 0.028, 0.022), roughness=0.18, metallic=0.30),
        "beacon_red": make_material(bpy, "St9_Beacon_Red", (0.98, 0.05, 0.03), roughness=0.18, emission=(1.0, 0.06, 0.03), emission_strength=4.5),
        "beacon_amber": make_material(bpy, "St9_Beacon_Amber", (0.98, 0.58, 0.04), roughness=0.18, emission=(1.0, 0.55, 0.04), emission_strength=3.5),
        "light_warm": make_material(bpy, "St9_Interior_LED_Warm", (1.0, 0.92, 0.76), roughness=0.25, emission=(1.0, 0.90, 0.70), emission_strength=3.6),
        "headlight_white": make_material(bpy, "St9_Headlight_LED", (0.96, 0.98, 1.0), roughness=0.15, emission=(0.95, 0.97, 1.0), emission_strength=2.2),
        "sign_white": make_material(bpy, "St9_White_Enamel", (0.86, 0.87, 0.89), roughness=0.26),
        "chrome": make_material(bpy, "St9_Brushed_Aluminum", (0.76, 0.78, 0.81), roughness=0.18, metallic=0.94),
        "brass_pole": make_material(bpy, "St9_Brass_FirePole", (0.88, 0.66, 0.14), roughness=0.12, metallic=0.96),
        "bollard_yellow": make_material(bpy, "St9_Safety_Yellow", (0.88, 0.62, 0.03), roughness=0.34),
        "turnout_tan": make_material(bpy, "St9_Turnout_Gear_Tan", (0.64, 0.50, 0.24), roughness=0.82),
        "apron_concrete": make_pbr_concrete_material(bpy, "St9_PBR_ApronConcrete", (0.48, 0.47, 0.44), roughness=0.86, bump_strength=0.12),
        "asphalt_dark": make_pbr_asphalt_material(bpy, "St9_PBR_Asphalt", (0.082, 0.088, 0.098), roughness=0.82),
        "paint_white": make_material(bpy, "St9_Road_Paint_White", (0.85, 0.85, 0.83), roughness=0.72),
        "paint_yellow": make_material(bpy, "St9_Road_Paint_Yellow", (0.86, 0.62, 0.04), roughness=0.70),
        "bay_interior": make_pbr_concrete_material(bpy, "St9_Bay_Interior_Wall", (0.62, 0.60, 0.57), roughness=0.82, bump_strength=0.06),
        "drywall_warm": make_material(bpy, "St9_Interior_Drywall", (0.80, 0.77, 0.71), roughness=0.85),
        "oak_floor": make_material(bpy, "St9_Interior_OakWood", (0.40, 0.26, 0.14), roughness=0.58),
        "tile_floor": make_material(bpy, "St9_Interior_KitchenTile", (0.58, 0.59, 0.60), roughness=0.42),
        "gym_mat": make_material(bpy, "St9_Gym_RubberMat", (0.12, 0.13, 0.14), roughness=0.86),
        "sofa_leather": make_material(bpy, "St9_Dayroom_Leather", (0.24, 0.13, 0.08), roughness=0.48),
        "bed_navy": make_material(bpy, "St9_Bunk_NavyBlanket", (0.10, 0.16, 0.30), roughness=0.84),
        "rug_red": make_material(bpy, "St9_Dayroom_Rug", (0.38, 0.12, 0.10), roughness=0.92),
        "monitor_glow": make_material(bpy, "St9_CAD_ScreenGlow", (0.12, 0.68, 0.88), roughness=0.15, emission=(0.14, 0.72, 0.94), emission_strength=2.2),
        "trimet_blue": make_material(bpy, "TriMet_Portland_Blue", (0.04, 0.24, 0.54), roughness=0.30),
        "trunk": make_material(bpy, "St9_Tree_Bark", (0.15, 0.10, 0.068), roughness=0.92),
        "foliage_dark": make_pbr_foliage_material(bpy, "St9_PBR_Foliage_Evergreen", (0.032, 0.105, 0.038), (0.085, 0.195, 0.062)),
        "foliage_mid": make_pbr_foliage_material(bpy, "St9_PBR_Foliage_Deciduous", (0.055, 0.155, 0.048), (0.155, 0.295, 0.088)),
        "grass": make_material(bpy, "St9_Landscaping_Turf", (0.12, 0.23, 0.090), roughness=0.90),
        "drain_grate": make_material(bpy, "St9_Drain_Grate_Iron", (0.18, 0.19, 0.20), roughness=0.45, metallic=0.75),
    }

    mat_list = list(mats.keys())
    idx = {k: i for i, k in enumerate(mat_list)}

    nx0, nx1 = -17.69, 3.36
    ny0, ny1 = 0.88, 13.97
    sx0, sx1 = -25.48, 3.30
    sy0, sy1 = -8.44, 0.94
    wt = 0.44

    # =========================================================================
    # OBJECT 1: STATION 9 FLOOR 1 + FULL DOUBLE-HEIGHT APPARATUS BAY INTERIOR
    # =========================================================================
    bm1 = bmesh.new()

    # Foundation plinths
    _add_box(bm1, 0.5*(nx0+nx1), 0.5*(ny0+ny1), z0 - 0.85, (nx1-nx0)+0.2, (ny1-ny0)+0.2, 2.0, idx["concrete_base"])
    _add_box(bm1, 0.5*(sx0+sx1), 0.5*(sy0+sy1), z0 - 0.85, (sx1-sx0)+0.2, (sy1-sy0)+0.2, 2.0, idx["concrete_base"])

    # --- NORTH WING: DOUBLE-DEEP DRIVE-THROUGH APPARATUS BAY ---
    _add_box(bm1, 0.5*(nx0+nx1), 0.5*(ny0+ny1), z0 + 0.08, (nx1-nx0)-0.3, (ny1-ny0)-0.3, 0.16, idx["apron_concrete"])
    for by_c in (4.55, 10.30):
        _add_box(bm1, -7.2, by_c, z0 + 0.165, 18.2, 0.36, 0.02, idx["drain_grate"])
        _add_box(bm1, -7.2, by_c - 1.95, z0 + 0.165, 18.5, 0.10, 0.015, idx["bollard_yellow"])
        _add_box(bm1, -7.2, by_c + 1.95, z0 + 0.165, 18.5, 0.10, 0.015, idx["bollard_yellow"])

    # Steel ceiling trusses, Plymovent exhaust tracks & hoses, high-bay LEDs
    for tx in (-15.0, -11.2, -7.4, -3.6, 0.2):
        _add_box(bm1, tx, 0.5*(ny0+ny1), z0 + 6.10, 0.18, (ny1-ny0)-0.8, 0.24, idx["fascia_dark"])
        _add_box(bm1, tx, 0.5*(ny0+ny1), z0 + 6.65, 0.16, (ny1-ny0)-0.8, 0.16, idx["fascia_dark"])
    for by_c in (4.55, 10.30):
        _add_box(bm1, -7.2, by_c + 1.4, z0 + 5.65, 17.5, 0.16, 0.16, idx["chrome"])
        _add_cylinder(bm1, -12.5, by_c + 1.4, z0 + 4.3, 0.11, 2.5, segs=8, mat_idx=idx["asphalt_dark"])
        for lx in (-14.2, -9.5, -4.8, -0.2):
            _add_box(bm1, lx, by_c, z0 + 5.88, 2.2, 0.44, 0.10, idx["light_warm"])

    # Interior wall separating Bay Hall from South Wing (with OPEN personnel doorway at X=-16.2!)
    _add_box(bm1, -17.1, ny0 + 0.18, z0 + 3.45, 1.0, 0.36, 6.9, idx["bay_interior"])
    _add_box(bm1, -6.1, ny0 + 0.18, z0 + 3.45, 18.8, 0.36, 6.9, idx["bay_interior"])
    _add_box(bm1, -16.1, ny0 + 0.18, z0 + 4.65, 1.2, 0.36, 4.5, idx["bay_interior"])  # header over doorway
    _add_box(bm1, -6.1, ny0 + 0.38, z0 + 1.35, 18.4, 0.04, 0.16, idx["engine_red"])

    # 10 OPEN-FRONT Turnout Gear Lockers stocked with hanging bunker coats, boots & helmets + SCBA Cascade Fill Station!
    for i_lk in range(10):
        lx = -14.6 + i_lk * 1.12
        # Open-front red steel locker frame (back panel, left/right dividers, boot shelf, helmet shelf, top cap!)
        _add_box(bm1, lx, ny0 + 0.40, z0 + 1.15, 1.06, 0.06, 2.08, idx["engine_red"])         # back panel
        _add_box(bm1, lx - 0.50, ny0 + 0.68, z0 + 1.15, 0.06, 0.58, 2.08, idx["engine_red"])  # left divider
        _add_box(bm1, lx + 0.50, ny0 + 0.68, z0 + 1.15, 0.06, 0.58, 2.08, idx["engine_red"])  # right divider
        _add_box(bm1, lx, ny0 + 0.68, z0 + 0.22, 0.98, 0.56, 0.06, idx["engine_red"])         # bottom boot base
        _add_box(bm1, lx, ny0 + 0.68, z0 + 1.72, 0.98, 0.54, 0.05, idx["engine_red"])         # upper helmet shelf
        _add_box(bm1, lx, ny0 + 0.68, z0 + 2.16, 1.06, 0.58, 0.06, idx["engine_red"])         # top cap
        # Hanging tan bunker coat + bright reflective hi-vis yellow stripes!
        _add_box(bm1, lx, ny0 + 0.64, z0 + 1.16, 0.54, 0.24, 0.94, idx["turnout_tan"])
        _add_box(bm1, lx, ny0 + 0.77, z0 + 0.88, 0.55, 0.04, 0.11, idx["bollard_yellow"])     # hem hi-vis stripe
        _add_box(bm1, lx, ny0 + 0.77, z0 + 1.24, 0.55, 0.04, 0.09, idx["bollard_yellow"])     # chest hi-vis stripe
        # Pair of black rubber fire boots standing on bottom shelf!
        _add_cylinder(bm1, lx - 0.12, ny0 + 0.72, z0 + 0.42, 0.075, 0.34, segs=8, mat_idx=idx["asphalt_dark"])
        _add_cylinder(bm1, lx + 0.12, ny0 + 0.72, z0 + 0.42, 0.075, 0.34, segs=8, mat_idx=idx["asphalt_dark"])
        # Yellow / Red firefighter helmet resting prominently on top shelf!
        h_mat = idx["bollard_yellow"] if i_lk % 3 else idx["engine_red"]
        _add_cylinder(bm1, lx, ny0 + 0.72, z0 + 1.88, 0.17, 0.16, segs=10, mat_idx=h_mat, smooth=True)
        _add_box(bm1, lx, ny0 + 0.72, z0 + 1.80, 0.36, 0.40, 0.03, h_mat)                     # helmet brim!
    # SCBA Cascade air fill station + 4 compressed air cylinders (X=-2.4, Y=1.55)
    _add_box(bm1, -2.5, ny0 + 0.72, z0 + 0.95, 1.6, 0.75, 1.6, idx["trimet_blue"])
    for cx_b in (-1.3, -0.95, -0.60, -0.25):
        _add_cylinder(bm1, cx_b, ny0 + 0.68, z0 + 1.05, 0.13, 1.75, segs=10, mat_idx=idx["chrome"], smooth=True)
    # Red rolling mechanic tool chest, workbench & hose drying rack along North interior bay wall!
    _add_box(bm1, -12.5, ny1 - 0.85, z0 + 0.62, 2.2, 0.72, 0.95, idx["engine_red"])
    _add_box(bm1, -9.5, ny1 - 0.85, z0 + 0.55, 2.8, 0.80, 0.90, idx["oak_floor"])
    _add_box(bm1, -5.0, ny1 - 0.90, z0 + 1.15, 3.2, 0.75, 2.0, idx["fascia_dark"])
    for hz in (0.65, 1.25, 1.85):
        _add_box(bm1, -5.0, ny1 - 0.90, z0 + hz, 2.9, 0.55, 0.14, idx["bollard_yellow"])

    # SHINY BRASS FIRE POLE descending from 2nd floor into SE corner of Apparatus Bay!
    _add_cylinder(bm1, 1.5, ny0 + 1.15, z0 + 3.85, 0.065, 7.2, segs=14, mat_idx=idx["brass_pole"], smooth=True)
    _add_cylinder(bm1, 1.5, ny0 + 1.15, z0 + 0.22, 0.65, 0.12, segs=16, mat_idx=idx["gym_mat"], smooth=True)  # landing pad!

    # North exterior bay wall (punched clerestory windows!)
    _add_box(bm1, 0.5*(nx0+nx1), ny1 - wt*0.5, z0 + 2.35, (nx1-nx0), wt, 4.7, idx["brick"])
    _add_punched_wall_x(
        bm1, ny1 - wt*0.5, nx0, nx1, z0 + 4.70, z0 + 6.95, wt,
        [(-15.5, -12.8), (-11.8, -9.1), (-8.1, -5.4), (-4.4, -1.7), (-0.7, 2.0)],
        z0 + 5.20, z0 + 6.40, idx["metal_panel"], idx["glass_clear"], idx["fascia_dark"]
    )
    _add_box(bm1, 0.5*(nx0+nx1), ny1 + 0.04, z0 + 4.72, (nx1-nx0)+0.16, 0.14, 0.24, idx["fascia_dark"])
    for px in (-16.1, -12.35, -8.65, -4.95, -1.3, 2.4):
        _add_box(bm1, px, ny1 + 0.06, z0 + 2.35, 0.55, 0.18, 4.7, idx["brick"])
        _add_box(bm1, px, ny1 + 0.07, z0 + 0.35, 0.62, 0.22, 0.70, idx["concrete_base"])

    # WEST & EAST APPARATUS BAY FACADES (Bay 1 OPEN on BOTH ends for full drive-through sightline!)
    bay_h = 4.45
    pier_spans = [(ny0, 2.35), (6.75, 8.10), (12.50, ny1)]
    for face_x, is_west in ((nx0, True), (nx1, False)):
        x_wall = face_x + (wt*0.5 if is_west else -wt*0.5)
        x_out = face_x + (-0.06 if is_west else 0.06)
        for py0, py1 in pier_spans:
            _add_box(bm1, x_wall, 0.5*(py0+py1), z0 + 2.35, wt, (py1-py0), 4.7, idx["brick"])
            _add_box(bm1, x_wall, 0.5*(py0+py1), z0 + 0.35, wt + 0.08, (py1-py0)+0.06, 0.70, idx["concrete_base"])
        # Punched upper transom windows above bays!
        _add_punched_wall_y(
            bm1, x_wall, ny0, ny1, z0 + 4.70, z0 + 6.95, wt,
            [(2.4, 6.7), (8.15, 12.45)], z0 + 5.25, z0 + 6.32,
            idx["metal_panel"], idx["bay_interior"], idx["glass_clear"], idx["fascia_dark"], ext_is_neg_x=is_west
        )
        _add_box(bm1, x_out, 0.5*(ny0+ny1), z0 + 4.72, 0.20, (ny1-ny0)+0.12, 0.34, idx["engine_red"])
        _add_box(bm1, x_out, 0.5*(ny0+ny1), z0 + 6.82, 0.18, (ny1-ny0)+0.16, 0.26, idx["fascia_dark"])

        for bay_idx, by_c in enumerate((4.55, 10.30)):
            _add_box(bm1, x_wall, by_c - 2.20, z0 + bay_h*0.5, wt+0.06, 0.12, bay_h, idx["fascia_dark"])
            _add_box(bm1, x_wall, by_c + 2.20, z0 + bay_h*0.5, wt+0.06, 0.12, bay_h, idx["fascia_dark"])
            _add_box(bm1, x_wall, by_c, z0 + bay_h + 0.08, wt+0.10, 4.54, 0.18, idx["fascia_dark"])
            if bay_idx == 0:
                # OPEN on both front & rear drive-through Bay 1!
                _add_box(bm1, x_wall + (0.12 if is_west else -0.12), by_c, z0 + 4.22, 0.10, 4.32, 0.38, idx["bay_frame"])
            else:
                _add_box(bm1, x_wall, by_c, z0 + bay_h*0.5, 0.05, 4.30, bay_h - 0.06, idx["bay_glass"])
                _add_box(bm1, x_wall, by_c, z0 + 0.42, 0.11, 4.32, 0.80, idx["bay_frame"])
                for rz in (0.84, 1.55, 2.26, 2.97, 3.68, 4.38):
                    _add_box(bm1, x_wall, by_c, z0 + rz, 0.12, 4.34, 0.09, idx["bay_frame"])
                for sy_off in (-2.12, -1.06, 0.0, 1.06, 2.12):
                    _add_box(bm1, x_wall, by_c + sy_off, z0 + bay_h*0.5, 0.12, 0.09, bay_h - 0.04, idx["bay_frame"])

        if is_west:
            for by_b in (2.05, 7.05, 7.80, 12.80):
                _add_cylinder(bm1, nx0 - 0.55, by_b, z0 + 0.52, 0.10, 1.04, segs=12, mat_idx=idx["bollard_yellow"], smooth=True)
                _add_cylinder(bm1, nx0 - 0.55, by_b, z0 + 1.05, 0.10, 0.08, segs=12, mat_idx=idx["engine_red"])
            for by_s in (1.75, 7.42, 13.15):
                _add_box(bm1, nx0 - 0.16, by_s, z0 + 4.35, 0.16, 0.18, 0.30, idx["beacon_red"])
        else:
            for by_b in (2.05, 7.05, 7.80, 12.80):
                _add_cylinder(bm1, nx1 + 0.55, by_b, z0 + 0.52, 0.10, 1.04, segs=10, mat_idx=idx["bollard_yellow"], smooth=True)

    # --- SOUTH WING FLOOR 1: HOLLOW PUNCHED EXTERIOR WALLS + FULL WALKABLE FURNISHED ROOMS! ---
    f1_z = z0 + 0.16
    # Floor finishes by room zone:
    _add_box(bm1, -21.2, -1.6, z0 + 0.09, 7.8, 4.8, 0.16, idx["tile_floor"])   # Lobby & Watch Office tile
    _add_box(bm1, -19.2, -6.2, z0 + 0.09, 11.6, 4.0, 0.16, idx["oak_floor"])   # Dining hardwood
    _add_box(bm1, -12.6, -6.2, z0 + 0.09, 4.2, 4.0, 0.16, idx["tile_floor"])   # Commercial Kitchen tile
    _add_box(bm1, -8.5, -3.7, z0 + 0.09, 11.2, 8.8, 0.16, idx["oak_floor"])    # Crew Dayroom oak
    _add_box(bm1, 0.0, -3.7, z0 + 0.09, 6.2, 8.8, 0.16, idx["gym_mat"])        # Fitness Weight Room rubber mat

    # Punched 1st-floor Brick Exterior Walls (real transparent openings so you SEE INSIDE from Chavez Blvd!)
    _add_punched_wall_y(
        bm1, sx0 + wt*0.5, sy0, sy1, z0 + 0.16, z0 + 4.04, wt,
        [(-7.55, -5.45), (-4.80, -2.70), (-2.05, 0.05)], z0 + 0.92, z0 + 3.40,
        idx["brick"], idx["drywall_warm"], idx["glass_clear"], idx["fascia_dark"], ext_is_neg_x=True, mat_sill=idx["concrete_base"]
    )
    _add_punched_wall_x(
        bm1, sy0 + wt*0.5, sx0, sx1, z0 + 0.16, z0 + 4.04, wt,
        [(-23.0, -21.0), (-18.5, -16.5), (-14.0, -12.0), (-9.5, -7.5), (-5.0, -3.0), (-0.8, 1.2)],
        z0 + 1.15, z0 + 3.20, idx["brick"], idx["glass_clear"], idx["fascia_dark"], mat_sill=idx["concrete_base"]
    )
    _add_punched_wall_y(
        bm1, sx1 - wt*0.5, sy0, sy1, z0 + 0.16, z0 + 4.04, wt,
        [(-7.0, -5.2), (-4.6, -2.8), (-2.2, -0.4)], z0 + 1.15, z0 + 3.20,
        idx["brick"], idx["drywall_warm"], idx["glass_clear"], idx["fascia_dark"], ext_is_neg_x=False, mat_sill=idx["concrete_base"]
    )
    # NW L-Notch Public Entry Wall (X in [-25.48, -17.69], Y = sy1) with glass storefront & red entry door!
    _add_punched_wall_x(
        bm1, sy1 - wt*0.5, sx0, nx0, z0 + 0.16, z0 + 4.04, wt,
        [(-24.2, -18.6)], z0 + 0.20, z0 + 3.45, idx["brick"], idx["glass_clear"], idx["fascia_dark"]
    )
    _add_box(bm1, -21.35, sy1 - wt*0.5, z0 + 1.32, 1.75, 0.14, 2.35, idx["engine_red"])
    _add_box(bm1, -21.35, sy1 - wt*0.5, z0 + 1.32, 1.44, 0.16, 2.10, idx["glass_clear"])
    # Entry Canopy
    _add_box(bm1, -21.5, sy1 + 1.15, z0 + 3.55, 6.4, 2.35, 0.18, idx["fascia_dark"])
    _add_box(bm1, -21.5, sy1 + 1.15, z0 + 3.60, 5.9, 1.90, 0.10, idx["glass_clear"])
    for cx_c in (-24.4, -18.6):
        _add_cylinder(bm1, cx_c, sy1 + 2.10, z0 + 1.75, 0.10, 3.50, segs=10, mat_idx=idx["fascia_dark"], smooth=True)
    _add_box(bm1, -21.5, sy1 + 1.15, z0 + 3.43, 3.2, 0.32, 0.06, idx["light_warm"])

    # Exterior perimeter belly band (HOLLOW on top so hiding Floor 2 reveals the FULL 1st-floor architectural floorplan!)
    _add_box(bm1, sx0 - 0.04, 0.5*(sy0+sy1), z0 + 4.04, 0.14, (sy1-sy0)+0.16, 0.14, idx["fascia_dark"])
    _add_box(bm1, sx1 + 0.04, 0.5*(sy0+sy1), z0 + 4.04, 0.14, (sy1-sy0)+0.16, 0.14, idx["fascia_dark"])
    _add_box(bm1, 0.5*(sx0+sx1), sy0 - 0.04, z0 + 4.04, (sx1-sx0)+0.16, 0.14, 0.14, idx["fascia_dark"])
    _add_box(bm1, 0.5*(sx0+nx0), sy1 + 0.04, z0 + 4.04, (nx0-sx0)+0.16, 0.14, 0.14, idx["fascia_dark"])
    _add_box(bm1, sx0 - 0.08, 0.5*(sy0+sy1), z0 + 4.22, 0.14, (sy1-sy0)-0.8, 0.18, idx["engine_red"])

    # --- 1ST FLOOR INTERIOR PARTITION WALLS (with open doorways!) ---
    pw_h = 3.72
    pw_z = f1_z + pw_h * 0.5
    # Partition 1: Watch Office / Lobby (X=-17.6, Y=-3.8..+0.6, doorway near Y=-3.4)
    _add_box(bm1, -17.6, -1.0, pw_z, 0.16, 3.4, pw_h, idx["drywall_warm"])
    # Partition 2: South Dining vs Watch Office (Y=-3.8, X=-25.0..-19.2, open archway east)
    _add_box(bm1, -22.2, -3.8, pw_z, 5.4, 0.16, pw_h, idx["drywall_warm"])
    # Partition 3: Kitchen/Dayroom divider (X=-10.6, Y=-8.0..-3.0)
    _add_box(bm1, -10.6, -5.5, pw_z, 0.16, 5.0, pw_h, idx["drywall_warm"])
    # Partition 4: Dayroom vs Fitness Gym (X=-3.2, Y=-8.0..-1.8, open doorway north)
    _add_box(bm1, -3.2, -5.1, pw_z, 0.16, 5.8, pw_h, idx["drywall_warm"])

    # --- 1ST FLOOR CUSTOM ROOM FURNITURE! ---
    # 1. Watch Office & Public Entry Lobby (NW corner)
    _add_desk_chair(bm1, -23.4, -2.0, f1_z, math.pi * 0.5, idx["oak_floor"], idx["fascia_dark"], idx["monitor_glow"])
    _add_box(bm1, -23.4, -1.35, f1_z + 1.02, 0.05, 0.55, 0.34, idx["monitor_glow"])  # 2nd CAD monitor!
    _add_box(bm1, -20.5, -3.65, f1_z + 1.8, 2.2, 0.06, 1.4, idx["monitor_glow"])     # Wall FMA 09 dispatch map!
    _add_box(bm1, -19.2, -0.4, f1_z + 0.55, 2.4, 0.65, 1.05, idx["oak_floor"])       # Reception counter
    _add_box(bm1, -24.4, -0.2, f1_z + 0.95, 0.75, 1.4, 1.85, idx["glass_clear"])     # Heritage trophy case

    # 2. Firehouse Dining Room & Commercial Stainless Kitchen (SW & S-Mid!)
    # Long 8-seat oak firehouse dining table!
    _add_box(bm1, -20.2, -6.1, f1_z + 0.78, 4.4, 1.25, 0.08, idx["oak_floor"])
    for lx_t in (-22.0, -18.4):
        _add_box(bm1, lx_t, -6.1, f1_z + 0.38, 0.12, 1.05, 0.74, idx["fascia_dark"])
    for cx_ch in (-21.8, -20.7, -19.6, -18.5):
        for cy_ch in (-5.15, -7.05):
            _add_box(bm1, cx_ch, cy_ch, f1_z + 0.44, 0.46, 0.46, 0.06, idx["oak_floor"])
            _add_box(bm1, cx_ch, cy_ch + (0.20 if cy_ch > -6.1 else -0.20), f1_z + 0.72, 0.44, 0.06, 0.52, idx["oak_floor"])
    # Commercial Stainless Steel Kitchen (range, exhaust hood, double fridge, island!)
    _add_box(bm1, -13.2, -7.65, f1_z + 0.48, 4.4, 0.82, 0.92, idx["chrome"])         # range & prep counter
    _add_box(bm1, -13.2, -7.60, f1_z + 2.25, 2.8, 0.95, 0.65, idx["chrome"])         # commercial exhaust hood!
    _add_box(bm1, -11.3, -5.6, f1_z + 1.05, 0.95, 1.65, 2.05, idx["chrome"])         # double commercial fridge
    _add_box(bm1, -13.6, -5.2, f1_z + 0.48, 2.6, 1.05, 0.92, idx["oak_floor"])       # kitchen prep island

    # 3. Crew Dayroom / Lounge (Central South Wing)
    _add_box(bm1, -7.0, -4.6, f1_z + 0.02, 4.4, 3.6, 0.03, idx["rug_red"])           # area rug
    _add_sofa(bm1, -7.2, -6.6, f1_z, 0.0, 3.4, idx["sofa_leather"], idx["oak_floor"])
    _add_sofa(bm1, -9.2, -4.6, f1_z, -math.pi * 0.5, 2.6, idx["sofa_leather"], idx["oak_floor"])
    _add_box(bm1, -7.0, -4.8, f1_z + 0.25, 1.5, 0.85, 0.42, idx["oak_floor"])        # coffee table
    _add_box(bm1, -7.0, -1.6, f1_z + 1.55, 2.2, 0.12, 1.25, idx["fascia_dark"])      # 75" flatscreen TV
    _add_box(bm1, -7.0, -1.67, f1_z + 1.55, 2.05, 0.04, 1.12, idx["monitor_glow"])
    _add_box(bm1, -7.0, -1.3, f1_z + 0.42, 2.8, 0.55, 0.78, idx["oak_floor"])        # media credenza

    # 4. Firefighter Fitness / Weight Room (East South Wing)
    # Power Squat Rack + barbell
    for rx in (-1.9, -0.7):
        for ry in (-7.2, -6.0):
            _add_box(bm1, rx, ry, f1_z + 1.15, 0.09, 0.09, 2.25, idx["fascia_dark"])
    _add_box(bm1, -1.3, -6.6, f1_z + 1.45, 2.2, 0.05, 0.05, idx["chrome"])
    _add_cylinder(bm1, -2.25, -6.6, f1_z + 1.45, 0.24, 0.12, segs=12, mat_idx=idx["engine_red"], axis="X")
    _add_cylinder(bm1, -0.35, -6.6, f1_z + 1.45, 0.24, 0.12, segs=12, mat_idx=idx["engine_red"], axis="X")
    # Weight bench + 2 Treadmills!
    _add_box(bm1, -1.3, -6.6, f1_z + 0.45, 0.42, 1.45, 0.12, idx["sofa_leather"])
    for ty in (-3.6, -5.0):
        _add_box(bm1, 1.3, ty, f1_z + 0.14, 1.95, 0.85, 0.20, idx["fascia_dark"])
        _add_box(bm1, 2.15, ty, f1_z + 0.72, 0.18, 0.82, 1.15, idx["fascia_dark"])
    # Interior Staircase climbing from Floor 1 up to Floor 2 (X=+0.2..+2.8, Y=-0.4..+0.6)
    for st_i in range(14):
        sx_s = -0.4 + st_i * 0.24
        sz_s = f1_z + 0.14 + st_i * 0.275
        _add_box(bm1, sx_s, -0.2, sz_s, 0.28, 1.25, 0.08, idx["oak_floor"])

    bmesh.ops.recalc_face_normals(bm1, faces=bm1.faces)
    m_f1 = bpy.data.meshes.new("Portland_Fire_Station_9_Floor1_Mesh")
    bm1.to_mesh(m_f1)
    bm1.free()
    for mk in mat_list:
        m_f1.materials.append(mats[mk])
    obj_f1 = bpy.data.objects.new("Portland_Fire_Station_9_Floor1_and_Bay", m_f1)
    collection.objects.link(obj_f1)

    # =========================================================================
    # OBJECT 2: STATION 9 FLOOR 2 — SEPARATE TOGGLEABLE CREW QUARTERS!
    # =========================================================================
    bm2 = bmesh.new()
    f2_z = z0 + 4.18
    f2_top = z0 + 7.75
    # 2nd floor structural slab (cut back around east stair/fire pole!)
    _add_box(bm2, -12.2, -3.75, z0 + 4.08, 26.2, 8.9, 0.20, idx["oak_floor"])
    _add_box(bm2, 1.9, -5.2, z0 + 4.08, 2.5, 6.0, 0.20, idx["oak_floor"])

    # Punched 2nd-floor Exterior Walls (clear windows + brick corner piers + metal sunshades!)
    _add_punched_wall_y(
        bm2, sx0 + wt*0.5, sy0, sy1, z0 + 4.05, f2_top, wt,
        [(-7.55, -5.45), (-4.80, -2.70), (-2.05, 0.05)], z0 + 4.82, z0 + 6.68,
        idx["stucco_warm"], idx["drywall_warm"], idx["glass_clear"], idx["fascia_dark"],
        ext_is_neg_x=True, add_sunshade_mat=idx["metal_panel"]
    )
    _add_punched_wall_x(
        bm2, sy0 + wt*0.5, sx0, sx1, z0 + 4.05, f2_top, wt,
        [(-23.0, -21.0), (-18.5, -16.5), (-14.0, -12.0), (-9.5, -7.5), (-5.0, -3.0), (-0.8, 1.2)],
        z0 + 4.85, z0 + 6.65, idx["stucco_warm"], idx["glass_clear"], idx["fascia_dark"]
    )
    _add_punched_wall_y(
        bm2, sx1 - wt*0.5, sy0, sy1, z0 + 4.05, f2_top, wt,
        [(-7.0, -5.2), (-4.6, -2.8), (-2.2, -0.4)], z0 + 4.85, z0 + 6.65,
        idx["stucco_warm"], idx["drywall_warm"], idx["glass_clear"], idx["fascia_dark"], ext_is_neg_x=False
    )
    # North wall of Floor 2 (overlooking apron on NW, bay hall on east)
    _add_punched_wall_x(
        bm2, sy1 - wt*0.5, sx0, nx0, z0 + 4.05, f2_top, wt,
        [(-23.8, -18.8)], z0 + 4.85, z0 + 6.65, idx["stucco_warm"], idx["glass_clear"], idx["fascia_dark"]
    )
    _add_box(bm2, 0.5*(nx0+sx1), sy1 - wt*0.5, 0.5*(z0+4.05+f2_top), sx1 - nx0, wt, f2_top - (z0+4.05), idx["drywall_warm"])
    # Brick corner piers rising through Floor 2
    for cx_p in (sx0 + 0.42, sx1 - 0.42):
        for cy_p in (sy0 + 0.42, sy1 - 0.42):
            _add_box(bm2, cx_p, cy_p, 0.5*(z0+4.05+f2_top), 0.92, 0.92, f2_top-(z0+4.05), idx["brick"])
    # Signage backing plaque on West facade
    _add_box(bm2, sx0 - 0.10, -3.75, z0 + 7.25, 0.12, 6.4, 0.72, idx["fascia_dark"])

    # --- 2ND FLOOR INTERIOR CORRIDOR, 6 FIREFIGHTER BUNK DORMS, CAPTAIN'S SUITE & TRAINING ROOM! ---
    p2h = 3.05
    p2z = f2_z + p2h * 0.5
    # Central corridor walls (Y = -4.5 and Y = -2.7, X = -19.2 to -3.0)
    _add_box(bm2, -11.1, -4.5, p2z, 16.2, 0.14, p2h, idx["drywall_warm"])
    _add_box(bm2, -11.1, -2.7, p2z, 16.2, 0.14, p2h, idx["drywall_warm"])
    # Cross walls separating Captain's Suite & 6 Individual Bunk Dorms!
    _add_box(bm2, -19.2, -3.7, p2z, 0.14, 8.6, p2h, idx["drywall_warm"])  # Captain's suite east wall
    for bx in (-14.2, -9.2, -4.0):
        _add_box(bm2, bx, -6.3, p2z, 0.14, 3.6, p2h, idx["drywall_warm"])  # South dorm dividers
        _add_box(bm2, bx, -0.9, p2z, 0.14, 3.6, p2h, idx["drywall_warm"])  # North dorm dividers

    # Captain's Quarters & Officer Office (West front overlooking Chavez Blvd!)
    _add_box(bm2, -22.2, -6.0, f2_z + 0.02, 3.2, 2.4, 0.03, idx["rug_red"])
    _add_bed(bm2, -22.2, -6.1, f2_z, 0.0, idx["oak_floor"], idx["sign_white"], idx["engine_red"])
    _add_desk_chair(bm2, -22.8, -1.6, f2_z, math.pi * 0.5, idx["oak_floor"], idx["fascia_dark"], idx["monitor_glow"])
    _add_box(bm2, -20.2, -1.2, f2_z + 1.05, 0.65, 1.5, 2.0, idx["oak_floor"])  # wardrobe

    # 6 Furnished Firefighter Bunk Dorm Rooms (3 South + 3 North! Positioned clearly toward room centers!)
    for d_cx in (-16.7, -11.7, -6.6):
        # South Bunk Dorm
        _add_box(bm2, d_cx - 0.6, -6.1, f2_z + 0.02, 2.6, 1.8, 0.03, idx["rug_red"])
        _add_bed(bm2, d_cx - 0.6, -6.1, f2_z, 0.0, idx["oak_floor"], idx["sign_white"], idx["bed_navy"])
        _add_desk_chair(bm2, d_cx + 1.2, -6.6, f2_z, math.pi, idx["oak_floor"], idx["fascia_dark"], idx["monitor_glow"])
        _add_box(bm2, d_cx + 1.6, -5.0, f2_z + 1.0, 0.60, 0.90, 1.95, idx["oak_floor"])
        # North Bunk Dorm
        _add_box(bm2, d_cx - 0.6, -1.1, f2_z + 0.02, 2.6, 1.8, 0.03, idx["rug_red"])
        _add_bed(bm2, d_cx - 0.6, -1.1, f2_z, 0.0, idx["oak_floor"], idx["sign_white"], idx["bed_navy"])
        _add_desk_chair(bm2, d_cx + 1.2, -0.7, f2_z, 0.0, idx["oak_floor"], idx["fascia_dark"], idx["monitor_glow"])
        _add_box(bm2, d_cx + 1.6, -2.2, f2_z + 1.0, 0.60, 0.90, 1.95, idx["oak_floor"])

    # East Training & Strategy Room + Fire Pole Landing Safety Railing!
    _add_box(bm2, -0.5, -5.4, f2_z + 0.76, 3.8, 1.4, 0.08, idx["oak_floor"])  # conference table
    for tx_c in (-1.9, -0.5, 0.9):
        for ty_c in (-4.4, -6.4):
            _add_box(bm2, tx_c, ty_c, f2_z + 0.44, 0.46, 0.46, 0.06, idx["fascia_dark"])
    _add_box(bm2, 2.75, -5.4, f2_z + 1.65, 0.06, 2.8, 1.25, idx["sign_white"])  # whiteboard
    # Safety-yellow guardrails around east staircase/pole landing
    _add_box(bm2, 1.0, -1.2, f2_z + 0.55, 3.2, 0.08, 1.05, idx["bollard_yellow"])

    bmesh.ops.recalc_face_normals(bm2, faces=bm2.faces)
    m_f2 = bpy.data.meshes.new("Portland_Fire_Station_9_Floor2_Mesh")
    bm2.to_mesh(m_f2)
    bm2.free()
    for mk in mat_list:
        m_f2.materials.append(mats[mk])
    obj_f2 = bpy.data.objects.new("Portland_Fire_Station_9_Floor2", m_f2)
    collection.objects.link(obj_f2)

    # =========================================================================
    # OBJECT 3: REMOVABLE STANDING-SEAM ROOFS + CLERESTORY + HVAC + RADIO MAST!
    # =========================================================================
    bm_r = bmesh.new()
    _add_prism_gable_ew(bm_r, nx0, nx1, ny0, ny1, z0 + 6.95, z0 + 8.35, 0.50, idx["roof_membrane"], idx["fascia_dark"], idx["metal_panel"], True)
    _add_prism_gable_ew(bm_r, sx0, sx1, sy0, sy1, z0 + 7.75, z0 + 9.45, 0.55, idx["roof_membrane"], idx["fascia_dark"], idx["stucco_warm"], True)
    _add_box(bm_r, -6.5, 5.2, z0 + 8.13, 1.25, 1.05, 0.58, idx["chrome"])
    _add_box(bm_r, -1.5, 10.6, z0 + 8.05, 1.05, 0.92, 0.48, idx["chrome"])
    _add_cylinder(bm_r, -12.0, 9.5, z0 + 8.20, 0.26, 0.85, segs=10, mat_idx=idx["chrome"])
    # Clerestory spine, HVAC screen & PF&R disaster radio mast
    _add_box(bm_r, -19.2, -0.1, z0 + 8.55, 4.6, 2.1, 1.95, idx["metal_panel"])
    _add_box(bm_r, -19.2, -0.1, z0 + 9.56, 4.8, 2.3, 0.16, idx["roof_membrane"])
    _add_box(bm_r, -19.2, 0.96, z0 + 8.85, 3.8, 0.12, 0.80, idx["glass_clear"])
    _add_box(bm_r, -1.8, 1.35, z0 + 8.45, 7.6, 1.85, 1.45, idx["metal_panel"])
    _add_box(bm_r, -1.8, 1.35, z0 + 9.20, 7.7, 1.95, 0.12, idx["fascia_dark"])
    _add_box(bm_r, -3.5, 1.35, z0 + 9.55, 1.8, 1.25, 0.65, idx["chrome"])
    _add_box(bm_r, 0.5, 1.35, z0 + 9.45, 1.5, 1.15, 0.52, idx["chrome"])
    _add_cylinder(bm_r, 2.2, 0.2, z0 + 11.4, 0.06, 4.2, segs=8, mat_idx=idx["chrome"])
    _add_box(bm_r, 2.2, 0.2, z0 + 13.0, 0.9, 0.06, 0.06, idx["chrome"])
    _add_box(bm_r, 2.2, 0.2, z0 + 12.4, 0.06, 0.9, 0.06, idx["chrome"])
    # Bay header plaque (stays on Floor1/bay so visible even when roof removed? Put on bm1? Let's put on bm1 too? Actually keep bay sign on bm1!)

    bmesh.ops.recalc_face_normals(bm_r, faces=bm_r.faces)
    m_rf = bpy.data.meshes.new("Portland_Fire_Station_9_Roof_Mesh")
    bm_r.to_mesh(m_rf)
    bm_r.free()
    for mk in mat_list:
        m_rf.materials.append(mats[mk])
    obj_roof = bpy.data.objects.new("Portland_Fire_Station_9_Roof_Removable", m_rf)
    collection.objects.link(obj_roof)

    # =========================================================================
    # OBJECT 4: SITE, APRON, CHAVEZ BLVD, SIGNAL GANTRY, TRIMET #75 SHELTER & TREES
    # =========================================================================
    bms = bmesh.new()
    # Bay sign plaque
    _add_box(bms, nx0 - 0.10, 7.42, z0 + 6.48, 0.12, 4.6, 0.62, idx["engine_red"])

    curb_e = chavez_x_center + 7.0
    curb_w = chavez_x_center - 7.0

    # Front concrete apron + scored expansion joints
    _add_box(bms, 0.5*(curb_e + nx0), 0.5*(ny0 + ny1 + 1.0), z0 + 0.04, (nx0 - curb_e) + 0.2, (ny1 - ny0) + 1.2, 0.14, idx["apron_concrete"])
    for jy in (3.0, 6.5, 10.0, 13.5):
        _add_box(bms, 0.5*(curb_e + nx0), jy, z0 + 0.115, (nx0 - curb_e) - 0.4, 0.04, 0.01, idx["asphalt_dark"])
    for jx in (-26.0, -23.0, -20.0):
        _add_box(bms, jx, 7.5, z0 + 0.115, 0.04, 13.5, 0.01, idx["asphalt_dark"])

    # Sidewalks & ADA ramps
    _add_box(bms, 0.5*(curb_e + sx0), 2.5, z0 + 0.06, max(2.8, sx0 - curb_e), 86.0, 0.14, idx["apron_concrete"])
    _add_box(bms, curb_w - 1.4, 2.5, z0 + 0.06, 2.8, 86.0, 0.14, idx["apron_concrete"])
    _add_box(bms, curb_e + 0.45, -0.8, z0 + 0.135, 0.65, 2.0, 0.02, idx["bollard_yellow"])
    _add_box(bms, curb_w - 0.45, -0.8, z0 + 0.135, 0.65, 2.0, 0.02, idx["bollard_yellow"])

    # Rear drive-through apron & crew parking yard
    _add_box(bms, 9.8, 3.2, z0 + 0.03, 13.4, 23.8, 0.14, idx["asphalt_dark"])
    _add_box(bms, 5.6, 7.4, z0 + 0.05, 4.6, 13.0, 0.14, idx["apron_concrete"])
    for sy_st in (-6.5, -3.8, -1.1, 1.6):
        _add_box(bms, 13.6, sy_st, z0 + 0.11, 4.8, 0.12, 0.02, idx["paint_white"])
    _add_box(bms, -8.0, 16.0, z0 + 0.04, 38.0, 3.8, 0.12, idx["apron_concrete"])
    _add_box(bms, -11.5, -10.8, z0 + 0.03, 30.0, 4.6, 0.12, idx["grass"])
    _add_box(bms, -26.2, -3.8, z0 + 0.30, 1.1, 8.8, 0.56, idx["brick"])
    _add_box(bms, -26.2, -3.8, z0 + 0.56, 0.85, 8.4, 0.12, idx["grass"])

    # SE CESAR E CHAVEZ BLVD 4-lane roadway + KEEP CLEAR box + crosswalk
    road_z = z0 + 0.02
    _add_box(bms, chavez_x_center, 2.5, road_z - 0.04, 14.0, 86.0, 0.16, idx["asphalt_dark"])
    _add_box(bms, chavez_x_center - 0.16, 2.5, road_z + 0.05, 0.12, 86.0, 0.02, idx["paint_yellow"])
    _add_box(bms, chavez_x_center + 0.16, 2.5, road_z + 0.05, 0.12, 86.0, 0.02, idx["paint_yellow"])
    for lx_off in (-3.5, 3.5):
        for ly in range(-36, 44, 7):
            if lx_off > 0 and (-2.5 <= ly <= 15.0):
                continue
            _add_box(bms, chavez_x_center + lx_off, ly, road_z + 0.05, 0.12, 3.0, 0.02, idx["paint_white"])

    kx0, kx1 = chavez_x_center + 0.45, curb_e - 0.35
    ky0, ky1 = 1.6, 13.4
    kmx, kmy = 0.5*(kx0+kx1), 0.5*(ky0+ky1)
    kw, kh = kx1 - kx0, ky1 - ky0
    _add_box(bms, kmx, ky0, road_z + 0.055, kw, 0.24, 0.02, idx["paint_white"])
    _add_box(bms, kmx, ky1, road_z + 0.055, kw, 0.24, 0.02, idx["paint_white"])
    _add_box(bms, kx0, kmy, road_z + 0.055, 0.24, kh, 0.02, idx["paint_white"])
    _add_box(bms, kx1, kmy, road_z + 0.055, 0.24, kh, 0.02, idx["paint_white"])
    diag_len = math.hypot(kw - 0.3, kh - 0.3)
    diag_ang = math.atan2(kh - 0.3, kw - 0.3)
    _add_box(bms, kmx, kmy, road_z + 0.055, diag_len, 0.22, 0.02, idx["paint_white"], rot_z=diag_ang)
    _add_box(bms, kmx, kmy, road_z + 0.055, diag_len, 0.22, 0.02, idx["paint_white"], rot_z=-diag_ang)
    for cw_x in [chavez_x_center - 5.6 + i * 1.4 for i in range(9)]:
        _add_box(bms, cw_x, -0.8, road_z + 0.055, 0.65, 2.6, 0.02, idx["paint_white"])

    # Overhead Emergency Traffic Preemption Signal Gantry (at Y = +17.8m)
    gy = 17.8
    _add_cylinder(bms, curb_e + 0.65, gy, z0 + 3.7, 0.18, 7.4, segs=12, mat_idx=idx["fascia_dark"], r2=0.14, smooth=True)
    _add_cylinder(bms, curb_e - 4.4, gy, z0 + 6.95, 0.11, 10.2, segs=10, mat_idx=idx["fascia_dark"], axis="X", r2=0.09, smooth=True)
    for sig_x in (chavez_x_center + 1.8, chavez_x_center + 5.1):
        _add_box(bms, sig_x, gy, z0 + 6.35, 0.42, 0.36, 1.15, idx["bollard_yellow"])
        _add_cylinder(bms, sig_x, gy - 0.19, z0 + 6.68, 0.13, 0.06, segs=10, mat_idx=idx["beacon_red"], axis="Y")
        _add_cylinder(bms, sig_x, gy + 0.19, z0 + 6.68, 0.13, 0.06, segs=10, mat_idx=idx["beacon_red"], axis="Y")
        _add_cylinder(bms, sig_x, gy - 0.19, z0 + 6.35, 0.13, 0.06, segs=10, mat_idx=idx["beacon_amber"], axis="Y")
        _add_cylinder(bms, sig_x, gy + 0.19, z0 + 6.35, 0.13, 0.06, segs=10, mat_idx=idx["beacon_amber"], axis="Y")
    _add_box(bms, chavez_x_center + 3.45, gy, z0 + 6.98, 2.2, 0.10, 0.65, idx["bollard_yellow"])

    # Classic Portland TriMet Route 75 Bus Stop Shelter on east curb south of Station 9!
    bsx, bsy = curb_e + 1.45, -13.5
    _add_box(bms, bsx, bsy, z0 + 2.50, 1.75, 3.4, 0.12, idx["fascia_dark"])       # canopy roof
    _add_box(bms, bsx + 0.72, bsy, z0 + 1.32, 0.06, 3.1, 2.25, idx["glass_clear"]) # back glass wall
    for px_s in (bsx - 0.70, bsx + 0.72):
        for py_s in (bsy - 1.55, bsy + 1.55):
            _add_box(bms, px_s, py_s, z0 + 1.30, 0.09, 0.09, 2.40, idx["fascia_dark"])
    _add_box(bms, bsx + 0.35, bsy, z0 + 0.54, 0.55, 2.4, 0.08, idx["oak_floor"])   # wood bench
    # TriMet Blue & White Bus Stop Pole
    _add_cylinder(bms, curb_e + 0.55, bsy + 2.2, z0 + 1.45, 0.04, 2.8, segs=8, mat_idx=idx["chrome"])
    _add_box(bms, curb_e + 0.55, bsy + 2.2, z0 + 2.55, 0.08, 0.55, 0.62, idx["trimet_blue"])

    # Streetlight, Flagpole & Curb Hydrant
    sly = -18.5
    _add_cylinder(bms, curb_e + 0.55, sly, z0 + 4.2, 0.11, 8.4, segs=10, mat_idx=idx["fascia_dark"], smooth=True)
    _add_box(bms, curb_e - 1.2, sly, z0 + 8.35, 3.4, 0.16, 0.16, idx["fascia_dark"])
    _add_box(bms, curb_e - 2.6, sly, z0 + 8.22, 0.75, 0.32, 0.14, idx["light_warm"])

    fp_x, fp_y = -26.2, 2.15
    _add_cylinder(bms, fp_x, fp_y, z0 + 0.25, 0.35, 0.50, segs=14, mat_idx=idx["concrete_base"], smooth=True)
    _add_cylinder(bms, fp_x, fp_y, z0 + 5.2, 0.065, 10.0, segs=10, mat_idx=idx["chrome"], smooth=True)
    _add_box(bms, fp_x + 0.78, fp_y, z0 + 9.45, 1.50, 0.05, 0.92, idx["engine_red"])

    hx, hy = curb_e + 0.65, -9.2
    _add_cylinder(bms, hx, hy, z0 + 0.48, 0.16, 0.85, segs=12, mat_idx=idx["bollard_yellow"], smooth=True)
    _add_cylinder(bms, hx, hy, z0 + 0.92, 0.19, 0.14, segs=12, mat_idx=idx["engine_red"], smooth=True)
    _add_cylinder(bms, hx, hy, z0 + 0.65, 0.08, 0.48, segs=8, mat_idx=idx["chrome"], axis="Y")
    _add_cylinder(bms, hx - 0.14, hy, z0 + 0.55, 0.10, 0.18, segs=8, mat_idx=idx["chrome"], axis="X")

    # Mature Site Trees
    site_trees = [
        (-27.8, -11.8, 2.8, 3.0, 5.0, True),
        (-21.5, -13.2, 3.0, 3.4, 5.6, True),
        (2.5, -12.8, 3.4, 4.4, 7.2, True),
        (10.5, -12.5, 3.5, 4.8, 7.6, True),
        (8.8, 15.6, 3.0, 3.6, 6.2, True),
        (-7.5, 16.2, 2.2, 2.6, 4.2, True),
        (-48.5, 29.5, 3.6, 5.0, 8.2, True),
        (-47.5, -6.5, 3.2, 4.2, 6.8, True),
        (20.5, 11.5, 4.0, 4.8, 14.5, False),
        (22.5, 2.0, 4.2, 5.2, 16.0, False),
        (19.5, -7.0, 3.8, 4.4, 13.5, False),
        (26.0, -3.5, 4.5, 5.0, 15.5, False),
    ]
    for tx, ty, th, cr, ch, is_broad in site_trees:
        tz = dem.sample(tx, ty, use_local=True)
        _add_cone_tree(bms, tx, ty, tz - 0.1, th, cr, ch, idx["trunk"], idx["foliage_mid"] if is_broad else idx["foliage_dark"], broadleaf=is_broad)

    bmesh.ops.recalc_face_normals(bms, faces=bms.faces)
    m_site = bpy.data.meshes.new("Station9_Site_Streetscape_Mesh")
    bms.to_mesh(m_site)
    bms.free()
    for mk in mat_list:
        m_site.materials.append(mats[mk])
    obj_site = bpy.data.objects.new("Station9_Site_and_Streetscape", m_site)
    collection.objects.link(obj_site)

    # 3D Signage
    west_rot = (math.pi / 2.0, 0.0, -math.pi / 2.0)
    sign_f2 = _add_3d_text(collection, "Sign_PFR_West", "PORTLAND FIRE & RESCUE", (sx0 - 0.18, -3.75, z0 + 7.26), west_rot, 0.40, 0.04, mats["chrome"])
    _add_3d_text(collection, "Sign_Station9_Bay", "STATION 9", (nx0 - 0.18, 7.42, z0 + 6.46), west_rot, 0.48, 0.05, mats["sign_white"])
    _add_3d_text(collection, "Sign_Address_1706", "1706", (sx0 - 0.14, 0.10, z0 + 3.72), west_rot, 0.34, 0.03, mats["chrome"])

    # Apparatus
    _build_fire_engine(collection, "Apparatus_Engine_9", -21.2, 4.55, z0 + 0.11, 0.0, mats)
    _build_command_vehicle(collection, "Apparatus_Mobile_Command_9", -11.2, 10.30, z0 + 0.16, 0.0, mats)

    # REAL INTERIOR ROOM & BAY CYCLES AREA LIGHTS (so interior rooms glow warmly THROUGH clear glass!)
    room_lights = []
    def add_area_light(lname, loc, energy, color, sx, sy, rot=(0.0, 0.0, 0.0)):
        ld = bpy.data.lights.new(lname, type="AREA")
        ld.shape = "RECTANGLE"
        ld.size = sx
        ld.size_y = sy
        ld.energy = energy
        ld.color = color
        lo = bpy.data.objects.new(lname, ld)
        lo.location = loc
        lo.rotation_euler = rot
        collection.objects.link(lo)
        room_lights.append(lo)
        return lo

    # Apparatus bay high-bay lights
    add_area_light("Light_Bay1_Front", (-14.0, 4.55, z0 + 5.5), 1400.0, (1.0, 0.89, 0.72), 3.6, 2.2)
    add_area_light("Light_Bay1_Rear", (-5.5, 4.55, z0 + 5.5), 1200.0, (1.0, 0.89, 0.72), 3.6, 2.2)
    add_area_light("Light_Bay2_Front", (-12.5, 10.30, z0 + 5.5), 1000.0, (1.0, 0.89, 0.72), 3.6, 2.2)
    add_area_light("Light_Entry_Canopy", (-21.5, 2.0, z0 + 3.35), 450.0, (1.0, 0.86, 0.65), 2.8, 1.0)
    # 1st & 2nd floor furnished interior room lights (illuminates real furniture visible through windows!)
    l_f1_rooms = [
        add_area_light("Light_F1_Watch_Dining", (-21.2, -4.5, z0 + 3.72), 650.0, (1.0, 0.86, 0.64), 4.5, 3.0),
        add_area_light("Light_F1_Dayroom_Kitchen", (-10.0, -4.5, z0 + 3.72), 650.0, (1.0, 0.86, 0.64), 5.0, 3.0),
        add_area_light("Light_F1_Gym", (0.2, -4.5, z0 + 3.72), 500.0, (0.98, 0.94, 0.86), 3.5, 3.0),
    ]
    l_f2_rooms = [
        add_area_light("Light_F2_Captain", (-22.0, -3.7, z0 + 7.42), 550.0, (1.0, 0.84, 0.60), 3.5, 3.5),
        add_area_light("Light_F2_Bunks", (-11.5, -3.7, z0 + 7.42), 600.0, (1.0, 0.84, 0.60), 6.0, 3.0),
        add_area_light("Light_F2_Training", (-0.5, -5.0, z0 + 7.42), 500.0, (1.0, 0.88, 0.70), 3.5, 2.8),
    ]
    l_red = add_area_light("Light_Engine9_StrobeGlow", (-25.2, 4.55, z0 + 3.3), 140.0, (1.0, 0.08, 0.05), 1.8, 0.6)
    l_head = add_area_light("Light_Engine9_Headlights", (-26.6, 4.55, z0 + 1.12), 75.0, (0.95, 0.97, 1.0), 1.4, 0.28, rot=(0.0, math.radians(-62.0), 0.0))
    l_st = add_area_light("Light_Streetlamp_Chavez", (curb_e - 2.6, -18.5, z0 + 7.9), 400.0, (1.0, 0.84, 0.60), 1.0, 1.0)

    # Detailed Furnished Neighbors (Cesar Apartments + 1722 Craftsman!)
    nbr_in_obj, nbr_roof_obj = _build_detailed_neighbors_with_interiors(collection, dem, z0, mats)

    return {
        "z0": z0,
        "floor1": obj_f1,
        "floor2": obj_f2,
        "sign_f2": sign_f2,
        "roof": obj_roof,
        "site": obj_site,
        "nbr_interiors": nbr_in_obj,
        "nbr_roofs": nbr_roof_obj,
        "mats": mats,
        "twilight_ctrl": {
            "beacon_red_mat": mats["beacon_red"],
            "headlight_mat": mats["headlight_white"],
            "strobe_light": l_red,
            "headlight_lamp": l_head,
            "street_light": l_st,
            "f1_lights": l_f1_rooms,
            "f2_lights": l_f2_rooms,
        },
    }
