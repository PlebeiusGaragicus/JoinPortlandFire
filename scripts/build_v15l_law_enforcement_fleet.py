"""
V15L — PORTLAND LAW ENFORCEMENT FLEET (PPB patrol, PPB SERT BearCat,
                                       MCSO Sheriff SUV, Federal Tactical SUV)
(Blender 5.3 BMesh + NumPy, self-contained; offline sculpting only.)

Run:
  /Applications/Blender.app/Contents/MacOS/Blender --background --python-exit-code 1 \
      --python scripts/build_v15l_law_enforcement_fleet.py

Writes ONLY:
  godot_sim/assets_v4/v15_ppb_interceptor.glb     (PPB Ford Police Interceptor Utility)
  godot_sim/assets_v4/v15_ppb_sert_bearcat.glb    (PPB SERT Lenco BearCat G3)
  godot_sim/assets_v4/v15_mcso_sheriff_suv.glb    (MCSO Patrol SUV)
  godot_sim/assets_v4/v15_federal_tactical_suv.glb(Unmarked Federal Suburban)

Convention: Godot right-handed Y-up, metres. Cab faces -Z, curb side = +X, ground at Y = 0.
Per vehicle exact node set:
  Body, Cab_Lightbar (or Hull_Strobes), Push_Bumper, Strobe_Red, Strobe_Blue,
  Wheel_FL, Wheel_FR, Wheel_RL, Wheel_RR
"""

import json
import math
import shutil
import struct
import tempfile
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "godot_sim/assets_v4"
OUT_PPB = OUT_DIR / "v15_ppb_interceptor.glb"
OUT_BCAT = OUT_DIR / "v15_ppb_sert_bearcat.glb"
OUT_MCSO = OUT_DIR / "v15_mcso_sheriff_suv.glb"
OUT_FED = OUT_DIR / "v15_federal_tactical_suv.glb"

TMP = Path(tempfile.mkdtemp(prefix="v15l_", dir="/tmp"))
PI = math.pi
G2B = Matrix(((1, 0, 0, 0), (0, 0, -1, 0), (0, 1, 0, 0), (0, 0, 0, 1)))

PER_VEH_MAX_TRIS = 12000
MIN_PEAK = 230


def hex3(s):
    return tuple(int(s[i:i + 2], 16) / 255 for i in (1, 3, 5))


# Palette
JET_BLACK      = hex3("#0A0B0D")
CRISP_WHITE    = hex3("#F6F8FA")
POLICE_GOLD    = hex3("#E8C24B")
POLICE_BLUE    = hex3("#1B3FAF")
OBSIDIAN       = hex3("#0E1012")
MATTE_BLACK    = hex3("#14171A")
FOREST_GREEN   = hex3("#154A2A")
METAL_GOLD     = hex3("#C9A049")
CHROME         = hex3("#D8DCE2")
STEEL          = (0.62, 0.64, 0.66)
DARK_STEEL     = (0.26, 0.28, 0.30)
HEAVY_STEEL    = hex3("#3B4046")
RUBBER         = (0.072, 0.078, 0.082)
AMBER          = hex3("#FFA617")
RED_LENS       = hex3("#E31623")
BLUE_LENS      = hex3("#1F5BE8")
CLEAR_LENS     = hex3("#EEF3FA")
GLASS_TINT     = (0.14, 0.18, 0.22)
GLASS_LIMO     = (0.06, 0.07, 0.09)
SILVER_TRIM    = hex3("#B8BDC4")
BRASS          = hex3("#B38B3A")

# =============================================================================
# TEXTURES
# =============================================================================


def packed_image(name, rgb, non_color):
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


# 8x8 grid of 128 px swatches: (col, row, rgb, rough, metal, emit)
SWATCH = {
    "jet":       (0, 0, JET_BLACK,    0.16, 0.10, 0.0),
    "white":     (1, 0, CRISP_WHITE,  0.22, 0.02, 0.0),
    "gold":      (2, 0, POLICE_GOLD,  0.26, 0.75, 0.12),
    "blue":      (3, 0, POLICE_BLUE,  0.26, 0.10, 0.0),
    "obsidian":  (4, 0, OBSIDIAN,     0.14, 0.08, 0.0),
    "matte":     (5, 0, MATTE_BLACK,  0.52, 0.06, 0.0),
    "chrome":    (6, 0, CHROME,       0.08, 1.00, 0.0),
    "steel":     (7, 0, STEEL,        0.32, 0.85, 0.0),
    "dsteel":    (0, 1, DARK_STEEL,   0.40, 0.55, 0.0),
    "hsteel":    (1, 1, HEAVY_STEEL,  0.44, 0.60, 0.0),
    "rubber":    (2, 1, RUBBER,       0.88, 0.00, 0.0),
    "amber":     (3, 1, AMBER,        0.22, 0.05, 0.65),
    "redlens":   (4, 1, RED_LENS,     0.12, 0.05, 0.75),
    "bluelens":  (5, 1, BLUE_LENS,    0.12, 0.05, 0.75),
    "clear":     (6, 1, CLEAR_LENS,   0.10, 0.10, 0.55),
    "glass":     (7, 1, GLASS_TINT,   0.05, 0.30, 0.03),
    "limo":      (0, 2, GLASS_LIMO,   0.06, 0.40, 0.02),
    "green":     (1, 2, FOREST_GREEN, 0.26, 0.20, 0.0),
    "mgold":     (2, 2, METAL_GOLD,   0.26, 0.85, 0.08),
    "silver":    (3, 2, SILVER_TRIM,  0.22, 0.70, 0.0),
    "brass":     (4, 2, BRASS,        0.32, 0.75, 0.05),
    "plate":     (5, 2, (0.72, 0.74, 0.76), 0.40, 0.60, 0.0),
    "blackpaint":(6, 2, hex3("#1A1D21"), 0.24, 0.04, 0.0),
    "carbon":    (7, 2, hex3("#23262A"), 0.38, 0.12, 0.0),
}


def atlas():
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
    # Guarantee peak RGB >= 230 in each embedded PNG via a bright reference bar.
    alb[960:1024, 0:1024] = (1.0, 1.0, 1.0)
    alb[896:960, 0:1024] = np.clip(np.array(POLICE_GOLD) * 1.25, 0, 1)
    emi[960:1024, 0:1024] = (1.0, 1.0, 1.0)
    orm[960:1024, 0:1024] = (1.0, 0.22, 0.02)
    return alb, orm, emi


def normal_map(n=1024):
    img = np.ones((n, n, 3), np.float32) * (0.5, 0.5, 1.0)
    img[0:64, 0:64] = (1.0, 1.0, 1.0)
    return img


def build_atlas_materials():
    alb, orm, emi = atlas()
    nrm = normal_map()
    images = {
        "albedo": packed_image("v15l_fleet_albedo", alb, False),
        "orm": packed_image("v15l_fleet_orm", orm, True),
        "emission": packed_image("v15l_fleet_emission", emi, False),
        "normal": packed_image("v15l_fleet_normal", nrm, True),
    }
    m = bpy.data.materials.new("LeoFleetAtlas")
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
# MESH BUILDER (authored in Godot space; transformed to Blender on finish())
# =============================================================================


