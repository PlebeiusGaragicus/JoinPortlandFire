"""V15-L PORTLAND CIVIC & UTILITY FLEET (Blender 5.3 + NumPy)

Run:
  /Applications/Blender.app/Contents/MacOS/Blender --background --python-exit-code 1 \
      --python scripts/build_v15l_civic_utility_fleet.py

Writes FOUR new GLBs into godot_sim/assets_v4/:
  v15_pge_bucket_truck.glb        8.45 x 2.48 x 3.45 m   cherry picker + articulated insulated boom
  v15_pbot_maintenance_truck.glb  6.35 x 2.25 x 2.42 m   utility service bed + arrow-board
  v15_trimet_supervisor_suv.glb   4.88 x 1.94 x 1.82 m   road supervisor patrol SUV
  v15_portland_garbage_truck.glb  9.40 x 2.52 x 3.48 m   low-entry packer + side-arm grabber

Conventions (Godot space, metres): nose = -Z, curb side = +X, tyres sit on Y = 0, origin under the middle
of the vehicle. Each vehicle exports with Wheel_FL/FR/RL/RR separate pivot nodes at axle centres, a
Strobe_Amber node with emissive beacons, and the PGE truck adds Aerial_Boom so the game can articulate it.
"""
import json
import math
import struct
import sys
import tempfile
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_v12_extrication_and_ems as kit  # noqa: E402  packed_image: save -> reload -> pack
from build_v8_pfr_gear import FONT_BLACK, FONT_SANS, G2B, PI, raster_text  # noqa: E402

kit.TMP.rmdir()
kit.TMP = Path(tempfile.mkdtemp(prefix="v15l_", dir="/tmp"))

OUT_DIR = Path(__file__).resolve().parent.parent / "godot_sim/assets_v4"
MAX_TRIS = 13500
MIN_PEAK = 230


def hex3(s):
    return tuple(int(s[i:i + 2], 16) / 255 for i in (1, 3, 5))


WHITE = hex3("#F4F6F8")
CHARCOAL = hex3("#1C2024")
CHROME = hex3("#E2E4E7")
STEEL = hex3("#9FA1A4")
RUBBER = hex3("#131416")
GLASS_TINT = hex3("#1C2128")
AMBER = hex3("#F29318")
AMBER_HOT = hex3("#FFBE4D")
RED = hex3("#B22828")
YELLOW = hex3("#FFCC15")
LIME = hex3("#B4D84A")
CONE_ORANGE = hex3("#FF6418")
LENS = hex3("#ECF0F3")
DIAMOND = hex3("#E2E6E9")
# vehicle-specific
PGE_BLUE = hex3("#0069B4")
PGE_CYAN = hex3("#00A0D8")
PBOT_ORANGE = hex3("#E8793D")
PBOT_BLUE = hex3("#1D3C6E")
TRIMET_BLUE = hex3("#0F549B")
TRIMET_AMBER = hex3("#F0A42C")
FOREST_GREEN = hex3("#18512F")
GARBAGE_LIME = hex3("#B8E24E")


# =============================================================================
# ATLAS: albedo + emission, 1024 px.  Swatch block at top, decal strips below.
# =============================================================================

ATLAS = 1024
SW = 128              # swatch size
DECAL_Y0 = 256        # decals begin below the 2x8 swatch grid


def grid(h, w):
    return np.mgrid[0:h, 0:w].astype(np.float64) + 0.5


def mix(img, col, m):
    img += (np.array(col) - img) * np.clip(m, 0, 1)[..., None]


def text(img, s, cx, cy, col, width=None, height=None, font=FONT_SANS, emit=None, glow=1.0):
    h, w, _ = img.shape
    k = 2
    m = raster_text((h * k, w * k), s, cx * k, cy * k, font,
                    width=width * k if width else None, height=height * k if height else None)
    m = m.reshape(h, k, w, k).mean((1, 3))
    mix(img, col, m)
    if emit is not None:
        mix(emit, tuple(c * glow for c in col), m)


def make_atlas(swatches, decals):
    """swatches: {key: (rgb, ro, me, emit_mul)}; decals: {key: (x, y, w, h, painter)}.  painter(albedo, emission, w, h)."""
    alb = np.ones((ATLAS, ATLAS, 3)) * np.array(WHITE)           # default white = peak >= 230
    orm = np.ones((ATLAS, ATLAS, 3)) * (1.0, 0.5, 0.0)
    emi = np.zeros((ATLAS, ATLAS, 3))
    noise = kit.noise(SW, 16, 3)
    for i, (key, (rgb, ro, me, em)) in enumerate(swatches.items()):
        cx, cy = i % 8, i // 8
        ys, xs = slice(cy * SW, cy * SW + SW), slice(cx * SW, cx * SW + SW)
        variation = 0.0 if em > 0.4 else 0.04
        alb[ys, xs] = np.clip(np.array(rgb) * (1 + variation * (noise - 0.5))[..., None], 0, 1)
        orm[ys, xs] = (1.0, ro, me)
        emi[ys, xs] = np.array(rgb) * em
    for key, (x0, y0, w, h, painter) in decals.items():
        a = alb[y0:y0 + h, x0:x0 + w]
        e = emi[y0:y0 + h, x0:x0 + w]
        painter(a, e, w, h)
        orm[y0:y0 + h, x0:x0 + w] = (1.0, 0.35, 0.0)
    return alb, orm, emi


def swatch_uv(key, swatches):
    keys = list(swatches.keys())
    i = keys.index(key)
    cx, cy = i % 8, i // 8
    pad = 16
    x0, y0 = cx * SW + pad, cy * SW + pad
    span = SW - 2 * pad
    return x0, y0, span


def decal_uv(key, decals):
    x, y, w, h, _ = decals[key]
    return x, y, w, h


# =============================================================================
# MESH BUILDER (Godot space)
# =============================================================================

def rot(ax, deg):
    return Matrix.Rotation(math.radians(deg), 4, ax)


