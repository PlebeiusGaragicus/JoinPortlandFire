"""
V10-C DESTRUCTION DEBRIS PROPS (Blender 5.3, BMesh)

Run:
  /Applications/Blender.app/Contents/MacOS/Blender --background --python scripts/build_v10_destruction_props.py

Writes ONLY these files (override the folder with `-- --out <dir>`):
  godot_sim/assets_v4/debris_drywall_chunk.glb     broken 16 mm gypsum board
  godot_sim/assets_v4/debris_charred_joist.glb     splintered, fire-charred 2x6 Douglas fir
  godot_sim/assets_v4/debris_insulation_batt.glb   torn pink fiberglass clump
  godot_sim/assets_v4/debris_glass_shard.glb       jagged window glass

Conventions
  * Real-world metres, origin at the centre of mass so the pieces tumble correctly as rigid bodies.
  * In Godot: X = length, Y = thickness (thin axis) and Z = width. The drywall's painted face is -Y.
  * Colour is stored in vertex colours. No textures, so Godot extracts no extra files next to the GLBs.
"""
import math
import random
import sys
from pathlib import Path

import bmesh
import bpy
from mathutils import Vector, noise

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "godot_sim" / "assets_v4"
if "--" in sys.argv:
    extra = sys.argv[sys.argv.index("--") + 1:]
    if "--out" in extra:
        OUT = Path(extra[extra.index("--out") + 1])

REPORT = []


def srgb(r, g, b):
    """sRGB 0..1 -> linear RGBA (glTF COLOR_0 is linear)."""
    f = lambda c: c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    return (f(r), f(g), f(b), 1.0)


def mix(a, b, t):
    t = max(0.0, min(1.0, t))
    return tuple(a[i] + (b[i] - a[i]) * t for i in range(4))


def fbm(p, scale, octaves=4):
    """Fractal noise, roughly -1..1."""
    return noise.fractal(Vector(p) * scale, 1.0, 2.0, octaves)


def material(name, roughness, alpha=1.0, base=(1, 1, 1, 1), emission=None, strength=0.0, metallic=0.0, two_sided=False):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    p = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    p.inputs["Base Color"].default_value = base
    p.inputs["Roughness"].default_value = roughness
    p.inputs["Metallic"].default_value = metallic
    if alpha < 1.0:
        p.inputs["Alpha"].default_value = alpha
        m.surface_render_method = "BLENDED"
    if emission:
        p.inputs["Emission Color"].default_value = emission
        p.inputs["Emission Strength"].default_value = strength
    m.use_backface_culling = not two_sided
    return m


class Piece:
    """A BMesh with one corner-colour layer."""

    def __init__(self, name):
        self.name = name
        self.bm = bmesh.new()
        self.col = self.bm.loops.layers.float_color.new("Col")     # linear; byte colours are sRGB

    def face(self, verts, color, mat=0, smooth=False):
        try:
            f = self.bm.faces.new(verts)
        except ValueError:
            return None
        f.material_index = mat
        f.smooth = smooth
        for lp in f.loops:
            lp[self.col] = color(lp.vert.co) if callable(color) else color
        return f

    def export(self, mats, recalc=True):
        bm = self.bm
        bmesh.ops.triangulate(bm, faces=bm.faces[:])
        if recalc:
            bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
        lo = Vector((min(v.co[i] for v in bm.verts) for i in range(3)))
        hi = Vector((max(v.co[i] for v in bm.verts) for i in range(3)))
        mid = (lo + hi) * 0.5
        for v in bm.verts:
            v.co -= mid
        tris = len(bm.faces)
        me = bpy.data.meshes.new(self.name)
        bm.to_mesh(me)
        bm.free()
        me.color_attributes.active_color_index = 0
        me.color_attributes.render_color_index = 0
        for m in mats:
            me.materials.append(m)
        ob = bpy.data.objects.new(self.name, me)
        bpy.context.scene.collection.objects.link(ob)
        bpy.ops.object.select_all(action="DESELECT")
        ob.select_set(True)
        bpy.context.view_layer.objects.active = ob
        path = OUT / f"{self.name}.glb"
        bpy.ops.export_scene.gltf(
            filepath=str(path), export_format="GLB", use_selection=True, export_apply=True, export_yup=True,
            export_materials="EXPORT", export_vertex_color="ACTIVE", export_animations=False)
        size = hi - lo
        REPORT.append((path.name, path.stat().st_size, tris, (size.x, size.z, size.y)))