class Mesh:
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
        c, r = SWATCH[key][:2]
        x0, y0, span = c * 128 + 32, r * 128 + 32, 64
        return x0, y0, span

    def face(self, pts, key, facing=None):
        p = [self.xf @ Vector(q) for q in pts]
        if facing is not None:
            n = (p[1] - p[0]).cross(p[2] - p[0])
            if n.length < 1e-10 and len(p) > 3:
                n = (p[2] - p[0]).cross(p[3] - p[0])
            if n.dot(self.xf.to_3x3() @ Vector(facing)) < 0:
                p = p[::-1]
        x0, y0, span = self._uv(key)
        pa = np.array([[q.x, q.y, q.z] for q in p])
        nrm = np.cross(pa[1] - pa[0], pa[2] - pa[0])
        ax = int(np.argmax(np.abs(nrm)))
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

    def cylinder(self, center_lo, center_hi, r, key, segs=16):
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

    def tube(self, pts, r, key, segs=8):
        p = [Vector(q) for q in pts]
        n = len(p)
        if n < 2:
            return
        rings = []
        up = None
        for i in range(n):
            a = p[i - 1] if i > 0 else p[i]
            b = p[i + 1] if i < n - 1 else p[i]
            d = (b - a)
            if d.length < 1e-9:
                d = Vector((0, 0, 1))
            d = d.normalized()
            up = d.orthogonal().normalized() if up is None else (up - d * up.dot(d)).normalized()
            w = d.cross(up)
            rings.append([p[i] + (up * math.cos(t) + w * math.sin(t)) * r for t in (2 * PI * j / segs for j in range(segs))])
        for i in range(n - 1):
            A, B = rings[i], rings[i + 1]
            for j in range(segs):
                k = (j + 1) % segs
                self.face([A[j], A[k], B[k], B[j]], key, None)
        self.face(rings[0], key, None)
        self.face(rings[-1], key, None)

    def tris(self):
        return sum(len(f) - 2 for f in self.f)

    def finish(self, materials, root):
        bm = bmesh.new()
        uvl = bm.loops.layers.uv.new("UVMap")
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
# SHARED HELPERS
# =============================================================================


def wheel_mesh(side, hw, r, face_key, segs=24, lug_count=5, disc_key="chrome"):
    """Return an emitter that builds one wheel centred on the axle.
    side in {-1, +1}, hw = half tire-width, r = tire radius."""
    def go(b):
        for k in range(segs):
            a0 = 2 * PI * k / segs
            a1 = 2 * PI * (k + 1) / segs
            y0, z0 = r * math.sin(a0), r * math.cos(a0)
            y1, z1 = r * math.sin(a1), r * math.cos(a1)
            b.face([(side * hw, y0, z0), (side * hw, y1, z1),
                    (side * (hw - 0.04), y1 * 0.72, z1 * 0.72),
                    (side * (hw - 0.04), y0 * 0.72, z0 * 0.72)], "rubber", (side, 0, 0))
            b.face([(side * hw, y0, z0), (side * hw, y1, z1),
                    (-side * hw, y1, z1), (-side * hw, y0, z0)], "rubber", (y0 + y1, 0, z0 + z1))
            b.face([(-side * hw, y0, z0), (-side * hw, y1, z1),
                    (-side * (hw - 0.04), y1 * 0.72, z1 * 0.72),
                    (-side * (hw - 0.04), y0 * 0.72, z0 * 0.72)], "rubber", (-side, 0, 0))
        fseg = 14
        for k in range(fseg):
            a0 = 2 * PI * k / fseg
            a1 = 2 * PI * (k + 1) / fseg
            b.face([(side * (hw - 0.05), 0, 0),
                    (side * (hw - 0.05), r * 0.72 * math.sin(a0), r * 0.72 * math.cos(a0)),
                    (side * (hw - 0.05), r * 0.72 * math.sin(a1), r * 0.72 * math.cos(a1))], face_key, (side, 0, 0))
        for k in range(lug_count):
            a = 2 * PI * k / lug_count
            y, z = 0.16 * math.sin(a), 0.16 * math.cos(a)
            b.cylinder((side * (hw - 0.050), y, z), (side * (hw - 0.020), y, z), 0.020, disc_key, 6)
        b.cylinder((side * (hw - 0.050), 0, 0), (side * (hw + 0.005), 0, 0), 0.08, disc_key, 12)
    return go


# =============================================================================
# 1) PPB FORD POLICE INTERCEPTOR UTILITY — 5.05 x 2.00 x 1.88 m
# =============================================================================

PPB_L, PPB_W, PPB_H = 5.05, 2.00, 1.88
PPB_WHEEL_R = 0.38
PPB_AXLE_F = -PPB_L / 2 + 1.00
PPB_AXLE_R = PPB_L / 2 - 1.00


