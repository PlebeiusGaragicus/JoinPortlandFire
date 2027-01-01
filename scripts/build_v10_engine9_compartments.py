"""
V10-B ENGINE 9 COMPARTMENTS, CROSSLAY & RIG TOOLS (Blender 5.3 BMesh + NumPy)

Run:
  /Applications/Blender.app/Contents/MacOS/Blender --background --python scripts/build_v10_engine9_compartments.py

Writes ONLY (override the folder with:  -- --out /some/dir):
  godot_sim/assets_v4/e9_rollup_door.glb       Curtain, LiftBar, Header
  godot_sim/assets_v4/e9_compartment_bay.glb   Walls, FloorCeiling, Shelf, LEDStrip, Bracket_Red, Bracket_Yellow
  godot_sim/assets_v4/e9_crosslay_hosebed.glb  Frame, Hose_Red, Hose_Yellow, Coupling_Red, Coupling_Yellow
  godot_sim/assets_v4/e9_water_nozzle.glb      NozzleBody, SpinningBumper, BailHandle
  godot_sim/assets_v4/e9_hydrant_wrench.glb    Wrench, Spanner, StorzAdapter

Conventions (Godot space, metres, min Y = 0.000)
  * X = right, Y = up, +Z = the side facing the viewer, same as build_v8_pfr_gear.py, whose mesh Builder is reused.
  * Each GLB holds several named objects because engine9_compartments.gd moves, scales or hides them separately.
  * Door: 1.00 m wide, 1.60 m tall, truck skin on Z = 0. Bay: 1 x 1 x 0.52 m, back wall on Z = 0.
  * Nozzle: fires toward -Z (Godot forward), pistol grip centred on X = Z = 0.
"""
import math
import sys
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Vector

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_v8_pfr_gear as g8  # noqa: E402
from build_v8_pfr_gear import G2B, PI, R, T, lerp, smooth_path  # noqa: E402

OUT = g8.OUT_GLB
if "--out" in sys.argv:
    OUT = Path(sys.argv[sys.argv.index("--out") + 1])

DOOR_H = 1.60
SLAT = 0.0388
RAIL_H = 0.05          # curtain starts here, on top of the lift-bar rail
HEADER_H = 0.09
BAY_D = 0.52


# =============================================================================
# TEXTURES (packed into the GLBs, nothing is written to godot_sim/textures)
# =============================================================================

def pack_image(name, rgb, data=False):
    h, w, _ = rgb.shape
    img = bpy.data.images.new(name, w, h, alpha=False)
    if data:
        img.colorspace_settings.name = "Non-Color"
    px = np.ones((h, w, 4), np.float32)
    px[..., :3] = np.flipud(np.clip(rgb, 0, 1))
    img.pixels.foreach_set(px.ravel())
    img.pack()
    return img


def normal_from_height(h, strength):
    dx = (np.roll(h, -1, 1) - np.roll(h, 1, 1)) * strength
    dy = (np.roll(h, -1, 0) - np.roll(h, 1, 0)) * strength
    n = np.dstack([-dx, dy, np.ones_like(h)])         # row 0 is the top, so +dy is OpenGL green-up
    return n / np.linalg.norm(n, axis=2, keepdims=True) * 0.5 + 0.5


def orm(rough, metal):
    return np.dstack([np.ones_like(rough), rough, np.full_like(rough, metal)])


def tex_diamond_plate():
    """Alternating +/-45 degree raised lozenges, 2 x 2 per tile."""
    n = 256
    y, x = np.mgrid[0:n, 0:n] + 0.5
    c = n / 4
    h = np.zeros((n, n))
    for i in range(-1, 5):
        for j in range(-1, 5):
            s = 1 if (i + j) % 2 else -1
            dx, dy = x - (i + 0.5) * c, y - (j + 0.5) * c
            u, v = (dx + s * dy) * 0.7071, (dx - s * dy) * 0.7071
            h = np.maximum(h, np.clip(1.25 * (1 - (u / (c * 0.56)) ** 2 - np.abs(v) / (c * 0.17)), 0, 1))
    rng = np.random.default_rng(9)
    grain = rng.random((n, n))
    alb = (0.66 + 0.14 * h + 0.03 * grain)[..., None] * np.array([0.98, 1.0, 1.02])
    return alb, normal_from_height(h, 2.6), orm(0.46 - 0.16 * h + 0.06 * grain, 0.55)


