"""
V13-B2 SUPERVAC-STYLE 18" POSITIVE-PRESSURE VENTILATION FAN, HONDA GX200 DRIVE (Blender 5.3 BMesh + NumPy)

Run:
  /Applications/Blender.app/Contents/MacOS/Blender --background --python-exit-code 1 \
      --python scripts/build_v13_ppv_fan_and_tools.py            (other folder:  -- --out /some/dir)

Writes ONLY:
  godot_sim/assets_v4/v13_ppv_fan.glb   Body, FanBlades (origin on the shaft: spin it with rotate_object_local(Vector3.BACK, a))

Conventions (Godot space, metres, min Y = 0.000): air leaves toward -Z, engine and wheels at +Z, origin between the feet.
One material and one 1024 px atlas (albedo, normal, ORM, emission): two meshes, two surfaces, two draw calls.
Atlas, mesh builder, export and read-back checks come from the V12-B2 builder. Its packed_image() saves every PNG to /tmp,
reloads it and only then packs, and its check_glb() asserts that each embedded PNG peaks at RGB >= 180.
"""
import json
import math
import struct
import sys
from pathlib import Path

from mathutils import Vector

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_v12_extrication_and_ems as kit  # noqa: E402
from build_v12_extrication_and_ems import BLACK, FONT_BLACK, FONT_SANS, PI, R, T, WHITE, YELLOW, bolt, put, rrect, smooth_path, tube  # noqa: E402

FILE = "v13_ppv_fan.glb"
TRIS = (5500, 9500)
MAX_SURFACES = 3

AY = 0.370                       # shaft height
RI, RO = 0.243, 0.258            # shroud bore and skin: an 18 in (457 mm) rotor with tip clearance
ZF, ZB = -0.150, 0.060           # shroud front and back
SHAFT = (0.0, AY, -0.045)
CAGE_X = 0.292
DETAIL = 0.56                    # share of the requested segments that round parts get
ROUND = 18                       # becomes 10 sides: the fewest that still shade as a round tube
RED = (0.82, 0.05, 0.045)


# =============================================================================
# ATLAS
# =============================================================================

def decal_plate(img):
    H, W, _ = img.shape
    img[:] = BLACK
    img[int(H * 0.05):int(H * 0.95), int(W * 0.017):int(W * 0.983)] = YELLOW
    img[int(H * 0.68):int(H * 0.95), int(W * 0.017):int(W * 0.983)] = BLACK
    put(img, "PF&R E9 \u2014 PPV 18", W * 0.5, H * 0.37, FONT_BLACK, BLACK, width=W * 0.90, height=H * 0.44)
    put(img, "POSITIVE PRESSURE VENTILATION", W * 0.5, H * 0.81, FONT_SANS, WHITE, width=W * 0.86, height=H * 0.13)


def decal_honda(img):
    H, W, _ = img.shape
    put(img, "HONDA", W * 0.5, H * 0.36, FONT_BLACK, WHITE, width=W * 0.84, height=H * 0.46)
    put(img, "GX200", W * 0.5, H * 0.79, FONT_SANS, WHITE, width=W * 0.44, height=H * 0.24)


def decal_warning(img):
    H, W, _ = img.shape
    img[:, :int(W * 0.24)] = (0.98, 0.42, 0.03)
    put(img, "!", W * 0.12, H * 0.5, FONT_BLACK, BLACK, height=H * 0.66)
    put(img, "KEEP HANDS CLEAR", W * 0.62, H * 0.34, FONT_BLACK, BLACK, width=W * 0.68, height=H * 0.24)
    put(img, "ROTATING BLADES", W * 0.62, H * 0.68, FONT_SANS, BLACK, width=W * 0.66, height=H * 0.20)


TILES = {
    "yellow":   ((0, 0), (YELLOW, 0.34, 0.0, "paint", 41)),
    "anodized": ((1, 0), (RED, 0.30, 0.55, "forged", 43)),
    "black":    ((2, 0), ((0.095, 0.098, 0.104), 0.55, 0.0, "composite", 45)),
    "aluminum": ((3, 0), ((0.72, 0.73, 0.75), 0.38, 0.85, "forged", 47)),
    "chrome":   ((0, 1), ((0.86, 0.87, 0.89), 0.18, 1.0, "paint", 49)),
    "rubber":   ((1, 1), ((0.11, 0.11, 0.115), 0.86, 0.0, "knurl", 51)),
    "red":      ((2, 1), (RED, 0.32, 0.0, "paint", 53)),
    "lamp":     ((3, 1), ((1.0, 0.80, 0.34), 0.25, 0.0, "plain", 55, 1.0)),
}
DECALS = {
    "d_plate": ((0, 512, 768, 256), YELLOW, decal_plate, 0.34),
    "d_honda": ((768, 512, 256, 128), RED, decal_honda, 0.32),
    "d_warn":  ((768, 640, 256, 128), WHITE, decal_warning, 0.40),
}