def emit_ppb_body(b):
    HW = PPB_W / 2
    body_y0 = PPB_WHEEL_R + 0.14
    hood_y = 1.20
    roof_y = 1.78
    belt_y = 1.40
    # Hood: jet black forward section
    hood_z0, hood_z1 = -PPB_L / 2 + 0.05, -PPB_L / 2 + 1.70
    b.box((-HW * 0.96, body_y0, hood_z0), (HW * 0.96, hood_y, hood_z1), "jet", skip="-z")
    # Front nose/grille slope
    b.face([(-HW * 0.96, body_y0, hood_z0), (HW * 0.96, body_y0, hood_z0),
            (HW * 0.90, hood_y * 0.96, hood_z0 - 0.10), (-HW * 0.90, hood_y * 0.96, hood_z0 - 0.10)], "jet", (0, 0, -1))
    # Front windshield (tinted)
    b.face([(-HW * 0.92, hood_y, hood_z1), (HW * 0.92, hood_y, hood_z1),
            (HW * 0.86, roof_y, hood_z1 + 0.80), (-HW * 0.86, roof_y, hood_z1 + 0.80)], "glass", (0, 1, -1))
    # Doors (left and right): crisp white
    door_z0, door_z1 = hood_z1, PPB_L / 2 - 1.40
    for s in (-1, 1):
        b.box((s * HW - s * 0.002, body_y0, door_z0), (s * HW + s * 0.004, roof_y - 0.02, door_z1), "white", skip="")
        # Side window glass
        b.face([(s * HW + s * 0.006, belt_y, door_z0 + 0.10), (s * HW + s * 0.006, belt_y, door_z1 - 0.10),
                (s * HW + s * 0.006, roof_y - 0.08, door_z1 - 0.22), (s * HW + s * 0.006, roof_y - 0.08, door_z0 + 0.22)], "glass", (s, 0, 0))
        # PORTLAND POLICE blue stripe + gold-trimmed shield decal on doors
        b.face([(s * (HW + 0.010), belt_y - 0.05, door_z0 + 0.10), (s * (HW + 0.010), belt_y - 0.05, door_z1 - 0.10),
                (s * (HW + 0.010), belt_y + 0.12, door_z1 - 0.10), (s * (HW + 0.010), belt_y + 0.12, door_z0 + 0.10)], "blue", (s, 0, 0))
        # Gold "PORTLAND POLICE" stripe above blue
        b.face([(s * (HW + 0.012), belt_y + 0.13, door_z0 + 0.20), (s * (HW + 0.012), belt_y + 0.13, door_z1 - 0.20),
                (s * (HW + 0.012), belt_y + 0.20, door_z1 - 0.20), (s * (HW + 0.012), belt_y + 0.20, door_z0 + 0.20)], "gold", (s, 0, 0))
        # Police shield on front door (blue with gold trim)
        b.face([(s * (HW + 0.014), 0.90, door_z0 + 0.40), (s * (HW + 0.014), 0.90, door_z0 + 0.88),
                (s * (HW + 0.014), 1.30, door_z0 + 0.88), (s * (HW + 0.014), 1.30, door_z0 + 0.40)], "gold", (s, 0, 0))
        b.face([(s * (HW + 0.016), 0.94, door_z0 + 0.44), (s * (HW + 0.016), 0.94, door_z0 + 0.84),
                (s * (HW + 0.016), 1.26, door_z0 + 0.84), (s * (HW + 0.016), 1.26, door_z0 + 0.44)], "blue", (s, 0, 0))
        # Rear fender "911" gold badge
        b.face([(s * (HW + 0.010), belt_y + 0.10, PPB_L / 2 - 0.80), (s * (HW + 0.010), belt_y + 0.10, PPB_L / 2 - 0.45),
                (s * (HW + 0.010), belt_y + 0.22, PPB_L / 2 - 0.45), (s * (HW + 0.010), belt_y + 0.22, PPB_L / 2 - 0.80)], "gold", (s, 0, 0))
    # Roof: jet black
    b.box((-HW * 0.96, roof_y - 0.04, hood_z1 + 0.20), (HW * 0.96, roof_y, PPB_L / 2 - 1.25), "jet", skip="-y")
    # Rear quarter panels: jet black
    b.box((-HW * 0.96, body_y0, door_z1), (HW * 0.96, roof_y - 0.10, PPB_L / 2 - 0.20), "jet", skip="-z")
    # Rear window
    b.face([(-HW * 0.88, belt_y + 0.05, PPB_L / 2 - 0.40), (HW * 0.88, belt_y + 0.05, PPB_L / 2 - 0.40),
            (HW * 0.82, roof_y - 0.08, PPB_L / 2 - 0.90), (-HW * 0.82, roof_y - 0.08, PPB_L / 2 - 0.90)], "glass", (0, 1, 1))
    # Rear liftgate
    b.face([(-HW * 0.92, body_y0 + 0.20, PPB_L / 2 - 0.16), (HW * 0.92, body_y0 + 0.20, PPB_L / 2 - 0.16),
            (HW * 0.92, belt_y + 0.04, PPB_L / 2 - 0.16), (-HW * 0.92, belt_y + 0.04, PPB_L / 2 - 0.16)], "jet", (0, 0, 1))
    # Rear tail lamps
    for s in (-1, 1):
        b.box((s * HW * 0.80 - 0.10, belt_y - 0.10, PPB_L / 2 - 0.18), (s * HW * 0.80 + 0.10, belt_y + 0.02, PPB_L / 2 - 0.12), "redlens", skip="-z")
    # Rocker panel / underbody
    b.box((-HW * 0.94, body_y0 - 0.06, hood_z0 + 0.20), (HW * 0.94, body_y0 + 0.02, PPB_L / 2 - 0.20), "matte", skip="+y")
    # Headlights
    for s in (-1, 1):
        b.box((s * HW * 0.80 - 0.10, 0.88, hood_z0 - 0.02), (s * HW * 0.80 + 0.10, 1.02, hood_z0 + 0.04), "clear", skip="+z")
    # Mirrors
    for s in (-1, 1):
        b.box((s * HW * 1.02, belt_y + 0.04, door_z0 - 0.06), (s * HW * 1.18, belt_y + 0.20, door_z0 + 0.14), "jet", skip="")
    # Twin A-pillar searchlight spotlights (black barrel + chrome lens)
    for s in (-1, 1):
        b.cylinder((s * HW * 0.80, roof_y - 0.12, hood_z1 + 0.04),
                   (s * HW * 0.80, roof_y + 0.10, hood_z1 + 0.04), 0.06, "jet", 10)
        b.cylinder((s * HW * 0.80, roof_y + 0.10, hood_z1 + 0.04),
                   (s * HW * 0.80, roof_y + 0.16, hood_z1 + 0.04), 0.07, "chrome", 10)


def emit_ppb_lightbar(b):
    HW = PPB_W / 2
    roof_y = 1.78
    lb_z0, lb_z1 = -0.42, 0.42
    # Whelen Legacy low-profile housing (black base with domes)
    b.box((-HW * 0.82, roof_y, lb_z0), (HW * 0.82, roof_y + 0.06, lb_z1), "jet", skip="-y")
    # Clear alley/takedown LEDs across middle
    b.box((-HW * 0.80, roof_y + 0.06, lb_z0 + 0.12), (HW * 0.80, roof_y + 0.10, lb_z1 - 0.12), "clear", skip="-y")


def emit_ppb_strobe_red(b):
    HW = PPB_W / 2
    roof_y = 1.78
    # Red LED segments of the Whelen bar (alternating halves)
    for s in (-1, 1):
        b.box((s * HW * 0.80 - 0.26, roof_y + 0.06, -0.24), (s * HW * 0.80 - 0.02, roof_y + 0.11, 0.08), "redlens", skip="-y")
    # Front grille red strobes (integrated in Setina PIT bumper zone)
    for s in (-1, 1):
        b.box((s * 0.42 - 0.09, 1.02, -PPB_L / 2 - 0.02), (s * 0.42 + 0.09, 1.12, -PPB_L / 2 + 0.03), "redlens", skip="+z")
    # Rear liftgate red LED
    b.box((-HW * 0.40, 1.30, PPB_L / 2 - 0.14), (HW * 0.40, 1.38, PPB_L / 2 - 0.10), "redlens", skip="-z")


def emit_ppb_strobe_blue(b):
    HW = PPB_W / 2
    roof_y = 1.78
    for s in (-1, 1):
        b.box((s * HW * 0.80 + 0.02, roof_y + 0.06, -0.24), (s * HW * 0.80 + 0.26, roof_y + 0.11, 0.08), "bluelens", skip="-y")
    # Front grille blue strobes
    for s in (-1, 1):
        b.box((s * 0.14 - 0.09, 1.02, -PPB_L / 2 - 0.02), (s * 0.14 + 0.09, 1.12, -PPB_L / 2 + 0.03), "bluelens", skip="+z")
    # Rear liftgate blue LED
    b.box((-HW * 0.40, 1.38, PPB_L / 2 - 0.14), (HW * 0.40, 1.46, PPB_L / 2 - 0.10), "bluelens", skip="-z")


def emit_ppb_push_bumper(b):
    HW = PPB_W / 2
    # Setina PIT heavy black steel push-bumper
    z_out = -PPB_L / 2 - 0.22
    z_in = -PPB_L / 2 + 0.02
    b.box((-HW * 1.00, 0.38, z_out), (HW * 1.00, 0.62, z_in), "matte", skip="")
    # Vertical wrap guards
    for s in (-1, 1):
        b.box((s * HW * 0.42 - 0.04, 0.38, z_out), (s * HW * 0.42 + 0.04, 1.20, z_out + 0.10), "matte", skip="")
        b.box((s * HW * 0.78 - 0.04, 0.38, z_out), (s * HW * 0.78 + 0.04, 1.00, z_out + 0.10), "matte", skip="")
    # Cross-bars
    b.box((-HW * 0.82, 0.78, z_out), (HW * 0.82, 0.88, z_out + 0.08), "matte", skip="")


# =============================================================================
# 2) PPB SERT LENCO BEARCAT G3 — 6.45 x 2.44 x 2.52 m
# =============================================================================

BC_L, BC_W, BC_H = 6.45, 2.44, 2.52
BC_WHEEL_R = 0.50
BC_AXLE_F = -BC_L / 2 + 1.30
BC_AXLE_R = BC_L / 2 - 1.20


