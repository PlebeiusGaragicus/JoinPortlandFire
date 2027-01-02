"""
V16 PHASE 2 — PORTLAND POLICE BUREAU SERT LENCO BEARCAT G3 ARMORED RESCUE VEHICLE
(Blender 5.3 BMesh + NumPy, self-contained; offline sculpting & PBR atlas generation)

Run:
  /Applications/Blender.app/Contents/MacOS/Blender --background --python-exit-code 1 \
      --python scripts/build_v16_ppb_sert_bearcat.py
  Optional 4-view studio Cycles inspection sheet (1024x768 2x2 sheet.png):
      -- --render /tmp/v16_bearcat_sheet

Writes ONLY:
  godot_sim/assets_v4/v15_ppb_sert_bearcat.glb

Coordinate & Scale Contract (Godot space, metres, -Z forward, +Y up, +X curb/right, min_y == 0.000):
  * Exact specs matching godot_sim/scripts/portland_civic_and_agency_fleet.gd:
      size = (W=2.46, H=2.58, L=6.40) m, wheel_r = 0.48 m, wheelbase = 3.85 m, track = 2.10 m
  * Exact required node hierarchy:
      Body, Push_Bumper, Strobe_Red, Strobe_Blue, Wheel_FL, Wheel_FR, Wheel_RL, Wheel_RR
  * Wheel origins sit AT the axle (y = 0.480 m) with local mesh centered on (0, 0, 0) and
    sculpted 37" deep-lugged off-road tread blocks touching ground at exact min_y = 0.000.
  * 2048x2048 Albedo, Normal (OpenGL +Y), ORM (AO/Roughness/Metallic), and Emission PNG atlas
    plus 256x256 RGBA transparent greenish ballistic glazing packed via save->reload->pack.
  * Ballistic glazing material is named "BearCat_Ballistic_Glazing" (avoiding "glass"/"window"
    substrings so portland_civic_and_agency_fleet.gd preserves real-time interior transparency).
"""

import json
import math
import shutil
import struct
import sys
import tempfile
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Euler, Matrix, Vector

sys.dont_write_bytecode = True

# =============================================================================
# 0. PATHS, CLI & EXACT BEARCAT G3 DIMENSIONS
# =============================================================================

REPO = Path(__file__).resolve().parent.parent
OUT = REPO / "godot_sim" / "assets_v4" / "v15_ppb_sert_bearcat.glb"
if "--out" in sys.argv:
    OUT = Path(sys.argv[sys.argv.index("--out") + 1])
RENDER = Path(sys.argv[sys.argv.index("--render") + 1]) if "--render" in sys.argv else None

TMP = Path(tempfile.mkdtemp(prefix="v16_bearcat_", dir="/tmp"))

PI = math.pi
TAU = math.tau
G2B = Matrix(((1, 0, 0, 0), (0, 0, -1, 0), (0, 1, 0, 0), (0, 0, 0, 1)))  # Godot Y-up -> Blender Z-up

# Budget & QA gates
MIN_TRIS = 12000
MAX_TRIS = 16500
MIN_PEAK = 200
ATLAS = 2048

# Exact Portland Civic & Agency Fleet Dimensions (Godot space, metres)
VEH_W = 2.46            # Body/fender width (x in [-1.23, +1.23])
VEH_H = 2.58            # Overall height to comms antenna mast top
VEH_L = 6.40            # Overall length (push bumper -3.20 to rear tactical step +3.20)
HW = VEH_W * 0.5        # 1.23 m
HL = VEH_L * 0.5        # 3.20 m

WHEEL_R = 0.48          # 37" heavy military off-road tire outer lug radius
TIRE_CARCASS_R = 0.454  # Base tire carcass radius beneath 26 mm radial tread blocks
TIRE_HW = 0.175         # 350 mm tire half-width (37x13.5R17)
WHEELBASE = 3.85        # Exact axle-to-axle wheelbase
TRACK = 2.10            # Exact left-to-right wheel center track
WHEEL_X = TRACK * 0.5   # 1.05 m (outer tire face at 1.225 m, flush inside 1.23 m fender flare)
AXLE_F = -1.90          # Front axle Z (-1.90 m; 1.30 m behind front push bumper)
AXLE_R = AXLE_F + WHEELBASE  # +1.95 m (1.25 m ahead of rear step platform)

# Armored hull key longitudinal stations (Z, nose = -Z, rear = +Z)
Z_BUMPER_TIP = -3.20    # Front face of Push_Bumper
Z_NOSE = -2.92          # Sloped front armor fascia / radiator shroud
Z_HOOD_END = -1.16      # Hood rear edge / windshield base cowl
Z_WS_TOP = -0.82        # Windshield top header / armored brow base
Z_REAR_HULL = 2.96      # Twin rear armored doors plane
Z_REAR_STEP = 3.20      # Rear tactical step platform outer edge

# Armored hull key elevations (Y, ground = 0.000)
Y_SKIRT = 0.58          # Lower blast-deflecting tumblehome bottom edge
Y_KNEE = 0.78           # Main vertical lower hull knee (widest armor plane)
Y_BELT = 1.58           # Beltline / start of inward-canted upper ballistic hull
Y_HEADER = 2.16         # Window header / top of canted upper wall
Y_ROOF = 2.30           # Flat armored roof deck

# Armored hull half-widths at key elevations
X_SKIRT = 1.04          # Inward blast-deflecting lower hull
X_BELT = 1.18           # Main armored side wall plane
X_HEADER = 1.05         # Inward-canted ballistic upper wall top
X_ROOF = 0.88           # Chamfered cantrail top edge
X_FENDER = HW           # 1.23 m flared trapezoidal armor fender outer edge

# Trapezoidal wheel arch cutouts: (z_front_bot, z_front_top, z_rear_top, z_rear_bot, y_top)
ARCH_FRONT = (-2.50, -2.24, -1.56, -1.30, 1.08)
ARCH_REAR = (1.35, 1.61, 2.29, 2.55, 1.08)

# Side hull livery UV bounds (maps z in [Z_NOSE, Z_REAR_HULL], y in [Y_SKIRT, Y_ROOF])
LIV_Z0, LIV_Z1 = Z_NOSE, Z_REAR_HULL
LIV_Y0, LIV_Y1 = 0.50, 2.34

FONT_DIR = Path("/System/Library/Fonts/Supplemental")
FONT_BLACK = FONT_DIR / "Arial Black.ttf"
FONT_BOLD = FONT_DIR / "Arial Bold.ttf"


def hull_x(y):
    """Half-width of the faceted BearCat G3 armored hull at elevation y."""
    if y <= Y_SKIRT:
        return X_SKIRT
    if y <= Y_KNEE:
        t = (y - Y_SKIRT) / (Y_KNEE - Y_SKIRT)
        return X_SKIRT + (X_BELT - X_SKIRT) * t
    if y <= Y_BELT:
        return X_BELT
    if y <= Y_HEADER:
        t = (y - Y_BELT) / (Y_HEADER - Y_BELT)
        return X_BELT + (X_HEADER - X_BELT) * t
    if y <= Y_ROOF:
        t = (y - Y_HEADER) / (Y_ROOF - Y_HEADER)
        return X_HEADER + (X_ROOF - X_HEADER) * t
    return X_ROOF


def hex3(s):
    return tuple(int(s[i:i + 2], 16) / 255.0 for i in (1, 3, 5))


# Authentic PPB SERT Tactical Palette
ARMOR_CHARCOAL = hex3("#1B1E24")     # Mil-Spec matte/satin dark charcoal-black CARC armor
ARMOR_DARK = hex3("#13161B")         # Recessed armor crevices & under-skirts
ARMOR_EDGE = hex3("#3B414B")         # Subtle worn metallic steel along weld/plate edges
SILVER_MARKING = hex3("#D5DCE4")     # Subdued tactical silver-white PPB SERT lettering
GOLD_BADGE = hex3("#C7A34F")         # Subdued tactical gold star / badge trim
ROSE_CRIMSON = hex3("#9E252D")       # Portland Rose subdued crimson emblem accent
ROSE_LEAF = hex3("#2E593B")          # Portland Rose muted evergreen leaf accent
DARK_STEEL = hex3("#2A2F37")         # Heavy forged gunmetal steel
RAW_STEEL = hex3("#7C848F")          # Brushed/machined steel bolts, pins, rollers
CHROME_COL = hex3("#DFE5EC")         # Mirror face & projector reflector
TIRE_RUBBER = hex3("#121417")        # Deep matte military tire rubber
RIM_BLACK = hex3("#181B20")          # Hutchinson beadlock matte black alloy
INTERIOR_LINER = hex3("#23272E")     # Tactical sound-deadening armor interior wall
SEAT_CORDURA = hex3("#1D2127")       # Ballistic Cordura upholstery


# =============================================================================
# 1. PROCEDURAL 2048x2048 PBR ATLAS + BALLISTIC GLAZING (save->reload->pack)
# =============================================================================

# Tile regions in the bottom half (y = 1024..2048) of the 2048x2048 atlas: (x0, y0, w, h, world_scale_m)
REGIONS = {
    "armor_plate":    (0,    1024, 512, 256, 1.20),
    "diamond_plate":  (512,  1024, 512, 256, 0.55),
    "rear_livery":    (1024, 1024, 512, 256, 1.00),
    "hood_livery":    (1536, 1024, 512, 256, 1.00),
    "dark_steel":     (0,    1280, 256, 256, 0.60),
    "raw_steel":      (256,  1280, 256, 256, 0.45),
    "chrome":         (512,  1280, 256, 256, 0.40),
    "tire_tread":     (768,  1280, 256, 256, 0.40),
    "beadlock_rim":   (1024, 1280, 256, 256, 0.45),
    "grille_mesh":    (1280, 1280, 256, 256, 0.45),
    "interior_wall":  (1536, 1280, 256, 256, 0.70),
    "seat_cordura":   (1792, 1280, 256, 256, 0.45),
    "headlight":      (0,    1536, 256, 256, 1.00),
    "amber_lamp":     (256,  1536, 256, 256, 1.00),
    "red_tail":       (512,  1536, 256, 256, 1.00),
    "floodlight":     (768,  1536, 256, 256, 1.00),
    "dash_cluster":   (1024, 1536, 512, 256, 1.00),
    "plate":          (1536, 1536, 256, 256, 1.00),
    "mudflap_rubber": (1792, 1536, 256, 256, 0.45),
    "rose_emblem":    (0,    1792, 512, 256, 1.00),
    "red_strobe_ref": (512,  1792, 512, 256, 1.00),
    "blue_strobe_ref":(1024, 1792, 512, 256, 1.00),
    "chassis_grime":  (1536, 1792, 512, 256, 0.90),
}

_FONT_CACHE = {}


def _load_font(path):
    key = str(path)
    if key not in _FONT_CACHE:
        try:
            _FONT_CACHE[key] = bpy.data.fonts.load(key)
        except RuntimeError:
            _FONT_CACHE[key] = False
    return _FONT_CACHE[key] or None


def _text_triangles(s, font_path, res=5):
    """Triangulates Blender font text centered at origin in XY plane."""
    cu = bpy.data.curves.new("tmp_txt", "FONT")
    cu.body = s
    cu.size = 1.0
    cu.resolution_u = res
    fnt = _load_font(font_path)
    if fnt is not None:
        cu.font = fnt
    ob = bpy.data.objects.new("tmp_txt", cu)
    bpy.context.scene.collection.objects.link(ob)
    bpy.context.view_layer.update()
    ev = ob.evaluated_get(bpy.context.evaluated_depsgraph_get())
    me = ev.to_mesh()
    me.calc_loop_triangles()
    v = np.array([p.co[:] for p in me.vertices], dtype=np.float64).reshape(-1, 3)
    t = np.array([lt.vertices[:] for lt in me.loop_triangles], dtype=np.int64).reshape(-1, 3)
    ev.to_mesh_clear()
    bpy.data.objects.remove(ob)
    bpy.data.curves.remove(cu)
    if len(v) == 0:
        return np.zeros((0, 3)), np.zeros((0, 3), dtype=np.int64)
    lo, hi = v.min(0), v.max(0)
    v[:, :2] -= 0.5 * (lo[:2] + hi[:2])
    return v, t


def raster_text_aa(shape_hw, s, cx, cy, font_path, width=None, height=None, ss=2):
    """Anti-aliased text alpha mask (0..1) centered at pixel (cx, cy)."""
    H, W = shape_hw
    v, t = _text_triangles(s, font_path, res=6)
    if len(v) == 0 or len(t) == 0:
        return np.zeros((H, W), dtype=np.float64)
    ext = v.max(0) - v.min(0)
    k = min((width / max(ext[0], 1e-6)) if width else 1e9,
            (height / max(ext[1], 1e-6)) if height else 1e9)
    Hs, Ws = H * ss, W * ss
    px = (cx + v[:, 0] * k) * ss
    py = (cy - v[:, 1] * k) * ss
    m = np.zeros((Hs, Ws), dtype=bool)
    for a, b, c in t:
        xs = px[[a, b, c]]
        ys = py[[a, b, c]]
        x0 = max(int(xs.min()), 0)
        x1 = min(int(xs.max()) + 2, Ws)
        y0 = max(int(ys.min()), 0)
        y1 = min(int(ys.max()) + 2, Hs)
        if x1 <= x0 or y1 <= y0:
            continue
        gx, gy = np.meshgrid(np.arange(x0, x1) + 0.5, np.arange(y0, y1) + 0.5)
        e0 = (xs[1] - xs[0]) * (gy - ys[0]) - (ys[1] - ys[0]) * (gx - xs[0])
        e1 = (xs[2] - xs[1]) * (gy - ys[1]) - (ys[2] - ys[1]) * (gx - xs[1])
        e2 = (xs[0] - xs[2]) * (gy - ys[2]) - (ys[0] - ys[2]) * (gx - xs[2])
        inside = ((e0 >= 0) & (e1 >= 0) & (e2 >= 0)) | ((e0 <= 0) & (e1 <= 0) & (e2 <= 0))
        m[y0:y1, x0:x1] |= inside
    return m.reshape(H, ss, W, ss).mean(axis=(1, 3))


def _smoothstep(a, b, x):
    t = np.clip((x - a) / (b - a), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _mix_rgb(img, col, mask):
    m = np.clip(mask, 0.0, 1.0)[..., None]
    img[:] = img * (1.0 - m) + np.array(col, dtype=np.float64) * m


def _periodic_noise(h, w, fy, fx, seed):
    rng = np.random.default_rng(seed)
    spec = np.fft.rfft2(rng.standard_normal((h, w)))
    ky = np.fft.fftfreq(h)[:, None] * (h / max(fy, 1.0))
    kx = np.fft.rfftfreq(w)[None, :] * (w / max(fx, 1.0))
    spec *= np.exp(-2.0 * (ky * ky + kx * kx))
    spec[0, 0] = 0.0
    out = np.fft.irfft2(spec, s=(h, w))
    return out / max(float(out.std()), 1e-8)


def _fbm_rect(h, w, freqs, seed):
    acc = np.zeros((h, w), dtype=np.float64)
    wt = 0.0
    for i, (fy, fx) in enumerate(freqs):
        weight = 0.5 ** i
        acc += weight * _periodic_noise(h, w, fy, fx, seed + i * 31)
        wt += weight
    return acc / max(wt, 1e-8)


def _draw_portland_rose_shield(alb, ro, me, ht, cx, cy, r_px):
    """Paints an authentic subdued PPB SERT tactical shield + Portland Rose emblem at (cx, cy)."""
    H, W, _ = alb.shape
    y0, y1 = max(0, int(cy - r_px * 1.45)), min(H, int(cy + r_px * 1.45))
    x0, x1 = max(0, int(cx - r_px * 1.45)), min(W, int(cx + r_px * 1.45))
    yy, xx = np.mgrid[y0:y1, x0:x1].astype(np.float64) + 0.5
    dx = (xx - cx) / r_px
    dy = (yy - cy) / r_px
    rad = np.hypot(dx, dy)
    ang = np.arctan2(dy, dx)

    # Shield silhouette: flat top shoulders curving to pointed tactical base
    half_w = np.where(dy < 0.0, 0.92 - 0.08 * np.abs(dy), 0.92 * np.clip(1.0 - (dy / 1.18) ** 1.75, 0.0, 1.0))
    in_shield = (dy > -0.96) & (dy < 1.15) & (np.abs(dx) < half_w)
    border_w = half_w - 0.10
    in_inner = (dy > -0.84) & (dy < 1.02) & (np.abs(dx) < border_w)
    shield_rim = in_shield & (~in_inner)

    sub_alb = alb[y0:y1, x0:x1]
    sub_ro = ro[y0:y1, x0:x1]
    sub_me = me[y0:y1, x0:x1]
    sub_ht = ht[y0:y1, x0:x1]

    # Shield dark obsidian interior + crisp silver-gold tactical rim
    _mix_rgb(sub_alb, (0.07, 0.09, 0.12), in_inner.astype(np.float64))
    _mix_rgb(sub_alb, GOLD_BADGE, shield_rim.astype(np.float64) * 0.92)
    sub_ro[shield_rim] = 0.28
    sub_me[shield_rim] = 0.72
    sub_ht[shield_rim] += 0.30

    # Stylized 5-petal Portland Rose inside the shield center
    ry = dy - 0.06
    rr = np.hypot(dx, ry)
    ra = np.arctan2(ry, dx)
    # 5 dark green sepals peeking behind outer petals
    sepal = (rr < 0.56 + 0.13 * np.cos(5.0 * (ra + PI / 5.0))) & (rr > 0.34)
    _mix_rgb(sub_alb, ROSE_LEAF, (sepal & in_inner).astype(np.float64) * 0.90)
    # Outer 5 rose petals (Portland Rose crimson-silver)
    outer_r = 0.44 + 0.11 * np.cos(5.0 * ra)
    outer_p = (rr < outer_r) & (rr > 0.19)
    petal_seam = np.abs(np.sin(2.5 * ra)) < 0.14
    _mix_rgb(sub_alb, ROSE_CRIMSON, (outer_p & in_inner).astype(np.float64))
    _mix_rgb(sub_alb, SILVER_MARKING, (outer_p & petal_seam & in_inner).astype(np.float64) * 0.45)
    # Inner 5 rose petals
    inner_r = 0.24 + 0.06 * np.cos(5.0 * (ra + PI / 5.0))
    inner_p = (rr < inner_r) & (rr > 0.08)
    _mix_rgb(sub_alb, (0.78, 0.24, 0.28), (inner_p & in_inner).astype(np.float64))
    # Rose gold stamen center
    core = rr <= 0.10
    _mix_rgb(sub_alb, GOLD_BADGE, core.astype(np.float64))
    sub_ht[outer_p | inner_p] += 0.18
    sub_ro[outer_p | inner_p] = 0.34

    # Upper banner text inside shield ("PPB")
    m_ppb = raster_text_aa((y1 - y0, x1 - x0), "PPB", cx - x0, cy - y0 - r_px * 0.58,
                           FONT_BLACK, width=r_px * 1.15, height=r_px * 0.30, ss=2)
    _mix_rgb(sub_alb, SILVER_MARKING, m_ppb * in_inner)
    # Lower banner text ("SERT")
    m_st = raster_text_aa((y1 - y0, x1 - x0), "SERT", cx - x0, cy - y0 + r_px * 0.72,
                          FONT_BLACK, width=r_px * 0.92, height=r_px * 0.24, ss=2)
    _mix_rgb(sub_alb, SILVER_MARKING, m_st * in_inner)


def _paint_side_livery_strip(is_right):
    """Generates a 2048x512 PBR strip (albedo, height, rough, metal) for one side of the BearCat G3.
    Left-to-right pixel coordinate reads forward-to-back on Right (+X) and back-to-forward on Left (-X)
    so every marking reads left-to-right naturally from the street on BOTH sides."""
    H, W = 512, 2048
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float64) + 0.5
    u = xx / W
    # World z corresponding to pixel column x
    z = (LIV_Z0 + u * (LIV_Z1 - LIV_Z0)) if not is_right else (LIV_Z1 - u * (LIV_Z1 - LIV_Z0))
    y = LIV_Y1 - (yy / H) * (LIV_Y1 - LIV_Y0)

    # Base Mil-Spec matte/satin tactical charcoal armor finish with micro-pebble stipple & subtle grime
    coarse = _fbm_rect(H, W, ((6.0, 20.0), (16.0, 56.0)), 401 if is_right else 409)
    fine = _periodic_noise(H, W, 64.0, 220.0, 419 if is_right else 427)
    alb = np.ones((H, W, 3), dtype=np.float64) * np.array(ARMOR_CHARCOAL)
    alb *= (1.0 + 0.065 * coarse + 0.025 * fine)[..., None]

    ht = 0.08 * fine + 0.06 * coarse
    ro = np.clip(0.46 + 0.07 * coarse - 0.02 * fine, 0.30, 0.72)
    me = np.clip(0.18 + 0.04 * coarse, 0.08, 0.34)

    # Subtle lower-body road grime & rain-streak weathering along rocker/skirt
    grime = _smoothstep(0.95, 0.54, y) * (0.45 + 0.55 * np.clip(0.5 + 0.5 * coarse, 0.0, 1.0))
    _mix_rgb(alb, (0.14, 0.145, 0.14), grime * 0.42)
    ro = np.clip(ro + grime * 0.24, 0.25, 0.88)
    me = np.clip(me * (1.0 - 0.6 * grime), 0.02, 0.34)

    # Welded armor plate seams (vertical joints + beltline horizontal weld seam) with metallic edge wear
    seam_zs = (-1.16, -0.06, 0.92, 1.92, 2.86)
    for zs in seam_zs:
        dz = np.abs(z - zs)
        groove = (dz < 0.008) & (y > 0.60) & (y < 2.26)
        wear = (dz >= 0.008) & (dz < 0.024) & (y > 0.62) & (y < 2.24)
        _mix_rgb(alb, ARMOR_DARK, groove.astype(np.float64) * 0.85)
        _mix_rgb(alb, ARMOR_EDGE, wear.astype(np.float64) * 0.32)
        ht[groove] -= 0.45
        ht[wear] += 0.10
        ro[wear] = np.minimum(ro[wear], 0.32)
        me[wear] = np.maximum(me[wear], 0.48)

    # Beltline horizontal armor weld seam + subtle cantrail crease highlight
    for ys, w_edge in ((Y_BELT, 0.35), (Y_KNEE, 0.28), (Y_HEADER, 0.25)):
        dy = np.abs(y - ys)
        groove = dy < 0.007
        edge = (dy >= 0.007) & (dy < 0.022)
        _mix_rgb(alb, ARMOR_DARK, groove.astype(np.float64) * 0.75)
        _mix_rgb(alb, ARMOR_EDGE, edge.astype(np.float64) * w_edge)
        ht[groove] -= 0.35
        ro[edge] = np.minimum(ro[edge], 0.34)
        me[edge] = np.maximum(me[edge], 0.42)

    # Subtle tactical matte-grey reflective chevron accent stripe along lower-mid flank (z in [-1.05, +2.82])
    stripe_mask = (np.abs(y - 1.00) < 0.022) & (z > -1.06) & (z < 2.84)
    _mix_rgb(alb, (0.32, 0.36, 0.41), stripe_mask.astype(np.float64) * 0.72)
    ro[stripe_mask] = 0.26

    # Helper: convert world (z, y) to pixel (px, py) on this strip
    def zy_to_px(zw, yw):
        uu = (zw - LIV_Z0) / (LIV_Z1 - LIV_Z0) if not is_right else (LIV_Z1 - zw) / (LIV_Z1 - LIV_Z0)
        vv = (LIV_Y1 - yw) / (LIV_Y1 - LIV_Y0)
        return uu * W, vv * H

    # 1. Portland Police Bureau SERT Shield + Portland Rose Emblem on front armored cab door (z = -0.60, y = 1.24)
    ex, ey = zy_to_px(-0.60, 1.24)
    _draw_portland_rose_shield(alb, ro, me, ht, ex, ey, r_px=54.0)

    # 2. Crisp subdued silver-white "PORTLAND POLICE" across mid armored flank (y = 1.28, unobstructed below gun ports!)
    px_pp, py_pp = zy_to_px(0.84, 1.27)
    m_pp = raster_text_aa((H, W), "PORTLAND POLICE", px_pp, py_pp, FONT_BLACK, width=540.0, height=58.0, ss=2)
    _mix_rgb(alb, SILVER_MARKING, m_pp * 0.94)
    ro = np.where(m_pp > 0.2, 0.24, ro)
    me = np.where(m_pp > 0.2, 0.22, me)

    # 3. Subdued tactical sub-line "SPECIAL EMERGENCY REACTION TEAM" right beneath PORTLAND POLICE
    px_sub, py_sub = zy_to_px(0.84, 1.12)
    m_sub = raster_text_aa((H, W), "SPECIAL EMERGENCY REACTION TEAM", px_sub, py_sub, FONT_BOLD, width=520.0, height=20.0, ss=2)
    _mix_rgb(alb, (0.68, 0.72, 0.78), m_sub * 0.88)

    # 4. Bold tactical "SERT" + unit badge "UNIT 901" on rear quarter armor panel (z = +2.18, y = 1.24)
    px_sert, py_sert = zy_to_px(2.18, 1.25)
    m_sert = raster_text_aa((H, W), "SERT", px_sert, py_sert, FONT_BLACK, width=225.0, height=64.0, ss=2)
    _mix_rgb(alb, SILVER_MARKING, m_sert * 0.95)
    ro = np.where(m_sert > 0.2, 0.24, ro)

    px_u, py_u = zy_to_px(2.18, 1.11)
    m_u = raster_text_aa((H, W), "UNIT 901  •  PPB", px_u, py_u, FONT_BOLD, width=185.0, height=20.0, ss=2)
    _mix_rgb(alb, GOLD_BADGE, m_u * 0.90)

    # 5. Small tactical unit stencil "SERT-1" on front hood flank (z = -2.05, y = 1.26)
    px_h, py_h = zy_to_px(-1.90, 1.27)
    m_h = raster_text_aa((H, W), "SERT-1", px_h, py_h, FONT_BLACK, width=118.0, height=28.0, ss=2)
    _mix_rgb(alb, SILVER_MARKING, m_h * 0.86)

    return alb, ht, ro, me