# =============================================================================
# GEOMETRY
# =============================================================================

def circle(r, z, n):
    return [(r * math.cos(2 * PI * i / n), AY + r * math.sin(2 * PI * i / n), z) for i in range(n)]


def hoop(b, r, z, wire, mat, n):
    """Wire ring with a four-sided section: at 5 mm across the corners do not show."""
    b.rings([circle(r + dr, z + dz, n) for dr, dz in ((wire, 0), (0, wire), (-wire, 0), (0, -wire))], mat, loop=True)


def slat(b, c, s, mat):
    """Plain 12-triangle box for fins, slots and other parts too thin to show a bevel."""
    hx, hy, hz = (v / 2 for v in s)
    x, y, z = c
    b.rings([[(x + i * hx, y + j * hy, z + k * hz) for i, j in ((-1, -1), (1, -1), (1, 1), (-1, 1))] for k in (-1, 1)], mat)


def slab(b, y0, y1, secs, mat):
    """Rounded box lofted upward: secs = (t 0..1, width, depth, corner), centred on the current frame."""
    b.rings([[(x, y0 + (y1 - y0) * t, z) for x, z in rrect(w, d, r, 3)] for t, w, d, r in secs], mat)


def decal_quad(b, key, c, w, h, face):
    """Flat label of w x h metres centred on c. face: unit axis it looks along (+-X or +-Z)."""
    fx, _, fz = face
    right = Vector((fz, 0, -fx))                                # reader's right when looking at the label
    c = Vector(c)
    rows = [[tuple(c + right * (u * w / 2) + Vector((0, v * h / 2, 0))) for u in (-1, 1)] for v in (-1, 1)]
    b.patch(rows, key, [[(0, 0), (1, 0)], [(0, 1), (1, 1)]], face)


def emit_shroud(b):
    prof = [(RI + 0.018, ZF - 0.012), (RO + 0.014, ZF - 0.008), (RO + 0.012, ZF + 0.006), (RO, ZF + 0.014), (RO, ZB - 0.014), (RO + 0.008, ZB - 0.008),
            (RO + 0.008, ZB), (RI, ZB), (RI, ZF + 0.030), (RI + 0.006, ZF + 0.006)]
    b.rings([circle(r, z, 36) for r, z in prof], "anodized", loop=True)
    hoop(b, RO + 0.001, -0.045, 0.0048, "anodized", 36)          # rolled stiffening bead

    # Front guard: a shallow dome of chromed wire
    for r, z in ((0.066, -0.190), (0.112, -0.187), (0.156, -0.181), (0.200, -0.173), (0.240, -0.164)):
        hoop(b, r, z, 0.0027, "chrome", 24)
    for k in range(10):
        a = 2 * PI * k / 10
        u = (math.cos(a), math.sin(a))
        b.sweep([(r * u[0], AY + r * u[1], z) for r, z in ((0.030, -0.1945), (0.156, -0.1850), (RO + 0.005, -0.162))], 0.0030, "chrome", segs=6)
    b.lathe([(0.040, 0.0), (0.040, 0.004), (0.030, 0.008)], (0, AY, -0.190), (0, 0, -1), "red", segs=20)
    for k in range(5):                                           # guard clips
        a = 2 * PI * (k + 0.25) / 5
        with b.at(T(0, AY, 0) @ R(0, 0, math.degrees(a))):
            b.box((RO + 0.008, 0, ZF - 0.008), (0.022, 0.018, 0.016), "black", bevel=0.003)
    # Rear guard, open in the middle where the engine bolts on
    for r in (0.175, 0.222):
        hoop(b, r, ZB + 0.010, 0.0027, "chrome", 20)
    for k in range(8):
        a = 2 * PI * (k + 0.5) / 8
        b.sweep([(r * math.cos(a), AY + r * math.sin(a), ZB + 0.010) for r in (0.105, RO + 0.002)], 0.0030, "chrome", segs=6)

    for s in (-1, 1):                                            # name plates on stand-offs
        b.box((s * 0.2700, AY, -0.045), (0.006, 0.096, 0.272), "black", bevel=0.002)
        for z in (-0.165, 0.075):
            for y in (-0.038, 0.038):
                bolt(b, (s * 0.2728, AY + y, z), (s, 0, 0), 0.0045)
        decal_quad(b, "d_plate", (s * 0.2736, AY, -0.045), 0.226, 0.0753, (s, 0, 0))