def emit_bcat_hull(b):
    HW = BC_W / 2
    body_y0 = BC_WHEEL_R + 0.18
    roof_y = 2.40
    # Angular faceted armored hull (matte obsidian black)
    # Hood (sloped down toward nose)
    hood_z0, hood_z1 = -BC_L / 2 + 0.05, -BC_L / 2 + 1.80
    b.box((-HW * 0.94, body_y0, hood_z0 + 0.20), (HW * 0.94, 1.40, hood_z1), "obsidian", skip="-z")
    # Louvered sloped front hood face
    b.face([(-HW * 0.94, body_y0, hood_z0 + 0.20), (HW * 0.94, body_y0, hood_z0 + 0.20),
            (HW * 0.90, 1.40, hood_z0 + 0.60), (-HW * 0.90, 1.40, hood_z0 + 0.60)], "obsidian", (0, 1, -1))
    # Louver slats on hood
    for k in range(5):
        z = hood_z0 + 0.22 + k * 0.08
        b.box((-HW * 0.80, 1.42, z), (HW * 0.80, 1.44, z + 0.03), "matte", skip="")
    # Vertical armored front plate
    b.face([(-HW * 0.94, body_y0, hood_z0 + 0.20), (HW * 0.94, body_y0, hood_z0 + 0.20),
            (HW * 0.94, 2.10, hood_z0 + 0.05), (-HW * 0.94, 2.10, hood_z0 + 0.05)], "obsidian", (0, 0, -1))
    # Narrow ballistic windshield viewport
    b.face([(-HW * 0.70, 1.70, hood_z1 - 0.20), (HW * 0.70, 1.70, hood_z1 - 0.20),
            (HW * 0.62, 2.10, hood_z1 - 0.40), (-HW * 0.62, 2.10, hood_z1 - 0.40)], "limo", (0, 1, -1))
    # Slabs: main armored cab body
    cab_z0, cab_z1 = hood_z1 - 0.20, BC_L / 2 - 0.10
    b.box((-HW * 0.98, body_y0, cab_z0), (HW * 0.98, roof_y, cab_z1), "obsidian", skip="-z")
    # Angled upper side bevel (faceted)
    for s in (-1, 1):
        b.face([(s * HW * 0.98, roof_y, cab_z0 + 0.10), (s * HW * 0.98, roof_y, cab_z1 - 0.10),
                (s * HW * 0.76, roof_y + 0.06, cab_z1 - 0.10), (s * HW * 0.76, roof_y + 0.06, cab_z0 + 0.10)], "obsidian", (s, 1, 0))
    # Roof top (slightly narrower/inset)
    b.face([(-HW * 0.80, roof_y + 0.06, cab_z0 + 0.10), (HW * 0.80, roof_y + 0.06, cab_z0 + 0.10),
            (HW * 0.80, roof_y + 0.06, cab_z1 - 0.10), (-HW * 0.80, roof_y + 0.06, cab_z1 - 0.10)], "obsidian", (0, 1, 0))
    # Narrow armored side viewports (driver/passenger)
    for s in (-1, 1):
        b.face([(s * (HW * 0.98 + 0.003), 1.80, hood_z1 + 0.05), (s * (HW * 0.98 + 0.003), 1.80, hood_z1 + 0.80),
                (s * (HW * 0.98 + 0.003), 2.10, hood_z1 + 0.80), (s * (HW * 0.98 + 0.003), 2.10, hood_z1 + 0.05)], "limo", (s, 0, 0))
        # Rear side narrow viewport
        b.face([(s * (HW * 0.98 + 0.003), 1.80, cab_z1 - 2.40), (s * (HW * 0.98 + 0.003), 1.80, cab_z1 - 1.50),
                (s * (HW * 0.98 + 0.003), 2.10, cab_z1 - 1.50), (s * (HW * 0.98 + 0.003), 2.10, cab_z1 - 2.40)], "limo", (s, 0, 0))
        # Circular side gunports (cylinder caps flush with hull)
        for zg in (cab_z1 - 2.80, cab_z1 - 0.90):
            b.cylinder((s * (HW * 0.98 + 0.004), 1.50, zg), (s * (HW * 0.98 + 0.020), 1.50, zg), 0.07, "matte", 10)
            b.cylinder((s * (HW * 0.98 + 0.004), 1.50, zg), (s * (HW * 0.98 + 0.020), 1.50, zg), 0.04, "jet", 10)
        # PORTLAND POLICE stencil (white)
        b.face([(s * (HW * 0.98 + 0.006), 1.20, cab_z0 + 0.40), (s * (HW * 0.98 + 0.006), 1.20, cab_z0 + 1.80),
                (s * (HW * 0.98 + 0.006), 1.34, cab_z0 + 1.80), (s * (HW * 0.98 + 0.006), 1.34, cab_z0 + 0.40)], "white", (s, 0, 0))
        # SERT stencil (silver)
        b.face([(s * (HW * 0.98 + 0.006), 1.20, cab_z1 - 1.30), (s * (HW * 0.98 + 0.006), 1.20, cab_z1 - 0.40),
                (s * (HW * 0.98 + 0.006), 1.34, cab_z1 - 0.40), (s * (HW * 0.98 + 0.006), 1.34, cab_z1 - 1.30)], "silver", (s, 0, 0))
        # Running boards
        b.box((s * HW * 0.98, body_y0 - 0.20, hood_z1), (s * HW * 1.08, body_y0 - 0.10, cab_z1 - 0.20), "hsteel", skip="")
        # Full-length side grab rails
        b.cylinder((s * HW * 1.04, 1.88, hood_z1 + 0.10), (s * HW * 1.04, 1.88, cab_z1 - 0.40), 0.018, "hsteel", 8)
        b.cylinder((s * HW * 1.04, 1.04, hood_z1 + 0.10), (s * HW * 1.04, 1.04, cab_z1 - 0.40), 0.018, "hsteel", 8)
    # Roof grab rails
    for s in (-1, 1):
        b.cylinder((s * HW * 0.72, roof_y + 0.14, cab_z0 + 0.20), (s * HW * 0.72, roof_y + 0.14, cab_z1 - 0.20), 0.020, "hsteel", 8)
    # Circular roof turret hatch
    b.cylinder((0.0, roof_y + 0.06, -0.20), (0.0, roof_y + 0.20, -0.20), 0.38, "matte", 16)
    b.cylinder((0.0, roof_y + 0.20, -0.20), (0.0, roof_y + 0.24, -0.20), 0.40, "hsteel", 16)
    # Rear armored doors (twin)
    for s in (-1, 1):
        b.face([(s * 0.04, body_y0, cab_z1 + 0.002), (s * HW * 0.90, body_y0, cab_z1 + 0.002),
                (s * HW * 0.90, roof_y - 0.05, cab_z1 + 0.002), (s * 0.04, roof_y - 0.05, cab_z1 + 0.002)], "obsidian", (0, 0, 1))
        # Door handle (vertical bar)
        b.cylinder((s * 0.18, 1.40, cab_z1 + 0.006), (s * 0.18, 1.90, cab_z1 + 0.006), 0.020, "hsteel", 6)
    # Rear step bumper
    b.box((-HW * 0.80, 0.10, cab_z1), (HW * 0.80, 0.34, cab_z1 + 0.22), "hsteel", skip="")
    # Underbody
    b.box((-HW * 0.92, body_y0 - 0.26, hood_z0 + 0.20), (HW * 0.92, body_y0 - 0.14, cab_z1 - 0.20), "matte", skip="+y")
    # Headlights recessed
    for s in (-1, 1):
        b.box((s * HW * 0.82 - 0.12, 1.20, hood_z0 + 0.08), (s * HW * 0.82 + 0.12, 1.36, hood_z0 + 0.14), "clear", skip="-z")


