#!/usr/bin/env python3
"""
V16  LAURETTA JEAN'S BLOCK HERO  (south side of SE Division St, 33rd Ave to 34th Ave: 3330, 3360, 3384 and 3402 SE Division)
------------------------------------------------------------------------------------------------------------------------------
Blender --background --python scripts/build_v16_hero_div_lauretta_block.py [-- --render /tmp/v16_hero_div_lauretta_sheet] [--out x.glb]
python3 scripts/build_v16_hero_div_lauretta_block.py --dry-run [--textures DIR]     geometry, budget, bounds, texture checks; no Blender

Sources (looked at, not invented):
  data/buildings.geojson            the four surveyed polygons, courtyard hole and light slot included; lidar heights for 3384 and 3402
  godot_sim/data/sim_runtime.json   the DEM every foundation, step and prop stands on
  PortlandMaps ortho, summer and winter 2024   roofs, condensers, penthouses, setback terraces, courtyard, awning, fence and pole sign
  udplp.com, 3330 SE Division       dusk photo of the Division front: every balcony, strip light, big window and ground-floor bay
  udplp.com, 3330 courtyard         cedar slat screens, bamboo, fire pit, passage to the street
  udplp.com, 3360 SE Division       elevated dusk photo of the 33rd Pl corner (window positions come from a projective fit to it);
                                    street-level photo of the shingles, white reveals, planters, blade signs and blue bike staples
  Wikimedia Commons, "SE Portland, March 2025" 46, 47, 51        3402 west wall, 3384 front, Wellspent Market front
  Wikimedia Commons, "Southeast Portland, Oregon (February 7, 2021)" 028, 029     3384 without its curtains
  Wikimedia Commons, Lauretta Jean's 2022; Alamy 2GXMCMA; familydestinationsguide.com; travelmag.com; unearththevoyage.com
                                    pie shop front, east wall and interior

Where the brief and the photographs disagree the photographs win:
  * Lauretta Jean's is the one-storey eastern half of 3402. The corner at 34th is a two-storey shop, Wellspent Market in 2025.
  * No brick and no Juliet balconies. 3330 is vertical cedar with recessed loggias behind glass rails; 3360 is dark shingle with white
    window boxes, a light slot and white fibre-cement recesses.
  * 3384 (surveyed as "3376 WI/", 1957) is a flat-roofed restaurant behind a parking lot. It is shown as photographed in March 2025 with its
    Alpenrausch sign; the restaurant was reported to close in May 2026 and no later photograph was found.
  * The survey polygon of 3360 stops about 3 m short of the built east and south walls on the 2024 ortho. The polygon is kept as surveyed.
Interpretation, because no photograph shows it: the south and west sides of 3330, the south and east sides of 3360, the back of 3384, the rear
wing of 3402, and the rooms behind every window except the pie shop. The mural's printer's name is half hidden and read as "Anders".
Street trees, the hydrant, signals and utility poles belong to other layers of the game and are not repeated here.

Geometry is authored in Godot world metres (x east, y up, z south) and exported 1:1, so the GLB mounts at Vector3.ZERO.
Collider volumes travel as empties under DivLauretta_Markers (BOX_, FLOOR_, PROP_, POLE_; scale = size; POLE origin = foot).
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
    if _py and "LAURETTA_REEXEC" not in os.environ:
        os.execve(str(_py[-1]), [str(_py[-1]), *sys.argv], {**os.environ, "LAURETTA_REEXEC": "1"})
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
OUT = arg("--out", ROOT / "godot_sim" / "assets_v4" / "v16_hero_div_lauretta_block.glb").resolve()
RENDER = arg("--render")
IDS = {"b30": ("1S1E12BA-100-B1", 8), "b60": ("1S1E12AB-10000-B2", 12), "b84": ("1S1E12AB-8500-B1", 4), "b02": ("1S1E12AB-8400-B1", 4)}      # id, surveyed corners
MIN_TRIS, MAX_TRIS = 14000, 17500
N = 2048                                                # every texture is N x N
RNG = random.Random(3402)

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
    """geo_utils.LocalProjection(45.510639853548, -122.62234398286): WGS84 to Station 9 metres, x east and z south."""
    lat0, lon0 = 45.510639853548, -122.62234398286
    _r = math.radians(lat0)
    k_lat = 111132.92 - 559.82 * math.cos(2 * _r) + 1.175 * math.cos(4 * _r)
    k_lon = 111412.84 * math.cos(_r) - 93.5 * math.cos(3 * _r)

    @classmethod
    def xz(c, lon, lat):
        return (lon - c.lon0) * c.k_lon, -(lat - c.lat0) * c.k_lat


def surveyed():
    want = {v[0]: k for k, v in IDS.items()}; R, P = {}, {}
    for f in json.loads((ROOT / "data/buildings.geojson").read_text())["features"]:
        k = want.get(f["properties"]["BLDG_ID"])
        if k: R[k] = [[LocalProjection.xz(*c[:2]) for c in r[:-1]] for r in f["geometry"]["coordinates"]]; P[k] = f["properties"]
    for k, (i, n) in IDS.items(): assert k in R and len(R[k][0]) == n, f"the survey polygon of {i} changed"
    assert len(R["b30"]) == 2, "3330 lost its courtyard"
    return R, P


RINGS, PROPS = surveyed()
COURT = RINGS["b30"][1]                                 # NW, NE, SE, SW corner of the courtyard
WALK = .26                                              # pbot_sidewalks_v4 lies this far above the DEM
walk = lambda x, z: dem(x, z) + WALK
DEM_MIN = min(dem(a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t) for r in RINGS.values() for a, b in zip(r[0], r[0][1:] + r[0][:1]) for t in np.linspace(0, 1, 21))
Y_SKIRT = DEM_MIN - 1.20
LIDAR_02 = (PROPS["b02"]["SURF_ELEV"] + PROPS["b02"]["MAX_HEIGHT"]) * .3048                                # 51.51 m: top of the corner shop's shingled parapet
LIDAR_84 = (PROPS["b84"]["SURF_ELEV"] + PROPS["b84"]["AVG_HEIGHT"]) * .3048                                # 46.47 m: flat roof of 3384

# Ground floors, then storey levels read off the photographs
F30, F60, F84, F02 = 42.62, 42.84, 43.02, 43.46
L30 = [F30 + h for h in (3.70, 6.75, 9.80)]; ROOF30, TOP30 = F30 + 12.85, F30 + 13.20
L60 = [F60 + h for h in (3.55, 6.70, 9.85)]; ROOF60, TOP60, CLAD60 = F60 + 12.95, F60 + 13.25, F60 + 3.40
(E30N, W30N, W30S, E30S) = (RINGS["b30"][0][i] for i in (7, 0, 5, 6))
(E60N, SL_E, SL_ES, SL_WS, SL_W, W60N) = (RINGS["b60"][0][i] for i in range(6)); W60S, E60S = RINGS["b60"][0][8], RINGS["b60"][0][11]
Z_SET, X_SET, Z_SETN = 673.20, -630.45, 668.70          # top storey of 3360: south wall, west wall and where the west setback begins
XW02, XM02, XE02 = -558.25, -550.35, -543.95            # 3402: west wall, party wall, east wall
ZF02, ZM02, ZS02 = 659.72, 676.00, 682.05               # shopfronts, back of the two storeys, back of the building


def srgb(r, g, b, k=1.0):
    f = lambda c: ((c / 255.0) / 12.92 if c <= 10.31 else ((c / 255.0 + 0.055) / 1.055) ** 2.4) * k
    return (f(r), f(g), f(b), 1.0)


WHITE = (1.0, 1.0, 1.0, 1.0)
TRIMW, OFFW, BLACKM, IRON = srgb(236, 238, 238), srgb(222, 226, 224), srgb(36, 37, 40), srgb(50, 52, 55)
TEAL, NAVY, AWN_G, AWN_W = srgb(104, 166, 148), srgb(38, 42, 62), srgb(122, 152, 148), srgb(240, 242, 240)      # Lauretta Jean's: clapboard teal, trim, awning stripes
ICE, SAGE, REDCH, ORANGEW = srgb(216, 228, 228), srgb(146, 162, 156), srgb(190, 34, 44), srgb(156, 84, 44)      # Wellspent: panels, battens, cafe chairs; Alpine rail
CREAMW, CHARC, ALU, GALV = srgb(232, 232, 220), srgb(58, 60, 64), srgb(206, 210, 214), srgb(176, 180, 184)
LIME, BIKE, YELLOW, TERRA = srgb(140, 194, 62), srgb(44, 102, 190), srgb(226, 182, 44), srgb(166, 92, 62)
BAMBOO, FERN, SHRUB, CONCC = srgb(150, 168, 84), srgb(96, 132, 72), srgb(112, 142, 78), srgb(150, 150, 146)
CEDARW, DARKW, TIMBER, WARMW = srgb(255, 214, 160), srgb(78, 54, 42), srgb(96, 48, 40), srgb(255, 226, 186)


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
FULL = {"CEDAR": ("LJ_Cedar", 4.8), "SHINGLE": ("LJ_Shingle", 4.0)}                                        # whole sheets, metres per tile
# Bands run the full width and repeat along u. name: (pixel rows, metres tall, metres wide, repeats upwards)
TBANDS = {"STUCCO": (384, 3.0, 12.0, True), "PANEL": (512, 3.05, 12.2, True), "CMU": (384, 1.6, 9.6, True), "VBOARD": (192, 3.0, 9.6, False), "SLAT": (128, 3.0, 6.4, False), "PAINT": (64, .30, 8.0, False),
          "METAL": (64, .30, 8.0, False), "WOOD": (96, .40, 6.4, False), "SHAKE": (160, 1.2, 12.0, True), "CANVAS": (64, 1.0, 8.0, False)}
GBANDS = {"MEMBRANE": (384, 6.0, 32.0, True), "CONC": (320, 2.4, 15.36, True), "DECK": (320, 2.4, 15.36, True), "PAVER": (256, 2.4, 19.2, True), "CORR": (128, 2.0, 12.0, True), "LEAF": (240, 1.5, 12.8, True),
          "GRAVEL": (240, 3.0, 25.6, True), "MULCH": (160, 1.2, 15.36, True)}
IBANDS = {"IFLOOR": (256, 2.4, 19.2, True), "WALLP": (256, 1.6, 12.8, True), "IWALL": (128, 2.0, 12.8, False), "IWOOD": (96, .50, 6.4, False), "DARK": (32, .50, 8.0, False)}


def _rows(bands, total):
    y, out = 0, {}
    for k, b in bands.items():
        out[k] = (y, y + b[0]); y += b[0]
    assert y == total, y
    return out


SHEETS = {"LJ_Trim": (TBANDS, _rows(TBANDS, N)), "LJ_RoofGround": (GBANDS, _rows(GBANDS, N)), "LJ_Interior": (IBANDS, _rows(IBANDS, 768))}
BAND_OF = {k: m for m, (b, _) in SHEETS.items() for k in b}
# Picture regions in pixels (x, y, w, h), y down. Interior pictures start below the interior bands.
IREG = {**{f"APT{i}": (512 * i, 768, 512, 448) for i in range(4)}, "SHOP0": (0, 1216, 640, 384), "SHOP1": (640, 1216, 640, 384), "MARKET": (1280, 1216, 768, 384), "PIECASE": (0, 1600, 640, 224),
        **{f"PIE{i}": (128 * i, 1824, 128, 128) for i in range(4)}, "FAN": (512, 1824, 128, 128), "CAKE": (640, 1600, 256, 448), "MENU": (896, 1600, 448, 288), "ALPENROOM": (896, 1888, 448, 160), "BACKBAR": (1344, 1600, 704, 448)}
SREG = {"LAURETTA": (0, 0, 2048, 160), "PIEBAKERY": (0, 160, 1024, 128), "MARKETS": (1024, 160, 384, 128), "ADORN": (1408, 160, 320, 128), "CHECK": (1728, 160, 128, 128), "N3330": (1856, 160, 192, 128),
        "STATIONERY": (0, 288, 1024, 512), "BOARD0": (1024, 288, 192, 512), "BOARD1": (1216, 288, 192, 512), "OPEN": (1408, 288, 176, 512), "CHALK": (1584, 288, 464, 256), "ALPEN": (1584, 544, 464, 256),
        "GREEN": (0, 800, 256, 320), "BLADE30": (256, 800, 256, 320), "POSTER": (512, 800, 256, 320), "N3384": (768, 800, 96, 320), "N3360": (864, 800, 192, 128), "HOURS": (864, 928, 192, 192), "PIE": (1056, 800, 448, 192)}
SWATCH = {n: i for i, n in enumerate(["white", "warm", "amber", "red", "green", "blue", "black", "cream"])}
SW_Y = 1936                                             # row of flat glowing swatches, 64 px each
REGIONS = {**{k: ("LJ_Interior", r) for k, r in IREG.items()}, **{k: ("LJ_Signage", r) for k, r in SREG.items()}}
GLASSM = "LJ_GlassClear"
MATS = ("LJ_Cedar", "LJ_Shingle", "LJ_Trim", "LJ_RoofGround", "LJ_Interior", "LJ_Signage", GLASSM)

# ------------------------------------------------------------------------------------------------ mesh buckets
BUCKETS, OBJ = {}, "DivLauretta_Building"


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
    if name in FULL:                                    # boards and courses line up all round a building: v is world height
        mat, size = FULL[name]; uv = np.array([(p @ s / size, p @ t_ax / size) for p in pts]); emit(mat, pts, uv - np.floor(uv.min(0)), cols); return
    mat = BAND_OF[name]; bands, rows = SHEETS[mat]; _, hm, wm, rep = bands[name]; y0, y1 = rows[name]
    U = [float(p @ s) / wm for p in pts]; off = math.floor(min(U)); tt = [float(p @ t_ax) for p in pts]
    vv = lambda t: 1 - (y1 - 1.5 - min(max(t, 0), 1) * (y1 - y0 - 3)) / N
    if rep:
        R = [np.r_[p, c, u - off] for p, c, u in zip(pts, cols, U)]; q0 = [t / hm for t in tt]
        if max(q0) - min(q0) <= 1.0: k0 = min(q0); emit(mat, pts, [(u - off, vv(t - k0)) for u, t in zip(U, q0)], cols); return      # fits in one repeat: no need to cut it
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
    emit("LJ_Signage", pts, [((SWATCH[sw] * 64 + 32) / N, 1 - (SW_Y + 32) / N)] * len(pts), col, faces, smooth)


def glass(pts, out, mat="LJ_GlassClear"):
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
    if cap0: E(sw, A, -w) if sw else T(name, A, col, -w)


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


# ------------------------------------------------------------------------------------------------ building parts
def inset(ring, t):
    """Move every edge of a plan polygon inwards by t, with mitred corners."""
    A = sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(ring, ring[1:] + ring[:1])); k = t if A > 0 else -t; out = []
    for p, q, r in zip(ring[-1:] + ring[:-1], ring, ring[1:] + ring[:1]):
        d0, d1 = np.subtract(q, p), np.subtract(r, q); d0, d1 = d0 / np.hypot(*d0), d1 / np.hypot(*d1); n0, n1 = np.array([-d0[1], d0[0]]), np.array([-d1[1], d1[0]]); c = 1 + n0 @ n1
        out.append(tuple(np.array(q) + k * ((n0 + n1) / c if c > .05 else n0)))
    return out


def coping(ring, y0, y1, t, col, inner="PANEL", incol=OFFW, lip=.03):
    """Parapet of a flat roof: inner face from y0 to y1, metal cap, and a thin drip edge outside."""
    I, O = inset(ring, t), inset(ring, -lip)
    for a, b, i, j, o, p in zip(ring, ring[1:] + ring[:1], I, I[1:] + I[:1], O, O[1:] + O[:1]):
        inw = V(i[0] - a[0], 0, i[1] - a[1]) + V(j[0] - b[0], 0, j[1] - b[1])
        T(inner, [(i[0], y0, i[1]), (j[0], y0, j[1]), (j[0], y1, j[1]), (i[0], y1, i[1])], incol, inw); T("METAL", [(o[0], y1, o[1]), (p[0], y1, p[1]), (j[0], y1, j[1]), (i[0], y1, i[1])], col, UP)
        T("METAL", [(o[0], y1 - .14, o[1]), (p[0], y1 - .14, p[1]), (p[0], y1, p[1]), (o[0], y1, o[1])], mul(col, .9), -inw)


def skirt(ring, y1, col=CONCC, out=.02):
    """Buried concrete foundation, its visible top edge a hand's breadth above the pavement."""
    R = inset(ring, -out)
    for a, b, p, q in zip(R, R[1:] + R[:1], ring, ring[1:] + ring[:1]):
        e = unit(V(-(b[1] - a[1]), 0, b[0] - a[0])); m = ((a[0] + b[0]) / 2 + e[0] * .1, (a[1] + b[1]) / 2 + e[2] * .1)
        if point_in(m, ring): e = -e
        T("CONC", [(a[0], Y_SKIRT, a[1]), (b[0], Y_SKIRT, b[1]), (b[0], y1, b[1]), (a[0], y1, a[1])], col, e); T("CONC", [(a[0], y1, a[1]), (b[0], y1, b[1]), (q[0], y1, q[1]), (p[0], y1, p[1])], col, UP)


def plinth(w, y, holes, h=.12):
    """Concrete upstand between the openings that reach the floor."""
    w.skin("CONC", 0, w.L, y, y + h, [q for q in holes if q[2] < y + h], .02, CONCC)


def point_in(p, ring):
    c = False
    for a, b in zip(ring, ring[1:] + ring[:1]):
        if (a[1] > p[1]) != (b[1] > p[1]) and p[0] < a[0] + (p[1] - a[1]) * (b[0] - a[0]) / (b[1] - a[1]): c = not c
    return c


def flat(name, x0, x1, z0, z1, y, col=WHITE, up=True):
    T(name, [(x0, y, z0), (x1, y, z0), (x1, y, z1), (x0, y, z1)], col, UP if up else -UP)


def frame(w, h, fw, d, col, name="PAINT"):
    u0, u1, v0, v1 = h
    for q in ((u0, u0 + fw, v0, v1), (u1 - fw, u1, v0, v1), (u0 + fw, u1 - fw, v0, v0 + fw), (u0 + fw, u1 - fw, v1 - fw, v1)): w.q(name, *q, d, col)


def pane(w, h, reg, d=-.13, col=BLACKM, fw=.06, mull=(), bars=(), skin="PAINT", sub=(0, 0, 1, 1), rcol=None):
    """Glazed opening seen from outside: reveal, frame, mullions at fractions of the width, and the room reflected and lit in one picture."""
    u0, u1, v0, v1 = h; w.reveal(skin, h, -d, rcol or col); frame(w, h, fw, d + .035, col); S(reg, w.r(u0, u1, v0, v1, d), sub=sub)      # the picture runs on behind the frame: no gap from the side
    for m in mull: u = u0 + (u1 - u0) * m; w.q("PAINT", u - fw / 2, u + fw / 2, v0 + fw, v1 - fw, d + .035, col)
    for m in bars: v = v0 + (v1 - v0) * m; w.q("PAINT", u0 + fw, u1 - fw, v - fw / 2, v + fw / 2, d + .035, col)


def shopfront(w, h, n, reg, depth=2.4, d=-.16, col=BLACKM, fw=.07, sides="IWALL", back=True, transom=0.0):
    """Real glass with a lit shop behind it: back wall picture, side walls, floor and ceiling."""
    u0, u1, v0, v1 = h; frame(w, h, fw, d + .04, col); glass(w.r(u0 + fw, u1 - fw, v0 + fw, v1 - fw, d), w.n)
    for i in range(1, n): u = u0 + (u1 - u0) * i / n; w.b("PAINT", u - fw / 2, u + fw / 2, v0 + fw, v1 - fw, d - .03, d + .05, col, top=False)
    if transom: w.b("PAINT", u0 + fw, u1 - fw, v1 - transom - fw, v1 - transom, d - .03, d + .05, col, ends=False, bottom=True)
    if not back: return
    D = d - depth; S(reg, w.r(u0, u1, v0, v1 + .1, D))
    for u, o in ((u0, w.u), (u1, -w.u)): T(sides, [w.p(u, v0, d), w.p(u, v0, D), w.p(u, v1 + .1, D), w.p(u, v1 + .1, d)], OFFW, o)
    T("IFLOOR", [w.p(u0, v0, d), w.p(u1, v0, d), w.p(u1, v0, D), w.p(u0, v0, D)], WHITE, UP); T("IWALL", [w.p(u0, v1 + .1, d), w.p(u1, v1 + .1, d), w.p(u1, v1 + .1, D), w.p(u0, v1 + .1, D)], OFFW, -UP)


def recess(w, h, D, side, scol, ceil, ccol, floor=None, fcol=WHITE):
    """Box cut into a wall: two sides and a ceiling, with an optional floor."""
    u0, u1, v0, v1 = h
    for u, o in ((u0, w.u), (u1, -w.u)): T(side, [w.p(u, v0, 0), w.p(u, v0, -D), w.p(u, v1, -D), w.p(u, v1, 0)], scol, o)
    T(ceil, [w.p(u0, v1, 0), w.p(u1, v1, 0), w.p(u1, v1, -D), w.p(u0, v1, -D)], ccol, -UP, w.n)
    if floor: T(floor, [w.p(u0, v0, 0), w.p(u1, v0, 0), w.p(u1, v0, -D), w.p(u0, v0, -D)], fcol, UP, w.u)


def door(w, u0, u1, v0, v1, d, col, glazed=True, reg="APT2", handle=True):
    w.q("PAINT", u0, u1, v0, v1, d, col)
    if glazed: S(reg, w.r(u0 + .14, u1 - .14, v0 + .28, v1 - .16, d + .012), sub=(.3, .1, .6, .9))
    if handle: w.b("METAL", u1 - .11, u1 - .07, v0 + .9, v0 + 1.2, d, d + .06, ALU, ends=False, top=False)


def blade(w, u, v, width, h, reg, arm=True):
    """Two-sided sign hung at right angles to a wall from a steel arm."""
    for s in (1, -1):
        P = [w.p(u + s * .025, v, .18), w.p(u + s * .025, v, .18 + width), w.p(u + s * .025, v + h, .18 + width), w.p(u + s * .025, v + h, .18)]
        if (normal(P) @ (w.u * s)) < 0: P = [P[1], P[0], P[3], P[2]]
        S(reg, P)
    T("METAL", [w.p(u - .025, v, .18), w.p(u + .025, v, .18), w.p(u + .025, v, .18 + width), w.p(u - .025, v, .18 + width)], IRON, -UP)
    T("METAL", [w.p(u - .025, v + h, .18), w.p(u + .025, v + h, .18), w.p(u + .025, v + h, .18 + width), w.p(u - .025, v + h, .18 + width)], IRON, UP); w.q("METAL", u - .025, u + .025, v, v + h, .18 + width, IRON); w.q("METAL", u - .025, u + .025, v, v + h, .18, IRON, True)
    if arm: tube("METAL", w.p(u, v + h + .06, 0), w.p(u, v + h + .06, .25 + width), .03, .03, 4, BLACKM)


def condenser(x, y, z, face=1):
    """Ductless heat-pump outdoor unit on sleepers, fan towards +z or -z."""
    box("METAL", (x, y + .42, z), (.84, .66, .33), OFFW); d = .17 * face; P = [(x - .40, y + .12, z + d), (x + .22, y + .12, z + d), (x + .22, y + .72, z + d), (x - .40, y + .72, z + d)]
    S("FAN", P if face > 0 else [P[1], P[0], P[3], P[2]])


def rooftop(x, y, z, sx, sy, sz, col=GALV, fan=True):
    box("METAL", (x, y + sy / 2, z), (sx, sy, sz), col)
    if fan: k = min(sx, sz) * .42; S("FAN", [(x - k, y + sy + .01, z + k), (x + k, y + sy + .01, z + k), (x + k, y + sy + .01, z - k), (x - k, y + sy + .01, z - k)])