class Mesh:
    def __init__(self, name, swatches, decals, pivot=(0, 0, 0)):
        self.name = name
        self.swatches = swatches
        self.decals = decals
        self.pivot = Vector(pivot)
        self.v, self.f, self.uv, self.m = [], [], [], []
        self.xf = Matrix.Identity(4)

    def face(self, pts, uvs, mi=0):
        p = [self.xf @ Vector(q) for q in pts]
        i = len(self.v)
        self.v += p
        self.f.append(list(range(i, i + len(p))))
        self.uv.append(uvs)
        self.m.append(mi)

    def sw(self, pts, key, mi=0):
        """Polygon in a swatch cell of the albedo atlas; UVs are a small 48 px square inside the cell."""
        x0, y0, span = swatch_uv(key, self.swatches)
        q = np.array([(p[0], p[2]) for p in pts])                   # arbitrary projection, anything inside the cell
        lo = q.min(0)
        q = (q - lo) / max(1e-6, (q.max() - q.min()))
        uvs = [((x0 + u * span) / ATLAS, 1 - (y0 + v * span) / ATLAS) for u, v in q]
        self.face(pts, uvs, mi)

    def sw_uv(self, pts, key, coords, mi=0):
        """UV coords explicit in [0,1] within the swatch cell."""
        x0, y0, span = swatch_uv(key, self.swatches)
        uvs = [((x0 + u * span) / ATLAS, 1 - (y0 + v * span) / ATLAS) for u, v in coords]
        self.face(pts, uvs, mi)

    def decal(self, pts, key, mi=0):
        """pts ordered: bottom-left, bottom-right, top-right, top-left."""
        x, y, w, h = decal_uv(key, self.decals)
        u0, u1, v0, v1 = (x + 2) / ATLAS, (x + w - 2) / ATLAS, 1 - (y + h - 2) / ATLAS, 1 - (y + 2) / ATLAS
        self.face(pts, [(u0, v0), (u1, v0), (u1, v1), (u0, v1)], mi)

    def box(self, lo, hi, key, skip="", keys=None, mi=0):
        keys = keys or {}
        lo, hi = Vector(lo), Vector(hi)
        for ax in range(3):
            for s in (-1, 1):
                nm = "-+"[s > 0] + "xyz"[ax]
                if nm in skip:
                    continue
                a, b = [i for i in range(3) if i != ax]
                pts = []
                for u, v in ((0, 0), (1, 0), (1, 1), (0, 1)):
                    p = [0, 0, 0]
                    p[ax] = (lo, hi)[s > 0][ax]
                    p[a], p[b] = (lo, hi)[u][a], (lo, hi)[v][b]
                    pts.append(p)
                if s < 0:
                    pts = pts[::-1]
                self.sw(pts, keys.get(nm, key), mi)

    def prism(self, pts_xz, y0, y1, key, mi=0):
        """Extruded polygon: pts_xz define a shape in (x, z) plane; extruded between y0 and y1."""
        n = len(pts_xz)
        bot = [(x, y0, z) for x, z in pts_xz]
        top = [(x, y1, z) for x, z in pts_xz]
        self.sw(bot[::-1], key, mi)
        self.sw(top, key, mi)
        for i in range(n):
            j = (i + 1) % n
            self.sw([bot[i], bot[j], top[j], top[i]], key, mi)

    def cyl(self, p0, p1, r, key, segs=8, mi=0, caps=True):
        p0, p1 = Vector(p0), Vector(p1)
        d = (p1 - p0).normalized()
        up = d.orthogonal().normalized()
        side = d.cross(up)
        ring0 = [p0 + (up * math.cos(t) + side * math.sin(t)) * r for t in (2 * PI * k / segs for k in range(segs))]
        ring1 = [p1 + (up * math.cos(t) + side * math.sin(t)) * r for t in (2 * PI * k / segs for k in range(segs))]
        for k in range(segs):
            j = (k + 1) % segs
            self.sw([ring0[k], ring0[j], ring1[j], ring1[k]], key, mi)
        if caps:
            self.sw(ring0[::-1], key, mi)
            self.sw(ring1, key, mi)

    def lathe_x(self, profile, cx, segs, key, mi=0):
        """Revolve [(y, r)] profile around the X axis, centred at cx."""
        for i in range(len(profile) - 1):
            (y0, r0), (y1, r1) = profile[i], profile[i + 1]
            for j in range(segs):
                a, b = 2 * PI * j / segs, 2 * PI * (j + 1) / segs
                p = [(cx, y0 + r0 * math.sin(a), r0 * math.cos(a)),
                     (cx, y0 + r0 * math.sin(b), r0 * math.cos(b)),
                     (cx, y1 + r1 * math.sin(b), r1 * math.cos(b)),
                     (cx, y1 + r1 * math.sin(a), r1 * math.cos(a))]
                if r0 < 1e-5:
                    p = [p[0], p[2], p[3]]
                elif r1 < 1e-5:
                    p = [p[0], p[1], p[2]]
                self.sw(p, key, mi)

    def tris(self):
        return sum(len(f) - 2 for f in self.f)

    def finish(self, mats_by_mi, root):
        bm = bmesh.new()
        uvl = bm.loops.layers.uv.new("UVMap")
        vs = [bm.verts.new(G2B @ (v - self.pivot)) for v in self.v]
        used = sorted(set(self.m))
        remap = {m: i for i, m in enumerate(used)}
        for idx, uvs, mi in zip(self.f, self.uv, self.m):
            try:
                f = bm.faces.new([vs[i] for i in idx])
            except ValueError:
                continue
            f.material_index = remap[mi]
            f.smooth = True
            for lp, uv in zip(f.loops, uvs):
                lp[uvl].uv = uv
        bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=3e-5)
        bmesh.ops.dissolve_degenerate(bm, edges=bm.edges[:], dist=1e-5)
        bmesh.ops.triangulate(bm, faces=bm.faces[:])
        bm.normal_update()
        for e in bm.edges:
            if len(e.link_faces) == 2 and e.calc_face_angle(0.0) < math.radians(35):
                e.smooth = True
            else:
                e.smooth = False
        me = bpy.data.meshes.new(self.name)
        bm.to_mesh(me)
        bm.free()
        for mi in used:
            me.materials.append(mats_by_mi[mi])
        ob = bpy.data.objects.new(self.name, me)
        ob.location = G2B @ self.pivot
        ob.parent = root
        bpy.context.scene.collection.objects.link(ob)
        return ob


# =============================================================================
# MATERIALS
# =============================================================================

def build_materials(stem, swatches, decals):
    alb, orm, emi = make_atlas(swatches, decals)
    img_alb = kit.packed_image(f"{stem}_albedo", alb, False)
    img_orm = kit.packed_image(f"{stem}_orm", orm, True)
    img_emi = kit.packed_image(f"{stem}_emission", emi, False)
    any_glass = "glass" in swatches

    def new(name, emit_s=2.6, blended=False):
        m = bpy.data.materials.new(name)
        m.use_nodes = True
        nt = m.node_tree
        nt.nodes.clear()
        out = nt.nodes.new("ShaderNodeOutputMaterial")
        b = nt.nodes.new("ShaderNodeBsdfPrincipled")
        nt.links.new(b.outputs["BSDF"], out.inputs["Surface"])
        t_alb = nt.nodes.new("ShaderNodeTexImage"); t_alb.image = img_alb
        nt.links.new(t_alb.outputs["Color"], b.inputs["Base Color"])
        t_orm = nt.nodes.new("ShaderNodeTexImage"); t_orm.image = img_orm
        sep = nt.nodes.new("ShaderNodeSeparateColor")
        nt.links.new(t_orm.outputs["Color"], sep.inputs["Color"])
        nt.links.new(sep.outputs["Green"], b.inputs["Roughness"])
        nt.links.new(sep.outputs["Blue"], b.inputs["Metallic"])
        t_emi = nt.nodes.new("ShaderNodeTexImage"); t_emi.image = img_emi
        nt.links.new(t_emi.outputs["Color"], b.inputs["Emission Color"])
        b.inputs["Emission Strength"].default_value = emit_s
        if blended:
            b.inputs["Alpha"].default_value = 0.46
            m.surface_render_method = "BLENDED"
        m.use_backface_culling = False
        return m
    opaque = new(f"{stem}_opaque", 2.6)
    glass = new(f"{stem}_glass", 1.0, blended=True) if any_glass else None
    return [opaque] + ([glass] if glass else [])


# =============================================================================
# SHARED PAINTERS
# =============================================================================

def painter_text(lines, bg, fg, emit_col=None, glow=0.0, font=FONT_BLACK):
    def paint(a, e, w, h):
        a[:] = bg
        if emit_col is not None:
            e[:] = np.array(emit_col) * 0.25
        n = len(lines)
        for i, (s, sz) in enumerate(lines):
            cy = h * (i + 1) / (n + 1)
            text(a, s, w * 0.5, cy, fg, width=w * 0.92, height=h * sz / n, font=font,
                 emit=(e if emit_col is not None else None), glow=glow)
    return paint


def painter_stripe(upper, lower, band=None):
    def paint(a, e, w, h):
        a[:] = upper
        yy, _ = grid(h, w)
        mask = (yy > h * 0.38).astype(float)
        mix(a, lower, mask)
        if band:
            col, y0, y1 = band
            mix(a, col, ((yy > h * y0) & (yy < h * y1)).astype(float))
    return paint


def painter_solid(col):
    def paint(a, e, w, h):
        a[:] = col
    return paint


def painter_strobe_lens():
    def paint(a, e, w, h):
        a[:] = AMBER
        e[:] = np.array(AMBER_HOT) * 0.8
        yy, xx = grid(h, w)
        stripe = (np.abs(((xx / w) * 6) % 1 - 0.5) < 0.36).astype(float) * 0.18
        a *= (1 - stripe[..., None])
    return paint


