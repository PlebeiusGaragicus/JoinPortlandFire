#!/usr/bin/env python3
"""
V16  GLENCOE ELEMENTARY SCHOOL HERO  (825 SE 51st Ave at SE Belmont St, 1S2E06BA-1800-B1: A. E. Doyle, 1923)
-------------------------------------------------------------------------------------------------------------
Blender --background --python scripts/build_v16_hero_glencoe_school.py [-- --render /tmp/v16_hero_glencoe_sheet] [--out x.glb]
python3 scripts/build_v16_hero_glencoe_school.py --dry-run [--textures DIR]     geometry, budget, bounds, texture checks; no Blender

Sources (looked at, not invented):
  data/buildings.geojson            surveyed 34-corner footprint, projected with the repo's LocalProjection
  godot_sim/data/sim_runtime.json   the DEM every wall, walk and prop stands on (USGS 3DEP point queries agree within 1 m)
  PortlandMaps Summer 2024 ortho    E-shaped tile roof with a flat core, every hip and valley, skylights and vents, flat-roofed
                                    annexes between the arms, kitchen with its tiled saddle, 1964 gym, red bike shelter with
                                    bicycles, red kiosk, flagpole, monument sign, hoops, concrete seating steps, dumpsters
  DOGAMI RVS Mult_sch78A, Sep 2006  entrance photograph: gabled pavilion, red corbel table, GLENCOE letters, recessed arch, doors,
                                    red panels and medallion, fan light, ribbon windows, green belt course, red handrails
  Wikimedia Commons, 2012           Belmont front: clay barrel tile, green cornice, white three-light sashes on brick sills, gym with
                                    pilasters and deep green fascia, flagpole, concrete sign with the 1924 / 2004 mosaic
  Oregon Historic Site Form (2009)  two storeys of stuccoed reinforced concrete, Mediterranean Revival, hip roof of ceramic tile,
                                    auditorium and gymnasiums between the arms, terra cotta at the entrance, 1964 addition

Where the brief and the evidence disagree, the evidence wins. The brief expected a brick school rebuilt about 1970; that year is
only the YEAR_BUILT attribute in buildings.geojson. The 1914 school burned in 1923 and Doyle's stucco and tile building is what
stands. The building itself reads GLENCOE; GLENCOE ELEMENTARY SCHOOL is on the concrete monument on the Belmont lawn.

Interpretation, because no photograph shows it: window counts on the north, west and court walls, the rear doors, the classrooms,
and every height behind the street fronts (scaled from ortho shadows). Asked for in the brief, not visible in any source and kept
behind BRIEF_ADDITIONS: the open covered play bay in the low west strip of the gym (the strip is real, its open side is not proven).

Geometry is authored in Godot world metres (x east, y up, z south) and exported 1:1, so the GLB mounts at Vector3.ZERO.
Collider volumes travel as empties under GlencoeSchool_Markers (BOX_, FLOOR_, PROP_, POLE_; scale = size, POLE_ origin = foot).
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
    if _py and "GLENCOE_REEXEC" not in os.environ:
        os.execve(str(_py[-1]), [str(_py[-1]), *sys.argv], {**os.environ, "GLENCOE_REEXEC": "1"})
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
OUT = arg("--out", ROOT / "godot_sim" / "assets_v4" / "v16_hero_glencoe_school.glb").resolve()
RENDER = arg("--render")
BLDG_ID = "1S2E06BA-1800-B1"
MIN_TRIS, MAX_TRIS = 13000, 17500
BRIEF_ADDITIONS = True
N = 2048                                                # every texture is N x N
RNG = random.Random(825)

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
    """WGS84 -> Station 9 world metres, same constants as geo_utils.LocalProjection."""
    lat0, lon0 = 45.510639853548, -122.62234398286
    _r = math.radians(lat0)
    k_lat = 111132.92 - 559.82 * math.cos(2 * _r) + 1.175 * math.cos(4 * _r)
    k_lon = 111412.84 * math.cos(_r) - 93.5 * math.cos(3 * _r)

    @classmethod
    def world(cls, lon, lat):
        return (lon - cls.lon0) * cls.k_lon, -(lat - cls.lat0) * cls.k_lat


_feature = next(f for f in json.loads((ROOT / "data/buildings.geojson").read_text())["features"] if f["properties"]["BLDG_ID"] == BLDG_ID)
RING = [LocalProjection.world(*c[:2]) for c in _feature["geometry"]["coordinates"][0][:-1]]
LIDAR_MAX = (_feature["properties"]["SURF_ELEV"] + _feature["properties"]["MAX_HEIGHT"]) * .3048

WALK = .26                                              # pbot_sidewalks_v4 lies this far above the DEM
walk = lambda x, z: dem(x, z) + WALK
DEM_MIN = min(dem(a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t) for a, b in zip(RING, RING[1:] + RING[:1]) for t in np.linspace(0, 1, 21))
Y_SKIRT = DEM_MIN - 1.20

# Two-storey block, squared up from the survey (every corner is checked against RING), and the one-storey parts round it
XE, XW, XC, XB = 915.11, 883.50, 887.20, 903.40         # east front, west ends of the wings, west end of the centre wing, court walls
XWE = 913.04                                            # east ends of the wings, set back from the front
Z_S, Z_SN, Z_CS, Z_CN, Z_NS, Z_N = -681.82, -701.08, -717.45, -740.92, -757.76, -776.71
Z_SE, Z_NE = -689.42, -769.56                           # corners of the long front
XP, ZP0, ZP1 = 916.08, -725.28, -733.70; ZPC = (ZP0 + ZP1) / 2      # entrance pavilion
ANNEX_N, ANNEX_S = (878.51, 897.65, -753.66, -740.92), (878.41, 897.65, -717.45, -704.96)
KITCHEN, PANTRY = (873.05, 887.20, -734.27, -724.47), (876.84, 887.20, -724.47, -717.45)
GYM, PLAY, LINK = (864.10, 880.08, -698.20, -672.70), (858.86, 864.10, -698.20, -679.68), (880.08, 883.50, -696.83, -689.32)

F1 = round(dem(XP, ZPC) + .32, 2)                       # ground floor, level with the entrance walk
SILL1, HEAD1, SILL2, HEAD2 = F1 + 1.72, F1 + 4.02, F1 + 6.05, F1 + 8.35
BELT = F1 + 8.60
OH, PITCH, RUN, RUN_C = .35, .50, 4.50, 7.20            # eave overhang, roof slope, plan depth of the tile: wings and centre wing
YE = F1 + 9.65                                          # tile edge at the eaves
YT = YE + RUN * PITCH                                   # top of the tile, where the flat core begins
YEC = YT - RUN_C * PITCH                                # the centre wing's tile comes down lower
Y_DECK = YT - .32
H_ANNEX, H_KITCH, H_GYM, H_PLAY, H_LINK = F1 + 5.60, F1 + 4.05, F1 + 8.70, F1 + 3.75, F1 + 4.30


def srgb(r, g, b, k=1.0):
    f = lambda c: ((c / 255.0) / 12.92 if c <= 10.31 else ((c / 255.0 + 0.055) / 1.055) ** 2.4) * k
    return (f(r), f(g), f(b), 1.0)


WHITE = (1.0, 1.0, 1.0, 1.0)
CREAM, CREAM_D, SASH = srgb(232, 214, 176), srgb(214, 197, 163), srgb(240, 240, 234)
GREEN, GREEN_D, CRIMSON, RAILRED = srgb(74, 118, 104), srgb(38, 66, 60), srgb(168, 30, 56), srgb(196, 54, 44)
TERRA, BRONZE, BLACK, GALV = srgb(226, 216, 196), srgb(50, 46, 42), srgb(34, 35, 38), srgb(184, 188, 190)
SAGE, CONCRETE, REDROOF = srgb(208, 210, 190), srgb(214, 208, 196), srgb(206, 62, 50)
LEAF, LEAF_R, LEAF_Y, CAMELLIA = srgb(104, 140, 70), srgb(164, 138, 88), srgb(160, 170, 88), srgb(206, 44, 74)
DAFFODIL, TULIP, TIRE = srgb(250, 210, 40), srgb(226, 60, 40), srgb(28, 28, 30)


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
FULL = {"STUCCO": ("GL_Stucco", 5.0, 5.0), "TILE": ("GL_ClayTile", 4.8, 6.0)}       # whole sheet: metres wide, metres tall
TILE_W = .30                                            # one barrel tile; the sheet holds 16 x 16
# Bands run the full width and repeat along u. name: (pixel rows, metres tall, metres wide, repeats upwards)
TBANDS = {"PAINT": (160, .50, 6.4, False), "METAL": (160, .50, 6.4, False), "BRICKSILL": (192, .24, 2.56, False), "CONC": (512, 2.0, 8.0, True),
          "TERRACOTTA": (512, 1.5, 6.0, True), "STEEL": (128, .40, 6.4, False), "RIB": (256, 1.0, 8.0, True), "LOUVER": (128, .60, 9.6, False)}
GBANDS = {"MEMBRANE": (640, 4.0, 12.8, True), "ASPHALT": (512, 3.0, 12.0, True), "SLAB": (448, 3.0, 13.7, True), "LEAF": (448, 1.4, 6.4, True)}
IBANDS = {"FLOOR": (192, 2.4, 25.6, True), "CEIL": (192, 2.4, 25.6, True), "PLASTER": (128, 1.2, 19.2, False)}


def _rows(bands, total):
    y, out = 0, {}
    for k, b in bands.items():
        out[k] = (y, y + b[0]); y += b[0]
    assert y == total, y
    return out


SHEETS = {"GL_Trim": (TBANDS, _rows(TBANDS, N)), "GL_RoofGround": (GBANDS, _rows(GBANDS, N)), "GL_Interior": (IBANDS, _rows(IBANDS, 512))}
BAND_OF = {k: m for m, (b, _) in SHEETS.items() for k in b}
# Picture regions in pixels (x, y, w, h), y down. Interior pictures start below the interior bands.
IREG = {**{f"CLASS{i}": (1024 * (i % 2), 512 + 384 * (i // 2), 1024, 384) for i in range(6)}, "LOBBY": (0, 1664, 768, 384), "GYMWALL": (768, 1664, 768, 384), "BLIND": (1536, 1664, 256, 384)}
SREG = {"MOSAIC": (0, 0, 2048, 320), "HEADER": (0, 320, 2048, 168), "DOOR": (0, 488, 320, 720), "STEELDOOR": (320, 488, 320, 720), "CLOCK": (640, 488, 256, 256),
        "FLAG": (896, 488, 512, 270), "PLAQUE": (1408, 488, 320, 192), "NUMBER": (1728, 488, 320, 192), "BACKBOARD": (640, 758, 384, 256), "COURT": (0, 1208, 1400, 720),
        "PLAYWALL": (1024, 758, 1024, 384), "HOPSCOTCH": (1400, 1208, 640, 224)}
SWATCH = {n: i for i, n in enumerate(["white", "warm", "amber", "red", "green"])}
SW_Y = 1952                                             # row of flat glowing swatches, 64 px each
REGIONS = {**{k: ("GL_Interior", r) for k, r in IREG.items()}, **{k: ("GL_Signage", r) for k, r in SREG.items()}}
MATS = ("GL_Stucco", "GL_ClayTile", "GL_Trim", "GL_RoofGround", "GL_Interior", "GL_Signage", "GL_Glass")

# ------------------------------------------------------------------------------------------------ mesh buckets
BUCKETS, OBJ = {}, "Glencoe_Building"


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


def T(name, pts, col=WHITE, out=None, axis=None, org=None):
    """Flat convex polygon in a tiling material. out: a vector the visible side must face, otherwise counter-clockwise is trusted.
    axis: direction of texture u. org: a point where v is zero (clay tile courses start at the eave)."""
    pts = [V(*p) for p in pts]; n = normal(pts)
    if np.linalg.norm(n) < 2e-6: return
    if out is not None and n @ np.array(out, float) < 0:
        pts.reverse(); n = -n
        if not isinstance(col[0], (int, float)): col = list(col)[::-1]
    n = unit(n)
    if axis is not None: s = unit(V(*axis) - n * (V(*axis) @ n))
    elif abs(n[1]) > .8: s = V(1, 0, 0)
    else: s = unit(np.cross(UP, n))
    if n[1] > .97 and name not in FULL: s = unit(V(1, 0, 0) if axis is None else V(axis[0], 0, axis[2])); t_ax = np.cross(UP, s)      # paving: plan coordinates, so joints run on over the slope
    else: t_ax = np.cross(n, s)
    cols = [col] * len(pts) if isinstance(col[0], (int, float)) else col
    if name in FULL:
        mat, wm, hm = FULL[name]; o = V(0, 0, 0) if org is None else V(*org)
        uv = np.array([(p @ s / wm, (p - o) @ t_ax / hm) for p in pts]); emit(mat, pts, uv - np.floor(uv.min(0) + 1e-4), cols); return
    mat = BAND_OF[name]; bands, rows = SHEETS[mat]; _, hm, wm, rep = bands[name]; y0, y1 = rows[name]
    U = [float(p @ s) / wm for p in pts]; off = math.floor(min(U)); tt = [float(p @ t_ax) for p in pts]
    vv = lambda t: 1 - (y1 - 1.5 - min(max(t, 0), 1) * (y1 - y0 - 3)) / N
    if rep:
        R = [np.r_[p, c, u - off] for p, c, u in zip(pts, cols, U)]; q0 = [t / hm for t in tt]
        if name != "SLAB" and max(q0) - min(q0) <= 1: k = min(q0); emit(mat, pts, [(u - off, vv(t - k)) for u, t in zip(U, q0)], cols); return     # no joints to line up and it fits in one band: no cut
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


def E(sw, pts, out=None, col=WHITE):
    """Glowing polygon in one flat swatch colour."""
    pts = [V(*p) for p in pts]
    if out is not None and normal(pts) @ np.array(out, float) < 0: pts.reverse()
    emit("GL_Signage", pts, [((SWATCH[sw] * 64 + 32) / N, 1 - (SW_Y + 32) / N)] * len(pts), col)


def glass(pts, out):
    pts = [V(*p) for p in pts]
    if normal(pts) @ np.array(out, float) < 0: pts.reverse()
    lo = np.min(pts, 0); emit("GL_Glass", pts, [((p - lo)[[0, 2]].sum() * .1, (p - lo)[1] * .1) for p in pts], WHITE)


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


def tube(name, a, b, r0, r1, n, col=WHITE, cap=False, cap0=False):
    """Round or polygonal bar with shared side vertices."""
    a, b = V(*a), V(*b); w = unit(b - a); u = unit(np.cross(V(1, 0, 0) if abs(w[0]) < .9 else UP, w)); v = np.cross(w, u)
    ring = lambda c, r: [c + r * (math.cos(2 * math.pi * i / n) * u + math.sin(2 * math.pi * i / n) * v) for i in range(n)]
    A, C = ring(a, r0), ring(b, r1)
    if r1 <= 0: P, fs = A + [b], [(i, (i + 1) % n, n) for i in range(n)]
    else: P, fs = A + C, [(i, (i + 1) % n, n + (i + 1) % n, n + i) for i in range(n)]
    mat = BAND_OF[name]; y0, y1 = SHEETS[mat][1][name]; wm = SHEETS[mat][0][name][2]; ys = [1 - (y1 - 3) / N, 1 - (y0 + 3) / N]; per = 2 * math.pi * max(r0, r1) / wm
    emit(mat, P, [(abs(2 * (i % n) / n - 1) * per * .5, ys[i // n]) for i in range(len(P))], col, fs, n > 4)
    if cap and r1 > 0: T(name, C, col, w)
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

    def q(s, name, u0, u1, v0, v1, d=0.0, col=WHITE):
        T(name, s.r(u0, u1, v0, v1, d), col, s.n)

    def b(s, name, u0, u1, v0, v1, d0, d1, col=WHITE, ends=True, top=True, bottom=False):
        """Bar on the wall: front, and the sides asked for."""
        s.q(name, u0, u1, v0, v1, d1, col)
        if ends:
            for u, o in ((u0, -s.u), (u1, s.u)): T(name, [s.p(u, v0, d0), s.p(u, v0, d1), s.p(u, v1, d1), s.p(u, v1, d0)], mul(col, .94), o)
        if top: T(name, [s.p(u0, v1, d1), s.p(u1, v1, d1), s.p(u1, v1, d0), s.p(u0, v1, d0)], col, UP, s.u)
        if bottom: T(name, [s.p(u0, v0, d1), s.p(u1, v0, d1), s.p(u1, v0, d0), s.p(u0, v0, d0)], mul(col, .85), -UP, s.u)

    def run(s, name, prof, ua, ub, e0, e1, col=WHITE):
        """Sweep a (d, v) profile, bottom to top, along ua..ub. e0/e1: how far each end grows per metre of d, for mitres."""
        for (d0, v0), (d1, v1) in zip(prof, prof[1:]):
            T(name, [s.p(ua - d0 * e0, v0, d0), s.p(ub + d0 * e1, v0, d0), s.p(ub + d1 * e1, v1, d1), s.p(ua - d1 * e0, v1, d1)], col, axis=s.u)

    def skin(s, name, u0, u1, v0, v1, holes=(), d=0.0, col=WHITE):
        """Wall face with rectangular openings (u0, u1, v0, v1) really cut out of it."""
        vs = sorted({v0, v1} | {v for h in holes for v in h[2:] if v0 < v < v1})
        for a, b in zip(vs, vs[1:]):
            m, x = (a + b) / 2, u0
            for h in sorted(h for h in holes if h[2] < m < h[3]):
                if h[0] > x + 1e-6: s.q(name, x, h[0], a, b, d, col)
                x = max(x, h[1])
            if x < u1 - 1e-6: s.q(name, x, u1, a, b, d, col)

    def reveal(s, name, h, depth, col=WHITE):
        u0, u1, v0, v1 = h
        for u, o in ((u0, s.u), (u1, -s.u)): T(name, [s.p(u, v0, 0), s.p(u, v0, -depth), s.p(u, v1, -depth), s.p(u, v1, 0)], mul(col, .92), o)
        T(name, [s.p(u0, v1, 0), s.p(u1, v1, 0), s.p(u1, v1, -depth), s.p(u0, v1, -depth)], mul(col, .8), -UP, s.u)


# The outline of the tiled block, counter-clockwise seen from above so every wall faces out
CORNERS = [(XW, Z_S), (XWE, Z_S), (XWE, Z_SE), (XE, Z_SE), (XE, Z_NE), (XWE, Z_NE), (XWE, Z_N), (XW, Z_N), (XW, Z_NS), (XB, Z_NS), (XB, Z_CN), (XC, Z_CN), (XC, Z_CS), (XB, Z_CS), (XB, Z_SN), (XW, Z_SN)]
NAMES = ("S", "SE", "SEs", "E", "NEs", "NE", "N", "NW", "NWs", "BN", "CN", "CW", "CS", "BS", "SWn", "SW")
W = {n: Wall(a, b) for n, a, b in zip(NAMES, CORNERS, CORNERS[1:] + CORNERS[:1])}
W_P = Wall((XP, ZP0), (XP, ZP1)); PC = W_P.L / 2         # the entrance pavilion, and its middle
JOG = 2.70                                              # next to the centre wing the court walls step out under the lower tile
Z_JN, Z_JS = Z_CN - 3.70, Z_CS + 3.70

# ------------------------------------------------------------------------------------------------ markers
MARK = []


def mark(kind, pos, R=None, scale=(1, 1, 1)):
    MARK.append((f"{kind}_{len(MARK):03d}", tuple(map(float, pos)), np.eye(3) if R is None else np.array(R, float), tuple(map(float, scale))))


def block(x0, x1, z0, z1, y0, y1, kind="BOX"):
    """Axis-aligned collider."""
    mark(kind, ((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2), None, (abs(x1 - x0), y1 - y0, abs(z1 - z0)))


def slab(A, B, across, width, t=.25):
    """Tilted FLOOR slab whose top runs from A to B; across: its level direction."""
    A, B, s = V(*A), V(*B), unit(V(*across)); r = unit(B - A); up = np.cross(r, s)
    if up[1] < 0: s, up = -s, -up
    mark("FLOOR", (A + B) / 2 - up * t / 2, np.c_[s, up, np.cross(s, up)], (width, t, float(np.linalg.norm(B - A))))


# ------------------------------------------------------------------------------------------------ windows and rooms
DIM = (.42, .42, .42, 1.0)                              # daylight that reaches the rooms; their own light is in the emission map
GROUPS = []                                             # (wall, opening) of every ribbon, for the checks


def room(w, u0, u1, y0, y1, depth, region, sub=(0, 0, 1, 1), front=-.16):
    """Lit room behind a window. Ends near a building corner are splayed so two rooms never cross."""
    a, b = u0 - .35, u1 + .35; s0 = depth if u0 < depth + .6 else 0; s1 = depth if w.L - u1 < depth + .6 else 0
    if b - a - s0 - s1 < .4: depth = min(depth, .45); s0 = s1 = 0
    d = front - depth; A, B = a + s0, b - s1; y0 = max(y0, *(dem(*w.xz(u, e)) + .05 for u, e in ((a, front), (b, front), (A, d), (B, d), ((a + b) / 2, d))))     # the hill must not come through the floor
    S(region, w.r(A, B, y0, y1, d), DIM, sub)
    T("FLOOR", [w.p(a, y0, front), w.p(b, y0, front), w.p(B, y0, d), w.p(A, y0, d)], DIM, UP, w.u); T("CEIL", [w.p(a, y1, front), w.p(b, y1, front), w.p(B, y1, d), w.p(A, y1, d)], DIM, -UP, w.u)
    T("PLASTER", [w.p(a, y0, front), w.p(A, y0, d), w.p(A, y1, d), w.p(a, y1, front)], DIM, w.u); T("PLASTER", [w.p(b, y0, front), w.p(B, y0, d), w.p(B, y1, d), w.p(b, y1, front)], DIM, -w.u)


def ribbon(w, u0, n, pitch, sill, head, depth=2.6, kind=None, rails=(.27, .74), rear=False):
    """A bank of white wooden sashes: hopper below, big light, transom, on a brick sill. Returns the opening to cut in the wall.
    rear: glazing bars as flat plates on the glass, for the court and yard sides."""
    global OBJ
    u1 = u0 + n * pitch; h = (u0, u1, sill, head); d = -.14; H = head - sill; GROUPS.append((w, h)); w.reveal("STUCCO", h, .18, CREAM)
    w.b("BRICKSILL", u0 - .07, u1 + .07, sill - .10, sill + .01, -.16, .07, WHITE, bottom=True)
    fr = lambda a, b, lo, hi, e, f=.05: w.b("PAINT", a, b, lo, hi, d - .03, d + f, SASH, ends=e, top=not e, bottom=not e)
    thin = lambda a, b, lo, hi: w.q("PAINT", a, b, lo, hi, d + .012, SASH)
    fr(u0, u1, sill + .01, sill + .09, False); fr(u0, u1, head - .08, head, False); fr(u0, u0 + .07, sill + .09, head - .08, True); fr(u1 - .07, u1, sill + .09, head - .08, True)
    for i in range(1, n):
        u = u0 + i * pitch
        if rear: thin(u - .045, u + .045, sill + .09, head - .08)
        else: fr(u - .045, u + .045, sill + .09, head - .08, True)
    for k in rails:
        w.q("PAINT", u0 + .07, u1 - .07, sill + H * k - .025, sill + H * k + .025, d + (.010 if rear else .030), SASH)
    glass(w.r(u0 + .07, u1 - .07, sill + .09, head - .08, d), w.n)
    OBJ, was = "Glencoe_Interior", OBJ
    i = 0
    while i < n:                                        # blinds, pulled down by the room, not by the sash
        m = min(n - i, RNG.choice((1, 2, 2, 3))); k = RNG.choice((0, 0, .27, .27, .5, .74))
        if k: S("BLIND", w.r(u0 + i * pitch + .05, u0 + (i + m) * pitch - .05, head - .08 - (H - .17) * k, head - .06, d - .06), col=(.72, .72, .72, 1.0), sub=(0, 1 - k, 1, 1))
        i += m
    c = RNG.randrange(6) if kind is None else kind; f = min(1.0, (u1 - u0) / 8.8); x = RNG.uniform(0, 1 - f); room(w, u0, u1, sill - .85, head + .55, depth, f"CLASS{c}", (x, 0, x + f, 1))
    OBJ = was; return h


def door(w, u0, u1, base, top, region="STEELDOOR", leaves=2, depth=.16, frame=GREEN_D):
    """Doors in a cut opening. Returns the opening."""
    h = (u0, u1, base, top); w.reveal("STUCCO", h, depth, CREAM); d = -depth + .02
    for a, b in ((u0, u0 + .07), (u1 - .07, u1)): w.b("PAINT", a, b, base, top, d, d + .06, frame, top=False)
    w.b("PAINT", u0 + .07, u1 - .07, top - .08, top, d, d + .06, frame, ends=False, top=False, bottom=True); s = (u1 - u0 - .14) / leaves
    for i in range(leaves): a = u0 + .07 + i * s; S(region, w.r(a + .01, a + s - .01, base, top - .08, d + .015), sub=(0, 0, 1, 1) if i % 2 == 0 else (1, 0, 0, 1))
    return h


def downspout(w, u, top, d=.10):
    x, z = w.xz(u); y = dem(x, z); tube("PAINT", w.p(u, y - .1, d), w.p(u, top, d), .05, .05, 5, CREAM_D); w.b("PAINT", u - .10, u + .10, top - .26, top, 0, .20, GREEN_D, bottom=True)


# ------------------------------------------------------------------------------------------------ the tiled two-storey block
def cornice(w, ua, ub, y, e0, e1):
    """Green belt course, painted frieze, soffit and gutter."""
    w.run("PAINT", [(0, y - .36), (.10, y - .36), (.10, y - .16)], ua, ub, e0, e1, GREEN); w.run("PAINT", [(.10, y - .16), (.33, y - .16), (OH + .02, y - .10), (OH + .02, y + .03)], ua, ub, e0, e1, GREEN_D)


def belt(w, ua, ub, e0, e1, v=BELT):
    w.run("PAINT", [(0, v), (.05, v + .01), (.05, v + .10), (0, v + .12)], ua, ub, e0, e1, GREEN)


def convex(i):
    """+1 where the outline turns outwards at corner i, -1 where it turns in."""
    a, b = W[NAMES[i - 1]], W[NAMES[i]]; return 1 if np.cross(a.u, b.u)[1] > 0 else -1


def build_block():
    global OBJ
    OBJ = "Glencoe_Building"; five = lambda w, at, s, h, **k: [ribbon(w, u, 5, 1.06, s, h, **k) for u in at]; H = {n: [] for n in NAMES}
    for lo, hi in ((SILL1, HEAD1), (SILL2, HEAD2)):     # 51st Avenue: small sash next to the pavilion, then three long ribbons, mirrored
        for sgn in (1, -1):
            base = W["E"].L / 2 + sgn * PC
            for off, n in ((.45, 1), (3.10, 8), (13.80, 8), (24.50, 8 if sgn > 0 or lo == SILL2 else 5)): H["E"].append(     # the lawn rises past the last lower sashes at the Belmont end
                ribbon(W["E"], base + off if sgn > 0 else base - off - n * 1.10, n, 1.10, lo, hi))
        H["NE"].append(ribbon(W["NE"], 1.35, 4, 1.06, lo, hi)); H["N"] += five(W["N"], (1.70, 8.80, 15.52, 22.62), lo, hi, rear=True)
    H["SE"].append(ribbon(W["SE"], 1.65, 4, 1.06, SILL2, HEAD2)); H["S"] += five(W["S"], (1.70, 8.80, 15.44, 22.54), SILL2, HEAD2)     # Belmont: the slope hides the lower storey
    far = {"rear": True}; H["NW"] += five(W["NW"], (1.70, 11.95), SILL2, HEAD2, **far) + five(W["NW"], (1.70, 11.95), SILL1, HEAD1, **far); H["SW"] += five(W["SW"], (1.70, 12.20), SILL2, HEAD2, **far)
    H["NW"].append(door(W["NW"], 8.25, 10.35, dem(XW, Z_N + 9.5) + .12, F1 + 2.40)); H["NWs"] += five(W["NWs"], (1.90, 9.60), SILL2, HEAD2, **far); H["SWn"] += five(W["SWn"], (W["SWn"].L - 7.2, W["SWn"].L - 14.9), SILL2, HEAD2, **far)
    H["BN"] += [ribbon(W["BN"], u, 4, 1.06, SILL2, HEAD2, **far) for u in (1.4, 7.4)]; H["BS"] += [ribbon(W["BS"], W["BS"].L - u - 4.24, 4, 1.06, SILL2, HEAD2, **far) for u in (1.4, 7.4)]
    H["CW"] += [ribbon(W["CW"], u, 4, 1.06, F1 + 5.30, F1 + 7.30, **far) for u in (2.3, 9.6, 16.9)]
    for i, n in enumerate(NAMES):
        w = W[n]; e0, e1 = convex(i), convex((i + 1) % len(NAMES)); centre = n in ("CN", "CW", "CS"); top = YEC if centre else YE; ua, ub = 0.0, w.L
        if n == "BN": ub -= Z_CN - Z_JN
        if n == "BS": ua += Z_JS - Z_CS
        if n == "CN": ua += JOG
        if n == "CS": ub -= JOG
        f0, f1 = (e0 if ua == 0 else 0), (e1 if ub == w.L else 0)
        if n == "E":                                    # the pavilion stands in the middle of this front
            a, b = w.L / 2 - PC, w.L / 2 + PC
            for s, t, g0, g1 in ((0, a, e0, 0), (b, w.L, 0, e1)):
                w.skin("STUCCO", s, t, Y_SKIRT, top, [h for h in H[n] if s <= h[0] < t], col=CREAM); cornice(w, s, t, top, g0, g1); belt(w, s, t, g0, g1); w.run("CONC", [(.06, Y_SKIRT), (.06, F1 + .42), (0, F1 + .48)], s, t, g0, g1, CONCRETE)
        else:
            w.skin("STUCCO", ua, ub, Y_SKIRT, top, H[n], col=CREAM); cornice(w, ua, ub, top, f0, f1)
            if not centre: belt(w, ua, ub, f0, f1)
            for s, t, g0, g1 in {"NE": ((ua, ub, f0, f1),), "NEs": ((ua, ub, f0, f1),), "N": ((ua, ub, f0, f1),), "NW": ((ua, 8.25, f0, 0), (10.35, ub, 0, f1))}.get(n, ()): w.run("CONC", [(.06, Y_SKIRT), (.06, F1 + .42), (0, F1 + .48)], s, t, g0, g1, CONCRETE)
    for z0, z1, sgn in ((Z_JN, Z_CN, -1), (Z_JS, Z_CS, 1)):     # the court walls' step beside the centre wing, with a raking top
        x = XB - JOG; w = Wall((x, min(z0, z1)), (x, max(z0, z1))); w.skin("STUCCO", 0, w.L, H_KITCH - .8, YEC, col=CREAM); cornice(w, 0, w.L, YEC, 0, 0)
        T("STUCCO", [(x, H_KITCH - .8, z0), (XB, H_KITCH - .8, z0), (XB, YE, z0), (x, YEC, z0)], CREAM, (0, 0, sgn))
    for w, us in ((W["E"], (.35, 12.45, 23.15, 56.95, 67.65, 79.80)), (W["S"], (8.0, 21.65)), (W["N"], (8.0, 21.65)), (W["NW"], (7.6, 18.6)), (W["SW"], (18.9,))):
        for u in us: downspout(w, u, YE - .16)
    for w, us in ((W["S"], (3.2, 10.6, 18.2, 25.3)), (W["N"], (4.3, 25.2))):                       # crawl-space grilles low on the wall, as in the 2012 photograph
        for u in us: y = dem(*w.xz(u)) + .35; w.b("LOUVER", u - .28, u + .28, y, y + .38, 0, .03, CREAM_D, top=True)


# ------------------------------------------------------------------------------------------------ entrance pavilion
ARCH_R, ARCH_Y, RECESS = 1.90, F1 + 5.85, 1.30


def rake(u):
    """Underside of the pavilion's gable roof."""
    return YT - PITCH * abs(u - PC) - .07