def emit_bcat_push_bumper(b):
    HW = BC_W / 2
    z_out = -BC_L / 2 - 0.26
    z_in = -BC_L / 2 + 0.02
    # Heavy steel battering-ram push bumper
    b.box((-HW * 1.00, 0.54, z_out), (HW * 1.00, 1.14, z_in), "hsteel", skip="")
    # Winch fairlead (center)
    b.box((-0.18, 0.74, z_out - 0.08), (0.18, 0.94, z_out + 0.02), "hsteel", skip="")
    b.cylinder((-0.10, 0.84, z_out - 0.06), (0.10, 0.84, z_out - 0.06), 0.04, "steel", 10)
    # Side ram vertical guards
    for s in (-1, 1):
        b.box((s * HW * 0.80 - 0.06, 0.54, z_out), (s * HW * 0.80 + 0.06, 1.70, z_out + 0.12), "hsteel", skip="")


def emit_bcat_strobe_red(b):
    HW = BC_W / 2
    roof_y = 2.40
    # Red perimeter tactical LED pods on corners of roof
    for s in (-1, 1):
        b.box((s * HW * 0.78 - 0.14, roof_y + 0.08, -BC_L / 2 + 0.30),
              (s * HW * 0.78 + 0.02, roof_y + 0.18, -BC_L / 2 + 0.60), "redlens", skip="-y")
        b.box((s * HW * 0.78 - 0.14, roof_y + 0.08, BC_L / 2 - 0.60),
              (s * HW * 0.78 + 0.02, roof_y + 0.18, BC_L / 2 - 0.30), "redlens", skip="-y")


def emit_bcat_strobe_blue(b):
    HW = BC_W / 2
    roof_y = 2.40
    for s in (-1, 1):
        b.box((s * HW * 0.78 + 0.02, roof_y + 0.08, -BC_L / 2 + 0.30),
              (s * HW * 0.78 + 0.18, roof_y + 0.18, -BC_L / 2 + 0.60), "bluelens", skip="-y")
        b.box((s * HW * 0.78 + 0.02, roof_y + 0.08, BC_L / 2 - 0.60),
              (s * HW * 0.78 + 0.18, roof_y + 0.18, BC_L / 2 - 0.30), "bluelens", skip="-y")


# =============================================================================
# 3) MCSO SHERIFF SUV — 5.15 x 2.02 x 1.92 m
# =============================================================================

MCSO_L, MCSO_W, MCSO_H = 5.15, 2.02, 1.92
MCSO_WHEEL_R = 0.39
MCSO_AXLE_F = -MCSO_L / 2 + 1.02
MCSO_AXLE_R = MCSO_L / 2 - 1.02


def emit_mcso_body(b):
    HW = MCSO_W / 2
    body_y0 = MCSO_WHEEL_R + 0.14
    roof_y = 1.82
    belt_y = 1.40
    # Gloss white body
    hood_z0, hood_z1 = -MCSO_L / 2 + 0.05, -MCSO_L / 2 + 1.70
    b.box((-HW * 0.96, body_y0, hood_z0), (HW * 0.96, 1.22, hood_z1), "white", skip="-z")
    # Nose slope
    b.face([(-HW * 0.96, body_y0, hood_z0), (HW * 0.96, body_y0, hood_z0),
            (HW * 0.90, 1.20, hood_z0 - 0.12), (-HW * 0.90, 1.20, hood_z0 - 0.12)], "white", (0, 0, -1))
    # Chrome grille
    b.box((-HW * 0.72, 0.82, hood_z0 - 0.06), (HW * 0.72, 1.18, hood_z0 + 0.02), "chrome", skip="-z")
    # Windshield
    b.face([(-HW * 0.92, 1.22, hood_z1), (HW * 0.92, 1.22, hood_z1),
            (HW * 0.86, roof_y, hood_z1 + 0.80), (-HW * 0.86, roof_y, hood_z1 + 0.80)], "glass", (0, 1, -1))
    door_z0, door_z1 = hood_z1, MCSO_L / 2 - 1.40
    for s in (-1, 1):
        b.box((s * HW - s * 0.002, body_y0, door_z0), (s * HW + s * 0.004, roof_y - 0.02, door_z1), "white", skip="")
        # Side window glass
        b.face([(s * HW + s * 0.006, belt_y, door_z0 + 0.10), (s * HW + s * 0.006, belt_y, door_z1 - 0.10),
                (s * HW + s * 0.006, roof_y - 0.08, door_z1 - 0.22), (s * HW + s * 0.006, roof_y - 0.08, door_z0 + 0.22)], "glass", (s, 0, 0))
        # Forest green lower stripe
        b.face([(s * (HW + 0.010), 0.78, hood_z1 - 0.20), (s * (HW + 0.010), 0.78, MCSO_L / 2 - 0.40),
                (s * (HW + 0.010), 0.94, MCSO_L / 2 - 0.40), (s * (HW + 0.010), 0.94, hood_z1 - 0.20)], "green", (s, 0, 0))
        # Metallic gold upper stripe
        b.face([(s * (HW + 0.012), 0.96, hood_z1 - 0.20), (s * (HW + 0.012), 0.96, MCSO_L / 2 - 0.40),
                (s * (HW + 0.012), 1.02, MCSO_L / 2 - 0.40), (s * (HW + 0.012), 1.02, hood_z1 - 0.20)], "mgold", (s, 0, 0))
        # "MULTNOMAH COUNTY SHERIFF" green lettering band
        b.face([(s * (HW + 0.014), belt_y - 0.05, door_z0 + 0.20), (s * (HW + 0.014), belt_y - 0.05, door_z1 - 0.20),
                (s * (HW + 0.014), belt_y + 0.10, door_z1 - 0.20), (s * (HW + 0.014), belt_y + 0.10, door_z0 + 0.20)], "green", (s, 0, 0))
        # 6-point sheriff star (gold diamond) on front door
        b.face([(s * (HW + 0.016), 1.00, door_z0 + 0.60), (s * (HW + 0.016), 0.72, door_z0 + 0.80),
                (s * (HW + 0.016), 1.00, door_z0 + 1.00), (s * (HW + 0.016), 1.28, door_z0 + 0.80)], "mgold", (s, 0, 0))
    # Roof (white)
    b.box((-HW * 0.96, roof_y - 0.04, hood_z1 + 0.20), (HW * 0.96, roof_y, MCSO_L / 2 - 1.25), "white", skip="-y")
    # Rear quarter/cargo section
    b.box((-HW * 0.96, body_y0, door_z1), (HW * 0.96, roof_y - 0.10, MCSO_L / 2 - 0.20), "white", skip="-z")
    # Rear window
    b.face([(-HW * 0.88, belt_y + 0.05, MCSO_L / 2 - 0.40), (HW * 0.88, belt_y + 0.05, MCSO_L / 2 - 0.40),
            (HW * 0.82, roof_y - 0.08, MCSO_L / 2 - 0.90), (-HW * 0.82, roof_y - 0.08, MCSO_L / 2 - 0.90)], "glass", (0, 1, 1))
    # Liftgate
    b.face([(-HW * 0.92, body_y0 + 0.20, MCSO_L / 2 - 0.18), (HW * 0.92, body_y0 + 0.20, MCSO_L / 2 - 0.18),
            (HW * 0.92, belt_y + 0.04, MCSO_L / 2 - 0.18), (-HW * 0.92, belt_y + 0.04, MCSO_L / 2 - 0.18)], "white", (0, 0, 1))
    # Rear tail lamps
    for s in (-1, 1):
        b.box((s * HW * 0.80 - 0.10, belt_y - 0.10, MCSO_L / 2 - 0.20), (s * HW * 0.80 + 0.10, belt_y + 0.02, MCSO_L / 2 - 0.14), "redlens", skip="-z")
    # Rocker panel
    b.box((-HW * 0.94, body_y0 - 0.06, hood_z0 + 0.20), (HW * 0.94, body_y0 + 0.02, MCSO_L / 2 - 0.20), "matte", skip="+y")
    # Headlights
    for s in (-1, 1):
        b.box((s * HW * 0.80 - 0.10, 0.92, hood_z0 - 0.02), (s * HW * 0.80 + 0.10, 1.06, hood_z0 + 0.04), "clear", skip="+z")
    # Mirrors
    for s in (-1, 1):
        b.box((s * HW * 1.02, belt_y + 0.04, door_z0 - 0.06), (s * HW * 1.18, belt_y + 0.20, door_z0 + 0.14), "white", skip="")
    # A-pillar spotlight (driver side accent)
    b.cylinder((-HW * 0.80, roof_y - 0.12, hood_z1 + 0.04), (-HW * 0.80, roof_y + 0.14, hood_z1 + 0.04), 0.06, "chrome", 10)
    # Roof antennas
    b.cylinder((0.0, roof_y, -0.10), (0.0, roof_y + 0.34, -0.10), 0.010, "matte", 6)
    b.cylinder((-0.20, roof_y, -0.10), (-0.20, roof_y + 0.22, -0.10), 0.010, "matte", 6)


