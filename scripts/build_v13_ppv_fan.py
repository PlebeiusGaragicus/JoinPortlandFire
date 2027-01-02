"""
V15M BLOWHARD BH-20 QUICKEE COMPACT BATTERY PPV FAN (Blender 5.3 BMesh + NumPy)

Run:
  /Applications/Blender.app/Contents/MacOS/Blender --background --python-exit-code 1 \\
      --python scripts/build_v13_ppv_fan.py

Writes ONLY:
  godot_sim/assets_v4/v13_ppv_fan.glb   Body, FanBlades
      FanBlades origin sits on the shaft and its local Z runs along the shaft, so
      overhaul_and_ventilation.gd spins it with rotate_object_local(Vector3.BACK, a)
      with zero wobble.

Authentic PF&R (the user's own station) BlowHard BH-20 Quickee
(https://www.blowhardfans.com): compact 21" x 21" x 10 1/4" battery-powered positive
pressure fan, matte-charcoal injection-moulded polymer shroud with high-vis amber
bumpers and carry handle, Ergo-Fold folding frame with rear wheels and front feet,
integrated Li-Ion battery pack with a 4-bar green LED charge strip, rotary speed
dial, AC shore-power plug cover, and twin white LED doorway path lights on the upper
front bezel. 20" (0.508 m) swept High-Flow Jet(TM) propeller. No gas engine.
Conventions (Godot space, metres, min Y = 0.000): air leaves toward -Z, wheels and
control panel at +Z, origin between the feet.
"""
import json
import math
import struct
import sys
from pathlib import Path

import numpy as np
from mathutils import Vector

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_v12_extrication_and_ems as kit  # noqa: E402
from build_v12_extrication_and_ems import BLACK, FONT_BLACK, FONT_SANS, PI, R, T, WHITE, bolt, put, smooth_path, tube  # noqa: E402

FILE = "v13_ppv_fan.glb"
TRIS = (5500, 9900)
MAX_SURFACES = 3

# Real BH-20 Quickee: 21 x 21 x 10 1/4 in = 0.533 x 0.533 x 0.26 m, 20 in (0.508 m) prop
AY = 0.295                         # shaft centreline height (shroud raised on kickstand)
HALF = 0.258                       # half-extent of the rounded-square shroud
CORNER = 0.084                     # rrect corner radius
RI = 0.255                         # bore radius: 20 in prop (0.254 m) with 1 mm tip clearance
ZF = -0.125                        # shroud front
ZB = +0.125                        # shroud back
SHAFT = (0.0, AY, 0.0)             # shaft pivot, middle of the bore, on the axis
DETAIL = 0.58
ROUND = 20

CHARCOAL = (0.075, 0.080, 0.086)
AMBER = (0.99, 0.69, 0.04)         # high-vis safety yellow-amber (BlowHard accent)
LED_GREEN = (0.20, 0.99, 0.30)
LAMP_WHITE = (1.0, 0.98, 0.94)
BEZEL_BLK = (0.13, 0.135, 0.145)


# =============================================================================
# ATLAS
# =============================================================================

def decal_side(img):
    """BLOWHARD / BH-20 QUICKEE side plate."""
    H, W, _ = img.shape
    img[:] = CHARCOAL
    img[int(H * 0.04):int(H * 0.11), :] = AMBER
    img[int(H * 0.89):int(H * 0.96), :] = AMBER
    put(img, "BLOWHARD", W * 0.5, H * 0.40, FONT_BLACK, (0.97, 0.97, 0.95), width=W * 0.90, height=H * 0.38)
    put(img, "BH-20 QUICKEE", W * 0.5, H * 0.73, FONT_SANS, AMBER, width=W * 0.78, height=H * 0.20)


