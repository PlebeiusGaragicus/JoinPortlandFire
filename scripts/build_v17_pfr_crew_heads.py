#!/usr/bin/env python3
"""
V17-P2A  SEVEN PF&R STATION 9 / AMR CREW HEADS (Blender 5.3)
----------------------------------------------------------------
Run:
  /Applications/Blender.app/Contents/MacOS/Blender --background --python-exit-code 1 \\
      --python scripts/build_v17_pfr_crew_heads.py [-- [OUTPUT_DIR] [--render PREFIX]]
  python3 scripts/build_v17_pfr_crew_heads.py --dry-run              (numpy only: builds and audits everything, exports nothing)

--render writes PREFIX_<role>.png for each of the seven and PREFIX_lineup.png with all of them (Cycles).

Output: godot_sim/assets_v4/pfr_crew_heads_v17.glb
  Head_driver       Eng. Marcus Cole           Head_chief_c4      Chief Ray Vance
  Head_officer      Capt. Sarah Lindholm       Head_amr_lead      AMR lead paramedic
  Head_nozzle       FF Elena Reyes             Head_amr_partner   AMR partner paramedic
  Head_hydrant      FF Devon Brooks

Every Head_<role> is a mesh with three surfaces, FF_Skin_<role>, FF_Eye_Cornea_<role> and FF_Hair_<role>, and one child mesh,
Chinstrap_<role> (FF_Aramid_Black), to hide when the helmet is off. Its ORIGIN IS THE HEAD JOINT of hero_firefighter_pfr.glb,
where the node also stands, with zero rotation: put it under the rig's Head with an identity transform and it fits.

All seven come out of the parametric sculpt in build_v12_hero_firefighter_aaa.py, each from its own bones, lids, lips, paint and
haircut. distinct() measures that no two of them share a face.
"""

import math
import struct
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_v12_hero_firefighter_aaa as ff  # noqa: E402
from build_v12_hero_firefighter_aaa import HC, HEAD, PI, TAU, TOP, bpy, hairline, lock, ribbon, rng, sculpt, skin_normal, ss  # noqa: E402

OUT_GLB = ff.ASSETS / "pfr_crew_heads_v17.glb"
CREW_TRIS, HEAD_TRIS, CREW_SURFACES = (20000, 32000), (3000, 4500), 28
STRANDS = {"coil": 11, "straight": 23, "wavy": 79}         # seed of each strand sheet
MEDICS = ("amr_lead", "amr_partner")                     # wear a ball cap instead of a helmet


# =============================================================================
# 1. WHO THEY ARE
# =============================================================================

WOMAN = dict(wide=0.955, deep=0.965, skull_w=1.0, neck_w=0.90, jaw_w=0.96, jaw_sq=0.10, adam=0.0, scm=0.65, brow=0.35, glabella=0.35, chin_w=0.84, ear=0.88, temple=0.6,
             stubble=0.0, brow_t=0.72, brow_arch=0.0052, brow_z=0.0222, lash=0.0019, liner=1.0, muzzle=0.9, nose_w=0.90, nose_h=0.90, tip_w=0.90, bridge_w=0.90, lip_up=1.15, lip_lo=1.15,
             pores=0.7, mouth_w=0.0232, eye_open=1.02)
SWEPT = ((0, 0.0680), (24, 0.0665), (42, 0.0575), (55, 0.0430), (64, 0.0220), (72, 0.0020), (78, -0.0020), (85, 0.0100), (92, 0.0260), (102, 0.0300), (114, 0.0140), (124, -0.0260), (140, -0.0500), (160, -0.0560), (180, -0.0570))
LINED_UP = ((0, 0.0630), (26, 0.0635), (43, 0.0600), (48, 0.0560), (51, 0.0400), (55, 0.0330), (66, 0.0300), (69, 0.0100), (72, -0.0080), (82, -0.0110), (87, -0.0060), (92, 0.0240), (102, 0.0290), (114, 0.0150), (124, -0.0240), (140, -0.0500), (180, -0.0560))

