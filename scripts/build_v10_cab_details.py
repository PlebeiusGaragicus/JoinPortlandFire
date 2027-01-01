"""
V10-L AAA PIERCE ENFORCER CAB INTERIOR & SIDE-MOUNT PUMP OPERATOR PANEL (Blender 5.3 BMesh + NumPy)

Run:
  /Applications/Blender.app/Contents/MacOS/Blender --background --python scripts/build_v10_cab_details.py

Exports ONLY:
  godot_sim/assets_v4/e9_cab_console_aaa.glb   (Layer 4 — Driver 1P Cab Interior Additions)
  godot_sim/assets_v4/e9_pump_panel_aaa.glb    (Layer 2 — Exterior Left-Side Pump Operator Panel)

Conventions:
  * Authored directly in GODOT space (X = right, Y = up, -Z = forward, metres), converted via G2B
    into Blender Z-up before glTF Y-up export so coordinates match Engine 9 `visual_pivot` 1-to-1.
  * All custom procedural textures are packed directly inside the exported GLBs (no loose PNGs
    written into godot_sim/textures/).
"""
import math
import shutil
import tempfile
from contextlib import contextmanager
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Euler, Matrix, Vector

ROOT = Path(__file__).resolve().parent.parent
OUT_GLB = ROOT / "godot_sim" / "assets_v4"

FONT_DIR = Path("/System/Library/Fonts/Supplemental")
FONT_BOLD = FONT_DIR / "Arial Bold.ttf"
FONT_BLACK = FONT_DIR / "Arial Black.ttf"
FONT_SERIF = FONT_DIR / "Georgia Bold.ttf"

PI = math.pi
G2B = Matrix(((1, 0, 0, 0), (0, 0, -1, 0), (0, 1, 0, 0), (0, 0, 0, 1)))
SHARP_ANGLE = math.radians(38.0)

# =============================================================================
# SHARED EXACT COORDINATE CONSTANTS (Matched 1:1 with engine9_cab_upgrade.gd)
# =============================================================================
GAUGE_ORIGIN = Vector((-0.620, 1.642, -3.922))
GAUGE_PITCH_DEG = -16.0
GAUGE_W = 0.568
GAUGE_H = 0.220
# (name, local_x, local_y, dial_r, bezel_od, sweep_deg_start_ccw, sweep_deg_end_cw)
GAUGE_DIALS = [
    ("speed", -0.146, +0.004, 0.068, 0.077, +135.0, -135.0),
    ("tach",  +0.024, +0.004, 0.068, 0.077, +135.0, -135.0),
    ("air",   +0.186, +0.045, 0.041, 0.048, +130.0, -130.0),
    ("water", +0.186, -0.052, 0.041, 0.048, +130.0, -130.0),
]

MDC_ORIGIN = Vector((-0.060, 1.675, -3.880))
MDC_YAW_DEG = -26.0
MDC_PITCH_DEG = -15.0
MDC_SCREEN_W = 0.294
MDC_SCREEN_H = 0.194

CENCOM_ORIGIN = Vector((-0.180, 2.535, -3.900))
CENCOM_PITCH_DEG = +32.0

# Pump panel local frame is mounted at (-1.10, 1.35, -1.15) on visual_pivot (Layer 2)
# Local X = 0 is panel face (-1.10); +X goes inward into truck skin; -X projects outward.
# Local Y in [-0.50, +0.50] -> world Y = 0.85..1.85.
# Local Z in [-0.19, +0.47] -> world Z = -1.34..-0.68 (clears door emblem at -1.35 & V10-B at -0.35!).
PUMP_Z0 = -0.19
PUMP_Z1 = +0.47
PUMP_ZC = 0.5 * (PUMP_Z0 + PUMP_Z1)  # +0.14
PUMP_W = PUMP_Z1 - PUMP_Z0           # 0.66 m
PUMP_H = 1.00                        # 1.00 m

TMP_TEX_DIR = Path(tempfile.mkdtemp(prefix="v10_cab_tex_"))
REPORT = []
_fonts = {}


def T(x, y, z):
    return Matrix.Translation((x, y, z))


def Rx(deg):
    return Matrix.Rotation(math.radians(deg), 4, "X")


def Ry(deg):
    return Matrix.Rotation(math.radians(deg), 4, "Y")


def Rz(deg):
    return Matrix.Rotation(math.radians(deg), 4, "Z")


def R(rx=0.0, ry=0.0, rz=0.0):
    return Euler((math.radians(rx), math.radians(ry), math.radians(rz)), "XYZ").to_matrix().to_4x4()


def new_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    _fonts.clear()


def lerp(a, b, t):
    return a + (b - a) * t


def smooth_path(pts, n=6):
    P = [Vector(p) for p in pts]
    P = [P[0] * 2 - P[1]] + P + [P[-1] * 2 - P[-2]]
    out = []
    for i in range(1, len(P) - 2):
        a, b, c, d = P[i - 1:i + 3]
        for k in range(n):
            t = k / n
            out.append(0.5 * (
                (2 * b)
                + (c - a) * t
                + (2 * a - 5 * b + 4 * c - d) * t * t
                + (3 * b - a - 3 * c + d) * t * t * t
            ))
    out.append(P[-2])
    return out


# =============================================================================
# 2D DRAWING & FONT RASTERIZATION FOR ULTRA-CRISP PROCEDURAL TEXTURES
# =============================================================================

def load_font(path):
    key = str(path)
    if key not in _fonts:
        try:
            _fonts[key] = bpy.data.fonts.load(key)
        except RuntimeError:
            _fonts[key] = None
    return _fonts[key]


def text_triangles(s, size=1.0, font=FONT_BOLD, res=5):
    cu = bpy.data.curves.new("txt", "FONT")
    cu.body = s
    cu.size = size
    cu.resolution_u = res
    f = load_font(font)
    if f:
        cu.font = f
    ob = bpy.data.objects.new("txt", cu)
    bpy.context.scene.collection.objects.link(ob)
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
    v[:, :2] -= ((lo + hi) * 0.5)[:2]
    return v, t


def draw_text(img, s, cx, cy, col, height, max_width=None, font=FONT_BOLD):
    """Rasterize crisp text directly into float RGB image (H, W, 3) where row 0 = top."""
    H, W, _ = img.shape
    v, t = text_triangles(s, 1.0, font, res=5)
    if len(v) == 0:
        return
    ext = v.max(0) - v.min(0)
    k = height / max(ext[1], 1e-6)
    if max_width is not None and ext[0] * k > max_width:
        k = max_width / max(ext[0], 1e-6)
    px = cx + v[:, 0] * k
    py = cy - v[:, 1] * k
    for a, b, c in t:
        xs, ys = px[[a, b, c]], py[[a, b, c]]
        x0, x1 = max(int(xs.min()), 0), min(int(xs.max()) + 2, W)
        y0, y1 = max(int(ys.min()), 0), min(int(ys.max()) + 2, H)
        if x1 <= x0 or y1 <= y0:
            continue
        gx, gy = np.meshgrid(np.arange(x0, x1) + 0.5, np.arange(y0, y1) + 0.5)
        e0 = (xs[1] - xs[0]) * (gy - ys[0]) - (ys[1] - ys[0]) * (gx - xs[0])
        e1 = (xs[2] - xs[1]) * (gy - ys[1]) - (ys[2] - ys[1]) * (gx - xs[1])
        e2 = (xs[0] - xs[2]) * (gy - ys[2]) - (ys[0] - ys[2]) * (gx - xs[2])
        inside = ((e0 >= 0) & (e1 >= 0) & (e2 >= 0)) | ((e0 <= 0) & (e1 <= 0) & (e2 <= 0))
        img[y0:y1, x0:x1][inside] = col


def draw_rect(img, x0, y0, x1, y1, col):
    H, W, _ = img.shape
    ix0, ix1 = max(0, int(round(x0))), min(W, int(round(x1)))
    iy0, iy1 = max(0, int(round(y0))), min(H, int(round(y1)))
    if ix1 > ix0 and iy1 > iy0:
        img[iy0:iy1, ix0:ix1] = col


def draw_rect_outline(img, x0, y0, x1, y1, col, th=2):
    draw_rect(img, x0, y0, x1, y0 + th, col)
    draw_rect(img, x0, y1 - th, x1, y1, col)
    draw_rect(img, x0, y0, x0 + th, y1, col)
    draw_rect(img, x1 - th, y0, x1, y1, col)


def draw_circle(img, cx, cy, r, col):
    H, W, _ = img.shape
    x0, x1 = max(0, int(cx - r - 1)), min(W, int(cx + r + 2))
    y0, y1 = max(0, int(cy - r - 1)), min(H, int(cy + r + 2))
    if x1 <= x0 or y1 <= y0:
        return
    gy, gx = np.mgrid[y0:y1, x0:x1] + 0.5
    m = (gx - cx) ** 2 + (gy - cy) ** 2 <= r * r
    img[y0:y1, x0:x1][m] = col


def draw_ring_arc(img, cx, cy, r_in, r_out, deg_ccw_start, deg_ccw_end, col):
    """Draw circular arc where angle=0 is 12 o'clock (+up), +deg is CCW (left), -deg is CW (right)."""
    H, W, _ = img.shape
    x0, x1 = max(0, int(cx - r_out - 2)), min(W, int(cx + r_out + 3))
    y0, y1 = max(0, int(cy - r_out - 2)), min(H, int(cy + r_out + 3))
    if x1 <= x0 or y1 <= y0:
        return
    gy, gx = np.mgrid[y0:y1, x0:x1] + 0.5
    dx = gx - cx
    dy = cy - gy  # +up
    dist = np.hypot(dx, dy)
    # angle from 12 o'clock (+Y): +CCW (left, dx<0), -CW (right, dx>0)
    ang = np.degrees(np.arctan2(-dx, dy))
    lo = min(deg_ccw_start, deg_ccw_end)
    hi = max(deg_ccw_start, deg_ccw_end)
    m = (dist >= r_in) & (dist <= r_out) & (ang >= lo) & (ang <= hi)
    img[y0:y1, x0:x1][m] = col


def draw_line(img, x0, y0, x1, y1, col, th=2.0):
    H, W, _ = img.shape
    bx0 = max(0, int(min(x0, x1) - th - 2))
    bx1 = min(W, int(max(x0, x1) + th + 3))
    by0 = max(0, int(min(y0, y1) - th - 2))
    by1 = min(H, int(max(y0, y1) + th + 3))
    if bx1 <= bx0 or by1 <= by0:
        return
    gy, gx = np.mgrid[by0:by1, bx0:bx1] + 0.5
    vx, vy = x1 - x0, y1 - y0
    l2 = vx * vx + vy * vy + 1e-8
    t = np.clip(((gx - x0) * vx + (gy - y0) * vy) / l2, 0.0, 1.0)
    px, py = x0 + t * vx, y0 + t * vy
    d2 = (gx - px) ** 2 + (gy - py) ** 2
    img[by0:by1, bx0:bx1][d2 <= (th * 0.5) ** 2] = col


