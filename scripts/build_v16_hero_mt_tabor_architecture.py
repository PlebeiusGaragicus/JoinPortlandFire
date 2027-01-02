#!/usr/bin/env python3
"""
V16  MT. TABOR PARK HISTORIC ARCHITECTURE KIT  (three 1911 gatehouses, Visitor Center, 1928 comfort station, crater amphitheater, signs, statue)
------------------------------------------------------------------------------------------------------------------------------------------------
Blender --background --python scripts/build_v16_hero_mt_tabor_architecture.py [-- --render /tmp/v16_hero_mt_tabor_sheet] [--out x.glb]
python3 scripts/build_v16_hero_mt_tabor_architecture.py --dry-run [--textures DIR]     geometry, burial, clearance, budget, texture checks; no Blender

Water surfaces, basin linings, balustrade lamps, the West Overlook and the Derby arch belong to mt_tabor_hero_park.gd and are not repeated here.

Sources (looked at, not invented):
  data/buildings.geojson            lot 1S2E05-100: B18 Gatehouse 5, B17 Outlet and B16 Inlet Gatehouse 6, B21 park office, B20 comfort station
  mt_tabor_park_hero.json           reservoir rings; Reservoir 6 has a notch in each long side where its gatehouse stands
  sim_runtime.json, terrain_roads_v4.glb   the DEM, and the coarser terrain that is really drawn: they differ by up to 4 m on these slopes, so every
                                    foundation is cut 1.5 m below the lower one and every floor set above the higher one
  Mount Tabor Reservoirs Historic Structures Report, City of Portland, 2009    sizes, opening counts, steps, balconies, fence and lamp design, photos
  National Register 03001446 (reservoirs) and the Mount Tabor Park nomination  the comfort station, the office, the amphitheater, the Scott terrace
  oregonhikers.org, portland.gov    photographs of the Visitor Center, comfort station, amphitheater risers and the Scott statue

Where the brief and the evidence disagree, the evidence wins. The gatehouses are cast concrete in a block pattern under corbelled, crenellated
parapets with flat membrane roofs: no buff brick, no green tile, no hip roof, no balustraded deck, no carved entablature. Gatehouse 5 is an oval of
40 by 24.5 ft with round-arched openings, both Gatehouses 6 are rectangular with square-headed ones, and the Inlet is painted white. The Visitor
Center is a lap-sided office with a mossy gable roof and the restroom is a stuccoed Tudor cottage; neither is basalt and shingle. Building
1S2E06AD-11200-B2 is the garage of the house at 6133 SE Main St, 120 m from the water, so it is left alone.
Kept behind BRIEF_ADDITIONS because the brief asks for them although no source shows them in place today: the bronze WATER BUREAU 1911 tablets, the
trail map kiosk, the two gateway signs at SE 60th, and Harvey Scott, who stood on the summit at x = 2312, outside the rendered world, until he was
pulled down in October 2020 (the City deaccessioned the statue in March 2025). He is placed on the highest rendered crest instead. The twin-globe
fence lamps show the 1911 state; only their posts survive.

Geometry is authored in Godot world metres (x east, y up, z south) and exported 1:1, so the GLB mounts at Vector3.ZERO.
Collider volumes travel as empties under MtTaborArch_Markers (BOX_, FLOOR_, PROP_, POLE_; scale = size; POLE origin = foot).
"""
import json
import math
import os
import shutil
import struct
import sys
import tempfile
import zlib
from pathlib import Path

try:
    import numpy as np
except ImportError:                                     # the system python3 has no numpy: borrow the interpreter Blender ships (not Blender itself)
    _py = sorted(Path("/Applications/Blender.app/Contents/Resources").glob("*/python/bin/python3.*"))
    if _py and "TABOR_REEXEC" not in os.environ:
        os.execve(str(_py[-1]), [str(_py[-1]), *sys.argv], {**os.environ, "TABOR_REEXEC": "1"})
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
ASSETS = ROOT / "godot_sim" / "assets_v4"
OUT = arg("--out", ASSETS / "v16_hero_mt_tabor_architecture.glb").resolve()
RENDER = arg("--render")
ROOT_NAME = "MtTaborArch_Markers"
MIN_TRIS, MAX_TRIS = 14000, 17500
BRIEF_ADDITIONS = True
N = 2048                                                # every texture is N x N
BURY = 1.50                                             # every foundation goes at least this far below the ground
X_MAX = 2115.0                                          # edge of the usable terrain

# ------------------------------------------------------------------------------------------------ ground: the DEM and the drawn terrain
_rt = json.loads((ROOT / "godot_sim/data/sim_runtime.json").read_text())["dem"]
_D = np.array(_rt["heights"], float).reshape(_rt["ny"], _rt["nx"])
PARK = json.loads((ROOT / "godot_sim/data/mt_tabor_park_hero.json").read_text())
RES = {r["number"]: r for r in PARK["reservoirs"]}


def dem(x, z):
    """Same bilinear sample as WorldData._sample_dem()."""
    fx = (x - _rt["xmin"]) / (_rt["xmax"] - _rt["xmin"]) * (_rt["nx"] - 1)
    fy = (-z - _rt["ymin"]) / (_rt["ymax"] - _rt["ymin"]) * (_rt["ny"] - 1)
    i, j = int(fx), int(fy)
    a, b = fx - i, fy - j
    return float((_D[j, i] * (1 - a) + _D[j, i + 1] * a) * (1 - b) + (_D[j + 1, i] * (1 - a) + _D[j + 1, i + 1] * a) * b)


def glb_triangles(path, node, mat, box=(1560, 2130, -720, 160)):
    """World triangles (n, 3, 3) of an uncompressed GLB inside box x0, x1, z0, z1. node, mat: name filters."""
    b = path.read_bytes(); n = struct.unpack_from("<I", b, 12)[0]; g = json.loads(b[20:20 + n]); blob = memoryview(b)[28 + n:]; out = [np.zeros((0, 3, 3))]

    def read(i):
        a = g["accessors"][i]; v = g["bufferViews"][a["bufferView"]]; t = {5121: np.uint8, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}[a["componentType"]]; k = {"SCALAR": 1, "VEC3": 3}[a["type"]]
        assert v.get("byteStride", 0) in (0, np.dtype(t).itemsize * k), "interleaved buffer"; return np.frombuffer(blob, t, a["count"] * k, v.get("byteOffset", 0) + a.get("byteOffset", 0)).reshape(-1, k)
    for q in g["nodes"]:
        if "mesh" not in q or not node(q.get("name", "")): continue
        for p in g["meshes"][q["mesh"]]["primitives"]:
            if mat(g["materials"][p["material"]]["name"] if "material" in p else ""):
                V3 = (read(p["attributes"]["POSITION"]).astype(float) + np.array(q.get("translation", (0, 0, 0)), float))[read(p["indices"]).ravel().reshape(-1, 3)]; c = V3.mean(1)
                out.append(V3[(c[:, 0] > box[0]) & (c[:, 0] < box[1]) & (c[:, 2] > box[2]) & (c[:, 2] < box[3])])
    return np.concatenate(out)


class Sheet3:
    """Height lookup on a triangle soup."""
    def __init__(s, T):
        s.T, s.lo, s.hi = T, T.min(1) if len(T) else T, T.max(1) if len(T) else T; s.memo = {}

    def at(s, x, z):
        """Highest hit at x, z, or None."""
        k = (round(x, 3), round(z, 3))
        if k not in s.memo:
            q = (s.lo[:, 0] <= x + 1e-6) & (s.hi[:, 0] >= x - 1e-6) & (s.lo[:, 2] <= z + 1e-6) & (s.hi[:, 2] >= z - 1e-6) if len(s.T) else []; best = None
            for a, b, c in s.T[q] if len(s.T) else []:
                d = (b[2] - c[2]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[2] - c[2])
                if abs(d) < 1e-9: continue
                u = ((b[2] - c[2]) * (x - c[0]) + (c[0] - b[0]) * (z - c[2])) / d; v = ((c[2] - a[2]) * (x - c[0]) + (a[0] - c[0]) * (z - c[2])) / d
                if min(u, v, 1 - u - v) > -1e-6: y = u * a[1] + v * b[1] + (1 - u - v) * c[1]; best = y if best is None else max(best, y)
            s.memo[k] = best
        return s.memo[k]


DRAWN = Sheet3(glb_triangles(ASSETS / "terrain_roads_v4.glb", lambda n: n.startswith("Terrain_FMA9"), lambda m: "Plinth" not in m))


def span(x, z):
    """Lower and higher of the two grounds."""
    a = dem(x, z); b = DRAWN.at(x, z); b = a if b is None else b; return min(a, b), max(a, b)


def samples(poly, step=.5):
    """Points on the edge of and inside a convex polygon of (x, z)."""
    P = np.array(poly, float); c = P.mean(0); out = [tuple(c)]
    for a, b in zip(P, np.roll(P, -1, 0)):
        n = max(1, math.ceil(np.linalg.norm(b - a) / step)); E = [a + (b - a) * i / n for i in range(n)]; r = max(1, math.ceil(np.linalg.norm(P - c, axis=1).max() / step)); out += [tuple(c + (e - c) * k / r) for e in E for k in range(1, r + 1)]
    return out


def ground(poly):
    """Lowest and highest ground anywhere under a footprint."""
    s = [span(*p) for p in samples(poly)]; return min(a for a, b in s), max(b for a, b in s)


FOOT = []                                               # (object, label, polygon, foundation level): checked one by one in check_site()


def found(label, poly, extra=.06):
    """Register a footprint and return its foundation level, BURY below the lowest ground under it."""
    y = ground(poly)[0] - BURY - extra; FOOT.append((OBJ, label, [tuple(map(float, p)) for p in poly], y)); return y


def srgb(r, g, b, k=1.0):
    f = lambda c: ((c / 255.0) / 12.92 if c <= 10.31 else ((c / 255.0 + 0.055) / 1.055) ** 2.4) * k
    return (f(r), f(g), f(b), 1.0)


WHITE = (1.0, 1.0, 1.0, 1.0)
GREY, GREYD, PAINTED, PLASTER = srgb(196, 193, 184), srgb(178, 175, 166), srgb(252, 252, 246), srgb(186, 182, 172)      # cast concrete of 5 and Outlet 6, caps, white Inlet 6, below the water table
SASH, IRON, GALV, DOORG = srgb(120, 128, 118), srgb(30, 31, 34), srgb(168, 172, 174), srgb(108, 120, 112)
CREAM, BROWN, SOFF, STUC, TUDOR = srgb(238, 222, 176), srgb(74, 54, 46), srgb(214, 200, 164), srgb(244, 238, 222), srgb(70, 54, 50)
GREENB, CEDARC, GRAN, SLAB, MOSSY, CAPM = srgb(38, 92, 62), srgb(176, 120, 78), srgb(206, 204, 200), srgb(206, 202, 194), srgb(232, 240, 214), srgb(150, 152, 128)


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
TILES = {"CAST": ("MT_CastConcrete", 4.08), "BASALT": ("MT_Basalt", 3.2)}                         # whole-sheet masonry, metres per tile
# Bands run the full width and repeat along u. name: (pixel rows, metres tall, metres wide, repeats upwards)
TBANDS = {"SMOOTH": (384, 2.4, 12.8, True), "STUCCO": (320, 2.0, 12.8, True), "LAP": (320, 1.6, 10.24, True), "PAINT": (96, .30, 8.0, False), "TIMBER": (128, .40, 6.4, False), "CEDAR": (224, .90, 7.2, True),
          "GRANITE": (224, 1.4, 12.8, True), "IRON": (96, .30, 8.0, False), "BRONZE": (160, 1.0, 12.8, True), "METAL": (96, .30, 8.0, False)}
GBANDS = {"SHINGLE": (640, 3.2, 10.24, True), "MEMB": (256, 3.2, 25.6, True), "CONC": (384, 2.88, 15.36, True), "TREAD": (128, .96, 15.36, True), "FLAG": (384, 2.4, 12.8, True), "LEAF": (256, 1.6, 12.8, True)}
FBANDS = {"PICKET": (640, 1.05, 3.36, False), "GRATE": (320, 1.20, 7.68, False), "LATTICE": (320, 1.15, 3.04, False), "IVY": (768, 2.0, 5.33, False)}


def _rows(bands):
    y, out = 0, {}
    for k, b in bands.items():
        out[k] = (y, y + b[0]); y += b[0]
    assert y == N, y
    return out


FENCE = "MT_IronFence"                                  # alpha-tested ironwork and ivy
SHEETS = {"MT_Trim": (TBANDS, _rows(TBANDS)), "MT_RoofGround": (GBANDS, _rows(GBANDS)), FENCE: (FBANDS, _rows(FBANDS))}
BAND_OF = {k: m for m, (b, _) in SHEETS.items() for k in b}
# Picture regions in pixels (x, y, w, h), y down
IREG = {"VALVES0": (0, 0, 1024, 682), "VALVES1": (1024, 0, 1024, 682), "VISITOR": (0, 682, 1024, 682), "OFFICE": (1024, 682, 1024, 682), "REST": (0, 1364, 1024, 684), "HALL": (1024, 1364, 1024, 684)}
SREG = {"GATE_SALMON": (0, 0, 1024, 512), "GATE_BELMONT": (1024, 0, 1024, 512), "MAP": (0, 512, 832, 832), "SCOTT": (832, 512, 512, 640), "VC": (1344, 512, 704, 448), "TABLET5": (1344, 960, 352, 256), "TABLET6": (1696, 960, 352, 256),
        "KIOSK": (832, 1152, 512, 192), "WALLMAP": (1344, 1216, 448, 288), "OPEN": (1792, 1216, 256, 96), "HOURS": (1792, 1312, 256, 192), "GARAGE": (0, 1344, 640, 512), "STEELDOOR": (640, 1344, 352, 560), "PLANK": (992, 1344, 352, 560),
        "VCDOOR": (1344, 1504, 352, 400), "MEN": (1696, 1504, 128, 128), "WOMEN": (1824, 1504, 128, 128)}
SWATCH = {n: i for i, n in enumerate(["globe", "warm", "blue", "black"])}
SW_Y = 1936                                             # row of flat swatches, 64 px each; the first two glow
REGIONS = {**{k: ("MT_WindowInterior", r) for k, r in IREG.items()}, **{k: ("MT_Signage", r) for k, r in SREG.items()}}
MATS = ("MT_CastConcrete", "MT_Basalt", "MT_Trim", "MT_RoofGround", "MT_WindowInterior", "MT_Signage", FENCE, "MT_GlassClear")

# ------------------------------------------------------------------------------------------------ mesh buckets
BUCKETS, OBJ = {}, ""


class Bucket:
    def __init__(self):
        self.v, self.f, self.uv, self.c, self.s = [], [], [], [], []


def begin(name):
    global OBJ
    OBJ = name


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
    """Clip a convex polygon (rows of xyz + uv) to lo <= t <= hi."""
    for sgn, lim in ((1, lo), (-1, hi)):
        Q, q = [], []
        for i in range(len(P)):
            j = (i + 1) % len(P); a, b = sgn * (t[i] - lim), sgn * (t[j] - lim)
            if a >= -1e-9: Q.append(P[i]); q.append(t[i])
            if (a > 1e-9 and b < -1e-9) or (a < -1e-9 and b > 1e-9):
                k = a / (a - b); Q.append(P[i] + (P[j] - P[i]) * k); q.append(t[i] + (t[j] - t[i]) * k)
        P, t = Q, q
        if len(P) < 3: return [], []
    return P, t


def clean(pts):
    """Drop repeated neighbours, which would turn into zero-area triangles."""
    out = []
    for p in pts:
        if not out or np.linalg.norm(p - out[-1]) > 1e-5: out.append(p)
    return out[:-1] if len(out) > 1 and np.linalg.norm(out[0] - out[-1]) <= 1e-5 else out


def T(name, pts, col=WHITE, out=None, axis=None, org=None):
    """Flat convex polygon in a tiling material. out: a vector the visible side must face, otherwise counter-clockwise is trusted. org: texture origin."""
    pts = clean([V(*p) for p in pts])
    if len(pts) < 3: return
    n = normal(pts)
    if np.linalg.norm(n) < 2e-5: return
    if out is not None and n @ np.array(out, float) < 0: pts.reverse(); n = -n
    n = unit(n); O = np.zeros(3) if org is None else org
    if axis is not None: s = unit(V(*axis) - n * (V(*axis) @ n))
    elif abs(n[1]) > .8: s = V(1, 0, 0)
    else: s = unit(np.cross(UP, n))
    t_ax = np.cross(n, s)
    if name in TILES:
        mat, m = TILES[name]; uv = np.array([((p - O) @ s / m, (p - O) @ t_ax / m) for p in pts]); emit(mat, pts, uv - np.floor(uv.min(0)), col); return
    mat = BAND_OF[name]; bands, rows = SHEETS[mat]; _, hm, wm, rep = bands[name]; y0, y1 = rows[name]
    U = [float((p - O) @ s) / wm for p in pts]; off = math.floor(min(U)); tt = [float((p - O) @ t_ax) for p in pts]
    vv = lambda t: 1 - (y1 - 1.5 - min(max(t, 0), 1) * (y1 - y0 - 3)) / N
    if rep:
        R = [np.r_[p, u - off] for p, u in zip(pts, U)]; q0 = [t / hm for t in tt]
        for k in range(math.floor(min(q0) + 1e-4), math.ceil(max(q0) - 1e-4)):
            P, q = _split(R, q0, k, k + 1)
            if len(P) >= 3 and np.linalg.norm(normal([a[:3] for a in P])) > 2e-6: emit(mat, [a[:3] for a in P], [(a[3], vv(t - k)) for a, t in zip(P, q)], col)
    else:
        lo, hi = min(tt), max(tt); emit(mat, pts, [(u - off, vv((t - lo) / max(hi - lo, 1e-6))) for u, t in zip(U, tt)], col)


def panel(name, pts, u0, u1, col=WHITE, v0=0.0, v1=1.0):
    """Quad (bottom-left, bottom-right, top-right, top-left) showing u0..u1 metres and the share v0..v1 of a band."""
    mat = BAND_OF[name]; y0, y1 = SHEETS[mat][1][name]; wm = SHEETS[mat][0][name][2]; v = lambda t: 1 - (y1 - 1.5 - t * (y1 - y0 - 3)) / N; emit(mat, pts, [(u0 / wm, v(v0)), (u1 / wm, v(v0)), (u1 / wm, v(v1)), (u0 / wm, v(v1))], col)


def S(region, pts, col=WHITE, sub=(0, 0, 1, 1)):
    """Picture quad: pts bottom-left, bottom-right, top-right, top-left as read. sub: part of the picture, v up."""
    mat, (x, y, w, h) = REGIONS[region]; m = 1.5
    u = lambda a: (x + m + (w - 2 * m) * a) / N; v = lambda b: 1 - (y + h - m - (h - 2 * m) * b) / N
    emit(mat, pts, [(u(sub[0]), v(sub[1])), (u(sub[2]), v(sub[1])), (u(sub[2]), v(sub[3])), (u(sub[0]), v(sub[3]))], col)


def E(sw, pts, out=None, faces=None, smooth=False, col=WHITE):
    """Polygon in one flat swatch colour."""
    pts = [V(*p) for p in pts]
    if out is not None and normal(pts) @ np.array(out, float) < 0: pts.reverse()
    emit("MT_Signage", pts, [((SWATCH[sw] * 64 + 32) / N, 1 - (SW_Y + 32) / N)] * len(pts), col, faces, smooth)


def glass(pts, out):
    pts = [V(*p) for p in pts]
    if normal(pts) @ np.array(out, float) < 0: pts.reverse()
    lo = pts[0]; emit("MT_GlassClear", pts, [(float(np.hypot(*(p - lo)[[0, 2]])), float((p - lo)[1])) for p in pts], WHITE)


def box(name, c, size, col=WHITE, R=None, skip="b", org=None, up=False):
    """Box at centre c, axes in the columns of R. skip: any of b t n(-z) s(+z) w(-x) e(+x). up: grain runs up the sides."""
    R = np.eye(3) if R is None else R; h = np.array(size) / 2; c = V(*c)
    q = lambda *a: c + R @ (np.array(a) * h)
    sides = {"s": [(-1, -1, 1), (1, -1, 1), (1, 1, 1), (-1, 1, 1)], "n": [(1, -1, -1), (-1, -1, -1), (-1, 1, -1), (1, 1, -1)],
             "e": [(1, -1, 1), (1, -1, -1), (1, 1, -1), (1, 1, 1)], "w": [(-1, -1, -1), (-1, -1, 1), (-1, 1, 1), (-1, 1, -1)],
             "t": [(-1, 1, 1), (1, 1, 1), (1, 1, -1), (-1, 1, -1)], "b": [(-1, -1, -1), (1, -1, -1), (1, -1, 1), (-1, -1, 1)]}
    nrm = {"s": (0, 0, 1), "n": (0, 0, -1), "e": (1, 0, 0), "w": (-1, 0, 0), "t": (0, 1, 0), "b": (0, -1, 0)}
    for k, p in sides.items():
        if k not in skip: T(name, [q(*a) for a in p], col, out=R @ V(*nrm[k]), axis=R @ V(1, 0, 0) if k in "tb" else UP if up else None, org=org)


def tube(name, a, b, r0, r1, n, col=WHITE, cap=False, sw=None):
    """Round or polygonal bar with shared side vertices. sw: a swatch instead of a trim band."""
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


def ball(sw, c, r, n=8, m=4, name=None, col=WHITE):
    """Sphere in a glowing swatch, or in a trim band when name is given."""
    c = V(*c); P, F = [c - UP * r], []
    for j in range(1, m): a = -math.pi / 2 + math.pi * j / m; P += [c + r * V(math.cos(a) * math.cos(2 * math.pi * i / n), math.sin(a), math.cos(a) * math.sin(2 * math.pi * i / n)) for i in range(n)]
    P.append(c + UP * r); k = lambda j, i: 1 + (j - 1) * n + i % n
    for i in range(n): F += [(0, k(1, i), k(1, i + 1)), (k(m - 1, i), len(P) - 1, k(m - 1, i + 1))] + [(k(j, i), k(j + 1, i), k(j + 1, i + 1), k(j, i + 1)) for j in range(1, m - 1)]
    if name is None: E(sw, P, faces=F, smooth=True)
    else: y0, y1 = SHEETS[BAND_OF[name]][1][name]; emit(BAND_OF[name], P, [((p[0] - c[0]) / 8 + .5, 1 - (y1 - 3 - ((p[1] - c[1]) / r + 1) / 2 * (y1 - y0 - 6)) / N) for p in P], col, F, True)