def emit_mcso_lightbar(b):
    HW = MCSO_W / 2
    roof_y = 1.82
    # Whelen Liberty II lightbar
    b.box((-HW * 0.82, roof_y, -0.42), (HW * 0.82, roof_y + 0.08, 0.42), "jet", skip="-y")
    b.box((-HW * 0.80, roof_y + 0.08, -0.30), (HW * 0.80, roof_y + 0.12, 0.30), "clear", skip="-y")


def emit_mcso_strobe_red(b):
    HW = MCSO_W / 2
    roof_y = 1.82
    for s in (-1, 1):
        b.box((s * HW * 0.80 - 0.28, roof_y + 0.08, -0.22), (s * HW * 0.80 - 0.04, roof_y + 0.14, 0.04), "redlens", skip="-y")
    for s in (-1, 1):
        b.box((s * 0.20 - 0.09, 1.00, -MCSO_L / 2 - 0.02), (s * 0.20 + 0.09, 1.10, -MCSO_L / 2 + 0.03), "redlens", skip="+z")


def emit_mcso_strobe_blue(b):
    HW = MCSO_W / 2
    roof_y = 1.82
    for s in (-1, 1):
        b.box((s * HW * 0.80 + 0.04, roof_y + 0.08, -0.22), (s * HW * 0.80 + 0.28, roof_y + 0.14, 0.04), "bluelens", skip="-y")
    for s in (-1, 1):
        b.box((s * 0.42 - 0.09, 1.00, -MCSO_L / 2 - 0.02), (s * 0.42 + 0.09, 1.10, -MCSO_L / 2 + 0.03), "bluelens", skip="+z")


def emit_mcso_push_bumper(b):
    HW = MCSO_W / 2
    z_out = -MCSO_L / 2 - 0.18
    z_in = -MCSO_L / 2 + 0.02
    b.box((-HW * 0.98, 0.42, z_out), (HW * 0.98, 0.64, z_in), "matte", skip="")
    for s in (-1, 1):
        b.box((s * HW * 0.50 - 0.04, 0.42, z_out), (s * HW * 0.50 + 0.04, 1.18, z_out + 0.08), "matte", skip="")


# =============================================================================
# 4) FEDERAL TACTICAL SUV (FBI / US Marshals / DHS) — 5.72 x 2.06 x 1.94 m
# =============================================================================

FED_L, FED_W, FED_H = 5.72, 2.06, 1.94
FED_WHEEL_R = 0.41
FED_AXLE_F = -FED_L / 2 + 1.10
FED_AXLE_R = FED_L / 2 - 1.10


def emit_fed_body(b):
    HW = FED_W / 2
    body_y0 = FED_WHEEL_R + 0.14
    roof_y = 1.84
    belt_y = 1.40
    # Deep glossy obsidian black long-wheelbase Suburban body
    hood_z0, hood_z1 = -FED_L / 2 + 0.05, -FED_L / 2 + 1.90
    b.box((-HW * 0.96, body_y0, hood_z0), (HW * 0.96, 1.24, hood_z1), "obsidian", skip="-z")
    # Nose slope
    b.face([(-HW * 0.96, body_y0, hood_z0), (HW * 0.96, body_y0, hood_z0),
            (HW * 0.90, 1.22, hood_z0 - 0.12), (-HW * 0.90, 1.22, hood_z0 - 0.12)], "obsidian", (0, 0, -1))
    # Blackout chrome-less grille (matte)
    b.box((-HW * 0.74, 0.82, hood_z0 - 0.04), (HW * 0.74, 1.20, hood_z0 + 0.02), "matte", skip="-z")
    # Windshield (limo-dark tint)
    b.face([(-HW * 0.92, 1.24, hood_z1), (HW * 0.92, 1.24, hood_z1),
            (HW * 0.86, roof_y, hood_z1 + 0.80), (-HW * 0.86, roof_y, hood_z1 + 0.80)], "limo", (0, 1, -1))
    # Interior stealth LED visor bar (red + blue emissive strip ON the windshield inside)
    # (authored as outside face very near the glass so it still reads)
    door_z0, door_z1 = hood_z1, FED_L / 2 - 1.60
    for s in (-1, 1):
        b.box((s * HW - s * 0.002, body_y0, door_z0), (s * HW + s * 0.004, roof_y - 0.02, door_z1), "obsidian", skip="")
        # Limo-dark tinted side glass
        b.face([(s * HW + s * 0.006, belt_y, door_z0 + 0.10), (s * HW + s * 0.006, belt_y, door_z1 - 0.10),
                (s * HW + s * 0.006, roof_y - 0.08, door_z1 - 0.22), (s * HW + s * 0.006, roof_y - 0.08, door_z0 + 0.22)], "limo", (s, 0, 0))
    # Roof
    b.box((-HW * 0.96, roof_y - 0.04, hood_z1 + 0.20), (HW * 0.96, roof_y, FED_L / 2 - 1.45), "obsidian", skip="-y")
    # Rear cargo/body section
    b.box((-HW * 0.96, body_y0, door_z1), (HW * 0.96, roof_y - 0.10, FED_L / 2 - 0.20), "obsidian", skip="-z")
    # Rear window
    b.face([(-HW * 0.88, belt_y + 0.05, FED_L / 2 - 0.40), (HW * 0.88, belt_y + 0.05, FED_L / 2 - 0.40),
            (HW * 0.82, roof_y - 0.08, FED_L / 2 - 0.90), (-HW * 0.82, roof_y - 0.08, FED_L / 2 - 0.90)], "limo", (0, 1, 1))
    # Liftgate
    b.face([(-HW * 0.92, body_y0 + 0.20, FED_L / 2 - 0.18), (HW * 0.92, body_y0 + 0.20, FED_L / 2 - 0.18),
            (HW * 0.92, belt_y + 0.04, FED_L / 2 - 0.18), (-HW * 0.92, belt_y + 0.04, FED_L / 2 - 0.18)], "obsidian", (0, 0, 1))
    # Rear tail lamps
    for s in (-1, 1):
        b.box((s * HW * 0.80 - 0.10, belt_y - 0.10, FED_L / 2 - 0.20), (s * HW * 0.80 + 0.10, belt_y + 0.02, FED_L / 2 - 0.14), "redlens", skip="-z")
    # Rocker panel / underbody
    b.box((-HW * 0.94, body_y0 - 0.06, hood_z0 + 0.20), (HW * 0.94, body_y0 + 0.02, FED_L / 2 - 0.20), "matte", skip="+y")
    # Headlights
    for s in (-1, 1):
        b.box((s * HW * 0.80 - 0.10, 0.92, hood_z0 - 0.02), (s * HW * 0.80 + 0.10, 1.06, hood_z0 + 0.04), "clear", skip="+z")
    # Mirrors (matte black to match)
    for s in (-1, 1):
        b.box((s * HW * 1.02, belt_y + 0.04, door_z0 - 0.06), (s * HW * 1.18, belt_y + 0.20, door_z0 + 0.14), "obsidian", skip="")
    # Triple black whip comms antennas + sharkfin GPS
    b.cylinder((-0.26, roof_y, -0.10), (-0.26, roof_y + 0.52, -0.10), 0.010, "matte", 6)
    b.cylinder((0.00, roof_y, -0.10), (0.00, roof_y + 0.60, -0.10), 0.010, "matte", 6)
    b.cylinder((0.26, roof_y, -0.10), (0.26, roof_y + 0.48, -0.10), 0.010, "matte", 6)
    # Sharkfin GPS
    b.face([(-0.04, roof_y, 0.30), (0.04, roof_y, 0.30),
            (0.02, roof_y + 0.10, 0.20), (-0.02, roof_y + 0.10, 0.20)], "matte", (0, 1, 0))
    b.face([(-0.04, roof_y, 0.30), (0.04, roof_y, 0.30),
            (0.04, roof_y, 0.40), (-0.04, roof_y, 0.40)], "matte", (0, -1, 0))
    # U.S. GOVERNMENT plate (subtle silver on rear bumper)
    b.face([(-0.26, 0.54, FED_L / 2 - 0.12), (0.26, 0.54, FED_L / 2 - 0.12),
            (0.26, 0.70, FED_L / 2 - 0.12), (-0.26, 0.70, FED_L / 2 - 0.12)], "silver", (0, 0, 1))


