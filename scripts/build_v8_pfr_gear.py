"""
V8 PORTLAND FIRE & RESCUE GEAR + ENGINE 9 LIVERY KIT (Blender 5.3 BMesh + NumPy)

Run:
  /Applications/Blender.app/Contents/MacOS/Blender --background --python scripts/build_v8_pfr_gear.py

Writes ONLY:
  godot_sim/textures/pfr_*.png
  godot_sim/assets_v4/pfr_*.glb

Conventions
  * Everything is authored in GODOT space: X = right, Y = up, +Z = the side facing the viewer, metres.
    `Builder` converts to Blender's Z-up on the way in and the glTF exporter converts back.
  * Station gear: min Y = 0.000. Wall-mounted models have their back on the Z = 0 plane, facing +Z.
  * Livery kit: authored in Engine 9 `visual_pivot` space (front = -Z, tyres at Y = 0). Side decals are
    ray-cast onto the real Pierce shell so they sit ~8 mm off the paint instead of floating.
"""
import math
import sys
from contextlib import contextmanager
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Euler, Matrix, Vector
from mathutils.bvhtree import BVHTree

ROOT = Path(__file__).resolve().parent.parent
OUT_GLB = ROOT / "godot_sim" / "assets_v4"
OUT_TEX = ROOT / "godot_sim" / "textures"
ENGINE_GLB = OUT_GLB / "engine9_exterior_pierce.glb"
# Same non-uniform scale engine9_controller.gd applies to the Pierce shell.
ENGINE_SCALE = Vector((2.58 / 3.91, 3.08 / 4.10, 1.0))

FONT_DIR = Path("/System/Library/Fonts/Supplemental")
FONT_SERIF = FONT_DIR / "Georgia Bold.ttf"
FONT_SANS = FONT_DIR / "Arial Bold.ttf"
FONT_BLACK = FONT_DIR / "Arial Black.ttf"

PI = math.pi
G2B = Matrix(((1, 0, 0, 0), (0, 0, -1, 0), (0, 1, 0, 0), (0, 0, 0, 1)))  # Godot Y-up -> Blender Z-up
SHARP_ANGLE = math.radians(38.0)
REAR_PANEL_W = 2.04   # metres spanned by the full width of pfr_rear_chevrons.png


def T(x, y, z):
    return Matrix.Translation((x, y, z))


def R(rx=0.0, ry=0.0, rz=0.0):
    return Euler((math.radians(rx), math.radians(ry), math.radians(rz)), "XYZ").to_matrix().to_4x4()


# =============================================================================
# TEXTURES
# =============================================================================

def save_png(arr, path):
    """arr: (H, W, 4) floats 0..1 in display space, row 0 = top."""
    h, w, _ = arr.shape
    img = bpy.data.images.new(path.stem, width=w, height=h, alpha=True)
    img.pixels.foreach_set(np.flipud(np.clip(arr, 0, 1)).astype(np.float32).ravel())
    img.filepath_raw = str(path)
    img.file_format = "PNG"
    img.save()
    bpy.data.images.remove(img)
    print(f"  [tex] {path.name:28s} {w}x{h}  {path.stat().st_size:>9,} bytes")


_fonts = {}


def load_font(path):
    key = str(path)
    if key not in _fonts or _fonts[key] is None:
        try:
            _fonts[key] = bpy.data.fonts.load(key)
        except RuntimeError:
            print(f"  [warn] font missing, using Blender default: {path}")
            _fonts[key] = False
    return _fonts[key] or None


def text_triangles(s, size, font, extrude=0.0, res=3):
    """Text as (verts Nx3, tris Mx3), centred on the origin in the XY plane, facing +Z."""
    cu = bpy.data.curves.new("txt", "FONT")
    cu.body = s
    cu.size = size
    cu.extrude = extrude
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
        raise RuntimeError(f"text produced no geometry: {s!r}")
    lo, hi = v.min(0), v.max(0)
    v[:, :2] -= ((lo + hi) * 0.5)[:2]
    return v, t


def raster_text(mask_shape, s, cx, cy, font, width=None, height=None):
    """Boolean mask of text centred at pixel (cx, cy), scaled to fit width and/or height."""
    H, W = mask_shape
    v, t = text_triangles(s, 1.0, font, res=8)
    ext = v.max(0) - v.min(0)
    k = min((width / ext[0]) if width else 1e9, (height / ext[1]) if height else 1e9)
    px = cx + v[:, 0] * k
    py = cy - v[:, 1] * k
    m = np.zeros((H, W), bool)
    for a, b, c in t:
        xs, ys = px[[a, b, c]], py[[a, b, c]]
        x0, x1 = max(int(xs.min()), 0), min(int(xs.max()) + 2, W)
        y0, y1 = max(int(ys.min()), 0), min(int(ys.max()) + 2, H)
        if x1 <= x0 or y1 <= y0:
            continue
        gx, gy = np.meshgrid(np.arange(x0, x1) + 0.5, np.arange(y0, y1) + 0.5)
        e = [(xs[(i + 1) % 3] - xs[i]) * (gy - ys[i]) - (ys[(i + 1) % 3] - ys[i]) * (gx - xs[i]) for i in range(3)]
        inside = ((e[0] >= 0) & (e[1] >= 0) & (e[2] >= 0)) | ((e[0] <= 0) & (e[1] <= 0) & (e[2] <= 0))
        m[y0:y1, x0:x1] |= inside
    return m


def dilate(m, r):
    out = m.copy()
    for a in np.linspace(0, 2 * PI, 20, endpoint=False):
        for q in (r, r * 0.5):
            out |= np.roll(m, (int(round(q * math.sin(a))), int(round(q * math.cos(a)))), (0, 1))
    return out