class Wall:
    """p0 -> p1 runs left to right as seen from outside. u along the wall, v in world height, d outward. y0, uo: texture origin."""
    def __init__(s, p0, p1, y0=0.0, uo=0.0):
        s.o = V(p0[0], 0, p0[1]); d = V(p1[0] - p0[0], 0, p1[1] - p0[1])
        s.L = float(np.linalg.norm(d)); s.u = d / s.L; s.n = V(-s.u[2], 0, s.u[0]); s.org = s.o + UP * y0 - s.u * uo; s.R = np.c_[s.u, UP, s.n]

    def p(s, u, v, d=0.0):
        return s.o + s.u * u + s.n * d + V(0, v, 0)

    def xz(s, u, d=0.0):
        q = s.p(u, 0, d); return float(q[0]), float(q[2])

    def r(s, u0, u1, v0, v1, d=0.0):
        return [s.p(u0, v0, d), s.p(u1, v0, d), s.p(u1, v1, d), s.p(u0, v1, d)]

    def q(s, name, u0, u1, v0, v1, d=0.0, col=WHITE, back=False):
        T(name, s.r(u0, u1, v0, v1, d), col, -s.n if back else s.n, org=s.org)

    def b(s, name, u0, u1, v0, v1, d0, d1, col=WHITE, ends=True, top=True, bottom=False):
        """Block standing on the wall between depths d0 and d1."""
        s.q(name, u0, u1, v0, v1, d1, col)
        if ends:
            for u, o in ((u0, -s.u), (u1, s.u)): T(name, [s.p(u, v0, d0), s.p(u, v0, d1), s.p(u, v1, d1), s.p(u, v1, d0)], mul(col, .94), o, org=s.org)
        if top: T(name, [s.p(u0, v1, d1), s.p(u1, v1, d1), s.p(u1, v1, d0), s.p(u0, v1, d0)], col, UP, s.u, org=s.org)
        if bottom: T(name, [s.p(u0, v0, d1), s.p(u1, v0, d1), s.p(u1, v0, d0), s.p(u0, v0, d0)], mul(col, .85), -UP, s.u, org=s.org)

    def run(s, name, prof, e0, e1, col=WHITE):
        """Sweep a (d, v) profile, bottom to top, along the wall. e0/e1: how far each end grows per metre of d, for mitres."""
        for (d0, v0), (d1, v1) in zip(prof, prof[1:]):
            T(name, [s.p(-d0 * e0, v0, d0), s.p(s.L + d0 * e1, v0, d0), s.p(s.L + d1 * e1, v1, d1), s.p(-d1 * e0, v1, d1)], col, axis=s.u, org=s.org)

    def skin(s, name, u0, u1, v0, v1, holes=(), d=0.0, col=WHITE, back=False):
        """Wall face with rectangular openings (u0, u1, v0, v1) really cut out of it."""
        vs = sorted({v0, v1} | {v for h in holes for v in h[2:4] if v0 < v < v1})
        for a, b in zip(vs, vs[1:]):
            m, x = (a + b) / 2, u0
            for h in sorted(h for h in holes if h[2] < m < h[3]):
                if h[0] > x + 1e-6: s.q(name, x, h[0], a, b, d, col, back)
                x = max(x, h[1])
            if x < u1 - 1e-6: s.q(name, x, u1, a, b, d, col, back)

    def poly(s, name, P, d=0.0, col=WHITE, axis=None):
        T(name, [s.p(u, v, d) for u, v in P], col, s.n, axis, org=s.org)


# ------------------------------------------------------------------------------------------------ markers and masses
MARK = []


def mark(kind, pos, R=None, scale=(1, 1, 1)):
    MARK.append((f"{kind}_{len(MARK):03d}", tuple(map(float, pos)), np.eye(3) if R is None else np.array(R, float), tuple(map(float, scale))))


def solid(w, u0, u1, v0, v1, d0, d1, kind="BOX"):
    mark(kind, w.p((u0 + u1) / 2, (v0 + v1) / 2, (d0 + d1) / 2), w.R, (u1 - u0, v1 - v0, d1 - d0))


def lean(A, B, side, width, thick, kind="FLOOR"):
    """Sloping box collider whose top face runs from A to B."""
    t = unit(V(*B) - V(*A)); s = unit(V(*side)); up = np.cross(t, s); s, up = (s, up) if up[1] > 0 else (-s, -up); mark(kind, (V(*A) + V(*B)) / 2 - up * thick / 2, np.c_[s, up, np.cross(s, up)], (width, thick, float(np.linalg.norm(V(*B) - V(*A)))))


def mass(name, poly, y0, y1, col=WHITE, top="CONC", tcol=SLAB, y1s=None, axis=None):
    """Solid block on a convex polygon of (x, z). y1s: a separate top level for every corner."""
    c = np.mean(np.array(poly, float), 0); h = y1s or [y1] * len(poly)
    for (a, ya), (b, yb) in zip(zip(poly, h), list(zip(poly, h))[1:] + [(poly[0], h[0])]):
        m = V((a[0] + b[0]) / 2 - c[0], 0, (a[1] + b[1]) / 2 - c[1]); T(name, [(a[0], y0, a[1]), (b[0], y0, b[1]), (b[0], yb, b[1]), (a[0], ya, a[1])], col, m)
    if top:
        P = [(p[0], y, p[1]) for p, y in zip(poly, h)]
        if y1s and len(P) == 4: T(top, [P[0], P[1], P[2]], tcol, UP, axis); T(top, [P[0], P[2], P[3]], tcol, UP, axis)
        else: T(top, P, tcol, UP, axis)


class Frame:
    """Local plan axes of one site: a to the right, b to the front (both unit x, z vectors)."""
    def __init__(s, o, a, b):
        s.o, s.a, s.b = np.array(o, float), unit(np.array(a, float)), unit(np.array(b, float)); s.R = np.c_[V(s.a[0], 0, s.a[1]), UP, V(s.b[0], 0, s.b[1])]

    def xz(s, a, b):
        q = s.o + s.a * a + s.b * b; return float(q[0]), float(q[1])

    def p(s, a, b, y):
        x, z = s.xz(a, b); return V(x, y, z)

    def wall(s, a0, b0, a1, b1, y0=0.0, uo=0.0):
        return Wall(s.xz(a0, b0), s.xz(a1, b1), y0, uo)

    def rect(s, a0, a1, b0, b1):
        return [s.xz(a0, b0), s.xz(a1, b0), s.xz(a1, b1), s.xz(a0, b1)]

    def box(s, name, a0, a1, b0, b1, y0, y1, col=WHITE, skip="b", up=False):
        box(name, s.p((a0 + a1) / 2, (b0 + b1) / 2, (y0 + y1) / 2), (a1 - a0, y1 - y0, b1 - b0), col, s.R, skip, up=up)

    def mark(s, kind, a0, a1, b0, b1, y0, y1):
        mark(kind, s.p((a0 + a1) / 2, (b0 + b1) / 2, (y0 + y1) / 2), s.R, (a1 - a0, y1 - y0, b1 - b0))


# ------------------------------------------------------------------------------------------------ openings of the 1911 concrete
def sash_bars(w, u0, u1, v0, v1, d, col, top=None):
    """Four over four: one upright, a heavy meeting rail and a light bar across the middle of each sash."""
    c, h = (u0 + u1) / 2, v1 - v0; w.q("PAINT", c - .022, c + .022, v0, top or v1, d + .012, col)
    for k, t in ((.25, .018), (.5, .04), (.75, .018)): w.q("PAINT", u0, u1, v0 + h * k - t, v0 + h * k + t, d + .018, mul(col, 1.06))


def square_window(w, c, sill, W, H, room, sub, col, sash=SASH, D=.24):
    """Square-headed window: reveal, projecting sill, post and lintel surround, 4/4 sash, glass and a lit room. Returns the hole."""
    u0, u1, v0, v1 = c - W / 2, c + W / 2, sill, sill + H; k = mul(col, .96)
    B = D + .30                                        # the reveal runs on to the room picture, so nothing shows past its edge
    for u, o in ((u0, w.u), (u1, -w.u)): T("SMOOTH", [w.p(u, v0, 0), w.p(u, v0, -B), w.p(u, v1, -B), w.p(u, v1, 0)], mul(col, .88), o, org=w.org)
    T("SMOOTH", [w.p(u0, v1, 0), w.p(u1, v1, 0), w.p(u1, v1, -B), w.p(u0, v1, -B)], mul(col, .72), -UP, w.u, org=w.org)
    w.b("SMOOTH", u0 - .24, u1 + .24, v0 - .17, v0, -D, .11, k, bottom=True)
    for a, b in ((u0 - .18, u0), (u1, u1 + .18)): w.b("SMOOTH", a, b, v0, v1, 0, .06, k, top=False)
    w.b("SMOOTH", u0 - .26, u1 + .26, v1, v1 + .30, 0, .08, k, bottom=True)
    fw = .07; d = -D + .03
    for q in ((u0, u0 + fw, v0, v1), (u1 - fw, u1, v0, v1), (u0 + fw, u1 - fw, v0, v0 + fw), (u0 + fw, u1 - fw, v1 - fw, v1)): w.q("PAINT", *q, d, sash)
    sash_bars(w, u0 + fw, u1 - fw, v0 + fw, v1 - fw, d - .03, sash); glass(w.r(u0 + fw, u1 - fw, v0 + fw, v1 - fw, d - .03), w.n); S(room, w.r(u0, u1, v0 - .30, v1, -B), sub=sub); return u0, u1, v0, v1


def arc(c, r, v, n=8):
    return [(c - r * math.cos(math.pi * i / n), v + r * math.sin(math.pi * i / n)) for i in range(n + 1)]


def arch_head(w, c, r, v, col, D, name="CAST"):
    """Everything round above the springing: spandrels, soffit to depth D, projecting archivolt."""
    A, O, k = arc(c, r, v), arc(c, r + .20, v), mul(col, .96)
    for (a, b), (e, f), (p, q), (s, t) in zip(A, A[1:], O, O[1:]):
        w.poly(name, [(a, b), (e, f), (e, v + r), (a, v + r)], 0, col); T("SMOOTH", [w.p(a, b, .07), w.p(e, f, .07), w.p(e, f, -D), w.p(a, b, -D)], mul(col, .76), V(*(w.u * (c - (a + e) / 2))) + UP * (v - (b + f) / 2), org=w.org)
        w.poly("SMOOTH", [(p, q), (s, t), (e, f), (a, b)], .07, k, w.u); T("SMOOTH", [w.p(p, q, 0), w.p(s, t, 0), w.p(s, t, .07), w.p(p, q, .07)], mul(k, .94), V(*(w.u * ((p + s) / 2 - c))) + UP * ((q + t) / 2 - v), org=w.org)


def round_window(w, c, sill, W, H, room, sub, col, sash=SASH, D=.24):
    """Round-arched window with quoined jambs. H: sill to springing. Returns the hole."""
    r = W / 2; u0, u1, v0, v1 = c - r, c + r, sill, sill + H; k = mul(col, .96); B = D + .30; arch_head(w, c, r, v1, col, B)
    for u, o in ((u0, w.u), (u1, -w.u)): T("SMOOTH", [w.p(u, v0, .07), w.p(u, v0, -B), w.p(u, v1, -B), w.p(u, v1, .07)], mul(col, .88), o, org=w.org)
    w.b("SMOOTH", u0 - .24, u1 + .24, v0 - .17, v0, -D, .12, k, bottom=True)
    for a, b, e in ((u0 - .20, u0, u0 - .20), (u1, u1 + .20, u1 + .20)): w.q("SMOOTH", a, b, v0, v1, .07, k); T("SMOOTH", [w.p(e, v0, 0), w.p(e, v0, .07), w.p(e, v1, .07), w.p(e, v1, 0)], mul(k, .94), w.u * (e - c), org=w.org)
    fw = .065; d = -D + .03; I = arc(c, r - fw, v1); A = arc(c, r, v1)
    for q in ((u0, u0 + fw, v0, v1), (u1 - fw, u1, v0, v1), (u0 + fw, u1 - fw, v0, v0 + fw)): w.q("PAINT", *q, d, sash)
    for (a, b), (e, f), (p, q), (s, t) in zip(A, A[1:], I, I[1:]): w.poly("PAINT", [(p, q), (s, t), (e, f), (a, b)], d, sash, w.u)
    sash_bars(w, u0 + fw, u1 - fw, v0 + fw, v1 + .12, d - .03, sash, v1 + r - fw); glass([w.p(u, v, d - .03) for u, v in [(u0 + fw, v0 + fw), (u1 - fw, v0 + fw)] + I[::-1]], w.n); S(room, w.r(u0 - .02, u1 + .02, v0 - .30, v1 + r + .02, -B), sub=sub); return u0, u1, v0, v1 + r


def gate_door(w, c, base, W, H, region, col, arched, room, sash=SASH, D=.34):
    """Door with a transom light: a fanlight under a round arch, or a square one. H: threshold to transom. Returns the hole."""
    r = W / 2; u0, u1, v0, v1 = c - r, c + r, base, base + H; top = v1 + r if arched else v1 + .48; side = v1 if arched else top; k = mul(col, .96)
    for u, o in ((u0, w.u), (u1, -w.u)): T("SMOOTH", [w.p(u, v0, .07), w.p(u, v0, -D), w.p(u, side, -D), w.p(u, side, .07)], mul(col, .86), o, org=w.org)
    for a, b, e in ((u0 - .20, u0, u0 - .20), (u1, u1 + .20, u1 + .20)): w.q("SMOOTH", a, b, v0, side, .07, k); T("SMOOTH", [w.p(e, v0, 0), w.p(e, v0, .07), w.p(e, side, .07), w.p(e, side, 0)], mul(k, .94), w.u * (e - c), org=w.org)
    T("IRON", [w.p(u0, v0 + .012, .07), w.p(u1, v0 + .012, .07), w.p(u1, v0 + .012, -D), w.p(u0, v0 + .012, -D)], IRON, UP, w.u); S(region, w.r(u0, u1, v0 + .012, v1, -D + .06)); w.b("PAINT", u0, u1, v1 - .01, v1 + .09, -D + .05, -D + .13, sash, ends=False, bottom=True)
    if arched: arch_head(w, c, r, v1, col, D + .28); P = [(u0, v1 + .09), (u1, v1 + .09)] + [q for q in arc(c, r, v1)[::-1] if q[1] > v1 + .09]; glass([w.p(u, v, -D + .05) for u, v in P], w.n); [w.poly("PAINT", [(c + .12 * x - .02 * y, v1 + .09 + .10 * y - .02 * abs(x)), (c + (r - .02) * x - .02 * y, v1 + (r - .02) * y), (c + (r - .02) * x + .02 * y, v1 + (r - .02) * y + .02 * abs(x)), (c + .12 * x + .02 * y, v1 + .09 + .10 * y + .02 * abs(x))], -D + .07, sash) for x, y in ((math.cos(t), math.sin(t)) for t in (math.pi * .25, math.pi * .5, math.pi * .75))]
    else: T("SMOOTH", [w.p(u0, top, .0), w.p(u1, top, .0), w.p(u1, top, -D), w.p(u0, top, -D)], mul(col, .72), -UP, w.u, org=w.org); w.b("SMOOTH", u0 - .26, u1 + .26, top, top + .30, 0, .09, k, bottom=True); glass(w.r(u0, u1, v1 + .09, top, -D + .05), w.n); [w.q("PAINT", c + x - .025, c + x + .025, v1 + .09, top, -D + .07, sash) for x in (-W / 4, 0, W / 4)]
    S(room, w.r(u0 - .05, u1 + .05, v1 - .1, top + .05, -D - .28), sub=(.3, .55, .7, .95)); return u0, u1, v0, top


# ------------------------------------------------------------------------------------------------ gatehouse shell
def turns(walls):
    """Mitre growth at the start and end of every wall of a closed convex loop."""
    t = [math.tan(math.acos(min(1.0, float(a.u @ b.u))) / 2) for a, b in zip(walls, walls[1:] + walls[:1])]; return list(zip(t[-1:] + t[:-1], t))


def crown(walls, corb, cren, roof, col, steps=True):
    """Corbel courses, projecting parapet, capstones of the crenels and the inner face down to the roof."""
    for w, (a, b) in zip(walls, turns(walls)):
        w.run("SMOOTH", [(0, corb), (.07, corb + .05), (.07, corb + .20), (.17, corb + .27), (.17, corb + .42), (.28, corb + .50), (.28, cren)], a, b, col); w.run("SMOOTH", [(.28, cren), (.34, cren), (.34, cren + .10), (-.04, cren + .10), (-.04, roof)], a, b, GREYD if col is not PAINTED else PAINTED)


def merlon(w, u0, u1, v0, v1, col, cap):
    w.b("SMOOTH", u0, u1, v0, v1 - .10, -.04, .28, col, top=False); w.q("SMOOTH", u0, u1, v0, v1 - .10, -.04, col, True); w.b("SMOOTH", u0 - .05, u1 + .05, v1 - .10, v1, -.09, .33, cap, bottom=True); w.q("SMOOTH", u0 - .05, u1 + .05, v1 - .10, v1, -.09, cap, True)


def shell(walls, holes, base, F, corb, cren, roof, col):
    """Plastered foundation, water table, block-patterned wall with its openings, crown and roof deck."""
    for w, h, (a, b) in zip(walls, holes, turns(walls)):
        w.q("SMOOTH", 0, w.L, base, F - .26, 0, PLASTER if col is not PAINTED else mul(PAINTED, .9)); w.run("SMOOTH", [(0, F - .26), (.12, F - .22), (.12, F - .07), (0, F)], a, b, mul(col, .96)); w.skin("CAST", 0, w.L, F, corb, h, 0, col)
    crown(walls, corb, cren, roof, col); T("MEMB", [w.p(0, roof, -.04) for w in walls], srgb(222, 224, 224), UP)


def steps(w, c, half, y0, yg, n, run, landing, base, col=SLAB):
    """Landing and n risers down to yg between low concrete cheeks, with two pipe rails and one sloping collider."""
    rise = (y0 - yg) / n; D = landing + (n - 1) * run; w.q("CONC", c - half, c + half, yg, y0 - rise * (n - 1), D, mul(col, .86)); T("CONC", [w.p(c - half, y0, .0), w.p(c + half, y0, .0), w.p(c + half, y0, landing), w.p(c - half, y0, landing)], col, UP)
    for i in range(n - 1): y, d = y0 - i * rise, landing + i * run; w.q("CONC", c - half, c + half, y - rise, y, d, mul(col, .86)); T("TREAD", [w.p(c - half, y - rise, d), w.p(c + half, y - rise, d), w.p(c + half, y - rise, d + run), w.p(c - half, y - rise, d + run)], col, UP)
    for a, b in ((c - half - .26, c - half), (c + half, c + half + .26)):
        P = [(0, base), (D + .12, base), (D + .12, yg + .14), (landing, y0 + .14), (0, y0 + .14)]
        for u, o in ((a, -w.u), (b, w.u)): T("SMOOTH", [w.p(u, v, d) for d, v in P], GREY, o)
        for (d, v), (e, x), o in zip(P[1:], P[2:], (w.n, UP, UP)): T("SMOOTH", [w.p(a, v, d), w.p(b, v, d), w.p(b, x, e), w.p(a, x, e)], GREYD, o)
        m = (a + b) / 2; A, B, C = w.p(m, y0 + .14, .15), w.p(m, y0 + .14, landing), w.p(m, yg + .14, D); [tube("IRON", p - UP * .05, p + UP * .90, .022, .022, 4, IRON) for p in (A, B, C)]; [tube("IRON", p + UP * .88, q + UP * .88, .022, .022, 4, IRON) for p, q in ((A, B), (B, C))]
        solid(w, a, b, yg, y0 + .14, 0, landing); lean(w.p(m, y0 + .14, landing), w.p(m, yg + .14, D + .12), w.u, .26, .5, "BOX")
    solid(w, c - half, c + half, yg - .2, y0, 0, landing, "FLOOR"); lean(w.p(c, y0, landing), w.p(c, yg, landing + n * run), w.u, 2 * half, .3)


def balcony(w, u0, u1, y, depth=1.15):
    """Cast iron valve platform: grating, angle frame, raking struts back to the wall and a pipe railing."""
    T("IRON", [w.p(u0, y - .03, depth), w.p(u1, y - .03, depth), w.p(u1, y - .13, depth), w.p(u0, y - .13, depth)], IRON, w.n); [T("IRON", [w.p(u, y - .13, 0), w.p(u, y - .13, depth), w.p(u, y - .03, depth), w.p(u, y - .03, 0)], IRON, o) for u, o in ((u0, -w.u), (u1, w.u))]
    panel("GRATE", [w.p(u0, y - .03, depth), w.p(u1, y - .03, depth), w.p(u1, y - .03, 0), w.p(u0, y - .03, 0)], 0, u1 - u0, srgb(70, 72, 76)); n = max(2, round((u1 - u0) / 1.8)); U = [u0 + .05 + (u1 - u0 - .1) * i / n for i in range(n + 1)]
    for u in U: tube("IRON", w.p(u, y - .12, depth - .06), w.p(u, y - 1.15, .0), .035, .035, 4, IRON); tube("IRON", w.p(u, y - .05, depth - .04), w.p(u, y + 1.02, depth - .04), .022, .022, 4, IRON)
    for h in (.52, 1.02): tube("IRON", w.p(U[0], y + h, depth - .04), w.p(U[-1], y + h, depth - .04), .020, .020, 4, IRON); [tube("IRON", w.p(u, y + h, depth - .04), w.p(u, y + h, 0), .020, .020, 4, IRON) for u in (U[0], U[-1])]
    solid(w, u0, u1, y - .15, y - .03, 0, depth, "FLOOR"); solid(w, u0, u1, y, y + 1.02, depth - .08, depth, "PROP")


def ladder(w, u, y0, y1):
    for a in (u - .2, u + .2): tube("IRON", w.p(a, y0, .52), w.p(a, y1, .52), .02, .02, 3, IRON)
    for i in range(int((y1 - y0) / .6)): tube("IRON", w.p(u - .2, y0 + .3 + .6 * i, .52), w.p(u + .2, y0 + .3 + .6 * i, .52), .012, .012, 3, IRON)
    for y in (y0 + 1.2, y1 - .5): [tube("IRON", w.p(a, y, .52), w.p(a, y, .0), .014, .014, 3, IRON) for a in (u - .2, u + .2)]


def tablet(w, c, v, region, W=.78):
    """Cast bronze tablet on the wall (brief addition)."""
    H = W * 256 / 352; w.b("BRONZE", c - W / 2, c + W / 2, v, v + H, 0, .045, srgb(170, 130, 78), bottom=True); S(region, w.r(c - W / 2 + .03, c + W / 2 - .03, v + .03, v + H - .03, .05))


# ------------------------------------------------------------------------------------------------ basin wall, fence and the twin-globe posts of 1911
def sitewall(F, a0, b0, a1, b1, walk, label):
    """30 inch parapet with a projecting cap and the spear-topped iron fence."""
    w = F.wall(a0, b0, a1, b1); poly = [w.xz(0, -.20), w.xz(w.L, -.20), w.xz(w.L, .20), w.xz(0, .20)]; base = found(label, poly); top = walk + .76; mass("SMOOTH", poly, base, top - .13, GREY, None)
    mass("SMOOTH", [w.xz(0, -.27), w.xz(w.L, -.27), w.xz(w.L, .27), w.xz(0, .27)], top - .14, top - .02, GREYD, None); T("SMOOTH", w.r(0, w.L, top - .02, top - .02, -.27)[:2] + [w.p(w.L, top, 0), w.p(0, top, 0)], GREYD, UP, w.u); T("SMOOTH", [w.p(0, top - .02, .27), w.p(w.L, top - .02, .27), w.p(w.L, top, 0), w.p(0, top, 0)], GREYD, UP, w.u)
    panel("PICKET", w.r(0, w.L, top - .02, top + 1.03), 0, w.L, srgb(58, 60, 64)); tube("IRON", w.p(0, top + .80, 0), w.p(w.L, top + .80, 0), .024, .024, 4, IRON); tube("IRON", w.p(0, top + .12, 0), w.p(w.L, top + .12, 0), .020, .020, 4, IRON); solid(w, 0, w.L, base + BURY, top + 1.0, -.2, .2)


def twin_lamp(F, a, b, walk, label):
    """Four-sided openwork post on a widened pier, tapered standard, two globes: the 1911 lamp of the nomination."""
    q = F.rect(a - .33, a + .33, b - .33, b + .33); base = found(label, q); y = walk + .80; mass("SMOOTH", q, base, y, GREY, "SMOOTH", GREYD); F.box("IRON", a - .22, a + .22, b - .22, b + .22, y, y + .07, IRON)
    for (s, t), (p, r) in zip(((-1, 1), (1, 1), (1, -1), (-1, -1)), ((1, 1), (1, -1), (-1, -1), (-1, 1))): panel("LATTICE", [F.p(a + .17 * s, b + .17 * t, y + .07), F.p(a + .17 * p, b + .17 * r, y + .07), F.p(a + .17 * p, b + .17 * r, y + 1.19), F.p(a + .17 * s, b + .17 * t, y + 1.19)], 0, .38, srgb(74, 76, 80)); tube("IRON", F.p(a + .17 * s, b + .17 * t, y + .05), F.p(a + .17 * s, b + .17 * t, y + 1.20), .024, .024, 3, IRON)
    F.box("IRON", a - .24, a + .24, b - .24, b + .24, y + 1.18, y + 1.27, IRON, ""); tube("IRON", F.p(a, b, y + 1.25), F.p(a, b, y + 2.45), .085, .035, 6, IRON); h = y + 2.30
    tube("IRON", F.p(a, b - .42, h), F.p(a, b + .42, h), .022, .022, 4, IRON); tube("IRON", F.p(a, b, y + 2.44), F.p(a, b, y + 2.66), .055, 0, 6, IRON)
    for s in (-1, 1): tube("IRON", F.p(a, b + .05 * s, h - .42), F.p(a, b + .38 * s, h - .02), .016, .016, 3, IRON); tube("IRON", F.p(a, b + .42 * s, h - .03), F.p(a, b + .42 * s, h + .08), .05, .07, 6, IRON); ball("globe", F.p(a, b + .42 * s, h + .23), .175)
    mark("POLE", F.p(a, b, walk), None, (.66, 3.4, .66))