def tex_brushed():
    """Anodised aluminium: fine streaks running along V (the slat length)."""
    n = 256
    rng = np.random.default_rng(3)
    s = rng.random((1, n))
    s = (s + np.roll(s, 1, 1) * 0.5) / 1.5
    f = np.repeat(s, n, 0) + 0.10 * rng.random((n, n))
    f = np.clip(f, 0, 1)
    alb = (0.60 + 0.14 * f)[..., None] * np.array([0.99, 1.0, 1.015])
    return alb, normal_from_height(f, 0.25), orm(0.32 + 0.16 * f, 0.80)


def tex_jacket(rgb):
    """Woven double-jacket hose: warp/weft checks plus one darker tracer stripe."""
    n = 64
    y, x = np.mgrid[0:n, 0:n]
    wx, wy = np.sin(x * PI / 4) ** 2, np.sin(y * PI / 4) ** 2
    h = np.where(((x // 4) + (y // 4)) % 2, wx, wy)
    a = (0.72 + 0.28 * h)[..., None] * np.array(rgb)
    a[:, 29:34] *= 0.55
    return a, normal_from_height(h, 0.9), orm(np.full((n, n), 0.86), 0.0)


TEXTURED = {
    "diamond": tex_diamond_plate,
    "brushed": tex_brushed,
    "jacket_red": lambda: tex_jacket((0.80, 0.075, 0.07)),
    "jacket_yellow": lambda: tex_jacket((0.96, 0.78, 0.12)),
}
g8.PALETTE.update({
    "stainless": ((0.66, 0.67, 0.69), 0.9, 0.20, {}),
    "bracket_red": ((0.60, 0.012, 0.014), 0.0, 0.38, {}),
    "bracket_yellow": ((0.90, 0.56, 0.010), 0.0, 0.38, {}),
    "led_white": ((0.92, 0.96, 1.0), 0.0, 0.25, {"emit": 4.0}),
    "tft_body": ((0.055, 0.058, 0.064), 0.55, 0.34, {}),
    "vinyl_red": ((0.46, 0.012, 0.016), 0.0, 0.55, {}),
})


def get_mat(key):
    if key not in TEXTURED:
        return g8.get_mat(key)
    m = bpy.data.materials.get("E9_" + key)
    if m:
        return m
    alb, nrm, om = TEXTURED[key]()
    m = bpy.data.materials.new("E9_" + key)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out, b = nt.nodes.new("ShaderNodeOutputMaterial"), nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(b.outputs["BSDF"], out.inputs["Surface"])

    def image(suffix, arr, data):
        t = nt.nodes.new("ShaderNodeTexImage")
        t.image = pack_image(f"{key}_{suffix}", arr, data)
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
# MULTI-OBJECT EXPORT
# =============================================================================

REPORT = []


def export(fname, parts):
    """parts: [(object name, emitter, pivot in Godot space)]. Grounds the whole set at min Y = 0."""
    g8.new_scene()
    built = []
    for name, emit, pivot in parts:
        b = g8.Builder(name)
        emit(b)
        built.append((name, b, Vector(pivot)))
    low = min(v.co.z for _, b, _ in built for v in b.bm.verts)
    root = bpy.data.objects.new(Path(fname).stem, None)
    bpy.context.scene.collection.objects.link(root)
    tris, lo, hi = 0, np.full(3, 1e9), np.full(3, -1e9)
    for name, b, pivot in built:
        bm = b.bm
        for e in bm.edges:
            if len(e.link_faces) == 2 and e.calc_face_angle(0.0) > g8.SHARP_ANGLE:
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
        ob = bpy.data.objects.new(name, me)
        ob.location = p
        ob.parent = root
        bpy.context.scene.collection.objects.link(ob)
    path = OUT / fname
    bpy.ops.export_scene.gltf(filepath=str(path), export_format="GLB", export_yup=True,
                              export_materials="EXPORT")
    assert abs(lo[2]) < 5e-5, f"{fname}: min_y = {lo[2]}"
    REPORT.append((fname, path.stat().st_size, tris, len(parts), (hi[0] - lo[0], hi[2] - lo[2], hi[1] - lo[1]), abs(lo[2])))


# =============================================================================
# ROLL-UP DOOR
# =============================================================================

def emit_curtain(b):
    """Interlocking double-wall slats: convex face with a shadowed hinge groove."""
    prof = []
    n = round((DOOR_H - RAIL_H) / SLAT)
    pitch = (DOOR_H - RAIL_H) / n
    for i in range(n):
        y = RAIL_H + i * pitch
        prof += [(y, -0.0120), (y + pitch * 0.09, -0.0120), (y + pitch * 0.20, -0.0050), (y + pitch * 0.38, -0.0026),
                 (y + pitch * 0.60, -0.0020), (y + pitch * 0.82, -0.0026), (y + pitch * 0.96, -0.0050)]
    prof.append((DOOR_H, -0.0120))
    xs = (-0.5, 0.5)
    b.patch([[(x, y, z) for x in xs] for y, z in prof], "brushed", [[(y * 3.0, x * 2.0) for x in xs] for y, _ in prof], (0, 0, 1))


def emit_lift_bar(b):
    b.box((0, 0.041, -0.005), (0.998, 0.058, 0.026), "aluminum", bevel=0.004)
    b.box((0, 0.064, 0.009), (0.998, 0.008, 0.006), "stainless", bevel=0.002)
    # Hollow-bulb rubber bottom seal
    b.sweep([(-0.498, 0.0095, -0.005), (0.498, 0.0095, -0.005)], 0.0095, "rubber", ry=0.013, up=(0, 0, 1), segs=12)
    b.box((0, 0.016, -0.005), (0.996, 0.010, 0.014), "rubber", bevel=0.001)
    # Full-width stainless lift bar, ends returning to the rail as D-rings
    d = [(-0.44, 0.045, 0.006), (-0.44, 0.045, 0.030), (-0.425, 0.045, 0.040), (-0.38, 0.045, 0.042), (0.38, 0.045, 0.042),
         (0.425, 0.045, 0.040), (0.44, 0.045, 0.030), (0.44, 0.045, 0.006)]
    b.sweep(d, 0.0075, "stainless", segs=12)
    for s in (-1, 1):
        b.box((s * 0.44, 0.045, 0.009), (0.040, 0.034, 0.004), "stainless", bevel=0.0015)
        b.sweep(smooth_path([(s * 0.30, 0.045, 0.040), (s * 0.30, 0.045, 0.022), (s * 0.30, 0.045, 0.006)], 3), 0.0065, "stainless", segs=10)
        for dx in (-0.013, 0.013):
            b.lathe([(0.0035, 0), (0.0030, 0.002)], (s * 0.44 + dx, 0.045, 0.011), (0, 0, 1), "dark_steel", segs=8)


def emit_header(b):
    """Roll housing. Hides the coiled curtain when the door is up."""
    y = DOOR_H - HEADER_H / 2
    b.box((0, y, 0.006), (1.0, HEADER_H, 0.016), "aluminum", bevel=0.004)
    b.box((0, DOOR_H - HEADER_H + 0.006, 0.012), (0.99, 0.008, 0.010), "rubber", bevel=0.002)     # wiper seal
    b.lathe([(0.040, 0), (0.040, 0.97)], (-0.485, DOOR_H - 0.048, -0.052), (1, 0, 0), "aluminum", segs=20)
    for s in (-1, 1):
        b.box((s * 0.492, DOOR_H - 0.05, -0.052), (0.014, 0.096, 0.100), "dark_steel", bevel=0.002)


# =============================================================================
# COMPARTMENT BAY
# =============================================================================

def quad(b, p, u, v, facing, mat, scale):
    """Flat patch from corner p along u and v; UVs in metres * scale."""
    p, u, v = Vector(p), Vector(u), Vector(v)
    b.patch([[p, p + u], [p + v, p + u + v]], mat,
            [[(0, 0), (u.length * scale, 0)], [(0, v.length * scale), (u.length * scale, v.length * scale)]], facing)


def emit_walls(b):
    k = 1 / 0.11
    quad(b, (-0.5, 0, 0), (1, 0, 0), (0, 1, 0), (0, 0, 1), "diamond", k)
    for s in (-1, 1):
        quad(b, (s * 0.5, 0, 0), (0, 0, BAY_D), (0, 1, 0), (-s, 0, 0), "diamond", k)
        # Slotted strut the shelves and tool brackets bolt to
        for side in (-1, 1):
            b.box((s * 0.44 + side * 0.013, 0.5, 0.008), (0.006, 0.98, 0.016), "aluminum", bevel=0.001)
        b.box((s * 0.44, 0.5, 0.002), (0.022, 0.98, 0.004), "dark_steel", bevel=0)


def emit_floor_ceiling(b):
    k = 1 / 0.11
    quad(b, (-0.5, 0, 0), (1, 0, 0), (0, 0, BAY_D), (0, 1, 0), "diamond", k)
    quad(b, (-0.5, 1, 0), (1, 0, 0), (0, 0, BAY_D), (0, -1, 0), "diamond", k)


def emit_shelf(b):
    b.box((0, 0.495, 0.215), (0.985, 0.006, 0.40), "aluminum", bevel=0.002)
    b.box((0, 0.5005, 0.215), (0.955, 0.005, 0.375), "rubber", bevel=0.001)
    for z in (0.017, 0.413):
        b.box((0, 0.500, z), (0.985, 0.034, 0.005), "aluminum", bevel=0.002)
    for s in (-1, 1):
        b.box((s * 0.490, 0.478, 0.215), (0.006, 0.040, 0.38), "dark_steel", bevel=0.001)


def emit_led(b):
    b.box((0, 0.990, 0.385), (0.92, 0.018, 0.040), "aluminum", bevel=0.003)
    b.box((0, 0.979, 0.385), (0.90, 0.010, 0.026), "led_white", bevel=0.004)


def emit_bracket(mat):
    """PAC-style tool clip: wall plate, two curved fingers and a retaining strap. Grips a shaft at Z = 0.055."""
    def emit(b):
        b.box((0, 0.5, 0.005), (0.085, 0.060, 0.010), "dark_steel", bevel=0.002)
        b.box((0, 0.5, 0.020), (0.050, 0.044, 0.024), mat, bevel=0.004)
        for s in (-1, 1):
            b.sweep(smooth_path([(s * 0.018, 0.5, 0.026), (s * 0.031, 0.5, 0.040), (s * 0.033, 0.5, 0.060), (s * 0.026, 0.5, 0.078)], 4),
                    0.0045, mat, ry=0.019, up=(0, 1, 0), rect=True)
            b.lathe([(0.005, 0), (0.004, 0.003)], (s * 0.033, 0.5, 0.010), (0, 0, 1), "stainless", segs=8)
    return emit


# =============================================================================
# CROSSLAY
# =============================================================================

BED_W, BED_D = 1.78, 0.70


def emit_bed_frame(b):
    for z in (-0.344, 0.0, 0.344):
        b.box((0, 0.125, z), (BED_W, 0.25, 0.012), "aluminum", bevel=0.003)
    b.box((0, 0.006, 0), (BED_W, 0.012, BED_D), "aluminum", bevel=0.003)
    for s in (-1, 1):                                     # stainless hose rollers at both pull ends
        b.lathe([(0.016, 0), (0.016, BED_D - 0.03)], (s * 0.870, 0.030, -BED_D / 2 + 0.015), (0, 0, 1), "stainless", segs=14)
        for z in (-0.172, 0.172):
            b.box((s * 0.892, 0.060, z), (0.006, 0.050, 0.30), "vinyl_red", bevel=0.002)      # end-flap hem


def emit_bed_hose(z0, mat):
    def emit(b):
        layers, dy = 6, 0.036
        for k, dz in enumerate((-0.078, 0.078)):
            path = g8.serpentine(0.795 - 0.02 * k, dy / 2, layers, dy, 7)
            with b.at(T(0, 0.014, z0 + dz)):
                b.sweep(path, dy * 0.43, mat, ry=0.073, up=(0, 0, 1), rect=True, uv=(4.0, 14.0))
    return emit


def emit_bed_coupling(z0):
    def emit(b):
        for s in (-1, 1):
            g8.emit_coupling(b, (s * 0.60, 0.262, z0 - s * 0.07), (s, 0, 0), 0.031)
    return emit


# =============================================================================
# 1.75 in PISTOL-GRIP FOG NOZZLE   (authored firing +X, then turned to -Z)
# =============================================================================

AIM = R(0, 90, 0)            # +X -> -Z
GRIP_X = 0.0
VALVE = (0.012, 0.166)       # ball-valve centre (x, y)
BUMPER_X = 0.196


def emit_nozzle_body(b):
    vx, vy = VALVE
    with b.at(AIM):
        # Brass swivel coupling with rocker lugs; inlet at x = -0.105
        b.lathe([(0.0235, 0.004), (0.0265, 0.0), (0.0315, 0.003), (0.0315, 0.036), (0.0290, 0.040), (0.0290, 0.046), (0.0240, 0.050), (0.0225, 0.056)],
                (-0.105, vy, 0), (1, 0, 0), "brass", segs=40)
        for i in range(3):
            with b.at(T(-0.086, vy, 0) @ R(120 * i + 30, 0, 0)):
                b.box((0, 0.0325, 0), (0.030, 0.011, 0.015), "brass", bevel=0.004)
        b.lathe([(0.0225, 0), (0.0245, 0.003), (0.0245, 0.010), (0.0225, 0.013)], (-0.052, vy, 0), (1, 0, 0), "stainless", segs=32)
        # Ball-valve body
        b.ball((vx, vy, 0), (0.046, 0.033, 0.0325), "tft_body", 24, 14)
        for s in (-1, 1):
            b.lathe([(0.0175, 0), (0.0175, 0.008), (0.0150, 0.010)], (vx, vy, s * 0.028), (0, 0, s), "aluminum", segs=24)
        # Barrel, flow ring with click detents, fog shaper
        b.lathe([(0.0230, 0), (0.0230, 0.012), (0.0205, 0.016), (0.0205, 0.040), (0.0270, 0.052), (0.0310, 0.058)], (0.048, vy, 0), (1, 0, 0), "tft_body", segs=32)
        b.lathe([(0.0320, 0), (0.0335, 0.002), (0.0335, 0.024), (0.0320, 0.026)], (0.106, vy, 0), (1, 0, 0), "aluminum", segs=72,
                rfn=lambda q: 1 + 0.018 * math.cos(24 * q))
        b.lathe([(0.0330, 0), (0.0345, 0.003), (0.0345, 0.010), (0.0320, 0.014), (0.0320, 0.050), (0.0355, 0.056), (0.0355, 0.072)],
                (0.132, vy, 0), (1, 0, 0), "tft_body", segs=36)
        b.lathe([(0.0348, 0), (0.0348, 0.006)], (0.1335, vy, 0), (1, 0, 0), "red", segs=36)      # 1.75 in line colour band
        # Stream former seen down the bore
        b.lathe([(0.0285, 0), (0.0285, 0.004)], (0.204, vy, 0), (1, 0, 0), "dark_steel", segs=30)
        b.lathe([(0.0060, 0), (0.0060, 0.020), (0.0165, 0.026), (0.0165, 0.030), (0.0120, 0.032)], (0.206, vy, 0), (1, 0, 0), "stainless", segs=24)
        # Pistol grip with finger grooves, centred on the origin
        sec = []
        for i in range(15):
            t = i / 14
            y = lerp(0.0, 0.136, t)
            groove = 0.0026 * math.sin(t * PI * 8) if 0.12 < t < 0.88 else 0.0
            flare = 0.005 * max(0, 1 - t / 0.10)
            sec.append(((GRIP_X + lerp(-0.008, 0.008, t), y, 0), 0.0195 + groove + flare, 0.0155 + flare * 0.6))
        b.sweep([p for p, _, _ in sec], [a for _, a, _ in sec], "rubber", ry=[c for _, _, c in sec], up=(0, 0, 1), rect=True)
        b.box((GRIP_X + 0.010, 0.136, 0), (0.050, 0.016, 0.026), "tft_body", bevel=0.005)


def emit_bumper(b):
    """Rubber bumper with moulded fog teeth; origin on the bore axis so Godot can spin it about Z."""
    _, vy = VALVE
    with b.at(AIM):
        b.lathe([(0.0365, 0), (0.0420, 0.004), (0.0430, 0.010), (0.0430, 0.036), (0.0405, 0.043), (0.0335, 0.043), (0.0300, 0.030), (0.0300, 0.012)],
                (BUMPER_X, vy, 0), (1, 0, 0), "rubber", segs=72, rfn=lambda q: 1 + 0.022 * math.cos(18 * q))
        for i in range(18):
            a = 2 * PI * i / 18
            b.box((BUMPER_X + 0.044, vy + 0.0362 * math.cos(a), 0.0362 * math.sin(a)), (0.007, 0.0045, 0.0045), "rubber", R(math.degrees(a), 0, 0), 0.0012)
        b.lathe([(0.0433, 0), (0.0433, 0.004)], (BUMPER_X + 0.016, vy, 0), (1, 0, 0), "yellow", segs=36)


def emit_bail(b):
    """Shutoff bail in the closed (forward) position; origin on the valve axis, opens by rotating back about X."""
    vx, vy = VALVE
    with b.at(AIM @ T(vx, vy, 0)):
        for s in (-1, 1):
            b.lathe([(0.0135, 0), (0.0135, 0.006), (0.0110, 0.008)], (0, 0, s * 0.038), (0, 0, s), "stainless", segs=20)
        b.sweep(smooth_path([(0, 0, 0.0420), (0.022, 0.030, 0.0420), (0.040, 0.054, 0.0400), (0.050, 0.066, 0.026), (0.053, 0.070, 0),
                             (0.050, 0.066, -0.026), (0.040, 0.054, -0.0400), (0.022, 0.030, -0.0420), (0, 0, -0.0420)], 6),
                0.0068, "red", ry=0.0050, up=None, segs=12)
        b.lathe([(0.0095, 0), (0.0105, 0.004), (0.0105, 0.040), (0.0095, 0.044)], (0.053, 0.070, -0.022), (0, 0, 1), "rubber", segs=18)


# =============================================================================
# HYDRANT KIT   (wall-mounted: back on Z = 0)
# =============================================================================

def emit_wrench(b):
    """Adjustable-style hydrant wrench, pentagon socket for Portland operating nuts, hook spanner on the head."""
    x, z = -0.130, 0.034
    b.sweep([(x, 0.012, z), (x, 0.350, z)], 0.0120, "chrome", segs=20)
    b.lathe([(0.0135 if i % 2 else 0.0126, 0.030 + i * 0.005) for i in range(25)], (x, 0, z), (0, 1, 0), "chrome", segs=16)   # knurl
    b.lathe([(0.0100, 0), (0.0155, 0.004), (0.0155, 0.016), (0.0120, 0.022)], (x, 0.0, z), (0, 1, 0), "chrome", segs=20)
    cy = 0.398
    # Ring head with a true pentagon bore
    n = 60
    outer = [(0.050 * math.cos(2 * PI * i / n), 0.050 * math.sin(2 * PI * i / n)) for i in range(n)]
    inner = []
    for i in range(n):
        a = 2 * PI * i / n
        k = (a - PI / 2 + PI / 5) % (2 * PI / 5) - PI / 5
        r = 0.0245 / math.cos(k) if abs(k) < PI / 5 else 0.0245 / math.cos(PI / 5)
        inner.append((r * math.cos(a), r * math.sin(a)))
    h = 0.017

    def ring(p, dz, s=1.0):
        return [(x + q[0] * s, cy + q[1] * s, z + dz) for q in p]
    b.rings([ring(outer, -h, 0.94), ring(outer, -h * 0.75), ring(outer, h * 0.75), ring(outer, h, 0.94),
             ring(inner, h, 1.06), ring(inner, h * 0.8), ring(inner, -h * 0.8), ring(inner, -h, 1.06)], "chrome", cap=False, loop=True)
    b.sweep([(x, 0.330, z), (x, 0.356, z)], [0.0130, 0.0200], "chrome", ry=[0.0125, 0.0140], up=(0, 0, 1), rect=True)
    b.sweep(smooth_path([(x + 0.040, cy + 0.024, z), (x + 0.062, cy + 0.030, z), (x + 0.076, cy + 0.014, z), (x + 0.070, cy - 0.006, z)], 5),
            0.0065, "chrome", ry=0.010, up=(0, 0, 1), rect=True)


def emit_spanner(b):
    x, z = 0.0, 0.022
    b.sweep([(x, 0.0, z), (x, 0.012, z), (x, 0.240, z), (x, 0.262, z)], [0.010, 0.0140, 0.0110, 0.0125], "chrome", ry=0.0055, up=(0, 0, 1), rect=True)
    arc = [(x + 0.052 - 0.052 * math.cos(a), 0.262 + 0.052 * math.sin(a), z) for a in np.linspace(0, PI * 0.93, 18)]
    b.sweep(arc, [lerp(0.0125, 0.0075, i / 17) for i in range(18)], "chrome", ry=0.0055, up=(0, 0, 1), rect=True)
    b.lathe([(0.0062, 0), (0.0062, 0.020), (0.0045, 0.022)], (arc[-1][0] - 0.003, arc[-1][1], z - 0.010), (0, 0, 1), "chrome", segs=12)
    b.lathe([(0.0085, 0), (0.0085, 0.0012)], (x, 0.022, z + 0.0050), (0, 0, 1), "dark_steel", segs=16)


def emit_storz(b):
    """4 in Storz to 2.5 in NH adapter, Storz face toward the viewer."""
    c = (0.190, 0.082, 0.004)
    b.lathe([(0.030, 0.0), (0.040, 0.0), (0.0425, 0.004), (0.0425, 0.036), (0.036, 0.042), (0.040, 0.050), (0.060, 0.062), (0.074, 0.066),
             (0.074, 0.092), (0.070, 0.096), (0.056, 0.096), (0.054, 0.088), (0.046, 0.088), (0.044, 0.060), (0.030, 0.050)], c, (0, 0, 1), "brass", segs=48)
    b.lathe([(0.0455, 0), (0.0455, 0.005), (0.0530, 0.005), (0.0530, 0)], (c[0], c[1], c[2] + 0.0885), (0, 0, 1), "rubber", segs=40, cap=False)
    for i in range(2):                                    # interlocking Storz hooks
        for q in np.linspace(0, 0.75, 7):
            a = PI * i + q
            b.box((c[0] + 0.063 * math.cos(a), c[1] + 0.063 * math.sin(a), c[2] + 0.101), (0.011, 0.0095, 0.012), "brass", R(0, 0, math.degrees(a)), 0.0015)
    for i in range(4):
        a = PI / 4 + PI / 2 * i
        b.box((c[0] + 0.0765 * math.cos(a), c[1] + 0.0765 * math.sin(a), c[2] + 0.079), (0.011, 0.018, 0.020), "brass", R(0, 0, math.degrees(a)), 0.003)


# =============================================================================

def main():
    OUT.mkdir(parents=True, exist_ok=True)
    o = (0, 0, 0)
    export("e9_rollup_door.glb", [("Curtain", emit_curtain, (0, RAIL_H, 0)), ("LiftBar", emit_lift_bar, o), ("Header", emit_header, (0, DOOR_H, 0))])
    export("e9_compartment_bay.glb", [
        ("Walls", emit_walls, o), ("FloorCeiling", emit_floor_ceiling, o), ("Shelf", emit_shelf, (0, 0.503, 0)),
        ("LEDStrip", emit_led, (0, 1.0, 0)),
        ("Bracket_Red", lambda b: _at(b, T(-0.18, 0.28, 0), emit_bracket("bracket_red")), (-0.18, 0.78, 0)),
        ("Bracket_Yellow", lambda b: _at(b, T(0.18, 0.28, 0), emit_bracket("bracket_yellow")), (0.18, 0.78, 0))])
    export("e9_crosslay_hosebed.glb", [
        ("Frame", emit_bed_frame, o), ("Hose_Red", emit_bed_hose(-0.172, "jacket_red"), (0, 0.014, -0.172)),
        ("Hose_Yellow", emit_bed_hose(0.172, "jacket_yellow"), (0, 0.014, 0.172)),
        ("Coupling_Red", emit_bed_coupling(-0.172), (0, 0.014, -0.172)), ("Coupling_Yellow", emit_bed_coupling(0.172), (0, 0.014, 0.172))])
    vx, vy = VALVE
    export("e9_water_nozzle.glb", [("NozzleBody", emit_nozzle_body, o), ("SpinningBumper", emit_bumper, (0, vy, -BUMPER_X)),
                                   ("BailHandle", emit_bail, (0, vy, -vx))])
    export("e9_hydrant_wrench.glb", [("Wrench", emit_wrench, (-0.130, 0, 0.034)), ("Spanner", emit_spanner, o), ("StorzAdapter", emit_storz, (0.190, 0.082, 0))])

    print(f"\n  {'GLB':28s}{'bytes':>11s}{'tris':>8s}{'objs':>6s}   W x H x D (m)            min_y")
    for n, size, tris, objs, d, lo in REPORT:
        print(f"  {n:28s}{size:>11,}{tris:>8,}{objs:>6d}   {d[0]:.3f} x {d[1]:.3f} x {d[2]:.3f}   {lo:.3f}")
    print(f"  {len(REPORT)} GLBs, {sum(r[1] for r in REPORT):,} bytes, {sum(r[2] for r in REPORT):,} tris")


def _at(b, m, emit):
    with b.at(m):
        emit(b)


if __name__ == "__main__":
    try:
        main()
    except Exception:       # Blender otherwise exits 0 on a Python error
        import traceback
        traceback.print_exc()
        sys.stdout.flush()
        sys.exit(1)