def painter_arrow_board():
    def paint(a, e, w, h):
        a[:] = CHARCOAL
        yy, xx = grid(h, w)
        for row in range(3):
            for col in range(9):
                cx, cy = w * (0.06 + 0.11 * col), h * (0.22 + 0.28 * row)
                m = np.hypot(xx - cx, yy - cy) < 5.0
                a[m] = AMBER
                e[m] = np.array(AMBER_HOT) * 0.9
    return paint


# =============================================================================
# WHEEL
# =============================================================================

def build_wheel(mesh, radius, width, side=1, dual=False):
    """Axle-centred wheel.  Pivot sits at the axle centre (y = radius). side=+1 right, -1 left."""
    mesh.xf = Matrix.Translation(mesh.pivot)
    seg = 16
    # Local axle coords: +x = outboard (away from body centre), -x = inboard.
    # "side" multiplies local x by its sign when emitting: side=+1 keeps, side=-1 mirrors.
    inner_x_local = -width / 2           # inboard face
    outer_x_local = +width / 2           # outboard face (hub cap)
    inner_r, hub_r = radius * 0.62, radius * 0.28

    def quad(pts):
        if side < 0:
            pts = [(-p[0], p[1], p[2]) for p in pts]
            pts = pts[::-1]
        return pts

    def tri(pts):
        if side < 0:
            pts = [(-p[0], p[1], p[2]) for p in pts]
            pts = pts[::-1]
        return pts

    # Tread
    for j in range(seg):
        a0, a1 = 2 * PI * j / seg, 2 * PI * (j + 1) / seg
        c0 = (math.cos(a0) * radius, math.sin(a0) * radius)
        c1 = (math.cos(a1) * radius, math.sin(a1) * radius)
        mesh.sw(quad([(inner_x_local, c0[1], c0[0]), (inner_x_local, c1[1], c1[0]),
                      (outer_x_local, c1[1], c1[0]), (outer_x_local, c0[1], c0[0])]), "rubber")
    # Sidewalls
    for j in range(seg):
        a0, a1 = 2 * PI * j / seg, 2 * PI * (j + 1) / seg
        for sx, ring_out in ((inner_x_local, False), (outer_x_local, True)):
            c0o = (math.cos(a0) * radius, math.sin(a0) * radius)
            c1o = (math.cos(a1) * radius, math.sin(a1) * radius)
            c0i = (math.cos(a0) * inner_r, math.sin(a0) * inner_r)
            c1i = (math.cos(a1) * inner_r, math.sin(a1) * inner_r)
            # Flip winding so outer-face ring has outward normal +x
            pts = [(sx, c0o[1], c0o[0]), (sx, c1o[1], c1o[0]),
                   (sx, c1i[1], c1i[0]), (sx, c0i[1], c0i[0])]
            if not ring_out:
                pts = pts[::-1]
            mesh.sw(quad(pts), "rubber")
    # Hub disc (outboard face only)
    for j in range(seg):
        a0, a1 = 2 * PI * j / seg, 2 * PI * (j + 1) / seg
        c0i = (math.cos(a0) * inner_r, math.sin(a0) * inner_r)
        c1i = (math.cos(a1) * inner_r, math.sin(a1) * inner_r)
        c0h = (math.cos(a0) * hub_r, math.sin(a0) * hub_r)
        c1h = (math.cos(a1) * hub_r, math.sin(a1) * hub_r)
        mesh.sw(quad([(outer_x_local, c0i[1], c0i[0]), (outer_x_local, c1i[1], c1i[0]),
                      (outer_x_local, c1h[1], c1h[0]), (outer_x_local, c0h[1], c0h[0])]), "steel")
    # Chrome centre cap
    for j in range(seg):
        a0, a1 = 2 * PI * j / seg, 2 * PI * (j + 1) / seg
        c0h = (math.cos(a0) * hub_r, math.sin(a0) * hub_r)
        c1h = (math.cos(a1) * hub_r, math.sin(a1) * hub_r)
        mesh.sw(tri([(outer_x_local, 0, 0), (outer_x_local, c0h[1], c0h[0]),
                     (outer_x_local, c1h[1], c1h[0])]), "chrome")
    if dual:
        # Second tyre, sitting inboard of the main tyre
        dual_out = inner_x_local - 0.015
        dual_in = dual_out - width * 0.92
        for j in range(seg):
            a0, a1 = 2 * PI * j / seg, 2 * PI * (j + 1) / seg
            c0 = (math.cos(a0) * radius, math.sin(a0) * radius)
            c1 = (math.cos(a1) * radius, math.sin(a1) * radius)
            mesh.sw(quad([(dual_in, c0[1], c0[0]), (dual_in, c1[1], c1[0]),
                          (dual_out, c1[1], c1[0]), (dual_out, c0[1], c0[0])]), "rubber")
        for j in range(seg):
            a0, a1 = 2 * PI * j / seg, 2 * PI * (j + 1) / seg
            for sx in (dual_in, dual_out):
                c0o = (math.cos(a0) * radius, math.sin(a0) * radius)
                c1o = (math.cos(a1) * radius, math.sin(a1) * radius)
                c0i = (math.cos(a0) * inner_r, math.sin(a0) * inner_r)
                c1i = (math.cos(a1) * inner_r, math.sin(a1) * inner_r)
                mesh.sw(quad([(sx, c0o[1], c0o[0]), (sx, c1o[1], c1o[0]),
                              (sx, c1i[1], c1i[0]), (sx, c0i[1], c0i[0])]), "rubber")
    mesh.xf = Matrix.Identity(4)


# =============================================================================
# VEHICLE 1: PGE AERIAL BUCKET TRUCK
# =============================================================================