# ------------------------------------------------------------------------------------------------ 1. Gatehouse 5: the oval on the dam
G5 = Frame((1941.24, -111.68), (.9455, -.3255), (.3255, .9455))                       # survey centre of B18; b runs down the dam, a towards the water
G5_R, G5_H = 24.5 * .3048 / 2, (40 - 24.5) * .3048 / 2                                # end radius and half the straight side: 40 by 24.5 ft over all
WALK5 = 126.68                                                                        # forecourt, level with the crown of Reservoir Loop Drive
TOP5 = (413.20999 + 31.13) * .3048                                                    # lidar maximum of B18: 135.44 m


def gatehouse5():
    begin("MtTabor_Gatehouse5"); R, H = G5_R, G5_H; F = WALK5 + 5 * .165; top = TOP5; cren = top - .66; corb = cren - 1.05; roof = cren - .45; LOOP = [(0, 12.75), (12.75, 25.5), (25.5, 51.5), (51.5, 64.25), (64.25, 77), (77, 103), (103, 115.75), (115.75, 128.5), (128.5, 154.5), (154.5, 167.25), (167.25, 180)]
    south = lambda t: (-R * math.cos(math.radians(t)), H + R * math.sin(math.radians(t))); north = lambda t: (R * math.cos(math.radians(t)), -H - R * math.sin(math.radians(t))); pts = [(-R, -H), (-R, H)] + [south(b) for a, b in LOOP] + [(R, -H)] + [north(b) for a, b in LOOP]
    poly = [G5.xz(*p) for p in pts[:-1]]; base = found("oval foundation", poly); walls, uo = [], 0.0
    for p, q in zip(pts, pts[1:]): w = G5.wall(*p, *q, F, uo); uo += w.L; walls.append(w)
    holes = []; wn = dict(W=.86, H=1.95)
    for i, w in enumerate(walls):
        sub = ((i * .137) % .45, .0, (i * .137) % .45 + .55, 1); room = f"VALVES{i % 2}"
        if i == 0: holes.append([round_window(w, .66, F + 1.05, room=room, sub=sub, col=GREY, **wn), gate_door(w, w.L / 2, F, 1.50, 2.35, "STEELDOOR", GREY, True, "HALL"), round_window(w, w.L - .66, F + 1.05, room="VALVES1", sub=sub, col=GREY, **wn)])
        elif i == 12: holes.append([round_window(w, .66, F + 1.05, room=room, sub=sub, col=GREY, **wn), gate_door(w, w.L / 2, F, 1.0, 2.20, "PLANK", GREY, True, "HALL"), round_window(w, w.L - .66, F + 1.05, room="VALVES1", sub=sub, col=GREY, **wn)])
        elif w.L > 1.5: holes.append([round_window(w, w.L / 2, F + 1.05, room=room, sub=sub, col=GREY, **wn)])
        else: holes.append([])
    shell(walls, holes, base, F, corb, cren, roof, GREY); cap = GREYD
    for w in (walls[0], walls[12]): [merlon(w, w.L * k - .42, w.L * k + .42, cren + .10, top, GREY, cap) for k in (.17, .5, .83)]; [w.b("SMOOTH", w.L * k - .11, w.L * k + .11, corb - .28, corb + .04, 0, .15, GREY, top=False, bottom=True) for k in (.08, .36, .64, .92)]
    for sgn in (1, -1):                                 # merlons and brackets round both ends
        for t in [12.75 + 25.75 * k for k in range(7)]:
            c, s = math.cos(math.radians(t)), math.sin(math.radians(t)); r = R * math.cos(math.radians(6.4)) if t not in (38.5, 90, 141.5) else R * math.cos(math.radians(13)); o = (-c * r * sgn, (H + s * r) * sgn); d = (s * sgn, c * sgn); w = G5.wall(o[0] - d[0] * .42, o[1] - d[1] * .42, o[0] + d[0] * .42, o[1] + d[1] * .42, F); merlon(w, 0, .84, cren + .10, top, GREY, cap)
    for w in walls:
        if 1.0 > w.L or 1.5 < w.L < 2: k = w.L / 2; w.b("SMOOTH", k - .11, k + .11, corb - .28, corb + .04, 0, .15, GREY, top=False, bottom=True)
    # roof hatch and vents, the downpipes either side of the entry, conduit
    G5.box("METAL", .6, 1.5, -1.2, -.3, roof, roof + .45, GALV); [tube("METAL", G5.p(a, b, roof - .02), G5.p(a, b, roof + .6), .09, .09, 6, GALV, True) for a, b in ((-1.2, 1.8), (1.0, 3.0))]
    for u in (1.36, walls[0].L - 1.36): tube("METAL", walls[0].p(u, WALK5, .13), walls[0].p(u, corb + .02, .13), .05, .05, 6, mul(GREY, .8))
    if BRIEF_ADDITIONS: tablet(walls[1], walls[1].L / 2, F + 1.55, "TABLET5", .62)
    # forecourt between the drive and the steps; basin wall with its returns, spear fence and four lamps
    q = G5.rect(-9.15, -3.45, -5.08, 5.08); b2 = found("forecourt", q); mass("SMOOTH", q, b2, WALK5, GREY); G5.mark("FLOOR", -9.15, -3.45, -5.08, 5.08, b2 + BURY, WALK5); steps(walls[0], walls[0].L / 2, .95, F, WALK5, 5, .30, 1.20, WALK5 - .05)
    for s, e in ((-1, -15.9), (1, 9.5)): sitewall(G5, -5.33, 5.65 * s, -5.33, e, WALK5, "basin wall"); sitewall(G5, -5.0, 5.30 * s, -2.20, 5.30 * s, WALK5, "basin wall return"); twin_lamp(G5, -5.33, 5.30 * s, WALK5, "lamp pier"); twin_lamp(G5, -5.33, e + .36 * s, WALK5, "lamp pier")
    for w in (walls[0], walls[12]): solid(w, 0, w.L, base + BURY, cren, -R, 0)
    for s in (1, -1):
        for lo, hi in ((0, 1.35), (1.35, 2.55), (2.55, 3.45)): x = math.sqrt(R * R - ((lo + hi) / 2) ** 2); G5.mark("BOX", -x, x, *sorted((s * (H + lo), s * (H + hi))), base + BURY, cren)
    G5.mark("FLOOR", -3.2, 3.2, -4.6, 4.6, roof - .3, roof); return F


# ------------------------------------------------------------------------------------------------ 2. Gatehouses 6, in the notches of the Reservoir 6 ring
G6W = Frame((1647.97, -73.17), (.99987, -.0161), (.0161, .99987))                     # Outlet: centre of the west notch
G6E = Frame((1822.22, -75.995), (.99987, -.0161), (.0161, .99987))                    # Inlet: centre of the east notch
DECK6 = 95.33                                                                         # top of the existing Reservoir 6 dam wall in landmarks_v4.glb
TOP6W, TOP6E = (300.61999 + 38.11) * .3048, (298.69 + 43.34) * .3048                  # lidar maxima of B17 and B16: 103.25 and 104.25 m
DAM = Frame((1638.40, -73.17), (1, 0), (0, 1))                                        # in line with the balustrades of mt_tabor_hero_park.gd, clear of the path at x = 1638.8 .. 1641.1


def quoins(w, F, corb, col):
    """Long and short blocks up both corners of a wall, standing 45 mm proud."""
    n = int((corb - F) / .68); k = mul(col, .98)
    for i in range(n):
        L = (.66, .40)[i % 2]; y0, y1 = F + .68 * i + .02, F + .68 * (i + 1) - .02
        for a, b, e, o in ((-.045, L, L, w.u), (w.L - L, w.L + .045, w.L - L, -w.u)): w.q("SMOOTH", a, b, y0, y1, .045, k); T("SMOOTH", [w.p(e, y0, 0), w.p(e, y0, .045), w.p(e, y1, .045), w.p(e, y1, 0)], mul(k, .9), o); T("SMOOTH", [w.p(a, y1, .045), w.p(b, y1, .045), w.p(b, y1, 0), w.p(a, y1, 0)], k, UP, w.u)


def rect_gatehouse(G, a0, a1, b0, b1, F, top, nside, col, land, label):
    """Block-patterned box with nside windows north and south, and a door between two windows east and west. land: the side of the entrance."""
    cren = top - .66; corb = cren - 1.0; roof = cren - .5; base = found(label, G.rect(a0, a1, b0, b1)); W = G.wall(a0, b0, a0, b1, F); So = G.wall(a0, b1, a1, b1, F, W.L); Ea = G.wall(a1, b1, a1, b0, F, W.L + So.L); No = G.wall(a1, b0, a0, b0, F, 2 * W.L + So.L); walls = [W, So, Ea, No]; holes = []; cap = GREYD if col is not PAINTED else PAINTED
    for i, w in enumerate(walls):
        h = []; sub = lambda j: (((i * 3 + j) * .17) % .45, 0, ((i * 3 + j) * .17) % .45 + .5, 1)
        if i in (1, 3): h += [square_window(w, w.L * (j + .5) / nside, F + .95, 1.02, 1.95, f"VALVES{(i + j) % 2}", sub(j), col) for j in range(nside)]
        else: entry = w is (W if land == "W" else Ea); h += [square_window(w, w.L * k, F + .95, 1.02, 1.95, f"VALVES{j}", sub(j), col) for j, k in enumerate((.21, .79))] + [gate_door(w, w.L / 2, F, *((1.62, 2.40, "STEELDOOR") if entry else (1.05, 2.25, "PLANK")), col, False, "HALL")]
        holes.append(h)
    shell(walls, holes, base, F, corb, cren, roof, col); [quoins(w, F, corb, col) for w in walls]
    for i, w in enumerate(walls):                       # corner merlons belong to the east and west walls, the others butt against them
        e = i in (0, 2); n = 2 if w.L < 11 else 3; ends = ((-.28, .60), (w.L - .60, w.L + .28)) if e else ((.09, .66), (w.L - .66, w.L - .09)); [merlon(w, a + (0 if e else .05), b - (0 if e else .05), cren + .10, top, col, cap) for a, b in ends]; [merlon(w, w.L * (j + 1) / (n + 1) - .45, w.L * (j + 1) / (n + 1) + .45, cren + .10, top, col, cap) for j in range(n)]
    G.box("METAL", (a0 + a1) / 2 - .5, (a0 + a1) / 2 + .5, b0 + 2, b0 + 3, roof, roof + .5, GALV); [tube("METAL", G.p(a, b, roof - .02), G.p(a, b, roof + .7), .10, .10, 6, GALV, True) for a, b in ((a0 + 2, b1 - 2), (a1 - 2, b1 - 3))]; tube("METAL", G.p(a0 + 1.5, b0 + 1.5, roof), G.p(a0 + 1.5, b0 + 1.5, top + 1.2), .03, .02, 4, GALV)
    G.mark("BOX", a0, a1, b0, b1, base + BURY, cren); G.mark("FLOOR", a0 + .3, a1 - .3, b0 + .3, b1 - .3, roof - .3, roof); return walls, base


def outlet6():
    begin("MtTabor_OutletGatehouse6"); a, b = 32 * .3048 / 2, 35 * .3048 / 2; F = DECK6 + .16; (W, So, Ea, No), base = rect_gatehouse(G6W, -a, a, -b, b, F, TOP6W, 4, GREY, "W", "outlet foundation"); balcony(Ea, .35, Ea.L - .35, F); ladder(Ea, Ea.L * .5 + 1.35, F, TOP6W - .1)
    if BRIEF_ADDITIONS: tablet(W, W.L * .345, F + 1.45, "TABLET6")
    # promenade: basin wall between the existing balustrades, and a bridge from the dam crest over the concrete path (2.1 m headroom) to the door
    for s, e in ((-1, -19.15), (1, 9.45)): sitewall(DAM, 0, 2.95 * s, 0, e, DECK6, "promenade wall"); twin_lamp(DAM, 0, 2.62 * s, DECK6, "lamp pier")
    q = DAM.rect(-.2, .2, -2.28, 2.28); top = DECK6 + .02; mass("SMOOTH", q, found("bridge abutment", q), top - .22, GREY, None); x0, x1 = 1638.2, W.xz(W.L / 2)[0] + .05; br = [(x0, -75.45), (x1, -75.45), (x1, -70.89), (x0, -70.89)]; mass("SMOOTH", br, top - .22, top, GREY); T("SMOOTH", [(x, top - .22, z) for x, z in br], mul(GREY, .7), -UP)
    mark("FLOOR", ((x0 + x1) / 2, top - .11, -73.17), None, (x1 - x0, .22, 4.56)); w = W; m = w.L / 2; w.b("CONC", m - 1.1, m + 1.1, top - .02, F, .0, .45, SLAB); solid(w, m - 1.1, m + 1.1, DECK6 - .1, F, 0, .45, "FLOOR")
    for z in (-75.37, -70.97): P = [V(x, top, z) for x in (1638.85, 1640.25, 1641.65, x1 - .12)]; [tube("IRON", p - UP * .04, p + UP * 1.02, .024, .024, 4, IRON) for p in P]; [tube("IRON", P[0] + UP * h, P[-1] + UP * h, .022, .022, 4, IRON) for h in (.5, 1.0)]; mark("PROP", ((1638.85 + x1) / 2, top + .5, z), None, (x1 - 1638.85, 1.0, .08))
    panel("GRATE", So.r(1.6, 2.5, F - 1.5, F - .7, .03), 0, .9, srgb(70, 72, 76))


def inlet6():
    begin("MtTabor_InletGatehouse6"); a0 = -8.85; a1 = a0 + 48 * .3048; b = 43 * .3048 / 2; F = DECK6 + 7 * .17; (W, So, Ea, No), base = rect_gatehouse(G6E, a0, a1, -b, b, F, TOP6E, 5, PAINTED, "E", "inlet foundation"); balcony(W, W.L * .30, W.L * .70, F); ladder(W, W.L * .5 + 1.35, F, TOP6E - .1)
    for k in (.35, .5, .65): W.q("SMOOTH", W.L * k - .35, W.L * k + .35, F - 1.9, F - 1.3, .012, srgb(40, 42, 42)); [tube("IRON", W.p(W.L * k + x, F - 1.95, .03), W.p(W.L * k + x, F - 1.25, .03), .016, .016, 3, IRON) for x in (-.2, 0, .2)]      # barred vents below the floor line
    if BRIEF_ADDITIONS: tablet(Ea, Ea.L * .36, F + 1.45, "TABLET6")
    # landing in front of the seven steps, flush with the dam crest north and south of the chlorination house
    xw = Ea.xz(Ea.L / 2)[0] - .05; q = [(xw, -80.35), (1833.36, -80.35), (1833.36, -71.45), (xw, -71.45)]; steps(Ea, Ea.L / 2, .95, F, DECK6, 7, .28, 1.15, DECK6 - .05); b2 = found("inlet landing", q); mass("SMOOTH", q, b2, DECK6, GREY); mark("FLOOR", ((q[0][0] + 1833.36) / 2, (b2 + BURY + DECK6) / 2, -75.9), None, (1833.36 - q[0][0], DECK6 - b2 - BURY, 8.9))
    D = Frame((1833.66, -75.9), (1, 0), (0, 1))
    for s, e in ((-1, -16.0), (1, 15.6)): k = 4.75 if s < 0 else 4.80; sitewall(D, 0, (k + .33) * s, 0, e, DECK6, "promenade wall"); twin_lamp(D, 0, k * s, DECK6, "lamp pier")


# ------------------------------------------------------------------------------------------------ light timber building helpers
def roof(pts, eave, th=.15, bare=(), col=MOSSY, soff=SOFF, edge=BROWN):
    """Shingled roof plane with a soffit and fascias. eave: direction of the courses. bare: edges that die into another roof."""
    P = [V(*p) for p in pts]; n = normal(P); P, n = (P[::-1], -n) if n[1] < 0 else (P, n); bare = {frozenset((i, (i + 1) % len(pts))) for i in bare}; rev = normal([V(*p) for p in pts])[1] < 0; idx = list(range(len(pts)))[::-1] if rev else list(range(len(pts)))
    o = min(P, key=lambda p: p[1]); T("SHINGLE", P, col, n, eave, org=o); D = [p - UP * th for p in P]; T("SMOOTH", D, soff, -n, eave); c = np.mean(P, 0)
    for k in range(len(P)):
        m = (k + 1) % len(P)
        if frozenset((idx[k], idx[m])) not in bare: T("PAINT", [D[k], D[m], P[m], P[k]], edge, np.cross(P[m] - P[k], unit(n)))


def batten(w, a, b, width=.15, d=.035, col=TUDOR):
    """Half-timber board from point a to point b (u, v) on a wall face."""
    a, b = np.array(a, float), np.array(b, float); t = unit(b - a); s = np.array([-t[1], t[0]]) * width / 2; q = [a - s, b - s, b + s, a + s]; w.poly("TIMBER", q, d, col, w.u * t[0] + UP * t[1])
    for k, m in ((0, 1), (2, 3)): o = w.u * (q[k] - (a + b) / 2 + t * 0)[0] + UP * (q[k] - a if k == 0 else q[k] - b)[1]; o = (w.u * s[0] + UP * s[1]) * (-1 if k == 0 else 1); T("TIMBER", [w.p(*q[k], 0), w.p(*q[m], 0), w.p(*q[m], d), w.p(*q[k], d)], mul(col, .85), o, w.u * t[0] + UP * t[1])


def casement(w, u0, u1, v0, v1, room, sub, col, trim=.11, mull=1):
    """Timber window in a thin wall: casing, glass, lit room. Returns the hole."""
    D = .30
    for u, o in ((u0, w.u), (u1, -w.u)): T("PAINT", [w.p(u, v0, 0), w.p(u, v0, -D), w.p(u, v1, -D), w.p(u, v1, 0)], col, o, UP)
    for v, o in ((v0, UP), (v1, -UP)): T("PAINT", [w.p(u0, v, 0), w.p(u1, v, 0), w.p(u1, v, -D), w.p(u0, v, -D)], col, o, w.u)
    for a, b, c, d in ((u0 - trim, u0, v0 - trim, v1 + trim), (u1, u1 + trim, v0 - trim, v1 + trim), (u0, u1, v0 - trim, v0), (u0, u1, v1, v1 + trim)): w.q("PAINT", a, b, c, d, .03, col)
    for k in range(1, mull + 1): c = u0 + (u1 - u0) * k / (mull + 1); w.q("PAINT", c - .03, c + .03, v0, v1, -.05, col)
    glass(w.r(u0, u1, v0, v1, -.07), w.n); S(room, w.r(u0, u1, v0, v1, -D), sub=sub); return u0, u1, v0, v1


def leaf(w, u0, u1, v0, v1, region, col, trim=.11, D=.14, sub=(0, 0, 1, 1), tint=WHITE):
    """Door picture in a reveal with a casing. Returns the hole."""
    for u, o in ((u0, w.u), (u1, -w.u)): T("PAINT", [w.p(u, v0, 0), w.p(u, v0, -D), w.p(u, v1, -D), w.p(u, v1, 0)], col, o, UP)
    T("PAINT", [w.p(u0, v1, 0), w.p(u1, v1, 0), w.p(u1, v1, -D), w.p(u0, v1, -D)], col, -UP, w.u)
    for a, b, c, d in ((u0 - trim, u0, v0, v1 + trim), (u1, u1 + trim, v0, v1 + trim), (u0, u1, v1, v1 + trim)): w.q("PAINT", a, b, c, d, .03, col)
    S(region, w.r(u0, u1, v0, v1, -D), tint, sub); return u0, u1, v0, v1


def swatch_box(sw, c, size, R=None, skip="b"):
    R = np.eye(3) if R is None else R; h = np.array(size) / 2; c = V(*c)
    for k, (i, s) in {"e": (0, 1), "w": (0, -1), "t": (1, 1), "b": (1, -1), "s": (2, 1), "n": (2, -1)}.items():
        if k in skip: continue
        j, l = [q for q in (0, 1, 2) if q != i]; P = []
        for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1)): q = np.zeros(3); q[i], q[j], q[l] = s, a, b; P.append(c + R @ (q * h))
        n = np.zeros(3); n[i] = s; E(sw, P, R @ n)


def lantern(w, u, v):
    """Wall lantern with a warm pane."""
    w.b("IRON", u - .10, u + .10, v + .22, v + .27, 0, .24, IRON, bottom=True); swatch_box("warm", w.p(u, v + .11, .13), (.14, .22, .14), w.R, "t"); w.b("IRON", u - .03, u + .03, v + .02, v + .22, 0, .05, IRON)


def bench(F, a0, a1, b, y, back=-1):
    """Timber slat bench on concrete ends. back: side of the backrest, 0 for none."""
    for a in (a0 + .15, a1 - .15): F.box("SMOOTH", a - .06, a + .06, b - .2, b + .2, y - .06, y + .40, GREY)
    F.box("CEDAR", a0, a1, b - .23, b + .23, y + .40, y + .47, CEDARC, "")
    if back: F.box("CEDAR", a0, a1, *sorted((b + .20 * back, b + .26 * back)), y + .58, y + .88, CEDARC, ""); [F.box("IRON", a - .03, a + .03, *sorted((b + .19 * back, b + .26 * back)), y + .44, y + .60, IRON) for a in (a0 + .2, a1 - .2)]
    F.mark("PROP", a0, a1, b - .26, b + .26, y, y + (.88 if back else .47))


# ------------------------------------------------------------------------------------------------ 3a. Visitor Center / park office (B21)
VC = Frame((2038.99, -592.89), (.9805, .196), (-.196, .9805)); VC_F = 152.20            # north-west eaves corner; b runs to the front