def bush(x, y, z, r, h, col, n=6):
    """Rounded shrub in the leaf band."""
    t0 = RNG.random() * 6; rings = ((.72, 0), (1.0, .42), (.64, .84), (.0, 1.0)); y0, y1 = SHEETS["LJ_RoofGround"][1]["LEAF"]; P, uv, c = [], [], []
    for j, (k, v) in enumerate(rings):
        for i in range(n + 1 if k else 1):
            i0 = i; i %= n; a = t0 + 2 * math.pi * (i + .5 * (j % 2)) / n; w = (.93, 1.09, .98, 1.12, .89, 1.03, .95)[(i * 3 + j) % 7]; P.append((x + r * k * w * math.cos(a), y + h * v, z + r * k * w * math.sin(a)))
            uv.append(((i0 + .5 * (j % 2)) * 2 * math.pi * r / n / 12.8 + t0 * .1, 1 - (y1 - 4 - (y1 - y0 - 8) * v) / N)); c.append(mul(col, .62 + .42 * v))
    m = n + 1; fs = [(j * m + i, (j + 1) * m + i, (j + 1) * m + i + 1, j * m + i + 1) for j in range(2) for i in range(n)] + [(2 * m + i, 3 * m, 2 * m + i + 1) for i in range(n)]; emit("LJ_RoofGround", P, uv, c, fs, True)


def spikes(x, y, z, r, h, col, n=7):
    """Strap leaves: cast-iron plant, sedge or fern. Each leaf is one folded triangle pair seen from both sides."""
    for i in range(n):
        a = 2 * math.pi * i / n + RNG.random() * .6; k = RNG.uniform(.75, 1.1); o = V(math.cos(a), 0, math.sin(a)); s = V(-o[2], 0, o[0]) * r * .16; b = V(x, y, z); m = b + o * r * .5 * k + UP * h * .8 * k; t = b + o * r * k + UP * h * .62 * k
        for q in ([b - s * .5, b + s * .5, m + s, m - s], [m - s, m + s, t]): T("LEAF", q, col, o * .3 + UP); T("LEAF", q, mul(col, .7), -o * .3 - UP)


def pot(x, y, z, r, h, col, plant="bush", pcol=SHRUB, n=8):
    tube("PAINT", (x, y, z), (x, y + h, z), r * .72, r, n, col); T("MULCH", [(x + r * .96 * math.cos(2 * math.pi * i / n), y + h - .04, z + r * .96 * math.sin(2 * math.pi * i / n)) for i in range(n)], WHITE, UP)
    bush(x, y + h - .05, z, r * 1.15, .55, pcol) if plant == "bush" else spikes(x, y + h - .05, z, r * 1.9, .75, pcol, 8); mark("PROP", (x, y + h / 2, z), None, (2 * r, h, 2 * r))


def planter(x, y, z, sx, sz, h, col, pcol=SHRUB, plant="bush"):
    """Square planter, slightly tapered."""
    P = lambda k, v: [(x + a * sx / 2 * k, y + v, z + b * sz / 2 * k) for a, b in ((-1, 1), (1, 1), (1, -1), (-1, -1))]; A, B = P(.84, 0), P(1, h)
    for i, o in enumerate(((0, 0, 1), (1, 0, 0), (0, 0, -1), (-1, 0, 0))): j = (i + 1) % 4; T("CONC", [A[i], A[j], B[j], B[i]], col, o)
    T("MULCH", P(.98, h - .03), WHITE, UP); bush(x, y + h - .05, z, min(sx, sz) * .58, .55, pcol) if plant == "bush" else spikes(x, y + h - .05, z, .62, .7, pcol, 8); mark("PROP", (x, y + h / 2, z), None, (sx, h, sz))


def picnic(x, z, y, yaw=0.0, col=TRIMW, check=False):
    """A-frame picnic table, long axis north to south at yaw 0. Its collider covers table and benches."""
    R = rot_y(yaw); P = lambda a, h, b: V(x, y + h, z) + R @ V(a, 0, b); L = 1.66; box("WOOD", P(0, .74, 0), (.76, .05, L), col, yaw, skip="")
    if check: S("CHECK", [P(-.39, .768, L / 2), P(.39, .768, L / 2), P(.39, .768, -L / 2), P(-.39, .768, -L / 2)], sub=(0, 0, 1, 1))
    for s in (-1, 1): box("WOOD", P(s * .66, .44, 0), (.26, .05, L), col, yaw, skip="")
    for b in (-.56, .56):
        box("WOOD", P(0, .40, b), (1.56, .09, .045), mul(col, .92), yaw, skip="we"); box("WOOD", P(0, .69, b), (.70, .07, .045), mul(col, .92), yaw, skip="wet")
        for s in (-1, 1):
            A, B = P(s * .62, 0, b + .03), P(s * .24, .71, b + .03); k = R @ V(.06, 0, 0); o = R @ V(0, 0, .045); q = [A - k, A + k, B + k, B - k]
            T("WOOD", q, col, o); T("WOOD", [p - o for p in q], mul(col, .8), -o); T("WOOD", [A + k * s, A + k * s - o, B + k * s - o, B + k * s], mul(col, .9), R @ V(s, .3, 0))
    mark("PROP", (x, y + .39, z), R, (1.58, .78, L))


def bistro(x, z, y, yaw, chairs=(0, math.pi), col=REDCH):
    """Folding steel cafe table and chairs."""
    tube("METAL", (x, y + .70, z), (x, y + .73, z), .30, .30, 8, col, cap=True); R0 = rot_y(yaw)
    for a in (.8, 2.37): o = R0 @ V(math.cos(a) * .24, 0, math.sin(a) * .24); tube("METAL", V(x, y, z) - o, V(x, y + .70, z) + o, .014, .014, 3, col)
    for a in chairs:
        R = rot_y(yaw + a); C = lambda u, h, d: V(x, y + h, z) + R @ V(u, 0, .58 + d); box("METAL", C(0, .45, 0), (.38, .025, .34), col, yaw + a, skip="")
        for s in (-.17, .17): tube("METAL", C(s, 0, -.19), C(s, .86, .22), .013, .013, 3, col); tube("METAL", C(s, 0, .22), C(s, .45, -.15), .013, .013, 3, col)
        for h in (.62, .78): k = .175 * (h - .62) / .16; q = [C(-.17, h - .045, .10 + k * .5), C(.17, h - .045, .10 + k * .5), C(.17, h + .045, .14 + k * .5), C(-.17, h + .045, .14 + k * .5)]; T("METAL", q, col, R @ V(0, 0, 1)); T("METAL", q, mul(col, .8), R @ V(0, 0, -1))
        mark("PROP", C(0, .44, .02), R, (.40, .88, .44))
    mark("PROP", (x, y + .37, z), None, (.58, .74, .58))


def staple(x, z, y, yaw=0.0, col=BIKE):
    """Square steel bike rack."""
    o = rot_y(yaw) @ V(.34, 0, 0); a, b = V(x, y, z) - o, V(x, y, z) + o; [tube("METAL", p - UP * .1, p + UP * .82, .03, .03, 4, col) for p in (a, b)]; tube("METAL", a + UP * .80, b + UP * .80, .03, .03, 4, col); mark("PROP", (x, y + .42, z), rot_y(yaw), (.76, .84, .10))


def festoon(a, b, sag, n=6, bulbs=True):
    """Edison string lights on a slack cable."""
    a, b = V(*a), V(*b); P = [a + (b - a) * t - UP * sag * 4 * t * (1 - t) for t in np.linspace(0, 1, n + 1)]; [tube("METAL", p, q, .008, .008, 3, BLACKM) for p, q in zip(P, P[1:])]
    for p in P[1:-1] if bulbs else (): tube("METAL", p, p - UP * .07, .018, .022, 3, BLACKM); tube("METAL", p - UP * .17, p - UP * .07, .0305, .020, 4, sw="amber"); E("amber", [p - UP * .17 + V(.03 * math.cos(t), 0, .03 * math.sin(t)) for t in (0, 1.571, 3.142, 4.712)], -UP)


def glow(x0, x1, z0, z1, y, sw="warm"):
    E(sw, [(x0, y, z0), (x1, y, z0), (x1, y, z1), (x0, y, z1)], -UP)


def pie(x, y, z, r, kind, stand=0.0, n=8):
    """A whole pie: plate, crimped crust and a picture of its top."""
    if stand: tube("PAINT", (x, y, z), (x, y + stand, z), .05, .03, 4, TRIMW); tube("PAINT", (x, y + stand - .006, z), (x, y + stand, z), r * 1.15, r * 1.15, n, TRIMW, cap=True)
    b = y + stand; tube("IWOOD", (x, b, z), (x, b + .045, z), r * .80, r, n, srgb(226, 170, 104)); X, (rx, ry, rw, rh) = REGIONS[f"PIE{kind}"]; A = [2 * math.pi * i / n for i in range(n)]
    emit(X, [(x + r * math.cos(t), b + .045, z + r * math.sin(t)) for t in reversed(A)], [((rx + rw / 2 + rw * .48 * math.cos(t)) / N, 1 - (ry + rh / 2 + rh * .48 * math.sin(t)) / N) for t in reversed(A)], WHITE)


STROKES = {"W": ([(.05, 1, .22, 0), (.22, 0, .40, .8), (.40, .8, .58, 0), (.58, 0, .75, 1)], .80), "E": ([(.07, 0, .07, 1), (.07, .93, .50, .93), (.07, .52, .42, .52), (.07, .07, .50, .07)], .54), "L": ([(.07, 0, .07, 1), (.07, .07, .48, .07)], .50),
           "S": ([(.50, .93, .10, .93), (.08, .90, .08, .56), (.10, .52, .48, .52), (.50, .48, .50, .10), (.48, .07, .06, .07)], .58), "P": ([(.07, 0, .07, 1), (.07, .93, .46, .93), (.07, .46, .46, .46), (.50, .50, .50, .90)], .56),
           "N": ([(.07, 0, .07, 1), (.07, 1, .55, 0), (.55, 0, .55, 1)], .62), "T": ([(0, .93, .62, .93), (.31, 0, .31, .90)], .62)}


def arched(w, text, uc, vc, R, h, d, sw="cream", t=.19, gap=.16):
    """Block lettering on glass, set on an arch of radius R whose crown is at (uc, vc)."""
    L = sum(STROKES[c][1] + gap for c in text) - gap; x = -L / 2
    for c in text:
        st, adv = STROKES[c]; a = (x + adv / 2) * h / R; ca, sa = math.cos(a), math.sin(a)
        for x0, y0, x1, y1 in st:
            p, q = np.array([(x0 - adv / 2) * h, y0 * h]), np.array([(x1 - adv / 2) * h, y1 * h]); k = (q - p) / np.linalg.norm(q - p); n = np.array([-k[1], k[0]]) * t * h / 2; Q = [p - n, q - n, q + n, p + n]
            E(sw, [w.p(uc + R * sa + e[0] * ca + e[1] * sa, vc - R + R * ca - e[0] * sa + e[1] * ca, d) for e in Q], w.n)
        x += adv + gap


# ------------------------------------------------------------------------------------------------ 3330 SE Division: cedar block round a bamboo court
BAY = 9.59
PAT_N = {0: "BBBW", 1: "BWWW", 2: "BBBW"}               # floors 2 to 4, 33rd Pl (left) to west: B has its loggia on the left of the bay, W on the right
PAT_S = {0: "BWWW", 1: "BBWW", 2: "BWWW"}               # the top row follows the white balcony slabs on the ortho, the rest is interpretation
W30_N, W30_E, W30_S, W30_W = Wall(E30N, W30N), Wall(E30S, E30N), Wall(W30S, E30S), Wall(W30N, W30S)
PASS = (23.95, 27.65, F30, F30 + 2.95)                  # covered passage to the court, in metres along the Division front
GLAZ30 = [(.60, 3.30, 3, "SHOP0"), (3.90, 6.60, 3, "SHOP1"), (7.00, 9.15, 2, "SHOP0"), (13.15, 16.10, 3, "SHOP1"), (16.75, 19.00, 2, "SHOP0"), (19.40, 22.95, 3, "SHOP1"), (33.30, 36.00, 3, "SHOP0"), (36.60, 37.90, 1, "SHOP1")]
ENTRY30 = [(10.10, 12.50), (30.40, 32.70)]


def loggia(w, h, y, lit):
    """Recessed balcony: cedar lining, dark window wall, glass rail on an aluminium edge."""
    u0, u1, v0, v1 = h; D = 1.65; recess(w, h, D, "CEDAR", mul(CEDARW, .78), "CEDAR", CEDARW, "DECK", mul(OFFW, .7)); w.q("PAINT", u0, u1, v0, v1, -D, BLACKM)
    S(f"APT{lit}", w.r(u0 + .12, u1 - .95, v0 + .12, v1 - .22, -D + .01)); w.q("PAINT", u1 - 1.72, u1 - 1.64, v0 + .12, v1 - .22, -D + .02, BLACKM)
    w.b("METAL", u0, u1, v0 - .10, v0 + .10, -.04, .05, ALU, bottom=True); glass(w.r(u0 + .02, u1 - .02, v0 + .12, v0 + 1.08, -.03), w.n); w.b("METAL", u0, u1, v0 + 1.08, v0 + 1.12, -.06, 0, ALU, ends=False)
    q = [w.p(u1 - .62, v1 - .01, -.9), w.p(u1 - .50, v1 - .01, -.9), w.p(u1 - .50, v1 - .01, -1.02), w.p(u1 - .62, v1 - .01, -1.02)]; E("warm", q, -UP)


def strip(w, h, lit):
    """Low ribbon light in a dark metal band, with the cedar above oversailing it."""
    u0, u1, v0, v1 = h; w.reveal("METAL", h, .12, BLACKM, sill=True); w.q("METAL", u0, u1, v0, v1, -.12, BLACKM); a = u0 + .32; S(f"APT{lit}", w.r(a, u1 - .32, v0 + .18, v1 - .10, -.105), sub=(.05, .42, .95, .66))
    for k in (.22, .78): u = a + (u1 - .32 - a) * k; w.q("PAINT", u - .035, u + .035, v0 + .18, v1 - .10, -.09, BLACKM)
    w.b("METAL", u0, u1, v1 - .03, v1 + .05, 0, .07, BLACKM, bottom=True)


def front30(w, pats, bays, x0=0.0):
    """Three storeys of the repeating flat: loggia, ribbon light, big window, flipped from floor to floor."""
    holes, todo = [], []
    for f, pat in pats.items():
        for i, p in enumerate(pat[:bays]):
            u, y = x0 + BAY * i, L30[f]; A, Sx, C = ((.28, 2.98), (2.98, 6.62), (6.62, 9.30)) if p == "B" else ((6.62, 9.30), (2.98, 6.62), (.28, 2.98)); lit = RNG.randrange(4)
            b, s, c = (u + A[0], u + A[1], y, y + 2.48), (u + Sx[0], u + Sx[1], y + .72, y + 1.54), (u + C[0], u + C[1], y + .42, y + 2.42); holes += [b, s, c]; todo.append((p, b, s, c, y, lit))
    w.skin("CEDAR", 0, w.L, F30 + 3.05, TOP30, holes)
    for p, b, s, c, y, lit in todo: loggia(w, b, y, lit); strip(w, s, (lit + 1) % 4); pane(w, c, f"APT{(lit + 2) % 4}", mull=(.24,) if p == "B" else (.76,))
    for i in range(1, bays): u = x0 + BAY * i; w.b("METAL", u - .05, u + .05, F30 + .12, TOP30 - .14, 0, .03, BLACKM, top=False)
    w.b("METAL", 0, w.L, F30 + 3.48, F30 + 3.54, 0, .05, BLACKM, bottom=True)


def build_3330():
    global OBJ
    OBJ = "DivLauretta_Building"; ring = [W30N, E30N, E30S, W30S]; skirt(ring, F30); base, head = F30, F30 + 3.05
    w = W30_N; front30(w, PAT_N, 4)
    holes = [(a, b, base + .15, head - .05) for a, b, _, _ in GLAZ30] + [(a, b, base, head - .05) for a, b in ENTRY30] + [(PASS[0], PASS[1], base, PASS[3])]; w.skin("CEDAR", 0, w.L, base, head, holes); plinth(w, F30, holes)
    for (a, b, n, reg), h in zip(GLAZ30, holes): w.reveal("CEDAR", h, .18, mul(WHITE, .9)); shopfront(w, h, n, reg, d=-.18)
    for (a, b), h in zip(ENTRY30, holes[len(GLAZ30):]):
        recess(w, h, 1.5, "CEDAR", CEDARW, "CEDAR", CEDARW, "CONC"); g = (a, b, F30, h[3]); frame(w, g, .08, -1.45, BLACKM); S("SHOP1", w.r(a, b, g[2], g[3], -1.49), sub=(.1, 0, .6, 1)); u = (a + b) / 2; w.q("PAINT", u - .04, u + .04, g[2], g[3], -1.44, BLACKM); w.b("METAL", u + .1, u + .14, F30 + .9, F30 + 1.3, -1.45, -1.39, ALU, ends=False, top=False)
        x0, z0 = w.xz(b - .8, -.7); glow(x0, x0 + .16, z0 - .08, z0 + .08, h[3] - .01)
    # passage
    D = abs(COURT[0][1] - W30N[1]) + .03; h = (PASS[0], PASS[1], F30, PASS[3]); recess(w, h, D, "CEDAR", CEDARW, "CEDAR", CEDARW, "PAVER", WHITE)
    for k in (1.0, 3.2, 5.4, 7.2): x0, z0 = w.xz((PASS[0] + PASS[1]) / 2, -k); glow(x0 - .10, x0 + .10, z0 - .10, z0 + .10, PASS[3] - .012)
    for u, o in ((PASS[0], w.u), (PASS[1], -w.u)):       # lobby and bicycle-room doors
        q = [w.p(u, F30, -3.0) + o * .02, w.p(u, F30, -4.1) + o * .02, w.p(u, F30 + 2.2, -4.1) + o * .02, w.p(u, F30 + 2.2, -3.0) + o * .02]; T("PAINT", q, BLACKM, o)
    # street fittings
    for u in (BAY, 2 * BAY + .0, 3 * BAY):               # up-and-down lights on the dark joints
        w.b("METAL", u - .07, u + .07, F30 + 2.35, F30 + 2.70, .03, .17, BLACKM); q = [w.p(u - .06, F30 + 2.34, .05), w.p(u + .06, F30 + 2.34, .05), w.p(u + .06, F30 + 2.34, .16), w.p(u - .06, F30 + 2.34, .16)]; E("warm", q, -UP)
        E("warm", [p + UP * .375 for p in q], UP)
    blade(w, 12.85, F30 + 2.32, .78, .62, "BLADE30"); S("N3330", w.r(PASS[1] - 1.35, PASS[1] - .45, F30 + 3.00, F30 + 3.38, .012))
    # 33rd Place side, seen edge-on in the photo; west side faces the neighbour's gable
    e = W30_E; L = e.L; win = [(1.2, 3.9), (11.0, 13.6), (15.5, 18.1)]; rib = [(3.9, 7.2), (7.7, 11.0), (18.1, 21.1)]; holes, todo = [], []
    for f, y in enumerate(L30):
        for a, b in win: h = (a, b, y + .42, y + 2.42); holes.append(h); todo.append((pane, h))
        for a, b in rib: h = (a, b, y + .72, y + 1.54); holes.append(h); todo.append((strip, h))
    e.skin("CEDAR", 0, L, head, TOP30, holes)
    for i, (fn, h) in enumerate(todo):
        if fn is strip: strip(e, h, i % 4)
        else: pane(e, h, f"APT{(i * 3) % 4}", mull=(.26,))
    G = [(19.0, 21.9, base + .15, head - .05), (14.9, 17.9, base + .15, head - .05), (9.3, 10.4, F30, F30 + 2.35), (3.0, 5.6, F30, F30 + 2.75)]; e.skin("CEDAR", 0, L, base, head, G); plinth(e, F30, G)
    for h, r in zip(G[:2], ("SHOP0", "SHOP1")): e.reveal("CEDAR", h, .18, mul(WHITE, .9)); shopfront(e, h, 3, r, d=-.18)
    for h, c in zip(G[2:], (BLACKM, GALV)): e.reveal("CEDAR", h, .18, WHITE); door(e, *h, -.18, c, c is BLACKM)
    e.b("METAL", 0, L, F30 + 3.48, F30 + 3.54, 0, .05, BLACKM, bottom=True)
    v = W30_W; holes = [(a, b, y + .72, y + 1.54) for y in L30 for a, b in ((2.6, 5.9), (9.4, 12.7), (16.4, 19.7))]; v.skin("CEDAR", 0, v.L, base, TOP30, holes); [strip(v, h, i % 4) for i, h in enumerate(holes)]
    s = W30_S; front30(s, PAT_S, 4); G = [(a, a + 2.3, F30 + .15, F30 + 2.55) for a in (2.2, 11.8, 21.4, 31.0)]; D2 = [(7.6, 8.6, F30 + .15, F30 + 2.3), (26.8, 27.8, F30 + .15, F30 + 2.3)]; s.skin("CEDAR", 0, s.L, base, head, G + D2); plinth(s, F30, G + D2)
    for i, h in enumerate(G): pane(s, h, f"APT{i}", mull=(.5,))
    for h in D2: s.reveal("PAINT", h, .12, BLACKM); door(s, *h, -.12, BLACKM)
    court_3330(); roof_3330(ring)


def court_3330():
    """Slatted galleries, pavers, bamboo, planting beds and the blue fire pit."""
    global OBJ
    NW_, NE_, SE_, SW_ = COURT; cw = [Wall(NW_, NE_), Wall(NE_, SE_), Wall(SE_, SW_), Wall(SW_, NW_)]; y0 = F30
    for i, c in enumerate(cw):
        long = i in (0, 2); px = (W30_N.xz(PASS[1])[0] - NW_[0], W30_N.xz(PASS[0])[0] - NW_[0]) if i == 0 else None; c.skin("SLAT", 0, c.L, y0, L30[0], [(px[0], px[1], y0, PASS[3])] if px else ())
        for f, y in enumerate(L30):
            top = L30[f + 1] if f < 2 else TOP30; H = [(a, a + 1.7, y + .95, y + 2.35) for a in ((3.0 + 1.9 * f, 11.6 + 1.3 * f) if long else (2.2,))]; c.skin("SLAT", 0, c.L, y, top, H)
            for h in H: c.reveal("CEDAR", h, .5, mul(CEDARW, .8)); S("APT0", c.r(*h, -.5), sub=(.1, .2, .9, .95)); c.b("SLAT", h[0] - .1, h[1] + .1, h[2] - .95, h[2], .01, .22, WHITE, bottom=True)
            c.b("METAL", 0, c.L, y - .05, y + .03, 0, .05, BLACKM, ends=False, bottom=True)
    OBJ = "DivLauretta_Site"; T("PAVER", [(p[0], F30 + .005, p[1]) for p in COURT], WHITE, UP)
    beds = [(-680.3, -675.6, 670.9, 672.5), (-673.6, -667.2, 670.7, 672.45), (-666.2, -661.9, 669.0, 672.4)]
    for x0, x1, z0, z1 in beds:
        box("CONC", ((x0 + x1) / 2, F30 + .20, (z0 + z1) / 2), (x1 - x0, .40, z1 - z0), CONCC, skip="bt"); flat("MULCH", x0, x1, z0, z1, F30 + .40); mark("PROP", ((x0 + x1) / 2, F30 + .2, (z0 + z1) / 2), None, (x1 - x0, .40, z1 - z0))
        for k in range(3): bush(x0 + (x1 - x0) * (k + .5) / 3, F30 + .38, z0 + .45, .42, .62, FERN, 5)
        for k in range(4): bamboo(x0 + (x1 - x0) * (k + .3 + RNG.random() * .4) / 4, F30 + .38, z1 - .35 - RNG.random() * .5)
    x, z = -674.6, 671.4; box("METAL", (x, F30 + .24, z), (.78, .48, .78), srgb(62, 138, 168)); tube("PAINT", (x, F30 + .48, z), (x, F30 + .76, z), .13, 0, 5, sw="amber"); mark("PROP", (x, F30 + .24, z), None, (.78, .48, .78))
    OBJ = "DivLauretta_Building"