def decal_panel(img):
    """Control panel face: Li-Ion label, 4 green LED bars (glow), speed dial legend."""
    H, W, _ = img.shape
    y, x = np.mgrid[0:H, 0:W]
    glow = np.zeros((H, W))
    img[:] = (0.09, 0.10, 0.11)
    put(img, "BLOWHARD Li-Ion 28V", W * 0.5, H * 0.16, FONT_BLACK, (0.97, 0.97, 0.94), width=W * 0.90, height=H * 0.20)
    for k in range(4):
        cx = W * (0.14 + 0.24 * k)
        m = (np.abs(x - cx) < W * 0.076) & (np.abs(y - H * 0.43) < H * 0.12)
        img[m] = LED_GREEN
        glow[m] = 0.85
    put(img, "0    I    II   III", W * 0.50, H * 0.74, FONT_SANS, AMBER, width=W * 0.76, height=H * 0.14)
    put(img, "20\" HIGH-FLOW JET", W * 0.50, H * 0.92, FONT_SANS, (0.90, 0.90, 0.88), width=W * 0.80, height=H * 0.10)
    return glow


def decal_warn(img):
    """Rear KEEP CLEAR chevron plate."""
    H, W, _ = img.shape
    img[:, :int(W * 0.26)] = AMBER
    put(img, "!", W * 0.13, H * 0.50, FONT_BLACK, BLACK, height=H * 0.66)
    put(img, "KEEP CLEAR", W * 0.60, H * 0.34, FONT_BLACK, BLACK, width=W * 0.64, height=H * 0.22)
    put(img, "20\" HIGH-FLOW JET", W * 0.60, H * 0.70, FONT_SANS, BLACK, width=W * 0.72, height=H * 0.18)


TILES = {
    "shroud":   ((0, 0), (CHARCOAL, 0.52, 0.0, "composite", 41)),
    "amber":    ((1, 0), (AMBER, 0.33, 0.0, "paint", 43)),
    "black":    ((2, 0), ((0.11, 0.12, 0.13), 0.60, 0.0, "composite", 45)),
    "aluminum": ((3, 0), ((0.74, 0.75, 0.77), 0.38, 0.85, "forged", 47)),
    "chrome":   ((0, 1), ((0.88, 0.89, 0.91), 0.18, 1.0, "paint", 49)),
    "rubber":   ((1, 1), ((0.095, 0.095, 0.100), 0.88, 0.0, "knurl", 51)),
    "lamp":     ((2, 1), (LAMP_WHITE, 0.22, 0.0, "plain", 53, 1.0)),
    "bezel":    ((3, 1), (BEZEL_BLK, 0.48, 0.0, "composite", 55)),
}
DECALS = {
    "d_side":   ((0, 512, 768, 256), CHARCOAL, decal_side, 0.34),
    "d_panel":  ((768, 512, 256, 128), CHARCOAL, decal_panel, 0.36),
    "d_warn":   ((768, 640, 256, 128), AMBER, decal_warn, 0.40),
}


# =============================================================================
# GEOMETRY HELPERS
# =============================================================================

def rrect_at(w, h, r, a):
    """Boundary point on a (w x h) rounded rectangle with corner radius r, along angle a from centre."""
    dx, dy = math.cos(a), math.sin(a)
    tx = (w / 2) / max(abs(dx), 1e-9)
    ty = (h / 2) / max(abs(dy), 1e-9)
    t = min(tx, ty)
    px, py = t * dx, t * dy
    if abs(px) > w / 2 - r and abs(py) > h / 2 - r:
        cx = math.copysign(w / 2 - r, px)
        cy = math.copysign(h / 2 - r, py)
        B = -2 * (cx * dx + cy * dy)
        C = cx * cx + cy * cy - r * r
        disc = B * B - 4 * C
        if disc > 0:
            t = (-B + math.sqrt(disc)) / 2
            px, py = t * dx, t * dy
    return px, py


def ring_rrect(w, h, r, z, n=32):
    return [(px, AY + py, z) for i in range(n) for (px, py) in [rrect_at(w, h, r, 2 * PI * i / n)]]


def ring_circle(r, z, n=32):
    return [(r * math.cos(2 * PI * i / n), AY + r * math.sin(2 * PI * i / n), z) for i in range(n)]


def hoop(b, r, z, wire, mat, n=20):
    """Chrome wire ring with a 4-sided section."""
    rgs = []
    for dr, dz in ((wire, 0), (0, wire), (-wire, 0), (0, -wire)):
        rgs.append([((r + dr) * math.cos(2 * PI * i / n), AY + (r + dr) * math.sin(2 * PI * i / n), z + dz) for i in range(n)])
    b.rings(rgs, mat, loop=True)