def visitor_center():
    begin("MtTabor_VisitorCenter"); F = VC_F; E_, R_ = F + 2.55, F + 4.90; k1, k2 = 2.35 / 3.625, 2.35 / 3.845; L, M = (.42, 6.83, .42, 10.65), (6.83, 9.51, .42, 7.27); base = min(found("front wing", VC.rect(*L)), found("east wing", VC.rect(*M))); ev = lambda a: E_ + k1 * a - .15; ew = E_ + k2 * .42 - .15
    W, So, E1 = VC.wall(L[0], L[2], L[0], L[3], F), VC.wall(L[0], L[3], L[1], L[3], F), VC.wall(L[1], L[3], L[1], M[3], F); S2, E2, No = VC.wall(M[0], M[3], M[1], M[3], F), VC.wall(M[1], M[3], M[1], M[2], F), VC.wall(M[1], M[2], L[0], L[2], F); wl = F - .12; top = ev(.42)
    hw = [casement(W, 1.2, 2.7, F + .95, F + 1.95, "OFFICE", (0, .2, .5, 1), BROWN), casement(W, 4.2, 5.7, F + .95, F + 1.95, "OFFICE", (.5, .2, 1, 1), BROWN)]; gb = F - .08
    hs = [leaf(So, .32, 2.98, gb, gb + 2.25, "GARAGE", BROWN), leaf(So, 3.43, 6.09, gb, gb + 2.25, "GARAGE", BROWN)]; df = F + .17
    h2 = [leaf(S2, .14, 1.04, df, df + 2.05, "VCDOOR", BROWN)]; he = [casement(E2, .9, 1.9, F + 1.05, F + 2.05, "VISITOR", (0, .1, .45, .9), BROWN), casement(E2, 4.6, 5.9, F + 1.05, F + 2.05, "VISITOR", (.5, .1, 1, .9), BROWN)]
    hn = [casement(No, 1.0, 2.2, F + .95, F + 1.95, "VISITOR", (.2, .1, .7, .9), BROWN), casement(No, 5.1, 6.9, F + .95, F + 1.95, "OFFICE", (.1, .1, .8, .9), BROWN)]; hb = [casement(No, 5.3, 6.5, F - 1.35, F - .65, "OFFICE", (.1, .5, .5, 1), BROWN, .08)]
    for w, h, t in ((W, hw, top), (So, hs, top), (E1, [], top), (S2, h2, ew), (E2, he, ew), (No, hn, top if top < ew else ew)): w.skin("LAP", 0, w.L, wl if w is not So else gb, t, h, 0, CREAM); w.skin("SMOOTH", 0, w.L, base, wl if w is not So else gb, hb if w is No else (), 0, GREY)
    # gables: shingled roof lines follow the survey ridges; the street gable is half-timbered stucco, the others lap siding
    So.poly("STUCCO", [(0, top), (So.L, top), (So.L / 2, R_ - .15)], 0, STUC); So.b("TIMBER", 0, So.L, top - .10, top + .10, 0, .04, TUDOR)
    for a, b in (((So.L / 2, top), (So.L / 2, R_ - .35)), ((So.L * .28, top), (So.L * .28, top + 1.10)), ((So.L * .72, top), (So.L * .72, top + 1.10)), ((So.L * .28, top + .1), (So.L * .46, top + 1.25)), ((So.L * .72, top + .1), (So.L * .54, top + 1.25))): batten(So, a, b)
    E2.poly("LAP", [(0, ew), (E2.L, ew), (E2.L / 2, R_ - .15)], 0, CREAM); g = No.L - So.L / 2; No.poly("LAP", [(No.L - So.L, min(top, ew)), (No.L, min(top, ew)), (g, R_ - .15)], 0, CREAM)
    for w, ends in ((So, (0, So.L)), (E1, (0,)), (S2, (S2.L,)), (E2, (0, E2.L)), (No, (0, No.L)), (W, (0, W.L))):
        for u in ends: a, b = (u, u + .10) if u == 0 else (u - .10, u); w.q("PAINT", a, b, wl, (top if w in (So, E1, W) else ew) - .02, .022, BROWN)
    p = lambda a, b, y: VC.p(a, b, y); A, B = V(VC.a[0], 0, VC.a[1]), V(VC.b[0], 0, VC.b[1]); X = p(3.625, 3.845, R_)
    roof([p(0, 0, E_), p(0, 11.07, E_), p(3.625, 11.07, R_), p(3.625, 0, R_)], B, bare=(2,)); roof([p(7.25, 11.07, E_), p(7.25, 7.69, E_), X, p(3.625, 11.07, R_)], B, bare=(1, 2)); roof([p(7.25, 0, E_), p(3.625, 0, R_), X], B, bare=(1, 2))
    roof([p(7.25, 7.69, E_), p(9.93, 7.69, E_), p(9.93, 3.845, R_), X], A, bare=(2, 3)); roof([p(7.25, 0, E_), X, p(9.93, 3.845, R_), p(9.93, 0, E_)], A, bare=(0, 1))
    for a, b in ((p(0, 11.07, E_ - .04), p(0, 0, E_ - .04)), (p(7.3, 7.76, E_ - .04), p(9.9, 7.76, E_ - .04)), (p(7.32, 7.72, E_ - .04), p(7.32, 11.05, E_ - .04))): tube("METAL", a, b, .06, .06, 5, BROWN)
    tube("METAL", E1.p(.2, F - .1, .07), E1.p(.2, E_ - .1, .07), .045, .045, 5, BROWN); VC.box("SMOOTH", 2.0, 2.6, 2.6, 3.2, E_ + 1.1, R_ + .55, srgb(150, 96, 78)); VC.box("SMOOTH", 1.94, 2.66, 2.54, 3.26, R_ + .55, R_ + .65, GREY, "")
    # entrance corner: paved yard, two steps, sign, map board, open door notice, Lost & Found box, lanterns, bench
    q = VC.rect(6.83, 11.2, 7.27, 11.0); yp = F - .10; b2 = found("entrance yard", q); mass("SMOOTH", q, b2, yp, GREY); VC.mark("FLOOR", 6.83, 11.2, 7.27, 11.0, b2 + BURY, yp); q = VC.rect(.3, 6.95, 10.66, 11.9); b3 = found("garage apron", q); mass("SMOOTH", q, b3, gb, GREY); VC.mark("FLOOR", .3, 6.95, 10.66, 11.9, b3 + BURY, gb)
    for d, y in ((1.05, df), (1.40, yp + .135)): S2.b("CONC", .0, 1.30, yp - .03, y - (.0 if d < 1.1 else 0), 0 if d < 1.1 else 1.05, d, SLAB)
    solid(S2, 0, 1.3, yp, df, 0, 1.05, "FLOOR"); lean(S2.p(.65, df, 1.05), S2.p(.65, yp, 1.55), S2.u, 1.3, .25)
    S2.b("PAINT", 1.22, 2.54, F + .98, F + 1.84, 0, .05, GREENB, bottom=True); S("VC", S2.r(1.24, 2.52, F + 1.00, F + 1.82, .055)); S2.b("PAINT", 1.50, 2.06, F + .68, F + .90, 0, .03, GREENB, bottom=True); S("OPEN", S2.r(1.52, 2.04, F + .69, F + .89, .034)); S("HOURS", E1.r(2.72, 3.14, F + 1.15, F + 1.71, .02))
    E1.b("TIMBER", .52, 2.28, F + .72, F + 1.88, 0, .05, CEDARC, bottom=True); S("WALLMAP", E1.r(.57, 2.23, F + .77, F + 1.83, .055)); lantern(S2, 1.87, F + 1.98); lantern(So, So.L / 2 - .01, F + 1.75)
    S2.b("IRON", 2.14, 2.52, yp - .01, yp + .95, .12, .46, IRON); S2.b("IRON", 2.20, 2.46, yp + .95, yp + 1.10, .16, .40, IRON); bench(VC, 9.3, 10.9, 8.35, yp)
    for r in (L, M): VC.mark("BOX", *r, base + BURY, E_)
    VC.mark("FLOOR", .3, 6.9, .3, 10.7, E_ + .1, E_ + .6); return F


# ------------------------------------------------------------------------------------------------ 3b. Comfort station of 1928 (B20)
CS = Frame((2070.99, -574.35), (.985, -.171), (.171, .985)); CS_F = 151.98


def comfort_station():
    begin("MtTabor_ComfortStation"); F = CS_F; k = 1.07; R1, R2, R3 = F + 5.30, F + 3.96, F + 3.77; y1 = lambda a: R1 - k * abs(a - 2.8); y2 = lambda a: R2 - k * abs(a - 6.1); A, B = V(CS.a[0], 0, CS.a[1]), V(CS.b[0], 0, CS.b[1]); p = CS.p; th = .14
    M, Y, H = (.25, 5.35, .25, 6.95), (5.35, 7.42, 3.15, 6.70), (7.42, 9.75, 3.10, 6.60); base = min(found("main room", CS.rect(*M)), found("bay", CS.rect(*Y))); ap = lambda a: F + .05 - .105 * max(a, 0) * .62       # paving falls to the east
    So, We, No, Ea = CS.wall(M[0], M[3], M[1], M[3]), CS.wall(M[0], M[2], M[0], M[3]), CS.wall(M[1], M[2], M[0], M[2]), CS.wall(M[1], M[3], M[1], M[2]); S2, E2, N2 = CS.wall(Y[0], Y[3], Y[1], Y[3]), CS.wall(Y[1], Y[3], Y[1], Y[2]), CS.wall(Y[1], Y[2], Y[0], Y[2])
    hm = [leaf(So, .55, 1.50, ap(1.2) + .05, ap(1.2) + 2.05, "STEELDOOR", TUDOR, sub=(.02, 0, .49, 1), tint=srgb(206, 176, 150))]; hw = [leaf(S2, 1.20, 2.00, ap(6.9) + .05, ap(6.9) + 2.05, "STEELDOOR", TUDOR, sub=(.02, 0, .49, 1), tint=srgb(206, 176, 150))]; lit = [casement(We, 1.3 + 2.1 * i, 2.1 + 2.1 * i, F + 1.25, F + 1.85, "REST", (.1 + .4 * i, .4, .5 + .4 * i, .9), TUDOR, .08) for i in range(2)]; ln = [casement(No, 1.9, 3.2, F + 1.2, F + 2.0, "REST", (.2, .3, .8, .9), TUDOR, .08)]
    c = lambda y, a: y(a) - th
    So.skin("STUCCO", 0, So.L, base, c(y1, M[0]), hm, 0, STUC); So.poly("STUCCO", [(0, c(y1, M[0])), (So.L, c(y1, M[1])), (2.8 - M[0], R1 - th)], 0, STUC); No.skin("STUCCO", 0, No.L, base, c(y1, M[0]), ln, 0, STUC); No.poly("STUCCO", [(0, c(y1, M[1])), (No.L, c(y1, M[0])), (M[1] - 2.8, R1 - th)], 0, STUC)
    We.skin("STUCCO", 0, We.L, base, c(y1, M[0]), lit, 0, STUC); Ea.skin("STUCCO", Ea.L - 2.9, Ea.L, base, c(y1, M[1]), (), 0, STUC); Ea.q("STUCCO", 0, .25, base, c(y1, M[1]), 0, STUC)
    for w, h, flip in ((S2, hw, False), (N2, [], True)):
        e0, e1 = (c(y2, Y[0]), c(y2, Y[1])) if not flip else (c(y2, Y[1]), c(y2, Y[0])); lo = min(e0, e1); pk = 6.1 - Y[0] if not flip else Y[1] - 6.1; w.skin("STUCCO", 0, w.L, base, lo, h, 0, STUC); w.poly("STUCCO", [(0, lo), (w.L, lo), (w.L, max(e1, lo)), (pk, R2 - th), (0, max(e0, lo))], 0, STUC)
    E2.q("STUCCO", 0, E2.L, base, c(y2, Y[1]), 0, STUC)
    # half timber: bargeboards, tie, king post and the two curved braces of the men's gable; five arched vents in the small one
    g = 2.8 - M[0]; yt = R1 - 1.72; x = (R1 - th - yt) / k; batten(So, (g - x + .02, yt), (g + x - .02, yt), .18); batten(So, (g, yt), (g, R1 - .40), .16)
    for s in (-1, 1): P = [(g + s * 1.02, yt + .05), (g + s * .78, yt + .48), (g + s * .36, yt + .86), (g + s * .06, yt + 1.05)]; [batten(So, a, b, .15) for a, b in zip(P, P[1:])]
    for u, v in ((-.36, -1.18), (0, -1.18), (.36, -1.18), (-.18, -.78), (.18, -.78)): a = .75 + u; b = R2 + v; r = .065; E("black", [S2.p(a + i, b + j, .012) for i, j in ((-r, 0), (r, 0), (r, .17), (r * .6, .23), (0, .25), (-r * .6, .23), (-r, .17))], S2.n)
    roof([p(0, 0, y1(0)), p(0, 7.2, y1(0)), p(2.8, 7.2, R1), p(2.8, 0, R1)], B, th, (2,), edge=TUDOR); roof([p(5.6, 7.2, y1(5.6)), p(5.6, 0, y1(5.6)), p(2.8, 0, R1), p(2.8, 7.2, R1)], B, th, (2,), edge=TUDOR)
    roof([p(5.076, 2.9, y2(5.076)), p(5.076, 6.92, y2(5.076)), p(6.1, 6.92, R2), p(6.1, 2.9, R2)], B, th, (0, 2), edge=TUDOR); roof([p(7.64, 6.92, y2(7.64)), p(7.64, 2.9, y2(7.64)), p(6.1, 2.9, R2), p(6.1, 6.92, R2)], B, th, (2,), edge=TUDOR)
    x0 = 6.1 + (R2 - R3) / k; ye = F + 2.25; xe = 6.1 + (R2 - ye) / k; roof([p(xe, 6.65, ye), p(9.95, 6.65, ye), p(9.95, 4.78, R3), p(x0, 4.78, R3)], A, th, (2, 3), edge=TUDOR); roof([p(xe, 2.9, ye), p(x0, 4.78, R3), p(9.95, 4.78, R3), p(9.95, 2.9, ye)], A, th, (0, 1), edge=TUDOR)
    # shelter: slab, back wall, post with curved braces, bench; then the round store with its cone and weathervane
    sl = F - .55; q = CS.rect(Y[1], 11.05, 3.10, 6.75); b2 = found("shelter slab", q); mass("SMOOTH", q, b2, sl, GREY); CS.mark("FLOOR", Y[1], 11.05, 3.1, 6.75, b2 + BURY, sl); N3 = CS.wall(9.0, 3.2, Y[1], 3.2); N3.q("STUCCO", 0, N3.L, sl, ye + .1, 0, STUC); N3.q("STUCCO", 0, N3.L, sl, ye + .1, -.18, STUC, True); CS.mark("BOX", Y[1], 9.0, 3.2, 3.38, sl, ye)
    CS.box("TIMBER", 8.62, 8.82, 6.28, 6.48, sl, ye - .02, TUDOR, up=True); CS.box("TIMBER", Y[1], 9.3, 6.30, 6.46, ye - .10, ye + .10, TUDOR, ""); w = CS.wall(7.5, 6.46, 9.3, 6.46)
    for s in (-1, 1): batten(w, (1.22 + .06 * s, ye - .75), (1.22 + .30 * s, ye - .36), .12, .02); batten(w, (1.22 + .30 * s, ye - .36), (1.22 + .58 * s, ye - .12), .12, .02)
    mark("POLE", p(8.72, 6.38, sl), None, (.2, 2.6, .2)); bench(CS, 7.55, 8.75, 3.75, sl); c0, r = (9.9, 4.8), 1.1; t0 = [math.radians(69 + 42 * 0)] + [math.radians(111 + 31.8 * i) for i in range(1, 10)]; t0.insert(1, math.radians(111)); ring = [(c0[0] - r * math.cos(t), c0[1] + r * math.sin(t)) for t in t0]
    b3 = found("round store", [CS.xz(*q) for q in ring]); yw = F + 2.42
    for i, (a, b) in enumerate(zip(ring, ring[1:] + ring[:1])): w = CS.wall(*a, *b, 0, i * .6); h = [leaf(w, .05, w.L - .05, sl + .16, sl + 1.98, "PLANK", TUDOR, .05)] if i == 0 else []; w.skin("STUCCO", 0, w.L, b3, yw, h, 0, STUC)
    cone = [(c0[0] - 1.38 * math.cos(t), c0[1] + 1.38 * math.sin(t)) for t in t0]; tip = p(*c0, F + 4.48)
    for a, b in zip(cone, cone[1:] + cone[:1]): P, Q = p(*a, yw - .14), p(*b, yw - .14); T("SHINGLE", [P, Q, tip], MOSSY, UP, Q - P, org=P); T("PAINT", [P - UP * .1, Q - UP * .1, Q, P], TUDOR, (P + Q) / 2 - p(*c0, yw - .14))
    T("SMOOTH", [p(*a, yw - .24) for a in cone], SOFF, -UP); CS.box("GRANITE", 9.5, 10.3, 5.80, 6.25, sl - .02, sl + .15, GRAN); tube("IRON", tip - UP * .15, tip + UP * .85, .02, .012, 4, IRON); w = CS.wall(9.55, 4.8, 10.25, 4.8); y = tip[1] + .55
    for a, b in (((-.02, y), (.72, y)), ((.35, y - .22), (.35, y + .0))): batten(w, a, b, .035, .012, IRON); batten(Wall(w.xz(w.L), w.xz(0)), (w.L - a[0], a[1]), (w.L - b[0], b[1]), .035, .012, IRON)
    for w, f in ((w, 0), (Wall(w.xz(w.L), w.xz(0)), 1)): w.poly("IRON", [(.50 - f * .3, y + .03), (.50 - f * .3 + .22, y + .03), (.50 - f * .3 + .11, y + .24)], .006, IRON)      # the sailing silhouette
    # paving, drinking fountain, sign plates
    q = CS.rect(-.2, 7.7, 6.72, 8.75); b4 = found("paving", q); Y4 = [max(ap(a) + .0, span(*CS.xz(a, b))[1] + .04) for a, b in ((-.2, 6.72), (7.7, 6.72), (7.7, 8.75), (-.2, 8.75))]; Y4[0], Y4[1] = ap(-.2), ap(7.7); mass("SMOOTH", q, b4, 0, GREY, y1s=Y4); CS.mark("FLOOR", -.2, 3.6, 6.72, 8.75, b4 + BURY, ap(2.4)); CS.mark("FLOOR", 3.6, 7.7, 6.72, 8.75, b4 + BURY, ap(6.2))
    yb = ap(4.9); swatch_box("blue", So.p(4.45, yb + .95, .14), (.30, .22, .28), So.R, ""); swatch_box("blue", So.p(4.45, yb + 1.28, .05), (.22, .45, .10), So.R); swatch_box("blue", So.p(4.72, yb + .82, .15), (.28, .12, .30), So.R, ""); S("MEN", So.r(.18, .36, F + 1.4, F + 1.58, .012)); S("WOMEN", S2.r(.84, 1.02, F + .98, F + 1.16, .012)); lantern(So, 1.9, F + 1.85); lantern(S2, .65, F + 1.35)
    for r in (M, Y): CS.mark("BOX", *r, base + BURY, F + 2.3)
    mark("POLE", p(*c0, sl), None, (1.3, 3.2, 1.3)); CS.mark("FLOOR", .4, 7.3, .5, 6.8, F + 2.3, F + 2.7); return F


# ------------------------------------------------------------------------------------------------ 4a. Crater amphitheater
def ribbon(name, rows, col, top="SMOOTH", tcol=CAPM, label=None, floor=True):
    """Wall of varying height along stations (left xz, right xz, base, top); left is the side that faces the viewer walking left to right."""
    u = 0.0
    for (a, b, lo, hi), (c, d, lo2, hi2) in zip(rows, rows[1:]):
        m = V((a[0] + c[0]) / 2 - (b[0] + d[0]) / 2, 0, (a[1] + c[1]) / 2 - (b[1] + d[1]) / 2)
        for (p, q), s in (((a, c), 1), ((b, d), -1)): e = unit(V(q[0] - p[0], 0, q[1] - p[1])); T(name, [(p[0], lo, p[1]), (q[0], lo2, q[1]), (q[0], hi2, q[1]), (p[0], hi, p[1])], col, m * s, org=V(p[0], 0, p[1]) - e * u)
        u += math.dist(a, c); P = [V(a[0], hi, a[1]), V(c[0], hi2, c[1]), V(d[0], hi2, d[1]), V(b[0], hi, b[1])]; ax = P[1] - P[0]; T(top, P[:3], tcol, UP, ax, org=P[0]); T(top, [P[0], P[2], P[3]], tcol, UP, ax, org=P[0])
        if label: FOOT.append((OBJ, label, [tuple(map(float, q)) for q in (a, c, d, b)], max(lo, lo2)))
        i, j = np.array([a, b], float).mean(0), np.array([c, d], float).mean(0); t = unit(V(j[0] - i[0], 0, j[1] - i[1])); y0, y1 = max(lo, lo2) + BURY, (hi + hi2) / 2; mark("BOX", ((i[0] + j[0]) / 2, (y0 + y1) / 2, (i[1] + j[1]) / 2), np.c_[t, UP, np.cross(t, UP)], (math.dist(i, j), y1 - y0, max(math.dist(a, b), .1)))
    for (a, b, lo, hi), o in ((rows[0], rows[1]), (rows[-1], rows[-2])): T(name, [(a[0], lo, a[1]), (b[0], lo, b[1]), (b[0], hi, b[1]), (a[0], hi, a[1])], col, V(a[0] - o[0][0], 0, a[1] - o[0][1]))


def line_rows(p, q, half, n, rise, cap=None):
    """Stations of a straight wall: foundation under the lower ground, top at rise above the higher one (never below cap)."""
    p, q = np.array(p, float), np.array(q, float); d = unit(q - p); s = np.array([d[1], -d[0]]) * half; out = []
    for i in range(n + 1): m = p + (q - p) * i / n; g = ground([m + s * 3 - d * .8, m - s * 3 - d * .8, m - s * 3 + d * .8, m + s * 3 + d * .8]); out.append((tuple(m + s), tuple(m - s), g[0] - BURY - .15, max(g[1] + rise, cap or -1e9)))
    return out