CREW = {
    "driver": dict(
        who="Eng. Marcus Cole, mid 30s", kind="coil",
        spec=dict(seed=11, skin=(124, 82, 60), red=(1.0, 0.80, 0.74), red_k=0.55, lip=(118, 72, 64), jaw_w=1.10, jaw_sq=0.55, chin_w=1.25, chin=1.10, cheek=1.15, neck_w=1.07, brow=1.15, wide=1.015,
                  nose_w=1.26, nose_h=0.90, bridge_w=1.22, bridge_h=0.80, tip_w=1.22, lip_up=1.55, lip_lo=1.50, lip_h=1.22, mouth_w=0.0262, muzzle=1.25, fold=0.7, bags=0.35, age=0.30, moles=2,
                  iris=((86, 52, 30), (48, 28, 17)), iris_ring=(18, 11, 8), iris_core=(112, 70, 38), sclera=(218, 207, 194), eye_open=0.94, eye_tilt=0.0020, crease=0.0034,
                  brow_rgb=(24, 17, 14), brow_t=1.10, brow_arch=0.0030, brow_z=0.0206, stubble=1.25, stubble_rgb=(26, 18, 15), hair_rgb=((20, 15, 13), (62, 47, 39)), hairline=LINED_UP, feather=0.25, fade=0.040, pores=1.1, oil=1.25)),
    "officer": dict(
        who="Capt. Sarah Lindholm, early 40s", kind="straight",
        spec=dict(WOMAN, seed=23, skin=(222, 178, 157), red=(1.0, 0.76, 0.72), red_k=0.80, lip=(184, 112, 104), freckles=420, moles=2, cheek=1.50, hollow=1.35, cheek_w=1.03, jaw_w=0.94, chin_w=0.80, chin_len=0.0025,
                  nose_len=0.05, hump=0.35, nose_w=0.86, bridge_h=1.05, lip_up=0.90, lip_lo=1.0, lip_h=0.92, age=0.55, fold=0.75, bags=0.55, hood=1.25, crease=0.0040, eye_tilt=0.0008,
                  iris=((126, 148, 166), (72, 94, 116)), iris_ring=(26, 36, 50), iris_core=(160, 156, 132), brow_rgb=(112, 70, 44), brow_n=0.85, hair_rgb=((70, 35, 22), (146, 80, 47)), hairline=SWEPT, feather=1.2)),
    "nozzle": dict(
        who="FF Elena Reyes, late 20s", kind="straight",
        spec=dict(WOMAN, seed=31, skin=(190, 138, 106), red=(1.0, 0.78, 0.72), red_k=0.60, lip=(168, 92, 84), cheek=1.20, hollow=0.60, cheek_w=1.02, jaw_w=1.00, chin_w=0.94, chin_len=-0.0030, nose_len=-0.04, nose_w=1.02, tip_w=1.02,
                  bridge_h=0.90, lip_up=1.45, lip_lo=1.50, lip_h=1.18, mouth_w=0.0240, age=0.06, fold=0.30, bags=0.20, ex=0.0320, eye_open=1.12, eye_tilt=0.0026, crease=0.0034, crease_d=1.2, moles=4,
                  iris=((84, 50, 27), (44, 25, 14)), iris_ring=(15, 9, 7), iris_core=(108, 66, 34), brow_rgb=(32, 20, 15), brow_t=1.02, brow_n=1.25, brow_arch=0.0056, hair_rgb=((25, 16, 13), (78, 50, 37)), hairline=SWEPT)),
    "hydrant": dict(
        who="FF Devon Brooks, late 20s", kind="coil",
        spec=dict(seed=43, skin=(92, 60, 45), red=(1.0, 0.82, 0.78), red_k=0.45, lip=(104, 64, 60), wide=0.985, jaw_w=1.02, jaw_sq=0.18, chin_w=0.98, chin=1.25, chin_len=0.0030, cheek=1.45, hollow=1.50, neck_w=1.03, brow=0.90,
                  nose_w=1.20, nose_h=0.95, nose_len=-0.03, bridge_w=1.08, bridge_h=0.84, tip_w=1.14, lip_up=1.50, lip_lo=1.60, lip_h=1.24, mouth_w=0.0250, muzzle=1.20, fold=0.25, bags=0.15, age=0.05, moles=1,
                  iris=((70, 41, 24), (38, 22, 14)), iris_ring=(13, 8, 6), iris_core=(92, 56, 30), sclera=(220, 209, 197), ex=0.0325, eye_open=1.05, eye_tilt=0.0028, crease=0.0032,
                  brow_rgb=(20, 14, 12), brow_arch=0.0046, brow_t=0.92, stubble=0.10, stubble_rgb=(30, 21, 18), hair_rgb=((17, 13, 12), (64, 49, 42)), hairline=LINED_UP, feather=0.4, fade=0.030, oil=1.35, ear=0.90)),
    "chief_c4": dict(
        who="Chief Ray Vance, mid 50s", kind="straight",
        spec=dict(seed=59, skin=(200, 149, 122), red=(1.0, 0.70, 0.64), red_k=1.25, lip=(158, 100, 90), wide=1.035, cheek_w=1.02, jaw_w=1.10, jaw_sq=0.30, jowl=1.35, chin_w=1.15, neck_w=1.10, brow=1.55, glabella=1.5, slope=0.10, temple=1.5,
                  cheek=0.85, hollow=1.15, nose_w=1.10, nose_h=1.10, nose_len=0.09, hump=1.00, tip_w=1.12, lip_up=0.60, lip_lo=0.80, lip_h=0.78, mouth_w=0.0250, smile=-0.0008, fold=1.70, bags=1.45, age=1.0, moles=7, freckles=70, blotch=1.5, pores=1.4,
                  ex=0.0312, eye_open=0.78, eye_tilt=0.0002, hood=2.10, crease=0.0026, iris=((112, 136, 156), (62, 84, 106)), iris_ring=(24, 32, 44), iris_core=(140, 140, 126), sclera=(220, 208, 198), veins=1.7,
                  brow_rgb=(108, 98, 90), brow_t=1.20, brow_n=1.10, brow_z=0.0196, brow_arch=0.0028, stubble=0.45, stubble_rgb=(128, 118, 112), hair_rgb=((58, 51, 47), (132, 124, 117)), grey=0.36, ear=1.05,
                  hairline=((0, 0.0740), (16, 0.0745), (30, 0.0800), (42, 0.0760), (52, 0.0600), (62, 0.0350), (70, 0.0070), (78, -0.0100), (87, -0.0060), (92, 0.0240), (102, 0.0300), (114, 0.0160), (124, -0.0250), (140, -0.0520), (180, -0.0620)))),
    "amr_lead": dict(
        who="AMR lead paramedic, early 30s", kind="straight",
        spec=dict(WOMAN, seed=67, skin=(214, 172, 141), red=(1.0, 0.80, 0.76), red_k=0.55, lip=(180, 106, 100), wide=0.985, deep=0.940, cheek_w=1.03, cheek=1.15, hollow=0.45, jaw_w=0.99, chin_w=0.86, orbit=0.72, brow=0.20, nose_w=0.98, nose_h=0.80,
                  bridge_h=0.66, bridge_w=1.05, nose_len=-0.02, tip_w=0.98, lip_up=1.25, lip_lo=1.25, lip_h=1.02, mouth_w=0.0226, fold=0.25, bags=0.25, age=0.10, ex=0.0325, eye_open=0.84, eye_tilt=0.0034, crease=0.0016, crease_d=0.65, hood=1.35, epi=1.0,
                  iris=((72, 43, 26), (36, 21, 13)), iris_ring=(13, 8, 7), iris_core=(92, 56, 32), brow_rgb=(38, 27, 23), brow_arch=0.0034, brow_t=0.74, brow_z=0.0232, hair_rgb=((20, 15, 15), (66, 51, 46)), hairline=SWEPT, feather=0.8, moles=2)),
    "amr_partner": dict(
        who="AMR partner paramedic, mid 30s", kind="wavy",
        spec=dict(seed=79, skin=(186, 136, 106), red=(1.0, 0.76, 0.70), red_k=0.65, lip=(154, 92, 82), wide=1.040, deep=0.975, jaw_w=0.98, jaw_sq=0.12, jowl=0.45, chin_w=1.00, chin_len=-0.0035, chin_fwd=-0.0022, cleft=0.9, chin=1.05, cheek=1.30, cheek_w=1.02, hollow=0.45, brow=1.05, nose_w=1.10, nose_h=1.08, nose_len=0.04,
                  hump=0.75, bridge_h=1.06, tip_w=1.02, lip_up=1.05, lip_lo=1.25, lip_h=1.04, mouth_w=0.0248, smile=0.0007, fold=0.60, bags=0.60, age=0.30, eye_open=0.92, eye_tilt=0.0006, crease=0.0038, moles=5,
                  iris=((132, 110, 58), (78, 84, 50)), iris_ring=(34, 30, 20), iris_core=(150, 98, 44), brow_rgb=(40, 27, 20), brow_t=1.25, brow_n=1.15, brow_z=0.0204, brow_arch=0.0036, stubble=0.95, stubble_rgb=(50, 37, 31),
                  hair_rgb=((38, 25, 18), (98, 66, 46)))),
}


