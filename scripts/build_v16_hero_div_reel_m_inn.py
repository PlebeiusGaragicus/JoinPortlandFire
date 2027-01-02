#!/usr/bin/env python3
"""
V16  REEL M INN HERO  (2430 SE Division St at SE 25th, 1S1E12BB-6700-B1, 1926) with its two photographed neighbours
-------------------------------------------------------------------------------------------------------------------
Blender --background --python scripts/build_v16_hero_div_reel_m_inn.py [-- --render /tmp/v16_hero_div_reel_m_inn_sheet] [--out x.glb]
python3 scripts/build_v16_hero_div_reel_m_inn.py --dry-run [--textures DIR]     geometry, budget, bounds, texture checks; no Blender

  1S1E12BB-6700-B1  Reel M Inn, and the navy workshops of 2515 SE 25th Ave that share its walls
  1S1E12BB-6800-B1  2416 SE Division, the 1902 gambrel-fronted house to the west
  1S1E01CC-18500-B1 2443 SE Division, Langlitz Leathers, 1920, across the street

Sources (looked at, not invented):
  data/buildings.geojson            the three surveyed footprints and their lidar roof heights
  godot_sim/data/sim_runtime.json   the DEM every foundation, apron and prop stands on
  data/street_level_refs            bldg_1S1E12BB-6700-B1 (taken from SE 25th: the navy half, number 2515), -6800-B1 (house), 1S1E01CC-18500-B1
  familydestinationsguide.com, unearththevoyage.com, portlandmercury.com    fourteen photographs of the tavern, outside by day and dusk and inside
  brummm.com (Hermann Koepf)        square-on elevation of Langlitz Leathers; every opening below is scaled off it. sargeslocker.blogspot.com: its east wall
  PortlandMaps Summer 2024 ortho    roof membranes, kitchen fan, vents, skylight, Langlitz's three roof levels, carport, forecourt

Where the brief and the evidence disagree, the evidence wins. The tavern is the red stucco corner bay, not the whole building: tan belt, charcoal
board-and-batten below, a cut-away corner behind one square red post. Seating is picnic tables and umbrellas on both sidewalks; no photograph
shows a covered wooden side patio (the lean-to next door is the house's carport), and the interior shows only through slot windows and the door.
The sign reads 'reel M'INN / TAVERN / CHICKEN & JO*JOS with OPEN in neon down its outer end.
Interpretation, because no picture shows them: the tavern's south wall, bar position in plan, the workshops' rooms, the house's rear and west sides.
Plaid Pantry (2429 SE 26th) is left out: two surveyed houses stand between it and Langlitz, so it would need its own landmark and shell cut.

Geometry is authored in Godot world metres (x east, y up, z south) and exported 1:1, so the GLB mounts at Vector3.ZERO.
Collider volumes travel as empties under DivReelMInn_Markers (BOX_, FLOOR_, PROP_, POLE_; scale = size).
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
    if _py and "REELMINN_REEXEC" not in os.environ:
        os.execve(str(_py[-1]), [str(_py[-1]), *sys.argv], {**os.environ, "REELMINN_REEXEC": "1"})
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
OUT = arg("--out", ROOT / "godot_sim" / "assets_v4" / "v16_hero_div_reel_m_inn.glb").resolve()
RENDER = arg("--render")
MIN_TRIS, MAX_TRIS = 12000, 16000
N = 2048                                                # every texture is N x N
RNG = random.Random(2430)

# ------------------------------------------------------------------------------------------------ ground and footprints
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
    """geo_utils.LocalProjection, returning Godot x and z."""
    def __init__(s, lat0=45.510639853548, lon0=-122.62234398286):
        r = math.radians(lat0); s.lat0, s.lon0 = lat0, lon0
        s.k_lat = 111132.92 - 559.82 * math.cos(2 * r) + 1.175 * math.cos(4 * r); s.k_lon = 111412.84 * math.cos(r) - 93.5 * math.cos(3 * r)

    def xz(s, lon, lat):
        return (lon - s.lon0) * s.k_lon, -(lat - s.lat0) * s.k_lat


PROJ = LocalProjection()
# id: corners in the survey, and the x and z ranges the brief gives
SITES = {"reel": ("1S1E12BB-6700-B1", 6, (-1438.4, -1422.1, 656.6, 687.0)), "house": ("1S1E12BB-6800-B1", 4, (-1450.4, -1441.8, 665.9, 679.7)), "langlitz": ("1S1E01CC-18500-B1", 4, (-1413.3, -1401.7, 609.6, 638.9))}


def surveyed():
    """Footprints as NW, NE, SE, SW corners, and lidar roof heights (min, mean, max) in metres above datum."""
    F = {f["properties"]["BLDG_ID"]: f for f in json.loads((ROOT / "data/buildings.geojson").read_text())["features"]}; Q, H = {}, {}
    for k, (i, n, b) in SITES.items():
        P = np.array([PROJ.xz(*c[:2]) for c in F[i]["geometry"]["coordinates"][0][:-1]]); p = F[i]["properties"]; lo, hi = P.min(0), P.max(0)
        assert len(P) == n and np.allclose((lo[0], hi[0], lo[1], hi[1]), b, atol=.11), f"the survey of {k} changed"
        m = (lo + hi) / 2; Q[k] = [max((q for q in P), key=lambda q: s * (q[0] - m[0]) / (hi[0] - lo[0]) + t * (q[1] - m[1]) / (hi[1] - lo[1])) for s, t in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        H[k] = tuple((p["SURF_ELEV"] + p[a]) * .3048 for a in ("MIN_HEIGHT", "AVG_HEIGHT", "MAX_HEIGHT"))
    return Q, H


SURVEY, LIDAR = surveyed()
DEM_MIN = min(dem(*(a + (b - a) * t)) for P in SURVEY.values() for a, b in zip(P, P[1:] + P[:1]) for t in np.linspace(0, 1, 21))
Y_SKIRT = DEM_MIN - 1.20
WALK = .20                                              # the sidewalk meshes on this block lie .17 to .19 m above the DEM, measured
walk = lambda x, z: dem(x, z) + WALK
# Reel M Inn: floor, belt course, parapet ends, gable peaks, level parapets between the gables, membrane
F, FN = 29.63, 29.57
Y_HEAD, Y_B0, Y_B1 = F + 2.62, F + 3.10, F + 3.42
Y_E, Y_P, Y_L, Y_ROOF = 34.25, 34.62, 34.10, 33.86
NOTCH, POST = 2.35, .72                                 # the cut-away corner and the square post that carries it
RED_D = 7.40                                            # the tavern's share of the 25th Avenue front
FL = 30.62                                              # Langlitz floor
L_TOP, L_MID, L_REAR = 35.42, 34.80, 34.40              # its three parapets, front to back
G = 29.33                                               # house grade: heights below are read off the photograph from here


def srgb(r, g, b, k=1.0):
    f = lambda c: ((c / 255.0) / 12.92 if c <= 10.31 else ((c / 255.0 + 0.055) / 1.055) ** 2.4) * k
    return (f(r), f(g), f(b), 1.0)


WHITE = (1.0, 1.0, 1.0, 1.0)
BLACK, STEEL, GREYST, GALV = srgb(30, 31, 34), srgb(52, 55, 58), srgb(98, 102, 104), srgb(176, 180, 184)
RED, REDLOW, TAN, CHAR, BLOCK = srgb(190, 52, 54), srgb(168, 40, 46), srgb(226, 178, 104), srgb(84, 83, 80), srgb(92, 90, 88)
NAVY, NAVYTRIM, BUFF, CREAM, SOOT = srgb(66, 74, 96), srgb(40, 44, 56), srgb(158, 134, 110), srgb(246, 234, 202), srgb(44, 42, 42)
MAUVE, FASC, TRIMW, AWN = srgb(132, 124, 136), srgb(236, 226, 200), srgb(238, 238, 234), srgb(250, 240, 208)
CHROME, RUBBER, TIMBER, OFFWHITE, ALU = srgb(226, 230, 234), srgb(24, 24, 26), srgb(158, 120, 88), srgb(232, 230, 224), srgb(196, 200, 200)
FELT, OAK, VINYL, JIM, TURKEY, BIN = srgb(30, 128, 84), srgb(150, 92, 52), srgb(34, 30, 32), srgb(186, 26, 44), srgb(40, 42, 50), srgb(28, 62, 170)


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
STUCCO_M = 4.0                                          # the stucco sheet tiles every 4 m
# Trim bands run the full width and repeat along u. name: (pixel rows, metres tall, metres wide, repeats upwards)
TBANDS = {"BOARD": (640, 3.2, 6.4, True), "DIAG": (320, 1.6, 6.4, True), "LAP": (320, 1.28, 6.4, True), "ROLL": (160, .60, 6.4, True), "CORR": (128, 1.0, 6.4, True), "STEEL": (96, .30, 8.0, False),
          "METAL": (96, .30, 8.0, False), "PAINT": (96, .30, 8.0, False), "WOOD": (96, .30, 6.4, False), "PLINTH": (96, .60, 7.68, False)}
GBANDS = {"FLAG": (512, 1.6, 6.4, True), "CONC": (400, 3.0, 6.0, True), "ASPH": (256, 2.0, 8.0, True), "ROOF": (320, 4.0, 16.0, True), "SHING": (256, 1.6, 9.6, True), "LEAF": (176, .9, 10.24, True), "GRAVEL": (128, 1.0, 16.0, True)}
IBANDS = {"FLOOR": (96, 1.5, 16.0, True), "CEIL": (96, 1.5, 16.0, True), "PANEL": (160, 1.6, 12.8, True), "BEAM": (80, .40, 6.4, False), "PLASTER": (24, 3.0, 24.0, False), "FELT": (24, 1.2, 8.0, False), "LACQ": (32, .40, 8.0, False)}


def _rows(bands, total):
    y, out = 0, {}
    for k, b in bands.items():
        out[k] = (y, y + b[0]); y += b[0]
    assert y == total, y
    return out


SHEETS = {"RM_SidingTrim": (TBANDS, _rows(TBANDS, N)), "RM_StoneGround": (GBANDS, _rows(GBANDS, N)), "RM_Interior": (IBANDS, _rows(IBANDS, 512))}
BAND_OF = {k: m for m, (b, _) in SHEETS.items() for k in b}
# Picture regions in pixels (x, y, w, h), y down. Interior pictures start below the interior bands.
IREG = {"BARBACK": (0, 512, 1024, 384), "POOLWALL": (1024, 512, 1024, 384), "PHOTOWALL": (0, 896, 1024, 384), "JACKETS": (1024, 896, 1024, 384), "LSHOP": (0, 1280, 1024, 384), "STUDIO": (1024, 1280, 1024, 384),
        "HOMEA": (0, 1664, 512, 384), "HOMEB": (512, 1664, 512, 384), "GARAGE": (1024, 1664, 1024, 384)}
SREG = {"REEL": (0, 0, 1152, 640), "OPENV": (1152, 0, 224, 640), "BUD": (1376, 0, 480, 288), "COORS": (1376, 288, 320, 320), "PABST": (1696, 288, 320, 320), "N2515": (1856, 0, 192, 96), "N2443": (1856, 96, 192, 96), "N2430": (1856, 192, 64, 96), "GEODE": (1920, 192, 128, 64),
        "LSIGN": (0, 640, 640, 448), "OVAL": (640, 640, 640, 320), "WORLD": (0, 1088, 1280, 96), "LPILA": (1280, 640, 320, 224), "LPILB": (1600, 640, 320, 224), "LOPEN": (1280, 864, 256, 160), "PARK": (1536, 864, 256, 96), "LWALL": (1280, 1024, 640, 256),
        "DOOR": (0, 1184, 384, 768), "SLOT": (384, 1184, 128, 768), "STICK": (512, 1184, 512, 320), "N2416": (512, 1504, 256, 96), "VENT": (768, 1504, 256, 256), "FROST": (512, 1600, 256, 160), "MOTOP": (1024, 1184, 160, 256), "FLAGUS": (1184, 1280, 480, 256),
        "TALLY": (1024, 1440, 160, 192), "NOTICE": (1664, 1280, 128, 192), "THIRD": (1792, 1280, 224, 224), "CRATE": (1920, 640, 128, 128), "LPOST": (1184, 1536, 192, 288), "METER": (1376, 1536, 192, 288), "FISH": (1568, 1536, 384, 192)}
SWATCH = {n: i for i, n in enumerate(["white", "warm", "black", "ice", "amber", "red", "green", "magenta", "blue"])}
SW_Y = 1968                                             # row of flat glowing swatches, 64 px each
REGIONS = {**{k: ("RM_Interior", r) for k, r in IREG.items()}, **{k: ("RM_Signage", r) for k, r in SREG.items()}}
MATS = ("RM_Stucco", "RM_SidingTrim", "RM_StoneGround", "RM_Interior", "RM_Signage", "RM_GlassClear")

# ------------------------------------------------------------------------------------------------ mesh buckets
BUCKETS, OBJ = {}, "ReelMInn_Building"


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
    if name == "STUCCO":                                # one sheet over all walls: v is world height
        uv = np.array([(p @ s / STUCCO_M, p @ t_ax / STUCCO_M) for p in pts]); emit("RM_Stucco", pts, uv - np.floor(uv.min(0)), cols); return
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
    mat, (x, y, w, h) = REGIONS[region]; m = 1.5
    u = lambda a: (x + m + (w - 2 * m) * a) / N; v = lambda b: 1 - (y + h - m - (h - 2 * m) * b) / N
    emit(mat, pts, [(u(sub[0]), v(sub[1])), (u(sub[2]), v(sub[1])), (u(sub[2]), v(sub[3])), (u(sub[0]), v(sub[3]))], col)


def E(sw, pts, out=None, faces=None, smooth=False, col=WHITE):
    """Glowing polygon in one flat swatch colour."""
    pts = [V(*p) for p in pts]
    if out is not None and normal(pts) @ np.array(out, float) < 0: pts.reverse()
    emit("RM_Signage", pts, [((SWATCH[sw] * 64 + 32) / N, 1 - (SW_Y + 32) / N)] * len(pts), col, faces, smooth)


def glass(pts, out, mat="RM_GlassClear"):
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


def slope_slab(A, B, width, t=.30, kind="FLOOR"):
    """Collider slab whose top face runs from A to B (centre line), level across."""
    A, B = V(*A), V(*B); f = unit(B - A); s = unit(np.cross(UP, f)); up = np.cross(f, s)
    mark(kind, (A + B) / 2 - up * t / 2, np.c_[s, up, np.cross(s, up)], (width, t, float(np.linalg.norm(B - A))))


# ------------------------------------------------------------------------------------------------ building parts
def rot_w(w):
    """Box orientation along a wall: local x runs along it, local z points out of it."""
    return np.c_[w.u, UP, w.n]


def parapet(w, top, base, name, col, roof=None, th=.26, cap=BLOCK, d=0.0):
    """Wall above height base with a stepped and gabled top edge (u, v), its back face down to the roof, and a metal coping."""
    for (u0, v0), (u1, v1) in zip(top, top[1:]):
        if u1 - u0 > 1e-6:
            e0, e1 = u0 - .05 * (u0 < 1e-6), u1 + .05 * (u1 > w.L - 1e-6)            # the coping laps round outside corners
            T(name, [w.p(u0, base, d), w.p(u1, base, d), w.p(u1, v1, d), w.p(u0, v0, d)], col, w.n); k = unit(w.p(u1, v1) - w.p(u0, v0))
            if roof is not None: T(name, [w.p(u0, roof, -th), w.p(u1, roof, -th), w.p(u1, v1, -th), w.p(u0, v0, -th)], mul(col, .8), -w.n)
            for a, b, o, c in (((d + .05, -.05), (d + .05, .09), w.n, 1.0), ((d + .05, .09), (-th - .04, .09), UP, 1.15), ((-th - .04, .09), (-th - .04, -.05), -w.n, .8), ((-.0 + d, -.05), (d + .05, -.05), -UP, .6)):
                T("STEEL", [w.p(e0, v0 + a[1], a[0]), w.p(e1, v1 + a[1], a[0]), w.p(e1, v1 + b[1], b[0]), w.p(e0, v0 + b[1], b[0])], mul(cap, c), o, k)
        else:
            lo, hi = sorted((v0, v1)); s = 1 if v1 < v0 else -1            # step: the coping turns down the riser
            T(name, [w.p(u0, lo, 0), w.p(u0, lo, -th), w.p(u0, hi, -th), w.p(u0, hi, 0)], col, w.u * s)
            T("STEEL", [w.p(u0 + s * .05, lo + .05, d + .05), w.p(u0 + s * .05, lo + .05, -th), w.p(u0 + s * .05, hi + .09, -th), w.p(u0 + s * .05, hi + .09, d + .05)], mul(cap, .9), w.u * s)
            w.q("STEEL", min(u0, u0 + s * .05) - .04, max(u0, u0 + s * .05), lo, hi + .09, d + .052, cap)


def jamb(w, h, d0, d1, name="PAINT", col=WHITE, sill=True, head=True):
    """Four sides of an opening from depth d0 (outer) back to d1."""
    u0, u1, v0, v1 = h
    for u, o in ((u0, w.u), (u1, -w.u)): T(name, [w.p(u, v0, d0), w.p(u, v0, d1), w.p(u, v1, d1), w.p(u, v1, d0)], mul(col, .9), o)
    if head: T(name, [w.p(u0, v1, d0), w.p(u1, v1, d0), w.p(u1, v1, d1), w.p(u0, v1, d1)], mul(col, .7), -UP, w.u)
    if sill: T(name, [w.p(u0, v0, d0), w.p(u1, v0, d0), w.p(u1, v0, d1), w.p(u0, v0, d1)], col, UP, w.u)


def casing(w, h, d, t, col, wd=.08, name="PAINT"):
    """Flat trim around an opening, standing t proud of depth d."""
    u0, u1, v0, v1 = h
    for a, b, c, e in ((u0 - wd, u1 + wd, v1, v1 + wd), (u0 - wd, u1 + wd, v0 - wd, v0), (u0 - wd, u0, v0, v1), (u1, u1 + wd, v0, v1)): w.q(name, a, b, c, e, d + t, col)
    for u, o in ((u0 - wd, -w.u), (u1 + wd, w.u)): T(name, [w.p(u, v0 - wd, d), w.p(u, v0 - wd, d + t), w.p(u, v1 + wd, d + t), w.p(u, v1 + wd, d)], mul(col, .85), o)
    for v, o in ((v0 - wd, -UP), (v1 + wd, UP)): T(name, [w.p(u0 - wd, v, d), w.p(u1 + wd, v, d), w.p(u1 + wd, v, d + t), w.p(u0 - wd, v, d + t)], mul(col, .85), o, w.u)


def sashbars(w, h, d, col, us=(), vs=(), t=.055, deep=.05):
    """Window frame with mullions at us and rails at vs, and the glass behind it."""
    u0, u1, v0, v1 = h
    for a, b in ((v0, v0 + t), (v1 - t, v1), *((v - t / 2, v + t / 2) for v in vs)): w.b("PAINT", u0, u1, a, b, d, d + deep, col, ends=False, top=a < v1 - 2 * t, bottom=a > v0)
    for a, b in ((u0, u0 + t), (u1 - t, u1), *((u - t / 2, u + t / 2) for u in us)): w.b("PAINT", a, b, v0 + t, v1 - t, d, d + deep + .002, col, top=False)
    glass(w.r(u0 + t, u1 - t, v0 + t, v1 - t, d + .012), w.n)


def roombox(w, u0, u1, v0, v1, d0, d1, region, sub=(0, 0, 1, 1), side=WHITE, floor=WHITE, lamps=1):
    """A lit room behind an opening: picture on the back wall, plain sides, floor, ceiling, light panels."""
    S(region, w.r(u0, u1, v0, v1, d1), sub=sub)
    for u, o in ((u0, w.u), (u1, -w.u)): T("PLASTER", [w.p(u, v0, d0), w.p(u, v0, d1), w.p(u, v1, d1), w.p(u, v1, d0)], side, o)
    for nm, v, o, c in (("FLOOR", v0, UP, floor), ("PLASTER", v1, -UP, mul(side, .9))): T(nm, [w.p(u0, v, d0), w.p(u1, v, d0), w.p(u1, v, d1), w.p(u0, v, d1)], c, o, w.u)
    for i in range(lamps): a = u0 + (u1 - u0) * (i + .5) / lamps; m = (d0 + d1) / 2; E("warm", [w.p(a + x, v1 - .02, m + y) for x, y in ((-.5, -.09), (.5, -.09), (.5, .09), (-.5, .09))], -UP)


def foundation(w, lo, col=WHITE, d=.03):
    """Concrete skirt: buried more than 1.15 m below the lowest grade, its visible edge following the sidewalk."""
    T("PLINTH", w.r(0, w.L, Y_SKIRT, lo + .01, 0), mul(WHITE, .8), w.n); n = max(1, round(w.L / 8)); g = lambda u: max(lo + .02, dem(*w.xz(u)) + .36)
    for a, b in ((w.L * i / n, w.L * (i + 1) / n) for i in range(n)): T("PLINTH", [w.p(a, lo - .6, d), w.p(b, lo - .6, d), w.p(b, g(b), d), w.p(a, g(a), d)], col, w.n); T("PLINTH", [w.p(a, g(a), d), w.p(b, g(b), d), w.p(b, g(b), 0), w.p(a, g(a), 0)], mul(col, 1.1), UP, w.u)


def lowest(w):
    return min(dem(*w.xz(w.L * t)) for t in np.linspace(0, 1, 13)) - .25


def poly(name, w, P, d, col=WHITE, out=None):
    T(name, [w.p(u, v, d) for u, v in P], col, w.n if out is None else out)


def picture(region, w, P, d, span):
    """Any polygon of the wall plane cut out of one picture; the picture spans span = (u0, u1, v0, v1)."""
    u0, u1, v0, v1 = span; mat, (x, y, W, H) = REGIONS[region]; m = 2.0
    emit(mat, [w.p(u, v, d) for u, v in P], [((x + m + (W - 2 * m) * (u - u0) / (u1 - u0)) / N, 1 - (y + H - m - (H - 2 * m) * (v - v0) / (v1 - v0)) / N) for u, v in P], WHITE)


def ellipse(u, v, a, b, n):
    return [(u + a * math.cos(2 * math.pi * i / n), v + b * math.sin(2 * math.pi * i / n)) for i in range(n)]


def lightbox(w, u0, u1, v0, v1, d0, d1, region, col=BLACK, sub=(0, 0, 1, 1)):
    """Beer-sign cabinet: deep metal case with the lit face set in a narrow rim."""
    w.b("STEEL", u0, u1, v0, v1, d0, d1, col, bottom=True); S(region, w.r(u0 + .05, u1 - .05, v0 + .05, v1 - .05, d1 + .008), sub=sub)


def arches(w, uc, v0, col=TAN):
    """The three blind round-headed panels in the gable, with their grey impost blocks."""
    for du, hw, h in ((-.43, .145, .74), (0, .235, 1.0), (.43, .145, .74)):
        s = v0 + h - hw; P = [(uc + du - hw, v0), (uc + du + hw, v0)] + [(uc + du + hw * math.cos(t), s + hw * math.sin(t)) for t in np.linspace(0, math.pi, 11)]; poly("PAINT", w, P, .02, col)
        for (a, b), (c, e) in zip(P[1:], P[2:] + P[:1]): T("PAINT", [w.p(a, b, 0), w.p(c, e, 0), w.p(c, e, .02), w.p(a, b, .02)], mul(col, .8), w.u * ((a + c) / 2 - uc - du) + UP * ((b + e) / 2 - v0 - h / 2))
    for du in (-.63, -.24, .24, .63): w.b("PLINTH", uc + du - .055, uc + du + .055, v0 + .56, v0 + .68, 0, .05, BLOCK, bottom=True)


def slot(w, uc, v0, v1, d=.05, back=-.24, k=0):
    """Narrow tavern window in the boarding: proud casing, real depth, stickers on the glass."""
    h = (uc - .125, uc + .125, v0, v1); casing(w, h, d, .03, mul(CHAR, .8), .07); jamb(w, h, d, back, "WOOD", CHAR); glass(w.r(*h, -.05), w.n); t = v0 + (v1 - v0) * (.52 + .06 * (k % 3)); S("SLOT", w.r(h[0], h[1], v0, t, -.044), sub=(0, .03 * k, 1, .03 * k + .55 + .06 * (k % 3))); return h


def umbrella(x, y, z, col, r=1.45, n=8, h=2.15):
    """Market umbrella: canopy, drooping valance, pole, finial."""
    c = V(x, y, z); tube("METAL", c, c + UP * (h + .50), .022, .022, 5, GALV); A = [c + V(r * math.cos(t), h, r * math.sin(t)) for t in (np.arange(n) + .5) * 2 * math.pi / n]; top = c + UP * (h + .48)
    for i in range(n):
        a, b = A[i], A[(i + 1) % n]; o = a + b - 2 * c; o[1] = 0; o = unit(o); m = mul(col, 1 if i % 2 else .88)
        T("PAINT", [a, b, top], m, o * .3 + UP, np.cross(UP, o)); T("PAINT", [a, b, top - UP * .02], mul(col, .5), -o * .3 - UP, np.cross(UP, o)); T("PAINT", [a - UP * .17, b - UP * .17, b, a], m, o)
    mark("POLE", (x, y, z), None, (.20, h, .20))


def picnic(x, z, yaw, y, col=TIMBER):
    """Sidewalk picnic table: planked top, two benches, splayed A-legs."""
    R = rot_y(yaw); c = V(x, y, z); q = lambda a, h, s: c + R @ V(a, h, s)
    for s in (-.25, 0, .25): box("WOOD", q(0, .74, s), (1.80, .045, .235), mul(col, 1 + .5 * abs(s) - .06), R=R, skip="")
    for s in (-1, 1): box("WOOD", q(0, .44, s * .68), (1.80, .045, .26), mul(col, .95), R=R, skip="")
    for a in (-.62, .62):
        for s in (-1, 1): A, B = q(a, 0, s * .62), q(a, .72, s * .20); tube("WOOD", A, B, .055, .055, 4, mul(col, .8))
        box("WOOD", q(a + .05, .40, 0), (.045, .10, 1.56), mul(col, .8), R=R, skip=""); box("WOOD", q(a + .05, .69, 0), (.045, .08, .74), mul(col, .8), R=R, skip="tb")
    mark("PROP", q(0, .38, 0), R, (1.8, .76, 1.60))


def stool(x, z, y=F, h=.76, col=VINYL):
    c = V(x, y, z); tube("PAINT", c + UP * (h - .09), c + UP * h, .19, .19, 12, col, True); tube("METAL", c, c + UP * (h - .09), .03, .03, 6, CHROME); tube("METAL", c, c + UP * .03, .20, .16, 12, CHROME, True)
    ring = [c + V(.15 * math.cos(t), .27, .15 * math.sin(t)) for t in np.linspace(0, 2 * math.pi, 9)]; [tube("METAL", a, b, .011, .011, 3, CHROME) for a, b in zip(ring, ring[1:])]; tube("METAL", ring[0], ring[4], .009, .009, 3, CHROME)


def chair(c, yaw):
    """Slat-backed wooden bar chair facing local -z."""
    R = rot_y(yaw); q = lambda a, h, b: c + R @ V(a, h, b); col = srgb(84, 46, 32); box("WOOD", q(0, .45, 0), (.42, .05, .42), col, R=R, skip="")
    for a in (-.18, .18): tube("WOOD", q(a, 0, -.18), q(a, .43, -.17), .02, .022, 4, col); tube("WOOD", q(a, 0, .20), q(a, .92, .24), .02, .018, 4, col)
    box("WOOD", q(0, .88, .235), (.42, .12, .03), col, R=R, skip=""); [T("WOOD", [q(a + e, h, b) for e, h, b in ((-.018, .47, .2), (.018, .47, .2), (.018, .83, .235), (-.018, .83, .235))], col, R @ V(0, 0, s)) for a in (-.1, 0, .1) for s in (-1, 1)]


# ------------------------------------------------------------------------------------------------ the walls of all three buildings
_r, _h, _l = SURVEY["reel"], SURVEY["house"], SURVEY["langlitz"]
RN, RW, RS, RE = Wall(_r[1], _r[0]), Wall(_r[0], _r[3]), Wall(_r[3], _r[2]), Wall(_r[2], _r[1])                      # each runs left to right as seen from outside
HN, HW, HS, HE = Wall(_h[1], _h[0]), Wall(_h[0], _h[3]), Wall(_h[3], _h[2]), Wall(_h[2], _h[1])
LS, LE, LN, LW = Wall(_l[3], _l[2]), Wall(_l[2], _l[1]), Wall(_l[1], _l[0]), Wall(_l[0], _l[3])
NW_, NS_ = Wall(RN.xz(NOTCH, -NOTCH), RN.xz(NOTCH, 0)), Wall(RN.xz(0, -NOTCH), RN.xz(NOTCH, -NOTCH))                  # the two boarded faces inside the cut-away corner
D = lambda d: RE.L - d                                  # distance from the Division corner -> u on the 25th Avenue wall
N_SLOTS = [(2.80, 1.02, 2.40), (3.62, 1.14, 2.52), (4.44, 1.26, 2.64)]                                              # u, sill, head above the floor; they climb away from the corner
E_SLOTS = [(2.85, .86, 2.30), (3.70, 1.02, 2.46), (4.55, 1.18, 2.62)]
DOORWAY = (.14, 1.10, F, F + 2.06)                      # on NW_, hard against the inner corner
POOLWIN = (12.90, 14.10, F + 1.05, F + 2.20)            # blinds over the pool table
N_TOP = [(0, Y_E), (3.20, Y_P), (6.40, Y_E), (6.40, Y_L), (RN.L - 6.40, Y_L), (RN.L - 6.40, Y_E), (RN.L - 3.20, Y_P), (RN.L, Y_E)]
ROOM_D = 7.10                                           # depth of the bar room behind the Division front


def board(w, u0, u1, v0, v1, holes=(), d=.05, col=CHAR, ends=(True, True), name="BOARD"):
    """Board-and-batten cladding standing proud of the stucco."""
    w.skin(name, u0, u1, v0, v1, holes, d, col)
    for u, o, k in ((u0, -w.u, ends[0]), (u1, w.u, ends[1])):
        if k: T("WOOD", [w.p(u, v0, 0), w.p(u, v0, d), w.p(u, v1, d), w.p(u, v1, 0)], mul(col, .8), o)


def battens(w, u0, u1, v0, v1, holes=(), d=.05, col=CHAR, step=.20):
    """Sawn battens in relief, in register with the ones drawn on the boarding; windows and their casings interrupt them."""
    k0, k1 = (math.ceil((u0 + w.o @ w.u + .03) / step), math.floor((u1 + w.o @ w.u - .03) / step)); h = .021
    for k in range(k0, k1 + 1):
        u = k * step - w.o @ w.u; cuts = [v0] + [q for a, b, c, e in sorted(holes, key=lambda t: t[2]) if a - .09 < u < b + .09 for q in (c - .07, e + .07)] + [v1]; c = mul(col, RNG.uniform(.82, 1.10))
        for a, b in zip(cuts[::2], cuts[1::2]):
            w.q("WOOD", u - h, u + h, a, b, d + .022, c)
            for s in (-1, 1): T("WOOD", [w.p(u + s * h, a, d), w.p(u + s * h, a, d + .022), w.p(u + s * h, b, d + .022), w.p(u + s * h, b, d)], mul(c, .75), w.u * s)


def build_tavern():
    global OBJ
    OBJ = "ReelMInn_Building"
    lo, le = lowest(RN), lowest(RE); W_ = RN.L
    # --- Division Street: boarded bay with three slots, blind red panel, boarded bay with the poolroom window
    sl = [slot(RN, u, F + a, F + b, k=i) for i, (u, a, b) in enumerate(N_SLOTS)]
    board(RN, NOTCH, 5.30, lo, Y_B0, sl); battens(RN, NOTCH, 5.30, F - .05, Y_B0, sl); board(RN, 10.40, W_, lo, Y_B0, [POOLWIN]); battens(RN, 10.40, W_, F - .12, Y_B0, [POOLWIN]); casing(RN, POOLWIN, .05, .03, mul(CHAR, .8)); jamb(RN, POOLWIN, .05, -.24, "WOOD", CHAR); sashbars(RN, POOLWIN, -.10, CHAR, [(POOLWIN[0] + POOLWIN[1]) / 2])
    for i in range(7): v = POOLWIN[2] + .62 + .075 * i; T("PAINT", [RN.p(POOLWIN[0] + .05, v, -.13), RN.p(POOLWIN[1] - .05, v, -.13), RN.p(POOLWIN[1] - .05, v + .05, -.165), RN.p(POOLWIN[0] + .05, v + .05, -.165)], OFFWHITE, RN.n)                     # half-raised blind
    a, b, t = 5.66, 10.04, F + 2.86; RN.skin("STUCCO", 5.30, 10.40, lo, Y_B0, [(a, b, lo, t)], col=RED); RN.q("STUCCO", a, b, lo, t, -.13, mul(RED, .97)); jamb(RN, (a, b, lo, t), 0, -.13, "STUCCO", RED, sill=False)
    RN.b("PAINT", 7.9, 8.7, F + 1.95, F + 2.50, -.13, -.10, mul(RED, .9), bottom=True)                               # blanked ventilator
    # --- 25th Avenue: boarded bay, red pilaster; the workshops follow
    sl = [slot(RE, D(d), F + a, F + b, k=i + 1) for i, (d, a, b) in enumerate(E_SLOTS)]; board(RE, D(7.0), D(NOTCH), le, Y_B0, sl); battens(RE, D(7.0), D(NOTCH), FN, Y_B0, sl); RE.q("STUCCO", D(RED_D), D(7.0), le, Y_B0, 0, RED)
    # --- belt course, gables, blind arches
    for w, u0, u1, top in ((RN, 0, W_, N_TOP), (RE, D(RED_D), RE.L, [(D(RED_D), Y_L + .05), (D(RED_D), Y_E), (D(3.8), Y_P), (RE.L, Y_E)])):
        parapet(w, top, Y_B0, "STUCCO", RED, Y_ROOF); w.b("STUCCO", u0 - (.03 if w is RN else 0), u1 + (.03 if w is RE else 0), Y_B0, Y_B1, 0, .03, TAN, bottom=True)
    arches(RN, 3.20, Y_B1 + .10); arches(RN, W_ - 3.20, Y_B1 + .10); arches(RE, D(3.8), Y_B1 + .10); RN.b("PAINT", W_ / 2 - .07, W_ / 2 + .07, Y_B1 + .10, Y_B1 + .42, 0, .02, TAN)
    # --- the corner: one square post, grey blocks, header over each opening, boarded walls behind, door standing open
    c = RN.p(POST / 2, 0, -POST / 2); low = F + 1.05; kick = F + .28
    for v0, v1, s, nm, col in ((lo - .5, kick, POST + .09, "PLINTH", mul(BLOCK, 1.3)), (kick, low, POST, "STUCCO", REDLOW), (low, Y_B0, POST, "STUCCO", RED)): box(nm, c + UP * (v0 + v1) / 2, (s, v1 - v0, s), col, R=rot_w(RN), skip="bt" if nm == "STUCCO" else "b")
    for w, u in ((RN, .10), (RE, D(.44))): w.b("PLINTH", u, u + .34, Y_B0 - .14, Y_B1 + .02, 0, .055, BLOCK, bottom=True); w.b("PLINTH", u, u + .34, Y_E - .30, Y_E - .02, 0, .03, BLOCK, bottom=True)
    for w, u0, u1 in ((RN, POST, NOTCH), (RE, D(NOTCH), D(POST))): board(w, u0, u1, Y_HEAD, Y_B0, ends=(False, False)); w.q("WOOD", u0, u1, Y_HEAD, Y_B0, -.20, CHAR, True); T("WOOD", [w.p(u0, Y_HEAD, .05), w.p(u1, Y_HEAD, .05), w.p(u1, Y_HEAD, -.20), w.p(u0, Y_HEAD, -.20)], CHAR, -UP, w.u)
    P = [RN.p(a, 0, b) for a, b in ((0, 0), (NOTCH, 0), (NOTCH, -NOTCH), (0, -NOTCH))]; T("WOOD", [p + UP * (Y_HEAD + .10) for p in P], srgb(206, 138, 80), -UP); T("CONC", [p + UP * (F - .02) for p in P], WHITE, UP)
    m = RN.p(1.40, Y_HEAD + .09, -1.40); E("amber", [m + V(.17 * math.cos(t), 0, .17 * math.sin(t)) for t in np.arange(8) * math.pi / 4], -UP)
    NW_.skin("DIAG", 0, NOTCH, lo, Y_HEAD + .1, [DOORWAY], 0, CHAR); NS_.q("DIAG", 0, NOTCH, lo, Y_HEAD + .1, 0, CHAR); casing(NW_, (DOORWAY[0], DOORWAY[1], F + .10, DOORWAY[3]), 0, .03, mul(CHAR, .75)); jamb(NW_, DOORWAY, 0, -.16, "WOOD", CHAR, sill=False)
    T("STEEL", [NW_.p(a, F + .012, d) for a, d in ((.14, .05), (1.10, .05), (1.10, -.20), (.14, -.20))], GALV, UP)
    leaf = Wall(NW_.xz(DOORWAY[0] + .05, -.16), NW_.xz(DOORWAY[0] + .05, -1.10)); assert leaf.n @ RN.n > .99; S("DOOR", leaf.r(0, leaf.L, F + .02, F + 2.04, .022)); leaf.q("PAINT", 0, leaf.L, F + .02, F + 2.04, -.022, STEEL, True)
    T("PAINT", [leaf.p(leaf.L, F + v, d) for v, d in ((.02, -.022), (.02, .022), (2.04, .022), (2.04, -.022))], STEEL, leaf.u); solid(leaf, 0, leaf.L, F, F + 2.04, -.03, .03, "PROP")
    S("NOTICE", NS_.r(.55, .81, F + 1.35, F + 1.74, .012)); S("NOTICE", NS_.r(.95, 1.17, F + 1.35, F + 1.68, .012)); tube("METAL", NW_.p(1.55, F + .95, .06), NW_.p(1.55, F + 1.25, .06), .014, .014, 5, GALV)
    # --- beer signs, the projecting tavern sign, wall clutter
    lightbox(RN, .92, 1.82, F + 2.50, F + 3.28, .05, .36, "COORS"); lightbox(RN, 2.45, 3.25, F + 2.46, F + 3.20, .05, .42, "PABST"); lightbox(RN, 3.62, 4.34, F + 2.56, F + 3.20, .05, .36, "THIRD"); lightbox(RE, D(2.12), D(.92), F + 2.50, F + 3.22, .05, .34, "BUD")
    tube("METAL", RN.p(2.14, F + 2.72, .05), RN.p(2.14, F + 2.72, .13), .11, .11, 10, srgb(120, 54, 44), True); S("N2430", RN.r(2.52, 2.64, F + 1.72, F + 1.90, .056)); S("NOTICE", RN.r(3.14, 3.34, F + 1.10, F + 1.40, .056)); S("NOTICE", RE.r(D(5.42), D(5.2), F + 1.35, F + 1.68, .056)); S("NOTICE", RE.r(D(4.22), D(4.02), F + 1.35, F + 1.65, .056))
    E("white", RN.r(2.58, 2.80, F + 2.16, F + 2.42, .17), RN.n); RN.b("PAINT", 2.56, 2.82, F + 2.14, F + 2.44, .05, .165, OFFWHITE, bottom=True)
    projecting_sign(); service(le)


_ring = [(.5 + .5 * math.cos(t), .5 + .5 * math.sin(t)) for t in np.linspace(0, 2 * math.pi, 11)]
NEON = {"O": [_ring], "P": [[(0, 0), (0, 1), (.66, 1), (1, .86), (1, .62), (.66, .48), (0, .48)]], "E": [[(1, 1), (0, 1), (0, 0), (1, 0)], [(0, .52), (.82, .52)]], "N": [[(0, 0), (0, 1), (1, 0), (1, 1)]]}      # tube runs in a unit box


def projecting_sign():
    """'reel M'INN TAVERN over the Division sidewalk, readable both ways, OPEN in neon at its outer end."""
    u, v0, v1, d0, d1, d2 = 2.62, Y_B1 + .02, Y_B1 + 1.24, .34, 2.54, 2.97; h = .14
    for a, b, lo, hi, col in ((d0, d1, v0, v1, srgb(150, 26, 24)), (d1, d2, v0 - .05, v1 + .05, srgb(60, 22, 24))): c = RN.p(u, (lo + hi) / 2, (a + b) / 2); box("STEEL", c, (2 * h, hi - lo, b - a), col, R=rot_w(RN), skip="")
    for s in (-1, 1):                                   # s = -1: the face seen from the east, which starts at the building
        A, B = (RN.xz(u + s * h, d0), RN.xz(u + s * h, d2)); w = Wall(A, B) if s < 0 else Wall(B, A); assert w.n @ RN.u * s > .99; L = w.L; k = d1 - d0; e = L - k
        x0, y0 = (0, k) if s < 0 else (e, 0); S("REEL", w.r(x0 + .04, x0 + k - .04, v0 + .04, v1 - .04, .008)); S("OPENV", w.r(y0 + .03, y0 + e - .03, v0 - .02, v1 + .02, .008))
        W0, W1, V0, V1 = y0 + .03, y0 + e - .03, v0 - .02, v1 + .02
        for i, c in enumerate("OPEN"):
            for P in NEON[c]: Q = [w.p(W0 + (W1 - W0) * (.24 + .52 * a), V0 + (V1 - V0) * (.785 - .235 * i + .175 * b), .035) for a, b in P]; [tube("", p, q, .010, .010, 4, sw="red") for p, q in zip(Q, Q[1:])]
        [w.b("STEEL", x0, x0 + k, q, q + .04, 0, .022, srgb(168, 34, 28), bottom=True) for q in (v0, v1 - .04)]
    for v in (v0 + .12, v1 - .12): tube("STEEL", RN.p(u, v, 0), RN.p(u, v, d0), .035, .035, 6, STEEL)
    RN.b("STEEL", u - .12, u + .12, v0, v1, 0, .03, STEEL)
    for s in (-1.9, 1.9): tube("METAL", RN.p(u + s, v1 + .10, .02), RN.p(u, v1, 1.9), .009, .009, 3, GALV)
    tube("METAL", RN.p(u, Y_P + .25, -.5), RN.p(u, v1, 2.1), .011, .011, 3, GALV); tube("STEEL", RN.p(u, Y_ROOF, -.5), RN.p(u, Y_P + .35, -.5), .04, .04, 5, srgb(120, 74, 54), True); mark("BOX", RN.p(u, (v0 + v1) / 2, (d0 + d2) / 2), rot_w(RN), (.28, v1 - v0, d2 - d0))


def service(le):
    """25th Avenue clutter of the photographs: window air conditioner, flood lamp, junction boxes, stickered meters, conduits."""
    w = RE; a, b = D(5.75), D(4.65); v = Y_B0 - .66; w.b("METAL", a, b, v, v + .60, .05, .62, srgb(150, 138, 120), bottom=True); S("VENT", w.r(a + .04, b - .04, v + .04, v + .56, .626)); w.b("STEEL", a - .08, b + .08, v - .06, v, .05, .72, BLACK, bottom=True)
    for u in (a, b): tube("STEEL", w.p(u, v - .03, .66), w.p(u, v - .45, .06), .018, .018, 4, BLACK)
    w.b("METAL", D(6.62), D(6.22), Y_B0 - .52, Y_B0 - .14, .05, .15, GALV, bottom=True); S("VENT", w.r(D(6.60), D(6.24), Y_B0 - .50, Y_B0 - .16, .156), sub=(0, 0, 1, .7)); c = w.p(D(5.95), v + .05, .16); tube("STEEL", w.p(D(5.95), v + .12, .05), c, .03, .06, 6, BLACK); E("warm", [c + V(.02, 0, 0) + w.u * .06 * math.cos(t) + UP * .06 * math.sin(t) for t in np.arange(6) * math.pi / 3], w.n)
    for d, x, y in ((4.25, .36, .38), (3.45, .26, .27), (3.10, .24, .30)): w.b("PAINT", D(d), D(d) + x, Y_B0 - .18 - y, Y_B0 - .18, .05, .20, srgb(176, 182, 178), bottom=True)
    for d in (7.34, 6.90): w.b("STEEL", D(d), D(d) + .36, F + .92, F + 1.66, .05, .22, GREYST, bottom=True); S("METER", w.r(D(d) + .01, D(d) + .35, F + .93, F + 1.65, .226)); tube("METAL", w.p(D(d) + .18, F + 1.66, .11), w.p(D(d) + .18, Y_B1 + (.55 if d > 7 else -.15), .11), .035, .035, 5, GALV, True)
    R = rot_w(w); P = [w.p(D(.3), Y_E - .2, .03), w.p(D(.5), Y_B1 + .2, .06), w.p(D(.52), Y_B0 - .05, .07), w.p(D(.95), Y_B0 - .25, .07)]; [tube("PAINT", p, q, .014, .014, 3, BLACK) for p, q in zip(P, P[1:])]; P = [w.p(D(d), Y_B0 - .06 - s, .07) for d, s in ((4.6, 0), (6.2, .05), (7.2, 0))]; [tube("PAINT", p, q, .012, .012, 3, BLACK) for p, q in zip(P, P[1:])]
    # roof-corner mast that takes the service drops
    c = RN.p(.45, Y_E - .1, -.45); tube("STEEL", c, c + UP * 1.0, .035, .035, 5, STEEL, True); [tube("STEEL", c + UP * .9, c + V(*q), .02, .02, 4, STEEL) for q in ((-.9, .05, .1), (-.1, .05, .9))]; box("STEEL", c + UP * .86, (.7, .05, .05), STEEL, skip="")


# ------------------------------------------------------------------------------------------------ the navy workshops, 2515 SE 25th
def shopwindow(w, h, n, k, tr=True):
    """Workshop window group of the survey photograph: dark frames, frosted lower film, a row of transoms, a lit room."""
    u0, u1, v0, v1 = h; t0, t1 = FN + 3.02, FN + 3.46; jamb(w, h, 0, -.16, "STUCCO", NAVY, sill=False); w.b("PAINT", u0 - .05, u1 + .05, v0 - .08, v0, -.16, .05, NAVYTRIM, bottom=True)
    us = [u0 + (u1 - u0) * i / n for i in range(1, n)]; sashbars(w, h, -.15, NAVYTRIM, us, t=.075); S("FROST", w.r(u0 + .06, u1 - .06, v0 + .06, v0 + .82, -.142), sub=(0, 0, 1, 1))
    H = (u0, u1, t0, t1); jamb(w, H, 0, -.16, "STUCCO", NAVY); sashbars(w, H, -.15, NAVYTRIM, us, t=.06); roombox(w, u0 - .2, u1 + .2, FN + .02, FN + 3.56, -.17, -3.4, "STUDIO", (.06 * k, 0, .06 * k + .62, 1), srgb(226, 226, 222), lamps=2)


def build_workshops():
    global OBJ
    OBJ = "ReelMInn_Building"
    w = RE; lo = lowest(w); bays = [(D(18.70), D(12.70)), (0, D(24.40))]; A0, A1 = D(24.40), D(18.70)                # two gabled window bays either side of the recessed entrance
    wins = [(a + .62, b - .62, FN + .86, FN + 2.90) for a, b in bays]; trs = [(a, b, FN + 3.02, FN + 3.46) for a, b, _, _ in wins]; ent = (A0 + .55, A1 - .55, lo, FN + 2.78); etr = (ent[0], ent[1], FN + 3.02, FN + 3.46); gar = (D(12.22), D(7.88), lo, FN + 2.92); yb = FN + 3.60
    w.skin("STUCCO", 0, D(RED_D), lo, yb, wins + trs + [ent, etr, gar], col=NAVY)
    for top in ([(0, Y_E - .08), (3.0, Y_P - .06), (A0, Y_E - .08)], [(A0, Y_E - .08), (A0, Y_L), (A1, Y_L), (A1, Y_E - .08)], [(A1, Y_E - .08), (D(15.7), Y_P - .06), (D(12.7), Y_E - .08)], [(D(12.7), Y_E - .08), (D(12.7), Y_L + .05), (D(RED_D), Y_L + .05)]): parapet(w, top, yb, "STUCCO", NAVY, Y_ROOF, cap=mul(NAVY, .9))
    w.b("STUCCO", 0, D(RED_D) - .02, FN + 3.62, FN + 3.78, 0, .07, mul(NAVY, 1.08), bottom=True)
    for u in (.02, A0 - .27, A1 - .27, D(12.96), D(7.80)):                                                            # flat pilasters with a square block at belt height
        w.b("STUCCO", u, u + .52 if u > .1 else u + .5, lo, FN + 3.62, 0, .06, mul(NAVY, 1.04), top=False); w.b("PLINTH", u + .12, u + .40, FN + 3.18, FN + 3.46, .06, .10, mul(NAVY, 1.5), bottom=True)
    for (a, b) in bays + [(A0, A1)]: m = (a + b) / 2; w.b("STUCCO", m - .13, m + .13, FN + 4.00, FN + 4.38, 0, .035, mul(NAVY, 1.1), bottom=True)
    for k, h in enumerate(wins): shopwindow(w, h, 3, k * 3)
    # recessed entrance: glazed screen and door 1.5 m back, number on the transom bar, expanding steel gates
    u0, u1, _, v1 = ent; dp = 1.5; jamb(w, ent, 0, -dp, "STUCCO", NAVY, sill=False); T("CONC", [w.p(u0, FN - .01, .02), w.p(u1, FN - .01, .02), w.p(u1, FN - .01, -dp), w.p(u0, FN - .01, -dp)], WHITE, UP, w.u); w.b("PAINT", u0, u1, FN + 2.78, FN + 3.02, -.06, .03, NAVYTRIM, ends=False, bottom=True, top=False)
    jamb(w, etr, 0, -.10, "PAINT", NAVYTRIM); sashbars(w, etr, -.09, NAVYTRIM, [u0 + (u1 - u0) * i / 3 for i in (1, 2)], t=.07); S("STUDIO", w.r(u0, u1, FN + 2.95, FN + 3.5, -.7), sub=(.1, .80, .9, 1)); S("GEODE", w.r(u1 - 1.25, u1 - .50, FN + 3.08, FN + 3.40, -.072)); S("N2515", w.r((u0 + u1) / 2 - .20, (u0 + u1) / 2 + .20, FN + 2.80, FN + 3.00, .036))
    sc = (u0, u1, FN + .50, FN + 2.78); w.q("PAINT", u0, u1, FN - .02, FN + .50, -dp + .01, NAVYTRIM); us = [u0 + (u1 - u0) * i / 4 for i in (1, 2, 3)]; sashbars(w, sc, -dp, NAVYTRIM, us, t=.085); S("FROST", w.r(u0 + .09, us[2] - .05, FN + .58, FN + 1.25, -dp + .018)); roombox(w, u0, u1, FN, FN + 2.9, -dp - .02, -dp - 3.0, "STUDIO", (.25, 0, .95, 1), srgb(226, 226, 222), lamps=2)
    a, b = us[2] + .05, u1 - .06; w.skin("PAINT", a, b, FN, FN + 2.10, [(a + .13, b - .13, FN + .30, FN + 1.96)], -dp + .06, mul(NAVYTRIM, 1.15)); glass(w.r(a + .13, b - .13, FN + .30, FN + 1.96, -dp + .05), w.n); tube("METAL", w.p(a + .09, FN + .95, -dp + .11), w.p(a + .09, FN + 1.25, -dp + .11), .014, .014, 5, GALV)
    for x0, x1, n in ((u0 + .05, u0 + 2.25, 6), (u1 - .42, u1 - .05, 3)):                                            # scissor gates: one drawn half across, one folded
        st = (x1 - x0) / n; strip = lambda p, q, r=.013: T("STEEL", [p - w.u * r, p + w.u * r, q + w.u * r, q - w.u * r], BLACK, w.n)
        for i in range(n + 1): strip(w.p(x0 + i * st, FN + .04, -.08), w.p(x0 + i * st, FN + 1.95, -.08), .009)
        for i in range(n):
            for j in range(3): v = FN + .10 + j * .62; strip(w.p(x0 + i * st, v, -.085), w.p(x0 + (i + 1) * st, v + .58, -.085)); strip(w.p(x0 + (i + 1) * st, v, -.075), w.p(x0 + i * st, v + .58, -.075))
    # roll-up door next to the tavern: ribbed leaves with a band of wired lights under a stepped cornice
    a, b, _, t = gar; jamb(w, gar, 0, -.22, "STUCCO", NAVY, sill=False); lt = (a + .30, b - .30, FN + 1.52, FN + 2.42); w.skin("ROLL", a, b, lo, t, [lt], -.20, NAVYTRIM); sashbars(w, lt, -.24, GALV, [lt[0] + (lt[1] - lt[0]) * i / 4 for i in (1, 2, 3)], [(lt[2] + lt[3]) / 2], t=.05); S("GARAGE", w.r(lt[0] - .3, lt[1] + .3, FN + 1.1, FN + 2.7, -1.2), sub=(.1, .25, .9, .95))
    for i in range(3): w.b("PAINT", a - .10 - .03 * i, b + .10 + .03 * i, t + .02 + .13 * i, t + .13 + .13 * i, 0, .05 + .04 * i, mul(NAVY, 1.05), bottom=True)
    # the two blank sides: buff stucco over the driveway, and the rear wall
    for w in (RW, RS): lo = lowest(w); parapet(w, [(0, Y_E - .12), (w.L, Y_E - .12)], lo, "STUCCO", BUFF, Y_ROOF); foundation(w, lo)
    for u in (4.2, 17.5): tube("METAL", RW.p(u, lowest(RW) + .2, .07), RW.p(u, Y_E - .3, .07), .05, .05, 6, mul(BUFF, .8)); RW.b("METAL", u - .15, u + .15, Y_E - .42, Y_E - .18, 0, .20, mul(BUFF, .8), bottom=True)
    foundation(RN, lowest(RN), mul(WHITE, .9)); foundation(RE, lowest(RE), mul(WHITE, .9))


def build_reel_roof():
    """Pale membrane with the fan, vents, skylight and condensers where the ortho shows them."""
    global OBJ
    OBJ = "ReelMInn_Roof"
    T("ROOF", [(p[0], Y_ROOF, p[1]) for p in _r], WHITE, UP); O = lambda px, py: V(-1446.5 + px * .025, Y_ROOF, 670.53 + (py - 860) * .0356)
    c = O(680, 548); box("PAINT", c + UP * .012, (3.3, .02, 4.0), srgb(214, 212, 204), skip="b"); box("METAL", c + UP * .38, (1.15, .70, 1.15), GALV); tube("METAL", c + UP * .72, c + UP * 1.12, .46, .40, 10, GALV, True); tube("METAL", c + UP * .62, c + UP * .74, .62, .62, 10, GREYST, True); mark("PROP", c + UP * .55, None, (1.2, 1.1, 1.2))      # kitchen hood fan: this is where the chicken goes
    box("STEEL", c + V(.9, .25, .2), (.5, .45, .6), SOOT); c = O(780, 585); tube("METAL", c, c + UP * .50, .24, .24, 8, GREYST); tube("METAL", c + UP * .48, c + UP * .72, .40, 0, 8, GREYST)
    for p in ((545, 640), (590, 648), (720, 790), (835, 820), (905, 700), (375, 797), (370, 1125)): c = O(*p); tube("METAL", c, c + UP * .42, .07, .07, 5, GREYST, True)
    for p, s in (((415, 632), (1.0, .55, .8)), ((650, 645), (.5, .7, .5)), ((372, 985), (1.3, .8, 1.5))): c = O(*p); box("METAL", c + UP * s[1] / 2, s, OFFWHITE); S("VENT", [c + V(a * s[0] * .42, b * s[1], s[2] / 2 + .006) for a, b in ((-1, .15), (1, .15), (1, .85), (-1, .85))]); mark("PROP", c + UP * s[1] / 2, None, s)
    c = O(465, 1190); box("METAL", c + UP * .14, (2.5, .28, 1.35), GALV, skip="bt"); T("PAINT", [c + V(a, .28, b) for a, b in ((-1.25, .67), (1.25, .67), (1.25, -.67), (-1.25, -.67))], srgb(190, 206, 210), UP); box("METAL", c + UP * .31, (.06, .06, 1.3), GALV)
    for z in (1028, 1098): a, b = O(700, z), O(930, z); tube("METAL", a + UP * .10, b + UP * .10, .03, .03, 4, GREYST)
    mark("FLOOR", ((_r[0][0] + _r[1][0]) / 2, Y_ROOF - .15, (_r[0][1] + _r[2][1]) / 2), None, (RN.L - .1, .30, RE.L - .1))


# ------------------------------------------------------------------------------------------------ the bar room
def build_bar():
    """What the open door and the slots show: panelled walls, L-shaped bar, pool table, beams, fairy lights, neon."""
    global OBJ
    OBJ = "ReelMInn_Interior"
    L, c, di = RN.L, F + 3.04, -.24; q = lambda u, d, v=0.0: RN.p(u, F + v, d); R = rot_w(RN); z = -ROOM_D; sl = [(u - .125, u + .125, F + a, F + b) for u, a, b in N_SLOTS]
    T("FLOOR", [q(a, b, .004) for a, b in ((NOTCH + .15, di), (L - .24, di), (L - .24, z), (NOTCH + .15, z))], WHITE, UP); T("FLOOR", [q(a, b, .004) for a, b in ((.24, -NOTCH - .15), (NOTCH + .15, -NOTCH - .15), (NOTCH + .15, z), (.24, z))], WHITE, UP)
    T("CEIL", [q(a, b, 3.04) for a, b in ((.24, di), (L - .24, di), (L - .24, z), (.24, z))], WHITE, -UP)
    RN.skin("PANEL", NOTCH + .15, L - .24, F, c, sl + [POOLWIN], di, WHITE, True); RE.skin("PANEL", D(ROOM_D), D(NOTCH + .15), F, c, [(D(d) - .125, D(d) + .125, F + a, F + b) for d, a, b in E_SLOTS], di, WHITE, True)
    NW_.skin("PANEL", -.15, NOTCH, F, c, [DOORWAY], -.16, WHITE, True); NS_.q("PANEL", .2, NOTCH + .16, F, c, -.16, WHITE, True)
    back = Wall(RN.xz(.24, z), RN.xz(L - .24, z)); S("BARBACK", back.r(0, 7.6, F, c)); S("PHOTOWALL", back.r(7.6, back.L, F, c)); west = Wall(RN.xz(L - .24, z), RN.xz(L - .24, di)); S("POOLWALL", west.r(0, west.L, F, c))
    solid(back, 0, back.L, F - .2, c, -.16, 0); mark("FLOOR", q(L / 2, z / 2, -.15), R, (L, .30, ROOM_D))
    # bar: long leg parallel to Division, short leg closing it at the street end
    for u0, u1, d0, d1 in ((1.9, 7.4, -5.35, -4.75), (6.8, 7.4, -7.0, -5.35)):
        m = q((u0 + u1) / 2, (d0 + d1) / 2); box("PANEL", m + UP * .52, (u1 - u0, 1.04, d1 - d0), srgb(226, 170, 120), R=R, skip="bt"); box("LACQ", m + UP * 1.07, (u1 - u0 + .16, .07, d1 - d0 + .16), WHITE, R=R, skip=""); mark("PROP", m + UP * .55, R, (u1 - u0, 1.1, d1 - d0))
    for i in range(6): p = q(2.3 + .88 * i, -4.38); stool(p[0], p[2]); tube("PAINT", q(2.5 + .8 * i, -4.95, 1.10), q(2.5 + .8 * i, -4.95, 1.28), .035, .03, 6, (srgb(190, 120, 30), srgb(230, 230, 220), srgb(150, 30, 30))[i % 3], True)
    # pool table under two cone lamps
    p = q(12.4, -3.6); box("PAINT", p + UP * .66, (2.35, .30, 1.32), srgb(52, 34, 30), R=R, skip=""); box("WOOD", p + UP * .82, (2.46, .06, 1.43), srgb(112, 54, 38), R=R, skip=""); T("FELT", [q(12.4 + a, -3.6 + b, .856) for a, b in ((-1.08, -.57), (1.08, -.57), (1.08, .57), (-1.08, .57))], WHITE, UP); [box("PAINT", p + R @ V(a, .25, b), (.18, .52, .18), SOOT, R=R, skip="bt") for a in (-.85, .85) for b in (-.42, .42)]; mark("PROP", p + UP * .43, R, (2.46, .86, 1.43))
    for a in (-.45, .45): e = p + R @ V(a, 0, 0); tube("PAINT", e + UP * 1.72, e + UP * 1.95, .30, .05, 8, srgb(150, 74, 40)); E("warm", [e + V(.28 * math.cos(t), 1.73, .28 * math.sin(t)) for t in np.arange(8) * math.pi / 4], -UP); tube("STEEL", e + UP * 1.95, e + UP * 2.95, .012, .012, 3, BLACK)
    for u, d in ((8.6, -1.25), (10.6, -1.20), (15.0, -2.0)):
        t = q(u, d); tube("LACQ", t + UP * 1.02, t + UP * 1.07, .36, .36, 12, WHITE, True); tube("STEEL", t, t + UP * 1.02, .045, .045, 5, BLACK); tube("STEEL", t, t + UP * .03, .26, .24, 8, BLACK, True); [stool(t[0] + .58 * math.cos(k), t[2] + .58 * math.sin(k)) for k in (.6 + u, 3.7 + u)]; mark("PROP", t + UP * .5, None, (.7, 1.07, .7))
    # round table with captain's chairs, kegs in the corner, rack of balls, bottles along the back bar
    t = q(9.5, -5.55); tube("LACQ", t + UP * .70, t + UP * .75, .58, .58, 14, WHITE, True); tube("WOOD", t, t + UP * .70, .07, .07, 6, SOOT); tube("WOOD", t, t + UP * .05, .30, .22, 8, SOOT, True); mark("PROP", t + UP * .38, None, (1.1, .76, 1.1)); [chair(t + V(.82 * math.cos(a), 0, .82 * math.sin(a)), math.pi / 2 - a) for a in (.5, 2.1, 3.7, 5.3)]
    for i in range(5): k = q(15.3 - .48 * (i % 3), -6.6 + .48 * (i // 3)); tube("METAL", k, k + UP * .58, .20, .20, 10, GALV, True); tube("PAINT", k + UP * .24, k + UP * .34, .205, .205, 10, srgb(170, 30, 34))
    for i in range(10): a, b = (.0, 0) if i == 0 else (.62 + .05 * ((i - 1) % 3), .05 * ((i - 1) // 3 - 1)); k = q(12.1 + a, -3.6 + b, .882); r = .026; E(("white", "amber", "blue", "red", "magenta", "amber", "green", "red", "amber", "blue")[i], [k + V(0, r, 0), k + V(r, 0, 0), k + V(0, 0, r), k + V(-r, 0, 0), k + V(0, 0, -r)], faces=[(0, 2, 1), (0, 3, 2), (0, 4, 3), (0, 1, 4)])
    for r in range(2):
        box("WOOD", q(4.3, z + .13, 1.28 + .48 * r), (3.5, .04, .22), OAK, R=R, skip="")
        for i in range(17): k = q(2.75 + .195 * i, z + .15, 1.30 + .48 * r); h = .20 + .07 * ((i * 7 + r) % 4) / 3; tube("PAINT", k, k + UP * h, .036, .032, 5, (srgb(150, 84, 24), srgb(206, 210, 200), srgb(46, 96, 56), srgb(110, 26, 22), srgb(196, 150, 60))[(i * 3 + r) % 5]); tube("PAINT", k + UP * h, k + UP * (h + .09), .032, .012, 5, srgb(40, 36, 34), True)
    for u in (4.9, 7.6, 10.3, 13.0): box("BEAM", q(u, (di + z) / 2, 2.74), (.17, .30, ROOM_D - .3), srgb(255, 150, 130), R=R, skip="")
    for d in (-1.9, -3.7):                              # fairy lights swagged between the beams
        for i in range(21): u = 3.2 + i * .58; s = abs(math.sin((u - 4.9) / 2.7 * math.pi)); k = q(u, d, 2.60 - .24 * s); r = .024; sw = ("warm", "red", "warm", "blue", "warm", "green")[i % 6]; P = [k + UP * r * 1.5, k + V(r, 0, 0), k + V(0, 0, r), k + V(-r, 0, 0), k + V(0, 0, -r), k - UP * r * 1.5]; E(sw, P, faces=[(0, 2, 1), (0, 3, 2), (0, 4, 3), (0, 1, 4), (5, 1, 2), (5, 2, 3), (5, 3, 4), (5, 4, 1)])
    for i, sw in enumerate(("magenta", "red", "blue")): u = 1.2 + i * 2.7; E(sw, back.r(u, u + 1.1, F + 2.72, F + 2.76, .03), back.n)           # neon wash over the back bar
    S("BUD", [RE.p(D(d), F + v, di - .02) for d, v in ((5.35, 1.85), (6.75, 1.85), (6.75, 2.69), (5.35, 2.69))])
    S("PABST", [RN.p(8.55, F + 1.75, di - .02), RN.p(7.75, F + 1.75, di - .02), RN.p(7.75, F + 2.55, di - .02), RN.p(8.55, F + 2.55, di - .02)]); S("FISH", [RN.p(11.9, F + 1.9, di - .02), RN.p(10.5, F + 1.9, di - .02), RN.p(10.5, F + 2.6, di - .02), RN.p(11.9, F + 2.6, di - .02)])


# ------------------------------------------------------------------------------------------------ 2416 SE Division, 1902
def window_white(w, h, lights, k, d=0.0, region="HOMEA", sub=(0, 0, 1, 1)):
    """White-cased house window with blinds or curtains lit from behind."""
    casing(w, h, d, .04, TRIMW, .11); jamb(w, h, d, d - .09, "PAINT", TRIMW); sashbars(w, h, d - .08, TRIMW, [h[0] + (h[1] - h[0]) * q for q in lights], t=.05, deep=.045); S(region, w.r(h[0], h[1], h[2], h[3], d - .13), sub=sub)


def build_house():
    global OBJ
    OBJ = "House2416_Building"
    w = HN; L = w.L; lo = min(lowest(q) for q in (HN, HW, HS, HE)); v1 = G + 3.62; c = L / 2; zr = -6.0; up = -.90                                      # upper gable stands .9 m behind the ground-floor front; the rear block starts 6 m back
    g1, g2, g3 = (c - .72, c + .98), (c - .55, c + .55), (c - 4.02, G + 4.80); B0, B1, B2 = (c - 4.02, G + 4.80), (c - 3.32, G + 6.95), (c, 38.30)
    # ground floor
    A, TR = (.62, 1.66, G + 1.66, G + 3.02), (4.42, 7.62, G + 1.70, G + 3.20); A2 = (2.12, 3.16, *A[2:])
    w.skin("LAP", 0, L, lo, v1, [A, A2, TR], col=MAUVE); w.b("PAINT", A[1] + .11, A2[0] - .11, A[2] - .11, A[3] + .11, 0, .035, TRIMW, bottom=True); window_white(w, A, (), 0, 0, "HOMEA", (0, 0, .5, 1)); window_white(w, A2, (), 1, 0, "HOMEA", (.5, 0, 1, 1)); window_white(w, TR, (.25, .75), 2, 0, "HOMEB")
    w.b("PAINT", .02, L - .02, v1, v1 + .30, 0, .05, FASC, ends=True); S("N2416", w.r(.16, 1.0, v1 + .01, v1 + .29, .056)); w.b("PAINT", 0, L, lo, G + .55, 0, .03, mul(MAUVE, .9)); S("VENT", w.r(.55, .95, G + .28, G + .46, .036), sub=(0, 0, 1, .4))
    for q in (HE, HW, HS): q.q("LAP", 0, q.L, lo, v1 + .46, 0, MAUVE)
    for q in (HN, HE, HW, HS): foundation(q, lo)
    for u in (.06, L - .06): w.b("PAINT", u - .06, u + .06, lo, v1, 0, .03, MAUVE)
    # pent roof between the storeys
    y0, y1 = v1 + .34, v1 + .98; T("SHING", [w.p(-.35, y0, .42), w.p(L + .35, y0, .42), w.p(L + .05, y1, up), w.p(-.05, y1, up)], SOOT, UP + w.n * .3, w.u); w.b("METAL", -.35, L + .35, y0 - .15, y0 + .02, .42, .54, FASC, bottom=True); T("PAINT", [w.p(-.35, y0 - .12, .42), w.p(L + .35, y0 - .12, .42), w.p(L + .35, y0 - .12, 0), w.p(-.35, y0 - .12, 0)], FASC, -UP, w.u)
    for u, s in ((-.35, -1), (L + .35, 1)): T("PAINT", [w.p(u, y0 - .14, .42), w.p(u - s * .30, y1 - .1, up), w.p(u - s * .30, y1, up), w.p(u, y0 + .02, .42)], FASC, w.u * s)
    tube("METAL", w.p(L - .18, lo + .3, .09), w.p(L - .18, y0 - .1, .09), .04, .04, 6, FASC)
    # upper gable wall, windows, broad white bargeboards
    gp = lambda s: [(c + s * (c - p[0]), p[1]) for p in (B0, B1, B2)]; UPW, ATT = (c - .80, c + .88, G + 4.86, G + 6.52), (c - .52, c + .52, G + 7.34, G + 7.96); lft, rgt = gp(-1), gp(1); rows = sorted({y1 - .05, UPW[2], UPW[3], B1[1], ATT[2], ATT[3], B2[1]})
    edge = lambda v: 4.02 if v <= B0[1] else 4.02 - .70 * (v - B0[1]) / (B1[1] - B0[1]) if v <= B1[1] else 3.32 * (B2[1] - v) / (B2[1] - B1[1])
    for a, b in zip(rows, rows[1:] + [rows[-1]]):
        if b <= a: continue
        cut = next((h for h in (UPW, ATT) if h[2] <= a + 1e-6 and b <= h[3] + 1e-6), None); spans = [(-1, cut[0]), (cut[1], 1)] if cut else [(-1, 1)]
        for l, r in spans: P = [(c - edge(a) if l == -1 else l, a), (c + edge(a) if r == 1 else r, a), (c + edge(b) if r == 1 else r, b), (c - edge(b) if l == -1 else l, b)]; poly("LAP", w, P if b < B2[1] - 1e-6 else P[:2] + [(c, b)], up, MAUVE)
    window_white(w, UPW, (.5,), 3, up, "HOMEB", (.25, 0, .75, 1)); window_white(w, ATT, (.5,), 4, up, "HOMEA", (.2, .4, .8, 1))
    ov = up + .28; ins = lambda P: [(P[0][0] + (c - P[0][0]) * .085, P[0][1]), (P[1][0] + (c - P[1][0]) * .10, P[1][1] - .16), (c, P[2][1] - .42)]
    for P in (lft, rgt):
        Q = ins(P)
        for i in (0, 1):
            poly("PAINT", w, [P[i], P[i + 1], Q[i + 1], Q[i]], ov, TRIMW); a, b = P[i], P[i + 1]; o = w.u * (-1 if P is lft else 1) + UP * (.3 if i == 0 else 1.2)
            T("PAINT", [w.p(*Q[i], ov), w.p(*Q[i + 1], ov), w.p(*Q[i + 1], up), w.p(*Q[i], up)], mul(TRIMW, .7), -o)
            T("CORR", [w.p(a[0], a[1] + .05, ov + .02), w.p(b[0], b[1] + .05, ov + .02), w.p(b[0], b[1] + .05, zr - .4), w.p(a[0], a[1] + .05, zr - .4)], srgb(206, 212, 218), o, w.n); T("PAINT", [w.p(a[0], a[1], ov + .02), w.p(b[0], b[1], ov + .02), w.p(b[0], b[1] + .05, ov + .02), w.p(a[0], a[1] + .05, ov + .02)], GALV, w.n)
    for s, P in ((-1, lft), (1, rgt)): T("LAP", [w.p(P[0][0], y1 - .6, up), w.p(P[0][0], y1 - .6, zr), w.p(P[0][0], P[0][1], zr), w.p(P[0][0], P[0][1], up)], MAUVE, w.u * s); T("SHING", [w.p(c + s * (c + .05), v1 + .44, up), w.p(c + s * (c + .05), v1 + .44, zr), w.p(P[0][0], y1 - .3, zr), w.p(P[0][0], y1 - .3, up)], SOOT, UP)
    # shed dormers break out of the gambrel's steep slopes two metres back: their cheeks show either side of the gable in the photograph
    for s in (-1, 1):
        k = lambda a, v, d: w.p(c + s * a, v, d); da = up - 1.0; ew, er = B1[1] - .14, B2[1] - 2.2 * (B2[1] - B1[1]) / 3.32
        T("LAP", [k(4.16, y1 - .5, da), k(4.16, y1 - .5, zr), k(4.16, ew, zr), k(4.16, ew, da)], MAUVE, w.u * s); T("LAP", [k(4.0, y1 - .5, da), k(4.16, y1 - .5, da), k(4.16, ew, da), k(3.30, B1[1], da)], MAUVE, w.n); T("LAP", [k(3.30, B1[1], da), k(4.16, ew, da), k(2.2, er, da)], MAUVE, w.n)
        T("CORR", [k(4.42, ew - .02, da + .18), k(4.42, ew - .02, zr), k(2.1, er + .11, zr), k(2.1, er + .11, da + .18)], srgb(206, 212, 218), w.u * s * .3 + UP, w.n); T("PAINT", [k(4.42, ew - .16, da + .18), k(4.42, ew - .02, da + .18), k(2.1, er + .11, da + .18), k(2.1, er - .03, da + .18)], TRIMW, w.n); T("PAINT", [k(4.42, ew - .16, da + .18), k(4.42, ew - .16, zr), k(4.42, ew - .02, zr), k(4.42, ew - .02, da + .18)], TRIMW, w.u * s)
    # rear block: ridge parallel to the street, standing a little wider than the gambrel
    ev, rv = G + 6.60, 37.95; zb = -HE.L; m = (zr + zb) / 2
    for s in (-1, 1): u = c + s * c; T("LAP", [w.p(u, v1 + .40, zr), w.p(u, v1 + .40, zb), w.p(u, ev, zb), w.p(u, rv, m), w.p(u, ev, zr)], MAUVE, w.u * s)
    for d, o in ((zr, w.n), (zb, -w.n)): T("LAP", [w.p(0, v1 + .40, d), w.p(L, v1 + .40, d), w.p(L, ev, d), w.p(0, ev, d)], MAUVE, o); k = .35 * (rv - ev) / abs(m - zr); e = d + (.35 if d == zr else -.35); T("CORR", [w.p(-.3, ev - k + .06, e), w.p(L + .3, ev - k + .06, e), w.p(L + .3, rv + .06, m), w.p(-.3, rv + .06, m)], srgb(226, 230, 232), o * .4 + UP, w.u); w.q("PAINT", -.3, L + .3, ev - k - .14, ev - k + .06, e, TRIMW, d == zb)
    for s in (-1, 1):
        u = c + s * (c + .3)
        for d in (zr + .35, zb - .35): e = ev - .35 * (rv - ev) / abs(m - zr); T("PAINT", [w.p(u, e - .14, d), w.p(u, rv - .14, m), w.p(u, rv + .06, m), w.p(u, e + .06, d)], TRIMW, w.u * s)
    window_white(HE, (1.6, 2.8, G + 4.7, G + 6.1), (.5,), 5, 0, "HOMEA", (0, 0, .5, 1)); window_white(HS, (2.2, 3.8, G + 1.6, G + 3.0), (.5,), 6, 0, "HOMEB", (.1, 0, .6, 1)); window_white(HS, (4.9, 6.3, G + 4.7, G + 6.1), (.5,), 7, 0, "HOMEA", (.5, 0, 1, 1)); window_white(HW, (4.0, 5.2, G + 1.6, G + 3.0), (.5,), 8, 0, "HOMEA", (0, 0, .5, 1))
    tube("METAL", w.p(c + 2.3, rv - 1.0, m + 1.0), w.p(c + 2.3, rv + .55, m + 1.0), .09, .09, 6, SOOT, True)
    # carport over the driveway: brown shingles in front, grey metal behind, posts on the tavern side
    x0, x1 = _h[1][0], _h[1][0] + 2.62; ya, yb = G + 3.25, G + 2.72
    for z0, z1, nm, col in ((668.9, 675.4, "SHING", srgb(132, 92, 78)), (675.4, 679.6, "CORR", srgb(170, 174, 176))):
        T(nm, [(x0, ya, z1), (x1, yb, z1), (x1, yb, z0), (x0, ya, z0)], col, UP, V(0, 0, 1)); T("WOOD", [(x0, ya - .14, z1), (x1, yb - .14, z1), (x1, yb - .14, z0), (x0, ya - .14, z0)], TIMBER, -UP)
    T("PAINT", [(x0, ya - .16, 668.9), (x1, yb - .16, 668.9), (x1, yb + .02, 668.9), (x0, ya + .02, 668.9)], FASC, V(0, 0, -1)); T("PAINT", [(x1, yb - .16, 668.9), (x1, yb - .16, 679.6), (x1, yb + .02, 679.6), (x1, yb + .02, 668.9)], FASC, V(1, 0, 0))
    for z in (669.1, 672.5, 676.0, 679.4): x = x1 - .12; y = dem(x, z); box("WOOD", (x, (y + yb) / 2 - .1, z), (.10, yb - y, .10), FASC, skip="bt"); mark("POLE", (x, y, z), None, (.20, yb - y, .20))


# ------------------------------------------------------------------------------------------------ Langlitz Leathers
def awning(w, v1=3.90, v0=2.62, out=1.05):
    """Ribbed metal awning with hipped ends and black end stripes, scaled off the square-on photograph."""
    a0, a1, b0, b1 = .38, w.L - .38, -.02, w.L + .02; top, low = FL + v1, FL + v0; A = lambda t, e: w.p(e[0] + (e[1] - e[0]) * t, top + (low - top) * t, .03 + (out - .03) * t); l, r = (a0, b0), (a1, b1)
    T("CORR", [A(1, l), A(1, r), A(0, r), A(0, l)], AWN, w.n + UP, w.u); T("PAINT", [A(1, l) - UP * .03, A(1, r) - UP * .03, A(0, r) - UP * .03, A(0, l) - UP * .03], srgb(150, 146, 130), -w.n - UP, w.u); w.q("CORR", b0, b1, low - .11, low, out, AWN)
    n = 42                                              # standing seams in relief
    for i in range(1, n):
        t = i / n; a, b = A(1, (0, b0 + (b1 - b0) * t)), A(0, (a0 + (a1 - a0) * t, 0)); k = unit(np.cross(w.u, a - b)); k = k if k @ UP > 0 else -k; h = w.u * .012; T("PAINT", [a - h + k * .03, a + h + k * .03, b + h + k * .03, b - h + k * .03], AWN, k, w.u)
        for s in (-1, 1): T("PAINT", [a + h * s, a + h * s + k * .03, b + h * s + k * .03, b + h * s], mul(AWN, .72), w.u * s)
    for s, e in ((-1, l), (1, r)):
        q = lambda d: w.p(e[1], low, d); T("CORR", [q(.03), q(out), A(0, e)], AWN, w.u * s + UP * .3); T("CORR", [q(.03) - UP * .11, q(out) - UP * .11, q(out), q(.03)], AWN, w.u * s)
        for k in (.10, .36): d = -s * k; T("PAINT", [A(1, (0, e[1] + d)) + w.n * .012, A(1, (0, e[1] + d - s * .12)) + w.n * .012, A(0, (e[0] + d * .8 - s * .12, 0)) + w.n * .012 + UP * .01, A(0, (e[0] + d * .8, 0)) + w.n * .012 + UP * .01], BLACK, w.n + UP)
        for k in (.18, .48, .78): a, b = q(k * out + .03) + w.u * s * .012, q(k * out + .17) + w.u * s * .012; t = A(0, e) + w.u * s * .012; T("PAINT", [a, b, t + (b - t) * .25, t + (a - t) * .25], BLACK, w.u * s + UP * .3)
    for u in (.9, w.L / 2, w.L - .9): tube("STEEL", w.p(u, low, out - .03), w.p(u, low + .05, .03), .014, .014, 4, STEEL)


def build_langlitz():
    global OBJ
    OBJ = "Langlitz_Building"
    w = LS; L = w.L; lo = lowest(w); f = FL; hd = f + 2.74; P1, P2, P3 = .64, (5.28, 5.99), 10.70; dp = -.24; st = f + 1.36
    bay1, bay2 = (P1, P2[0], lo, hd), (P2[1], P3, lo, hd); w.skin("STUCCO", 0, L, lo, f + 3.9, [bay1, bay2], col=CREAM); parapet(w, [(0, L_TOP), (L, L_TOP)], f + 3.9, "STUCCO", CREAM, L_TOP - .55, cap=BLACK)
    for h in (bay1, bay2): jamb(w, h, 0, dp, "STUCCO", CREAM, sill=False)
    # west bay: three barred windows on a flagstone dado; east bay: the double door between folded gates, one window each side
    wa = [(.86, 2.12, st + .06, f + 2.44), (2.36, 3.64, st + .06, f + 2.44), (3.88, 5.20, st + .06, f + 2.44)]; dr = (7.46, 9.12, f, f + 2.34); wb = [(6.10, 7.30, st + .06, f + 2.44), (9.28, 10.58, st + .06, f + 2.44)]
    for (a, b, _, _), hs in ((bay1, wa), (bay2, wb)):
        ds = [dr] if hs is wb else []; w.skin("FLAG", a, b, lo, st, [(q[0] - .06, q[1] + .06, f - .05, st) for q in ds], dp + .06); T("PLINTH", [w.p(a, st, dp + .06), w.p(b, st, dp + .06), w.p(b, st, dp), w.p(a, st, dp)], WHITE, UP, w.u); w.skin("WOOD", a, b, st, hd, hs + [(q[0] - .06, q[1] + .06, st, q[3] + .06) for q in ds], dp, srgb(140, 114, 84))
        for h in hs:
            jamb(w, h, dp, dp - .08, "PAINT", TIMBER); sashbars(w, h, dp - .07, GALV, t=.045, deep=.03); n = 8
            for i in range(1, n): u = h[0] + (h[1] - h[0]) * i / n; w.b("STEEL", u - .010, u + .010, h[2], h[3], dp + .002, dp + .022, BLACK, top=False)
            for v in (h[2] + .12, h[3] - .12): w.q("STEEL", h[0], h[1], v - .012, v + .012, dp + .018, BLACK)
    S("LOPEN", w.r(2.98, 3.52, f + 2.05, f + 2.39, dp + .03)); S("STICK", w.r(2.42, 2.74, f + 1.50, f + 1.90, dp + .012), sub=(0, 0, .3, .5))
    u0, u1 = dr[:2]; m = (u0 + u1) / 2; T("CONC", [w.p(u0, f, .02), w.p(u1, f, .02), w.p(u1, f, dp - .1), w.p(u0, f, dp - .1)], WHITE, UP, w.u); jamb(w, (u0 - .06, u1 + .06, f, f + 2.40), dp + .06, dp - .06, "PAINT", TRIMW, sill=False)
    for a, b in ((u0, m - .01), (m + .01, u1)):
        sashbars(w, (a, b, f + .02, f + 2.34), dp - .05, TRIMW, vs=(f + .28,), t=.085); w.q("PAINT", a + .08, b - .08, f + .10, f + .28, dp - .02, TRIMW); S("LPOST", w.r(a + .17, b - .17, f + .42, f + 1.18, dp - .028))
    S("N2443", w.r(u0 + .24, u0 + .60, f + 1.90, f + 2.08, dp - .028)); [tube("METAL", w.p(m + s * .07, f + .95, dp + .04), w.p(m + s * .07, f + 1.25, dp + .04), .013, .013, 5, CHROME) for s in (-1, 1)]
    for a, b in ((u0 - .86, u0 - .08), (u1 + .08, u1 + .86)):                                                          # folding steel gates, pushed back
        for i in range(8): u = a + (b - a) * i / 7; w.b("STEEL", u - .012, u + .012, f + .04, f + 2.36, .01, .034, BLACK)
        for v in (.06, .62, 1.18, 1.74, 2.32): w.q("STEEL", a, b, f + v, f + v + .03, .035, BLACK)
    w.q("PAINT", 0, L, hd, hd + .02, .001, CREAM); roombox(w, P1 - .2, P2[0] + .3, f, f + 2.85, dp - .09, -4.6, "JACKETS", (0, 0, .75, 1), srgb(226, 212, 184), srgb(200, 150, 110), 2); roombox(w, P2[1] - .4, P3 + .3, f, f + 2.85, dp - .09, -4.6, "LSHOP", (.05, 0, .8, 1), srgb(226, 212, 184), srgb(200, 150, 110), 2)
    for u, z, s in ((1.9, -1.5, 1.5), (4.0, -1.9, 1.3)): k = w.p(u, f, z); box("WOOD", k + UP * .46, (s, .92, .55), OAK, R=rot_w(w)); mark("PROP", k + UP * .46, rot_w(w), (s, .92, .55))
    awning(w)
    # painted signs: two ovals, the motto, script on the piers, big script on the side walls
    for u in (1.20, 9.84): picture("OVAL", w, ellipse(u, f + 4.33, .77, .385, 24), .012, (u - .78, u + .78, f + 4.33 - .395, f + 4.33 + .395))
    S("WORLD", w.r(2.95, 8.27, f + 3.92, f + 4.32, .006)); S("LPILA", w.r(.03, .61, f + 1.62, f + 2.03, .006)); S("LPILA", w.r(5.34, 5.93, f + 1.88, f + 2.29, .006)); S("LPILB", w.r(10.77, 11.42, f + 1.52, f + 1.975, .006)); S("PARK", w.r(.12, .56, f + 1.28, f + 1.445, .008))
    # double-faced box sign under its rusted tripod
    u = 6.53; c = w.p(u, f + 4.38, .98); box("STEEL", c, (.30, 1.16, 1.58), BLACK, R=rot_w(w), skip="")
    for s in (-1, 1): q = (w.xz(u + s * .15, .19), w.xz(u + s * .15, 1.77)); k = Wall(*q) if s < 0 else Wall(q[1], q[0]); assert k.n @ w.u * s > .99; S("LSIGN", k.r(.05, k.L - .05, f + 3.86, f + 4.90, .006))
    top = w.p(u, f + 6.25, -.25); [tube("STEEL", w.p(u + a, L_TOP + (-.5 if d < -.3 else .05), d), top, .028, .028, 5, srgb(128, 70, 48)) for a, d in ((-.95, -.12), (.95, -.12), (0, -1.5), (0, -.12))]; tube("METAL", top, w.p(u, f + 4.94, 1.6), .010, .010, 3, GALV); mark("BOX", c, rot_w(w), (.30, 1.16, 1.58))
    # side and rear walls step down with the three roof levels; three barred windows on the driveway side
    z1, z2 = 623.1, 618.1; uw = lambda z: z - _l[0][1]; ue = lambda z: _l[2][1] - z
    wins = [(uw(z), uw(z) + 1.75, f + 1.10, f + 2.60) for z in (627.2, 629.7, 632.2)]; q = LW; b = lowest(q); q.skin("STUCCO", 0, q.L, b, f + 3.0, wins, col=CREAM); parapet(q, [(0, L_REAR), (uw(z2), L_REAR), (uw(z2), L_MID), (uw(z1), L_MID), (uw(z1), L_TOP), (q.L, L_TOP)], f + 3.0, "STUCCO", CREAM, L_REAR - .5, cap=NAVYTRIM); foundation(q, b)
    for i, h in enumerate(wins):
        jamb(q, h, 0, -.14, "STUCCO", CREAM); sashbars(q, h, -.13, srgb(120, 92, 66), ((h[0] + h[1]) / 2,), t=.06); S("LSHOP", q.r(h[0] - .1, h[1] + .1, h[2] - .1, h[3] + .1, -.5), sub=(.1 + .2 * i, .2, .5 + .2 * i, .9)); q.b("STEEL", h[0] - .06, h[1] + .06, h[2] + .02, h[2] + .05, .02, .10, BLACK); q.b("STEEL", h[0] - .06, h[1] + .06, h[3] - .30, h[3] - .27, .02, .10, BLACK)
        for j in range(10): u = h[0] + (h[1] - h[0]) * j / 9; q.b("STEEL", u - .010, u + .010, h[2] - .06, h[3] - .1, .102, .122, BLACK)
    S("LWALL", q.r(uw(636.1), uw(638.5), f + 3.05, f + 4.01, .006)); S("LPILA", q.r(uw(637.3), uw(638.4), f + 1.55, f + 2.32, .006)); S("PARK", q.r(uw(635.6), uw(636.4), f + 2.55, f + 2.85, .006)); [tube("METAL", q.p(uw(z), L_TOP + .05, -.1), q.p(uw(z), L_TOP + .22, .55), .05, .05, 5, GALV, True) for z in (634.0, 637.2)]; tube("METAL", q.p(uw(626.2), b + .4, .06), q.p(uw(626.2), L_TOP - .3, .06), .045, .045, 6, CREAM)
    q = LE; b = lowest(q); parapet(q, [(0, L_TOP), (ue(z1), L_TOP), (ue(z1), L_MID), (ue(z2), L_MID), (ue(z2), L_REAR), (q.L, L_REAR)], b, "STUCCO", CREAM, L_REAR - .5, cap=NAVYTRIM); foundation(q, b); S("LWALL", q.r(1.4, 5.4, f + 2.75, f + 4.35, .006))
    q = LN; b = lowest(q); parapet(q, [(0, L_REAR), (q.L, L_REAR)], b, "STUCCO", CREAM, L_REAR - .5, cap=NAVYTRIM); foundation(q, b); foundation(LS, lowest(LS), mul(WHITE, .95))
    OBJ = "Langlitz_Roof"
    xw, xe = _l[0][0], _l[2][0]; zf, zn = _l[2][1], _l[0][1]
    for a, b, y in ((z1, zf, L_TOP - .50), (z2, z1, L_MID - .45), (zn, z2, L_REAR - .45)): T("ROOF", [(xw + .1, y, b), (xe - .1, y, b), (xe - .1, y, a), (xw + .1, y, a)], WHITE, UP); mark("FLOOR", ((xw + xe) / 2, y - .15, (a + b) / 2), None, (xe - xw - .2, .30, b - a))
    for z, a, b in ((z1, L_MID - .45, L_TOP), (z2, L_REAR - .45, L_MID)): T("STUCCO", [(xw + .02, a, z), (xe - .02, a, z), (xe - .02, b, z), (xw + .02, b, z)], mul(CREAM, .9), V(0, 0, -1)); T("STEEL", [(xw, b + .09, z + .12), (xe, b + .09, z + .12), (xe, b + .09, z - .05), (xw, b + .09, z - .05)], NAVYTRIM, UP)
    y = L_TOP - .50; c = V(-1408.7, y, 629.5); box("METAL", c + UP * .45, (1.35, .9, 1.2), OFFWHITE); S("VENT", [c + V(a * .56, b, .606) for a, b in ((-1, .15), (1, .15), (1, .75), (-1, .75))]); tube("METAL", c + UP * .88, c + UP * .94, .42, .42, 10, GREYST, True); mark("PROP", c + UP * .45, None, (1.35, .9, 1.2)); [tube("METAL", V(x, yy, z), V(x, yy + .5, z), .07, .07, 5, GREYST, True) for x, z, yy in ((-1408.0, 625.6, y), (-1410.9, 634.0, y), (-1405.2, 614.0, L_REAR - .45))]


# ------------------------------------------------------------------------------------------------ planting, paving, street furniture
LEAVES = {"green": srgb(112, 152, 62), "dark": srgb(62, 100, 52), "lime": srgb(158, 178, 70), "straw": srgb(176, 158, 104)}


def blob(c, rx, ry, col, n=6, under=False):
    """Irregular clump of leaves."""
    c = V(*c); y0, y1 = SHEETS["RM_StoneGround"][1]["LEAF"]; t0 = RNG.random() * 6; P, uv, cl = [], [], []; u0 = RNG.random()
    for h, k, sh in ((-.62, .74, .55), (.02, 1.0, .85), (.64, .74, 1.08)):
        for i in range(n): r = k * RNG.uniform(.84, 1.14); t = t0 + 2 * math.pi * i / n; P.append(c + V(rx * r * math.cos(t), ry * (h + RNG.uniform(-.1, .1)), rx * r * math.sin(t))); uv.append((u0 + abs(2 * i / n - 1) * rx * .28, 1 - (y0 + 8 + (y1 - y0 - 16) * (.5 - .42 * h)) / N)); cl.append(mul(col, sh))
    P.append(c + UP * ry); uv.append((u0 + .03, 1 - (y0 + 10) / N)); cl.append(mul(col, 1.2)); fs = [(a * n + i, (a + 1) * n + i, (a + 1) * n + (i + 1) % n, a * n + (i + 1) % n) for a in (0, 1) for i in range(n)] + [(2 * n + i, 3 * n, 2 * n + (i + 1) % n) for i in range(n)]
    if under: fs.append(tuple(range(n)))
    emit("RM_StoneGround", P, uv, cl, fs, True)


def shrub(x, z, r, kind, y=None):
    y = dem(x, z) + .05 if y is None else y; blob((x, y + r * .42, z), r, r * .85, LEAVES[kind])


def pave(name, x0, x1, z0, z1, nx, nz, lift, col=WHITE):
    """Paving draped on the DEM."""
    X, Z = np.linspace(x0, x1, nx + 1), np.linspace(z0, z1, nz + 1)
    for a, b in zip(X, X[1:]):
        for c, d in zip(Z, Z[1:]): T(name, [(x, dem(x, z) + lift, z) for x, z in ((a, d), (b, d), (b, c), (a, c))], col, UP)


def bicycle(x, y, z, yaw, col):
    R = rot_y(yaw); q = lambda a, h, s=0: V(x, y + h, z) + R @ V(s, 0, a); n = 16
    for a in (-.52, .52):
        I, O_ = ([q(a + r * math.cos(t), .34 + r * math.sin(t)) for t in np.arange(n) * 2 * math.pi / n] for r in (.285, .34))
        for s in (1, -1): T_ = [(i, (i + 1) % n, n + (i + 1) % n, n + i)[::s] for i in range(n)]; emit("RM_SidingTrim", [p + R @ V(s * .016, 0, 0) for p in O_ + I], [(.1, 1 - (SHEETS["RM_SidingTrim"][1]["PAINT"][0] + 40) / N)] * (2 * n), RUBBER, T_)
    seat, bar, crank, head = (-.20, .86), (.36, .92), (-.05, .30), (.33, .76)
    for a, b in ((crank, (-.17, .78)), (crank, head), ((-.17, .76), head), (crank, (-.52, .34)), ((-.17, .76), (-.52, .34)), (head, (.52, .34)), (head, bar)): tube("PAINT", q(*a), q(*b), .017, .017, 3, col)
    box("PAINT", q(*seat), (.14, .05, .26), BLACK, R=R, skip="b"); tube("PAINT", q(bar[0], bar[1], -.27), q(bar[0], bar[1], .27), .016, .016, 4, BLACK)


def cone_bush(x, z, r, h, col):
    """Clipped dwarf spruce: a leafy cone with a ragged outline."""
    y = dem(x, z) + .02; y0, y1 = SHEETS["RM_StoneGround"][1]["LEAF"]; n = 14; P, uv, cl = [], [], []
    for j, (k, v) in enumerate(((.92, 0), (1.0, .14), (.90, .36), (.68, .60), (.38, .83), (0, 1.0))):
        for i in range(n + 1): t = 2 * math.pi * ((i % n) + .5 * (j % 2)) / n; s = k * (.96, 1.05, .98, 1.06, .94)[(i % n * 3 + j) % 5]; P.append((x + r * s * math.cos(t), y + h * v, z + r * s * math.sin(t))); uv.append(((i + .5 * (j % 2)) * 2 * math.pi * r * .8 / n / 5.1 + x * .1 % 1, 1 - (y0 + 6 + (y1 - y0 - 12) * (1 - v)) / N)); cl.append(mul(col, .55 + .62 * v))
    m = n + 1; emit("RM_StoneGround", P, uv, cl, [(j * m + i, (j + 1) * m + i, (j + 1) * m + i + 1, j * m + i + 1) for j in range(4) for i in range(n)] + [(4 * m + i, 5 * m + i, 4 * m + i + 1) for i in range(n)], True); mark("PROP", (x, y + h * .4, z), None, (r * 1.5, h * .8, r * 1.5))


def post_sign(x, z, region, w, h, top, face):
    """Parking sign on a round post; face is the direction it is read from."""
    y = walk(x, z); c = V(x, y, z); tube("METAL", c - UP * .05, c + UP * top, .03, .03, 6, GALV, True); tube("METAL", c, c + UP * .06, .11, .07, 8, GREYST, True); n = V(*face); s = np.cross(UP, n)
    S(region, [c + n * .04 + s * a * w / 2 + UP * (top - h + b * h) for a, b in ((-1, 0), (1, 0), (1, 1), (-1, 1))]); T("METAL", [c + n * .034 + s * a * w / 2 + UP * (top - h + b * h) for a, b in ((1, 0), (-1, 0), (-1, 1), (1, 1))], GALV, -n); mark("POLE", (x, y, z), None, (.20, top, .20))


def build_site():
    global OBJ
    OBJ = "ReelMInn_Site"
    # the generated 25th Avenue walk starts 3 m off the surveyed wall, has a lawn strip where Division is paved to the kerb, and is missing outside Langlitz
    xe = _r[1][0]; xw = _r[0][0]; sky = lambda x0, x1, z: T("PLINTH", [(x0, dem(x0, z) - .25, z), (x1, dem(x1, z) - .25, z), (x1, dem(x1, z) + WALK, z), (x0, dem(x0, z) + WALK, z)], WHITE, V(0, 0, 1 if z < 650 else -1))
    pave("CONC", xe - .15, -1419.2, 656.7, 687.2, 1, 8, WALK); pave("CONC", xw, -1418.6, 654.35, 656.7, 5, 1, WALK); pave("CONC", -1419.4, -1401.6, 638.7, 642.05, 6, 1, WALK)
    for x0, x1, z, n in ((xw, -1418.6, 654.35, 5), (-1419.4, -1401.6, 642.05, 6)): X = np.linspace(x0, x1, n + 1); [sky(p, q, z) for p, q in zip(X, X[1:])]
    for x0, x1, z0, z1, n in ((xe - .15, -1419.2, 656.7, 687.2, 4), (xw, -1418.6, 654.35, 656.7, 4), (-1419.4, -1401.6, 638.7, 642.05, 4)):
        for i in range(n):
            lx, lz = (x1 - x0, (z1 - z0) / n) if z1 - z0 > x1 - x0 else ((x1 - x0) / n, z1 - z0); x = (x0 + x1) / 2 if lx == x1 - x0 else x0 + lx * (i + .5); z = (z0 + z1) / 2 if lz == z1 - z0 else z0 + lz * (i + .5); mark("FLOOR", (x, walk(x, z) - .15, z), None, (lx, .30, lz))
    # house forecourt, tavern-side asphalt drive, gravel bed with the two clipped spruces of the photograph; Langlitz's drive
    pave("CONC", -1446.2, -1441.3, 657.6, 665.95, 1, 3, .05); pave("ASPH", -1441.3, xw + .05, 657.6, 679.7, 1, 5, .05, srgb(220, 220, 224)); pave("GRAVEL", -1452.0, -1446.2, 657.6, 665.95, 2, 3, .06); pave("ASPH", -1417.7, _l[0][0] + .05, 610.0, 638.7, 1, 6, .05, srgb(210, 210, 214))
    cone_bush(-1447.5, 659.1, .95, 1.75, LEAVES["lime"]); cone_bush(-1449.9, 659.3, 1.0, 1.9, LEAVES["lime"])
    for x, z, r, k in ((-1451.3, 662.0, .55, "straw"), (-1450.9, 664.4, .7, "dark"), (-1446.9, 664.9, .45, "green"), (-1451.2, 668.2, .8, "dark"), (-1451.1, 671.5, .7, "green"), (-1451.4, 674.6, .8, "dark"), (-1451.3, 677.8, .75, "green"), (-1448.0, 680.7, .8, "dark"), (-1445.2, 680.9, .7, "green")): shrub(x, z, r, k)
    # cedar fence closing the side yard west of the house, as in the photograph
    g = Wall((-1450.5, 667.3), (-1452.0, 667.3)); y = dem(-1451.2, 667.3)
    for i in range(10): u = g.L * (i + .08) / 10; [g.b("WOOD", u, u + .125, y - .05, y + 1.62 + .03 * (i % 2), -.02, 0, srgb(150, 118, 88))]
    [g.b("WOOD", 0, g.L, y + v, y + v + .09, -.07, -.02, srgb(130, 100, 74)) for v in (.3, 1.25)]; solid(g, 0, g.L, y - .1, y + 1.65, -.07, 0, "PROP")
    # picnic tables and umbrellas on both sidewalks
    n = RN.n; yaw = math.atan2(-RN.u[2], RN.u[0])
    for u, col in ((6.3, JIM), (8.7, None), (11.0, TURKEY), (13.4, None)):
        p = RN.p(u, 0, 1.08); y = walk(p[0], p[2]); picnic(p[0], p[2], yaw, y)
        if col: umbrella(p[0], y, p[2], col)
    for d, col in ((4.3, JIM), (6.9, None)):
        p = RE.p(D(d), 0, 1.45); y = walk(p[0], p[2]); picnic(p[0], p[2], math.pi / 2, y)
        if col: umbrella(p[0], y, p[2], col)
    # sticker-plastered dumpster and recycling carts, rolled round to the drive
    c = V(xw - 1.05, dem(xw - 1.05, 660.4) + .06, 660.4); A = [(-.75, .12), (.75, .12), (.90, 1.10), (-.90, 1.10)]; brown = srgb(84, 54, 46)
    for s in (-1, 1): S("STICK", [c + V(a * s, h, s * (.55 if h < 1 else .62)) for a, h in A], sub=(0, 0, 1, 1)); T("PAINT", [c + V(s * a, h, b) for a, h, b in ((.75, .12, -.55), (.75, .12, .55), (.90, 1.10, .62), (.90, 1.10, -.62))], brown, V(s, 0, 0))
    T("PAINT", [c + V(a, 1.14, b) for a, b in ((-.92, .64), (.92, .64), (.92, -.64), (-.92, -.64))], SOOT, UP); box("STEEL", c + UP * 1.10, (1.90, .07, 1.32), brown); mark("PROP", c + UP * .58, None, (1.8, 1.16, 1.25))
    for z in (662.4, 663.3): x = xw - .55; b = V(x, dem(x, z) + .05, z); box("PAINT", b + UP * .52, (.62, .96, .60), BIN); box("PAINT", b + UP * 1.03, (.70, .08, .68), mul(BIN, 1.2)); mark("PROP", b + UP * .53, None, (.66, 1.06, .64))
    # Langlitz: motorcycle parking signs, flag, a bicycle with a red crate, gas meter, iron gate to the side garden
    for x in (-1412.4, -1407.7): post_sign(x, 640.9, "MOTOP", .40, .62, 1.75, (0, 0, 1))
    c = V(-1401.0, walk(-1401.0, 639.9), 639.9); tube("METAL", c, c + UP * 3.3, .024, .018, 5, GALV, True); mark("POLE", c, None, (.20, 3.3, .20))
    for i in range(3): a, b = i / 3, (i + 1) / 3; g = lambda t: c + V(-.05 - .62 * t * (1 - .25 * t), 3.15 - .45 * t, .12 * math.sin(5 * t)); q = [g(a) - UP * 1.25 + V(.18 * a, 0, 0), g(b) - UP * 1.25 + V(.18 * b, 0, 0), g(b), g(a)]; S("FLAGUS", [q[1], q[0], q[3], q[2]], sub=(1 - b, 0, 1 - a, 1)); S("FLAGUS", q, sub=(a, 0, b, 1))
    x, z = -1408.3, 641.35; y = walk(x, z); bicycle(x, y, z, math.pi / 2, srgb(64, 66, 74)); S("CRATE", [V(x - .72 + a * .36, y + .76 + b * .22, z + .156) for a, b in ((0, 0), (1, 0), (1, 1), (0, 1))]); box("PAINT", (x - .54, y + .87, z), (.35, .23, .30), srgb(196, 36, 34)); mark("PROP", (x, y + .5, z), None, (1.7, 1.0, .5))
    b = LS.p(.10, FL + .35, .16); box("METAL", b, (.26, .34, .20), GALV, skip=""); tube("METAL", b - UP * .5, b, .025, .025, 5, GALV); tube("METAL", b + V(.16, -.5, 0), b + V(.16, .1, 0), .025, .025, 5, GALV)
    g = Wall((-1401.75, 638.6), (-1399.0, 638.6)); y = dem(-1400.4, 638.6)
    for i in range(12): u = g.L * i / 11; r = .05 if i in (0, 11) else .016; g.b("STEEL", u - r / 2, u + r / 2, y, y + (1.65 if r < .05 else 1.8), 0, r, srgb(190, 176, 140), ends=r == .05); T("STEEL", [g.p(u + e, v, 0) for e, v in ((-r / 2, y), (r / 2, y), (r / 2, y + 1.65), (-r / 2, y + 1.65))], srgb(190, 176, 140), -g.n)
    for v in (.2, 1.45): g.b("STEEL", 0, g.L, y + v, y + v + .04, 0, .03, srgb(190, 176, 140), bottom=True)
    solid(g, 0, g.L, y - .2, y + 1.7, -.04, .04, "PROP"); cone_bush(-1400.2, 637.3, .7, 1.5, LEAVES["dark"])


# ------------------------------------------------------------------------------------------------ colliders
def colliders():
    t = Y_E; B = Y_SKIRT
    solid(RN, NOTCH, RN.L, B, t, -.26, .05); solid(RE, 0, D(24.40) + .5, B, t, -.26, 0); solid(RE, D(18.70) - .5, D(NOTCH), B, t, -.26, .05); solid(RE, D(24.40) + .5, D(18.70) - .5, FN + 2.78, t, -.26, 0); solid(RE, D(24.40) + .5, D(18.70) - .5, B, FN + 2.78, -1.7, -1.5)
    for u in (D(24.40) + .5, D(18.70) - .5): mark("BOX", RE.p(u, (B + FN + 2.8) / 2, -.75), rot_w(RE), (.12, FN + 2.8 - B, 1.5))
    for w in (RW, RS): solid(w, 0, w.L, B, t, -.26, 0)
    for w, a, b in ((RN, 0, NOTCH), (RE, D(NOTCH), RE.L)): solid(w, a, b, Y_HEAD, t, -.26, .05)                       # header and gable over the open corner
    c = RN.p(POST / 2, 0, -POST / 2); mark("BOX", c + UP * ((B + Y_HEAD) / 2), rot_w(RN), (POST + .05, Y_HEAD - B, POST + .05)); solid(NS_, 0, NOTCH, B, Y_HEAD + .2, -.16, .02); solid(NW_, DOORWAY[1], NOTCH, B, Y_HEAD + .2, -.16, .02); solid(NW_, -.1, DOORWAY[0], B, Y_HEAD + .2, -.16, .02); solid(NW_, DOORWAY[0], DOORWAY[1], DOORWAY[3], Y_HEAD + .2, -.16, .02)
    mark("FLOOR", RN.p(NOTCH / 2, F - .17, -NOTCH / 2), rot_w(RN), (NOTCH, .30, NOTCH)); mark("FLOOR", RE.p((D(24.40) + D(18.70)) / 2, FN - .16, -.75), rot_w(RE), (4.6, .30, 1.5))
    for w in (HN, HE, HS, HW): solid(w, 0, w.L, B, G + 4.1, -.2, 0)
    ym = (G + 4.0 + 36.0) / 2; mark("BOX", HN.p(HN.L / 2, ym, -3.5), rot_w(HN), (8.0, 36.0 - G - 4.0, 5.2)); mark("BOX", HN.p(HN.L / 2, ym, (-6.0 - HE.L) / 2), rot_w(HN), (HN.L, 36.0 - G - 4.0, HE.L - 6.0)); mark("FLOOR", HN.p(HN.L / 2, 36.1, -HE.L / 2), rot_w(HN), (6.6, .3, HE.L - 1)); mark("FLOOR", (_h[1][0] + 1.31, G + 2.95, 674.2), None, (2.6, .2, 10.7))
    w = LS; dr = (7.40, 9.18)
    for a, b, v0, v1 in ((0, dr[0], B, L_TOP), (dr[1], w.L, B, L_TOP), (dr[0], dr[1], FL + 2.40, L_TOP), (dr[0], dr[1], B, FL + 2.36)): solid(w, a, b, v0, v1, -.34, 0)
    for w in (LE, LN, LW): solid(w, 0, w.L, B, L_MID if w is not LN else L_REAR, -.26, 0)
    mark("FLOOR", LS.p(LS.L / 2, FL - .15, -2.4), rot_w(LS), (LS.L - .4, .30, 4.6)); mark("BOX", LS.p(LS.L / 2, FL + 3.25, .53), rot_w(LS), (LS.L, 1.3, 1.0))


def build():
    build_tavern(); build_workshops(); build_reel_roof(); build_bar(); build_house(); build_langlitz(); build_site(); colliders(); clean(); return check_geometry()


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


# ------------------------------------------------------------------------------------------------ lettering: a small TrueType outline reader
class Font:
    def __init__(s, names):
        for p, idx in [(Path(r) / (n if isinstance(n, str) else n[0]), 0 if isinstance(n, str) else n[1]) for n in names for r in ("/System/Library/Fonts/Supplemental", "/System/Library/Fonts", "/usr/share/fonts/truetype/dejavu", "C:/Windows/Fonts")]:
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


FONTS = {"heavy": ["Arial Black.ttf", "Arial Bold.ttf", "DejaVuSans-Bold.ttf", "ariblk.ttf"], "sans": ["Arial Bold.ttf", "DejaVuSans-Bold.ttf", "arialbd.ttf"], "neon": ["Arial Narrow Bold.ttf", "Arial Bold.ttf", "DejaVuSans-Bold.ttf", "arialbd.ttf"],
         "slab": [("Rockwell.ttc", 2), ("AmericanTypewriter.ttc", 2), "Georgia Bold.ttf", "DejaVuSans-Bold.ttf", "ROCKB.TTF", "arialbd.ttf"], "script": ["Brush Script.ttf", ("SnellRoundhand.ttc", 2), "DejaVuSans-Bold.ttf", "BRUSHSCI.TTF", "arialbd.ttf"],
         "futura": [("Futura.ttc", 2), "Arial Bold.ttf", "DejaVuSans-Bold.ttf", "arialbd.ttf"], "chalk": ["Chalkduster.ttf", "Arial Bold.ttf", "DejaVuSans-Bold.ttf", "arialbd.ttf"]}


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
        """Shaded fruit, flower or bowl."""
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


# ------------------------------------------------------------------------------------------------ signage sheet
STUCCO_MEAN = .87                                       # mean sRGB value of the stucco sheet, so that lettering painted on a wall can carry the wall's own colour


def on_wall(col):
    """Byte colour that looks like a stucco wall tinted with vertex colour col."""
    lin = ((STUCCO_MEAN + .055) / 1.055) ** 2.4; f = lambda c: 255 * (12.92 * c if c <= .0031308 else 1.055 * c ** (1 / 2.4) - .055); return tuple(f(c * lin) for c in col[:3])


def neon(s, f, body, x, y, w, h, col, em=1.0, core=(255, 246, 236), glow=16, track=0.0, fit=True):
    """Lettering as a lit tube: soft halo, coloured glass, pale core."""
    m = s.text(f, body, x, y, w, h, track, fit); tube_glow(s, m, col, em, core, glow)


def tube_glow(s, m, col, em=1.0, core=(255, 246, 236), glow=16):
    P = np.pad(m, glow * 2); b = blur(P, glow)[glow * 2:-glow * 2, glow * 2:-glow * 2] + .7 * blur(P, glow / 3)[glow * 2:-glow * 2, glow * 2:-glow * 2]; c = np.array(col, float) / 255; g = np.clip(b, 0, 1)[..., None]
    s.M[:] = np.clip(s.M + c * g * .75 * em, 0, 1); s.A[:] = np.clip(s.A + c * g * .35, 0, 1); s.paint(m, col, em, .9); s.paint(np.clip((blur(P, 1.6)[glow * 2:-glow * 2, glow * 2:-glow * 2] - .80) * 5, 0, 1), core, em)


def stroke(s, pts, w):
    """Mask of a polyline."""
    yy, xx = np.mgrid[0:s.ht, 0:s.w] + .5; d = np.full((s.ht, s.w), 1e9)
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]): L2 = max((x1 - x0) ** 2 + (y1 - y0) ** 2, 1e-6); t = np.clip(((xx - x0) * (x1 - x0) + (yy - y0) * (y1 - y0)) / L2, 0, 1); d = np.minimum(d, np.hypot(xx - x0 - t * (x1 - x0), yy - y0 - t * (y1 - y0)))
    return np.clip(w / 2 + .5 - d, 0, 1)


def stickers(s, g, n, lo, hi, em=.02):
    """Overlapping band, brewery and skate stickers."""
    for _ in range(n):
        w, h = int(g.integers(lo, hi)), int(g.integers(lo * .6, hi * .8)); x, y = int(g.integers(0, max(1, s.w - w))), int(g.integers(0, max(1, s.ht - h))); c = STICK[int(g.integers(len(STICK)))]; k = STICK[int(g.integers(len(STICK)))]
        if g.random() < .3: s.ball(x + w / 2, y + h / 2, w / 2, h / 2, c, em, 0, .95); s.ball(x + w / 2, y + h / 2, w / 4, h / 4, k, em, 0, .95)
        else: s.rect(x, y, w, h, c, em, .6); s.rect(x + w * .1, y + h * .2, w * .8, h * .22, k, em); s.rect(x + w * .1, y + h * .58, w * .5, h * .14, k, em)


STICK = [(232, 230, 222), (26, 26, 28), (196, 40, 36), (232, 190, 50), (44, 92, 160), (60, 140, 96), (226, 120, 50), (140, 150, 156), (236, 236, 230), (90, 200, 200)]


def rider(s, x, y, k, col):
    """Motorcycle and crouching rider in silhouette, k pixels to the wheelbase."""
    for a in (0, 1): m = s.disc(x + a * k, y, .30 * k); s.paint(np.clip(m - s.disc(x + a * k, y, .21 * k), 0, 1), col); s.paint(s.disc(x + a * k, y, .06 * k), col)
    P = lambda *q: [(x + a * k, y - b * k) for a, b in q]
    s.paint(fill((s.ht, s.w), [P((.0, .05), (.30, .42), (.72, .48), (.84, .36), (.70, .02), (.28, -.02)), P((-.22, .44), (.34, .36), (.40, .50), (-.18, .54)), P((.10, .46), (.34, .96), (.60, .92), (.52, .74), (.40, .46)), P((.44, .88), (.90, .62), (.94, .68), (.52, .98))]), col); s.paint(s.disc(x + .60 * k, y - 1.04 * k, .15 * k), col); s.paint(stroke(s, P((.80, .62), (1.0, 0)), .06 * k), col)


def tex_signage():
    s = Sheet(SREG); g = np.random.default_rng(2430); YEL, RD = (255, 214, 36), (176, 20, 20)
    # the tavern sign: red plastic face, yellow lettering, yellow strip with red capitals
    s.use("REEL", (186, 24, 22), .62); w, h = s.w, s.ht; yy = np.mgrid[0:h, 0:w][0] / h; s.M[:] *= (.80 + .30 * np.sin(yy * math.pi))[..., None]
    s.paint(s.text("slab", "'reel", 56, 44, 440, 186, fit=False), YEL, .98); s.paint(s.text("slab", "M'INN", 530, 30, 566, 200, fit=False), YEL, .98); s.paint(s.text("heavy", "TAVERN", 52, 250, 1048, 178, fit=False), YEL, .98)
    s.rect(30, 456, w - 60, 152, YEL, .95); s.paint(s.text("futura", "CHICKEN & JO", 62, 486, 690, 92, fit=False), RD, .55); s.paint(s.text("futura", "JOS", 846, 486, 232, 92, fit=False), RD, .55)
    s.paint(fill((h, w), [[(798 + r * math.sin(k * math.pi / 5), 536 - r * math.cos(k * math.pi / 5)) for k in range(10) for r in ((36 if k % 2 == 0 else 15),)]]), RD, .55); s.R[:] = .22
    for a, b, c, d in ((0, 0, w, 10), (0, h - 10, w, 10), (0, 0, 10, h), (w - 10, 0, 10, h)): s.rect(a, b, c, d, (120, 18, 16), .3)
    s.use("OPENV", (52, 14, 16), .16)
    for i, c in enumerate("OPEN"):                      # halo behind the real tubes of projecting_sign()
        for P in NEON[c]: tube_glow(s, stroke(s, [(224 * (.24 + .52 * x), 640 * (1 - (.785 - .235 * i + .175 * y))) for x, y in P], 12), (255, 40, 22), .9, (255, 90, 60), 15)
    # beer signs
    s.use("BUD", (46, 10, 12), .18); w, h = s.w, s.ht; P = [(34, 54), (w / 2, 112), (w - 34, 54), (w - 34, h - 54), (w / 2, h - 112), (34, h - 54), (34, 54)]; s.paint(fill((h, w), [P[:-1]]), (150, 10, 16), .55); tube_glow(s, stroke(s, P, 8), (255, 54, 30), 1.0, (255, 200, 170), 14); neon(s, "script", "Budweiser", 66, 96, w - 132, 100, (255, 250, 240), 1.0, glow=8)
    s.use("COORS", (170, 8, 14), .42); neon(s, "script", "Coors", 30, 40, 260, 120, (255, 196, 40), 1.0, (255, 244, 190), 12); neon(s, "sans", "LIGHT", 46, 172, 228, 66, (255, 255, 250), 1.0, glow=10); tube_glow(s, stroke(s, [(50, 268), (150, 268)], 8), (255, 190, 50), 1.0, glow=8); tube_glow(s, stroke(s, [(176, 268), (270, 268)], 8), (255, 190, 50), 1.0, glow=8)
    s.use("PABST", (20, 30, 74), .40); tube_glow(s, stroke(s, [(46, 46), (274, 46), (274, 190), (160, 282), (46, 190), (46, 46)], 9), (60, 130, 255), 1.0, (210, 230, 255), 14); neon(s, "script", "Pabst", 66, 74, 190, 74, (255, 52, 46), 1.0, (255, 200, 190), 10); neon(s, "sans", "BLUE RIBBON", 78, 166, 164, 30, (235, 244, 255), 1.0, glow=6)
    s.use("THIRD", (66, 82, 100), .22); s.A[:] *= (.8 + .4 * np.mgrid[0:224, 0:224][0] / 224)[..., None]; s.rect(16, 70, 192, 84, (40, 96, 60), .4); s.paint(s.text("script", "Rainier", 26, 84, 172, 56), (244, 226, 170), .65)
    for k, t, c, bg in (("N2515", "2515", (226, 228, 228), on_wall(NAVYTRIM)), ("N2443", "2443", (246, 246, 242), (30, 34, 36)), ("N2416", "2416", (120, 104, 84), (222, 212, 190))): s.use(k, bg); s.paint(s.text("sans", t, s.w * .10, s.ht * .14, s.w * .8, s.ht * .72, .08), c, .05)
    s.use("N2430", (74, 73, 70)); [s.paint(s.text("sans", c, 16, 4 + 23 * i, 32, 19), (226, 226, 220), .05) for i, c in enumerate("2430")]
    s.use("GEODE", (22, 84, 190), .55); s.paint(s.text("heavy", "GEODE", 8, 14, 112, 36), (250, 250, 250), .8)
    # Langlitz Leathers: box sign, painted ovals, motto, pier scripts, side-wall script
    s.use("LSIGN", (18, 18, 20), .05); s.paint(s.text("script", "Langlitz", 50, 40, 520, 190), (250, 248, 240), .85); s.paint(s.text("script", "Leathers", 84, 226, 520, 190), (250, 248, 240), .85); [s.rect(a, b, c, d, (230, 228, 220), .5) for a, b, c, d in ((0, 0, 640, 12), (0, 436, 640, 12), (0, 0, 12, 448), (628, 0, 12, 448))]
    cr = on_wall(CREAM); ink = (30, 28, 30); s.use("OVAL", (24, 24, 26)); s.paint(s.disc(320, 160, 308, 150), (250, 248, 240)); [s.rect(330 + int(g.integers(0, 90)), int(y), int(g.integers(90, 190)), 4, ink) for y in np.linspace(96, 206, 13)]; rider(s, 120, 202, 108, ink); rider(s, 318, 202, 108, ink); s.rect(70, 236, 480, 5, ink); s.R[:] = .8
    def painted(reg): s.use(reg, cr); s.grain(.05, len(reg)); s.R[:] = .9; s.H[:] = .5
    painted("WORLD"); s.paint(s.text("futura", "WORLD'S FINEST MOTORCYCLE LEATHERS", 30, 24, 1220, 50, .03), ink)
    painted("LPILA"); s.paint(s.text("script", "Langlitz", 14, 20, 260, 100), ink); s.paint(s.text("script", "Leathers", 44, 108, 262, 100), ink)
    painted("LPILB"); s.paint(s.text("script", "Langlitz", 30, 8, 220, 80), ink); s.paint(s.text("script", "Leathers", 54, 76, 226, 80), ink); s.paint(s.text("futura", "SINCE", 176, 150, 110, 28), ink); s.paint(s.text("futura", "1947", 188, 184, 92, 30), ink)
    painted("LWALL"); s.paint(s.text("script", "Langlitz", 40, 10, 420, 130), ink); s.paint(s.text("script", "Leathers", 150, 112, 450, 130), ink)
    s.use("PARK", (26, 26, 28)); s.paint(s.text("futura", "PARKING", 16, 22, 196, 52), (240, 238, 228), .04); s.paint(fill((96, 256), [[(216, 30), (246, 48), (216, 66)]]), (240, 238, 228))
    s.use("LOPEN", (22, 24, 28), .04); tube_glow(s, np.clip(s.disc(128, 80, 116, 66) - s.disc(128, 80, 108, 58), 0, 1), (50, 120, 255), 1.0, (200, 225, 255), 8); neon(s, "sans", "OPEN", 44, 48, 168, 64, (255, 56, 34), 1.0, (255, 200, 170), 8)
    s.use("LPOST", (236, 234, 226), .10); s.rect(14, 14, 164, 260, (210, 206, 196), .08); s.rect(40, 96, 112, 136, (40, 40, 44), .05); s.rect(66, 110, 60, 104, (150, 146, 140), .08); s.paint(s.text("script", "Langlitz", 24, 28, 144, 52), (30, 28, 30))
    # steel tavern door: stickers, warnings, chalk
    s.use("DOOR", (66, 66, 64)); s.grain(.25, 7); w, h = s.w, s.ht; s.paint(s.text("chalk", "REEL", 40, 600, 150, 70), (196, 196, 190)); s.paint(s.text("chalk", "jojo$", 200, 520, 140, 60), (186, 190, 196)); s.paint(s.text("chalk", "PDX", 60, 690, 120, 60), (120, 150, 190))
    s.rect(44, 214, 150, 92, (244, 200, 24), .03); s.rect(44, 214, 150, 32, (22, 22, 22)); s.paint(s.text("sans", "CAUTION", 54, 220, 130, 20), (244, 200, 24)); [s.rect(58, 258 + 13 * i, 122, 6, (30, 30, 30)) for i in range(3)]
    s.rect(206, 222, 100, 76, (240, 240, 236), .03); s.rect(206, 222, 100, 22, (196, 30, 30)); [s.rect(214, 252 + 12 * i, 84, 5, (60, 60, 60)) for i in range(4)]; s.rect(184, 310, 130, 84, (240, 240, 236), .03); s.paint(s.text("sans", "NO MINORS", 190, 320, 118, 22), (196, 30, 30)); [s.rect(192, 352 + 11 * i, 112, 5, (60, 60, 60)) for i in range(3)]
    s.paint(np.clip(fill((h, w), [[(252, 112), (318, 178), (252, 244), (186, 178)]]) - fill((h, w), [[(252, 128), (302, 178), (252, 228), (202, 178)]]), 0, 1), (168, 104, 56)); s.ball(344, 420, 13, 13, (196, 190, 170), 0, .5); s.ball(344, 372, 9, 9, (196, 190, 170), 0, .5)
    for i in range(20): s.rect(int(g.integers(20, 330)), int(g.integers(20, 480)), int(g.integers(10, 34)), int(g.integers(10, 30)), STICK[int(g.integers(len(STICK)))])
    s.use("SLOT", (18, 16, 18), .1); stickers(s, g, 46, 26, 70, .10); s.use("STICK", (74, 50, 44)); s.grain(.3, 9); stickers(s, g, 90, 18, 74, 0); s.paint(s.text("chalk", "FISH ON", 150, 190, 200, 80), (236, 236, 230)); s.use("METER", (136, 140, 142)); stickers(s, g, 34, 16, 46, 0); s.ball(96, 60, 46, 46, (200, 206, 208), 0, .4); s.ball(96, 60, 30, 30, (230, 232, 228), 0, .1)
    s.use("VENT", (142, 146, 148)); [(s.rect(8, y, 240, 8, (190, 194, 196), 0, .9), s.rect(8, y + 8, 240, 9, (40, 42, 46), 0, .1)) for y in range(8, 244, 17)]
    s.use("FROST", (196, 204, 208), .16); s.grain(.10, 21); s.rect(0, 0, 256, 4, (230, 234, 236), .2); s.R[:] = .7
    s.use("MOTOP", (246, 246, 242), .03); red = (196, 34, 60); [s.rect(a, b, c, d, red) for a, b, c, d in ((6, 6, 148, 5), (6, 245, 148, 5), (6, 6, 5, 244), (149, 6, 5, 244))]; rider(s, 54, 84, 54, red); [s.paint(s.text("sans", t, 16, y, 128, q), red, .03) for t, y, q in (("MOTORCYCLE", 118, 20), ("PARKING", 148, 32), ("ONLY", 190, 40))]
    s.use("FLAGUS"); w, h = s.w, s.ht; [s.rect(0, i * h / 13, w, h / 13 + 1, (178, 34, 52) if i % 2 == 0 else (246, 246, 244), .02) for i in range(13)]; cw, ch = int(w * .4), int(h * 7 / 13); s.rect(0, 0, cw, ch, (44, 48, 104), .02)
    s.paint(fill((h, w), [[(cw * (1 + 2 * c + r % 2) / 12 + q * math.sin(k * math.pi / 5), ch * (r + 1) / 10 - q * math.cos(k * math.pi / 5)) for k in range(10) for q in ((8.5 if k % 2 == 0 else 3.4),)] for r in range(9) for c in range(6 - r % 2)]), (250, 250, 250), .02); s.R[:] = .8
    s.use("TALLY", (38, 60, 50), .3); s.use("NOTICE", (240, 240, 234), .03); s.rect(0, 0, 128, 30, (40, 40, 42)); [s.rect(14, 46 + 15 * i, int(g.integers(60, 100)), 6, (60, 60, 62)) for i in range(9)]
    s.use("CRATE", (196, 34, 32)); s.paint(s.text("sans", "PDX", 24, 40, 80, 44), (246, 240, 230)); [s.rect(0, y, 128, 6, (150, 20, 22)) for y in (4, 30, 92, 118)]
    # mounted salmon on a plaque
    s.use("FISH", (88, 50, 30), .2); s.grain(.3, 4); w, h = s.w, s.ht; t = np.linspace(0, math.pi, 24); body = [(60 + 250 * a / math.pi, 96 - 40 * math.sin(a) ** .8) for a in t] + [(60 + 250 * a / math.pi, 96 + 40 * math.sin(a) ** .8) for a in t[::-1]]
    s.paint(fill((h, w), [body, [(296, 96), (352, 52), (338, 96), (352, 142)], [(170, 60), (206, 30), (226, 62)]]), (150, 168, 172), .5); s.paint(fill((h, w), [[(60 + 250 * a / math.pi, 98) for a in t] + [(60 + 250 * a / math.pi, 96 + 38 * math.sin(a) ** .8) for a in t[::-1]]]), (214, 150, 130), .5); s.ball(92, 88, 6, 6, (20, 20, 20), .2)
    for n, i in SWATCH.items():
        c = {"white": (250, 250, 246), "warm": (255, 222, 168), "black": (14, 14, 16), "ice": (200, 232, 255), "amber": (255, 164, 70), "red": (255, 40, 34), "green": (70, 255, 120), "magenta": (255, 60, 170), "blue": (60, 110, 255)}[n]; k = (slice(SW_Y, SW_Y + 64), slice(i * 64, i * 64 + 64)); s.a[k] = np.array(c) / 255; s.e[k] = np.array(c) / 255 * (0 if n == "black" else 1)
    return np.clip(s.a, .004, 1), normal_from(s.h, 2.5), np.dstack([np.ones((N, N)), s.r, np.zeros((N, N))]), np.clip(s.e, 0, 1)


# ------------------------------------------------------------------------------------------------ interior sheet
def planks_diag(h, w, px, seed, lean=1):
    """Dark-stained boards laid at 45 degrees: value field 0..1 and joint mask."""
    y, x = np.mgrid[0:h, 0:w]; t = (x + lean * y) / px; i = np.floor(t).astype(int); f = t - i; g = np.random.default_rng(seed).random(4096); gr = noise(h, w, 1, w / h, 1.0, 1, seed=seed); return .55 * g[i % 4096] + .45 * gr, np.clip(1 - np.minimum(f, 1 - f) * px / 1.6, 0, 1)


def frames(s, g, x0, x1, y0, y1, n, em=.42):
    """Snapshots, licences and beer tins pinned to the wall."""
    for _ in range(n): w, h = int(g.integers(26, 74)), int(g.integers(26, 66)); x, y = int(g.integers(x0, max(x0 + 1, x1 - w))), int(g.integers(y0, max(y0 + 1, y1 - h))); s.rect(x - 4, y - 4, w + 8, h + 8, (34, 22, 16), .25, .8); s.rect(x, y, w, h, STICK[int(g.integers(len(STICK)))], em); s.rect(x + w * .2, y + h * .25, w * .6, h * .5, np.array(STICK[int(g.integers(len(STICK)))]) * .8, em)


def dive_wall(s, seed, lean=1, tint=(118, 66, 38)):
    v, j = planks_diag(s.ht, s.w, 34, seed, lean); c = np.array(tint, float) / 255; s.A[:] = (c * (.45 + .85 * v)[..., None]) * (1 - .6 * j[..., None]); yy = np.mgrid[0:s.ht, 0:s.w][0] / s.ht; s.M[:] = s.A * np.dstack([.62 + .25 * (1 - yy), .36 + .12 * yy, .34 + .10 * yy]); s.R[:] = .5; s.H[:] = .5 * (1 - j)


def jacket(s, x, y, k, col, g):
    """Leather jacket on a hanger, k pixels wide."""
    c = np.array(col, float); P = lambda *q: [(x + a * k, y + b * k) for a, b in q]; s.paint(fill((s.ht, s.w), [P((-.5, .25), (-.2, .05), (.2, .05), (.5, .25), (.62, 1.05), (.44, 1.10), (.34, .55), (.34, 1.12), (-.34, 1.12), (-.34, .55), (-.44, 1.10), (-.62, 1.05))]), c, .42, .8)
    s.paint(stroke(s, P((-.05, .12), (.04, 1.10)), 3), (210, 210, 206), .6); [s.paint(stroke(s, P(a, b), 2.5), c * 1.9 + 24, .5) for a, b in (((-.2, .06), (-.02, .42)), ((.2, .06), (.02, .42)), ((-.30, .72), (-.10, .78)), ((.12, .78), (.30, .72)), ((-.36, .5), (-.5, .3)))]


def tex_interior():
    s = Sheet(IREG); g = np.random.default_rng(1926); rows = SHEETS["RM_Interior"][1]
    for k, (h, hm, wm, _) in IBANDS.items():
        r = slice(*rows[k]); fine, mid = noise(h, N, hm, wm, .3, 4, seed=41 + h), noise(h, N, hm, wm, 1.3, .1, seed=42 + h)
        if k == "FLOOR": a = np.array([.20, .165, .155]) * (.7 + .5 * mid + .3 * fine)[..., None]; e, ro = .20, .42
        elif k == "CEIL": a = np.array([.15, .085, .07]) * (.7 + .6 * mid)[..., None]; e, ro = .30, .9
        elif k == "PANEL": v, j = planks_diag(h, N, 40, 6); a = np.array([.47, .27, .16]) * (.45 + .85 * v)[..., None] * (1 - .6 * j[..., None]); e, ro = .36, .5
        elif k == "BEAM": a = np.array([.46, .22, .15]) * (.7 + .6 * noise(h, N, hm * 14, wm * .6, 1.0, .5, seed=44))[..., None]; e, ro = .34, .6
        elif k == "FELT": a = np.array([.10, .50, .33]) * (.92 + .16 * fine)[..., None]; e, ro = .55, .95
        elif k == "LACQ": a = np.array([.64, .33, .16]) * (.62 + .76 * noise(h, N, hm * 14, wm * .6, 1.0, .5, seed=45))[..., None]; e, ro = .36, .16
        else: a = np.dstack([.90 + .06 * mid] * 3); e, ro = .40, .85
        s.a[r] = np.clip(a, 0, 1); s.e[r] = s.a[r] * e; s.r[r] = ro; s.h[r] = .5 + .3 * (fine - .5)
    s.reg = {**IREG, "_B": (0, rows["BEAM"][0], N, IBANDS["BEAM"][0])}; s.use("_B")
    for i, t in enumerate(("KEEP IT REEL", "BOBBY + LUCY", "FISH ON!", "RIP MAMA", "CHICKEN 4 LIFE", "GOOFY", "3-21-06", "JOJO QUEEN", "MARK H.")): s.paint(s.text("chalk", t, 20 + i * 226, 12 + 14 * (i % 3), 190, 32), (222, 206, 200), .5)
    # back bar: bottle shelves, mirror, two televisions, glass-door cooler, menu board
    s.use("BARBACK"); dive_wall(s, 11); w, h = s.w, s.ht; s.rect(300, 120, 380, 190, (60, 36, 26), .3)
    for r in range(3):
        y = 176 + r * 60; s.rect(300, y, 380, 6, (150, 96, 54), .6); s.rect(300, y - 54, 380, 3, (255, 190, 120), .7)
        x = 306
        while x < 668: q = int(g.integers(9, 15)); c = [(190, 120, 30), (230, 226, 210), (60, 120, 70), (150, 40, 30), (120, 70, 30), (90, 140, 190)][int(g.integers(6))]; b = int(g.integers(28, 44)); s.rect(x, y - b, q, b, c, .62, .7); s.rect(x + q * .3, y - b - 8, q * .4, 9, c, .5); s.rect(x + 1, y - b * .6, q - 2, b * .3, (236, 228, 206), .6); x += q + 3
    for x, c in ((40, (70, 150, 90)), (812, (70, 130, 200))): s.rect(x - 6, 54, 152, 92, (14, 14, 16), .1); s.rect(x, 60, 140, 80, c, .95); s.rect(x + 20, 96, 100, 30, np.array(c) * .6, .9); s.rect(x + 50, 74, 16, 34, (240, 240, 236), 1.0)
    s.rect(706, 110, 92, 250, (20, 20, 22), .1); s.rect(714, 118, 76, 234, (226, 236, 240), .75); [s.rect(716 + c * 12, 126 + r * 46, 10, 34, [(190, 30, 36), (226, 186, 60), (40, 90, 170), (230, 230, 226), (40, 120, 70)][int(g.integers(5))], .8) for r in range(5) for c in range(6)]
    s.rect(830, 176, 150, 150, (26, 40, 36), .3); [s.paint(s.text("chalk", t, 842, 186 + i * 27, 126, 21), c, .8) for i, (t, c) in enumerate((("CHICKEN", (255, 220, 90)), ("JO-JOS", (255, 150, 120)), ("GIZZARDS", (160, 220, 255)), ("HOT WINGS", (200, 255, 170)), ("PBR $3", (255, 255, 250))))]
    neon(s, "script", "Rainier", 400, 16, 180, 76, (255, 50, 36), 1.0, glow=14); frames(s, g, 20, 280, 170, 360, 14); neon(s, "sans", "LOTTERY", 30, 14, 170, 28, (80, 255, 150), .9, glow=8); s.rect(0, h - 40, w, 40, (60, 34, 22), .3)
    # poolroom wall: near-black boards, posters, kegs, the big Coors neon, cue rack
    s.use("POOLWALL"); dive_wall(s, 12, 1, (62, 46, 46)); [s.paint(s.text("chalk", t, x, y, 110, 40), (190, 190, 196), .4) for t, x, y in (("ERICA", 120, 150), ("4-20", 640, 110), ("zeke", 800, 240), ("HART", 340, 300), ("SETH", 660, 320))]; frames(s, g, 250, 1000, 110, 330, 24)
    for c in range(3): [(s.rect(30 + c * 66, 250 - r * 62 + (60 if c == 2 else 0), 58, 58, (168, 172, 174), .42, .8), s.rect(30 + c * 66, 262 - r * 62 + (60 if c == 2 else 0), 58, 7, (110, 114, 118), .3), s.rect(40 + c * 66, 284 - r * 62 + (60 if c == 2 else 0), 38, 14, (186, 40, 36), .5)) for r in range(3 - c)]
    neon(s, "script", "Coors", 340, 24, 130, 60, (255, 48, 40), 1.0, glow=12); m = s.disc(540, 56, 46); s.paint(m, (60, 140, 120), .8); s.paint(s.disc(540, 72, 40, 20), (220, 200, 90), .9); tube_glow(s, np.clip(m - s.disc(540, 56, 41), 0, 1), (250, 255, 240), 1.0, glow=8); neon(s, "script", "Light", 610, 24, 120, 60, (60, 140, 255), 1.0, (220, 235, 255), 12); [s.rect(900 + i * 14, 150, 5, 190, (210, 160, 100), .5) for i in range(5)]
    # photo wall: lacquered diagonal cedar, frames, PBR and cowboy neon, string of pennants
    s.use("PHOTOWALL"); dive_wall(s, 13, -1, (136, 76, 42)); frames(s, g, 10, 1010, 90, 300, 46); neon(s, "sans", "PBR", 130, 22, 120, 60, (70, 140, 255), 1.0, (225, 235, 255), 12); neon(s, "slab", "Marlboro", 620, 26, 230, 60, (255, 44, 40), 1.0, glow=14); neon(s, "slab", "reel M'INN", 340, 302, 240, 54, (255, 206, 60), .8, glow=6)
    [s.paint(fill((s.ht, s.w), [[(x, 8), (x + 40, 8), (x + 20, 50)]]), STICK[(x // 48) % len(STICK)], .6) for x in range(0, 1010, 48)]
    # Langlitz showroom: rails of black, brown, oxblood and white jackets; then counter, helmets, hides, gloves
    for reg in ("JACKETS", "LSHOP"): s.use(reg, (222, 206, 176), .50); yy = np.mgrid[0:s.ht, 0:s.w][0] / s.ht; s.A[:] *= (1.05 - .2 * yy)[..., None]; s.M[:] *= (1.1 - .35 * yy)[..., None]; s.rect(0, 352, s.w, 32, (110, 76, 50), .3)
    s.use("JACKETS")
    for r, y in enumerate((36, 200)): s.rect(0, y, s.w, 5, (150, 152, 152), .6); [jacket(s, 50 + i * 78 + 20 * r, y + 4, 112, [(26, 24, 26), (40, 32, 30), (92, 52, 32), (30, 28, 32), (88, 24, 28), (22, 22, 24), (208, 200, 184)][int(g.integers(7))], g) for i in range(12)]
    s.use("LSHOP"); s.paint(s.text("script", "Langlitz Leathers", 300, 14, 430, 84), (40, 34, 32), .4); s.rect(60, 250, 560, 110, (132, 86, 52), .36); s.rect(60, 244, 560, 10, (196, 150, 104), .6); s.rect(90, 268, 240, 70, (206, 224, 228), .7); [s.ball(112 + i * 32, 316, 13, 17, (40, 30, 28), .3) for i in range(7)]
    for i in range(8): x = 70 + i * 66; s.rect(x - 28, 156, 60, 5, (150, 110, 70), .5); s.ball(x, 132, 22, 23, [(190, 40, 36), (28, 28, 30), (232, 228, 216), (40, 90, 150)][i % 4], .55, .5); s.rect(x - 6, 128, 28, 9, (20, 24, 28), .3)
    [jacket(s, 700 + i * 84, 104, 118, c, g) for i, c in enumerate(((26, 24, 26), (96, 54, 32), (30, 28, 32), (86, 24, 28)))]; frames(s, g, 640, 1000, 20, 90, 7, .5)
    # workshop: white walls, drawing tables, plants, pendant lamps, wall of samples
    s.use("STUDIO", (226, 228, 224), .50); s.rect(0, 340, s.w, 44, (150, 140, 128), .3); s.rect(0, 0, s.w, 40, (120, 124, 126), .3); [s.rect(x, 60, 190, 130, (196, 202, 204), .5) for x in (40, 560)]
    for i in range(20): x, y = 46 + (i % 5) * 37 + (520 if i >= 10 else 0), 68 + ((i % 10) // 5) * 62; s.rect(x, y, 31, 52, STICK[int(g.integers(len(STICK)))], .5)
    for x in (80, 420, 760): s.rect(x, 262, 220, 9, (190, 150, 104), .6); [s.rect(x + q, 271, 7, 78, (60, 62, 66), .3) for q in (10, 200)]; s.rect(x + 50, 212, 66, 46, (30, 34, 40), .2); s.rect(x + 54, 216, 58, 36, (130, 190, 220), .9); s.rect(x + 140, 250, 50, 12, (240, 240, 232), .6)
    for x in (190, 530, 870): s.rect(x - 1, 0, 3, 92, (30, 30, 32), .2); s.ball(x, 102, 30, 16, (255, 238, 200), 1.0, 0, .9)
    for x in (330, 690, 980): [s.line(x, 320, x + 46 * math.sin(t), 320 - 86 * math.cos(t * .8), 9, (60, 120, 66), .4) for t in np.linspace(-1.1, 1.1, 9)]; s.rect(x - 18, 316, 36, 32, (200, 112, 74), .4)
    s.use("GARAGE", (150, 152, 150), .30); s.rect(0, 330, s.w, 54, (96, 94, 92), .2); [s.rect(x, 20, 150, 10, (240, 250, 255), 1.0) for x in (100, 440, 780)]
    for x in range(20, 1000, 126): s.rect(x, 90, 112, 236, (88, 84, 80), .22); [(s.rect(x + 4, y, 104, 5, (170, 130, 84), .4), [s.rect(x + 8 + q * 25, y - b, 20, b, STICK[int(g.integers(len(STICK)))], .34) for q, b in enumerate(g.integers(16, 42, 4))]) for y in (144, 198, 252, 306)]
    # the house: half-drawn blinds over lamp light, and net curtains
    for reg, tint in (("HOMEA", (226, 196, 150)), ("HOMEB", (232, 222, 200))):
        s.use(reg, tint, .44); yy, xx = np.mgrid[0:s.ht, 0:s.w]; s.M[:] *= (.7 + .5 * np.exp(-((xx - 330) ** 2 + (yy - 250) ** 2) / 26000.))[..., None]
        if reg == "HOMEA": [s.rect(0, y, 512, 7, (238, 234, 222), .40, .8) for y in range(0, 210, 11)]; [s.rect(0, y + 7, 512, 4, (150, 140, 124), .2, .2) for y in range(0, 210, 11)]; s.rect(0, 212, 512, 9, (226, 220, 206), .4); s.ball(330, 300, 42, 30, (255, 226, 170), 1.0, 0, .9); s.rect(324, 326, 12, 58, (90, 66, 46), .3); s.rect(40, 300, 190, 84, (120, 60, 56), .3); s.ball(90, 290, 30, 22, (150, 74, 66), .3)
        else: f = .5 + .5 * np.sin(xx / 7.5 + 1.3 * np.sin(xx / 41.)); s.A[:] = np.clip(s.A * (.84 + .2 * f)[..., None], 0, 1); s.M[:] *= (.8 + .3 * f)[..., None]; s.H[:] = f; s.rect(0, 0, 512, 12, (190, 180, 160), .3)
    return np.clip(s.a, .004, 1), normal_from(s.h, 1.6), np.dstack([np.ones((N, N)), s.r, np.zeros((N, N))]), np.clip(s.e, 0, 1)


# ------------------------------------------------------------------------------------------------ stucco, siding and ground sheets
def ramp(t, *cols):
    """Blend through sRGB byte colours with t in 0..1."""
    C = np.array(cols, float) / 255; t = np.clip(t, 0, 1) * (len(C) - 1); i = np.minimum(t.astype(int), len(C) - 2); f = (t - i)[..., None]; return C[i] * (1 - f) + C[i + 1] * f


def tex_stucco():
    """Hand-thrown stucco of the tavern photographs: coarse dashed grain, trowel sweeps, hairline cracks, faint run-off."""
    fine, lump, mid = noise(N, N, 4, 4, .15, 24, seed=1), noise(N, N, 4, 4, .7, 5, 40, seed=2), noise(N, N, 4, 4, 1.3, .25, 3, seed=3); run = noise(N, N, 4 * 9, 4, .9, 1.0, seed=4); w1, w2 = noise(N, N, 4, 4, 1.5, .4, 6, seed=5), noise(N, N, 4, 4, 1.5, .4, 6, seed=6)
    crack = np.clip(1 - np.abs(w1 - .5) / .0022, 0, 1) * np.clip((w2 - .60) * 9, 0, 1); dash = np.clip((lump - .42) * 2.6, 0, 1); h = .55 * dash + .28 * fine + .2 * mid - .5 * crack
    a = .87 + .10 * (dash - .5) + .07 * (fine - .5) + .10 * (mid - .5) + .07 * (run - .5); a = a * (1 - .35 * crack); a *= STUCCO_MEAN / a.mean(); return np.dstack([a, a * .995, a * .985]), h, .90 - .06 * dash, np.zeros((N, N))


def trim_band(k, h, hm, wm):
    """albedo, height, roughness, metal for one trim band."""
    n = lambda b=1.0, lo=0, hi=1e9, s=0: noise(h, N, hm, wm, b, lo, hi, 100 + 17 * s + len(k) * 7 + ord(k[0])); fine, mid = n(.3, 20, s=1), n(1.2, .4, s=2); y, x = np.mgrid[0:h, 0:N]; one = np.ones((h, N)); g = np.random.default_rng(ord(k[0]) * 7 + len(k)); g3 = lambda a: np.dstack([a] * 3)
    X, Y = x / N * wm, y / h * hm
    if k == "BOARD":                                    # rough-sawn boards 20 cm wide under 4 cm battens, paint worn through to grey wood
        t = X / .20; i = t.astype(int); f = t - i; gr = noise(h, N, hm * .35, wm * 5, .8, 2, seed=71); bat = np.clip((.11 - np.minimum(f, 1 - f)) * 40, 0, 1); edge = np.clip(1 - np.abs(np.minimum(f, 1 - f) - .115) / .018, 0, 1); wear = np.clip((n(1.1, .5, 9, 5) + .5 * gr - .88) * 5, 0, 1)
        a = (.74 + .22 * g.random(64)[i % 64] + .34 * (gr - .5) + .08 * bat) * (1 - .55 * edge) + .22 * wear; return np.dstack([a, a * .985, a * .96]), .5 * bat + .30 * gr - .2 * edge, .82 + .1 * gr, 0
    if k == "DIAG": t = (X + Y) / .16; i = np.floor(t).astype(int); f = t - i; gr = n(1.0, 1, 30, 4); j = np.clip(1 - np.minimum(f, 1 - f) * .16 / .0055, 0, 1); a = (.80 + .16 * g.random(64)[i % 10] + .26 * (gr - .5)) * (1 - .62 * j); return np.dstack([a, a * .985, a * .96]), .6 * (1 - j) + .2 * gr, .80 + .1 * gr, 0
    if k == "LAP": t = Y / .16; i = t.astype(int); f = t - i; gr = noise(h, N, hm * 8, wm * .7, .9, 1, seed=72); sh = np.clip((f - .93) * 15, 0, 1); a = (.90 + .05 * g.random(8)[i % 8] + .10 * (gr - .5) + .06 * (mid - .5)) * (1 - .5 * sh); a *= 1 - .3 * ((x + 517 * i) % N < 3); return g3(a), f * (1 - sh), .62 + .1 * gr, 0
    if k == "ROLL": f = (Y / .15) % 1; a = (.86 + .1 * mid) * (1 - .55 * np.clip(1 - np.abs(f - .5) / .10, 0, 1)) + .08 * (f > .6); return g3(a), np.clip(np.abs(f - .5) * 8, 0, 1), .48 + .1 * mid, .2
    if k == "CORR": w = .5 + .5 * np.cos(X / .10 * 2 * math.pi); p = np.clip(w * 2.6 - .8, 0, 1); rust = np.clip((noise(h, N, hm * 8, wm, 1.0, 1, seed=73) - .74) * 5, 0, 1); a = (.72 + .24 * p) * (.95 + .08 * mid); return g3(a) * (1 - rust[..., None] * np.array([.10, .22, .34])), p, .46 + .2 * rust, .25
    if k == "STEEL": a = .90 + .14 * (mid - .3); return g3(a), .5 + .1 * fine, .46 + .16 * mid, .35
    if k == "METAL": a = .90 + .12 * mid; return g3(a), .5 * one, .30 + .18 * mid, .75
    if k == "PAINT": a = .92 + .08 * mid + .04 * (fine - .5); return g3(a), .5 + .1 * fine, .52 + .12 * mid, 0
    if k == "WOOD": gr = noise(h, N, hm * 14, wm * .6, 1.0, .5, seed=61); a = (.68 + .55 * gr) * np.where(x % 512 < 2, .6, 1); return np.dstack([a, a * .97, a * .93]), gr, .78 * one, 0
    a = (.62 + .12 * mid + .14 * (fine - .5)) * (1 - .25 * np.clip(y / h * 2 - 1.1, 0, 1)); return np.dstack([a, a * .985, a * .95]), .5 * fine + .3 * mid, .92 * one, 0      # PLINTH


def flagstone(h, hm, wm):
    """Langlitz's dado: irregular tan flags set proud of pale mortar."""
    g = np.random.default_rng(1947); n = 150; P = np.c_[g.random(n) * wm, g.random(n) * hm]
    for _ in range(3):                                  # push the seeds apart so the stones come out of even size
        d = P[:, None] - P[None]; d -= np.round(d / (wm, hm)) * (wm, hm); r = np.hypot(d[..., 0], d[..., 1]) + np.eye(n) * 9; P = (P + (d / r[..., None] * np.clip(.24 - r, 0, 1)[..., None]).sum(1) * .6) % (wm, hm)
    y, x = np.mgrid[0:h, 0:N]; w1, w2 = noise(h, N, hm, wm, 1.2, 2, 20, seed=8), noise(h, N, hm, wm, 1.2, 2, 20, seed=9); X, Y = x / N * wm + .07 * (w1 - .5), y / h * hm + .07 * (w2 - .5); d1, d2, i1 = np.full((h, N), 9.), np.full((h, N), 9.), np.zeros((h, N), int)
    for i, (px, py) in enumerate(P):
        dx, dy = X - px, Y - py; dx -= np.round(dx / wm) * wm; dy -= np.round(dy / hm) * hm; d = np.hypot(dx, dy); c = d < d1; d2 = np.where(c, d1, np.minimum(d2, d)); i1 = np.where(c, i, i1); d1 = np.where(c, d, d1)
    return i1, d2 - d1, g.random((n, 2))


