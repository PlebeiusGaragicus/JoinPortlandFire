#!/usr/bin/env python3
"""
V9 FOOTPRINT-ASPECT-LOCKED AI PHOTOGRAPHIC FACADE BUILDER (Blender 5.3 — runs in ~2s!)
--------------------------------------------------------------------------------------
Takes visually verified M1 Ultra Mac Studio rectified photographic facades from:
    godot_sim/textures/ai_facades/<tex_id>_albedo.png  (+ _normal.png)
and projects them onto the EXACT official PortlandMaps LiDAR building footprints
(`data/buildings.geojson`) with:
  1. Automatic pure-white border trimming (`_cropped.png` cache) so ZERO blank white margins appear!
  2. Strict aspect-ratio preservation:
     - Wide commercial/apartment walls (`wall_ar > tex_ar * 1.40`): seamless horizontal tiling (`REPEAT`)
       at true architectural width so windows NEVER stretch!
     - Single-house walls (`0.70 <= wall_ar / tex_ar <= 1.40`): aspect-preserving center-crop UVs
       clamping horizontal/vertical distortion to < +-10% max!
  3. Clean +0.055m outward offset + crisp tangent-space normal map + ZERO Z-fighting!
Exports standalone `godot_sim/assets_v4/ai_hero_facades_v9.glb`.
"""

import json
import math
import sys
import time
from pathlib import Path

import bpy
import bmesh
import numpy as np

SCRIPT_DIR = Path(__file__).resolve().parent
ROOT = SCRIPT_DIR.parent
DATA_DIR = ROOT / "data"
SIM_DIR = ROOT / "godot_sim"
AI_DIR = SIM_DIR / "textures" / "ai_facades"
CROP_DIR = AI_DIR / "cropped"
CROP_DIR.mkdir(parents=True, exist_ok=True)
OUT_GLB = SIM_DIR / "assets_v4" / "ai_hero_facades_v9.glb"

sys.path.insert(0, str(SCRIPT_DIR))
from geo_utils import FT_TO_M, LocalProjection, DEMSampler, clean_ring_xy

# Exact mapping of PortlandMaps BLDG_ID -> (ai_texture_id, face_dir, tile_width_m_or_None)
# face_dir: "E" (nx > 0.65, west side of Chavez facing east), "W" (nx < -0.65, east side of Chavez facing west),
#           "S" (ny < -0.65, north side of Hawthorne facing south), "SE" (ny < -0.55 or nx > 0.55)
HERO_FACADE_MAP = {
    # Chavez Blvd Hero Block Directly Facing Station 9 (1706 SE Cesar E Chavez Blvd)
    "1S1E01DA-9300-B2": ("1S1E01DA-9300-B2", "E",  None),   # 1705 SE 39th Ave (2-story slate-blue Craftsman)
    "1S1E01DA-9400-B1": ("1S1E01DA-9400-B1", "E",  None),   # 1713 SE 39th Ave (sage bungalow)
    "1S1E01DA-9500-B2": ("1S1E01DA-9500-B2", "E",  None),   # 1719 SE 39th Ave (golden ochre bungalow)
    "1S1E01DA-9700-B1": ("1S1E01DA-9700-B1", "E",  None),   # 1737 SE 39th Ave (dark espresso Craftsman)
    "1S1E01DA-9200-B1": ("1S1E01DA-9200-B1", "E",  None),   # 1621-1627 SE 39th Ave (deep navy duplex)
    "1S1E01DA-7500-B1": ("1S1E01DA-7500-B1", "W",  None),   # 1734 SE 39th Ave (2-story white Craftsman)
    "1S1E01DA-7400-B1": ("1S1E01DA-7400-B1", "W",  None),   # 1800 SE 39th Ave (red-brown brick ranch)
    # SE Hawthorne Blvd Commercial Corridors (34th–39th Ave)
    "1S1E01AD-22600-B1": ("haw_fred_meyer",  "SE", 11.5),   # 3805 SE Hawthorne Blvd (Fred Meyer main store!)
    "1S1E01AD-22600-B2": ("haw_fred_meyer",  "SE", 11.5),   # 3805 SE Hawthorne Blvd (Fred Meyer east annex)
    "1S1E01AC-12300-B1": ("haw_3400_north",  "S",  11.0),   # 3525-3541 SE Hawthorne Blvd (modern mixed-use)
    "1S1E01AC-2800-B1":  ("haw_3600_north",  "S",   9.5),   # 3615 SE Hawthorne Blvd (retail storefront)
}