def jagged_outline(rng, hx, hy, steps, bite, seed):
    """Closed CCW outline of a broken board: straight-ish sides with random bites and a few big notches."""
    pts = []
    corners = [(-hx, -hy), (hx, -hy), (hx, hy), (-hx, hy)]
    for c in range(4):
        x0, y0 = corners[c]
        x1, y1 = corners[(c + 1) % 4]
        for i in range(steps):
            t = i / steps
            x, y = x0 + (x1 - x0) * t, y0 + (y1 - y0) * t
            n = fbm((x + seed, y, 0), 7.0, 3) * bite + rng.uniform(-0.3, 0.3) * bite
            r = math.hypot(x, y) or 1.0
            k = 1.0 - abs(n) / r - (0.16 if i == 0 else 0.0)     # corners are always broken off
            pts.append((x * k, y * k))
    return pts


# =============================================================================
# 1. DRYWALL: painted ivory face, chalk core, torn kraft paper back
# =============================================================================

def build_drywall():
    rng = random.Random(9)
    p = Piece("debris_drywall_chunk")
    half = 0.008                                   # 16 mm board
    paint, paint_dirty = srgb(0.93, 0.90, 0.82), srgb(0.80, 0.77, 0.69)
    chalk, chalk_dark = srgb(0.97, 0.965, 0.95), srgb(0.84, 0.83, 0.80)
    kraft, kraft_torn = srgb(0.60, 0.46, 0.31), srgb(0.74, 0.62, 0.47)

    outline = jagged_outline(rng, 0.29, 0.21, 11, 0.055, 3.1)
    n = len(outline)

    def ring(scale_fn, z_fn):
        out = []
        for i, (x, y) in enumerate(outline):
            k = scale_fn(i)
            out.append(p.bm.verts.new((x * k, y * k, z_fn(i))))
        return out

    jit = [rng.uniform(-1, 1) for _ in range(n * 4)]
    # Painted side first (Blender -Z -> Godot -Y), then the crumbling core, then the brown backing paper
    face_edge = ring(lambda i: 1.0, lambda i: -half)
    core_a = ring(lambda i: 0.975 + 0.02 * jit[i], lambda i: -half + 0.0030 + 0.0010 * jit[i + n])
    core_b = ring(lambda i: 0.945 + 0.03 * jit[i + n], lambda i: 0.0010 + 0.0020 * jit[i])
    core_c = ring(lambda i: 0.965 + 0.03 * jit[i + 2 * n], lambda i: half - 0.0022)
    back_edge = ring(lambda i: 0.985 + 0.035 * jit[i + 3 * n], lambda i: half)

    core_col = lambda co: mix(chalk, chalk_dark, 0.5 + 0.7 * fbm(co, 60.0))
    for a, b in ((face_edge, core_a), (core_a, core_b), (core_b, core_c), (core_c, back_edge)):
        for i in range(n):
            j = (i + 1) % n
            p.face((a[i], a[j], b[j], b[i]), core_col)

    def cap(edge, z, color, bump, peel=None, core=None):
        """Concentric rings to the centre, so colour and relief have vertices to live on."""
        prev = edge
        rings = 5
        for r in range(1, rings):
            k = 1.0 - r / rings
            cur = []
            for i, (x, y) in enumerate(outline):
                wob = 0.018 * k
                co = (x * k + wob * fbm((x, y, r), 11.0), y * k + wob * fbm((y, x, r + 5), 11.0), 0)
                cur.append(p.bm.verts.new((co[0], co[1], z + bump * fbm(co, 9.0))))
            for i in range(n):
                j = (i + 1) % n
                torn = peel is not None and peel(r, i)
                p.face((prev[i], prev[j], cur[j], cur[i]), core if torn else color)
            prev = cur
        c = p.bm.verts.new((0, 0, z))
        for i in range(n):
            p.face((prev[i], prev[(i + 1) % n], c), color)

    cap(face_edge, -half, lambda co: mix(paint, paint_dirty, 0.25 + 0.8 * fbm(co, 12.0)), 0.0005)
    # Backing paper has come away in patches near the break, showing white gypsum
    peel = lambda r, i: r <= 2 and fbm((i * 0.21, r * 0.4, 4.0), 1.0, 2) > 0.16
    cap(back_edge, half, lambda co: mix(kraft, kraft_torn, 0.4 + 0.9 * fbm(co, 22.0)), 0.0007, peel, core_col)

    # Torn paper flaps curling past the broken edge
    for start, width, length, lift in ((2, 7, 0.075, 0.030), (17, 6, 0.055, -0.016), (30, 5, 0.060, 0.024)):
        prev = [back_edge[(start + k) % n] for k in range(width)]
        for s in range(1, 5):
            t = s / 4
            cur = []
            for k in range(width):
                x, y = outline[(start + k) % n]
                r = math.hypot(x, y)
                fray = 1.0 if s < 4 else 0.72 + 0.28 * rng.random()
                d = length * t * fray * math.sin(math.pi * (k + 0.6) / (width + 0.2))
                cur.append(p.bm.verts.new((x * (1 + d / r), y * (1 + d / r), half + lift * t * t + rng.uniform(-1, 1) * 0.0012)))
            for k in range(width - 1):
                col = mix(kraft_torn, kraft, 1.0 - t)
                p.face((prev[k], prev[k + 1], cur[k + 1], cur[k]), col)
            prev = cur
    p.export([material("Debris_Gypsum_Board", 0.94, two_sided=True)])


