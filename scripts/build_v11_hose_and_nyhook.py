"""
V11-B1 REAR HOSE BED, HOSE COUPLINGS, HYDRANT CAP & ALL-STEEL NEW YORK ROOF HOOK (Blender 5.3 BMesh + NumPy)

Run:
  /Applications/Blender.app/Contents/MacOS/Blender --background --python-exit-code 1 --python scripts/build_v11_hose_and_nyhook.py

Writes ONLY (override the folder with:  -- --out /some/dir):
  godot_sim/assets_v4/pfr_ny_roof_hook.glb      NYHook
  godot_sim/assets_v4/hose_coupling_brass.glb   Coupling_Female, Coupling_Male        (origins on the mating plane)
  godot_sim/assets_v4/hydrant_cap_brass.glb     Cap, Chain                            (Cap origin on its thread axis)
  godot_sim/assets_v4/rear_hosebed_supply.glb   Bed, Hose_LDH, Hose_3in, Storz_Coupling

Conventions (Godot space, metres, min Y = 0.000, < 4,500 triangles per GLB)
  * Mesh Builder, PBR materials and multi-object export are reused from the V8 gear and V10 compartment scripts.
  * Hook: long axis +Y, working head up, pike toward +X, like pfr_pike_pole.glb.
  * Coupling: axis +Y, female swivel below the male thread, sized for 2.5 in hose (scale it for 1.75 in and 5 in).
  * Cap: screws onto a port that faces -Z, so the pentagon nut points to -Z. Chain hangs the cap from above.
  * Bed: open end toward +Z (the tailboard), floor on Y = 0.
"""
import json
import math
import struct
import sys
from pathlib import Path

import numpy as np

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_v8_pfr_gear as g8  # noqa: E402
import build_v10_engine9_compartments as e9  # noqa: E402
from build_v8_pfr_gear import PI, R, T, lerp, smooth_path  # noqa: E402

MAX_TRIS = 4500

e9.TEXTURED["jacket_orange"] = lambda: e9.tex_jacket((0.95, 0.44, 0.06))
g8.PALETTE.update({
    "gunmetal": ((0.115, 0.120, 0.130), 0.92, 0.33, {}),
    "knurl": ((0.060, 0.062, 0.068), 0.85, 0.52, {}),
    "ground_edge": ((0.50, 0.51, 0.53), 1.0, 0.24, {}),
    "brass_gloss": ((0.83, 0.55, 0.17), 1.0, 0.15, {}),
    "brass_worn": ((0.52, 0.34, 0.12), 1.0, 0.36, {}),
})


# =============================================================================
# ALL-STEEL NEW YORK ROOF HOOK
# =============================================================================

HOOK_LEN = 2.10