def ground_band(k, h, hm, wm):
    n = lambda b=1.0, lo=0, hi=1e9, s=0: noise(h, N, hm, wm, b, lo, hi, 300 + 13 * s + ord(k[0]) + len(k)); fine, mid = n(.25, 30, s=1), n(1.3, .3, s=2); y, x = np.mgrid[0:h, 0:N]; one = np.ones((h, N))
    if k == "FLAG":
        i, e, q = flagstone(h, hm, wm); j = np.clip(1 - (e - .018) / .012, 0, 1); a = ramp(.15 + .7 * q[i, 0] + .5 * (mid - .5), (150, 112, 66), (190, 146, 88), (214, 176, 116), (226, 200, 150)) * (.80 + .30 * fine + .14 * n(.9, 4, 30, 4))[..., None]; a = a * (1 - j[..., None]) + np.array([.60, .55, .46]) * (.8 + .3 * fine)[..., None] * j[..., None]; return a, np.clip(e * 14, 0, 1) * (.7 + .3 * q[i, 1]) + .25 * n(.9, 4, 30, 4), .85 * one, 0
    if k == "CONC":                                     # 1.5 m flags with tooled joints, gum and stains
        g = np.maximum(np.clip(1 - (np.minimum(x % 512, 512 - x % 512) - 2) / 2, 0, 1), np.clip(1 - (np.minimum(y % (h / 2), h / 2 - y % (h / 2)) - 1.5) / 1.5, 0, 1)); a = .60 + .12 * (mid - .5) + .14 * (fine - .5); a = np.where(n(.0, 6, 13, 3) > .96, a * .8, a) * (1 - .45 * g); return np.dstack([a, a * .985, a * .95]), .4 * fine + .3 * mid - .9 * g, .90 - .06 * mid, 0
    if k == "ASPH": c = np.clip(1 - np.abs(n(1.5, .3, 5, 4) - .5) / .004, 0, 1) * np.clip((n(1.3, .2, 2, 6) - .5) * 6, 0, 1); a = (.27 + .22 * (fine - .5) + .08 * (mid - .5)) * (1 - .5 * c); return np.dstack([a, a, a * 1.02]), fine - .6 * c, .93 * one, 0
    if k == "ROOF": lap = np.clip(1 - np.abs(y % (h / 4) - h / 8) / 1.6, 0, 1); d = np.clip((n(1.3, .15, 4, 3) - .55) * 3, 0, 1); a = .66 - .12 * d - .10 * lap + .05 * (fine - .5) + .06 * (mid - .5); return np.dstack([a, a * 1.0, a * .985]), .2 * fine + .5 * lap, .72 + .15 * d, 0
    if k == "SHING":                                    # asphalt tabs, 14 cm courses
        r = (y / h * 11).astype(int) % 11; f = (y / h * 11) % 1; xs = x / N * 32 + .5 * (r % 2); c = xs.astype(int) % 32; fx = xs % 1; q = np.random.default_rng(5).random((11, 32))[r, c]; j = np.maximum(np.clip(1 - np.minimum(fx, 1 - fx) * 64 / 1.5, 0, 1), np.clip((f - .90) * 12, 0, 1)); a = (.64 + .30 * q + .22 * (fine - .5)) * (1 - .55 * j); return np.dstack([a, a * .98, a * .96]), f * (1 - j) + .2 * fine, .93 * one, 0
    if k == "LEAF":                                     # overlapping leaves, neutral so the vertex colour sets the species
        s = Sheet({"Z": (0, 0, N, h)}); s.use("Z", (70, 74, 60)); g = np.random.default_rng(12)
        for i in range(3200): x0, y0, t, v = g.uniform(0, N), g.uniform(0, h), g.uniform(0, 6.28), 110 + 130 * (i / 3200) * g.uniform(.75, 1.0); q = g.uniform(7, 13); s.line(x0, y0, x0 + q * math.cos(t), y0 + q * math.sin(t), g.uniform(4, 7), (v, v, v * .9))
        a = s.A.copy(); return a, blur(a.mean(2), .8), .78 * one, 0
    p = np.clip((n(.1, 9, 26, 3) - .35) * 1.8, 0, 1); a = ramp(.2 + .6 * n(.6, 6, 30, 7), (84, 74, 64), (142, 126, 108), (186, 176, 160)) * (.45 + .6 * p)[..., None]; return a, p, .93 * one, 0                 # GRAVEL


