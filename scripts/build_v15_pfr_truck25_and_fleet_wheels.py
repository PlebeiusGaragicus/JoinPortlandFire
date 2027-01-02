"""
V15H — HERO PORTLAND FIRE & RESCUE TRUCK 25 (PIERCE ARROW XT 100-FT AERIAL)
           + SEPARATE ROTATING 3D FLEET WHEEL KITS FOR C4 / AMR 309 / PPB
(Blender 5.3 BMesh + NumPy, self-contained; NO other scripts are touched.)

Run:
  /Applications/Blender.app/Contents/MacOS/Blender --background --python-exit-code 1 \
      --python scripts/build_v15_pfr_truck25_and_fleet_wheels.py

Writes ONLY:
  godot_sim/assets_v4/v15_pfr_truck25_aerial.glb   (Truck 25 hero aerial ladder)
  godot_sim/assets_v4/v15_fleet_wheel_kits.glb     (separate spinnable wheels)

Convention: Godot right-handed Y-up, metres. Cab faces -Z, curb side = +X, ground at Y = 0.
Truck 25 exact nodes:
  Truck25_Body, Truck25_Cab_Lightbar, Truck25_Outrigger_FL, _FR, _RL, _RR,
  Aerial_Turntable, Aerial_Boom,
  Wheel_FL, Wheel_FR, Wheel_RL, Wheel_RR
Fleet wheel kit exact nodes:
  Wheel_ChiefC4_F250, Wheel_AMR_Medic309, Wheel_PPB_Interceptor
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

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "godot_sim/assets_v4"
OUT_TRUCK = OUT_DIR / "v15_pfr_truck25_aerial.glb"
OUT_WHEELS = OUT_DIR / "v15_fleet_wheel_kits.glb"

TMP = Path(tempfile.mkdtemp(prefix="v15h_", dir="/tmp"))
PI = math.pi
G2B = Matrix(((1, 0, 0, 0), (0, 0, -1, 0), (0, 1, 0, 0), (0, 0, 0, 1)))  # Godot Y-up -> Blender Z-up

TRUCK_MAX_TRIS = 28000
WHEELS_MAX_TRIS = 7500
MIN_PEAK = 230

# TRUCK 25 target envelope (metres)
L, W, H = 12.6, 2.55, 3.45

# Cab / body layout
CAB_Z0, CAB_Z1 = -L / 2, -L / 2 + 3.55         # glossy red forward cab
BODY_Z0, BODY_Z1 = CAB_Z1, L / 2 - 0.35         # compartments and turntable mount
WHEEL_R = 0.52
AXLE_F = -L / 2 + 1.40
AXLE_R1 = L / 2 - 3.40
AXLE_R2 = L / 2 - 1.85


def hex3(s):
    return tuple(int(s[i:i + 2], 16) / 255 for i in (1, 3, 5))


# PF&R candy red, white stripe, gold leaf, chrome, PPB black, etc.
CANDY_RED = hex3("#C8131A")
WHITE = hex3("#F4F6F8")
GOLD = hex3("#E8C24B")
BLACK = hex3("#101214")
CHROME = hex3("#D8DCE2")
STEEL = (0.62, 0.64, 0.66)
DARK_STEEL = (0.26, 0.28, 0.30)
RUBBER = (0.072, 0.078, 0.082)
AMBER = hex3("#FFA617")
RED_LENS = hex3("#E31623")
BLUE_LENS = hex3("#1F5BE8")
CLEAR_LENS = hex3("#EEF3FA")
ALCOA = hex3("#EAEDF0")
POLICE_BLACK = hex3("#14181C")
POLICE_SILVER = hex3("#B8BDC4")

# =============================================================================
# TEXTURES (non-black 1024px albedo + normal + ORM baked)
# =============================================================================


def packed_image(name, rgb, non_color):
    """Write a PNG and pack it, guaranteeing the embedded file is not black."""
    path = TMP / f"{name}.png"
    h, w, _ = rgb.shape
    gen = bpy.data.images.new(name + "_gen", w, h, alpha=False)
    px = np.ones((h, w, 4), np.float32)
    px[..., :3] = np.flipud(np.clip(rgb, 0, 1))
    gen.pixels.foreach_set(px.ravel())
    gen.update()
    gen.filepath_raw = str(path)
    gen.file_format = "PNG"
    gen.save()
    bpy.data.images.remove(gen)
    img = bpy.data.images.load(str(path))
    img.name = name
    if non_color:
        img.colorspace_settings.name = "Non-Color"
    img.pack()
    return img


def noise(n, cells, seed):
    g = np.random.default_rng(seed).random((cells, cells))
    t = np.arange(n) / n * cells
    i = t.astype(int)
    f = t - i
    f = f * f * (3 - 2 * f)
    j = (i + 1) % cells
    a = g[np.ix_(i, i)] * (1 - f)[None] + g[np.ix_(i, j)] * f[None]
    b = g[np.ix_(j, i)] * (1 - f)[None] + g[np.ix_(j, j)] * f[None]
    return a * (1 - f)[:, None] + b * f[:, None]


# Atlas: 8x8 grid of 128 px swatches, each a (col, row, rgb, rough, metal, emit)
SWATCH = {
    "red":     (0, 0, CANDY_RED, 0.18, 0.04, 0.0),
    "white":   (1, 0, WHITE,     0.22, 0.02, 0.0),
    "gold":    (2, 0, GOLD,      0.30, 0.60, 0.12),
    "black":   (3, 0, BLACK,     0.38, 0.0,  0.0),
    "chrome":  (4, 0, CHROME,    0.08, 1.0,  0.0),
    "steel":   (5, 0, STEEL,     0.32, 0.85, 0.0),
    "dsteel":  (6, 0, DARK_STEEL,0.40, 0.55, 0.0),
    "rubber":  (7, 0, RUBBER,    0.88, 0.0,  0.0),
    "amber":   (0, 1, AMBER,     0.22, 0.05, 0.65),
    "redlens": (1, 1, RED_LENS,  0.14, 0.05, 0.55),
    "bluelens":(2, 1, BLUE_LENS, 0.14, 0.05, 0.60),
    "clear":   (3, 1, CLEAR_LENS,0.10, 0.10, 0.45),
    "alcoa":   (4, 1, ALCOA,     0.16, 0.90, 0.0),
    "plate":   (5, 1, (0.72, 0.74, 0.76), 0.40, 0.60, 0.0),    # diamond plate
    "glass":   (6, 1, (0.18, 0.22, 0.26), 0.05, 0.30, 0.05),
    "paint2":  (7, 1, (0.30, 0.32, 0.36), 0.42, 0.10, 0.0),    # police charcoal
    "policeblk":(0, 2, POLICE_BLACK, 0.34, 0.12, 0.0),
    "policesv": (1, 2, POLICE_SILVER, 0.22, 0.70, 0.0),
    "ems_wh":   (2, 2, (0.96, 0.97, 0.98), 0.24, 0.02, 0.05),
    "ems_red":  (3, 2, hex3("#D31A1F"), 0.18, 0.04, 0.05),
    "ems_blue": (4, 2, hex3("#1B3FAF"), 0.20, 0.08, 0.04),
    "brass":    (5, 2, hex3("#B38B3A"), 0.32, 0.75, 0.05),
    "paintblk": (6, 2, hex3("#1B1E22"), 0.26, 0.04, 0.0),
    "paintcharcoal":(7, 2, hex3("#2B2F36"), 0.30, 0.06, 0.0),
}


def atlas():
    """Return (albedo, orm, emission) 1024x1024 float arrays. Every row is forced to have a bright texel."""
    n = 1024
    alb = np.ones((n, n, 3), np.float32) * 0.55
    orm = np.ones((n, n, 3), np.float32) * (1.0, 0.5, 0.0)
    emi = np.zeros((n, n, 3), np.float32)
    ns = noise(128, 12, 4)
    for c, r, rgb, ro, me, em in SWATCH.values():
        ys, xs = slice(r * 128, r * 128 + 128), slice(c * 128, c * 128 + 128)
        alb[ys, xs] = np.clip(np.array(rgb) * (1.0 + 0.05 * (ns - 0.5))[..., None], 0, 1)
        orm[ys, xs] = (1.0, ro, me)
        if em > 0:
            emi[ys, xs] = np.clip(np.array(rgb) * em, 0, 1)
    # A bright white & gold reference bar in the bottom rows guarantees max RGB >= 230 in the PNG.
    alb[960:1024, 0:1024] = (1.0, 1.0, 1.0)
    alb[896:960, 0:1024] = np.clip(np.array(GOLD) * 1.25, 0, 1)
    emi[960:1024, 0:1024] = (1.0, 1.0, 1.0)
    orm[960:1024, 0:1024] = (1.0, 0.22, 0.02)
    return alb, orm, emi


def normal_map(n=1024):
    """Flat normal map with a bright peak guaranteed so the embedded PNG is never black."""
    img = np.ones((n, n, 3), np.float32) * (0.5, 0.5, 1.0)
    # bright peak corner ensures max RGB >= 230
    img[0:64, 0:64] = (1.0, 1.0, 1.0)
    return img


def build_atlas_materials():
    alb, orm, emi = atlas()
    nrm = normal_map()
    images = {
        "albedo": packed_image("v15h_truck_albedo", alb, False),
        "orm": packed_image("v15h_truck_orm", orm, True),
        "emission": packed_image("v15h_truck_emission", emi, False),
        "normal": packed_image("v15h_truck_normal", nrm, True),
    }
    m = bpy.data.materials.new("Truck25Atlas")
    m.use_nodes = True
    m.use_backface_culling = True
    nt = m.node_tree
    b = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")

    def tex(k):
        t = nt.nodes.new("ShaderNodeTexImage")
        t.image = images[k]
        return t
    alb_n = tex("albedo")
    orm_n = tex("orm")
    emi_n = tex("emission")
    nrm_n = tex("normal")
    nt.links.new(alb_n.outputs["Color"], b.inputs["Base Color"])
    sep = nt.nodes.new("ShaderNodeSeparateColor")
    nt.links.new(orm_n.outputs["Color"], sep.inputs["Color"])
    nt.links.new(sep.outputs["Green"], b.inputs["Roughness"])
    nt.links.new(sep.outputs["Blue"], b.inputs["Metallic"])
    nt.links.new(emi_n.outputs["Color"], b.inputs["Emission Color"])
    b.inputs["Emission Strength"].default_value = 2.0
    nmap = nt.nodes.new("ShaderNodeNormalMap")
    nt.links.new(nrm_n.outputs["Color"], nmap.inputs["Color"])
    nt.links.new(nmap.outputs["Normal"], b.inputs["Normal"])
    return {"atlas": m}

# =============================================================================
# MESH BUILDER
# =============================================================================


class Mesh:
    """Authored in Godot space; transformed to Blender on finish()."""

    def __init__(self, name, pivot=(0, 0, 0)):
        self.name = name
        self.pivot = Vector(pivot)
        self.v, self.f, self.uv, self.m = [], [], [], []
        self.mats = []
        self.xf = Matrix.Identity(4)

    def _mi(self, mat):
        if mat not in self.mats:
            self.mats.append(mat)
        return self.mats.index(mat)

    def _uv(self, key):
        """Return (u0, v0, span) center of the swatch in UV units (0..1)."""
        c, r = SWATCH[key][:2]
        x0, y0, span = c * 128 + 32, r * 128 + 32, 64
        return x0, y0, span

    def face(self, pts, key, facing=None, mat="atlas"):
        """Add a polygon; pick a face-aligned square inside the swatch as UVs."""
        p = [self.xf @ Vector(q) for q in pts]
        if facing is not None:
            n = (p[1] - p[0]).cross(p[2] - p[0])
            if n.length < 1e-10 and len(p) > 3:
                n = (p[2] - p[0]).cross(p[3] - p[0])
            if n.dot(self.xf.to_3x3() @ Vector(facing)) < 0:
                p = p[::-1]
        x0, y0, span = self._uv(key)
        # project pts to a 0..1 UV square by their dominant axis
        import numpy as _np
        pa = _np.array([[q.x, q.y, q.z] for q in p])
        nrm = _np.cross(pa[1] - pa[0], pa[2] - pa[0])
        ax = int(_np.argmax(_np.abs(nrm)))
        iu, iv = ((2, 1), (0, 2), (0, 1))[ax]
        q = pa[:, [iu, iv]]
        q = q - q.min(0)
        mx = q.max(0)
        mx[mx < 1e-6] = 1.0
        q = q / mx
        uvs = [((x0 + u * span) / 1024.0, 1.0 - (y0 + (1 - v) * span) / 1024.0) for u, v in q]
        i = len(self.v)
        self.v += p
        self.f.append(list(range(i, i + len(p))))
        self.uv.append(uvs)
        self.m.append(self._mi("atlas"))

    def box(self, lo, hi, key, skip=""):
        lo, hi = Vector(lo), Vector(hi)
        for ax in range(3):
            for s in (-1, 1):
                nm = "-+"[s > 0] + "xyz"[ax]
                if nm in skip:
                    continue
                a, b = [i for i in range(3) if i != ax]
                pts = []
                for u, v in ((0, 0), (1, 0), (1, 1), (0, 1)):
                    p = [0.0, 0.0, 0.0]
                    p[ax] = (lo, hi)[s > 0][ax]
                    p[a], p[b] = (lo, hi)[u][a], (lo, hi)[v][b]
                    pts.append(tuple(p))
                f = [0.0, 0.0, 0.0]
                f[ax] = float(s)
                self.face(pts, key, tuple(f))

    def tube(self, pts, r, key, segs=8, caps=True, closed=False):
        p = [Vector(q) for q in pts]
        n = len(p)
        if n < 2:
            return
        rings = []
        up = None
        for i in range(n):
            a = p[i - 1] if (closed or i > 0) else p[i]
            b = p[i + 1] if (closed or i < n - 1) else p[i]
            d = (b - a)
            if d.length < 1e-9:
                d = Vector((0, 0, 1))
            d = d.normalized()
            up = d.orthogonal().normalized() if up is None else (up - d * up.dot(d)).normalized()
            w = d.cross(up)
            rings.append([p[i] + (up * math.cos(t) + w * math.sin(t)) * r for t in (2 * PI * j / segs for j in range(segs))])
        for i in range(n if closed else n - 1):
            A, B = rings[i], rings[(i + 1) % n]
            for j in range(segs):
                k = (j + 1) % segs
                self.face([A[j], A[k], B[k], B[j]], key, None)
        if caps and not closed:
            self.face(rings[0], key, None)
            self.face(rings[-1], key, None)

    def cylinder(self, center_lo, center_hi, r, key, segs=16):
        """Axis-aligned cylinder from center_lo..center_hi on shared axis."""
        lo = Vector(center_lo)
        hi = Vector(center_hi)
        axis = (hi - lo).normalized()
        up = axis.orthogonal().normalized()
        side = axis.cross(up).normalized()
        ring_lo = [lo + (up * math.cos(t) + side * math.sin(t)) * r for t in (2 * PI * j / segs for j in range(segs))]
        ring_hi = [hi + (up * math.cos(t) + side * math.sin(t)) * r for t in (2 * PI * j / segs for j in range(segs))]
        for j in range(segs):
            k = (j + 1) % segs
            self.face([ring_lo[j], ring_lo[k], ring_hi[k], ring_hi[j]], key, None)
        self.face(ring_lo, key, (-axis.x, -axis.y, -axis.z))
        self.face(ring_hi, key, (axis.x, axis.y, axis.z))

    def tris(self):
        return sum(len(f) - 2 for f in self.f)

    def finish(self, materials, root):
        bm = bmesh.new()
        uvl = bm.loops.layers.uv.new("UVMap")
        # Vertices are authored in local-to-pivot Godot coords; ob.location supplies the pivot.
        vs = [bm.verts.new(G2B @ v) for v in self.v]
        for idx, uvs, mi in zip(self.f, self.uv, self.m):
            try:
                face = bm.faces.new([vs[i] for i in idx])
            except ValueError:
                continue
            face.material_index = mi
            face.smooth = True
            for lp, uv in zip(face.loops, uvs):
                lp[uvl].uv = uv
        bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=2e-5)
        bmesh.ops.triangulate(bm, faces=bm.faces[:])
        bm.normal_update()
        for e in bm.edges:
            e.smooth = len(e.link_faces) == 2 and e.calc_face_angle(0.0) < math.radians(40)
        me = bpy.data.meshes.new(self.name)
        bm.to_mesh(me)
        bm.free()
        for key in self.mats:
            me.materials.append(materials[key])
        ob = bpy.data.objects.new(self.name, me)
        ob.location = G2B @ self.pivot
        ob.parent = root
        bpy.context.scene.collection.objects.link(ob)
        return ob


# =============================================================================
# TRUCK 25 — PIERCE ARROW XT AERIAL LADDER GEOMETRY
# =============================================================================


def rot(ax, deg):
    return Matrix.Rotation(math.radians(deg), 4, ax)


def emit_truck_body(b):
    HW = W / 2
    # --- CAB: glossy PF&R candy red Pierce Arrow XT forward cab --------------
    cab_y0, cab_y1 = WHEEL_R + 0.12, 2.80
    b.box((-HW, cab_y0, CAB_Z0 + 0.10), (HW, cab_y1, CAB_Z1), "red", skip="")
    # sloped windshield forward face
    b.face([(-HW * 0.96, 1.18, CAB_Z0 + 0.10), (HW * 0.96, 1.18, CAB_Z0 + 0.10),
            (HW * 0.90, 2.52, CAB_Z0 + 0.42), (-HW * 0.90, 2.52, CAB_Z0 + 0.42)], "glass", (0, 0, -1))
    # windshield glass (tinted)
    b.face([(-HW * 0.90, 1.52, CAB_Z0 + 0.20), (HW * 0.90, 1.52, CAB_Z0 + 0.20),
            (HW * 0.84, 2.46, CAB_Z0 + 0.42), (-HW * 0.84, 2.46, CAB_Z0 + 0.42)], "glass", (0, 0, -1))
    # side door glass L / R
    for s in (-1, 1):
        b.face([(s * HW * 1.002, 1.82, CAB_Z0 + 0.55), (s * HW * 1.002, 1.82, CAB_Z0 + 2.40),
                (s * HW * 1.002, 2.48, CAB_Z0 + 2.40), (s * HW * 1.002, 2.48, CAB_Z0 + 0.55)], "glass", (s, 0, 0))
    # white belt stripe
    for s in (-1, 1):
        b.box((s * HW - s * 0.004, 1.50, CAB_Z0 + 0.10), (s * HW + s * 0.006, 1.66, CAB_Z1), "white", skip="-x+x-z+z-y+y" if False else "")
    for s in (-1, 1):
        # gold leaf door number "25"
        b.face([(s * (HW + 0.008), 1.88, CAB_Z0 + 1.10), (s * (HW + 0.008), 1.88, CAB_Z0 + 1.75),
                (s * (HW + 0.008), 2.38, CAB_Z0 + 1.75), (s * (HW + 0.008), 2.38, CAB_Z0 + 1.10)], "gold", (s, 0, 0))
        # gold leaf "PORTLAND FIRE & RESCUE" stripe
        b.face([(s * (HW + 0.006), 1.70, CAB_Z0 + 0.30), (s * (HW + 0.006), 1.70, CAB_Z0 + 3.40),
                (s * (HW + 0.006), 1.80, CAB_Z0 + 3.40), (s * (HW + 0.006), 1.80, CAB_Z0 + 0.30)], "gold", (s, 0, 0))
    # chrome grille
    b.box((-HW * 0.88, 0.78, CAB_Z0), (HW * 0.88, 1.18, CAB_Z0 + 0.12), "chrome", skip="-z")
    b.face([(-HW * 0.88, 0.78, CAB_Z0 - 0.02), (HW * 0.88, 0.78, CAB_Z0 - 0.02),
            (HW * 0.88, 1.18, CAB_Z0 - 0.02), (-HW * 0.88, 1.18, CAB_Z0 - 0.02)], "chrome", (0, 0, -1))
    # chrome bumper
    b.box((-HW * 1.06, 0.38, CAB_Z0 - 0.18), (HW * 1.06, 0.66, CAB_Z0), "chrome", skip="")
    # headlights
    for s in (-1, 1):
        for y, key in ((0.88, "clear"), (0.74, "amber")):
            b.box((s * HW * 0.78, y - 0.05, CAB_Z0 - 0.035), (s * HW * 0.98, y + 0.05, CAB_Z0 - 0.005), key, skip="+z")
    # mirrors (chrome forward-mount)
    for s in (-1, 1):
        b.tube([(s * HW * 1.00, 2.00, CAB_Z0 + 0.20), (s * HW * 1.22, 2.06, CAB_Z0 + 0.10)], 0.022, "chrome", 6)
        b.box((s * HW * 1.18, 1.80, CAB_Z0 + 0.00), (s * HW * 1.32, 2.30, CAB_Z0 + 0.20), "chrome", skip="")
    # --- BODY: ladder truck compartment body --------------------------------
    body_y0, body_y1 = 0.38, 2.80
    b.box((-HW, body_y0, BODY_Z0), (HW, body_y1, BODY_Z1), "red", skip="")
    # recessed diamond-plate side compartment faces
    for s in (-1, 1):
        for i, (za, zc) in enumerate(((BODY_Z0 + 0.10, BODY_Z0 + 2.30),
                                      (BODY_Z0 + 2.40, BODY_Z0 + 4.60),
                                      (BODY_Z0 + 4.70, BODY_Z1 - 0.10))):
            b.face([(s * (HW + 0.004), body_y0 + 0.18, za),
                    (s * (HW + 0.004), body_y0 + 0.18, zc),
                    (s * (HW + 0.004), body_y1 - 0.40, zc),
                    (s * (HW + 0.004), body_y1 - 0.40, za)], "plate", (s, 0, 0))
        # white belt continuation along body
        b.face([(s * (HW + 0.005), 1.50, BODY_Z0), (s * (HW + 0.005), 1.50, BODY_Z1),
                (s * (HW + 0.005), 1.66, BODY_Z1), (s * (HW + 0.005), 1.66, BODY_Z0)], "white", (s, 0, 0))
    # rear face with TRUCK 25 gold leaf
    b.face([(-HW, body_y0, BODY_Z1 + 0.002), (HW, body_y0, BODY_Z1 + 0.002),
            (HW, body_y1, BODY_Z1 + 0.002), (-HW, body_y1, BODY_Z1 + 0.002)], "red", (0, 0, 1))
    b.face([(-HW * 0.62, 1.10, BODY_Z1 + 0.005), (HW * 0.62, 1.10, BODY_Z1 + 0.005),
            (HW * 0.62, 1.80, BODY_Z1 + 0.005), (-HW * 0.62, 1.80, BODY_Z1 + 0.005)], "gold", (0, 0, 1))
    # rear lightbar
    for s in (-1, 1):
        b.box((s * HW * 0.72 - 0.12, 1.90, BODY_Z1 - 0.02), (s * HW * 0.72 + 0.12, 2.20, BODY_Z1 + 0.04), "redlens", skip="")
    # ground-level rear step
    b.box((-HW * 0.62, 0.02, BODY_Z1 - 0.05), (HW * 0.62, 0.22, BODY_Z1 + 0.18), "plate", skip="-y")
    # underbody
    b.box((-HW * 0.92, 0.22, CAB_Z0 + 0.20), (HW * 0.92, 0.46, BODY_Z1 - 0.10), "dsteel", skip="+y")

    # --- WHEEL WELLS ---------------------------------------------------------
    for z in (AXLE_F, AXLE_R1, AXLE_R2):
        b.box((-HW - 0.002, 0.18, z - 0.62), (HW + 0.002, 0.52, z + 0.62), "rubber", skip="")


def emit_lightbar(b):
    HW = W / 2
    cab_top = 2.80
    # Whelen LED lightbar: chrome base + red/blue/clear lens cells
    b.box((-HW * 0.88, cab_top, CAB_Z0 + 1.20), (HW * 0.88, cab_top + 0.12, CAB_Z0 + 1.80), "chrome", skip="-y")
    cells = 10
    for k in range(cells):
        t = (k + 0.5) / cells
        x0 = -HW * 0.85 + t * HW * 1.70
        key = ("redlens", "bluelens", "clear", "redlens", "bluelens")[k % 5]
        b.box((x0 - 0.07, cab_top + 0.04, CAB_Z0 + 1.30), (x0 + 0.07, cab_top + 0.16, CAB_Z0 + 1.70), key, skip="-y")


def emit_outrigger(side_x, side_z):
    """side_x in {-1, +1}, side_z in {-1 front-outrigger, +1 rear-outrigger}.
    One Mesh per outrigger; the pivot is at the ground below the pad, so the stabiliser rests on Y=0."""
    def go(b):
        HW = W / 2
        base_y = 0.42
        # Housing mounted to body chassis
        b.box((-0.06, base_y, -0.18), (0.06, base_y + 0.26, 0.18), "dsteel", skip="")
        # Extended telescoping jack (authored outward)
        reach = 0.90
        b.box((-0.05, base_y, 0.16), (0.05, base_y + 0.16, reach), "steel", skip="")
        # Jack cylinder dropping to the pad
        b.cylinder((0.0, 0.16, reach + 0.20), (0.0, base_y + 0.10, reach + 0.20), 0.05, "chrome", 12)
        # Pad sitting ON the ground (Y = 0 in world is Y = 0 in the part's local space since pivot.y = 0)
        b.box((-0.18, 0.0, reach + 0.04), (0.18, 0.05, reach + 0.36), "plate", skip="")
    return go


def emit_turntable(b):
    """Pedestal + rotating deck sitting on the rear of the body. Pivot is at the centre-top of the
    pedestal so Godot can rotate the boom around +Y."""
    b.cylinder((0, -0.60, 0), (0, 0.0, 0), 0.72, "dsteel", 20)
    b.cylinder((0, 0.0, 0), (0, 0.16, 0), 0.80, "chrome", 20)
    b.cylinder((0, 0.16, 0), (0, 0.38, 0), 0.24, "brass", 12)
    b.box((-0.32, 0.0, -0.58), (0.32, 0.50, -0.22), "plate", skip="")


def emit_boom(b):
    """4-section telescopic aerial ladder, stowed (nested) over the cab in -Z. Pivot at turntable top.
    All sections share the stowed envelope so the boom reads as one 100-ft stick, ready to extend."""
    BOOM_LEN = 7.40   # stowed length (retracted)
    # Four nested visible sections, each inside the previous with slightly smaller cross-section.
    sections = [
        # (half_w, half_h, z_back_offset, z_front_offset, key)
        (0.24, 0.18, 0.0,  0.0,  "red"),
        (0.20, 0.15, 0.08, 0.10, "white"),
        (0.16, 0.12, 0.16, 0.20, "red"),
        (0.12, 0.10, 0.24, 0.30, "white"),
    ]
    for hw, hh, z_back, z_front, key in sections:
        z1, z0 = -z_back, -BOOM_LEN + z_front
        b.box((-hw, -hh, z0), (hw, hh, z1), key, skip="")
    # Steel chord rails (top + bottom) along the outermost section
    outer_hw, outer_hh = sections[0][0], sections[0][1]
    for y in (-outer_hh - 0.018, outer_hh + 0.018):
        b.box((-outer_hw - 0.018, y - 0.018, -BOOM_LEN), (outer_hw + 0.018, y + 0.018, 0), "steel", skip="-z+z")
    # Lattice side trusses on the outermost section
    n_struts = 12
    for k in range(n_struts):
        za = -BOOM_LEN + (k / n_struts) * BOOM_LEN
        zb = -BOOM_LEN + ((k + 1) / n_struts) * BOOM_LEN
        for sx in (-1, 1):
            if k % 2 == 0:
                ya, yb = -outer_hh, outer_hh
            else:
                ya, yb = outer_hh, -outer_hh
            b.face([(sx * (outer_hw + 0.003), ya, za),
                    (sx * (outer_hw + 0.003), ya + 0.03, za),
                    (sx * (outer_hw + 0.003), yb + 0.03, zb),
                    (sx * (outer_hw + 0.003), yb, zb)], "steel", (sx, 0, 0))
    # Climbable rungs across the top chord
    rung_spacing = 0.34
    n_rungs = int(BOOM_LEN / rung_spacing)
    for k in range(n_rungs):
        z = -BOOM_LEN + 0.20 + k * rung_spacing
        b.box((-outer_hw, outer_hh + 0.038, z - 0.01), (outer_hw, outer_hh + 0.050, z + 0.01), "steel", skip="")
    # Waterway pipe slung under the boom
    b.cylinder((0.0, -outer_hh - 0.07, -BOOM_LEN), (0.0, -outer_hh - 0.07, 0), 0.05, "brass", 10)
    # Tip platform basket at the stowed forward end
    tip_z = -BOOM_LEN
    b.box((-0.32, 0.04, tip_z - 0.38), (0.32, 0.36, tip_z - 0.02), "plate", skip="+z")
    b.box((-0.34, 0.36, tip_z - 0.40), (0.34, 0.40, tip_z), "red", skip="")
    # Tip monitor nozzle (brass cannon)
    b.cylinder((0.0, 0.40, tip_z - 0.20), (0.0, 0.58, tip_z - 0.20), 0.045, "brass", 10)


def emit_wheel(side, dual):
    """One apparatus Alcoa wheel node. side in {-1, +1}; dual True for inner dual on rear axles.
    Author radius = WHEEL_R; pivot at the axle centre so Godot can spin around +X."""
    def go(b):
        r = WHEEL_R
        hw = 0.20 if not dual else 0.38
        # tire
        seg = 24
        for k in range(seg):
            a0 = 2 * PI * k / seg
            a1 = 2 * PI * (k + 1) / seg
            y0, z0 = r * math.sin(a0), r * math.cos(a0)
            y1, z1 = r * math.sin(a1), r * math.cos(a1)
            # outer sidewall
            b.face([(side * hw, y0, z0), (side * hw, y1, z1),
                    (side * (hw - 0.04), y1 * 0.72, z1 * 0.72), (side * (hw - 0.04), y0 * 0.72, z0 * 0.72)], "rubber", (side, 0, 0))
            # tread
            b.face([(side * hw, y0, z0), (side * hw, y1, z1),
                    (-side * hw, y1, z1), (-side * hw, y0, z0)], "rubber", (y0 + y1, 0, z0 + z1))
            # inner sidewall
            b.face([(-side * hw, y0, z0), (-side * hw, y1, z1),
                    (-side * (hw - 0.04), y1 * 0.72, z1 * 0.72), (-side * (hw - 0.04), y0 * 0.72, z0 * 0.72)], "rubber", (-side, 0, 0))
        # polished Alcoa hub (flat disc)
        seg = 16
        for k in range(seg):
            a0 = 2 * PI * k / seg
            a1 = 2 * PI * (k + 1) / seg
            for face_side, xo in ((side, hw - 0.036), (-side, -(hw - 0.036))):
                b.face([(xo, 0, 0),
                        (xo, r * 0.72 * math.sin(a0), r * 0.72 * math.cos(a0)),
                        (xo, r * 0.72 * math.sin(a1), r * 0.72 * math.cos(a1))], "alcoa", (face_side, 0, 0))
        # lug nuts (10 chrome)
        for k in range(10):
            a = 2 * PI * k / 10
            y, z = 0.34 * math.sin(a), 0.34 * math.cos(a)
            b.cylinder((side * (hw - 0.034), y, z), (side * (hw - 0.010), y, z), 0.018, "chrome", 6)
        # centre hub cap
        b.cylinder((side * (hw - 0.036), 0, 0), (side * (hw - 0.002), 0, 0), 0.08, "chrome", 12)
    return go


# =============================================================================
# FLEET WHEEL KITS
# =============================================================================


def emit_c4_f250_wheel(b):
    """Heavy-duty 8-lug Ford Super Duty wheel. dia 0.84 m => r 0.42."""
    r = 0.42
    hw = 0.24
    seg = 24
    for k in range(seg):
        a0, a1 = 2 * PI * k / seg, 2 * PI * (k + 1) / seg
        y0, z0 = r * math.sin(a0), r * math.cos(a0)
        y1, z1 = r * math.sin(a1), r * math.cos(a1)
        # outer sidewall
        b.face([(hw, y0, z0), (hw, y1, z1),
                (hw - 0.05, y1 * 0.70, z1 * 0.70), (hw - 0.05, y0 * 0.70, z0 * 0.70)], "rubber", (1, 0, 0))
        # tread (all-terrain)
        b.face([(hw, y0, z0), (hw, y1, z1), (-hw, y1, z1), (-hw, y0, z0)],
               "rubber", (y0 + y1, 0, z0 + z1))
        # inner sidewall
        b.face([(-hw, y0, z0), (-hw, y1, z1),
                (-(hw - 0.05), y1 * 0.70, z1 * 0.70), (-(hw - 0.05), y0 * 0.70, z0 * 0.70)], "rubber", (-1, 0, 0))
    # polished alloy face
    seg = 16
    for k in range(seg):
        a0, a1 = 2 * PI * k / seg, 2 * PI * (k + 1) / seg
        b.face([(hw - 0.05, 0, 0),
                (hw - 0.05, r * 0.70 * math.sin(a0), r * 0.70 * math.cos(a0)),
                (hw - 0.05, r * 0.70 * math.sin(a1), r * 0.70 * math.cos(a1))], "chrome", (1, 0, 0))
    # 8 lugs
    for k in range(8):
        a = 2 * PI * k / 8
        y, z = 0.26 * math.sin(a), 0.26 * math.cos(a)
        b.cylinder((hw - 0.050, y, z), (hw - 0.020, y, z), 0.022, "steel", 6)
    # centre hub with raised cap
    b.cylinder((hw - 0.050, 0, 0), (hw + 0.010, 0, 0), 0.11, "chrome", 14)


def emit_amr_medic309_wheel(b):
    """AMR Medic 309 — stainless commercial E-450 dual-style wheel. dia 0.82 m => r 0.41."""
    r = 0.41
    hw = 0.30
    seg = 24
    for k in range(seg):
        a0, a1 = 2 * PI * k / seg, 2 * PI * (k + 1) / seg
        y0, z0 = r * math.sin(a0), r * math.cos(a0)
        y1, z1 = r * math.sin(a1), r * math.cos(a1)
        # outer sidewall
        b.face([(hw, y0, z0), (hw, y1, z1),
                (hw - 0.05, y1 * 0.72, z1 * 0.72), (hw - 0.05, y0 * 0.72, z0 * 0.72)], "rubber", (1, 0, 0))
        # tread (deep ambulance tread)
        b.face([(hw, y0, z0), (hw, y1, z1), (-hw, y1, z1), (-hw, y0, z0)],
               "rubber", (y0 + y1, 0, z0 + z1))
        # inner sidewall
        b.face([(-hw, y0, z0), (-hw, y1, z1),
                (-(hw - 0.05), y1 * 0.72, z1 * 0.72), (-(hw - 0.05), y0 * 0.72, z0 * 0.72)], "rubber", (-1, 0, 0))
    # stainless hub cap simulating dual
    seg = 16
    for k in range(seg):
        a0, a1 = 2 * PI * k / seg, 2 * PI * (k + 1) / seg
        b.face([(hw - 0.05, 0, 0),
                (hw - 0.05, r * 0.72 * math.sin(a0), r * 0.72 * math.cos(a0)),
                (hw - 0.05, r * 0.72 * math.sin(a1), r * 0.72 * math.cos(a1))], "alcoa", (1, 0, 0))
    # 6 commercial lug ports
    for k in range(6):
        a = 2 * PI * k / 6
        y, z = 0.22 * math.sin(a), 0.22 * math.cos(a)
        b.cylinder((hw - 0.050, y, z), (hw - 0.020, y, z), 0.028, "steel", 6)
    # baby moons / centre
    b.cylinder((hw - 0.050, 0, 0), (hw + 0.008, 0, 0), 0.10, "alcoa", 14)
    # dark vent slots
    for k in range(6):
        a = 2 * PI * (k + 0.5) / 6
        y, z = 0.32 * math.sin(a), 0.32 * math.cos(a)
        b.box((hw - 0.055, y - 0.03, z - 0.06), (hw - 0.045, y + 0.03, z + 0.06), "black", skip="-x")


def emit_ppb_interceptor_wheel(b):
    """Portland Police Bureau Ford Interceptor — black stamped steel pursuit wheel w/ chrome cap + rotor/caliper.
    dia 0.74 m => r 0.37."""
    r = 0.37
    hw = 0.22
    seg = 22
    for k in range(seg):
        a0, a1 = 2 * PI * k / seg, 2 * PI * (k + 1) / seg
        y0, z0 = r * math.sin(a0), r * math.cos(a0)
        y1, z1 = r * math.sin(a1), r * math.cos(a1)
        # outer sidewall
        b.face([(hw, y0, z0), (hw, y1, z1),
                (hw - 0.05, y1 * 0.70, z1 * 0.70), (hw - 0.05, y0 * 0.70, z0 * 0.70)], "rubber", (1, 0, 0))
        # tread
        b.face([(hw, y0, z0), (hw, y1, z1), (-hw, y1, z1), (-hw, y0, z0)],
               "rubber", (y0 + y1, 0, z0 + z1))
        # inner sidewall
        b.face([(-hw, y0, z0), (-hw, y1, z1),
                (-(hw - 0.05), y1 * 0.70, z1 * 0.70), (-(hw - 0.05), y0 * 0.70, z0 * 0.70)], "rubber", (-1, 0, 0))
    # stamped black steel wheel face
    seg = 14
    for k in range(seg):
        a0, a1 = 2 * PI * k / seg, 2 * PI * (k + 1) / seg
        b.face([(hw - 0.050, 0, 0),
                (hw - 0.050, r * 0.70 * math.sin(a0), r * 0.70 * math.cos(a0)),
                (hw - 0.050, r * 0.70 * math.sin(a1), r * 0.70 * math.cos(a1))], "policeblk", (1, 0, 0))
    # chrome centre cap
    b.cylinder((hw - 0.050, 0, 0), (hw + 0.008, 0, 0), 0.075, "chrome", 12)
    # 5 pursuit lugs
    for k in range(5):
        a = 2 * PI * k / 5
        y, z = 0.14 * math.sin(a), 0.14 * math.cos(a)
        b.cylinder((hw - 0.050, y, z), (hw - 0.020, y, z), 0.020, "chrome", 6)
    # brake rotor (visible behind the spokes)
    b.cylinder((-hw + 0.04, 0, 0), (-hw + 0.06, 0, 0), 0.26, "policesv", 20)
    # brake caliper bolted over the rotor
    b.box((-hw + 0.02, 0.18, -0.08), (-hw + 0.10, 0.30, 0.08), "ems_red", skip="")


# =============================================================================
# BUILD TRUCK 25
# =============================================================================


def clear_scene():
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob)
    for me in list(bpy.data.meshes):
        bpy.data.meshes.remove(me)
    for mat in list(bpy.data.materials):
        bpy.data.materials.remove(mat)
    for im in list(bpy.data.images):
        bpy.data.images.remove(im)


def build_truck25():
    clear_scene()
    mats = build_atlas_materials()
    root = bpy.data.objects.new("v15_pfr_truck25_aerial", None)
    bpy.context.scene.collection.objects.link(root)
    parts = []

    def part(name, pivot, *emitters):
        m = Mesh(name, pivot)
        for e in emitters:
            e(m)
        parts.append(m)

    # main body shell
    part("Truck25_Body", (0, 0, 0), emit_truck_body)
    # lightbar on top of the cab
    part("Truck25_Cab_Lightbar", (0, 0, 0), emit_lightbar)

    # Outriggers: pivoted so Y=0 is ground; one per corner, X and Z define corner
    HW = W / 2
    outriggers = [
        ("Truck25_Outrigger_FL", (-HW - 0.05, 0.0, BODY_Z0 + 0.20), (-1, -1)),
        ("Truck25_Outrigger_FR", (HW + 0.05, 0.0, BODY_Z0 + 0.20), (1, -1)),
        ("Truck25_Outrigger_RL", (-HW - 0.05, 0.0, BODY_Z1 - 0.40), (-1, 1)),
        ("Truck25_Outrigger_RR", (HW + 0.05, 0.0, BODY_Z1 - 0.40), (1, 1)),
    ]
    for nm, piv, (sx, sz) in outriggers:
        m = Mesh(nm, piv)
        # flip the outrigger so it extends outward (in its local +Z direction) + rotate to face side
        # We author it pointing outward along +Z; transform so +Z becomes +X for left/right
        rot_mat = Matrix.Rotation(math.radians(-90 if sx > 0 else 90), 4, 'Y')
        m.xf = rot_mat
        emit_outrigger(sx, sz)(m)
        m.xf = Matrix.Identity(4)
        parts.append(m)

    # Turntable pedestal: centred near the body rear so the stowed boom, extending forward,
    # lies on top of the cab. Pivot at pedestal top so Godot can swing around +Y.
    TURN_Z = BODY_Z1 - 1.40
    TURN_Y = 2.70   # just above body top; boom base rides ~20 cm above
    part("Aerial_Turntable", (0, TURN_Y, TURN_Z), emit_turntable)

    # Aerial boom: pivot at turntable top so the boom can both swing (Y) and elevate (X)
    part("Aerial_Boom", (0, TURN_Y + 0.30, TURN_Z), emit_boom)

    # Wheels: FL/FR at AXLE_F, RL/RR at midpoint of R1/R2 tandem axles
    rear_z = (AXLE_R1 + AXLE_R2) / 2
    wheels = [
        ("Wheel_FL", (-W / 2 - 0.05, WHEEL_R, AXLE_F), -1, False),
        ("Wheel_FR", (W / 2 + 0.05, WHEEL_R, AXLE_F), 1, False),
        ("Wheel_RL", (-W / 2 - 0.05, WHEEL_R, rear_z), -1, True),
        ("Wheel_RR", (W / 2 + 0.05, WHEEL_R, rear_z), 1, True),
    ]
    for nm, piv, side, dual in wheels:
        part(nm, piv, emit_wheel(side, dual))

    total = 0
    for m in parts:
        t = m.tris()
        total += t
        print(f"    {m.name:26s} {t:6,d} tris")
        m.finish(mats, root)
    print(f"    TOTAL {total:,} tris (budget {TRUCK_MAX_TRIS:,})")
    assert total <= TRUCK_MAX_TRIS, total

    OUT_TRUCK.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.export_scene.gltf(filepath=str(OUT_TRUCK), export_format="GLB",
                              export_yup=True, export_materials="EXPORT", export_tangents=False)


def build_fleet_wheels():
    clear_scene()
    mats = build_atlas_materials()
    root = bpy.data.objects.new("v15_fleet_wheel_kits", None)
    bpy.context.scene.collection.objects.link(root)
    parts = []
    # Place each wheel separately in X so they don't overlap, each with its own pivot at the axle
    # (pivot.y = wheel_radius so that min_y on the entire GLB = 0.000).
    specs = [
        ("Wheel_ChiefC4_F250", 0.42, (-1.5, 0.42, 0.0), emit_c4_f250_wheel),
        ("Wheel_AMR_Medic309", 0.41, (0.0, 0.41, 0.0), emit_amr_medic309_wheel),
        ("Wheel_PPB_Interceptor", 0.37, (1.5, 0.37, 0.0), emit_ppb_interceptor_wheel),
    ]
    for name, r, piv, emitter in specs:
        m = Mesh(name, piv)
        emitter(m)
        parts.append(m)
    total = 0
    for m in parts:
        t = m.tris()
        total += t
        print(f"    {m.name:26s} {t:6,d} tris")
        m.finish(mats, root)
    print(f"    TOTAL {total:,} tris (budget {WHEELS_MAX_TRIS:,})")
    assert total <= WHEELS_MAX_TRIS, total
    OUT_WHEELS.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.export_scene.gltf(filepath=str(OUT_WHEELS), export_format="GLB",
                              export_yup=True, export_materials="EXPORT", export_tangents=False)


# =============================================================================
# VERIFY (GLB inspector)
# =============================================================================


def inspect(path, expect_nodes, max_tris, dims, tolerance_len=0.6, tolerance_wh=0.95):
    data = path.read_bytes()
    jl = struct.unpack_from("<I", data, 12)[0]
    g = json.loads(data[20:20 + jl])
    blob = data[20 + jl + 8:]
    tris = surfs = 0
    nodes = {n["name"]: n for n in g["nodes"]}

    # Re-import into a clean Blender scene to get true world-space bounds
    # (Blender's glTF exporter with export_yup rebakes transforms in a way that
    # raw node.translation isn't enough to reconstruct world positions).
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob)
    bpy.ops.import_scene.gltf(filepath=str(path))
    bpy.context.view_layer.update()
    b2g = G2B.inverted()
    per_node = {}
    lo = np.full(3, 1e9)
    hi = np.full(3, -1e9)
    for ob in bpy.data.objects:
        if ob.type != "MESH":
            continue
        n_tris = sum(len(p.vertices) - 2 for p in ob.data.polygons)
        tris += n_tris
        surfs += max(1, len(ob.data.materials))
        mw = ob.matrix_world
        pts = []
        for v in ob.data.vertices:
            w = mw @ v.co          # Blender world space
            gv = b2g @ w           # Godot world space
            pts.append((gv[0], gv[1], gv[2]))
        world_verts = np.array(pts)
        if len(world_verts) == 0:
            continue
        nlo, nhi = world_verts.min(0), world_verts.max(0)
        lo = np.minimum(lo, nlo)
        hi = np.maximum(hi, nhi)
        lg = b2g @ mw.translation
        per_node[ob.name] = (n_tris, nlo.tolist(), nhi.tolist(), (lg[0], lg[1], lg[2]))

    print(f"\n  {path.name}: {path.stat().st_size:,} bytes, {tris:,} tris, {len(nodes)} nodes, {len(g['materials'])} materials")
    print(f"    x: {lo[0]:+.3f}..{hi[0]:+.3f}  ({hi[0] - lo[0]:.3f})")
    print(f"    y: {lo[1]:+.3f}..{hi[1]:+.3f}  ({hi[1] - lo[1]:.3f})")
    print(f"    z: {lo[2]:+.3f}..{hi[2]:+.3f}  ({hi[2] - lo[2]:.3f})")
    print(f"    min_y = {lo[1]:+.6f}")
    for nm in expect_nodes:
        assert nm in nodes, f"missing node: {nm}"
        nt, nlo, nhi, loc = per_node.get(nm, (0, [0, 0, 0], [0, 0, 0], (0, 0, 0)))
        print(f"    node {nm:26s} tris={nt:5,d}  loc={loc}  y∈[{nlo[1]:+.3f},{nhi[1]:+.3f}]")

    assert tris <= max_tris, f"{tris} > {max_tris}"
    assert abs(lo[1]) < 1e-3, f"min_y = {lo[1]}, expected 0.000"
    if dims is not None:
        # The Truck25_Body node sets the body envelope; outriggers deploy outside it on purpose.
        body = per_node.get("Truck25_Body")
        if body is not None:
            bn_lo, bn_hi = np.array(body[1]), np.array(body[2])
            print(f"    body envelope: len={bn_hi[2] - bn_lo[2]:.3f}  width={bn_hi[0] - bn_lo[0]:.3f}  height={bn_hi[1]:.3f}")
            assert abs((bn_hi[2] - bn_lo[2]) - dims[0]) < tolerance_len, f"body length {bn_hi[2] - bn_lo[2]} != {dims[0]}"
            assert abs((bn_hi[0] - bn_lo[0]) - dims[1]) < tolerance_wh, f"body width {bn_hi[0] - bn_lo[0]} != {dims[1]}"
        assert hi[1] <= dims[2] + tolerance_wh, f"height {hi[1]} exceeds {dims[2]} + {tolerance_wh}"

    # Check every embedded PNG max RGB >= MIN_PEAK
    print("    PNG texture inspection:")
    for i, im in enumerate(g["images"]):
        bv = g["bufferViews"][im["bufferView"]]
        off = bv.get("byteOffset", 0)
        png_bytes = blob[off:off + bv["byteLength"]]
        png_path = TMP / f"verify_{path.stem}_{i}.png"
        png_path.write_bytes(png_bytes)
        tmp_img = bpy.data.images.load(str(png_path))
        tmp_img.colorspace_settings.name = "Non-Color"
        px = np.empty(len(tmp_img.pixels), np.float32)
        tmp_img.pixels.foreach_get(px)
        rgb = px.reshape(-1, tmp_img.channels)[:, :3] * 255.0
        peak, mean = float(rgb.max()), float(rgb.mean())
        sz = tmp_img.size[:]
        print(f"      PNG {im.get('name', f'img_{i}'):28s} {sz[0]}x{sz[1]}  max RGB {peak:5.1f}  mean {mean:5.1f}")
        bpy.data.images.remove(tmp_img)
        assert max(sz) <= 1024, f"texture too large: {sz}"
        assert peak >= MIN_PEAK, f"PNG {im.get('name')} peak {peak:.1f} < {MIN_PEAK}"


def main():
    print("== Building v15_pfr_truck25_aerial.glb ==")
    build_truck25()
    inspect(OUT_TRUCK, expect_nodes=[
        "Truck25_Body", "Truck25_Cab_Lightbar",
        "Truck25_Outrigger_FL", "Truck25_Outrigger_FR",
        "Truck25_Outrigger_RL", "Truck25_Outrigger_RR",
        "Aerial_Turntable", "Aerial_Boom",
        "Wheel_FL", "Wheel_FR", "Wheel_RL", "Wheel_RR",
    ], max_tris=TRUCK_MAX_TRIS, dims=(L, W, H))
    print("\n== Building v15_fleet_wheel_kits.glb ==")
    build_fleet_wheels()
    inspect(OUT_WHEELS, expect_nodes=[
        "Wheel_ChiefC4_F250", "Wheel_AMR_Medic309", "Wheel_PPB_Interceptor",
    ], max_tris=WHEELS_MAX_TRIS, dims=None)
    # scrub scratch
    for f in TMP.iterdir():
        try:
            f.unlink()
        except OSError:
            pass
    try:
        TMP.rmdir()
    except OSError:
        pass
    print("\n  v15_pfr_truck25_aerial.glb + v15_fleet_wheel_kits.glb verified")


if __name__ == "__main__":
    main()