def amphitheater():
    begin("MtTabor_Amphitheater"); C = (2001.5, -597.0)
    for R, a0, a1, n in ((13.0, -22, 28, 8), (18.5, -16, 18, 8), (24.0, -10, 24, 10)):      # three staggered basalt seating risers facing the stage
        rows = []
        for i in range(n + 1): t = math.radians(a0 + (a1 - a0) * i / n); at = lambda r: (C[0] + r * math.sin(t), C[1] + r * math.cos(t)); g = [span(*at(R + d)) for d in (-.9, -.25, 0, .25, .9)]; rows.append((at(R - .25), at(R + .25), min(x for x, y in g) - BURY - .20, max(y for x, y in g) + .42))
        ribbon("BASALT", rows, WHITE, label="seating riser")
    # stage at the north end: concrete deck on a basalt plinth, rear wall with short wings, steps at both front corners
    q = [(1997.0, -600.0), (2006.0, -600.0), (2006.0, -594.5), (1997.0, -594.5)]; b = found("stage", q); deck = ground(q)[1] + .58; mass("BASALT", q, b, deck - .12, WHITE, None); mass("SMOOTH", [(1996.9, -600.0), (2006.1, -600.0), (2006.1, -594.4), (1996.9, -594.4)], deck - .12, deck, GREY, "CONC"); mark("FLOOR", (2001.5, (b + BURY + deck) / 2, -597.2), None, (9.2, deck - b - BURY, 5.6))
    bk = [(1996.9, -600.5), (2006.1, -600.5), (2006.1, -600.02), (1996.9, -600.02)]; b2 = found("stage rear wall", bk); mass("BASALT", bk, b2, deck + 1.45, WHITE, None); mass("SMOOTH", [(1996.8, -600.58), (2006.2, -600.58), (2006.2, -599.94), (1996.8, -599.94)], deck + 1.45, deck + 1.57, CAPM, "SMOOTH", CAPM); mark("BOX", (2001.5, (b2 + BURY + deck + 1.57) / 2, -600.26), None, (9.3, deck + 1.57 - b2 - BURY, .6))
    for x0 in (1997.6, 2003.9):
        q = [(x0, -594.38), (x0 + 1.5, -594.38), (x0 + 1.5, -593.4), (x0, -593.4)]; b3 = found("stage steps", q)
        for i in range(3): mass("SMOOTH", [(x0, -594.38 + .33 * i), (x0 + 1.5, -594.38 + .33 * i), (x0 + 1.5, -594.05 + .33 * i), (x0, -594.05 + .33 * i)], b3, deck - .15 * (i + 1), GREY, "TREAD", SLAB)
        lean((x0 + .75, deck, -594.4), (x0 + .75, deck - .58, -593.15), (1, 0, 0), 1.5, .3)
    # basalt retaining wall on the parking side with ivy on its crater face, cut by the stone stairway
    d = np.array([13.3, -19.9]); d /= np.hypot(*d); M = np.array([2007.32, -560.48]); n = np.array([d[1], -d[0]])                       # d: along the wall to the north, n: down into the crater
    for p, q, k in (((1999.8, -549.2), M - d * 1.35, 5), (M + d * 1.35, (2013.1, -569.1), 4)):
        rows = line_rows(p, q, .30, k, .72); ribbon("BASALT", rows, WHITE, label="retaining wall")
        for i, (r, s) in enumerate(zip(rows, rows[1:])):
            if (i + k) % 3 == 0: continue
            a, c = (np.array(r[0]) + n * .07, np.array(s[0]) + n * .07); L = math.dist(a, c); y = min(r[3], s[3]); Q = [V(c[0], y - 1.25, c[1]), V(a[0], y - 1.25, a[1]), V(a[0], r[3] + .06, a[1]), V(c[0], s[3] + .06, c[1])]; Q = Q if normal(Q) @ V(n[0], 0, n[1]) > 0 else [Q[1], Q[0], Q[3], Q[2]]; panel("IVY", Q, i * 1.3, i * 1.3 + L, WHITE)
    # Visitors walk on the DEM, which lies up to 0.9 m above the drawn lawn here: eight long treads follow the DEM, then short ones go on down to the lawn.
    A = M - n * 2.75; L1, n1 = 7.1, 8; at = lambda b: A + n * b; B_ = np.linspace(0, L1, 30); hi = [span(*at(b))[1] for b in B_]; run = L1 / n1; rise = (hi[0] - hi[-1]) / (n1 - 1); yt = hi[0] + max(h - hi[0] + rise * min(int(b / run), n1 - 1) for h, b in zip(hi, B_)) + .03; n2 = 1
    while yt - rise * (n1 - 1 + n2) > span(*at(L1 + .33 * n2))[0] + .19: n2 += 1
    st = [(i * run, (i + 1) * run) for i in range(n1)] + [(L1 + .33 * i, L1 + .33 * (i + 1)) for i in range(n2)]; L = st[-1][1]; W = Frame(A, (n[1], -n[0]), n); yb = yt - rise * (n1 - 1); ye = yt - rise * (len(st) - 1); q = W.rect(-1.35, 1.35, 0, L + .25); base = found("stone stairway", q, .10); ax = V(W.a[0], 0, W.a[1])
    for i, (b0, b1) in enumerate(st): y = yt - i * rise; T("GRANITE", [W.p(-1.0, b0, y), W.p(1.0, b0, y), W.p(1.0, b1, y), W.p(-1.0, b1, y)], mul(GRAN, .62), UP, ax); w = W.wall(-1.0, b1, 1.0, b1); w.q("BASALT", 0, w.L, y - rise if i < len(st) - 1 else base, y, 0, mul(WHITE, .9))
    T("BASALT", [W.p(-1, 0, base), W.p(1, 0, base), W.p(1, 0, yt), W.p(-1, 0, yt)], WHITE, -V(n[0], 0, n[1])); lean(W.p(0, 0, yt), W.p(0, L1, yb), ax, 2.0, .4); lean(W.p(0, L1, yb), W.p(0, L, ye), ax, 2.0, .4)
    for s in (-1, 1): ribbon("BASALT", [(W.xz(1.35 * s, b), W.xz(1.0 * s, b), base, y + .45) for b, y in ((0, yt), (L1 / 2, (yt + yb) / 2), (L1, yb), (L + .25, ye))], WHITE)
    R_ = ((.25, yt), (L1 / 2, (yt + yb) / 2), (L1, yb), (L - .1, ye)); [tube("IRON", W.p(0, b, y - .08), W.p(0, b, y + .95), .024, .024, 5, IRON) for b, y in R_]; [tube("IRON", W.p(0, b, y + .94), W.p(0, c, z + .94), .024, .024, 5, IRON) for (b, y), (c, z) in zip(R_, R_[1:])]; return deck


# ------------------------------------------------------------------------------------------------ 4b. Gateway signs, trail map kiosk
def gateway_sign(name, region, x, z, front):
    """Carved and painted cedar panel between two posts on a basalt base, with a shingled cap."""
    begin(name); b = unit(np.array(front, float)); F = Frame((x, z), (b[1], -b[0]), b); q = F.rect(-1.55, 1.55, -.38, .38); base = found("basalt base", q); y = ground(q)[1] + .48; mass("BASALT", q, base, y, WHITE, None); mass("SMOOTH", F.rect(-1.62, 1.62, -.45, .45), y, y + .09, GREYD, "SMOOTH", CAPM); y += .09
    for s in (-1, 1): F.box("TIMBER", *sorted((1.22 * s, 1.44 * s)), -.11, .11, y, y + 1.78, CEDARC, up=True); F.box("IRON", *sorted((1.20 * s, 1.46 * s)), -.13, .13, y, y + .10, IRON)
    F.box("CEDAR", -1.22, 1.22, -.06, .06, y + .24, y + 1.46, GREENB, ""); F.box("CEDAR", -1.22, 1.22, -.09, .09, y + 1.50, y + 1.64, CEDARC, ""); F.box("CEDAR", -1.22, 1.22, -.09, .09, y + .10, y + .22, CEDARC, "")
    for s in (-1, 1): w = F.wall(-1.2 * s, .068 * s, 1.2 * s, .068 * s); S(region, w.r(0, w.L, y + .25, y + 1.45))
    A = V(F.a[0], 0, F.a[1])
    for s in (-1, 1): roof([F.p(-1.72, .46 * s, y + 1.72), F.p(1.72, .46 * s, y + 1.72), F.p(1.72, 0, y + 2.06), F.p(-1.72, 0, y + 2.06)], A, .05, (2,), edge=CEDARC)
    for s in (-1, 1): tube("IRON", F.p(1.05 * s, .36, y - .01), F.p(1.05 * s, .30, y + .09), .05, .07, 6, IRON, True); F.mark("BOX", -1.55, 1.55, -.38, .38, base + BURY, y) if s > 0 else F.mark("PROP", -1.44, 1.44, -.11, .11, y, y + 1.78)
    return y


def kiosk():
    begin("MtTabor_TrailKiosk"); F = Frame((2050.8, -581.3), VC.a, VC.b); q = F.rect(-1.05, 1.05, -.40, .40); base = found("kiosk base", q); y = ground(q)[1] + .22; mass("BASALT", q, base, y, WHITE, None); mass("SMOOTH", F.rect(-1.10, 1.10, -.45, .45), y, y + .07, GREYD, "SMOOTH", GREYD); y += .07; A = V(F.a[0], 0, F.a[1])
    for s in (-1, 1): F.box("TIMBER", *sorted((.72 * s, .90 * s)), -.09, .09, y, y + 2.42, CEDARC, up=True); F.box("BRONZE", *sorted((.70 * s, .92 * s)), -.11, .11, y, y + .14, srgb(150, 112, 62))
    F.box("BRONZE", -.72, .72, -.07, .07, y + .62, y + 1.98, srgb(160, 122, 70), ""); F.box("CEDAR", -.72, .72, -.05, .05, y + 2.02, y + 2.30, GREENB, "")
    for s in (-1, 1): w = F.wall(-.66 * s, .078 * s, .66 * s, .078 * s); S("MAP", w.r(.02, 1.30, y + .66, y + 1.94)); S("KIOSK", w.r(.30, 1.02, y + 2.03, y + 2.29, -.02)); roof([F.p(-1.2, .62 * s, y + 2.36), F.p(1.2, .62 * s, y + 2.36), F.p(1.2, 0, y + 2.84), F.p(-1.2, 0, y + 2.84)], A, .06, (2,), edge=CEDARC)
    F.box("IRON", -.6, .6, .07, .16, y + 2.00, y + 2.03, IRON, ""); F.mark("BOX", -1.05, 1.05, -.4, .4, base + BURY, y); F.mark("PROP", -.9, .9, -.11, .11, y, y + 2.4); mark("FLOOR", F.p(0, 0, y + 2.6), F.R, (2.4, .1, 1.1)); return y


# ------------------------------------------------------------------------------------------------ 5. Harvey W. Scott, 1838-1910
def loft(name, rings, col=WHITE, closed=True, caps=(False, False), flip=False):
    """Skin over equal-length rings of points, with shared vertices and smooth shading."""
    m = len(rings[0]); P = [p for r in rings for p in r]; y0, y1 = SHEETS[BAND_OF[name]][1][name]; lo, hi = min(p[1] for p in P), max(p[1] for p in P); fs = []
    for j in range(len(rings) - 1):
        for i in range(m if closed else m - 1): a, b, c, d = j * m + i, j * m + (i + 1) % m, (j + 1) * m + (i + 1) % m, (j + 1) * m + i; fs += [f[::-1] if flip else f for f in ((a, b, c), (a, c, d)) if np.linalg.norm(np.cross(P[f[1]] - P[f[0]], P[f[2]] - P[f[0]])) > 1e-6]
    emit(BAND_OF[name], P, [(abs(2 * (i % m) / m - 1) * .06 + .1, 1 - (y1 - 3 - (p[1] - lo) / max(hi - lo, 1e-6) * (y1 - y0 - 6)) / N) for i, p in enumerate(P)], col, fs, True)
    for k, r, s in ((0, rings[0], -1), (1, rings[-1], 1)):
        if caps[k]: n = normal(r); T(name, r, col, n * (-1 if flip else 1) * s)


def scott():
    begin("MtTabor_HarveyScott"); az = math.radians(160); G = Frame((1951.5, -552.5), (-math.cos(az), -math.sin(az)), (math.sin(az), -math.cos(az))); BR = srgb(214, 226, 206); q = G.rect(-2.3, 2.3, -2.3, 2.3); base = found("patio", q); y = ground(q)[1] + .06
    mass("BASALT", q, base, y, WHITE, "FLAG", srgb(214, 212, 208)); G.mark("FLOOR", -2.3, 2.3, -2.3, 2.3, base + BURY, y)
    for a0, a1, b0, b1 in ((-2.3, -1.95, -2.3, 2.3), (1.95, 2.3, -2.3, 2.3)): G.box("BASALT", a0, a1, b0, b1, y, y + .42); G.box("SMOOTH", a0 - .04, a1 + .04, b0 - .04, b1 + .04, y + .42, y + .50, CAPM, ""); G.mark("BOX", a0, a1, b0, b1, y, y + .5)
    for s in (-1, 1): bench(Frame(G.xz(1.62 * s, 0), (G.b[0], G.b[1]), (-G.a[0], -G.a[1])), .15, 1.75, 0, y, 0)
    # granite base 102 by 68 by 73 in with pilaster corners
    H = 73 * .0254; w, d = 102 * .0254 / 2 * .78, 68 * .0254 / 2; y0 = y
    G.box("GRANITE", -w, w, -d, d, y, y + .16, GRAN); G.box("GRANITE", -w + .10, w - .10, -d + .14, d - .14, y + .16, y + H, GRAN)
    for s in (-1, 1):
        for t in (-1, 1): G.box("GRANITE", *sorted(((w - .42) * s, (w - .04) * s)), *sorted(((d - .34) * t, (d - .06) * t)), y + .16, y + H - .22, GRAN)
    f = G.wall(-w + .42, d - .135, w - .42, d - .135); S("SCOTT", f.r(.03, f.L - .03, y + .34, y + .34 + (f.L - .06) * 1.25)); G.mark("BOX", -w, w, -d, d, y, y + H); y += H; G.box("BRONZE", -.60, .60, -.50, .50, y, y + .22, mul(BR, .8)); y += .22
    Z = 3.13; h = lambda t: y + t * Z; c, s_ = math.cos, math.sin; D = G.p
    el = lambda a, b, t, ra, rb, m=8, ph=0.0: [D(a + ra * c(2 * math.pi * i / m + ph), b - rb * s_(2 * math.pi * i / m + ph), h(t)) for i in range(m)]
    limb = lambda P, m=7: [[V(*p) + (r1 * c(2 * math.pi * i / m)) * e1 + (r2 * s_(2 * math.pi * i / m)) * e2 for i in range(m)] for p, r1, r2, e1, e2 in P]
    for s, fa, fb in ((-1, -.24, .10), (1, .26, -.06)):     # his right leg is at the viewer's left and forward
        loft("BRONZE", [el(fa, fb, .035, .115, .125), el(fa * .98, fb - .01, .13, .125, .14), el(fa * .88, fb, .26, .145, .165), el(fa * .74, fb * .7, .36, .175, .195), el(fa * .60, fb * .4, .49, .205, .23)], BR)
        loft("BRONZE", [[D(fa + .105 * x, fb + b, h(0)) for x, b in ((-1, -.14), (1, -.14), (1.05, .14), (.55, .34), (-.55, .34), (-1.05, .14))], [D(fa + .09 * x, fb + b, h(t)) for x, b, t in ((-1, -.12, .05), (1, -.12, .05), (1, .08, .045), (.5, .30, .018), (-.5, .30, .018), (-1, .08, .045))]], mul(BR, .9), caps=(False, True), flip=True)
    loft("BRONZE", [el(0, .02, .46, .30, .24, 10), el(0, .03, .55, .315, .255, 10), el(0, .03, .66, .325, .245, 10), el(0, .0, .78, .33, .215, 10), el(0, -.01, .835, .19, .15, 10)], mul(BR, .95))          # waistcoat and hips
    def coat(t, ra, rb, gap, b=0.0, k=0.0):
        out = []
        for i in range(12): u = gap + (2 * math.pi - 2 * gap) * i / 11; f = 1 + k * math.cos(u * 6); out.append(D(ra * f * s_(u) * -1, b + rb * f * c(u), h(t)))
        return out
    C = [coat(.235, .50, .44, .50, -.02, .055), coat(.33, .46, .39, .52, -.02, .04), coat(.45, .41, .335, .55, -.01, .02), coat(.58, .385, .305, .55, 0, 0), coat(.70, .405, .290, .50, 0, 0), coat(.79, .41, .25, .42, -.01, 0), coat(.825, .30, .19, .46, -.02, 0), coat(.845, .17, .15, .62, -.02, 0)]
    loft("BRONZE", C, BR, False); I = [[p + (D(0, 0, p[1]) - p) * .07 for p in r] for r in C[:4]]; loft("BRONZE", I, mul(BR, .6), False, flip=True); loft("BRONZE", [[a[i], b[i]] for a, b in zip([C[0]], [I[0]]) for i in range(12)], mul(BR, .7), False)
    for k in (0, 11): Q = [(a[k], b[k]) for a, b in zip(C, I)]; loft("BRONZE", [list(q) for q in Q], mul(BR, .8), False, flip=k == 0)
    A, B = V(G.a[0], 0, G.a[1]), V(G.b[0], 0, G.b[1])
    for s, t in ((-1, 1), (1, 1)): T("BRONZE", [D(.05 * s, .245, h(.60)), D(.19 * s, .262, h(.70)), D(.17 * s, .225, h(.79)), D(.10 * s, .165, h(.835))], mul(BR, 1.1), B)       # lapels
    # right arm stretched out to his right, palm down, index finger pointing; left arm bent, fist closed
    loft("BRONZE", limb([(D(-.33, -.01, h(.775)), .135, .125, B, UP), (D(-.58, .02, h(.765)), .115, .115, B, UP), (D(-.84, .06, h(.752)), .100, .100, B, UP), (D(-1.10, .11, h(.745)), .092, .088, B, UP), (D(-1.16, .12, h(.744)), .096, .090, B, UP), (D(-1.17, .12, h(.744)), .055, .045, B, UP)]), BR)
    loft("BRONZE", limb([(D(-1.15, .12, h(.744)), .050, .040, B, UP), (D(-1.25, .13, h(.744)), .070, .034, B, UP), (D(-1.34, .14, h(.741)), .062, .030, B, UP), (D(-1.42, .145, h(.733)), .030, .020, B, UP)], 6), BR, caps=(False, True)); tube("BRONZE", D(-1.33, .165, h(.744)), D(-1.50, .18, h(.742)), .020, .012, 5, BR, True); tube("BRONZE", D(-1.22, .18, h(.742)), D(-1.30, .25, h(.732)), .020, .013, 5, BR, True)
    loft("BRONZE", limb([(D(.34, -.01, h(.775)), .130, .125, UP, B), (D(.47, .0, h(.70)), .115, .120, (A + UP * .6) / 1.17, B), (D(.56, .04, h(.63)), .108, .112, (A + UP * .6) / 1.17, B), (D(.62, .17, h(.585)), .098, .098, A, UP), (D(.64, .34, h(.565)), .090, .088, A, UP), (D(.64, .36, h(.563)), .050, .045, A, UP)]), BR, flip=True); ball(None, D(.645, .43, h(.560)), .082, 8, 5, "BRONZE", BR)
    # neck, wing collar, bow tie and the bald head with moustache and goatee
    loft("BRONZE", [el(0, -.02, .825, .115, .11), el(0, .0, .875, .095, .10)], BR); loft("BRONZE", [el(0, -.01, .832, .135, .13), el(0, .0, .855, .118, .122)], mul(BR, 1.1)); box("BRONZE", D(0, .135, h(.843)), (.15, .045, .03), mul(BR, .8), G.R, "")
    hd = [(.868, .060, .060, .055), (.880, .088, .095, .035), (.900, .108, .125, .018), (.920, .118, .140, .006), (.940, .122, .148, .0), (.962, .118, .145, -.005), (.980, .098, .122, -.008), (.992, .066, .085, -.010), (1.0, .018, .022, -.012)]; loft("BRONZE", [el(0, b + .01, t, ra, rb, 10) for t, ra, rb, b in hd], BR, caps=(False, True))
    fr = lambda t: D(0, .0, h(t)); box("BRONZE", D(0, .165, h(.921)), (.036, .075, .045), BR, G.R @ np.array([[1, 0, 0], [0, .966, -.259], [0, .259, .966]]), "n"); box("BRONZE", D(0, .156, h(.9035)), (.115, .024, .034), mul(BR, .85), G.R, "n"); box("BRONZE", D(0, .150, h(.880)), (.062, .055, .040), mul(BR, .85), G.R, "n")
    for s in (-1, 1): box("BRONZE", D(.050 * s, .143, h(.9435)), (.064, .018, .028), mul(BR, .85), G.R, "n"); box("BRONZE", D(.122 * s, -.005, h(.925)), (.022, .075, .045), BR, G.R, ""); [ball(None, D(.0, .275 - .012 * k, h(.60 + .05 * k)), .012, 4, 2, "BRONZE", BR) for k in range(4)] if s > 0 else None
    G.mark("PROP", -.5, .5, -.4, .4, y - .22, y + Z); return y0


def build():
    BUCKETS.clear(); MARK.clear(); FOOT.clear()
    for f in (gatehouse5, outlet6, inlet6, visitor_center, comfort_station, amphitheater): f()
    if BRIEF_ADDITIONS: gateway_sign("MtTabor_SignSalmon", "GATE_SALMON", 1609.8, -371.0, (-1, -1)); gateway_sign("MtTabor_SignBelmont", "GATE_BELMONT", 1601.75, -666.0, (-1, 0)); kiosk(); scott()


# ------------------------------------------------------------------------------------------------ texture tools (NumPy only)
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


FONTS = {"serif": ["Georgia Bold.ttf", "DejaVuSerif-Bold.ttf", "georgiab.ttf"], "sans": ["Arial Bold.ttf", "DejaVuSans-Bold.ttf", "arialbd.ttf"], "caps": ["Copperplate.ttc", "Georgia Bold.ttf", "DejaVuSerif-Bold.ttf", "georgiab.ttf"],
         "round": ["Trebuchet MS Bold.ttf", "Arial Rounded Bold.ttf", "DejaVuSans-Bold.ttf", "trebucbd.ttf"]}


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


def ramp(t, *cols):
    """Blend through sRGB byte colours with t in 0..1."""
    C = np.array(cols, float) / 255; t = np.clip(t, 0, 1) * (len(C) - 1); i = np.minimum(t.astype(int), len(C) - 2); f = (t - i)[..., None]; return C[i] * (1 - f) + C[i + 1] * f


# ------------------------------------------------------------------------------------------------ masonry sheets
def grey3(a, r=1.0, g=1.0, b=1.0):
    return np.dstack([a * r, a * g, a * b])


def soft(x, lo, hi):
    t = np.clip((x - lo) / (hi - lo), 0, 1); return t * t * (3 - 2 * t)


def tex_cast():
    """Poured concrete in a rusticated block pattern: 12 courses of 340 mm, half bond, bevelled joints, formwork pores, a century of rain and soot."""
    M = 4.08; g = np.random.default_rng(1911); y, x = np.mgrid[0:N, 0:N] + .5; r = np.minimum((y / N * 12).astype(int), 11); xs = (x / N * 6 + (r % 2) * .5) % 6; c = np.minimum(xs.astype(int), 5); px = N / M
    e = np.minimum(np.minimum(xs - c, 1 - xs + c) * N / 6, np.minimum(y / N * 12 - r, 1 - y / N * 12 + r) * N / 12); del xs
    fine, mid, big = noise(N, N, M, M, .25, 30, seed=1), noise(N, N, M, M, 1.1, 1, 12, seed=2), noise(N, N, M, M, 1.4, .24, 2, seed=3); joint, bevel = np.clip(1.6 - e / 3.2, 0, 1), np.clip(e / 13, 0, 1); pits = soft(noise(N, N, M, M, .1, 40, 130, seed=4), .80, .92)
    rain = noise(N, N, M, M * 9, 1.05, .6, 14, seed=5); moss = soft(noise(N, N, M * 2.5, M, 1.2, .5, 9, seed=6), .66, .86) * (1 - .45 * bevel)
    a = .865 + .10 * (g.random((12, 6))[r, c] - .5) + .16 * (big - .5) + .15 * (mid - .5) + .13 * (fine - .5); a *= (1 - .30 * joint) * (1 - .10 * (1 - bevel)) * (1 - .20 * soft(rain, .44, .98)) * (1 - .35 * pits); a = grey3(a, 1.0, .985, .955)
    a = a * (1 - .42 * moss[..., None]) + np.array([.40, .42, .30]) * (.7 + .6 * fine)[..., None] * .42 * moss[..., None]; h = .8 * bevel ** .7 - .25 * joint + .10 * mid + .05 * fine - .25 * pits; return a, h, .90 + .06 * joint - .04 * mid, 5.0


def tex_basalt():
    """Mount Tabor cinder and basalt rubble: dark split stones in mortar, lichen, moss gathering in the joints."""
    M = 3.2; K = 15; R = 22; g = np.random.default_rng(1909); jx, jy, tone, hue = g.uniform(.12, .88, (R, K)), g.uniform(.14, .86, (R, K)), g.random((R, K)), g.random((R, K)); tx, ty = g.uniform(-1, 1, (R, K)), g.uniform(-1, 1, (R, K)); wob = noise(N, N, M, M, 1.1, 2, 30, seed=10) - .5, noise(N, N, M, M, 1.1, 2, 30, seed=11) - .5
    y, x = np.mgrid[0:N, 0:N] + .5; u, v = x / N * K + .42 * wob[0], y / N * R + .42 * wob[1]; del x, y, wob; ci, cj = np.floor(u).astype(int), np.floor(v).astype(int); f1 = np.full((N, N), 9.0); f2 = f1.copy(); who = np.zeros((N, N), int); lx, ly = np.zeros((N, N)), np.zeros((N, N))
    for dj in (-1, 0, 1):                               # two nearest stones, wrapping round the tile
        for di in (-1, 0, 1):
            i, j = ci + di, cj + dj; dx, dy = u - i - jx[j % R, i % K], v - j - jy[j % R, i % K]; d = np.hypot(dx * .96, dy * .90); k = d < f1; f2 = np.where(k, f1, np.minimum(f2, d)); who = np.where(k, (j % R) * K + i % K, who); lx, ly = np.where(k, dx, lx), np.where(k, dy, ly); f1 = np.where(k, d, f1)
    e = f2 - f1; del f2, u, v, ci, cj; fine, rock, big = noise(N, N, M, M, .3, 25, seed=12), noise(N, N, M, M, 1.0, 3, seed=13), noise(N, N, M, M, 1.3, .3, 3, seed=14); joint = 1 - soft(e, .035, .11); t = tone.ravel()[who]; s = hue.ravel()[who]
    a = (.185 + .15 * t + .22 * (rock - .5) + .17 * (fine - .5)) * (1 - .25 * soft(.2 - e, 0, .2)); warm = s > .90; c = grey3(a, 1.0, .985, .97); c[warm] *= np.array([1.18, .98, .86]); mort = grey3(.36 + .2 * (fine - .5), 1, .97, .9); c = c * (1 - joint[..., None]) + mort * joint[..., None]
    lich = soft(noise(N, N, M, M, .7, 5, 50, seed=15), .71, .80) * (1 - joint); c = c * (1 - .55 * lich[..., None]) + np.array([.54, .56, .48]) * .55 * lich[..., None]; moss = np.clip(soft(big, .50, .76) * (.35 + .65 * soft(.28 - e, 0, .25)) * (.6 + .8 * fine), 0, 1)[..., None]
    c = c * (1 - moss) + np.array([.215, .265, .110]) * (.55 + .95 * fine)[..., None] * moss; h = soft(e, .02, .26) * (.55 + .55 * rock + .20 * (tx.ravel()[who] * lx + ty.ravel()[who] * ly) + .15 * t) + .06 * fine; return c, h, .93 - .12 * t * (1 - joint), 8.0