# =============================================================================
# 2. CHARRED 2x6: alligator char, ash, one fresh splintered end, glowing cracks
# =============================================================================

def build_joist():
    rng = random.Random(26)
    p = Piece("debris_charred_joist")
    hx, hy, hz = 0.46, 0.070, 0.019                 # 0.92 m of 38 x 140 mm
    nx, ny, nz = 58, 12, 4
    char, char_hi, ash = srgb(0.055, 0.050, 0.048), srgb(0.17, 0.155, 0.145), srgb(0.46, 0.44, 0.42)
    fresh, fresh_dark = srgb(0.80, 0.58, 0.35), srgb(0.50, 0.30, 0.16)

    def crack(co):
        """0 in the cracks between char blocks, ~1 on the block tops."""
        d, _ = noise.voronoi(Vector((co.x * 20, co.y * 34, co.z * 34)))
        return min(1.0, (d[1] - d[0]) * 3.2)

    spike = {}

    def shape(ix, iy, iz):
        x = -hx + 2 * hx * ix / nx
        y = -hy + 2 * hy * iy / ny
        z = -hz + 2 * hz * iz / nz
        co = Vector((x, y, z))
        end = x / hx
        # Broken ends: each grain column finishes at its own length
        key = (round(iy * 0.8), iz, end > 0)
        if key not in spike:
            spike[key] = rng.uniform(0.0, 0.16) if end > 0 else rng.uniform(0.0, 0.09)
        pull = max(0.0, (abs(end) - 0.70) / 0.30)
        x -= math.copysign(spike[key] * pull, end)
        burnt = 1.0 - 0.34 * max(0.0, 0.35 - end) * (0.6 + 0.4 * fbm((x, y, 0), 5.0))   # thinner where it burned longest
        relief = (crack(co) - 1.0) * 0.0042 + 0.0016 * fbm(co, 30.0)
        taper = 1.0 - 0.55 * pull * abs(fbm((iy * 0.9, iz * 1.7, end), 1.0, 2))
        ny_, nz_ = y / hy, z / hz
        out = Vector((0, ny_ if abs(ny_) > 0.99 else 0, nz_ if abs(nz_) > 0.99 else 0))
        return Vector((x, y * burnt * taper, z * (0.4 + 0.6 * burnt) * taper)) + out * relief

    grid = {}

    def vert(ix, iy, iz):
        k = (ix, iy, iz)
        if k not in grid:
            grid[k] = p.bm.verts.new(shape(*k))
        return grid[k]

    def color(co):
        end = co.x / hx
        c = crack(co)
        col = mix(char, char_hi, c * (0.55 + 0.5 * fbm(co, 14.0)))
        col = mix(col, ash, (fbm((co.x + 5, co.y, co.z), 9.0) - 0.18) * 1.6 * c)
        # The +X end snapped after the fire: pale split wood with dark grain lines
        bare = (end - 0.60 + 0.22 * fbm((co.x, co.y * 4, co.z * 4), 8.0)) * 6.0
        grain = mix(fresh, fresh_dark, 0.5 + 0.8 * fbm((co.x * 0.3, co.y * 6, co.z * 6), 14.0))
        return mix(col, grain, bare)

    def quad(a, b, c, d):
        vs = [vert(*a), vert(*b), vert(*c), vert(*d)]
        mid = sum((v.co for v in vs), Vector()) / 4
        ember = crack(mid) < 0.10 and -0.85 < mid.x / hx < 0.35 and fbm((mid.x, mid.y, 9.0), 5.0) > 0.02
        p.face(vs, srgb(1.0, 0.45, 0.10) if ember else color, 1 if ember else 0)

    for ix in range(nx):
        for iy in range(ny):
            for iz in (0, nz):
                quad((ix, iy, iz), (ix + 1, iy, iz), (ix + 1, iy + 1, iz), (ix, iy + 1, iz))
        for iz in range(nz):
            for iy in (0, ny):
                quad((ix, iy, iz), (ix + 1, iy, iz), (ix + 1, iy, iz + 1), (ix, iy, iz + 1))
    for ix in (0, nx):
        for iy in range(ny):
            for iz in range(nz):
                quad((ix, iy, iz), (ix, iy + 1, iz), (ix, iy + 1, iz + 1), (ix, iy, iz + 1))

    # Long loose splinters standing off the fresh break
    for _ in range(11):
        y, z = rng.uniform(-0.8, 0.8) * hy, rng.uniform(-0.7, 0.7) * hz
        x0 = hx * rng.uniform(0.58, 0.74)
        tip = Vector((x0 + rng.uniform(0.07, 0.17), y + rng.uniform(-0.018, 0.018), z + rng.uniform(-0.016, 0.016)))
        w = rng.uniform(0.0025, 0.006)
        base = [p.bm.verts.new((x0, y + dy * w, z + dz * w)) for dy, dz in ((-1, -0.6), (1, -0.6), (0, 1))]
        t = p.bm.verts.new(tip)
        for i in range(3):
            p.face((base[i], base[(i + 1) % 3], t), mix(fresh, fresh_dark, rng.random() * 0.7))
    p.export([material("Debris_Charred_Fir", 0.90),
              material("Debris_Ember_Crack", 0.8, base=srgb(0.6, 0.16, 0.03), emission=srgb(1.0, 0.36, 0.06), strength=3.0)])