def emit_fed_grille_guard(b):
    HW = FED_W / 2
    z_out = -FED_L / 2 - 0.20
    z_in = -FED_L / 2 + 0.02
    # Heavy black front grille guard
    b.box((-HW * 0.96, 0.42, z_out), (HW * 0.96, 0.62, z_in), "matte", skip="")
    # Vertical bars (guard cage)
    for i in range(5):
        x = -HW * 0.72 + i * (HW * 1.44 / 4)
        b.box((x - 0.022, 0.62, z_out), (x + 0.022, 1.22, z_out + 0.08), "matte", skip="")
    # Horizontal crossbar
    b.box((-HW * 0.84, 1.10, z_out), (HW * 0.84, 1.20, z_out + 0.08), "matte", skip="")


def emit_fed_strobe_red(b):
    HW = FED_W / 2
    roof_y = 1.84
    # Stealth red grille strobes
    for s in (-1, 1):
        b.box((s * 0.36 - 0.12, 0.90, -FED_L / 2 - 0.02), (s * 0.36 + 0.02, 1.02, -FED_L / 2 + 0.03), "redlens", skip="+z")
    # Interior windshield visor red LED bar (authored on underside of roof near windshield)
    b.box((-HW * 0.40, roof_y - 0.14, -FED_L / 2 + 1.80), (-0.02, roof_y - 0.10, -FED_L / 2 + 1.92), "redlens", skip="+y")
    # Rear liftgate stealth red
    b.box((-HW * 0.40, 1.34, FED_L / 2 - 0.14), (HW * 0.40, 1.40, FED_L / 2 - 0.10), "redlens", skip="-z")


def emit_fed_strobe_blue(b):
    HW = FED_W / 2
    roof_y = 1.84
    for s in (-1, 1):
        b.box((s * 0.36 - 0.02, 0.90, -FED_L / 2 - 0.02), (s * 0.36 + 0.12, 1.02, -FED_L / 2 + 0.03), "bluelens", skip="+z")
    b.box((0.02, roof_y - 0.14, -FED_L / 2 + 1.80), (HW * 0.40, roof_y - 0.10, -FED_L / 2 + 1.92), "bluelens", skip="+y")
    b.box((-HW * 0.40, 1.40, FED_L / 2 - 0.14), (HW * 0.40, 1.46, FED_L / 2 - 0.10), "bluelens", skip="-z")


# =============================================================================
# BUILDERS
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


def build_vehicle(root_name, out_path, spec):
    """spec: dict with body emitters and wheel parameters."""
    clear_scene()
    mats = build_atlas_materials()
    root = bpy.data.objects.new(root_name, None)
    bpy.context.scene.collection.objects.link(root)
    parts = []

    def part(name, pivot, *emitters):
        m = Mesh(name, pivot)
        for e in emitters:
            e(m)
        parts.append(m)

    for name, pivot, emitter in spec["parts"]:
        part(name, pivot, emitter)

    # Wheels
    wheel_r = spec["wheel_r"]
    wheel_face = spec["wheel_face"]
    axle_f = spec["axle_f"]
    axle_r = spec["axle_r"]
    width = spec["width"]
    HW = width / 2
    for nm, piv, side in (
        ("Wheel_FL", (-HW - 0.02, wheel_r, axle_f), -1),
        ("Wheel_FR", (HW + 0.02, wheel_r, axle_f), 1),
        ("Wheel_RL", (-HW - 0.02, wheel_r, axle_r), -1),
        ("Wheel_RR", (HW + 0.02, wheel_r, axle_r), 1),
    ):
        hw = spec.get("wheel_hw", 0.20)
        lugs = spec.get("lug_count", 5)
        disc = spec.get("wheel_disc", "chrome")
        part(nm, piv, wheel_mesh(side, hw, wheel_r, wheel_face, segs=24, lug_count=lugs, disc_key=disc))

    total = 0
    for m in parts:
        t = m.tris()
        total += t
        print(f"    {m.name:22s} {t:6,d} tris")
        m.finish(mats, root)
    print(f"    TOTAL {total:,} tris (budget {PER_VEH_MAX_TRIS:,})")
    assert total <= PER_VEH_MAX_TRIS, f"{root_name}: {total} > {PER_VEH_MAX_TRIS}"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.export_scene.gltf(filepath=str(out_path), export_format="GLB",
                              export_yup=True, export_materials="EXPORT", export_tangents=False)


# =============================================================================
# VERIFY
# =============================================================================


