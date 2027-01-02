#!/usr/bin/env python3
"""
V12-A1 HERO FIREFIGHTER + PF&R STATION UNIFORM KIT (Blender 5.3)  -  V17 sculpted face, 2K turnouts, structural gloves
----------------------------------------------------------------
Run:
  /Applications/Blender.app/Contents/MacOS/Blender --background --python-exit-code 1 \
      --python scripts/build_v12_hero_firefighter_aaa.py [-- [OUTPUT_DIR] [--render PREFIX]]
  python3 scripts/build_v12_hero_firefighter_aaa.py --dry-run        (numpy only: builds and audits everything, exports nothing)

--render writes PREFIX_face.png, _three_quarter.png, _front.png, _back.png and the four of them on one PREFIX_sheet.png (Cycles).

Outputs: godot_sim/assets_v4/hero_firefighter_pfr.glb      (full turnouts, SCBA, Cairns helmet)
         godot_sim/assets_v4/pfr_station_uniform_kit.glb   (Uni_* pieces, one per joint)

Node tree (unchanged from V10; every ORIGIN IS ITS JOINT with zero rest rotation, except the two tool sockets):
  Root > Pelvis > HipL/R > ThighL/R > KneeL/R > ShinL/R > AnkleL/R > BootL/R
                > Spine > Chest > SCBA_Pack > PASS_LED
                                > Neck > Head > Helmet
                                > ShoulderL/R > UpperArmL/R > ElbowL/R > ForearmL/R > HandL/R > ToolSocketL/R

Draw calls: each node is ONE surface cut from a shared trim sheet, except where a controller needs them apart:
  Helmet = FF_Helmet_Leather (rank colour) + FF_Helmet_Shield (C4 override) + FF_Scott_Gear (brass, liner, lenses)
  Head   = FF_Skin + FF_Eye_Cornea + FF_Hair + FF_Aramid_Black (chin strap, dropped by TurnoutDonningController when the
           helmet is off). The bare neck belongs to Head, so a head of another skin tone can be swapped in.
  Spine, Neck and PASS_LED are joints without a mesh: the coat belongs to Chest, the LEDs to SCBA_Pack's emission map.
SCBA_Pack carries one shape key, "mask_on_face": 1 tucks the stowed facepiece, regulator and hose away while the
wearer is on air.

The face is a parametric sculpt (head_spec / sculpt) evaluated twice: along edge loops for the mesh and per texel for the
2048 px maps, whose normal map carries the difference. build_v17_pfr_crew_heads.py makes the crew with the same functions.

Conventions: real metres, lugs at z = 0, FACES Blender +Y (= Godot -Z). L is -X, R is +X.
ToolSocket +Y (Godot) runs along the grip channel and out of the THUMB side of the fist.

Both GLBs are re-read after export; the script raises on a missing joint, a moved pivot, min Y != 0, a blown
surface / triangle budget, a degenerate triangle, or an embedded image that came out black.
"""

import json
import math
import struct
import sys
import tempfile
import zlib
from pathlib import Path
from types import SimpleNamespace

import numpy as np

try:
    import bmesh
    import bpy
    from mathutils import Matrix, Vector, noise
    from mathutils.bvhtree import BVHTree
except ImportError:                     # --dry-run in a plain Python: the same meshes are built on the small stand-ins below
    bpy = None


# =============================================================================
# 0. STAND-INS FOR mathutils / bmesh OUTSIDE BLENDER (only what this file uses)
# =============================================================================

if bpy is None:
    class Vector:
        __slots__ = ("x", "y", "z")

        def __init__(self, v=(0.0, 0.0, 0.0)):
            self.x, self.y, self.z = (float(c) for c in v)

        def __iter__(self):
            return iter((self.x, self.y, self.z))

        def __len__(self):
            return 3

        def __getitem__(self, i):
            return (self.x, self.y, self.z)[i]

        def __setitem__(self, i, v):
            setattr(self, "xyz"[i], float(v))

        def __add__(self, o):
            return Vector((self.x + o[0], self.y + o[1], self.z + o[2]))

        def __sub__(self, o):
            return Vector((self.x - o[0], self.y - o[1], self.z - o[2]))

        def __mul__(self, k):
            return Vector((self.x * k, self.y * k, self.z * k))

        __rmul__ = __mul__

        def __truediv__(self, k):
            return self * (1.0 / k)

        def __neg__(self):
            return self * -1.0

        def dot(self, o):
            return self.x * o[0] + self.y * o[1] + self.z * o[2]

        def cross(self, o):
            return Vector((self.y * o[2] - self.z * o[1], self.z * o[0] - self.x * o[2], self.x * o[1] - self.y * o[0]))

        @property
        def length_squared(self):
            return self.dot(self)

        @property
        def length(self):
            return math.sqrt(self.dot(self))

        def normalized(self):
            n = self.length
            return self * (1.0 / n) if n > 1e-20 else Vector()

        def lerp(self, o, t):
            return self * (1 - t) + o * t

        def copy(self):
            return Vector(self)

        def orthogonal(self):
            k = min(range(3), key=lambda i: abs(self[i]))
            return self.cross([float(i == k) for i in range(3)])

        def to_track_quat(self, track, up):
            """Rotation that turns `track` onto this vector and keeps `up` as close to world Z as it can."""
            a, t = self.normalized(), "XYZ".index(track)
            u = "XYZ".index(up)
            b = Vector((0, 0, 1)) - a * a.z
            b = b.normalized() if b.length > 1e-6 else a.orthogonal().normalized()
            cols = [None] * 3
            cols[t], cols[u] = a, b
            r = 3 - t - u
            cols[r] = cols[(r + 1) % 3].cross(cols[(r + 2) % 3])
            return Matrix([[cols[j][i] for j in range(3)] for i in range(3)])

    class Matrix:
        def __init__(self, m):
            self.m = np.array(m, float)

        @staticmethod
        def Identity(n):
            return Matrix(np.eye(n))

        @staticmethod
        def Translation(t):
            m = np.eye(4)
            m[:3, 3] = tuple(t)
            return Matrix(m)

        @staticmethod
        def Rotation(a, n, axis):
            c, s, k = math.cos(a), math.sin(a), "XYZ".index(axis)
            m = np.eye(n)
            i, j = (k + 1) % 3, (k + 2) % 3
            m[i, i], m[i, j], m[j, i], m[j, j] = c, -s, s, c
            return Matrix(m)

        def to_4x4(self):
            m = np.eye(4)
            m[:3, :3] = self.m[:3, :3]
            return Matrix(m)

        def to_3x3(self):
            return Matrix(self.m[:3, :3])

        def to_matrix(self):
            return self

        def inverted(self):
            return Matrix(np.linalg.inv(self.m))

        def __matmul__(self, o):
            if isinstance(o, Matrix):
                return Matrix(self.m @ o.m)
            m, (x, y, z) = self.m, o
            t = m[:3, 3] if len(m) == 4 else (0, 0, 0)
            return Vector([m[i, 0] * x + m[i, 1] * y + m[i, 2] * z + t[i] for i in range(3)])

    class noise:
        _p = np.random.default_rng(1985).permutation(256).tolist() * 2

        @staticmethod
        def noise(v):
            """Classic Perlin noise, -1..1. Blender's own table differs, so folds fall elsewhere but are just as deep."""
            p, (x, y, z) = noise._p, v
            X, Y, Z = math.floor(x), math.floor(y), math.floor(z)
            x, y, z, X, Y, Z = x - X, y - Y, z - Z, X & 255, Y & 255, Z & 255
            u, v, w = (t * t * t * (t * (t * 6 - 15) + 10) for t in (x, y, z))

            def g(h, a, b, c):
                h &= 15
                q = a if h < 8 else b
                r = b if h < 4 else a if h in (12, 14) else c
                return (q if h & 1 == 0 else -q) + (r if h & 2 == 0 else -r)
            lp = lambda t, a, b: a + t * (b - a)
            A, B = p[X] + Y, p[X + 1] + Y
            A, AB, B, BB = p[A] + Z, p[A + 1] + Z, p[B] + Z, p[B + 1] + Z
            return lp(w, lp(v, lp(u, g(p[A], x, y, z), g(p[B], x - 1, y, z)), lp(u, g(p[AB], x, y - 1, z), g(p[BB], x - 1, y - 1, z))),
                      lp(v, lp(u, g(p[A + 1], x, y, z - 1), g(p[B + 1], x - 1, y, z - 1)), lp(u, g(p[AB + 1], x, y - 1, z - 1), g(p[BB + 1], x - 1, y - 1, z - 1))))

    class BVHTree:
        def __init__(self, tri):
            self.a, self.e1, self.e2 = tri[:, 0], tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]
            n = np.cross(self.e1, self.e2)
            self.n = n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-20)

        @staticmethod
        def FromBMesh(bm):
            return BVHTree(np.array([[tuple(f.verts[i].co) for i in (0, k, k + 1)] for f in bm.faces for k in range(1, len(f.verts) - 1)]))

        def ray_cast(self, o, d, far=1e9):
            o, d = np.array(tuple(o)), np.array(tuple(Vector(d).normalized()))
            p = np.cross(d, self.e2)
            det = (self.e1 * p).sum(1)
            det = np.where(np.abs(det) < 1e-18, 1e-18, det)
            s = o - self.a
            u = (s * p).sum(1) / det
            q = np.cross(s, self.e1)
            v, t = (q @ d) / det, (self.e2 * q).sum(1) / det
            t = np.where((u >= -1e-9) & (v >= -1e-9) & (u + v <= 1 + 1e-9) & (t > 0), t, np.inf)
            i = int(t.argmin())
            return (Vector(o + d * t[i]), Vector(self.n[i]), i, float(t[i])) if t[i] <= far else (None, None, None, None)

    class _UV:
        """One loop's UV. `.uv` takes a pair and reads back as a live object with .x / .y."""
        __slots__ = ("x", "y")

        def __init__(self, x=0.0, y=0.0):
            self.x, self.y = x, y

        def __iter__(self):
            return iter((self.x, self.y))

        def __getitem__(self, i):
            return (self.x, self.y)[i]

        @property
        def uv(self):
            return self

        @uv.setter
        def uv(self, v):
            self.x, self.y = float(v[0]), float(v[1])

    class _Vert:
        __slots__ = ("co", "tag")

        def __init__(self, co, tag=0):
            self.co, self.tag = Vector(co), tag

        def __getitem__(self, layer):
            return self.tag

        def __setitem__(self, layer, v):
            self.tag = v

    class _Loop:
        __slots__ = ("vert", "data")

        def __init__(self, vert, data):
            self.vert, self.data = vert, data

        def __getitem__(self, layer):
            return self.data

    class _Face:
        __slots__ = ("loops", "material_index", "smooth", "normal")

        def __init__(self, loops, material_index=0):
            self.loops, self.material_index, self.smooth, self.normal = loops, material_index, True, None

        @property
        def verts(self):
            return [lp.vert for lp in self.loops]

        def _area_vector(self):
            v = [lp.vert.co for lp in self.loops]
            return sum(((v[k] - v[0]).cross(v[k + 1] - v[0]) for k in range(1, len(v) - 1)), Vector()) * 0.5

        def normal_update(self):
            self.normal = self._area_vector().normalized()

        def calc_area(self):
            return self._area_vector().length

        def calc_center_median(self):
            return sum((lp.vert.co for lp in self.loops), Vector()) / len(self.loops)

    class _Layers:
        def new(self, name):
            return name

        __getitem__ = new

    class _Seq(list):
        def __init__(self, make, items=()):
            super().__init__(items)
            self._make = make
            self.layers = self.uv = self.int = self.color = _Layers()
            self.layers.uv = self.layers.int = self.layers.color = _Layers()

        def new(self, arg):
            self.append(self._make(arg))
            return self[-1]

    class _BMesh:
        def __init__(self):
            self.verts = _Seq(_Vert)
            self.faces, self._known = _Seq(self._face), set()
            self.loops, self.edges = _Seq(None), []

        def _face(self, vs):
            key = frozenset(id(v) for v in vs)
            if len(key) != len(vs) or key in self._known:
                raise ValueError("faces.new(...): face already exists, or uses a vertex twice")      # as Blender would
            self._known.add(key)
            return _Face([_Loop(v, _UV()) for v in vs])

        def copy(self):
            out = _BMesh()
            twin = {id(v): _Vert(v.co, v.tag) for v in self.verts}
            out.verts.extend(twin[id(v)] for v in self.verts)
            out.faces.extend(_Face([_Loop(twin[id(lp.vert)], _UV(*lp.data)) for lp in f.loops], f.material_index) for f in self.faces)
            return out

        def free(self):
            pass

        def normal_update(self):
            pass

    class bmesh:
        new = _BMesh

        class ops:
            @staticmethod
            def reverse_faces(bm, faces):
                for f in faces:
                    f.loops.reverse()

            @staticmethod
            def triangulate(bm, faces):
                todo = {id(f) for f in faces}
                keep = []
                for f in bm.faces:
                    keep += [_Face([f.loops[0], f.loops[k], f.loops[k + 1]], f.material_index) for k in range(1, len(f.loops) - 1)] if id(f) in todo else [f]
                bm.faces[:] = keep

ROOT = Path(__file__).resolve().parent.parent


def cli():
    """(output folder, render prefix, dry run) from the arguments after "--", or from all of them in a plain Python."""
    a = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [] if bpy else sys.argv[1:]
    out, prefix = ROOT / "godot_sim" / "assets_v4", None
    i = 0
    while i < len(a):
        if a[i] == "--render":
            if i + 1 >= len(a):
                raise SystemExit("--render needs a file prefix")
            prefix, i = Path(a[i + 1]).resolve(), i + 1
        elif not a[i].startswith("-"):
            out = Path(a[i]).resolve()
        elif a[i] != "--dry-run":
            raise SystemExit(f"unknown option {a[i]}")
        i += 1
    return out, prefix, "--dry-run" in a


ASSETS, RENDER, DRY = cli()
HERO_GLB = ASSETS / "hero_firefighter_pfr.glb"
UNIFORM_GLB = ASSETS / "pfr_station_uniform_kit.glb"
TMP = Path(tempfile.mkdtemp(prefix="v12_ff_tex_"))
FONTS = Path("/System/Library/Fonts/Supplemental")
PI, TAU = math.pi, math.tau
FRONT, BACK = PI * 0.5, PI * 1.5
HERO_TRIS, HERO_SURFACES = (20000, 42000), 24
HEAD_TRIS = (2600, 3400)
UNIFORM_TRIS, UNIFORM_SURFACES = (8000, 24000), 15

# Joint positions in Blender space, right-hand side (+X). Left is mirrored. Shared with V10 / V11 wearables.
HIP, KNEE, ANKLE = (0.100, 0.0, 0.900), (0.104, 0.004, 0.495), (0.108, -0.004, 0.110)
SHOULDER, ELBOW, WRIST = (0.212, -0.006, 1.412), (0.232, -0.006, 1.140), (0.234, 0.002, 0.872)
SOCKET = (0.210, 0.004, 0.786)
PELVIS, SPINE, CHEST = (0, 0, 0.940), (0, 0, 1.060), (0, 0, 1.230)
NECK, HEAD, HELMET, PACK = (0, -0.012, 1.490), (0, -0.004, 1.572), (0, -0.002, 1.742), (0, -0.150, 1.260)
LED = (0.100, -0.254, 1.088)


# =============================================================================
# 1. TEXTURE KIT (display-space numpy arrays, row 0 = top)
# =============================================================================

def rng(seed):
    return np.random.default_rng(seed)


def fbm(n, seed, base=4, octaves=5, gain=0.55):
    """Seamlessly tiling value noise, 0..1."""
    out, amp, r = np.zeros((n, n)), 1.0, rng(seed)
    f = base
    for _ in range(octaves):
        if f > n // 2:
            break
        g = r.random((f, f))
        t = np.arange(n) * f / n
        i = t.astype(int)
        u = t - i
        u = u * u * (3 - 2 * u)
        a, b = i % f, (i + 1) % f
        top = g[np.ix_(a, a)] * (1 - u)[None, :] + g[np.ix_(a, b)] * u[None, :]
        bot = g[np.ix_(b, a)] * (1 - u)[None, :] + g[np.ix_(b, b)] * u[None, :]
        out += amp * (top * (1 - u)[:, None] + bot * u[:, None])
        amp *= gain
        f *= 2
    return (out - out.min()) / (out.max() - out.min())


def normal_from_height(h, strength):
    """OpenGL (+Y up) tangent normals from a tiling height field."""
    dx = (np.roll(h, -1, 1) - np.roll(h, 1, 1)) * strength
    dy = (np.roll(h, 1, 0) - np.roll(h, -1, 0)) * strength
    n = np.stack([-dx, -dy, np.ones_like(h)], -1)
    n /= np.linalg.norm(n, axis=-1, keepdims=True)
    return n * 0.5 + 0.5


def rgb(r, g, b):
    return np.array([r, g, b], float) / 255.0


def mix(a, b, t):
    t = np.asarray(t)[..., None]
    return a * (1 - t) + b * t


def orm(rough, metal, ao=None):
    return np.stack([np.ones_like(rough) if ao is None else ao, rough, metal], -1)


def text_mask(shape, s, cx, cy, font, width=None, height=None):
    """Boolean mask of text centred on pixel (cx, cy), scaled to fit width and/or height."""
    H, W = shape
    if bpy is None:                                     # no font engine in a dry run: bars where the letters go
        h = height or width / max(len(s), 1) * 1.3
        w = min(width or 1e9, h * 0.8 * len(s))
        y, x = np.mgrid[0:H, 0:W]
        return (np.abs(y - cy) < h * 0.5) & (np.abs(x - cx) < w * 0.5) & ((x - cx + w * 0.5) % (w / len(s)) < w / len(s) * 0.72)
    cu = bpy.data.curves.new("txt", "FONT")
    cu.body, cu.resolution_u = s, 8
    cu.font = bpy.data.fonts.load(str(FONTS / font), check_existing=True)
    ob = bpy.data.objects.new("txt", cu)
    bpy.context.scene.collection.objects.link(ob)
    ev = ob.evaluated_get(bpy.context.evaluated_depsgraph_get())
    me = ev.to_mesh()
    me.calc_loop_triangles()
    v = np.array([p.co[:2] for p in me.vertices])
    tris = [tuple(t.vertices) for t in me.loop_triangles]
    ev.to_mesh_clear()
    bpy.data.objects.remove(ob)
    bpy.data.curves.remove(cu)
    lo, hi = v.min(0), v.max(0)
    k = min(width / (hi - lo)[0] if width else 1e9, height / (hi - lo)[1] if height else 1e9)
    v = (v - (lo + hi) * 0.5) * k
    px, py = cx + v[:, 0], cy - v[:, 1]
    m = np.zeros((H, W), bool)
    for t in tris:
        xs, ys = px[list(t)], py[list(t)]
        x0, x1 = max(int(xs.min()), 0), min(int(xs.max()) + 2, W)
        y0, y1 = max(int(ys.min()), 0), min(int(ys.max()) + 2, H)
        if x1 <= x0 or y1 <= y0:
            continue
        gx, gy = np.meshgrid(np.arange(x0, x1) + 0.5, np.arange(y0, y1) + 0.5)
        e = [(xs[(i + 1) % 3] - xs[i]) * (gy - ys[i]) - (ys[(i + 1) % 3] - ys[i]) * (gx - xs[i]) for i in range(3)]
        m[y0:y1, x0:x1] |= ((e[0] >= 0) & (e[1] >= 0) & (e[2] >= 0)) | ((e[0] <= 0) & (e[1] <= 0) & (e[2] <= 0))
    return m


def weave_height(n, cells, seed, every=16):
    """Plain weave of `cells` yarns with a heavier ripstop yarn every 16th (or `every`), plus soft garment crumple."""
    t = np.arange(n) * cells / n
    x, y = np.meshgrid(t, t)
    over = ((np.floor(x) + np.floor(y)) % 2) * 2 - 1
    warp = np.abs(np.sin(PI * x)) * (0.72 + 0.28 * over * np.sin(PI * y) ** 2)
    weft = np.abs(np.sin(PI * y)) * (0.72 - 0.28 * over * np.sin(PI * x) ** 2)
    h = np.maximum(warp, weft)
    rip = ((np.floor(x) % every) == 0) | ((np.floor(y) % every) == 0)
    return h, rip, fbm(n, seed, 3, 4, 0.5)


def ridged(n, seed, base):
    return 1.0 - np.abs(fbm(n, seed, base, 4, 0.5) * 2 - 1)


def write_png(path, arr):
    """8-bit RGB PNG without an image library."""
    q = (np.clip(arr, 0, 1) * 255 + 0.5).astype(np.uint8)
    h, w, _ = q.shape
    d = q.copy()
    d[:, 1:] -= q[:, :-1]                                # "Sub" filter
    raw = np.concatenate([np.ones((h, 1), np.uint8), d.reshape(h, -1)], 1).tobytes()
    chunk = lambda t, b: struct.pack(">I", len(b)) + t + b + struct.pack(">I", zlib.crc32(t + b))
    Path(path).write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">2I5B", w, h, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw, 4)) + chunk(b"IEND", b""))


def read_png(path):
    """Inverse of write_png(), for its own files only."""
    raw = Path(path).read_bytes()
    w, h = struct.unpack(">2I", raw[16:24])
    n = struct.unpack(">I", raw[33:37])[0]
    d = np.frombuffer(zlib.decompress(raw[41:41 + n]), np.uint8).reshape(h, 1 + w * 3)[:, 1:].reshape(h, w, 3)
    return np.cumsum(d, 1, dtype=np.uint8)


IMAGES = {}            # name -> (width, height, brightest channel, mean, bytes on disk) as read back from disk


def image(name, arr, data=False):
    """Pack an (H, W, 3) array. Blender 5.3 packs stale black pixels if pack() follows foreach_set() directly, so the
    pixels make a round trip through a PNG on disk and the RELOADED image is the one that gets packed."""
    h, w, c = arr.shape
    if not np.isfinite(arr).all():
        raise RuntimeError(f"image {name} has pixels that are not finite")
    if bpy is None:
        path = TMP / f"{name}.png"
        write_png(path, arr)
        back = read_png(path)
        IMAGES[name] = (w, h, int(back.max()), float(back.mean()), path.stat().st_size)
        check_image(name)
        return SimpleNamespace(name=name, path=path, data=data)
    full = np.ones((h, w, 4), np.float32)
    full[..., :c] = np.clip(arr, 0, 1)
    png = str(TMP / f"{name}.png")
    img = bpy.data.images.new(name + "_tmp", width=w, height=h, alpha=False)
    if data:
        img.colorspace_settings.name = "Non-Color"
    img.pixels.foreach_set(np.flipud(full).ravel())
    img.update()
    img.filepath_raw = png
    img.file_format = "PNG"
    img.save()
    bpy.data.images.remove(img)
    img = bpy.data.images.load(png)
    img.name = name
    img.colorspace_settings.name = "Non-Color" if data else "sRGB"
    px = np.empty(w * h * 4, np.float32)
    img.pixels.foreach_get(px)
    px = px.reshape(-1, 4)[:, :3]
    IMAGES[name] = (w, h, round(float(px.max()) * 255), float(px.mean()) * 255, Path(png).stat().st_size)
    check_image(name)
    img.pack()
    return img


def check_image(name):
    w, h, top, mean, _ = IMAGES[name]
    if top <= 50 or mean < 0.05:
        raise RuntimeError(f"image {name} {w}x{h} is black (max {top}, mean {mean:.2f})")


SHEET_M = 0.42                     # metres of cloth across the full width of a trim sheet


class Sheet:
    """A trim sheet: full-width bands tile along u, graphics and swatches sit in rectangles.
    regions: logical material -> (mode, x0, y0, x1, y1) in pixels from the top left."""

    def __init__(self, w, h):
        self.w, self.h = w, h
        self.col = np.zeros((h, w, 3)) + 0.2
        self.hgt = np.zeros((h, w))
        self.rough, self.metal = np.full((h, w), 0.6), np.zeros((h, w))
        self.emit = np.zeros((h, w, 3))
        self.regions = {}

    def put(self, name, mode, x, y, col, rough=0.5, metal=0.0, hgt=None, w=None, h=None):
        if w is None:
            h, w = col.shape[:2]
        s = np.s_[y:y + h, x:x + w]
        self.col[s], self.rough[s], self.metal[s] = col, rough, metal
        if hgt is not None:
            self.hgt[s] = hgt
        self.regions[name] = (mode, x, y, x + w, y + h)
        return s

    def swatch(self, name, x, y, colour, rough, metal=0.0, size=64):
        self.put(name, "fit", x, y, np.zeros((size, size, 3)) + colour, rough, metal)

    def images(self, prefix, strength):
        out = {"albedo": image(prefix + "_albedo", self.col), "normal": image(prefix + "_normal", normal_from_height(self.hgt, strength), True),
               "orm": image(prefix + "_orm", orm(self.rough, self.metal), True)}
        if self.emit.any():
            out["emission"] = image(prefix + "_emission", self.emit)
        return out


