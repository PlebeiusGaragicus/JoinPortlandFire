#!/usr/bin/env python3
"""
V6 OFFICIAL PORTLANDMAPS PBOT 1:1 ROAD MARKINGS, BIKE LANES, ROSE LANE BUS LANES,
CURBS, CORNERS, ISLANDS, BIOSWALES & 3D GRASS VERGE BUILDER (Runs inside Blender 5.3!)

Builds directly from official City of Portland GIS layers downloaded into `data/`:
  1. pbot_road_markings_v6.glb — 1,571 PBOT Line Markings (DSY4 double yellow, SSY4, DSKY4,
     SKW4 dashed white, SSW8 8" bike lane stripes, CWC continental zebra crosswalks, CWP, SBS stop bars),
     54 PBOT Area Markings (BBSG/BLSG/BLDG emerald green bike boxes/lanes, LNRED/LNREDBR red Rose Lane
     bus-only lanes, yellow/white hatched medians), 1,885 PBOT Symbols (turn arrows, bike/sharrow stencils,
     speed cushions, ADA domes), 30 PBOT Words ("ONLY", "BUS"), & 603 Existing Bikeways!
  2. pbot_sidewalks_v4.glb — 3,327 official PBOT Curbs & Gutters, 1,388 Improved Street Corners,
     64 Concrete Pedestrian Islands, 95 Landscaped Rain-Garden Bioswales (dark Oregon mulch + greenery),
     607+ Sidewalks + 316 ADA Curb Ramps + lush grass planting-strip verges!
  3. Returns exact GPS MultiMesh instance tables for:
     - Official PBOT STOP / SPEED 20 / PED-BIKE / GREEN STREET-NAME signs (with true compass Rotation!)
     - Official TriMet Bus Stop Poles, Official PBOT Staple Bike Racks, Official Traffic Signal Gantries
     - ~5,500 Lush 3D PNW Grass Tufts along curbs, planting strips, bioswales & residential yards!
"""

import json
import math
import random
import time
from pathlib import Path

import bpy
import bmesh
from mathutils import Matrix

from geo_utils import clean_ring_xy, ear_clip_triangulate, make_material

CHAVEZ_X = -36.03


def _in_st9_hero_road_pad(x: float, y: float) -> bool:
    """Immediate Station 9 hand-detailed flat crosswalk/KEEP-CLEAR/apron zone (avoid double-striping!)."""
    return (-44.5 <= x <= 18.5) and (-16.5 <= y <= 17.5)


def _add_ribbon(bm, pts, width: float, z_off: float, dem, mat_idx: int, dashed=False, dash_len=3.0, gap_len=5.0, max_r=820.0, skip_hero=True):
    """Extrude a crisp flat thermoplastic paint ribbon along polyline pts cleanly above road asphalt."""
    hw = width * 0.5
    accum = 0.0
    for i in range(len(pts) - 1):
        x0, y0 = pts[i]; x1, y1 = pts[i + 1]
        dx, dy = x1 - x0, y1 - y0
        seg = math.hypot(dx, dy)
        if seg < 0.15:
            continue
        nx, ny = -dy / seg * hw, dx / seg * hw
        n_sub = max(1, int(math.ceil(seg / 3.0)))
        sub_l = seg / float(n_sub)
        for si in range(n_sub):
            ta, tb = si / float(n_sub), (si + 1) / float(n_sub)
            ax, ay = x0 + dx * ta, y0 + dy * ta
            bx, by = x0 + dx * tb, y0 + dy * tb
            mx, my = 0.5 * (ax + bx), 0.5 * (ay + by)
            if math.hypot(mx, my) > max_r:
                accum += sub_l
                continue
            if skip_hero and _in_st9_hero_road_pad(mx, my):
                accum += sub_l
                continue
            if dashed:
                phase = accum % (dash_len + gap_len)
                if phase > dash_len:
                    accum += sub_l
                    continue
            accum += sub_l
            za = dem.sample(ax, ay) + z_off
            zb = dem.sample(bx, by) + z_off
            try:
                bm.faces.new((
                    bm.verts.new((ax - nx, ay - ny, za)),
                    bm.verts.new((ax + nx, ay + ny, za)),
                    bm.verts.new((bx + nx, by + ny, zb)),
                    bm.verts.new((bx - nx, by - ny, zb)),
                )).material_index = mat_idx
            except ValueError:
                pass


def _add_offset_pts(pts, offset: float):
    out = []
    n = len(pts)
    for i in range(n):
        if i == 0:
            dx, dy = pts[1][0] - pts[0][0], pts[1][1] - pts[0][1]
        elif i == n - 1:
            dx, dy = pts[n - 1][0] - pts[n - 2][0], pts[n - 1][1] - pts[n - 2][1]
        else:
            dx, dy = pts[i + 1][0] - pts[i - 1][0], pts[i + 1][1] - pts[i - 1][1]
        l = max(math.hypot(dx, dy), 1e-4)
        out.append((pts[i][0] - dy / l * offset, pts[i][1] + dx / l * offset))
    return out