def inspect(path, expect_nodes, dims):
    data = path.read_bytes()
    jl = struct.unpack_from("<I", data, 12)[0]
    g = json.loads(data[20:20 + jl])
    blob = data[20 + jl + 8:]
    nodes = {n["name"]: n for n in g["nodes"]}

    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob)
    bpy.ops.import_scene.gltf(filepath=str(path))
    bpy.context.view_layer.update()
    b2g = G2B.inverted()
    per_node = {}
    lo = np.full(3, 1e9)
    hi = np.full(3, -1e9)
    tris = 0
    for ob in bpy.data.objects:
        if ob.type != "MESH":
            continue
        n_tris = sum(len(p.vertices) - 2 for p in ob.data.polygons)
        tris += n_tris
        mw = ob.matrix_world
        pts = []
        for v in ob.data.vertices:
            w = mw @ v.co
            gv = b2g @ w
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
        assert nm in nodes, f"{path.name}: missing node: {nm}"
        nt, nlo, nhi, loc = per_node.get(nm, (0, [0, 0, 0], [0, 0, 0], (0, 0, 0)))
        print(f"    node {nm:22s} tris={nt:5,d}  loc={loc}  y∈[{nlo[1]:+.3f},{nhi[1]:+.3f}]")

    # Verify axle-centered wheels: each wheel's local_y near 0 of its mesh bounds around pivot
    for wn in ("Wheel_FL", "Wheel_FR", "Wheel_RL", "Wheel_RR"):
        nt, nlo, nhi, loc = per_node[wn]
        r_est = (nhi[1] - nlo[1]) / 2
        assert abs(loc[1] - r_est) < 0.05, f"{wn} not axle-centered: loc.y={loc[1]}, radius={r_est}"
        assert nlo[1] < 1e-2, f"{wn} does not touch ground: min_y={nlo[1]}"

    assert tris <= PER_VEH_MAX_TRIS, f"{path.name}: {tris} > {PER_VEH_MAX_TRIS}"
    assert abs(lo[1]) < 1e-3, f"{path.name}: min_y = {lo[1]}, expected 0.000"

    # Envelope checks (loose tolerance to accommodate push bumpers/guards/mirrors/wheels)
    L, W, H = dims
    assert abs((hi[2] - lo[2]) - L) < 0.70, f"{path.name}: length {hi[2] - lo[2]:.3f} != {L}"
    assert abs((hi[0] - lo[0]) - W) < 0.60, f"{path.name}: width {hi[0] - lo[0]:.3f} != {W}"
    assert hi[1] <= H + 0.60, f"{path.name}: height {hi[1]:.3f} > {H} + 0.60"

    # PNG peak check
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
        assert peak >= MIN_PEAK, f"{path.name}: PNG {im.get('name')} peak {peak:.1f} < {MIN_PEAK}"


# =============================================================================
# MAIN
# =============================================================================


def main():
    print("== Building v15_ppb_interceptor.glb ==")
    build_vehicle("v15_ppb_interceptor", OUT_PPB, {
        "parts": [
            ("Body", (0, 0, 0), emit_ppb_body),
            ("Cab_Lightbar", (0, 0, 0), emit_ppb_lightbar),
            ("Push_Bumper", (0, 0, 0), emit_ppb_push_bumper),
            ("Strobe_Red", (0, 0, 0), emit_ppb_strobe_red),
            ("Strobe_Blue", (0, 0, 0), emit_ppb_strobe_blue),
        ],
        "width": PPB_W,
        "axle_f": PPB_AXLE_F,
        "axle_r": PPB_AXLE_R,
        "wheel_r": PPB_WHEEL_R,
        "wheel_hw": 0.18,
        "wheel_face": "jet",
        "wheel_disc": "chrome",
        "lug_count": 5,
    })
    inspect(OUT_PPB, expect_nodes=[
        "Body", "Cab_Lightbar", "Push_Bumper", "Strobe_Red", "Strobe_Blue",
        "Wheel_FL", "Wheel_FR", "Wheel_RL", "Wheel_RR",
    ], dims=(PPB_L, PPB_W, PPB_H))

    print("\n== Building v15_ppb_sert_bearcat.glb ==")
    build_vehicle("v15_ppb_sert_bearcat", OUT_BCAT, {
        "parts": [
            ("Body", (0, 0, 0), emit_bcat_hull),
            ("Push_Bumper", (0, 0, 0), emit_bcat_push_bumper),
            ("Strobe_Red", (0, 0, 0), emit_bcat_strobe_red),
            ("Strobe_Blue", (0, 0, 0), emit_bcat_strobe_blue),
        ],
        "width": BC_W,
        "axle_f": BC_AXLE_F,
        "axle_r": BC_AXLE_R,
        "wheel_r": BC_WHEEL_R,
        "wheel_hw": 0.22,
        "wheel_face": "matte",
        "wheel_disc": "hsteel",
        "lug_count": 8,
    })
    inspect(OUT_BCAT, expect_nodes=[
        "Body", "Push_Bumper", "Strobe_Red", "Strobe_Blue",
        "Wheel_FL", "Wheel_FR", "Wheel_RL", "Wheel_RR",
    ], dims=(BC_L, BC_W, BC_H))

    print("\n== Building v15_mcso_sheriff_suv.glb ==")
    build_vehicle("v15_mcso_sheriff_suv", OUT_MCSO, {
        "parts": [
            ("Body", (0, 0, 0), emit_mcso_body),
            ("Cab_Lightbar", (0, 0, 0), emit_mcso_lightbar),
            ("Push_Bumper", (0, 0, 0), emit_mcso_push_bumper),
            ("Strobe_Red", (0, 0, 0), emit_mcso_strobe_red),
            ("Strobe_Blue", (0, 0, 0), emit_mcso_strobe_blue),
        ],
        "width": MCSO_W,
        "axle_f": MCSO_AXLE_F,
        "axle_r": MCSO_AXLE_R,
        "wheel_r": MCSO_WHEEL_R,
        "wheel_hw": 0.19,
        "wheel_face": "silver",
        "wheel_disc": "chrome",
        "lug_count": 6,
    })
    inspect(OUT_MCSO, expect_nodes=[
        "Body", "Cab_Lightbar", "Push_Bumper", "Strobe_Red", "Strobe_Blue",
        "Wheel_FL", "Wheel_FR", "Wheel_RL", "Wheel_RR",
    ], dims=(MCSO_L, MCSO_W, MCSO_H))

    print("\n== Building v15_federal_tactical_suv.glb ==")
    build_vehicle("v15_federal_tactical_suv", OUT_FED, {
        "parts": [
            ("Body", (0, 0, 0), emit_fed_body),
            ("Push_Bumper", (0, 0, 0), emit_fed_grille_guard),
            ("Strobe_Red", (0, 0, 0), emit_fed_strobe_red),
            ("Strobe_Blue", (0, 0, 0), emit_fed_strobe_blue),
        ],
        "width": FED_W,
        "axle_f": FED_AXLE_F,
        "axle_r": FED_AXLE_R,
        "wheel_r": FED_WHEEL_R,
        "wheel_hw": 0.20,
        "wheel_face": "matte",
        "wheel_disc": "matte",
        "lug_count": 6,
    })
    inspect(OUT_FED, expect_nodes=[
        "Body", "Push_Bumper", "Strobe_Red", "Strobe_Blue",
        "Wheel_FL", "Wheel_FR", "Wheel_RL", "Wheel_RR",
    ], dims=(FED_L, FED_W, FED_H))

    # Scrub scratch
    shutil.rmtree(TMP, ignore_errors=True)

    print("\n  ALL FOUR LAW ENFORCEMENT FLEET GLBs VERIFIED")
    print("  ========================================================")
    for p in (OUT_PPB, OUT_BCAT, OUT_MCSO, OUT_FED):
        print(f"    {p.name:40s} {p.stat().st_size:>10,} bytes")


if __name__ == "__main__":
    main()
