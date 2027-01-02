#!/usr/bin/env python3
"""
V16  SUNNYSIDE ENVIRONMENTAL SCHOOL HERO  (Portland Public Schools, 3421 SE Salmon St, 1S1E01AC-16200-B1, cornerstone 1925)
----------------------------------------------------------------------------------------------------------------------------
Blender --background --python scripts/build_v16_hero_sunnyside_school.py [-- --render /tmp/v16_hero_sunnyside_school_sheet] [--out x.glb]
python3 scripts/build_v16_hero_sunnyside_school.py --dry-run [--textures DIR]     geometry, budget, bounds, texture checks; no Blender

Sources (looked at, not invented):
  data/buildings.geojson            surveyed 43-corner footprint of the school (B1), the play shed (B2) and the 2025 hexagonal shelter (B3)
  godot_sim/data/sim_runtime.json   the DEM every foundation, step, path and prop stands on
  PortlandMaps Summer 2024 ortho    massing, roof levels (from shadow lengths), skylights, vents, chimney, ramp, bike racks, play shed, beds
  Wikimedia Commons, 17 Jun 2011    (1) SUNNYSIDE SCHOOL cast-stone portal, 3421, arched window, cornerstone, cedar sign, pipe rails
                                    (2) centre pavilion: painted door, six steps, cheek walls, urn, tall 3-light windows with keystones
  flickr 8420082431                 SW re-entrant corner in winter: cornice, parapet panels, swag cartouche, red coping, chicken coop
  flickr 7731292368, 5810926796     the carved cedar SUNNYSIDE ENVIRONMENTAL SCHOOL sign, close up
  flickr 2045257637                 side entrance: scrolled portal, ACCESSIBLE ENTRANCE plate, blind brick panel with cream corner tiles
  flickr 3980034429, 4438254509     bank of five classroom lights, cedar and wire chicken run, MEDICINAL HERBS sign, the hens
  kptv.com, 19 Oct 2026             north wall: blue door surround, red steel fire stair, white mural on the basement wall
  opb.org, 13 Dec 2026              classroom: sage walls, pale blue cabinets, whiteboard, projector screen
  PPS Historic Building Assessment  (search extract only) Classical Revival, brick with cast stone, reinforced concrete, 1925, 1952 addition

Where the brief and the photographs disagree, the photographs win:
  * there is no grand central pedimented entrance. SUNNYSIDE SCHOOL is cut into TWIN cast-stone portals with a flat entablature, one in
    each re-entrant corner beside a projecting centre pavilion; the pavilion itself has two plain doors up six steps.
  * the base course is grey concrete, not cream stone; the coping is red metal; the cream cast stone is the cornice, portals and panels.
  * the school's own name sign is the carved cedar one, so it is the monument sign here.
Asked for in the brief but not seen in any photograph, and kept behind BRIEF_ADDITIONS: the flagpole with the United States and Oregon
flags, and the yellow SCHOOL ZONE and school speed signs. Interpretation, because no photograph shows them: window rhythm on the east,
west and courtyard walls, every interior except the classroom colours, the hen house interior, and the exact place of the garden beds.

Geometry is authored in Godot world metres (x east, y up, z south) and exported 1:1, so the GLB mounts at Vector3.ZERO.
Collider volumes travel as empties under SunnysideSchool_Markers (BOX_, FLOOR_, PROP_ centred, POLE_ at its foot; scale = size).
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
    if _py and "SUNNYSIDE_REEXEC" not in os.environ:
        os.execve(str(_py[-1]), [str(_py[-1]), *sys.argv], {**os.environ, "SUNNYSIDE_REEXEC": "1"})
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
OUT = arg("--out", ROOT / "godot_sim" / "assets_v4" / "v16_hero_sunnyside_school.glb").resolve()
RENDER = arg("--render")
BLDG_ID, SHED_ID, HEX_ID = "1S1E01AC-16200-B1", "1S1E01AC-16200-B2", "1S1E01AC-16200-B3"
MIN_TRIS, MAX_TRIS = 13000, 17500
BRIEF_ADDITIONS = True
N = 2048                                                # every texture is N x N
RNG = random.Random(3421)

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
    """geo_utils.LocalProjection's constants: WGS84 degrees to metres about Station 9, returned as Godot (x, z)."""
    LAT0, LON0 = 45.510639853548, -122.62234398286

    def __init__(s):
        r = math.radians(s.LAT0)
        s.k_lat = 111132.92 - 559.82 * math.cos(2 * r) + 1.175 * math.cos(4 * r)
        s.k_lon = 111412.84 * math.cos(r) - 93.5 * math.cos(3 * r)

    def __call__(s, lon, lat):
        return (lon - s.LON0) * s.k_lon, -(lat - s.LAT0) * s.k_lat


PROJ = LocalProjection()
_rings = {f["properties"]["BLDG_ID"]: [PROJ(*c) for c in f["geometry"]["coordinates"][0][:-1]]
          for f in json.loads((ROOT / "data/buildings.geojson").read_text())["features"] if str(f["properties"]["BLDG_ID"]).startswith("1S1E01AC-16200-")}
RING, SHED, HEXA = _rings[BLDG_ID], _rings[SHED_ID], _rings[HEX_ID]


def sv(x, z):
    """The surveyed corner next to a rough coordinate. Fails loudly if the survey ever moves."""
    p = min(RING, key=lambda q: math.hypot(q[0] - x, q[1] - z))
    assert math.hypot(p[0] - x, p[1] - z) < .30, f"no surveyed corner near ({x}, {z})"
    return p


# The main block, walked so that every wall runs left to right as seen from outside. J and the A points split it from its lower neighbours.
ANX_NW, ANX_NE = sv(-552.77, -473.27), sv(-533.96, -473.12)
M0 = (-552.88, sv(-533.66, -460.87)[1])                 # where the 1952 addition meets the west wall
WEST = [M0, sv(-553.04, -442.48), sv(-553.48, -442.47), sv(-553.42, -437.61), sv(-553.00, -437.63)]
SOUTH = [sv(-552.93, -430.03), sv(-529.94, -429.97), sv(-529.94, -429.13), sv(-525.65, -429.16), sv(-525.64, -424.49),
         sv(-500.25, -424.37), sv(-500.23, -429.24), sv(-496.17, -429.27), sv(-496.17, -429.90)]
EAST = [sv(-473.01, -429.89), sv(-472.90, -437.02), sv(-472.57, -437.04), sv(-472.53, -441.73), sv(-472.78, -441.75)]
AUD_S = -443.20                                         # north face of the front range above the auditorium roof (ortho shadow line)
REAR = [sv(-472.78, -460.77), sv(-492.23, -460.82), sv(-492.04, -450.68), sv(-488.36, -450.69), sv(-488.38, -446.56), sv(-490.68, -446.62), sv(-490.64, -449.50),
        sv(-500.56, -449.72), (-500.56, AUD_S), (-526.16, AUD_S), sv(-526.16, -449.88), sv(-534.94, -449.84), sv(-534.91, -447.04), sv(-537.23, -446.95), sv(-537.21, -450.81),
        sv(-533.61, -450.81), sv(-533.66, -460.87)]
MAIN = WEST + SOUTH + EAST + REAR
AUD_NE, AUD_NW, STG_SE, STG_NE, STG_NW, STG_SW = sv(-500.70, -460.83), sv(-526.12, -460.87), sv(-508.67, -460.93), sv(-508.62, -470.18), sv(-518.59, -470.15), sv(-518.51, -461.00)

WALK = .26                                              # pbot_sidewalks_v4 lies this far above the DEM
walk = lambda x, z: dem(x, z) + WALK
DEM_MIN = min(dem(a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t) for a, b in zip(RING, RING[1:] + RING[:1]) for t in np.linspace(0, 1, 9))
Y_SKIRT = DEM_MIN - 1.20
Z_WALK = -417.60                                        # back edge of the Salmon Street sidewalk

# Heights above the portal sill E, solved from the 2011 portal photograph (pitch 9.0 deg, 13.8 m away, door 2.15 m); parapet checks against the lidar maximum
E_ = 47.60
F1, F2 = E_ + .60, E_ + 4.85                            # classroom floors: half a flight up from the portals
W1, W2 = (E_ + 1.27, E_ + 3.97), (E_ + 5.50, E_ + 8.08)  # lower and upper classroom windows
C1, C2 = E_ + 4.35, E_ + 8.48                           # ceilings
Y_BASE, Y_NBASE = E_ + .15, E_ + .85                    # top of the concrete base: street fronts, yard fronts
Y_COR0, Y_COR1 = E_ + 8.76, E_ + 9.42                   # cast-stone cornice
Y_TOP, Y_ROOF = E_ + 10.50, E_ + 9.45
Y_ANX, Y_AROOF = E_ + 8.75, E_ + 8.45                   # 1952 addition
Y_AUD, Y_STG = E_ + 7.30, E_ + 5.90                     # auditorium eaves, stage block parapet
Y_CHIM = E_ + 10.70
LIDAR_MAX = 156.46000671 * .3048 + 35.33000183 * .3048


def srgb(r, g, b, k=1.0):
    f = lambda c: ((c / 255.0) / 12.92 if c <= 10.31 else ((c / 255.0 + 0.055) / 1.055) ** 2.4) * k
    return (f(r), f(g), f(b), 1.0)



WHITE = (1.0, 1.0, 1.0, 1.0)
CREAM, BRONZE, SHADE, COPING = srgb(232, 224, 204), srgb(78, 74, 68), srgb(176, 168, 148), srgb(188, 74, 58)
DOOR_RED, DOOR_PINK, RAIL_RED, STAIR_RED, BLUE = srgb(178, 34, 28), srgb(172, 104, 92), srgb(178, 78, 64), srgb(150, 44, 36), srgb(52, 130, 176)
BLACK, GALV, GREYST, OFFWHITE, CHROME = srgb(30, 31, 34), srgb(176, 180, 184), srgb(98, 102, 104), srgb(236, 234, 228), srgb(214, 218, 222)
CEDAR, CEDAR_D, CEDAR_G, YELLOW, NAVY = srgb(196, 138, 88), srgb(128, 82, 52), srgb(150, 136, 118), srgb(246, 196, 30), srgb(28, 40, 84)
LEAF, LEAF_D, LEAF_L, SAGE, ROSEM = srgb(196, 224, 150), srgb(120, 160, 96), srgb(236, 246, 150), srgb(214, 222, 200), srgb(150, 184, 150)
ROCK, TERRA, HEN, HENW = srgb(206, 202, 194), srgb(176, 96, 64), srgb(186, 104, 48), srgb(232, 220, 200)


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
BRICK_M = 4.8                                           # the brick sheet tiles every 4.8 m: 72 courses of 22 standard bricks
COURSE = BRICK_M / 72
# Trim bands run the full width and repeat along u. name: (pixel rows, metres tall, metres wide, repeats upwards)
TBANDS = {"STONE": (256, 1.2, 7.2, True), "STONES": (128, .40, 6.0, False), "CORNICE": (128, .30, 6.0, False), "CONC": (448, 1.6, 8.0, True), "SOLDIER": (128, .22, 4.8, False),
          "STEEL": (96, .30, 8.0, False), "METAL": (128, .30, 8.0, False), "PAINT": (128, .30, 8.0, False), "WOOD": (160, .40, 6.4, False), "DECK": (192, 1.0, 8.0, True),
          "SHINGLE": (256, 1.6, 8.0, True)}
GBANDS = {"WALK": (512, 3.0, 6.0, True), "ROOF": (640, 4.0, 12.8, True), "MULCH": (320, 2.0, 12.8, True), "LEAF": (256, 1.28, 10.24, True), "SOIL": (128, .8, 12.8, True), "PEBBLE": (192, 1.2, 12.8, True)}
IBANDS = {"FLOOR": (160, 2.0, 25.6, True), "CEIL": (96, 1.2, 25.6, True), "SAGEW": (64, .8, 12.8, False), "CREAMW": (64, .8, 12.8, False), "OAK": (64, .4, 12.8, False), "CHAIR": (64, .4, 12.8, False)}


def _rows(bands, total):
    y, out = 0, {}
    for k, b in bands.items():
        out[k] = (y, y + b[0]); y += b[0]
    assert y == total, y
    return out


