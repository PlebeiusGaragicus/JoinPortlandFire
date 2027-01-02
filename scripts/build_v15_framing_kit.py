"""
V15-B1 ARCHITECTURAL FRAMING KIT: the skeleton behind every wall and ceiling (Blender 5.3 + NumPy)

Run:
  /Applications/Blender.app/Contents/MacOS/Blender --background --python-exit-code 1 --python scripts/build_v15_framing_kit.py
      (preview render:  -- --render /tmp/some.png)

Writes ONLY godot_sim/assets_v4/v15_framing_kit.glb

Conventions (Godot space, metres). Each mesh has its own origin; nodes stand side by side along X in the file, and
destructible_structure.gd uses the meshes alone.
  Stud_2x4 / Stud_Fractured_Stub / Batt_Insulation / Copper_Pipe_Run   Y = length, origin at the bottom centre
  Plate_2x4 / Header_2x8                                                X = length, origin at the bottom centre
  Joist_2x8                                                             Z = length, origin at the bottom centre
  Romex_Wire_Box       origin on the stud face, box on the +X side, open front towards +Z
  Drywall_Sheet_Chunk  straight edge on Y = 0, torn edge up, painted face +Z

ATLAS: one 1024 px set (albedo, normal, ORM) made of vertical strips that all tile in V, 1024 px = 1 m. The game
stretches studs to any length and multiplies V by the stretch, so the grain keeps its scale.
COLUMNS is mirrored by the end-grain test in destructible_structure.gd (FRAME_SHADER): change both together.
"""
import json
import math
import shutil
import struct
import sys
import tempfile
from pathlib import Path

import bpy
import numpy as np

sys.dont_write_bytecode = True
OUT = Path(__file__).resolve().parent.parent / "godot_sim/assets_v4/v15_framing_kit.glb"
RENDER = Path(sys.argv[sys.argv.index("--render") + 1]) if "--render" in sys.argv else None
TMP = Path(tempfile.mkdtemp(prefix="v15b1_", dir="/tmp"))
MAX_TRIS = 12000
MIN_PEAK = 200
N = 1024

# name: (x0, x1) in pixels
COLUMNS = {
    "fir_wide": (0, 192), "fir_edge": (192, 288), "end": (288, 384), "batt": (384, 608), "kraft": (608, 704),
    "raw": (704, 752), "copper": (752, 784), "brass": (784, 808), "romex": (808, 832), "pvc": (832, 872),
    "paper": (872, 920), "core": (920, 968), "ply": (968, 1000), "steel": (1000, 1024),
}
PARTS = ["Stud_2x4", "Stud_Fractured_Stub", "Plate_2x4", "Header_2x8", "Batt_Insulation", "Copper_Pipe_Run",
         "Romex_Wire_Box", "Joist_2x8", "Drywall_Sheet_Chunk"]


# =============================================================================
# TEXTURES: every field repeats in V
# =============================================================================

def noise(h, w, len_y, len_x, seed):
    """Smooth periodic noise, zero mean and unit deviation. len_* = feature size in pixels."""
    rng = np.random.default_rng(seed)
    f = np.fft.rfft2(rng.standard_normal((h, w)))
    ky = np.fft.fftfreq(h)[:, None] * len_y
    kx = np.fft.rfftfreq(w)[None, :] * len_x
    f *= np.exp(-2.0 * (ky ** 2 + kx ** 2))
    f[0, 0] = 0
    n = np.fft.irfft2(f, s=(h, w))
    return n / max(n.std(), 1e-9)