# ------------------------------------------------------------------------------------------------ trim, roof and ground bands
def planks(h, n, gr, gap=2.2):
    y = (np.arange(h) + .5)[:, None] / h * n; f = y % 1; e = np.minimum(f, 1 - f) * h / n; j = np.broadcast_to(np.clip(gap - e, 0, 1), gr.shape); t = np.random.default_rng(n).uniform(.86, 1.06, n)[np.minimum(y.astype(int), n - 1)]; return (.66 + .46 * gr) * t * (1 - .55 * j), .5 * gr - .7 * j


def trim_band(k, h, hm, wm):
    """albedo, height, roughness, metal for one trim band. Tones are near white: vertex colours carry the paint."""
    n = lambda b=1.0, lo=0, hi=1e9, s=0: noise(h, N, hm, wm, b, lo, hi, 100 + 17 * s + len(k) * 7 + ord(k[0])); fine, mid = n(.3, 20, s=1), n(1.2, .4, s=2); one = np.ones((h, N)); gr = lambda s=6: noise(h, N, hm * 12, wm * .55, 1.0, .5, seed=61 + s); G = lambda a: np.dstack([a] * 3)
    if k == "SMOOTH": rain = soft(noise(h, N, hm, wm * 6, 1.1, .5, 9, 9), .42, .98); a = (.90 + .16 * (mid - .5) + .12 * (fine - .5)) * (1 - .19 * rain); return grey3(a, 1, .988, .965), .6 * fine + .35 * mid, .90 * one, 0
    if k == "STUCCO": rough = n(.35, 6, 45, 3); stain = soft(noise(h, N, hm, wm * 5, 1.1, .4, 7, 9), .58, .95); a = (.90 + .10 * mid + .16 * (rough - .5)) * (1 - .14 * stain); return grey3(a, 1, .99, .965), rough + .2 * fine, .94 * one, 0          # roughcast
    if k == "LAP":                                      # ten clapboards, each thickest at its lower edge
        y = (np.arange(h) + .5)[:, None] / h * 10; f = np.broadcast_to(y % 1, (h, N)); sh = soft(.13 - f, 0, .13); a = (.93 + .07 * (gr(1) - .5) + .08 * (mid - .5)) * (1 - .48 * sh); alg = soft(n(1.2, .2, 3, 4), .60, .85)[..., None]; c = G(a); return c * (1 - .18 * alg) + c * np.array([.72, .80, .52]) * .18 * alg, f * 1.2, .60 * one, 0
    if k == "PAINT": a = .93 + .06 * mid + .04 * (fine - .5); return G(a), .5 + .08 * fine, .48 + .12 * mid, 0
    if k == "TIMBER": a = .70 + .5 * gr(2); return grey3(a, 1, .97, .93), gr(2), .74 + .12 * mid, 0
    if k == "CEDAR": a, z = planks(h, 4, gr(3)); return grey3(a * 1.06, 1, .95, .88), z, .76 * one, 0
    if k == "GRANITE": s = n(.0, 20, 200, 3); a = .84 + .30 * (s - .5) - .30 * soft(n(.0, 20, 120, 4), .70, .82) + .08 * (mid - .5); return grey3(a, 1, .99, .985), .4 * fine + .1 * mid, .66 + .1 * mid, 0
    if k == "IRON": rust = soft(n(1.0, 1, 30, 3), .62, .86)[..., None]; c = G(.90 + .16 * (mid - .5) + .10 * (fine - .5)); return c * (1 - rust * .6) + np.array([1.0, .52, .26]) * .6 * rust, .5 * fine + .3 * rust[..., 0], .52 + .3 * rust[..., 0], .55 * one
    if k == "BRONZE": run = noise(h, N, hm, wm * 7, 1.0, .8, 20, 9); p = soft(.55 * run + .45 * mid, .30, .72)[..., None]; c = np.array([.230, .205, .150]) * (.75 + .5 * fine)[..., None] * (1 - p) + np.array([.305, .430, .375]) * (.70 + .55 * fine)[..., None] * p; return c, .4 * fine + .2 * mid, .44 + .34 * p[..., 0], .80 - .55 * p[..., 0]
    if k == "METAL": a = .90 + .12 * mid; return G(a), .5 * one, .34 + .18 * mid, .7
    raise KeyError(k)


def ground_band(k, h, hm, wm):
    n = lambda b=1.0, lo=0, hi=1e9, s=0: noise(h, N, hm, wm, b, lo, hi, 300 + 13 * s + ord(k[0])); fine, mid = n(.25, 30, s=1), n(1.3, .3, s=2); y, x = np.mgrid[0:h, 0:N]; one = np.ones((h, N)); g = np.random.default_rng(h)
    if k == "SHINGLE":                                  # twenty courses, random tabs, moss thickest on the butts
        R = 20; r = np.minimum((y / h * R).astype(int), R - 1); xs = (x / N * 44 + g.random(R)[r]) % 44; c = np.minimum(xs.astype(int), 43); fx, fy = (xs - c) * N / 44, (y / h * R - r) * h / R; t = g.random((R, 44))[r, c]; low = np.clip(1 - (h / R - fy) / 3.5, 0, 1); cut = np.clip(1 - np.minimum(fx, N / 44 - fx) / 1.4, 0, 1)
        a = (.34 + .16 * t + .12 * (mid - .5) + .16 * (fine - .5)) * (1 - .45 * low) * (1 - .35 * cut); c = grey3(a, 1.03, .98, .90); m = np.clip(soft(n(1.15, .25, 9, 4), .40, .68) * (.45 + .75 * fy / (h / R)) * (.6 + .8 * fine), 0, 1)[..., None]; c = c * (1 - m) + np.array([.315, .385, .105]) * (.55 + .95 * n(.5, 10, 80, 5))[..., None] * m; return c, fy / (h / R) * .7 + .2 * t - .4 * cut + .2 * fine + .7 * m[..., 0], .94 * one, 0
    if k == "MEMB": d = soft(n(1.3, .1, 3, 3), .5, .8); lap = np.clip(1 - np.abs(x % 146.3 - 70) / 1.6, 0, 1); a = .60 - .12 * d * (.6 + .6 * fine) - .10 * lap + .05 * (fine - .5); return grey3(a, .985), .3 * fine + .4 * lap, .70 + .2 * d, 0
    if k == "CONC": e = np.minimum(x % 204.8, 204.8 - x % 204.8); e = np.minimum(e, np.minimum(y % (h / 2), h / 2 - y % (h / 2))); j = np.clip(2.2 - e, 0, 1); stain = soft(n(1.2, .2, 6, 3), .58, .85); a = (.64 + .14 * (mid - .5) + .18 * (fine - .5)) * (1 - .42 * j) * (1 - .22 * stain); return grey3(a, 1, .985, .94), .4 * fine + .3 * mid - .8 * j, .92 * one, 0
    if k == "TREAD": nose = soft(y / h, .84, .90); a = (.60 + .16 * (mid - .5) + .18 * (fine - .5)) * (1 - .18 * nose); return grey3(a, 1, .985, .94), .5 * fine, .92 * one, 0
    if k == "FLAG":                                     # cut basalt paving, random rectangles
        idx = np.zeros((h, N), int); e = np.full((h, N), 99.0); i = y0 = 0
        for hh in (96, 128, 80, 80):
            x0 = 0; off = int(g.integers(0, N))
            while x0 < N: w = int(g.integers(90, 210)); w = N - x0 if N - x0 - w < 90 else w; c = np.arange(x0 + off, x0 + off + w) % N; idx[y0:y0 + hh, c] = i; a, b = np.arange(w) + .5, (np.arange(hh) + .5)[:, None]; e[y0:y0 + hh, c] = np.minimum(np.minimum(a, w - a), np.minimum(b, hh - b)); i += 1; x0 += w
            y0 += hh
        j = np.clip(3.2 - e - 3 * (fine - .5), 0, 1); a = (.33 + .13 * g.random(i)[idx] + .16 * (mid - .5) + .18 * (fine - .5)); c = grey3(a, 1, .99, .97) * (1 - j)[..., None] + np.array([.25, .29, .13]) * j[..., None]; return c, np.clip(e / 6, 0, 1) * .6 + .3 * fine, .88 * one, 0
    b = noise(h, N, hm, wm, .55, 5, 60, 72); a = np.clip(.40 + 1.4 * (b - .5) + .3 * (fine - .5), .05, 1); return np.dstack([a * .62, a * .86, a * .36]), b, .9 * one, 0       # LEAF


def sheet(mat, fn, ks):
    al, nr, om = np.zeros((N, N, 3), np.float32), np.zeros((N, N, 3), np.float32), np.ones((N, N, 3), np.float32); bands, rows = SHEETS[mat]
    for k, (h, hm, wm, _) in bands.items(): r = slice(*rows[k]); t = fn(k, h, hm, wm); al[r] = np.clip(t[0], .004, 1); nr[r] = normal_from(t[1], ks.get(k, 1.6)); om[r, :, 0] = np.clip(.72 + .5 * blur(t[1], 2), .6, 1); om[r, :, 1] = np.clip(t[2], .05, 1); om[r, :, 2] = t[3]
    return al, nr, om


# ------------------------------------------------------------------------------------------------ alpha-tested ironwork and ivy
def strokes(h, segs, w0=0, w1=N):
    """Coverage and roundness of capsules (x0, y0, x1, y1, r) in a strip h rows high; x wraps."""
    m, z = np.zeros((h, N)), np.zeros((h, N))
    for x0, y0, x1, y1, r in segs:
        a, b, c, d = math.floor(min(x0, x1) - r - 2), max(0, math.floor(min(y0, y1) - r - 2)), math.ceil(max(x0, x1) + r + 2), min(h, math.ceil(max(y0, y1) + r + 2))
        if d <= b: continue
        yy, xx = np.mgrid[b:d, a:c] + .5; L2 = max((x1 - x0) ** 2 + (y1 - y0) ** 2, 1e-9); t = np.clip(((xx - x0) * (x1 - x0) + (yy - y0) * (y1 - y0)) / L2, 0, 1); q = np.hypot(xx - x0 - t * (x1 - x0), yy - y0 - t * (y1 - y0)); k = np.ix_(range(b, d), np.arange(a, c) % N); m[k] = np.maximum(m[k], np.clip(r - q + .5, 0, 1)); z[k] = np.maximum(z[k], np.sqrt(np.clip(1 - (q / r) ** 2, 0, 1)))
    return m, z


def tex_fence():
    al, nr, om, op = np.zeros((N, N, 3)), np.zeros((N, N, 3)), np.ones((N, N, 3)), np.zeros((N, N)); rows = SHEETS[FENCE][1]; h = 640; P = N / 24; seg = []
    for i in range(24):                                 # spear-topped pickets, long and short in turn, 140 mm apart
        x = (i + .5) * P; top = 70 if i % 2 == 0 else 200; seg += [(x, top + 26, x, h, 6.2), (x - 9, top + 52, x + 9, top + 52, 5)]; seg += [(x, top - 30 + 7 * j, x, top - 29 + 7 * j, 2.0 + 1.7 * j) for j in range(6)] + [(x, top + 12 + 7 * j, x, top + 13 + 7 * j, 9.5 - 1.6 * j) for j in range(4)]
    for y in (168, 560): seg += [(0, y + d, N, y + d, 6) for d in (-5, 5)]
    a1 = strokes(h, seg); h2 = 320; seg = [(x, 0, x, h2, 2.6) for x in np.arange(4, N, 8)] + [(0, y, N, y, 3.0) for y in np.arange(13, h2, 26.7)]; a2 = strokes(h2, seg); seg = []
    for i in range(8):                                  # openwork faces of the four-sided posts: saltires, rings and rosettes
        x0, x1 = i * N / 8, (i + 1) * N / 8; c = (x0 + x1) / 2; seg += [(x0 + 12, 0, x0 + 12, h2, 13), (x1 - 12, 0, x1 - 12, h2, 13), (x0, 9, x1, 9, 9), (x0, h2 - 9, x1, h2 - 9, 9), (x0, 160, x1, 160, 7)]
        for y0, y1 in ((9, 160), (160, 311)): m = (y0 + y1) / 2; seg += [(x0 + 12, y0, x1 - 12, y1, 7), (x0 + 12, y1, x1 - 12, y0, 7), (c, m, c, m + .1, 19)] + [(c + 46 * math.cos(t), m + 46 * math.sin(t), c + 46 * math.cos(t + .4), m + 46 * math.sin(t + .4), 5.5) for t in np.arange(0, 6.28, .3927)]
    a3 = strokes(h2, seg)
    for k, (m, z), s in (("PICKET", a1, 1), ("GRATE", a2, 2), ("LATTICE", a3, 3)): r = slice(*rows[k]); f = noise(*m.shape, 1, 3, .5, 8, seed=s); rust = soft(noise(*m.shape, 1, 3, 1, 2, 30, seed=s + 5), .66, .88)[..., None]; al[r] = grey3(.84 + .25 * (f - .5)) * (1 - .5 * rust) + np.array([.95, .5, .25]) * .5 * rust; nr[r] = normal_from(z, 2.5); om[r, :, 1] = .55 + .25 * rust[..., 0]; om[r, :, 2] = .5; op[r] = m
    g = np.random.default_rng(77); h = 768; A, D, M, Z = np.zeros((h, N, 3)), np.zeros((h, N)), np.zeros((h, N)), np.zeros((h, N)); hang = 330 + 300 * (noise(8, N, .05, 5.33, 1.1, .2, 3, seed=8)[0] - .2) + 60 * (noise(8, N, .05, 5.33, .4, 3, 20, seed=9)[0] - .5)
    for i in range(5200):                               # ivy: lobed leaves, darker behind, hanging to an uneven hem
        x = g.uniform(0, N); y = g.uniform(0, 1) ** 1.15 * hang[int(x)] * 1.25 + 6
        if y > h - 30: continue
        s = g.uniform(11, 22) * (1 - .25 * y / h); t = g.uniform(0, 6.28); d = .30 + .70 * i / 5200; c = np.array([(.13, .24, .07), (.17, .30, .09), (.23, .36, .12), (.27, .33, .10)][int(g.integers(4))]) * d * g.uniform(.8, 1.25); a, b = math.floor(x - s - 1), max(0, math.floor(y - s - 1)); e = min(h, math.ceil(y + s + 2)); yy, xx = np.mgrid[b:e, a:math.ceil(x + s + 2)] + .5
        q = np.hypot(xx - x, yy - y) / s; w = np.arctan2(yy - y, xx - x) - t; m = np.clip((.62 + .30 * np.cos(2.5 * w) ** 2 - q) * s + .5, 0, 1); k = np.ix_(range(b, e), np.arange(a, a + xx.shape[1]) % N); vein = np.clip(1 - np.abs(np.sin(2.5 * w)) * q * 9, 0, 1); A[k] = A[k] * (1 - m[..., None]) + c * (1 + .5 * vein + .3 * (1 - q))[..., None] * m[..., None]; M[k] = np.maximum(M[k], m); Z[k] = Z[k] * (1 - m) + (d + .3 * (1 - q)) * m
    r = slice(*rows["IVY"]); al[r] = np.where(M[..., None] > .02, A, np.array([.12, .2, .07])); nr[r] = normal_from(Z, 3.0); om[r, :, 1] = .62; om[r, :, 2] = 0; op[r] = M; return np.dstack([np.clip(al, .004, 1), op]), nr, om


# ------------------------------------------------------------------------------------------------ rooms behind the windows
def room(s, wall, floor, ceil, line=.80):
    s.rect(0, 0, s.w, s.ht, wall, .42); s.rect(0, s.ht * line, s.w, s.ht * (1 - line) + 1, floor, .26); s.rect(0, 0, s.w, s.ht * .11, ceil, .5); s.rect(0, s.ht * line - 8, s.w, 8, tuple(int(c * .7) for c in wall), .3)


def lamplight(s, lamps, warm=(1.05, .88, .62), amb=.42):
    """Pendant lamps: pools of light over everything painted so far, then the bulbs."""
    yy, xx = np.mgrid[0:s.ht, 0:s.w] + .5; L = sum(np.exp(-((xx - x) / (.24 * s.w)) ** 2 - ((yy - y - 60) / (.48 * s.ht)) ** 2) for x, y in lamps); s.M[:] = np.clip(s.M * (amb + 1.25 * L)[..., None] * np.array(warm), 0, 1); s.A[:] = np.clip(s.A * (.62 + .5 * np.minimum(L, 1))[..., None], 0, 1)
    for x, y in lamps: s.rect(x - 2, 0, 4, y - 14, (40, 38, 36), .1); s.paint(fill((s.ht, s.w), [[(x - 11, y - 18), (x + 11, y - 18), (x + 38, y + 6), (x - 38, y + 6)]]), (62, 84, 70), .25); s.ball(x, y + 10, 17, 13, (255, 232, 180), 1.0, .2, .95)


def handwheel(s, x, y, r, col):
    """Valve stand seen from the front: pedestal, rising stem, spoked wheel."""
    b = s.ht * .84; s.paint(fill((s.ht, s.w), [[(x - r * .28, y), (x + r * .28, y), (x + r * .50, b), (x - r * .50, b)]]), (74, 86, 80), .4); s.rect(x - r * .7, b - 8, r * 1.4, 14, (58, 66, 62), .35); s.rect(x - 4, y - r * 1.9, 8, r * 2, (168, 164, 150), .5); s.paint(np.clip(s.disc(x, y, r) - s.disc(x, y, r * .80), 0, 1), col, .5); [s.line(x - r * .9 * math.cos(t), y - r * .9 * math.sin(t), x + r * .9 * math.cos(t), y + r * .9 * math.sin(t), 7, col, .5) for t in (.3, 1.35, 2.4)]; s.ball(x, y, r * .2, r * .2, (210, 196, 150), .5)


def pipe(s, x0, x1, y, r, col):
    for i in range(int(2 * r)): t = i / r - 1; k = .45 + .6 * math.sqrt(max(0, 1 - t * t)) - .22 * t; s.rect(x0, y - r + i, x1 - x0, 1, tuple(min(255, int(c * k)) for c in col), .4)
    for x in np.arange(x0 + 90, x1, 230): s.rect(x, y - r - 9, 22, 2 * r + 18, tuple(int(c * .8) for c in col), .4); s.rect(x + 10, y - r - 9, 2, 2 * r + 18, (30, 34, 32), .2)


def tex_interior():
    s = Sheet(IREG); s.r[:] = .55; g = np.random.default_rng(5)
    for k, lamps, wheels in (("VALVES0", ((250, 150), (770, 150)), ((180, 350, 92), (470, 370, 74), (830, 345, 92))), ("VALVES1", ((170, 140), (520, 150), (860, 140)), ((300, 360, 84), (690, 350, 92)))):
        s.use(k); room(s, (176, 168, 148), (92, 88, 80), (120, 116, 106)); [s.rect(0, y, s.w, 2, (142, 134, 118), .34) for y in range(110, 540, 52)]; [s.rect(x, 74, 12, 470, (150, 142, 126), .36) for x in (8, 342, 680, 1004)]; pipe(s, 0, s.w, 590, 42, (92, 132, 120)); pipe(s, 0, s.w, 232, 15, (150, 92, 62)); [pipe(s, x, x + 30, 590, 62, (78, 112, 102)) for x in (388, 742)]
        for x, y, r in wheels: handwheel(s, x, y, r, (156, 50, 36) if x % 20 else (190, 146, 52))
        s.rect(540 if k == "VALVES0" else 60, 260, 96, 130, (222, 216, 196), .5); s.rect(548 if k == "VALVES0" else 68, 270, 80, 60, (120, 150, 170), .5); s.paint(s.disc(620, 300, 30) if k == "VALVES0" else s.disc(930, 300, 34), (236, 232, 216), .6); s.grain(.18, 3); lamplight(s, lamps)
    s.use("VISITOR"); room(s, (226, 212, 176), (128, 90, 58), (240, 234, 218)); s.rect(40, 130, 330, 250, (44, 92, 66), .4); s.rect(52, 142, 306, 226, (206, 216, 180), .55); s.paint(fill((s.ht, s.w), [[(80, 350), (190, 190), (250, 260), (290, 220), (344, 350)]]), (84, 124, 74), .5)
    for r in range(4):
        s.rect(430, 170 + 88 * r, 260, 8, (130, 88, 54), .35)
        for i in range(8): s.rect(438 + 31 * i, 112 + 88 * r, 26, 58, [(206, 92, 60), (70, 118, 150), (232, 196, 96), (110, 150, 90), (238, 232, 214), (150, 90, 130)][int(g.integers(6))], .5)
    s.rect(740, 400, 260, 30, (150, 104, 62), .4); s.rect(752, 430, 236, 130, (118, 80, 50), .3); s.rect(790, 330, 84, 70, (40, 44, 48), .2); s.ball(930, 384, 26, 18, (88, 128, 74), .4); lamplight(s, ((230, 110), (560, 100), (870, 130)), amb=.6)
    s.use("OFFICE"); room(s, (214, 206, 182), (110, 98, 84), (238, 234, 222)); [(s.rect(x, 400, 300, 24, (160, 118, 76), .4), s.rect(x + 12, 424, 14, 130, (90, 80, 70), .3), s.rect(x + 270, 424, 14, 130, (90, 80, 70), .3), s.rect(x + 100, 310, 110, 80, (34, 38, 44), .2), s.rect(x + 107, 317, 96, 62, (140, 180, 200), .7)) for x in (70, 640)]; s.rect(420, 180, 170, 370, (126, 134, 128), .35); [s.rect(430, 192 + 90 * i, 150, 80, (146, 154, 148), .35) for i in range(4)]; s.rect(90, 120, 240, 150, (196, 164, 116), .4); [s.rect(100 + 56 * i, 130 + 66 * j, 46, 54, c, .5) for i, j, c in ((0, 0, (244, 240, 226)), (1, 0, (226, 190, 90)), (2, 0, (244, 240, 226)), (3, 0, (120, 160, 190)), (0, 1, (200, 90, 70)), (1, 1, (244, 240, 226)), (3, 1, (150, 180, 110)))]; lamplight(s, ((220, 90), (790, 90)), amb=.55)
    s.use("REST"); room(s, (222, 220, 190), (120, 122, 116), (236, 234, 222)); [s.rect(0, y, s.w, 2, (186, 184, 158), .36) for y in range(300, 548, 34)]; [s.rect(x, 300, 2, 248, (186, 184, 158), .36) for x in range(0, 1024, 68)]; [s.rect(x, 130, 130, 120, (168, 184, 188), .5) for x in (160, 420)]; [s.ball(x + 65, 380, 78, 26, (244, 244, 240), .5) for x in (160, 420)]; s.rect(700, 130, 250, 420, (96, 116, 102), .35); s.rect(820, 130, 6, 420, (60, 74, 64), .3); lamplight(s, ((290, 90), (820, 90)), amb=.6)
    s.use("HALL"); room(s, (186, 176, 154), (96, 92, 84), (126, 122, 112)); s.rect(620, 210, 170, 340, (84, 92, 84), .3); s.rect(634, 224, 142, 320, (110, 122, 112), .36); pipe(s, 0, s.w, 170, 13, (150, 92, 62)); handwheel(s, 240, 360, 80, (156, 50, 36)); s.grain(.15, 9); lamplight(s, ((300, 150), (720, 150)), amb=.55)
    return np.clip(s.a * .55, .004, 1), normal_from(s.h, 1.2), np.dstack([np.ones((N, N)), s.r, np.zeros((N, N))]), np.clip(s.e, 0, 1)