def bamboo(x, y, z):
    """Culm with drooping leaf sprays, each a slim triangle seen from both sides."""
    h = RNG.uniform(6.0, 8.5); a = RNG.random() * 6.28; top = V(x + .5 * math.cos(a), y + h, z + .25 * math.sin(a)); b = V(x, y, z); tube("LEAF", b, top, .035, .015, 3, BAMBOO)
    for i in range(9):
        t = .30 + .075 * i; p = b + (top - b) * t; g = a + i * 2.4; o = V(math.cos(g), 0, math.sin(g)); s = V(-o[2], 0, o[0]) * .16; q = [p - s, p + o * .75 - UP * .42, p + s]; c = mul(FERN, .9 + .05 * (i % 4)); T("LEAF", q, c, UP); T("LEAF", q, mul(c, .6), -UP)


def roof_3330(ring):
    global OBJ
    OBJ = "DivLauretta_Roof"; y = ROOF30
    for i in range(4): j = (i + 1) % 4; T("MEMBRANE", [(ring[i][0], y, ring[i][1]), (ring[j][0], y, ring[j][1]), (COURT[j][0], y, COURT[j][1]), (COURT[i][0], y, COURT[i][1])], WHITE, UP)
    coping(ring, y, TOP30, .28, BLACKM); outer = inset(COURT, -.25)
    for a, b, p, q in zip(COURT, COURT[1:] + COURT[:1], outer, outer[1:] + outer[:1]):       # kerb round the light court
        o = V(p[0] - a[0] + q[0] - b[0], 0, p[1] - a[1] + q[1] - b[1]); T("PANEL", [(p[0], y, p[1]), (q[0], y, q[1]), (q[0], TOP30, q[1]), (p[0], TOP30, p[1])], OFFW, o); T("METAL", [(a[0], TOP30, a[1]), (b[0], TOP30, b[1]), (q[0], TOP30, q[1]), (p[0], TOP30, p[1])], CEDARW, UP)
    box("PANEL", (-683.0, y + 1.25, 667.4), (3.2, 2.5, 3.6), OFFW); flat("METAL", -684.65, -681.35, 665.55, 669.25, y + 2.52, GALV); rooftop(-683.3, y + 2.52, 668.0, .8, .45, .8)
    for cx, cz in ((-683.4, 661.8), (-675.9, 661.8), (-666.1, 661.8), (-656.3, 661.8), (-683.4, 677.2), (-673.7, 677.2), (-664.1, 677.2), (-655.0, 677.2)):       # four flats share each cluster
        rooftop(cx, y, cz, 1.0, .75, .8); [condenser(cx + 1.6, y, cz + dz) for dz in (-.45, .65)]; condenser(cx + 2.7, y, cz + .1)
    for x in (-658.9, -657.9): rooftop(x + 1.0, y, 664.2, .7, 1.1, .7)
    rooftop(-686.2, y, 672.0, .7, .9, 2.6, OFFW, False); tube("METAL", (-687.6, y, 667.0), (-687.6, y + 1.3, 667.0), .12, .12, 6, GALV, cap=True)


# ------------------------------------------------------------------------------------------------ 3360 SE Division: dark shingles, white window boxes, light slot
W60_N, W60_W, W60_S, W60_E = Wall(E60N, W60N), Wall(W60N, W60S), Wall(W60S, E60S), Wall(E60S, E60N)
VOID = (5.74, 8.68)                                     # white recess beside the east shop, metres from the north-east corner
SLOT = (14.27, 16.78)                                   # the surveyed light slot, open to the sky above the second storey
# Window centres fitted to the photograph. A: full glass; L, R: white panel on the left or right half
WIN60_N = {2: ((1.20, "A"), (2.87, "R"), (4.52, "L"), (6.33, "A"), (8.01, "R"), (9.55, "A"), (11.23, "R"), (12.95, "A"), (18.03, "A"), (19.75, "R"), (21.50, "R"), (23.23, "A"), (24.98, "A")),
           1: ((1.45, "A"), (3.05, "R"), (4.75, "A"), (9.55, "A"), (11.23, "R"), (12.95, "A"), (18.03, "A"), (19.75, "R"), (21.50, "L"), (23.23, "A"), (24.98, "A")),
           0: ((1.54, "A"), (3.17, "A"), (4.82, "A"), (9.75, "A"), (11.43, "R"), (13.10, "L"), (14.80, "L"), (16.48, "A"), (18.15, "A"), (19.86, "R"), (21.60, "R"), (23.30, "A"), (25.03, "A"))}
WIN60_W = {2: ((2.15, "A"), (4.95, "A"), (7.45, "L"), (9.65, "A")), 1: ((2.15, "A"), (4.95, "A"), (7.45, "L"), (9.65, "A"), (11.62, "A"), (13.38, "A"), (15.00, "L"), (16.50, "A"), (17.86, "A")),
           0: ((2.15, "A"), (4.95, "A"), (7.45, "L"), (9.65, "A"), (11.62, "A"), (13.38, "A"), (15.00, "L"), (16.50, "A"), (17.86, "A"))}
WW, WS, WH = 1.15, .38, 2.48                            # window width, sill and head above the floor


def whole(c, y):
    return (c - WW / 2, c + WW / 2, y + WS, y + WH)


def window60(w, c, y, kind, lit):
    """White metal box standing proud of the shingles around a tall light."""
    u0, u1, v0, v1 = h = whole(c, y); P, d = .07, -.11; t = .07
    for a, b, e, f in ((u0 - .03, u0 + t, v0, v1), (u1 - t, u1 + .03, v0, v1), (u0 - .03, u1 + .03, v1 - t, v1 + .03), (u0 - .03, u1 + .03, v0 - .03, v0 + t)): w.q("PAINT", a, b, e, f, P, TRIMW)
    a0, a1, b0, b1 = u0 - .03, u1 + .03, v0 - .03, v1 + .03
    for u, o in ((a0, -w.u), (a1, w.u)): T("PAINT", [w.p(u, b0, 0), w.p(u, b0, P), w.p(u, b1, P), w.p(u, b1, 0)], mul(TRIMW, .9), o)
    for v, o in ((b0, -UP), (b1, UP)): T("PAINT", [w.p(a0, v, 0), w.p(a1, v, 0), w.p(a1, v, P), w.p(a0, v, P)], mul(TRIMW, .8 if o[1] < 0 else 1), o)
    i = (u0 + t, u1 - t, v0 + t, v1 - t)
    for u, o in ((i[0], w.u), (i[1], -w.u)): T("PAINT", [w.p(u, i[2], P), w.p(u, i[2], d), w.p(u, i[3], d), w.p(u, i[3], P)], mul(TRIMW, .92), o)
    for v, o in ((i[2], UP), (i[3], -UP)): T("PAINT", [w.p(i[0], v, P), w.p(i[1], v, P), w.p(i[1], v, d), w.p(i[0], v, d)], mul(TRIMW, .8 if o[1] < 0 else 1), o)
    g = {"A": (i[0], i[1]), "L": (i[0] + .46, i[1]), "R": (i[0], i[1] - .46)}[kind]; S(f"APT{lit}", w.r(*g, i[2], i[3], d), sub=(.08, 0, .55, 1) if kind == "A" else (.3, 0, .55, 1))
    if kind != "A": k = (i[0], g[0]) if kind == "L" else (g[1], i[1]); w.q("PAINT", *k, i[2], i[3], d + .05, TRIMW); u = k[1] if kind == "L" else k[0]; T("PAINT", [w.p(u, i[2], d), w.p(u, i[2], d + .05), w.p(u, i[3], d + .05), w.p(u, i[3], d)], mul(TRIMW, .85), w.u if kind == "L" else -w.u)


def build_3360():
    global OBJ
    OBJ = "DivLauretta_Building"; ring = [E60N, W60N, W60S, E60S]; skirt(ring, F60); base = F60; w = W60_N; L = w.L
    # Division front. The shingles come down to the pavement only at the narrow east shop
    E3 = [(1.20, 2.29, base + .15, F60 + 2.95), (2.77, 3.92, base + .15, F60 + 2.95), (4.35, 5.44, base, F60 + 2.95)]; w.skin("SHINGLE", 0, VOID[0], base, CLAD60, E3); plinth(w, F60, E3 + [(VOID[0], w.L, 0, 99)]); void = (*VOID, CLAD60, L60[1] + 2.35)
    low = [whole(c, L60[f]) for f in (0, 1) for c, _ in WIN60_N[f]]; w.skin("SHINGLE", 0, L, CLAD60, L60[1], [h for h in low if h[3] < L60[1] + .1] + [void])
    up = [whole(c, L60[f]) for f in (1, 2) for c, _ in WIN60_N[f]]
    for a, b in ((0, SLOT[0]), (SLOT[1], L)): w.skin("SHINGLE", a, b, L60[1], TOP60, [h for h in up if a < h[0] < b] + ([void] if a == 0 else []))
    for f, W in WIN60_N.items(): [window60(w, c, L60[f], k, RNG.randrange(4)) for c, k in W]
    w.b("PAINT", VOID[1], L, CLAD60 - .09, CLAD60, -.02, .03, TRIMW, bottom=True)
    for i, h in enumerate(E3):                          # two display windows and the shop door, white reveals
        w.reveal("PAINT", h, .22, TRIMW); w.b("PAINT", h[0] - .05, h[0] + .04, h[2], h[3], -.02, .05, TRIMW); w.b("PAINT", h[1] - .04, h[1] + .05, h[2], h[3], -.02, .05, TRIMW)
        if i < 2: shopfront(w, h, 1, "SHOP0", 1.6, -.2, ALU)
        else: frame(w, h, .09, -.18, BLACKM); S("SHOP1", w.r(*h, -.21), sub=(.2, 0, .5, 1)); w.b("METAL", h[1] - .2, h[1] - .16, F60 + .9, F60 + 1.3, -.18, -.12, ALU, ends=False, top=False)
    S("GREEN", w.r(1.45, 2.05, F60 + 1.45, F60 + 2.2, -.19)); blade(w, .55, F60 + 2.5, .85, .62, "ADORN")
    # white recess: passage below, balcony and dark window above
    D = 2.6; u0, u1 = VOID; recess(w, (u0, u1, CLAD60, void[3]), D, "PANEL", OFFW, "PANEL", OFFW); w.q("PANEL", u0, u1, L60[0], void[3], -D, OFFW); w.b("VBOARD", u0, u1, L60[0] - .85, L60[0] + .12, -D, .0, OFFW, ends=False, bottom=True)
    glass(w.r(u0, u1, L60[0] + .14, L60[0] + 1.08, -.06), w.n); w.b("METAL", u0, u1, L60[0] + 1.08, L60[0] + 1.12, -.09, -.03, ALU, ends=False); h = (u0 + .95, u1 - .3, L60[1] + .9, L60[1] + 2.15); w.b("PAINT", *h, -D, -D + .05, BLACKM, bottom=True); S("APT1", w.r(h[0] + .08, h[1] - .08, h[2] + .08, h[3] - .08, -D + .06), sub=(.1, .2, .9, .9))
    h = (u0 + .3, u0 + 1.25, L60[0] + .12, L60[0] + 2.25); w.q("PAINT", *h, -D + .02, BLACKM); S("APT2", w.r(h[0] + .1, h[1] - .1, h[2] + .1, h[3] - .1, -D + .03), sub=(.3, 0, .6, 1))
    D = 4.2; c = L60[0] - .85; recess(w, (u0, u1, F60, c), D, "PANEL", OFFW, "PANEL", OFFW, "CONC"); w.q("PANEL", u0, u1, F60, c, -D, OFFW); door(w, u0 + .9, u0 + 1.85, F60, F60 + 2.2, -D + .02, BLACKM); x0, z0 = w.xz((u0 + u1) / 2, -2.0); glow(x0 - .12, x0 + .12, z0 - .12, z0 + .12, c - .012)
    for u, o in ((u0, w.u), (u1, -w.u)): T("PANEL", [w.p(u, c, 0), w.p(u, c, -.05), w.p(u, CLAD60, -.05), w.p(u, CLAD60, 0)], OFFW, o)
    S("N3360", w.r(u0 + .45, u0 + 1.05, c + .12, c + .48, .012))
    # glazed shops, set back under the shingles
    R = -.34; w.b("VBOARD", VOID[1], 10.63, F60, CLAD60, R, 0, OFFW, top=False); E_ = [(10.63, 16.22, 6, "SHOP0"), (17.03, 19.42, 3, "SHOP1"), (20.22, 24.60, 5, "SHOP0")]
    for a, b, n, reg in E_: w.b("CONC", a, b, F60, F60 + .16, R - .1, R + .08, CONCC, ends=False); shopfront(w, (a, b, F60 + .16, CLAD60 - .09), n, reg, 2.6, R, ALU)
    for a, b in ((16.22, 17.03), (19.42, 20.22)): w.q("PAINT", a, b, F60, CLAD60 - .09, R + .02, GALV); w.b("METAL", b - .14, b - .1, F60 + .9, F60 + 1.3, R + .02, R + .09, ALU, ends=False, top=False)
    T("PANEL", [w.p(10.63, CLAD60 - .09, 0), w.p(L, CLAD60 - .09, 0), w.p(L, CLAD60 - .09, R), w.p(10.63, CLAD60 - .09, R)], OFFW, -UP)
    # the corner glass turns south on a diagonal, then the building opens into a warm-lit drive
    v = W60_W; p0, p1 = w.xz(24.60, R), v.xz(4.3, -2.3); k = Wall(p0, p1); T("PANEL", [(*w.p(24.60, CLAD60 - .09, 0),), (*v.p(0, CLAD60 - .09, 0),), (*v.p(4.3, CLAD60 - .09, 0),), (*v.p(4.3, CLAD60 - .09, -2.3),)], OFFW, -UP)
    k.b("CONC", 0, k.L, F60, F60 + .16, -.1, .08, CONCC, ends=False); shopfront(k, (0, k.L, F60 + .16, CLAD60 - .09), 5, "SHOP1", 2.0, 0, ALU, back=False); S("SHOP1", k.r(.1, k.L + .3, F60 + .16, CLAD60, -1.7))
    a, b, D = 4.3, 11.75, 4.6; c = CLAD60 - .09; T("PANEL", [v.p(a, c, 0), v.p(b, c, 0), v.p(b, c, -D), v.p(a, c, -D)], WARMW, -UP); v.q("PANEL", a, b, F60, c, -D, WARMW); T("PANEL", [v.p(a, F60, -2.3), v.p(a, F60, -D), v.p(a, c, -D), v.p(a, c, -2.3)], WARMW, v.u); T("SHINGLE", [v.p(b, F60, 0), v.p(b, F60, -D), v.p(b, c, -D), v.p(b, c, 0)], WHITE, -v.u)
    T("CONC", [v.p(0, F60 + .004, -.02), v.p(b, F60 + .004, -.02), v.p(b, F60 + .004, -D), v.p(a, F60 + .004, -D), v.p(a, F60 + .004, -2.3)], WHITE, UP)
    for q in (5.3, 7.1, 9.2): v.b("PAINT", q, q + 1.0, F60, F60 + 2.15, -D, -D + .04, TRIMW)
    for q in (5.6, 8.0, 10.4):
        for d in (-1.2, -3.2): x0, z0 = v.xz(q, d); glow(x0 - .11, x0 + .11, z0 - .11, z0 + .11, c - .012)
    G = [(q - .48, q + .48, base, F60 + 2.35) for q in (12.9, 14.55, 16.2, 17.7)]; v.skin("SHINGLE", b, v.L, base, CLAD60, G); plinth(v, F60, G + [(0, b, 0, 99)])
    for h in G: v.reveal("PAINT", h, .14, TRIMW); door(v, *h, -.14, GALV, False)
    low = [whole(c_, L60[f]) for f in (0, 1) for c_, _ in WIN60_W[f]]; v.skin("SHINGLE", 0, v.L, CLAD60, L60[2], low); zs = 11.08; top = [whole(c_, L60[2]) for c_, _ in WIN60_W[2]]; v.skin("SHINGLE", 0, zs, L60[2], TOP60, top)
    for f, W in WIN60_W.items(): [window60(v, c_, L60[f], k_, RNG.randrange(4)) for c_, k_ in W]
    v.b("PAINT", 0, b, CLAD60 - .09, CLAD60, -.02, .03, TRIMW, bottom=True)
    # the two sides nobody photographed carry the same window on a plainer rhythm
    s = W60_S; cs = [(1.6 + 2.53 * i, "ALAR"[i % 4]) for i in range(10)]; G = [(4.0, 4.95, base, F60 + 2.3), (19.0, 19.95, base, F60 + 2.3)]; s.skin("SHINGLE", 0, s.L, base, L60[2], [whole(c_, L60[f]) for f in (0, 1) for c_, _ in cs] + G)
    for f in (0, 1): [window60(s, c_, L60[f], k_, RNG.randrange(4)) for c_, k_ in cs]
    for h in G: s.reveal("PAINT", h, .14, TRIMW); door(s, *h, -.14, GALV)
    e = W60_E; off = E60S[1] - Z_SET; cs = [(2.0, "A"), (5.4, "R"), (8.8, "A"), (12.2, "L"), (16.2, "A")]; e.skin("SHINGLE", 0, e.L, base, L60[2], [whole(c_, L60[f]) for f in (0, 1) for c_, _ in cs]); e.skin("SHINGLE", off, e.L, L60[2], TOP60, [whole(c_, L60[2]) for c_, _ in cs[1:]])
    for f in range(3): [window60(e, c_, L60[f], k_, RNG.randrange(4)) for c_, k_ in cs[1 if f == 2 else 0:]]
    slot_3360(); roof_3360()


def slot_3360():
    """White-lined light slot with a lime balustrade, open to the sky."""
    y = L60[1]; a, b, D = *SLOT, SL_ES[1] - SL_E[1]; w = W60_N
    for u, o in ((a, w.u), (b, -w.u)): T("PANEL", [w.p(u, y, 0), w.p(u, y, -D), w.p(u, TOP60, -D), w.p(u, TOP60, 0)], OFFW, o)
    w.q("PANEL", a, b, y, TOP60, -D, OFFW); T("DECK", [w.p(a, y + .03, 0), w.p(b, y + .03, 0), w.p(b, y + .03, -D), w.p(a, y + .03, -D)], GALV, UP); w.b("PAINT", a, b, y - .06, y + .06, -.1, .03, TRIMW, bottom=True)
    w.b("PAINT", a + .55, b, y + .06, y + 1.12, -.12, -.06, LIME); T("PAINT", [w.p(a + .55, y + .06, -.12), w.p(b, y + .06, -.12), w.p(b, y + 1.12, -.12), w.p(a + .55, y + 1.12, -.12)], LIME, -w.n)
    for v0, lit in ((y + .1, 2), (L60[2] + .1, 1)): w.b("PAINT", a + .45, b - .45, v0, v0 + 2.3, -D, -D + .05, BLACKM); S(f"APT{lit}", w.r(a + .55, b - .55, v0 + .1, v0 + 2.2, -D + .06), sub=(.1, 0, .7, 1))
    for u, o, s in ((a, w.u, 1), (b, -w.u, -1)):        # dark tall lights in the white side walls
        for v0 in (y + .5, L60[2] + .5): q = [w.p(u, v0, -1.5) + o * .02, w.p(u, v0, -2.7) + o * .02, w.p(u, v0 + 1.9, -2.7) + o * .02, w.p(u, v0 + 1.9, -1.5) + o * .02]; S("APT3", q if normal(q) @ o > 0 else [q[1], q[0], q[3], q[2]], sub=(.1, 0, .5, 1))


def roof_3360():
    """Main membrane roof, the lower terraces to the south and west, and the long rows of heat pumps."""
    global OBJ
    OBJ = "DivLauretta_Building"; y3, y = L60[2], ROOF60; xe, xw = E60S[0], W60S[0]; xs = X_SET
    s = Wall((xs, Z_SET), (xe, Z_SET)); H = [(a, a + 1.9, y3 + .08, y3 + 2.3) for a in (1.3, 5.0, 9.9, 14.0, 18.6, 22.2)]; s.skin("PANEL", 0, s.L, y3, TOP60, H)
    for i, h in enumerate(H): pane(s, h, f"APT{i % 4}", mull=(.5,))
    v = Wall((xs, Z_SETN), (xs, Z_SET)); h = (1.2, 2.5, y3 + .5, y3 + 2.4); v.skin("PANEL", 0, v.L, y3, TOP60, [h]); pane(v, h, "APT3"); r = Wall((W60_W.xz(11.08)[0], Z_SETN), (xs, Z_SETN)); r.q("PANEL", 0, r.L, y3, TOP60, 0, OFFW)
    OBJ = "DivLauretta_Roof"
    flat("GRAVEL", xw, xe, Z_SET, W60S[1], y3 + .02, srgb(190, 166, 142)); flat("GRAVEL", xw + .05, xs, Z_SETN, Z_SET, y3 + .02, srgb(190, 166, 142)); w = W60_W
    for a, b, o in ((w.xz(11.08), W60S, w), (W60S, E60S, W60_S), (E60S, (E60S[0], Z_SET), W60_E)): q = Wall(a, b); q.b("METAL", 0, q.L, y3 - .02, y3 + .14, -.22, .03, BLACKM); q.q("METAL", 0, q.L, y3, y3 + .14, -.22, BLACKM, True)
    for a, b in ((-626.9, -622.6), (-617.1, -612.8), (-610.2, -605.8)):                                      # three private terraces
        flat("DECK", a, b, Z_SET, 675.45, y3 + .05)
        for p, q in (((a, Z_SET), (a, 675.45)), ((a, 675.45), (b, 675.45)), ((b, 675.45), (b, Z_SET))): k = Wall(p, q); [k.q("METAL", 0, k.L, y3 + .05 + t, y3 + .09 + t, 0, GALV, back) for t in (.3, .65, 1.0) for back in (False, True)]; tube("METAL", k.p(0, y3, 0), k.p(0, y3 + 1.1, 0), .025, .025, 4, GALV)
    nx = W60N[0]; z = SL_ES[1]; n0 = E60N[1]
    for x0, x1, z0, z1 in ((SL_E[0], xe, n0, z), (nx, SL_W[0], n0, z), (w.xz(6.8)[0], xe, z, Z_SETN), (xs, xe, Z_SETN, Z_SET)): flat("MEMBRANE", x0, x1, z0, z1, y)
    ring = [E60N, SL_E, SL_ES, SL_WS, SL_W, W60N, w.xz(11.08), (xs, Z_SETN), (xs, Z_SET), (xe, Z_SET)]; coping(ring, y, TOP60, .24, BLACKM)
    box("PANEL", (-616.9, y + 1.3, 670.9), (2.9, 2.6, 3.0), OFFW); flat("METAL", -618.45, -615.35, 669.3, 672.5, y + 2.62, GALV); rooftop(-616.9, y + 2.62, 670.9, 1.3, .6, 1.3)
    rows = [(-614.2, 661.9, 4), (-608.4, 663.0, 3), (-609.5, 671.0, 5), (-621.3, 671.4, 3), (-624.9, 671.0, 4), (-624.6, 669.7, 3), (-626.3, 662.6, 2), (-626.3, 664.2, 2), (-626.3, 666.0, 2)]
    for x, zz, n in rows: [condenser(x + 1.05 * i, y, zz) for i in range(n)]
    for x, zz in ((-627.9, 661.3), (-629.9, 664.6), (-612.2, 664.0), (-607.6, 665.0), (-612.5, 669.8)): rooftop(x, y, zz, .95, .7, .85)