def slat(b, c, s, mat):
    """Plain 12-triangle box for thin fins and tabs."""
    hx, hy, hz = (v / 2 for v in s)
    x, y, z = c
    b.rings([[(x + i * hx, y + j * hy, z + k * hz) for i, j in ((-1, -1), (1, -1), (1, 1), (-1, 1))] for k in (-1, 1)], mat)


def decal_quad(b, key, c, w, h, face):
    """Flat label of w x h metres centred on c, facing +/-X or +/-Z."""
    fx, _, fz = face
    right = Vector((fz, 0, -fx))
    c = Vector(c)
    rows = [[tuple(c + right * (u * w / 2) + Vector((0, v * h / 2, 0))) for u in (-1, 1)] for v in (-1, 1)]
    b.patch(rows, key, [[(0, 0), (1, 0)], [(0, 1), (1, 1)]], face)


def decal_top(b, key, c, w, d):
    """Flat label on a horizontal +Y surface."""
    cx, cy, cz = c
    rows = [[(cx + i * w / 2, cy, cz + j * d / 2) for i in (-1, 1)] for j in (-1, 1)]
    b.patch(rows, key, [[(0, 0), (1, 0)], [(0, 1), (1, 1)]], (0, 1, 0))


# =============================================================================
# GEOMETRY: BODY
# =============================================================================

def emit_shroud(b):
    """Rounded-square charcoal-black polymer shroud with a 20 in circular bore.
    Single unified cross-section lofted around the bore axis, so the four sides
    (outer shell, inner bore, front and rear annuli) are one manifold piece."""
    N = 32
    bore_r = RI
    rings_list = [
        ring_circle(bore_r, ZB - 0.004, N),                                                # rear inner edge of bore
        ring_circle(bore_r, ZF + 0.004, N),                                                # front inner edge of bore
        ring_rrect(HALF * 2 - 0.008, HALF * 2 - 0.008, CORNER - 0.002, ZF + 0.004, N),     # front annulus outer
        ring_rrect(HALF * 2 + 0.020, HALF * 2 + 0.020, CORNER + 0.004, ZF - 0.024, N),     # flared front bezel
        ring_rrect(HALF * 2,         HALF * 2,         CORNER,         (ZF + ZB) / 2, N),  # mid outer shell
        ring_rrect(HALF * 2 + 0.014, HALF * 2 + 0.014, CORNER + 0.003, ZB + 0.016, N),     # rear lip
        ring_rrect(HALF * 2 - 0.008, HALF * 2 - 0.008, CORNER - 0.002, ZB - 0.004, N),     # rear annulus outer
    ]
    b.rings(rings_list, "shroud", closed=True, cap=False, loop=True)

    # Amber side bumpers: thin raised strips at the four vertical corners of the shroud
    for side in (-1, 1):
        for y in (AY - HALF * 0.75, AY + HALF * 0.75):
            slat(b, (side * (HALF + 0.004), y, 0.0), (0.006, 0.020, 0.200), "amber")
        for z in (ZF + 0.010, ZB - 0.010):
            slat(b, (side * (HALF + 0.004), AY, z), (0.006, 0.120, 0.018), "amber")

    # Side BLOWHARD / BH-20 QUICKEE decal plates (centred on each vertical side face)
    for side in (-1, 1):
        decal_quad(b, "d_side", (side * (HALF + 0.003), AY, 0.0), 0.196, 0.066, (side, 0, 0))

    # Rear KEEP CLEAR chevron decal, centred below the control panel
    decal_quad(b, "d_warn", (0.0, AY - HALF * 0.55, ZB + 0.013), 0.200, 0.050, (0, 0, 1))