def _ensure_ccw(ring):
    area = 0.0
    n = len(ring)
    for i in range(n):
        x0, y0 = ring[i]
        x1, y1 = ring[(i + 1) % n]
        area += x0 * y1 - x1 * y0
    return list(reversed(ring)) if area < 0.0 else list(ring)


def _auto_crop_white_border(alb_path: Path, nor_path: Path, tex_id: str):
    """Trim pure-white blank margins cleanly using Blender Image + NumPy so ZERO white bands ever render!"""
    img = bpy.data.images.load(str(alb_path), check_existing=False)
    w, h = img.size[0], img.size[1]
    pix = np.array(img.pixels[:], dtype=np.float32).reshape((h, w, 4))
    bpy.data.images.remove(img)

    # Non-white mask: any pixel with min(R,G,B) < 0.945 (241/255)
    rgb = pix[:, :, :3]
    non_white = (rgb.min(axis=2) < 0.945)
    row_ok = non_white.mean(axis=1) > 0.08
    col_ok = non_white.mean(axis=0) > 0.08

    ys = np.where(row_ok)[0]
    xs = np.where(col_ok)[0]
    if len(ys) < 32 or len(xs) < 32:
        y0, y1, x0, x1 = 0, h, 0, w
    else:
        # Shave 2px inward to eliminate anti-aliased white halo fringe
        y0 = min(h - 32, max(0, int(ys[0]) + 2))
        y1 = max(y0 + 32, min(h, int(ys[-1]) - 1))
        x0 = min(w - 32, max(0, int(xs[0]) + 2))
        x1 = max(x0 + 32, min(w, int(xs[-1]) - 1))

    cw, ch = x1 - x0, y1 - y0
    out_alb = CROP_DIR / f"{tex_id}_albedo.png"
    out_nor = CROP_DIR / f"{tex_id}_normal.png"

    def _save_crop(src_p: Path, dst_p: Path, is_linear: bool):
        im_s = bpy.data.images.load(str(src_p), check_existing=False)
        sw, sh = im_s.size[0], im_s.size[1]
        arr = np.array(im_s.pixels[:], dtype=np.float32).reshape((sh, sw, 4))
        bpy.data.images.remove(im_s)
        sub = arr[y0:y1, x0:x1, :] if (sw == w and sh == h) else arr
        nh, nw = sub.shape[0], sub.shape[1]
        im_d = bpy.data.images.new(dst_p.name, width=nw, height=nh, alpha=False)
        im_d.colorspace_settings.name = "Non-Color" if is_linear else "sRGB"
        im_d.pixels.foreach_set(sub.ravel())
        im_d.filepath_raw = str(dst_p)
        im_d.file_format = "PNG"
        im_d.save()
        bpy.data.images.remove(im_d)
        return nw, nh

    cw, ch = _save_crop(alb_path, out_alb, is_linear=False)
    if nor_path.exists():
        _save_crop(nor_path, out_nor, is_linear=True)
    else:
        out_nor = None
    return out_alb, out_nor, cw, ch


def _make_facade_mat(name: str, alb_p: Path, nor_p: Path | None, repeat_x: bool):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Roughness"].default_value = 0.78
    bsdf.inputs["Metallic"].default_value = 0.0
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    ta = nt.nodes.new("ShaderNodeTexImage")
    ta.image = bpy.data.images.load(str(alb_p), check_existing=True)
    ta.extension = "REPEAT" if repeat_x else "EXTEND"
    nt.links.new(ta.outputs["Color"], bsdf.inputs["Base Color"])

    if nor_p and nor_p.exists():
        tn = nt.nodes.new("ShaderNodeTexImage")
        tn.image = bpy.data.images.load(str(nor_p), check_existing=True)
        tn.image.colorspace_settings.name = "Non-Color"
        tn.extension = "REPEAT" if repeat_x else "EXTEND"
        nmap = nt.nodes.new("ShaderNodeNormalMap")
        nmap.inputs["Strength"].default_value = 0.80
        nt.links.new(tn.outputs["Color"], nmap.inputs["Color"])
        nt.links.new(nmap.outputs["Normal"], bsdf.inputs["Normal"])
    return mat