def _make_region_tile(key, w, h):
    """Generates (albedo, height, rough, metal, emission) arrays of shape (h, w, ...)."""
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float64) + 0.5
    u = xx / w
    v = yy / h
    alb = np.full((h, w, 3), 0.20, dtype=np.float64)
    ht = np.zeros((h, w), dtype=np.float64)
    ro = np.full((h, w), 0.50, dtype=np.float64)
    me = np.zeros((h, w), dtype=np.float64)
    emi = np.zeros((h, w, 3), dtype=np.float64)

    if key == "armor_plate":
        coarse = _fbm_rect(h, w, ((5.0, 10.0), (14.0, 28.0)), 101)
        fine = _periodic_noise(h, w, 52.0, 104.0, 103)
        alb[:] = np.array(ARMOR_CHARCOAL) * (1.0 + 0.07 * coarse + 0.03 * fine)[..., None]
        ht[:] = 0.09 * fine + 0.07 * coarse
        ro[:] = np.clip(0.46 + 0.08 * coarse, 0.30, 0.68)
        me[:] = np.clip(0.20 + 0.05 * coarse, 0.10, 0.35)
        # Subtle panel weld seam & edge highlight
        seam = (np.abs(u - 0.5) < 0.005) | (np.abs(v - 0.5) < 0.009)
        wear = ((np.abs(u - 0.5) < 0.016) | (np.abs(v - 0.5) < 0.024)) & (~seam)
        _mix_rgb(alb, ARMOR_DARK, seam.astype(np.float64) * 0.75)
        _mix_rgb(alb, ARMOR_EDGE, wear.astype(np.float64) * 0.28)
        ht[seam] -= 0.40
        ro[wear] = 0.30
        me[wear] = 0.48
        return alb, ht, ro, me, emi

    if key == "diamond_plate":
        # Heavy tactical raised steel tread plate (alternating 45-deg diamond lozenges)
        gx, gy = u * 16.0, v * 8.0
        cell_x, cell_y = np.floor(gx), np.floor(gy)
        fx, fy = (gx % 1.0) - 0.5, (gy % 1.0) - 0.5
        alt = ((cell_x + cell_y) % 2) == 0
        # Rotate +/- 45 deg per alternating cell
        a = np.where(alt, (fx + fy) * 0.7071, (fx - fy) * 0.7071)
        b = np.where(alt, (-fx + fy) * 0.7071, (fx + fy) * 0.7071)
        loz = np.clip(1.0 - ((a / 0.36) ** 2 + (b / 0.11) ** 2), 0.0, 1.0)
        loz = np.power(loz, 0.55)
        noise = _periodic_noise(h, w, 24.0, 48.0, 107)
        base_c = np.array((0.15, 0.17, 0.20))
        hi_c = np.array((0.40, 0.44, 0.49))
        alb[:] = base_c + (hi_c - base_c) * loz[..., None] + 0.015 * noise[..., None]
        ht[:] = 0.85 * loz + 0.05 * noise
        ro[:] = np.clip(0.54 - 0.24 * loz, 0.24, 0.65)
        me[:] = np.clip(0.65 + 0.25 * loz, 0.55, 0.94)
        return alb, ht, ro, me, emi

    if key == "rear_livery":
        coarse = _fbm_rect(h, w, ((5.0, 10.0), (14.0, 28.0)), 111)
        alb[:] = np.array(ARMOR_CHARCOAL) * (1.0 + 0.06 * coarse)[..., None]
        ht[:] = 0.06 * coarse
        ro[:] = np.clip(0.46 + 0.06 * coarse, 0.32, 0.66)
        me[:] = 0.20
        # Center door split seam
        seam = np.abs(u - 0.5) < 0.008
        _mix_rgb(alb, ARMOR_DARK, seam.astype(np.float64) * 0.9)
        ht[seam] -= 0.55
        # Left door: PORTLAND POLICE / SERT
        m1 = raster_text_aa((h, w), "PORTLAND", w * 0.25, h * 0.34, FONT_BLACK, width=w * 0.40, height=h * 0.18, ss=2)
        m2 = raster_text_aa((h, w), "POLICE", w * 0.25, h * 0.56, FONT_BLACK, width=w * 0.34, height=h * 0.18, ss=2)
        _mix_rgb(alb, SILVER_MARKING, np.maximum(m1, m2) * 0.94)
        # Right door: SERT + UNIT 901
        m3 = raster_text_aa((h, w), "SERT", w * 0.75, h * 0.36, FONT_BLACK, width=w * 0.36, height=h * 0.26, ss=2)
        m4 = raster_text_aa((h, w), "UNIT 901", w * 0.75, h * 0.64, FONT_BOLD, width=w * 0.30, height=h * 0.14, ss=2)
        _mix_rgb(alb, SILVER_MARKING, m3 * 0.94)
        _mix_rgb(alb, GOLD_BADGE, m4 * 0.92)
        # Bottom subdued tactical warning bar
        m5 = raster_text_aa((h, w), "KEEP BACK 100 FT", w * 0.25, h * 0.80, FONT_BOLD, width=w * 0.36, height=h * 0.09, ss=2)
        _mix_rgb(alb, (0.72, 0.76, 0.80), m5 * 0.82)
        return alb, ht, ro, me, emi

    if key == "hood_livery":
        coarse = _fbm_rect(h, w, ((5.0, 10.0), (14.0, 28.0)), 115)
        alb[:] = np.array(ARMOR_CHARCOAL) * (1.0 + 0.06 * coarse)[..., None]
        ht[:] = 0.06 * coarse
        ro[:] = 0.48
        me[:] = 0.18
        # Aerial roof ID "PPB  SERT 901" for helicopter/drone visibility!
        m1 = raster_text_aa((h, w), "PPB  SERT", w * 0.50, h * 0.38, FONT_BLACK, width=w * 0.78, height=h * 0.34, ss=2)
        m2 = raster_text_aa((h, w), "901", w * 0.50, h * 0.74, FONT_BLACK, width=w * 0.42, height=h * 0.26, ss=2)
        _mix_rgb(alb, (0.64, 0.69, 0.75), np.maximum(m1, m2) * 0.80)
        return alb, ht, ro, me, emi

    if key == "dark_steel":
        n = _fbm_rect(h, w, ((8.0, 8.0), (28.0, 28.0)), 121)
        brush = _periodic_noise(h, w, 6.0, 90.0, 123)
        alb[:] = np.array(DARK_STEEL) * (1.0 + 0.08 * n + 0.03 * brush)[..., None]
        ht[:] = 0.08 * brush + 0.05 * n
        ro[:] = np.clip(0.36 + 0.08 * n, 0.22, 0.54)
        me[:] = 0.82
        return alb, ht, ro, me, emi

    if key == "raw_steel":
        brush = _periodic_noise(h, w, 5.0, 100.0, 127)
        alb[:] = np.array(RAW_STEEL) * (1.0 + 0.05 * brush)[..., None]
        ht[:] = 0.06 * brush
        ro[:] = np.clip(0.26 + 0.05 * brush, 0.14, 0.40)
        me[:] = 0.92
        return alb, ht, ro, me, emi

    if key == "chrome":
        alb[:] = np.array(CHROME_COL)
        ro[:] = 0.06
        me[:] = 1.00
        return alb, ht, ro, me, emi

    if key == "tire_tread":
        n = _fbm_rect(h, w, ((12.0, 12.0), (48.0, 48.0)), 131)
        sip = np.sin(TAU * u * 12.0) * 0.5 + 0.5
        alb[:] = np.array(TIRE_RUBBER) * (1.0 + 0.12 * n + 0.06 * sip)[..., None]
        ht[:] = 0.16 * sip + 0.10 * n
        ro[:] = np.clip(0.86 + 0.06 * n, 0.76, 0.95)
        me[:] = 0.0
        return alb, ht, ro, me, emi

    if key == "beadlock_rim":
        n = _periodic_noise(h, w, 24.0, 24.0, 137)
        alb[:] = np.array(RIM_BLACK) * (1.0 + 0.06 * n)[..., None]
        ht[:] = 0.04 * n
        ro[:] = np.clip(0.32 + 0.05 * n, 0.22, 0.46)
        me[:] = 0.68
        return alb, ht, ro, me, emi

    if key == "grille_mesh":
        # Heavy ballistic steel perforated mesh / louvered armor radiator grille
        bars_y = (np.sin(TAU * v * 14.0) > 0.15)
        bars_x = (np.sin(TAU * u * 10.0) > 0.68)
        solid = bars_y | bars_x
        alb[:] = np.where(solid[..., None], np.array((0.20, 0.22, 0.26)), np.array((0.025, 0.028, 0.032)))
        ht[:] = np.where(solid, 0.65, -0.35)
        ro[:] = np.where(solid, 0.36, 0.85)
        me[:] = np.where(solid, 0.78, 0.10)
        return alb, ht, ro, me, emi

    if key == "interior_wall":
        # Sound-deadening quilted ballistic interior wall with subtle tactical MOLLE rib lines
        rib = (np.abs((v * 10.0) % 1.0 - 0.5) < 0.08).astype(np.float64)
        n = _fbm_rect(h, w, ((10.0, 10.0), (36.0, 36.0)), 141)
        alb[:] = np.array(INTERIOR_LINER) * (1.0 + 0.07 * n - 0.15 * rib)[..., None]
        ht[:] = 0.08 * n - 0.25 * rib
        ro[:] = 0.78
        me[:] = 0.06
        return alb, ht, ro, me, emi

    if key == "seat_cordura":
        weave = 0.5 + 0.5 * np.sin(TAU * xx / 4.0) * np.sin(TAU * yy / 4.0)
        pleat = np.abs(np.sin(PI * v * 6.0))
        alb[:] = np.array(SEAT_CORDURA) * (0.88 + 0.14 * pleat + 0.06 * weave)[..., None]
        ht[:] = 0.35 * pleat + 0.08 * weave
        ro[:] = 0.84
        me[:] = 0.0
        return alb, ht, ro, me, emi

    if key == "headlight":
        # High-intensity LED projector optic with bright white-blue center & dark bezel edge
        d = np.hypot(u - 0.5, v - 0.5) * 2.0
        ring = np.exp(-((d - 0.72) / 0.09) ** 2)
        core = np.exp(-(d / 0.45) ** 2)
        col = np.array((0.92, 0.96, 1.00))
        bezel = np.array((0.10, 0.12, 0.15))
        t = np.clip(core * 0.95 + ring * 0.65, 0.0, 1.0)
        alb[:] = bezel * (1.0 - t[..., None]) + col * t[..., None]
        alb[d > 0.92] = (0.08, 0.09, 0.11)
        emi[:] = col * np.clip(core * 0.95 + ring * 0.55, 0.0, 1.0)[..., None]
        ro[:] = 0.08
        me[:] = 0.25
        return alb, ht, ro, me, emi

    if key == "amber_lamp":
        ribs = 0.82 + 0.18 * np.sin(TAU * u * 10.0)
        glow = np.exp(-((u - 0.5) / 0.36) ** 2 - ((v - 0.5) / 0.36) ** 2)
        col = np.array((1.0, 0.62, 0.08))
        alb[:] = np.clip(col * (0.48 + 0.52 * glow * ribs)[..., None], 0.0, 1.0)
        emi[:] = np.clip(col * (0.55 + 0.45 * glow)[..., None], 0.0, 1.0)
        ht[:] = 0.25 * ribs
        ro[:] = 0.14
        me[:] = 0.05
        return alb, ht, ro, me, emi

    if key == "red_tail":
        dot = (np.sin(TAU * u * 8.0) > -0.1) & (np.sin(TAU * v * 8.0) > -0.1)
        glow = np.exp(-((u - 0.5) / 0.42) ** 2 - ((v - 0.5) / 0.42) ** 2)
        col = np.array((0.92, 0.08, 0.09))
        alb[:] = col * (0.35 + 0.45 * glow + 0.20 * dot)[..., None]
        emi[:] = col * (0.40 + 0.50 * glow * dot)[..., None]
        ro[:] = 0.14
        me[:] = 0.05
        return alb, ht, ro, me, emi

    if key == "floodlight":
        # 3x2 grid of intense white tactical LED emitters inside a dark housing
        dx = np.abs(((u * 3.0) % 1.0) - 0.5)
        dy = np.abs(((v * 2.0) % 1.0) - 0.5)
        d = np.hypot(dx, dy)
        led = np.exp(-(d / 0.24) ** 2)
        col = np.array((0.96, 0.98, 1.0))
        alb[:] = np.array((0.12, 0.14, 0.16)) * (1.0 - led[..., None]) + col * led[..., None]
        emi[:] = col * (led * 0.95)[..., None]
        ro[:] = 0.10
        me[:] = 0.30
        return alb, ht, ro, me, emi

    if key == "dash_cluster":
        # Tactical cockpit dash gauges (left) + glowing cyan/green MDT tactical map screen (right)
        alb[:] = np.array((0.05, 0.06, 0.07))
        ro[:] = 0.22
        # Twin analog dials on left half
        for cx in (0.14, 0.33):
            d = np.hypot((u - cx) * 2.0, v - 0.50)
            ring = np.abs(d - 0.24) < 0.025
            ticks = (np.abs(d - 0.19) < 0.03) & (np.sin(np.arctan2(v - 0.5, (u - cx) * 2.0) * 14.0) > 0.3)
            _mix_rgb(alb, (0.45, 0.85, 0.95), ring.astype(np.float64))
            _mix_rgb(alb, (0.95, 0.98, 1.0), ticks.astype(np.float64))
            _mix_rgb(emi, (0.35, 0.78, 0.95), (ring | ticks).astype(np.float64) * 0.85)
        # Glowing tactical MDT screen on right half
        scr = (u > 0.52) & (u < 0.95) & (v > 0.14) & (v < 0.86)
        grid_m = scr & ((np.abs((u * 18.0) % 1.0 - 0.5) < 0.05) | (np.abs((v * 10.0) % 1.0 - 0.5) < 0.06))
        _mix_rgb(alb, (0.06, 0.20, 0.26), scr.astype(np.float64))
        _mix_rgb(alb, (0.20, 0.78, 0.72), grid_m.astype(np.float64))
        _mix_rgb(emi, (0.10, 0.42, 0.48), scr.astype(np.float64) * 0.65)
        _mix_rgb(emi, (0.32, 0.92, 0.84), grid_m.astype(np.float64) * 0.90)
        return alb, ht, ro, me, emi

    if key == "plate":
        # Authentic Oregon Publicly Owned exempt plate "E 94210"
        alb[:] = np.array((0.76, 0.85, 0.91))
        ridge = 0.62 - 0.08 * np.abs(np.sin(u * 8.0)) - 0.10 * np.exp(-((u - 0.5) / 0.18) ** 2)
        _mix_rgb(alb, (0.56, 0.70, 0.80), (v > ridge).astype(np.float64))
        m_or = raster_text_aa((h, w), "OREGON", w * 0.5, h * 0.16, FONT_BOLD, width=w * 0.48, height=h * 0.15, ss=2)
        m_no = raster_text_aa((h, w), "E 94210", w * 0.5, h * 0.54, FONT_BLACK, width=w * 0.86, height=h * 0.42, ss=2)
        m_ex = raster_text_aa((h, w), "PUBLICLY OWNED", w * 0.5, h * 0.86, FONT_BOLD, width=w * 0.72, height=h * 0.10, ss=2)
        _mix_rgb(alb, (0.04, 0.09, 0.24), np.maximum(np.maximum(m_or, m_no), m_ex))
        ro[:] = 0.34
        me[:] = 0.18
        return alb, ht, ro, me, emi

    if key == "mudflap_rubber":
        ribs = 0.5 + 0.5 * np.sin(TAU * v * 16.0)
        alb[:] = np.array((0.085, 0.090, 0.096)) * (0.85 + 0.20 * ribs)[..., None]
        ht[:] = 0.22 * ribs
        ro[:] = 0.90
        me[:] = 0.0
        return alb, ht, ro, me, emi

    if key == "rose_emblem":
        alb[:] = np.array(ARMOR_CHARCOAL)
        ro[:] = 0.46
        me[:] = 0.20
        _draw_portland_rose_shield(alb, ro, me, ht, w * 0.50, h * 0.50, r_px=96.0)
        return alb, ht, ro, me, emi

    if key == "red_strobe_ref":
        ribs = 0.78 + 0.22 * np.sin(TAU * u * 16.0)
        alb[:] = np.array((0.96, 0.08, 0.08)) * ribs[..., None]
        emi[:] = np.array((1.0, 0.08, 0.06)) * ribs[..., None]
        ro[:] = 0.12
        return alb, ht, ro, me, emi

    if key == "blue_strobe_ref":
        ribs = 0.78 + 0.22 * np.sin(TAU * u * 16.0)
        alb[:] = np.array((0.08, 0.36, 1.0)) * ribs[..., None]
        emi[:] = np.array((0.10, 0.42, 1.0)) * ribs[..., None]
        ro[:] = 0.12
        return alb, ht, ro, me, emi

    # chassis_grime: weathered underbody steel/bituminous coating
    n = _fbm_rect(h, w, ((6.0, 12.0), (20.0, 40.0)), 151)
    alb[:] = np.array((0.10, 0.108, 0.118)) * (1.0 + 0.15 * n)[..., None]
    ht[:] = 0.12 * n
    ro[:] = np.clip(0.74 + 0.10 * n, 0.55, 0.92)
    me[:] = 0.35
    return alb, ht, ro, me, emi


def _height_to_normal_ao(ht, strength=0.75):
    """Computes OpenGL +Y tangent-space normal map and micro-AO for a region without boundary bleed."""
    dx = np.zeros_like(ht)
    dy = np.zeros_like(ht)
    dx[:, 1:-1] = (ht[:, 2:] - ht[:, :-2]) * 0.5 * strength
    dy[1:-1, :] = (ht[2:, :] - ht[:-2, :]) * 0.5 * strength
    nrm = np.dstack([-dx, dy, np.ones_like(ht)])
    nrm = nrm / np.linalg.norm(nrm, axis=2, keepdims=True)
    nrm = nrm * 0.5 + 0.5
    blur = ht.copy()
    blur[2:-2, 2:-2] = 0.25 * (ht[:-4, 2:-2] + ht[4:, 2:-2] + ht[2:-2, :-4] + ht[2:-2, 4:])
    ao = np.clip(1.0 - 0.55 * np.clip(blur - ht, 0.0, 1.0), 0.55, 1.0)
    return nrm, ao


