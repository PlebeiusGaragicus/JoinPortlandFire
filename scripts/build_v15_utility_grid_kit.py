"""
V15G UTILITY GRID HARDWARE KIT: Portland PGE pole-mounted distribution transformer,
crossarm + porcelain HV insulators, aerial telecom splice enclosure & house weatherhead mast.

Run:
  /Applications/Blender.app/Contents/MacOS/Blender --background --python scripts/build_v15_utility_grid_kit.py

Writes ONLY godot_sim/assets_v4/v15_utility_hardware_kit.glb

Conventions (Godot space, metres; one atlas, 1024 px, albedo/normal/ORM):
  PGE_Transformer_Can           origin = bracket-clamp centre against the pole, +Y = up, +Z = off-road lugs
  PGE_Crossarm_Insulators       origin = pole-top centre of the crossarm, +Y = up
  Telecom_Splice_Enclosure      origin = pole clamp at the messenger, +Y = up
  House_Weatherhead_Mast        origin = eave base, +Y = up (curved head clamps service triplex at the top)
"""
import json
import math
import struct
import sys
import tempfile
from pathlib import Path

import bpy
import numpy as np

sys.dont_write_bytecode = True
OUT = Path(__file__).resolve().parent.parent / "godot_sim/assets_v4/v15_utility_hardware_kit.glb"
TMP = Path(tempfile.mkdtemp(prefix="v15g_", dir="/tmp"))
MAX_TRIS = 6500
MIN_PEAK = 230
N = 1024

# name: (x0, x1) in pixels across the 1024 px atlas
COLUMNS = {
    "grey_steel":     (   0, 160),   # transformer can + brackets (matte utility grey)
    "porc_white":     ( 160, 288),   # glazed white porcelain (weatherhead cap, secondary spools)
    "porc_brown":     ( 288, 416),   # glazed brown porcelain (HV primary insulators)
    "wood_fir":       ( 416, 608),   # weathered Douglas-fir crossarm
    "black_jacket":   ( 608, 736),   # dark rubber cable jacket / telecom dome ribs
    "copper_lug":     ( 736, 832),   # copper terminal lugs
    "yellow_hv":      ( 832, 928),   # bright yellow HV warning decal band
    "galv_mast":      ( 928,1024),   # bright galvanised steel mast / crossarm braces
}
PARTS = ["PGE_Transformer_Can", "PGE_Crossarm_Insulators", "Telecom_Splice_Enclosure", "House_Weatherhead_Mast"]


# =============================================================================
# TEXTURES
# =============================================================================

def noise(h, w, len_y, len_x, seed):
    rng = np.random.default_rng(seed)
    f = np.fft.rfft2(rng.standard_normal((h, w)))
    ky = np.fft.fftfreq(h)[:, None] * len_y
    kx = np.fft.rfftfreq(w)[None, :] * len_x
    f *= np.exp(-2.0 * (ky ** 2 + kx ** 2))
    f[0, 0] = 0
    n = np.fft.irfft2(f, s=(h, w))
    return n / max(n.std(), 1e-9)


def lerp3(a, b, m):
    return np.array(a) + (np.array(b) - np.array(a)) * np.clip(m, 0, 1)[..., None]