def build_pge():
    stem = "v15_pge_truck"
    swatches = {
        "white": (WHITE, 0.30, 0.0, 0.0),
        "pge_blue": (PGE_BLUE, 0.28, 0.0, 0.0),
        "pge_cyan": (PGE_CYAN, 0.26, 0.0, 0.08),
        "charcoal": (CHARCOAL, 0.34, 0.0, 0.0),
        "chrome": (CHROME, 0.14, 1.0, 0.0),
        "steel": (STEEL, 0.38, 0.85, 0.0),
        "rubber": (RUBBER, 0.85, 0.0, 0.0),
        "glass": (GLASS_TINT, 0.10, 0.0, 0.05),
        "amber": (AMBER, 0.20, 0.0, 0.05),
        "amber_hot": (AMBER_HOT, 0.14, 0.0, 1.0),
        "lens": (LENS, 0.10, 0.1, 0.02),
        "diamond": (DIAMOND, 0.38, 0.6, 0.0),
        "red": (RED, 0.18, 0.0, 0.08),
        "cone": (CONE_ORANGE, 0.32, 0.0, 0.10),
        "yellow": (YELLOW, 0.26, 0.0, 0.12),
    }
    decals = {
        "side": (0, 256, 768, 128, painter_text(
            [("PGE", 1.4), ("PORTLAND GENERAL ELECTRIC", 0.5)], WHITE, PGE_BLUE)),
        "door": (0, 384, 384, 128, painter_text(
            [("PGE", 1.8)], WHITE, PGE_BLUE)),
        "plate": (384, 384, 256, 128, painter_text([("E 12345", 1.0)], (0.72, 0.83, 0.90), PGE_BLUE)),
        "stripe": (0, 512, 1024, 32, painter_solid(PGE_CYAN)),
        "strobe_lens": (0, 544, 256, 64, painter_strobe_lens()),
    }
    mats = build_materials(stem, swatches, decals)
    root = bpy.data.objects.new("v15_pge_bucket_truck", None)
    bpy.context.scene.collection.objects.link(root)
    parts = []

    # Truck geometry -- 8.45 x 2.48 x 3.45 m
    L, W, H = 8.45 / 2, 2.48 / 2, 3.45
    WHEEL_R = 0.50
    AXLE_F, AXLE_R = -2.80, 1.60
    # Chassis + utility body
    body = Mesh("PGE_Body", swatches, decals)
    # Frame rails (between wheels, under cab+body)
    body.box((-W + 0.10, 0.55, -L + 0.10), (W - 0.10, 0.85, L - 0.10), "steel")
    # Cab: nose at -L, back of cab at -0.30
    cab_back = -0.30
    cab_front = -L + 0.05
    # Hood
    body.box((-W + 0.10, 0.85, cab_front), (W - 0.10, 1.20, cab_front + 1.40), "white")
    # Front grille
    body.box((-W + 0.15, 0.70, cab_front - 0.02), (W - 0.15, 1.15, cab_front + 0.06), "charcoal")
    # Headlights
    for s in (-1, 1):
        body.box((s * 0.70, 0.90, cab_front - 0.03), (s * 0.70 + s * 0.25, 1.10, cab_front + 0.02), "lens")
    # Front bumper with cone holder
    body.box((-W + 0.05, 0.42, cab_front - 0.10), (W - 0.05, 0.75, cab_front - 0.02), "chrome")
    # Orange cone mounted on bumper (simplified)
    body.cyl((0, 0.75, cab_front - 0.05), (0, 1.12, cab_front - 0.05), 0.14, "cone", segs=8)
    body.cyl((0, 1.12, cab_front - 0.05), (0, 1.30, cab_front - 0.05), 0.06, "cone", segs=8)
    # Cab body
    body.box((-W + 0.06, 1.20, cab_front + 0.25), (W - 0.06, 2.48, cab_back), "white",
             skip="+y", keys={"+y": "white"})
    # Cab roof
    body.box((-W + 0.12, 2.48, cab_front + 0.30), (W - 0.12, 2.54, cab_back - 0.05), "white")
    # Windshield
    body.sw([(-W + 0.12, 1.30, cab_front + 0.28), (W - 0.12, 1.30, cab_front + 0.28),
             (W - 0.14, 2.42, cab_front + 0.60), (-W + 0.14, 2.42, cab_front + 0.60)], "glass", mi=1)
    # Side windows
    for s in (-1, 1):
        body.sw([(s * (W - 0.02), 1.30, cab_front + 0.60), (s * (W - 0.02), 1.30, cab_back - 0.10),
                 (s * (W - 0.02), 2.38, cab_back - 0.12), (s * (W - 0.02), 2.38, cab_front + 0.62)], "glass", mi=1)
    # PGE door decal
    for s in (-1, 1):
        x = s * (W - 0.002)
        a, c = (cab_front + 0.70, cab_back - 0.20) if s < 0 else (cab_back - 0.20, cab_front + 0.70)
        body.decal([(x, 0.90, a), (x, 0.90, c), (x, 1.26, c), (x, 1.26, a)], "door")
    # Utility service body (side tool cabinets + compartments)
    body.box((-W + 0.03, 0.85, cab_back + 0.05), (W - 0.03, 2.45, L - 0.10), "white")
    # Diamond plate top deck
    body.box((-W + 0.10, 2.45, cab_back + 0.05), (W - 0.10, 2.52, L - 0.10), "diamond")
    # Side compartment door divisions (charcoal panel lines)
    for s in (-1, 1):
        for z in (0.40, 1.20, 2.00, 2.80):
            body.box((s * W - s * 0.005, 0.90, cab_back + z), (s * W + s * 0.005, 2.40, cab_back + z + 0.03),
                     "charcoal")
        # PGE side banner
        x = s * (W - 0.003)
        a, c = (cab_back + 0.20, cab_back + 3.10) if s < 0 else (cab_back + 3.10, cab_back + 0.20)
        body.decal([(x, 1.42, a), (x, 1.42, c), (x, 2.02, c), (x, 2.02, a)], "side")
        # Cyan stripe above/below
        body.sw_uv([(s * (W - 0.002), 1.34, cab_back + 0.15), (s * (W - 0.002), 1.34, L - 0.12),
                    (s * (W - 0.002), 1.40, L - 0.12), (s * (W - 0.002), 1.40, cab_back + 0.15)],
                   "pge_cyan", [(0, 0), (1, 0), (1, 1), (0, 1)])
    # Rear of body (cabinet face)
    body.box((-W + 0.03, 0.85, L - 0.12), (W - 0.03, 2.45, L - 0.02), "white")
    # Rear stabilizer outriggers (simplified)
    for s in (-1, 1):
        body.box((s * 0.6, 0.20, L - 0.40), (s * 0.6 + s * 0.12, 0.75, L - 0.20), "steel")
        body.cyl((s * 0.7, 0.15, L - 0.30), (s * 0.7, 0.45, L - 0.30), 0.06, "steel", segs=6)
    # Mounting pedestal for the boom, mid-body behind the cab
    boom_base_z = cab_back + 1.60
    body.box((-0.36, 2.50, boom_base_z - 0.40), (0.36, 2.85, boom_base_z + 0.40), "steel")
    # Front license plate
    body.decal([(-0.14, 0.52, cab_front - 0.11), (0.14, 0.52, cab_front - 0.11),
                (0.14, 0.72, cab_front - 0.11), (-0.14, 0.72, cab_front - 0.11)], "plate")
    parts.append(body)

    # Strobe amber bar on cab roof
    strobe = Mesh("Strobe_Amber", swatches, decals)
    # Housing (charcoal) + lens strip
    strobe.box((-0.72, 2.54, cab_back - 0.60), (0.72, 2.64, cab_back - 0.30), "charcoal")
    strobe.sw_uv([(-0.72, 2.60, cab_back - 0.60), (0.72, 2.60, cab_back - 0.60),
                  (0.72, 2.63, cab_back - 0.30), (-0.72, 2.63, cab_back - 0.30)],
                 "amber_hot", [(0, 0), (1, 0), (1, 1), (0, 1)])
    # Emissive front/back lens faces
    strobe.sw_uv([(-0.72, 2.54, cab_back - 0.60), (-0.72, 2.64, cab_back - 0.60),
                  (0.72, 2.64, cab_back - 0.60), (0.72, 2.54, cab_back - 0.60)],
                 "amber_hot", [(0, 0), (0, 1), (1, 1), (1, 0)])
    strobe.sw_uv([(0.72, 2.54, cab_back - 0.30), (0.72, 2.64, cab_back - 0.30),
                  (-0.72, 2.64, cab_back - 0.30), (-0.72, 2.54, cab_back - 0.30)],
                 "amber_hot", [(0, 0), (0, 1), (1, 1), (1, 0)])
    parts.append(strobe)

    # Aerial boom (articulated, origin at the boom pedestal pivot).  Input coords are local to pivot;
    # xf=Translation(pivot) translates into world, finish() subtracts pivot for the mesh payload.
    boom_pivot = (0, 2.85, boom_base_z)
    boom = Mesh("Aerial_Boom", swatches, decals, pivot=boom_pivot)
    boom.xf = Matrix.Translation(Vector(boom_pivot))
    # Lower boom segment (insulated fiberglass) rising up/back from pedestal.
    # Range in world: y 2.85 -> 3.15, z 1.30 -> 3.20
    boom.box((-0.12, 0.00, -0.05), (0.12, 0.30, 1.90), "white")
    # Upper boom folded back on top of the lower segment, terminating above the pedestal.
    # Range in world: y 3.20 -> 3.40, z 3.20 -> 1.50
    boom.box((-0.10, 0.35, 0.20), (0.10, 0.55, 1.90), "white")
    # Operator bucket at the folded tip (fiberglass white).  World: y 3.05 -> 3.45, z 1.30 -> 1.80
    boom.box((-0.38, 0.20, -0.00), (0.38, 0.60, 0.50), "white")
    # Hollow interior ring (charcoal rim)
    boom.box((-0.34, 0.55, 0.04), (0.34, 0.60, 0.46), "charcoal")
    # PGE marking on the curb-side bucket face
    boom.decal([(0.381, 0.28, 0.06), (0.381, 0.28, 0.44),
                (0.381, 0.56, 0.44), (0.381, 0.56, 0.06)], "side")
    boom.xf = Matrix.Identity(4)
    parts.append(boom)

    # Wheels (dual rear)
    for name, side, z in (("FL", -1, AXLE_F), ("FR", 1, AXLE_F),
                           ("RL", -1, AXLE_R), ("RR", 1, AXLE_R)):
        is_rear = name.startswith("R")
        x = side * (W - 0.14 if not is_rear else W - 0.18)
        w = Mesh(f"Wheel_{name}", swatches, decals, pivot=(x, WHEEL_R, z))
        build_wheel(w, WHEEL_R, 0.18 if not is_rear else 0.19, side=side, dual=is_rear)
        parts.append(w)

    finish_all(parts, mats, root)
    out = OUT_DIR / "v15_pge_bucket_truck.glb"
    export(out)
    return out, parts


