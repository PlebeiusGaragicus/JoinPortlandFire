"""
V15-A3 ENGINE 9 SOLID MASS: ARTICULATING SLATS, BAY FRAMES, TAILBOARD & FORGED WHEELS (Blender 5.3 BMesh + NumPy)

Run:
  /Applications/Blender.app/Contents/MacOS/Blender --background --python scripts/build_v15_engine9_solid_mass.py

Writes ONLY (override the folder with:  -- --out /some/dir):
  godot_sim/assets_v4/v15_e9_slat_segment.glb      Slat
  godot_sim/assets_v4/v15_e9_door_bottom_bar.glb   BottomBar
  godot_sim/assets_v4/v15_e9_bay_mass_frame.glb    MassFrame, HoodHeader, DrumHousing, Shelf, LEDRails
  godot_sim/assets_v4/v15_e9_rear_body_mass.glb    BodyMass
  godot_sim/assets_v4/v15_e9_wheel_front.glb       Wheel_Front
  godot_sim/assets_v4/v15_e9_wheel_rear_dual.glb   Wheel_RearDual

Conventions (Godot space, metres, min Y = 0.000)
  * X = right, Y = up, +Z = out of the truck skin for door parts. Mesh Builder reused from build_v8_pfr_gear.py.
  * Frame, bar, shelf: authored for a 1.00 x 1.00 x 0.52 m opening. engine9_compartments.gd moves the vertices beyond the
    middle outward to fit each bay, so a wall stays as thick as modelled here on every bay. Never scale these parts.
  * Slat: 1.00 m wide and the only part that may be scaled, in X. Pitch = height = 0.052 m.
  * BodyMass: visual_pivot space lowered by BODY_BASE. Holds wheel wells, arches, mudflaps, axles, tailboard and chocks.
  * Wheels: outboard side toward +X, object origin on the axle centre, tread on Y = 0.
  The constants marked [gd] are repeated in engine9_compartments.gd.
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
from mathutils import Vector

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_v8_pfr_gear as g8  # noqa: E402
from build_v8_pfr_gear import G2B, PI, R, T, smooth_path  # noqa: E402

OUT = g8.OUT_GLB
if "--out" in sys.argv:
    OUT = Path(sys.argv[sys.argv.index("--out") + 1])

SLAT_H = 0.052                 # [gd]
SLAT_D = 0.022                 # [gd]
SLAT_Z = -0.027                # [gd] slat mid-plane behind the truck skin
BAR_H = 0.078                  # [gd]
FRAME_BASE = 0.035             # [gd] the sill reaches this far below the opening
HOOD_DROP = 0.140              # [gd] lower edge of the hood below the top of the opening
DRUM_R = 0.128                 # [gd] housing radius as authored
BAY_D = 0.52                   # [gd]
BODY_BASE = 0.200              # [gd] lowest point of BodyMass (mudflap hem) in visual_pivot space

TYRE_R = 0.540                 # 315/80R22.5
TYRE_HALF_W = 0.156
DUAL_X = 0.1725                # half the spacing between the two rear tyres
ARCH_Y = 0.56                  # [gd] centre of the wheel arches on the shell
AXLES = {"front": -2.40, "rear": 2.46}        # [gd]

UVK = {"metal": 2.0, "tread": 5.0}            # [gd] texture tiles per metre


# =============================================================================
# TEXTURES
# =============================================================================

TMP = Path(tempfile.mkdtemp(prefix="v15_e9_"))
IMAGES = []


def pack_image(name, rgb, data=False):
    """Writes a PNG, reads it back from disk and packs it only when the reloaded pixels are not black."""
    h, w, _ = rgb.shape
    img = bpy.data.images.new(name, w, h, alpha=False)
    if data:
        img.colorspace_settings.name = "Non-Color"
    px = np.ones((h, w, 4), np.float32)
    px[..., :3] = np.flipud(np.clip(rgb, 0, 1))
    img.pixels.foreach_set(px.ravel())
    img.update()
    path = TMP / f"{name}.png"
    img.filepath_raw = str(path)
    img.file_format = "PNG"
    img.save()
    bpy.data.images.remove(img)
    img = bpy.data.images.load(str(path))
    img.name = name
    if data:
        img.colorspace_settings.name = "Non-Color"
    top = image_max(img)
    assert top >= 200, f"{name}: reloaded image is too dark (max RGB {top})"
    img.pack()
    IMAGES.append((name, w, h, top))
    return img


def image_max(img):
    a = np.empty(len(img.pixels), np.float32)
    img.pixels.foreach_get(a)
    return int(round(float(a.reshape(-1, img.channels)[:, :3].max()) * 255))


def normal_from_height(h, strength):
    dx = (np.roll(h, -1, 1) - np.roll(h, 1, 1)) * strength
    dy = (np.roll(h, -1, 0) - np.roll(h, 1, 0)) * strength
    n = np.dstack([-dx, dy, np.ones_like(h)])         # row 0 is the top, so +dy is OpenGL green-up
    return n / np.linalg.norm(n, axis=2, keepdims=True) * 0.5 + 0.5


def orm(rough, metal, ao=None):
    one = np.ones_like(rough)
    return np.dstack([one if ao is None else ao, rough, one * metal])


def streaks(h, w, seed, grain=0.10):
    """Brushed finish: 0..1, constant along U apart from fine grain."""
    rng = np.random.default_rng(seed)
    s = rng.random((h, 1))
    s = (s + 0.5 * np.roll(s, 1, 0) + 0.25 * np.roll(s, 2, 0)) / 1.75
    long = rng.random((h, 8)).repeat(w // 8, 1)
    for _ in range(3):
        long = (long + np.roll(long, w // 24, 1)) / 2
    return np.clip(0.62 * s + 0.28 * long + grain * rng.random((h, w)), 0, 1)


TINT = np.array([0.985, 1.0, 1.015])


def tex_metal():
    """Satin-anodised extrusion."""
    f = streaks(512, 512, 15)
    alb = (0.74 + 0.12 * f)[..., None] * TINT
    alb[::97, ::89] = 0.90
    return alb, normal_from_height(f, 0.16), orm(0.27 + 0.15 * f, 0.92)


def tex_tread():
    """Alternating +/-45 degree raised lozenges, 6 x 6 in a 0.20 m tile, polished on the crowns."""
    n, m = 512, 6
    y, x = np.mgrid[0:n, 0:n] + 0.5
    c = n / m
    h = np.zeros((n, n))
    for i in range(-1, m + 1):
        for j in range(-1, m + 1):
            s = 1 if (i + j) % 2 else -1
            dx, dy = x - (i + 0.5) * c, y - (j + 0.5) * c
            u, v = (dx + s * dy) * 0.7071, (dx - s * dy) * 0.7071
            h = np.maximum(h, np.clip(1.3 * (1 - (u / (c * 0.60)) ** 2 - np.abs(v) / (c * 0.19)), 0, 1))
    g = np.random.default_rng(9).random((n, n))
    edge = np.clip(1 - np.abs(h - 0.12) * 7, 0, 1)      # grime collects where a lozenge meets the plate
    alb = (0.68 + 0.18 * h - 0.14 * edge + 0.03 * g)[..., None] * TINT
    return alb, normal_from_height(h, 2.8), orm(0.44 - 0.20 * h + 0.08 * g, 0.88, 1 - 0.35 * edge)


# Slat atlas: V runs over the section, U along the slat. Pixel rows of 128.
SLAT_ROWS = {"face": (2, 88), "gasket": (100, 126)}


def tex_slat():
    h, w = 128, 512
    f = streaks(h, w, 31)
    alb = (0.76 + 0.12 * f)[..., None] * TINT
    rough, metal, ao = 0.25 + 0.14 * f, np.full((h, w), 0.92), np.ones((h, w))
    row = np.arange(h)[:, None] * np.ones((1, w))
    lo, hi = SLAT_ROWS["face"]
    t = (row - lo) / (hi - lo)
    dirt = np.clip(1 - np.minimum(t, 1 - t) / 0.09, 0, 1) * (row < 94)
    alb *= (1 - 0.30 * dirt)[..., None]
    ao -= 0.35 * dirt
    rough += 0.16 * dirt
    rub = row >= 94
    alb[rub] = (0.085 + 0.03 * f[rub])[:, None]
    rough[rub], metal[rub] = 0.86, 0.0
    return alb, normal_from_height(f, 0.14), orm(rough, metal, ao)


# Wheel atlas: every material is a strip that tiles along U (round the wheel). Pixel rows of 1024.
WHEEL_ROWS = {"side": (4, 380), "tread": (392, 570), "alu": (584, 760), "chrome": (774, 856), "cast": (870, 950), "glass": (964, 1020)}
SIDE_R = (0.290, 0.540)        # tyre radii covered by the "side" strip, bottom to top


def tex_wheel():
    n = 1024
    rng = np.random.default_rng(225)
    g = rng.random((n, n))
    y, x = np.mgrid[0:n, 0:n] + 0.5
    alb, hgt = np.zeros((n, n, 3)), np.zeros((n, n))
    rough, metal, ao = np.full((n, n), 0.85), np.zeros((n, n)), np.ones((n, n))

    # Sidewall: two repeats round the tyre, so 1024 px span half a turn
    a, b = WHEEL_ROWS["side"]
    rad = SIDE_R[1] - (y - a) / (b - a) * (SIDE_R[1] - SIDE_R[0])
    s = y < 386
    h = np.zeros((n, n))
    for rr, ww, amp in ((0.312, 0.0022, 0.8), (0.322, 0.0016, 0.5), (0.452, 0.0016, 0.7), (0.486, 0.0022, 0.9), (0.498, 0.0014, 0.5)):
        h += amp * np.clip(1 - np.abs(rad - rr) / ww, 0, 1)
    h += 0.55 * ((rad > 0.455) & (rad < 0.483)) * (np.sin(x * 2 * PI / 1024 * 96) > 0.1)              # scrub ribs
    h += 0.35 * ((rad > 0.325) & (rad < 0.338)) * (np.sin(x * 2 * PI / 1024 * 160) > 0)

    def row_of(r):
        return a + (SIDE_R[1] - r) / (SIDE_R[1] - SIDE_R[0]) * (b - a)
    # A pixel is twice as long round the tyre as it is high, so text is drawn on a double-width canvas and squeezed
    wide = np.zeros((n, 2 * n), bool)
    for word, cx, r, high in (("MICHELIN", 360, 0.412, 0.042), ("XZY 3", 1040, 0.412, 0.042), ("315/80R22.5", 1640, 0.412, 0.030),
                              ("REGROOVABLE   LOAD RANGE L   TUBELESS", 520, 0.366, 0.012), ("DOT   156/150K   MAX 130 PSI COLD", 1560, 0.366, 0.012)):
        px = high / (SIDE_R[1] - SIDE_R[0]) * (b - a)
        wide |= g8.raster_text(wide.shape, word, cx, row_of(r), g8.FONT_BLACK, height=px)
    txt = wide.reshape(n, n, 2).mean(2)
    h = np.maximum(h, txt * 1.0)
    dust = np.clip((rad - 0.47) / 0.07, 0, 1) * 0.05
    hgt[s] = h[s]
    alb[s] = (0.135 + 0.025 * g + 0.030 * np.clip(h, 0, 1) + 0.045 * txt + dust)[s][:, None] * np.array([1.0, 0.985, 0.96])
    rough[s] = (0.80 - 0.14 * txt + 0.10 * g)[s]

    # Tread: scuffed running surface, V across the tyre
    a, b = WHEEL_ROWS["tread"]
    s = (y >= 386) & (y < 577)
    siped = np.clip(1 - np.abs((x + 5 * np.sin(y * 0.35)) % 32 - 16) / 1.3, 0, 1)
    hgt[s] = -siped[s] * 0.8
    alb[s] = (0.165 + 0.05 * g - 0.06 * siped)[s][:, None] * np.array([1.0, 0.98, 0.95])
    rough[s] = 0.92

    # Forged aluminium: lathe lines run round the wheel
    f = streaks(n, n, 77, 0.05)
    s = (y >= 577) & (y < 767)
    alb[s] = (0.84 + 0.10 * f)[s][:, None] * TINT
    rough[s], metal[s], hgt[s] = (0.12 + 0.12 * f)[s], 1.0, f[s] * 0.10
    s = (y >= 767) & (y < 863)
    alb[s], rough[s], metal[s] = 0.93, 0.07, 1.0
    s = (y >= 863) & (y < 957)
    alb[s], metal[s] = (0.20 + 0.10 * g)[s][:, None] * np.array([1.0, 0.94, 0.88]), 0.70
    rough[s], hgt[s] = (0.58 + 0.2 * g)[s], g[s] * 0.25
    s = y >= 957                                         # oil-bath hub window
    alb[s], rough[s] = np.array([0.80, 0.40, 0.05]), 0.08
    return alb, normal_from_height(hgt, 1.6), orm(rough, metal, ao)


TEXTURED = {"metal": tex_metal, "tread": tex_tread, "slat": tex_slat, "wheel": tex_wheel}
FLAT = {  # colour, metallic, roughness, emission
    "rubber": ((0.020, 0.020, 0.022), 0.0, 0.84, 0.0),
    "chrome": ((0.86, 0.87, 0.89), 1.0, 0.09, 0.0),
    "red": ((0.46, 0.010, 0.014), 0.0, 0.28, 0.0),
    "led": ((0.92, 0.96, 1.0), 0.0, 0.25, 4.0),
}


def get_mat(key):
    name = "V15_" + key
    m = bpy.data.materials.get(name)
    if m:
        return m
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out, b = nt.nodes.new("ShaderNodeOutputMaterial"), nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(b.outputs["BSDF"], out.inputs["Surface"])
    m.use_backface_culling = True
    if key in FLAT:
        col, metal, rough, emit = FLAT[key]
        b.inputs["Base Color"].default_value = (*col, 1)
        b.inputs["Metallic"].default_value = metal
        b.inputs["Roughness"].default_value = rough
        if emit:
            b.inputs["Emission Color"].default_value = (*col, 1)
            b.inputs["Emission Strength"].default_value = emit
        return m
    alb, nrm, om = TEXTURED[key]()

    def image(suffix, arr, data):
        t = nt.nodes.new("ShaderNodeTexImage")
        t.image = pack_image(f"v15_{key}_{suffix}", arr, data)
        return t.outputs["Color"]
    nt.links.new(image("albedo", alb, False), b.inputs["Base Color"])
    sep = nt.nodes.new("ShaderNodeSeparateColor")
    nt.links.new(image("orm", om, True), sep.inputs["Color"])
    nt.links.new(sep.outputs["Green"], b.inputs["Roughness"])
    nt.links.new(sep.outputs["Blue"], b.inputs["Metallic"])
    nm = nt.nodes.new("ShaderNodeNormalMap")
    nt.links.new(image("normal", nrm, True), nm.inputs["Color"])
    nt.links.new(nm.outputs["Normal"], b.inputs["Normal"])
    return m


# =============================================================================
# EXPORT
# =============================================================================

REPORT = []


def export(fname, parts, floor=None):
    """parts: [(object name, emitter, pivot in Godot space)]. Grounds the set at min Y = 0.
    `floor`: the Y that must become 0, when the script side relies on it."""
    g8.new_scene()
    built = []
    for name, emit, pivot in parts:
        b = g8.Builder(name)
        emit(b)
        built.append((name, b, Vector(pivot)))
    low = min(v.co.z for _, b, _ in built for v in b.bm.verts)
    if floor is not None:
        assert abs(low - floor) < 2e-5, f"{fname}: lowest point {low:.5f}, script expects {floor:.5f}"
    root = bpy.data.objects.new(Path(fname).stem, None)
    bpy.context.scene.collection.objects.link(root)
    tris, surfaces, lo, hi = 0, 0, np.full(3, 1e9), np.full(3, -1e9)
    for name, b, pivot in built:
        bm = b.bm
        bmesh.ops.dissolve_degenerate(bm, edges=bm.edges[:], dist=1e-6)
        for e in bm.edges:
            if len(e.link_faces) != 2 or e.calc_face_angle(0.0) > g8.SHARP_ANGLE:
                e.smooth = False
        tris += sum(len(f.verts) - 2 for f in bm.faces)
        p = (G2B @ pivot) - Vector((0, 0, low))
        for v in bm.verts:
            v.co.z -= low
            lo, hi = np.minimum(lo, v.co), np.maximum(hi, v.co)
            v.co -= p
        me = bpy.data.meshes.new(name)
        bm.to_mesh(me)
        bm.free()
        for k in b.mats:
            me.materials.append(get_mat(k))
        surfaces += len(b.mats)
        ob = bpy.data.objects.new(name, me)
        ob.location = p
        ob.parent = root
        bpy.context.scene.collection.objects.link(ob)
    path = OUT / fname
    bpy.ops.export_scene.gltf(filepath=str(path), export_format="GLB", export_yup=True, export_materials="EXPORT")
    REPORT.append([fname, path.stat().st_size, tris, surfaces, (hi[0] - lo[0], hi[2] - lo[2], hi[1] - lo[1])] + list(verify_glb(path)))


def verify_glb(path):
    """Checks the file on disk: size, min Y from the accessors, and every embedded image."""
    raw = path.read_bytes()
    assert len(raw) > 2000 and raw[:4] == b"glTF", f"{path.name}: not a GLB"
    n = struct.unpack("<I", raw[12:16])[0]
    doc = json.loads(raw[20:20 + n])
    blob = raw[28 + n:]
    low = 1e9
    for node in doc["nodes"]:
        if "mesh" in node:
            ty = node.get("translation", (0, 0, 0))[1]
            for pr in doc["meshes"][node["mesh"]]["primitives"]:
                low = min(low, ty + doc["accessors"][pr["attributes"]["POSITION"]]["min"][1])
    assert abs(low) < 5e-5, f"{path.name}: min_y = {low}"
    tops = []
    for i, im in enumerate(doc.get("images", [])):
        bv = doc["bufferViews"][im["bufferView"]]
        at = bv.get("byteOffset", 0)
        f = TMP / f"check_{path.stem}_{i}.png"
        f.write_bytes(blob[at:at + bv["byteLength"]])
        img = bpy.data.images.load(str(f))
        tops.append(image_max(img))
        bpy.data.images.remove(img)
        assert tops[-1] >= 200, f"{path.name}: embedded image {im.get('name')} max RGB {tops[-1]}"
    return low, len(tops), min(tops) if tops else None


# =============================================================================
# SHAPE HELPERS
# =============================================================================

def box_uv(p, n, k):
    """Same projection as Builder.box and as _stretch() in engine9_compartments.gd."""
    ax = max(range(3), key=lambda i: abs(n[i]))
    iu, iv = ((2, 1), (0, 2), (0, 1))[ax]
    return (p[iu] * k, p[iv] * k)


def extrude(b, poly, axis, a, c, mat, smooth=False):
    """Solid bar: closed 2-D section `poly` swept along `axis` ('x': (z, y) section, 'y': (x, z), 'z': (x, y)) from a to c."""
    put = {"x": lambda p, t: (t, p[1], p[0]), "y": lambda p, t: (p[0], t, p[1]), "z": lambda p, t: (p[0], p[1], t)}[axis]
    k = UVK.get(mat, 1.0)
    tmp = bmesh.new()
    v0 = [tmp.verts.new(put(p, a)) for p in poly]
    v1 = [tmp.verts.new(put(p, c)) for p in poly]
    n = len(poly)
    tmp.faces.new(v0[::-1])
    tmp.faces.new(v1)
    for i in range(n):
        tmp.faces.new((v0[i], v0[(i + 1) % n], v1[(i + 1) % n], v1[i]))
    bmesh.ops.recalc_face_normals(tmp, faces=tmp.faces[:])
    tmp.normal_update()
    mi = b._mi(mat)
    vm = {v: b._v(v.co) for v in tmp.verts}
    for f in tmp.faces:
        b._face([vm[v] for v in f.verts], mi, [box_uv(v.co, f.normal, k) for v in f.verts])
    tmp.free()


def mirror(pts, s):
    return [(p[0] * s, *p[1:]) for p in pts]


def box(b, c, s, mat, rot=None, bevel=0.003):
    b.box(c, s, mat, rot, bevel, UVK.get(mat, 1.0))


def bolt(b, p, axis, r=0.0065, mat="chrome", h=0.005):
    b.lathe([(r, -0.002), (r, h * 0.45), (r * 0.72, h)], p, axis, mat, segs=6)


# =============================================================================
# SLAT & BOTTOM BAR
# =============================================================================

def emit_slat(b):
    """Interlocking double-wall slat, origin line at the bottom, Z = 0 on the mid-plane. One surface, one draw call."""
    d = SLAT_D / 2
    # (y, z, strip) going up the outer face, over the top hook and down the back
    front = [(0.0000, 0.0030, "gasket"), (0.0034, 0.0030, "face"), (0.0036, 0.0060, "face"), (0.0078, 0.0098, "face"), (0.0170, d, "face"),
             (0.0205, 0.0082, "face"), (0.0245, 0.0082, "face"), (0.0280, d, "face"), (0.0420, 0.0100, "face"), (0.0474, 0.0056, "face"),
             (0.0476, 0.0030, "gasket"), (SLAT_H, 0.0030, "gasket")]
    back = [(SLAT_H, -0.0060, "face"), (0.0470, -d, "face"), (0.0050, -d, "face"), (0.0, -0.0060, "gasket")]
    prof = front + back
    lo, hi = SLAT_ROWS["face"]
    gm = sum(SLAT_ROWS["gasket"]) / 2
    mi = b._mi("slat")
    vs = [[b._v((x, y, z)) for x in (-0.5, 0.5)] for y, z, _ in prof]

    def v_of(y, strip):
        px = gm + (y / SLAT_H - 0.5) * 16 if strip == "gasket" else hi - y / SLAT_H * (hi - lo)
        return 1 - px / 128
    faces = []
    for i, (y, z, strip) in enumerate(prof):
        j = (i + 1) % len(prof)
        va, vb = v_of(y, strip), v_of(prof[j][0], strip)
        faces.append(b._face((vs[i][0], vs[i][1], vs[j][1], vs[j][0]), mi, ((0, va), (2, va), (2, vb), (0, vb))))
    for side in (0, 1):
        faces.append(b._face([v[side] for v in vs], mi, [((z + d) / 0.5, 1 - (lo + 40 + y * 200) / 128) for y, z, _ in prof]))
    bmesh.ops.recalc_face_normals(b.bm, faces=faces)


def emit_bottom_bar(b):
    d = SLAT_D / 2
    w = 0.494
    extrude(b, [(-d, 0.016), (-d, BAR_H - 0.006), (-0.006, BAR_H), (0.003, BAR_H), (0.0035, BAR_H - 0.005), (0.0080, BAR_H - 0.007), (d, BAR_H - 0.012),
                (d, 0.022), (0.0080, 0.016)], "x", -w, w, "metal")
    extrude(b, [(d + 0.0025, 0.060), (d + 0.0025, 0.0635), (d - 0.002, 0.0645), (d - 0.002, 0.059)], "x", -w + 0.001, w - 0.001, "chrome")     # bright bead
    # Rubber sweep: hollow bulb with a wiping lip in front
    bulb = [(0.0095 * math.cos(q), 0.0100 + 0.0100 * math.sin(q)) for q in np.linspace(0, 2 * PI, 12, endpoint=False) + PI / 2]
    extrude(b, bulb, "x", -w + 0.002, w - 0.002, "rubber")
    extrude(b, [(0.0070, 0.019), (d + 0.0015, 0.021), (d + 0.0015, 0.004), (0.0110, 0.003)], "x", -w + 0.002, w - 0.002, "rubber")
    # Tubular D-ring lift handle on three standoffs
    y, out, x = 0.043, d + 0.040, 0.350
    path = [(-x, y, d - 0.002), (-x, y, d + 0.016)] + [(-x + 0.024 * (1 - math.cos(q)), y, d + 0.016 + 0.024 * math.sin(q)) for q in np.linspace(0.3, PI / 2, 5)]
    path += [(0.0, y, out)] + [(-p[0], p[1], p[2]) for p in path[::-1]]
    b.sweep(path, 0.0095, "chrome", up=(0, 1, 0), segs=14)
    b.sweep([(0, y, d - 0.002), (0, y, out - 0.004)], 0.0070, "chrome", segs=10)
    for px in (-x, 0.0, x):
        box(b, (px, y, d + 0.0015), (0.046, 0.030, 0.005), "metal", bevel=0.0015)
        for dx in (-0.016, 0.016):
            bolt(b, (px + dx, y, d + 0.004), (0, 0, 1), 0.0038, h=0.003)
    # Keyed latch: raised escutcheon ring with the lock sunk inside it
    for s in (-1, 1):
        cx, cy = s * 0.424, 0.042
        for ox, oy, sx, sy in ((0, 0.0165, 0.058, 0.007), (0, -0.0165, 0.058, 0.007), (-0.0255, 0, 0.007, 0.028), (0.0255, 0, 0.007, 0.028)):
            box(b, (cx + ox, cy + oy, d + 0.0025), (sx, sy, 0.007), "metal", bevel=0.002)
        box(b, (cx, cy, d + 0.0010), (0.046, 0.028, 0.005), "rubber", bevel=0)           # in front of any livery film
        b.lathe([(0.0105, 0), (0.0105, 0.0035), (0.0090, 0.0050)], (cx, cy, d), (0, 0, 1), "chrome", segs=18)
        box(b, (cx, cy, d + 0.0052), (0.0020, 0.0100, 0.0008), "rubber", bevel=0)


# =============================================================================
# BAY FRAME   (opening: X -0.5..0.5, Y 0..1, truck skin on Z = 0)
# =============================================================================

def emit_mass_frame(b):
    """Jambs with real slat channels, and the sill."""
    lip, back = -0.006, -0.048                                   # channel between the front and rear lips
    for s in (-1, 1):
        sec = [(0.034, -0.010), (0.034, 0.012), (0.029, 0.018), (-0.029, 0.018), (-0.035, 0.012), (-0.035, lip), (-0.002, lip), (-0.002, back),
               (-0.035, back), (-0.035, -0.062), (0.004, -0.062), (0.004, -0.010)]
        extrude(b, [(s * (0.5 + x), z) for x, z in sec], "y", -0.004, 1.014, "metal")
        # Weather gasket in front of the curtain and a wiper behind it
        extrude(b, [(s * (0.5 + x), z) for x, z in [(-0.034, lip + 0.001), (-0.034, -0.0115), (-0.031, -0.0135), (-0.027, -0.0135), (-0.024, -0.0115), (-0.024, lip + 0.001)]],
                "y", 0.004, 0.990, "rubber")
        extrude(b, [(s * (0.5 + x), z) for x, z in [(-0.034, back - 0.001), (-0.034, -0.0405), (-0.028, -0.0395), (-0.024, back - 0.001)]], "y", 0.004, 0.990, "rubber")
        for y in (0.050, 0.330, 0.670, 0.835):
            bolt(b, (s * 0.512, y, 0.018), (0, 0, 1))
        # Aluminium channel the vertical LED strip sits in
        extrude(b, [(s * x, z) for x, z in [(0.502, -0.066), (0.484, -0.066), (0.484, -0.069), (0.498, -0.069), (0.498, -0.091), (0.484, -0.091), (0.484, -0.094), (0.502, -0.094)]],
                "y", 0.050, 0.700, "metal")
    # Sill: rolled nose, drip edge below, and a scuff plate running back over the bay floor
    extrude(b, [(-0.064, 0.002), (0.026, 0.002), (0.034, -0.003), (0.037, -0.011), (0.036, -0.022), (0.030, -0.031), (0.022, -0.035), (0.016, -0.035),
                (0.016, -0.028), (-0.010, -0.026), (-0.064, -0.020)], "x", -0.537, 0.537, "metal")
    extrude(b, [(-0.205, -0.002), (-0.205, 0.002), (-0.202, 0.0035), (-0.060, 0.0035), (-0.060, -0.002)], "x", -0.462, 0.462, "metal")
    for i in range(3):                                           # anti-skid beads rolled into the nose
        y = -0.008 - i * 0.0065
        b.sweep([(-0.520, y, 0.0362), (0.520, y, 0.0362)], 0.0020, "metal", segs=6)
    for x in (-0.512, -0.25, 0.25, 0.512):
        bolt(b, (x, 0.0018, 0.010), (0, 1, 0), 0.0055, h=0.0025)


def emit_hood(b):
    """Structural drip-rail hood, 48 mm proud. Y = 0 is the top of the opening."""
    lo = -HOOD_DROP
    sec = [(-0.012, 0.016), (0.030, 0.016), (0.041, 0.0185), (0.0475, 0.0175), (0.048, 0.008), (0.044, 0.002), (0.041, -0.006), (0.041, lo + 0.010),
           (0.036, lo + 0.001), (0.030, lo), (0.024, lo), (0.022, lo + 0.004), (0.022, -0.010), (-0.012, -0.010)]
    extrude(b, sec, "x", -0.538, 0.538, "metal")
    for s in (-1, 1):                                            # cast end caps tie the hood to the jambs
        cap = [(0.010, 0.0175), (0.0485, 0.0185), (0.0495, 0.006), (0.0435, -0.006), (0.0435, lo + 0.008), (0.036, lo - 0.0015), (0.010, lo - 0.0015)]
        extrude(b, cap, "x", s * 0.5365, s * 0.5425, "metal")
    extrude(b, [(0.0225, lo + 0.022), (0.0225, lo + 0.013), (-0.0125, lo + 0.014), (-0.0135, lo + 0.018), (-0.0105, lo + 0.021)], "x", -0.464, 0.464, "rubber")      # wiper
    for z, y in ((0.0415, -0.022), (0.0415, lo + 0.022)):        # full-length stiffening beads
        b.sweep([(-0.525, y, z - 0.0006), (0.525, y, z - 0.0006)], 0.0034, "metal", segs=8)
    for x in (-0.500, -0.36, 0.36, 0.500):
        bolt(b, (x, lo / 2, 0.041), (0, 0, 1))


def emit_drum(b):
    """Roll housing, origin on the drum axis. Open toward the front, where the curtain runs in."""
    r0, r1 = DRUM_R - 0.003, DRUM_R
    ang = [math.radians(a) for a in np.linspace(24, 308, 30)]    # 0 = front, 90 = top
    arc = [(r1 * math.cos(a), r1 * math.sin(a)) for a in ang] + [(r0 * math.cos(a), r0 * math.sin(a)) for a in ang[::-1]]
    strip_solid(b, arc, len(ang), -0.492, 0.492, "metal")
    for s in (-1, 1):
        b.lathe([(r1 + 0.004, 0), (r1 + 0.004, 0.005), (r1, 0.007)], (s * 0.488, 0, 0), (s, 0, 0), "metal", segs=36)
        b.lathe([(0.034, 0.0), (0.034, 0.010), (0.018, 0.014)], (s * 0.488, 0, 0), (-s, 0, 0), "metal", segs=16)                      # bearing
    for x in (-0.30, 0.30):                                      # mounting saddles
        rr = [(r1 + 0.0045, a) for a in ang[3:-3]]
        sad = [(r * math.cos(a), r * math.sin(a)) for r, a in rr] + [((r1 - 0.001) * math.cos(a), (r1 - 0.001) * math.sin(a)) for _, a in rr[::-1]]
        strip_solid(b, sad, len(rr), x - 0.020, x + 0.020, "metal")
    b.lathe([(0.0240, 0), (0.0240, 0.976)], (-0.488, 0, 0), (1, 0, 0), "metal", segs=16, cap=False)                                   # spring barrel
    e = ang[-1]
    u, t = Vector((math.cos(e), math.sin(e))), Vector((-math.sin(e), math.cos(e)))
    p = [u * (r0 - 0.001), u * (r1 + 0.001), u * (r1 + 0.001) + t * 0.014, u * (r0 + 0.001) + t * 0.014]
    extrude(b, [(q.x, q.y) for q in p], "x", -0.480, 0.480, "rubber")                                                                # lip brush


def strip_solid(b, sec, n, x0, x1, mat):
    """Thick curved plate along X. `sec`: n outer (z, y) points followed by n inner ones in reverse."""
    k = UVK[mat]
    mi = b._mi(mat)
    run = [0.0]
    for p, q in zip(sec, sec[1:] + sec[:1]):
        run.append(run[-1] + math.hypot(q[0] - p[0], q[1] - p[1]))
    vs = [[b._v((x, y, z)) for x in (x0, x1)] for z, y in sec]
    m = len(sec)
    faces = []
    for i in range(m):
        j = (i + 1) % m
        faces.append(b._face((vs[i][0], vs[i][1], vs[j][1], vs[j][0]), mi, ((x0 * k, run[i] * k), (x1 * k, run[i] * k), (x1 * k, run[i + 1] * k), (x0 * k, run[i + 1] * k))))
    for e in (0, 1):
        for i in range(n - 1):
            faces.append(b._face((vs[i][e], vs[i + 1][e], vs[m - 2 - i][e], vs[m - 1 - i][e]), mi, ((0, 0), (0.1, 0), (0.1, 0.01), (0, 0.01))))
    bmesh.ops.recalc_face_normals(b.bm, faces=faces)


def emit_shelf(b):
    """Adjustable tray: diamond-plate deck in a folded rim, on slotted brackets. Deck 3 mm above Y = 0, wall on Z = 0."""
    w, d = 0.4925, 0.415
    box(b, (0, 0.000, d / 2), (2 * w - 0.010, 0.006, d - 0.010), "tread", bevel=0.001)
    extrude(b, [(d - 0.006, -0.032), (d - 0.006, 0.018), (d - 0.003, 0.021), (d + 0.001, 0.018), (d + 0.001, -0.032), (d - 0.003, -0.036)], "x", -w, w, "metal")
    extrude(b, [(0.012, -0.030), (0.012, 0.016), (0.017, 0.016), (0.017, -0.030)], "x", -w, w, "metal")
    for s in (-1, 1):
        extrude(b, mirror([(w, 0.012), (w, d), (w - 0.004, d), (w - 0.004, 0.012)], s), "y", -0.034, 0.014, "metal")
        box(b, (s * 0.440, -0.022, d / 2), (0.032, 0.036, d - 0.030), "metal", bevel=0.003)        # rail the tray slides on
        box(b, (s * 0.440, -0.034, 0.020), (0.044, 0.082, 0.010), "metal", bevel=0.002)            # bracket clamped to the strut
        for y in (-0.008, -0.060):
            bolt(b, (s * 0.440, y, 0.025), (0, 0, 1), 0.0070)


def emit_led(b):
    for s in (-1, 1):
        extrude(b, mirror([(0.4985, -0.070), (0.4875, -0.072), (0.4855, -0.080), (0.4875, -0.088), (0.4985, -0.090)], s), "y", 0.056, 0.694, "led")


# =============================================================================
# BODY MASS   (visual_pivot space)
# =============================================================================

def emit_body_mass(b):
    emit_tailboard(b)
    emit_rear_framing(b)
    emit_wells(b)
    emit_chocks(b)


def emit_tailboard(b):
    # Stepping deck. Swallows the livery kit's thin tailboard (Y 0.715..0.755, Z up to 4.830)
    def plan(x, z0, z1, c):
        return [(-x, z0), (-x, z1 - c), (-x + c, z1), (x - c, z1), (x, z1 - c), (x, z0)]
    extrude(b, plan(1.138, 4.500, 4.950, 0.100), "y", 0.694, 0.766, "tread")
    rim = plan(1.142, 4.505, 4.954, 0.101)
    b.sweep([(x, 0.730, z) for x, z in rim], 0.008, "chrome", ry=0.030, up=(0, 1, 0), rect=True)
    for x, w in ((-0.68, 0.52), (0.0, 0.58), (0.68, 0.52)):      # bonded grip strips
        for z in (4.775, 4.850):
            box(b, (x, 0.7665, z), (w, 0.005, 0.034), "rubber", bevel=0.0015)
    # Step bumper: deep box section closing the underside of the body
    extrude(b, plan(1.126, 4.515, 4.905, 0.090), "y", 0.534, 0.696, "metal")
    extrude(b, plan(1.130, 4.780, 4.9095, 0.091), "y", 0.566, 0.668, "tread")
    for y in (0.5600, 0.6740):
        b.sweep([(x, y, z + 0.003) for x, z in plan(1.128, 4.530, 4.906, 0.090)], 0.006, "chrome", segs=8)
    for x in (-0.86, -0.12, 0.0, 0.12, 0.86):                    # DOT marker lights sunk in bezels
        b.lathe([(0.030, -0.004), (0.030, 0.006), (0.026, 0.009), (0.0225, 0.004)], (x, 0.617, 4.9095), (0, 0, 1), "chrome", segs=20, cap=False)
        b.lathe([(0.0230, -0.002), (0.0210, 0.005), (0.0120, 0.008)], (x, 0.617, 4.9095), (0, 0, 1), "red", segs=18)
    # Cast tow eyes on through-bolted pads
    for s in (-1, 1):
        x = s * 0.560
        box(b, (x, 0.617, 4.916), (0.150, 0.118, 0.022), "red", bevel=0.005)
        for dx in (-0.056, 0.056):
            for dy in (-0.040, 0.040):
                bolt(b, (x + dx, 0.617 + dy, 4.927), (0, 0, 1), 0.0100, h=0.010)
        ring = [(x, 0.612 + 0.036 * math.sin(q), 4.962 + 0.036 * math.cos(q)) for q in np.linspace(0, 2 * PI, 24, endpoint=False)]
        b.sweep(ring, 0.0125, "red", ry=0.0165, up=(1, 0, 0), loop=True, segs=12)
        box(b, (x, 0.612, 4.932), (0.034, 0.060, 0.022), "red", bevel=0.006)
    for s in (-1, 1):                                            # gusset plates carry the deck
        for x in (0.30, 0.95):
            extrude(b, [(4.650, 0.545), (4.650, 0.500), (4.700, 0.500), (4.860, 0.545)], "x", s * x - 0.008, s * x + 0.008, "metal")


def emit_rear_framing(b):
    for s in (-1, 1):
        # Tread-plate corner guards: wrap from the chevron panel round to the body side
        plan = [(1.014, 4.690), (1.014, 4.722), (1.092, 4.722), (1.128, 4.686), (1.128, 4.506), (1.122, 4.500), (1.060, 4.500), (1.060, 4.690)]
        extrude(b, mirror(plan, s), "y", 0.768, 2.540, "tread")
        for y in np.linspace(0.84, 2.47, 8):
            bolt(b, (s * 1.053, y, 4.722), (0, 0, 1))
            bolt(b, (s * 1.128, y, 4.530), (s, 0, 0))
        # Recess framing between the rear bay and the grab rails of the livery kit
        box(b, (s * 0.6235, 1.580, 4.7220), (0.085, 1.290, 0.016), "tread", bevel=0.003)
        for y in (0.965, 1.27, 1.58, 1.89, 2.195):
            bolt(b, (s * 0.6235, y, 4.730), (0, 0, 1))
        # Stainless grab rail on the side of each corner
        x0, x1 = 1.128, 1.176
        b.sweep(smooth_path([(s * x0, 1.000, 4.600), (s * (x1 - 0.008), 1.008, 4.600), (s * x1, 1.060, 4.600), (s * x1, 1.55, 4.600), (s * x1, 2.040, 4.600),
                             (s * (x1 - 0.008), 2.092, 4.600), (s * x0, 2.100, 4.600)], 3), 0.0160, "chrome", segs=12)
        for y in (1.000, 2.100):
            b.lathe([(0.030, -0.001), (0.030, 0.005), (0.022, 0.009)], (s * x0, y, 4.600), (s, 0, 0), "chrome", segs=18)
    box(b, (0, 0.9380, 4.7220), (1.332, 0.030, 0.016), "tread", bevel=0.003)
    box(b, (0, 2.2070, 4.7220), (1.160, 0.030, 0.016), "tread", bevel=0.003)
    # Hose-bed hand rail above the chevrons
    b.sweep(smooth_path([(-0.800, 2.570, 4.645), (-0.792, 2.570, 4.700), (-0.740, 2.570, 4.712), (0, 2.570, 4.712), (0.740, 2.570, 4.712),
                         (0.792, 2.570, 4.700), (0.800, 2.570, 4.645)], 3), 0.0150, "chrome", segs=12)


def emit_wells(b):
    for which, zc in AXLES.items():
        front = which == "front"
        x_in, proud, r_out = (0.390, 1.098, 0.766) if front else (0.330, 1.138, 0.754)
        r_well, r_in = 0.718, 0.635
        for s in (-1, 1):
            # Liner: inner wall, barrel roof and straight legs down past the body
            ang = np.linspace(0, PI, 25)
            line = [(r_well, 0.400)] + [(r_well * math.cos(a), ARCH_Y + r_well * math.sin(a)) for a in ang] + [(-r_well, 0.400)]
            mi = b._mi("rubber")
            inner = [b._v((s * x_in, y, zc + z)) for z, y in line]
            outer = [b._v((s * (proud - 0.045), y, zc + z)) for z, y in line]
            want = (G2B.to_3x3() @ Vector((s, 0, 0)))
            wall = b._face(inner, mi)
            wall.normal_update()
            if wall.normal.dot(want) < 0:
                wall.normal_flip()
            mid = G2B @ Vector((s * 0.8, ARCH_Y, zc))
            for i in range(len(line) - 1):
                f = b._face((inner[i], inner[i + 1], outer[i + 1], outer[i]), mi)
                f.normal_update()
                if f.normal.dot(mid - f.calc_center_median()) < 0:
                    f.normal_flip()
            # Polished fenderette with a rubber crown, covering the cut edge of the shell
            sec = [(r_out, proud - 0.064), (r_out, proud - 0.010), (r_out - 0.008, proud - 0.002), (r_out - 0.020, proud), (r_in + 0.030, proud - 0.003),
                   (r_in + 0.010, proud - 0.010), (r_in, proud - 0.022), (r_in, proud - 0.064)]
            path = [(1, 0, 0.535)] + [(math.cos(a), math.sin(a), ARCH_Y) for a in np.linspace(0, PI, 31)] + [(-1, 0, 0.535)]
            b.rings([[(s * x, y0 + r * sn, zc + r * c) for r, x in sec] for c, sn, y0 in path], "chrome")
            b.sweep([(s * (proud - 0.030), y0 + (r_in - 0.002) * sn, zc + (r_in - 0.002) * c) for c, sn, y0 in path], 0.008, "rubber", up=(1, 0, 0), segs=8)
            # Mudflap behind the wheel, weighted hem on BODY_BASE
            zf = zc + (0.790 if front else 0.802)
            xa, xb = (0.680, 1.060) if front else (0.400, 1.090)
            xm, w = s * (xa + xb) / 2, xb - xa
            box(b, (xm, 0.392, zf), (w, 0.300, 0.012), "rubber", bevel=0.002)
            box(b, (xm, 0.2225, zf), (w + 0.006, 0.045, 0.018), "chrome", bevel=0.003)
            box(b, (xm, 0.540, zf), (w + 0.010, 0.030, 0.026), "metal", bevel=0.003)
            for k in range(4):
                bolt(b, (xm + (k - 1.5) * w * 0.28, 0.538, zf + 0.013), (0, 0, 1), 0.0070)
        # Running gear
        if front:
            extrude(b, [(zc - 0.050, 0.420), (zc - 0.050, 0.440), (zc - 0.014, 0.446), (zc - 0.014, 0.494), (zc - 0.050, 0.500), (zc - 0.050, 0.520), (zc + 0.050, 0.520),
                        (zc + 0.050, 0.500), (zc + 0.014, 0.494), (zc + 0.014, 0.446), (zc + 0.050, 0.440), (zc + 0.050, 0.420)], "x", -0.700, 0.700, "rubber")
        else:
            b.lathe([(0.078, 0), (0.078, 0.720)], (-0.360, TYRE_R, zc), (1, 0, 0), "rubber", segs=20)
            for s in (-1, 1):                                    # belly pan where the fused duals are cut out of the shell
                box(b, (s * 0.262, 0.470, zc), (0.150, 0.010, 1.480), "rubber", bevel=0)
        for s in (-1, 1):                                        # air spring, hung from the inner wall's head
            x, zz = s * (x_in + 0.060), zc + (0.33 if front else 0.0)
            if front:
                b.lathe([(0.052, 0), (0.060, 0.030), (0.050, 0.060), (0.060, 0.090), (0.050, 0.120), (0.060, 0.150), (0.052, 0.180)], (x, 0.900, zz), (0, 1, 0), "rubber", segs=18)
                b.sweep([(x, 0.480, zz), (x, 0.905, zz)], 0.022, "metal", segs=10)


def emit_chocks(b):
    """Folding rubber wheel chocks in stainless pockets under the running boards, between the axles."""
    for s in (-1, 1):
        for z0 in (0.300, 0.640):
            x = s * 0.930
            with b.at(T(x, 0.372, z0)):
                n = 9
                curve = [(0.020 + 0.235 * i / n, 0.020 + 0.140 * (i / n) ** 1.55) for i in range(n + 1)]
                extrude(b, [(0.005, 0.0)] + [(0.005, 0.020)] + curve + [(0.275, 0.160), (0.280, 0.150), (0.280, 0.0)], "x", -0.085, 0.085, "rubber")
                for i in range(2, n):                            # moulded cleats on the tyre face
                    (za, ya), (zb, yb) = curve[i - 1], curve[i + 1]
                    box(b, (0, curve[i][1] + 0.002, curve[i][0]), (0.166, 0.010, 0.009), "rubber", R(-math.degrees(math.atan2(yb - ya, zb - za)), 0, 0), 0)
                box(b, (0, -0.004, 0.142), (0.196, 0.006, 0.300), "metal", bevel=0.002)
                for sx in (-1, 1):
                    box(b, (sx * 0.095, 0.092, 0.262), (0.006, 0.196, 0.034), "metal", bevel=0.002)
                    box(b, (sx * 0.095, 0.092, 0.020), (0.006, 0.196, 0.034), "metal", bevel=0.002)
                box(b, (s * 0.100, 0.040, 0.142), (0.006, 0.030, 0.290), "metal", bevel=0.002)
                b.sweep([(s * 0.100, 0.078, 0.110), (s * 0.116, 0.078, 0.120), (s * 0.116, 0.078, 0.170), (s * 0.100, 0.078, 0.180)], 0.005, "chrome", segs=8)


# =============================================================================
# WHEELS   (axle on the X axis, outboard toward +X)
# =============================================================================

def strip_v(strip, t):
    a, c = WHEEL_ROWS[strip]
    return 1 - (c + (a - c) * min(max(t, 0.0), 1.0)) / 1024


def ring_point(x, r, a):
    return (x, r * math.cos(a), -r * math.sin(a))                # clockwise from the top, seen from outboard


def revolve(b, prof, angles, strip, turns, close=True, rt=None):
    """prof: [(x, r, v 0..1)] inboard to outboard or over a lip. rt(i, k, x, r) may displace a vertex. Outward = left of travel, fixed by recalc."""
    mi = b._mi("wheel")
    n = len(angles)
    vs = []
    for i, (x, r, _) in enumerate(prof):
        vs.append([b._v(ring_point(*(rt(i, k, x, r) if rt else (x, r)), a)) for k, a in enumerate(angles)])
    faces = []
    for i in range(len(prof) - 1):
        v0, v1 = strip_v(strip, prof[i][2]), strip_v(strip, prof[i + 1][2])
        for k in range(n):
            m = (k + 1) % n
            u0 = angles[k] / (2 * PI) * turns
            u1 = (angles[m] / (2 * PI) + (1 if m == 0 else 0)) * turns
            faces.append(b._face((vs[i][k], vs[i][m], vs[i + 1][m], vs[i + 1][k]), mi, ((u0, v0), (u1, v0), (u1, v1), (u0, v1))))
    return faces, vs


def orient(b, faces, pick):
    """Flips faces so that each points along pick(centre), given in Godot space."""
    inv = G2B.inverted()
    for f in faces:
        f.normal_update()
        c = inv @ f.calc_center_median()
        if (inv.to_3x3() @ f.normal).dot(Vector(pick(c))) < 0:
            f.normal_flip()


def radial(c):
    return Vector((0, c.y, c.z)).normalized()


def with_v(pts):
    """Adds V by arc length to [(x, r)]."""
    run = [0.0]
    for p, q in zip(pts, pts[1:]):
        run.append(run[-1] + math.hypot(q[0] - p[0], q[1] - p[1]))
    return [(x, r, d / run[-1]) for (x, r), d in zip(pts, run)]


LUGS = 30


def tyre_angles():
    step = 2 * PI / LUGS
    return [i * step + step * f for i in range(LUGS) for f in (0.0, 0.40, 0.78, 0.82, 0.96)]


def emit_tyre(b, cx, simple=False):
    """XZY-style all-position tyre: four zigzag grooves, five ribs, open shoulder lugs. Tread radius is exactly TYRE_R at the lowest vertex."""
    side = [(0.118, 0.292), (0.136, 0.302), (0.150, 0.340), (TYRE_HALF_W, 0.400), (0.1525, 0.462), (0.1440, 0.505), (0.1390, 0.524), (0.1320, 0.5345)]
    if simple:
        side = [side[i] for i in (0, 2, 3, 5, 7)]
        angles = [2 * PI * k / 60 for k in range(60)]
    else:
        angles = tyre_angles()
    sr = [(x, r, (r - SIDE_R[0]) / (SIDE_R[1] - SIDE_R[0])) for x, r in side]
    lug = [k % 5 in (3, 4) for k in range(len(angles))]
    for s in (-1, 1):
        rows = sr if s > 0 else [sr[0], sr[3], sr[-2], sr[-1]] if not simple else sr

        def shoulder(i, k, x, r, rows=rows):
            d = 0.012 if not simple and lug[k] and i >= len(rows) - 2 else 0.0
            return cx + s * (x - d * 0.5), r - d * (1.0 if i == len(rows) - 1 else 0.3)
        faces, _ = revolve(b, rows, angles, "side", 2, rt=shoulder)
        orient(b, faces, lambda c: Vector((c.x - cx, 0, 0)).normalized() * 1.0 + radial(c) * 0.35)
    # Crown, left shoulder to right shoulder. (x, depth, zigzag amplitude, lug row)
    gw, gd = 0.0050, 0.014
    crown = [(-0.1320, 0, 0, 1), (-0.1180, 0, 0, 1)]
    if not simple:
        for g in (-0.085, -0.030, 0.0, 0.030, 0.085):
            if g == 0.0:
                crown.append((0.0, 0, 0, 0))             # centre rib: the contact line, exactly TYRE_R
                continue
            crown += [(g - gw, 0, 1, 0), (g, gd, 1, 0), (g + gw, 0, 1, 0)]
    else:
        crown += [(-0.04, 0, 0, 0), (0.04, 0, 0, 0)]
    crown += [(0.1180, 0, 0, 1), (0.1320, 0, 0, 1)]

    def base_r(x):
        return 0.5345 if abs(x) > 0.125 else TYRE_R - 0.0012 * (abs(x) / 0.118) ** 2

    def zig(i, k, x, r):
        _, _, z, l = crown[i]
        x += z * 0.0035 * (1 if (k // 2) % 2 else -1)
        return cx + x - math.copysign(0.006, x) * (1 if not simple and l and lug[k] and abs(x) > 0.125 else 0), r - (0.012 if not simple and l and lug[k] else 0)
    faces, _ = revolve(b, [(x, base_r(x) - d, (x + 0.132) / 0.264) for x, d, _, _ in crown], angles, "tread", 6, rt=zig)
    orient(b, faces, radial)


SEG = 50                       # a multiple of ten: five steps per hand hole


def even():
    return [2 * PI * k / SEG for k in range(SEG)]


def metal_ring(b, pts, strip, pick, turns=4):
    faces, vs = revolve(b, with_v(pts), even(), strip, turns)
    orient(b, faces, pick)
    return vs


def hand_hole_ring(b, x_o, r_o, x_i, r_i, hole_r, depth):
    """Annulus between r_i and r_o pierced by ten round hand holes, with walls going `depth` inboard."""
    mi = b._mi("wheel")
    faces, walls = [], []
    sec = 2 * PI / 10
    rc = (r_o + r_i) / 2

    def p3(a, r, dx=0.0):
        t = (r - r_i) / (r_o - r_i)
        return ring_point(x_i + (x_o - x_i) * t + dx, r, a)
    uv = lambda a, r: (a / (2 * PI) * 4, strip_v("alu", 0.30 + 0.35 * (r - r_i) / (r_o - r_i)))
    for i in range(10):
        a0 = i * sec
        ac = a0 + sec / 2
        edge = [(a0 + sec * k / 5, r_o) for k in range(5)] + [(a0 + sec, r_o + (r_i - r_o) * k / 2) for k in range(2)]
        edge += [(a0 + sec - sec * k / 5, r_i) for k in range(5)] + [(a0, r_i + (r_o - r_i) * k / 2) for k in range(2)]
        hole = []
        for a, r in edge:
            dx, dy = (a - ac) * rc, r - rc
            q = hole_r / math.hypot(dx, dy)
            hole.append((ac + dx * q / rc, rc + dy * q))
        ve, vh = [b._v(p3(*e)) for e in edge], [b._v(p3(*h)) for h in hole]
        vi = [b._v(p3(a, r, -depth)) for a, r in hole]
        m = len(edge)
        for k in range(m):
            j = (k + 1) % m
            faces.append(b._face((ve[k], ve[j], vh[j], vh[k]), mi, [uv(*edge[k]), uv(*edge[j]), uv(*hole[j]), uv(*hole[k])]))
            w = b._face((vh[k], vh[j], vi[j], vi[k]), mi, [uv(*hole[k]), uv(*hole[j]), (uv(*hole[j])[0], strip_v("alu", 0.7)), (uv(*hole[k])[0], strip_v("alu", 0.7))])
            walls.append((w, ac))
    orient(b, faces, lambda c: (1, 0, 0))
    inv = G2B.inverted()
    for w, ac in walls:
        w.normal_update()
        axis = Vector(ring_point(0, rc, ac))
        c = inv @ w.calc_center_median()
        if (inv.to_3x3() @ w.normal).dot(axis - Vector((0, c.y, c.z))) < 0:
            w.normal_flip()


def lathe_strip(b, prof, origin, strip, segs=12):
    """Small turned part along +X, mapped into one atlas strip."""
    o = Vector(origin)
    fs = b.lathe(prof, o, (1, 0, 0), "wheel", segs=segs)
    for f in fs:
        for q, lp in enumerate(f.loops):
            lp[b.uv].uv = ((q in (1, 2)) * 0.06, strip_v(strip, 0.35 + 0.3 * (q > 1)))


def lug_nuts(b, x, r=0.1675):
    for i in range(10):
        a = 2 * PI * (i + 0.5) / 10
        o = ring_point(x, r, a)
        lathe_strip(b, [(0.0235, -0.001), (0.0235, 0.004)], o, "chrome", 14)                                             # flange washer
        lathe_strip(b, [(0.0190, 0.003), (0.0190, 0.024), (0.0165, 0.028), (0.0110, 0.031), (0.0100, 0.044), (0.0080, 0.046)], o, "chrome", 6)


def emit_wheel_front(b):
    emit_tyre(b, 0.0)
    fwd, out = (lambda c: (1, 0, 0)), radial
    inward = lambda c: -radial(c)
    # Rim flange, drop well, disc. Steer wheels carry the disc close behind the outboard flange
    metal_ring(b, [(0.117, 0.294), (0.1235, 0.3045), (0.1310, 0.3060), (0.1350, 0.3020), (0.1345, 0.2950), (0.1290, 0.2885)], "alu", lambda c: (1, 0, 0) if c.x > 0.1315 else Vector((0.5, 0, 0)) + radial(c) * (1 if math.hypot(c.y, c.z) > 0.30 else -1))
    metal_ring(b, [(0.1290, 0.2885), (0.1050, 0.2800), (0.0780, 0.2660), (0.0640, 0.2500)], "alu", lambda c: Vector((0.4, 0, 0)) + inward(c))
    hand_hole_ring(b, 0.0640, 0.2500, 0.0730, 0.1920, 0.0225, 0.024)
    metal_ring(b, [(0.0730, 0.1920), (0.0770, 0.1900), (0.0780, 0.1400), (0.0780, 0.1120)], "alu", fwd)
    metal_ring(b, [(-0.117, 0.294), (-0.125, 0.304), (-0.133, 0.300), (-0.130, 0.288), (-0.090, 0.272), (0.0400, 0.2550), (0.0400, 0.1000)], "cast", lambda c: Vector((-0.6, 0, 0)) + inward(c))
    lug_nuts(b, 0.078)
    # Hub, oil-bath cap with sight glass
    metal_ring(b, [(0.0780, 0.1120), (0.1000, 0.1080), (0.1060, 0.1020), (0.1060, 0.0760)], "chrome", lambda c: Vector((0.5, 0, 0)) + out(c))
    metal_ring(b, [(0.1060, 0.0760), (0.1080, 0.0720), (0.1400, 0.0690), (0.1470, 0.0640), (0.1490, 0.0480)], "chrome", lambda c: Vector((0.5, 0, 0)) + out(c))
    lathe_strip(b, [(0.0480, 0.0), (0.0460, 0.0015), (0.0300, 0.0025)], (0.1482, 0, 0), "glass", 24)
    lathe_strip(b, [(0.0150, 0.0), (0.0140, 0.0070), (0.0100, 0.0090)], (0.1500, 0, 0), "chrome", 12)
    for i in range(6):
        lathe_strip(b, [(0.0060, 0), (0.0060, 0.006), (0.0045, 0.008)], ring_point(0.1060, 0.0890, 2 * PI * i / 6), "chrome", 6)
    drum(b, -0.120, 0.038)


def drum(b, x0, x1):
    """Finned brake drum, seen through the hand holes and from behind."""
    pts = [(x0, 0.070), (x0, 0.205)]
    n = 4
    for i in range(n):
        u = x0 + (x1 - x0) * (i + 0.5) / n
        pts += [(u - 0.010, 0.206), (u - 0.009, 0.214), (u + 0.009, 0.214), (u + 0.010, 0.206)]
    pts += [(x1, 0.205), (x1, 0.090)]
    metal_ring(b, pts, "cast", lambda c: (-1, 0, 0) if c.x < x0 + 1e-4 else (1, 0, 0) if c.x > x1 - 1e-4 else radial(c))


def emit_wheel_rear(b):
    emit_tyre(b, DUAL_X)
    emit_tyre(b, -DUAL_X, simple=True)
    fwd, inward = (lambda c: (1, 0, 0)), (lambda c: -radial(c))
    o = DUAL_X
    # Outer wheel: disc on the mounting plane between the tyres, so the rim reads as a deep dish
    metal_ring(b, [(o + 0.117, 0.294), (o + 0.1235, 0.3045), (o + 0.1310, 0.3060), (o + 0.1350, 0.3020), (o + 0.1345, 0.2950), (o + 0.1290, 0.2885)], "alu",
               lambda c: (1, 0, 0) if c.x > o + 0.1315 else Vector((0.5, 0, 0)) + radial(c) * (1 if math.hypot(c.y, c.z) > 0.30 else -1))
    metal_ring(b, [(o + 0.1290, 0.2885), (o + 0.0950, 0.2800), (o + 0.0200, 0.2720), (o - 0.0700, 0.2680), (o - 0.1050, 0.2600), (o - 0.1180, 0.2450)], "alu", lambda c: Vector((0.25, 0, 0)) + inward(c))
    x = o - 0.1180
    hand_hole_ring(b, x, 0.2450, x + 0.010, 0.1920, 0.0210, 0.024)
    metal_ring(b, [(x + 0.010, 0.1920), (x + 0.015, 0.1900), (x + 0.016, 0.1300), (x + 0.016, 0.1060)], "alu", fwd)
    lug_nuts(b, x + 0.016)
    # Drive-axle hub and bolted shaft flange
    h = x + 0.016
    metal_ring(b, [(h, 0.1060), (h + 0.070, 0.1020), (h + 0.076, 0.0960), (h + 0.076, 0.0600), (h + 0.092, 0.0560), (h + 0.096, 0.0500), (h + 0.096, 0.0010)], "chrome",
               lambda c: Vector((0.5, 0, 0)) + radial(c))
    for i in range(8):
        lathe_strip(b, [(0.0090, 0), (0.0090, 0.012), (0.0070, 0.015)], ring_point(h + 0.076, 0.0790, 2 * PI * i / 8), "chrome", 6)
    # Inner wheel: barrel between the tyres, back flange, drum
    metal_ring(b, [(o - 0.117, 0.294), (o - 0.130, 0.303), (o - 0.134, 0.296), (o - 0.134, 0.262)], "cast", lambda c: Vector((-1, 0, 0)) + radial(c) * 0.2)
    metal_ring(b, [(-o + 0.117, 0.294), (-o + 0.130, 0.303), (-o + 0.134, 0.296), (-o + 0.134, 0.262)], "cast", lambda c: Vector((1, 0, 0)) + radial(c) * 0.2)
    metal_ring(b, [(-o + 0.134, 0.264), (o - 0.134, 0.264)], "cast", radial)
    metal_ring(b, [(-o - 0.117, 0.294), (-o - 0.125, 0.304), (-o - 0.133, 0.300), (-o - 0.130, 0.288), (-o - 0.080, 0.272), (0.020, 0.262), (0.022, 0.100)], "cast", lambda c: Vector((-0.6, 0, 0)) + inward(c))
    drum(b, -0.300, -0.015)


# =============================================================================

def main():
    OUT.mkdir(parents=True, exist_ok=True)
    o = (0, 0, 0)
    export("v15_e9_slat_segment.glb", [("Slat", emit_slat, (0, SLAT_H / 2, 0))], 0.0)
    export("v15_e9_door_bottom_bar.glb", [("BottomBar", emit_bottom_bar, o)], 0.0)

    def at(y, z, emit):
        def run(b):
            with b.at(T(0, y, z)):
                emit(b)
        return run
    drum_at = (0, 1 - 0.012 - DRUM_R, SLAT_Z - (DRUM_R - 0.018))
    export("v15_e9_bay_mass_frame.glb", [
        ("MassFrame", emit_mass_frame, o), ("HoodHeader", at(1.0, 0, emit_hood), (0, 1, 0)), ("DrumHousing", at(drum_at[1], drum_at[2], emit_drum), drum_at),
        ("Shelf", at(0.35, -BAY_D, emit_shelf), (0, 0.35, -BAY_D)), ("LEDRails", emit_led, o)], -FRAME_BASE)
    export("v15_e9_rear_body_mass.glb", [("BodyMass", emit_body_mass, (0, BODY_BASE, 0))], BODY_BASE)
    export("v15_e9_wheel_front.glb", [("Wheel_Front", emit_wheel_front, o)], -TYRE_R)
    export("v15_e9_wheel_rear_dual.glb", [("Wheel_RearDual", emit_wheel_rear, o)], -TYRE_R)

    print("\n  textures reloaded from disk before packing:")
    for n, w, h, top in IMAGES:
        print(f"    {n:24s}{w:>5d} x {h:<5d} max RGB {top}")
    print(f"\n  {'GLB':30s}{'bytes':>11s}{'tris':>8s}{'draws':>7s}   W x H x D (m)            min_y  images  darkest max RGB")
    for n, size, tris, surf, d, lo, cnt, top in REPORT:
        print(f"  {n:30s}{size:>11,}{tris:>8,}{surf:>7d}   {d[0]:.3f} x {d[1]:.3f} x {d[2]:.3f}   {abs(lo):.3f}  {cnt:>6d}  {top if top else '-'}")
    print(f"  {len(REPORT)} GLBs, {sum(r[1] for r in REPORT):,} bytes\n  V15 ENGINE 9 SOLID MASS: ALL CHECKS PASSED")


if __name__ == "__main__":
    try:
        main()
    except Exception:       # Blender otherwise exits 0 on a Python error
        import traceback
        traceback.print_exc()
        sys.stdout.flush()
        sys.exit(1)
    finally:
        import shutil
        shutil.rmtree(TMP, ignore_errors=True)