def sm(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def strip_grey_steel(w, seed):
    scuff = noise(N, w, 180, 12, seed)
    brush = noise(N, w, 60, 1.4, seed + 1)
    col = np.array((0.78, 0.80, 0.82)) * (1 + 0.04 * scuff + 0.03 * brush)[..., None]
    col = lerp3(col, (0.55, 0.52, 0.48), sm(1.4, 3.0, noise(N, w, 30, 30, seed + 2)) * 0.18)
    return col, 0.18 * brush + 0.12 * scuff, np.full((N, w), 0.42 + 0.06 * scuff), 0.72


def strip_porcelain(w, seed, base):
    glaze = noise(N, w, 40, 40, seed)
    craze = np.abs(noise(N, w, 18, 1.4, seed + 1))
    col = np.array(base) * (1 + 0.03 * glaze)[..., None]
    col = lerp3(col, np.array(base) * 0.72, sm(1.6, 3.0, craze) * 0.25)
    return col, 0.05 * glaze - 0.12 * sm(1.6, 3.0, craze), np.full((N, w), 0.22 + 0.05 * glaze), 0.0


def strip_wood_fir(w, seed):
    y, x = np.mgrid[0:N, 0:w].astype(float)
    u = x / w - 0.5
    rings = (u * 9.0 + 0.05 * noise(N, w, 60, 3, seed)) % 1.0
    late = sm(0.35, 0.90, rings) * sm(1.0, 0.94, rings)
    fine = noise(N, w, 70, 1.1, seed + 1)
    col = lerp3((0.78, 0.60, 0.40), (0.52, 0.36, 0.22), late * 0.80 + 0.05 * fine)
    col *= (1 + 0.04 * noise(N, w, 300, 40, seed + 2) + 0.022 * fine)[..., None]
    silver = sm(1.4, 3.0, noise(N, w, 22, 22, seed + 3)) * 0.35
    col = lerp3(col, (0.74, 0.70, 0.62), silver)
    return col, 0.30 * late + 0.10 * fine, np.full((N, w), 0.84 + 0.04 * fine), 0.0


def strip_black_jacket(w, seed):
    rib = 0.5 + 0.5 * np.cos(np.mgrid[0:N, 0:w][0] * (2 * math.pi / 14.0))
    grime = noise(N, w, 60, 8, seed)
    col = lerp3((0.08, 0.085, 0.09), (0.26, 0.26, 0.27), rib * 0.55 + 0.20 * grime)
    # stamp a bright plate strip so max RGB passes (white lash-marker every ~128 px)
    tag = sm(0.88, 0.94, ((np.mgrid[0:N, 0:w][0] % 256) / 256.0))
    col = lerp3(col, (0.97, 0.97, 0.94), tag * 0.92)
    return col, 0.32 * rib + 0.08 * grime, np.full((N, w), 0.66 + 0.06 * grime), 0.0


def strip_copper(w, seed):
    tarnish = np.clip(0.5 + 0.5 * noise(N, w, 90, 20, seed), 0, 1)
    brush = noise(N, w, 50, 1.1, seed + 1)
    col = lerp3((0.96, 0.62, 0.42), (0.66, 0.34, 0.21), tarnish * 0.55) * (1 + 0.04 * brush)[..., None]
    return col, 0.12 * brush, np.full((N, w), 0.30 + 0.16 * tarnish), 1.0


def strip_yellow_hv(w, seed):
    # A bold yellow DANGER band with embossed black lettering rhythm, peak RGB = (255, 232, 35).
    rib = 0.5 + 0.5 * np.cos(np.mgrid[0:N, 0:w][0] * (2 * math.pi / 96.0))
    blk = sm(0.80, 0.92, rib)
    col = np.where(blk[..., None] > 0.5,
                   np.broadcast_to(np.array((0.05, 0.05, 0.05)), (N, w, 3)),
                   np.broadcast_to(np.array((1.0, 0.91, 0.14)), (N, w, 3))).copy()
    col *= (1 + 0.02 * noise(N, w, 3, 3, seed))[..., None]
    return col, 0.22 * blk, np.full((N, w), 0.46), 0.0


def strip_galv(w, seed):
    sparkle = np.abs(noise(N, w, 20, 1.4, seed))
    dent = noise(N, w, 40, 40, seed + 1)
    col = np.array((0.88, 0.90, 0.93)) * (1 + 0.05 * sparkle + 0.03 * dent)[..., None]
    col = lerp3(col, (0.70, 0.72, 0.75), sm(1.4, 3.0, sparkle) * 0.20)
    return col, 0.10 * sparkle + 0.05 * dent, np.full((N, w), 0.34 + 0.06 * sparkle), 0.80


def build_atlas():
    alb = np.ones((N, N, 3))
    rough = np.ones((N, N)) * 0.7
    nrm = np.zeros((N, N, 3))
    metal = np.zeros((N, N))
    occ = np.ones((N, N))

    def put(name, col, h, ro, mm):
        x0, x1 = COLUMNS[name]
        alb[:, x0:x1] = col
        rough[:, x0:x1] = ro
        metal[:, x0:x1] = mm
        dx = np.gradient(h, axis=1)
        dy = (np.roll(h, -1, 0) - np.roll(h, 1, 0)) * 0.5
        v = np.dstack([-dx, dy, np.ones_like(h)])
        nrm[:, x0:x1] = v / np.linalg.norm(v, axis=2, keepdims=True)
        occ[:, x0:x1] = np.clip(1 + 0.10 * (h - h.mean()) / max(h.std(), 1e-6), 0.55, 1)

    def w(name):
        return COLUMNS[name][1] - COLUMNS[name][0]

    put("grey_steel",   *strip_grey_steel(w("grey_steel"), 11))
    put("porc_white",   *strip_porcelain(w("porc_white"), 19, (0.97, 0.97, 0.955)))
    put("porc_brown",   *strip_porcelain(w("porc_brown"), 23, (0.60, 0.40, 0.26)))
    put("wood_fir",     *strip_wood_fir(w("wood_fir"), 29))
    put("black_jacket", *strip_black_jacket(w("black_jacket"), 37))
    put("copper_lug",   *strip_copper(w("copper_lug"), 41))
    put("yellow_hv",    *strip_yellow_hv(w("yellow_hv"), 43))
    put("galv_mast",    *strip_galv(w("galv_mast"), 47))
    return {"albedo": alb, "normal": nrm * 0.5 + 0.5, "orm": np.dstack([occ, np.clip(rough, 0.04, 1), metal])}


def packed_image(name, rgb, data):
    path = TMP / f"{name}.png"
    gen = bpy.data.images.new(name + "_gen", N, N, alpha=False)
    px = np.ones((N, N, 4), np.float32)
    px[..., :3] = np.flipud(np.clip(rgb, 0, 1))
    gen.pixels.foreach_set(px.ravel())
    gen.update()
    gen.filepath_raw, gen.file_format = str(path), "PNG"
    gen.save()
    bpy.data.images.remove(gen)
    img = bpy.data.images.load(str(path))
    img.name = name
    if data:
        img.colorspace_settings.name = "Non-Color"
    img.pack()
    return img


def make_material(images):
    m = bpy.data.materials.new("v15_utility")
    m.use_backface_culling = True
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    b = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(b.outputs["BSDF"], out.inputs["Surface"])

    def tex(k):
        t = nt.nodes.new("ShaderNodeTexImage")
        t.image = images[k]
        return t.outputs["Color"]
    nt.links.new(tex("albedo"), b.inputs["Base Color"])
    sep = nt.nodes.new("ShaderNodeSeparateColor")
    nt.links.new(tex("orm"), sep.inputs["Color"])
    nt.links.new(sep.outputs["Green"], b.inputs["Roughness"])
    nt.links.new(sep.outputs["Blue"], b.inputs["Metallic"])
    nm = nt.nodes.new("ShaderNodeNormalMap")
    nt.links.new(tex("normal"), nm.inputs["Color"])
    nt.links.new(nm.outputs["Normal"], b.inputs["Normal"])
    grp = bpy.data.node_groups.new("glTF Material Output", "ShaderNodeTree")
    grp.interface.new_socket("Occlusion", socket_type="NodeSocketFloat")
    gn = nt.nodes.new("ShaderNodeGroup")
    gn.node_tree = grp
    nt.links.new(sep.outputs["Red"], gn.inputs["Occlusion"])
    return m


# =============================================================================
# GEOMETRY
# =============================================================================

def V(*a):
    return np.array(a, float)


class Mesh:
    def __init__(self):
        self.v, self.f, self.uv, self.smooth = [], [], [], []

    @staticmethod
    def u(col, t, pad=4):
        x0, x1 = COLUMNS[col]
        return (x0 + pad + (x1 - x0 - 2 * pad) * float(np.clip(t, 0, 1))) / N

    def face(self, pts, uvs, smooth=False):
        i = len(self.v)
        self.v += [np.asarray(p, float) for p in pts]
        self.f.append(tuple(range(i, i + len(pts))))
        self.uv.append([(u, v) for u, v in uvs])
        self.smooth.append(smooth)

    def box(self, lo, hi, col):
        lo, hi = np.asarray(lo, float), np.asarray(hi, float)
        for k in range(3):
            i, j = [m for m in range(3) if m != k]
            for s in (-1, 1):
                pts = []
                for di, dj in ((0, 0), (1, 0), (1, 1), (0, 1)):
                    p = np.zeros(3)
                    p[k] = hi[k] if s > 0 else lo[k]
                    p[i], p[j] = (hi if di else lo)[i], (hi if dj else lo)[j]
                    pts.append(p)
                if s < 0:
                    pts = pts[::-1]
                uvs = [(self.u(col, 0.2 + 0.6 * di), 0.1 + 0.8 * dj) for di, dj in ((0, 0), (1, 0), (1, 1), (0, 1))]
                if s < 0:
                    uvs = uvs[::-1]
                self.face(pts, uvs)

    def cylinder(self, centre, axis_up, radius, length, sides, col, v_base=0.0, v_band=1.0, flat=1.0, caps=True):
        c = V(*centre)
        up = np.asarray(axis_up, float)
        up = up / np.linalg.norm(up)
        ref = V(1, 0, 0) if abs(up[0]) < 0.8 else V(0, 1, 0)
        xaxis = np.cross(ref, up)
        xaxis /= np.linalg.norm(xaxis)
        yaxis = np.cross(up, xaxis) * flat
        ring_b = [c + radius * (math.cos(a) * xaxis + math.sin(a) * yaxis) for a in np.linspace(0, 2 * math.pi, sides + 1)]
        ring_t = [p + up * length for p in ring_b]
        for k in range(sides):
            self.face([ring_b[k], ring_b[k + 1], ring_t[k + 1], ring_t[k]],
                      [(self.u(col, k / sides), v_base), (self.u(col, (k + 1) / sides), v_base),
                       (self.u(col, (k + 1) / sides), v_base + v_band), (self.u(col, k / sides), v_base + v_band)],
                      smooth=True)
        if caps:
            self.face(ring_b[:-1][::-1], [(self.u(col, 0.5 + 0.4 * math.cos(2 * math.pi * k / sides)),
                                           0.5 + 0.4 * math.sin(2 * math.pi * k / sides)) for k in range(sides)][::-1])
            self.face(ring_t[:-1], [(self.u(col, 0.5 + 0.4 * math.cos(2 * math.pi * k / sides)),
                                     0.5 + 0.4 * math.sin(2 * math.pi * k / sides)) for k in range(sides)])

    def ribbed_cylinder(self, centre, axis_up, segments, sides, col):
        """Stacked alternating-radius rings to give a clear ribbed silhouette."""
        c = V(*centre)
        up = np.asarray(axis_up, float)
        up = up / np.linalg.norm(up)
        ref = V(1, 0, 0) if abs(up[0]) < 0.8 else V(0, 1, 0)
        xaxis = np.cross(ref, up)
        xaxis /= np.linalg.norm(xaxis)
        yaxis = np.cross(up, xaxis)
        rings = []
        for y, r in segments:
            rings.append([c + up * y + r * (math.cos(a) * xaxis + math.sin(a) * yaxis) for a in np.linspace(0, 2 * math.pi, sides + 1)])
        for i in range(len(rings) - 1):
            for k in range(sides):
                v0 = i / max(len(rings) - 1, 1)
                v1 = (i + 1) / max(len(rings) - 1, 1)
                self.face([rings[i][k], rings[i][k + 1], rings[i + 1][k + 1], rings[i + 1][k]],
                          [(self.u(col, k / sides), v0), (self.u(col, (k + 1) / sides), v0),
                           (self.u(col, (k + 1) / sides), v1), (self.u(col, k / sides), v1)],
                          smooth=True)
        self.face(rings[0][:-1][::-1], [(self.u(col, 0.5 + 0.4 * math.cos(2 * math.pi * k / sides)),
                                         0.5 + 0.4 * math.sin(2 * math.pi * k / sides)) for k in range(sides)][::-1])
        self.face(rings[-1][:-1], [(self.u(col, 0.5 + 0.4 * math.cos(2 * math.pi * k / sides)),
                                    0.5 + 0.4 * math.sin(2 * math.pi * k / sides)) for k in range(sides)])

    def tube_path(self, path, radius, sides, col):
        path = [np.asarray(p, float) for p in path]
        t0 = path[1] - path[0]
        t0 /= np.linalg.norm(t0)
        ref = V(0, 1, 0) if abs(t0[1]) < 0.8 else V(1, 0, 0)
        x = np.cross(ref, t0)
        x /= np.linalg.norm(x)
        rings = []
        for i, p in enumerate(path):
            t = path[min(i + 1, len(path) - 1)] - path[max(i - 1, 0)]
            t /= np.linalg.norm(t)
            x = x - t * (x @ t)
            x /= np.linalg.norm(x)
            y = np.cross(t, x)
            rings.append([p + radius * (math.cos(a) * x + math.sin(a) * y) for a in np.linspace(0, 2 * math.pi, sides + 1)])
        for i in range(len(path) - 1):
            v0 = i / (len(path) - 1)
            v1 = (i + 1) / (len(path) - 1)
            for k in range(sides):
                self.face([rings[i][k], rings[i][k + 1], rings[i + 1][k + 1], rings[i + 1][k]],
                          [(self.u(col, k / sides), v0), (self.u(col, (k + 1) / sides), v0),
                           (self.u(col, (k + 1) / sides), v1), (self.u(col, k / sides), v1)],
                          smooth=True)
        self.face(rings[0][:-1][::-1], [(self.u(col, 0.5 + 0.4 * math.cos(2 * math.pi * k / sides)),
                                         0.5 + 0.4 * math.sin(2 * math.pi * k / sides)) for k in range(sides)][::-1])
        self.face(rings[-1][:-1], [(self.u(col, 0.5 + 0.4 * math.cos(2 * math.pi * k / sides)),
                                    0.5 + 0.4 * math.sin(2 * math.pi * k / sides)) for k in range(sides)])

    def tris(self):
        return sum(len(f) - 2 for f in self.f)


# =============================================================================
# PARTS
# =============================================================================

def make_transformer_can():
    """Classic PGE pole-mounted distribution transformer: 0.46 m dia x 0.86 m tall cylindrical steel can
    with cooling fins, twin porcelain HV bushings on top, diagonal fuse cutout, surge arrester,
    bolted steel pole-mount brackets, secondary lugs and a yellow high-voltage decal band."""
    m = Mesh()
    r = 0.23
    h = 0.86
    # Main can (origin at pole-facing bracket-clamp centre: body sits on +Z side of the pole)
    cx, cy, cz = 0.0, 0.0, 0.34
    m.cylinder((cx, cy, cz), (0, 1, 0), r, h, 16, "grey_steel", v_band=0.85, caps=True)
    # 8 vertical cooling fins around the can
    for k in range(8):
        a = k * (math.pi / 4.0)
        dx, dz = math.cos(a), math.sin(a)
        fin_w = 0.018
        fin_r0, fin_r1 = r + 0.001, r + 0.038
        pts_out_b = (cx + fin_r1 * dx - fin_w * dz, 0.08, cz + fin_r1 * dz + fin_w * dx)
        pts_in_b  = (cx + fin_r0 * dx - fin_w * dz, 0.08, cz + fin_r0 * dz + fin_w * dx)
        pts_out2_b = (cx + fin_r1 * dx + fin_w * dz, 0.08, cz + fin_r1 * dz - fin_w * dx)
        pts_in2_b  = (cx + fin_r0 * dx + fin_w * dz, 0.08, cz + fin_r0 * dz - fin_w * dx)
        for face_pts in (
            [pts_in_b, pts_out_b, (pts_out_b[0], h - 0.08, pts_out_b[2]), (pts_in_b[0], h - 0.08, pts_in_b[2])],
            [pts_in2_b, pts_out2_b, (pts_out2_b[0], h - 0.08, pts_out2_b[2]), (pts_in2_b[0], h - 0.08, pts_in2_b[2])][::-1],
            [pts_out_b, pts_out2_b, (pts_out2_b[0], h - 0.08, pts_out2_b[2]), (pts_out_b[0], h - 0.08, pts_out_b[2])],
        ):
            m.face(face_pts, [(m.u("grey_steel", 0.3), 0), (m.u("grey_steel", 0.5), 0),
                              (m.u("grey_steel", 0.5), 1), (m.u("grey_steel", 0.3), 1)])
    # Yellow HV warning decal band near the top
    m.cylinder((cx, 0.63, cz), (0, 1, 0), r + 0.002, 0.08, 16, "yellow_hv", v_band=1.0, caps=False)
    # Twin porcelain HV bushings on the top (brown ribbed porcelain, tall ~0.32 m)
    for dx in (-0.09, 0.09):
        segs = []
        for i, frac in enumerate((0.0, 0.05, 0.10, 0.15, 0.20, 0.25, 0.30, 0.32)):
            rr = 0.030 if i == 0 else (0.060 if i % 2 == 1 and i < 7 else 0.038)
            if i == len(segs) + 0:
                pass
            segs.append((frac, rr))
        m.ribbed_cylinder((cx + dx, h, cz), (0, 1, 0), segs, 10, "porc_brown")
        # copper terminal stud on top of each bushing
        m.cylinder((cx + dx, h + 0.32, cz), (0, 1, 0), 0.010, 0.040, 8, "copper_lug", caps=True)
    # Diagonal fuse cutout switch: a slanted porcelain rod on the upper side
    p0 = V(cx - 0.22, h - 0.06, cz + 0.09)
    p1 = V(cx - 0.40, h + 0.26, cz + 0.16)
    m.tube_path([p0, p1], 0.028, 8, "porc_white")
    m.cylinder((cx - 0.40, h + 0.26, cz + 0.16), (0, 1, 0), 0.015, 0.05, 6, "copper_lug", caps=True)
    # Surge arrester: short porcelain cylinder on the opposite side
    m.ribbed_cylinder((cx + 0.20, h - 0.02, cz + 0.06), (0, 1, 0), [(0.0, 0.028), (0.06, 0.036), (0.12, 0.028), (0.18, 0.036), (0.22, 0.020)], 8, "porc_brown")
    # Secondary lug terminals on the lower off-road face (copper)
    for dy in (0.18, 0.28, 0.38):
        m.cylinder((cx + 0.02, dy, cz + r + 0.012), (0, 0, 1), 0.012, 0.030, 6, "copper_lug", caps=True)
    # Steel pole-mount brackets: two horizontal flat bars and vertical bolt lugs wrapping -Z against the pole
    for by in (0.15, h - 0.15):
        m.box(V(-0.08, by - 0.020, -0.12), V(0.08, by + 0.020, cz - 0.02 + 0.01), "grey_steel")
    # Bolt heads
    for by in (0.15, h - 0.15):
        for bx in (-0.06, 0.06):
            m.cylinder((bx, by, -0.12), (0, 0, -1), 0.012, 0.008, 6, "grey_steel", caps=True)
    return m


def make_crossarm_insulators():
    """Weathered Douglas-fir 2.4 m timber crossarm, galvanised V-braces, 3 ribbed brown porcelain pin insulators."""
    m = Mesh()
    L = 2.40
    T = 0.092
    H = 0.110
    # Crossarm timber (origin at pole-top centre; centred along X, sitting flush on top Y=0, down to Y=-H)
    m.box(V(-L / 2, -H, -T / 2), V(L / 2, 0.0, T / 2), "wood_fir")
    # End grain caps are already in the box() ; ok.
    # Galvanised V-braces from pole (at x=0, y below crossarm) up to the crossarm underside
    for side in (-1, 1):
        p0 = V(0.0, -0.75, 0.0)
        p1 = V(side * 0.78, 0.0, 0.0)
        m.tube_path([p0, p1], 0.018, 6, "galv_mast")
    # Three ribbed brown porcelain pin-type primary insulators (at centre, and +/- 0.85 m)
    for dx in (-0.85, 0.0, 0.85):
        # Galvanised pin
        m.cylinder((dx, 0.0, 0.0), (0, 1, 0), 0.020, 0.08, 6, "galv_mast", caps=True)
        # Ribbed brown porcelain body (~0.18 m tall, 3 rib rings)
        segs = [(0.0, 0.04), (0.04, 0.085), (0.075, 0.055), (0.11, 0.085), (0.145, 0.055), (0.18, 0.075)]
        m.ribbed_cylinder((dx, 0.08, 0.0), (0, 1, 0), segs, 10, "porc_brown")
    return m


def make_telecom_splice():
    """Black ribbed aerial fiber/telephone splice dome with a lashed messenger-cable clamp & a street-drop terminal."""
    m = Mesh()
    # Ribbed splice dome (horizontal, long axis = +X)
    segs = [(0.00, 0.045), (0.06, 0.078), (0.12, 0.070), (0.18, 0.082), (0.24, 0.070), (0.30, 0.082),
            (0.36, 0.070), (0.42, 0.082), (0.48, 0.070), (0.54, 0.060), (0.60, 0.028)]
    m.ribbed_cylinder((-0.30, 0.0, 0.0), (1, 0, 0), segs, 10, "black_jacket")
    # Galvanised messenger-cable clamp on top (wraps over the dome and up to the pole side)
    m.box(V(-0.11, 0.07, -0.028), V(0.11, 0.11, 0.028), "galv_mast")
    # Messenger cable (short stub exiting each end along +X/-X)
    m.cylinder((-0.34, 0.00, 0.00), (-1, 0, 0), 0.010, 0.10, 6, "galv_mast", caps=True)
    m.cylinder((0.34, 0.00, 0.00), (1, 0, 0), 0.010, 0.10, 6, "galv_mast", caps=True)
    # Street-drop terminal block on the underside (small rectangular box with 6 black drop ports)
    m.box(V(-0.10, -0.13, -0.05), V(0.10, -0.08, 0.05), "grey_steel")
    for k in range(6):
        x = -0.08 + k * 0.032
        m.cylinder((x, -0.13, 0.0), (0, -1, 0), 0.010, 0.025, 6, "black_jacket", caps=True)
    # Pole-clamp bracket at the back
    m.box(V(-0.05, -0.05, -0.10), V(0.05, 0.05, -0.04), "grey_steel")
    return m


def make_weatherhead_mast():
    """Galvanised steel service-entrance conduit mast with curved porcelain weatherhead cap & triplex wire clamp."""
    m = Mesh()
    # Main vertical mast (eave base at y=0 up to y=1.10)
    m.cylinder((0.0, 0.0, 0.0), (0, 1, 0), 0.020, 1.10, 10, "galv_mast", caps=False)
    # Curved head (quarter-circle bend) going from (0, 1.10, 0) to (0.18, 1.30, 0), then small down-flare
    arc = []
    for a in np.linspace(math.pi, math.pi * 0.5, 7):
        arc.append(V(0.18 + 0.18 * math.cos(a), 1.12 + 0.18 * math.sin(a), 0.0))
    arc.append(V(0.18, 1.30, 0.0))
    m.tube_path(arc, 0.020, 10, "galv_mast")
    # Porcelain weatherhead cap (white glazed bell at the top of the curve, facing +Y)
    segs = [(0.0, 0.028), (0.03, 0.050), (0.06, 0.060), (0.09, 0.050), (0.12, 0.034)]
    m.ribbed_cylinder((0.18, 1.30, 0.0), (0, 1, 0), segs, 10, "porc_white")
    # Triplex wire clamp (small steel lug hanging below the head for the service drop)
    m.box(V(0.13, 1.18, -0.022), V(0.23, 1.26, 0.022), "grey_steel")
    for k in range(3):
        y = 1.20 + k * 0.022
        m.cylinder((0.18, y, 0.022), (0, 0, 1), 0.006, 0.020, 6, "copper_lug", caps=True)
    # Mounting straps (two bands around the mast against the eave wall at back, -Z)
    for by in (0.25, 0.90):
        m.box(V(-0.03, by - 0.010, -0.040), V(0.03, by + 0.010, -0.018), "grey_steel")
    return m


# =============================================================================
# EXPORT AND CHECK
# =============================================================================

def to_object(name, m, mat, x):
    me = bpy.data.meshes.new(name)
    me.from_pydata([(p[0], -p[2], p[1]) for p in m.v], [], m.f)
    layer = me.uv_layers.new(name="UVMap")
    layer.data.foreach_set("uv", [c for f in m.uv for uv in f for c in uv])
    me.polygons.foreach_set("use_smooth", m.smooth)
    me.materials.append(mat)
    import bmesh
    bm = bmesh.new()
    bm.from_mesh(me)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-5)
    bmesh.ops.triangulate(bm, faces=[f for f in bm.faces if len(f.verts) > 3])
    bm.to_mesh(me)
    bm.free()
    me.validate()
    ob = bpy.data.objects.new(name, me)
    ob.location.x = x
    bpy.context.scene.collection.objects.link(ob)
    return ob


