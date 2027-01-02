#!/usr/bin/env python3
"""
V16  SE HAWTHORNE 48TH-51ST NEON BLOCK HERO  (Space Room Lounge 4800, QuarterWorld Arcade 4811, Sapphire Hotel 5008) with the photographed neighbours
-----------------------------------------------------------------------------------------------------------------------------------------------------
Blender --background --python scripts/build_v16_hero_haw_spaceroom_quarterworld.py [-- --render /tmp/v16_hero_haw_sheet] [--out x.glb]
python3 scripts/build_v16_hero_haw_spaceroom_quarterworld.py --dry-run [--textures DIR]     geometry, budget, bounds, cuts, texture checks; no Blender

  1S2E06CA-12500-B1  4800 SE Hawthorne   Space Room Lounge & Genie's Too: low prow-gabled roof, painted-space murals, saucer pylon, patio
  1S2E06BD-27900-B1  4811 SE Hawthorne   QuarterWorld Arcade (1913 Alhambra / Mt. Tabor Theater) and Baoser next door: the EAST END of this long footprint
  1S2E06CA-6300-B1   5000-5018           the 1907 Sapphire Hotel: dark lap siding, two white corner oriels, black storefronts, street parklet
  1S2E06CA-6500-B1   4904                blank grey retail block            1S2E06BD-25100-B2  4917   timber-framed flats over retail
  1S2E06BD-24300-B1  4929                1923 stucco apartment court

Sources (looked at, not invented):
  data/buildings.geojson, godot_sim/data/sim_runtime.json     footprints, lidar roof heights, and the DEM everything stands on
  data/street_level_refs    bldg_1S2E06CA-12500-B1 (48th Ave mural), -6500-B1, -6300-B1, -6200-B1 (Sapphire's east wall), 1S2E06BD-25100-B2, -24300-B1, -27900-B1
  Wikimedia Commons         two QuarterWorld views, the 2014 Alhambra front, the 2022 Space Room corner view; openings are scaled off these
  cinematreasures.org/theaters/7661    2024 night view and lobby, hall and screen-room interiors; the square-on Mt. Tabor elevation
  spaceroomlounge.com, familydestinationsguide.com            pylon from below and from the east; lounge interior
  vintageportland.wordpress.com 1936, eyeamduststories.blog   both Sapphire oriels; the window lettering and back bar
  PortlandMaps Summer 2023 ortho       roof levels, solar arrays, marquee plan, patio tents, parklet

Where the brief and the evidence disagree, the evidence wins:
  * QuarterWorld does not stand at X 785..846. Those footprints are the 4917 and 4929 flats, and their photographs show flats. 4811 is the corner
    building at X 741.3..769.1 (survey, ortho and address agree). It is modelled there; the flats are modelled as flats.
  * It is on the NORTH side of Hawthorne (z is south); 4800, 4904 and 5008 are on the south side.
  * The Space Room sign is a black creased pylon with a green saucer on a stem. There is no rocket.
  * The Sapphire is clapboard, not brick, and its name is gilt window lettering; no photograph shows a neon name sign.
Interpretation, because no picture shows them: QuarterWorld's 49th Avenue and rear walls, the west half of Baoser's front, the Sapphire's west storefronts
and rear wall, the sides of the flats, everything indoors beyond what the windows show.

Geometry is authored in Godot world metres (x east, y up, z south) and exported 1:1, so the GLB mounts at Vector3.ZERO.
Collider volumes travel as empties under HawSpaceRoomQW_Markers (BOX_, FLOOR_, PROP_, POLE_; scale = size).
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
except ImportError:                                     # the system python3 has no numpy: borrow the interpreter Blender ships
    _py = sorted(Path("/Applications/Blender.app/Contents/Resources").glob("*/python/bin/python3.*"))
    if _py and "HAWQW_REEXEC" not in os.environ:
        os.execve(str(_py[-1]), [str(_py[-1]), *sys.argv], {**os.environ, "HAWQW_REEXEC": "1"})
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
OUT = arg("--out", ROOT / "godot_sim" / "assets_v4" / "v16_hero_haw_spaceroom_quarterworld.glb").resolve()
RENDER = arg("--render")
MIN_TRIS, MAX_TRIS = 14500, 17500
N = 2048                                                # every texture is N x N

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
# id, corners in the survey, and its x and z ranges
SITES = {"space": ("1S2E06CA-12500-B1", 4, (727.7, 745.7, -144.8, -126.1)), "qw": ("1S2E06BD-27900-B1", 44, (677.6, 769.1, -195.7, -164.8)), "sapph": ("1S2E06CA-6300-B1", 4, (850.2, 881.1, -143.8, -125.2)),
         "retail": ("1S2E06CA-6500-B1", 8, (784.8, 815.4, -144.9, -115.8)), "mixed": ("1S2E06BD-25100-B2", 12, (785.2, 814.8, -191.8, -166.6)), "court": ("1S2E06BD-24300-B1", 13, (816.4, 845.7, -192.2, -165.2))}


def surveyed():
    """Rings in survey order (walls then run left to right as seen from outside) and lidar roof heights (min, mean, max) above datum."""
    F_ = {f["properties"]["BLDG_ID"]: f for f in json.loads((ROOT / "data/buildings.geojson").read_text())["features"]}; Q, H = {}, {}
    for k, (i, n, b) in SITES.items():
        P = np.array([PROJ.xz(*c[:2]) for c in F_[i]["geometry"]["coordinates"][0][:-1]]); p = F_[i]["properties"]; lo, hi = P.min(0), P.max(0)
        assert len(P) == n and np.allclose((lo[0], hi[0], lo[1], hi[1]), b, atol=.11), f"the survey of {k} changed"
        Q[k] = [tuple(map(float, q)) for q in P]; H[k] = tuple((p["SURF_ELEV"] + p[a]) * .3048 for a in ("MIN_HEIGHT", "AVG_HEIGHT", "MAX_HEIGHT")) if p["SURF_ELEV"] else None
    return Q, H


SURVEY, LIDAR = surveyed()


def corner(k, x, z):
    """The surveyed corner nearest to (x, z); it must be within 15 cm."""
    q = min(SURVEY[k], key=lambda p: math.hypot(p[0] - x, p[1] - z)); assert math.hypot(q[0] - x, q[1] - z) < .15, (k, x, z, q); return q


# QuarterWorld and Baoser are the east end of a 91 m footprint. The party wall is the step in its rear outline, x = 741.3.
QA, QB, QC, QD, QE_ = (corner("qw", *q) for q in ((726.92, -165.02), (768.95, -164.83), (769.03, -181.05), (769.10, -195.40), (741.36, -195.50)))
QS = (741.30, QA[1] + (QB[1] - QA[1]) * (741.30 - QA[0]) / (QB[0] - QA[0]))
BR, BL = corner("qw", 741.13, -179.83), (QA[0] + .03, -179.97)
ANNEX = [corner("qw", *q) for q in ((741.29, -193.65), (732.69, -193.69), (727.17, -192.49), (727.09, -185.53), (733.10, -184.34), (741.15, -184.29))]
SHED = [corner("qw", *q) for q in ((732.42, -179.87), (732.35, -183.67), (727.67, -183.69), (727.74, -179.99))]
OWN = {**{k: SURVEY[k] for k in SITES if k != "qw"}, "qw": [QA, QB, QC, QD, QE_, *ANNEX]}
DEM_MIN = min(dem(*(np.array(a) + (np.array(b) - a) * t)) for P in OWN.values() for a, b in zip(P, P[1:] + P[:1]) for t in np.linspace(0, 1, 21))
Y_SKIRT = DEM_MIN - 1.25
WALK = .20                                              # the sidewalk meshes of this corridor lie .17 to .19 m above the DEM
walk = lambda x, z: dem(x, z) + WALK
# ground-floor levels; every height below is counted from these
FS, FQ, FB = 56.48, 56.58, 56.45                        # Space Room, QuarterWorld, Baoser
FH, FR, FM, FC = 57.78, 56.92, 57.06, 57.45             # Sapphire, 4904, 4917, 4929 (grade: its floor is a half storey up)
S_EAVE, S_APEX, S_FASC = FS + 3.55, FS + 5.10, .42      # soffit at the eaves and under the ridge, depth of the fascia
Q_TOP, Q_ROOF, Q_TOP2, Q_ROOF2 = FQ + 6.30, FQ + 5.72, FQ + 5.85, FQ + 5.30
B_TOP, B_ROOF = FB + 4.95, FB + 4.45
H_BELT, H_EAVE, H_TOP, H_ROOF = FH + 3.65, FH + 7.35, FH + 8.62, FH + 8.30
M_TOP, M_ROOF = FM + 13.90, FM + 13.20
C_TOP, C_ROOF = FC + 11.90, FC + 11.20


def srgb(r, g, b, k=1.0):
    f = lambda c: ((c / 255.0) / 12.92 if c <= 10.31 else ((c / 255.0 + 0.055) / 1.055) ** 2.4) * k
    return (f(r), f(g), f(b), 1.0)


WHITE = (1.0, 1.0, 1.0, 1.0)
BLACK, STEEL, GREYST, GALV = srgb(30, 31, 34), srgb(52, 55, 58), srgb(98, 102, 104), srgb(176, 180, 184)
CHROME, RUBBER, ALU, OFFWHITE = srgb(226, 230, 234), srgb(24, 24, 26), srgb(206, 208, 208), srgb(236, 236, 230)
SRBLACK, SRFASC, SRPOST, PYLON = srgb(40, 38, 46), srgb(70, 88, 86), srgb(44, 38, 62), srgb(34, 36, 48)
QGREY, QDARK, QMAROON, QBRICK, QTILE, QPANEL = srgb(152, 156, 152), srgb(58, 58, 64), srgb(128, 82, 78), srgb(122, 66, 66), srgb(112, 114, 118), srgb(138, 24, 44)
MBROWN, FINRED = srgb(92, 54, 48), srgb(214, 26, 34)
HSID, HBLACK, HTRIM, HBELT, HROOF, NAVYT = srgb(94, 98, 110), srgb(46, 44, 48), srgb(240, 240, 236), srgb(226, 224, 214), srgb(92, 92, 96), srgb(40, 48, 110)
RGREY, RBRICK, RFASC = srgb(176, 172, 164), srgb(184, 178, 168), srgb(150, 146, 140)
MDARK, MPANEL, CEDAR = srgb(66, 68, 74), srgb(88, 90, 94), srgb(158, 88, 60)
CTAN, CBAND, CMAR, CSASH = srgb(158, 142, 116), srgb(78, 72, 66), srgb(112, 58, 52), srgb(236, 234, 226)
TIMBER, OAK, VINYL, ORANGE, BLUEP, CONCR = srgb(184, 110, 62), srgb(150, 92, 52), srgb(34, 30, 32), srgb(236, 164, 92), srgb(40, 84, 140), srgb(190, 188, 182)
PURPLE, ROOFCH = srgb(120, 60, 150), srgb(84, 84, 88)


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
# Bands run the full width and repeat along u. name: (pixel rows, metres tall, metres wide, repeats upwards)
TBANDS = {"LAP": (320, 1.28, 6.4, True), "GROOVE": (256, 1.6, 6.4, True), "PANEL": (320, 2.9, 7.2, True), "CORR": (160, 1.25, 6.4, True), "SHAKE": (256, 1.2, 6.4, True), "STEEL": (96, .30, 8.0, False), "METAL": (96, .30, 8.0, False),
          "PAINT": (96, .30, 8.0, False), "WOOD": (128, .40, 6.4, False), "GLULAM": (128, .40, 6.4, False), "PLINTH": (128, .60, 7.68, False), "TILE": (64, .20, 6.4, True)}
MBANDS = {"BRICK": (768, 2.4, 6.4, True), "DIAM": (320, 1.0, 6.4, True), "SOLD": (96, .30, 6.4, False), "STUC": (640, 2.5, 8.0, True), "PBRK": (224, .70, 6.4, True)}
GBANDS = {"CONC": (512, 3.0, 6.0, True), "ASPH": (256, 2.0, 8.0, True), "ROOF": (480, 4.0, 16.0, True), "TPO": (320, 4.0, 16.0, True), "LEAF": (224, .9, 8.2, True), "GRAVEL": (128, 1.0, 16.0, True), "BAMBOO": (128, 1.8, 14.4, False)}
IBANDS = {"IFLOOR": (128, 1.5, 12.0, True), "ICEIL": (128, 2.0, 16.0, True), "IWALL": (128, 3.2, 16.0, False), "LACQ": (64, .40, 8.0, False), "CABS": (64, .80, 8.0, False)}


def _rows(bands, total):
    y, out = 0, {}
    for k, b in bands.items():
        out[k] = (y, y + b[0]); y += b[0]
    assert y == total, y
    return out


SHEETS = {"HSQ_SidingTrim": (TBANDS, _rows(TBANDS, N)), "HSQ_Masonry": (MBANDS, _rows(MBANDS, N)), "HSQ_Ground": (GBANDS, _rows(GBANDS, N)), "HSQ_Interior": (IBANDS, _rows(IBANDS, 512))}
BAND_OF = {k: m for m, (b, _) in SHEETS.items() for k in b}
# Picture regions in pixels (x, y, w, h), y down. Interior pictures start below the interior bands.
IREG = {"LOUNGE": (0, 512, 1024, 384), "SRBAR": (1024, 512, 1024, 384), "ARCADE": (0, 896, 1024, 384), "SAPBAR": (1024, 896, 1024, 384), "QWHALL": (0, 1280, 512, 384), "SAPRED": (512, 1280, 512, 384), "BAOKIT": (1024, 1280, 512, 384), "SHOP": (1536, 1280, 512, 384),
        "CABS8": (0, 1664, 1024, 384), "LEASE": (1024, 1664, 512, 384), "APTA": (1536, 1664, 170, 384), "APTB": (1706, 1664, 170, 384), "APTC": (1876, 1664, 172, 384)}
SREG = {"QWNAME": (0, 0, 1024, 320), "LB1": (1024, 0, 512, 320), "LB2": (1536, 0, 512, 320), "LB3": (0, 320, 512, 320), "LB4": (512, 320, 512, 320), "BAOSER": (1024, 320, 768, 384), "OPEN": (1792, 320, 256, 160), "LOTTO": (1792, 480, 160, 224),
        "SRCAB": (0, 640, 1024, 400), "SRLOW": (1024, 704, 1024, 224), "SAPWIN": (1024, 928, 768, 448), "COMET": (0, 1040, 768, 96), "CASE": (0, 1136, 512, 320), "ATM": (1792, 928, 128, 256), "PV": (512, 1136, 384, 256), "VENT": (768, 1392, 256, 256),
        "N4800": (1920, 928, 128, 48), "N4811": (1920, 976, 128, 48), "N5008": (1920, 1024, 128, 48), "N4917": (1920, 1072, 128, 48), "N4929": (1920, 1120, 128, 48), "QDOOR": (0, 1456, 512, 384), "SDOOR": (512, 1392, 256, 448), "NOPARK": (896, 1136, 128, 192),
        "METER": (1792, 1184, 128, 192), "ABOARD": (1920, 1184, 128, 192), "BLANKS": (1024, 1376, 768, 192), "AWARD": (1024, 1568, 256, 160), "GRILLE": (1280, 1568, 256, 256), "SPECK": (1536, 1568, 512, 384)}
SWATCH = {n: i for i, n in enumerate(["white", "warm", "black", "ice", "amber", "red", "green", "magenta", "blue", "yellow", "pink"])}
SW_Y = 1968                                             # row of flat glowing swatches, 64 px each
MREG = {"SRN0": (0, 0, N, 512), "SRN1": (0, 512, N, 512), "SRW0": (0, 1024, N, 512), "SRW1": (0, 1536, N, 512)}     # the two painted walls of the Space Room, each in two halves
REGIONS = {**{k: ("HSQ_Interior", r) for k, r in IREG.items()}, **{k: ("HSQ_Signage", r) for k, r in SREG.items()}, **{k: ("HSQ_Mural", r) for k, r in MREG.items()}}
MATS = ("HSQ_SidingTrim", "HSQ_Masonry", "HSQ_Ground", "HSQ_Mural", "HSQ_Interior", "HSQ_Signage", "HSQ_GlassClear")

# ------------------------------------------------------------------------------------------------ mesh buckets
BUCKETS, OBJ = {}, "SpaceRoom_Building"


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
    emit("HSQ_Signage", pts, [((SWATCH[sw] * 64 + 32) / N, 1 - (SW_Y + 32) / N)] * len(pts), col, faces, smooth)


def glass(pts, out, mat="HSQ_GlassClear"):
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


# ------------------------------------------------------------------------------------------------ building parts
def rot_w(w):
    """Box orientation along a wall: local x runs along it, local z points out of it."""
    return np.c_[w.u, UP, w.n]


def parapet(w, top, base, name, col, roof=None, th=.26, cap=CONCR, d=0.0):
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
    for u, o in ((u0, w.u), (u1, -w.u)): T("IWALL", [w.p(u, v0, d0), w.p(u, v0, d1), w.p(u, v1, d1), w.p(u, v1, d0)], side, o)
    for nm, v, o, c in (("IFLOOR", v0, UP, floor), ("ICEIL", v1, -UP, mul(side, .9))): T(nm, [w.p(u0, v, d0), w.p(u1, v, d0), w.p(u1, v, d1), w.p(u0, v, d1)], c, o, w.u)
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


def lightbox(w, u0, u1, v0, v1, d0, d1, region, col=BLACK, sub=(0, 0, 1, 1)):
    """Beer-sign cabinet: deep metal case with the lit face set in a narrow rim."""
    w.b("STEEL", u0, u1, v0, v1, d0, d1, col, bottom=True); S(region, w.r(u0 + .05, u1 - .05, v0 + .05, v1 - .05, d1 + .008), sub=sub)


def pic3(region, pts, ab, col=WHITE, out=None):
    """Polygon with explicit picture coordinates (a across, b up, 0..1)."""
    mat, (x, y, w, h) = REGIONS[region]; m = 2.0; pts = [V(*p) for p in pts]; ab = list(ab)
    if out is not None and normal(pts) @ np.array(out, float) < 0: pts.reverse(); ab.reverse()
    emit(mat, pts, [((x + m + (w - 2 * m) * a) / N, 1 - (y + h - m - (h - 2 * m) * b) / N) for a, b in ab], col)


def ring_walls(P):
    return [Wall(a, b) for a, b in zip(P, P[1:] + P[:1])]


def deck(name, P, y, col=WHITE, axis=(1, 0, 0), kind=None):
    """Flat convex roof or floor over plan points."""
    T(name, [(x, y, z) for x, z in P], col, UP, axis)
    if kind:
        P = np.array(P); lo, hi = P.min(0), P.max(0); mark(kind, ((lo[0] + hi[0]) / 2, y - .15, (lo[1] + hi[1]) / 2), None, (hi[0] - lo[0], .30, hi[1] - lo[1]))


def capped(w, top, roof, name, col, base=None, cap=BLACK, th=.26):
    """Straight parapet from base to top: face, back and coping."""
    parapet(w, [(0, top), (w.L, top)], roof if base is None else base, name, col, roof, th, cap)


def hbar(w, name, u0, u1, v0, v1, d0, d1, col, ends=False):
    w.b(name, u0, u1, v0, v1, d0, d1, col, ends=ends, bottom=True)


def pane(w, h, region, sub, sash, trim, wd=.10, t=.05, rail=.5, sill=True, flat=False, d=0.0):
    """Window on the wall face: picture, meeting rail, proud casing and sill. flat: the surround is one board behind the picture, for the plainer neighbours."""
    u0, u1, v0, v1 = h; e = .024 if flat else 0.0; S(region, w.r(u0, u1, v0, v1, d + .012 + e), sub=sub)
    if flat: w.q("PAINT", u0 - wd, u1 + wd, v0 - wd, v1 + wd, d + .018, trim)
    else: casing(w, h, d, t, trim, wd)
    if rail: m = v0 + (v1 - v0) * rail; w.q("PAINT", u0, u1, m - .03, m + .03, d + .026 + e, sash)
    if sill: w.b("PAINT", u0 - wd - .04, u1 + wd + .04, v0 - wd - .05, v0 - wd + .01, d, d + t + .05, trim, ends=not flat, bottom=not flat)


def gooseneck(w, u, v, out=.55, col=BLACK):
    """Barn lamp on a bent arm."""
    P = [w.p(u, v, .02), w.p(u, v + .22, out * .45), w.p(u, v + .12, out), w.p(u, v - .05, out)]
    for a, b in zip(P, P[1:]): tube("PAINT", a, b, .016, .016, 3, col)
    tube("PAINT", P[-1] - UP * .16, P[-1], .17, .05, 7, col); E("warm", [P[-1] - UP * .155 + V(.12 * math.cos(t), 0, .12 * math.sin(t)) for t in np.arange(6) * math.pi / 3], -UP)


def rooftop(x, y, z, sx, sy, sz, col=GALV, fan=True):
    """Packaged roof unit on a curb, louvred on two sides."""
    box("STEEL", (x, y + sy / 2 + .12, z), (sx, sy, sz), col); box("STEEL", (x, y + .06, z), (sx * .9, .12, sz * .9), STEEL, skip="bt"); a = .03
    S("VENT", [(x - sx / 2 + a, y + .2, z + sz / 2 + .006), (x + sx / 2 - a, y + .2, z + sz / 2 + .006), (x + sx / 2 - a, y + sy, z + sz / 2 + .006), (x - sx / 2 + a, y + sy, z + sz / 2 + .006)])
    if fan: tube("STEEL", (x, y + sy + .12, z), (x, y + sy + .20, z), min(sx, sz) * .34, min(sx, sz) * .34, 8, STEEL, True)


def flue(x, y, z, h, r, col=GALV):
    tube("METAL", (x, y, z), (x, y + h, z), r, r, 5, col); tube("METAL", (x, y + h, z), (x, y + h + .10, z), r * 1.7, r * .5, 5, col, True)


def chairs(c, yaw, col=STEEL):
    R = rot_y(yaw); q = lambda a, h, b: c + R @ V(a, h, b); box("PAINT", q(0, .45, 0), (.42, .035, .42), col, R=R); box("PAINT", q(0, .76, .20), (.42, .26, .03), col, R=R)
    for a in (-.18, .18):
        for b in (-.18, .18): tube("METAL", q(a, 0, b), q(a, .45, b), .012, .012, 3, col)


def cabinet(c, yaw, k, h=1.72):
    """Upright arcade machine, 62 cm wide, facing local +z: kick plate, control deck, lit screen, hood and marquee. k picks the game."""
    R = rot_y(yaw); w = .31; q = lambda a, y, b: c + R @ V(a, y * h / 1.72, b)
    F_ = [(.30, 0), (.30, .86), (.40, .92), (.36, 1.00), (.14, 1.05), (.04, 1.42), (.24, 1.46), (.24, 1.70), (-.34, 1.72), (-.40, 0)]         # side profile (depth, height), front first
    for s in (-1, 1): T("CABS", [q(s * w, y, b) for b, y in F_[:4] + [F_[4]] + F_[9:]], srgb(*CABC[k % len(CABC)]), R @ V(s, 0, 0)); T("CABS", [q(s * w, y, b) for b, y in (F_[4], F_[5], F_[6], F_[7], F_[8], F_[9])], srgb(*CABC[k % len(CABC)]), R @ V(s, 0, 0))
    f = lambda i, j, v0, v1: pic3("CABS8", [q(-w, F_[i][1], F_[i][0]), q(w, F_[i][1], F_[i][0]), q(w, F_[j][1], F_[j][0]), q(-w, F_[j][1], F_[j][0])], [((k % 8 + a) / 8, b) for a, b in ((.02, v0), (.98, v0), (.98, v1), (.02, v1))], WHITE, R @ V(0, .3, 1))
    f(0, 1, 0, .36); f(1, 2, .36, .40); f(2, 3, .36, .40); f(3, 4, .40, .50); f(4, 5, .50, .80); f(6, 7, .82, 1.0)
    T("CABS", [q(a, F_[i][1], F_[i][0]) for a, i in ((-w, 5), (w, 5), (w, 6), (-w, 6))], BLACK, -UP); T("CABS", [q(a, F_[i][1], F_[i][0]) for a, i in ((-w, 7), (w, 7), (w, 8), (-w, 8))], BLACK, UP)


CABC = [(40, 36, 120), (150, 26, 34), (26, 26, 30), (30, 90, 60), (200, 120, 30), (70, 30, 110), (28, 70, 140), (36, 36, 40)]


def pinball(c, yaw, k):
    """Pinball table: sloping playfield, backbox, four legs."""
    R = rot_y(yaw); q = lambda a, y, b: c + R @ V(a, y, b); w = .28; col = srgb(*CABC[k % len(CABC)])
    for s in (-1, 1): T("CABS", [q(s * w, .58, .66), q(s * w, .84, .66), q(s * w, 1.0, -.66), q(s * w, .58, -.66)], col, R @ V(s, 0, 0))
    T("CABS", [q(-w, .58, .66), q(w, .58, .66), q(w, .84, .66), q(-w, .84, .66)], col, R @ V(0, 0, 1)); T("CABS", [q(-w, .58, -.66), q(w, .58, -.66), q(w, .58, .66), q(-w, .58, .66)], BLACK, -UP)
    pic3("CABS8", [q(-w, .845, .66), q(w, .845, .66), q(w, 1.005, -.66), q(-w, 1.005, -.66)], [((k % 8 + a) / 8, b) for a, b in ((.06, .51), (.94, .51), (.94, .79), (.06, .79))], WHITE, UP)
    box("CABS", q(0, 1.36, -.62), (.66, .66, .20), col, R=R); pic3("CABS8", [q(-.31, 1.06, -.515), q(.31, 1.06, -.515), q(.31, 1.67, -.515), q(-.31, 1.67, -.515)], [(((k + 3) % 8 + a) / 8, b) for a, b in ((.02, .5), (.98, .5), (.98, 1), (.02, 1))], WHITE, R @ V(0, 0, 1))
    for a in (-.24, .24):
        for b in (-.6, .6): tube("METAL", q(a, 0, b), q(a, .6, b), .018, .025, 3, CHROME)


def bartop(x, z, y, h=1.05, r=.30, col=VINYL):
    tube("PAINT", (x, y + h - .04, z), (x, y + h, z), r, r, 9, col, True); tube("METAL", (x, y, z), (x, y + h - .04, z), .035, .035, 4, STEEL); tube("METAL", (x, y, z), (x, y + .03, z), .22, .0, 7, STEEL)


# ------------------------------------------------------------------------------------------------ Space Room Lounge, 4800
_s = SURVEY["space"]; SN, SW_, SS, SE_ = ring_walls(_s)                # u on SN runs from the patio end (NE) to the 48th Avenue corner
S_MID = SN.L / 2
s_top = lambda u: S_EAVE + (S_APEX - S_EAVE) * (1 - abs(u - S_MID) / S_MID)
S_POSTS_N = [.20, 3.05, 6.30, 8.60, 10.80, 13.20, 15.50]               # pilasters, from the 2022 corner photograph
S_WIN_N = [(1.40, 2.80), (3.86, 6.06), (7.10, 8.34), (9.22, 10.52), (11.24, 12.98), (13.50, 15.28)]
S_POSTS_W = [2.60, 5.10, 7.60, 10.60, 13.80]
S_WIN_W = [(2.80, 3.66), (3.84, 4.96), (5.30, 6.26), (6.44, 7.40), (15.95, 17.25)]
S_SILL, S_HEAD, S_LOW = FS + 1.05, FS + 2.08, FS - .35
S_REC, S_DOORW = (15.66, 17.25), (14.15, 15.05)                        # the corner entry, 1.1 m deep; the side door on 48th
S_SPAN = (S_LOW, FS + 5.20), (S_LOW, FS + 3.70)


def mural(w, regs, top, holes, vspan, d=0.0, breaks=()):
    """Painted wall with real openings; the picture runs on across both halves."""
    half = w.L / 2; us = sorted({0.0, w.L, half, *breaks} | {u for h in holes for u in h[:2]})
    for a, b in zip(us, us[1:]):
        if b - a < 1e-6: continue
        m = (a + b) / 2; k = int(m > half); span = (k * half, (k + 1) * half, *vspan); v = S_LOW
        for h in sorted((h for h in holes if h[0] < m < h[1]), key=lambda h: h[2]):
            if h[2] > v + 1e-6: picture(regs[k], w, [(a, v), (b, v), (b, h[2]), (a, h[2])], d, span)
            v = h[3]
        picture(regs[k], w, [(a, v), (b, v), (b, top(b)), (a, top(a))], d, span)


def post(w, u, top, regs, vspan, wd=.15, dp=.12):
    """Square pilaster carrying the mural across its face."""
    half = w.L / 2; k = int(u > half); span = (k * half, (k + 1) * half, *vspan); a, b = u - wd / 2, u + wd / 2
    picture(regs[k], w, [(a, S_LOW), (b, S_LOW), (b, top(b) - .004), (a, top(a) - .004)], dp, span)
    for x, o in ((a, -w.u), (b, w.u)): T("PAINT", [w.p(x, S_LOW, 0), w.p(x, S_LOW, dp), w.p(x, top(x) - .004, dp), w.p(x, top(x) - .004, 0)], SRPOST, o)


def barwindow(w, u0, u1, v0=S_SILL, v1=S_HEAD, col=SRBLACK):
    h = (u0, u1, v0, v1); jamb(w, h, 0, -.14, "PAINT", col); sashbars(w, h, -.13, col, t=.05); w.b("PAINT", u0 - .05, u1 + .05, v0 - .06, v0, 0, .05, SRPOST, bottom=True)


def build_space_room():
    global OBJ
    OBJ = "SpaceRoom_Building"; wl = [(a, b, S_SILL, S_HEAD) for a, b in S_WIN_N]; rec = (*S_REC, S_LOW, FS + 2.42); flat = lambda u: S_EAVE
    mural(SN, ("SRN0", "SRN1"), s_top, [*wl, rec], S_SPAN[0]); [post(SN, u, s_top, ("SRN0", "SRN1"), S_SPAN[0]) for u in S_POSTS_N]; [barwindow(SN, a, b) for a, b in S_WIN_N]
    mural(SW_, ("SRW0", "SRW1"), flat, [*((a, b, S_SILL, S_HEAD) for a, b in S_WIN_W), (*S_DOORW, S_LOW, FS + 2.10)], S_SPAN[1]); [post(SW_, u, flat, ("SRW0", "SRW1"), S_SPAN[1]) for u in S_POSTS_W]; [barwindow(SW_, a, b) for a, b in S_WIN_W]
    for w, u in ((SN, SN.L - .09), (SW_, .09), (SW_, SW_.L - .10)): post(w, u, s_top if w is SN else flat, ("SRN0", "SRN1") if w is SN else ("SRW0", "SRW1"), S_SPAN[0] if w is SN else S_SPAN[1], .19, .10)
    # corner entry: painted cheeks, soffit, tiled floor, white aluminium door with the number over it
    a, b = S_REC; dp = 1.10; v1 = rec[3]; span = (S_MID, SN.L, *S_SPAN[0]); picture("SRN1", SN, [(a, FS), (a + .62, FS), (a + .62, v1), (a, v1)], -dp, span); SN.q("PAINT", a + .62, b, FS + 2.12, v1, -dp, SRBLACK)
    for u, o in ((a, SN.u), (b, -SN.u)): T("GROOVE", [SN.p(u, FS - .35, 0), SN.p(u, FS - .35, -dp), SN.p(u, v1, -dp), SN.p(u, v1, 0)], SRPOST, o)
    T("GROOVE", [SN.p(a, v1, 0), SN.p(b, v1, 0), SN.p(b, v1, -dp), SN.p(a, v1, -dp)], SRBLACK, -UP); T("CONC", [SN.p(a, FS, .02), SN.p(b, FS, .02), SN.p(b, FS, -dp), SN.p(a, FS, -dp)], QMAROON, UP); SN.q("PLINTH", a, b, S_LOW, FS, .02)
    h = (a + .68, b - .04, FS + .02, FS + 2.12); sashbars(SN, h, -dp + .02, ALU, vs=(FS + 1.0,), t=.07); S("AWARD", SN.r(h[0] + .2, h[1] - .2, FS + 1.45, FS + 1.75, -dp + .05)); S("N4800", SN.r(h[0] + .08, h[1] - .02, FS + 2.16, FS + 2.38, -dp + .012)); SN.b("METAL", h[0] + .10, h[0] + .13, FS + .8, FS + 1.3, -dp + .08, -dp + .12, CHROME)
    roombox(SN, h[0] - .1, h[1] + .1, FS, FS + 2.3, -dp - .01, -dp - 2.2, "SAPRED", (.3, 0, .6, .8), PURPLE)
    # side door, sign cabinet and neon on 48th
    h = (*S_DOORW, FS + .02, FS + 2.08); jamb(SW_, h, 0, -.12, "PAINT", SRBLACK); SW_.q("PAINT", *h, -.11, SRPOST); SW_.b("PLINTH", *S_DOORW, S_LOW, FS + .02, -.12, .03, CONCR, ends=False); SW_.b("METAL", h[1] - .16, h[1] - .12, FS + .9, FS + 1.2, -.10, -.05, CHROME); lightbox(SW_, 15.35, 17.55, FS + 2.42, FS + 2.98, .06, .28, "SRLOW", BLACK, (0, .05, 1, .98))
    S("OPEN", SN.r(7.34, 8.10, FS + 1.66, FS + 2.0, -.055)); S("OPEN", SW_.r(2.90, 3.56, FS + 1.66, FS + 1.99, -.055)); S("AWARD", SW_.r(2.98, 3.44, FS + 1.28, FS + 1.58, -.055)); S("AWARD", SN.r(9.62, 9.94, FS + 1.2, FS + 1.62, -.055)); lightbox(SN, 1.45, 2.05, FS + 2.55, FS + 3.30, .02, .12, "LOTTO", OFFWHITE)
    # rooms behind the two rows of windows
    roombox(SN, .5, 15.5, FS + .02, FS + 2.95, -.16, -5.0, "LOUNGE", side=srgb(70, 40, 110), floor=srgb(90, 60, 110), lamps=0); roombox(SW_, 2.7, 7.6, FS + .02, FS + 2.9, -.16, -1.9, "SRBAR", side=srgb(60, 50, 110), floor=srgb(90, 60, 110), lamps=2); roombox(SW_, 15.85, 17.35, S_SILL - .1, S_HEAD + .1, -.15, -1.3, "SRBAR", (.28, .28, .72, .78), srgb(60, 50, 110), srgb(90, 60, 110), 0)
    for u in (2.1, 4.9, 7.7, 11.6, 14.3): booth(SN, u, -1.15)
    for u, d in ((3.4, -2.6), (9.9, -2.9), (12.9, -2.7)):
        for k in range(7): t = math.pi * k / 7; c, s = .95 * math.cos(t), .95 * math.sin(t); E("amber", [SN.p(u - c, FS + 2.90, d - s), SN.p(u - c + .03 * s, FS + 2.90, d - s - .03 * c), SN.p(u + c, FS + 2.90, d + s), SN.p(u + c - .03 * s, FS + 2.90, d + s + .03 * c)], -UP)       # starburst light strings on the ceiling
    # the plain back and patio sides
    SE_.q("GROOVE", 0, SE_.L, FS - .3, S_EAVE, 0, SRBLACK); SS.skin("GROOVE", 0, SS.L, FS - .3, S_EAVE, (), 0, SRBLACK); poly("GROOVE", SS, [(0, S_EAVE), (SS.L, S_EAVE), (SS.L / 2, S_APEX)], 0, SRBLACK)
    for w, us in ((SE_, (3.0, 11.5)), (SS, (4.0, 12.6))):
        for u in us: casing(w, (u, u + .95, FS, FS + 2.08), 0, .05, SRPOST); w.q("PAINT", u, u + .95, FS, FS + 2.08, .015, STEEL); w.b("METAL", u + .78, u + .82, FS + .95, FS + 1.15, .015, .07, CHROME)
    for w in ring_walls(_s): foundation(w, lowest(w), CONCR)
    space_roof(); pylon(); patio()


def booth(w, u, d):
    """Tufted black booth pair with a wood table between them, as seen over the sill."""
    for s in (-1, 1): hb = (u + s * .62, u + s * .78); w.b("CABS", min(hb), max(hb), FS, FS + 1.18, d - .6, d + .5, VINYL); hb = (u + s * .30, u + s * .62); w.b("CABS", min(hb), max(hb), FS, FS + .46, d - .6, d + .5, VINYL)
    w.b("LACQ", u - .36, u + .36, FS + .72, FS + .77, d - .6, d + .5, OAK)


def space_roof():
    """Low gable with a prow: the eave line steps forward from .50 m at the corners to 1.10 m under the ridge."""
    global OBJ
    k = (S_APEX - S_EAVE) / S_MID; o, f0, f1, rr = .55, .50, 1.10, .40; D_ = SE_.L; y0 = S_EAVE - k * o; L = SN.L
    A = [(-o, y0, f0), (S_MID, S_APEX, f1), (L + o, y0, f0)]; B = [(-o, y0, -D_ - rr), (S_MID, S_APEX, -D_ - rr), (L + o, y0, -D_ - rr)]; p = lambda q, up=0.0: SN.p(q[0], q[1] + up, q[2])
    for i in (0, 1):
        T("PAINT", [p(A[i]), p(A[i + 1]), p(B[i + 1]), p(B[i])], SRBLACK, -UP); T("TPO", [p(A[i], S_FASC), p(A[i + 1], S_FASC), p(B[i + 1], S_FASC), p(B[i], S_FASC)], WHITE, UP)
        for P, o_ in ((A, SN.n), (B, -SN.n)): T("WOOD", [p(P[i]), p(P[i + 1]), p(P[i + 1], S_FASC), p(P[i], S_FASC)], SRFASC, o_); T("METAL", [p(P[i], S_FASC) + o_ * .03, p(P[i + 1], S_FASC) + o_ * .03, p(P[i + 1], S_FASC + .05) + o_ * .03, p(P[i], S_FASC + .05) + o_ * .03], GREYST, o_)
    for q0, q1, o_ in ((A[0], B[0], -SN.u), (A[2], B[2], SN.u)): T("WOOD", [p(q0), p(q1), p(q1, S_FASC), p(q0, S_FASC)], SRFASC, o_); T("METAL", [p(q0, S_FASC) + o_ * .03, p(q1, S_FASC) + o_ * .03, p(q1, S_FASC + .05) + o_ * .03, p(q0, S_FASC + .05) + o_ * .03], GREYST, o_)
    a, b = V(*A[1]), V(*A[2]); q = lambda t, v: p(a + (b - a) * t, v) + SN.n * .015; S("COMET", [q(.02, .05), q(.26, .05), q(.26, .37), q(.02, .37)])                        # the painted comet on the fascia
    yr = lambda u: s_top(min(max(u, 0), L)) + S_FASC; at = lambda u, d: SN.xz(u, -d)
    for u, d, s in ((12.6, 7.6, (.9, 1.25, .5)), (5.2, 12.2, (1.1, .8, 1.0)), (14.9, 14.4, (.9, .7, .9)), (12.9, 17.2, (1.0, .8, .9)), (11.3, 17.2, (1.0, .8, .9))): x, z = at(u, d); rooftop(x, yr(u) - .05, z, *s, srgb(206, 200, 184), False)
    x, z = at(13.2, 12.0); tube("METAL", (x, yr(13.2), z), (x, yr(13.2) + .45, z), .34, .34, 10, OFFWHITE); tube("METAL", (x, yr(13.2) + .45, z), (x, yr(13.2) + .85, z), .46, .40, 10, OFFWHITE, True)      # kitchen exhaust fan
    x, z = at(12.0, 15.2); flue(x, yr(12.0), z, 1.9, .14); [flue(*(lambda q, u=u: (q[0], yr(u), q[1]))(at(u, d)), .4, .05) for u, d in ((3.6, 5.0), (9.9, 3.2), (15.8, 9.2))]


PY_X, PY_Z = 746.85, -144.55                            # pylon foot, just outside the north-east corner


def pylon():
    """The creased black pylon: pole, lower name board, gabled main board with the saucer badge, and the green saucer on its stem."""
    global OBJ
    keep, OBJ = OBJ, "SpaceRoom_Sign"; g = walk(PY_X, PY_Z); c = lambda s, y, e: V(PY_X + e, g + y, PY_Z + s)
    box("PAINT", c(0, 4.05, 0), (.42, 8.5, .86), PYLON)
    for hw, t0, t1, ye0, ye1, yc0, yc1, reg in ((1.68, .26, .40, 6.84, 7.50, 6.70, 7.66, "SRLOW"), (1.76, .28, .44, 8.52, 9.86, 8.34, 10.16, "SRCAB")):
        for e in (-1, 1):
            for s in (-1, 1):                           # two leaves a face, creased on the centre line; text reads left to right from either side
                P = [c(s * hw, ye0, e * t0), c(0, yc0, e * t1), c(0, yc1, e * t1), c(s * hw, ye1, e * t0)]; fa = lambda z: .5 - e * z / (2 * hw); pic3(reg, P, [(fa(s * hw), (ye0 - yc0) / (yc1 - yc0)), (.5, 0), (.5, 1), (fa(s * hw), (ye1 - yc0) / (yc1 - yc0))], WHITE, V(e, 0, 0))
        for s in (-1, 1): T("PAINT", [c(s * hw, ye0, -t0), c(s * hw, ye0, t0), c(s * hw, ye1, t0), c(s * hw, ye1, -t0)], PYLON, V(0, 0, s)); T("PAINT", [c(s * hw, ye0, -t0), c(s * hw, ye0, t0), c(0, yc0, t1), c(0, yc0, -t1)], GREYST, -UP); T("PAINT", [c(s * hw, ye1, -t0), c(s * hw, ye1, t0), c(0, yc1, t1), c(0, yc1, -t1)], PYLON, UP)
    for s in (-1, 1):                                   # little roof over the main board, and the shoulders under it
        A, B = [(s * 1.98, 9.86, .46), (0, 10.24, .66)], [(s * 1.98, 10.04, .46), (0, 10.46, .66)]
        for P, o in ((A, -UP), (B, UP)): T("PAINT", [c(P[0][0], P[0][1], -P[0][2]), c(P[0][0], P[0][1], P[0][2]), c(0, P[1][1], P[1][2]), c(0, P[1][1], -P[1][2])], PYLON, o)
        for e in (-1, 1): T("PAINT", [c(A[0][0], A[0][1], e * A[0][2]), c(0, A[1][1], e * A[1][2]), c(0, B[1][1], e * B[1][2]), c(B[0][0], B[0][1], e * B[0][2])], PYLON, V(e, 0, 0))
        T("PAINT", [c(s * 1.98, 9.86, -.46), c(s * 1.98, 9.86, .46), c(s * 1.98, 10.04, .46), c(s * 1.98, 10.04, -.46)], PYLON, V(0, 0, s)); box("PAINT", c(s * .68, 8.34, 0), (.46, .24, .56), PYLON, skip="t")
    top = c(0, 12.0, 0); tube("METAL", c(0, 10.4, 0), top, .045, .035, 6, GREYST); R = rot_y(.5) @ np.array([[1, 0, 0], [0, math.cos(.20), -math.sin(.20)], [0, math.sin(.20), math.cos(.20)]]); n = 18; ring = lambda r, h: [top + R @ V(r * math.cos(2 * math.pi * i / n), h, r * math.sin(2 * math.pi * i / n)) for i in range(n)]
    lo, a, b, hi = ring(.10, -.16), ring(.52, .03), ring(.74, .05), ring(.44, .15)
    for P, Q, k in ((a, lo, "green"), (b, a, "white")): E(k, P + Q, faces=[(i, n + i, n + (i + 1) % n, (i + 1) % n)[::-1] for i in range(n)], smooth=True)
    E("white", b + hi, faces=[(i, n + i, n + (i + 1) % n, (i + 1) % n) for i in range(n)], smooth=True); E("green", hi + [top + R @ V(0, .30, 0)], faces=[(i, n, (i + 1) % n) for i in range(n)], smooth=True)
    mark("POLE", (PY_X, g, PY_Z), None, (.86, 8.3, .86)); OBJ = keep


def patio():
    """East patio from the ortho: two orange shades against the wall, two white tents, bamboo on a mesh fence along the walk."""
    x0, x1 = SN.xz(0)[0] + .25, 759.2; z0, z1 = -142.9, -126.6; g = lambda x, z: dem(x, z) + .03; T("CONC", [(x0, g(x0, z1), z1), (x1, g(x1, z1), z1), (x1, g(x1, z0), z0), (x0, g(x0, z0), z0)], WHITE, UP)
    zs = (-141.2, -133.7, -133.4, -126.6)
    for a, b in ((zs[0], zs[1] - .7), (zs[2], zs[3])):
        P = [(x0 - .1, FS + 3.05, b), (x0 + 3.2, FS + 2.55, b), (x0 + 3.2, FS + 2.55, a), (x0 - .1, FS + 3.05, a)]; T("PAINT", P, ORANGE, UP); T("PAINT", [V(*p) - UP * .015 for p in P], mul(ORANGE, .6), -UP)
        for z in (a + .1, b - .1): y = g(x0 + 3.1, z); tube("METAL", (x0 + 3.1, y, z), (x0 + 3.1, FS + 2.57, z), .035, .035, 5, BLACK); mark("POLE", (x0 + 3.1, y + 1.3, z), None, (.12, 2.6, .12))
    tx0, tx1 = 750.0, 759.0
    for a, b in ((-142.3, -134.6), (-134.5, -126.8)):
        ye, yr = FS + 2.35, FS + 3.35
        for zz, zr in ((a, (a + b) / 2), (b, (a + b) / 2)): P = [(tx0, ye, zz), (tx1, ye, zz), (tx1, yr, zr), (tx0, yr, zr)]; T("PAINT", P, OFFWHITE, UP); T("PAINT", [V(*p) - UP * .015 for p in P], mul(OFFWHITE, .6), -UP); T("PAINT", [(tx0, ye - .28, zz), (tx1, ye - .28, zz), (tx1, ye, zz), (tx0, ye, zz)], OFFWHITE, (0, 0, -1 if zz == a else 1))
        for xx in (tx0, tx1): T("PAINT", [(xx, ye, a), (xx, ye, b), (xx, yr, (a + b) / 2)], OFFWHITE, (-1 if xx == tx0 else 1, 0, 0))
        for xx in (tx0 + .05, tx1 - .05):
            for zz in (a + .05, b - .05): y = g(xx, zz); tube("METAL", (xx, y, zz), (xx, ye, zz), .04, .04, 4, GALV); mark("POLE", (xx, y + 1.2, zz), None, (.12, 2.4, .12))
        for k in range(6): t = (k + .5) / 6; E("warm", [V(tx0 + (tx1 - tx0) * t, ye - .05, (a + b) / 2) + V(.06 * math.cos(q), 0, .06 * math.sin(q)) for q in np.arange(5) * 1.2566], -UP)
    w = Wall((x1 + .2, z0 - .25), (x0 + .1, z0 - .25)); n = 6
    for i in range(n): a, b = w.L * i / n, w.L * (i + 1) / n; ya = dem(*w.xz(a)) + .1; w.q("BAMBOO", a, b, ya, ya + 1.95, 0); w.q("BAMBOO", a, b, ya, ya + 1.95, -.01, mul(WHITE, .7), back=True); tube("METAL", w.p(b, ya - .1, .03), w.p(b, ya + 1.9, .03), .03, .03, 4, BLACK)
    solid(w, 0, w.L, dem(*w.xz(w.L / 2)), dem(*w.xz(w.L / 2)) + 1.95, -.06, .06, "PROP")
    for x, z in ((752.2, -138.6), (756.6, -138.6), (752.2, -130.6), (756.6, -130.6)): table(x, z, g(x, z))


def table(x, z, y, yaw=0.0, col=TIMBER):
    """Picnic table."""
    R = rot_y(yaw); c = V(x, y, z); q = lambda a, h, s: c + R @ V(a, h, s); box("WOOD", q(0, .74, 0), (1.80, .05, .74), col, R=R, skip="")
    for s in (-1, 1): box("WOOD", q(0, .44, s * .68), (1.80, .05, .26), mul(col, .95), R=R, skip="")
    for a in (-.62, .62):
        for s in (-1, 1): tube("WOOD", q(a, 0, s * .62), q(a, .72, s * .20), .05, .05, 4, mul(col, .8))
    mark("PROP", q(0, .38, 0), R, (1.8, .76, 1.60))


# ------------------------------------------------------------------------------------------------ QuarterWorld Arcade, 4811, and Baoser
QF, Q49A, Q49B, QN, QW_ = Wall(QS, QB), Wall(QB, QC), Wall(QC, QD), Wall(QD, QE_), Wall(QE_, QS)
BF, BRE, BW = Wall(QA, QS), Wall(BR, BL), Wall(BL, QA)
Q_PIERS = [(.0, .58), (6.86, 7.46), (13.42, 14.02), (20.0, 20.6), (QF.L - .60, QF.L)]                                 # projecting brick piers
Q_ENT = (.58, 6.86); Q_DOORS = (.66, 3.90); Q_ATM = (3.90, 4.76); Q_RED = (4.82, 6.86)                                 # the entrance bay, off the square-on photograph
Q_SPLIT = -181.05                                                                                                      # parapet between the two roof levels
MQ0, MQ1, MQA, MQB, MQD0, MQD1 = .02, 7.42, 3.36, 4.08, .40, 1.96                                                      # marquee: ends, prow, projections
MV0, MV1 = FQ + 2.50, FQ + 4.90


def build_quarterworld():
    global OBJ
    OBJ = "QuarterWorld_Building"; e0, e1 = Q_ENT; head = FQ + 2.62; lo = lowest(QF); y1, y2, y3 = FQ + 2.45, FQ + 3.45, FQ + 3.87
    # Hawthorne front: grey brick over a red-brick course, maroon stucco and the relief tile of the blind bays
    QF.q("BRICK", e0, e1, head, FQ + 4.55, 0, QGREY)
    for (_, a), (b, _) in zip(Q_PIERS[1:], Q_PIERS[2:]): QF.q("DIAM", a, b, lo, y1, 0, QTILE); QF.q("STUC", a, b, y1, y2, .02, QMAROON); QF.q("BRICK", a, b, y2, y3, .01, QBRICK); QF.q("BRICK", a, b, y3, FQ + 4.55, 0, QGREY); QF.b("PLINTH", a, b, lo, FQ + .18, 0, .05, GREYST, ends=False)
    for (_, a), (b, _) in zip(Q_PIERS, Q_PIERS[1:]): QF.q("SOLD", a, b, FQ + 4.55, FQ + 4.85, .02, QGREY); QF.q("BRICK", a, b, FQ + 4.85, Q_TOP, 0, QGREY)
    for a, b in Q_PIERS:
        QF.b("BRICK", a, b, lo, Q_TOP + .14, 0, .14, QDARK, top=False); QF.b("PLINTH", a - .05, b + .05, Q_TOP + .14, Q_TOP + .26, -.30, .20, QDARK, bottom=True)
        if b > 7: P = [QF.p((a + b) / 2, Q_TOP + .3, .1), QF.p((a + b) / 2 + .1, Q_TOP + .62, .25), QF.p((a + b) / 2 + .1, Q_TOP + .5, .6)]; [tube("METAL", p, q, .015, .015, 3, BLACK) for p, q in zip(P, P[1:])]; tube("PAINT", P[-1] - UP * .12, P[-1], .11, .04, 7, OFFWHITE, sw="white")
    for (_, a), (b, _) in zip(Q_PIERS, Q_PIERS[1:]): parapet(QF, [(a, Q_TOP), (b, Q_TOP)], Q_TOP - .02, "BRICK", QGREY, Q_ROOF, .26, BLACK)
    # 49th Avenue, rear and party walls
    for w, top, roof in ((Q49A, Q_TOP, Q_ROOF), (Q49B, Q_TOP2, Q_ROOF2), (QN, Q_TOP2, Q_ROOF2)):
        y = lowest(w); w.q("BRICK", 0, w.L, y, FQ + 1.20, .01, QDARK); w.q("BRICK", 0, w.L, FQ + 1.20, top - .6, 0, QGREY); w.q("SOLD", 0, w.L, top - .9, top - .6, .02, QGREY); capped(w, top, roof, "BRICK", QGREY, top - .6)
    for w, us in ((Q49A, (.0, 5.2, 10.4, 15.62)), (Q49B, (4.6, 9.2, 13.75))):
        for u in us: w.b("BRICK", u, u + .58, lowest(w), (Q_TOP if w is Q49A else Q_TOP2) + .10, 0, .12, QDARK)
    steel_door(Q49A, 12.1, 1.9, FQ); steel_door(Q49B, 7.0, 1.0, FQ); steel_door(QN, 9.0, 1.0, dem(*QN.xz(9.5)) + .15)
    for u in (2.6, 7.8): bench(Q49A, u)
    m = Wall((QS[0], Q_SPLIT), (QB[0], Q_SPLIT)); m.q("BRICK", 0, m.L, Q_ROOF2, Q_TOP, -.26, QDARK, back=True); m.q("BRICK", 0, m.L, Q_ROOF, Q_TOP, 0, mul(QGREY, .8), back=False); m.b("STEEL", 0, m.L, Q_TOP, Q_TOP + .08, -.30, .04, BLACK, ends=False)
    QW_.q("STUC", 0, QW_.L - 16.1, lowest(QW_), Q_TOP2, 0, QDARK); QW_.q("STUC", QW_.L - 16.1, QW_.L, lowest(QW_), Q_TOP, 0, QDARK); parapet(QW_, [(0, Q_TOP2), (QW_.L - 16.1, Q_TOP2), (QW_.L - 16.1, Q_TOP), (QW_.L, Q_TOP)], Q_TOP2 - .05, "STUC", QDARK, Q_ROOF2, .26, BLACK)
    for w in (QF, Q49A, Q49B, QN, QW_): foundation(w, lowest(w), GREYST)
    entrance(); qw_roof(); marquee(); qw_lobby()


def steel_door(w, u, wd, y, col=GREYST):
    """Flush exit door or pair in a steel frame."""
    casing(w, (u, u + wd, y, y + 2.13), 0, .05, mul(col, .7), .07); w.q("PAINT", u, u + wd, y, y + 2.13, .02, col); w.b("METAL", u + wd - .22, u + wd - .12, y + .95, y + 1.05, .02, .07, CHROME); w.b("PLINTH", u - .1, u + wd + .1, y - .35, y, 0, .30, CONCR)
    if wd > 1.2: w.q("PAINT", u + wd / 2 - .012, u + wd / 2 + .012, y, y + 2.13, .024, BLACK)
    w.b("STEEL", u + wd / 2 - .14, u + wd / 2 + .14, y + 2.45, y + 2.62, 0, .12, BLACK); E("warm", w.r(u + wd / 2 - .11, u + wd / 2 + .11, y + 2.44, y + 2.445, .1)[:2] + [w.p(u + wd / 2 + .11, y + 2.449, .01), w.p(u + wd / 2 - .11, y + 2.449, .01)], -UP)


def bench(w, u):
    """Timber bench on steel legs against the 49th Avenue wall, orange in the ortho."""
    y = walk(*w.xz(u + .9, .6)); w.b("WOOD", u, u + 1.8, y + .42, y + .48, .38, .82, TIMBER, bottom=True); w.b("WOOD", u, u + 1.8, y + .62, y + .90, .34, .38, TIMBER, bottom=True)
    for a in (.15, 1.6): w.b("STEEL", u + a, u + a + .06, y, y + .42, .40, .80, STEEL, top=False)
    solid(w, u, u + 1.8, y, y + .9, .34, .82, "PROP")


def entrance():
    """Recessed aluminium doors, cash machine, oxblood wall with the poster case, black brick cheeks."""
    w, dp, head = QF, -.80, FQ + 2.62; a, b = Q_DOORS; c, d = Q_ATM; r0, r1 = Q_RED
    T("CONC", [w.p(Q_ENT[0], FQ, .02), w.p(Q_ENT[1], FQ, .02), w.p(Q_ENT[1], FQ, dp), w.p(Q_ENT[0], FQ, dp)], WHITE, UP); w.q("PLINTH", *Q_ENT, lowest(w), FQ, .02); T("PANEL", [w.p(Q_ENT[0], head, .0), w.p(Q_ENT[1], head, .0), w.p(Q_ENT[1], head, dp), w.p(Q_ENT[0], head, dp)], BLACK, -UP)
    T("BRICK", [w.p(Q_ENT[0], FQ, 0), w.p(Q_ENT[0], FQ, dp), w.p(Q_ENT[0], head, dp), w.p(Q_ENT[0], head, 0)], QDARK, w.u); S("N4811", [w.p(Q_ENT[0] + .01, FQ + 2.10, -.20), w.p(Q_ENT[0] + .01, FQ + 2.10, -.62), w.p(Q_ENT[0] + .01, FQ + 2.26, -.62), w.p(Q_ENT[0] + .01, FQ + 2.26, -.20)])
    w.q("PAINT", a - .09, a, FQ, head, dp, ALU); T("STUC", [w.p(r0, FQ, dp), w.p(r0, FQ, -.14), w.p(r0, head, -.14), w.p(r0, head, dp)], QPANEL, -w.u); w.q("STUC", r0, r1, FQ, head, -.14, QPANEL)
    lightbox(w, r0 + .22, r1 - .16, FQ + .98, FQ + 1.98, -.14, -.05, "CASE", BLACK)
    n = 4; wd = (b - a) / n                             # two pairs of doors under a transom
    for i in range(n): u = a + wd * i; h = (u + .02, u + wd - .02, FQ + .01, FQ + 2.13); sashbars(w, h, dp + .01, ALU, vs=(FQ + 1.02,), t=.075); S("QDOOR", w.r(u + .10, u + wd - .10, FQ + 1.10, FQ + 1.95, dp + .030), sub=(i / 4, 0, (i + 1) / 4, 1)) if i in (1, 3) else None; w.b("METAL", u + (.10 if i % 2 else wd - .14), u + (.14 if i % 2 else wd - .10), FQ + .85, FQ + 1.25, dp + .06, dp + .11, CHROME)
    for i in (0, 2): sashbars(w, (a + wd * i + .02, a + wd * (i + 2) - .02, FQ + 2.17, head), dp + .01, ALU, t=.05)
    w.q("PAINT", a, b, FQ + 2.13, FQ + 2.17, dp + .03, ALU); w.q("PAINT", c, d, FQ, FQ + .88, dp + .02, GREYST); S("ATM", w.r(c + .10, d - .10, FQ + .90, FQ + 1.72, dp + .10)); hbar(w, "PAINT", c + .06, d - .06, FQ + .86, FQ + .90, dp, dp + .14, ALU); [T("PAINT", [w.p(u, FQ + .9, dp), w.p(u, FQ + .9, dp + .10), w.p(u, FQ + 1.72, dp + .10), w.p(u, FQ + 1.72, dp)], ALU, o) for u, o in ((c + .10, -w.u), (d - .10, w.u))]
    sashbars(w, (c, d, FQ + 1.74, head), dp + .01, ALU, t=.05); S("OPEN", w.r(c + .12, d - .12, FQ + 2.10, FQ + 2.46, dp + .035)); w.q("PAINT", d, r0, FQ, head, dp + .01, ALU)


def qw_lobby():
    """The long violet lobby of the 2024 photographs: machines down one side, stools on the other, the bright hall beyond."""
    global OBJ
    OBJ = "HawBlock_Interiors"; w = QF; u0, u1, d0, d1, h = .60, 4.86, -.82, -8.4, FQ + 3.35; side = PURPLE
    S("QWHALL", w.r(u0, u1, FQ, h, d1)); T("IFLOOR", [w.p(u0, FQ + .005, d0), w.p(u1, FQ + .005, d0), w.p(u1, FQ + .005, d1), w.p(u0, FQ + .005, d1)], srgb(150, 80, 120), UP); S("SPECK", [w.p(u0, h, d0), w.p(u1, h, d0), w.p(u1, h, d1), w.p(u0, h, d1)][::-1])
    for u, o in ((u0, w.u), (u1, -w.u)):
        T("IWALL", [w.p(u, FQ, d0), w.p(u, FQ, d1), w.p(u, h, d1), w.p(u, h, d0)], side, o)
        for v, c in ((1.90, "magenta"), (2.06, "pink"), (2.22, "blue")): E(c, [w.p(u, FQ + v, d0) + o * .01, w.p(u, FQ + v, d1) + o * .01, w.p(u, FQ + v + .05, d1) + o * .01, w.p(u, FQ + v + .05, d0) + o * .01], o)
    for i in range(7): cabinet(w.p(u0 + .46, FQ, -1.9 - i * .74), math.pi / 2, i)
    for i in range(2): pinball(w.p(u1 - .80, FQ, -4.9 - i * .80), -math.pi / 2, i + 2)
    for d in (-2.3, -3.5): x, z = w.xz(u1 - .5, d); bartop(x, z, FQ); [bartop(*w.xz(u1 - .5 + a, d + b), FQ, .74, .17) for a, b in ((-.45, .05), (-.1, -.45))]
    for d in (-2.6, -4.6, -6.6):
        c = w.p((u0 + u1) / 2, h - .55, d); tube("METAL", c, c + UP * .55, .02, .02, 4, BLACK)
        for k in range(4): t = k * math.pi / 2; q = c + V(.24 * math.cos(t), .05, .24 * math.sin(t)); tube("METAL", c, q, .012, .012, 3, BLACK); tube("PAINT", q, q + UP * .12, .05, .09, 5, sw=("warm", "pink", "blue", "ice")[k])


def qw_roof():
    """Two membrane levels with the rows of solar panels, skylights, units and vents of the ortho."""
    global OBJ
    OBJ = "HawBlock_Roofs"; x0, x1 = QS[0] + .24, QB[0] - .24; z0, zs, z1 = QB[1] - .24, Q_SPLIT + .02, QD[1] + .24
    deck("ROOF", [(x0, z0), (x1, z0), (x1, zs), (x0, zs)], Q_ROOF, WHITE, kind="FLOOR"); deck("ROOF", [(x0, zs), (x1, zs), (x1, z1), (x0, z1)], Q_ROOF2, WHITE, kind="FLOOR")
    def pv(x, z, n, y): L = 1.65 * n; R = np.array([[1, 0, 0], [0, math.cos(.17), -math.sin(.17)], [0, math.sin(.17), math.cos(.17)]]); c = V(x + L / 2, y + .28, z); q = lambda a, b: c + R @ V(a, 0, b); pic3("PV", [q(-L / 2, .5), q(L / 2, .5), q(L / 2, -.5), q(-L / 2, -.5)], [(0, 0), (1, 0), (1, 1), (0, 1)], WHITE, UP); T("STEEL", [q(-L / 2, .5), q(L / 2, .5), q(L / 2, -.5), q(-L / 2, -.5)], BLACK, -UP); [box("STEEL", (x + L * t, y + .12, z), (.05, .24, .8), GALV, skip="bt") for t in (.06, .94)]
    for z in (-171.7, -169.9, -168.1): pv(742.4, z, 6, Q_ROOF); pv(754.0, z, 6, Q_ROOF)
    for z, runs in ((-193.2, ((744.9, 5), (754.6, 6))), (-191.4, ((744.9, 5), (758.6, 4))), (-189.6, ((744.9, 2), (758.6, 4))), (-184.1, ((745.2, 8),)), (-182.6, ((745.2, 8),))): [pv(x, z, n, Q_ROOF2) for x, n in runs]
    for x, z, s, y in ((751.5, -174.9, (1.6, 1.1, 1.4), Q_ROOF), (757.8, -175.1, (3.6, .5, 1.6), Q_ROOF), (745.5, -177.6, (1.3, .5, 2.6), Q_ROOF), (749.6, -186.6, (1.9, 1.3, 1.6), Q_ROOF2), (753.3, -188.5, (2.0, 1.2, 2.0), Q_ROOF2), (756.9, -186.0, (1.8, 1.2, 1.5), Q_ROOF2)): rooftop(x, y, z, *s)
    for x, z, y in ((754.9, -177.3, Q_ROOF), (760.9, -174.9, Q_ROOF), (758.1, -179.2, Q_ROOF), (764.6, -184.0, Q_ROOF2), (742.9, -189.0, Q_ROOF2)): flue(x, y, z, .7, .12)


def marquee():
    """Trapezoid theatre marquee: white fluted name panels over yellow letter boards, yellow edge tubes, and the red arrow fin with its neon."""
    global OBJ
    OBJ = "QuarterWorld_Marquee"; w = QF; P = [(MQ0, 0), (MQ0, MQD0), (MQA, MQD1), (MQB, MQD1), (MQ1, MQD0), (MQ1, 0)]; X = [w.xz(u, d) for u, d in P]; faces = [Wall(a, b) for a, b in zip(X, X[1:])]; B, M0, M1 = MV0, MV0 + 1.13, MV0 + 1.27
    T("PANEL", [(x, B, z) for x, z in X], srgb(214, 206, 196), -UP, (1, 0, 0)); T("STEEL", [(x, MV1, z) for x, z in X], MBROWN, UP)
    for i, f in enumerate(faces):
        if i in (0, 2, 4): f.q("STEEL", 0, f.L, B, MV1, 0, MBROWN); continue
        L = f.L; f.q("STEEL", 0, L, B, MV1, -.03, MBROWN)
        for a, b in ((B, B + .11), (M0, M1), (MV1 - .11, MV1)): hbar(f, "STEEL", 0, L, a, b, -.03, .06, MBROWN)
        for a, b, v0, v1 in ((0, .10, B, MV1), (L - .10, L, B, MV1), (L / 2 - .05, L / 2 + .05, B + .11, M0)): f.b("STEEL", a, b, v0, v1, -.03, .061, MBROWN, top=False)
        S("QWNAME", f.r(.10, L - .10, M1, MV1 - .11, 0))
        for k in (0, 1): S(("LB1", "LB2", "LB3", "LB4")[2 * (i == 3) + k], f.r(.10 + k * (L / 2 - .05), L / 2 - .05 + k * (L / 2 - .05), B + .11, M0, 0))
        for k in range(14):                             # standing tubes in front of the fluted panel, as in the day photographs
            u = .30 + (L - .6) * k / 13
            if k % 2 == 0: tube("PAINT", f.p(u, M1 + .05, .05), f.p(u, MV1 - .16, .05), .012, .012, 3, sw=("ice", "white", "ice", "white")[(k // 2) % 4])
    for i, s in ((1, 0), (3, 1)):
        f = faces[i]; u = .03 if s == 0 else f.L - .03
        for k in (-1, 1): tube("PAINT", f.p(u + k * .035, B + .05, .11), f.p(u + k * .035, M0 + .03, .11), .014, .014, 4, sw="yellow"); tube("PAINT", f.p(u + k * .035, M0 + .10, .11), f.p(u + k * .035, MV1 - .05, .11), .014, .014, 4, sw="yellow")
    for u, d in ((1.2, .55), (2.9, 1.1), (4.5, 1.1), (6.2, .55)): c = w.p(u, B - .012, d); tube("METAL", c, c + UP * .02, .11, .11, 8, CHROME); E("warm", [c + V(.085 * math.cos(t), -.002, .085 * math.sin(t)) for t in np.arange(8) * math.pi / 4], -UP)
    # the fin: a red blade that stands over the prow and sweeps back to the roof edge
    uc = (MQA + MQB) / 2; hw = .17; y = lambda v: FQ + v; Q = [(MQD1 - .02, 3.60), (MQD1 + .17, 3.60), (MQD1 + .50, 5.45), (MQD1 + .30, 6.14), (.95, 5.52), (1.28, 4.98), (MQD1 - .12, 4.98)]; fin = lambda d, v, s=0.0: w.p(uc + s, y(v), d)
    for s in (-1, 1):
        for idx in ((0, 1, 2, 6), (2, 3, 6), (3, 4, 5, 6)): T("PAINT", [fin(*Q[i], s * hw) for i in idx], FINRED, w.u * s)
    for i in range(len(Q)):
        a, b = Q[i], Q[(i + 1) % len(Q)]; dd, dv = b[0] - a[0], b[1] - a[1]
        if i != 6: T("PAINT", [fin(*a, -hw), fin(*a, hw), fin(*b, hw), fin(*b, -hw)], FINRED, w.n * dv - UP * dd)
    for k in range(5): s = -hw + .035 + k * (2 * hw - .07) / 4; [tube("PAINT", fin(a[0] + .035, a[1] + .02, s), fin(b[0] + .035, b[1], s), .013, .013, 4, sw="yellow") for a, b in ((Q[1], Q[2]), (Q[2], Q[3]))]
    for s in (-1, 1):
        for k in range(15):                             # slanted tubes across both cheeks, clipped to the outline
            seg = clip_line(Q, (3.0, 3.62 + k * .205), (-.62, .40))
            if seg and math.dist(*seg) > .10: a, b = seg; tube("PAINT", fin(*a, s * (hw + .028)), fin(*b, s * (hw + .028)), .012, .012, 3, sw="pink" if k % 3 else "white")
    solid(w, MQ0, MQ1, MV0, MV1, 0, MQD0 + .45); solid(w, MQA - 1.2, MQB + 1.2, MV0, MV1, MQD0, MQD1)


def clip_line(P, o, d):
    """Longest run of the line o + t d inside polygon P."""
    t = []
    for (x0, y0), (x1, y1) in zip(P, P[1:] + P[:1]):
        ex, ey = x1 - x0, y1 - y0; k = d[0] * ey - d[1] * ex
        if abs(k) > 1e-9:
            a = ((x0 - o[0]) * ey - (y0 - o[1]) * ex) / k; b = ((x0 - o[0]) * d[1] - (y0 - o[1]) * d[0]) / k
            if -1e-9 <= b <= 1: t.append(a)
    t.sort(); best = max(((a, b) for a, b in zip(t[::2], t[1::2])), key=lambda q: q[1] - q[0], default=None)
    return best and ((o[0] + d[0] * (best[0] + .03), o[1] + d[1] * (best[0] + .03)), (o[0] + d[0] * (best[1] - .03), o[1] + d[1] * (best[1] - .03)))


def baoser():
    """The low black-brick shop that shares QuarterWorld's wall: dragon sign, glazed roll-up, and the plainer half to the west."""
    global OBJ
    OBJ = "Baoser_Building"; w = BF; L = w.L; lo = lowest(w); D1, W1, D0, W0A, W0B = (9.55, 10.55, FB + .02, FB + 2.15), (11.95, 13.65, FB + .78, FB + 2.38), (3.95, 4.95, FB + .02, FB + 2.15), (.95, 3.55, FB + .62, FB + 2.38), (5.35, 7.35, FB + .62, FB + 2.38); W2 = (10.65, 11.35, FB + .62, FB + 2.38)
    w.skin("BRICK", 0, L, lo, B_TOP - .55, (D1, W1, D0, W0A, W0B, W2), 0, QDARK); w.b("SOLD", 0, L, B_TOP - .55, B_TOP - .30, 0, .06, QDARK, ends=False, bottom=True); parapet(w, [(0, B_TOP), (L, B_TOP)], B_TOP - .55, "BRICK", QDARK, B_ROOF, .26, BLACK)
    for u in (0, L - .42): w.b("BRICK", u, u + .40, lo, B_TOP - .02, 0, .07, QDARK)
    w.b("STEEL", 8.35, L - .55, FB + 2.55, FB + 4.30, 0, .12, BLACK, bottom=True); S("BAOSER", w.r(9.25, L - .72, FB + 2.60, FB + 4.25, .128)); w.b("STEEL", .7, 7.6, FB + 2.75, FB + 3.95, 0, .10, srgb(196, 190, 176), bottom=True); S("BLANKS", w.r(.78, 7.52, FB + 2.80, FB + 3.90, .108))
    for h in (D1, D0): jamb(w, h, 0, -.30, "BRICK", QDARK); sashbars(w, h, -.29, BLACK, vs=(FB + .95,), t=.08); w.b("METAL", h[0] + .12, h[0] + .16, FB + .9, FB + 1.25, -.24, -.18, CHROME)
    jamb(w, W1, 0, -.12, "BRICK", QDARK); sashbars(w, W1, -.10, OFFWHITE, (12.80,), (FB + 1.31, FB + 1.85), .06); w.b("WOOD", 11.85, 13.75, FB + .70, FB + .78, 0, .12, QDARK, bottom=True)
    for h in (W0A, W0B, W2): jamb(w, h, 0, -.12, "BRICK", QDARK); sashbars(w, h, -.10, BLACK, ((h[0] + h[1]) / 2,) if h[1] - h[0] > 1 else (), t=.06); w.b("WOOD", h[0] - .05, h[1] + .05, h[2] - .07, h[2], 0, .09, QDARK, bottom=True)
    S("OPEN", w.r(10.68, 11.32, FB + 1.95, FB + 2.25, -.03)); [gooseneck(w, u, FB + 4.42) for u in (2.3, 6.0)]
    roombox(w, 8.9, L - .25, FB, FB + 2.9, -.32, -4.2, "BAOKIT", side=srgb(150, 110, 80), floor=srgb(140, 120, 110), lamps=3); roombox(w, .5, 8.5, FB, FB + 2.9, -.32, -4.2, "SHOP", side=srgb(210, 200, 184), floor=srgb(150, 130, 110), lamps=3)
    for u in (12.2, 12.8, 13.4): bartop(*w.xz(u, -.9), FB, .74, .17)
    w.b("LACQ", 11.9, 13.7, FB + 1.02, FB + 1.07, -.62, -.20, OAK, bottom=True)
    BRE.q("PBRK", 0, BRE.L, lowest(BRE), B_ROOF, 0, GREYST); capped(BRE, B_TOP - .3, B_ROOF, "PBRK", GREYST, B_ROOF - .05); BW.q("PBRK", 0, BW.L, lowest(BW), B_ROOF, 0, QDARK); capped(BW, B_TOP, B_ROOF, "PBRK", QDARK, B_ROOF - .05)
    # the detached-looking rear annex and its lean-to, both part of the surveyed outline
    top = FB + 3.95; A = ring_walls(ANNEX)
    for i, f in enumerate(A[:-1]): f.q("STUC", 0, f.L, lowest(f), top - .3, 0, GREYST); capped(f, top, top - .35, "STUC", GREYST, top - .35)
    steel_door(A[4], 2.4, 1.0, FB - .1); pane(A[4], (5.0, 6.6, FB + .9, FB + 2.1), "APTB", (0, 0, 1, 1), STEEL, STEEL, .06, .04); yh, yl = FB + 3.0, FB + 2.5
    Wn = Wall(SHED[1], SHED[2]); Ww = Wall(SHED[2], SHED[3]); We = Wall(SHED[0], SHED[1]); Wn.q("GROOVE", 0, Wn.L, lowest(Wn), yl, 0, GREYST); poly("GROOVE", Ww, [(0, lowest(Ww)), (Ww.L, lowest(Ww)), (Ww.L, yh), (0, yl)], 0, GREYST); poly("GROOVE", We, [(0, lowest(We)), (We.L, lowest(We)), (We.L, yl), (0, yh)], 0, GREYST)
    T("CORR", [Ww.p(Ww.L, yh, .1), We.p(0, yh, .1), We.p(We.L + .1, yl, .1), Ww.p(-.1, yl, .1)], GALV, UP)
    for f in (BF, BRE, BW, *A[:-1], Wn, Ww, We): foundation(f, lowest(f), GREYST)
    OBJ = "HawBlock_Roofs"; deck("ROOF", [(QA[0] + .2, QA[1] - .2), (QS[0], QS[1] - .2), (BR[0], BR[1] + .2), (BL[0] + .2, BL[1] + .2)], B_ROOF, WHITE, kind="FLOOR"); deck("ROOF", ANNEX, top - .35, WHITE, kind="FLOOR")
    for z, n in ((-172.9, 2), (-171.3, 2), (-169.7, 3), (-168.1, 3)): L2 = 2.0 * n; pic3("PV", [(729.4, B_ROOF + .2, z + .5), (729.4 + L2, B_ROOF + .2, z + .5), (729.4 + L2, B_ROOF + .38, z - .5), (729.4, B_ROOF + .38, z - .5)], [(0, 0), (1, 0), (1, 1), (0, 1)], WHITE, UP); box("STEEL", (729.4 + L2 / 2, B_ROOF + .14, z - .2), (L2 * .96, .24, .06), GALV, skip="bt")
    for x, z, s in ((729.9, -176.8, (2.0, 1.0, 1.5)), (737.2, -176.9, (3.4, 1.0, 1.3)), (738.6, -173.8, (2.2, .9, 1.6))): rooftop(x, B_ROOF, z, *s)
    for x, z, n in ((730.0, -190.8, 3), (730.0, -189.1, 3), (730.0, -187.5, 3)): pic3("PV", [(x, top - .1, z + .45), (x + 5.4, top - .1, z + .45), (x + 5.4, top + .06, z - .45), (x, top + .06, z - .45)], [(0, 0), (1, 0), (1, 1), (0, 1)], WHITE, UP)
    # The shell of 4741-4747 is one mesh with this end of the block, so the cut takes a wedge of its roof and a stub of its rear wall. Put both back.
    y = 59.82; deck("ROOF", [(710.42, -181.28), (QA[0] + .02, QA[1]), (QA[0] + .02, -179.97), (726.0, -179.96)], y, ROOFCH); f = Wall((QA[0] + .05, -179.97), (726.0, -179.96)); f.q("BRICK", 0, f.L, lowest(f), y + .5, .01, QGREY)