_bx = lambda a, b, c, d: [(a, b), (c, b), (c, d), (a, d)]


def _bow(t0, t1, n, cx=.40, rx=.40, ry=.50, tx=.20, ty=.12):
    a = [math.radians(t0 + (t1 - t0) * i / n) for i in range(n + 1)]; o = lambda t: (cx + rx * math.cos(t), .5 + ry * math.sin(t)); i = lambda t: (cx + (rx - tx) * math.cos(t), .5 + (ry - ty) * math.sin(t))
    return [[i(s), o(s), o(t), i(t)] for s, t in zip(a, a[1:])]


LETTERS = {                                             # slab-serif capitals as convex pieces in units of cap height, and the advance width
    "G": ([*_bow(48, 318, 8), _bx(.62, .60, .74, .94), _bx(.58, .05, .76, .42), _bx(.46, .34, .86, .45)], .92),
    "L": ([_bx(.10, 0, .31, 1), _bx(0, .89, .42, 1), _bx(0, 0, .66, .13), _bx(.55, .13, .66, .36)], .74),
    "E": ([_bx(.10, 0, .31, 1), _bx(0, .87, .68, 1), _bx(0, 0, .70, .13), _bx(.31, .44, .52, .56), _bx(.57, .66, .68, .87), _bx(.59, .13, .70, .34)], .79),
    "N": ([_bx(.10, 0, .21, 1), _bx(.67, 0, .78, 1), [(.56, 0), (.78, 0), (.31, 1), (.09, 1)], _bx(0, 0, .33, .11), _bx(.55, .89, .90, 1), _bx(0, .89, .28, 1)], .98),
    "C": ([*_bow(48, 318, 8), _bx(.62, .60, .74, .94)], .84), "O": (_bow(0, 360, 12, .43, .43), .94)}


def letters(w, text, c, v, h, d0, d1, col):
    """Cut metal letters standing off the wall, centred on c."""
    u = c - sum(LETTERS[ch][1] for ch in text) * h / 2; ccw = lambda p: p if sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(p, p[1:] + p[:1])) > 0 else p[::-1]; inside = lambda x, y, p: all((e - a) * (y - b) - (f - b) * (x - a) > 0 for (a, b), (e, f) in zip(p, p[1:] + p[:1]))
    for ch in text:
        Q = [ccw(p) for p in LETTERS[ch][0]]
        for i, p in enumerate(Q):
            T("PAINT", [w.p(u + x * h, v + y * h, d1) for x, y in p], col, w.n)
            for (a, b), (e, f) in zip(p, p[1:] + p[:1]):
                k = .006 / max(math.hypot(e - a, f - b), 1e-6); mx, my = (a + e) / 2 + (f - b) * k, (b + f) / 2 - (e - a) * k
                if not any(inside(mx, my, q) for j, q in enumerate(Q) if j != i): T("PAINT", [w.p(u + a * h, v + b * h, d0), w.p(u + e * h, v + f * h, d0), w.p(u + e * h, v + f * h, d1), w.p(u + a * h, v + b * h, d1)], mul(col, .8), w.u * (f - b) - UP * (e - a))
        u += LETTERS[ch][1] * h