def sheet(mat, fn, ks):
    al, nr, om = np.zeros((N, N, 3)), np.zeros((N, N, 3)), np.ones((N, N, 3)); bands, rows = SHEETS[mat]
    for k, (h, hm, wm, _) in bands.items():
        r = slice(*rows[k]); t = fn(k, h, hm, wm); al[r] = np.clip(t[0], .004, 1); nr[r] = normal_from(t[1], ks.get(k, 1.6)); om[r, :, 0] = np.clip(.72 + .5 * blur(t[1], 2), .6, 1); om[r, :, 1] = np.clip(t[2], .05, 1); om[r, :, 2] = t[3]
    return al, nr, om


def textures():
    """Material -> (albedo, normal, ORM[, emission]), every sheet 2048 x 2048."""
    a, h, r, m = tex_stucco(); stucco = (np.clip(a, .004, 1), normal_from(h, 2.6), np.dstack([np.clip(.70 + .42 * blur(h, 2), .6, 1), np.clip(r, .05, 1), m]))
    return {"RM_Stucco": stucco, "RM_SidingTrim": sheet("RM_SidingTrim", trim_band, {"PAINT": .4, "STEEL": .5, "METAL": .4, "BOARD": 2.6, "DIAG": 2.2, "LAP": 1.8, "ROLL": 2.4, "CORR": 2.6}),
            "RM_StoneGround": sheet("RM_StoneGround", ground_band, {"FLAG": 3.6, "LEAF": 3.0, "GRAVEL": 3.0, "SHING": 2.2}), "RM_Interior": tex_interior(), "RM_Signage": tex_signage()}