# ------------------------------------------------------------------------------------------------ 3384 SE Division: flat-roofed 1957 restaurant behind its parking lot
(E84N, W84N, W84S, E84S) = RINGS["b84"][0]
R84 = Wall(E84N, W84N)                                  # north roof edge, east to west; the walls stand back under it
Y84N, Y84S, FR = F84 + 3.58, F84 + 3.26, -1.50          # roof edge north and south, depth of the covered terrace


def build_3384():
    global OBJ
    OBJ = "DivLauretta_Building"; w, L, y = R84, R84.L, F84; i = .22; zf = E84N[1] - FR; ring = [(E84N[0] - i, zf), (W84N[0] + i, zf), (W84S[0] + i, W84S[1] - i), (E84S[0] - i, E84S[1] - i)]; skirt(ring, y)
    ry = lambda z: Y84N + (Y84S - Y84N) * (z - E84N[1]) / (E84S[1] - E84N[1]); top = lambda z: ry(z) - .30
    # front: glazing either side of a white projecting entry bay
    H = [(.55, 4.3, y + .72, y + 2.62), (4.5, 8.3, y + .72, y + 2.62), (11.6, 15.6, y + .72, y + 2.62), (15.75, 18.95, y + .72, y + 2.62)]; w.skin("VBOARD", i, L - i, y, top(zf), H, FR, CREAMW)
    f = Wall(ring[0], ring[1])
    for k, (h, n) in enumerate(zip(H, (2, 2, 3, 2))): g = (h[0] - i, h[1] - i, h[2], h[3]); f.reveal("PAINT", g, .10, BLACKM); shopfront(f, g, n, "ALPENROOM", 2.6, -.10, BLACKM)
    a, b = 15.75 - i, 18.95 - i                         # louvred timber screen in front of the west window
    for p in range(4):
        for q in range(2):
            x0, v0 = a + (b - a) * p / 4, y + .72 + .95 * q; n = 5
            for t in range(n): k = (t + .5) / n; f.q("WOOD", *((x0 + .02, x0 + .78, v0 + .95 * k - .05, v0 + .95 * k + .05) if (p + q) % 2 else (x0 + .8 * k - .045, x0 + .8 * k + .045, v0 + .02, v0 + .93)), .05, DARKW)
    B = Wall((w.xz(8.75)[0], w.xz(0, -.55)[1]), (w.xz(11.35)[0], w.xz(0, -.55)[1])); hd = (.50, 1.42, y, y + 2.15); hw = (1.52, 2.45, y + .95, y + 2.5); B.skin("VBOARD", 0, B.L, y, top(E84N[1]), [hd, hw], 0, CREAMW)
    for u, o in ((0, -B.u), (B.L, B.u)): T("VBOARD", [B.p(u, y, 0), B.p(u, y, -.95), B.p(u, top(zf), -.95), B.p(u, top(E84N[1]), 0)], CREAMW, o)
    B.reveal("PAINT", hd, .12, BLACKM); door(B, *hd, -.12, BLACKM); pane(B, hw, "ALPENROOM", sub=(.3, 0, .6, 1)); S("N3384", B.r(.17, .33, y + 1.35, y + 2.25, .012)); B.b("METAL", 1.85, 2.12, y + .5, y + .8, 0, .05, GALV)
    sides = [(Wall(ring[3], ring[0]), 1), (Wall(ring[1], ring[2]), 0), (Wall(ring[2], ring[3]), 0)]
    for s, east in sides: P = [s.p(0, y, 0), s.p(s.L, y, 0), s.p(s.L, top(s.xz(s.L)[1]), 0), s.p(0, top(s.xz(0)[1]), 0)]; T("CMU", P, CREAMW, s.n)
    s = sides[0][0]
    for u in (2.0, 5.2): h = (u, u + 1.5, y + 1.0, y + 2.3); s.b("PAINT", *h, 0, .04, BLACKM, bottom=True); S("ALPENROOM", s.r(u + .07, u + 1.43, h[2] + .07, h[3] - .07, .05), sub=(.3, 0, .7, 1))
    for q, u in ((sides[1][0], 7.5), (sides[2][0], 5.0)): door(q, u, u + .95, y, y + 2.1, .02, BLACKM, False)
    # roof: thin dark slab oversailing the terrace, falling to the south
    C = [(p[0], ry(p[1]), p[1]) for p in RINGS["b84"][0]]
    for p, q in zip(C, C[1:] + C[:1]): o = V(-(q[2] - p[2]), 0, q[0] - p[0]); o = -o if o @ (V(*p) - V(-589.4, 0, 677.2)) < 0 else o; T("WOOD", [V(*p) - UP * .36, V(*q) - UP * .36, q, p], CHARC, o)
    T("WOOD", [V(*p) - UP * .36 for p in (C[0], C[1])] + [(ring[1][0], ry(zf) - .36, zf), (ring[0][0], ry(zf) - .36, zf)], mul(CHARC, .7), -UP, w.u)
    G = [(q[0], ry(q[1]) - .36, q[1]) for q in ring]     # soffits on the other three sides
    for a, b in ((1, 2), (2, 3), (3, 0)): T("WOOD", [V(*C[a]) - UP * .36, V(*C[b]) - UP * .36, G[b], G[a]], mul(CHARC, .7), -UP, V(*C[b]) - V(*C[a]))
    OBJ = "DivLauretta_Roof"; T("MEMBRANE", C, WHITE, UP)
    rooftop(-589.4, ry(675.8) - .05, 675.8, 1.35, 1.0, 1.7); rooftop(-593.3, ry(679.7) - .05, 679.7, 3.6, .7, 1.3, GALV, False); rooftop(-584.4, ry(679.5) - .05, 679.5, 1.7, .9, 1.9)
    for x in (-594.0, -591.5): yy = ry(676.8); tube("METAL", (x, yy - .05, 676.8), (x, yy + .55, 676.8), .24, .28, 7, GALV, cap=True)
    yy = ry(674.0); tube("METAL", (-594.6, yy - .05, 674.0), (-594.6, yy + 2.1, 674.0), .13, .13, 7, ALU); tube("METAL", (-594.6, yy + 2.1, 674.0), (-594.6, yy + 2.3, 674.0), .22, .22, 7, ALU, cap=True, cap0=True)
    # weather curtains on the drip line, Alpine cut-out rail, timber gate with antlers
    OBJ = "DivLauretta_Site"; g = y; yb = Y84N - .40
    for a, b, n in ((.25, 8.55, 4), (11.55, 19.1, 3)):
        for back in (False, True): w.q("CANVAS", a, b, yb - .78, yb, -.14, BLACKM, back); w.q("CANVAS", a, b, g + .42, g + .66, -.14, BLACKM, back)
        glass(w.r(a, b, g + .66, yb - .78, -.14), w.n); [tube("METAL", w.p(a + (b - a) * k / n, g - .2, -.17), w.p(a + (b - a) * k / n, yb, -.17), .035, .035, 4, BLACKM) for k in range(n + 1)]; k = int((b - a) / .36)
        for j in range(k):                              # balcony boards with waisted sides
            c = a + (b - a) * (j + .5) / k; P = [(-.155, .06), (.155, .06), (.155, .30), (.10, .42), (.155, .54), (.155, .86), (-.155, .86), (-.155, .54), (-.10, .42), (-.155, .30)]; T("WOOD", [w.p(c + p, g + q, -.05) for p, q in (P[0], P[1], P[2], P[3], P[8], P[9])], ORANGEW, w.n); T("WOOD", [w.p(c + p, g + q, -.05) for p, q in (P[8], P[3], P[4], P[5], P[6], P[7])], ORANGEW, w.n)
        w.b("WOOD", a, b, g + .86, g + .92, -.10, 0, DARKW); solid(w, a, b, g - .2, g + 1.0, -.24, .02, "PROP")
    for u in (8.86, 11.28): w.b("WOOD", u - .10, u + .10, g - .3, g + 2.55, .10, .30, TIMBER); solid(w, u - .10, u + .10, g - .2, g + 2.5, .08, .32, "PROP")
    w.b("WOOD", 8.45, 11.70, g + 2.28, g + 2.62, .06, .34, TIMBER, bottom=True); c = 10.07
    for s_ in (-1, 1): Q = [(c, 2.66), (c + s_ * .22, 2.84), (c + s_ * .34, 3.12), (c + s_ * .25, 3.40)]; [tube("METAL", w.p(p[0], g + p[1], .30), w.p(q[0], g + q[1], .30), .025, .018, 3, CREAMW) for p, q in zip(Q, Q[1:])]; tube("METAL", w.p(Q[1][0], g + Q[1][1], .30), w.p(Q[1][0] + s_ * .02, g + 3.16, .36), .018, 0, 3, CREAMW); tube("METAL", w.p(Q[2][0], g + Q[2][1], .30), w.p(Q[2][0] + s_ * .16, g + 3.34, .30), .018, 0, 3, CREAMW)
    box("PAINT", w.p(c, g + 2.56, .36), (.12, .30, .10), CREAMW); flat("CONC", w.xz(L - i)[0], w.xz(i)[0], w.xz(0, .1)[1], zf, y + .006, CONCC)
    T("CONC", [w.p(i, y - .35, .1), w.p(L - i, y - .35, .1), w.p(L - i, y + .006, .1), w.p(i, y + .006, .1)], CONCC, w.n)
    lot_3384()


def lot_3384():
    """Pole sign, charcoal fence round the corner, the east beer garden and its string lights."""
    px, pz = -588.3, 658.1; gy = dem(px, pz); tube("METAL", (px, gy - .5, pz), (px, gy + 3.3, pz), .10, .10, 6, BLACKM); mark("POLE", (px, gy, pz), None, (.24, 4.6, .24)); cy = gy + 3.95
    box("METAL", (px, cy, pz), (.34, 1.30, 2.5), BLACKM, skip="")
    S("ALPEN", [(px + .18, cy - .58, pz + 1.18), (px + .18, cy - .58, pz - 1.18), (px + .18, cy + .58, pz - 1.18), (px + .18, cy + .58, pz + 1.18)]); S("ALPEN", [(px - .18, cy - .58, pz - 1.18), (px - .18, cy - .58, pz + 1.18), (px - .18, cy + .58, pz + 1.18), (px - .18, cy + .58, pz - 1.18)])
    F = [(-588.0, 658.5), (-580.9, 658.5), (-574.4, 659.3), (-571.7, 660.2), (-571.7, 668.6)]
    for a, b in zip(F, F[1:]):
        k = Wall(a, b); n = max(1, round(k.L / 4)); ys = [dem(*k.xz(k.L * j / n)) for j in range(n + 1)]
        for j in range(n):
            u0, u1 = k.L * j / n, k.L * (j + 1) / n
            for d, o in ((.05, k.n), (-.05, -k.n)): T("VBOARD", [k.p(u0, ys[j] - .2, d), k.p(u1, ys[j + 1] - .2, d), k.p(u1, ys[j + 1] + .98, d), k.p(u0, ys[j] + .98, d)], CHARC, o)
            T("WOOD", [k.p(u0, ys[j] + .98, .07), k.p(u1, ys[j + 1] + .98, .07), k.p(u1, ys[j + 1] + .98, -.07), k.p(u0, ys[j] + .98, -.07)], CHARC, UP, k.u); solid(k, u0, u1, ys[j] - .2, ys[j] + 1.0, -.08, .08, "PROP")
    for a, b, e in ((F[0], F[1], 0), (F[-2], F[-1], 1)): k = Wall(a, b); u = k.L * e; y = dem(*k.xz(u)); T("VBOARD", [k.p(u, y - .2, -.05), k.p(u, y - .2, .05), k.p(u, y + .98, .05), k.p(u, y + .98, -.05)], CHARC, k.u * (2 * e - 1))
    x0, x1, z0, z1 = -579.3, -571.9, 671.5, 682.4; gy = max(dem(x, z) for x in (x0, x1) for z in (z0, z1)) + .06; flat("DECK", x0, x1, z0, z1, gy, srgb(206, 180, 150)); mark("FLOOR", ((x0 + x1) / 2, gy - .15, (z0 + z1) / 2), None, (x1 - x0, .30, z1 - z0))
    for a, b in (((x0, z1), (x1, z1)), ((x1, z1), (x1, z0)), ((x1, z0), (x0 + 1.9, z0)), ((x0, z0), (x0, z1))):
        k = Wall(a, b); wall = a == (x0, z0)
        if not wall: [k.q("WOOD", 0, k.L, gy + .08 + t, gy + .34 + t, .0, TIMBER, back) for t in (0, .32, .64) for back in (False, True)]; solid(k, 0, k.L, gy - .2, gy + 1.05, -.06, .06, "PROP")
        k.q("WOOD", 0, k.L, gy - .5, gy, 0, DARKW)
    k = Wall((x0 + 1.9, z0), (x0, z0)); k.q("WOOD", 0, k.L, gy - .5, gy, 0, DARKW)
    for x, z in ((-577.2, 674.6), (-573.8, 674.6), (-577.2, 678.2), (-573.8, 678.2), (-575.5, 681.0)): picnic(x, z, gy, 0 if z < 680 else math.pi / 2, srgb(206, 138, 84))
    for x, z in ((x1 - .15, z0 + .1), (x1 - .15, z1 - .1)): tube("METAL", (x, gy - .5, z), (x, gy + 3.3, z), .04, .04, 4, BLACKM); mark("POLE", (x, gy, z), None, (.2, 3.3, .2))
    e = E84N[0] - .1; festoon((px, cy - .5, pz), (-586.0, Y84N, 671.1), .5, 9); festoon((px, cy - .5, pz), (e, Y84N, 671.2), .5, 10); festoon((e, Y84N, 671.3), (x1 - .15, gy + 3.2, z0 + .1), .35, 7); festoon((e, Y84S, 682.3), (x1 - .15, gy + 3.2, z0 + .1), .4, 8); festoon((e, Y84S, 682.3), (x1 - .15, gy + 3.2, z1 - .1), .35, 7)
    for x, z in ((-589.4, 657.9), (-598.4, 659.0)): gy = dem(x, z); tube("PAINT", (x, gy - .3, z), (x, gy + 1.15, z), .085, .085, 7, YELLOW, cap=True); mark("POLE", (x, gy, z), None, (.2, 1.1, .2))      # yellow posts at the driveway


# ------------------------------------------------------------------------------------------------ 3402 SE Division: corner shop (Wellspent Market) and Lauretta Jean's
MF, MW, JF = Wall((XM02, ZF02), (XW02, ZF02)), Wall((XW02, ZF02), (XW02, ZM02)), Wall((XE02, ZF02), (XM02, ZF02))
M_IN, M_BACK, M_D = (2.35, 5.30), (3.05, 4.70), 1.0     # splayed entrance of the corner shop: front corners, back corners, depth
J_IN, J_BACK, J_D = (2.45, 4.00), (2.80, 3.75), 1.0     # and of the pie shop, both in metres from the east end of each front
Y_EAVE, Y_KICK, Y_TOP02 = F02 + 6.25, F02 + 7.08, F02 + 7.95
ROOM_S = 667.0                                          # back wall of the pie shop's front room


def splay(w, a, b, D, v0, v1, left, right):
    """The two angled walls of a recessed shop door, each handed to a painter as a Wall facing the recess."""
    left(Wall(w.xz(a[0]), w.xz(b[0], -D))); right(Wall(w.xz(b[1], -D), w.xz(a[1])))
    T("PANEL", [w.p(a[0], v1, 0), w.p(a[1], v1, 0), w.p(b[1], v1, -D), w.p(b[0], v1, -D)], OFFW, -UP); T("CONC", [w.p(a[0], v0 + .004, 0), w.p(a[1], v0 + .004, 0), w.p(b[1], v0 + .004, -D), w.p(b[0], v0 + .004, -D)], WHITE, UP)


def build_3402():
    global OBJ
    OBJ = "DivLauretta_Building"; skirt([(XE02, ZF02), (XW02, ZF02), (XW02, ZM02), (-557.3, ZM02), (-557.3, ZS02), (XE02, ZS02)], F02); wellspent(); lauretta()


def wellspent():
    global OBJ
    y, w = F02, MF; sill, head = y + .85, y + 2.62; WE, WWn = (.22, 2.20, sill, head), (5.42, 7.70, sill, head); gap = (*M_IN, y, head + .05); w.skin("PANEL", 0, w.L, y, y + 2.70, [WE, WWn, gap], 0, ICE)
    for h, n, reg in ((WE, 2, "MARKET"), (WWn, 1, "MARKET")): w.reveal("PAINT", h, .10, SAGE); shopfront(w, h, n, reg, 2.3, -.10, SAGE)
    for u in (0, .12, 2.24, 5.31, 7.72, 7.80): w.b("PAINT", u, u + .10, y, y + 2.62, 0, .03, SAGE, top=False)
    for a, b in ((.22, 2.24), (5.41, 7.72)): w.b("PAINT", a, b, sill - .10, sill, 0, .05, SAGE, ends=False); w.b("PAINT", a, b, y, y + .10, 0, .03, SAGE, ends=False); [w.q("PAINT", u - .04, u + .04, y + .1, sill - .1, .02, SAGE) for u in np.linspace(a, b, 4)[1:-1]]

    def cant(k):
        k.q("PANEL", 0, k.L, y, y + .80, 0, ICE); h = (.08, k.L - .08, y + .80, head - .05); frame(k, (0, k.L, y + .80, head + .05), .08, .01, SAGE); S("MARKET", k.r(*h, -.03), sub=(.3, .1, .6, .9))
    splay(w, M_IN, M_BACK, M_D, y, head + .05, cant, cant)
    a, b = M_BACK; D = -M_D; w.q("PAINT", a, b, y + 2.25, head + .05, D, SAGE); S("MARKET", w.r(a + .1, b - .1, y + 2.30, head, D + .012), sub=(.1, .75, .6, .95)); m = a + .88
    w.q("PAINT", a, m, y, y + 2.25, D, srgb(150, 26, 34)); S("HOURS", w.r(a + .16, m - .14, y + .95, y + 1.75, D + .015)); S("MARKET", w.r(a + .16, m - .14, y + 1.75, y + 2.1, D + .015), sub=(.2, .5, .35, .7)); w.b("METAL", m - .1, m - .06, y + .95, y + 1.25, D, D + .06, ALU, ends=False, top=False)
    frame(w, (m, b, y, y + 2.25), .07, D + .01, SAGE); S("MARKET", w.r(m + .07, b - .07, y + .07, y + 2.18, D), sub=(.55, 0, .75, .9))
    for u, reg in ((2.48, "BOARD0"), (4.66, "BOARD1")): w.b("PAINT", u, u + .58, y + .55, y + 2.30, -.02, .05, TRIMW, bottom=True); S(reg, w.r(u + .02, u + .56, y + .58, y + 2.27, .055)); [tube("METAL", w.p(u + e, y - .15, .03), w.p(u + e, y + .55, .03), .018, .018, 3, TRIMW) for e in (.05, .53)]
    arched(w, "WELLSPENT", 6.56, y + 2.20, 1.55, .22, -.085); S("MARKETS", w.r(6.18, 6.94, y + 1.66, y + 1.90, -.085)); S("POSTER", w.r(.34, .66, y + .92, y + 1.32, -.085)); S("POSTER", w.r(1.30, 1.58, y + .92, y + 1.26, -.085), sub=(0, 0, 1, .9))
    # leaning signboard over the shop windows, panelled like the walls
    lean = lambda u, v: w.p(u, v, .44 - .42 * (v - y - 2.62) / 1.86); v0, v1 = y + 2.62, y + 4.48; T("PANEL", [lean(0, v0), lean(w.L, v0), lean(w.L, v1), lean(0, v1)], ICE, w.n); T("PANEL", [w.p(0, v0, .44), w.p(w.L, v0, .44), w.p(w.L, v0, 0), w.p(0, v0, 0)], SAGE, -UP)
    for u, o in ((0, -w.u), (w.L, w.u)): T("PANEL", [w.p(u, v0, 0), lean(u, v0), lean(u, v1), w.p(u, v1, 0)], ICE, o)
    for u in np.linspace(.05, w.L - .05, 8): q = [lean(u - .05, v0) + w.n * .015, lean(u + .05, v0) + w.n * .015, lean(u + .05, v1) + w.n * .015, lean(u - .05, v1) + w.n * .015]; T("PAINT", q, SAGE, w.n)
    for v in (v0, v1 - .10): q = [lean(0, v) + w.n * .02, lean(w.L, v) + w.n * .02, lean(w.L, v + .10) + w.n * .02, lean(0, v + .10) + w.n * .02]; T("PAINT", q, SAGE, w.n)
    # upper storey
    ys = Y_EAVE - .20; H = [(1.25, 2.95, y + 4.62, y + 5.90), (4.60, 6.60, y + 4.62, y + 5.90)]; w.skin("PANEL", 0, w.L, v1, ys, H, 0, ICE)
    for i, h in enumerate(H): pane(w, h, "APT3", mull=(.5,) if i == 0 else (.34, .66), bars=(.52,), col=SAGE)
    for a, b in ((4.68, 5.24), (5.95, 6.52)): w.q("CANVAS", a, b, y + 4.70, y + 5.82, -.10, srgb(206, 74, 92))
    for u in (0, 1.13, 2.97, 4.48, 6.62, w.L - .10): w.b("PAINT", u, u + .10, v1, ys, 0, .025, SAGE, top=False)
    # 34th Avenue side: smooth painted wall, old printer's mural, awninged flats
    m, C = MW, srgb(236, 238, 226); H = [(3.2, 4.6, y + 4.3, y + 5.55), (7.0, 8.4, y + 4.3, y + 5.55), (11.2, 12.1, y + 4.35, y + 5.55), (13.6, 15.7, y + 4.25, y + 5.65), (9.7, 10.55, y + 1.05, y + 2.35), (14.5, 15.3, y + 1.15, y + 2.35), (12.4, 13.35, y, y + 2.1)]
    m.skin("STUCCO", 0, m.L, y, ys, H, 0, C)
    for i, h in enumerate(H[:6]): pane(m, h, f"APT{(0, 3, 1, 2, 3, 2)[i]}", col=SAGE, mull=(.33, .67) if i == 3 else (), bars=() if i == 3 else (.5,))
    m.reveal("PAINT", H[6], .14, SAGE); door(m, *H[6], -.14, SAGE); d = .62
    for a, b in ((3.05, 4.75), (6.85, 8.55)):           # sheet-metal window awnings
        q = [m.p(a, y + 5.05, d), m.p(b, y + 5.05, d), m.p(b, y + 5.72, .02), m.p(a, y + 5.72, .02)]; T("CORR", q, SAGE, UP); T("CORR", q, mul(SAGE, .6), -UP); [T("METAL", [m.p(u, y + 5.05, d), m.p(u, y + 5.05, d - .02), m.p(u, y + 5.72, 0), m.p(u, y + 5.72, .02)], SAGE, o) for u, o in ((a, -m.u), (b, m.u))]
    a, b = 12.15, 13.6; T("SHAKE", [m.p(a, y + 2.3, .7), m.p(b, y + 2.3, .7), m.p(b, y + 2.72, 0), m.p(a, y + 2.72, 0)], SAGE, UP); T("PAINT", [m.p(a, y + 2.28, .7), m.p(b, y + 2.28, .7), m.p(b, y + 2.28, 0), m.p(a, y + 2.28, 0)], TRIMW, -UP); m.q("PAINT", a, b, y + 2.2, y + 2.32, .7, TRIMW)
    for u in (a + .1, b - .1): T("PAINT", [m.p(u, y + 2.28, .6), m.p(u + .06, y + 2.28, .6), m.p(u + .06, y + 1.8, .02), m.p(u, y + 1.8, .02)], TRIMW, m.n)
    m.b("PAINT", .62, 5.72, y + 1.16, y + 3.80, 0, .02, srgb(232, 190, 164), bottom=True); S("STATIONERY", m.r(.66, 5.68, y + 1.2, y + 3.76, .026)); tube("METAL", m.p(9.1, y, .06), m.p(9.1, ys, .06), .04, .04, 5, C)
    e, s = Wall((XM02, ZM02), (XM02, ZF02)), Wall((XW02, ZM02), (XM02, ZM02)); H = [(3.0, 4.3, y + 4.4, y + 5.6), (9.5, 10.8, y + 4.4, y + 5.6)]; e.skin("STUCCO", 0, e.L, y + 2.9, ys, H, 0, C); [pane(e, h, "APT1", col=SAGE, bars=(.5,)) for h in H]
    H = [(1.2, 2.1, y + 3.35, y + 5.4), (4.2, 6.2, y + 4.3, y + 5.6)]; s.skin("STUCCO", 0, s.L, y + 2.9, ys, H, 0, C); door(s, *H[0], -.02, SAGE); pane(s, H[1], "APT2", col=SAGE, mull=(.5,))
    # back room with a screened deck on its roof
    zr, xr, t = ZS02, -557.3, y + 3.3; r = Wall((xr, ZM02), (xr, zr)); q = Wall((xr, zr), (XM02, zr)); G = [(1.3, 3.9, y, y + 2.5)]; r.skin("STUCCO", 0, r.L, y, t, G, 0, C); r.reveal("PAINT", G[0], .12, TRIMW); r.q("CORR", *G[0], -.12, TRIMW); q.q("STUCCO", 0, q.L, y, t, 0, C)
    door(q, 4.6, 5.5, y, y + 2.1, .02, SAGE, False); flat("DECK", xr, XM02, ZM02, zr, t - .02, srgb(206, 190, 170)); [(k.b("PAINT", 0, k.L, t - .06, t + .10, -.16, .03, C), k.q("PAINT", 0, k.L, t - .03, t + .10, -.16, C, True)) for k in (r, q)]
    for k, a, b in ((r, .1, 3.0), (q, 0, q.L)):
        h1 = t + (2.1 if k is r else 1.05); [k.q("SLAT", a, b, t + .1, h1, -.08, srgb(150, 132, 112), back) for back in (False, True)]; k.b("WOOD", a, b, h1, h1 + .06, -.12, -.04, srgb(150, 132, 112))
    OBJ = "DivLauretta_Roof"; pent()