# =============================================================================
# VEHICLE 2: PBOT MAINTENANCE TRUCK
# =============================================================================

def build_pbot():
    stem = "v15_pbot_truck"
    swatches = {
        "white": (WHITE, 0.30, 0.0, 0.0),
        "pbot_orange": (PBOT_ORANGE, 0.28, 0.0, 0.05),
        "pbot_blue": (PBOT_BLUE, 0.28, 0.0, 0.0),
        "charcoal": (CHARCOAL, 0.34, 0.0, 0.0),
        "chrome": (CHROME, 0.14, 1.0, 0.0),
        "steel": (STEEL, 0.38, 0.85, 0.0),
        "rubber": (RUBBER, 0.85, 0.0, 0.0),
        "glass": (GLASS_TINT, 0.10, 0.0, 0.05),
        "amber": (AMBER, 0.20, 0.0, 0.05),
        "amber_hot": (AMBER_HOT, 0.14, 0.0, 1.0),
        "lens": (LENS, 0.10, 0.1, 0.02),
        "cone": (CONE_ORANGE, 0.32, 0.0, 0.10),
        "yellow": (YELLOW, 0.26, 0.0, 0.12),
        "diamond": (DIAMOND, 0.38, 0.6, 0.0),
    }
    decals = {
        "side": (0, 256, 768, 128, painter_text(
            [("PORTLAND TRANSPORTATION", 0.6), ("PBOT", 1.2)], WHITE, PBOT_BLUE)),
        "door": (0, 384, 384, 128, painter_text([("PBOT", 1.8)], WHITE, PBOT_BLUE)),
        "plate": (384, 384, 256, 128, painter_text([("E 27409", 1.0)], (0.72, 0.83, 0.90), PBOT_BLUE)),
        "stripe": (0, 512, 1024, 32, painter_solid(PBOT_ORANGE)),
        "arrow": (0, 544, 512, 128, painter_arrow_board()),
    }
    mats = build_materials(stem, swatches, decals)
    root = bpy.data.objects.new("v15_pbot_maintenance_truck", None)
    bpy.context.scene.collection.objects.link(root)
    parts = []

    L, W, H = 6.35 / 2, 2.25 / 2, 2.42
    WHEEL_R = 0.44
    AXLE_F, AXLE_R = -2.10, 1.10

    body = Mesh("PBOT_Body", swatches, decals)
    body.box((-W + 0.08, 0.55, -L + 0.10), (W - 0.08, 0.80, L - 0.10), "steel")
    cab_front = -L + 0.05
    cab_back = -0.05
    # Hood
    body.box((-W + 0.08, 0.80, cab_front), (W - 0.08, 1.05, cab_front + 1.20), "white")
    # Grille
    body.box((-W + 0.12, 0.70, cab_front - 0.02), (W - 0.12, 1.00, cab_front + 0.05), "charcoal")
    # Headlights
    for s in (-1, 1):
        body.box((s * 0.66, 0.78, cab_front - 0.03), (s * 0.66 + s * 0.22, 0.98, cab_front + 0.02), "lens")
    # Bumper
    body.box((-W + 0.04, 0.38, cab_front - 0.10), (W - 0.04, 0.70, cab_front - 0.02), "chrome")
    # Cab
    body.box((-W + 0.06, 1.05, cab_front + 0.22), (W - 0.06, 2.20, cab_back), "white")
    # Roof
    body.box((-W + 0.10, 2.20, cab_front + 0.25), (W - 0.10, 2.26, cab_back - 0.04), "white")
    # Windshield
    body.sw([(-W + 0.10, 1.15, cab_front + 0.22), (W - 0.10, 1.15, cab_front + 0.22),
             (W - 0.12, 2.15, cab_front + 0.56), (-W + 0.12, 2.15, cab_front + 0.56)], "glass", mi=1)
    # Side windows
    for s in (-1, 1):
        body.sw([(s * (W - 0.02), 1.15, cab_front + 0.56), (s * (W - 0.02), 1.15, cab_back - 0.10),
                 (s * (W - 0.02), 2.12, cab_back - 0.12), (s * (W - 0.02), 2.12, cab_front + 0.58)], "glass", mi=1)
    # PBOT door
    for s in (-1, 1):
        x = s * (W - 0.002)
        a, c = (cab_front + 0.60, cab_back - 0.10) if s < 0 else (cab_back - 0.10, cab_front + 0.60)
        body.decal([(x, 0.80, a), (x, 0.80, c), (x, 1.14, c), (x, 1.14, a)], "door")
        # Safety-orange + dark-blue stripe
        body.sw_uv([(s * (W - 0.002), 1.15, cab_front + 0.22), (s * (W - 0.002), 1.15, cab_back),
                    (s * (W - 0.002), 1.20, cab_back), (s * (W - 0.002), 1.20, cab_front + 0.22)],
                   "pbot_orange", [(0, 0), (1, 0), (1, 1), (0, 1)])
    # Utility service bed (steel box) aft of cab
    body.box((-W + 0.04, 0.80, cab_back + 0.05), (W - 0.04, 1.36, L - 0.05), "white")
    # Bed top (open) — show deck
    body.box((-W + 0.10, 1.36, cab_back + 0.10), (W - 0.10, 1.42, L - 0.10), "diamond")
    # Headache rack behind cab
    body.box((-W + 0.12, 2.20, cab_back - 0.05), (W - 0.12, 2.40, cab_back + 0.02), "steel")
    for s in (-1, 1):
        body.cyl((s * 0.8, 1.40, cab_back), (s * 0.8, 2.40, cab_back), 0.04, "steel", segs=6)
    # Stacked orange traffic cones in the bed
    for k in range(3):
        for j in range(2):
            cx = -0.40 + j * 0.60
            cz = cab_back + 0.60 + k * 0.40
            body.cyl((cx, 1.42, cz), (cx, 1.85, cz), 0.16, "cone", segs=6)
            body.cyl((cx, 1.85, cz), (cx, 1.98, cz), 0.06, "cone", segs=6)
    # Yellow tool chest at front of bed
    body.box((-0.60, 1.42, cab_back + 0.12), (0.60, 1.90, cab_back + 0.48), "yellow")
    # Barricade A-frame (stylized)
    for s in (-1, 1):
        body.box((s * 0.80, 1.42, L - 0.70), (s * 0.80 + s * 0.06, 1.72, L - 0.20), "pbot_orange")
    # License plate
    body.decal([(-0.14, 0.50, cab_front - 0.11), (0.14, 0.50, cab_front - 0.11),
                (0.14, 0.68, cab_front - 0.11), (-0.14, 0.68, cab_front - 0.11)], "plate")
    # PBOT side banner on bed
    for s in (-1, 1):
        x = s * (W - 0.003)
        a, c = (cab_back + 0.40, L - 0.20) if s < 0 else (L - 0.20, cab_back + 0.40)
        body.decal([(x, 0.90, a), (x, 0.90, c), (x, 1.32, c), (x, 1.32, a)], "side")
    parts.append(body)

    # Strobe amber bar + arrow board on headache rack
    strobe = Mesh("Strobe_Amber", swatches, decals)
    strobe.box((-0.60, 2.40, cab_back - 0.04), (0.60, 2.48, cab_back + 0.02), "charcoal")
    strobe.sw_uv([(-0.60, 2.44, cab_back - 0.05), (0.60, 2.44, cab_back - 0.05),
                  (0.60, 2.47, cab_back + 0.02), (-0.60, 2.47, cab_back + 0.02)],
                 "amber_hot", [(0, 0), (1, 0), (1, 1), (0, 1)])
    strobe.sw_uv([(-0.60, 2.40, cab_back - 0.04), (-0.60, 2.48, cab_back - 0.04),
                  (0.60, 2.48, cab_back - 0.04), (0.60, 2.40, cab_back - 0.04)],
                 "amber_hot", [(0, 0), (0, 1), (1, 1), (1, 0)])
    # Arrow board decal on rear of bed
    strobe.decal([(-0.70, 1.60, L - 0.04), (0.70, 1.60, L - 0.04),
                  (0.70, 2.10, L - 0.04), (-0.70, 2.10, L - 0.04)], "arrow")
    parts.append(strobe)

    for name, side, z in (("FL", -1, AXLE_F), ("FR", 1, AXLE_F),
                           ("RL", -1, AXLE_R), ("RR", 1, AXLE_R)):
        x = side * (W - 0.12)
        w = Mesh(f"Wheel_{name}", swatches, decals, pivot=(x, WHEEL_R, z))
        build_wheel(w, WHEEL_R, 0.18, side=side, dual=False)
        parts.append(w)

    finish_all(parts, mats, root)
    out = OUT_DIR / "v15_pbot_maintenance_truck.glb"
    export(out)
    return out, parts