def emit_ny_hook(b):
    r = 0.0130
    top = HOOK_LEN - 0.165
    b.lathe([(r, 0.130), (r, top)], (0, 0, 0), (0, 1, 0), "gunmetal", segs=20)

    # Knurled grip bands: fine flutes with turned grooves between them
    for y0, y1 in ((0.42, 0.60), (0.92, 1.12), (1.46, 1.58)):
        n = 6
        prof = [(r, y0 - 0.004)]
        for i in range(n):
            a, c = lerp(y0, y1, i / n), lerp(y0, y1, (i + 1) / n)
            prof += [(r + 0.0022, a + 0.0020), (r + 0.0022, c - 0.0020)]
        prof.append((r, y1 + 0.004))
        b.lathe(prof, (0, 0, 0), (0, 1, 0), "knurl", segs=24, rfn=lambda q: 1 + 0.040 * math.cos(12 * q))

    # Forged head: weld collar, angled pike hook toward +X, curved chisel leading up and back
    b.lathe([(r, -0.040), (0.0175, -0.034), (0.0190, 0.0), (0.0175, 0.022), (0.0120, 0.030)], (0, top, 0), (0, 1, 0), "gunmetal", segs=20)
    chisel = smooth_path([(0, top - 0.005, 0), (0.001, top + 0.050, 0), (-0.004, top + 0.100, 0), (-0.020, top + 0.140, 0), (-0.045, HOOK_LEN, 0)], 5)
    q = np.linspace(0, 1, len(chisel))
    b.sweep(chisel, [lerp(0.0125, 0.0012, k ** 1.3) for k in q], "gunmetal", ry=[lerp(0.0135, 0.0290, k ** 1.2) for k in q], up=(0, 0, 1),
            rect=True, mats=["gunmetal"] * (len(chisel) - 4) + ["ground_edge"] * 3)
    pike = smooth_path([(0.000, top + 0.012, 0), (0.048, top + 0.040, 0), (0.096, top + 0.036, 0), (0.132, top + 0.004, 0), (0.150, top - 0.046, 0)], 5)
    q = np.linspace(0, 1, len(pike))
    b.sweep(pike, [lerp(0.0145, 0.0014, k ** 1.5) for k in q], "gunmetal", ry=[lerp(0.0125, 0.0030, k ** 1.2) for k in q], up=(0, 0, 1),
            rect=True, mats=["gunmetal"] * (len(pike) - 5) + ["ground_edge"] * 4)
    b.sweep([(0.012, top - 0.030, 0), (0.030, top + 0.004, 0), (0.056, top + 0.030, 0)], [0.0045, 0.0060, 0.0035], "gunmetal", ry=0.0060,
            up=(0, 0, 1), rect=True)                                                             # gusset under the pike

    # Butt: flat pry blade with a ram's-head adze kicked out on the other side
    b.lathe([(0.0120, -0.012), (0.0185, -0.004), (0.0190, 0.028), (r, 0.040)], (0, 0.112, 0), (0, 1, 0), "gunmetal", segs=20)
    pry = smooth_path([(0, 0.125, 0), (0, 0.085, 0), (0.006, 0.040, 0), (0.024, 0.0012, 0)], 5)
    q = np.linspace(0, 1, len(pry))
    b.sweep(pry, [lerp(0.0120, 0.0012, k ** 0.9) for k in q], "gunmetal", ry=[lerp(0.0140, 0.0300, k) for k in q], up=(0, 0, 1),
            rect=True, mats=["gunmetal"] * (len(pry) - 4) + ["ground_edge"] * 3)
    adze = smooth_path([(0.002, 0.104, 0), (-0.030, 0.104, 0), (-0.056, 0.090, 0), (-0.072, 0.062, 0)], 4)
    q = np.linspace(0, 1, len(adze))
    b.sweep(adze, [lerp(0.0110, 0.0012, k) for k in q], "gunmetal", ry=[lerp(0.0120, 0.0240, k) for k in q], up=(0, 0, 1),
            rect=True, mats=["gunmetal"] * (len(adze) - 4) + ["ground_edge"] * 3)


# =============================================================================
# 2.5 in ROCKER-LUG COUPLING PAIR
# =============================================================================

CPL_LEN = 0.180
MATE_Y = 0.090


def rocker_lugs(b, y, r, mat, phase=0.0, count=3):
    for i in range(count):
        with b.at(T(0, y, 0) @ R(0, 360 / count * i + phase, 0)):
            b.box((r + 0.0030, 0, 0), (0.0150, 0.030, 0.020), mat, bevel=0.0045)


def emit_female(b):
    """Expansion-ring bowl over the jacket, then the free-turning swivel."""
    b.lathe([(0.0340, 0.0), (0.0385, 0.0), (0.0405, 0.0025), (0.0405, 0.012), (0.0390, 0.014), (0.0390, 0.017), (0.0405, 0.019),
             (0.0405, 0.040), (0.0430, 0.043), (0.0430, 0.047), (0.0340, 0.047)], (0, 0, 0), (0, 1, 0), "brass_gloss", segs=28)
    b.lathe([(0.0400, 0.0480), (0.0470, 0.0480), (0.0495, 0.0510), (0.0495, 0.0860), (0.0470, 0.0890), (0.0385, 0.0890), (0.0375, 0.0860),
             (0.0375, 0.0600)], (0, 0, 0), (0, 1, 0), "brass_gloss", segs=28)
    b.lathe([(0.0498, 0.0780), (0.0498, 0.0800)], (0, 0, 0), (0, 1, 0), "brass_worn", segs=28)        # Higbee index line
    rocker_lugs(b, 0.0665, 0.0495, "brass_gloss")