def emit_grilles(b):
    """Concentric chrome wire safety grilles, front and back, with a central hub cap and spokes."""
    for z_ in (ZF - 0.008, ZB + 0.008):
        sign = -1 if z_ < 0 else 1
        for r in (0.054, 0.108, 0.162, 0.212, 0.244):
            hoop(b, r, z_, 0.0030, "chrome", 22)
        # Central nose cap
        b.lathe([(0.050, 0.0), (0.050, 0.004), (0.040, 0.010), (0.022, 0.014)],
                (0, AY, z_), (0, 0, sign), "aluminum", segs=18)
        # Radial spokes
        for k in range(12):
            a = 2 * PI * k / 12
            u = (math.cos(a), math.sin(a))
            b.sweep([(0.050 * u[0], AY + 0.050 * u[1], z_),
                     (0.170 * u[0], AY + 0.170 * u[1], z_),
                     (0.244 * u[0], AY + 0.244 * u[1], z_ + sign * 0.002)],
                    0.0028, "chrome", segs=6)


def emit_frame(b):
    """Ergo-Fold folding frame: tubular aluminium side plates with amber tilt brackets,
    rubber front feet flush with the shroud, rear transport wheels on a live axle tucked
    against the rear, and a high-vis amber carry handle on top."""
    x_frame = HALF + 0.006
    for side in (-1, 1):
        x = side * x_frame
        # Closed tubular side loop, hugging the shroud footprint
        b.sweep(smooth_path([
            (x, 0.028, ZF + 0.010), (x, AY - HALF * 0.85, ZF + 0.005),
            (x, AY - HALF * 0.85, (ZF + ZB) / 2), (x, AY - HALF * 0.85, ZB - 0.005),
            (x, 0.080, ZB + 0.028), (x, 0.028, ZB - 0.010), (x, 0.028, ZF + 0.010),
        ], 2), 0.0085, "aluminum", segs=10, loop=True)
        # Front rubber foot (flush with shroud front)
        b.box((x, 0.020, ZF + 0.028), (0.034, 0.040, 0.046), "rubber", bevel=0.004)
        # Tilt bracket with amber angle marks
        b.lathe([(0.038, -0.004), (0.046, 0.002), (0.046, 0.010), (0.038, 0.016)],
                (x, AY - HALF + 0.018, 0.010), (side, 0, 0), "bezel", segs=16)
        for ang in (-10, 0, 10, 20):
            a = math.radians(ang)
            slat(b, (side * (x_frame + 0.006),
                     AY - HALF + 0.018 + 0.028 * math.sin(a),
                     0.010 + 0.028 * math.cos(a)), (0.002, 0.005, 0.004), "amber")
        # Cross-brace clamp to the shroud wall
        tube(b, [(x, AY - HALF * 0.45, 0.0), (side * (HALF + 0.001), AY - HALF * 0.45, 0.0)], 0.0060, "aluminum", 8)
    # Rear live axle and transport wheels, tucked against the back
    wr, wz = 0.060, ZB + 0.028
    tube(b, [(-x_frame - 0.016, wr, wz), (x_frame + 0.016, wr, wz)], 0.0075, "chrome", 10)
    for side in (-1, 1):
        x = side * (x_frame + 0.020)
        b.rings([[(x + dx, wr + q * math.cos(2 * PI * i / 18), wz + q * math.sin(2 * PI * i / 18)) for i in range(18)]
                 for dx, q in ((-0.011, 0.044), (-0.013, wr - 0.006), (-0.008, wr), (0.008, wr), (0.013, wr - 0.006), (0.011, 0.044))],
                "rubber", loop=True)
        b.lathe([(0.017, -0.009), (0.019, -0.004), (0.019, 0.004), (0.017, 0.009)], (x, wr, wz), (1, 0, 0), "amber", segs=14)
    # Carry handle on top (amber overmould over a straight aluminium bar)
    hy = AY + HALF + 0.024
    hz = -0.010
    b.sweep([(-HALF * 0.62, hy, hz), (HALF * 0.62, hy, hz)], 0.0110, "amber", segs=ROUND, cap=True)
    for side in (-1, 1):
        tube(b, [(side * HALF * 0.62, hy, hz), (side * HALF * 0.62, AY + HALF - 0.004, hz)], 0.0090, "aluminum", 10)
        bolt(b, (side * HALF * 0.62, AY + HALF - 0.010, hz), (0, 1, 0), 0.005)