# =============================================================================
# 3. PINK FIBERGLASS: lumpy torn batt with fibre tufts
# =============================================================================

def build_insulation():
    rng = random.Random(55)
    p = Piece("debris_insulation_batt")
    pink, pale, deep = srgb(0.95, 0.56, 0.66), srgb(0.99, 0.80, 0.84), srgb(0.72, 0.32, 0.43)
    half = Vector((0.27, 0.19, 0.062))
    tmp = bmesh.new()
    bmesh.ops.create_icosphere(tmp, subdivisions=5, radius=1.0)
    verts = []
    for v in tmp.verts:
        d = v.co.normalized()
        # Superellipsoid: a pillow-like batt instead of a ball
        k = (abs(d.x) ** 4 + abs(d.y) ** 4 + abs(d.z) ** 4) ** -0.25
        co = Vector((d.x * half.x, d.y * half.y, d.z * half.z)) * k
        lump = 0.030 * fbm(co, 8.0, 3) + 0.014 * fbm(co, 30.0, 3)
        side = math.hypot(co.x / half.x, co.y / half.y)
        co += d * lump
        co.z += 0.020 * math.sin(co.x * 9.0) * side          # sagging sheet
        if side > 0.85:                                       # ragged torn rim
            co.xy *= 1.0 + 0.10 * fbm(co, 24.0, 2)
        verts.append(p.bm.verts.new(co))

    def color(co):
        t = 0.45 + 0.9 * fbm(co, 20.0)
        return mix(mix(deep, pink, t * 1.5), pale, (t - 0.5) * 1.3)

    for f in tmp.faces:
        p.face([verts[v.index] for v in f.verts], color, 0, True)
    tmp.free()

    # Wispy fibres so the silhouette reads as fluff
    p.bm.verts.ensure_lookup_table()
    hosts = [v.co.copy() for v in p.bm.verts]
    for _ in range(420):
        co = rng.choice(hosts)
        d = Vector((co.x / half.x, co.y / half.y, co.z / half.z)).normalized()
        d = (d + Vector([rng.uniform(-0.7, 0.7) for _ in range(3)])).normalized()
        side = d.cross(Vector((rng.random(), rng.random(), rng.random()))).normalized() * rng.uniform(0.002, 0.006)
        length = rng.uniform(0.012, 0.040)
        a, b = p.bm.verts.new(co - side), p.bm.verts.new(co + side)
        c = p.bm.verts.new(co + d * length + side * rng.uniform(-3, 3))
        p.face((a, b, c), mix(pink, pale, rng.random()))
    p.export([material("Debris_Pink_Fiberglass", 1.0, two_sided=True)], recalc=False)