# =============================================================================
# 2. HAIR
# =============================================================================

def bun(h, c, radii, turns=1.6, n=14):
    """Knot of hair with its axis pointing back; the strands wind round it."""
    c, (rx, ry, rz) = np.array(c, float), radii
    lat = np.radians((-38, -8, 20, 46, 68))
    P, uv = [], []
    for i, a in enumerate(lat):
        for k in range(n + 1):
            b = TAU * k / n
            swell = 1 + 0.045 * math.sin(3 * b + 4.5 * a)                        # three strands laid into each other
            P.append(c + (rx * math.cos(a) * math.cos(b) * swell, -ry * math.sin(a), rz * math.cos(a) * math.sin(b) * swell))
            uv.append((0.55 * i + 0.25 * math.sin(a), turns * k / n * 2))
    P.append(c + (0, -ry * 0.96, 0))
    uv.append((0.55 * len(lat), turns))
    P, uv = np.array(P), np.array(uv)
    faces = ff.grid_faces(len(lat), n + 1)
    last = (len(lat) - 1) * (n + 1)
    faces = np.concatenate([faces, [(last + k, last + k + 1, len(P) - 1) for k in range(n)]])
    fuv = uv[faces]
    weld = np.arange(len(P))
    weld[np.arange(len(lat)) * (n + 1) + n] = np.arange(len(lat)) * (n + 1)
    idx = weld[faces]
    t = P[idx]
    if (np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]) * (t.mean(1) - c)).sum() < 0:
        idx, fuv = idx[:, ::-1], fuv[:, ::-1]
    h.mesh(P, idx, fuv, "hair")


def coil(h, c, rx, rz, r, tilt=0.0, n=16, m=5):
    """Rope of hair wrapped round the root of a knot."""
    c = np.array(c, float)
    P, uv = [], []
    for i in range(n + 1):
        a = TAU * i / n
        o = np.array((math.cos(a), 0, math.sin(a)))
        for k in range(m + 1):
            b = TAU * k / m + a * 2
            P.append(c + o * (rx, 0, rz) + o * r * math.cos(b) + np.array((0, -1, 0)) * (r * math.sin(b) + tilt * math.sin(a)))
            uv.append((k / m * 0.7, i / n * 2.6))
    P, uv = np.array(P), np.array(uv)
    faces = ff.grid_faces(n + 1, m + 1)
    fuv = uv[faces]
    weld = np.arange(len(P))
    for i in range(n + 1):
        weld[i * (m + 1) + m] = i * (m + 1)
    weld[n * (m + 1):] = weld[:m + 1]                                            # the twist makes two whole turns, so the ends meet
    idx = weld[faces]
    t = P[idx]
    d = t.mean(1) - c
    hub = d * (1, 0, 1)
    hub = hub / np.maximum(np.linalg.norm(hub / (rx, 1, rz), axis=1, keepdims=True), 1e-9)
    if (np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]) * (d - hub)).sum() < 0:
        idx, fuv = idx[:, ::-1], fuv[:, ::-1]
    h.mesh(P, idx, fuv, "hair")