def emit_controls(b):
    """Integrated Li-Ion battery compartment on the upper back of the shroud, with a
    4-bar charge LED strip, rotary speed dial, AC shore-power plug cover, and twin
    white LED doorway path lights on the upper front bezel."""
    # Battery/control compartment: small rounded-square box on the upper rear face of the shroud
    bx = 0.0
    by = AY + HALF * 0.55
    bz = ZB + 0.028
    b.box((bx, by, bz), (0.220, 0.130, 0.048), "shroud", bevel=0.010)
    # Top panel decal (4 green LED bars + Li-Ion label + speed legend)
    decal_top(b, "d_panel", (bx, by + 0.072, bz - 0.010), 0.208, 0.086)
    # Rotary speed dial on the right end of the top panel
    knob_c = (0.075, by + 0.072, bz + 0.016)
    b.lathe([(0.020, 0.0), (0.024, 0.004), (0.024, 0.014), (0.017, 0.018)], knob_c, (0, 1, 0), "bezel", segs=16)
    slat(b, (knob_c[0] + 0.012, knob_c[1] + 0.017, knob_c[2]), (0.010, 0.004, 0.005), "amber")   # pointer tab
    # AC shore-power plug cover on the left end (hinged square flap with latch knob)
    plug_c = (-0.080, by + 0.050, bz + 0.026)
    b.box(plug_c, (0.046, 0.040, 0.004), "bezel", bevel=0.002)
    b.lathe([(0.009, 0.0), (0.009, 0.006)], (plug_c[0], plug_c[1], plug_c[2] + 0.006), (0, 0, 1), "chrome", segs=10)
    slat(b, (plug_c[0], plug_c[1] - 0.023, plug_c[2]), (0.030, 0.004, 0.004), "amber")           # latch hinge strip
    # Battery cell indicator ribs on the side face of the compartment
    for side in (-1, 1):
        for k in range(3):
            slat(b, (side * 0.112, by - 0.046 + 0.028 * k, bz), (0.005, 0.014, 0.036), "aluminum")
    # Twin white LED doorway path lights on the upper front bezel (aim forward, -Z)
    for side in (-1, 1):
        cx = side * 0.118
        cy = AY + HALF - 0.004
        cz = ZF - 0.028
        b.lathe([(0.020, 0.0), (0.020, 0.006), (0.017, 0.010)], (cx, cy, cz), (0, 0, -1), "bezel", segs=14)
        b.lathe([(0.016, -0.001), (0.016, 0.004), (0.011, 0.008)], (cx, cy, cz - 0.001), (0, 0, -1), "lamp", segs=14)


def emit_body(b):
    emit_shroud(b)
    emit_grilles(b)
    emit_frame(b)
    emit_controls(b)


# =============================================================================
# GEOMETRY: FAN BLADES (spins on local Z with rotate_object_local(Vector3.BACK, a))
# =============================================================================

def emit_blades(b):
    """Swept multi-blade High-Flow Jet impeller. Hub lathed on the shaft, seven airfoil
    blades pitched so the controller's rotation throws air to -Z. The whole part is
    built relative to SHAFT: the export re-parents it with SHAFT as its node origin,
    so the node's local Z axis runs along the shaft."""
    x0, y0, z0 = SHAFT
    with b.at(T(x0, y0, z0)):
        # Charcoal hub with nose cap, lathed around local Z (= the shaft axis)
        b.lathe([(0.030, 0.038), (0.046, 0.032), (0.050, -0.018), (0.040, -0.040), (0.014, -0.050)],
                (0, 0, 0), (0, 0, 1), "black", segs=24)
        # Mounting bolt ring on the hub face
        for k in range(6):
            with b.at(R(0, 0, 360 * k / 6)):
                bolt(b, (0.028, 0.012, -0.042), (0, 0, -1), 0.0035)
        # Seven swept airfoil blades
        for k in range(7):
            with b.at(R(0, 0, 360 * k / 7)):
                rings_ = []
                for r, chord, pitch in ((0.046, 0.058, 54), (0.094, 0.082, 43),
                                        (0.150, 0.090, 34), (0.200, 0.086, 27),
                                        (0.230, 0.078, 24), (0.248, 0.058, 22)):
                    p = math.radians(pitch)
                    thick = 0.100 * chord
                    sec = []
                    for u, t in ((0, 0), (0.08, 0.60), (0.30, 1.0), (0.65, 0.66),
                                 (1.0, 0.05), (0.65, -0.16), (0.30, -0.34), (0.08, -0.36)):
                        camber = 0.085 * chord * 4 * u * (1 - u)
                        s, n = (0.5 - u) * chord, camber + t * thick
                        sec.append((r, s * math.cos(p) + n * math.sin(p), s * math.sin(p) - n * math.cos(p)))
                    rings_.append(sec)
                b.rings(rings_, "black", mats=["black"] * 4 + ["amber"])