# ------------------------------------------------------------------------------------------------ signs, map, inscriptions, doors
PAINT_G, PAINT_C, GOLD = (28, 74, 50), (244, 234, 202), (214, 172, 84)


def carve(s, m, depth=.55):
    """Cut lettering into pale stone: dark upper lip, lit lower lip."""
    s.A[:] = np.clip(s.A * (1 - .36 * m)[..., None] - .18 * np.clip(m - np.roll(m, 2, 0), 0, 1)[..., None] + .12 * np.clip(np.roll(m, -2, 0) - m, 0, 1)[..., None], 0, 1); s.H[:] -= depth * m


def peak(s, x, y, w, h, body, snow=None):
    """Silhouette of the cinder cone with a few firs."""
    P = lambda q: fill((s.ht, s.w), [[(x + u * w, y + v * h) for u, v in q]]); s.paint(P([(0, 1), (.16, .66), (.34, .30), (.44, .16), (.56, .18), (.70, .40), (.86, .70), (1, 1)]), body, .1, .8)
    for u, v, k in ((.14, .80, .20), (.24, .62, .24), (.78, .66, .25), (.88, .84, .20), (.36, .42, .20), (.66, .44, .20)): [s.paint(P([(u - k * (.16 + .07 * i), v - k * .95 + k * (.42 + .28 * i)), (u, v - k * .95 + k * .24 * i), (u + k * (.16 + .07 * i), v - k * .95 + k * (.42 + .28 * i))]), snow or tuple(int(c * .55) for c in body), .1, .9) for i in range(3)]


def map_lines():
    """Park outline, reservoirs and OSM paths inside it, in world metres."""
    r = math.radians(PARK["meta"]["origin_lat"]); kl = 111132.92 - 559.82 * math.cos(2 * r) + 1.175 * math.cos(4 * r); ko = 111412.84 * math.cos(r) - 93.5 * math.cos(3 * r); o = PARK["meta"]; els = json.loads((ROOT / "data/osm_fma9.json").read_text())["elements"]; nd = {e["id"]: ((e["lon"] - o["origin_lon"]) * ko, -(e["lat"] - o["origin_lat"]) * kl) for e in els if e["type"] == "node"}; out = []
    for e in els:
        k = e.get("tags", {}).get("highway") if e["type"] == "way" else None
        if k:
            P = [nd[i] for i in e.get("nodes", []) if i in nd]
            if len(P) > 1 and any(1440 < x < 2710 and -672 < z < 598 for x, z in P): out.append((k, P))
    return out


def draw_map(s):
    W = s.w; k = W / 1270; q = lambda p: ((p[0] - 1440) * k, (p[1] + 672) * k); s.rect(0, 0, W, s.ht, (226, 220, 196), .10); s.grain(.10, 4); park = [q(p) for p in PARK["park_outline"]]; m = fill((s.ht, s.w), [park]); s.paint(m, (150, 186, 118), .12)
    yy, xx = np.mgrid[0:s.ht, 0:s.w]; gx, gz = 1440 + xx / k, yy / k - 672; H = np.zeros((s.ht, s.w)); ok = (gx < X_MAX + 8) & (gz < -_rt["ymin"] - 15) & (gz > -_rt["ymax"] + 15); fx = (gx - _rt["xmin"]) / (_rt["xmax"] - _rt["xmin"]) * (_rt["nx"] - 1); fy = (-gz - _rt["ymin"]) / (_rt["ymax"] - _rt["ymin"]) * (_rt["ny"] - 1); ix, iy = np.clip(fx.astype(int), 0, _rt["nx"] - 2), np.clip(fy.astype(int), 0, _rt["ny"] - 2); a, b = np.clip(fx - ix, 0, 1), np.clip(fy - iy, 0, 1)
    H[:] = (_D[iy, ix] * (1 - a) + _D[iy, ix + 1] * a) * (1 - b) + (_D[iy + 1, ix] * (1 - a) + _D[iy + 1, ix + 1] * a) * b; gy, gxx = np.gradient(blur(H, 2)); c = np.clip(1.1 - np.abs((H / 6) % 1 - .5) * 6 / np.maximum(np.hypot(gy, gxx), .05) * .0 - np.minimum(H / 6 % 1, 1 - H / 6 % 1) * 6 / np.maximum(np.hypot(gy, gxx), .05), 0, 1) * ok * m; s.paint(c * .45, (106, 140, 82), .1)      # 6 m contours of the DEM
    for kind, P in map_lines():
        minor = kind in ("footway", "path", "steps", "cycleway", "track")
        for u, v in zip(P, P[1:]): u, v = q(u), q(v); s.line(*u, *v, 2.0 if minor else 5.0, (150, 82, 44) if minor else (250, 248, 240), .12)
    for r in PARK["reservoirs"]: o = [q(p) for p in r["outline"]]; s.paint(fill((s.ht, s.w), [o]), (78, 140, 186), .15); c = np.mean(o, 0); s.paint(s.text("sans", str(r["number"]), c[0] - 10, c[1] - 11, 20, 22), (255, 255, 255), .2)
    for u, v in zip(park, park[1:] + park[:1]): s.line(*u, *v, 3.5, (36, 84, 52), .1)
    for t, x, z, w in (("SUMMIT", 2312, -186, 90), ("AMPHITHEATER", 1860, -560, 132), ("VISITOR CENTER", 2062, -625, 140)): a = q((x, z)); s.rect(a[0] - 4, a[1] - 3, w + 8, 20, (244, 240, 222), .14); s.paint(s.text("sans", t, a[0], a[1], w, 14), (60, 44, 34), .1)
    a = q((2050.8, -581.3)); s.paint(s.disc(*a, 9), (255, 255, 255), .2); s.paint(s.disc(*a, 6.5), (206, 44, 36), .25); s.rect(440, 694, 300, 92, PAINT_G, .12); s.paint(s.text("serif", "MT. TABOR PARK", 454, 704, 272, 34), PAINT_C, .3); s.paint(s.text("sans", "TRAIL MAP  \u00b7  YOU ARE HERE", 454, 752, 236, 18), GOLD, .3); s.paint(s.disc(712, 761, 8), (206, 44, 36), .3)
    x, y = W - 60, s.ht - 74; s.paint(fill((s.ht, s.w), [[(x, y - 44), (x + 15, y + 12), (x, y), (x - 15, y + 12)]]), (60, 44, 34)); s.paint(s.text("sans", "N", x - 11, y + 18, 22, 24), (60, 44, 34)); s.rect(40, s.ht - 42, 300 * k, 7, (60, 44, 34)); s.paint(s.text("sans", "300 METERS", 40, s.ht - 30, 110, 14), (60, 44, 34)); [s.rect(*b, (70, 50, 38)) for b in ((0, 0, W, 6), (0, s.ht - 6, W, 6), (0, 0, 6, s.ht), (W - 6, 0, 6, s.ht))]


def boards(s, n, col, seed, along=True):
    g = noise(s.ht, s.w, 6, .5 * s.w / s.ht, 1, .4, seed=seed) if along else noise(s.ht, s.w, .5, 6 * s.w / s.ht, 1, .4, seed=seed); s.A[:] = np.array(col, float) / 255 * (.72 + .56 * g)[..., None]; s.H[:] = .5 + .25 * g
    for i in range(1, n): a = i / n; s.rect(0, a * s.ht - 1, s.w, 3, tuple(int(c * .45) for c in col), 0, .1) if along else s.rect(a * s.w - 1, 0, 3, s.ht, tuple(int(c * .45) for c in col), 0, .1)


def tex_signage():
    s = Sheet(SREG); s.r[:] = .62; mt = np.zeros((N, N))
    for k, street in (("GATE_SALMON", "SE 60TH AVENUE & SALMON STREET"), ("GATE_BELMONT", "SE 60TH AVENUE & BELMONT STREET")):
        s.use(k); boards(s, 5, PAINT_G, 21); W, H = s.w, s.ht; fr = s.rrect(14, 14, W - 28, H - 28, 34) - s.rrect(24, 24, W - 48, H - 48, 26); s.paint(np.clip(fr, 0, 1), GOLD, .10, .9); s.paint(s.rrect(44, 60, 238, 320, 22), (214, 220, 190), .08, .3); peak(s, 54, 110, 218, 250, (74, 116, 72)); s.paint(s.disc(218, 116, 22), GOLD, .1, .8); [s.paint(s.rrect(64 + 66 * i, 338, 58, 18, 8), (92, 150, 188), .1, .5) for i in range(3)]
        for f, t, x, y, w, h, c in (("serif", "MT. TABOR PARK", 312, 74, 670, 124, PAINT_C), ("sans", "PORTLAND PARKS & RECREATION", 330, 232, 634, 42, GOLD), ("sans", "EST. 1909  \u00b7  OPEN 5 AM TO 10 PM", 380, 302, 530, 32, PAINT_C), ("serif", street, 70, 418, 884, 44, PAINT_C)): m = s.text(f, t, x, y, w, h, .02); s.paint(m, c, .12, .15); s.A[:] *= (1 - .35 * np.clip(np.roll(m, 3, 0) - m, 0, 1))[..., None]
        s.rect(60, 396, W - 120, 4, GOLD, .1)
    draw_map(s.use("MAP"))
    s.use("SCOTT", (200, 198, 194)); s.grain(.10, 8); [carve(s, s.text("serif", t, x, y, 512 - 2 * x, h, .05), .5) for t, x, y, h in (("HARVEY W. SCOTT", 36, 66, 50), ("1838 \u2014 1910", 140, 142, 32), ("PIONEER", 176, 316, 30), ("EDITOR", 184, 362, 30), ("PUBLISHER", 160, 408, 30), ("MOLDER OF OPINION", 84, 454, 30), ("IN OREGON", 156, 500, 30), ("AND THE NATION", 110, 546, 30))]
    s.use("VC", PAINT_G, .12); s.rect(14, 14, 256, 420, (236, 230, 204), .16); s.rect(30, 30, 224, 216, (196, 212, 186), .14); peak(s, 34, 50, 216, 190, (54, 96, 62)); [s.paint(s.text("serif", t, 34, y, 216, h), PAINT_G, .05) for t, y, h in (("MT. TABOR", 268, 46), ("PARK", 336, 72))]; [s.paint(s.text("serif", t, 296, 48 + 128 * i, 380, 88), (246, 242, 226), .5) for i, t in enumerate(("PARK", "VISITOR", "CENTER"))]; [s.rect(*b, (236, 230, 204), .16) for b in ((0, 0, 704, 7), (0, 441, 704, 7), (0, 0, 7, 448), (697, 0, 7, 448))]
    for k, no in (("TABLET5", "5"), ("TABLET6", "6")):
        x, y, w, h = SREG[k]; s.use(k, (92, 66, 36)); s.grain(.35, 12); mt[y:y + h, x:x + w] = .75; s.R[:] = .42; s.paint(np.clip(s.rrect(8, 8, 336, 240, 10) - s.rrect(16, 16, 320, 224, 6), 0, 1), (196, 152, 84), 0, .9); [s.paint(s.text("serif", t, a, b, 352 - 2 * a, c, .04), (214, 172, 100), .03, 1.0) for t, a, b, c in (("WATER BUREAU", 34, 34, 36), ("CITY OF PORTLAND", 60, 84, 22), (f"RESERVOIR No. {no}", 44, 122, 34), ("1911", 108, 176, 48))]
    s.use("KIOSK"); boards(s, 2, PAINT_G, 30); s.paint(s.text("serif", "MT. TABOR PARK", 30, 26, 452, 74, .02), PAINT_C, .12, .2); s.paint(s.text("sans", "TRAIL MAP & INFORMATION", 64, 122, 384, 34, .02), GOLD, .12, .2)
    s.use("WALLMAP", (238, 232, 212), .12); g = np.random.default_rng(3)
    for i in range(7):
        for j in range(4): x, y = 20 + 46 * i, 26 + 54 * j; s.paint(fill((s.ht, s.w), [[(x + g.uniform(-7, 7), y + g.uniform(-7, 7)), (x + 46 + g.uniform(-7, 7), y + g.uniform(-7, 7)), (x + 46 + g.uniform(-7, 7), y + 54 + g.uniform(-7, 7)), (x + g.uniform(-7, 7), y + 54 + g.uniform(-7, 7))]]), [(232, 178, 150), (240, 222, 140), (170, 204, 156), (160, 196, 220), (216, 172, 200)][int(g.integers(5))], .12)
    [s.line(20 + 30 * i, 20 + g.uniform(0, 40), 60 + 30 * i, 240, 2, (120, 130, 160)) for i in range(9)]; [s.rect(*b, (250, 249, 244), .15) for b in ((366, 20, 66, 88), (366, 120, 66, 52), (366, 184, 66, 84))]; [s.rect(374, y, 48, 3, (110, 110, 108)) for y in (34, 44, 54, 64, 74, 132, 142, 152, 198, 210, 222, 234)]; s.rect(0, 0, 448, 8, (120, 84, 52)); s.rect(0, 280, 448, 8, (120, 84, 52))
    s.use("OPEN", (246, 246, 240), .2); s.rect(6, 6, 244, 84, PAINT_G, .1); s.rect(11, 11, 234, 74, (246, 246, 240), .2); s.paint(s.text("serif", "OPEN", 40, 20, 176, 56), PAINT_G, .05); s.use("HOURS", (250, 249, 244), .12); [s.paint(s.text("sans", t, 24, y, 208, h), c) for t, y, h, c in (("MT. TABOR PARK", 20, 22, PAINT_G), ("OFFICE HOURS", 58, 20, (60, 56, 50)), ("FRIENDS OF MT. TABOR", 96, 16, (60, 56, 50)), ("TRAIL MAPS INSIDE", 130, 18, (150, 60, 40)))]
    # doors
    s.use("GARAGE", (226, 212, 172)); s.grain(.10, 14)
    for r in range(4):
        s.rect(0, 128 * r, 640, 5, (120, 104, 76), 0, .1)
        for c in range(4): x, y = 14 + 156 * c, 128 * r + 18; s.rect(x, y, 144, 94, (186, 172, 136), 0, .3); s.rect(x + 5, y + 5, 134, 84, (232, 219, 181) if r != 1 else (34, 40, 42), 0 if r != 1 else .05, .6); (s.rect(x + 12, y + 12, 52, 66, (70, 78, 76), .05) if r == 1 else None)
    s.rect(300, 452, 40, 10, (60, 58, 54), 0, .9)
    s.use("STEELDOOR", (116, 128, 118)); s.grain(.20, 15); [(s.rect(x, 10, 158, 540, (132, 144, 133), 0, .6), s.rect(x + 20, 34, 118, 210, (108, 119, 110), 0, .35), s.rect(x + 20, 280, 118, 236, (108, 119, 110), 0, .35)) for x in (12, 182)]; s.rect(174, 0, 4, 560, (44, 50, 46), 0, .0); [s.rect(x, 270, 8, 34, (196, 190, 170), 0, .95) for x in (156, 188)]; [s.rect(x, y, 10, 30, (70, 76, 72)) for x in (6, 336) for y in (60, 270, 480)]; yy = np.mgrid[0:560, 0:352][0]; rs = soft(noise(560, 352, 1, .6, 1.1, 1, 20, seed=16), .58, .8) * soft(yy / 560, .55, 1); s.paint(rs * .6, (122, 74, 44))
    s.use("PLANK"); boards(s, 7, (116, 78, 50), 17, False); [s.rect(0, y, 352, 46, (98, 64, 40), 0, .8) for y in (64, 440)]; s.line(20, 440, 332, 110, 40, (98, 64, 40)); [(s.rect(8, y, 270, 16, (34, 34, 36), 0, .95), s.paint(s.disc(282, y + 8, 18), (34, 34, 36), 0, .95)) for y in (79, 455)]; s.paint(np.clip(s.disc(316, 290, 20) - s.disc(316, 290, 12), 0, 1), (34, 34, 36), 0, .95); s.rect(310, 262, 12, 18, (34, 34, 36), 0, .9)
    s.use("VCDOOR", (74, 54, 46)); s.rect(26, 22, 300, 356, (226, 206, 158), .55); s.rect(26, 270, 300, 108, (120, 86, 58), .3); s.rect(40, 110, 110, 170, (70, 118, 92), .4); [s.rect(54 + 32 * i, 122 + 50 * j, 26, 40, c, .5) for i, j, c in ((0, 0, (232, 196, 96)), (1, 0, (206, 92, 60)), (2, 0, (238, 232, 214)), (0, 1, (70, 118, 150)), (1, 1, (238, 232, 214)), (2, 1, (232, 196, 96)))]; s.rect(190, 220, 130, 60, (150, 104, 62), .4); s.ball(256, 74, 30, 14, (255, 240, 200), 1.0, .2, .9); s.rect(172, 22, 10, 356, (74, 54, 46)); [s.rect(x, 130, 60, 76, (248, 247, 240), .2) for x in (232,)]; s.rect(160, 200, 8, 40, (196, 190, 170)); s.R[:] = .25
    for k, skirt in (("MEN", 0), ("WOMEN", 1)): s.use(k, (24, 74, 156), .10); s.paint(s.disc(64, 26, 11), (250, 250, 250), .2); s.paint(fill((128, 128), [[(48, 42), (80, 42), (92, 92), (74, 92), (74, 116), (54, 116), (54, 92), (36, 92)] if skirt else [(44, 42), (84, 42), (84, 78), (76, 78), (76, 116), (66, 116), (66, 84), (62, 84), (62, 116), (52, 116), (52, 78), (44, 78)]]), (250, 250, 250), .2)
    for n, i in SWATCH.items(): c = {"globe": (255, 244, 220), "warm": (255, 214, 146), "blue": (28, 92, 214), "black": (14, 13, 12)}[n]; k = (slice(SW_Y, SW_Y + 64), slice(i * 64, i * 64 + 64)); s.a[k] = np.array(c) / 255; s.e[k] = np.array(c) / 255 * (1.0 if i < 2 else 0.0); s.h[k] = .5; s.r[k] = .35
    return np.clip(s.a, .004, 1), normal_from(s.h, 2.5), np.dstack([np.ones((N, N)), s.r, mt]), np.clip(s.e, 0, 1)


def textures():
    """Yields material, (albedo, normal, ORM[, emission]) one sheet at a time, each 2048 x 2048, to stay small in memory."""
    for m, f in (("MT_CastConcrete", tex_cast), ("MT_Basalt", tex_basalt)): a, h, r, k = f(); yield m, (np.clip(a, .004, 1), normal_from(h, k), np.dstack([np.clip(.56 + .60 * blur(h, 3), .5, 1), np.clip(r, .05, 1), np.zeros((N, N))]))
    yield "MT_Trim", sheet("MT_Trim", trim_band, {"PAINT": .4, "METAL": .4, "STUCCO": 2.2, "LAP": 3.0, "GRANITE": .7, "IRON": .8, "CEDAR": 2.2}); yield "MT_RoofGround", sheet("MT_RoofGround", ground_band, {"SHINGLE": 2.8, "LEAF": 4.0, "FLAG": 3.0}); yield FENCE, tex_fence(); yield "MT_WindowInterior", tex_interior(); yield "MT_Signage", tex_signage()


# ------------------------------------------------------------------------------------------------ Blender: materials, objects, export
GLASS = {"MT_GlassClear": ((.045, .056, .060), .28, .06)}
CUTOFF = .5


def load_img(tmp, name, a, data):
    """Write the PNG to disk, load it, reload it from disk, then pack: generated buffers can embed black in 5.3."""
    p = tmp / f"{name}.png"; write_png(p, a); im = bpy.data.images.load(str(p)); im.name = name; im.colorspace_settings.name = "Non-Color" if data else "sRGB"; im.reload(); im.pack(); return im


def make_materials(tmp):
    mats = {n: bpy.data.materials.new(n) for n in MATS}
    for name, (c, a, r) in GLASS.items():
        m = mats[name]; m.use_nodes = True; bs = m.node_tree.nodes["Principled BSDF"]; bs.inputs["Base Color"].default_value = (*c, 1); bs.inputs["Alpha"].default_value = a; bs.inputs["Roughness"].default_value = r
        if hasattr(m, "surface_render_method"): m.surface_render_method = "BLENDED"
    for name, t in textures():
        m = mats[name]; m.use_nodes = True; nt = m.node_tree; bs = nt.nodes["Principled BSDF"]; L = nt.links.new

        def node(im): q = nt.nodes.new("ShaderNodeTexImage"); q.image = im; return q
        vc = nt.nodes.new("ShaderNodeVertexColor"); vc.layer_name = "Color"; mx = nt.nodes.new("ShaderNodeMix"); mx.data_type = "RGBA"; mx.blend_type = "MULTIPLY"; mx.inputs[0].default_value = 1.0
        al = node(load_img(tmp, name + "_albedo", t[0], False)); L(al.outputs["Color"], mx.inputs[6]); L(vc.outputs["Color"], mx.inputs[7]); L(mx.outputs[2], bs.inputs["Base Color"])
        if name == FENCE: L(al.outputs["Alpha"], bs.inputs["Alpha"])
        nm = nt.nodes.new("ShaderNodeNormalMap"); L(node(load_img(tmp, name + "_normal", t[1], True)).outputs["Color"], nm.inputs["Color"]); L(nm.outputs["Normal"], bs.inputs["Normal"])
        sp = nt.nodes.new("ShaderNodeSeparateColor"); L(node(load_img(tmp, name + "_orm", t[2], True)).outputs["Color"], sp.inputs[0]); L(sp.outputs[1], bs.inputs["Roughness"]); L(sp.outputs[2], bs.inputs["Metallic"])
        if len(t) > 3: L(node(load_img(tmp, name + "_emission", t[3], False)).outputs["Color"], bs.inputs["Emission Color"]); bs.inputs["Emission Strength"].default_value = {"MT_Signage": 1.5}.get(name, .9)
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
        k = m["name"]; m.pop("alphaCutoff", None); m["alphaMode"] = "BLEND" if k in GLASS else "MASK" if k == FENCE else "OPAQUE"; m["doubleSided"] = k in GLASS or k == FENCE; t = m["pbrMetallicRoughness"].get("metallicRoughnessTexture")
        if k == FENCE: m["alphaCutoff"] = CUTOFF
        if t: m["occlusionTexture"] = {"index": t["index"]}
    s = json.dumps(j, separators=(",", ":")).encode(); s += b" " * (-len(s) % 4); path.write_bytes(struct.pack("<4sII", b"glTF", 2, 20 + len(s) + len(rest)) + struct.pack("<I4s", len(s), b"JSON") + s + rest)


# ------------------------------------------------------------------------------------------------ integration values for portland_v16_hero_landmarks.gd
# x, z, width, depth of the generic shells this kit replaces. B14, B15 and the houses around the park keep theirs.
SHELL_CUTS = [(1934.6, -120.3, 13.3, 17.3), (1639.8, -80.5, 12.0, 12.2), (1811.9, -84.5, 16.6, 15.2), (2036.2, -593.6, 13.2, 14.0), (2070.3, -576.1, 12.4, 9.5)]
OLD_OBBS = [(1941.2, -111.8), (1645.8, -74.4), (1820.2, -76.9), (2042.8, -586.5), (2076.5, -571.7)]
REPLACED = ["1S2E05-100-B18", "1S2E05-100-B17", "1S2E05-100-B16", "1S2E05-100-B21", "1S2E05-100-B20"]
OBJECTS = ("MtTabor_Gatehouse5", "MtTabor_OutletGatehouse6", "MtTabor_InletGatehouse6", "MtTabor_VisitorCenter", "MtTabor_ComfortStation", "MtTabor_Amphitheater") + (("MtTabor_SignSalmon", "MtTabor_SignBelmont", "MtTabor_TrailKiosk", "MtTabor_HarveyScott") if BRIEF_ADDITIONS else ())
# object -> the lidar or catalogue height its highest masonry or roof has to meet: (level, tolerance, what)
TOPS = {"MtTabor_Gatehouse5": (TOP5, .02, "merlons against lidar")}


