#!/usr/bin/env python3
"""
V16  PROVIDENCE PORTLAND MEDICAL CENTER HERO  (4805 NE Glisan St, 1N2E31BD-3500-B1 and 1N2E31BD-3700-B2)
--------------------------------------------------------------------------------------------------------------------
Blender --background --python scripts/build_v16_hero_providence_hospital.py [-- --render /tmp/v16_hero_providence_sheet] [--out x.glb]
python3 scripts/build_v16_hero_providence_hospital.py --dry-run [--textures DIR]     geometry, budget, bounds, colliders, textures; no Blender

Sources (looked at, not invented):
  data/buildings.geojson              both surveyed footprints with their six courtyards, projected with the repo's LocalProjection
  godot_sim/data/sim_runtime.json     the DEM under every wall, drive and post (the campus falls 11 m from Glisan to the freeway)
  DOGAMI lidar surface model          roof height of every block; it lines up with the survey to about a metre
  PortlandMaps ortho, winter 2024     roofs, helipad, forecourt loop, skybridges, entrance canopies, stair towers
  Wikimedia Commons, 12 Nov 2009      front and angle photographs: brick colours, the sign wall, colonnade, red EMERGENCY canopy
  Wikimedia Commons, aerial           glass tower and its sunshades, pink precast garages, helipad, ribbon-window office blocks
  DOGAMI RVS Mult_hos01 (2006)        west entrance tower, 1941 window bays and piers, colonnade soffit, storey counts

Where the brief and the evidence disagree, the evidence wins (Rule of Evidence, V16 method, section 1.3):
  * No cream precast ward towers. The campus is brick (1941, c.1950, 1980s, 1990s) with one glass tower, the 11-storey 2008 cancer centre.
  * The helipad is on the roof of the north parking structure, not on a tower. It is a white cross with a red H in a yellow and a white ring.
  * EMERGENCY hangs at the west end of the colonnade on the Glisan forecourt, not on NE 47th Ave.
  * The wall sign has white letters. The brief's blue light is kept as their halo after dark.
Kept behind BRIEF_ADDITIONS because no source shows them: the AMBULANCE ONLY wording, amber lights between the green helipad lights.
Interpretation, no photograph found: courtyard elevations, the tower's south and east faces below the podium roof, garage interiors, every
room, the drawing of the monument sign (a low blue curved wall does stand there in the ortho and the lidar), and the windsock.

Geometry is authored in Godot world metres (x east, y up, z south) and exported 1:1, so the GLB mounts at Vector3.ZERO.
Collider volumes travel as empties under ProvidenceHospital_Markers (BOX_, FLOOR_, PROP_ centred, POLE_, BOLLARD_ at the foot; scale = size).
"""
import json
import math
import os
import random
import shutil
import struct
import sys
import tempfile
import zlib
from pathlib import Path

try:
    import numpy as np
except ImportError:                                     # the system python3 has no numpy: borrow the interpreter Blender ships
    _py = sorted(Path("/Applications/Blender.app/Contents/Resources").glob("*/python/bin/python3.*"))
    if _py and "PROVIDENCE_REEXEC" not in os.environ:
        os.execve(str(_py[-1]), [str(_py[-1]), *sys.argv], {**os.environ, "PROVIDENCE_REEXEC": "1"})
    sys.exit("numpy is required: run inside Blender, or use any python3 that has numpy")

try:
    import bpy
    from mathutils import Matrix, Vector
except ImportError:                                     # --dry-run
    bpy = None

ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]


def arg(flag, default=None):
    return Path(ARGS[ARGS.index(flag) + 1]) if flag in ARGS else default


ROOT = Path(__file__).resolve().parent.parent
OUT = arg("--out", ROOT / "godot_sim" / "assets_v4" / "v16_hero_providence_hospital.glb").resolve()
RENDER = arg("--render")
MAIN_ID, OFFICE_ID = "1N2E31BD-3500-B1", "1N2E31BD-3700-B2"
MIN_TRIS, MAX_TRIS = 14500, 17500
BRIEF_ADDITIONS = True
N = 2048                                                # every texture is N x N
RNG = random.Random(4805)

# ------------------------------------------------------------------------------------------------ ground and footprint
_rt = json.loads((ROOT / "godot_sim/data/sim_runtime.json").read_text())["dem"]
_D = np.array(_rt["heights"], float).reshape(_rt["ny"], _rt["nx"])


def dem(x, z):
    """Same bilinear sample as WorldData._sample_dem()."""
    fx = (x - _rt["xmin"]) / (_rt["xmax"] - _rt["xmin"]) * (_rt["nx"] - 1)
    fy = (-z - _rt["ymin"]) / (_rt["ymax"] - _rt["ymin"]) * (_rt["ny"] - 1)
    i, j = int(fx), int(fy)
    a, b = fx - i, fy - j
    return float((_D[j, i] * (1 - a) + _D[j, i + 1] * a) * (1 - b) + (_D[j + 1, i] * (1 - a) + _D[j + 1, i + 1] * a) * b)


class LocalProjection:
    """geo_utils.LocalProjection: WGS84 to metres east and south of Station 9."""
    lat0, lon0 = 45.510639853548, -122.62234398286
    r = math.radians(lat0)
    k_lat = 111132.92 - 559.82 * math.cos(2 * r) + 1.175 * math.cos(4 * r)
    k_lon = 111412.84 * math.cos(r) - 93.5 * math.cos(3 * r)

    @classmethod
    def xz(cls, lon, lat):
        return (lon - cls.lon0) * cls.k_lon, -(lat - cls.lat0) * cls.k_lat


def survey():
    """Rings of both buildings (outline first, then courtyards) and the rings of everything else close by."""
    own, other = {}, {}
    for f in json.loads((ROOT / "data/buildings.geojson").read_text())["features"]:
        g, k = f["geometry"], f["properties"]["BLDG_ID"]
        if not g: continue
        polys = [g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]
        x, z = LocalProjection.xz(*polys[0][0][0][:2])
        if k in (MAIN_ID, OFFICE_ID): own[k] = [[LocalProjection.xz(*c[:2]) for c in r[:-1]] for r in polys[0]]
        elif 480 < x < 1040 and -2160 < z < -1680: other[k] = [[LocalProjection.xz(*c[:2]) for c in p[0][:-1]] for p in polys]
    return own, other


OWN, OTHERS = survey()
SV, MV = OWN[MAIN_ID][0], OWN[OFFICE_ID][0]
assert len(SV) == 129 and len(MV) == 26 and len(OWN[MAIN_ID]) == 7, "the survey polygons changed"
_all = SV + MV
X0, X1, Z0, Z1 = min(p[0] for p in _all), max(p[0] for p in _all), min(p[1] for p in _all), max(p[1] for p in _all)
DEM_MIN = min(dem(a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t) for r in (SV, MV) for a, b in zip(r, r[1:] + r[:1]) for t in np.linspace(0, 1, 9))
Y_SKIRT = DEM_MIN - 1.40


def srgb(r, g, b, k=1.0):
    f = lambda c: ((c / 255.0) / 12.92 if c <= 10.31 else ((c / 255.0 + 0.055) / 1.055) ** 2.4) * k
    return (f(r), f(g), f(b), 1.0)


BRICK_BASE = (216, 172, 130)                            # the brick sheet is buff; darker bricks are vertex tints of it


def brick(r, g, b):
    t, o = srgb(r, g, b), srgb(*BRICK_BASE)
    return (min(t[0] / o[0], 1), min(t[1] / o[1], 1), min(t[2] / o[2], 1), 1.0)


WHITE = (1.0, 1.0, 1.0, 1.0)
RGB_OLD, RGB_ORANGE, RGB_BUFF, RGB_TERRA, RGB_OFFICE, RGB_TOWER = (146, 88, 66), (182, 116, 76), (212, 168, 124), (184, 122, 82), (140, 82, 62), (176, 106, 70)
OLD, ORANGE, BUFF, TERRA, OFFICE, TOWER = (brick(*c) for c in (RGB_OLD, RGB_ORANGE, RGB_BUFF, RGB_TERRA, RGB_OFFICE, RGB_TOWER))
PINK, CAST, BLACK, STEEL, GALV = srgb(214, 184, 172), srgb(222, 212, 194), srgb(30, 31, 34), srgb(66, 70, 74), srgb(176, 182, 188)
VERDI, WHITEM, GREYM, ZINC, RUST = srgb(122, 176, 158), srgb(238, 240, 240), srgb(150, 156, 160), srgb(150, 166, 182), srgb(190, 110, 62)
DARKGLASS, PROVBLUE, YELLOW = srgb(58, 74, 88), srgb(24, 74, 140), srgb(226, 186, 52)


def mul(c, k):
    return (c[0] * k, c[1] * k, c[2] * k, c[3])


def V(*a):
    return np.array(a, float)


def unit(v):
    return v / max(float(np.linalg.norm(v)), 1e-9)


def rot_y(t):
    c, s = math.cos(t), math.sin(t)
    return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]], float)


UP = V(0, 1, 0)

# ------------------------------------------------------------------------------------------------ texture sheets
BRICK_M = 3.25                                          # the brick sheet tiles every 3.25 m: 48 courses of 16 standard bricks
# Bands run the full width and repeat along u. name: (pixel rows, metres tall, metres wide, repeats upwards)
TBANDS = {"PRECAST": (320, 6.0, 14.4, False), "SPAND": (96, 1.15, 14.4, False), "PANEL": (224, 4.0, 14.4, False), "LOUVER": (192, 2.4, 9.6, False), "COPPER": (96, .30, 8.0, False), "METAL": (96, .30, 8.0, False),
          "PAINT": (96, .30, 8.0, False), "STONE": (320, 3.0, 12.0, False), "TILE": (128, 2.0, 8.0, False), "PLINTH": (160, .60, 7.68, False), "CHECK": (320, 4.8, 9.6, False)}
GBANDS = {"WMEM": (448, 20.0, 80.0, True), "GRAV": (352, 16.0, 64.0, True), "TANR": (256, 14.0, 72.0, True), "SEAM": (192, 9.0, 36.0, False), "DECK": (320, 24.0, 96.0, True),
          "STALL": (160, 5.4, 52.0, False), "ASPH": (160, 14.0, 84.0, True), "CONC": (96, 6.0, 48.0, True), "HEDGE": (64, 1.5, 12.0, False)}


def _rows(bands, total):
    y, out = 0, {}
    for k, b in bands.items():
        out[k] = (y, y + b[0]); y += b[0]
    assert y == total, y
    return out


SHEETS = {"PV_Trim": (TBANDS, _rows(TBANDS, N)), "PV_RoofGround": (GBANDS, _rows(GBANDS, N))}
BAND_OF = {k: m for m, (b, _) in SHEETS.items() for k in b}
# One storey of a facade per band, baked with its windows. name: (pixel rows, storey height, bay width, bays across the sheet)
FBANDS = {"OLD": (288, 3.40, 3.60, 8), "WARD": (288, 3.28, 3.30, 8), "POD": (256, 4.40, 4.20, 8), "GLASS": (384, 4.15, 4.80, 6), "MIX": (320, 4.15, 3.60, 8),
          "RIBBON": (160, 1.70, 1.50, 16), "PARK": (192, 1.90, 9.00, 4), "LOBBY": (160, 3.40, 3.00, 8)}
FROWS = _rows(FBANDS, N)
# Picture regions in pixels (x, y, w, h), y down. The ones in CUTOUT keep an alpha channel: lettering and paint without a background.
SREG = {"PAD": (0, 0, 896, 896), "LOGO": (896, 0, 1152, 384), "EMERG": (896, 384, 1152, 160), "AMBO": (896, 544, 1152, 128), "FRANZ": (896, 672, 1152, 96), "CHILES": (896, 768, 576, 128),
        "PAVE": (1472, 768, 576, 128), "RECEPT": (0, 896, 1024, 384), "CORR": (1024, 896, 1024, 384), "MONU": (0, 1280, 1024, 448), "DOORS": (1024, 1280, 448, 448), "ROLLUP": (1472, 1280, 384, 448),
        "STAIRWIN": (1856, 1280, 192, 448), "FLAG_US": (0, 1728, 352, 200), "FLAG_OR": (352, 1728, 352, 200), **{f"PWIN{i}": (704 + 256 * i, 1728, 256, 200) for i in range(4)}, "TALLWIN": (1728, 1728, 320, 200)}
CUTOUT = ("PAD", "LOGO", "FRANZ", "CHILES", "PAVE")
SWATCH = {n: i for i, n in enumerate(["white", "warm", "amber", "red", "green", "blue", "black"])}
SW_Y = 1936                                             # row of flat glowing swatches, 64 px each
MATS = ("PV_Brick", "PV_FacadeWindow", "PV_Trim", "PV_RoofGround", "PV_Signage", "PV_GlassClear")

# ------------------------------------------------------------------------------------------------ mesh buckets
BUCKETS, OBJ = {}, "Providence_Hospital"


def part(name):
    global OBJ
    OBJ = f"Providence_{name}"


class Bucket:
    def __init__(self):
        self.v, self.f, self.uv, self.c, self.s = [], [], [], [], []


def emit(mat, pts, uvs, col, faces=None, smooth=False):
    b = BUCKETS.setdefault((OBJ, mat), Bucket()); i = len(b.v)
    b.v += [tuple(map(float, p)) for p in pts]; b.uv += [tuple(map(float, q)) for q in uvs]
    b.c += [tuple(col)] * len(pts) if isinstance(col[0], (int, float)) else [tuple(c) for c in col]
    for f in faces or [range(len(pts))]:                # fans, not n-gons: Blender has no tangents for n-gons
        for q in [f] if len(f) <= 4 else [(f[0], f[k], f[k + 1]) for k in range(1, len(f) - 1)]:
            b.f.append(tuple(i + k for k in q)); b.s.append(smooth)


def normal(p):
    """Newell normal; its length is twice the area."""
    n = np.zeros(3)
    for a, b in zip(p, list(p[1:]) + [p[0]]):
        n += np.cross(a, b)
    return n


def _split(P, t, lo, hi):
    """Clip a convex polygon (rows of xyz + rgba) to lo <= t <= hi."""
    for sgn, lim in ((1, lo), (-1, hi)):
        Q, q = [], []
        for i in range(len(P)):
            j = (i + 1) % len(P); a, b = sgn * (t[i] - lim), sgn * (t[j] - lim)
            if a >= 0: Q.append(P[i]); q.append(t[i])
            if a * b < 0:
                k = a / (a - b); Q.append(P[i] + (P[j] - P[i]) * k); q.append(t[i] + (t[j] - t[i]) * k)
        P, t = Q, q
        if len(P) < 3: return [], []
    return P, t


def T(name, pts, col=WHITE, out=None, axis=None):
    """Flat convex polygon in a tiling material. out: a vector the visible side must face, otherwise counter-clockwise is trusted."""
    pts = [V(*p) for p in pts]; n = normal(pts)
    if np.linalg.norm(n) < 2e-6: return
    if out is not None and n @ np.array(out, float) < 0:
        pts.reverse(); n = -n
        if not isinstance(col[0], (int, float)): col = list(col)[::-1]
    n = unit(n)
    if axis is not None: s = unit(V(*axis) - n * (V(*axis) @ n))
    elif abs(n[1]) > .8: s = V(1, 0, 0)
    else: s = unit(np.cross(UP, n))
    t_ax = np.cross(n, s); cols = [col] * len(pts) if isinstance(col[0], (int, float)) else col
    if name == "BRICK":                                 # courses line up all round the building: v is world height
        uv = np.array([(p @ s / BRICK_M, p @ t_ax / BRICK_M) for p in pts]); emit("PV_Brick", pts, uv - np.floor(uv.min(0)), cols); return
    mat = BAND_OF[name]; bands, rows = SHEETS[mat]; _, hm, wm, rep = bands[name]; y0, y1 = rows[name]
    U = [float(p @ s) / wm for p in pts]; off = math.floor(min(U)); tt = [float(p @ t_ax) for p in pts]
    vv = lambda t: 1 - (y1 - 1.5 - min(max(t, 0), 1) * (y1 - y0 - 3)) / N
    if rep:
        R = [np.r_[p, c, u - off] for p, c, u in zip(pts, cols, U)]; q0 = [t / hm for t in tt]
        for k in range(math.floor(min(q0) + 1e-6), math.ceil(max(q0) - 1e-6)):
            P, q = _split(R, q0, k, k + 1)
            if len(P) >= 3 and np.linalg.norm(normal([a[:3] for a in P])) > 2e-6:
                emit(mat, [a[:3] for a in P], [(a[7], vv(t - k)) for a, t in zip(P, q)], [a[3:7] for a in P])
    else:
        lo, hi = min(tt), max(tt); emit(mat, pts, [(u - off, vv((t - lo) / max(hi - lo, 1e-6))) for u, t in zip(U, tt)], cols)


def S(region, pts, col=WHITE, sub=(0, 0, 1, 1)):
    """Picture quad: pts bottom-left, bottom-right, top-right, top-left as read. sub: part of the picture, v up."""
    mat, (x, y, w, h) = "PV_Signage", SREG[region]; m = 1.5
    u = lambda a: (x + m + (w - 2 * m) * a) / N; v = lambda b: 1 - (y + h - m - (h - 2 * m) * b) / N
    emit(mat, pts, [(u(sub[0]), v(sub[1])), (u(sub[2]), v(sub[1])), (u(sub[2]), v(sub[3])), (u(sub[0]), v(sub[3]))], col)


def E(sw, pts, out=None, faces=None, smooth=False, col=WHITE):
    """Glowing polygon in one flat swatch colour."""
    pts = [V(*p) for p in pts]
    if out is not None and normal(pts) @ np.array(out, float) < 0: pts.reverse()
    emit("PV_Signage", pts, [((SWATCH[sw] * 64 + 32) / N, 1 - (SW_Y + 32) / N)] * len(pts), col, faces, smooth)


def glass(pts, out, mat="PV_GlassClear"):
    pts = [V(*p) for p in pts]
    if normal(pts) @ np.array(out, float) < 0: pts.reverse()
    emit(mat, pts, [(0, 0), (1, 0), (1, 1), (0, 1)], WHITE)


def box(name, c, size, col=WHITE, yaw=0.0, skip="b", R=None):
    """Box at centre c. skip: any of b t n(-z) s(+z) w(-x) e(+x)."""
    R = rot_y(yaw) if R is None else R; h = np.array(size) / 2; c = V(*c)
    q = lambda *a: c + R @ (np.array(a) * h)
    sides = {"s": [(-1, -1, 1), (1, -1, 1), (1, 1, 1), (-1, 1, 1)], "n": [(1, -1, -1), (-1, -1, -1), (-1, 1, -1), (1, 1, -1)],
             "e": [(1, -1, 1), (1, -1, -1), (1, 1, -1), (1, 1, 1)], "w": [(-1, -1, -1), (-1, -1, 1), (-1, 1, 1), (-1, 1, -1)],
             "t": [(-1, 1, 1), (1, 1, 1), (1, 1, -1), (-1, 1, -1)], "b": [(-1, -1, -1), (1, -1, -1), (1, -1, 1), (-1, -1, 1)]}
    nrm = {"s": (0, 0, 1), "n": (0, 0, -1), "e": (1, 0, 0), "w": (-1, 0, 0), "t": (0, 1, 0), "b": (0, -1, 0)}
    for k, p in sides.items():
        if k not in skip: T(name, [q(*a) for a in p], col, out=R @ V(*nrm[k]), axis=R @ V(1, 0, 0) if k in "tb" else None)