def emit_male(b):
    thread = []
    for i in range(6):
        y = 0.0640 + i * 0.0042
        thread += [(0.0340, y), (0.0370, y + 0.0021)]
    b.lathe([(0.0300, 0.0625)] + thread + [(0.0340, 0.0905)], (0, 0, 0), (0, 1, 0), "brass_worn", segs=28)
    b.lathe([(0.0340, 0.0905), (0.0460, 0.0905), (0.0480, 0.0930), (0.0480, 0.1260), (0.0455, 0.1290), (0.0430, 0.1330), (0.0430, 0.1370),
             (0.0405, 0.1400), (0.0405, 0.1610), (0.0390, 0.1630), (0.0390, 0.1660), (0.0405, 0.1680), (0.0405, 0.1775), (0.0385, CPL_LEN),
             (0.0340, CPL_LEN)], (0, 0, 0), (0, 1, 0), "brass_gloss", segs=28)
    rocker_lugs(b, 0.1095, 0.0480, "brass_gloss", phase=60)


# =============================================================================
# HYDRANT CAP
# =============================================================================

CAP_R = 0.080
CAP_C = (0.0, CAP_R + 0.016, 0.0)


def torus(b, c, major, minor, axis_rot, mat, segs=14, sides=6, stretch=0.0):
    path = [(major * math.cos(a), (major + 0.0) * math.sin(a) + math.copysign(stretch, math.sin(a)), 0)
            for a in (2 * PI * (i + 0.5) / segs for i in range(segs))]
    with b.at(T(*c) @ axis_rot):
        b.sweep(path, minor, mat, segs=sides, up=(0, 0, 1), loop=True)


def emit_cap(b):
    with b.at(T(*CAP_C)):
        ax = (0, 0, -1)
        # Skirt, domed face, raised boss
        b.lathe([(0.0660, 0.000), (0.0740, 0.000), (0.0765, 0.003), (0.0765, 0.030), (0.0740, 0.036), (0.0640, 0.043), (0.0420, 0.048),
                 (0.0330, 0.049), (0.0320, 0.055), (0.0290, 0.057)], (0, 0, 0), ax, "brass_gloss", segs=48)
        b.lathe([(0.0660, 0.000), (0.0630, 0.002), (0.0630, 0.026), (0.0200, 0.028)], (0, 0, 0), ax, "brass_worn", segs=36, cap=False)
        for i in range(6):                                            # grip lugs round the skirt
            with b.at(R(0, 0, 60 * i + 30)):
                b.box((0.0780, 0, -0.0170), (0.0090, 0.020, 0.028), "brass_gloss", bevel=0.003)
        # Portland pentagon operating nut, slightly tapered
        pent = [(math.cos(PI / 2 + 2 * PI * i / 5), math.sin(PI / 2 + 2 * PI * i / 5)) for i in range(5)]
        b.rings([[(x * s, y * s, -z) for x, y in pent] for s, z in ((0.0250, 0.054), (0.0240, 0.080), (0.0215, 0.084))], "brass_gloss")
        # Retention chain lug
        b.box((0, 0.0790, -0.0150), (0.014, 0.012, 0.012), "brass_gloss", bevel=0.003)
        torus(b, (0, 0.0900, -0.0150), 0.0085, 0.0022, R(0, 90, 0), "brass_worn")


def emit_chain(b):
    y = CAP_C[1] + 0.1040
    for i in range(7):
        torus(b, (0, y + i * 0.0165, -0.0150), 0.0060, 0.0018, R(0, 90 * ((i + 1) % 2), 0), "dark_steel", segs=10, sides=5, stretch=0.0035)