def rows(a, h):
    """Repeat a tiling square down to h rows."""
    return np.concatenate([a] * (h // a.shape[0] + 1))[:h]


def warp(n, seed, base, amount):
    """Domain-warped ridges: the long, branching crease lines of heavy laminated cloth."""
    a, b = fbm(n, seed, base, 3, 0.5), fbm(n, seed + 1, base, 3, 0.5)
    y, x = np.mgrid[0:n, 0:n]
    src = ridged(n, seed + 2, base)
    return src[(y + (a - 0.5) * amount).astype(int) % n, (x + (b - 0.5) * amount * 0.6).astype(int) % n]


def throat_skin():
    """Same tone as the neck of HERO_FACE, which sits over it."""
    return mix(rgb(196, 144, 117), rgb(184, 131, 106), fbm(1024, 61, 4, 3, 0.5))


def trim_tape(w, h, period):
    """NFPA triple trim: lime-yellow / retroreflective silver / lime-yellow. The silver is micro-prismatic, heat-sealed along
    both edges; two rows of lockstitch hold each side down."""
    y = (np.arange(h) + 0.5) / h
    gx, gy = np.meshgrid(np.arange(w), np.arange(h))
    u = period / 256                                       # pattern scale
    col, rough, metal = np.zeros((h, w, 3)) + rgb(208, 255, 18), np.full((h, w), 0.56), np.zeros((h, w))
    knit = np.sin(gx * TAU / (8 * u)) * np.sin(gy * TAU / (8 * u))
    col *= (0.95 + 0.05 * knit)[..., None]
    hgt = knit * 0.22
    sil = np.repeat((np.abs(y - 0.5) < 0.19)[:, None], w, 1)
    a, b = (gx + gy) % (16 * u) / (16 * u), (gx - gy) % (16 * u) / (16 * u)
    prism = np.minimum(np.minimum(a, 1 - a), np.minimum(b, 1 - b)) * 2
    col[sil] = (rgb(222, 227, 232) * (0.80 + 0.26 * prism)[..., None])[sil]
    rough[sil], metal[sil], hgt[sil] = 0.25, 0.60, (2.2 + 0.7 * prism)[sil]
    weld = np.repeat((np.abs(np.abs(y - 0.5) - 0.196) < 0.010)[:, None], w, 1)
    col[weld], hgt[weld] = col[weld] * 0.46, 0.4
    pitch = period // 8
    for v, shift in ((0.062, 0), (0.118, pitch // 2), (0.882, 0), (0.938, pitch // 2)):
        k = ((np.arange(w) + shift) % pitch) / pitch
        across = (np.abs(y - v) / 0.013)[:, None]
        body = np.clip(1 - across ** 2, 0, 1) * (k < 0.84)[None, :] * np.sin(PI * np.clip(k / 0.84, 0, 1))[None, :] ** 0.5
        hole = (across < 0.8) & (k >= 0.84)[None, :]
        col = mix(col, rgb(236, 255, 130) * 0.62, np.clip(body * 1.4, 0, 1))
        hgt = hgt + body * 1.6
        col[hole] *= 0.52
        hgt[hole] = -1.2
    return col, rough, metal, hgt


def turnout_sheet():
    """Everything sewn or moulded on the turnouts: PBI Gold shell, tape, aramid, glove leather, rubber, hardware.
    2048 px across 0.42 m of cloth, 4.9 px per millimetre."""
    n, s = 2048, Sheet(2048, 4096)
    # --- PBI Gold shell: 1.25 mm yarns, a doubled ripstop yarn every 10 mm, crease lines and soot
    h, rip, big = weave_height(n, 336, 3, 8)
    crease, fine = warp(n, 11, 4, 380) ** 3, ridged(n, 17, 11) ** 2
    hgt = h * 1.15 + rip * 0.95 * h + big * 58 + crease * 26 + fine * 7
    grime = fbm(n, 21, 3, 7, 0.6)
    gold = mix(rgb(198, 157, 96), rgb(164, 124, 71), np.clip(grime * 1.3 - 0.25, 0, 1))
    strand = fbm(n, 23, 336, 2, 0.5)                                                                # no two yarns took the dye alike
    gold = gold * (0.70 + 0.30 * h)[..., None] * (1.0 + 0.075 * rip * h)[..., None] * (0.95 + 0.10 * strand)[..., None]
    gold = mix(gold, rgb(221, 188, 131), np.clip(crease * 1.2 - 0.25, 0, 1) * 0.42)                  # wear along the crests
    gold = mix(gold, rgb(72, 56, 39), np.clip(fbm(n, 31, 5, 6, 0.6) * 1.5 - 0.72, 0, 1) ** 1.5 * 0.55)   # soot
    H = 2432
    s.put("cloth", "band", 0, 0, rows(gold, H), rows(np.clip(0.84 + 0.10 * grime - 0.10 * crease - 0.07 * h, 0, 1), H), 0.0, rows(hgt, H))
    col, rough, metal, th = trim_tape(n, 256, 256)
    s.put("trim", "tape", 0, 2432, col * (0.90 + 0.10 * fbm(n, 2, 4, 6)[:256])[..., None], rough, metal, th)
    # --- Black aramid: plain weave, quilted every 1/8 sheet so it tiles at that step
    h, rip, big = weave_height(n, 384, 8)
    gx, gy = np.meshgrid(np.arange(n), np.arange(512))
    quilt = np.minimum(np.abs(np.sin(gx * PI / 128)), np.abs(np.sin(gy * PI / 128))) ** 0.35
    s.put("black", "band", 0, 2688, (mix(rgb(43, 43, 45), rgb(27, 27, 29), fbm(n, 8, 8, 5)) * (0.66 + 0.42 * h)[..., None])[:512] * (0.70 + 0.30 * quilt)[..., None],
          0.74, 0.0, h[:512] * 1.2 + quilt * 9.0)
    # --- Structural glove leather: pebbled cowhide, darker in the creases, sooty
    g, grain = fbm(n, 43, 6, 7, 0.6), ridged(n, 41, 48) ** 2
    d1, d2 = cells(n, 340, 45)
    pebble, wr = np.clip(d2 - d1, 0, 0.5) * 2, warp(n, 51, 12, 120) ** 2
    tan = mix(rgb(203, 151, 84), rgb(146, 97, 49), np.clip(g * 1.5 - 0.3, 0, 1)) * (0.88 + 0.12 * pebble)[..., None]
    tan = mix(tan, rgb(96, 62, 34), np.clip(wr * 1.5 - 0.5, 0, 1) * 0.45)
    tan = mix(tan, rgb(56, 41, 28), np.clip(fbm(n, 44, 7, 6) * 2.2 - 1.35, 0, 1) * 0.65)
    s.put("glove", "band", 0, 3200, tan[:384], (0.72 - 0.12 * grain - 0.06 * pebble)[:384], 0.0, (pebble * 1.5 + grain * 2.0 - wr * 9)[:384])
    # --- Vulcanised rubber
    s.put("rubber", "band", 0, 3584, mix(rgb(40, 40, 42), rgb(26, 26, 27), g)[:256], (0.40 + 0.25 * g)[:256], 0.0, (grain * 1.4 + pebble * 0.5)[:256])
    # --- Graphics and swatches
    lab = paint_letters(2)
    s.put("letters", "unit", 0, 3840, lab, 0.42, 0.0, lab.mean(-1) * 3)
    for i, (k, c, r, m) in enumerate((("yellow", rgb(246, 190, 20), 0.44, 0), ("steel", rgb(206, 208, 212), 0.27, 0.95), ("brass", rgb(226, 178, 88), 0.26, 0.95),
                                      ("plastic", rgb(36, 36, 39), 0.44, 0), ("nomex", rgb(218, 212, 196), 0.90, 0), ("lens", rgb(120, 140, 150), 0.05, 0.55),
                                      ("liner", rgb(30, 29, 28), 0.92, 0), ("orange", rgb(236, 92, 20), 0.42, 0))):
        s.swatch(k, 704 + 128 * i, 3840, c, r, m, 128)
    s.put("skin", "fit", 1792, 3840, throat_skin()[:256, :256], 0.56)
    s.put("grille", "unit", 704, 3968, np.repeat(np.where(np.arange(128) % 20 < 8, 0.03, 0.20)[:, None, None], 128, 1) * np.ones(3), 0.4, 0.3)
    weft = np.abs(np.sin(np.arange(128) * PI / 8))
    s.hgt[3840:3968, 704 + 128 * 4:704 + 128 * 5] = weft[None, :] * 4                  # ribbed hood knit
    s.col[3840:3968, 704 + 128 * 4:704 + 128 * 5] *= (0.72 + 0.28 * weft)[None, :, None]
    return s


def gear_sheet():
    """SCBA and helmet hardware. Carries the emission map for the PASS and console LEDs."""
    n, s = 2048, Sheet(2048, 2048)
    col, rough, metal, hg = paint_bottle(n, 1024)
    s.put("bottle", "unit", 0, 0, col, rough, metal, hg)
    gx, gy = np.meshgrid(np.arange(n), np.arange(256))
    web = np.abs(np.sin(gx * PI / 12.8 + (gy // 9 % 2) * PI / 2))
    edge = np.minimum(gy[:192], 191 - gy[:192]) < 20
    s.put("black", "tape", 0, 1024, (rgb(42, 42, 45) * (0.58 + 0.50 * web)[..., None])[:192] * np.where(edge, 0.75, 1.0)[..., None], 0.72, 0.0, (web * 3.2)[:192])
    st = rng(77).random((n, n))
    stip = (st + np.roll(st, 1, 0) + np.roll(st, 1, 1) + np.roll(st, (1, 1), (0, 1))) / 4
    g = fbm(n, 78, 8, 6)
    s.put("plastic", "band", 0, 1216, mix(rgb(44, 45, 49), rgb(30, 30, 33), g)[:256], (0.40 + 0.20 * g)[:256], 0.0, stip[:256] * 2.6)
    s.put("rubber", "band", 0, 1472, mix(rgb(38, 38, 40), rgb(25, 25, 27), g)[:128], 0.55, 0.0, (np.sin(gy[:128] * TAU / 16) * 2.4))
    s.put("gauge", "unit", 0, 1600, paint_gauge(256), 0.16)
    lab = np.zeros((128, 640, 3)) + rgb(24, 24, 27)
    lab[:, :172] = rgb(196, 18, 24)
    lab[text_mask((128, 640), "3M", 86, 64, "Arial Black.ttf", width=124, height=72)] = 1.0
    lab[text_mask((128, 640), "SCOTT X3", 404, 64, "Arial Black.ttf", width=408, height=68)] = rgb(236, 238, 240)
    s.put("label", "unit", 256, 1600, lab, 0.34)
    pas = np.zeros((128, 256, 3)) + rgb(246, 190, 20)
    pas[text_mask((128, 256), "PASS", 128, 64, "Arial Black.ttf", width=208, height=76)] = 0.04
    s.put("pass", "unit", 256, 1728, pas, 0.40)
    col, rough, metal, hg = trim_tape(512, 256, 256)
    s.put("trim", "unit", 896, 1600, col, rough, metal, hg)
    # Facepiece lens: opaque to the renderer (no sorting or extra draw call), painted as tinted polycarbonate with a sky sweep
    v, u = np.mgrid[0:256, 0:256] / 255.0
    lens = mix(rgb(30, 40, 46), rgb(150, 178, 192), np.clip(1.15 - 1.5 * v, 0, 1) ** 1.5)
    lens = mix(lens, rgb(226, 240, 246), np.exp(-((u - 0.30 - 0.22 * v) / 0.055) ** 2) * 0.62)
    lens = mix(lens, rgb(200, 220, 230), np.exp(-((u - 0.45 - 0.22 * v) / 0.022) ** 2) * 0.45)
    s.put("lens", "unit", 1408, 1600, lens, 0.045, 0.35)
    for i, (k, c, r, m) in enumerate((("steel", rgb(206, 208, 212), 0.26, 0.95), ("brass", rgb(228, 180, 88), 0.24, 0.95), ("yellow", rgb(246, 190, 20), 0.42, 0),
                                      ("red", rgb(206, 20, 26), 0.34, 0), ("lime", rgb(206, 255, 30), 0.26, 0.1), ("led", rgb(70, 255, 110), 0.25, 0),
                                      ("liner", rgb(30, 30, 31), 0.90, 0), ("carbon", rgb(38, 39, 43), 0.28, 0))):
        s.swatch(k, 128 * i, 1888, c, r, m, 128)
    _, x0, y0, x1, y1 = s.regions["led"]
    s.emit[y0:y1, x0:x1] = rgb(60, 255, 92)
    return s


def face_sheet(f):
    """The three 2048 px maps of one face: skin and stubble, baked sculpt with pores and lines, gloss."""
    col, nrm, gloss = paint_face(f, [face_mesh(f), ear_mesh(f)])
    return {"albedo": image(f"{f.tag}_face_albedo", col), "normal": image(f"{f.tag}_face_normal", nrm, True), "orm": image(f"{f.tag}_face_orm", gloss, True)}


def helmet_textures():
    """Hand-tooled Cairns leather. Engine 9 yellow by default; PFRCrewmatesController swaps in Yellow / Red / White."""
    m = 512
    grain = ridged(m, 41, 26) ** 2 * 3 + fbm(m, 42, 6, 4) * 8
    g = fbm(m, 43, 4, 6, 0.6)
    scuff = np.clip(ridged(m, 47, 10) ** 10 * 1.3 - 0.45, 0, 1)
    col = mix(rgb(244, 192, 26), rgb(214, 152, 14), g)
    col = mix(col, rgb(70, 54, 34), np.clip(fbm(m, 49, 5, 5) * 2.1 - 1.35, 0, 1) * 0.45)
    col = mix(col, rgb(120, 84, 30), scuff * 0.30)
    return {"albedo": image("helmet_leather_albedo", col), "normal": image("helmet_leather_normal", normal_from_height(grain, 0.8), True),
            "orm": image("helmet_leather_orm", orm(np.clip(0.28 + 0.20 * g + 0.25 * scuff, 0, 1), np.zeros((m, m))), True)}


def uniform_sheet():
    """Station uniform: pressed navy twill shirt and trousers, polished leather, skin, badge, patch and nameplate."""
    n, s = 1024, Sheet(1024, 2048)
    y, x = np.mgrid[0:n, 0:n]
    twill = 0.5 + 0.5 * np.sin((x + y) * TAU / 8)
    soft, crease = fbm(n, 101, 3, 4, 0.5), warp(n, 105, 4, 160) ** 3
    fleck = rng(9).random((n, n))
    for name, y0, a, b, r, k in (("cloth", 0, (37, 50, 86), (27, 37, 66), 0.74, 9.0), ("pants", 800, (29, 37, 62), (21, 27, 47), 0.79, 11.0)):
        col = mix(rgb(*a), rgb(*b), soft) * (0.82 + 0.20 * twill + 0.06 * fleck)[..., None]
        col = mix(col, rgb(70, 84, 120), crease * 0.16)
        s.put(name, "band", 0, y0, col[:800], r - 0.06 * twill[:800], 0.0, (twill * 1.5 + soft * 22 + crease * k)[:800])
    g, grain = fbm(n, 111, 6, 5), ridged(n, 112, 60) ** 2
    s.put("leather", "band", 0, 1600, mix(rgb(30, 29, 30), rgb(16, 16, 17), g)[:128], (0.15 + 0.14 * g)[:128], 0.0, (grain * 0.7)[:128])
    s.put("skin", "band", 0, 1728, throat_skin()[:64], 0.56, 0.0, 0.0)
    patch = paint_patch(256)
    s.put("patch", "unit", 0, 1792, patch, 0.70, 0.0, patch.mean(-1) * 3)
    c, h = paint_badge(256)
    s.put("badge", "unit", 256, 1792, c, 0.20, 0.92, h)
    plate = np.zeros((64, 256, 3)) + rgb(226, 182, 82)
    ink = text_mask((64, 256), "STATION 9", 128, 32, "Arial Bold.ttf", width=200, height=30)
    plate[ink] = rgb(24, 20, 16)
    s.put("plate", "unit", 512, 1792, plate, 0.22, np.where(ink, 0.0, 0.95), np.where(ink, 0.0, 2.0))
    dial = np.zeros((64, 64, 3)) + rgb(14, 16, 18)
    dial[text_mask((64, 64), "09:09", 32, 32, "Arial Bold.ttf", width=46)] = rgb(150, 235, 190)
    s.put("dial", "unit", 512, 1856, dial, 0.10)
    for i, (k, c, r, m) in enumerate((("steel", rgb(222, 225, 230), 0.18, 0.95), ("brass", rgb(230, 184, 84), 0.20, 0.95), ("plastic", rgb(24, 25, 30), 0.34, 0),
                                      ("sole", rgb(34, 34, 36), 0.78, 0), ("lace", rgb(20, 20, 22), 0.85, 0), ("tee", rgb(18, 23, 42), 0.86, 0))):
        s.swatch(k, 576 + 64 * i, 1856, c, r, m)
    return s


def maltese(n, cx, cy, r):
    """Signed-ish Maltese cross field: > 0 inside. Four flared arms with notched ends."""
    y, x = np.mgrid[0:n, 0:n]
    dx, dy = (x + 0.5) / n - cx, cy - (y + 0.5) / n
    a = np.abs(((np.arctan2(dy, dx) + PI / 4) % (PI / 2)) - PI / 4)
    d = np.hypot(dx, dy) / r
    arm = np.cos(a) * d                                       # distance along the arm
    half = 0.13 + 0.44 * np.maximum(arm, 0) ** 1.4
    return np.minimum(np.minimum(half - np.sin(a) * d, 1.0 - arm - 0.13 * np.exp(-(np.sin(a) * d / 0.10) ** 2)) * 1.0, 1.0), d


def paint_patch(n):
    """PF&R shoulder patch: navy field, gold merrowed edge, red cross."""
    col = np.zeros((n, n, 3)) + rgb(18, 26, 54)
    y, x = np.mgrid[0:n, 0:n] / n
    e = np.minimum(np.minimum(x, 1 - x), np.minimum(y, 1 - y))
    f, d = maltese(n, 0.5, 0.53, 0.30)
    col[f > 0] = rgb(244, 196, 50)
    col[f > 0.055] = rgb(178, 18, 22)
    col[d < 0.40] = rgb(244, 196, 50)
    col[d < 0.33] = rgb(18, 26, 54)
    col[text_mask((n, n), "9", n * 0.5, n * 0.53, "Arial Black.ttf", height=n * 0.13)] = 1.0
    col[text_mask((n, n), "PORTLAND", n * 0.5, n * 0.135, "Arial Black.ttf", width=n * 0.78, height=n * 0.11)] = rgb(250, 212, 70)
    col[text_mask((n, n), "FIRE & RESCUE", n * 0.5, n * 0.895, "Arial Bold.ttf", width=n * 0.78, height=n * 0.09)] = rgb(250, 250, 250)
    col[(e < 0.045)] = rgb(236, 184, 44)
    return col * (0.88 + 0.12 * np.sin((x - y) * n * TAU / 5))[..., None]


def paint_badge(n):
    """Die-struck silver PF&R Maltese badge with a gilt centre seal."""
    f, d = maltese(n, 0.5, 0.5, 0.49)
    a = np.arctan2(*np.mgrid[-1:1:n * 1j, -1:1:n * 1j])
    col = np.zeros((n, n, 3)) + rgb(196, 200, 208) * (0.90 + 0.10 * np.sin(a * 40))[..., None]
    h = np.clip(f * 30, 0, 4) + 1.2 * np.sin(a * 40)
    col[f < 0.05] = rgb(232, 235, 240)
    col[d < 0.44] = rgb(232, 186, 84)
    h[d < 0.44] = 9
    col[d < 0.34] = rgb(206, 156, 60)
    h[d < 0.34] = 6
    m = text_mask((n, n), "9", n * 0.5, n * 0.5, "Arial Black.ttf", height=n * 0.20)
    col[m], h[m] = rgb(20, 26, 48), 9
    for t, cy in (("PORTLAND", 0.17), ("FIRE", 0.83)):
        m = text_mask((n, n), t, n * 0.5, n * cy, "Arial Black.ttf", width=n * 0.34, height=n * 0.075)
        col[m], h[m] = rgb(28, 32, 48), 2
    return col, h


SHIELD_W, SHIELD_H = 0.112, 0.142


def shield_half_width(v):
    """Half width (m) of the front piece at height fraction v."""
    return np.interp(v, [0, 0.10, 0.35, 0.62, 0.80, 0.90, 0.96, 1.0], np.array([0.040, 0.0475, 0.0540, 0.0530, 0.0455, 0.0400, 0.0340, 0.0240]))


def paint_shield():
    """Cairns-style front piece: gold-stitched red leather, arched PORTLAND / FIRE ribbons, big gold 9."""
    n = 512
    y, x = np.mgrid[0:n, 0:n]
    leather = fbm(n, 71, 20, 4)
    red, gold = rgb(150, 14, 18), rgb(232, 176, 58)
    col = mix(red, rgb(104, 8, 12), leather)
    metal, rough = np.zeros((n, n)), 0.42 + 0.18 * leather
    u = (x + 0.5) / n
    v = 1 - (y + 0.5) / n
    half = shield_half_width(v)
    d = half - np.abs(u - 0.5) * SHIELD_W            # metres to the side edge
    d = np.minimum(d, np.minimum(v, 1 - v) * SHIELD_H)
    border = d < 0.0052
    stitch = (np.abs(d - 0.0076) < 0.0009) & (((x + y) % 18) < 11)
    ribbon = ((v > 0.735) & (v < 0.885)) | ((v > 0.085) & (v < 0.225))
    ribbon &= d > 0.0052
    rib_edge = ribbon & ((np.abs(v - 0.735) < 0.010) | (np.abs(v - 0.885) < 0.010) | (np.abs(v - 0.085) < 0.010) | (np.abs(v - 0.225) < 0.010))
    col[ribbon] = rgb(20, 18, 18)
    nine = text_mask((n, n), "9", n * 0.5, n * 0.515, "Arial Black.ttf", height=n * 0.40)
    halo = nine.copy()
    for a in np.linspace(0, TAU, 24, endpoint=False):
        halo |= np.roll(nine, (int(round(9 * math.sin(a))), int(round(9 * math.cos(a)))), (0, 1))
    col[halo] = rgb(18, 12, 12)
    words = text_mask((n, n), "PORTLAND", n * 0.5, n * (1 - 0.81), "Arial Bold.ttf", width=n * 0.62, height=n * 0.090)
    words |= text_mask((n, n), "FIRE", n * 0.5, n * (1 - 0.155), "Arial Black.ttf", width=n * 0.44, height=n * 0.095)
    for m in (border, stitch, rib_edge, nine, words):
        col[m] = gold * (0.88 + 0.12 * leather[m])[:, None]
        metal[m], rough[m] = 0.55, 0.34
    hgt = leather * 3 + np.where(border | rib_edge | nine | words, 5.0, 0.0) + stitch * 2.0
    return {"albedo": image("helmet_shield_9_albedo", col), "normal": image("helmet_shield_normal", normal_from_height(hgt, 0.35), True),
            "orm": image("helmet_shield_orm", orm(rough, metal), True)}


def paint_bottle(W, H):
    """SCBA cylinder wrap: carbon ends, yellow 4500 PSI belly. u = around (0.5 faces away from the wearer), v = along."""
    y, x = np.mgrid[0:H, 0:W]
    v = 1 - (y + 0.5) / H
    tow = ((x // 16 + y // 16) % 4) < 2
    weave = np.abs(np.sin(x * PI / 8))
    carbon = np.where(tow[..., None], rgb(56, 58, 63), rgb(25, 26, 29)) * (0.85 + 0.25 * weave)[..., None]
    dirt = np.tile(fbm(H, 81, 4, 7, 0.6), (1, W // H))
    yel = mix(rgb(252, 200, 18), rgb(216, 158, 12), dirt)
    yellow = (v > 0.27) & (v < 0.80)
    col = np.where(yellow[..., None], yel, carbon)
    rough = np.where(yellow, 0.30 + 0.2 * dirt, 0.20)
    refl = (np.abs(v - 0.305) < 0.018) | (np.abs(v - 0.765) < 0.018)
    col[refl] = rgb(222, 226, 228)
    col[(np.abs(v - 0.335) < 0.006) | (np.abs(v - 0.735) < 0.006)] = rgb(20, 20, 22)
    hgt = np.where(yellow, 2.0, weave * 0.8 + tow * 0.8)
    for s, cy, w, h, f in (("PF&R 9", 0.635, 0.30, 0.125, "Arial Black.ttf"), ("3M SCOTT", 0.515, 0.24, 0.060, "Arial Bold Italic.ttf"),
                           ("4500 PSI", 0.420, 0.25, 0.070, "Arial Black.ttf")):
        ink = text_mask((H, W), s, W * 0.5, H * (1 - cy), f, width=W * w, height=H * h)
        col[ink], hgt[ink] = rgb(16, 16, 17), 2.6
    col = mix(col, rgb(40, 34, 28), np.clip(np.tile(fbm(H, 83, 7, 6), (1, W // H)) * 2.3 - 1.55, 0, 1) * 0.55)
    return col, rough, np.where(refl, 0.5, 0.0), hgt


def paint_letters(k=1):
    """Coat-tail name patch: PORTLAND FIRE / STATION 9, lime reflective letters on black."""
    H, W = 128 * k, 352 * k
    col = np.zeros((H, W, 3)) + rgb(22, 22, 23)
    m = text_mask((H, W), "PORTLAND FIRE", W * 0.5, H * 0.33, "Arial Black.ttf", width=W * 0.90, height=H * 0.34)
    m |= text_mask((H, W), "STATION 9", W * 0.5, H * 0.73, "Arial Black.ttf", width=W * 0.62, height=H * 0.30)
    col[m] = rgb(214, 255, 40)
    return col


def paint_gauge(n=128):
    y, x = np.mgrid[0:n, 0:n]
    dx, dy = (x + 0.5) / n - 0.5, 0.5 - (y + 0.5) / n
    r, a = np.hypot(dx, dy), np.degrees(np.arctan2(dx, dy))
    col = np.zeros((n, n, 3)) + rgb(232, 236, 226)
    col[(r > 0.34) & (r < 0.43) & (a < -60)] = rgb(210, 30, 24)
    col[(r > 0.34) & (r < 0.43) & (a >= -60)] = rgb(40, 170, 70)
    col[(r > 0.30) & (r < 0.44) & (np.abs((a + 360) % 30 - 15) > 13.2)] = 0.05
    col[(np.abs(dx * math.cos(1.2) - dy * math.sin(1.2)) < 0.018) & (dx * math.sin(1.2) + dy * math.cos(1.2) > -0.05) & (r < 0.38)] = 0.03
    col[r > 0.455] = 0.03
    return col


# =============================================================================
# 2. MATERIALS
# =============================================================================

def material(name, tex, nstr=1.0, emit=0.0, rough=0.5, **inputs):
    """Principled material from a dict of albedo / normal / orm / emission images. Without an orm map the roughness is `rough`;
    `inputs` sets further sockets, with _ for a space (Coat_Weight=1.0)."""
    if bpy is None:
        return SimpleNamespace(name=name, tex=tex, nstr=nstr, rough=rough, inputs=inputs)
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out, b = nt.nodes.new("ShaderNodeOutputMaterial"), nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(b.outputs["BSDF"], out.inputs["Surface"])

    def sample(img):
        t = nt.nodes.new("ShaderNodeTexImage")
        t.image = img
        return t.outputs["Color"]
    nt.links.new(sample(tex["albedo"]), b.inputs["Base Color"])
    b.inputs["Roughness"].default_value, b.inputs["Metallic"].default_value = rough, 0.0
    if "orm" in tex:
        s = nt.nodes.new("ShaderNodeSeparateColor")
        nt.links.new(sample(tex["orm"]), s.inputs["Color"])
        nt.links.new(s.outputs["Green"], b.inputs["Roughness"])
        nt.links.new(s.outputs["Blue"], b.inputs["Metallic"])
    if "normal" in tex:
        nm = nt.nodes.new("ShaderNodeNormalMap")
        nm.inputs["Strength"].default_value = nstr
        nt.links.new(sample(tex["normal"]), nm.inputs["Color"])
        nt.links.new(nm.outputs["Normal"], b.inputs["Normal"])
    if "emission" in tex:
        nt.links.new(sample(tex["emission"]), b.inputs["Emission Color"])
        b.inputs["Emission Strength"].default_value = emit
    for k, v in inputs.items():
        b.inputs[k.replace("_", " ")].default_value = v
    m.use_backface_culling = True
    return m


def eye_material(name, f):
    """Wet eyeball: almost mirror-smooth, under a full clear coat."""
    return material(name, eye_maps(f), 0.7, rough=0.04, Coat_Weight=1.0, Coat_Roughness=0.04, Coat_IOR=1.376)


def hair_material(name, tex):
    return material(name, tex, Anisotropic=0.6)


# Which sheet and glTF material serves a part's logical materials. Filled by the two build functions.
SHEETS = {}            # sheet name -> Sheet
SURFACE = {}           # (part sheet, logical material) -> (surface material name, sheet name)


def resolve(sheet, mat):
    return SURFACE.get((sheet, mat)) or SURFACE[(sheet, "*")]


# =============================================================================
# 3. GEOMETRY KIT
# =============================================================================

def smoothstep(a, b, x):
    t = min(max((x - a) / (b - a), 0.0), 1.0)
    return t * t * (3 - 2 * t)


def catmull(rows, sub):
    out = []
    for i in range(len(rows) - 1):
        p0, p1 = rows[max(i - 1, 0)], rows[i]
        p2, p3 = rows[i + 1], rows[min(i + 2, len(rows) - 1)]
        for k in range(sub):
            t = k / sub
            out.append([0.5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t * t + (3 * b - a - 3 * c + d) * t ** 3)
                        for a, b, c, d in zip(p0, p1, p2, p3)])
    out.append(list(rows[-1]))
    return out


class Surf:
    """A garment: vertical superellipse loft P(theta, z) plus a fold displacement. theta 0 = +X, 90 deg = front."""

    def __init__(self, rows, power=2.3, disp=None):
        rows = sorted(rows, key=lambda r: r[2])
        self.t = np.array(catmull(rows, 10))
        self.power, self.disp = power, disp
        self.z0, self.z1 = rows[0][2], rows[-1][2]
        self.flats = []          # (z, half width) where sewn-on tape irons out the folds

    def base(self, th, z):
        cx, cy, rx, ry = (float(np.interp(z, self.t[:, 2], self.t[:, k])) for k in (0, 1, 3, 4))
        e = 2.0 / self.power
        c, s = math.cos(th), math.sin(th)
        return Vector((cx, cy, z)), Vector((math.copysign(abs(c) ** e, c) * rx, math.copysign(abs(s) ** e, s) * ry, 0))

    def P(self, th, z, off=0.0):
        c, r = self.base(th, z)
        d = self.disp(th, z) if self.disp else 0.0
        for zf, hw in self.flats:
            d *= 0.22 + 0.78 * smoothstep(hw + 0.004, hw + 0.030, abs(z - zf))
        d += off
        return c + r * (1.0 + d / max(r.length, 1e-5))

    def N(self, th, z):
        a = self.P(th + 0.03, z) - self.P(th - 0.03, z)
        b = self.P(th, z + 0.004) - self.P(th, z - 0.004)
        n = a.cross(b)
        return n.normalized() if n.length > 1e-12 else Vector((0, 0, 1))


def nz(p, scale, seed):
    return noise.noise(Vector((p[0] * scale + seed * 7.13, p[1] * scale - seed * 3.7, p[2] * scale + seed)))


def drape(bends=(), amp=0.004, seed=0, stack=None, press=None):
    """Heavy-cloth displacement: soft volume, long slanted tension folds, chevron compression folds at each
    (z, amp, inner_theta) bend, optional stacking above a cuff and an optional pressed crease front and back."""
    def f(th, z):
        p = (math.cos(th) * 0.08, math.sin(th) * 0.08, z * 0.55)
        d = amp * (1.5 * nz(p, 13, seed) + 0.7 * nz(p, 29, seed + 3))
        ph = z * TAU / 0.130 + 1.7 * math.sin(th + seed) + 2.4 * nz(p, 8, seed + 7)
        d += amp * 0.9 * ((1 - abs(math.sin(ph * 0.5))) ** 2 - 0.3)
        for zb, a, inner in bends:
            w = math.exp(-((z - zb) / 0.050) ** 2)
            c = math.cos(th - inner)
            ph = (z - zb) * TAU / 0.046 + 1.5 * c * (1 if z > zb else -1) + 1.2 * nz(p, 11, seed + 9)
            d += a * w * (0.22 + 0.78 * max(0.0, c)) * ((1 - abs(math.sin(ph * 0.5))) ** 1.4 * 1.7 - 0.6)
        if stack:
            za, zb, a = stack
            w = smoothstep(za - 0.02, za + 0.02, z) * (1 - smoothstep(zb - 0.04, zb + 0.02, z))
            d += a * w * ((1 - abs(math.sin(z * PI / 0.062 + 0.55 * math.sin(th + seed) + 0.35 * math.sin(2 * th)))) * 1.6 - 0.6)
        if press:
            d += press * (math.exp(-((math.cos(th)) / 0.09) ** 2))
        return d
    return f


class Part:
    """One node's mesh, authored in character space and shifted to its joint on finish."""
    TILE = {"helmet": 0.22}                 # every sheet band is authored at SHEET_M

    def __init__(self, name, pivot, parent, group, sheet="turnout"):
        self.name, self.pivot, self.parent, self.group, self.sheet = name, Vector(pivot), parent, group, sheet
        self.bm = bmesh.new()
        self.uv = self.bm.loops.layers.uv.new("UVMap")
        self.stow = self.bm.verts.layers.int.new("stow")        # 1 = belongs to the stowed facepiece shape key
        self.mats = []
        self.ao_floor = 0.38

    def _mat(self, m):
        if m not in self.mats:
            self.mats.append(m)
        return self.mats.index(m)

    def _remap(self, faces, mat, planar=False):
        """Move freshly authored UVs (tiles, or 0..1 for graphics) into this material's region of the sheet."""
        _, sheet = resolve(self.sheet, mat)
        if sheet is None:
            return
        sh = SHEETS[sheet]
        mode, x0, y0, x1, y1 = sh.regions[mat]
        if mode == "free":
            return
        loops = [lp[self.uv] for f in faces for lp in f.loops]
        us, vs = [q.uv[0] for q in loops], [q.uv[1] for q in loops]
        u0, v0, du, dv = min(us), min(vs), max(max(us) - min(us), 1e-6), max(max(vs) - min(vs), 1e-6)
        pad = 5 if mode in ("band", "tape") else 8 if mode == "fit" else 1
        x0, y0, x1, y1 = x0 + pad, y0 + pad, x1 - pad, y1 - pad
        if mode == "unit" and (planar or u0 < -0.01 or u0 + du > 1.01):
            mode = "fit"
        shift = zlib.crc32(self.name.encode()) % 89 / 89.0 if mode == "band" else 0.0
        px = sh.w / SHEET_M * self.TILE.get(mat, SHEET_M)
        for q in loops:
            u, v = q.uv
            if mode == "band":                                   # real scale; shrink only if the part is taller than the band
                k = min(px, (y1 - y0) / dv)
                q.uv = (u + shift, 1 - (y1 - shift * (y1 - y0 - k * dv) - (v - v0) * k) / sh.h)
            elif mode == "tape":
                q.uv = (u, 1 - (y1 - (v - v0) / dv * (y1 - y0)) / sh.h)
            else:
                if mode == "fit":
                    u, v = (u - u0) / du, (v - v0) / dv
                q.uv = ((x0 + u * (x1 - x0)) / sh.w, 1 - (y1 - v * (y1 - y0)) / sh.h)

    def grid(self, pts, mat, uvs, closed=False, out=None, cap0=False, cap1=False):
        """Quad grid pts[row][col]. `closed` wraps columns (uvs then need one extra column). `out` is a point or a
        direction function used to face the sheet outward."""
        rows, cols = len(pts), len(pts[0])
        mi = self._mat(mat)
        vs = [[self.bm.verts.new(p) for p in row] for row in pts]
        faces = []
        for i in range(rows - 1):
            for j in range(cols if closed else cols - 1):
                j1 = (j + 1) % cols
                f = self.bm.faces.new((vs[i][j], vs[i][j1], vs[i + 1][j1], vs[i + 1][j]))
                for lp, uv in zip(f.loops, (uvs[i][j], uvs[i][j + 1], uvs[i + 1][j + 1], uvs[i + 1][j])):
                    lp[self.uv].uv = uv
                faces.append(f)
        for flag, row, uvr in ((cap0, vs[0], uvs[0]), (cap1, vs[-1], uvs[-1])):
            if flag:
                c = self.bm.verts.new(sum((v.co for v in row), Vector()) / cols)
                cu = (sum(u[0] for u in uvr) / len(uvr), sum(u[1] for u in uvr) / len(uvr) + 0.02)
                for j in range(cols):
                    a, b = (j, (j + 1) % cols) if row is vs[-1] else ((j + 1) % cols, j)
                    f = self.bm.faces.new((row[a], row[b], c))
                    for lp, uv in zip(f.loops, (uvr[a if a or b != cols - 1 else cols], uvr[b if b or a != cols - 1 else cols], cu)):
                        lp[self.uv].uv = uv
                    faces.append(f)
        vote = 0.0
        for f in faces:
            f.material_index, f.smooth = mi, True
            f.normal_update()
            c = f.calc_center_median()
            o = out(c) if callable(out) else (c - Vector(out) if out is not None else Vector((0, 0, 1)))
            vote += f.normal.dot(o.normalized()) * f.calc_area()
        if vote < 0:
            bmesh.ops.reverse_faces(self.bm, faces=faces)
        self._remap(faces, mat)
        return faces

    # --- garments -------------------------------------------------------------------------------------------------
    def shell(self, s, mat, z0, z1, rings, n, bot=None, top=None, lip=0.0, seal=False, dense=()):
        """Mesh a Surf between z0 and z1. bot/top: None | "ball" (rounded joint cap) | "hem" (turned-in thickness) |
        "cap" (the Surf itself closes) | "tuck" (carries on inside the next garment piece).
        seal closes the inside of a bottom hem so low cameras never see through the garment. dense: heights that get
        extra rings because a fold cluster lives there."""
        tile = self.TILE.get(mat, SHEET_M)
        ths = [TAU * k / n for k in range(n)]
        data = []          # (points, v)

        def ball(z, sgn):
            c, _ = s.base(0, z)
            ring = [s.P(t, z) for t in ths]
            h = sum((p - c).length for p in ring) / n
            return [([c + (p - c) * math.cos(a) + Vector((0, 0, sgn * h * math.sin(a))) for p in ring], z + sgn * h * a)
                    for a in (math.radians(34), math.radians(66))]

        if bot == "ball":
            data += reversed(ball(z0, -1))
        elif bot == "hem":
            data.append(([s.P(t, z0 + 0.030, -0.016) for t in ths], z0 - 0.02))
            data.append(([s.P(t, z0, -0.008) for t in ths], z0 - 0.006))
        zs = np.linspace(z0, z1, 200)
        cdf = np.cumsum(1 + 1.8 * sum((np.exp(-((zs - d) / 0.045) ** 2) for d in dense), np.zeros(200)))
        for z in np.interp(np.linspace(cdf[0], cdf[-1], rings + 1), cdf, zs):
            z = float(z)
            o = lip * math.exp(-((z - z0) / 0.012) ** 2) if lip else 0.0
            data.append(([s.P(t, z, o) for t in ths], z))
        if top == "ball":
            data += ball(z1, 1)
        elif top == "hem":
            data.append(([s.P(t, z1, -0.008) for t in ths], z1 + 0.006))
            data.append(([s.P(t, z1 - 0.030, -0.016) for t in ths], z1 + 0.02))
        elif top == "tuck":
            data.append(([s.P(t, z1 + 0.003, -0.006) for t in ths], z1 + 0.006))
            data.append(([s.P(t, z1 + 0.045, -0.014) for t in ths], z1 + 0.045))
        zm = 0.5 * (z0 + z1)
        girth = sum((s.P(ths[k], zm) - s.P(ths[k - 1], zm)).length for k in range(n))
        rep = max(1, round(girth / tile))
        uvs = [[(rep * k / n, v / tile) for k in range(n + 1)] for _, v in data]
        axis = lambda c: c - s.base(0, min(max(c.z, z0), z1))[0]
        self.grid([d[0] for d in data], mat, uvs, True, axis, cap0=bot == "ball" or seal, cap1=top in ("ball", "cap"))

    def band(self, s, z, width, n, mat="trim", off=0.0035, th0=0.0, th1=TAU, tilt=0.0):
        """Reflective tape wrapped around a Surf, hugging its folds."""
        closed = th1 - th0 > TAU - 1e-4
        cols = [th0 + (th1 - th0) * k / n for k in range(n if closed else n + 1)]
        prof = ((-0.5, -0.003), (-0.5, off), (0.5, off), (0.5, -0.003))
        zz = lambda t, k: z + tilt * math.sin(t) + k * width
        pts = [[s.P(t, zz(t, k), o) for t in cols] for k, o in prof]
        girth = sum((pts[1][k] - pts[1][k - 1]).length for k in range(1, len(cols)))
        rep = max(1, round(girth / (width * 2)))
        uvs = [[(rep * 0.375 * k / n, v) for k in range(n + 1)] for v in (0.0, 0.02, 0.98, 1.0)]   # tape repeats every 1/8 sheet
        self.grid(pts, mat, uvs, closed, lambda c: c - s.base(0, c.z)[0])

    def patch(self, s, mat, th0, th1, z0, z1, h=0.006, nu=6, nv=6, taper=0.0, bulge=0.0, uv01=False, edge=0.16):
        """Raised conformal panel (pocket, flap, reinforcement). taper narrows the top, bulge puffs the middle."""
        tile = self.TILE.get(mat, SHEET_M)
        us = [0, *np.linspace(edge * 0.6, 1 - edge * 0.6, max(nu, 2)).tolist(), 1]
        vs = [0, *np.linspace(edge * 0.6, 1 - edge * 0.6, max(nv, 2)).tolist(), 1]
        mid = 0.5 * (th0 + th1)
        W = (s.P(th1, 0.5 * (z0 + z1)) - s.P(th0, 0.5 * (z0 + z1))).length
        H = z1 - z0
        pts, uvs = [], []
        for v in vs:
            row, ur = [], []
            for u in us:
                k = min(smoothstep(0, edge * 0.6, min(u, 1 - u)), smoothstep(0, edge * 0.6, min(v, 1 - v)))
                th = mid + (th0 + (th1 - th0) * u - mid) * (1 - taper * v)
                row.append(s.P(th, z0 + H * v, -0.003 + (h + 0.003) * k + bulge * math.sin(PI * u) * math.sin(PI * v)))
                ur.append((u, v) if uv01 else (u * W / tile, (z0 + H * v) / tile))
            pts.append(row)
            uvs.append(ur)
        self.grid(pts, mat, uvs, False, lambda c: c - s.base(0, c.z)[0])

    # --- hard surface ---------------------------------------------------------------------------------------------
    def tube(self, mat, pts, n=8, sub=4, cap=True, ref=(0, 0, 1), power=2.0):
        """Loft along a path of (x, y, z, r_side[, r_other])."""
        rows = catmull([(*p, p[3]) if len(p) == 4 else tuple(p) for p in pts], sub) if len(pts) > 2 and sub > 1 else [(*p, p[3]) if len(p) == 4 else tuple(p) for p in pts]
        c = [Vector(r[:3]) for r in rows]
        up, grid, uvs, run = Vector(ref), [], [], 0.0
        e, tile = 2.0 / power, self.TILE.get(mat, SHEET_M)
        centre = {}
        for i, r in enumerate(rows):
            t = (c[min(i + 1, len(c) - 1)] - c[max(i - 1, 0)]).normalized()
            side = up - t * up.dot(t)
            side = side.normalized() if side.length > 1e-4 else t.orthogonal().normalized()
            up = side
            oth = t.cross(side)
            ring = []
            for k in range(n):
                a, b = math.cos(TAU * k / n), math.sin(TAU * k / n)
                ring.append(c[i] + side * math.copysign(abs(a) ** e, a) * r[3] + oth * math.copysign(abs(b) ** e, b) * r[4])
            if i:
                run += (c[i] - c[i - 1]).length
            grid.append(ring)
            uvs.append([(k / n * max(1, round(TAU * r[3] / tile)), run / tile) for k in range(n + 1)])
        kd = lambda p: p - min(c, key=lambda q: (q - p).length_squared)
        self.grid(grid, mat, uvs, True, kd, cap, cap)

    def capsule(self, mat, a, b, r, n=8):
        """Rounded rod from a to b."""
        a, b = Vector(a), Vector(b)
        d = (b - a).normalized()
        rows = [(*(a - d * r * 0.9), r * 0.35), (*(a - d * r * 0.55), r * 0.82), (*a, r), (*b, r), (*(b + d * r * 0.55), r * 0.82), (*(b + d * r * 0.9), r * 0.35)]
        self.tube(mat, rows, n, 1)

    def mesh(self, P, faces, fuv, mat):
        """Indexed triangles relative to the head centre with one UV per corner."""
        mi = self._mat(mat)
        vs = [self.bm.verts.new(HC + Vector(p)) for p in np.asarray(P).tolist()]
        for idx, uvs in zip(np.asarray(faces).tolist(), np.asarray(fuv).tolist()):
            f = self.bm.faces.new([vs[i] for i in idx])
            f.material_index, f.smooth = mi, True
            for lp, uv in zip(f.loops, uvs):
                lp[self.uv].uv = uv

    def box(self, mat, c, size, rot=None, bevel=0.004):
        """Block with chamfered edges, mapped flat from each side."""
        m = Matrix.Translation(c) @ (rot.to_4x4() if rot else Matrix.Identity(4))
        mi, tile = self._mat(mat), self.TILE.get(mat, SHEET_M)
        half = [0.5 * q for q in size]
        b = min(bevel, 0.49 * min(size))
        verts = {}

        def vert(sg, k):
            """Corner `sg`, pulled in along both axes other than k."""
            key = (sg, k if b else 0)
            if key not in verts:
                q = Vector([sg[i] * (half[i] - (b if i != k else 0)) for i in range(3)])
                verts[key] = (self.bm.verts.new(m @ q), q)
            return verts[key]
        polys = []
        for k in range(3):                                                      # six sides, then twelve edges and eight corners
            i, j = (k + 1) % 3, (k + 2) % 3
            for s in (1, -1):
                ring = []
                for p, q in ((1, 1), (-1, 1), (-1, -1), (1, -1)):
                    sg = [0, 0, 0]
                    sg[k], sg[i], sg[j] = s, p, q
                    ring.append((tuple(sg), k))
                polys.append(ring)
            if b:
                for p in (1, -1):
                    for q in (1, -1):
                        lo, hi = [0, 0, 0], [0, 0, 0]
                        lo[k], lo[i], lo[j], hi[k], hi[i], hi[j] = -1, p, q, 1, p, q
                        polys.append([(tuple(lo), i), (tuple(hi), i), (tuple(hi), j), (tuple(lo), j)])
        if b:
            polys += [[((x, y, z), k) for k in range(3)] for x in (1, -1) for y in (1, -1) for z in (1, -1)]
        geom = []
        for ring in polys:
            vs = [vert(*r) for r in ring]
            nrm = (vs[1][1] - vs[0][1]).cross(vs[2][1] - vs[0][1])
            if nrm.dot(sum((v[1] for v in vs), Vector())) < 0:
                vs, nrm = vs[::-1], -nrm
            f = self.bm.faces.new([v[0] for v in vs])
            f.material_index, f.smooth = mi, True
            ax = max(range(3), key=lambda i: abs(nrm[i]))
            for lp, (_, q) in zip(f.loops, vs):
                u = [q[i] for i in range(3) if i != ax]
                lp[self.uv].uv = (u[0] / tile, u[1] / tile)
            geom.append(f)
        self._remap(geom, mat, True)

    def pleats(self, s, mat, th0, th1, z0, z1, count, depth, nu=7, base=0.004):
        """Bellows: `count` accordion folds lying over each other, deepest in the middle and running out at the side seams."""
        tile = self.TILE.get(mat, SHEET_M)
        pitch = (z1 - z0) / count
        prof = [(z0, -0.003)]
        for k in range(count):
            z = z0 + pitch * k
            prof += [(z + pitch * 0.10, 0.12), (z + pitch * 0.34, 0.92), (z + pitch * 0.60, 1.0), (z + pitch * 0.94, 0.30)]
        prof.append((z1, -0.003))
        pts, uvs = [], []
        W = (s.P(th1, 0.5 * (z0 + z1)) - s.P(th0, 0.5 * (z0 + z1))).length
        for i, (z, d) in enumerate(prof):
            row, ur = [], []
            for j in range(nu + 1):
                u = j / nu
                k = math.sin(PI * u) ** 0.6 if 0 < j < nu else 0.0
                o = d if d < 0 else base * (1 if 0 < j < nu else -1) + depth * d * k
                row.append(s.P(th0 + (th1 - th0) * u, z - 0.10 * pitch * k * (d > 0.5), o))
                ur.append((u * W / tile, (z0 + (z - z0) * 1.5) / tile))
            pts.append(row)
            uvs.append(ur)
        self.grid(pts, mat, uvs, False, lambda c: c - s.base(0, c.z)[0])

    def lathe(self, mat, prof, origin, axis, n=20, uv_v=None, ref=(0, 0, 1)):
        """Revolve [(radius, distance)] about `axis`. Zero radii become poles."""
        ax = Vector(axis).normalized()
        side = Vector(ref) - ax * ax.dot(Vector(ref))
        side = side.normalized() if side.length > 1e-4 else ax.orthogonal().normalized()
        oth, o = ax.cross(side), Vector(origin)
        d0, d1 = prof[0][1], prof[-1][1]
        pts = [[o + ax * d + (side * math.cos(TAU * k / n) + oth * math.sin(TAU * k / n)) * max(r, 1e-4) for k in range(n)] for r, d in prof]
        uvs = [[(k / n, (d - d0) / max(d1 - d0, 1e-6)) for k in range(n + 1)] for r, d in prof]
        mid = o + ax * 0.5 * (d0 + d1)
        self.grid(pts, mat, uvs, True, lambda c: c - (o + ax * min(max((c - o).dot(ax), d0 + 0.25 * (d1 - d0)), d0 + 0.75 * (d1 - d0))) if d1 - d0 > 0.02 else c - mid)

    def ring(self, mat, c, normal, R, r, n=12, m=5, squash=1.0):
        """Torus; squash stretches one axis for carabiners."""
        q = Vector(normal).to_track_quat("Z", "Y")
        pts, uvs = [], []
        for i in range(n + 1):
            a = TAU * i / n
            d = Vector((math.cos(a), math.sin(a) * squash, 0))
            pts.append([Vector(c) + q @ (d * R + Vector((math.cos(a), math.sin(a), 0)) * r * math.cos(TAU * k / m) + Vector((0, 0, r * math.sin(TAU * k / m)))) for k in range(m)])
            uvs.append([(i / n, k / m) for k in range(m + 1)])
        rc = [Vector(c) + q @ Vector((math.cos(TAU * i / n) * R, math.sin(TAU * i / n) * squash * R, 0)) for i in range(n)]
        self.grid(pts, mat, uvs, True, lambda p: p - min(rc, key=lambda q2: (q2 - p).length_squared))

    def strap(self, mat, path, width, thick=0.005):
        """Ribbon along [(point, outward normal)], with real edges."""
        P = [Vector(p) for p, _ in path]
        pts, uvs, run, tile = [], [], 0.0, self.TILE.get(mat, SHEET_M)
        for i, (p, nrm) in enumerate(path):
            p, nrm = Vector(p), Vector(nrm).normalized()
            t = (P[min(i + 1, len(P) - 1)] - P[max(i - 1, 0)]).normalized()
            s = t.cross(nrm).normalized() * width * 0.5
            o = nrm * thick
            pts.append([p - s, p - s + o, p + s + o, p + s])
            if i:
                run += (P[i] - P[i - 1]).length
            uvs.append([(run / tile, 0.0), (run / tile, 0.06), (run / tile, 0.94), (run / tile, 1.0)])
        nm = [Vector(x).normalized() for _, x in path]
        self.grid(pts, mat, uvs, False, lambda c: nm[min(range(len(P)), key=lambda i: (P[i] - c).length_squared)])

    def finish_mesh(self):
        bm = self.bm
        bmesh.ops.triangulate(bm, faces=[f for f in bm.faces if len(f.verts) > 3])
        bm.normal_update()
        for e in bm.edges:
            if len(e.link_faces) == 2:
                hard = bm_hard(self.mats[e.link_faces[0].material_index], self.sheet)
                e.smooth = e.calc_face_angle(0) < math.radians(hard)
        return bm


def bm_hard(mat, sheet=""):
    if mat in ("hair", "eye") or (mat == "skin" and sheet not in ("turnout", "uniform")):
        return 181.0                              # the baked face normals assume one normal per vertex, lid margins included
    return 75.0 if mat in ("cloth", "pants", "skin", "glove", "eye", "nomex", "leather") else 42.0


LETTERED = ("letters", "patch", "plate", "badge", "dial", "label", "pass")


def mirrored(src, name, parent, group, pivot):
    """Left-hand copy of a right-hand part. Lettering is flipped back so it still reads."""
    p = Part(name, pivot, parent, group, src.sheet)
    p.bm.free()
    p.bm = src.bm.copy()
    p.uv = p.bm.loops.layers.uv["UVMap"]
    p.stow = p.bm.verts.layers.int["stow"]
    p.mats = list(src.mats)
    for v in p.bm.verts:
        v.co.x = -v.co.x
    bmesh.ops.reverse_faces(p.bm, faces=p.bm.faces)
    for f in p.bm.faces:
        mat = p.mats[f.material_index]
        if mat in LETTERED:
            sh = SHEETS[resolve(p.sheet, mat)[1]]
            _, x0, _, x1, _ = sh.regions[mat]
            for lp in f.loops:
                lp[p.uv].uv.x = (x0 + x1) / sh.w - lp[p.uv].uv.x
    return p


def mx(p):
    return (-p[0], p[1], p[2])


# =============================================================================
# 4. TURNOUTS
# =============================================================================

COAT = Surf([(0, 0.000, 1.020, 0.176, 0.137), (0, 0.000, 1.060, 0.172, 0.133), (0, 0.001, 1.120, 0.177, 0.136), (0, 0.004, 1.200, 0.191, 0.147),
             (0, 0.006, 1.290, 0.205, 0.156), (0, 0.004, 1.360, 0.209, 0.154), (0, -0.002, 1.408, 0.202, 0.142), (0, -0.007, 1.446, 0.180, 0.122),
             (0, -0.011, 1.473, 0.136, 0.102), (0, -0.013, 1.496, 0.108, 0.091), (0, -0.014, 1.516, 0.092, 0.085)],
            2.35, drape([(1.155, 0.0075, FRONT), (1.120, 0.0060, BACK), (1.335, 0.0040, 0.0), (1.335, 0.0040, PI)], 0.0045, 1))
SKIRT = Surf([(0, 0.002, 0.772, 0.215, 0.179), (0, 0.001, 0.850, 0.207, 0.169), (0, 0.0, 0.950, 0.193, 0.153), (0, 0.0, 1.000, 0.180, 0.142),
              (0, 0.0, 1.040, 0.168, 0.131), (0, 0.0, 1.100, 0.158, 0.122)], 2.4, drape([(0.985, 0.0055, BACK), (0.985, 0.0045, FRONT)], 0.0062, 6))
SEAT = Surf([(0, 0.0, 0.800, 0.110, 0.095), (0, -0.004, 0.850, 0.168, 0.128), (0, -0.004, 0.930, 0.174, 0.132), (0, 0.0, 1.000, 0.155, 0.118)], 2.3)
THIGH = Surf([(0.104, 0.004, 0.470, 0.080, 0.084), (0.104, 0.006, 0.540, 0.084, 0.089), (0.103, 0.004, 0.680, 0.092, 0.100), (0.101, -0.002, 0.800, 0.099, 0.109), (0.100, -0.004, 0.900, 0.096, 0.106)],
             2.1, drape([(0.545, 0.0085, BACK), (0.800, 0.0075, FRONT)], 0.0058, 9))
SHIN = Surf([(0.108, -0.006, 0.105, 0.082, 0.092), (0.108, -0.007, 0.180, 0.079, 0.089), (0.107, -0.012, 0.300, 0.082, 0.092), (0.105, -0.004, 0.420, 0.080, 0.086), (0.104, 0.003, 0.510, 0.078, 0.083)],
            2.1, drape([(0.450, 0.0080, BACK)], 0.0046, 12, stack=(0.17, 0.37, 0.0085)))
UPPER = Surf([(0.232, -0.006, 1.120, 0.055, 0.059), (0.231, -0.006, 1.180, 0.058, 0.063), (0.226, -0.005, 1.270, 0.063, 0.070), (0.218, -0.005, 1.335, 0.066, 0.076), (0.210, -0.006, 1.372, 0.062, 0.073), (0.204, -0.006, 1.396, 0.051, 0.062), (0.198, -0.007, 1.413, 0.033, 0.043), (0.195, -0.007, 1.420, 0.012, 0.016)],
             2.05, drape([(1.185, 0.0065, FRONT), (1.350, 0.0035, PI)], 0.0036, 15))
FORE = Surf([(0.234, 0.001, 0.884, 0.052, 0.055), (0.234, 0.0, 0.950, 0.055, 0.058), (0.233, -0.003, 1.050, 0.058, 0.062), (0.232, -0.006, 1.150, 0.055, 0.059)],
            2.05, drape([(1.095, 0.0070, FRONT)], 0.0042, 18, stack=(0.97, 1.06, 0.0050)))
for _surf, _bands in ((SKIRT, ((0.824, 0.038),)), (COAT, ((1.052, 0.024), (1.250, 0.038), (1.350, 0.012))), (UPPER, ((1.285, 0.030),)),
                      (FORE, ((0.944, 0.032), (0.900, 0.010), (1.100, 0.026))), (SHIN, ((0.214, 0.038), (0.124, 0.013), (0.440, 0.036)))):
    _surf.flats += _bands


def socket_ball(p, mat, c, r, n=12):
    """Cloth sphere concentric with a joint: whatever the limb does, there is never a hole at the shoulder or hip."""
    p.lathe(mat, [(r * math.cos(a), r * math.sin(a)) for a in np.radians((-90, -48, -16, 16, 48, 90))], c, (0, 0, 1), n)


def both(c):
    return (c, mx(c))


def build_pelvis(parts):
    p = Part("Pelvis", PELVIS, "Root", "torso")
    p.shell(SEAT, "cloth", 0.805, 0.960, 3, 14, bot="ball")
    for c in both((0.100, -0.002, 0.898)):
        socket_ball(p, "cloth", c, 0.094)
    p.shell(SKIRT, "cloth", 0.772, 1.100, 11, 34, bot="hem", lip=0.003, seal=True, dense=(0.985,))
    p.band(SKIRT, 0.824, 0.076, 34)
    for s in (1, -1):
        a = FRONT - s * 0.90
        p.patch(SKIRT, "cloth", a - 0.33, a + 0.33, 0.866, 0.984, 0.012, 3, 2, bulge=0.004)                # bellows gusset
        p.patch(SKIRT, "cloth", a - 0.28, a + 0.28, 0.873, 0.980, 0.022, 4, 3, bulge=0.006)
        p.patch(SKIRT, "cloth", a - 0.35, a + 0.35, 0.953, 1.008, 0.029, 4, 2, bulge=0.002)                # flap
        p.patch(SKIRT, "black", a - 0.060, a + 0.060, 0.932, 0.978, 0.033, 2, 2)                           # Velcro pull tab
    p.patch(SKIRT, "cloth", FRONT - 0.20, FRONT + 0.15, 0.772, 1.030, 0.012, 2, 7, edge=0.12)              # storm flap
    p.patch(SKIRT, "black", FRONT + 0.155, FRONT + 0.185, 0.800, 1.030, 0.006, 2, 4)                       # Velcro edge showing
    p.patch(SKIRT, "letters", BACK - 0.64, BACK + 0.64, 0.876, 0.984, 0.008, 8, 2, uv01=True, edge=0.05)
    parts.append(p)


def coil(a, b, sag, turns, r, per=6):
    """Centre line of a coiled cord hanging from a to b."""
    out = []
    for i in range(turns * per + 1):
        t = i / (turns * per)
        q = Vector(a).lerp(Vector(b), t) + Vector(sag) * math.sin(PI * t)
        k = min(1.0, min(t, 1 - t) * 10)
        ang = TAU * turns * t
        out.append((q.x + r * k * math.cos(ang), q.y + r * k * math.sin(ang) * 0.9, q.z + 0.3 * r * math.sin(ang)))
    return out


def over_shoulder(bvh, x, start=-62.0, stop=100.0, n=12, off=0.004):
    """Strap path over the trapezius found by ray-casting the coat in the plane X = x. Angle 0 = straight up, + = front."""
    c = Vector((x, -0.01, 1.300))
    path = []
    for i in range(n):
        a = math.radians(start + (stop - start) * i / (n - 1))
        d = Vector((0, math.sin(a), math.cos(a)))
        hit = bvh.ray_cast(c + d * 0.6, -d)
        if hit[0]:
            path.append((hit[0] + hit[1] * off, hit[1]))
    # Straps are stretched webbing: bridge the small cloth folds.
    pts = [Vector(p) for p, _ in path]
    for _ in range(2):
        pts = [pts[0]] + [(pts[i - 1] + pts[i] * 2 + pts[i + 1]) / 4 + path[i][1] * 0.001 for i in range(1, len(pts) - 1)] + [pts[-1]]
    return [(q, n_) for q, (_, n_) in zip(pts, path)]


def throat(p, neck_mat, hood_mat):
    """What the neck of Head plugs into: a slimmer core that only shows when the head bows, and over it the Nomex hood bunched
    inside the collar. Lives on the torso so Neck stays a bare joint."""
    neck = [(0, -0.018, 1.450, 0.066, 0.066), (0, -0.015, 1.500, 0.054, 0.057), (0, -0.010, 1.560, 0.047, 0.051), (0, -0.006, 1.590, 0.036, 0.040), (0, -0.005, 1.600, 0.016, 0.018)]
    p.tube(neck_mat, neck, 16, 2, ref=(1, 0, 0), cap=True)
    if hood_mat is None:
        return
    pts, uvs = [], []
    for i in range(23):
        a = TAU * i / 22
        fr = max(0.0, math.sin(a))
        o = Vector((math.cos(a), math.sin(a), 0))
        c = Vector((o.x * 0.064, -0.014 + o.y * (0.069 + 0.006 * fr), 1.553 - 0.026 * fr))
        ring = []
        for k in range(7):
            b = TAU * k / 7
            r = 0.0140 * (1 + 0.15 * math.sin(5 * a + 2 * b) + 0.07 * math.sin(8 * a - b))
            ring.append(c + o * r * math.cos(b) * 0.9 + Vector((0, 0, r * math.sin(b) * 1.5)))
        pts.append(ring)
        uvs.append([(k / 7, i / 22) for k in range(8)])
    p.grid(pts, hood_mat, uvs, True, lambda q: q - (Vector((0, -0.014, 1.553)) + Vector((q.x, q.y + 0.014, 0)).normalized() * 0.066))


def snap_hook(p, s, z):
    """Brass snap hook on a riveted leather-black tab, closed over its dee ring across the storm flap."""
    at = lambda a, o, dz=0.0: s.P(FRONT + a, z + dz, o)
    n = s.N(FRONT - 0.05, z)
    p.box("black", at(-0.155, 0.0155), (0.020, 0.004, 0.020), bevel=0)
    p.lathe("brass", [(0.0036, 0), (0.0030, 0.0022), (0.0, 0.0028)], at(-0.160, 0.0178), n, 7)
    p.tube("brass", [(*at(-0.135, 0.0175), 0.0052, 0.0028), (*at(-0.100, 0.0200), 0.0048, 0.0030), (*at(-0.075, 0.0205), 0.0026, 0.0024)], 6, 1)
    hook = [(-0.075, 0.0205, 0.0), (-0.030, 0.0215, 0.0046), (0.012, 0.0220, 0.0040), (0.026, 0.0220, -0.0006), (0.010, 0.0215, -0.0046), (-0.022, 0.0210, -0.0042)]
    p.tube("brass", [(*at(a, o, dz), 0.0019) for a, o, dz in hook], 5, 1)
    p.tube("steel", [(*at(-0.070, 0.0212, -0.0012), 0.0010), (*at(-0.022, 0.0216, -0.0042), 0.0010)], 4, 1)      # spring gate
    p.ring("brass", at(0.040, 0.0190), n, 0.0085, 0.0019, 10, 4)
    p.box("black", at(0.085, 0.0155), (0.018, 0.004, 0.017), bevel=0)


def build_chest(parts):
    p = Part("Chest", CHEST, "Spine", "torso")
    s = COAT
    p.shell(s, "cloth", 1.024, 1.250, 11, 36, bot="hem", lip=0.003, dense=(1.13, 1.16))
    p.shell(s, "cloth", 1.250, 1.516, 11, 36, dense=(1.42,))
    bare = BVHTree.FromBMesh(p.bm)
    for c in both((0.182, -0.007, 1.384)):
        socket_ball(p, "cloth", c, 0.060)
    p.band(s, 1.250, 0.076, 36)
    p.patch(s, "cloth", FRONT - 0.21, FRONT + 0.16, 1.024, 1.468, 0.013, 2, 12, edge=0.08)                # storm flap
    p.patch(s, "black", FRONT + 0.165, FRONT + 0.200, 1.080, 1.455, 0.006, 2, 8)                          # Velcro edge
    for z in (1.125, 1.205, 1.300, 1.400, 1.445):                                                         # brass hook-and-dee closures
        snap_hook(p, s, z)
    # Shoulder yoke: second layer of shell over the shoulder caps, double stitched
    for a in (0.0, PI):
        p.patch(s, "cloth", a - 0.62, a + 0.62, 1.395, 1.474, 0.0035, 5, 3, edge=0.10)
    # Stand-up throat collar with a lined inside and the throat tab pulled across
    col, uvs = [], []
    for off, zs in ((0.0, (1.488, 1.515, 1.548, 1.576)), (-0.004, (1.583,)), (-0.011, (1.576, 1.540, 1.500))):
        for z in zs:
            row = []
            for j in range(25):
                th = FRONT + 0.16 + (TAU - 0.32) * j / 24
                fr = max(0.0, math.sin(th))
                lean, roll = (z - 1.488) * 0.15, 0.0022 * math.sin(3 * th + 1) * (z - 1.488) / 0.09
                row.append(Vector((math.cos(th) * (0.090 + off + lean + roll + 0.008 * fr), -0.014 + math.sin(th) * (0.087 + off + lean + roll + 0.012 * fr), z - 0.022 * fr)))
            col.append(row)
            uvs.append([(j / 24 * 1.4, (z + (0.1 if off < -0.01 else 0)) / SHEET_M) for j in range(25)])

    def collar_out(c):
        r = Vector((c.x, c.y + 0.014, 0))
        return r if r.length > 0.0905 + (c.z - 1.488) * 0.10 else -r * 0.2

    p.grid(col, "cloth", uvs, False, collar_out)
    tab = []
    for k in range(7):
        th = FRONT + 0.34 - 0.68 * k / 6
        o = Vector((math.cos(th), math.sin(th), 0))
        tab.append((Vector((o.x * 0.101, -0.014 + o.y * 0.106, 1.522)), o))
    p.strap("cloth", tab, 0.036, 0.005)
    p.strap("black", [(q + o * 0.005, o) for q, o in tab[3:]], 0.024, 0.0015)
    throat(p, "nomex", "nomex")                                                                            # no bare skin here: every head brings its own neck
    # SCBA waist belt rides on the coat
    p.band(s, 1.052, 0.044, 36, "black", 0.013)
    b = s.P(FRONT, 1.052, 0.019)
    p.box("steel", b, (0.064, 0.010, 0.046), bevel=0.003)
    p.box("plastic", b + Vector((0, 0.006, 0)), (0.034, 0.010, 0.028), bevel=0.003)
    for a in (0.95, PI - 0.95):
        p.box("plastic", s.P(a, 1.052, 0.017), (0.030, 0.010, 0.050), Matrix.Rotation(a - FRONT, 3, "Z"), 0.003)
    c, nrm = s.P(0.52, 1.012, 0.022), s.N(0.52, 1.052)                                                   # carabiner, right hip
    p.ring("steel", c, nrm, 0.019, 0.0040, 12, 5, 1.75)
    q = s.P(PI - 0.52, 1.040, 0.030)                                                                     # hand light, left hip
    p.lathe("plastic", [(0.0, 0), (0.013, 0.001), (0.013, 0.085), (0.020, 0.100), (0.020, 0.126)], q + Vector((0, 0, -0.090)), (0, 0, 1), 12)
    p.lathe("lens", [(0.0200, 0), (0.0, 0.003)], q + Vector((0, 0, 0.0362)), (0, 0, 1), 12)
    # Left chest: radio pocket, portable, and the coiled lead up to the lapel speaker mic
    a = PI - 0.98
    p.patch(s, "cloth", a - 0.17, a + 0.17, 1.296, 1.405, 0.023, 3, 3, bulge=0.003)
    p.patch(s, "black", a - 0.05, a + 0.05, 1.300, 1.412, 0.027, 2, 3)
    top = s.P(a, 1.414, 0.014)
    rz = Matrix.Rotation(0.55, 3, "Z")
    p.box("plastic", top, (0.050, 0.028, 0.050), rz, 0.004)
    p.box("grille", top + rz @ Vector((0, 0.0142, 0.004)), (0.034, 0.002, 0.026), rz, 0)
    p.lathe("plastic", [(0.0, 0), (0.0065, 0.001), (0.006, 0.060), (0.0045, 0.100), (0.0, 0.103)], top + Vector((-0.014, 0, 0.022)), (-0.10, -0.06, 1), 8)
    p.lathe("orange", [(0.0070, 0), (0.0070, 0.010), (0.0, 0.011)], top + Vector((0.012, 0.004, 0.024)), (0, 0, 1), 10)
    q, n = over_shoulder(bare, -0.104)[7]
    mic = q + n * 0.032
    rot = n.to_track_quat("Y", "Z").to_matrix()
    p.box("plastic", mic, (0.046, 0.026, 0.062), rot, 0.007)
    p.box("grille", mic + rot @ Vector((0, 0.0136, 0.008)), (0.030, 0.0025, 0.030), rot, 0.001)
    p.box("orange", mic + rot @ Vector((0.012, 0.004, 0.033)), (0.010, 0.010, 0.005), rot, 0.001)
    p.box("yellow", mic + rot @ Vector((-0.0235, 0, 0.004)), (0.004, 0.014, 0.024), rot, 0)
    p.box("steel", mic + rot @ Vector((0, -0.0165, 0.010)), (0.018, 0.006, 0.046), rot, 0.0015)                # spring clip on its lapel tab
    p.box("black", mic + rot @ Vector((0, -0.0215, 0.012)), (0.034, 0.005, 0.034), rot, 0.001)
    a0, a1 = mic + rot @ Vector((0.006, 0, -0.033)), top + Vector((0.018, 0.010, 0.020))
    cord = coil(a0, a1, (0.038, 0.030, -0.105), 17, 0.0076, 6)
    p.tube("plastic", [(*q, 0.0021) for q in cord], 4, 1)
    p.capsule("plastic", a0 + Vector((0, 0, 0.004)), a0 - Vector((0, 0, 0.010)), 0.0042, 7)                      # strain reliefs
    p.capsule("plastic", a1 - Vector((0, 0, 0.006)), a1 + Vector((0, 0, 0.008)), 0.0042, 7)
    # Right chest: dee ring with an orange escape-rope carabiner
    q = s.P(1.02, 1.405, 0.008)
    p.box("black", q, (0.026, 0.010, 0.036), Matrix.Rotation(-0.55, 3, "Z"), 0.002)
    parts.append(p)
    return bare


def build_facepiece(p, at, rot):
    """3M Scott AV-3000 HT: panoramic lens, moulded skirt, regulator port, twin voicemitters and net straps.
    Authored facing +Y about its own centre, then hung on the harness and tagged for the shape key."""
    for v in p.bm.verts:
        v[p.stow] += 10
    W, H = 0.066, 0.078

    def face(u, v, off=0.0):
        """u, v in -1..1 across the lens."""
        ax, az = u * 1.18, v * 0.92
        taper = 1 - 0.20 * max(0.0, -v) ** 1.5
        return Vector((math.sin(ax) * (W + off) * 1.06 * taper, 0.005 + math.cos(ax) * math.cos(az) * (0.062 + off), math.sin(az) * (H + off) * 1.16))
    us, vs = np.linspace(-1, 1, 9), np.linspace(-0.62, 1, 6)
    p.grid([[face(u, v) for u in us] for v in vs], "lens", [[((u + 1) / 2, (v + 0.62) / 1.62) for u in us] for v in vs], False, (0, 0, 0))
    rim = [(u, 1.0) for u in us] + [(1.0, v) for v in vs[::-1][1:]] + [(u, -0.62) for u in us[::-1][1:]] + [(-1.0, v) for v in vs[1:-1]]
    loop = [face(u, v, 0.001) for u, v in rim]
    p.tube("plastic", [(*q, 0.0042) for q in loop + loop[:2]], 5, 1, cap=False)
    # Rubber skirt rolling back to the face seal, closed behind by the dark interior
    rings = [[face(u, v if v > -0.6 else v - 0.34, -0.002) + Vector((0, -dy, 0)) + Vector((q.x, 0, q.z)).normalized() * g for (u, v), q in zip(rim, loop)]
             for dy, g in ((0.0, 0.0), (0.016, 0.006), (0.034, 0.008), (0.044, 0.002), (0.040, -0.014))]
    n = len(rim)
    p.grid(rings, "rubber", [[(k / n, i * 0.02) for k in range(n + 1)] for i in range(5)], True, lambda c: Vector((c.x, 0.01, c.z)), cap1=True)
    # Chin cup, quarter-turn regulator port and voicemitters
    p.tube("rubber", [(0, 0.030, -0.030, 0.040, 0.030), (0, 0.050, -0.052, 0.036, 0.027), (0, 0.060, -0.062, 0.028, 0.022)], 10, 1, ref=(1, 0, 0))
    o = Vector((0, 0.064, -0.054))
    d = (0, 1, -0.28)
    p.lathe("plastic", [(0.030, -0.014), (0.031, 0.004), (0.028, 0.012), (0.023, 0.013)], o, d, 16)
    p.lathe("steel", [(0.0235, 0.011), (0.0215, 0.013), (0.0205, 0.004)], o, d, 16)
    p.lathe("liner", [(0.0205, 0.005), (0.0, 0.004)], o, d, 16)
    for s in (-1, 1):
        c = Vector((s * 0.046, 0.040, -0.052))
        p.lathe("plastic", [(0.018, -0.010), (0.018, 0.006), (0.014, 0.008)], c, (s * 0.75, 0.62, -0.1), 12)
        p.lathe("steel", [(0.014, 0.007), (0.0, 0.0085)], c, (s * 0.75, 0.62, -0.1), 12)
        for z, x in ((0.050, 0.060), (-0.030, 0.058)):                       # net straps gathered behind the piece
            p.strap("black", [(Vector((s * x, -0.010, z)), (s, 0, 0)), (Vector((s * (x + 0.006), -0.030, z * 0.9)), (s, -0.3, 0)), (Vector((s * 0.040, -0.052, z * 0.6)), (s * 0.3, -1, 0))], 0.016, 0.003)
    m = Matrix.Translation(at) @ rot.to_4x4()
    for v in p.bm.verts:
        if v[p.stow] >= 10:
            v[p.stow] -= 10
        else:
            v.co = m @ v.co
            v[p.stow] = 1


def stowed(p, fn):
    """Run fn and tag every vertex it adds for the mask_on_face shape key."""
    for v in p.bm.verts:
        v[p.stow] += 10
    fn()
    for v in p.bm.verts:
        v[p.stow] = v[p.stow] - 10 if v[p.stow] >= 10 else 1


def build_scba(parts, coat):
    """3M Scott Air-Pak X3: wire-and-plate back frame, 4500 psi carbon bottle, padded harness, console and PASS alarm."""
    p = Part("SCBA_Pack", PACK, "Chest", "torso", "gear")
    yb, r = -0.270, 0.080
    # Contoured back plate with lumbar pad and two rails
    p.tube("plastic", [(0, -0.172, 1.020, 0.070, 0.008), (0, -0.172, 1.050, 0.098, 0.011), (0, -0.170, 1.120, 0.092, 0.012), (0, -0.176, 1.230, 0.080, 0.012), (0, -0.172, 1.340, 0.094, 0.012), (0, -0.164, 1.420, 0.088, 0.010), (0, -0.160, 1.440, 0.060, 0.007)],
           14, 2, ref=(1, 0, 0), power=3.4)
    p.tube("black", [(0, -0.156, 1.010, 0.095, 0.012), (0, -0.154, 1.050, 0.118, 0.016), (0, -0.154, 1.090, 0.105, 0.012)], 12, 1, ref=(1, 0, 0), power=3)
    for s in (1, -1):
        p.tube("steel", [(s * 0.050, -0.186, 1.020, 0.006), (s * 0.090, -0.188, 1.045, 0.006), (s * 0.098, -0.190, 1.130, 0.006), (s * 0.098, -0.192, 1.330, 0.006), (s * 0.086, -0.188, 1.420, 0.006), (s * 0.050, -0.184, 1.446, 0.006)], 6, 2)
    p.tube("steel", [(-0.050, -0.184, 1.446, 0.006), (0.050, -0.184, 1.446, 0.006)], 7, 1)
    # Cylinder. u = 0.5 must face away from the wearer, so the seam starts on the +Y side
    prof = [(0.022, 0.0), (0.030, 0.002), (0.044, 0.008), (0.060, 0.019), (0.072, 0.036), (0.0785, 0.054), (r, 0.072), (r, 0.400), (0.0775, 0.424), (0.069, 0.445), (0.055, 0.460), (0.034, 0.471), (0.016, 0.475), (0.0, 0.476)]
    p.lathe("bottle", prof, (0, yb, 1.020), (0, 0, 1), 24, ref=(0, 1, 0))
    for z in (1.135, 1.385):                                                  # straps, cradle arms and the cam latch
        p.lathe("black", [(r + 0.0005, -0.017), (r + 0.0045, -0.016), (r + 0.0045, 0.016), (r + 0.0005, 0.017)], (0, yb, z), (0, 0, 1), 24)
        for x in (-1, 1):
            p.tube("plastic", [(x * 0.060, -0.184, z, 0.017, 0.010), (x * 0.078, -0.212, z, 0.017, 0.009), (x * 0.085, -0.250, z, 0.015, 0.005)], 6, 1, power=3)
    lr = Matrix.Rotation(0.75, 3, "Z")
    p.box("steel", (0.058, yb - 0.061, 1.385), (0.044, 0.012, 0.024), lr, 0.003)
    p.box("red", (0.064, yb - 0.064, 1.385), (0.016, 0.014, 0.018), lr, 0.002)
    # Valve, guarded handwheel, gauge and high-pressure line (carried valve-down)
    p.lathe("brass", [(0.021, 0), (0.021, 0.022), (0.016, 0.030), (0.016, 0.040), (0.0, 0.041)], (0, yb, 1.024), (0, 0, -1), 14)
    p.lathe("plastic", [(0.010, 0), (0.010, 0.026), (0.022, 0.028), (0.027, 0.034), (0.027, 0.046), (0.022, 0.052), (0.0, 0.053)], (0.008, yb, 1.000), (1, 0, 0), 14)
    p.lathe("gauge", [(0.016, 0), (0.0, 0.0005)], (-0.034, yb, 1.000), (-1, 0, 0), 14)
    p.lathe("steel", [(0.011, 0), (0.018, 0.008), (0.018, 0.028)], (-0.006, yb, 1.000), (-1, 0, 0), 14)
    p.tube("rubber", [(0.0, yb + 0.018, 0.992, 0.007), (-0.02, yb + 0.060, 0.985, 0.007), (-0.07, -0.205, 1.010, 0.007), (-0.112, -0.185, 1.080, 0.007), (-0.112, -0.182, 1.240, 0.007)], 6, 2)
    p.box("plastic", (0.0, -0.196, 1.040), (0.110, 0.034, 0.046), bevel=0.008)                 # first-stage regulator
    p.box("label", (0.0, -0.198, 1.040), (0.082, 0.033, 0.018), bevel=0)
    # Harness: padded yoke, webbing down the chest and back to the belt
    for s in (1, -1):
        path = over_shoulder(coat, s * 0.108, n=13)
        p.strap("plastic", [(q - n * 0.002, n) for q, n in path[1:9]], 0.066, 0.009)
        p.strap("black", [(q + n * 0.006, n) for q, n in path], 0.050, 0.006)
        p.strap("trim", [(q + n * 0.012, n) for q, n in path[6:10]], 0.026, 0.0015)
        q, n = path[-1]
        p.box("steel", q + n * 0.012, (0.050, 0.008, 0.030), bevel=0.002)
        for a0, a1, za, zt in ((0.98, 0.20, 1.285, 1.170), (0.20, -0.85, 1.170, 1.120)):
            web = []
            for k in range(6):
                t = k / 5
                ang = a0 + (a1 - a0) * t
                th, z = ang if s > 0 else PI - ang, za + (zt - za) * t
                web.append((COAT.P(th, z, 0.006), COAT.N(th, z)))
            p.strap("black", web, 0.026, 0.004)
    chest = [(COAT.P(FRONT + a, 1.350, 0.018), COAT.N(FRONT + a, 1.350)) for a in np.linspace(-0.62, 0.62, 9)]
    p.strap("black", chest, 0.026, 0.004)
    p.box("plastic", COAT.P(FRONT, 1.350, 0.025), (0.052, 0.014, 0.036), bevel=0.004)
    # Right shoulder: lit gauge console facing the wearer, on its armoured line
    q, n = over_shoulder(coat, 0.108)[8]
    g, up = q + n * 0.026, n + Vector((0, 0, 0.5))
    p.lathe("rubber", [(0.0, -0.014), (0.027, -0.012), (0.032, 0.000), (0.031, 0.006), (0.027, 0.008)], g, up, 16)
    p.lathe("gauge", [(0.027, 0.0078), (0.0, 0.0085)], g, up, 16, ref=(0, 0, 1))
    p.box("led", g + Vector((0.0, 0.014, -0.030)), (0.014, 0.008, 0.006), bevel=0.001)
    line = over_shoulder(coat, 0.134, -58, 62, 10, 0.014)
    p.tube("rubber", [(*q2, 0.0065) for q2, _ in line] + [(*g, 0.006)], 5, 1)
    # Left shoulder: low-pressure hose to its quick-disconnect; beyond that it goes wherever the facepiece goes
    line = over_shoulder(coat, -0.142, -58, 70, 9, 0.016)
    p.tube("rubber", [(*q2, 0.0090) for q2, _ in line], 6, 1)
    end = line[-1][0]
    p.capsule("steel", end, end + Vector((0, 0.004, -0.022)), 0.0115, 8)

    def regulator():
        p.tube("rubber", [(*(end + Vector((0, 0.004, -0.024))), 0.0090), (-0.168, 0.155, 1.240, 0.0090), (-0.158, 0.172, 1.150, 0.0090), (-0.120, 0.172, 1.100, 0.0090)], 7, 3)
        p.lathe("plastic", [(0.0, 0), (0.030, 0.002), (0.034, 0.012), (0.034, 0.022), (0.029, 0.033), (0.018, 0.036)], (-0.100, 0.148, 1.090), (0.1, 1, 0.1), 16)
        p.lathe("red", [(0.019, 0.034), (0.017, 0.040), (0.0, 0.042)], (-0.100, 0.148, 1.090), (0.1, 1, 0.1), 16)
        p.box("yellow", (-0.066, 0.168, 1.094), (0.010, 0.014, 0.018), bevel=0.002)
    stowed(p, regulator)
    # Facepiece hanging from the right harness strap, lens out
    hang = COAT.P(1.04, 1.262, 0.016)
    tilt = Matrix.Rotation(-0.48, 3, "Z") @ Matrix.Rotation(-0.16, 3, "X")
    build_facepiece(p, hang + tilt @ Vector((0, 0.008, 0)), tilt)
    stowed(p, lambda: p.strap("black", [(hang + Vector((-0.004, 0.006, 0.120)), (0.4, 0.9, 0)), (hang + Vector((0.0, 0.016, 0.092)), (0.4, 0.9, 0)), (hang + Vector((0.006, 0.052, 0.086)), (0.3, 0.6, 0.8))], 0.020, 0.003))
    # PASS alarm on the frame (LEDs blink through the emission map) and the remote console light bar
    p.box("plastic", (0.100, -0.228, 1.075), (0.048, 0.050, 0.080), bevel=0.008)
    p.box("pass", (0.100, -0.2535, 1.052), (0.034, 0.003, 0.016), bevel=0)
    p.lathe("led", [(0.0115, 0), (0.0105, 0.004), (0.006, 0.007), (0.0, 0.008)], (0.100, -0.2525, 1.088), (0, -1, 0), 12)
    p.lathe("led", [(0.008, 0), (0.007, 0.003), (0.0, 0.005)], (0.1235, -0.232, 1.095), (1, 0, 0), 10)
    parts.append(p)


# --- HEAD: PARAMETRIC SCULPT (shared with build_v17_pfr_crew_heads.py) -------------------------------------------------
#
# One analytic surface, sculpt(f, lon, zc), is the "high poly": about 120 numbers in `f` move bone, flesh and lids. The mesh
# samples it along edge loops that follow lid margins, lips and nostrils; the 2048 px maps sample it once per texel, and the
# difference between both goes into the normal map. Coordinates are relative to HC. zc is the canonical height a texel or a
# mesh row belongs to (true height, except below the jaw line, where it runs on under the chin and down the neck).

HC = Vector((0, 0.008, 1.686))      # head centre; chin at -0.112, crown at +0.122
TOP, V0, V1, U_DENSE = 0.122, -0.196, 0.126, 0.70
EYE_R, EYE_Y, EYE_Z = 0.0128, 0.0690, 0.0045
FACE_PX = 2048


def ss(a, b, x):
    t = np.clip((x - a) / (b - a), 0.0, 1.0)
    return t * t * (3 - 2 * t)


def bell(x, c, s):
    return np.exp(-((x - c) / s) ** 2)


def smax(a, b, k):
    """Smooth maximum that leaves max(0, 0) = 0."""
    return 0.5 * (a + b + np.sqrt((a - b) ** 2 + k * k) - k)


def curve(*pts):
    """Vectorised cubic Hermite through (x, y) points."""
    x, y = np.array(pts, float).T
    m = np.gradient(y, x)

    def f(t):
        t = np.clip(t, x[0], x[-1])
        i = np.clip(np.searchsorted(x, t, side="right") - 1, 0, len(x) - 2)
        h = x[i + 1] - x[i]
        s = (t - x[i]) / h
        return y[i] * (1 + 2 * s) * (1 - s) ** 2 + m[i] * h * s * (1 - s) ** 2 + y[i + 1] * s * s * (3 - 2 * s) + m[i + 1] * h * s * s * (s - 1)
    return f


WIDTH = curve((-0.196, 0.0530), (-0.172, 0.0510), (-0.148, 0.0492), (-0.132, 0.0486), (-0.122, 0.0486), (-0.111, 0.0515), (-0.100, 0.0556), (-0.085, 0.0596),
              (-0.065, 0.0638), (-0.040, 0.0676), (-0.015, 0.0703), (0.005, 0.0714), (0.030, 0.0730), (0.048, 0.0748), (0.060, 0.0750))
FRONT_Y = curve((-0.196, 0.0360), (-0.172, 0.0385), (-0.148, 0.0425), (-0.135, 0.0490), (-0.126, 0.0610), (-0.118, 0.0755), (-0.111, 0.0838), (-0.103, 0.0880),
                (-0.093, 0.0885), (-0.084, 0.0872), (-0.075, 0.0880), (-0.064, 0.0895), (-0.054, 0.0893), (-0.044, 0.0885), (-0.030, 0.0878), (-0.010, 0.0876),
                (0.005, 0.0884), (0.018, 0.0926), (0.030, 0.0958), (0.045, 0.0970), (0.056, 0.0966), (0.062, 0.0966))
BACK_Y = curve((-0.196, 0.0840), (-0.172, 0.0770), (-0.148, 0.0722), (-0.120, 0.0712), (-0.090, 0.0738), (-0.060, 0.0812), (-0.030, 0.0905), (0.000, 0.0970), (0.030, 0.1000), (0.048, 0.0992), (0.060, 0.0990))
HEIGHT = curve((-0.196, -0.188), (-0.172, -0.162), (-0.148, -0.1315), (-0.135, -0.1195), (-0.126, -0.1168), (-0.118, -0.1145), (-0.111, -0.1095), (-0.103, -0.1025), (-0.093, -0.0930), (-0.084, -0.0840), (-0.074, -0.0740))
NOSE_H = curve((-0.0535, 0.0), (-0.0480, 0.0002), (-0.0455, 0.0022), (-0.0432, 0.0098), (-0.0410, 0.0170), (-0.0385, 0.0212), (-0.0350, 0.0226), (-0.0310, 0.0214),
               (-0.0250, 0.0180), (-0.0150, 0.0127), (-0.0050, 0.0080), (0.0030, 0.0050), (0.0090, 0.0034), (0.0160, 0.0016), (0.0240, 0.0))
NOSE_W = curve((-0.0535, 0.0078), (-0.0455, 0.0068), (-0.0410, 0.0082), (-0.0350, 0.0096), (-0.0290, 0.0092), (-0.0220, 0.0082), (-0.0120, 0.0078), (0.0, 0.0074), (0.0100, 0.0088), (0.0240, 0.0110))
SCM = curve((-0.196, 0.38), (-0.172, 0.62), (-0.150, 1.00), (-0.130, 1.45), (-0.112, 1.80), (-0.095, 2.00))

HEAD_DEFAULTS = dict(
    # skull and jaw (scales around 1, or metres)
    wide=1.0, deep=1.0, skull_w=1.0, cheek_w=1.0, jaw_w=1.0, jaw_sq=0.25, chin_fwd=0.0, chin_len=0.0, chin=1.0, chin_w=1.0, cleft=0.0, neck_w=1.0, scm=1.0, adam=1.0,
    brow=1.0, glabella=1.0, slope=0.0, temple=1.0, orbit=1.0, cheek=1.0, hollow=1.0, jowl=0.0, fold=0.6, bags=0.4, lean=1.0,
    # nose
    nose_h=1.0, nose_w=1.0, nose_len=0.0, bridge_w=1.0, bridge_h=1.0, tip_w=1.0, hump=0.0, tip=1.0, tip_up=0.0,
    # mouth
    mouth_w=0.0242, mouth_z=-0.0680, lip_up=1.0, lip_lo=1.0, lip_h=1.0, bow=1.0, smile=0.0, muzzle=1.0,
    # eyes
    ex=0.0315, eye_open=1.0, eye_tilt=0.0016, crease=0.0036, crease_d=1.0, hood=1.0, epi=0.0, asym=1.0,
    # ears: size, how far they stand off
    ear=0.95, ear_out=1.0,
    # paint
    skin=(201, 155, 131), red=(0.99, 0.78, 0.74), red_k=0.7, lip=(166, 102, 92), age=0.25, freckles=0, moles=3, pores=1.0, oil=1.0, stubble=0.35, stubble_rgb=(78, 60, 52), blotch=1.0,
    brow_rgb=(58, 41, 31), brow_z=0.0222, brow_arch=0.0042, brow_t=1.0, brow_n=1.0, brow_x0=0.0110, brow_x1=0.0530, brow_mesh=0.0, lash=0.0011, liner=0.55,
    iris=((96, 118, 116), (44, 62, 68)), iris_ring=(16, 21, 26), iris_core=(122, 102, 66), sclera=(226, 219, 211), veins=1.0,
    hair_rgb=((44, 31, 23), (88, 64, 46)), grey=0.0, scalp=0.92, hairline=None, feather=1.0, fade=0.0, seed=7, tag="head")


def head_spec(**kw):
    bad = set(kw) - set(HEAD_DEFAULTS)
    if bad:
        raise KeyError(f"unknown head parameters {sorted(bad)}")
    return SimpleNamespace(**{**HEAD_DEFAULTS, **kw})


def u_of(lon):
    """Longitude -> texture u: the face gets 1.7x the texels of an even unwrap, the nape 0.3x."""
    return 0.5 + 0.5 * (lon / PI + U_DENSE * np.sin(lon) / PI)


_LON = np.linspace(-PI, PI, 8001)


def lon_of(u):
    return np.interp(u, u_of(_LON), _LON)


def v_of(zc):
    return (zc - V0) / (V1 - V0)


def lid_lines(f, ax):
    """Upper margin, lower margin and position 0..1 from inner to outer canthus."""
    a, b = f.ex - 0.0138, f.ex + 0.0130
    s = (ax - a) / (b - a)
    t = np.clip(s, 0, 1)
    mid = EYE_Z - 0.0013 + f.eye_tilt * t
    up = mid + 0.0056 * f.eye_open * np.maximum(np.sin(PI * t ** 0.86), 1e-9) ** 0.72
    lo = mid - 0.0042 * f.eye_open ** 0.5 * np.maximum(np.sin(PI * t ** 1.18), 1e-9) ** 0.80
    return up, lo, s


def lip_lines(f, x):
    """Upper border, lower border, parting line and fullness 1..0 from the middle to the corners."""
    ax = np.abs(x)
    q = np.clip(ax / f.mouth_w, 0, 1)
    env = np.sqrt(np.maximum(1 - q ** 2.4, 0))
    zm = f.mouth_z + f.smile * q ** 2 + 0.0006 * f.asym * x / f.mouth_w
    part = zm - 0.0009 * bell(ax, 0, 0.0045) + 0.0006 * bell(ax, 0.0110, 0.0055)
    up = zm + env ** 0.9 * (0.0068 * f.lip_h + f.bow * (0.0012 * bell(ax, 0.0058, 0.0032) - 0.0008 * bell(ax, 0, 0.0026)) - 0.0012 * q)
    lo = zm - env ** 0.75 * (0.0090 * f.lip_h - 0.0012 * q)
    return up, lo, part, env


def seg(px, pz, a, b):
    """Distance to the segment a-b, signed by side, and the position along it."""
    dx, dz = b[0] - a[0], b[1] - a[1]
    L = math.hypot(dx, dz)
    t = ((px - a[0]) * dx + (pz - a[1]) * dz) / L ** 2
    d = ((px - a[0]) * dz - (pz - a[1]) * dx) / L
    return d, t


def sculpt(f, lon, zc):
    """Surface point (..., 3) relative to HC."""
    lon, zc = np.broadcast_arrays(np.asarray(lon, float), np.asarray(zc, float))
    al, s, c = np.abs(lon), np.sin(lon), np.cos(lon)
    neck = ss(-0.114, -0.136, zc)
    W = WIDTH(zc) * f.wide * (1 + (f.cheek_w - 1) * bell(zc, -0.012, 0.028) + (f.jaw_w - 1) * bell(zc, -0.092, 0.036) * (1 - neck) + (f.skull_w - 1) * ss(0, 0.05, zc) + (f.neck_w - 1) * neck)
    F = FRONT_Y(zc) * (1 + (f.deep - 1) * (1 - neck)) * (1 + (f.neck_w - 1) * neck) + f.chin_fwd * bell(zc, -0.101, 0.015) - f.slope * np.clip(zc - 0.028, 0, 1)
    B = BACK_Y(zc) * (1 + (f.deep - 1) * (1 - neck)) * (1 + 0.5 * (f.neck_w - 1) * neck)
    dome = (1 - np.clip((zc - 0.042) / (TOP - 0.042), 0, 1) ** 2.25) ** (1 / 2.05)
    n = 2.0 + 0.26 * ss(0.016, 0.050, zc) + f.jaw_sq * bell(zc, -0.101, 0.020)
    x = np.sign(s) * np.abs(s) ** (2 / n) * W * dome
    y = np.where(c > 0, np.abs(c) ** (2 / n) * F, -np.abs(c) ** (2 / 2.15) * B) * dome
    lift = 0.0350 * ss(0.38, 1.42, al) * ss(2.45, 1.45, al) * ss(-0.030, -0.108, zc) * (1 - ss(-0.122, -0.172, zc))
    nape = ss(0.95, 2.00, al)                                       # no shelf behind the jaw
    z = np.where(zc < -0.074, HEIGHT(zc) * (1 - nape) + (-0.074 + (zc + 0.074) * 0.9344) * nape, zc) + lift - f.chin_len * ss(-0.072, -0.100, zc) * (1 - ss(-0.120, -0.165, zc))
    ax = np.abs(x)
    G = lambda cx, cz, sx, sz: np.exp(-((ax - cx) / sx) ** 2 - ((zc - cz) / sz) ** 2)
    dy, dr = np.zeros_like(x), np.zeros_like(x)
    # Brow ridge, glabella, orbit
    zb = 0.0205 + 0.0040 * np.sin(PI * np.clip((ax - 0.008) / 0.050, 0, 1))
    dy += f.brow * 0.0046 * bell(zc, zb, 0.0078) * ss(0.003, 0.013, ax) * ss(0.064, 0.046, ax) + f.glabella * 0.0024 * G(0, 0.0235, 0.011, 0.0085)
    dy -= f.orbit * (0.0098 * G(0.0310, 0.0035, 0.0165, 0.0120) + 0.0060 * G(0.0165, 0.0040, 0.0056, 0.0100))
    # Cheekbone, hollow, jowl, temple, tear trough
    dr += f.cheek * 0.0046 * G(0.0500, -0.0150, 0.0130, 0.0105) - f.hollow * 0.0036 * G(0.0450, -0.0490, 0.0135, 0.0170) + f.jowl * 0.0034 * G(0.0400, -0.0820, 0.0120, 0.0120)
    dr -= f.temple * 0.0026 * bell(al, 1.08, 0.22) * bell(zc, 0.034, 0.018)
    dy += f.cheek * 0.0030 * G(0.0340, -0.0230, 0.0135, 0.0120)
    d, t = seg(ax, zc, (0.0190, -0.0035), (0.0370, -0.0140))
    dy -= f.bags * 0.0016 * bell(d, 0, 0.0026) * ss(-0.15, 0.15, t) * ss(1.25, 0.6, t)
    dy += f.bags * 0.0013 * bell(d, -0.0045, 0.0030) * ss(-0.1, 0.2, t) * ss(1.3, 0.8, t)
    # Nose
    zn = np.where(zc < 0.005, 0.005 + (zc - 0.005) / (1 + f.nose_len), zc)
    upper = ss(-0.030, -0.012, zn)
    h = NOSE_H(zn - f.tip_up * bell(zn, -0.036, 0.010) + 0.0015 * bell(ax, 0, 0.0052) * ss(-0.030, -0.040, zn)) * (f.nose_h * (1 - upper) + f.nose_h * f.bridge_h * upper) + f.hump * 0.0022 * bell(zn, -0.0110, 0.0065)
    w = NOSE_W(zn) * (f.tip_w * (1 - upper) + f.bridge_w * upper)
    xa = 0.0116 * f.nose_w
    q = ((ax - xa) / 0.0058) ** 2 + ((zn + 0.0392 - 0.35 * (ax - xa)) / 0.0062) ** 2
    ala = 0.0092 * f.nose_h ** 0.5 * (np.clip(1 - q, 0, 1) + 1e-6) ** 0.62
    dy += smax(h * np.exp(-(ax / w) ** 2.2), ala, 0.0022)
    dy -= 0.0008 * bell(np.sqrt(q + 1e-9), 1.12, 0.20) * ss(xa - 0.001, xa + 0.0045, ax) * ss(-0.047, -0.042, zn)                 # alar crease
    dy -= 0.0085 * np.exp(-((ax - 0.0064 * f.nose_w) / (0.0031 * f.nose_w)) ** 2 - ((zn + 0.0434) / 0.0018) ** 2)      # nostrils
    dy += 0.0012 * G(0, -0.0455, 0.0028, 0.0030) + f.tip * 0.0016 * np.exp(-(ax / (0.0062 * f.tip_w)) ** 2 - ((zn + 0.0350) / 0.0055) ** 2)
    # Nasolabial fold, philtrum, muzzle
    d, t = seg(ax, zc, (0.0175, -0.0345), (f.mouth_w + 0.0062, -0.0665))
    k = ss(-0.10, 0.12, t) * ss(1.25, 0.75, t)
    dy -= f.fold * 0.0017 * bell(d, 0, 0.0020) * k
    dr += f.fold * 0.0016 * bell(d, 0.0055, 0.0042) * k
    dy += f.muzzle * 0.0042 * G(0, -0.0620, 0.0250, 0.0170)
    dy -= 0.0013 * G(0, -0.0530, 0.0028, 0.0058) - 0.0008 * (bell(ax, 0.0052, 0.0018) * bell(zc, -0.0540, 0.0055))
    # Lips
    up, lo, part, env = lip_lines(f, x)
    tu, tl = np.clip((zc - part) / np.maximum(up - part, 1e-4), 0, 1.6), np.clip((part - zc) / np.maximum(part - lo, 1e-4), 0, 1.6)
    dy += env * (0.0036 * f.lip_up * np.exp(-((tu - 0.36) / 0.42) ** 2) * (zc >= part) + 0.0044 * f.lip_lo * np.exp(-((tl - 0.46) / 0.42) ** 2) * (zc < part)) * (ax < f.mouth_w)
    seal = np.exp(-(0.36 / 0.42) ** 2) * 0.0036 * f.lip_up - np.exp(-(0.46 / 0.42) ** 2) * 0.0044 * f.lip_lo
    dy -= env * (seal * (zc >= part) * np.exp(-(tu / 0.10) ** 2) + 0.0036 * bell(zc, part, 0.0009)) * (ax < f.mouth_w)
    dy -= 0.0020 * G(f.mouth_w + 0.0012, f.mouth_z + f.smile, 0.0034, 0.0036)
    # Mentolabial sulcus and chin
    dy -= 0.0026 * G(0, -0.0840, 0.0150 * f.chin_w, 0.0042)
    dy += f.chin * 0.0048 * np.exp(-(ax / (0.0150 * f.chin_w)) ** 2.6 - ((zc + 0.0985) / 0.0098) ** 2) - f.cleft * 0.0016 * G(0, -0.0990, 0.0018, 0.0070)
    # Neck: sternocleidomastoid, larynx, the hollows beside it
    dr += f.scm * 0.0042 * bell(al, SCM(zc), 0.19) * ss(-0.116, -0.140, zc) - 0.0022 * bell(al, SCM(zc) - 0.36, 0.17) * ss(-0.130, -0.150, zc)
    dy += f.adam * 0.0050 * np.exp(-(ax / 0.0085) ** 2 - ((zc + 0.1490) / np.where(zc > -0.149, 0.0060, 0.0110)) ** 2)
    m = ss(0.02, 0.24, c)
    x, y = x + s * dr + 0.0006 * f.asym * bell(zc, -0.032, 0.014) * bell(ax, 0, 0.016) * m, y + c * dr + dy * m
    # Lids drape over the eyeball; the slit between their margins drops back to it
    up, lo, t = lid_lines(f, ax)
    dx2 = (ax - f.ex) ** 2 + (zc - EYE_Z) ** 2
    ball = lambda R: EYE_Y + np.where(dx2 < R * R, np.sqrt(np.maximum(R * R - dx2, 0)), -(np.sqrt(dx2) - R) * 3)
    near = ss(0.02, 0.16, bell(ax, f.ex, 0.022) * bell(zc, EYE_Z, 0.019)) * (c > 0)
    lid = smax(y, ball(EYE_R + 0.0017) + 0.0008 * np.exp(-dx2 / 0.0062 ** 2), 0.0024)                 # room for the cornea
    y = y + (lid - y) * near
    along = ss(0.02, 0.22, t) * ss(1.18, 0.92, t)
    cz = up + f.crease * (0.55 + 0.45 * np.sin(PI * np.clip(t, 0, 1)))
    dy = -f.crease_d * 0.0015 * bell(zc, cz, 0.0008) * along + f.hood * 0.0013 * bell(zc, cz + 0.0022, 0.0017) * ss(0.0, 0.3, t) * ss(1.35, 0.9, t)
    dy += f.epi * 0.0026 * G(f.ex - 0.0150, EYE_Z + 0.0005, 0.0030, 0.0052)
    dy += 0.0005 * bell(zc, lo - 0.0012, 0.0010) * along - 0.0005 * bell(zc, lo - 0.0052, 0.0012) * along
    y = y + np.where(c > 0, dy, 0)
    a = ss(-0.00012, 0.00022, np.minimum(up - zc, zc - lo)) * (t > 0) * (t < 1) * (c > 0)
    y = y * (1 - a) + np.maximum(ball(EYE_R - 0.0010), y - 0.0042) * a
    return np.stack([x, y, z], -1)


def lon_at(f, x, zc):
    """Longitude of the surface point with lateral position x at height zc (face side)."""
    L = np.linspace(-1.50, 1.50, 1201)
    zc = np.asarray(zc, float)
    lut = {float(q): sculpt(f, L, float(q))[:, 0] for q in np.unique(np.round(zc, 4))}
    return np.array([np.interp(a, lut[float(q)], L) for a, q in np.broadcast(np.asarray(x, float), np.round(zc, 4))])


# Columns of the face mesh as lateral positions at eye level, then plain longitudes round the back
def face_columns(f):
    i, o = f.ex - 0.0138, f.ex + 0.0130
    eye = [i + (o - i) * t for t in (0.0, 0.16, 0.34, 0.50, 0.66, 0.84, 1.0)]
    half = [0.0044, 0.0088, 0.0134] + eye + [o + 0.0055, o + 0.0120, o + 0.0180, o + 0.0230]
    w = float(WIDTH(np.array(0.0045))) * f.wide * (1 + (f.cheek_w - 1) * 0.7)
    fr = [math.asin(min(q / w, 0.985)) for q in half]
    bk = [math.radians(a) for a in (88, 104, 122, 142, 162)]
    return [-PI] + [-a for a in reversed(bk)] + [-a for a in reversed(fr)] + [0.0] + fr + bk


def brow_foot(f):
    """Lower edge of the eyebrow over the pupil."""
    return float(brow_line(f, (f.ex - f.brow_x0) / (f.brow_x1 - f.brow_x0))) - 0.0043 * f.brow_t


def face_rows(f, lon):
    """[(key, zc)] for one column. Equal keys in neighbouring columns are joined by an edge loop."""
    al = abs(lon)
    at = lambda z: abs(float(sculpt(f, lon, z)[0]))
    if al > 1.62:
        return [(0, -0.184), (2, -0.152), (5, -0.119), (9, -0.088), (19, -0.055), (27, -0.022), (31, 0.006), (36, 0.030), (39, 0.0660)]
    ex, mx_ = at(EYE_Z), at(f.mouth_z)
    side_x = f.ex + 0.0145
    side = ex > side_x
    rows = [(0, -0.184), (1, -0.172), (2, -0.152), (3, -0.137), (4, -0.1265), (5, -0.1185), (6, -0.1115), (7, -0.1035), (8, -0.0945)]
    if side:
        rows = [(0, -0.184), (2, -0.152), (4, -0.1265), (5, -0.1185), (6, -0.1110), (8, -0.0980), (11, -0.0810), (15, -0.0660), (19, -0.0520), (21, -0.0390), (24, -0.0270), (27, -0.0170), (29, -0.0080),
                (31, 0.0020), (34, 0.0110), (36, 0.0210), (37, 0.0330), (38, 0.0480), (39, 0.0700)]
        return rows
    if mx_ < f.mouth_w * 0.985:
        up, lo, part, _ = (float(q) for q in lip_lines(f, math.copysign(mx_, lon)))
        rows += [(9, lo - 0.0062), (10, lo - 0.0018), (11, lo + 0.0004), (12, 0.5 * (lo + part)), (13, part - 0.0010), (14, part), (15, part + 0.0010), (16, 0.55 * up + 0.45 * part), (17, up), (18, up + 0.0020)]
    else:
        rows += [(9, -0.0860), (12, -0.0770), (14, f.mouth_z), (17, -0.0600)]
    nose = lambda z: 0.005 + (z - 0.005) * (1 + f.nose_len)
    if ex < 0.0150:
        rows += [(19, 0.5 * (rows[-1][1] + nose(-0.0478)))] + [(20 + i, nose(z)) for i, z in enumerate((-0.0474, -0.0448, -0.0424, -0.0400, -0.0360, -0.0310, -0.0230, -0.0135, -0.0050))] + [(31, 0.0035), (34, 0.0115), (35, 0.0175)]
    else:
        rows += [(19, -0.0510)] + ([(21, nose(-0.0445)), (23, nose(-0.0395)), (25, nose(-0.0330))] if ex < 0.0240 else [(22, -0.0410), (25, -0.0310)]) + [(26, -0.0215), (27, -0.0130), (28, -0.0068)]
        up, lo, s = (float(q) for q in lid_lines(f, ex))
        if 0.01 < s < 0.99:
            cz = up + f.crease * (0.55 + 0.45 * math.sin(PI * s))
            rows += [(29, lo - 0.0028), (30, lo - 0.0003), (31, lo + 0.0005), (32, up - 0.0005), (33, up + 0.0003), (34, cz), (34.5, cz + 0.0015), (35, max(cz + 0.0031, min(0.0175, brow_foot(f) - 0.0009)))]
        else:
            rows += [(29, 0.5 * (up + lo) - 0.0025), (31, 0.5 * (up + lo)), (34, 0.5 * (up + lo) + 0.0042), (35, 0.0160)]
    rows += [(36, 0.0240 if 0.0160 < ex < side_x else 0.0225), (37, 0.0335), (38, 0.0480), (39, 0.0700)]
    keep = rows[:1]                                                 # where lips or lids run out, their rows merge
    for r in rows[1:]:
        if r[1] - keep[-1][1] > 0.00045:
            keep.append(r)
    return keep


def face_mesh(f):
    """(verts, faces, corner uvs) of face, skull and neck. Columns carry as many rows as they need and are zipped together."""
    lons = face_columns(f)
    cols, P, UV = [], [], []
    for lo in lons:
        r = face_rows(f, lo)
        cols.append([(k, len(P) + i) for i, (k, _) in enumerate(r)])
        zc = np.array([q for _, q in r])
        pts = sculpt(f, np.full(len(r), lo), zc)
        P += list(pts)
        UV += [(float(u_of(lo)), float(q)) for q in v_of(zc)]
    faces, fuv = [], []

    def tri(*idx, wrap=()):
        faces.append(idx)
        fuv.append([(1.0 if k in wrap else UV[i][0], UV[i][1]) for k, i in enumerate(idx)])
    N = len(cols)
    pole = len(P)
    P.append(np.array((0.0, 0.0, TOP)))
    for j in range(N):
        A, B, w = cols[j], cols[(j + 1) % N], j == N - 1
        i = k = 0
        while i < len(A) - 1 or k < len(B) - 1:
            a1 = A[i + 1][0] if i < len(A) - 1 else 1e9
            b1 = B[k + 1][0] if k < len(B) - 1 else 1e9
            if a1 == b1:
                p, q, r, s = A[i][1], A[i + 1][1], B[k + 1][1], B[k][1]
                if np.linalg.norm(P[p] - P[r]) <= np.linalg.norm(P[q] - P[s]):
                    tri(p, q, r, wrap=(2,) if w else ())
                    tri(p, r, s, wrap=(1, 2) if w else ())
                else:
                    tri(p, q, s, wrap=(2,) if w else ())
                    tri(q, r, s, wrap=(1, 2) if w else ())
                i, k = i + 1, k + 1
            elif a1 < b1:
                tri(A[i][1], A[i + 1][1], B[k][1], wrap=(2,) if w else ())
                i += 1
            else:
                tri(A[i][1], B[k + 1][1], B[k][1], wrap=(1, 2) if w else ())
                k += 1
        a, b = A[-1][1], B[-1][1]
        faces.append((a, pole, b))
        ub = 1.0 if w else UV[b][0]
        fuv.append([UV[a], (0.5 * (UV[a][0] + ub), float(v_of(TOP))), (ub, UV[b][1])])
    return np.array(P), np.array(faces), np.array(fuv)


# --- Ears: a height field over the ear's own plane, unwrapped into the part of the face map that is always under hair

EAR_UV = (0.006, 0.116, 0.790, 0.990)          # u0, u1, v0, v1
EAR_Y, EAR_Z = (-0.0225, 0.0225), (-0.0365, 0.0375)


def ear_rim(a):
    """Outline radius at angle a (0 = front, 90 deg = up)."""
    c, s = np.cos(a), np.sin(a)
    ry = np.where(s < 0, 0.0172 * (1 - 0.20 * s * s), 0.0172 * (1 + 0.10 * s))
    rz = np.where(s > 0, 0.0315, 0.0290)
    return (np.abs(c / ry) ** 2.15 + np.abs(s / rz) ** 2.15) ** (-1 / 2.15)


def ear_surface(f, yl, zl):
    """(..., 3) relative to HC for the right ear; yl forward, zl up in the ear's plane."""
    a = np.arctan2(zl, yl)
    q = np.hypot(yl, zl) / ear_rim(a)
    d = np.degrees(a) % 360
    arc = lambda a0, a1, e=22: ss(a0 - e, a0 + e, d) * ss(a1 + e, a1 - e, d)
    lobe = bell(d, 270, 42)
    h = 0.0046 * bell(q, 0.91, 0.085) * arc(18, 236) + 0.0026 * bell(q, 0.84, 0.16) * lobe                       # helix, lobe
    h -= 0.0022 * bell(q, 0.755, 0.065) * arc(50, 215)                                                           # scapha
    h += 0.0036 * bell(q, 0.60, 0.080) * arc(74, 262) + 0.0022 * bell(q, 0.58, 0.09) * bell(d, 118, 15)            # antihelix and its upper crus
    cy, cz = (yl - 0.0025) / 0.0085, (zl + 0.0035) / 0.0120
    h -= 0.0078 * np.exp(-(cy * cy + cz * cz) ** 1.3)                                                            # concha
    h += 0.0018 * bell(zl, 0.0022 + 0.3 * (yl - 0.004), 0.0017) * ss(-0.006, 0.004, yl) * ss(0.016, 0.009, yl)    # root of the helix
    h += 0.0036 * np.exp(-((yl - 0.0108) / 0.0036) ** 2 - ((zl + 0.0062) / 0.0052) ** 2)                        # tragus
    h += 0.0026 * np.exp(-((yl - 0.0012) / 0.0045) ** 2 - ((zl + 0.0178) / 0.0030) ** 2)                        # antitragus
    h -= 0.0024 * bell(zl, -0.0245, 0.0020) * bell(yl, 0.006, 0.005)
    h *= ss(1.10, 0.96, q)
    out = (0.0072 + 0.0100 * f.ear_out * ss(0.014, -0.020, yl) + 0.0016 * ss(0.01, 0.03, zl) + h) * f.ear
    # the whole ear leans back by 0.2 rad
    y = (yl * math.cos(0.20) - zl * math.sin(0.20)) * f.ear
    z = (zl * math.cos(0.20) + yl * math.sin(0.20)) * f.ear
    root = sculpt(f, math.radians(97), 0.0)
    return np.stack([root[0] - 0.0015 + out, -0.0100 + y, -0.0050 + z], -1)


def ear_mesh(f):
    """Right ear. Rings from the hidden root over the rim into the concha."""
    n = 16
    a = np.linspace(0, TAU, n, endpoint=False) + 0.10
    R = ear_rim(a)
    P, uv = [], []
    for q, back in ((0.80, 0.0120), (1.03, 0.0040), (1.00, 0.0), (0.88, 0.0), (0.74, 0.0), (0.58, 0.0), (0.36, 0.0)):
        yl, zl = np.cos(a) * R * q, np.sin(a) * R * q
        p = ear_surface(f, np.cos(a) * R * min(q, 1.0) if back else yl, np.sin(a) * R * min(q, 1.0) if back else zl)
        if back:                                                          # behind the rim: straight back to the skull
            edge = ear_surface(f, np.cos(a) * R, np.sin(a) * R)
            base = float(sculpt(f, math.radians(97), 0.0)[0])
            p = edge.copy()
            p[:, 0] = np.maximum(edge[:, 0] - 0.0038, base - 0.004) if q > 1 else base - 0.0065
            p[:, 1:] = edge[:, 1:] * 1.0 + (np.array((-0.0100, -0.0050)) - edge[:, 1:]) * (0.02 if q > 1 else 0.20)
            k = 1.07 if q > 1 else 1.15
            yl, zl = np.cos(a) * R * k, np.sin(a) * R * k
        P.append(p)
        uv.append(np.stack([yl, zl], -1))
    P.append(ear_surface(f, np.array([0.0025]), np.array([-0.0035])))
    uv.append(np.array([[0.0025, -0.0035]]))
    faces = []
    for i in range(6):
        for j in range(n):
            j1 = (j + 1) % n
            A, B, C, D = i * n + j, i * n + j1, (i + 1) * n + j1, (i + 1) * n + j
            faces += [(A, B, C), (A, C, D)]
    faces += [(6 * n + j, 6 * n + (j + 1) % n, 7 * n) for j in range(n)]
    P, uv, faces = np.concatenate(P), np.concatenate(uv), np.array(faces)
    u0, u1, v0, v1 = EAR_UV
    uv = np.stack([u0 + (uv[:, 0] - EAR_Y[0]) / (EAR_Y[1] - EAR_Y[0]) * (u1 - u0), v0 + (uv[:, 1] - EAR_Z[0]) / (EAR_Z[1] - EAR_Z[0]) * (v1 - v0)], -1)
    nrm = np.cross(P[faces[:, 1]] - P[faces[:, 0]], P[faces[:, 2]] - P[faces[:, 0]])
    if nrm[2 * n * 2:, 0].sum() < 0:                                        # front of the ear looks outward (+X)
        faces = faces[:, ::-1]
    return P, faces, uv[faces]


# --- Normal baking

def vertex_frames(P, faces, fuv):
    """Corner normals (angle weighted, as Blender does) and corner tangents (averaged per vertex and UV, as MikkTSpace does)."""
    tri = P[faces]
    e1, e2 = tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]
    fn = np.cross(e1, e2)
    fn /= np.maximum(np.linalg.norm(fn, axis=1, keepdims=True), 1e-20)
    d1, d2 = fuv[:, 1] - fuv[:, 0], fuv[:, 2] - fuv[:, 0]
    det = d1[:, 0] * d2[:, 1] - d1[:, 1] * d2[:, 0]
    sign = np.where(det < 0, -1.0, 1.0)
    ft = (e1 * d2[:, 1:2] - e2 * d1[:, 1:2]) * sign[:, None]
    ft /= np.maximum(np.linalg.norm(ft, axis=1, keepdims=True), 1e-20)
    ang = np.empty((len(faces), 3))
    for k in range(3):
        a, b = tri[:, (k + 1) % 3] - tri[:, k], tri[:, (k + 2) % 3] - tri[:, k]
        ang[:, k] = np.arccos(np.clip((a * b).sum(1) / np.maximum(np.linalg.norm(a, axis=1) * np.linalg.norm(b, axis=1), 1e-20), -1, 1))
    N = np.zeros_like(P)
    for k in range(3):
        np.add.at(N, faces[:, k], fn * ang[:, k:k + 1])
    N /= np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-20)
    key = np.concatenate([faces.reshape(-1, 1), np.round(fuv.reshape(-1, 2) * 1e6).astype(np.int64)], 1)
    _, inv = np.unique(key, axis=0, return_inverse=True)
    inv = inv.reshape(-1, 3)
    T = np.zeros((inv.max() + 1, 3))
    for k in range(3):
        n = N[faces[:, k]]
        t = ft - n * (ft * n).sum(1, keepdims=True)
        t /= np.maximum(np.linalg.norm(t, axis=1, keepdims=True), 1e-20)
        np.add.at(T, inv[:, k], t * ang[:, k:k + 1])
    T /= np.maximum(np.linalg.norm(T, axis=1, keepdims=True), 1e-20)
    return N[faces], T[inv], sign


def bake_tangent(high, size, meshes):
    """Express the object-space normals `high` in the tangent frames of the low-poly meshes laid out in the same map."""
    out = np.zeros((size, size, 3), np.float32)
    out[..., 2] = 1
    for P, faces, fuv in meshes:
        cn, ct, sign = vertex_frames(P, faces, fuv)
        px = np.stack([fuv[..., 0] * size - 0.5, (1 - fuv[..., 1]) * size - 0.5], -1)
        for i in range(len(faces)):
            p = px[i]
            x0, y0 = np.maximum(np.floor(p.min(0)).astype(int) - 1, 0)
            x1, y1 = np.minimum(np.ceil(p.max(0)).astype(int) + 2, size)
            det = (p[1, 0] - p[0, 0]) * (p[2, 1] - p[0, 1]) - (p[2, 0] - p[0, 0]) * (p[1, 1] - p[0, 1])
            if abs(det) < 1e-9 or x1 <= x0 or y1 <= y0:
                continue
            gx, gy = np.meshgrid(np.arange(x0, x1), np.arange(y0, y1))
            b1 = ((gx - p[0, 0]) * (p[2, 1] - p[0, 1]) - (p[2, 0] - p[0, 0]) * (gy - p[0, 1])) / det
            b2 = ((p[1, 0] - p[0, 0]) * (gy - p[0, 1]) - (gx - p[0, 0]) * (p[1, 1] - p[0, 1])) / det
            pad = 1.5 / max(np.abs(p - np.roll(p, 1, 0)).max(), 1.0)
            k = (b1 >= -pad) & (b2 >= -pad) & (b1 + b2 <= 1 + pad)
            b = np.stack([1 - b1 - b2, b1, b2], -1)[k]
            n, t = b @ cn[i], b @ ct[i]
            n /= np.linalg.norm(n, axis=1, keepdims=True)
            t -= n * (t * n).sum(1, keepdims=True)
            t /= np.maximum(np.linalg.norm(t, axis=1, keepdims=True), 1e-9)
            hi = high[y0:y1, x0:x1][k]
            out[y0:y1, x0:x1][k] = np.stack([(hi * t).sum(1), (hi * np.cross(n, t)).sum(1) * sign[i], (hi * n).sum(1)], -1)
    return out


def field_normals(P):
    """Unit normals and texel sizes (m) of a point map whose rows run downwards."""
    gu, gv = np.gradient(P, axis=1), -np.gradient(P, axis=0)
    n = np.cross(gv, gu)
    n /= np.maximum(np.linalg.norm(n, axis=-1, keepdims=True), 1e-20)
    return n, np.linalg.norm(gu, axis=-1), np.linalg.norm(gv, axis=-1)


# --- Skin paint

def cells(n, count, seed):
    """Tiling cellular noise: distance to the nearest and the second nearest of count x count jittered points, in cells."""
    r = rng(seed)
    ox, oy = r.random((count, count)).astype(np.float32), r.random((count, count)).astype(np.float32)
    t = (np.arange(n, dtype=np.float32) + 0.5) * count / n
    i = t.astype(int)
    fx, fy = np.meshgrid(t - i, t - i)
    d1, d2 = np.full((n, n), 9.0, np.float32), np.full((n, n), 9.0, np.float32)
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            a = np.ix_((i + dy) % count, (i + dx) % count)
            d = np.hypot(ox[a] + dx - fx, oy[a] + dy - fy)
            d2 = np.minimum(d2, np.maximum(d, d1))
            d1 = np.minimum(d1, d)
    return d1, d2


def strokes(acc, x0, y0, x1, y1, bend, width, alpha):
    """Anti-aliased tapering hairs, in pixels, composited with max() into acc."""
    H, W = acc.shape
    bend, width, alpha = (np.broadcast_to(q, np.shape(x0)) for q in (bend, width, alpha))
    for a, b, c, d, k, w, al in zip(x0, y0, x1, y1, bend, width, alpha):
        L = math.hypot(c - a, d - b)
        if L < 1:
            continue
        nx, ny = -(d - b) / L, (c - a) / L
        pad = abs(k) * L + w + 2
        X0, X1, Y0, Y1 = int(max(min(a, c) - pad, 0)), int(min(max(a, c) + pad, W)), int(max(min(b, d) - pad, 0)), int(min(max(b, d) + pad, H))
        if X1 <= X0 or Y1 <= Y0:
            continue
        gy, gx = np.ogrid[Y0:Y1, X0:X1]
        t = ((gx - a) * (c - a) + (gy - b) * (d - b)) / (L * L)
        off = (gx - a) * nx + (gy - b) * ny - k * L * 4 * t * (1 - t)
        cov = np.clip(w * 0.5 * (1.15 - t) + 0.5 - np.abs(off), 0, 1) * (t > 0) * (t < 1) * np.clip(t * L, 0, 1) * al
        acc[Y0:Y1, X0:X1] = np.maximum(acc[Y0:Y1, X0:X1], cov)


def default_hairline():
    """Short back and sides: zc of the hairline by |longitude| in degrees."""
    return ((0, 0.0660), (22, 0.0685), (38, 0.0630), (50, 0.0540), (62, 0.0330), (70, 0.0060), (78, -0.0100), (87, -0.0060), (92, 0.0240), (102, 0.0300), (114, 0.0160), (124, -0.0250), (140, -0.0540), (160, -0.0620), (180, -0.0640))


def hairline(f, lon):
    return np.interp(np.degrees(np.abs(lon)), *np.array(f.hairline or default_hairline(), float).T)


_SHARED = {}


def shared(key, make):
    """Noise fields every face uses."""
    if key not in _SHARED:
        _SHARED[key] = make()
    return _SHARED[key]


def paint_face(f, meshes):
    """Albedo, tangent normal and ORM arrays of one person at FACE_PX."""
    n = FACE_PX
    F = np.float32
    lon = lon_of((np.arange(n) + 0.5) / n)
    zcol = V0 + (1 - (np.arange(n) + 0.5) / n) * (V1 - V0)
    P = np.concatenate([sculpt(f, lon[None, :], zcol[k:k + 256, None]) for k in range(0, n, 256)])
    high, su, sv = field_normals(P)
    x, zc = P[..., 0].astype(F), np.broadcast_to(zcol[:, None], (n, n)).astype(F)
    LON = np.broadcast_to(lon[None, :], (n, n)).astype(F)
    del P
    ax, al, front = np.abs(x), np.abs(LON), (np.cos(LON) > 0)
    s_ = f.seed
    roll = lambda a, k=1: np.roll(a, ((s_ * 193 * k) % n, (s_ * 389 * k) % n), (0, 1))
    low, mid, fine = (roll(shared(("fbm", b), lambda b=b, sd=sd: fbm(n, sd, b, 5, 0.55).astype(F)), k) for b, sd, k in ((5, 61, 1), (22, 62, 2), (150, 63, 3)))
    p1, p2 = (roll(q) for q in shared("pores", lambda: cells(n, 310, 64)))
    g1, g2 = (roll(q, 2) for q in shared("glyph", lambda: cells(n, 560, 65)))
    G = lambda cx, cz, sx, sz: np.exp(-((ax - cx) / sx) ** 2 - ((zc - cz) / sz) ** 2) * front
    tone = np.array(f.skin, F) / 255
    dark = 1 - float(tone.mean())                                           # 0 pale .. 1 deep: how much of a blush can show
    col = np.broadcast_to(tone, (n, n, 3)).astype(F).copy()

    def tint(rgb_mul, k):
        nonlocal col
        col *= 1 + (np.array(rgb_mul, F) - 1) * np.clip(k, 0, 1)[..., None]
    nose_s = 1 + f.nose_len
    blush = 0.62 * G(0.040, -0.024, 0.019, 0.016) + 0.85 * G(0, 0.005 - 0.041 * nose_s, 0.0125, 0.0085) + 0.55 * G(0.0125, -0.040, 0.006, 0.006) + 0.30 * G(0, -0.099, 0.016, 0.010)
    blush += 0.20 * G(0, 0.045, 0.040, 0.018) + 0.35 * G(f.ex, 0.0120, 0.016, 0.0050) + 0.30 * bell(al, 1.6, 0.25) * bell(zc, -0.02, 0.05)
    tint(f.red, blush * f.red_k * (0.55 + 0.9 * low) * (1.05 - 0.75 * dark))
    tint((1.02, 0.99, 0.90), 0.45 * G(0, 0.050, 0.050, 0.020) * (1 - dark))                                      # yellower forehead
    jaw = ss(-0.046, -0.070, zc) * ss(1.60, 1.25, al) * ss(-0.150, -0.118, zc) + 0.85 * G(0, -0.0530, 0.026, 0.0060)
    jaw = np.clip(jaw, 0, 1)
    tint((0.90, 0.935, 0.950), 0.55 * jaw * min(1.0, 0.35 + f.stubble))                                            # cooler shaved jaw
    tint((0.86, 0.80, 0.84), f.bags * (0.60 * G(f.ex - 0.006, -0.0085, 0.0120, 0.0042) + 0.35 * G(f.ex - 0.0120, 0.0040, 0.0045, 0.0070)))   # under the eye
    tint((0.90, 0.82, 0.78), 0.55 * G(f.ex, 0.0135, 0.0150, 0.0050))                                                # thin lid skin
    tint((0.86, 0.80, 0.78), 0.50 * ss(-0.108, -0.124, zc))                                                      # neck in its own shade
    col *= (1 + f.blotch * (0.13 * (low - 0.5) + 0.15 * (mid - 0.5) + 0.08 * (fine - 0.5)))[..., None]
    tint((1.0, 0.86, 0.80), f.blotch * np.clip(mid * 2.2 - 1.25, 0, 1) * 0.50 * (1.1 - dark))                       # capillaries
    tint((0.84, 0.76, 0.70), np.clip(roll(mid, 5) * 2.4 - 1.55, 0, 1) * 0.35)                                    # sun and melanin patches
    # Freckles and moles
    r = rng(1000 + s_)
    spot = np.zeros((n, n), F)
    for kind, count in (("f", f.freckles), ("m", f.moles)):
        for _ in range(count):
            if kind == "f":
                sx_, zz = r.normal(0, 0.027), r.normal(-0.020, 0.014) + (0.055 if r.random() < 0.14 else 0)
                rad, k = r.uniform(0.00030, 0.00085), r.uniform(0.16, 0.50)
            else:
                sx_, zz, rad, k = r.choice((-1, 1)) * r.uniform(0.020, 0.052), r.uniform(-0.085, 0.045), r.uniform(0.0006, 0.0011), r.uniform(0.55, 0.85)
            if abs(sx_) > 0.060:
                continue
            j, i = int((1 - v_of(zz)) * n), int(u_of(float(np.interp(sx_, x[int((1 - v_of(zz)) * n), n // 4:3 * n // 4], lon[n // 4:3 * n // 4]))) * n)
            m = int(rad * 3 / 0.00015) + 2
            win = np.s_[max(j - m, 0):j + m, max(i - m, 0):i + m]
            gy, gx = np.mgrid[win]
            dist = np.hypot((gx - i) * max(su[j, i], 5e-5), (gy - j) * max(sv[j, i], 5e-5)) * (0.8 + 0.5 * fine[win])
            spot[win] = np.maximum(spot[win], k * np.exp(-(dist / rad) ** 4))
    tint((0.66, 0.50, 0.40), spot)
    # Height of the fine relief, in metres
    lip_u, lip_l, part, env = (q.astype(F) for q in lip_lines(f, x))
    lips = ss(-0.0009, 0.0016, np.minimum(lip_u - zc, zc - lip_l)) * ss(f.mouth_w + 0.0006, f.mouth_w - 0.0016, ax) * front
    up, lo, t = (q.astype(F) for q in lid_lines(f, ax))
    lidz = bell(ax, f.ex, 0.016) * ss(0.0200, 0.0150, zc) * ss(-0.0090, -0.0030, zc) * front
    t_zone = np.clip(G(0, 0.046, 0.030, 0.020) + G(0, -0.022, 0.012, 0.026) + G(0.012, -0.038, 0.007, 0.007) + 0.8 * G(0, -0.098, 0.015, 0.009), 0, 1)
    pore_k = (0.22 + 0.95 * G(0.030, -0.026, 0.018, 0.018) + 0.9 * t_zone + 0.35 * jaw) * (1 - 0.85 * lidz) * (1 - lips)
    pore = np.exp(-(p1 / 0.25) ** 2) * np.clip(0.15 + 1.3 * fine, 0, 1)
    hgt = -pore * pore_k * 6.5e-5 * f.pores + np.minimum(g2 - g1, 0.35) * 7.0e-5 * (1 - lips) + (mid - 0.5) * 2.2e-4 * (1 - 0.6 * lips) + (fine - 0.5) * 5e-5
    col *= (1 - 0.085 * pore * pore_k * f.pores)[..., None]
    # Lines: forehead, between the brows, crow's feet, under the eyes, mouth, neck
    line = np.zeros((n, n), F)
    wob = (low - 0.5) * 0.006
    for k, zl in enumerate((0.0385, 0.0475, 0.0565)):
        line += (0.55 + 0.45 * (k == 1)) * bell(zc + wob + 0.0030 * (ax / 0.03) ** 2 * (k - 1.5), zl, 0.00065) * ss(0.046, 0.026, ax) * np.clip(0.3 + 1.4 * mid, 0, 1)
    line += 0.75 * bell(ax + 0.15 * (zc - 0.02), 0.0058, 0.00060) * bell(zc, 0.0235, 0.0062)
    for ang, L, a0 in ((34, 0.012, 0.6), (17, 0.016, 1.0), (1, 0.017, 1.0), (-15, 0.015, 0.9), (-32, 0.011, 0.6)):
        o = (f.ex + 0.0165, EYE_Z + 0.0005 + 0.00010 * ang)
        d, q = seg(ax, zc + 6 * (ax - o[0]) ** 2, o, (o[0] + L * math.cos(math.radians(ang)), o[1] + L * math.sin(math.radians(ang))))
        line += a0 * bell(d + wob * 0.12, 0, 0.00042) * ss(-0.05, 0.12, q) * ss(1.05, 0.45, q)
    for k in range(3):
        line += 0.35 * bell(zc, lo - 0.0032 - 0.0021 * k - 0.0006 * k * t, 0.00036) * ss(0.05, 0.3, t) * ss(1.2, 0.8, t)
    d, q = seg(ax, zc, (0.0175, -0.0345), (f.mouth_w + 0.0062, -0.0665))
    line += 1.2 * f.fold * bell(d, 0, 0.00070) * ss(-0.05, 0.15, q) * ss(1.25, 0.7, q)
    line *= front
    neck_l = sum(0.8 * bell(zc + 0.0045 * np.cos(LON) + wob, z0, 0.0007) for z0 in (-0.1360, -0.1590)) * ss(1.5, 1.0, al)
    line = np.clip((line + neck_l) * f.age * 1.25, 0, 1.3)
    hgt -= line * 3.0e-4
    tint((0.80, 0.70, 0.66), line * 0.42)
    # Lips: tone, creases, darker parting
    cr = shared("lipcrease", lambda: np.repeat(fbm(n, 69, 130, 3, 0.6)[:1], n, 0).astype(F))
    crease_n = np.abs(np.take_along_axis(cr, ((np.arange(n)[None, :] + ((zc - f.mouth_z) * x * 90000).astype(int)) % n), 1) * 2 - 1) ** 0.7
    hgt += lips * crease_n * 1.7e-4
    lip_c = np.array(f.lip, F) / 255 * (0.84 + 0.16 * crease_n + 0.16 * (mid - 0.5))[..., None]
    lip_c *= np.where(zc > part, 0.88, 1.0)[..., None]
    k = (lips * (0.52 + 0.20 * env))[..., None]
    col = col * (1 - k) + lip_c * k
    k = np.exp(-((zc - part) / 0.00060) ** 2) * ss(f.mouth_w + 0.0020, f.mouth_w - 0.0005, ax) * front
    col = mix(col, tone * np.array((0.30, 0.17, 0.16), F), k * 0.90)
    col *= (1 - 0.18 * bell(zc, lip_l - 0.0022, 0.0020) * env * (ax < f.mouth_w) * front)[..., None]                 # shade under the lower lip
    # Nostrils, alar crease, lid crease
    zn = np.where(zc < 0.005, 0.005 + (zc - 0.005) / nose_s, zc)
    k = np.exp(-((ax - 0.0066 * f.nose_w) / (0.0031 * f.nose_w)) ** 4 - ((zn + 0.0438) / 0.0019) ** 4) * front
    col = mix(col, tone * np.array((0.22, 0.11, 0.10), F), k * 0.94)
    xa = 0.0116 * f.nose_w
    q = np.sqrt(((ax - xa) / 0.0058) ** 2 + ((zn + 0.0392 - 0.35 * (ax - xa)) / 0.0062) ** 2)
    tint((0.72, 0.58, 0.54), 0.42 * bell(q, 1.10, 0.16) * ss(xa - 0.001, xa + 0.0045, ax) * ss(-0.046, -0.041, zn) * front)
    cz = up + f.crease * (0.55 + 0.45 * np.sin(PI * np.clip(t, 0, 1)))
    lid_on = ss(0.0, 0.15, t) * ss(1.15, 0.95, t) * front
    tint((0.62, 0.48, 0.44), 0.75 * f.crease_d * bell(zc, cz, 0.00065) * lid_on)
    # Wet rim of the lids, caruncle, lash line
    inside = np.minimum(up - zc, zc - lo)
    a = ss(-0.00025, 0.00015, inside) * (t > 0) * (t < 1) * front
    col = mix(col, np.array((0.66, 0.36, 0.33), F) * (0.55 + 0.45 * float(tone.mean()) / 0.6), a)
    col = mix(col, np.array((0.30, 0.13, 0.12), F), a * ss(0.0008, 0.0022, inside) * ss(0.10, 0.25, t))
    lash = bell(zc, up + 0.0004, 0.00050) * ss(0.06, 0.25, t) * ss(1.05, 0.97, t) + 0.38 * bell(zc, lo - 0.0005, 0.00045) * ss(0.25, 0.5, t) * ss(1.02, 0.9, t)
    col = mix(col, np.array((0.07, 0.045, 0.04), F), np.clip(lash * front * (0.55 + f.liner * 0.6), 0, 0.95))
    # Hair on skin: stubble, brows, hairline
    to_px = lambda X, Z: (np.array([u_of(np.interp(a, x[int((1 - v_of(b)) * n), n // 8:7 * n // 8][::4], lon[n // 8:7 * n // 8][::4])) for a, b in zip(X, Z)]) * n, (1 - v_of(Z)) * n)
    beard = jaw * ss(0.0008, 0.0030, np.maximum(zc - lip_u, lip_l - zc) + 0.02 * (ax > f.mouth_w)) * np.clip(0.55 + 0.9 * low, 0, 1)
    dots = np.exp(-(p1 / 0.19) ** 2) * 0.60 + np.exp(-(g1 / 0.24) ** 2) * 0.55
    col = mix(col, np.array(f.stubble_rgb, F) / 255, np.clip(beard * f.stubble * (0.30 + 0.85 * dots), 0, 0.92))
    hgt += beard * min(f.stubble, 1) * dots * 4e-5
    hair = np.zeros((n, n), F)
    m = int(620 * f.brow_n)
    for side in (-1, 1):
        q = r.random(m) ** 0.9
        bx = f.brow_x0 + (f.brow_x1 - f.brow_x0) * q
        half = f.brow_t * 0.0043 * np.interp(q, (0, 0.10, 0.35, 0.65, 1), (0.60, 0.98, 1.0, 0.72, 0.16))
        bz = brow_line(f, q) + half * r.uniform(-1, 1, m) + 0.0004 * side * f.asym
        ang = np.radians(np.interp(q, (0, 0.12, 0.4, 0.7, 1), (82, 62, 30, 8, -22)) + r.normal(0, 9, m) - 16 * (bz - brow_line(f, q)) / np.maximum(half, 1e-4))
        L = r.uniform(0.0040, 0.0072, m) * np.interp(q, (0, 0.2, 1), (0.75, 1, 0.8))
        X0, Y0 = to_px(side * bx, bz - 0.0012 * np.sin(ang))
        X1, Y1 = to_px(side * np.minimum(bx + L * np.cos(ang), 0.066), bz + L * np.sin(ang))
        strokes(hair, X0, Y0, X1, Y1, r.normal(0.05, 0.05, m) * side, r.uniform(1.3, 2.5, m), r.uniform(0.45, 0.95, m))
    col = mix(col, np.array(f.brow_rgb, F) / 255 * (0.85 + 0.5 * fine)[..., None], hair)
    hgt += hair * 9e-5
    hl = hairline(f, lon).astype(F)[None, :]
    edge = zc - hl + (mid - 0.5) * 0.008
    lower = ss(0.95, 1.20, al)                                      # a fade: sides and nape thicken slowly with height
    scalp = ss(0.0, 0.0060, edge) * (1 - lower * (1 if f.fade else 0) * (1 - ss(0.0, max(f.fade, 1e-3), edge) * 0.9 - 0.1)) * f.scalp
    if f.fade:
        scalp = np.clip(scalp * (1 - 0.45 * lower * (1 - dots) * ss(f.fade, 0.0, edge)), 0, 1)
    fuzz = np.zeros((n, n), F)
    m = 6500                                                        # a feathered edge: fewer and finer hairs the further out
    la = r.uniform(-PI, PI, m)
    out_ = r.exponential(0.0024 * f.feather, m)
    za = hairline(f, la) + 0.0030 * min(f.feather, 1) - out_
    back = np.abs(la) < 1.0                                         # combed up off the forehead, down everywhere else
    dz = np.where(back, 1.0, -1.0) * r.uniform(0.004, 0.010, m)
    lb = np.clip(la + r.normal(0, 0.035, m) + np.where(back, 0.02, 0.05) * np.sign(la), -PI, PI)
    strokes(fuzz, u_of(la) * n, (1 - v_of(za)) * n, u_of(lb) * n, (1 - v_of(za + dz)) * n, r.normal(0, 0.05, m), 1.5, np.exp(-out_ / 0.0055) * (1 - 0.8 * (f.fade > 0) * (np.abs(la) > 1.05)) * r.uniform(0.45, 0.95, m) * f.scalp)
    root = np.array(f.hair_rgb[0], F) / 255
    col = mix(col, root * (0.75 + 0.5 * fine)[..., None] + f.grey * 0.25 * np.clip(fine * 2 - 0.9, 0, 1)[..., None], np.maximum(scalp, fuzz * 0.9))
    # Gloss: oily T-zone, dry cheeks, moist lips and lids
    rough = 0.545 - 0.120 * f.oil * t_zone + 0.045 * G(0.045, -0.030, 0.018, 0.022) + 0.10 * (mid - 0.5) + 0.07 * (fine - 0.5) + 0.05 * pore * pore_k
    rough = rough * (1 - lips) + (0.36 + 0.10 * crease_n) * lips - 0.06 * lidz
    rough = rough + (0.62 - rough) * np.exp(-((zc - part) / 0.0011) ** 2) * (ax < f.mouth_w + 0.001) * front
    rough = rough * (1 - a) + 0.16 * a
    rough = np.clip(rough + 0.16 * np.clip(beard * f.stubble, 0, 1) * dots + 0.22 * np.maximum(scalp, hair), 0.12, 0.92)
    # Ear
    u0, u1, v0, v1 = EAR_UV
    i0, i1, j0, j1 = int(u0 * n), int(u1 * n), int((1 - v1) * n), int((1 - v0) * n)
    yl = EAR_Y[0] + ((np.arange(i0, i1) + 0.5) / n - u0) / (u1 - u0) * (EAR_Y[1] - EAR_Y[0])
    zl = EAR_Z[0] + ((1 - (np.arange(j0, j1) + 0.5) / n) - v0) / (v1 - v0) * (EAR_Z[1] - EAR_Z[0])
    yl, zl = np.meshgrid(yl, zl)
    E = ear_surface(f, yl, zl)
    win = np.s_[j0:j1, i0:i1]
    high[win], su[win], sv[win] = field_normals(E)
    q = np.hypot(yl, zl) / ear_rim(np.arctan2(zl, yl))
    relief = E[..., 0] - ear_plane(f, yl, zl)
    ec = np.broadcast_to(tone * np.array((0.95, 0.92, 0.91), F), E.shape) * (1 + 0.12 * (mid[win] - 0.5) + 0.08 * (fine[win] - 0.5))[..., None]
    ec = ec * (1 + (np.array(f.red) - 1) * np.clip((0.45 + 0.55 * ss(0.6, 1.0, q)) * f.red_k * (1.0 - 0.75 * dark), 0, 1)[..., None])
    ec = ec * (1 - np.array((0.62, 0.74, 0.76)) * np.clip(-relief / 0.0078, 0, 1)[..., None] ** 0.8) * (1 + 0.10 * np.clip(relief / 0.004, 0, 1))[..., None]
    col[win], rough[win], hgt[win] = ec, 0.50 + 0.08 * (mid[win] - 0.5), (mid[win] - 0.5) * 1.5e-4 + np.minimum(g2 - g1, 0.35)[win] * 5e-5
    # Large forms from the sculpt, pores and lines on top
    nt = bake_tangent(high, n, meshes)
    nt[win] = np.where((q > 1.0)[..., None], (0, 0, 1), nt[win])      # the back of the ear only borrows the colour of this margin
    zt = np.maximum(nt[..., 2], 0.32)
    gx = np.gradient(hgt, axis=1) / np.maximum(su, 6e-5)
    gy = -np.gradient(hgt, axis=0) / np.maximum(sv, 6e-5)
    nt = np.stack([nt[..., 0] / zt - gx, nt[..., 1] / zt - gy, np.ones_like(gx)], -1)
    nt /= np.linalg.norm(nt, axis=-1, keepdims=True)
    # Nobody sees the scalp under the hair: even it out, which a third of the file size thanks
    deep = (zc - hl > 0.014 + f.fade)
    deep[win] = False
    col[deep], rough[deep], nt[deep] = root * 0.8, 0.7, (0, 0, 1)
    # Steps too small to see in these two maps, but they halve what the noise costs in a PNG
    step = lambda q, k: np.round(q * 255 / k) * k / 255
    return np.clip(col, 0.012, 1), step(nt * 0.5 + 0.5, 3), orm(step(rough, 5), np.zeros_like(rough))


def ear_plane(f, yl, zl):
    base = float(sculpt(f, math.radians(97), 0.0)[0]) - 0.0015
    return base + (0.0072 + 0.0100 * f.ear_out * ss(0.014, -0.020, yl) + 0.0016 * ss(0.01, 0.03, zl)) * f.ear


def brow_line(f, q):
    """Centre height of the eyebrow at q = 0 (nose end) .. 1 (tail)."""
    return f.brow_z + f.brow_arch * np.sin(PI * np.clip(q, 0, 1) ** 1.25) - 0.0030 * np.clip(q - 0.55, 0, 1) / 0.45


# --- Eyes

EYE_RINGS, EYE_SPAN = (0.20, 0.40, 0.55, 0.95, 1.45), 2.0


def eye_mesh(f, side):
    """Eyeball with a corneal bulge, polar axis forward. The unwrap is a front projection that gives the iris half the map."""
    n = 12
    c = np.array((side * f.ex, EYE_Y, EYE_Z))
    P, uv = [c + (0, EYE_R + 0.0007, 0)], [(0.5, 0.5)]
    for th in EYE_RINGS:
        R, r = EYE_R + 0.0007 * math.exp(-(th / 0.42) ** 4), 0.5 * (th / EYE_SPAN) ** 0.62
        for k in range(n):
            b = TAU * k / n
            P.append(c + R * np.array((math.sin(th) * math.cos(b), math.cos(th), math.sin(th) * math.sin(b))))
            uv.append((0.5 + side * r * math.cos(b), 0.5 + r * math.sin(b)))
    faces = [(0, 1 + (k + 1) % n, 1 + k) for k in range(n)]
    for i in range(len(EYE_RINGS) - 1):
        for k in range(n):
            a, b = 1 + i * n + k, 1 + i * n + (k + 1) % n
            faces += [(a, b, b + n), (a, b + n, a + n)]
    return np.array(P), np.array(faces), np.array(uv)[np.array(faces)]


def eye_maps(f, n=512):
    """512 px eye: veined sclera, soft dark limbal ring, two-tone fibrous iris with collarette and crypts, black pupil."""
    y, x = np.mgrid[0:n, 0:n]
    x, y = (x + 0.5) / n - 0.5, 0.5 - (y + 0.5) / n
    th = EYE_SPAN * np.clip(np.hypot(x, y) / 0.5, 1e-4, None) ** (1 / 0.62)
    a = np.arctan2(y, x)
    TI, TP = 0.472, 0.150                                          # limbus and pupil, radians from the optic axis
    r = rng(300 + f.seed)
    ai = ((a / TAU) % 1) * 2048
    ring = lambda base, sd: np.interp(ai, np.arange(2049), np.tile(fbm(2048, sd + f.seed, base, 4, 0.65)[7], 2)[:2049])
    k = np.clip((th - TP) / (TI - TP), 0, 1)
    fib = np.interp(k, (0, 1), (0.9, 1.1)) * (0.55 * ring(96, 11) + 0.45 * ring(220, 12))
    fib2 = ring(48, 13)
    outer, inner = (np.array(c, float) / 255 for c in f.iris)
    iris = mix(inner, outer, np.clip(0.15 + 1.15 * fib * (0.55 + 0.6 * np.sin(PI * np.clip(k, 0, 1) ** 0.8)), 0, 1))
    core = np.array(f.iris_core, float) / 255
    coll = 0.34 + 0.07 * (fib2 - 0.5)
    iris = mix(iris, core, np.clip(ss(coll + 0.16, coll - 0.12, k) * (0.20 + 0.80 * fib), 0, 1) * 0.60)
    iris *= (1 + 0.16 * bell(k, coll, 0.045))[..., None]
    crypt = np.clip(ring(28, 14) * 2.3 - 1.45, 0, 1) * bell(k, 0.52, 0.16)
    iris *= (1 - 0.50 * crypt)[..., None]
    lim = ss(0.70, 1.0, k)
    iris = mix(iris, np.array(f.iris_ring, float) / 255, lim * 0.88)
    iris *= (0.80 + 0.34 * ss(0.5, -0.9, y / np.maximum(np.hypot(x, y), 1e-4) * np.clip(k, 0, 1)))[..., None]              # light pools opposite the key
    iris = mix(iris, np.zeros(3) + 0.008, ss(TP + 0.014 + 0.006 * (fib2 - 0.5), TP - 0.008, th))
    out = np.clip((th - TI) / 0.75, 0, 1)
    scl = np.array(f.sclera, float) / 255
    cloud = fbm(n, 90 + f.seed, 5, 4, 0.55)
    col = np.zeros((n, n, 3)) + scl
    col *= (1 - 0.05 * cloud)[..., None]
    col = mix(col, scl * (1.0, 0.80, 0.74), np.clip(0.06 + 0.55 * out ** 1.3 * (0.5 + cloud), 0, 1))
    vein = np.zeros((n, n))
    for _ in range(int(34 * f.veins)):                             # vessels creep in from the corners and fork
        ang, rad = (0.0 if r.random() < 0.5 else PI) + r.normal(0, 0.55), 0.49
        todo = [(ang, rad, r.uniform(1.1, 1.9), r.uniform(0.35, 0.75))]
        while todo:
            ang, rad, w, al = todo.pop()
            stop = r.uniform(0.255, 0.36)
            while rad > stop and w > 0.45:
                a2, r2 = ang + r.normal(0, 0.055), rad - r.uniform(0.010, 0.022)
                p = [(0.5 + q * math.cos(b)) * n for b, q in ((ang, rad), (a2, r2))] + [(0.5 - q * math.sin(b)) * n for b, q in ((ang, rad), (a2, r2))]
                strokes(vein, [p[0]], [p[2]], [p[1]], [p[3]], 0.0, w * 1.6, al)
                if r.random() < 0.10:
                    todo.append((a2, r2, w * 0.65, al * 0.8))
                ang, rad, w, al = a2, r2, w * 0.965, al * 0.975
    col = mix(col, np.array((0.66, 0.20, 0.17)), vein * 0.50)
    col = mix(col, iris, ss(TI + 0.030, TI - 0.022, th))
    up = np.sin(a) * np.sin(np.minimum(th, PI / 2))                # shade of the upper lid and of the corners
    col *= (1 - 0.42 * ss(0.14, 0.52, up) - 0.16 * ss(-0.25, -0.50, up))[..., None] * (1 - 0.34 * ss(0.62, 1.05, np.abs(np.cos(a)) * np.minimum(th, 1.5)))[..., None]
    h = np.where(th < TI, 2.4 * fib - 3.0 * crypt + 1.5 * bell(k, coll, 0.05) - 2.0 * ss(0.16, 0.0, k), 2.0) * ss(TI + 0.05, TI - 0.03, th) + 0.25 * cloud
    return {"albedo": image(f"{f.tag}_eye_albedo", np.clip(col, 0, 1)), "normal": image(f"{f.tag}_eye_normal", normal_from_height(h, 0.28), True)}


# --- Hair

HAIR_M = 0.060                      # metres of scalp across one repeat of the strand sheet


def hair_field(n, kind, seed):
    """Tiling relief 0..1 of a hair sheet. Strands run along v. kind: straight | wavy | coil."""
    y, x = np.mgrid[0:n, 0:n]
    if kind == "coil":                                             # tight 4C texture: packed curls of two sizes
        d1, d2 = cells(n, 40, seed)
        e1, e2 = cells(n, 84, seed + 1)
        h = 0.62 * (1 - np.clip(d1, 0, 1)) + 0.25 * np.sin(d1 * 19) * np.exp(-d1 * 1.2) * 0.5 + 0.38 * (1 - np.clip(e1, 0, 1)) + 0.15 * fbm(n, seed, 6, 4)
        return ((h - h.min()) / (h.max() - h.min())).astype(np.float32)
    bend = (fbm(n, seed + 3, 3, 3, 0.5) - 0.5) * {"straight": 46, "wavy": 130}[kind]
    src = np.zeros(n)
    r = rng(seed)
    for base, amp in ((20, 0.9), (64, 1.0), (170, 0.85), (341, 0.6)):   # locks, clumps, strands, single hairs
        g = r.random(base)
        t = np.arange(n) * base / n
        i = t.astype(int)
        u = t - i
        src += amp * (g[i] * (1 - u * u * (3 - 2 * u)) + g[(i + 1) % base] * u * u * (3 - 2 * u))
    alt = np.roll(src, n // 3)
    xs = (x + bend).astype(int) % n
    k = fbm(n, seed + 5, 4, 2, 0.5)                                # strands cross over and under each other
    h = src[xs] * k + alt[(x - bend * 0.7).astype(int) % n] * (1 - k)
    return ((h - h.min()) / (h.max() - h.min())).astype(np.float32)


def hair_maps(tag, rgbs, kind="straight", seed=5, grey=0.0, rough=0.46, n=1024, relief=None):
    """Albedo, normal and gloss of a strand sheet. `relief` reuses the normal and orm images of a sheet of the same kind and seed."""
    h = hair_field(n, kind, seed)
    r = rng(seed + 50)
    dark, light = (np.array(c, float) / 255 for c in rgbs)
    k = np.clip((h - 0.28) * 1.75, 0, 1) ** 1.25
    col = mix(dark * 0.55, dark, np.clip(h * 2.6, 0, 1))
    col = mix(col, light, k * (0.55 + 0.45 * fbm(n, seed + 7, 5, 4)))
    if grey:                                                        # whole strands turn, not pixels
        y, x = np.mgrid[0:n, 0:n]
        g = np.repeat(r.random(n // 4), 4)[:n]
        g = g[(x + (fbm(n, seed + 3, 3, 3, 0.5) - 0.5) * 46).astype(int) % n]
        col = mix(col, np.array((0.70, 0.69, 0.67)) * (0.45 + 0.65 * h)[..., None], (g < grey) * (0.55 + 0.45 * k))
    albedo = image(f"{tag}_albedo", np.clip(col, 0.01, 1))
    if relief is None:
        relief = {"normal": image(f"{tag}_normal", normal_from_height(h * (7.0 if kind != "coil" else 9.0), 0.42), True),
                  "orm": image(f"{tag}_orm", orm(np.clip(rough + 0.22 * (1 - h), 0, 1), np.zeros((n, n))), True)}
    return {"albedo": albedo, **relief}


def skull_normal(P):
    g = np.asarray(P) / np.array((0.0760, 0.0970, 0.1200)) ** 2
    return g / np.maximum(np.linalg.norm(g, axis=-1, keepdims=True), 1e-9)


def hair_normal(f, lon, zc, S):
    """Away from the skull on top, away from the actual skin on temples and nape."""
    k = ss(0.045, 0.010, np.asarray(zc))[..., None]
    n = skull_normal(S) * (1 - k) + skin_normal(f, lon, np.minimum(zc, 0.060)) * k
    return n / np.linalg.norm(n, axis=-1, keepdims=True)


def skin_normal(f, lon, zc):
    e, z = 0.012, 0.0012
    du = sculpt(f, np.asarray(lon) + e, zc) - sculpt(f, np.asarray(lon) - e, zc)
    dv = sculpt(f, lon, np.asarray(zc) + z) - sculpt(f, lon, np.asarray(zc) - z)
    n = np.cross(dv, du)
    return n / np.maximum(np.linalg.norm(n, axis=-1, keepdims=True), 1e-12)


def grid_faces(rows, cols):
    i, j = np.meshgrid(np.arange(rows - 1), np.arange(cols - 1), indexing="ij")
    a = (i * cols + j).ravel()
    return np.concatenate([np.stack([a, a + 1, a + cols + 1], 1), np.stack([a, a + cols + 1, a + cols], 1)])


def outward(P, faces, N):
    """Wind the faces so that they look along N (one direction per vertex)."""
    t = P[faces]
    fn = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
    return faces[:, ::-1] if (fn * N[faces].sum(1)).sum() < 0 else faces


def hair_shell(h, f, thick, lons=None, ts=(0, 0.06, 0.20, 0.42, 0.66, 0.84, 0.95), jag=0.0022, pull=None, line=None):
    """Closed cap of hair from the hairline to the crown. thick(lon, zc, t) -> metres. pull: (front, back) points the strands
    run between when the hair is combed back into a knot; otherwise they fall from the crown."""
    lons = np.radians(lons if lons is not None else (-180, -163, -146, -132, -122, -113, -104, -94, -85, -76, -68, -58, -44, -29, -14, 0, 14, 29, 44, 58, 68, 76, 85, 94, 104, 113, 122, 132, 146, 163, 180))
    r = rng(f.seed + 77)
    hl = (line or hairline)(f, lons) + np.concatenate([(j := r.uniform(-jag, jag, len(lons) - 1)), j[:1]])
    ts = np.array(ts)
    Z = hl[None, :] + (TOP - 0.0006 - hl[None, :]) * ts[:, None]
    L = np.broadcast_to(lons[None, :], Z.shape)
    S = sculpt(f, L, Z)
    N = hair_normal(f, L, Z, S)
    off = np.where(ts[:, None] == 0, -0.0012, thick(L, Z, ts[:, None]) * ss(0.0, np.where(np.abs(L) < 0.95, 0.34, 0.12), ts[:, None]) + 0.0013)
    P = S + N * off[..., None]
    top = np.array((0, -0.004, TOP)) + (0, 0, float(np.mean(off[-1])))
    P[:, -1] = P[:, 0]
    nr, nc = Z.shape
    flat = P.reshape(-1, 3)
    if pull is None:
        run = np.cumsum(np.linalg.norm(np.diff(P, axis=0, prepend=P[:1]), axis=-1), 0)
        uv = np.stack([(L / TAU + 0.5) * round(0.50 / HAIR_M), -run / HAIR_M], -1).reshape(-1, 2)
        tuv = lambda j: (uv[(nr - 1) * nc + j][0] + 0.0, uv[(nr - 1) * nc + j][1] - 0.35)
    else:
        a, b = (np.array(q, float) for q in pull)
        ax_ = (b - a) / np.linalg.norm(b - a)
        e1 = np.cross((1.0, 0, 0), ax_)
        e1 /= np.linalg.norm(e1)
        e2 = np.cross(ax_, e1)
        uvp = lambda p: np.stack([(np.arctan2((p - a) @ e2, (p - a) @ e1 * np.sign(e1[2])) / TAU) * round(0.44 / HAIR_M), (p - a) @ ax_ * 1.5 / HAIR_M], -1)
        uv = uvp(flat)
        tuv = lambda j: tuple(uvp(top[None])[0])
    faces = grid_faces(nr, nc)
    rep = round(0.44 / HAIR_M)
    fuv = uv[faces].copy()
    if pull is not None:                                            # triangles across the azimuth seam
        d = fuv[..., 0] - fuv[:, :1, 0]
        fuv[..., 0] -= np.round(d / rep) * rep
    capf = np.array([((nr - 1) * nc + j, (nr - 1) * nc + j + 1, len(flat)) for j in range(nc - 1)])
    cuv = np.array([(uv[a_], uv[b_], tuv(j)) for j, (a_, b_, _) in enumerate(capf)])
    if pull is not None:
        d = cuv[..., 0] - cuv[:, :1, 0]
        cuv[..., 0] -= np.round(d / rep) * rep
    P = np.concatenate([flat, top[None]])
    faces, fuv = np.concatenate([faces, capf]), np.concatenate([fuv, cuv])
    # weld the back seam so that it shades smoothly
    weld = np.arange(len(P))
    weld[np.arange(nr) * nc + nc - 1] = np.arange(nr) * nc
    faces = weld[faces]
    t = P[faces]
    if (np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]) * (t.mean(1))).sum() < 0:
        faces, fuv = faces[:, ::-1], fuv[:, ::-1]
    h.mesh(P, faces, fuv, "hair")


def ribbon(h, C, side, N, width, height, mat="hair", u0=0.0):
    """A lock: convex three-point cross-section along centre line C, tapering by `width`, standing `height` off its edges."""
    C, side, N = np.asarray(C, float), np.asarray(side, float), np.asarray(N, float)
    w, hgt = np.asarray(width, float)[:, None], np.asarray(height, float)[:, None]
    rows = np.stack([C - side * w * 0.5, C + N * hgt, C + side * w * 0.5], 1)
    run = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(C, axis=0), axis=1))]) / HAIR_M
    wu = float(np.max(width)) / HAIR_M
    uv = np.stack([np.broadcast_to(u0 + np.array((0, 0.5, 1.0)) * wu, (len(C), 3)), np.repeat(-run[:, None], 3, 1)], -1).reshape(-1, 2)
    P = rows.reshape(-1, 3)
    faces = outward(P, grid_faces(len(C), 3), np.repeat(N, 3, 0))
    h.mesh(P, faces, uv[faces], mat)


def lock(h, f, path, width, height, u0=0.0, tip=0.25, root=0.7):
    """Lock that follows the surface through (lon deg, zc, offset) points."""
    q = np.array(path, float)
    lon, zc = np.radians(q[:, 0]), q[:, 1]
    S = sculpt(f, lon, zc)
    N = hair_normal(f, lon, zc, S)
    C = S + N * q[:, 2:3]
    T = np.gradient(C, axis=0)
    side = np.cross(T, N)
    side /= np.maximum(np.linalg.norm(side, axis=1, keepdims=True), 1e-9)
    t = np.linspace(0, 1, len(q))
    w = width * (root + (1 - root) * np.sin(PI * np.minimum(t * 1.3, 0.5))) * (1 - (1 - tip) * ss(0.45, 1, t))
    ribbon(h, C, side, N, w, height * (1 - 0.6 * t), u0=u0)


def brows_and_lashes(h, f):
    for s in (-1, 1):
        if f.brow_mesh:
            q = np.linspace(0.03, 0.94, 7)
            bx = f.brow_x0 + (f.brow_x1 - f.brow_x0) * q
            half = 0.62 * f.brow_t * 0.0043 * np.interp(q, (0, 0.10, 0.35, 0.65, 1), (0.60, 0.98, 1.0, 0.72, 0.16))
            rows = []
            for k, o in ((-1, -0.0004), (0, f.brow_mesh), (1, -0.0004)):
                z = brow_line(f, q) + k * half + 0.0004 * s * f.asym
                lon = lon_at(f, s * bx, z)
                rows.append(sculpt(f, lon, z) + skin_normal(f, lon, z) * o)
            P = np.stack(rows, 1).reshape(-1, 3)
            N = np.repeat(np.array([(0.0, 1.0, 0.0)]), len(P), 0)
            faces = outward(P, grid_faces(7, 3), N)
            uv = np.stack([np.tile((0.0, 0.06, 0.12), 7) + 0.3, np.repeat(bx / HAIR_M, 3)], -1)
            h.mesh(P, faces, uv[faces], "hair")
        if f.lash:
            a, b = f.ex - 0.0138, f.ex + 0.0130
            t = np.array((0.16, 0.34, 0.52, 0.70, 0.86, 0.985))
            ax = a + (b - a) * t
            up, _, _ = lid_lines(f, ax)
            lon = lon_at(f, s * ax, up + 0.0004)
            root = sculpt(f, lon, up + 0.0004)
            L = f.lash * np.array((0.45, 0.8, 1.0, 1.15, 1.25, 0.7))
            tip = root + np.stack([s * L * np.linspace(-0.25, 0.9, 6), L * 1.0, L * 0.42], -1)
            P = np.stack([root - (0, 0.0006, 0), tip], 1).reshape(-1, 3)
            faces = outward(P, grid_faces(6, 2), np.repeat(np.array([(0.0, 0.5, -1.0)]), len(P), 0))
            uv = np.stack([np.repeat(t, 2) * 0.4, np.tile((0.0, 0.03), 6)], -1)
            h.mesh(P, faces, uv[faces], "hair")


# --- Assembly of a head

def check_lid_colour(f, h):
    """The rig's blinking lids take their colour from the one skin vertex nearest to a point above each eye (see _build_eyelids
    in firefighter_character_aaa.gd). It has to be plain lid skin: above the crease and below the eyebrow."""
    skin = h._mat("skin")
    pts = {tuple(lp.vert.co): tuple(lp[h.uv].uv) for q in h.bm.faces if q.material_index == skin for lp in q.loops}
    P = np.array(list(pts)) - np.array(tuple(HC))
    up, _, t = lid_lines(f, f.ex)
    crease = float(up) + f.crease * (0.55 + 0.45 * math.sin(PI * float(t)))
    for s in (-1, 1):
        over = (s * f.ex, EYE_Y + EYE_R * 1.045 * 0.75, EYE_Z + EYE_R * 1.045 * 1.15)
        zc = V0 + list(pts.values())[int(((P - over) ** 2).sum(1).argmin())][1] * (V1 - V0)
        if not crease + 0.0010 < zc < brow_foot(f) + 0.0002:
            raise RuntimeError(f"{h.name}: eyelids would be coloured from height {zc:.4f}, outside {crease:.4f}..{brow_foot(f):.4f}")


def sculpt_head(h, f):
    """Face, neck, ears and eyes of `f` into Part h. Returns the meshes that own the face map and a ray-castable skull."""
    face = face_mesh(f)
    h.mesh(*face, "skin")
    skull = BVHTree.FromBMesh(h.bm)
    P, faces, fuv = ear_mesh(f)
    h.mesh(P, faces, fuv, "skin")
    h.mesh(P * (-1, 1, 1), faces[:, ::-1], fuv[:, ::-1], "skin")
    for s in (-1, 1):
        h.mesh(*eye_mesh(f, s), "eye")
    return [face, (P, faces, fuv)], skull


def chin_strap(h, skull, lift=0.0014):
    """Helmet strap: down both cheeks, under the jaw, with its postman's-slide buckle."""
    cs = []
    for k in range(17):
        a = math.radians(-100 + 200 * k / 16)
        o = HC + Vector((0, 0.022 + 0.038 * max(0.0, math.cos(a)) ** 1.5, -0.020))           # in front of the larynx
        d = Vector((math.sin(a), 0, -math.cos(a)))
        hit = skull.ray_cast(o + d * 0.3, -d)
        cs.append((hit[0] + d * lift, d))
    h.strap("black", cs, 0.017, 0.003)
    h.box("plastic", cs[4][0] + cs[4][1] * 0.004, (0.008, 0.022, 0.026), Matrix.Rotation(0.25, 3, "Y"), 0.002)


HERO_FACE = head_spec(tag="firefighter", seed=7, brow_z=0.0206, eye_open=0.90, jaw_w=1.05, chin_w=1.12, cleft=0.5, brow=1.15, stubble=0.5)


def hero_hair(h, f):
    """Regulation cut in two layers: clippered sides and nape, a longer top brushed up and over, loose locks at the edges."""
    hair_shell(h, f, lambda lon, zc, t: 0.0014 + 0.0012 * ss(-0.02, 0.05, zc) + 0.0085 * ss(0.056, 0.100, zc) + 0.0014 * np.sin(lon * 9 + zc * 90) * ss(0.05, 0.09, zc))
    r = rng(f.seed + 5)
    for d in (-168, -150, -132, 132, 150, 168):                                       # nape
        z = float(hairline(f, math.radians(d)))
        lock(h, f, [(d, z + 0.026, 0.0016), (d + r.uniform(-3, 3), z + 0.011, 0.0021), (d + r.uniform(-5, 5), z - 0.0040, 0.0006)], 0.019, 0.0010, r.random())
    for s in (-1, 1):                                                                # sideburns
        for d, z0, z1 in ((80, 0.020, -0.0125), (72, 0.036, 0.0040)):
            lock(h, f, [(s * (d + 5), z0, 0.0017), (s * (d + 2), 0.5 * (z0 + z1), 0.0021), (s * d, z1, 0.0005)], 0.0115, 0.0010, r.random())
    for k, d in enumerate((-44, -35, -26, -17, -8, 1, 10, 19, 28, 37, 46)):              # fringe, swept up towards the right
        z = float(hairline(f, math.radians(d))) + r.uniform(-0.0015, 0.0030)
        a, b = r.uniform(4, 9), r.uniform(0.0055, 0.0095)
        lock(h, f, [(d, z, -0.0004), (d + a * 0.5, z + 0.009, b * 0.62), (d + a, z + 0.021, b), (d + a * 1.5, z + 0.034, b * 0.8)], 0.0185, 0.0022, r.random(), 0.30, 0.10)


def build_head(parts):
    h = Part("Head", HEAD, "Neck", "head", "head")
    h.ao_floor = 0.62
    _, skull = sculpt_head(h, HERO_FACE)
    hero_hair(h, HERO_FACE)
    brows_and_lashes(h, HERO_FACE)
    chin_strap(h, skull)
    check_lid_colour(HERO_FACE, h)
    parts.append(h)


# --- HELMET ---------------------------------------------------------------------------------------------------------

def build_helmet(parts):
    """Cairns N6A Houston: eight-seam leather dome, stitched comb, rolled duck-bill brim, brass eagle and front piece."""
    p = Part("Helmet", HELMET, "Head", "head", "helmet")
    o = Vector((0, 0.002, 1.738))
    RX, RY, RZ = 0.1020, 0.1250, 0.1160

    def dome(th, la, off=0.0):
        c, s = math.cos(la) ** 0.86, math.sin(la)
        fade = (1 - smoothstep(0.95, 1.35, la)) * smoothstep(0.02, 0.16, la)
        rib = max(0.0, math.cos(8 * th)) ** 10 * 0.0046 * fade
        gore = -0.0016 * (0.5 - 0.5 * math.cos(8 * th)) ** 2 * fade
        n = Vector((math.cos(th) / RX, math.sin(th) / RY, 0)).normalized() * math.cos(la) + Vector((0, 0, s))
        return o + Vector((RX * c * math.cos(th), RY * c * math.sin(th), RZ * s)) + n * (rib + gore + off)

    n = 64
    lats = [0, 0.10, 0.26, 0.50, 0.78, 1.08, 1.36]
    ths = [TAU * k / n for k in range(n)]
    p.grid([[dome(t, la) for t in ths] for la in lats], "helmet", [[(4 * k / n, la * 0.5) for k in range(n + 1)] for la in lats], True, o, cap1=True)
    comb = [(0.0, *(dome(FRONT if a > 0 else BACK, PI / 2 - abs(a), 0.003))[1:], 0.0075, 0.0075) for a in np.linspace(0.95, -1.35, 14)]
    p.tube("helmet", comb, 7, 1, ref=(1, 0, 0), power=2.6)

    def brim(th, t):
        s = math.sin(th)
        back, front = max(0.0, -s), max(0.0, s)
        ext = 0.027 + 0.020 * front ** 2 + 0.080 * back ** 2.2
        drop = 0.010 + 0.004 * front + 0.042 * back ** 2
        rad = Vector((RX * math.cos(th), RY * s, 0))
        return o + rad + rad.normalized() * ext * t + Vector((0, 0, 0.002 - drop * max(t, 0.0) ** 1.35 + 0.004 * t * math.cos(2 * th)))
    up = Vector((0, 0, 1))
    m = 40
    bt = [TAU * k / m for k in range(m)]

    def brim_sheet(mat, prof, out):
        p.grid([[brim(t, q) + up * h for t in bt] for q, h in prof], mat, [[(c.x / 0.22, c.y / 0.22) for c in (brim(TAU * k / m, q) for k in range(m + 1))] for q, _ in prof], True, out)
    # Tooled bead inside a rolled, wired edge; underside in black
    brim_sheet("helmet", [(-0.05, 0.001), (0.55, 0.0008), (0.68, 0.0026), (0.80, 0.0012), (0.985, 0.0042), (1.035, 0.0022), (1.030, -0.0025), (0.97, -0.0045)],
               lambda c: Vector((0, 0, 1)) + Vector((c.x, c.y, 0)))
    brim_sheet("liner", [(0.975, -0.0044), (0.55, -0.0040), (-0.10, -0.0040)], lambda c: Vector((0, 0, -1)))
    # Hatband, goggle strap and the liner that closes the underside
    p.grid([[dome(t, la, 0.0025) for t in bt] for la in (0.015, 0.10)], "black", [[(3 * k / m, v) for k in range(m + 1)] for v in (0, 1)], True, o)
    p.grid([[dome(t, la, 0.0066) for t in bt] for la in (0.075, 0.085, 0.215, 0.225)], "black", [[(4 * k / m, v) for k in range(m + 1)] for v in (0, 0.06, 0.94, 1)], True, o)
    p.grid([[o + Vector((RX * q * math.cos(t), RY * q * math.sin(t), -0.003 + h)) for t in bt] for q, h in ((1.0, 0), (0.84, 0.001), (0.80, 0.030))],
           "liner", [[(k / m, i) for k in range(m + 1)] for i in range(3)], True, lambda c: Vector((0, 0, -1)))
    # Nomex ear / neck curtain
    cur, cuv = [], []
    for z, r in ((1.736, 1.0), (1.690, 1.03), (1.640, 1.06), (1.608, 1.09), (1.608, 1.05), (1.690, 0.98)):
        row = []
        for k in range(23):
            th = math.radians(196 + 148 * k / 22)
            wob = 0.0040 * math.sin(9 * th) * (1.736 - z) / 0.1
            lift = 0.022 * (abs(k - 11) / 11) ** 3 * (1.736 - z) / 0.12
            row.append(Vector((math.cos(th) * (0.092 * r + wob), 0.004 + math.sin(th) * (0.112 * r + wob), z + lift)))
        cur.append(row)
        cuv.append([(k / 22, len(cur) / 6) for k in range(23)])
    p.grid(cur, "liner", cuv, False, lambda c: Vector((c.x, c.y, 0)))

    # Front piece: curved leather shield standing off the dome on its brass holder
    def shield(u, v, back=0.0):
        x = (u - 0.5) * 2 * float(shield_half_width(v))
        return Vector((x, 0.151 - 1.5 * x * x - back - 0.026 * v ** 2, 1.738 + SHIELD_H * v))
    vs = [0, 0.05, 0.10, 0.22, 0.35, 0.50, 0.62, 0.72, 0.80, 0.90, 0.96, 1.0]
    us = [0, 0.25, 0.5, 0.75, 1.0]
    p.grid([[shield(u, v) for u in us] for v in vs], "shield", [[(0.5 - shield(u, v).x / SHIELD_W, v) for u in us] for v in vs], False, lambda c: Vector((0, 1, 0.1)))
    p.grid([[shield(u, v, 0.006) for u in us] for v in vs], "liner", [[(u, v) for u in us] for v in vs], False, lambda c: Vector((0, -1, 0)))
    edge = [(0, v) for v in vs] + [(u, 1.0) for u in us[1:-1]] + [(1, v) for v in reversed(vs)]
    p.grid([[shield(u, v) for u, v in edge], [shield(u, v, 0.006) for u, v in edge]], "brass", [[(k / len(edge), i) for k in range(len(edge))] for i in range(2)], False, lambda c: c - Vector((0, 0.145, 1.805)))
    # Brass eagle: ribbed back climbing off the crown, hooked beak over the shield, layered swept wings
    body = [(0, 0.040, 1.850, 0.005, 0.003), (0, 0.062, 1.861, 0.012, 0.008), (0, 0.088, 1.872, 0.0145, 0.0115), (0, 0.108, 1.881, 0.011, 0.0105), (0, 0.122, 1.892, 0.0085, 0.0085), (0, 0.133, 1.900, 0.0092, 0.0085), (0, 0.144, 1.895, 0.0050, 0.0062), (0, 0.151, 1.884, 0.0016, 0.002)]
    p.tube("brass", body, 8, 2, ref=(1, 0, 0))
    for s in (-1, 1):
        for k in range(4):
            a, b = 0.0035 * k, 0.009 * k
            p.tube("brass", [(s * 0.008, 0.104 - b, 1.876 - a, 0.007, 0.0025), (s * 0.026, 0.094 - b, 1.873 - a, 0.008, 0.0022), (s * (0.050 - 0.005 * k), 0.070 - b, 1.853 - 2.1 * a, 0.002, 0.001)], 5, 1, ref=(0, 1, 0))
    p.box("brass", (0, 0.124, 1.812), (0.014, 0.012, 0.110), Matrix.Rotation(0.18, 3, "X"), 0.002)
    # Lime-yellow reflective tetrahedrons between the seams
    for deg in (22.5, 157.5, 202.5, 247.5, 292.5, 337.5):
        a = math.radians(deg)
        tet = [[dome(a + (u - 0.5) * 0.50 * (1 - 0.62 * v), 0.25 + 0.36 * v, 0.0030) for u in (0, 0.25, 0.5, 0.75, 1)] for v in (0, 0.5, 1)]
        p.grid(tet, "lime", [[(u, v) for u in range(5)] for v in range(3)], False, o)
    # Flip-down Bourkes either side of the shield
    for s in (-1, 1):
        fr = [[], []]
        for i, v in enumerate((0, 1)):
            for u in np.linspace(0, 1, 7):
                th = FRONT - s * (0.42 + 0.50 * u)
                fr[i].append(brim(th, 0.80) + up * (0.008 + 0.046 * v) + Vector((math.cos(th), math.sin(th), 0)) * (0.004 + 0.012 * v))
        outward = lambda c: Vector((c.x, c.y, 0))
        uv = [[(u / 6, v) for u in range(7)] for v in range(2)]
        p.grid(fr, "lens", uv, False, outward)
        p.grid([[q - Vector((q.x, q.y, 0)).normalized() * 0.002 for q in r] for r in fr], "lens", uv, False, lambda c: -outward(c))
        loop = fr[0] + fr[1][::-1] + fr[0][:1]
        p.tube("plastic", [(*q, 0.0026) for q in loop], 5, 1)
        p.capsule("brass", fr[0][0] - up * 0.006, fr[0][0] + up * 0.008, 0.0048, 7)
    p.ring("brass", brim(BACK, 0.86) + up * 0.006, (0, 0.2, 1), 0.009, 0.0022, 12, 5)      # hanging ring
    parts.append(p)


# --- LIMBS ----------------------------------------------------------------------------------------------------------

def build_arm(parts):
    a = Part("UpperArmR", SHOULDER, "ShoulderR", "armR")
    a.shell(UPPER, "cloth", 1.140, 1.420, 15, 20, bot="ball", top="cap", dense=(1.19, 1.42))
    a.band(UPPER, 1.285, 0.060, 20)
    a.pleats(UPPER, "cloth", BACK - 1.05, BACK + 1.05, 1.158, 1.232, 3, 0.0085)                     # action bellows above the elbow
    f = Part("ForearmR", ELBOW, "ElbowR", "armR")
    f.shell(FORE, "cloth", 0.890, 1.134, 12, 20, bot="hem", top="ball", lip=0.003, dense=(1.095,))
    f.patch(FORE, "black", BACK - 0.90, BACK + 0.90, 1.036, 1.146, 0.010, 5, 4, bulge=0.005)   # padded elbow
    f.pleats(FORE, "cloth", BACK - 1.05, BACK + 1.05, 0.984, 1.036, 2, 0.0085)
    f.band(FORE, 0.944, 0.064, 20)
    f.band(FORE, 0.900, 0.020, 20, "black", 0.004)
    parts += [a, f, build_hand("HandR", "turnout")]


def build_hand(name, sheet):
    """Hand closed round a 38 mm grip channel that runs fore-aft through SOCKET: structural glove or bare skin.
    Thumb and four fingers, each with three phalanges, knuckle swell and a rounded tip."""
    bare = sheet == "uniform"
    h = Part(name, WRIST, "ForearmR", "armR", sheet)
    wx, wy, wz = WRIST
    c = Vector(SOCKET)
    k = 0.84 if bare else 1.0                                                                 # skin vs glove bulk
    mat = "skin" if bare else "glove"
    at = lambda x, y, z: Vector((wx + x, wy + y, wz + z))
    if bare:
        h.tube(mat, [(wx, wy, wz + 0.050, 0.027, 0.032), (wx, wy, wz + 0.010, 0.0255, 0.031), (wx, wy, wz - 0.010, 0.026, 0.034)], 14, 2, ref=(1, 0, 0))
    else:
        # Rib-knit Nomex wristlet inside a flared leather gauntlet with webbing binding and pull loop
        rib = [(wx, wy, wz + 0.064 - 0.0052 * i, 0.0375 + 0.0016 * (i % 2), 0.0405 + 0.0016 * (i % 2)) for i in range(9)]
        h.tube("black", rib, 14, 1, ref=(1, 0, 0))
        h.tube(mat, [(wx, wy, wz + 0.024, 0.0475, 0.0505), (wx, wy, wz + 0.014, 0.0480, 0.0510), (wx, wy, wz - 0.004, 0.0400, 0.0455), (wx, wy, wz - 0.020, 0.0330, 0.0440)], 16, 1, ref=(1, 0, 0))
        h.tube("black", [(wx, wy, wz + 0.027, 0.0485, 0.0515), (wx, wy, wz + 0.018, 0.0492, 0.0522)], 16, 1, ref=(1, 0, 0), cap=False)
        h.tube("black", [(wx, wy, wz - 0.002, 0.0415, 0.0475), (wx, wy, wz - 0.011, 0.0385, 0.0470)], 16, 1, ref=(1, 0, 0), cap=False)
        h.strap("black", [(at(-0.010, -0.048, 0.016), (0, -1, 0)), (at(-0.010, -0.066, -0.004), (0, -1, 0.3)), (at(-0.010, -0.046, -0.022), (0, -1, 0))], 0.014, 0.003)
    palm = [(wx, wy, wz + 0.004, 0.031 * k, 0.041 * k), (wx + 0.001, wy + 0.002, wz - 0.020, 0.0275 * k, 0.0435 * k), (wx + 0.006, wy + 0.003, wz - 0.048, 0.0210 * k, 0.050 * (k + 0.06 * bare)),
            (wx + 0.009, wy + 0.002, wz - 0.070, 0.0185 * k, 0.052 * (k + 0.08 * bare)), (wx + 0.008, wy, wz - 0.086, 0.0150 * k, 0.049 * (k + 0.08 * bare))]
    h.tube(mat, palm, 12, 2, ref=(1, 0, 0), power=2.5)
    if not bare:                                                                              # thermal panel on the back of the hand
        h.tube("black", [(wx + 0.0275, wy, wz - 0.012, 0.003, 0.020), (wx + 0.0265, wy, wz - 0.026, 0.006, 0.027), (wx + 0.0255, wy, wz - 0.040, 0.006, 0.030), (wx + 0.0240, wy, wz - 0.049, 0.003, 0.026)], 6, 1, ref=(1, 0, 0), power=3)
    R = 0.0315 - 0.003 * bare
    # Share of the curl, radius factor: MCP knuckle, proximal, PIP knuckle, middle, DIP knuckle, pad, tip
    shape = ((0.00, 1.07), (0.16, 0.97), (0.31, 0.96), (0.40, 1.11), (0.49, 0.97), (0.62, 0.93), (0.70, 1.05), (0.78, 0.92), (0.90, 0.94), (0.97, 0.72), (1.00, 0.34))
    for y, r, reach in ((0.038, 0.0130, 196), (0.0125, 0.0138, 206), (-0.0135, 0.0132, 204), (-0.0380, 0.0118, 190)):
        y *= 0.86 if bare else 1.0
        curl = lambda q, out=0.0, dy=0.0: (c.x + math.cos(math.radians(12 - (reach + 12) * q)) * (R + out), c.y + y + dy, c.z + math.sin(math.radians(12 - (reach + 12) * q)) * (R + out))
        pts = [(wx + 0.012, c.y + y * 0.95, wz - 0.060, r * 0.9 * k)] + [(*curl(q), r * k * f) for q, f in shape]
        h.tube(mat, pts, 8, 1, ref=(0, 1, 0), power=2.0 if bare else 2.35)
        if bare:
            continue
        # Raised knuckle cap over the MCP joint, a reinforcement along the finger back, and the welted side seams
        h.tube("black", [(wx + 0.0215, c.y + y * 0.95, wz - 0.050, 0.0030, r * 0.55), (wx + 0.0285, c.y + y * 0.97, wz - 0.060, 0.0060, r * 0.86), (wx + 0.0290, c.y + y * 0.98, wz - 0.072, 0.0060, r * 0.86), (wx + 0.0235, c.y + y, wz - 0.083, 0.0030, r * 0.55)], 6, 1, ref=(1, 0, 0), power=2.6)
        pad = []
        for q, o in ((0.16, 0.86), (0.235, 0.80), (0.31, 0.86)):
            a = math.radians(12 - (reach + 12) * q)
            pad.append((Vector(curl(q, r * o)), Vector((math.cos(a), 0, math.sin(a)))))
        h.strap("black", pad, r * 1.25, 0.0026)
        for sd in (-1, 1):
            h.tube(mat, [(*curl(q, 0.0, sd * r * f * 0.97), 0.0013) for q, f in ((0.10, 1.0), (0.31, 0.96), (0.40, 1.09), (0.52, 0.96), (0.70, 1.04), (0.90, 0.93))], 3, 1)
    b = 0.9 if bare else 1.0
    thumb = [(wx - 0.006, wy + 0.020, wz - 0.020, 0.0185 * k), (wx - 0.022, wy + 0.044 * b, wz - 0.040, 0.0176 * k), (wx - 0.033, wy + 0.048 * b, wz - 0.050, 0.0150 * k), (wx - 0.042, wy + 0.050 * b, wz - 0.058, 0.0162 * k),
             (wx - 0.050, wy + 0.047 * b, wz - 0.068, 0.0142 * k), (wx - 0.056, wy + 0.041, wz - 0.078, 0.0149 * k), (wx - 0.060, wy + 0.033, wz - 0.090, 0.0128 * k), (wx - 0.061, wy + 0.028, wz - 0.097, 0.0060 * k)]
    h.tube(mat, thumb, 10, 2)
    if not bare:
        h.strap("black", [(at(-0.036, 0.063, -0.047), (-0.35, 0.9, 0.25)), (at(-0.047, 0.0655, -0.058), (-0.5, 0.85, 0.15)), (at(-0.0615, 0.0565, -0.070), (-0.75, 0.65, 0.1))], 0.017, 0.0026)
    return h


def build_leg(parts):
    t = Part("ThighR", HIP, "HipR", "legR")
    t.shell(THIGH, "cloth", 0.495, 0.872, 15, 22, bot="ball", top="ball", dense=(0.55, 0.80))
    t.patch(THIGH, "cloth", -0.66, 0.56, 0.592, 0.742, 0.012, 3, 2, bulge=0.003)                # bellows cargo pocket
    t.patch(THIGH, "cloth", -0.58, 0.48, 0.600, 0.738, 0.023, 4, 3, bulge=0.006)
    t.patch(THIGH, "cloth", -0.70, 0.60, 0.706, 0.760, 0.030, 5, 2, bulge=0.002)
    for a in (-0.34, 0.24):
        t.patch(THIGH, "black", a - 0.09, a + 0.09, 0.688, 0.730, 0.034, 2, 2)
    t.pleats(THIGH, "cloth", FRONT - 1.05, FRONT + 1.05, 0.498, 0.580, 3, 0.0105)                   # bellows above the kneecap
    s = Part("ShinR", KNEE, "KneeR", "legR")
    s.shell(SHIN, "cloth", 0.112, 0.492, 17, 22, bot="hem", top="ball", lip=0.004, seal=True, dense=(0.45, 0.30))
    s.patch(SHIN, "black", FRONT - 0.98, FRONT + 0.98, 0.362, 0.512, 0.011, 6, 4, bulge=0.004)  # knee reinforcement
    for k in range(3):                                                                           # quilted silicone pads
        z = 0.384 + 0.040 * k
        s.patch(SHIN, "black", FRONT - 0.66, FRONT + 0.66, z, z + 0.034, 0.019, 4, 2, bulge=0.005)
    s.pleats(SHIN, "cloth", FRONT - 1.05, FRONT + 1.05, 0.290, 0.360, 3, 0.0095)                    # and below it
    s.band(SHIN, 0.214, 0.076, 22)
    s.band(SHIN, 0.124, 0.026, 22, "black", 0.004)
    parts += [t, s, build_boot("BootR", "turnout")]


def build_boot(name, sheet):
    """Bunker boot (vulcanised rubber, yellow toe cap stripe, heel trim and welt) or polished lace-up station boot.
    Lowest lug at z = 0."""
    duty = sheet == "uniform"
    b = Part(name, ANKLE, "AnkleR", "legR", sheet)
    ax, ay, _ = ANKLE
    upper, sole = ("leather", "sole") if duty else ("rubber", "rubber")
    w = 0.94 if duty else 1.06
    if duty:
        b.tube(upper, [(ax, ay - 0.004, 0.215, 0.046, 0.053), (ax, ay - 0.005, 0.170, 0.045, 0.053), (ax, ay - 0.006, 0.120, 0.044, 0.056), (ax, ay - 0.004, 0.080, 0.042, 0.062)], 16, 2, ref=(1, 0, 0))
        b.tube("lace", [(ax, ay - 0.004, 0.220, 0.048, 0.055), (ax, ay - 0.004, 0.208, 0.049, 0.056)], 18, 1, ref=(1, 0, 0))             # padded collar
    else:
        b.tube(upper, [(ax, ay - 0.002, 0.176, 0.030, 0.034), (ax, ay - 0.003, 0.160, 0.052, 0.058), (ax, ay - 0.005, 0.120, 0.061, 0.069)], 18, 1, ref=(1, 0, 0))   # domed about the ankle so it never breaks the cuff
    half = lambda t: w * float(np.interp(t, [0, 0.04, 0.12, 0.25, 0.42, 0.58, 0.74, 0.86, 0.94, 0.98, 1.0], [0.018, 0.030, 0.0400, 0.0425, 0.0390, 0.0440, 0.0520, 0.0500, 0.0385, 0.0240, 0.012]))
    y0, y1 = -0.100, 0.202
    curve = lambda t: ax + 0.006 * smoothstep(0.35, 0.9, t) - 0.004

    def outline(n, grow=0.0):
        """Closed footprint, heel to toe up the outside and back down the inside."""
        ts = [0.5 - 0.5 * math.cos(PI * k / (n // 2)) for k in range(n // 2 + 1)]
        L, M = y1 - y0, 0.5 * (y0 + y1)
        pt = lambda t, s: Vector((curve(t) + s * (half(t) + grow), M + (y0 + L * t - M) * (1 + 2 * grow / L), 0))
        return [pt(t, 1) for t in ts] + [pt(t, -1) for t in reversed(ts[1:-1])]
    n = 24
    base = outline(n)
    cen = sum(base, Vector()) / n
    top = [0.120, 0.135, 0.132, 0.106, 0.080, 0.068, 0.046] if duty else [0.150, 0.158, 0.146, 0.114, 0.092, 0.084, 0.058]
    H = lambda y: float(np.interp(y, [-0.10, -0.03, 0.02, 0.07, 0.12, 0.17, 0.205], top))
    grid, uv = [], []
    for i, (q, zf) in enumerate(((1.0, 0.0), (1.02, 0.18), (1.015, 0.36), (0.97, 0.54), (0.88, 0.71), (0.70, 0.87), (0.32, 0.985))):
        row = []
        for p in base:
            y = cen.y + (p.y - cen.y) * (1 - (1 - q) * (0.55 if p.y > cen.y else 0.30))
            row.append(Vector((curve((y - y0) / (y1 - y0)) + (p.x - curve((p.y - y0) / (y1 - y0))) * q, y, 0.034 + (H(y) - 0.034) * zf)))
        grid.append(row)
        uv.append([(k / n * 2, i * 0.02) for k in range(n + 1)])
    b.grid(grid, upper, uv, True, cen + Vector((0, 0, 0.05)), cap1=True)

    def wrap(mat, keep, lo, hi, off):
        """Raised rubber strip following the upper between two heights (row fractions)."""
        ks = [k for k in range(n) if keep(base[k].y)]
        end = 1 if base[ks[0]].y > cen.y else -1                                                 # toe or heel
        mid = Vector((ax, sum(base[k].y for k in ks) / len(ks) - 0.05 * end, 0))
        ks.sort(key=lambda k: math.atan2(base[k].x - ax, (base[k].y - mid.y) * end))
        at = lambda k, r: grid[int(r)][k].lerp(grid[int(r) + 1][k], r - int(r))
        out = lambda k: Vector((base[k].x - mid.x, base[k].y - mid.y, 0)).normalized()
        b.grid([[at(k, r) + out(k) * o for k in ks] for r, o in ((lo, -0.001), (lo + 0.08, off), (hi - 0.08, off), (hi, -0.001))], mat,
               [[(i / len(ks), v) for i in range(len(ks))] for v in (0, 0.1, 0.9, 1)], False, mid + Vector((0, 0, 0.05)))
    if duty:
        wrap(upper, lambda y: y > 0.110, 0.1, 4.3, 0.0016)                                       # toe cap seam
        for i in range(6):                                                                       # laces over the tongue
            t = i / 5
            q = Vector((ax, 0.098 - 0.050 * t - 0.012 * t * t, 0.098 + 0.098 * t))
            for s in (-1, 1):
                b.tube("lace", [(*(q + Vector((s * 0.019, -0.006, 0.006))), 0.0024), (*(q + Vector((-s * 0.019, -0.002, -0.006))), 0.0024)], 4, 1)
        b.tube(upper, [(ax, 0.110, 0.088, 0.018, 0.005), (ax, 0.078, 0.112, 0.022, 0.006), (ax, 0.053, 0.150, 0.023, 0.006), (ax, 0.046, 0.205, 0.024, 0.006)], 8, 2, ref=(1, 0, 0), power=3)
    else:
        wrap("rubber", lambda y: y > 0.085, 0.05, 1.5, 0.0045)                                   # toe bumper
        wrap("yellow", lambda y: y > 0.085, 1.5, 2.5, 0.0050)                                    # yellow toe cap stripe
        wrap("rubber", lambda y: y > 0.105, 2.5, 4.2, 0.0030)
        wrap("yellow", lambda y: y < -0.055, 0.9, 2.0, 0.0045)                                   # heel trim
        for i in range(3):                                                                       # moulded instep ribs
            y = 0.050 + 0.020 * i
            b.tube("rubber", [(ax - 0.030, y, H(y) - 0.020, 0.0035), (ax - 0.013, y + 0.003, H(y) - 0.002, 0.0040), (ax + 0.013, y + 0.003, H(y) - 0.002, 0.0040), (ax + 0.030, y, H(y) - 0.020, 0.0035)], 4, 1)
    for mat, g0, za, zb in (((sole, 0.0035, 0.012, 0.036),) if duty else (("yellow", 0.0055, 0.030, 0.038), ("rubber", 0.0065, 0.012, 0.031))):
        o = outline(n, g0)
        b.grid([[Vector((p.x, p.y, z)) + (p - cen).normalized() * e for p in o] for z, e in ((za, -0.004), (za + 0.001, 0), (zb - 0.001, 0), (zb, -0.004))],
               mat, [[(k / n * 2, v * 0.02) for k in range(n + 1)] for v in range(4)], True, cen + Vector((0, 0, 0.5 * (za + zb))), cap0=True, cap1=True)
    for i in range(9):                                                                           # chevron lugs, arch left clear
        t = 0.055 + 0.105 * i
        if 0.34 < t < 0.50:
            continue
        for s in (-1, 1):
            hw = half(t) * 0.96 + 0.003
            b.box(sole, (curve(t) + s * hw * 0.54, y0 + (y1 - y0) * t, 0.0075), (hw * 0.90, 0.019, 0.015), Matrix.Rotation(s * 0.22, 3, "Z"), 0)
    return b


# =============================================================================
# 5. STATION UNIFORM
# =============================================================================

U_SHIRT = Surf([(0, 0.000, 0.960, 0.140, 0.098), (0, 0.000, 1.000, 0.149, 0.109), (0, 0.000, 1.060, 0.147, 0.109), (0, 0.001, 1.130, 0.152, 0.112), (0, 0.003, 1.210, 0.165, 0.120), (0, 0.004, 1.290, 0.177, 0.127),
                (0, 0.003, 1.360, 0.183, 0.128), (0, -0.002, 1.408, 0.182, 0.119), (0, -0.007, 1.440, 0.169, 0.104), (0, -0.011, 1.471, 0.133, 0.088), (0, -0.013, 1.496, 0.091, 0.076), (0, -0.013, 1.510, 0.070, 0.070)],
               2.3, drape([(1.075, 0.0060, FRONT), (1.075, 0.0055, BACK), (1.345, 0.0035, 0.0), (1.345, 0.0035, PI)], 0.0026, 31))
U_SEAT = Surf([(0, -0.008, 0.795, 0.048, 0.058), (0, -0.011, 0.838, 0.126, 0.086), (0, -0.011, 0.885, 0.174, 0.103), (0, -0.007, 0.930, 0.175, 0.113), (0, -0.002, 0.985, 0.160, 0.112), (0, 0.000, 1.030, 0.149, 0.109)],
              2.2, drape([(0.865, 0.0035, FRONT)], 0.0022, 33))
U_THIGH = Surf([(0.104, 0.004, 0.470, 0.063, 0.067), (0.104, 0.006, 0.540, 0.066, 0.071), (0.103, 0.004, 0.680, 0.075, 0.083), (0.101, 0.000, 0.810, 0.080, 0.096), (0.099, 0.003, 0.900, 0.075, 0.098)],
               2.05, drape([(0.545, 0.0055, BACK), (0.815, 0.0055, FRONT)], 0.0028, 35, press=0.0035))
U_SHIN = Surf([(0.108, -0.004, 0.110, 0.063, 0.071), (0.108, -0.006, 0.180, 0.060, 0.068), (0.107, -0.011, 0.310, 0.061, 0.071), (0.105, -0.003, 0.420, 0.060, 0.066), (0.104, 0.003, 0.510, 0.062, 0.066)],
              2.05, drape([(0.455, 0.0050, BACK)], 0.0024, 37, stack=(0.13, 0.25, 0.0050), press=0.0035))
U_UPPER = Surf([(0.232, -0.006, 1.120, 0.046, 0.050), (0.231, -0.006, 1.180, 0.049, 0.053), (0.227, -0.005, 1.260, 0.054, 0.060), (0.219, -0.005, 1.320, 0.056, 0.064), (0.209, -0.006, 1.360, 0.053, 0.062), (0.200, -0.007, 1.389, 0.045, 0.055), (0.191, -0.008, 1.409, 0.032, 0.042), (0.184, -0.009, 1.419, 0.012, 0.018)],
               2.0, drape([(1.180, 0.0050, FRONT)], 0.0018, 39))
U_FORE = Surf([(0.234, 0.002, 0.884, 0.037, 0.041), (0.234, 0.001, 0.950, 0.040, 0.044), (0.233, -0.003, 1.060, 0.049, 0.052), (0.232, -0.006, 1.150, 0.046, 0.050)],
              2.0, drape([(1.095, 0.0050, FRONT)], 0.0024, 41, stack=(0.93, 1.02, 0.0036)))
U_SHIRT.flats += [(1.365, 0.045)]
U_UPPER.flats += [(1.300, 0.045)]
U_FORE.flats += [(0.905, 0.018)]


def medal(p, mat, c, normal, R, n=48):
    """Die-struck Maltese badge: domed plate cut to the outline of paint_badge()."""
    q = Vector(normal).to_track_quat("Z", "Y")

    def edge(t):
        a = ((t + PI / 4) % (PI / 2)) - PI / 4
        r = 0.05
        while r < 1.1 and min(0.13 + 0.44 * max(r * math.cos(a), 0) ** 1.4 - abs(math.sin(a)) * r, 1 - r * math.cos(a) - 0.13 * math.exp(-(math.sin(a) * r / 0.10) ** 2)) > 0:
            r += 0.01
        return r
    rim = [edge(TAU * k / n) for k in range(n)]
    pts, uvs = [], []
    for f, z in ((1.0, -0.002), (1.0, 0.0022), (0.93, 0.0032), (0.55, 0.0045), (0.25, 0.0060)):
        ring = [(math.cos(TAU * k / n) * max(r * f, 0.0), math.sin(TAU * k / n) * max(r * f, 0.0)) for k, r in enumerate(rim)]
        pts.append([Vector(c) + q @ Vector((x * R, y * R, z)) for x, y in ring])
        uvs.append([(0.5 + x * 0.49, 0.5 + y * 0.49) for x, y in ring + ring[:1]])
    p.grid(pts, mat, uvs, True, lambda _: Vector(normal), cap1=True)


def build_uniform():
    parts, s = [], U_SHIRT
    c = Part("Uni_Chest", CHEST, None, "torso", "uniform")
    c.shell(s, "cloth", 1.190, 1.510, 14, 32, dense=(1.345, 1.43))
    for q in both((0.168, -0.008, 1.378)):
        socket_ball(c, "cloth", q, 0.052)
    throat(c, "skin", None)
    tee = [(math.cos(a) * 0.0645, -0.014 + math.sin(a) * 0.0675, 1.512 - 0.016 * max(0.0, math.sin(a)), 0.0055) for a in np.linspace(0, TAU, 21)]
    c.tube("tee", tee, 5, 1, cap=False)                                                       # navy crew-neck tee at the open collar
    # Leaf collar: stand, roll, and a fall that ends in two points
    col, uvs = [], []
    for i, (r, z) in enumerate(((0.0700, 1.496), (0.0680, 1.522), (0.0690, 1.543), (0.0740, 1.547), (0.0800, 1.537), (0.0885, 1.516), (0.0960, 1.494))):
        row = []
        for j in range(27):
            t = j / 26
            th = FRONT + 0.30 + (TAU - 0.60) * t
            fr = max(0.0, math.sin(th))
            point = (max(0.0, 1 - min(t, 1 - t) / 0.13)) ** 1.4 * max(0, i - 3) / 3
            row.append(Vector((math.cos(th) * (r + 0.006 * point), -0.013 + math.sin(th) * (r + 0.004 + 0.016 * point), z - 0.016 * fr - 0.030 * point)))
        col.append(row)
        uvs.append([(j / 26 * 1.3, i * 0.012 / SHEET_M) for j in range(27)])
    c.grid(col, "cloth", uvs, False, lambda q: Vector((q.x, q.y + 0.013, 0.02)) * (1 if math.hypot(q.x, q.y + 0.013) > 0.0735 else -0.2))
    c.grid([[q - Vector((q.x, q.y + 0.013, 0)).normalized() * 0.0025 for q in r] for r in col[3:]], "cloth", uvs[3:], False, lambda q: -Vector((q.x, q.y + 0.013, 0)))
    c.patch(s, "cloth", FRONT - 0.13, FRONT + 0.13, 1.190, 1.484, 0.0040, 2, 9, edge=0.10)   # placket
    for z in (1.205, 1.265, 1.325, 1.385, 1.440):
        c.lathe("plastic", [(0.0062, 0), (0.0062, 0.0022), (0.0045, 0.0030), (0.0, 0.0022)], s.P(FRONT, z, 0.0042), s.N(FRONT, z), 10)
    for k in (-1, 1):
        a = FRONT + k * 0.66
        c.patch(s, "cloth", a - 0.30, a + 0.30, 1.272, 1.376, 0.0055, 4, 3, bulge=0.003)        # pleated pocket
        c.patch(s, "cloth", a - 0.045, a + 0.045, 1.276, 1.360, 0.0085, 2, 4)
        c.patch(s, "cloth", a - 0.33, a + 0.33, 1.346, 1.384, 0.0095, 4, 2)                     # flap
        c.lathe("plastic", [(0.0055, 0), (0.0055, 0.002), (0.0, 0.0024)], s.P(a, 1.356, 0.0095), s.N(a, 1.356), 9)
    medal(c, "badge", s.P(FRONT + 0.66, 1.412, 0.0035), s.N(FRONT + 0.66, 1.412), 0.031)         # wearer's left breast
    c.patch(s, "plate", FRONT - 0.66 - 0.235, FRONT - 0.66 + 0.235, 1.394, 1.411, 0.0045, 3, 2, uv01=True, edge=0.05)
    for a in (0.0, PI):
        c.patch(s, "cloth", a - 0.17, a + 0.17, 1.424, 1.486, 0.0085, 2, 4)                     # epaulettes
        c.lathe("brass", [(0.0055, 0), (0.0050, 0.003), (0.0, 0.0035)], s.P(a, 1.474, 0.0085), s.N(a, 1.474), 9)
    parts.append(c)

    b = Part("Uni_Spine", SPINE, None, "torso", "uniform")
    b.shell(s, "cloth", 0.965, 1.190, 10, 32, top="tuck", dense=(1.075,))
    b.patch(s, "cloth", FRONT - 0.13, FRONT + 0.13, 1.000, 1.196, 0.0040, 2, 6, edge=0.10)
    for z in (1.085, 1.145):
        b.lathe("plastic", [(0.0062, 0), (0.0062, 0.0022), (0.0045, 0.0030), (0.0, 0.0022)], s.P(FRONT, z, 0.0032), s.N(FRONT, z), 10)
    parts.append(b)

    p = Part("Uni_Pelvis", PELVIS, None, "torso", "uniform")
    p.shell(U_SEAT, "pants", 0.800, 1.024, 9, 28, bot="ball", dense=(0.865,))
    for q in both((0.100, -0.003, 0.898)):
        socket_ball(p, "pants", q, 0.076)
    p.patch(U_SEAT, "pants", FRONT - 0.15, FRONT + 0.10, 0.850, 1.012, 0.0035, 3, 5)             # fly
    for a in (BACK - 0.55, BACK + 0.55):
        p.patch(U_SEAT, "pants", a - 0.27, a + 0.27, 0.880, 0.985, 0.0035, 5, 4)                 # hip pockets
        p.patch(U_SEAT, "pants", a - 0.29, a + 0.29, 0.960, 0.992, 0.0070, 5, 2)
    p.band(s, 1.018, 0.042, 32, "leather", 0.0095)                                             # polished duty belt: worn on the trousers, so the shirt bends out of it
    for a in (0.55, 1.05, PI - 1.05, PI - 0.55, BACK - 0.5, BACK + 0.5):
        p.patch(s, "leather", a - 0.045, a + 0.045, 0.994, 1.042, 0.0135, 2, 3)                # keepers
    k = s.P(FRONT, 1.018, 0.012)
    p.box("steel", k, (0.062, 0.007, 0.046), bevel=0.003)
    medal(p, "badge", k + Vector((0, 0.0045, 0)), (0, 1, 0), 0.019, 32)
    q = s.P(PI - 0.30, 1.016, 0.022)                                                           # glove pouch and key ring
    p.box("leather", q, (0.030, 0.062, 0.070), Matrix.Rotation(-0.25, 3, "Z"), 0.007)
    p.ring("steel", s.P(0.62, 0.985, 0.016), s.N(0.62, 1.018), 0.014, 0.0018, 12, 4)
    parts.append(p)

    right = []
    u = Part("Uni_UpperArmR", SHOULDER, None, "armR", "uniform")
    u.shell(U_UPPER, "cloth", 1.140, 1.419, 14, 20, bot="ball", top="cap", dense=(1.18, 1.41))
    u.patch(U_UPPER, "patch", -0.60, 0.60, 1.258, 1.340, 0.0030, 6, 4, uv01=True, edge=0.05)
    f = Part("Uni_ForearmR", ELBOW, None, "armR", "uniform")
    f.shell(U_FORE, "cloth", 0.898, 1.134, 11, 20, bot="hem", top="ball", lip=0.002, dense=(1.095,))
    f.band(U_FORE, 0.916, 0.042, 20, "cloth", 0.0035)                                            # buttoned cuff
    f.lathe("plastic", [(0.0050, 0), (0.0050, 0.002), (0.0, 0.0024)], U_FORE.P(BACK + 0.5, 0.914, 0.0035), U_FORE.N(BACK + 0.5, 0.914), 8)
    h = build_hand("Uni_HandR", "uniform")
    t = Part("Uni_ThighR", HIP, None, "legR", "uniform")
    t.shell(U_THIGH, "pants", 0.495, 0.874, 14, 22, bot="ball", top="ball", dense=(0.55, 0.81))
    t.patch(U_THIGH, "pants", -0.66, 0.56, 0.600, 0.735, 0.011, 4, 3, bulge=0.003)               # EMS cargo pocket
    t.patch(U_THIGH, "pants", -0.70, 0.60, 0.704, 0.745, 0.016, 5, 2)
    t.lathe("plastic", [(0.0055, 0), (0.0055, 0.002), (0.0, 0.0024)], U_THIGH.P(-0.05, 0.716, 0.016), U_THIGH.N(-0.05, 0.716), 8)
    n = Part("Uni_ShinR", KNEE, None, "legR", "uniform")
    n.shell(U_SHIN, "pants", 0.116, 0.492, 14, 22, bot="hem", top="ball", lip=0.002, seal=True, dense=(0.45, 0.19))
    right += [u, f, h, t, n, build_boot("Uni_BootR", "uniform")]
    for r in right:
        r.parent = None
        left = mirrored(r, r.name[:-1] + "L", None, r.group[:-1] + "L", mx(r.pivot))
        if left.name == "Uni_ForearmL":                                                        # wristwatch, left arm only
            w = Vector((-0.234, 0.002, 0.892))
            left.tube("lace", [(w.x, w.y, w.z + 0.009, 0.0300, 0.0345), (w.x, w.y, w.z - 0.009, 0.0295, 0.0345)], 16, 1, ref=(1, 0, 0))
            left.box("plastic", w + Vector((-0.032, 0, 0)), (0.009, 0.030, 0.030), bevel=0.003)
            left.patch(Surf([(w.x, w.y, 0.87, 0.0375, 0.0375), (w.x, w.y, 0.91, 0.0375, 0.0375)]), "dial", PI - 0.30, PI + 0.30, w.z - 0.011, w.z + 0.011, 0.0005, 2, 2, uv01=True)
        parts += [r, left]
    return parts


# =============================================================================
# 6. ASSEMBLY
# =============================================================================

def build_hero():
    """Returns (parts, joints) with joints as [(name, position, parent)] for every node that has no mesh."""
    parts, right = [], []
    build_pelvis(parts)
    coat = build_chest(parts)
    build_scba(parts, coat)
    build_head(parts)
    build_helmet(parts)
    build_arm(right)
    build_leg(right)
    for p in right:
        L = lambda s: s[:-1] + "L"
        parts += [p, mirrored(p, L(p.name), L(p.parent), p.group[:-1] + "L", mx(p.pivot))]
    joints = [("Spine", Vector(SPINE), "Pelvis"), ("Neck", Vector(NECK), "Chest"), ("PASS_LED", Vector(LED), "SCBA_Pack")]
    for name, pos, parent in (("Hip", HIP, "Pelvis"), ("Knee", KNEE, "Thigh"), ("Ankle", ANKLE, "Shin"), ("Shoulder", SHOULDER, "Chest"), ("Elbow", ELBOW, "UpperArm"), ("ToolSocket", SOCKET, "Hand")):
        for s in "RL":
            joints.append((name + s, Vector(pos if s == "R" else mx(pos)), parent + (s if parent not in ("Pelvis", "Chest") else "")))
    return parts, joints


def assemble(parts, joints, mats, dirty):
    """Turn parts into objects. One mesh per node, one surface per glTF material. Returns (pivots, parent_of)."""
    for p in parts:
        p.finish_mesh()
    bake_vertex_colour(parts, dirty)
    scene = bpy.context.scene.collection
    objs, pivots, parent_of = {}, {}, {}
    if joints:
        objs["Root"], pivots["Root"] = bpy.data.objects.new("Root", None), Vector()
        scene.objects.link(objs["Root"])
    for p in parts:
        surf = []
        for f in p.bm.faces:
            name = resolve(p.sheet, p.mats[f.material_index])[0]
            if name not in surf:
                surf.append(name)
            f.material_index = surf.index(name)
        bmesh.ops.translate(p.bm, verts=p.bm.verts, vec=-p.pivot)
        stow = [i for i, v in enumerate(p.bm.verts) if v[p.stow] == 1]
        p.bm.verts.layers.int.remove(p.stow)
        me = bpy.data.meshes.new(p.name)
        p.bm.to_mesh(me)
        p.bm.free()
        for name in surf:
            me.materials.append(mats[name])
        me.color_attributes.active_color_index = 0
        me.color_attributes.render_color_index = 0
        ob = bpy.data.objects.new(p.name, me)
        scene.objects.link(ob)
        if stow:
            ob.shape_key_add(name="Basis")
            key = ob.shape_key_add(name="mask_on_face")
            for i in stow:
                key.data[i].co = (0, -0.06, 0.05)                 # a point buried in the bottle
            key.value = 0.0
        objs[p.name], pivots[p.name], parent_of[p.name] = ob, p.pivot, p.parent
    for name, pos, parent in joints:
        ob = bpy.data.objects.new(name, None)
        ob.empty_display_size = 0.05
        scene.objects.link(ob)
        objs[name], pivots[name], parent_of[name] = ob, pos, parent
        if name.startswith("ToolSocket"):
            ob.rotation_euler.x = -PI / 2
    for name, par in parent_of.items():
        if par:
            objs[name].parent = objs[par]
        objs[name].location = pivots[name] - (pivots[par] if par else Vector())
    return pivots, parent_of


def bake_vertex_colour(parts, dirty=True):
    """Ray-traced AO inside each limb group, then (turnouts only) soot and road grime, stored as linear COLOR_0."""
    groups = {}
    for p in parts:
        groups.setdefault(p.group, []).append(p)
    golden = PI * (3 - math.sqrt(5))
    dirs = []
    for i in range(36):
        z = (i + 0.5) / 36
        dirs.append(Vector((math.sqrt(1 - z * z) * math.cos(golden * i), math.sqrt(1 - z * z) * math.sin(golden * i), z)))
    seed = zlib.crc32(b"station9") % 97
    for name, members in groups.items():
        verts, polys = [], []
        for p in members:
            p.bm.verts.ensure_lookup_table()
            p.bm.verts.index_update()
            base = len(verts)
            verts += [v.co.copy() for v in p.bm.verts]
            polys += [[base + v.index for v in f.verts] for f in p.bm.faces]
        both_on = BVHTree.FromPolygons(verts, polys)
        for p in members:
            # A helmet comes off: the head takes half of its shade from the brim and half from itself. Skin has its own floor,
            # because light that enters a face comes out again beside the crease.
            trees = [both_on, BVHTree.FromBMesh(p.bm)] if p.name == "Head" else [both_on]
            layer = p.bm.loops.layers.color.new("Col")
            cloth = {i for i, m in enumerate(p.mats) if dirty and m in ("cloth", "glove", "rubber", "trim", "letters")}
            shade = {}
            for v in p.bm.verts:
                q = v.normal.to_track_quat("Z", "Y")
                hit, org = 0.0, v.co + v.normal * 0.0025
                for d in dirs:
                    for tree in trees:
                        h = tree.ray_cast(org, q @ d, 0.16)
                        if h[0]:
                            hit += (1.0 - 0.55 * h[3] / 0.16) / len(trees)
                shade[v.index] = max(p.ao_floor, 1.0 - 0.85 * hit / len(dirs))
            for f in p.bm.faces:
                for lp in f.loops:
                    v = lp.vert
                    a = shade[v.index]
                    r = g = b = a
                    if p.mats[f.material_index] in ("led", "lens", "eye", "gauge", "dial"):
                        r = g = b = 1.0
                    elif f.material_index in cloth:
                        z = v.co.z
                        n1 = 0.5 + 0.5 * nz(v.co, 9.0, seed)
                        n2 = 0.5 + 0.5 * nz(v.co, 31.0, seed + 5)
                        soot = 0.50 * (1 - smoothstep(0.08, 0.62, z)) * n1 * 1.5            # boots & shins
                        if p.group.startswith("arm"):
                            soot = max(soot, 0.42 * (1 - smoothstep(0.84, 1.12, z)) * n1 * 1.4)  # cuffs
                        soot = min(0.62, soot + 0.20 * max(0.0, n1 * n2 * 2 - 0.62))
                        r, g, b = a * (1 - soot * 0.86), a * (1 - soot * 0.90), a * (1 - soot * 0.95)
                    lp[layer] = (r, g, b, 1.0)


# =============================================================================
# 7. EXPORT AND VERIFICATION
# =============================================================================

def export(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.export_scene.gltf(filepath=str(path), export_format="GLB", use_selection=True, export_apply=False, export_yup=True,
                              export_materials="EXPORT", export_image_format="AUTO", export_tangents=True, export_animations=False,
                              export_vertex_color="ACTIVE", export_all_vertex_colors=False, export_morph=True, export_morph_normal=False)


def read_glb(path):
    raw = path.read_bytes()
    n = struct.unpack("<I", raw[12:16])[0]
    return json.loads(raw[20:20 + n]), raw[28 + n:]


def verify(path, title, pivots, parent_of, tri_range, max_surfaces):
    """Check the finished file the way Godot will see it: nodes, pivots, bounds, budgets and decoded images."""
    js, blob = read_glb(path)
    nodes = js["nodes"]
    parent = {c: i for i, nd in enumerate(nodes) for c in nd.get("children", [])}
    index = {nd["name"]: i for i, nd in enumerate(nodes)}
    missing = [n for n in pivots if n not in index]
    if missing:
        raise RuntimeError(f"nodes missing from {path.name}: {missing}")

    def world(i):
        m = Matrix.Translation(nodes[i].get("translation", (0, 0, 0)))
        x, y, z, w = nodes[i].get("rotation", (0, 0, 0, 1))
        from_q = Matrix.Identity(4) if (x, y, z) == (0, 0, 0) else __import__("mathutils").Quaternion((w, x, y, z)).to_matrix().to_4x4()
        m = m @ from_q
        return world(parent[i]) @ m if i in parent else m
    print(f"\n=== {title} ===\n  {'node':15s}{'parent':12s}{'Godot joint (x, y, z)':28s}{'tris':>6s}{'surf':>6s}  materials")
    lo, hi, tris, surfaces = [9e9] * 3, [-9e9] * 3, 0, 0
    for n, p in pivots.items():
        i = index[n]
        want = Vector((p[0], p[2], -p[1]))
        m = world(i)
        if (m.translation - want).length > 1e-4:
            raise RuntimeError(f"{n} pivot moved: {tuple(m.translation)} != {tuple(want)}")
        if parent_of.get(n) and nodes[parent[i]]["name"] != parent_of[n]:
            raise RuntimeError(f"{n} parent is {nodes[parent[i]]['name']}, expected {parent_of[n]}")
        t, names = 0, []
        prims = js["meshes"][nodes[i]["mesh"]]["primitives"] if "mesh" in nodes[i] else []
        for pr in prims:
            t += js["accessors"][pr["indices"]]["count"] // 3
            names.append(js["materials"][pr["material"]]["name"])
            a = js["accessors"][pr["attributes"]["POSITION"]]
            for k in range(3):
                lo[k] = min(lo[k], m.translation[k] + a["min"][k])
                hi[k] = max(hi[k], m.translation[k] + a["max"][k])
        tris, surfaces = tris + t, surfaces + len(prims)
        print(f"  {n:15s}{parent_of.get(n) or '-':12s}({want.x:+.3f}, {want.y:+.3f}, {want.z:+.3f})".ljust(57) + f"{t or '':>6}{len(prims) or '':>6}  {', '.join(names)}")
    print(f"  bounds X {lo[0]:+.3f}..{hi[0]:+.3f}  Y {lo[1]:.4f}..{hi[1]:.3f}  Z {lo[2]:+.3f}..{hi[2]:+.3f}")
    for im in js["images"]:
        bv = js["bufferViews"][im["bufferView"]]
        tmp = TMP / "check.png"
        tmp.write_bytes(blob[bv.get("byteOffset", 0):bv.get("byteOffset", 0) + bv["byteLength"]])
        img = bpy.data.images.load(str(tmp), check_existing=False)
        px = np.empty(len(img.pixels), np.float32)
        img.pixels.foreach_get(px)
        px = px.reshape(-1, 4)[:, :3] * 255
        print(f"  image {im['name']:28s}{img.size[0]}x{img.size[1]}  max RGB {px.max():5.0f}  mean {px.mean():5.1f}  {bv['byteLength'] / 1024:7.0f} KB")
        if px.max() <= 50:
            raise RuntimeError(f"embedded image {im['name']} is black")
        bpy.data.images.remove(img)
    print(f"  TOTAL {tris:,} triangles, {surfaces} surfaces, {len(js['materials'])} materials, {path.stat().st_size:,} bytes -> {path}")
    if abs(lo[1]) > 5e-5:
        raise RuntimeError(f"min Y is {lo[1]:.5f}, expected 0.000")
    if not tri_range[0] <= tris <= tri_range[1]:
        raise RuntimeError(f"{tris} triangles, outside {tri_range}")
    if surfaces > max_surfaces:
        raise RuntimeError(f"{surfaces} surfaces, budget {max_surfaces}")


def audit(title, parts, joints, tri_range, max_surfaces):
    """What verify() checks in the exported file, asked of the meshes before export: budget, surfaces, pivots, no degenerate
    triangle. Works in and outside Blender. Returns {node: triangles}."""
    print(f"\n=== {title}: meshes ===\n  {'node':23s}{'parent':17s}{'Godot joint (x, y, z)':28s}{'tris':>6s}{'surf':>6s}  surface materials")
    total, surfaces, count, bad = 0, 0, {}, []
    for p in parts:
        per = {}
        for f in p.bm.faces:
            name = resolve(p.sheet, p.mats[f.material_index])[0]
            n = len(f.verts) - 2
            per[name] = per.get(name, 0) + n
            co = [v.co for v in f.verts]
            for k in range(1, n + 1):
                e, g = co[k] - co[0], co[k + 1] - co[0]
                longest = max(e.length, g.length, (co[k + 1] - co[k]).length)
                if 0.5 * e.cross(g).length < 1e-11 or e.cross(g).length < longest * longest * 1e-5:
                    bad.append((p.name, name, tuple(round(q, 5) for q in co[0])))
        t = count[p.name] = sum(per.values())
        total, surfaces = total + t, surfaces + len(per)
        x, y, z = p.pivot
        print(f"  {p.name:23s}{p.parent or '-':17s}({x:+.3f}, {z:+.3f}, {-y:+.3f})".ljust(70) + f"{t:>6}{len(per):>6}  " + ", ".join(f"{k} {v}" for k, v in per.items()))
    for name, (x, y, z), parent in joints:
        print(f"  {name:23s}{parent:17s}({x:+.3f}, {z:+.3f}, {-y:+.3f})")
    print(f"  TOTAL {total:,} triangles, {surfaces} surfaces, {len(bad)} degenerate")
    if bad:
        raise RuntimeError(f"degenerate triangles: {bad[:8]}")
    if not tri_range[0] <= total <= tri_range[1]:
        raise RuntimeError(f"{total} triangles, outside {tri_range}")
    if surfaces > max_surfaces:
        raise RuntimeError(f"{surfaces} surfaces, budget {max_surfaces}")
    return count


# Rest position (Blender space) and parent of every node the controllers look up. Compared with what was built.
CONTRACT = {"Pelvis": (PELVIS, "Root"), "Spine": (SPINE, "Pelvis"), "Chest": (CHEST, "Spine"), "SCBA_Pack": (PACK, "Chest"), "PASS_LED": (LED, "SCBA_Pack"),
            "Neck": (NECK, "Chest"), "Head": (HEAD, "Neck"), "Helmet": (HELMET, "Head")}
for _n, _p, _q in (("Hip", HIP, "Pelvis"), ("Thigh", HIP, "Hip"), ("Knee", KNEE, "Thigh"), ("Shin", KNEE, "Knee"), ("Ankle", ANKLE, "Shin"), ("Boot", ANKLE, "Ankle"), ("Shoulder", SHOULDER, "Chest"),
                   ("UpperArm", SHOULDER, "Shoulder"), ("Elbow", ELBOW, "UpperArm"), ("Forearm", ELBOW, "Elbow"), ("Hand", WRIST, "Forearm"), ("ToolSocket", SOCKET, "Hand")):
    for _s in "LR":
        CONTRACT[_n + _s] = (_p if _s == "R" else mx(_p), _q if _q in ("Pelvis", "Chest") else _q + _s)


def check_contract(parts, joints):
    have = {p.name: (tuple(p.pivot), p.parent) for p in parts} | {n: (tuple(q), par) for n, q, par in joints}
    if set(have) != set(CONTRACT):
        raise RuntimeError(f"node set changed: {sorted(set(have) ^ set(CONTRACT))}")
    for n, (pos, par) in CONTRACT.items():
        if max(abs(a - b) for a, b in zip(have[n][0], pos)) > 1e-6 or have[n][1] != par:
            raise RuntimeError(f"{n} is {have[n]}, the controllers expect {(pos, par)}")
    if not any(v[p.stow] == 1 for p in parts if p.name == "SCBA_Pack" for v in p.bm.verts):
        raise RuntimeError("SCBA_Pack has nothing tagged for the mask_on_face shape key")
    print(f"  contract: Root + {len(CONTRACT)} nodes, origins and parents unchanged; mask_on_face tagged")


# =============================================================================
# 8. INSPECTION RENDERS (Cycles)
# =============================================================================

def studio(samples, backdrop=(0.055, 0.060, 0.068)):
    """Cycles on a grey sweep with a large key, a cool fill and two rims, all aimed at a standing figure."""
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.samples, sc.cycles.use_denoising = samples, True
    try:
        prefs = bpy.context.preferences.addons["cycles"].preferences
        prefs.compute_device_type = "METAL"
        prefs.get_devices()
        for d in prefs.devices:
            d.use = True
        sc.cycles.device = "GPU"
    except Exception as e:                                          # no GPU: slower, same picture
        print("  Cycles on the CPU:", e)
    sc.view_settings.view_transform = "AgX"
    sc.render.image_settings.file_format = "PNG"
    sc.render.film_transparent = False
    w = bpy.data.worlds.new("Studio")
    sc.world = w
    w.use_nodes = True
    bg = w.node_tree.nodes.get("Background") or w.node_tree.nodes.new("ShaderNodeBackground")
    bg.inputs["Color"].default_value, bg.inputs["Strength"].default_value = (*backdrop, 1), 1.0
    me = bpy.data.meshes.new("Floor")
    me.from_pydata([(-9, -9, 0), (9, -9, 0), (9, 9, 0), (-9, 9, 0)], [], [(0, 1, 2, 3)])
    sc.collection.objects.link(bpy.data.objects.new("Floor", me))


def softbox(name, pos, aim, size, watts, colour=(1, 1, 1)):
    li = bpy.data.lights.new(name, "AREA")
    li.shape, li.size, li.energy, li.color = "DISK", size, watts, colour
    ob = bpy.data.objects.new(name, li)
    bpy.context.scene.collection.objects.link(ob)
    ob.location = pos
    ob.rotation_euler = (Vector(aim) - Vector(pos)).to_track_quat("-Z", "Y").to_euler()
    return ob


def shoot(path, pos, aim, lens, size):
    sc = bpy.context.scene
    cam = bpy.data.cameras.new("Cam")
    cam.lens, cam.clip_start = lens, 0.02
    ob = bpy.data.objects.new("Cam", cam)
    sc.collection.objects.link(ob)
    ob.location = pos
    ob.rotation_euler = (Vector(aim) - Vector(pos)).to_track_quat("-Z", "Y").to_euler()
    sc.camera = ob
    sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = *size, 100
    sc.render.filepath = str(path)
    bpy.ops.render.render(write_still=True)
    bpy.data.objects.remove(ob)
    return path


def contact_sheet(paths, cols, out):
    """Equal-sized PNGs on one sheet, row by row."""
    tiles = []
    for p in paths:
        img = bpy.data.images.load(str(p), check_existing=False)
        px = np.empty(len(img.pixels), np.float32)
        img.pixels.foreach_get(px)
        tiles.append(np.flipud(px.reshape(img.size[1], img.size[0], 4))[..., :3])
        bpy.data.images.remove(img)
    while len(tiles) % cols:
        tiles.append(np.zeros_like(tiles[0]) + 0.05)
    write_png(out, np.concatenate([np.concatenate(tiles[i:i + cols], 1) for i in range(0, len(tiles), cols)], 0))
    print(f"  sheet -> {out}")


def skin_for_cycles():
    """Subsurface scattering as the game adds it, and the baked vertex shade that glTF multiplies in."""
    for m in bpy.data.materials:
        b = next((q for q in m.node_tree.nodes if q.type == "BSDF_PRINCIPLED"), None) if m.node_tree else None
        if b is None:
            continue
        if m.name.startswith("FF_Skin"):
            b.inputs["Subsurface Weight"].default_value = 0.22
            b.inputs["Subsurface Radius"].default_value = (1.0, 0.35, 0.20)
            b.inputs["Subsurface Scale"].default_value = 0.006
        link = next(iter(b.inputs["Base Color"].links), None)
        if link and not m.name.startswith("FF_Eye"):
            nt = m.node_tree
            col, mul = nt.nodes.new("ShaderNodeVertexColor"), nt.nodes.new("ShaderNodeMix")
            col.layer_name, mul.data_type, mul.blend_type = "Col", "RGBA", "MULTIPLY"
            rgba = [q for q in mul.inputs if q.type == "RGBA"]
            mul.inputs[0].default_value = 1.0
            nt.links.new(link.from_socket, rgba[0])
            nt.links.new(col.outputs["Color"], rgba[1])
            nt.links.new(next(q for q in mul.outputs if q.type == "RGBA"), b.inputs["Base Color"])


def render_hero(prefix):
    prefix.parent.mkdir(parents=True, exist_ok=True)
    skin_for_cycles()
    studio(192)
    face = (0, 0.06, 1.680)
    softbox("Key", (1.5, 2.3, 2.15), (0, 0, 1.45), 1.1, 110, (1.0, 0.95, 0.88))
    softbox("Fill", (-1.9, 1.9, 1.35), (0, 0, 1.45), 1.8, 46, (0.84, 0.92, 1.0))
    softbox("RimL", (-1.5, -1.9, 2.3), (0, 0, 1.5), 0.8, 95, (0.80, 0.90, 1.0))
    softbox("RimR", (1.7, -1.6, 1.9), (0, 0, 1.3), 0.8, 75, (1.0, 0.86, 0.70))
    softbox("Low", (0.2, 1.5, 0.75), (0, 0, 1.55), 1.0, 11)                                        # lifts the shadow of the brim
    size = (1280, 1280)
    p = lambda s: prefix.parent / f"{prefix.name}_{s}.png"
    shots = [shoot(p("face"), (0.0, 1.16, 1.690), (0, 0.06, 1.692), 105, size),
             shoot(p("three_quarter"), (0.78, 1.00, 1.740), (0.0, 0.02, 1.655), 75, size),
             shoot(p("front"), (0.55, 4.60, 1.25), (0, 0, 0.945), 72, size),
             shoot(p("back"), (-0.95, -4.50, 1.45), (0, 0, 0.945), 72, size)]
    contact_sheet(shots, 2, p("sheet"))


HERO_SURFACE = {("turnout", "*"): ("FF_Turnout_PBI_Gold", "turnout"), ("gear", "*"): ("FF_Scott_Gear", "gear"),
                ("head", "skin"): ("FF_Skin", None), ("head", "eye"): ("FF_Eye_Cornea", None), ("head", "hair"): ("FF_Hair", None), ("head", "*"): ("FF_Aramid_Black", "turnout"),
                ("helmet", "helmet"): ("FF_Helmet_Leather", None), ("helmet", "shield"): ("FF_Helmet_Shield", None), ("helmet", "*"): ("FF_Scott_Gear", "gear"),
                ("uniform", "*"): ("PFR_Station_Uniform", "uniform")}


def hero_materials():
    f = HERO_FACE
    SHEETS["turnout"], SHEETS["gear"] = turnout_sheet(), gear_sheet()
    turnout = SHEETS["turnout"].images("turnout_pbi", 0.42)
    return {"FF_Turnout_PBI_Gold": material("FF_Turnout_PBI_Gold", turnout), "FF_Aramid_Black": material("FF_Aramid_Black", turnout),
            "FF_Scott_Gear": material("FF_Scott_Gear", SHEETS["gear"].images("scott_gear", 0.40), emit=1.8),
            "FF_Skin": material("FF_Skin", face_sheet(f)), "FF_Eye_Cornea": eye_material("FF_Eye_Cornea", f),
            "FF_Hair": hair_material("FF_Hair", hair_maps("firefighter_hair", f.hair_rgb)),
            "FF_Helmet_Leather": material("FF_Helmet_Leather", helmet_textures(), 0.35), "FF_Helmet_Shield": material("FF_Helmet_Shield", paint_shield())}


def uniform_materials():
    SHEETS["uniform"] = uniform_sheet()
    return {"PFR_Station_Uniform": material("PFR_Station_Uniform", SHEETS["uniform"].images("pfr_uniform", 0.42))}


def audited_hero():
    parts, joints = build_hero()
    tris = audit("V12 HERO FIREFIGHTER", parts, joints, HERO_TRIS, HERO_SURFACES)
    if not HEAD_TRIS[0] <= tris["Head"] <= HEAD_TRIS[1]:
        raise RuntimeError(f"Head has {tris['Head']} triangles, outside {HEAD_TRIS}")
    check_contract(parts, joints)
    return parts, joints


def audited_uniform():
    parts = build_uniform()
    audit("V12 STATION UNIFORM KIT", parts, [], UNIFORM_TRIS, UNIFORM_SURFACES)
    return parts


def print_images():
    for name, (w, h, top, mean, size) in IMAGES.items():
        print(f"  image {name:28s}{w}x{h}  max RGB {top:4d}  mean {mean:5.1f}  {size / 1024:7.0f} KB")
    print(f"  {len(IMAGES)} images, none black")


def dry_run():
    """Every mesh and every texture, without Blender and without touching the assets. Lettering is drawn as bars and the cloth
    noise comes from another table; counts, pivots, budgets and maps are the real ones."""
    hero_materials()
    audited_hero()
    uniform_materials()
    audited_uniform()
    print("\n=== textures, read back from disk ===")
    print_images()
    print("DRY RUN OK: nothing exported")


def main():
    SURFACE.update(HERO_SURFACE)
    if DRY or bpy is None:
        if not DRY:
            raise SystemExit("Needs Blender (see the top of this file), or --dry-run")
        return dry_run()
    # --- Turnouts
    bpy.ops.wm.read_factory_settings(use_empty=True)
    mats = hero_materials()
    parts, joints = audited_hero()
    info = assemble(parts, joints, mats, True)
    export(HERO_GLB)
    verify(HERO_GLB, "V12 HERO FIREFIGHTER", *info, HERO_TRIS, HERO_SURFACES)
    if RENDER:
        render_hero(RENDER)
    # --- Station uniform
    bpy.ops.wm.read_factory_settings(use_empty=True)
    mats = uniform_materials()
    info = assemble(audited_uniform(), [], mats, False)
    export(UNIFORM_GLB)
    verify(UNIFORM_GLB, "V12 STATION UNIFORM KIT", *info, UNIFORM_TRIS, UNIFORM_SURFACES)


if __name__ == "__main__":
    main()