def sm(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def lerp3(a, b, m):
    return np.array(a) + (np.array(b) - np.array(a)) * np.clip(m, 0, 1)[..., None]


def wrap_dy(y, c):
    return (y - c + N / 2) % N - N / 2


def fir(w, seed, rings, knots):
    """Flat-sawn Douglas fir. Returns albedo, height (pixels), roughness."""
    y, x = np.mgrid[0:N, 0:w].astype(float)
    u = x / w - 0.5
    bow = noise(N, 1, 260, 1, seed) * 0.022 + noise(N, 1, 90, 1, seed + 1) * 0.003
    field = (u + bow) + 0.10 * np.sign(u) * u * u
    shade = np.zeros((N, w))
    eye = np.zeros((N, w))
    for cx, cy, r in knots:
        dx, dy = x - cx * w, wrap_dy(y, cy * N)
        d = np.sqrt(dx ** 2 + (dy * 0.62) ** 2)
        field += np.sign(dx + 0.01) * 0.10 * np.exp(-(d / (r * 2.6)) ** 2) * (r / 9)      # grain parts around the knot
        eye = np.maximum(eye, sm(r, r * 0.72, d))
        shade += 0.5 * np.exp(-(d / (r * 1.7)) ** 2)
        shade += eye * 0.25 * np.sin(d * 1.9)
    phase = field * rings + 0.05 * noise(N, w, 60, 3, seed + 2)
    saw = phase % 1.0
    late = sm(0.35, 0.90, saw) * sm(1.0, 0.94, saw)                                       # soft earlywood, hard dark line
    fine = noise(N, w, 70, 1.1, seed + 3)
    col = lerp3((0.895, 0.735, 0.505), (0.700, 0.455, 0.245), late * 0.85 + 0.05 * fine)
    col *= (1 + 0.035 * noise(N, w, 300, 40, seed + 4) + 0.022 * fine)[..., None]
    col = col + (np.array((0.36, 0.20, 0.10)) - col) * np.clip(shade * 0.42 + eye * 0.5, 0, 0.92)[..., None]
    height = 0.55 * late + 0.10 * fine - 0.5 * eye
    return col, height, 0.74 + 0.06 * fine - 0.10 * eye


def end_grain(w, seed):
    """Growth rings of a sawn end, repeating every 128 px."""
    h = 128
    y, x = np.mgrid[0:h, 0:w].astype(float)
    d = np.hypot(x - w * 0.5, (y + 60) * 0.9) + 1.5 * noise(h, w, 24, 24, seed)
    late = sm(0.3, 0.9, (d / 7.5) % 1.0)
    col = lerp3((0.83, 0.66, 0.43), (0.56, 0.36, 0.20), late) * (1 + 0.05 * noise(h, w, 1.2, 1.2, seed + 1))[..., None]
    hh = 0.5 * late + 0.25 * noise(h, w, 1.2, 1.2, seed + 1)
    return tuple(np.tile(a, (N // h, 1) + (1,) * (a.ndim - 2)) for a in (col, hh, np.full((h, w), 0.88)))


def wool(w, seed):
    """Pink fiberglass: long tangled strands over soft clumps."""
    clump = noise(N, w, 46, 46, seed)
    a = 2.2 - 5.5 * np.abs(noise(N, w, 9, 9, seed + 1))                                   # zero lines of smooth noise curl like fibres
    b = 2.2 - 5.5 * np.abs(noise(N, w, 6, 7, seed + 2))
    a, b = np.maximum(a, -1), np.maximum(b, -1)
    c = noise(N, w, 5, 5, seed + 3)
    f = 0.42 * np.maximum(a, b) + 0.26 * c + 0.45 * clump
    col = lerp3((0.80, 0.34, 0.45), (1.00, 0.71, 0.76), 0.5 + 0.27 * f)
    col = lerp3(col, (1.0, 0.88, 0.89), sm(1.3, 2.6, np.maximum(a, b)) * 0.5)
    return col, 1.5 * f, np.full((N, w), 0.97)


def kraft(w, seed):
    y, x = np.mgrid[0:N, 0:w].astype(float)
    wrinkle = noise(N, w, 60, 18, seed)
    fibre = noise(N, w, 2, 7, seed + 1)
    col = np.array((0.62, 0.44, 0.26)) * (1 + 0.07 * wrinkle + 0.05 * fibre)[..., None]
    asphalt = sm(0.9, 2.0, noise(N, w, 22, 14, seed + 2)) * 0.12
    col = lerp3(col, (0.26, 0.17, 0.10), asphalt)
    edge = np.minimum(x, w - 1 - x)
    col *= (0.80 + 0.20 * sm(5, 12, edge))[..., None]                                     # folded stapling flange
    return col, 1.0 * wrinkle + 0.2 * fibre, 0.72 + 0.05 * wrinkle


def plain(w, rgb, seed, var, rough, metal=0.0, grain=(3, 3), bump=0.15):
    n = noise(N, w, grain[0], grain[1], seed)
    m = noise(N, w, 120, 30, seed + 1)
    return np.array(rgb) * (1 + var * n + var * 0.8 * m)[..., None], bump * n, rough + 0.05 * m, metal


def build_atlas():
    alb, rough = np.ones((N, N, 3)), np.ones((N, N)) * 0.8
    nrm, metal, occ = np.zeros((N, N, 3)), np.zeros((N, N)), np.ones((N, N))

    def put(name, parts, relief=1.0):
        x0, x1 = COLUMNS[name]
        col, h, ro = parts[:3]
        alb[:, x0:x1] = col
        rough[:, x0:x1] = ro
        metal[:, x0:x1] = parts[3] if len(parts) > 3 else 0.0
        dx = np.gradient(h, axis=1) * relief                                              # per strip: no seam at the borders
        dy = (np.roll(h, -1, 0) - np.roll(h, 1, 0)) * 0.5 * relief
        v = np.dstack([-dx, dy, np.ones_like(h)])                                         # image rows run down, +Y runs up
        nrm[:, x0:x1] = v / np.linalg.norm(v, axis=2, keepdims=True)
        occ[:, x0:x1] = np.clip(1 + 0.10 * (h - h.mean()) / max(h.std(), 1e-6), 0.55, 1)

    def w(name):
        return COLUMNS[name][1] - COLUMNS[name][0]

    put("fir_wide", fir(w("fir_wide"), 11, 9, [(0.30, 0.22, 11), (0.68, 0.61, 8), (0.52, 0.90, 5)]), 0.9)
    put("fir_edge", fir(w("fir_edge"), 29, 13, [(0.60, 0.43, 7)]), 0.9)
    put("end", end_grain(w("end"), 41), 0.8)
    put("batt", wool(w("batt"), 53), 0.8)
    put("kraft", kraft(w("kraft"), 67), 0.7)
    # Freshly split wood: pale, hairy, no planed surface
    fibre = noise(N, w("raw"), 60, 1.3, 71)
    put("raw", (lerp3((0.97, 0.83, 0.60), (0.80, 0.58, 0.34), 0.45 + 0.28 * fibre), 1.1 * fibre, np.full_like(fibre, 0.92)))
    tarnish = np.clip(0.5 + 0.5 * noise(N, w("copper"), 90, 20, 83), 0, 1)
    brushed = noise(N, w("copper"), 50, 1.1, 84)
    put("copper", (lerp3((0.95, 0.60, 0.42), (0.66, 0.34, 0.21), tarnish * 0.6) * (1 + 0.04 * brushed)[..., None], 0.10 * brushed,
                   0.30 + 0.16 * tarnish, 1.0))
    put("brass", plain(w("brass"), (0.86, 0.68, 0.34), 91, 0.03, 0.33, 1.0))
    put("romex", plain(w("romex"), (0.98, 0.80, 0.10), 97, 0.02, 0.42, grain=(30, 2), bump=0.1))
    put("pvc", plain(w("pvc"), (0.10, 0.34, 0.78), 101, 0.03, 0.46))
    put("paper", plain(w("paper"), (0.95, 0.94, 0.90), 103, 0.012, 0.90, grain=(2, 3), bump=0.15))
    chalk = noise(N, w("core"), 2.2, 2.2, 107)
    lump = noise(N, w("core"), 12, 12, 108)
    put("core", (np.array((0.93, 0.925, 0.90)) * (0.955 + 0.045 * np.clip(chalk, -1.5, 1.2) + 0.02 * lump)[..., None], 0.7 * chalk + 0.9 * lump,
                 np.full_like(chalk, 0.98)), 0.7)
    y = np.mgrid[0:N, 0:w("ply")][1].astype(float)
    ply = (y // 6.4) % 2
    g = noise(N, w("ply"), 40, 1.2, 109)
    put("ply", (lerp3((0.84, 0.66, 0.44), (0.55, 0.37, 0.22), ply * 0.8 + 0.1 * g), 0.3 * ply + 0.2 * g, np.full_like(g, 0.85)))
    put("steel", plain(w("steel"), (0.72, 0.74, 0.76), 113, 0.04, 0.38, 1.0, grain=(40, 1.5)))
    return {"albedo": alb, "normal": nrm * 0.5 + 0.5, "orm": np.dstack([occ, np.clip(rough, 0.04, 1), metal])}


def packed_image(name, rgb, data):
    """Save, reload, then pack: packing a freshly generated image embeds a black PNG."""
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
    m = bpy.data.materials.new("v15_framing")
    m.use_backface_culling = True
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out, b = nt.nodes.new("ShaderNodeOutputMaterial"), nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(b.outputs["BSDF"], out.inputs["Surface"])

    def tex(k):
        t = nt.nodes.new("ShaderNodeTexImage")
        t.image = images[k]
        return t.outputs["Color"]
    nt.links.new(tex("albedo"), b.inputs["Base Color"])
    sep = nt.nodes.new("ShaderNodeSeparateColor")
    orm = tex("orm")
    nt.links.new(orm, sep.inputs["Color"])
    nt.links.new(sep.outputs["Green"], b.inputs["Roughness"])
    nt.links.new(sep.outputs["Blue"], b.inputs["Metallic"])
    nm = nt.nodes.new("ShaderNodeNormalMap")
    nt.links.new(tex("normal"), nm.inputs["Color"])
    nt.links.new(nm.outputs["Normal"], b.inputs["Normal"])
    grp = bpy.data.node_groups.new("glTF Material Output", "ShaderNodeTree")              # the exporter reads occlusion from here
    grp.interface.new_socket("Occlusion", socket_type="NodeSocketFloat")
    gn = nt.nodes.new("ShaderNodeGroup")
    gn.node_tree = grp
    nt.links.new(sep.outputs["Red"], gn.inputs["Occlusion"])
    return m


# =============================================================================
# GEOMETRY in Godot space
# =============================================================================

def V(*a):
    return np.array(a, float)


class Mesh:
    def __init__(self, seed=1):
        self.v, self.f, self.uv, self.smooth = [], [], [], []
        self.rng = np.random.default_rng(seed)

    def face(self, pts, uvs, out=None, smooth=False):
        """pts anticlockwise from outside; `out` flips them if they are not."""
        pts, uvs = [np.asarray(p, float) for p in pts], list(uvs)
        if out is not None:
            n = sum((np.cross(pts[i] - pts[0], pts[i + 1] - pts[0]) for i in range(1, len(pts) - 1)), np.zeros(3))
            if n @ np.asarray(out, float) < 0:
                pts.reverse()
                uvs.reverse()
        i = len(self.v)
        self.v += pts
        self.f.append(tuple(range(i, i + len(pts))))
        self.uv.append([(u, v) for u, v in uvs])
        self.smooth.append(smooth)

    @staticmethod
    def u(col, t, pad=3):
        x0, x1 = COLUMNS[col]
        return (x0 + pad + (x1 - x0 - 2 * pad) * t) / N

    def planar(self, pts, col, along, across, lo, span, out, v0=0.0, smooth=False):
        """U runs across the strip over `span` metres from `lo`; V runs along the member at 1 m per repeat."""
        uvs = [(self.u(col, float(np.clip((np.dot(p, across) - lo) / span, 0, 1))), v0 + float(np.dot(p, along))) for p in map(np.asarray, pts)]
        self.face(pts, uvs, out, smooth)

    def timber(self, lo, hi, axis, wide="fir_wide", edge="fir_edge", chamfer=0.0025, v0=0.0, ends=True):
        """Board from corner to corner with eased long edges. `axis` is the grain."""
        lo, hi = np.asarray(lo, float), np.asarray(hi, float)
        a, b = [k for k in range(3) if k != axis]
        E = np.eye(3)
        c = chamfer
        ring = [(lo[a] + c, lo[b]), (hi[a] - c, lo[b]), (hi[a], lo[b] + c), (hi[a], hi[b] - c),
                (hi[a] - c, hi[b]), (lo[a] + c, hi[b]), (lo[a], hi[b] - c), (lo[a], lo[b] + c)]
        size = hi - lo

        def at(q, t):
            p = np.zeros(3)
            p[a], p[b], p[axis] = q[0], q[1], t
            return p
        mid = (lo + hi) / 2
        for i in range(8):
            p, q = ring[i], ring[(i + 1) % 8]
            pts = [at(p, lo[axis]), at(q, lo[axis]), at(q, hi[axis]), at(p, hi[axis])]
            across = a if abs(q[0] - p[0]) > abs(q[1] - p[1]) + 1e-9 else b
            if abs(abs(q[0] - p[0]) - abs(q[1] - p[1])) < 1e-9:
                across = a if size[a] > size[b] else b
            col = wide if size[across] > 0.05 else edge
            out = sum(pts) / 4 - mid
            out[axis] = 0
            self.planar(pts, col, E[axis], E[across], lo[across], size[across], out, v0 + 0.37 * (i // 4))
        if ends:
            for t, s in ((lo[axis], -1), (hi[axis], 1)):
                k = 0.096 / max(size[a], size[b])
                big, small = (a, b) if size[a] > size[b] else (b, a)
                pts = [at(q, t) for q in ring]
                uvs = [(self.u("end", (p[small] - lo[small]) * k / 0.096), 0.02 + (p[big] - lo[big]) * k * 1.0) for p in pts]
                self.face(pts, uvs, E[axis] * s)

    def box(self, lo, hi, col, v0=0.0, skip=()):
        lo, hi = np.asarray(lo, float), np.asarray(hi, float)
        E = np.eye(3)
        for k in range(3):
            i, j = [m for m in range(3) if m != k]
            for s in (-1, 1):
                if (k, s) in skip:
                    continue
                pts = []
                for di, dj in ((0, 0), (1, 0), (1, 1), (0, 1)):
                    p = np.zeros(3)
                    p[k] = hi[k] if s > 0 else lo[k]
                    p[i], p[j] = (hi if di else lo)[i], (hi if dj else lo)[j]
                    pts.append(p)
                self.planar(pts, col, E[j], E[i], lo[i], max(hi[i] - lo[i], 1e-4), E[k] * s, v0)

    def tube(self, path, r, col, sides=12, flat=1.0, caps=True, rx=None):
        """Smooth sweep. `r` is one radius or one per point; `flat` squashes the second axis."""
        path = [np.asarray(p, float) for p in path]
        rs = [r] * len(path) if np.isscalar(r) else list(r)
        t0 = next(q - path[0] for q in path[1:] if np.linalg.norm(q - path[0]) > 1e-7)
        ref = V(0, 0, 1) if abs(t0[2]) < 0.8 * np.linalg.norm(t0) else V(1, 0, 0)
        rings, run = [], [0.0]
        for i, p in enumerate(path):
            t = path[min(i + 1, len(path) - 1)] - path[max(i - 1, 0)]
            if np.linalg.norm(t) < 1e-7:                                                   # a step in radius only
                t = path[-1] - path[0]
            t /= np.linalg.norm(t)
            x = np.cross(ref, t) if i == 0 else x - t * (x @ t)                            # carried along, so bends do not twist it
            x /= np.linalg.norm(x)
            y = np.cross(t, x)
            rings.append([p + rs[i] * (math.cos(a) * x * flat + math.sin(a) * y) for a in np.linspace(0, 2 * math.pi, sides + 1)])
            if i:
                run.append(run[-1] + np.linalg.norm(p - path[i - 1]))
        for i in range(len(path) - 1):
            if run[i + 1] - run[i] < 1e-7 and abs(rs[i] - rs[i + 1]) < 1e-7:
                continue
            for k in range(sides):
                pts = [rings[i][k], rings[i][k + 1], rings[i + 1][k + 1], rings[i + 1][k]]
                u0, u1 = self.u(col, k / sides), self.u(col, (k + 1) / sides)
                n = sum(pts) / 4 - (path[i] + path[i + 1]) / 2
                self.face(pts, [(u0, run[i]), (u1, run[i]), (u1, run[i + 1]), (u0, run[i + 1])], n if run[i + 1] - run[i] > 1e-7 else None, True)
        if caps:
            for i, s in ((0, -1), (len(path) - 1, 1)):
                t = path[1] - path[0] if i == 0 else path[-1] - path[-2]
                c = rings[i][:-1]
                self.face(c, [(self.u(col, 0.5 + 0.4 * math.cos(6.283 * k / sides)), 0.5 + 0.01 * math.sin(6.283 * k / sides)) for k in range(sides)], t * s)

    def tris(self):
        return sum(len(f) - 2 for f in self.f)


def stud():
    m = Mesh()
    m.timber(V(-0.019, 0, -0.0445), V(0.019, 1, 0.0445), 1)
    return m


def plate():
    m = Mesh()
    m.timber(V(-0.5, 0, -0.0445), V(0.5, 0.038, 0.0445), 0, v0=0.3)
    return m


def joist():
    m = Mesh()
    m.timber(V(-0.019, 0, -0.5), V(0.019, 0.184, 0.5), 2, v0=0.15)
    return m


def header():
    """Two 2x8s with a plywood spacer: 38 + 13 + 38 mm."""
    m = Mesh()
    m.timber(V(-0.5, 0, -0.0445), V(0.5, 0.184, -0.0065), 0)
    m.timber(V(-0.5, 0, 0.0065), V(0.5, 0.184, 0.0445), 0, v0=0.55)
    m.box(V(-0.5, 0.002, -0.0065), V(0.5, 0.182, 0.0065), "ply", skip=((2, -1), (2, 1)))
    for x in (-0.38, -0.13, 0.12, 0.37):                                                   # nail heads
        for y in (0.045, 0.14):
            m.tube([V(x, y, 0.0440), V(x, y, 0.0455)], 0.005, "steel", 6)
    return m


def stub():
    """Stud torn off: a planed stump and a bundle of splinters standing out of the break."""
    m = Mesh(5)
    rng = m.rng
    nx, nz = 4, 8
    xs, zs = np.linspace(-0.019, 0.019, nx + 1), np.linspace(-0.0445, 0.0445, nz + 1)
    top = np.zeros((nx + 1, nz + 1))
    for i in range(nx + 1):
        for k in range(nz + 1):                                                            # the break climbs across the stud
            top[i, k] = 0.125 + 0.050 * (k / nz) + 0.012 * math.sin(i * 2.1 + k * 1.3) + rng.uniform(-0.012, 0.012)
    E = np.eye(3)
    for k in range(nz):
        for s, i in ((-1, 0), (1, nx)):
            m.planar([V(xs[i], 0, zs[k]), V(xs[i], 0, zs[k + 1]), V(xs[i], top[i, k + 1], zs[k + 1]), V(xs[i], top[i, k], zs[k])],
                     "fir_wide", E[1], E[2], -0.0445, 0.089, E[0] * s, 0.18)
    for i in range(nx):
        for s, k in ((-1, 0), (1, nz)):
            m.planar([V(xs[i], 0, zs[k]), V(xs[i + 1], 0, zs[k]), V(xs[i + 1], top[i + 1, k], zs[k]), V(xs[i], top[i, k], zs[k])],
                     "fir_edge", E[1], E[0], -0.019, 0.038, E[2] * s, 0.4)
    m.face([V(-0.019, 0, -0.0445), V(0.019, 0, -0.0445), V(0.019, 0, 0.0445), V(-0.019, 0, 0.0445)],
           [(m.u("end", 0), 0.01), (m.u("end", 0.43), 0.01), (m.u("end", 0.43), 0.11), (m.u("end", 0), 0.11)], -E[1])
    for i in range(nx):
        for k in range(nz):
            base = [V(xs[i], top[i, k], zs[k]), V(xs[i + 1], top[i + 1, k], zs[k]), V(xs[i + 1], top[i + 1, k + 1], zs[k + 1]), V(xs[i], top[i, k + 1], zs[k + 1])]
            c = sum(base) / 4
            long = rng.random() < 0.38
            h = rng.uniform(0.055, 0.120) if long else rng.uniform(0.008, 0.040)
            tip = c + V(rng.uniform(-0.004, 0.004), h, rng.uniform(-0.007, 0.007))
            waist = [c + (b - c) * rng.uniform(0.45, 0.75) + (tip - c) * 0.5 for b in base]
            u0 = rng.random() * 0.6
            for j in range(4):
                a, b, wa, wb = base[j], base[(j + 1) % 4], waist[j], waist[(j + 1) % 4]
                n = (a + b) / 2 - c
                n[1] = 0.002
                m.face([a, b, wb, wa], [(m.u("raw", u0), a[1]), (m.u("raw", u0 + 0.3), b[1]), (m.u("raw", u0 + 0.25), wb[1]), (m.u("raw", u0 + 0.05), wa[1])], n)
                m.face([wa, wb, tip], [(m.u("raw", u0 + 0.05), wa[1]), (m.u("raw", u0 + 0.25), wb[1]), (m.u("raw", u0 + 0.15), tip[1])], n)
    return m


def batt():
    """R-13 batt: lofted pink wool with brown kraft stapling flanges down both edges of the -Z side."""
    m = Mesh(9)
    nx, ny = 12, 26
    W, D = 0.368, 0.085
    a = noise(64, 64, 14, 14, 3)
    b = noise(64, 64, 5, 5, 4)

    def depth(i, k, side):
        x, y = i / nx, k / ny
        edge = min(x, 1 - x) * nx
        rim = 1.0 if edge >= 2 else (0.80 if edge >= 1 else 0.48)
        row = k % ny                                                                       # both ends match, so lengths stack
        j = (i * 5 + (17 if side > 0 else 40)) % 64
        puff = 0.0045 * a[int(row * 64 / ny), j] + 0.0025 * b[int(row * 64 / ny), j]
        return side * (D * 0.5 * rim - 0.006 + (puff if 0 < edge else 0) * (1.0 if side > 0 else 0.6))

    def at(i, k, side):
        wob = 0.0 if 0 < i < nx else 0.003 * b[(k % ny) * 2, 9 if i else 30]
        x = np.clip(W * (i / nx - 0.5) + wob, -W / 2, W / 2)
        return V(x, k / ny, np.clip(depth(i, k, side), -D / 2, D / 2))
    for side in (1, -1):
        for i in range(nx):
            for k in range(ny):
                ij = [(i, k), (i + 1, k), (i + 1, k + 1), (i, k + 1)]
                m.face([at(p, q, side) for p, q in ij], [(m.u("batt", p / nx), q / ny + (0.4 if side < 0 else 0)) for p, q in ij], V(0, 0, side), True)
    for k in range(ny):
        for i, s in ((0, -1), (nx, 1)):
            m.face([at(i, k, -1), at(i, k + 1, -1), at(i, k + 1, 1), at(i, k, 1)],
                   [(m.u("batt", 0.3), k / ny), (m.u("batt", 0.3), (k + 1) / ny), (m.u("batt", 0.5), (k + 1) / ny), (m.u("batt", 0.5), k / ny)], V(s, 0, 0), True)
    for i in range(nx):
        for k, s in ((0, -1), (ny, 1)):
            m.face([at(i, k, -1), at(i + 1, k, -1), at(i + 1, k, 1), at(i, k, 1)],
                   [(m.u("batt", i / nx), 0.1), (m.u("batt", (i + 1) / nx), 0.1), (m.u("batt", (i + 1) / nx), 0.18), (m.u("batt", i / nx), 0.18)], V(0, s, 0))
    for s in (-1, 1):                                                                      # kraft flanges along both studs
        px = np.linspace(0.118, 0.176, 4) * s
        for i in range(3):
            for k in range(20):
                pts = []
                for p, q in ((i, k), (i + 1, k), (i + 1, k + 1), (i, k + 1)):
                    ragged = 0.010 * a[(q % 20) * 3, 11 if s > 0 else 44] * s if p == 0 else 0.0
                    z = -D / 2 - 0.0008 + 0.0014 * (0.4 * a[(q % 20) * 3, p * 7] + 0.4) * (0 < p < 3)
                    pts.append((V(px[p] + ragged, q / 20, z), (m.u("kraft", 0.2 + p / 4), q / 20)))
                m.face([p for p, _ in pts], [t for _, t in pts], V(0, 0, -1), True)
    return m


def pipe():
    """19 mm copper riser, soldered brass tee with an elbow on its branch, a coupling and a strap."""
    m = Mesh()
    R = 0.0095

    def sleeve(c, axis, half, r=0.0128, lip=0.0145):
        c, axis = V(*c), V(*axis)
        prof = [(-half, R), (-half, lip), (-half + 0.004, lip), (-half + 0.005, r), (half - 0.005, r), (half - 0.004, lip), (half, lip), (half, R)]
        m.tube([c + axis * t for t, _ in prof], [q for _, q in prof], "brass", 12, caps=False)
        for s in (-1, 1):                                                                  # bead of solder
            m.tube([c + axis * s * half, c + axis * s * (half + 0.003)], [0.0118, 0.0099], "steel", 12, caps=False)
    m.tube([V(0, 0, 0), V(0, 0.5, 0), V(0, 1, 0)], R, "copper", 14)
    sleeve((0, 0.50, 0), (0, 1, 0), 0.026)                                                 # tee
    sleeve((0.030, 0.50, 0), (1, 0, 0), 0.014)
    m.tube([V(0.008, 0.50, 0), V(0.098, 0.50, 0)], R, "copper", 12)
    arc = [V(0.090 + 0.020 * math.sin(a), 0.50, 0.020 - 0.020 * math.cos(a)) for a in np.linspace(0, math.pi / 2, 6)]
    m.tube([V(0.080, 0.50, 0)] + arc + [V(0.110, 0.50, 0.030)], 0.0128, "brass", 12)        # elbow towards the room
    m.tube([V(0.110, 0.50, 0.028), V(0.110, 0.50, 0.044)], R, "copper", 12)
    sleeve((0, 0.14, 0), (0, 1, 0), 0.020)
    strap = [V(0.030 * s if abs(s) == 1 else 0.0108 * math.cos(a), 0.80, -0.0100 if abs(s) == 1 else 0.0108 * math.sin(a))
             for s, a in [(1, 0)] + [(0, a) for a in np.linspace(-0.5, math.pi + 0.5, 8)] + [(-1, 0)]]
    for i in range(len(strap) - 1):
        p, q = strap[i], strap[i + 1]
        n = (p + q) / 2 - V(0, 0.80, 0)
        if i in (0, len(strap) - 2):
            n = V(0, 0, 1)
        up = V(0, 0.010, 0)
        uv = [(m.u("steel", 0.1), 0), (m.u("steel", 0.1), 0.02), (m.u("steel", 0.9), 0.02), (m.u("steel", 0.9), 0)]
        m.face([p - up, q - up, q + up, p + up], uv, n)
        m.face([p - up, q - up, q + up, p + up], uv, -n)
    for s in (-1, 1):
        m.tube([V(0.023 * s, 0.80, -0.0100), V(0.023 * s, 0.80, -0.0070)], 0.0042, "steel", 8)
    return m


def romex():
    """12/2 cable stapled up the stud, looping into a nail-on single-gang box."""
    m = Mesh()
    x0, x1, h, z0, z1, t = 0.002, 0.059, 0.095, -0.030, 0.0445, 0.0025
    for lo, hi in ((V(x0, 0, z0), V(x0 + t, h, z1)), (V(x1 - t, 0, z0), V(x1, h, z1)), (V(x0 + t, 0, z0), V(x1 - t, t, z1)),
                   (V(x0 + t, h - t, z0), V(x1 - t, h, z1)), (V(x0 + t, t, z0), V(x1 - t, h - t, z0 + t))):
        m.box(lo, hi, "pvc")
    for y in (0.006, h - 0.006):                                                           # device screw bosses and nail lugs
        m.tube([V(0.0305, y, 0.010), V(0.0305, y, 0.043)], 0.0045, "pvc", 8)
        m.tube([V(0.0305, y, 0.043), V(0.0305, y, 0.0438)], 0.0022, "steel", 6)
    for y in (0.022, h - 0.022):
        m.tube([V(x1, y, 0.004), V(x1 + 0.010, y, 0.004)], 0.0045, "pvc", 8)
        m.tube([V(x1 + 0.010, y, 0.004), V(x1 + 0.0125, y, 0.004)], 0.006, "steel", 8)
    cable = [V(0.028, 0.075, 0.000), V(0.027, 0.100, 0.000), V(0.022, 0.135, 0.000), V(0.011, 0.175, 0.000), V(0.0045, 0.215, 0.000)]
    cable += [V(0.0040 + 0.0012 * math.sin(y * 19), y, 0.0015 * math.sin(y * 11)) for y in np.linspace(0.27, 1.0, 12)]
    m.tube(cable, 0.0062, "romex", 10, flat=0.45)
    for y in (0.24, 0.56, 0.88):                                                           # insulated staples
        m.box(V(0.000, y - 0.002, -0.0085), V(0.0085, y + 0.002, 0.0085), "steel")
    for k, col in enumerate(("paper", "copper", "ply")):                                   # conductors folded into the box
        z = -0.012 + k * 0.006
        m.tube([V(0.026, 0.080, 0.0), V(0.020 + k * 0.009, 0.060, z + 0.010), V(0.018 + k * 0.010, 0.036, z + 0.026), V(0.022 + k * 0.007, 0.024, z + 0.012)],
               0.0013, col, 6)
    return m


def drywall():
    """Torn strip of 1/2" board. Paper and core let go along different lines."""
    m = Mesh(21)
    rng = m.rng
    n, W, T = 22, 0.60, 0.016
    xs = np.linspace(-W / 2, W / 2, n + 1)
    xs[1:-1] += rng.uniform(-0.007, 0.007, n - 1)
    t = np.arange(n + 1)
    core = 0.040 + 0.011 * np.sin(t * 0.62 + 0.8) + 0.007 * np.sin(t * 1.37 + 2.0) + rng.uniform(-0.005, 0.006, n + 1)    # long bites, small nicks
    core[[5, 15]] += (0.016, 0.022)                                                        # two shards that held on
    core[[9, 10]] -= 0.012
    core[0] = core[-1] = 0.042                                                             # lengths join up
    front = core - rng.uniform(0.005, 0.013, n + 1)
    back = core + rng.uniform(0.000, 0.008, n + 1)
    front[0] = front[-1] = 0.033
    back[0] = back[-1] = 0.046
    mid = rng.uniform(-0.0025, 0.0025, n + 1)
    mid[0] = mid[-1] = 0
    z = T / 2

    def strip(a, b, col, out, smooth=False):
        for i in range(n):
            pts = [a[i], a[i + 1], b[i + 1], b[i]]
            m.face(pts, [(m.u(col, 0.05 + 0.9 * float(np.clip(p[1] / 0.1 + (p[2] + z) * 8, 0, 1))), p[0] + 0.5) for p in pts], out, smooth)
    P = lambda ys, zz: [V(xs[i], ys[i], zz if np.isscalar(zz) else zz[i]) for i in range(n + 1)]
    zero = np.zeros(n + 1)
    strip(P(zero, z), P(front, z), "paper", V(0, 0, 1))
    strip(P(front, z), P(front + 0.001, z - 0.0012), "paper", V(0, 1, 0.3))
    strip(P(front + 0.001, z - 0.0012), P(core, mid), "core", V(0, 0.5, 1))
    strip(P(core, mid), P(back - 0.006, -z + 0.001), "core", V(0, 1, 0.3))
    strip(P(zero, -z), P(back, -z), "kraft", V(0, 0, -1))
    strip(P(back - 0.006, -z + 0.001), P(back, -z), "kraft", V(0, 0.3, 1))
    strip(P(zero, z), P(zero, -z), "core", V(0, -1, 0))
    for i, s in ((0, -1), (n, 1)):
        m.face([V(xs[i], 0, z), V(xs[i], 0, -z), V(xs[i], back[i], -z), V(xs[i], core[i], 0), V(xs[i], front[i], z)],
               [(m.u("core", 0.1), 0), (m.u("core", 0.5), 0), (m.u("core", 0.5), 0.05), (m.u("core", 0.3), 0.045), (m.u("core", 0.1), 0.036)], V(s, 0, 0))
    for i in (4, 11, 17):                                                                  # tongues of face paper curling off
        a, b = V(xs[i], front[i], z), V(xs[i + 1], front[i + 1], z)
        tip = (a + b) / 2 + V(0.004, 0.018, 0.009)
        for s in (1, -1):
            m.face([a, b, tip], [(m.u("paper", 0.1), a[0]), (m.u("paper", 0.1), b[0]), (m.u("paper", 0.8), tip[0])], V(0, -0.3, 1) * s)
    return m


# =============================================================================
# EXPORT AND CHECKS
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
    bmesh.ops.triangulate(bm, faces=[f for f in bm.faces if len(f.verts) > 3])            # the exporter needs triangles for tangents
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
    assert set(names) == set(PARTS), sorted(names)
    total, low = 0, 1e9
    for name in PARTS:
        node = names[name]
        prims = g["meshes"][node["mesh"]]["primitives"]
        assert len(prims) == 1 and "TANGENT" in prims[0]["attributes"], name
        acc = g["accessors"][prims[0]["attributes"]["POSITION"]]
        tris = g["accessors"][prims[0]["indices"]]["count"] // 3
        y = acc["min"][1] + node.get("translation", [0, 0, 0])[1]
        total, low = total + tris, min(low, y)
        print(f"  {name:22s} tris {tris:5d}  size " + " x ".join(f"{b - a:.4f}" for a, b in zip(acc["min"], acc["max"])) + f"  min_y {y:+.4f}")
    print(f"  total tris {total} (limit {MAX_TRIS}), min_y {low:.4f}, materials {len(g['materials'])}, images {len(g['images'])}, {len(data) / 1e6:.2f} MB")
    assert total <= MAX_TRIS and abs(low) < 5e-4 and len(g["materials"]) == 1 and len(g["images"]) == 3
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
        print(f"  PNG {im['name']:24s} {img.size[0]}x{img.size[1]}  max RGB {rgb.max(0).round().astype(int).tolist()}  mean {rgb.mean(0).round().astype(int).tolist()}")
        assert tuple(img.size) == (N, N) and rgb.max() >= MIN_PEAK and rgb.mean() > 40, "texture came out black"


def render(objs):
    sc = bpy.context.scene
    x = 0.0
    for ob in objs:
        ob.location.x = x + ob.dimensions.x / 2
        x += ob.dimensions.x + 0.10
    objs[-1].location.z = 0.3
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    cam.data.lens = 50
    sc.collection.objects.link(cam)
    from mathutils import Vector
    cam.location = (x / 2 - 0.3, -6.2, 1.7)
    cam.rotation_euler = (Vector((x / 2, 0, 0.42)) - cam.location).to_track_quat("-Z", "Y").to_euler()
    sun = bpy.data.objects.new("sun", bpy.data.lights.new("sun", "SUN"))
    sun.data.energy = 3.5
    sun.rotation_euler = (0.8, 0.2, -0.5)
    sc.collection.objects.link(sun)
    w = bpy.data.worlds.new("w")
    w.use_nodes = True
    w.node_tree.nodes["Background"].inputs[0].default_value = (0.35, 0.38, 0.42, 1)
    sc.world = w
    sc.camera = cam
    sc.render.engine = "CYCLES"
    sc.cycles.samples = 48
    sc.render.resolution_x, sc.render.resolution_y = 2000, 760
    sc.view_settings.view_transform = "Standard"
    sc.render.filepath = str(RENDER)
    bpy.ops.render.render(write_still=True)


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    tex = build_atlas()
    mat = make_material({k: packed_image(f"v15_framing_{k}", v, k != "albedo") for k, v in tex.items()})
    makers = dict(zip(PARTS, (stud, stub, plate, header, batt, pipe, romex, joist, drywall)))
    objs = [to_object(name, fn(), mat, i * 1.25) for i, (name, fn) in enumerate(makers.items())]
    OUT.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.export_scene.gltf(filepath=str(OUT), export_format="GLB", export_yup=True, export_materials="EXPORT", export_tangents=True)
    print(f"[v15_framing_kit] {OUT}")
    check()
    if RENDER:
        render(objs)


try:
    main()
finally:
    shutil.rmtree(TMP, ignore_errors=True)