def packed_image(name, rgb, is_data):
    """Blender 5.3 PBR pack workflow: save -> reload -> pack (guarantees zero black PNGs)."""
    path = TMP / f"{name}.png"
    h, w, _ = rgb.shape
    gen = bpy.data.images.new(name + "_gen", w, h, alpha=False)
    px = np.ones((h, w, 4), dtype=np.float32)
    px[..., :3] = np.flipud(np.clip(rgb, 0.0, 1.0))
    gen.pixels.foreach_set(px.ravel())
    gen.update()
    gen.filepath_raw = str(path)
    gen.file_format = "PNG"
    gen.save()
    bpy.data.images.remove(gen)

    img = bpy.data.images.load(str(path))
    img.name = name
    if is_data:
        img.colorspace_settings.name = "Non-Color"
    img.pack()
    return img


def packed_rgba(name, rgba):
    """save -> reload -> pack for RGBA transparent ballistic glazing."""
    path = TMP / f"{name}.png"
    h, w, _ = rgba.shape
    gen = bpy.data.images.new(name + "_gen", w, h, alpha=True)
    gen.alpha_mode = "STRAIGHT"
    gen.pixels.foreach_set(np.flipud(np.clip(rgba, 0.0, 1.0)).astype(np.float32).ravel())
    gen.update()
    gen.filepath_raw = str(path)
    gen.file_format = "PNG"
    gen.save()
    bpy.data.images.remove(gen)

    img = bpy.data.images.load(str(path))
    img.name = name
    img.alpha_mode = "STRAIGHT"
    img.pack()
    return img


def build_ballistic_glazing_rgba():
    """256x256 thick greenish-tinted ballistic polycarbonate/glass (Alpha ~0.38, dark bonded edge)."""
    n = 256
    yy, xx = np.mgrid[0:n, 0:n].astype(np.float64) + 0.5
    u, v = xx / n, 1.0 - yy / n
    # Subtle diagonal sky sheen so armored glass reads immediately from any angle
    d = u * 0.80 - v * 0.55
    sheen = (0.75 * _smoothstep(-0.04, 0.04, d) * _smoothstep(0.22, 0.14, d)
             + 0.35 * _smoothstep(0.28, 0.31, d) * _smoothstep(0.38, 0.34, d)) * (0.4 + 0.6 * v)
    edge = _smoothstep(0.055, 0.020, np.minimum(np.minimum(u, 1.0 - u), np.minimum(v, 1.0 - v)))
    rgba = np.zeros((n, n, 4), dtype=np.float64)
    # Greenish laminated armored ballistic glass tint (alpha ~0.38 center, thicker dark bonded edge)
    rgba[..., 0] = 0.11 + 0.62 * sheen
    rgba[..., 1] = 0.24 + 0.66 * sheen
    rgba[..., 2] = 0.19 + 0.68 * sheen
    rgba[..., 3] = 0.37 + 0.09 * sheen
    # Dark armored silicone frit perimeter border
    rgba[..., :3] *= (1.0 - 0.86 * edge)[..., None]
    rgba[..., 3] = np.maximum(rgba[..., 3], 0.82 * edge)
    return np.clip(rgba, 0.0, 1.0)


def build_materials():
    """Generates the 2048x2048 Albedo/Normal/ORM/Emission PBR atlas and auxiliary materials."""
    alb = np.full((ATLAS, ATLAS, 3), 0.16, dtype=np.float64)
    nrm = np.ones((ATLAS, ATLAS, 3), dtype=np.float64) * np.array((0.5, 0.5, 1.0))
    ao = np.ones((ATLAS, ATLAS), dtype=np.float64)
    ro = np.full((ATLAS, ATLAS), 0.50, dtype=np.float64)
    me = np.zeros((ATLAS, ATLAS), dtype=np.float64)
    emi = np.zeros((ATLAS, ATLAS, 3), dtype=np.float64)

    # Top half: Left (-X) side livery in y=0..512, Right (+X) side livery in y=512..1024
    for is_right, y0 in ((False, 0), (True, 512)):
        sa, sh, sr, sm = _paint_side_livery_strip(is_right)
        sn, sao = _height_to_normal_ao(sh, strength=0.80)
        alb[y0:y0 + 512, 0:2048] = sa
        nrm[y0:y0 + 512, 0:2048] = sn
        ao[y0:y0 + 512, 0:2048] = sao
        ro[y0:y0 + 512, 0:2048] = sr
        me[y0:y0 + 512, 0:2048] = sm

    # Bottom half: PBR tiles & detail decals
    for key, (x0, y0, w, h, _sc) in REGIONS.items():
        ta, th, tr, tm, te = _make_region_tile(key, w, h)
        tn, tao = _height_to_normal_ao(th, strength=0.90)
        alb[y0:y0 + h, x0:x0 + w] = ta
        nrm[y0:y0 + h, x0:x0 + w] = tn
        ao[y0:y0 + h, x0:x0 + w] = tao
        ro[y0:y0 + h, x0:x0 + w] = tr
        me[y0:y0 + h, x0:x0 + w] = tm
        emi[y0:y0 + h, x0:x0 + w] = te

    orm = np.dstack([np.clip(ao, 0.35, 1.0), np.clip(ro, 0.04, 1.0), np.clip(me, 0.0, 1.0)])
    images = {
        "albedo": packed_image("v16_bearcat_albedo", alb, False),
        "normal": packed_image("v16_bearcat_normal", nrm, True),
        "orm": packed_image("v16_bearcat_orm", orm, True),
        "emission": packed_image("v16_bearcat_emission", emi, False),
    }

    mats = {}

    # 1. Main 2048x2048 PBR Atlas Material
    m = bpy.data.materials.new("BearCat_Armor_PBR")
    m.use_backface_culling = True
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    def _tex(k):
        t = nt.nodes.new("ShaderNodeTexImage")
        t.image = images[k]
        return t

    t_alb = _tex("albedo")
    t_orm = _tex("orm")
    t_nrm = _tex("normal")
    t_emi = _tex("emission")
    nt.links.new(t_alb.outputs["Color"], bsdf.inputs["Base Color"])

    sep = nt.nodes.new("ShaderNodeSeparateColor")
    nt.links.new(t_orm.outputs["Color"], sep.inputs["Color"])
    nt.links.new(sep.outputs["Green"], bsdf.inputs["Roughness"])
    nt.links.new(sep.outputs["Blue"], bsdf.inputs["Metallic"])

    nm = nt.nodes.new("ShaderNodeNormalMap")
    nm.inputs["Strength"].default_value = 0.85
    nt.links.new(t_nrm.outputs["Color"], nm.inputs["Color"])
    nt.links.new(nm.outputs["Normal"], bsdf.inputs["Normal"])

    nt.links.new(t_emi.outputs["Color"], bsdf.inputs["Emission Color"])
    bsdf.inputs["Emission Strength"].default_value = 2.4

    grp = bpy.data.node_groups.new("glTF Material Output", "ShaderNodeTree")
    grp.interface.new_socket("Occlusion", in_out="INPUT", socket_type="NodeSocketFloat")
    gnode = nt.nodes.new("ShaderNodeGroup")
    gnode.node_tree = grp
    nt.links.new(sep.outputs["Red"], gnode.inputs["Occlusion"])
    mats["atlas"] = m

    # 2. Transparent Greenish-Tinted Ballistic Glazing (no "glass"/"window" substring!)
    mg = bpy.data.materials.new("BearCat_Ballistic_Glazing")
    mg.use_nodes = True
    mg.use_backface_culling = False
    mg.surface_render_method = "BLENDED"
    ntg = mg.node_tree
    ntg.nodes.clear()
    out_g = ntg.nodes.new("ShaderNodeOutputMaterial")
    bsdf_g = ntg.nodes.new("ShaderNodeBsdfPrincipled")
    ntg.links.new(bsdf_g.outputs["BSDF"], out_g.inputs["Surface"])
    tg = ntg.nodes.new("ShaderNodeTexImage")
    tg.image = packed_rgba("v16_bearcat_glazing", build_ballistic_glazing_rgba())
    ntg.links.new(tg.outputs["Color"], bsdf_g.inputs["Base Color"])
    ntg.links.new(tg.outputs["Alpha"], bsdf_g.inputs["Alpha"])
    bsdf_g.inputs["Roughness"].default_value = 0.06
    bsdf_g.inputs["Metallic"].default_value = 0.08
    bsdf_g.inputs["IOR"].default_value = 1.54
    mats["glazing"] = mg

    # 3 & 4. Dedicated Tactical LED Strobe Materials (Red & Blue)
    for key, name, col, emi_col in (
        ("strobe_red", "BearCat_Strobe_Red", (0.94, 0.06, 0.06, 1.0), (1.0, 0.08, 0.05, 1.0)),
        ("strobe_blue", "BearCat_Strobe_Blue", (0.08, 0.34, 0.98, 1.0), (0.10, 0.42, 1.0, 1.0)),
    ):
        ms = bpy.data.materials.new(name)
        ms.use_nodes = True
        ms.use_backface_culling = True
        nts = ms.node_tree
        bs = next(n for n in nts.nodes if n.type == "BSDF_PRINCIPLED")
        bs.inputs["Base Color"].default_value = col
        bs.inputs["Roughness"].default_value = 0.12
        bs.inputs["Metallic"].default_value = 0.05
        bs.inputs["Emission Color"].default_value = emi_col
        bs.inputs["Emission Strength"].default_value = 4.2
        mats[key] = ms

    return mats


# =============================================================================
# 2. SCULPTED BMESH GEOMETRY BUILDER (Authored in Godot space: -Z fwd, +Y up)
# =============================================================================

def rot(ax, deg):
    return Matrix.Rotation(math.radians(deg), 4, ax)


class Mesh:
    def __init__(self, name, pivot=(0.0, 0.0, 0.0), local_space=False):
        self.name = name
        self.pivot = Vector(pivot)
        self.local_space = local_space
        self.v = []
        self.f = []
        self.uv = []
        self.m = []
        self.mats = []
        self.xf = Matrix.Identity(4)

    def _mi(self, mat_key):
        if mat_key not in self.mats:
            self.mats.append(mat_key)
        return self.mats.index(mat_key)

    def face(self, pts, uvs, mat_key="atlas", facing=None):
        p = [self.xf @ Vector(q) for q in pts]
        if len(p) < 3:
            return
        if facing is not None:
            n = Vector((0.0, 0.0, 0.0))
            for idx in range(len(p)):
                n += p[idx].cross(p[(idx + 1) % len(p)])
            if n.dot(self.xf.to_3x3() @ Vector(facing)) < 0:
                p = p[::-1]
                uvs = list(uvs)[::-1]
        i0 = len(self.v)
        self.v.extend(p)
        self.f.append(list(range(i0, i0 + len(p))))
        self.uv.append(list(uvs))
        self.m.append(self._mi(mat_key))

    def side_livery_face(self, pts, side, facing=None):
        """Projects outer hull armor side polygons directly onto the 2048x512 Left/Right livery strip."""
        is_right = side > 0
        y0 = 512.0 if is_right else 0.0
        uvs = []
        for q in pts:
            qw = self.xf @ Vector(q)
            uu = ((qw.z - LIV_Z0) / (LIV_Z1 - LIV_Z0)) if not is_right else ((LIV_Z1 - qw.z) / (LIV_Z1 - LIV_Z0))
            vv = (LIV_Y1 - qw.y) / (LIV_Y1 - LIV_Y0)
            uu = min(max(uu, 0.002), 0.998)
            vv = min(max(vv, 0.004), 0.996)
            py = y0 + vv * 512.0
            uvs.append((uu, 1.0 - py / ATLAS))
        self.face(pts, uvs, "atlas", facing if facing is not None else (side, 0, 0))

    def reg_face(self, pts, reg_key, facing=None, mat_key="atlas", pad=8):
        """Planar-projects a polygon cleanly into one tile region of the 2048px atlas."""
        if mat_key != "atlas":
            n = len(pts)
            uvs = [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)][:n]
            while len(uvs) < n:
                uvs.append((0.5, 0.5))
            self.face(pts, uvs, mat_key, facing)
            return
        x0, y0, rw, rh, scale = REGIONS[reg_key]
        x0 += pad
        y0 += pad
        rw -= 2 * pad
        rh -= 2 * pad
        p = [Vector(q) for q in pts]
        n = Vector((0.0, 0.0, 0.0))
        for i in range(len(p)):
            n += p[i].cross(p[(i + 1) % len(p)])
        ax = max(range(3), key=lambda i: abs(n[i]))
        iu, iv = ((2, 1), (0, 2), (0, 1))[ax]
        q = np.array([(a[iu], a[iv]) for a in p], dtype=np.float64)
        q = (q - q.min(0)) / max(scale, 1e-4)
        mx = q.max(0)
        q = q / np.maximum(1.0, mx)
        uvs = [((x0 + u * rw) / ATLAS, 1.0 - (y0 + (1.0 - v) * rh) / ATLAS) for u, v in q]
        self.face(pts, uvs, "atlas", facing)

    def decal(self, pts, reg_key, facing, pad=4):
        """Maps a 4-point quad (BL, BR, TR, TL) directly to the full rectangle of reg_key."""
        x0, y0, rw, rh, _ = REGIONS[reg_key]
        u0 = (x0 + pad) / ATLAS
        u1 = (x0 + rw - pad) / ATLAS
        v0 = 1.0 - (y0 + rh - pad) / ATLAS
        v1 = 1.0 - (y0 + pad) / ATLAS
        self.face(pts, [(u0, v0), (u1, v0), (u1, v1), (u0, v1)], "atlas", facing)

    def glazing(self, pts, facing):
        """Maps a ballistic glazing quad cleanly with bonded frit border."""
        uvs = [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)][:len(pts)]
        self.face(pts, uvs, "glazing", facing)

    def box(self, lo, hi, reg_key, skip="", mat_key="atlas", keys=None):
        lo, hi = Vector(lo), Vector(hi)
        keys = keys or {}
        for ax in range(3):
            for s in (-1, 1):
                nm = ("-" if s < 0 else "+") + "xyz"[ax]
                if nm in skip:
                    continue
                a, b = [i for i in range(3) if i != ax]
                pts = []
                for u, v in ((0, 0), (1, 0), (1, 1), (0, 1)):
                    p = [0.0, 0.0, 0.0]
                    p[ax] = (lo, hi)[s > 0][ax]
                    p[a] = (lo, hi)[u][a]
                    p[b] = (lo, hi)[v][b]
                    pts.append(tuple(p))
                f = [0.0, 0.0, 0.0]
                f[ax] = float(s)
                self.reg_face(pts, keys.get(nm, reg_key), tuple(f), mat_key=mat_key)

    def bevel_box(self, lo, hi, reg_key, q=0.015, mat_key="atlas"):
        """Chamfered 3D prism via exact 12-edge bevel hull (zero sharp Lego corners)."""
        lo, hi = Vector(lo), Vector(hi)
        c = (lo + hi) * 0.5
        h = (hi - lo) * 0.5
        q = min(q, h.x * 0.45, h.y * 0.45, h.z * 0.45)
        tmp = bmesh.new()
        for sx in (-1, 1):
            for sy in (-1, 1):
                for sz in (-1, 1):
                    for k in ((q, q, 0.0), (q, 0.0, q), (0.0, q, q)):
                        tmp.verts.new((c.x + sx * (h.x - k[0]), c.y + sy * (h.y - k[1]), c.z + sz * (h.z - k[2])))
        bmesh.ops.convex_hull(tmp, input=tmp.verts[:])
        bmesh.ops.dissolve_limit(tmp, angle_limit=0.015, verts=tmp.verts[:], edges=tmp.edges[:])
        bmesh.ops.recalc_face_normals(tmp, faces=tmp.faces[:])
        for f in tmp.faces:
            self.reg_face([tuple(v.co) for v in f.verts], reg_key, tuple(f.normal), mat_key=mat_key)
        tmp.free()

    def quad_prism(self, quad_a, quad_b, reg_key, cap_a=True, cap_b=True, mat_key="atlas"):
        """Connects two 4-vertex loops (quad_a -> quad_b) into a faceted armored solid."""
        qa = [Vector(p) for p in quad_a]
        qb = [Vector(p) for p in quad_b]
        ca = sum(qa, Vector()) / len(qa)
        cb = sum(qb, Vector()) / len(qb)
        mid = (ca + cb) * 0.5
        n = len(qa)
        for i in range(n):
            j = (i + 1) % n
            pts = [qa[i], qa[j], qb[j], qb[i]]
            fc = sum(pts, Vector()) * 0.25 - mid
            self.reg_face(pts, reg_key, fc, mat_key=mat_key)
        if cap_a:
            self.reg_face(qa, reg_key, ca - cb, mat_key=mat_key)
        if cap_b:
            self.reg_face(qb, reg_key, cb - ca, mat_key=mat_key)

    def cylinder(self, p0, p1, r0, reg_key, segs=12, r1=None, cap0=True, cap1=True, mat_key="atlas"):
        """General tapered cylinder/frustum between p0 and p1."""
        r1 = r0 if r1 is None else r1
        a, b = Vector(p0), Vector(p1)
        ax = b - a
        if ax.length < 1e-7:
            return
        d = ax.normalized()
        up = d.orthogonal().normalized()
        side = d.cross(up).normalized()
        ring0 = [a + (up * math.cos(t) + side * math.sin(t)) * r0 for t in (TAU * j / segs for j in range(segs))]
        ring1 = [b + (up * math.cos(t) + side * math.sin(t)) * r1 for t in (TAU * j / segs for j in range(segs))]
        mid = (a + b) * 0.5
        for j in range(segs):
            k = (j + 1) % segs
            q = [ring0[j], ring0[k], ring1[k], ring1[j]]
            fc = sum(q, Vector()) * 0.25 - mid
            self.reg_face(q, reg_key, fc, mat_key=mat_key)
        if cap0 and r0 > 1e-6:
            self.reg_face(ring0, reg_key, -d, mat_key=mat_key)
        if cap1 and r1 > 1e-6:
            self.reg_face(ring1, reg_key, d, mat_key=mat_key)

    def tube(self, pts, r, reg_key, segs=6, caps=True, closed=False, mat_key="atlas"):
        p = [Vector(q) for q in pts]
        n = len(p)
        if n < 2:
            return
        rings = []
        up = None
        for i in range(n):
            a = p[(i - 1) % n] if (closed or i > 0) else p[i]
            b = p[(i + 1) % n] if (closed or i < n - 1) else p[i]
            d = b - a
            if d.length < 1e-8:
                d = Vector((0.0, 1.0, 0.0))
            d = d.normalized()
            up = d.orthogonal().normalized() if up is None else (up - d * up.dot(d))
            if up.length < 1e-6:
                up = d.orthogonal().normalized()
            else:
                up = up.normalized()
            w = d.cross(up)
            k = 1.0
            if (0 < i < n - 1) or closed:
                ang = (p[i] - a).angle(b - p[i], 0.0)
                k = 1.0 / max(0.65, math.cos(ang * 0.5))
            rings.append([p[i] + (up * math.cos(t) + w * math.sin(t)) * (r * k) for t in (TAU * j / segs for j in range(segs))])
        for i in range(n if closed else n - 1):
            A, B = rings[i], rings[(i + 1) % n]
            mid = (p[i] + p[(i + 1) % n]) * 0.5
            for j in range(segs):
                k = (j + 1) % segs
                q = [A[j], A[k], B[k], B[j]]
                self.reg_face(q, reg_key, sum(q, Vector()) * 0.25 - mid, mat_key=mat_key)
        if caps and not closed:
            self.reg_face(rings[0], reg_key, p[0] - p[1], mat_key=mat_key)
            self.reg_face(rings[-1], reg_key, p[-1] - p[-2], mat_key=mat_key)

    def hex_bolt(self, pos, normal, r=0.011, h=0.009, reg_key="raw_steel"):
        """Raised 4-sided chamfered armor bolt/rivet stud (10 tris, crisp specular glint)."""
        p0 = Vector(pos)
        n = Vector(normal).normalized()
        self.cylinder(p0, p0 + n * h, r, reg_key, segs=4, r1=r * 0.80, cap0=False, cap1=True)

    def lathe_x(self, prof, segs, key_of, side=1, phase=0.0):
        """Revolves (x_outboard, radius) points around the X axle axis."""
        for i in range(len(prof) - 1):
            (x0, r0), (x1, r1) = prof[i], prof[i + 1]
            reg_key = key_of(i)
            dx, dr = x1 - x0, r1 - r0
            for j in range(segs):
                a = phase + TAU * j / segs
                b = phase + TAU * (j + 1) / segs
                q = [
                    (x0 * side, r0 * math.sin(a), r0 * math.cos(a)),
                    (x0 * side, r0 * math.sin(b), r0 * math.cos(b)),
                    (x1 * side, r1 * math.sin(b), r1 * math.cos(b)),
                    (x1 * side, r1 * math.sin(a), r1 * math.cos(a)),
                ]
                if r0 < 1e-6:
                    q = [q[0], q[2], q[3]]
                elif r1 < 1e-6:
                    q = [q[0], q[1], q[2]]
                m = 0.5 * (a + b)
                fc = (-dr * side, dx * math.sin(m), dx * math.cos(m))
                self.reg_face(q, reg_key, fc)

    def tris(self):
        return sum(max(len(f) - 2, 0) for f in self.f)

    def finish(self, mats, root):
        bm = bmesh.new()
        uvl = bm.loops.layers.uv.new("UVMap")
        offset = Vector((0.0, 0.0, 0.0)) if self.local_space else self.pivot
        vs = [bm.verts.new(G2B @ (v - offset)) for v in self.v]
        for idx, uvs, mi in zip(self.f, self.uv, self.m):
            try:
                face = bm.faces.new([vs[i] for i in idx])
            except ValueError:
                continue
            face.material_index = mi
            face.smooth = True
            for lp, uv in zip(face.loops, uvs):
                lp[uvl].uv = uv
        bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=1e-5)
        bmesh.ops.dissolve_degenerate(bm, edges=bm.edges[:], dist=1e-5)
        bmesh.ops.triangulate(bm, faces=bm.faces[:])
        bm.normal_update()
        for e in bm.edges:
            e.smooth = len(e.link_faces) == 2 and e.calc_face_angle(0.0) < math.radians(36)
        me = bpy.data.meshes.new(self.name)
        bm.to_mesh(me)
        bm.free()
        for mk in self.mats:
            me.materials.append(mats[mk])
        ob = bpy.data.objects.new(self.name, me)
        ob.location = G2B @ self.pivot
        ob.parent = root
        bpy.context.scene.collection.objects.link(ob)
        return ob


# =============================================================================
# 3. BEARCAT G3 ARMORED HULL, WHEEL WELLS, HOOD, DOORS, LOUVERS & RIVETS
# =============================================================================