def emit_cage(b):
    r = 0.0135
    zc, depth, y0, y1 = 0.060, 0.500, 0.060, 0.690
    for s in (-1, 1):
        x = s * CAGE_X
        b.sweep([(x, (y0 + y1) / 2 + v, zc + u) for u, v in rrect(depth, y1 - y0, 0.085, 3)], r, "yellow", segs=ROUND, loop=True)
        tube(b, [(x, 0.630, -0.188), (x, 0.630, 0.308)], 0.0085, "red", 8)
        b.box((x, 0.030, -0.120), (0.036, 0.060, 0.050), "rubber", bevel=0.007)                 # front foot, on the ground
        slat(b, (x, 0.064, -0.120), (0.030, 0.012, 0.040), "aluminum")
        b.lathe([(0.0175, -0.045), (0.0175, 0.045)], (x, y1, 0.02), (0, 0, 1), "black", segs=ROUND)   # carrying grip
        for y in (0.215, 0.525):                                                                # struts from cage to shroud
            dy = y - AY
            xs = math.sqrt(RO * RO - dy * dy)
            tube(b, [(s * (xs - 0.004), y, -0.110), (s * CAGE_X, y, -0.186)], 0.0075, "black", 8)
    for y, z in ((y0, -0.120), (y0, 0.235), (y1, -0.100), (y1, 0.215)):
        tube(b, [(-CAGE_X, y, z), (CAGE_X, y, z)], r * 0.92, "yellow", ROUND)

    # Transport wheels on a live axle behind the engine
    wr, wz = 0.088, 0.285
    tube(b, [(-0.345, wr, wz), (0.345, wr, wz)], 0.0085, "chrome", 10)
    for s in (-1, 1):
        x = s * 0.326
        b.rings([[(x + dx, wr + q * math.cos(2 * PI * i / 22), wz + q * math.sin(2 * PI * i / 22)) for i in range(22)]
                 for q, dx in ((0.058, -0.019), (wr - 0.008, -0.021), (wr, -0.012), (wr, 0.012), (wr - 0.008, 0.021), (0.058, 0.019))], "rubber", loop=True)
        b.lathe([(0.059, -0.013), (0.020, -0.008), (0.018, -0.022), (0.018, 0.022), (0.020, 0.008), (0.059, 0.013)], (x, wr, wz), (1, 0, 0), "red", segs=18)
        b.lathe([(0.013, 0.0), (0.013, 0.006), (0.008, 0.010)], (x + s * 0.021, wr, wz), (s, 0, 0), "chrome", segs=10)
        b.box((s * CAGE_X, 0.078, wz - 0.012), (0.012, 0.062, 0.062), "yellow", bevel=0.003)     # axle bracket

    # Folding pull handle, swung up
    a, e = Vector((0, 0.640, 0.318)), Vector((0, 0.905, 0.425))
    for s in (-1, 1):
        b.lathe([(0.021, -0.015), (0.023, -0.011), (0.023, 0.011), (0.021, 0.015)], (s * 0.262, a.y, a.z), (1, 0, 0), "black", segs=14)
        bolt(b, (s * 0.277, a.y, a.z), (s, 0, 0), 0.009)
    b.sweep(smooth_path([(-0.245, a.y, a.z), (-0.245, e.y - 0.05, e.z - 0.020), (-0.205, e.y, e.z), (0.205, e.y, e.z), (0.245, e.y - 0.05, e.z - 0.020), (0.245, a.y, a.z)], 3),
            0.0105, "yellow", segs=ROUND)
    b.lathe([(0.0135, -0.130), (0.0165, -0.124), (0.0165, 0.124), (0.0135, 0.130)], (0, e.y, e.z), (1, 0, 0), "rubber", segs=14)