# ------------------------------------------------------------------------------------------------ Blender: materials, objects, export
def load_img(tmp, name, a, data):
    """Write the PNG to disk, load it, reload it from disk, then pack: generated buffers can embed black in 5.3."""
    p = tmp / f"{name}.png"; write_png(p, a); im = bpy.data.images.load(str(p)); im.name = name; im.colorspace_settings.name = "Non-Color" if data else "sRGB"; im.reload(); im.pack(); return im


GLASS = {"RM_GlassClear": ((.050, .062, .060), .26, .05)}


def make_materials(tmp, tex):
    mats = {}
    for name in MATS:
        m = bpy.data.materials.new(name); m.use_nodes = True; nt = m.node_tree; bs = nt.nodes["Principled BSDF"]; L = nt.links.new; mats[name] = m
        if name in GLASS:
            c, a, r = GLASS[name]; bs.inputs["Base Color"].default_value = (*c, 1); bs.inputs["Alpha"].default_value = a; bs.inputs["Roughness"].default_value = r
            if hasattr(m, "surface_render_method"): m.surface_render_method = "BLENDED"
            continue
        t = tex[name]

        def node(im): q = nt.nodes.new("ShaderNodeTexImage"); q.image = im; return q.outputs["Color"]
        vc = nt.nodes.new("ShaderNodeVertexColor"); vc.layer_name = "Color"; mx = nt.nodes.new("ShaderNodeMix"); mx.data_type = "RGBA"; mx.blend_type = "MULTIPLY"; mx.inputs[0].default_value = 1.0
        L(node(load_img(tmp, name + "_albedo", t[0], False)), mx.inputs[6]); L(vc.outputs["Color"], mx.inputs[7]); L(mx.outputs[2], bs.inputs["Base Color"])
        nm = nt.nodes.new("ShaderNodeNormalMap"); L(node(load_img(tmp, name + "_normal", t[1], True)), nm.inputs["Color"]); L(nm.outputs["Normal"], bs.inputs["Normal"])
        sp = nt.nodes.new("ShaderNodeSeparateColor"); L(node(load_img(tmp, name + "_orm", t[2], True)), sp.inputs[0]); L(sp.outputs[1], bs.inputs["Roughness"]); L(sp.outputs[2], bs.inputs["Metallic"])
        if len(t) > 3: L(node(load_img(tmp, name + "_emission", t[3], False)), bs.inputs["Emission Color"]); bs.inputs["Emission Strength"].default_value = 1.8 if name == "RM_Signage" else .9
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
    root = bpy.data.objects.new("DivReelMInn_Markers", None); sc.objects.link(root)
    for n, p, R, sca in MARK:
        e = bpy.data.objects.new(n, None); sc.objects.link(e); e.parent = root; r = TO_B @ Matrix(R.tolist()) @ TO_B.transposed(); e.matrix_world = Matrix.Translation(TO_B @ Vector(p)) @ r.to_4x4() @ Matrix.Diagonal((sca[0], sca[2], sca[1], 1))