def moustache(h, f, drop, width, height):
    """Two swept lobes from the philtrum past the corners of the mouth."""
    rows = np.linspace(-1, 1, 5)
    for s in (-1, 1):
        t = np.linspace(0, 1, 8)
        cx = np.interp(t, (0, 0.35, 0.72, 1), (0.0006, 0.0130, f.mouth_w + 0.0030, f.mouth_w + 0.0055))
        cz = np.interp(t, (0, 0.35, 0.72, 1), (-0.0552, -0.0562, -0.0648, -0.0648 - drop))
        w = width * np.interp(t, (0, 0.15, 0.5, 0.8, 1), (0.72, 0.95, 1.0, 0.80, 0.25))
        tx, tz = np.gradient(cx), np.gradient(cz)
        L = np.hypot(tx, tz)
        P = []
        for k in rows:
            x, z = np.maximum(cx - tz / L * k * w * 0.5, 0.0002), cz + tx / L * k * w * 0.5
            lon = ff.lon_at(f, s * x, z)
            o = height * (1 - k * k) ** 0.6 * np.interp(t, (0, 0.2, 0.8, 1), (0.75, 1.0, 0.85, 0.35)) - 0.0006
            P.append(sculpt(f, lon, z) + np.array((0.25 * s, 0.97, 0.0)) * o[:, None])
        P = np.stack(P, 1).reshape(-1, 3)
        faces = ff.outward(P, ff.grid_faces(8, 5), np.repeat(np.array([(0.25 * s, 1.0, 0.0)]), len(P), 0))
        phi = math.radians(38)
        uv = np.stack([(np.abs(P[:, 0]) * math.cos(phi) + P[:, 2] * math.sin(phi)) / ff.HAIR_M, (P[:, 2] * math.cos(phi) - np.abs(P[:, 0]) * math.sin(phi)) / ff.HAIR_M], -1)
        h.mesh(P, faces, uv[faces], "hair")


def beard(h, f, top, thick, low=-0.1235):
    """Close beard from the sideburns round the jaw and up to the lower lip. top: [(|lon| deg, zc)]."""
    d = np.array((-83, -75, -66, -57, -48, -40, -33, -27, -21, -14, -7, 0, 7, 14, 21, 27, 33, 40, 48, 57, 66, 75, 83), float)
    lon, hi = np.radians(d), np.interp(np.abs(d), *np.array(top, float).T)
    t = np.array((0, 0.10, 0.32, 0.58, 0.82, 1.0))[:, None]
    o = np.array((-0.0006, 0.55, 1.0, 1.0, 0.8, -0.0006))
    Z = hi[None, :] + (low - hi[None, :]) * t
    Ln = np.broadcast_to(lon[None, :], Z.shape)
    N = skin_normal(f, Ln, Z)
    off = np.where(o < 0, o, o * thick)[:, None] * np.where(np.abs(d) > 80, 0.25, 1.0)[None, :]
    P = (sculpt(f, Ln, Z) + N * off[..., None]).reshape(-1, 3)
    faces = ff.outward(P, ff.grid_faces(*Z.shape), N.reshape(-1, 3))
    uv = np.stack([Ln * 0.085 / ff.HAIR_M, Z / ff.HAIR_M], -1).reshape(-1, 2)
    h.mesh(P, faces, uv[faces], "hair")


def raised(f, by):
    """Hairline of the shell above a fade: the clippered part below is paint on skin."""
    return lambda g, lon: hairline(g, lon) + by * ss(0.95, 1.20, np.abs(lon))


def hair_driver(h, f):
    ff.hair_shell(h, f, lambda lon, zc, t: 0.0006 + 0.0062 * ss(0.052, 0.088, zc), jag=0.0004, line=raised(f, 0.030))
    beard(h, f, ((0, -0.0835), (8, -0.0840), (17, -0.0815), (23, -0.0700), (28, -0.0580), (34, -0.0560), (46, -0.0610), (57, -0.0560), (68, -0.0330), (76, -0.0100), (84, 0.0040)), 0.0029)
    moustache(h, f, 0.0080, 0.0068, 0.0027)