def _cut_spans(spans, holes):
    """Splits 1D spans around excluded hole intervals."""
    out = []
    for a, b in spans:
        pts = sorted({a, b, *[e for h in holes for e in h if a < e < b]})
        for p, q in zip(pts, pts[1:]):
            if q - p > 1e-4 and not any(h[0] - 1e-5 <= p and q <= h[1] + 1e-5 for h in holes):
                out.append((p, q))
    return out


def emit_armored_hull(b):
    """Sculpted faceted Lenco BearCat G3 armored hull with true recessed wheel wells,
    sloped louvered ballistic hood, recessed armored doors, weld seams, and hex bolt strips."""
    af0, af1, af2, af3, af_y = ARCH_FRONT
    ar0, ar1, ar2, ar3, ar_y = ARCH_REAR

    # --- A. FACETED SIDE ARMOR WALLS (L & R) WITH TRUE WHEEL ARCH & WINDOW CUTOUTS ---
    # Side window openings in upper canted armor wall (y in [Y_BELT, Y_HEADER])
    # Front cab door window has angled A-pillar front edge matching windshield rake!
    WIN_REAR = [(0.14, 0.76), (1.30, 1.92)]
    WIN_Y0, WIN_Y1 = 1.72, 2.04
    CAB_Y0, CAB_Y1 = 1.66, 2.08

    for s in (-1, 1):
        # 1. Main cabin lower hull (z in [Z_HOOD_END=-1.16, Z_REAR_HULL=2.96])
        #    Split around rear trapezoidal wheel arch (ar0=1.35 .. ar3=2.55, ar_y=1.08)
        #    a) Blast-deflecting lower tumblehome (y: Y_SKIRT=0.58 -> Y_KNEE=0.78)
        for z0, z1 in ((Z_HOOD_END, ar0), (ar3, Z_REAR_HULL)):
            b.side_livery_face([
                (s * X_SKIRT, Y_SKIRT, z0), (s * X_SKIRT, Y_SKIRT, z1),
                (s * X_BELT, Y_KNEE, z1), (s * X_BELT, Y_KNEE, z0),
            ], s, (s, -0.45, 0))
        #    b) Mid lower armor wall below arch top (y: Y_KNEE=0.78 -> ar_y=1.08)
        #       Front of rear arch: quad from Z_HOOD_END to diagonal cheek
        z_knee_f = ar0 + (ar1 - ar0) * ((Y_KNEE - Y_SKIRT) / (ar_y - Y_SKIRT))
        z_knee_r = ar3 - (ar3 - ar2) * ((Y_KNEE - Y_SKIRT) / (ar_y - Y_SKIRT))
        b.side_livery_face([
            (s * X_BELT, Y_KNEE, Z_HOOD_END), (s * X_BELT, Y_KNEE, z_knee_f),
            (s * X_BELT, ar_y, ar1), (s * X_BELT, ar_y, Z_HOOD_END),
        ], s, (s, 0, 0))
        #       Cheek triangle/quad on lower tumblehome meeting front & rear of arch
        b.side_livery_face([
            (s * X_SKIRT, Y_SKIRT, ar0), (s * X_BELT, Y_KNEE, z_knee_f),
            (s * X_BELT, Y_KNEE, ar0),
        ], s, (s, -0.45, 0))
        b.side_livery_face([
            (s * X_SKIRT, Y_SKIRT, ar3), (s * X_BELT, Y_KNEE, ar3),
            (s * X_BELT, Y_KNEE, z_knee_r),
        ], s, (s, -0.45, 0))
        #       Behind rear arch
        b.side_livery_face([
            (s * X_BELT, Y_KNEE, z_knee_r), (s * X_BELT, Y_KNEE, Z_REAR_HULL),
            (s * X_BELT, ar_y, Z_REAR_HULL), (s * X_BELT, ar_y, ar2),
        ], s, (s, 0, 0))
        #    c) Full continuous mid-armor belt above arch top (y: ar_y=1.08 -> Y_BELT=1.58)
        b.side_livery_face([
            (s * X_BELT, ar_y, Z_HOOD_END), (s * X_BELT, ar_y, Z_REAR_HULL),
            (s * X_BELT, Y_BELT, Z_REAR_HULL), (s * X_BELT, Y_BELT, Z_HOOD_END),
        ], s, (s, 0, 0))

        # 2. Upper canted ballistic side wall (y: Y_BELT=1.58 -> Y_HEADER=2.16)
        #    Front A-pillar raked from (Z_HOOD_END=-1.16, Y_BELT=1.58) to (Z_WS_TOP=-0.82, Y_HEADER=2.16)
        def a_pillar_z(y_val):
            return Z_HOOD_END + (Z_WS_TOP - Z_HOOD_END) * ((y_val - Y_BELT) / (Y_HEADER - Y_BELT))

        #    Lower sill strip below windows (Y_BELT -> CAB_Y0 / WIN_Y0)
        b.side_livery_face([
            (s * hull_x(Y_BELT), Y_BELT, a_pillar_z(Y_BELT)),
            (s * hull_x(Y_BELT), Y_BELT, -0.06),
            (s * hull_x(CAB_Y0), CAB_Y0, -0.06),
            (s * hull_x(CAB_Y0), CAB_Y0, a_pillar_z(CAB_Y0)),
        ], s, (s, 0.22, 0))
        b.side_livery_face([
            (s * hull_x(Y_BELT), Y_BELT, -0.06),
            (s * hull_x(Y_BELT), Y_BELT, Z_REAR_HULL),
            (s * hull_x(WIN_Y0), WIN_Y0, Z_REAR_HULL),
            (s * hull_x(WIN_Y0), WIN_Y0, -0.06),
        ], s, (s, 0.22, 0))

        #    Front A-pillar strip ahead of cab door window
        cab_zf_bot = a_pillar_z(CAB_Y0) + 0.14
        cab_zf_top = a_pillar_z(CAB_Y1) + 0.14
        cab_zr = -0.18
        b.side_livery_face([
            (s * hull_x(CAB_Y0), CAB_Y0, a_pillar_z(CAB_Y0)),
            (s * hull_x(CAB_Y0), CAB_Y0, cab_zf_bot),
            (s * hull_x(CAB_Y1), CAB_Y1, cab_zf_top),
            (s * hull_x(CAB_Y1), CAB_Y1, a_pillar_z(CAB_Y1)),
        ], s, (s, 0.22, 0))
        #    B-pillar between cab window and rear troop windows
        b.side_livery_face([
            (s * hull_x(CAB_Y0), CAB_Y0, cab_zr),
            (s * hull_x(CAB_Y0), CAB_Y0, -0.06),
            (s * hull_x(CAB_Y1), CAB_Y1, -0.06),
            (s * hull_x(CAB_Y1), CAB_Y1, cab_zr),
        ], s, (s, 0.22, 0))
        #    Upper header above cab window
        b.side_livery_face([
            (s * hull_x(CAB_Y1), CAB_Y1, a_pillar_z(CAB_Y1)),
            (s * hull_x(CAB_Y1), CAB_Y1, -0.06),
            (s * hull_x(Y_HEADER), Y_HEADER, -0.06),
            (s * hull_x(Y_HEADER), Y_HEADER, Z_WS_TOP),
        ], s, (s, 0.22, 0))

        #    Troop compartment window posts (between z=-0.06 and Z_REAR_HULL, cut around WIN_REAR)
        for z0, z1 in _cut_spans([(-0.06, Z_REAR_HULL)], WIN_REAR):
            b.side_livery_face([
                (s * hull_x(WIN_Y0), WIN_Y0, z0), (s * hull_x(WIN_Y0), WIN_Y0, z1),
                (s * hull_x(WIN_Y1), WIN_Y1, z1), (s * hull_x(WIN_Y1), WIN_Y1, z0),
            ], s, (s, 0.22, 0))
        #    Header above troop windows (WIN_Y1 -> Y_HEADER)
        b.side_livery_face([
            (s * hull_x(WIN_Y1), WIN_Y1, -0.06), (s * hull_x(WIN_Y1), WIN_Y1, Z_REAR_HULL),
            (s * hull_x(Y_HEADER), Y_HEADER, Z_REAR_HULL), (s * hull_x(Y_HEADER), Y_HEADER, -0.06),
        ], s, (s, 0.22, 0))

        # 3. Chamfered armor cantrail transition (y: Y_HEADER=2.16 -> Y_ROOF=2.30)
        b.side_livery_face([
            (s * X_HEADER, Y_HEADER, Z_WS_TOP), (s * X_HEADER, Y_HEADER, Z_REAR_HULL),
            (s * X_ROOF, Y_ROOF, Z_REAR_HULL - 0.08), (s * X_ROOF, Y_ROOF, Z_WS_TOP + 0.08),
        ], s, (s * 0.78, 0.62, 0))

        # 4. Recessed side window reveals, bolted armor frames & ballistic glazing panes
        side_windows = [
            ((cab_zf_bot, CAB_Y0), (cab_zr, CAB_Y0), (cab_zr, CAB_Y1), (cab_zf_top, CAB_Y1)),
        ] + [((z0, WIN_Y0), (z1, WIN_Y0), (z1, WIN_Y1), (z0, WIN_Y1)) for z0, z1 in WIN_REAR]

        for wquad in side_windows:
            outer_pts = [(s * hull_x(yw), yw, zw) for zw, yw in wquad]
            inner_pts = [(s * (hull_x(yw) - 0.055), yw, zw) for zw, yw in wquad]
            glass_pts = [(s * (hull_x(yw) - 0.032), yw, zw) for zw, yw in wquad]
            # 4 recessed armor jamb reveals
            for k in range(4):
                nk = (k + 1) % 4
                c_mid = sum((Vector(p) for p in outer_pts), Vector()) * 0.25
                e_mid = (Vector(outer_pts[k]) + Vector(outer_pts[nk])) * 0.5
                inward_fc = c_mid - e_mid
                b.reg_face([outer_pts[k], outer_pts[nk], inner_pts[nk], inner_pts[k]], "dark_steel", inward_fc)
            # Ballistic glazing pane (greenish tinted, transparent)
            b.glazing(glass_pts, (s, 0.22, 0))
            # Raised bolted outer armor bezel frame around each viewport
            c_z = sum(p[0] for p in wquad) * 0.25
            c_y = sum(p[1] for p in wquad) * 0.25
            fr_out = []
            for zw, yw in wquad:
                dz = 0.032 if zw > c_z else -0.032
                dy = 0.028 if yw > c_y else -0.028
                fr_out.append((s * (hull_x(yw + dy) + 0.014), yw + dy, zw + dz))
            fr_in = [(s * (hull_x(yw) + 0.014), yw, zw) for zw, yw in wquad]
            for k in range(4):
                nk = (k + 1) % 4
                c_mid = sum((Vector(p) for p in outer_pts), Vector()) * 0.25
                e_mid = (Vector(outer_pts[k]) + Vector(outer_pts[nk])) * 0.5
                b.reg_face([fr_out[k], fr_out[nk], fr_in[nk], fr_in[k]], "dark_steel", (s, 0.22, 0))
                b.reg_face([outer_pts[k], outer_pts[nk], fr_in[nk], fr_in[k]], "dark_steel", c_mid - e_mid)

        # 5. Recessed front armored cab door seam, 3 external barrel hinges & recessed armored handle
        #    Door perimeter: z in [-1.08, -0.08], y in [0.74, 2.10]
        for z_bar in (-1.08, -0.08):
            b.box((min(s * (X_BELT - 0.004), s * (X_BELT + 0.009)), 0.74, z_bar - 0.008),
                  (max(s * (X_BELT - 0.004), s * (X_BELT + 0.009)), Y_BELT, z_bar + 0.008), "dark_steel")
        #    3 Heavy external welded barrel hinges along front door leading edge (z = -1.07)
        for yh in (0.94, 1.24, 1.52):
            xh = s * (X_BELT + 0.018)
            b.cylinder((xh, yh - 0.036, -1.07), (xh, yh + 0.036, -1.07), 0.017, "dark_steel", segs=8)
            b.box((min(s * X_BELT, xh), yh - 0.022, -1.11),
                  (max(s * X_BELT, xh), yh + 0.022, -1.03), "armor_plate")
        #    Armored recessed door paddle handle (z = -0.22, y = 1.38)
        b.box((min(s * (X_BELT - 0.002), s * (X_BELT + 0.014)), 1.34, -0.29),
              (max(s * (X_BELT - 0.002), s * (X_BELT + 0.014)), 1.43, -0.15), "dark_steel")
        b.tube([(s * (X_BELT + 0.014), 1.385, -0.27), (s * (X_BELT + 0.036), 1.385, -0.26),
                (s * (X_BELT + 0.036), 1.385, -0.17), (s * (X_BELT + 0.014), 1.385, -0.16)],
               0.010, "raw_steel", segs=6, caps=False)

    # --- B. ROOF ARMOR DECK & FRONT/REAR CHAMFERED ROOF CAPS ---
    # Flat armored roof plate (subtle aerial ID stencil on rear deck)
    b.reg_face([
        (-X_ROOF, Y_ROOF, Z_WS_TOP + 0.08), (X_ROOF, Y_ROOF, Z_WS_TOP + 0.08),
        (X_ROOF, Y_ROOF, 1.05), (-X_ROOF, Y_ROOF, 1.05),
    ], "armor_plate", (0, 1, 0))
    b.decal([
        (-X_ROOF, Y_ROOF, 2.86), (X_ROOF, Y_ROOF, 2.86),
        (X_ROOF, Y_ROOF, 1.05), (-X_ROOF, Y_ROOF, 1.05),
    ], "hood_livery", (0, 1, 0))
    # Front roof chamfer above windshield
    b.reg_face([
        (-X_HEADER, Y_HEADER, Z_WS_TOP), (X_HEADER, Y_HEADER, Z_WS_TOP),
        (X_ROOF, Y_ROOF, Z_WS_TOP + 0.08), (-X_ROOF, Y_ROOF, Z_WS_TOP + 0.08),
    ], "armor_plate", (0, 0.7, -0.7))
    # Rear roof chamfer above rear doors
    b.reg_face([
        (-X_HEADER, Y_HEADER, Z_REAR_HULL), (X_HEADER, Y_HEADER, Z_REAR_HULL),
        (X_ROOF, Y_ROOF, Z_REAR_HULL - 0.08), (-X_ROOF, Y_ROOF, Z_REAR_HULL - 0.08),
    ], "armor_plate", (0, 0.7, 0.7))

    # --- C. SLOPED BALLISTIC ARMOR HOOD, TAPERED FRONT FENDERS & RECESSED LOUVERS ---
    # Hood center armor spine tapers from cowl (x=±0.78, y=1.58, z=-1.16) to nose (x=±0.64, y=1.40, z=-2.92)
    # Front fender tops sit at (x=±1.18, y=1.44, z=-1.16) tapering to (x=±1.02, y=1.30, z=-2.92)
    Z_F_NOSE = Z_NOSE
    X_NOSE_OUT = 1.02
    X_NOSE_TOP = 0.64
    X_COWL_TOP = 0.78
    Y_NOSE_FEND = 1.30
    Y_NOSE_HOOD = 1.40
    Y_COWL_FEND = 1.44
    Y_COWL_HOOD = 1.58

    # Center sloped ballistic hood top deck
    b.reg_face([
        (-X_NOSE_TOP, Y_NOSE_HOOD, Z_F_NOSE), (X_NOSE_TOP, Y_NOSE_HOOD, Z_F_NOSE),
        (X_COWL_TOP, Y_COWL_HOOD, Z_HOOD_END), (-X_COWL_TOP, Y_COWL_HOOD, Z_HOOD_END),
    ], "armor_plate", (0, 1, -0.1))

    # Raised armored hood power-bulge ridge & dual recessed hood louver bays (6 angled slats each!)
    for s in (-1, 1):
        # Beveled hood cheek connecting center hood to front fender shoulder
        b.reg_face([
            (s * X_NOSE_TOP, Y_NOSE_HOOD, Z_F_NOSE), (s * X_NOSE_OUT, Y_NOSE_FEND, Z_F_NOSE),
            (s * X_BELT, Y_COWL_FEND, Z_HOOD_END), (s * X_COWL_TOP, Y_COWL_HOOD, Z_HOOD_END),
        ], "armor_plate", (s * 0.6, 0.8, 0))
        # Cowl-to-beltline triangular transition at z = Z_HOOD_END
        b.reg_face([
            (s * X_BELT, Y_COWL_FEND, Z_HOOD_END), (s * X_COWL_TOP, Y_COWL_HOOD, Z_HOOD_END),
            (s * X_BELT, Y_BELT, Z_HOOD_END),
        ], "armor_plate", (0, 0.5, -0.85))

        # Front fender side armor panel with true front trapezoidal wheel-arch cutout (af0..af3, af_y)
        def fend_x(zw):
            t = (zw - Z_F_NOSE) / (Z_HOOD_END - Z_F_NOSE)
            return X_NOSE_OUT + (X_BELT - X_NOSE_OUT) * np.clip(t, 0.0, 1.0)

        def fend_y(zw):
            t = (zw - Z_F_NOSE) / (Z_HOOD_END - Z_F_NOSE)
            return Y_NOSE_FEND + (Y_COWL_FEND - Y_NOSE_FEND) * np.clip(t, 0.0, 1.0)

        # Front nose side cheek ahead of front wheel arch
        b.side_livery_face([
            (s * fend_x(Z_F_NOSE), 0.72, Z_F_NOSE), (s * fend_x(af0), 0.62, af0),
            (s * fend_x(af1), af_y, af1), (s * fend_x(Z_F_NOSE), fend_y(Z_F_NOSE), Z_F_NOSE),
        ], s, (s, 0, -0.1))
        # Upper fender side wall above front wheel arch (af_y -> fend_y)
        b.side_livery_face([
            (s * fend_x(Z_F_NOSE), fend_y(Z_F_NOSE), Z_F_NOSE),
            (s * fend_x(af1), af_y, af1),
            (s * fend_x(af2), af_y, af2),
            (s * fend_x(Z_HOOD_END), fend_y(Z_HOOD_END), Z_HOOD_END),
        ], s, (s, 0, -0.1))
        # Rear fender cheek behind front wheel arch meeting cab front
        b.side_livery_face([
            (s * fend_x(af3), 0.62, af3), (s * X_BELT, Y_KNEE, Z_HOOD_END),
            (s * X_BELT, Y_COWL_FEND, Z_HOOD_END), (s * fend_x(af2), af_y, af2),
        ], s, (s, 0, -0.1))
        # Lower triangle meeting cab skirt
        b.side_livery_face([
            (s * fend_x(af3), 0.62, af3), (s * X_SKIRT, Y_SKIRT, Z_HOOD_END),
            (s * X_BELT, Y_KNEE, Z_HOOD_END),
        ], s, (s, -0.4, 0))

        # Top hood recessed louver bay (dark backing + raised bezel + 6 angled 3D steel louver slats!)
        x_in, x_out = sorted((s * 0.10, s * 0.52))
        z_l0, z_l1 = -2.38, -1.46
        def hood_y_at(zw):
            t = (zw - Z_F_NOSE) / (Z_HOOD_END - Z_F_NOSE)
            return Y_NOSE_HOOD + (Y_COWL_HOOD - Y_NOSE_HOOD) * t
        # Recessed dark louver trough
        b.reg_face([
            (x_in, hood_y_at(z_l0) + 0.004, z_l0), (x_out, hood_y_at(z_l0) + 0.004, z_l0),
            (x_out, hood_y_at(z_l1) + 0.004, z_l1), (x_in, hood_y_at(z_l1) + 0.004, z_l1),
        ], "grille_mesh", (0, 1, -0.1))
        # Raised beveled surround frame around hood louver bay
        for x_bar in (x_in - 0.016, x_out + 0.016):
            b.quad_prism(
                [(x_bar - 0.012, hood_y_at(z_l0), z_l0 - 0.02), (x_bar + 0.012, hood_y_at(z_l0), z_l0 - 0.02),
                 (x_bar + 0.012, hood_y_at(z_l0) + 0.022, z_l0 - 0.02), (x_bar - 0.012, hood_y_at(z_l0) + 0.022, z_l0 - 0.02)],
                [(x_bar - 0.012, hood_y_at(z_l1), z_l1 + 0.02), (x_bar + 0.012, hood_y_at(z_l1), z_l1 + 0.02),
                 (x_bar + 0.012, hood_y_at(z_l1) + 0.022, z_l1 + 0.02), (x_bar - 0.012, hood_y_at(z_l1) + 0.022, z_l1 + 0.02)],
                "dark_steel",
            )
        # 6 sculpted angled 3D steel louver slats per side
        for k in range(6):
            zs = z_l0 + 0.07 + k * 0.145
            ys = hood_y_at(zs)
            b.quad_prism(
                [(x_in, ys + 0.004, zs), (x_out, ys + 0.004, zs),
                 (x_out, ys + 0.032, zs + 0.058), (x_in, ys + 0.032, zs + 0.058)],
                [(x_in, ys + 0.014, zs), (x_out, ys + 0.014, zs),
                 (x_out, ys + 0.042, zs + 0.058), (x_in, ys + 0.042, zs + 0.058)],
                "dark_steel",
            )

        # Dual side hood armored intake vents (recessed backing + 4 3D horizontal intake slats)
        z_s0, z_s1 = -2.30, -1.55
        xs0, xs1 = s * (fend_x(z_s0) + 0.006), s * (fend_x(z_s1) + 0.006)
        b.reg_face([
            (xs0, 1.14, z_s0), (xs1, 1.16, z_s1),
            (xs1, 1.33, z_s1), (xs0, 1.30, z_s0),
        ], "grille_mesh", (s, 0, -0.1))
        for k in range(4):
            yf = 1.17 + k * 0.042
            b.quad_prism(
                [(xs0, yf, z_s0 + 0.02), (xs1, yf + 0.015, z_s1 - 0.02),
                 (xs1, yf + 0.030, z_s1 - 0.02), (xs0, yf + 0.015, z_s0 + 0.02)],
                [(xs0 + s * 0.024, yf - 0.008, z_s0 + 0.02), (xs1 + s * 0.024, yf + 0.007, z_s1 - 0.02),
                 (xs1 + s * 0.024, yf + 0.022, z_s1 - 0.02), (xs0 + s * 0.024, yf + 0.007, z_s0 + 0.02)],
                "dark_steel",
            )

    # --- D. FRONT ARMORED NOSE, RECESSED STEEL GRILLE & QUAD PROJECTOR HEADLIGHTS ---
    # Main front nose armor plate (with recessed center grille cutout x in [-0.56, +0.56], y in [0.84, 1.28])
    b.reg_face([
        (-X_NOSE_OUT, 0.72, Z_F_NOSE), (X_NOSE_OUT, 0.72, Z_F_NOSE),
        (X_NOSE_OUT, 0.84, Z_F_NOSE), (-X_NOSE_OUT, 0.84, Z_F_NOSE),
    ], "armor_plate", (0, 0, -1))
    b.reg_face([
        (-X_NOSE_OUT, 1.28, Z_F_NOSE), (X_NOSE_OUT, 1.28, Z_F_NOSE),
        (X_NOSE_TOP, Y_NOSE_HOOD, Z_F_NOSE), (-X_NOSE_TOP, Y_NOSE_HOOD, Z_F_NOSE),
    ], "armor_plate", (0, 0, -1))
    for s in (-1, 1):
        xa, xb = sorted((s * 0.56, s * X_NOSE_OUT))
        b.reg_face([(xa, 0.84, Z_F_NOSE), (xb, 0.84, Z_F_NOSE),
                    (xb, 1.28, Z_F_NOSE), (xa, 1.28, Z_F_NOSE)], "armor_plate", (0, 0, -1))
        # Upper corner triangle meeting hood nose bevel
        b.reg_face([
            (s * X_NOSE_OUT, 1.28, Z_F_NOSE), (s * X_NOSE_OUT, Y_NOSE_FEND, Z_F_NOSE),
            (s * X_NOSE_TOP, Y_NOSE_HOOD, Z_F_NOSE),
        ], "armor_plate", (0, 0, -1))

    # Deeply recessed ballistic steel radiator grille (inset 7 cm to z = Z_F_NOSE + 0.07)
    zg_in = Z_F_NOSE + 0.07
    b.reg_face([(-0.56, 0.84, zg_in), (0.56, 0.84, zg_in),
                (0.56, 1.28, zg_in), (-0.56, 1.28, zg_in)], "grille_mesh", (0, 0, -1))
    # 4 recessed grille shroud walls
    b.reg_face([(-0.56, 0.84, Z_F_NOSE), (0.56, 0.84, Z_F_NOSE), (0.56, 0.84, zg_in), (-0.56, 0.84, zg_in)], "dark_steel", (0, 1, 0))
    b.reg_face([(-0.56, 1.28, Z_F_NOSE), (0.56, 1.28, Z_F_NOSE), (0.56, 1.28, zg_in), (-0.56, 1.28, zg_in)], "dark_steel", (0, -1, 0))
    for s in (-1, 1):
        b.reg_face([(s * 0.56, 0.84, Z_F_NOSE), (s * 0.56, 1.28, Z_F_NOSE),
                    (s * 0.56, 1.28, zg_in), (s * 0.56, 0.84, zg_in)], "dark_steel", (-s, 0, 0))
    # 3 heavy horizontal ballistic grille slats + vertical center divider bar
    for yg in (0.95, 1.06, 1.17):
        b.box((-0.555, yg - 0.014, Z_F_NOSE + 0.008), (0.555, yg + 0.014, Z_F_NOSE + 0.056), "dark_steel")
    b.box((-0.022, 0.845, Z_F_NOSE + 0.006), (0.022, 1.275, Z_F_NOSE + 0.058), "dark_steel")

    # Quad recessed circular LED projector headlights + amber marker/turn lamps
    for s in (-1, 1):
        # Armored recessed headlight bezel pod
        x0, x1 = sorted((s * 0.61, s * 0.99))
        b.box((x0, 0.96, Z_F_NOSE - 0.026), (x1, 1.16, Z_F_NOSE + 0.005), "dark_steel", skip="+z")
        # Dual circular LED projectors (inner high-beam, outer low-beam)
        for hx in (0.695, 0.845):
            b.cylinder((s * hx, 1.06, Z_F_NOSE - 0.032), (s * hx, 1.06, Z_F_NOSE - 0.018), 0.062, "chrome", segs=12)
            # Flat emissive LED lens face on front of projector
            ring = [(s * hx + 0.054 * math.cos(t), 1.06 + 0.054 * math.sin(t), Z_F_NOSE - 0.034)
                    for t in (TAU * k / 12 for k in range(12))]
            uvs = [((REGIONS["headlight"][0] + 128 + 110 * math.cos(t)) / ATLAS,
                    1.0 - (REGIONS["headlight"][1] + 128 - 110 * math.sin(t)) / ATLAS)
                   for t in (TAU * k / 12 for k in range(12))]
            b.face(ring, uvs, "atlas", (0, 0, -1))
        # Vertical amber marker / turn signal lens on outer corner
        xa0, xa1 = sorted((s * 0.925, s * 0.985))
        b.decal([(xa1, 0.98, Z_F_NOSE - 0.028), (xa0, 0.98, Z_F_NOSE - 0.028),
                 (xa0, 1.14, Z_F_NOSE - 0.028), (xa1, 1.14, Z_F_NOSE - 0.028)], "amber_lamp", (0, 0, -1))

    # --- E. CHAMFERED ANGLED WINDSHIELD ARMOR FRAME, DUAL RECESSED PANES, BROW VISOR & WIPERS ---
    # Windshield plane runs from (y=Y_BELT=1.58, z=Z_HOOD_END=-1.16) to (y=Y_HEADER=2.16, z=Z_WS_TOP=-0.82)
    def ws_z(y_val):
        return Z_HOOD_END + (Z_WS_TOP - Z_HOOD_END) * ((y_val - Y_BELT) / (Y_HEADER - Y_BELT))

    WS_Y0, WS_Y1 = 1.66, 2.08
    WS_MULLION = 0.055  # Thick central armored ballistic mullion separating left & right panes
    WS_OUT = 0.95       # Outer edge of each windshield pane

    # Lower cowl strip below windshield panes
    b.reg_face([
        (-hull_x(Y_BELT), Y_BELT, ws_z(Y_BELT)), (hull_x(Y_BELT), Y_BELT, ws_z(Y_BELT)),
        (hull_x(WS_Y0), WS_Y0, ws_z(WS_Y0)), (-hull_x(WS_Y0), WS_Y0, ws_z(WS_Y0)),
    ], "armor_plate", (0, 0.5, -0.86))
    # Upper armored header above windshield panes
    b.reg_face([
        (-hull_x(WS_Y1), WS_Y1, ws_z(WS_Y1)), (hull_x(WS_Y1), WS_Y1, ws_z(WS_Y1)),
        (hull_x(Y_HEADER), Y_HEADER, ws_z(Y_HEADER)), (-hull_x(Y_HEADER), Y_HEADER, ws_z(Y_HEADER)),
    ], "armor_plate", (0, 0.5, -0.86))
    # Center armored mullion post
    b.reg_face([
        (-WS_MULLION, WS_Y0, ws_z(WS_Y0)), (WS_MULLION, WS_Y0, ws_z(WS_Y0)),
        (WS_MULLION, WS_Y1, ws_z(WS_Y1)), (-WS_MULLION, WS_Y1, ws_z(WS_Y1)),
    ], "armor_plate", (0, 0.5, -0.86))
    # Left & right armored A-pillars flanking windshield
    for s in (-1, 1):
        b.reg_face([
            (s * WS_OUT, WS_Y0, ws_z(WS_Y0)), (s * hull_x(WS_Y0), WS_Y0, ws_z(WS_Y0)),
            (s * hull_x(WS_Y1), WS_Y1, ws_z(WS_Y1)), (s * WS_OUT, WS_Y1, ws_z(WS_Y1)),
        ], "armor_plate", (0, 0.5, -0.86))

        # Dual recessed armored windshield panes + 4 deep reveals + bolted armor surround
        xa, xb = sorted((s * WS_MULLION, s * WS_OUT))
        out_q = [(xa, WS_Y0, ws_z(WS_Y0)), (xb, WS_Y0, ws_z(WS_Y0)),
                 (xb, WS_Y1, ws_z(WS_Y1)), (xa, WS_Y1, ws_z(WS_Y1))]
        in_q = [(x, y, z + 0.060) for x, y, z in out_q]
        gl_q = [(x, y, z + 0.036) for x, y, z in out_q]
        for k in range(4):
            nk = (k + 1) % 4
            c_mid = sum((Vector(p) for p in out_q), Vector()) * 0.25
            e_mid = (Vector(out_q[k]) + Vector(out_q[nk])) * 0.5
            b.reg_face([out_q[k], out_q[nk], in_q[nk], in_q[k]], "dark_steel", c_mid - e_mid)
        b.glazing(gl_q, (0, 0.5, -0.86))

        # Heavy-duty dual windshield wipers resting on each ballistic pane
        piv = (s * 0.34, WS_Y0 - 0.02, ws_z(WS_Y0 - 0.02) - 0.025)
        b.cylinder((piv[0], piv[1], piv[2] + 0.03), piv, 0.016, "dark_steel", segs=6)
        tip = (s * 0.72, WS_Y0 + 0.26, ws_z(WS_Y0 + 0.26) - 0.018)
        b.tube([piv, tip], 0.008, "dark_steel", segs=5)
        b.tube([(s * 0.52, WS_Y0 + 0.08, ws_z(WS_Y0 + 0.08) - 0.012),
                (s * 0.86, WS_Y0 + 0.34, ws_z(WS_Y0 + 0.34) - 0.012)], 0.009, "mudflap_rubber", segs=4)

    # Armored sun-visor / brow shield jutting forward above windshield (houses brow strobes & DOT markers!)
    b.quad_prism(
        [(-0.98, Y_HEADER - 0.02, Z_WS_TOP - 0.01), (0.98, Y_HEADER - 0.02, Z_WS_TOP - 0.01),
         (0.94, Y_HEADER + 0.07, Z_WS_TOP + 0.04), (-0.94, Y_HEADER + 0.07, Z_WS_TOP + 0.04)],
        [(-0.95, Y_HEADER - 0.04, Z_WS_TOP - 0.16), (0.95, Y_HEADER - 0.04, Z_WS_TOP - 0.16),
         (0.92, Y_HEADER + 0.04, Z_WS_TOP - 0.14), (-0.92, Y_HEADER + 0.04, Z_WS_TOP - 0.14)],
        "dark_steel",
    )
    # 5 Amber DOT clearance lights along top brow edge
    for x_dot in (-0.74, -0.18, 0.0, 0.18, 0.74):
        b.box((x_dot - 0.032, Y_HEADER + 0.032, Z_WS_TOP - 0.155),
              (x_dot + 0.032, Y_HEADER + 0.062, Z_WS_TOP - 0.115), "amber_lamp")

    # --- F. TRUE RECESSED WHEEL WELLS, FLARED TRAPEZOIDAL ARMOR FENDERS & MUDFLAPS ---
    for is_front, (z0, z1, z2, z3, yt), axle_z in ((True, ARCH_FRONT, AXLE_F), (False, ARCH_REAR, AXLE_R)):
        yb = 0.62 if is_front else Y_SKIRT
        for s in (-1, 1):
            x_out = X_BELT if not is_front else 1.11
            x_well = 0.70  # Deep recessed inner wheel-well liner (leaves room for axle/suspension!)
            # 4-segment arch liner roof & diagonal front/rear cheeks
            arch_pts = [(z0, yb), (z1, yt), (z2, yt), (z3, yb)]
            for k in range(3):
                za, ya = arch_pts[k]
                zb, yb_k = arch_pts[k + 1]
                # Normal points downward/toward wheel center (axle_z, WHEEL_R)
                fc = (0.0, WHEEL_R - 0.5 * (ya + yb_k), axle_z - 0.5 * (za + zb))
                b.reg_face([(s * x_out, ya, za), (s * x_out, yb_k, zb),
                            (s * x_well, yb_k, zb), (s * x_well, ya, za)], "chassis_grime", fc)
            # Inner vertical wheel-well bulkhead wall (stops at y=0.68 so axle & springs pass cleanly underneath!)
            b.reg_face([(s * x_well, 0.68, z0), (s * x_well, 0.68, z3),
                        (s * x_well, yt, z2), (s * x_well, yt, z1)], "chassis_grime", (s, 0, 0))

            # Heavy-duty flared trapezoidal armor fender (protrudes out to X_FENDER = 1.23 m!)
            fl_in = [(s * x_out, ya, za) for za, ya in arch_pts]
            fl_out = [(s * X_FENDER, ya, za) for za, ya in arch_pts]
            # Upper flared armor lip (9 cm tall angled armor strip with beveled outer rim)
            lip_h = 0.085
            fl_top_in = [(s * x_out, yb + 0.02, z0 - 0.08), (s * x_out, yt + lip_h, z1 - 0.05),
                         (s * x_out, yt + lip_h, z2 + 0.05), (s * x_out, yb + 0.02, z3 + 0.08)]
            fl_top_out = [(s * X_FENDER, yb + 0.01, z0 - 0.05), (s * X_FENDER, yt + lip_h * 0.65, z1 - 0.03),
                          (s * X_FENDER, yt + lip_h * 0.65, z2 + 0.03), (s * X_FENDER, yb + 0.01, z3 + 0.05)]
            for k in range(3):
                # Outer vertical flare rim
                b.reg_face([fl_out[k], fl_out[k + 1], fl_top_out[k + 1], fl_top_out[k]], "dark_steel", (s, 0, 0))
                # Sloped upper bevel connecting outer flare to hull side
                b.reg_face([fl_top_out[k], fl_top_out[k + 1], fl_top_in[k + 1], fl_top_in[k]], "armor_plate", (s * 0.5, 0.85, 0))
                # Underside of flare
                b.reg_face([fl_in[k], fl_in[k + 1], fl_out[k + 1], fl_out[k]], "chassis_grime", (0, -1, 0))
            # Front & rear end-caps of fender flare
            b.reg_face([fl_in[0], fl_out[0], fl_top_out[0], fl_top_in[0]], "dark_steel", (0, 0, -1))
            b.reg_face([fl_in[3], fl_out[3], fl_top_out[3], fl_top_in[3]], "dark_steel", (0, 0, 1))

            # Heavy rubber mudflap + steel mounting strip behind each wheel well
            zm = z3 + 0.03
            b.box((min(s * 0.84, s * 1.21), 0.24, zm - 0.012),
                  (max(s * 0.84, s * 1.21), 0.62, zm + 0.012), "mudflap_rubber")
            b.box((min(s * 0.84, s * 1.21), 0.58, zm - 0.016),
                  (max(s * 0.84, s * 1.21), 0.63, zm + 0.016), "raw_steel")

    # --- G. TWIN REAR ARMORED TROOP DOORS, VIEWPORTS, HINGES, LATCH BARS & TAIL LAMPS ---
    zr = Z_REAR_HULL
    # Lower rear armor skirt (Y_SKIRT -> Y_KNEE)
    b.reg_face([(-X_SKIRT, Y_SKIRT, zr), (X_SKIRT, Y_SKIRT, zr),
                (X_BELT, Y_KNEE, zr), (-X_BELT, Y_KNEE, zr)], "armor_plate", (0, 0, 1))
    # Rear livery band (Y_KNEE=0.78 -> 1.62) mapped cleanly onto rear_livery decal!
    b.decal([(-0.88, 0.80, zr), (0.88, 0.80, zr), (0.88, 1.58, zr), (-0.88, 1.58, zr)], "rear_livery", (0, 0, 1))
    # Outer rear armor pillars flanking doors (x in [0.88..hull_x])
    for s in (-1, 1):
        xa, xb = sorted((s * 0.88, s * X_BELT))
        b.reg_face([(xa, Y_KNEE, zr), (xb, Y_KNEE, zr), (xb, Y_BELT, zr), (xa, Y_BELT, zr)], "armor_plate", (0, 0, 1))
        # Upper outer canted pillar (Y_BELT -> Y_HEADER)
        b.reg_face([
            (s * 0.88, Y_BELT, zr), (s * X_BELT, Y_BELT, zr),
            (s * X_HEADER, Y_HEADER, zr), (s * 0.72, Y_HEADER, zr),
        ], "armor_plate", (0, 0, 1))

    # Upper rear doors around dual recessed ballistic viewports (x in [0.16..0.70] each side, y in [1.66..2.02])
    RW_Y0, RW_Y1 = 1.66, 2.02
    # Sill between livery band and rear viewports
    b.reg_face([(-0.88, Y_BELT, zr), (0.88, Y_BELT, zr), (0.84, RW_Y0, zr), (-0.84, RW_Y0, zr)], "armor_plate", (0, 0, 1))
    # Center divider between twin rear door windows
    b.reg_face([(-0.16, RW_Y0, zr), (0.16, RW_Y0, zr), (0.16, RW_Y1, zr), (-0.16, RW_Y1, zr)], "armor_plate", (0, 0, 1))
    # Header above rear door windows
    b.reg_face([(-0.78, RW_Y1, zr), (0.78, RW_Y1, zr), (0.72, Y_HEADER, zr), (-0.72, Y_HEADER, zr)], "armor_plate", (0, 0, 1))
    for s in (-1, 1):
        # Side stile between window and outer pillar
        xa, xb = sorted((s * 0.70, s * 0.82))
        b.reg_face([(xa, RW_Y0, zr), (xb, RW_Y0, zr), (xb - s * 0.04, RW_Y1, zr), (xa, RW_Y1, zr)], "armor_plate", (0, 0, 1))
        # Recessed rear ballistic viewport + dark reveal + glazing pane + outer steel bezel
        wx0, wx1 = sorted((s * 0.16, s * 0.70))
        out_q = [(wx0, RW_Y0, zr), (wx1, RW_Y0, zr), (wx1, RW_Y1, zr), (wx0, RW_Y1, zr)]
        in_q = [(x, y, zr - 0.055) for x, y, _ in out_q]
        gl_q = [(x, y, zr - 0.030) for x, y, _ in out_q]
        for k in range(4):
            nk = (k + 1) % 4
            c_mid = sum((Vector(p) for p in out_q), Vector()) * 0.25
            e_mid = (Vector(out_q[k]) + Vector(out_q[nk])) * 0.5
            b.reg_face([out_q[k], out_q[nk], in_q[nk], in_q[k]], "dark_steel", c_mid - e_mid)
        b.glazing(gl_q, (0, 0, 1))
        # Bolted window frame surround
        b.box((wx0 - 0.025, RW_Y0 - 0.025, zr), (wx1 + 0.025, RW_Y0, zr + 0.015), "dark_steel", skip="-z")
        b.box((wx0 - 0.025, RW_Y1, zr), (wx1 + 0.025, RW_Y1 + 0.025, zr + 0.015), "dark_steel", skip="-z")

        # 3 Heavy external barrel hinges per rear armored door (6 total!)
        for yh in (0.92, 1.40, 1.88):
            xh = s * 0.87 if yh < 1.6 else s * 0.81
            b.cylinder((xh, yh - 0.042, zr + 0.024), (xh, yh + 0.042, zr + 0.024), 0.018, "dark_steel", segs=8)
            b.box((xh - 0.042, yh - 0.022, zr), (xh + 0.042, yh + 0.022, zr + 0.024), "armor_plate", skip="-z")

        # Vertical tactical locking cam-latch bar & armored D-handle on each rear door
        xl = s * 0.075
        b.cylinder((xl, 0.88, zr + 0.022), (xl, 1.62, zr + 0.022), 0.012, "raw_steel", segs=6)
        b.tube([(xl, 1.24, zr + 0.022), (xl + s * 0.055, 1.24, zr + 0.055),
                (xl + s * 0.055, 1.38, zr + 0.055), (xl, 1.38, zr + 0.022)], 0.011, "dark_steel", segs=5)

        # Recessed rear LED tail / brake / reverse lamp cluster inside protective steel armor cage
        tx0, tx1 = sorted((s * 0.94, s * 1.12))
        b.box((tx0, 0.86, zr), (tx1, 1.24, zr + 0.028), "dark_steel", skip="-z")
        # Red brake/tail LED pod
        b.decal([(tx0 + 0.018, 1.07, zr + 0.030), (tx1 - 0.018, 1.07, zr + 0.030),
                 (tx1 - 0.018, 1.21, zr + 0.030), (tx0 + 0.018, 1.21, zr + 0.030)], "red_tail", (0, 0, 1))
        # Amber turn indicator
        b.decal([(tx0 + 0.018, 0.95, zr + 0.030), (tx1 - 0.018, 0.95, zr + 0.030),
                 (tx1 - 0.018, 1.05, zr + 0.030), (tx0 + 0.018, 1.05, zr + 0.030)], "amber_lamp", (0, 0, 1))
        # Clear white LED reverse lamp
        b.decal([(tx0 + 0.018, 0.88, zr + 0.030), (tx1 - 0.018, 0.88, zr + 0.030),
                 (tx1 - 0.018, 0.94, zr + 0.030), (tx0 + 0.018, 0.94, zr + 0.030)], "headlight", (0, 0, 1))
        # Protective steel cage horizontal bars across tail lamp cluster
        for yc in (0.945, 1.060, 1.215):
            b.box((tx0 - 0.008, yc - 0.007, zr + 0.028), (tx1 + 0.008, yc + 0.007, zr + 0.044), "dark_steel")

    # Rear left-door tactical breaching-tool / spare carrier bracket + Oregon exempt license plate on right door
    b.box((-0.64, 0.86, zr), (-0.22, 0.94, zr + 0.085), "dark_steel", skip="-z")
    b.tube([(-0.62, 0.90, zr + 0.065), (-0.62, 1.08, zr + 0.065),
            (-0.24, 1.08, zr + 0.065), (-0.24, 0.90, zr + 0.065)], 0.014, "dark_steel", segs=5)
    b.box((0.28, 0.84, zr), (0.62, 1.03, zr + 0.014), "dark_steel", skip="-z")
    b.decal([(0.30, 0.855, zr + 0.016), (0.60, 0.855, zr + 0.016),
             (0.60, 1.015, zr + 0.016), (0.30, 1.015, zr + 0.016)], "plate", (0, 0, 1))

    # --- H. RAISED HEXAGONAL ARMOR BOLT / RIVET STRIPS ALONG MAJOR ARMOR JOINTS ---
    # 1. Fender flare bolts (all 4 arches, 7 bolts per flare = 28 bolts)
    for is_front, (z0, z1, z2, z3, yt) in ((True, ARCH_FRONT), (False, ARCH_REAR)):
        yb = 0.62 if is_front else Y_SKIRT
        bolt_zy = [
            (z0 + 0.04, yb + 0.14), (0.5 * (z0 + z1), 0.5 * (yb + yt) + 0.05),
            (z1, yt + 0.055), (0.5 * (z1 + z2), yt + 0.055),
            (z2, yt + 0.055), (0.5 * (z2 + z3), 0.5 * (yb + yt) + 0.05),
            (z3 - 0.04, yb + 0.14),
        ]
        for s in (-1, 1):
            for zb, yv in bolt_zy:
                b.hex_bolt((s * (X_FENDER - 0.002), yv, zb), (s, 0.25, 0), r=0.012, h=0.010)

    # 2. Upper beltline armor weld-joint bolt strips (both sides, 14 bolts per side = 28 bolts)
    for s in (-1, 1):
        for k in range(14):
            zb = -1.04 + k * 0.30
            b.hex_bolt((s * (X_BELT + 0.001), Y_BELT - 0.025, zb), (s, 0, 0), r=0.011, h=0.009)

    # 3. Windshield ballistic frame perimeter armor bolts (14 bolts)
    for xb in (-0.98, -0.68, -0.36, 0.0, 0.36, 0.68, 0.98):
        b.hex_bolt((xb, WS_Y0 - 0.04, ws_z(WS_Y0 - 0.04)), (0, 0.5, -0.86), r=0.011, h=0.009)
        b.hex_bolt((xb * 0.95, WS_Y1 + 0.038, ws_z(WS_Y1 + 0.038)), (0, 0.5, -0.86), r=0.011, h=0.009)

    # 4. Rear armored surround perimeter bolts (12 bolts)
    for s in (-1, 1):
        for yb in (0.90, 1.24, 1.56, 1.88, 2.10):
            b.hex_bolt((s * (hull_x(yb) - 0.04), yb, zr + 0.001), (0, 0, 1), r=0.011, h=0.009)
    for xb in (-0.42, 0.42):
        b.hex_bolt((xb, Y_HEADER - 0.03, zr + 0.001), (0, 0, 1), r=0.011, h=0.009)