# ------------------------------------------------------------------------------------------------ the Sapphire Hotel, 5000-5018
_h = SURVEY["sapph"]; HN, HW, HS, HE = ring_walls(_h)                  # u on HN runs from the east end (x 880.4) to the 50th Avenue corner
H_UP = [(3.95, 2), (8.45, 2), (13.15, 1), (15.55, 1), (19.15, 2), (23.60, 2)]                                         # upstairs windows on Hawthorne: left edge, lights
HF = lambda u: FH + .42 * (1 - u / HN.L) + .02                           # the sidewalk climbs east, and each shop's floor with it
H_REAR = 2.60                                                                                                         # depth of the shingled lean-to along the back


def sash_window(w, u, n, v0, v1, k, wd=.98, trim=HTRIM):
    """One-over-one windows in a wide white casing, in ones or pairs."""
    for i in range(n):
        a = u + .12 + i * (wd + .16); S(("APTA", "APTB", "APTC")[(k + i) % 3], w.r(a, a + wd, v0, v1, .012)); m = (v0 + v1) / 2; w.q("PAINT", a, a + wd, m - .03, m + .03, .03, HBLACK)
        for p, q in ((a, a + .05), (a + wd - .05, a + wd)): w.q("PAINT", p, q, v0, v1, .028, HBLACK)
        if i: w.b("PAINT", a - .16, a, v0, v1, 0, .05, trim, top=False)
    e = u + .12 + n * wd + (n - 1) * .16; casing(w, (u + .12, e, v0, v1), 0, .05, trim, .12); w.b("PAINT", u - .05, e + .17, v0 - .18, v0 - .11, 0, .10, trim, bottom=True)