def patch_glb(path):
    """Set outright the material flags the exporter guesses at, and share each ORM map as occlusion."""
    b = path.read_bytes(); n = struct.unpack_from("<I", b, 12)[0]; j = json.loads(b[20:20 + n]); rest = b[20 + n:]
    for m in j["materials"]:
        g = m["name"] in GLASS; m.pop("alphaCutoff", None); m["alphaMode"] = "BLEND" if g else "OPAQUE"; m["doubleSided"] = g; t = m["pbrMetallicRoughness"].get("metallicRoughnessTexture")
        if t: m["occlusionTexture"] = {"index": t["index"]}
    s = json.dumps(j, separators=(",", ":")).encode(); s += b" " * (-len(s) % 4); path.write_bytes(struct.pack("<4sII", b"glTF", 2, 20 + len(s) + len(rest)) + struct.pack("<I4s", len(s), b"JSON") + s + rest)


# ------------------------------------------------------------------------------------------------ checks
OBJECTS = ("ReelMInn_Building", "ReelMInn_Roof", "ReelMInn_Interior", "ReelMInn_Site", "House2416_Building", "Langlitz_Building", "Langlitz_Roof")
KINDS = {"BOX_": 30, "FLOOR_": 15, "PROP_": 20, "POLE_": 8}
# Suggested Rect2(x, z, width, depth) for HERO_SPECS: each holds one surveyed footprint and no neighbour's
SHELL_CUTS = {"reel": (-1438.9, 656.1, 17.3, 31.0), "house": (-1450.9, 665.4, 9.6, 14.8), "langlitz": (-1413.9, 609.1, 12.7, 30.4)}