# =============================================================================
# 4. CHASSIS, SOLID DANA AXLES, DIFFERENTIALS & COIL/LEAF SUSPENSION
# =============================================================================

def emit_chassis_and_suspension(b):
    """Heavy Ford F-550 4x4 ladder frame rails, Dana solid axles, sculpted pumpkin
    differentials, coil springs, leaf spring packs, shock absorbers & skid plates."""
    # Twin C-channel F-550 ladder frame rails running full length underneath
    for s in (-1, 1):
        b.box((s * 0.46 - 0.045, 0.49, Z_NOSE + 0.06), (s * 0.46 + 0.045, 0.65, Z_REAR_HULL - 0.04), "chassis_grime")
    # 5 heavy steel crossmembers + armored engine/transfer-case belly skid plates
    for zc in (-2.70, AXLE_F, -0.35, 0.85, AXLE_R, 2.75):
        b.box((-0.44, 0.51, zc - 0.045), (0.44, 0.62, zc + 0.045), "chassis_grime")
    b.box((-0.48, 0.46, -2.55), (0.48, 0.51, -1.35), "dark_steel")   # Front ballistic engine skid plate
    b.box((-0.42, 0.48, -0.65), (0.42, 0.54, 0.25), "dark_steel")    # Transfer case skid plate
    # Armored fuel tank between rear rails
    b.box((-0.40, 0.49, 0.45), (0.40, 0.68, 1.32), "chassis_grime")
    # Exhaust pipe exiting right-rear behind rear wheel
    b.tube([(0.24, 0.50, -0.80), (0.28, 0.49, 1.25), (0.58, 0.52, 2.48), (1.02, 0.44, 2.72)], 0.036, "raw_steel", segs=8)

    # Front & Rear Heavy-Duty Dana 4x4 Solid Axles + Sculpted Pumpkin Differentials + Brake Drums
    for is_front, az, diff_x in ((True, AXLE_F, -0.18), (False, AXLE_R, 0.06)):
        # Solid axle housing tube spanning between wheel hubs
        b.cylinder((-WHEEL_X + 0.14, WHEEL_R, az), (WHEEL_X - 0.14, WHEEL_R, az), 0.062, "chassis_grime", segs=10)
        # Sculpted faceted cast-iron differential pumpkin + bolted cover
        b.bevel_box((diff_x - 0.15, WHEEL_R - 0.14, az - 0.15),
                    (diff_x + 0.15, WHEEL_R + 0.14, az + 0.15), "dark_steel", q=0.045)
        b.cylinder((diff_x, WHEEL_R, az - 0.14), (diff_x, WHEEL_R, az + 0.155), 0.125, "chassis_grime", segs=10)
        # Inboard heavy brake rotor/caliper drums behind each wheel
        for s in (-1, 1):
            b.cylinder((s * (WHEEL_X - 0.22), WHEEL_R, az), (s * (WHEEL_X - 0.13), WHEEL_R, az), 0.22, "raw_steel", segs=10)
            b.box((min(s * (WHEEL_X - 0.25), s * (WHEEL_X - 0.14)), WHEEL_R + 0.11, az - 0.08),
                  (max(s * (WHEEL_X - 0.25), s * (WHEEL_X - 0.14)), WHEEL_R + 0.24, az + 0.08), "dark_steel")

    # Central longitudinal front & rear steel driveshafts
    b.cylinder((-0.14, WHEEL_R + 0.03, AXLE_F + 0.15), (-0.06, 0.56, -0.25), 0.034, "dark_steel", segs=8)
    b.cylinder((0.06, WHEEL_R + 0.02, AXLE_R - 0.15), (0.02, 0.56, 0.15), 0.038, "dark_steel", segs=8)

    # Front Heavy-Duty Coil Springs + Gas Shock Absorbers + Steering Track Bar (visible behind front wheels!)
    for s in (-1, 1):
        cx = s * 0.56
        # Upper & lower spring perches
        b.cylinder((cx, WHEEL_R + 0.05, AXLE_F), (cx, WHEEL_R + 0.09, AXLE_F), 0.082, "dark_steel", segs=8)
        b.cylinder((cx, 0.88, AXLE_F), (cx, 0.92, AXLE_F), 0.082, "dark_steel", segs=8)
        # Stacked heavy helical-look coil spring rings (4 thick coils!)
        for k in range(4):
            yk = WHEEL_R + 0.11 + k * 0.088
            pts_c = [(cx + 0.068 * math.cos(t), yk + 0.018 * (t / TAU), AXLE_F + 0.068 * math.sin(t))
                     for t in (TAU * j / 8 for j in range(9))]
            b.tube(pts_c, 0.017, "dark_steel", segs=4, caps=False)
        # Heavy-duty telescopic gas shock absorber right beside the coil spring
        b.cylinder((s * 0.66, WHEEL_R + 0.04, AXLE_F + 0.11), (s * 0.60, 0.72, AXLE_F + 0.10), 0.028, "dark_steel", segs=8)
        b.cylinder((s * 0.60, 0.72, AXLE_F + 0.10), (s * 0.54, 0.96, AXLE_F + 0.09), 0.016, "raw_steel", segs=6)
    # Front heavy steering tie-rod / drag link across front axle
    b.cylinder((-0.82, WHEEL_R - 0.05, AXLE_F - 0.13), (0.82, WHEEL_R - 0.05, AXLE_F - 0.13), 0.020, "raw_steel", segs=6)

    # Rear Heavy Multi-Leaf Spring Packs + U-Bolts + Angled Shocks (visible behind rear wheels!)
    for s in (-1, 1):
        lx = s * 0.56
        # 3 stacked curved spring steel leaf blades
        for k in range(3):
            dy = k * 0.024
            span = 0.62 - k * 0.10
            pts_l = [
                (lx, 0.66 - dy, AXLE_R - span),
                (lx, WHEEL_R + 0.08 - dy, AXLE_R - span * 0.45),
                (lx, WHEEL_R + 0.055 - dy, AXLE_R),
                (lx, WHEEL_R + 0.08 - dy, AXLE_R + span * 0.45),
                (lx, 0.66 - dy, AXLE_R + span),
            ]
            for a, c in zip(pts_l, pts_l[1:]):
                b.quad_prism(
                    [(lx - 0.036, a[1] - 0.008, a[2]), (lx + 0.036, a[1] - 0.008, a[2]),
                     (lx + 0.036, a[1] + 0.008, a[2]), (lx - 0.036, a[1] + 0.008, a[2])],
                    [(lx - 0.036, c[1] - 0.008, c[2]), (lx + 0.036, c[1] - 0.008, c[2]),
                     (lx + 0.036, c[1] + 0.008, c[2]), (lx - 0.036, c[1] + 0.008, c[2])],
                    "dark_steel",
                )
        # U-bolt clamp plate over rear axle
        b.box((lx - 0.055, WHEEL_R + 0.06, AXLE_R - 0.065), (lx + 0.055, WHEEL_R + 0.105, AXLE_R + 0.065), "raw_steel")
        # Rear heavy shock absorber angled inward to frame crossmember
        b.cylinder((s * 0.64, WHEEL_R - 0.02, AXLE_R - 0.12), (s * 0.56, 0.72, AXLE_R - 0.24), 0.028, "dark_steel", segs=8)
        b.cylinder((s * 0.56, 0.72, AXLE_R - 0.24), (s * 0.48, 0.94, AXLE_R - 0.34), 0.016, "raw_steel", segs=6)