def storefront(w, u0, u1, y, region, n, sub=(0, 0, 1, 1), door=None, flip=False, room=True):
    """Black timber shopfront: navy tile kick, plate glass, lit transom row. door: (left, right) of a glazed door inside the bay."""
    ins = -.28; kick, head, t0, t1 = y + .52, y + 2.36, y + 2.50, y + 3.12; top = H_BELT - .02; bays = [(u0, u1)] if door is None else [q for q in ((u0, door[0]), (door[1], u1)) if q[1] - q[0] > .3]
    jamb(w, (u0, u1, y, top - .30), 0, ins, "PAINT", HBLACK, sill=False); w.q("PAINT", u0, u1, t1, top - .30, ins + .04, HBLACK); hbar(w, "PAINT", u0, u1, head, t0, ins - .04, ins + .10, HBLACK)
    us = [u0 + (u1 - u0) * i / n for i in range(1, n)]; sashbars(w, (u0, u1, t0, t1), ins, HBLACK, us, t=.07)
    for a, b in bays: w.b("TILE", a, b, lowest(w), kick, ins - .05, ins + .12, NAVYT, ends=False); w.b("PAINT", a, b, kick, kick + .07, ins - .05, ins + .15, HBLACK, ends=False); sashbars(w, (a, b, kick + .07, head), ins, HBLACK, tuple(a + (b - a) * i / max(1, round((b - a) / 1.9)) for i in range(1, max(1, round((b - a) / 1.9)))), t=.07)
    if door: d0, d1 = door; sashbars(w, (d0, d1, y + .02, head), ins, HTRIM, vs=(y + .30,), t=.12); w.b("METAL", d0 + .14, d0 + .18, y + .9, y + 1.25, ins + .06, ins + .12, CHROME); w.b("PLINTH", d0 - .05, d1 + .05, lowest(w), y + .01, ins - .05, .05, CONCR)
    if room: roombox(w, u0 - .15, u1 + .15, y, y + 3.15, ins - .06, ins - 3.4, region, sub, srgb(150, 60, 50) if region.startswith("SAP") else srgb(190, 184, 170), srgb(120, 80, 60), lamps=0 if region.startswith("SAP") else 2)