def downsample(img, k):
    h, w, c = img.shape
    return img.reshape(h // k, k, w // k, k, c).mean((1, 3))


def make_chevrons(path):
    """NFPA 1901 rear chevrons: 6 in stripes, 45 deg, sloping down and away from the centreline."""
    n, k = 512, 4
    N = n * k
    y, x = np.mgrid[0:N, 0:N].astype(np.float32) + 0.5
    m_per_px = REAR_PANEL_W / N
    half_period = 0.1524 * math.sqrt(2.0) / m_per_px
    idx = np.floor((y - np.abs(x - N / 2)) / half_period).astype(int) % 2
    red = np.array([0.80, 0.035, 0.05])
    lime = np.array([0.80, 0.98, 0.06])
    img = np.where(idx[..., None] == 0, red, lime).astype(np.float32)
    # Prismatic sheeting: faint diamond seal lattice
    p = 26.0
    u = np.abs(((x + y) / p) % 1.0 - 0.5)
    v = np.abs(((x - y) / p) % 1.0 - 0.5)
    img *= np.where((u < 0.045) | (v < 0.045), 0.90, 1.0)[..., None]
    rgba = np.dstack([downsample(img, k), np.ones((n, n))])
    save_png(rgba, path)


def maltese_mask(x, y, r):
    """Fire-service Maltese cross: four flared arms with convex outer ends."""
    ax, ay = np.abs(x) / r, np.abs(y) / r
    rad = np.hypot(ax, ay)

    def arm(a, b):
        return (b > 0.0) & (rad < 1.0) & (a < 0.13 + 0.60 * np.clip(b, 0, 1) ** 1.9)
    return arm(ax, ay) | arm(ay, ax) | (rad < 0.40)


def gold_leaf(h, w, seed=9):
    rng = np.random.default_rng(seed)
    yy = np.linspace(0, 1, h)[:, None]
    sheen = 0.5 + 0.5 * np.sin(yy * 17.0 + np.linspace(0, 5, w)[None, :])
    coarse = np.kron(rng.random((h // 24 + 1, w // 24 + 1)), np.ones((24, 24)))[:h, :w]
    tone = np.clip(0.30 + 0.50 * sheen + 0.20 * coarse, 0, 1)[..., None]
    return np.array([0.72, 0.48, 0.10]) * (1 - tone) + np.array([1.0, 0.86, 0.42]) * tone


def make_door_emblem(path):
    k = 3
    W, H = 512 * k, 256 * k
    y, x = np.mgrid[0:H, 0:W].astype(np.float64) + 0.5
    base = np.array([0.56, 0.022, 0.035])
    shade = 1.06 - 0.22 * (((x / W - 0.5) * 1.6) ** 2 + ((y / H - 0.5) * 1.3) ** 2)
    img = base * shade[..., None]
    gold = gold_leaf(H, W)
    black = np.array([0.03, 0.02, 0.02])
    white = np.array([0.97, 0.97, 0.94])

    def put(mask, col, outline=0.0):
        if outline:
            img[dilate(mask, outline)] = black
        img[mask] = col[mask] if col.ndim == 3 else col

    # Double gold border with rounded corners
    def rrect(inset, r):
        dx = np.abs(x - W / 2) - (W / 2 - inset - r)
        dy = np.abs(y - H / 2) - (H / 2 - inset - r)
        return np.hypot(np.maximum(dx, 0), np.maximum(dy, 0)) + np.minimum(np.maximum(dx, dy), 0) - r
    d = rrect(5 * k, 16 * k)
    put((d < 0) & (d > -4.0 * k), gold)
    put((d < -7.0 * k) & (d > -8.4 * k), gold)

    # Maltese cross crest
    cx, cy, r = 124 * k, 128 * k, 96 * k
    cross = maltese_mask(x - cx, y - cy, r)
    put(cross, gold, 2.4 * k)
    inner = maltese_mask(x - cx, y - cy, r * 0.90) & cross
    ring = maltese_mask(x - cx, y - cy, r * 0.865)
    img[inner & ~ring] = base * 0.75
    rad = np.hypot(x - cx, y - cy)
    put(rad < 45 * k, black)
    put(rad < 43 * k, gold)
    put(rad < 38 * k, base * 0.95)
    put(raster_text((H, W), "9", cx, cy, FONT_SERIF, height=52 * k), gold, 1.4 * k)
    for s, dx, dy, tw in (("PF&R", 0, -66, 44), ("EST 1883", 0, 66, 48)):
        put(raster_text((H, W), s, cx + dx * k, cy + dy * k, FONT_SANS, width=tw * k), black)

    tx = 366 * k
    put(raster_text((H, W), "PORTLAND", tx, 54 * k, FONT_SERIF, width=248 * k, height=40 * k), gold, 1.8 * k)
    put(raster_text((H, W), "FIRE & RESCUE", tx, 101 * k, FONT_SERIF, width=248 * k, height=32 * k), white, 1.6 * k)
    put((np.abs(y - 131 * k) < 1.5 * k) & (np.abs(x - tx) < 122 * k), gold)
    put(raster_text((H, W), "ENGINE 9", tx, 183 * k, FONT_SERIF, width=248 * k, height=62 * k), gold, 2.4 * k)

    save_png(np.dstack([downsample(img, k), np.ones((256, 512))]), path)


def make_hickory(path):
    n = 256
    rng = np.random.default_rng(4)
    y, x = np.mgrid[0:n, 0:n] / n
    wob = sum(a * np.sin(2 * PI * (f * y + p)) for a, f, p in ((0.030, 1, 0.1), (0.014, 2, 0.4), (0.008, 5, 0.7)))
    g = 0.5 + 0.5 * np.sin(2 * PI * (7 * x + 7 * wob))
    streak = np.repeat(rng.random((1, n)), n, 0)
    t = np.clip(0.60 * g + 0.40 * streak, 0, 1)[..., None]
    col = np.array([0.60, 0.40, 0.21]) * (1 - t) + np.array([0.84, 0.66, 0.42]) * t
    save_png(np.dstack([col, np.ones((n, n))]), path)


def make_pegboard(path):
    n, k = 128, 4
    N = n * k
    y, x = np.mgrid[0:N, 0:N] + 0.5
    cell = N / 4
    r = np.hypot((x % cell) - cell / 2, (y % cell) - cell / 2)
    img = np.full((N, N, 3), (0.50, 0.52, 0.54))
    img[r < cell * 0.17] = (0.66, 0.68, 0.70)
    img[r < cell * 0.125] = (0.05, 0.05, 0.06)
    save_png(np.dstack([downsample(img, k), np.ones((n, n))]), path)


# =============================================================================
# MATERIALS (rebuilt per export; each export starts from an empty scene)
# =============================================================================

#           name             base colour (linear)      metal  rough  extras
PALETTE = {
    "red":        ((0.42, 0.010, 0.014), 0.0, 0.30, {}),
    "red_forged": ((0.36, 0.012, 0.014), 0.2, 0.42, {}),
    "steel":      ((0.46, 0.47, 0.49),   1.0, 0.34, {}),
    "dark_steel": ((0.10, 0.105, 0.115), 0.9, 0.46, {}),
    "chrome":     ((0.80, 0.81, 0.83),   1.0, 0.10, {}),
    "aluminum":   ((0.62, 0.63, 0.65),   1.0, 0.36, {}),
    "brass":      ((0.78, 0.50, 0.15),   1.0, 0.22, {}),
    "gold":       ((0.88, 0.60, 0.15),   0.45, 0.30, {}),   # leaf: part-metal so lettering stays legible in shade
    "yellow":     ((0.86, 0.56, 0.015),  0.0, 0.36, {}),
    "fiberglass": ((0.88, 0.60, 0.02),   0.0, 0.28, {}),
    "hose_yellow":((0.74, 0.50, 0.030),  0.0, 0.86, {}),
    "hose_red":   ((0.40, 0.022, 0.022), 0.0, 0.86, {}),
    "lime":       ((0.60, 0.94, 0.03),   0.0, 0.32, {"emit": 0.18}),
    "white":      ((0.86, 0.87, 0.86),   0.0, 0.34, {}),
    "black":      ((0.016, 0.016, 0.018),0.0, 0.52, {}),
    "rubber":     ((0.022, 0.022, 0.024),0.0, 0.82, {}),
    "webbing":    ((0.030, 0.031, 0.034),0.0, 0.92, {}),
    "carbon":     ((0.020, 0.021, 0.024),0.35, 0.22, {}),
    "leather":    ((0.045, 0.026, 0.016),0.0, 0.62, {}),
    "rope":       ((0.70, 0.66, 0.56),   0.0, 0.90, {}),
    "helmet_yel": ((0.82, 0.52, 0.018),  0.0, 0.32, {}),
    "helmet_red": ((0.46, 0.010, 0.014), 0.0, 0.28, {}),
    "visor":      ((0.75, 0.82, 0.84),   0.0, 0.05, {"alpha": 0.30}),
    "lens_red":   ((0.75, 0.010, 0.010), 0.0, 0.10, {"emit": 0.55}),
    "lens_amber": ((0.90, 0.30, 0.010),  0.0, 0.12, {"emit": 0.45}),
    "lens_clear": ((0.82, 0.88, 0.94),   0.0, 0.08, {"emit": 0.35}),
    "led_green":  ((0.05, 0.90, 0.20),   0.0, 0.30, {"emit": 2.0}),
    "screen":     ((0.02, 0.10, 0.16),   0.0, 0.08, {"emit": 0.6}),
    "hickory":    ("pfr_hickory_grain.png", 0.0, 0.46, {}),
    "pegboard":   ("pfr_tool_pegboard.png", 0.25, 0.50, {}),
    "chevrons":   ("pfr_rear_chevrons.png", 0.0, 0.34, {}),
    "emblem":     ("pfr_door_emblem.png",   0.0, 0.26, {}),
}


def get_mat(key):
    name = "PFR_" + key
    m = bpy.data.materials.get(name)
    if m:
        return m
    col, metal, rough, ex = PALETTE[key]
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    b = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(b.outputs["BSDF"], out.inputs["Surface"])
    b.inputs["Metallic"].default_value = metal
    b.inputs["Roughness"].default_value = rough
    if isinstance(col, str):
        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.image = bpy.data.images.load(str(OUT_TEX / col), check_existing=True)
        nt.links.new(tex.outputs["Color"], b.inputs["Base Color"])
        m.diffuse_color = (0.6, 0.6, 0.6, 1)
    else:
        b.inputs["Base Color"].default_value = (*col, 1.0)
        m.diffuse_color = (*col, ex.get("alpha", 1.0))
        if "emit" in ex:
            b.inputs["Emission Color"].default_value = (*col, 1.0)
            b.inputs["Emission Strength"].default_value = ex["emit"]
        if "alpha" in ex:
            b.inputs["Alpha"].default_value = ex["alpha"]
            m.surface_render_method = "BLENDED"
    return m


# =============================================================================
# MESH BUILDER
# =============================================================================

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
        """Skin a list of point rings. `mats` optionally gives a material key per ring span."""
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

    def sweep(self, path, rx, mat, ry=None, up=None, segs=12, rect=False, cap=True, loop=False, uv=(1.0, 1.0), mats=None):
        """Sweep an ellipse / rounded rectangle along a path. rx, ry may be scalars or per-point lists.
        With `up`, rx lies along tangent x up and ry along up; otherwise frames are parallel-transported."""
        P = [Vector(p) for p in path]
        n = len(P)
        ry = rx if ry is None else ry
        RX = rx if isinstance(rx, (list, tuple)) else [rx] * n
        RY = ry if isinstance(ry, (list, tuple)) else [ry] * n
        if rect:   # rounded rectangle, 12 points
            c = 0.72
            prof = [(1, -c), (1, c), (0.92, 0.92), (c, 1), (-c, 1), (-0.92, 0.92),
                    (-1, c), (-1, -c), (-0.92, -0.92), (-c, -1), (c, -1), (0.92, -0.92)]
        else:
            prof = [(math.cos(2 * PI * i / segs), math.sin(2 * PI * i / segs)) for i in range(segs)]
        out, side = [], None
        for i in range(n):
            if loop:
                t = P[(i + 1) % n] - P[i - 1]
            else:
                t = P[min(i + 1, n - 1)] - P[max(i - 1, 0)]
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
        return self.rings(out, mat, cap=cap, loop=loop, uv=uv, mats=mats)

    def lathe(self, profile, origin, axis, mat, segs=20, cap=True, mats=None, rfn=None):
        """profile: [(radius, distance along axis)]. rfn(angle) optionally modulates the radius."""
        ax = Vector(axis).normalized()
        ref = Vector((0, 0, 1)) if abs(ax.z) < 0.8 else Vector((1, 0, 0))
        a = ax.cross(ref).normalized()
        b = ax.cross(a)
        o = Vector(origin)
        rg = []
        for r, h in profile:
            r = max(r, 1e-4)
            rg.append([o + ax * h + (a * math.cos(q) + b * math.sin(q)) * (r * (rfn(q) if rfn else 1.0))
                       for q in (2 * PI * i / segs for i in range(segs))])
        return self.rings(rg, mat, cap=cap, mats=mats)

    def ball(self, c, r, mat, segs=14, rows=8):
        rx, ry, rz = r if isinstance(r, (tuple, list)) else (r, r, r)
        rg = []
        for i in range(rows + 1):
            e = -PI / 2 + PI * i / rows
            q = max(math.cos(e), 0.02)
            rg.append([(c[0] + rx * q * math.cos(2 * PI * j / segs), c[1] + ry * math.sin(e),
                        c[2] + rz * q * math.sin(2 * PI * j / segs)) for j in range(segs)])
        return self.rings(rg, mat)

    def _merge(self, tmp, mat, uv_scale):
        mi = self._mi(mat)
        tmp.normal_update()
        vm = {v: self._v(v.co) for v in tmp.verts}
        for f in tmp.faces:
            n = f.normal
            ax = max(range(3), key=lambda i: abs(n[i]))
            iu, iv = ((2, 1), (0, 2), (0, 1))[ax]
            self._face([vm[v] for v in f.verts], mi, [(v.co[iu] * uv_scale, v.co[iv] * uv_scale) for v in f.verts])
        tmp.free()

    def box(self, c, s, mat, rot=None, bevel=0.004, uv_scale=1.0):
        tmp = bmesh.new()
        bmesh.ops.create_cube(tmp, size=1.0)
        for v in tmp.verts:
            v.co = Vector((v.co.x * s[0], v.co.y * s[1], v.co.z * s[2]))
        bevel = min(bevel, min(s) * 0.45)
        if bevel > 0:
            bmesh.ops.bevel(tmp, geom=tmp.edges[:], offset=bevel, segments=2, profile=0.5, affect="EDGES")
        with self.at(T(*c) @ (rot or Matrix.Identity(4))):
            self._merge(tmp, mat, uv_scale)

    def prism(self, poly, z0, z1, mat, bevel=0.0):
        """Extrude an XY polygon from z0 to z1, optionally bevelling the front (z1) rim."""
        tmp = bmesh.new()
        a = [tmp.verts.new((x, y, z0)) for x, y in poly]
        b = [tmp.verts.new((x, y, z1)) for x, y in poly]
        tmp.faces.new(a[::-1])
        tmp.faces.new(b)
        n = len(poly)
        for i in range(n):
            tmp.faces.new((a[i], a[(i + 1) % n], b[(i + 1) % n], b[i]))
        bmesh.ops.recalc_face_normals(tmp, faces=tmp.faces[:])
        if bevel > 0:
            rim = [e for e in tmp.edges if all(abs(v.co.z - z1) < 1e-7 for v in e.verts)]
            bmesh.ops.bevel(tmp, geom=rim, offset=bevel, segments=2, profile=0.5, affect="EDGES")
        self._merge(tmp, mat, 1.0)

    def patch(self, pts, mat, uvs, facing):
        """Open grid pts[row][col] with matching uvs, oriented toward `facing` (local direction)."""
        vs = [[self._v(p) for p in r] for r in pts]
        mi = self._mi(mat)
        want = (G2B @ self.M).to_3x3() @ Vector(facing)
        for i in range(len(pts) - 1):
            for j in range(len(pts[0]) - 1):
                f = self._face((vs[i][j], vs[i][j + 1], vs[i + 1][j + 1], vs[i + 1][j]), mi,
                               (uvs[i][j], uvs[i][j + 1], uvs[i + 1][j + 1], uvs[i + 1][j]))
                f.normal_update()
                if f.normal.dot(want) < 0:
                    f.normal_flip()

    def text(self, s, size, mat, m, extrude=0.0012, font=FONT_SANS, warp=None, width=None):
        v, t = text_triangles(s, size, font, extrude=extrude, res=2)
        if width:
            v[:, :2] *= width / (v[:, 0].max() - v[:, 0].min())
        mi = self._mi(mat)
        with self.at(m):
            vs = [self._v(warp(*p) if warp else p) for p in v]
        for a, b, c in t:
            if len({a, b, c}) == 3:
                try:
                    f = self._face((vs[a], vs[b], vs[c]), mi)
                    f.smooth = False
                except ValueError:
                    pass   # duplicate triangle emitted by the font tessellator

    def finish(self, path, ground=True):
        bm = self.bm
        ys = [v.co.z for v in bm.verts]
        if ground:
            off = min(ys)
            for v in bm.verts:
                v.co.z -= off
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
        bpy.ops.export_scene.gltf(filepath=str(path), export_format="GLB", use_selection=True,
                                  export_apply=True, export_yup=True, export_materials="EXPORT")
        co = np.array([v.co[:] for v in me.vertices])
        lo, hi = co.min(0), co.max(0)
        # Report in Godot axes
        REPORT.append((path.name, path.stat().st_size, tris,
                       (hi[0] - lo[0], hi[2] - lo[2], hi[1] - lo[1]), lo[2], len(self.mats)))


REPORT = []


def new_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    _fonts.clear()


def lerp(a, b, t):
    return a + (b - a) * t


def smooth_path(pts, n):
    """Catmull-Rom through pts, n samples per span."""
    P = [Vector(p) for p in pts]
    P = [P[0] * 2 - P[1]] + P + [P[-1] * 2 - P[-2]]
    out = []
    for i in range(1, len(P) - 2):
        a, b, c, d = P[i - 1:i + 3]
        for k in range(n):
            t = k / n
            out.append(0.5 * ((2 * b) + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t * t + (3 * b - a - 3 * c + d) * t ** 3))
    out.append(P[-2])
    return out


# =============================================================================
# TOOLS (emitters: draw into any Builder at its current transform)
# =============================================================================

def emit_axe(b, flathead=False):
    """0.90 m axe, head up, blade toward -X, shaft on X = 0, centred on Z = 0."""
    # Fawn's-foot hickory handle: gentle S-curve in the blade plane
    path = smooth_path([(0.030, 0.0, 0), (0.022, 0.05, 0), (0.004, 0.16, 0), (-0.006, 0.34, 0),
                        (0.004, 0.56, 0), (0.0, 0.76, 0), (0.0, 0.895, 0)], 6)
    rx, rz = [], []
    for p in path:
        y = p.y
        knob = math.exp(-((y - 0.018) / 0.030) ** 2)
        rx.append(0.0170 + 0.0085 * knob + 0.0030 * max(0, (y - 0.6) / 0.3))
        rz.append(0.0118 + 0.0030 * knob)
    b.sweep(path, rx, "hickory", ry=rz, up=(0, 0, 1), segs=16, uv=(1.0, 2.2))
    b.box((0, 0.8965, 0), (0.030, 0.006, 0.004), "steel", bevel=0.001)     # eye wedge

    yc = 0.845

    def loft(secs, mats):
        """secs: (x, half_h, half_t, bow, y_offset). Rounded hex-like outline of 14 points."""
        rg = []
        for x, hh, ht, bow, dy in secs:
            ts = np.linspace(-1, 1, 7)
            f = [(x - bow * (1 - t * t), yc + dy + t * hh, ht * (1.0 if abs(t) < 0.9 else 0.80)) for t in ts]
            k = [(px, py, -pz) for px, py, pz in f[::-1]]
            rg.append(f + k)
        b.rings(rg, mats[0], mats=mats)

    # Eye + blade. Cheeks painted, last 25 mm ground bright.
    loft([(0.026, 0.036, 0.0215, 0, 0), (0.0, 0.037, 0.0235, 0, 0), (-0.026, 0.036, 0.0215, 0, 0),
          (-0.055, 0.035, 0.0150, 0.002, -0.001), (-0.090, 0.042, 0.0105, 0.005, -0.003),
          (-0.125, 0.054, 0.0066, 0.009, -0.006), (-0.145, 0.063, 0.0036, 0.012, -0.008),
          (-0.160, 0.069, 0.0005, 0.014, -0.009)],
         ["red_forged"] * 5 + ["steel"] * 2)
    if flathead:
        loft([(0.024, 0.034, 0.0210, 0, 0), (0.052, 0.031, 0.0200, 0, 0), (0.058, 0.033, 0.0215, 0, 0),
              (0.074, 0.033, 0.0215, 0, 0), (0.078, 0.030, 0.0190, 0, 0)],
             ["red_forged", "red_forged", "steel", "steel"])
    else:
        loft([(0.024, 0.033, 0.0205, 0, 0), (0.055, 0.025, 0.0150, 0, 0.002), (0.095, 0.017, 0.0105, 0, 0.000),
              (0.135, 0.0095, 0.0065, 0, -0.008), (0.165, 0.0045, 0.0034, 0, -0.018), (0.182, 0.0010, 0.0010, 0, -0.026)],
             ["red_forged"] * 3 + ["steel"] * 2)


def emit_halligan(b):
    """0.76 m Pro-Bar: fork down, adze toward +X, pick toward +Z (clear of the wall it hangs on)."""
    def oct_ring(y, r):
        return [(r * math.cos(PI / 8 + i * PI / 4), y, r * math.sin(PI / 8 + i * PI / 4)) for i in range(8)]
    # Octagonal shaft with knurled grip bands
    b.rings([oct_ring(y, r) for y, r in ((0.145, 0.0135), (0.16, 0.0125), (0.68, 0.0125), (0.70, 0.0150))], "chrome")
    for y0 in (0.30, 0.46):
        prof = []
        for i in range(17):
            prof.append((0.0136 if i % 2 else 0.0128, y0 + i * 0.006))
        b.lathe(prof, (0, 0, 0), (0, 1, 0), "steel", segs=16)
    # Fork: shoulder then two tapered, slightly curved tines with a nail-claw V
    b.sweep([(0, 0.195, 0), (0, 0.170, 0), (0, 0.145, 0.001), (0, 0.118, 0.003)],
            [0.0130, 0.0175, 0.0240, 0.0260], "chrome", ry=[0.0130, 0.0125, 0.0110, 0.0095], up=(0, 0, 1), rect=True)
    for s in (-1, 1):
        path = [(s * lerp(0.0150, 0.0195, t), lerp(0.128, 0.0, t), 0.003 + 0.020 * t * t) for t in np.linspace(0, 1, 9)]
        b.sweep(path, [lerp(0.0112, 0.0070, t) for t in np.linspace(0, 1, 9)], "chrome",
                ry=[lerp(0.0090, 0.0012, t) for t in np.linspace(0, 1, 9)], up=(0, 0, 1), rect=True)
    # Head block
    b.box((0, 0.725, 0), (0.040, 0.056, 0.036), "chrome", bevel=0.006)
    b.lathe([(0.016, 0), (0.016, 0.004), (0.012, 0.007)], (0, 0.753, 0), (0, 1, 0), "chrome", segs=16)
    # Adze: broad curved blade
    t = np.linspace(0, 1, 11)
    b.sweep([(0.012 + 0.145 * q, 0.726 - 0.034 * q ** 2.2, 0) for q in t], [lerp(0.0130, 0.0010, q ** 0.8) for q in t],
            "chrome", ry=[lerp(0.0170, 0.0270, min(q * 1.8, 1)) for q in t], up=(0, 0, 1), rect=True)
    # Pick: round taper, curved, square to the adze on the real tool
    b.sweep([(-0.006 - 0.02 * q, 0.726 - 0.030 * q ** 2, 0.012 + 0.140 * q) for q in t],
            [lerp(0.0140, 0.0012, q ** 1.15) for q in t], "chrome", segs=14)


def emit_pike_pole(b, length=2.40):
    """D-handle at the bottom, New York hook at the top, hook toward +X."""
    r = 0.0165
    top = length - 0.165
    # D-handle
    d = [(0.0, 0.128, 0), (-0.030, 0.112, 0), (-0.056, 0.078, 0), (-0.058, 0.034, 0), (-0.050, 0.0125, 0),
         (0.0, 0.0115, 0), (0.050, 0.0125, 0), (0.058, 0.034, 0), (0.056, 0.078, 0), (0.030, 0.112, 0), (0.0, 0.128, 0)]
    b.sweep(smooth_path(d, 5), 0.0115, "black", up=(0, 0, 1), segs=12)
    b.lathe([(0.018, 0), (0.021, 0.006), (0.021, 0.085), (r, 0.10)], (0, 0.115, 0), (0, 1, 0), "black", segs=16)
    b.lathe([(r, 0), (r, top - 0.13)], (0, 0.13, 0), (0, 1, 0), "fiberglass", segs=18)
    for y in (0.75, 1.15, 1.55):
        b.lathe([(r + 0.0006, 0), (r + 0.0006, 0.05)], (0, y, 0), (0, 1, 0), "black", segs=18)
    # Ferrule with rivets
    b.lathe([(r + 0.001, -0.09), (r + 0.004, -0.085), (r + 0.004, 0.0), (0.0125, 0.022)], (0, top, 0), (0, 1, 0), "dark_steel", segs=18)
    for y in (top - 0.065, top - 0.025):
        b.lathe([(0.004, 0), (0.004, 0.0025), (0.002, 0.004)], (0, y, r + 0.003), (0, 0, 1), "steel", segs=8)
    # Chisel spike and swept-back hook
    t = np.linspace(0, 1, 8)
    b.sweep([(0, top + 0.01 + (length - top - 0.01) * q, 0) for q in t], [lerp(0.0115, 0.0070, q) for q in t], "steel",
            ry=[lerp(0.0110, 0.0012, q) for q in t], up=(0, 0, 1), rect=True)
    hook = smooth_path([(0.0, top + 0.055, 0), (0.030, top + 0.070, 0), (0.062, top + 0.058, 0),
                        (0.078, top + 0.022, 0), (0.074, top - 0.020, 0)], 5)
    q = np.linspace(0, 1, len(hook))
    b.sweep(hook, [lerp(0.0095, 0.0016, k ** 1.4) for k in q], "steel",
            ry=[lerp(0.0100, 0.0040, k) for k in q], up=(0, 0, 1), rect=True)


def emit_bolt_cutters(b):
    """0.92 m, jaws up."""
    for s in (-1, 1):
        p = smooth_path([(s * 0.062, 0.0, 0), (s * 0.058, 0.20, 0), (s * 0.040, 0.50, 0), (s * 0.020, 0.70, 0)], 6)
        b.sweep(p, 0.0125, "red", segs=12)
        b.sweep(smooth_path([(s * 0.062, -0.005, 0), (s * 0.061, 0.08, 0), (s * 0.058, 0.18, 0)], 4), 0.0165, "rubber", segs=12)
        b.box((s * 0.020, 0.745, 0), (0.030, 0.110, 0.022), "dark_steel", R(0, 0, s * 6), 0.004)
        b.prism([(s * x, y) for x, y in ((0.002, 0.80), (0.036, 0.805), (0.042, 0.835), (0.032, 0.880), (0.012, 0.915), (0.0015, 0.900))],
                -0.009, 0.009, "steel", 0.003)
    for x, y in ((0, 0.715), (-0.022, 0.775), (0.022, 0.775), (0, 0.815)):
        b.lathe([(0.009, -0.016), (0.009, 0.014), (0.006, 0.017)], (x, y, 0), (0, 0, 1), "steel", segs=8)


def emit_tic(b):
    """Handheld thermal imaging camera in its wall charger; back plate on Z = 0."""
    b.box((0, 0.08, 0.012), (0.17, 0.16, 0.024), "black", bevel=0.006)
    b.box((0, 0.028, 0.065), (0.13, 0.055, 0.10), "black", bevel=0.010)
    b.ball((0.062, 0.140, 0.026), 0.005, "led_green", 10, 6)
    b.box((0, 0.105, 0.075), (0.052, 0.13, 0.048), "rubber", R(-8), 0.014)          # pistol grip
    b.box((0, 0.215, 0.080), (0.118, 0.105, 0.105), "yellow", bevel=0.020)          # body
    b.box((0, 0.215, 0.133), (0.104, 0.090, 0.012), "black", bevel=0.005)
    b.box((0, 0.218, 0.1395), (0.082, 0.062, 0.004), "screen", bevel=0.001)
    b.lathe([(0.030, 0), (0.030, 0.012), (0.024, 0.014)], (0, 0.215, 0.030), (0, 0, -1), "black", segs=18)


# =============================================================================
# SCBA
# =============================================================================

def emit_scba(b):
    """Scott-style pack standing upright on its base, bottle facing +Z, straps at the back."""
    zc, rb = 0.115, 0.086          # bottle axis / radius
    # Bottle: 4500 psi carbon wrap with yellow shoulders and band
    prof = [(0.018, 0.060), (0.034, 0.066), (0.060, 0.082), (0.079, 0.106), (rb, 0.135), (rb, 0.225), (rb + 0.0006, 0.2255),
            (rb + 0.0006, 0.345), (rb, 0.3455), (rb, 0.470), (0.080, 0.500), (0.063, 0.526), (0.036, 0.544), (0.012, 0.551)]
    mats = ["yellow"] * 4 + ["carbon"] * 2 + ["yellow"] + ["carbon"] * 2 + ["yellow"] * 4
    b.lathe(prof, (0, 0, zc), (0, 1, 0), "carbon", segs=32, mats=mats)
    for y in (0.158, 0.440):
        b.lathe([(rb + 0.0008, 0), (rb + 0.0008, 0.016)], (0, y, zc), (0, 1, 0), "lime", segs=32)

    def wrap(x, y, z):
        a = x / rb
        rr = rb + 0.0010 + z
        return (rr * math.sin(a), y, rr * math.cos(a))
    b.text("SCOTT", 0.040, "black", T(0, 0.305, zc), 0.0004, FONT_BLACK, wrap, width=0.125)
    b.text("4500 PSI", 0.026, "black", T(0, 0.255, zc), 0.0004, FONT_SANS, wrap, width=0.105)
    # Valve, handwheel, gauge
    b.lathe([(0.020, 0), (0.020, 0.030), (0.016, 0.034)], (0, 0.028, zc), (0, 1, 0), "brass", segs=16)
    b.sweep([(0.0, 0.042, zc), (0.055, 0.042, zc)], 0.009, "brass", segs=10)
    b.lathe([(0.020, 0), (0.024, 0.004), (0.024, 0.022), (0.019, 0.026)], (0.050, 0.042, zc), (1, 0, 0), "rubber",
            segs=32, rfn=lambda q: 1 + 0.06 * math.cos(8 * q))
    b.lathe([(0.017, 0), (0.017, 0.012)], (-0.018, 0.042, zc), (-1, 0, 0), "white", segs=16)

    # Backframe: contoured lumbar plate + side rails + cylinder cradle
    ys = np.linspace(0.02, 0.56, 14)
    plate = []
    for y in ys:
        w = 0.105 + 0.030 * math.cos((y - 0.02) / 0.54 * 2 * PI) + (0.012 if y > 0.45 else 0)
        zz = -0.004 - 0.020 * math.sin((y - 0.02) / 0.54 * PI)
        xs = np.linspace(-1, 1, 9)
        f = [(w * x, y, zz + 0.012 - 0.016 * x * x) for x in xs]
        plate.append(f + [(p[0], p[1], p[2] - 0.010) for p in f[::-1]])
    b.rings(plate, "black")
    for s in (-1, 1):
        b.sweep(smooth_path([(s * 0.105, 0.012, 0.018), (s * 0.090, 0.16, 0.010), (s * 0.080, 0.32, 0.008),
                             (s * 0.088, 0.46, 0.012), (s * 0.060, 0.578, 0.022)], 5), 0.0085, "dark_steel", segs=10)
    b.sweep([(-0.060, 0.578, 0.022), (0, 0.585, 0.024), (0.060, 0.578, 0.022)], 0.0095, "dark_steel", segs=10)
    # Base boot the pack stands on
    b.box((0, 0.013, 0.075), (0.225, 0.026, 0.175), "rubber", bevel=0.010)
    b.box((-0.078, 0.060, 0.030), (0.060, 0.075, 0.045), "black", bevel=0.010)       # pressure reducer
    # Bottle strap with buckle
    ring = [(math.sin(a) * (rb + 0.004), 0.385, zc + math.cos(a) * (rb + 0.004)) for a in np.linspace(-2.35, 2.35, 28)]
    b.sweep(ring, 0.0022, "webbing", ry=0.019, up=(0, 1, 0), rect=True)
    b.box((0, 0.385, zc + rb + 0.010), (0.050, 0.044, 0.014), "dark_steel", bevel=0.004)

    # Shoulder harness: padded top, webbing tail back to the waist
    for s in (-1, 1):
        pad = smooth_path([(s * 0.050, 0.545, 0.004), (s * 0.066, 0.590, -0.040), (s * 0.082, 0.560, -0.100),
                           (s * 0.094, 0.450, -0.128), (s * 0.102, 0.330, -0.118)], 6)
        b.sweep(pad, 0.0095, "webbing", ry=0.029, up=(s * 0.98, 0, 0.18), rect=True)
        stripe = [p + Vector((0, 0.004, -0.009)) for p in pad[10:21]]
        b.sweep(stripe, 0.0022, "lime", ry=0.012, up=(s * 0.98, 0, 0.18), rect=True)
        b.box((s * 0.102, 0.318, -0.118), (0.054, 0.034, 0.014), "dark_steel", bevel=0.004)
        b.sweep(smooth_path([(s * 0.103, 0.315, -0.116), (s * 0.116, 0.20, -0.092), (s * 0.112, 0.085, -0.020)], 6),
                0.0022, "webbing", ry=0.019, up=(s * 0.98, 0, 0.18), rect=True)
        # Waist pad and belt
        belt = smooth_path([(s * 0.095, 0.095, -0.006), (s * 0.150, 0.092, -0.026), (s * 0.172, 0.088, -0.078), (s * 0.140, 0.084, -0.128)], 6)
        b.sweep(belt, 0.0085, "webbing", ry=0.034, up=(0, 1, 0), rect=True)
    b.box((0, 0.084, -0.140), (0.070, 0.046, 0.016), "red", bevel=0.005)
    b.sweep([(-0.145, 0.084, -0.128), (0, 0.084, -0.138), (0.145, 0.084, -0.128)], 0.0022, "webbing", ry=0.019, up=(0, 1, 0), rect=True)
    # Chest gauge / PASS console on its hose
    b.sweep(smooth_path([(0.078, 0.090, 0.012), (0.118, 0.30, -0.02), (0.100, 0.555, -0.045), (0.112, 0.47, -0.142), (0.108, 0.40, -0.148)], 7),
            0.0055, "rubber", segs=8)
    b.box((0.108, 0.375, -0.150), (0.044, 0.070, 0.024), "black", bevel=0.007)
    b.lathe([(0.015, 0), (0.015, 0.003)], (0.108, 0.388, -0.161), (0, 0, -1), "lime", segs=16)

    # Panoramic facepiece resting on the bench in front of the pack
    with b.at(T(0.0, 0.092, 0.315) @ R(-14)):
        def lens(u, v, k=1.0):
            a = u * 1.22
            return (0.088 * k * math.sin(a), 0.082 * k * v - 0.004, 0.066 * k * math.cos(a) * math.sqrt(max(1 - 0.35 * v * v, 0)) - 0.030)
        us, vs_ = np.linspace(-1, 1, 19), np.linspace(-0.62, 0.94, 11)
        pts = [[lens(u * math.sqrt(max(1 - 0.42 * max(v, 0) ** 3, 0)), v) for u in us] for v in vs_]
        b.patch(pts, "visor", [[(0, 0)] * 19] * 11, (0, 0, 1))
        rim = pts[0] + [r[-1] for r in pts[1:-1]] + pts[-1][::-1] + [r[0] for r in pts[1:-1]][::-1]
        b.sweep(rim, 0.0075, "rubber", segs=10, loop=True)
        # Rubber face skirt behind the lens
        sk = []
        for k, z in ((1.0, 0.0), (0.96, -0.022), (0.84, -0.040)):
            sk.append([(p[0] * k, p[1] * k, p[2] + z) for p in rim])
        b.rings(sk, "rubber", cap=False)
        # Nose cup, regulator, voice amp
        b.ball((0, -0.048, 0.010), (0.034, 0.030, 0.028), "rubber")
        b.lathe([(0.030, 0), (0.033, 0.006), (0.033, 0.026), (0.026, 0.034), (0.012, 0.037)], (0, -0.056, 0.030), (0, -0.25, 1), "black", segs=24)
        b.lathe([(0.012, 0), (0.012, 0.004)], (0, -0.0655, 0.066), (0, -0.25, 1), "red", segs=16)
        for s in (-1, 1):   # harness tabs and head straps
            b.box((s * 0.082, 0.020, -0.012), (0.012, 0.022, 0.026), "dark_steel", bevel=0.003)
            b.sweep(smooth_path([(s * 0.082, 0.020, -0.020), (s * 0.072, 0.030, -0.075), (0, 0.034, -0.105)], 5), 0.002, "webbing",
                    ry=0.009, up=(0, 1, 0), rect=True)
            b.sweep(smooth_path([(s * 0.058, 0.066, -0.016), (s * 0.046, 0.074, -0.070), (0, 0.040, -0.106)], 5), 0.002, "webbing",
                    ry=0.008, up=(0, 1, 0), rect=True)
    # Low-pressure regulator hose from the reducer around to the facepiece
    b.sweep(smooth_path([(-0.095, 0.055, 0.035), (-0.150, 0.075, 0.090), (-0.165, 0.050, 0.200), (-0.120, 0.022, 0.315),
                         (-0.060, 0.022, 0.375), (-0.012, 0.030, 0.375)], 8), 0.0075, "rubber", segs=10)


# =============================================================================
# HOSE
# =============================================================================

def emit_coupling(b, p, axis, r, mat="brass", lugs=3):
    """Threaded / Storz-style coupling, length about 2.6 r."""
    b.lathe([(r * 0.78, 0), (r * 0.98, r * 0.10), (r * 0.98, r * 1.0), (r * 1.10, r * 1.08), (r * 1.10, r * 1.65),
             (r * 0.98, r * 1.73), (r * 0.98, r * 2.4), (r * 0.80, r * 2.5), (r * 0.72, r * 2.5), (r * 0.70, r * 1.2)],
            p, axis, mat, segs=24)
    ax = Vector(axis).normalized()
    ref = Vector((0, 0, 1)) if abs(ax.z) < 0.8 else Vector((1, 0, 0))
    u = ax.cross(ref).normalized()
    v = ax.cross(u)
    for i in range(lugs):
        a = 2 * PI * i / lugs + 0.4
        d = u * math.cos(a) + v * math.sin(a)
        b.lathe([(r * 0.20, 0), (r * 0.17, r * 0.24), (r * 0.08, r * 0.28)], Vector(p) + ax * (r * 1.36) + d * (r * 1.04), d, mat, segs=8)


def emit_nozzle(b):
    """Pistol-grip combination nozzle pointing +X, inlet at the origin."""
    b.lathe([(0.030, 0), (0.030, 0.045), (0.024, 0.052)], (0, 0, 0), (1, 0, 0), "brass", segs=40, rfn=lambda q: 1 + 0.03 * math.cos(10 * q))
    b.ball((0.075, 0, 0), (0.034, 0.031, 0.031), "aluminum", 18, 10)
    b.lathe([(0.021, 0), (0.021, 0.06), (0.030, 0.075), (0.036, 0.090), (0.038, 0.150)], (0.090, 0, 0), (1, 0, 0), "black", segs=24)
    b.lathe([(0.038, 0), (0.043, 0.006), (0.043, 0.050), (0.040, 0.056), (0.030, 0.056), (0.024, 0.030)], (0.235, 0, 0), (1, 0, 0), "rubber",
            segs=54, rfn=lambda q: 1 + 0.025 * math.cos(18 * q))
    b.lathe([(0.018, 0), (0.018, 0.022)], (0.250, 0, 0), (1, 0, 0), "steel", segs=16)
    b.box((0.066, -0.078, 0), (0.034, 0.112, 0.030), "black", R(0, 0, -14), 0.011)                # pistol grip
    for s in (-1, 1):
        b.lathe([(0.011, 0), (0.011, 0.012)], (0.075, 0, s * 0.028), (0, 0, s), "steel", segs=12)
    b.sweep(smooth_path([(0.075, 0.000, 0.040), (0.045, 0.045, 0.040), (0.030, 0.066, 0.024), (0.028, 0.068, 0),
                         (0.030, 0.066, -0.024), (0.045, 0.045, -0.040), (0.075, 0.000, -0.040)], 5), 0.0065, "red", segs=10)  # bale


def serpentine(half, y0, layers, dy, turn=7):
    """Accordion fold in the XY plane between x = -half and +half; first layer runs +X."""
    r = dy / 2
    pts = []
    for i in range(layers):
        y, s = y0 + i * dy, 1 if i % 2 == 0 else -1
        pts += [(s * x, y, 0) for x in np.linspace(-half, half, 6)]
        if i < layers - 1:
            pts += [(s * (half + r * 1.0 * math.sin(a)), y + r - r * math.cos(a), 0) for a in np.linspace(0, PI, turn + 2)[1:-1]]
    return pts


def emit_flat_fold(b, half, layers, dy, width, mat):
    """Folded lay-flat hose, base on Y = 0, width along Z."""
    b.sweep(serpentine(half, dy * 0.5, layers, dy), dy * 0.44, mat, ry=width / 2, up=(0, 0, 1), rect=True)


def emit_donut(b, r0, r1, width, turns, mat):
    """Rolled lay-flat hose lying on its side: Archimedean spiral around +Y, base on Y = 0."""
    pitch = (r1 - r0) / turns
    n = int(turns * 30)
    pts = []
    for i in range(n + 1):
        a = 2 * PI * turns * i / n
        r = r0 + pitch * a / (2 * PI)
        pts.append((r * math.cos(a), width / 2, r * math.sin(a)))
    b.sweep(pts, pitch * 0.43, mat, ry=width / 2, up=(0, 1, 0), rect=True)
    return Vector(pts[-1])


def emit_hose_stack(b):
    # Left: two rolled 2.5 in yellow supply sections
    for i, (rot, jx) in enumerate(((0, 0.0), (140, 0.012))):
        with b.at(T(-0.30 + jx, i * 0.112, 0) @ R(0, rot, 0)):
            end = emit_donut(b, 0.045, 0.235, 0.108, 9, "hose_yellow")
            emit_coupling(b, (end.x, 0.054, end.z), (0, 0, 1), 0.047)
    # Right: 1.75 in red attack line, two flat-fold bundles strapped together
    for z in (-0.062, 0.062):
        with b.at(T(0.33, 0, z)):
            emit_flat_fold(b, 0.255, 7, 0.030, 0.112, "hose_red")
    for x in (0.20, 0.46):
        h = 0.217
        loop = [(x, -0.0 + 0.003, -0.124), (x, 0.003, 0.124), (x, h, 0.124), (x, h, -0.124)]
        for p, q in zip(loop, loop[1:] + loop[:1]):
            c = (Vector(p) + Vector(q)) / 2
            d = Vector(q) - Vector(p)
            b.box(c, (0.032, max(abs(d.y), 0.005), max(abs(d.z), 0.005)), "webbing", bevel=0.001)
    emit_coupling(b, (0.560, 0.196, -0.062), (1, 0, 0), 0.034)
    # Nozzle laid across the bundle, grip to the side
    with b.at(T(0.185, 0.262, 0.045) @ R(90, 0, 0)):
        emit_nozzle(b)


# =============================================================================
# LADDER
# =============================================================================

def emit_ladder(b, length=4.8, spurs=True):
    """Nested 2-section aluminium extension ladder on edge: length along X, back on Z = 0, base on Y = 0."""
    L = length / 2

    def section(x0, x1, y0, y1, z, rung_r, depth):
        for y in (y0 + 0.016, y1 - 0.016):
            b.box(((x0 + x1) / 2, y, z), (x1 - x0, 0.010, depth), "aluminum", bevel=0.002)                # web
            for dz in (-1, 1):                                                                             # flanges
                b.box(((x0 + x1) / 2, y, z + dz * (depth / 2 - 0.004)), (x1 - x0, 0.032, 0.008), "aluminum", bevel=0.002)
        n = int(round((x1 - x0 - 0.30) / 0.3556))      # 14 in rung centres (NFPA 1931)
        for i in range(n + 1):
            x = x0 + 0.15 + (x1 - x0 - 0.30) * i / n
            b.lathe([(rung_r, 0), (rung_r, y1 - y0 - 0.032)], (x, y0 + 0.016, z), (0, 1, 0), "aluminum", segs=24,
                    rfn=lambda q: 1.0 + 0.055 * math.cos(12 * q))
            for y, d in ((y0 + 0.012, 1), (y1 - 0.012, -1)):
                b.lathe([(rung_r * 1.35, 0), (rung_r * 1.35, 0.008), (rung_r * 1.05, 0.014)], (x, y, z), (0, d, 0), "aluminum", segs=14)

    section(-L + 0.05, L - 0.06, 0.0, 0.50, 0.075, 0.0165, 0.064)      # bed section
    section(-L + 0.16, L - 0.01, 0.045, 0.455, 0.148, 0.0155, 0.054)   # fly section
    for y in (0.016, 0.484):
        if spurs:   # steel butt spur with rubber pad
            b.prism([(-L + 0.10, y - 0.015), (-L + 0.10, y + 0.015), (-L + 0.03, y + 0.013), (-L, y), (-L + 0.03, y - 0.013)],
                    0.052, 0.098, "dark_steel", 0.003)
            b.box((-L + 0.075, y, 0.075), (0.070, 0.036, 0.074), "rubber", bevel=0.006)
        b.box((L - 0.13, y, 0.075), (0.14, 0.0345, 0.066), "red", bevel=0.003)                   # painted tip
    for y in (0.061, 0.439):
        b.box((L - 0.085, y, 0.148), (0.14, 0.0345, 0.056), "red", bevel=0.003)
        b.box((-L + 0.42, y, 0.112), (0.12, 0.030, 0.050), "dark_steel", bevel=0.006)            # pawls
    b.sweep(smooth_path([(-L + 0.40, 0.235, 0.172), (-0.6, 0.250, 0.176), (0.6, 0.242, 0.176), (L - 0.42, 0.250, 0.172)], 8),
            0.0060, "rope", segs=8)                                                             # halyard
    b.lathe([(0.030, -0.008), (0.022, -0.003), (0.022, 0.003), (0.030, 0.008)], (L - 0.40, 0.250, 0.168), (0, 1, 0), "steel", segs=18)
    b.text("DUO-SAFETY", 0.026, "red", T(-0.50, 0.4395, 0.1752), 0.0004, FONT_BLACK, width=0.20)
    b.text("STATION 9", 0.026, "black", T(0.45, 0.4395, 0.1752), 0.0004, FONT_BLACK, width=0.16)
    # Wall / body hooks
    for x in (-L * 0.55, L * 0.55):
        b.box((x, 0.25, 0.006), (0.060, 0.56, 0.012), "dark_steel", bevel=0.003)
        for y in (-0.012, 0.512):
            b.box((x, y, 0.090), (0.060, 0.012, 0.180), "dark_steel", bevel=0.003)
        b.box((x, 0.006, 0.182), (0.060, 0.048, 0.012), "dark_steel", bevel=0.003)


# =============================================================================
# HELMET
# =============================================================================

def emit_helmet(b, shell, rank):
    """Traditional leather-style helmet, front = +Z."""
    AX, AZ, HT = 0.116, 0.140, 0.142

    def dome(phi, v, k=1.0):
        a = v * PI / 2
        r = math.cos(a) ** 0.80
        rib = 0.0
        for i in range(8):
            d = (phi - (i + 0.5) * PI / 4 + PI) % (2 * PI) - PI
            rib = max(rib, math.exp(-(d / 0.048) ** 2))
        k = k * (1 + 0.040 * rib * min(1.0, v * 5) * (1.0 if v < 0.95 else 0.3))
        return (AX * r * k * math.sin(phi), HT * math.sin(a) * (1 + (k - 1) * 0.8), AZ * r * k * math.cos(phi))

    N = 96
    phis = [2 * PI * i / N for i in range(N)]

    def back(p):
        return (1 - math.cos(p)) / 2

    def brim(p, t, dy=0.0):
        """t = 0 at the shell, 1 at the brim edge. Long duck-tail at the rear, rolled sides."""
        w = 0.032 + 0.006 * math.cos(p) ** 2 + 0.082 * back(p) ** 2.6
        y = -0.006 * t - (0.052 * back(p) ** 2.4) * t ** 1.5 + 0.007 * (math.sin(p) ** 2) * t ** 2
        return ((AX + w * t) * math.sin(p), y + dy, (AZ + w * t) * math.cos(p))

    # Outer shell: dome from crown to base, then brim out, around the lip, and back underneath
    rings = [[dome(p, v) for p in phis] for v in np.linspace(0.985, 0.0, 16)]
    rings += [[brim(p, t) for p in phis] for t in (0.12, 0.35, 0.6, 0.85, 1.0)]
    n_shell = len(rings)
    rings += [[brim(p, 1.015, -0.0025) for p in phis], [brim(p, 1.0, -0.006) for p in phis],
              [brim(p, 0.5, -0.006) for p in phis], [brim(p, 0.0, -0.006) for p in phis]]
    rings += [[dome(p, v, 0.94) for p in phis] for v in (0.05, 0.3, 0.6, 0.85, 0.97)]
    b.rings(rings, shell, mats=[shell] * (n_shell + 2) + ["black"] * (len(rings) - n_shell - 3))
    # Edge trim bead and comb finial
    b.sweep([brim(p, 1.005, -0.003) for p in phis], 0.0036, "black", segs=8, loop=True)
    b.ball((0, HT + 0.002, 0), (0.020, 0.008, 0.024), shell)
    # Hat band
    b.sweep([(x * 1.012, 0.012, z * 1.012) for x, _, z in (dome(p, 0.06) for p in phis)], 0.0018, "black", ry=0.008, up=(0, 1, 0), rect=True, loop=True)

    # Lime-yellow reflective tetrahedrons between the ribs
    for i in range(8):
        c = i * PI / 4
        if i == 0:
            continue    # front shield covers this panel
        pts, uvs = [], []
        for v in np.linspace(0.16, 0.48, 6):
            half = lerp(0.24, 0.02, (v - 0.16) / 0.32)
            pts.append([dome(c + half * u, v, 1.012) for u in np.linspace(-1, 1, 7)])
            uvs.append([(0, 0)] * 7)
        b.patch(pts, "lime", uvs, (math.sin(c), 0.4, math.cos(c)))

    # Front shield (leather, gold faced), leaning back onto the eagle
    sh = [(0.0, 0.142), (0.016, 0.137), (0.030, 0.124), (0.044, 0.130), (0.056, 0.121), (0.060, 0.095), (0.0585, 0.055),
          (0.050, 0.026), (0.030, 0.008), (0.0, 0.0)]
    outline = sh + [(-x, y) for x, y in sh[-2:0:-1]]
    with b.at(T(0, 0.010, 0.160) @ R(-15)):
        def inset(k):
            return [(x * k, 0.070 + (y - 0.070) * k) for x, y in outline]
        b.prism(outline, -0.0030, 0.0020, "leather", 0.0010)
        b.prism(inset(0.94), 0.0018, 0.0036, "gold", 0.0008)
        b.prism(inset(0.80), 0.0034, 0.0042, "leather" if rank else "black", 0.0003)
        b.text("E9", 0.05, "gold", T(0, 0.056, 0.0046), 0.0010, FONT_SERIF, width=0.064)
        b.text("PORTLAND", 0.01, "gold", T(0, 0.090, 0.0046), 0.0006, FONT_SANS, width=0.070)
        if rank:
            b.text("CAPTAIN", 0.01, "gold", T(0, 0.1035, 0.0046), 0.0006, FONT_SANS, width=0.046)
        b.text("PF&R", 0.01, "gold", T(0, 0.024, 0.0046), 0.0006, FONT_SANS, width=0.034)

    # Brass eagle front holder
    with b.at(T(0, 0.147, 0.116) @ R(8)):
        b.sweep(smooth_path([(0, -0.022, -0.082), (0, 0.000, -0.056), (0, 0.010, -0.030), (0, 0.008, -0.008)], 5), 0.006, "brass", segs=10)
        b.ball((0, 0.010, 0.000), (0.0090, 0.0120, 0.0160), "brass")
        b.ball((0, 0.026, 0.012), (0.0062, 0.0068, 0.0080), "brass", 12, 7)
        b.sweep([(0, 0.026, 0.018), (0, 0.0245, 0.025), (0, 0.0205, 0.028)], [0.0032, 0.0022, 0.0005], "brass", segs=8)
        for s in (-1, 1):
            wing = [(s * x, y) for x, y in ((0.004, 0.004), (0.014, 0.018), (0.026, 0.026), (0.040, 0.028), (0.037, 0.021), (0.034, 0.016),
                                            (0.029, 0.011), (0.024, 0.006), (0.017, 0.001), (0.007, -0.005))]
            with b.at(R(0, s * 14, 0)):
                b.prism(wing, -0.003, 0.002, "brass", 0.0010)
        b.sweep([(0, 0.0, 0.004), (0, -0.014, 0.012), (0, -0.020, 0.010)], [0.0055, 0.0045, 0.0035], "brass", segs=8)

    # Bourke eye shields: flip-down lenses on brass brackets either side of the front piece
    for s in (-1, 1):
        phi = s * 0.62
        x, y, z = dome(phi, 0.16)
        with b.at(T(x * 1.05, 0.020, z * 1.05) @ R(0, math.degrees(phi) * 0.85, 0) @ R(-20)):
            b.box((0, 0.004, 0.004), (0.050, 0.010, 0.008), "brass", bevel=0.002)
            for hx in (-0.020, 0.020):
                b.lathe([(0.0050, -0.004), (0.0050, 0.004)], (hx, 0.006, 0.009), (1, 0, 0), "brass", segs=10)
            lens = [(-0.031, 0.008), (0.031, 0.008), (0.034, 0.030), (0.026, 0.050), (0.010, 0.056), (-0.010, 0.056), (-0.026, 0.050), (-0.034, 0.030)]
            b.prism(lens, 0.0090, 0.0112, "visor", 0.0006)
            b.sweep([(px, py, 0.0101) for px, py in lens], 0.0017, "brass", segs=6, loop=True)
    # Rear ratchet knob and chin strap
    b.lathe([(0.014, 0), (0.014, 0.010)], (0, -0.012, -AZ * 0.90), (0, 0, 1), "black", segs=32, rfn=lambda q: 1 + 0.06 * math.cos(8 * q))
    b.sweep(smooth_path([(-0.100, -0.004, 0.020), (-0.085, -0.030, 0.040), (0, -0.044, 0.060), (0.085, -0.030, 0.040), (0.100, -0.004, 0.020)], 6),
            0.0018, "webbing", ry=0.009, up=(0, 0, 1), rect=True)


# =============================================================================
# PLYMOVENT EXHAUST DROP
# =============================================================================

PLYMOVENT_H = 4.95


def emit_plymovent(b):
    """Hangs from the ceiling rail: top of trolley = PLYMOVENT_H, nozzle turned toward -X at the bottom."""
    H = PLYMOVENT_H
    # Rail trolley with four wheels and spring balancer
    b.box((0, H - 0.060, 0), (0.46, 0.070, 0.13), "aluminum", bevel=0.008)
    b.box((0, H - 0.018, 0), (0.40, 0.036, 0.050), "dark_steel", bevel=0.004)
    for x in (-0.17, 0.17):
        for s in (-1, 1):
            b.lathe([(0.026, 0), (0.030, 0.004), (0.030, 0.016), (0.026, 0.020)], (x, H - 0.040, s * 0.066), (0, 0, s), "rubber", segs=16)
    b.lathe([(0.075, -0.045), (0.085, -0.038), (0.085, 0.038), (0.075, 0.045)], (0.27, H - 0.190, 0), (0, 0, 1), "yellow", segs=28)
    b.lathe([(0.028, 0.044), (0.028, 0.054)], (0.27, H - 0.190, 0), (0, 0, 1), "black", segs=16)
    b.box((0.25, H - 0.105, 0), (0.050, 0.040, 0.050), "dark_steel", bevel=0.004)
    # Collar
    b.lathe([(0.100, 0), (0.100, -0.06), (0.088, -0.07), (0.088, -0.16)], (0, H - 0.095, 0), (0, 1, 0), "aluminum", segs=28)

    # Corrugated hose: yellow with black wear ribs
    guide = smooth_path([(0, H - 0.20, 0), (0.01, 3.9, 0), (0.05, 3.0, 0), (0.13, 2.0, 0), (0.19, 1.25, 0), (0.17, 0.78, 0),
                         (0.05, 0.44, 0), (-0.10, 0.335, 0)], 40)
    cum = np.concatenate([[0], np.cumsum([(q - p).length for p, q in zip(guide, guide[1:])])])
    step = 0.0125                                      # 4 rings per 50 mm corrugation
    n = int(cum[-1] / step)
    s_at = np.linspace(0, cum[-1], n + 1)
    G = np.array([p[:] for p in guide])
    pts = np.stack([np.interp(s_at, cum, G[:, i]) for i in range(3)], 1)
    rad = [(0.070, 0.080, 0.087, 0.080)[i % 4] for i in range(n + 1)]
    mats = ["black" if i % 4 in (1, 2) else "yellow" for i in range(n)]
    b.sweep([tuple(p) for p in pts], rad, "yellow", up=(0, 0, 1), segs=20, mats=mats, cap=False)

    # Balancer cable to a hose saddle
    b.sweep([(0.27, H - 0.27, 0), (0.235, 1.42, 0)], 0.0030, "steel", segs=6)
    sad = Vector((0.182, 1.38, 0))
    b.lathe([(0.093, -0.045), (0.096, -0.040), (0.096, 0.040), (0.093, 0.045)], sad, (0.02, 1, 0), "red", segs=24)
    b.sweep(smooth_path([(0.262, 1.36, 0), (0.300, 1.39, 0), (0.262, 1.44, 0)], 4), 0.006, "dark_steel", segs=8)

    # Pneumatic grabber nozzle: boot, inflatable cuff, handle
    d = Vector((-0.97, -0.22, 0)).normalized()
    o = Vector((-0.085, 0.340, 0))
    b.lathe([(0.088, 0), (0.094, 0.010), (0.094, 0.070), (0.100, 0.080), (0.112, 0.110), (0.118, 0.150), (0.112, 0.190),
             (0.102, 0.205), (0.090, 0.205), (0.086, 0.120)], o, d, "rubber", segs=28)
    b.lathe([(0.0955, 0.025), (0.0985, 0.030), (0.0985, 0.052), (0.0955, 0.057)], o, d, "aluminum", segs=28)
    b.lathe([(0.1185, 0.138), (0.1205, 0.142), (0.1205, 0.158), (0.1185, 0.162)], o, d, "yellow", segs=28)
    b.sweep(smooth_path([(-0.12, 0.425, 0), (-0.13, 0.52, 0), (-0.06, 0.62, 0), (0.05, 0.62, 0), (0.105, 0.55, 0)], 6), 0.012, "black", segs=10)
    b.sweep(smooth_path([(-0.17, 0.440, 0.03), (-0.02, 0.60, 0.085), (0.17, 1.05, 0.100), (0.17, 1.38, 0.098), (0.06, 2.8, 0.095), (0, H - 0.2, 0.095)], 10),
            0.0055, "black", segs=6)                   # air line


# =============================================================================
# TOOL RACK BOARD
# =============================================================================

def emit_tool_rack(b):
    """2.50 x 1.72 m wall board, back on Z = 0. Tools hang off the front."""
    W, HB = 2.50, 1.72
    b.box((0, HB / 2, 0.022), (W - 0.06, HB - 0.06, 0.012), "pegboard", bevel=0.0, uv_scale=5.0)
    for y in (0.025, HB - 0.025):
        b.box((0, y, 0.025), (W, 0.050, 0.050), "red", bevel=0.006)
    for x in (-W / 2 + 0.025, 0.0, W / 2 - 0.025):
        b.box((x, HB / 2, 0.025 if x else 0.018), (0.050, HB - 0.02, 0.050 if x else 0.030), "red", bevel=0.006)
    for x in (-W / 2 + 0.025, W / 2 - 0.025):
        for y in (0.025, HB - 0.025):
            b.lathe([(0.010, 0), (0.010, 0.004), (0.006, 0.007)], (x, y, 0.050), (0, 0, 1), "steel", segs=6)
    # Header sign
    b.box((0, HB - 0.115, 0.034), (0.96, 0.110, 0.012), "red", bevel=0.004)
    b.text("PF&R STATION 9", 0.05, "gold", T(0, HB - 0.098, 0.0405), 0.0010, FONT_SERIF, width=0.62)
    b.text("ENGINE 9 FORCIBLE ENTRY", 0.03, "white", T(0, HB - 0.145, 0.0405), 0.0008, FONT_SANS, width=0.60)

    def clip(x, y, gap=0.022, reach=0.052, base=0.028):
        b.box((x, y, base + 0.004), (gap * 2 + 0.024, 0.038, 0.008), "dark_steel", bevel=0.002)
        for s in (-1, 1):
            b.box((x + s * (gap + 0.004), y, base + reach / 2), (0.007, 0.026, reach), "dark_steel", bevel=0.002)

    # Two pike poles across the top, hooks to the right
    for i, y in enumerate((HB - 0.225, HB - 0.345)):
        with b.at(T(-1.17, y, 0.066) @ R(0, 0, -90)):
            emit_pike_pole(b, 2.34)
        for x in (-0.80, 0.0, 0.80):
            clip(x, y, 0.020)

    z = 0.074
    # Married irons, strapped
    with b.at(T(-0.93, 0.19, z)):
        emit_axe(b, flathead=True)
    with b.at(T(-0.855, 0.27, z)):
        emit_halligan(b)
    for y in (0.50, 0.80):
        b.box((-0.893, y, z), (0.124, 0.034, 0.046), "webbing", bevel=0.006)
        b.box((-0.893, y, z + 0.0245), (0.040, 0.026, 0.005), "red", bevel=0.001)
        clip(-0.893, y + 0.06, 0.060, 0.050)
    # Spare Halligan and pickhead axe
    with b.at(T(-0.52, 0.27, z)):
        emit_halligan(b)
    clip(-0.52, 0.80); clip(-0.52, 0.52)
    with b.at(T(-0.18, 0.19, z)):
        emit_axe(b)
    clip(-0.18, 0.90); clip(-0.182, 0.48)
    # Bolt cutters
    with b.at(T(0.30, 0.19, z)):
        emit_bolt_cutters(b)
    clip(0.30, 0.60, 0.050); clip(0.30, 0.86, 0.046)
    # Second set: axe + short pick, then thermal cameras on charge
    with b.at(T(0.66, 0.19, z)):
        emit_axe(b, flathead=True)
    clip(0.66, 0.90); clip(0.658, 0.48)
    for i, y in enumerate((0.80, 0.42)):
        with b.at(T(1.00, y, 0.028)):
            emit_tic(b)
    b.box((1.00, 0.735, 0.032), (0.22, 0.030, 0.006), "white", bevel=0.001)
    b.text("TIC 1", 0.02, "black", T(1.00, 0.735, 0.0355), 0.0004, FONT_BLACK, width=0.060)
    b.box((1.00, 0.355, 0.032), (0.22, 0.030, 0.006), "white", bevel=0.001)
    b.text("TIC 2", 0.02, "black", T(1.00, 0.355, 0.0355), 0.0004, FONT_BLACK, width=0.060)
    b.sweep(smooth_path([(1.08, 0.80, 0.034), (1.13, 0.60, 0.034), (1.10, 0.30, 0.034), (1.12, 0.06, 0.034)], 6), 0.004, "black", segs=6)
    # Empty Halligan hooks along the bottom rail
    for x in (-0.95, -0.60, -0.25, 0.20, 0.55):
        b.sweep(smooth_path([(x, 0.115, 0.028), (x, 0.110, 0.065), (x, 0.112, 0.090), (x, 0.138, 0.100)], 4), 0.0055, "steel", segs=8)


# =============================================================================
# ENGINE 9 LIVERY KIT
# =============================================================================

class TruckShell:
    """Ray-casts the real Pierce exterior, in visual_pivot space, for conformal decals."""

    def __init__(self):
        before = set(bpy.data.objects)
        bpy.ops.import_scene.gltf(filepath=str(ENGINE_GLB))
        new = [o for o in bpy.data.objects if o not in before]
        bpy.context.view_layer.update()
        verts, polys = [], []
        inv = G2B.inverted()
        for o in new:
            if o.type != "MESH":
                continue
            base = len(verts)
            for v in o.data.vertices:
                p = inv @ (o.matrix_world @ v.co)
                verts.append(Vector((p.x * ENGINE_SCALE.x, p.y * ENGINE_SCALE.y, p.z * ENGINE_SCALE.z)))
            polys += [[base + i for i in p.vertices] for p in o.data.polygons]
        for o in new:
            bpy.data.objects.remove(o, do_unlink=True)
        for coll in (bpy.data.meshes, bpy.data.materials, bpy.data.images):
            for d in list(coll):
                if d.users == 0:
                    coll.remove(d)
        if not polys:
            raise RuntimeError(f"no mesh found in {ENGINE_GLB}")
        self.bvh = BVHTree.FromPolygons(verts, polys)
        lo = [min(v[i] for v in verts) for i in range(3)]
        hi = [max(v[i] for v in verts) for i in range(3)]
        print("  [truck] X %.2f..%.2f  Y %.2f..%.2f  Z %.2f..%.2f" % (lo[0], hi[0], lo[1], hi[1], lo[2], hi[2]))

    def _x(self, s, y, z):
        hit = self.bvh.ray_cast(Vector((s * 5, y, z)), Vector((-s, 0, 0)))[0]
        return abs(hit.x) if hit else 0.0

    def side(self, s, y, z, off=0.008):
        """Outermost skin X near (y, z) on side s; bridges gaps such as panel seams and wheel arches."""
        x = max(self._x(s, y + dy, z + dz) for dy in (-0.03, 0, 0.03) for dz in (-0.04, 0, 0.04))
        return s * (max(x, 1.035) + off)


def emit_livery(b, truck):
    # ---- 1. Side markings ----------------------------------------------------------------------
    for s in (-1, 1):
        def band(ctrl, mat, off):
            """ctrl: [(z, y_low, y_high)] resampled every ~8 cm and draped on the skin."""
            P = []
            for (z0, a0, c0), (z1, a1, c1) in zip(ctrl, ctrl[1:]):
                n = max(2, int(math.hypot(z1 - z0, a1 - a0) / 0.08))
                P += [(lerp(z0, z1, i / n), lerp(a0, a1, i / n), lerp(c0, c1, i / n)) for i in range(n)]
            P.append(ctrl[-1])
            rows = []
            for q in np.linspace(0, 1, 4):
                rows.append([(truck.side(s, lerp(a, c, q), z, off), lerp(a, c, q), z) for z, a, c in P])
            b.patch(rows, mat, [[(0, 0)] * len(P)] * 4, (s, 0, 0))

        # White reflective belt with gold-leaf edges: cab, Z-jog behind the cab, then full body length
        g = 0.020
        for ctrl in ([(-3.96, 1.125, 1.285), (-2.90, 1.125, 1.285)],
                     [(-1.83, 1.125, 1.285), (-0.62, 1.125, 1.285), (-0.36, 1.555, 1.735), (4.62, 1.555, 1.735)]):
            band(ctrl, "white", 0.008)
            band([(z, a - g, a) for z, a, c in ctrl], "gold", 0.009)
            band([(z, c, c + g) for z, a, c in ctrl], "gold", 0.009)

        # Gold-leaf door emblem, 1.00 x 0.50 m between the two cab door handles
        z0, z1, y0, y1 = -2.35, -1.35, 1.312, 1.812
        rows, uvs = [], []
        for v in np.linspace(0, 1, 9):
            row, uvr = [], []
            for u in np.linspace(0, 1, 17):
                z = lerp(z0, z1, u)
                y = lerp(y0, y1, v)
                row.append((truck.side(s, y, z, 0.011), y, z))
                uvr.append((u if s < 0 else 1 - u, v))     # never mirrored: reads left-to-right on both sides
            rows.append(row)
            uvs.append(uvr)
        b.patch(rows, "emblem", uvs, (s, 0, 0))

        # Unit lettering on the body, above the compartments
        face = R(0, 90 * s, 0)
        xb = abs(truck.side(s, 2.50, 1.6, 0.006))
        b.text("PORTLAND FIRE & RESCUE", 0.12, "gold", T(s * xb, 2.505, 1.75) @ face, 0.0015, FONT_SERIF, width=2.30)

    # ---- 2. Rear chevron panel -------------------------------------------------------------------
    pw, py0, py1, zf = REAR_PANEL_W, 0.92, 2.50, 4.715
    b.box((0, (py0 + py1) / 2, (4.630 + zf) / 2), (pw + 0.02, py1 - py0 + 0.02, zf - 4.630), "aluminum", bevel=0.006)
    v0 = 1.0 - (py1 - py0) / pw      # equal metres per texel in U and V keeps the stripes at a true 45 degrees
    b.patch([[(-pw / 2, py0, zf + 0.003), (pw / 2, py0, zf + 0.003)], [(-pw / 2, py1, zf + 0.003), (pw / 2, py1, zf + 0.003)]],
            "chevrons", [[(0, v0), (1, v0)], [(0, 1), (1, 1)]], (0, 0, 1))
    b.box((0, 2.33, zf + 0.007), (1.02, 0.20, 0.012), "red", bevel=0.004)
    b.text("ENGINE 9", 0.15, "gold", T(0, 2.33, zf + 0.0145), 0.0015, FONT_SERIF, width=0.88)
    for s in (-1, 1):
        # LED tail cluster: warning / amber turn / clear reverse
        for y, m in ((1.52, "lens_red"), (1.34, "lens_amber"), (1.16, "lens_clear")):
            b.box((s * 0.90, y, zf + 0.012), (0.190, 0.150, 0.022), "chrome", bevel=0.008)
            b.box((s * 0.90, y, zf + 0.026), (0.160, 0.120, 0.016), m, bevel=0.007)
        b.box((s * 0.90, 2.33, zf + 0.012), (0.190, 0.150, 0.022), "chrome", bevel=0.008)
        b.box((s * 0.90, 2.33, zf + 0.026), (0.160, 0.120, 0.016), "lens_red", bevel=0.007)
        # Knurled grab rail
        b.sweep(smooth_path([(s * 0.70, 1.10, zf), (s * 0.70, 1.13, zf + 0.055), (s * 0.70, 1.55, zf + 0.060),
                             (s * 0.70, 2.02, zf + 0.055), (s * 0.70, 2.05, zf)], 6), 0.016, "chrome", segs=12)
    # Tailboard step
    b.box((0, 0.735, 4.745), (2.02, 0.040, 0.17), "aluminum", bevel=0.008)

    # ---- 3. Front bumper: Q2B, Grover horns, trash-line tray -------------------------------------
    # The baked shell has lumpy winch/horn shapes on the bumper deck; these parts enclose them.
    x0, x1, zt0, zt1, yb, yt = -0.545, 0.545, -4.745, -4.17, 0.885, 1.185
    b.box((0, yb + 0.010, (zt0 + zt1) / 2), (x1 - x0, 0.020, zt1 - zt0), "aluminum", bevel=0.004)
    b.box((0, (yb + yt) / 2, zt0), (x1 - x0, yt - yb, 0.018), "aluminum", bevel=0.005)
    b.box((0, (yb + yt) / 2, zt1), (x1 - x0, yt - yb, 0.018), "aluminum", bevel=0.005)
    for x in (x0, x1):
        b.box((x, (yb + yt) / 2, (zt0 + zt1) / 2), (0.018, yt - yb, zt1 - zt0), "aluminum", bevel=0.005)
    b.box((0, 1.148, (zt0 + zt1) / 2), (x1 - x0 - 0.02, 0.040, zt1 - zt0 - 0.02), "rubber", bevel=0.004)   # slatted false floor
    for i in range(4):                                                                                      # 1.75 in trash line
        with b.at(T(-0.02, 1.166, zt0 + 0.082 + i * 0.128)):
            emit_flat_fold(b, 0.44, 3, 0.036, 0.116, "hose_red")
    with b.at(T(-0.17, 1.316, -4.46) @ R(90, 0, 0)):
        emit_nozzle(b)
    b.text("E9", 0.16, "red", T(0, 1.035, zt0 - 0.0105) @ R(0, 180, 0), 0.0015, FONT_SERIF, width=0.22)

    # Federal Q2B on the driver's side (-X), grille facing forward
    q = Vector((-0.735, 1.105, -4.76))
    fwd = (0, 0, 1)      # profile runs from the grille rearward
    b.lathe([(0.030, -0.012), (0.120, -0.006), (0.150, 0.000), (0.158, 0.012), (0.158, 0.040), (0.146, 0.052), (0.138, 0.060), (0.138, 0.150),
             (0.146, 0.160), (0.146, 0.176), (0.120, 0.196), (0.098, 0.215), (0.098, 0.385), (0.086, 0.420), (0.050, 0.445), (0.012, 0.452)],
            q, fwd, "chrome", segs=40)
    for i in range(20):                                  # radial grille bars over a dark throat
        a = 2 * PI * i / 20
        c = q + Vector((math.cos(a) * 0.088, math.sin(a) * 0.088, -0.0125))
        b.box(c, (0.092, 0.0065, 0.010), "chrome", R(0, 0, math.degrees(a)), 0.002)
    b.lathe([(0.134, 0), (0.134, 0.004)], q + Vector((0, 0, -0.0125)), fwd, "black", segs=36)
    b.sweep([q + Vector((math.cos(a) * 0.137, math.sin(a) * 0.137, -0.014)) for a in np.linspace(0, 2 * PI, 40, endpoint=False)],
            0.008, "chrome", segs=8, loop=True)
    b.lathe([(0.040, -0.024), (0.044, -0.018), (0.044, -0.008)], q, fwd, "chrome", segs=24)
    b.text("Q", 0.05, "red", T(q.x, q.y, q.z - 0.0245) @ R(0, 180, 0), 0.0008, FONT_SERIF, width=0.040)
    b.box((q.x, 0.930, -4.56), (0.150, 0.085, 0.24), "chrome", bevel=0.012)

    # Twin Grover Stuttertone air horns on the officer's side (+X)
    for x, l, y in ((0.640, 0.54, 1.06), (0.800, 0.46, 1.06)):
        prof = [(0.072, 0.000), (0.076, 0.004), (0.070, 0.012), (0.052, 0.045), (0.036, 0.095), (0.026, 0.170), (0.019, l - 0.10), (0.017, l - 0.05)]
        b.lathe(prof, (x, y, -4.74), (0, 0, 1), "chrome", segs=32)
        b.lathe([(0.064, 0.0005), (0.040, 0.030), (0.020, 0.080)], (x, y, -4.742), (0, 0, 1), "black", segs=24)
        b.lathe([(0.030, 0), (0.038, 0.006), (0.038, 0.034), (0.030, 0.040)], (x, y, -4.74 + l - 0.055), (0, 0, 1), "chrome", segs=24)
        for z in (-4.60, -4.74 + l - 0.09):
            b.box((x, 0.970, z), (0.030, 0.160, 0.030), "chrome", bevel=0.005)

    # ---- 4. Roof: lightbars, crosslay, supply bed ------------------------------------------------
    def lightbar(y, z, w, h=0.135, d=0.34):
        b.box((0, y + 0.018, z), (w, 0.036, d), "chrome", bevel=0.010)
        n = 8
        cell = (w - 0.03) / n
        for i in range(n):
            x = -w / 2 + 0.015 + cell * (i + 0.5)
            m = "lens_red" if i in (0, 1, 6, 7) else ("lens_clear" if i in (2, 5) else "lens_amber" if i == 3 else "lens_red")
            b.box((x, y + 0.036 + (h - 0.036) / 2, z), (cell - 0.008, h - 0.036, d - 0.016), m, bevel=0.022)
            b.box((x, y + 0.036 + (h - 0.036) / 2, z - d / 2 + 0.006), (cell - 0.05, 0.034, 0.012), "chrome", bevel=0.003)
        b.box((0, y + h - 0.004, z), (w - 0.02, 0.014, 0.070), "chrome", bevel=0.005)
        for s in (-1, 1):
            b.box((s * (w / 2 - 0.004), y + 0.060, z), (0.020, 0.090, d - 0.05), "chrome", bevel=0.007)
    lightbar(2.595, -3.185, 2.01, 0.155, 0.40)      # over the cab windshield (encloses the baked bar)
    lightbar(2.940, -1.760, 1.90, 0.160, 0.42)      # raised crew-cab roof

    # Crosslay: two pre-connected attack lines lying across the truck
    ys = 2.845
    for z in (0.02, 0.36, 0.70):
        b.box((0, ys + 0.115, z), (1.78, 0.23, 0.012), "aluminum", bevel=0.003)
    b.box((0, ys + 0.006, 0.36), (1.78, 0.012, 0.68), "aluminum", bevel=0.003)
    for zc, m in ((0.19, "hose_red"), (0.53, "hose_yellow")):
        for dz in (-0.078, 0.078):
            with b.at(T(0, ys + 0.014, zc + dz)):
                emit_flat_fold(b, 0.80, 5, 0.040, 0.145, m)
        with b.at(T(0.50, ys + 0.246, zc) @ R(90, 0, 0)):
            emit_nozzle(b)
    # Main bed: yellow supply hose packed on edge in one continuous fore-aft accordion, inside a low bed frame
    pitch, lanes, hw = 0.066, 21, 0.045
    fold = [(z, 2.856 + hw, x) for x, z in ((y - pitch * lanes / 2, -q) for q, y, _ in serpentine(1.50, pitch / 2, lanes, pitch, 5))]
    b.sweep([(x, y, z + 2.52) for z, y, x in fold], pitch * 0.40, "hose_yellow", ry=hw, up=(0, 1, 0), rect=True)
    for x in (-0.735, 0.735):
        b.box((x, 2.905, 2.52), (0.014, 0.130, 3.24), "aluminum", bevel=0.003)
    for z in (0.90, 4.14):
        b.box((0, 2.880, z), (1.484, 0.080, 0.014), "aluminum", bevel=0.003)
    emit_coupling(b, (0.40, 3.000, 3.72), (0, 0, 1), 0.050)

    # ---- 5. Officer-side ground ladder -----------------------------------------------------------
    xl = abs(truck.side(1, 2.15, 2.2, 0.012))
    with b.at(T(xl, 1.835, 2.28) @ R(0, 90, 0) @ Matrix.Diagonal((1, 1, 0.62, 1))):
        emit_ladder(b, 4.50, spurs=True)


# =============================================================================
# MAIN
# =============================================================================

def build(fname, emit, ground=True):
    new_scene()
    b = Builder(Path(fname).stem)
    emit(b)
    b.finish(OUT_GLB / fname, ground)


def main():
    OUT_GLB.mkdir(parents=True, exist_ok=True)
    OUT_TEX.mkdir(parents=True, exist_ok=True)
    print("=== V8 PF&R gear & Engine 9 livery ===")
    new_scene()
    make_chevrons(OUT_TEX / "pfr_rear_chevrons.png")
    make_door_emblem(OUT_TEX / "pfr_door_emblem.png")
    make_hickory(OUT_TEX / "pfr_hickory_grain.png")
    make_pegboard(OUT_TEX / "pfr_tool_pegboard.png")

    build("pfr_fire_axe.glb", emit_axe)
    build("pfr_fire_axe_flathead.glb", lambda b: emit_axe(b, flathead=True))
    build("pfr_halligan_bar.glb", emit_halligan)
    build("pfr_pike_pole.glb", emit_pike_pole)
    build("pfr_scba_airpack.glb", emit_scba)
    build("pfr_hose_stack.glb", emit_hose_stack)
    build("pfr_ground_ladder.glb", emit_ladder)
    build("pfr_helmet_traditional.glb", lambda b: emit_helmet(b, "helmet_yel", False))
    build("pfr_helmet_captain.glb", lambda b: emit_helmet(b, "helmet_red", True))
    build("pfr_plymovent_drop.glb", emit_plymovent)
    build("pfr_tool_rack_board.glb", emit_tool_rack)

    new_scene()
    truck = TruckShell()
    b = Builder("pfr_engine9_livery_kit")
    emit_livery(b, truck)
    b.finish(OUT_GLB / "pfr_engine9_livery_kit.glb", ground=False)

    print(f"\n  {'GLB':32s}{'bytes':>11s}{'tris':>9s}{'mats':>6s}   W x H x D (m)            min Y")
    for n, size, tris, d, lo, mats in REPORT:
        print(f"  {n:32s}{size:>11,}{tris:>9,}{mats:>6d}   {d[0]:.3f} x {d[1]:.3f} x {d[2]:.3f}   {lo:.3f}")
    print(f"  {len(REPORT)} GLBs, {sum(r[1] for r in REPORT):,} bytes, {sum(r[2] for r in REPORT):,} tris")


if __name__ == "__main__":
    try:
        main()
    except Exception:       # Blender otherwise exits 0 on a Python error
        import traceback
        traceback.print_exc()
        sys.stdout.flush()
        sys.exit(1)