def emit_engine(b):
    # Engine deck on rubber mounts
    b.box((0, 0.140, 0.185), (0.560, 0.012, 0.215), "black", bevel=0.003)
    for sx in (-1, 1):
        b.box((sx * CAGE_X * 0.95, 0.103, 0.185), (0.020, 0.080, 0.050), "yellow", bevel=0.003)
        for z in (0.120, 0.250):
            b.lathe([(0.017, 0.0), (0.019, 0.004), (0.019, 0.016), (0.015, 0.020)], (sx * 0.082, 0.145, z), (0, 1, 0), "rubber", segs=12)
    # Crankcase, PTO flange, sump bolts, dipstick
    with b.at(T(0, 0, 0.185)):
        slab(b, 0.164, 0.445, [(0.0, 0.180, 0.150, 0.016), (0.06, 0.212, 0.176, 0.022), (0.42, 0.212, 0.176, 0.030), (0.86, 0.196, 0.164, 0.034), (1.0, 0.160, 0.136, 0.034)], "aluminum")
    b.lathe([(0.092, 0.0), (0.092, 0.018), (0.060, 0.034), (0.030, 0.040), (0.030, 0.060)], (0, AY, 0.104), (0, 0, -1), "aluminum", segs=24)
    b.lathe([(0.013, 0.0), (0.013, 0.090)], (0, AY, 0.050), (0, 0, -1), "chrome", segs=12)
    b.lathe([(0.012, 0.0), (0.016, 0.006), (0.016, 0.018), (0.010, 0.022)], (0.100, 0.215, 0.145), (0.8, 0.6, 0), "black", segs=12)
    # OHV cylinder leaning to the left, with cooling fins and rocker cover
    with b.at(T(-0.070, 0.345, 0.185) @ R(0, 0, 62)):
        for k in range(6):
            slat(b, (0, 0.036 + 0.0135 * k, 0), (0.128, 0.0055, 0.138), "aluminum")
        b.box((0, 0.070, 0), (0.094, 0.110, 0.104), "aluminum", bevel=0.008)
        b.box((0, 0.131, 0), (0.104, 0.030, 0.112), "aluminum", bevel=0.010)
        for z in (-0.040, 0.040):
            bolt(b, (0.030, 0.146, z), (0, 1, 0), 0.0055)
        b.lathe([(0.0070, 0.0), (0.0070, 0.020), (0.0095, 0.022), (0.0095, 0.046)], (-0.034, 0.144, 0), (0, 1, 0), "black", segs=10)   # plug boot
    # Red recoil and blower housing at the back
    c = (0, AY, 0.268)
    b.lathe([(0.118, 0.0), (0.124, 0.006), (0.124, 0.034), (0.112, 0.046), (0.086, 0.052), (0.080, 0.050)], c, (0, 0, 1), "red", segs=32)
    b.lathe([(0.078, 0.0), (0.078, 0.006), (0.030, 0.010), (0.028, 0.016), (0.018, 0.018)], (0, AY, 0.316), (0, 0, 1), "black", segs=24)
    for k in range(12):                                          # cooling-air slots
        with b.at(T(0, AY, 0.3245) @ R(0, 0, 30 * k + 8)):
            slat(b, (0.054, 0, 0), (0.034, 0.0055, 0.004), "aluminum")
    b.box((0.088, AY + 0.088, 0.298), (0.044, 0.026, 0.026), "black", rot=R(0, 0, 45), bevel=0.006)                                   # starter grip
    b.box((-0.088, AY - 0.092, 0.318), (0.030, 0.022, 0.014), "red", bevel=0.003)                                                    # stop switch
    b.lathe([(0.0065, 0.0), (0.0065, 0.003), (0.004, 0.005)], (-0.060, AY - 0.108, 0.312), (0, 0, 1), "lamp", segs=10)                # running lamp
    b.box((-0.062, AY - 0.108, 0.304), (0.022, 0.022, 0.018), "black", bevel=0.003)
    # Fuel tank, filler cap and badge
    with b.at(T(0.008, 0, 0.190)):
        slab(b, 0.478, 0.592, [(0.0, 0.216, 0.140, 0.030), (0.10, 0.248, 0.170, 0.038), (0.50, 0.256, 0.178, 0.042), (0.82, 0.240, 0.164, 0.042), (1.0, 0.184, 0.112, 0.036)], "red")
    for sx in (-1, 1):
        b.box((sx * 0.060 + 0.008, 0.462, 0.190), (0.026, 0.044, 0.100), "black", bevel=0.004)
    b.lathe([(0.030, -0.004), (0.033, 0.004), (0.033, 0.018), (0.027, 0.024)], (0.040, 0.590, 0.190), (0, 1, 0), "black", segs=22,
            rfn=lambda q: 1.0 + 0.05 * math.cos(9 * q))
    b.box((0.008, 0.537, 0.2775), (0.118, 0.062, 0.008), "red", bevel=0.002)
    decal_quad(b, "d_honda", (0.008, 0.537, 0.2822), 0.112, 0.056, (0, 0, 1))
    # Air cleaner on the right, muffler with heat shield on the left
    b.box((0.158, 0.425, 0.165), (0.084, 0.100, 0.110), "black", bevel=0.016)
    b.lathe([(0.010, 0.0), (0.012, 0.004), (0.012, 0.012)], (0.200, 0.430, 0.165), (1, 0, 0), "chrome", segs=10)
    b.box((0.118, 0.345, 0.165), (0.050, 0.060, 0.060), "aluminum", bevel=0.006)                                                     # carburettor
    slat(b, (0.2012, 0.398, 0.165), (0.002, 0.044, 0.088), "black")
    decal_quad(b, "d_warn", (0.2030, 0.398, 0.165), 0.080, 0.040, (1, 0, 0))
    b.box((-0.158, 0.492, 0.165), (0.092, 0.092, 0.130), "chrome", bevel=0.016)
    for k in range(5):
        slat(b, (-0.206, 0.460 + 0.016 * k, 0.165), (0.006, 0.0065, 0.108), "black")
    tube(b, [(-0.158, 0.520, 0.226), (-0.158, 0.532, 0.258), (-0.176, 0.536, 0.288), (-0.204, 0.536, 0.300)], 0.0125, "chrome", 12, 3)


