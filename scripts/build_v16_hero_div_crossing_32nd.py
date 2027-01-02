#!/usr/bin/env python3
"""V16 hero landmark: Division Crossing, SE Division St between 31st and 33rd Ave, Portland.

Six surveyed buildings on both sides of the street, in 1:1 Godot world metres (x east, y up, z south), mounted at Vector3.ZERO.

  key    BLDG_ID             address                       what stands there
  A      1S1E12BA-4600-B1    3100-3158 SE Division         D Street Village, 4 storeys, 2013
  B      1S1E01CD-10900-B1   3121 SE Division              ribbed-metal apartment block, 4 storeys, 2012; Coral Story
  C      1S1E01CD-11000-B1   3131 SE Division              Oma's Hideaway, 1 storey, 1952
  D      1S1E01CD-23200-B1   3203-3207 SE Division         The Richmond Club (2 storeys) and Gow Pont's (1 storey), 1923
  E      1S1E01CD-23400-B1   3213-3255 SE Division         D Street Village north, 4 storeys, 2013; She Bop, Sugar Me
  G      1S1E12BA-3000-B1    2508 SE 32nd / 3212 Division  "32D", 3 storeys, finished 2025-26

Sources: data/buildings.geojson rings; PortlandMaps Summer 2024 orthophoto; 2014-2026 street photographs on Wikimedia Commons,
the property managers' listings and the architects' pages; OpenStreetMap for tenant addresses; the sim's own DEM for grade.

Where photographs overrule the brief
  * Xocotl (3295) is not in any of these six footprints. Its address point falls in 1S1E01CD-23600-B2, the Artisan building next
    door at 3303, so no Xocotl sign is hung here.
  * The new blocks have no brick podiums. Their bases are board-marked or plain concrete. Brick is only on the two vintage
    buildings: painted roman brick at D, a tan roman-brick bulkhead at C.
  * G has three storeys under a tall shed roof, not four. D has two storeys at the corner and one beside it, not one throughout.
  * Cladding is what was photographed: cedar, white and slate lap with blue, slate and gold bays (A); fine ribbed metal (B);
    red panel bays with cream lap and grey (E); cream stucco with charcoal (G).
  * A has no balconies in any photograph. The recessed balconies with steel rails are on B and G.

Interpretation, not evidence: B's front window layout, A's south side and most of its 32nd Ave side, E's rear, G's south side, every
interior, and the exact split between neighbouring shops. Shops whose tenant could not be confirmed carry no name.

Run
  blender -b --factory-startup -P scripts/build_v16_hero_div_crossing_32nd.py -- [--out FILE.glb] [--render DIR]
  python3 scripts/build_v16_hero_div_crossing_32nd.py --dry-run [--textures DIR]      # no Blender, nothing exported
"""
import json, math, os, random, shutil, struct, sys, tempfile, zlib
from pathlib import Path

try:
    import numpy as np
except ImportError:                                     # the system python has no numpy; Blender's own does
    _py = sorted(Path("/Applications/Blender.app/Contents/Resources").glob("*/python/bin/python3.*"))
    if _py and "DIVX_REEXEC" not in os.environ:
        os.execve(str(_py[-1]), [str(_py[-1]), *sys.argv], {**os.environ, "DIVX_REEXEC": "1"})
    sys.exit("numpy is required: run inside Blender, or use any python3 that has numpy")

try:
    import bpy
    from mathutils import Matrix, Vector
except ImportError:                                     # --dry-run
    bpy = None

ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]


def arg(flag, default=None, kind=Path):
    return kind(ARGS[ARGS.index(flag) + 1]) if flag in ARGS else default


ROOT = Path(__file__).resolve().parent.parent
OUT = arg("--out", ROOT / "godot_sim" / "assets_v4" / "v16_hero_div_crossing_32nd.glb").resolve()
RENDER = arg("--render")
MIN_TRIS, MAX_TRIS = 14500, 17500
N = 2048                                                # every texture is N x N
RNG = random.Random(3150)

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
    """geo_utils.LocalProjection: metres east and north of Station 9."""
    def __init__(s, lat0, lon0):
        r = math.radians(lat0); s.lat0, s.lon0 = lat0, lon0
        s.k_lat = 111132.92 - 559.82 * math.cos(2 * r) + 1.175 * math.cos(4 * r); s.k_lon = 111412.84 * math.cos(r) - 93.5 * math.cos(3 * r)

    def xz(s, lon, lat):
        return (lon - s.lon0) * s.k_lon, -(lat - s.lat0) * s.k_lat


PROJ = LocalProjection(45.510639853548, -122.62234398286)
IDS = {"A": "1S1E12BA-4600-B1", "B": "1S1E01CD-10900-B1", "C": "1S1E01CD-11000-B1", "D": "1S1E01CD-23200-B1", "E": "1S1E01CD-23400-B1", "G": "1S1E12BA-3000-B1"}
SURVEYED = {"A": (-875.2, -810.3, 656.8, 680.2), "B": (-846.1, -831.1, 616.1, 638.9), "C": (-831.0, -816.8, 616.7, 638.9),
            "D": (-801.9, -786.8, 617.8, 639.2), "E": (-786.8, -749.1, 619.6, 640.2), "G": (-791.5, -776.2, 657.7, 686.6)}


def surveyed_rings():
    """Footprints from the survey, checked against the extents the layout below was drawn to."""
    want = {v: k for k, v in IDS.items()}; out = {}
    for f in json.loads((ROOT / "data/buildings.geojson").read_text())["features"]:
        k = want.get(f["properties"]["BLDG_ID"])
        if k: out[k] = [PROJ.xz(*c[:2]) for c in f["geometry"]["coordinates"][0][:-1]]
    assert set(out) == set(IDS), sorted(out)
    for k, r in out.items():
        got = (min(p[0] for p in r), max(p[0] for p in r), min(p[1] for p in r), max(p[1] for p in r)); assert all(abs(a - b) < .2 for a, b in zip(got, SURVEYED[k])), ("the survey polygon changed", k, got)
    return out


RINGS = surveyed_rings()
WALK = .26                                              # pbot_sidewalks_v4 lies this far above the DEM
walk = lambda x, z: dem(x, z) + WALK
DEM_MIN = min(dem(a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t) for r in RINGS.values() for a, b in zip(r, r[1:] + r[:1]) for t in np.linspace(0, 1, 21))
Y_SKIRT = DEM_MIN - 1.20                                # foot of every foundation
# Trees and poles the city layers already draw; props keep clear of them
STREET = [(-840.58, 641.87), (-823.6, 641.84), (-831.8, 642.21), (-844.61, 642.14), (-790.64, 642.35), (-780.49, 642.86), (-766.79, 641.09), (-842.99, 654.4), (-836.75, 654.36), (-849.25, 654.34), (-830.66, 654.31), (-777.9, 654.23), (-785.56, 654.09),
          (-860.83, 652.94), (-866.2, 652.76), (-803.22, 626.77), (-803.59, 633.81), (-805.22, 661.29), (-873.99, 660.35), (-759.24, 655.32), (-812.66, 654.29), (-869.52, 655.33), (-868.64, 661.94), (-788.19, 660.24)]


def srgb(r, g, b, k=1.0):
    f = lambda c: ((c / 255.0) / 12.92 if c <= 10.31 else ((c / 255.0 + 0.055) / 1.055) ** 2.4) * k
    return (f(r), f(g), f(b), 1.0)


WHITE = (1.0, 1.0, 1.0, 1.0)
BLACK, FRAME, STEEL, GALV, ALU = srgb(30, 31, 34), srgb(38, 40, 43), srgb(70, 74, 78), srgb(176, 180, 184), srgb(196, 200, 202)
LAPW, CREAM, SLATE, SLATEL, GREY = srgb(236, 236, 230), srgb(240, 234, 214), srgb(92, 102, 114), srgb(74, 86, 104), srgb(142, 146, 148)
BLUE, GOLD, RED, MAGENTA, ORANGE = srgb(48, 108, 176), srgb(240, 178, 62), srgb(222, 98, 90), srgb(190, 44, 96), srgb(232, 128, 60)
TEAL, TEALD, PURPLE, TAUPE, TAUPED, TANB = srgb(92, 190, 190), srgb(28, 132, 132), srgb(96, 52, 140), srgb(166, 154, 136), srgb(140, 128, 110), srgb(206, 176, 136)
RIBM, STUC, CHAR, CONCR, DOORW, RACK = srgb(150, 146, 138), srgb(238, 230, 214), srgb(62, 66, 72), srgb(206, 204, 198), srgb(190, 112, 52), srgb(30, 78, 150)
BURG, TERRA, PLUM, IVY = srgb(128, 30, 44), srgb(176, 94, 62), srgb(70, 60, 78), srgb(150, 176, 130)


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
# Bands run the full sheet width and repeat along u. name: (pixel rows, metres tall, metres wide, repeats upwards)
FLOOR_H = 3.05
VBANDS = {"LAP": (448, FLOOR_H, 8.0, True), "CEDAR": (448, FLOOR_H, 8.0, True), "PANEL": (256, FLOOR_H, 7.2, True), "RIB": (256, 1.525, 8.0, True),
          "ROMAN": (240, 1.2, 6.0, True), "CMU": (192, 2.4, 7.6, True), "STUCCO": (128, FLOOR_H, 12.0, True), "BOARD": (80, .65, 6.4, False)}
TBANDS = {"STEEL": (128, .30, 8.0, False), "METAL": (96, .30, 8.0, False), "PAINT": (128, .30, 8.0, False), "CORR": (192, 1.5, 8.0, True), "CONC": (384, 3.0, 9.6, True),
          "CANVAS": (192, 1.5, 6.4, False), "WOOD": (256, .96, 6.4, True), "SEAM": (192, 2.2, 8.0, False), "LEAF": (480, 1.9, 8.0, True)}
GBANDS = {"ROOF": (576, 5.0, 12.0, True), "FLAG": (576, 3.0, 6.0, True), "FELT": (320, 4.0, 12.0, True), "SOIL": (256, 1.6, 8.0, True), "ASPH": (320, 4.0, 12.0, True)}
IBANDS = {"PLANK": (192, 2.4, 14.0, True), "CEIL": (96, 2.4, 24.0, True), "PLASTER": (96, 3.4, 16.0, False), "POLISH": (64, 3.0, 24.0, True), "DARK": (64, 3.4, 16.0, False)}


def _rows(bands, total):
    y, out = 0, {}
    for k, b in bands.items():
        out[k] = (y, y + b[0]); y += b[0]
    assert y == total, y
    return out


SHEETS = {"DC_Siding": (VBANDS, _rows(VBANDS, N)), "DC_TrimMetal": (TBANDS, _rows(TBANDS, N)), "DC_RoofGround": (GBANDS, _rows(GBANDS, N)), "DC_Interior": (IBANDS, _rows(IBANDS, 512))}
BAND_OF = {k: m for m, (b, _) in SHEETS.items() for k in b}
PHASE = [0.0]                                           # world height where the repeating wall bands start; set to a window sill so courses and holes split together
# Picture regions in pixels (x, y, w, h), y down
IREG = {"CAFE": (0, 512, 1024, 384), "OMA": (1024, 512, 1024, 384), "PUB": (0, 896, 1024, 384), "NOODLE": (1024, 896, 512, 384), "GALLERY": (1536, 896, 512, 384), "BOUTIQUE": (0, 1280, 1024, 384),
        "SALON": (1024, 1280, 512, 384), "GOODS": (1536, 1280, 512, 384), "LOBBY": (0, 1664, 768, 384), "VACANT": (768, 1664, 640, 384), "SPA": (1408, 1664, 640, 384)}