# =============================================================================
# REAR HOSE BED
# =============================================================================

BED_HW, BED_HD, WALL_H = 0.735, 0.570, 0.470
DIVIDER_X = 0.170


def folded(b, path, wide, hw, ht, mat, flat8=True):
    """Lay-flat hose along `path`: a flattened tube whose wide axis is `wide`."""
    prof = [(1, -0.38), (1, 0.38), (0.80, 1), (-0.80, 1), (-1, 0.38), (-1, -0.38), (-0.80, -1), (0.80, -1)] if flat8 else \
           [(1, 0), (0.78, 1), (-0.78, 1), (-1, 0), (-0.78, -1), (0.78, -1)]
    w = g8.Vector(wide)
    P = [g8.Vector(p) for p in path]
    rings = []
    for i, p in enumerate(P):
        t = (P[min(i + 1, len(P) - 1)] - P[max(i - 1, 0)]).normalized()
        n = t.cross(w).normalized()
        rings.append([p + w * (a * hw) + n * (c * ht) for a, c in prof])
    b.rings(rings, mat, uv=(4.0, 14.0))


def zigzag(n, pitch, half, rng, rear_segs=3, front_segs=1):
    """Accordion path as (offset, z): n runs fore and aft, with full loops where the tailboard crew can see them."""
    pts = []
    for i in range(n):
        o, r = i * pitch, pitch / 2
        s = 1 if i % 2 else -1                                        # this run ends at -s * half
        end = -s * half
        pts += [(o, -end), (o, end)] if i == 0 else [(o, end)]
        if i < n - 1:
            k = rear_segs if end > 0 else front_segs
            bulge = r * (1.0 + (0.9 * rng.random() if end > 0 else 0.0))
            pts += [(o + r - r * math.cos(a), end + math.copysign(bulge * math.sin(a), end)) for a in np.linspace(0, PI, k + 1)[1:-1]]
            pts.append((o + pitch, end))
    return pts


def emit_bed(b):
    b.box((0, 0.006, 0), (BED_HW * 2, 0.012, BED_HD * 2), "aluminum", bevel=0)
    b.box((0, WALL_H / 2, -BED_HD + 0.006), (BED_HW * 2, WALL_H, 0.012), "aluminum", bevel=0)
    for x in (-BED_HW + 0.006, DIVIDER_X, BED_HW - 0.006):
        b.box((x, WALL_H / 2, 0), (0.012, WALL_H, BED_HD * 2), "aluminum", bevel=0.003)
    b.box((DIVIDER_X, WALL_H * 0.60, BED_HD - 0.055), (0.0135, 0.13, 0.034), "dark_steel", bevel=0)      # hand hole in the divider


def emit_ldh(b):
    """Four columns of flat-loaded 5 in hose."""
    rng = np.random.default_rng(9)
    for c in range(4):
        x = lerp(-BED_HW + 0.120, DIVIDER_X - 0.115, c / 3)
        path = [(x, 0.040 + o, z) for o, z in zigzag(8, 0.050, 0.520 - 0.008 * (c % 2), rng)]
        folded(b, path, (1, 0, 0), 0.104, 0.0225, "jacket_yellow")


def emit_3in(b):
    """Three tiers of 3 in hose stood on edge, accordion style."""
    rng = np.random.default_rng(3)
    for tier in range(3):
        y = 0.018 + 0.064 + tier * 0.128
        path = [(DIVIDER_X + 0.036 + o, y, z) for o, z in zigzag(10, 0.0535, 0.525 - 0.010 * tier, rng)]
        folded(b, path, (0, 1, 0), 0.0615, 0.0225, "jacket_orange", flat8=False)


STORZ = (-0.335, 0.470, 0.345)