def build_pavilion():
    global OBJ
    OBJ = "Glencoe_Building"; w, c, r = W_P, PC, ARCH_R; n = 14; th = [math.pi * (1 - i / n) for i in range(n + 1)]; arc = lambda q: [(c + q * math.cos(t), ARCH_Y + q * math.sin(t)) for t in th]
    # --- front wall with the arch cut out, side cheeks
    for a, b in ((0, c - r), (c + r, w.L)): T("STUCCO", [w.p(a, Y_SKIRT), w.p(b, Y_SKIRT), w.p(b, rake(b)), w.p(a, rake(a))], CREAM, w.n)
    for (a, y), (b, z) in zip(arc(r), arc(r)[1:]): T("STUCCO", [w.p(a, y), w.p(b, z), w.p(b, rake(b)), w.p(a, rake(a))], CREAM, w.n)
    for u, o in ((0, -w.u), (w.L, w.u)): T("STUCCO", [w.p(u, Y_SKIRT, XE - XP), w.p(u, Y_SKIRT), w.p(u, rake(u)), w.p(u, rake(u), XE - XP)], CREAM, o)
    w.b("CONC", 0, c - r - .52, Y_SKIRT, F1 + .42, 0, .06, CONCRETE); w.b("CONC", c + r + .52, w.L, Y_SKIRT, F1 + .42, 0, .06, CONCRETE)
    # --- terra cotta: splayed reveal, two-step archivolt, engaged columns
    for (a, y), (b, z) in zip(arc(r), arc(r)[1:]): T("TERRACOTTA", [w.p(a, y, .20), w.p(b, z, .20), w.p(b, z, -RECESS), w.p(a, y, -RECESS)], TERRA, V(0, ARCH_Y, 0) + w.p(c, 0, 0) - w.p((a + b) / 2, (y + z) / 2, 0), w.n)
    for s in (-1, 1): T("TERRACOTTA", [w.p(c + s * r, F1, .20), w.p(c + s * r, F1, -RECESS), w.p(c + s * r, ARCH_Y, -RECESS), w.p(c + s * r, ARCH_Y, .20)], TERRA, -s * w.u)
    for r0, r1, d in ((r, r + .17, .20), (r + .17, r + .45, .11)):
        for i in range(n):
            I, O = arc(r0), arc(r1); m = w.p((O[i][0] + O[i + 1][0]) / 2, (O[i][1] + O[i + 1][1]) / 2) - w.p(c, ARCH_Y); T("TERRACOTTA", [w.p(*I[i], d), w.p(*O[i], d), w.p(*O[i + 1], d), w.p(*I[i + 1], d)], mul(TERRA, 1.03), w.n)
            T("TERRACOTTA", [w.p(*O[i], 0), w.p(*O[i + 1], 0), w.p(*O[i + 1], d), w.p(*O[i], d)], mul(TERRA, .9), m)
    for s in (-1, 1):
        u = c + s * (r + .225); w.b("TERRACOTTA", u - .225, u + .225, F1, F1 + .36, 0, .30, TERRA); w.b("TERRACOTTA", u - .225, u + .225, F1 + .36, ARCH_Y - .42, 0, .07, TERRA, top=False)
        tube("TERRACOTTA", w.p(u, F1 + .36, .12), w.p(u, ARCH_Y - .42, .12), .15, .13, 8, TERRA)
        for i, (g, hh) in enumerate(((.17, .10), (.22, .18), (.27, .14))): y = ARCH_Y - .42 + (0, .10, .28)[i]; w.b("TERRACOTTA", u - g, u + g, y, y + hh, 0, .10 + g, TERRA, bottom=True)
    # --- corbel table: thirteen stepped arches in a red field under the rake
    k = 13; p = w.L / k; q = .22; d = .09; mid = [(i + .5) * p for i in range(k)]; spring = [rake(m) - .68 for m in mid]
    for i, m in enumerate(mid):
        A = [(m + q * math.cos(math.pi * (1 - j / 6)), spring[i] + q * math.sin(math.pi * (1 - j / 6))) for j in range(7)]
        for (a, y), (b, z) in zip(A, A[1:]): T("PAINT", [w.p(a, y, d), w.p(b, z, d), w.p(b, rake(b), d), w.p(a, rake(a), d)], CRIMSON, w.n); T("PAINT", [w.p(a, y, 0), w.p(b, z, 0), w.p(b, z, d), w.p(a, y, d)], mul(CRIMSON, .7), -UP + w.u * (m - (a + b) / 2) * 4, w.n)
    for i in range(k + 1):
        a, b = 0 if i == 0 else mid[i - 1] + q, w.L if i == k else mid[i] - q; s = [spring[j] for j in (i - 1, i) if 0 <= j < k]; y = min(s) - .36
        T("PAINT", [w.p(a, y, d), w.p(b, y, d), w.p(b, rake(b), d), w.p(a, rake(a), d)], CRIMSON, w.n); w.b("PAINT", a, b, y - .11, y, 0, d + .03, GREEN_D, bottom=True)
        for u, o, t in ((a, -w.u, s[0]), (b, w.u, s[-1])): T("PAINT", [w.p(u, y, 0), w.p(u, y, d), w.p(u, t, d), w.p(u, t, 0)], mul(CRIMSON, .8), o)
    # --- recessed screen: three bays of doors, nine-light windows, red panels with a medallion, a fan light
    z = -RECESS; U = [c - 1.84, c - .62, c + .62, c + 1.84]; bar = lambda a, b, lo, hi, col, f=.06, e=True: w.b("PAINT", a, b, lo, hi, z, z + f, col, ends=e, top=not e, bottom=not e)
    for u in U: bar(u - .07, u + .07, F1, F1 + 5.30, SAGE, .10)
    for lo, hi, col, f in ((2.36, 2.52, GREEN_D, .12), (3.74, 3.90, GREEN_D, .09), (5.24, 5.42, SAGE, .16), (5.42, 5.56, SAGE, .24)): bar(c - r, c + r, F1 + lo, F1 + hi, col, f, False)
    for i, (a, b) in enumerate(zip(U, U[1:])):
        a, b = a + .07, b - .07; S("DOOR", w.r(a, b, F1 + .01, F1 + 2.36, z + .03), sub=(0, 0, 1, 1) if i < 2 else (1, 0, 0, 1)); x = b - .13 if i < 2 else a + .13; tube("METAL", w.p(x, F1 + .85, z + .09), w.p(x, F1 + 1.35, z + .09), .016, .016, 4, GALV)
        lo, hi = F1 + 2.52, F1 + 3.74; glass(w.r(a, b, lo, hi, z + .02), w.n)
        for t in (1 / 3, 2 / 3): bar(a + (b - a) * t - .02, a + (b - a) * t + .02, lo, hi, SAGE, .045); bar(a, b, lo + (hi - lo) * t - .02, lo + (hi - lo) * t + .02, SAGE, .04, False)
        lo, hi = F1 + 3.90, F1 + 5.24; w.q("PAINT", a, b, lo, hi, z + .02, SAGE); w.b("PAINT", a + .16, b - .16, lo + .17, hi - .17, z + .02, z + .07, CRIMSON, bottom=True)
    OBJ = "Glencoe_Signage"; y = F1 + 4.57; m = 16; x, yy, ww, hh = SREG["CLOCK"]; ring = [(math.cos(2 * math.pi * i / m), math.sin(2 * math.pi * i / m)) for i in range(m)]
    emit("GL_Signage", [w.p(c + .31 * a, y + .31 * b, z + .11) for a, b in ring], [((x + ww * (.5 + .49 * a)) / N, 1 - (yy + hh * (.5 - .49 * b)) / N) for a, b in ring], WHITE)
    S("PLAQUE", w.r(c + r + .75, c + r + 1.30, F1 + 1.35, F1 + 1.68, .02)); S("NUMBER", w.r(c - r - 1.35, c - r - .75, F1 + 2.20, F1 + 2.56, .02)); letters(w, "GLENCOE", c, F1 + 8.98, .46, .0, .07, BRONZE)
    OBJ = "Glencoe_Building"; base = F1 + 5.56; lun = [(c - r, base)] + arc(r) + [(c + r, base)]; glass([w.p(a, b, z + .02) for a, b in lun[::-1]], w.n)
    for du, g, col in ((-.62, .05, GREEN_D), (.62, .05, GREEN_D), (-1.24, .018, SAGE), (-.31, .018, SAGE), (0, .018, SAGE), (.31, .018, SAGE), (1.24, .018, SAGE)): bar(c + du - g, c + du + g, base, ARCH_Y + math.sqrt(r * r - du * du) - .01, col, .07)
    for v in (.42, .84, 1.26): x = math.sqrt(r * r - max(0, base + v - ARCH_Y) ** 2); bar(c - x, c + x, base + v - .018, base + v + .018, SAGE, .05, False)
    T("SLAB", [w.p(c - r, F1, 0), w.p(c + r, F1, 0), w.p(c + r, F1, z), w.p(c - r, F1, z)], mul(CONCRETE, .9), UP, w.u)
    # --- lobby behind it, and a lantern in the recess
    OBJ = "Glencoe_Interior"; room(w, c - r, c + r, F1 + .02, F1 + 7.70, 3.2, "LOBBY", front=z - .03)
    OBJ = "Glencoe_Signage"; top, bot = ARCH_Y + r - .02, ARCH_Y + .75; tube("PAINT", w.p(c, bot + .5, -.62), w.p(c, top, -.62), .015, .015, 4, BLACK); tube("PAINT", w.p(c, bot + .36, -.62), w.p(c, bot + .52, -.62), .19, .03, 6, BLACK)
    for i in range(6): a, b = (2 * math.pi * k / 6 for k in (i, i + 1)); g = lambda t, q, y: w.p(c + q * math.cos(t), y, -.62 + q * math.sin(t)); E("warm", [g(a, .11, bot), g(b, .11, bot), g(b, .16, bot + .36), g(a, .16, bot + .36)], g((a + b) / 2, 1, 0) - g(0, 0, 0))


# ------------------------------------------------------------------------------------------------ roofs
EAVE, DECK = [], []                                     # plan corners of the tile's lower and upper edges, one per outline corner
for _i, _n in enumerate(NAMES):
    _a, _b, _p = W[NAMES[_i - 1]], W[_n], V(CORNERS[_i][0], 0, CORNERS[_i][1]); _run = lambda k: RUN_C if k in ("CN", "CW", "CS") else RUN
    EAVE.append(_p + (_a.n + _b.n) * OH); DECK.append(_p - _a.n * (_run(NAMES[_i - 1]) - OH) - _b.n * (_run(_n) - OH))


def at(p, y): return V(p[0], y, p[2])


def caps(a, b, out, col=WHITE, plain=False):
    """Projecting barrel tiles along an eave from a to b: what makes the edge read as clay from the street. plain: three-sided."""
    s = unit(b - a); L = float(np.linalg.norm(b - a)); g = float(a @ np.abs(s)); sg = 1 if s.sum() > 0 else -1; up = unit(UP - PITCH * out); dn = unit(out - UP * PITCH)
    nrm = unit(UP + PITCH * out); P = ((-.10, 0), (0, .085), (.10, 0)) if plain else ((-.10, 0), (-.06, .075), (.06, .075), (.10, 0)); k0, k1 = sorted((g, g + sg * L))
    for k in range(math.ceil((k0 + .08) / TILE_W - .5), math.floor((k1 - .08) / TILE_W - .5) + 1):
        c = a + s * (((k + .5) * TILE_W - g) * sg); t = RNG.uniform(.80, 1.12); cc = mul(col, t); lo = [c + dn * .07 + s * x + nrm * y for x, y in P]; hi = [c - dn * .36 + s * x * .9 + nrm * y * .25 for x, y in P]
        T("TILE", lo, mul(cc, .55), out); [T("TILE", [lo[i], lo[i + 1], hi[i + 1], hi[i]], cc, nrm + s * (P[i][0] + P[i + 1][0]) * 6, s, a) for i in range(len(P) - 1)]


def ridge(a, b, r=.15, step=.62):
    """Lapped cover tiles along a hip or ridge."""
    L = float(np.linalg.norm(b - a)); d = (b - a) / L; s = unit(np.cross(d, UP)); up = np.cross(s, d); n = max(1, round(L / step)); P = ((-1, -.25), (-.55, .62), (.55, .62), (1, -.25))
    for i in range(n):
        A, B = a + d * (L * i / n - (.03 if i else 0)), a + d * (L * (i + 1) / n); c = mul(WHITE, RNG.uniform(.78, 1.08)); lo = [A + s * x * r * 1.12 + up * (y * r + .03) for x, y in P]; hi = [B + s * x * r * .92 + up * y * r for x, y in P]
        for k in range(3): T("TILE", [lo[k], lo[k + 1], hi[k + 1], hi[k]], c, up + s * (P[k][0] + P[k + 1][0]), s, a)


def vent(x, z, y, kind):
    """Rooftop items at their places on the 2024 ortho."""
    if kind == "sky": box("METAL", (x, y + .16, z), (2.30, .32, 2.00), GALV); T("PAINT", [(x - 1.05, y + .34, z + .9), (x + 1.05, y + .34, z + .9), (x + 1.05, y + .44, z), (x - 1.05, y + .44, z)], srgb(176, 206, 206), UP); T("PAINT", [(x - 1.05, y + .44, z), (x + 1.05, y + .44, z), (x + 1.05, y + .34, z - .9), (x - 1.05, y + .34, z - .9)], srgb(160, 192, 194), UP)
    elif kind == "dome": tube("METAL", (x, y, z), (x, y + .42, z), .42, .42, 8, GALV); tube("METAL", (x, y + .42, z), (x, y + .70, z), .62, .12, 8, GALV, cap=True)
    elif kind == "box": box("METAL", (x, y + .30, z), (.62, .60, .95), GALV); box("METAL", (x, y + .64, z), (.80, .08, 1.12), GALV)
    else: tube("METAL", (x, y, z), (x, y + .75, z), .09, .09, 5, GALV, cap=True)


def build_roof():
    global OBJ
    OBJ = "Glencoe_Roof"; m = len(NAMES); I = {n: i for i, n in enumerate(NAMES)}
    for i, n in enumerate(NAMES):
        w, j = W[n], (i + 1) % m; lo = YEC if n in ("CN", "CW", "CS") else YE; a, b, c, d = EAVE[i].copy(), EAVE[j].copy(), DECK[j], DECK[i]; tile = lambda P: T("TILE", P, WHITE, UP, w.u, at(a, lo))
        if n == "E":                                    # two halves, cut back along the valleys of the pavilion's gable
            R = V(c[0], YT, ZPC)
            for p, q, s in ((a, d, 1), (b, c, -1)): v = V(a[0], YE, ZPC + s * RUN); tile([at(p, YE), v, R, at(q, YT)]); caps(*((at(p, YE), v) if s > 0 else (v, at(p, YE))), w.n)
        elif n in ("BN", "BS"):                         # the slope runs on down beside the centre wing
            zc, zj, e = (Z_CN - OH, Z_JN, b) if n == "BN" else (Z_CS + OH, Z_JS, a); k = 1 if n == "BN" else -1; V1 = V(XB - OH, YE, zc + k * JOG); D0, D1 = (d, c) if n == "BN" else (c, d); far = a if n == "BN" else b
            tile([at(far, YE), V1, at(D1, YT), at(D0, YT)]); tile([V(XB - OH, YE, zj), V(XB - OH - JOG, YEC, zj), V(XB - OH - JOG, YEC, zc), V1])
        else:
            if n == "CN": a[0] -= JOG
            if n == "CS": b[0] -= JOG
            tile([at(a, lo), at(b, lo), at(c, YT), at(d, YT)])
            if n in ("S", "SE", "SEs", "NEs", "NE", "N"): caps(at(a, lo), at(b, lo), w.n, plain=n == "N")     # the sides seen from a street
        T("METAL", [at(c, Y_DECK), at(d, Y_DECK), at(d, YT + .05), at(c, YT + .05)], GALV, -w.n); z = .16     # curb round the flat core
        T("METAL", [at(d, YT + .05), at(c, YT + .05), at(c + w.n * z, YT + .05 - z * .4), at(d + w.n * z, YT + .05 - z * .4)], GALV, UP, w.u)
        if convex(i) > 0: ridge(at(EAVE[i], lo if n != "CN" else YEC), at(DECK[i], YT))
    # --- pavilion gable: two slopes meeting the front slope in valleys, green rake boards
    x0, x1, h = DECK[I["E"]][0], XP + OH, W_P.L / 2 + OH; ye = YT - PITCH * h; OBJ = "Glencoe_Roof"
    for s in (1, -1):
        e = V(0, 0, s); T("TILE", [(x0, YT, ZPC), (x1, YT, ZPC), (x1, ye, ZPC + s * h), (x0 + h, ye, ZPC + s * h)], WHITE, UP, (1, 0, 0), (x0, ye, ZPC + s * h)); a, b = V(x0 + h + .05, ye, ZPC + s * h), V(x1, ye, ZPC + s * h); caps(a, b, e)
        ridge(V(x1 - .03, ye + .02, ZPC + s * h), V(x1 - .03, YT + .02, ZPC), .13, .50)
        for d0, d1, t0, t1, c in ((OH - .02, OH + .03, .30, -.05, GREEN_D), (.0, .14, .30, .12, GREEN_D)): T("PAINT", [(XP + d1, ye - t0, ZPC + s * h), (XP + d1, YT - t0, ZPC), (XP + d1, YT - t1, ZPC), (XP + d1, ye - t1, ZPC + s * h)], c, (1, 0, 0)); T("PAINT", [(XP + d0, ye - t0, ZPC + s * h), (XP + d0, YT - t0, ZPC), (XP + d1, YT - t0, ZPC), (XP + d1, ye - t0, ZPC + s * h)], mul(c, .7), -UP)
        T("PAINT", [(XP, ye - .08, ZPC + s * h), (XP, YT - .08, ZPC), (XP + OH, YT - .08, ZPC), (XP + OH, ye - .08, ZPC + s * h)], mul(GREEN_D, .8), -UP); T("PAINT", [(XE, ye - .30, ZPC + s * h), (x1, ye - .30, ZPC + s * h), (x1, ye + .0, ZPC + s * h), (XE, ye + .0, ZPC + s * h)], GREEN_D, e)
        T("PAINT", [(XE, ye - .30, ZPC + s * (h - OH)), (x1, ye - .30, ZPC + s * (h - OH)), (x1, ye - .30, ZPC + s * h), (XE, ye - .30, ZPC + s * h)], mul(GREEN_D, .8), -UP)
    ridge(V(x1, YT + .03, ZPC), V(x0, YT + .03, ZPC))
    # --- white membrane on the flat core: wings, spine, centre wing
    D = {n: DECK[I[n]] for n in NAMES}; xs, xe, xb, xc, xf = D["S"][0], D["SE"][0], D["BN"][0], D["CW"][0], D["E"][0]; zs, zsn, zn, zns = D["S"][2], D["SWn"][2], D["N"][2], D["NWs"][2]
    for a, b, p, q in ((xs, xe, zsn, zs), (xe, xf, zsn, D["E"][2]), (xb, xf, zns, zsn), (xs, xe, zn, zns), (xe, xf, D["NEs"][2], zns), (xc, xb, D["CN"][2], D["CS"][2])): T("MEMBRANE", [(a, Y_DECK, q), (b, Y_DECK, q), (b, Y_DECK, p), (a, Y_DECK, p)], WHITE, UP)
    for x, z, k in ((902.3, -766.4, "sky"), (888.9, -770.2, "box"), (893.6, -770.6, "box"), (903.4, -770.6, "box"), (889.0, -765.9, "dome"), (893.3, -764.1, "pipe"), (903.1, -764.1, "pipe"), (905.8, -729.4, "sky"), (897.5, -726.6, "dome"), (899.9, -726.6, "dome"), (902.2, -732.8, "box"),
                    (901.9, -691.4, "sky"), (888.6, -694.0, "box"), (893.5, -694.6, "box"), (893.0, -688.0, "pipe"), (903.0, -688.0, "pipe"), (909.6, -760.2, "box"), (908.8, -749.0, "pipe"), (909.3, -746.0, "box"), (908.6, -736.5, "pipe"), (909.0, -722.5, "box"), (908.9, -714.8, "box"), (909.2, -707.0, "pipe"), (909.4, -701.5, "box")): vent(x, z, Y_DECK, k)