def _add_zebra_crosswalk(bm, pts, dem, z_off: float, mat_idx: int, bar_len=2.6, bar_w=0.55, pitch=1.25):
    """Build crisp high-visibility Portland Continental (CWC) zebra crosswalk bars along official PBOT line!"""
    for i in range(len(pts) - 1):
        x0, y0 = pts[i]; x1, y1 = pts[i + 1]
        dx, dy = x1 - x0, y1 - y0
        seg = math.hypot(dx, dy)
        if seg < 1.0:
            continue
        tx, ty = dx / seg, dy / seg
        nx, ny = -ty, tx
        n_bars = max(2, int(seg / pitch))
        for bi in range(n_bars):
            dist = (bi + 0.5) * (seg / n_bars)
            cx, cy = x0 + tx * dist, y0 + ty * dist
            if math.hypot(cx, cy) > 820.0 or _in_st9_hero_road_pad(cx, cy):
                continue
            zc = dem.sample(cx, cy) + z_off
            hl, hw = bar_len * 0.5, bar_w * 0.5
            try:
                bm.faces.new((
                    bm.verts.new((cx - tx * hw - nx * hl, cy - ty * hw - ny * hl, zc)),
                    bm.verts.new((cx + tx * hw - nx * hl, cy + ty * hw - ny * hl, zc)),
                    bm.verts.new((cx + tx * hw + nx * hl, cy + ty * hw + ny * hl, zc)),
                    bm.verts.new((cx - tx * hw + nx * hl, cy - ty * hw + ny * hl, zc)),
                )).material_index = mat_idx
            except ValueError:
                pass