def emit_body(b):
    emit_shroud(b)
    emit_cage(b)
    emit_engine(b)


def emit_blades(b):
    x0, y0, z0 = SHAFT
    with b.at(T(x0, y0, z0)):
        b.lathe([(0.036, 0.034), (0.050, 0.028), (0.052, -0.026), (0.040, -0.044), (0.014, -0.054)], (0, 0, 0), (0, 0, 1), "aluminum", segs=28)
        for k in range(7):
            with b.at(R(0, 0, 360 * k / 7)):
                bolt(b, (0.030, 0.014, -0.046), (0, 0, -1), 0.0045)
                rings = []
                for r, chord, pitch in ((0.046, 0.058, 52), (0.095, 0.078, 42), (0.150, 0.086, 33), (0.200, 0.082, 26), (0.222, 0.076, 24), (0.2355, 0.060, 23)):
                    p = math.radians(pitch)
                    thick = 0.105 * chord
                    sec = []
                    for u, t in ((0, 0), (0.08, 0.62), (0.30, 1.0), (0.65, 0.66), (1.0, 0.06), (0.65, -0.16), (0.30, -0.34), (0.08, -0.36)):
                        camber = 0.085 * chord * 4 * u * (1 - u)
                        s, n = (0.5 - u) * chord, camber + t * thick
                        # leading edge turns toward +angle; its chord is pitched so that air is thrown to -Z
                        sec.append((r, s * math.cos(p) + n * math.sin(p), s * math.sin(p) - n * math.cos(p)))
                    rings.append(sec)
                b.rings(rings, "black", mats=["black"] * 4 + ["yellow"])


def main():
    path = kit.OUT / FILE
    kit.export(FILE, [("Body", emit_body, (0, 0, 0)), ("FanBlades", emit_blades, SHAFT)], TILES, DECALS, 2.0, DETAIL)
    kit.check_glb(path, TRIS, ("Body", "FanBlades"))
    data = path.read_bytes()
    g = json.loads(data[20:20 + struct.unpack_from("<I", data, 12)[0]])
    surfaces = sum(len(m["primitives"]) for m in g["meshes"])
    assert surfaces <= MAX_SURFACES, f"{surfaces} surfaces"
    blades = next(n for n in g["nodes"] if n["name"] == "FanBlades")
    a = g["accessors"][g["meshes"][blades["mesh"]]["primitives"][0]["attributes"]["POSITION"]]
    off = max(abs(a["min"][k] + a["max"][k]) for k in (0, 1))
    reach = max(a["max"][:2])
    assert off < 0.02 and reach < RI, f"FanBlades off axis by {off:.3f} m or touching the shroud ({reach:.3f} m)"
    print(f"    FanBlades pivot {[round(v, 4) for v in blades['translation']]}, tip radius {reach:.3f} m in a {RI:.3f} m bore")
    for f in kit.TMP.iterdir():
        f.unlink()
    kit.TMP.rmdir()
    print("\n  v13_ppv_fan.glb verified")


if __name__ == "__main__":
    main()