def check_cuts():
    """Every cut holds its own footprint, and no other surveyed building has its centre or a corner inside one."""
    own = {v[0]: k for k, v in SITES.items()}
    for k, (x, z, w, d) in SHELL_CUTS.items(): assert all(x < p[0] < x + w and z < p[1] < z + d for p in SURVEY[k]), k
    for f in json.loads((ROOT / "data/buildings.geojson").read_text())["features"]:
        g, i = f.get("geometry"), f["properties"]["BLDG_ID"]
        if not g or i in own: continue
        for poly_ in ([g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]):
            P = np.array([PROJ.xz(*c[:2]) for c in poly_[0]])
            if P[:, 0].max() < -1460 or P[:, 0].min() > -1395 or P[:, 1].max() < 600 or P[:, 1].min() > 695: continue
            for k, (x, z, w, d) in SHELL_CUTS.items():
                for q in (*P, P.mean(0)):
                    if x < q[0] < x + w and z < q[1] < z + d: assert i == "1S1E12BB-6900-B2" and q[1] < 687.1, f"{k} cuts into {i}"       # that garage shares the tavern's rear wall line


def check_regions():
    """No two pictures of a sheet overlap, and none reaches into the swatches or the bands."""
    for reg, lo, hi in ((IREG, 512, N), (SREG, 0, SW_Y)):
        M = np.zeros((N, N), bool)
        for k, (x, y, w, h) in reg.items(): assert x >= 0 and x + w <= N and y >= lo and y + h <= hi and not M[y:y + h, x:x + w].any(), f"picture {k} overlaps"; M[y:y + h, x:x + w] = True