# ------------------------------------------------------------------------------------------------ flat-roofed parts
def shed(R, top, sides="nsew", holes=None, col=CREAM, parapet=.35, band=.22, bandcol=GREEN, proud=.05, base=None):
    """Flat-roofed block with parapet and coping. sides: the walls that exist. holes: {side: f(wall) -> openings}. Returns the walls."""
    global OBJ
    x0, x1, z0, z1 = R; A = {"s": Wall((x0, z1), (x1, z1)), "n": Wall((x1, z0), (x0, z0)), "e": Wall((x1, z1), (x1, z0)), "w": Wall((x0, z0), (x0, z1))}; base = Y_SKIRT if base is None else base; was = OBJ; t = .20
    for k in sides:
        w = A[k]; OBJ = "Glencoe_Building"; w.skin("STUCCO", 0, w.L, base, top, holes[k](w) if holes and k in holes else (), col=col); w.b("PAINT", -proud, w.L + proud, top - band, top + .02, 0, proud, bandcol, bottom=True)
    OBJ = "Glencoe_Roof"
    for k, w in A.items():
        T("METAL", [w.p(0, top + .02, 0), w.p(w.L, top + .02, 0), w.p(w.L - t, top + .02, -t), w.p(t, top + .02, -t)], GALV, UP, w.u); T("MEMBRANE", [w.p(t, top - parapet, -t), w.p(w.L - t, top - parapet, -t), w.p(w.L - t, top + .02, -t), w.p(t, top + .02, -t)], WHITE, -w.n)
    T("MEMBRANE", [(x0 + t, top - parapet, z1 - t), (x1 - t, top - parapet, z1 - t), (x1 - t, top - parapet, z0 + t), (x0 + t, top - parapet, z0 + t)], WHITE, UP); OBJ = was; return A


LOWS = {"n1": (ANNEX_N[1], XB, Z_NS, Z_JN), "n2": (ANNEX_N[1], XB - JOG, Z_JN, Z_CN), "s1": (ANNEX_S[1], XB, Z_JS, Z_SN), "s2": (ANNEX_S[1], XB - JOG, Z_CS, Z_JS), "strip": (XW + .40, ANNEX_S[1], ANNEX_S[3], -702.55)}


def build_annexes():
    global OBJ
    OBJ = "Glencoe_Building"; yard = lambda w, u: dem(*w.xz(u)) + .12
    west = lambda u0, n, dr: lambda w: [ribbon(w, u0, n, 1.10, F1 + 2.35, F1 + 4.55, rear=True), door(w, dr, dr + 1.9, yard(w, dr + 1), yard(w, dr + 1) + 2.30)]
    shed(ANNEX_N, H_ANNEX, "nsw", {"w": west(3.6, 6, 1.0)}); shed(ANNEX_S, H_ANNEX, "nsw", {"w": west(2.2, 6, 9.7)})
    for k, sides in (("n1", "s"), ("n2", ""), ("s1", "n"), ("s2", ""), ("strip", "sw")): shed(LOWS[k], H_KITCH, sides)
    OBJ = "Glencoe_Roof"
    for x, z, k in ((900.6, -753.2, "sky"), (900.6, -747.8, "sky"), (900.6, -711.0, "sky"), (900.6, -706.2, "sky")): vent(x, z, H_KITCH - .35, k)
    for x, z, k in ((880.9, -743.0, "pipe"), (882.0, -743.0, "pipe"), (888.2, -745.2, "box"), (893.0, -748.5, "box"), (880.6, -716.0, "box"), (889.5, -713.0, "box")): vent(x, z, H_ANNEX - .35, k)
    for r in (ANNEX_N, ANNEX_S): T("METAL", [(r[0] + 3.5, H_ANNEX - .33, r[3] - .2), (r[0] + 3.62, H_ANNEX - .33, r[3] - .2), (r[0] + 3.62, H_ANNEX - .33, r[2] + .2), (r[0] + 3.5, H_ANNEX - .33, r[2] + .2)], GALV, UP)       # expansion joint
    OBJ = "Glencoe_Building"; x0, x1, z = 885.9, 895.9, -702.55                                 # clerestory lantern on the low strip south of the gymnasium
    box("PAINT", ((x0 + x1) / 2, H_KITCH + .55, z - .75), (x1 - x0, 1.10, .75), SASH); wl = Wall((x0, z - .37), (x1, z - .37)); wl.q("LOUVER", .2, wl.L - .2, H_KITCH + .2, H_KITCH + .95, .012, srgb(110, 126, 130))
    # --- kitchen, pantry and lean-to on the play yard, with the tiled saddle and its stack
    def back(w): b = yard(w, 3.0); return [door(w, 2.0, 4.0, b, b + 2.35), ribbon(w, 5.6, 3, 1.10, F1 + 1.55, F1 + 3.0, 1.6, rails=(.5,), rear=True)]
    shed(KITCHEN, H_KITCH, "nsw", {"w": back}); shed(PANTRY, H_KITCH - .45, "sw"); shed((875.52, PANTRY[0], -720.63, Z_CS), F1 + 2.50, "nsw", parapet=.10, band=.14)
    a, b, y = 880.95, 883.15, H_KITCH; m = (a + b) / 2; z0, z1 = KITCHEN[2] - .12, KITCHEN[3] + .12
    for x, n in ((a, -1), (b, 1)): T("STUCCO", [(x, y - .4, z0), (x, y - .4, z1), (x, y + .42, z1), (x, y + .42, z0)], CREAM, (n, 0, 0))
    for zz, n in ((z0, -1), (z1, 1)): T("STUCCO", [(a, y - .2, zz), (b, y - .2, zz), (b, y + .42, zz), (m, y + .97, zz), (a, y + .42, zz)], CREAM, (0, 0, n))
    OBJ = "Glencoe_Roof"
    for n in (-1, 1): e = m + n * 1.25; T("TILE", [(e, y + .36, z0 - .1), (e, y + .36, z1 + .1), (m, y + .985, z1 + .1), (m, y + .985, z0 - .1)], WHITE, UP, (0, 0, 1), (e, y + .36, 0))
    ridge(V(m, y + 1.0, z0 - .1), V(m, y + 1.0, z1 + .1), .13, .6); box("METAL", (m, y + 1.20, -729.3), (1.15, 1.2, 1.15), GALV); tube("METAL", (m, y + 1.8, -729.3), (m, y + 2.5, -729.3), .36, .36, 8, GALV); tube("METAL", (m, y + 2.5, -729.3), (m, y + 2.85, -729.3), .58, .16, 8, GALV, cap=True)
    vent(874.9, -725.6, y - .35, "box"); vent(877.1, -732.6, y - .35, "pipe"); vent(879.0, -721.4, y - .8, "box")
    # --- short covered walk across the mouth of the north court, white on the ortho
    OBJ = "Glencoe_Site"; x0, x1, z0, z1 = XW + .25, XW + 3.4, Z_NS + .05, ANNEX_N[2] - .05; y = F1 + 2.75; box("PAINT", ((x0 + x1) / 2, y + .11, (z0 + z1) / 2), (x1 - x0, .22, z1 - z0), SASH, skip="")
    for x in (x0 + .15, x1 - .15):
        for z in (z0 + .15, z1 - .15): tube("STEEL", (x, dem(x, z) - .3, z), (x, y, z), .05, .05, 6, GREEN_D); mark("POLE", (x, dem(x, z), z), None, (.20, 2.9, .20))


FASCIA = srgb(66, 108, 95)


def build_gym():
    """The 1964 gymnasium: tall stucco box with pilasters and a deep green fascia, low strip on the west, link to the school."""
    global OBJ
    OBJ = "Glencoe_Building"
    def south(w): b = dem(*w.xz(2.6)) + .12; return [door(w, 1.6, 3.6, b, b + 2.35)]
    A = shed(GYM, H_GYM, "nsew", {"s": south}, band=1.25, bandcol=FASCIA, proud=.16, parapet=.25)
    for k, n in (("s", 4), ("n", 4), ("e", 6), ("w", 6)):
        w = A[k]
        for i in range(n + 1): u = .22 + (w.L - .44) * i / n; w.b("STUCCO", u - .17, u + .17, Y_SKIRT, H_GYM - 1.25, 0, .13, CREAM_D, top=False)
    for u in (4.9, 17.4): downspout(A["e"], u, H_GYM - 1.2, .19)
    OBJ = "Glencoe_Roof"
    for x, z, k in ((871.6, -691.6, "box"), (871.6, -679.4, "box"), (872.8, -681.6, "dome"), (864.9, -691.0, "pipe"), (879.2, -690.6, "pipe")): vent(x, z, H_GYM - .25, k)
    OBJ = "Glencoe_Building"; s = dem((LINK[0] + LINK[1]) / 2, LINK[3]) + .14
    shed(LINK, H_LINK, "ns", {"s": lambda w: [door(w, .75, 2.65, s, s + 2.30)], "n": lambda w: [door(w, .75, 2.65, dem(882, LINK[2]) + .12, dem(882, LINK[2]) + 2.42)]})
    x0, x1, z0, z1 = PLAY; top = H_PLAY
    if not BRIEF_ADDITIONS: shed(PLAY, top, "nsw"); return
    # --- open covered play bay: columns, painted ball wall, hopscotch, a bench
    OBJ = "Glencoe_Building"; box("PAINT", ((x0 + x1) / 2, top - .20, (z0 + z1) / 2), (x1 - x0, .44, z1 - z0), GREEN, skip="te"); T("PAINT", [(x0, top - .42, z0), (x1, top - .42, z0), (x1, top - .42, z1), (x0, top - .42, z1)], SASH, -UP)
    OBJ = "Glencoe_Roof"; T("MEMBRANE", [(x0, top + .02, z1), (x1, top + .02, z1), (x1, top + .02, z0), (x0, top + .02, z0)], WHITE, UP); OBJ = "Glencoe_Building"; n = 5
    for i in range(n + 1): z = z0 + .25 + (z1 - z0 - .5) * i / n; y = dem(x0, z); box("STUCCO", (x0 + .22, (Y_SKIRT + top - .42) / 2, z), (.38, top - .42 - Y_SKIRT, .38), CREAM, skip="bt"); box("PAINT", (x0 + .22, y + .62, z), (.42, .12, .42), CRIMSON, skip="b"); mark("PROP", (x0 + .22, (y + top) / 2, z), None, (.40, top - y, .40))
    for i in range(n):                                  # lamps under the soffit
        OBJ = "Glencoe_Signage"; z = z0 + 2.1 + 3.6 * i; E("white", [(x0 + 2.2, top - .435, z - .6), (x0 + 2.45, top - .435, z - .6), (x0 + 2.45, top - .435, z + .6), (x0 + 2.2, top - .435, z + .6)], -UP)
    w = Wall((x1, z0), (x1, z1)); OBJ = "Glencoe_Signage"; u = 1.0
    for k in range(2): y = max(dem(*w.xz(u + t)) for t in (0, 7.2)) + .15; S("PLAYWALL", w.r(u, u + 7.2, y, y + 2.55, .14)); u += 8.6
    OBJ = "Glencoe_Site"; drape("SLAB", x0 - .3, x1, z0, z1, 2, 6, .09, CONCRETE); OBJ = "Glencoe_Signage"; drape("HOPSCOTCH", x0 + 1.5, x0 + 2.8, z0 + 6.4, z0 + 10.1, 1, 3, .105); OBJ = "Glencoe_Site"


# ------------------------------------------------------------------------------------------------ school grounds
def drape(name, x0, x1, z0, z1, nx, nz, lift, col=WHITE, h=None):
    """Surface laid on the ground. h: a height function instead of DEM + lift. name: a band, or a picture read from the west."""
    h = h or (lambda x, z: dem(x, z) + lift)
    for i in range(nx):
        for j in range(nz):
            a, b, c, d = x0 + (x1 - x0) * i / nx, x0 + (x1 - x0) * (i + 1) / nx, z0 + (z1 - z0) * j / nz, z0 + (z1 - z0) * (j + 1) / nz; P = lambda x, z: V(x, h(x, z), z)
            if name in REGIONS: S(name, [P(a, c), P(a, d), P(b, d), P(b, c)], col, (j / nz, i / nx, (j + 1) / nz, (i + 1) / nx))
            else:
                for q in ((P(a, d), P(b, d), P(b, c)), (P(a, d), P(b, c), P(a, c))): T(name, q, col, UP, (1, 0, 0))


PLAZA_X = 926.40


def plaza_h(x, z):
    """The walk from the sidewalk to the doors, without a step."""
    t = min(1.0, max(0.0, (x - XP) / (PLAZA_X - XP))); return (F1 - .01) * (1 - t) + (walk(PLAZA_X, z) + .01) * t


def rail(pts, col, h=.92, r=.024, mid=True):
    """Pipe handrail through ground points."""
    P = [V(*p) for p in pts]
    for p in P: tube("PAINT", p - UP * .15, p + UP * h, r, r, 5, col)
    for a, b in zip(P, P[1:]): tube("PAINT", a + UP * h, b + UP * h, r, r, 5, col); tube("PAINT", a + UP * h * .5, b + UP * h * .5, r * .8, r * .8, 4, col) if mid else None


def leafy(x, z, r, h, col, y=None, flowers=None, trunk=0.0, n=6):
    """Shrub: a lumpy crown over a short trunk, in the leaf texture."""
    y = dem(x, z) - .05 if y is None else y; lo, hi = SHEETS["GL_RoofGround"][1]["LEAF"]; P, uv, cs = [], [], []; prof = ((.0, .72), (.30, 1.0), (.66, .90), (.90, .52)); b = y + (trunk if trunk > .6 else 0)
    for k, (t, q) in enumerate(prof):
        for i in range(n): a = 2 * math.pi * (i + .5 * (k % 2)) / n; rr = r * q * RNG.uniform(.84, 1.16); P.append((x + rr * math.cos(a), b + h * (t + RNG.uniform(-.04, .04)), z + rr * math.sin(a))); uv.append((abs(2 * i / n - 1) * r * .9, 1 - (hi - 4 - t * (hi - lo - 8)) / N)); cs.append(mul(col, .50 + .62 * t))
    P.append((x, b + h, z)); uv.append((.5 * r, 1 - (lo + 4) / N)); cs.append(mul(col, 1.15)); fs = [(k * n + i, (k + 1) * n + i, (k + 1) * n + (i + 1) % n, k * n + (i + 1) % n) for k in range(3) for i in range(n)] + [(3 * n + i, 4 * n, 3 * n + (i + 1) % n) for i in range(n)]
    emit("GL_RoofGround", P, uv, cs, fs, True)
    if trunk > .6: [tube("LEAF", (x + .10 * i, y - .1, z), (x + .28 * i, b + h * .3, z + .1 * i), .05, .04, 4, srgb(92, 74, 58)) for i in (-1, 1)]
    for _ in range(flowers[1] if flowers else 0): a, t = RNG.uniform(0, 2 * math.pi), RNG.uniform(.15, .8); q = r * 1.0; c = V(x + q * math.cos(a), b + h * t, z + q * math.sin(a)); o = V(math.cos(a), .3, math.sin(a)); tube("PAINT", c - o * .03, c + o * .06, .075, 0, 4, flowers[0])


def bulbs(x, z, col, y):
    """A clump of daffodils or tulips."""
    for i in range(5): a = RNG.uniform(0, 6.28); d = V(math.cos(a), 0, math.sin(a)); s = np.cross(d, UP) * .025; p = V(x, y, z) + d * .05; q = p + d * RNG.uniform(.08, .2) + UP * RNG.uniform(.26, .42); T("LEAF", [p - s, p + s, q], LEAF, d + UP * .2); T("LEAF", [p - s, p + s, q], LEAF, -d - UP * .2)
    for i in range(2): a = RNG.uniform(0, 6.28); c = V(x + .11 * math.cos(a), y + RNG.uniform(.30, .44), z + .11 * math.sin(a)); tube("PAINT", c - UP * .05 + V(0, 0, .03), c + V(0, .01, .07), .025, .062, 3, col, cap=True)


def hoop(x, z, sgn):
    """Steel post set back from the court, backboard, rim. sgn: the way the basket faces along z."""
    global OBJ
    y = dem(x, z) + .07; b = z - sgn * 1.05; OBJ = "Glencoe_Site"; tube("STEEL", (x, y - .3, b), (x, y + 2.95, b), .075, .065, 6, GALV); tube("STEEL", (x, y + 2.95, b), (x, y + 3.25, z - sgn * .12), .055, .05, 6, GALV); box("STEEL", (x, y + 3.35, z - sgn * .09), (1.82, 1.06, .04), GALV, skip="s" if sgn > 0 else "n")
    OBJ = "Glencoe_Signage"; d = z - sgn * .065; S("BACKBOARD", [(x - .91 * sgn, y + 2.82, d), (x + .91 * sgn, y + 2.82, d), (x + .91 * sgn, y + 3.88, d), (x - .91 * sgn, y + 3.88, d)]); OBJ = "Glencoe_Site"; c = V(x, y + 3.05, z + sgn * .28); R = lambda i, r: c + V(r * math.cos(math.pi * i / 4), 0, r * math.sin(math.pi * i / 4))
    for i in range(8): tube("PAINT", R(i, .23), R(i + 1, .23), .014, .014, 3, srgb(226, 92, 32))
    for i in range(0, 8, 2): tube("STEEL", R(i, .23), R(i + 1, .13) - UP * .40, .008, .008, 3, GALV)         # chain net
    mark("POLE", (x, y, b), None, (.24, 3.3, .24))