def emit_storz(b):
    """5 in Storz on a short tail, laid on top of the load with its face to the tailboard."""
    with b.at(T(*STORZ) @ R(7, -9, 0)):
        b.lathe([(0.0540, -0.005), (0.0620, 0.000), (0.0620, 0.072), (0.0570, 0.078), (0.0570, 0.090), (0.0760, 0.102), (0.0800, 0.106),
                 (0.0800, 0.142), (0.0770, 0.146), (0.0640, 0.146), (0.0620, 0.136), (0.0520, 0.136), (0.0500, 0.060)],
                (0, 0, 0), (0, 0, 1), "brass_gloss", segs=28)
        b.lathe([(0.0530, 0.1365), (0.0530, 0.1420), (0.0610, 0.1420), (0.0610, 0.1365)], (0, 0, 0), (0, 0, 1), "rubber", segs=24, cap=False)
        for i in range(2):
            for k in np.linspace(0, 0.8, 4):
                a = PI * i + k
                with b.at(R(0, 0, math.degrees(a))):
                    b.box((0.0705, 0, 0.152), (0.012, 0.017, 0.014), "brass_gloss", bevel=0)
        for i in range(4):
            with b.at(R(0, 0, 45 + 90 * i)):
                b.box((0.0820, 0, 0.124), (0.010, 0.022, 0.024), "brass_gloss", bevel=0.003)
    b.sweep([(-0.335 - 0.045, 0.440, 0.050), (-0.335 - 0.028, 0.446, 0.180), (-0.335 - 0.002, 0.468, 0.340), (-0.335 + 0.003, 0.470, 0.362)],
            [0.095, 0.090, 0.058, 0.056], "jacket_yellow", ry=[0.022, 0.026, 0.052, 0.055], up=(0, 1, 0), segs=14, uv=(4.0, 14.0))


# =============================================================================

def check_glb(path):
    """Reads the file back: (triangles, min, max) in glTF / Godot axes, node offsets included."""
    data = path.read_bytes()
    n = struct.unpack_from("<I", data, 12)[0]
    g = json.loads(data[20:20 + n])
    tris, lo, hi = 0, np.full(3, 1e9), np.full(3, -1e9)
    for node in g["nodes"]:
        if "mesh" not in node:
            continue
        off = np.array(node.get("translation", (0, 0, 0)))
        for p in g["meshes"][node["mesh"]]["primitives"]:
            tris += g["accessors"][p["indices"]]["count"] // 3
            a = g["accessors"][p["attributes"]["POSITION"]]
            lo, hi = np.minimum(lo, off + a["min"]), np.maximum(hi, off + a["max"])
    return tris, lo, hi


def main():
    e9.OUT.mkdir(parents=True, exist_ok=True)
    o = (0, 0, 0)
    mate = (0, MATE_Y, 0)
    jobs = {
        "pfr_ny_roof_hook.glb": [("NYHook", emit_ny_hook, o)],
        "hose_coupling_brass.glb": [("Coupling_Female", emit_female, mate), ("Coupling_Male", emit_male, mate)],
        "hydrant_cap_brass.glb": [("Cap", emit_cap, CAP_C), ("Chain", emit_chain, CAP_C)],
        "rear_hosebed_supply.glb": [("Bed", emit_bed, o), ("Hose_LDH", emit_ldh, (0, 0.012, 0)), ("Hose_3in", emit_3in, (0, 0.012, 0)),
                                    ("Storz_Coupling", emit_storz, STORZ)],
    }
    print(f"\n  {'GLB':28s}{'bytes':>11s}{'tris':>8s}   W x H x D (m)            min_y")
    for name, parts in jobs.items():
        e9.export(name, parts)
        path = e9.OUT / name
        tris, lo, hi = check_glb(path)
        d = hi - lo
        print(f"  {name:28s}{path.stat().st_size:>11,}{tris:>8,}   {d[0]:.3f} x {d[1]:.3f} x {d[2]:.3f}   {lo[1]:+.6f}")
        if abs(lo[1]) >= 5e-4:
            raise RuntimeError(f"{name}: min_y = {lo[1]}")
        if tris >= MAX_TRIS:
            raise RuntimeError(f"{name}: {tris} triangles, limit {MAX_TRIS}")
    print("  4 GLBs verified")


if __name__ == "__main__":
    main()