def build_sapphire():
    global OBJ
    OBJ = "Sapphire_Building"; L = HN.L; F_ = HF
    bays = [(.55, 2.25, "SHOP", 2, None), (3.25, 6.95, "SHOP", 5, (3.55, 4.55)), (7.55, 13.30, "SAPBAR", 8, None), (15.35, 19.60, "SAPRED", 6, (15.55, 16.55)), (20.30, 24.60, "SHOP", 6, (20.5, 21.5)), (25.3, 29.35, "SHOP", 6, None)]
    ent = (13.62, 15.0); ys = [F_((a + b) / 2) for a, b, *_ in bays]; holes = [(a, b, y, H_BELT - .32) for (a, b, *_), y in zip(bays, ys)]; ye = F_(14.3); hole = (*ent, ye, H_BELT - .55)
    HN.skin("PAINT", 0, L, lowest(HN), H_BELT, [*holes, hole], 0, HBLACK)
    for (a, b, reg, n, door), y in zip(bays, ys): storefront(HN, a, b, y, reg, n, (0, 0, 1, 1) if b - a > 3 else (.1, 0, .6, 1), door, room=b < 29)
    for u in (2.75, 7.22, 13.45, 15.18, 19.95, 24.95): HN.b("PAINT", u - .19, u + .19, lowest(HN), H_BELT - .25, 0, .07, HBLACK); HN.b("PAINT", u - .24, u + .24, H_BELT - .25, H_BELT - .12, 0, .11, HBLACK, bottom=True)
    # the bar's own entry: a dark 1.5 m recess with an oak door, peacock-red cheeks and the house number
    a, b = ent; dp = -1.5; v1 = hole[3]; [T("IWALL", [HN.p(u, ye, 0), HN.p(u, ye, dp), HN.p(u, v1, dp), HN.p(u, v1, 0)], srgb(130, 30, 34), o) for u, o in ((a, HN.u), (b, -HN.u))]; T("PAINT", [HN.p(a, v1, 0), HN.p(b, v1, 0), HN.p(b, v1, dp), HN.p(a, v1, dp)], HBLACK, -UP); T("CONC", [HN.p(a, ye, .05), HN.p(b, ye, .05), HN.p(b, ye, dp), HN.p(a, ye, dp)], WHITE, UP); HN.q("PLINTH", a, b, lowest(HN), ye, .05)
    HN.q("PAINT", a, b, ye, v1, dp, HBLACK); casing(HN, (a + .24, b - .24, ye + .02, ye + 2.1), dp, .05, OAK, .09, "WOOD"); HN.q("WOOD", a + .24, b - .24, ye + .02, ye + 2.1, dp + .02, OAK); S("SDOOR", HN.r(a + .38, b - .38, ye + .95, ye + 1.95, dp + .035)); HN.b("METAL", b - .36, b - .32, ye + .9, ye + 1.15, dp + .02, dp + .09, CHROME); S("N5008", HN.r(a + .40, b - .40, ye + 2.24, ye + 2.45, dp + .02)); lantern(HN, (a + b) / 2, v1 - .02, -.55, "amber")
    S("SAPWIN", HN.r(9.62, 11.36, ys[2] + .66, ys[2] + 1.70, -.255)); S("OPEN", HN.r(11.75, 12.45, ys[2] + 1.85, ys[2] + 2.18, -.262))
    for k, (u, c) in enumerate(((8.3, "warm"), (9.4, "blue"), (10.6, "amber"), (11.7, "pink"), (12.6, "warm"))): lantern(HN, u, ys[2] + 3.1, -1.15 - .35 * (k % 2), c)
    for u in (2.75, 7.22, 19.95, 24.95): gooseneck(HN, u, H_BELT - .42)
    # 50th Avenue, east and rear
    wf = (.55, 4.9, FH, H_BELT - .32); HW.skin("PAINT", 0, 6.0, lowest(HW), H_BELT, [wf], 0, HBLACK); storefront(HW, .55, 4.9, FH, "SHOP", 6, room=False); u, y = 25.15, FH + .03; q = lambda a, d, v: HN.p(a, v, -d); e = HN.L - .28; S("SHOP", [q(u, 5.05, y), q(e, 5.05, y), q(e, 5.05, y + 3.15), q(u, 5.05, y + 3.15)]); S("SHOP", [q(u, .3, y), q(u, 5.05, y), q(u, 5.05, y + 3.15), q(u, .3, y + 3.15)], sub=(.5, 0, 1, 1)); T("IFLOOR", [q(u, .3, y), q(e, .3, y), q(e, 5.05, y), q(u, 5.05, y)], OAK, UP); T("ICEIL", [q(u, .3, y + 3.15), q(e, .3, y + 3.15), q(e, 5.05, y + 3.15), q(u, 5.05, y + 3.15)], srgb(190, 184, 170), -UP)
    HW.q("LAP", 6.0, HW.L, lowest(HW), H_BELT, 0, HSID); HE.q("LAP", 0, HE.L, lowest(HE), H_BELT, 0, HSID); HS.q("LAP", 0, HS.L, lowest(HS), H_BELT - .6, 0, HSID)
    for u, n in ((7.6, 2), (12.4, 1)): sash_window(HW, u, n, FH + 1.0, FH + 2.6, n)
    for u in (9.4, 13.6): sash_window(HE, u, 2, FH + 1.35, FH + 2.75, 1, .8)
    for w in (HN, HW, HE):
        w.q("LAP", H_REAR if w is HE else 0, w.L - (H_REAR if w is HW else 0), H_BELT + .35, H_EAVE, 0, HSID); w.run("PAINT", [(0, H_BELT - .05), (.14, H_BELT), (.14, H_BELT + .30), (.06, H_BELT + .36), (0, H_BELT + .40)], 1, 1, HBELT)
    for u, n in H_UP: sash_window(HN, u, n, FH + 4.75, FH + 6.50, int(u))
    for w, us in ((HW, ((4.2, 1), (7.4, 2), (12.2, 2))), (HE, ((1.6, 1), (4.6, 2), (9.0, 1), (12.0, 1)))):
        for u, n in us: sash_window(w, u, n, FH + 4.75, FH + 6.50, n + 1)
    mans = [(.0, H_EAVE - .22), (.34, H_EAVE - .10), (.36, H_EAVE + .06), (.30, H_EAVE + .12)]
    for w, f, e0, e1 in ((HN, HN, 1, 1), (HW, Wall(HW.xz(0), HW.xz(HW.L - H_REAR)), 1, 0), (HE, Wall(HE.xz(H_REAR), HE.xz(HE.L)), 0, 1)):
        f.run("PAINT", mans, e0, e1, HBLACK); f.run("SHAKE", [(.30, H_EAVE + .12), (.04, H_TOP - .10)], e0, e1, HROOF); f.run("STEEL", [(.07, H_TOP - .10), (.09, H_TOP), (-.24, H_TOP), (-.24, H_ROOF)], e0, e1, HBLACK)
        if w is not HN: u, o = (f.L, f.u) if w is HW else (0.0, -f.u); T("LAP", [f.p(u, v, d) for d, v in ((0, H_EAVE - .22), (.34, H_EAVE - .10), (.36, H_EAVE + .06), (.09, H_TOP), (0, H_TOP))], HBLACK, o)
    rear = HS; yb = H_BELT - .6                                                                          # shingled lean-to down the parking-lot side
    T("SHAKE", [rear.p(-.1, yb + .9, .25), rear.p(rear.L + .1, yb + .9, .25), rear.p(rear.L + .1, H_ROOF - .05, -H_REAR), rear.p(-.1, H_ROOF - .05, -H_REAR)], HROOF, UP + rear.n); rear.q("LAP", 0, rear.L, yb, yb + .95, 0, HSID); rear.b("PAINT", -.1, rear.L + .1, yb + .78, yb + .92, 0, .30, HBLACK, bottom=True)
    for w, s in ((HW, 0), (HE, 1)): u = w.L if s == 0 else 0.0; k = -1 if s == 0 else 1; poly("LAP", w, [(u, yb + .9), (u + k * H_REAR, yb + .9), (u + k * H_REAR, H_ROOF - .05), (u, yb + .9 + .088 * (H_ROOF - .95 - yb))], 0, HSID)
    for u in (3.5, 11.5, 20.0): steel_door(HS, u, 1.0, dem(*HS.xz(u + .5)) + .12)
    for u in (6.4, 14.4, 23.0, 26.3): pane(HS, (u, u + 1.1, FH + 1.3, FH + 2.5), "APTB", (0, 0, 1, 1), HBLACK, HTRIM, .09)
    for w in (HN, HW, HS, HE): foundation(w, lowest(w), GREYST)
    oriel(HN, HW, 1); oriel(HN, HE, -1); sapphire_roof(); parklet()


def oriel(wn, ws, side):
    """Boxed white corner bay standing .55 m off both streets: panelled apron, sashes on each face, a small hipped roof (1936 photograph)."""
    b0, b1, t = H_BELT + .30, H_EAVE - .45, .55; c = wn.p(wn.L if side > 0 else 0.0, 0, 0); du = -wn.u * side; dv = (ws.u if side > 0 else -ws.u); nn, ns = wn.n, ws.n; W_ = 2.15
    P = [c + du * W_, c + du * W_ + nn * t, c + nn * t + ns * t, c + dv * W_ + ns * t, c + dv * W_]; X = [(float(p[0]), float(p[2])) for p in P]
    if side < 0: X.reverse()
    T("PAINT", [(x, b0, z) for x, z in X] + [(c[0], b0, c[2])], HTRIM, -UP); fs = [Wall(a, b) for a, b in zip(X, X[1:])]; tip = c + UP * (b1 + .48); eave = [V(x, b1, z) for x, z in X]; g = lambda p: p + (p - V(c[0], p[1], c[2])) * .10
    for f in fs:
        big = f.L > 1; v0, v1 = FH + 4.78, b1 - .22; f.q("PAINT", 0, f.L, b0, b1, 0, HTRIM)
        if big:
            n, wd = 2, (f.L - .46) / 2
            for i in range(n): a = .15 + i * (wd + .16); S(("APTA", "APTC")[i], f.r(a, a + wd, v0, v1, .012)); m = (v0 + v1) / 2; f.q("PAINT", a, a + wd, m - .025, m + .025, .03, HBLACK)
            for i in range(n): a = .15 + i * (wd + .16); [f.q("PAINT", *q, .022, mul(HTRIM, .86)) for q in ((a + .08, a + wd - .08, b0 + .14, v0 - .22),)]
        else: S("APTB", f.r(.10, f.L - .10, v0, v1, .012))
        f.b("PAINT", 0, f.L, v0 - .12, v0 - .04, 0, .06, HTRIM, ends=False, bottom=True); f.b("PAINT", 0, f.L, b1 - .12, b1, 0, .10, HTRIM, ends=False, bottom=True)
    for a, b in zip(eave, eave[1:]): T("SHAKE", [g(a), g(b), tip], HROOF, UP + (a + b - 2 * V(c[0], b1, c[2])) * .3)
    lo = np.min(X, 0); hi = np.max(X, 0); mark("BOX", ((lo[0] + hi[0]) / 2, (b0 + b1) / 2, (lo[1] + hi[1]) / 2), None, (hi[0] - lo[0], b1 - b0, hi[1] - lo[1]))


def lantern(w, u, v, d, sw):
    """Silk lantern on a cord."""
    c = w.p(u, v - .42, d); tube("PAINT", c + UP * .14, c + UP * .42, .006, .006, 3, BLACK); tube("PAINT", c - UP * .14, c, .03, .13, 6, sw=sw); tube("PAINT", c, c + UP * .14, .13, .03, 6, sw=sw)


def sapphire_roof():
    global OBJ
    OBJ = "HawBlock_Roofs"; q = lambda u, d: HN.xz(u, -d); D_ = HW.L - H_REAR; deck("TPO", [q(.2, .2), q(HN.L - .2, .2), q(HN.L - .2, D_ + .05), q(.2, D_ + .05)], H_ROOF, WHITE, kind="FLOOR")
    for u, d in ((27.6, 2.2), (18.3, 2.3), (7.6, 2.1), (2.5, 7.7), (27.4, 7.5), (27.7, 12.5), (18.5, 12.8), (1.9, 12.6)): x, z = q(u, d); tube("METAL", (x, H_ROOF, z), (x, H_ROOF + .16, z), .27, .22, 6, srgb(150, 104, 84), True)
    for u, d, s in ((7.5, 6.5, (1.8, .7, 1.4)), (13.0, 11.6, (3.0, 1.1, 3.4)), (20.9, 12.6, (.8, .8, 1.6))): x, z = q(u, d); rooftop(x, H_ROOF, z, *s)
    for u, d in ((24.5, 9.1), (20.1, 7.8), (17.9, 5.8), (13.3, 6.1), (3.6, 12.0), (6.2, 3.7)): x, z = q(u, d); flue(x, H_ROOF, z, .6, .09)


PK = (861.0, 868.9, -149.05, -146.95)                   # the street parklet: x and z range, in the parking lane


def parklet():
    """Sapphire's covered parklet: grey skirting, cedar frame, clear panels, corrugated roof strung with lamps."""
    global OBJ
    OBJ = "HawBlock_Site"; x0, x1, z0, z1 = PK; y = dem((x0 + x1) / 2, (z0 + z1) / 2) + .17; c = [(x1, z0), (x0, z0), (x0, z1), (x1, z1)]; N_, W_, _, E_ = ring_walls(c); hi, lo = y + 2.62, y + 2.30
    for f in (N_, W_, E_):
        g = y - .35; f.b("LAP", 0, f.L, g, y + .95, -.05, .03, HSID, ends=False, top=False); f.q("LAP", 0, f.L, y, y + .95, -.06, mul(HSID, .8), back=True); f.b("WOOD", 0, f.L, y + .95, y + 1.05, -.08, .07, CEDAR, bottom=True); f.b("WOOD", 0, f.L, y + 2.0, y + 2.12, -.06, .05, CEDAR, bottom=True)
        glass(f.r(0, f.L, y + 1.05, y + 2.0, -.01), f.n); n = 4 if f is N_ else 1
        for i in range(n + 1): u = min(max(f.L * i / n, .05), f.L - .05); f.b("WOOD", u - .05, u + .05, g, y + 2.12, -.055, .055, CEDAR, top=False)
    T("WOOD", [(x0, y, z1), (x1, y, z1), (x1, y, z0), (x0, y, z0)], TIMBER, UP)
    for x in (x0 + .05, (x0 + x1) / 2, x1 - .05): box("WOOD", (x, y + 1.3, z1 - .05), (.10, 2.6, .10), CEDAR)
    P = [(x0 - .25, hi, z1 + .2), (x1 + .25, hi, z1 + .2), (x1 + .25, lo, z0 - .25), (x0 - .25, lo, z0 - .25)]; T("CORR", P, srgb(206, 200, 176), UP); T("CORR", [V(*p) - UP * .02 for p in P], srgb(150, 140, 120), -UP)
    for k in range(9): x = x0 + .4 + k * (x1 - x0 - .8) / 8; p = V(x, y + 2.12 - .06 * (k % 2), z0 + .45); tube("PAINT", p, p + UP * .09, .045, .02, 5, sw="amber")
    for x in (x0 + 1.2, x0 + 3.1, x0 + 5.0, x0 + 6.8): box("WOOD", (x, y + .74, z0 + .95), (.75, .05, .75), TIMBER, skip=""); tube("METAL", (x, y, z0 + .95), (x, y + .72, z0 + .95), .04, .04, 5, STEEL); [chairs(V(x + s * .62, y, z0 + .95), -s * math.pi / 2, HBLACK) for s in (-1, 1)]
    for f in (N_, W_, E_): solid(f, 0, f.L, y - .3, y + 2.1, -.10, .10, "PROP")
    mark("FLOOR", ((x0 + x1) / 2, y - .15, (z0 + z1) / 2), None, (x1 - x0, .30, z1 - z0))


# ------------------------------------------------------------------------------------------------ 4904, the blank grey retail block
def build_retail():
    """Tall windowless box with a low brick annex to the east and a metal lean-to behind."""
    global OBJ
    OBJ = "Retail4904_Building"; R_ = ring_walls(SURVEY["retail"]); AN, _j, MN, MW, MS, ME, AS, AE = R_; top, roof = FR + 5.05, FR + 4.72; zb = -122.4; lean = FR + 3.55
    x0 = MN.xz(MN.L)[0]; xe = 809.2; ub = (zb - MW.xz(0)[1]) / MW.u[2]
    m0 = MN.xz(0); MA = Wall((xe, m0[1]), MN.xz(MN.L)); MB = Wall(MN.xz(MN.L), MW.xz(ub)); MC = Wall(MW.xz(ub), (xe, zb)); MD = Wall((xe, zb), (xe, m0[1]))
    for f in (MA, MB, MC, MD):
        y = lowest(f); f.q("PANEL", 0, f.L, y, top, 0, RGREY); f.b("STEEL", 0, f.L, FR + 2.88, FR + 2.94, 0, .02, mul(RGREY, .8), ends=False); capped(f, top, roof, "PANEL", RGREY, top - .05, RFASC)
    steel_door(MA, 3.2, 1.0, FR - .1, RGREY); S("NOPARK", MA.r(6.0, 6.3, FR + 1.5, FR + 1.95, .012)); [gooseneck(MA, u, FR + 4.5) for u in (4.5, 12.0, 19.5)]
    w = AN; h = (.55, w.L - 1.75, FR + 1.55, FR + 2.72); yt = FR + 3.15; w.skin("PBRK", 0, w.L, lowest(w), yt, (h,), 0, RBRICK); jamb(w, h, 0, -.12, "PAINT", RGREY); w.q("GROOVE", *h, -.12, mul(RGREY, .8)); w.b("WOOD", -.2, w.L - 1.21, yt, yt + .24, -.1, .30, RFASC, bottom=True); S("NOPARK", w.r(1.6, 1.95, FR + 1.68, FR + 2.05, -.105), sub=(0, .4, 1, 1))
    AE_ = AE; AE_.q("PBRK", 0, AE_.L, lowest(AE_), yt, 0, RBRICK); AS.q("PBRK", 0, AS.L, lowest(AS), yt, 0, RBRICK); roller(AE_, 4.0, 3.2, FR - .1); steel_door(AE_, 9.4, 1.0, FR)
    a, b = AE_.xz(AE_.L, .2), AE_.xz(0, .2); T("CORR", [(a[0], yt + .24, a[1] - .3), (xe, yt + .62, m0[1] - .3), (xe, yt + .62, b[1]), (b[0], yt + .24, b[1])], GALV, UP)
    # the L of low metal roof along the back and the yard side
    LW = Wall(MW.xz(ub), MW.xz(MW.L)); LS = MS; LE = ME; yl = FR + 2.75
    poly("PANEL", LW, [(0, lowest(LW)), (LW.L, lowest(LW)), (LW.L, yl), (0, lean)], 0, RGREY); LS.q("PANEL", 0, LS.L, lowest(LS), yl, 0, RGREY); LE.q("PANEL", 0, LE.L, lowest(LE), yl, 0, RGREY); roller(LS, 4.0, 3.4, FR - .35); roller(LS, 15.5, 3.4, FR - .15); steel_door(LS, 10.6, 1.0, FR - .2)
    sw, se, ne = LS.p(0, yl, .15), LS.p(LS.L, yl, .15), LE.p(LE.L, yl, .15); T("CORR", [sw, se, (xe, lean, zb), (LW.xz(0)[0] - .1, lean, zb)], GALV, UP + V(0, 0, .2)); T("CORR", [se, ne, (xe, lean, ne[2]), (xe, lean, zb)], GALV, UP + V(.2, 0, 0))
    for f in R_: foundation(f, lowest(f), GREYST)
    OBJ = "HawBlock_Roofs"; deck("ROOF", [MA.xz(.2, -.2), MA.xz(MA.L - .2, -.2), MC.xz(.2, -.2), MC.xz(MC.L - .2, -.2)], roof, WHITE, kind="FLOOR")
    for x, z, s in ((791.6, -140.6, (1.5, 1.0, 1.9)), (799.2, -140.0, (1.9, 1.1, 1.9)), (797.3, -131.8, (1.6, 1.0, 2.2)), (803.2, -131.9, (2.3, .9, 1.7)), (812.0, -136.2, (1.6, .8, 1.4))): rooftop(x, roof if x < 809 else yt + .4, z, *s)
    for x in (793.9, 794.6): box("STEEL", (x, roof + .18, -133.4), (.22, .22, 20.5), GALV)
    mark("BOX", ((x0 + xe) / 2, (Y_SKIRT + top) / 2, (m0[1] + zb) / 2), None, (xe - x0, top - Y_SKIRT, zb - m0[1])); mark("BOX", ((xe + 815.1) / 2, (Y_SKIRT + yt) / 2, -136.5), None, (815.1 - xe, yt - Y_SKIRT, 16.0)); mark("BOX", (798.6, (Y_SKIRT + lean) / 2, (zb - 115.85) / 2), None, (24.8, lean - Y_SKIRT, -115.85 - zb)); mark("BOX", (810.0, (Y_SKIRT + lean) / 2, -125.4), None, (1.6, lean - Y_SKIRT, 6.0))


def roller(w, u, wd, y, col=GREYST):
    """Overhead door."""
    casing(w, (u, u + wd, y, y + 2.45), 0, .06, mul(col, .7), .10); w.q("GROOVE", u, u + wd, y, y + 2.45, .02, col)


# ------------------------------------------------------------------------------------------------ 4917, timber-framed flats over retail
M_LV = [FM + 3.95, FM + 6.95, FM + 9.95]                # balcony decks