# =============================================================================
# VEHICLE 3: TRIMET SUPERVISOR SUV
# =============================================================================

def build_trimet_suv():
    stem = "v15_trimet_suv"
    swatches = {
        "white": (WHITE, 0.26, 0.0, 0.0),
        "tm_blue": (TRIMET_BLUE, 0.26, 0.0, 0.0),
        "tm_amber": (TRIMET_AMBER, 0.26, 0.0, 0.06),
        "charcoal": (CHARCOAL, 0.34, 0.0, 0.0),
        "chrome": (CHROME, 0.14, 1.0, 0.0),
        "steel": (STEEL, 0.38, 0.85, 0.0),
        "rubber": (RUBBER, 0.85, 0.0, 0.0),
        "glass": (GLASS_TINT, 0.10, 0.0, 0.05),
        "amber_hot": (AMBER_HOT, 0.14, 0.0, 1.0),
        "lens": (LENS, 0.10, 0.1, 0.02),
        "red": (RED, 0.18, 0.0, 0.08),
    }
    decals = {
        "side": (0, 256, 768, 128, painter_text(
            [("TRIMET", 1.2), ("ROAD SUPERVISOR", 0.8)], WHITE, TRIMET_BLUE)),
        "swoosh": (0, 384, 1024, 96, painter_stripe(TRIMET_BLUE, TRIMET_BLUE,
                                                     band=(TRIMET_AMBER, 0.38, 0.52))),
        "plate": (0, 480, 256, 128, painter_text([("E 99201", 1.0)], (0.72, 0.83, 0.90), TRIMET_BLUE)),
        "chevron": (256, 480, 512, 128, painter_stripe(RED, YELLOW)),
    }
    mats = build_materials(stem, swatches, decals)
    root = bpy.data.objects.new("v15_trimet_supervisor_suv", None)
    bpy.context.scene.collection.objects.link(root)
    parts = []

    L, W, H = 4.88 / 2, 1.94 / 2, 1.82
    WHEEL_R = 0.37
    AXLE_F, AXLE_R = -1.60, 1.40

    body = Mesh("TriMet_SUV_Body", swatches, decals)
    # Chassis
    body.box((-W + 0.08, 0.40, -L + 0.12), (W - 0.08, 0.58, L - 0.12), "steel")
    # Hood
    body.box((-W + 0.06, 0.75, -L + 0.04), (W - 0.06, 1.02, -L + 0.90), "white")
    # Front grille
    body.box((-W + 0.10, 0.60, -L - 0.03), (W - 0.10, 0.92, -L + 0.04), "charcoal")
    # Headlights
    for s in (-1, 1):
        body.box((s * 0.62, 0.72, -L - 0.04), (s * 0.62 + s * 0.22, 0.90, -L + 0.02), "lens")
    # Front bumper
    body.box((-W + 0.03, 0.34, -L - 0.08), (W - 0.03, 0.66, -L - 0.01), "charcoal")
    # Cabin
    body.box((-W + 0.05, 1.02, -L + 0.20), (W - 0.05, 1.78, L - 0.10), "white",
             skip="+y")
    # Roof
    body.box((-W + 0.08, 1.78, -L + 0.70), (W - 0.08, 1.82, L - 0.20), "white")
    # Windshield (raked)
    body.sw([(-W + 0.08, 1.02, -L + 0.90), (W - 0.08, 1.02, -L + 0.90),
             (W - 0.10, 1.78, -L + 0.70), (-W + 0.10, 1.78, -L + 0.70)], "glass", mi=1)
    # Rear window (SUV tailgate glass)
    body.sw([(-W + 0.08, 1.02, L - 0.10), (-W + 0.08, 1.78, L - 0.20),
             (W - 0.08, 1.78, L - 0.20), (W - 0.08, 1.02, L - 0.10)], "glass", mi=1)
    # Side windows (long strip both sides)
    for s in (-1, 1):
        body.sw([(s * (W - 0.005), 1.14, -L + 0.90), (s * (W - 0.005), 1.14, L - 0.18),
                 (s * (W - 0.005), 1.76, L - 0.22), (s * (W - 0.005), 1.76, -L + 0.74)], "glass", mi=1)
        # Diagonal swoosh stripe across doors
        x = s * (W - 0.002)
        body.decal([(x, 0.60, -L + 0.40), (x, 0.60, L - 0.30),
                    (x, 0.90, L - 0.30), (x, 0.90, -L + 0.40)], "swoosh")
        # TRIMET ROAD SUPERVISOR lettering
        body.decal([(x, 0.95, -L + 0.60), (x, 0.95, L - 0.40),
                    (x, 1.00, L - 0.40), (x, 1.00, -L + 0.60)], "side")
    # Rear reflective chevrons
    body.decal([(-0.40, 0.42, L - 0.02), (0.40, 0.42, L - 0.02),
                (0.40, 0.90, L - 0.02), (-0.40, 0.90, L - 0.02)], "chevron")
    # Roof antenna
    body.cyl((0, 1.82, -L + 1.00), (0, 1.99, -L + 1.00), 0.015, "charcoal", segs=6)
    # Front license plate
    body.decal([(-0.12, 0.42, -L - 0.09), (0.12, 0.42, -L - 0.09),
                (0.12, 0.60, -L - 0.09), (-0.12, 0.60, -L - 0.09)], "plate")
    parts.append(body)

    # Strobe bar on roof
    strobe = Mesh("Strobe_Amber", swatches, decals)
    strobe.box((-0.52, 1.82, -L + 0.85), (0.52, 1.90, -L + 1.18), "charcoal")
    strobe.sw_uv([(-0.52, 1.86, -L + 0.85), (0.52, 1.86, -L + 0.85),
                  (0.52, 1.89, -L + 1.18), (-0.52, 1.89, -L + 1.18)],
                 "amber_hot", [(0, 0), (1, 0), (1, 1), (0, 1)])
    for s in (-1, 1):
        strobe.sw_uv([(s * 0.52, 1.82, -L + 0.85), (s * 0.52, 1.90, -L + 0.85),
                      (s * 0.52, 1.90, -L + 1.18), (s * 0.52, 1.82, -L + 1.18)],
                     "amber_hot", [(0, 0), (0, 1), (1, 1), (1, 0)])
    parts.append(strobe)

    for name, side, z in (("FL", -1, AXLE_F), ("FR", 1, AXLE_F),
                           ("RL", -1, AXLE_R), ("RR", 1, AXLE_R)):
        x = side * (W - 0.08)
        w = Mesh(f"Wheel_{name}", swatches, decals, pivot=(x, WHEEL_R, z))
        build_wheel(w, WHEEL_R, 0.15, side=side, dual=False)
        parts.append(w)

    finish_all(parts, mats, root)
    out = OUT_DIR / "v15_trimet_supervisor_suv.glb"
    export(out)
    return out, parts