def pent():
    """Shingled skirt roof with a bell-cast eave, near-vertical shingled parapet above it, flat roof inside."""
    o = [(XW02 - .70, ZF02 - .56), (XM02 + .65, ZF02 - .56), (XM02 + .65, ZM02 + .55), (XW02 - .70, ZM02 + .55)]; i = [(XW02 - .02, ZF02 - .02), (XM02 + .02, ZF02 - .02), (XM02 + .02, ZM02 + .02), (XW02 - .02, ZM02 + .02)]; so = inset(i, .05); t = inset(i, .03); g = inset(i, -.10); ys = Y_EAVE - .20; c = srgb(196, 160, 132)
    for a in range(4):
        b = (a + 1) % 4; n = V(o[a][0] + o[b][0] - o[a - 2][0] - o[b - 2][0], 0, o[a][1] + o[b][1] - o[a - 2][1] - o[b - 2][1]); P = lambda r, k, v: (r[k][0], v, r[k][1])
        mid = [tuple(np.array(o[k]) * .42 + np.array(i[k]) * .58) for k in range(4)]; ym = Y_EAVE + .34       # bell-cast: shallow at the eave, steep at the wall
        for A, va, B, vb, k in ((o, Y_EAVE, mid, ym, .86), (mid, ym, i, Y_KICK, .95), (i, Y_KICK, t, Y_TOP02, 1.05)): T("SHAKE", [P(A, a, va), P(A, b, va), P(B, b, vb), P(B, a, vb)], mul(c, k), n + UP * .4)
        T("PAINT", [P(o, a, ys), P(o, b, ys), P(o, b, Y_EAVE), P(o, a, Y_EAVE)], SAGE, n); T("PANEL", [P(o, a, ys), P(o, b, ys), P(so, b, ys), P(so, a, ys)], srgb(190, 200, 196), -UP); inn = inset(t, .22)
        T("METAL", [P(t, a, Y_TOP02), P(t, b, Y_TOP02), P(inn, b, Y_TOP02), P(inn, a, Y_TOP02)], BLACKM, UP); T("PANEL", [P(inn, a, Y_TOP02 - .5), P(inn, b, Y_TOP02 - .5), P(inn, b, Y_TOP02), P(inn, a, Y_TOP02)], GALV, -n); T("METAL", [P(g, a, Y_TOP02 - .12), P(g, b, Y_TOP02 - .12), P(t, b, Y_TOP02), P(t, a, Y_TOP02)], BLACKM, n + UP * .3)
    T("MEMBRANE", [(p[0], Y_TOP02 - .5, p[1]) for p in inset(t, .22)], srgb(104, 108, 114), UP); rooftop(-553.0, Y_TOP02 - .5, 674.0, .7, .45, .6); tube("METAL", (-553.5, Y_TOP02 - .5, 669.8), (-553.5, Y_TOP02 + .1, 669.8), .07, .07, 5, GALV, cap=True)


def lauretta():
    """Teal and white clapboard front, striped awning, hand-lettered banner and the lit pie shop behind it."""
    global OBJ
    y, w, L = F02, JF, JF.L; sill, head = y + .55, y + 2.26; A, B = (.42, 2.20, sill, head), (4.28, 6.05, sill, head); gap = (*J_IN, y, y + 2.60); H = [A, B, gap]
    for v0, v1, c, nm in ((y, y + .10, NAVY, "PAINT"), (y + .10, y + .93, TEAL, "VBOARD"), (y + .93, y + 1.01, NAVY, "PAINT"), (y + 1.01, y + 2.95, TRIMW, "VBOARD")): w.skin(nm, 0, L, v0, v1, H, 0, c)
    for h in (A, B): w.reveal("PAINT", h, .08, NAVY); shopfront(w, h, 1, "MARKET", 1, -.08, NAVY, .08, back=False); [w.b("PAINT", *q, 0, .035, NAVY, bottom=True) for q in ((h[0] - .08, h[1] + .08, h[3], h[3] + .09), (h[0] - .08, h[1] + .08, h[2] - .09, h[2]), (h[0] - .08, h[0], h[2], h[3]), (h[1], h[1] + .08, h[2], h[3]))]

    def cant(k):
        for v0, v1, c in ((y, y + .10, NAVY), (y + .10, y + .85, TEAL)): k.q("PAINT", 0, k.L, v0, v1, 0, c); k.q("PAINT", 0, k.L, v0, v1, -.08, c, True)
        h = (.05, k.L - .05, y + .85, y + 2.60); frame(k, h, .07, .01, NAVY); glass(k.r(.12, k.L - .12, y + .92, y + 2.53, -.02), k.n); k.q("PAINT", 0, .05, y + .85, y + 2.6, .0, TRIMW); k.q("PAINT", k.L - .05, k.L, y + .85, y + 2.6, .0, TRIMW)
    splay(w, J_IN, J_BACK, J_D, y, y + 2.60, cant, cant); a, b = J_BACK; w.b("PAINT", a, b, y + 2.10, y + 2.60, -J_D - .08, -J_D, NAVY, bottom=True)
    for u0, u1 in ((a, a + .04), (b - .04, b)): w.b("PAINT", u0, u1, y, y + 2.10, -J_D - .08, -J_D, NAVY, top=False)
    hx, hz = w.xz(b - .05, -J_D - .06); leaf = Wall((hx, hz), (hx, hz + .84)); [leaf.q("PAINT", *q, d, TEAL, bk) for d, bk in ((0, False), (0, True)) for q in ((0, .13, y + .02, y + 2.06), (.71, .84, y + .02, y + 2.06), (.13, .71, y + .02, y + .42), (.13, .71, y + 1.92, y + 2.06))]      # door standing open
    glass(leaf.r(.13, .71, y + .42, y + 1.92, 0), leaf.n); solid(leaf, 0, .84, y, y + 2.06, -.03, .03, "PROP")
    x0, z0 = w.xz((J_IN[0] + J_IN[1]) / 2, -.45); tube("PAINT", (x0, y + 2.46, z0), (x0, y + 2.60, z0), .09, .14, 6, sw="warm")
    # leaning fascia with the banner
    d_ = lambda v: .46 - .38 * (v - y - 2.42) / 1.25; P = lambda u, v, k=0.0: w.p(u, v, d_(v) + k); v0, v1 = y + 2.42, y + 3.67; T("PANEL", [P(0, v0), P(L, v0), P(L, v1), P(0, v1)], TEAL, w.n); T("PAINT", [w.p(0, v0, .46), w.p(L, v0, .46), w.p(L, v0, 0), w.p(0, v0, 0)], OFFW, -UP)
    S("LAURETTA", [P(.06, y + 3.19, .02), P(L - .06, y + 3.19, .02), P(L - .06, v1 - .05, .02), P(.06, v1 - .05, .02)])
    for a_, b_, lo, hi in ((0, L, v1 - .06, v1), (0, L, y + 3.14, y + 3.20), (0, .06, y + 3.14, v1), (L - .06, L, y + 3.14, v1)): T("PAINT", [P(a_, lo, .035), P(b_, lo, .035), P(b_, hi, .035), P(a_, hi, .035)], NAVY, w.n)
    for u, o in ((0, -w.u), (L, w.u)): T("PANEL", [w.p(u, v0, 0), P(u, v0), P(u, v1), w.p(u, v1, 0)], OFFW, o)
    T("METAL", [P(0, v1, .05), P(L, v1, .05), w.p(L, v1, -.2), w.p(0, v1, -.2)], BLACKM, UP)
    n, D, va, vb, vc = 21, 1.72, y + 3.13, y + 2.42, y + 2.16; x = lambda k: -.02 + (L + .04) * k / n       # striped awning: slope, valance, closed ends, white frame
    for k in range(n):
        c = AWN_W if k % 2 == 0 else AWN_G; q = [w.p(x(k), vb, D), w.p(x(k + 1), vb, D), P(x(k + 1), va), P(x(k), va)]; T("CANVAS", q, c, UP, w.u); T("CANVAS", [p - UP * .012 for p in q], mul(c, .55), -UP, w.u); w.q("CANVAS", x(k), x(k + 1), vc, vb, D, c); w.q("CANVAS", x(k), x(k + 1), vc, vb, D - .012, mul(c, .6), True)
    for u, o in ((x(0), -w.u), (x(n), w.u)):
        for k in range(4): a0, a1 = k / 4, (k + 1) / 4; e = P(u, va); f_ = w.p(u, vb, D); g0, g1 = e + (f_ - e) * a0, e + (f_ - e) * a1; b0, b1 = V(g0[0], vc + (v0 - vc) * (1 - a0), g0[2]), V(g1[0], vc + (v0 - vc) * (1 - a1), g1[2]); c = AWN_G if k % 2 else AWN_W; T("CANVAS", [b0, b1, g1, g0], c, o); T("CANVAS", [b0, b1, g1, g0], mul(c, .6), -o)
    for u in (.05, L / 3, 2 * L / 3, L - .05): tube("PAINT", w.p(u, v0 + .02, .46), w.p(u, vb - .03, D - .04), .02, .02, 4, TRIMW)
    w.b("METAL", 2.15, 4.35, y + 2.34, y + 2.52, .78, 1.08, ALU, bottom=True); S("PIEBAKERY", w.r(A[0] + .30, A[1] - .28, head - .36, head - .12, -.06)); S("OPEN", w.r(A[0] + .12, A[0] + .36, y + 1.38, y + 2.06, -.06))
    # side walls and roofs
    e = Wall((XE02, ZS02), (XE02, ZF02)); tp = y + 3.52; T("CMU", e.r(0, e.L, y + 1.01, tp - .25), TRIMW, e.n); e.q("PAINT", 0, e.L, y + .93, y + 1.01, 0, NAVY); e.q("CMU", 0, e.L, y, y + .93, 0, TEAL); e.q("CMU", e.L - 7.5, e.L, tp - .25, tp, 0, TRIMW)
    e.b("METAL", e.L - 1.35, e.L - .95, y + 1.2, y + 1.85, 0, .18, TEAL, bottom=True); tube("METAL", e.p(e.L - .7, y, .07), e.p(e.L - .7, y + 4.6, .07), .035, .035, 5, GALV); tube("METAL", e.p(e.L - 1.1, y + 1.85, .07), e.p(e.L - 1.1, tp, .07), .025, .025, 4, TEAL); festoon(e.p(e.L - .7, y + 3.0, .12), e.p(e.L - 9, y + 2.7, .12), .25, 7)
    s = Wall((XM02, ZS02), (XE02, ZS02)); s.skin("CMU", 0, s.L, y, y + 3.27, [(2.4, 3.4, y, y + 2.1)], 0, TRIMW); door(s, 2.4, 3.4, y, y + 2.1, -.02, TEAL, False)
    OBJ = "DivLauretta_Roof"; flat("MEMBRANE", XM02, XE02, ZF02, 667.2, y + 3.18, srgb(206, 208, 210)); T("CORR", [(XM02, y + 3.30, ZS02), (XE02, y + 3.24, ZS02), (XE02, y + 3.24, 667.2), (XM02, y + 3.30, 667.2)], WHITE, UP, (0, 0, 1))
    k = Wall((XE02, 667.2), (XM02, 667.2)); k.b("PANEL", 0, k.L, y + 3.15, tp, -.1, .1, OFFW); k.q("PANEL", 0, k.L, y + 3.15, tp, -.1, OFFW, True); k = Wall((XE02, ZF02), (XE02, 667.2)); k.b("PANEL", 0, k.L, y + 3.15, tp, 0, .18, OFFW); w.q("PANEL", 0, L, y + 3.1, v1, -.2, OFFW, True)
    rooftop(-547.9, y + 3.16, 664.0, 1.0, .85, 1.0); rooftop(-547.8, y + 3.26, 674.6, .7, .5, .7); tube("METAL", (-549.4, y + 3.2, 669.5), (-549.4, y + 3.9, 669.5), .09, .09, 5, GALV, cap=True); rooftop(-549.5, y + 3.26, 677.9, .6, .4, .6, OFFW, False)
    pie_shop()


def pie_shop():
    """Front room: pies in the window, glass pie counter, cake tower, citrus wallpaper, joists, schoolhouse lamps."""
    global OBJ
    OBJ = "DivLauretta_Interior"; y = F02; xe, xw, zn, zs = XE02 - .12, XM02 + .12, ZF02 + .10, ROOM_S; c = y + 2.92; MINT = srgb(168, 198, 176)
    flat("IFLOOR", xw, xe, zn, zs, y + .003); flat("IWALL", xw, xe, zn, zs, c, TRIMW, False)
    for i in range(6): z = zn + .8 + i * 1.12; box("IWOOD", ((xw + xe) / 2, c - .09, z), (xe - xw, .18, .07), TRIMW, skip="twe")
    S_, E_, W_ = Wall((xe, zs), (xw, zs)), Wall((xe, zn), (xe, zs)), Wall((xw, zs), (xw, zn)); q = lambda w, nm, *a, **k: w.q(nm, *a, **k)
    q(S_, "IWALL", 0, S_.L, y, c, 0, MINT); q(W_, "IWALL", 0, W_.L, y, c, 0, MINT); q(E_, "WALLP", 0, E_.L, y + 1.0, c); q(E_, "IWALL", 0, E_.L, y, y + 1.0, 0, TRIMW); S("BACKBAR", S_.r(.05, 3.85, y + .55, y + 2.80, .02)); S_.q("IWOOD", .05, 3.85, y, y + .55, .02, srgb(112, 70, 46)); S("PIE", S_.r(2.45, 3.45, y + 2.28, y + 2.70, .06)); S("MENU", S_.r(4.1, 5.5, y + 1.55, y + 2.45, .02))
    W_.q("IWOOD", 0, W_.L, y + .95, y + 1.0, .02, srgb(150, 90, 54)); S("MENU", E_.r(3.0, 4.5, y + 1.45, y + 2.35, .03)); E_.b("IWOOD", 1.6, 6.8, y + 1.32, y + 1.37, 0, .26, srgb(150, 78, 48), bottom=True)
    # window display: three shelves of pies behind the glass
    x0, x1, z0, z1 = xe - .25, -546.10, 660.00, 660.62
    for h in (.56, .96, 1.34): box("PAINT", ((x0 + x1) / 2, y + h - .015, (z0 + z1) / 2), (x0 - x1, .03, z1 - z0), TRIMW, skip="")
    for x in (x0, x1): box("PAINT", (x, y + .67, z0 + .02), (.03, 1.34, .03), TRIMW, skip="bt"); box("PAINT", (x, y + .67, z1 - .02), (.03, 1.34, .03), TRIMW, skip="bt")
    for r, h in enumerate((.56, .96, 1.34)):
        for i in range(4): x = x1 + .22 + (x0 - x1 - .44) * i / 3; pie(x, y + h, 660.30, .16, (i * 3 + r) % 4, .05 if r == 2 else 0); S("HOURS", [(x + .05, y + h + .02, z0 + .03), (x - .05, y + h + .02, z0 + .03), (x - .05, y + h + .09, z0 + .05), (x + .05, y + h + .09, z0 + .05)], sub=(.15, .12, .80, .50))
    mark("PROP", ((x0 + x1) / 2, y + .68, (z0 + z1) / 2), None, (x0 - x1, 1.36, z1 - z0))
    # revolving cake tower
    x, z = -545.72, 661.28; box("METAL", (x, y + .95, z), (.62, 1.90, .62), ALU)
    for yaw in range(4): R = rot_y(yaw * math.pi / 2); S("CAKE", [V(x, y, z) + R @ V(a, v, .315) for a, v in ((-.28, .22), (.28, .22), (.28, 1.82), (-.28, 1.82))])
    mark("PROP", (x, y + .95, z), None, (.62, 1.9, .62))
    # the long glass counter
    a, b, cx, hw = 662.05, 666.00, -545.50, .33; WD = srgb(128, 74, 46); box("IWOOD", (cx, y + .20, (a + b) / 2), (2 * hw, .40, b - a), WD); flat("CANVAS", cx - hw, cx + hw, a, b, y + .405, srgb(238, 176, 168)); box("IWOOD", (cx, y + 1.10, (a + b) / 2), (2 * hw + .06, .05, b - a + .06), WD, skip="")
    for z in (a + .03, (a + b) / 2, b - .03): [box("IWOOD", (x, y + .74, z), (.05, .68, .05), WD, skip="bt") for x in (cx - hw + .025, cx + hw - .025)]
    glass([(cx - hw, y + .4, a), (cx - hw, y + .4, b), (cx - hw, y + 1.08, b), (cx - hw, y + 1.08, a)], (-1, 0, 0)); glass([(cx - hw, y + .4, a), (cx + hw, y + .4, a), (cx + hw, y + 1.08, a), (cx - hw, y + 1.08, a)], (0, 0, -1)); glass([(cx - hw, y + .74, a), (cx + hw, y + .74, a), (cx + hw, y + .74, b), (cx - hw, y + .74, b)], (0, 1, 0))
    for r, h in enumerate((.41, .75)): [pie(cx - .05, y + h, a + .32 + i * .56, .15, (i + r) % 4) for i in range(7)]
    S("PIECASE", [(cx - .05, y + 1.13, a + .1), (cx - .05, y + 1.13, a + 1.7), (cx - .05, y + 1.60, a + 1.7), (cx - .05, y + 1.60, a + .1)]); E("warm", [(cx - .2, y + 1.07, a + .1), (cx + .2, y + 1.07, a + .1), (cx + .2, y + 1.07, b - .1), (cx - .2, y + 1.07, b - .1)], -UP); mark("PROP", (cx, y + .56, (a + b) / 2), None, (2 * hw, 1.12, b - a))
    # window bar, cafe tables, lamps
    box("IWOOD", (-549.20, y + .92, 660.12), (1.80, .05, .42), WD, skip=""); mark("PROP", (-549.20, y + .47, 660.12), None, (1.80, .94, .42))
    for x in (-548.6, -549.2, -549.8): tube("IWOOD", (x, y + .62, 660.62), (x, y + .66, 660.62), .16, .16, 7, WD, cap=True); tube("METAL", (x, y, 660.62), (x, y + .62, 660.62), .10, .03, 4, BLACKM)
    for z in (663.1, 665.2): bistro(-549.35, z, y, math.pi / 2)
    for x, z in ((-548.75, 660.75), (-549.65, 660.75), (-547.4, 663.2), (-547.4, 665.4)):
        tube("METAL", (x, y + 2.42, z), (x, c, z), .012, .012, 3, BLACKM); [tube("PAINT", (x, v0, z), (x, v1, z), r0, r1, 8, sw="warm", cap0=True) for v0, v1, r0, r1 in ((y + 2.12, y + 2.20, .05, .10), (y + 2.20, y + 2.28, .14, .16), (y + 2.28, y + 2.42, .21, .06))]
    for i in range(7): x = -544.65 - i * .22; tube("PAINT", (x, y + 2.14, ZF02 + .02), (x, y + 2.22, ZF02 + .02), 0.012, .028, 4, sw="amber")      # string of warm bulbs inside the window
    OBJ = "DivLauretta_Building"


# ------------------------------------------------------------------------------------------------ pavement furniture and colliders
def street():
    """Tables, planters and racks as photographed, set so that a clear walking line is left along the whole frontage."""
    global OBJ
    OBJ = "DivLauretta_Site"; g = walk
    for x in (-544.95, -549.25): picnic(x, 657.62, g(x, 657.62), 0, TRIMW, True)
    for x, a in ((-551.5, .3), (-557.1, -.2)): bistro(x, 658.35, g(x, 658.35), a)
    for x in (-546.15, -548.25): pot(x, g(x, 659.12), 659.12, .27, .42, TERRA, "bush", SHRUB)
    for x, pl in ((-544.3, "spikes"), (-550.35, "spikes")): planter(x, g(x, 659.1), 659.05, .42, .42, .60, CONCC, FERN, pl)
    x = -545.35; y = g(x, 659.3)                         # chalkboards leaning under the pie window
    q = [(x + .80, y, 659.30), (x - .44, y, 659.30), (x - .44, y + .66, 659.60), (x + .80, y + .66, 659.60)]; S("CHALK", q); T("WOOD", [V(*p) + V(0, -.01, .03) for p in q], BLACKM, (0, 0, 1)); mark("PROP", (x + .18, y + .33, 659.45), None, (1.24, .66, .30))
    # steps at the two shop doors
    for w, a, b, d in ((MF, 2.20, 5.45, .42), (JF, 2.45, 4.00, .30)): y0 = g(*w.xz((a + b) / 2, d)) - .3; h = F02 - .11 if w is MF else F02 - .07; w.b("CONC", a, b, y0, h, 0, d, CONCC); solid(w, a, b, h - .3, h, 0, d, "FLOOR")
    for x, z in ((-607.2, 657.15), (-613.0, 657.15), (-620.3, 657.15), (-626.4, 657.15)): planter(x, g(x, z), z, .62, .62, .58, srgb(104, 112, 120))
    for x, z in ((-653.5, 657.85), (-664.9, 657.85), (-672.9, 657.85), (-688.0, 657.85)): planter(x, g(x, z), z, .62, .50, .55, srgb(74, 76, 80), FERN)
    for x in (-603.2, -609.4, -617.0, -657.0, -670.0): staple(x, 655.15, g(x, 655.15))
    tube("PAINT", (-604.3, g(-604.3, 658.6) - .3, 658.9), (-604.3, g(-604.3, 658.6) + 1.1, 658.9), .085, .085, 7, YELLOW, cap=True); mark("POLE", (-604.3, g(-604.3, 658.9), 658.9), None, (.2, 1.1, .2))


def carve_front(w, L, back, v0, v1, gaps=(), kind="BOX"):
    """Wall boxes along a front, leaving recesses (a, b, depth) open to the street."""
    u = 0.0
    for a, b, d in sorted(gaps) + [(L, L, 0)]:
        if a > u + .02: solid(w, u, a, v0, v1, -back, 0, kind)
        if b > a and d < back - .02: solid(w, a, b, v0, v1, -back, -d, kind)
        u = b