# =============================================================================
# 5. BEARCAT G3 TACTICAL HARDWARE (Gun Ports, Turret, Rails, Running Boards, Mirrors)
# =============================================================================

def emit_tactical_hardware(b):
    """6 recessed circular gun ports, rotating tactical turret ring & blast hatch,
    roof perimeter gear rails, dual roof floodlights, comms antenna mast,
    diamond-plate running boards, rear step platform, grab handles & West Coast mirrors."""

    # --- A. 6 RECESSED CIRCULAR GUN PORTS (3 PER SIDE) WITH BEVELED COLLARS & HINGED LATCHES ---
    GUN_PORT_ZS = (0.38, 1.32, 2.24)
    GUN_PORT_Y = 1.48
    for s in (-1, 1):
        for zg in GUN_PORT_ZS:
            xh = s * X_BELT
            # Outer beveled steel flange ring (protruding 2.0 cm)
            b.cylinder((xh - s * 0.005, GUN_PORT_Y, zg), (xh + s * 0.020, GUN_PORT_Y, zg),
                       0.088, "dark_steel", segs=12, r1=0.076, cap0=False, cap1=True)
            # Dark recessed firing aperture ring inside collar
            b.cylinder((xh + s * 0.021, GUN_PORT_Y, zg), (xh - s * 0.025, GUN_PORT_Y, zg),
                       0.052, "chassis_grime", segs=12, cap0=False, cap1=True)
            # Hinged armored swivel cover latch plate (with top pivot pin & bottom lock lug)
            b.box((min(xh + s * 0.018, xh + s * 0.032), GUN_PORT_Y - 0.044, zg - 0.044),
                  (max(xh + s * 0.018, xh + s * 0.032), GUN_PORT_Y + 0.044, zg + 0.044), "armor_plate")
            # Hinge pivot barrel at top & latch handle tab at bottom
            b.cylinder((xh + s * 0.026, GUN_PORT_Y + 0.058, zg - 0.024),
                       (xh + s * 0.026, GUN_PORT_Y + 0.058, zg + 0.024), 0.010, "raw_steel", segs=6)
            b.box((min(xh + s * 0.020, xh + s * 0.038), GUN_PORT_Y - 0.068, zg - 0.016),
                  (max(xh + s * 0.020, xh + s * 0.038), GUN_PORT_Y - 0.042, zg + 0.016), "raw_steel")

    # --- B. ROOF ROTATING TACTICAL TURRET RING & ARMORED CIRCULAR BLAST HATCH ---
    tz = 0.42
    # Stepped bolted base flange ring seated on roof deck (y = 2.30 -> 2.34)
    b.cylinder((0.0, Y_ROOF - 0.005, tz), (0.0, Y_ROOF + 0.042, tz), 0.52, "dark_steel", segs=20, r1=0.49, cap0=False)
    # Rotating armored turret drum bearing collar (y = 2.34 -> 2.43)
    b.cylinder((0.0, Y_ROOF + 0.040, tz), (0.0, Y_ROOF + 0.130, tz), 0.46, "armor_plate", segs=20, r1=0.45, cap0=False)
    # 12 perimeter turret ring mounting bolts
    for k in range(12):
        ang = TAU * k / 12.0
        b.hex_bolt((0.495 * math.cos(ang), Y_ROOF + 0.042, tz + 0.495 * math.sin(ang)), (0, 1, 0), r=0.012, h=0.010)
    # Circular armored blast hatch cover with chamfered ballistic deflector rim (y = 2.43 -> 2.50)
    b.cylinder((0.0, Y_ROOF + 0.128, tz), (0.0, Y_ROOF + 0.172, tz), 0.46, "armor_plate", segs=20, r1=0.44, cap0=False)
    b.cylinder((0.0, Y_ROOF + 0.170, tz), (0.0, Y_ROOF + 0.198, tz), 0.44, "dark_steel", segs=20, r1=0.38, cap0=False)
    # Twin heavy hatch hinges on rear edge of turret ring + exterior hatch grab T-handle
    for s in (-1, 1):
        b.box((s * 0.18 - 0.025, Y_ROOF + 0.12, tz + 0.42),
              (s * 0.18 + 0.025, Y_ROOF + 0.19, tz + 0.49), "raw_steel")
    b.tube([(-0.14, Y_ROOF + 0.196, tz - 0.24), (-0.14, Y_ROOF + 0.248, tz - 0.24),
            (0.14, Y_ROOF + 0.248, tz - 0.24), (0.14, Y_ROOF + 0.196, tz - 0.24)], 0.013, "raw_steel", segs=6)
    # Low-profile folded ballistic turret shield lip on front arc of turret ring
    b.quad_prism(
        [(-0.30, Y_ROOF + 0.11, tz - 0.46), (0.30, Y_ROOF + 0.11, tz - 0.46),
         (0.28, Y_ROOF + 0.22, tz - 0.49), (-0.28, Y_ROOF + 0.22, tz - 0.49)],
        [(-0.30, Y_ROOF + 0.11, tz - 0.44), (0.30, Y_ROOF + 0.11, tz - 0.44),
         (0.28, Y_ROOF + 0.22, tz - 0.47), (-0.28, Y_ROOF + 0.22, tz - 0.47)],
        "dark_steel",
    )

    # --- C. ROOF PERIMETER GEAR RAILS, DUAL FLOODLIGHTS, NBC POD & COMMS ANTENNA MAST ---
    # Raised perimeter roof gear / tie-down rails (L & R + rear cross-rail)
    RAIL_Y = Y_ROOF + 0.14
    RAIL_X = 0.78
    for s in (-1, 1):
        b.tube([(s * RAIL_X, Y_ROOF, -0.58), (s * RAIL_X, RAIL_Y, -0.52),
                (s * RAIL_X, RAIL_Y, 2.70), (s * RAIL_X, Y_ROOF, 2.76)], 0.018, "dark_steel", segs=6, caps=False)
        for zr_p in (0.10, 1.05, 2.00):
            b.cylinder((s * RAIL_X, Y_ROOF, zr_p), (s * RAIL_X, RAIL_Y, zr_p), 0.015, "dark_steel", segs=6)
    # Rear cross gear rail
    b.tube([(-RAIL_X, RAIL_Y, 2.70), (RAIL_X, RAIL_Y, 2.70)], 0.017, "dark_steel", segs=6, caps=False)

    # Low-profile armored roof HVAC / NBC air-filtration unit behind turret
    b.bevel_box((-0.56, Y_ROOF - 0.005, 1.24), (0.56, Y_ROOF + 0.165, 2.18), "armor_plate", q=0.032)
    b.reg_face([(-0.46, Y_ROOF + 0.168, 1.36), (0.46, Y_ROOF + 0.168, 1.36),
                (0.46, Y_ROOF + 0.168, 2.06), (-0.46, Y_ROOF + 0.168, 2.06)], "grille_mesh", (0, 1, 0))

    # Dual front articulated roof tactical LED floodlights + dual rear scene floodlights
    for s in (-1, 1):
        # Front roof tactical floodlight (mounted forward-outboard of turret, top y = 2.51)
        fx, fz = s * 0.64, -0.58
        b.box((fx - 0.04, Y_ROOF, fz - 0.03), (fx + 0.04, Y_ROOF + 0.075, fz + 0.03), "dark_steel")
        b.bevel_box((fx - 0.115, Y_ROOF + 0.070, fz - 0.058), (fx + 0.115, Y_ROOF + 0.195, fz + 0.055), "dark_steel", q=0.015)
        b.decal([(fx + 0.095, Y_ROOF + 0.088, fz - 0.060), (fx - 0.095, Y_ROOF + 0.088, fz - 0.060),
                 (fx - 0.095, Y_ROOF + 0.178, fz - 0.060), (fx + 0.095, Y_ROOF + 0.178, fz - 0.060)],
                "floodlight", (0, 0, -1))
        # Rear scene LED floodlight pod on rear roof lip
        rz = 2.74
        b.bevel_box((s * 0.54 - 0.095, Y_ROOF + 0.02, rz - 0.04), (s * 0.54 + 0.095, Y_ROOF + 0.12, rz + 0.045), "dark_steel", q=0.012)
        b.decal([(s * 0.54 - 0.078, Y_ROOF + 0.035, rz + 0.047), (s * 0.54 + 0.078, Y_ROOF + 0.035, rz + 0.047),
                 (s * 0.54 + 0.078, Y_ROOF + 0.105, rz + 0.047), (s * 0.54 - 0.078, Y_ROOF + 0.105, rz + 0.047)],
                "floodlight", (0, 0, 1))

    # Ruggedized tactical comms antenna mast (reaches exact VEH_H = 2.580 m!) + dual GPS/LTE hockey-puck domes
    ax_m, az_m = -0.58, 2.46
    b.cylinder((ax_m, Y_ROOF, az_m), (ax_m, Y_ROOF + 0.045, az_m), 0.048, "dark_steel", segs=10)
    b.cylinder((ax_m, Y_ROOF + 0.045, az_m), (ax_m, Y_ROOF + 0.095, az_m), 0.026, "raw_steel", segs=8)   # Shock spring base
    b.cylinder((ax_m, Y_ROOF + 0.095, az_m), (ax_m, VEH_H, az_m), 0.016, "dark_steel", segs=8, r1=0.008)  # Stubby tactical VHF/UHF mast -> 2.580 m!
    # Dual low-profile tactical SATCOM / LTE puck antennas
    for px_p, pz_p in ((0.52, 2.44), (0.0, -0.44)):
        b.cylinder((px_p, Y_ROOF, pz_p), (px_p, Y_ROOF + 0.052, pz_p), 0.075, "dark_steel", segs=12, r1=0.062)

    # --- D. FULL-LENGTH DIAMOND-PLATE RUNNING BOARDS, REAR STEP PLATFORM & SERT GRAB HANDLES ---
    for s in (-1, 1):
        # Full-length heavy textured diamond-plate steel running board between wheel arches (z in [-1.24, +1.30])
        x_in, x_out = sorted((s * 1.00, s * X_FENDER))
        b.box((x_in, 0.50, -1.24), (x_out, 0.555, 1.30), "dark_steel", keys={"+y": "diamond_plate"})
        # Outer beveled safety lip
        b.box((min(s * 1.21, s * X_FENDER), 0.485, -1.24), (max(s * 1.21, s * X_FENDER), 0.555, 1.30), "dark_steel")
        # 4 heavy steel under-mounting gusset brackets to chassis frame
        for zg in (-1.02, -0.26, 0.48, 1.12):
            b.box((min(s * 0.48, s * 1.18), 0.47, zg - 0.028), (max(s * 0.48, s * 1.18), 0.505, zg + 0.028), "chassis_grime")

        # Full-length upper horizontal SERT operator roof-side grab rail (for operators standing on running boards!)
        b.tube([(s * 1.07, 2.13, -0.04), (s * 1.13, 2.13, -0.02),
                (s * 1.13, 2.13, 2.80), (s * 1.07, 2.13, 2.82)], 0.015, "dark_steel", segs=6, caps=False)
        for z_st in (0.68, 1.44, 2.18):
            b.cylinder((s * 1.055, 2.13, z_st), (s * 1.13, 2.13, z_st), 0.011, "raw_steel", segs=5)

        # 3 vertical tubular SERT operator grab handles per side (B-pillar, C-pillar, rear corner)
        for z_gh, x_g, y0_g, y1_g in ((-0.04, 1.18, 1.22, 1.92), (1.02, 1.18, 1.34, 1.96), (2.90, 1.18, 1.14, 1.96)):
            x_top = hull_x(y1_g)
            b.tube([
                (s * x_g, y0_g, z_gh), (s * (x_g + 0.052), y0_g + 0.03, z_gh),
                (s * (x_g + 0.052), Y_BELT, z_gh), (s * (x_top + 0.052), y1_g - 0.03, z_gh),
                (s * x_top, y1_g, z_gh),
            ], 0.014, "dark_steel", segs=6, caps=False)

    # Heavy Rear Tactical Step Platform (z = Z_REAR_HULL=2.96 to Z_REAR_STEP=3.20 -> exact L = 6.400 m!)
    b.box((-1.08, 0.48, Z_REAR_HULL - 0.02), (1.08, 0.56, Z_REAR_STEP), "dark_steel", keys={"+y": "diamond_plate"})
    # Angled corner bumper wings + Class-V tow receiver + dual rear recovery eyes
    for s in (-1, 1):
        b.quad_prism(
            [(s * 1.08, 0.48, Z_REAR_HULL - 0.02), (s * 1.08, 0.48, Z_REAR_STEP),
             (s * 1.08, 0.56, Z_REAR_STEP), (s * 1.08, 0.56, Z_REAR_HULL - 0.02)],
            [(s * 1.18, 0.49, Z_REAR_HULL - 0.02), (s * 1.18, 0.49, Z_REAR_STEP - 0.08),
             (s * 1.18, 0.56, Z_REAR_STEP - 0.08), (s * 1.18, 0.56, Z_REAR_HULL - 0.02)],
            "dark_steel",
        )
        # Rear recovery tow tab
        b.box((s * 0.44 - 0.022, 0.44, Z_REAR_STEP - 0.06), (s * 0.44 + 0.022, 0.52, Z_REAR_STEP + 0.0), "raw_steel")
        # Rear vertical operator grab handles on rear corner pillars (facing +Z)
        b.tube([(s * 0.96, 1.32, Z_REAR_HULL), (s * 0.96, 1.35, Z_REAR_HULL + 0.065),
                (s * 0.92, 1.98, Z_REAR_HULL + 0.065), (s * 0.92, 2.02, Z_REAR_HULL)],
               0.015, "dark_steel", segs=6, caps=False)
    # Center Class-V heavy tow hitch receiver
    b.box((-0.055, 0.40, Z_REAR_HULL - 0.08), (0.055, 0.49, Z_REAR_STEP - 0.02), "dark_steel")

    # --- E. HEAVY WEST COAST ARMORED SIDE MIRRORS (L & R) ---
    for s in (-1, 1):
        # Upper & lower tubular C-arm mounting brackets + diagonal brace
        b.tube([(s * 1.09, 2.02, -0.96), (s * 1.32, 2.02, -1.04), (s * 1.32, 1.56, -1.04), (s * 1.18, 1.56, -1.00)],
               0.012, "dark_steel", segs=6, caps=False)
        b.tube([(s * 1.18, 1.56, -1.00), (s * 1.32, 1.92, -1.04)], 0.009, "dark_steel", segs=5, caps=False)
        # Main large rectangular armored mirror housing + reflective chrome face
        mx0, mx1 = sorted((s * 1.24, s * 1.38))
        b.bevel_box((mx0, 1.66, -1.08), (mx1, 2.00, -1.015), "dark_steel", q=0.012)
        b.reg_face([(mx0 + 0.014, 1.68, -1.013), (mx1 - 0.014, 1.68, -1.013),
                    (mx1 - 0.014, 1.98, -1.013), (mx0 + 0.014, 1.98, -1.013)], "chrome", (0, 0, 1))
        # Lower convex spotter mirror housing + glass
        b.bevel_box((mx0 + 0.01, 1.54, -1.075), (mx1 - 0.01, 1.65, -1.018), "dark_steel", q=0.010)
        b.reg_face([(mx0 + 0.022, 1.555, -1.016), (mx1 - 0.022, 1.555, -1.016),
                    (mx1 - 0.022, 1.635, -1.016), (mx0 + 0.022, 1.635, -1.016)], "chrome", (0, 0, 1))