SHEETS = {"SS_TrimStone": (TBANDS, _rows(TBANDS, N)), "SS_RoofGround": (GBANDS, _rows(GBANDS, N)), "SS_Interior": (IBANDS, _rows(IBANDS, 512))}
BAND_OF = {k: m for m, (b, _) in SHEETS.items() for k in b}
# Picture regions in pixels (x, y, w, h), y down. Interior pictures start below the interior bands.
IREG = {**{f"CLASS{i}": (1024 * (i % 2), 512 + 384 * (i // 2), 1024, 384) for i in range(4)}, "HALL": (0, 1280, 1536, 416), "LOBBY": (1536, 1280, 512, 416),
        **{f"POSTER{i}": (256 * i, 1696, 256, 352) for i in range(6)}, "BOOKS": (1536, 1696, 512, 176), "CUBBY": (1536, 1872, 512, 176)}
SREG = {"CEDARSIGN": (0, 0, 640, 896), "INSCR": (640, 0, 640, 224), "N3421": (1280, 0, 384, 128), "CORNERST": (1664, 0, 384, 224), "CARTOUCHE": (640, 224, 512, 320), "LATTICE": (1152, 224, 896, 256),
        "PINKDOOR": (640, 544, 384, 448), "BLUEDOOR": (1024, 544, 384, 448), "NOTICE": (1408, 544, 192, 256), "WELCOME": (1600, 544, 192, 256), "BIENV": (1792, 544, 192, 256),
        "ACCESS": (1408, 800, 192, 192), "HERBS": (1600, 800, 256, 192), "TILE": (1856, 800, 192, 192), "MURAL": (0, 992, 1536, 224), "S11": (1536, 992, 320, 320), "SPEED": (1856, 992, 192, 320),
        "USFLAG": (0, 1216, 608, 320), "ORFLAG": (608, 1216, 544, 320), "SCHOOLZONE": (1152, 1216, 384, 192), **{f"FLOWER{i}": (1152 + 224 * i, 1408, 224, 128) for i in range(4)},
        "VENT": (0, 1536, 320, 320), **{f"BED{i}": (320 + 224 * (i % 2), 1536 + 128 * (i // 2), 224, 128) for i in range(4)}, "RAIN": (768, 1536, 512, 320), "SKYLIGHT": (1280, 1536, 320, 320), "KIOSK": (1600, 1536, 448, 320)}
SWATCH = {n: i for i, n in enumerate(["white", "warm", "red", "amber", "black", "ice"])}
SW_Y = 1936                                             # row of flat glowing swatches, 64 px each
REGIONS = {**{k: ("SS_Interior", r) for k, r in IREG.items()}, **{k: ("SS_Signage", r) for k, r in SREG.items()}}
MATS = ("SS_Brick", "SS_TrimStone", "SS_RoofGround", "SS_Interior", "SS_Signage", "SS_GlassClear", "SS_GlassFrost")

# ------------------------------------------------------------------------------------------------ mesh buckets
BUCKETS, OBJ = {}, "Sunnyside_Building"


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
        uv = np.array([(p @ s / BRICK_M, p @ t_ax / BRICK_M) for p in pts]); emit("SS_Brick", pts, uv - np.floor(uv.min(0)), cols); return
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
    emit("SS_Signage", pts, [((SWATCH[sw] * 64 + 32) / N, 1 - (SW_Y + 32) / N)] * len(pts), col, faces, smooth)


def glass(pts, out, mat="SS_GlassClear"):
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
        """Box on the wall. ends: True, False, or "l" / "r" for the one end that can be seen."""
        s.q(name, u0, u1, v0, v1, d1, col)
        if ends:
            for u, o, k in ((u0, -s.u, "l"), (u1, s.u, "r")):
                if ends is True or k in ends: T(name, [s.p(u, v0, d0), s.p(u, v0, d1), s.p(u, v1, d1), s.p(u, v1, d0)], mul(col, .94), o)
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


# ------------------------------------------------------------------------------------------------ the walls of the main block
W = [Wall(a, b) for a, b in zip(MAIN, MAIN[1:] + MAIN[:1])]
_turn = lambda a, b: 1 if a.u[0] * b.u[2] - a.u[2] * b.u[0] < 0 else -1       # +1 outside corner, -1 inside corner
MITRE = [(_turn(W[i - 1], W[i]), _turn(W[i], W[(i + 1) % len(W)])) for i in range(len(W))]
(WW, WPORT, WBLIND, FRONT_W, ENTRY_W, PAVS_W, PAV, PAVS_E, ENTRY_E, FRONT_E, EBLIND, EPORT, EW, NE_N, CRT_E, CRT_EN, CRT_WN, CRT_W) = (W[i] for i in (0, 2, 4, 5, 7, 8, 9, 10, 11, 13, 14, 16, 18, 19, 20, 25, 29, 34))
STREET, OVER_AUD, OVER_ANX = range(0, 20), (26, 27, 28), 35                   # walls with the stone cornice; walls that only show above a lower roof
ANX_W, ANX_N, ANX_E = Wall(ANX_NW, M0), Wall(ANX_NE, ANX_NW), Wall(MAIN[35], ANX_NE)
AUD_E, AUD_N1, AUD_N2, AUD_W = Wall(MAIN[26], AUD_NE), Wall(AUD_NE, STG_SE), Wall(STG_SW, AUD_NW), Wall(AUD_NW, MAIN[29])
AUD_GABLE = Wall(STG_SE, STG_SW)                         # the auditorium's north wall where it rises over the stage block
STG_E, STG_N, STG_W = Wall(STG_SE, STG_NE), Wall(STG_NE, STG_NW), Wall(STG_NW, STG_SW)

HOLES, LATER = {}, []                                   # wall -> openings really cut out of the brick; the joinery is built afterwards


def cut(w, h):
    HOLES.setdefault(id(w), []).append(h); return h


def prism(name, pts, vec, col=WHITE, ends=True, axis=None):
    """Extrude a convex polygon along vec."""
    P, v = [V(*p) for p in pts], V(*vec); c = sum(P) / len(P)
    if ends: T(name, P, col, -v); T(name, [p + v for p in P], col, v)
    for a, b in zip(P, P[1:] + P[:1]):
        n = np.cross(b - a, v); n = n if n @ ((a + b) / 2 - c) > 0 else -n; T(name, [a, b, b + v, a + v], col, n, axis)


def slab(A, B, width, t=.30):
    """FLOOR collider whose top face runs from A to B (centre line of the walking surface)."""
    A, B = V(*A), V(*B); f = unit(B - A); s = unit(np.cross(UP, f)); up = np.cross(f, s)
    mark("FLOOR", (A + B) / 2 - up * t / 2, np.c_[s, up, f], (width, t, float(np.linalg.norm(B - A))))


# ------------------------------------------------------------------------------------------------ rooms behind the glass
def room(w, u0, u1, f, c, depth, pic, sub=(0, 0, 1, 1), desks=None, lights=2, wall="SAGEW", d0=-.16):
    """Floor, ceiling, side walls and a pictured back wall; pendant strips and furniture where the street can see them."""
    z = -depth; S(pic, w.r(u0, u1, f, c, z), WHITE, sub)
    T("FLOOR", [w.p(u0, f, d0), w.p(u1, f, d0), w.p(u1, f, z), w.p(u0, f, z)], WHITE, UP); T("CEIL", [w.p(u0, c, d0), w.p(u1, c, d0), w.p(u1, c, z), w.p(u0, c, z)], WHITE, -UP)
    for u, o in ((u0, w.u), (u1, -w.u)): T(wall, [w.p(u, f, d0), w.p(u, f, z), w.p(u, c, z), w.p(u, c, d0)], WHITE, o)
    for i in range(lights):                             # schoolhouse strip lights on stems, parallel to the windows
        d = -depth * (i + .6) / (lights + .2); a, b = u0 + (u1 - u0) * .14, u0 + (u1 - u0) * .86; v = c - .62
        E("warm", [w.p(a, v, d + .11), w.p(b, v, d + .11), w.p(b, v, d - .11), w.p(a, v, d - .11)], -UP); E("warm", w.r(a, b, v, v + .09, d + .11), w.n)
    if desks:
        nu, nd = desks
        for i in range(nu):
            for j in range(nd): desk(w, u0 + (u1 - u0) * (i + .5) / nu + .12 * (j % 2), -1.35 - j * 1.45, f)


def desk(w, u, d, f):
    """Two-pupil table and a blue chair, drawn from the sides a passer-by can see."""
    a, b = u - .55, u + .55
    T("OAK", [w.p(a, f + .70, d + .26), w.p(b, f + .70, d + .26), w.p(b, f + .70, d - .26), w.p(a, f + .70, d - .26)], WHITE, UP); w.q("OAK", a, b, f + .64, f + .70, d + .26)
    for x in (a + .05, b - .09): w.q("CHAIR", x, x + .04, f, f + .64, d + .24, mul(WHITE, .4))
    w.q("CHAIR", u - .22, u + .22, f + .46, f + .88, d + .52, WHITE); T("CHAIR", [w.p(u - .22, f + .44, d + .50), w.p(u + .22, f + .44, d + .50), w.p(u + .22, f + .44, d + .12), w.p(u - .22, f + .44, d + .12)], WHITE, UP)


# ------------------------------------------------------------------------------------------------ windows
def bank(w, c, width, band, n=5, lintel=True, depth=.13, full=True):
    """Classroom lights in a painted wooden frame: tan panel above, tall pane, low hopper below (flickr 3980034429).
    full: mullions and sill modelled all round, for the Salmon Street front; elsewhere their edges are left out."""
    v0, v1 = band; u0, u1 = c - width / 2, c + width / 2; h = cut(w, (u0, u1, v0, v1))

    def draw():
        H = v1 - v0; hi, lo = v0 + H * .78, v0 + H * .18; g = -.10; fr = lambda a, b, lo_, hi_, d, col, **k: w.b("PAINT", a, b, lo_, hi_, g - .03, d, col, **k)
        w.reveal("BRICK", h, depth, sill=False)
        for a, b, e in ((u0, u0 + .10, "r"), (u1 - .10, u1, "l")): fr(a, b, v0, v1, -.025, CREAM, top=False, ends=e)
        fr(u0 + .1, u1 - .1, v1 - .10, v1, -.025, CREAM, ends=False, top=False, bottom=True); fr(u0 + .1, u1 - .1, v0, v0 + .08, -.025, CREAM, ends=False)
        st = (width - .2) / n
        for i in range(1, n): x = u0 + .1 + i * st; fr(x - .05, x + .05, v0 + .08, v1 - .10, -.035, CREAM, top=False, ends=full)
        for v in (hi, lo): fr(u0 + .1, u1 - .1, v - .03, v + .03, -.06, BRONZE, ends=False, top=full and v == lo, bottom=False)
        w.q("PAINT", u0 + .1, u1 - .1, hi + .03, v1 - .10, g + .005, SHADE); glass(w.r(u0 + .1, u1 - .1, v0 + .08, hi - .03, g), w.n)
        w.b("SOLDIER", u0 - .06, u1 + .06, v0 - .12, v0, -depth, .05, mul(WHITE, .95), ends=full, bottom=full)
        if lintel: w.q("SOLDIER", u0 - .11, u1 + .11, v1, v1 + .22, .010)
    LATER.append(draw); return h


def tall(w, c, width, v0, v1, bars, transom=None, sill="STONES", key=True, slim=False):
    """Three-light stair and hall window: cream frame, bronze grid, one heavy transom, flat brick arch and cast-stone keystone."""
    u0, u1 = c - width / 2, c + width / 2; h = cut(w, (u0, u1, v0, v1))

    def draw():
        g = -.10; fr = lambda a, b, lo, hi, d, col, **k: w.b("PAINT", a, b, lo, hi, g - .03, d, col, **k)
        w.reveal("BRICK", h, .13, sill=False)
        for a, b, e in ((u0, u0 + .11, "r"), (u1 - .11, u1, "l")): fr(a, b, v0, v1, -.01, CREAM, top=False, ends=e)
        fr(u0 + .11, u1 - .11, v1 - .11, v1, -.01, CREAM, ends=False, top=False, bottom=True); fr(u0 + .11, u1 - .11, v0, v0 + .07, -.02, BRONZE, ends=False)
        for t in (.235, .765): x = u0 + .11 + (width - .22) * t; fr(x - .03, x + .03, v0 + .07, v1 - .11, -.05, BRONZE, top=False, ends=not slim)
        for v in bars: fr(u0 + .11, u1 - .11, v - .03, v + .03, -.055, BRONZE, ends=False, top=not slim, bottom=not slim)
        if transom: fr(u0 - .0, u1 + .0, transom - .06, transom + .06, .02, mul(GREYST, 1.3), bottom=True)
        glass(w.r(u0 + .11, u1 - .11, v0 + .07, v1 - .11, g), w.n)
        if sill: w.b(sill, u0 - .08, u1 + .08, v0 - .12, v0, -.13, .07, WHITE, bottom=True)
        if key:
            w.q("SOLDIER", u0 - .22, c - .15, v1, v1 + .34, .012); w.q("SOLDIER", c + .15, u1 + .22, v1, v1 + .34, .012)
            prism("STONES", [w.p(c - .13, v1 - .03, -.02), w.p(c + .13, v1 - .03, -.02), w.p(c + .21, v1 + .46, -.02), w.p(c - .21, v1 + .46, -.02)], w.n * .10)
    LATER.append(draw); return h


def arch_window(w, c, r, v0, spring):
    """The round-headed light over each portal: brick rowlock ring, stone imposts and keystone."""
    u0, u1, top = c - r, c + r, spring + r; cut(w, (u0, u1, v0, top)); n = 12; A = [math.pi * i / n for i in range(n + 1)]; at = lambda q, t, d: w.p(c + q * math.cos(t), spring + q * math.sin(t), d)

    def draw():
        for i, (s, t) in enumerate(zip(A, A[1:])):
            corner = w.p(u1 if i < n // 2 else u0, top, 0); T("BRICK", [corner, at(r, s, 0), at(r, t, 0)], WHITE, w.n)                                      # spandrel
            T("SOLDIER", [at(r, s, .014), at(r + .24, s, .014), at(r + .24, t, .014), at(r, t, .014)], WHITE, w.n, axis=at(1, t, 0) - at(1, s, 0))           # rowlock ring
            m = (s + t) / 2; T("BRICK", [at(r, s, 0), at(r, t, 0), at(r, t, -.13), at(r, s, -.13)], mul(WHITE, .8), -(w.u * math.cos(m) + UP * math.sin(m)))
            T("PAINT", [at(r, s, -.03), at(r, t, -.03), at(r - .09, t, -.03), at(r - .09, s, -.03)], CREAM, w.n)
        for u, o in ((u0, w.u), (u1, -w.u)): T("BRICK", [w.p(u, v0, 0), w.p(u, v0, -.13), w.p(u, spring, -.13), w.p(u, spring, 0)], mul(WHITE, .92), o)
        for a, b, e in ((u0, u0 + .09, "r"), (u1 - .09, u1, "l")): w.b("PAINT", a, b, v0, spring, -.13, -.03, CREAM, top=False, ends=e)
        for v in (spring, v0 + (spring - v0) * .52): w.b("PAINT", u0 + .09, u1 - .09, v - .03, v + .03, -.13, -.055, BRONZE, ends=False, bottom=True)
        w.b("PAINT", u0 + .09, u1 - .09, v0, v0 + .07, -.13, -.04, BRONZE, ends=False)
        glass(w.r(u0 + .09, u1 - .09, v0 + .07, spring, -.10), w.n); q = [at(r - .09, t, -.10) for t in A]; emit("SS_GlassClear", [w.p(c, spring, -.10)] + q, [(.5, .5)] + [(.5 + .5 * math.cos(t), .5 + .5 * math.sin(t)) for t in A], WHITE, [(0, i + 1, i + 2) for i in range(n)])
        for s in (-1, 1): a, b = sorted((c + s * r, c + s * (r + .27))); w.b("STONES", a, b, spring - .12, spring + .12, 0, .05, WHITE, bottom=True)
        prism("STONES", [w.p(c - .10, top - .02, 0), w.p(c + .10, top - .02, 0), w.p(c + .17, top + .36, 0), w.p(c - .17, top + .36, 0)], w.n * .08)
    LATER.append(draw)


# ------------------------------------------------------------------------------------------------ doors and portals
def leaf(w, u0, u1, v0, v1, d, col, hinge, pane=True):
    """Steel door leaf with a wired-glass light, kick plate and pull."""
    H, c = v1 - v0, (u0 + u1) / 2; g = (c - .31, c + .31, v0 + H * .53, v0 + H * .90)
    w.skin("PAINT", u0 + .008, u1 - .008, v0 + .02, v1, [g] if pane else [], d, col); w.q("METAL", u0 + .02, u1 - .02, v0 + .02, v0 + .08, d + .006, CHROME)
    if pane: glass(w.r(*g, d - .02), w.n)
    x = u1 - .16 if hinge < 0 else u0 + .06; w.b("METAL", x, x + .10, v0 + H * .36, v0 + H * .53, d, d + .035, CHROME)


def portal(w, c, scroll=False):
    """Cast-stone doorcase measured off the 2011 photograph: pilasters, SUNNYSIDE SCHOOL tablet, 3421 frieze, cornice and balcony block."""
    dw, hd = .985, E_ + 2.20; cut(w, (c - dw, c + dw, E_, hd)); ST = "STONES"

    def draw():
        for s in (-1, 1):
            a, b = sorted((c + s * 1.03, c + s * 1.45)); w.b("STONE", a, b, E_ - .12, E_ + 2.90, 0, .17, WHITE, top=False)
            a, b = sorted((c + s * .985, c + s * 1.03)); w.b(ST, a, b, E_ - .12, E_ + 2.98, 0, .10, mul(WHITE, .94), top=False, ends="r" if s < 0 else "l")
            a, b = sorted((c + s * 1.00, c + s * 1.49)); w.b(ST, a, b, E_ + 2.90, E_ + 3.00, 0, .20, WHITE, bottom=True); w.b(ST, a - .02, b + .02, E_ + 3.00, E_ + 3.10, 0, .24, WHITE, bottom=True)
            T("STONE", [w.p(c + s * dw, E_, 0), w.p(c + s * dw, E_, -.36), w.p(c + s * dw, hd, -.36), w.p(c + s * dw, hd, 0)], mul(WHITE, .9), w.u * -s)
        w.b(ST, c - 1.03, c + 1.03, hd, E_ + 2.35, -.36, .10, WHITE, ends=False, bottom=True); S("INSCR", w.r(c - .92, c + .92, E_ + 2.35, E_ + 2.98, .065)); w.b(ST, c - 1.03, c + 1.03, E_ + 2.98, E_ + 3.10, 0, .12, WHITE, ends=False, bottom=True)
        for s in (-1, 1): a, b = sorted((c + s * .92, c + s * 1.03)); w.b(ST, a, b, E_ + 2.35, E_ + 2.98, 0, .10, WHITE, top=False, ends="r" if s < 0 else "l")
        w.b("STONE", c - 1.46, c + 1.46, E_ + 3.10, E_ + 3.62, 0, .17, WHITE, top=False, bottom=True); S("N3421", w.r(c - .39, c + .39, E_ + 3.24, E_ + 3.50, .176))
        for i, (d, v0, v1) in enumerate(((.24, 3.62, 3.72), (.36, 3.72, 3.80), (.46, 3.80, 3.90))): w.b("CORNICE" if i == 2 else ST, c - 1.30 - d, c + 1.30 + d, E_ + v0, E_ + v1, 0, d, WHITE, bottom=True, top=i == 2)
        if scroll:                                      # side doors: the block flares out into two scrolls and carries the stair window sill
            x = [1.44, 1.12, .98, .94]; y = [3.90, 4.05, 4.25, 4.40]
            for k in range(3): prism(ST, [w.p(c - x[k], E_ + y[k], 0), w.p(c + x[k], E_ + y[k], 0), w.p(c + x[k + 1], E_ + y[k + 1], 0), w.p(c - x[k + 1], E_ + y[k + 1], 0)], w.n * .12)
            w.b("CORNICE", c - 1.06, c + 1.06, E_ + 4.40, E_ + 4.55, -.13, .20, WHITE, bottom=True)
        else:
            w.b("STONE", c - 1.36, c + 1.36, E_ + 3.90, E_ + 4.58, 0, .11, WHITE, top=False)
            for s in (-1, 1): a, b = sorted((c + s * 1.02, c + s * 1.37)); w.b(ST, a, b, E_ + 3.90, E_ + 4.58, 0, .15, WHITE, top=False)
            w.b("CORNICE", c - 1.41, c + 1.41, E_ + 4.58, E_ + 4.68, 0, .20, WHITE, bottom=True)
        for s in (-1, 1): a, b = sorted((c, c + s * (dw - .06))); leaf(w, a, b, E_, hd - .05, -.34, DOOR_RED, s)
        w.b("PAINT", c - dw, c + dw, hd - .06, hd, -.37, -.30, DOOR_RED, ends=False, bottom=True); w.q("METAL", c - .02, c + .02, E_ + .02, hd - .06, -.315, CHROME)
        for s in (-1, 1): a, b = sorted((c + s * (dw - .06), c + s * dw)); w.q("PAINT", a, b, E_, hd, -.30, DOOR_RED)
        T("STONE", [w.p(c - dw, E_, .05), w.p(c + dw, E_, .05), w.p(c + dw, E_, -.4), w.p(c - dw, E_, -.4)], mul(WHITE, .8), UP)
        for s, reg in ((-1, "WELCOME"), (1, "BIENV")):  # district notices and flood lights either side
            x = c + s * 1.80; S(reg, w.r(x - .165, x + .165, E_ + 1.21, E_ + 1.65, .015)); flood(w, x, E_ + 1.88)
        room(w, c - 1.75, c + 1.75, E_, E_ + 3.3, 3.1, "LOBBY", lights=1, wall="CREAMW", d0=-.38)
    LATER.append(draw)


def flood(w, u, v):
    w.b("METAL", u - .14, u + .14, v, v + .16, 0, .14, GREYST, bottom=True); E("white", w.r(u - .12, u + .12, v + .02, v + .14, .143), w.n)


def hall_door(w, c, pic="PINKDOOR"):
    """Painted pair of doors in the pavilion, with the tall light directly above the lintel."""
    a, b, v1 = c - .90, c + .90, F1 + 2.25; h = cut(w, (a, b, F1, v1))

    def draw():
        w.reveal("BRICK", h, .16, sill=False, head=False); S(pic, w.r(a + .05, b - .05, F1 + .02, v1 - .05, -.13)); w.b("PAINT", c - .012, c + .012, F1 + .02, v1 - .05, -.15, -.115, BLACK, top=False, ends=False)
        for x, e in ((a, a + .05), (b - .05, b)): w.b("PAINT", x, e, F1, v1, -.15, -.03, DOOR_RED, top=False)
        w.b("PAINT", a + .05, b - .05, v1 - .05, v1 + .0, -.15, -.03, DOOR_RED, ends=False, bottom=True); T("STONES", [w.p(a, F1, .02), w.p(b, F1, .02), w.p(b, F1, -.15), w.p(a, F1, -.15)], WHITE, UP)
        for x in (c - .18, c + .06): w.b("METAL", x, x + .10, F1 + .92, F1 + 1.20, -.13, -.09, CHROME)
        for x in (a - .35, b + .35): flood(w, x, F1 + 2.10)
    LATER.append(draw)


# ------------------------------------------------------------------------------------------------ openings, wall by wall
BW = 5.0                                                # a bank of five classroom lights
SIDE_C = (3.35, 9.25, 15.15)                            # west and east wings: three banks a floor, the middle one under the white awning
PAV_C = [PAV.L / 2 + k * 2.95 for k in range(-2, 3)]    # the five tall openings of the pavilion; the outer two are doors


def openings():
    global OBJ
    OBJ = "Sunnyside_Building"
    k = 0
    for w, flip in ((FRONT_W, False), (FRONT_E, True)):
        U = lambda a, b: (w.L - b, w.L - a) if flip else (a, b); c_ = lambda u: w.L - u if flip else u
        for band, f, c in ((W1, F1, C1), (W2, F2, C2)):
            low = f == F1
            for c0, (a, b) in ((4.95, (.40, 9.55)), (14.15, (9.65, 18.75))):
                bank(w, c_(c0), BW, band, lintel=low); LATER.append(lambda w=w, r=U(a, b), f=f, c=c, k=k, low=low: room(w, *r, f, c, 6.5, f"CLASS{k % 4}", desks=(4, 2) if low else None, lights=3)); k += 1
            bank(w, c_(w.L - 1.72), 1.20, band, 1, low); LATER.append(lambda w=w, r=U(18.85, w.L - .25), f=f, c=c, k=k: room(w, *r, f, c, 4.2, f"CLASS{k % 4}", (.55, 0, 1, 1), lights=1))
    for w, flip in ((WW, False), (EW, True)):
        off = w.L - 18.40
        for band, f, c in ((W1, F1, C1), (W2, F2, C2)):
            low = f == F1
            for i, c0 in enumerate(SIDE_C):
                cc = c0 + (off if flip else 0); bank(w, cc, BW, band, lintel=low, full=False); k += 1
                LATER.append(lambda w=w, cc=cc, f=f, c=c, k=k, low=low: room(w, cc - 2.9, cc + 2.9, f, c, 5.9, f"CLASS{k % 4}", (.0, 0, .68, 1) if k % 2 else (.32, 0, 1, 1), desks=(2, 1) if low else None))
    for w in (WPORT, EPORT):                            # side stair halls: scrolled portal, one tall window above
        c = w.L / 2; portal(w, c, True); tall(w, c, 1.90, E_ + 4.55, W2[1], (E_ + 5.35, E_ + 6.10), E_ + 6.95, sill=None)
        LATER.append(lambda w=w, c=c: room(w, c - 2.1, c + 2.1, E_ + 3.45, C2, 3.4, "HALL", (.0, .35, .24, 1), lights=1, wall="CREAMW"))
    for w in (ENTRY_W, ENTRY_E):                        # the two Salmon Street portals
        c = w.L / 2; portal(w, c); arch_window(w, c, .72, E_ + 4.68, E_ + 6.98)
        LATER.append(lambda w=w, c=c: room(w, c - 1.85, c + 1.85, E_ + 3.45, C2, 3.1, "HALL", (.3, .35, .52, 1), lights=1, wall="CREAMW"))
    for i, c in enumerate(PAV_C):
        if i in (0, 4): hall_door(PAV, c); tall(PAV, c, 1.80, F1 + 2.36, F1 + 6.20, (F1 + 3.30, F1 + 4.20), F1 + 5.08, sill=None)
        else: tall(PAV, c, 1.80, F1 + 1.72, F1 + 6.20, (F1 + 2.58, F1 + 3.42, F1 + 4.26), F1 + 5.08, sill="SOLDIER")
    for u in (2.85, PAV.L - 2.85): bank(PAV, u, .76, (E_ + 1.95, E_ + 3.45), 1)
    LATER.append(lambda: room(PAV, .45, PAV.L - .45, F1, F1 + 6.7, 6.6, "HALL", lights=3, wall="CREAMW"))
    LATER.append(lambda: [hall_table(4.6 + 2.72 * i, d) for i in range(7) for d in (-2.4,)])
    for band, f, c in ((W1, F1, C1), (W2, F2, C2)):     # yard walls: one bank on the north end, one each side of the auditorium, singles in the courts
        low = f == F1; bank(NE_N, 8.9, BW, band, lintel=low, full=False); LATER.append(lambda f=f, c=c, low=low: room(NE_N, 6.3, 11.5, f, c, 5.4, "CLASS2", (.2, 0, .8, 1), lights=1, desks=(2, 1) if low else None))
        for w in (CRT_EN, CRT_WN): cc = w.L / 2; bank(w, cc, BW, band, lintel=low, full=False); LATER.append(lambda w=w, cc=cc, f=f, c=c: room(w, cc - 3.3, cc + 3.3, f, c, 3.6, "CLASS1", (.15, 0, .85, 1), lights=1))
        for w in (CRT_E, CRT_W):
            for u in (2.9, 6.9): bank(w, u, 1.9, band, 2, low, full=False)
            LATER.append(lambda w=w, f=f, c=c: room(w, 1.2, 8.6, f, c, 2.8, "CLASS3", (.1, 0, .9, 1), lights=1))
        for i, u in enumerate((3.3, 9.1)): bank(ANX_W, u, 4.6, band, 4, low, full=False); LATER.append(lambda u=u, f=f, c=c, i=i, low=low: room(ANX_W, u - 2.8, u + 2.8, f, min(c, Y_AROOF - .15), 5.6, f"CLASS{2 * i}", (.05, 0, .75, 1), desks=(2, 1) if low else None, lights=1))
        for u in (4.0, 9.2): bank(ANX_E, u, 2.8, band, 3, low, full=False)
        LATER.append(lambda f=f, c=c: room(ANX_E, .6, 11.8, f, min(c, Y_AROOF - .15), 5.0, "CLASS3", lights=1))
    for w in (AUD_E, AUD_W):                            # auditorium: three tall lights a side
        for i in range(3): tall(w, 1.95 + i * 3.55, 1.75, E_ + 2.3, E_ + 6.3, (E_ + 3.3, E_ + 4.3), E_ + 5.3, key=False, slim=True)
        LATER.append(lambda w=w: room(w, .5, w.L - .5, F1, E_ + 6.9, 5.5, "HALL", (.05, 0, .55, 1), lights=2, wall="CREAMW"))


def hall_table(u, d):
    """Library tables in the pavilion, each with a green-shaded lamp glow overhead."""
    w = PAV; w.b("OAK", u - .75, u + .75, F1 + .68, F1 + .74, d - .45, d + .45); w.b("OAK", u - .09, u + .09, F1, F1 + .68, d - .09, d + .09, mul(WHITE, .6), top=False)
    for x in (u - .4, u + .4): w.q("CHAIR", x - .2, x + .2, F1 + .44, F1 + .90, d + .72, WHITE)


# ------------------------------------------------------------------------------------------------ masonry
CORN = [(0, Y_COR0), (.06, Y_COR0), (.06, Y_COR0 + .17), (.13, Y_COR0 + .22), (.13, Y_COR0 + .36), (.34, Y_COR0 + .47), (.34, Y_COR0 + .60), (0, Y_COR1)]


def base(w, top, lo=None, gaps=(), e0=0, e1=0):
    """Concrete foundation wall, buried 1.2 m below the lowest grade, proud of the brick with a weathered top edge."""
    d = .035; lo = Y_SKIRT if lo is None else lo; x = [-d * e0] + [g for p in sorted(gaps) for g in p[:2]] + [w.L + d * e1]
    for i, (a, b) in enumerate(zip(x, x[1:])):
        t = top if i % 2 == 0 else min(top, sorted(gaps)[i // 2][2]); w.q("CONC", a, b, lo, t, d)
        T("CONC", [w.p(a, t, d), w.p(b, t, d), w.p(min(b, w.L), t + .04, 0), w.p(max(a, 0), t + .04, 0)], WHITE, UP, w.u)
        if i % 2 == 0 and i and t > sorted(gaps)[i // 2 - 1][2]: T("CONC", [w.p(a, sorted(gaps)[i // 2 - 1][2], 0), w.p(a, sorted(gaps)[i // 2 - 1][2], d), w.p(a, t, d), w.p(a, t, 0)], WHITE, -w.u)
        if i % 2 == 0 and i < len(x) - 2 and t > sorted(gaps)[i // 2][2]: T("CONC", [w.p(b, sorted(gaps)[i // 2][2], 0), w.p(b, sorted(gaps)[i // 2][2], d), w.p(b, t, d), w.p(b, t, 0)], WHITE, w.u)


def parapet(w, lo, top, e0, e1, roof, col=COPING, t=.34):
    """Brick parapet with the red metal coping, and its back seen from the roof."""
    w.q("BRICK", 0, w.L, lo, top - .10)
    w.run("METAL", [(0, top - .12), (.05, top - .12), (.05, top), (-t, top + .02)], e0, e1, col); w.run("ROOF", [(-t, top + .02), (-t, roof - .02)], e0, e1, mul(WHITE, .9))


def masonry():
    global OBJ
    OBJ = "Sunnyside_Building"
    for i, w in enumerate(W):
        hs = HOLES.get(id(w), []); e0, e1 = MITRE[i]; street = i in STREET
        if i in OVER_AUD or i == OVER_ANX:
            lo = Y_AUD - .2 if i in OVER_AUD else Y_AROOF - .2; parapet(w, lo, Y_TOP, e0, e1, Y_ROOF); continue
        yard = not street or w is NE_N; b = Y_NBASE if yard else Y_BASE; doors = [(h[0], h[1], h[2]) for h in hs if h[2] <= b]
        base(w, b, gaps=doors, e0=e0, e1=e1)
        if street:
            w.skin("BRICK", 0, w.L, b - .05 if not doors else min(b, E_), Y_COR0, hs)
            for lo, hi in ((b + .06, b + .28), (W2[1], W2[1] + .22)):       # soldier courses above the base and at the upper window heads
                x = 0.0
                for g in sorted(h for h in hs if h[2] < hi and h[3] > lo) + [(w.L, w.L)]:
                    if g[0] - x > .05: w.q("SOLDIER", x, g[0], lo, hi, .008)
                    x = max(x, g[1])
            last = i == 19; w.run("STONES", CORN[:5], e0, 0 if last else e1); w.run("CORNICE", CORN[4:], e0, 0 if last else e1)
            if last: T("CORNICE", [w.p(w.L, v, d) for d, v in CORN], WHITE, w.u)
            if i == 0: T("CORNICE", [w.p(0, v, d) for d, v in CORN], WHITE, -w.u)
            parapet(w, Y_COR1 - .02, Y_TOP, e0, e1, Y_ROOF)
        else: w.skin("BRICK", 0, w.L, b - .05, Y_TOP - .5, hs); parapet(w, Y_TOP - .5, Y_TOP, e0, e1, Y_ROOF)
    # the 1952 addition, the auditorium and the stage block behind
    for w, top, roof, e0, e1 in ((ANX_W, Y_ANX, Y_AROOF, 1, 0), (ANX_N, Y_ANX, Y_AROOF, 1, 1), (ANX_E, Y_ANX, Y_AROOF, 0, 1), (AUD_E, Y_AUD, Y_AUD - .2, 0, 1), (AUD_N1, Y_AUD, Y_AUD - .2, 1, 0), (AUD_N2, Y_AUD, Y_AUD - .2, 0, 1),
                                 (AUD_W, Y_AUD, Y_AUD - .2, 1, 0), (STG_E, Y_STG, Y_STG - .3, 0, 1), (STG_N, Y_STG, Y_STG - .3, 1, 1), (STG_W, Y_STG, Y_STG - .3, 1, 0)):
        hs = HOLES.get(id(w), []); base(w, Y_BASE if w is ANX_W else Y_NBASE, e0=e0, e1=e1, gaps=[(h[0], h[1], h[2]) for h in hs if h[2] <= Y_NBASE]); w.skin("BRICK", 0, w.L, Y_BASE - .05 if w is ANX_W else Y_NBASE - .05, top - .5, hs); parapet(w, top - .5, top, e0, e1, roof, t=.25)
    parapet(AUD_GABLE, Y_STG - .5, Y_AUD, 0, 0, Y_AUD - .2, t=.25)
    for fn in LATER: fn()
    ornament()


def ornament():
    """Cast-stone panels, swags, the cornerstone, and the outlined blind walls beside the side doors."""
    for w in (ENTRY_W, ENTRY_E): c = w.L / 2; w.b("STONES", c - .62, c + .62, E_ + 9.72, E_ + 10.06, 0, .035, WHITE, bottom=True)
    for c in (PAV_C[0], PAV_C[2], PAV_C[4]):            # interlaced parapet panels
        w = PAV; w.b("STONES", c - 1.22, c + 1.22, E_ + 9.52, E_ + 10.26, 0, .035, WHITE, bottom=True); S("LATTICE", w.r(c - 1.14, c + 1.14, E_ + 9.57, E_ + 10.22, .038))
    for c in (2.85, PAV.L - 2.85):
        w = PAV; w.b("STONES", c - .84, c + .84, E_ + 6.32, E_ + 7.38, 0, .045, WHITE, bottom=True); w.b("STONES", c - .90, c + .90, E_ + 7.38, E_ + 7.47, 0, .11, WHITE, bottom=True); S("CARTOUCHE", w.r(c - .76, c + .76, E_ + 6.38, E_ + 7.33, .048))
    S("CORNERST", PAV.r(.10, .86, Y_BASE + .06, Y_BASE + .50, .012)); flood(PAVS_W, PAVS_W.L * .62, E_ + 7.0); flood(PAVS_E, PAVS_E.L * .38, E_ + 7.0)
    for w, a in ((WBLIND, 1.15), (EBLIND, 1.15)):       # nested brick outlines with cream corner tiles (flickr 2045257637)
        x0, x1, v0, v1 = a, w.L - a, E_ + 1.15, E_ + 7.55
        for k, t in ((0, .11), (.55, .22)):
            p, q, r, s_ = x0 + k, x1 - k, v0 + k, v1 - k
            for u0, u1, lo, hi, lie in ((p, q, r, r + t, 1), (p, q, s_ - t, s_, 1), (p, p + t, r + t, s_ - t, 0), (q - t, q, r + t, s_ - t, 0)): w.b("SOLDIER" if k else "BRICK", u0, u1, lo, hi, 0, .022, mul(WHITE, .82 if k else 1.12), ends=not lie, top=lie, bottom=lie)
        for u in (x0 + .17, x1 - .45):
            for v in (v0 + .17, v1 - .45): S("TILE", w.r(u, u + .28, v, v + .28, .006))
    S("ACCESS", EPORT.r(.28, .58, E_ + 2.25, E_ + 2.55, .012))


# ------------------------------------------------------------------------------------------------ roofs
ox = lambda px, py: (-563.10 + px * .061050, -506.82 + py * .060948)          # pixel of the 2024 ortho export -> world x, z


def build_roof():
    global OBJ
    OBJ = "Sunnyside_Roof"
    R = lambda y, *rects: [T("ROOF", [(a, y, d), (b, y, d), (b, y, c), (a, y, c)], WHITE, UP) for a, b, c, d in rects]
    R(Y_ROOF, (-552.9, -533.63, -460.87, -450.81), (-553.0, -537.22, -450.81, -429.99), (-537.22, -526.16, -447.0, -429.99), (-534.93, -526.16, -449.86, -447.0), (-526.16, -500.56, AUD_S, -429.15), (-525.65, -500.24, -429.15, -424.43),
      (-529.94, -525.65, -429.99, -429.15), (-500.56, -496.17, -429.9, -429.26), (-500.56, -488.37, -446.59, -429.9), (-500.56, -490.66, -449.6, -446.59), (-488.37, -472.9, -450.69, -429.9), (-492.1, -472.78, -460.8, -450.69),
      (-553.46, -553.0, -442.47, -437.62), (-472.9, -472.55, -441.74, -437.03))
    R(Y_AROOF, (-552.8, -533.75, -473.2, -460.87)); R(Y_STG - .3, (-518.55, -508.65, -470.15, -460.95))
    x0, x1, z0 = -526.14, -500.63, -460.86; y0, y1 = Y_AUD - .15, Y_AUD + .80; a, b, c = x0 + 1.5, x1 - 1.5, z0 + 5.1                                     # auditorium: low crown falling to the north and the sides
    for P in ([(a, y1, AUD_S), (b, y1, AUD_S), (b, y1, c), (a, y1, c)], [(x0, y0, AUD_S), (a, y1, AUD_S), (a, y1, c), (x0, y0, z0)], [(x1, y0, AUD_S), (b, y1, AUD_S), (b, y1, c), (x1, y0, z0)], [(x0, y0, z0), (a, y1, c), (b, y1, c), (x1, y0, z0)]): T("ROOF", P, WHITE, UP)
    for px, py in ((797, 875), (875, 875), (733, 950), (797, 950), (875, 950), (938, 950), (733, 1021), (797, 1021), (875, 1021), (938, 1021)):           # ten skylights over the auditorium
        x, z = ox(px, py); lid(x, z, y1, 2.5, 2.5, .38)
    x, z = ox(751, 1141); lid(x, z, Y_ROOF, 4.9, 1.6, .45); x, z = ox(342, 742); lid(x, z, Y_AROOF, 1.5, 1.5, .55)
    for px, py, sx, sz in ((307, 885, .8, 1.5), (368, 885, .8, 1.5), (307, 1057, .8, 1.5), (327, 1136, 2.1, .8), (478, 1136, 1.2, .8), (997, 1207, 1.1, 2.5), (997, 1288, 1.1, 2.3), (1300, 885, .8, 1.4), (1360, 885, .8, 1.4), (1360, 1035, .8, 1.5), (1170, 1136, 2.6, .8), (1370, 1140, 1.3, .7)):
        x, z = ox(px, py); box("METAL", (x, Y_ROOF + .42, z), (sx, .84, sz), GALV); S("VENT", [(x - sx * .42, Y_ROOF + .15, z + sz / 2 + .006), (x + sx * .42, Y_ROOF + .15, z + sz / 2 + .006), (x + sx * .42, Y_ROOF + .72, z + sz / 2 + .006), (x - sx * .42, Y_ROOF + .72, z + sz / 2 + .006)])
    for px, py, y in ((307, 920, Y_ROOF), (1362, 925, Y_ROOF), (800, 635, Y_STG - .3), (868, 635, Y_STG - .3)):                                           # mushroom fans
        x, z = ox(px, py); tube("METAL", (x, y, z), (x, y + .35, z), .24, .24, 7, GALV); tube("METAL", (x, y + .33, z), (x, y + .62, z), .48, .12, 8, GALV, True)
    for px, py in ((665, 1200), (740, 1212), (930, 1212), (665, 1243), (665, 1295), (415, 1012), (1225, 1212), (1425, 1002)): x, z = ox(px, py); tube("METAL", (x, Y_ROOF, z), (x, Y_ROOF + .7, z), .07, .07, 4, GREYST, True)
    x, z = ox(835, 728); w = 1.05; c = [(x - w, z + w), (x + w, z + w), (x + w, z - w), (x - w, z - w)]                                                   # boiler chimney between the auditorium and the stage block
    for p, q in zip(c, c[1:] + c[:1]): ww = Wall(p, q); ww.q("BRICK", 0, ww.L, Y_STG - .5, Y_CHIM - .25); ww.run("STONES", [(0, Y_CHIM - .25), (.08, Y_CHIM - .2), (.08, Y_CHIM), (-.3, Y_CHIM + .04)], 1, 1)
    E("black", [(x - w + .3, Y_CHIM + .03, z + w - .3), (x + w - .3, Y_CHIM + .03, z + w - .3), (x + w - .3, Y_CHIM + .03, z - w + .3), (x - w + .3, Y_CHIM + .03, z - w + .3)], UP)


def lid(x, z, y, sx, sz, h):
    """Curb-mounted skylight with a ribbed translucent top."""
    box("METAL", (x, y + h / 2, z), (sx, h, sz), OFFWHITE, skip="bt"); S("SKYLIGHT", [(x - sx / 2, y + h, z + sz / 2), (x + sx / 2, y + h, z + sz / 2), (x + sx / 2, y + h, z - sz / 2), (x - sx / 2, y + h, z - sz / 2)])


# ------------------------------------------------------------------------------------------------ steel stairs, awning, yard doors
def fire_stair(w, u0, u1, door, run_to, g, out=1.55):
    """Red steel landing at the upper floor with a flight running down along the wall (kptv.com, October 2026)."""
    v = F2 - .02; s = 1 if run_to > u1 else -1; a = u1 if s > 0 else u0
    w.b("DECK", u0, u1, v - .12, v, .05, out, STAIR_RED, bottom=True); slab(w.p(u0, v, out / 2), w.p(u1, v, out / 2), out, .14)
    for u in (u0 + .08, u1 - .08): w.b("STEEL", u - .05, u + .05, g - .3, v - .12, out - .15, out - .05, STAIR_RED, top=False); mark("POLE", w.p(u, g, out - .1), None, (.2, v - g, .2))
    rails = lambda P, Q: [tube("STEEL", P + UP * h, Q + UP * h, .024, .024, 3, STAIR_RED) for h in (.36, .72, 1.08)]
    rails(w.p(u0, v, out - .03), w.p(u1, v, out - .03)); rails(w.p(u0 if s > 0 else u1, v, .05), w.p(u0 if s > 0 else u1, v, out - .03))
    n = math.ceil((v - g) / .21); dx = (run_to - a) / n; dv = (v - g) / n; i0, i1 = .12, out - .10
    for k in range(n):
        x0, x1 = sorted((a + dx * k, a + dx * (k + 1))); y = v - dv * (k + 1); T("DECK", [w.p(x0, y, i0), w.p(x1, y, i0), w.p(x1, y, i1), w.p(x0, y, i1)], STAIR_RED, UP)
        T("DECK", [w.p(a + dx * k, y, i0), w.p(a + dx * k, y, i1), w.p(a + dx * k, y + dv, i1), w.p(a + dx * k, y + dv, i0)], mul(STAIR_RED, .8), w.u * s)
    for d in (i0, i1):                                  # closed plate strings with slatted guards, as in the picture
        for o in (-1, 1): T("DECK", [w.p(a, v - .30, d + .02 * o), w.p(run_to, g - .05, d + .02 * o), w.p(run_to, g + .22, d + .02 * o), w.p(a, v + .05, d + .02 * o)], STAIR_RED, w.n * o)
        rails(w.p(a, v, d), w.p(run_to, g, d))
    slab(w.p(a, v, out / 2), w.p(run_to, g, out / 2), out - .2, .14)
    c = door; w.b("PAINT", c - .56, c + .56, F2, F2 + 2.2, 0, .05, DOOR_RED, top=True); leaf(w, c - .48, c + .48, F2 + .02, F2 + 2.12, .055, DOOR_RED, 1, False); w.q("PAINT", c - .25, c + .25, F2 + 1.2, F2 + 1.85, .062, BLACK)


def yard_side():
    global OBJ
    OBJ = "Sunnyside_Yard"
    w = ANX_N; g = dem(*w.xz(14.0, .8)) + .06; c, top = 13.2, g + 3.35                                                                              # blue surround with pale reveals, mural on the basement wall
    for s in (-1, 1): a, b = sorted((c + s * 1.05, c + s * 1.35)); w.b("PAINT", a, b, g - .4, top, 0, .95, BLUE, top=True, ends="l" if s < 0 else "r"); T("PAINT", [w.p(c + s * 1.05, g - .1, .04), w.p(c + s * 1.05, g - .1, .95), w.p(c + s * 1.05, top - .3, .95), w.p(c + s * 1.05, top - .3, .04)], CREAM, w.u * -s)
    w.b("PAINT", c - 1.05, c + 1.05, top - .30, top, 0, .95, BLUE, ends=False, bottom=True); S("BLUEDOOR", w.r(c - 1.05, c + 1.05, g, top - .30, .05)); flood(w, c, top + .25)
    S("MURAL", w.r(.55, .55 + 10.2, g + .05, g + .05 + 10.2 * 224 / 1536, .042)); w.b("PAINT", .0, .5, g - .3, Y_NBASE, .03, .045, BLUE, top=False); w.b("PAINT", 10.8, c - 1.35, g - .3, Y_NBASE, .03, .045, BLUE, top=False)
    fire_stair(w, 14.75, 17.6, 16.2, w.L + 4.2, dem(-556.9, -473.9) + .05)
    w = NE_N; g = dem(*w.xz(14.8, .8)) + .06; fire_stair(w, 11.9, 15.6, 13.3, 7.4 - 3.0, g)
    w.b("PAINT", 16.6, 18.6, g, g + 2.25, .0, .06, DOOR_RED); [leaf(w, a, a + .92, g + .02, g + 2.15, .066, DOOR_RED, s) for a, s in ((16.68, -1), (17.60, 1))]; flood(w, 17.6, g + 2.5)
    w = STG_N; g = dem(*w.xz(5, .6)) + .06
    for u in (2.0, 7.9): w.b("METAL", u - .8, u + .8, E_ + 2.6, E_ + 3.8, 0, .05, GALV, bottom=True); S("VENT", w.r(u - .72, u + .72, E_ + 2.66, E_ + 3.74, .055))
    w.b("PAINT", 4.1, 5.9, g, g + 2.25, 0, .06, DOOR_RED); [leaf(w, a, a + .84, g + .02, g + 2.15, .066, DOOR_RED, s, False) for a, s in ((4.15, -1), (5.01, 1))]
    w = AUD_N1; w.b("PAINT", .55, 1.75, F1, F1 + 2.25, 0, .06, DOOR_RED); leaf(w, .65, 1.65, F1 + .02, F1 + 2.15, .066, DOOR_RED, 1); flood(w, 1.15, F1 + 2.5)
    for w, u in ((CRT_WN, .25), (CRT_EN, CRT_EN.L - .25), (ANX_E, .3), (EW, .35), (WW, .35)): tube("METAL", w.p(u, E_ - .6, .09), w.p(u, Y_COR0 - .1 if w in (EW, WW) else E_ + 8.1, .09), .05, .05, 5, srgb(120, 60, 48))                   # downpipes
    w = WW; c = SIDE_C[1]; v = W1[1] + .30; P = [(c - 2.65, 0, v), (c + 2.65, 0, v), (c + 2.15, 1.25, v - .62), (c - 2.15, 1.25, v - .62)]                    # white awning over the middle west bank (2024 ortho)
    for o in (UP, -UP): T("PAINT", [w.p(u, y - (.03 if o is not UP else 0), d) for u, d, y in P], OFFWHITE if o is UP else mul(OFFWHITE, .7), o)
    for a, b, d in ((0, 3, -1), (1, 2, 1)): T("PAINT", [w.p(P[a][0], v, 0), w.p(P[a][0], v - .85, 0), w.p(P[b][0], v - .80, 1.25), w.p(P[b][0], v - .62, 1.25)], OFFWHITE, w.u * d)
    w.b("PAINT", c - 2.15, c + 2.15, v - .82, v - .62, 1.24, 1.26, OFFWHITE, bottom=True)


# ------------------------------------------------------------------------------------------------ school grounds
gy = lambda x, z, lift=.10: dem(x, z) + lift


def drape(name, x0, x1, z0, z1, lift=.10, col=WHITE, step=6.5):
    """Ground cover laid on the DEM, with a turned-down edge so no gap opens over the coarser terrain mesh."""
    X, Z = (np.linspace(a, b, max(1, round((b - a) / step)) + 1) for a, b in ((x0, x1), (z0, z1))); P = lambda x, z, k=0.0: (x, gy(x, z, lift) - k, z)
    for a, b in zip(X, X[1:]):
        for c, d in zip(Z, Z[1:]): T(name, [P(a, d), P(b, d), P(b, c), P(a, c)], col, UP)
        for z, o in ((z0, -1), (z1, 1)): T(name, [P(a, z, .25), P(b, z, .25), P(b, z), P(a, z)], col, (0, 0, o))
    for c, d in zip(Z, Z[1:]):
        for x, o in ((x0, -1), (x1, 1)): T(name, [P(x, c, .25), P(x, d, .25), P(x, d), P(x, c)], col, (o, 0, 0))


PATHS = []


def path(A, B, width, n=3):
    """Concrete walk from A to B (x, y, z): deck, edges and a matching FLOOR collider."""
    A, B = V(*A), V(*B); f = unit(V(B[0] - A[0], 0, B[2] - A[2])); s = np.cross(f, UP) * width / 2; PATHS.append((A, B, width)); dn = UP * .45
    T("WALK", [A - s, B - s, B + s, A + s], WHITE, UP)
    for a, b, o in ((A - s, B - s, -s), (A + s, B + s, s), (A - s, A + s, -f), (B - s, B + s, f)): T("WALK", [a - dn, b - dn, b, a], mul(WHITE, .85), o)
    slab(A, B, width)


def pipe_rail(pts, col=RAIL_RED, h=(.45, .88), posts=True):
    """Two-line pipe handrail through a list of ground points."""
    P = [V(*p) for p in pts]
    for a, b in zip(P, P[1:]):
        for k in h: tube("STEEL", a + UP * k, b + UP * k, .025, .025, 3, col)
        m = (a + b) / 2; d = unit(V(b[0] - a[0], 0, b[2] - a[2])); mark("PROP", m + UP * .45, np.c_[np.cross(UP, d), UP, d], (.08, .95, float(np.linalg.norm(b - a))))
    if posts: [tube("STEEL", p - UP * .15, p + UP * (h[-1] + .02), .03, .03, 3, col) for p in P]


def shrub(x, z, r, h, col=LEAF, name="LEAF", n=6, y=None):
    """Faceted evergreen mound: three jittered rings and a crown."""
    y = gy(x, z, .04) if y is None else y; t0 = RNG.random() * 6; P = []
    for k, e in ((.78, 0), (1.0, .38), (.72, .78)): P += [(x + r * k * RNG.uniform(.88, 1.12) * math.cos(t0 + 2 * math.pi * i / n), y + h * e * RNG.uniform(.93, 1.07), z + r * k * RNG.uniform(.88, 1.12) * math.sin(t0 + 2 * math.pi * i / n)) for i in range(n)]
    P.append((x, y + h, z)); fs = [(j * n + i, (j + 1) * n + i, (j + 1) * n + (i + 1) % n, j * n + (i + 1) % n) for j in range(2) for i in range(n)] + [(2 * n + i, 3 * n, 2 * n + (i + 1) % n) for i in range(n)]
    mat = BAND_OF[name]; bands, rows = SHEETS[mat]; y0, y1 = rows[name]; _, hm, wm, _ = bands[name]; u0 = RNG.random()
    emit(mat, P, [(u0 + 2 * math.pi * r * abs(2 * (i % n) / n - 1) * .5 / wm, 1 - (y1 - 3 - min(.97, (i // n) * .33) * min(1, h * 1.2 / hm) * (y1 - y0 - 6)) / N) for i in range(len(P))], [mul(col, (.55, .85, 1.05, 1.15)[i // n]) for i in range(len(P))], fs, True)


def tuft(x, z, h, col=LEAF, n=6, spread=.55, y=None, half=.04):
    """Sedge, lily or kale: a fan of two-sided blades."""
    y = gy(x, z, .06) if y is None else y; t0 = RNG.random() * 6
    for i in range(n):
        a = t0 + 2 * math.pi * i / n; c, s = math.cos(a), math.sin(a); k = h * RNG.uniform(.8, 1.15); q = [(x - s * half, y, z + c * half), (x + s * half, y, z - c * half), (x + c * k * spread, y + k, z + s * k * spread)]
        for o in (1, -1): T("LEAF", q[::o], mul(col, .8 if o < 0 else 1))


def bloom(x, z, r, kind, h=.42, y=None):
    """Flowering clump: a leafy drum under a painted dome of blossom."""
    y = gy(x, z, .04) if y is None else y; mat, (X, Y, RW, RH) = REGIONS[f"FLOWER{kind}"]; n = 6; t0 = RNG.random() * 6; ring = lambda k, e: [(x + r * k * math.cos(t0 + i * math.pi / 3), y + e, z + r * k * math.sin(t0 + i * math.pi / 3)) for i in range(n)]
    tube("LEAF", (x, y, z), (x, y + h * .36, z), r * .98, r * .90, 6, LEAF_D); P = ring(.99, h * .32) + [(x, y + h * .74, z)]
    emit(mat, P, [((X + RW * (.5 + .46 * math.cos(i * math.pi / 3) * (i < n))) / N, 1 - (Y + RH * (.5 + .46 * math.sin(i * math.pi / 3) * (i < n))) / N) for i in range(n + 1)], WHITE, [(i, n, (i + 1) % n) for i in range(n)], True)


def rock(x, z, r):
    shrub(x, z, r, r * RNG.uniform(.7, 1.0), mul(ROCK, RNG.uniform(.75, 1.05)), "PEBBLE", 4)


def bed(x, z, sx, sz, crop, label=None, h=.48):
    """Raised cedar bed: two planks a side, corner posts, soil and a crop."""
    y = gy(x, z, 0); t = y + h
    c = [(x - sx / 2, z + sz / 2), (x + sx / 2, z + sz / 2), (x + sx / 2, z - sz / 2), (x - sx / 2, z - sz / 2)]
    for p, q in zip(c, c[1:] + c[:1]): w = Wall(p, q); w.q("WOOD", 0, w.L, y - .2, t, 0, CEDAR_G); w.run("WOOD", [(0, t), (-.09, t)], 1, 1, CEDAR)
    T("SOIL", [(x - sx / 2, t - .07, z + sz / 2), (x + sx / 2, t - .07, z + sz / 2), (x + sx / 2, t - .07, z - sz / 2), (x - sx / 2, t - .07, z - sz / 2)], WHITE, UP); mark("PROP", (x, y + h / 2, z), None, (sx + .08, h, sz + .08))
    nx, nz = max(2, round(sx / .78)), max(2, round(sz / .78))
    for i in range(nx):
        for j in range(nz):
            a, b = x - sx / 2 + sx * (i + .5) / nx, z - sz / 2 + sz * (j + .5) / nz
            if crop == "kale": tuft(a, b, .38, SAGE if (i + j) % 2 else LEAF, 3, .7, t - .08, .09)
            elif crop == "bean":
                if (i + j) % 2 == 0: tuft(a, b, .42, LEAF_L, 4, .5, t - .08, .07)
            elif (i + j) % 2 == 0: bloom(a, b, .25, (i + j // 2) % 4, .34, t - .08)
    if crop == "bean":                                  # bean teepee
        for a in range(4): tube("WOOD", (x + .45 * math.cos(a * 1.571 + .8), t - .1, z + .45 * math.sin(a * 1.571 + .8)), (x + .03 * math.cos(a), t + 1.5, z), .014, .010, 3, CEDAR)
    if label is not None:
        lx, lz = x, z + sz / 2 + .05; tube("WOOD", (lx, y, lz), (lx, t + .30, lz), .018, .018, 4, CEDAR); box("WOOD", (lx, t + .36, lz + .02), (.46, .28, .03), CEDAR_D, skip=""); S(f"BED{label}", [(lx - .21, t + .24, lz + .037), (lx + .21, t + .24, lz + .037), (lx + .21, t + .48, lz + .037), (lx - .21, t + .48, lz + .037)])


def steps(c):
    """Six concrete steps between battered cheek walls, with the fluted urn on the right-hand cheek (Commons, June 2011)."""
    w = PAV; top = F1 - .02; land, tread, n = 1.20, .34, 6; out = land + tread * (n - 1); g = walk(*w.xz(c, out)) - .06; r = (top - g) / n; a, b = c - 1.20, c + 1.20
    T("CONC", [w.p(a, top, .03), w.p(b, top, .03), w.p(b, top, land), w.p(a, top, land)], WHITE, UP)
    for k in range(n):
        d = land + tread * k; y = top - r * k; w.q("CONC", a, b, y - r - (.3 if k == n - 1 else 0), y, d, mul(WHITE, .86))
        if k < n - 1: T("CONC", [w.p(a, y - r, d), w.p(b, y - r, d), w.p(b, y - r, d + tread), w.p(a, y - r, d + tread)], WHITE, UP)
    for s in (-1, 1):
        u = b if s > 0 else a - .36; lo = g - .5; hi, lw = top + .42, g + .58
        for (d0, v0), (d1, v1) in (((.03, hi), (1.15, hi)), ((1.15, hi), (2.05, lw)), ((2.05, lw), (out + .25, lw))):
            for x, o in ((u, -w.u), (u + .36, w.u)): T("CONC", [w.p(x, lo, d0), w.p(x, lo, d1), w.p(x, v1, d1), w.p(x, v0, d0)], WHITE, o)
            T("CONC", [w.p(u, v0, d0), w.p(u + .36, v0, d0), w.p(u + .36, v1, d1), w.p(u, v1, d1)], WHITE, UP)
        w.q("CONC", u, u + .36, lo, lw, out + .25)
        w.b("CONC", u - .04, u + .40, lw, lw + .10, 2.02, out + .30, mul(WHITE, 1.1)); solid(w, u, u + .36, lo, hi, .03, 1.6); solid(w, u, u + .36, lo, lw + .1, 1.6, out + .28)
        pipe_rail([w.p(u + (.05 if s > 0 else .31) - s * .12, top, .55), w.p(u + (.05 if s > 0 else .31) - s * .12, top, land), w.p(u + (.05 if s > 0 else .31) - s * .12, g, out)], GREYST, (.86,))
    q = w.p(b + .18, top + .42, .62); tube("STONES", q, q + UP * .07, .20, .20, 6, WHITE, True); tube("STONES", q + UP * .07, q + UP * .17, .08, .07, 6); tube("STONES", q + UP * .17, q + UP * .46, .09, .34, 8); tube("STONES", q + UP * .46, q + UP * .52, .36, .36, 8); tuft(q[0], q[2], .42, SAGE, 6, .75, q[1] + .46); T("SOIL", [q + V(.33 * math.cos(t), .48, .33 * math.sin(t)) for t in np.arange(8) * math.pi / 4], WHITE, UP)
    slab(w.p(c, top, .0), w.p(c, top, land), 2.4); slab(w.p(c, top, land), w.p(c, g, land + tread * n), 2.4); e = w.p(c, g, out); path(e, (e[0], walk(e[0], Z_WALK), Z_WALK), 2.4)


def cedar_sign(x, z):
    """The carved and painted sign on two cedar posts."""
    y = gy(x, z, 0); b = y + .78
    for s in (-1, 1): box("WOOD", (x + s * .33, y + .55, z - .05), (.14, 1.5, .10), CEDAR, skip="bt")
    box("WOOD", (x, b + .72, z), (1.06, 1.46, .09), CEDAR_D, skip=""); w = Wall((x - .5, z + .046), (x + .5, z + .046)); S("CEDARSIGN", w.r(0, 1.0, b + .02, b + 1.42))
    S("CEDARSIGN", Wall((x + .5, z - .046), (x - .5, z - .046)).r(0, 1.0, b + .02, b + 1.42)); mark("PROP", (x, y + 1.1, z), None, (1.1, 2.3, .22))


def hen_run():
    """Cedar and wire run along the west front with its tin-roofed coop (flickr 3980034429 and 8420082431)."""
    w = FRONT_W; d = 2.25; a, b = 2.2, 17.6; g = lambda u, e=d: gy(*w.xz(u, e), .08); n = 8; top = 1.18
    for i in range(n + 1): u = a + (b - a) * i / n; w.b("WOOD", u - .045, u + .045, g(u) - .25, g(u) + top, d - .05, d + .05, CEDAR)
    for i in range(n):
        p, q = a + (b - a) * i / n, a + (b - a) * (i + 1) / n
        for lo, hi in ((.0, .12), (top - .02, top + .08)): T("WOOD", [w.p(p, g(p) + lo, d + .055), w.p(q, g(q) + lo, d + .055), w.p(q, g(q) + hi, d + .055), w.p(p, g(p) + hi, d + .055)], CEDAR, w.n)
        T("WOOD", [w.p(p, g(p) + top + .08, d - .06), w.p(q, g(q) + top + .08, d - .06), w.p(q, g(q) + top + .08, d + .06), w.p(p, g(p) + top + .08, d + .06)], CEDAR, UP); glass([w.p(p, g(p) + .12, d), w.p(q, g(q) + .12, d), w.p(q, g(q) + top, d), w.p(p, g(p) + top, d)], w.n)
    solid(w, a, b, g(10) - .1, g(10) + top + .08, d - .06, d + .06, "PROP"); w.b("WOOD", a - .04, a + .04, g(a) - .2, g(a) + top, .05, d, CEDAR, ends=True)
    u0, u1 = 17.7, 20.3; y = g(19, 1.2)                 # the coop
    for u in (u0, u1 - .1):
        for e in (.35, 2.05): w.b("WOOD", u, u + .1, y - .2, y + 2.05 - .22 * (e > 1), e - .05, e + .05, CEDAR, top=False)
    w.b("WOOD", u0 + .06, u1 - .06, y + .55, y + 1.35, .4, 2.0, CEDAR, bottom=True); w.b("WOOD", u0 + .06, u1 - .06, y + 1.52, y + 1.62, .4, 2.02, CEDAR, bottom=True); glass(w.r(u0 + .1, u1 - .1, y + .02, y + .55, 2.0), w.n); glass(w.r(u0 + .1, u1 - .1, y + 1.35, y + 1.80, 2.0), w.n)
    for o, k in ((UP, 0), (-UP, -.03)): T("DECK", [w.p(u0 - .25, y + 1.84 + k, 2.45), w.p(u1 + .25, y + 1.84 + k, 2.45), w.p(u1 + .25, y + 2.16 + k, .1), w.p(u0 - .25, y + 2.16 + k, .1)], GALV, o)
    w.b("WOOD", u0 - .25, u1 + .25, y + 1.74, y + 1.84, 2.38, 2.44, CEDAR, bottom=True); solid(w, u0, u1, y, y + 2.1, .1, 2.2, "PROP")
    for u, e, col, yaw in ((6.1, 3.2, HEN, .5), (7.0, 3.5, HEN, 2.6), (9.4, 1.3, HENW, 1.2)): hen(*w.xz(u, e), col, yaw)
    x, z = w.xz(4.2, 4.1); y = gy(x, z); box("WOOD", (x, y + .3, z), (.04, .75, .03), CEDAR); S("HERBS", [(x - .30, y + .62, z + .03), (x + .30, y + .56, z + .03), (x + .32, y + 1.0, z + .03), (x - .28, y + 1.06, z + .03)]); box("WOOD", (x, y + .81, z + .005), (.52, .36, .03), DOOR_RED, skip="")


def hen(x, z, col, yaw):
    y = gy(x, z, .08); R = rot_y(yaw); q = lambda a, b, c: V(x, y, z) + R @ V(a, b, c); tube("PAINT", q(-.17, .22, 0), q(.06, .20, 0), .05, .11, 6, col); tube("PAINT", q(.06, .20, 0), q(.17, .30, 0), .11, .05, 6, col); tube("PAINT", q(.16, .28, 0), q(.19, .41, 0), .05, .035, 5, col, True)
    tube("PAINT", q(-.16, .22, 0), q(-.28, .38, 0), .055, .02, 4, mul(col, .45)); tube("PAINT", q(.21, .39, 0), q(.27, .375, 0), .016, 0, 3, YELLOW); box("PAINT", q(.19, .435, 0), (.06, .04, .014), DOOR_RED, yaw=yaw)
    for s in (-1, 1): tube("PAINT", q(.02, 0, s * .045), q(.02, .13, s * .04), .010, .010, 3, YELLOW)


def bike(x, z, yaw, col):
    y = gy(x, z, .03); R = rot_y(yaw); q = lambda a, b, c=0.0: V(x, y, z) + R @ V(a, b, c); n = 8; A = [2 * math.pi * i / n for i in range(n)]
    for cx in (-.52, .52):
        for s in (-1, 1): P = [q(cx + r * math.cos(t), .34 + r * math.sin(t), s * .012) for r in (.335, .285) for t in A]; [T("PAINT", [P[i], P[(i + 1) % n], P[n + (i + 1) % n], P[n + i]], BLACK, R @ V(0, 0, s)) for i in range(n)]
    for a, b in (((-.52, .34), (-.12, .30)), ((-.52, .34), (-.20, .78)), ((-.12, .30), (-.22, .86)), ((-.12, .30), (.36, .76)), ((-.19, .74), (.34, .80)), ((.52, .34), (.33, .92))): tube("PAINT", q(*a), q(*b), .019, .019, 3, col)
    tube("PAINT", q(.33, .93, -.25), q(.33, .93, .25), .014, .014, 3, BLACK); box("PAINT", q(-.23, .88), (.24, .05, .12), BLACK, yaw=yaw)


def racks(x0, z0, dx, dz, n, yaw, bikes):
    """Row of steel staples set in the asphalt, with a few bicycles."""
    R = rot_y(yaw)
    for i in range(n):
        x, z = x0 + dx * i, z0 + dz * i; y = gy(x, z, 0); P = [V(x, y, z) + R @ V(e, h, 0) for e, h in ((-.40, -.15), (-.40, .74), (-.30, .86), (.30, .86), (.40, .74), (.40, -.15))]
        for a, b in zip(P, P[1:]): tube("METAL", a, b, .028, .028, 3, GALV)
        mark("PROP", (x, y + .43, z), R, (.86, .88, .10))
        if i in bikes: bike(x + .17 * (dx != 0) + .05, z + .17 * (dz != 0), yaw + (.05 if i % 2 else -.06), bikes[i]); mark("PROP", (x + .2 * (dx != 0), y + .5, z + .2 * (dz != 0)), R, (1.7, 1.0, .35))


def post(name, x0, z0, y0, y1, r, col, n=6):
    tube(name, (x0, y0, z0), (x0, y1, z0), r, r, n, col); mark("POLE", (x0, dem(x0, z0), z0), None, (2 * r, y1 - dem(x0, z0), 2 * r))


def picnic(x, z, yaw):
    y = gy(x, z, .12); R = rot_y(yaw); q = lambda a, b, c: V(x, y, z) + R @ V(a, b, c)
    box("WOOD", q(0, .74, 0), (1.8, .06, .75), CEDAR, yaw=yaw, skip="");
    for s in (-1, 1):
        box("WOOD", q(0, .44, s * .68), (1.8, .05, .26), CEDAR, yaw=yaw, skip="")
        for e in (-.6, .6): tube("WOOD", q(e, 0, s * .66), q(e, .72, s * .18), .045, .045, 4, CEDAR_D)
    for e in (-.6, .6): box("WOOD", q(e, .40, 0), (.05, .09, 1.4), CEDAR_D, yaw=yaw)
    mark("PROP", q(0, .40, 0), R, (1.8, .80, 1.6))


def play_shed():
    """B2: the covered play court, a gabled shingle roof on steel posts, open on all four sides."""
    X, Z = [p[0] for p in SHED], [p[1] for p in SHED]; x0, x1, z0, z1 = min(X), max(X), min(Z), max(Z); zc = (z0 + z1) / 2; g = max(dem(x, z) for x in (x0, x1) for z in (z0, z1)); ev, rg = g + 3.05, g + 4.75; i = .55
    drape("WALK", x0 + .2, x1 - .2, z0 + .2, z1 - .2, .12)
    for a, b in ((z1, 1), (z0, -1)):
        T("SHINGLE", [(x0, ev, a), (x1, ev, a), (x1, rg, zc), (x0, rg, zc)], srgb(206, 208, 212), (0, 1, b)); T("WOOD", [(x0, ev - .10, a), (x1, ev - .10, a), (x1, rg - .10, zc), (x0, rg - .10, zc)], CEDAR, (0, -1, -b))
        T("WOOD", [(x0, ev - .18, a), (x1, ev - .18, a), (x1, ev, a), (x0, ev, a)], CEDAR_D, (0, 0, b)); box("WOOD", ((x0 + x1) / 2, ev - .16, a - b * i), (x1 - x0 - .6, .30, .16), CEDAR_D, skip="")
        tube("METAL", (x0, ev - .02, a + b * .05), (x1, ev - .02, a + b * .05), .055, .055, 5, GALV)
        for k in range(5): x = x0 + i + (x1 - x0 - 2 * i) * k / 4; post("STEEL", x, a - b * i, g - .3, ev - .28, .075, GREYST, 6)
    for x, o in ((x0, -1), (x1, 1)):
        T("WOOD", [(x - o * .35, ev - .05, z0 + .1), (x - o * .35, ev - .05, z1 - .1), (x - o * .35, rg - .1, zc)], CEDAR, (o, 0, 0)); T("WOOD", [(x - o * .37, ev - .05, z0 + .1), (x - o * .37, ev - .05, z1 - .1), (x - o * .37, rg - .1, zc)], CEDAR, (-o, 0, 0))
        for a in (z0, z1): T("WOOD", [(x, ev - .18, a), (x, ev, a), (x, rg, zc), (x, rg - .18, zc)], CEDAR_D, (o, 0, 0))
    for k in range(5):                                  # exposed trusses
        x = x0 + i + (x1 - x0 - 2 * i) * k / 4; box("WOOD", (x, ev - .1, zc), (.10, .20, z1 - z0 - 2 * i), CEDAR_D, skip=""); box("WOOD", (x, (ev + rg) / 2 - .1, zc), (.10, rg - ev - .15, .10), CEDAR_D, skip="bt")
    for k in range(4): x = x0 + 2.9 + 4.75 * k; E("white", [(x - .6, ev - .22, zc + .09), (x + .6, ev - .22, zc + .09), (x + .6, ev - .22, zc - .09), (x - .6, ev - .22, zc - .09)], -UP)
    for x, z, t in ((x0 + 5.2, zc - .9, .0), (x0 + 14.2, zc + .6, .0)): picnic(x, z, t)
    box("WOOD", ((x0 + x1) / 2, g + .45, z0 + i), (x1 - x0 - 2.2, .07, .36), CEDAR, skip=""); mark("PROP", ((x0 + x1) / 2, g + .25, z0 + i), None, (x1 - x0 - 2.2, .5, .4))          # bench along the north posts
    slab((x0 + .2, g + .12, zc), (x1 - .2, g + .12, zc), z1 - z0 - .4); mark("BOX", ((x0 + x1) / 2, (ev + rg) / 2 - .5, zc), None, (x1 - x0, .5, z1 - z0))


def hex_shelter():
    """B3: the six-sided outdoor classroom surveyed in 2025."""
    c = np.mean(HEXA, 0); P = sorted(HEXA, key=lambda p: math.atan2(p[1] - c[1], p[0] - c[0])); g = dem(*c); q = lambda p, k, y: V(c[0] + (p[0] - c[0]) * k, y, c[1] + (p[1] - c[1]) * k)
    T("WALK", [q(p, .97, g + .12) for p in P], WHITE, UP)
    for i, (a, b) in enumerate(zip(P, P[1:] + P[:1])):
        m = (q(a, 1, 0) + q(b, 1, 0)) / 2 - V(c[0], 0, c[1]); T("DECK", [q(a, 1.08, g + 2.75), q(b, 1.08, g + 2.75), V(c[0], g + 4.05, c[1])], srgb(86, 118, 96), m + UP); T("WOOD", [q(a, 1.06, g + 2.70), q(b, 1.06, g + 2.70), V(c[0], g + 3.98, c[1])], CEDAR, -m - UP)
        T("WOOD", [q(a, 1.085, g + 2.57), q(b, 1.085, g + 2.57), q(b, 1.085, g + 2.76), q(a, 1.085, g + 2.76)], CEDAR_D, m); T("WALK", [q(a, .97, g - .2), q(b, .97, g - .2), q(b, .97, g + .12), q(a, .97, g + .12)], WHITE, m)
        x, _, z = q(a, .88, 0); post("WOOD", x, z, g - .1, g + 2.72, .085, CEDAR, 4)
        if i != 1:
            A, B = q(a, .80, g + .52), q(b, .80, g + .52); A2, B2 = q(a, .62, g + .52), q(b, .62, g + .52); T("WOOD", [A, B, B2, A2], CEDAR, UP); T("WOOD", [A2 - UP * .4, B2 - UP * .4, B2, A2], CEDAR_D, -m)
    mark("FLOOR", (c[0], g - .03, c[1]), None, (3.0, .30, 3.0))


def ramp_north():
    """Timber switchback ramp to the auditorium door (2024 ortho, 3.1 x 9.6 m)."""
    xa, xb, z0, z1 = -502.52, -500.98, -464.6, -473.4; w_ = 1.42; g = dem(xa, z0) + .04; top = F1 - .03; mid = (g + top) / 2; zd = -460.98; dk = lambda *P: [T("WOOD", P, CEDAR_G, UP), T("WOOD", [V(*p) - UP * .12 for p in P], CEDAR_D, -UP)]
    for x, ya, yb in ((xa, g, mid), (xb, top, mid)):
        dk((x - w_ / 2, ya, z0), (x + w_ / 2, ya, z0), (x + w_ / 2, yb, z1), (x - w_ / 2, yb, z1)); slab((x, ya, z0), (x, yb, z1), w_, .14)
        for s in (-1, 1): T("WOOD", [(x + s * w_ / 2, ya - .25, z0), (x + s * w_ / 2, yb - .25, z1), (x + s * w_ / 2, yb + .02, z1), (x + s * w_ / 2, ya + .02, z0)], CEDAR_D, (s, 0, 0))
    for a, b, y, lx, rx in ((z1, z1 - 1.5, mid, xa - w_ / 2, xb + w_ / 2), (z0, zd, top, xb - w_ / 2, xb + w_ / 2)):
        dk((lx, y, a), (rx, y, a), (rx, y, b), (lx, y, b)); slab(((lx + rx) / 2, y, a), ((lx + rx) / 2, y, b), rx - lx, .14)
        for p, q_, o in (((lx, a), (lx, b), (-1, 0, 0)), ((rx, a), (rx, b), (1, 0, 0)), ((lx, b), (rx, b), (0, 0, b - a))): T("WOOD", [(p[0], y - .28, p[1]), (q_[0], y - .28, q_[1]), (q_[0], y + .02, q_[1]), (p[0], y + .02, p[1])], CEDAR_D, o)
        for x in (lx + .08, rx - .08): box("WOOD", (x, (y + g) / 2 - .2, b + (.1 if b < a else -.4)), (.10, y - g + .3, .10), CEDAR_D, skip="bt")
    R = lambda *p: pipe_rail(p, CEDAR_D, (.50, .92)); m = (z0 + z1) / 2; ym = lambda a, b: (a + b) / 2; e = .04
    R((xa - w_ / 2 + e, g, z0), (xa - w_ / 2 + e, ym(g, mid), m), (xa - w_ / 2 + e, mid, z1), (xa - w_ / 2 + e, mid, z1 - 1.45), (xb + w_ / 2 - e, mid, z1 - 1.45), (xb + w_ / 2 - e, mid, z1), (xb + w_ / 2 - e, ym(top, mid), m), (xb + w_ / 2 - e, top, z0), (xb + w_ / 2 - e, top, zd - .2))
    R((xb - w_ / 2 + e, mid, z1), (xb - w_ / 2 + e, ym(top, mid), m), (xb - w_ / 2 + e, top, z0), (xb - w_ / 2 + e, top, zd - .2))


def potting_house():
    """Lean-to growing house in the east court: cedar lattice on one half, twin-wall sheet on the other."""
    x0, x1, z0, z1 = -498.50, -493.25, -458.55, -453.45; xm = x0 + 3.1; g = dem(xm, -456); ev, rg = g + 2.35, g + 2.95
    drape("PEBBLE", x0, x1, z0, z1, .06)
    for x, h in ((x0, ev), (xm, rg), (x1, ev)):
        for z in (z0 + .08, (z0 + z1) / 2, z1 - .08): post("WOOD", x, z, g - .1, h, .06, CEDAR, 4)
        box("WOOD", (x, h + .05, (z0 + z1) / 2), (.09, .14, z1 - z0 + .3), CEDAR, skip="")
    for k in range(8): z = z0 + (z1 - z0) * k / 7; prism("WOOD", [(x0 - .2, ev + .08, z), (xm, rg + .12, z), (xm, rg + .2, z), (x0 - .2, ev + .16, z)], (0, 0, .05), CEDAR, ends=True)
    glass([(xm, rg + .14, z1 + .1), (x1 + .2, ev + .1, z1 + .1), (x1 + .2, ev + .1, z0 - .1), (xm, rg + .14, z0 - .1)], UP, "SS_GlassFrost"); glass([(xm, g + .9, z1 - .04), (x1, g + .9, z1 - .04), (x1, ev, z1 - .04), (xm, rg, z1 - .04)], (0, 0, 1), "SS_GlassFrost"); glass([(x1, g + .9, z0), (x1, g + .9, z1), (x1, ev, z1), (x1, ev, z0)], (1, 0, 0), "SS_GlassFrost")
    for z in (-457.2, -454.8):
        box("WOOD", (-494.3, g + .82, z), (1.5, .07, .8), CEDAR_G, skip=""); [box("WOOD", (-494.3 + a * .65, g + .4, z), (.07, .8, .6), CEDAR_D, skip="bt") for a in (-1, 1)]; mark("PROP", (-494.3, g + .45, z), None, (1.5, .9, .8))
        for k in range(3): x = -494.8 + k * .5; tube("PAINT", (x, g + .855, z), (x, g + 1.02, z), .08, .12, 5, TERRA); tuft(x, z, .30, LEAF_L if k % 2 else LEAF, 3, .6, g + 1.0, .06)
    for z in (-457.1, -454.9): bed(-497.3, z, 1.5, 1.1, "kale")


def bioswale(cx, cz, rx, rz):
    """Rain garden taking a roof downpipe: planted berm round a river-rock bed."""
    n = 12; A = [2 * math.pi * i / n for i in range(n)]; P = lambda k, l: [(cx + rx * k * math.cos(t) * (1 + .08 * math.sin(3 * t)), gy(cx + rx * k * math.cos(t), cz + rz * k * math.sin(t), l), cz + rz * k * math.sin(t)) for t in A]
    a, b, c = P(1.0, .05), P(.84, .40), P(.52, .14)
    for i in range(n): j = (i + 1) % n; T("MULCH", [a[i], b[i], b[j], a[j]], WHITE, UP); T("PEBBLE", [b[i], c[i], c[j], b[j]], WHITE, UP)
    T("PEBBLE", c, mul(WHITE, .9), UP)
    for i in range(13): t = i * .483 + .1; k = .80 + .14 * (i % 2); tuft(cx + rx * k * math.cos(t), cz + rz * k * math.sin(t), RNG.uniform(.45, .75), (LEAF, LEAF_L, SAGE)[i % 3], 5, .5, gy(cx + rx * k * math.cos(t), cz + rz * k * math.sin(t), .28))
    for i in range(6): t = i * 1.05 + .3; rock(cx + rx * .56 * math.cos(t), cz + rz * .56 * math.sin(t), RNG.uniform(.16, .30))
    mark("PROP", (cx, gy(cx, cz, .15), cz), None, (rx * 1.3, .3, rz * 1.3)); x, z = cx - rx - .2, cz + rz * .6; y = gy(x, z, 0)
    for s in (-1, 1): box("WOOD", (x + s * .36, y + .45, z), (.08, .9, .08), CEDAR, skip="b")
    prism("WOOD", [(x - .5, y + .78, z + .24), (x + .5, y + .78, z + .24), (x + .5, y + 1.12, z - .2), (x - .5, y + 1.12, z - .2)], V(0, -.04, -.03), CEDAR_D); S("RAIN", [(x - .47, y + .803, z + .231), (x + .47, y + .803, z + .231), (x + .47, y + 1.12, z - .181), (x - .47, y + 1.12, z - .181)]); mark("PROP", (x, y + .55, z), None, (1.0, 1.1, .45))


def flag(x, z, y, w_, h_, pic, n=6):
    """Cloth in a light south-westerly: a rippled two-sided sheet flying off the pole."""
    f = lambda t: V(x + .07 + w_ * t, 0, z + .16 * math.sin(t * 6.0) * t - .10 * t); mat, (X, Y, RW, RH) = REGIONS[pic]
    for k in range(n):
        a, b = k / n, (k + 1) / n; A, B = f(a), f(b); d = -.10 * h_; Q = [A + UP * (y + d * a), B + UP * (y + d * b), B + UP * (y + h_ + d * b), A + UP * (y + h_ + d * a)]; uv = [((X + 2 + (RW - 4) * u) / N, 1 - (Y + 2 + (RH - 4) * v) / N) for u, v in ((a, 1), (b, 1), (b, 0), (a, 0))]
        sh = mul(WHITE, .86 + .14 * math.cos(a * 6)); emit(mat, Q, uv, sh); emit(mat, Q[::-1], uv[::-1], mul(sh, .9))


def brief_props():
    """Requested in the brief, not visible in the photographs: flagpole and yellow school signs."""
    x, z = -512.95, -420.55; y = gy(x, z, .08); top = y + 10.6
    tube("CONC", (x, y - .3, z), (x, y + .22, z), .42, .36, 10, WHITE, True); tube("METAL", (x, y + .2, z), (x, y + 5.5, z), .075, .062, 8, GALV); tube("METAL", (x, y + 5.5, z), (x, top, z), .062, .035, 8, GALV); tube("METAL", (x, top, z), (x, top + .09, z), .03, .09, 8, YELLOW); tube("METAL", (x, top + .09, z), (x, top + .19, z), .09, .02, 8, YELLOW, True)
    flag(x, z, top - 1.45, 2.3, 1.22, "USFLAG"); flag(x, z, top - 2.95, 2.0, 1.20, "ORFLAG"); mark("POLE", (x, y - .1, z), None, (.30, 10.7, .30)); tube("STEEL", (x + .09, y + 1.2, z), (x + .06, top - .2, z), .006, .006, 3, OFFWHITE)
    for x, z, face, kind in ((-541.5, -417.95, 1, "S11"), (-484.5, -417.95, 1, "SPEED"), (-557.65, -474.9, 0, "S11")):
        y = dem(x, z); post("METAL", x, z, y - .3, y + 3.05, .032, GALV, 5); d = (x - .5, z + .04), (x + .5, z + .04)
        w = Wall(*d) if face else Wall((x - .04, z - .5), (x - .04, z + .5)); c = .5
        if kind == "S11": P = [(c - .38, y + 2.25), (c + .38, y + 2.25), (c + .38, y + 2.63), (c, y + 3.01), (c - .38, y + 2.63)]; q = [(.02, .98), (.98, .98), (.98, .5), (.5, .02), (.02, .5)]; mat, (X, Y, RW, RH) = REGIONS["S11"]; emit(mat, [w.p(a, b, .0) for a, b in P], [((X + RW * a) / N, 1 - (Y + RH * b) / N) for a, b in q], WHITE); T("METAL", [w.p(a, b, -.006) for a, b in P], GALV, -w.n); S("SCHOOLZONE", w.r(c - .38, c + .38, y + 1.82, y + 2.20)); T("METAL", w.r(c - .38, c + .38, y + 1.82, y + 2.20, -.006), GALV, -w.n)
        else: S("SPEED", w.r(c - .31, c + .31, y + 1.95, y + 2.98)); T("METAL", w.r(c - .31, c + .31, y + 1.95, y + 2.98, -.006), GALV, -w.n)


def build_site():
    global OBJ
    OBJ = "Sunnyside_Grounds"
    xe = [w.xz(w.L / 2)[0] for w in (ENTRY_W, ENTRY_E)]; xs = [PAV.xz(PAV_C[i])[0] for i in (0, 4)]; zf = -429.95
    # mulch everywhere between the walks; the walks themselves keep the sidewalk's own height
    for x0, x1, z0 in ((-557.75, xe[0] - 1.32, zf), (xe[0] + 1.32, xs[0] - 1.6, -424.45), (xs[0] + 1.6, xs[1] - 1.6, -424.45), (xs[1] + 1.6, xe[1] - 1.32, -424.45), (xe[1] + 1.32, -470.4, zf)): drape("MULCH", x0, x1, z0, Z_WALK, .10)
    drape("MULCH", -557.75, -553.05, -472.4, WPORT.xz(0)[1] - .2, .10); drape("MULCH", -557.75, -553.05, WPORT.xz(WPORT.L)[1] + .2, zf, .10); drape("MULCH", -472.5, -469.6, -460.5, -441.9, .10); drape("MULCH", -472.5, -469.6, -436.9, zf, .10)
    for x, w in zip(xe, (ENTRY_W, ENTRY_E)):
        z = w.xz(w.L / 2, .02)[1]; path((x, E_ - .015, z), (x, walk(x, Z_WALK), Z_WALK), 2.6); h = lambda t: E_ + (walk(x, Z_WALK) - E_) * t
        for s in (-1, 1): pipe_rail([(x + s * 1.22, h(.03), z + .5), (x + s * 1.22, h(.22), z + 2.6), (x + s * 1.22, h(.42), z + 4.9)])
    for c in (PAV_C[0], PAV_C[4]): steps(c)
    for w, s, run in ((WPORT, -1, 4.4), (EPORT, 1, 5.2)):
        x, z = w.xz(w.L / 2, .03); x2 = x + s * run; path((x, E_ - .015, z), (x2, walk(x2, z) + (.0 if s < 0 else -.02), z), 2.6)
        for o in (-1, 1): pipe_rail([(x + s * .5, E_, z + o * 1.22), (x + s * 2.6, E_ + (walk(x2, z) - E_) * .55, z + o * 1.22)])
    cedar_sign(-531.15, -422.3); hen_run(); play_shed(); hex_shelter(); ramp_north(); potting_house(); bioswale(-484.3, -423.6, 4.3, 2.3)
    for i, z in enumerate((-470.6, -467.2, -463.8, -458.6)): bed(-555.35, z, 1.25, 2.5, ("kale", "bean", "flower", "kale")[i], i)
    for i, x in enumerate((-550.2, -546.9)): bed(x, -422.4, 2.5, 1.2, ("flower", "bean")[i], (2, 0)[i])
    for x in (-540.2, -537.0): bed(x, -421.2, 2.4, 1.2, "kale", None)
    # shrubs and perennials where the photographs and the ortho show planting
    for x, z, r, h, c in ((-532.9, -427.9, .7, 1.1, ROSEM), (-531.3, -426.0, .6, .8, LEAF), (-524.2, -422.5, .8, 1.0, LEAF_D), (-523.8, -419.3, .5, .6, LEAF_L), (-515.9, -423.3, .8, 1.2, LEAF_D), (-510.0, -423.3, .8, 1.2, LEAF_D),
                          (-513.0, -423.6, .7, .8, LEAF), (-503.6, -422.9, .8, 1.1, LEAF), (-494.6, -427.8, .9, 1.5, LEAF_D), (-491.5, -428.6, .8, 1.2, LEAF), (-476.4, -427.9, .9, 1.4, LEAF_D), (-474.4, -420.4, .8, .9, LEAF), 
                          (-554.6, -454.6, .8, 1.3, LEAF_D), (-555.0, -451.2, .9, 1.6, LEAF), (-554.5, -447.2, .8, 1.3, LEAF_D), (-556.7, -444.3, .6, .8, ROSEM), (-554.8, -435.4, .8, 1.3, LEAF), (-556.2, -432.2, .7, .9, SAGE), (-471.0, -433.4, .8, 1.9, LEAF_D), (-471.1, -446.3, .7, 1.2, LEAF), (-471.1, -456.4, .7, 1.1, LEAF)): shrub(x, z, r, h, c)
    for i, (x, z) in enumerate(((-530.2, -421.2), (-532.3, -421.6), (-531.9, -423.6), (-530.0, -423.0), (-525.3, -420.6), (-517.0, -420.2), (-508.9, -420.2), (-504.9, -420.0), (-500.6, -422.9), (-495.6, -422.0), (-495.3, -420.0), (-476.9, -424.0), (-543.6, -424.8), (-534.6, -424.5), (-556.4, -437.0), (-556.3, -443.3))): bloom(x, z, RNG.uniform(.32, .48), i % 4, RNG.uniform(.45, .7))
    for x, z in ((-525.4, -423.2), (-525.2, -421.6), (-529.9, -425.2), (-515.0, -419.6), (-511.0, -419.6), (-500.3, -421.3), (-496.0, -424.4), (-496.1, -426.2), (-534.5, -420.0), (-543.0, -420.6), (-478.0, -419.4), (-557.0, -446.0), (-557.0, -449.5), (-557.0, -453.0)): tuft(x, z, RNG.uniform(.5, .85), (LEAF, SAGE, LEAF_L)[int(abs(x)) % 3], 6, .55)
    for i in range(7): rock(-532.9 + .50 * i, -420.3 + .35 * math.sin(i * 1.3), RNG.uniform(.17, .29))
    racks(-506.2, -478.9, 0, 1.05, 7, 0.0, {1: BLUE, 4: srgb(60, 140, 80)}); racks(-554.6, -485.2, 0, 1.0, 4, 0.0, {1: srgb(230, 120, 40)})
    x, z = -536.0, -419.0; y = gy(x, z, 0)              # little notice kiosk beside the walk
    for s in (-1, 1): box("WOOD", (x + s * .62, y + .95, z), (.10, 1.9, .10), CEDAR, skip="bt")
    box("WOOD", (x, y + 1.35, z), (1.14, .86, .06), CEDAR_D, skip=""); S("KIOSK", Wall((x - .54, z + .032), (x + .54, z + .032)).r(0, 1.08, y + .96, y + 1.73)); prism("SHINGLE", [(x - .85, y + 1.88, z + .32), (x - .85, y + 1.88, z - .32), (x - .85, y + 2.16, z)], (1.7, 0, 0), srgb(170, 150, 130)); mark("PROP", (x, y + 1.0, z), None, (1.4, 2.0, .16))
    for x, z, yaw in ((-523.2, -425.2, 1.571), (-513.0, -418.45, 0.0)):                     # benches
        y = gy(x, z); box("WOOD", (x, y + .44, z), (1.6, .07, .40), CEDAR, yaw=yaw, skip=""); [box("WOOD", V(x, y + .2, z) + rot_y(yaw) @ V(a, 0, 0), (.10, .42, .34), CEDAR_D, yaw=yaw, skip="bt") for a in (-.6, .6)]; mark("PROP", (x, y + .24, z), rot_y(yaw), (1.6, .5, .42))
    if BRIEF_ADDITIONS: brief_props()


def colliders():
    """Walls from the buried skirt to the coping, and every roof a crew could stand on."""
    for i, w in enumerate(W): solid(w, 0, w.L, Y_AUD - .3 if i in OVER_AUD else Y_AROOF - .3 if i == OVER_ANX else Y_SKIRT, Y_TOP, -.36, .04)
    for w, top in ((ANX_W, Y_ANX), (ANX_N, Y_ANX), (ANX_E, Y_ANX), (AUD_E, Y_AUD), (AUD_N1, Y_AUD), (AUD_N2, Y_AUD), (AUD_W, Y_AUD), (STG_E, Y_STG), (STG_N, Y_STG), (STG_W, Y_STG)): solid(w, 0, w.L, Y_SKIRT, top, -.30, .04)
    solid(AUD_GABLE, 0, AUD_GABLE.L, Y_STG - .3, Y_AUD, -.30, .04)
    roof = lambda y, *r: [mark("FLOOR", ((a + b) / 2, y - .15, (c + d) / 2), None, (b - a, .30, d - c)) for a, b, c, d in r]
    roof(Y_ROOF, (-552.9, -537.22, -460.87, -430.0), (-537.22, -526.16, -447.0, -430.0), (-537.22, -533.63, -460.87, -450.81), (-526.16, -500.56, AUD_S, -424.45), (-500.56, -488.37, -446.59, -429.9), (-488.37, -472.9, -460.8, -429.9), (-492.1, -488.37, -460.8, -450.69))
    roof(Y_AROOF, (-552.8, -533.75, -473.2, -460.87)); roof(Y_STG - .3, (-518.55, -508.65, -470.15, -460.95)); roof(Y_AUD + .80, (-524.6, -502.1, -455.8, AUD_S))
    x, z = ox(835, 728); mark("BOX", (x, (Y_STG + Y_CHIM) / 2 - .3, z), None, (2.1, Y_CHIM - Y_STG + .5, 2.1))


def build():
    openings(); masonry(); build_roof(); yard_side(); build_site(); colliders(); clean(); return check_geometry()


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


FONTS = {"futura": ["Futura.ttc", "Arial.ttf", "DejaVuSans.ttf", "arial.ttf"], "heavy": ["Arial Black.ttf", "Arial Bold.ttf", "DejaVuSans-Bold.ttf", "ariblk.ttf"], "sans": ["Arial Bold.ttf", "DejaVuSans-Bold.ttf", "arialbd.ttf"], "ital": ["Arial Bold Italic.ttf", "DejaVuSans-Bold.ttf", "arialbi.ttf"],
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


# ------------------------------------------------------------------------------------------------ signs, flags, carved stone
STONE_RGB = (214, 204, 184)


def stars(s, cx, cy, r, col=(250, 250, 250), em=0.0):
    s.paint(fill((s.ht, s.w), [[(cx + (r if k % 2 == 0 else r * .40) * math.sin(k * math.pi / 5), cy - (r if k % 2 == 0 else r * .40) * math.cos(k * math.pi / 5)) for k in range(10)]]), col, em)


def carve(s, m, depth=.35):
    """Press a mask into stone: dark upper edge, light lower edge, lower height."""
    up, dn = np.roll(m, 2, 0), np.roll(m, -2, 0); s.paint(m * .80, (136, 124, 104)); s.paint(np.clip(m - up, 0, 1) * .9, (74, 66, 54)); s.paint(np.clip(m - dn, 0, 1) * .6, (240, 234, 218)); s.H[:] -= depth * m


def stone_ground(s, seed):
    s.rect(0, 0, s.w, s.ht, STONE_RGB, 0, .6); n = noise(s.ht, s.w, 1, s.w / s.ht, 1.1, 1, seed=seed) - .5; s.A[:] = np.clip(s.A * (.93 + .12 * n)[..., None], 0, 1); s.R[:] = .86; s.H[:] += .04 * n


def cedar_art(s):
    """The carved sign: fir, Mount Hood, sun, elk, river with two fish, and the three-line name (flickr 7731292368)."""
    W, H = s.w, s.ht; X, Y = lambda u: u * W / 1358, lambda v: v * H / 1900; P = lambda q: fill((H, W), [[(X(a), Y(b)) for a, b in q]]); ink = (28, 26, 28)
    s.rect(0, 0, W, H, (134, 82, 46), 0, .7); s.rect(X(92), Y(38), X(1146), Y(1840), (112, 188, 222), 0, .6); s.rect(X(120), Y(64), X(1090), Y(1776), ink, 0, .5); s.rect(X(150), Y(92), X(1036), Y(1158), (150, 206, 232), 0, .4)
    s.paint(P([(150, 560), (440, 480), (610, 290), (660, 300), (900, 400), (1060, 540), (1190, 560), (1190, 1250), (150, 1250)]), (92, 184, 150), 0, .45)                       # foothills
    for a, b in (((440, 480), (620, 300)), ((620, 300), (900, 405)), ((900, 405), (1060, 545)), ((1060, 545), (1190, 555))): s.line(X(a[0]), Y(a[1]), X(b[0]), Y(b[1]), 9, ink)
    s.paint(P([(560, 400), (620, 312), (706, 378), (664, 440), (640, 400), (600, 420)]), (236, 232, 226), 0, .6)
    for x in (160, 190, 222, 1090, 1122, 1154, 1180): s.paint(P([(x - 20, 560), (x, 462), (x + 20, 560)]), ink)
    for t in range(12):                                 # sun and its rays
        a = t * math.pi / 6; s.line(X(1004 + 118 * math.cos(a)), Y(272 + 118 * math.sin(a)), X(1004 + 172 * math.cos(a)), Y(272 + 172 * math.sin(a)), 7, (232, 200, 104))
    s.paint(s.disc(X(1004), Y(272), X(90), Y(88)), ink); s.paint(s.disc(X(1004), Y(272), X(80), Y(78)), (236, 196, 78), 0, .8)
    river = [(150, 1140), (420, 1040), (640, 985), (770, 985), (770, 915), (840, 870), (835, 820), (600, 812), (600, 780), (680, 740), (440, 690), (700, 700), (730, 752), (900, 800), (910, 870), (1085, 920), (1090, 960), (1000, 1040), (1010, 1060), (1160, 1100), (1150, 1140), (900, 1240), (150, 1240)]
    for a, b in zip(river, river[1:] + river[:1]): s.line(X(a[0]), Y(a[1]), X(b[0]), Y(b[1]), 14, ink)
    s.paint(P(river), (62, 118, 190), 0, .3)
    for x, y in ((290, 1150), (620, 1120)): s.paint(P([(x, y), (x + 28, y + 22), (x + 150, y - 22), (x + 190, y - 12), (x + 130, y + 18), (x + 40, y + 34), (x + 12, y + 46)]), (112, 202, 206), 0, .6)
    fir = [(376, 222), (480, 345), (425, 345), (470, 430), (410, 425), (530, 550), (440, 550), (560, 640), (450, 640), (545, 780), (450, 780), (590, 890), (415, 880), (415, 985), (340, 985), (340, 880), (185, 890), (300, 780), (175, 775), (300, 640), (245, 660), (320, 540), (240, 490), (330, 425), (262, 380), (330, 345), (285, 340)]
    for a, b in zip(fir, fir[1:] + fir[:1]): s.line(X(a[0]), Y(a[1]), X(b[0]), Y(b[1]), 7, ink)
    s.paint(P(fir), (38, 104, 76), 0, .85); s.line(X(376), Y(300), X(376), Y(860), 5, (20, 62, 46)); s.paint(P([(285, 200), (370, 170), (425, 160), (400, 196), (352, 212)]), (70, 104, 160), 0, .9)
    elk = (112, 66, 48); s.paint(P([(868, 618), (912, 572), (960, 582), (1140, 582), (1160, 600), (1140, 652), (1140, 740), (1108, 740), (1104, 660), (1000, 660), (998, 740), (966, 740), (962, 640), (900, 622)]), elk, 0, .85)
    for a, b in (((920, 580), (876, 530)), ((940, 578), (955, 520)), ((900, 556), (905, 520)), ((950, 548), (978, 540))): s.line(X(a[0]), Y(a[1]), X(b[0]), Y(b[1]), 5, elk)
    for x, y, c in ((230, 950, (214, 84, 44)), (644, 902, (206, 60, 50)), (1082, 780, (238, 206, 110))): s.line(X(x), Y(y), X(x), Y(y + 70), 4, (40, 120, 90)); s.paint(s.disc(X(x), Y(y), X(18)), c)
    s.rect(X(150), Y(1274), X(1036), Y(546), (88, 52, 42), 0, .35)
    for t, x, y, w, h in (("SUNNYSIDE", 184, 1302, 990, 138), ("ENVIRONMENTAL", 196, 1460, 974, 106), ("SCHOOL", 190, 1592, 970, 132)): m = s.text("round", t, X(x), Y(y), X(w), Y(h), .03 if t != "SCHOOL" else .22, False); s.paint(np.roll(np.roll(m, 3, 0), 2, 1), (48, 28, 24)); s.paint(m, (222, 180, 108), 0, .9)
    s.rect(X(176), Y(1752), X(984), Y(40), (214, 170, 96), 0, .8); gr = noise(H, W, 14, 1.2, .9, .6, seed=12) - .5; s.A[:] = np.clip(s.A * (1 + .34 * gr)[..., None], 0, 1); s.H[:] += .30 * gr; s.R[:] = .72


def tex_signage():
    s = Sheet(SREG); blk, wht = (26, 26, 30), (248, 248, 244)
    s.use("CEDARSIGN"); cedar_art(s)
    s.use("INSCR"); stone_ground(s, 3); carve(s, np.maximum(s.text("futura", "SUNNYSIDE", 112, 34, 416, 66, .10), s.text("futura", "SCHOOL", 150, 122, 340, 66, .12)))
    for x in (232, 408): s.rect(x, 0, 2, s.ht, (168, 154, 134), 0, .4)
    s.use("N3421"); stone_ground(s, 4); m = s.text("sans", "3421", 60, 14, 264, 100, .03); s.paint(np.roll(np.roll(m, 4, 0), 3, 1), (120, 110, 94)); s.paint(m, (226, 226, 222), .05, .95)
    s.use("CORNERST", (96, 90, 82)); s.grain(.3, 5); [s.paint(s.text("futura", t, 40, y, 304, h, .08), (150, 142, 128), 0, .2) for t, y, h in (("SUNNYSIDE", 22, 46), ("SCHOOL", 84, 46), ("ERECTED 1925", 150, 42))]; s.R[:] = .88
    s.use("CARTOUCHE"); stone_ground(s, 6); W, H = s.w, s.ht; dark, lite = (160, 148, 126), (236, 228, 210)                                                                       # shield between two ribboned swags
    for i, (a, b) in enumerate(((14, dark), (20, lite), (26, STONE_RGB))): s.rect(a, a, W - 2 * a, H - 2 * a, b, 0, .5 - .05 * i)
    for c in (-1, 1):
        cx = W / 2 + c * 140
        for k in range(25): t = k / 24; x = cx + c * (-76 + 152 * t); y = 92 + 120 * math.sin(math.pi * t); r = 15 + 13 * math.sin(math.pi * t); s.ball(x, y + 5, r, r, dark, 0, 0, .7); s.ball(x, y, r * .92, r * .92, lite, 0, .05, .55)
        for e in (-76, 76): s.ball(cx + e, 84, 22, 20, lite, 0, .05, .5); s.line(cx + e, 96, cx + e + c * 8, 232, 15, dark); s.line(cx + e - 3, 96, cx + e + c * 8 - 3, 228, 10, lite)
    s.paint(fill((H, W), [[(W / 2 - 60, 60), (W / 2 + 60, 60), (W / 2 + 60, 170), (W / 2, 262), (W / 2 - 60, 170)]]), dark, 0, .5); s.paint(fill((H, W), [[(W / 2 - 50, 68), (W / 2 + 50, 68), (W / 2 + 50, 166), (W / 2, 246), (W / 2 - 50, 166)]]), lite, 0, .9); s.line(W / 2, 80, W / 2, 232, 5, dark); s.line(W / 2 - 44, 130, W / 2 + 44, 130, 5, dark); s.R[:] = .86
    s.use("LATTICE"); stone_ground(s, 7); W, H = s.w, s.ht; s.rect(12, 12, W - 24, H - 24, dark, 0, .25)                                                                         # interlaced circles and diagonals
    for i in range(8):
        cx = 56 + i * 112; yy, xx = np.mgrid[0:H, 0:W] + .5; d = np.abs(np.hypot(xx - cx, (yy - H / 2)) - 84); s.paint(np.clip(9.5 - d, 0, 1), lite, 0, .9); s.line(cx - 56, 20, cx + 56, H - 20, 13, lite); s.line(cx - 56, H - 20, cx + 56, 20, 13, lite); s.ball(cx, H / 2, 22, 22, lite, 0, .05, .6)
    for r in ((0, 0, W, 14), (0, H - 14, W, 14), (0, 0, 14, H), (W - 14, 0, 14, H)): s.rect(*r, lite, 0, .9)
    s.R[:] = .86
    # --- the painted pavilion doors: art-glass lights, tulips, a cat and an umbrella (Commons, June 2011)
    s.use("PINKDOOR", (176, 110, 98)); W, H = s.w, s.ht; s.grain(.10, 8); s.rect(0, 0, W, 6, (150, 44, 40)); s.rect(190, 0, 4, H, (40, 32, 32), 0, .2)
    for x0 in (0, 194):
        for a, b, c, d in ((x0 + 12, 12, 166, 3), (x0 + 12, 12, 3, H - 24), (x0 + 175, 12, 3, H - 24)): s.rect(a, b, c, d, (132, 52, 46))
        for k in range(8): s.rect(x0 + 34 + 17 * k, 176, 2, 236, (134, 62, 54))
        s.rect(x0 + 34, 174, 122, 2, (134, 62, 54)); s.rect(x0 + 38, 62, 112, 78, (38, 40, 56)); g = np.random.default_rng(5 + x0)
        for i in range(8):
            for j in range(5): s.rect(x0 + 41 + 13.5 * i, 65 + 15 * j, 11, 12, [(96, 176, 224), (170, 190, 214), (126, 112, 124), (70, 140, 200), (200, 208, 224)][int(g.integers(5))], .12)
    s.ball(52, 384, 34, 40, (84, 156, 206), 0, .2, .6); s.rect(30, 340, 44, 12, (64, 130, 184)); [(s.line(52, 344, 30 + 12 * i, 300, 3, (70, 140, 80)), s.ball(30 + 12 * i, 292, 7, 10, [(226, 130, 150), (244, 226, 170)][i % 2], 0, .1, .7)) for i in range(5)]
    cat = (236, 226, 200); s.ball(134, 396, 22, 34, cat, 0, 0, .85); s.ball(120, 352, 13, 13, cat, 0, 0, .9); s.paint(fill((H, W), [[(108, 346), (110, 328), (119, 341)], [(122, 341), (131, 328), (133, 346)]]), cat); s.line(150, 420, 176, 426, 6, cat)
    s.line(352, 300, 340, 412, 13, (66, 120, 196)); s.line(340, 410, 336, 432, 4, (160, 120, 50)); s.line(354, 298, 356, 282, 4, (160, 120, 50)); s.line(356, 282, 366, 280, 4, (160, 120, 50)); s.ball(272, 420, 24, 11, (120, 72, 46), 0, .1, .6)
    s.use("BLUEDOOR", (226, 212, 184)); s.grain(.12, 9); s.rect(30, 60, 324, 388, (50, 104, 146)); s.rect(190, 60, 5, 388, (22, 40, 58)); [s.rect(x, 110, 84, 120, (24, 30, 38), .05) for x in (74, 226)]; [s.rect(x, 262, 12, 70, (206, 210, 214)) for x in (168, 204)]; s.rect(30, 424, 324, 24, (150, 156, 162))
    for reg, t, tx in (("WELCOME", "WELCOME", ("ALL PORTLAND", "SCHOOL DISTRICT", "BUILDINGS AND", "GROUNDS ARE", "TOBACCO FREE", "ZONES")), ("BIENV", "BIENVENIDOS", ("EL USO DE TABACO", "ESTA PROHIBIDO EN", "TODOS LOS", "EDIFICIOS DE ESTA", "ESCUELA Y SUS", "ALREDEDORES"))):
        s.use(reg, (236, 236, 234)); s.rect(6, 6, 180, 3, (196, 40, 44)); s.rect(6, 247, 180, 3, (196, 40, 44)); s.paint(s.text("sans", t, 16, 20, 160, 28), (196, 40, 44)); [s.paint(s.text("sans", q, 18, 66 + 28 * i, 156, 17), (70, 74, 110)) for i, q in enumerate(tx)]
    s.use("NOTICE", (238, 240, 240)); s.rect(10, 10, 172, 34, (40, 120, 80)); [s.rect(18, 62 + 18 * i, 130 + 20 * (i % 2), 5, (110, 114, 120)) for i in range(10)]
    s.use("ACCESS", (26, 84, 172), .05); s.rect(4, 4, 184, 3, wht); s.rect(4, 185, 184, 3, wht); s.paint(s.disc(86, 26, 9), wht); s.line(86, 36, 88, 72, 9, wht); s.line(88, 54, 112, 54, 7, wht); s.line(88, 74, 112, 74, 9, wht); s.line(112, 74, 124, 102, 9, wht)
    yy, xx = np.mgrid[0:s.ht, 0:s.w] + .5; d = np.abs(np.hypot(xx - 88, yy - 82) - 28); s.paint(np.clip(4 - d, 0, 1) * ((xx < 98) | (yy > 84)), wht); s.paint(s.text("sans", "ACCESSIBLE", 18, 124, 156, 22), wht); s.paint(s.text("sans", "ENTRANCE", 26, 152, 140, 22), wht)
    s.use("HERBS", (120, 30, 42)); s.grain(.3, 10); [s.rect(x, y, 10, 4, (40, 20, 26)) for x in range(4, 250, 22) for y in (4, 184)]; [s.paint(s.text("round", t, x, y, w, 40), (104, 206, 226)) for t, x, y, w in (("MEDICINAL", 18, 34, 220), ("HERBS", 46, 96, 130))]; s.rect(206, 126, 28, 8, (104, 206, 226)); s.rect(216, 116, 8, 28, (104, 206, 226))
    s.use("TILE", (222, 200, 150)); s.grain(.15, 11); [(s.rect(x, 0, 5, 192, (150, 132, 104), 0, .2), s.rect(0, x, 192, 5, (150, 132, 104), 0, .2)) for x in (0, 62, 125, 187)]
    # --- basement mural: a striped rainbow ribbon and two lines of lettering (kptv.com, October 2026)
    s.use("MURAL", (236, 230, 212)); s.grain(.06, 13); hue = [(214, 48, 52), (238, 130, 40), (246, 206, 60), (60, 160, 90), (48, 120, 196), (126, 70, 160), (30, 30, 34), (132, 84, 54), (120, 196, 226), (240, 150, 180)]
    L = [(70 + 1400 * t, 112 + 62 * math.sin(t * 15.0) * (1 - .25 * t)) for t in np.linspace(0, 1, 211)]
    for w_, off in ((30, True), (22, False)):
        for i, (a, b) in enumerate(zip(L, L[1:])): s.line(*a, *b, w_, (40, 40, 44) if off else hue[i // 3 % len(hue)])
    for t, x, y, w, h in (("YOU MATTER", 250, 88, 300, 46), ("SUPPORT QUEER KIDS", 760, 86, 480, 46)): s.paint(s.rrect(x - 16, y - 12, w + 32, h + 24, 20), (236, 230, 212)); s.paint(s.text("round", t, x, y, w, h), (44, 42, 50))
    fl = (206, 232, 48); s.use("S11", fl, .30); W = s.w                                                                                                                         # school crossing: two walkers on fluorescent yellow-green
    [s.line(*a, *b, 7, blk) for a, b in zip([(18, 304), (302, 304), (302, 164), (160, 20), (18, 164)], [(302, 304), (302, 164), (160, 20), (18, 164), (18, 304)])]
    for x, k in ((112, .84), (204, 1.0)): y = 262; s.paint(s.disc(x, y - 166 * k, 17 * k), blk); s.line(x, y - 138 * k, x - 4, y - 78 * k, 31 * k, blk); s.line(x - 6, y - 80 * k, x - 30 * k, y, 15 * k, blk); s.line(x, y - 80 * k, x + 30 * k, y, 15 * k, blk); s.line(x + 4, y - 128 * k, x + 36 * k, y - 84 * k, 11 * k, blk); s.line(x - 6, y - 128 * k, x - 34 * k, y - 90 * k, 11 * k, blk)
    s.use("SCHOOLZONE", (250, 200, 28), .20); s.rect(8, 8, 368, 5, blk); s.rect(8, 179, 368, 5, blk); s.rect(8, 8, 5, 176, blk); s.rect(371, 8, 5, 176, blk); s.paint(s.text("sans", "SCHOOL", 40, 28, 304, 62, .02), blk, .05); s.paint(s.text("sans", "ZONE", 86, 104, 212, 58, .02), blk, .05)
    s.use("SPEED", wht, .10); s.rect(0, 0, 192, 70, (250, 200, 28), .25); s.paint(s.text("sans", "SCHOOL", 18, 18, 156, 36), blk); [s.paint(s.text("sans", t, *r), blk) for t, r in (("SPEED", (36, 84, 120, 28)), ("LIMIT", (46, 118, 100, 28)), ("20", (42, 154, 108, 82)), ("SCHOOL DAYS", (20, 250, 152, 20)), ("7AM - 5PM", (28, 280, 136, 20)))]
    s.use("USFLAG", (244, 244, 240)); W, H = s.w, s.ht; [s.rect(0, round(H * i / 13), W, round(H / 13) + 1, (178, 34, 52)) for i in range(0, 13, 2)]; s.rect(0, 0, int(W * .4), round(H * 7 / 13), (44, 46, 98)); [stars(s, W * .4 * (i + 1) / 12, H * 7 / 13 * (j + 1) / 10, 9.5) for j in range(9) for i in range(j % 2, 11, 2)]
    s.use("ORFLAG", (26, 38, 92)); gold = (240, 190, 50); W, H = s.w, s.ht; s.paint(s.text("sans", "STATE OF OREGON", 62, 20, 420, 36, .03), gold); s.paint(s.text("sans", "1859", 202, 268, 140, 38, .05), gold)                                          # obverse: shield, eagle, 33 stars
    sh = [(206, 112), (338, 112), (338, 186), (322, 220), (272, 250), (222, 220), (206, 186)]; s.paint(fill((H, W), [sh]), gold); s.paint(fill((H, W), [[(272 + (x - 272) * .92, 180 + (y - 180) * .92) for x, y in sh]]), (30, 44, 100)); s.rect(214, 172, 116, 8, gold); s.ball(308, 138, 11, 11, gold, 0, 0, .9); s.line(222, 168, 262, 138, 5, gold); s.line(262, 138, 292, 168, 5, gold); s.line(236, 206, 308, 206, 6, gold); s.line(272, 186, 272, 234, 6, gold)
    s.line(214, 104, 272, 76, 11, gold); s.line(272, 76, 330, 104, 11, gold); s.ball(272, 88, 13, 15, gold, 0, 0, .9); [stars(s, 272 + 98 * math.cos(a), 180 + 78 * math.sin(a), 6, gold) for a in np.linspace(.42, 2.72, 17)]
    for i, (c, k) in enumerate((((206, 60, 120), 0), ((246, 200, 60), 1), ((214, 60, 48), 2), ((180, 140, 216), 3))):
        s.use(f"FLOWER{i}", (62, 108, 52)); g = np.random.default_rng(40 + k); W, H = s.w, s.ht
        for _ in range(150): x, y, q = g.uniform(0, W), g.uniform(0, H), g.uniform(.75, 1.12); s.ball(x, y, 10, 10, np.array(c) * q, 0, .08, .6); s.ball(x, y, 3, 3, np.array((244, 206, 90)) * q, 0, 0)
    s.use("VENT", (150, 154, 156)); [(s.rect(10, y, 300, 9, (196, 200, 202), 0, .9), s.rect(10, y + 9, 300, 11, (54, 56, 60), 0, .1)) for y in range(12, 300, 22)]
    for i, (t, c) in enumerate((("KALE", (70, 140, 70)), ("POLE BEANS", (110, 150, 50)), ("POLLINATORS", (210, 120, 40)), ("CHARD", (176, 50, 80)))): s.use(f"BED{i}", (236, 220, 180)); s.grain(.2, 50 + i); s.rect(0, 0, 224, 10, c); s.rect(0, 118, 224, 10, c); s.paint(s.text("round", t, 20, 40, 184, 48), c)
    s.use("RAIN", (232, 236, 226)); s.rect(0, 0, 512, 62, (30, 92, 122)); s.paint(s.text("sans", "OUR RAIN GARDEN", 40, 14, 432, 34), wht); s.rect(20, 78, 230, 220, (176, 214, 230)); s.paint(fill((320, 512), [[(20, 190), (80, 196), (110, 236), (170, 236), (200, 194), (250, 190), (250, 298), (20, 298)]]), (126, 92, 60)); s.paint(fill((320, 512), [[(84, 206), (196, 206), (170, 236), (110, 236)]]), (64, 130, 190))
    [s.line(x, 90 + (x * 7) % 40, x - 8, 112 + (x * 7) % 40, 3, (60, 120, 190)) for x in range(40, 250, 24)]; [s.line(x, 196, x + k, 150, 4, (60, 130, 70)) for x in (60, 74, 210, 226) for k in (-10, 0, 10)]; [s.rect(276, 92 + 24 * i, 200 - 34 * (i % 3), 7, (90, 96, 100)) for i in range(8)]
    s.use("SKYLIGHT", (206, 214, 214), .10); [s.rect(x, 0, 7, 320, (150, 156, 158), 0, .9) for x in range(0, 320, 45)]; s.rect(0, 156, 320, 7, (150, 156, 158), 0, .9); s.R[:] = .3
    s.use("KIOSK", (196, 160, 112)); s.grain(.25, 60); s.paint(s.text("round", "SUNNYSIDE NEWS", 84, 12, 280, 34), (60, 40, 28))
    for i, (x, y, w, h, c) in enumerate(((20, 60, 110, 140, (240, 240, 230)), (142, 56, 130, 96, (110, 176, 206)), (284, 62, 144, 120, (246, 214, 110)), (26, 212, 130, 92, (150, 200, 130)), (170, 166, 100, 136, (238, 150, 120)), (286, 196, 140, 106, (240, 240, 236)))): s.rect(x, y, w, h, c); s.rect(x + 10, y + 12, w - 20, 12, np.array(c) * .45); [s.rect(x + 10, y + 36 + 14 * k, (w - 20) * (.9 - .2 * (k % 2)), 4, np.array(c) * .6) for k in range(int((h - 46) / 14))]
    for n, i in SWATCH.items():
        c = {"white": (250, 250, 246), "warm": (255, 228, 182), "red": (236, 28, 40), "amber": (255, 170, 70), "black": (14, 14, 16), "ice": (200, 232, 255)}[n]; s.a[SW_Y:SW_Y + 64, i * 64:i * 64 + 64] = np.array(c) / 255; s.e[SW_Y:SW_Y + 64, i * 64:i * 64 + 64] = np.array(c) / 255 * (0 if n == "black" else 1)
    return np.clip(s.a, .004, 1), normal_from(s.h, 2.5), np.dstack([np.ones((N, N)), np.clip(s.r, .05, 1), np.zeros((N, N))]), np.clip(s.e, 0, 1)


# ------------------------------------------------------------------------------------------------ classrooms, library, lobby
SPINES = [(168, 46, 44), (40, 86, 140), (226, 176, 60), (60, 120, 76), (230, 222, 204), (112, 64, 110), (210, 110, 50), (70, 70, 78), (120, 170, 190)]


def books(s, g, x0, y0, w, h, rows, em=.35):
    s.rect(x0, y0, w, h, (150, 104, 62), em * .8, .8); rh = h / rows
    for r in range(rows):
        s.rect(x0 + 5, y0 + r * rh + 5, w - 10, rh - 9, (74, 50, 32), em * .5, .1); x = x0 + 8
        while x < x0 + w - 14:
            b = int(g.integers(5, 12)); t = rh * g.uniform(.55, .82)
            if g.random() < .07: x += 16; continue
            s.rect(x, y0 + (r + 1) * rh - 4 - t, b, t, SPINES[int(g.integers(len(SPINES)))], em, .6); x += b + 1


def poster(s, k, x, y, w, h, em=.42):
    """Six environmental-science posters, drawn to fit any box."""
    X, Y = lambda a: x + a * w, lambda b: y + b * h; P = lambda q: fill((s.ht, s.w), [[(X(a), Y(b)) for a, b in q]]); bg = [(222, 236, 240), (238, 232, 206), (252, 226, 120), (226, 208, 178), (206, 226, 196), (22, 26, 58)][k]; s.rect(x, y, w, h, bg, em, .7)
    ttl = ["SALMON CYCLE", "WATERSHED", "POLLINATORS", "COMPOST", "NATIVE PLANTS", "NIGHT SKY"][k]; s.rect(x, y, w, h * .15, [(40, 96, 140), (60, 110, 70), (190, 110, 30), (110, 74, 44), (46, 100, 60), (60, 64, 120)][k], em); s.paint(s.text("sans", ttl, X(.06), Y(.035), w * .88, h * .085), (250, 248, 238), em)
    if k == 0:
        yy, xx = np.mgrid[0:s.ht, 0:s.w] + .5; s.paint(np.clip(w * .012 - np.abs(np.hypot(xx - X(.5), (yy - Y(.58)) * w / h * 1.0) - w * .30), 0, 1), (90, 150, 190), em)
        for i in range(5): a = i * 1.257 - 1.57; cx, cy = X(.5 + .32 * math.cos(a)), Y(.58 + .30 * math.sin(a)); r = w * (.05 + .016 * i); s.ball(cx, cy, r * 1.5, r * .6, [(240, 130, 80), (200, 160, 110), (120, 150, 130), (130, 150, 180), (206, 70, 60)][i], em, .1, .7); s.paint(fill((s.ht, s.w), [[(cx + r * 1.3, cy), (cx + r * 2.1, cy - r * .6), (cx + r * 2.1, cy + r * .6)]]), (120, 120, 120), em)
    elif k == 1:
        s.paint(P([(.06, .9), (.06, .45), (.3, .22), (.5, .42), (.72, .24), (.94, .5), (.94, .9)]), (130, 180, 120), em); q = [(.5, .42), (.46, .55), (.56, .66), (.48, .78), (.54, .9)]
        for a, b in zip(q, q[1:]): s.line(X(a[0]), Y(a[1]), X(b[0]), Y(b[1]), max(3, w * .05), (60, 130, 196), em)
        for a, b in (((.28, .4), (.48, .56)), ((.76, .42), (.54, .64)), ((.22, .66), (.49, .77))): s.line(X(a[0]), Y(a[1]), X(b[0]), Y(b[1]), max(2, w * .025), (60, 130, 196), em)
    elif k == 2:
        for i in range(5): cx, cy = X(.2 + .3 * (i % 3) + .12 * (i // 3)), Y(.42 + .32 * (i // 3)); [s.ball(cx + w * .07 * math.cos(a), cy + w * .07 * math.sin(a), w * .05, w * .05, [(226, 90, 130), (250, 250, 244), (150, 90, 190)][i % 3], em, 0, .8) for a in np.arange(6) * 1.047]; s.ball(cx, cy, w * .045, w * .045, (110, 70, 30), em, 0, .9)
        s.ball(X(.5), Y(.58), w * .10, w * .065, (246, 186, 40), em, .1, .7); [s.rect(X(.46 + .05 * i), Y(.58) - w * .05, w * .018, w * .10, (30, 26, 24), em) for i in range(3)]
    elif k == 3:
        for i, c in enumerate(((120, 84, 50), (150, 110, 60), (96, 130, 60), (196, 120, 60))): s.rect(X(.2), Y(.80 - .13 * i), w * .6, h * .12, c, em)
        for i in range(3): s.line(X(.2), Y(.3 + .2 * i), X(.2), Y(.92), max(2, w * .03), (70, 48, 30), em)
    elif k == 4:
        for i in range(4):
            cx, b = X(.17 + .22 * i), Y(.92); s.line(cx, b, cx, Y(.38), max(2, w * .018), (50, 110, 60), em)
            for j in range(5): t = Y(.44 + .09 * j); [s.line(cx, t + h * .05, cx + o * w * (.05 + .01 * j), t, max(2, w * .022), (70, 140, 70), em) for o in (-1, 1)]
            s.ball(cx, Y(.35), w * .05, w * .05, [(200, 60, 70), (244, 200, 70), (150, 110, 200), (240, 240, 236)][i], em, .1, .7)
    else:
        g = np.random.default_rng(9); [s.paint(s.disc(X(g.uniform(.05, .95)), Y(g.uniform(.2, .96)), w * g.uniform(.006, .016)), (255, 250, 220), em) for _ in range(34)]; D = [(.2, .4), (.34, .36), (.45, .44), (.58, .5), (.62, .66), (.82, .68), (.8, .52)]
        for a, b in zip(D, D[1:] + [D[3]]): s.line(X(a[0]), Y(a[1]), X(b[0]), Y(b[1]), 2, (150, 170, 230), em)


def classroom(s, g, v):
    """Teaching wall: sage plaster over a pale blue cabinet run, slate or whiteboard, posters, clock and flag (opb.org, December 2026)."""
    W, H = s.w, s.ht; yy = np.mgrid[0:H, 0:W][0] / H; s.rect(0, 0, W, H, (158, 166, 136), .42); s.A[:] *= (1.08 - .18 * yy)[..., None]; s.rect(0, H - 128, W, 128, (206, 196, 172), .36); s.rect(0, H - 132, W, 6, (132, 98, 64), .3); s.rect(0, H - 14, W, 14, (110, 80, 54), .2)
    bx = (296, 310)[v % 2]; bw = 420; slate = v in (0, 2); s.rect(bx - 8, 96, bw + 16, 164, (142, 102, 64), .32, .9); s.rect(bx, 104, bw, 142, (44, 78, 62) if slate else (240, 242, 242), .30 if slate else .55); s.rect(bx, 246, bw, 8, (170, 128, 84), .4, 1)
    ink = (232, 236, 226) if slate else (40, 60, 130); L = [("JOHNSON CREEK FIELD DAY", "pack boots + rain coat", "water temp   pH   turbidity"), ("CITIZEN SCIENCE", "why does what we do matter?", "observe  record  share"), ("YEAR OF THE RIVER", "salmon  otter  heron", "map your watershed"), ("GARDEN CREW", "harvest kale   feed hens", "turn the compost")][v]
    for i, t in enumerate(L): s.paint(s.text("script" if i else "round", t, bx + 24, 114 + 42 * i, bw - 120, 30 if i else 26), ink if i != 1 else ((246, 206, 120) if slate else (196, 60, 50)), .6)
    s.line(bx + bw - 78, 230, bx + bw - 48, 130, 4, ink, .5); s.line(bx + bw - 48, 130, bx + bw - 16, 230, 4, ink, .5); s.line(bx + bw - 66, 190, bx + bw - 30, 190, 4, ink, .5)
    for i, x in enumerate((24, 128)): poster(s, (2 * v + i) % 6, x, 66, 88, 122)
    for i, x in enumerate(range(bx + bw + 24, W - 92, 102)): poster(s, (2 * v + 2 + i) % 6, x, 60 + 8 * (i % 2), 90, 124)
    s.paint(s.disc(bx + bw / 2, 52, 24), (40, 40, 44), .2); s.paint(s.disc(bx + bw / 2, 52, 20), (248, 248, 244), .6); s.line(bx + bw / 2, 52, bx + bw / 2, 38, 3, (30, 30, 34), .3); s.line(bx + bw / 2, 52, bx + bw / 2 + 10, 57, 3, (30, 30, 34), .3)
    for i in range(14):                                 # alphabet of leaves over the board
        s.rect(bx + 4 + 30 * i, 78, 24, 14, [(224, 90, 60), (240, 190, 70), (90, 160, 90), (80, 140, 190)][i % 4], .45)
    cx = W - 290 if v % 2 == 0 else 16; s.rect(cx, 226, 276, 144, (134, 168, 188), .34, .8); [s.rect(cx + 6 + 68 * i, 236, 60, 62, (150, 182, 200), .36, .95) for i in range(4)]; [s.rect(cx + 6 + 68 * i, 304, 60, 60, (150, 182, 200), .34, .95) for i in range(4)]; [s.rect(cx + 52 + 68 * i, 262, 5, 12, (210, 200, 170), .4) for i in range(4)]
    s.rect(cx, 220, 276, 8, (186, 142, 92), .42, 1); [s.ball(cx + 30 + 60 * i, 206, 13, 15, [(206, 90, 60), (70, 140, 80), (236, 190, 80), (80, 130, 190)][i], .4, .2, .6) for i in range(4)]
    bx2 = 20 if v % 2 == 0 else W - 274; books(s, g, bx2, 250, 250, 118, 2); s.line(W - 26, 30, W - 66, 84, 4, (190, 150, 80), .4); s.paint(fill((H, W), [[(W - 62, 48), (W - 34, 40), (W - 30, 96), (W - 66, 104)]]), (186, 44, 54), .4)


def tex_interior():
    s = Sheet(IREG); g = np.random.default_rng(1925); rows = SHEETS["SS_Interior"][1]
    for k, (h, hm, wm, _) in IBANDS.items():
        r = slice(*rows[k]); fine, mid = noise(h, N, hm, wm, .3, 6, seed=41 + h), noise(h, N, hm, wm, 1.3, .2, seed=42 + h); y, x = np.mgrid[0:h, 0:N]
        if k == "FLOOR": gr = noise(h, N, hm * 10, wm, 1.0, .5, seed=7); t = g.random((20, 16))[y // 8, (x + 61 * (y // 8 % 5)) % N // 128]; a = np.array([.66, .45, .255]) * (.74 + .26 * gr + .18 * t)[..., None]; a[y % 8 == 0] *= .72; e, ro = .30, .34      # strip maple
        elif k == "CEIL": a = np.array([.86, .84, .78]) * (.95 + .1 * mid)[..., None]; a[(y % 24 < 1) | (x % 48 < 1)] *= .82; e, ro = .40, .9                     # acoustic tile
        elif k == "SAGEW": a = np.array([.60, .635, .51]) * (.95 + .1 * mid)[..., None]; e, ro = .42, .85
        elif k == "CREAMW": a = np.array([.86, .80, .66]) * (.95 + .1 * mid)[..., None]; e, ro = .42, .85
        elif k == "OAK": gr = noise(h, N, hm * 14, wm * .6, 1.0, .5, seed=44); a = np.array([.74, .55, .34]) * (.74 + .5 * gr)[..., None]; e, ro = .30, .5
        else: a = np.array([.20, .40, .60]) * (.95 + .1 * mid)[..., None]; e, ro = .30, .45
        s.a[r] = np.clip(a, 0, 1); s.e[r] = np.clip(a, 0, 1) * e; s.r[r] = ro; s.h[r] = .5 + .2 * (fine - .5)
    for v in range(4): s.use(f"CLASS{v}"); classroom(s, g, v)
    # --- the double-height hall: bookcases below, banners and a mezzanine rail above
    s.use("HALL", (222, 208, 176), .42); W, H = s.w, s.ht; yy = np.mgrid[0:H, 0:W][0] / H; s.A[:] *= (1.05 - .15 * yy)[..., None]; s.rect(0, 232, W, 10, (150, 108, 68), .36, 1); s.rect(0, H - 12, W, 12, (110, 80, 54), .2)
    for i in range(8):
        x = 14 + i * 190; books(s, g, x, 262, 164, 142, 4, .38); s.rect(x - 4, 254, 172, 9, (176, 128, 80), .4, 1)
        for o in (0, 1): s.rect(x + 172 + o * 6, 20, 3, 212, (190, 172, 138), .36)
    for i, t in enumerate(("READ", "OBSERVE", "GROW", "RESTORE")):
        x = 100 + i * 380; c = [(40, 104, 130), (190, 110, 50), (70, 130, 70), (150, 60, 60)][i]; s.rect(x, 30, 150, 190, c, .42, .8); s.paint(s.text("round", t, x + 12, 50, 126, 34), (250, 244, 224), .6); s.ball(x + 75, 150, 40, 40, (246, 206, 90), .5, .1, .8); s.paint(fill((H, W), [[(x + 30, 200), (x + 75, 120), (x + 120, 200)]]), np.array(c) * .6, .4)
        poster(s, i, x + 190, 50, 110, 150)
    # --- vestibule: half flight up to inner doors, trophy case, paper salmon
    s.use("LOBBY", (222, 206, 172), .42); W, H = s.w, s.ht; s.rect(0, 300, W, 116, (150, 166, 136), .36); [s.rect(118 + 8 * i, 404 - 16 * i, 276 - 16 * i, 15, np.array((176, 170, 158)) * (.8 + .05 * i), .32, .5) for i in range(5)]; s.rect(166, 120, 180, 220, (146, 98, 56), .36, .8); s.rect(254, 120, 4, 220, (60, 40, 26), .2); [s.rect(x, 140, 56, 96, (255, 226, 170), .85) for x in (182, 274)]
    s.rect(166, 76, 180, 36, (34, 92, 120), .45); s.paint(s.text("round", "WELCOME", 184, 82, 144, 24), (250, 244, 224), .7); books(s, g, 14, 190, 120, 160, 3); poster(s, 0, 20, 50, 100, 126); poster(s, 1, 390, 60, 100, 130); s.rect(384, 226, 112, 90, (120, 84, 52), .3); s.rect(392, 234, 96, 74, (206, 214, 196), .5)
    for i in range(7): x, y = 20 + 72 * i, 24 + 8 * (i % 2); s.ball(x, y, 22, 8, [(226, 90, 70), (80, 140, 180), (240, 170, 70)][i % 3], .5, .1, .8)
    for k in range(6): s.use(f"POSTER{k}"); poster(s, k, 0, 0, s.w, s.ht)
    s.use("BOOKS"); books(s, g, 0, 0, s.w, s.ht, 2); s.use("CUBBY", (190, 146, 96), .34); [s.rect(8 + 63 * i, 8 + 84 * j, 55, 76, (90, 62, 40), .2, .1) for i in range(8) for j in range(2)]; [s.ball(36 + 63 * i, 54 + 84 * j, 20, 26, SPINES[(i * 3 + j) % 9], .34, .1, .6) for i in range(8) for j in range(2)]
    return np.clip(s.a, .004, 1), normal_from(s.h, 1.6), np.dstack([np.ones((N, N)), np.clip(s.r, .05, 1), np.zeros((N, N))]), np.clip(s.e, 0, 1)


# ------------------------------------------------------------------------------------------------ brick, trim and ground sheets
def ramp(t, *cols):
    """Blend through sRGB byte colours with t in 0..1."""
    C = np.array(cols, float) / 255; t = np.clip(t, 0, 1) * (len(C) - 1); i = np.minimum(t.astype(int), len(C) - 2); f = (t - i)[..., None]; return C[i] * (1 - f) + C[i + 1] * f


BRICK_TONES = ((88, 44, 40), (116, 53, 45), (136, 61, 50), (152, 71, 56), (168, 86, 66))


def tex_brick():
    """72 courses of red-brown tapestry brick in running bond, 22 to the row, a few flashed dark, with raked buff joints."""
    g = np.random.default_rng(1925); R, C = 72, 22; y, x = np.mgrid[0:N, 0:N] + .5; r = (y / N * R).astype(int); xs = (x / N * C + (r % 2) * .5) % C; c = xs.astype(int); fx, fy = xs - c, y / N * R - r
    ex, ey = np.minimum(fx, 1 - fx) * N / C, np.minimum(fy, 1 - fy) * N / R; wob = noise(N, N, 4.8, 4.8, .5, 4, 60, seed=5) - .5; e = np.minimum(ex - 1.9, ey - 2.1) + 2.0 * wob; j = np.clip(1 - e, 0, 1); r1, r2 = g.random((R, C))[r, c], g.random((R, C))[r, c]
    fine, mid, drag = noise(N, N, 4.8, 4.8, .3, 30, seed=1), noise(N, N, 4.8, 4.8, 1.2, .3, seed=2), noise(N, N, 4.8 * 6, 4.8, .6, 6, seed=3)
    a = ramp(.16 + .70 * r1 + .40 * (mid - .5), *BRICK_TONES) * (.86 + .22 * fine + .12 * drag)[..., None]; a[r2 > .93] *= np.array([.62, .62, .72]); a[r2 < .04] *= 1.14
    a = a * (1 - j[..., None]) + np.array([.60, .53, .44]) * (.78 + .32 * fine)[..., None] * j[..., None]; a *= (.94 + .12 * mid)[..., None]
    return a, np.clip(e / 3.5, 0, 1) * (.72 + .12 * r2) + .16 * drag + .10 * fine, .82 + .10 * j + .06 * (fine - .5), np.zeros((N, N))


def trim_band(k, h, hm, wm):
    """albedo, height, roughness, metal for one trim band."""
    n = lambda b=1.0, lo=0, hi=1e9, s=0: noise(h, N, hm, wm, b, lo, hi, 100 + 17 * s + len(k) * 7 + ord(k[0])); fine, mid = n(.3, 20, s=1), n(1.2, .4, s=2); y, x = np.mgrid[0:h, 0:N]; one = np.ones((h, N)); stone = np.array(STONE_RGB) / 255; grey = lambda a: np.dstack([a] * 3)
    if k in ("STONE", "STONES"):                        # cast stone; the block version is jointed every 0.6 m up and 0.9 m along
        a = one * (.94 + .10 * (mid - .5) + .10 * (fine - .5)); sm = np.clip((n(1.4, .2, 3, 5) - .56) * 3, 0, 1); a *= 1 - .10 * sm; j = 0 * one
        if k == "STONE": j = np.maximum(np.clip(2.2 - np.minimum(y % (h // 2), h // 2 - y % (h // 2)), 0, 1), np.clip(2.0 - np.minimum((x + 128 * (y // (h // 2) % 2)) % 256, 256 - (x + 128 * (y // (h // 2) % 2)) % 256), 0, 1))
        return a[..., None] * stone * (1 - .32 * j)[..., None], .4 * fine + .2 * mid - .8 * j, .86 * one, 0
    if k == "CORNICE":                                  # the weathered crown: lichen grey with black water streaks
        st = np.clip((noise(h, N, hm * .3, wm * 5, 1.1, .5, 20, 91) - .50) * 3.2, 0, 1); a = (.56 + .12 * (mid - .5) + .14 * (fine - .5)) * (1 - .46 * st * np.clip(mid * 2.2 - .55, .1, 1)); return np.dstack([a * 1.0, a * .98, a * .91]), .5 * fine + .3 * mid, .93 * one, 0
    if k == "CONC":                                     # board-marked foundation concrete with damp runs
        bd = np.clip(1.4 - np.minimum(y % 64, 64 - y % 64), 0, 1); st = np.clip((noise(h, N, hm * .25, wm * 3, 1.2, .3, 8, 93) - .58) * 3, 0, 1); a = (.60 + .12 * (mid - .5) + .14 * (fine - .5)) * (1 - .18 * bd) * (1 - .22 * st); return np.dstack([a, a * .975, a * .92]), .5 * fine + .3 * mid - .5 * bd, .92 * one, 0
    if k == "SOLDIER":                                  # bricks on end
        g = np.random.default_rng(9); xs = x / N * 72; c = xs.astype(int); e = np.minimum(np.minimum(xs - c, 1 - xs + c) * N / 72 - 2.1, np.minimum(y, h - y) - 2.0); j = np.clip(1 - e, 0, 1); a = ramp(.12 + .72 * g.random(72)[c] + .4 * (mid - .5), *BRICK_TONES) * (.86 + .3 * fine)[..., None]; return a * (1 - j[..., None]) + np.array([.58, .51, .42]) * j[..., None], np.clip(e / 3.5, 0, 1) * .8 + .15 * fine, .84 + .08 * j, 0
    if k == "STEEL": return grey(one * (.90 + .14 * (mid - .3))), .5 + .1 * fine, .46 + .16 * mid, .35
    if k == "METAL": return grey(one * (.90 + .12 * mid)), .5 * one, .34 + .18 * mid, .55
    if k == "PAINT": return grey(.92 + .08 * mid + .04 * (fine - .5)), .5 + .1 * fine, .48 + .12 * mid, 0
    if k == "WOOD":                                     # sawn cedar, two boards high, butt joints
        gr = noise(h, N, hm * 14, wm * .6, 1.0, .5, seed=61); bd = np.clip(2 - np.minimum(y % (h // 2), h // 2 - y % (h // 2)), 0, 1); a = (.72 + .46 * gr) * np.where((x + 300 * (y // (h // 2))) % 1024 < 3, .6, 1) * (1 - .35 * bd); return np.dstack([a, a * .97, a * .92]), gr - .6 * bd, .80 * one, 0
    if k == "DECK": p = np.clip((.5 + .5 * np.cos(x / N * 2 * math.pi * 88)) * 2.2 - .6, 0, 1); return grey((.62 + .36 * p) * (.94 + .1 * mid)), p, .48 + .1 * mid, .45
    g = np.random.default_rng(17); rw = (y // 32) % 8; c = (x + 37 * rw * rw) % N // 64; e = np.clip(3 - y % 32, 0, 1); a = (.40 + .16 * g.random((8, 32))[rw, c] + .18 * (fine - .5)) * (1 - .5 * e) * np.where((x + 37 * rw * rw) % 64 < 2, .7, 1); return np.dstack([a * .98, a, a * 1.03]), (y % 32) / 32 * .7 + .3 * fine, .95 * one, 0      # SHINGLE


def ground_band(k, h, hm, wm):
    n = lambda b=1.0, lo=0, hi=1e9, s=0: noise(h, N, hm, wm, b, lo, hi, 300 + 13 * s + ord(k[0])); fine, mid = n(.25, 30, s=1), n(1.3, .3, s=2); y, x = np.mgrid[0:h, 0:N]; one = np.ones((h, N)); g = np.random.default_rng(ord(k[0]))
    if k == "WALK":                                     # 1.5 m flags with tooled joints
        j = np.maximum(np.clip(1 - (np.minimum(x % 512, 512 - x % 512) - 2) / 2, 0, 1), np.clip(1 - (np.minimum(y % (h / 2), h / 2 - y % (h / 2)) - 1.5) / 1.5, 0, 1)); a = (.60 + .10 * (mid - .5) + .14 * (fine - .5)) * (1 - .42 * j); return np.dstack([a, a * .98, a * .94]), .4 * fine + .3 * mid - .9 * j, .90 - .06 * mid, 0
    if k == "ROOF":                                     # white coated membrane with dirt fans and laps, as the 2024 ortho shows it
        d = np.clip((n(1.3, .12, 3, 3) - .54) * 2.6, 0, 1); lap = np.clip(1 - np.abs(x % 512 - 256) / 2.5, 0, 1); a = .80 - .13 * d * (.5 + .7 * fine) - .10 * lap + .04 * (fine - .5); return np.dstack([a, a * .995, a * .975]), .2 * fine + .5 * lap - .2 * d, .60 + .25 * d, 0
    sp = lambda c, col, ln, wd, seed: _chips(h, c, col, ln, wd, seed)
    if k == "MULCH": a, z = sp(5200, ((150, 104, 62), (190, 142, 88), (116, 78, 48), (206, 166, 112), (92, 62, 42)), 15, 4, 5); a = a * .62 + np.array([.36, .245, .155]) * .38; return a * (.80 + .4 * fine)[..., None], z + .3 * fine, .96 * one, 0
    if k == "LEAF": a, z = sp(6400, ((60, 104, 48), (84, 134, 58), (44, 82, 42), (110, 154, 70), (72, 118, 62)), 11, 7, 6); return a, z, .74 * one, 0
    if k == "SOIL": a = (.16 + .10 * mid + .16 * (fine - .4)).clip(.03, 1); return np.dstack([a * 1.15, a * .88, a * .66]), fine, .97 * one, 0
    a, z = sp(3000, ((150, 148, 144), (176, 170, 158), (120, 122, 124), (196, 190, 178), (136, 124, 110)), 13, 11, 8); return a * (.85 + .3 * fine)[..., None], z + .2 * fine, .82 * one, 0      # PEBBLE


def _chips(h, count, cols, ln, wd, seed):
    """Overlapping shaded ellipses, wrapping both ways: bark chips, leaves and river stones."""
    g = np.random.default_rng(seed); a, z = np.zeros((h, N, 3)) + np.array(cols[2]) / 255 * .45, np.zeros((h, N)); R = ln + 2; yy, xx = np.mgrid[-R:R + 1, -R:R + 1]
    for i in range(count):
        cy, cx, t = int(g.integers(h)), int(g.integers(N)), g.uniform(0, math.pi); u, v = (xx * math.cos(t) + yy * math.sin(t)) / (ln * g.uniform(.6, 1)), (yy * math.cos(t) - xx * math.sin(t)) / (wd * g.uniform(.7, 1)); q = u * u + v * v; m = q < 1; r, c = (cy + yy[m]) % h, (cx + xx[m]) % N
        a[r, c] = np.array(cols[int(g.integers(len(cols)))]) / 255 * (.62 + .46 * np.sqrt(1 - q[m]) - .16 * v[m])[:, None] * g.uniform(.8, 1.12); z[r, c] = .3 + .5 * np.sqrt(1 - q[m]) + .2 * i / count
    return np.clip(a, 0, 1), z


def sheet(mat, fn, ks):
    al, nr, om = np.zeros((N, N, 3)), np.zeros((N, N, 3)), np.ones((N, N, 3)); bands, rows = SHEETS[mat]
    for k, (h, hm, wm, _) in bands.items():
        r = slice(*rows[k]); t = fn(k, h, hm, wm); al[r] = np.clip(t[0], .004, 1); nr[r] = normal_from(t[1], ks.get(k, 1.6)); om[r, :, 0] = np.clip(.72 + .5 * blur(t[1], 2), .6, 1); om[r, :, 1] = np.clip(t[2], .05, 1); om[r, :, 2] = t[3]
    return al, nr, om


def textures():
    """Material -> (albedo, normal, ORM[, emission]), every sheet 2048 x 2048."""
    a, h, r, m = tex_brick(); brick = (np.clip(a, .004, 1), normal_from(h, 2.8), np.dstack([np.clip(.68 + .42 * blur(h, 2), .6, 1), np.clip(r, .05, 1), m]))
    return {"SS_Brick": brick, "SS_TrimStone": sheet("SS_TrimStone", trim_band, {"PAINT": .4, "STEEL": .5, "METAL": .4, "SOLDIER": 2.6, "DECK": 3.0, "SHINGLE": 2.4, "STONES": .9, "STONE": 1.4}),
            "SS_RoofGround": sheet("SS_RoofGround", ground_band, {"MULCH": 2.4, "LEAF": 2.2, "PEBBLE": 2.6}), "SS_Interior": tex_interior(), "SS_Signage": tex_signage()}


# ------------------------------------------------------------------------------------------------ Blender: materials, objects, export
def load_img(tmp, name, a, data):
    """Write the PNG to disk, load it, reload it from disk, then pack: generated buffers can embed black in 5.3."""
    p = tmp / f"{name}.png"; write_png(p, a); im = bpy.data.images.load(str(p)); im.name = name; im.colorspace_settings.name = "Non-Color" if data else "sRGB"; im.reload(); im.pack(); return im


GLASS = {"SS_GlassClear": ((.050, .060, .062), .26, .05), "SS_GlassFrost": ((.40, .45, .44), .84, .50)}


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
        if len(t) > 3: L(node(load_img(tmp, name + "_emission", t[3], False)), bs.inputs["Emission Color"]); bs.inputs["Emission Strength"].default_value = 1.8 if name == "SS_Signage" else .9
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
    root = bpy.data.objects.new("SunnysideSchool_Markers", None); sc.objects.link(root)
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
OBJECTS = ("Sunnyside_Building", "Sunnyside_Roof", "Sunnyside_Yard", "Sunnyside_Grounds")
KINDS = ("BOX_", "FLOOR_", "PROP_", "POLE_")


def check_geometry():
    """Everything that can be proved without Blender. Returns the triangle count."""
    tris, stats, mats = 0, {}, {}; lo, hi = np.full(3, 1e9), np.full(3, -1e9)
    for (o, m), b in BUCKETS.items():
        v = np.array(b.v); assert np.isfinite(v).all() and np.isfinite(np.array(b.uv)).all(), (o, m); assert len(b.v) == len(b.uv) == len(b.c) and len(b.f) == len(b.s), (o, m)
        t = sum(len(f) - 2 for f in b.f); tris += t; stats[o] = stats.get(o, 0) + t; mats[m] = mats.get(m, 0) + t; lo, hi = np.minimum(lo, v.min(0)), np.maximum(hi, v.max(0)); assert min(np.linalg.norm(normal([v[i] for i in f])) for f in b.f) > 1e-7, (o, m, "degenerate face")
        if m != "SS_Brick": vv = np.array(b.uv)[:, 1]; assert vv.min() >= 0 and vv.max() <= 1, (o, m, "v leaves the sheet", vv.min(), vv.max())
    print(f"footprint {len(RING)} surveyed corners, lowest grade {DEM_MIN:.2f}, skirt {Y_SKIRT:.2f}, portal sill {E_:.2f}, coping {Y_TOP:.2f} (lidar maximum {LIDAR_MAX:.2f})"); print("triangles", stats, "total", tris); print("by material", mats)
    kinds = {k: sum(m[0].startswith(k) for m in MARK) for k in KINDS}; print("markers", len(MARK), kinds); print("bounds", lo.round(3), hi.round(3))
    assert set(stats) == set(OBJECTS) and set(mats) == set(MATS), (set(MATS) - set(mats), set(OBJECTS) ^ set(stats)); check_bounds(lo, hi); assert MIN_TRIS <= tris <= MAX_TRIS, f"{tris} triangles"
    assert sum(kinds.values()) == len(MARK) and kinds["BOX_"] >= 40 and kinds["FLOOR_"] >= 20 and kinds["PROP_"] >= 20 and kinds["POLE_"] >= 15, kinds; check_survey(); check_markers(); return tris


def check_bounds(lo, hi):
    """The school stands on its survey; the yard runs north to the play shed, and nothing crosses the sidewalks on 34th, 35th or Salmon."""
    for got, a, b, what in ((lo[0], -558.2, -557.0, "west"), (hi[0], -470.0, -466.5, "east"), (lo[2], min(p[1] for p in SHED) - .30, min(p[1] for p in SHED) + .05, "north"), (hi[2], Z_WALK - .2, Z_WALK + .15, "south"),
                            (lo[1], Y_SKIRT - .01, Y_SKIRT + .01, "foundation"), (hi[1], Y_TOP, LIDAR_MAX + .5, "top")): assert a <= got <= b, f"{what}: {got:.3f} outside {a:.3f} .. {b:.3f}"


def check_survey():
    """Every surveyed corner of B1 carries a wall corner, or lies within 15 cm of a wall that simplifies a survey jog."""
    walls = W + [ANX_W, ANX_N, ANX_E, AUD_E, AUD_N1, AUD_N2, AUD_W, STG_E, STG_N, STG_W]; far = 0.0
    for x, z in RING: far = max(far, min(float(np.linalg.norm(V(x, 0, z) - w.o - w.u * min(max((V(x, 0, z) - w.o) @ w.u, 0), w.L))) for w in walls))
    print(f"largest distance from a surveyed corner to a wall: {far * 100:.1f} cm"); assert far < .15, far


def check_markers():
    """Colliders are right-handed, unsheared boxes of real size; walks match their paving; both portals and the pavilion steps can be reached on foot."""
    for n, p, R, s in MARK: assert np.allclose(R.T @ R, np.eye(3), atol=1e-6) and np.linalg.det(R) > .999 and min(s) > .01, n
    boxes = [(n, np.array(p), R, np.array(s) / 2) for n, p, R, s in MARK if n.startswith(("BOX_", "PROP_"))]; floors = [(np.array(p), R, np.array(s) / 2) for n, p, R, s in MARK if n.startswith("FLOOR_")]; poles = [(p, s) for n, p, R, s in MARK if n.startswith("POLE_")]
    for A, B, width in PATHS:
        for t in np.linspace(.10, .97, 24):
            q = A + (B - A) * t; best = -1e9; assert q[1] > dem(q[0], q[2]) + .02, f"walk dips under the terrain at {q.round(2)}"
            for p, R, h in floors:
                up = R[:, 1]; y = q[1] - ((q - p) @ up - h[1]) / up[1]; l = np.abs(R.T @ (V(q[0], y, q[2]) - p)) - h
                if max(l) < 1e-6 and y < q[1] + 1: best = max(best, y)
            assert abs(best - q[1]) < .05, f"walk collider {best - q[1]:+.3f} m off at {q.round(2)}"
            for n, p, R, h in boxes: l = np.abs(R.T @ (q + UP * .95 - p)) - h; assert not (l[0] < .25 and l[1] < .7 and l[2] < .25), f"{n} blocks the walk at {q.round(2)}"
            for p, s in poles: assert math.hypot(p[0] - q[0], p[2] - q[2]) > s[0] / 2 + .3, f"a pole stands in the walk at {q.round(2)}"


def verify_glb(path):
    """Read the exported file back: nodes, markers, budget, bounds, material flags, and every packed texture decoded and not black."""
    data = path.read_bytes(); n = struct.unpack_from("<I", data, 12)[0]; g = json.loads(data[20:20 + n]); blob = data[28 + n:]; tris, lo, hi = 0, np.full(3, 1e9), np.full(3, -1e9); names = {q["name"]: q for q in g["nodes"]}
    for q in (*OBJECTS, "SunnysideSchool_Markers"): assert q in names, f"missing node {q}"
    kids = [g["nodes"][i]["name"] for i in names["SunnysideSchool_Markers"]["children"]]; assert len(kids) == len(MARK) and all(sum(k.startswith(p) for k in kids) for p in KINDS)
    for m in g["meshes"]:
        for p in m["primitives"]:
            a = g["accessors"][p["attributes"]["POSITION"]]; tris += g["accessors"][p["indices"]]["count"] // 3; lo, hi = np.minimum(lo, a["min"]), np.maximum(hi, a["max"]); mat = g["materials"][p["material"]]["name"]; assert "TEXCOORD_0" in p["attributes"] and ("COLOR_0" in p["attributes"] or mat in GLASS), mat
    check_bounds(lo, hi); assert MIN_TRIS <= tris <= MAX_TRIS, tris; mats = {m["name"]: m for m in g["materials"]}; assert set(mats) == set(MATS), sorted(mats)
    for k, (_, al, _) in GLASS.items(): assert mats[k]["alphaMode"] == "BLEND" and abs(mats[k]["pbrMetallicRoughness"]["baseColorFactor"][3] - al) < .01
    for k, m in mats.items():
        if k not in GLASS: assert "baseColorTexture" in m["pbrMetallicRoughness"] and "metallicRoughnessTexture" in m["pbrMetallicRoughness"] and "normalTexture" in m and "occlusionTexture" in m, f"{k} lost a map"
    for k in ("SS_Interior", "SS_Signage"): assert "emissiveTexture" in mats[k], k
    assert len(g["images"]) == 17, len(g["images"]); tmp = Path(tempfile.mkdtemp(prefix="sunnyside_verify_"))
    try:
        for i, im in enumerate(g["images"]):
            bv = g["bufferViews"][im["bufferView"]]; raw = blob[bv.get("byteOffset", 0):bv.get("byteOffset", 0) + bv["byteLength"]]; assert raw[:8] == b"\x89PNG\r\n\x1a\n", im.get("name"); p = tmp / f"{i}.png"; p.write_bytes(raw); q = bpy.data.images.load(str(p)); q.colorspace_settings.name = "Non-Color"; a = np.empty(len(q.pixels), np.float32); q.pixels.foreach_get(a); a = a.reshape(-1, q.channels)[:, :3]
            print(f"  PNG {im.get('name', i):<26} {q.size[0]}x{q.size[1]}  max {a.max() * 255:.0f}  mean {a.mean() * 255:.0f}  {len(raw) / 1e6:.2f} MB"); assert tuple(q.size) == (N, N) and a.max() > .5 and a.std() > .005, f"{im.get('name')} is black, flat or the wrong size"; bpy.data.images.remove(q)
    finally: shutil.rmtree(tmp, ignore_errors=True)
    print(f"RESULT {path.name}: {tris} tris, {len(mats)} materials, {len(g['images'])} PNGs, {len(kids)} markers, {len(data) / 1e6:.1f} MB, bounds {lo.round(2)} .. {hi.round(2)}")


# ------------------------------------------------------------------------------------------------ inspection sheet
VIEWS = [("salmon_front", (-537.0, 51.5, -388.0), (-514.0, 52.0, -430.0), 24, 1.0), ("portal_3421", (-531.2, 49.3, -415.6), (-525.6, 52.0, -428.0), 24, 1.0),      # name, eye, target, lens, daylight
         ("yard_and_rear", (-566.0, 62.0, -512.0), (-522.0, 49.0, -464.0), 24, 1.0), ("dusk_classrooms", (-546.5, 49.2, -411.5), (-531.0, 51.6, -431.0), 22, .10)]


def studio_ground():
    """Street, sidewalk and schoolyard for the render only: (name, quad) pieces draped on the DEM."""
    out = []; cut_ = lambda a, b, n: np.linspace(a, b, n + 1)
    for name, xs, zs, lift in (("Street", cut_(-640, -400, 32), cut_(-570, -360, 28), .04), ("Sidewalk", cut_(-560.6, -464, 24), cut_(Z_WALK, -414.5, 1), WALK), ("Sidewalk", cut_(-560.6, -557.8, 1), cut_(-500, Z_WALK, 14), WALK)):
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
        cam.location = B(at); cam.rotation_euler = (B(to) - B(at)).to_track_quat("-Z", "Y").to_euler(); cam.data.lens = lens; rear = name.startswith("yard")
        so.rotation_euler = Vector(B((.55, -.70, .62) if rear else (.50, -.72, -.55))).to_track_quat("-Z", "Y").to_euler(); sun.energy = 3.4 if day > .5 else 0.0; bg.inputs[0].default_value = (.42, .55, .78, 1) if day > .5 else (.16, .20, .42, 1); bg.inputs[1].default_value = .9 if day > .5 else .35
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
    bpy.ops.wm.read_factory_settings(use_empty=True); build(); tmp = Path(tempfile.mkdtemp(prefix="sunnyside_tex_"))
    try:
        to_objects(make_materials(tmp, textures())); OUT.parent.mkdir(parents=True, exist_ok=True)
        bpy.ops.export_scene.gltf(filepath=str(OUT), export_format="GLB", export_yup=True, export_apply=False, export_image_format="AUTO", export_tangents=True, export_vertex_color="ACTIVE", export_all_vertex_colors=False, export_animations=False, export_cameras=False, export_lights=False)
        patch_glb(OUT); verify_glb(OUT)
    finally: shutil.rmtree(tmp, ignore_errors=True)
    if RENDER: render_sheet(RENDER)


if __name__ == "__main__":
    main()