def slab(x0, x1, z0, z1, y, t=.30):
    mark("FLOOR", ((x0 + x1) / 2, y - t / 2, (z0 + z1) / 2), None, (abs(x1 - x0), t, abs(z1 - z0)))


def block(x0, x1, z0, z1, y0, y1):
    mark("BOX", ((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2), None, (abs(x1 - x0), y1 - y0, abs(z1 - z0)))


def colliders():
    b = Y_SKIRT + .5                                    # the court, its passage and the four wings of 3330
    cn, cs, cw_, ce = COURT[0][1], COURT[2][1], COURT[0][0], COURT[1][0]; dn = cn - E30N[1]; w = W30_N; carve_front(w, w.L, dn, b, PASS[3], [(p, q, 1.5) for p, q in ENTRY30] + [(PASS[0], PASS[1], 99)]); solid(w, 0, w.L, PASS[3], TOP30, -dn, 0)
    block(W30N[0], E30N[0], cs, E30S[1], b, TOP30); block(W30N[0], cw_, cn, cs, b, TOP30); block(ce, E30N[0], cn, cs, b, TOP30)
    slab(cw_, ce, cn, cs, F30 + .01); xa, xb = w.xz(PASS[0])[0], w.xz(PASS[1])[0]; slab(xa, xb, E30N[1] - .02, cn + .02, F30 + .01)
    for p, q in ENTRY30: slab(w.xz(p)[0], w.xz(q)[0], E30N[1] - .02, E30N[1] + 1.52, F30 + .004)
    w = W60_N; z1 = L60[1]; c = L60[0] - .85; zb = W60_W.xz(11.75)[1]; x4 = W60_W.xz(4.3, -4.6)[0]; u4 = E60N[0] - x4                                                                  # 3360: shops, drive, and everything above them
    solid(w, 0, VOID[0], b, CLAD60, -(zb - E60N[1]), 0); solid(w, VOID[0], VOID[1], b, c, -(zb - E60N[1]), -4.2); solid(w, VOID[1], u4, b, CLAD60, -(zb - E60N[1]), -.30); p0, p1 = w.xz(u4, -.34), W60_W.xz(4.3, -2.3); k = Wall(w.xz(24.60, -.34), p1); solid(k, 0, k.L, F60 - .5, CLAD60, -.35, 0); block(x4, W60_W.xz(4.3, -2.3)[0], E60N[1] + .40, E60N[1] + 2.0, F60 - .5, CLAD60)
    block(W60S[0], E60S[0], zb, W60S[1], b, L60[2]); solid(w, 0, w.L, CLAD60, z1, -(zb - E60N[1]), 0); dz = zb - E60N[1]; solid(w, 0, SLOT[0], z1, TOP60, -dz, 0); solid(w, SLOT[1], w.L, z1, TOP60, -dz, 0); solid(w, SLOT[0], SLOT[1], z1, TOP60, -dz, -(SL_ES[1] - SL_E[1])); block(X_SET, E60S[0], zb, Z_SET, L60[2], TOP60)
    slab(w.xz(VOID[0])[0], w.xz(VOID[1])[0], E60N[1] - .02, E60N[1] + 4.22, F60 + .005); slab(W60N[0] - .2, x4, E60N[1] + .1, zb, F60 + .005)
    z0 = E84N[1] - FR; block(W84N[0] + .22, E84N[0] - .22, z0, W84S[1] - .22, b, Y84S); block(R84.xz(8.75)[0], R84.xz(11.35)[0], R84.xz(0, -.55)[1], z0, b, Y84N); block(W84N[0], E84N[0], E84N[1], W84S[1], Y84S - .30, Y84N + .02); slab(W84N[0], E84N[0], E84N[1] - .1, z0, F84 + .006)      # 3384
    w = MF; carve_front(w, w.L, ZM02 - ZF02, b, Y_TOP02 - .6, [(*M_IN, M_D)]); slab(w.xz(M_IN[0])[0], w.xz(M_IN[1])[0], ZF02 - .02, ZF02 + M_D + .02, F02 + .004); block(-557.3, XM02, ZM02, ZS02, b, F02 + 3.3)      # corner shop and its back room
    w = JF; t = .14; top = F02 + 3.6; solid(w, 0, J_IN[0], b, top, -t, 0); solid(w, J_IN[1], w.L, b, top, -t, 0); solid(w, J_IN[0], J_IN[1], F02 + 2.6, top, -1.1, .4)                                         # pie shop: a room you can walk into
    for p0, p1 in ((w.xz(J_IN[0]), w.xz(J_BACK[0], -J_D)), (w.xz(J_BACK[1], -J_D), w.xz(J_IN[1]))): k = Wall(p0, p1); solid(k, 0, k.L, F02, F02 + 2.6, -.08, 0)
    block(XE02 - .12, XE02, ZF02, ROOM_S, b, top); block(XM02, XM02 + .12, ZF02, ROOM_S, b, top); block(XM02, XE02, ROOM_S, ZS02, b, F02 + 3.3); block(XM02, XE02, ZF02, ROOM_S, F02 + 2.95, F02 + 3.2); slab(XM02, XE02, ZF02 - .02, ROOM_S, F02 + .003)


def build():
    build_3330(); build_3360(); build_3384(); build_3402(); street(); colliders(); return check_geometry()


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


class CFF(Font):
    """PostScript-flavoured OpenType: a Type 2 charstring interpreter, just enough for the sign painter's script."""
    def __init__(s, names, idx=0):
        super().__init__(names, idx); o = s.t["CFF "]; s.o = o; p = o + s.b[o + 2]; _, p = s.index(p); top, p = s.index(p); _, p = s.index(p); s.gs, p = s.index(p); d = s.dict(*top[0])
        if (12, 30) in d: raise ValueError("CID-keyed font")
        s.cs, _ = s.index(o + int(d[17][0])); n, q = (int(v) for v in d[18]); pr = s.dict(o + q, o + q + n); s.ls = s.index(o + q + int(pr[19][0]))[0] if 19 in pr else []

    def index(s, p):
        n = s.u("H", p)
        if n == 0: return [], p + 2
        z = s.b[p + 2]; a = [int.from_bytes(s.b[p + 3 + z * i:p + 3 + z * (i + 1)], "big") for i in range(n + 1)]; q = p + 2 + z * (n + 1); return [(q + i, q + j) for i, j in zip(a, a[1:])], q + a[-1]

    def dict(s, p, e):
        d, st = {}, []
        while p < e:
            v = s.b[p]; p += 1
            if v == 12: d[(12, s.b[p])] = st; st = []; p += 1
            elif v < 22: d[v] = st; st = []
            elif v == 28: st.append(s.u("h", p)); p += 2
            elif v == 29: st.append(s.u("i", p)); p += 4
            elif v == 30:
                t = ""
                while "f" not in t: t += f"{s.b[p]:02x}"; p += 1
                st.append(float(t.split("f")[0].replace("a", ".").replace("c", "e-").replace("b", "e").replace("e", "-", 1) if t[0] == "e" else t.split("f")[0].replace("a", ".").replace("c", "e-").replace("b", "e")))
            elif v < 247: st.append(v - 139)
            elif v < 251: st.append((v - 247) * 256 + s.b[p] + 108); p += 1
            else: st.append(-(v - 251) * 256 - s.b[p] - 108); p += 1
        return d

    def contours(s, g):
        out, st, c, pos, hints = [], [], [], np.zeros(2), 0; bias = lambda L: 107 if len(L) < 1240 else 1131 if len(L) < 33900 else 32768

        def move(dx, dy):
            nonlocal c, pos
            if len(c) > 2: out.append(np.array(c))
            pos = pos + (dx, dy); c = [pos]

        def line(dx, dy):
            nonlocal pos
            pos = pos + (dx, dy); c.append(pos)

        def curve(*v):
            nonlocal pos
            a = pos; b = a + v[:2]; d = b + v[2:4]; e = d + v[4:6]; c.extend(a * (1 - t) ** 3 + 3 * b * t * (1 - t) ** 2 + 3 * d * t * t * (1 - t) + e * t ** 3 for t in np.linspace(0, 1, 9)[1:]); pos = e

        def alternate(horizontal):
            v = st[:]
            while len(v) >= 4:
                last = v[4] if len(v) == 5 else 0
                if horizontal: curve(v[0], 0, v[1], v[2], last, v[3])
                else: curve(0, v[0], v[1], v[2], v[3], last)
                v = v[4:]; horizontal = not horizontal

        def run(p, e):
            nonlocal st, hints
            while p < e:
                v = s.b[p]; p += 1
                if v >= 32 or v == 28:
                    if v == 28: st.append(s.u("h", p)); p += 2
                    elif v < 247: st.append(v - 139)
                    elif v < 251: st.append((v - 247) * 256 + s.b[p] + 108); p += 1
                    elif v < 255: st.append(-(v - 251) * 256 - s.b[p] - 108); p += 1
                    else: st.append(s.u("i", p) / 65536); p += 4
                    continue
                if v in (10, 29):
                    L = s.ls if v == 10 else s.gs
                    if run(*L[int(st.pop()) + bias(L)]): return True
                    continue
                if v == 11: return False
                if v == 14: return True
                if v in (1, 3, 18, 23): hints += len(st) // 2
                elif v in (19, 20): hints += len(st) // 2; p += (hints + 7) // 8
                elif v == 21: move(*st[-2:])
                elif v == 22: move(st[-1], 0)
                elif v == 4: move(0, st[-1])
                elif v == 5: [line(*st[i:i + 2]) for i in range(0, len(st) - 1, 2)]
                elif v in (6, 7): [line(a, 0) if (i % 2 == 0) == (v == 6) else line(0, a) for i, a in enumerate(st)]
                elif v == 8: [curve(*st[i:i + 6]) for i in range(0, len(st) - 5, 6)]
                elif v == 24: [curve(*st[i:i + 6]) for i in range(0, len(st) - 7, 6)]; line(*st[-2:])
                elif v == 25: [line(*st[i:i + 2]) for i in range(0, len(st) - 7, 2)]; curve(*st[-6:])
                elif v in (26, 27):
                    odd = st.pop(0) if len(st) % 4 else 0
                    for i in range(0, len(st) - 3, 4):
                        a, b, d, f = st[i:i + 4]; curve(*((odd, a, b, d, 0, f) if v == 26 else (a, odd, b, d, f, 0))); odd = 0
                elif v in (30, 31): alternate(v == 31)
                elif v == 12:
                    f = s.b[p]; p += 1
                    if f == 35: curve(*st[:6]); curve(*st[6:12])
                    elif f == 34: a, b, d, e1, f1, g1, h1 = st; curve(a, 0, b, d, e1, 0); curve(f1, 0, g1, -d, h1, 0)
                    elif f == 36: a, b, d, e1, f1, g1, h1, i1, j1 = st; curve(a, b, d, e1, f1, 0); curve(g1, 0, h1, i1, j1, -(b + e1 + i1))
                    elif f == 37: dx, dy = sum(st[0:10:2]), sum(st[1:10:2]); curve(*st[:6]); curve(*st[6:10], *((st[10], -dy) if abs(dx) > abs(dy) else (-dx, st[10])))
                st = []
            return False
        run(*s.cs[g])
        if len(c) > 2: out.append(np.array(c))
        return out

    def outline(s, text, track=0.0):
        pen, out = 0.0, []
        for ch in text: g = s.map.get(ord(ch), 0); out += [c / s.em + (pen, 0) for c in s.contours(g)]; pen += s.adv(g) / s.em + track
        return out


FONTS = {"serif": ["Georgia Bold.ttf", "DejaVuSerif-Bold.ttf", "georgiab.ttf"], "sans": ["Arial Bold.ttf", "DejaVuSans-Bold.ttf", "arialbd.ttf"], "narrow": ["Arial Narrow Bold.ttf", "Arial Bold.ttf", "DejaVuSans-Bold.ttf", "arialbd.ttf"],
         "round": ["Arial Rounded Bold.ttf", "Arial Bold.ttf", "DejaVuSans-Bold.ttf", "arialbd.ttf"], "hand": ["Chalkduster.ttf", "Bradley Hand Bold.ttf", "DejaVuSans-Bold.ttf", "arialbi.ttf"], "stencil": ["Impact.ttf", "DejaVuSans-Bold.ttf", "impact.ttf"],
         "brush": ["Brush Script.ttf", "Arial Bold Italic.ttf", "DejaVuSerif-Bold.ttf", "arialbi.ttf"], "script": ["SignPainter.ttc"]}


def font(k):
    """script is the sign-painter's hand of the Lauretta Jean's banner; brush lettering stands in where macOS fonts are missing."""
    if isinstance(FONTS[k], list):
        if k == "script":
            try: FONTS[k] = CFF(FONTS[k])
            except (FileNotFoundError, KeyError, ValueError): FONTS[k] = font("brush")
        else: FONTS[k] = Font(FONTS[k])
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


def ramp(t, *cols):
    """Blend through sRGB byte colours with t in 0..1."""
    C = np.array(cols, float) / 255; t = np.clip(t, 0, 1) * (len(C) - 1); i = np.minimum(t.astype(int), len(C) - 2); f = (t - i)[..., None]; return C[i] * (1 - f) + C[i + 1] * f


def brickwork(h, rows, cols, tones, mortar, fine, mid, seed, joint=1.7):
    g = np.random.default_rng(seed); y, x = np.mgrid[0:h, 0:N] + .5; r = np.minimum((y / h * rows).astype(int), rows - 1); xs = (x / N * cols + (r % 2) * .5) % cols; c = xs.astype(int); e = np.minimum(np.minimum(xs - c, 1 - xs + c) * N / cols, np.minimum(y / h * rows - r, 1 - y / h * rows + r) * h / rows) - joint
    j = np.clip(1 - e, 0, 1); a = ramp(.08 + .8 * g.random((rows, cols))[r, c] + .4 * (mid - .5), *tones) * (.82 + .32 * fine)[..., None]; return a * (1 - j[..., None]) + np.array(mortar) * (.85 + .3 * fine)[..., None] * j[..., None], np.clip(e / 3, 0, 1) * .8 + .2 * fine, .84 + .1 * j


def planks(h, n, gr, gap=2.2):
    y = (np.arange(h) + .5)[:, None] / h * n; f = y % 1; e = np.minimum(f, 1 - f) * h / n; j = np.broadcast_to(np.clip(gap - e, 0, 1), gr.shape); t = np.random.default_rng(n).uniform(.86, 1.06, n)[np.minimum(y.astype(int), n - 1)]; return (.66 + .46 * gr) * t * (1 - .55 * j), .5 * gr - .7 * j


# ------------------------------------------------------------------------------------------------ whole-sheet claddings
def tex_cedar():
    """Vertical tongue-and-groove cedar, 100 mm boards, silvering to tan, with butt joints, grain and knots."""
    g = np.random.default_rng(3330); K = 48; w = N / K; y, x = np.mgrid[0:N, 0:N] + .5; c = np.minimum((x / w).astype(int), K - 1); cut = g.integers(0, N, (K, 2)); yy = np.zeros((N, N), int)
    for k in range(K): lo, hi = sorted(cut[k]); m = slice(int(k * w), int((k + 1) * w) + 1); yy[:, m] = ((y[:, m] > lo) & (y[:, m] <= hi)).astype(int)
    M = 4.8; grain = noise(N, N, M * .5, M * 14, 1.0, .5, seed=1); fine = noise(N, N, M * .8, M * 22, .5, 20, seed=2); mid = noise(N, N, M, M, 1.2, .2, 3, seed=3); tone = g.random((K, 2))[c, yy]
    a = ramp(np.clip(.12 + .62 * tone + .5 * (grain - .5) + .5 * (mid - .5), 0, 1), (150, 122, 92), (184, 156, 122), (206, 180, 146), (222, 198, 166)) * (.90 + .20 * fine)[..., None]; f = x % w; e = np.minimum(f, w - f); j = np.clip(3.0 - e, 0, 1)
    for k in range(K): [j.__setitem__((slice(int(q), int(q) + 2), slice(int(k * w), int((k + 1) * w))), .6) for q in cut[k]]
    for _ in range(330):
        k, q, r = int(g.integers(K)), g.uniform(20, N - 20), g.uniform(2.2, 5.5); cx = (k + g.uniform(.25, .75)) * w; s = (slice(int(q - 20), int(q + 20)), slice(max(0, int(cx - 12)), int(cx + 12))); d = np.hypot(x[s] - cx, (y[s] - q) * .62); m = np.clip(1.4 - d / r, 0, 1)[..., None] * .62; a[s] = a[s] * (1 - m) + np.array([.36, .22, .12]) * m
    a *= (1 - .68 * j)[..., None]; return a, .35 * grain + .15 * fine + .5 * np.clip(e / 5, 0, 1) - .2 * j, np.clip(.74 + .14 * (1 - grain), 0, 1), np.zeros((N, N))


def tex_shingle():
    """Stained dark shingles, 200 mm to the weather, random widths, combed grain and a deep shadow under every butt."""
    g = np.random.default_rng(3360); R = 20; h = N / R; y, x = np.mgrid[0:N, 0:N] + .5; r = np.minimum((y / h).astype(int), R - 1); idx, ex = np.zeros((N, N), int), np.zeros((N, N)); n = 0
    for q in range(R):
        e = [0.0]
        while N - e[-1] > 150: e.append(e[-1] + g.uniform(74, 168))
        e = np.array(e[:-1] + [float(N)]) if N - e[-1] < 60 else np.array(e + [float(N)]); s = slice(round(q * h), round((q + 1) * h)); X = (x[0] + g.integers(0, N)) % N; k = np.searchsorted(e, X) - 1; idx[s] = n + k; ex[s] = np.minimum(X - e[k], e[k + 1] - X); n += len(e)
    M = 4.0; comb = noise(N, N, M * .35, M * 9, .7, 3, seed=4); mid = noise(N, N, M, M, 1.2, .2, 4, seed=5); t = g.random(n)[idx]; low = y - r * h; a = ramp(np.clip(.1 + .7 * t + .4 * (mid - .5), 0, 1), (58, 54, 54), (74, 68, 67), (88, 81, 78)) * (.80 + .42 * comb)[..., None]
    gap = np.clip(1.8 - ex, 0, 1); butt = np.clip(1 - (h - low) / 3.0, 0, 1); shade = np.clip(1 - low / 9, 0, 1); a *= ((1 - .6 * gap) * (1 - .75 * butt) * (1 - .38 * shade))[..., None]
    return a, .75 * low / h + .12 * t + .16 * comb - .4 * gap - .5 * butt, np.clip(.80 + .12 * (1 - comb), 0, 1), np.zeros((N, N))


# ------------------------------------------------------------------------------------------------ trim, roof and ground bands
def trim_band(k, h, hm, wm):
    """albedo, height, roughness, metal for one trim band. Most are near white: the vertex colour paints them."""
    n = lambda b=1.0, lo=0, hi=1e9, s=0: noise(h, N, hm, wm, b, lo, hi, 100 + 17 * s + len(k) * 7 + ord(k[0])); fine, mid = n(.3, 20, s=1), n(1.2, .4, s=2); one = np.ones((h, N)); G = lambda a: np.dstack([a] * 3); y, x = np.mgrid[0:h, 0:N] + .5
    runs = np.clip((noise(h, N, hm * 6, wm, 1.1, .5, 8, 9) - .58) * 4, 0, 1)
    if k == "STUCCO": a = (.88 + .12 * mid + .14 * (fine - .5)) * (1 - .14 * runs); return G(a), .8 * fine + .3 * mid, .93 * one, 0
    if k == "PANEL":                                    # fibre-cement sheets 1.22 m wide, 1.525 m tall, open joints
        px, py = N / 10, h / 2; e = np.minimum(np.minimum(x % px, px - x % px), np.minimum(y % py, py - y % py)); j = np.clip(2.0 - e, 0, 1); a = (.93 + .06 * mid + .05 * (fine - .5)) * (1 - .10 * runs) * (1 - .55 * j); return G(a), .5 + .15 * fine - .5 * j, .62 + .12 * mid, 0
    if k == "CMU": a, z, r = brickwork(h, 8, 24, ((226, 226, 224), (238, 238, 236), (246, 246, 244)), (.80, .80, .78), fine, mid, 65, 1.5); return a * (1 - .08 * runs)[..., None], z, r, 0
    if k == "VBOARD": f = x % (N / 48); e = np.minimum(f, N / 48 - f); j = np.clip(2.2 - e, 0, 1); a = (.92 + .06 * mid + .06 * (fine - .5)) * (1 - .42 * j); return G(a), .5 - .5 * j + .15 * fine, .66 * one, 0
    if k == "SLAT":                                     # upright cedar battens over a dark, faintly lit gallery
        f = (x % (N / 48)) / (N / 48); b = np.clip((.31 - np.abs(f - .5)) * 14, 0, 1); gr = noise(h, N, hm * .4, wm * 9, 1, .5, seed=62); w = ramp(.3 + .6 * np.random.default_rng(8).random(48)[np.minimum((x / N * 48).astype(int), 47)] + .5 * (gr - .5), (160, 130, 98), (196, 166, 128), (220, 194, 158)); return w * b[..., None] + np.array([.07, .055, .045]) * (1 - b)[..., None], b * .9, .78 * one, 0
    if k == "PAINT": a = .94 + .05 * mid + .03 * (fine - .5); return G(a), .5 + .08 * fine, .46 + .12 * mid, 0
    if k == "METAL": a = .90 + .12 * mid; return G(a), .5 * one, .34 + .18 * mid, .7
    if k == "WOOD": gr = noise(h, N, hm * 12, wm * .55, 1.0, .5, seed=63); a = .70 + .46 * gr; return np.dstack([a, a * .97, a * .93]), gr, .56 + .12 * mid, 0
    if k == "SHAKE":                                    # sawn shakes, eight courses
        R = 8; g = np.random.default_rng(3402); r = np.minimum((y / h * R).astype(int), R - 1); xs = (x / N * 76 + g.random(R)[r]) % 76; c = xs.astype(int); fx, fy = (xs - c) * N / 76, (y / h * R - r) * h / R; t = g.random((R, 76))[r, c]; comb = noise(h, N, hm * .4, wm * 8, .7, 2, seed=64); low = np.clip(1 - (h / R - fy) / 2.6, 0, 1); cut = np.clip(1.6 - np.minimum(fx, N / 76 - fx), 0, 1)
        a = ramp(.1 + .7 * t + .4 * (mid - .5), (122, 86, 62), (150, 108, 78), (170, 128, 96)) * ((.80 + .4 * comb) * (1 - .6 * low) * (1 - .5 * cut))[..., None]; return a, fy / (h / R) * .8 + .2 * t - .4 * cut, .9 * one, 0
    if k == "CANVAS": wv = .5 + .5 * np.sin(x * 2.1) * np.sin(y * 2.1); a = .92 + .05 * mid + .05 * (wv - .5); return G(a), .5 * wv, .86 * one, 0
    raise KeyError(k)


def ground_band(k, h, hm, wm):
    n = lambda b=1.0, lo=0, hi=1e9, s=0: noise(h, N, hm, wm, b, lo, hi, 300 + 13 * s + ord(k[0])); fine, mid = n(.25, 30, s=1), n(1.3, .3, s=2); y, x = np.mgrid[0:h, 0:N] + .5; one = np.ones((h, N)); g = np.random.default_rng(h + len(k)); G = lambda a: np.dstack([a, a * .99, a * .97])
    if k == "MEMBRANE": d = np.clip((n(1.3, .1, 3, 3) - .55) * 3, 0, 1); lap = np.clip(1 - np.abs(y % (h / 3) - 20) / 1.4, 0, 1); a = .86 - .10 * d * (.6 + .6 * fine) - .10 * lap + .04 * (fine - .5); return G(a), .3 * fine + .4 * lap, .62 + .2 * d, 0
    if k == "CONC": px = N / 10; e = np.minimum(np.minimum(x % px, px - x % px), np.minimum(y % (h / 2), h / 2 - y % (h / 2))); j = np.clip(2.2 - e, 0, 1); a = (.72 + .12 * (mid - .5) + .18 * (fine - .5)) * (1 - .38 * j); return G(a), .4 * fine + .3 * mid - .8 * j, .92 * one, 0
    if k == "DECK": a, z = planks(h, 16, noise(h, N, hm * 12, wm * .5, 1, .5, seed=71)); return np.dstack([a * .86, a * .80, a * .72]), z, .78 * one, 0
    if k == "PAVER": a, z, r = brickwork(h, 16, 64, ((112, 106, 102), (142, 134, 126), (164, 156, 146)), (.30, .29, .27), fine, mid, 72, 1.3); return a, z, r, 0
    if k == "CORR": f = (x % (N / 60)) / (N / 60); z = .5 + .5 * np.cos(f * 2 * math.pi); a = (.80 + .16 * z) * (.94 + .1 * mid); return G(a), z, .42 * one, .5
    if k == "LEAF": b = noise(h, N, hm, wm, .55, 5, 60, 73); a = np.clip(.52 + 1.5 * (b - .5) + .3 * (fine - .5), .1, 1.05); return np.dstack([a * .86, a, a * .70]), b, .9 * one, 0
    if k == "GRAVEL": b = noise(h, N, hm, wm, .15, 9, 30, 74); a = .60 + .7 * (b - .5) + .14 * (mid - .5); return G(a), b, .95 * one, 0
    b = noise(h, N, hm, wm, .4, 8, seed=75); a = .30 + .5 * (b - .5) + .1 * mid; return np.dstack([a, a * .66, a * .44]), b, .97 * one, 0                                                                # MULCH


# ------------------------------------------------------------------------------------------------ lettering and signs
def tex_signage():
    s = Sheet(SREG); INK, GOLD = (38, 40, 62), (214, 176, 92); P = lambda q: fill((s.ht, s.w), [q])
    # the banner: swallow-tailed white ribbon on teal, navy script with a pink drop shade
    s.use("LAURETTA", (112, 176, 156), .42); s.grain(.06, 3); s.paint(P([(470, 20), (1590, 20), (1536, 80), (1590, 140), (470, 140), (524, 80)]), (246, 246, 242), .85); t = lambda dx, dy: s.text("script", "Lauretta Jean's", 590 + dx, 12 + dy, 880, 134, fit=True)
    s.paint(t(-7, 7), (240, 190, 180), .8); s.paint(t(0, 0), INK, .10)
    s.use("PIEBAKERY", (18, 17, 18), .0); s.paint(s.text("stencil", "PIE BAKERY", 36, 20, 952, 92, .06), (88, 62, 24), .2); s.paint(s.text("stencil", "PIE BAKERY", 30, 14, 952, 92, .06), GOLD, .55)
    s.use("MARKETS", (244, 196, 48), .55); s.paint(s.text("sans", "MARKET", 30, 24, 324, 80, .08), (24, 24, 26)); s.use("ADORN", (244, 244, 242), .30); [s.rect(x, y, w, h, (30, 30, 32)) for x, y, w, h in ((0, 0, 320, 8), (0, 120, 320, 8), (0, 0, 8, 128), (312, 0, 8, 128))]; s.paint(s.text("sans", "ADORN", 44, 40, 232, 48, .10), (40, 40, 44))
    s.use("CHECK", (246, 246, 244)); [s.rect(x * 16, y * 16, 16, 16, (28, 28, 32) if x % 2 and y % 2 else (130, 130, 134)) for x in range(8) for y in range(8) if x % 2 or y % 2]
    for k, t_, bg, fg in (("N3330", "3330", (196, 160, 118), (34, 32, 30)), ("N3360", "3360", (236, 238, 238), (40, 42, 46))): s.use(k, bg, .05); s.paint(s.text("sans", t_, 20, 30, 152, 68), fg)
    s.use("N3384", (232, 232, 220), .05)
    for i, c in enumerate("3384"): s.paint(s.text("sans", c, 22, 14 + 76 * i, 52, 62), (36, 36, 38))
    # old printer's mural on the 34th Avenue wall. Only part of it shows in the photograph.
    s.use("STATIONERY", (236, 198, 172)); s.grain(.14, 5); [s.rect(x, y, w, h, (196, 120, 96)) for x, y, w, h in ((14, 14, 996, 5), (14, 493, 996, 5), (14, 14, 5, 484), (1005, 14, 5, 484))]; R = (150, 42, 38); K = (62, 46, 44)
    s.paint(s.text("script", "Wedding Stationery", 44, 28, 930, 126), K)
    for i, b in enumerate(("BEFORE YOU CHANGE", "YOUR NAME...")): s.paint(s.text("narrow", b, 120, 176 + 52 * i, 480 if i == 0 else 320, 40, .04), K)
    s.paint(s.text("script", "Remember Our Name", 120, 280, 470, 74), R); s.paint(s.disc(150, 428, 112, 58), R); s.paint(s.text("narrow", "WE PRINT", 78, 404, 144, 30), (246, 226, 206)); s.paint(s.text("narrow", "INVITATIONS", 78, 440, 144, 20), (246, 226, 206))
    s.paint(s.text("script", "Anders", 290, 350, 380, 120), K); s.paint(s.text("sans", "PRINTING", 690, 412, 280, 52, .06), R)
    s.paint(s.disc(790, 232, 30, 36), (238, 206, 180)); s.paint(s.disc(890, 236, 29, 35), (242, 212, 190)); s.paint(P([(744, 352), (758, 282), (822, 282), (838, 352)]), (38, 36, 42)); s.paint(P([(776, 282), (804, 282), (790, 330)]), (248, 246, 240)); s.paint(P([(840, 352), (862, 282), (918, 282), (946, 352)]), (248, 246, 240)); s.paint(P([(758, 212), (762, 186), (818, 186), (824, 212)]), (44, 34, 32)); s.paint(P([(854, 262), (850, 200), (890, 184), (930, 200), (928, 262), (916, 214), (866, 214)]), (250, 248, 244))
    # sign-painted boards beside the market door
    for k, rows in (("BOARD0", (("Supply Room", None, K), ("OPEN", None, K), ("to the public", None, K), ("EVERY DAY", (52, 150, 140), (250, 250, 246)), ("10-8pm", (40, 38, 40), (250, 250, 246)), ("WINE", (244, 180, 50), K), ("Vermouth", (140, 200, 180), K), ("Cider", (150, 40, 44), (250, 250, 246)))),
                    ("BOARD1", (("OLIVE OIL", (206, 200, 90), K), ("Beans", (60, 160, 150), (250, 250, 246)), ("VINEGAR", (120, 50, 60), (250, 250, 246)), ("Grains", (244, 190, 60), K), ("Salt", (160, 210, 200), K), ("PASTA", (150, 40, 44), (250, 250, 246)), ("Spices", (244, 200, 90), K), ("TINNED FISH", (140, 200, 180), K), ("Rice", (50, 46, 48), (250, 250, 246))))):
        s.use(k, (248, 246, 240), .18); n = len(rows)
        for i, (t_, bg, fg) in enumerate(rows):
            y, h = 14 + i * 486 / n, 486 / n - 10
            if bg: s.rect(22, y, 148, h, bg, .3)
            s.paint(s.text("narrow" if t_.isupper() or t_[0].isdigit() else "script", t_, 32, y + h * .16, 128, h * .68), fg, .1)
    # neon
    s.use("OPEN", (10, 10, 14)); s.paint(np.clip(s.rrect(12, 12, 152, 488, 20) - s.rrect(24, 24, 128, 464, 13), 0, 1), (110, 200, 255), 1.0)
    for i, c in enumerate("OPEN"): s.paint(s.text("round", c, 44, 44 + 110 * i, 88, 88), (255, 92, 52), 1.0)
    for reg in ("OPEN",): s.M[:] = np.clip(s.M + .55 * np.dstack([blur(np.pad(s.M[..., c], 24), 7)[24:-24, 24:-24] for c in range(3)]), 0, 1)
    s.use("CHALK", (30, 32, 32), .03); s.grain(.3, 6)
    for i, t_ in enumerate(("Espresso", "Americano", "Cappuccino", "Latte", "Mocha", "Chai")): s.paint(s.text("hand", t_, 14, 16 + 38 * i, 110, 24), (232, 232, 224))
    for i in range(6): s.rect(140, 24 + 38 * i, 46, 7, (226, 210, 160))
    s.paint(s.text("hand", "ICE CREAM", 300, 16, 150, 44), (240, 196, 190)); s.paint(s.text("hand", "POT PIES", 300, 84, 150, 44), (244, 220, 150)); s.paint(s.text("hand", "Pie Slice  Whole Pie", 200, 168, 250, 34), (236, 236, 228)); s.paint(s.text("hand", "Quiche", 240, 212, 130, 34), (236, 236, 228))
    s.use("ALPEN", (58, 34, 30), .10); s.grain(.1, 7); s.paint(s.text("narrow", "ALPENRAUSCH", 52, 92, 360, 72, .05), (250, 246, 236), .95)
    # small graphics
    s.use("GREEN", (30, 34, 36)); W_ = (240, 244, 242); [s.line(128, 190, 128 + 84 * math.sin(a), 118 - 78 * math.cos(a), 6, W_, .4) for a in np.linspace(-1.5, 1.5, 7)]; s.line(128, 220, 128, 110, 9, W_, .4); [s.paint(s.disc(128 + r * math.sin(a), 118 - r * .92 * math.cos(a), 7), W_, .4) for r in (52, 86) for a in np.linspace(-1.5, 1.5, 7)]; s.paint(s.text("sans", "Green Beauty", 30, 250, 196, 34), W_, .4)
    s.use("BLADE30", (246, 246, 244), .25); s.rect(150, 0, 106, 320, (34, 126, 122), .25); s.paint(np.clip(s.disc(76, 150, 50) - s.disc(92, 140, 44), 0, 1), (206, 62, 58), .3); s.line(40, 176, 116, 128, 6, (206, 62, 58), .3); [s.rect(176, 50 + 46 * i, 54, 10, (236, 244, 242), .3) for i in range(5)]
    s.use("POSTER", (236, 224, 190), .08); s.rect(0, 0, 256, 92, (40, 92, 160), .1); s.paint(s.text("stencil", "TINNED FISH", 18, 22, 220, 50), (250, 246, 236)); s.paint(s.disc(128, 188, 88, 36), (196, 96, 62)); s.paint(P([(196, 188), (244, 152), (244, 224)]), (196, 96, 62)); s.paint(s.disc(76, 180, 6), (24, 24, 26)); s.paint(s.text("narrow", "EVERY DAY", 44, 262, 168, 34), (40, 50, 80))
    s.use("HOURS", (250, 248, 242), .12); s.paint(s.text("sans", "OPEN", 36, 22, 120, 34), (44, 44, 48)); [s.rect(34, 76 + 20 * i, 60 + 24 * (i % 3), 7, (96, 96, 100)) for i in range(5)]
    s.use("PIE", (32, 28, 28), .05); s.rect(10, 10, 428, 172, (150, 30, 32), .5); s.paint(s.text("sans", "PIE", 50, 24, 348, 144, .04), (255, 240, 214), 1.0)
    for n, i in SWATCH.items(): c = {"white": (250, 250, 246), "warm": (255, 222, 164), "amber": (255, 176, 84), "red": (226, 50, 40), "green": (60, 160, 90), "blue": (80, 120, 210), "black": (14, 14, 16), "cream": (246, 236, 208)}[n]; s.a[SW_Y:SW_Y + 64, i * 64:i * 64 + 64] = np.array(c) / 255; s.e[SW_Y:SW_Y + 64, i * 64:i * 64 + 64] = np.array(c) / 255 * {"black": 0, "cream": .5}.get(n, 1.0)
    return np.clip(s.a, .004, 1), normal_from(s.h, 1.5), np.dstack([np.ones((N, N)), s.r, np.zeros((N, N))]), np.clip(s.e, 0, 1)


# ------------------------------------------------------------------------------------------------ interiors
def interior_band(k, h, hm, wm):
    """albedo, height, roughness, self-light: the rooms carry their own lamplight, so dusk needs no extra lamps."""
    n = lambda b=1.0, lo=0, hi=1e9, s=0: noise(h, N, hm, wm, b, lo, hi, 500 + 11 * s + ord(k[0]) + len(k)); fine, mid = n(.3, 15, s=1), n(1.2, .2, s=2); one = np.ones((h, N)); G = lambda a: np.dstack([a] * 3)
    if k == "IFLOOR": a = .30 + .16 * (mid - .5) + .10 * (fine - .5); return np.dstack([a * 1.06, a * .98, a * .88]), .4 * mid, .38 + .2 * mid, .20      # sealed concrete
    if k == "WALLP":                                    # citrus and leaves on cream
        g = np.random.default_rng(12); s = Sheet({"X": (0, 0, N, h)}); s.use("X", (240, 234, 216))
        for _ in range(520): x, y, a = g.uniform(20, N - 20), g.uniform(8, h - 8), g.random() * 6.28; s.line(x, y, x + 17 * math.cos(a), y + 17 * math.sin(a), 7, ((92, 118, 66), (124, 142, 88), (76, 100, 84))[int(g.integers(3))])
        for _ in range(190): s.ball(g.uniform(14, N - 14), g.uniform(12, h - 12), 8.5, 8, ((232, 140, 52), (240, 190, 70), (214, 92, 58))[int(g.integers(3))], 0, .15, .6)
        return s.A.copy(), .5 * one, .8 * one, .34
    if k == "IWALL": return G(.93 + .06 * mid), .5 + .05 * fine, .8 * one, .36
    if k == "IWOOD": gr = noise(h, N, hm * 14, wm * .6, 1.0, .5, seed=92); return G(.66 + .5 * gr), gr, .42 * one, .22
    return G(.5 + .1 * mid), .5 * one, .6 * one, .05    # DARK


def flatroom(s, g, kind):
    """A flat seen from the street: dark glass with sky in it, a blind at its own height, and whatever lamp is on."""
    W, H = s.w, s.ht; yy, xx = np.mgrid[0:H, 0:W] / np.array([H, W])[:, None, None]; lit = (.55, 1.0, .16, .30)[kind]; wall = ((206, 186, 150), (224, 158, 92), (70, 78, 84), (120, 126, 120))[kind]; s.rect(0, 0, W, H, wall, .7 * lit); s.rect(0, H * .82, W, H * .18, (92, 68, 50), .4 * lit); s.rect(0, 0, W, H * .08, (230, 222, 204), .8 * lit)
    if kind in (0, 2): s.rect(W * .12, H * .58, W * .34, H * .24, (88, 96, 110), .3 * lit); s.rect(W * .14, H * .50, W * .30, H * .14, (104, 112, 128), .3 * lit); s.rect(W * .56, H * .30, W * .22, H * .22, (196, 170, 120), .5 * lit)
    if kind in (1, 3): s.rect(W * .10, H * .30, W * .20, H * .52, (126, 84, 54), .5 * lit); [s.rect(W * .115, H * (.33 + .12 * r), W * .17, H * .085, c, .5 * lit) for r, c in enumerate(((170, 80, 60), (80, 110, 130), (210, 180, 110), (110, 130, 90)))]; s.rect(W * .55, H * .62, W * .34, H * .05, (140, 96, 60), .5 * lit)
    lamp = np.exp(-(((xx - .66) / .32) ** 2 + ((yy - .34) / .36) ** 2)); s.M[:] = np.clip(s.M * (.5 + 1.1 * lamp)[..., None] * np.array([1.06, .86, .58]), 0, 1); s.paint(s.disc(W * .66, H * .26, 26, 20), (255, 232, 180), 1.0 * lit)
    drop = (.34, .12, .0, .78)[kind]; sl = np.clip(np.sin(yy * H / 7 * 2 * math.pi) * .5 + .5, 0, 1)
    if drop: m = (yy < drop).astype(float); s.A[:] = s.A * (1 - m[..., None]) + (np.array([.60, .62, .56]) * (.82 + .18 * sl)[..., None]) * m[..., None]; s.M[:] = s.M * (1 - m[..., None]) + np.array([.56, .42, .24]) * (.5 * lit * (.7 + .3 * sl) * (.6 + .6 * lamp))[..., None] * m[..., None]
    sky = np.clip(.62 - .9 * np.abs(yy - .12 - .25 * xx), 0, 1)[..., None] * np.array([.30, .36, .44]); s.A[:] = np.clip(s.A * .48 + .52 * sky + .02, 0, 1); s.R[:] = .07


def goods(s, g, x0, x1, base, tall, wide, cols, em=.5, label=True):
    """A shelf of packaged goods standing on the line y = base."""
    x = x0
    while x < x1 - wide[0]:
        w = int(g.integers(*wide)); h = int(g.integers(*tall)); c = cols[int(g.integers(len(cols)))]; w = min(w, int(x1 - x)); s.rect(x, base - h, w - 2, h, c, em)
        if label and w > 9: s.rect(x + 2, base - h * .68, w - 6, h * .30, (250, 244, 228), em)
        x += w


def tex_interior():
    al, nr, om, em = np.zeros((N, N, 3)), np.zeros((N, N, 3)) + (.5, .5, 1), np.ones((N, N, 3)), np.zeros((N, N, 3)); g = np.random.default_rng(1909); WD, CR = (128, 78, 48), (246, 240, 224)
    for k, (h, hm, wm, _) in IBANDS.items(): r = slice(*SHEETS["LJ_Interior"][1][k]); a, z, ro, e = interior_band(k, h, hm, wm); al[r] = np.clip(a, .004, 1); nr[r] = normal_from(z, 1.4); om[r, :, 0] = np.clip(.7 + .5 * blur(z, 2), .6, 1); om[r, :, 1] = np.clip(ro, .05, 1); om[r, :, 2] = 0; em[r] = np.clip(a, 0, 1) * np.array([1.0, .84, .60]) * e
    s = Sheet(IREG); s.r[:] = .6
    for i in range(4): flatroom(s.use(f"APT{i}"), g, i)
    # two boutiques
    s.use("SHOP0", (236, 232, 222), .62); s.rect(0, 318, 640, 66, (150, 140, 126), .3); s.rect(0, 0, 640, 24, (214, 208, 196), .5); [s.ball(x, 34, 9, 9, (255, 240, 206), 1.0, .2, 1) for x in range(50, 640, 90)]
    for x0, x1 in ((30, 250), (400, 610)):
        for y in (130, 204, 278): goods(s, g, x0 + 6, x1 - 6, y, (22, 52), (16, 38), ((186, 110, 84), (70, 104, 110), (222, 186, 120), (240, 236, 226), (120, 134, 104)), .6, False); s.rect(x0, y, x1 - x0, 6, WD, .4)
    s.rect(270, 236, 112, 84, (226, 220, 206), .5); s.rect(262, 228, 128, 10, WD, .4); [s.rect(x, 90, 18, 110, c, .5) for x, c in zip(range(276, 376, 20), ((60, 84, 96), (206, 126, 92), (236, 226, 206), (120, 70, 74), (164, 176, 150)))]; s.rect(270, 84, 112, 5, (60, 60, 64), .2)
    s.use("SHOP1", (244, 242, 236), .70); s.rect(0, 322, 640, 62, (118, 114, 108), .3); [s.rect(x, 70, w, h, c, .6) for x, w, h, c in ((48, 120, 150, (62, 96, 120)), (206, 90, 120, (214, 148, 90)), (330, 150, 110, (150, 58, 62)), (516, 84, 140, (228, 206, 130)))]; [s.rect(x + 12, 82, w - 24, h - 24, c, .6) for x, w, h, c in ((48, 120, 150, (150, 186, 190)), (206, 90, 120, (244, 222, 180)), (330, 150, 110, (236, 190, 150)), (516, 84, 140, (120, 140, 110)))]
    s.rect(220, 262, 210, 62, (208, 176, 132), .45); s.rect(212, 254, 226, 9, (120, 84, 56), .4); s.rect(0, 0, 640, 18, (60, 62, 66), .1); [s.paint(s.disc(x, 24, 11, 8), (255, 244, 220), 1.0) for x in range(70, 640, 100)]
    # the market: crates, tins, oil and pasta on deep shelves
    s.use("MARKET", (88, 72, 56), .30); PK = ((214, 78, 62), (240, 190, 70), (60, 130, 140), (236, 230, 212), (64, 96, 64), (204, 120, 70), (118, 52, 66), (246, 210, 140))
    for y, t in ((92, (36, 66)), (176, (34, 62)), (258, (32, 60)), (338, (34, 62))): s.rect(10, y - 76, 748, 76, (64, 50, 38), .22); goods(s, g, 16, 752, y, t, (12, 34), PK, .62); s.rect(6, y, 756, 8, (176, 128, 82), .45)
    s.rect(0, 346, 768, 38, (96, 74, 56), .25); [s.rect(x, 0, 8, 346, (150, 106, 68), .35) for x in (4, 250, 506, 756)]; [s.ball(x, 16, 9, 9, (255, 232, 184), 1.0, .2, 1) for x in range(40, 768, 74)]
    # pastry on top of the pie counter
    s.use("PIECASE", (70, 48, 36), .25); s.rect(0, 196, 640, 28, (116, 70, 44), .35)
    for i in range(12):
        x = 30 + 53 * i; c = ((206, 138, 66), (168, 96, 44), (226, 178, 102), (116, 66, 40), (232, 200, 150))[(i * 3) % 5]; s.rect(x - 24, 186, 48, 6, CR, .6)
        for j in range(3): s.ball(x - 12 + 12 * (j % 2) + 6 * (j // 2), 172 - 15 * j, 15, 11, c, .6)
        s.rect(x - 16, 88 + 12 * (i % 2), 34, 26, (250, 248, 240), .7); s.rect(x - 11, 96 + 12 * (i % 2), 24, 3, (60, 60, 64), .2); s.rect(x - 11, 103 + 12 * (i % 2), 18, 3, (60, 60, 64), .2); s.line(x, 114 + 12 * (i % 2), x, 150, 2, (150, 150, 154), .2)
    # four pies from above: salted honey, chocolate pecan, crumble, lattice cherry
    for i, (top, crust) in enumerate((((222, 168, 84), (214, 158, 92)), ((84, 48, 34), (206, 148, 84)), ((188, 130, 78), (212, 154, 88)), ((150, 36, 40), (222, 168, 100)))):
        s.use(f"PIE{i}", (224, 222, 214), .4); s.ball(64, 64, 61, 61, crust, .55, .05, .8); [s.ball(64 + 54 * math.cos(a), 64 + 54 * math.sin(a), 7.5, 7.5, crust, .55, .12, .6) for a in np.linspace(0, 6.283, 25)[:-1]]; s.paint(s.disc(64, 64, 47), tuple(int(c * .8) for c in top), .5); s.paint(s.disc(64, 64, 45), top, .5)
        if i in (1, 2): [s.ball(64 + 40 * math.sqrt(r) * math.cos(a), 64 + 40 * math.sqrt(r) * math.sin(a), 5.5, 4.5, tuple(int(c * k) for c in ((150, 92, 52) if i == 1 else (206, 150, 92))), .5) for r, a, k in zip(g.random(60), g.random(60) * 6.283, g.uniform(.8, 1.1, 60))]
        if i == 3:
            m = s.disc(64, 64, 46)[..., None]; A, M = s.A.copy(), s.M.copy()
            for t in range(-36, 37, 14): s.line(64 + t, 16, 64 + t, 112, 7, crust, .55); s.line(16, 64 + t, 112, 64 + t, 7, crust, .55)
            s.A[:] = A * (1 - m) + s.A * m; s.M[:] = M * (1 - m) + s.M * m
        if i == 0: s.paint(s.disc(56, 54, 14, 8), (244, 208, 136), .5)
    s.use("FAN", (196, 200, 202)); s.paint(s.disc(64, 64, 58), (34, 36, 40)); [s.line(64, 64, 64 + 50 * math.cos(a), 64 + 50 * math.sin(a), 15, (70, 74, 80)) for a in np.linspace(0, 6.283, 6)[:-1]]; [s.paint(np.clip(s.disc(64, 64, r + 1.2) - s.disc(64, 64, r - 1.2), 0, 1), (150, 154, 158)) for r in (16, 28, 40, 52)]; s.paint(s.disc(64, 64, 11), (160, 164, 168))
    # refrigerated cake tower
    s.use("CAKE", (236, 242, 240), .85); [s.rect(x, 0, 10, 448, (176, 182, 186), .3) for x in (0, 246)]
    for r in range(5):
        y = 86 + 84 * r; s.rect(10, y, 236, 4, (150, 158, 162), .3)
        for i in range(3):
            x = 50 + 78 * i; c = ((250, 244, 228), (96, 58, 40), (238, 190, 196), (226, 178, 102), (246, 232, 190))[(r * 2 + i) % 5]; h = (44, 24, 30)[(r + i) % 3]; s.rect(x - 30, y - h, 60, h, c, .7); s.paint(s.disc(x, y - h, 30, 7), tuple(min(255, int(v * 1.06)) for v in c), .75)
            if (r + i) % 3 == 0: [s.line(x - 26 + 10 * j, y - h, x - 26 + 10 * j, y - h + 10 + 6 * (j % 3), 5, (84, 48, 34), .5) for j in range(6)]
    s.use("MENU", (32, 32, 34), .08); s.grain(.25, 5); [s.rect(x, y, w, h, (150, 84, 50), .3) for x, y, w, h in ((0, 0, 448, 10), (0, 278, 448, 10), (0, 0, 10, 288), (438, 0, 10, 288))]; s.paint(s.text("script", "Pie", 262, 20, 140, 64), (226, 92, 92), .8)
    for i, t in enumerate(("ESPRESSO", "AMERICANO", "CAPPUCCINO", "LATTE", "MOCHA", "DRIP", "COLD BREW", "CHAI", "TEA")): s.paint(s.text("sans", t, 26, 26 + 27 * i, 11 * len(t), 15, fit=True), (244, 242, 232), .7)
    for i, t in enumerate(("SLICE OF PIE", "A LA MODE", "WHOLE PIE", "QUICHE", "POT PIES")): s.paint(s.text("sans", t, 262, 104 + 32 * i, 12 * len(t), 16), (246, 232, 196), .7)
    # bar shelves on the back wall of the pie shop
    s.use("BACKBAR", (168, 198, 176), .42); s.rect(20, 360, 664, 88, (112, 70, 46), .3); s.rect(10, 348, 684, 14, (150, 96, 62), .4); s.rect(40, 384, 180, 64, (176, 180, 182), .3); s.rect(60, 316, 120, 34, (150, 154, 158), .35); [s.rect(x, 300, 20, 48, CR, .6) for x in (210, 234, 258)]
    for y in (134, 214, 294): s.rect(290, y, 384, 8, (156, 84, 52), .45)
    goods(s, g, 296, 668, 134, (24, 34), (14, 20), ((240, 238, 232), (232, 226, 214)), .6, False); goods(s, g, 296, 668, 214, (34, 58), (9, 15), ((70, 104, 62), (128, 72, 40), (206, 170, 90), (60, 50, 46), (170, 196, 190)), .6); goods(s, g, 296, 668, 294, (26, 40), (14, 24), ((240, 238, 230), (196, 200, 196), (206, 96, 70)), .6, False)
    s.rect(36, 120, 226, 150, (150, 84, 50), .3); s.rect(44, 128, 210, 134, (32, 34, 34), .08); s.paint(s.text("hand", "Cocktails!", 66, 136, 166, 28), (244, 230, 190), .8); [s.rect(60, 176 + 17 * i, 70 + 20 * (i % 3), 6, (236, 196 + 8 * i, 170), .6) for i in range(5)]; [s.rect(168, 176 + 17 * i, 60, 6, (226, 226, 216), .6) for i in range(5)]
    for x in (290, 410, 530, 650): s.paint(s.disc(x, 88, 26, 15), (255, 232, 184), .9)
    # dining room of 3384
    s.use("ALPENROOM", (140, 104, 74), .36); s.rect(0, 118, 448, 42, (84, 60, 44), .25); [s.rect(x, 0, 6, 120, (96, 66, 46), .25) for x in range(20, 448, 74)]; [(s.rect(x, 100, 52, 7, (186, 136, 86), .5), s.rect(x + 22, 107, 7, 34, (60, 46, 38), .2)) for x in range(20, 440, 88)]; [s.ball(x, 42, 11, 9, (255, 220, 160), 1.0, .2, 1) for x in range(46, 448, 88)]; s.rect(184, 54, 90, 34, (70, 92, 74), .4); s.paint(s.disc(228, 70, 10, 12), (240, 236, 224), .5)
    y0 = 768; al[y0:] = s.a[y0:]; em[y0:] = s.e[y0:]; nr[y0:] = normal_from(s.h, 1.2)[y0:]; om[y0:, :, 1] = s.r[y0:]; om[y0:, :, 2] = 0; return np.clip(al, .004, 1), nr, om, np.clip(em, 0, 1)


def sheet(mat, fn, ks):
    al, nr, om = np.zeros((N, N, 3)), np.zeros((N, N, 3)), np.ones((N, N, 3)); bands, rows = SHEETS[mat]
    for k, (h, hm, wm, _) in bands.items():
        r = slice(*rows[k]); t = fn(k, h, hm, wm); al[r] = np.clip(t[0], .004, 1); nr[r] = normal_from(t[1], ks.get(k, 1.6)); om[r, :, 0] = np.clip(.72 + .5 * blur(t[1], 2), .6, 1); om[r, :, 1] = np.clip(t[2], .05, 1); om[r, :, 2] = t[3]
    return al, nr, om


def whole_sheet(t, k):
    a, h, r, m = t; return np.clip(a, .004, 1), normal_from(h, k), np.dstack([np.clip(.60 + .55 * blur(h, 3), .5, 1), np.clip(r, .05, 1), m])


def textures():
    """Material -> (albedo, normal, ORM[, emission]), every sheet 2048 x 2048."""
    return {"LJ_Cedar": whole_sheet(tex_cedar(), 3.0), "LJ_Shingle": whole_sheet(tex_shingle(), 4.5), "LJ_Trim": sheet("LJ_Trim", trim_band, {"PAINT": .4, "METAL": .4, "CMU": 2.2, "VBOARD": 2.2, "SLAT": 3.0, "SHAKE": 3.0}),
            "LJ_RoofGround": sheet("LJ_RoofGround", ground_band, {"LEAF": 4.0, "PAVER": 2.4, "CORR": 3.0, "GRAVEL": 3.0}), "LJ_Interior": tex_interior(), "LJ_Signage": tex_signage()}


# ------------------------------------------------------------------------------------------------ Blender: materials, objects, export
def load_img(tmp, name, a, data):
    """Write the PNG to disk, load it, reload it from disk, then pack: generated buffers can embed black in 5.3."""
    p = tmp / f"{name}.png"; write_png(p, a); im = bpy.data.images.load(str(p)); im.name = name; im.colorspace_settings.name = "Non-Color" if data else "sRGB"; im.reload(); im.pack(); return im


GLASS = {GLASSM: ((.050, .060, .062), .26, .05)}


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
        if len(t) > 3: L(node(load_img(tmp, name + "_emission", t[3], False)), bs.inputs["Emission Color"]); bs.inputs["Emission Strength"].default_value = {"LJ_Signage": 1.6}.get(name, .9)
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
    root = bpy.data.objects.new(ROOT_NAME, None); sc.objects.link(root)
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
OBJECTS = ("DivLauretta_Building", "DivLauretta_Roof", "DivLauretta_Interior", "DivLauretta_Site")
ROOT_NAME = "DivLauretta_Markers"
LIT = .25                                               # a texture whose brightest pixel is below this is black: 3360's dark shingles peak at .41
# Suggested "shell_cuts" for portland_v16_hero_landmarks.gd, Rect2(x, z, width, depth): one per building, so 33rd Pl, 34th Ave and the lot stay out of it
SHELL_CUTS = {"b30": (-690.0, 657.0, 39.7, 24.8), "b60": (-632.8, 657.0, 28.4, 20.2), "b84": (-600.0, 670.2, 21.1, 13.9), "b02": (-559.8, 657.0, 16.8, 26.0)}


def check_geometry():
    """Everything that can be proved without Blender. Returns the triangle count."""
    tris, stats, mats = 0, {}, {}; lo, hi = np.full(3, 1e9), np.full(3, -1e9)
    for (o, m), b in BUCKETS.items():
        v = np.array(b.v); assert np.isfinite(v).all() and np.isfinite(np.array(b.uv)).all(), (o, m); assert len(b.v) == len(b.uv) == len(b.c) and len(b.f) == len(b.s), (o, m)
        t = sum(len(f) - 2 for f in b.f); tris += t; stats[o] = stats.get(o, 0) + t; mats[m] = mats.get(m, 0) + t; lo, hi = np.minimum(lo, v.min(0)), np.maximum(hi, v.max(0)); assert min(np.linalg.norm(normal([v[i] for i in f])) for f in b.f) > 1e-7, (o, m, "degenerate face")
        if m not in ("LJ_Cedar", "LJ_Shingle"): vv = np.array(b.uv)[:, 1]; assert vv.min() >= 0 and vv.max() <= 1, (o, m, "v leaves the sheet")
    print(f"survey: DEM minimum {DEM_MIN:.2f}, skirt {Y_SKIRT:.2f}, floors {F30:.2f} {F60:.2f} {F84:.2f} {F02:.2f}"); print("triangles", stats, "total", tris); print("by material", mats)
    kinds = {k: sum(m[0].startswith(k) for m in MARK) for k in ("BOX_", "FLOOR_", "PROP_", "POLE_")}; print("markers", len(MARK), kinds); print("bounds", lo.round(3), hi.round(3)); assert sum(kinds.values()) == len(MARK)
    assert set(stats) == set(OBJECTS) and set(mats) == set(MATS), (set(stats), set(mats)); check_bounds(lo, hi); check_regions(); check_cut(); check_markers()
    assert MIN_TRIS <= tris <= MAX_TRIS, f"{tris} triangles"; assert all(kinds.values()), kinds; return tris


def check_regions():
    """No picture overlaps another picture, the bands or the row of glowing swatches."""
    for regs, extra in ((IREG, [("bands", (0, 0, N, 768))]), (SREG, [("swatches", (0, SW_Y, 64 * len(SWATCH), 64))])):
        R = [*regs.items(), *extra]
        for i, (a, (x, y, w, h)) in enumerate(R):
            assert x >= 0 and y >= 0 and x + w <= N and y + h <= N, a
            for b, (X, Y, W, H) in R[i + 1:]: assert x + w <= X or X + W <= x or y + h <= Y or Y + H <= y, (a, b)


def check_bounds(lo, hi):
    """Foundations go at least 1.15 m below the lowest ground; furniture stays on the sidewalk; nothing leaves the block."""
    for got, a, b, what in ((lo[0], -690.15, -689.0, "west, 3330"), (hi[0], -544.0, -543.2, "east, 34th Avenue"), (lo[2], 654.7, 656.5, "sidewalk racks"), (hi[2], 682.9, 683.9, "south, 3384"), (lo[1], Y_SKIRT - .25, DEM_MIN - 1.15, "foundation"), (hi[1], TOP60, TOP60 + 3.5, "3360 rooftop plant")): assert a <= got <= b, f"{what}: {got:.3f} outside {a:.3f} .. {b:.3f}"


def check_cut():
    """Each suggested cut holds its whole surveyed building and touches no other surveyed building."""
    F = []
    for f in json.loads((ROOT / "data/buildings.geojson").read_text())["features"]:
        g = f["geometry"]
        for poly in [g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]: P = np.array([LocalProjection.xz(*c[:2]) for c in poly[0]]); F.append((f["properties"]["BLDG_ID"], P.min(0), P.max(0)))
    for k, (x, z, w, d) in SHELL_CUTS.items():
        assert all(x <= p[0] <= x + w and z <= p[1] <= z + d for p in RINGS[k][0]), f"{k} sticks out of its cut"
        for i, a, b in F: assert i == IDS[k][0] or b[0] <= x or a[0] >= x + w or b[1] <= z or a[1] >= z + d, f"the cut for {k} reaches {i}, x {a[0]:.2f}..{b[0]:.2f} z {a[1]:.2f}..{b[1]:.2f}"


def walk_route(what, route, end=None):
    """Follow a line of points on the floors and the sidewalk: no step over .36 m and nobody's shoulders in a collider."""
    y = walk(*route[0])
    for (xa, za), (xb, zb) in zip(route, route[1:]):
        for t in np.linspace(0, 1, max(2, int(math.hypot(xb - xa, zb - za) / .1) + 1)):
            x, z = xa + (xb - xa) * t, za + (zb - za) * t; best = walk(x, z)
            for n, p, R, s in MARK:
                if n.startswith("FLOOR"):
                    l = np.abs(R.T @ (V(x, p[1], z) - np.array(p))) - np.array(s) / 2; top = p[1] + s[1] / 2
                    if l[0] < 0 and l[2] < 0 and top < y + .36: best = max(best, top)
            assert abs(best - y) < .36, f"{what}: step of {best - y:+.2f} m at ({x:.1f}, {z:.1f})"; y = best
            for h in (.5, 1.0, 1.65):
                for n, p, R, s in MARK:
                    if n.startswith("FLOOR"): continue
                    q = V(p[0], p[1] + s[1] / 2, p[2]) if n.startswith("POLE") else V(*p); l = np.abs(R.T @ (V(x, y + h, z) - q)) - np.array(s) / 2
                    assert not (l[0] < .25 and l[1] < 0 and l[2] < .25), f"{what}: {n} at {np.round(p, 2)} size {np.round(s, 2)} blocks ({x:.2f}, {y + h:.2f}, {z:.2f})"
    assert end is None or abs(y - end) < .03, f"{what}: ends at {y:.2f}, not {end:.2f}"; print(f"  walk clear: {what}")


def check_markers():
    """Every collider is a right-handed, unsheared box of real size, and the sidewalk, the pie shop and the courtyard can be walked."""
    for n, p, R, s in MARK: assert np.allclose(R.T @ R, np.eye(3), atol=1e-6) and np.linalg.det(R) > .999 and min(s) > .01, (n, s)
    xd = JF.xz((J_BACK[0] + J_BACK[1]) / 2)[0]; xp = W30_N.xz((PASS[0] + PASS[1]) / 2)[0]
    walk_route("sidewalk, 34th Avenue to the west end of 3330", [(-544.3, 656.0), (-689.5, 656.0)])
    walk_route("sidewalk into the pie shop", [(xd, 656.0), (xd, 666.0)], F02)
    walk_route("passage into the courtyard of 3330", [(xp, 656.0), (xp, COURT[0][1] + 1.2)], F30)


def verify_glb(path):
    data = path.read_bytes(); n = struct.unpack_from("<I", data, 12)[0]; g = json.loads(data[20:20 + n]); blob = data[28 + n:]; tris, lo, hi = 0, np.full(3, 1e9), np.full(3, -1e9); names = {q["name"]: q for q in g["nodes"]}
    for q in (*OBJECTS, ROOT_NAME): assert q in names, f"missing node {q}"
    kids = [g["nodes"][i]["name"] for i in names[ROOT_NAME]["children"]]; assert len(kids) == len(MARK) and all(sum(k.startswith(p) for k in kids) for p in ("BOX_", "FLOOR_", "PROP_", "POLE_"))
    for m in g["meshes"]:
        for p in m["primitives"]:
            a = g["accessors"][p["attributes"]["POSITION"]]; tris += g["accessors"][p["indices"]]["count"] // 3; lo, hi = np.minimum(lo, a["min"]), np.maximum(hi, a["max"]); mat = g["materials"][p["material"]]["name"]; assert "TEXCOORD_0" in p["attributes"] and ("COLOR_0" in p["attributes"] or mat in GLASS), mat
    check_bounds(lo, hi); assert MIN_TRIS <= tris <= MAX_TRIS, tris; mats = {m["name"]: m for m in g["materials"]}; assert set(mats) == set(MATS), sorted(mats)
    for k, v in GLASS.items(): assert mats[k]["alphaMode"] == "BLEND" and abs(mats[k]["pbrMetallicRoughness"]["baseColorFactor"][3] - v[1]) < .01, k
    for k, m in mats.items():
        if k not in GLASS: assert "baseColorTexture" in m["pbrMetallicRoughness"] and "metallicRoughnessTexture" in m["pbrMetallicRoughness"] and "normalTexture" in m and "occlusionTexture" in m, f"{k} lost a map"
    for k in ("LJ_Interior", "LJ_Signage"): assert "emissiveTexture" in mats[k], k
    assert len(g["images"]) == 20, len(g["images"]); tmp = Path(tempfile.mkdtemp(prefix="lauretta_verify_"))
    try:
        for i, im in enumerate(g["images"]):
            bv = g["bufferViews"][im["bufferView"]]; raw = blob[bv.get("byteOffset", 0):bv.get("byteOffset", 0) + bv["byteLength"]]; assert raw[:8] == b"\x89PNG\r\n\x1a\n", im.get("name"); p = tmp / f"{i}.png"; p.write_bytes(raw); q = bpy.data.images.load(str(p)); q.colorspace_settings.name = "Non-Color"; a = np.empty(len(q.pixels), np.float32); q.pixels.foreach_get(a); a = a.reshape(-1, q.channels)[:, :3]
            print(f"  PNG {im.get('name', i):<32} {q.size[0]}x{q.size[1]}  max {a.max() * 255:.0f}  mean {a.mean() * 255:.0f}  {len(raw) / 1e6:.2f} MB"); assert tuple(q.size) == (N, N) and a.max() > LIT and a.std() > .005, f"{im.get('name')} is black, flat or the wrong size"; bpy.data.images.remove(q)
    finally: shutil.rmtree(tmp, ignore_errors=True)
    print(f"RESULT {path.name}: {tris} tris, {len(mats)} materials, {len(g['images'])} PNGs, {len(kids)} markers, {len(data) / 1e6:.1f} MB, bounds {lo.round(2)} .. {hi.round(2)}")


# ------------------------------------------------------------------------------------------------ inspection sheet
VIEWS = [("pie_shop_front", (-541.5, 45.4, 645.5), (-549.5, 46.0, 661.0), 24, 1.0), ("3360_from_33rd_pl", (-648.5, 50.5, 640.0), (-619.0, 48.6, 666.0), 24, 1.0),       # name, eye, target, lens, daylight
         ("3330_front", (-640.0, 46.0, 637.0), (-671.5, 48.6, 662.0), 22, 1.0), ("dusk_lauretta_jeans", (-546.6, 45.3, 648.6), (-547.3, 45.6, 661.5), 22, .10)]


def studio_ground():
    """Street and sidewalk for the render only: rows of (name, quad) draped on the DEM."""
    out = []; cut = lambda a, b, n: np.linspace(a, b, n + 1)
    for name, xs, zs, lift in (("Lot", cut(-700, -536, 20), cut(659.0, 700, 6), .0), ("Street", cut(-700, -536, 20), cut(630, 654.6, 5), .06), ("Sidewalk", cut(-700, -536, 20), cut(654.6, 659.9, 1), WALK)):
        out += [(name, [(x, dem(x, z) + lift, z) for x, z in ((a, d), (b, d), (b, c), (a, c))]) for a, b in zip(xs, xs[1:]) for c, d in zip(zs, zs[1:])]
    return out


def render_sheet(out):
    """Re-import the exported file into an empty scene and render what the game will get."""
    bpy.ops.wm.read_factory_settings(use_empty=True); bpy.ops.import_scene.gltf(filepath=str(OUT)); out.mkdir(parents=True, exist_ok=True); sc = bpy.context.scene; B = lambda p: Vector((p[0], -p[2], p[1]))
    for name, c in (("Street", (.065, .065, .07, 1)), ("Sidewalk", (.34, .33, .31, 1)), ("Lot", (.10, .10, .10, 1))):
        Q = [q for n, q in studio_ground() if n == name]; me = bpy.data.meshes.new(name); me.from_pydata([B(p) for q in Q for p in q], [], [tuple(range(4 * i, 4 * i + 4)) for i in range(len(Q))]); m = bpy.data.materials.new(name); m.use_nodes = True
        m.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = c; m.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = .9; me.materials.append(m); sc.collection.objects.link(bpy.data.objects.new(name, me))
    w = bpy.data.worlds.new("Sky"); w.use_nodes = True; bg = w.node_tree.nodes["Background"]; sc.world = w; sun = bpy.data.lights.new("Sun", "SUN"); sun.color = (1, .94, .85); sun.angle = math.radians(2); so = bpy.data.objects.new("Sun", sun); sc.collection.objects.link(so)
    cam = bpy.data.objects.new("Cam", bpy.data.cameras.new("Cam")); cam.data.clip_end = 500; sc.collection.objects.link(cam); sc.camera = cam; sc.render.engine = "CYCLES"; sc.cycles.samples = 64; sc.cycles.use_denoising = True; sc.cycles.transparent_max_bounces = 16
    sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = 960, 640, 100; sc.render.image_settings.file_format = "PNG"; sc.view_settings.view_transform = "AgX"; tiles = []
    for name, at, to, lens, day in VIEWS:                # the fronts face north: the sun stands low in the north-west, as on a June evening
        cam.location = B(at); cam.rotation_euler = (B(to) - B(at)).to_track_quat("-Z", "Y").to_euler(); cam.data.lens = lens
        so.rotation_euler = Vector(B((.55, -.60, .58))).to_track_quat("-Z", "Y").to_euler(); sun.energy = 3.2 if day > .5 else 0.0; bg.inputs[0].default_value = (.42, .55, .78, 1) if day > .5 else (.16, .20, .42, 1); bg.inputs[1].default_value = .9 if day > .5 else .35
        p = out / f"{name}.png"; sc.render.filepath = str(p); bpy.ops.render.render(write_still=True); im = bpy.data.images.load(str(p)); a = np.empty(len(im.pixels), np.float32); im.pixels.foreach_get(a); tiles.append(a.reshape(im.size[1], im.size[0], im.channels)[::-1, :, :3].copy()); bpy.data.images.remove(im)
    write_png(out / "sheet.png", np.vstack([np.hstack(tiles[:2]), np.hstack(tiles[2:])])); print(f"inspection sheet: {out / 'sheet.png'} (1920x1280)")


def main():
    if "--dry-run" in ARGS:
        build(); print("suggested shell_cuts: [" + ", ".join("Rect2(%.1f, %.1f, %.1f, %.1f)" % c for c in SHELL_CUTS.values()) + "]"); keep = arg("--textures")
        if keep: keep.mkdir(parents=True, exist_ok=True)
        for name, t in textures().items():
            for k, a in zip(("albedo", "normal", "orm", "emission"), t):
                assert a.shape == (N, N, 3) and np.isfinite(a).all() and a.max() > LIT and a.std() > .005, (name, k, a.max()); print(f"  {name}_{k:<9} max {a.max():.2f} mean {a.mean():.2f}")
                if keep: write_png(keep / f"{name}_{k}.png", a)
        print("DRY RUN OK: nothing exported"); return
    if bpy is None: sys.exit("run this inside Blender, or pass --dry-run")
    bpy.ops.wm.read_factory_settings(use_empty=True); build(); tmp = Path(tempfile.mkdtemp(prefix="lauretta_tex_"))
    try:
        to_objects(make_materials(tmp, textures())); OUT.parent.mkdir(parents=True, exist_ok=True)
        bpy.ops.export_scene.gltf(filepath=str(OUT), export_format="GLB", export_yup=True, export_apply=False, export_image_format="AUTO", export_tangents=True, export_vertex_color="ACTIVE", export_all_vertex_colors=False, export_animations=False, export_cameras=False, export_lights=False)
        patch_glb(OUT); verify_glb(OUT)
    finally: shutil.rmtree(tmp, ignore_errors=True)
    if RENDER: render_sheet(RENDER)


if __name__ == "__main__":
    main()