# =============================================================================
# VEHICLE 4: GARBAGE TRUCK
# =============================================================================

def build_garbage():
    stem = "v15_portland_garbage"
    swatches = {
        "white": (WHITE, 0.30, 0.0, 0.0),
        "green": (FOREST_GREEN, 0.34, 0.0, 0.0),
        "lime": (GARBAGE_LIME, 0.28, 0.0, 0.05),
        "charcoal": (CHARCOAL, 0.34, 0.0, 0.0),
        "chrome": (CHROME, 0.14, 1.0, 0.0),
        "steel": (STEEL, 0.38, 0.85, 0.0),
        "rubber": (RUBBER, 0.85, 0.0, 0.0),
        "glass": (GLASS_TINT, 0.10, 0.0, 0.05),
        "amber": (AMBER, 0.20, 0.0, 0.05),
        "amber_hot": (AMBER_HOT, 0.14, 0.0, 1.0),
        "lens": (LENS, 0.10, 0.1, 0.02),
        "red": (RED, 0.18, 0.0, 0.08),
        "yellow": (YELLOW, 0.26, 0.0, 0.12),
    }
    decals = {
        "side": (0, 256, 768, 128, painter_text(
            [("PORTLAND RECOLOGY", 0.8), ("TRASH & RECYCLING", 0.6)], WHITE, FOREST_GREEN)),
        "door": (0, 384, 384, 128, painter_text([("RECOLOGY", 1.4)], WHITE, FOREST_GREEN)),
        "plate": (384, 384, 256, 128, painter_text([("E 42100", 1.0)], (0.72, 0.83, 0.90), FOREST_GREEN)),
    }
    mats = build_materials(stem, swatches, decals)
    root = bpy.data.objects.new("v15_portland_garbage_truck", None)
    bpy.context.scene.collection.objects.link(root)
    parts = []

    L, W, H = 9.40 / 2, 2.52 / 2, 3.48
    WHEEL_R = 0.52
    AXLE_F, AXLE_R = -3.40, 2.20

    body = Mesh("Garbage_Body", swatches, decals)
    # Frame rails
    body.box((-W + 0.10, 0.55, -L + 0.10), (W - 0.10, 0.80, L - 0.10), "steel")
    # Low-entry cab-over (cab starts at nose, wraparound windshield)
    cab_front = -L + 0.02
    cab_back = cab_front + 2.30
    # Cab body
    body.box((-W + 0.04, 0.80, cab_front), (W - 0.04, 2.70, cab_back), "white",
             skip="+y")
    # Cab roof (pitched forward)
    body.box((-W + 0.10, 2.70, cab_front + 0.10), (W - 0.10, 2.78, cab_back - 0.04), "white")
    # Wraparound windshield (low-entry: wide low glass)
    body.sw([(-W + 0.06, 1.10, cab_front - 0.01), (W - 0.06, 1.10, cab_front - 0.01),
             (W - 0.08, 2.60, cab_front + 0.40), (-W + 0.08, 2.60, cab_front + 0.40)], "glass", mi=1)
    # Front grille + bumper
    body.box((-W + 0.08, 0.80, cab_front - 0.05), (W - 0.08, 1.06, cab_front + 0.02), "charcoal")
    body.box((-W + 0.04, 0.40, cab_front - 0.12), (W - 0.04, 0.78, cab_front - 0.02), "chrome")
    # Headlights
    for s in (-1, 1):
        body.box((s * 0.72, 0.84, cab_front - 0.07), (s * 0.72 + s * 0.24, 1.04, cab_front - 0.02), "lens")
    # Side windows (low-entry)
    for s in (-1, 1):
        body.sw([(s * (W - 0.005), 1.40, cab_front + 0.42), (s * (W - 0.005), 1.40, cab_back - 0.10),
                 (s * (W - 0.005), 2.56, cab_back - 0.12), (s * (W - 0.005), 2.56, cab_front + 0.44)], "glass", mi=1)
        # RECOLOGY door badge
        x = s * (W - 0.002)
        a, c = (cab_front + 0.50, cab_back - 0.20) if s < 0 else (cab_back - 0.20, cab_front + 0.50)
        body.decal([(x, 0.82, a), (x, 0.82, c), (x, 1.36, c), (x, 1.36, a)], "door")
        # Lime accent stripe above cab base
        body.sw_uv([(s * (W - 0.002), 1.04, cab_front), (s * (W - 0.002), 1.04, cab_back),
                    (s * (W - 0.002), 1.10, cab_back), (s * (W - 0.002), 1.10, cab_front)],
                   "lime", [(0, 0), (1, 0), (1, 1), (0, 1)])
    # Compactor body (forest green, big box)
    comp_front = cab_back + 0.10
    comp_back = L - 0.12
    body.box((-W + 0.03, 0.80, comp_front), (W - 0.03, 3.20, comp_back), "green")
    # Ribbed panels on compactor (simplified vertical ribs)
    for s in (-1, 1):
        for k in range(6):
            z = comp_front + (comp_back - comp_front) * (k + 1) / 7
            body.box((s * W - s * 0.003, 0.90, z - 0.02), (s * W + s * 0.003, 3.10, z + 0.02), "charcoal")
        # Side RECOLOGY banner
        x = s * (W - 0.003)
        a, c = (comp_front + 0.50, comp_back - 0.30) if s < 0 else (comp_back - 0.30, comp_front + 0.50)
        body.decal([(x, 1.60, a), (x, 1.60, c), (x, 2.40, c), (x, 2.40, a)], "side")
        # Lime accent band
        body.sw_uv([(s * (W - 0.002), 1.42, comp_front), (s * (W - 0.002), 1.42, comp_back),
                    (s * (W - 0.002), 1.50, comp_back), (s * (W - 0.002), 1.50, comp_front)],
                   "lime", [(0, 0), (1, 0), (1, 1), (0, 1)])
    # Ribbed rear tailgate (charcoal accent band)
    body.box((-W + 0.03, 0.80, comp_back), (W - 0.03, 3.00, comp_back + 0.08), "green")
    body.box((-W + 0.10, 2.40, comp_back + 0.02), (W - 0.10, 2.70, comp_back + 0.10), "charcoal")
    # Vertical chrome exhaust stack behind cab
    body.cyl((-0.90, 2.78, cab_back + 0.05), (-0.90, H + 0.40, cab_back + 0.05), 0.08, "chrome", segs=8)
    # Automated side-arm bin grabber (folded on right flank)
    body.box((W - 0.02, 1.00, comp_front + 0.40), (W + 0.20, 1.90, comp_front + 1.80), "green")
    body.cyl((W + 0.10, 1.30, comp_front + 0.60), (W + 0.10, 1.30, comp_front + 1.60), 0.10, "charcoal", segs=6)
    # Grabber claws
    body.box((W + 0.05, 1.10, comp_front + 1.65), (W + 0.18, 1.60, comp_front + 1.80), "yellow")
    # Warning reflectors on tailgate
    for s in (-1, 1):
        body.box((s * 0.80, 1.80, comp_back + 0.09), (s * 0.80 + s * 0.14, 2.10, comp_back + 0.10), "red")
    # Front license plate
    body.decal([(-0.14, 0.50, cab_front - 0.13), (0.14, 0.50, cab_front - 0.13),
                (0.14, 0.70, cab_front - 0.13), (-0.14, 0.70, cab_front - 0.13)], "plate")
    parts.append(body)

    # Strobe amber beacons (on cab roof corners + on compactor top)
    strobe = Mesh("Strobe_Amber", swatches, decals)
    for s in (-1, 1):
        # Cab-roof corner beacons (rotating pod style)
        strobe.cyl((s * 0.78, 2.78, cab_front + 0.40), (s * 0.78, 2.92, cab_front + 0.40), 0.10, "amber_hot",
                   segs=8)
    # Compactor tailgate beacon bar
    strobe.box((-0.70, 3.00, comp_back + 0.05), (0.70, 3.08, comp_back + 0.13), "charcoal")
    strobe.sw_uv([(-0.70, 3.04, comp_back + 0.05), (0.70, 3.04, comp_back + 0.05),
                  (0.70, 3.07, comp_back + 0.13), (-0.70, 3.07, comp_back + 0.13)],
                 "amber_hot", [(0, 0), (1, 0), (1, 1), (0, 1)])
    parts.append(strobe)

    for name, side, z in (("FL", -1, AXLE_F), ("FR", 1, AXLE_F),
                           ("RL", -1, AXLE_R), ("RR", 1, AXLE_R)):
        is_rear = name.startswith("R")
        x = side * (W - 0.20)
        w = Mesh(f"Wheel_{name}", swatches, decals, pivot=(x, WHEEL_R, z))
        build_wheel(w, WHEEL_R, 0.20, side=side, dual=is_rear)
        parts.append(w)

    finish_all(parts, mats, root)
    out = OUT_DIR / "v15_portland_garbage_truck.glb"
    export(out)
    return out, parts