# ------------------------------------------------------------------------------------------------ checks: everything that can be proved without Blender
def inside(poly, x, z):
    c = False
    for (x0, z0), (x1, z1) in zip(poly, list(poly[1:]) + [poly[0]]):
        if (z0 > z) != (z1 > z) and x < x0 + (z - z0) * (x1 - x0) / (z1 - z0): c = not c
    return c


def edge_distance(poly, x, z):
    P = np.array(poly, float); Q = np.roll(P, -1, 0); d = Q - P; t = np.clip(((x - P[:, 0]) * d[:, 0] + (z - P[:, 1]) * d[:, 1]) / np.maximum((d ** 2).sum(1), 1e-12), 0, 1); return float(np.hypot(P[:, 0] + t * d[:, 0] - x, P[:, 1] + t * d[:, 1] - z).min())


def reach(poly, x, z):
    return 0.0 if inside(poly, x, z) else edge_distance(poly, x, z)


def check_geometry():
    """Budget, degenerate and repeated triangles, texture coordinates, extents. Returns the triangle count."""
    tris, stats, mats, seen = 0, {}, {}, set(); bounds = {}
    for (o, m), b in BUCKETS.items():
        v = np.array(b.v); uv = np.array(b.uv); assert np.isfinite(v).all() and np.isfinite(uv).all(), (o, m); assert len(b.v) == len(b.uv) == len(b.c) and len(b.f) == len(b.s), (o, m); assert np.isfinite(np.array(b.c)).all() and np.array(b.c).min() >= 0, (o, m)
        for f in b.f:
            for t in ([f] if len(f) == 3 else [(f[0], f[1], f[2]), (f[0], f[2], f[3])]):
                a = np.linalg.norm(np.cross(v[t[1]] - v[t[0]], v[t[2]] - v[t[0]])) / 2; assert a > 1e-6, f"{o} {m}: degenerate triangle of {a:.1e} m2 at {v[t[0]].round(2)}"
                k = frozenset(tuple(np.round(v[i], 4)) for i in t); assert len(k) == 3 and k not in seen, f"{o} {m}: repeated triangle at {v[t[0]].round(2)}"; seen.add(k); tris += 1; stats[o] = stats.get(o, 0) + 1; mats[m] = mats.get(m, 0) + 1
        if m not in ("MT_CastConcrete", "MT_Basalt", "MT_GlassClear"): assert uv[:, 1].min() >= 0 and uv[:, 1].max() <= 1, (o, m, "v leaves the sheet")
        lo, hi = bounds.get(o, (np.full(3, 1e9), np.full(3, -1e9))); bounds[o] = np.minimum(lo, v.min(0)), np.maximum(hi, v.max(0))
    print("bounds of each sub-structure (x, y, z in world metres)")
    for o in OBJECTS: lo, hi = bounds[o]; print(f"  {o:<26} {stats[o]:>5} tris  X {lo[0]:8.2f} .. {hi[0]:8.2f}  Y {lo[1]:7.2f} .. {hi[1]:7.2f}  Z {lo[2]:8.2f} .. {hi[2]:8.2f}"); assert hi[0] <= X_MAX, f"{o} leaves the rendered terrain"
    for o, (y, tol, what) in TOPS.items(): assert abs(bounds[o][1][1] - y) < tol, f"{o}: {what}: {bounds[o][1][1]:.2f} instead of {y:.2f}"
    print("triangles by material", mats); print(f"TOTAL {tris} triangles (budget {MIN_TRIS} .. {MAX_TRIS}), 0 degenerate, 0 repeated"); assert set(stats) == set(OBJECTS) and set(mats) == set(MATS), (set(stats), set(mats)); assert MIN_TRIS <= tris <= MAX_TRIS, f"{tris} triangles"; return tris


def check_site():
    """Burial, water, pavement and neighbours, footprint by footprint."""
    lining = {n: Sheet3(np.array(RES[n]["lining"]["verts"], float)[:, :3][np.array(RES[n]["lining"]["tris"]).reshape(-1, 3)]) for n in (5, 6)}; water = {n: np.array(RES[n]["mesh"]["verts"], float)[:, :2][np.array(RES[n]["mesh"]["tris"]).reshape(-1, 3)] for n in (5, 6)}
    flat = {n: Sheet3(np.dstack([w[..., 0], np.full(w.shape[:2], RES[n]["level"]), w[..., 1]])) for n, w in water.items()}; rings = {n: RES[n]["outline"] for n in (5, 6)}; roads = {k: Sheet3(glb_triangles(ASSETS / "roads_v7_seamless.glb", lambda n: True, f)) for k, f in (("asphalt", lambda m: "Asphalt" in m), ("a park path", lambda m: "Asphalt" not in m))}; roads["a city sidewalk"] = Sheet3(glb_triangles(ASSETS / "pbot_sidewalks_v4.glb", lambda n: True, lambda m: True)); assert all(len(s.T) for s in roads.values()), "a pavement layer is empty"
    worst, shore = {}, {}
    for o, label, poly, y in FOOT:
        pts = samples(poly, .25); low = min([span(*p)[0] for p in pts] + [h for p in pts for n in (5, 6) for h in [lining[n].at(*p)] if h is not None]); d = low - y; assert d >= BURY, f"{o} {label}: only {d:.2f} m in the ground"; worst[o] = min(worst.get(o, (9e9, "")), (d, label))
        vs = np.array([v for (q, m), b in BUCKETS.items() if q == o for v in b.v if v[1] <= y + .02]); miss = [p for p in poly if np.hypot(vs[:, 0] - p[0], vs[:, 2] - p[1]).min() > .06 and not any(q is not poly and q2 == o and reach(q, *p) < .06 for q2, _, q, _ in FOOT)]; assert not miss, f"{o} {label}: no masonry reaches the foundation at {np.round(miss[0], 2)}"
        for p in pts:
            assert p[0] <= X_MAX, (o, label)
            for n in (5, 6):
                if inside(rings[n], *p):
                    shown = flat[n].at(*p) is not None and (lining[n].at(*p) or -1e9) < RES[n]["level"]; shore[o] = max(shore.get(o, 0), edge_distance(rings[n], *p)); assert not shown, f"{o} {label} stands in the water of Reservoir {n} at {np.round(p, 2)}"
            for k, s in roads.items(): assert s.at(*p) is None, f"{o} {label} covers {k} at {np.round(p, 2)}"
    print("burial: shallowest foundation of each sub-structure below the lower of DEM, drawn terrain and basin lining"); [print(f"  {o:<26} {d:.2f} m  ({l})") for o, (d, l) in worst.items()]; print(f"water: 0 of {len(FOOT)} footprints in a water surface; furthest inside a reservoir ring", {o: round(v, 2) for o, v in shore.items()}); print("pavement: 0 footprints on asphalt or walk paths of roads_v7_seamless.glb, or on pbot_sidewalks_v4.glb")
    inst = json.loads((ROOT / "godot_sim/data/sim_v4_instances.json").read_text()); near = {}
    for k, gap in (("trail_lamps", .6), ("trail_signs", .6), ("benches", 1.1), ("picnic_tables", 1.3), ("shelters", 3.2), ("outcrops", .8), ("rhododendrons", .6), ("ferns", .2)): near[k] = min(reach(f[2], r[0], r[2]) for r in PARK[k] for f in FOOT); assert near[k] >= gap, f"{k}: {near[k]:.2f} m"
    for k, gap in (("conifers", 1.0), ("broadleaves", .9), ("hydrants_3d", 1.0), ("streetlights", .5), ("power_poles", .5), ("bushes", .3)): near[k] = min(reach(f[2], r[0], r[2]) for r in inst[k] if 1560 < r[0] < 2130 and -720 < r[2] < 160 for f in FOOT) if any(1560 < r[0] < 2130 and -720 < r[2] < 160 for r in inst[k]) else 99.0; assert near[k] >= gap, f"{k}: {near[k]:.2f} m"
    for r in PARK["balustrades"]:                       # 3.0 by 0.62 m panels of tabor_balustrade_lamp.glb
        c, s = math.cos(r[3]), math.sin(r[3])
        for a in np.linspace(-1.5, 1.5, 13): q = [(r[0] + a * c + b * s, r[2] - a * s + b * c) for b in (-.31, 0, .31)]; near["balustrades"] = min([near.get("balustrades", 9e9)] + [reach(f[2], *p) for p in q for f in FOOT])
    assert near["balustrades"] > .02, near["balustrades"]
    for n, x, z, gap in (("West Overlook", 1938, -562, 9), ("Derby arch", 2038.38, -537.5, 6)): near[n] = min(reach(f[2], x, z) for f in FOOT); assert near[n] > gap, n
    print("nearest existing prop (m)", {k: round(v, 2) for k, v in near.items()})


def walk(x, z):
    return span(x, z)[1]


ROUTES = {"Gatehouse 5: drive to the door": lambda: [G5.xz(-9.0, 0), (G5.xz(-3.95, 0))], "Outlet 6: promenade to the door": lambda: [(1637.9, -73.17), (1642.85, -73.2)], "Inlet 6: landing to the door": lambda: [(1833.1, -72.3), (1832.7, -76.2), (1828.3, -76.2)],
          "Visitor Center: yard to the door": lambda: [VC.xz(9.0, 10.5), VC.xz(7.45, 9.6), VC.xz(7.42, 7.60)], "Comfort station: paving to the men's door": lambda: [CS.xz(3.0, 8.4), CS.xz(1.3, 7.30)], "Amphitheater: down the stone stairway": lambda: [(2009.3, -558.9), (2002.9, -563.16)]}


def check_markers():
    """Every collider is a right-handed, unsheared box of real size, and visitors can walk each route without a wall or a step over 0.36 m."""
    kinds = {k: sum(m[0].startswith(k) for m in MARK) for k in ("BOX_", "FLOOR_", "PROP_", "POLE_")}; assert sum(kinds.values()) == len(MARK) and min(kinds.values()) >= 5, kinds
    for n, p, R, s in MARK: assert np.allclose(R.T @ R, np.eye(3), atol=1e-6) and np.linalg.det(R) > .999 and min(s) > .01 and p[0] + .5 * s[0] * abs(R[0, 0]) + .5 * s[2] * abs(R[0, 2]) <= X_MAX, n
    for name, pts in ROUTES.items():
        P = pts(); y = None; top = 0.0
        for (x0, z0), (x1, z1) in zip(P, P[1:]):
            k = max(1, round(math.hypot(x1 - x0, z1 - z0) / .1))
            for i in range(k + 1):
                x, z = x0 + (x1 - x0) * i / k, z0 + (z1 - z0) * i / k; best = walk(x, z) if y is None or walk(x, z) < y + .36 else -1e9; opts = []
                for n, p, R, s in MARK:
                    if n.startswith("FLOOR"):
                        up = R[:, 1]; c = np.array(p) + up * s[1] / 2
                        if up[1] > .3: t = c[1] - ((x - c[0]) * up[0] + (z - c[2]) * up[2]) / up[1]; l = np.abs(R.T @ (V(x, t, z) - np.array(p))) - np.array(s) / 2; opts += [t] if max(l) < 1e-6 else []
                best = max([best] + [t for t in opts if t < (y if y is not None else min(opts)) + .36]); assert y is None or abs(best - y) < .36, f"{name}: step of {best - y:+.2f} m at ({x:.1f}, {z:.1f})"; y = best; top = max(top, y)
                for n, p, R, s in MARK:
                    if n.startswith("FLOOR"): continue
                    q = V(p[0], p[1] + s[1] / 2, p[2]) if n.startswith("POLE") else V(*p)
                    for h in (.5, 1.0, 1.65): l = np.abs(R.T @ (V(x, y + h, z) - q)) - np.array(s) / 2; assert not (l[0] < .22 and l[1] < 0 and l[2] < .22) or (i == k and (x1, z1) == P[-1]), f"{name}: {n} blocks the way at ({x:.1f}, {z:.1f})"
        print(f"  route ok: {name}")
    print("markers", len(MARK), kinds, "under", ROOT_NAME)


def check_cuts():
    """Each shell cut swallows exactly the building it replaces and no corner of any other, and nothing new stands in a neighbour."""
    o = PARK["meta"]; r = math.radians(o["origin_lat"]); kl = 111132.92 - 559.82 * math.cos(2 * r) + 1.175 * math.cos(4 * r); ko = 111412.84 * math.cos(r) - 93.5 * math.cos(3 * r); hit = {}
    for f in json.loads((ROOT / "data/buildings.geojson").read_text())["features"]:
        g = f["geometry"]; c = g["coordinates"][0]; c = c[0] if g["type"] == "MultiPolygon" else c; P = [((q[0] - o["origin_lon"]) * ko, -(q[1] - o["origin_lat"]) * kl) for q in c]
        if not 1560 < P[0][0] < 2130 or not -720 < P[0][1] < 160: continue
        if f["properties"]["BLDG_ID"] not in REPLACED: assert not any(inside(P, *p) for _, _, poly, _ in FOOT if reach(P, *poly[0]) < 30 for p in samples(poly)), f"a footprint enters {f['properties']['BLDG_ID']}"
        for i, (x, z, w, d) in enumerate(SHELL_CUTS):
            k = [x <= a <= x + w and z <= b <= z + d for a, b in P]
            if any(k): hit.setdefault(i, []).append((f["properties"]["BLDG_ID"], all(k)))
    assert [hit.get(i) for i in range(len(SHELL_CUTS))] == [[(b, True)] for b in REPLACED], hit; print("shell_cuts", [f"Rect2({', '.join(map(str, c))})" for c in SHELL_CUTS]); print("old_obbs", [f"Vector2({a}, {b})" for a, b in OLD_OBBS]); print("replaces", REPLACED)


def check_all():
    n = check_geometry(); check_site(); check_markers(); check_cuts(); return n


def verify_glb(path):
    data = path.read_bytes(); n = struct.unpack_from("<I", data, 12)[0]; g = json.loads(data[20:20 + n]); blob = data[28 + n:]; tris, lo, hi = 0, np.full(3, 1e9), np.full(3, -1e9); names = {q["name"]: q for q in g["nodes"]}
    for q in (*OBJECTS, ROOT_NAME): assert q in names, f"missing node {q}"
    kids = [g["nodes"][i]["name"] for i in names[ROOT_NAME]["children"]]; assert len(kids) == len(MARK) and all(sum(k.startswith(p) for k in kids) for p in ("BOX_", "FLOOR_", "PROP_", "POLE_"))
    for m in g["meshes"]:
        for p in m["primitives"]: a = g["accessors"][p["attributes"]["POSITION"]]; tris += g["accessors"][p["indices"]]["count"] // 3; lo, hi = np.minimum(lo, a["min"]), np.maximum(hi, a["max"]); mat = g["materials"][p["material"]]["name"]; assert "TEXCOORD_0" in p["attributes"] and ("COLOR_0" in p["attributes"] or mat in GLASS), mat
    assert hi[0] <= X_MAX and MIN_TRIS <= tris <= MAX_TRIS, (tris, hi); mats = {m["name"]: m for m in g["materials"]}; assert set(mats) == set(MATS), sorted(mats); assert mats[FENCE]["alphaMode"] == "MASK"
    for k, v in GLASS.items(): assert mats[k]["alphaMode"] == "BLEND" and abs(mats[k]["pbrMetallicRoughness"]["baseColorFactor"][3] - v[1]) < .01, k
    for k, m in mats.items():
        if k not in GLASS: assert "baseColorTexture" in m["pbrMetallicRoughness"] and "metallicRoughnessTexture" in m["pbrMetallicRoughness"] and "normalTexture" in m and "occlusionTexture" in m, f"{k} lost a map"
    for k in ("MT_WindowInterior", "MT_Signage"): assert "emissiveTexture" in mats[k], k
    fence = g["textures"][mats[FENCE]["pbrMetallicRoughness"]["baseColorTexture"]["index"]]["source"]; assert len(g["images"]) == 23, len(g["images"]); tmp = Path(tempfile.mkdtemp(prefix="mt_tabor_verify_"))
    try:
        for i, im in enumerate(g["images"]):
            bv = g["bufferViews"][im["bufferView"]]; raw = blob[bv.get("byteOffset", 0):bv.get("byteOffset", 0) + bv["byteLength"]]; assert raw[:8] == b"\x89PNG\r\n\x1a\n", im.get("name"); p = tmp / f"{i}.png"; p.write_bytes(raw); q = bpy.data.images.load(str(p)); q.colorspace_settings.name = "Non-Color"; a = np.empty(len(q.pixels), np.float32); q.pixels.foreach_get(a); a = a.reshape(-1, q.channels)
            if i == fence: assert a.shape[1] == 4 and a[:, 3].min() < .1 and a[:, 3].max() > .9, "the ironwork lost its alpha"
            a = a[:, :3]; print(f"  PNG {im.get('name', i):<32} {q.size[0]}x{q.size[1]}  max {a.max() * 255:.0f}  mean {a.mean() * 255:.0f}  {len(raw) / 1e6:.2f} MB"); assert tuple(q.size) == (N, N) and a.max() > .5 and a.std() > .005, f"{im.get('name')} is black, flat or the wrong size"; bpy.data.images.remove(q)
    finally: shutil.rmtree(tmp, ignore_errors=True)
    print(f"RESULT {path.name}: {tris} tris, {len(mats)} materials, {len(g['images'])} PNGs, {len(kids)} markers, {len(data) / 1e6:.1f} MB, bounds {lo.round(2)} .. {hi.round(2)}")


# ------------------------------------------------------------------------------------------------ inspection sheet
VIEWS = [("gatehouse5", (1920.0, 129.5, -118.0), (1941.0, 130.0, -111.5), 30, 1.0), ("outlet_gatehouse6", (1628.0, 98.0, -62.0), (1647.0, 98.0, -73.0), 30, 1.0), ("inlet_gatehouse6", (1843.0, 99.0, -66.0), (1821.0, 98.5, -76.0), 30, 1.0), ("visitor_center", (2050.0, 154.2, -571.0), (2043.5, 153.6, -584.0), 31, 1.0),      # name, eye, target, lens, daylight
         ("comfort_station", (2079.0, 153.5, -557.0), (2077.0, 153.2, -569.0), 30, 1.0), ("amphitheater", (1997.0, 152.0, -566.0), (2003.0, 147.8, -590.0), 28, 1.0), ("gateway_salmon", (1604.5, 98.8, -376.5), (1609.8, 98.2, -371.0), 38, 1.0), ("harvey_scott", (1949.5, 163.6, -543.5), (1951.5, 164.2, -552.5), 36, 1.0), ("dusk_gatehouse5", (1921.0, 128.6, -106.0), (1940.5, 130.2, -111.5), 30, .08)]


def render_sheet(prefix):
    """Re-import the exported file into an empty scene and render what the game will get: <prefix>_<view>.png and <prefix>_sheet.png."""
    bpy.ops.wm.read_factory_settings(use_empty=True); bpy.ops.import_scene.gltf(filepath=str(OUT)); prefix.parent.mkdir(parents=True, exist_ok=True); sc = bpy.context.scene; B = lambda p: Vector((p[0], -p[2], p[1]))
    road = glb_triangles(ASSETS / "roads_v7_seamless.glb", lambda n: True, lambda m: "Asphalt" in m)
    for name, Q, c in (("Lawn", DRAWN.T, (.07, .12, .035, 1)), ("Street", road, (.065, .065, .07, 1))):
        me = bpy.data.meshes.new(name); me.from_pydata([B(p) for q in Q for p in q], [], [(3 * i, 3 * i + 1, 3 * i + 2) for i in range(len(Q))]); m = bpy.data.materials.new(name); m.use_nodes = True; bs = m.node_tree.nodes["Principled BSDF"]; bs.inputs["Base Color"].default_value = c; bs.inputs["Roughness"].default_value = .9; me.materials.append(m); sc.collection.objects.link(bpy.data.objects.new(name, me))
    w = bpy.data.worlds.new("Sky"); w.use_nodes = True; bg = w.node_tree.nodes["Background"]; sc.world = w; sun = bpy.data.lights.new("Sun", "SUN"); sun.color = (1, .94, .85); sun.angle = math.radians(2); so = bpy.data.objects.new("Sun", sun); sc.collection.objects.link(so)
    cam = bpy.data.objects.new("Cam", bpy.data.cameras.new("Cam")); cam.data.clip_end = 900; sc.collection.objects.link(cam); sc.camera = cam; sc.render.engine = "CYCLES"; sc.cycles.samples = 48; sc.cycles.use_denoising = True; sc.cycles.transparent_max_bounces = 16
    sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = 960, 640, 100; sc.render.image_settings.file_format = "PNG"; sc.view_settings.view_transform = "AgX"; tiles = []
    for name, at, to, lens, day in VIEWS:
        cam.location = B(at); cam.rotation_euler = (B(to) - B(at)).to_track_quat("-Z", "Y").to_euler(); cam.data.lens = lens; v = V(*to) - V(*at); d = unit(V(v[0], 0, v[2])); s = V(-d[2], 0, d[0]); so.rotation_euler = B(d * .62 + s * .45 - UP * .70).to_track_quat("-Z", "Y").to_euler()
        sun.energy = 3.4 if day > .5 else 0.0; bg.inputs[0].default_value = (.42, .55, .78, 1) if day > .5 else (.16, .20, .42, 1); bg.inputs[1].default_value = .9 if day > .5 else .30; p = Path(f"{prefix}_{name}.png"); sc.render.filepath = str(p); bpy.ops.render.render(write_still=True)
        im = bpy.data.images.load(str(p)); a = np.empty(len(im.pixels), np.float32); im.pixels.foreach_get(a); tiles.append(a.reshape(im.size[1], im.size[0], im.channels)[::-1, :, :3].copy()); bpy.data.images.remove(im)
    write_png(Path(f"{prefix}_sheet.png"), np.vstack([np.hstack(tiles[i:i + 3]) for i in range(0, 9, 3)])); print(f"inspection sheet: {prefix}_sheet.png (2880x1920)")


def main():
    if "--dry-run" in ARGS:
        build(); n = check_all(); keep = arg("--textures"); maps = 0
        if keep: keep.mkdir(parents=True, exist_ok=True)
        for name, t in textures():
            for k, a in zip(("albedo", "normal", "orm", "emission"), t):
                assert a.shape == (N, N, 4 if name == FENCE and k == "albedo" else 3) and np.isfinite(a).all() and a[..., :3].max() > .5 and a[..., :3].std() > .005, (name, k, a.shape, a.max()); print(f"  {name}_{k:<9} {a.shape[1]}x{a.shape[0]}x{a.shape[2]}  max {a.max():.2f}  mean {a.mean():.2f}"); maps += 1
                if keep: write_png(keep / f"{name}_{k}.png", a)
        assert maps == 23, maps; print(f"DRY RUN OK: {n} triangles, {len(MARK)} markers, {maps} maps; nothing exported"); return
    if bpy is None: sys.exit("run this inside Blender, or pass --dry-run")
    bpy.ops.wm.read_factory_settings(use_empty=True); build(); check_all(); tmp = Path(tempfile.mkdtemp(prefix="mt_tabor_tex_"))
    try:
        to_objects(make_materials(tmp)); OUT.parent.mkdir(parents=True, exist_ok=True)
        bpy.ops.export_scene.gltf(filepath=str(OUT), export_format="GLB", export_yup=True, export_apply=False, export_image_format="AUTO", export_tangents=True, export_vertex_color="ACTIVE", export_all_vertex_colors=False, export_animations=False, export_cameras=False, export_lights=False)
        patch_glb(OUT); verify_glb(OUT)
    finally: shutil.rmtree(tmp, ignore_errors=True)
    if RENDER: render_sheet(RENDER)


if __name__ == "__main__":
    main()