def hair_hydrant(h, f):
    ff.hair_shell(h, f, lambda lon, zc, t: 0.0008 + 0.0022 * ss(0.050, 0.080, zc), jag=0.0005, line=raised(f, 0.022))
    r = rng(f.seed)
    golden, made, k = PI * (3 - math.sqrt(5)), 0, 0
    while made < 118:                                                             # two-strand twists, each leaning its own way
        a, zc = (k * golden + PI) % TAU - PI, TOP - 0.0012 - 0.072 * (k / 150) ** 1.10
        k += 1
        if zc < float(hairline(f, a)) + (0.006 if abs(a) < 1.0 else 0.030):
            continue
        made += 1
        S = sculpt(f, a, zc)
        N = ff.skull_normal(S)
        fall = np.array((N[0], N[1], -0.9)) + r.normal(0, 0.35, 3)
        fall -= N * (fall @ N)
        fall /= np.linalg.norm(fall)
        L, R = r.uniform(0.0150, 0.0205), r.uniform(0.0050, 0.0062)
        side = np.cross(N, fall)
        pts, uv = [], []
        for i, (q, w) in enumerate(((0.0, 1.0), (0.62, 0.86))):
            o = S + N * (0.0008 + L * 0.62 * math.sin(q * 1.9)) + fall * L * 0.80 * q * q
            for j in range(4):
                b = TAU * j / 3 + i * 1.0
                pts.append(o + (side * math.cos(b) + (fall * (1 - q) - N * q) * math.sin(b)) * R * w)
                uv.append((j / 3 * 0.45 + 0.13 * made, q * L / ff.HAIR_M * 1.6))
        pts.append(S + N * (0.0008 + L * 0.56) + fall * L * 0.92)
        uv.append((0.2 + 0.13 * made, L / ff.HAIR_M * 1.7))
        faces = np.concatenate([ff.grid_faces(2, 4), [(4 + j, 5 + j, 8) for j in range(3)]])
        P, uv = np.array(pts), np.array(uv)
        fuv, weld = uv[faces], np.arange(9)
        weld[[3, 7]] = (0, 4)
        idx = weld[faces]
        t, hub = P[idx], (P[0:3].mean(0) + P[4:7].mean(0)) * 0.5
        if (np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]) * (t.mean(1) - hub)).sum() < 0:
            idx, fuv = idx[:, ::-1], fuv[:, ::-1]
        h.mesh(P, idx, fuv, "hair")


def swept_back(h, f, knot, part_deg=None, volume=0.0045):
    """Hair combed back tight over the ears into a knot at the nape, with an optional side parting."""
    def thick(lon, zc, t):
        o = 0.0026 + volume * ss(0.045, 0.100, zc) + 0.0006 * np.sin(lon * 11)
        if part_deg is not None:
            x = sculpt(f, lon, zc)
            o = o - 0.0030 * ff.bell(x[..., 0], 0.072 * math.sin(math.radians(part_deg)), 0.0035) * ss(0.060, 0.075, zc) * ss(-0.05, 0.02, x[..., 1])
        return o
    ff.hair_shell(h, f, thick, jag=0.0016, pull=((0, 0.105, 0.050), knot))
    r = rng(f.seed + 3)
    for s in (-1, 1):                                                            # fine hairs that escape at temple and nape
        for d, z0, z1 in ((66, 0.024, -0.004), (74, 0.010, -0.014)):
            lock(h, f, [(s * (d + 3), z0, 0.0016), (s * d, 0.5 * (z0 + z1), 0.0020), (s * (d + r.uniform(-2, 3)), z1, 0.0006)], 0.0060, 0.0007, r.random(), 0.12)


def hair_officer(h, f):
    swept_back(h, f, (0, -0.088, -0.048), part_deg=24, volume=0.0060)
    bun(h, (0, -0.0850, -0.0490), (0.0310, 0.0265, 0.0235))
    coil(h, (0, -0.0900, -0.0490), 0.0265, 0.0190, 0.0070, 0.002)


def hair_nozzle(h, f):
    swept_back(h, f, (0, -0.090, -0.046), volume=0.0035)
    bun(h, (0, -0.0880, -0.0470), (0.0215, 0.0250, 0.0205), turns=2.2)
    coil(h, (0, -0.0905, -0.0470), 0.0190, 0.0180, 0.0060, 0.003)
    for s, d in ((-1, 170), (1, 176)):                                           # ends tucked out of the knot
        lock(h, f, [(s * d, -0.050, 0.0150), (s * (d - 4), -0.066, 0.0130), (s * (d - 7), -0.080, 0.0060)], 0.0110, 0.0016, 0.3 * s, 0.10)


def hair_amr_lead(h, f):
    swept_back(h, f, (0, -0.088, -0.052), part_deg=-8, volume=0.0040)
    bun(h, (0, -0.0840, -0.0530), (0.0265, 0.0270, 0.0215), turns=1.2, n=16)
    coil(h, (0, -0.0850, -0.0530), 0.0235, 0.0185, 0.0042, 0.001)                # elastic under a smooth wrap