def bicycle(x, z, y, yaw, col):
    """Parked bicycle, front wheel towards -x before yaw."""
    R = rot_y(yaw); P = lambda a, b, c=0.0: V(x, y, z) + R @ V(a, b, c)
    for cx in (-.52, .52):
        for i in range(8):
            a, b = math.pi * i / 4, math.pi * (i + 1) / 4; q = [P(cx + r * math.cos(t), .33 + r * math.sin(t)) for r, t in ((.28, a), (.34, a), (.34, b), (.28, b))]
            for s in (1, -1): T("PAINT", [v + R @ V(0, 0, .012 * s) for v in q], TIRE, R @ V(0, 0, s))
    for a, b, r in (((-.36, .74), (-.52, .33), .016), ((-.36, .74), (.20, .78), .018), ((-.34, .66), (.05, .30), .018), ((.05, .30), (.22, .86), .016), ((.05, .30), (.52, .33), .014), ((.20, .74), (.52, .33), .012), ((-.36, .74), (-.33, .95), .014)): tube("PAINT", P(*a), P(*b), r, r, 3, col)
    box("PAINT", P(.22, .90), (.24, .05, .12), TIRE, yaw, skip=""); box("PAINT", P(-.33, .97), (.05, .04, .48), TIRE, yaw, skip="")


def canopy(x0, x1, z0, z1, h, fall, col):
    """Small steel shelter with a red ribbed roof falling to the east, as on the ortho."""
    y = max(dem(x, z) for x in (x0, x1) for z in (z0, z1)) + h
    for zz in (z0 + .35, z1 - .35):
        for x, t in ((x0 + .3, 0), (x1 - .3, fall)): tube("STEEL", (x, dem(x, zz) - .3, zz), (x, y - t - .02, zz), .05, .05, 6, GALV); mark("POLE", (x, dem(x, zz), zz), None, (.20, h, .20))
        tube("STEEL", (x0 + .1, y - .04, zz), (x1 - .1, y - fall - .04, zz), .045, .045, 4, GALV)
    a, b, c, d = V(x0, y, z0), V(x0, y, z1), V(x1, y - fall, z1), V(x1, y - fall, z0); T("RIB", [a + UP * .08, b + UP * .08, c + UP * .08, d + UP * .08], col, UP, (0, 0, 1)); T("RIB", [a, b, c, d], mul(col, .45), -UP, (0, 0, 1))
    for p, q, o in ((a, b, (-1, 0, 0)), (b, c, (0, 0, 1)), (c, d, (1, 0, 0)), (d, a, (0, 0, -1))): T("PAINT", [p - UP * .06, q - UP * .06, q + UP * .09, p + UP * .09], mul(col, .85), o)
    return y


FLAGPOLE, SIGN = (899.00, -673.10), (896.00, 902.65, -670.20)
COURT = (852.40, 863.60, -767.50, -744.70)
SHELTER, KIOSK = (916.75, 920.60, -779.90, -773.00), (859.20, 862.95, -672.55, -669.95)


def build_site():
    global OBJ
    OBJ = "Glencoe_Site"; drape("SLAB", XP, PLAZA_X, ZP1 - .15, ZP0 + .15, 4, 2, 0, CONCRETE, plaza_h); drape("SLAB", 919.60, 922.60, -766.0, ZP1 - .15, 1, 6, .10, CONCRETE)
    drape("SLAB", 880.75, 882.95, LINK[3], -670.4, 1, 4, .08, CONCRETE)                         # path from Belmont to the link doors
    for z in (ZP0 + .10, ZP1 - .10, ZP1 - 2.0): rail([(x, plaza_h(x, z) if z > ZP1 - 1 else dem(x, z) + .1, z) for x in (923.2, 924.7, 926.2)], RAILRED)
    for x in (880.95, 882.75): rail([(x, dem(x, z) + .08, z) for z in (-688.6, -686.6, -684.6)], BLACK)
    w = Wall((918.6, -718.4), (918.6, ZP0 + .6)); wood = srgb(134, 92, 70)                      # stained picket fence left of the entrance
    for s in (1, -1): T("RIB", [w.p(0, dem(918.6, -718.4) - .1, .02 * s), w.p(w.L, dem(918.6, ZP0) - .1, .02 * s), w.p(w.L, dem(918.6, ZP0) + 1.15, .02 * s), w.p(0, dem(918.6, -718.4) + 1.15, .02 * s)], wood, w.n * s, w.u)
    for v in (.30, .95): tube("PAINT", w.p(0, dem(918.6, -718.4) + v, -.05), w.p(w.L, dem(918.6, ZP0) + v, -.05), .04, .04, 4, mul(wood, .7))
    # --- monument sign on the Belmont lawn: cast concrete, engraved and painted letters over the class mosaic
    x0, x1, z = SIGN; y = max(dem(x0, z), dem(x1, z)); w = Wall((x0, z), (x1, z)); t = .30; top = y + 1.42; w.b("CONC", 0, w.L, top - .50, top, -t, 0, CONCRETE, bottom=True); wb = Wall((x1, z - t), (x0, z - t)); wb.q("CONC", 0, wb.L, y - .8, top, 0, CONCRETE)
    for a in (0, w.L - .24):
        w.b("CONC", a, a + .24, y - .8, top - .50, -t, -.02, CONCRETE, top=False)
        for k in range(3): w.b("CONC", a + .035 + .07 * k, a + .065 + .07 * k, y - .2, top - .52, -.02, .005, CONCRETE, top=False)
    w.q("CONC", .24, w.L - .24, y - .8, y - .03, -.05, mul(CONCRETE, .8)); OBJ = "Glencoe_Signage"; S("MOSAIC", w.r(.24, w.L - .24, y - .03, top - .50, -.05)); S("HEADER", w.r(.02, w.L - .02, top - .49, top - .005, .012)); mark("PROP", ((x0 + x1) / 2, y + .3, z - t / 2), None, (w.L, 2.3, t + .05))
    OBJ = "Glencoe_Site"
    for i in range(13): x = x0 + .30 + i * .50 + RNG.uniform(-.1, .1); zz = z + RNG.uniform(.18, .50); bulbs(x, zz, TULIP if i % 5 == 1 else DAFFODIL, dem(x, zz))
    # --- flagpole with the flag, halyard cleat
    x, z = FLAGPOLE; y = dem(x, z); h = 11.5; tube("PAINT", (x, y - .5, z), (x, y + .28, z), .24, .22, 8, CONCRETE, cap=True); tube("PAINT", (x, y + .2, z), (x, y + h, z), .105, .05, 8, SASH); tube("METAL", (x, y + h, z), (x, y + h + .18, z), .09, .03, 6, srgb(214, 176, 80), cap=True); tube("PAINT", (x + .09, y + 1.2, z + .09), (x + .05, y + h - .2, z + .05), .008, .008, 3, SASH)
    mark("POLE", (x, y, z), None, (.30, h, .30)); OBJ = "Glencoe_Signage"; n = 7; L, H = 2.40, 1.45; P = lambda i, v: V(x + .07 + L * i / n * .96, y + h - .35 - H + H * v - .10 * (i / n) ** 2, z + .16 * math.sin(i * 1.5) * (i / n) ** .6)
    for i in range(n): q = [P(i, 0), P(i + 1, 0), P(i + 1, 1), P(i, 1)]; S("FLAG", q, sub=(i / n, 0, (i + 1) / n, 1)); S("FLAG", [q[1], q[0], q[3], q[2]], sub=((i + 1) / n, 0, i / n, 1))
    # --- bicycle shelter beside the north-east corner, red kiosk on Belmont
    OBJ = "Glencoe_Site"; canopy(*SHELTER, 2.55, .35, REDROOF); drape("SLAB", SHELTER[0], SHELTER[1] + 1.2, SHELTER[2], SHELTER[3], 1, 2, .07, CONCRETE); cols = [srgb(190, 40, 44), srgb(40, 96, 170), srgb(60, 140, 90), srgb(226, 150, 40), srgb(130, 90, 160), srgb(70, 74, 80)]
    for i in range(6):
        z = SHELTER[2] + .75 + i * 1.06; x = SHELTER[1] - .55; y = dem(x, z) + .07; U = [(x - .38, y, z), (x - .38, y + .84, z), (x + .38, y + .84, z), (x + .38, y, z)]; [tube("STEEL", a, b, .026, .026, 5, GALV) for a, b in zip(U, U[1:])]; mark("PROP", (x, y + .42, z), None, (.82, .84, .08))
        if i != 2: bicycle(x + .15, z + .20, y, math.pi + RNG.uniform(-.06, .06), cols[i])
    canopy(*KIOSK, 2.45, .25, REDROOF); x = (KIOSK[0] + KIOSK[1]) / 2; z = KIOSK[2] + .6; y = dem(x, z); box("RIB", (x, y + .46, z), (2.4, .07, .42), wood, skip=""); [box("CONC", (x + k, y + .18, z), (.22, .5, .36), CONCRETE) for k in (-.9, .9)]; mark("PROP", (x, y + .25, z), None, (2.4, .5, .42))
    for x0, x1, z0, z1, nx, nz in ((COURT[1], 878.4, -765.0, -735.0, 3, 5), (858.8, 873.0, -735.0, -702.0, 3, 6), (873.0, 878.3, -724.4, -702.0, 1, 4)): drape("SLAB", x0, x1, z0, z1, nx, nz, .06, mul(CONCRETE, .92))       # concrete yard behind the school
    # --- play yard: basketball court, concrete seating steps down to the field, two dumpsters
    OBJ = "Glencoe_Signage"; drape("COURT", *COURT, 3, 6, .07); xm = (COURT[0] + COURT[1]) / 2; hoop(xm, COURT[2] + 1.20, 1); hoop(xm, COURT[3] - 1.20, -1); OBJ = "Glencoe_Site"
    a, b, z0, z1 = 855.75, 858.70, -729.60, -708.60; st = (b - a) / 4; g = [dem(b, z0), dem(b, z1)]
    for i in range(4):                                  # four tiers following the slope
        x0, x1, h = a + i * st, a + (i + 1) * st, .16 + .30 * i; y0, y1 = g[0] + h, g[1] + h; T("CONC", [(x0, y0, z0), (x0, y1, z1), (x1, y1, z1), (x1, y0, z0)], CONCRETE, UP, (0, 0, 1)); T("CONC", [(x0, y0 - 1.0, z0), (x0, y1 - 1.0, z1), (x0, y1, z1), (x0, y0, z0)], mul(CONCRETE, .92), (-1, 0, 0), (0, 0, 1))
        for zz, y, o in ((z0, y0, -1), (z1, y1, 1)): T("CONC", [(x0, y - 1.6, zz), (x1, y - 1.6, zz), (x1, y, zz), (x0, y, zz)], mul(CONCRETE, .95), (0, 0, o))
        slab(((x0 + x1) / 2, y0, z0), ((x0 + x1) / 2, y1, z1), (1, 0, 0), st, .6)
    T("CONC", [(b, g[0] - .6, z0), (b, g[1] - .6, z1), (b, g[1] + 1.06, z1), (b, g[0] + 1.06, z0)], mul(CONCRETE, .92), (1, 0, 0), (0, 0, 1))
    for x, z, yaw in ((876.0, -706.9, .45), (877.3, -708.5, .45)): y = dem(x, z); box("RIB", (x, y + .62, z), (1.75, 1.05, 1.1), srgb(38, 70, 54), yaw); box("PAINT", (x, y + 1.18, z), (1.82, .09, 1.18), BLACK, yaw); mark("PROP", (x, y + .6, z), rot_y(yaw), (1.8, 1.2, 1.15))
    # --- foundation planting: the 2012 photograph on Belmont, the 2006 photograph at the entrance
    for x, z, r, h, c, f, t in ((884.1, -680.7, .75, 3.6, LEAF, None, 0), (886.6, -680.6, .95, 1.5, LEAF_R, None, .5), (888.6, -680.6, .90, 1.6, LEAF_Y, None, .5), (890.9, -680.4, 1.25, 2.0, LEAF, (CAMELLIA, 20), .9), (895.3, -680.4, 1.30, 2.1, LEAF, (CAMELLIA, 20), .9), (899.0, -680.7, .8, 1.0, LEAF_Y, None, .4), (902.4, -680.7, .8, 1.0, LEAF_R, None, .4), (906.3, -680.6, .9, 1.2, LEAF, None, .3), (910.6, -680.6, .95, 1.3, LEAF_Y, None, .3),
                                   (917.0, -735.0, .85, 2.0, LEAF, None, 0), (917.3, -736.8, 1.05, 2.1, LEAF, None, 0), (917.0, -741.5, .9, 1.1, LEAF_R, None, .2), (917.0, -747.5, .95, 1.2, LEAF, None, .2), (917.0, -754.0, .9, 1.2, LEAF_Y, None, .2), (917.0, -761.5, .95, 1.3, LEAF, None, .2), (916.9, -721.8, .9, 1.7, LEAF_Y, None, .3), (917.0, -711.0, .9, 1.2, LEAF, None, .2), (917.0, -703.5, .9, 1.1, LEAF_R, None, .2), (917.0, -695.0, .9, 1.1, LEAF, None, .2)): leafy(x, z, r, h, c, None, f, t)


# ------------------------------------------------------------------------------------------------ colliders
def colliders():
    lo = Y_SKIRT; t = YE - .15; xs = XP - RECESS
    block(XW, XWE, Z_SN, Z_S, lo, t); block(XW, XWE, Z_N, Z_NS, lo, t); block(XC, XB, Z_CN, Z_CS, lo, YEC - .15); block(XB - JOG, XB, Z_JN, Z_CN, lo, YEC - .15); block(XB - JOG, XB, Z_CS, Z_JS, lo, YEC - .15)
    block(XB, XE, Z_SN, ZP0, lo, t); block(XWE - .5, XE, Z_SE, Z_SN, lo, t); block(XB, XE, ZP1, Z_NS, lo, t); block(XWE - .5, XE, Z_NE, Z_NS, lo, t); block(XB, xs, ZP1, ZP0, lo, t)
    zc = ZPC; r = ARCH_R; block(xs, XP, ZP0 - (PC - r), ZP0, lo, t); block(xs, XP, ZP1, ZP1 + (PC - r), lo, t); block(xs, XP, zc - r, zc + r, ARCH_Y + r * .7, t)     # jambs and head of the entrance arch
    for R, h in ((ANNEX_N, H_ANNEX), (ANNEX_S, H_ANNEX), (KITCHEN, H_KITCH), (PANTRY, H_KITCH - .45), (GYM, H_GYM), (LINK, H_LINK), *((LOWS[k], H_KITCH) for k in LOWS), ((875.52, PANTRY[0], -720.63, Z_CS), F1 + 2.5)): block(*R, lo, h - .30); block(*R, h - .55, h - .30, "FLOOR")
    block(*PLAY, H_PLAY - .44, H_PLAY + .02, "BOX" if BRIEF_ADDITIONS else "FLOOR"); block(*PLAY, H_PLAY - .2, H_PLAY + .02, "FLOOR")
    if not BRIEF_ADDITIONS: block(*PLAY, lo, H_PLAY - .3)
    # --- the flat core and the main tile slopes, for crews on the roof
    D = dict(zip(NAMES, DECK)); f = lambda a, b, p, q: block(a, b, p, q, Y_DECK - .25, Y_DECK, "FLOOR"); f(D["S"][0], D["SE"][0], D["SWn"][2], D["S"][2]); f(D["S"][0], D["SE"][0], D["N"][2], D["NWs"][2]); f(D["BN"][0], D["E"][0], D["NEs"][2], D["E"][2]); f(D["CW"][0], D["BN"][0], D["CN"][2], D["CS"][2])
    for i, n in enumerate(NAMES):
        if n in ("SEs", "NEs", "E"): continue
        a, b = DECK[i], DECK[(i + 1) % len(NAMES)]; m = (a + b) / 2; run = RUN_C if n in ("CN", "CW", "CS") else RUN; slab(at(m + W[n].n * run, YT - run * PITCH), at(m, YT), W[n].u, float(np.linalg.norm(b - a)))
    for s in (1, -1): a = ZPC + s * RUN; b = D["E"][2] if s > 0 else D["NEs"][2]; m = (a + b) / 2; slab((XE + OH, YE, m), (D["E"][0], YT, m), (0, 0, 1), abs(b - a))
    # --- entrance: level porch, then the walk out to the sidewalk; play bay floor
    block(xs, XP + .02, zc - r, zc + r, F1 - .30, F1, "FLOOR"); slab((XP, F1 - .01, zc), (PLAZA_X, plaza_h(PLAZA_X, zc), zc), (0, 0, 1), W_P.L + .3)
    for z in (ZP0 + .10, ZP1 - .10, ZP1 - 2.0): mark("PROP", (924.7, plaza_h(924.7, z) + .46, z), None, (3.05, .92, .08))
    for x in (880.95, 882.75): mark("PROP", (x, dem(x, -686.6) + .5, -686.6), None, (.08, 1.0, 4.05))
    mark("PROP", (918.6, dem(918.6, -721) + .55, (-718.4 + ZP0 + .6) / 2), None, (.10, 1.3, abs(ZP0 + .6 + 718.4)))