# =============================================================================
# MAIN
# =============================================================================

def main():
    path = kit.OUT / FILE
    kit.export(FILE, [("Body", emit_body, (0, 0, 0)), ("FanBlades", emit_blades, SHAFT)],
               TILES, DECALS, 2.2, DETAIL)
    kit.check_glb(path, TRIS, ("Body", "FanBlades"))

    # Detailed post-export verification beyond kit.check_glb
    data = path.read_bytes()
    jl = struct.unpack_from("<I", data, 12)[0]
    g = json.loads(data[20:20 + jl])
    blob = data[20 + jl + 8:]

    surfaces = sum(len(m["primitives"]) for m in g["meshes"])
    assert surfaces <= MAX_SURFACES, f"{surfaces} surfaces"

    # FanBlades pivot on the shaft: offset from axis, tip inside the bore
    blades = next(n for n in g["nodes"] if n["name"] == "FanBlades")
    body = next(n for n in g["nodes"] if n["name"] == "Body")
    a = g["accessors"][g["meshes"][blades["mesh"]]["primitives"][0]["attributes"]["POSITION"]]
    off = max(abs(a["min"][k] + a["max"][k]) for k in (0, 1))
    reach = max(a["max"][:2])
    assert off < 0.02, f"FanBlades off axis by {off:.3f} m"
    assert reach < RI, f"FanBlades tip {reach:.3f} m touches the {RI:.3f} m bore"

    # Sticky brightness check: every embedded PNG must peak at RGB >= 230
    import bpy  # noqa: E402
    peaks = {}
    for i, im in enumerate(g["images"]):
        bv = g["bufferViews"][im["bufferView"]]
        png = kit.TMP / f"peak_{path.stem}_{i}.png"
        png.write_bytes(blob[bv.get("byteOffset", 0):bv.get("byteOffset", 0) + bv["byteLength"]])
        img = bpy.data.images.load(str(png))
        img.colorspace_settings.name = "Non-Color"
        px = np.empty(len(img.pixels), np.float32)
        img.pixels.foreach_get(px)
        rgb = px.reshape(-1, img.channels)[:, :3] * 255
        peaks[im["name"]] = float(rgb.max())
        bpy.data.images.remove(img)
    for name, peak in peaks.items():
        assert peak >= 230, f"{name}: max RGB {peak:.1f} (want >= 230)"

    print(f"\n  v13_ppv_fan.glb verified")
    print(f"    Body.translation    {[round(v, 4) for v in body.get('translation', [0, 0, 0])]}")
    print(f"    FanBlades.translation {[round(v, 4) for v in blades.get('translation', [0, 0, 0])]}  (pivot on the shaft)")
    print(f"    blade reach {reach:.3f} m in a {RI:.3f} m bore (clearance {(RI - reach) * 1000:.1f} mm)")
    print(f"    blade off axis {off * 1000:.2f} mm")
    print(f"    surfaces {surfaces}  <=  {MAX_SURFACES}")
    print("    PNG peak RGB (all must be >= 230):")
    for name, peak in peaks.items():
        print(f"      {name:36s} {peak:5.1f}")

    for f in kit.TMP.iterdir():
        f.unlink()
    kit.TMP.rmdir()


if __name__ == "__main__":
    main()