def hair_chief_c4(h, f):
    """Parted on the left, combed across; thinner at the corners. Plus the moustache."""
    px = -0.040

    def thick(lon, zc, t):
        x = sculpt(f, lon, zc)[..., 0]
        top = ss(0.052, 0.092, zc)
        return 0.0020 + 0.0012 * ss(-0.02, 0.05, zc) + top * (0.0062 + 0.0050 * ss(px, px + 0.03, x) * ss(0.075, 0.0, x)) - 0.0050 * top * ff.bell(x, px, 0.0045)
    ff.hair_shell(h, f, thick)
    r = rng(f.seed)
    for k, d in enumerate((-22, -13, -4, 5, 14, 23, 33)):                        # combed over from the parting
        z = float(hairline(f, math.radians(d))) + r.uniform(-0.001, 0.002)
        b = r.uniform(0.0060, 0.0090)
        lock(h, f, [(d, z, -0.0004), (d + 9, z + 0.008, b * 0.7), (d + 24, z + 0.017, b), (d + 44, z + 0.020, b * 0.9), (d + 60, z + 0.012, b * 0.45)], 0.0180, 0.0020, r.random(), 0.25, 0.12)
    for s in (-1, 1):
        for d, z0, z1 in ((80, 0.020, -0.0135), (72, 0.036, 0.0030)):
            lock(h, f, [(s * (d + 5), z0, 0.0024), (s * (d + 2), 0.5 * (z0 + z1), 0.0030), (s * d, z1, 0.0005)], 0.0120, 0.0012, r.random())
    moustache(h, f, 0.0145, 0.0128, 0.0062)


def hair_amr_partner(h, f):
    """Tapered sides under a wavy top that is pushed back."""
    ff.hair_shell(h, f, lambda lon, zc, t: 0.0016 + 0.0014 * ss(-0.02, 0.05, zc) + ss(0.054, 0.095, zc) * (0.0090 + 0.0024 * np.sin(zc * 260 + 2.2 * np.sin(lon * 3)) + 0.0016 * np.sin(lon * 7)))
    r = rng(f.seed)
    for k, d in enumerate((-48, -38, -29, -20, -11, -2, 7, 16, 25, 34, 43)):
        z = float(hairline(f, math.radians(d))) + r.uniform(-0.001, 0.003)
        a, b = r.uniform(-9, 9), r.uniform(0.0085, 0.0130)
        lock(h, f, [(d, z, -0.0004), (d + a, z + 0.008, b * 0.75), (d - a * 0.4, z + 0.018, b * 1.05), (d + a * 0.8, z + 0.028, b * 0.85), (d - a * 0.3, z + 0.038, b)], 0.0200, 0.0030, r.random(), 0.35, 0.12)
    for s in (-1, 1):
        for d, z0, z1 in ((80, 0.020, -0.0120), (72, 0.036, 0.0040), (150, -0.030, -0.0660), (168, -0.032, -0.0680)):
            lock(h, f, [(s * (d + 5), z0, 0.0020), (s * (d + 2), 0.5 * (z0 + z1), 0.0026), (s * d, z1, 0.0005)], 0.0135, 0.0012, r.random())


# =============================================================================
# 3. ASSEMBLY
# =============================================================================

def spec_of(role):
    return ff.head_spec(tag=f"crew_{role}", **CREW[role]["spec"])


def build_crew():
    """[Part] with Head_<role> and its child Chinstrap_<role> for everyone. All origins are the Head joint."""
    parts = []
    for role in CREW:
        f = spec_of(role)
        h = ff.Part(f"Head_{role}", HEAD, None, f"head_{role}", f"crew_{role}")
        h.ao_floor = 0.62
        ff.sculpt_head(h, f)
        globals()[f"hair_{role}"](h, f)
        skull = ff.BVHTree.FromBMesh(shaved(h))                                  # the strap runs over sideburns and beard, not through them
        ff.brows_and_lashes(h, f)
        ff.check_lid_colour(f, h)
        c = ff.Part(f"Chinstrap_{role}", HEAD, h.name, f"strap_{role}", f"crew_{role}")
        ff.chin_strap(c, skull)
        parts += [h, c]
    return parts


def shaved(h):
    """Copy of a head without ears and eyes, which the strap's rays must not hit, for ray casting."""
    bm = ff.bmesh.new()
    eye = h._mat("eye")
    for f in h.bm.faces:
        co = [v.co for v in f.verts]
        mid = sum(co, ff.Vector()) / len(co) - HC
        if f.material_index == eye or (abs(mid.x) > 0.064 and -0.040 < mid.y < 0.016 and -0.050 < mid.z < 0.045):
            continue
        bm.faces.new([bm.verts.new(q) for q in co])
    bm.normal_update()
    return bm