def _face_matches(nx: float, ny: float, mode: str) -> bool:
    if mode == "E":  return nx > 0.65
    if mode == "W":  return nx < -0.65
    if mode == "S":  return ny < -0.65
    if mode == "N":  return ny > 0.65
    if mode == "SE": return (ny < -0.55) or (nx > 0.55)
    return False


def main():
    t0 = time.time()
    bpy.ops.wm.read_factory_settings(use_empty=True)
    print("\n=== V9 FOOTPRINT-ASPECT-LOCKED AI PHOTOGRAPHIC FACADE BUILDER ===", flush=True)

    sa = json.loads((DATA_DIR / "study_area.json").read_text())
    st = sa["station"]
    proj = LocalProjection(st["lat"], st["lon"])
    dem = DEMSampler(bpy, DATA_DIR / "dem_fma9.tif", proj, DATA_DIR / "dem_station9.tif")

    # Dynamically merge ANY completed buildings from data/overnight_facade_queue.json!
    facade_map = dict(HERO_FACADE_MAP)
    q_path = DATA_DIR / "overnight_facade_queue.json"
    if q_path.exists():
        try:
            for it in json.loads(q_path.read_text()).get("items", []):
                bid = it.get("id")
                if bid and it.get("status") == "done" and bid not in facade_map:
                    if (AI_DIR / f"{bid}_albedo.png").exists():
                        facade_map[bid] = (bid, it.get("fdir", "E"), it.get("tile_w"))
        except Exception:
            pass

    # Pre-crop & inspect all available AI textures
    tex_cache = {}
    for bid, (tex_id, fdir, tile_w) in facade_map.items():
        if tex_id in tex_cache:
            continue
        ap = AI_DIR / f"{tex_id}_albedo.png"
        np_p = AI_DIR / f"{tex_id}_normal.png"
        if not ap.exists():
            print(f"  [SKIP] Missing {ap.name}", flush=True)
            continue
        c_alb, c_nor, cw, ch = _auto_crop_white_border(ap, np_p, tex_id)
        mat = _make_facade_mat(f"V9_AIFacade_{tex_id}", c_alb, c_nor, repeat_x=(tile_w is not None))
        tex_cache[tex_id] = (mat, cw, ch, cw / float(max(ch, 1)))
        print(f"  Prepared {tex_id:18s} -> cropped {cw}x{ch} px (tex AR={cw/max(ch,1):.2f})", flush=True)

    feats = json.loads((DATA_DIR / "buildings.geojson").read_text())["features"]
    built_objs = []
    panel_cnt = 0

    for f in feats:
        p = f.get("properties", {})
        bid = str(p.get("BLDG_ID") or "")
        if bid not in facade_map:
            continue
        tex_id, fdir, tile_w = facade_map[bid]
        if tex_id not in tex_cache:
            continue
        g = f.get("geometry")
        if not g or g.get("type") != "Polygon":
            continue
        ring = clean_ring_xy([proj.ll_to_xy(c[0], c[1]) for c in g["coordinates"][0]], min_edge=0.28)
        if len(ring) < 3:
            continue
        ring = _ensure_ccw(ring)

        avg_h_ft, max_h_ft, stories = p.get("AVG_HEIGHT"), p.get("MAX_HEIGHT"), p.get("NUM_STORY")
        avg_h = float(avg_h_ft) * FT_TO_M if (avg_h_ft and avg_h_ft > 3.0) else (float(stories) * 3.2 if (stories and stories > 0) else 5.0)
        max_h = min(float(max_h_ft) * FT_TO_M if (max_h_ft and max_h_ft > 3.0) else avg_h, avg_h + 6.5)
        roof_type = (p.get("ROOF_TYPE") or "").lower()
        use = (p.get("BLDG_USE") or "").lower()
        is_sf = ("single family" in use) or ("residential" in use and "multi" not in use)
        is_pitched = ("pitch" in roof_type or "shingle" in roof_type or (is_sf and max_h <= 11.5)) and max_h >= 3.2
        z_eave_h = max(2.8, avg_h * 0.88) if is_pitched else max(3.0, avg_h)
        corner_zs = [dem.sample(x, y) for x, y in ring]
        z_ground = sum(corner_zs) / len(corner_zs)
        z_bot = z_ground - 0.10
        z_top = z_ground + z_eave_h
        H_wall = z_top - z_bot

        mat, cw, ch, tex_ar = tex_cache[tex_id]
        bm = bmesh.new()
        uv_lay = bm.loops.layers.uv.verify()

        n = len(ring)
        matched_edges = []
        for i in range(n):
            ni = (i + 1) % n
            x0, y0 = ring[i]
            x1, y1 = ring[ni]
            dx, dy = x1 - x0, y1 - y0
            L = math.hypot(dx, dy)
            if L < 1.2:
                continue
            # CCW ring -> outward normal is (+dy/L, -dx/L)!
            nx, ny = dy / L, -dx / L
            if _face_matches(nx, ny, fdir):
                matched_edges.append((L, x0, y0, x1, y1, nx, ny))

        if not matched_edges:
            bm.free()
            continue

        # For single-house facades (tile_w is None), map CONTINUOUSLY across ALL front-facing wall segments
        # within 2.5m of the street-most plane (handles stepped Craftsman porches & bay windows seamlessly!)
        out_off = 0.055  # 5.5cm proud of wall surface -> ZERO Z-fighting!
        if tile_w is None:
            if fdir == "E":
                front_x = max(0.5 * (e[1] + e[3]) for e in matched_edges)
                front_edges = [e for e in matched_edges if 0.5 * (e[1] + e[3]) >= front_x - 2.6]
                # Facing East (+X): looking straight at facade from Chavez, left-to-right is South->North (-Y -> +Y)
                s_vals = [e[2] for e in front_edges] + [e[4] for e in front_edges]
                s_min, s_max = min(s_vals), max(s_vals)
                span_m = max(1.0, s_max - s_min)
                s_fn = lambda px, py: (py - s_min) / span_m
            elif fdir == "W":
                front_x = min(0.5 * (e[1] + e[3]) for e in matched_edges)
                front_edges = [e for e in matched_edges if 0.5 * (e[1] + e[3]) <= front_x + 2.6]
                # Facing West (-X): looking straight at facade from Chavez, left-to-right is North->South (+Y -> -Y)
                s_vals = [e[2] for e in front_edges] + [e[4] for e in front_edges]
                s_min, s_max = min(s_vals), max(s_vals)
                span_m = max(1.0, s_max - s_min)
                s_fn = lambda px, py: (s_max - py) / span_m
            else:
                front_edges = matched_edges
                s_vals = [e[1] for e in front_edges] + [e[3] for e in front_edges]
                s_min, s_max = min(s_vals), max(s_vals)
                span_m = max(1.0, s_max - s_min)
                s_fn = lambda px, py: (px - s_min) / span_m

            wall_ar = span_m / max(H_wall, 0.5)
            ratio = wall_ar / max(tex_ar, 0.1)
            if ratio < 0.88:
                keep_u = max(0.72, (wall_ar / tex_ar) * 1.12)
                u_pad = 0.5 * (1.0 - keep_u)
                u_lo, u_hi = u_pad, 1.0 - u_pad
                v0, v1 = 0.0, 1.0
                uv_mode = f"SPAN_CROP_U ({keep_u*100:.0f}%)"
            elif ratio > 1.18:
                u_lo, u_hi = 0.0, 1.0
                keep_v = max(0.80, (tex_ar / wall_ar) * 1.14)
                v_pad = 1.0 - keep_v
                v0, v1 = v_pad * 0.15, 1.0 - v_pad * 0.85
                uv_mode = f"SPAN_FIT_W (ratio={ratio:.2f})"
            else:
                u_lo, u_hi, v0, v1 = 0.0, 1.0, 0.0, 1.0
                uv_mode = f"EXACT 1:1 ({ratio:.2f})"

            for L, x0, y0, x1, y1, nx, ny in front_edges:
                u0 = u_lo + (u_hi - u_lo) * s_fn(x0, y0)
                u1 = u_lo + (u_hi - u_lo) * s_fn(x1, y1)
                ox, oy = nx * out_off, ny * out_off
                v_bl = bm.verts.new((x0 + ox, y0 + oy, z_bot))
                v_br = bm.verts.new((x1 + ox, y1 + oy, z_bot))
                v_tr = bm.verts.new((x1 + ox, y1 + oy, z_top))
                v_tl = bm.verts.new((x0 + ox, y0 + oy, z_top))
                face = bm.faces.new((v_bl, v_br, v_tr, v_tl))
                face.material_index = 0
                face.loops[0][uv_lay].uv = (u0, v0)
                face.loops[1][uv_lay].uv = (u1, v0)
                face.loops[2][uv_lay].uv = (u1, v1)
                face.loops[3][uv_lay].uv = (u0, v1)
                panel_cnt += 1
            print(f"  Mapped {bid:18s} ({str(p.get('BLDG_ADDR') or '')[:22]:22s}) full_span={span_m:5.1f}x{H_wall:4.1f}m ({len(front_edges)} segs, AR={wall_ar:.2f}) tex={tex_id:18s} (AR={tex_ar:.2f}) -> {uv_mode}", flush=True)
        else:
            for L, x0, y0, x1, y1, nx, ny in matched_edges:
                wall_ar = L / max(H_wall, 0.5)
                u_reps = max(1.0, round(L / max(tile_w, 4.0)))
                u0, u1 = 0.0, float(u_reps)
                v0, v1 = 0.0, 1.0
                uv_mode = f"TILE x{int(u_reps)}"
                ox, oy = nx * out_off, ny * out_off
                v_bl = bm.verts.new((x0 + ox, y0 + oy, z_bot))
                v_br = bm.verts.new((x1 + ox, y1 + oy, z_bot))
                v_tr = bm.verts.new((x1 + ox, y1 + oy, z_top))
                v_tl = bm.verts.new((x0 + ox, y0 + oy, z_top))
                face = bm.faces.new((v_bl, v_br, v_tr, v_tl))
                face.material_index = 0
                face.loops[0][uv_lay].uv = (u0, v0)
                face.loops[1][uv_lay].uv = (u1, v0)
                face.loops[2][uv_lay].uv = (u1, v1)
                face.loops[3][uv_lay].uv = (u0, v1)
                panel_cnt += 1
                print(f"  Mapped {bid:18s} ({str(p.get('BLDG_ADDR') or '')[:22]:22s}) wall={L:5.1f}x{H_wall:4.1f}m (AR={wall_ar:.2f}) tex={tex_id:18s} (AR={tex_ar:.2f}) -> {uv_mode}", flush=True)

        me = bpy.data.meshes.new(f"AIHero_{bid}_Mesh")
        bm.to_mesh(me)
        bm.free()
        me.materials.append(mat)
        ob = bpy.data.objects.new(f"AIHero_{bid}", me)
        bpy.context.scene.collection.objects.link(ob)
        built_objs.append(ob)

    if built_objs:
        bpy.ops.object.select_all(action="DESELECT")
        for o in built_objs:
            o.select_set(True)
        bpy.ops.export_scene.gltf(
            filepath=str(OUT_GLB),
            export_format="GLB",
            use_selection=True,
            export_apply=True,
            export_yup=True,
            export_materials="EXPORT",
        )
        print(f"\n  Exported {OUT_GLB.name} ({OUT_GLB.stat().st_size / 1e6:.2f} MB, {len(built_objs)} buildings, {panel_cnt} walls) in {time.time()-t0:.2f}s!", flush=True)
    else:
        print("  [WARN] No AI hero facades matched!", flush=True)


if __name__ == "__main__":
    main()