# =============================================================================
# 6. FULL 3D ARMORED TROOP INTERIOR (Visible through Ballistic Glazing)
# =============================================================================

def emit_interior(b):
    """Complete 3D armored cabin & troop compartment: dark floor & walls, sculpted cab
    dashboard + MDT screen + steering wheel, front bolstered captain seats, opposing
    rear troop bench seats, turret gunner stand & tactical rifle/breaching gear racks."""
    Y_FLR = 0.72
    Y_CEIL = 2.22
    XI_LO = 1.06
    XI_HI = 0.96

    # 1. Enclosed Armored Interior Tub (floor, roof headliner, front firewall, inner side walls, rear door backs)
    #    Floor deck (diamond-plate non-slip interior floor!)
    b.reg_face([(-XI_LO, Y_FLR, Z_HOOD_END + 0.05), (XI_LO, Y_FLR, Z_HOOD_END + 0.05),
                (XI_LO, Y_FLR, Z_REAR_HULL - 0.06), (-XI_LO, Y_FLR, Z_REAR_HULL - 0.06)], "diamond_plate", (0, 1, 0))
    #    Underside floor pan (solid dark armor belly closing hull from underneath!)
    b.reg_face([(-X_SKIRT, Y_SKIRT, Z_HOOD_END), (X_SKIRT, Y_SKIRT, Z_HOOD_END),
                (X_SKIRT, Y_SKIRT, Z_REAR_HULL), (-X_SKIRT, Y_SKIRT, Z_REAR_HULL)], "chassis_grime", (0, -1, 0))
    #    Front engine firewall closing nose behind radiator
    b.reg_face([(-X_SKIRT, Y_SKIRT, Z_HOOD_END), (X_SKIRT, Y_SKIRT, Z_HOOD_END),
                (X_BELT, Y_BELT, Z_HOOD_END), (-X_BELT, Y_BELT, Z_HOOD_END)], "chassis_grime", (0, 0, -1))
    b.reg_face([(-XI_LO, Y_FLR, Z_HOOD_END + 0.05), (XI_LO, Y_FLR, Z_HOOD_END + 0.05),
                (XI_LO, Y_BELT, Z_HOOD_END + 0.05), (-XI_LO, Y_BELT, Z_HOOD_END + 0.05)], "interior_wall", (0, 0, 1))
    #    Padded acoustic armored ceiling headliner (cut cleanly around circular turret hatch or recessed well)
    b.reg_face([(-0.84, Y_CEIL, Z_WS_TOP + 0.10), (0.84, Y_CEIL, Z_WS_TOP + 0.10),
                (0.84, Y_CEIL, Z_REAR_HULL - 0.08), (-0.84, Y_CEIL, Z_REAR_HULL - 0.08)], "interior_wall", (0, -1, 0))
    #    Inner side armor walls below windows (lower solid interior panels)
    for s in (-1, 1):
        b.reg_face([(s * XI_LO, Y_FLR, Z_HOOD_END + 0.05), (s * XI_LO, Y_FLR, Z_REAR_HULL - 0.06),
                    (s * XI_LO, Y_BELT, Z_REAR_HULL - 0.06), (s * XI_LO, Y_BELT, Z_HOOD_END + 0.05)],
                   "interior_wall", (-s, 0, 0))
        # Upper inner wall posts between windows (so interior is solid dark ballistic liner around window frames)
        for z0, z1 in ((-0.18, 0.14), (0.76, 1.30), (1.92, Z_REAR_HULL - 0.06)):
            b.reg_face([(s * XI_LO, Y_BELT, z0), (s * XI_LO, Y_BELT, z1),
                        (s * XI_HI, Y_HEADER, z1), (s * XI_HI, Y_HEADER, z0)], "interior_wall", (-s, -0.2, 0))
        # Inner upper cantrail ceiling coves
        b.reg_face([(s * XI_HI, Y_HEADER, Z_WS_TOP + 0.06), (s * XI_HI, Y_HEADER, Z_REAR_HULL - 0.06),
                    (s * 0.84, Y_CEIL, Z_REAR_HULL - 0.08), (s * 0.84, Y_CEIL, Z_WS_TOP + 0.10)],
                   "interior_wall", (-s * 0.7, -0.7, 0))
    #    Inner rear door lower armor backing
    b.reg_face([(-XI_LO, Y_FLR, Z_REAR_HULL - 0.06), (XI_LO, Y_FLR, Z_REAR_HULL - 0.06),
                (XI_LO, 1.66, Z_REAR_HULL - 0.06), (-XI_LO, 1.66, Z_REAR_HULL - 0.06)], "interior_wall", (0, 0, -1))
    #    Rear inner wheelhouse boxes inside troop compartment (tucked under rear benches)
    for s in (-1, 1):
        b.box((min(s * 0.70, s * XI_LO), Y_FLR, ARCH_REAR[0]),
              (max(s * 0.70, s * XI_LO), 1.12, ARCH_REAR[3]), "interior_wall")

    # 2. Sculpted Cab Dashboard, Instrument Binnacle, MDT Tactical Screen & Steering Wheel
    #    Main Ford F-550 / BearCat tactical dashboard spanning full cab width
    b.bevel_box((-1.04, 1.16, -1.10), (1.04, 1.56, -0.68), "interior_wall", q=0.025)
    #    Raised driver instrument binnacle + glowing cluster/MDT decal face angled toward driver
    b.bevel_box((-0.86, 1.54, -1.04), (-0.16, 1.68, -0.72), "dark_steel", q=0.018)
    b.decal([(-0.82, 1.54, -0.715), (-0.20, 1.54, -0.715),
             (-0.20, 1.66, -0.745), (-0.82, 1.66, -0.745)], "dash_cluster", (0, 0.25, 1))
    #    Center tactical electronics console (siren/light controller, dual VHF radios, rugged MDT laptop!)
    b.bevel_box((-0.18, Y_FLR, -0.96), (0.18, 1.32, -0.18), "dark_steel", q=0.018)
    #    MDT angled screen on swivel mount above center console (clearly visible through windshield!)
    b.cylinder((0.0, 1.32, -0.66), (0.0, 1.48, -0.66), 0.018, "raw_steel", segs=6)
    b.bevel_box((-0.16, 1.46, -0.70), (0.16, 1.68, -0.64), "dark_steel", q=0.010)
    b.decal([(-0.14, 1.48, -0.635), (0.14, 1.48, -0.635),
             (0.14, 1.66, -0.635), (-0.14, 1.66, -0.635)], "dash_cluster", (0, 0, 1))
    #    Steering column & 3-spoke heavy-duty tactical steering wheel (driver left side x = -0.52)
    sw_c = Vector((-0.52, 1.46, -0.48))
    b.cylinder((-0.52, 1.32, -0.76), sw_c, 0.032, "dark_steel", segs=8)
    sw_xf = Matrix.Translation(sw_c) @ rot("X", 62)
    sw_ring = [sw_xf @ Vector((0.20 * math.cos(t), 0.0, 0.20 * math.sin(t))) for t in (TAU * k / 14 for k in range(14))]
    b.tube(sw_ring, 0.016, "mudflap_rubber", segs=6, closed=True)
    b.cylinder(sw_xf @ Vector((0, -0.02, 0)), sw_xf @ Vector((0, 0.025, 0)), 0.055, "dark_steel", segs=8)
    for deg in (0, 180, 270):
        rad = math.radians(deg)
        b.tube([sw_c, sw_xf @ Vector((0.195 * math.cos(rad), 0.0, 0.195 * math.sin(rad)))], 0.012, "dark_steel", segs=4, caps=False)

    # 3. Front Captain Seats (Driver x = -0.54, Tactical Commander x = +0.54)
    for sx in (-0.54, 0.54):
        # Air-ride suspension pedestal
        b.box((sx - 0.14, Y_FLR, -0.32), (sx + 0.14, 1.06, -0.04), "dark_steel")
        # Contoured bolstered seat bottom cushion
        b.bevel_box((sx - 0.26, 1.06, -0.42), (sx + 0.26, 1.20, 0.06), "seat_cordura", q=0.035)
        # Sculpted reclined tactical backrest + side bolsters
        b.quad_prism(
            [(sx - 0.25, 1.18, -0.02), (sx + 0.25, 1.18, -0.02),
             (sx + 0.23, 1.82, 0.12), (sx - 0.23, 1.82, 0.12)],
            [(sx - 0.25, 1.18, 0.10), (sx + 0.25, 1.18, 0.10),
             (sx + 0.23, 1.82, 0.24), (sx - 0.23, 1.82, 0.24)],
            "seat_cordura",
        )
        # Contoured headrest
        b.bevel_box((sx - 0.12, 1.83, 0.10), (sx + 0.12, 2.02, 0.22), "seat_cordura", q=0.025)
        # Armrests
        for sa in (-1, 1):
            b.box((sx + sa * 0.25 - 0.025, 1.32, -0.32), (sx + sa * 0.25 + 0.025, 1.37, 0.02), "dark_steel")

    # 4. Opposing Rear Armored Troop Bench Seats (L & R walls, z in [0.42..2.72])
    for s in (-1, 1):
        # Armored under-bench gear stowage lockers
        x0, x1 = sorted((s * 0.56, s * XI_LO))
        b.box((x0, Y_FLR, 0.42), (x1, 1.14, 2.74), "dark_steel")
        # Thick Cordura padded longitudinal bench cushion
        b.bevel_box((min(s * 0.52, s * 1.04), 1.14, 0.42), (max(s * 0.52, s * 1.04), 1.24, 2.74), "seat_cordura", q=0.025)
        # Padded vertical backrest cushion along armored side wall
        b.bevel_box((min(s * 0.94, s * 1.05), 1.24, 0.44), (max(s * 0.94, s * 1.05), 1.66, 2.72), "seat_cordura", q=0.020)

    # 5. Turret Gunner Folding Stand, Vertical Grab Stanchion & Tactical Rifle / Breaching Gear Racks
    #    Vertical center grab stanchion & folding circular gunner platform directly beneath roof turret (z = 0.42)
    b.cylinder((-0.26, Y_FLR, 0.34), (-0.26, Y_CEIL, 0.34), 0.018, "raw_steel", segs=6)
    b.box((-0.24, 1.16, 0.20), (0.24, 1.20, 0.64), "diamond_plate")
    #    Dual vertical tactical rifle & breaching-tool racks behind front seats (z = 0.26, x = ±0.78)
    for s in (-1, 1):
        rx = s * 0.80
        # Steel rack frame
        b.box((rx - 0.16, Y_FLR, 0.24), (rx + 0.16, 1.62, 0.30), "dark_steel")
        # 2 stylized tactical patrol carbine silhouettes mounted vertically in each rack!
        for off in (-0.07, 0.07):
            gx = rx + off
            b.box((gx - 0.022, 0.86, 0.29), (gx + 0.022, 1.30, 0.34), "armor_plate")  # Receiver & buttstock
            b.cylinder((gx, 1.30, 0.315), (gx, 1.60, 0.315), 0.012, "raw_steel", segs=6)  # Barrel & handguard
        # Rugged Pelican hard tactical gear case on interior shelf
        b.bevel_box((rx - 0.18, Y_FLR, 2.38), (rx + 0.18, 0.96, 2.78), "armor_plate", q=0.018)


# =============================================================================
# 7. SEPARATE NODE: PUSH_BUMPER (Heavy Ram Bumper, D-Rings, Winch & Brush Guards)
# =============================================================================

def emit_push_bumper(b):
    """Heavy reinforced sloped steel front ram bumper with tow D-ring shackles,
    recessed winch fairlead & integrated tubular steel brush / headlight guards."""
    z_front = Z_BUMPER_TIP + 0.095  # -3.105 m so forged tow D-ring shackles reach exact -3.200 m!
    z_back = Z_NOSE + 0.08          # -2.84 m

    # 1. Main Faceted Multi-Plane Heavy Steel Ram Beam (tapered sloped outer corners, not a plain box!)
    b.quad_prism(
        [(-0.78, 0.56, z_front), (0.78, 0.56, z_front),
         (0.76, 0.88, z_front + 0.03), (-0.76, 0.88, z_front + 0.03)],
        [(-0.84, 0.52, z_back), (0.84, 0.52, z_back),
         (0.84, 0.90, z_back), (-0.84, 0.90, z_back)],
        "dark_steel",
    )
    # Diamond-plate tactical step top plate on push bumper
    b.reg_face([(-0.74, 0.885, z_front + 0.03), (0.74, 0.885, z_front + 0.03),
                (0.82, 0.905, z_back), (-0.82, 0.905, z_back)], "diamond_plate", (0, 1, 0))
    # Angled wrap-around bumper side wings sweeping back to front fenders
    for s in (-1, 1):
        b.quad_prism(
            [(s * 0.78, 0.56, z_front), (s * 0.84, 0.52, z_back),
             (s * 0.84, 0.90, z_back), (s * 0.76, 0.88, z_front + 0.03)],
            [(s * 1.06, 0.62, z_front + 0.14), (s * 1.12, 0.60, z_back + 0.10),
             (s * 1.12, 0.89, z_back + 0.10), (s * 1.06, 0.88, z_front + 0.14)],
            "dark_steel",
        )
    # Sloped lower armored skid-plate chin guard tying bumper to front frame rails
    b.quad_prism(
        [(-0.62, 0.56, z_front + 0.04), (0.62, 0.56, z_front + 0.04),
         (0.54, 0.46, z_back + 0.32), (-0.54, 0.46, z_back + 0.32)],
        [(-0.62, 0.59, z_front + 0.04), (0.62, 0.59, z_front + 0.04),
         (0.54, 0.49, z_back + 0.32), (-0.54, 0.49, z_back + 0.32)],
        "dark_steel",
    )

    # 2. Recessed Center Heavy Winch Fairlead (4 steel rollers + forged winch hook)
    b.box((-0.20, 0.66, z_front - 0.005), (0.20, 0.80, z_front + 0.055), "chassis_grime")
    b.cylinder((-0.16, 0.78, z_front - 0.002), (0.16, 0.78, z_front - 0.002), 0.015, "raw_steel", segs=8)
    b.cylinder((-0.16, 0.68, z_front - 0.002), (0.16, 0.68, z_front - 0.002), 0.015, "raw_steel", segs=8)
    for s in (-1, 1):
        b.cylinder((s * 0.16, 0.68, z_front - 0.002), (s * 0.16, 0.78, z_front - 0.002), 0.015, "raw_steel", segs=8)

    # 3. Dual Forged Heavy-Duty Tow D-Ring Recovery Shackles mounted on welded clevis tabs
    for s in (-1, 1):
        dx = s * 0.46
        # Heavy welded clevis lug tab protruding from bumper front
        b.bevel_box((dx - 0.028, 0.64, z_front - 0.075), (dx + 0.028, 0.78, z_front + 0.04), "dark_steel", q=0.008)
        # Shackle cross-pin
        b.cylinder((dx - 0.062, 0.71, z_front - 0.052), (dx + 0.062, 0.71, z_front - 0.052), 0.014, "raw_steel", segs=8)
        # Forged hanging U-shackle D-ring loop
        ring_pts = [
            (dx - 0.042, 0.71, z_front - 0.052),
            (dx - 0.048, 0.64, z_front - 0.078),
            (dx - 0.032, 0.57, z_front - 0.088),
            (dx + 0.032, 0.57, z_front - 0.088),
            (dx + 0.048, 0.64, z_front - 0.078),
            (dx + 0.042, 0.71, z_front - 0.052),
        ]
        b.tube(ring_pts, 0.015, "raw_steel", segs=6, caps=False)

    # 4. Integrated Heavy Ram Uprights & Wrap-Around Tubular Steel Brush / Headlight Guards
    for s in (-1, 1):
        # Heavy beveled vertical steel ram upright plates flanking the grille (with rubber push-pads!)
        b.quad_prism(
            [(s * 0.52 - 0.032, 0.86, z_front + 0.04), (s * 0.52 + 0.032, 0.86, z_front + 0.04),
             (s * 0.52 + 0.032, 1.38, z_front + 0.14), (s * 0.52 - 0.032, 1.38, z_front + 0.14)],
            [(s * 0.52 - 0.032, 0.86, z_back - 0.02), (s * 0.52 + 0.032, 0.86, z_back - 0.02),
             (s * 0.52 + 0.032, 1.38, z_back - 0.02), (s * 0.52 - 0.032, 1.38, z_back - 0.02)],
            "dark_steel",
        )
        # Heavy ribbed rubber PIT push-pad along front edge of each upright
        b.quad_prism(
            [(s * 0.52 - 0.026, 0.88, z_front + 0.012), (s * 0.52 + 0.026, 0.88, z_front + 0.012),
             (s * 0.52 + 0.026, 1.36, z_front + 0.112), (s * 0.52 - 0.026, 1.36, z_front + 0.112)],
            [(s * 0.52 - 0.026, 0.88, z_front + 0.042), (s * 0.52 + 0.026, 0.88, z_front + 0.042),
             (s * 0.52 + 0.026, 1.36, z_front + 0.142), (s * 0.52 - 0.026, 1.36, z_front + 0.142)],
            "mudflap_rubber",
        )
        # Wrap-around tubular steel headlight brush guard cages (upper & lower bars sweeping around corner!)
        for yg, zg_f in ((1.22, z_front + 0.13), (0.94, z_front + 0.09)):
            b.tube([
                (s * 0.52, yg, zg_f),
                (s * 1.00, yg, zg_f + 0.05),
                (s * 1.09, yg, z_back + 0.06),
            ], 0.018, "dark_steel", segs=6, caps=False)
        # Outer vertical brush-guard tie strut
        b.tube([(s * 1.00, 0.88, z_front + 0.14), (s * 1.00, 1.24, z_front + 0.18)], 0.018, "dark_steel", segs=6)
        # Outer gusset armor bolts
        for yb in (0.68, 0.80):
            b.hex_bolt((s * 0.68, yb, z_front + 0.01), (0, 0, -1), r=0.012, h=0.009)
    # Upper & mid horizontal heavy steel grille cross-bars spanning between uprights
    b.tube([(-0.52, 1.34, z_front + 0.14), (0.52, 1.34, z_front + 0.14)], 0.022, "dark_steel", segs=8)
    b.tube([(-0.52, 1.04, z_front + 0.09), (0.52, 1.04, z_front + 0.09)], 0.020, "dark_steel", segs=8)


# =============================================================================
# 8. SEPARATE NODES: STROBE_RED & STROBE_BLUE (360-Deg Tactical LED Lightheads)
# =============================================================================

def _emit_strobe_pod(b, center, half_ext, mat_key):
    """Emits a recessed stepped tactical Whelen ION-style LED lighthead pod."""
    cx, cy, cz = center
    hx, hy, hz = half_ext
    b.box((cx - hx, cy - hy, cz - hz), (cx + hx, cy + hy, cz + hz), "red_strobe_ref", mat_key=mat_key)


def emit_strobe_red(b):
    """Red recessed LED tactical lightheads: front grille, windshield brow visor,
    side body corners (L & R), and rear roof lip / upper corners."""
    # Front grille red tactical LED pods (left-outer & right-inner alternating with blue)
    _emit_strobe_pod(b, (-0.36, 1.12, Z_NOSE + 0.002), (0.075, 0.024, 0.018), "strobe_red")
    _emit_strobe_pod(b, (0.14, 1.12, Z_NOSE + 0.002), (0.075, 0.024, 0.018), "strobe_red")
    # Front brow visor LED lightheads above windshield (3 red alternating with 3 blue)
    for xb in (-0.72, -0.16, 0.44):
        _emit_strobe_pod(b, (xb, Y_HEADER - 0.01, Z_WS_TOP - 0.165), (0.095, 0.022, 0.018), "strobe_red")
    # Side body upper corner strobes (front corner on -X, rear corner on +X, and mid-fender markers)
    _emit_strobe_pod(b, (-X_HEADER - 0.018, Y_HEADER - 0.02, -0.62), (0.016, 0.026, 0.085), "strobe_red")
    _emit_strobe_pod(b, (X_HEADER + 0.018, Y_HEADER - 0.02, 2.66), (0.016, 0.026, 0.085), "strobe_red")
    # Side front-fender tactical intersection strobes
    _emit_strobe_pod(b, (-1.12, 1.18, -2.58), (0.016, 0.022, 0.068), "strobe_red")
    # Rear roof lip & rear upper corners (3 red alternating with 3 blue)
    for xb in (-0.74, -0.18, 0.46):
        _emit_strobe_pod(b, (xb, Y_HEADER + 0.055, Z_REAR_HULL + 0.008), (0.095, 0.024, 0.018), "strobe_red")