def build_mixed():
    global OBJ
    OBJ = "Apts4917_Building"; P = SURVEY["mixed"]; R_ = ring_walls(P); w0, w1 = R_[9], R_[11]; rec = 1.30; L = w0.L; assert w0.n[2] > .99 and w1.n[2] > .99
    # both halves of the front share one frame: posts every 4.1 m, glulam beams at each deck, everything behind set back 1.3 m
    k = 0
    for w, nb, g in ((w0, 3, FM), (w1, 4, FM + .30)):              # the sidewalk climbs half a metre along this front, so each half has its own shop floor
        L = w.L; lo = lowest(w); step = (L - .34) / nb; us = [.17 + step * i for i in range(nb + 1)]; b = Wall(w.xz(0, -rec), w.xz(L, -rec))
        b.q("PANEL", 0, L, lo, g + .12, 0, GREYST); b.skin("PANEL", 0, L, g + .12, M_LV[0], [(us[i] + .75, us[i] + step - .55, g + .12, FM + 3.15) for i in range(nb)], 0, MPANEL); b.q("LAP", 0, L, M_LV[0], M_TOP - .9, 0, MDARK)
        T("CONC", [w.p(0, g + .02, .05), w.p(L, g + .02, .05), b.p(L, g + .02, 0), b.p(0, g + .02, 0)], WHITE, UP); w.q("PLINTH", 0, L, lo, g + .02, .05)
        for i in range(nb):
            u = us[i]; h = (u + .75, u + step - .55, g + .12, FM + 3.15); jamb(b, h, 0, -.12, "PAINT", BLACK); m = (h[0] + h[1]) / 2; sashbars(b, h, -.10, BLACK, (m,), (FM + 2.40,), .07); S("LEASE", b.r(h[0], h[1], h[2], h[3], -.14), sub=((0, 0, 1, 1), (.5, 0, 1, 1), (0, 0, .5, 1))[(i + nb) % 3]); gooseneck(b, m, FM + 3.42, .4)
            for v in M_LV:                              # one balcony: door, slider, lamp, guard rail with a mesh panel
                a, c = u + .55, u + step - .45; dw = a + .85; k += 1; b.q("PAINT", a - .06, dw - .02, v + .02, v + 2.15, .015, BLACK); b.q("PAINT", dw + .09, c - .29, v + .69, v + 2.15, .015, BLACK); m = (dw + c) / 2 - .10
                S("APTC", b.r(a, dw - .08, v + .05, v + 2.10, .03)); S(("APTA", "APTB")[k % 2], b.r(dw + .15, c - .35, v + .75, v + 2.10, .03), sub=(0, 0, 1, .9)); b.q("PAINT", m - .03, m + .03, v + .75, v + 2.10, .045, BLACK)
                w.b("STEEL", u + .16, u + step - .16, v + 1.02, v + 1.08, -.16, -.10, BLACK, ends=False, bottom=True); w.q("STEEL", u + .16, u + step - .16, v + .13, v + .19, -.11, BLACK); glass(w.r(u + .16, u + step - .16, v + .18, v + 1.02, -.13), w.n)
                for t in (.5,): w.b("STEEL", u + step * t - .025, u + step * t + .025, v, v + 1.02, -.15, -.10, BLACK, top=False)
                b.b("STEEL", dw + .02, dw + .10, v + 2.16, v + 2.40, 0, .10, BLACK, top=False); E("warm", b.r(dw + .03, dw + .09, v + 2.18, v + 2.22, .102))
        for v in M_LV:
            T("WOOD", [w.p(0, v, 0), w.p(L, v, 0), b.p(L, v, 0), b.p(0, v, 0)], TIMBER, UP); T("WOOD", [w.p(0, v - .30, -.1), w.p(L, v - .30, -.1), b.p(L, v - .30, 0), b.p(0, v - .30, 0)], mul(CEDAR, .6), -UP); w.b("GLULAM", 0, L, v - .32, v + .02, -.12, .05, CEDAR, bottom=True)
        for u in us: w.b("GLULAM", u - .165, u + .165, g + .02, M_TOP - .9, -.24, .09, CEDAR, top=False); w.b("PLINTH", u - .22, u + .22, lo, g + .16, -.28, .14, CONCR); solid(w, u - .17, u + .17, FM - .3, FM + 3.6, -.24, .09, "POLE")
        w.b("PANEL", 0, L, M_TOP - .9, M_TOP, -.26, .10, MDARK, bottom=True); T("LAP", [w.p(0, M_TOP - .9, 0), w.p(L, M_TOP - .9, 0), b.p(L, M_TOP - .9, 0), b.p(0, M_TOP - .9, 0)], MDARK, -UP)
    # the other three sides
    sides = [f for i, f in enumerate(R_) if i not in (9, 10, 11)]
    for f in sides:
        top = M_TOP; f.q("PANEL", 0, f.L, lowest(f), M_LV[0] - .1, 0, MPANEL); f.q("LAP", 0, f.L, M_LV[0] - .1, top - .05, 0, MDARK); parapet(f, [(0, top), (f.L, top)], top - .05, "LAP", MDARK, M_ROOF, .26, BLACK)
        if f.L > 8:
            n = int(f.L / 3.2); st = f.L / n
            for i in range(n):
                for v in M_LV: u = st * (i + .5) - .75; k += 1; pane(f, (u, u + 1.5, v + .75, v + 2.15), ("APTA", "APTB", "APTC")[k % 3], (0, 0, 1, .9), BLACK, BLACK, .06, flat=True, sill=False, rail=0)
            for i in range(0, n, 2): u = st * (i + .5) - .9; pane(f, (u, u + 1.8, FM + .9, FM + 2.7), "LEASE", (.5 * (i % 4 > 0), .2, .5 + .5 * (i % 4 > 0), 1), BLACK, BLACK, .07, flat=True, sill=False, rail=0)
    for a, b in ((0, 1), (1, 0)):                       # cheeks where the front steps back behind the frame
        w = (w0, w1)[a]; u = 0.0 if a == 0 else w.L; o = -w.u if a == 0 else w.u
        T("LAP", [w.p(u, lowest(w), -rec), w.p(u, lowest(w), -.2), w.p(u, M_TOP - .9, -.2), w.p(u, M_TOP - .9, -rec)], MDARK, -o)
    for f in R_: foundation(f, lowest(f), GREYST)
    solid(w0, .2, w0.L, Y_SKIRT, M_TOP, -24.6, -rec); solid(w1, 0, w1.L - .2, Y_SKIRT, M_TOP, -23.6, -rec); S("N4917", w0.r(5.2, 5.7, FM + 3.55, FM + 3.75, .056))
    OBJ = "HawBlock_Roofs"; deck("TPO", [(785.5, -191.3), (814.5, -191.5), (814.6, -167.9), (785.95, -166.8)], M_ROOF, WHITE, kind="FLOOR")
    for x, z, s in ((793.6, -180.4, (2.2, 1.5, 2.4)), (798.6, -179.4, (3.2, .8, .9)), (805.4, -178.2, (2.8, .8, .9)), (795.0, -177.0, (3.4, 1.2, 1.6))): rooftop(x, M_ROOF, z, *s, OFFWHITE)
    for x, z in ((789.7, -186.3), (796.8, -187.3), (807.3, -187.3), (790.0, -175.2), (801.0, -171.0), (807.4, -170.6)): flue(x, M_ROOF, z, .5, .09)


# ------------------------------------------------------------------------------------------------ 4929, the 1923 stucco court
def build_court():
    """Three storeys on a raised basement: tan stucco, dark belts, oxblood window surrounds, arched triplets under the cornice."""
    global OBJ
    OBJ = "Apts4929_Building"; P = SURVEY["court"]; R_ = ring_walls(P); west_in, wn, west, front, east, en, east_in = R_[0], R_[1], R_[2], R_[3], R_[4], R_[5], R_[6]; back = Wall(P[7], P[0]); k = 0; lv = [FC + 2.00, FC + 5.10, FC + 8.55]
    for f in (west_in, wn, west, front, east, en, east_in, back):
        y = lowest(f); f.q("STUC", 0, f.L, y, C_TOP - .55, 0, CTAN); f.b("STUC", 0, f.L, FC + 1.22, FC + 1.48, 0, .06, CBAND, ends=False); f.b("STUC", 0, f.L, y, FC + .28, 0, .05, CBAND, ends=False)
        street = f in (front, west, east); capped(f, C_TOP, C_ROOF, "STUC", CTAN, C_TOP - .58, CBAND)
        if street: f.b("STUC", 0, f.L, FC + 8.05, FC + 8.30, 0, .10, CBAND, ends=False, bottom=True); f.run("STUC", [(0, C_TOP - .85), (.10, C_TOP - .80), (.24, C_TOP - .62), (.24, C_TOP - .52), (0, C_TOP - .46)], 1, 1, CBAND)
        # columns of windows: s single, p pair, b bathroom
        if f is front: cols = [(1.3, "s"), (4.3, "p"), (8.3, "b"), (10.6, "b"), (17.3, "b"), (19.6, "b"), (22.0, "p"), (26.3, "s")]
        elif f.L > 12: n = int(f.L / 3.7); st = f.L / n; cols = [(st * (i + .5) - (1.25 if "spsb"[i % 4] == "p" else .5), "spsb"[i % 4]) for i in range(n)]
        elif f.L > 6: cols = [(1.6, "s"), (f.L - 2.7, "s")]
        else: cols = []
        for u, t in cols:
            for j, v in enumerate(lv):
                wd, h0, h1 = (.95, 0, 1.72) if t != "b" else (.80, .72, 1.60)
                for i in range(2 if t == "p" else 1):
                    a = u + i * (wd + .42); k += 1; hh = (a, a + wd, v + h0, v + h1)
                    if street and j < 2: pane(f, hh, ("APTA", "APTB")[k % 2], (0, 0, 1, 1), CSASH, CMAR, .09, .07, flat=True)
                    else: pane(f, hh, ("APTA", "APTB")[k % 2], (0, 0, 1, 1), CSASH, CMAR, .09, flat=True, sill=False, rail=.5 if street else 0); f.b("STUC", a - .14, a + wd + .14, v + h0 - .16, v + h0 - .08, 0, .10, CMAR, ends=False) if street else None
            if street: pane(f, (u, u + .9, FC + .40, FC + 1.10), "APTC", (0, 0, 1, .5), CSASH, CMAR, .07, flat=True, sill=False, rail=0)
    # centre bay: canopied stair door, two landings, a round-headed triplet on top
    c = front.L / 2; y = FC + 1.45; w = front
    for i in range(6): w.b("PLINTH", c - 1.5, c + 1.5, lowest(w) if i == 0 else FC + .1 + .24 * (i - 1), FC + .1 + .24 * i, 0, 1.50 - .22 * i, CONCR)
    jambs = (c - 1.0, c + 1.0, y - .12, y + 2.25); casing(w, jambs, 0, .10, CMAR, .16); S("SAPRED", w.r(*jambs, .012), sub=(.2, 0, .8, 1)); [w.q("PAINT", c + s - .05, c + s + .05, y - .12, y + 2.25, .04, CMAR) for s in (-.45, .45)]; w.q("PAINT", c - 1.0, c + 1.0, y + 1.85, y + 1.95, .042, CMAR)
    w.b("PAINT", c - 1.7, c + 1.7, y + 2.55, y + 2.85, 0, 1.25, CMAR, bottom=True); S("N4929", w.r(c - .45, c + .45, y + 2.60, y + 2.80, 1.256)); [tube("METAL", w.p(c + s, y + 3.6, .03), w.p(c + s, y + 2.85, 1.15), .012, .012, 3, BLACK) for s in (-1.5, 1.5)]
    for s in (-1, 1): w.b("STUC", c + s * 1.68 - .16, c + s * 1.68 + .16, lowest(w), FC + 1.25, 0, 1.40, CTAN); tube("METAL", w.p(c + s * 1.45, FC + 1.0, 1.35), w.p(c + s * 1.45, FC + 2.3, .25), .02, .02, 4, BLACK); lantern(w, c + s * 1.3, y + 2.5, .5, "warm")
    for v in (FC + 5.10, FC + 8.70):
        for du in (-1.05, 0, 1.05):
            a, b, h = c + du - .38, c + du + .38, v + 1.45; A = [(a, v), (b, v), (b, h)] + [(c + du + .38 * math.cos(t), h + .38 * math.sin(t)) for t in np.linspace(0, math.pi, 7)[1:-1]] + [(a, h)]; O = [(c + du + (x - c - du) * 1.26, v + (q - v) * 1.05 - .08) for x, q in A]; poly("PAINT", w, O, .03, CMAR); picture("APTA", w, A, .042, (a, b, v, h + .38)); w.q("PAINT", a, b, h - .03, h + .03, .055, CSASH)
    for f in R_[:7] + [back]: foundation(f, lowest(f), GREYST)
    for f, d in ((west, -12.1), (east, -12.1)): solid(f, .05, f.L - .05, Y_SKIRT, C_TOP, d, 0)
    solid(front, 12.0, front.L - 12.0, Y_SKIRT, C_TOP, -8.4, 0); mark("BOX", front.p(c, FC + .35, .75), rot_w(front), (3.6, 2.2, 1.5))
    OBJ = "HawBlock_Roofs"; zc = -173.8; [deck("TPO", q, C_ROOF, WHITE, kind="FLOOR") for q in ([(816.9, zc), (845.4, zc), (845.4, -165.7), (816.9, -165.5)], [(816.6, -192.0), (828.5, -192.0), (829.05, zc), (816.9, zc)], [(833.05, -191.9), (844.9, -191.8), (845.3, zc), (833.4, zc)])]
    for x, z in ((821.0, -181.8), (825.1, -181.6), (822.8, -169.6), (837.0, -181.8), (841.2, -181.6), (840.1, -169.5)): box("STEEL", (x, C_ROOF + .25, z), (2.0, .5, 1.5), GALV); E("ice", [(x - .9, C_ROOF + .51, z + .65), (x + .9, C_ROOF + .51, z + .65), (x + .9, C_ROOF + .51, z - .65), (x - .9, C_ROOF + .51, z - .65)], UP, col=(.12, .16, .15, 1))
    rooftop(837.0, C_ROOF, -174.9, 3.0, 2.2, 2.6, OFFWHITE, False); box("BRICK", (841.2, C_ROOF + .8, -174.4), (1.0, 1.6, .8), QBRICK)


# ------------------------------------------------------------------------------------------------ sidewalk furniture
def staple(w, u, d, col):
    """Inverted-U bike rack."""
    y = walk(*w.xz(u, d)); q = lambda a, h: w.p(u + a, y + h, d); P = [q(-.40, -.05), q(-.40, .70), q(-.28, .84), q(.28, .84), q(.40, .70), q(.40, -.05)]; [tube("METAL", a, b, .026, .026, 4, col) for a, b in zip(P, P[1:])]; solid(w, u - .42, u + .42, y, y + .86, d - .05, d + .05, "PROP")


def build_site():
    global OBJ
    OBJ = "HawBlock_Site"; w = QF
    staple(w, 4.55, 1.45, BLUEP); staple(w, 8.6, 1.45, QMAROON); staple(w, 15.2, 1.45, STEEL); staple(HN, 21.5, 2.3, STEEL)
    x, z = w.xz(6.1, .35); y = walk(x, z); tube("PAINT", (x, y, z), (x, y + .34, z), .17, .17, 10, RUBBER); tube("PAINT", (x, y + .34, z), (x, y + .52, z), .17, .07, 10, RUBBER); tube("PAINT", (x, y + .52, z), (x, y + .95, z), .07, .06, 10, RUBBER, True); mark("PROP", (x, y + .47, z), None, (.34, .94, .34))         # the bottle-shaped ash stand
    x, z = w.xz(2.3, .95); y = walk(x, z); tube("PAINT", (x, y, z), (x, y + .05, z), .26, .12, 10, RUBBER, True); tube("PAINT", (x, y, z), (x, y + 1.0, z), .035, .035, 6, RUBBER, True); mark("PROP", (x, y + .5, z), None, (.3, 1.0, .3))
    meter(w, 8.3, .34); meter(w, 8.75, .34); meter(R4904(), 12.2, .30); meter(HN, 24.95, .30); S("AWARD", w.r(.14, .46, FQ + 1.25, FQ + 1.62, .15)); w.b("STEEL", .16, .44, FQ + .95, FQ + 1.22, .14, .26, GREYST)
    for u in (1.6, 3.0): p = HN.p(u + 18.2, 0, .75); y = walk(p[0], p[2]); bartop(p[0], p[2], y, .74, .32, HBLACK); chairs(V(p[0] - .6, y, p[2]), math.pi / 2, HBLACK); mark("PROP", (p[0] - .2, y + .45, p[2]), None, (1.3, .9, .7))
    hedge(FRONT4929(), 1.0, 11.6, .50); hedge(FRONT4929(), 17.0, 27.6, .50)


def R4904(): return Wall((809.2, SURVEY["retail"][2][1]), SURVEY["retail"][3])


def FRONT4929(): return ring_walls(SURVEY["court"])[3]


def meter(w, u, d):
    """Gas meter on its riser."""
    y = walk(*w.xz(u, d)); tube("METAL", w.p(u - .1, y - .1, d), w.p(u - .1, y + .62, d), .022, .022, 5, GREYST); S("METER", w.r(u - .15, u + .15, y + .28, y + .66, d + .10)); w.b("STEEL", u - .15, u + .15, y + .28, y + .66, d - .06, d + .095, GREYST, bottom=True); tube("METAL", w.p(u + .1, y + .6, d), w.p(u + .1, y + .8, 0), .022, .022, 5, GREYST)


def hedge(w, u0, u1, d):
    """Clipped foundation planting along the apartment court."""
    n = 5
    for i in range(n):
        a, b = u0 + (u1 - u0) * i / n, u0 + (u1 - u0) * (i + 1) / n; y = dem(*w.xz(a, d)); h = .52 + .12 * (i % 2); col = (srgb(96, 138, 62), srgb(74, 112, 56))[i % 2]; q = lambda u, v, e: w.p(u, y + v, d + e)
        T("LEAF", [q(a, -.1, .45), q(b, -.1, .45), q(b, h * .8, .38), q(a, h * .8, .38)], col, w.n); T("LEAF", [q(a, h * .8, .38), q(b, h * .8, .38), q(b, h, -.1), q(a, h, -.1)], col, UP); T("LEAF", [q(a, h, -.1), q(b, h, -.1), q(b, h * .7, -.45), q(a, h * .7, -.45)], col, UP)
        for u, o in ((a, -w.u), (b, w.u)): T("LEAF", [q(u, -.1, .45), q(u, h * .8, .38), q(u, h, -.1), q(u, h * .7, -.45), q(u, -.1, -.45)], mul(col, .85), o)
    solid(w, u0, u1, dem(*w.xz(u0, d)), dem(*w.xz(u0, d)) + .6, d - .45, d + .45, "PROP")


def colliders():
    """Solid volumes of the three namesakes. The corner entry, the theatre entrance and the bar's recess stay open to walk into."""
    a, b = S_REC; D_ = SW_.L; solid(SN, 0, a, Y_SKIRT, S_EAVE, -D_, 0); solid(SN, a, b, Y_SKIRT, S_EAVE, -D_, -1.10); solid(SN, b, SN.L, Y_SKIRT, S_EAVE, -D_, 0); solid(SN, 3.0, SN.L - 3.0, S_EAVE, FS + 4.6, -D_, 0)
    k = math.atan2(S_APEX - S_EAVE, S_MID); c, s = math.cos(k), math.sin(k); wd = math.hypot(S_MID + .55, (S_APEX - S_EAVE) * (S_MID + .55) / S_MID)
    for e in (-1, 1):
        ax = SN.u * c + UP * s * -e; up = np.cross(SN.n, ax); up = up if up[1] > 0 else -up; mid = SN.p(S_MID + e * (S_MID + .55) / 2, (S_APEX + S_EAVE) / 2 + S_FASC - .05, -D_ / 2 + .2); mark("FLOOR", mid - up * .15, np.c_[ax, up, np.cross(ax, up)], (wd, .30, D_ + 1.2))
    e0, e1 = Q_ENT; d = QN.xz(0)[1] - QF.xz(0)[1]; solid(QF, 0, e0, Y_SKIRT, Q_TOP, d, .14); solid(QF, e0, e1, Y_SKIRT, Q_TOP, d, -.80); solid(QF, e0, e1, FQ + 2.62, Q_TOP, -.80, 0); solid(QF, Q_RED[0], e1, Y_SKIRT, FQ + 2.62, -.80, -.14); solid(QF, e1, QF.L, Y_SKIRT, Q_TOP, d, .12)
    solid(BF, 0, BF.L, Y_SKIRT, B_TOP, BRE.xz(0)[1] - BF.xz(0)[1], 0); mark("BOX", (734.3, (Y_SKIRT + FB + 3.95) / 2, -189.0), None, (13.9, FB + 3.95 - Y_SKIRT, 9.1)); mark("BOX", (730.05, (Y_SKIRT + FB + 2.8) / 2, -181.8), None, (4.7, FB + 2.8 - Y_SKIRT, 3.7))
    a, b = 13.62, 15.0; D_ = HW.L; solid(HN, 0, a, Y_SKIRT, H_TOP, -D_, 0); solid(HN, a, b, Y_SKIRT, H_TOP, -D_, -1.5); solid(HN, a, b, H_BELT - .55, H_TOP, -1.5, 0); solid(HN, b, HN.L, Y_SKIRT, H_TOP, -D_, 0)
    for w, u0, u1, d1, f in ((SN, *S_REC, -1.10, FS), (QF, *Q_ENT, -.80, FQ), (HN, a, b, -1.5, FH + .42 * (1 - 14.3 / HN.L) + .02)): solid(w, u0, u1, f - .30, f, d1, .05, "FLOOR")


def build():
    build_space_room(); build_quarterworld(); build_sapphire(); build_retail(); build_mixed(); build_court(); build_site(); colliders(); clean(); return check_geometry()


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


FONTS = {"heavy": ["Arial Black.ttf", "Arial Bold.ttf", "DejaVuSans-Bold.ttf", "ariblk.ttf"], "sans": ["Arial Bold.ttf", "DejaVuSans-Bold.ttf", "arialbd.ttf"], "letter": ["Arial Narrow Bold.ttf", "Arial Bold.ttf", "DejaVuSans-Bold.ttf", "arialbd.ttf"],
         "slant": ["Trebuchet MS Bold Italic.ttf", "Arial Bold Italic.ttf", "DejaVuSans-Bold.ttf", "trebucbi.ttf"], "script": ["Brush Script.ttf", ("SnellRoundhand.ttc", 2), "DejaVuSans-Bold.ttf", "BRUSHSCI.TTF"], "chalk": ["Chalkduster.ttf", "Arial Bold.ttf", "DejaVuSans-Bold.ttf", "arialbd.ttf"]}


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


def tube_glow(s, m, col, em=1.0, core=(255, 246, 236), glow=16):
    """A mask as a lit tube: soft halo, coloured glass, pale core."""
    P = np.pad(m, glow * 2); cut = (slice(glow * 2, -glow * 2),) * 2; g = np.clip(blur(P, glow)[cut] + .7 * blur(P, glow / 3)[cut], 0, 1)[..., None]; c = np.array(col, float) / 255
    s.M[:] = np.clip(s.M + c * g * .75 * em, 0, 1); s.A[:] = np.clip(s.A + c * g * .35, 0, 1); s.paint(m, col, em, .9); s.paint(np.clip((blur(P, 1.6)[cut] - .80) * 5, 0, 1), core, em)


def neon(s, f, body, x, y, w, h, col, em=1.0, core=(255, 246, 236), glow=16):
    tube_glow(s, s.text(f, body, x, y, w, h), col, em, core, glow)


def stroke(s, pts, w):
    """Mask of a polyline."""
    yy, xx = np.mgrid[0:s.ht, 0:s.w] + .5; d = np.full((s.ht, s.w), 1e9)
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]): L2 = max((x1 - x0) ** 2 + (y1 - y0) ** 2, 1e-6); t = np.clip(((xx - x0) * (x1 - x0) + (yy - y0) * (y1 - y0)) / L2, 0, 1); d = np.minimum(d, np.hypot(xx - x0 - t * (x1 - x0), yy - y0 - t * (y1 - y0)))
    return np.clip(w / 2 + .5 - d, 0, 1)


def grow(m, r):
    """Mask widened by about r pixels."""
    P = np.pad(m, 4 * int(r + 1)); k = 4 * int(r + 1); return np.clip(blur(P, r)[k:-k, k:-k] * 5 - .15, 0, 1)


STICK = [(232, 230, 222), (26, 26, 28), (196, 40, 36), (232, 190, 50), (44, 92, 160), (60, 140, 96), (226, 120, 50), (140, 150, 156), (236, 236, 230), (90, 200, 200)]
GAME = [(70, 190, 255), (255, 70, 90), (120, 255, 130), (255, 190, 50), (230, 90, 255), (60, 240, 220), (255, 130, 50), (150, 150, 255)]

# ------------------------------------------------------------------------------------------------ signage sheet
# QuarterWorld's squared, broken-stroke alphabet on a unit cell
TECH = {"Q": [[(0, .55), (0, 0), (1, 0), (1, 1), (0, 1), (0, .74)], [(.55, .78), (.95, 1.22)]], "U": [[(0, 0), (0, 1), (1, 1), (1, 0)]], "A": [[(0, 1), (0, .30), (.35, 0), (1, 0), (1, 1)], [(.24, .60), (1, .60)]], "R": [[(0, 1), (0, 0), (1, 0), (1, .55), (.25, .55)], [(.5, .55), (1, 1)]],
        "T": [[(0, 0), (1.1, 0)], [(.5, .12), (.5, 1)]], "E": [[(1, 0), (0, 0), (0, .38)], [(0, .55), (0, 1), (1, 1)], [(.2, .5), (.9, .5)]], "W": [[(0, 0), (0, 1), (1.3, 1), (1.3, 0)], [(.65, .30), (.65, 1)]], "O": [[(0, .2), (0, 1), (1, 1), (1, 0), (0, 0)]], "L": [[(0, 0), (0, .80)], [(.1, 1), (1, 1)]], "D": [[(0, .2), (0, 1), (1, 1), (1, .35), (.62, 0), (0, 0)]]}


def tech(s, word, x, y, w, h, t):
    """Mask of a word in that alphabet."""
    n = sum(1.85 if c == "W" else 1.50 for c in word) - .50; k = w / n; m = np.zeros((s.ht, s.w)); p = 0.0
    for c in word:
        for q in TECH[c]: m = np.maximum(m, stroke(s, [(x + (p + a) * k + (1 - b) * h * .10, y + b * h) for a, b in q], t))
        p += 1.85 if c == "W" else 1.50
    return m


def space_name(s, x, y, w, h):
    """'Space Room' with its daggered capitals."""
    m = s.text("slant", "pace", x + w * .17, y + h * .30, w * .30, h * .48, fit=False); m = np.maximum(m, s.text("slant", "oom", x + w * .69, y + h * .30, w * .31, h * .40, fit=False)); P = lambda *q: [(x + a * w, y + b * h) for a, b in q]
    S_ = [P((.04, .10), (.20, .02), (.19, .15), (.10, .21), (.185, .52), (.0, .86), (.115, .52), (.03, .24)), P((.20, .62), (.235, .62), (.215, 1.0), (.19, .74))]; R_ = [P((.52, .06), (.70, .02), (.71, .24), (.62, .46), (.73, .92), (.575, .50), (.555, .84), (.53, .40)), P((.575, .17), (.60, .36), (.665, .17))]
    return np.maximum(m, np.maximum(fill((s.ht, s.w), S_), np.clip(fill((s.ht, s.w), R_[:1]) - fill((s.ht, s.w), R_[1:]), 0, 1)))


def letterboard(s, reg, lines):
    """Ribbed yellow changeable-letter board with its tracks."""
    s.use(reg, (250, 232, 116), .86); w, h = s.w, s.ht; xx = np.mgrid[0:h, 0:w][1]; rib = .5 + .5 * np.cos(xx / 11.0 * 2 * math.pi); glow = .84 + .16 * np.sin(xx / w * 4 * math.pi) ** 2; s.A[:] *= (.93 + .07 * rib)[..., None]; s.M[:] *= ((.86 + .14 * rib) * glow)[..., None]; n = 5
    for i in range(n + 1): s.rect(0, i * (h - 6) / n, w, 5, (176, 158, 80), .5)
    for i, t in enumerate(lines):
        if t: L = min(w - 40, 25.5 * len(t)); s.paint(s.text("letter", t, (w - L) / 2, 10 + i * (h - 6) / n, L, (h - 6) / n - 17, fit=False), (24, 20, 20), .02, .8)