def check_survey():
    """Walls stand on the surveyed lines and the roofs agree with the lidar."""
    for k, ws in (("reel", (RN, RE, RS, RW)), ("house", (HN, HE, HS, HW)), ("langlitz", (LS, LE, LN, LW))):
        c = np.mean(SURVEY[k], 0)
        for w in ws: m = np.array(w.xz(w.L / 2)); assert (m - c) @ np.array((w.n[0], w.n[2])) > 0, f"a wall of {k} faces inwards"
        print(f"lidar roof {k}: min/mean/max {LIDAR[k][0]:.2f} {LIDAR[k][1]:.2f} {LIDAR[k][2]:.2f}")
    assert LIDAR["reel"][0] < Y_ROOF < LIDAR["reel"][2] and abs(Y_P + .09 - LIDAR["reel"][2]) < .15 and abs(L_TOP + .09 - LIDAR["langlitz"][2]) < .15 and abs(38.35 - LIDAR["house"][2]) < .15
    for w, f, e in ((RN, F, RN.L), (RE, FN, D(RED_D)), (LS, FL, LS.L)):
        for u in np.linspace(0, e, 9): g = walk(*w.xz(u)); assert -.02 < f - g < .45, f"floor {f} against a sidewalk at {g:.2f}"


def check_geometry():
    """Everything that can be proved without Blender. Returns the triangle count."""
    tris, stats, mats = 0, {}, {}; lo, hi = np.full(3, 1e9), np.full(3, -1e9)
    for (o, m), b in BUCKETS.items():
        v = np.array(b.v); assert np.isfinite(v).all() and np.isfinite(np.array(b.uv)).all(), (o, m); assert len(b.v) == len(b.uv) == len(b.c) and len(b.f) == len(b.s), (o, m)
        t = sum(len(f) - 2 for f in b.f); tris += t; stats[o] = stats.get(o, 0) + t; mats[m] = mats.get(m, 0) + t; lo, hi = np.minimum(lo, v.min(0)), np.maximum(hi, v.max(0)); assert min(np.linalg.norm(normal([v[i] for i in f])) for f in b.f) > 1e-7, (o, m, "degenerate face")
        if m != "RM_Stucco": vv = np.array(b.uv)[:, 1]; assert vv.min() >= 0 and vv.max() <= 1, (o, m, "v leaves the sheet")
    print(f"lowest grade {DEM_MIN:.2f}, skirt {Y_SKIRT:.2f}, floors {F:.2f} / {FN:.2f} / {FL:.2f}"); print("triangles", stats, "total", tris); print("by material", mats)
    kinds = {k: sum(m[0].startswith(k) for m in MARK) for k in KINDS}; print("markers", len(MARK), kinds); print("bounds", lo.round(3), hi.round(3))
    assert set(stats) == set(OBJECTS) and set(mats) == set(MATS), (set(OBJECTS) ^ set(stats), set(MATS) ^ set(mats)); check_regions(); check_survey(); check_cuts(); check_bounds(lo, hi); assert sum(kinds.values()) == len(MARK) and all(kinds[k] >= n for k, n in KINDS.items()); check_markers()
    for k, c in SHELL_CUTS.items(): print(f"shell_cut {k}: Rect2({', '.join(f'{q:.1f}' for q in c)})")
    assert MIN_TRIS <= tris <= MAX_TRIS, f"{tris} triangles"; return tris