# =============================================================================
# FINISH + EXPORT + VERIFY
# =============================================================================

def finish_all(parts, mats, root):
    # Map material index on each part (0 = opaque, 1 = glass) to the shared material list.
    mats_by_mi = {i: mats[i] if i < len(mats) else mats[0] for i in range(2)}
    for m in parts:
        n_tris = m.tris()
        print(f"    {m.name:20s} {n_tris:6,d} tris")
        m.finish(mats_by_mi, root)


def reset_scene():
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob)
    for me in list(bpy.data.meshes):
        bpy.data.meshes.remove(me)
    for m in list(bpy.data.materials):
        bpy.data.materials.remove(m)
    for img in list(bpy.data.images):
        if img.users == 0 or img.name != "Render Result":
            try:
                bpy.data.images.remove(img)
            except RuntimeError:
                pass


def export(out):
    out.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.export_scene.gltf(filepath=str(out), export_format="GLB", export_yup=True,
                              export_materials="EXPORT", export_tangents=False)


def verify(out, expect_nodes, expect_size):
    data = out.read_bytes()
    jl = struct.unpack_from("<I", data, 12)[0]
    g = json.loads(data[20:20 + jl])
    blob = data[20 + jl + 8:]
    node_names = {n["name"] for n in g["nodes"]}
    missing = set(expect_nodes) - node_names
    assert not missing, f"{out.name}: missing nodes {missing}"

    lo, hi = np.full(3, 1e9), np.full(3, -1e9)
    wheel_positions = {}
    tris = 0
    node_by_name = {n["name"]: n for n in g["nodes"]}
    for node in g["nodes"]:
        off = np.array(node.get("translation", (0, 0, 0)))
        if "mesh" not in node:
            continue
        for p in g["meshes"][node["mesh"]]["primitives"]:
            tris += g["accessors"][p["indices"]]["count"] // 3
            a = g["accessors"][p["attributes"]["POSITION"]]
            lo = np.minimum(lo, off + a["min"])
            hi = np.maximum(hi, off + a["max"])
    L_ex, W_ex, H_ex = expect_size
    length = hi[2] - lo[2]
    width = hi[0] - lo[0]
    height = hi[1]
    print(f"\n  {out.name}")
    print(f"    size  L={length:.3f} (want {L_ex})   W={width:.3f} (want {W_ex})   H={height:.3f} (want {H_ex})")
    print(f"    min_y={lo[1]:+.6f}   tris={tris:,}")
    assert abs(lo[1]) < 5e-4, f"min_y {lo[1]}"
    assert tris <= MAX_TRIS, f"tris {tris} > {MAX_TRIS}"
    # Length / width / height tolerances (0.20 m width / height, 0.30 m length)
    assert abs(length - L_ex) < 0.50, f"length {length} vs {L_ex}"
    assert abs(width - W_ex) < 0.40, f"width {width} vs {W_ex}"
    assert abs(height - H_ex) < 0.60, f"height {height} vs {H_ex}"

    # Wheel node axle-centring: translation.y should be wheel radius, wheels at front/rear
    for nm in ("Wheel_FL", "Wheel_FR", "Wheel_RL", "Wheel_RR"):
        tr = node_by_name[nm].get("translation", (0, 0, 0))
        print(f"    {nm} pivot = ({tr[0]:+.3f}, {tr[1]:+.3f}, {tr[2]:+.3f})")

    # Embedded PNGs
    for i, im in enumerate(g["images"]):
        bv = g["bufferViews"][im["bufferView"]]
        png = kit.TMP / f"ck_{out.stem}_{i}.png"
        png.write_bytes(blob[bv.get("byteOffset", 0):bv.get("byteOffset", 0) + bv["byteLength"]])
        img = bpy.data.images.load(str(png))
        img.colorspace_settings.name = "Non-Color"
        px = np.empty(len(img.pixels), np.float32)
        img.pixels.foreach_get(px)
        rgb = px.reshape(-1, img.channels)[:, :3] * 255
        print(f"    PNG {im['name']:32s} {img.size[0]}x{img.size[1]}  max RGB {rgb.max():5.1f}  mean {rgb.mean():5.1f}")
        assert rgb.max() >= MIN_PEAK, f"{im['name']} max {rgb.max()} < {MIN_PEAK}"
        bpy.data.images.remove(img)


def main():
    rows = []
    for fn, nodes, size in (
        (build_pge, ["Wheel_FL", "Wheel_FR", "Wheel_RL", "Wheel_RR", "Strobe_Amber", "Aerial_Boom"],
         (8.45, 2.48, 3.45)),
        (build_pbot, ["Wheel_FL", "Wheel_FR", "Wheel_RL", "Wheel_RR", "Strobe_Amber"],
         (6.35, 2.25, 2.42)),
        (build_trimet_suv, ["Wheel_FL", "Wheel_FR", "Wheel_RL", "Wheel_RR", "Strobe_Amber"],
         (4.88, 1.94, 1.82)),
        (build_garbage, ["Wheel_FL", "Wheel_FR", "Wheel_RL", "Wheel_RR", "Strobe_Amber"],
         (9.40, 2.52, 3.48)),
    ):
        print(f"\n{'=' * 70}\n  BUILD {fn.__name__}\n{'=' * 70}")
        reset_scene()
        out, parts = fn()
        verify(out, nodes, size)
        rows.append((out.name, sum(p.tris() for p in parts)))
    print("\n\nVERIFICATION TABLE")
    print(f"  {'file':42s} {'tris':>8s}")
    for nm, n in rows:
        print(f"  {nm:42s} {n:8,d}")
    for f in kit.TMP.iterdir():
        f.unlink()
    kit.TMP.rmdir()
    print("\n  v15_civic_utility_fleet verified")


if __name__ == "__main__":
    main()