def emit_strobe_blue(b):
    """Blue recessed LED tactical lightheads paired symmetrically with Strobe_Red."""
    # Front grille blue tactical LED pods
    _emit_strobe_pod(b, (-0.14, 1.12, Z_NOSE + 0.002), (0.075, 0.024, 0.018), "strobe_blue")
    _emit_strobe_pod(b, (0.36, 1.12, Z_NOSE + 0.002), (0.075, 0.024, 0.018), "strobe_blue")
    # Front brow visor blue lightheads above windshield
    for xb in (-0.44, 0.16, 0.72):
        _emit_strobe_pod(b, (xb, Y_HEADER - 0.01, Z_WS_TOP - 0.165), (0.095, 0.022, 0.018), "strobe_blue")
    # Side body upper corner strobes (paired opposite to red)
    _emit_strobe_pod(b, (X_HEADER + 0.018, Y_HEADER - 0.02, -0.62), (0.016, 0.026, 0.085), "strobe_blue")
    _emit_strobe_pod(b, (-X_HEADER - 0.018, Y_HEADER - 0.02, 2.66), (0.016, 0.026, 0.085), "strobe_blue")
    # Side front-fender tactical intersection strobe (right side)
    _emit_strobe_pod(b, (1.12, 1.18, -2.58), (0.016, 0.022, 0.068), "strobe_blue")
    # Rear roof lip & rear upper corners
    for xb in (-0.46, 0.18, 0.74):
        _emit_strobe_pod(b, (xb, Y_HEADER + 0.055, Z_REAR_HULL + 0.008), (0.095, 0.024, 0.018), "strobe_blue")


# =============================================================================
# 9. SEPARATE NODES: 4 AXLE-CENTERED 37" DEEP-LUGGED HUTCHINSON BEADLOCK WHEELS
# =============================================================================

def emit_wheel(side):
    """Builds one heavy-duty 37x13.5R17 off-road military tire & 10-lug matte-black
    Hutchinson beadlock rim centered AT the axle (0, 0, 0).
    Bottom radial tread blocks contact exact local y = -WHEEL_R (-0.480 m) -> min_y = 0.000."""
    def go(b):
        hw = TIRE_HW            # 0.175 m half-width
        rc = TIRE_CARCASS_R     # 0.454 m tire carcass base radius
        r_rim = 0.255           # 17"+ heavy beadlock rim outer radius

        # 1. Sculpted 24-segment lathed tire carcass + deep-dish Hutchinson beadlock rim profile
        #    Profile points: (x_outboard, radius) from inner barrel -> tire -> outer beadlock -> hub
        prof = [
            (-hw * 0.90, 0.220),
            (-hw * 0.96, r_rim),
            (-hw * 1.00, 0.355),          # Inner sidewall bulge
            (-hw * 0.96, rc - 0.022),     # Inner shoulder chamfer
            (-hw * 0.80, rc),             # Inner tread crown
            (hw * 0.80,  rc),             # Outer tread crown
            (hw * 0.96,  rc - 0.022),     # Outer shoulder chamfer
            (hw * 1.00,  0.355),          # Outer sidewall bulge
            (hw * 0.92,  r_rim + 0.008),  # Outer tire bead seat
            (hw * 0.96,  r_rim),          # Raised Hutchinson outer beadlock ring lip
            (hw * 0.96,  0.218),          # Flat beadlock bolt ring face
            (hw * 0.72,  0.205),          # Deep recessed rim dish step
            (hw * 0.42,  0.140),          # Heavy 10-lug hub mounting flange
            (hw * 0.42,  0.000),          # Center cap closure
        ]
        keys = [
            "beadlock_rim", "tire_tread", "tire_tread", "tire_tread", "tire_tread",
            "tire_tread", "tire_tread", "tire_tread", "beadlock_rim", "beadlock_rim",
            "beadlock_rim", "beadlock_rim", "beadlock_rim",
        ]
        b.lathe_x(prof, 24, lambda i: keys[i], side=side, phase=0.0)

        # 2. Sculpted 3D Radial Deep-Lugged Military Off-Road Tread Blocks (20 staggered chevron pairs!)
        #    20 lugs (divisible by 4!) -> k=15 is at angle 3*pi/2 (bottom) with flat outer chord at exact y = -WHEEL_R!
        n_lugs = 20
        da_base = 0.088          # Angular half-width at lug root
        da_tip = 0.062           # Tapered beveled angular half-width at lug outer tip
        # Set corner radius to WHEEL_R / cos(da_tip) so bottom lug tip edges sit at exact y = -WHEEL_R (-0.4800 m)!
        r_tip = WHEEL_R / math.cos(da_tip)
        r_base = rc - 0.006

        for k in range(n_lugs):
            # Two staggered shoulder-to-center chevron lugs per pitch (outer shoulder + inner shoulder)
            for row, (x_in, x_out, ang_off, skew) in enumerate((
                (0.012, hw * 0.95, 0.0, 0.025),
                (-hw * 0.95, -0.012, PI / n_lugs, -0.025),
            )):
                a_c = TAU * k / n_lugs + ang_off
                # For exact ground contact at bottom (-pi/2), keep bottom lug (k=15, row=0) level in y!
                if row == 0:
                    r_use = r_tip
                    a0_b, a1_b = a_c - da_base, a_c + da_base
                    a0_t, a1_t = a_c - da_tip, a_c + da_tip
                    sk = 0.0 if (k % 5 == 0) else skew
                else:
                    r_use = WHEEL_R - 0.001
                    a0_b, a1_b = a_c - da_base, a_c + da_base
                    a0_t, a1_t = a_c - da_tip, a_c + da_tip
                    sk = skew

                xa_b, xb_b = x_in * side, x_out * side
                xa_t, xb_t = (x_in + 0.008) * side, (x_out - 0.010) * side
                base_q = [
                    (xa_b, r_base * math.sin(a0_b), r_base * math.cos(a0_b)),
                    (xb_b, r_base * math.sin(a0_b + sk), r_base * math.cos(a0_b + sk)),
                    (xb_b, r_base * math.sin(a1_b + sk), r_base * math.cos(a1_b + sk)),
                    (xa_b, r_base * math.sin(a1_b), r_base * math.cos(a1_b)),
                ]
                tip_q = [
                    (xa_t, r_use * math.sin(a0_t), r_use * math.cos(a0_t)),
                    (xb_t, r_use * math.sin(a0_t + sk), r_use * math.cos(a0_t + sk)),
                    (xb_t, r_use * math.sin(a1_t + sk), r_use * math.cos(a1_t + sk)),
                    (xa_t, r_use * math.sin(a1_t), r_use * math.cos(a1_t)),
                ]
                b.quad_prism(base_q, tip_q, "tire_tread", cap_a=False, cap_b=True)

        # 3. Heavy 10-Lug Matte-Black Hutchinson Beadlock Rim Details:
        #    a) 16 Perimeter Beadlock Ring Bolts around r = 0.236 m
        xb_ring = side * (hw * 0.96)
        for k in range(16):
            ang = TAU * k / 16.0
            b.hex_bolt((xb_ring, 0.236 * math.sin(ang), 0.236 * math.cos(ang)),
                       (side, 0, 0), r=0.010, h=0.011, reg_key="raw_steel")

        #    b) 10 Recessed Heavy-Duty Wheel Lug Nuts around r = 0.145 m (Ford F-550 10-lug hub!)
        x_lug = side * (hw * 0.44)
        for k in range(10):
            ang = TAU * k / 10.0
            yl, zl = 0.142 * math.sin(ang), 0.142 * math.cos(ang)
            b.cylinder((x_lug, yl, zl), (x_lug + side * 0.036, yl, zl), 0.015, "raw_steel", segs=6, r1=0.013, cap0=False)

        #    c) Central Heavy 4x4 Manual Locking Hub Housing + Knurled Selector Dial (flush inside fender!)
        b.cylinder((side * (hw * 0.42), 0.0, 0.0), (side * (hw * 0.86), 0.0, 0.0), 0.078, "dark_steel", segs=12, r1=0.072, cap0=False)
        b.cylinder((side * (hw * 0.86), 0.0, 0.0), (side * (hw * 0.94), 0.0, 0.0), 0.058, "raw_steel", segs=10, r1=0.052, cap0=False)
        # Locking hub selector bar (FREE / LOCK dial grip)
        b.box((min(side * (hw * 0.93), side * (hw * 0.99)), -0.016, -0.044),
              (max(side * (hw * 0.93), side * (hw * 0.99)), 0.016, 0.044), "dark_steel")

    return go


# =============================================================================
# 10. BUILD, EXPORT & SELF-VERIFICATION
# =============================================================================

REQUIRED_NODES = (
    "Body", "Push_Bumper", "Strobe_Red", "Strobe_Blue",
    "Wheel_FL", "Wheel_FR", "Wheel_RL", "Wheel_RR",
)


def build():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    mats = build_materials()

    root = bpy.data.objects.new("v15_ppb_sert_bearcat", None)
    bpy.context.scene.collection.objects.link(root)

    parts = []

    def add_part(name, pivot, local_space, *emitters):
        m = Mesh(name, pivot=pivot, local_space=local_space)
        for fn in emitters:
            fn(m)
        parts.append(m)

    add_part("Body", (0.0, 0.0, 0.0), False,
             emit_armored_hull, emit_chassis_and_suspension, emit_tactical_hardware, emit_interior)
    add_part("Push_Bumper", (0.0, 0.0, 0.0), False, emit_push_bumper)
    add_part("Strobe_Red", (0.0, 0.0, 0.0), False, emit_strobe_red)
    add_part("Strobe_Blue", (0.0, 0.0, 0.0), False, emit_strobe_blue)

    for nm, side, az in (
        ("Wheel_FL", -1, AXLE_F),
        ("Wheel_FR",  1, AXLE_F),
        ("Wheel_RL", -1, AXLE_R),
        ("Wheel_RR",  1, AXLE_R),
    ):
        add_part(nm, (side * WHEEL_X, WHEEL_R, az), True, emit_wheel(side))

    print("\n== Building V16 PPB SERT Lenco BearCat G3 ==")
    raw_total = 0
    for m in parts:
        t = m.tris()
        raw_total += t
        print(f"    {m.name:18s} {t:6,d} raw tris   mats={m.mats}")
        m.finish(mats, root)
    print(f"    RAW TOTAL          {raw_total:6,d} tris (target 12,000..16,000)")

    OUT.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.export_scene.gltf(
        filepath=str(OUT),
        export_format="GLB",
        export_yup=True,
        export_materials="EXPORT",
        export_tangents=True,
    )
    print(f"  Exported {OUT} ({OUT.stat().st_size:,} bytes)")


def verify_glb(path):
    """Strict self-checks directly on the exported GLB binary."""
    data = path.read_bytes()
    jl = struct.unpack_from("<I", data, 12)[0]
    g = json.loads(data[20:20 + jl])
    blob = data[20 + jl + 8:]

    nodes_by_name = {n["name"]: n for n in g["nodes"]}
    missing = [nm for nm in REQUIRED_NODES if nm not in nodes_by_name]
    assert not missing, f"Missing required GLB nodes: {missing}"

    total_tris = 0
    lo = np.full(3, 1e9, dtype=np.float64)
    hi = np.full(3, -1e9, dtype=np.float64)
    per_node = {}

    for nm in REQUIRED_NODES:
        nd = nodes_by_name[nm]
        assert "mesh" in nd, f"Node {nm} has no mesh"
        off = np.array(nd.get("translation", (0.0, 0.0, 0.0)), dtype=np.float64)
        n_tris = 0
        nlo = np.full(3, 1e9, dtype=np.float64)
        nhi = np.full(3, -1e9, dtype=np.float64)
        for prim in g["meshes"][nd["mesh"]]["primitives"]:
            n_tris += g["accessors"][prim["indices"]]["count"] // 3
            pos_acc = g["accessors"][prim["attributes"]["POSITION"]]
            nlo = np.minimum(nlo, off + np.array(pos_acc["min"], dtype=np.float64))
            nhi = np.maximum(nhi, off + np.array(pos_acc["max"], dtype=np.float64))
        total_tris += n_tris
        lo = np.minimum(lo, nlo)
        hi = np.maximum(hi, nhi)
        per_node[nm] = (n_tris, off, nlo, nhi)

    print(f"\n== GLB Verification: {path.name} ==")
    print(f"    Size      : {len(data) / 1e6:.2f} MB ({len(data):,} bytes)")
    print(f"    Triangles : {total_tris:,} (gate: {MIN_TRIS:,} <= tris <= {MAX_TRIS:,})")
    print(f"    Materials : {len(g['materials'])}  |  Images: {len(g.get('images', []))}")
    print(f"    X span    : {lo[0]:+.3f} .. {hi[0]:+.3f}  (width  = {hi[0] - lo[0]:.3f} m; body = {VEH_W:.2f} m + mirrors)")
    print(f"    Y span    : {lo[1]:+.6f} .. {hi[1]:+.3f}  (height = {hi[1] - lo[1]:.3f} m; target = {VEH_H:.2f} m)")
    print(f"    Z span    : {lo[2]:+.3f} .. {hi[2]:+.3f}  (length = {hi[2] - lo[2]:.3f} m; target = {VEH_L:.2f} m)")

    for nm in REQUIRED_NODES:
        nt, off, nlo, nhi = per_node[nm]
        print(f"    node {nm:14s} tris={nt:5,d}  origin=({off[0]:+.3f},{off[1]:+.3f},{off[2]:+.3f})  "
              f"y=[{nlo[1]:+.4f},{nhi[1]:+.4f}]")

    # 1. Triangle budget check
    assert MIN_TRIS <= total_tris <= MAX_TRIS, f"Triangle count {total_tris:,} outside [{MIN_TRIS:,}, {MAX_TRIS:,}]"

    # 2. Grounding & envelope checks
    assert abs(lo[1]) < 0.002, f"Ground contact failed: min_y = {lo[1]:+.6f} (expected 0.000)"
    assert abs((hi[2] - lo[2]) - VEH_L) < 0.12, f"Length {hi[2] - lo[2]:.3f} deviates from {VEH_L}"
    assert abs(hi[1] - VEH_H) < 0.05, f"Height {hi[1]:.3f} deviates from {VEH_H}"

    # 3. Wheel axle-centering & grounding checks
    for wn in ("Wheel_FL", "Wheel_FR", "Wheel_RL", "Wheel_RR"):
        _nt, off, nlo, nhi = per_node[wn]
        r_est = 0.5 * (nhi[1] - nlo[1])
        assert abs(off[1] - WHEEL_R) < 0.002, f"{wn}: origin.y={off[1]:.4f} != {WHEEL_R}"
        assert abs(r_est - WHEEL_R) < 0.008, f"{wn}: radius={r_est:.4f} != {WHEEL_R}"
        assert abs(nlo[1]) < 0.002, f"{wn}: min_y={nlo[1]:+.6f} != 0.000"

    # 4. Glazing material check (transparent BLEND and safe name for Godot fleet controller)
    glz_mats = [m for m in g["materials"] if m["name"] == "BearCat_Ballistic_Glazing"]
    assert len(glz_mats) == 1, "Missing BearCat_Ballistic_Glazing material"
    assert glz_mats[0].get("alphaMode") == "BLEND", f"Expected BLEND on glazing, got {glz_mats[0].get('alphaMode')}"
    assert "glass" not in glz_mats[0]["name"].lower() and "window" not in glz_mats[0]["name"].lower()

    # 5. Embedded PNG non-black verification
    assert len(g.get("images", [])) >= 4, f"Expected >= 4 packed PNGs, got {len(g.get('images', []))}"
    for i, im in enumerate(g["images"]):
        bv = g["bufferViews"][im["bufferView"]]
        raw = blob[bv.get("byteOffset", 0):bv.get("byteOffset", 0) + bv["byteLength"]]
        assert raw[:8] == b"\x89PNG\r\n\x1a\n", f"Image {i} is not valid PNG"
        p = TMP / f"verify_png_{i}.png"
        p.write_bytes(raw)
        img = bpy.data.images.load(str(p))
        img.colorspace_settings.name = "Non-Color"
        px = np.empty(len(img.pixels), dtype=np.float32)
        img.pixels.foreach_get(px)
        rgb = px.reshape(-1, img.channels)[:, :3] * 255.0
        peak, mean = float(rgb.max()), float(rgb.mean())
        print(f"    PNG {im.get('name', f'img_{i}'):24s} {img.size[0]:4d}x{img.size[1]:<4d}  "
              f"max RGB {peak:5.1f}  mean {mean:5.1f}")
        bpy.data.images.remove(img)
        req_peak = 120.0 if "glazing" in str(im.get("name", "")).lower() else MIN_PEAK
        assert peak >= req_peak, f"Packed PNG {im.get('name', i)} embedded black (max RGB {peak:.1f})"

    print("  [PASS] All V16 PPB SERT BearCat G3 GLB self-checks passed!\n")


# =============================================================================
# 11. STUDIO CYCLES 4-VIEW INSPECTION SHEET (--render <outdir>)
# =============================================================================

def render_inspection_sheet(out_dir):
    """Renders 4 denoised studio Cycles views (512x384, 32 samples) and composites a 1024x768 2x2 sheet.png."""
    out_dir.mkdir(parents=True, exist_ok=True)
    sc = bpy.context.scene

    # Clean light-grey studio cyclorama floor so matte charcoal armor & tires pop cleanly
    bpy.ops.mesh.primitive_plane_add(size=44.0, location=(0.0, 0.0, -0.001))
    floor = bpy.context.active_object
    fmat = bpy.data.materials.new("StudioFloor")
    fmat.use_nodes = True
    fbsdf = fmat.node_tree.nodes["Principled BSDF"]
    fbsdf.inputs["Base Color"].default_value = (0.44, 0.46, 0.49, 1.0)
    fbsdf.inputs["Roughness"].default_value = 0.72
    floor.data.materials.append(fmat)

    # Bright neutral studio world + 3-point + rim lighting to highlight faceted charcoal bevels
    w = bpy.data.worlds.new("StudioWorld")
    w.use_nodes = True
    w.node_tree.nodes["Background"].inputs[0].default_value = (0.64, 0.68, 0.74, 1.0)
    w.node_tree.nodes["Background"].inputs[1].default_value = 0.95
    sc.world = w

    def _add_sun(name, energy, color, rot_deg, angle_deg=6.0):
        lt = bpy.data.lights.new(name, "SUN")
        lt.energy = energy
        lt.color = color
        lt.angle = math.radians(angle_deg)
        ob = bpy.data.objects.new(name, lt)
        ob.rotation_euler = tuple(math.radians(a) for a in rot_deg)
        sc.collection.objects.link(ob)

    _add_sun("KeySun",  3.4, (1.00, 0.98, 0.95), (46, 12, -38), 7.0)
    _add_sun("FillSun", 1.5, (0.86, 0.92, 1.00), (54, -14, 142), 14.0)
    _add_sun("RimSun",  2.2, (0.94, 0.97, 1.00), (32, 0, 180), 5.0)

    cam = bpy.data.objects.new("StudioCam", bpy.data.cameras.new("StudioCam"))
    cam.data.clip_start = 0.05
    sc.collection.objects.link(cam)
    sc.camera = cam

    sc.render.engine = "CYCLES"
    sc.cycles.samples = 32
    sc.cycles.use_denoising = True
    sc.render.resolution_x = 512
    sc.render.resolution_y = 384
    sc.render.resolution_percentage = 100
    sc.render.image_settings.file_format = "PNG"
    try:
        sc.view_settings.view_transform = "AgX"
    except Exception:
        sc.view_settings.view_transform = "Standard"

    # 4 studio views in Godot space: (tag, cam_pos_godot, target_godot, lens_mm)
    views = [
        ("front_34",     ( 5.3, 2.10, -5.5), (0.0, 1.24, -0.15), 36.0),
        ("rear_34",      (-5.3, 2.20,  5.5), (0.0, 1.26,  0.18), 36.0),
        ("side_profile", ( 9.2, 1.38,  0.0), (0.0, 1.28,  0.00), 46.0),
        ("roof_detail",  ( 3.7, 4.30, -3.3), (0.0, 1.85, -0.10), 38.0),
    ]

    tiles = []
    for tag, cam_g, tgt_g, lens in views:
        cam.location = G2B @ Vector(cam_g)
        direction = (G2B @ Vector(tgt_g)) - cam.location
        cam.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
        cam.data.lens = lens
        fp = out_dir / f"{tag}.png"
        sc.render.filepath = str(fp)
        bpy.ops.render.render(write_still=True)

        img = bpy.data.images.load(str(fp))
        px = np.empty(len(img.pixels), dtype=np.float32)
        img.pixels.foreach_get(px)
        arr = px.reshape(img.size[1], img.size[0], img.channels)
        if arr.shape[2] == 3:
            rgba = np.ones((arr.shape[0], arr.shape[1], 4), dtype=np.float32)
            rgba[..., :3] = arr
        else:
            rgba = arr
        tiles.append(rgba)
        bpy.data.images.remove(img)

    # Composite 1024x768 2x2 contact sheet (Blender image rows are bottom-up: top row = front_34, rear_34)
    h, w, _ = tiles[0].shape
    sheet = np.zeros((h * 2, w * 2, 4), dtype=np.float32)
    sheet[h:2 * h, 0:w] = tiles[0]          # Top-left:     front_34
    sheet[h:2 * h, w:2 * w] = tiles[1]      # Top-right:    rear_34
    sheet[0:h, 0:w] = tiles[2]              # Bottom-left:  side_profile
    sheet[0:h, w:2 * w] = tiles[3]          # Bottom-right: roof_detail

    comp = bpy.data.images.new("v16_bearcat_sheet", w * 2, h * 2, alpha=True)
    comp.pixels.foreach_set(sheet.ravel())
    comp.update()
    comp.file_format = "PNG"
    sheet_path = out_dir / "sheet.png"
    comp.filepath_raw = str(sheet_path)
    comp.save()
    bpy.data.images.remove(comp)
    print(f"  [Inspection Sheet] wrote {sheet_path} ({w * 2}x{h * 2})")


def main():
    build()
    verify_glb(OUT)
    if RENDER is not None:
        render_inspection_sheet(RENDER)


if __name__ == "__main__":
    try:
        main()
    finally:
        shutil.rmtree(TMP, ignore_errors=True)