def check_bounds(lo, hi):
    """Nothing strays further from the three footprints than the garden bed, the gate and the forecourt reach."""
    for got, a, b, what in ((lo[0], -1453.0, -1450.4, "west"), (hi[0], -1401.7, -1398.5, "east"), (lo[2], 609.0, 609.7, "north"), (hi[2], 687.0, 687.6, "south"), (lo[1], Y_SKIRT - .01, Y_SKIRT + .01, "foundation"), (hi[1], 38.2, 38.7, "top")): assert a <= got <= b, f"{what}: {got:.3f} outside {a:.3f} .. {b:.3f}"
    assert Y_SKIRT <= DEM_MIN - 1.15


def check_markers():
    """Every collider is a right-handed, unsheared box with real size, and the way from the corner through the tavern door is clear."""
    for n, p, R, s in MARK: assert np.allclose(R.T @ R, np.eye(3), atol=1e-6) and np.linalg.det(R) > .999 and min(s) > .01, n
    a = NW_.p((DOORWAY[0] + DOORWAY[1]) / 2 + .10, F, 0); path = [RN.p(1.55, F, .7), RN.p(1.55, F, -1.0), a + NW_.n * .5, a - NW_.n * 1.55, a - NW_.n * 1.55 + V(0, 0, .8)]; prev = None      # in, round the open leaf, and up to the bar
    for A, B in zip(path, path[1:]):
        for t in np.linspace(0, 1, 9):
            q = A + (B - A) * t; best = -1e9
            for n, p, R, s in MARK:
                l = np.abs(R.T @ (V(q[0], p[1], q[2]) - np.array(p))) - np.array(s) / 2
                if n.startswith("FLOOR") and max(l[0], l[2]) < 1e-6 and p[1] + s[1] / 2 < F + 1: best = max(best, p[1] + s[1] / 2)
            assert best > 0 and (prev is None or abs(best - prev) < .15), f"the walk in jumps from {prev} to {best} at {q.round(2)}"; prev = best
            for n, p, R, s in MARK:
                if n.startswith(("BOX_", "PROP_")): l = np.abs(R.T @ (V(q[0], best + 1.1, q[2]) - np.array(p))) - np.array(s) / 2; assert not (l[0] < .24 and l[1] < .6 and l[2] < .24), f"{n} blocks the tavern door at {q.round(2)}"


def verify_glb(path):
    data = path.read_bytes(); n = struct.unpack_from("<I", data, 12)[0]; g = json.loads(data[20:20 + n]); blob_ = data[28 + n:]; tris, lo, hi = 0, np.full(3, 1e9), np.full(3, -1e9); names = {q["name"]: q for q in g["nodes"]}
    for q in (*OBJECTS, "DivReelMInn_Markers"): assert q in names, f"missing node {q}"
    kids = [g["nodes"][i]["name"] for i in names["DivReelMInn_Markers"]["children"]]; assert len(kids) == len(MARK) and all(sum(k.startswith(p) for k in kids) >= q for p, q in KINDS.items())
    for m in g["meshes"]:
        for p in m["primitives"]:
            a = g["accessors"][p["attributes"]["POSITION"]]; tris += g["accessors"][p["indices"]]["count"] // 3; lo, hi = np.minimum(lo, a["min"]), np.maximum(hi, a["max"]); mat = g["materials"][p["material"]]["name"]; assert "TEXCOORD_0" in p["attributes"] and ("COLOR_0" in p["attributes"] or mat in GLASS), mat
    check_bounds(lo, hi); assert MIN_TRIS <= tris <= MAX_TRIS, tris; mats = {m["name"]: m for m in g["materials"]}; assert set(mats) == set(MATS), sorted(mats)
    for k, (_, al, _) in GLASS.items(): assert mats[k]["alphaMode"] == "BLEND" and abs(mats[k]["pbrMetallicRoughness"]["baseColorFactor"][3] - al) < .01
    for k, m in mats.items():
        if k not in GLASS: assert "baseColorTexture" in m["pbrMetallicRoughness"] and "metallicRoughnessTexture" in m["pbrMetallicRoughness"] and "normalTexture" in m and "occlusionTexture" in m, f"{k} lost a map"
    for k in ("RM_Interior", "RM_Signage"): assert "emissiveTexture" in mats[k], k
    assert len(g["images"]) == 17, len(g["images"]); tmp = Path(tempfile.mkdtemp(prefix="reelminn_verify_"))
    try:
        for i, im in enumerate(g["images"]):
            bv = g["bufferViews"][im["bufferView"]]; raw = blob_[bv.get("byteOffset", 0):bv.get("byteOffset", 0) + bv["byteLength"]]; assert raw[:8] == b"\x89PNG\r\n\x1a\n", im.get("name"); p = tmp / f"{i}.png"; p.write_bytes(raw); q = bpy.data.images.load(str(p)); q.colorspace_settings.name = "Non-Color"; a = np.empty(len(q.pixels), np.float32); q.pixels.foreach_get(a); a = a.reshape(-1, q.channels)[:, :3]
            print(f"  PNG {im.get('name', i):<26} {q.size[0]}x{q.size[1]}  max {a.max() * 255:.0f}  mean {a.mean() * 255:.0f}  {len(raw) / 1e6:.2f} MB"); assert tuple(q.size) == (N, N) and a.max() > .5 and a.std() > .005, f"{im.get('name')} is black, flat or the wrong size"; bpy.data.images.remove(q)
    finally: shutil.rmtree(tmp, ignore_errors=True)
    print(f"RESULT {path.name}: {tris} tris, {len(mats)} materials, {len(g['images'])} PNGs, {len(kids)} markers, {len(data) / 1e6:.1f} MB, bounds {lo.round(2)} .. {hi.round(2)}")


# ------------------------------------------------------------------------------------------------ inspection sheet
VIEWS = [("corner_day", (-1413.6, 31.15, 650.4), (-1426.4, 31.9, 660.6), 24, 1.0), ("langlitz_day", (-1407.9, 31.9, 652.0), (-1407.6, 32.7, 638.9), 26, 1.0),                      # name, eye, target, lens, daylight; the first repeats the photographs
         ("block_aerial", (-1462.0, 53.0, 632.0), (-1431.0, 31.0, 667.0), 30, 1.0), ("corner_dusk", (-1417.6, 30.95, 652.1), (-1425.6, 31.7, 659.0), 20, .10)]


def studio_ground():
    """Lawn, streets and sidewalk for the render only, draped on the DEM."""
    out = []; cut = lambda a, b, s: np.linspace(a, b, max(1, round(abs(b - a) / s)) + 1)
    for name, x0, x1, z0, z1, lift in (("Lawn", -1510, -1350, 560, 740, -.02), ("Street", -1510, -1350, 642.1, 654.35, .03), ("Street", -1416.1, -1407.1, 654.35, 740, .03), ("Sidewalk", -1510, -1419.3, 638.9, 642.0, WALK - .02), ("Sidewalk", -1419.3, -1416.1, 654.35, 740, WALK - .02), ("Sidewalk", -1510, -1438.3, 654.35, 657.5, WALK - .02), ("Sidewalk", -1407.1, -1350, 654.35, 657.5, WALK - .02)):
        X, Z = cut(x0, x1, 6), cut(z0, z1, 6); out += [(name, [(x, dem(x, z) + lift, z) for x, z in ((a, d), (b, d), (b, c), (a, c))]) for a, b in zip(X, X[1:]) for c, d in zip(Z, Z[1:])]
    return out


def render_sheet(out):
    """Re-import the exported file into an empty scene and render what the game will get."""
    bpy.ops.wm.read_factory_settings(use_empty=True); bpy.ops.import_scene.gltf(filepath=str(OUT)); out.mkdir(parents=True, exist_ok=True); sc = bpy.context.scene; B = lambda p: Vector((p[0], -p[2], p[1]))
    for name, c in (("Lawn", (.085, .14, .045, 1)), ("Street", (.065, .065, .07, 1)), ("Sidewalk", (.34, .33, .31, 1))):
        Q = [q for n, q in studio_ground() if n == name]; me = bpy.data.meshes.new(name); me.from_pydata([B(p) for q in Q for p in q], [], [tuple(range(4 * i, 4 * i + 4)) for i in range(len(Q))]); m = bpy.data.materials.new(name); m.use_nodes = True
        m.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = c; m.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = .9; me.materials.append(m); sc.collection.objects.link(bpy.data.objects.new(name, me))
    w = bpy.data.worlds.new("Sky"); w.use_nodes = True; bg = w.node_tree.nodes["Background"]; sc.world = w; sun = bpy.data.lights.new("Sun", "SUN"); sun.color = (1, .94, .85); sun.angle = math.radians(2); so = bpy.data.objects.new("Sun", sun); sc.collection.objects.link(so)
    cam = bpy.data.objects.new("Cam", bpy.data.cameras.new("Cam")); cam.data.clip_end = 500; sc.collection.objects.link(cam); sc.camera = cam; sc.render.engine = "CYCLES"; sc.cycles.samples = 64; sc.cycles.use_denoising = True; sc.cycles.transparent_max_bounces = 16
    sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = 960, 640, 100; sc.render.image_settings.file_format = "PNG"; sc.view_settings.view_transform = "AgX"; tiles = []
    for name, at, to, lens, day in VIEWS:
        cam.location = B(at); cam.rotation_euler = (B(to) - B(at)).to_track_quat("-Z", "Y").to_euler(); cam.data.lens = lens; rear = name.startswith(("corner", "block"))
        so.rotation_euler = Vector(B((-.50, -.72, .50) if rear else (.45, -.72, -.55))).to_track_quat("-Z", "Y").to_euler(); sun.energy = 3.4 if day > .5 else 0.0; bg.inputs[0].default_value = (.42, .55, .78, 1) if day > .5 else (.16, .20, .42, 1); bg.inputs[1].default_value = .9 if day > .5 else .35
        p = out / f"{name}.png"; sc.render.filepath = str(p); bpy.ops.render.render(write_still=True); im = bpy.data.images.load(str(p)); a = np.empty(len(im.pixels), np.float32); im.pixels.foreach_get(a); tiles.append(a.reshape(im.size[1], im.size[0], im.channels)[::-1, :, :3].copy()); bpy.data.images.remove(im)
    write_png(out / "sheet.png", np.vstack([np.hstack(tiles[:2]), np.hstack(tiles[2:])])); print(f"inspection sheet: {out / 'sheet.png'} (1920x1280)")


def main():
    if "--dry-run" in ARGS:
        build(); keep = arg("--textures")
        if keep: keep.mkdir(parents=True, exist_ok=True)
        for name, t in textures().items():
            for k, a in zip(("albedo", "normal", "orm", "emission"), t):
                assert a.shape == (N, N, 3) and np.isfinite(a).all() and a.max() > .5 and a.std() > .005, (name, k, a.max()); print(f"  {name}_{k:<9} max {a.max():.2f} mean {a.mean():.2f}")
                if keep: write_png(keep / f"{name}_{k}.png", a)
        print("DRY RUN OK: nothing exported"); return
    if bpy is None: sys.exit("run this inside Blender, or pass --dry-run")
    bpy.ops.wm.read_factory_settings(use_empty=True); build(); tmp = Path(tempfile.mkdtemp(prefix="reelminn_tex_"))
    try:
        to_objects(make_materials(tmp, textures())); OUT.parent.mkdir(parents=True, exist_ok=True)
        bpy.ops.export_scene.gltf(filepath=str(OUT), export_format="GLB", export_yup=True, export_apply=False, export_image_format="AUTO", export_tangents=True, export_vertex_color="ACTIVE", export_all_vertex_colors=False, export_animations=False, export_cameras=False, export_lights=False)
        patch_glb(OUT); verify_glb(OUT)
    finally: shutil.rmtree(tmp, ignore_errors=True)
    if RENDER: render_sheet(RENDER)


if __name__ == "__main__":
    main()