def tex_signage():
    s = Sheet(SREG); g = np.random.default_rng(4811)
    # name panel: white fluted sheet lit by standing tubes, blue letters with a pale keyline
    s.use("QWNAME", (236, 240, 242), .66); w, h = s.w, s.ht; yy, xx = np.mgrid[0:h, 0:w]; rib = .5 + .5 * np.cos(xx / 16.0 * 2 * math.pi); s.A[:] *= (.86 + .14 * rib)[..., None]; s.M[:] *= (.70 + .30 * rib)[..., None]; s.H[:] = rib
    for i in range(26): x = 20 + i * 39.4; s.M[:] = np.clip(s.M + np.exp(-((xx - x) / 9.0) ** 2)[..., None] * np.array([(.30, .34, .36), (.36, .22, .26), (.26, .36, .30)][i % 3]), 0, 1)
    m = tech(s, "QUARTERWORLD", 42, 92, 926, 140, 15); s.paint(grow(m, 3.5), (226, 222, 206), .80); s.paint(m, (18, 112, 178), .52, .9); s.paint(np.clip(m * (np.sin(xx / 90. + yy / 60.) > .2), 0, 1), (24, 134, 200), .62, .9); s.R[:] = .3
    for k, t in (("LB1", ("PLAY MORE", "PINBALL", "PORTLAND", "", "ALL AGES")), ("LB2", ("0.25¢ GAME", "", "WEDNESDAYS", "ARE HERE", "")), ("LB3", ("NEW & CLASSIC", "ARCADE", "NEW GAMES", "NEW LAYOUT", "")), ("LB4", ("ALL AGES TILL 8PM", "TESLA COIL SHOW", "SU & TU 4/9 PM", "", ""))): letterboard(s, k, t)
    # Baoser: green dragon with horns and a bun in its teeth
    s.use("BAOSER", (30, 30, 34), .10); w, h = s.w, s.ht; P = lambda *q: [(384 + a * 300, 190 + b * 300) for a, b in q]; F_ = lambda q: fill((h, w), [q]); cr = (244, 226, 186)
    for a in (-1, 1): s.paint(F_(P((a * .42, -.20), (a * .62, -.48), (a * .74, -.58), (a * .80, -.34), (a * .66, -.10))), cr, .42); [s.paint(F_(P((a * .74, -.02 + .05 * i), (a * (1.06 - .04 * i), -.12 + .10 * i), (a * .76, .05 + .05 * i))), (240, 240, 232), .42) for i in range(4)]
    s.ball(384, 196, 236, 104, (126, 178, 52), .45, .05, .8); s.ball(384, 250, 220, 78, (232, 206, 96), .45, .05, .8); [s.ball(384 + a * 190, 292, 86, 42, (226, 146, 66), .45, .1, .8) for a in (-1, 1)]; s.ball(384, 218, 48, 30, (236, 196, 110), .45, .1, .8)
    s.paint(F_(P((-.16, -.28), (-.12, -.54), (-.02, -.46), (.06, -.60), (.10, -.46), (.28, -.50), (.14, -.34), (.10, -.20))), (222, 84, 40), .5)
    for a in (-1, 1): s.paint(stroke(s, P((a * .62, -.10), (a * .40, -.20), (a * .18, -.10)), 16), (206, 70, 40), .45); s.paint(stroke(s, P((a * .52, .00), (a * .36, -.05), (a * .22, .02)), 6), (40, 70, 26), .1)
    for i in range(13): x = -.60 + i * .10; s.paint(F_(P((x, .20), (x + .08, .20), (x + .04, .32))), (250, 248, 236), .5)
    m = s.text("heavy", "BAOSER", 196, 286, 376, 84, fit=False); s.paint(grow(m, 4), (250, 216, 140), .5); s.paint(m, (226, 78, 36), .62)
    # Space Room: two halves of a creased board; grey saucer badge with daggered lettering
    s.use("SRCAB", (34, 36, 50), .03); w, h = s.w, s.ht; P = lambda *q: [(512 + a * 512, 190 + b * 190) for a, b in q]; dome = [(.24 * math.cos(t), -.34 - .36 * math.sin(t)) for t in np.linspace(0, math.pi, 15)]; hull = [(-.92, .14), (-.52, .46), (.0, .52), (.52, .46), (.92, .14), (.60, -.10), (.27, -.28)] + dome + [(-.27, -.28), (-.60, -.10)]; m = fill((h, w), [P(*hull)])
    s.paint(grow(m, 5), (236, 238, 240), .50); s.paint(m, (140, 144, 150), .30); m = space_name(s, 224, 142, 590, 124); s.paint(grow(m, 6), (24, 40, 40), .12); s.paint(grow(m, 2.5), (106, 214, 62), .86); s.paint(m, (238, 240, 244), .92); s.paint(s.text("heavy", "Portland, OR.", 384, 318, 256, 42), (116, 226, 70), .9); s.R[:] = .35
    s.use("SRLOW", (30, 32, 44), .03); m = space_name(s, 70, 22, 884, 180); s.paint(grow(m, 4), (106, 214, 62), .88); s.paint(m, (240, 242, 246), .95); s.R[:] = .35
    # gilt script on the Sapphire's plate glass
    s.use("SAPWIN", (34, 20, 20), .08); w, h = s.w, s.ht; yy, xx = np.mgrid[0:h, 0:w]; s.M[:] += (np.array([.30, .13, .06]) * np.exp(-((xx - 420) ** 2 + (yy - 330) ** 2) / 50000.)[..., None]); s.A[:] = np.clip(s.A + s.M * .5, 0, 1)
    for i in range(12): x, y = int(g.integers(30, 740)), int(g.integers(280, 430)); s.ball(x, y, 9, 9, (255, 196, 110), .8, 0, .9)
    gold = (232, 214, 130); m = s.text("script", "Sapphire", 128, 110, 560, 200); s.paint(grow(m, 3), (30, 44, 30), .05); s.paint(m, gold, .62); s.paint(s.text("heavy", "THE", 60, 118, 124, 44), gold, .55); s.paint(s.text("heavy", "HOTEL", 470, 300, 220, 50), gold, .55); s.paint(fill((h, w), [[(20, 262), (150, 276), (440, 284), (440, 300), (120, 300), (40, 284)]]), gold, .55)
    # small signs
    s.use("OPEN", (22, 20, 24), .04); tube_glow(s, np.clip(s.disc(128, 80, 118, 70) - s.disc(128, 80, 109, 61), 0, 1), (70, 120, 255), .9, (200, 225, 255), 8); neon(s, "sans", "OPEN", 42, 48, 172, 64, (255, 50, 34), 1.0, (255, 200, 170), 8)
    s.use("LOTTO", (246, 246, 244), .55); s.rect(36, 26, 88, 96, (206, 28, 44), .6); s.paint(stroke(s, [(62, 52), (80, 92), (84, 44), (96, 92)], 9), (250, 250, 250), .7); s.paint(s.text("heavy", "OREGON", 14, 136, 132, 28, fit=False), (22, 22, 24)); s.paint(s.text("heavy", "LOTTERY", 20, 176, 120, 20, fit=False), (22, 22, 24))
    s.use("COMET", (58, 70, 70)); w, h = s.w, s.ht; yy, xx = np.mgrid[0:h, 0:w]; n = noise(h, w, .5, 4, 1.1, 1, seed=8); t = np.clip((xx - 30) / 700., 0, 1); hw = 34 * np.sqrt(np.clip((xx - 18) / 60., 0, 1)) * (1 - t) ** .8 + 2; f = np.clip(1 - np.abs(yy - 48) / np.maximum(hw, 1), 0, 1) * np.clip(.5 + n, 0, 1.2); s.rect(6, 6, w - 12, h - 12, (26, 26, 30)); s.A[:] = np.clip(s.A * (1 - f[..., None]) + f[..., None] * np.stack([f * 0 + 1, .45 + .5 * f * (1 - t), .08 + .35 * f * (1 - t) ** 2], -1), 0, 1); s.M[:] = s.A * f[..., None] * .22
    s.use("CASE", (52, 30, 34), .10); w, h = s.w, s.ht; [s.rect(x, y, a, b, c, .42) for x, y, a, b, c in ((14, 14, 84, 110, (38, 40, 42)), (14, 14, 84, 20, (226, 120, 40)), (14, 136, 84, 24, (226, 120, 40)), (14, 166, 84, 140, (30, 30, 34)), (108, 14, 76, 100, (222, 150, 60)), (108, 122, 76, 110, (214, 158, 70)), (196, 74, 64, 64, (20, 20, 24)), (270, 14, 228, 170, (30, 150, 140)), (270, 190, 130, 110, (90, 160, 240)), (410, 190, 88, 110, (24, 60, 54)), (120, 244, 120, 56, (180, 50, 30)))]
    s.ball(360, 96, 30, 38, (226, 150, 90), .5); s.ball(430, 110, 26, 34, (232, 190, 130), .5); [s.ball(300 + i * 34, 160, 10, 20, GAME[i % 8], .5) for i in range(6)]; s.rect(326, 110, 110, 46, (244, 240, 226), .5); s.paint(s.text("letter", "GIFT CARDS", 334, 114, 94, 18), (40, 40, 40)); s.paint(s.text("letter", "AVAILABLE", 336, 134, 90, 16), (40, 40, 40)); s.ball(180, 272, 34, 20, (250, 190, 40), .7); s.rect(270, 280, 130, 20, (190, 110, 50), .5); [s.rect(290 + i * 30, 240, 18, 10, (230, 160, 50), .5) for i in range(3)]; s.paint(s.text("letter", "QUARTERWORLD", 196, 144, 66, 14), (240, 240, 240), .3); [s.rect(20, 48 + i * 14, int(g.integers(40, 72)), 4, (220, 220, 214), .3) for i in range(5)]; [s.rect(114, 24 + i * 12, int(g.integers(40, 64)), 4, (60, 40, 20), .3) for i in range(16)]; s.ball(56, 236, 26, 34, (230, 230, 230), .4, 0, .8)
    s.use("ATM", (118, 122, 124), .05); s.rect(4, 6, 120, 30, (60, 90, 230), .9); s.paint(s.text("heavy", "ATM", 58, 10, 56, 22), (250, 250, 255), 1.0); s.rect(14, 52, 58, 50, (196, 216, 236), .85); s.rect(82, 56, 34, 18, (40, 42, 44), .1); s.rect(84, 82, 30, 10, (60, 240, 110), .9); s.rect(14, 118, 46, 30, (50, 52, 54), .1); [s.rect(18 + i % 4 * 10, 122 + i // 4 * 8, 7, 5, (200, 200, 200), .1) for i in range(12)]; s.rect(70, 120, 46, 14, (26, 26, 28)); s.rect(20, 170, 88, 30, (90, 94, 96), .05); s.rect(30, 212, 68, 12, (30, 30, 32))
    s.use("PV", (22, 30, 56)); w, h = s.w, s.ht; [s.rect(x, 0, 3, h, (150, 156, 164)) for x in np.linspace(0, w - 3, 6)]; [s.rect(x, 0, 1, h, (60, 72, 104)) for x in range(0, w, 13)]; [s.rect(0, y, w, 1, (60, 72, 104)) for y in range(0, h, 26)]; s.rect(0, 0, w, 4, (150, 156, 164)); s.rect(0, h - 4, w, 4, (150, 156, 164)); s.R[:] = .16
    s.use("VENT", (150, 152, 150)); [(s.rect(8, y, 240, 8, (196, 198, 198), 0, .9), s.rect(8, y + 8, 240, 9, (44, 46, 50), 0, .1)) for y in range(8, 244, 17)]; s.use("GRILLE", (30, 30, 34)); [s.rect(0, y, 256, 6, (90, 92, 96), 0, .8) for y in range(0, 256, 16)]
    for k, t, bg, c in (("N4800", "4800", (40, 36, 52), (196, 196, 206)), ("N4811", "4811", (56, 56, 62), (226, 226, 222)), ("N5008", "5008", (46, 42, 46), (226, 196, 110)), ("N4917", "4917", (150, 84, 58), (236, 234, 226)), ("N4929", "4929", (112, 58, 52), (240, 226, 190))): s.use(k, bg, .05); s.paint(s.text("sans", t, 16, 7, 96, 34, .08), c, .35)
    s.use("QDOOR", (26, 24, 34), .10)
    for i in range(4): x = 128 * i; s.rect(x + 16, 30, 96, 150, (34, 36, 40), .18); s.rect(x + 16, 30, 96, 22, (232, 124, 44), .5); s.ball(x + 64, 118, 26, 36, (228, 228, 228), .4, 0, .8); s.rect(x + 16, 182, 96, 16, (232, 124, 44), .5); s.rect(x + 20, 226, 88, 80, (244, 244, 238), .45); s.rect(x + 20, 226, 88, 20, (60, 130, 90), .5); [s.rect(x + 28, 256 + 10 * j, int(g.integers(50, 74)), 4, (70, 70, 70), .1) for j in range(4)]; s.rect(x + 22, 330, 60, 26, (244, 244, 240), .5); s.paint(s.text("sans", ("EXIT", "MINORS OK", "EXIT", "PUSH")[i], x + 26, 335, 52, 16), (200, 30, 40), .5)
    s.use("SDOOR", (40, 18, 18), .30); w, h = s.w, s.ht; yy, xx = np.mgrid[0:h, 0:w]; s.M[:] *= (.5 + 1.1 * np.exp(-((xx - 128) ** 2 + (yy - 190) ** 2) / 16000.))[..., None]; tube_glow(s, stroke(s, [(128, 90), (186, 150), (128, 250), (70, 150), (128, 90)], 6), (60, 120, 255), .9, (210, 225, 255), 10); tube_glow(s, stroke(s, [(70, 150), (186, 150)], 5), (60, 120, 255), .9, (210, 225, 255), 6); s.paint(s.text("script", "eat drink kiss", 30, 300, 196, 60), gold, .8)
    s.use("NOPARK", (246, 246, 244)); s.rect(8, 8, 112, 4, (190, 30, 40)); s.paint(np.clip(s.disc(64, 74, 46) - s.disc(64, 74, 36), 0, 1), (200, 30, 40)); s.paint(s.text("heavy", "P", 42, 50, 44, 48), (24, 24, 26)); s.paint(stroke(s, [(34, 46), (94, 102)], 9), (200, 30, 40)); s.paint(s.text("sans", "NO PARKING", 12, 140, 104, 20), (200, 30, 40)); s.paint(s.text("sans", "ANY TIME", 24, 164, 80, 16), (200, 30, 40))
    s.use("METER", (136, 140, 142)); s.ball(64, 84, 52, 62, (150, 154, 156), 0, .2); s.ball(64, 60, 30, 26, (224, 228, 226), 0, .1); s.rect(30, 130, 68, 20, (226, 180, 40))
    s.use("ABOARD", (236, 236, 230), .05); s.rect(8, 8, 112, 176, (26, 28, 30)); s.ball(64, 44, 34, 26, (120, 176, 50), .2, 0, .8); [s.paint(s.text("chalk", t, 18, 82 + i * 24, 92, 18), c, .2) for i, (t, c) in enumerate((("RICE BOWL", (110, 220, 220)), ("VEGGIE BAO", (150, 230, 110)), ("PORK BAO", (250, 200, 90)), ("$5 TUES", (250, 130, 170))))]
    s.use("BLANKS", (214, 206, 186), .34); s.grain(.10, 5); [s.rect(x, 0, 6, s.ht, (120, 112, 100), .1) for x in (0, 254, 508, 762)]; s.use("AWARD", (244, 244, 238), .12); [s.rect(20, 24 + i * 18, int(g.integers(120, 210)), 7, (80, 80, 84), .05) for i in range(7)]; s.rect(0, 0, 256, 12, (40, 60, 110), .1)
    # disco speckle on the lobby ceiling
    s.use("SPECK", (120, 40, 150), .42); w, h = s.w, s.ht; yy, xx = np.mgrid[0:h, 0:w]; s.M[:] *= (.6 + .5 * np.cos(xx / w * 2 * math.pi) ** 2)[..., None]
    for _ in range(520): r, t = abs(g.normal(0, 130)), g.uniform(0, 6.283); s.ball(w / 2 + r * 1.35 * math.cos(t), h / 2 + r * math.sin(t), g.uniform(2, 4.5), g.uniform(2, 4.5), [(90, 110, 255), (255, 80, 210), (110, 255, 230), (255, 130, 130), (190, 120, 255)][int(g.integers(5))], .95, 0, .95)
    for n, i in SWATCH.items():
        c = {"white": (250, 250, 246), "warm": (255, 222, 168), "black": (14, 14, 16), "ice": (200, 232, 255), "amber": (255, 164, 70), "red": (255, 40, 34), "green": (64, 214, 60), "magenta": (255, 50, 190), "blue": (70, 90, 255), "yellow": (255, 202, 24), "pink": (255, 110, 150)}[n]; k = (slice(SW_Y, SW_Y + 64), slice(i * 64, i * 64 + 64)); s.a[k] = np.array(c) / 255; s.e[k] = np.array(c) / 255 * (0 if n == "black" else 1)
    return np.clip(s.a, .004, 1), normal_from(s.h, 2.5), np.dstack([np.ones((N, N)), s.r, np.zeros((N, N))]), np.clip(s.e, 0, 1)


# ------------------------------------------------------------------------------------------------ interior sheet
def bottles(s, g, x0, x1, y, hmax, em=.6):
    """One lit shelf of spirits."""
    s.rect(x0, y, x1 - x0, 5, (120, 76, 44), .5); x = x0 + 3
    while x < x1 - 10: q = int(g.integers(8, 14)); c = [(190, 120, 30), (230, 226, 210), (60, 120, 70), (150, 40, 30), (120, 70, 30), (90, 140, 190), (214, 160, 70)][int(g.integers(7))]; b = int(g.integers(hmax * .6, hmax)); s.rect(x, y - b, q, b, c, em, .7); s.rect(x + q * .3, y - b - 7, q * .4, 8, c, em * .8); s.rect(x + 1, y - b * .6, q - 2, b * .3, (236, 228, 206), em); x += q + 3


def machine(s, g, x, y, k, i):
    """Arcade machine seen square on, k pixels tall."""
    c = np.array(CABC[i % 8], float); d = GAME[i % 8]; w = k * .38; s.rect(x, y - k, w, k, c, .25, .8); s.rect(x + w * .06, y - k * .98, w * .88, k * .13, d, .95); s.rect(x + w * .2, y - k * .94, w * .6, k * .05, (255, 255, 250), 1.0); s.rect(x + w * .1, y - k * .80, w * .8, k * .28, (10, 12, 24), .2); s.rect(x + w * .14, y - k * .78, w * .72, k * .24, np.array(d) * .35, .9)
    for _ in range(9): s.rect(x + w * g.uniform(.16, .78), y - k * g.uniform(.57, .76), w * .07, k * .02, GAME[int(g.integers(8))], 1.0)
    s.rect(x - w * .03, y - k * .50, w * 1.06, k * .05, (40, 40, 46), .3); [s.ball(x + w * q, y - k * .485, k * .012, k * .012, GAME[j], .9, 0, .9) for j, q in enumerate((.3, .55, .68, .8))]; s.rect(x + w * .36, y - k * .30, w * .28, k * .12, (30, 30, 32), .2); [s.rect(x + w * q, y - k * .27, w * .05, k * .05, (255, 70, 40), .9) for q in (.43, .54)]


def tex_interior():
    s = Sheet(IREG); g = np.random.default_rng(1959); rows = SHEETS["HSQ_Interior"][1]
    for k, (h, hm, wm, _) in IBANDS.items():
        r = slice(*rows[k]); fine, mid = noise(h, N, hm, wm, .3, 4, seed=41 + h), noise(h, N, hm, wm, 1.3, .1, seed=42 + ord(k[1]))
        if k == "IFLOOR": x = np.mgrid[0:h, 0:N][0]; v = np.random.default_rng(3).random(64)[(x // 8) % 64]; a = np.array([.62, .46, .36]) * (.60 + .35 * v + .25 * mid)[..., None] * np.where(x % 8 == 0, .6, 1)[..., None]; e, ro = .24, .25
        elif k == "ICEIL": a = np.array([.30, .28, .34]) * (.8 + .4 * mid)[..., None]; e, ro = .25, .9
        elif k == "IWALL": a = np.dstack([.84 + .10 * mid] * 3) * np.linspace(1.05, .75, h)[:, None, None]; e, ro = .42, .8
        elif k == "LACQ": a = np.array([.64, .36, .19]) * (.62 + .76 * noise(h, N, hm * 14, wm * .6, 1.0, .5, seed=45))[..., None]; e, ro = .22, .2
        else: a = np.dstack([.90 + .06 * mid] * 3); e, ro = .16, .35
        s.a[r] = np.clip(a, 0, 1); s.e[r] = s.a[r] * e; s.r[r] = ro; s.h[r] = .5 + .3 * (fine - .5)
    # Space Room lounge: blacklight skyline mural over black booths, starburst lights
    s.use("LOUNGE", (34, 20, 60), .4); w, h = s.w, s.ht; n = noise(h, w, 3, 8, 1.3, .2, seed=61); sky = ramp(n * 1.2 - .1, (30, 16, 96), (110, 30, 190), (214, 60, 220), (70, 60, 230)); s.A[:] = sky; s.M[:] = sky * .80; s.rect(0, 0, w, 76, (18, 14, 34), .3)
    for _ in range(170): s.ball(g.uniform(0, w), g.uniform(4, 190), 1.6, 1.6, (255, 240, 220), .9, 0, 1)
    for cx in (210, 620, 900): [s.ball(cx + r * math.cos(t) * 1.5, 40 + r * .42 * math.sin(t), 2, 2, (255, 190, 90), 1.0, 0, 1) for t in np.arange(11) * 2 * math.pi / 11 for r in range(10, 84, 9)]
    s.ball(160, 124, 26, 26, (110, 200, 255), .9, .1, .7); s.ball(760, 110, 16, 16, (200, 255, 230), .9, .1, .7); s.line(420, 96, 560, 176, 12, (190, 255, 90), .9); s.line(880, 210, 1010, 100, 16, (255, 170, 60), .9)
    x = 0
    while x < w: q = int(g.integers(20, 46)); b = int(g.integers(30, 92)); s.rect(x, 236 - b, q, b, (18, 16, 44), .6); [s.rect(x + 3 + 7 * (i % (q // 8)), 240 - b + 9 * (i // (q // 8)), 3, 4, GAME[int(g.integers(8))], .9) for i in range(int(q // 8 * (b // 10)))]; x += q
    for i in range(0, w, 7): s.rect(i, 236, 5, 34, GAME[int(g.integers(8))], .55 * g.uniform(.5, 1))
    s.rect(0, 270, w, h - 270, (24, 18, 30), .25)
    for x in range(16, w, 168): s.rect(x, 262, 140, 96, (34, 30, 44), .36, .8); [s.ball(x + 14 + 16 * (i % 8), 282 + 20 * (i // 8), 2, 2, (110, 90, 150), .5, 0, .9) for i in range(24)]; s.rect(x + 20, 322, 116, 9, (170, 96, 52), .5)
    # its bar: blue and green glow, tap list, screens
    s.use("SRBAR", (20, 18, 44), .35); s.M[:] += np.array([.02, .07, .16]); w, h = s.w, s.ht; [bottles(s, g, 300, 720, y, 40, .7) for y in (150, 206, 262)]; [s.rect(300, y - 46, 420, 3, c, .95) for y, c in ((150, (60, 190, 255)), (206, (80, 255, 150)), (262, (190, 90, 255)))]
    s.rect(60, 60, 170, 100, (60, 190, 120), .9); s.rect(70, 110, 150, 44, (40, 130, 70), .8); s.rect(790, 60, 170, 100, (90, 130, 255), .9); s.rect(770, 190, 200, 110, (20, 26, 24), .3); [s.paint(s.text("chalk", t, 784, 198 + 25 * i, 170, 19), c, .8) for i, (t, c) in enumerate((("TAP LIST", (255, 220, 90)), ("SPACE RM IPA", (150, 255, 190)), ("CIDER", (255, 150, 190)), ("PILSNER", (170, 210, 255))))]; neon(s, "slant", "In Orbit Since 1959", 330, 24, 360, 56, (110, 255, 90), .95, (230, 255, 220), 10)
    s.rect(0, 310, w, 74, (60, 34, 30), .3); s.rect(0, 304, w, 9, (170, 100, 60), .5); [s.ball(x, 340, 26, 9, (150, 30, 40), .4, .1, .8) for x in range(60, 1000, 92)]; [s.ball(x, 30 + 8 * (x % 3), 12, 12, (255, 180, 90), 1.0, 0, 1) for x in (40, 250, 740, 1000)]
    # arcade hall and the view from the lobby into it
    for reg, k, n in (("ARCADE", 210, 12), ("QWHALL", 190, 7)):
        s.use(reg, (40, 22, 84), .5); w, h = s.w, s.ht; yy, xx = np.mgrid[0:h, 0:w]; nn = noise(h, w, 3, 3 * w / h, 1.3, .2, seed=70 + n); s.A[:] = ramp(.25 + .6 * xx / w + .4 * (nn - .5), (24, 40, 130), (70, 40, 190), (190, 40, 190), (120, 30, 130)) * (1.1 - .6 * yy / h)[..., None]; s.M[:] = s.A * .7
        for j in range(5): [s.ball(x, 40 + 14 * j + 16 * math.sin(x / 90. + j), 2, 2, (130, 150, 255) if j % 2 else (255, 220, 170), 1.0, 0, 1) for x in range(6, w, 17)]
        s.rect(0, 318, w, h - 318, (46, 26, 50), .4); [machine(s, g, 16 + i * (w - 24) / n, 330 + 10 * (i % 2), k * (.92 + .1 * (i % 3)), i + n) for i in range(n)]; [s.rect(16 + i * (w - 24) / n, 346, 60, 30, np.array(GAME[(i + n) % 8]) * .5, .4) for i in range(n)]
    # the Sapphire's back bar and red room: candlelight, gilt wall, paper lanterns
    s.use("SAPBAR", (70, 26, 20), .34); w, h = s.w, s.ht; yy, xx = np.mgrid[0:h, 0:w]; s.grain(.5, 91); s.M[:] = s.A * (.30 + .45 * np.exp(-((xx - 240) ** 2 + (yy - 120) ** 2) / 30000.) + .4 * np.exp(-((xx - 780) ** 2 + (yy - 140) ** 2) / 40000.))[..., None]; [bottles(s, g, 230, 800, y, 42, .62) for y in (116, 172, 228, 282)]; [s.rect(230, y - 46, 570, 2, (255, 170, 80), .8) for y in (116, 172, 228, 282)]
    for x in (222, 510, 800): s.rect(x, 50, 12, 250, (84, 44, 26), .4)
    s.ball(150, 110, 24, 20, (255, 226, 170), 1.0, 0, .95); s.ball(880, 200, 66, 40, (190, 30, 36), .8, .05, .8); [s.ball(830 + 20 * i, 206 + 10 * (i % 2), 5, 5, (255, 220, 170), .9, 0, 1) for i in range(6)]; s.rect(0, 306, w, 78, (58, 28, 20), .26); s.rect(0, 300, w, 9, (190, 110, 60), .6); [s.ball(x, 296, 7, 9, (255, 190, 90), 1.0, 0, .95) for x in range(40, 1000, 96)]; [s.ball(x, 350, 22, 30, (40, 24, 24), .2, 0, .7) for x in range(90, 1000, 120)]
    s.use("SAPRED", (120, 26, 26), .40); w, h = s.w, s.ht; yy, xx = np.mgrid[0:h, 0:w]; s.grain(.5, 92); s.A[:, :170] = ramp(noise(h, 170, 3, 1.4, 1, .5, seed=93), (110, 70, 20), (220, 170, 60), (250, 214, 110)); s.M[:] = s.A * (.24 + .5 * np.exp(-((xx - 230) ** 2 + (yy - 150) ** 2) / 24000.))[..., None]
    for x, c in ((110, (255, 200, 90)), (250, (255, 236, 200)), (350, (120, 120, 230)), (450, (255, 150, 70))): s.rect(x - 1, 0, 2, 50, (20, 14, 14)); s.ball(x, 82, 24, 34, c, 1.0, 0, .9)
    s.rect(320, 150, 130, 100, (150, 110, 50), .5); s.rect(330, 160, 110, 80, (70, 50, 50), .5); [(s.rect(x, 300, 110, 8, (120, 70, 44), .5), s.ball(x + 54, 292, 6, 8, (255, 196, 100), 1.0, 0, .95)) for x in (20, 190, 360)]; s.rect(0, 352, w, 32, (70, 40, 34), .3)
    # Baoser's counter, a small shop, papered vacancy
    s.use("BAOKIT", (150, 116, 84), .46); w, h = s.w, s.ht; s.rect(20, 30, 210, 96, (24, 60, 36), .7); [s.rect(30, 42 + 14 * i, int(g.integers(80, 180)), 6, (190, 255, 170), .9) for i in range(6)]; s.rect(260, 34, 110, 84, (40, 60, 130), .7); s.ball(315, 76, 28, 30, (240, 190, 70), .8); s.rect(390, 34, 100, 84, (160, 60, 40), .7); s.rect(0, 206, w, 12, (190, 120, 64), .6); s.rect(0, 218, w, 110, (70, 50, 42), .35); [s.rect(20 + i * 62, 232, 52, 84, (96, 70, 54), .35) for i in range(8)]; neon(s, "sans", "BAO", 120, 140, 110, 44, (255, 60, 50), .95, glow=8); [s.ball(290 + i * 36, 190, 15, 14, (244, 236, 216), .6) for i in range(5)]
    s.use("SHOP", (214, 204, 186), .50); w, h = s.w, s.ht; s.rect(0, 330, w, 54, (130, 100, 76), .3)
    for r in range(3): y = 120 + r * 76; s.rect(30, y, 200, 7, (150, 110, 74), .5); [s.rect(36 + 24 * i, y - q, 18, q, STICK[int(g.integers(10))], .5) for i, q in enumerate(g.integers(20, 52, 8))]
    s.rect(262, 70, 220, 5, (60, 60, 64), .4); [s.paint(fill((h, w), [[(276 + i * 26 + a * 30, 76 + b * 130) for a, b in ((-.5, .2), (-.15, 0), (.15, 0), (.5, .2), (.34, .4), (.30, 1), (-.30, 1), (-.34, .4))]]), STICK[(3 * i + 2) % 10], .5) for i in range(8)]; s.rect(270, 250, 190, 90, (160, 116, 80), .45); [s.rect(x, 16, 90, 7, (255, 246, 226), 1.0) for x in (70, 320)]; s.paint(fill((h, w), [[(390 + 30 * a, 196 + 30 * b) for a, b in ((-1, -.3), (-.4, -1), (.4, -1), (1, -.3), (.7, 1), (-.7, 1))]]), (226, 70, 130), .6)
    s.use("LEASE", (150, 172, 166), .16); w, h = s.w, s.ht; n = noise(h, w, 3, 4, .9, .8, seed=97); s.A[:] *= (.7 + .6 * n)[..., None]; s.M[:] = s.A * .12; [s.rect(x, 90, 112, 294, (196, 166, 120), .18) for x in (264, 388)]; s.rect(60, 120, 96, 150, (222, 168, 84), .24); s.ball(108, 152, 20, 20, (250, 240, 220), .2, 0, .9); s.paint(s.text("heavy", "LEASE", 72, 182, 72, 22), (60, 44, 20)); [s.rect(74, 214 + 12 * i, 66, 4, (90, 66, 30), .1) for i in range(4)]; s.rect(0, 0, w, 74, (52, 74, 62), .10)
    # machine fronts for the modelled cabinets: marquee, screen, deck and coin door from top to bottom
    s.use("CABS8")
    for i in range(8):
        x, h = i * 128, s.ht; c, d = np.array(CABC[i], float), np.array(GAME[i], float); s.rect(x, 0, 128, h, c, .22); s.rect(x, 0, 128, 69, d, .95); s.rect(x + 4, 4, 120, 61, d * .55, .95); s.paint(s.text("heavy", ("GALAXY", "TURBO", "MAZE", "BARREL", "BLOCKS", "INVADE", "FIGHT", "RALLY")[i], x + 12, 16, 104, 36), (255, 255, 245), 1.0); s.rect(x, 69, 128, 8, (20, 20, 22), .1)
        s.rect(x, 77, 128, 115, (14, 14, 18), .1); s.rect(x + 12, 84, 104, 100, d * .20, .9)
        for _ in range(26): s.rect(x + int(g.integers(16, 106)), int(g.integers(88, 176)), int(g.integers(4, 11)), int(g.integers(3, 9)), GAME[int(g.integers(8))], 1.0)
        s.rect(x + 20, 88, 50, 6, (255, 255, 255), 1.0); s.rect(x, 192, 128, 38, c * .7 + 14, .2); s.ball(x + 32, 208, 8, 8, (230, 40, 40), .6, .3); [s.ball(x + 66 + 18 * (j % 3), 204 + 12 * (j // 3), 5, 5, GAME[(i + j) % 8], .9, .2, .9) for j in range(6)]
        s.rect(x + 8, 246, 112, 130, c * .8, .14); s.paint(fill((s.ht, s.w), [[(x + 10, 372), (x + 60, 250), (x + 116, 300), (x + 90, 374)]]), d * .7, .25); s.rect(x + 40, 300, 48, 60, (30, 30, 34), .1); [s.rect(x + q, 314, 9, 16, (255, 70, 40), .95) for q in (50, 69)]
    # flats at dusk: blinds, curtains, a lamp
    for reg, tint, e in (("APTA", (120, 136, 156), .10), ("APTB", (226, 190, 136), .50), ("APTC", (40, 50, 62), .12)):
        s.use(reg, tint, e); w, h = s.w, s.ht; yy, xx = np.mgrid[0:h, 0:w]
        if reg == "APTA": [(s.rect(0, y, w, 6, (224, 226, 224), .12, .8), s.rect(0, y + 6, w, 3, (130, 136, 144), .05, .2)) for y in range(0, 190, 9)]; s.A[190:] = ramp(noise(h - 190, w, 1, 1, 1, .5, seed=98), (70, 84, 98), (128, 146, 160)); s.M[190:] = s.A[190:] * .14
        elif reg == "APTB": f = .5 + .5 * np.sin(xx / 5. + np.sin(xx / 21.)); s.A[:] *= (.85 + .18 * f)[..., None]; s.M[:] *= ((.7 + .4 * f) * (.6 + .6 * np.exp(-((xx - 90) ** 2 + (yy - 250) ** 2) / 12000.)))[..., None]; s.ball(96, 262, 24, 20, (255, 230, 180), 1.0, 0, .95); s.rect(92, 282, 8, 100, (100, 74, 50), .3)
        else: s.A[:] = ramp(.2 + .8 * noise(h, w, 1, .5, 1.1, 1, seed=99) * (1 - .5 * yy / h), (26, 32, 40), (70, 88, 104), (150, 176, 196)); s.M[:] = s.A * .06 + np.array([.05, .03, .015]) * (yy / h)[..., None]
        s.R[:] = .12
    return np.clip(s.a, .004, 1), normal_from(s.h, 1.6), np.dstack([np.ones((N, N)), s.r, np.zeros((N, N))]), np.clip(s.e, 0, 1)


# ------------------------------------------------------------------------------------------------ the painted walls
def ramp(t, *cols):
    """Blend through sRGB byte colours with t in 0..1."""
    C = np.array(cols, float) / 255; t = np.clip(t, 0, 1) * (len(C) - 1); i = np.minimum(t.astype(int), len(C) - 2); f = (t - i)[..., None]; return C[i] * (1 - f) + C[i + 1] * f


class Mural:
    """One whole wall, 4096 x 512, painted in metres: X along the wall from its left end, Y above the floor."""
    def __init__(s, L, y0, y1, seed):
        s.L = L; s.X = np.broadcast_to((np.arange(2 * N) + .5) / (2 * N) * L, (512, 2 * N)); s.Y = np.broadcast_to((y1 - (np.arange(512) + .5) / 512 * (y1 - y0))[:, None], (512, 2 * N)); s.hm = y1 - y0; s.seed = seed; s.A = np.zeros((512, 2 * N, 3)) + np.array([.055, .055, .085]); s.g = np.random.default_rng(seed)

    def n(s, beta=1.1, lo=.15, hi=12, k=0): return noise(512, 2 * N, s.hm, s.L, beta, lo, hi, s.seed + k)

    def mix(s, m, c): m = np.clip(m, 0, 1)[..., None]; s.A[:] = s.A * (1 - m) + (c if isinstance(c, np.ndarray) and c.ndim == 3 else np.array(c, float) / 255) * m

    def add(s, m, c): s.A[:] = s.A + np.clip(m, 0, 1)[..., None] * np.array(c, float) / 255

    def cloud(s, x, y, sx, sy, c, k, gain=1.0, cut=.42): s.add(np.exp(-((s.X - x) / sx) ** 2 - ((s.Y - y) / sy) ** 2) * np.clip((s.n(1.2, .25, 14, k) - cut) * 3.2, 0, 1) * gain, c)

    def planet(s, x, y, r, a, b, k, band=0.0, lit=(-.5, .5)):
        u, v = (s.X - x) / r, (s.Y - y) / r; d = np.hypot(u, v); z = np.sqrt(np.clip(1 - d * d, 0, 1)); t = s.n(.9, 2, 30, k) + band * np.sin(v * 9 + 2 * u); L = np.clip(.12 + 1.0 * (.55 * z + lit[0] * u + lit[1] * v), .05, 1.15); s.add(np.exp(-np.clip(d - 1, 0, 9) * 7) * .22, a); s.mix((1 - d) * r * 110 + .5, ramp(t, b, a) * L[..., None])

    def star(s, x, y, r, c=(235, 240, 255), ring=0.0):
        u, v = s.X - x, s.Y - y; d = np.hypot(u, v); s.add(np.exp(-(d / (r * .45)) ** 2), c); s.add(np.exp(-np.abs(u) / .008) * np.exp(-np.abs(v) / r) * .9 + np.exp(-np.abs(v) / .010) * np.exp(-np.abs(u) / r) * .9, c)
        if ring: s.add(np.exp(-((d - ring) / .016) ** 2) * .55 + np.exp(-((d - ring * .8) / .05) ** 2) * .16, c)

    def dust(s, n):
        for _ in range(n): x, y, r = s.g.uniform(0, s.L), s.g.uniform(-.3, s.hm), s.g.choice((.010, .014, .024), p=(.6, .3, .1)); i, j = int(x / s.L * 2 * N), int((1 - (y - s.Y[-1, 0]) / s.hm) * 512); a, b = max(1, int(r / s.L * 2 * N)), max(1, int(r / s.hm * 512)); k = (slice(max(0, j - b), max(0, j + b)), slice(max(0, i - a), i + a)); s.A[k] = np.maximum(s.A[k], s.g.uniform(.45, 1.0))

    def rock(s, x, y, L, w, ang, k):
        """Tumbling grey wreck or asteroid: blunt lower end, splintered trail."""
        c, q = math.cos(ang), math.sin(ang); u, v = (s.X - x) * c + (s.Y - y) * q, -(s.X - x) * q + (s.Y - y) * c; n1, n2 = s.n(1.0, .6, 20, k), s.n(.6, 3, 40, k + 1); hw = w * np.clip(u / .22 + .55, 0, 1) ** .5 * (1 - .45 * np.clip(u / L, 0, 1)) * (.55 + .9 * n1); m = np.clip((hw - np.abs(v)) * 40, 0, 1) * np.clip((u + .22) * 30, 0, 1) * np.clip((L * (.6 + .8 * n1) - u) * 9, 0, 1); f = np.abs(np.sin(v * 30 + 7 * n1)) * .5 + .7 * n2; s.mix(m, ramp(f * (.75 + .5 * (v > 0)) * (1 - .35 * u / L), (18, 20, 26), (88, 94, 104), (176, 184, 194), (236, 240, 244)))

    def out(s):
        """Scored siding: upright 10 cm grooves above the sill line, long raked brick below it."""
        up = s.Y > 1.0; fx = (s.X / .10) % 1; gx = np.clip(1 - np.minimum(fx, 1 - fx) * .10 / .010, 0, 1); fy = (s.Y / .065) % 1; gy = np.clip(1 - np.minimum(fy, 1 - fy) * .065 / .012, 0, 1); rag = s.n(.5, 2, 40, 77); g = np.where(up, gx, gy); A = np.clip(s.A, 0, 1) * (1 - .45 * g[..., None]); h = np.where(up, 1 - gx, (1 - gy) * (.55 + .7 * rag)) * .7 + .15 * rag; return A, h


def tex_mural():
    a = Mural(18.0, S_LOW - FS, 5.20, 1959); P = a                 # Hawthorne front, from the patio end to the corner
    for q in ((3.6, 2.2, 2.4, .5, (20, 150, 110), 1, 1.3), (1.4, 2.0, 1.5, .5, (20, 120, 90), 2, 1.2), (5.2, 2.6, 1.6, .7, (24, 120, 100), 3, .9), (7.6, 3.7, 1.9, .8, (190, 36, 48), 4, 1.3), (12.6, 3.9, 1.6, .7, (200, 40, 40), 5, 1.2), (9.9, 2.6, 2.6, 2.0, (30, 40, 170), 6, 1.3), (12.8, 2.0, 3.0, 2.0, (70, 40, 170), 7, 1.1), (15.4, 2.2, 2.6, 2.2, (110, 50, 170), 8, 1.1), (15.6, 3.6, 1.6, .7, (190, 60, 90), 9, 1.0), (11.8, .5, 2.0, .6, (190, 50, 100), 10, 1.6), (14.6, .5, 2.0, .6, (200, 70, 110), 11, 1.7), (7.3, .6, 1.5, .6, (50, 60, 170), 12, 1.1), (17.6, 1.2, .5, 2.4, (230, 210, 250), 13, 1.2), (17.3, 3.2, .8, 1.2, (120, 60, 190), 14, 1.2)): P.cloud(*q)
    P.dust(620); P.planet(4.55, 3.35, .46, (196, 74, 40), (60, 20, 16), 20, 0, (0, -.7)); P.planet(3.35, 2.42, .16, (214, 120, 70), (120, 50, 30), 21); P.planet(9.95, 3.02, .72, (120, 160, 226), (30, 50, 150), 22); P.planet(9.35, .52, .40, (226, 110, 100), (120, 30, 50), 23); P.planet(16.3, 2.95, .34, (180, 190, 206), (70, 80, 100), 24, .2); P.planet(13.9, .84, .17, (160, 200, 240), (60, 90, 170), 25); P.planet(.5, 1.5, .16, (120, 130, 100), (40, 50, 40), 26)
    P.rock(11.55, 2.55, 2.6, .62, .74, 30); P.rock(13.9, 3.35, 1.7, .42, .78, 32)
    for x, y, r, k in ((5.25, 3.15, .22, .20), (4.9, 2.10, .20, .20), (4.15, 2.75, .15, .0), (10.35, 4.05, .2, .17), (9.4, 2.15, .24, 0), (14.2, 2.45, .22, .16), (12.1, .55, .2, .22), (7.5, .75, .28, 0), (8.0, .42, .2, 0), (10.35, .50, .2, .22), (15.2, 2.9, .12, 0), (15.9, 3.9, .16, .18), (17.6, .9, .4, 0), (1.9, 1.7, .1, .16)): P.star(x, y, r, ring=k)
    b = Mural(18.7, S_LOW - FS, 3.70, 4800); P = b                 # 48th Avenue side, from the corner south
    fire = np.clip(1 - np.abs(P.X - 1.2) / 1.5, 0, 1) ** .6; w1, w2 = P.n(1.3, .25, 8, 40), P.n(1.3, .25, 8, 41); fil = np.exp(-np.abs(np.sin(P.X * 5 + 9 * w1 + P.Y * 1.3)) * 5) + .7 * np.exp(-np.abs(np.sin(P.X * 7 - 8 * w2)) * 6); P.add(fire * (.25 + .7 * fil) * np.clip(1.25 - P.Y / 3.2, .2, 1), (236, 120, 50)); P.add(fire * fil * .6, (150, 120, 110)); P.cloud(1.9, .6, .9, .9, (250, 170, 70), 42, 1.4); P.cloud(.5, 1.6, .5, 1.6, (220, 200, 250), 43, 1.3); P.cloud(2.2, 2.6, .5, 1.0, (150, 60, 40), 44, 1.4)
    for q in ((3.6, 2.9, 1.3, .6, (30, 90, 170), 45, 1.2), (6.0, 3.15, 1.0, .35, (60, 190, 70), 46, 1.9), (6.7, 3.3, .7, .3, (30, 150, 90), 47, 1.5), (8.2, 1.5, .75, .75, (240, 60, 60), 48, 1.9), (9.0, .7, 1.2, .5, (210, 40, 50), 49, 1.9), (8.6, 1.9, .5, .5, (236, 150, 160), 50, 1.6), (10.3, 1.0, .9, 1.3, (60, 140, 180), 51, 1.5), (2.9, .6, .4, .5, (200, 40, 50), 52, 1.4)): P.cloud(*q)
    P.dust(520); P.rock(3.05, 2.35, 1.5, .24, .72, 53); P.star(4.55, .62, .55); P.star(4.3, .55, .2); P.star(3.5, .5, .25); P.star(6.05, .62, .34, ring=.34); d = np.hypot(P.X - 6.05, P.Y - .62); P.add(np.exp(-((d - .40) / .07) ** 2) * .8, (236, 220, 120)); P.add(np.exp(-((d - .29) / .05) ** 2) * .7, (90, 170, 255)); P.planet(7.25, .70, .25, (222, 170, 110), (120, 70, 40), 54, .25)
    u, v = (P.X - 6.25) * .985 + (P.Y - 2.68) * .17, -(P.X - 6.25) * .17 + (P.Y - 2.68) * .985; e = np.hypot(u / .92, v / .17); ring = np.clip((1 - e) * 20, 0, 1) * np.clip((e - .70) * 22, 0, 1); rc = ramp(.3 + .6 * P.n(.5, 3, 40, 55), (26, 120, 90), (110, 214, 170)); P.mix(ring * (v > 0), rc); P.planet(6.25, 2.68, .46, (170, 190, 184), (44, 60, 60), 56, .15); P.mix(ring * (v <= 0), rc)
    P.planet(9.0, 1.86, .36, (214, 190, 206), (130, 90, 130), 57, .35); P.planet(9.85, 3.15, .27, (150, 110, 84), (50, 36, 34), 58); P.star(8.55, 2.35, .2); P.star(6.9, 3.15, .15, ring=.16)
    for k in range(9): r = .9 + .22 * k; cx, cy = 10.9 + .05 * k, 3.5 - .10 * k; d = np.hypot((P.X - cx), (P.Y - cy) * 1.1) + .10 * (w1 - .5) * (k % 3); P.add(np.exp(-((d - r) / .022) ** 2) * .8 * np.clip((10.95 - P.X) * 3, 0, 1) * np.clip((P.X - 7.8) * 2, 0, 1) * np.clip((P.Y - .9) * 2, 0, 1), (196, 206, 226))            # smoke arcs
    cx, cy = 12.75, 1.30; dx, dy = P.X - cx, (P.Y - cy) * .82; r = np.hypot(dx, dy); th = np.arctan2(dy, dx); m = np.clip((P.X - 10.1 + .5 * w1) * 1.6, 0, 1) * np.clip((14.0 - P.X) * 3, 0, 1); sw = .5 + .5 * np.sin(11.5 * np.log(r + .22) * 1.5 - 2.0 * th + 5 * (w1 - .5)); P.mix(m * .96, ramp(sw ** 1.3 * (.72 + .6 * w2), (6, 10, 22), (16, 62, 96), (70, 158, 186), (226, 240, 246)) * (.55 + .5 * np.exp(-r / 1.4))[..., None])
    for x, y, a_, b_ in ((12.75, 1.30, .17, .24), (11.9, 2.9, .13, .2), (13.45, 1.2, .10, .18), (11.35, 3.0, .10, .22)): P.mix((1 - np.hypot((P.X - x) / a_, (P.Y - y) / b_)) * 12, (8, 8, 12))
    P.planet(13.1, 2.75, .15, (150, 90, 70), (60, 30, 26), 59); P.planet(15.35, 1.75, .30, (170, 176, 190), (60, 66, 80), 60); P.cloud(16.4, 1.2, 1.4, .8, (40, 60, 100), 61, .7); [P.star(x, y, .14, ring=.1 * (i % 2)) for i, (x, y) in enumerate(((14.6, 2.6), (17.6, 1.5), (16.8, .6), (14.4, .5)))]
    al, H = np.zeros((N, N, 3)), np.zeros((N, N))
    for i, mu in enumerate((a, b)):
        A, h = mu.out()
        for j in (0, 1): k = slice((2 * i + j) * 512, (2 * i + j + 1) * 512); al[k] = A[:, j * N:(j + 1) * N]; H[k] = h[:, j * N:(j + 1) * N]
    nr = np.vstack([normal_from(H[k * 512:(k + 1) * 512], 2.0) for k in range(4)]); ro = np.clip(.58 + .2 * (1 - H), .05, 1); return np.clip(al, .004, 1), nr, np.dstack([np.clip(.70 + .36 * blur(H, 2), .6, 1), ro, np.zeros((N, N))])


# ------------------------------------------------------------------------------------------------ siding, masonry and ground sheets
def trim_band(k, h, hm, wm):
    """albedo, height, roughness, metal for one trim band."""
    n = lambda b=1.0, lo=0, hi=1e9, s=0: noise(h, N, hm, wm, b, lo, hi, 100 + 17 * s + len(k) * 7 + ord(k[0])); fine, mid = n(.3, 20, s=1), n(1.2, .4, s=2); y, x = np.mgrid[0:h, 0:N]; one = np.ones((h, N)); g = np.random.default_rng(ord(k[0]) * 7 + len(k)); g3 = lambda a: np.dstack([a] * 3)
    X, Y = x / N * wm, y / h * hm
    if k == "LAP": t = Y / .128; i = t.astype(int); f = t - i; gr = noise(h, N, hm * 8, wm * .7, .9, 1, seed=72); sh = np.clip((f - .91) * 14, 0, 1); a = (.90 + .05 * g.random(12)[i % 12] + .10 * (gr - .5) + .06 * (mid - .5)) * (1 - .55 * sh); a *= 1 - .3 * ((x + 517 * i) % N < 3); return g3(a), f * (1 - sh), .62 + .1 * gr, 0
    if k == "GROOVE": f = (X / .10) % 1; j = np.clip(1 - np.minimum(f, 1 - f) * .10 / .008, 0, 1); a = (.88 + .10 * (mid - .5) + .05 * (fine - .5)) * (1 - .55 * j); return g3(a), 1 - j, .62 + .1 * mid, 0
    if k == "PANEL": jx, jy = np.minimum(x % 512, 512 - x % 512), np.minimum(y % h, h - y % h); j = np.maximum(np.clip(1 - (jx - 1) / 1.6, 0, 1), np.clip(1 - (jy - 1) / 1.6, 0, 1)); st = np.clip((noise(h, N, hm * 7, wm, 1.0, .8, seed=79) - .5) * 2, 0, 1); a = (.90 + .05 * (mid - .5) + .03 * (fine - .5) - .08 * st) * (1 - .45 * j); return g3(a), 1 - j + .06 * fine, .70 + .1 * mid, 0
    if k == "CORR": w = .5 + .5 * np.cos(X / .10 * 2 * math.pi); p = np.clip(w * 2.6 - .8, 0, 1); rust = np.clip((noise(h, N, hm * 8, wm, 1.0, 1, seed=73) - .74) * 5, 0, 1); a = (.72 + .24 * p) * (.95 + .08 * mid); return g3(a) * (1 - rust[..., None] * np.array([.10, .22, .34])), p, .46 + .2 * rust, .25
    if k == "SHAKE": r = (Y / .15).astype(int) % 8; f = (Y / .15) % 1; xs = X / .16 + .5 * (r % 2); c = xs.astype(int) % 40; fx = xs % 1; q = np.random.default_rng(5).random((8, 40))[r, c]; j = np.maximum(np.clip(1 - np.minimum(fx, 1 - fx) * 51 / 1.5, 0, 1), np.clip((f - .90) * 12, 0, 1)); a = (.70 + .26 * q + .20 * (fine - .5)) * (1 - .5 * j); return np.dstack([a, a * .98, a * .96]), f * (1 - j) + .2 * fine, .92 * one, 0
    if k == "STEEL": a = .90 + .14 * (mid - .3); return g3(a), .5 + .1 * fine, .46 + .16 * mid, .35
    if k == "METAL": a = .90 + .12 * mid; return g3(a), .5 * one, .30 + .18 * mid, .75
    if k == "PAINT": a = .92 + .08 * mid + .04 * (fine - .5); return g3(a), .5 + .1 * fine, .52 + .12 * mid, 0
    if k in ("WOOD", "GLULAM"):
        gr = noise(h, N, hm * 14, wm * .6, 1.0, .5, seed=61 + len(k)); a = .70 + .50 * gr
        if k == "GLULAM": f = (Y / .05) % 1; a = a * (1 - .30 * np.clip(1 - np.minimum(f, 1 - f) * 16 / 1.3, 0, 1)) * (.9 + .2 * g.random(8)[(Y / .05).astype(int) % 8])
        else: a = a * np.where(x % 512 < 2, .6, 1)
        return np.dstack([a, a * .97, a * .93]), gr, .74 * one, 0
    if k == "TILE": j = np.maximum(np.clip(1 - np.minimum(x % 32, 32 - x % 32) / 1.5, 0, 1), np.clip(1 - np.minimum(y % 32, 32 - y % 32) / 1.5, 0, 1)); q = g.random((2, 64))[y // 32 % 2, x // 32]; a = (.66 + .5 * q) * (1 - j) + .9 * j; return g3(a), 1 - j, .18 + .5 * j, 0
    a = (.66 + .12 * mid + .14 * (fine - .5)) * (1 - .25 * np.clip(y / h * 2 - 1.1, 0, 1)); return np.dstack([a, a * .985, a * .95]), .5 * fine + .3 * mid, .92 * one, 0      # PLINTH


def masonry_band(k, h, hm, wm):
    """Painted walls: brick, soldier course, relief tile, stucco, rough old brick. All near-white so the vertex colour sets the paint."""
    n = lambda b=1.0, lo=0, hi=1e9, s=0: noise(h, N, hm, wm, b, lo, hi, 500 + 11 * s + 3 * ord(k[0]) + len(k)); fine, mid = n(.3, 15, s=1), n(1.2, .3, s=2); y, x = np.mgrid[0:h, 0:N]; one = np.ones((h, N)); run = noise(h, N, hm * 9, wm, .9, 1.0, seed=505); g = np.random.default_rng(1913)
    if k in ("BRICK", "PBRK", "SOLD"):
        bh, bw = (24, 64) if k == "BRICK" else (28, 68.2667) if k == "PBRK" else (96, 21.333); r = (y // bh).astype(int); off = (r % 2) * bw / 2; c = np.floor((x + off) / bw).astype(int); fx, fy = (x + off) % bw, y % bh; w = 2.4 + 1.6 * n(.8, 3, 40, 4); e = np.minimum(np.minimum(fx, bw - fx), np.minimum(fy, bh - fy)); j = np.clip(1 - (e - w * .55) / 1.3, 0, 1); q = g.random((40, 200))[r % 40, c % int(round(N / bw)) % 200]; chip = np.clip((n(.9, 2, 30, 6) - .80) * 8, 0, 1)
        a = (.86 + .12 * (q - .5) + .10 * (fine - .5) + .08 * (mid - .5) + .05 * (run - .5)) * (1 - .42 * j) * (1 - .18 * chip); return np.dstack([a, a * .995, a * .985]), (1 - j) * (.75 + .3 * q) + .2 * fine - .3 * chip, .74 + .1 * j, 0
    if k == "DIAM":                                     # square concrete tile, each face folded into two triangles
        p = 64; u, v = (x % p) / p, (y % p) / p; t = np.where(u + v < 1, .35 + .65 * (u + v), .15 + .55 * (2 - u - v)); ed = np.minimum(np.minimum(u, 1 - u), np.minimum(v, 1 - v)); j = np.clip(1 - ed * p / 1.8, 0, 1); a = (.70 + .34 * (t - .4) + .10 * (mid - .5) + .08 * (fine - .5)) * (1 - .4 * j); return np.dstack([a] * 3), t * (1 - j) * 2.2, .80 * one, 0
    lump = n(.8, 4, 30, 3); cr = np.clip(1 - np.abs(n(1.5, .3, 5, 5) - .5) / .0020, 0, 1) * np.clip((n(1.4, .3, 4, 6) - .62) * 9, 0, 1); a = (.88 + .05 * (lump - .5) + .05 * (fine - .5) + .07 * (mid - .5) + .07 * (run - .5)) * (1 - .3 * cr); return np.dstack([a, a * .995, a * .985]), .5 * lump + .3 * fine - .5 * cr, .86 * one, 0      # STUC


def ground_band(k, h, hm, wm):
    n = lambda b=1.0, lo=0, hi=1e9, s=0: noise(h, N, hm, wm, b, lo, hi, 300 + 13 * s + ord(k[0]) + len(k)); fine, mid = n(.25, 30, s=1), n(1.3, .3, s=2); y, x = np.mgrid[0:h, 0:N]; one = np.ones((h, N))
    if k == "CONC":                                     # 1.5 m flags with tooled joints, gum and stains
        g = np.maximum(np.clip(1 - (np.minimum(x % 512, 512 - x % 512) - 2) / 2, 0, 1), np.clip(1 - (np.minimum(y % (h / 2), h / 2 - y % (h / 2)) - 1.5) / 1.5, 0, 1)); a = .60 + .12 * (mid - .5) + .14 * (fine - .5); a = np.where(n(.0, 6, 13, 3) > .96, a * .8, a) * (1 - .45 * g); return np.dstack([a, a * .985, a * .95]), .4 * fine + .3 * mid - .9 * g, .90 - .06 * mid, 0
    if k == "ASPH": a = .27 + .22 * (fine - .5) + .08 * (mid - .5); return np.dstack([a, a, a * 1.02]), fine, .93 * one, 0
    if k in ("ROOF", "TPO"): b = .58 if k == "ROOF" else .86; lap = np.clip(1 - np.abs(y % (h / 4) - h / 8) / 1.6, 0, 1); d = np.clip((n(1.3, .15, 4, 3) - .55) * 3, 0, 1); a = b - .14 * d - .10 * lap + .05 * (fine - .5) + .06 * (mid - .5); return np.dstack([a, a * .995, a * .975]), .2 * fine + .5 * lap, .72 + .15 * d, 0
    if k == "LEAF":                                     # overlapping leaves, neutral so the vertex colour sets the species
        s = Sheet({"Z": (0, 0, N, h)}); s.use("Z", (70, 74, 60)); g = np.random.default_rng(12)
        for i in range(3600): x0, y0, t, v = g.uniform(0, N), g.uniform(0, h), g.uniform(0, 6.28), 110 + 130 * (i / 3600) * g.uniform(.75, 1.0); q = g.uniform(7, 13); s.line(x0, y0, x0 + q * math.cos(t), y0 + q * math.sin(t), g.uniform(4, 7), (v, v, v * .9))
        a = s.A.copy(); return a, blur(a.mean(2), .8), .78 * one, 0
    if k == "BAMBOO":                                   # yellow-green canes and leaves in front of dark mesh
        s = Sheet({"Z": (0, 0, N, h)}); s.use("Z", (34, 38, 30)); g = np.random.default_rng(13)
        for i in range(420): x0 = g.uniform(0, N); v = g.uniform(.6, 1.1); s.line(x0, h, x0 + g.uniform(-9, 9), g.uniform(-10, 40), 2.4, (150 * v, 160 * v, 70 * v))
        for i in range(2600): x0, y0, t, v = g.uniform(0, N), h * g.beta(1.1, 1.6), g.uniform(.2, 2.9), g.uniform(.55, 1.1); q = g.uniform(6, 13); s.line(x0, y0, x0 + q * math.cos(t), y0 + q * math.sin(t), 2.6, (134 * v, 168 * v, 66 * v))
        a = s.A.copy(); return a, blur(a.mean(2), .8), .8 * one, 0
    p = np.clip((n(.1, 9, 26, 3) - .35) * 1.8, 0, 1); a = ramp(.2 + .6 * n(.6, 6, 30, 7), (84, 74, 64), (142, 126, 108), (186, 176, 160)) * (.45 + .6 * p)[..., None]; return a, p, .93 * one, 0                 # GRAVEL


def sheet(mat, fn, ks):
    al, nr, om = np.zeros((N, N, 3)), np.zeros((N, N, 3)), np.ones((N, N, 3)); bands, rows = SHEETS[mat]
    for k, (h, hm, wm, _) in bands.items():
        r = slice(*rows[k]); t = fn(k, h, hm, wm); al[r] = np.clip(t[0], .004, 1); nr[r] = normal_from(t[1], ks.get(k, 1.6)); om[r, :, 0] = np.clip(.72 + .5 * blur(t[1], 2), .6, 1); om[r, :, 1] = np.clip(t[2], .05, 1); om[r, :, 2] = t[3]
    return al, nr, om


def textures():
    """Material -> (albedo, normal, ORM[, emission]), every sheet 2048 x 2048."""
    return {"HSQ_SidingTrim": sheet("HSQ_SidingTrim", trim_band, {"PAINT": .4, "STEEL": .5, "METAL": .4, "LAP": 1.8, "GROOVE": 1.6, "PANEL": 1.2, "CORR": 2.6, "SHAKE": 2.2}), "HSQ_Masonry": sheet("HSQ_Masonry", masonry_band, {"BRICK": 2.4, "PBRK": 3.0, "SOLD": 2.4, "DIAM": 3.4, "STUC": 1.4}),
            "HSQ_Ground": sheet("HSQ_Ground", ground_band, {"LEAF": 3.0, "GRAVEL": 3.0, "BAMBOO": 2.6}), "HSQ_Mural": tex_mural(), "HSQ_Interior": tex_interior(), "HSQ_Signage": tex_signage()}


# ------------------------------------------------------------------------------------------------ Blender: materials, objects, export
def load_img(tmp, name, a, data):
    """Write the PNG to disk, load it, reload it from disk, then pack: generated buffers can embed black in 5.3."""
    p = tmp / f"{name}.png"; write_png(p, a); im = bpy.data.images.load(str(p)); im.name = name; im.colorspace_settings.name = "Non-Color" if data else "sRGB"; im.reload(); im.pack(); return im


GLASS = {"HSQ_GlassClear": ((.050, .062, .060), .26, .05)}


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
        if len(t) > 3: L(node(load_img(tmp, name + "_emission", t[3], False)), bs.inputs["Emission Color"]); bs.inputs["Emission Strength"].default_value = 1.8 if name == "HSQ_Signage" else .9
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
    root = bpy.data.objects.new("HawSpaceRoomQW_Markers", None); sc.objects.link(root)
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
OBJECTS = ("SpaceRoom_Building", "SpaceRoom_Sign", "QuarterWorld_Building", "QuarterWorld_Marquee", "Sapphire_Building", "Retail4904_Building", "Apts4917_Building", "Apts4929_Building", "HawBlock_Roofs", "HawBlock_Interiors", "HawBlock_Site")
KINDS = {"BOX_": 20, "FLOOR_": 12, "PROP_": 16, "POLE_": 10}
# Rect2(x, z, width, depth) for the "shell_cuts" list in HERO_SPECS, one per building, so that Hawthorne, 48th, 49th and 50th and the houses stay out of them.
# "qw" is the one cut that stops inside a footprint: it takes x > 726.5 of the long 4741-4811 building and leaves Apizza Scholls and the shops west of it.
SHELL_CUTS = {"space": (727.2, -145.4, 19.1, 19.9), "qw": (726.5, -196.1, 43.2, 31.8), "sapph": (849.7, -144.4, 31.9, 19.8), "retail": (784.2, -145.5, 31.8, 30.3), "mixed": (784.7, -192.4, 30.6, 26.4), "court": (815.9, -192.8, 30.4, 28.2)}


def check_cuts():
    """Every cut holds its own footprint; no other surveyed building has a corner or its centre in one; the roadway between the curbs is clear of all of them."""
    own = {v[0]: k for k, v in SITES.items()}
    for k, (x, z, w, d) in SHELL_CUTS.items():
        assert all(x < p[0] < x + w and z < p[1] < z + d for p in OWN[k]), k; assert z > -146.0 or z + d < -162.9, f"{k} reaches the Hawthorne roadway"
        for j, (a, b, c, e) in SHELL_CUTS.items(): assert j == k or x + w <= a or a + c <= x or z + d <= b or b + e <= z, f"{k} overlaps {j}"
    for f in json.loads((ROOT / "data/buildings.geojson").read_text())["features"]:
        g, i = f.get("geometry"), f["properties"]["BLDG_ID"]
        if not g or i in own: continue
        for ring in ([g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]):
            P = np.array([PROJ.xz(*c[:2]) for c in ring[0]])
            if P[:, 0].max() < 660 or P[:, 0].min() > 940 or P[:, 1].max() < -240 or P[:, 1].min() > -80: continue
            E_ = np.vstack([P + (np.roll(P, -1, 0) - P) * t for t in (0, .25, .5, .75)] + [P.mean(0)[None]])
            for k, (x, z, w, d) in SHELL_CUTS.items(): assert not ((E_[:, 0] > x) & (E_[:, 0] < x + w) & (E_[:, 1] > z) & (E_[:, 1] < z + d)).any(), f"{k} cuts into {i}"
    left = [p for p in SURVEY["qw"] if p[0] < 726.5]; x, z, w, d = SHELL_CUTS["qw"]; assert len(left) >= 20 and not any(x < p[0] < x + w for p in left)


def check_regions():
    """No two pictures of a sheet overlap, and none reaches into the swatches or the bands."""
    for reg, lo, hi in ((IREG, 512, N), (SREG, 0, SW_Y), (MREG, 0, N)):
        M = np.zeros((N, N), bool)
        for k, (x, y, w, h) in reg.items(): assert x >= 0 and x + w <= N and y >= lo and y + h <= hi and not M[y:y + h, x:x + w].any(), f"picture {k} overlaps"; M[y:y + h, x:x + w] = True


def check_survey():
    """Walls face outwards, roofs agree with the lidar where it is usable, and every door meets its sidewalk."""
    for k, ws in (("space", (SN, SW_, SS, SE_)), ("sapph", (HN, HW, HS, HE)), ("qw", (QF, Q49A, Q49B, QN, QW_)), ("court", ring_walls(SURVEY["court"])[2:5])):
        c = np.mean([(QS[0] + 14, -180)] if k == "qw" else SURVEY[k], 0)
        for w in ws: m = np.array(w.xz(w.L / 2)); assert (m - c) @ np.array((w.n[0], w.n[2])) > 0, f"a wall of {k} faces inwards"
    for k, top in (("space", S_APEX + S_FASC), ("sapph", H_TOP), ("court", C_TOP), ("retail", FR + 5.05), ("qw", Q_TOP), ("mixed", M_TOP)): q = LIDAR[k]; print(f"  roof {k:<7} modelled top {top:.2f}" + (f", 2007 lidar min/mean/max {q[0]:.2f} {q[1]:.2f} {q[2]:.2f}" if q else ", no lidar (newer than the 2007 flight)"))
    assert abs(S_APEX + S_FASC - LIDAR["space"][2]) < .45 and abs(H_TOP - LIDAR["sapph"][2]) < .25 and abs(C_TOP - LIDAR["court"][2]) < .30 and abs(FR + 5.05 - LIDAR["retail"][2]) < .30
    # QuarterWorld is left out of that test on purpose: the lidar mean and maximum there describe the whole 91 m row, and the photographs show a taller front
    for w, f, a, b in ((SN, FS, *S_REC), (QF, FQ, *Q_ENT), (BF, FB, 3.9, 10.6), (HN, HF(14.3), 13.62, 15.0), (HN, HF(4.0), 3.55, 4.55), (HN, HF(16.0), 15.55, 16.55), (ring_walls(SURVEY["mixed"])[9], FM, 0, 13), (ring_walls(SURVEY["mixed"])[11], FM + .30, 0, 15)):
        for u in np.linspace(a, b, 5): g = walk(*w.xz(u)); assert -.10 < f - g < .45, f"floor {f:.2f} against a sidewalk at {g:.2f}, x {w.xz(u)[0]:.1f}"


def check_geometry():
    """Everything that can be proved without Blender. Returns the triangle count."""
    tris, stats, mats = 0, {}, {}; lo, hi = np.full(3, 1e9), np.full(3, -1e9)
    for (o, m), b in BUCKETS.items():
        v = np.array(b.v); assert np.isfinite(v).all() and np.isfinite(np.array(b.uv)).all(), (o, m); assert len(b.v) == len(b.uv) == len(b.c) and len(b.f) == len(b.s), (o, m)
        t = sum(len(f) - 2 for f in b.f); tris += t; stats[o] = stats.get(o, 0) + t; mats[m] = mats.get(m, 0) + t; lo, hi = np.minimum(lo, v.min(0)), np.maximum(hi, v.max(0)); assert min(np.linalg.norm(normal([v[i] for i in f])) for f in b.f) > 1e-7, (o, m, "degenerate face")
        vv = np.array(b.uv)[:, 1]; assert vv.min() >= 0 and vv.max() <= 1, (o, m, "v leaves the sheet")
    print(f"lowest grade {DEM_MIN:.2f}, skirt {Y_SKIRT:.2f} ({DEM_MIN - Y_SKIRT:.2f} m below it)"); print("triangles", stats, "total", tris); print("by material", mats)
    kinds = {k: sum(m[0].startswith(k) for m in MARK) for k in KINDS}; print("markers", len(MARK), kinds); print("bounds", lo.round(3), hi.round(3))
    assert set(stats) == set(OBJECTS) and set(mats) == set(MATS), (set(OBJECTS) ^ set(stats), set(MATS) ^ set(mats)); check_regions(); check_survey(); check_cuts(); check_bounds(lo, hi); assert sum(kinds.values()) == len(MARK) and all(kinds[k] >= n for k, n in KINDS.items()), kinds; check_markers()
    print('"shell_cuts": [' + ", ".join(f"Rect2({', '.join(f'{q:.1f}' for q in c)})" for c in SHELL_CUTS.values()) + "],"); [print(f"  {k:<7} {SITES[k][0]:<18} x {c[0]:.1f}..{c[0] + c[2]:.1f}  z {c[1]:.1f}..{c[1] + c[3]:.1f}") for k, c in SHELL_CUTS.items()]
    assert MIN_TRIS <= tris <= MAX_TRIS, f"{tris} triangles"; return tris


def check_bounds(lo, hi):
    """Nothing strays further than the roof patch, the eaves, the marquee and the parklet reach."""
    for got, a, b, what in ((lo[0], 726.0, 728.5, "west"), (hi[0], 881.0, 881.9, "east"), (lo[2], -195.9, -195.4, "north"), (hi[2], -115.8, -115.3, "south"), (lo[1], Y_SKIRT - .01, Y_SKIRT + .01, "foundation"), (hi[1], 71.5, 72.6, "top")): assert a <= got <= b, f"{what}: {got:.3f} outside {a:.3f} .. {b:.3f}"
    assert Y_SKIRT <= DEM_MIN - 1.20


def check_markers():
    """Every collider is a right-handed, unsheared box with real size; the three entries can be walked into; only the parklet and overhead signs pass the curbs."""
    for n, p, R, s in MARK: assert np.allclose(R.T @ R, np.eye(3), atol=1e-6) and np.linalg.det(R) > .999 and min(s) > .01, n
    for w, u, d, f in ((SN, sum(S_REC) / 2, -.75, FS), (QF, 2.9, -.45, FQ), (HN, 14.31, -1.15, HF(14.3))):
        for t in np.linspace(.8, d, 9):
            q = w.p(u, f + 1.1, t); best = max([p[1] + s[1] / 2 for n, p, R, s in MARK if n.startswith("FLOOR") and max((np.abs(R.T @ (V(q[0], p[1], q[2]) - np.array(p))) - np.array(s) / 2)[[0, 2]]) < 1e-6 and p[1] < f + 1], default=walk(q[0], q[2])); assert abs(best - f) < .45, (n, best, f)
            for n, p, R, s in MARK:
                if n.startswith(("BOX_", "PROP_", "POLE_")): l = np.abs(R.T @ (q - np.array(p))) - np.array(s) / 2; assert not (l[0] < .24 and l[1] < .6 and l[2] < .24), f"{n} blocks an entry at {q.round(2)}"
    for n, p, R, s in MARK:
        h = np.abs(R) @ np.array(s) / 2
        if p[1] - h[1] < 59.3 and p[2] + h[2] > -162.80 and p[2] - h[2] < -146.15: assert PK[0] - .3 < p[0] < PK[1] + .3 and p[2] - h[2] > PK[2] - .3, f"{n} stands in the Hawthorne roadway"


def verify_glb(path):
    data = path.read_bytes(); n = struct.unpack_from("<I", data, 12)[0]; g = json.loads(data[20:20 + n]); blob_ = data[28 + n:]; tris, lo, hi = 0, np.full(3, 1e9), np.full(3, -1e9); names = {q["name"]: q for q in g["nodes"]}
    for q in (*OBJECTS, "HawSpaceRoomQW_Markers"): assert q in names, f"missing node {q}"
    kids = [g["nodes"][i]["name"] for i in names["HawSpaceRoomQW_Markers"]["children"]]; assert len(kids) == len(MARK) and all(sum(k.startswith(p) for k in kids) >= q for p, q in KINDS.items())
    for m in g["meshes"]:
        for p in m["primitives"]:
            a = g["accessors"][p["attributes"]["POSITION"]]; tris += g["accessors"][p["indices"]]["count"] // 3; lo, hi = np.minimum(lo, a["min"]), np.maximum(hi, a["max"]); mat = g["materials"][p["material"]]["name"]; assert "TEXCOORD_0" in p["attributes"] and ("COLOR_0" in p["attributes"] or mat in GLASS), mat
    check_bounds(lo, hi); assert MIN_TRIS <= tris <= MAX_TRIS, tris; mats = {m["name"]: m for m in g["materials"]}; assert set(mats) == set(MATS), sorted(mats)
    for k, (_, al, _) in GLASS.items(): assert mats[k]["alphaMode"] == "BLEND" and abs(mats[k]["pbrMetallicRoughness"]["baseColorFactor"][3] - al) < .01
    for k, m in mats.items():
        if k not in GLASS: assert "baseColorTexture" in m["pbrMetallicRoughness"] and "metallicRoughnessTexture" in m["pbrMetallicRoughness"] and "normalTexture" in m and "occlusionTexture" in m, f"{k} lost a map"
    for k in ("HSQ_Interior", "HSQ_Signage"): assert "emissiveTexture" in mats[k], k
    assert len(g["images"]) == 20, len(g["images"]); tmp = Path(tempfile.mkdtemp(prefix="hawqw_verify_"))
    try:
        for i, im in enumerate(g["images"]):
            bv = g["bufferViews"][im["bufferView"]]; raw = blob_[bv.get("byteOffset", 0):bv.get("byteOffset", 0) + bv["byteLength"]]; assert raw[:8] == b"\x89PNG\r\n\x1a\n", im.get("name"); p = tmp / f"{i}.png"; p.write_bytes(raw); q = bpy.data.images.load(str(p)); q.colorspace_settings.name = "Non-Color"; a = np.empty(len(q.pixels), np.float32); q.pixels.foreach_get(a); a = a.reshape(-1, q.channels)[:, :3]
            print(f"  PNG {im.get('name', i):<26} {q.size[0]}x{q.size[1]}  max {a.max() * 255:.0f}  mean {a.mean() * 255:.0f}  {len(raw) / 1e6:.2f} MB"); assert tuple(q.size) == (N, N) and a.max() > .5 and a.std() > .005, f"{im.get('name')} is black, flat or the wrong size"; bpy.data.images.remove(q)
    finally: shutil.rmtree(tmp, ignore_errors=True)
    print(f"RESULT {path.name}: {tris} tris, {len(mats)} materials, {len(g['images'])} PNGs, {len(kids)} markers, {len(data) / 1e6:.1f} MB, bounds {lo.round(2)} .. {hi.round(2)}")


# ------------------------------------------------------------------------------------------------ inspection sheet
# name, eye, target, lens, daylight. The Space Room from across 48th, QuarterWorld from across Hawthorne, the block from the west, and the two neon fronts at dusk
VIEWS = [("spaceroom_day", (717.0, 58.5, -157.5), (734.5, 58.9, -142.0), 24, 1.0), ("quarterworld_day", (751.0, 58.4, -147.2), (753.0, 60.0, -165.0), 22, 1.0), ("block_aerial", (712.0, 96.0, -96.0), (792.0, 52.0, -162.0), 30, 1.0), ("neon_dusk", (729.5, 58.5, -155.6), (752.0, 60.1, -157.2), 20, .10)]


def studio_ground():
    """Lawn, streets and sidewalk for the render only, draped on the DEM."""
    out = []; cut = lambda a, b, s: np.linspace(a, b, max(1, round(abs(b - a) / s)) + 1)
    for name, x0, x1, z0, z1, lift in (("Lawn", 660, 940, -260, -60, -.02), ("Street", 660, 940, -162.85, -146.2, .03), ("Street", 711.5, 722.5, -146.2, -60, .03), ("Sidewalk", 660, 940, -166.3, -162.85, WALK - .03), ("Sidewalk", 722.5, 940, -146.2, -142.6, WALK - .03), ("Sidewalk", 722.5, 727.7, -142.6, -60, WALK - .03)):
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
        cam.location = B(at); cam.rotation_euler = (B(to) - B(at)).to_track_quat("-Z", "Y").to_euler(); cam.data.lens = lens; south = name.startswith("quarter")
        so.rotation_euler = Vector(B((-.40, -.72, -.55) if south else (.55, -.70, .46))).to_track_quat("-Z", "Y").to_euler(); sun.energy = 3.4 if day > .5 else 0.0; bg.inputs[0].default_value = (.42, .55, .78, 1) if day > .5 else (.16, .20, .42, 1); bg.inputs[1].default_value = .9 if day > .5 else .35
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
    bpy.ops.wm.read_factory_settings(use_empty=True); build(); tmp = Path(tempfile.mkdtemp(prefix="hawqw_tex_"))
    try:
        to_objects(make_materials(tmp, textures())); OUT.parent.mkdir(parents=True, exist_ok=True)
        bpy.ops.export_scene.gltf(filepath=str(OUT), export_format="GLB", export_yup=True, export_apply=False, export_image_format="AUTO", export_tangents=True, export_vertex_color="ACTIVE", export_all_vertex_colors=False, export_animations=False, export_cameras=False, export_lights=False)
        patch_glb(OUT); verify_glb(OUT)
    finally: shutil.rmtree(tmp, ignore_errors=True)
    if RENDER: render_sheet(RENDER)


if __name__ == "__main__":
    main()