# =============================================================================
# 4. GLASS SHARD
# =============================================================================

def build_glass():
    p = Piece("debris_glass_shard")
    half = 0.0022
    outline = [(-0.115, -0.050), (-0.020, -0.078), (0.060, -0.046), (0.150, -0.012), (0.052, 0.022),
               (0.030, 0.070), (-0.028, 0.044), (-0.070, 0.092), (-0.088, 0.018)]
    face_col, edge_col = srgb(0.84, 0.93, 0.92), srgb(0.34, 0.62, 0.55)
    n = len(outline)
    bot = [p.bm.verts.new((x, y, -half)) for x, y in outline]
    top = [p.bm.verts.new((x * 0.985 + 0.0006, y * 0.985, half)) for x, y in outline]
    p.face(bot[::-1], face_col)
    p.face(top, face_col)
    for i in range(n):
        j = (i + 1) % n
        p.face((bot[i], bot[j], top[j], top[i]), edge_col, 1)
    p.export([material("Debris_Glass", 0.04, alpha=0.34, two_sided=True),
              material("Debris_Glass_Edge", 0.12, alpha=0.82, two_sided=True)])


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    OUT.mkdir(parents=True, exist_ok=True)
    for build in (build_drywall, build_joist, build_insulation, build_glass):
        build()
    print("\n=== V10-C debris props ===")
    for name, size, tris, dims in REPORT:
        print(f"  {name:30s} {size:>8,} bytes  {tris:>6,} tris  X{dims[0]:.3f} Y{dims[1]:.3f} Z{dims[2]:.3f} m")
    if len(REPORT) != 4:
        sys.exit(1)


main()