def build():
    build_block(); build_pavilion(); build_annexes(); build_gym(); build_roof(); build_site(); colliders(); clean(); return check_geometry()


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
        for n in names:                                 # "file.ttc#5" picks a face out of a collection
            n, _, face = n.partition("#")
            for r in ("/System/Library/Fonts/Supplemental", "/System/Library/Fonts", "/usr/share/fonts/truetype/dejavu", "C:/Windows/Fonts"):
                if (Path(r) / n).exists() and s.load(Path(r) / n, int(face or 0)): return
        raise FileNotFoundError(f"none of the fonts {names} is installed with TrueType outlines")

    def load(s, p, idx):
        b = s.b = p.read_bytes(); o = 0
        if b[:4] == b"ttcf": n = struct.unpack(">I", b[8:12])[0]; o = struct.unpack(f">{n}I", b[12:12 + 4 * n])[min(idx, n - 1)]
        s.t = {b[o + 12 + 16 * i:o + 16 + 16 * i].decode("latin1"): struct.unpack(">I", b[o + 20 + 16 * i:o + 24 + 16 * i])[0] for i in range(struct.unpack(">H", b[o + 4:o + 6])[0])}
        if "glyf" not in s.t: return False
        s.em, s.long = s.u("H", s.t["head"] + 18), s.u("h", s.t["head"] + 50); s.nh = s.u("H", s.t["hhea"] + 34); c = s.t["cmap"]; s.map = {}
        for i in range(s.u("H", c + 2)):
            q = c + s.u("I", c + 8 + 8 * i)
            if s.u("H", q) == 4:
                n = s.u("H", q + 6) // 2; a = lambda k: struct.unpack(f">{n}H", b[q + 14 + 2 * n * k + (2 if k else 0):q + 14 + 2 * n * (k + 1) + (2 if k else 0)])
                for k, (e, st, dl, ro) in enumerate(zip(a(0), a(1), a(2), a(3))):
                    for ch in range(st, min(e, 0x2200) + 1):
                        g = (ch + dl) & 65535 if ro == 0 else s.u("H", q + 16 + 6 * n + 2 * k + ro + 2 * (ch - st))
                        s.map.setdefault(ch, g if ro == 0 or g == 0 else (g + dl) & 65535)
        return True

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


FONTS = {"slab": ["SuperClarendon.ttc#5", "Rockwell.ttc#2", "AmericanTypewriter.ttc", "Georgia Bold.ttf", "DejaVuSerif-Bold.ttf", "georgiab.ttf"], "sans": ["Arial Bold.ttf", "DejaVuSans-Bold.ttf", "arialbd.ttf"],
         "hand": ["Arial Rounded Bold.ttf", "Arial Bold.ttf", "DejaVuSans-Bold.ttf", "arialbd.ttf"], "serif": ["Georgia Bold.ttf", "DejaVuSerif-Bold.ttf", "georgiab.ttf"]}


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
        """Shaded round thing: globe, head, ball."""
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


# ------------------------------------------------------------------------------------------------ signage and picture sheet
def tesserae(s, seed, cell, grout=(112, 108, 102), x0=0, x1=None):
    """Turn the picture drawn so far into broken-tile mosaic: every shard takes one colour from under its middle."""
    g = np.random.default_rng(seed); H, W_ = s.ht, s.w; gh, gw = H // cell + 3, W_ // cell + 3; jy, jx = g.uniform(.12, .88, (gh, gw)), g.uniform(.12, .88, (gh, gw)); tone = g.uniform(.80, 1.18, (gh, gw))
    y, x = np.mgrid[0:H, 0:W_] + .5; cy, cx = (y / cell).astype(int) + 1, (x / cell).astype(int) + 1; d1, d2 = np.full((H, W_), 1e9), np.full((H, W_), 1e9); by, bx, bt = np.zeros((H, W_)), np.zeros((H, W_)), np.ones((H, W_))
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            q, p = np.clip(cy + dy, 0, gh - 1), np.clip(cx + dx, 0, gw - 1); py, px = (q - 1 + jy[q, p]) * cell, (p - 1 + jx[q, p]) * cell; d = np.hypot(y - py, x - px); m = d < d1
            d2 = np.where(m, d1, np.minimum(d2, d)); by, bx, bt, d1 = np.where(m, py, by), np.where(m, px, bx), np.where(m, tone[q, p], bt), np.where(m, d, d1)
    src = s.A.copy(); col = src[np.clip(by, 0, H - 1).astype(int), np.clip(bx, 0, W_ - 1).astype(int)] * bt[..., None]; j = np.clip(1.9 - (d2 - d1), 0, 1)[..., None]; k = slice(x0, x1)
    s.A[:, k] = np.clip(col * (1 - j) + np.array(grout) / 255 * j, 0, 1)[:, k]; s.H[:, k] = (.75 - .5 * j[..., 0])[:, k]; s.R[:, k] = (.18 + .65 * j[..., 0])[:, k]