WREG = {**{f"W3_{i}": (512 * (i % 4), 384 * (i // 4), 512, 384) for i in range(8)}, **{f"W4_{i}": (512 * i, 768, 512, 288) for i in range(4)}, **{f"W2_{i}": (256 * i, 1056, 256, 288) for i in range(8)},
        **{f"W1_{i}": (128 * i, 1344, 128, 288) for i in range(16)}, **{f"BD_{i}": (512 * i, 1632, 512, 416) for i in range(2)}, **{f"DH_{i}": (1024 + 256 * i, 1632, 256, 416) for i in range(2)}, **{f"WB_{i}": (1536 + 256 * i, 1632, 256, 416) for i in range(2)}}
SREG = {"DST_A": (0, 0, 384, 640), "DST_B": (384, 0, 384, 640), "OMAS": (768, 0, 640, 256), "OMADISC": (1408, 0, 384, 384), "WALLF": (768, 256, 384, 384), "CORAL": (1408, 384, 384, 416), "BOP": (1792, 0, 256, 192), "SHE": (1792, 192, 256, 192),
        "BAR": (1152, 256, 256, 128), "N3131": (1152, 384, 256, 128), "N2508": (1152, 512, 256, 128), "OPEN": (1792, 384, 256, 128), "HEART": (1792, 512, 256, 256), "GOW": (0, 640, 768, 256), "RICH": (768, 640, 640, 192), "SUGAR": (0, 896, 512, 192),
        "CURTAIN": (512, 896, 512, 192), "VENT": (1024, 896, 256, 256), "FAN": (1280, 896, 256, 256), "COND": (1536, 896, 256, 256), "EXIT": (1792, 896, 192, 96), **{f"MENU{i}": (256 * i, 1152, 256, 384) for i in range(3)},
        **{f"POST{i}": (768 + 256 * i, 1152, 256, 384) for i in range(4)}, "LEASE": (1792, 1152, 256, 256), "METER": (1792, 1408, 256, 256)}
SWATCH = {n: i for i, n in enumerate(["white", "warm", "orange", "purple", "red", "gold", "black", "pink"])}
SW_Y = 1984                                             # row of flat glowing swatches, 64 px each
REGIONS = {**{k: ("DC_Interior", r) for k, r in IREG.items()}, **{k: ("DC_Window", r) for k, r in WREG.items()}, **{k: ("DC_Signage", r) for k, r in SREG.items()}}
MATS = ("DC_Siding", "DC_TrimMetal", "DC_RoofGround", "DC_Window", "DC_Interior", "DC_Signage", "DC_GlassClear")
LIT = {"DC_Window": .9, "DC_Interior": .9, "DC_Signage": 1.7}                                      # materials with an emission map, and its strength
GLASS = {"DC_GlassClear": ((.050, .060, .062), .24, .05)}

# ------------------------------------------------------------------------------------------------ mesh buckets
BUCKETS, OBJ = {}, "DivCrossing_Village3150"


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
    mat = BAND_OF[name]; bands, rows = SHEETS[mat]; _, hm, wm, rep = bands[name]; y0, y1 = rows[name]
    U = [float(p @ s) / wm for p in pts]; off = math.floor(min(U)); tt = [float(p @ t_ax) - (PHASE[0] if rep and mat == "DC_Siding" and abs(n[1]) < .5 else 0) for p in pts]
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
    emit("DC_Signage", pts, [((SWATCH[sw] * 64 + 32) / N, 1 - (SW_Y + 32) / N)] * len(pts), col, faces, smooth)


def glass(pts, out, mat="DC_GlassClear"):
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


# ------------------------------------------------------------------------------------------------ outline lettering as real geometry
def _ear_clip(P):
    """Triangulate a simple anticlockwise polygon (list of 2D points)."""
    I, out = list(range(len(P))), []; cr = lambda a, b, c: (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
    while len(I) > 3:
        best = None
        for k in range(len(I)):
            i, j, l = I[k - 1], I[k], I[(k + 1) % len(I)]; a, b, c = P[i], P[j], P[l]; A = cr(a, b, c)
            if A <= 1e-12: continue
            if any(P[m] not in (a, b, c) and cr(a, b, P[m]) >= -1e-12 and cr(b, c, P[m]) >= -1e-12 and cr(c, a, P[m]) >= -1e-12 for m in I): continue
            q = A / max((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2, (b[0] - c[0]) ** 2 + (b[1] - c[1]) ** 2, (c[0] - a[0]) ** 2 + (c[1] - a[1]) ** 2)
            if best is None or q > best[0]: best = (q, k, (i, j, l))
        if best is None:                                # only slivers along the bridges are left
            k = min(range(len(I)), key=lambda k: abs(cr(P[I[k - 1]], P[I[k]], P[I[(k + 1) % len(I)]]))); I.pop(k); continue
        out.append(best[2]); I.pop(best[1])
    return out + [tuple(I)]


def _thin(p, tol):
    """Douglas-Peucker: drop outline points that bend less than tol."""
    if len(p) < 3: return p
    (x0, y0), (x1, y1) = p[0], p[-1]; L = max(math.hypot(x1 - x0, y1 - y0), 1e-9); d = [abs((x1 - x0) * (y - y0) - (y1 - y0) * (x - x0)) / L for x, y in p]; i = max(range(len(p)), key=d.__getitem__)
    return [p[0], p[-1]] if d[i] < tol else _thin(p[:i + 1], tol)[:-1] + _thin(p[i:], tol)


def glyphs(f, text, steps, track=0.0, tol=.012):
    """[(loops, points, triangles)] per solid shape and the overall box, in units of cap height. Outer loops clockwise, as in TrueType."""
    fo = font(f); cap = max(y for c in fo.glyph(fo.map[ord("H")]) for _, y, _ in c) / fo.em; area = lambda p: sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(p, p[1:] + p[:1])) / 2; L = []
    for p in fo.outline(text, track, steps):
        q = [(float(x) / cap, float(y) / cap) for x, y in p]; q = [a for a, b in zip(q, q[-1:] + q[:-1]) if math.hypot(a[0] - b[0], a[1] - b[1]) > .004]
        k = max(range(len(q)), key=lambda i: math.hypot(q[i][0] - q[0][0], q[i][1] - q[0][1])) if len(q) > 2 else 0
        if k: q = _thin(q[:k + 1], tol)[:-1] + _thin(q[k:] + q[:1], tol)[:-1]; L.append(q)
    inside = lambda pt, p: sum(((a[1] > pt[1]) != (b[1] > pt[1])) and pt[0] < (b[0] - a[0]) * (pt[1] - a[1]) / (b[1] - a[1]) + a[0] for a, b in zip(p, p[1:] + p[:1])) % 2 == 1
    outers, holes, out = [p for p in L if area(p) < 0], [p for p in L if area(p) > 0], []
    for o in outers:
        mine = [h for h in holes if inside(h[0], o)]; ring = o[::-1]
        for h in sorted(mine, key=lambda h: -max(x for x, _ in h)):                               # bridge each counter to the nearest visible corner
            c = h[::-1]; seg = lambda a, b, c_, d: (lambda s: s(a, b, c_) * s(a, b, d) < -1e-15 and s(c_, d, a) * s(c_, d, b) < -1e-15)(lambda p, q, r: (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0]))
            edges = list(zip(ring, ring[1:] + ring[:1])) + list(zip(c, c[1:] + c[:1]))
            _, i, j = min((math.hypot(ring[i][0] - c[j][0], ring[i][1] - c[j][1]), i, j) for i in range(len(ring)) for j in range(len(c)) if not any(seg(ring[i], c[j], a, b) for a, b in edges))
            ring = ring[:i + 1] + c[j:] + c[:j + 1] + ring[i:]
        tri = [t for t in _ear_clip(ring) if len(set(t)) == 3]; got = sum(area([ring[k] for k in t]) for t in tri); want = -area(o) - sum(area(h) for h in mine); assert abs(got - want) < .02 * want, (text, got, want)
        out.append(([o] + mine, ring, tri))
    X = [x for p in L for x, _ in p]; return out, min(X), max(X)


def word(w, text, uc, v0, cap, face, side, depth=.10, d0=.03, f="hum", steps=3, track=0.02, left=None, tol=.012, sides=True):
    """Channel letters on wall w, centred at uc (or starting at left). face: glowing swatch. Returns the two ends."""
    G, lo, hi = glyphs(f, text, steps, track, tol); u0 = (uc - (hi - lo) * cap / 2 if left is None else left) - lo * cap; at = lambda p, d: w.p(u0 + p[0] * cap, v0 + p[1] * cap, d)
    for loops, pts, tri in G:
        E(face, [at(p, d0 + depth) for p in pts], faces=tri)
        for l in loops if sides else ():
            for a, b in zip(l, l[1:] + l[:1]): T("PAINT", [at(a, d0), at(b, d0), at(b, d0 + depth), at(a, d0 + depth)], side, w.u * (a[1] - b[1]) + UP * (b[0] - a[0]))
    return u0 + lo * cap, u0 + hi * cap


# ------------------------------------------------------------------------------------------------ facade parts
DOORS = []                                              # (name, wall, u0, u1, floor): every way in, for the walk-through check
COUNT = {}                                              # window pictures are dealt round-robin so no two neighbours match
SIZE = {"W3": (2.10, .62, 2.58), "W4": (3.55, .72, 2.58), "W2": (1.45, .72, 2.58), "W1": (.70, .62, 2.58), "BD": (2.40, .05, 2.45)}         # width, sill and head above the floor
BARS = {"W3": (1 / 3, 2 / 3), "W4": (.25, .5, .75)}              # mullions worth real geometry; narrower windows have theirs in the picture


def pick(kind):
    n = sum(k.startswith(kind + "_") for k in WREG); COUNT[kind] = COUNT.get(kind, RNG.randrange(n)) + (1 if n < 4 else 3); return f"{kind}_{COUNT[kind] % n}"


def win(w, kind, h, depth=.12, frame=FRAME, bars=True, mull=True):
    """Window set back in a real hole: metal reveal, the glazing picture, and mullions standing off it."""
    w.reveal("PAINT", h, depth, frame, sill=bars, head=bars); S(pick(kind), w.r(*h, -depth)); u0, u1, v0, v1 = h
    for t in BARS.get(kind, ()) if bars and mull else (): u = u0 + (u1 - u0) * t; w.b("PAINT", u - .03, u + .03, v0, v1, -depth, -.03, frame, top=False)


def face(w, mat, col, cols=(), y0=0, y1=0, levels=(), over=None, panel=None, frame=FRAME, bars=True):
    """Upper-storey wall with the same window columns on every level. cols: (centre, kind). over: (mat, colour) of the top storey. panel: spandrel colour between windows."""
    H = {L: [(c - SIZE[k][0] / 2, c + SIZE[k][0] / 2, L + SIZE[k][1], L + SIZE[k][2]) for c, k in cols] for L in levels}; allh = [h for v in H.values() for h in v]
    for h in allh: assert h[0] > -.001 and h[1] < w.L + .001, (w.L, h)
    cut = levels[-1] + .02 if over else y1; w.skin(mat, 0, w.L, y0, cut, allh, col=col)
    if over: w.skin(over[0], 0, w.L, cut, y1, allh, col=over[1])
    for L in levels:
        for (c, k), h in zip(cols, H[L]):
            win(w, k, h, frame=frame, bars=bars, mull=L < levels[-1] or len(levels) < 3)
            if panel and L > levels[0]: w.q("PANEL", h[0], h[1], h[2] - FLOOR_H + SIZE[k][2] - SIZE[k][1] + 0, h[2], .015, panel)


def tread(w, u0, u1, d0, d1, y=None, name="FLAG", lift=.012, col=WHITE, marks=True):
    """Paving draped on the sidewalk grade in front of wall w, with its floor collider."""
    n = max(1, round((u1 - u0) / 5))
    for a, b in zip(np.linspace(u0, u1, n + 1), np.linspace(u0, u1, n + 1)[1:]):
        P = [w.p(u, (walk(*w.xz(u, d)) if y is None else y) + lift, d) for u, d in ((a, d0), (b, d0), (b, d1), (a, d1))]; T(name, P, col, UP, w.u)
        if marks: slope(P)


def slope(P, t=.30):
    """FLOOR_ box under a nearly flat quad."""
    c = sum(P) / 4; n = normal(P); n = unit(n if n[1] > 0 else -n); u = P[1] - P[0]; u = unit(u - n * (u @ n)); d = np.cross(u, n); ext = lambda a: max((p - c) @ a for p in P) - min((p - c) @ a for p in P); mark("FLOOR", c - n * t / 2, np.c_[u, n, d], (ext(u), t, ext(d)))


def floor(x0, x1, z0, z1, y, t=.30): mark("FLOOR", ((x0 + x1) / 2, y - t / 2, (z0 + z1) / 2), None, (x1 - x0, t, z1 - z0))


def wallbox(w, v0, v1, gaps=(), u0=0.0, u1=None, t=.24, d=.02):
    """BOX_ colliders along a wall, leaving the doorways open."""
    x = u0; u1 = w.L if u1 is None else u1
    for a, b in sorted(gaps):
        if a > x + .05: solid(w, x, a, v0, v1, d - t, d)
        x = b
    if u1 > x + .05: solid(w, x, u1, v0, v1, d - t, d)


def skirts(P, top, col=CONCR, d=0.0):
    """Foundation wall round a closed outline, from Y_SKIRT up to top (a height, or a function of x, z)."""
    for a, b in zip(P, P[1:] + P[:1]):
        w = Wall(a, b); y = [top(*q) if callable(top) else top for q in (a, b)]; T("CONC", [w.p(0, Y_SKIRT, d), w.p(w.L, Y_SKIRT, d), w.p(w.L, y[1], d), w.p(0, y[0], d)], col, w.n)


def slab(x0, x1, z0, z1, y0, y1, fas, soffit=None, skip="", top="ROOF", tcol=WHITE):
    """Flat roof plate with a coloured fascia."""
    c, s = ((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2), (x1 - x0, y1 - y0, z1 - z0); box("PAINT", c, s, fas, skip="bt" + skip); box(top, c, s, tcol, skip="bnsew")
    if soffit: box(soffit[0], c, s, soffit[1], skip="tnsew")


def canopy(w, u0, u1, v, proj, rods=(), rise=1.7, col=BLACK, h=.20, under="CORR", back=0.0):
    """Steel canopy: channel frame, corrugated underside, tie rods up to square wall plates."""
    w.b("STEEL", u0, u1, v, v + h, back, proj, col); w.q("STEEL", u0, u1, v, v + h, proj - .05, mul(col, .7), back=True)
    T(under, [w.p(u0, v + .05, back), w.p(u1, v + .05, back), w.p(u1, v + .05, proj - .05), w.p(u0, v + .05, proj - .05)], mul(GALV, .9) if under == "CORR" else mul(col, .9), -UP, w.n)
    for u in rods: tube("STEEL", w.p(u, v + h, proj - .18), w.p(u, v + rise, back + .05), .018, .018, 3, col); w.q("STEEL", u - .09, u + .09, v + rise - .09, v + rise + .09, back + .04, col)


def shopfront(w, u0, u1, F, head, doors=(), base=.50, trans=None, pitch=1.9, frame=ALU, bulk="CONC", bcol=CONCR, leaf=None, name=None, swing=1):
    """Glazed shop window on a bulkhead with transoms; doors: (u0, u1) openings with the leaf standing open inside."""
    x, trans = u0, trans or F + 2.35; bar = lambda a, b, lo, hi, e, t=False: w.b("METAL", a, b, lo, hi, -.06, .04, frame, ends=e, top=t, bottom=t)
    for a, b in [*sorted(doors), (u1, u1)]:
        if a > x + .05:
            lo = min(F, *(walk(*w.xz(u)) for u in (x, a))) - .25; w.b(bulk, x, a, lo, F + base, -.12, .05, bcol, ends=True); glass(w.r(x, a, F + base, head, -.01), w.n)
            for v in (F + base + .035, trans, head - .04): bar(x, a, v - .035, v + .035, False, v == trans)
            n = max(1, round((a - x) / pitch))
            for i in range(n + 1): c = min(max(x + (a - x) * i / n, x + .03), a - .03); bar(c - .03, c + .03, F + base, head, True)
            solid(w, x, a, F - .30, head, -.14, .06); T("PLASTER", [w.p(x, F + base, -.12), w.p(a, F + base, -.12), w.p(a, F, -.12), w.p(x, F, -.12)], CREAM, -w.n)
        if b > a:
            bar(a, b, F + 2.20, F + 2.28, False); glass(w.r(a, b, F + 2.28, head, -.01), w.n); bar(a, b, head - .075, head, False); th = math.radians(78) * swing; hp = w.p(a if swing > 0 else b, 0, -.03); q = Wall((hp[0], hp[2]), tuple((hp + (b - a - .06) * (w.u * math.cos(th) * (1 if swing > 0 else -1) - w.n * abs(math.sin(th))))[[0, 2]])); L = q.L
            for s0, s1 in ((0, .09), (L - .09, L)): q.q("PAINT", s0, s1, F + .03, F + 2.18, .025, leaf or frame); q.q("PAINT", s0, s1, F + .03, F + 2.18, -.025, leaf or frame, back=True)
            for v0, v1 in ((F + .03, F + .30), (F + 2.06, F + 2.18)): q.q("PAINT", .09, L - .09, v0, v1, .025, leaf or frame); q.q("PAINT", .09, L - .09, v0, v1, -.025, leaf or frame, back=True)
            glass(q.r(.09, L - .09, F + .30, F + 2.06, 0), q.n); DOORS.append((name or "shop", w, a, b, F))
        x = b


def room(w, u0, u1, F, C, depth, back, floor_="PLANK", wall=CREAM, lamps=0, lamp="warm", drop=.75, sides=(True, True), ceil=WHITE, collide=True):
    """Lit interior: floor, ceiling, side walls, and a picture of the far wall."""
    T(floor_, [w.p(u0, F, 0), w.p(u1, F, 0), w.p(u1, F, -depth), w.p(u0, F, -depth)], WHITE, UP, w.u); T("CEIL", [w.p(u0, C, 0), w.p(u1, C, 0), w.p(u1, C, -depth), w.p(u0, C, -depth)], ceil, -UP, w.u)
    _, (_, _, pw, ph) = REGIONS[back]; n = max(1, round((u1 - u0) / ((C - F) * pw / ph)))
    for i in range(n): S(back, w.r(u0 + (u1 - u0) * i / n, u0 + (u1 - u0) * (i + 1) / n, F, C, -depth))
    for s, (u, o) in zip(sides, ((u0, w.u), (u1, -w.u))):
        if s: T("PLASTER", [w.p(u, F, 0), w.p(u, F, -depth), w.p(u, C, -depth), w.p(u, C, 0)], wall, o)
    for i in range(lamps):
        c = w.p(u0 + (u1 - u0) * (i + .5) / lamps, C - drop, -1.3 - .9 * (i % 2)); tube("PAINT", c, c + UP * drop, .016, 0, 3, BLACK); tube("PAINT", c - UP * .22, c, .17, .05, 5, WHITE, sw=lamp)
    if collide:
        c = w.p((u0 + u1) / 2, F - .15, -depth / 2); mark("FLOOR", c, np.c_[w.u, UP, w.n], (u1 - u0, .30, depth + .10)); solid(w, u0, u1, F, C, -depth - .1, -depth + .1); [solid(w, u - .1, u + .1, F, C, -depth, -.15) for u in (u0, u1)]


def counter(w, u0, u1, F, d, h=1.05, col=TANB, top=BLACK, front="WOOD"):
    w.b(front, u0, u1, F, F + h, d - .6, d, col, top=False); w.b("PAINT", u0 - .03, u1 + .03, F + h, F + h + .05, d - .62, d + .05, top); solid(w, u0, u1, F, F + h, d - .6, d, "PROP")


def blade(w, u, d0, d1, v0, v1, a, b, t=.14, edge=BLACK, shape=((0, 0), (1, 0), (1, 1), (0, 1)), arms=True):
    """Sign hung at right angles to wall w. shape: (out from the wall, up), anticlockwise. a faces back along the wall (-u), b along it."""
    at = lambda s, q: w.p(u + s * t / 2, v0 + (v1 - v0) * q[1], d0 + (d1 - d0) * q[0])
    for s, reg in ((-1, a), (1, b)):
        mat, (X, Y, W, H) = REGIONS[reg]; Q = [(q[0] if s < 0 else 1 - q[0], q[1], q) for q in shape]; Q = Q if s < 0 else Q[::-1]
        emit(mat, [at(s, q[2]) for q in Q], [((X + 1.5 + (W - 3) * q[0]) / N, 1 - (Y + H - 1.5 - (H - 3) * q[1]) / N) for q in Q], WHITE)
    for p, q in zip(shape, shape[1:] + shape[:1]): T("PAINT", [at(-1, p), at(1, p), at(1, q), at(-1, q)], edge, w.n * (q[1] - p[1]) * 1.0 + UP * (p[0] - q[0]))
    if arms:
        for k in (.25, .75): v = v0 + (v1 - v0) * k; tube("STEEL", w.p(u, v, 0), w.p(u, v, d0 + .03), .03, .03, 4, edge)


def railing(w, u0, u1, v, d, h=1.05, step=.42, mesh=0, col=BLACK):
    """Steel balcony rail: flat top bar, bottom bar, pickets; mesh: number of extra horizontal wires."""
    w.b("STEEL", u0, u1, v + h - .05, v + h, d - .05, d, col, ends=False, bottom=True); w.b("STEEL", u0, u1, v + .08, v + .11, d - .035, d - .01, col, ends=False, top=False)
    n = max(1, round((u1 - u0) / step))
    for i in range(n + 1): u = min(max(u0 + (u1 - u0) * i / n, u0 + .02), u1 - .02); w.q("STEEL", u - .014, u + .014, v + .11, v + h - .05, d - .01, col)
    for i in range(mesh): y = v + .11 + (h - .16) * (i + 1) / (mesh + 1); w.q("STEEL", u0, u1, y - .007, y + .007, d - .012, col)


def balcony(w, u0, u1, L, top, depth, wall, col, mesh=0, step=.42, lamp=True, head=None):
    """Recessed balcony behind a hole in wall w: side walls, dark soffit with a downlight, sliding door, steel rail."""
    h = (u0, u1, L, top); w.reveal(wall, h, depth, col, sill=False, head=False); T("PAINT", [w.p(u0, top, 0), w.p(u1, top, 0), w.p(u1, top, -depth), w.p(u0, top, -depth)], mul(CHAR, .8), -UP); T("FLAG", [w.p(u0, L, 0), w.p(u1, L, 0), w.p(u1, L, -depth), w.p(u0, L, -depth)], GREY, UP)
    c, dw = (u0 + u1) / 2, min(2.4, u1 - u0 - .5); g = (c - dw / 2, c + dw / 2, L + .05, L + 2.40); w.skin(wall, u0, u1, L, top, [g], -depth, col); S(pick("BD"), w.r(*g, -depth - .0)); w.b("PAINT", c - .03, c + .03, g[2], g[3], -depth, -depth + .04, FRAME, top=False)
    railing(w, u0, u1, L, -.04, step=step, mesh=mesh)
    if lamp: E("warm", [w.p(c + .11 * math.cos(t), top - .01, -depth / 2 + .11 * math.sin(t)) for t in np.arange(6) * math.pi / 3], -UP)


def downlights(w, us, v, d, r=.10):
    for u in us: E("warm", [w.p(u + r * math.cos(t), v - .008, d + r * math.sin(t)) for t in np.arange(6) * math.pi / 3], -UP)


def soffit(w, u0, u1, v, d0, d1, name="PAINT", col=GREY): T(name, [w.p(u0, v, d0), w.p(u1, v, d0), w.p(u1, v, d1), w.p(u0, v, d1)], col, -UP, w.u)


def unit_ac(x, z, y, k=1.0, yaw=0.0):
    """Rooftop condenser."""
    c = V(x, y + .42 * k, z); R = rot_y(yaw); box("PAINT", c, (.85 * k, .84 * k, .85 * k), GALV, yaw, "bns"); h = .425 * k
    for s in (-1, 1): S("COND", [c + R @ V(s * a * h, b * h, s * h) for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))])
    S("FAN", [c + R @ V(a * h * .9, h + .006, b * h * .9) for a, b in ((-1, 1), (1, 1), (1, -1), (-1, -1))])


# ------------------------------------------------------------------------------------------------ street furniture
def chair(x, z, y, yaw, col):
    """Outdoor chair: seat, back, four splayed legs."""
    R = rot_y(yaw); q = lambda a, b, c: V(x, y, z) + R @ V(a, b, c); box("PAINT", q(0, .45, 0), (.42, .035, .42), col, yaw); B = [q(-.20, .54, -.20), q(.20, .54, -.20), q(.19, .86, -.26), q(-.19, .86, -.26)]
    for o in (-1, 1): T("PAINT", B, col, R @ V(0, 0, o))
    for a, b in ((-1, -1), (1, -1), (-1, 1), (1, 1)): tube("PAINT", q(a * .17, .55 if b < 0 else .44, b * .19), q(a * .21, 0, b * .22), .024, 0, 3, col)


def table(x, z, y, col, r=.36, square=False):
    n = 4 if square else 7; ring = lambda v: [V(x + r * math.cos(2 * math.pi * (i + .5) / n), y + v, z + r * math.sin(2 * math.pi * (i + .5) / n)) for i in range(n)]; A, B = ring(.70), ring(.74); T("PAINT", B, col, UP)
    for i in range(n): j = (i + 1) % n; T("PAINT", [A[i], A[j], B[j], B[i]], col, A[i] + A[j] - 2 * V(x, y + .70, z))
    tube("PAINT", (x, y + .02, z), (x, y + .71, z), .03, .03, 3, BLACK); box("PAINT", (x, y + .015, z), (.42, .03, .42), BLACK, skip="bnsew")


def cafe_set(x, z, col, yaw=0.0, n=2, tcol=None, y=None, square=False):
    """Table with n chairs around it, and one collider for the lot."""
    y = walk(x, z) + .012 if y is None else y; table(x, z, y, tcol or col, square=square)
    for i in range(n): a = yaw + i * 2 * math.pi / n; chair(x + .62 * math.sin(a), z + .62 * math.cos(a), y, a + math.pi, col)
    mark("PROP", (x, y + .45, z), rot_y(yaw), (.9, .9, 1.7)); return y


def staple(x, z, yaw, col=RACK):
    """Portland's blue staple rack with white bands."""
    y = walk(x, z); d = rot_y(yaw) @ V(0, 0, .34); c = V(x, y, z); P = [c - d, c - d + UP * .84, c + d + UP * .84, c + d]
    for a, b in zip(P, P[1:]): tube("PAINT", a, b, .03, .03, 3, col)
    for s in (-1, 1): tube("PAINT", c + s * d + UP * .52, c + s * d + UP * .66, .036, .036, 3, LAPW)
    mark("PROP", c + UP * .42, rot_y(yaw), (.10, .84, .76))


def pot(x, z, r=.26, h=.45, leaf=.55, col=TERRA, y=None, tall=False):
    """Planter pot with a bushy or upright plant."""
    y = walk(x, z) + .012 if y is None else y; tube("PAINT", (x, y, z), (x, y + h, z), r * .72, r, 7, col); T("SOIL", [(x + .9 * r * math.cos(t), y + h - .03, z + .9 * r * math.sin(t)) for t in np.arange(7) * 2 * math.pi / 7], WHITE, UP); bush(x, y + h - .04, z, leaf * (.55 if tall else .8), leaf * (1.9 if tall else 1.15), 5); mark("PROP", (x, y + (h + leaf) / 2, z), None, (2 * r, h + leaf, 2 * r))


def bush(x, y, z, r, h, n=6):
    """Low faceted foliage mass."""
    P = [(0, .02, .55), (1, .42, 1.0), (0, .80, .72)]; rings = [[V(x + r * k * (.88 + .2 * RNG.random()) * math.cos(2 * math.pi * (i + .5 * o) / n), y + h * v, z + r * k * (.88 + .2 * RNG.random()) * math.sin(2 * math.pi * (i + .5 * o) / n)) for i in range(n)] for o, v, k in P]; tip = V(x, y + h, z); k = RNG.uniform(.8, 1.1)
    for A, B in zip(rings, rings[1:]):
        for i in range(n): T("LEAF", [A[i], A[(i + 1) % n], B[(i + 1) % n], B[i]][:3], mul(WHITE, k * .85), A[i] - V(x, A[i][1], z)); T("LEAF", [A[i], B[(i + 1) % n], B[i]], mul(WHITE, k), A[i] - V(x, A[i][1], z))
    for i in range(n): T("LEAF", [rings[2][i], rings[2][(i + 1) % n], tip], mul(WHITE, k * 1.1), UP)


def trough(x0, x1, z, w=.45, h=.5, col=CHAR, leaf=.5, n=3):
    """Long planter box with a row of plants."""
    y = walk((x0 + x1) / 2, z) + .012; box("PAINT", ((x0 + x1) / 2, y + h / 2, z), (x1 - x0, h, w), col, skip="bt"); box("SOIL", ((x0 + x1) / 2, y + h / 2 - .02, z), (x1 - x0, h, w), skip="bnsew")
    for i in range(n): bush(x0 + (x1 - x0) * (i + .5) / n, y + h - .05, z, min(.34, (x1 - x0) / n * .62), leaf * RNG.uniform(.85, 1.2), 5)
    mark("PROP", ((x0 + x1) / 2, y + h / 2 + .15, z), None, (x1 - x0, h + .3, w))


def aframe(x, z, yaw, reg):
    y = walk(x, z) + .012; R = rot_y(yaw); q = lambda a, b, c: V(x, y, z) + R @ V(a, b, c)
    for s in (-1, 1): S(reg, [q(-s * -.30 * -1, 0, s * .26), q(s * .30, 0, s * .26), q(s * .30, .98, s * .03), q(-s * .30, .98, s * .03)])
    for s in (-1, 1): T("PAINT", [q(s * .30, 0, -.26), q(s * .30, 0, .26), q(s * .30, .98, .0)], BLACK, R @ V(s, 0, 0))
    mark("PROP", q(0, .5, 0), R, (.62, 1.0, .5))


def bench(x, z, yaw, L=1.6, col=TANB, leg=BLACK):
    y = walk(x, z) + .012; R = rot_y(yaw); q = lambda a, b, c: V(x, y, z) + R @ V(a, b, c)
    for k in (-.11, .11): box("WOOD", q(0, .45, k), (L, .05, .19), col, yaw)
    for s in (-1, 1): box("PAINT", q(s * (L / 2 - .15), .215, 0), (.05, .43, .40), leg, yaw, "b")
    mark("PROP", q(0, .24, 0), R, (L, .48, .44))


# ------------------------------------------------------------------------------------------------ A: 3150 SE Division, D Street Village
A2, A3, A4, AR, AT = 45.95, 49.00, 52.05, 54.95, 55.55  # floors 2-4, soffit of the roof plates, top of the fascia
AG = 45.60                                              # underside of the second floor
AZ, AZW, AZN = 656.84, 657.95, 658.10                   # survey line that the bays reach; the lap walls behind it; the notches
AXW, AXE = -874.00, -811.35                             # main wall planes on 31st and 32nd


def build_a():
    global OBJ
    OBJ = "DivCrossing_Village3150"; PHASE[0] = A2 + .62
    lap, ced, slate, grey, blue, gold = ("LAP", LAPW), ("CEDAR", WHITE), ("LAP", SLATEL), ("PANEL", SLATE), ("PANEL", BLUE), ("PANEL", GOLD)
    side = [(.60, "W1")]; path = [((AXE, AZW), None, ())]; go = lambda x, z, sk, *cols: path.append(((x, z), sk, cols))
    go(-816.5, AZW, ced, (1.30, "W2"), (3.75, "W3")); go(-821.5, AZW, lap, (1.35, "W1"), (3.65, "W1")); go(-826.0, AZW, slate, (.85, "W1"), (2.95, "W3"))
    go(-826.0, AZ, gold); go(-829.75, AZ, gold, (1.87, "W3")); go(-829.75, AZN, gold, *side)
    for a, b in ((-833.4, -836.0), (-839.6, -842.2), (-845.9, -848.5), (-852.1, -854.7)): go(a, AZN, ced, (1.8, "W1")); go(a, AZ, grey); go(b, AZ, grey, (1.3, "W3")); go(b, AZN, grey, *side)
    go(-858.35, AZN, ced, (1.8, "W1")); go(-858.35, AZ, blue); go(-862.3, AZ, blue, (1.97, "W3")); go(-862.3, AZW, blue, (.55, "W1"))
    go(-868.2, AZW, lap, (1.5, "W1"), (4.2, "W1")); go(AXW, AZW, ced, (.95, "W1"), (3.95, "W3"))
    go(AXW, 660.8, ced, (1.5, "W3")); go(AXW, 664.0, lap, (1.6, "W2")); go(-875.15, 664.0, blue, (.57, "W1")); go(-875.15, 668.2, blue, (2.1, "W3")); go(AXW, 668.2, blue)
    go(AXW, 672.9, lap, (2.9, "W1")); go(-875.15, 672.9, gold, (.57, "W1")); go(-875.15, 677.0, gold, (2.05, "W3")); go(AXW, 677.0, gold); go(AXW, 679.7, ced, (1.35, "W2"))
    go(-861.22, 679.7, lap, (2.6, "W2"), (6.4, "W2"), (10.2, "W2")); go(-861.22, 677.15, slate); mid = [(2.7 + 4.87 * i, "W2") for i in range(7)]; go(-826.61, 677.15, lap, *mid); go(-826.61, 679.95, slate)
    go(AXE, 679.95, lap, (2.6, "W2"), (7.6, "W2"), (12.6, "W2")); go(AXE, 677.0, ced, (1.5, "W2")); go(-810.32, 677.0, gold); go(-810.32, 673.0, gold, (2.0, "W3")); go(AXE, 673.0, gold, (.5, "W1")); go(AXE, 666.5, lap, (1.6, "W1"), (4.4, "W2")); go(AXE, 661.8, slate, (2.3, "W2")); go(AXE, AZW, ced, (1.95, "W3"))
    for (p, _, _), (q, sk, cols) in zip(path, path[1:]):
        w = Wall(p, q); rear = w.n[2] > .5; corner = sk is ced and (AXW in (p[0], q[0])) and p[1] < 662
        face(w, sk[0], sk[1], cols, AG, AR, (A2, A3, A4), over=lap if corner else None, bars=not rear); wallbox(w, AG, AT)
    # undersides of the bays, and of the storeys carried over the parking court
    for a, b in ((-829.75, -826.0), (-836.0, -833.4), (-842.2, -839.6), (-848.5, -845.9), (-854.7, -852.1), (-862.3, -858.35)): box("PAINT", ((a + b) / 2, AG + .5, (AZ + AZN + .05) / 2), (b - a, 1, AZN + .05 - AZ), GREY, skip="tnsew")
    box("PAINT", (-874.57, AG + .5, 666.1), (1.15, 1, 4.2), BLUE, skip="tnsew"); box("PAINT", (-874.57, AG + .5, 674.95), (1.15, 1, 4.1), GOLD, skip="tnsew"); box("PAINT", (-810.83, AG + .5, 675.0), (1.03, 1, 4.0), GOLD, skip="tnsew")
    box("PANEL", ((AXW + AXE) / 2, AG + .5, 673.1), (AXE - AXW, 1, 8.1), LAPW, skip="tnsew"); box("PANEL", (-867.6, AG + .5, 678.42), (12.78, 1, 2.55), LAPW, skip="tnsew"); box("PANEL", (-818.98, AG + .5, 678.55), (15.26, 1, 2.8), LAPW, skip="tnsew")
    for x in (-868, -856, -844, -832, -818): downlights(Wall((x, 673), (x + 1, 673)), (0,), AG, 0, .16)
    ground_a(); roof_a()


def ground_a():
    w = Wall((AXE - .15, 658.15), (AXW + .10, 658.15)); U = lambda x: w.o[0] - x; head = AG - .75; depth = 10.6; zb = 658.15 + depth
    # name, west and east ends, door (centre), window picture behind, lamps
    shops = (("Wallflower Coffee", -821.4, AXE - .15, -818.9, "CAFE", 3), ("3150 lobby", -829.6, -821.8, -824.2, "LOBBY", 2), ("3130 Adorn", -843.6, -833.6, -838.6, "BOUTIQUE", 3), ("3120 salon", -851.6, -844.0, -847.6, "SALON", 3), ("3110 shop", -858.4, -852.0, -853.6, "GALLERY", 2), ("3100 Zahara", AXW + .10, -858.8, -861.2, "BOUTIQUE", 4))
    for n, a, b, dx, pic, k in shops:
        F = walk(dx, 657.4) + .01; u0, u1, dc = U(b), U(a), U(dx); shopfront(w, u0, u1, F, head, [(dc - .52, dc + .52)], name=n, pitch=2.0); room(w, u0, u1, F, head + .05, depth, pic, "POLISH" if "lobby" in n else "PLANK", lamps=k, wall=CREAM if k != 3 else LAPW, sides=("Wallflower" not in n, "Zahara" not in n))
    for a, b in ((-821.8, -821.4), (-833.6, -829.6), (-844.0, -843.6), (-852.0, -851.6), (-858.8, -858.4)):                                                    # concrete piers between the shops
        w.b("CONC", U(b), U(a), walk(a, 658) - .3, head, -.15, .10, CONCR, top=False); solid(w, U(b), U(a), walk(a, 658) - .3, head, -.3, .1)
    S("METER", w.r(U(-831.2), U(-832.3), walk(-832, 658) + .6, walk(-832, 658) + 1.7, .11)); u = U(-830.5); w.b("PAINT", u - .48, u + .48, walk(-830.5, 658), walk(-830.5, 658) + 2.15, .10, .14, GREY)
    w.b("CEDAR", 0, w.L, head, AG + .02, -.05, .03, mul(TANB, 1.25), top=False, bottom=True); tread(w, 0, w.L, 0, 1.75)
    u0, u1 = U(-821.3), U(-829.75); w.b("PAINT", u0, u1, AG - .60, AG + .30, .03, 1.45, GOLD, bottom=True); word(w, "3150", (u0 + 1.55), AG - .42, .48, "warm", GALV, .07, 1.47, "sans", 1, tol=.03); downlights(w, (u0 + 2.2, u0 + 6.0), AG - .60, .8)
    canopy(w, 0, u0 - .1, AG - .55, 2.2, [1.2, 4.2, 7.6]); canopy(w, U(-858.5), w.L, AG - .55, 2.2, [U(-862.9), U(-866.0), U(-869.2), U(-872.4)])
    for a, b in ((-843.5, -834.0), (-858.0, -844.2)): canopy(w, U(b), U(a), AG - .62, 1.1, [], h=.16)
    # corners: shop glass turns on to 31st and 32nd for ten metres
    for q, F, n in ((Wall((AXW + .10, 658.15), (AXW + .10, 667.6)), walk(-861.2, 657.4) + .01, "w"), (Wall((AXE - .15, 667.6), (AXE - .15, 658.15)), walk(-818.9, 657.4) + .01, "e")):
        shopfront(q, .30 if n == "w" else 0, q.L - (0 if n == "w" else .30), F, head, pitch=2.3); a, b = (0, .30) if n == "w" else (q.L - .30, q.L); q.b("CONC", a, b, F - .5, head, -.3, .06, CONCR, top=False); q.b("CEDAR", 0, q.L, head, AG + .02, -.05, .03, mul(TANB, 1.25), top=False)
        canopy(q, 0 if n == "e" else -2.2, q.L + (2.2 if n == "e" else 0), AG - .55, 1.35 if n == "w" else 1.15, [2.6, 6.2])
    for x, a, b in ((AXW + .10, 667.6, zb), (AXE - .15, 667.6, zb)): q = Wall((x, a), (x, b)) if x < -850 else Wall((x, b), (x, a)); q.q("CONC", 0, q.L, walk(x, a) - .6, AG, 0, CONCR); q.q("PLASTER", 0, q.L, walk(x, a) - .1, head + .05, -.1, CREAM, back=True); wallbox(q, walk(x, a) - .6, AG)
    q = Wall((AXW + .10, zb), (AXE - .15, zb)); q.q("CONC", 0, q.L, 40.4, AG, 0, CONCR); wallbox(q, 40.5, AG)
    for x in (-850.0, -834.5, -820.5): u = x - q.o[0]; y = dem(x, zb) + .06; q.b("PAINT", u - .48, u + .48, y, y + 2.1, 0, .05, GREY); S("EXIT", q.r(u - .2, u + .2, y + 2.2, y + 2.4, .03))
    # open parking court under the upper storeys: columns on the photographed 31st Ave side, mirrored to 32nd
    X = np.linspace(AXW + .2, AXE - .2, 9); Z = (zb, 673.0, 677.0)
    for a, b in zip(X, X[1:]):
        for c, d in zip(Z, Z[1:]): T("ASPH", [(a, dem(a, d) + .05, d), (b, dem(b, d) + .05, d), (b, dem(b, c) + .05, c), (a, dem(a, c) + .05, c)], WHITE, UP)
    cols = [(x, 676.7) for x in np.linspace(-859.5, -828.5, 6)] + [(AXW + .25, 671.0), (AXW + .25, 675.2), (AXW + .25, 679.35), (-867.8, 679.35), (-861.5, 679.35), (AXE - .25, 671.4), (AXE - .25, 675.2), (AXE - .25, 679.6), (-818.9, 679.6), (-826.3, 679.6)]
    for x, z in cols: y = dem(x, z); box("CONC", (x, (y - .3 + AG) / 2, z), (.42, AG - y + .3, .42), CONCR, skip="bt"); mark("POLE", (x, y, z), None, (2.3, AG - y, 2.3))
    skirts([(AXE - .15, 658.10), (AXW + .10, 658.10), (AXW + .10, zb - .02), (AXE - .15, zb - .02)], lambda x, z: dem(x, z) + .20)
    # shop fittings near the glass
    F = walk(-818.9, 657.4) + .01; counter(w, U(-813.2), U(-812.0) + 3.6, F, -6.6, col=srgb(150, 110, 76)); [cafe_set(x, 660.9 + .9 * (i % 2), srgb(120, 78, 50), .8 * i, 2, TANB, F) for i, x in enumerate((-813.6, -816.1))]
    F = walk(-861.2, 657.4) + .01
    for x, z, c in ((-872.0, 659.9, PLUM), (-869.2, 659.8, GOLD), (-866.0, 659.9, TEALD), (-872.1, 664.0, BURG)): tube("PAINT", (x, F, z), (x, F + .8, z), .05, .05, 3, BLACK); tube("STUCCO" if c is GOLD else "PAINT", (x, F + .75, z), (x, F + 1.55, z), .24, .17, 5, c, cap=True); tube("PAINT", (x, F + 1.55, z), (x, F + 1.72, z), .05, .04, 4, TANB)
    for x0, x1, z, c in ((-871.4, -869.6, 662.4, TANB), (-864.4, -862.6, 661.6, TANB)): box("WOOD", ((x0 + x1) / 2, F + .40, z), (x1 - x0, .80, .8), c); [box("PAINT", (x0 + .35 + .62 * i, F + .88, z), (.42, .16, .5), k, skip="bs") for i, k in enumerate((BURG, CREAM, TEALD, PLUM, GOLD)[:int((x1 - x0) / .62)])]; mark("PROP", ((x0 + x1) / 2, F + .5, z), None, (x1 - x0, 1, .8))
    # signs
    n = Wall((AXE, AZW), (AXW, AZW)); dst = [(0, .10), (.50, .10), (.50, .07), (.66, .0), (1, .045), (1, .78), (.94, .82), (.80, .82), (.74, .93), (.54, 1), (.34, .93), (.24, .80), (.06, .78), (0, .74)]
    blade(n, AXE + 821.5, .32, 2.02, A2 + 1.55, A2 + 4.65, "DST_A", "DST_B", .26, BLACK, tuple(dst)); blade(w, U(-820.9), .55, 1.35, head - .95, head - .15, "WALLF", "WALLF", .05, GALV, arms=False); [tube("STEEL", w.p(U(-820.9), head - .15, d), w.p(U(-820.9), AG - .52, d), .012, .012, 3, BLACK) for d in (.7, 1.2)]
    S("POST0", w.r(U(-869.6), U(-870.2), F + .9, F + 1.8, .02)); S("POST1", w.r(U(-849.2), U(-849.8), F + .95, F + 1.85, .02)); S("POST2", w.r(U(-856.2), U(-856.8), F + .95, F + 1.85, .02)); S("POST3", w.r(U(-835.2), U(-835.8), F + 1.1, F + 2.0, .02))


def roof_a():
    b = ("PANEL", mul(SLATE, .8)); mid = mul(SLATE, 1.05)
    slab(-875.15, -858.35, AZ, 669.27, AR, AT, BLUE, ("PANEL", srgb(70, 92, 124))); slab(-875.17, -861.22, 672.9, 679.9, AR, AT, GOLD, ("CEDAR", WHITE)); slab(-874.1, -861.22, 669.27, 672.9, AR, AT - .1, LAPW, skip="nse"); slab(-861.22, -858.35, 669.27, 677.25, AR, AT - .1, LAPW, skip="nw")
    slab(-858.35, -829.75, AZN - .05, 677.25, AR, AT - .12, mid, b, skip="ew"); [slab(a, c, AZ - .02, AZN - .05, AR, AT - .12, mid, skip="s") for a, c in ((-836.0, -833.4), (-842.2, -839.6), (-848.5, -845.9), (-854.7, -852.1))]
    slab(-829.75, -810.3, AZ, 674.3, AR, AT, GOLD, ("CEDAR", WHITE)); slab(-829.75, -826.61, 674.3, 677.25, AR, AT - .1, LAPW, skip="ne"); slab(-826.61, -810.3, 674.3, 680.05, AR, AT - .1, LAPW, b, skip="n")
    y = AT - .1
    for i in range(6): unit_ac(-851.9 + 6.05 * i, 665.9, y)
    for x, z in ((-869.3, 664.4), (-868.2, 664.4), (-869.3, 675.6), (-817.3, 664.3), (-816.2, 664.3), (-817.0, 674.9)): unit_ac(x, z, y + (.1 if z < 674 else 0))
    box("PANEL", (-825.3, y + 1.35, 671.6), (4.1, 2.7, 3.0), LAPW); box("ROOF", (-825.3, y + 2.66, 671.6), (4.3, .14, 3.2)); box("PAINT", (-823.2, y + 1.0, 671.6), (.06, 2.0, .9), GREY); box("PAINT", (-863.0, y + .35, 672.0), (2.0, .7, 3.6), GALV); box("PAINT", (-863.0, y + .74, 672.0), (1.6, .1, 3.2), srgb(190, 208, 216))
    mark("BOX", (-825.3, y + 1.35, 671.6), None, (4.1, 2.7, 3.0)); floor(-875.1, -810.3, AZ, 677.2, AT); floor(-875.1, -861.2, 677.2, 679.9, AT); floor(-826.6, -810.3, 677.2, 680.0, AT - .1)


# ------------------------------------------------------------------------------------------------ B: 3121, ribbed metal apartments over Coral Story
def build_b():
    global OBJ
    OBJ = "DivCrossing_Metal3121"; xw, xe, zf, zg, zr = -846.02, -831.15, 638.86, 637.60, 616.15; F = walk(-838.6, 638.4) + .01; L = [F + 3.75, F + 6.75, F + 9.75]; yb, yr, yt = L[0] - .55, L[2] + 2.90, L[2] + 3.35; PHASE[0] = L[0]
    w = Wall((xw, zf), (xe, zf)); bal = [(1.15, 6.55), (8.30, 13.70)]; H = [(a, b, l, l + 2.55) for l in L for a, b in bal]
    w.q("PANEL", 0, w.L, yb, L[0] - .12, 0, LAPW); w.skin("RIB", 0, w.L, L[0] - .12, yt, H, col=RIBM)
    for l in L:
        for a, b in bal: balcony(w, a, b, l, l + 2.55, 1.35, "PANEL", CHAR, step=.45); floor(xw + a, xw + b, zf - 1.35, zf, l)
    e = Wall((xe, zf), (xe, zr)); west = Wall((xw, zr), (xw, zf)); n = Wall((xe, zr), (xw, zr))
    e.q("RIB", 0, 1.35, yb, yt, 0, RIBM); west.q("RIB", west.L - 1.35, west.L, yb, yt, 0, RIBM); e.q("LAP", 1.35, e.L, yb, yt, 0, LAPW); west.q("LAP", 0, west.L - 1.35, yb, yt, 0, LAPW)
    e.q("LAP", zf - zg, e.L, F - .6, yb, 0, LAPW); west.q("LAP", 0, west.L - (zf - zg), F - .6, yb, 0, LAPW)
    PHASE[0] = L[0] + .72; cols = [(2.2, "W2"), (5.7, "W2"), (9.2, "W2"), (12.7, "W2")]; face(n, "LAP", LAPW, cols, F - .6, yt, L, bars=False); u = 7.4; n.b("PAINT", u - .5, u + .5, F, F + 2.1, 0, .05, GREY); wallbox(n, F - .6, yt)
    g = Wall((xw, zg), (xe, zg)); head = yb - .30; shopfront(g, .45, 10.4, F, head, [(6.9, 7.95)], name="3121 Coral Story", frame=BLACK, pitch=2.0, base=.30, bulk="PANEL", bcol=LAPW); room(g, .45, 10.4, F, head, 9.5, "SPA", "POLISH", lamps=3, wall=srgb(236, 214, 200))
    shopfront(g, 11.0, 14.4, F, head, [(12.3, 13.35)], name="3121 apartments", frame=BLACK, base=.30, bulk="PANEL", bcol=LAPW); room(g, 11.0, 14.4, F, head, 6.0, "LOBBY", "POLISH", lamps=1)
    for a, b in ((0, .45), (10.4, 11.0), (14.4, g.L)): g.b("PANEL", a, b, F - .5, head, -.2, .04, LAPW, top=False); solid(g, a, b, F - .5, head, -.3, .05)
    g.b("PANEL", 0, g.L, head, yb + .02, -.1, .04, LAPW, top=False, bottom=True); soffit(g, 0, g.L, yb, .0, zf - zg, "PANEL", mul(CHAR, 1.1)); downlights(g, (2.0, 5.2, 8.4, 12.8), yb, .65); tread(g, 0, g.L, 0, 1.55)
    skirts([(xw, zr), (xw, zg), (xe, zg), (xe, zr)], lambda x, z: F - .05 if z > 630 else max(F - .05, dem(x, z) + .15)); wallbox(e, yb, yt); wallbox(west, yb, yt); wallbox(e, F - .6, yb, u0=zf - zg); wallbox(west, F - .6, yb, u1=west.L - (zf - zg)); wallbox(w, yb, L[0], t=.3); [solid(w, a, b, L[0], yt, -.25, 0) for a, b in ((0, 1.15), (6.55, 8.30), (13.70, w.L))]; [solid(w, a, b, l, l + 1.05, -.12, 0) for l in L for a, b in bal]
    Y = yt - .35; T("ROOF", [(xw, Y, zf), (xe, Y, zf), (xe, Y, zr), (xw, Y, zr)], WHITE, UP); floor(xw, xe, zr, zf, Y)
    for q in (w, e, n, west): q.b("STEEL", -.02, q.L + .02, yt - .02, yt + .06, -.22, .04, GALV if q is not w else CHAR); q.q("ROOF", .2, q.L - .2, Y, yt, -.22, back=True)
    w.b("PAINT", 1.0, w.L - 1.4, Y, Y + .32, -1.25, -.95, GALV); box("PANEL", (-838.3, Y + 1.25, 624.9), (3.0, 2.5, 2.6), LAPW); box("ROOF", (-838.3, Y + 2.46, 624.9), (3.2, .14, 2.8)); mark("BOX", (-838.3, Y + 1.25, 624.9), None, (3.0, 2.5, 2.6))
    for x in (-845.2, -833.0): box("PAINT", (x, Y + .22, 626.9), (.75, .44, 2.6), srgb(186, 206, 214))
    for x, z in ((-842.4, 623.0), (-840.9, 623.0), (-843.6, 631.8), (-834.9, 632.2)): unit_ac(x, z, Y)
    cs = ((0, .10), (.34, .10), (.44, .17), (.56, .06), (.66, .10), (1, .10), (1, 1), (0, 1)); blade(w, 9.6, .30, 1.40, yb + .05 - .9, yb + .35, "CORAL", "CORAL", .16, ORANGE, cs); [tube("STEEL", w.p(9.6, v, .0), w.p(9.6, v, .33), .035, .035, 4, ORANGE) for v in (yb + .05, yb + .25)]


# ------------------------------------------------------------------------------------------------ C: 3131, Oma's Hideaway
def build_c():
    global OBJ
    OBJ = "DivCrossing_Omas3131"; xw, xe, zf, zr = -830.93, -816.78, 638.88, 626.10; w = Wall((xw, zf), (xe, zf)); F = walk(-823.4, 639.3) + .01; PHASE[0] = F - .2; yp, yq, head = F + 4.25, F + 3.60, F + 2.80; d0, d1 = 7.05, 8.10; lip = srgb(72, 168, 168)
    for a, b in ((0, .50), (13.65, w.L)): w.b("CMU", a, b, F - .4, head + .10, -.25, 0, TEAL, top=False); solid(w, a, b, F - .4, head, -.3, .02)
    w.q("CMU", 0, w.L, head + .10, yp, 0, TEAL); shopfront(w, .50, 13.65, F, head + .10, [(d0, d1)], base=.62, trans=F + 2.28, frame=BLACK, bulk="ROMAN", bcol=TANB, leaf=BLACK, name="3131 Oma's Hideaway", pitch=1.9); wallbox(w, head, yp)
    room(w, .25, w.L - .25, F, F + 3.20, 9.5, "OMA", "DARK", wall=srgb(40, 78, 84), lamps=6, lamp="orange", drop=.95, ceil=srgb(60, 54, 58), sides=(True, False)); counter(w, 1.4, 5.4, F, -5.8, col=srgb(52, 104, 108)); [cafe_set(xw + u, 636.9, srgb(60, 44, 40), math.pi / 2, 2, srgb(120, 66, 40), F) for u in (1.9, 4.2, 10.0, 12.2)]
    e = Wall((xe, zf), (xe, zr)); h = (.95, 4.75, F + .72, F + 2.95); T("CMU", [e.p(0, yq, 0), e.p(e.L, yq, 0), e.p(0, yp, 0)], TEAL, e.n); e.skin("CMU", 0, e.L, F - .4, yq, [h], col=TEAL); e.reveal("PAINT", h, .14, BLACK); glass(e.r(*h, -.10), e.n); e.b("PAINT", 2.82, 2.90, h[2], h[3], -.12, -.02, BLACK); [e.b("PAINT", h[0], h[1], v, v + .07, -.12, -.02, BLACK, ends=False, bottom=True) for v in (h[2], h[3] - .07)]; wallbox(e, F - .4, yp)
    e.skin("PLASTER", .05, 9.5, F, F + 3.2, [h], -.24, srgb(40, 78, 84), back=True)
    k = Wall((xw, zr), (xw, zf)); T("CMU", [k.p(0, F - .4, 0), k.p(k.L, F - .4, 0), k.p(k.L, yp, 0), k.p(0, yq, 0)], TEAL, k.n); wallbox(k, F - .4, yp); n = Wall((xe, zr), (xw, zr)); n.q("CMU", 0, n.L, F - .5, yq, 0, TEAL); wallbox(n, F - .5, yq)
    R = [(xw, yp - .35, zf), (xe, yp - .35, zf), (xe, yq - .15, zr), (xw, yq - .15, zr)]; T("ROOF", R, WHITE, UP); slope([V(*p) for p in R]); w.b("STEEL", -.04, w.L + .04, yp - .02, yp + .10, -.24, .05, BLACK); w.q("CMU", 0, w.L, yp - .35, yp, -.22, TEAL, back=True)
    for q, a, b in ((e, yp, yq), (k, yq, yp)): T("STEEL", [q.p(0, a - .08, .03), q.p(q.L, b - .08, .03), q.p(q.L, b + .08, .03), q.p(0, a + .08, .03)], BLACK, q.n); T("STEEL", [q.p(0, a + .08, .03), q.p(q.L, b + .08, .03), q.p(q.L, b + .08, -.24), q.p(0, a + .08, -.24)], BLACK, UP); T("PAINT", [q.p(0, a - .35, -.22), q.p(q.L, b - .15, -.22), q.p(q.L, b + .08, -.22), q.p(0, a + .08, -.22)], LAPW, -q.n)
    for x, z in ((-828.6, 631.2), (-824.9, 631.0), (-822.8, 631.0)): unit_ac(x, z, F + 3.62)
    box("METAL", (-826.6, F + 3.95, 631.6), (.5, .5, 5.6), GALV); box("METAL", (-825.2, F + 3.95, 629.0), (2.6, .5, .5), GALV)
    c = head + .16; canopy(w, .05, w.L + .30, c, 1.75, [.5 + 1.88 * i for i in range(8)], rise=1.05, h=.14)
    for s in (0, 1): w.q("BOARD", .05, w.L + .30, c - .24, c + .01, 1.76 + .004 * s, PURPLE, back=not s)
    Q = Wall(w.xz(w.L + .30, 1.76), w.xz(w.L + .30, 0)); Q.q("BOARD", 0, Q.L, c - .24, c + .01, .004, PURPLE)
    blade(w, 7.1, .95, 3.05 - .9, yp - .78, yp + .02, "OMAS", "OMAS", .30, BLACK); blade(w, 7.1, .25, 1.35, yp + .22, yp + 1.32, "OMADISC", "OMADISC", .22, BLACK, tuple((.5 + .5 * math.cos(t), .5 + .5 * math.sin(t)) for t in np.arange(12) * math.pi / 6), arms=False); w.b("STEEL", 7.0, 7.2, yp - .9, yp + 1.75, .06, .24, BLACK)
    S("N3131", w.r(7.2, 7.9, F + 2.42, F + 2.70, .05)); S("METER", e.r(8.2, 9.3, F + .8, F + 1.9, .03)); e.b("PAINT", 2.7, 3.0, F + 3.25, F + 3.38, 0, .22, BLACK, bottom=True); downlights(e, (2.85,), F + 3.25, .12, .07)
    # covered patio behind: corrugated roofs on posts, cedar fence on 32nd
    zq = 616.75; y = max(dem(a, b) for a in np.linspace(xw, xe, 8) for b in np.linspace(zq, zr, 6)) + .06; T("FELT", [(-822.95, y, zr), (-816.9, y, zr), (-816.9, y, zq), (-822.95, y, zq)], WHITE, UP); T("FELT", [(xw, y, zr), (-822.95, y, zr), (-822.95, y, 619.35), (xw, y, 619.35)], WHITE, UP); floor(xw, -816.9, 619.35, zr, y); floor(-822.95, -816.9, zq, 619.35, y)
    for x0, x1, z0, z1, ya, yb, c in ((-830.9, -826.8, 620.2, 626.05, 2.95, 3.25, TEALD), (-826.8, -823.0, 621.0, 626.05, 2.85, 3.15, LAPW), (-823.0, -819.9, 617.2, 626.05, 2.80, 3.20, TEALD), (-819.9, -816.9, 617.2, 626.05, 2.80, 3.20, mul(LAPW, .9))):
        P = [(x0, y + ya, z0), (x1, y + ya, z0), (x1, y + yb, z1), (x0, y + yb, z1)]; T("CORR", P, c, UP, (1, 0, 0)); T("WOOD", [(a, b - .06, d) for a, b, d in P], TANB, -UP)
    fence = [(-816.95, 626.0), (-816.95, 616.8), (-822.9, 616.8), (-822.9, 619.4), (-830.9, 619.4), (-830.9, 626.0)]
    for a, b in zip(fence, fence[1:]): q = Wall(a, b); q.q("WOOD", 0, q.L, y - .2, y + 1.95, 0, TANB); q.q("WOOD", 0, q.L, y - .2, y + 1.95, -.04, TANB, back=True); q.b("WOOD", 0, q.L, y + 1.95, y + 2.0, -.06, .02, mul(TANB, .8)); wallbox(q, y - .2, y + 1.95, t=.12)
    for x, z in ((-817.1, 617.3), (-819.9, 617.3), (-822.8, 617.3), (-826.8, 620.3), (-817.1, 621.6)): box("WOOD", (x, y + 1.45, z), (.13, 2.9, .13), TANB, skip="bt"); mark("POLE", (x, y, z), None, (.7, 2.9, .7))
    for i in range(6): x = -830 + 2.5 * i; E("warm", [(x, y + 2.55, 623.0), (x + .12, y + 2.55, 623.1), (x, y + 2.42, 623.05)], V(0, 0, 1)); E("warm", [(x, y + 2.55, 623.0), (x + .12, y + 2.55, 623.1), (x, y + 2.42, 623.05)], V(0, 0, -1))
    skirts([(xw, zr), (xw, zf - .02), (xe, zf - .02), (xe, zr)], F - .02); skirts([(-822.95, zq), (-822.95, zr), (-816.9, zr), (-816.9, zq)], y); skirts([(xw, 619.35), (xw, zr), (-822.95, zr), (-822.95, 619.35)], y); tread(w, 0, w.L, 0, .35)
    for u, k in ((1.6, .2), (3.9, -.15), (10.2, .1), (12.3, -.2)): cafe_set(xw + u, 640.25, TEAL, math.pi / 2 + k, 2, TEAL, square=True)
    bench(-815.95, 637.9, math.pi / 2, 1.5, TEAL, TEALD)
    for x in (-829.6, -828.3, -827.0, -825.7, -821.2, -819.9, -818.6, -817.3): staple(x, 642.45, 0)


# ------------------------------------------------------------------------------------------------ D: 3203-3207, The Richmond Club and Gow Pont's
def build_d():
    global OBJ
    OBJ = "DivCrossing_Richmond3203"; xw, xm, xe, zf, zb = -801.80, -794.30, -786.86, 639.12, 626.95; F = walk(-798.4, 639.5) + .01; PHASE[0] = F - .25; head, y2, yt = F + 3.05, F + 3.40, F + 6.75
    w = Wall((xw, zf), (xm, zf)); piers = [(0, .45), (2.55, 2.90), (4.95, 5.30), (7.05, w.L)]; dr = (3.05, 4.05)
    for a, b in piers: w.b("ROMAN", a, b, F - .35, head, -.3, 0, TAUPE, top=False); solid(w, a, b, F - .35, head, -.3, .02)
    for a, b in ((.45, 2.55), (5.30, 7.05)): shopfront(w, a, b, F, head, base=.55, trans=F + 2.25, frame=BLACK, bulk="PAINT", bcol=CHAR, pitch=1.1); S("CURTAIN", w.r(a + .05, b - .05, F + .60, F + 1.12, -.03)); S("RICH", w.r(a + .12, b - .12, F + 1.14, F + 1.14 + (b - a - .24) * .30, .03))
    # recessed timber entry between the middle piers
    r = Wall(w.xz(2.90, -.95), w.xz(4.95, -.95)); T("WOOD", [w.p(2.90, F, 0), w.p(2.90, F, -.95), w.p(2.90, head, -.95), w.p(2.90, head, 0)], DOORW, w.u); T("WOOD", [w.p(4.95, F, 0), w.p(4.95, F, -.95), w.p(4.95, head, -.95), w.p(4.95, head, 0)], DOORW, -w.u); soffit(w, 2.90, 4.95, head, 0, -.95, "WOOD", TANB); T("FLAG", [w.p(2.9, F, 0), w.p(4.95, F, 0), w.p(4.95, F, -.95), w.p(2.9, F, -.95)], GREY, UP); floor(xw + 2.9, xw + 4.95, zf - 1.0, zf + .02, F); downlights(w, (3.9,), head, -.45, .08)
    shopfront(r, .15, 2.05, F, head, [(.15, 1.15)], base=.75, trans=F + 2.25, frame=BLACK, bulk="WOOD", bcol=DOORW, leaf=DOORW, name="3203 The Richmond Club"); r.b("WOOD", 0, .15, F, head, -.1, .02, DOORW, top=False); w.b("ROMAN", 2.90, 3.00, F - .35, head, -.9, 0, TAUPE, top=False)
    room(w, .2, w.L - .2, F, head + .1, 8.6, "PUB", "PLANK", wall=srgb(70, 60, 52), lamps=5, drop=.7, ceil=srgb(96, 84, 72)); counter(w, 1.2, 5.6, F, -5.6, col=srgb(108, 66, 40), top=srgb(60, 36, 24)); [(tube("PAINT", (xw + 1.5 + .8 * i, F, zf - 5.1), (xw + 1.5 + .8 * i, F + .72, zf - 5.1), .03, .03, 3, BLACK), tube("PAINT", (xw + 1.5 + .8 * i, F + .72, zf - 5.1), (xw + 1.5 + .8 * i, F + .79, zf - 5.1), .18, .18, 6, BURG, cap=True)) for i in range(5)]
    w.b("PAINT", -.03, w.L, head, y2, -.05, .07, BLACK, bottom=True); up = [(1.65, 2.85, y2 + .95, y2 + 2.55), (4.85, 6.05, y2 + .95, y2 + 2.55)]; w.skin("ROMAN", 0, w.L, y2, yt, up, col=TAUPE); [win(w, "DH", h, .16, BLACK) for h in up]; wallbox(w, head, yt)
    s = Wall((xw, zb), (xw, zf)); hs = [(s.L - 3.4, s.L - 2.4, y2 + .95, y2 + 2.45), (2.2, 3.2, y2 + .95, y2 + 2.45)]; s.skin("LAP", 0, s.L, F - .4, yt, hs, col=TAUPED); [win(s, "DH", h, .12, BLACK) for h in hs]; wallbox(s, F - .4, yt); n = Wall((xm, zb), (xw, zb)); n.q("LAP", 0, n.L, F + 2.5, yt, 0, TAUPED); wallbox(n, F, yt); e = Wall((xm, zf), (xm, zb)); e.q("ROMAN", 0, e.L, F + 3.5, yt, 0, TAUPE); wallbox(e, F + 3.5, yt)
    for q in (w, s, n, e): q.b("STEEL", -.03, q.L + .03, yt - .04, yt + .16, -.22, .06, BLACK); q.q("PAINT", .2, q.L - .2, yt - .35, yt + .16, -.22, CHAR, back=True)
    T("FELT", [(xw, yt - .32, zf), (xm, yt - .32, zf), (xm, yt - .32, zb), (xw, yt - .32, zb)], WHITE, UP); floor(xw, xm, zb, zf, yt - .32); [tube("METAL", (x, yt - .32, z), (x, yt + .25, z), .08, .08, 5, GALV, cap=True) for x, z in ((-800.6, 629.3), (-797.0, 636.0), (-800.4, 637.2))]
    a, b, v0, v1, p = 4.2, s.L - .3, F + 2.45, y2 + .05, 1.25; T("CANVAS", [s.p(a, v0, p), s.p(b, v0, p), s.p(b, v1, .03), s.p(a, v1, .03)], WHITE, s.n + UP, s.u); T("CANVAS", [s.p(a, v0 - .02, p), s.p(b, v0 - .02, p), s.p(b, v1 - .02, .03), s.p(a, v1 - .02, .03)], mul(WHITE, .5), -s.n - UP, s.u); s.q("CANVAS", a, b, v0 - .22, v0, p); s.q("CANVAS", a, b, v0 - .22, v0, p - .01, mul(WHITE, .6), back=True)
    for u, o in ((a, -s.u), (b, s.u)): T("PAINT", [s.p(u, v0, p), s.p(u, v1, .03), s.p(u, v0, .03)], BLACK, o); T("PAINT", [s.p(u, v0, p), s.p(u, v1, .03), s.p(u, v0, .03)], BLACK, -o)
    blade(w, 4.45, .28, 1.02, y2 + .02, y2 + .39, "BAR", "BAR", .10, BLACK, arms=False); tube("STEEL", w.p(4.45, y2 + .55, 0), w.p(4.45, y2 + .55, 1.05), .018, .018, 4, BLACK); [tube("STEEL", w.p(4.45, y2 + .38, d), w.p(4.45, y2 + .55, d), .01, .01, 3, BLACK) for d in (.4, .9)]; tube("STEEL", w.p(4.45, y2 + 1.15, 0), w.p(4.45, y2 + .55, 1.0), .012, .012, 3, BLACK)
    # older gabled wing with its chimney, then the patio cover
    zr, ye, yg = 619.40, F + 3.0, F + 4.75; zc = (zr + zb) / 2; g = Wall((xw, zr), (xw, zb)); g.q("LAP", 0, g.L, F - .5, ye, 0, TAUPED); T("LAP", [g.p(0, ye, 0), g.p(g.L, ye, 0), g.p(g.L / 2, yg, 0)], TAUPED, g.n); wallbox(g, F - .5, ye); q = Wall((xm, zr), (xw, zr)); q.q("LAP", 0, q.L, F - .5, ye, 0, TAUPED); wallbox(q, F - .5, ye); q = Wall((xm, zb), (xm, zr)); q.q("LAP", 0, q.L, F - .5, ye, 0, TAUPED); T("LAP", [q.p(0, ye, 0), q.p(q.L, ye, 0), q.p(q.L / 2, yg, 0)], TAUPED, q.n); wallbox(q, F - .5, ye)
    for z0, o in ((zr - .25, -1), (zb - .02, 1)): T("FELT", [(xw - .3, ye - .08, z0), (xm + .2, ye - .08, z0), (xm + .2, yg + .05, zc), (xw - .3, yg + .05, zc)], WHITE, V(0, 1, o * .3))
    floor(xw, xm, zr, zb, ye); box("ROMAN", (-796.6, yg + .2, 625.2), (.7, 1.9, .7), TERRA); box("CONC", (-796.6, yg + 1.2, 625.2), (.84, .12, .84)); h = (2.8, 3.9, F + .9, F + 2.3); S(pick("DH"), g.r(*h, .03)); g.b("PAINT", h[0] - .07, h[1] + .07, h[2] - .10, h[2], 0, .06, BLACK)
    yp = max(dem(a, b) for a in np.linspace(xm, xe, 5) for b in np.linspace(619.4, 631.5, 8)) + .06; P = [(xm + .05, F + 3.35, 619.6), (-790.2, F + 2.95, 619.6), (-790.2, F + 2.95, 631.4), (xm + .05, F + 3.35, 631.4)]; T("CORR", P, LAPW, UP, (0, 0, 1)); T("WOOD", [(a, b - .06, c) for a, b, c in P], TANB, -UP); [(box("WOOD", (-790.3, F + 1.45, z), (.12, 2.9, .12), TANB, skip="bt"), mark("POLE", (-790.3, F, z), None, (.7, 2.9, .7))) for z in (619.8, 625.5, 630.9)]; T("FELT", [(xm, yp, 631.5), (xe, yp, 631.5), (xe, yp, 619.4), (xm, yp, 619.4)], WHITE, UP); floor(xm, xe, 619.4, 631.5, yp)
    q = Wall((xe, 619.4), (xm, 619.4)); q.q("WOOD", 0, q.L, F - .4, F + 1.9, 0, TANB); q.q("WOOD", 0, q.L, F - .4, F + 1.9, -.04, TANB, back=True); wallbox(q, F - .4, F + 1.9, t=.12); [table(x, z, yp, srgb(120, 84, 54), .45) for x, z in ((-792.3, 622.5), (-792.3, 627.5))]
    # Gow Pont's
    w = Wall((xm, zf), (xe, zf)); G = walk(-789.7, 639.5) + .01; hd, yo = G + 2.62, F + 4.02; zk = 631.5
    for a, b in ((0, .42), (3.55, 3.95), (6.45, w.L)): w.b("ROMAN", a, b, G - .35, hd, -.3, 0, TAUPE, top=False); solid(w, a, b, G - .35, hd, -.3, .02)
    shopfront(w, .42, 3.55, G, hd, base=.72, trans=G + 2.3, frame=CHAR, bulk="ROMAN", bcol=TAUPE, pitch=1.56); shopfront(w, 3.95, 6.45, G, hd, [(4.05, 5.03)], base=.72, trans=G + 2.3, frame=CHAR, bulk="ROMAN", bcol=TAUPE, leaf=CHAR, name="3207 Gow Pont's"); room(w, .2, w.L - .2, G, hd + .15, 7.2, "NOODLE", "PLANK", wall=srgb(190, 120, 70), lamps=3, lamp="gold", drop=.55); [cafe_set(xm + u, 636.9, srgb(90, 50, 36), math.pi / 2, 2, TANB, G) for u in (1.6, )]
    w.q("BOARD", 0, w.L, hd, hd + .55, .05, srgb(190, 172, 146)); soffit(w, 0, w.L, hd, 0, .05, "PAINT", TAUPED); w.q("ROMAN", 0, w.L, hd + .55, yo, 0, TAUPE); wallbox(w, hd, yo); w.b("STEEL", 0, w.L + .02, yo - .03, yo + .13, -.22, .06, BLACK); w.q("PAINT", 0, w.L, yo - .3, yo + .13, -.22, CHAR, back=True)
    S("GOW", w.r(3.95, 6.45, hd + .02, hd + .02 + 2.5 / 3, .09)); w.b("PAINT", 3.90, 6.50, hd - .01, hd + .88, .0, .085, BURG); S("OPEN", w.r(2.35, 3.05, G + 1.55, G + 1.90, -.03)); S("VENT", w.r(6.62, 7.28, G + 1.75, G + 2.40, .02))
    T("FELT", [(xm, yo - .28, zf), (xe, yo - .28, zf), (xe, yo - .42, zk), (xm, yo - .42, zk)], WHITE, UP); floor(xm, xe, zk, zf, yo - .35); q = Wall((xe, zk), (xm, zk)); q.q("ROMAN", 0, q.L, G - .4, yo - .4, 0, TAUPED); wallbox(q, G - .4, yo); q = Wall((xe, zf), (xe, zk)); q.q("ROMAN", 0, q.L, G - .4, yo, 0, TAUPED); wallbox(q, G - .4, yo); unit_ac(-790.4, 634.6, yo - .36)
    skirts([(xw, zr), (xw, zf - .02), (xe, zf - .02), (xe, zr)], F - .03); tread(w, 0, w.L, 0, .30); tread(Wall((xw, zf), (xm, zf)), 0, 7.5, 0, .30)
    for x, z, y_ in ((-800.9, 640.55, .1), (-799.1, 640.60, -.2), (-795.3, 640.60, .2)): cafe_set(x, z, srgb(196, 150, 96), math.pi / 2 + y_, 2, srgb(70, 62, 54))
    for z in (631.9, 634.0, 636.1): cafe_set(-802.75, z, srgb(150, 110, 70), 0, 2, srgb(70, 62, 54))
    for x, z, r, t in ((-797.3, 639.55, .30, False), (-796.75, 640.0, .24, False), (-801.55, 639.75, .30, False), (-799.35, 639.5, .22, True), (-788.1, 639.75, .30, False)): pot(x, z, r, tall=t)
    [staple(x, 642.5, 0) for x in (-792.9, -788.6)]; aframe(-797.9, 641.9, .25, "MENU1")


# ------------------------------------------------------------------------------------------------ E: 3213-3255, D Street Village north
def build_e():
    global OBJ
    OBJ = "DivCrossing_Village3233"; xw, xe, zf, zn, zr = -786.68, -749.22, 640.12, 639.64, 619.75; zg = 638.85; F = walk(-774.0, 639.5) + .01; L = [F + 3.75, F + 6.80, F + 9.85]; yb, yr, yt = L[0] - .45, L[2] + 3.0, L[2] + 3.35; PHASE[0] = L[0] + .72
    red, crm = ("PANEL", RED), ("LAP", CREAM); pts = [((xw, 639.0), None, ())]; go = lambda x, z, sk, *c: pts.append(((x, z), sk, c)); sd = (.56, "W1")
    go(-783.0, 639.0, crm, (1.9, "W2")); go(-783.0, zf, red, (.56, "W1")); go(-778.06, zf, red, (2.47, "W4")); go(-778.06, zn, red); go(-768.41, zn, crm, (1.25, "W1"), (4.5, "W2"), (7.9, "W2")); go(-768.41, zf, red); go(-763.6, zf, red, (1.05 - .3, "W1"), (3.0, "W3")); go(-763.6, 639.0, red, (.56, "W1")); go(-761.2, 639.0, crm, (1.2, "W1")); go(-761.2, zf, red, (.56, "W1")); go(-756.38, zf, red, (.75, "W1"), (3.0, "W3")); go(-756.38, zn, red); go(-752.81, zn, crm, (1.75, "W1")); go(-752.81, zf, red); go(xe, zf, red, (1.8, "W3"))
    for (p, _, _), (q, sk, c) in zip(pts, pts[1:]): w = Wall(p, q); face(w, sk[0], sk[1], c, yb, yt if sk is red else yt - .15, L, panel=GREY if sk is crm and w.L > 3 else None); wallbox(w, yb, yt, t=.2)
    for x0, x1 in ((-783.0, -778.06), (-768.41, -763.6), (-761.2, -756.38), (-752.81, xe)): box("PANEL", ((x0 + x1) / 2, yb + .5, (zg + zf) / 2), (x1 - x0, 1, zf - zg), CREAM, skip="tnsew")
    for x0, x1 in ((xw, -783.0), (-778.06, -768.41), (-763.6, -761.2), (-756.38, -752.81)): box("PANEL", ((x0 + x1) / 2, yb + .5, (zg + 639.3) / 2), (x1 - x0, 1, 639.68 - zg), CREAM, skip="tnsew")
    for x0, x1 in ((xw, -783.0), (-763.6, -761.2)): box("PAINT", ((x0 + x1) / 2, yt - .15, 639.56), (x1 - x0, .36, 1.12), RED, skip="tne"); box("PAINT", ((x0 + x1) / 2, yt - .33, 639.56), (x1 - x0, .01, 1.1), ORANGE, skip="tnsew"); box("ROOF", ((x0 + x1) / 2, yt - .15, 639.56), (x1 - x0, .30, 1.12), skip="bnsew")
    e = Wall((xe, zf), (xe, zr)); n = Wall((xe, zr), (xw, zr)); k = Wall((xw, zr), (xw, 639.0))
    e.q("PANEL", 0, e.L, F - .5, yt, 0, CREAM); wallbox(e, F - .5, yt); k.q("LAP", 0, k.L, F - .5, L[2] + 2.05, 0, CREAM); k.q("PANEL", 0, k.L, L[2] + 2.05, yt, 0, RED); wallbox(k, F - .5, yt); face(n, "LAP", CREAM, [(2.9 + 5.3 * i, "W2") for i in range(7)], F - .5, yt, L, bars=False); wallbox(n, F - .5, yt)
    for i in range(4): u = 5.0 + 9.2 * i; n.b("PAINT", u - .5, u + .5, dem(*n.xz(u)) + .02, dem(*n.xz(u)) + 2.15, 0, .05, GREY)
    Y = yt - .35; roof = [(xw, -783.0, 639.0), (-783.0, -778.06, zf), (-778.06, -768.41, zn), (-768.41, -763.6, zf), (-763.6, -761.2, 639.0), (-761.2, -756.38, zf), (-756.38, -752.81, zn), (-752.81, xe, zf)]
    T("ROOF", [(xw, Y, 639.0), (xe, Y, 639.0), (xe, Y, zr), (xw, Y, zr)], WHITE, UP); [T("ROOF", [(a, Y, z), (b, Y, z), (b, Y, 639.0), (a, Y, 639.0)], WHITE, UP) for a, b, z in roof if z > 639.1]; floor(xw, xe, zr, zf, Y)
    for q, c in ((e, CREAM), (n, CREAM), (k, RED)): q.b("STEEL", 0, q.L, yt - .02, yt + .05, -.2, .03, c); q.q("ROOF", .2, q.L - .2, Y, yt, -.2, back=True)
    for (p, _, _), (q, sk, _) in zip(pts, pts[1:]): w = Wall(p, q); h = yt if sk is red else yt - .15; w.b("STEEL", 0, w.L, h - .02, h + .05, -.15, .03, mul(sk[1], .95), ends=False); w.q("ROOF", 0, w.L, Y, h, -.15, back=True) if w.L > 2 else None
    box("PANEL", (-763.7, Y + 1.2, 629.6), (3.9, 2.4, 2.8), LAPW); box("ROOF", (-763.7, Y + 2.36, 629.6), (4.1, .14, 3.0)); mark("BOX", (-763.7, Y + 1.2, 629.6), None, (3.9, 2.4, 2.8)); [unit_ac(x, 635.3, Y) for x in (-779.0, -777.8, -770.4, -761.9, -754.0)]; [box("PAINT", (x, Y + .25, 630.6), (1.3, .5, 2.8), srgb(186, 206, 214)) for x in (-785.0, -751.4)]
    # ground floor behind the magenta canopy
    g = Wall((xw, zg), (xe, zg)); U = lambda x: x - xw; head = yb - .25
    shops = (("3213 She Bop", -784.5, -778.2, -779.2, "GOODS", 3), ("3219 Sugar Me", -777.8, -770.4, -772.0, "SPA", 2), ("3225 shop", -770.0, -763.9, -768.9, "GALLERY", 2), ("3233 lobby", -763.5, -760.2, -761.6, "LOBBY", 1), ("3241 shop", -759.8, -749.7, -755.4, "VACANT", 3))
    for nm, a, b, dx, pic, m in shops: f = walk(dx, 639.3) + .01; shopfront(g, U(a), U(b), f, head, [(U(dx) - .52, U(dx) + .52)], name=nm, pitch=2.0, base=.55); room(g, U(a), U(b), f, head + .05, 9.0, pic, "POLISH", lamps=m, lamp="pink" if "Bop" in nm else "warm", wall=LAPW)
    for a, b in ((xw, -784.5), (-778.2, -777.8), (-770.4, -770.0), (-763.9, -763.5), (-760.2, -759.8), (-749.7, xe)): g.b("CONC", U(a), U(b), F - .5, head, -.2, .10, CONCR, top=False); solid(g, U(a), U(b), F - .5, head, -.3, .1)
    g.b("PANEL", 0, g.L, head, yb + .02, -.1, .03, CREAM, top=False, bottom=True); tread(g, 0, g.L, 0, 1.45); downlights(g, [1.9 + 5.6 * i for i in range(7)], yb, .75)
    for a, b in ((-786.6, -755.9),):                     # the sloped magenta fascia
        ua, ub = U(a), U(b); T("SEAM", [g.p(ua, yb - .22, 2.15), g.p(ub, yb - .22, 2.15), g.p(ub, yb + .46, 1.28), g.p(ua, yb + .46, 1.28)], MAGENTA, g.n + UP, g.u); g.b("PAINT", ua, ub, yb - .30, yb - .20, 1.25, 2.17, mul(MAGENTA, .9), top=False, bottom=True); [T("PAINT", [g.p(u, yb - .22, 2.15), g.p(u, yb + .46, 1.28), g.p(u, yb - .22, 1.28)], MAGENTA, o) for u, o in ((ua, -g.u), (ub, g.u))]
    T("LEAF", g.r(.05, 1.75, F + .05, F + 2.9, .17), IVY, g.n); [T("LEAF", [g.p(u, F + .05, .10), g.p(u, F + .05, .17), g.p(u, F + 2.9, .17), g.p(u, F + 2.9, .10)], IVY, o) for u, o in ((.05, -g.u), (1.75, g.u))]; [bush(xw + .45 + .8 * i, F, zg + .35, .42, .9 + .5 * i, 5) for i in range(2)]; mark("PROP", (xw + .9, F + .6, zg + .3), None, (1.7, 1.2, .6))
    blade(g, U(-783.9), .45, 1.20, head - .62, head - .06, "BOP", "SHE", .05, GALV, arms=False); [tube("STEEL", g.p(U(-783.9), head - .06, d), g.p(U(-783.9), yb, d), .015, .015, 3, BLACK) for d in (.6, 1.05)]; S("HEART", g.r(U(-782.9), U(-782.1), F + 1.3, F + 2.1, -.03)); S("HEART", g.r(U(-781.4), U(-780.8), F + .8, F + 1.4, -.03)); S("SUGAR", g.r(U(-777.0), U(-775.2), F + 1.5, F + 2.17, -.03)); S("POST2", g.r(U(-769.9) + 1.9, U(-769.9) + 2.5, F + 1.0, F + 1.9, -.03)); S("LEASE", g.r(U(-752.6), U(-751.8), F + 1.1, F + 1.9, -.03))
    skirts([(xw, zr), (xw, zg - .02), (xe, zg - .02), (xe, zr)], F - .03); trough(-775.9, -773.6, 639.45, .42, .42, GREY, .45, 3); bench(-766.1, 639.6, 0, 1.5); cafe_set(-757.6, 639.95, GREY, math.pi / 2, 2); aframe(-781.2, 641.7, -.2, "MENU0"); [staple(x, 642.3, 0) for x in (-772.0, -769.4, -758.6)]


# ------------------------------------------------------------------------------------------------ G: 2508 SE 32nd Ave, "32D"
def build_g():
    global OBJ
    OBJ = "DivCrossing_32D"; xw, xe, zn, zs = -791.18, -776.38, 657.78, 686.52; F = walk(-786.5, 657.4) + .01; L = [F + 3.60, F + 6.65]; yb = L[0] - .30; ys = F + 10.75; yn = F + 12.25; PHASE[0] = F + .60; stu, ch = ("STUCCO", STUC), ("RIB", CHAR); top = lambda z: yn + (ys - yn) * (z - zn) / (zs - zn)
    # Division front: charcoal bays at both corners, two stacks of recessed balconies between
    w = Wall((xe, zn), (xw, zn)); bal = [(3.75, 7.10), (7.75, 11.10)]; H = [(a, b, l, l + 2.60) for l in L for a, b in bal]; w.skin("STUCCO", 3.40, 11.40, yb, yn, H, col=STUC)
    for l in L:
        for a, b in bal: balcony(w, a, b, l, l + 2.60, 1.45, "STUCCO", STUC, mesh=5, step=.30); floor(xe - b, xe - a, zn, zn + 1.45, l); solid(w, a, b, l, l + 1.05, -.12, 0)
    [solid(w, a, b, yb, yn, -.25, 0) for a, b in ((0, 3.75), (7.10, 7.75), (11.10, w.L))]
    for a, b in ((0, 3.40), (11.40, w.L)):
        q = Wall(w.xz(a, .52), w.xz(b, .52)); hs = [(.45, q.L - .45, l + .55, l + 2.62) for l in L]; q.skin("RIB", 0, q.L, yb, yn - .25, hs, col=CHAR); [win(q, "W3", h) for h in hs]
        for u, o in ((a, -w.u), (b, w.u)): T("RIB", [w.p(u, yb, 0), w.p(u, yb, .52), w.p(u, yn - .25, .52), w.p(u, yn - .25, 0)], mul(CHAR, .9), o)
        soffit(w, a, b, yb, 0, .52, "PAINT", CHAR); w.q("STUCCO", a, b, yn - .25, yn, 0, STUC)
    # 32nd Ave side: three-storey strips of window and charcoal spandrel, a projecting bay, and the entry slot
    s = Wall((xw, zn), (xw, zs)); en = (12.45, 15.05); strips = [7.35, 10.3, 17.0, 24.3, 27.3]; lv = [F, *L]; H = [(c - .5, c + .5, l + .60, l + 2.55) for c in strips for l in lv]; bay = (18.9, 22.5); lo = F - .7
    shop = (0, 5.6, lo, yb); H2 = [(1.1, 2.4, l + .60, l + 2.55) for l in L]; s.skin("STUCCO", 0, s.L, lo, ys, H + H2 + [(*en, lo, ys), shop], col=STUC); T("STUCCO", [s.p(0, ys, 0), s.p(s.L, ys, 0), s.p(0, yn, 0)], STUC, s.n)
    for h in H: win(s, "WB", h, .12, CHAR)
    for h in H2: win(s, "W2", h, .12, CHAR)
    for c in strips:
        for l in lv[:2]: s.q("RIB", c - .5, c + .5, l + 2.55, l + (3.60 if l == F else 3.05) + .60, .02, CHAR)
    q = Wall(s.xz(bay[0], .30), s.xz(bay[1], .30)); hs = [(.35, q.L - .35, l + .55, l + 2.60) for l in L]; q.skin("RIB", 0, q.L, yb, ys - .3, hs, col=CHAR); [win(q, "W4", h) for h in hs]; soffit(s, *bay, yb, 0, .30, "PAINT", CHAR); [T("RIB", [s.p(u, yb, 0), s.p(u, yb, .30), s.p(u, ys - .3, .30), s.p(u, ys - .3, 0)], CHAR, o) for u, o in ((bay[0], -s.u), (bay[1], s.u))]; T("STEEL", [s.p(bay[0], ys - .3, .3), s.p(bay[1], ys - .3, .3), s.p(bay[1], ys - .3, 0), s.p(bay[0], ys - .3, 0)], CHAR, UP)
    wallbox(s, lo, ys, [(0, 5.6), en]); wallbox(s, yb, ys, u1=5.6)
    for a, b in ((5.6, en[0]), (en[1], s.L)): s.b("CONC", a, b, lo, F + .50, 0, .07, CONCR)
    d = 1.75; h = (*en, lo, ys); s.reveal("STUCCO", h, d, STUC, sill=False, head=False); s.q("STUCCO", *en, L[0], ys, -d, STUC); T("FLAG", [s.p(en[0], F - .02, 0), s.p(en[1], F - .02, 0), s.p(en[1], F - .02, -d - 3.2), s.p(en[0], F - .02, -d - 3.2)], WHITE, UP); T("STUCCO", [s.p(en[0], L[0], 0), s.p(en[1], L[0], 0), s.p(en[1], L[0], -d - 3.2), s.p(en[0], L[0], -d - 3.2)], STUC, -UP)
    tread(s, *en, 0, .30); [T("STUCCO", [s.p(u, F - .02, -d), s.p(u, F - .02, -d - 3.2), s.p(u, L[0], -d - 3.2), s.p(u, L[0], -d)], STUC, o) for u, o in ((en[0], s.u), (en[1], -s.u))]; S("LOBBY", s.r(*en, F - .02, L[0], -d - 3.2)); floor(xw, xw + d + 3.2, zn + en[0], zn + en[1], F - .02); solid(s, *en, F, L[0], -d - 3.3, -d - 3.1)
    for l in L: railing(s, *en, l, -.1, step=.3, mesh=3); S(pick("BD"), s.r(en[0] + .5, en[1] - .5, l + .05, l + 2.35, -d + .01))
    for i in range(7): s.b("CONC", en[0] + 1.35, en[1] - .05, F - .02 + .18 * i, F + .16 + .18 * i, -d - 3.1, -d - .55 - .28 * i, CONCR, ends=True)
    cy = F + 2.75; s.b("STEEL", en[0] - .35, en[1] + .35, cy, cy + .42, 0, 1.35, CHAR, bottom=True); downlights(s, (13.75,), cy, .7); S("N2508", s.r(en[1] + .55, en[1] + 1.35, F + 2.15, F + 2.55, .015)); solid(s, en[0], en[0] + .95, F, cy, -.15, -.05)
    for a, b in ((en[0] + .03, en[0] + .95),): s.b("STEEL", a, a + .05, F, cy, -.12, -.06, BLACK, top=False); s.b("STEEL", b - .05, b, F, cy, -.12, -.06, BLACK, top=False); railing(s, a, b, F + .2, -.06, cy - F - .25, .18, 8)
    # corner shop, unlet: dark storefront on a concrete base
    hd = yb - .30; shopfront(w, 5.6, w.L - .35, F, hd, [(9.3, 10.35)], base=.45, frame=CHAR, name="3212 corner shop", pitch=1.8); g = Wall((xw, zn), (xw, zn + 5.6)); shopfront(g, .35, 5.3, F, hd, base=.45, frame=CHAR, pitch=1.7); room(w, 5.6, w.L - .02, F, hd + .05, 5.6, "VACANT", "POLISH", lamps=2, sides=(True, False))
    w.b("CONC", 0, 5.6, lo, F + .9, -.15, .05, CONCR); w.q("STUCCO", 0, 5.6, F + .9, yb, 0, STUC); wallbox(w, lo, yb, u1=5.6); h = (1.3, 4.3, F + 1.2, F + 2.7); S("W4_1", w.r(*h, .02)); [w.b("PAINT", u - .05, u + .05, h[2], h[3], 0, .05, CHAR, top=False) for u in (h[0], 2.8, h[1])]; [w.b("PAINT", h[0] - .05, h[1] + .05, v - .05, v + .05, 0, .05, CHAR) for v in h[2:]]
    w.b("CONC", w.L - .35, w.L, lo, hd, -.35, .04, CONCR, top=False); solid(w, w.L - .35, w.L, lo, hd, -.35, .04); g.b("CONC", 0, .35, lo, hd, -.35, .04, CONCR, top=False); g.b("CONC", 5.3, 5.6, lo, hd, -.2, .04, CONCR, top=False); w.b("STEEL", 5.6, w.L, hd, yb, -.1, .03, CHAR, top=False, bottom=True); g.b("STEEL", 0, 5.6, hd, yb, -.1, .03, CHAR, top=False); S("LEASE", w.r(7.4, 8.2, F + 1.1, F + 1.9, .02)); word(w, "3212", 9.82, hd + .06, .20, "white", GALV, .03, .03, "sans", 1, tol=.03, sides=False)
    # blank party wall, rear, roof
    e = Wall((xe, zs), (xe, zn)); T("STUCCO", [e.p(0, lo, 0), e.p(e.L, lo, 0), e.p(e.L, yn, 0), e.p(0, ys, 0)], STUC, e.n); wallbox(e, lo, ys); r = Wall((xw, zs), (xe, zs)); SZ = [(2.4, "W2"), (6.0, "W2"), (9.6, "W2"), (13.0, "W1")]; face(r, "STUCCO", STUC, SZ, lo, ys, lv, frame=CHAR, bars=False); wallbox(r, lo, ys)
    R = lambda z, o: top(z) + o; z0, z1, x0, x1 = 656.55, zs + .35, xw - .35, xe + .05; A = [(x0, R(z0, .34), z0), (x1, R(z0, .34), z0), (x1, R(z1, .34), z1), (x0, R(z1, .34), z1)]; B = [(x, y - .34, z) for x, y, z in A]; T("ROOF", A, WHITE, UP); T("CEDAR", B, mul(WHITE, .9), -UP); slope([V(*p) for p in A])
    for i, o in enumerate((V(0, 0, -1), V(1, 0, 0), V(0, 0, 1), V(-1, 0, 0))): j = (i + 1) % 4; T("STEEL", [B[i], B[j], A[j], A[i]], CHAR, o)
    for z, x in ((668.0, -781.0), (669.3, -781.0), (676.0, -786.0), (677.3, -786.0)): unit_ac(x, z, R(z, .30))
    box("PAINT", (-779.3, R(672, .30) + .3, 672.0), (1.6, .6, 2.2), GALV); skirts([(xe, zn + .02), (xw, zn + .02), (xw, zs), (xe, zs)], lambda x, z: F - .5); tread(w, 0, w.L, 0, .30); trough(-779.9, -777.3, 657.15, .5, .45, CHAR, .5, 3); [staple(-793.3, z, math.pi / 2) for z in (666.3, 667.5)]


def build():
    build_a(); build_b(); build_c(); build_d(); build_e(); build_g(); site(); clean(); return check_geometry()


def site():
    """Sidewalk furniture on the south side, clear of the trees and poles the city already has."""
    global OBJ
    OBJ = "DivCrossing_Site"
    for x, c in ((-814.2, srgb(188, 74, 60)), (-816.6, srgb(188, 74, 60))): cafe_set(x, 656.55, c, math.pi / 2, 2, LAPW)
    bench(-819.9, 657.35, 0, 1.5); bench(-846.0, 657.45, 0, 1.5); aframe(-822.6, 655.7, .2, "MENU2"); aframe(-863.5, 655.6, -.25, "MENU0"); aframe(-840.3, 655.8, .1, "MENU1")
    trough(-857.6, -855.2, 657.55, .45, .48, CHAR, .5, 3); trough(-836.0, -833.8, 657.55, .45, .48, CHAR, .5, 3); pot(-862.3, 657.45, .3, .5, .6, CHAR); pot(-860.1, 657.45, .3, .5, .6, CHAR)
    for x in (-826.9, -852.6): staple(x, 655.6, 0)
    bike(-829.0, 656.9, 0)


def bike(x, z, yaw):
    """Parked bicycle: two wheels, frame, bar."""
    y = walk(x, z) + .012; R = rot_y(yaw); q = lambda a, b, c=0: V(x, y, z) + R @ V(a, b, c); n = 9
    for c in (-.51, .51): P = [q(c + .33 * math.cos(2 * math.pi * i / n), .34 + .33 * math.sin(2 * math.pi * i / n)) for i in range(n)]; [tube("PAINT", P[i], P[(i + 1) % n], .016, .016, 3, BLACK) for i in range(n)]
    for a, b in (((-.51, .34), (-.16, .80)), ((-.05, .32), (-.16, .80)), ((-.51, .34), (-.05, .32)), ((-.05, .32), (.36, .78)), ((-.13, .74), (.36, .78)), ((.51, .34), (.34, .95))): tube("PAINT", q(*a), q(*b), .018, .018, 4, TEALD)
    tube("PAINT", q(.33, .95, -.24), q(.33, .95, .24), .015, .015, 3, BLACK); box("PAINT", q(-.18, .84), (.26, .05, .13), BLACK, yaw, ""); mark("PROP", q(0, .5), R, (1.7, 1.0, .5))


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

    def outline(s, text, track=0.0, steps=8):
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
                    else: m, b = np.array(q[j + 1][:2], float), np.array(q[j + 2][:2], float); P += [a * (1 - t) ** 2 + 2 * m * t * (1 - t) + b * t * t for t in np.linspace(0, 1, steps + 1)[:-1]]; j += 2
                out.append(np.array(P) / s.em + (pen, 0))
            pen += s.adv(g) / s.em + track
        return out


FONTS = {"hum": ["Tahoma Bold.ttf", "Trebuchet MS Bold.ttf", "Arial Bold.ttf", "DejaVuSans-Bold.ttf", "tahomabd.ttf"], "heavy": ["Arial Black.ttf", "Arial Bold.ttf", "DejaVuSans-Bold.ttf", "ariblk.ttf"], "sans": ["Arial Bold.ttf", "DejaVuSans-Bold.ttf", "arialbd.ttf"], "ital": ["Arial Bold Italic.ttf", "DejaVuSans-Bold.ttf", "arialbi.ttf"],
         "narrow": ["Arial Narrow Bold.ttf", "Arial Bold.ttf", "DejaVuSans-Bold.ttf", "arialbd.ttf"], "script": ["Brush Script.ttf", "Arial Bold Italic.ttf", "DejaVuSerif-Bold.ttf", "arialbi.ttf"], "round": ["Arial Rounded Bold.ttf", "Arial Bold.ttf", "DejaVuSans-Bold.ttf", "arialbd.ttf"]}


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
W_, INK = (252, 250, 246), (28, 28, 30)


def arc_text(s, f, body, cx, cy, r, size, mid, step, col, em, inside=False):
    """Letters set round a circle; mid: angle of the middle letter, y down. inside: read from below, along the bottom."""
    for i, ch in enumerate(body):
        if ch == " ": continue
        a = mid + (-1 if inside else 1) * (i - (len(body) - 1) / 2) * step; O = font(f).outline(ch); A = np.concatenate(O); m = (A.min(0) + A.max(0)) / 2; m[1] = .36; t = a - math.pi / 2 if inside else a + math.pi / 2; C, Q = math.cos(t), math.sin(t)
        s.paint(fill((s.ht, s.w), [[(cx + r * math.cos(a) + size * ((p[0] - m[0]) * C + (p[1] - m[1]) * Q), cy + r * math.sin(a) + size * ((p[0] - m[0]) * Q - (p[1] - m[1]) * C)) for p in o] for o in O]), col, em)


def dstreet(s, reg, left):
    """D Street Village sign: gold ring with an orange house, orange neon arrow on the street side, gold lettering."""
    s.use(reg, (26, 27, 30), .03); W, H = s.w, s.ht; mx = (lambda x: x) if left else (lambda x: W - x); OR, GO = (246, 92, 40), (250, 196, 40)
    cx = mx(210); s.paint(s.disc(cx, 124, 104), GO, .95); s.paint(s.disc(cx, 124, 92), (26, 27, 30), .03); P = [(cx - 54, 124), (cx, 74), (cx + 54, 124)]
    for a, b in zip(P, P[1:]): s.line(*a, *b, 9, OR, 1)
    for a, b in (((cx - 38, 114), (cx - 38, 172)), ((cx - 38, 172), (cx + 38, 172)), ((cx + 38, 172), (cx + 38, 114)), ((cx, 118), (cx, 156)), ((cx - 18, 137), (cx + 18, 137)), ((cx - 18, 118), (cx - 18, 156)), ((cx + 18, 118), (cx + 18, 156)), ((cx - 18, 118), (cx + 18, 118)), ((cx - 18, 156), (cx + 18, 156))): s.line(*a, *b, 6, OR, 1)
    A = [(34, 150), (84, 150), (84, 480), (112, 480), (66, 606), (20, 480), (34, 480), (34, 150)]
    for a, b in zip(A, A[1:]): s.line(mx(a[0]), a[1], mx(b[0]), b[1], 9, OR, 1)
    x = 138 if left else 20; s.paint(s.text("heavy", "D", x, 262, 84, 96), GO, .95); s.paint(s.text("narrow", "STREET", x + 90, 288, 130, 66), GO, .95); s.paint(s.text("script", "Village", x + 6, 372, 214, 100), GO, .95)


def tex_signage():
    s = Sheet(SREG); dstreet(s, "DST_A", False); dstreet(s, "DST_B", True)
    s.use("OMAS", (22, 20, 26), .02); s.paint(s.text("round", "OMA'S", 128, 62, 384, 132, .03), (166, 84, 214), 1)
    for x0 in (22, 536):
        t = np.linspace(0, 1, 15); P = [(x0 + 82 * a, 128 + 30 * math.sin(a * 2.5 * math.pi)) for a in t]; [s.line(*a, *b, 12, (236, 52, 56), 1) for a, b in zip(P, P[1:])]
    s.use("OMADISC", (30, 28, 30), .05); c = 192; s.paint(s.disc(c, c, 180), (222, 170, 46), .55); s.paint(s.disc(c, 178, 104, 110), (66, 34, 26), .2); s.paint(s.disc(c, 196, 70, 84), (226, 168, 122), .5); s.paint(s.disc(c, 118, 78, 34), (66, 34, 26), .2); s.paint(s.disc(c, 352, 118, 74) * s.disc(c, c, 180), (176, 44, 44), .5)          # stylised portrait, not a likeness
    for sg in (-1, 1): s.paint(s.disc(c + sg * 28, 188, 9, 7), (40, 24, 22), .1); s.line(c + sg * 16, 168, c + sg * 42, 166, 6, (56, 30, 24), .1); s.paint(s.disc(c + sg * 82, 226, 12), (70, 190, 180), .7)
    s.paint(s.disc(c, 236, 22, 9), (196, 36, 44), .6)
    s.use("WALLF", (246, 242, 232), .55); R_ = (168, 44, 48); arc_text(s, "sans", "WALLFLOWER", c, c, 138, 54, -math.pi / 2, .235, R_, .35); arc_text(s, "sans", "COFFEE", c, c, 144, 54, math.pi / 2, .25, R_, .35, True)
    for x, y, r, k in ((192, 166, 34, R_), (140, 196, 24, (214, 126, 60)), (244, 196, 24, (214, 126, 60)), (192, 226, 22, R_)):
        [s.paint(s.disc(x + r * .62 * math.cos(a), y + r * .62 * math.sin(a), r * .52), k, .3) for a in np.arange(6) * math.pi / 3]; s.paint(s.disc(x, y, r * .34), (250, 214, 110), .5)
    for a, b in (((118, 226), (92, 244)), ((266, 226), (292, 244)), ((192, 250), (192, 276))): s.line(*a, *b, 9, (86, 122, 70), .25)
    s.use("CORAL", W_); t = np.linspace(0, 1, s.ht)[:, None, None]; top_, mid_, bot = (np.array(v) / 255 for v in ((236, 116, 104), (226, 186, 150), (128, 176, 148))); g = np.where(t < .45, top_ + (mid_ - top_) * t / .45, mid_ + (bot - mid_) * (t - .45) / .55); s.A[:] = g; s.M[:] = g * .6
    for a in ((0, 0, 384, 12), (0, 404, 384, 12), (0, 0, 12, 416), (372, 0, 12, 416)): s.rect(*a, (232, 110, 40), .4)
    s.paint(s.text("sans", "CORAL", 48, 108, 288, 66, .10), W_, .9); s.paint(s.text("sans", "STORY", 48, 192, 288, 66, .10), W_, .9); s.paint(s.text("sans", "BEAUTY & WELLNESS", 56, 284, 272, 20, .06), W_, .8)
    for r, t_ in (("BOP", "bop"), ("SHE", "she")): s.use(r, (176, 176, 170), .12); s.grain(.10, 5); s.paint(s.text("round", t_, 46, 36, 164, 120), (44, 40, 38), .02)
    s.use("BAR", (244, 240, 226), .75); s.paint(s.text("heavy", "BAR", 46, 26, 164, 76, .04), INK, .03); s.use("N3131", (30, 30, 32), .05); s.paint(s.text("sans", "3131", 48, 34, 160, 60, .03), W_, .7)
    s.use("N2508", tuple(int(v) for v in (232, 224, 208))); s.paint(s.text("sans", "2508", 24, 24, 208, 80, .02), (62, 66, 72)); s.use("OPEN", (20, 20, 24)); s.paint(s.rrect(10, 10, 236, 108, 30), (60, 110, 250), 1); s.paint(s.rrect(19, 19, 218, 90, 24), (20, 20, 24)); s.paint(s.text("round", "OPEN", 44, 38, 168, 52), (255, 62, 62), 1)
    s.use("HEART", (26, 20, 28), .05); t = np.linspace(0, 2 * math.pi, 41); H_ = [(128 + 6.6 * 16 * math.sin(a) ** 3, 118 - 6.6 * (13 * math.cos(a) - 5 * math.cos(2 * a) - 2 * math.cos(3 * a) - math.cos(4 * a))) for a in t]; [s.line(*a, *b, 11, (255, 60, 110), 1) for a, b in zip(H_, H_[1:])]; s.paint(s.text("round", "PLAY", 74, 88, 108, 44), (255, 128, 60), 1)
    s.use("GOW", (128, 30, 44), .18); [s.rect(*a, (226, 180, 96), .4) for a in ((12, 12, 744, 6), (12, 238, 744, 6), (12, 12, 6, 232), (750, 12, 6, 232))]; s.paint(s.text("hum", "GOW PONT'S", 60, 44, 648, 110, .03), (250, 226, 170), .8); s.paint(s.text("sans", "THAI NOODLES", 200, 178, 368, 38, .06), (250, 226, 170), .6)
    s.use("RICH", (36, 42, 44), .02); s.paint(s.text("script", "The Richmond Club", 30, 30, 580, 130), W_, .55); s.line(70, 170, 570, 170, 4, W_, .5)
    s.use("SUGAR", (250, 236, 236), .45); s.paint(s.text("script", "Sugar Me", 50, 26, 412, 140), (206, 60, 104), .45)
    s.use("CURTAIN", (214, 226, 212), .30); x = np.arange(512); s.A[:] *= (.84 + .16 * np.cos(x / 9.0))[None, :, None]; s.M[:] = s.A * .3; s.rect(0, 0, 512, 10, (150, 120, 70), .1); s.paint(s.text("sans", "BAR  -  RESTAURANT  -  PATIO", 40, 92, 432, 30), (46, 74, 62), .05)
    s.use("VENT", (150, 154, 156)); [(s.rect(8, y, 240, 8, (196, 200, 202), 0, .9), s.rect(8, y + 8, 240, 9, (54, 56, 60), 0, .1)) for y in range(10, 240, 18)]
    s.use("FAN", (126, 130, 132)); s.paint(s.disc(128, 128, 118), (32, 34, 36), 0, .1)
    for k in range(5): a = k * 2 * math.pi / 5; s.paint(fill((256, 256), [[(128 + r * math.cos(a + b), 128 + r * math.sin(a + b)) for r, b in ((20, 0), (108, .1), (108, .75), (20, .9))]]), (92, 96, 98), 0, .5)
    yy, xx = np.mgrid[0:256, 0:256] + .5; d = np.hypot(xx - 128, yy - 128); s.paint((np.abs((d % 16) - 8) < 1.3) * (d < 118) * 1.0, (168, 172, 174), 0, .9); s.paint(s.disc(128, 128, 22), (150, 154, 156), 0, 1.0)
    s.use("COND", (196, 200, 198)); s.rect(14, 14, 228, 216, (84, 88, 90)); [s.rect(14, y, 228, 3, (150, 154, 156)) for y in range(20, 228, 8)]; [s.rect(x, 14, 4, 216, (190, 194, 194)) for x in (88, 164)]; s.rect(170, 196, 60, 22, W_)
    s.use("EXIT", (236, 240, 238), .8); s.paint(s.text("sans", "EXIT", 20, 16, 152, 64), (22, 150, 70), 1.0)
    for i, (h1, rows, c) in enumerate((("TODAY", ("HAPPY", "BROWSING", "INSIDE"), (190, 60, 110)), ("PATIO", ("COLD BEER", "WARM FIRE", "COME IN"), (226, 160, 60)), ("COFFEE", ("LATTE", "DRIP", "PASTRY"), (110, 170, 150)))):
        s.use(f"MENU{i}", (62, 46, 34)); s.rect(14, 14, 228, 352, (34, 36, 38)); s.grain(.16, 20 + i); s.paint(s.text("script" if i else "round", h1, 36, 34, 184, 64), c, .05); s.line(50, 114, 206, 114, 4, W_); [s.paint(s.text("sans", t_, 44, 140 + 62 * k, 168, 32), W_, .04) for k, t_ in enumerate(rows)]; s.ball(128, 336, 20, 14, c, .03)
    for i, (c, b) in enumerate((((214, 84, 60), (244, 232, 206)), ((40, 104, 120), (240, 200, 90)), ((92, 64, 120), (240, 160, 140)), ((60, 110, 74), (246, 240, 226)))):
        s.use(f"POST{i}", b, .15); g = np.random.default_rng(i); s.rect(18, 250, 220, 10, c, .15); s.paint(s.text("heavy", ("LIVE", "ART", "SALE", "LOCAL")[i], 24, 272, 208, 64), c, .15); [s.paint(s.disc(g.uniform(40, 216), g.uniform(40, 220), g.uniform(18, 52)), np.array(c) * g.uniform(.6, 1.25), .15) for _ in range(9)]; s.rect(40, 350, 176, 8, c, .1)
    s.use("LEASE", W_, .2); s.rect(0, 0, 256, 76, (40, 88, 122), .25); s.paint(s.text("sans", "FOR LEASE", 20, 20, 216, 38), W_, .4); s.paint(s.text("sans", "RETAIL", 50, 104, 156, 40), INK, .05); s.paint(s.text("sans", "AVAILABLE", 50, 170, 156, 30), INK, .05)
    s.use("METER", (132, 136, 136)); s.rect(8, 8, 240, 240, (150, 154, 154)); [(s.rect(22 + 78 * i, 24, 62, 92, (116, 120, 120), 0, .6), s.paint(s.disc(53 + 78 * i, 62, 24), (206, 214, 216), .0, .9), s.paint(s.disc(53 + 78 * i, 62, 14), (70, 76, 80))) for i in range(3)]; s.rect(28, 134, 200, 96, (120, 124, 124), 0, .7); s.rect(120, 140, 3, 86, (80, 84, 84))
    for n, i in SWATCH.items():
        c, e = {"white": ((250, 250, 246), 1.0), "warm": ((255, 222, 168), 1.0), "orange": ((255, 150, 60), 1.0), "purple": ((160, 84, 220), .9), "red": ((240, 50, 50), .9), "gold": ((255, 200, 90), 1.0), "black": ((14, 14, 16), 0), "pink": ((255, 150, 190), 1.0)}[n]
        s.a[SW_Y:, i * 64:i * 64 + 64] = np.array(c) / 255; s.e[SW_Y:, i * 64:i * 64 + 64] = np.array(c) / 255 * e
    return np.clip(s.a, .004, 1), normal_from(s.h, 2.0), np.dstack([np.ones((N, N)), s.r, np.zeros((N, N))]), np.clip(s.e, 0, 1)


# ------------------------------------------------------------------------------------------------ apartment windows
def glazing(s, x, y, w, h, g, lit, tone):
    """One pane: a lit room, a roller shade, or dark glass holding the sky."""
    x, y, w, h = int(x), int(y), int(w), int(h); t = np.linspace(0, 1, h)[:, None, None]
    if lit:
        c = np.array(tone) / 255; s.A[y:y + h, x:x + w] = c * (.62 - .22 * t); s.M[y:y + h, x:x + w] = c * (.72 - .34 * t)
        if w > 50 and g.random() < .6: a = x + w * g.uniform(.15, .5); s.rect(a, y + h * .30, min(w * .32, 60), h * .22, np.array(((120, 90, 60), (70, 100, 110), (150, 80, 60))[int(g.integers(3))]), .35)
        if g.random() < .55: s.ball(x + w * g.uniform(.3, .7), y + h * .18, 9, 7, (255, 236, 190), 1, .2, .9)
        if g.random() < .5: s.ball(x + w * g.uniform(.2, .8), y + h * .9, w * .16 + 6, h * .18, (44, 70, 40), .12, 0, .6)
    else:
        top, bot = np.array((.34, .43, .52)), np.array((.10, .125, .145)); s.A[y:y + h, x:x + w] = top + (bot - top) * np.clip(t * 1.3, 0, 1) ** .8; s.R[y:y + h, x:x + w] = .07
        for _ in range(2): a = x + g.uniform(0, w); s.line(a, y + 4, a - w * .35, y + h - 4, 5, (118, 138, 154))
    return s


def window(s, reg, cols, low, g, kind, fr=(36, 38, 41)):
    """Dark frame, cols lights across, lower lights below `low` (fraction of height; None for a single tier)."""
    s.use(reg, fr); W, H = s.w, s.ht; m = max(6, W // 48 if W > 300 else 7); b = 10 if W > 300 else 8; s.R[:] = .45; lit = kind < .42; tone = ((255, 206, 138), (255, 224, 176), (255, 190, 120), (246, 226, 196))[int(g.integers(4))]; cw = (W - 2 * b - (cols - 1) * m) / cols; shade = g.random() < .55; drop = g.uniform(.22, .75)
    for i in range(cols):
        x = b + i * (cw + m); tiers = [(b, H - b)] if low is None else [(b, H * low - m / 2), (H * low + m / 2, H - b)]
        for k, (y0, y1) in enumerate(tiers):
            glazing(s, x, y0, cw, y1 - y0, g, lit, tone)
            if k == 0 and shade: f = drop if g.random() < .7 else drop * .5; s.rect(x, y0, cw, (y1 - y0) * f, (212, 206, 192) if not lit else (236, 206, 156), .48 if lit else 0); s.rect(x, y0 + (y1 - y0) * f - 4, cw, 4, (150, 146, 134))
            s.rect(x, y0, cw, 4, (16, 17, 18))


def tex_window():
    s = Sheet(WREG); g = np.random.default_rng(3150); q = lambda i, n: ((i * 7 + 3) % n) / n                          # an even share of every kind is lit
    for i in range(8): window(s, f"W3_{i}", 3, .70, g, q(i, 8))
    for i in range(4): window(s, f"W4_{i}", 4, .72, g, q(i, 4))
    for i in range(8): window(s, f"W2_{i}", 2, .72, g, q(i, 8))
    for i in range(16): window(s, f"W1_{i}", 1, .70, g, q(i, 16))
    for i in range(2): window(s, f"BD_{i}", 2, None, g, i * .9); window(s, f"DH_{i}", 1, .5, g, i * .9, (30, 31, 34)); window(s, f"WB_{i}", 1, .68, g, i * .9, (62, 66, 72))
    return np.clip(s.a, .004, 1), normal_from(s.h, 1.0), np.dstack([np.ones((N, N)), s.r, np.zeros((N, N))]), np.clip(s.e, 0, 1)


# ------------------------------------------------------------------------------------------------ interior sheet
GOODS = [(206, 66, 48), (236, 190, 70), (54, 120, 82), (238, 232, 216), (52, 92, 150), (232, 130, 60), (150, 180, 110), (150, 54, 92), (86, 62, 46), (96, 168, 170)]


def shelf(s, g, x0, y0, w, h, rows, kind, back=(86, 62, 44), em=.5):
    """Shelves of bottles, jars, books or folded goods."""
    s.rect(x0, y0, w, h, back, .25); rh = h / rows
    for r in range(rows):
        b = y0 + (r + 1) * rh - 7; s.rect(x0, y0 + r * rh, w, 3, np.minimum(np.array(back) * 2.2, 255), .5); x = x0 + 4
        while x < x0 + w - 12:
            k = (GOODS if kind != "bottle" else [(120, 70, 30), (40, 92, 56), (214, 160, 80), (210, 224, 226), (150, 40, 36), (70, 60, 90)]); c = np.array(k[int(g.integers(len(k)))]); a, t = {"bottle": (11, .74), "jar": (22, .5), "book": (9, .7), "fold": (46, .42)}[kind]; a = int(a * g.uniform(.85, 1.25)); t = rh * t * g.uniform(.82, 1.1); a = min(a, x0 + w - 4 - x)
            if kind == "fold": [s.rect(x, b - (q + 1) * 9, a, 8, np.array(GOODS[int(g.integers(len(GOODS)))]), em) for q in range(max(1, int(t / 9)))]
            else:
                s.rect(x, b - t, a, t, c, em); s.rect(x, b - t, 2, t, np.minimum(c * 1.5, 255), em)
                if kind == "bottle": s.rect(x - 1, b - t, a + 2, t * .34, back, .25); s.rect(x + a * .3, b - t, a * .42, t * .36, c, em); s.rect(x + 1, b - t * .45, a - 2, t * .22, (236, 226, 200), em)
            x += a + int(g.integers(1, 7))
        s.rect(x0, b, w, 7, (134, 98, 66), .35)


def person(s, x, y, h, top, hair=(60, 40, 30)):
    """Distant figure standing with feet at y."""
    w = h * .13; s.rect(x - w * .8, y - h * .48, w * 1.6, h * .48, (48, 52, 64), .2); s.ball(x, y - h * .66, w * 1.35, h * .22, top, .35, 0, .7); s.ball(x, y - h * .92, w * .62, h * .085, (206, 156, 124), .45, 0, .7); s.ball(x, y - h * .96, w * .66, h * .06, hair, .2, 0, .7)


def lamps_row(s, xs, y, r, col, drop=True):
    for x in xs: (s.rect(x - 1, 0, 3, y, (40, 36, 34)) if drop else None); s.ball(x, y, r, r * .8, col, 1, .2, .95)


def tex_interior():
    s = Sheet(IREG); g = np.random.default_rng(32); rows = SHEETS["DC_Interior"][1]
    for k, (h, hm, wm, _) in IBANDS.items():
        r = slice(*rows[k]); fine, mid = noise(h, N, hm, wm, .3, 6, seed=41 + h), noise(h, N, hm, wm, 1.3, .2, seed=42 + h); y, x = np.mgrid[0:h, 0:N]; e, ro = .28, .5
        if k == "PLANK": b = (y // 16).astype(int); t = np.random.default_rng(5).random((h // 16, 8))[b, ((x + 173 * b) // 256) % 8]; gr = noise(h, N, hm * 12, wm * .6, 1.0, .5, seed=44); a = np.array([.56, .38, .24]) * (.62 + .36 * t + .30 * gr)[..., None]; a[(y % 16 < 1) | ((x + 173 * b) % 256 < 2)] *= .55
        elif k == "CEIL": a = np.array([.74, .72, .68]) * (.92 + .1 * mid)[..., None]; a[y % 48 < 3] *= .72; e, ro = .30, .9
        elif k == "PLASTER": a = np.array([.86, .84, .80]) * (.95 + .08 * mid)[..., None] * (1 - .18 * (y / h))[..., None]; e, ro = .36, .85
        elif k == "POLISH": a = np.array([.52, .51, .49]) * (.80 + .36 * mid + .06 * fine)[..., None]; e, ro = .22, .28
        else: a = np.array([.30, .24, .22]) * (.85 + .3 * mid)[..., None]; e, ro = .22, .6
        s.a[r] = a; s.e[r] = a * e * np.array([1.25, 1.02, .74]); s.r[r] = ro; s.h[r] = .5 + .2 * (fine - .5)
    s.use("CAFE", (232, 222, 204), .48); W, H = s.w, s.ht  # coffee bar: menu boards, machine, pastry case, plants
    s.rect(120, 40, 420, 100, (44, 46, 46), .3); [s.rect(140 + 140 * i, 56 + 16 * k, 110 - 22 * ((i + k) % 3), 5, (236, 230, 212), .7) for i in range(3) for k in range(5)]; shelf(s, g, 600, 50, 300, 120, 2, "jar", (150, 108, 72)); s.rect(60, 232, 860, 152, (160, 112, 72), .32); [s.rect(60 + 43 * i, 240, 2, 144, (110, 74, 46), .2) for i in range(21)]; s.rect(50, 222, 880, 12, (236, 232, 222), .6); s.rect(190, 168, 150, 54, (176, 182, 186), .5); s.rect(206, 178, 118, 16, (50, 52, 56), .2); [s.rect(208 + 32 * i, 206, 16, 14, W_, .6) for i in range(4)]
    s.rect(540, 164, 230, 58, (252, 240, 206), .8); [s.ball(560 + 27 * i, 210, 11, 8, ((196, 124, 56), (226, 172, 90), (150, 88, 44))[i % 3], .6) for i in range(8)]; person(s, 420, 250, 170, (70, 100, 90)); person(s, 850, 384, 210, (176, 80, 60)); lamps_row(s, (150, 340, 530, 720, 900), 44, 15, (255, 226, 160)); [s.line(x + 3 * i, 20, x + g.uniform(-34, 34), g.uniform(60, 130), 5, (70, 120, 66), .3) for x in (30, 980) for i in range(9)]
    s.use("OMA", (30, 62, 66), .32); W, H = s.w, s.ht      # teal room, purple light, bar of bottles, orange pendants
    [s.rect(x, 0, 3, H, (22, 48, 52), .25) for x in range(0, W, 42)]; shelf(s, g, 300, 90, 420, 150, 3, "bottle", (62, 36, 60), .62); s.rect(290, 78, 440, 9, (186, 90, 240), 1); s.rect(240, 262, 560, 122, (88, 50, 36), .3); s.rect(230, 250, 580, 13, (196, 130, 70), .5); [s.ball(280 + 75 * i, 318, 22, 9, (196, 66, 48), .4) for i in range(7)]; [s.rect(277 + 75 * i, 324, 5, 60, (24, 22, 24)) for i in range(7)]; person(s, 420, 276, 170, (196, 60, 90)); person(s, 620, 276, 176, (60, 60, 70)); lamps_row(s, range(70, 1000, 125), 60, 21, (255, 140, 48))
    for x, c in ((60, (236, 170, 60)), (150, (210, 70, 80)), (860, (230, 110, 60)), (940, (90, 180, 170))): s.rect(x, 110, 62, 84, (26, 22, 24), .05); s.rect(x + 6, 116, 50, 72, c, .5); s.paint(s.disc(x + 31, 150, 17), np.array(c) * .45, .3)
    s.rect(0, 300, 230, 84, (120, 44, 50), .3); s.rect(810, 300, 214, 84, (120, 44, 50), .3)
    s.use("PUB", (84, 60, 44), .34); W, H = s.w, s.ht; [s.rect(x, 0, 2, H, (54, 38, 28), .25) for x in range(0, W, 48)]; shelf(s, g, 260, 70, 470, 160, 3, "bottle", (52, 34, 26), .62); s.rect(440, 84, 110, 130, (170, 190, 190), .45); s.rect(200, 250, 600, 134, (96, 56, 34), .32); s.rect(190, 238, 620, 14, (176, 110, 62), .5); [s.rect(x, 190, 7, 48, (206, 196, 170), .6) for x in range(600, 700, 16)]; person(s, 380, 262, 172, (40, 42, 48)); lamps_row(s, (90, 300, 500, 700, 930), 52, 17, (255, 204, 124)); s.paint(s.text("script", "Richmond", 820, 110, 180, 60), (255, 190, 90), .95); s.rect(30, 110, 130, 84, (20, 22, 26)); s.rect(36, 116, 118, 72, (70, 130, 190), .8); s.rect(0, 290, 180, 94, (70, 40, 32), .3); s.rect(830, 290, 194, 94, (70, 40, 32), .3)
    s.use("NOODLE", (206, 136, 74), .42); W, H = s.w, s.ht; s.rect(0, 230, W, 154, (116, 62, 40), .3); s.rect(0, 222, W, 10, (226, 190, 130), .6); s.rect(150, 90, 210, 120, (72, 76, 78), .4); s.rect(160, 100, 190, 20, (255, 244, 216), 1); person(s, 226, 236, 130, W_); person(s, 300, 236, 124, (200, 60, 50)); [s.rect(20, 40 + 34 * i, 96, 24, (250, 236, 200), .6) for i in range(5)]; [s.ball(68, 52 + 34 * i, 16, 9, (190, 80, 40), .5) for i in range(5)]; shelf(s, g, 390, 60, 104, 150, 3, "jar", (140, 84, 50)); lamps_row(s, (80, 256, 430), 40, 20, (255, 190, 80))
    s.use("GALLERY", (238, 234, 226), .52); W, H = s.w, s.ht; [(s.rect(x, 84, 84, 110, (60, 52, 46), .2), s.rect(x + 6, 90, 72, 98, GOODS[i], .5), s.paint(s.disc(x + 42, 138, 26), np.array(GOODS[(i + 4) % 10]) * .9, .5)) for i, x in enumerate((34, 150, 266, 382))]; s.rect(40, 270, 180, 114, (196, 150, 100), .4); s.rect(280, 250, 190, 134, W_, .5); [s.rect(300 + 44 * i, 226, 26, 24, GOODS[i + 5], .5) for i in range(4)]; [s.ball(70 + 50 * i, 256, 17, 15, GOODS[i + 2], .5) for i in range(3)]; [s.ball(x, 10, 9, 6, W_, 1) for x in range(40, 512, 86)]
    s.use("BOUTIQUE", (240, 230, 214), .5); W, H = s.w, s.ht
    for x0, n in ((40, 22), (330, 20), (720, 24)):        # clothes rails
        s.rect(x0, 120, n * 10 + 10, 5, (60, 56, 52), .2); [s.rect(x0 + 6 + 10 * i, 126, 9, int(g.uniform(110, 170)), np.array(GOODS[int(g.integers(10))]) * g.uniform(.7, 1.05), .42) for i in range(n)]; [s.rect(x, 120, 5, 220, (60, 56, 52), .15) for x in (x0, x0 + n * 10 + 6)]
    shelf(s, g, 560, 90, 140, 200, 4, "fold", (206, 176, 140)); s.rect(130, 20, 300, 60, (236, 190, 170), .55); s.rect(570, 300, 120, 84, (176, 124, 78), .35); person(s, 300, 372, 220, (70, 96, 120)); person(s, 980, 378, 226, (206, 120, 70)); [s.ball(x, 10, 11, 7, (255, 240, 210), 1) for x in range(50, W, 92)]
    s.use("SALON", (244, 236, 232), .55); W, H = s.w, s.ht; [(s.rect(x, 80, 92, 140, (150, 110, 80), .3), s.rect(x + 7, 87, 78, 126, (196, 212, 216), .55), s.rect(x + 6, 74, 80, 7, (255, 244, 222), 1), s.rect(x + 22, 262, 52, 60, (60, 56, 60), .2), s.rect(x + 16, 306, 64, 22, (60, 56, 60), .2), s.rect(x + 43, 328, 9, 50, (150, 150, 150), .2)) for x in (30, 150, 270, 390)]; person(s, 130, 360, 200, (40, 40, 46)); s.rect(0, 226, W, 10, (196, 160, 120), .45)
    s.use("GOODS", (246, 214, 220), .55); shelf(s, g, 20, 70, 150, 200, 4, "jar", (226, 190, 180)); shelf(s, g, 340, 70, 152, 200, 4, "book", (226, 190, 180)); s.rect(190, 100, 130, 90, (236, 90, 130), .6); s.paint(s.text("round", "hello", 200, 120, 110, 46), W_, .9); s.rect(180, 280, 150, 104, (250, 246, 240), .5); person(s, 256, 296, 150, (60, 140, 140)); [s.ball(x, 12, 10, 7, (255, 220, 230), 1) for x in range(40, 512, 86)]
    s.use("LOBBY", (216, 206, 188), .46); W, H = s.w, s.ht; s.rect(0, 0, 250, H, (150, 98, 58), .36); [s.rect(0, y, 250, 2, (104, 66, 38), .2) for y in range(0, H, 18)]; s.rect(290, 110, 150, 130, (160, 164, 166), .4); [s.rect(296 + 29 * i, 116 + 25 * k, 25, 21, (190, 194, 196), .45) for i in range(5) for k in range(5)]; s.rect(520, 84, 120, 300, (176, 180, 182), .45); s.rect(579, 84, 3, 300, (60, 62, 66)); s.rect(560, 60, 40, 16, (20, 20, 22)); s.rect(574, 64, 10, 8, (255, 90, 50), 1); s.rect(40, 290, 170, 60, (70, 92, 110), .3); s.rect(30, 260, 190, 40, (80, 104, 122), .3); [s.rect(x, 8, 110, 10, (255, 244, 220), 1) for x in (60, 330, 600)]
    s.use("VACANT", (150, 146, 138), .26); W, H = s.w, s.ht; [s.rect(x, 0, 5, H, (118, 112, 104), .2) for x in range(0, W, 80)]; s.rect(0, 30, W, 14, (176, 180, 182), .25); s.rect(240, 230, 160, 12, (190, 150, 100), .3); [s.line(250 + 140 * i, 242, 236 + 170 * i, 384, 7, (160, 122, 80), .25) for i in (0, 1)]; s.ball(500, 60, 13, 16, (255, 240, 206), 1); s.rect(40, 300, 110, 84, (176, 140, 96), .25); s.rect(90, 110, 90, 274, (96, 94, 90), .15)
    s.use("SPA", (240, 210, 194), .52); W, H = s.w, s.ht; yy, xx = np.mgrid[0:H, 0:W] + .5; s.paint(np.clip(1 - np.abs(np.hypot((xx - 320) / 150, (yy - 300) / 220) - .97) * 60, 0, 1), (214, 120, 90), .6); shelf(s, g, 30, 90, 130, 180, 4, "jar", (232, 200, 180)); shelf(s, g, 480, 90, 130, 180, 4, "jar", (232, 200, 180)); s.rect(220, 262, 200, 122, (250, 240, 230), .5); s.rect(210, 252, 220, 12, (196, 140, 100), .5); person(s, 320, 272, 160, (150, 176, 156)); [s.ball(x, 40, 17, 14, (255, 232, 200), 1) for x in (110, 320, 530)]
    [s.line(190, 380, 190 + g.uniform(-34, 34), g.uniform(230, 300), 6, (84, 130, 84), .3) for _ in range(12)]
    return np.clip(s.a, .004, 1), normal_from(s.h, 1.6), np.dstack([np.ones((N, N)), s.r, np.zeros((N, N))]), np.clip(s.e, 0, 1)


# ------------------------------------------------------------------------------------------------ cladding, trim and ground sheets
def ramp(t, *cols):
    """Blend through sRGB byte colours with t in 0..1."""
    C = np.array(cols, float) / 255; t = np.clip(t, 0, 1) * (len(C) - 1); i = np.minimum(t.astype(int), len(C) - 2); f = (t - i)[..., None]; return C[i] * (1 - f) + C[i + 1] * f


def boards(h, n, y, x, joint, seed, L=1365):
    """Horizontal boards: row index, position within the board, butt-joint mask, per-board random."""
    p = h / n; r = np.minimum((y / p).astype(int), n - 1); off = np.random.default_rng(seed).integers(0, N, n)[r]; u = (x + off) % N; c = (u // (N // 3)).astype(int) % 3; j = (u % (N // 3)) < joint; return r, y / p - r, j, np.random.default_rng(seed + 1).random((n, 3))[r, c]


def siding_band(k, h, hm, wm):
    """albedo, height, roughness, metal for one cladding band."""
    n = lambda b=1.0, lo=0, hi=1e9, s=0: noise(h, N, hm, wm, b, lo, hi, 500 + 17 * s + len(k) * 7 + ord(k[0])); fine, mid = n(.3, 20, s=1), n(1.2, .3, s=2); y, x = np.mgrid[0:h, 0:N]; one = np.ones((h, N)); drip = noise(h, N, hm * .25, wm * 3, 1.1, .3, seed=77)
    if k == "LAP":                                      # fibre-cement lap, 15 courses to the storey
        r, f, j, t = boards(h, 15, y, x, 3, 9); a = (.90 + .05 * t + .05 * (mid - .5) + .04 * (fine - .5)) * (1 - .05 * np.clip(drip - .6, 0, 1) * 4); a = a * np.where(f > .88, .70, 1) * np.where(j, .90, 1); return np.dstack([a, a, a * .995]), .9 * f - 1.2 * (f > .90) + .05 * fine, .74 * one, 0
    if k == "CEDAR":                                    # clear-finished tongue and groove, 22 boards to the storey
        r, f, j, t = boards(h, 22, y, x, 2, 19); gr = noise(h, N, hm * 9, wm * .45, 1.0, .5, seed=61); a = ramp(.10 + .55 * t + .55 * (gr - .5) + .3 * (mid - .25), (118, 66, 34), (156, 94, 50), (188, 122, 70), (208, 148, 92)); a *= (np.where((f < .07) | (f > .93), .55, 1) * np.where(j, .6, 1))[..., None]; return a, .3 * gr + .7 * ((f > .08) & (f < .92)), .58 + .10 * gr, 0
    if k == "PANEL":                                    # flush fibre-cement panels with dark open joints
        u, v = x % 683, y % 128; d = np.minimum(np.minimum(u, 683 - u), np.minimum(v, 128 - v) * 1.6); t = np.random.default_rng(4).random((2, 3))[(y // 128).astype(int), (x // 683).astype(int) % 3]; a = (.91 + .03 * t + .05 * (mid - .5)) * np.where(d < 2.0, .45, 1); return np.dstack([a] * 3), 1.0 * (d > 2.5) + .04 * fine, .52 + .08 * mid, 0
    if k == "RIB":                                      # fine horizontal corrugation
        p = (np.sin(2 * math.pi * y / (h / 25)) + 1) / 2; lap = np.clip(1 - np.abs(x % 1024 - 512) / 2, 0, 1); a = (.62 + .36 * p) * (.94 + .12 * (mid - .3)) * (1 - .25 * lap); return np.dstack([a, a, a]), p, .42 + .12 * mid, .55
    if k == "ROMAN":                                    # long thin painted brick
        R, C = 24, 20; ry = y / h * R; r = ry.astype(int); xs = (x / N * C + (r % 2) * .5) % C; c = xs.astype(int); ex, ey = np.minimum(xs - c, 1 - xs + c) * N / C, np.minimum(ry - r, 1 - ry + r) * h / R; j = np.clip(2.2 - np.minimum(ex, ey * 1.1), 0, 1); t = np.random.default_rng(23).random((R, C))[r, c]; a = (.84 + .14 * t + .08 * (fine - .5)) * (1 - .34 * j) * (.96 + .08 * mid); return np.dstack([a, a * .99, a * .97]), (1 - j) * (.8 + .2 * t) + .1 * fine, .78 * one, 0
    if k == "CMU":                                      # painted block, 12 courses, 19 to the row
        cw, ch = N / 19, h / 12; rw = (y // ch).astype(int); xs = x + .5 * cw * (rw % 2); ex, ey = np.minimum(xs % cw, cw - xs % cw), np.minimum(y % ch, ch - y % ch); j = np.clip(2.0 - np.minimum(ex, ey), 0, 1); a = (.93 + .06 * (fine - .5) + .07 * (mid - .5)) * (1 - .20 * j); return np.dstack([a] * 3), .4 * fine * (1 - j) - .8 * j, .62 * one, 0
    if k == "STUCCO": a = (.95 + .04 * mid + .07 * (fine - .5)) * (1 - .06 * np.clip(drip - .55, 0, 1) * 4) * np.where(x % 1024 < 2, .8, 1); return np.dstack([a, a * .995, a * .985]), .6 * fine + .2 * mid, .90 * one, 0
    u = x % 32; lo = h - 9 - 7 * np.abs(np.sin(math.pi * (x / 32))); a = (.92 + .05 * mid) * np.where(u < 2, .55, 1) * np.where(y > lo, .42, 1); return np.dstack([a] * 3), (u > 2) * .8 - (y > lo) * .6, .68 * one, 0                                                     # BOARD: vertical boards with a scalloped foot


def trim_band(k, h, hm, wm):
    n = lambda b=1.0, lo=0, hi=1e9, s=0: noise(h, N, hm, wm, b, lo, hi, 100 + 17 * s + len(k) * 7 + ord(k[0])); fine, mid = n(.3, 20, s=1), n(1.2, .4, s=2); y, x = np.mgrid[0:h, 0:N]; one = np.ones((h, N))
    if k in ("STEEL", "METAL"): a = one * (.90 + .12 * (mid - .2)); return np.dstack([a] * 3), .5 + .1 * fine, .44 + .16 * mid, .25 if k == "STEEL" else .55
    if k == "PAINT": a = .92 + .08 * mid + .04 * (fine - .5); return np.dstack([a] * 3), .5 + .1 * fine, .48 + .12 * mid, 0
    if k == "CORR": p = (np.sin(2 * math.pi * y / (h / 16)) + 1) / 2; a = (.58 + .40 * p) * (.92 + .14 * (mid - .3)); return np.dstack([a] * 3), p, .40 + .15 * mid, .45
    if k == "CONC":                                     # board-formed: lift lines, tie holes, faint grain
        b = (y // 19.2).astype(int); t = np.random.default_rng(8).random(h // 19 + 2)[b]; gr = noise(h, N, hm * 9, wm * .5, 1.0, .5, seed=71); d = np.hypot((x % 256) - 128, (y % 192) - 96); a = (.84 + .07 * t + .08 * (mid - .5) + .07 * (gr - .5) + .06 * (fine - .5)) * np.where(y % 19.2 < 1.2, .84, 1) * np.where(d < 4, .5, 1); return np.dstack([a, a * .99, a * .97]), .3 * gr + .3 * t - .6 * (d < 4) + .2 * fine, .88 * one, 0
    if k == "CANVAS": st = (x // 32) % 4; c = np.array([(.22, .21, .20), (.66, .58, .44), (.22, .21, .20), (.42, .36, .28)])[st]; return c * (.92 + .12 * mid)[..., None], .5 + .2 * fine, .92 * one, 0
    if k == "WOOD": r, f, j, t = boards(h, 8, y, x, 3, 31); gr = noise(h, N, hm * 12, wm * .5, 1.0, .5, seed=62); a = (.62 + .30 * t + .45 * (gr - .4)) * np.where((f < .05) | (f > .95), .5, 1) * np.where(j, .6, 1); return np.dstack([a, a * .97, a * .92]), gr + .5 * ((f > .06) & (f < .94)), .76 * one, 0
    if k == "SEAM": p = np.abs(x % 102.4 - 51) < 2; a = one * (.90 + .10 * mid) * np.where(p, .74, 1); return np.dstack([a] * 3), p * .8 + .05 * fine, .42 + .14 * mid, .25
    g = np.random.default_rng(77); hgt, hue = np.zeros((h, N)), np.zeros((h, N))                                                        # LEAF: overlapping leaves over shadow
    for i in range(5200):
        cx, cy, a_, l, w_ = g.uniform(0, N), g.uniform(0, h), g.uniform(0, 2 * math.pi), g.uniform(13, 24), g.uniform(6, 11); R_ = 26; xs, ys = (np.arange(-R_, R_ + 1) + int(cx)) % N, (np.arange(-R_, R_ + 1) + int(cy)) % h; v, u = np.mgrid[-R_:R_ + 1, -R_:R_ + 1]; p, q = u * math.cos(a_) + v * math.sin(a_), -u * math.sin(a_) + v * math.cos(a_); m = (p / l) ** 2 + (q / w_ * (1 + .5 * np.abs(p / l))) ** 2 < 1; z = .15 + .85 * i / 5200; ix = np.ix_(ys, xs); hgt[ix] = np.where(m, z - .10 * (np.abs(q) < .9), hgt[ix]); hue[ix] = np.where(m, g.random(), hue[ix])
    return ramp(.15 + .55 * hue + .25 * hgt, (30, 50, 22), (58, 88, 36), (92, 124, 52), (136, 158, 78)) * (.30 + .75 * hgt)[..., None], hgt, .70 * one, 0


def ground_band(k, h, hm, wm):
    n = lambda b=1.0, lo=0, hi=1e9, s=0: noise(h, N, hm, wm, b, lo, hi, 300 + 13 * s + ord(k[0]) + len(k)); fine, mid = n(.25, 30, s=1), n(1.3, .3, s=2); y, x = np.mgrid[0:h, 0:N]; one = np.ones((h, N))
    if k == "ROOF":                                     # white single-ply membrane
        d = np.clip((n(1.3, .15, 4, 3) - .55) * 3.0, 0, 1); lap = np.clip(1 - np.abs(x % 341.3 - 170) / 2.0, 0, 1); a = .84 - .08 * d * (.6 + .6 * fine) - .12 * lap + .04 * (fine - .5); return np.dstack([a * .99, a, a * .99]), .2 * fine + .5 * lap - .2 * d, .62 + .25 * d, 0
    if k == "FLAG":                                     # 1.5 m concrete flags, tooled joints
        g = np.maximum(np.clip(1 - (np.minimum(x % 512, 512 - x % 512) - 2) / 2, 0, 1), np.clip(1 - (np.minimum(y % (h / 2), h / 2 - y % (h / 2)) - 1.5) / 1.5, 0, 1)); a = .62 + .10 * (mid - .5) + .14 * (fine - .5); a = np.where(n(.0, 6, 13, 3) > .96, a * .8, a) * (1 - .45 * g); return np.dstack([a, a * .985, a * .95]), .4 * fine + .3 * mid - .9 * g, .90 - .06 * mid, 0
    if k == "FELT": lap = np.clip(1 - np.abs(y % (h / 4) - h / 8) / 1.5, 0, 1); a = .24 + .07 * (mid - .5) + .10 * (fine - .5) + .05 * lap; return np.dstack([a, a * .99, a * .98]), .6 * fine + .5 * lap, .93 * one, 0
    if k == "SOIL": a = .5 * fine + .3 * mid; return ramp(a + .1, (38, 28, 20), (78, 58, 40), (112, 86, 60)), fine, .97 * one, 0
    st = np.clip(1 - np.abs(x % 512 - 256) / 8, 0, 1) > .2; a = .28 + .09 * (mid - .5) + .18 * (fine - .5); a = np.where(st, .70 + .2 * (fine - .5), a); return np.dstack([a, a * .99, a * .97]), .8 * fine, .94 * one, 0                                                        # ASPH with stall lines


def sheet(mat, fn, ks):
    al, nr, om = np.zeros((N, N, 3)), np.zeros((N, N, 3)), np.ones((N, N, 3)); bands, rows = SHEETS[mat]
    for k, (h, hm, wm, _) in bands.items():
        r = slice(*rows[k]); t = fn(k, h, hm, wm); al[r] = np.clip(t[0], .004, 1); nr[r] = normal_from(t[1], ks.get(k, 1.6)); om[r, :, 0] = np.clip(.72 + .5 * blur(t[1], 2), .6, 1); om[r, :, 1] = np.clip(t[2], .05, 1); om[r, :, 2] = t[3]
    return al, nr, om


def textures():
    """Material -> (albedo, normal, ORM[, emission]), every sheet 2048 x 2048."""
    return {"DC_Siding": sheet("DC_Siding", siding_band, {"RIB": 2.6, "LAP": 2.0, "ROMAN": 2.2}), "DC_TrimMetal": sheet("DC_TrimMetal", trim_band, {"PAINT": .4, "STEEL": .5, "METAL": .4, "CORR": 3.0, "LEAF": 3.0}), "DC_RoofGround": sheet("DC_RoofGround", ground_band, {}),
            "DC_Window": tex_window(), "DC_Interior": tex_interior(), "DC_Signage": tex_signage()}


# ------------------------------------------------------------------------------------------------ Blender: materials, objects, export
def load_img(tmp, name, a, data):
    """Write the PNG to disk, load it, reload it from disk, then pack: generated buffers can embed black in 5.3."""
    p = tmp / f"{name}.png"; write_png(p, a); im = bpy.data.images.load(str(p)); im.name = name; im.colorspace_settings.name = "Non-Color" if data else "sRGB"; im.reload(); im.pack(); return im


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
        if len(t) > 3: L(node(load_img(tmp, name + "_emission", t[3], False)), bs.inputs["Emission Color"]); bs.inputs["Emission Strength"].default_value = LIT[name]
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
        g = m["name"] in GLASS; m.pop("alphaCutoff", None); m["alphaMode"] = "BLEND" if g else "OPAQUE"; m["doubleSided"] = g; t = m["pbrMetallicRoughness"].get("metallicRoughnessTexture")
        if t: m["occlusionTexture"] = {"index": t["index"]}
    s = json.dumps(j, separators=(",", ":")).encode(); s += b" " * (-len(s) % 4); path.write_bytes(struct.pack("<4sII", b"glTF", 2, 20 + len(s) + len(rest)) + struct.pack("<I4s", len(s), b"JSON") + s + rest)


# ------------------------------------------------------------------------------------------------ checks
OBJECTS = ("DivCrossing_Village3150", "DivCrossing_Metal3121", "DivCrossing_Omas3131", "DivCrossing_Richmond3203", "DivCrossing_Village3233", "DivCrossing_32D", "DivCrossing_Site")
MARKERS = "DivCrossing32_Markers"
KINDS = ("BOX_", "FLOOR_", "PROP_", "POLE_")
# The game drops city-shell triangles whose centre lies inside these (x, z, width, depth) rectangles
SHELL_CUT = {"south 3150": (-875.45, 656.50, 65.45, 24.00), "south 3212": (-791.85, 657.40, 15.90, 29.50), "north 3121 + 3131": (-846.50, 615.90, 30.00, 23.40), "north 3203": (-802.20, 617.50, 15.39, 22.00), "north 3233": (-786.81, 619.30, 37.90, 21.20)}


def inside(p, ring): return sum(((a[1] > p[1]) != (b[1] > p[1])) and p[0] < (b[0] - a[0]) * (p[1] - a[1]) / (b[1] - a[1]) + a[0] for a, b in zip(ring, ring[1:] + ring[:1])) % 2 == 1


def check_geometry():
    """Everything that can be proved without Blender. Returns the triangle count."""
    tris, stats, mats = 0, {}, {}; lo, hi = np.full(3, 1e9), np.full(3, -1e9)
    for m, regs in (("DC_Interior", IREG), ("DC_Signage", SREG), ("DC_Window", WREG)):                # pictures must not overlap each other
        seen = np.zeros((N // 16, N // 16), int)
        for n, (x, y, w, h) in regs.items(): assert x + w <= N and y + h <= (SW_Y if m == "DC_Signage" else N), n; seen[y // 16:(y + h) // 16, x // 16:(x + w) // 16] += 1
        assert seen.max() == 1, f"{m} pictures overlap"
    for (o, m), b in BUCKETS.items():
        v = np.array(b.v); assert np.isfinite(v).all() and np.isfinite(np.array(b.uv)).all(), (o, m); assert len(b.v) == len(b.uv) == len(b.c) and len(b.f) == len(b.s), (o, m)
        t = sum(len(f) - 2 for f in b.f); tris += t; stats[o] = stats.get(o, 0) + t; mats[m] = mats.get(m, 0) + t; lo, hi = np.minimum(lo, v.min(0)), np.maximum(hi, v.max(0)); assert min(np.linalg.norm(normal([v[i] for i in f])) for f in b.f) > 1e-7, (o, m, "degenerate face"); vv = np.array(b.uv)[:, 1]; assert vv.min() >= 0 and vv.max() <= 1, (o, m, "v leaves the sheet")
    kinds = {k: sum(m[0].startswith(k) for m in MARK) for k in KINDS}
    print(f"lowest grade {DEM_MIN:.2f}, skirt {Y_SKIRT:.2f} ({DEM_MIN - Y_SKIRT:.2f} m below it)"); print("triangles", stats, "total", tris); print("by material", mats); print("markers", len(MARK), kinds); print("bounds", lo.round(3), hi.round(3)); print("floors", {n: round(f, 2) for n, _, _, _, f in DOORS})
    assert set(stats) == set(OBJECTS) and set(mats) == set(MATS), (set(OBJECTS) ^ set(stats), set(MATS) ^ set(mats)); check_bounds(lo, hi); check_footprints(); check_cuts(); check_markers(); assert MIN_TRIS <= tris <= MAX_TRIS, f"{tris} triangles"; assert all(kinds.values()); return tris


def check_bounds(lo, hi):
    for got, a, b, what in ((lo[0], -875.5, -875.1, "west"), (hi[0], -749.3, -748.9, "east"), (lo[2], 616.0, 616.3, "north"), (hi[2], 686.5, 687.0, "south"), (lo[1], Y_SKIRT - .01, Y_SKIRT + .01, "foundation"), (hi[1], AT + 1.5, AT + 3.0, "top")): assert a <= got <= b, f"{what}: {got:.3f} outside {a:.3f} .. {b:.3f}"
    assert DEM_MIN - Y_SKIRT >= 1.15


def check_footprints():
    """No building part above grade strays more than .7 m outside its survey ring, save signs, awnings, canopies and things on the sidewalk; none touches a neighbour."""
    near = {"3105": (-900, -847.14, 600, 645), "Artisan": (-748.56, -700, 600, 645), "OK Chicken": (-773.02, -740, 655, 690), "23200-B2": (-799.99, -786.43, 608.90, 617.38), "23400-B2": (-752.9, -748.53, 613.83, 618.77), "11100-B1": (-860, -800, 590, 607.21)}
    for (o, m), b in BUCKETS.items():
        v = np.array(b.v)
        for n, (x0, x1, z0, z1) in near.items(): bad = (v[:, 0] > x0 + .02) & (v[:, 0] < x1 - .02) & (v[:, 2] > z0 + .02) & (v[:, 2] < z1 - .02); assert not bad.any(), (o, m, n, v[bad][:3])
        kerb = (v[:, 2] > 643.05) & (v[:, 2] < 654.9); assert not kerb.any(), (o, m, "stands in the street", v[kerb][:3])
    for k, ring in RINGS.items():                       # the cut floor must stand clear of the ground under every building
        for x in np.arange(SURVEYED[k][0] + 1, SURVEYED[k][1] - 1, 1.5):
            for z in np.arange(SURVEYED[k][2] + 1, SURVEYED[k][3] - 1, 1.5):
                if inside((x, z), ring) and (k != "A" or z < 668.5):
                    F = max((p[1] + s[1] / 2 for n, p, R, s in MARK if n.startswith("FLOOR") and abs(x - p[0]) < s[0] / 2 and abs(z - p[2]) < s[2] / 2 and p[1] < DEM_MIN + 2.5), default=None); assert F is None or dem(x, z) < F - .01, f"terrain breaks through {k} at {x:.1f}, {z:.1f}: {dem(x, z):.2f} over {F:.2f}"


def check_cuts():
    """Every shell_cut covers its own footprints whole and takes no corner or centre of anybody else's."""
    st = {k: False for k in RINGS}; own = {"south 3150": "A", "south 3212": "G", "north 3121 + 3131": "BC", "north 3203": "D", "north 3233": "E"}
    for f in json.loads((ROOT / "data/buildings.geojson").read_text())["features"]:
        g = f["geometry"]; c = g["coordinates"][0] if g["type"] == "Polygon" else g["coordinates"][0][0]; P = [PROJ.xz(*q[:2]) for q in c[:-1]]; mid = tuple(np.mean(P, 0)); i = f["properties"]["BLDG_ID"]; mine = next((k for k, v in IDS.items() if v == i), None)
        for n, (x, z, w, d) in SHELL_CUT.items():
            hit = [x <= p[0] <= x + w and z <= p[1] <= z + d for p in P + [mid]]
            if mine and mine in own[n]: assert all(hit), (n, i, "not wholly covered"); st[mine] = True
            else: assert not any(hit), (n, "also cuts", i)
    assert all(st.values()), st


def check_markers():
    """Every collider is a right-handed, unsheared box with real size; each doorway is level, open and clear; props miss the city's trees."""
    for n, p, R, s in MARK: assert np.allclose(R.T @ R, np.eye(3), atol=1e-6) and np.linalg.det(R) > .999 and min(s) > .01, n
    for n, p, R, s in MARK:
        if n.startswith(("PROP", "POLE")):
            for x, z in STREET: l = np.abs(R.T @ (V(x, p[1], z) - np.array(p))) - np.array(s) / 2 * (1 if n.startswith("PROP") else .18); assert np.hypot(max(l[0], 0), max(l[2], 0)) > .22, f"{n} at {p[0]:.1f}, {p[2]:.1f} stands in the tree or pole at {x}, {z}"
    for name, w, a, b, F in DOORS:
        for u in (a + .28, (a + b) / 2 - .05):
            for d in np.linspace(1.6, -1.6, 33):        # a walker .5 m wide and 1.8 m tall going straight in
                q = w.p(u, 0, d); y = walk(q[0], q[2])
                if d < .06: assert abs(walk(*w.xz(u, .3)) - F) < .13, f"{name}: step of {walk(*w.xz(u, .3)) - F:+.2f} m at the door"; y = F
                for n, p, R, s in MARK:
                    if n.startswith(("BOX_", "PROP_", "POLE_")): l = np.abs(R.T @ (V(q[0], y + 1.0, q[2]) - np.array(p) - (V(0, s[1] / 2, 0) if n.startswith("POLE") else 0))) - np.array(s) / 2 * (1 if not n.startswith("POLE") else V(.18, 1, .18)); assert not (l[0] < .22 and l[1] < .8 and l[2] < .22), f"{n} blocks {name} at {d:+.2f} m"
        c = w.p((a + b) / 2, F + .2, -1.0); assert any(n.startswith("FLOOR") and (np.abs(R.T @ (V(c[0], F - .05, c[2]) - np.array(p))) < np.array(s) / 2 + .01).all() for n, p, R, s in MARK), f"{name} has no floor"


def verify_glb(path):
    data = path.read_bytes(); n = struct.unpack_from("<I", data, 12)[0]; g = json.loads(data[20:20 + n]); blob = data[28 + n:]; tris, lo, hi = 0, np.full(3, 1e9), np.full(3, -1e9); names = {q["name"]: q for q in g["nodes"]}
    for q in (*OBJECTS, MARKERS): assert q in names, f"missing node {q}"
    for q in OBJECTS: assert not any(k in names[q] for k in ("translation", "rotation", "scale", "matrix")), f"{q} is not at the origin"
    kids = [g["nodes"][i]["name"] for i in names[MARKERS]["children"]]; assert len(kids) == len(MARK) and all(sum(k.startswith(p) for k in kids) for p in KINDS)
    for m in g["meshes"]:
        for p in m["primitives"]:
            a = g["accessors"][p["attributes"]["POSITION"]]; tris += g["accessors"][p["indices"]]["count"] // 3; lo, hi = np.minimum(lo, a["min"]), np.maximum(hi, a["max"]); mat = g["materials"][p["material"]]["name"]; assert "TEXCOORD_0" in p["attributes"] and ("COLOR_0" in p["attributes"] or mat in GLASS), mat
    check_bounds(lo, hi); assert MIN_TRIS <= tris <= MAX_TRIS, tris; mats = {m["name"]: m for m in g["materials"]}; assert set(mats) == set(MATS), sorted(mats)
    for k, (_, al, _) in GLASS.items(): assert mats[k]["alphaMode"] == "BLEND" and abs(mats[k]["pbrMetallicRoughness"]["baseColorFactor"][3] - al) < .01
    for k, m in mats.items():
        if k not in GLASS: assert "baseColorTexture" in m["pbrMetallicRoughness"] and "metallicRoughnessTexture" in m["pbrMetallicRoughness"] and "normalTexture" in m and "occlusionTexture" in m, f"{k} lost a map"
    for k in LIT: assert "emissiveTexture" in mats[k], k
    assert len(g["images"]) == 21, len(g["images"]); tmp = Path(tempfile.mkdtemp(prefix="divx_verify_"))
    try:
        for i, im in enumerate(g["images"]):
            bv = g["bufferViews"][im["bufferView"]]; raw = blob[bv.get("byteOffset", 0):bv.get("byteOffset", 0) + bv["byteLength"]]; assert raw[:8] == b"\x89PNG\r\n\x1a\n", im.get("name"); p = tmp / f"{i}.png"; p.write_bytes(raw); q = bpy.data.images.load(str(p)); q.colorspace_settings.name = "Non-Color"; a = np.empty(len(q.pixels), np.float32); q.pixels.foreach_get(a); a = a.reshape(-1, q.channels)[:, :3]
            print(f"  PNG {im.get('name', i):<26} {q.size[0]}x{q.size[1]}  max {a.max() * 255:.0f}  mean {a.mean() * 255:.0f}  {len(raw) / 1e6:.2f} MB"); assert tuple(q.size) == (N, N) and a.max() > .5 and a.std() > .005, f"{im.get('name')} is black, flat or the wrong size"; bpy.data.images.remove(q)
    finally: shutil.rmtree(tmp, ignore_errors=True)
    print(f"RESULT {path.name}: {tris} tris, {len(mats)} materials, {len(g['images'])} PNGs, {len(kids)} markers, {len(data) / 1e6:.1f} MB, bounds {lo.round(2)} .. {hi.round(2)}")


# ------------------------------------------------------------------------------------------------ inspection sheet
VIEWS = [("nw_31st_and_division", (-889.0, 43.4, 643.5), (-862.0, 47.6, 661.0), 24, 1.0), ("north_side_32nd_corner", (-801.0, 43.6, 656.0), (-800.5, 45.9, 636.0), 17, 1.0),            # name, eye, target, lens, daylight
         ("aerial_from_southeast", (-738.0, 84.0, 722.0), (-814.0, 44.0, 652.0), 30, 1.0), ("dusk_division_looking_west", (-770.5, 43.7, 652.5), (-800.0, 46.4, 648.0), 19, .10)]


def studio_ground():
    """Street and sidewalk for the render only: rows of (x, y, z) quads draped on the DEM, with the kerbs where the game has them."""
    out = []; cut = lambda a, b, n: np.linspace(a, b, n + 1)
    for name, xs, zs, lift in (("Street", cut(-900, -725, 35), cut(605, 700, 19), .02), ("Sidewalk", cut(-847, -811.5, 9), cut(638.5, 643.2, 1), WALK), ("Sidewalk", cut(-803, -749, 12), cut(638.5, 643.8, 1), WALK), ("Sidewalk", cut(-876.5, -803.3, 16), cut(654.3, 658.2, 1), WALK), ("Sidewalk", cut(-794.6, -774, 5), cut(654.3, 658.2, 1), WALK), ("Sidewalk", cut(-811.3, -803.4, 1), cut(658.2, 686, 7), WALK), ("Sidewalk", cut(-794.6, -791, 1), cut(658.2, 686, 7), WALK), ("Sidewalk", cut(-817, -811.6, 1), cut(615, 638.5, 5), WALK), ("Sidewalk", cut(-803.9, -801.8, 1), cut(615, 638.5, 5), WALK), ("Sidewalk", cut(-876.5, -873.8, 1), cut(658.2, 684, 6), WALK)):
        out += [(name, [(x, dem(x, z) + lift, z) for x, z in ((a, d), (b, d), (b, c), (a, c))]) for a, b in zip(xs, xs[1:]) for c, d in zip(zs, zs[1:])]
    return out


def render_sheet(out):
    """Re-import the exported file into an empty scene and render what the game will get."""
    bpy.ops.wm.read_factory_settings(use_empty=True); bpy.ops.import_scene.gltf(filepath=str(OUT)); out.mkdir(parents=True, exist_ok=True); sc = bpy.context.scene; B = lambda p: Vector((p[0], -p[2], p[1]))
    for name, c in (("Street", (.065, .065, .07, 1)), ("Sidewalk", (.34, .33, .31, 1))):
        Q = [q for n, q in studio_ground() if n == name]; me = bpy.data.meshes.new(name); me.from_pydata([B(p) for q in Q for p in q], [], [tuple(range(4 * i, 4 * i + 4)) for i in range(len(Q))]); m = bpy.data.materials.new(name); m.use_nodes = True
        m.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = c; m.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = .9; me.materials.append(m); sc.collection.objects.link(bpy.data.objects.new(name, me))
    w = bpy.data.worlds.new("Sky"); w.use_nodes = True; bg = w.node_tree.nodes["Background"]; sc.world = w; sun = bpy.data.lights.new("Sun", "SUN"); sun.color = (1, .94, .85); sun.angle = math.radians(2); so = bpy.data.objects.new("Sun", sun); sc.collection.objects.link(so)
    cam = bpy.data.objects.new("Cam", bpy.data.cameras.new("Cam")); cam.data.clip_end = 500; sc.collection.objects.link(cam); sc.camera = cam; sc.render.engine = "CYCLES"; sc.cycles.samples = 64; sc.cycles.use_denoising = True; sc.cycles.transparent_max_bounces = 16
    sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = 960, 640, 100; sc.render.image_settings.file_format = "PNG"; sc.view_settings.view_transform = "AgX"; tiles = []
    for name, at, to, lens, day in VIEWS:
        cam.location = B(at); cam.rotation_euler = (B(to) - B(at)).to_track_quat("-Z", "Y").to_euler(); cam.data.lens = lens; rear = name.startswith("aerial")
        so.rotation_euler = Vector(B((-.45, -.75, -.45) if rear else (-.50, -.62, .45) if "31st" in name else (.45, -.62, -.45))).to_track_quat("-Z", "Y").to_euler(); sun.energy = 3.4 if day > .5 else 0.0; bg.inputs[0].default_value = (.42, .55, .78, 1) if day > .5 else (.16, .20, .42, 1); bg.inputs[1].default_value = .9 if day > .5 else .35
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
    bpy.ops.wm.read_factory_settings(use_empty=True); build(); tmp = Path(tempfile.mkdtemp(prefix="divx_tex_"))
    try:
        to_objects(make_materials(tmp, textures())); OUT.parent.mkdir(parents=True, exist_ok=True)
        bpy.ops.export_scene.gltf(filepath=str(OUT), export_format="GLB", export_yup=True, export_apply=False, export_image_format="AUTO", export_tangents=True, export_vertex_color="ACTIVE", export_all_vertex_colors=False, export_animations=False, export_cameras=False, export_lights=False)
        patch_glb(OUT); verify_glb(OUT)
    finally: shutil.rmtree(tmp, ignore_errors=True)
    if RENDER: render_sheet(RENDER)


if __name__ == "__main__":
    main()
