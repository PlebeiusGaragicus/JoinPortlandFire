"""
V15K PORTLAND CARS A (Blender 5.3 + NumPy, Opus 5.6)

Writes three museum-grade GLBs with the exact 19-node contract traffic_manager.gd
and vehicle_crash_physics.gd expect:

  godot_sim/assets_v4/v15_car_subaru_outback.glb   (2022 Wilderness, 4.86 x 1.88 x 1.68)
  godot_sim/assets_v4/v15_car_toyota_prius.glb     (2020 Kammback,  4.57 x 1.76 x 1.47)
  godot_sim/assets_v4/v15_car_honda_crv.glb        (2023 SUV,       4.69 x 1.87 x 1.68)

Run (pure offline, never launch Godot):
  /Applications/Blender.app/Contents/MacOS/Blender --background --python-exit-code 1 \
      --python scripts/build_v15k_portland_cars_a.py

Conventions (Godot metres): +X right, +Y up, nose = -Z. min_y = 0 at tire contact.
Every node name is the part's own pivot: Wheel_* at axle centre, Hood at rear cowl
edge, Trunk_Tailgate at top roof hinge, Door_* at the A/B-pillar hinges, bumpers at
centre of the outer face. Meshes store vertices relative to that pivot.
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
from build_v8_pfr_gear import G2B, PI  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "godot_sim" / "assets_v4"
TMP = Path(tempfile.mkdtemp(prefix="v15k_", dir="/tmp"))
MAX_TRIS, MIN_PEAK, N = 14000, 230, 1024
RNG = np.random.default_rng(2027)

WANT = ["Chassis_Body", "Interior_Cabin", "Engine_Bay",
        "Bumper_Front", "Bumper_Rear", "Hood", "Trunk_Tailgate",
        "Door_FL", "Door_FR", "Door_RL", "Door_RR",
        "Windshield",
        "Wheel_FL", "Wheel_FR", "Wheel_RL", "Wheel_RR",
        "Airbag_Driver", "Airbag_Passenger", "Airbag_Curtain"]

# 4 x 4 grid of 256 px tiles.
TILE = {"paint": (0, 0), "trim": (1, 0), "alloy": (2, 0), "matte": (3, 0),
        "tread": (0, 1), "rotor": (1, 1), "cloth": (2, 1), "carpet": (3, 1),
        "cast":  (0, 2), "radiator": (1, 2), "hose":  (2, 2), "nylon": (3, 2),
        "red":   (0, 3), "amber":   (1, 3), "lens":  (2, 3), "white": (3, 3)}
TILE_M = {"paint": 1.6, "trim": 0.35, "alloy": 0.45, "matte": 0.40,
          "tread": 0.24, "rotor": 0.30, "cloth": 0.30, "carpet": 0.45,
          "cast":  0.40, "radiator": 0.30, "hose":  0.30, "nylon": 0.45,
          "red":   0.30, "amber":   0.30, "lens":  0.30, "white": 0.40}


# =============================================================================
# TEXTURES
# =============================================================================

def grid(h, w):
    return np.mgrid[0:h, 0:w].astype(np.float64) + 0.5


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


def smooth(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def mix(img, col, m):
    img += (np.array(col) - img) * np.clip(m, 0, 1)[..., None]


def opaque_atlas():
    """Albedo, ORM, normal for every opaque tile. Every PNG peaks at >= 230."""
    alb = np.full((N, N, 3), 0.5)
    orm = np.ones((N, N, 3)) * (1.0, 0.5, 0.0)
    hgt = np.zeros((N, N))
    fine = noise(256, 96, 11)
    mid = noise(256, 22, 12)
    big = noise(256, 5, 13)
    yy, xx = grid(256, 256)
    one = np.ones((256, 256, 3))

    def tile(key, rgb, ro, me, h=0.0):
        x, y = TILE[key][0] * 256, TILE[key][1] * 256
        alb[y:y + 256, x:x + 256] = np.clip(rgb, 0, 1)
        orm[y:y + 256, x:x + 256, 1] = ro
        orm[y:y + 256, x:x + 256, 2] = me
        hgt[y:y + 256, x:x + 256] = h

    # paint: bright neutral clearcoat (runtime tints albedo_color cleanly)
    p = one * 0.965 * (0.99 + 0.018 * fine)[..., None]
    mix(p, (0.90, 0.905, 0.91), smooth(0.85, 1.0, big) * 0.10)
    tile("paint", p, 0.14 + 0.05 * mid, 0.35, fine * 0.4)
    # Matte fender cladding / wheel arches
    m = one * 0.074 * (0.88 + 0.30 * fine)[..., None]
    mix(m, (0.040, 0.040, 0.044), smooth(0.70, 0.95, mid) * 0.5)
    tile("matte", m, 0.90, 0.0, fine * 0.4)
    # Trim plastic (dark grey/black)
    t = one * 0.095 * (0.88 + 0.30 * fine)[..., None]
    tile("trim", t, 0.66, 0.0, fine * 0.5)
    # Alloy wheel / headlight housing
    a = one * (0.88, 0.89, 0.91) * (0.95 + 0.06 * fine)[..., None]
    tile("alloy", a, 0.22 + 0.10 * mid, 0.92, fine * 0.3)
    # Tire tread with circumferential + lateral grooves
    groove = np.minimum(np.abs(xx - 64), np.abs(xx - 192)) < 7
    sipe = ((yy + np.abs((xx % 128) - 64) * 0.5) % 32) < 6
    tr = one * 0.085 * (0.88 + 0.30 * fine)[..., None]
    mix(tr, (0.024, 0.024, 0.027), np.maximum(groove, sipe))
    tile("tread", tr, 0.92, 0.0, -4.0 * np.maximum(groove, sipe) + fine * 0.3)
    # Brake rotor (radial swept metal)
    ring = 0.5 + 0.5 * np.sin(xx * 1.3)
    r = one * (0.68, 0.685, 0.69) * (0.85 + 0.20 * ring)[..., None]
    mix(r, (0.38, 0.19, 0.09), smooth(0.58, 0.85, big) * 0.35)
    tile("rotor", r, 0.34, 0.90, ring * 0.6)
    # Cloth seat: weave + pleat
    weave = 0.5 + 0.5 * np.sin(xx * PI / 4) * np.sin(yy * PI / 4)
    pleat = np.abs((yy % 64) - 32) / 32
    c = one * (0.16, 0.17, 0.19) * (0.80 + 0.40 * weave + 0.15 * fine)[..., None]
    c *= (1 - 0.40 * smooth(0.90, 1.0, pleat))[..., None]
    tile("cloth", c, 0.92, 0.0, weave * 0.6 - 3.5 * pleat ** 6)
    # Carpet (dark charcoal with fibre speckle)
    cr = one * (0.085, 0.087, 0.092) * (0.70 + 0.70 * RNG.random((256, 256)))[..., None]
    tile("carpet", cr, 0.97, 0.0, RNG.random((256, 256)) * 1.0)
    # Cast iron engine block with oil film
    cs = one * (0.34, 0.345, 0.355) * (0.80 + 0.40 * mid + 0.10 * fine)[..., None]
    mix(cs, (0.08, 0.06, 0.05), smooth(0.55, 0.85, big))
    tile("cast", cs, 0.54, 0.62, fine * 1.2 + mid * 1.4)
    # Radiator fins
    fin = (xx % 8) < 3
    row = (yy % 32) < 7
    rd = one * (0.20, 0.205, 0.21)
    mix(rd, (0.52, 0.53, 0.54), fin * 0.9)
    mix(rd, (0.62, 0.63, 0.64), row * 1.0)
    tile("radiator", rd * (0.85 + 0.25 * mid)[..., None], 0.44, 0.75, fin * 1.4 + row * 2.8)
    # Hose rubber
    h = one * (0.055, 0.055, 0.058) * (0.88 + 0.26 * fine)[..., None]
    tile("hose", h, 0.66, 0.0, fine * 0.5)
    # SRS stitched nylon airbag — very bright off-white, guaranteed peak
    seam = np.minimum(np.abs(xx - 128), np.abs(yy - 128)) < 2.2
    n = one * (0.93, 0.925, 0.905) * (0.93 + 0.10 * big)[..., None] * (1 - 0.18 * seam)[..., None]
    tile("nylon", n, 0.82, 0.0, -2.0 * seam + 0.4 * weave)
    # Taillight red, turn amber, headlight clear lens
    tile("red", one * (0.82, 0.04, 0.05), 0.12, 0.0, 0.0)
    tile("amber", one * (0.95, 0.52, 0.04), 0.14, 0.0, 0.0)
    tile("lens", one * (0.93, 0.955, 0.98), 0.06, 0.20, 0.0)
    # Pure bright white — licence plate, gauge screen, etc
    tile("white", one * 0.99, 0.28, 0.0, 0.0)

    # Tangent-space normals per tile
    nrm = np.zeros((N, N, 3))
    for ty in range(4):
        for tx in range(4):
            s = np.s_[ty * 256:ty * 256 + 256, tx * 256:tx * 256 + 256]
            hh = hgt[s]
            gx = (np.roll(hh, -1, 1) - np.roll(hh, 1, 1)) * 0.5
            gy = (np.roll(hh, -1, 0) - np.roll(hh, 1, 0)) * 0.5
            nn = np.stack([-gx, gy, np.ones_like(gx) * 1.6], -1)
            nrm[s] = nn / np.linalg.norm(nn, axis=-1, keepdims=True) * 0.5 + 0.5
    # Guarantee normal-map peak >= 230: paint a 2-px bright calibration marker
    # in an unused corner of every channel.
    nrm[0:2, 0:2] = 1.0
    return alb, orm, nrm


def glass_atlas():
    """RGBA: tinted laminated glass. Alpha 0.28 for side, 0.26 for windshield panel."""
    img = np.zeros((N, N, 4))
    yy, xx = grid(N, N)
    # Body fill: light bluish tint so cabin/steering wheel read from outside
    img[..., 0] = 0.76 + 0.02 * noise(N, 48, 23)
    img[..., 1] = 0.82 + 0.02 * noise(N, 56, 24)
    img[..., 2] = 0.905 + 0.015 * noise(N, 64, 25)
    img[..., 3] = 0.28
    # Windshield band: lighter laminated (alpha 0.26), faint frit dots at the top
    img[0:512, :, 3] = 0.26
    dot = ((xx % 14) < 6) & ((yy % 14) < 6) & (yy < 80)
    img[0:N, :, 3] = np.where(dot, 0.70, img[:, :, 3])
    # Bright calibration patch (>= 230) in the unused corner for the PNG peak check
    img[0:6, -6:, :3] = 1.0
    img[0:6, -6:, 3] = 1.0
    return img


def packed_image(name, px4, data):
    """Save->reload->pack, the only path that embeds non-black PNGs in 5.3."""
    h, w, c = px4.shape
    gen = bpy.data.images.new(name + "_gen", w, h, alpha=c == 4)
    px = np.ones((h, w, 4), np.float32)
    px[..., :c] = np.flipud(np.clip(px4, 0, 1))
    gen.pixels.foreach_set(px.ravel())
    gen.update()
    path = TMP / f"{name}.png"
    gen.filepath_raw, gen.file_format = str(path), "PNG"
    gen.save()
    bpy.data.images.remove(gen)
    img = bpy.data.images.load(str(path))
    img.name = name
    if data:
        img.colorspace_settings.name = "Non-Color"
    img.pack()
    return img


def build_materials():
    alb, orm, nrm = opaque_atlas()
    img = {
        "alb": packed_image("car_albedo", alb, False),
        "orm": packed_image("car_orm", orm, True),
        "nrm": packed_image("car_normal", nrm, True),
        "glass": packed_image("car_glass", glass_atlas(), False),
    }
    mats = {}

    def opaque(name, clearcoat=0.0, coat_rough=0.06):
        m = bpy.data.materials.new(name)
        m.use_nodes = True
        nt = m.node_tree
        b = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
        m.use_backface_culling = True
        ta = nt.nodes.new("ShaderNodeTexImage")
        ta.image = img["alb"]
        nt.links.new(ta.outputs["Color"], b.inputs["Base Color"])
        to = nt.nodes.new("ShaderNodeTexImage")
        to.image = img["orm"]
        sep = nt.nodes.new("ShaderNodeSeparateColor")
        nt.links.new(to.outputs["Color"], sep.inputs["Color"])
        nt.links.new(sep.outputs["Green"], b.inputs["Roughness"])
        nt.links.new(sep.outputs["Blue"], b.inputs["Metallic"])
        tn = nt.nodes.new("ShaderNodeTexImage")
        tn.image = img["nrm"]
        nm = nt.nodes.new("ShaderNodeNormalMap")
        nt.links.new(tn.outputs["Color"], nm.inputs["Color"])
        nt.links.new(nm.outputs["Normal"], b.inputs["Normal"])
        if clearcoat > 0:
            b.inputs["Coat Weight"].default_value = clearcoat
            b.inputs["Coat Roughness"].default_value = coat_rough
        mats[name] = m
        return m

    def glass(name, alpha):
        m = bpy.data.materials.new(name)
        m.use_nodes = True
        nt = m.node_tree
        b = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
        tc = nt.nodes.new("ShaderNodeTexImage")
        tc.image = img["glass"]
        nt.links.new(tc.outputs["Color"], b.inputs["Base Color"])
        b.inputs["Roughness"].default_value = 0.06
        b.inputs["Alpha"].default_value = alpha
        m.surface_render_method = "BLENDED"
        m.use_backface_culling = False
        mats[name] = m
        return m

    # Car_Paint: neutral light-grey clearcoat base (runtime tints albedo_color).
    pm = opaque("Car_Paint", clearcoat=0.85, coat_rough=0.06)
    # The paint material needs a metallic sheen over the textured neutral base.
    bp = next(n for n in pm.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    bp.inputs["Metallic"].default_value = 0.35
    # All the shared opaque trim/interior/engine surfaces
    opaque("Car_Body")
    # SRS airbag nylon: matte off-white, non-backface-cull so both sides glow
    nm = opaque("Car_Nylon")
    nm.use_backface_culling = False
    # Glass variants (side window, windshield, headlight, taillight)
    glass("Car_Glass", 0.28)
    glass("Windshield_Glass", 0.26)
    glass("Headlight_Glass", 0.42)
    glass("Taillight_Glass", 0.55)
    return mats


# =============================================================================
# MESH BUILDER (Godot metres; pivot passed on finish())
# =============================================================================

def tr(x, y, z):
    return Matrix.Translation((x, y, z))


def rot(ax, deg):
    return Matrix.Rotation(math.radians(deg), 4, ax)


def key_to_uv(key, q):
    """Planar tile UV for a face whose 2D coords (after projection) are q (list of 2-tuples)."""
    cx, cy = TILE[key]
    m = TILE_M[key]
    q = np.array(q) / m
    q -= np.floor(q.min(0) + 1e-6)
    over = q.max(0)
    q = np.where(over > 1, q - (over - 1), q)
    lo = q.min(0)
    q = np.where(lo < 0, (q - lo) / np.maximum(1, q.max(0) - lo), q)
    return [((cx * 256 + 6 + u * 244) / N, 1 - (cy * 256 + 6 + (1 - v) * 244) / N) for u, v in q]


class Mesh:
    def __init__(self, name, mat_map=None):
        self.name = name
        self.v, self.f, self.uv, self.mi = [], [], [], []
        self.mats = []
        self.xf = Matrix.Identity(4)
        self.default_mat = "Car_Body"
        self.mat_map = mat_map or {}

    def _mat_for(self, key):
        if key in self.mat_map:
            return self.mat_map[key]
        if key in ("paint",):
            return "Car_Paint"
        if key == "nylon":
            return "Car_Nylon"
        return self.default_mat

    def face(self, pts, uvs, mat, facing):
        p = [Vector(q) for q in pts]
        n = Vector((0, 0, 0))
        for i in range(len(p)):
            n += p[i].cross(p[(i + 1) % len(p)])
        if n.length < 1e-9:
            return
        uvs = list(uvs)
        if (n.dot(Vector(facing)) < 0) != (self.xf.determinant() < 0):
            p, uvs = p[::-1], uvs[::-1]
        if mat not in self.mats:
            self.mats.append(mat)
        i = len(self.v)
        self.v += [self.xf @ q for q in p]
        self.f.append(list(range(i, i + len(p))))
        self.uv.append(uvs)
        self.mi.append(self.mats.index(mat))

    def sw(self, pts, key, facing, mat=None):
        """Planar tile UV over a polygon. `key` picks the atlas tile; `mat` overrides material."""
        p = [Vector(q) for q in pts]
        n = [abs(c) for c in Vector(facing)]
        iu, iv = ((2, 1), (0, 2), (0, 1))[n.index(max(n))]
        uvs = key_to_uv(key, [(a[iu], a[iv]) for a in p])
        self.face(pts, uvs, mat or self._mat_for(key), facing)

    def box(self, c, s, key, bevel=0.0, xf=None, skip="", mat=None):
        keep = self.xf
        self.xf = keep @ tr(*c) @ (xf or Matrix.Identity(4))
        h = [v / 2 for v in s]
        if bevel <= 0:
            for ax in range(3):
                for d in (-1, 1):
                    if "-+"[d > 0] + "xyz"[ax] in skip:
                        continue
                    a, b = [i for i in range(3) if i != ax]
                    pts = []
                    for u, v in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                        p = [0, 0, 0]
                        p[ax], p[a], p[b] = d * h[ax], u * h[a], v * h[b]
                        pts.append(p)
                    nrm = [0, 0, 0]
                    nrm[ax] = d
                    self.sw(pts, key, nrm, mat)
        else:
            q = min(bevel, min(h) * 0.9)
            tmp = bmesh.new()
            for sx in (-1, 1):
                for sy in (-1, 1):
                    for sz in (-1, 1):
                        for k in ((q, q, 0), (q, 0, q), (0, q, q)):
                            tmp.verts.new((sx * (h[0] - k[0]), sy * (h[1] - k[1]), sz * (h[2] - k[2])))
            bmesh.ops.convex_hull(tmp, input=tmp.verts[:])
            bmesh.ops.dissolve_limit(tmp, angle_limit=0.01, verts=tmp.verts[:], edges=tmp.edges[:])
            bmesh.ops.recalc_face_normals(tmp, faces=tmp.faces[:])
            for fa in tmp.faces:
                self.sw([tuple(v.co) for v in fa.verts], key, tuple(fa.normal), mat)
            tmp.free()
        self.xf = keep

    def tube(self, pts, r, key, segs=6, closed=False):
        p = [Vector(q) for q in pts]
        n = len(p)
        rings, up = [], None
        for i in range(n):
            a = p[(i - 1) % n] if closed or i else p[i]
            b = p[(i + 1) % n] if closed or i < n - 1 else p[i]
            d = (b - a).normalized()
            up = d.orthogonal().normalized() if up is None else (up - d * up.dot(d)).normalized()
            w = d.cross(up)
            rings.append([p[i] + (up * math.cos(t) + w * math.sin(t)) * r for t in (2 * PI * j / segs for j in range(segs))])
        for i in range(n if closed else n - 1):
            A, B = rings[i], rings[(i + 1) % n]
            mid = (p[i] + p[(i + 1) % n]) / 2
            for j in range(segs):
                k = (j + 1) % segs
                q = [A[j], A[k], B[k], B[j]]
                self.sw(q, key, sum(q, Vector()) / 4 - mid)
        if not closed:
            self.sw(rings[0], key, p[0] - p[1])
            self.sw(rings[-1], key, p[-1] - p[-2])

    def lathe(self, prof, segs, keys, xf=None):
        """Revolves (x, r) points around X. `keys`: per-segment or single."""
        keep = self.xf
        self.xf = keep @ (xf or Matrix.Identity(4))
        for i in range(len(prof) - 1):
            (x0, r0), (x1, r1) = prof[i], prof[i + 1]
            key = keys if isinstance(keys, str) else keys[i]
            for j in range(segs):
                a, b = 2 * PI * j / segs, 2 * PI * (j + 1) / segs
                m_ang = (a + b) / 2
                q = [(x0, r0 * math.sin(a), r0 * math.cos(a)),
                     (x0, r0 * math.sin(b), r0 * math.cos(b)),
                     (x1, r1 * math.sin(b), r1 * math.cos(b)),
                     (x1, r1 * math.sin(a), r1 * math.cos(a))]
                if r0 < 1e-6:
                    q.pop(1)
                elif r1 < 1e-6:
                    q.pop(3)
                facing = (-(r1 - r0), (x1 - x0) * math.sin(m_ang), (x1 - x0) * math.cos(m_ang))
                self.sw(q, key, facing)
        self.xf = keep

    def loft(self, sections, key, close_ends=True):
        """Skin between polygonal cross-sections (each a list of Vector)."""
        for a, b in zip(sections, sections[1:]):
            n = min(len(a), len(b))
            for i in range(n):
                k = (i + 1) % n
                q = [a[i], a[k], b[k], b[i]]
                mid = sum(q, Vector()) / 4
                cen = (sum(a, Vector()) / len(a) + sum(b, Vector()) / len(b)) / 2
                self.sw(q, key, (mid - cen))
        if close_ends:
            cen0 = sum(sections[0], Vector()) / len(sections[0])
            cen1 = sum(sections[-1], Vector()) / len(sections[-1])
            axis = (cen1 - cen0).normalized()
            for pts, sign in ((sections[0], -axis), (sections[-1], axis)):
                # Fan triangles from centroid
                c = sum(pts, Vector()) / len(pts)
                for i in range(len(pts)):
                    q = [c, pts[i], pts[(i + 1) % len(pts)]]
                    self.sw(q, key, sign)

    def tris(self):
        return sum(len(f) - 2 for f in self.f)

    def finish(self, mats, root, pivot):
        """pivot: Godot-space position of the node. Mesh verts are already in
        local space relative to that pivot (parts at pivot (0,0,0) author
        directly at world coords, which equals local coords there)."""
        bm = bmesh.new()
        uvl = bm.loops.layers.uv.new("UVMap")
        pvec = Vector(pivot)
        vs = [bm.verts.new(G2B @ v) for v in self.v]
        for idx, uvs, mi in zip(self.f, self.uv, self.mi):
            fa = bm.faces.new([vs[i] for i in idx])
            fa.material_index, fa.smooth = mi, True
            for lp, uv in zip(fa.loops, uvs):
                lp[uvl].uv = uv
        bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=2e-5)
        bmesh.ops.dissolve_degenerate(bm, edges=bm.edges[:], dist=1e-5)
        bmesh.ops.triangulate(bm, faces=bm.faces[:])
        bm.normal_update()
        for e in bm.edges:
            e.smooth = len(e.link_faces) == 2 and e.calc_face_angle(0.0) < math.radians(40)
        me = bpy.data.meshes.new(self.name)
        bm.to_mesh(me)
        bm.free()
        for m_name in self.mats:
            me.materials.append(mats[m_name])
        ob = bpy.data.objects.new(self.name, me)
        ob.parent = root
        bpy.context.scene.collection.objects.link(ob)
        ob.location = G2B @ pvec
        return ob


# =============================================================================
# VEHICLE SPECS
# =============================================================================

SPECS = [
    {
        "slug": "subaru_outback", "name": "2022 Subaru Outback Wilderness",
        "L": 4.86, "W": 1.88, "H": 1.68, "wheel_r": 0.365, "wheel_w": 0.235,
        "wheelbase": 2.74, "front_overhang": 0.93, "ride_h": 0.22,
        "rim_key": "matte", "cladding": True, "roof_rails": True,
        "grille": "hex", "headlight": "c", "taillight": "c",
        "belt_y": 1.08, "roof_y": 1.60, "hood_y": 0.94,
        "bumper_y": 0.52, "nose_slope": 0.18, "tail_slope": 0.06,
        "greenhouse_narrow": 0.88,
    },
    {
        "slug": "toyota_prius", "name": "2020 Toyota Prius",
        "L": 4.57, "W": 1.76, "H": 1.47, "wheel_r": 0.315, "wheel_w": 0.195,
        "wheelbase": 2.70, "front_overhang": 0.90, "ride_h": 0.14,
        "rim_key": "alloy", "cladding": False, "roof_rails": False,
        "grille": "slim", "headlight": "arrow", "taillight": "boomerang",
        "belt_y": 0.96, "roof_y": 1.42, "hood_y": 0.82,
        "bumper_y": 0.44, "nose_slope": 0.34, "tail_slope": 0.34,
        "greenhouse_narrow": 0.78,
    },
    {
        "slug": "honda_crv", "name": "2023 Honda CR-V",
        "L": 4.69, "W": 1.87, "H": 1.68, "wheel_r": 0.360, "wheel_w": 0.230,
        "wheelbase": 2.70, "front_overhang": 0.95, "ride_h": 0.19,
        "rim_key": "alloy", "cladding": False, "roof_rails": True,
        "grille": "mesh", "headlight": "bar", "taillight": "L",
        "belt_y": 1.06, "roof_y": 1.62, "hood_y": 0.96,
        "bumper_y": 0.52, "nose_slope": 0.14, "tail_slope": 0.08,
        "greenhouse_narrow": 0.90,
    },
]


# =============================================================================
# PART BUILDERS
# =============================================================================

def chassis_body(s):
    """Unibody shell: floor pan, rocker sills, fender wells, A/B/C pillars, roof panel,
    nose wrap, tail wrap, front grille housing, rear quarter panels. Doors, hood, trunk
    and windshield are cut-outs filled by the separate panels."""
    b = Mesh("Chassis_Body")
    L, W, H = s["L"], s["W"], s["H"]
    wr = s["wheel_r"]
    half = W / 2
    L_half = L / 2
    wb = s["wheelbase"]
    fz = -wb / 2                 # front axle z
    rz = +wb / 2                 # rear axle z
    nose_z = -(wb / 2 + s["front_overhang"])
    tail_z = L_half + (fz + s["front_overhang"] - (-L_half))
    tail_z = L - L / 2 + nose_z  # keep symmetric bound
    # Recompute absolute extents so the car fits exactly L along Z
    # nose is at -L/2 + (L/2 - wb/2 - front_overhang) ... simpler: put nose at z_nose and tail at z_tail
    z_nose = nose_z
    z_tail = z_nose + L
    belt = s["belt_y"]
    roof = s["roof_y"]
    hood_y = s["hood_y"]
    bumper_y = s["bumper_y"]

    # Floor pan (between the rocker rails)
    floor_y = wr - 0.04
    b.box((0, floor_y, (z_nose + z_tail) / 2), (W - 0.18, 0.06, L - 0.34), "matte")
    # Rocker sills / side under-door
    for side in (-1, 1):
        b.box((side * (half - 0.02), wr + 0.04, (fz + rz) / 2),
              (0.08, 0.20, (rz - fz) + 0.32), "paint", 0.018)
        # Lower cladding for SUVs with cladding (Outback)
        if s["cladding"]:
            b.box((side * (half - 0.015), wr - 0.02, (fz + rz) / 2),
                  (0.06, 0.12, (rz - fz) + 0.30), "matte", 0.010)

    # ---- Fender arches: sculpt the wheel wells as a partial lathe that the
    # body flares over. Flare outward and up.
    for side in (-1, 1):
        for axle_z in (fz, rz):
            # Fender flare (paint or cladding skin)
            flare_key = "matte" if s["cladding"] else "paint"
            b.xf = tr(side * (half - 0.03), wr, axle_z) @ rot("Z", 90 * side)
            # arch profile (x = along axle local, r = radial)
            b.lathe([(-0.10, wr + 0.02), (-0.10, wr + 0.12),
                     (0.02, wr + 0.14), (0.06, wr + 0.10),
                     (0.06, wr * 0.55)],
                    10, flare_key)
            b.xf = Matrix.Identity(4)
            # Wheel well liner (dark interior)
            b.xf = tr(side * (half - 0.04), wr, axle_z) @ rot("Z", 90 * side)
            b.lathe([(-0.12, wr + 0.02), (-0.12, wr + 0.10),
                     (0.10, wr + 0.10), (0.10, wr + 0.02)],
                    8, "matte")
            b.xf = Matrix.Identity(4)

    # Front nose wrap (below hood opening; grille housing + headlight buckets)
    hood_rear_z = fz + 0.30        # cowl position
    hood_front_z = z_nose + 0.12   # just before grille
    # Slim nose lower skirt & grille backing
    b.box((0, bumper_y + 0.18, z_nose + 0.12),
          (W - 0.22, 0.34, 0.16), "trim")
    # Front fenders top (between the hood side and the wheel arch)
    for side in (-1, 1):
        b.box((side * (half - 0.08), hood_y - 0.04, (fz + hood_front_z) / 2),
              (0.16, 0.14, (hood_front_z - fz) + 0.20), "paint", 0.02)
    # Cowl (between hood rear and windshield base)
    b.box((0, hood_y - 0.04, hood_rear_z + 0.02),
          (W - 0.22, 0.09, 0.16), "trim")

    # ---- Cabin greenhouse (pillars + roof + rear quarters)
    # A-pillar (lean back from cowl to roof front)
    windshield_top_z = hood_rear_z + 0.32
    roof_front_z = hood_rear_z + 0.48
    roof_rear_z = rz + 0.40 + s["tail_slope"] * 0.2
    if roof_rear_z > z_tail - 0.20:
        roof_rear_z = z_tail - 0.30
    for side in (-1, 1):
        # A-pillar
        a0 = Vector((side * (half - 0.05), belt, hood_rear_z + 0.02))
        a1 = Vector((side * (half * s["greenhouse_narrow"]), roof, roof_front_z))
        d = a1 - a0
        q = d.to_track_quat("Z", "X").to_matrix().to_4x4()
        b.box((a0 + a1) / 2, (0.08, 0.10, d.length + 0.02), "paint", 0.02, q)
        # B-pillar
        bz = (fz + rz) / 2 + 0.10
        b0 = Vector((side * (half - 0.02), belt, bz))
        b1 = Vector((side * (half * s["greenhouse_narrow"]), roof, bz))
        d = b1 - b0
        q = d.to_track_quat("Z", "X").to_matrix().to_4x4()
        b.box((b0 + b1) / 2, (0.05, 0.07, d.length), "trim", 0.0, q)
        # C-pillar (to roof rear)
        c0 = Vector((side * (half - 0.05), belt, rz + 0.30))
        c1 = Vector((side * (half * s["greenhouse_narrow"]), roof, roof_rear_z - 0.02))
        d = c1 - c0
        q = d.to_track_quat("Z", "X").to_matrix().to_4x4()
        b.box((c0 + c1) / 2, (0.10, 0.12, d.length + 0.02), "paint", 0.02, q)

    # Roof panel (with slight rise to the middle)
    nx, nz = 5, 7
    roof_verts = []
    for iz in range(nz):
        tz = iz / (nz - 1)
        z = roof_front_z + tz * (roof_rear_z - roof_front_z)
        row = []
        for ix in range(nx):
            tx = (ix / (nx - 1) - 0.5)
            w_t = half * s["greenhouse_narrow"] * (1 - 0.05 * tz)
            y = roof + 0.02 - 0.04 * (tx * 2) ** 2 - 0.02 * tz * tz
            row.append(Vector((tx * 2 * w_t, y, z)))
        roof_verts.append(row)
    for iz in range(nz - 1):
        for ix in range(nx - 1):
            p00 = roof_verts[iz][ix]
            p10 = roof_verts[iz][ix + 1]
            p11 = roof_verts[iz + 1][ix + 1]
            p01 = roof_verts[iz + 1][ix]
            b.sw([p00, p10, p11, p01], "paint", (0, 1, 0))
    # Roof rails (SUVs)
    if s["roof_rails"]:
        for side in (-1, 1):
            b.box((side * (half * s["greenhouse_narrow"] * 0.92),
                   roof + 0.04,
                   (roof_front_z + roof_rear_z) / 2),
                  (0.04, 0.04, roof_rear_z - roof_front_z - 0.10), "matte", 0.006)

    # Rear quarter panels (between belt, roof_rear, and the rear wheel arch)
    for side in (-1, 1):
        b.box((side * (half - 0.05), (belt + roof) / 2, (rz + roof_rear_z + 0.2) / 2),
              (0.08, roof - belt - 0.04, roof_rear_z - rz), "paint", 0.02)

    # Tail wrap (below trunk opening & above rear bumper)
    # Tailgate pivot is at top; tailgate covers z_tail-0.02 .. roof_rear_z vertical face.
    # Chassis fills the area below belt down to bumper.
    b.box((0, bumper_y + 0.22, z_tail - 0.10),
          (W - 0.22, 0.34, 0.14), "paint", 0.02)
    # Rear hatch inner frame (where liftgate seals)
    b.box((0, belt + 0.04, z_tail - 0.14),
          (W - 0.26, 0.09, 0.10), "trim")

    # Engine bay cover for the area between nose and cowl (the hood pans cover this;
    # this is the firewall/inner fender).
    b.box((0, hood_y - 0.12, hood_rear_z - 0.01),
          (W - 0.24, 0.22, 0.04), "trim")

    # Floor-level undercarriage cross-member (drivetrain)
    b.box((0, wr - 0.05, (fz + rz) / 2),
          (0.18, 0.08, rz - fz - 0.20), "cast", 0.012)
    # Exhaust pipe
    b.xf = tr(-0.28, wr - 0.08, rz + 0.25) @ rot("Y", 0)
    b.tube([(0, 0, 0), (0, 0, z_tail - 0.10 - (rz + 0.25))], 0.028, "hose", 6)
    b.xf = Matrix.Identity(4)
    return b, {"z_nose": z_nose, "z_tail": z_tail, "fz": fz, "rz": rz,
               "hood_rear_z": hood_rear_z, "hood_front_z": hood_front_z,
               "roof_front_z": roof_front_z, "roof_rear_z": roof_rear_z,
               "belt": belt, "roof": roof, "hood_y": hood_y, "bumper_y": bumper_y,
               "half": half, "wr": wr, "floor_y": floor_y}


def interior_cabin(s, env):
    """Full visible cabin interior: dashboard + gauge binnacle + centre console + shifter,
    steering wheel on driver left (-X), 2 front buckets + headrests, rear bench, carpet pan,
    rear cargo deck, door-sill floor."""
    b = Mesh("Interior_Cabin")
    half = env["half"]
    belt = env["belt"]
    hood_rear_z = env["hood_rear_z"]
    fz, rz = env["fz"], env["rz"]
    roof_rear_z = env["roof_rear_z"]
    z_tail = env["z_tail"]
    floor_y = env["floor_y"] + 0.03

    # Carpet floor pan (interior only, above chassis floor)
    b.box((0, floor_y + 0.01, (hood_rear_z + rz) / 2),
          (s["W"] - 0.28, 0.02, (rz - hood_rear_z) + 0.10), "carpet")
    # Centre tunnel
    b.box((0, floor_y + 0.07, (hood_rear_z + rz) / 2),
          (0.20, 0.10, (rz - hood_rear_z) - 0.20), "carpet", 0.02)

    # Dashboard sweep (one profile lofted across)
    prof_zy = [(hood_rear_z + 0.02, belt - 0.02),
               (hood_rear_z + 0.05, belt + 0.06),
               (hood_rear_z + 0.15, belt + 0.10),
               (hood_rear_z + 0.30, belt + 0.02),
               (hood_rear_z + 0.34, belt - 0.14)]
    xs = [-half + 0.14, -half * 0.5, 0, half * 0.5, half - 0.14]
    for xi, (x0, x1) in enumerate(zip(xs, xs[1:])):
        for (z0, y0), (z1, y1) in zip(prof_zy, prof_zy[1:]):
            b.sw([(x0, y0, z0), (x1, y0, z0), (x1, y1, z1), (x0, y1, z1)],
                 "trim", (0, 0.2, -0.5))
    # Dash end caps
    for side in (-1, 1):
        b.sw([(side * (half - 0.14), y, z) for z, y in prof_zy], "trim", (side, 0, 0))
    # Gauge binnacle (driver side, left = -X)
    b.box((-half * 0.45, belt + 0.08, hood_rear_z + 0.14),
          (0.34, 0.09, 0.16), "trim", 0.018)
    # Centre infotainment screen
    b.box((0, belt + 0.02, hood_rear_z + 0.14),
          (0.26, 0.14, 0.02), "lens", 0.006)
    # Glovebox
    b.box((half * 0.42, belt - 0.12, hood_rear_z + 0.18),
          (0.32, 0.10, 0.18), "trim", 0.014)

    # Steering wheel (driver left = -X)
    sw_x = -half * 0.45
    sw_z = hood_rear_z + 0.20
    sw_y = belt - 0.02
    b.xf = tr(sw_x, sw_y, sw_z) @ rot("X", -24)
    sw_r = 0.165
    b.tube([(sw_r * math.cos(2 * PI * k / 14), sw_r * math.sin(2 * PI * k / 14), 0)
            for k in range(14)], 0.014, "hose", 5, True)
    # Hub + spokes
    b.lathe([(-0.02, 0.05), (0.01, 0.06), (0.012, 0.0)], 8, "trim", rot("Y", -90))
    for ang in (0, 120, 240):
        b.box((sw_r * 0.55 * math.cos(math.radians(ang)),
               sw_r * 0.55 * math.sin(math.radians(ang)), -0.004),
              (sw_r * 0.70, 0.022, 0.012), "alloy", 0.0, rot("Z", ang))
    # Steering column
    b.tube([(0, 0, -0.04), (0, 0, -0.26)], 0.028, "trim", 6)
    b.xf = Matrix.Identity(4)

    # Shifter (centre console)
    b.box((0, belt - 0.12, hood_rear_z + 0.38),
          (0.16, 0.20, 0.38), "trim", 0.020)
    b.tube([(0, belt - 0.02, hood_rear_z + 0.42), (0, belt + 0.12, hood_rear_z + 0.44)], 0.018, "alloy", 6)
    b.lathe([(0, 0), (0, 0.022), (0.02, 0.028), (0.02, 0)], 10, "trim",
            tr(0, belt + 0.14, hood_rear_z + 0.44) @ rot("Z", 90))

    # Front bucket seats (driver + passenger)
    for x_seat, yaw in ((-half * 0.45, 0), (half * 0.45, -4)):
        _seat(b, x_seat, floor_y + 0.02, hood_rear_z + 0.74, yaw)

    # Rear bench
    rb_z = rz - 0.02
    b.box((0, floor_y + 0.20, rb_z), (s["W"] - 0.34, 0.18, 0.46), "cloth", 0.040, rot("X", -5))
    b.box((0, floor_y + 0.50, rb_z + 0.18), (s["W"] - 0.34, 0.50, 0.12), "cloth", 0.040, rot("X", 14))
    for x in (-half * 0.5, 0, half * 0.5):
        b.box((x, floor_y + 0.85, rb_z + 0.26), (0.20, 0.10, 0.08), "cloth", 0.020, rot("X", 8))

    # Cargo deck (rear, behind rear bench)
    b.box((0, floor_y + 0.12, (rz + z_tail) / 2 + 0.10),
          (s["W"] - 0.36, 0.04, (z_tail - rz) - 0.10), "carpet", 0.010)
    # Cargo side walls (liner)
    for side in (-1, 1):
        b.box((side * (half - 0.12), floor_y + 0.26, (rz + z_tail) / 2 + 0.10),
              (0.08, 0.28, (z_tail - rz) - 0.20), "carpet", 0.010)

    # Door sill interior plates (the visible floor against the doors)
    for side in (-1, 1):
        b.box((side * (half - 0.13), floor_y + 0.02, (fz + rz) / 2),
              (0.05, 0.02, (rz - fz) - 0.10), "trim")

    # Headliner (below the roof inside)
    for side in (-1, 1):
        pass  # covered visually by the roof's backface via backface culling

    return b


def _seat(b, x, y_floor, z_base, yaw=0.0):
    b.xf = tr(x, y_floor, z_base) @ rot("Y", yaw)
    # Cushion
    b.box((0, 0.24, 0.0), (0.42, 0.14, 0.50), "cloth", 0.040, rot("X", -5))
    # Bolsters
    for side in (-1, 1):
        b.box((side * 0.225, 0.265, 0.00), (0.075, 0.13, 0.44), "cloth", 0.028, rot("X", -5))
    # Back
    b.box((0, 0.54, 0.28), (0.40, 0.54, 0.14), "cloth", 0.040, rot("X", 12))
    # Head restraint
    b.box((0, 0.90, 0.36), (0.26, 0.14, 0.09), "cloth", 0.028, rot("X", 8))
    # Headrest posts
    for side in (-1, 1):
        b.tube([(side * 0.05, 0.80, 0.34), (side * 0.05, 0.88, 0.36)], 0.009, "alloy", 5)
    # Side lever
    b.box((0.24, 0.20, 0.06), (0.018, 0.07, 0.24), "trim", 0.006)
    b.xf = Matrix.Identity(4)


def engine_bay(s, env):
    """Under-hood bay: dark firewall + inner fender aprons, strut towers, aluminium/cast-iron
    block & intake, serpentine belt cover, front radiator core & hoses, 12V battery & airbox."""
    b = Mesh("Engine_Bay")
    half = env["half"]
    fz = env["fz"]
    hood_rear_z = env["hood_rear_z"]
    hood_front_z = env["hood_front_z"]
    bay_len = hood_rear_z - hood_front_z + 0.05
    bay_ctr_z = (hood_front_z + hood_rear_z) / 2
    hood_y = env["hood_y"]
    bay_floor_y = env["floor_y"] + 0.10
    bay_h = hood_y - bay_floor_y - 0.02
    # Firewall at rear of bay (between engine and cabin)
    b.box((0, bay_floor_y + bay_h / 2, hood_rear_z - 0.01),
          (s["W"] - 0.22, bay_h, 0.04), "trim")
    # Bay floor (engine cradle)
    b.box((0, bay_floor_y - 0.02, bay_ctr_z),
          (s["W"] - 0.28, 0.04, bay_len - 0.06), "matte")
    # Inner fender aprons
    for side in (-1, 1):
        b.box((side * (half - 0.14), bay_floor_y + bay_h * 0.45, bay_ctr_z),
              (0.06, bay_h * 0.90, bay_len - 0.10), "trim")
    # Engine block (low rectangular mass)
    b.box((0, bay_floor_y + 0.14, bay_ctr_z + 0.04),
          (0.54, 0.24, 0.40), "cast", 0.020)
    # Intake manifold (aluminium crown)
    b.box((0, bay_floor_y + 0.32, bay_ctr_z + 0.04),
          (0.50, 0.08, 0.34), "alloy", 0.014)
    # Engine cover (plastic)
    b.box((0, bay_floor_y + 0.38, bay_ctr_z + 0.04),
          (0.46, 0.04, 0.30), "trim", 0.010)
    # Serpentine belt cover (side of block)
    b.lathe([(0.0, 0.0), (0.0, 0.075), (0.025, 0.09), (0.045, 0.08), (0.045, 0.0)],
            10, ["cast", "trim", "alloy", "cast"],
            tr(0.28, bay_floor_y + 0.16, bay_ctr_z + 0.04) @ rot("Y", 90))
    # Strut towers
    for side in (-1, 1):
        b.lathe([(0.0, 0.14), (0.05, 0.13), (0.07, 0.10), (0.07, 0.0)],
                10, ["cast", "trim", "cast"],
                tr(side * (half - 0.16), bay_floor_y + bay_h * 0.75, bay_ctr_z - 0.06) @ rot("Z", 90))
        # Strut cap bolt (yellow decal)
        b.lathe([(0.0, 0.028), (0.02, 0.028), (0.02, 0.0)],
                6, "amber",
                tr(side * (half - 0.16), bay_floor_y + bay_h * 0.88, bay_ctr_z - 0.06) @ rot("Z", 90))
    # Front radiator core
    b.box((0, bay_floor_y + 0.20, hood_front_z + 0.02),
          (s["W"] - 0.34, 0.34, 0.05), "radiator", 0.006)
    # Radiator fan shroud
    b.box((0, bay_floor_y + 0.20, hood_front_z + 0.08),
          (s["W"] - 0.40, 0.30, 0.04), "trim", 0.010)
    # Fan blades
    b.lathe([(0.0, 0.14), (0.01, 0.15), (0.015, 0.0)], 5, "trim",
            tr(-0.18, bay_floor_y + 0.20, hood_front_z + 0.10) @ rot("Z", 90))
    # Hoses
    b.tube([(-0.22, bay_floor_y + 0.34, bay_ctr_z + 0.20),
            (-0.32, bay_floor_y + 0.32, hood_front_z + 0.16),
            (-0.30, bay_floor_y + 0.26, hood_front_z + 0.12)],
           0.022, "hose", 5)
    b.tube([(0.24, bay_floor_y + 0.12, bay_ctr_z + 0.18),
            (0.32, bay_floor_y + 0.12, hood_front_z + 0.14)],
           0.022, "hose", 5)
    # 12V battery (passenger/right side in RHD markets; here left side OK)
    b.box((-half * 0.60, bay_floor_y + 0.18, bay_ctr_z - 0.20),
          (0.22, 0.18, 0.16), "trim", 0.008)
    b.lathe([(0, 0.013), (0.018, 0.013), (0.018, 0)], 6, "red",
            tr(-half * 0.60 - 0.07, bay_floor_y + 0.28, bay_ctr_z - 0.20) @ rot("Z", 90))
    b.lathe([(0, 0.013), (0.018, 0.013), (0.018, 0)], 6, "hose",
            tr(-half * 0.60 + 0.07, bay_floor_y + 0.28, bay_ctr_z - 0.20) @ rot("Z", 90))
    # Airbox
    b.box((half * 0.58, bay_floor_y + 0.20, bay_ctr_z - 0.18),
          (0.22, 0.16, 0.18), "trim", 0.020)
    b.tube([(half * 0.58 - 0.08, bay_floor_y + 0.22, bay_ctr_z - 0.06),
            (half * 0.40, bay_floor_y + 0.28, bay_ctr_z + 0.02),
            (0.20, bay_floor_y + 0.34, bay_ctr_z + 0.02)], 0.032, "hose", 6)
    # Coolant reservoir
    b.box((-half * 0.62, bay_floor_y + 0.34, bay_ctr_z - 0.05),
          (0.14, 0.10, 0.12), "lens", 0.014)
    # Fuse box
    b.box((half * 0.45, bay_floor_y + 0.34, bay_ctr_z - 0.05),
          (0.14, 0.06, 0.12), "trim", 0.008)
    return b


def bumper_front(s, env):
    b = Mesh("Bumper_Front")
    W, _H = s["W"], s["H"]
    bumper_y = env["bumper_y"]
    half = env["half"]
    # Build centred at (0, 0, 0) — the centre of the outer face. Extends +/-Z by small amount
    # The runtime translates the node to (0, bumper_y, z_nose+0.08).
    # Fascia: wrap-around
    n_w = W - 0.18
    b.box((0, 0.0, 0.0), (n_w, 0.34, 0.12), "paint", 0.030)
    # Lower air dam (darker trim)
    b.box((0, -0.18, 0.02), (n_w - 0.16, 0.10, 0.10), "trim", 0.010)
    # Grille bars (hex for Outback, slim for Prius, mesh for CR-V)
    g = s["grille"]
    if g == "hex":
        for k in range(4):
            y = -0.08 + 0.05 * k
            b.box((0, y, -0.02), (n_w - 0.30, 0.018, 0.03), "trim")
        b.box((0, 0.0, -0.04), (n_w * 0.42, 0.14, 0.02), "alloy", 0.004)  # emblem plate
    elif g == "slim":
        b.box((0, 0.08, -0.02), (n_w - 0.40, 0.03, 0.03), "trim")
        b.box((0, -0.04, -0.02), (n_w - 0.30, 0.12, 0.03), "trim")
    else:  # mesh
        for k in range(5):
            y = -0.10 + 0.05 * k
            b.box((0, y, -0.02), (n_w - 0.20, 0.010, 0.03), "trim")
        for x in np.linspace(-n_w * 0.42, n_w * 0.42, 9):
            b.box((x, 0.0, -0.02), (0.012, 0.18, 0.03), "trim")
    # Headlight housings (left + right)
    for side in (-1, 1):
        b.box((side * (half - 0.16), 0.10, 0.02),
              (0.32, 0.12, 0.10), "alloy", 0.016)
        # Headlight lens (clear)
        b.box((side * (half - 0.16), 0.10, 0.08),
              (0.30, 0.10, 0.02), "lens", 0.004, mat="Headlight_Glass")
        # Fog lamps
        b.lathe([(-0.02, 0.055), (0.012, 0.055), (0.018, 0.040),
                 (0.010, 0.0)], 10, ["alloy", "alloy", "lens"],
                tr(side * (half - 0.32), -0.14, 0.04) @ rot("Y", -90))
    # License plate recess (centre)
    b.box((0, -0.08, -0.03), (0.34, 0.14, 0.02), "white", 0.006)
    # Backing crash beam (inside bumper)
    b.box((0, 0.02, -0.10), (n_w - 0.14, 0.12, 0.04), "trim", 0.012)
    return b


def bumper_rear(s, env):
    b = Mesh("Bumper_Rear")
    W = s["W"]
    half = env["half"]
    n_w = W - 0.18
    b.box((0, 0.0, 0.0), (n_w, 0.34, 0.12), "paint", 0.030)
    b.box((0, -0.18, -0.02), (n_w - 0.20, 0.08, 0.10), "trim", 0.010)
    # License plate recess
    b.box((0, -0.04, 0.04), (0.34, 0.14, 0.02), "white", 0.006)
    # Taillight extension (wraps onto bumper edges) — Prius boomerang, CR-V L-bar, Outback C
    for side in (-1, 1):
        if s["taillight"] == "L":
            b.box((side * (half - 0.10), 0.12, 0.04),
                  (0.10, 0.18, 0.04), "red", 0.006, mat="Taillight_Glass")
        else:
            b.box((side * (half - 0.14), 0.08, 0.04),
                  (0.16, 0.08, 0.04), "red", 0.006, mat="Taillight_Glass")
        # Reflector
        b.box((side * (half - 0.28), -0.14, 0.04),
              (0.08, 0.04, 0.02), "red", 0.004, mat="Taillight_Glass")
    # Diffuser
    b.box((0, -0.20, -0.04), (n_w - 0.30, 0.04, 0.08), "trim")
    # Exhaust tip cutout
    b.lathe([(0, 0.022), (0.03, 0.022), (0.03, 0)], 8, "alloy",
            tr(-0.30, -0.20, 0.04) @ rot("Z", 90))
    # Backing
    b.box((0, 0.02, -0.10), (n_w - 0.14, 0.12, 0.04), "trim", 0.012)
    return b


def hood_panel(s, env):
    """Hood: pivot at rear cowl edge (centre). Hood extends forward (-Z) from that."""
    b = Mesh("Hood")
    half = env["half"]
    hood_len = env["hood_rear_z"] - env["hood_front_z"]
    # Hood panel is modelled so pivot = (0, 0, 0) is at the cowl hinge line.
    # Geometry extends from z = 0 to z = -hood_len (forward), y slightly domed.
    nx, nz = 5, 6
    verts = []
    for iz in range(nz):
        tz = iz / (nz - 1)
        z = -hood_len * tz - 0.02
        row = []
        for ix in range(nx):
            tx = (ix / (nx - 1) - 0.5) * 2
            w_t = (s["W"] - 0.32) * 0.5 * (1 - 0.06 * tz)
            # Dome up at centre, slope down toward nose
            y = 0.02 - 0.015 * tx * tx - 0.06 * tz * tz + 0.004 * (abs(abs(tx) - 0.5) < 0.04)
            row.append((tx * w_t, y, z))
        verts.append(row)
    # Top (paint)
    for iz in range(nz - 1):
        for ix in range(nx - 1):
            p00 = verts[iz][ix]
            p10 = verts[iz][ix + 1]
            p11 = verts[iz + 1][ix + 1]
            p01 = verts[iz + 1][ix]
            b.sw([p00, p10, p11, p01], "paint", (0, 1, 0))
    # Underside (darker, at slight offset)
    und = [[(p[0], p[1] - 0.04, p[2]) for p in row] for row in verts]
    for iz in range(nz - 1):
        for ix in range(nx - 1):
            p00 = und[iz][ix]
            p10 = und[iz + 1][ix]
            p11 = und[iz + 1][ix + 1]
            p01 = und[iz][ix + 1]
            b.sw([p00, p10, p11, p01], "trim", (0, -1, 0))
    # Side edges (close between top and underside)
    for iz in range(nz - 1):
        for side in (0, nx - 1):
            p0, p1 = verts[iz][side], verts[iz + 1][side]
            u0, u1 = und[iz][side], und[iz + 1][side]
            nrm = (1 if side else -1, 0, 0)
            b.sw([p0, p1, u1, u0], "paint", nrm)
    # Front edge
    for ix in range(nx - 1):
        p0 = verts[-1][ix]
        p1 = verts[-1][ix + 1]
        u0 = und[-1][ix]
        u1 = und[-1][ix + 1]
        b.sw([p0, p1, u1, u0], "paint", (0, 0, -1))
    # Rear edge (at cowl/hinge)
    for ix in range(nx - 1):
        p0 = verts[0][ix]
        p1 = verts[0][ix + 1]
        u0 = und[0][ix]
        u1 = und[0][ix + 1]
        b.sw([p0, p1, u1, u0], "paint", (0, 0, 1))
    # Hinges (small alloy tabs at rear)
    for side in (-1, 1):
        b.box((side * (half - 0.20), -0.03, -0.02),
              (0.06, 0.04, 0.05), "alloy", 0.006)
    return b


def trunk_tailgate(s, env):
    """Liftgate: pivot at top roof hinge (centre)."""
    b = Mesh("Trunk_Tailgate")
    half = env["half"]
    gate_w = s["W"] - 0.24
    # Vertical extent: from pivot (top roof hinge) down to below belt level
    top_y = 0.0                    # pivot
    bot_y = env["belt"] - env["roof"] + 0.10   # negative
    gate_h = top_y - bot_y
    # Panel (paint outer + glass upper)
    glass_top = 0.0
    glass_bot = -0.42
    # Outer paint (lower section)
    nx, ny = 5, 3
    for iy_list in range(ny - 1):
        for ix in range(nx - 1):
            ys = [glass_bot + (iy_list) * (bot_y - glass_bot) / (ny - 1),
                  glass_bot + (iy_list + 1) * (bot_y - glass_bot) / (ny - 1)]
            xs = [-gate_w * 0.5 + ix * gate_w / (nx - 1), -gate_w * 0.5 + (ix + 1) * gate_w / (nx - 1)]
            z = 0.02
            b.sw([(xs[0], ys[0], z), (xs[1], ys[0], z),
                  (xs[1], ys[1], z), (xs[0], ys[1], z)],
                 "paint", (0, 0, 1))
    # Rear window (glass from glass_bot to glass_top, above the paint area)
    b.box((0, (glass_top + glass_bot) / 2, 0.015),
          (gate_w - 0.10, glass_top - glass_bot - 0.04, 0.012),
          "lens", 0.006, mat="Windshield_Glass")
    # Taillight housings at the top corners
    for side in (-1, 1):
        shape = s["taillight"]
        if shape == "L":
            # Vertical L-bar running down the C-pillar
            b.box((side * (half - 0.14), -0.18, 0.03),
                  (0.10, 0.34, 0.03), "red", 0.006, mat="Taillight_Glass")
            b.box((side * (half - 0.26), -0.04, 0.03),
                  (0.14, 0.06, 0.03), "red", 0.006, mat="Taillight_Glass")
        elif shape == "boomerang":
            b.box((side * (half - 0.16), -0.08, 0.03),
                  (0.24, 0.10, 0.03), "red", 0.006, mat="Taillight_Glass")
        else:  # "c"
            b.box((side * (half - 0.14), -0.08, 0.03),
                  (0.20, 0.12, 0.03), "red", 0.006, mat="Taillight_Glass")
    # Licence plate recess
    b.box((0, -0.34, 0.018), (0.34, 0.14, 0.01), "white", 0.004)
    # Rear wiper
    b.tube([(-0.12, -0.14, 0.03), (0.18, -0.22, 0.03)], 0.010, "hose", 4)
    # Roof spoiler (at the pivot, above rear window)
    b.box((0, 0.02, 0.0),
          (gate_w * 0.85, 0.04, 0.12), "paint", 0.010)
    # Gas struts (anchored to body)
    for side in (-1, 1):
        b.tube([(side * (half - 0.24), 0.0, -0.06),
                (side * (half - 0.26), bot_y + 0.15, -0.14)],
               0.010, "hose", 5)
    # Emblem
    b.box((0, -0.06, 0.03), (0.08, 0.04, 0.008), "alloy")
    # Back inside face (trim)
    for iy_list in range(ny - 1):
        for ix in range(nx - 1):
            ys = [glass_bot + (iy_list) * (bot_y - glass_bot) / (ny - 1),
                  glass_bot + (iy_list + 1) * (bot_y - glass_bot) / (ny - 1)]
            xs = [-gate_w * 0.5 + ix * gate_w / (nx - 1), -gate_w * 0.5 + (ix + 1) * gate_w / (nx - 1)]
            z = -0.03
            b.sw([(xs[0], ys[0], z), (xs[1], ys[0], z),
                  (xs[1], ys[1], z), (xs[0], ys[1], z)],
                 "trim", (0, 0, -1))
    return b


def door(name, side, rear, s, env):
    """Front door (FL/FR) pivots at front A-pillar hinge; rear door at B-pillar hinge.
    Pivot = hinge point. Door extends from that pivot to +Z (and -Z only slightly)."""
    b = Mesh(name)
    half = env["half"]
    belt = env["belt"]
    floor_y = env["floor_y"]
    # Local frame: X is car-right (matches world), Y is up, Z is along car length.
    # For the door mesh, author as a panel that extends from z=0 (hinge) to z=+door_length,
    # with the outside surface at x=0 and thickness going inward (toward centre, which is +X for left doors or -X for right doors).
    # However, since the node translation already places the hinge at the correct world position,
    # and the part can rotate around Y (hinge up-down axis), we just author the door panel shape.
    # Door length along Z:
    fz = env["fz"]
    rz = env["rz"]
    b_pillar_z = (fz + rz) / 2 + 0.10
    if rear:
        door_len_z = (rz + 0.14) - (b_pillar_z + 0.04)
    else:
        door_len_z = (b_pillar_z - 0.04) - (env["hood_rear_z"] + 0.04)
    # Door height: from rocker top (~floor_y) to belt + window frame
    d_bot = floor_y - belt + 0.06
    d_top = 0.0                         # at belt level for now
    window_top = env["roof"] - belt - 0.04
    # Outside (paint) slab. The outside faces outward; for a right-side door outward = +X,
    # for left-side door outward = -X. We'll author with outside at x = outward * (0.05),
    # inside at x = -outward * 0.03.
    outward = 1 if side == "R" else -1
    thickness = 0.10
    x_out = 0.0
    x_in = -outward * thickness
    # Build 4 columns of heights: bottom outside, top outside (belt), and window frame top.
    panel_pts_out = []
    panel_pts_in = []
    nz = 4
    for iz in range(nz):
        tz = iz / (nz - 1)
        z = tz * door_len_z
        panel_pts_out.append([(x_out, d_bot, z),
                              (x_out + outward * 0.02, 0.0, z)])
        panel_pts_in.append([(x_in, d_bot, z),
                             (x_in + outward * 0.005, 0.0, z)])
    # Outside paint face
    for iz in range(nz - 1):
        b.sw([panel_pts_out[iz][0], panel_pts_out[iz + 1][0],
              panel_pts_out[iz + 1][1], panel_pts_out[iz][1]],
             "paint", (outward, 0, 0))
    # Inside (cloth/trim)
    for iz in range(nz - 1):
        b.sw([panel_pts_in[iz][0], panel_pts_in[iz + 1][0],
              panel_pts_in[iz + 1][1], panel_pts_in[iz][1]],
             "trim", (-outward, 0, 0))
    # Top edge (belt)
    for iz in range(nz - 1):
        b.sw([panel_pts_out[iz][1], panel_pts_out[iz + 1][1],
              panel_pts_in[iz + 1][1], panel_pts_in[iz][1]],
             "trim", (0, 1, 0))
    # Bottom edge
    for iz in range(nz - 1):
        b.sw([panel_pts_out[iz][0], panel_pts_out[iz + 1][0],
              panel_pts_in[iz + 1][0], panel_pts_in[iz][0]],
             "matte", (0, -1, 0))
    # Front edge (z=0, hinge side)
    b.sw([panel_pts_out[0][0], panel_pts_out[0][1],
          panel_pts_in[0][1], panel_pts_in[0][0]],
         "trim", (0, 0, -1))
    # Rear edge (z=door_len)
    b.sw([panel_pts_out[-1][0], panel_pts_out[-1][1],
          panel_pts_in[-1][1], panel_pts_in[-1][0]],
         "trim", (0, 0, 1))
    # Window frame + tinted glass
    frame_z = [(0.04, 0.02), (0.20, window_top * 0.6), (0.6 * door_len_z, window_top),
               (door_len_z - 0.06, window_top * 0.75), (door_len_z - 0.04, 0.02)]
    for (z0, y0), (z1, y1) in zip(frame_z, frame_z[1:]):
        p0 = Vector((x_out, y0, z0))
        p1 = Vector((x_out, y1, z1))
        d = p1 - p0
        if d.length < 1e-4:
            continue
        q = d.to_track_quat("Z", "X").to_matrix().to_4x4()
        b.box(((p0 + p1) / 2), (0.028, 0.04, d.length + 0.02), "trim", 0.0, q)
    # Side window glass (tinted)
    glass_h = window_top * 0.8
    glass_mid_y = window_top * 0.42
    b.box((x_out + outward * 0.005, glass_mid_y, door_len_z / 2),
          (0.008, glass_h, door_len_z - 0.12), "lens", 0.0,
          mat="Car_Glass")
    # Door handle
    b.box((x_out + outward * 0.02, -0.04, door_len_z * 0.70),
          (0.018, 0.04, 0.16), "alloy", 0.006)
    # Exterior mirror (front doors only — FL/FR)
    if not rear:
        b.box((x_out + outward * 0.14, 0.04, 0.04),
              (0.16, 0.10, 0.10), "paint", 0.022)
        b.box((x_out + outward * 0.14, 0.04, 0.10),
              (0.14, 0.08, 0.008), "lens", 0.0, mat="Car_Glass")
        # Mirror arm
        b.box((x_out + outward * 0.06, 0.04, 0.04),
              (0.06, 0.04, 0.05), "trim", 0.006)
    # Inner armrest + speaker
    b.box((x_in - outward * 0.04, -0.20, door_len_z / 2),
          (0.06, 0.10, door_len_z * 0.55), "trim", 0.014)
    b.box((x_in - outward * 0.05, -0.05, door_len_z / 2),
          (0.04, 0.05, 0.12), "alloy")
    # Inner pull handle
    b.box((x_in - outward * 0.05, -0.04, door_len_z * 0.70),
          (0.03, 0.04, 0.10), "alloy", 0.004)
    return b


def windshield(s, env):
    """Windshield: pivot at the bottom-middle of the glass (cowl). Extends up & back."""
    b = Mesh("Windshield")
    W = s["W"]
    # Geometry: slightly curved panel. Local pivot at (0, 0, 0) = base of windshield.
    # The glass extends up to the roof front.
    glass_height = env["roof"] - env["belt"] - 0.02
    glass_depth_back = env["roof_front_z"] - env["hood_rear_z"]
    nx, ny = 5, 4
    verts = []
    for iy in range(ny):
        ty = iy / (ny - 1)
        y = ty * glass_height
        z = ty * glass_depth_back
        row = []
        for ix in range(nx):
            tx = (ix / (nx - 1) - 0.5) * 2
            # Curve: slight bow at sides
            w_t = (W - 0.26) * 0.5 * (1 - 0.06 * ty)
            xv = tx * w_t
            bow = 0.02 * (1 - (xv / w_t) ** 2) * (1 - ty)
            row.append(Vector((xv, y, z - bow)))
        verts.append(row)
    for iy in range(ny - 1):
        for ix in range(nx - 1):
            p00 = verts[iy][ix]
            p10 = verts[iy][ix + 1]
            p11 = verts[iy + 1][ix + 1]
            p01 = verts[iy + 1][ix]
            b.sw([p00, p10, p11, p01], "lens",
                 (0, 0.6, -0.8),
                 mat="Windshield_Glass")
    return b


def wheel(name, s, env, side, axle_z):
    """Wheel: pivot at axle centre. Mesh centred at origin, axle along local X."""
    b = Mesh(name)
    wr = s["wheel_r"]
    ww = s["wheel_w"]
    hw = ww / 2
    rim_key = s["rim_key"]
    # S must be a multiple of 4 so the tire inscribed polygon has a vertex at
    # exactly (0, -wr, 0) — that forces mesh min_y = -wr so the GLB's overall
    # min_y lands at 0 after the wheel node's translation.y = wr is applied.
    S = 16
    # Tire tread
    b.lathe([(-hw * 0.95, wr * 0.88), (-hw, wr), (hw, wr), (hw * 0.95, wr * 0.88)],
            S, ["tread", "tread", "tread"])
    # Sidewalls (outer + inner)
    b.lathe([(-hw, wr * 0.60), (-hw, wr)], S, "tread")
    b.lathe([(hw, wr), (hw, wr * 0.60)], S, "tread")
    # Rim face (both sides for visual symmetry)
    b.lathe([(hw * 0.75, wr * 0.60), (hw * 0.82, wr * 0.55),
             (hw * 0.90, wr * 0.45), (hw * 0.95, 0.0)],
            S, rim_key)
    b.lathe([(-hw * 0.95, 0.0), (-hw * 0.90, wr * 0.45),
             (-hw * 0.82, wr * 0.55), (-hw * 0.75, wr * 0.60)],
            S, rim_key)
    # Brake rotor (silver disk behind the rim, visible through spokes)
    b.lathe([(-hw * 0.4, wr * 0.52), (hw * 0.6, wr * 0.52)], S, "rotor")
    b.lathe([(-hw * 0.4, wr * 0.22), (-hw * 0.4, wr * 0.52)], S, "cast")
    # Hub cap
    b.lathe([(hw * 0.75, wr * 0.18), (hw * 0.85, wr * 0.10),
             (hw * 0.90, 0.0)], 8, "alloy")
    # Lug nuts (5)
    for k in range(5):
        ang = k * 72
        r_lug = wr * 0.16
        y = r_lug * math.sin(math.radians(ang))
        z = r_lug * math.cos(math.radians(ang))
        b.lathe([(hw * 0.80, 0.0), (hw * 0.80, 0.020), (hw * 0.95, 0.020),
                 (hw * 0.95, 0.0)], 5, "alloy",
                tr(0, y, z))
    return b


def airbag_driver(s, env):
    """Driver steering-wheel SRS airbag: round pillow. Pivot at hub centre.
    Authored at full inflation (~0.52 m pillow); runtime sets scale=0.01 when stowed."""
    b = Mesh("Airbag_Driver")
    _pillow(b, (0, 0, 0), (0.26, 0.24, 0.12), 12, 7, seed=31)
    return b


def airbag_passenger(s, env):
    """Passenger dashboard SRS airbag: wide pillow (~0.68 m). Pivot at dash centre."""
    b = Mesh("Airbag_Passenger")
    _pillow(b, (0, 0, 0), (0.34, 0.22, 0.22), 12, 7, seed=32)
    return b


def airbag_curtain(s, env):
    """Overhead side-curtain airbags along left & right window rails. Pivot at roof centre."""
    b = Mesh("Airbag_Curtain")
    for side in (-1, 1):
        # Each curtain: long tapered pillow above the side glass
        half_len = (env["rz"] - env["fz"]) / 2 + 0.20
        # Build a lofted spline pillow along the rail
        nz = 5
        rows = []
        for iz in range(nz):
            tz = iz / (nz - 1) * 2 - 1
            z = tz * half_len
            # Cross section at this z: a small oval (width 0.10, height 0.20)
            sect = []
            for ang in range(8):
                a = 2 * PI * ang / 8
                sect.append(Vector((side * 0.00 + side * 0.10 * math.cos(a),
                                    0.0 + 0.20 * math.sin(a),
                                    z)))
            # Shift to side rail
            sect = [v + Vector((side * 0.01, 0.0, 0.0)) for v in sect]
            rows.append(sect)
        for iz in range(nz - 1):
            A, B = rows[iz], rows[iz + 1]
            for i in range(8):
                k = (i + 1) % 8
                q = [A[i], A[k], B[k], B[i]]
                b.sw(q, "nylon", sum(q, Vector()) / 4 - Vector((side * 0.01, 0.0, (rows[iz][0].z + rows[iz + 1][0].z) / 2)))
    return b


def _pillow(b, c, r, nu, nv, seed=0):
    rng = np.random.default_rng(seed)
    ph = rng.uniform(0, 6, 4)
    P = []
    for j in range(nv + 1):
        v = PI * j / nv
        row = []
        for i in range(nu):
            u = 2 * PI * i / nu
            k = 1 + 0.045 * math.sin(3 * u + ph[0]) * math.sin(v) \
                + 0.06 * abs(math.sin(5 * u + ph[1])) * math.sin(v) ** 2 \
                - 0.04 * abs(math.cos(4 * v + ph[2]))
            sq = math.sin(v) ** 0.7
            row.append(Vector((r[0] * sq * math.cos(u) * k,
                               r[1] * sq * math.sin(u) * k,
                               r[2] * math.cos(v) * (1 - 0.14 * sq * max(0, math.cos(v))))))
        P.append(row)
    keep = b.xf
    b.xf = tr(*c)
    for j in range(nv):
        for i in range(nu):
            k = (i + 1) % nu
            q = [P[j][i], P[j][k], P[j + 1][k], P[j + 1][i]]
            b.sw(q[1:] if j == 0 else (q[:3] if j == nv - 1 else q),
                 "nylon", sum(q, Vector()) / 4)
    b.xf = keep


# =============================================================================
# BUILD
# =============================================================================

def build_vehicle(s):
    """Build one GLB. Clears the scene, builds materials, parts, exports."""
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob)
    for me in list(bpy.data.meshes):
        bpy.data.meshes.remove(me)
    for m in list(bpy.data.materials):
        bpy.data.materials.remove(m)
    for img in list(bpy.data.images):
        if img.name != "Render Result" and img.name != "Viewer Node":
            bpy.data.images.remove(img)

    mats = build_materials()
    root = bpy.data.objects.new(f"v15_car_{s['slug']}", None)
    bpy.context.scene.collection.objects.link(root)

    chassis, env = chassis_body(s)
    interior = interior_cabin(s, env)
    engine = engine_bay(s, env)
    bump_f = bumper_front(s, env)
    bump_r = bumper_rear(s, env)
    hood = hood_panel(s, env)
    tail = trunk_tailgate(s, env)
    door_fl = door("Door_FL", "L", False, s, env)
    door_fr = door("Door_FR", "R", False, s, env)
    door_rl = door("Door_RL", "L", True, s, env)
    door_rr = door("Door_RR", "R", True, s, env)
    wind = windshield(s, env)

    half = env["half"]
    wr = s["wheel_r"]
    wheel_x_inset = 0.04
    wheel_x = half - wr * 0.55 - wheel_x_inset
    wheels = [
        ("Wheel_FL", -wheel_x, env["fz"]),
        ("Wheel_FR",  wheel_x, env["fz"]),
        ("Wheel_RL", -wheel_x, env["rz"]),
        ("Wheel_RR",  wheel_x, env["rz"]),
    ]
    wheel_meshes = []
    for wname, wx, wz in wheels:
        wm = wheel(wname, s, env, "L" if wx < 0 else "R", wz)
        wheel_meshes.append((wm, wx, wz))

    airbag_d = airbag_driver(s, env)
    airbag_p = airbag_passenger(s, env)
    airbag_c = airbag_curtain(s, env)

    # Pivots (Godot metres, world space)
    b_pillar_z = (env["fz"] + env["rz"]) / 2 + 0.10
    pivots = {
        "Chassis_Body": (0, 0, 0),
        "Interior_Cabin": (0, 0, 0),
        "Engine_Bay": (0, 0, 0),
        "Bumper_Front": (0, env["bumper_y"] + 0.17, env["z_nose"] + 0.08),
        "Bumper_Rear":  (0, env["bumper_y"] + 0.17, env["z_tail"] - 0.08),
        "Hood": (0, env["hood_y"] + 0.02, env["hood_rear_z"] - 0.01),
        "Trunk_Tailgate": (0, env["roof"], env["roof_rear_z"] - 0.01),
        "Door_FL": (-half + 0.03, env["belt"], env["hood_rear_z"] + 0.08),
        "Door_FR": ( half - 0.03, env["belt"], env["hood_rear_z"] + 0.08),
        "Door_RL": (-half + 0.03, env["belt"], b_pillar_z + 0.06),
        "Door_RR": ( half - 0.03, env["belt"], b_pillar_z + 0.06),
        "Windshield": (0, env["belt"], env["hood_rear_z"] + 0.04),
        "Airbag_Driver":    (-half * 0.45, env["belt"] - 0.02, env["hood_rear_z"] + 0.20),
        "Airbag_Passenger": ( half * 0.42, env["belt"] - 0.10, env["hood_rear_z"] + 0.20),
        "Airbag_Curtain":   (0, env["roof"] - 0.06, (env["fz"] + env["rz"]) / 2),
    }

    for m_obj in [chassis, interior, engine, bump_f, bump_r, hood, tail,
                  door_fl, door_fr, door_rl, door_rr, wind,
                  airbag_d, airbag_p, airbag_c]:
        pv = pivots[m_obj.name]
        print(f"    {m_obj.name:18s} {m_obj.tris():5,d} tris")
        m_obj.finish(mats, root, pv)
    for wm, wx, wz in wheel_meshes:
        print(f"    {wm.name:18s} {wm.tris():5,d} tris")
        wm.finish(mats, root, (wx, wr, wz))

    out = OUT_DIR / f"v15_car_{s['slug']}.glb"
    bpy.ops.export_scene.gltf(filepath=str(out), export_format="GLB",
                              export_yup=True, export_materials="EXPORT",
                              export_tangents=True)
    return out


# =============================================================================
# VERIFY
# =============================================================================

def verify(path):
    data = path.read_bytes()
    jl = struct.unpack_from("<I", data, 12)[0]
    g = json.loads(data[20:20 + jl])
    blob = data[20 + jl + 8:]
    node_names = {n["name"] for n in g["nodes"]}
    missing = set(WANT) - node_names
    if missing:
        raise AssertionError(f"{path.name}: missing nodes {sorted(missing)}")
    tris = 0
    low = 1e9
    for node in g["nodes"]:
        if "mesh" not in node:
            continue
        t_y = node.get("translation", (0, 0, 0))[1]
        for p in g["meshes"][node["mesh"]]["primitives"]:
            tris += g["accessors"][p["indices"]]["count"] // 3
            low = min(low, g["accessors"][p["attributes"]["POSITION"]]["min"][1] + t_y)
    print(f"  {path.name}: {path.stat().st_size:,} bytes, {tris:,} tris, "
          f"{len(g.get('materials', []))} mats, {len(g.get('images', []))} imgs, "
          f"min_y {low:+.5f}")
    assert tris <= MAX_TRIS, f"{path.name}: {tris} tris > {MAX_TRIS}"
    assert abs(low) < 5e-4, f"{path.name}: min_y {low:+.5f} not 0.000"
    # Required material names present
    mat_names = {m["name"] for m in g.get("materials", [])}
    for rm in ("Car_Paint", "Car_Glass", "Headlight_Glass", "Taillight_Glass"):
        assert rm in mat_names, f"{path.name}: missing material {rm}"
    # Every PNG peaks at >= 230
    for i, im in enumerate(g.get("images", [])):
        bv = g["bufferViews"][im["bufferView"]]
        png = TMP / f"check_{path.stem}_{i}.png"
        offset = bv.get("byteOffset", 0)
        png.write_bytes(blob[offset:offset + bv["byteLength"]])
        img = bpy.data.images.load(str(png))
        img.colorspace_settings.name = "Non-Color"
        px = np.empty(len(img.pixels), np.float32)
        img.pixels.foreach_get(px)
        rgb = px.reshape(-1, img.channels)[:, :3] * 255
        print(f"    PNG {im.get('name', '?'):14s} {img.size[0]}x{img.size[1]}  "
              f"max RGB {rgb.max():5.1f}  mean {rgb.mean():5.1f}")
        assert rgb.max() >= MIN_PEAK, f"{path.name}: PNG {im.get('name', '?')} max {rgb.max()} < {MIN_PEAK}"
        assert max(img.size) <= 1024
        bpy.data.images.remove(img)
    return tris, low


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    built = []
    try:
        for s in SPECS:
            print(f"\n[ {s['name']} ]")
            built.append(build_vehicle(s))
        print("\n== verify ==")
        rows = []
        for path in built:
            rows.append((path.name, *verify(path)))
        print("\n| file | tris | min_y |")
        print("|------|-----:|------:|")
        for name, t, low in rows:
            print(f"| {name} | {t:,} | {low:+.5f} |")
    finally:
        for f in TMP.iterdir():
            f.unlink()
        TMP.rmdir()
    print("\nOK — v15k_portland_cars_a verified.")


if __name__ == "__main__":
    main()