def tube(name, a, b, r0, r1, n, col=WHITE, cap=False, sw=None, cap0=False):
    """Round or polygonal bar with shared side vertices. sw: a glowing swatch instead of a trim band."""
    a, b = V(*a), V(*b); w = unit(b - a); u = unit(np.cross(V(1, 0, 0) if abs(w[0]) < .9 else UP, w)); v = np.cross(w, u)
    ring = lambda c, r: [c + r * (math.cos(2 * math.pi * i / n) * u + math.sin(2 * math.pi * i / n) * v) for i in range(n)]
    A, C = ring(a, r0), ring(b, r1)
    if r1 <= 0: P, fs = A + [b], [(i, (i + 1) % n, n) for i in range(n)]
    else: P, fs = A + C, [(i, (i + 1) % n, n + (i + 1) % n, n + i) for i in range(n)]
    if sw: E(sw, P, faces=fs, smooth=True)
    else:
        mat = BAND_OF[name]; y0, y1 = SHEETS[mat][1][name]; wm = SHEETS[mat][0][name][2]; ys = [1 - (y1 - 3) / N, 1 - (y0 + 3) / N]; per = 2 * math.pi * max(r0, r1) / wm
        emit(mat, P, [(abs(2 * (i % n) / n - 1) * per * .5, ys[i // n]) for i in range(len(P))], col, fs, n > 4)
    if cap and r1 > 0: E(sw, C, w) if sw else T(name, C, col, w)
    if cap0: T(name, A, col, -w)


class Wall:
    """p0 -> p1 runs left to right as seen from outside. u along the wall, v in world height, d outward."""
    def __init__(s, p0, p1):
        s.o = V(p0[0], 0, p0[1]); d = V(p1[0] - p0[0], 0, p1[1] - p0[1])
        s.L = float(np.linalg.norm(d)); s.u = d / s.L; s.n = V(-s.u[2], 0, s.u[0])

    def p(s, u, v, d=0.0):
        return s.o + s.u * u + s.n * d + V(0, v, 0)

    def xz(s, u, d=0.0):
        q = s.p(u, 0, d); return float(q[0]), float(q[2])

    def r(s, u0, u1, v0, v1, d=0.0):
        return [s.p(u0, v0, d), s.p(u1, v0, d), s.p(u1, v1, d), s.p(u0, v1, d)]

    def q(s, name, u0, u1, v0, v1, d=0.0, col=WHITE, back=False):
        T(name, s.r(u0, u1, v0, v1, d), col, -s.n if back else s.n)

    def b(s, name, u0, u1, v0, v1, d0, d1, col=WHITE, ends=True, top=True, bottom=False):
        s.q(name, u0, u1, v0, v1, d1, col)
        if ends:
            for u, o in ((u0, -s.u), (u1, s.u)): T(name, [s.p(u, v0, d0), s.p(u, v0, d1), s.p(u, v1, d1), s.p(u, v1, d0)], mul(col, .94), o)
        if top: T(name, [s.p(u0, v1, d1), s.p(u1, v1, d1), s.p(u1, v1, d0), s.p(u0, v1, d0)], col, UP, s.u)
        if bottom: T(name, [s.p(u0, v0, d1), s.p(u1, v0, d1), s.p(u1, v0, d0), s.p(u0, v0, d0)], mul(col, .85), -UP, s.u)

    def run(s, name, prof, e0, e1, col=WHITE):
        """Sweep a (d, v) profile, bottom to top, along the wall. e0/e1: how far each end grows per metre of d, for mitres."""
        for (d0, v0), (d1, v1) in zip(prof, prof[1:]):
            T(name, [s.p(-d0 * e0, v0, d0), s.p(s.L + d0 * e1, v0, d0), s.p(s.L + d1 * e1, v1, d1), s.p(-d1 * e0, v1, d1)], col, axis=s.u)

    def skin(s, name, u0, u1, v0, v1, holes=(), d=0.0, col=WHITE, back=False):
        """Wall face with rectangular openings (u0, u1, v0, v1) really cut out of it."""
        vs = sorted({v0, v1} | {v for h in holes for v in h[2:] if v0 < v < v1})
        for a, b in zip(vs, vs[1:]):
            m, x = (a + b) / 2, u0
            for h in sorted(h for h in holes if h[2] < m < h[3]):
                if h[0] > x + 1e-6: s.q(name, x, h[0], a, b, d, col, back)
                x = max(x, h[1])
            if x < u1 - 1e-6: s.q(name, x, u1, a, b, d, col, back)

    def reveal(s, name, h, depth, col=WHITE, sill=True, head=True, left=None, right=None):
        u0, u1, v0, v1 = h
        for u, o, d in ((u0, s.u, left or depth), (u1, -s.u, right or depth)): T(name, [s.p(u, v0, 0), s.p(u, v0, -d), s.p(u, v1, -d), s.p(u, v1, 0)], mul(col, .92), o)
        if head: T(name, [s.p(u0, v1, 0), s.p(u1, v1, 0), s.p(u1, v1, -depth), s.p(u0, v1, -depth)], mul(col, .8), -UP, s.u)
        if sill: T(name, [s.p(u0, v0, 0), s.p(u1, v0, 0), s.p(u1, v0, -depth), s.p(u0, v0, -depth)], col, UP, s.u)


# ------------------------------------------------------------------------------------------------ markers
MARK = []


def mark(kind, pos, R=None, scale=(1, 1, 1)):
    MARK.append((f"{kind}_{len(MARK):03d}", tuple(map(float, pos)), np.eye(3) if R is None else np.array(R, float), tuple(map(float, scale))))


def solid(w, u0, u1, v0, v1, d0, d1, kind="BOX"):
    mark(kind, w.p((u0 + u1) / 2, (v0 + v1) / 2, (d0 + d1) / 2), np.c_[w.u, UP, w.n], (u1 - u0, v1 - v0, d1 - d0))


# ------------------------------------------------------------------------------------------------ massing: blocks with lidar roof levels
G = lambda w, u, d=.3: dem(*w.xz(u, d))                 # ground just outside a wall
gmax = lambda w, u0, u1: max(G(w, u) for u in np.linspace(u0, u1, 7))


def R4(x0, x1, z0, z1):
    return [(x0, z1), (x1, z1), (x1, z0), (x0, z0)]


def inside(x, z, P):
    c = False
    for (a, b), (d, e) in zip(P, P[1:] + P[:1]):
        if (b > z) != (e > z) and x < (d - a) * (z - b) / (e - b) + a: c = not c
    return c


class Mass:
    """Vertical block: plan polygon (walls read left to right from outside), roof level, facade style, parapet, roof covering."""
    def __init__(s, name, style, pts, roof, deck="GRAV", tint=WHITE, par=.85, cope="METAL", ccol=BLACK, hip=0.0, obj="Hospital", free=(), col=None):
        a = sum(p[0] * q[1] - q[0] * p[1] for p, q in zip(pts, pts[1:] + pts[:1])); s.pts = list(pts) if a < 0 else list(pts)[::-1]
        s.name, s.style, s.roof, s.deck, s.tint, s.par, s.cope, s.ccol, s.hip, s.obj, s.free, s.col = name, style, roof, deck, tint, par, cope, ccol, hip, obj, free, col
        s.rect = len(pts) == 4 and all(min(abs(p[0] - q[0]), abs(p[1] - q[1])) < .02 for p, q in zip(s.pts, s.pts[1:] + s.pts[:1]))


S_ = lambda *k: [SV[i] for i in k]
OVAL = [(912.0 + 7.8 * math.cos(2 * math.pi * i / 14), -1867.0 - 6.4 * math.sin(2 * math.pi * i / 14)) for i in range(14)]
OC = dict(style="OLD", cope="COPPER", ccol=VERDI, obj="West1941")
GA = dict(style="GARAGE", deck="DECK", par=1.05, cope="SPAND", ccol=PINK, obj="Garages")
GT = dict(style="PRECAST", deck="SEAM", tint=ZINC, par=0, hip=2.3, obj="Garages")
OF = dict(deck="TANR", obj="Offices")
MASSES = [Mass(n, pts=p, roof=r, **k) for n, p, r, k in (
    # --- 1941 hospital: brick wings with copper copings round two courtyards, a taller cross tower with a tiled cupola
    ("O_N", R4(621.85, 652.4, SV[64][1], -1966.0), 75.6, OC), ("O_NB", R4(620.7, 634.0, SV[66][1], SV[67][1]), 78.8, {**OC, "style": "STAIR"}), ("O_WN", R4(621.9, 636.5, -1966.0, -1928.7), 75.6, OC),
    ("O_X", R4(608.1, 640.8, -1928.7, -1912.0), 79.6, {**OC, "style": "CROSS"}), ("O_XN", R4(608.1, 621.9, SV[70][1], -1928.7), 75.7, OC), ("O_XS", R4(608.1, 621.8, -1912.0, SV[73][1]), 75.7, OC),
    ("O_CUP", R4(617.3, 623.3, -1924.0, -1918.0), 84.6, dict(style="PLAIN", par=0, hip=2.7, deck="TILE", tint=WHITE, obj="West1941")), ("O_E", R4(640.8, 659.7, -1928.7, -1912.0), 75.6, OC),
    ("O_NS", R4(659.7, 676.5, -1943.1, -1902.0), 75.6, OC), ("O_NSP", R4(665.2, 674.5, -1938.0, -1902.0), 80.0, {**OC, "style": "PLAIN", "ccol": BLACK, "cope": "METAL"}),
    ("O_CT", R4(636.5, 654.6, -1966.0, -1936.0), 62.2, {**OC, "style": "PLAIN"}), ("O_CT2", R4(654.6, 659.7, -1943.0, -1928.7), 62.2, {**OC, "style": "PLAIN"}), ("O_CT3", R4(636.5, 654.6, -1936.0, -1928.7), 69.3, OC),
    ("O_SL", R4(636.0, 659.7, -1912.0, -1906.7), 69.3, OC), ("O_S", R4(621.8, 636.0, -1912.0, -1876.3), 75.6, OC), ("O_SB", R4(620.9, 634.0, SV[78][1], SV[80][1]), 78.6, {**OC, "style": "STAIR"}),
    ("O_SE", R4(622.1, 649.0, -1876.3, -1862.0), 75.6, OC), ("O_SW", R4(649.0, 658.1, -1876.3, -1862.4), 80.1, dict(style="PLAIN", deck="WMEM", obj="West1941")), ("CON", R4(626.4, 631.7, -1862.0, -1846.2), 71.6, dict(style="PLAIN", obj="West1941")),
    # --- 1990s south-west wing and the 1980s main block with its colonnade
    ("D_L", S_(*range(86, 100)) + [(658.3, SV[99][1]), (658.3, -1846.2)], 71.4, dict(style="WING", deck="WMEM", tint=srgb(214, 216, 218), obj="SouthFront", col=[(592.9, 665.4, -1840.8, -1814.0), (596.4, 658.3, -1846.2, -1840.8), (658.3, 665.4, -1843.0, -1840.8), (596.2, 665.3, -1814.0, -1810.4), (619.5, 662.1, -1810.4, -1806.7)])),
    ("D_UP", R4(610.2, 653.5, -1842.2, -1812.3), 76.0, dict(style="PLAIN", deck="WMEM", tint=srgb(204, 208, 212), obj="SouthFront")), ("D_UN", R4(631.7, 637.2, -1846.2, -1842.2), 76.0, dict(style="PLAIN", deck="WMEM", tint=srgb(204, 208, 212), obj="SouthFront")),
    ("D_US", R4(628.5, 637.0, -1812.3, SV[94][1]), 76.0, dict(style="PLAIN", deck="WMEM", tint=srgb(204, 208, 212), obj="SouthFront")),
    ("P", [(658.1, -1893.5), (658.1, -1846.2), (658.3, SV[99][1]), SV[99]] + S_(*range(100, 107)) + [SV[107], (717.4, SV[109][1]), (717.5, -1892.1), (676.5, -1892.1), (676.5, -1893.5)], 76.9, dict(style="BLOCK", deck="WMEM", free=(101, 102, 103, 104), obj="SouthFront", col=[])),
    ("P_N", R4(676.5, 695.7, -1903.0, -1892.1), 77.3, dict(style="BLOCK", deck="TANR", obj="SouthFront")), ("P_NW", R4(660.2, 676.5, -1902.0, -1893.5), 83.3, dict(style="BLOCK", deck="WMEM", obj="SouthFront")), ("P_C", R4(680.0, 694.5, -1897.0, -1886.8), 80.1, dict(style="BLOCK", deck="WMEM", obj="SouthFront")),
    # --- the 2008 cancer centre: eleven storeys, curved glass front to the north, brick and glass elsewhere
    ("T", [(651.4, -1990.5), (651.4, -1980.6), (661.0, -1980.6), (661.0, -1970.6), (696.3, -1970.6), (696.3, -1926.7), (724.9, -1926.9), (724.9, -1998.9)] + S_(*range(46, 52)) + [(657.2, -1994.2)], 103.2,
     dict(style="TOWER", deck="WMEM", par=1.0, cope="PANEL", ccol=WHITEM, obj="Tower", col=[(651.4, 661.0, -1990.5, -1980.6), (661.0, 696.3, -1995.5, -1970.6), (696.3, 724.9, -2000.5, -1926.8)])),
    ("T_PH", R4(671.5, 697.5, -1993.5, -1975.5), 106.5, dict(style="PENT", par=0, deck="SEAM", tint=ZINC, obj="Tower")), ("T_P2", R4(697.5, 720.0, -1995.5, -1967.0), 106.4, dict(style="PENT", par=0, deck="WMEM", obj="Tower")), ("T_P3", R4(703.5, 716.5, -1993.0, -1969.0), 108.5, dict(style="PENT", par=0, deck="WMEM", obj="Tower")),
    ("T_P4", R4(700.5, 717.0, -1962.0, -1933.0), 106.3, dict(style="PENT", par=0, deck="SEAM", tint=ZINC, obj="Tower")), ("T_NO", R4(652.4, 661.0, -1980.6, -1970.6), 90.3, dict(style="TOWER", par=.9, cope="PANEL", ccol=WHITEM, deck="TANR", obj="Tower")),
    ("T_S1", R4(654.6, 679.3, -1970.6, -1967.0), 77.3, dict(style="TOWER", cope="PANEL", ccol=WHITEM, obj="Tower")), ("T_S2", R4(654.6, 679.3, -1967.0, OWN[MAIN_ID][1][2][1]), 58.9, dict(style="PLAIN", deck="CONC", par=0, obj="Tower")), ("T_GD", R4(679.3, 696.3, -1970.6, -1956.0), 77.6, dict(style="TOWER", cope="PANEL", ccol=WHITEM, deck="HEDGE", obj="Tower")),
    ("T_CO", R4(692.1, 696.3, -1956.0, -1926.7), 77.3, dict(style="TOWER", cope="PANEL", ccol=WHITEM, obj="Tower")), ("T_L1", R4(676.5, 687.1, -1924.2, -1919.8), 66.1, dict(style="LINK", cope="PANEL", ccol=WHITEM, obj="Tower")), ("T_L2", R4(687.1, 696.5, -1926.7, -1903.0), 69.2, dict(style="LINK", cope="PANEL", ccol=WHITEM, obj="Tower")),
    ("E_B", R4(724.9, 745.0, SV[42][1], -1927.3), 77.0, dict(style="BLOCK", cope="PANEL", ccol=WHITEM, obj="Tower")), ("LINK", R4(651.4, 663.7, SV[57][1], -1990.5), 70.9, dict(style="LINK", cope="PANEL", ccol=WHITEM, obj="Tower")),
    # --- the 1950 ward tower
    ("B_N", R4(695.7, 722.5, -1917.5, -1901.8), 77.3, dict(style="WARD", deck="TANR", obj="Ward1950")), ("B_A", R4(722.5, 731.3, -1917.6, -1901.8), 86.9, dict(style="PLAIN", obj="Ward1950")), ("B_B", R4(731.3, 738.1, -1913.0, -1901.8), 84.2, dict(style="WARD", obj="Ward1950")),
    ("B_C", R4(724.05, 738.4, -1901.8, -1851.5), 84.2, dict(style="WARD", obj="Ward1950")), ("B_SP", R4(724.05, 729.0, -1901.8, -1886.0), 87.8, dict(style="PLAIN", obj="Ward1950")), ("B_W", R4(720.8, 724.05, -1861.1, -1853.7), 84.2, dict(style="PLAIN", obj="Ward1950")), ("B_L", R4(717.4, 720.8, -1861.1, -1853.7), 65.7, dict(style="LINK", obj="Ward1950")),
    # --- pink precast parking structures; the north one carries the helipad
    ("G1", [(745.1, SV[40][1])] + [(745.2, -1912.9), (766.1, -1913.5), (766.1, -1914.3), SV[35], SV[36], SV[37], SV[38], SV[39]], 71.9, {**GA, "col": [(745.1, 781.8, -1966.7, -1913.4), (781.8, 825.0, -1936.8, -1914.3)]}),
    ("G2W", R4(766.0, 780.5, -1914.3, -1857.2), 72.0, GA), ("G2N", R4(780.5, 836.0, -1914.3, -1893.4), 72.0, GA), ("G2S", R4(780.5, 836.0, -1874.6, -1857.8), 72.0, GA), ("G2V", R4(780.5, 836.0, -1893.4, -1874.6), 69.6, GA), ("G2E", R4(836.0, 849.0, -1914.3, -1857.6), 72.0, GA),
    ("G3", [(849.0, -1913.4), (849.0, -1857.5), (895.1, SV[14][1]), (903.5, SV[17][1]), SV[21], SV[22], SV[23], SV[24], SV[25], SV[26], SV[27], SV[28], SV[29], SV[30], SV[31]], 75.0, {**GA, "col": [(849.0, 863.0, -1905.0, -1857.5), (863.0, 877.0, -1897.5, -1857.2), (877.0, 905.0, -1882.5, -1857.0), (905.0, 924.0, -1876.0, -1857.5)]}),
    ("OVAL", OVAL, 77.2, dict(style="PRECAST", deck="WMEM", par=.3, cope="SPAND", ccol=PINK, obj="Garages", col=[(905.5, 918.5, -1872.0, -1862.0)])), ("G_T1", R4(745.2, 749.2, -1918.0, -1912.9), 80.2, GT), ("S_1", R4(762.0, 768.5, -1897.2, -1893.6), 77.1, GT), ("S_2", R4(765.0, 769.6, -1864.2, -1857.2), 75.9, GT),
    ("S_3", R4(782.2, 786.8, -1858.2, -1853.0), 77.2, GT), ("S_4", R4(844.5, 849.2, -1914.0, -1904.5), 79.4, GT), ("S_5", R4(845.5, 851.0, -1863.0, -1857.5), 76.8, GT), ("S_6", R4(847.3, 855.4, -1857.6, -1852.1), 81.3, GT), ("S_7", R4(895.1, 903.5, -1858.5, -1854.2), 82.4, GT),
    # --- the two medical office buildings on Glisan
    ("W_1", R4(781.5, 841.6, -1827.6, -1803.2), 83.5, dict(style="OFFICE", **OF)), ("W_P", R4(794.5, 830.5, -1819.5, -1812.2), 87.4, dict(style="PENTB", par=0, **OF)), ("W_PN", R4(784.0, 794.5, -1827.6, -1812.2), 87.4, dict(style="PENTB", par=0, **OF)),
    ("W_3", R4(781.5, 805.8, -1803.2, -1787.8), 66.7, dict(style="OFFICE", **OF)), ("W_4", R4(816.8, 841.6, -1803.2, -1788.0), 66.7, dict(style="OFFICE", **OF)), ("W_5", R4(805.8, 816.8, -1803.2, -1787.9), 62.3, dict(style="PLAIN", par=0, **{**OF, "deck": "CONC"})),
    ("E_1", R4(849.5, 907.6, -1827.9, -1801.0), 83.3, dict(style="OFFICE", **OF)), ("E_P", R4(851.0, 905.0, -1820.5, -1809.5), 87.3, dict(style="PENTB", par=0, **OF)), ("E_PW", R4(851.0, 874.0, -1827.9, -1820.5), 87.3, dict(style="PENTB", par=0, **OF)), ("E_PE", R4(892.5, 905.0, -1827.9, -1820.5), 87.3, dict(style="PENTB", par=0, **OF)),
    ("E_3", R4(849.5, 907.6, -1801.0, -1795.4), 74.8, dict(style="OFFICE", **OF)), ("E_4", R4(849.5, 907.5, -1795.4, -1786.95), 66.6, dict(style="OFFICE", **OF)),
    ("K_1", R4(841.6, 849.5, -1817.4, -1809.7), 83.4, dict(style="LINK", **OF)), ("K_2", R4(841.6, 849.5, -1826.8, -1817.4), 66.6, dict(style="LINK", **OF)), ("K_3", R4(841.6, 849.5, -1809.7, -1794.0), 66.6, dict(style="LINK", **OF)), ("K_4", R4(841.6, 849.5, -1794.0, -1788.0), 62.2, dict(style="PLAIN", par=0, **{**OF, "deck": "CONC"})),
)]
BY = {m.name: m for m in MASSES}
FREE_START = {SV[k] for k in BY["P"].free}              # the colonnade front is modelled by hand


def over(x, z, me, lower=False):
    """Highest roof of the other blocks at a point; lower: only blocks that end below this one."""
    h = [(m.roof, m.par) for m in MASSES if m is not me and inside(x, z, m.pts) and (not lower or m.roof < me.roof - .04)]
    return max(h) if h else None


def spans(m):
    """Every exposed stretch of every wall: (wall, u0, u1, base or None for the ground, mitre at each end)."""
    out, n = [], len(m.pts)
    for i, (p, q) in enumerate(zip(m.pts, m.pts[1:] + m.pts[:1])):
        if p in FREE_START and m.name == "P": continue
        w = Wall(p, q); k = max(2, round(w.L / .2)); us = (np.arange(k) + .5) * w.L / k; b = []
        for u in us:
            o, j = over(*w.xz(u, .12), m), over(*w.xz(u, -.12), m, True); h = o[0] if o else None
            if j and (h is None or h < j[0]): h = j[0] + j[1]            # flush with the wall of a lower block: start on top of its parapet
            b.append("x" if h is not None and h >= m.roof - .06 else h)
        marks = sorted({0.0, w.L} | {float((V(c[0], 0, c[1]) - w.o) @ w.u) for o in MASSES for c in o.pts if abs((V(c[0], 0, c[1]) - w.o) @ w.n) < .8})
        cuts = [0] + [a for a in range(1, k) if b[a] != b[a - 1]] + [k]
        def at(a):
            if a in (0, k): return 0.0 if a == 0 else w.L
            u = a * w.L / k; c = min(marks, key=lambda t: abs(t - u)); return c if abs(c - u) < .35 and 0 <= c <= w.L else u
        for a, c in zip(cuts, cuts[1:]):
            if b[a] != "x" and at(c) - at(a) > .25: out.append([w, at(a), at(c), b[a], i, a == 0, c == k])
    turn = lambda i: float(np.cross(*[V(m.pts[(i + 1 + d) % n][0] - m.pts[(i + d) % n][0], 0, m.pts[(i + 1 + d) % n][1] - m.pts[(i + d) % n][1]) for d in (-1, 0)])[1])      # > 0 at a convex corner
    first, last = {s[4] for s in out if s[5]}, {s[4] for s in out if s[6]}; res = []
    for w, a, c, b, i, s0, s1 in out:
        e = []
        for hit, j, idx in ((s0, (i - 1) % n in last, i), (s1, (i + 1) % n in first, (i + 1) % n)):
            A, B = (V(*m.pts[(idx + d) % n]) for d in (-1, 0)); C = V(*m.pts[(idx + 1) % n]); p, q = (B - A) / np.linalg.norm(B - A), (C - B) / np.linalg.norm(C - B); t = math.tan(math.acos(float(np.clip(p @ q, -1, 1))) / 2)
            e.append((math.copysign(t, turn(idx)) if hit and j else 0.0))
        res.append((w, a, c, b, e[0], e[1]))
    return res


def strip(w, band, u0, u1, v0, v1, d=0.0, bay=None, off=None, col=WHITE):
    """One storey of baked facade: a whole number of bays stretched to the wall, starting at a random bay so no two storeys match."""
    _, _, bw, nb = FBANDS[band]; bay = bay or bw; n = max(1, round((u1 - u0) / bay)); k = RNG.randrange(nb) if off is None else off; y0, y1 = FROWS[band]
    a, b = 1 - (y1 - 1.5) / N, 1 - (y0 + 1.5) / N; emit("PV_FacadeWindow", w.r(u0, u1, v0, v1, d), [(k / nb, a), ((k + n) / nb, a), ((k + n) / nb, b), (k / nb, b)], col); return n


def stack(w, name, u0, u1, v0, v1, step, d=0.0, col=WHITE):
    n = max(1, round((v1 - v0) / step))
    for a, b in zip(np.linspace(v0, v1, n + 1), np.linspace(v0, v1, n + 1)[1:]): w.q(name, u0, u1, a, b, d, col)


def levels(lo, roof, h, slack=.3):
    """Storeys counted down from the roof as long as their floor clears the ground or the roof below."""
    out, v = [], roof
    while v - h >= lo - slack: out.append((v - h, v)); v -= h
    return out


def plinth(w, u0, u1, lift=.30, d=.05, col=CAST):
    """Concrete footing from the buried skirt to just above the ground line, so a slope never shows a gap."""
    n = max(1, round((u1 - u0) / 22)); us = np.linspace(u0, u1, n + 1)
    for a, b in zip(us, us[1:]):
        ya, yb = G(w, a) + lift, G(w, b) + lift
        T("PLINTH", [w.p(a, Y_SKIRT, d), w.p(b, Y_SKIRT, d), w.p(b, yb, d), w.p(a, ya, d)], mul(col, .72), w.n); T("PLINTH", [w.p(a, ya, d), w.p(b, yb, d), w.p(b, yb, 0), w.p(a, ya, 0)], mul(col, .8), UP, w.u)


def cap(m, w, u0, u1, e0, e1, th=.34, lip=.07):
    """Coping and the back of the parapet."""
    y, r = m.roof + m.par, m.roof; c = m.ccol; lo = y - (.55 if m.cope == "PANEL" else 1.05 if m.style == "GARAGE" else .20)
    w.q(m.cope, u0 - lip * e0, u1 + lip * e1, lo, y, lip, c); T(m.cope, [w.p(u0 - lip * e0, y, lip), w.p(u1 + lip * e1, y, lip), w.p(u1 - th * e1, y, -th), w.p(u0 + th * e0, y, -th)], c, UP, w.u)
    T(m.cope, [w.p(u1 - th * e1, r, -th), w.p(u0 + th * e0, r, -th), w.p(u0 + th * e0, y, -th), w.p(u1 - th * e1, y, -th)], mul(c, .8), -w.n)


def recessed(w, u0, u1, rows, lo, top, band, bay, depth, wall, col, end, pier=None, pw=.9, pd=.12, pcol=None):
    """Ribbon openings set back behind full-width spandrels: rows of (sill, head) from the top down, solid wall at both ends."""
    a, b = u0 + end, u1 - end
    if b - a < 1.5 or not rows: w.q(wall, u0, u1, lo, top, 0, col); return
    for p, q in ((u0, a), (b, u1)): w.q(wall, p, q, lo, top, 0, col)
    v = top
    for s, h in rows:
        w.q(wall, a, b, h, v, 0, col); strip(w, band, a, b, s, h, -depth, bay); v = s
        T("PAINT", [w.p(a, s, 0), w.p(b, s, 0), w.p(b, s, -depth), w.p(a, s, -depth)], mul(pcol or CAST, .8), UP, w.u); T("PAINT", [w.p(a, h, 0), w.p(b, h, 0), w.p(b, h, -depth), w.p(a, h, -depth)], mul(pcol or CAST, .45), -UP, w.u)
        for u, o in ((a, w.u), (b, -w.u)): T(wall, [w.p(u, s, 0), w.p(u, s, -depth), w.p(u, h, -depth), w.p(u, h, 0)], mul(col, .8), o)
    w.q(wall, a, b, lo, v, 0, col)
    if pier:
        n = max(1, round((b - a) / pier))
        for i in range(1, n): u = a + (b - a) * i / n; w.b(wall, u - pw / 2, u + pw / 2, rows[-1][0] - .2, rows[0][1] + .2, -depth, pd, pcol or col, top=False)


# ------------------------------------------------------------------------------------------------ facade styles
def dress(m, w, u0, u1, base, e0, e1):
    """Clad one exposed stretch of wall from its base to the top of the parapet."""
    roof, top, L, st = m.roof, m.roof + m.par, u1 - u0, m.style; ground = base is None; lo = Y_SKIRT if ground else base; see = gmax(w, u0, u1) + .15 if ground else base; tall = roof - see; BR = lambda a, b, c, d=0.0: w.q("BRICK", u0, u1, a, b, d, c) if b - a > .02 else None
    if ground and L > .8: plinth(w, u0, u1, col=PINK if st in ("GARAGE", "PRECAST") else CAST)
    if st in ("OLD", "CROSS", "STAIR"):
        lv = levels(see, roof - .25, 3.4); front = st == "CROSS" and w.n[0] < -.9 and ground
        if L < 3.2 or tall < 3.4 or front or (st == "STAIR" and w.n[0] < -.9): BR(lo, top, OLD)
        else:
            e = .55 if L > 4.6 else .3; a, b = u0 + e, u1 - e; BR(lo, lv[-1][0], OLD); BR(roof - .25, top, OLD)
            for v0, v1 in lv: n = strip(w, "OLD", a, b, v0, v1)
            for p, q in ((u0, a), (b, u1)): w.q("BRICK", p, q, lv[-1][0], roof - .25, 0, OLD)
            for i in range(n + 1): u = a + (b - a) * i / n; w.b("BRICK", max(u - .42, u0 + .02), min(u + .42, u1 - .02), max(lv[-1][0] - .3, lo), roof + .28, 0, .24, OLD)
        if st == "STAIR" and w.n[0] < -.9:              # the slim stair bays carry one tall window
            c = (u0 + u1) / 2; y = see + 2.0; S("STAIRWIN", w.r(c - 1.05, c + 1.05, y, roof - 1.3, .04)); [w.b("STONE", p, p + .24, y - .2, roof - 1.0, 0, .16, CAST) for p in (c - 1.3, c + 1.06)]; w.b("STONE", c - 1.3, c + 1.3, roof - 1.3, roof - .95, 0, .2, CAST, bottom=True)
    elif st == "WARD":
        lv = levels(see, roof - .15, 3.28)
        if L < 3 or not lv: BR(lo, top, ORANGE)
        else:
            BR(lo, lv[-1][0], ORANGE); BR(roof - .15, top, ORANGE)
            for v0, v1 in lv: strip(w, "WARD", u0, u1, v0, v1); w.b("STONE", u0, u1, v0 + .78, v0 + .90, 0, .09, CAST, ends=False, bottom=L > 20)
    elif st in ("BLOCK", "PLAIN", "WING"):
        c = {"West1941": OLD, "Offices": OFFICE}.get(m.obj, ORANGE)
        if st == "WING" and ground and L > 9: recessed(w, u0, u1, [(v, v + 1.6) for v in (67.3, 62.7) if v > see + .5], lo, top, "RIBBON", None, .45, "BRICK", c, 2.6, pcol=CAST); return cap(m, w, u0, u1, e0, e1)
        BR(lo, top, c)
        if st == "BLOCK" and tall > 6 and L > 5 and not (m.name == "P" and w.n[2] > .9):        # buff stripes under the parapet and two rows of windows, as on the 2009 photographs
            for v in (roof - .5, roof - 2.0, roof - 6.6): w.b("BRICK", u0, u1, v, v + .45, 0, .03, BUFF, ends=False)
            if L > 12:
                for v in (roof - 5.9, roof - 10.9):
                    if v > see + .6: a, b = u0 + 2.1, u1 - 2.1; strip(w, "WARD", a, b, v, v + 3.28, .03)
    elif st == "TOWER": tower(m, w, u0, u1, lo, see, roof, top, ground)
    elif st == "LINK":
        lv = levels(see, roof, max(3.3, min(4.1, tall / max(1, round(tall / 3.6)))), 1.2); w.q("PANEL", u0, u1, lo, lv[-1][0] if lv else top, 0, GREYM)
        for v0, v1 in lv: strip(w, "GLASS", u0, u1, v0, v1, 0, 4.8); w.b("PANEL", u0, u1, v1 - .22, v1 + .1, 0, .14, WHITEM, ends=False, bottom=True)
        if lv: w.q("PANEL", u0, u1, roof, top, 0, WHITEM)
    elif st == "GARAGE":
        rows = [(v1 - 1.0 - 1.75, v1 - 1.0) for _, v1 in levels(see, roof + .55, 3.05, -.9)]; recessed(w, u0, u1, rows, lo, roof + .02, "PARK", 9.0, 1.0, "SPAND", PINK, 1.15 if L > 8 else .5, 9.0, .7, .10, mul(PINK, .93))
    elif st == "PRECAST": stack(w, "PRECAST", u0, u1, lo, top, 6.0, 0, PINK)
    elif st == "PENT": stack(w, "PANEL" if roof > 107 else "LOUVER", u0, u1, lo, top, 3.6, 0, WHITEM if roof > 107 else GREYM)
    elif st == "PENTB": w.q("LOUVER", u0, u1, lo, top, 0, srgb(178, 158, 134))
    elif st == "OFFICE":
        rows = [(v0 + 1.05, v0 + 2.75) for v0, _ in levels(see, roof - .1, 3.92, .2)]; recessed(w, u0, u1, rows, lo, top, "RIBBON", 1.5, .42, "BRICK", OFFICE, 1.15, 12.0, .95, .10)
    if m.par: cap(m, w, u0, u1, e0, e1)


def tower(m, w, u0, u1, lo, see, roof, top, ground):
    """Curved blue-green glass to the north, brick piers and glass slots on the other faces, white metal edges."""
    L = u1 - u0; h = 4.15; lv = levels(see, roof, h, 0); glassy = w.n[2] < -.35 and m.name == "T"; big = m.name in ("T", "T_NO")
    if L < 2.5: stack(w, "PANEL", u0, u1, lo, top, 8.3, 0, WHITEM); return
    if ground and lv: lv = lv[:-1] if lv[-1][0] < see + 2.2 and len(lv) > 3 else lv
    low = lv[-1][0] if lv else roof; w.q("BRICK", u0, u1, lo, low, 0, TOWER); w.q("PANEL", u0, u1, roof, top, 0, WHITEM)
    for i, (v0, v1) in enumerate(lv):
        strip(w, "GLASS" if glassy or m.name in ("T_S1", "T_CO", "T_GD") else "MIX", u0, u1, v0, v1, 0, None)
        if glassy: d = .85 if w.p(L / 2, 0)[0] < 696 else .22; w.b("PANEL", u0, u1, v0 - .06, v0 + .08, 0, d, WHITEM, ends=False, bottom=True)
        elif i % 2 == 0: w.b("PANEL", u0, u1, v0 - .10, v0 + .10, 0, .10, WHITEM, ends=False, top=False)
    if big and not glassy and L > 8:                    # brick piers run the full height between the glass slots
        n = max(2, round(L / 7.2))
        for i in range(n + 1): u = u0 + L * i / n; w.b("BRICK", max(u - .6, u0), min(u + .6, u1), low, roof - .1, 0, .22, TOWER, top=False)


def ears(P):
    """Ear clipping; plan polygons are few and small."""
    P = list(P); out = []; cr = lambda a, b, c: (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
    while len(P) > 3:
        for i in range(len(P)):
            a, b, c = P[i - 1], P[i], P[(i + 1) % len(P)]
            if cr(a, b, c) < -1e-6 and not any(q not in (a, b, c) and cr(a, b, q) <= 1e-9 and cr(b, c, q) <= 1e-9 and cr(c, a, q) <= 1e-9 for q in P): out.append((a, b, c)); P.pop(i); break
        else: raise ValueError("roof polygon cannot be triangulated")
    return out + [tuple(P)]


def roof_of(m):
    y = m.roof
    if m.hip:
        P = m.pts; c = (sum(p[0] for p in P) / 4, y + m.hip, sum(p[1] for p in P) / 4); k = lambda p: (c[0] + (p[0] - c[0]) * 1.09, y, c[2] + (p[1] - c[2]) * 1.09)
        for p, q in zip(P, P[1:] + P[:1]): w = Wall(p, q); T(m.deck, [k(p), k(q), c], m.tint, w.n + UP, w.u); T("METAL", [(p[0], y, p[1]), (q[0], y, q[1]), k(q), k(p)], mul(m.tint, .5), -UP, w.u)
        return
    for t in ([m.pts] if m.rect else ears(m.pts)): T(m.deck, [(p[0], y, p[1]) for p in t], m.tint, UP)


def build_masses():
    for m in MASSES:
        part(m.obj)
        for s in spans(m): dress(m, *s)
        roof_of(m)
        for a, b, c, d in ([(m.pts[0][0], m.pts[2][0], m.pts[2][1], m.pts[0][1])] if m.rect else m.col): mark("BOX", ((a + b) / 2, (Y_SKIRT + m.roof - .3) / 2, (c + d) / 2), scale=(b - a, m.roof - .3 - Y_SKIRT, d - c)); mark("FLOOR", ((a + b) / 2, m.roof - .15, (c + d) / 2), scale=(b - a, .30, d - c))


# ------------------------------------------------------------------------------------------------ the Glisan front: colonnade, emergency entrance, sign wall
Y_SOF, Z_BACK, XW, XE = 65.0, -1856.0, SV[101][0], SV[105][0]     # colonnade soffit, its back wall, its two brick flanks
FRONT = [SV[k] for k in range(101, 106)]
zfront = lambda x: float(np.interp(x, [p[0] for p in FRONT], [p[1] for p in FRONT]))
COLS = [(x, zfront(x) - 1.05) for x in (674.7, 680.3, 685.9, 691.5, 697.1, 702.5)]
CANOPY = (667.0, 670.9, SV[100][1], -1834.0)            # covered walk to the emergency entrance, off the ortho and the lidar
BACK = Wall((XW, Z_BACK), (XE, Z_BACK))
Y_FF = gmax(BACK, 0, BACK.L) + .08
DRIVE = [(XW, XE, Z_BACK, -1843.0), (665.6, 738.0, -1843.0, -1828.0)]     # paving: under the building, and the loop in front of it
drive_y = lambda x, z: dem(x, z) + .07


def window(w, c, v0, v1, W, holes, pic, depth=.45):
    h = (c - W / 2, c + W / 2, v0, v1); holes.append(h); w.reveal("BRICK", h, depth, BUFF, sill=False); S(pic, w.r(*h, -depth)); w.b("STONE", h[0] - .06, h[1] + .06, v0 - .14, v0, -depth, .07, srgb(224, 190, 178), ends=False, bottom=True)


def glazed_room(w, u0, u1, y0, y1, depth, pics, n, d=-.25, doors=()):
    """Storefront with a lit room behind it: the one place on this front where you can look inside."""
    w.reveal("PANEL", (u0, u1, y0, y1), -d, STEEL, sill=False); glass(w.r(u0, u1, y0, y1, d), w.n); k = len(pics)
    for i, p in enumerate(pics): a, b = u0 + (u1 - u0) * i / k, u0 + (u1 - u0) * (i + 1) / k; S(p, w.r(a, b, y0, y1, -depth))
    T("CONC", [w.p(u0, y0, .0), w.p(u1, y0, .0), w.p(u1, y0, -depth), w.p(u0, y0, -depth)], srgb(232, 226, 214), UP, w.u); T("PANEL", [w.p(u0, y1, d), w.p(u1, y1, d), w.p(u1, y1, -depth), w.p(u0, y1, -depth)], WHITEM, -UP, w.u)
    for u, o in ((u0, w.u), (u1, -w.u)): T("PANEL", [w.p(u, y0, d), w.p(u, y0, -depth), w.p(u, y1, -depth), w.p(u, y1, d)], srgb(226, 222, 210), o)
    for i in range(n + 1): u = u0 + (u1 - u0) * i / n; w.b("METAL", max(u - .05, u0), min(u + .05, u1), y0, y1, d - .03, d + .07, BLACK, top=False)
    w.b("METAL", u0, u1, y0 + 2.35, y0 + 2.45, d - .03, d + .06, BLACK, ends=False, bottom=True)
    for i in range(max(2, n // 2)): a = u0 + (u1 - u0) * (i + .5) / max(2, n // 2); E("white", [w.p(a - .6, y1 - .04, -depth * .5), w.p(a + .6, y1 - .04, -depth * .5), w.p(a + .6, y1 - .04, -depth * .5 - .6), w.p(a - .6, y1 - .04, -depth * .5 - .6)], -UP)


def colonnade():
    part("SouthFront"); m = BY["P"]; top = m.roof + m.par
    for i, (p, q) in enumerate(zip(FRONT, FRONT[1:])):
        w = Wall(p, q); holes = []; L = w.L; cs = {0: (L / 2,), 1: (2.1, 6.2), 2: (1.9, 5.3, 8.7), 3: (1.75, 5.0, 8.25)}[i]; W = 1.9 if i == 0 else 2.4
        for c in cs:
            window(w, c, 66.9, 68.65, W, holes, f"PWIN{RNG.randrange(4)}")
            if i != 2: window(w, c, 72.0, 74.1, W, holes, f"PWIN{RNG.randrange(4)}")
        if i == 2:                                      # upper floor: a recessed terrace with a bowed glass bay
            a, b, y0, y1, D = .5, L - .5, 71.4, 76.1, 3.2; holes.append((a, b, y0, y1)); w.reveal("BRICK", (a, b, y0, y1), D, BUFF); w.q("PANEL", a, b, y0, y1, -D, srgb(206, 196, 188)); c = L / 2; n = 6; P = [w.p(c - 2.5 * math.cos(math.pi * k / n), 0, -D + .05 + 2.5 * math.sin(math.pi * k / n)) for k in range(n + 1)]
            for A, B in zip(P, P[1:]): f = Wall((A[0], A[2]), (B[0], B[2])); strip(f, "GLASS", 0, f.L, y0, y1 - .35, 0, f.L); f.q("PANEL", 0, f.L, y1 - .35, y1, .03, WHITEM)
            for y in (.45, .9, 1.05): w.b("METAL", a, b, y0 + y, y0 + y + .05, -.12, -.06, WHITEM, ends=False, bottom=True)
            for k in range(7): u = a + (b - a) * k / 6; w.b("METAL", u - .03, u + .03, y0, y0 + 1.05, -.12, -.06, WHITEM, top=False)
        w.skin("BRICK", 0, L, Y_SOF, top, holes, col=BUFF)
        for v0, v1 in ((65.95, 66.55), (69.6, 70.9), (74.75, 75.6)):
            if i != 2 or v1 < 71.4: w.q("BRICK", 0, L, v0, v1, .02, TERRA)
        cap(m, w, 0, L, 0, 0)
    # --- soffit with downlights, the brick back wall, the flanks
    ring = [(p[0], Y_SOF, p[1]) for p in FRONT] + [(XE, Y_SOF, Z_BACK), (XW, Y_SOF, Z_BACK)]; T("PANEL", ring, srgb(236, 220, 200), -UP, (1, 0, 0))
    for x in (677.5, 683.1, 688.7, 694.3, 699.8):
        for z in (-1853.6, -1849.6): E("warm", [(x - .5, Y_SOF - .03, z - .5), (x + .5, Y_SOF - .03, z - .5), (x + .5, Y_SOF - .03, z + .5), (x - .5, Y_SOF - .03, z + .5)], -UP)
    for a, b in (((XW, FRONT[0][1]), (XW, Z_BACK)), ((XE, Z_BACK), (XE, FRONT[-1][1]))): f = Wall(a, b); f.q("BRICK", 0, f.L, Y_SKIRT, Y_SOF, 0, ORANGE); f.b("STONE", 0, f.L, Y_FF - 1.2, Y_FF + .5, 0, .10, CAST, ends=False)
    w = BACK; amb, lob = (1.9, 6.7, Y_FF, Y_FF + 3.0), (10.6, 27.4, Y_FF, Y_FF + 3.3); w.skin("BRICK", 0, w.L, Y_SKIRT, Y_SOF, [amb, lob], col=ORANGE)
    glazed_room(w, *amb, 6.5, ["CORR"], 4); glazed_room(w, *lob, 6.0, ["RECEPT", "RECEPT"], 8); strip(w, "RIBBON", 1.2, 30.4, 62.5, 64.2, .02, 1.5); w.b("STONE", 0, w.L, 62.05, 62.3, 0, .18, CAST, ends=False, bottom=True)
    w.b("PANEL", 1.6, 7.0, Y_FF + 3.12, Y_FF + 3.92, 0, .30, BLACK, bottom=True); S("EMERG", w.r(1.75, 6.85, Y_FF + 3.16, Y_FF + 3.88, .31))
    for x, z in COLS:                                   # chequered brick drums on rose stone bases
        y = drive_y(x, z); tube("STONE", (x, y - .5, z), (x, y + 1.15, z), .95, .95, 12, srgb(222, 190, 178)); tube("STONE", (x, y + 1.15, z), (x, y + 1.32, z), .95, .74, 12, srgb(222, 190, 178)); tube("CHECK", (x, y + 1.3, z), (x, Y_SOF - .35, z), .74, .74, 12); tube("PANEL", (x, Y_SOF - .35, z), (x, Y_SOF, z), .42, .42, 8, GREYM); mark("POLE", (x, y, z), scale=(1.3, Y_SOF - y, 1.3))
    # --- lettering on the sign wall, and the red boxes that lead an ambulance in
    part("Signage"); f = Wall(SV[105], SV[106]); S("LOGO", f.r(.55, 7.15, 72.0, 74.2, .09)); S("CHILES", f.r(1.95, 6.0, 69.3, 70.2, .05)); f = Wall(FRONT[1], FRONT[2])
    if BRIEF_ADDITIONS: f.b("PANEL", .15, 8.3, Y_SOF + .02, Y_SOF + .96, .02, .24, BLACK, bottom=True); S("AMBO", f.r(.25, 8.2, Y_SOF + .05, Y_SOF + .93, .25)); q = lambda x, z: (x, drive_y(x, z) + .05, z); S("PAVE", [q(680.9, -1838.4), q(685.9, -1838.4), q(685.9, -1839.5), q(680.9, -1839.5)])


def emergency_canopy():
    part("SouthFront"); x0, x1, z0, z1 = CANOPY; y0, y1 = 60.80, 61.40; c = ((x0 + x1) / 2, (z0 + z1) / 2); w = Wall((x0, z1), (x1, z1)); e = Wall((x1, z1), (x1, z0))
    box("PANEL", (c[0], (y0 + y1) / 2, c[1]), (x1 - x0, y1 - y0, z1 - z0), STEEL, skip=""); mark("BOX", (c[0], (y0 + y1) / 2, c[1]), scale=(x1 - x0, y1 - y0, z1 - z0))
    for z in np.linspace(z0 + 1.2, z1 - 1.2, 4): E("white", [(c[0] - .5, y0 - .02, z - .3), (c[0] + .5, y0 - .02, z - .3), (c[0] + .5, y0 - .02, z + .3), (c[0] - .5, y0 - .02, z + .3)], -UP)
    for z in (z1 - .35, (z0 + z1) / 2):
        for x in (x0 + .25, x1 - .25): y = drive_y(x, z); tube("METAL", (x, y - .3, z), (x, y0, z), .11, .11, 8, BLACK); mark("POLE", (x, y, z), scale=(.24, y0 - y, .24))
    f = Wall(SV[100], SV[101]); u = c[0] - SV[100][0]; y = gmax(f, 0, f.L) + .06; S("DOORS", f.r(u - 1.5, u + 1.5, y, y + 2.75, .03)); [f.b("PANEL", a, a + .16, y, y + 2.9, 0, .16, BLACK) for a in (u - 1.66, u + 1.5)]; f.b("PANEL", u - 1.5, u + 1.5, y + 2.75, y + 2.9, 0, .16, BLACK, ends=False, bottom=True)
    part("Signage"); S("EMERG", w.r(.06, w.L - .06, y0 + .03, y0 + .56, .02)); e.b("PANEL", 1.3, 7.3, y1 - .05, y1 + .87, -.15, .08, BLACK, bottom=True); b = Wall(e.xz(7.3, -.15), e.xz(1.3, -.15)); b.q("PANEL", 0, 6.0, y1 - .05, y1 + .87, 0, BLACK); S("EMERG", e.r(1.4, 7.2, y1 + .01, y1 + .82, .09))
    part("SouthFront")
    for x, z in ((671.6, -1842.6), (671.6, -1840.4), (671.6, -1838.2), (671.6, -1836.0), (676.9, -1854.9), (679.0, -1854.9), (681.6, -1854.9)): y = drive_y(x, z); tube("PAINT", (x, y - .2, z), (x, y + 1.0, z), .10, .10, 8, YELLOW, cap=True); mark("BOLLARD", (x, y, z), scale=(.2, 1.0, .2))


def drape(name, x0, x1, z0, z1, cell=7.0, lift=.07, skirts=True):
    """Paving on the DEM: cell edges follow the DEM grid lines, so the paving never dives under the terrain."""
    gx, gz = (_rt["xmax"] - _rt["xmin"]) / (_rt["nx"] - 1), (_rt["ymax"] - _rt["ymin"]) / (_rt["ny"] - 1)
    def cut(a, b, o, g):
        k = sorted({a, b} | {o + g * i for i in range(math.ceil((a - o) / g), math.floor((b - o) / g) + 1) if a + .4 < o + g * i < b - .4}); return [t for p, q in zip(k, k[1:]) for t in np.linspace(p, q, max(1, math.ceil((q - p) / cell)) + 1)[:-1]] + [b]
    xs, zs = cut(x0, x1, _rt["xmin"], gx), cut(z0, z1, -_rt["ymax"], gz); P = lambda x, z, k=0: (x, dem(x, z) + lift - k, z)
    for a, b in zip(xs, xs[1:]):
        for c, d in zip(zs, zs[1:]):
            T(name, [P(a, d), P(b, d), P(b, c), P(a, c)], WHITE, UP); m = V(*P((a + b) / 2, (c + d) / 2)); ex = V(*P(b, (c + d) / 2)) - V(*P(a, (c + d) / 2)); ez = V(*P((a + b) / 2, d)) - V(*P((a + b) / 2, c)); n = unit(np.cross(ez, ex)); ux = unit(ex); R = np.c_[ux, n, np.cross(ux, n)]; mark("FLOOR", m - n * .15, R, (np.linalg.norm(ex) + .02, .30, np.linalg.norm(ez) + .02))
    if skirts:
        for a, b in zip(xs, xs[1:]): T("CONC", [P(a, z1), P(b, z1), P(b, z1, .45), P(a, z1, .45)], WHITE, (0, 0, 1))
        for c, d in zip(zs, zs[1:]): T("CONC", [P(x1, c), P(x1, d), P(x1, d, .45), P(x1, c, .45)], WHITE, (1, 0, 0))


def lamp(x, z, y, h=5.2):
    """Twin mushroom lamp of the 2009 photographs."""
    tube("METAL", (x, y - .1, z), (x, y + h, z), .09, .06, 6, BLACK); box("METAL", (x, y + h - .1, z), (1.5, .07, .07), BLACK)
    for s in (-.75, .75): tube("METAL", (x + s, y + h - .02, z), (x + s, y + h + .22, z), .34, .10, 8, BLACK, cap=True); tube("", (x + s, y + h - .16, z), (x + s, y + h - .02, z), .24, .33, 8, sw="warm"); E("warm", [(x + s + .24 * math.cos(a), y + h - .16, z + .24 * math.sin(a)) for a in np.arange(8) * math.pi / 4], -UP)


FLAGS = ((718.2, -1831.4, "FLAG_US"), (722.8, -1831.6, "FLAG_OR"))
ISLAND = (689.7, -1833.0, 3.6)


def site():
    part("Site"); drape("ASPH", *DRIVE[0], skirts=False); drape("ASPH", *DRIVE[1])
    x, z, r = ISLAND; y = dem(x, z); tube("CONC", (x, y - .3, z), (x, y + .32, z), r, r, 16, WHITE); T("HEDGE", [(x + r * math.cos(a), y + .32, z - r * math.sin(a)) for a in np.arange(16) * math.pi / 8], WHITE, UP); mark("PROP", (x, y + .1, z), scale=(r * 1.7, .6, r * 1.7))
    for i in range(5): a = i * 1.257; s = V(x + 1.9 * math.cos(a), y + .3, z + 1.9 * math.sin(a)); tube("HEDGE", s, s + UP * .7, .75, .62, 7, WHITE); tube("HEDGE", s + UP * .7, s + UP * 1.05, .62, .15, 7, WHITE, cap=True)
    for x, z in ((698.0, -1829.0), (710.0, -1829.0), (731.5, -1829.0), (731.5, -1841.8)): y = drive_y(x, z); lamp(x, z, y); mark("POLE", (x, y, z), scale=(.25, 5.2, .25))
    for x, z, k in FLAGS:
        y = drive_y(x, z); tube("CONC", (x, y - .2, z), (x, y + .25, z), .45, .40, 8, WHITE, cap=True); tube("METAL", (x, y + .2, z), (x, y + 12.0, z), .085, .04, 6, GREYM); tube("METAL", (x, y + 12.0, z), (x, y + 12.16, z), .10, .02, 6, srgb(206, 168, 70), cap=True); mark("POLE", (x, y, z), scale=(.3, 12.0, .3)); part("Signage"); n = 4
        Q = [(x + .07 + 2.4 * i / n, .15 * math.sin(i * 1.5), -.12 * (i / n) ** 1.5) for i in range(n + 1)]
        for i in range(n):
            (a, da, sa), (b, db, sb) = Q[i], Q[i + 1]; t = y + 11.8; q = [(a, t - 1.37 + sa, z + da), (b, t - 1.37 + sb, z + db), (b, t + sb, z + db), (a, t + sa, z + da)]; S(k, q, sub=(i / n, 0, (i + 1) / n, 1)); S(k, [q[1], q[0], q[3], q[2]], mul(WHITE, .85), sub=((i + 1) / n, 0, i / n, 1))
        part("Site")
    # --- low curved blue wall where NE 49th Ave meets the forecourt
    c, R, n = (747.3, -1838.2), 7.2, 5; A = [.30 + (1.48 - .30) * i / n for i in range(n + 1)]; P = [(c[0] - R * math.cos(t), c[1] - R * math.sin(t)) for t in A]; y0 = max(dem(*p) for p in P) + .25; y1 = y0 + 1.75
    for i, (p, q) in enumerate(zip(P, P[1:])):
        w = Wall(p, q); b = Wall(w.xz(w.L, -.35), w.xz(0, -.35)); w.b("PANEL", 0, w.L, y0 - 1.2, y1, -.35, 0, PROVBLUE, ends=i in (0, n - 1)); b.q("PANEL", 0, b.L, y0 - 1.2, y1, 0, PROVBLUE); S("MONU", w.r(0, w.L, y0, y1 - .08, .015), sub=(i / n, 0, (i + 1) / n, 1)); solid(w, 0, w.L, y0 - 1.2, y1, -.35, 0, "PROP")


# ------------------------------------------------------------------------------------------------ helipad, garage roofs, rooftop plant
PAD_C, PAD_R, PAD_Y = (806.5, -1929.9), 15.9, BY["G1"].roof     # centre off the ortho, corrected for the lean of the roof
PAD_TURN = math.radians(28)


def helipad():
    part("Garages"); x, z = PAD_C; y = PAD_Y; n = 24; P = [(math.cos(2 * math.pi * i / n), math.sin(2 * math.pi * i / n)) for i in range(n)]; c, s = math.cos(PAD_TURN), math.sin(PAD_TURN); rx, ry, rw, _ = SREG["PAD"]
    emit("PV_Signage", [(x + PAD_R * (a * c - b * s), y + .035, z - PAD_R * (a * s + b * c)) for a, b in P], [((rx + rw / 2 + a * (rw / 2 - 2)) / N, 1 - (ry + rw / 2 - b * (rw / 2 - 2)) / N) for a, b in P], WHITE)
    for i in range(16):                                 # perimeter lights
        a = 2 * math.pi * (i + .5) / 16; p = (x + 13.0 * math.cos(a), y, z + 13.0 * math.sin(a)); sw = "amber" if BRIEF_ADDITIONS and i % 2 else "green"; tube("METAL", p, (p[0], y + .10, p[2]), .17, .17, 6, BLACK); tube("", (p[0], y + .10, p[2]), (p[0], y + .26, p[2]), .14, .08, 6, sw=sw, cap=True)
    # --- safety net on outriggers along both outer edges
    for w, a, b in ((Wall(SV[36], SV[37]), .6, 45.0), (Wall(SV[35], SV[36]), .6, 22.0)):
        for u in np.arange(a, b + .1, (b - a) / max(1, round((b - a) / 5.5))): tube("METAL", w.p(u, y + .55, .05), w.p(u, y + 1.1, 1.75), .05, .05, 4, GALV)
        for o in (1, -1): T("METAL", [w.p(a, y + .53, .1), w.p(b, y + .53, .1), w.p(b, y + 1.08, 1.7), w.p(a, y + 1.08, 1.7)], mul(ZINC, .7), UP * o, w.u)
    fx = 788.4; zs = np.linspace(-1963.5, -1914.9, 13)   # fence between the pad and the parking deck
    for q in zs: tube("METAL", (fx, y, q), (fx, y + 1.25, q), .035, .035, 4, ZINC)
    for h in (.45, .85, 1.25): box("METAL", (fx, y + h, (zs[0] + zs[-1]) / 2), (.05, .05, zs[-1] - zs[0]), ZINC)
    mark("PROP", (fx, y + .62, (zs[0] + zs[-1]) / 2), scale=(.1, 1.25, zs[-1] - zs[0]))
    x, z = 790.2, -1957.5; tube("METAL", (x, y, z), (x, y + 5.2, z), .07, .05, 6, WHITEM); tube("", (x, y + 5.2, z), (x, y + 5.4, z), .10, .04, 6, sw="red", cap=True)
    for i, c in enumerate((srgb(226, 92, 30), WHITEM, srgb(226, 92, 30))): a = V(x + .1 + .75 * i, y + 4.9 - .09 * i, z + .2 * i); tube("PAINT", a, a + V(.75, -.09, .2), .32 - .06 * i, .26 - .06 * i, 7, c)


def garage_roofs():
    part("Garages"); y = 71.92
    for x0, x1, z0, z1, h in ((751, 781, -1969.3, -1963.9, 71.92), (753, 779, -1951.5, -1946.1, 71.92), (790, 843, -1912.9, -1907.5, 72.02), (771, 843, -1864.0, -1858.6, 72.02), (783, 834, -1892.7, -1887.3, 69.62), (783, 834, -1881.0, -1875.6, 69.62), (852, 893, -1863.4, -1858.0, 75.02)): T("STALL", [(x0, h, z1), (x1, h, z1), (x1, h, z0), (x0, h, z0)], WHITE, UP)
    for x, z, h in ((757, -1941, 71.9), (776, -1941, 71.9), (792, -1899, 72.0), (815, -1899, 72.0), (792, -1868, 72.0), (815, -1868, 72.0), (842, -1884, 72.0), (863, -1888, 75.0), (868, -1870, 75.0), (888, -1872, 75.0)):
        tube("METAL", (x, h, z), (x, h + 6.0, z), .10, .07, 5, STEEL); box("METAL", (x, h + 6.05, z), (1.3, .14, .42), BLACK); E("white", [(x - .55, h + 5.97, z - .16), (x + .55, h + 5.97, z - .16), (x + .55, h + 5.97, z + .16), (x - .55, h + 5.97, z + .16)], -UP); mark("POLE", (x, h, z), scale=(.24, 6.0, .24))
    # --- cooling towers in their screen
    x0, x1, z0, z1 = 749.6, 768.6, -1929.3, -1914.0
    for c, s in ((((x0 + x1) / 2, z0), (x1 - x0, .25)), (((x0 + x1) / 2, z1), (x1 - x0, .25)), ((x0, (z0 + z1) / 2), (.25, z1 - z0)), ((x1, (z0 + z1) / 2), (.25, z1 - z0))): box("LOUVER", (c[0], 73.85, c[1]), (s[0], 3.9, s[1]), GALV)
    mark("BOX", ((x0 + x1) / 2, 73.85, (z0 + z1) / 2), scale=(x1 - x0, 3.9, z1 - z0))
    for x in (752.6, 757.0, 762.6, 766.0):
        box("LOUVER", (x, 75.2, -1922.5), (3.3, 6.6, 8.6), GALV)
        for z in (-1924.7, -1920.3): tube("METAL", (x, 78.5, z), (x, 79.4, z), 1.5, 1.35, 10, GALV); T("METAL", [(x + 1.35 * math.cos(a), 79.3, z + 1.35 * math.sin(a)) for a in np.arange(8) * math.pi / 4], BLACK, UP)


def rooftops():
    part("SouthFront"); x0, x1, z0, z1, y = 680.5, 694.0, -1885.5, -1871.5, 76.9; c = V((x0 + x1) / 2, 82.3, (z0 + z1) / 2)     # glass pyramid over the lobby
    for p, q in zip(R4(x0, x1, z0, z1), R4(x0, x1, z0, z1)[1:] + R4(x0, x1, z0, z1)[:1]):
        w = Wall(p, q); w.b("PANEL", 0, w.L, y, y + 1.0, -.2, 0, STEEL, ends=False); a, b = 1 - (FROWS["GLASS"][1] - 2) / N, 1 - (FROWS["GLASS"][0] + 2) / N; h = lambda t: w.p(w.L * t, y + 1.0, 0) + (c - w.p(w.L * t, y + 1.0, 0)) * .5
        emit("PV_FacadeWindow", [w.p(0, y + 1, 0), w.p(w.L, y + 1, 0), h(1), h(0)], [(0, a), (.5, a), (.375, b), (.125, b)], WHITE); emit("PV_FacadeWindow", [h(0), h(1), c], [(.625, a), (.875, a), (.75, b)], WHITE)
    mark("BOX", (c[0], 79.0, c[2]), scale=(10.0, 4.2, 10.0))
    for o, name, x, yy, z, sx, sy, sz, col in (("Ward1950", "PANEL", 733.0, 84.2, -1864.5, 8.0, 2.2, 1.6, RUST), ("Ward1950", "PANEL", 733.0, 84.2, -1858.8, 8.0, 2.2, 1.6, RUST), ("Ward1950", "METAL", 729.6, 84.2, -1872.0, 1.5, 1.4, 12.0, GALV), ("Ward1950", "PANEL", 734.2, 84.2, -1893.0, 3.4, 2.6, 9.0, RUST), ("Ward1950", "PANEL", 712.0, 77.3, -1909.5, 11.0, 2.3, 5.6, RUST),
                                               ("West1941", "PANEL", 631.6, 75.6, -1948.5, 3.6, 2.9, 11.0, RUST), ("West1941", "METAL", 634.6, 75.6, -1946.0, 1.3, 1.6, 9.0, GALV), ("West1941", "METAL", 642.5, 75.6, -1976.5, 4.2, 1.5, 1.6, GALV), ("West1941", "METAL", 646.5, 75.6, -1973.0, 4.2, 1.5, 1.6, GALV), ("West1941", "METAL", 647.0, 75.6, -1920.0, 2.0, 1.2, 2.0, GALV), ("West1941", "METAL", 632.5, 79.6, -1916.5, 1.5, 1.9, 2.6, GALV),
                                               ("SouthFront", "PANEL", 707.0, 76.9, -1861.0, 2.4, 1.1, 2.4, WHITEM), ("SouthFront", "PANEL", 705.5, 76.9, -1878.0, 3.4, 1.3, 2.0, WHITEM), ("SouthFront", "METAL", 637.0, 76.0, -1830.0, 1.2, 1.0, 1.2, GALV), ("SouthFront", "METAL", 625.0, 76.0, -1822.0, 1.2, 1.0, 1.2, GALV), ("SouthFront", "METAL", 604.0, 71.4, -1821.0, 1.6, 1.0, 1.6, GALV),
                                               ("Tower", "METAL", 701.0, 103.2, -1928.8, 1.6, 1.2, 1.2, GALV), ("Tower", "METAL", 666.5, 103.2, -1984.0, 2.2, 1.1, 1.4, GALV), ("Tower", "METAL", 708.5, 106.4, -1995.0, 2.6, 1.3, .9, GALV), ("Offices", "METAL", 866.0, 83.3, -1805.5, 2.0, 1.1, 2.0, GALV), ("Offices", "LOUVER", 796.0, 83.5, -1806.5, 3.0, 1.6, 2.2, GALV), ("Offices", "LOUVER", 824.0, 83.5, -1806.5, 3.0, 1.6, 2.2, GALV), ("Offices", "METAL", 881.0, 87.3, -1815.0, 2.2, 1.5, 2.2, GALV)):
        part(o); box(name, (x, yy + sy / 2, z), (sx, sy, sz), col)
    part("West1941")
    for x, z in ((623.0, -1914.6), (627.6, -1927.0), (629.9, -1927.0), (625.4, -1914.6)): tube("METAL", (x, 79.6, z), (x, 80.9, z), .42, .42, 8, GALV); tube("METAL", (x, 80.9, z), (x, 81.4, z), .72, .5, 8, GALV, cap=True)
    part("Tower"); x, y, z = 710.0, 108.5, -1981.0; tube("METAL", (x, y, z), (x, y + 4.5, z), .07, .04, 5, WHITEM); tube("", (x, y + 4.5, z), (x, y + 4.8, z), .16, .12, 6, sw="red", cap=True)
    part("Signage"); w = Wall((745.0, SV[42][1]), (724.9, SV[42][1])); S("FRANZ", w.r(3.0, 17.0, 73.1, 74.26, .07))


# ------------------------------------------------------------------------------------------------ bridges and entrance canopies
def bridge(a, b, wd, ya, yb, h=3.1, col=WHITEM, obj="Garages", posts=()):
    """Glass-walled footbridge from a to b (x, z); ya, yb: top of its roof at both ends, off the lidar."""
    part(obj); a, b = V(a[0], ya, a[1]), V(b[0], yb, b[1]); t = unit(V(b[0] - a[0], 0, b[2] - a[2])); s = V(-t[2], 0, t[0]) * wd / 2; L = float(np.hypot(b[0] - a[0], b[2] - a[2])); P = lambda u, k, v: a + (b - a) * (u / L) + s * k + UP * (v - h); nb = FBANDS["GLASS"][3]; f0, f1 = 1 - (FROWS["GLASS"][1] - 2) / N, 1 - (FROWS["GLASS"][0] + 2) / N; n = max(1, round(L / 4.8))
    for k in (1, -1):
        q = lambda name, v0, v1, e=0.0, c=col: T(name, [P(0, k, v0) + s * k * e, P(L, k, v0) + s * k * e, P(L, k, v1) + s * k * e, P(0, k, v1) + s * k * e], c, s * k)
        q("PANEL", 0, .55); q("PANEL", h - .42, h); pts = [P(0, k, .55), P(L, k, .55), P(L, k, h - .42), P(0, k, h - .42)]; pts = pts if k > 0 else [pts[1], pts[0], pts[3], pts[2]]; emit("PV_FacadeWindow", pts, [(0, f0), (n / nb, f0), (n / nb, f1), (0, f1)], WHITE)
        for i in range(1, n): u = L * i / n; R = np.c_[t, UP, np.cross(t, UP)]; box("PANEL", P(u, k, h / 2), (.16, h - .9, .16), col, skip="bt", R=R)
    T("PANEL", [P(0, 1, h), P(L, 1, h), P(L, -1, h), P(0, -1, h)], mul(col, .9), UP, t); T("PANEL", [P(0, 1, 0), P(L, 1, 0), P(L, -1, 0), P(0, -1, 0)], mul(col, .6), -UP, t)
    m = P(L / 2, 0, h / 2); ax = unit(b - a); up = np.cross(np.cross(ax, UP), ax); up = unit(up); mark("BOX", m, np.c_[ax, up, np.cross(ax, up)], (L, h, wd))
    for u in posts:
        for k in (.8, -.8):
            p = P(u, k, 0); y = dem(p[0], p[2])
            if p[1] - y > .6: box("BRICK", (p[0], (p[1] + y) / 2 - .3, p[2]), (.6, p[1] - y + .6, .6), OFFICE, skip="tb"); mark("POLE", (p[0], y, p[2]), scale=(.6, p[1] - y, .6))


def bridges():
    bridge((738.4, -1898.85), (762.0, -1898.85), 4.2, 61.7, 62.9, obj="Ward1950")                                   # ward tower to the garage, over the garden walk
    bridge((781.9, -1857.0), (781.9, -1841.2), 4.4, 65.5, 65.5, col=srgb(196, 160, 146)); bridge((780.0, -1841.2), (780.0, -1810.0), 2.9, 65.5, 65.5, col=srgb(160, 104, 80), obj="Offices", posts=(6.0, 14.0))      # garage to the west office building, over NE Hoyt St
    bridge((845.5, -1857.5), (845.5, -1841.0), 3.3, 65.9, 65.9, col=srgb(196, 160, 146)); bridge((844.5, -1841.0), (844.5, -1826.8), 4.1, 65.9, 65.9, col=srgb(160, 104, 80), obj="Offices", posts=(7.0,))
    part("Offices"); box("PANEL", (849.2, 65.9, -1830.4), (5.0, .5, 5.0), srgb(160, 104, 80), skip=""); y = dem(851.2, -1832.4); box("BRICK", (851.2, (y + 65.3) / 2, -1832.4), (.6, 65.7 - y, .6), OFFICE, skip="tb"); mark("POLE", (851.2, y, -1832.4), scale=(.6, 7.0, .6))
    # --- white steel and glass roof over the cancer-centre drop-off
    part("Tower"); x0, x1, z0, z1, y = 638.2, 651.2, -2010.8, -1982.2, 65.9; zs, xs = np.linspace(z0, z1, 6), np.linspace(x0, x1, 3)
    for z in zs: box("PANEL", ((x0 + x1) / 2, y, z), (x1 - x0, .36, .22), WHITEM, skip="")
    for x in xs: box("PANEL", (x, y - .02, (z0 + z1) / 2), (.22, .34, z1 - z0), WHITEM, skip="")
    for i, (a, b) in enumerate(zip(zs, zs[1:])):
        for p, q in ((x0, x1), (x1, x0)) if i % 2 == 0 else (): tube("METAL", (p, y + .9, a), (q, y + .9, b), .09, .09, 4, WHITEM)
    glass([(x0, y + .22, z1), (x1, y + .22, z1), (x1, y + .22, z0), (x0, y + .22, z0)], UP)
    for x in (x0 + .2, x1 - 2.6):
        for z in (z0 + 1.0, -1996.5, z1 - 1.0): g = dem(x, z); tube("METAL", (x, g - .4, z), (x, y, z), .20, .16, 8, WHITEM); mark("POLE", (x, g, z), scale=(.4, y - g, .4))
    # --- west entrance: brick tower front with cast-stone courses, a tall window and a copper-edged canopy
    part("West1941"); w = Wall((608.1, -1928.7), (608.1, -1912.0)); c = w.L / 2; g = gmax(w, 0, w.L); S("TALLWIN", w.r(c - 2.9, c + 2.9, 72.6, 78.4, .05)); S("PWIN1", w.r(c - 2.9, c + 2.9, 66.9, 69.4, .05))
    for u in (c - 3.25, c + 2.95): w.b("STONE", u, u + .30, 66.6, 78.8, 0, .22, CAST)
    for v in (66.5, 78.4): w.b("STONE", c - 3.25, c + 3.25, v, v + .4, 0, .26, CAST, bottom=True)
    for k in range(7):
        for a, b in ((.3, c - 3.4), (c + 3.4, w.L - .3)): w.b("STONE", a, b, 64.0 + 2.1 * k, 64.22 + 2.1 * k, 0, .05, CAST, ends=False)
    S("DOORS", w.r(c - 2.6, c + .4, g + .05, g + 2.9, .04)); S("DOORS", w.r(c + .5, c + 3.5, g + .05, g + 2.9, .04)); x0, x1, z0, z1, y = 600.3, 608.1, -1928.0, -1912.6, 62.1; d = ((x0 + x1) / 2, (z0 + z1) / 2)
    box("STONE", (d[0], y - .45, d[1]), (x1 - x0, .8, z1 - z0), mul(CAST, .8), skip="te"); box("COPPER", (d[0], y, d[1]), (x1 - x0 + .2, .22, z1 - z0 + .2), VERDI, skip="e"); mark("BOX", (d[0], y - .35, d[1]), scale=(x1 - x0, .9, z1 - z0)); [E("warm", [(604 - .5, y - .88, q - .5), (604 + .5, y - .88, q - .5), (604 + .5, y - .88, q + .5), (604 - .5, y - .88, q + .5)], -UP) for q in (-1924.5, -1920.3, -1916.0)]
    for x in (x0 + .5,):
        for z in (z0 + .6, -1922.9, -1917.7, z1 - .6): h = dem(x, z); box("BRICK", (x, (h + y - .8) / 2 - .2, z), (.8, y - .8 - h + .4, .8), OLD, skip="tb"); mark("POLE", (x, h, z), scale=(.8, y - .8 - h, .8))


# ------------------------------------------------------------------------------------------------ colliders and assembly
def colliders():
    """Everything the blocks do not already carry: the main block around its open colonnade, and garage parapets."""
    r = BY["P"].roof; bx = lambda a, b, c, d, y0, y1: mark("BOX", ((a + b) / 2, (y0 + y1) / 2, (c + d) / 2), scale=(b - a, y1 - y0, d - c))
    bx(658.1, 717.5, -1892.1, Z_BACK, Y_SKIRT, r - .3); bx(658.2, XW, Z_BACK, SV[100][1], Y_SKIRT, r - .3); bx(XE, 717.4, Z_BACK, SV[109][1], Y_SKIRT, r - .3); bx(XE, 713.3, SV[109][1], SV[105][1], Y_SKIRT, r - .3); bx(XW, XE, Z_BACK, -1844.4, Y_SOF, r - .3)
    mark("FLOOR", (687.8, r - .15, -1868.2), scale=(59.3, .30, 47.6))
    for m in MASSES:
        if m.style == "GARAGE":
            for w, a, b, *_ in spans(m): solid(w, a, b, m.roof, m.roof + m.par, -.34, 0)


def build():
    build_masses(); colonnade(); emergency_canopy(); site(); helipad(); garage_roofs(); rooftops(); bridges(); colliders(); clean(); return check_geometry()


def clean():
    """Drop degenerate and duplicate faces: from_pydata + custom data on them can crash Blender 5.3."""
    gone = 0
    for b in BUCKETS.values():
        seen, keep = set(), []
        for i, f in enumerate(b.f):
            P = [tuple(round(c, 5) for c in b.v[k]) for k in f]; f2 = tuple(k for j, k in enumerate(f) if P[j] != P[j - 1]); n = normal([np.array(b.v[k]) for k in f2]) if len(f2) > 2 else np.zeros(3)
            key = (tuple(sorted(set(P))), tuple(np.sign(n.round(7)).astype(int)))
            if len(set(f2)) < 3 or np.linalg.norm(n) < 1e-7 or key in seen: gone += 1; continue
            seen.add(key); keep.append((f2, b.s[i]))
        b.f, b.s = [k[0] for k in keep], [k[1] for k in keep]; used = sorted({k for f in b.f for k in f}); m = {k: i for i, k in enumerate(used)}
        b.v, b.uv, b.c = [b.v[k] for k in used], [b.uv[k] for k in used], [b.c[k] for k in used]; b.f = [tuple(m[k] for k in f) for f in b.f]
    print(f"filtered {gone} degenerate or duplicate faces")


# ------------------------------------------------------------------------------------------------ texture tools
def noise(h, w, hm, wm, beta=1.0, lo=0.0, hi=1e9, seed=0):
    """Tileable isotropic noise around 0.5 for a band hm x wm metres; lo/hi in cycles per metre."""
    g = np.random.default_rng(seed); f = np.hypot(np.fft.fftfreq(h)[:, None] * h / hm, np.fft.rfftfreq(w)[None] * w / wm)
    amp = np.where((f >= max(lo, 1e-6)) & (f <= hi), 1 / np.maximum(f, 1e-3) ** beta, 0); a = np.fft.irfft2(amp * np.exp(2j * np.pi * g.random(f.shape)), (h, w))
    return np.clip((a - a.mean()) / (a.std() + 1e-12) * .18 + .5, 0, 1)


def blur(a, r):
    """Gaussian-like blur, wrapping."""
    fy, fx = np.fft.fftfreq(a.shape[0])[:, None], np.fft.rfftfreq(a.shape[1])[None]
    return np.fft.irfft2(np.fft.rfft2(a) * np.exp(-2 * (math.pi * r) ** 2 * (fx ** 2 + fy ** 2)), a.shape)


def normal_from(h, k):
    """Sobel normals of a height field. Image rows run down; green points up."""
    r = lambda y, x: np.roll(np.roll(h, y, 0), x, 1)
    dx = (r(-1, -1) + 2 * r(0, -1) + r(1, -1) - r(-1, 1) - 2 * r(0, 1) - r(1, 1)) / 8 * k; dy = (r(-1, -1) + 2 * r(-1, 0) + r(-1, 1) - r(1, -1) - 2 * r(1, 0) - r(1, 1)) / 8 * k
    n = np.dstack([-dx, dy, np.ones_like(h)]); return n / np.linalg.norm(n, axis=2, keepdims=True) * .5 + .5


def write_png(path, a):
    a = (np.clip(a, 0, 1) * 255 + .5).astype(np.uint8); h, w, c = a.shape; raw = np.zeros((h, w * c + 1), np.uint8)
    raw[:, 1:] = a.reshape(h, -1); raw[1:, 1:] -= a[:-1].reshape(h - 1, -1); raw[1:, 0] = 2
    ch = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + ch(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, {3: 2, 4: 6}[c], 0, 0, 0)) + ch(b"IDAT", zlib.compress(raw.tobytes(), 7)) + ch(b"IEND", b""))


class Font:
    def __init__(s, names, idx=0):
        for p in [Path(r) / n for n in names for r in ("/System/Library/Fonts/Supplemental", "/System/Library/Fonts", "/usr/share/fonts/truetype/dejavu", "C:/Windows/Fonts")]:
            if p.exists(): break
        else: raise FileNotFoundError(f"none of the fonts {names} is installed")
        b = s.b = p.read_bytes(); o = 0
        if b[:4] == b"ttcf": n = struct.unpack(">I", b[8:12])[0]; o = struct.unpack(f">{n}I", b[12:12 + 4 * n])[min(idx, n - 1)]
        s.t = {b[o + 12 + 16 * i:o + 16 + 16 * i].decode("latin1"): struct.unpack(">I", b[o + 20 + 16 * i:o + 24 + 16 * i])[0] for i in range(struct.unpack(">H", b[o + 4:o + 6])[0])}
        s.em, s.long = s.u("H", s.t["head"] + 18), s.u("h", s.t["head"] + 50); s.nh = s.u("H", s.t["hhea"] + 34); c = s.t["cmap"]; s.map = {}
        for i in range(s.u("H", c + 2)):
            q = c + s.u("I", c + 8 + 8 * i)
            if s.u("H", q) == 4:
                n = s.u("H", q + 6) // 2; a = lambda k: struct.unpack(f">{n}H", b[q + 14 + 2 * n * k + (2 if k else 0):q + 14 + 2 * n * (k + 1) + (2 if k else 0)])
                for k, (e, st, dl, ro) in enumerate(zip(a(0), a(1), a(2), a(3))):
                    for ch in range(st, min(e, 0x2200) + 1):
                        g = (ch + dl) & 65535 if ro == 0 else s.u("H", q + 16 + 6 * n + 2 * k + ro + 2 * (ch - st))
                        s.map.setdefault(ch, g if ro == 0 or g == 0 else (g + dl) & 65535)

    def u(s, f, o): return struct.unpack_from(">" + f, s.b, o)[0]

    def adv(s, g): return s.u("H", s.t["hmtx"] + 4 * min(g, s.nh - 1))

    def glyph(s, g):
        """Contours as [(x, y, on-curve)] in font units."""
        l = s.t["loca"]; a, b = (s.u("I", l + 4 * g), s.u("I", l + 4 * g + 4)) if s.long else (2 * s.u("H", l + 2 * g), 2 * s.u("H", l + 2 * g + 2))
        if a == b: return []
        p = s.t["glyf"] + a; n = s.u("h", p); p += 10; out = []
        if n < 0:
            while True:
                fl, gi = s.u("H", p), s.u("H", p + 2); p += 4
                if fl & 1: dx, dy = s.u("h", p), s.u("h", p + 2); p += 4
                else: dx, dy = s.u("b", p), s.u("b", p + 1); p += 2
                m = [1.0, 0.0, 0.0, 1.0]
                if fl & 8: m[0] = m[3] = s.u("h", p) / 16384; p += 2
                elif fl & 64: m[0], m[3] = s.u("h", p) / 16384, s.u("h", p + 2) / 16384; p += 4
                elif fl & 128: m = [s.u("h", p + 2 * k) / 16384 for k in range(4)]; p += 8
                out += [[(x * m[0] + y * m[2] + dx, x * m[1] + y * m[3] + dy, c) for x, y, c in k] for k in s.glyph(gi)]
                if not fl & 32: return out
        ends = [s.u("H", p + 2 * i) for i in range(n)]; p += 2 * n; p += 2 + s.u("H", p); fl = []
        while len(fl) <= ends[-1]:
            f = s.b[p]; p += 1; fl.append(f)
            if f & 8: fl += [f] * s.b[p]; p += 1
        ax = []
        for sh, same in ((2, 16), (4, 32)):
            v, c = 0, []
            for f in fl:
                if f & sh: v += s.b[p] if f & same else -s.b[p]; p += 1
                elif not f & same: v += s.u("h", p); p += 2
                c.append(v)
            ax.append(c)
        i = 0
        for e in ends: out.append([(ax[0][k], ax[1][k], fl[k] & 1) for k in range(i, e + 1)]); i = e + 1
        return out

    def outline(s, text, track=0.0):
        """Flattened polygons in em units."""
        pen, out = 0.0, []
        for ch in text:
            g = s.map.get(ord(ch), 0)
            for c in s.glyph(g):
                q = []
                for (x0, y0, a), (x1, y1, b) in zip(c, c[1:] + c[:1]):
                    q.append((x0, y0, a))
                    if not a and not b: q.append(((x0 + x1) / 2, (y0 + y1) / 2, 1))
                k = next((j for j, t in enumerate(q) if t[2]), 0); q = q[k:] + q[:k]; q.append(q[0]); P = []; j = 0
                while j < len(q) - 1:
                    a = np.array(q[j][:2], float)
                    if q[j + 1][2]: P.append(a); j += 1
                    else: m, b = np.array(q[j + 1][:2], float), np.array(q[j + 2][:2], float); P += [a * (1 - t) ** 2 + 2 * m * t * (1 - t) + b * t * t for t in np.linspace(0, 1, 9)[:-1]]; j += 2
                out.append(np.array(P) / s.em + (pen, 0))
            pen += s.adv(g) / s.em + track
        return out


FONTS = {"sans": ["Arial Bold.ttf", "DejaVuSans-Bold.ttf", "arialbd.ttf"], "narrow": ["Arial Narrow Bold.ttf", "Arial Bold.ttf", "DejaVuSans-Bold.ttf", "arialbd.ttf"],
         "serif": ["Times New Roman Bold.ttf", "Georgia Bold.ttf", "DejaVuSerif-Bold.ttf", "timesbd.ttf"]}


def font(k):
    if isinstance(FONTS[k], list): FONTS[k] = Font(FONTS[k])
    return FONTS[k]


def fill(shape, polys, ss=3):
    """Antialiased non-zero fill of pixel-space polygons (x right, y down)."""
    H, W = shape; m = np.zeros((H * ss, W * ss + 1), np.int32)
    for p in polys:
        p = np.asarray(p, float) * ss; q = np.roll(p, -1, 0)
        for (x0, y0), (x1, y1) in zip(p, q):
            if y0 == y1: continue
            s = 1 if y1 > y0 else -1
            if s < 0: x0, y0, x1, y1 = x1, y1, x0, y0
            a, b = max(0, math.ceil(y0 - .5)), min(H * ss, math.ceil(y1 - .5))
            if b > a: r = np.arange(a, b); x = np.clip(np.ceil(x0 + (r + .5 - y0) * (x1 - x0) / (y1 - y0) - .5), 0, W * ss).astype(int); np.add.at(m, (r, x), s)
    return (np.cumsum(m, 1)[:, :-1] != 0).reshape(H, ss, W, ss).mean((1, 3))


class Sheet:
    """Picture canvas: albedo, emission, height, roughness. Coordinates are local to one region."""
    def __init__(s, regions):
        s.reg = regions; s.a, s.e = np.full((N, N, 3), .5), np.zeros((N, N, 3)); s.h = np.full((N, N), .5); s.r = np.full((N, N), .45)

    def use(s, reg, col=None, em=0.0):
        x, y, w, h = s.reg[reg]; k = (slice(y, y + h), slice(x, x + w)); s.A, s.M, s.H, s.R = s.a[k], s.e[k], s.h[k], s.r[k]; s.w, s.ht = w, h
        if col is not None: s.rect(0, 0, w, h, col, em)
        return s

    def paint(s, m, col, em=0.0, h=None):
        c = np.array(col, float) / 255; m = m[..., None]; s.A[:] = s.A * (1 - m) + c * m; s.M[:] = s.M * (1 - m) + c * em * m
        if h is not None: s.H[:] = s.H * (1 - m[..., 0]) + h * m[..., 0]

    def rect(s, x, y, w, h, col, em=0.0, z=None):
        k = (slice(max(0, int(y)), max(0, int(y + h))), slice(max(0, int(x)), max(0, int(x + w)))); c = np.array(col, float) / 255; s.A[k] = c; s.M[k] = c * em
        if z is not None: s.H[k] = z

    def line(s, x0, y0, x1, y1, w, col, em=0.0):
        a, b, c, d = int(max(0, min(x0, x1) - w - 1)), int(max(0, min(y0, y1) - w - 1)), int(max(x0, x1) + w + 2), int(max(y0, y1) + w + 2); k = (slice(b, d), slice(a, c)); sub = s.A[k]
        if 0 in sub.shape[:2]: return
        yy, xx = np.mgrid[b:b + sub.shape[0], a:a + sub.shape[1]] + .5; L2 = max((x1 - x0) ** 2 + (y1 - y0) ** 2, 1e-6); t = np.clip(((xx - x0) * (x1 - x0) + (yy - y0) * (y1 - y0)) / L2, 0, 1)
        m = np.clip(w / 2 + .5 - np.hypot(xx - x0 - t * (x1 - x0), yy - y0 - t * (y1 - y0)), 0, 1)[..., None]; col = np.array(col, float) / 255; s.A[k] = sub * (1 - m) + col * m; s.M[k] = s.M[k] * (1 - m) + col * em * m

    def ball(s, x, y, rx, ry, col, em=.5, gloss=.25, flat=.35):
        """Shaded round thing: globe lamp, clock, stool, bowl."""
        a, b, c, d = int(max(0, x - rx - 1)), int(max(0, y - ry - 1)), int(x + rx + 2), int(y + ry + 2); k = (slice(b, d), slice(a, c)); sub = s.A[k]
        if 0 in sub.shape[:2]: return
        yy, xx = np.mgrid[b:b + sub.shape[0], a:a + sub.shape[1]] + .5; u, v = (xx - x) / rx, (yy - y) / ry; r = np.hypot(u, v); m = np.clip((1 - r) * min(rx, ry) + .5, 0, 1)[..., None]
        z = np.sqrt(np.clip(1 - r * r, 0, 1)); L = np.clip(flat + (1 - flat) * (.60 * z - .38 * u - .55 * v), .12, 1.15)[..., None]; c2 = np.array(col, float) / 255 * L + gloss * np.clip(1 - np.hypot(u + .32, v + .42) * 3.2, 0, 1)[..., None]
        s.A[k] = sub * (1 - m) + np.clip(c2, 0, 1) * m; s.M[k] = s.M[k] * (1 - m) + np.clip(c2, 0, 1) * em * m; s.H[k] = s.H[k] * (1 - m[..., 0]) + (.3 + .7 * z) * m[..., 0]

    def disc(s, x, y, rx, ry=None):
        yy, xx = np.mgrid[0:s.ht, 0:s.w] + .5; ry = ry or rx; d = np.hypot((xx - x) / rx, (yy - y) / ry); return np.clip((1 - d) * min(rx, ry) + .5, 0, 1)

    def rrect(s, x, y, w, h, r):
        yy, xx = np.mgrid[0:s.ht, 0:s.w] + .5; qx, qy = np.abs(xx - x - w / 2) - w / 2 + r, np.abs(yy - y - h / 2) - h / 2 + r; return np.clip(r + .5 - np.hypot(np.maximum(qx, 0), np.maximum(qy, 0)) - np.minimum(np.maximum(qx, qy), 0), 0, 1)

    def text(s, f, body, x, y, w, h, track=0.0, fit=True, up=False):
        """Mask of a string fitted in the box x, y, w, h. fit: keep proportions and centre. up: read from bottom to top."""
        P = font(f).outline(body, track); A = np.concatenate(P); lo, hi = A.min(0), A.max(0); sz = hi - lo; a, b = (h, w) if up else (w, h)
        if fit:
            k = min(a / sz[0], b / sz[1]); na, nb = sz[0] * k, sz[1] * k; x, y = (x + (b - nb) / 2, y + (a - na) / 2) if up else (x + (a - na) / 2, y + (b - nb) / 2); a, b = na, nb
        Q = [(p - lo) / sz for p in P]
        return fill((s.ht, s.w), [np.c_[x + (1 - q[:, 1]) * b, y + (1 - q[:, 0]) * a] if up else np.c_[x + q[:, 0] * a, y + (1 - q[:, 1]) * b] for q in Q])

    def grain(s, k, seed):
        n = noise(s.ht, s.w, 1, s.w / s.ht, .9, 1, seed=seed) - .5; s.A[:] = np.clip(s.A * (1 + k * n)[..., None], 0, 1); return n


def ramp(t, *cols):
    """Blend through sRGB byte colours with t in 0..1."""
    C = np.array(cols, float) / 255; t = np.clip(t, 0, 1) * (len(C) - 1); i = np.minimum(t.astype(int), len(C) - 2); f = (t - i)[..., None]; return C[i] * (1 - f) + C[i + 1] * f


# ------------------------------------------------------------------------------------------------ facade sheet: one storey per band, windows, rooms and brick baked together
def brick_field(h, w, hm, wm, rgb, seed, fleck=.10):
    """Running-bond brick at sheet scale: tone per brick, purple-dark flecks, pale joints. Returns albedo and height."""
    g = np.random.default_rng(seed); R, C = max(2, round(hm / .0677) // 2 * 2), round(wm / .203); y, x = np.mgrid[0:h, 0:w] + .5; r = np.minimum((y / h * R).astype(int), R - 1); xs = (x / w * C + (r % 2) * .5) % C; c = xs.astype(int) % C
    fx, fy = xs - c, y / h * R - r; px, py = w / C, h / R; e = np.minimum(np.minimum(fx, 1 - fx) * px, np.minimum(fy, 1 - fy) * py); j = np.clip(1 - (e - .35) / .9, 0, 1) * min(1, py / 7)
    t, k = g.random((R, C))[r, c], g.random((R, C))[r, c]; n = noise(h, w, hm, wm, .7, 1, seed=seed + 1); a = np.array(rgb, float) / 255 * (.80 + .36 * t + .12 * (n - .5))[..., None]; a = np.where((k < fleck)[..., None], a * np.array([.62, .58, .64]), a)
    return a * (1 - .45 * j[..., None]) + np.array([.62, .56, .48]) * .45 * j[..., None], .6 - .5 * j + .1 * t


class Band:
    """One facade band in metres: x to the right, y up from the floor line."""
    def __init__(s, name, a, h):
        s.h, s.hm, s.bw, s.n = FBANDS[name]; s.wm = s.bw * s.n; s.a = a; s.z = h; s.e = np.zeros((s.h, N, 3)); s.r = np.full((s.h, N), .86); s.m = np.zeros((s.h, N)); s.g = np.random.default_rng(sum(map(ord, name)))

    def box(s, x0, x1, y0, y1):
        r0, r1 = round((s.hm - y1) / s.hm * s.h), round((s.hm - y0) / s.hm * s.h); return slice(max(r0, 0), max(r1, 0)), slice(max(0, round(x0 / s.wm * N)), max(0, round(x1 / s.wm * N)))

    def put(s, x0, x1, y0, y1, rgb, em=0.0, z=None, r=None, m=None):
        k = s.box(x0, x1, y0, y1); c = np.array(rgb, float) / 255; s.a[k] = c; s.e[k] = c * em
        for f, v in ((s.z, z), (s.r, r), (s.m, m)):
            if v is not None: f[k] = v

    def shade(s, x0, x1, y0, y1, k): q = s.box(x0, x1, y0, y1); s.a[q] *= k; s.e[q] *= k

    def pane(s, x0, x1, y0, y1, lit, tint=(40, 54, 64), sky=.55):
        """Glass: a dull sky reflection, or a lit hospital room with ceiling panels, a curtain and something standing in it."""
        k = s.box(x0, x1, y0, y1); H, W = s.a[k].shape[:2]
        if H < 2 or W < 2: return
        v, u = np.mgrid[0:H, 0:W].astype(float); v /= H - 1; u /= W - 1; g = s.g; t = np.array(tint, float) / 255
        ref = t * (.70 + sky * (1 - v) ** 1.5 + .10 * np.sin(u * 5 + v * 3 + g.random() * 6))[..., None]; s.r[k] = .10; s.m[k] = .25; s.z[k] = .22
        if not lit: s.a[k] = ref * (.85 + .25 * g.random()); s.e[k] = 0; return
        warm = np.array([(255, 226, 176), (246, 244, 232), (226, 238, 246), (255, 236, 200)][g.integers(4)]) / 255; room = warm * (.62 + .25 * (1 - v))[..., None]
        room[(v > .06) & (v < .15) & (np.abs((u * 2.3 + g.random()) % 1 - .5) < .28)] = (1, 1, .96); room[v > .80] *= .55
        cu = g.random()
        if cu < .55: q = (u < .24 + .3 * cu) if g.random() < .5 else (u > .76 - .3 * cu); room[q] = (np.array([.66, .76, .80]) if cu < .25 else np.array([.84, .78, .66])) * (.72 + .22 * np.sin(u[q] * W * .9))[:, None]
        if g.random() < .6: c = .2 + .6 * g.random(); room[(np.abs(u - c) < .05 + .03 * g.random()) & (v > .42)] *= .32
        if g.random() < .5: room[(v > .62) & (v < .78) & (np.abs(u - g.random()) < .2)] *= .5
        s.a[k] = np.clip(ref * .45 + room * .42, 0, 1); s.e[k] = np.clip(room, 0, 1) * (.55 + .35 * g.random())


def band_old(s):
    """1941 wing: a broad three-part steel window over a brick spandrel in every bay; the piers between are real geometry."""
    for i in range(s.n):
        x = i * s.bw; a, b = x + .58, x + s.bw - .58; s.put(a - .06, b + .06, .96, 3.06, (36, 32, 32), 0, .2, .5); lit = s.g.random() < .58; p = (b - a) / 3
        for k in range(3): s.pane(a + k * p + .04, a + (k + 1) * p - .04, 1.04, 3.0, lit, (70, 66, 60) if i % 3 else (58, 68, 76))
        s.put(a, b, 2.36, 2.42, (52, 50, 48), 0, .5, .5); s.put(a - .14, b + .14, .80, .96, (214, 204, 184), 0, 1.0, .8); s.put(a - .06, b + .06, 3.06, 3.20, (126, 72, 54), 0, .75); s.shade(a - .06, b + .06, 2.90, 3.06, .6)
        for k in range(4): s.put(a + .28 + k * .55, a + .52 + k * .55, .28, .52, (122, 70, 54), 0, .9)


def band_ward(s):
    """1950 tower: single punched two-light windows on a continuous stone sill course."""
    s.put(0, s.wm, .78, .90, (214, 206, 190), 0, .95, .8)
    for i in range(s.n):
        c = (i + .5) * s.bw; a, b = c - .72, c + .72; s.put(a - .05, b + .05, .90, 2.46, (204, 206, 204), 0, .35, .4, .3); lit = s.g.random() < .55
        for p, q in ((a, c - .03), (c + .03, b)): s.pane(p, q, .97, 2.40, lit, (84, 98, 108), .7)
        s.shade(a - .05, b + .05, 2.28, 2.46, .55); s.put(a - .1, b + .1, 2.46, 2.60, (150, 92, 62), 0, .8)


def band_pod(s):
    for i in range(s.n):
        c = (i + .5) * s.bw; a, b = c - 1.2, c + 1.2; s.put(a, b, 1.3, 3.0, (44, 40, 38), 0, .2, .5); lit = s.g.random() < .6
        for k in range(3): s.pane(a + .06 + k * .78, a + .78 + k * .78, 1.36, 2.94, lit, (62, 66, 68))
        s.put(a - .05, b + .05, 1.14, 1.3, (222, 188, 174), 0, .9, .8); s.shade(a, b, 2.8, 3.0, .5)


def band_glass(s):
    """Cancer-centre curtain wall: blue-green vision glass and spandrels, staggered dark vents, thin white mullions."""
    s.put(0, s.wm, 0, s.hm, (52, 92, 98), 0, .3, .12, .35)
    for k in range(18):
        x = k * s.wm / 18; lit = s.g.random() < .46; s.pane(x, x + 1.6, 1.10, 3.55, lit, (58, 92, 100), .65); s.pane(x, x + 1.6, 0, 1.10, False, (54, 82, 88), .25); s.pane(x, x + 1.6, 3.55, 4.15, False, (36, 66, 74), .2)
        if (k * 5) % 9 < 4: s.put(x + .05, x + 1.55, 1.15, 1.95, (14, 20, 24), 0, .12, .2, .2)
    for k in range(18): x = k * s.wm / 18; s.put(x, x + .07, 0, s.hm, (150, 172, 174), 0, .9, .35, .6)
    for y in (1.06, 3.52): s.put(0, s.wm, y, y + .07, (142, 166, 168), 0, .9, .35, .6)


def band_mix(s):
    """The tower's other faces: orange brick panels next to glass slots, patient-room windows in between."""
    for i in range(s.n):
        x = i * s.bw; lit = s.g.random() < .55; s.put(x + 1.85, x + 3.35, 0, s.hm, (150, 166, 168), 0, .5, .35, .5)
        for p, q in ((1.92, 2.58), (2.64, 3.28)): s.pane(x + p, x + q, .9, 3.6, lit, (62, 92, 100), .6)
        s.pane(x + 1.92, x + 3.28, .05, .84, False, (48, 78, 84), .2); s.pane(x + 1.92, x + 3.28, 3.66, 4.10, False, (48, 78, 84), .2)
        s.put(x + .42, x + 1.36, 1.0, 2.9, (178, 184, 184), 0, .4, .4, .4); s.pane(x + .48, x + 1.30, 1.06, 2.84, s.g.random() < .5, (76, 98, 108), .7)
    s.put(0, s.wm, 0, .12, (206, 198, 184), 0, .95, .8)


def band_ribbon(s):
    lit = False
    for i in range(s.n):
        x = i * s.bw; lit = s.g.random() < .5 if i % 2 == 0 else lit; s.pane(x, x + s.bw, 0, s.hm, lit, (38, 44, 50), .5); s.put(x, x + .07, 0, s.hm, (40, 34, 32), 0, .9, .45, .4)
    for y in (0, s.hm - .09): s.put(0, s.wm, y, y + .09, (40, 34, 32), 0, .9, .45, .4)


def band_park(s):
    """Looking into a parking deck: dim concrete, lamps on the ceiling, parked cars, columns."""
    v = (np.arange(s.h) / s.h)[:, None]; n = noise(s.h, N, s.hm, s.wm, 1.0, .1, seed=77); g = .10 + .10 * v + .04 * n; s.a[:] = np.dstack([g * 1.06, g, g * .92]); s.e[:] = s.a * .22; s.r[:] = .9; s.z[:] = .3
    for k in range(12): x = (k + .5) * s.wm / 12; s.put(x - .55, x + .55, 1.66, 1.76, (255, 238, 196), 1.0); q = s.box(x - 1.3, x + 1.3, .7, 1.66); s.a[q] *= 1.5; s.e[q] *= 2.0
    for k in range(13):
        if s.g.random() < .72:
            x = .35 + k * s.wm / 13; c = [(150, 152, 156), (40, 44, 52), (120, 28, 30), (210, 212, 210), (36, 60, 96), (70, 74, 70)][s.g.integers(6)]; c = tuple(int(t * .55) for t in c); s.put(x, x + 1.8, .22, .78, c, .12, .5, .3); s.put(x + .22, x + 1.58, .78, 1.22, (24, 28, 32), .1, .5, .2)
            for o in (.10, 1.42): s.put(x + o, x + o + .28, .50, .62, (170, 30, 26), .45)
    for k in range(4): x = k * s.wm / 4; s.put(x, x + .6, 0, s.hm, (116, 102, 96), .05, .9)


def band_lobby(s):
    for i in range(s.n): x = i * s.bw; s.pane(x, x + s.bw, 0, s.hm, True, (60, 76, 84)); s.put(x, x + .08, 0, s.hm, (40, 42, 44), 0, .9, .4, .5)
    s.put(0, s.wm, 2.4, 2.48, (40, 42, 44), 0, .9, .4, .5)


FDRAW = {"OLD": (band_old, RGB_OLD), "WARD": (band_ward, RGB_ORANGE), "POD": (band_pod, RGB_BUFF), "GLASS": (band_glass, RGB_TOWER), "MIX": (band_mix, RGB_TOWER), "RIBBON": (band_ribbon, RGB_OFFICE), "PARK": (band_park, RGB_OFFICE), "LOBBY": (band_lobby, RGB_OFFICE)}


def pack(al, h, r, m, k, ao=.42):
    return np.clip(al, .004, 1), normal_from(h, k), np.dstack([np.clip(.70 + ao * blur(h, 2), .6, 1), np.clip(r, .05, 1), np.clip(m, 0, 1)])


def tex_facade():
    al, em, nr, om = (np.zeros((N, N, 3)) for _ in range(4)); nr[:] = (.5, .5, 1); om[:] = (1, .8, 0)
    for i, (k, (fn, rgb)) in enumerate(FDRAW.items()):
        h, hm, bw, n = FBANDS[k]; a, z = brick_field(h, N, hm, bw * n, rgb, 40 + i); s = Band(k, a, z); fn(s); q = slice(*FROWS[k]); al[q], nr[q], om[q] = pack(s.a, s.z, s.r, s.m, 1.6); em[q] = s.e
    return al, nr, om, np.clip(em, 0, 1)


def tex_brick():
    """Buff running-bond brick; vertex tints turn it into every brick of the campus."""
    a, h = brick_field(N, N, BRICK_M, BRICK_M, BRICK_BASE, 1941, .09); f = noise(N, N, BRICK_M, BRICK_M, .3, 30, seed=5); return pack(a * (.90 + .20 * f)[..., None], h + .12 * f, .84 + .08 * (f - .5), np.zeros((N, N)), 3.0)


# ------------------------------------------------------------------------------------------------ trim, roofs and ground
def line(c, p, w): return np.clip(w - np.minimum(c % p, p - c % p), 0, 1)


def trim_band(k, h, hm, wm):
    """albedo, height, roughness, metal for one trim band; vertex colours do the tinting."""
    n = lambda b=1.0, lo=0, hi=1e9, s=0: noise(h, N, hm, wm, b, lo, hi, seed=100 + 17 * s + len(k) * 7 + ord(k[0])); fine, mid = n(.3, 8, s=1), n(1.2, .2, s=2); y, x = np.mgrid[0:h, 0:N]; one = np.ones((h, N)); grey = lambda a: np.dstack([a] * 3)
    if k in ("PRECAST", "SPAND"):                       # sandblasted panels 3.6 m wide with reveals and rain streaks
        j = np.maximum(line(x, 512, 2.6), line(y, h / 2, 2.2) if k == "PRECAST" else line(y - h * .12, h, 1.6)); st = np.random.default_rng(3).random(256).repeat(8)[None] - .5; a = (.90 + .07 * (mid - .5) + .10 * (fine - .5) + .07 * st * (y / h)) * (1 - .40 * j); return grey(a), .5 * fine - .8 * j + .3, .88 * one, 0
    if k == "PANEL": j = np.maximum(line(x, 256, 2.0), line(y, h, 1.6)); a = (.93 + .04 * (mid - .5)) * (1 - .35 * j); return grey(a), .6 - .6 * j, .38 + .10 * mid, .25
    if k == "LOUVER": p = (y % 16) / 16; a = .50 + .48 * p; a = np.where(line(x, N / 6, 3) > 0, .95, a); return grey(a * (.95 + .1 * (mid - .5))), 1 - p, .46 * one, .45
    if k == "COPPER": a = .86 + .22 * (mid - .5) + .10 * (fine - .5); return np.dstack([a, a * 1.02, a]), .5 + .1 * fine, .66 * one, .15
    if k == "METAL": return grey(.91 + .10 * (mid - .5)), .5 * one, .36 + .16 * mid, .6
    if k == "PAINT": return grey(.94 + .06 * (mid - .5)), .5 + .1 * fine, .55 + .1 * mid, 0
    if k == "STONE": j = np.maximum(line(x + 128 * ((y // (h / 4)).astype(int) % 2), 256, 2), line(y, h / 4, 2)); a = (.90 + .10 * (mid - .5) + .12 * (fine - .5)) * (1 - .28 * j); return grey(a), .5 * fine - .7 * j + .3, .84 * one, 0
    if k == "TILE": c = (x % 64) / 64; r = (y % 32) / 32; t = np.sin(math.pi * c); g = np.random.default_rng(6).random((4, 32))[(y // 32) % 4, (x // 64) % 32]; return ramp(.25 + .5 * g + .3 * (t - .5), (128, 62, 40), (186, 98, 64), (216, 136, 92)) * (.6 + .4 * r)[..., None], t + .5 * r, .78 * one, 0
    if k == "CHECK":                                    # the colonnade drums: brick laid in a chequer of dark, orange and buff squares
        cy, cx = (y // 20).astype(int), (x // 32).astype(int); g = np.random.default_rng(8).random((16, 64))[cy % 16, cx % 64]; j = np.maximum(line(x, 32, 1.6), line(y, 20, 1.4)); a = ramp(np.clip(.18 + .64 * ((cx + cy) % 2) + .5 * (g - .5), 0, 1), (112, 66, 50), (168, 104, 70), (206, 150, 106)) * (.9 + .2 * fine)[..., None]; return a * (1 - .35 * j[..., None]), .6 - .6 * j + .2 * fine, .85 * one, 0
    a = (.72 + .10 * (mid - .5) + .16 * (fine - .5)) * (1 - .22 * np.clip(y / h * 2 - 1.1, 0, 1)); return np.dstack([a, a * .985, a * .95]), .5 * fine + .3 * mid, .92 * one, 0      # PLINTH


def ground_band(k, h, hm, wm):
    n = lambda b=1.0, lo=0, hi=1e9, s=0: noise(h, N, hm, wm, b, lo, hi, seed=300 + 13 * s + ord(k[0]) + len(k)); fine, mid = n(.25, 5, s=1), n(1.3, .06, s=2); y, x = np.mgrid[0:h, 0:N]; one = np.ones((h, N))
    if k == "WMEM": lap = line(x, 64, 1.2); a = .86 + .05 * (mid - .5) + .05 * (fine - .5) - .10 * lap - .10 * np.clip((n(1.4, .05, 1, 3) - .62) * 4, 0, 1); return np.dstack([a, a, a * .99]), .2 * fine + .5 * lap, .58 + .1 * mid, 0
    if k == "GRAV": lap = line(y, 44, 1.2); a = .145 + .10 * (fine - .5) + .09 * (mid - .5) + .03 * lap; return np.dstack([a, a * .985, a * .95]), fine + .4 * lap, .94 * one, 0
    if k == "TANR": lap = line(x, N / 24, 1.3); a = .56 + .10 * (fine - .5) + .12 * (mid - .5) - .08 * lap; return np.dstack([a, a * .93, a * .81]), .6 * fine + .4 * lap, .92 * one, 0
    if k == "SEAM": r = np.clip(1 - np.abs(x % 25.6 - 12.8) / 2.0, 0, 1); a = .84 + .10 * (mid - .5) + .10 * r - .22 * np.clip(1 - np.abs(x % 25.6 - 16.5) / 2, 0, 1); return np.dstack([a] * 3), r, .40 + .12 * mid, .5
    if k == "DECK":                                     # parking deck: pours, tyre lanes, oil
        j = np.maximum(line(x, N / 12, 1.3), line(y, h / 2, 1.2)); oil = np.clip((n(1.0, .25, 1.6, 4) - .68) * 4, 0, 1); a = .47 + .07 * (fine - .5) + .13 * (mid - .5) - .06 * oil - .10 * j; return np.dstack([a, a * .975, a * .92]), .4 * fine - .6 * j, .88 * one, 0
    if k == "STALL":                                    # 20 bays, 2.6 m each
        ln = line(x, N / 20, 2.4) * (.55 + .5 * np.clip(fine + .1, 0, 1)); oil = np.clip((n(1.0, .25, 1.6, 4) - .58) * 3, 0, 1); a = .46 + .07 * (fine - .5) + .10 * (mid - .5) - .07 * oil; a = a * (1 - ln) + .88 * ln; return np.dstack([a, a * .98, a * (.93 + .05 * ln)]), .4 * fine, .86 * one, 0
    if k == "ASPH": a = .20 + .11 * (fine - .5) + .07 * (mid - .5); return np.dstack([a, a, a * 1.02]), fine, .92 * one, 0
    if k == "CONC": j = np.maximum(line(x, 64, 1.3), line(y, h / 4, 1.2)); a = .60 + .10 * (mid - .5) + .10 * (fine - .5) - .18 * j; return np.dstack([a, a * .97, a * .91]), .4 * fine - .8 * j, .9 * one, 0
    t = np.clip(.5 + 1.5 * (n(.15, 5, 30, 5) - .5) + 1.0 * (n(.8, 1, 6, 6) - .5), 0, 1); return ramp(t, (22, 34, 16), (48, 74, 32), (78, 108, 48), (118, 142, 72)), t, .9 * one, 0      # HEDGE


def sheet(mat, fn, ks):
    al, nr, om = np.full((N, N, 3), .5), np.zeros((N, N, 3)), np.ones((N, N, 3)); nr[:] = (.5, .5, 1); bands, rows = SHEETS[mat]
    for k, b in bands.items(): h, hm, wm = b[:3]; t = fn(k, h, hm, wm); q = slice(*rows[k]); al[q], nr[q], om[q] = pack(t[0], t[1], t[2] * np.ones((h, N)), t[3] * np.ones((h, N)), ks.get(k, 1.4))
    return al, nr, om


# ------------------------------------------------------------------------------------------------ signs, pad, lit rooms
def cross(w, h, cx, cy, size, arm=.30, tall=1.0, up=.0):
    """Cross as a mask; `up` lifts the crossbar for a Latin cross."""
    yy, xx = np.mgrid[0:h, 0:w] + .5; a = size * arm / 2; v = (np.abs(xx - cx) < a) & (np.abs(yy - cy) < size * tall / 2); u = (np.abs(yy - cy + up * size) < a) & (np.abs(xx - cx) < size * (.5 if not up else .36)); return (v | u).astype(float)


def room_picture(s, back, floor, ceil, vx=.5, vy=.45, dx=.17, dy=.20):
    """Lit room in one-point perspective: back wall, side walls, tiled floor, ceiling with light panels."""
    W, H = s.w, s.ht; yy, xx = np.mgrid[0:H, 0:W] + .5; u, v = xx / W - vx, yy / H - vy; a, b = np.abs(u) / dx, np.abs(v) / dy; d = np.maximum(np.maximum(a, b), 1.0); m = np.where(d <= 1, 0, np.where(a >= b, 1, np.where(v > 0, 2, 3)))
    C = np.array([back, tuple(c * .86 for c in back), floor, ceil], float) / 255; A = C[m] * (.84 + .16 * (1 - 1 / d))[..., None]; lat, dep = u / dx / d, 4 / d                  # position across the room, and distance from the viewer
    A[(m == 3) & (np.abs(np.abs(lat) - .5) < .16) & (np.abs((dep * 2) % 1 - .5) < .27)] = (1, 1, .97); A[(m == 2) & ((np.abs((lat * 5) % 1 - .5) > .475) | (np.abs((dep * 3) % 1 - .5) > .46))] *= .88; A[(m == 1) & (np.abs(v / dy / d - .55) < .05)] *= .72; s.A[:] = np.clip(A, 0, 1); s.M[:] = s.A * .80


def figure(s, x, y, h, top, legs=(40, 50, 70)):
    """Standing person, y at the feet."""
    s.rect(x - h * .075, y - h * .48, h * .065, h * .48, legs, .5); s.rect(x + h * .01, y - h * .48, h * .065, h * .48, legs, .5); s.rect(x - h * .115, y - h * .84, h * .23, h * .40, top, .65); s.ball(x, y - h * .92, h * .065, h * .08, (196, 150, 122), .6)


def tex_signage():
    s = Sheet(SREG); alpha = np.ones((N, N))

    def cut(reg, m): x, y, w, h = SREG[reg]; alpha[y:y + h, x:x + w] = m
    # --- helipad paint: grey and white rings, yellow ring, white cross, red H
    s.use("PAD", (238, 238, 232)); w = s.w; c = w / 2; m = c / PAD_R; ring = lambda r, t: np.clip(s.disc(c, c, (r + t / 2) * m) - s.disc(c, c, (r - t / 2) * m), 0, 1); R1, R2, R3, X = ring(PAD_R - .35, .22), ring(PAD_R - 2.7, .42), ring(7.8, .42), cross(w, w, c, c, 9.6 * m, .36)
    s.paint(R1, (150, 152, 152)); s.paint(R3, (226, 178, 40)); H = s.text("sans", "H", c - 1.35 * m, c - 1.45 * m, 2.7 * m, 2.9 * m, 0, False) * X; s.paint(H, (196, 34, 34)); s.M[:] = s.A * .16; g = np.random.default_rng(34).random((w, w)); cut("PAD", np.maximum.reduce([R1, R2, R3, X]) * np.clip(.62 + blur(g, 1.5) * .7, 0, 1))

    # --- wall lettering. White faces as in the photographs; the brief's blue glows as a halo behind them after dark
    def letters(reg, rows, halo, glow, face=(250, 250, 250)):
        s.use(reg, (24, 74, 150)); M = np.maximum.reduce([f() for f in rows]); d = np.clip(blur(M, 2.2) * 3.2, 0, 1); s.M[:] = np.array([.05, .36, 1.0]) * .95 if halo else 0; s.paint(M, face, glow); s.H[:] = M; s.R[:] = .35; cut(reg, np.maximum(M, d > .5) if halo else M)
    letters("LOGO", [lambda: cross(s.w, s.ht, 116, 190, 300, .22, 1.0, .18), lambda: s.text("sans", "PROVIDENCE", 250, 30, 880, 128, .01, False), lambda: s.text("sans", "Portland", 250, 178, 420, 84, .01), lambda: s.text("sans", "Medical Center", 250, 274, 700, 88, .01)], True, .62)
    letters("FRANZ", [lambda: s.text("sans", "ROBERT W. FRANZ CANCER CENTER", 12, 12, s.w - 24, 70, .05)], True, .6); letters("CHILES", [lambda: s.text("serif", "EARLE A. CHILES", 8, 8, 430, 48, .04), lambda: s.text("serif", "RESEARCH INSTITUTE", 8, 70, 540, 48, .04)], False, .12, (214, 210, 202)); letters("PAVE", [lambda: s.text("narrow", "AMBULANCE", 8, 8, s.w - 16, s.ht - 16, .03, False)], False, .05, (236, 234, 224))
    # --- red light boxes
    for reg, t, q in (("EMERG", "EMERGENCY", (60, 24, -120, 112, .04)), ("AMBO", "EMERGENCY \u2014 AMBULANCE ONLY", (30, 26, -60, 76, .01))):
        s.use(reg, (206, 18, 24), 1.0); s.M[:] *= (1.05 - .5 * np.abs(np.mgrid[0:s.ht, 0:s.w][0] / s.ht - .5))[..., None]; s.paint(s.text("sans", t, q[0], q[1], s.w + q[2], q[3], q[4], False), (255, 252, 246), 1.0)
        for r in ((0, 0, s.w, 5), (0, s.ht - 5, s.w, 5), (0, 0, 5, s.ht), (s.w - 5, 0, 5, s.ht)): s.rect(*r, (40, 12, 14), .05)
    # --- emergency reception
    s.use("RECEPT"); room_picture(s, (224, 218, 202), (176, 166, 148), (238, 236, 228), .5, .44, .36, .26); s.rect(330, 72, 364, 32, (22, 74, 142), .8); s.paint(s.text("sans", "EMERGENCY REGISTRATION", 345, 77, 334, 22, .02), (250, 250, 250), .95)
    for x in (380, 520, 640): figure(s, x, 232, 120, (52, 110, 150) if x != 520 else (230, 232, 230)); s.rect(x + 16, 150, 34, 26, (30, 34, 40), .3)
    s.rect(300, 180, 424, 84, (132, 94, 62), .55); s.rect(292, 176, 440, 7, (232, 226, 210), .85)
    for i in range(5):
        for x in (34 + i * 42, 790 + i * 42): s.rect(x, 262, 34, 30, (44, 92, 104), .5); s.rect(x, 290, 34, 14, (36, 76, 88), .45); s.rect(x + 3, 304, 4, 22, (70, 72, 74), .3); s.rect(x + 27, 304, 4, 22, (70, 72, 74), .3)
    figure(s, 250, 346, 170, (150, 60, 50)); figure(s, 760, 340, 165, (70, 96, 60)); s.rect(40, 120, 70, 48, (26, 40, 60), .9); s.rect(914, 120, 70, 48, (60, 110, 130), .9)
    # --- trauma corridor: crash doors, a gurney, a nurse
    s.use("CORR"); room_picture(s, (196, 206, 204), (170, 176, 174), (240, 242, 240)); s.rect(446, 122, 62, 126, (150, 160, 164), .6); s.rect(514, 122, 62, 126, (150, 160, 164), .6); s.rect(470, 140, 22, 30, (70, 84, 92), .5); s.rect(532, 140, 22, 30, (70, 84, 92), .5); s.rect(440, 100, 142, 18, (196, 24, 28), 1.0); s.paint(s.text("sans", "TRAUMA", 470, 103, 82, 12, .05), (255, 255, 255), 1.0)
    s.rect(612, 262, 210, 18, (232, 236, 238), .8); s.rect(612, 280, 210, 8, (60, 108, 150), .6); s.rect(600, 236, 20, 40, (232, 236, 238), .75)
    for x in (630, 802): s.rect(x - 2, 288, 5, 44, (120, 124, 128), .4); s.ball(x, 336, 8, 8, (30, 30, 32), .2)
    figure(s, 860, 350, 196, (40, 120, 140), (40, 120, 140)); figure(s, 360, 310, 150, (222, 226, 226)); s.rect(150, 130, 46, 70, (206, 60, 50), .6); s.rect(60, 150, 50, 60, (232, 232, 224), .7)
    # --- monument, doors, freight door, stair and tower windows
    s.use("MONU", (26, 82, 150), .30); W, H = s.w, s.ht; s.rect(0, H - 88, W, 88, (78, 158, 96), .35); s.paint(cross(W, H, 118, 180, 230, .22, 1.0, .18), (252, 252, 252), .9); s.paint(s.text("sans", "PROVIDENCE", 240, 70, 744, 108, .02), (252, 252, 252), .9); s.paint(s.text("sans", "Portland Medical Center", 240, 222, 744, 72, .01), (236, 244, 252), .8); s.paint(s.text("sans", "4805 NE GLISAN ST", 40, H - 66, W - 80, 44, .05), (252, 252, 252), .8)
    s.use("DOORS", (34, 36, 40), .02); W, H = s.w, s.ht
    for i, x in enumerate((14, 122, 230, 338)): s.rect(x, 84, 96, H - 92, (196, 206, 204), .62); s.rect(x, 84, 96, 60, (244, 240, 226), .95); s.rect(x, H - 130, 96, 122, (128, 122, 112), .42); s.rect(x + (78 if i % 2 == 0 else 10), 240, 6, 90, (222, 224, 226), .5)
    figure(s, 186, H - 30, 250, (54, 116, 150))
    for x in (110, 218, 326): s.rect(x, 84, 12, H - 84, (38, 40, 44), .03)
    s.rect(0, 0, W, 72, (206, 18, 24), .95); s.paint(s.text("sans", "ENTRANCE", 60, 16, W - 120, 42, .06), (255, 255, 255), 1.0); s.use("ROLLUP", (168, 172, 174))
    for y in range(0, s.ht, 28): s.rect(0, y, s.w, 5, (112, 116, 120), 0, .1)

    def lights(reg, nx, ny, frame, seed):
        s.use(reg, frame); g = np.random.default_rng(seed); cw, ch = s.w / nx, s.ht / ny; s.R[:] = .3
        for i in range(nx):
            for j in range(ny): on = g.random() < .6; b = .55 + .4 * g.random(); s.rect(i * cw + 4, j * ch + 4, cw - 7, ch - 7, tuple(int(c * b) for c in ((244, 222, 176) if on else (76, 92, 106))), .75 if on else 0, .2)
    lights("STAIRWIN", 3, 12, (54, 56, 58), 1); lights("TALLWIN", 12, 4, (206, 196, 176), 2)
    for x in (s.w / 3, 2 * s.w / 3): s.rect(x - 9, 0, 18, s.ht, (206, 196, 176), 0, .9)
    for i in range(4):                                  # office windows of the main block: dark frame, three lights, blinds
        s.use(f"PWIN{i}", (38, 36, 36)); g = np.random.default_rng(20 + i); on = i != 2; s.R[:] = .2; base = np.array([(250, 236, 200), (236, 240, 236), (70, 78, 84), (252, 226, 180)][i], float) / 255 * (.55 + .4 * np.linspace(1, 0, 184)[:, None, None])
        for k in range(3):
            x = 8 + k * 82; q = (slice(8, 192), slice(x, x + 76)); s.A[q] = base * (.75 if on else 1); s.M[q] = base * .75 if on else 0; s.rect(x, 8, 76, int(30 + 50 * g.random()), (214, 208, 192) if on else (120, 120, 114), .55 if on else 0)
            if on and g.random() < .7: s.rect(x + 12, 130, 50, 62, (60, 54, 50), .12); s.rect(x + 20, 108, 26, 22, (30, 40, 56), .3)
    # --- flags
    s.use("FLAG_US", (190, 28, 44), .12); W, H = s.w, s.ht
    for i in range(6): s.rect(0, H * (2 * i + 1) / 13, W, H / 13, (240, 238, 232), .12)
    s.rect(0, 0, W * .4, H * 7 / 13, (34, 42, 92), .1)
    for i in range(6):
        for j in range(5): s.ball(W * .4 * (i + .6) / 6.1, H * 7 / 13 * (j + .6) / 5.2, 4, 4, (244, 244, 244), .12)
    s.use("FLAG_OR", (20, 40, 92), .12); gold = (228, 184, 60); s.paint(s.text("sans", "STATE OF OREGON", 60, 12, W - 120, 26, .05), gold, .15); s.paint(s.text("sans", "1859", 130, 162, 92, 26, .08), gold, .15); s.paint(np.clip(s.disc(W / 2, 100, 46, 54) - s.disc(W / 2, 100, 40, 48), 0, 1), gold, .15); s.paint(s.disc(W / 2, 88, 22, 14), gold, .15); s.rect(W / 2 - 28, 108, 56, 7, gold, .15)
    al, nr, om = pack(s.a, s.h, s.r, np.zeros((N, N)), .8, .30); al, em = al.copy(), np.clip(s.e, 0, 1)
    for k, c in {"white": (255, 252, 240), "warm": (255, 220, 160), "amber": (255, 170, 40), "red": (255, 34, 26), "green": (40, 255, 110), "blue": (50, 130, 255), "black": (12, 12, 14)}.items(): i = SWATCH[k]; q = (slice(SW_Y, SW_Y + 64), slice(i * 64, i * 64 + 64)); al[q] = np.array(c) / 255; em[q] = np.array(c) / 255 if k != "black" else 0
    return np.dstack([al, np.clip(alpha, 0, 1)]), nr, om, em


def textures():
    """Material -> (albedo, normal, ORM[, emission]), one sheet at a time to spare the 16 GB machine. The signage albedo carries alpha."""
    yield "PV_Brick", tex_brick(); yield "PV_FacadeWindow", tex_facade(); yield "PV_Trim", sheet("PV_Trim", trim_band, {"PANEL": .9, "METAL": .4, "PAINT": .4, "LOUVER": 2.4, "CHECK": 2.0, "TILE": 3.0}); yield "PV_RoofGround", sheet("PV_RoofGround", ground_band, {"HEDGE": 4.0, "SEAM": 2.4, "WMEM": .7}); yield "PV_Signage", tex_signage()


# ------------------------------------------------------------------------------------------------ Blender: materials, objects, export
GLASS = {"PV_GlassClear": ((.050, .066, .070), .26, .05)}
EMIT = {"PV_FacadeWindow": 1.1, "PV_Signage": 2.0}


def load_img(tmp, name, a, data):
    """Write the PNG to disk, load it, reload it from disk, then pack: generated buffers can embed black in 5.3."""
    p = tmp / f"{name}.png"; write_png(p, a); im = bpy.data.images.load(str(p)); im.name = name; im.colorspace_settings.name = "Non-Color" if data else "sRGB"; im.reload(); im.pack(); return im


def make_materials(tmp):
    mats = {}

    def new(name): m = bpy.data.materials.new(name); m.use_nodes = True; mats[name] = m; return m, m.node_tree, m.node_tree.nodes["Principled BSDF"]
    for name, (c, a, r) in GLASS.items():
        m, _, bs = new(name); bs.inputs["Base Color"].default_value = (*c, 1); bs.inputs["Alpha"].default_value = a; bs.inputs["Roughness"].default_value = r
        if hasattr(m, "surface_render_method"): m.surface_render_method = "BLENDED"
    for name, t in textures():
        m, nt, bs = new(name); L = nt.links.new

        def node(kind, k, data): q = nt.nodes.new("ShaderNodeTexImage"); q.image = load_img(tmp, f"{name}_{kind}", t[k], data); return q
        vc = nt.nodes.new("ShaderNodeVertexColor"); vc.layer_name = "Color"; mx = nt.nodes.new("ShaderNodeMix"); mx.data_type = "RGBA"; mx.blend_type = "MULTIPLY"; mx.inputs[0].default_value = 1.0
        al = node("albedo", 0, False); L(al.outputs["Color"], mx.inputs[6]); L(vc.outputs["Color"], mx.inputs[7]); L(mx.outputs[2], bs.inputs["Base Color"])
        if t[0].shape[2] == 4: L(al.outputs["Alpha"], bs.inputs["Alpha"])
        nm = nt.nodes.new("ShaderNodeNormalMap"); L(node("normal", 1, True).outputs["Color"], nm.inputs["Color"]); L(nm.outputs["Normal"], bs.inputs["Normal"])
        sp = nt.nodes.new("ShaderNodeSeparateColor"); L(node("orm", 2, True).outputs["Color"], sp.inputs[0]); L(sp.outputs[1], bs.inputs["Roughness"]); L(sp.outputs[2], bs.inputs["Metallic"])
        if len(t) > 3: L(node("emission", 3, False).outputs["Color"], bs.inputs["Emission Color"]); bs.inputs["Emission Strength"].default_value = EMIT[name]
    return mats


def to_objects(mats):
    sc = bpy.context.scene.collection; TO_B = Matrix(((1, 0, 0), (0, 0, -1), (0, 1, 0)))
    for name in sorted({k[0] for k in BUCKETS}):
        keys = [k for k in BUCKETS if k[0] == name]; v, f, uv, c, s, mi = [], [], [], [], [], []
        for n, k in enumerate(keys): b = BUCKETS[k]; o = len(v); v += b.v; f += [tuple(i + o for i in q) for q in b.f]; uv += b.uv; c += b.c; s += b.s; mi += [n] * len(b.f)
        me = bpy.data.meshes.new(name); me.from_pydata([(p[0], -p[2], p[1]) for p in v], [], f)
        for k in keys: me.materials.append(mats[k[1]])
        me.polygons.foreach_set("material_index", mi); me.polygons.foreach_set("use_smooth", s); li = np.empty(len(me.loops), np.int32); me.loops.foreach_get("vertex_index", li)
        me.uv_layers.new(name="UVMap").data.foreach_set("uv", np.array(uv, np.float32)[li].ravel()); ca = me.color_attributes.new("Color", "FLOAT_COLOR", "POINT"); ca.data.foreach_set("color", np.array(c, np.float32).ravel()); me.color_attributes.active_color = ca
        me.update(); sc.objects.link(bpy.data.objects.new(name, me))
    root = bpy.data.objects.new(MARKERS, None); sc.objects.link(root)
    for n, p, R, sca in MARK:
        e = bpy.data.objects.new(n, None); sc.objects.link(e); e.parent = root; r = TO_B @ Matrix(R.tolist()) @ TO_B.transposed(); e.matrix_world = Matrix.Translation(TO_B @ Vector(p)) @ r.to_4x4() @ Matrix.Diagonal((sca[0], sca[2], sca[1], 1))


def patch_glb(path):
    """Set outright the material flags the exporter guesses at, and share each ORM map as occlusion."""
    b = path.read_bytes(); n = struct.unpack_from("<I", b, 12)[0]; j = json.loads(b[20:20 + n]); rest = b[20 + n:]
    for m in j["materials"]:
        k = m["name"]; m.pop("alphaCutoff", None); m["alphaMode"] = "BLEND" if k in GLASS else "MASK" if k == "PV_Signage" else "OPAQUE"; m["doubleSided"] = k in GLASS; t = m["pbrMetallicRoughness"].get("metallicRoughnessTexture")
        if k == "PV_Signage": m["alphaCutoff"] = .5
        if t: m["occlusionTexture"] = {"index": t["index"]}
    s = json.dumps(j, separators=(",", ":")).encode(); s += b" " * (-len(s) % 4); path.write_bytes(struct.pack("<4sII", b"glTF", 2, 20 + len(s) + len(rest)) + struct.pack("<I4s", len(s), b"JSON") + s + rest)


# ------------------------------------------------------------------------------------------------ checks
MARKERS = "ProvidenceHospital_Markers"
OBJECTS = tuple(f"Providence_{k}" for k in ("West1941", "SouthFront", "Tower", "Ward1950", "Garages", "Offices", "Site", "Signage"))
KINDS = {"BOX_": 60, "FLOOR_": 40, "POLE_": 20, "BOLLARD_": 6, "PROP_": 5}
# For portland_v16_hero_landmarks.gd: Rect2(x, z, width, depth) over the old extruded shells
SHELL_CUTS = {"west campus": (592.3, -2004.9, 153.2, 198.8), "link to the 47th Ave garage": (651.0, -2012.9, 13.1, 8.0), "its far wall, inside that garage": (651.4, -2014.4, 14.2, .36), "north garage": (745.5, -1971.6, 80.1, 130.0), "east garage and wing": (825.6, -1914.8, 101.1, 73.2), "office buildings": (777.8, -1841.6, 130.3, 55.0)}
OLD_OBBS = ((759.9, -1909.8), (842.9, -1813.1))         # centres of both records in sim_v4_instances.json "building_obbs"


def check_geometry():
    """Everything that can be proved without Blender. Returns the triangle count."""
    tris, stats, mats, seen, dup = 0, {}, {}, set(), 0; lo, hi = np.full(3, 1e9), np.full(3, -1e9)
    for (o, m), b in BUCKETS.items():
        v = np.array(b.v); assert np.isfinite(v).all() and np.isfinite(np.array(b.uv)).all(), (o, m); assert len(b.v) == len(b.uv) == len(b.c) and len(b.f) == len(b.s), (o, m)
        t = sum(len(f) - 2 for f in b.f); tris += t; stats[o] = stats.get(o, 0) + t; mats[m] = mats.get(m, 0) + t; lo, hi = np.minimum(lo, v.min(0)), np.maximum(hi, v.max(0)); assert min(np.linalg.norm(normal([v[i] for i in f])) for f in b.f) > 1e-7, (o, m, "degenerate face")
        if m not in ("PV_Brick", *GLASS): vv = np.array(b.uv)[:, 1]; assert vv.min() >= -1e-6 and vv.max() <= 1 + 1e-6, (o, m, "v leaves the sheet", vv.min(), vv.max())
        for f in b.f:
            n = normal([v[i] for i in f]); k = (tuple(sorted(tuple(v[i].round(4)) for i in f)), tuple(np.sign(n.round(5)))); dup += k in seen; seen.add(k)
    kinds = {k: sum(m[0].startswith(k) for m in MARK) for k in KINDS}
    print(f"survey X {X0:.2f} .. {X1:.2f}  Z {Z0:.2f} .. {Z1:.2f}, lowest ground {DEM_MIN:.2f}, skirt {Y_SKIRT:.2f} ({DEM_MIN - Y_SKIRT:.2f} m below it)"); print("triangles", stats, "total", tris); print("by material", mats); print("markers", len(MARK), kinds); print("bounds", lo.round(3), hi.round(3)); print(f"duplicate faces {dup}, degenerate faces 0")
    assert dup == 0, "duplicate faces"; assert set(stats) == set(OBJECTS) and set(mats) == set(MATS), (stats, mats); check_bounds(lo, hi); check_plan(); check_street(); check_markers(); check_cuts()
    assert sum(kinds.values()) == len(MARK) and all(kinds[k] >= n for k, n in KINDS.items()), kinds; assert MIN_TRIS <= tris <= MAX_TRIS, f"{tris} triangles"; return tris


def check_bounds(lo, hi):
    """Walls stay on the survey; copings, sunshades and entrance canopies may reach a little past it."""
    for got, a, b, what in ((lo[0], X0 - .5, X0 + .1, "west"), (hi[0], X1 - .1, X1 + .5, "east"), (lo[2], Z0 - .5, Z0 + .5, "north"), (hi[2], Z1 - .1, Z1 + 1.5, "south"), (lo[1], Y_SKIRT - .01, Y_SKIRT + .01, "foundation"), (hi[1], 108.5, 114.5, "top of the tower")): assert a <= got <= b, f"{what}: {got:.3f} outside {a:.3f} .. {b:.3f}"
    assert DEM_MIN - Y_SKIRT >= 1.30 and abs(X0 - 592.8) < .1 and abs(X1 - 926.2) < .1 and abs(Z0 + 2014.3) < .1 and abs(Z1 + 1787.0) < .1, "the survey moved"


def check_plan():
    """The blocks together must be the surveyed footprint: same ground covered, courtyards left open, nothing hanging over the slope."""
    hit = miss = extra = 0; own = list(OWN.values())
    for x in np.arange(X0 - 3, X1 + 3, 1.0):
        for z in np.arange(Z0 - 3, Z1 + 3, 1.0): s = any(inside(x, z, r[0]) and not any(inside(x, z, h) for h in r[1:]) for r in own); b = any(inside(x, z, m.pts) for m in MASSES); hit += s and b; miss += s and not b; extra += b and not s
    print(f"plan against survey: {100 * hit / (hit + miss):.1f} % of the footprint is built on, {100 * extra / (hit + miss):.1f} % lies outside it"); assert hit / (hit + miss) > .97 and extra / (hit + miss) < .03
    low = min(dem(a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t) for m in MASSES for a, b in zip(m.pts, m.pts[1:] + m.pts[:1]) for t in np.linspace(0, 1, 9)); print(f"lowest ground under any block's walls {low:.2f}: skirt {low - Y_SKIRT:.2f} m below it"); assert low - Y_SKIRT >= 1.30, "a wall is not buried deep enough"


def check_street():
    """Nothing near NE 47th Ave (centre x 574) or NE Glisan St (centre z -1763.5), and no part of ours inside a neighbour, except where the county's
    own outlines overlap: the glass link is drawn 1.2 m into the 47th Ave garage it plugs into, and its coping laps 0.3 m further."""
    ours = lambda x, z: any(inside(x + i, z + j, r[0]) for r in OWN.values() for i in (-.3, 0, .3) for j in (-.3, 0, .3))
    for (o, m), b in BUCKETS.items():
        v = np.array(b.v); assert v[:, 0].min() > 586 and v[:, 2].max() < -1781.5, (o, m, "reaches the street", v[:, 0].min(), v[:, 2].max())
        for k, rings in OTHERS.items(): bad = [p.round(2).tolist() for p in v for r in rings if inside(p[0], p[2], r) and not ours(p[0], p[2])]; assert not bad, (o, m, k, len(bad), bad[0])


def floor_at(x, z, top):
    """Highest FLOOR collider under `top` at a point."""
    y = -1e9
    for n, p, R, s in MARK:
        if n.startswith("FLOOR"):
            up = R[:, 1]; h = p[1] + (s[1] / 2 - ((x - p[0]) * up[0] + (z - p[2]) * up[2])) / up[1]; l = np.abs(R.T @ (V(x, h, z) - np.array(p))) - np.array(s) / 2
            if max(l) < 1e-5 and h < top: y = max(y, h)
    return y


def check_markers():
    """Colliders are unsheared boxes, the pad can be walked on, and an ambulance can drive in off the loop, pass the trauma doors and leave."""
    for n, p, R, s in MARK: assert np.allclose(R.T @ R, np.eye(3), atol=1e-6) and np.linalg.det(R) > .999 and min(s) > .01, n

    def clear(x, z, yaw, L=6.9, Wd=2.5, H=2.9):         # the vehicle as a grid of points, mirrors and roof lights included
        y = drive_y(x, z); c, s = math.cos(yaw), math.sin(yaw); g = np.array([(x + a * c - b * s, y + h, z + a * s + b * c) for a in np.linspace(-L / 2, L / 2, 14) for b in np.linspace(-Wd / 2, Wd / 2, 6) for h in (.5, 1.3, 2.1, H)])
        for n, p, R, k in MARK:
            o = np.array(p) + UP * (k[1] / 2 if n.startswith(("POLE", "BOLL")) else 0)
            if (np.abs((g - o) @ R) < np.array(k) / 2).all(1).any(): return n
    for p in ROUTE: n = clear(*p); assert n is None, f"{n} blocks the ambulance at {p[0]:.1f}, {p[1]:.1f}, heading {math.degrees(p[2]):.0f}"
    gap = min(b[0] - a[0] for a, b in zip(COLS, COLS[1:])) - 1.9; room = Y_SOF - max(drive_y(x, -1850) for x in (674, 702)); y = floor_at(*PAD_C, 80); assert abs(y - PAD_Y) < .05, ("the helipad has no floor", y)
    print(f"ambulance bay clear along {len(ROUTE)} poses: {gap:.2f} m between columns, {room:.1f} m under the soffit; helipad floor {y:.2f}")


def _route():
    """Drive in from the east end of the loop, turn in between the last two columns, along the aisle past the trauma doors, and out at the west end."""
    P = [(735.0, -1837.6), (712.0, -1838.0)]; mid = [(a[0] + b[0]) / 2 for a, b in zip(COLS, COLS[1:])]; leg = lambda a, b, yaw: [(a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, yaw) for t in np.linspace(0, 1, max(2, int(math.dist(a, b) / .7)))]; h = math.pi / 2
    return leg(*P, math.pi) + leg((mid[3], -1839.0), (mid[3], -1850.4), h) + leg((697.5, -1850.4), (679.5, -1850.4), math.pi) + leg((mid[1], -1850.4), (mid[1], -1839.0), h)


ROUTE = _route()


def check_cuts():
    """Every old wall goes, no neighbour loses one. The runtime drops a triangle when its centre lies in a rectangle."""
    cuts = list(SHELL_CUTS.values()); hit = lambda x, z: any(a <= x <= a + w and b <= z <= b + d for a, b, w, d in cuts); at = lambda p, q, t: (p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t)
    left = [tuple(round(float(c), 1) for c in at(p, q, t)) for rings in OWN.values() for r in rings for p, q in zip(r, r[1:] + r[:1]) for t in (1 / 3, 2 / 3) if not hit(*at(p, q, t))]
    for k, rings in OTHERS.items():
        for r in rings:
            for p, q in zip(r, r[1:] + r[:1]): assert not any(hit(*at(p, q, t)) for t in (1 / 3, 1 / 2, 2 / 3)), f"a shell_cut reaches {k} at {p}"
    print("shell_cuts: [" + ", ".join("Rect2(%.2f, %.2f, %.2f, %.2f)" % c for c in cuts) + "]"); print("old_obbs: [" + ", ".join("Vector2(%.1f, %.1f)" % c for c in OLD_OBBS) + "]"); assert not left, ("old walls left standing", left)


def verify_glb(path):
    """Reopen the exported file: nodes, markers, bounds, budget, materials, and every packed texture decoded and looked at."""
    data = path.read_bytes(); n = struct.unpack_from("<I", data, 12)[0]; g = json.loads(data[20:20 + n]); blob = data[28 + n:]; tris, lo, hi = 0, np.full(3, 1e9), np.full(3, -1e9); names = {q["name"]: q for q in g["nodes"]}
    for q in (*OBJECTS, MARKERS): assert q in names, f"missing node {q}"
    kids = [g["nodes"][i]["name"] for i in names[MARKERS]["children"]]; assert len(kids) == len(MARK) and all(sum(k.startswith(p) for k in kids) >= c for p, c in KINDS.items())
    for m in g["meshes"]:
        for p in m["primitives"]:
            a = g["accessors"][p["attributes"]["POSITION"]]; tris += g["accessors"][p["indices"]]["count"] // 3; lo, hi = np.minimum(lo, a["min"]), np.maximum(hi, a["max"]); mat = g["materials"][p["material"]]["name"]; assert "TEXCOORD_0" in p["attributes"] and ("COLOR_0" in p["attributes"] or mat in GLASS), mat
    check_bounds(lo, hi); assert MIN_TRIS <= tris <= MAX_TRIS, tris; mats = {m["name"]: m for m in g["materials"]}; assert set(mats) == set(MATS), sorted(mats); assert mats["PV_GlassClear"]["alphaMode"] == "BLEND" and mats["PV_Signage"]["alphaMode"] == "MASK"
    for k, m in mats.items():
        if k not in GLASS: assert "baseColorTexture" in m["pbrMetallicRoughness"] and "metallicRoughnessTexture" in m["pbrMetallicRoughness"] and "normalTexture" in m and "occlusionTexture" in m, f"{k} lost a map"
    for k in EMIT: assert "emissiveTexture" in mats[k], k
    assert len(g["images"]) == 17, len(g["images"]); tmp = Path(tempfile.mkdtemp(prefix="providence_verify_"))
    try:
        for i, im in enumerate(g["images"]):
            bv = g["bufferViews"][im["bufferView"]]; raw = blob[bv.get("byteOffset", 0):bv.get("byteOffset", 0) + bv["byteLength"]]; assert raw[:8] == b"\x89PNG\r\n\x1a\n", im.get("name"); p = tmp / f"{i}.png"; p.write_bytes(raw); q = bpy.data.images.load(str(p)); q.colorspace_settings.name = "Non-Color"; a = np.empty(len(q.pixels), np.float32); q.pixels.foreach_get(a); a = a.reshape(-1, q.channels)[:, :3]
            print(f"  PNG {im.get('name', i):<28} {q.size[0]}x{q.size[1]}  max {a.max() * 255:.0f}  mean {a.mean() * 255:.0f}  {len(raw) / 1e6:.2f} MB"); assert tuple(q.size) == (N, N) and a.max() > .5 and a.std() > .005, f"{im.get('name')} is black, flat or the wrong size"; bpy.data.images.remove(q)
    finally: shutil.rmtree(tmp, ignore_errors=True)
    print(f"RESULT {path.name}: {tris} tris, {len(mats)} materials, {len(g['images'])} PNGs, {len(kids)} markers, {len(data) / 1e6:.1f} MB, bounds {lo.round(2)} .. {hi.round(2)}")


# ------------------------------------------------------------------------------------------------ inspection sheet
VIEWS = [("glisan_front", (728.0, 62.6, -1797.0), (692.0, 65.5, -1850.0), 24, True), ("north_west_aerial", (560.0, 190.0, -2150.0), (735.0, 62.0, -1900.0), 30, True),      # name, eye, target, lens, daylight
         ("dusk_emergency_canopy", (695.0, 59.9, -1817.0), (678.0, 62.6, -1850.0), 22, False), ("dusk_helipad_and_tower", (852.0, 86.0, -1966.0), (772.0, 76.0, -1922.0), 24, False)]


def studio_ground():
    """Streets, lots and lawn for the render only: small quads draped just under the DEM."""
    def kind(x, z):
        if x < 582 or -1772.5 < z < -1754.5 or 751 < x < 930 and -1852.5 < z < -1833 or 740.5 < x < 751.5 and z > -1845: return "Street"
        if x < 586 or -1779 < z < -1772.5: return "Sidewalk"
        return "Asphalt" if 666 < x < 737 and -1843 < z < -1781 or 592 < x < 666 and -1800 < z < -1781 or z < -1985 else "Lawn"
    st = 3.0
    return [(kind(a + st / 2, c + st / 2), [(x, dem(x, z) - .03, z) for x, z in ((a, c + st), (a + st, c + st), (a + st, c), (a, c))]) for a in np.arange(480, 1020, st) for c in np.arange(-2200, -1700, st)]


def render_sheet(out):
    """Re-import the exported file into an empty scene and render what the game will get."""
    bpy.ops.wm.read_factory_settings(use_empty=True); bpy.ops.import_scene.gltf(filepath=str(OUT)); out.mkdir(parents=True, exist_ok=True); sc = bpy.context.scene; B = lambda p: Vector((p[0], -p[2], p[1])); ground = studio_ground()
    for name, c in (("Street", (.065, .065, .07, 1)), ("Sidewalk", (.34, .33, .31, 1)), ("Asphalt", (.11, .11, .11, 1)), ("Lawn", (.075, .13, .035, 1))):
        Q = [q for n, q in ground if n == name]; me = bpy.data.meshes.new(name); me.from_pydata([B(p) for q in Q for p in q], [], [tuple(range(4 * i, 4 * i + 4)) for i in range(len(Q))]); m = bpy.data.materials.new(name); m.use_nodes = True
        m.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = c; m.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = .9; me.materials.append(m); sc.collection.objects.link(bpy.data.objects.new(name, me))
    w = bpy.data.worlds.new("Sky"); w.use_nodes = True; bg = w.node_tree.nodes["Background"]; sc.world = w; sun = bpy.data.lights.new("Sun", "SUN"); sun.color = (1, .94, .85); sun.angle = math.radians(2); so = bpy.data.objects.new("Sun", sun); sc.collection.objects.link(so)
    cam = bpy.data.objects.new("Cam", bpy.data.cameras.new("Cam")); cam.data.clip_end = 1200; sc.collection.objects.link(cam); sc.camera = cam; sc.render.engine = "CYCLES"; sc.cycles.samples = 64; sc.cycles.use_denoising = True; sc.cycles.transparent_max_bounces = 16
    sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = 960, 640, 100; sc.render.image_settings.file_format = "PNG"; sc.view_settings.view_transform = "AgX"; tiles = []
    for name, at, to, lens, day in VIEWS:
        cam.location = B(at); cam.rotation_euler = (B(to) - B(at)).to_track_quat("-Z", "Y").to_euler(); cam.data.lens = lens
        so.rotation_euler = B((-.45, -.70, -.55)).to_track_quat("-Z", "Y").to_euler(); sun.energy = 3.4 if day else 0.0; bg.inputs[0].default_value = (.42, .55, .78, 1) if day else (.16, .20, .42, 1); bg.inputs[1].default_value = .9 if day else .30
        p = out / f"{name}.png"; sc.render.filepath = str(p); bpy.ops.render.render(write_still=True); im = bpy.data.images.load(str(p)); a = np.empty(len(im.pixels), np.float32); im.pixels.foreach_get(a); tiles.append(a.reshape(im.size[1], im.size[0], im.channels)[::-1, :, :3].copy()); bpy.data.images.remove(im)
    write_png(out / "sheet.png", np.vstack([np.hstack(tiles[:2]), np.hstack(tiles[2:])])); print(f"inspection sheet: {out / 'sheet.png'} (1920x1280)")


def main():
    if "--dry-run" in ARGS:
        build(); keep = arg("--textures")
        if keep: keep.mkdir(parents=True, exist_ok=True)
        for name, t in textures():
            for k, a in zip(("albedo", "normal", "orm", "emission"), t):
                assert a.shape[:2] == (N, N) and np.isfinite(a).all() and a[..., :3].max() > .5 and a[..., :3].std() > .005, (name, k, a.max()); print(f"  {name}_{k:<9} max {a[..., :3].max():.2f} mean {a[..., :3].mean():.2f}")
                if keep: write_png(keep / f"{name}_{k}.png", a)
        print("DRY RUN OK: nothing exported"); return
    if bpy is None: sys.exit("run this inside Blender, or pass --dry-run")
    bpy.ops.wm.read_factory_settings(use_empty=True); build(); tmp = Path(tempfile.mkdtemp(prefix="providence_tex_"))
    try:
        to_objects(make_materials(tmp)); OUT.parent.mkdir(parents=True, exist_ok=True)
        bpy.ops.export_scene.gltf(filepath=str(OUT), export_format="GLB", export_yup=True, export_apply=False, export_image_format="AUTO", export_tangents=True, export_vertex_color="ACTIVE", export_all_vertex_colors=False, export_animations=False, export_cameras=False, export_lights=False)
        patch_glb(OUT); verify_glb(OUT)
    finally: shutil.rmtree(tmp, ignore_errors=True)
    if RENDER: render_sheet(RENDER)


if __name__ == "__main__":
    main()