def strap_sheet():
    """256 px aramid webbing and the moulded buckle."""
    n, s = 256, ff.Sheet(256, 256)
    y, x = np.mgrid[0:n, 0:n]
    web = np.abs(np.sin(x * PI / 8 + (y // 6 % 2) * PI / 2))
    edge = np.minimum(y[:160], 159 - y[:160]) < 14
    col = ff.rgb(46, 46, 49) * (0.60 + 0.48 * web)[..., None]
    s.put("black", "tape", 0, 0, col[:160] * np.where(edge, 0.74, 1.0)[..., None], 0.74, 0.0, (web * 2.6)[:160])
    g = ff.fbm(n, 78, 8, 4)
    s.put("plastic", "fit", 0, 160, ff.mix(ff.rgb(56, 57, 61), ff.rgb(34, 34, 37), g)[:96], (0.38 + 0.2 * g)[:96], 0.0, (g * 2)[:96])
    return s


def register():
    ff.SHEETS["strap"] = strap_sheet()
    for role in CREW:
        for mat, name in (("skin", "FF_Skin"), ("eye", "FF_Eye_Cornea"), ("hair", "FF_Hair")):
            ff.SURFACE[(f"crew_{role}", mat)] = (f"{name}_{role}", None)
        ff.SURFACE[(f"crew_{role}", "*")] = ("FF_Aramid_Black", "strap")


def materials():
    mats = {"FF_Aramid_Black": ff.material("FF_Aramid_Black", ff.SHEETS["strap"].images("crew_strap", 0.4))}
    relief = {}
    for role, who in CREW.items():
        f = spec_of(role)
        mats[f"FF_Skin_{role}"] = ff.material(f"FF_Skin_{role}", ff.face_sheet(f))
        mats[f"FF_Eye_Cornea_{role}"] = ff.eye_material(f"FF_Eye_Cornea_{role}", f)
        kind = who["kind"]
        maps = ff.hair_maps(f"crew_{role}_hair", f.hair_rgb, kind, STRANDS[kind], f.grey, 0.58 if kind == "coil" else 0.44, relief=relief.get(kind))
        relief[kind] = {k: maps[k] for k in ("normal", "orm")}                   # one relief per kind of hair, one colour per person
        mats[f"FF_Hair_{role}"] = ff.hair_material(f"FF_Hair_{role}", maps)
        print(f"  painted {role:12s} {who['who']}")
    return mats


# =============================================================================
# 4. CHECKS
# =============================================================================

def distinct():
    """No clones: every pair must differ in bone (RMS distance of the two sculpts over the face) and no two share a palette."""
    lon, zc = np.meshgrid(np.linspace(-1.2, 1.2, 81), np.linspace(-0.11, 0.05, 81))
    S = {r: sculpt(spec_of(r), lon, zc) for r in CREW}
    S["(player)"] = sculpt(ff.HERO_FACE, lon, zc)
    names, worst = list(S), (9.0, "")
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            d = 1000 * float(np.sqrt(((S[a] - S[b]) ** 2).sum(-1).mean()))
            worst = min(worst, (d, f"{a} / {b}"))
    if worst[0] < 1.0:
        raise RuntimeError(f"{worst[1]} have nearly the same face ({worst[0]:.2f} mm RMS)")
    for key in ("skin", "iris", "hair_rgb"):
        if len({repr(CREW[r]["spec"][key]) for r in CREW}) != len(CREW):
            raise RuntimeError(f"two crew members share their {key}")
    print(f"  distinct: closest pair {worst[1]}, {worst[0]:.2f} mm RMS over the face; 7 skin tones, irises and hair colours")


def fits(parts):
    """What the Godot controllers ask of a swapped head: eyeballs their blinking lids can find, and hair that stays inside the
    helmet shell or, on the medics, inside the largest size of the ball cap."""
    for h in parts:
        if not h.name.startswith("Head_"):
            continue
        role = h.name[5:]
        by = {"eye": [], "hair": []}
        for f in h.bm.faces:
            k = h.mats[f.material_index]
            if k in by:
                by[k] += [tuple(v.co) for v in f.verts]
        eye, hair = np.array(by["eye"]), np.array(by["hair"])
        boxes = [(q.min(0), q.max(0)) for q in (eye[eye[:, 0] < 0], eye[eye[:, 0] > 0])]
        r = [max(b[0] - a[0], b[2] - a[2]) * 0.5 for a, b in boxes]
        level = abs((boxes[0][0] + boxes[0][1])[2] - (boxes[1][0] + boxes[1][1])[2]) * 0.5
        if not all(0.007 < q < 0.020 for q in r) or level > 0.004:
            raise RuntimeError(f"{role}: eyeballs of {r} m, {level} m apart in height, get no eyelids")
        up = hair[hair[:, 2] > 1.744]
        if role in MEDICS:
            q = (up - (0, 0.006, 1.744)) / (0.090, 0.112, 0.088)                  # CAP_CENTER / CAP_RADII in pfr_crewmates.gd
            need, limit = float(np.linalg.norm(q, axis=1).max()) + 0.02, 1.20
        else:
            q = (up - (0, 0.002, 1.738)) / (0.1020, 0.1250, 0.1160)               # dome() in build_helmet()
            need, limit = float(np.linalg.norm(q, axis=1).max()), 1.0
        if need > limit:
            raise RuntimeError(f"{role}: hair reaches {need:.3f} of its headgear, limit {limit}")
        print(f"  {role:12s} eyeball {1000 * r[0]:.1f} mm, hair fills {need:.2f} of {limit:.2f} ({'cap' if role in MEDICS else 'helmet'})")


def audited_crew():
    parts = build_crew()
    tris = ff.audit("V17 PF&R / AMR CREW HEADS", parts, [], CREW_TRIS, CREW_SURFACES)
    for role in CREW:
        t = tris[f"Head_{role}"]
        if not HEAD_TRIS[0] <= t <= HEAD_TRIS[1]:
            raise RuntimeError(f"Head_{role} has {t} triangles, outside {HEAD_TRIS}")
        if any(max(abs(a - b) for a, b in zip(p.pivot, HEAD)) > 1e-7 for p in parts if p.name.endswith(role)):
            raise RuntimeError(f"Head_{role} is not rooted at the Head joint")
    fits(parts)
    distinct()
    return parts


def verify_glb(path):
    """Read the finished file the way Godot will: nodes, parents, origins, surfaces, budget, and every image decoded."""
    js, blob = ff.read_glb(path)
    nodes = js["nodes"]
    index = {nd["name"]: i for i, nd in enumerate(nodes)}
    want = np.array((HEAD[0], HEAD[2], -HEAD[1]))
    total = 0
    print(f"\n=== {path.name}: as exported ===")
    for role in CREW:
        if f"Head_{role}" not in index or f"Chinstrap_{role}" not in index:
            raise RuntimeError(f"{role} is missing from {path.name}")
        nd, st = nodes[index[f"Head_{role}"]], nodes[index[f"Chinstrap_{role}"]]
        if index[f"Chinstrap_{role}"] not in nd.get("children", []):
            raise RuntimeError(f"Chinstrap_{role} is not a child of its head")
        if np.abs(np.array(nd.get("translation", (0, 0, 0))) - want).max() > 1e-5 or np.abs(np.array(st.get("translation", (0, 0, 0)))).max() > 1e-5:
            raise RuntimeError(f"Head_{role} or its strap is off the Head joint")
        for q in (nd, st):
            if np.abs(np.array(q.get("rotation", (0, 0, 0, 1))) - (0, 0, 0, 1)).max() > 1e-5 or np.abs(np.array(q.get("scale", (1, 1, 1))) - 1).max() > 1e-5:
                raise RuntimeError(f"{q['name']} is rotated or scaled")
        names, tris = [], 0
        for q in (nd, st):
            for pr in js["meshes"][q["mesh"]]["primitives"]:
                names.append(js["materials"][pr["material"]]["name"])
                tris += js["accessors"][pr["indices"]]["count"] // 3
        if sorted(names) != sorted([f"FF_Skin_{role}", f"FF_Eye_Cornea_{role}", f"FF_Hair_{role}", "FF_Aramid_Black"]):
            raise RuntimeError(f"Head_{role} has surfaces {names}")
        total += tris
        print(f"  Head_{role:12s} {tris:5d} tris with strap   {', '.join(names)}")
    for im in js["images"]:
        bv = js["bufferViews"][im["bufferView"]]
        raw = blob[bv.get("byteOffset", 0):bv.get("byteOffset", 0) + bv["byteLength"]]
        tmp = ff.TMP / "check.png"
        tmp.write_bytes(raw)
        img = bpy.data.images.load(str(tmp), check_existing=False)
        px = np.empty(len(img.pixels), np.float32)
        img.pixels.foreach_get(px)
        px = px.reshape(-1, 4)[:, :3] * 255
        print(f"  image {im['name']:28s}{img.size[0]}x{img.size[1]}  max RGB {px.max():5.0f}  mean {px.mean():5.1f}  {len(raw) / 1024:7.0f} KB")
        if px.max() <= 50 or ("_face_" in im["name"] and min(img.size) < 2048):
            raise RuntimeError(f"embedded image {im['name']} is black or too small")
        bpy.data.images.remove(img)
    print(f"  TOTAL {total:,} triangles, {len(js['materials'])} materials, {len(js['images'])} images, {path.stat().st_size:,} bytes -> {path}")
    if not CREW_TRIS[0] <= total <= CREW_TRIS[1]:
        raise RuntimeError(f"{total} triangles, outside {CREW_TRIS}")


# =============================================================================
# 5. LINE-UP (Cycles)
# =============================================================================

def render_lineup(prefix):
    """One macro portrait each, a little off axis, and all seven on one sheet. The medics go without a chin strap."""
    prefix.parent.mkdir(parents=True, exist_ok=True)
    ff.skin_for_cycles()
    ff.studio(160)
    c = (0, 0.03, 1.672)
    ff.softbox("Key", (0.95, 1.55, 2.15), c, 0.7, 34, (1.0, 0.95, 0.88))
    ff.softbox("Fill", (-1.30, 1.30, 1.55), c, 1.3, 11, (0.84, 0.92, 1.0))
    ff.softbox("RimL", (-0.90, -1.20, 2.05), c, 0.5, 30, (0.80, 0.90, 1.0))
    ff.softbox("RimR", (1.10, -1.00, 1.85), c, 0.5, 22, (1.0, 0.86, 0.70))
    shots = []
    for role in CREW:
        for ob in bpy.data.objects:
            if ob.name.startswith(("Head_", "Chinstrap_")):
                ob.hide_render = not ob.name.endswith("_" + role) or (ob.name.startswith("Chinstrap_") and role in MEDICS)
        shots.append(ff.shoot(prefix.parent / f"{prefix.name}_{role}.png", (0.30, 1.28, 1.700), c, 120, (1024, 1280)))
    ff.contact_sheet(shots, 4, prefix.parent / f"{prefix.name}_lineup.png")


def main():
    register()
    if ff.DRY or bpy is None:
        if not ff.DRY:
            raise SystemExit("Needs Blender (see the top of this file), or --dry-run")
        audited_crew()
        print("\n=== textures, read back from disk ===")
        materials()
        ff.print_images()
        print("DRY RUN OK: nothing exported")
        return
    bpy.ops.wm.read_factory_settings(use_empty=True)
    parts = audited_crew()
    mats = materials()
    ff.assemble(parts, [], mats, False)
    ff.export(OUT_GLB)
    verify_glb(OUT_GLB)
    if ff.RENDER:
        render_lineup(ff.RENDER)


if __name__ == "__main__":
    main()