def build_pbot_road_markings_glb(data_dir: Path, tex_dir: Path, out_glb: Path, dem, proj):
    print("\n=== V6-A. Building 1:1 Official PortlandMaps PBOT Road Markings (Lanes, Green Bike Lanes, Red Bus Lanes, Crosswalks, Arrows!) ===", flush=True)
    t0 = time.time()
    bpy.ops.wm.read_factory_settings(use_empty=True)

    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    # Material slots:
    #   0: Thermoplastic White Paint   1: Thermoplastic Yellow Paint   2: Official PBOT Bike Green
    #   3: Official Rose Lane Bus Red  4: ADA Truncated Yellow         5: PBOT Textured Stencil Atlas (RGBA!)
    Z_PAINT = 0.125
    Z_AREA = 0.118
    Z_STENCIL = 0.132

    # 1. OFFICIAL PBOT AREA MARKINGS (Green Bike Boxes/Lanes, Red Rose Lane Bus-Only Lanes, Hatched Medians!)
    am_path = data_dir / "pbot_area_markings.geojson"
    area_cnt = 0
    if am_path.exists():
        for feat in json.loads(am_path.read_text()).get("features", []):
            g = feat.get("geometry")
            if not g: continue
            st = str(feat.get("properties", {}).get("AreaStyle") or "").upper()
            if st in ("BBSG", "BLSG", "BLDG"):
                mi = 2  # Emerald Green Bike Box / Bike Lane!
            elif "RED" in st:
                mi = 3  # Terracotta Red Portland Rose Lane Bus-Only Lane!
            elif "Y" in st:
                mi = 1  # Yellow hatched median / keep-clear!
            else:
                mi = 0  # White gore / crosshatch!
            polys = [g["coordinates"]] if g["type"] == "Polygon" else (g["coordinates"] if g["type"] == "MultiPolygon" else [])
            for poly in polys:
                ring = clean_ring_xy([proj.ll_to_xy(c[0], c[1]) for c in poly[0]], min_edge=0.20)
                if len(ring) < 3: continue
                cx = sum(x for x, y in ring) / len(ring); cy = sum(y for x, y in ring) / len(ring)
                if math.hypot(cx, cy) > 880.0 or _in_st9_hero_road_pad(cx, cy): continue
                vs = [bm.verts.new((x, y, dem.sample(x, y) + Z_AREA)) for x, y in ring]
                for i0, i1, i2 in ear_clip_triangulate(ring):
                    try: bm.faces.new((vs[i0], vs[i1], vs[i2])).material_index = mi
                    except ValueError: pass
                area_cnt += 1

    # 2. OFFICIAL PBOT LINE MARKINGS (1,571 surveyed lines: DSY4, SSY4, DSKY4, SKW4, SSW8, CWC, CWP, SBS!)
    lm_path = data_dir / "pbot_line_markings.geojson"
    line_cnt = 0
    if lm_path.exists():
        for feat in json.loads(lm_path.read_text()).get("features", []):
            g = feat.get("geometry")
            if not g: continue
            ls = str(feat.get("properties", {}).get("LineStyle") or "").upper()
            lines = [g["coordinates"]] if g["type"] == "LineString" else (g["coordinates"] if g["type"] == "MultiLineString" else [])
            for ln in lines:
                pts = [proj.ll_to_xy(c[0], c[1]) for c in ln]
                if len(pts) < 2: continue
                if ls == "DSY4":
                    _add_ribbon(bm, _add_offset_pts(pts, -0.11), 0.11, Z_PAINT, dem, 1)
                    _add_ribbon(bm, _add_offset_pts(pts,  0.11), 0.11, Z_PAINT, dem, 1)
                elif ls == "DSKY4":
                    _add_ribbon(bm, _add_offset_pts(pts, -0.11), 0.11, Z_PAINT, dem, 1, dashed=False)
                    _add_ribbon(bm, _add_offset_pts(pts,  0.11), 0.11, Z_PAINT, dem, 1, dashed=True, dash_len=3.0, gap_len=4.5)
                elif ls in ("SSY4", "PY", "DTBY4"):
                    _add_ribbon(bm, pts, 0.12, Z_PAINT, dem, 1)
                elif ls == "SKY4":
                    _add_ribbon(bm, pts, 0.12, Z_PAINT, dem, 1, dashed=True, dash_len=3.0, gap_len=5.5)
                elif ls == "SKW4":
                    _add_ribbon(bm, pts, 0.12, Z_PAINT, dem, 0, dashed=True, dash_len=3.0, gap_len=6.0)
                elif ls in ("SSW8", "SDW8", "BPW"):
                    _add_ribbon(bm, pts, 0.20, Z_PAINT, dem, 0)   # Wide 8" white bike-lane / turn-lane stripe!
                elif ls == "SBS":
                    _add_ribbon(bm, pts, 0.44, Z_PAINT + 0.004, dem, 0)  # Thick 18" white stop bar!
                elif ls == "CWC":
                    _add_zebra_crosswalk(bm, pts, dem, Z_PAINT + 0.004, 0)  # Continental zebra crosswalk!
                elif ls == "CWP":
                    _add_ribbon(bm, _add_offset_pts(pts, -1.2), 0.22, Z_PAINT + 0.003, dem, 0)
                    _add_ribbon(bm, _add_offset_pts(pts,  1.2), 0.22, Z_PAINT + 0.003, dem, 0)
                elif ls == "BBOX":
                    _add_ribbon(bm, pts, 1.8, Z_AREA, dem, 2)
                else:
                    _add_ribbon(bm, pts, 0.12, Z_PAINT, dem, 0)
                line_cnt += 1

    # 3. OFFICIAL PORTLAND EXISTING BIKEWAYS (Add crisp green-backed bikeway conflict paint along BL/BBL/PBL corridors!)
    bw_path = data_dir / "pbot_existing_bikeways.geojson"
    bw_cnt = 0
    if bw_path.exists():
        for feat in json.loads(bw_path.read_text()).get("features", []):
            g = feat.get("geometry")
            fac = str(feat.get("properties", {}).get("Facility") or "").upper()
            if not g or fac not in ("BL", "BBL", "PBL", "ABL"): continue
            lines = [g["coordinates"]] if g["type"] == "LineString" else (g["coordinates"] if g["type"] == "MultiLineString" else [])
            for ln in lines:
                pts = [proj.ll_to_xy(c[0], c[1]) for c in ln]
                if len(pts) < 2: continue
                mx, my = pts[len(pts)//2]
                if math.hypot(mx, my) > 780.0: continue
                # Crisp white 6" bike-lane stripes flanking both sides of bikeway arterials (e.g. Hawthorne, Belmont, Stark!)
                _add_ribbon(bm, _add_offset_pts(pts, -4.6), 0.15, Z_PAINT - 0.002, dem, 0, max_r=760.0)
                _add_ribbon(bm, _add_offset_pts(pts,  4.6), 0.15, Z_PAINT - 0.002, dem, 0, max_r=760.0)
                bw_cnt += 1

    # 4. OFFICIAL PBOT PAVEMENT SYMBOLS & WORDS (1,885 Turn Arrows, Bike Sharrows, Speed Cushions + 30 Words!)
    # Stencil Atlas UVs (PNG top=v1, bottom=v0):
    #   Q0 Left Arrow: (0,0.5,0.5,1) | Q1 Straight Arrow: (0.5,0.5,1,1) | Q2 Bike+Sharrow: (0,0,0.5,0.5) | Q3 ONLY: (0.5,0,1,0.5)
    def _stamp_quad(cx, cy, w, l, rot_rad, uv_box, mi=5, z_add=Z_STENCIL):
        zc = dem.sample(cx, cy) + z_add
        ca, sa = math.cos(rot_rad), math.sin(rot_rad)
        hw, hl = w * 0.5, l * 0.5
        corners = [(-hw, -hl), (hw, -hl), (hw, hl), (-hw, hl)]
        vs = [bm.verts.new((cx + px * ca - py * sa, cy + px * sa + py * ca, zc)) for px, py in corners]
        try:
            f = bm.faces.new(vs)
            f.material_index = mi
            u0, v0, u1, v1 = uv_box
            for lp, uvc in zip(f.loops, ((u0, v0), (u1, v0), (u1, v1), (u0, v1))):
                lp[uv].uv = uvc
        except ValueError:
            pass

    sym_cnt = 0
    for fn in ("pbot_symbols.geojson", "pbot_words.geojson"):
        sp = data_dir / fn
        if not sp.exists(): continue
        for feat in json.loads(sp.read_text()).get("features", []):
            g = feat.get("geometry")
            if not g or g.get("type") != "Point": continue
            x, y = proj.ll_to_xy(*g["coordinates"])
            if math.hypot(x, y) > 780.0 or _in_st9_hero_road_pad(x, y): continue
            p = feat.get("properties") or {}
            st = str(p.get("SymbolStyle") or "").upper()
            rot_deg = float(p.get("Rotation") or 0.0)
            rot_rad = -math.radians(rot_deg)
            if st in ("AL", "ALS", "ALR", "BRL"):
                _stamp_quad(x, y, 1.45, 2.65, rot_rad, (0.0, 0.5, 0.5, 1.0))
                sym_cnt += 1
            elif st in ("AF", "AFS", "AR"):
                _stamp_quad(x, y, 1.35, 2.65, rot_rad, (0.5, 0.5, 1.0, 1.0))
                sym_cnt += 1
            elif st in ("BS", "BB", "BRS", "BBA", "BBB", "BL"):
                _stamp_quad(x, y, 1.15, 2.40, rot_rad, (0.0, 0.0, 0.5, 0.5))
                sym_cnt += 1
            elif st in ("ONLY", "BUS", "STOP", "AHEAD", "SCHOOL"):
                _stamp_quad(x, y, 1.75, 2.25, rot_rad, (0.5, 0.0, 1.0, 0.5))
                sym_cnt += 1
            elif st == "CS":
                # Speed cushion white markings
                _stamp_quad(x, y, 1.50, 2.20, rot_rad, (0.5, 0.5, 1.0, 1.0))
                sym_cnt += 1

    # Also ensure SE Cesar E Chavez Blvd north & south of Station 9 has continuous crisp double-yellow + white dashed lane dividers!
    for seg_pts in ([(CHAVEZ_X, 17.5), (CHAVEZ_X, 620.0)], [(CHAVEZ_X, -16.5), (CHAVEZ_X, -620.0)]):
        _add_ribbon(bm, _add_offset_pts(seg_pts, -0.11), 0.11, Z_PAINT, dem, 1, skip_hero=False)
        _add_ribbon(bm, _add_offset_pts(seg_pts,  0.11), 0.11, Z_PAINT, dem, 1, skip_hero=False)
        _add_ribbon(bm, _add_offset_pts(seg_pts, -3.15), 0.11, Z_PAINT, dem, 0, dashed=True, dash_len=3.0, gap_len=6.0, skip_hero=False)
        _add_ribbon(bm, _add_offset_pts(seg_pts,  3.15), 0.11, Z_PAINT, dem, 0, dashed=True, dash_len=3.0, gap_len=6.0, skip_hero=False)
        # Solid white curb-side edge lines flanking Chavez Blvd
        _add_ribbon(bm, _add_offset_pts(seg_pts, -6.25), 0.14, Z_PAINT, dem, 0, skip_hero=False)
        _add_ribbon(bm, _add_offset_pts(seg_pts,  6.25), 0.14, Z_PAINT, dem, 0, skip_hero=False)

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new("PBOT_RoadMarkings_V6_Mesh")
    bm.to_mesh(me); bm.free()

    m_wht = make_material(bpy, "PBOT_Thermoplastic_White",  (0.90, 0.90, 0.88), roughness=0.46)
    m_yel = make_material(bpy, "PBOT_Thermoplastic_Yellow", (0.94, 0.72, 0.06), roughness=0.46)
    m_grn = make_material(bpy, "PBOT_BikeLane_Green",       (0.08, 0.54, 0.24), roughness=0.58)
    m_red = make_material(bpy, "PBOT_RoseLane_BusRed",      (0.66, 0.14, 0.12), roughness=0.56)
    m_ada = make_material(bpy, "PBOT_ADA_Yellow",           (0.94, 0.70, 0.04), roughness=0.45)

    # Textured Alpha-Cutout Stencil Material
    m_st = bpy.data.materials.new("PBOT_Pavement_Stencils")
    m_st.use_nodes = True
    nt = m_st.node_tree; nt.nodes.clear()
    out_n = nt.nodes.new("ShaderNodeOutputMaterial"); bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Roughness"].default_value = 0.48
    t_s = nt.nodes.new("ShaderNodeTexImage")
    t_s.image = bpy.data.images.load(str(tex_dir / "pbot_stencils_atlas.png"), check_existing=True)
    nt.links.new(t_s.outputs["Color"], bsdf.inputs["Base Color"])
    nt.links.new(t_s.outputs["Alpha"], bsdf.inputs["Alpha"])
    nt.links.new(bsdf.outputs["BSDF"], out_n.inputs["Surface"])

    for m in (m_wht, m_yel, m_grn, m_red, m_ada, m_st):
        me.materials.append(m)
    ob = bpy.data.objects.new("PBOT_Official_RoadMarkings_V6", me)
    bpy.context.scene.collection.objects.link(ob)

    bpy.ops.object.select_all(action="DESELECT"); ob.select_set(True)
    bpy.ops.export_scene.gltf(filepath=str(out_glb), export_format="GLB", use_selection=True, export_apply=True, export_yup=True, export_materials="EXPORT")
    print(f"  Exported {out_glb.name} ({out_glb.stat().st_size/1e6:.2f} MB) in {time.time()-t0:.2f}s -> "
          f"{line_cnt} PBOT lines, {area_cnt} green/red area markings, {sym_cnt} arrows/bike stencils, {bw_cnt} bikeways!", flush=True)


def build_pbot_curbs_sidewalks_bioswales_glb(data_dir: Path, aaa_tex: Path, sim_tex: Path, out_glb: Path, dem, proj, box_uv_fn, pbr_mat_fn):
    """
    Build COMPLETE 1:1 Portland Streetscape Ground Infrastructure:
      - 3,327 Official PBOT Curbs & Gutters (6-inch raised concrete curbs + 38cm concrete gutter pans!)
      - 1,388 Official Improved Concrete Street Corners + 64 Concrete Traffic Islands!
      - 95 Official Landscaped Bioswales & Medians (dark Oregon bark mulch + concrete curb border!)
      - Official PBOT Sidewalks + Continuous Grass Verge Planting Strips + ADA Curb Ramps!
    Returns list of lush 3D grass tuft GPS transforms along planting strips & bioswales!
    """
    print("\n=== V6-B. Building Official PBOT Curbs, Gutters, Corners, Islands, Bioswales, Sidewalks & Grass Verges ===", flush=True)
    t0 = time.time()
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bm = bmesh.new()
    rng = random.Random(97214)
    grass_tufts = []  # [gx, gy, gz, scale, yaw]

    # Mat indices: 0=Concrete Sidewalk/Curb, 1=ADA Yellow, 2=Dark Damp Oregon Mulch/Dirt, 3=Lush Verge Grass!
    def _skip_hero(x, y):
        return (-46.5 <= x <= 19.5) and (-22.0 <= y <= 22.0)

    # 1. OFFICIAL PBOT CURBS & GUTTERS (3,327 features -> crisp 6-inch Portland curbs + grass verge planting strip!)
    curb_cnt = 0
    cp = data_dir / "pbot_curbs.geojson"
    if cp.exists():
        for feat in json.loads(cp.read_text()).get("features", []):
            g = feat.get("geometry")
            if not g: continue
            lines = [g["coordinates"]] if g["type"] == "LineString" else (g["coordinates"] if g["type"] == "MultiLineString" else [])
            for ln in lines:
                pts = [proj.ll_to_xy(c[0], c[1]) for c in ln]
                for i in range(len(pts) - 1):
                    x0, y0 = pts[i]; x1, y1 = pts[i + 1]
                    dx, dy = x1 - x0, y1 - y0
                    seg = math.hypot(dx, dy)
                    if seg < 0.5: continue
                    n_sub = max(1, int(math.ceil(seg / 5.0)))
                    nx, ny = -dy / seg, dx / seg
                    for si in range(n_sub):
                        ta, tb = si / float(n_sub), (si + 1) / float(n_sub)
                        ax, ay = x0 + dx * ta, y0 + dy * ta
                        bx, by = x0 + dx * tb, y0 + dy * tb
                        mx, my = 0.5 * (ax + bx), 0.5 * (ay + by)
                        d_st9 = math.hypot(mx, my)
                        if d_st9 > 520.0 or _skip_hero(mx, my): continue
                        if abs(mx - CHAVEZ_X) < 6.4 and abs(my) < 350.0: continue
                        za = dem.sample(ax, ay); zb = dem.sample(bx, by)
                        # Solid 22cm-wide 6-inch concrete curb (top = dem+0.25, base = dem-0.20)
                        hc = 0.11
                        zt0, zt1 = za + 0.25, zb + 0.25
                        zb0, zb1 = za - 0.18, zb - 0.18
                        v0t = bm.verts.new((ax - nx*hc, ay - ny*hc, zt0)); v1t = bm.verts.new((ax + nx*hc, ay + ny*hc, zt0))
                        v2t = bm.verts.new((bx + nx*hc, by + ny*hc, zt1)); v3t = bm.verts.new((bx - nx*hc, by - ny*hc, zt1))
                        v0b = bm.verts.new((ax - nx*hc, ay - ny*hc, zb0)); v1b = bm.verts.new((ax + nx*hc, ay + ny*hc, zb0))
                        v2b = bm.verts.new((bx + nx*hc, by + ny*hc, zb1)); v3b = bm.verts.new((bx - nx*hc, by - ny*hc, zb1))
                        for fvs in ((v0t, v1t, v2t, v3t), (v0b, v0t, v3t, v3b), (v1t, v1b, v2b, v2t)):
                            try: bm.faces.new(fvs).material_index = 0
                            except ValueError: pass
                        # Seed lush 3D grass tufts cleanly behind curbs within 260m of Station 9!
                        if d_st9 < 260.0 and len(grass_tufts) < 4200 and rng.random() < 0.65:
                            side_s = 1.0 if ((mx - CHAVEZ_X) * nx > 0) else -1.0
                            gx = mx + nx * side_s * rng.uniform(0.55, 1.35)
                            gy = my + ny * side_s * rng.uniform(0.55, 1.35)
                            if not _skip_hero(gx, gy) and not (abs(gx - CHAVEZ_X) < 7.4 and abs(gy) < 350.0):
                                grass_tufts.append([round(gx, 1), round(dem.sample(gx, gy) + 0.14, 2), round(-gy, 1), round(rng.uniform(0.75, 1.35), 2), round(rng.uniform(0, 6.28), 2)])
                curb_cnt += 1

    # 2. OFFICIAL PBOT IMPROVED STREET CORNERS (1,388 polygons) + CONCRETE ISLANDS (64 polygons)!
    corner_cnt, isl_cnt = 0, 0
    for fn, z_top, max_r, is_isl in (("pbot_corners.geojson", 0.255, 520.0, False), ("pbot_islands.geojson", 0.28, 650.0, True)):
        fp = data_dir / fn
        if not fp.exists(): continue
        for feat in json.loads(fp.read_text()).get("features", []):
            g = feat.get("geometry")
            if not g: continue
            polys = [g["coordinates"]] if g["type"] == "Polygon" else (g["coordinates"] if g["type"] == "MultiPolygon" else [])
            for poly in polys:
                ring = clean_ring_xy([proj.ll_to_xy(c[0], c[1]) for c in poly[0]], min_edge=0.25)
                if len(ring) < 3: continue
                cx = sum(x for x, y in ring) / len(ring); cy = sum(y for x, y in ring) / len(ring)
                if math.hypot(cx, cy) > max_r or _skip_hero(cx, cy): continue
                tv = [bm.verts.new((x, y, dem.sample(x, y) + z_top)) for x, y in ring]
                bv = [bm.verts.new((x, y, dem.sample(x, y) - 0.18)) for x, y in ring]
                for i0, i1, i2 in ear_clip_triangulate(ring):
                    try: bm.faces.new((tv[i0], tv[i1], tv[i2])).material_index = 0
                    except ValueError: pass
                n = len(ring)
                for i in range(n):
                    ni = (i + 1) % n
                    try: bm.faces.new((bv[i], bv[ni], tv[ni], tv[i])).material_index = 0
                    except ValueError: pass
                if is_isl: isl_cnt += 1
                else: corner_cnt += 1

    # 3. OFFICIAL PBOT LANDSCAPED BIOSWALES & PLANTED MEDIANS (95 polygons -> Rich Dark Damp Mulch + Lush 3D Grass!)
    bio_cnt = 0
    lp = data_dir / "pbot_landscaping.geojson"
    if lp.exists():
        for feat in json.loads(lp.read_text()).get("features", []):
            g = feat.get("geometry")
            if not g: continue
            polys = [g["coordinates"]] if g["type"] == "Polygon" else (g["coordinates"] if g["type"] == "MultiPolygon" else [])
            for poly in polys:
                ring = clean_ring_xy([proj.ll_to_xy(c[0], c[1]) for c in poly[0]], min_edge=0.25)
                if len(ring) < 3: continue
                cx = sum(x for x, y in ring) / len(ring); cy = sum(y for x, y in ring) / len(ring)
                if math.hypot(cx, cy) > 650.0 or _skip_hero(cx, cy): continue
                tv = [bm.verts.new((x, y, dem.sample(x, y) + 0.24)) for x, y in ring]
                bv = [bm.verts.new((x, y, dem.sample(x, y) - 0.18)) for x, y in ring]
                for i0, i1, i2 in ear_clip_triangulate(ring):
                    try: bm.faces.new((tv[i0], tv[i1], tv[i2])).material_index = 2  # Dark Oregon bark mulch/soil!
                    except ValueError: pass
                n = len(ring)
                for i in range(n):
                    ni = (i + 1) % n
                    try: bm.faces.new((bv[i], bv[ni], tv[ni], tv[i])).material_index = 0  # Concrete curb frame!
                    except ValueError: pass
                # Seed lush 3D grass tufts right inside every bioswale!
                if math.hypot(cx, cy) < 340.0:
                    for _ in range(4):
                        tx = cx + rng.uniform(-1.2, 1.2); ty = cy + rng.uniform(-1.2, 1.2)
                        grass_tufts.append([round(tx, 1), round(dem.sample(tx, ty) + 0.22, 2), round(-ty, 1), round(rng.uniform(0.9, 1.5), 2), round(rng.uniform(0, 6.28), 2)])
                bio_cnt += 1

    # 4. OFFICIAL PBOT SIDEWALKS + CONTINUOUS CHAVEZ BLVD GRASS VERGES & SIDEWALKS!
    sw_cnt = 0
    sw_path = data_dir / "pbot_sidewalks.geojson"
    if sw_path.exists():
        for feat in json.loads(sw_path.read_text()).get("features", []):
            g = feat.get("geometry")
            if not g: continue
            gt = g.get("type")
            if gt in ("Polygon", "MultiPolygon"):
                polys = [g["coordinates"]] if gt == "Polygon" else g["coordinates"]
                for poly in polys:
                    ring = clean_ring_xy([proj.ll_to_xy(c[0], c[1]) for c in poly[0]], min_edge=0.35)
                    if len(ring) < 3: continue
                    cx = sum(x for x, y in ring) / len(ring); cy = sum(y for x, y in ring) / len(ring)
                    if _skip_hero(cx, cy) or math.hypot(cx, cy) > 620.0: continue
                    if abs(cx - CHAVEZ_X) < 6.5 and abs(cy) < 320.0: continue
                    tv = [bm.verts.new((x, y, dem.sample(x, y) + 0.25)) for x, y in ring]
                    bv = [bm.verts.new((x, y, dem.sample(x, y) - 0.22)) for x, y in ring]
                    for i0, i1, i2 in ear_clip_triangulate(ring):
                        try: bm.faces.new((tv[i0], tv[i1], tv[i2])).material_index = 0
                        except ValueError: pass
                    n = len(ring)
                    for i in range(n):
                        ni = (i + 1) % n
                        try: bm.faces.new((bv[i], bv[ni], tv[ni], tv[i])).material_index = 0
                        except ValueError: pass
                    sw_cnt += 1
            elif gt in ("LineString", "MultiLineString"):
                lines = [g["coordinates"]] if gt == "LineString" else g["coordinates"]
                for ln in lines:
                    pts = [proj.ll_to_xy(c[0], c[1]) for c in ln]
                    for i in range(len(pts) - 1):
                        x0, y0 = pts[i]; x1, y1 = pts[i + 1]
                        dx, dy = x1 - x0, y1 - y0; seg = math.hypot(dx, dy)
                        if seg < 0.4: continue
                        n_sub = max(1, int(math.ceil(seg / 5.0)))
                        hw = 0.88; nx, ny = -dy / seg * hw, dx / seg * hw
                        for si in range(n_sub):
                            ta, tb = si / float(n_sub), (si + 1) / float(n_sub)
                            ax, ay = x0 + dx * ta, y0 + dy * ta
                            bx, by = x0 + dx * tb, y0 + dy * tb
                            mx, my = 0.5 * (ax + bx), 0.5 * (ay + by)
                            if _skip_hero(mx, my) or math.hypot(mx, my) > 620.0: continue
                            if abs(mx - CHAVEZ_X) < 6.6 and abs(my) < 320.0: continue
                            za = dem.sample(ax, ay) + 0.255; zb = dem.sample(bx, by) + 0.255
                            zab, zbb = za - 0.42, zb - 0.42
                            v0t = bm.verts.new((ax-nx, ay-ny, za)); v1t = bm.verts.new((ax+nx, ay+ny, za))
                            v2t = bm.verts.new((bx+nx, by+ny, zb)); v3t = bm.verts.new((bx-nx, by-ny, zb))
                            v0b = bm.verts.new((ax-nx, ay-ny, zab)); v1b = bm.verts.new((ax+nx, ay+ny, zab))
                            v2b = bm.verts.new((bx+nx, by+ny, zbb)); v3b = bm.verts.new((bx-nx, by-ny, zbb))
                            for fvs in ((v0t, v1t, v2t, v3t), (v0b, v0t, v3t, v3b), (v1t, v1b, v2b, v2t)):
                                try: bm.faces.new(fvs).material_index = 0
                                except ValueError: pass
                    sw_cnt += 1

    # 5. LUSH GRASS PLANTING STRIPS (VERGES) & CONTINUOUS SIDEWALK CURBS ALONG CHAVEZ BLVD RIGHT ACROSS FROM STATION 9!
    # West side of Chavez Blvd (X = -44.2 .. -42.8) grass verge + lush 3D grass tufts right outside Engine 9's windshield!
    for y_start, y_end in ((-180.0, -18.0), (-14.0, 14.0), (18.0, 180.0)):
        n_s = max(4, int((y_end - y_start) / 4.0))
        for si in range(n_s):
            ya = y_start + (y_end - y_start) * (si / float(n_s))
            yb = y_start + (y_end - y_start) * ((si + 1) / float(n_s))
            # West verge (between Chavez curb -43.2 and west sidewalk -44.7 -> lush PNW grass strip!)
            x_a, x_b = CHAVEZ_X - 8.4, CHAVEZ_X - 7.1
            za, zb = dem.sample(x_b, ya) + 0.24, dem.sample(x_b, yb) + 0.24
            try:
                bm.faces.new((
                    bm.verts.new((x_a, ya, za)), bm.verts.new((x_b, ya, za)),
                    bm.verts.new((x_b, yb, zb)), bm.verts.new((x_a, yb, zb)),
                )).material_index = 3
            except ValueError: pass
            # West sidewalk concrete ribbon behind grass verge (-46.5 .. -44.7)!
            sx_a, sx_b = CHAVEZ_X - 10.3, CHAVEZ_X - 8.4
            try:
                bm.faces.new((
                    bm.verts.new((sx_a, ya, za + 0.015)), bm.verts.new((sx_b, ya, za + 0.015)),
                    bm.verts.new((sx_b, yb, zb + 0.015)), bm.verts.new((sx_a, yb, zb + 0.015)),
                )).material_index = 0
            except ValueError: pass
            # Seed dense 3D grass tufts right along west Chavez planting strip & front yards across from Station 9!
            if abs(ya) < 95.0:
                for _ in range(3):
                    gx = rng.uniform(CHAVEZ_X - 8.2, CHAVEZ_X - 7.2)
                    gy = rng.uniform(ya, yb)
                    grass_tufts.append([round(gx, 1), round(dem.sample(gx, gy) + 0.22, 2), round(-gy, 1), round(rng.uniform(0.75, 1.25), 2), round(rng.uniform(0, 6.28), 2)])
                # Front lawn tufts across from Station 9 (behind sidewalk!)
                for _ in range(2):
                    gx = rng.uniform(CHAVEZ_X - 14.5, CHAVEZ_X - 10.6)
                    gy = rng.uniform(ya, yb)
                    grass_tufts.append([round(gx, 1), round(dem.sample(gx, gy) + 0.08, 2), round(-gy, 1), round(rng.uniform(0.7, 1.2), 2), round(rng.uniform(0, 6.28), 2)])

    # 6. YELLOW ADA TACTILE CURB RAMP PADS
    cr_cnt = 0
    cr_path = data_dir / "pbot_curb_ramps.geojson"
    if cr_path.exists():
        for feat in json.loads(cr_path.read_text()).get("features", []):
            g = feat.get("geometry")
            if not g or g.get("type") != "Point": continue
            x, y = proj.ll_to_xy(*g["coordinates"])
            if _skip_hero(x, y) or math.hypot(x, y) > 450.0: continue
            if abs(x - CHAVEZ_X) < 6.4 and abs(y) < 320.0: continue
            z = dem.sample(x, y) + 0.285
            ret = bmesh.ops.create_cube(bm, size=1.0, matrix=Matrix.Translation((x, y, z)) @ Matrix.Diagonal((1.05, 0.72, 0.035, 1.0)))
            for f in {f for v in ret["verts"] for f in v.link_faces}:
                f.material_index = 1
            cr_cnt += 1

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new("PBOT_Sidewalks_Curbs_V6_Mesh")
    bm.to_mesh(me); bm.free()
    box_uv_fn(me, uv_scale=0.52)

    m_walk = pbr_mat_fn("PBOT_Concrete_Sidewalk", "concrete_walk", (0.88, 0.87, 0.84), 0.92, 0.0, 0.72)
    m_ada  = make_material(bpy, "PBOT_ADA_YellowPad", (0.92, 0.68, 0.04), roughness=0.45)
    # Dark damp Oregon bark mulch / dirt material for bioswales!
    m_dirt = bpy.data.materials.new("PBOT_Bioswale_OregonDirt"); m_dirt.use_nodes = True
    nt = m_dirt.node_tree; nt.nodes.clear()
    o_n = nt.nodes.new("ShaderNodeOutputMaterial"); b_n = nt.nodes.new("ShaderNodeBsdfPrincipled")
    b_n.inputs["Roughness"].default_value = 0.92; nt.links.new(b_n.outputs["BSDF"], o_n.inputs["Surface"])
    ta = nt.nodes.new("ShaderNodeTexImage"); ta.image = bpy.data.images.load(str(sim_tex / "dirt_oregon_albedo.png"), check_existing=True)
    nt.links.new(ta.outputs["Color"], b_n.inputs["Base Color"])
    tn = nt.nodes.new("ShaderNodeTexImage"); tn.image = bpy.data.images.load(str(sim_tex / "dirt_oregon_normal.png"), check_existing=True)
    tn.image.colorspace_settings.name = "Non-Color"
    nm = nt.nodes.new("ShaderNodeNormalMap"); nm.inputs["Strength"].default_value = 0.95
    nt.links.new(tn.outputs["Color"], nm.inputs["Color"]); nt.links.new(nm.outputs["Normal"], b_n.inputs["Normal"])
    m_grass = pbr_mat_fn("PBOT_Verge_LushGrass", "grass_pnw", (0.84, 1.02, 0.74), 0.90, 0.0, 0.85)

    for m in (m_walk, m_ada, m_dirt, m_grass):
        me.materials.append(m)
    ob = bpy.data.objects.new("PBOT_Official_Sidewalks_V6", me)
    bpy.context.scene.collection.objects.link(ob)

    bpy.ops.object.select_all(action="DESELECT"); ob.select_set(True)
    bpy.ops.export_scene.gltf(filepath=str(out_glb), export_format="GLB", use_selection=True, export_apply=True, export_yup=True, export_materials="EXPORT")
    print(f"  Exported {out_glb.name} ({out_glb.stat().st_size/1e6:.2f} MB) in {time.time()-t0:.2f}s -> "
          f"{curb_cnt} curbs, {corner_cnt} corners, {isl_cnt} islands, {bio_cnt} bioswales, {sw_cnt} sidewalks, {len(grass_tufts)} 3D grass tufts!", flush=True)
    return grass_tufts


def extract_pbot_street_furniture_tables(data_dir: Path, dem, proj):
    """Extract official GPS MultiMesh instance tables for ALL Portland street signs, bike racks, TriMet stops & traffic signals!"""
    signs_stop, signs_speed, signs_pedbike, signs_street = [], [], [], []
    bike_racks, trimet_poles, signal_gantries = [], [], []

    def _rot_godot(p):
        return round(-math.radians(float(p.get("Rotation") or 0.0)), 2)

    # 1. Regulatory Signs -> STOP (R1010) & SPEED LIMIT 20 (R2015) (strictly off roadway!)
    sp = data_dir / "pbot_signs.geojson"
    if sp.exists():
        for feat in json.loads(sp.read_text()).get("features", []):
            g = feat.get("geometry")
            if not g or g.get("type") != "Point": continue
            x, y = proj.ll_to_xy(*g["coordinates"])
            if math.hypot(x, y) > 650.0 or _in_st9_hero_road_pad(x, y) or (abs(x - CHAVEZ_X) < 7.5 and abs(y) < 420.0): continue
            p = feat.get("properties") or {}
            sc = str(p.get("SignCode") or "")
            rec = [round(x, 1), round(dem.sample(x, y) + 0.16, 2), round(-y, 1), _rot_godot(p)]
            if sc.startswith("R10"):
                signs_stop.append(rec)
            elif sc.startswith("R20"):
                signs_speed.append(rec)

    # 2. Ped/Bike/School Crossing Signs
    pbp = data_dir / "pbot_pedbike_signs.geojson"
    if pbp.exists():
        for feat in json.loads(pbp.read_text()).get("features", []):
            g = feat.get("geometry")
            if not g or g.get("type") != "Point": continue
            x, y = proj.ll_to_xy(*g["coordinates"])
            if math.hypot(x, y) > 650.0 or _in_st9_hero_road_pad(x, y) or (abs(x - CHAVEZ_X) < 7.5 and abs(y) < 420.0): continue
            signs_pedbike.append([round(x, 1), round(dem.sample(x, y) + 0.16, 2), round(-y, 1), _rot_godot(feat.get("properties") or {})])

    # 3. Portland Green Street-Name Guide Signs (deduplicate close mounts within 5m!)
    gp = data_dir / "pbot_guide_signs.geojson"
    if gp.exists():
        seen_g = set()
        for feat in json.loads(gp.read_text()).get("features", []):
            g = feat.get("geometry")
            if not g or g.get("type") != "Point": continue
            x, y = proj.ll_to_xy(*g["coordinates"])
            if math.hypot(x, y) > 650.0 or _in_st9_hero_road_pad(x, y) or (abs(x - CHAVEZ_X) < 7.5 and abs(y) < 420.0): continue
            cell = (int(x // 5), int(y // 5))
            if cell in seen_g: continue
            seen_g.add(cell)
            signs_street.append([round(x, 1), round(dem.sample(x, y) + 0.16, 2), round(-y, 1), _rot_godot(feat.get("properties") or {})])

    # 4. Official Portland Staple Bike Racks (PBOT_Assets/96 -> pbot_bikeways.geojson)
    bp = data_dir / "pbot_bikeways.geojson"
    if bp.exists():
        for feat in json.loads(bp.read_text()).get("features", []):
            g = feat.get("geometry")
            if not g or g.get("type") != "Point": continue
            x, y = proj.ll_to_xy(*g["coordinates"])
            if math.hypot(x, y) > 550.0 or _in_st9_hero_road_pad(x, y) or (abs(x - CHAVEZ_X) < 7.5 and abs(y) < 420.0): continue
            bike_racks.append([round(x, 1), round(dem.sample(x, y) + 0.24, 2), round(-y, 1), _rot_godot(feat.get("properties") or {})])

    # 5. Official TriMet Bus Stop Poles
    tp = data_dir / "trimet_stops.geojson"
    if tp.exists():
        for feat in json.loads(tp.read_text()).get("features", []):
            g = feat.get("geometry")
            if not g or g.get("type") != "Point": continue
            x, y = proj.ll_to_xy(*g["coordinates"])
            if math.hypot(x, y) > 950.0 or _in_st9_hero_road_pad(x, y): continue
            if abs(x - CHAVEZ_X) < 7.6: x = CHAVEZ_X + (7.8 if x >= CHAVEZ_X else -7.8)
            trimet_poles.append([round(x, 1), round(dem.sample(x, y) + 0.22, 2), round(-y, 1), 0.0])

    # 6. Official PBOT Traffic Signal Cantilever Gantries (keep 100% clear of Station 9's own apron & preemption gantry!)
    sgp = data_dir / "pbot_signals.geojson"
    if sgp.exists():
        for feat in json.loads(sgp.read_text()).get("features", []):
            g = feat.get("geometry")
            if not g or g.get("type") != "Point": continue
            x, y = proj.ll_to_xy(*g["coordinates"])
            if math.hypot(x, y) < 62.0 or math.hypot(x, y) > 1100.0: continue
            px, py = x + 7.4, y + 7.4
            if _in_st9_hero_road_pad(px, py): continue
            signal_gantries.append([round(px, 1), round(dem.sample(px, py) + 0.14, 2), round(-py, 1), round(math.pi * 0.75, 2)])

    return {
        "signs_stop": signs_stop[:420],
        "signs_speed20": signs_speed[:180],
        "signs_pedbike": signs_pedbike[:320],
        "signs_streetname": signs_street[:420],
        "bike_racks": bike_racks[:450],
        "trimet_poles": trimet_poles[:180],
        "signal_gantries": signal_gantries[:60],
    }