def downsample(img, k=2):
    h, w, c = img.shape
    return img.reshape(h // k, k, w // k, k, c).mean((1, 3))


def save_tmp_png(arr_rgb, name):
    """Save (H, W, 3) float 0..1 sRGB array (row 0 = top) to TMP_TEX_DIR and return Path."""
    path = TMP_TEX_DIR / f"{name}.png"
    h, w, _ = arr_rgb.shape
    rgba = np.dstack([np.clip(arr_rgb, 0.0, 1.0), np.ones((h, w), dtype=np.float32)])
    img = bpy.data.images.new(name, width=w, height=h, alpha=True)
    img.pixels.foreach_set(np.flipud(rgba).astype(np.float32).ravel())
    img.filepath_raw = str(path)
    img.file_format = "PNG"
    img.save()
    bpy.data.images.remove(img)
    return path


# =============================================================================
# PROCEDURAL TEXTURE GENERATORS
# =============================================================================

def make_brushed_metal_tex(name, base=(0.68, 0.70, 0.73), horizontal=True):
    rng = np.random.default_rng(42 if horizontal else 99)
    H, W = 512, 512
    # Fine anisotropic streak noise
    streaks = rng.normal(0.0, 0.045, (H, 1) if horizontal else (1, W))
    fine = rng.normal(0.0, 0.025, (H, W))
    # Subtle lengthwise variation
    if horizontal:
        grad = np.sin(np.linspace(0, 6 * PI, W))[None, :] * 0.025
        val = streaks + fine * 0.45 + grad
    else:
        grad = np.sin(np.linspace(0, 6 * PI, H))[:, None] * 0.025
        val = streaks + fine * 0.45 + grad
    arr = np.zeros((H, W, 3), dtype=np.float32)
    for c in range(3):
        arr[:, :, c] = np.clip(base[c] + val, 0.05, 0.98)
    return save_tmp_png(arr, name)


def make_quilted_leather_tex():
    """Dark charcoal-black diamond-quilted upholstery leather with crisp red contrast stitches."""
    H, W = 512, 512
    rng = np.random.default_rng(7)
    gy, gx = np.mgrid[0:H, 0:W].astype(np.float32)
    # 6x6 diamond lattice (rotated 45 deg)
    period = W / 6.0
    u = ((gx + gy) % period) / period
    v = ((gx - gy) % period) / period
    du = np.minimum(u, 1.0 - u) * 2.0  # 0 at seam, 1 at center
    dv = np.minimum(v, 1.0 - v) * 2.0
    d_seam = np.minimum(du, dv)

    # Puffed leather pillow cushion shading inside each diamond
    puff = np.sqrt(np.clip(du * dv, 0.0, 1.0))
    # Subtle pebble leather micro-grain
    grain = rng.normal(0.0, 0.012, (H, W)).astype(np.float32)
    base_l = 0.068 + 0.055 * puff + grain
    # Dark creased seam trough
    crease = np.clip(d_seam / 0.14, 0.0, 1.0)
    luma = base_l * (0.35 + 0.65 * crease)

    arr = np.zeros((H, W, 3), dtype=np.float32)
    arr[:, :, 0] = np.clip(luma * 1.02, 0.01, 0.25)
    arr[:, :, 1] = np.clip(luma * 1.00, 0.01, 0.25)
    arr[:, :, 2] = np.clip(luma * 1.05, 0.01, 0.28)

    # Dashed crimson contrast stitching right along diamond edges
    on_u_seam = (du < 0.045) & (((((gx - gy) / 6.0) % 2.0)) < 1.15)
    on_v_seam = (dv < 0.045) & (((((gx + gy) / 6.0) % 2.0)) < 1.15)
    stitch = on_u_seam | on_v_seam
    arr[stitch] = (0.48, 0.06, 0.05)

    return save_tmp_png(arr, "v10_quilted_leather")


def make_gauge_cluster_tex():
    """Ultra-crisp 1024x512 (rendered 2x supersampled) 4-dial Pierce instrument face (NO baked needles!)."""
    W, H = 1024, 512
    k = 2
    img = np.full((H * k, W * k, 3), (0.045, 0.050, 0.058), dtype=np.float32)

    # Subtle dark brushed panel lines
    rng = np.random.default_rng(11)
    img += rng.normal(0.0, 0.008, (H * k, 1, 1)).astype(np.float32)

    def to_px(lx, ly):
        # GAUGE_W x GAUGE_H maps cleanly to [0..W*k] x [0..H*k] (top = +GAUGE_H/2)
        u = (lx / GAUGE_W) + 0.5
        v = 0.5 - (ly / GAUGE_H)
        return u * (W * k), v * (H * k)

    px_per_m_x = (W * k) / GAUGE_W
    px_per_m_y = (H * k) / GAUGE_H
    # Note: GAUGE_W / GAUGE_H = 0.568 / 0.220 = 2.582 vs W/H = 2.0 -> adjust ellipse/circle ratio!
    # Wait: to keep every circular dial 100% round on the quad, map a SQUARE aspect or account for px_per_m!
    # Actually, let's draw each dial using elliptical pixel radii (rx = r * px_per_m_x, ry = r * px_per_m_y)
    # OR even cleaner: choose texture W=1280, H=496 -> 1280/496 = 2.5806 == 0.568/0.220 = 2.5818 (1:1 square texels!!).
    # Let's rebuild with exact 1:1 square texels: 1280 x 496!
    W, H = 1280, 496
    img = np.full((H * k, W * k, 3), (0.038, 0.042, 0.048), dtype=np.float32)
    img += rng.normal(0.0, 0.006, (H * k, 1, 1)).astype(np.float32)
    px_per_m = (W * k) / GAUGE_W  # ~4507 px/m (almost identical in X and Y!)

    def to_px(lx, ly):
        u = (lx / GAUGE_W) + 0.5
        v = 0.5 - (ly / GAUGE_H)
        return u * (W * k), v * (H * k)

    def draw_dial(lx, ly, r_m, a_start, a_end, min_v, max_v, major_step, minor_step,
                  label_fmt, title, subtitle, zones, accent_col):
        cx, cy = to_px(lx, ly)
        R = r_m * px_per_m
        # Deep charcoal instrument face with inner subtle radial ring
        draw_circle(img, cx, cy, R * 1.03, (0.020, 0.023, 0.028))
        draw_circle(img, cx, cy, R * 0.96, (0.052, 0.058, 0.068))
        draw_circle(img, cx, cy, R * 0.91, (0.030, 0.034, 0.042))
        # Colored operating / danger zone arcs
        for v0, v1, zcol in zones:
            t0 = (v0 - min_v) / (max_v - min_v)
            t1 = (v1 - min_v) / (max_v - min_v)
            draw_ring_arc(img, cx, cy, R * 0.80, R * 0.90,
                          lerp(a_start, a_end, t0), lerp(a_start, a_end, t1), zcol)
        # Outer thin crisp scale track
        draw_ring_arc(img, cx, cy, R * 0.90, R * 0.925, a_start, a_end, (0.76, 0.82, 0.88))

        # Minor & major ticks
        n_minor = int(round((max_v - min_v) / minor_step))
        for i in range(n_minor + 1):
            val = min_v + i * minor_step
            t = (val - min_v) / (max_v - min_v)
            ang = math.radians(lerp(a_start, a_end, t))
            # +ang = CCW from 12 o'clock: dx = -sin(ang), dy = -cos(ang) (in screen y-down!)
            ux, uy = -math.sin(ang), -math.cos(ang)
            is_major = abs((val - min_v) % major_step) < 1e-4 or abs(((val - min_v) % major_step) - major_step) < 1e-4
            r0 = R * (0.70 if is_major else 0.79)
            r1 = R * 0.91
            tcol = (0.96, 0.97, 0.98) if is_major else (0.58, 0.68, 0.72)
            draw_line(img, cx + ux * r0, cy + uy * r0, cx + ux * r1, cy + uy * r1,
                      tcol, th=max(4.0, R * (0.028 if is_major else 0.015)))
            if is_major:
                rn = R * 0.54
                draw_text(img, label_fmt(val), cx + ux * rn, cy + uy * rn,
                          (0.95, 0.97, 0.99), height=R * 0.19, font=FONT_BOLD)

        # Title & unit labels
        draw_text(img, title, cx, cy - R * 0.22, accent_col, height=R * 0.145, max_width=R * 0.72)
        draw_text(img, subtitle, cx, cy + R * 0.38, (0.75, 0.80, 0.86), height=R * 0.125, max_width=R * 0.75)
        # Subtle dark center hub ring (3D pivot boss sits cleanly on top)
        draw_circle(img, cx, cy, R * 0.12, (0.10, 0.11, 0.13))

    # 1. Speedometer 0-70 MPH
    draw_dial(-0.146, +0.004, 0.068, +135.0, -135.0, 0, 70, 10, 5,
              lambda v: f"{int(v)}", "MPH", "PIERCE",
              [(0, 55, (0.10, 0.68, 0.42)), (55, 70, (0.96, 0.42, 0.06))],
              (0.32, 0.96, 0.66))

    # 2. Tachometer 0-2500 RPM (labeled 0..25 x100)
    draw_dial(+0.024, +0.004, 0.068, +135.0, -135.0, 0, 2500, 500, 100,
              lambda v: f"{int(v // 100)}", "RPM x100", "CUMMINS",
              [(600, 1900, (0.14, 0.72, 0.46)), (1900, 2200, (0.96, 0.66, 0.08)), (2200, 2500, (0.95, 0.12, 0.08))],
              (0.98, 0.76, 0.24))

    # 3. Air Brake 0-150 PSI
    draw_dial(+0.186, +0.045, 0.041, +130.0, -130.0, 0, 150, 30, 15,
              lambda v: f"{int(v)}", "AIR PSI", "BRAKE",
              [(0, 60, (0.96, 0.12, 0.08)), (60, 90, (0.96, 0.68, 0.08)), (90, 135, (0.14, 0.82, 0.36))],
              (0.98, 0.72, 0.22))

    # 4. Water Tank 0-500 GAL
    draw_dial(+0.186, -0.052, 0.041, +130.0, -130.0, 0, 500, 100, 50,
              lambda v: f"{int(v // 100)}", "H2O x100", "GAL",
              [(0, 100, (0.96, 0.14, 0.08)), (100, 200, (0.96, 0.66, 0.08)), (200, 500, (0.10, 0.68, 0.98))],
              (0.28, 0.84, 1.00))

    return save_tmp_png(downsample(img, k), "v10_gauge_dials")


def make_cencom_switches_tex():
    """Backlit Whelen CenCom Sapphire overhead switch panel faceplate (1024x256)."""
    W, H = 1024, 256
    k = 2
    img = np.full((H * k, W * k, 3), (0.040, 0.042, 0.048), dtype=np.float32)

    # Top title banner strip
    draw_rect(img, 24, 16, W * k - 24, 72, (0.09, 0.10, 0.12))
    draw_rect(img, 24, 70, W * k - 24, 76, (0.85, 0.14, 0.08))
    draw_text(img, "WHELEN CENCOM CORE  •  PORTLAND FIRE ENGINE 9", W * k * 0.5, 44,
              (0.94, 0.94, 0.96), height=32, max_width=W * k * 0.86)

    # Left slide switch legend block (x: 40..280)
    draw_rect_outline(img, 40, 100, 290, 468, (0.38, 0.40, 0.44), th=4)
    draw_text(img, "SLIDE SW", 165, 130, (0.96, 0.62, 0.16), height=28)
    for idx, lbl in enumerate(["POS 3", "POS 2", "POS 1", "OFF"]):
        yy = 190 + idx * 78
        col = (1.0, 0.22, 0.12) if idx == 0 else ((1.0, 0.62, 0.14) if idx < 3 else (0.55, 0.58, 0.62))
        draw_text(img, lbl, 225, yy, col, height=26)

    # 8 Illuminated Rocker Switch Backlit Legends (x: 320..1680)
    labels = [
        ("MASTER", "WARN", (1.0, 0.22, 0.14)),
        ("LIGHT",  "BAR",  (1.0, 0.26, 0.14)),
        ("OPTI",   "COM",  (0.20, 0.95, 0.42)),
        ("SCENE",  "LEFT", (1.0, 0.68, 0.18)),
        ("SCENE",  "RIGHT",(1.0, 0.68, 0.18)),
        ("Q2B",    "BRAKE",(1.0, 0.34, 0.14)),
        ("AIR",    "HORN", (1.0, 0.62, 0.16)),
        ("PUMP",   "ENG",  (0.24, 0.82, 1.00)),
    ]
    sx0 = 330
    pitch = 166
    for i, (l1, l2, col) in enumerate(labels):
        cx = sx0 + i * pitch + 76
        # Backlit switch legend bezel
        draw_rect(img, cx - 68, 108, cx + 68, 224, (0.12, 0.05, 0.04))
        draw_rect_outline(img, cx - 68, 108, cx + 68, 224, col, th=4)
        draw_text(img, l1, cx, 146, col, height=28, max_width=120)
        draw_text(img, l2, cx, 190, col, height=26, max_width=120)
        # Lower indicator bar
        draw_rect(img, cx - 54, 412, cx + 54, 456, (0.09, 0.04, 0.03))
        draw_rect_outline(img, cx - 54, 412, cx + 54, 456, (0.55, 0.18, 0.10), th=3)
        draw_text(img, "ON", cx, 434, (1.0, 0.45, 0.18), height=22)

    # Right rotary siren mode dial legend (x: 1700..2010)
    rcx, rcy = 1855, 292
    draw_circle(img, rcx, rcy, 128, (0.08, 0.08, 0.10))
    draw_ring_arc(img, rcx, rcy, 118, 126, -180, 180, (0.85, 0.42, 0.14))
    draw_text(img, "SIREN", rcx, 126, (1.0, 0.65, 0.18), height=28)
    for ang_d, slbl in [(+120, "MAN"), (+60, "HF"), (0, "WAIL"), (-60, "YELP"), (-120, "PHSR")]:
        a = math.radians(ang_d)
        draw_text(img, slbl, rcx - math.sin(a) * 102, rcy - math.cos(a) * 102,
                  (0.96, 0.72, 0.24), height=20)

    return save_tmp_png(downsample(img, k), "v10_cencom_switches")


def make_apx_radio_tex():
    """Motorola APX 8500 glowing backlit mobile radio control head LCD + keypad."""
    W, H = 512, 256
    k = 2
    img = np.full((H * k, W * k, 3), (0.050, 0.054, 0.060), dtype=np.float32)

    # Motorola top header
    draw_text(img, "MOTOROLA  APX 8500", W * k * 0.5, 36, (0.80, 0.84, 0.90), height=30)

    # Glowing dark-cyan LCD display screen (left/center)
    draw_rect(img, 44, 76, 700, 396, (0.04, 0.16, 0.24))
    draw_rect_outline(img, 44, 76, 700, 396, (0.28, 0.72, 0.96), th=5)
    # Top status bar inside LCD
    draw_rect(img, 50, 82, 694, 146, (0.08, 0.34, 0.52))
    draw_text(img, "PFR BOEC   FMA 09   RSSI ||||", 372, 114, (0.94, 0.98, 1.00), height=30, max_width=610)
    # Active channel readout
    draw_text(img, "OPS 1  DISPATCH", 372, 212, (0.36, 0.98, 0.82), height=52, max_width=610)
    draw_text(img, "UNIT: ENGINE 9   TAC 2", 372, 290, (0.98, 0.78, 0.26), height=36, max_width=610)
    # Bottom softkeys
    for i, sk in enumerate(["SCAN", "ZONE", "EMRG", "DIR"]):
        sx = 130 + i * 162
        draw_rect(img, sx - 68, 340, sx + 68, 386, (0.06, 0.24, 0.36))
        draw_text(img, sk, sx, 363, (0.85, 0.95, 1.0), height=24)

    # Right keypad panel
    draw_rect(img, 736, 76, 984, 396, (0.08, 0.09, 0.11))
    draw_rect_outline(img, 736, 76, 984, 396, (0.32, 0.35, 0.40), th=3)
    keys = ["1", "2", "3", "4", "5", "6", "7", "8", "9", "*", "0", "#"]
    for idx, ch in enumerate(keys):
        r, c = divmod(idx, 3)
        kx = 778 + c * 82
        ky = 118 + r * 72
        draw_rect(img, kx - 30, ky - 24, kx + 30, ky + 24, (0.14, 0.16, 0.20))
        draw_text(img, ch, kx, ky, (0.92, 0.76, 0.28), height=26)

    # Bottom backlit stripe
    draw_rect(img, 44, 430, 984, 476, (0.08, 0.09, 0.11))
    draw_text(img, "PORTLAND FIRE & RESCUE  •  800 MHz TRUNKED", W * k * 0.5, 453,
              (0.95, 0.52, 0.18), height=24, max_width=900)

    return save_tmp_png(downsample(img, k), "v10_apx_radio")


def make_pump_panel_face_tex():
    """Brushed stainless Pierce Pump Operator Panel face texture with engraved plaques (1024x1536)."""
    W, H = 768, 1152
    k = 2
    rng = np.random.default_rng(123)
    # Brushed stainless steel grain (horizontal brush lines)
    streaks = rng.normal(0.0, 0.032, (H * k, 1))
    fine = rng.normal(0.0, 0.016, (H * k, W * k))
    val = np.clip(0.68 + streaks + fine * 0.5, 0.48, 0.88)
    img = np.stack([val * 0.98, val * 1.00, val * 1.03], axis=-1).astype(np.float32)

    # Helper: convert pump panel local (z_local, y_local) -> pixel (px, py)
    # Local z in [PUMP_Z0, PUMP_Z1] maps to x in [0..W*k]; y in [-0.50, +0.50] maps to y in [H*k..0]
    def p2px(lz, ly):
        u = (lz - PUMP_Z0) / PUMP_W
        v = 0.5 - (ly / PUMP_H)
        return u * (W * k), v * (H * k)

    # Outer etched dark border line
    draw_rect_outline(img, 24, 24, W * k - 24, H * k - 24, (0.18, 0.20, 0.22), th=6)
    draw_rect_outline(img, 36, 36, W * k - 36, H * k - 36, (0.86, 0.88, 0.90), th=3)

    # Top Pierce nameplate banner (y = +0.39..+0.44)
    x0, y0 = p2px(PUMP_Z0 + 0.03, +0.445)
    x1, y1 = p2px(PUMP_Z1 - 0.03, +0.390)
    draw_rect(img, x0, y0, x1, y1, (0.58, 0.04, 0.04))
    draw_rect_outline(img, x0, y0, x1, y1, (0.88, 0.72, 0.24), th=5)
    draw_text(img, "PIERCE WATEROUS 1500 GPM  •  ENGINE 9", 0.5 * (x0 + x1), 0.5 * (y0 + y1),
              (0.96, 0.94, 0.88), height=42, max_width=(x1 - x0) * 0.92, font=FONT_BOLD)

    # Section divider horizontal engraved lines
    for ly in (+0.195, -0.145):
        lx0, py = p2px(PUMP_Z0 + 0.025, ly)
        lx1, _ = p2px(PUMP_Z1 - 0.025, ly)
        draw_rect(img, lx0, py - 4, lx1, py + 4, (0.20, 0.22, 0.25))

    # Master gauge header labels (below master dials at y = +0.215)
    for lz, txt in [(PUMP_ZC - 0.14, "MASTER INTAKE"), (PUMP_ZC + 0.14, "MASTER DISCHARGE")]:
        cx, cy = p2px(lz, +0.218)
        draw_rect(img, cx - 185, cy - 26, cx + 185, cy + 26, (0.08, 0.09, 0.11))
        draw_text(img, txt, cx, cy, (0.94, 0.95, 0.96), height=30, max_width=340)

    # 4 Color-Coded NFPA Discharge / Intake Identification Plaques above T-handles
    plaques = [
        (PUMP_ZC - 0.22, "CROSSLAY 1", "1.75 IN", (0.76, 0.06, 0.05), (0.98, 0.98, 0.98)),
        (PUMP_ZC - 0.075,"CROSSLAY 2", "1.75 IN", (0.90, 0.68, 0.04), (0.06, 0.06, 0.08)),
        (PUMP_ZC + 0.075,"DECK GUN",   "3.00 IN", (0.08, 0.34, 0.78), (0.98, 0.98, 0.98)),
        (PUMP_ZC + 0.22, "HYDRANT",    "INTAKE",  (0.08, 0.56, 0.20), (0.98, 0.98, 0.98)),
    ]
    for lz, l1, l2, bg, fg in plaques:
        cx, cy = p2px(lz, +0.025)
        draw_rect(img, cx - 146, cy - 42, cx + 146, cy + 42, bg)
        draw_rect_outline(img, cx - 146, cy - 42, cx + 146, cy + 42, (0.12, 0.13, 0.15), th=4)
        draw_text(img, l1, cx, cy - 16, fg, height=28, max_width=268)
        draw_text(img, l2, cx, cy + 20, fg, height=22, max_width=240)

    # FRC PumpBoss Electronic Pressure Governor screen graphic (left middle-lower)
    gx0, gy0 = p2px(PUMP_Z0 + 0.035, -0.175)
    gx1, gy1 = p2px(PUMP_Z0 + 0.265, -0.305)
    draw_rect(img, gx0, gy0, gx1, gy1, (0.06, 0.07, 0.08))
    draw_rect_outline(img, gx0, gy0, gx1, gy1, (0.28, 0.30, 0.34), th=6)
    draw_text(img, "FRC PUMPBOSS", 0.5 * (gx0 + gx1), gy0 + 34, (0.92, 0.92, 0.94), height=28)
    # Digital numeric windows
    draw_rect(img, gx0 + 24, gy0 + 68, gx1 - 24, gy0 + 138, (0.02, 0.12, 0.06))
    draw_text(img, "150 PSI  |  PRES", 0.5 * (gx0 + gx1), gy0 + 103, (0.20, 1.00, 0.42), height=36, max_width=(gx1 - gx0) * 0.85)
    draw_rect(img, gx0 + 24, gy0 + 156, gx1 - 24, gy0 + 226, (0.16, 0.04, 0.02))
    draw_text(img, "1150 RPM  •  OK", 0.5 * (gx0 + gx1), gy0 + 191, (1.00, 0.46, 0.14), height=34, max_width=(gx1 - gx0) * 0.85)

    # Lower intake label plates
    for lz, txt in [(PUMP_ZC, "6 IN STEAMER INTAKE"), (PUMP_ZC - 0.20, "2.5 AUX IN"), (PUMP_ZC + 0.21, "2.5 DISCH")]:
        cx, cy = p2px(lz, -0.458)
        draw_rect(img, cx - 150, cy - 22, cx + 150, cy + 22, (0.10, 0.11, 0.13))
        draw_text(img, txt, cx, cy, (0.95, 0.96, 0.96), height=24, max_width=280)

    # Tank level label on right strip
    cx, cy = p2px(PUMP_Z1 - 0.055, +0.218)
    draw_rect(img, cx - 64, cy - 24, cx + 64, cy + 24, (0.06, 0.28, 0.56))
    draw_text(img, "TANK", cx, cy, (0.96, 0.98, 1.0), height=24)

    return save_tmp_png(downsample(img, k), "v10_pump_panel_face")


def make_pump_gauge_dial_tex(name, title, subtitle, max_v, needle_val, compound=False):
    """Crisp white liquid-filled Ashcroft/Span fire pump pressure gauge dial face (512x512)."""
    S = 512
    k = 2
    img = np.full((S * k, S * k, 3), (0.92, 0.93, 0.94), dtype=np.float32)
    cx = cy = S * k * 0.5
    R = S * k * 0.46

    draw_circle(img, cx, cy, R * 1.02, (0.15, 0.16, 0.18))
    draw_circle(img, cx, cy, R * 0.97, (0.95, 0.96, 0.97))
    draw_ring_arc(img, cx, cy, R * 0.86, R * 0.90, +135, -135, (0.10, 0.12, 0.14))

    if compound:
        # Red vacuum zone -30..0 on lower left
        draw_ring_arc(img, cx, cy, R * 0.78, R * 0.86, +135, +90, (0.85, 0.12, 0.08))
        ticks = [(-30, "30"), (0, "0"), (100, "100"), (200, "200"), (300, "300"), (400, "400")]
        for i in range(44):
            t = i / 43.0
            ang = math.radians(lerp(+135, -135, t))
            ux, uy = -math.sin(ang), -math.cos(ang)
            r0 = R * (0.72 if i % 4 == 0 else 0.79)
            draw_line(img, cx + ux * r0, cy + uy * r0, cx + ux * R * 0.89, cy + uy * R * 0.89,
                      (0.10, 0.11, 0.13), th=6 if i % 4 == 0 else 3)
        for val, lbl in ticks:
            t = (val + 30.0) / 430.0
            ang = math.radians(lerp(+135, -135, t))
            ux, uy = -math.sin(ang), -math.cos(ang)
            col = (0.82, 0.10, 0.08) if val < 0 else (0.08, 0.10, 0.12)
            draw_text(img, lbl, cx + ux * R * 0.56, cy + uy * R * 0.56, col, height=R * 0.17)
        nt = (needle_val + 30.0) / 430.0
    else:
        draw_ring_arc(img, cx, cy, R * 0.78, R * 0.86, -65, -135, (0.85, 0.14, 0.08))
        for i in range(41):
            t = i / 40.0
            ang = math.radians(lerp(+135, -135, t))
            ux, uy = -math.sin(ang), -math.cos(ang)
            is_maj = (i % 5 == 0)
            r0 = R * (0.70 if is_maj else 0.79)
            draw_line(img, cx + ux * r0, cy + uy * r0, cx + ux * R * 0.89, cy + uy * R * 0.89,
                      (0.10, 0.11, 0.13), th=6 if is_maj else 3)
            if is_maj and (i % 10 == 0):
                v = int(round(t * max_v))
                draw_text(img, str(v), cx + ux * R * 0.55, cy + uy * R * 0.55,
                          (0.08, 0.10, 0.12), height=R * 0.18)
        nt = needle_val / float(max_v)

    draw_text(img, title, cx, cy - R * 0.22, (0.10, 0.12, 0.15), height=R * 0.14, max_width=R * 0.78)
    draw_text(img, subtitle, cx, cy + R * 0.34, (0.76, 0.10, 0.08), height=R * 0.13, max_width=R * 0.70)

    # Crisp black/red pressure needle on the exterior pump dial
    nang = math.radians(lerp(+135, -135, nt))
    ux, uy = -math.sin(nang), -math.cos(nang)
    draw_line(img, cx - ux * R * 0.16, cy - uy * R * 0.16, cx + ux * R * 0.78, cy + uy * R * 0.78,
              (0.08, 0.08, 0.10), th=16)
    draw_circle(img, cx, cy, R * 0.10, (0.12, 0.12, 0.14))
    draw_circle(img, cx, cy, R * 0.05, (0.75, 0.77, 0.80))

    return save_tmp_png(downsample(img, k), name)


# =============================================================================
# MATERIAL PALETTE & BUILDER
# =============================================================================

TEX_PATHS = {}

def init_textures():
    """Generate all crisp procedural PNGs once into TMP_TEX_DIR."""
    new_scene()
    TEX_PATHS["brushed_h"] = make_brushed_metal_tex("v10_brushed_h", (0.68, 0.70, 0.73), horizontal=True)
    TEX_PATHS["brushed_dark"] = make_brushed_metal_tex("v10_brushed_dark", (0.18, 0.19, 0.21), horizontal=True)
    TEX_PATHS["quilted_leather"] = make_quilted_leather_tex()
    TEX_PATHS["gauge_dials"] = make_gauge_cluster_tex()
    TEX_PATHS["cencom_switches"] = make_cencom_switches_tex()
    TEX_PATHS["apx_radio"] = make_apx_radio_tex()
    TEX_PATHS["pump_panel_face"] = make_pump_panel_face_tex()
    TEX_PATHS["pump_dial_intake"] = make_pump_gauge_dial_tex("v10_pump_dial_intake", "INTAKE", "PSI / VAC", 400, 62, compound=True)
    TEX_PATHS["pump_dial_disch"] = make_pump_gauge_dial_tex("v10_pump_dial_disch", "DISCHARGE", "PSI", 400, 150, compound=False)
    TEX_PATHS["pump_dial_line"] = make_pump_gauge_dial_tex("v10_pump_dial_line", "LINE PSI", "SPAN", 400, 125, compound=False)
    print(f"  [tex] Generated {len(TEX_PATHS)} crisp procedural textures in {TMP_TEX_DIR}")


# Material definitions: (mat_name, color_or_texkey, metallic, roughness, extras)
MAT_DEFS = {
    "brushed_alum":    ("Cab_Brushed_Aluminum",  "brushed_h",      0.86, 0.28, {}),
    "dark_anodized":   ("Cab_Dark_Anodized",     "brushed_dark",   0.72, 0.36, {}),
    "chrome":          ("Cab_Chrome",            (0.84, 0.85, 0.87), 1.0, 0.09, {}),
    "steel_black":     ("Cab_Steel_Black",       (0.055, 0.058, 0.065), 0.78, 0.42, {}),
    "matte_plastic":   ("Cab_Matte_Plastic",     (0.032, 0.034, 0.038), 0.05, 0.58, {}),
    "rubber":          ("Cab_Rubber",            (0.022, 0.023, 0.026), 0.0,  0.84, {}),
    "magnesium":       ("Cab_Toughbook_Mag",     (0.56, 0.58, 0.61), 0.82, 0.34, {}),
    "grab_red":        ("Cab_Safety_Red",        (0.68, 0.028, 0.022), 0.18, 0.26, {}),
    "seatbelt_orange": ("Cab_Seatbelt_Orange",   (0.92, 0.22, 0.015), 0.0,  0.65, {}),
    "leather_smooth":  ("Cab_Leather_Smooth",    (0.032, 0.033, 0.037), 0.0,  0.46, {}),
    "quilted_leather": ("Cab_Quilted_Leather",   "quilted_leather", 0.0, 0.50, {}),
    "emblem_gold":     ("Cab_Gold_Badge",        (0.86, 0.62, 0.14), 0.65, 0.28, {}),
    "gauge_dials":     ("Cab_Gauge_Dials",       "gauge_dials",    0.0,  0.22, {"emit_tex": 0.65}),
    "switch_backlight":("Cab_Switch_Backlight",  "cencom_switches",0.0,  0.24, {"emit_tex": 0.70}),
    "radio_lcd":       ("Cab_Radio_LCD",         "apx_radio",      0.0,  0.18, {"emit_tex": 0.85}),
    "rocker_red":      ("Cab_Rocker_Red",        (0.76, 0.05, 0.04), 0.0, 0.30, {"emit": 0.55}),
    "rocker_amber":    ("Cab_Rocker_Amber",      (0.92, 0.42, 0.04), 0.0, 0.30, {"emit": 0.45}),
    "rocker_black":    ("Cab_Rocker_Black",      (0.04, 0.04, 0.045),0.0, 0.42, {}),
    "map_lens":        ("Cab_MapLight_Lens",     (0.95, 0.82, 0.68), 0.0, 0.12, {"emit": 0.35}),
    "mdc_back":        ("Cab_MDC_Recess",        (0.012, 0.016, 0.022), 0.0, 0.15, {}),
    # Pump panel materials
    "pump_stainless":  ("Pump_Brushed_Steel",    "brushed_h",      0.90, 0.24, {}),
    "pump_face":       ("Pump_Panel_Face",       "pump_panel_face",0.72, 0.30, {}),
    "pump_dial_in":    ("Pump_Dial_Intake",      "pump_dial_intake",0.0, 0.18, {"emit_tex": 0.18}),
    "pump_dial_disch": ("Pump_Dial_Disch",       "pump_dial_disch", 0.0, 0.18, {"emit_tex": 0.18}),
    "pump_dial_line":  ("Pump_Dial_Line",        "pump_dial_line",  0.0, 0.18, {"emit_tex": 0.18}),
    "brass":           ("Pump_Brass",            (0.78, 0.54, 0.14), 0.96, 0.24, {}),
    "t_red":           ("Pump_Handle_Red",       (0.72, 0.03, 0.025), 0.12, 0.30, {}),
    "t_yellow":        ("Pump_Handle_Yellow",    (0.92, 0.66, 0.02),  0.10, 0.30, {}),
    "t_blue":          ("Pump_Handle_Blue",      (0.05, 0.26, 0.78),  0.12, 0.30, {}),
    "t_green":         ("Pump_Handle_Green",     (0.05, 0.54, 0.16),  0.12, 0.30, {}),
    "t_orange":        ("Pump_Handle_Orange",    (0.92, 0.30, 0.02),  0.10, 0.32, {}),
    "pump_flood_lens": ("Pump_TaskLight_Lens",   (0.96, 0.98, 1.00),  0.0,  0.10, {"emit": 1.60}),
}


def get_mat(key):
    mname, col, metal, rough, ex = MAT_DEFS[key]
    m = bpy.data.materials.get(mname)
    if m:
        return m
    m = bpy.data.materials.new(mname)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    bsdf.inputs["Metallic"].default_value = metal
    bsdf.inputs["Roughness"].default_value = rough
    if isinstance(col, str):
        tex = nt.nodes.new("ShaderNodeTexImage")
        img = bpy.data.images.load(str(TEX_PATHS[col]), check_existing=True)
        img.pack()
        tex.image = img
        nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
        if "emit_tex" in ex:
            nt.links.new(tex.outputs["Color"], bsdf.inputs["Emission Color"])
            bsdf.inputs["Emission Strength"].default_value = ex["emit_tex"]
    else:
        bsdf.inputs["Base Color"].default_value = (*col, 1.0)
        if "emit" in ex:
            bsdf.inputs["Emission Color"].default_value = (*col, 1.0)
            bsdf.inputs["Emission Strength"].default_value = ex["emit"]
    return m


class Builder:
    def __init__(self, name):
        self.name = name
        self.bm = bmesh.new()
        self.uv = self.bm.loops.layers.uv.new("UVMap")
        self.mats = []
        self.M = Matrix.Identity(4)

    @contextmanager
    def at(self, m):
        old = self.M
        self.M = old @ m
        yield self
        self.M = old

    def _mi(self, key):
        if key not in self.mats:
            self.mats.append(key)
        return self.mats.index(key)

    def _v(self, p):
        return self.bm.verts.new(G2B @ (self.M @ Vector(p)))

    def _face(self, vs, mi, uvs=None):
        f = self.bm.faces.new(vs)
        f.material_index = mi
        f.smooth = True
        if uvs:
            for lp, q in zip(f.loops, uvs):
                lp[self.uv].uv = q
        return f

    def rings(self, rings, mat, closed=True, cap=True, loop=False, uv=(1.0, 1.0), mats=None):
        n = len(rings[0])
        vs = [[self._v(p) for p in r] for r in rings]
        run = [0.0]
        for a, b in zip(rings, rings[1:]):
            run.append(run[-1] + (Vector(b[0]) - Vector(a[0])).length)
        faces = []
        spans = len(rings) if loop else len(rings) - 1
        for i in range(spans):
            a, b = vs[i], vs[(i + 1) % len(vs)]
            mi = self._mi(mats[i] if mats else mat)
            v0 = run[i] * uv[1]
            v1 = (run[i + 1] if i + 1 < len(run) else run[-1]) * uv[1]
            for j in range(n if closed else n - 1):
                k = (j + 1) % n
                u0, u1 = j / n * uv[0], (j + 1) / n * uv[0]
                faces.append(self._face((a[j], a[k], b[k], b[j]), mi, ((u0, v0), (u1, v0), (u1, v1), (u0, v1))))
        if cap and closed and not loop:
            faces.append(self._face(vs[0][::-1], self._mi(mats[0] if mats else mat)))
            faces.append(self._face(vs[-1], self._mi(mats[-1] if mats else mat)))
        bmesh.ops.recalc_face_normals(self.bm, faces=faces)
        return faces

    def sweep(self, path, rx, mat, ry=None, up=None, segs=12, rect=False, cap=True, loop=False, uv=(1.0, 1.0)):
        P = [Vector(p) for p in path]
        n = len(P)
        ry = rx if ry is None else ry
        RX = rx if isinstance(rx, (list, tuple)) else [rx] * n
        RY = ry if isinstance(ry, (list, tuple)) else [ry] * n
        if rect:
            c = 0.72
            prof = [(1, -c), (1, c), (0.92, 0.92), (c, 1), (-c, 1), (-0.92, 0.92),
                    (-1, c), (-1, -c), (-0.92, -0.92), (-c, -1), (c, -1), (0.92, -0.92)]
        else:
            prof = [(math.cos(2 * PI * i / segs), math.sin(2 * PI * i / segs)) for i in range(segs)]
        out, side = [], None
        for i in range(n):
            t = P[(i + 1) % n] - P[i - 1] if loop else P[min(i + 1, n - 1)] - P[max(i - 1, 0)]
            t.normalize()
            if up is not None:
                side = t.cross(Vector(up))
            elif side is None:
                ref = Vector((0, 0, 1)) if abs(t.z) < 0.8 else Vector((1, 0, 0))
                side = t.cross(ref)
            else:
                side = side - t * side.dot(t)
            side.normalize()
            nrm = side.cross(t)
            out.append([P[i] + side * (a * RX[i]) + nrm * (b * RY[i]) for a, b in prof])
        return self.rings(out, mat, cap=cap, loop=loop, uv=uv)

    def lathe(self, profile, origin, axis, mat, segs=24, cap=True, rfn=None):
        ax = Vector(axis).normalized()
        ref = Vector((0, 0, 1)) if abs(ax.z) < 0.8 else Vector((1, 0, 0))
        a = ax.cross(ref).normalized()
        b = ax.cross(a)
        o = Vector(origin)
        rg = []
        for r, h in profile:
            r = max(r, 1e-4)
            rg.append([
                o + ax * h + (a * math.cos(q) + b * math.sin(q)) * (r * (rfn(q) if rfn else 1.0))
                for q in (2 * PI * i / segs for i in range(segs))
            ])
        return self.rings(rg, mat, cap=cap)

    def ring_bezel(self, origin, axis, r_in, r_out, depth, mat, segs=32, bevel=0.0025):
        """Hollow machined circular bezel ring along `axis` from h=0 to h=depth."""
        ax = Vector(axis).normalized()
        ref = Vector((0, 0, 1)) if abs(ax.z) < 0.8 else Vector((1, 0, 0))
        a = ax.cross(ref).normalized()
        b = ax.cross(a)
        o = Vector(origin)
        # Closed cross-section loop around the tube wall: 6 profile points
        prof = [
            (r_in, 0.0),
            (r_out, 0.0),
            (r_out, max(0.0, depth - bevel)),
            (r_out - bevel, depth),
            (r_in + bevel, depth),
            (r_in, max(0.0, depth - bevel)),
        ]
        rg = []
        for r, h in prof:
            rg.append([
                o + ax * h + (a * math.cos(q) + b * math.sin(q)) * r
                for q in (2 * PI * i / segs for i in range(segs))
            ])
        return self.rings(rg, mat, closed=True, cap=False, loop=True)

    def disc(self, origin, axis, radius, mat, segs=32, planar_uv=True):
        """Circular dial disc facing `axis` with exact [0..1] planar UVs."""
        ax = Vector(axis).normalized()
        if abs(ax.z) > 0.8:
            # Facing +Z: right = +X, up = +Y
            right = Vector((1, 0, 0)) if ax.z > 0 else Vector((-1, 0, 0))
            up = Vector((0, 1, 0))
        elif abs(ax.x) > 0.8:
            # Facing -X: right = +Z, up = +Y
            right = Vector((0, 0, 1)) if ax.x < 0 else Vector((0, 0, -1))
            up = Vector((0, 1, 0))
        else:
            right = Vector((1, 0, 0))
            up = ax.cross(right).normalized()
        o = Vector(origin)
        mi = self._mi(mat)
        vs = []
        uvs = []
        for i in range(segs):
            q = 2 * PI * i / segs
            cx, cy = math.cos(q), math.sin(q)
            vs.append(self._v(o + (right * cx + up * cy) * radius))
            uvs.append((0.5 + 0.5 * cx, 0.5 + 0.5 * cy))
        f = self._face(vs, mi, uvs if planar_uv else None)
        f.normal_update()
        want = (G2B @ self.M).to_3x3() @ ax
        if f.normal.dot(want) < 0:
            f.normal_flip()
        return f

    def quad(self, center, w, h, mat, facing="+Z"):
        """Flat rectangular textured quad with exact [0..1] UVs (u=left->right, v=bottom->top)."""
        cx, cy, cz = center
        hw, hh = w * 0.5, h * 0.5
        if facing == "+Z":
            pts = [(cx - hw, cy - hh, cz), (cx + hw, cy - hh, cz),
                   (cx + hw, cy + hh, cz), (cx - hw, cy + hh, cz)]
            want_v = Vector((0, 0, 1))
        elif facing == "-X":
            pts = [(cx, cy - hh, cz - hw), (cx, cy - hh, cz + hw),
                   (cx, cy + hh, cz + hw), (cx, cy + hh, cz - hw)]
            want_v = Vector((-1, 0, 0))
        else:
            raise ValueError(facing)
        vs = [self._v(p) for p in pts]
        f = self._face(vs, self._mi(mat), ((0, 0), (1, 0), (1, 1), (0, 1)))
        f.normal_update()
        want = (G2B @ self.M).to_3x3() @ want_v
        if f.normal.dot(want) < 0:
            f.normal_flip()
        return f

    def _merge(self, tmp, mat, uv_scale):
        mi = self._mi(mat)
        tmp.normal_update()
        vm = {v: self._v(v.co) for v in tmp.verts}
        for f in tmp.faces:
            n = f.normal
            ax = max(range(3), key=lambda i: abs(n[i]))
            iu, iv = ((2, 1), (0, 2), (0, 1))[ax]
            self._face([vm[v] for v in f.verts], mi,
                       [(v.co[iu] * uv_scale, v.co[iv] * uv_scale) for v in f.verts])
        tmp.free()

    def box(self, c, s, mat, rot=None, bevel=0.004, uv_scale=1.0):
        tmp = bmesh.new()
        bmesh.ops.create_cube(tmp, size=1.0)
        for v in tmp.verts:
            v.co = Vector((v.co.x * s[0], v.co.y * s[1], v.co.z * s[2]))
        bevel = min(bevel, min(s) * 0.44)
        if bevel > 0:
            bmesh.ops.bevel(tmp, geom=tmp.edges[:], offset=bevel, segments=2, profile=0.5, affect="EDGES")
        with self.at(T(*c) @ (rot or Matrix.Identity(4))):
            self._merge(tmp, mat, uv_scale)

    def finish(self, path):
        bm = self.bm
        for e in bm.edges:
            if len(e.link_faces) == 2 and e.calc_face_angle(0.0) > SHARP_ANGLE:
                e.smooth = False
        tris = sum(len(f.verts) - 2 for f in bm.faces)
        me = bpy.data.meshes.new(self.name)
        bm.to_mesh(me)
        bm.free()
        for k in self.mats:
            me.materials.append(get_mat(k))
        ob = bpy.data.objects.new(self.name, me)
        bpy.context.scene.collection.objects.link(ob)
        bpy.ops.object.select_all(action="DESELECT")
        ob.select_set(True)
        bpy.context.view_layer.objects.active = ob
        bpy.ops.export_scene.gltf(
            filepath=str(path),
            export_format="GLB",
            use_selection=True,
            export_apply=True,
            export_yup=True,
            export_materials="EXPORT",
        )
        co = np.array([v.co[:] for v in me.vertices])
        lo, hi = co.min(0), co.max(0)
        # Convert Blender Z-up back to Godot Y-up for report: (X, Z, -Y)
        REPORT.append((
            path.name, path.stat().st_size, tris,
            (hi[0] - lo[0], hi[2] - lo[2], hi[1] - lo[1]),
            (lo[0], lo[2], -hi[1]), (hi[0], hi[2], -lo[1]),
            len(self.mats),
        ))


# =============================================================================
# 1. AAA PIERCE ENFORCER CAB INTERIOR CONSOLE & DETAILS (Layer 4)
# =============================================================================

def emit_gauge_bezel_housing(b):
    """Brushed aluminum Pierce instrument panel + 4 deep machined chrome bezels + crisp dials."""
    with b.at(T(*GAUGE_ORIGIN) @ Rx(GAUGE_PITCH_DEG)):
        # Main CNC brushed aluminum surround fascia plate (flush proud of legacy flat quad)
        b.box((0.0, 0.0, -0.002), (GAUGE_W + 0.022, GAUGE_H + 0.020, 0.014), "brushed_alum", bevel=0.004, uv_scale=3.0)
        # Outer dark anodized perimeter trim frame & slight anti-glare top brow lip
        b.box((0.0, +GAUGE_H * 0.5 + 0.008, +0.012), (GAUGE_W + 0.024, 0.010, 0.028), "dark_anodized", bevel=0.003)
        b.box((0.0, -GAUGE_H * 0.5 - 0.008, +0.005), (GAUGE_W + 0.024, 0.010, 0.014), "dark_anodized", bevel=0.003)
        for sx in (-1.0, 1.0):
            b.box((sx * (GAUGE_W * 0.5 + 0.010), 0.0, +0.006), (0.012, GAUGE_H + 0.024, 0.016), "dark_anodized", bevel=0.003)

        # High-resolution 4-dial instrument faceplate (NO painted needles — real 3D needles in Godot!)
        b.quad((0.0, 0.0, +0.0060), GAUGE_W, GAUGE_H, "gauge_dials", facing="+Z")

        # 4 Deep Sculpted Chrome + Brushed-Aluminum Stepped Gauge Bezels
        for _nm, lx, ly, dial_r, bezel_od, _a0, _a1 in GAUGE_DIALS:
            # Outer brushed-aluminum mounting collar
            b.ring_bezel((lx, ly, +0.0055), (0, 0, 1), dial_r + 0.002, bezel_od + 0.004, 0.008, "brushed_alum", segs=36, bevel=0.0018)
            # Inner polished chrome stepped bezel ring
            b.ring_bezel((lx, ly, +0.0065), (0, 0, 1), dial_r - 0.001, bezel_od - 0.001, 0.013, "chrome", segs=36, bevel=0.0022)
            # Dark anti-glare inner barrel liner
            b.ring_bezel((lx, ly, +0.0060), (0, 0, 1), dial_r - 0.003, dial_r + 0.0005, 0.010, "matte_plastic", segs=32, bevel=0.0008)

        # 6 Stainless Socket-Head Mounting Bolts around perimeter
        for bx in (-GAUGE_W * 0.48, 0.0, +GAUGE_W * 0.48):
            for by in (-GAUGE_H * 0.46, +GAUGE_H * 0.46):
                b.lathe([(0.0045, 0.0), (0.0045, 0.0035), (0.0025, 0.0042)], (bx, by, +0.005), (0, 0, 1), "chrome", segs=8)

        # Top recessed annunciator telltale bar frame (live glowing LEDs added in Godot)
        b.box((-0.06, +0.095, +0.008), (0.28, 0.018, 0.006), "matte_plastic", bevel=0.0015)


def emit_overhead_whelen_cencom(b):
    """Overhead Whelen CenCom emergency strobe/siren backlit rocker-switch console (0% windshield obstruction!)."""
    with b.at(T(*CENCOM_ORIGIN) @ Rx(CENCOM_PITCH_DEG)):
        cw, ch, cd = 0.78, 0.132, 0.105
        # Main powder-coated matte black angled aluminum housing extending cleanly up into headliner
        b.box((0.0, +0.012, -cd * 0.45), (cw, ch + 0.018, cd), "steel_black", bevel=0.007)
        # Side mounting brackets connecting up to headliner (Y=2.62)
        for sx in (-1.0, 1.0):
            b.box((sx * (cw * 0.47), +0.052, -0.055), (0.022, 0.095, 0.115), "dark_anodized", bevel=0.004)
        # Brushed aluminum front accent perimeter frame
        b.box((0.0, +ch * 0.47, +0.008), (cw - 0.016, 0.010, 0.014), "brushed_alum", bevel=0.002)
        b.box((0.0, -ch * 0.47, +0.008), (cw - 0.016, 0.010, 0.014), "brushed_alum", bevel=0.002)

        # Backlit Whelen CenCom Sapphire legend faceplate (night-vision emission modulated in Godot!)
        fw, fh = cw - 0.036, ch - 0.022
        b.quad((0.0, 0.0, +0.0085), fw, fh, "switch_backlight", facing="+Z")

        # 3-Position Whelen Slide Switch on left side
        sl_x = -0.305
        b.box((sl_x, -0.008, +0.010), (0.044, 0.074, 0.010), "matte_plastic", bevel=0.002)
        b.box((sl_x, +0.014, +0.019), (0.034, 0.018, 0.018), "rocker_red", bevel=0.003)

        # 8 Sculpted Illuminated Rocker Switches + Protective Guard Dividers
        sw_x0 = -0.220
        sw_pitch = 0.060
        for i in range(8):
            sx = sw_x0 + i * sw_pitch
            # Switch housing bezel
            b.box((sx, -0.010, +0.010), (0.034, 0.044, 0.008), "matte_plastic", bevel=0.0015)
            # Angled rocker paddle (alternating active red/amber glow!)
            rmat = "rocker_red" if i in (0, 1, 5) else ("rocker_amber" if i in (2, 3, 4, 6) else "rocker_black")
            b.box((sx, -0.010, +0.016), (0.026, 0.034, 0.012), rmat, rot=Rx(-14.0 if i < 3 else +12.0), bevel=0.002)
            # Guard rib between switches
            if i < 7:
                b.box((sx + sw_pitch * 0.5, -0.008, +0.013), (0.004, 0.056, 0.012), "brushed_alum", bevel=0.001)

        # Knurled Rotary Siren Selector Knob on right
        kx, ky = +0.295, -0.008
        b.lathe([(0.020, 0.0), (0.019, 0.016), (0.016, 0.022)], (kx, ky, +0.008), (0, 0, 1),
                "dark_anodized", segs=24, rfn=lambda q: 1.0 + 0.04 * math.cos(18 * q))
        b.box((kx, ky + 0.008, +0.028), (0.005, 0.016, 0.006), "grab_red", bevel=0.001)

        # Recessed Traffic Advisor / Code-3 LED status bar along bottom edge (Godot animates LEDs!)
        b.box((0.0, -ch * 0.5 - 0.008, +0.002), (0.38, 0.014, 0.018), "matte_plastic", bevel=0.002)

    # Dual Overhead Red/White Night Map-Light Pods on the headliner flanking the console
    for mx in (-0.72, +0.36):
        b.lathe([(0.048, 0.0), (0.044, -0.018), (0.034, -0.026)], (mx, 2.62, -3.72), (0, 1, 0), "dark_anodized", segs=20)
        b.disc((mx, 2.593, -3.72), (0, -1, 0), 0.031, "map_lens", segs=20, planar_uv=False)


def emit_motorola_apx_radio(b):
    """Motorola APX 8500 mobile radio control head + palm hand-mic + true 3D helical coiled cord!"""
    rad_pos = Vector((-0.11, 1.445, -3.65))
    rad_rot = Ry(-18.0) @ Rx(-42.0)

    with b.at(T(*rad_pos) @ rad_rot):
        rw, rh, rd = 0.215, 0.095, 0.145
        # Rugged black mounting cradle + angled console pedestal rooted onto doghouse top (Y=1.38)
        b.box((0.0, -0.042, -0.025), (rw + 0.016, 0.068, rd + 0.012), "steel_black", bevel=0.005)
        # Main APX 8500 control head body
        b.box((0.0, 0.0, -rd * 0.42), (rw, rh, rd), "matte_plastic", bevel=0.006)
        # Brushed metallic silver bezel collar around control face
        b.box((0.0, 0.0, +0.008), (rw - 0.008, rh - 0.008, 0.014), "magnesium", bevel=0.004)
        # Glowing LCD + keypad faceplate
        b.quad((0.0, 0.0, +0.0162), rw - 0.022, rh - 0.020, "radio_lcd", facing="+Z")
        # Knurled Volume & Channel Selector Knobs on left side of faceplate
        for ky in (+0.020, -0.020):
            b.lathe([(0.011, 0.0), (0.010, 0.014), (0.008, 0.017)], (-rw * 0.43, ky, +0.015), (0, 0, 1),
                    "rubber", segs=16, rfn=lambda q: 1.0 + 0.05 * math.cos(12 * q))
        # Iconic Orange Top Emergency Button
        b.box((-rw * 0.36, +rh * 0.48, +0.002), (0.022, 0.012, 0.018), "seatbelt_orange", bevel=0.003)
        # Mic cord strain-relief jack on bottom-left corner
        b.lathe([(0.009, 0.0), (0.007, 0.018)], (-rw * 0.42, -rh * 0.32, +0.016), (0, 0, 1), "rubber", segs=12)

        # Hang-up clip + Sculpted Motorola Palm Hand-Mic docked right beside radio!
        mc = Vector((rw * 0.62, +0.010, +0.022))
        # Chrome mic hang-up bracket
        b.box((mc.x, mc.y - 0.008, mc.z - 0.026), (0.032, 0.044, 0.014), "chrome", bevel=0.002)
        # Palm hand-mic ergonomic body
        b.box((mc.x, mc.y, mc.z), (0.058, 0.092, 0.036), "matte_plastic", rot=Rz(-8.0), bevel=0.010)
        # Speaker grille slots on front of hand-mic
        for gy in (-0.016, -0.006, +0.004, +0.014, +0.024):
            b.box((mc.x, mc.y + gy, mc.z + 0.018), (0.036, 0.004, 0.004), "steel_black", rot=Rz(-8.0), bevel=0.0005)
        # Red PTT side button on left edge of hand-mic
        b.box((mc.x - 0.030, mc.y + 0.008, mc.z), (0.009, 0.036, 0.016), "grab_red", rot=Rz(-8.0), bevel=0.002)
        # Bottom cord boot on hand-mic
        b.lathe([(0.007, 0.0), (0.005, -0.018)], (mc.x + 0.004, mc.y - 0.046, mc.z), (0, 1, 0), "rubber", segs=10)

        # True 3D Helical Coiled Rubber Hand-Mic Cord looping from jack to palm mic!
        p_start = Vector((-rw * 0.42, -rh * 0.32, +0.034))
        p_end = Vector((mc.x + 0.004, mc.y - 0.064, mc.z))
        # Smooth sagging catenary spine
        n_pts = 128
        turns = 16.0
        coil_r = 0.0095
        coil_pts = []
        for i in range(n_pts):
            t = i / (n_pts - 1)
            # Spine dips gently forward/down like real hanging coiled cable
            spine = p_start.lerp(p_end, t) + Vector((0.0, -0.045 * math.sin(PI * t), +0.028 * math.sin(PI * t)))
            # Approximate spine tangent
            t2 = min(1.0, t + 0.01)
            spine2 = p_start.lerp(p_end, t2) + Vector((0.0, -0.045 * math.sin(PI * t2), +0.028 * math.sin(PI * t2)))
            tang = (spine2 - spine).normalized()
            n1 = tang.cross(Vector((0, 0, 1))).normalized()
            n2 = tang.cross(n1).normalized()
            # Taper coil amplitude smoothly to 0 at both straight ends
            env = math.sin(PI * t) ** 0.45
            ang = 2.0 * PI * turns * t
            coil_pts.append(spine + (n1 * math.cos(ang) + n2 * math.sin(ang)) * (coil_r * env))
        b.sweep(coil_pts, 0.0032, "rubber", segs=8)


def emit_toughbook_mdc_swivel_mount(b):
    """Rugged Panasonic Toughbook CF-33/31 chassis + heavy Havis/RAM swivel pedestal (screen quad added live in Godot!)."""
    # 1. Heavy-duty Havis/RAM articulated swivel pedestal rooted onto center doghouse (Y=1.38)
    base_pt = Vector((+0.02, 1.380, -3.86))
    mid_pt = Vector((-0.01, 1.545, -3.89))
    head_pt = MDC_ORIGIN + (Ry(MDC_YAW_DEG) @ Rx(MDC_PITCH_DEG) @ Vector((0.0, -0.03, -0.045)))

    # Bolted steel base flange on doghouse
    b.box((base_pt.x, base_pt.y + 0.008, base_pt.z), (0.14, 0.016, 0.14), "steel_black", bevel=0.003)
    for sx in (-0.052, +0.052):
        for sz in (-0.052, +0.052):
            b.lathe([(0.005, 0.0), (0.005, 0.008)], (base_pt.x + sx, base_pt.y + 0.016, base_pt.z + sz), (0, 1, 0), "chrome", segs=6)
    # Lower chrome/steel telescoping stanchion + locking collar
    b.lathe([(0.024, 0.0), (0.024, 0.14), (0.030, 0.155), (0.030, 0.175), (0.020, 0.185)],
            (base_pt.x, base_pt.y + 0.016, base_pt.z), (0, 1, 0), "steel_black", segs=18)
    # Articulated twin-arm swivel knuckle reaching to Toughbook VESA dock
    b.sweep([mid_pt, mid_pt.lerp(head_pt, 0.5) + Vector((0, 0.015, -0.01)), head_pt], 0.017, "dark_anodized", segs=14)
    # Hand-tightened RAM swivel wing-knob
    b.lathe([(0.024, 0.0), (0.022, 0.022)], mid_pt + Vector((0.02, 0.0, 0.0)), (1, 0, 0),
            "matte_plastic", segs=14, rfn=lambda q: 1.0 + 0.18 * math.cos(5 * q))

    # 2. Rugged Panasonic Toughbook CF-33/31 Tablet + Vehicle Dock Cradle
    # Exact same Ry(MDC_YAW_DEG) @ Rx(MDC_PITCH_DEG) transform used by Godot live ImageTexture quad!
    with b.at(T(*MDC_ORIGIN) @ Ry(MDC_YAW_DEG) @ Rx(MDC_PITCH_DEG)):
        bw, bh, bd = 0.342, 0.244, 0.030
        # Rear VESA vehicle dock plate
        b.box((0.0, -0.015, -0.026), (0.24, 0.16, 0.022), "steel_black", bevel=0.004)
        # Main rugged silver magnesium-alloy Toughbook chassis
        b.box((0.0, 0.0, 0.0), (bw, bh, bd), "magnesium", bevel=0.006)
        # Inner matte-black bezel surround framing the 0.294 x 0.194 live screen opening
        b.box((0.0, 0.0, +0.011), (bw - 0.022, bh - 0.022, 0.012), "matte_plastic", bevel=0.003)
        # Dark recessed screen backing plane (live 4Hz ImageTexture quad sits cleanly at z=+0.0185 in Godot!)
        b.quad((0.0, 0.0, +0.0172), MDC_SCREEN_W + 0.004, MDC_SCREEN_H + 0.004, "mdc_back", facing="+Z")

        # 4 Heavy-Duty Rubber Corner Shock Bumpers (iconic Toughbook silhouette!)
        for sx in (-1.0, 1.0):
            for sy in (-1.0, 1.0):
                b.box((sx * (bw * 0.5 - 0.012), sy * (bh * 0.5 - 0.012), +0.002),
                      (0.038, 0.038, bd + 0.010), "rubber", bevel=0.006)
                # Diagonal bumper trim rib
                b.box((sx * (bw * 0.5 - 0.002), sy * (bh * 0.5 - 0.002), +0.002),
                      (0.020, 0.020, bd + 0.012), "steel_black", bevel=0.004)

        # Lower front membrane function keys (F1..F6 + power button)
        for i in range(6):
            fx = -0.095 + i * 0.038
            b.box((fx, -bh * 0.5 + 0.014, +0.0175), (0.024, 0.011, 0.005), "dark_anodized", bevel=0.001)
        # Power / WiFi / GPS LED bezel indicators on bottom-right
        b.box((+0.125, -bh * 0.5 + 0.014, +0.0175), (0.028, 0.010, 0.004), "rocker_red", bevel=0.001)

        # Top webcam/ambient-light sensor bump
        b.box((0.0, +bh * 0.5 - 0.010, +0.0175), (0.042, 0.010, 0.005), "rubber", bevel=0.001)

        # Iconic folding Toughbook Carry Handle along the bottom edge
        h_path = smooth_path([
            (-0.088, -bh * 0.5, -0.004),
            (-0.082, -bh * 0.5 - 0.032, -0.008),
            (0.0,    -bh * 0.5 - 0.038, -0.010),
            (+0.082, -bh * 0.5 - 0.032, -0.008),
            (+0.088, -bh * 0.5, -0.004),
        ], 5)
        b.sweep(h_path, 0.0085, "rubber", segs=10)


def emit_red_grab_handles(b):
    """Authentic Pierce safety-red knurled interior grab handles with chrome stanchions."""
    # 1. Driver & Officer A-Pillar vertical grab handles (zero windshield / mirror obstruction!)
    for side in (-1.0, 1.0):
        px = side * 1.132
        inward = -side * 0.048
        path = smooth_path([
            (px, 1.84, -4.30),
            (px + inward * 0.85, 1.87, -4.27),
            (px + inward, 2.08, -4.265),
            (px + inward * 0.85, 2.29, -4.27),
            (px, 2.32, -4.30),
        ], 6)
        b.sweep(path, 0.0155, "grab_red", segs=14)
        # Chrome stanchion mounting flanges at top & bottom
        for py in (1.84, 2.32):
            b.box((px + side * 0.004, py, -4.305), (0.016, 0.052, 0.034), "chrome", bevel=0.003)

    # 2. Officer-side horizontal dashboard grab handle
    dash_path = smooth_path([
        (+0.38, 1.605, -3.90),
        (+0.41, 1.638, -3.845),
        (+0.67, 1.642, -3.840),
        (+0.93, 1.638, -3.845),
        (+0.96, 1.605, -3.90),
    ], 6)
    b.sweep(dash_path, 0.015, "grab_red", segs=14)
    for gx in (+0.38, +0.96):
        b.box((gx, 1.602, -3.90), (0.036, 0.014, 0.046), "chrome", bevel=0.003)

    # 3. Left & Right B-Pillar crew-entry grab handles
    for side in (-1.0, 1.0):
        px = side * 1.132
        inward = -side * 0.050
        bpath = smooth_path([
            (px, 1.64, -2.86),
            (px + inward * 0.9, 1.67, -2.86),
            (px + inward, 1.94, -2.86),
            (px + inward * 0.9, 2.21, -2.86),
            (px, 2.24, -2.86),
        ], 6)
        b.sweep(bpath, 0.016, "grab_red", segs=14)
        for py in (1.64, 2.24):
            b.box((px + side * 0.004, py, -2.86), (0.016, 0.052, 0.036), "chrome", bevel=0.003)


def emit_quilted_leather_seats(b):
    """High-detail HO Bostrom / Pierce quilted dark leather air-ride Captain & Driver seats."""
    for idx, sx in enumerate((-0.62, +0.62)):
        # Cleanly envelops legacy red vinyl seat boxes at cushion(±0.62,1.32,-3.24) & back(±0.62,1.74,-2.94)
        # 1. Accordion rubber air-ride suspension base pedestal (floor Y=1.01 -> cushion Y=1.24)
        for k in range(4):
            ay = 1.045 + k * 0.050
            w_scale = 1.0 if k % 2 == 0 else 0.88
            b.box((sx, ay, -3.22), (0.42 * w_scale, 0.042, 0.42 * w_scale), "rubber", bevel=0.012)
        # Steel seat riser frame & outboard yellow/red pneumatic air-ride control paddles
        b.box((sx, 1.245, -3.23), (0.50, 0.035, 0.50), "steel_black", bevel=0.004)
        out_dir = -1.0 if sx < 0 else 1.0
        b.box((sx + out_dir * 0.285, 1.255, -3.32), (0.028, 0.030, 0.085), "matte_plastic", bevel=0.004)
        b.box((sx + out_dir * 0.305, 1.260, -3.34), (0.018, 0.012, 0.032), "grab_red", bevel=0.002)

        # 2. Contoured Quilted Dark Leather Seat Cushion + Raised Side Thigh Bolsters
        b.box((sx, 1.325, -3.24), (0.585, 0.165, 0.565), "leather_smooth", bevel=0.032)
        # Diamond-quilted center seat insert proud on top face
        b.box((sx, 1.398, -3.25), (0.375, 0.036, 0.465), "quilted_leather", bevel=0.012, uv_scale=2.2)
        # Sculpted raised thigh bolsters left & right
        for bs in (-1.0, 1.0):
            b.box((sx + bs * 0.245, 1.385, -3.24), (0.115, 0.095, 0.545), "leather_smooth",
                  rot=Rz(-bs * 12.0), bevel=0.034)
        # Front knee waterfall bolster
        b.box((sx, 1.345, -3.505), (0.555, 0.125, 0.085), "leather_smooth", bevel=0.034)

        # 3. High-Back Sculpted Quilted Leather Backrest (tilted -8 deg, completely wraps legacy cube)
        with b.at(T(sx, 1.74, -2.93) @ Rx(8.0)):
            # Rear reinforced shell & main backrest cushion
            b.box((0.0, 0.0, -0.005), (0.575, 0.810, 0.165), "leather_smooth", bevel=0.036)
            # Diamond-quilted center backrest panel (recessed slightly for Officer SCBA cradle authenticity!)
            b.box((0.0, -0.02, -0.082), (0.355, 0.640, 0.032), "quilted_leather", bevel=0.012, uv_scale=2.2)
            # Heavy contoured side torso bolsters
            for bs in (-1.0, 1.0):
                b.box((bs * 0.245, -0.01, -0.045), (0.115, 0.740, 0.125), "leather_smooth",
                      rot=Ry(-bs * 18.0), bevel=0.036)
            # Embroidered gold/red Engine 9 upper shoulder badge plaque
            b.box((0.0, +0.315, -0.086), (0.135, 0.048, 0.012), "grab_red", bevel=0.003)
            b.box((0.0, +0.315, -0.092), (0.110, 0.030, 0.005), "emblem_gold", bevel=0.001)
            # Sculpted dark leather Headrest Pad (envelops legacy headrest cube at Y=2.18)
            b.box((0.0, +0.455, -0.025), (0.355, 0.225, 0.145), "leather_smooth", bevel=0.044)
            b.box((0.0, +0.455, -0.092), (0.245, 0.145, 0.024), "quilted_leather", bevel=0.010, uv_scale=2.4)
            # Dual chrome headrest support posts
            for hx in (-0.075, +0.075):
                b.lathe([(0.009, 0.0), (0.009, 0.065)], (hx, +0.365, -0.010), (0, 1, 0), "chrome", segs=10)
            # Bright NFPA Safety-Orange 3-Point Seatbelt draped cleanly across shoulder bolster
            sb_x = out_dir * 0.215
            sb_path = smooth_path([
                (sb_x, +0.39, +0.01),
                (sb_x, +0.39, -0.095),
                (sb_x * 0.65, +0.10, -0.105),
                (-sb_x * 0.60, -0.28, -0.105),
            ], 6)
            b.sweep(sb_path, 0.024, "seatbelt_orange", ry=0.004, segs=8, rect=True)

        # 4. Folding Padded Dark-Leather Inner Armrest (toward center doghouse)
        in_dir = -out_dir
        b.box((sx + in_dir * 0.315, 1.565, -3.19), (0.078, 0.068, 0.365), "leather_smooth", bevel=0.020)
        b.lathe([(0.020, 0.0), (0.020, 0.045)], (sx + in_dir * 0.28, 1.565, -3.03), (in_dir, 0, 0), "steel_black", segs=12)


# =============================================================================
# 2. AAA EXTERIOR SIDE-MOUNT PIERCE PUMP OPERATOR PANEL (Layer 2)
# =============================================================================

def emit_pump_operator_panel(b):
    """
    Authentic Pierce Enforcer side-mount brushed stainless steel Fire Pump Operator Panel.
    Mounted at (-1.10, 1.35, -1.15) on visual_pivot (Layer 2):
      - Local X = 0 is flush panel face (world X = -1.10), +X extends +0.075 inward into truck skin.
      - Local Y in [-0.50, +0.50] -> world Y = 0.85..1.85.
      - Local Z in [-0.19, +0.47] -> world Z = -1.34..-0.68 (width = 0.66m).
    """
    # 1. Deep Recessed Brushed Stainless Module Box (tucks cleanly into Pierce side wall to x=+0.078)
    b.box((+0.038, 0.0, PUMP_ZC), (0.076, PUMP_H, PUMP_W), "pump_stainless", bevel=0.006, uv_scale=2.0)
    # Perimeter dark rubber weather-seal gasket flange
    b.box((+0.022, 0.0, PUMP_ZC), (0.032, PUMP_H + 0.018, PUMP_W + 0.018), "rubber", bevel=0.004)
    # Main engraved brushed-stainless front panel faceplate (at x = -0.001, facing -X!)
    b.quad((-0.0015, 0.0, PUMP_ZC), PUMP_W - 0.012, PUMP_H - 0.012, "pump_face", facing="-X")

    # Vertical stainless grab/guard rails flanking the pump panel edges
    for gz in (PUMP_Z0 + 0.016, PUMP_Z1 - 0.016):
        rpath = smooth_path([
            (0.0, -0.36, gz), (-0.036, -0.34, gz), (-0.040, 0.0, gz),
            (-0.036, +0.34, gz), (0.0, +0.36, gz),
        ], 5)
        b.sweep(rpath, 0.0095, "chrome", segs=12)

    # 2. Top Hooded Task Floodlight Visor (Y_local = +0.45..+0.50 -> world Y=1.80..1.85)
    b.box((-0.042, +0.482, PUMP_ZC), (0.095, 0.036, PUMP_W - 0.016), "pump_stainless", bevel=0.006)
    b.box((-0.072, +0.466, PUMP_ZC), (0.028, 0.024, PUMP_W - 0.024), "chrome", rot=Rz(22.0), bevel=0.004)
    # Twin emissive LED panel task floodlight bars tucked inside hood visor
    for lz in (PUMP_ZC - 0.145, PUMP_ZC + 0.145):
        b.box((-0.046, +0.460, lz), (0.022, 0.010, 0.210), "pump_flood_lens", bevel=0.002)

    # 3. Master Compound Intake & Master Discharge Pressure Gauges (top bay, y = +0.305)
    for lz, dmat in ((PUMP_ZC - 0.14, "pump_dial_in"), (PUMP_ZC + 0.14, "pump_dial_disch")):
        # Deep chrome liquid-filled gauge bezel (Ø 116 mm)
        b.ring_bezel((-0.002, +0.305, lz), (-1, 0, 0), 0.047, 0.058, 0.026, "chrome", segs=32, bevel=0.004)
        b.disc((-0.016, +0.305, lz), (-1, 0, 0), 0.0475, dmat, segs=32, planar_uv=True)

    # 4. Four Smaller Color-Coded Line Pressure Gauges (y = +0.125)
    line_specs = [
        (PUMP_ZC - 0.220, "t_red"),
        (PUMP_ZC - 0.075, "t_yellow"),
        (PUMP_ZC + 0.075, "t_blue"),
        (PUMP_ZC + 0.220, "t_green"),
    ]
    for lz, cmat in line_specs:
        # Color-coded outer identification bezel collar + chrome inner ring (Ø 66 mm)
        b.ring_bezel((-0.002, +0.125, lz), (-1, 0, 0), 0.029, 0.036, 0.012, cmat, segs=24, bevel=0.0025)
        b.ring_bezel((-0.004, +0.125, lz), (-1, 0, 0), 0.025, 0.031, 0.020, "chrome", segs=24, bevel=0.0025)
        b.disc((-0.014, +0.125, lz), (-1, 0, 0), 0.0255, "pump_dial_line", segs=24, planar_uv=True)

    # 5. Four Color-Coded T-Handle Discharge / Intake Pull-Levers (y = -0.068)
    for idx, (lz, hmat) in enumerate(line_specs):
        # Chrome panel escutcheon flange + twist-lock collar
        b.lathe([(0.022, 0.0), (0.018, 0.010), (0.012, 0.018)], (-0.001, -0.068, lz), (-1, 0, 0), "chrome", segs=18)
        # Stainless pull-rod shaft (Crosslay 1 slightly pulled out as active!)
        pull = 0.068 if idx == 0 else 0.052
        b.lathe([(0.0075, 0.0), (0.0075, pull)], (-0.012, -0.068, lz), (-1, 0, 0), "chrome", segs=14)
        # Knurled quarter-turn lock collar
        b.lathe([(0.012, 0.0), (0.012, 0.014)], (-0.018, -0.068, lz), (-1, 0, 0), "matte_plastic", segs=14)
        # Ergonomic Color-Coded Anodized T-Handle Grip Bar (horizontal along Z)
        b.box((-0.012 - pull, -0.068, lz), (0.022, 0.024, 0.092), hmat, bevel=0.007)
        # Chrome center hub boss on T-handle
        b.lathe([(0.010, 0.0), (0.008, 0.008)], (-0.023 - pull, -0.068, lz), (-1, 0, 0), "chrome", segs=14)

    # 6. Electronic FRC PumpBoss Governor Knobs & Vertical Class 1 Tank LED Bezel
    # Pressure Governor tactile rotary throttle knob (bottom-left beneath governor display)
    gov_z = PUMP_Z0 + 0.15
    b.lathe([(0.020, 0.0), (0.019, 0.022), (0.016, 0.028)], (-0.002, -0.270, gov_z + 0.070), (-1, 0, 0),
            "matte_plastic", segs=20, rfn=lambda q: 1.0 + 0.06 * math.cos(14 * q))
    b.box((-0.030, -0.270, gov_z + 0.070), (0.008, 0.018, 0.006), "t_red", bevel=0.001)

    # Vertical Class 1 Water Tank LED Level Bar Housing (right upper edge, live LEDs placed by Godot!)
    led_z = PUMP_Z1 - 0.055
    b.box((-0.007, +0.305, led_z), (0.014, 0.135, 0.034), "matte_plastic", bevel=0.003)

    # Auxiliary Tank-to-Pump / Tank-Fill / Primer pull knobs (middle-right, y = -0.215)
    for kz, kmat in ((PUMP_ZC + 0.11, "t_red"), (PUMP_ZC + 0.19, "t_blue"), (PUMP_ZC + 0.27, "t_orange")):
        b.lathe([(0.012, 0.0), (0.006, 0.034)], (-0.001, -0.215, kz), (-1, 0, 0), "chrome", segs=12)
        b.lathe([(0.018, 0.0), (0.019, 0.016), (0.014, 0.022)], (-0.034, -0.215, kz), (-1, 0, 0), kmat, segs=18)

    # 7. Lower 6" Chrome Steamer Intake Inlet Cap (hero focal detail at y = -0.355, z = PUMP_ZC)
    st_y = -0.352
    st_z = PUMP_ZC
    # Heavy bolted stainless wall flange + 6" brass/chrome threaded barrel
    b.lathe([
        (0.108, 0.000), (0.108, 0.012),
        (0.088, 0.016), (0.088, 0.058),
        (0.094, 0.062), (0.094, 0.086),
        (0.082, 0.096), (0.036, 0.102), (0.010, 0.104),
    ], (0.0, st_y, st_z), (-1, 0, 0), "chrome", segs=36)
    # Dark brass NST thread collar ring behind the cap
    b.ring_bezel((-0.024, st_y, st_z), (-1, 0, 0), 0.085, 0.092, 0.024, "brass", segs=32, bevel=0.002)
    # 6 Heavy Rocker-Lugs radially around the chrome steamer cap!
    for i in range(6):
        a = 2 * PI * i / 6 + PI / 6
        ly = st_y + math.sin(a) * 0.096
        lz = st_z + math.cos(a) * 0.096
        b.box((-0.074, ly, lz), (0.026, 0.020, 0.026), "chrome", rot=Rx(-math.degrees(a)), bevel=0.005)
    # Center chrome cap boss & safety chain eye
    b.lathe([(0.022, 0.0), (0.018, 0.014)], (-0.100, st_y, st_z), (-1, 0, 0), "chrome", segs=16)

    # 8. Flanking 2.5" Chrome Auxiliary Intake & 2.5" Discharge Couplings (left & right of steamer)
    for cz, c_col in ((PUMP_ZC - 0.205, "brass"), (PUMP_ZC + 0.215, "chrome")):
        b.lathe([
            (0.056, 0.000), (0.056, 0.010),
            (0.044, 0.014), (0.044, 0.048),
            (0.048, 0.052), (0.048, 0.070),
            (0.036, 0.076), (0.008, 0.078),
        ], (0.0, st_y, cz), (-1, 0, 0), c_col, segs=24)
        for i in range(3):
            a = 2 * PI * i / 3
            b.box((-0.060, st_y + math.sin(a) * 0.050, cz + math.cos(a) * 0.050),
                  (0.018, 0.014, 0.018), c_col, rot=Rx(-math.degrees(a)), bevel=0.003)

    # Lower brushed-aluminum running-board lip at bottom of pump panel (Y = 0.85)
    b.box((-0.036, -0.492, PUMP_ZC), (0.090, 0.022, PUMP_W + 0.016), "pump_stainless", bevel=0.004)


# =============================================================================
# MAIN
# =============================================================================

def build_asset(fname, emit_fn):
    new_scene()
    b = Builder(Path(fname).stem)
    emit_fn(b)
    b.finish(OUT_GLB / fname)


def main():
    OUT_GLB.mkdir(parents=True, exist_ok=True)
    print("=== V10-L Pierce Enforcer AAA Cab Interior & Side Pump Panel Builder ===")
    try:
        init_textures()
        build_asset("e9_cab_console_aaa.glb", lambda b: (
            emit_gauge_bezel_housing(b),
            emit_overhead_whelen_cencom(b),
            emit_motorola_apx_radio(b),
            emit_toughbook_mdc_swivel_mount(b),
            emit_red_grab_handles(b),
            emit_quilted_leather_seats(b),
        ))
        build_asset("e9_pump_panel_aaa.glb", emit_pump_operator_panel)

        print(f"\n  {'GLB':28s}{'bytes':>10s}{'tris':>8s}{'mats':>6s}   W x H x D (m)          Godot Bounds (X, Y, Z)")
        for name, sz, tris, d, lo, hi, nm in REPORT:
            print(
                f"  {name:28s}{sz:>10,}{tris:>8,}{nm:>6d}   "
                f"{d[0]:.3f}x{d[1]:.3f}x{d[2]:.3f}   "
                f"X[{lo[0]:+.2f}..{hi[0]:+.2f}] Y[{lo[1]:+.2f}..{hi[1]:+.2f}] Z[{lo[2]:+.2f}..{hi[2]:+.2f}]"
            )
    finally:
        shutil.rmtree(TMP_TEX_DIR, ignore_errors=True)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        import traceback
        traceback.print_exc()
        raise SystemExit(1)