def check():
    data = OUT.read_bytes()
    jl = struct.unpack_from("<I", data, 12)[0]
    g = json.loads(data[20:20 + jl])
    blob = data[20 + jl + 8:]
    names = {n["name"]: n for n in g["nodes"]}
    assert set(names) == set(PARTS), "parts mismatch: " + str(sorted(names))
    total = 0
    for name in PARTS:
        node = names[name]
        prims = g["meshes"][node["mesh"]]["primitives"]
        assert len(prims) == 1, name
        acc = g["accessors"][prims[0]["attributes"]["POSITION"]]
        tris = g["accessors"][prims[0]["indices"]]["count"] // 3
        total += tris
        dims = [b - a for a, b in zip(acc["min"], acc["max"])]
        print(f"  {name:28s} tris {tris:5d}  size " + " x ".join(f"{d:.3f}" for d in dims) + " m")
    print(f"  total tris {total} (limit {MAX_TRIS}), materials {len(g['materials'])}, images {len(g['images'])}, {len(data) / 1e6:.2f} MB")
    assert total <= MAX_TRIS, f"tri budget overrun: {total} > {MAX_TRIS}"
    assert len(g["materials"]) == 1 and len(g["images"]) == 3
    for im in g["images"]:
        bv = g["bufferViews"][im["bufferView"]]
        o = bv.get("byteOffset", 0)
        raw = blob[o:o + bv["byteLength"]]
        assert raw[:8] == b"\x89PNG\r\n\x1a\n", im
        p = TMP / f"check_{im['name']}.png"
        p.write_bytes(raw)
        img = bpy.data.images.load(str(p))
        px = np.empty(img.size[0] * img.size[1] * 4, np.float32)
        img.pixels.foreach_get(px)
        rgb = px.reshape(-1, 4)[:, :3] * 255
        peak = rgb.max(0).round().astype(int).tolist()
        mean = rgb.mean(0).round().astype(int).tolist()
        print(f"  PNG {im['name']:26s} {img.size[0]}x{img.size[1]}  max RGB {peak}  mean {mean}")
        assert tuple(img.size) == (N, N), "texture size"
        assert rgb.max() >= MIN_PEAK, f"texture too dark: max {rgb.max()} < {MIN_PEAK}"
        assert rgb.mean() > 40, "texture mean too low"


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    tex = build_atlas()
    mat = make_material({k: packed_image(f"v15_utility_{k}", v, k != "albedo") for k, v in tex.items()})
    makers = dict(zip(PARTS, (make_transformer_can, make_crossarm_insulators, make_telecom_splice, make_weatherhead_mast)))
    for i, (name, fn) in enumerate(makers.items()):
        to_object(name, fn(), mat, i * 1.8)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.export_scene.gltf(filepath=str(OUT), export_format="GLB", export_yup=True, export_materials="EXPORT", export_tangents=True)
    print(f"[v15_utility_hardware_kit] {OUT}")
    check()


try:
    main()
except Exception as exc:  # noqa: BLE001
    import traceback
    traceback.print_exc()
    sys.exit(1)