def bricks(s, x0, x1, pal, seed, w=34, h=13):
    """Border of small rectangular tiles, as on the two date panels."""
    g = np.random.default_rng(seed); s.rect(x0, 0, x1 - x0, s.ht, (112, 108, 102), 0, .2); y = 2
    while y < s.ht:
        x = x0 + 2 - int(g.integers(0, w // 2))
        while x < x1: b = int(g.integers(w // 2, w + 6)); s.rect(max(x, x0 + 1), y, min(x + b, x1) - max(x, x0 + 1) - 2, h - 2, np.array(pal[int(g.integers(len(pal)))]) * g.uniform(.9, 1.06), 0, .8); x += b
        y += h


def tex_mosaic(s):
    """The class of 2004 mosaic: dated end panels, sun and hills, rippling sky, houses, trees, birds and leaves."""
    s.use("MOSAIC", (92, 124, 206)); W_, H = s.w, s.ht; y, x = np.mgrid[0:H, 0:W_]; g = np.random.default_rng(2004); wave = y / H + .055 * np.sin(x / 92) + .035 * np.sin(x / 37 + 1.3) + .05 * np.sin(x / 260)
    for lo, hi, c in ((-1, .13, (88, 112, 202)), (.13, .24, (92, 204, 206)), (.24, .33, (196, 224, 208)), (.33, .46, (104, 136, 216)), (.46, .54, (206, 222, 236)), (.54, .68, (74, 102, 190))): s.A[(wave >= lo) & (wave < hi)] = np.array(c) / 255
    hill = .74 + .06 * np.sin(x / 150 + .6) + .04 * np.sin(x / 61); s.A[y / H > hill] = np.array((136, 158, 84)) / 255; s.A[y / H > hill + .13] = np.array((98, 128, 62)) / 255; s.A[(y / H > .60 + .10 * np.sin(x / 120)) & (x < 620)] = np.array((178, 160, 136)) / 255; s.A[(np.abs(y / H - .42 - .06 * np.sin(x / 70)) < .05) & (x > 200) & (x < 420)] = np.array((222, 132, 56)) / 255
    P = lambda pts: fill((H, W_), [pts]); tesserae(s, 41, 14)
    star = [(252 + (36 if i % 2 == 0 else 19) * math.cos(math.pi * i / 12), 66 + (36 if i % 2 == 0 else 19) * math.sin(math.pi * i / 12)) for i in range(24)]; s.paint(P(star), (244, 150, 30), 0, .95)
    def house(a, b, w, h, c, r): s.paint(P([(a, b), (a + w, b), (a + w, b - h), (a + w / 2, b - h * 1.55), (a, b - h)]), c, 0, .95); s.paint(P([(a - 4, b - h), (a + w / 2, b - h * 1.62), (a + w + 4, b - h), (a + w / 2, b - h * 1.38)]), r, 0, 1); [s.rect(a + w * q, b - h * .8, w * .18, h * .26, (250, 236, 150), 0, .9) for q in (.16, .62)]; s.rect(a + w * .4, b - h * .42, w * .22, h * .42, (96, 52, 40), 0, .9)
    for a, b, w, h, c, r in ((560, 236, 44, 46, (166, 130, 196), (110, 62, 60)), (742, 262, 52, 54, (198, 44, 40), (60, 40, 40)), (890, 250, 84, 62, (240, 160, 50), (190, 88, 32)), (1210, 262, 60, 38, (206, 98, 44), (150, 62, 34)), (1540, 262, 104, 78, (222, 230, 204), (186, 196, 170)), (1370, 270, 40, 40, (80, 120, 180), (60, 60, 80))): house(a, b, w, h, c, r)
    for a, b, r, c in ((392, 120, 24, (48, 74, 52)), (680, 190, 30, (128, 168, 72)), (812, 170, 34, (150, 184, 84)), (1152, 190, 32, (186, 196, 110)), (1470, 200, 24, (88, 138, 70)), (1740, 190, 26, (104, 150, 74))): s.rect(a - 5, b, 10, 64, (116, 62, 40), 0, .9); s.paint(s.disc(a, b, r, r * 1.15), c, 0, 1); [s.paint(s.disc(a + g.uniform(-r, r) * .6, b + g.uniform(-r, r) * .6, 4), (226, 96, 50), 0, 1) for _ in range(5)]
    for a, b, c in ((650, 50, (160, 76, 44)), (1180, 56, (110, 64, 48)), (1330, 90, (132, 76, 48)), (1640, 60, (60, 52, 50)), (1700, 130, (196, 90, 40))): s.paint(P([(a - 26, b - 12), (a - 4, b - 2), (a, b - 12), (a + 5, b - 2), (a + 26, b - 14), (a + 8, b + 9), (a, b + 20), (a - 8, b + 9)]), c, 0, 1)
    for i in range(20): a, b = 210 + 82 * i + g.uniform(-20, 20), g.uniform(20, 130); c = ((226, 110, 40), (206, 60, 40), (120, 176, 60), (240, 190, 60))[i % 4]; s.paint(P([(a, b - 13), (a + 9, b - 3), (a + 6, b + 9), (a, b + 15), (a - 6, b + 9), (a - 9, b - 3)]), c, 0, 1)
    for a, b in ((700, 60), (1410, 130)): s.paint(P([(a, b - 30), (a + 18, b - 2), (a, b + 34), (a - 18, b - 2)]), (206, 52, 50), 0, 1)
    yel = ((238, 214, 92), (232, 200, 70), (246, 232, 168), (240, 238, 226), (238, 214, 92)); bricks(s, 0, 176, yel, 5); bricks(s, W_ - 250, W_, yel, 6)
    for a, w, txt, c in ((10, 150, "1924", (120, 176, 206)), (W_ - 236, 222, "2004", (62, 96, 196))):
        s.rect(a, 134, w, 92, (236, 234, 222), 0, .8); sub = s.A.copy(); tesserae(s, 12, 18, x0=a, x1=a + w); s.A[:134], s.A[226:] = sub[:134], sub[226:]; s.paint(s.text("hand", txt, a + 6, 142, w - 12, 76, .0, False), c, 0, 1)
        for k in range(a, a + w - 30, 44): s.rect(k, 124, 36, 8, (40, 36, 48), 0, .8); s.rect(k + 8, 228, 36, 8, (40, 36, 48), 0, .8)
    for i, words in enumerate((("MURAL", "CREATED", "BY"), ("GLENCOE",), ("CLASS", "OF", "2004"))):
        L = [14 + 9 * len(t) for t in words]; a = W_ - 125 - (sum(L) + 5 * (len(L) - 1)) / 2
        for t, l in zip(words, L): s.rect(a, 26 + 30 * i, l, 24, (230, 146, 36), 0, .9); s.paint(s.text("sans", t, a + 4, 31 + 30 * i, l - 8, 14), (96, 52, 20), 0, .6); a += l + 5
    for a in (W_ - 236, W_ - 44): s.rect(a, 30, 24, 56, (38, 120, 142), 0, .9)


def leafdoor(s, face, dark, lites):
    W_, H = s.w, s.ht; s.rect(0, 0, W_, H, face, 0, .6); s.grain(.07, 8)
    for a, b, w, h in lites: s.rect(a - 8, b - 8, w + 16, h + 16, dark, 0, .35); s.rect(a, b, w, h, (38, 46, 50), .06, .3); s.R[b:b + h, a:a + w] = .10; s.line(a + w * .2, b + h * .85, a + w * .75, b + h * .15, 7, (86, 100, 106), .05)
    s.rect(18, H - 84, W_ - 36, 66, (150, 152, 150), 0, .7); s.rect(0, H - 8, W_, 8, (60, 60, 60), 0, .3)


def tex_signage():
    s = Sheet(SREG); tex_mosaic(s)
    # --- header beam of the monument: weathered concrete, letters cut in and painted brick red
    s.use("HEADER", (168, 160, 144)); n = s.grain(.5, 11); pit = noise(s.ht, s.w, .5, 6.1, .2, 14, 60, seed=12); s.A[:] *= (1 - .35 * np.clip((pit - .74) * 6, 0, 1))[..., None]; yy = np.mgrid[0:s.ht, 0:s.w][0] / s.ht; st = noise(s.ht, s.w, 6, 3, 1.0, .5, seed=13); s.A[:] *= (1 - .34 * np.clip(st - .45, 0, 1) * (1 - yy) * 2.2)[..., None]; s.R[:] = .92; s.H[:] = .7 - .5 * np.clip((pit - .74) * 6, 0, 1) + .2 * n
    aspect = lambda t: (lambda A: np.divide(*(A.max(0) - A.min(0))))(np.concatenate(font("slab").outline(t, .09))); m = np.maximum.reduce([s.text("slab", t, a, 36, h * aspect(t), h, .09, False) for t, a, h in (("Glencoe", 64, 78), ("Elementary", 640, 101), ("School", 1500, 79))]); s.paint(m, (158, 90, 68), 0, .12); edge = np.clip(np.roll(m, -3, 0) - m, 0, 1); s.A[:] *= (1 - .45 * np.clip(m - np.roll(m, 3, 0), 0, 1))[..., None]; s.A[:] = np.clip(s.A * (1 + .25 * edge)[..., None], 0, 1)
    s.use("DOOR"); leafdoor(s, (166, 28, 54), (112, 16, 36), [(46, 60, 100, 128), (174, 60, 100, 128), (46, 204, 100, 128), (174, 204, 100, 128)]); [(s.rect(46, y, 228, 96, (120, 18, 40), 0, .3), s.rect(54, y + 8, 212, 80, (176, 32, 60), 0, .7)) for y in (386, 506)]; s.rect(30, 356, 260, 14, (196, 198, 200), 0, .95)
    s.use("STEELDOOR"); leafdoor(s, (50, 86, 76), (30, 54, 48), [(196, 70, 70, 200)]); s.rect(30, 374, 260, 18, (188, 190, 192), 0, .95)
    s.use("CLOCK", (168, 30, 56)); s.paint(s.disc(128, 128, 126), (206, 208, 200), .05, .9); s.paint(s.disc(128, 128, 112), (246, 246, 240), .30, .7); [s.line(128 + 88 * math.sin(a), 128 - 88 * math.cos(a), 128 + 104 * math.sin(a), 128 - 104 * math.cos(a), 7 if i % 3 == 0 else 3, (30, 32, 36)) for i, a in enumerate(2 * math.pi * k / 12 for k in range(12))]
    s.line(128, 128, 128 - 52, 128 - 30, 8, (24, 26, 30)); s.line(128, 128, 128 + 14, 128 - 86, 5, (24, 26, 30)); s.paint(s.disc(128, 128, 9), (24, 26, 30))
    s.use("FLAG", (246, 246, 244)); W_, H = s.w, s.ht; [s.rect(0, round(H * i / 13), W_, round(H / 13) + 1, (178, 34, 52)) for i in range(0, 13, 2)]; s.rect(0, 0, int(W_ * .40), round(H * 7 / 13), (44, 50, 102))
    for r in range(9):
        for c in range(6 - r % 2): a, b = W_ * .40 * (c * 2 + 1 + r % 2) / 12, H * 7 / 13 * (r + 1) / 10; s.paint(fill((H, W_), [[(a + (6.4 if i % 2 == 0 else 2.6) * math.sin(math.pi * i / 5), b - (6.4 if i % 2 == 0 else 2.6) * math.cos(math.pi * i / 5)) for i in range(10)]]), (250, 250, 248))
    s.R[:] = .85
    s.use("PLAQUE", (74, 60, 44)); s.rect(8, 8, s.w - 16, s.ht - 16, (96, 78, 54), 0, .7); s.rect(16, 16, s.w - 32, s.ht - 32, (62, 50, 38), 0, .4); [s.rect(160 - w / 2, y, w, 9, (134, 112, 76), 0, .9) for y, w in ((44, 180), (72, 220), (92, 200), (112, 216), (140, 120))]; s.R[:] = .40       # the photograph shows a plaque, too small to read
    s.use("NUMBER", (226, 208, 172)); s.paint(s.text("slab", "825", 24, 24, 272, 144), (44, 42, 40), 0, .9)
    s.use("BACKBOARD", (240, 242, 242)); W_, H = s.w, s.ht; [s.rect(*r, (206, 60, 40)) for r in ((0, 0, W_, 9), (0, H - 9, W_, 9), (0, 0, 9, H), (W_ - 9, 0, 9, H), (126, 112, 132, 9), (126, 210, 132, 9), (126, 112, 9, 106), (249, 112, 9, 106))]; s.grain(.05, 4)
    # --- basketball court, read from the west: length to the right
    s.use("COURT", (92, 92, 94)); W_, H = s.w, s.ht; f, m = noise(H, W_, 11.2, 22.8, .3, 12, seed=51), noise(H, W_, 11.2, 22.8, 1.4, .1, seed=52); s.A[:] *= (.78 + .24 * f + .20 * m)[..., None]; cr = noise(H, W_, 11.2, 22.8, 1.3, .15, 3, seed=53); s.A[np.abs(cr - .5) < .0035] *= .55; k = W_ / 22.8; white = (222, 222, 214); g = np.random.default_rng(3); L = lambda a, b, c, d: s.line(a * k, b * k, c * k, d * k, 3.4, white)
    for a, b, c, d in ((.5, .5, 22.3, .5), (.5, 10.7, 22.3, 10.7), (.5, .5, .5, 10.7), (22.3, .5, 22.3, 10.7), (11.4, .5, 11.4, 10.7)): L(a, b, c, d)
    for s0, sg in ((.5, 1), (22.3, -1)): L(s0, 3.8, s0 + sg * 5.2, 3.8); L(s0, 7.4, s0 + sg * 5.2, 7.4); L(s0 + sg * 5.2, 3.8, s0 + sg * 5.2, 7.4); [L(s0 + sg * (5.2 + 1.8 * math.cos(a)), 5.6 + 1.8 * math.sin(a), s0 + sg * (5.2 + 1.8 * math.cos(b)), 5.6 + 1.8 * math.sin(b)) for a, b in ((-math.pi / 2 + math.pi * i / 16, -math.pi / 2 + math.pi * (i + 1) / 16) for i in range(16))]
    [L(11.4 + 1.8 * math.cos(a), 5.6 + 1.8 * math.sin(a), 11.4 + 1.8 * math.cos(a + .2), 5.6 + 1.8 * math.sin(a + .2)) for a in np.arange(0, 6.3, .2)]; w = np.clip((noise(H, W_, 11.2, 22.8, .6, 1, seed=54) - .58) * 4, 0, .75)[..., None]; s.A[:] = s.A * (1 - w * (s.A > .6)) + .36 * w * (s.A > .6); s.R[:] = .93; s.H[:] = .5 + .5 * (f - .5)
    # --- painted ball wall in the play bay, hopscotch
    s.use("PLAYWALL", (226, 208, 172)); W_, H = s.w, s.ht; s.rect(0, 210, W_, 174, (66, 118, 150)); s.rect(0, 200, W_, 12, (244, 240, 226)); s.grain(.10, 31); [(s.paint(s.disc(x, 110, 66), c), s.paint(s.disc(x, 110, 44), (238, 234, 220)), s.paint(s.disc(x, 110, 22), c)) for x, c in ((180, (206, 70, 52)), (512, (240, 180, 50)), (844, (70, 136, 84)))]; s.R[:] = .8
    s.use("HOPSCOTCH", (172, 166, 154)); s.grain(.25, 32); x = 24
    for i, two in enumerate((0, 0, 1, 0, 1, 0, 1, 0)):
        c = ((206, 70, 52), (66, 118, 170), (240, 190, 60), (70, 136, 84))[i % 4]
        for y in ((36, 116) if two else (76,)): s.rect(x, y, 70, 72, (236, 234, 224)); s.rect(x + 5, y + 5, 60, 62, c)
        x += 74
    s.R[:] = .92
    for n, i in SWATCH.items():
        c = {"white": (250, 250, 246), "warm": (255, 222, 168), "amber": (255, 176, 80), "red": (236, 40, 40), "green": (40, 190, 90)}[n]; k = (slice(SW_Y, SW_Y + 64), slice(i * 64, i * 64 + 64)); s.a[k] = np.array(c) / 255; s.e[k] = np.array(c) / 255
    return np.clip(s.a, .004, 1), normal_from(s.h, 2.2), np.dstack([np.ones((N, N)), np.clip(s.r, .05, 1), np.zeros((N, N))]), np.clip(s.e, 0, 1)


# ------------------------------------------------------------------------------------------------ interior sheet
POSTER = [(214, 60, 48), (240, 186, 50), (60, 140, 90), (60, 104, 176), (236, 128, 46), (140, 90, 160), (244, 240, 226), (70, 170, 180)]


def classroom(s, g, v):
    """Back wall of a classroom, 8.8 x 3.3 m: board, paper displays, shelves of books, door, clock, tables in front."""
    W_, H = s.w, s.ht; wall = ((232, 222, 196), (214, 226, 222), (236, 226, 190), (226, 216, 208), (220, 228, 206), (232, 226, 214))[v]; em = .30; y = np.mgrid[0:H, 0:W_][0] / H; s.rect(0, 0, W_, H, wall, em); k = (1.08 - .30 * y)[..., None]; s.A[:] = np.clip(s.A * k, 0, 1); s.M[:] *= k; s.rect(0, H - 16, W_, 16, (92, 78, 66), .2)
    bx = (300, 90, 420, 250, 360, 130)[v]; c = ((244, 246, 244), (48, 84, 66))[v % 2]; s.rect(bx - 8, 92, 376, 136, (150, 112, 74), .3); s.rect(bx, 100, 360, 120, c, .48 if v % 2 == 0 else .26); ink = (50, 80, 150) if v % 2 == 0 else (226, 232, 222)
    for r in range(4): x = bx + 16; [(s.line(x + 26 * i, 118 + 24 * r, x + 26 * i + g.uniform(8, 22), 118 + 24 * r + g.uniform(-3, 3), 3, ink, .4)) for i in range(int(g.integers(5, 12)))]
    s.rect(bx - 8, 228, 376, 6, (126, 92, 60), .25); [s.rect(20 + i * 38, 66, 32, 18, POSTER[(i + v) % 8], .5) for i in range(26)]                           # letter strip above the board
    for a in (20, 720) if bx > 250 else (520, 790):
        w = 190 if a + 190 < W_ else W_ - a - 12; s.rect(a, 98, w, 128, POSTER[(v + a) % 6], .32); s.rect(a + 4, 102, w - 8, 120, np.array(POSTER[(v + a + 3) % 6]) * .8, .3)
        for i in range(w // 44):
            for r in range(3): s.rect(a + 10 + 44 * i + g.uniform(-2, 2), 108 + 38 * r, 34, 30, (246, 244, 236), .5); s.ball(a + 27 + 44 * i, 123 + 38 * r, 9, 9, POSTER[int(g.integers(8))], .5, 0, .8)
    a = (40, 560, 60, 690, 760, 600)[v]; s.rect(a, 250, 230, 100, (156, 112, 70), .3)
    for r in range(2):
        s.rect(a + 6, 256 + 46 * r, 218, 40, (84, 58, 40), .16); x = a + 8
        while x < a + 214: w = int(g.integers(5, 11)); h = int(g.integers(22, 36)); s.rect(x, 296 + 46 * r - h, w, h, POSTER[int(g.integers(8))], .36); x += w + 1
    d = (900, 20, 920, 24, 60, 930)[v]; s.rect(d - 6, 128, 90, 240, (238, 234, 224), .4); s.rect(d, 134, 78, 234, (150, 98, 60), .3); s.rect(d + 46, 156, 20, 70, (70, 90, 100), .3); s.paint(s.disc((640, 490, 860, 660, 740, 520)[v], 40, 17), (30, 32, 36), .3); s.paint(s.disc((640, 490, 860, 660, 740, 520)[v], 40, 14), (248, 248, 244), .6)
    for i in range(7):                                  # tables and chairs seen end on
        x = 70 + i * 138 + g.uniform(-14, 14); s.rect(x, 308, 92, 7, (206, 176, 128), .4); [s.line(x + q, 314, x + q, 366, 3, (110, 114, 118), .25) for q in (6, 86)]; c = ((60, 104, 176), (206, 70, 52), (60, 140, 90))[(i + v) % 3]; s.rect(x + 18, 284, 24, 22, c, .34); s.rect(x + 56, 286, 24, 20, c, .34)
    if v in (1, 4): s.rect(700, 20, 64, 40, (178, 34, 52), .35); s.rect(700, 20, 28, 20, (44, 50, 102), .35)


def tex_interior():
    s = Sheet(IREG); g = np.random.default_rng(1923); rows = SHEETS["GL_Interior"][1]
    for k, (h, hm, wm, _) in IBANDS.items():
        r = slice(*rows[k]); fine, mid = noise(h, N, hm, wm, .3, 6, seed=61 + h), noise(h, N, hm, wm, 1.3, .2, seed=62 + len(k)); y, x = np.mgrid[0:h, 0:N]
        if k == "FLOOR": t = ((x // 24 + y // 24) % 7 == 0); a = np.array([.56, .47, .36]) * (.86 + .22 * mid + .10 * fine)[..., None]; a[t] *= (.84, .90, 1.0); a[(x % 24 < 1) | (y % 24 < 1)] *= .82; e, ro = .20, .25
        elif k == "CEIL": a = np.array([.84, .83, .79]) * (.95 + .07 * mid)[..., None]; a[(x % 48 < 1) | (y % 48 < 1)] *= .80; lamp = (y % 96 > 34) & (y % 96 < 46) & (x % 144 > 20) & (x % 144 < 124); a[lamp] = (.99, .98, .93); e, ro = np.where(lamp, 1.0, .28)[..., None], .9
        else: a = np.array([.84, .80, .70]) * (.96 + .08 * mid)[..., None]; a[y > h - 8] *= .5; e, ro = .26, .85
        s.a[r] = a; s.e[r] = a * e; s.r[r] = ro; s.h[r] = .5 + .2 * (fine - .5)
    for v in range(6): s.use(f"CLASS{v}"); classroom(s, g, v)
    s.use("LOBBY", (232, 218, 186), .38); W_, H = s.w, s.ht; y = np.mgrid[0:H, 0:W_][0] / H; k = (1.05 - .25 * y)[..., None]; s.A[:] *= k; s.M[:] *= k                # stair hall with a trophy case and pupils' art
    s.rect(0, 232, W_, 8, (150, 60, 62), .3); s.rect(0, H - 14, W_, 14, (110, 60, 48), .2)
    s.paint(fill((H, W_), [[(300, H), (300, 150), *[(384 + 84 * math.cos(math.pi * (1 - i / 16)), 150 - 84 * math.sin(math.pi * (1 - i / 16))) for i in range(17)], (468, H)]]), (120, 104, 84), .25); [s.rect(304 + 7 * i, H - 22 - 20 * i, 160 - 14 * i, 7, (206, 186, 150), .45) for i in range(9)]; s.rect(352, 90, 64, 60, (250, 240, 206), .9)
    s.rect(40, 150, 210, 180, (126, 84, 52), .3); s.rect(50, 160, 190, 160, (214, 216, 200), .6)
    for r in range(3):
        s.rect(50, 208 + 52 * r, 190, 4, (120, 110, 90), .3); [(s.ball(72 + 36 * i, 190 + 52 * r, 9, 11, (236, 190, 70), .6, .4), s.rect(68 + 36 * i, 200 + 52 * r, 8, 8, (120, 80, 50), .4)) for i in range(5)]
    for i in range(6): x = 510 + 40 * i; [(s.rect(x, 110 + 52 * r, 34, 42, (246, 244, 236), .5), s.ball(x + 17, 131 + 52 * r, 11, 12, POSTER[int(g.integers(8))], .5, 0, .8)) for r in range(2)]
    s.paint(s.text("slab", "WELCOME", 516, 66, 226, 32), (150, 30, 54), .6)
    s.use("GYMWALL", (226, 200, 150), .40); s.rect(0, 240, s.w, 144, (176, 120, 70), .30); s.rect(0, 232, s.w, 8, (70, 110, 96), .4)
    s.use("BLIND", (222, 220, 210), .22); y = np.mgrid[0:s.ht, 0:s.w][0]; s.A[:] *= (.86 + .14 * ((y % 12) / 12))[..., None]; s.M[:] *= (.86 + .14 * ((y % 12) / 12))[..., None]; s.rect(0, s.ht - 12, s.w, 12, (186, 184, 174), .2); s.H[:] = (y % 12) / 12
    return np.clip(s.a, .004, 1), normal_from(s.h, 1.4), np.dstack([np.ones((N, N)), np.clip(s.r, .05, 1), np.zeros((N, N))]), np.clip(s.e, 0, 1)


# ------------------------------------------------------------------------------------------------ stucco, clay tile, trim and ground sheets
def ramp(t, *cols):
    """Blend through sRGB byte colours with t in 0..1."""
    C = np.array(cols, float) / 255; t = np.clip(t, 0, 1) * (len(C) - 1); i = np.minimum(t.astype(int), len(C) - 2); f = (t - i)[..., None]; return C[i] * (1 - f) + C[i + 1] * f


def tex_stucco():
    """Painted sand-float stucco, 5 x 5 m: trowel drift, fine grain, hairline cracks and faint rain streaks. Tinted by vertex colour."""
    fine, mid, big = noise(N, N, 5, 5, .2, 30, seed=71), noise(N, N, 5, 5, 1.1, .8, 20, seed=72), noise(N, N, 5, 5, 1.6, .15, seed=73); streak = noise(N, N, .9, 9, 1.2, .4, 9, seed=74); crack = np.clip(1 - np.abs(noise(N, N, 5, 5, 1.35, .25, 8, seed=75) - .5) / .0016, 0, 1) * (noise(N, N, 5, 5, 1.5, .2, seed=76) > .66)
    a = .90 + .07 * (fine - .5) + .07 * (mid - .5) + .04 * (big - .5) - .05 * np.clip((streak - .66) * 3, 0, 1) - .10 * crack; h = .50 * fine + .55 * mid - .5 * crack
    return np.dstack([a, a * .995, a * .98]), h, .88 + .08 * (fine - .5), np.zeros((N, N))


CLAY = ((112, 66, 58), (138, 76, 62), (166, 92, 72), (182, 108, 86), (192, 128, 106))


def tex_tile():
    """Sixteen columns and courses of two-piece barrel tile: round covers over shadowed pans, with the odd flashed plum-grey tile."""
    g = np.random.default_rng(1924); y, x = np.mgrid[0:N, 0:N] + .5; fx, c = np.modf(x / 128); fy, r = np.modf((N - y) / 128); c, r = c.astype(int), r.astype(int); u = np.abs(fx - .5) / .335; cover = u < 1; fine, mid = noise(N, N, 4.8, 6, .3, 20, seed=81), noise(N, N, 4.8, 6, 1.3, .25, seed=82)
    dome = np.sqrt(np.clip(1 - u * u, 0, 1)); pan = np.clip((u - 1) / .49, 0, 1); h = np.where(cover, .32 + .62 * dome + .16 * (1 - fy), .16 * (1 - pan) + .07 * (1 - fy)); r1, r2 = g.random((16, 16)), g.random((16, 16)); t1, t2 = np.where(cover, r1[r, c], r2[r, (c + (fx > .5)) % 16]), np.where(cover, r2[c, r], r1[c, r])
    a = ramp(.14 + .80 * t1 + .35 * (mid - .5), *CLAY) * (.88 + .22 * fine)[..., None]; a[t2 > .88] = a[t2 > .88] * .55 + np.array([.36, .28, .28]) * .45; lip = np.clip((fy - .93) / .05, 0, 1); a *= (np.where(cover, .62 + .42 * dome, .40 + .16 * pan) * (1 - .55 * lip))[..., None]; moss = np.clip((noise(N, N, 4.8, 6, 1.2, .5, seed=83) - .74) * 4, 0, 1) * (~cover); a = a * (1 - .5 * moss[..., None]) + np.array([.24, .27, .14]) * .5 * moss[..., None]
    return a, h - .25 * lip + .04 * fine, .74 + .10 * fine, np.zeros((N, N))


def trim_band(k, h, hm, wm):
    """albedo, height, roughness, metal for one trim band."""
    n = lambda b=1.0, lo=0, hi=1e9, s=0: noise(h, N, hm, wm, b, lo, hi, 100 + 17 * s + len(k) * 7 + ord(k[0])); fine, mid = n(.3, 20, s=1), n(1.2, .4, s=2); y, x = np.mgrid[0:h, 0:N]; one = np.ones((h, N))
    if k == "PAINT": a = .92 + .08 * mid + .04 * (fine - .5); return np.dstack([a] * 3), .5 + .1 * fine, .46 + .12 * mid, 0
    if k == "METAL": a = one * (.90 + .12 * mid); return np.dstack([a] * 3), .5 * one, .34 + .18 * mid, .70
    if k == "STEEL": a = one * (.90 + .14 * (mid - .3)); return np.dstack([a] * 3), .5 + .1 * fine, .44 + .16 * mid, .55
    if k == "BRICKSILL":                                # bricks on edge, 75 mm each
        g = np.random.default_rng(9); xs = x / N * 34; c = xs.astype(int); e = np.minimum(np.minimum(xs - c, 1 - xs + c) * N / 34 - 2.2, np.minimum(y, h - y) - 2); j = np.clip(1 - e / 1.5, 0, 1); a = ramp(.1 + .8 * g.random(34)[c] + .4 * (mid - .5), (112, 52, 40), (150, 70, 52), (178, 92, 66)) * (.84 + .3 * fine)[..., None]
        return a * (1 - j[..., None]) + np.array([.56, .52, .46]) * j[..., None], np.clip(e / 5, 0, 1) * .8 + .15 * fine, .80 + .1 * j, 0
    if k == "CONC": pit = np.clip((n(.1, 8, 30, 3) - .84) * 7, 0, 1); a = .74 + .14 * (mid - .5) + .10 * (fine - .5) - .22 * pit; return np.dstack([a, a * .985, a * .95]), .4 * fine + .3 * mid - .7 * pit, .92 * one, 0
    if k == "TERRACOTTA": spot = np.clip((n(.1, 25, s=3) - .72) * 5, 0, 1); a = .88 + .08 * (mid - .5) - .16 * spot + .05 * (fine - .5); return np.dstack([a, a * .985, a * .96]), .3 * fine + .2 * mid - .2 * spot, .58 + .2 * mid, 0        # speckled granite glaze
    if k == "RIB": w = .5 + .5 * np.cos(x / N * 2 * math.pi * 64); p = np.clip(w * 2.6 - .8, 0, 1); a = (.62 + .36 * p) * (.92 + .12 * mid); return np.dstack([a] * 3), p, .48 + .12 * mid, .05
    p = (y / h * 6) % 1; a = (.50 + .48 * p) * (.94 + .1 * mid); return np.dstack([a] * 3), p, .5 * one, .3                     # LOUVER


def ground_band(k, h, hm, wm):
    n = lambda b=1.0, lo=0, hi=1e9, s=0: noise(h, N, hm, wm, b, lo, hi, 300 + 13 * s + ord(k[0]) + len(k)); fine, mid = n(.25, 30, s=1), n(1.3, .3, s=2); y, x = np.mgrid[0:h, 0:N]; one = np.ones((h, N))
    if k == "MEMBRANE": d = np.clip((n(1.3, .15, 4, 3) - .55) * 3, 0, 1); lap = np.clip(1 - np.abs(x % 292.6 - 146) / 2, 0, 1); a = .73 - .08 * d * (.6 + .6 * fine) - .10 * lap + .04 * (fine - .5); return np.dstack([a * .985, a, a * 1.005]), .2 * fine + .5 * lap - .2 * d, .62 + .25 * d, 0       # pale single ply, ponding marks
    if k == "ASPHALT": a = .30 + .14 * (fine - .5) + .07 * (mid - .5); return np.dstack([a, a, a * 1.02]), fine, .95 * one, 0
    if k == "SLAB": g = np.maximum(np.clip(1 - (np.minimum(x % 256, 256 - x % 256) - 1.5) / 1.5, 0, 1), np.clip(1 - (np.minimum(y % (h / 2), h / 2 - y % (h / 2)) - 1.5) / 1.5, 0, 1)); a = (.72 + .12 * (mid - .5) + .14 * (fine - .5)) * (1 - .42 * g); return np.dstack([a, a * .985, a * .95]), .4 * fine + .3 * mid - .9 * g, .90 - .06 * mid, 0
    g = np.random.default_rng(77); a, z, hue = np.full((h, N), .16), np.zeros((h, N)), np.full((h, N), .5)                     # LEAF: overlapping leaves, lit from above
    for i in range(5200):
        cy, cx, t, r, v, q = g.uniform(0, h), g.uniform(0, N), g.uniform(0, math.pi), g.uniform(7, 15), g.uniform(.42, 1.0), g.random(); m = int(r * 1.2) + 1; iy, ix = np.mgrid[int(cy) - m:int(cy) + m + 1, int(cx) - m:int(cx) + m + 1]; u, w = ((ix - cx) * math.cos(t) + (iy - cy) * math.sin(t)) / r, (-(ix - cx) * math.sin(t) + (iy - cy) * math.cos(t)) / (r * .46); k2 = u * u + w * w < 1; bulge = np.sqrt(np.clip(1 - u * u - w * w, 0, 1)); yy, xx = iy[k2] % h, ix[k2] % N; top = .3 + .7 * i / 5200
        a[yy, xx] = (v * (.72 + .28 * bulge) * np.where(np.abs(w) < .12, .85, 1))[k2] * (.55 + .45 * top); z[yy, xx] = (top + .3 * bulge)[k2]; hue[yy, xx] = q
    return np.dstack([a * (.86 + .28 * hue), a, a * (.90 - .20 * hue)]) * 1.05, z, .62 * one, 0


def sheet(mat, fn, ks):
    al, nr, om = np.zeros((N, N, 3)), np.zeros((N, N, 3)), np.ones((N, N, 3)); bands, rows = SHEETS[mat]
    for k, (h, hm, wm, _) in bands.items():
        r = slice(*rows[k]); t = fn(k, h, hm, wm); al[r] = np.clip(t[0], .004, 1); nr[r] = normal_from(t[1], ks.get(k, 1.6)); om[r, :, 0] = np.clip(.72 + .5 * blur(t[1], 2), .6, 1); om[r, :, 1] = np.clip(t[2], .05, 1); om[r, :, 2] = t[3]
    return al, nr, om


def textures():
    """Material -> (albedo, normal, ORM[, emission]), every sheet 2048 x 2048."""
    full = lambda t, k: (np.clip(t[0], .004, 1), normal_from(t[1], k), np.dstack([np.clip(.66 + .42 * blur(t[1], 3), .5, 1), np.clip(t[2], .05, 1), t[3]]))
    return {"GL_Stucco": full(tex_stucco(), 1.5), "GL_ClayTile": full(tex_tile(), 12.0), "GL_Trim": sheet("GL_Trim", trim_band, {"PAINT": .4, "STEEL": .5, "METAL": .4, "BRICKSILL": 3.0, "RIB": 7.0, "LOUVER": 4.0}),
            "GL_RoofGround": sheet("GL_RoofGround", ground_band, {"LEAF": 2.2}), "GL_Interior": tex_interior(), "GL_Signage": tex_signage()}


# ------------------------------------------------------------------------------------------------ Blender: materials, objects, export
def load_img(tmp, name, a, data):
    """Write the PNG to disk, load it, reload it from disk, then pack: generated buffers can embed black in 5.3."""
    p = tmp / f"{name}.png"; write_png(p, a); im = bpy.data.images.load(str(p)); im.name = name; im.colorspace_settings.name = "Non-Color" if data else "sRGB"; im.reload(); im.pack(); return im


GLASS = {"GL_Glass": ((.050, .064, .070), .40, .05)}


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
        if len(t) > 3: L(node(load_img(tmp, name + "_emission", t[3], False)), bs.inputs["Emission Color"]); bs.inputs["Emission Strength"].default_value = 1.6 if name == "GL_Signage" else .9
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
MARKERS = "GlencoeSchool_Markers"
OBJECTS = ("Glencoe_Building", "Glencoe_Roof", "Glencoe_Signage", "Glencoe_Interior", "Glencoe_Site")
KINDS = {"BOX_": 20, "FLOOR_": 20, "PROP_": 12, "POLE_": 8}       # least number of each marker


def check_geometry():
    """Everything that can be proved without Blender. Returns the triangle count."""
    tris, stats, mats = 0, {}, {}; lo, hi = np.full(3, 1e9), np.full(3, -1e9)
    for (o, m), b in BUCKETS.items():
        v = np.array(b.v); assert np.isfinite(v).all() and np.isfinite(np.array(b.uv)).all(), (o, m); assert len(b.v) == len(b.uv) == len(b.c) and len(b.f) == len(b.s), (o, m)
        t = sum(len(f) - 2 for f in b.f); tris += t; stats[o] = stats.get(o, 0) + t; mats[m] = mats.get(m, 0) + t; lo, hi = np.minimum(lo, v.min(0)), np.maximum(hi, v.max(0)); assert min(np.linalg.norm(normal([v[i] for i in f])) for f in b.f) > 1e-7, (o, m, "degenerate face")
        if m not in ("GL_Stucco", "GL_ClayTile", "GL_Glass"): vv = np.array(b.uv)[:, 1]; assert vv.min() >= 0 and vv.max() <= 1, (o, m, "v leaves the sheet")
        if o == "Glencoe_Building": a = np.array(RING); assert m != "GL_Stucco" or abs(v[:, 1].min() - Y_SKIRT) < .01, "the walls must reach the buried skirt"; assert v[:, 0].min() > a[:, 0].min() - .45 and v[:, 0].max() < a[:, 0].max() + .45 and v[:, 2].min() > a[:, 1].min() - .45 and v[:, 2].max() < a[:, 1].max() + .45, (o, m, "walls leave the survey")
    print(f"ground {DEM_MIN:.2f} lowest, skirt {Y_SKIRT:.2f}, floor {F1:.2f}, eaves {YE:.2f}, top of tile {YT:.2f}, lidar top {LIDAR_MAX:.2f}"); print("triangles", stats, "total", tris); print("by material", mats)
    kinds = {k: sum(m[0].startswith(k) for m in MARK) for k in KINDS}; print("markers", len(MARK), kinds); print("bounds", lo.round(3), hi.round(3))
    assert set(stats) == set(OBJECTS) and set(mats) == set(MATS), (sorted(stats), sorted(mats)); check_survey(); check_bounds(lo, hi); assert MIN_TRIS <= tris <= MAX_TRIS, f"{tris} triangles"; assert all(kinds[k] >= n for k, n in KINDS.items()), kinds; check_markers(); return tris


def check_survey():
    """Model corners sit on surveyed corners; windows sit above the ground outside them."""
    for x, z in ((XW, Z_S), (XWE, Z_S), (XE, Z_SE), (XE, Z_NE), (XWE, Z_N), (XW, Z_N), (XW, Z_NS), (XW, Z_SN), (XC, KITCHEN[2]), (KITCHEN[0], KITCHEN[2]), (KITCHEN[0], KITCHEN[3]), (ANNEX_N[0], ANNEX_N[2]), (ANNEX_N[0], ANNEX_N[3]), (ANNEX_S[0], ANNEX_S[2]), (ANNEX_S[0], ANNEX_S[3]), (GYM[0], GYM[3]), (GYM[1], GYM[2]), (PLAY[0], PLAY[2]), (PLAY[0], PLAY[3]), (XP, ZP0), (XP, ZP1)):
        d = min(math.hypot(x - a, z - b) for a, b in RING); assert d < .30, f"corner ({x}, {z}) is {d:.2f} m off the survey"
    for w, (u0, u1, v0, v1) in GROUPS: g = max(dem(*w.xz(u, .2)) for u in (u0, u1)); assert v0 > g + .02, f"window sill {v0:.2f} is below grade {g:.2f} at {w.xz(u0)}"


def check_bounds(lo, hi):
    """The school on its survey, the grounds no further than the court, the sidewalk and Belmont."""
    for got, a, b, what in ((lo[0], 852.0, 853.0, "west, court"), (hi[0], 926.0, 927.0, "east, sidewalk"), (lo[2], -780.2, -779.0, "north, bike shelter"), (hi[2], -670.5, -669.0, "south, sign"), (lo[1], Y_SKIRT - 1.2, Y_SKIRT + .01, "footings, lowest at the court"), (hi[1], YT, max(LIDAR_MAX, dem(*FLAGPOLE) + 11.8), "top")): assert a <= got <= b, f"{what}: {got:.3f} outside {a:.3f} .. {b:.3f}"


def check_markers():
    """Every collider is a right-handed, unsheared box with real size, and the way in from 51st Avenue is clear and smooth."""
    for n, p, R, s in MARK: assert np.allclose(R.T @ R, np.eye(3), atol=1e-6) and np.linalg.det(R) > .999 and min(s) > .01, n
    last = None
    for x in np.arange(PLAZA_X - .2, XP - RECESS + .45, -.25):
        best = -1e9; q = V(x, F1 + 1.1, ZPC)
        for n, p, R, s in MARK:
            l = np.abs(R.T @ (q - np.array(p))) - np.array(s) / 2
            if n.startswith(("BOX_", "PROP_")): assert not (l[0] < .25 and l[1] < .7 and l[2] < .25), f"{n} blocks the entrance at x = {x:.1f}"
            if n.startswith("FLOOR"):
                up = R[:, 1]; y = q[1] - ((q - np.array(p)) @ up - s[1] / 2) / up[1]; k = np.abs(R.T @ (V(q[0], y, q[2]) - np.array(p))) - np.array(s) / 2
                if y < F1 + .8 and max(k) < 1e-6: best = max(best, y)
        assert abs(best - plaza_h(x, ZPC)) < .05, f"walk collider {best:.2f} against {plaza_h(x, ZPC):.2f} at x = {x:.1f}"; assert last is None or abs(best - last) < .08, f"step in the walk at {x:.1f}"; last = best


def verify_glb(path):
    data = path.read_bytes(); n = struct.unpack_from("<I", data, 12)[0]; g = json.loads(data[20:20 + n]); blob = data[28 + n:]; tris, lo, hi = 0, np.full(3, 1e9), np.full(3, -1e9); names = {q["name"]: q for q in g["nodes"]}
    for q in (*OBJECTS, MARKERS): assert q in names, f"missing node {q}"
    kids = [g["nodes"][i]["name"] for i in names[MARKERS]["children"]]; assert len(kids) == len(MARK) and all(sum(k.startswith(p) for k in kids) >= c for p, c in KINDS.items())
    for m in g["meshes"]:
        for p in m["primitives"]:
            a = g["accessors"][p["attributes"]["POSITION"]]; tris += g["accessors"][p["indices"]]["count"] // 3; lo, hi = np.minimum(lo, a["min"]), np.maximum(hi, a["max"]); mat = g["materials"][p["material"]]["name"]; assert "TEXCOORD_0" in p["attributes"] and ("COLOR_0" in p["attributes"] or mat in GLASS), mat
    check_bounds(lo, hi); assert MIN_TRIS <= tris <= MAX_TRIS, tris; mats = {m["name"]: m for m in g["materials"]}; assert set(mats) == set(MATS), sorted(mats)
    for k, (_, al, _) in GLASS.items(): assert mats[k]["alphaMode"] == "BLEND" and abs(mats[k]["pbrMetallicRoughness"]["baseColorFactor"][3] - al) < .01
    for k, m in mats.items():
        if k not in GLASS: assert "baseColorTexture" in m["pbrMetallicRoughness"] and "metallicRoughnessTexture" in m["pbrMetallicRoughness"] and "normalTexture" in m and "occlusionTexture" in m, f"{k} lost a map"
    for k in ("GL_Interior", "GL_Signage"): assert "emissiveTexture" in mats[k], k
    assert len(g["images"]) == 20, len(g["images"]); tmp = Path(tempfile.mkdtemp(prefix="glencoe_verify_"))
    try:
        for i, im in enumerate(g["images"]):
            bv = g["bufferViews"][im["bufferView"]]; raw = blob[bv.get("byteOffset", 0):bv.get("byteOffset", 0) + bv["byteLength"]]; assert raw[:8] == b"\x89PNG\r\n\x1a\n", im.get("name"); p = tmp / f"{i}.png"; p.write_bytes(raw); q = bpy.data.images.load(str(p)); q.colorspace_settings.name = "Non-Color"; a = np.empty(len(q.pixels), np.float32); q.pixels.foreach_get(a); a = a.reshape(-1, q.channels)[:, :3]
            print(f"  PNG {im.get('name', i):<26} {q.size[0]}x{q.size[1]}  max {a.max() * 255:.0f}  mean {a.mean() * 255:.0f}  {len(raw) / 1e6:.2f} MB"); assert tuple(q.size) == (N, N) and a.max() > .5 and a.std() > .005, f"{im.get('name')} is black, flat or the wrong size"; bpy.data.images.remove(q)
    finally: shutil.rmtree(tmp, ignore_errors=True)
    print(f"RESULT {path.name}: {tris} tris, {len(mats)} materials, {len(g['images'])} PNGs, {len(kids)} markers, {len(data) / 1e6:.1f} MB, bounds {lo.round(2)} .. {hi.round(2)}")


# ------------------------------------------------------------------------------------------------ inspection sheet
VIEWS = [("entrance_51st_ave", (943.0, 68.6, -722.0), (914.5, 71.0, -731.5), 20, 1.0), ("belmont_sign_and_gym", (907.5, 70.9, -657.5), (893.0, 71.4, -681.0), 20, 1.0),      # name, eye, target, lens, daylight
         ("aerial_rear_southwest", (832.0, 104.0, -640.0), (888.0, 66.0, -727.0), 30, 1.0), ("dusk_entrance", (929.5, 67.4, -723.5), (915.0, 70.6, -730.3), 20, .10)]


def studio_ground():
    """Ground for the render only: (material, quad) on the DEM, lawn by the school, street and sidewalk beyond it."""
    out = []; cut = lambda a, b, n: np.linspace(a, b, n + 1)
    for name, xs, zs, lift in (("Lawn", cut(780, 1000, 44), cut(-830, -640, 38), .0), ("Sidewalk", cut(780, 926, 24), cut(-666.5, -664.0, 1), WALK), ("Sidewalk", cut(926, 928.5, 1), cut(-830, -664, 30), WALK), ("Street", cut(928.5, 1000, 12), cut(-830, -640, 30), .08), ("Street", cut(780, 928.5, 26), cut(-664, -640, 4), .08)):
        out += [(name, [(x, dem(x, z) + lift, z) for x, z in ((a, d), (b, d), (b, c), (a, c))]) for a, b in zip(xs, xs[1:]) for c, d in zip(zs, zs[1:])]
    return out


def render_sheet(out):
    """Re-import the exported file into an empty scene and render what the game will get."""
    bpy.ops.wm.read_factory_settings(use_empty=True); bpy.ops.import_scene.gltf(filepath=str(OUT)); out.mkdir(parents=True, exist_ok=True); sc = bpy.context.scene; B = lambda p: Vector((p[0], -p[2], p[1])); G = studio_ground()
    for name, c in (("Street", (.065, .065, .07, 1)), ("Sidewalk", (.34, .33, .31, 1)), ("Lawn", (.085, .15, .035, 1))):
        Q = [q for n, q in G if n == name]; me = bpy.data.meshes.new(name); me.from_pydata([B(p) for q in Q for p in q], [], [tuple(range(4 * i, 4 * i + 4)) for i in range(len(Q))]); m = bpy.data.materials.new(name); m.use_nodes = True
        m.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = c; m.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = .9; me.materials.append(m); sc.collection.objects.link(bpy.data.objects.new(name, me))
    w = bpy.data.worlds.new("Sky"); w.use_nodes = True; bg = w.node_tree.nodes["Background"]; sc.world = w; sun = bpy.data.lights.new("Sun", "SUN"); sun.color = (1, .94, .85); sun.angle = math.radians(2); so = bpy.data.objects.new("Sun", sun); sc.collection.objects.link(so)
    cam = bpy.data.objects.new("Cam", bpy.data.cameras.new("Cam")); cam.data.clip_end = 600; sc.collection.objects.link(cam); sc.camera = cam; sc.render.engine = "CYCLES"; sc.cycles.samples = 64; sc.cycles.use_denoising = True; sc.cycles.transparent_max_bounces = 16
    sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = 960, 640, 100; sc.render.image_settings.file_format = "PNG"; sc.view_settings.view_transform = "AgX"; tiles = []
    for name, at_, to, lens, day in VIEWS:
        cam.location = B(at_); cam.rotation_euler = (B(to) - B(at_)).to_track_quat("-Z", "Y").to_euler(); cam.data.lens = lens; d = {"e": (-.62, -.66, -.42), "b": (.30, -.70, -.64), "a": (.45, -.72, -.52)}[name[0] if name[0] in "eba" else "e"]      # direction the sunlight travels
        so.rotation_euler = Vector(B(d)).to_track_quat("-Z", "Y").to_euler(); sun.energy = 3.4 if day > .5 else 0.0; bg.inputs[0].default_value = (.42, .55, .78, 1) if day > .5 else (.16, .20, .42, 1); bg.inputs[1].default_value = .9 if day > .5 else .35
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
    bpy.ops.wm.read_factory_settings(use_empty=True); build(); tmp = Path(tempfile.mkdtemp(prefix="glencoe_tex_"))
    try:
        to_objects(make_materials(tmp, textures())); OUT.parent.mkdir(parents=True, exist_ok=True)
        bpy.ops.export_scene.gltf(filepath=str(OUT), export_format="GLB", export_yup=True, export_apply=False, export_image_format="AUTO", export_tangents=True, export_vertex_color="ACTIVE", export_all_vertex_colors=False, export_animations=False, export_cameras=False, export_lights=False)
        patch_glb(OUT); verify_glb(OUT)
    finally: shutil.rmtree(tmp, ignore_errors=True)
    if RENDER: render_sheet(RENDER)


if __name__ == "__main__":
    main()
