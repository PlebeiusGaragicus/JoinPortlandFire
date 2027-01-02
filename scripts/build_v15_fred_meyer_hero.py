#!/usr/bin/env python3
"""
V15-C2  HAWTHORNE FRED MEYER HERO COMPLEX  (3805 SE Hawthorne Blvd)
-------------------------------------------------------------------
Blender --background --python scripts/build_v15_fred_meyer_hero.py

Layout sources (measured, not invented):
  data/buildings.geojson            1S1E01AD-22600-B1 / -B2 footprints (every wall sits on them)
  godot_sim/data/sim_runtime.json   the DEM grid WorldData.sample_height() reads (everything is draped on it)
  PortlandMaps Summer 2024 ortho    stall rows, islands, median, roof deck, ramp, skylights, HVAC, garden centre
  data/street_level_refs/fred_meyer_hero_*.jpg + haw_15_39th_sw_corner.jpg   bays, colours, tile base, signs, glass box

Real site plan: the store meets the sidewalk on SE Hawthorne and SE Chavez, its west half is a roof parking deck with a
ramp off SE 38th, and the surface lot lies NORTH of the building, up to SE Madison St.
Not in the real world, added on request: the corner pylon sign, the sub-signs, ADA blue fills.

Geometry is authored in Godot world metres (x east, y up, z south) and exported 1:1, so the GLB mounts at the origin.
Layout for the runtime (cars, trees, poles, bollards, collider boxes) travels in the GLB as empties under FM_Markers.
"""
import json
import math
import random
import shutil
import struct
import zlib
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix, Vector
from mathutils.geometry import tessellate_polygon

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "godot_sim" / "assets_v4" / "v15_fred_meyer_hero.glb"
TMP = Path("/tmp/v15c2_textures")
FONT = "/System/Library/Fonts/Supplemental/Arial Bold.ttf"
TRI_BUDGET, MAT_BUDGET = 32000, 12
RNG = random.Random(3805)
NP = np.random.default_rng(3805)

# ------------------------------------------------------------------------------------------------ ground
_rt = json.loads((ROOT / "godot_sim/data/sim_runtime.json").read_text())["dem"]
_D = np.array(_rt["heights"], float).reshape(_rt["ny"], _rt["nx"])


def dem(x, z):
    """Same bilinear sample as WorldData._sample_dem()."""
    fx = (x - _rt["xmin"]) / (_rt["xmax"] - _rt["xmin"]) * (_rt["nx"] - 1)
    fy = (-z - _rt["ymin"]) / (_rt["ymax"] - _rt["ymin"]) * (_rt["ny"] - 1)
    i, j = int(fx), int(fy)
    a, b = fx - i, fy - j
    return float((_D[j, i] * (1 - a) + _D[j, i + 1] * a) * (1 - b) + (_D[j + 1, i] * (1 - a) + _D[j + 1, i + 1] * a) * b)


LOT, WALK, KERB = 0.10, 0.21, 0.25     # lifts over the DEM: asphalt, sidewalks, island kerbs
B = 49.60                              # building datum, the mean grade around the store
TOP_MAIN, TOP_DECK_PARAPET, DECK, TOP_NORTH, TOP_GLASS = B + 11.6, B + 5.85, B + 4.70, B + 5.95, B + 5.75


def srgb(r, g, b, k=1.0):
    f = lambda c: ((c / 255.0) / 12.92 if c <= 10.31 else ((c / 255.0 + 0.055) / 1.055) ** 2.4) * k
    return (f(r), f(g), f(b), 1.0)


CREAM, OLIVE, LIME = srgb(226, 219, 203, 1.12), srgb(134, 132, 72, 1.10), srgb(168, 172, 112, 1.08)
ORANGE, SALMON = srgb(218, 148, 92, 1.10), srgb(220, 182, 150, 1.08)
WHITE, GREY, DARK, BLACK = (1, 1, 1, 1), srgb(150, 153, 156), srgb(62, 62, 64), srgb(24, 25, 27)
ALU, GALV, RED = srgb(226, 228, 230), srgb(168, 172, 176), srgb(196, 26, 34)
YELLOW, BLUE, WOOD = srgb(246, 196, 32), srgb(24, 88, 190), srgb(150, 108, 70)
GREY_PANEL = srgb(128, 136, 142)


def mul(c, k):
    return (c[0] * k, c[1] * k, c[2] * k, c[3])


# ------------------------------------------------------------------------------------------------ mesh buckets
UV_SCALE = {"FM_Stucco": 1 / 4.0, "FM_TileBase": 1 / 2.4, "FM_Concrete": 1 / 3.0, "FM_Asphalt": 1 / 12.0,
            "FM_RoofMembrane": 1 / 12.0, "FM_Metal": 1 / 2.0, "FM_BarkDust": 1 / 2.5, "FM_GlassClear": 1.0}
BUCKETS = {}


class Bucket:
    def __init__(self):
        self.v, self.f, self.uv, self.c, self.s = [], [], [], [], []


OBJ = "FM_Store"


def face(mat, pts, uvs, cols, smooth=False):
    b = BUCKETS.setdefault((OBJ, mat), Bucket())
    i = len(b.v)
    b.v += [tuple(p) for p in pts]
    b.f.append(tuple(range(i, i + len(pts))))
    b.uv += uvs
    b.c += [cols] * len(pts) if isinstance(cols[0], (int, float)) else list(cols)
    b.s.append(smooth)


def V(*a):
    return np.array(a, float)


def quad(mat, p, col=WHITE, uv=None, smooth=False):
    """p: four corners, counter-clockwise from the visible side. uv: (u0, v0, u1, v1) of an atlas region, else metres."""
    p = [V(*q) for q in p]
    if uv is None:
        s = UV_SCALE.get(mat, 1.0)
        n = np.cross(p[1] - p[0], p[3] - p[0])
        if abs(n[1]) > 0.7 * np.linalg.norm(n):
            uvs = [(q[0] * s, -q[2] * s) for q in p]
        else:
            d = V(p[1][0] - p[0][0], 0, p[1][2] - p[0][2])
            d /= max(np.linalg.norm(d), 1e-6)
            uvs = [(float(q @ d) * s, q[1] * s) for q in p]
    else:
        uvs = [(uv[0], uv[1]), (uv[2], uv[1]), (uv[2], uv[3]), (uv[0], uv[3])]
    face(mat, p, uvs, col, smooth)


def box(mat, c, size, col=WHITE, yaw=0.0, skip="", uv=None, rot=None):
    """Axis box at centre c. skip: any of 'b' bottom, 't' top, 'n' -z, 's' +z, 'w' -x, 'e' +x."""
    hx, hy, hz = size[0] / 2, size[1] / 2, size[2] / 2
    R = rot if rot is not None else np.array(Matrix.Rotation(yaw, 3, "Y"))
    q = lambda x, y, z: V(*c) + R @ V(x * hx, y * hy, z * hz)
    sides = {"s": [(-1, -1, 1), (1, -1, 1), (1, 1, 1), (-1, 1, 1)], "n": [(1, -1, -1), (-1, -1, -1), (-1, 1, -1), (1, 1, -1)],
             "e": [(1, -1, 1), (1, -1, -1), (1, 1, -1), (1, 1, 1)], "w": [(-1, -1, -1), (-1, -1, 1), (-1, 1, 1), (-1, 1, -1)],
             "t": [(-1, 1, 1), (1, 1, 1), (1, 1, -1), (-1, 1, -1)], "b": [(-1, -1, -1), (1, -1, -1), (1, -1, 1), (-1, -1, 1)]}
    for k, pts in sides.items():
        if k not in skip:
            quad(mat, [q(*a) for a in pts], col, uv)


def cyl(mat, a, b, r0, r1, n, col=WHITE, cap=True):
    a, b = V(*a), V(*b)
    w = (b - a) / np.linalg.norm(b - a)
    t = V(1, 0, 0) if abs(w[0]) < 0.9 else V(0, 1, 0)
    u = np.cross(t, w); u /= np.linalg.norm(u)
    v = np.cross(w, u)
    ring = lambda c, r: [c + r * (math.cos(2 * math.pi * i / n) * u + math.sin(2 * math.pi * i / n) * v) for i in range(n)]
    A, C = ring(a, r0), ring(b, r1)
    bk = BUCKETS.setdefault((OBJ, mat), Bucket())
    base = len(bk.v)
    L = float(np.linalg.norm(b - a))
    for i in range(n + 1):                     # shared vertices, so the side shades round
        for p, h in ((A[i % n], 0.0), (C[i % n], L)):
            bk.v.append(tuple(p)); bk.uv.append((i / n, h * 0.5)); bk.c.append(col)
    for i in range(n):
        k = base + 2 * i
        bk.f.append((k, k + 2, k + 3, k + 1)); bk.s.append(True)
    if cap and r1 > 0.0:
        face(mat, C, [(0.5 + 0.1 * math.cos(6.283 * i / n), 0.5 + 0.1 * math.sin(6.283 * i / n)) for i in range(n)], col)


def poly_flat(mat, pts, yf, col=WHITE):
    """Flat or draped polygon facing up. pts: [(x, z)], yf: height or height(x, z)."""
    h = yf if callable(yf) else (lambda x, z: yf)
    s = UV_SCALE.get(mat, 1.0)
    for t in tessellate_polygon([[Vector((p[0], -p[1], 0)) for p in pts]]):
        q = [pts[i] for i in t]
        if (q[1][0] - q[0][0]) * -(q[2][1] - q[0][1]) - (q[2][0] - q[0][0]) * -(q[1][1] - q[0][1]) < 0:
            q.reverse()
        face(mat, [V(a, h(a, b), b) for a, b in q], [(a * s, -b * s) for a, b in q], col)


def drape(mat, x0, x1, z0, z1, lift, step=4.0, col=None):
    """Rectangle laid on the DEM. x0/x1 may be functions of z."""
    fx0 = x0 if callable(x0) else (lambda z: x0)
    fx1 = x1 if callable(x1) else (lambda z: x1)
    nz = max(1, round((z1 - z0) / step))
    nx = max(1, round(max(fx1(z0) - fx0(z0), fx1(z1) - fx0(z1)) / step))
    P = []
    for j in range(nz + 1):
        z = z0 + (z1 - z0) * j / nz
        P.append([V(x, dem(x, z) + lift, z) for x in np.linspace(fx0(z), fx1(z), nx + 1)])
    for j in range(nz):
        for i in range(nx):
            q = [P[j + 1][i], P[j + 1][i + 1], P[j][i + 1], P[j][i]]
            quad(mat, q, [col(a[0], a[2]) for a in q] if callable(col) else (col or WHITE))


def skirt(mat, line, lift, down=0.45, col=WHITE):
    """Vertical kerb face under a draped edge; the visible side is to the right of travel."""
    for (ax, az), (bx, bz) in zip(line, line[1:]):
        n = max(1, round(math.hypot(bx - ax, bz - az) / 6.0))
        for i in range(n):
            x0, z0 = ax + (bx - ax) * i / n, az + (bz - az) * i / n
            x1, z1 = ax + (bx - ax) * (i + 1) / n, az + (bz - az) * (i + 1) / n
            h0, h1 = dem(x0, z0) + lift, dem(x1, z1) + lift
            quad(mat, [(x0, h0 - down, z0), (x1, h1 - down, z1), (x1, h1, z1), (x0, h0, z0)], col)


# ------------------------------------------------------------------------------------------------ facades
class Wall:
    """p0 -> p1 runs left to right as seen from outside. u along the wall, v in world height, d outward."""
    def __init__(s, p0, p1):
        s.o = V(p0[0], 0, p0[1]); d = V(p1[0] - p0[0], 0, p1[1] - p0[1])
        s.L = float(np.linalg.norm(d)); s.u = d / s.L; s.n = V(-s.u[2], 0, s.u[0])

    def p(s, u, v, d=0.0):
        return s.o + s.u * u + s.n * d + V(0, v, 0)

    def q(s, mat, u0, u1, v0, v1, d=0.0, col=WHITE, uv=None, grime=True):
        if mat == "FM_Stucco" and grime and v1 - v0 > 1.0:
            col = [mul(col, 0.90), mul(col, 0.90), mul(col, 1.0), mul(col, 1.0)]
        quad(mat, [s.p(u0, v0, d), s.p(u1, v0, d), s.p(u1, v1, d), s.p(u0, v1, d)], col, uv)

    def b(s, mat, u0, u1, v0, v1, d0, d1, col=WHITE, ends=True, top=True, bottom=False, uv=None):
        s.q(mat, u0, u1, v0, v1, d1, col, uv)
        if ends:
            quad(mat, [s.p(u0, v0, d0), s.p(u0, v0, d1), s.p(u0, v1, d1), s.p(u0, v1, d0)], mul(col, 0.95))
            quad(mat, [s.p(u1, v0, d1), s.p(u1, v0, d0), s.p(u1, v1, d0), s.p(u1, v1, d1)], mul(col, 0.95))
        if top:
            quad(mat, [s.p(u0, v1, d1), s.p(u1, v1, d1), s.p(u1, v1, d0), s.p(u0, v1, d0)], col)
        if bottom:
            quad(mat, [s.p(u0, v0, d0), s.p(u1, v0, d0), s.p(u1, v0, d1), s.p(u0, v0, d1)], mul(col, 0.8))


# Atlas regions (u0, v0, u1, v1), v up
SF_SHOP, SF_VINYL, SF_SKY, SF_GREY = (0, .5, 1, 1), (0, 0, .5, .5), (.5, .25, 1, .5), (.5, 0, 1, .25)


def sub(r, a0, b0, a1, b1):
    return (r[0] + (r[2] - r[0]) * a0, r[1] + (r[3] - r[1]) * b0, r[0] + (r[2] - r[0]) * a1, r[1] + (r[3] - r[1]) * b1)


def glazing(w, u0, u1, v0, v1, region, nu, rows, d=-0.10, frame=ALU, bar=0.07, span=None):
    """One lit pane quad behind a mullion grid. rows: interior transom heights."""
    a0 = 0.0
    if region is SF_SHOP:
        k = min(1.0, (u1 - u0) / 10.0); a0 = RNG.random() * (1 - k); reg = sub(region, a0, 0, a0 + k, 1)
    else:
        reg = region
    w.q("FM_Storefront", u0, u1, v0, v1, d, WHITE, reg)
    if span:                                          # opaque spandrel strips [(v0, v1)]
        for a, b in span:
            w.q("FM_Storefront", u0, u1, a, b, d + 0.02, WHITE, SF_GREY)
    for i in range(nu + 1):
        u = u0 + (u1 - u0) * i / nu
        a, b = (u0, u0 + bar) if i == 0 else ((u1 - bar, u1) if i == nu else (u - bar / 2, u + bar / 2))
        w.b("FM_Metal", a, b, v0, v1, d, 0.02, frame, top=False)
    for v in [v0 + bar / 2] + list(rows) + [v1 - bar / 2]:
        w.b("FM_Metal", u0, u1, v - bar / 2, v + bar / 2, d, 0.0, frame, ends=False)


def canopy(w, u0, u1, v, out=1.25, col=DARK):
    """Sloped corrugated steel shade on tie rods."""
    n = max(4, int((u1 - u0) / 0.5))
    for i in range(n):                                # folded sheet
        a, b = u0 + (u1 - u0) * i / n, u0 + (u1 - u0) * (i + 1) / n
        k = 1.0 if i % 2 else 0.72
        quad("FM_Metal", [w.p(a, v, out), w.p(b, v, out), w.p(b, v + 0.34, 0.02), w.p(a, v + 0.34, 0.02)], mul(col, 1.5 * k))
    quad("FM_Metal", [w.p(u0, v + 0.30, 0.02), w.p(u1, v + 0.30, 0.02), w.p(u1, v - 0.03, out), w.p(u0, v - 0.03, out)], mul(col, 0.7))
    w.b("FM_Metal", u0, u1, v - 0.06, v + 0.06, out - 0.05, out + 0.03, col)
    for u in (u0 + 0.5, u1 - 0.5):
        cyl("FM_Metal", w.p(u, v + 0.05, out - 0.05), w.p(u, v + 1.15, 0.05), 0.022, 0.022, 4, BLACK, cap=False)


def sconce(w, u, v):
    w.b("FM_Metal", u - 0.07, u + 0.07, v - 0.28, v + 0.28, 0.0, 0.17, GALV, bottom=False)
    c = [w.p(u - 0.06, v - 0.285, 0.02), w.p(u + 0.06, v - 0.285, 0.02), w.p(u + 0.06, v - 0.285, 0.16), w.p(u - 0.06, v - 0.285, 0.16)]
    quad("FM_Emissive", c, WHITE, SW["warm"])


def joints(w, u0, u1, vs, us, d, col, v0, v1):
    for v in vs:
        w.q("FM_Stucco", u0, u1, v - 0.018, v + 0.018, d + 0.006, mul(col, 0.42), grime=False)
    for u in us:
        w.q("FM_Stucco", u - 0.018, u + 0.018, v0, v1, d + 0.006, mul(col, 0.42), grime=False)


def tile_base(w, u0, u1, v1, d=0.05, low=-1.2):
    w.b("FM_TileBase", u0, u1, B + low, v1, 0.0, d, WHITE)


def pilaster(w, u, half, top, lit=True, base=1.25):
    w.b("FM_Stucco", u - half, u + half, B + base, top, -0.10, 0.14, CREAM, top=False)
    tile_base(w, u - half - 0.02, u + half + 0.02, B + base, 0.19)
    if lit:
        w_u = Wall((0, 0), (1, 0)); w_u.o, w_u.u, w_u.n, w_u.L = w.o + w.n * 0.14, w.u, w.n, w.L
        sconce(w_u, u, B + 3.75)


def frieze(w, u0, u1, v0, v1, d=0.14):
    w.b("FM_Stucco", u0, u1, v0, v1, -0.10, d, CREAM, top=False)
    joints(w, u0, u1, [v0 + 0.55], [u for u in np.arange(u0 + 1.9, u1 - 0.5, 2.4)], d, CREAM, v0, v1)
    w.b("FM_Metal", u0 - 0.05, u1 + 0.05, v1 - 0.02, v1 + 0.10, -0.42, d + 0.07, ALU)
    quad("FM_Stucco", [w.p(u1, v0 - 1.0, -0.38), w.p(u0, v0 - 1.0, -0.38), w.p(u0, v1, -0.38), w.p(u1, v1, -0.38)], mul(CREAM, 0.8))


def blank_bay(w, u0, u1, colour, v_top, mid=4.35):
    tile_base(w, u0, u1, B + 1.25)
    w.q("FM_Stucco", u0, u1, B + 1.25, B + mid, 0.0, LIME)
    step = (mid - 1.25) / 3
    joints(w, u0, u1, [B + 1.25 + step, B + 1.25 + 2 * step], [u0 + (u1 - u0) * k for k in (0.28, 0.62)], 0.0, LIME, B + 1.25, B + mid)
    w.b("FM_Stucco", u0, u1, B + mid, v_top, 0.0, 0.06, colour, ends=False, top=False, bottom=True)
    if v_top - B > 7:
        joints(w, u0, u1, [B + mid + (v_top - B - mid) * 0.5], [], 0.06, colour, 0, 0)


def shop_bay(w, u0, u1, colour, v_top, region=SF_VINYL, head=3.55):
    tile_base(w, u0, u1, B + 0.62)
    glazing(w, u0, u1, B + 0.62, B + head, region, 4, [B + head - 0.75], frame=DARK)
    canopy(w, u0 + 0.1, u1 - 0.1, B + head + 0.02)
    w.b("FM_Stucco", u0, u1, B + head, v_top, 0.0, 0.06, colour, ends=False, top=False)
    if v_top - B > 7:
        joints(w, u0, u1, [B + 6.9], [], 0.06, colour, 0, 0)


def small_window(w, u0, u1, v0, v1):
    w.q("FM_Storefront", u0, u1, v0, v1, 0.075, WHITE, SF_SKY)
    for a, b in ((u0 - 0.05, u0 + 0.03), ((u0 + u1) / 2 - 0.04, (u0 + u1) / 2 + 0.04), (u1 - 0.03, u1 + 0.05)):
        w.b("FM_Metal", a, b, v0, v1, 0.06, 0.13, ALU, top=False)
    for v in (v0, (v0 + v1) / 2, v1):
        w.b("FM_Metal", u0 - 0.05, u1 + 0.05, v - 0.045, v + 0.045, 0.06, 0.14, ALU, ends=False)


# ------------------------------------------------------------------------------------------------ text
def text_mesh(body, res=2, extrude=0.0):
    cu = bpy.data.curves.new("t", "FONT")
    cu.font = bpy.data.fonts.load(FONT, check_existing=True)
    cu.body, cu.resolution_u, cu.extrude, cu.align_x = body, res, extrude, "LEFT"
    ob = bpy.data.objects.new("t", cu)
    bpy.context.scene.collection.objects.link(ob)
    bpy.context.view_layer.update()
    me = ob.evaluated_get(bpy.context.evaluated_depsgraph_get()).to_mesh()
    me.calc_loop_triangles()
    vs = np.array([v.co[:] for v in me.vertices]); ts = [tuple(t.vertices) for t in me.loop_triangles]
    bpy.data.objects.remove(ob); bpy.data.curves.remove(cu)
    return vs, ts


def letters(w, body, uc, vc, width, d, depth=0.16, face_sw="red", side=None, res=2, height=None):
    """Channel letters: an emissive face and dark returns. The back against the wall is left out."""
    vs, ts = text_mesh(body, res, 0.5)
    lo, hi = vs.min(0), vs.max(0)
    k = width / (hi[0] - lo[0])
    if height and (hi[1] - lo[1]) * k > height:
        k = height / (hi[1] - lo[1])
    P = [w.p(uc + (v[0] - (lo[0] + hi[0]) / 2) * k, vc + (v[1] - (lo[1] + hi[1]) / 2) * k, d + (v[2] + 0.5) * depth) for v in vs]
    uvc = lambda s: [((SW[s][0] + SW[s][2]) / 2, (SW[s][1] + SW[s][3]) / 2)] * 3
    for t in ts:
        z = [vs[i][2] for i in t]
        if max(z) < 0:
            continue
        if min(z) > 0:
            face("FM_Emissive", [P[i] for i in t], uvc(face_sw), WHITE)
        else:
            face("FM_Metal", [P[i] for i in t], [(0.1, 0.1)] * 3, side or mul(RED, 0.55))


# ------------------------------------------------------------------------------------------------ textures
def spectral(n, beta=1.8, lo=1, hi=None, seed=0):
    """Tileable 1/f noise, 0..1."""
    g = np.random.default_rng(seed)
    f = np.hypot(*np.meshgrid(np.fft.fftfreq(n) * n, np.fft.fftfreq(n) * n))
    amp = np.where((f >= lo) & (f <= (hi or n)), 1.0 / np.maximum(f, 1) ** beta, 0)
    a = np.fft.ifft2(amp * np.exp(2j * np.pi * g.random((n, n)))).real
    a = (a - a.mean()) / (a.std() + 1e-9)
    return np.clip(a * 0.18 + 0.5, 0, 1)


def normal_from(h, k):
    dx, dy = (np.roll(h, -1, 1) - np.roll(h, 1, 1)) * k, (np.roll(h, -1, 0) - np.roll(h, 1, 0)) * k
    n = np.dstack([-dx, dy, np.ones_like(h)])           # image rows run down, green points up
    return n / np.linalg.norm(n, axis=2, keepdims=True) * 0.5 + 0.5


def write_png(path, a):
    a = (np.clip(a, 0, 1) * 255 + 0.5).astype(np.uint8)
    h, w, c = a.shape
    raw = np.zeros((h, w * c + 1), np.uint8)
    raw[:, 1:] = a.reshape(h, -1)
    raw[1:, 1:] -= a[:-1].reshape(h - 1, -1)            # "up" filter keeps the files small
    raw[1:, 0] = 2
    ch = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + ch(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, {3: 2, 4: 6}[c], 0, 0, 0))
                     + ch(b"IDAT", zlib.compress(raw.tobytes(), 7)) + ch(b"IEND", b""))


def up(a, n):                                          # bilinear, tileable
    m = a.shape[0]; t = np.arange(n) * m / n; i = t.astype(int); f = t - i
    a = a[i] * (1 - f)[:, None] + a[(i + 1) % m] * f[:, None]
    return a[:, i] * (1 - f)[None] + a[:, (i + 1) % m] * f[None]


def raster(shape, tris, ss=3):
    """Coverage mask of 2-D triangles given in pixels (x right, y down)."""
    H, W = shape
    m = np.zeros((H * ss, W * ss), bool)
    for t in tris:
        p = np.array(t) * ss
        x0, x1 = max(0, int(p[:, 0].min())), min(W * ss - 1, int(p[:, 0].max()) + 1)
        y0, y1 = max(0, int(p[:, 1].min())), min(H * ss - 1, int(p[:, 1].max()) + 1)
        d = (p[1, 0] - p[0, 0]) * (p[2, 1] - p[0, 1]) - (p[2, 0] - p[0, 0]) * (p[1, 1] - p[0, 1])
        if x1 <= x0 or y1 <= y0 or abs(d) < 1e-9:
            continue
        gx, gy = np.meshgrid(np.arange(x0, x1 + 1) + .5, np.arange(y0, y1 + 1) + .5)
        u = ((gx - p[0, 0]) * (p[2, 1] - p[0, 1]) - (p[2, 0] - p[0, 0]) * (gy - p[0, 1])) / d
        v = ((p[1, 0] - p[0, 0]) * (gy - p[0, 1]) - (gx - p[0, 0]) * (p[1, 1] - p[0, 1])) / d
        m[y0:y1 + 1, x0:x1 + 1] |= (u >= 0) & (v >= 0) & (u + v <= 1)
    return m.reshape(H, ss, W, ss).mean((1, 3))


def text_mask(shape, body, cx, cy, width, height=None):
    vs, ts = text_mesh(body, 6)
    lo, hi = vs.min(0), vs.max(0)
    k = width / (hi[0] - lo[0])
    if height:
        k = min(k, height / (hi[1] - lo[1]))
    P = np.c_[cx + (vs[:, 0] - (lo[0] + hi[0]) / 2) * k, cy - (vs[:, 1] - (lo[1] + hi[1]) / 2) * k]
    return raster(shape, [P[list(t)] for t in ts])


def disc(shape, cx, cy, r, r_in=0.0):
    y, x = np.mgrid[0:shape[0], 0:shape[1]] + 0.5
    d = np.hypot(x - cx, y - cy)
    return np.clip(r - d + 0.5, 0, 1) * np.clip(d - r_in + 0.5, 0, 1)


def over(img, mask, col):
    img[:] = img * (1 - mask[..., None]) + np.array(col, float) / 255.0 * mask[..., None]


def orm(rough, metal=0.0):
    r = np.clip(rough, 0, 1)
    return np.dstack([np.ones_like(r), r, np.full_like(r, metal)])


SW_NAMES = ["red", "white", "warm", "led", "green", "off", "deepred", "amber"]
SW = {n: (i / 16 + 0.01, 0.94, (i + 1) / 16 - 0.01, 0.99) for i, n in enumerate(SW_NAMES)}
EM_PYLON, EM_RAMP, EM_GARDEN = (0, .44, .5, .875), (.5, .55, 1, .875), (0, .15, .5, .40)
PA_ADA, PA_STOP, PA_ARROW, PA_FIRE = (0, 0, .25, .25), (.25, 0, .5, .25), (.5, 0, .75, .25), (0, .27, 1, .42)
CU_LEAF, CU_PLANT, CU_IRON, CU_WIRE = (.01, .51, .49, .99), (.5, .5, 1, 1), (0, .01, .5, .49), (.51, .01, .99, .49)


def tex_asphalt():
    n = 2048
    fine = spectral(n, 0.35, 90, seed=1); mid = up(spectral(512, 1.5, 3, seed=2), n); big = up(spectral(256, 2.0, 1, 7, seed=3), n)
    a = 0.335 + 0.17 * (fine - .5) + 0.05 * (mid - .5) + 0.05 * (big - .5)
    stones = NP.random((n, n)); a = np.where(stones > 0.9975, 0.42 + 0.40 * NP.random((n, n)), a)
    ridge = np.abs(up(spectral(1024, 1.75, 2, seed=5), n) - 0.5)                     # cracks follow a noise level line
    gate = np.clip((up(spectral(256, 1.8, 1, 9, seed=6), n) - 0.56) * 9, 0, 1)
    crack = np.clip(1 - ridge / 0.0028, 0, 1) * gate
    a = a * (1 - 0.62 * crack)
    for _ in range(2):                                                              # tar-sealed seams
        x = int(NP.integers(n)); w = np.cumsum(NP.normal(0, .6, n)); w -= np.linspace(0, w[-1], n)
        t = np.arange(n)
        for o in range(-5, 6):
            a[t, (x + w.astype(int) + o) % n] *= 0.80
    oil = np.clip((up(spectral(256, 1.5, 4, 26, seed=8), n) - .74) * 4, 0, 1)
    a *= 1 - 0.20 * oil
    alb = np.dstack([a * 1.0, a * 1.005, a * 1.02]); alb[7, :40] = 0.82
    return alb, normal_from(fine * .6 + mid * .5 - crack * .8, 2.6), orm(0.93 - 0.22 * oil - 0.06 * fine)


def tex_concrete():
    n = 1024
    fine = spectral(n, .5, 60, seed=11); mid = spectral(n, 1.6, 2, seed=12)
    a = 0.66 + .12 * (fine - .5) + .22 * (mid - .5)
    groove = np.zeros(n); groove[:5] = 1; groove[-4:] = 1
    g2 = np.maximum(groove[:, None], groove[None, :]); g3 = np.roll(g2, n // 2, 1) * 0.0
    a *= 1 - 0.42 * g2 - g3
    a *= 1 - 0.13 * np.clip((spectral(n, 1.2, 3, 90, seed=13) - .62) * 3, 0, 1)
    a[3, :30] = .84
    return np.dstack([a * 1.0, a * .985, a * .945]), normal_from(fine * .5 + mid * .5 - g2 * .8, 2.0), orm(.88 - .1 * fine)


def tex_stucco():
    n = 1024
    fine = spectral(n, .7, 40, seed=21); mid = spectral(n, 1.7, 2, 40, seed=22)
    streak = np.tile(np.convolve(NP.random(n), np.ones(9) / 9, "same")[None], (n, 1)) * .6 + spectral(n, 1.4, 1, 20, seed=23) * .4
    a = 0.90 + .10 * (fine - .5) + .10 * (mid - .5) - .09 * np.clip((streak - .55) * 3, 0, 1)
    return np.dstack([a, a * .995, a * .98]), normal_from(fine, 3.2), orm(.90 - .08 * mid)


def tex_tile():
    """Big-format slate tile, 0.60 x 0.30 m running bond, as along SE Chavez. 2.4 m repeat."""
    n = 1024; rows, cols = 8, 4; rh, cw = n // rows, n // cols
    y, x = np.mgrid[0:n, 0:n]; r = y // rh
    xs = (x + (r % 2) * cw // 2) % n; c = xs // cw
    tone = NP.random((rows, cols))[r, c]; hue = NP.random((rows, cols))[r, c]
    cloud = spectral(n, 1.3, 3, seed=31); fine = spectral(n, .8, 30, seed=32)
    k = .62 + .55 * tone + .55 * (cloud - .5) + .18 * (fine - .5)
    col = np.dstack([(.43 + .07 * hue) * k, (.285 + .035 * hue) * k, (.225 + .03 * hue) * k])
    edge = np.minimum(np.minimum(y % rh, rh - 1 - y % rh), np.minimum(xs % cw, cw - 1 - xs % cw))
    g = np.clip(1 - (edge - 2) / 2.0, 0, 1)
    col = col * (1 - g[..., None]) + np.array([.17, .155, .145]) * g[..., None]; col[2, :30] = .80
    return col, normal_from(cloud * .7 + fine * .25 - g * .9, 2.6), orm(.48 + .35 * g + .25 * (cloud - .5))


def tex_roof():
    n = 1024
    mid = spectral(n, 1.7, 1, seed=41); fine = spectral(n, .8, 40, seed=42); y, x = np.mgrid[0:n, 0:n]
    seam = np.clip(1 - np.abs((x % 170) - 85) / 2.5, 0, 1); lap = np.clip(1 - np.abs((y % 512) - 256) / 2.0, 0, 1)
    dirt = np.clip((mid - .52) * 2.6, 0, 1)
    a = .87 + .05 * (fine - .5) - .10 * dirt - .15 * np.maximum(seam, lap)
    return np.dstack([a, a * .99, a * .965]), normal_from(seam * .5 + lap * .5 + mid * .3, 2.0), orm(.72 - .2 * dirt)


def tex_metal():
    n = 512
    g = np.tile(spectral(n, .6, 8, seed=51)[:1], (n, 1)) * .5 + spectral(n, 1.2, 3, seed=52) * .5
    a = .90 + .12 * (g - .5)
    return np.dstack([a, a, a]), None, orm(.42 + .25 * (g - .5), .35)


def tex_bark():
    n = 1024; a = np.full((n, n, 3), (.085, .055, .038)); h = np.zeros((n, n))
    for i in range(15000):
        L, w, t = NP.uniform(9, 30), NP.uniform(2.5, 7), NP.uniform(0, math.pi); R = int(L) + 2
        cx, cy = NP.integers(n, size=2); yy, xx = np.mgrid[-R:R + 1, -R:R + 1]
        m = (np.abs(xx * math.cos(t) + yy * math.sin(t)) < L / 2) & (np.abs(-xx * math.sin(t) + yy * math.cos(t)) < w / 2)
        iy, ix = (yy[m] + cy) % n, (xx[m] + cx) % n; s = NP.uniform(.5, 1.5)
        a[iy, ix] = np.array([.30, .185, .115]) * s * (.85 + .3 * NP.random()); h[iy, ix] = i / 15000 * .6 + .4 * NP.random()
    a[1, :30] = .80
    return a, normal_from(h, 2.2), orm(np.full((n, n), .94))


def tex_paint():
    """Worn traffic paint: white, tinted by vertex colour. Upper half tiles along u."""
    n = 1024; S = (n, n)
    wear = spectral(n, .9, 8, seed=61) * .55 + spectral(n, 1.6, 2, 30, seed=62) * .45
    rgb = np.dstack([.90 + .12 * (wear - .5)] * 3); al = np.zeros(S)
    al[: int(n * .56)] = 1.0
    H = lambda v: (1 - v) * n                                   # atlas v -> pixel row
    ada = disc(S, 0, 0, 1) * 0; c = lambda r, a, b: ((r[0] + (r[2] - r[0]) * a) * n, H(r[1] + (r[3] - r[1]) * b))
    x, y = c(PA_ADA, .5, .5); al[int(H(.25)):, : n // 4] = 1.0
    over(rgb, np.pad(np.ones((n // 4, n // 4)), ((n - n // 4, 0), (0, n - n // 4))), (22, 84, 190))
    ada = np.maximum(ada, disc(S, x - 8, y - 74, 17)); ada = np.maximum(ada, disc(S, x - 4, y + 34, 58, 44) * (np.mgrid[0:n, 0:n][1] < x + 46))
    bar = lambda x0, y0, x1, y1, w: raster(S, [[(x0 + dy, y0 - dx), (x1 + dy, y1 - dx), (x1 - dy, y1 + dx)] for dx, dy in
                                               [((x1 - x0) / math.hypot(x1 - x0, y1 - y0) * w, (y1 - y0) / math.hypot(x1 - x0, y1 - y0) * w)]]
                                           + [[(x0 + dy, y0 - dx), (x1 - dy, y1 + dx), (x0 - dy, y0 + dx)] for dx, dy in
                                              [((x1 - x0) / math.hypot(x1 - x0, y1 - y0) * w, (y1 - y0) / math.hypot(x1 - x0, y1 - y0) * w)]], 1)
    for s in ((x - 8, y - 52, x - 4, y + 12, 9), (x - 6, y - 20, x + 34, y - 20, 7), (x - 4, y + 12, x + 42, y + 12, 9), (x + 42, y + 12, x + 62, y + 62, 9), (x + 60, y + 62, x + 84, y + 56, 7)):
        ada = np.maximum(ada, bar(*s))
    over(rgb, ada, (245, 245, 245))
    x, y = c(PA_STOP, .5, .5); al = np.maximum(al, text_mask(S, "STOP", x, y, 236, 120))
    x, y = c(PA_ARROW, .5, .5); al = np.maximum(al, np.maximum(bar(x, y + 100, x, y - 20, 15), raster(S, [[(x, y - 108), (x - 52, y - 14), (x + 52, y - 14)]])))
    x, y = c(PA_FIRE, .5, .5); al = np.maximum(al, text_mask(S, "FIRE LANE - NO PARKING", x, y, 980, 120))
    al *= np.clip((.80 - wear) * 7, 0, 1)
    al[int(H(.25)):, : n // 4] = np.maximum(al[int(H(.25)):, : n // 4], .0)
    return np.dstack([rgb, al]), None, orm(np.full((512, 512), .80))


def tex_cutout():
    n = 1024; S = (n, n); rgb = np.full((n, n, 3), .10); al = np.zeros(S); h = n // 2
    rgb[:h, :h] = (.03, .055, .02); al[:h, :h] = 1.0             # dense clipped hedge
    yy, xx = np.mgrid[-16:17, -16:17]

    def leaf(cx, cy, L, W, t, col, box):
        u, v = xx * math.cos(t) + yy * math.sin(t), -xx * math.sin(t) + yy * math.cos(t)
        m = np.abs(v) < W * np.clip(1 - (u / L) ** 2, 0, 1)
        iy, ix = (yy[m] + cy - box[1]) % box[3] + box[1], (xx[m] + cx - box[0]) % box[2] + box[0]
        rgb[iy, ix] = np.array(col) * (1.12 - .45 * (np.abs(v[m]) < .8))[:, None]; al[iy, ix] = 1.0
    for i in range(5200):
        s = .35 + .9 * i / 5200
        leaf(NP.integers(h), NP.integers(h), NP.uniform(8, 14), NP.uniform(3.5, 6), NP.uniform(0, 6.3), (.13 * s + .03, .27 * s + .03, .05 * s), (0, 0, h, h))
    for k in range(4):                                          # potted plants: 2 x 2 sprites
        bx, by = h + (k % 2) * 256, (k // 2) * 256
        bloom = [(.90, .30, .42), (.95, .80, .20), (.93, .90, .93), (.55, .30, .80)][k]
        for i in range(620):
            f = i / 620; a = NP.uniform(-1.25, 1.25); r = NP.uniform(.15, 1) * 108
            cx, cy = bx + 128 + math.sin(a) * r, by + 236 - math.cos(a) * r * 1.75
            if not (bx + 16 < cx < bx + 240 and by + 16 < cy < by + 240):
                continue
            s = .45 + .75 * f
            leaf(int(cx), int(cy), NP.uniform(9, 15), NP.uniform(3, 5), a + 1.57 + NP.normal(0, .5), (.17 * s, .40 * s, .09 * s), (bx, by, 256, 256))
            if f > .7 and NP.random() < .20:
                for t in range(5):
                    leaf(int(cx), int(cy), 7, 3, t * 1.256, bloom, (bx, by, 256, 256))
    y, x = np.mgrid[0:n, 0:n]
    iron = (y >= h) & (x < h); px = x % 32; ry = y - h                                                         # pickets and rails
    m = iron & ((np.abs(px - 16) < 4) | (np.abs(ry - 40) < 8) | (np.abs(ry - 470) < 8) | (np.abs(ry - 250) < 4)); al[m] = 1; rgb[m] = .055
    wire = (y >= h) & (x >= h); wx, wy = (x - h) % 32, (y - h) % 32
    m = wire & ((np.minimum(wx, 32 - wx) < 3.2) | (np.minimum(wy, 32 - wy) < 3.2)); al[m] = 1; rgb[wire] = .66; rgb[h + 4, h:h + 30] = .83
    return np.dstack([rgb, al]), None, orm(np.full((512, 512), .78))


def tex_storefront():
    n = 2048; S = (n, n); rgb = np.zeros((n, n, 3)); em = np.zeros((n, n, 3)); h = n // 2
    # --- lit supermarket, 10 m x 4 m
    gy = np.linspace(0, 1, h)[:, None]; W = np.ones((1, n))
    rgb[:h] = (np.array([.50, .47, .41]) * (1 - .35 * gy)[..., None]) * W[..., None]
    rgb[: int(h * .30)] = np.array([.40, .385, .35]) * (np.linspace(.65, 1.15, int(h * .30))[:, None, None])
    for i in range(7):                                          # ceiling light rows shrink towards the back
        y = int(h * (.03 + .26 * (i / 6) ** .6)); t = max(3, int(13 - 1.7 * i)); k = 1 - i * .1
        for c in range(-9, 10):
            x = n / 2 + c * 250 * k; w = 82 * k
            rgb[y:y + t, int(max(0, x - w)):int(max(0, min(n, x + w)))] = (1.0, .97, .88)
    fam = [(.46, .20, .16), (.55, .46, .24), (.24, .34, .46), (.28, .38, .25), (.58, .55, .49), (.52, .36, .22), (.36, .28, .38), (.50, .48, .44)]
    wid = [.16, .10, .20, .08, .13, .19, .14]; x = 0.0
    for a, wd in enumerate(wid):                                # gondola ends, freezer doors and open aisles between them
        x0, x1 = int((x + .012) * n), int((x + wd - .03) * n); x += wd; depth = NP.uniform(.55, 1.0); y0, y1 = int(h * (.50 - .13 * depth)), int(h * (.70 + .17 * depth)); rows = 6 if depth > .7 else 5
        rgb[y0 - 8:y1, x0 - 5:x1 + 5] = (.20, .195, .185)
        for q in range(rows):
            ry0 = y0 + int((y1 - y0) * q / rows); ry1 = y0 + int((y1 - y0) * (q + 1) / rows) - 8; u = x0; hue = np.array(fam[int(NP.integers(8))])
            while u < x1 - 4:                                   # a run of one product, then the next
                run = int(NP.integers(3, 11)); w = int(NP.integers(6, 15)); top = ry0 + int(NP.integers(5, 26)); hue = np.array(fam[int(NP.integers(8))]) * .6 + hue * .4
                for _ in range(run):
                    if u >= x1 - 4: break
                    k = NP.uniform(.78, 1.12) * depth; e = min(u + w - 1, x1); rgb[top:ry1, u:e] = hue * k; rgb[top + (ry1 - top) // 3:top + (ry1 - top) * 3 // 5, u:e] = hue * k * .5 + .26 * depth; u += w
            rgb[ry1:ry1 + 4, x0:x1] = (.55, .54, .51)
    fl = int(h * .87); rgb[fl:h] = np.array([.44, .415, .37]) * np.linspace(.75, 1.0, h - fl)[:, None, None] * (.96 + .08 * (np.arange(n) // 64 % 2))[None, :, None]
    for a in range(5):                                          # hanging department signs
        q = int((a + .5) * n / 5 + NP.integers(-60, 60)); rgb[int(h * .285):int(h * .325), q - 80:q + 80] = [(.42, .07, .08), (.14, .24, .17)][a % 2]; rgb[int(h * .30):int(h * .309), q - 56:q + 56] = .75
    blur = rgb[:h].copy()
    for _ in range(9):
        blur = (blur + np.roll(blur, 1, 1) + np.roll(blur, -1, 1) + np.roll(blur, 1, 0) + np.roll(blur, -1, 0)) / 5
    em[:h] = np.clip(blur * np.array([1.0, .90, .72]) * 1.15, 0, 1)
    refl = up(spectral(512, 1.8, 1, 24, seed=70), n)[:h]; tree_ = np.clip((refl - .47 - .22 * (gy - .35)) * 9, 0, 1)[..., None]      # street trees and sky mirrored in the glass
    sky_ = np.array([.50, .60, .68]) * (1 - gy[..., None] * .55); mir = sky_ * (1 - tree_) + np.array([.10, .125, .09]) * tree_
    rgb[:h] = blur * .58 + mir * .26
    rgb[:h] = np.where((blur.min(2) > .72)[..., None] & (gy[..., None] < .30), blur * .95, rgb[:h])              # ceiling lights cut through the reflection
    # --- teal-green window film with pale produce shapes (Hawthorne windows)
    t = np.linspace(0, 1, h)[:, None]; film = (np.array([.16, .47, .38]) * (1 - .35 * t)[..., None]) * np.ones((1, h, 1))
    film *= (.86 + .28 * (up(spectral(256, 1.8, 1, 10, seed=71), h)))[..., None]; pale = np.zeros((h, h))
    for _ in range(46):
        x, y, r = NP.uniform(0, h), NP.uniform(h * .28, h), NP.uniform(24, 92); pale = np.maximum(pale, disc((h, h), x, y, r, r * NP.choice([0, .82, .9])) * NP.uniform(.15, .55))
    for _ in range(26):
        x, y, a, L = NP.uniform(0, h), NP.uniform(h * .3, h), NP.uniform(-2.4, -.7), NP.uniform(80, 210)
        yy, xx = np.mgrid[0:h, 0:h]; u = (xx - x) * math.cos(a) + (yy - y) * math.sin(a); v = -(xx - x) * math.sin(a) + (yy - y) * math.cos(a)
        pale = np.maximum(pale, ((u > 0) & (u < L) & (np.abs(v) < 26 * np.sin(np.clip(u / L, 0, 1) * math.pi))) * NP.uniform(.2, .6))
    film = film * (1 - pale[..., None]) + np.array([.74, .88, .78]) * pale[..., None]
    sky = np.clip((.42 - t) * 2.2, 0, 1)[..., None] * .35; rgb[h:, :h] = film * (1 - sky) + np.array([.62, .72, .80]) * sky
    em[h:, :h] = film * .40
    # --- upper windows: sky over rooftops; spandrel
    q = h // 2; t = np.linspace(0, 1, q)[:, None]; cl = up(spectral(256, 1.9, 1, 20, seed=72), h)[:q]
    s = np.array([.30, .42, .54]) * (1 - t[..., None] * .2) + np.clip((cl - .5) * 3, 0, 1)[..., None] * np.array([.42, .38, .34])
    line = q * .80 + 20 * np.sin(np.arange(h) / 37.) + 14 * np.sin(np.arange(h) / 11.); s = np.where((np.arange(q)[:, None] > line[None])[..., None], np.array([.10, .12, .11]), s)
    rgb[h:h + q, h:] = s; em[h:h + q, h:] = np.array([.42, .33, .20]) * .55
    rgb[h + q:, h:] = np.array([.37, .405, .43]) * (.92 + .16 * up(spectral(256, 1.5, 2, seed=73), h)[:q])[..., None]
    r = np.full((n, n), .10); r[h + q:, h:] = .35; r[h:, :h] = .16
    return rgb, None, orm(r), em


def tex_emissive():
    n = 2048; S = (n, n); rgb = np.full((n, n, 3), .05); em = np.zeros((n, n, 3))
    cols = dict(red=(218, 18, 26), white=(250, 248, 242), warm=(255, 214, 150), led=(236, 243, 255), green=(60, 170, 70), off=(40, 40, 42), deepred=(140, 10, 18), amber=(255, 160, 40))
    for i, k in enumerate(SW_NAMES):
        rgb[: int(n * .07), int(i * n / 16):int((i + 1) * n / 16)] = np.array(cols[k]) / 255
    em[: int(n * .07)] = rgb[: int(n * .07)] * np.where(np.arange(n) // (n // 16) == 5, 0, 1)[None, :, None]

    def panel(r, bg, items):
        x0, x1, y0, y1 = int(r[0] * n), int(r[2] * n), int((1 - r[3]) * n), int((1 - r[1]) * n)
        shp = (y1 - y0, x1 - x0); p = np.ones(shp + (3,)) * np.array(bg) / 255
        for m, c in items(shp):
            over(p, m, c)
        rgb[y0:y1, x0:x1] = p; em[y0:y1, x0:x1] = p
    w = (250, 249, 245)
    panel(EM_PYLON, (200, 16, 24), lambda s: [(text_mask(s, "Fred Meyer", s[1] / 2, s[0] * .36, s[1] * .86), w),
                                             (raster(s, [[(60, s[0] * .62), (s[1] - 60, s[0] * .62), (s[1] - 60, s[0] * .635)], [(60, s[0] * .62), (s[1] - 60, s[0] * .635), (60, s[0] * .635)]], 1), w),
                                             (text_mask(s, "FOOD  \u2022  HOME  \u2022  APPAREL", s[1] / 2, s[0] * .74, s[1] * .80), w), (text_mask(s, "PHARMACY  \u2022  GARDEN", s[1] / 2, s[0] * .87, s[1] * .60), w)])
    panel(EM_RAMP, (176, 18, 30), lambda s: [(text_mask(s, "ROOFTOP", s[1] * .36, s[0] * .30, s[1] * .52), w), (text_mask(s, "PARKING", s[1] * .36, s[0] * .55, s[1] * .52), w),
                                            (text_mask(s, "AVAILABLE", s[1] * .36, s[0] * .78, s[1] * .48), w),
                                            (raster(s, [[(s[1] * .93, s[0] * .20), (s[1] * .93, s[0] * .55), (s[1] * .76, s[0] * .20)], [(s[1] * .70, s[0] * .72), (s[1] * .75, s[0] * .80), (s[1] * .88, s[0] * .40)], [(s[1] * .70, s[0] * .72), (s[1] * .88, s[0] * .40), (s[1] * .83, s[0] * .32)]]), w)])
    panel(EM_GARDEN, (38, 92, 46), lambda s: [(text_mask(s, "GARDEN CENTER", s[1] / 2, s[0] / 2, s[1] * .86), w)])
    return rgb, None, orm(np.full((512, 512), .32)), em


def load_img(name, a, noncolor):
    p = TMP / f"v15c2_{name}.png"
    write_png(p, a)
    im = bpy.data.images.load(str(p)); im.name = name
    if noncolor:
        im.colorspace_settings.name = "Non-Color"
    im.pack()
    return im


def make_materials():
    spec = {"FM_Asphalt": tex_asphalt, "FM_Concrete": tex_concrete, "FM_Stucco": tex_stucco, "FM_TileBase": tex_tile, "FM_RoofMembrane": tex_roof,
            "FM_Metal": tex_metal, "FM_BarkDust": tex_bark, "FM_Paint": tex_paint, "FM_Cutout": tex_cutout, "FM_Storefront": tex_storefront,
            "FM_Emissive": tex_emissive, "FM_GlassClear": None}
    mats = {}
    for name, fn in spec.items():
        m = bpy.data.materials.new(name); m.use_nodes = True; nt = m.node_tree; bs = nt.nodes["Principled BSDF"]; L = nt.links.new
        vc = nt.nodes.new("ShaderNodeVertexColor"); vc.layer_name = "Color"
        if fn is None:
            L(vc.outputs["Color"], bs.inputs["Base Color"]); L(vc.outputs["Alpha"], bs.inputs["Alpha"]); bs.inputs["Roughness"].default_value = .08
            mats[name] = m; continue
        t = fn(); node = lambda im: (lambda q: (setattr(q, "image", im), q)[1])(nt.nodes.new("ShaderNodeTexImage"))
        alb = node(load_img(name + "_albedo", t[0], False)); mx = nt.nodes.new("ShaderNodeMix"); mx.data_type = "RGBA"; mx.blend_type = "MULTIPLY"; mx.inputs[0].default_value = 1.0
        L(alb.outputs["Color"], mx.inputs[6]); L(vc.outputs["Color"], mx.inputs[7]); L(mx.outputs[2], bs.inputs["Base Color"])
        if t[0].shape[2] == 4:
            L(alb.outputs["Alpha"], bs.inputs["Alpha"])
        if t[1] is not None:
            nm = nt.nodes.new("ShaderNodeNormalMap"); L(node(load_img(name + "_normal", t[1], True)).outputs["Color"], nm.inputs["Color"]); L(nm.outputs["Normal"], bs.inputs["Normal"])
        sep = nt.nodes.new("ShaderNodeSeparateColor"); L(node(load_img(name + "_orm", t[2], True)).outputs["Color"], sep.inputs[0])
        L(sep.outputs[1], bs.inputs["Roughness"]); L(sep.outputs[2], bs.inputs["Metallic"])
        if len(t) > 3:
            L(node(load_img(name + "_emission", t[3], False)).outputs["Color"], bs.inputs["Emission Color"]); bs.inputs["Emission Strength"].default_value = 1.0
        mats[name] = m
        print("  material", name, flush=True)
    return mats


# ------------------------------------------------------------------------------------------------ markers
MARK = []


def mark(name, pos, yaw=0.0, scale=(1, 1, 1), basis=None):
    MARK.append((name, tuple(pos), np.array(Matrix.Rotation(yaw, 3, "Y")) if basis is None else basis, scale))


def solid(x0, x1, y0, y1, z0, z1):
    mark(f"BOX_{len(MARK):03d}", ((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2), 0.0, (x1 - x0, y1 - y0, z1 - z0))


# ------------------------------------------------------------------------------------------------ the store
X_W, X_MID, X_E = -160.9, -99.5, -53.35             # west face, deck / sales-floor wall, Chavez face
Z_S, Z_N = -167.95, -239.4                           # Hawthorne face, north wall of the sales floor
RAMP_X, RAMP_Z0, RAMP_Z1 = -155.3, -246.0, -198.0    # ramp rises southwards between these
ENT_S, ENT_N = (-93.3, -82.7), (-77.0, -66.4)        # entrance bays on Hawthorne and on the lot
VEST_D = 4.8


def ramp_y(z):
    t = min(1, max(0, (z - RAMP_Z0) / (RAMP_Z1 - RAMP_Z0))); g = dem(-158, RAMP_Z0) + LOT
    return g + (DECK - g) * t


def sliding_doors(w, c, floor, glass_h=2.35):
    """A pair of bi-parting doors standing open 1.9 m, in a white storefront frame."""
    for s in (-1, 1):
        a, b = sorted((c + s * .95, c + s * 2.0))
        quad("FM_GlassClear", [w.p(a, floor + .1, -.03), w.p(b, floor + .1, -.03), w.p(b, floor + glass_h, -.03), w.p(a, floor + glass_h, -.03)], (.20, .27, .28, .17))
        for u in (a, b - .07):
            w.b("FM_Metal", u, u + .07, floor, floor + glass_h, -.06, .02, ALU, top=False)
        w.b("FM_Metal", a, b, floor, floor + .16, -.06, .02, ALU, ends=False)
        w.q("FM_Emissive", (a + b) / 2 - .16, (a + b) / 2 + .16, floor + 1.42, floor + 1.60, -.01, WHITE, SW["red"])
    w.b("FM_Metal", c - 2.0, c + 2.0, floor + glass_h, floor + glass_h + .22, -.10, .06, ALU)


def vestibule(w, u0, u1, head, floor):
    """Walk-in lobby behind the entrance: tiled floor, lit ceiling, cart rows, and the store beyond the inner doors."""
    D = -VEST_D; P = w.p
    quad("FM_Concrete", [P(u0, floor, 0), P(u1, floor, 0), P(u1, floor, D), P(u0, floor, D)], srgb(222, 208, 186))
    quad("FM_Stucco", [P(u0, head, D), P(u1, head, D), P(u1, head, .02), P(u0, head, .02)], srgb(238, 232, 220))
    w.q("FM_Storefront", u0, u1, floor, head, D, WHITE, sub(SF_SHOP, .05, 0, .98, 1))
    for u in np.linspace(u0 + .2, u1 - .2, 7):
        w.b("FM_Metal", u - .05, u + .05, floor, head, D, D + .10, ALU, top=False)
    w.b("FM_Metal", u0, u1, floor + 2.35, floor + 2.5, D, D + .10, ALU, ends=False)
    quad("FM_Stucco", [P(u0, floor, 0), P(u0, floor, D), P(u0, head, D), P(u0, head, 0)], srgb(236, 226, 206))
    quad("FM_Stucco", [P(u1, floor, D), P(u1, floor, 0), P(u1, head, 0), P(u1, head, D)], srgb(236, 226, 206))
    for i in range(3):
        for d in (-1.3, -3.3):
            u = u0 + (u1 - u0) * (i + .5) / 3
            quad("FM_Emissive", [P(u - .8, head - .02, d - .2), P(u + .8, head - .02, d - .2), P(u + .8, head - .02, d + .2), P(u - .8, head - .02, d + .2)], WHITE, SW["warm"])
    yaw = math.atan2(w.u[0], w.u[2])
    for side in (u0 + .62, u1 - .62):
        for i in range(5):
            cart(P(side, floor, -1.55 - .30 * i), yaw + math.pi / 2, i == 0)


def cart(at, yaw, full=True):
    """Nested wire cart, about 60 triangles. Faces +z locally."""
    R = np.array(Matrix.Rotation(yaw, 3, "Y")); q = lambda x, y, z: V(*at) + R @ V(x, y, z); w = GALV
    top, bot = 1.0, .52
    rim = [q(-.27, top, .45), q(.27, top, .45), q(.29, top, -.42), q(-.29, top, -.42)]
    low = [q(-.19, bot + .05, .38), q(.19, bot + .05, .38), q(.24, bot, -.36), q(-.24, bot, -.36)]
    for i in range(4):
        j = (i + 1) % 4
        quad("FM_Cutout", [low[i], low[j], rim[j], rim[i]], WHITE, sub(CU_WIRE, 0, 0, .85, .6))
    quad("FM_Cutout", low, WHITE, sub(CU_WIRE, 0, 0, .6, .8))
    for s in (-1, 1):
        cyl("FM_Metal", q(s * .25, .14, -.40), q(s * .25, 1.02, -.46), .014, .014, 3, w, cap=False)
        cyl("FM_Metal", q(s * .25, .14, -.40), q(s * .19, .16, .40), .014, .014, 3, w, cap=False)
        if full:
            for z in (-.38, .38):
                box("FM_Metal", q(s * .22, .06, z), (.035, .12, .12), BLACK, yaw, "b")
    cyl("FM_Metal", q(-.28, 1.03, -.48), q(.28, 1.03, -.48), .022, .022, 4, RED, cap=False)


def bollard(x, z, lift=WALK, col=YELLOW):
    y = dem(x, z) + lift
    cyl("FM_Metal", (x, y - .1, z), (x, y + 1.0, z), .085, .085, 8, col)
    cyl("FM_Metal", (x, y + .72, z), (x, y + .84, z), .089, .089, 8, WHITE, cap=False)
    mark(f"BOLLARD_{len(MARK):03d}", (x, y, z))


def build_store():
    global OBJ
    OBJ = "FM_Store"
    # --- SE Chavez elevation: a 7.7 m corner bay, then eight bays alternating olive and orange
    w = Wall((X_E, Z_S), (X_E, Z_N)); top = B + 10.0
    edges = [0.0, 7.9] + [7.9 + (w.L - 7.9) * i / 8 for i in range(1, 9)]
    shop_bay(w, .5, 7.4, ORANGE, top)
    for a, b in ((.95, 3.35), (4.45, 6.85)):
        small_window(w, a, b, B + 5.0, B + 6.9); small_window(w, a, b, B + 7.55, B + 9.0)
        canopy(w, a - .15, b + .15, B + 7.02, .55)
    for i in range(1, 9):
        blank_bay(w, edges[i] + .5, edges[i + 1] - .5, OLIVE if i % 2 else ORANGE, top)
    for i, u in enumerate(edges):
        u = min(max(u, .5), w.L - .5); pilaster(w, u, .5, top, 0 < i)
    frieze(w, -.14, w.L, top, TOP_MAIN)
    letters(w, "Fred Meyer", 4.05, B + 10.75, 7.3, .15, .22, res=3)

    # --- SE Hawthorne elevation, sales floor
    w = Wall((X_MID, Z_S), (X_E, Z_S)); U = lambda x: x - X_MID
    shop_bay(w, .5, U(ENT_S[0]) - .5, SALMON, top)
    xs = np.linspace(ENT_S[1], X_E, 5)
    for i, c in enumerate((SALMON, OLIVE, ORANGE, ORANGE)):
        shop_bay(w, U(xs[i]) + .5, U(xs[i + 1]) - .5, c, top)
    a, b = U(xs[3]) + .9, U(xs[4]) - .9; m = (a + b) / 2
    for a0, b0 in ((a, m - .45), (m + .45, b)):
        small_window(w, a0, b0, B + 5.0, B + 6.9); small_window(w, a0, b0, B + 7.55, B + 9.0); canopy(w, a0 - .12, b0 + .12, B + 7.02, .55)
    for u in [.5] + [U(x) for x in xs[1:-1]] + [w.L - .5]:
        pilaster(w, u, .5, top)
    e0, e1 = U(ENT_S[0]), U(ENT_S[1]); mid = (e0 + e1) / 2
    frieze(w, 0, e0 - .5, top, TOP_MAIN); frieze(w, e1 + .5, w.L + .14, top, TOP_MAIN)
    # Entrance: tall white piers, olive field, arched white parapet, steel grid with a fin
    for u in (e0, e1):
        w.b("FM_Stucco", u - .75, u + .75, B + 1.25, B + 11.9, -.2, .42, CREAM); tile_base(w, u - .78, u + .78, B + 1.25, .47)
    w.b("FM_Stucco", e0 + .75, e1 - .75, B + 3.55, B + 11.3, .0, .10, OLIVE, ends=False, top=False, bottom=True)
    N = 10; arc = [(e0 + .75 + (e1 - e0 - 1.5) * i / N, B + 11.3 + 1.7 * math.sin(math.pi * i / N) ** .8) for i in range(N + 1)]
    for (u0, v0), (u1, v1) in zip(arc, arc[1:]):
        quad("FM_Stucco", [w.p(u0, B + 10.6, .36), w.p(u1, B + 10.6, .36), w.p(u1, v1 + .25, .36), w.p(u0, v0 + .25, .36)], CREAM)
        quad("FM_Stucco", [w.p(u1, B + 10.6, -.3), w.p(u0, B + 10.6, -.3), w.p(u0, v0 + .25, -.3), w.p(u1, v1 + .25, -.3)], CREAM)
        quad("FM_Metal", [w.p(u0, v0 + .26, .42), w.p(u1, v1 + .26, .42), w.p(u1, v1 + .26, -.34), w.p(u0, v0 + .26, -.34)], ALU)
    w.b("FM_Stucco", mid - .32, mid + .32, B + 4.7, B + 10.6, .1, .95, CREAM, bottom=True)
    for u in (mid - 3.1, mid - 1.15, mid + 1.15, mid + 3.1):
        w.b("FM_Metal", u - .07, u + .07, B + 4.9, B + 9.3, .1, .62, GALV, bottom=True)
    for v in (4.9, 6.1, 7.3, 8.5, 9.3):
        w.b("FM_Metal", mid - 3.2, mid + 3.2, B + v - .07, B + v + .07, .12, .66, GALV, bottom=True)
    fl = dem((ENT_S[0] + ENT_S[1]) / 2, Z_S) + WALK + .015
    vestibule(w, e0 + .75, e1 - .75, B + 3.55, fl)
    sliding_doors(w, mid - 2.35, fl); sliding_doors(w, mid + 2.35, fl)
    w.q("FM_GlassClear", e0 + .75, e1 - .75, fl + 2.57, B + 3.3, -.03, (.20, .27, .28, .17))
    w.b("FM_Metal", e0 + .75, e1 - .75, B + 3.3, B + 3.55, -.1, .10, ALU)
    w.b("FM_Metal", mid - .35, mid + .35, fl, B + 3.3, -.08, .03, ALU, top=False)
    canopy(w, e0 + .8, e1 - .8, B + 3.62, 1.7)
    letters(w, "Fred Meyer", U(xs[2]), B + 10.78, 7.3, .15, .22, res=3)
    letters(w, "FOOD  \u2022  HOME  \u2022  APPAREL", U((xs[0] + xs[1]) / 2) + .15, B + 8.6, 5.0, .08, .06, "white", GREY, 1)
    letters(w, "PHARMACY", U((xs[1] + xs[2]) / 2), B + 8.6, 3.9, .08, .06, "white", GREY, 1)

    # --- roof-deck podium: Hawthorne side and the SE 38th ramp wall
    w = Wall((X_W, Z_S), (X_MID, Z_S)); pt = B + 5.0
    kinds = "GWOWWOWG"; E = [w.L * i / 8 for i in range(9)]
    for i, k in enumerate(kinds):
        a, b = E[i] + .4, E[i + 1] - .4
        if k == "W": shop_bay(w, a, b, OLIVE, pt, SF_VINYL, 3.35)
        else: blank_bay(w, a, b, OLIVE if k == "G" else ORANGE, pt, 3.35)
    for i, u in enumerate(E): pilaster(w, min(max(u, .4), w.L - .4), .4, pt, 0 < i < 8)
    frieze(w, -.1, w.L, pt, TOP_DECK_PARAPET, .10)
    w = Wall((X_W, -246.0), (X_W, Z_S))
    seg = [RAMP_Z0 + (RAMP_Z1 - RAMP_Z0) * i / 6 for i in range(7)] + [-188, -178, Z_S]
    for z0, z1 in zip(seg, seg[1:]):
        u0, u1 = z0 + 246.0, z1 + 246.0; h0, h1 = min(ramp_y(z0) + 1.1, TOP_DECK_PARAPET), min(ramp_y(z1) + 1.1, TOP_DECK_PARAPET); c = [mul(OLIVE, .86)] * 2 + [OLIVE] * 2
        quad("FM_Stucco", [w.p(u0, B - 1.2, 0), w.p(u1, B - 1.2, 0), w.p(u1, h1, 0), w.p(u0, h0, 0)], c)
        quad("FM_Stucco", [w.p(u1, B - 1.2, -.25), w.p(u0, B - 1.2, -.25), w.p(u0, h0, -.25), w.p(u1, h1, -.25)], mul(CREAM, .8))
        quad("FM_Concrete", [w.p(u0, h0, .04), w.p(u1, h1, .04), w.p(u1, h1, -.29), w.p(u0, h0, -.29)], WHITE)
        w.q("FM_Stucco", u1 - .03, u1 + .03, B - .6, h1 - .1, .006, mul(OLIVE, .45), grime=False)
    # ramp surface and its inner wall
    zs = np.linspace(RAMP_Z0, RAMP_Z1, 9)
    for z0, z1 in zip(zs, zs[1:]):
        quad("FM_Asphalt", [(X_W + .2, ramp_y(z1), z1), (RAMP_X, ramp_y(z1), z1), (RAMP_X, ramp_y(z0), z0), (X_W + .2, ramp_y(z0), z0)], mul(WHITE, 1.05))
    iw = Wall((RAMP_X, RAMP_Z1 - .0), (RAMP_X, -239.9))
    for z0, z1 in zip(np.linspace(-198, -239.9, 6), np.linspace(-198, -239.9, 6)[1:]):
        iw.b("FM_Stucco", -198 - z0, -198 - z1, B - .8, TOP_DECK_PARAPET, -.25, 0, CREAM, ends=(z0 == -198))
        quad("FM_Stucco", [(RAMP_X + .25, DECK, z0), (RAMP_X + .25, DECK, z1), (RAMP_X + .25, TOP_DECK_PARAPET, z1), (RAMP_X + .25, TOP_DECK_PARAPET, z0)][::1], mul(CREAM, .85))

    # --- deck surface, and the walls that rise from it
    for x0, x1, z0, z1 in ((RAMP_X + .2, X_MID, -241.5, RAMP_Z1), (X_W + .2, X_MID, RAMP_Z1, Z_S - .3)):
        nx, nz = 5, 4
        for i in range(nx):
            for j in range(nz):
                a, b = x0 + (x1 - x0) * i / nx, x0 + (x1 - x0) * (i + 1) / nx; c, d = z0 + (z1 - z0) * j / nz, z0 + (z1 - z0) * (j + 1) / nz
                quad("FM_Asphalt", [(a, DECK, d), (b, DECK, d), (b, DECK, c), (a, DECK, c)], mul(WHITE, .92 + .12 * RNG.random()))
    w = Wall((X_MID, Z_N), (X_MID, Z_S))
    w.q("FM_Stucco", 0, w.L, DECK, DECK + 1.1, .03, mul(OLIVE, .9)); w.q("FM_Stucco", 0, w.L, DECK + 1.1, TOP_MAIN - 1.5, 0, OLIVE); joints(w, 0, w.L, [DECK + 3.3], [], 0, OLIVE, 0, 0)
    frieze(w, 0, w.L, TOP_MAIN - 1.5, TOP_MAIN, .06)
    for u in np.linspace(.6, w.L - .6, 8):
        w.b("FM_Stucco", u - .35, u + .35, DECK, TOP_MAIN - 1.5, 0, .12, CREAM, top=False)
    deck_entrance(w)
    # north wall of the sales floor, above the low stockrooms
    w = Wall((X_E, Z_N), (X_MID, Z_N)); w.q("FM_Stucco", 0, w.L, B - 1, TOP_MAIN - 1.5, 0, OLIVE); joints(w, 0, w.L, [B + 7.6], [], 0, OLIVE, 0, 0); frieze(w, -.1, w.L, TOP_MAIN - 1.5, TOP_MAIN, .10)
    tile_base(w, 0, 5.05, B + 1.25)
    for u in np.linspace(.6, w.L - .6, 6):
        w.b("FM_Stucco", u - .5, u + .5, B + 1.25, TOP_MAIN - 1.5, 0, .12, CREAM, top=False)

    # --- sales-floor roof: membrane, skylights and rooftop units where the ortho shows them
    ry = B + 10.75
    quad("FM_RoofMembrane", [(X_MID + .3, ry, Z_S - .3), (X_E - .3, ry, Z_S - .3), (X_E - .3, ry, Z_N + .3), (X_MID + .3, ry, Z_N + .3)], WHITE)
    for px, py in ((790, 1068), (850, 1068), (925, 1068), (1072, 1068), (1145, 1068), (815, 1122), (890, 1122), (950, 1122), (1183, 1122), (790, 1173), (852, 1173), (926, 1173), (1072, 1173), (1146, 1173),
                   (890, 1223), (1110, 1223), (1183, 1223), (852, 1276), (926, 1276), (1000, 1276), (1072, 1276), (1146, 1276), (890, 1329), (962, 1329), (1035, 1329), (1108, 1329), (1183, 1329), (887, 1437), (960, 1437), (1035, 1437), (1108, 1437)):
        x, z = -175.4 + px * .1005, -377.4 + py * .1429
        box("FM_Metal", (x, ry + .18, z), (1.3, .36, 1.3), ALU, 0, "bt"); quad("FM_Storefront", [(x - .6, ry + .37, z + .6), (x + .6, ry + .37, z + .6), (x + .6, ry + .37, z - .6), (x - .6, ry + .37, z - .6)], WHITE, SF_GREY)
    for px, py, sx, sz in ((1005, 1048, 3.6, 2.2), (1075, 1035, 2.4, 2.0), (1080, 1128, 3.0, 4.6), (1005, 1243, 3.6, 2.4), (1005, 1348, 3.6, 2.4), (925, 1382, 3.0, 5.0), (840, 1405, 2.8, 2.0), (1130, 1400, 3.2, 2.4), (985, 985, 2.0, 1.6)):
        hvac(-175.4 + px * .1005, -377.4 + py * .1429, ry, sx, sz)
    for sx, sz, l, d in ((-76, -203, 15, 0), (-76, -211, 15, 0), (-83.5, -207, 8, 1), (-68.5, -207, 8, 1)):      # louvred screen round the big unit
        box("FM_Metal", (sx, ry + 1.25, sz), (.12, 2.0, l) if d else (l, 2.0, .12), GREY_PANEL, 0, "b")
    build_north_wing()


def hvac(x, z, y, sx, sz):
    box("FM_Metal", (x, y + .15, z), (sx + .1, .3, sz + .1), DARK, 0, "bt"); box("FM_Metal", (x, y + .95, z), (sx, 1.3, sz), GALV, 0, "b")
    n = 2 if sz > 3 or sx > 3 else 1
    for i in range(n):
        o = (i - (n - 1) / 2) * 1.5; cx, cz = (x, z + o) if sz > sx else (x + o, z)
        cyl("FM_Metal", (cx, y + 1.6, cz), (cx, y + 1.82, cz), .55, .55, 10, DARK)
    for k in (.45, .75, 1.05, 1.35):
        box("FM_Metal", (x, y + k, z + sz / 2 + .015), (sx * .8, .12, .03), DARK, 0, "nbwe")
    cyl("FM_Metal", (x + sx / 2, y + .5, z), (x + sx / 2 + 1.3, y + .12, z), .05, .05, 4, GALV, cap=False)


def deck_entrance(w):
    """Roof-level doors under the red barrel canopy."""
    z0, z1 = -211.0, -197.5; x0 = -107.3; y = DECK; t = y + 3.5
    f = Wall((x0, z0), (x0, z1)); glazing(f, .0, f.L, y, t, SF_SHOP, 6, [y + 2.5], d=-.05)
    for q in (Wall((X_MID, z0), (x0, z0)), Wall((x0, z1), (X_MID, z1))):
        glazing(q, 0, q.L, y, t, SF_SHOP, 3, [y + 2.5], d=-.05)
    quad("FM_RoofMembrane", [(x0 - .3, t + .3, z1 + .3), (X_MID, t + .3, z1 + .3), (X_MID, t + .3, z0 - .3), (x0 - .3, t + .3, z0 - .3)], WHITE)
    for a, b in (((X_MID, z0 - .3), (x0 - .3, z0 - .3)), ((x0 - .3, z0 - .3), (x0 - .3, z1 + .3)), ((x0 - .3, z1 + .3), (X_MID, z1 + .3))):
        q = Wall(a, b); q.q("FM_Metal", 0, q.L, t - .02, t + .32, 0, ALU)
    n = 8; c = (z0 + z1) / 2; r = 2.6; P = [(c - r * math.cos(math.pi * i / n), t - .6 + 1.5 * math.sin(math.pi * i / n)) for i in range(n + 1)]
    for (a, ya), (b, yb) in zip(P, P[1:]):
        quad("FM_Metal", [(x0 - 2.4, ya, a), (x0 - 2.4, yb, b), (x0, yb, b), (x0, ya, a)][::-1], RED); quad("FM_Metal", [(x0 - 2.4, ya - .04, a), (x0 - 2.4, yb - .04, b), (x0, yb - .04, b), (x0, ya - .04, a)], mul(RED, .6))
        quad("FM_Metal", [(x0 - 2.4, t - .6, a), (x0 - 2.4, t - .6, b), (x0 - 2.4, yb, b), (x0 - 2.4, ya, a)], RED)
    for z in (c - r, c + r): cyl("FM_Metal", (x0 - 2.3, y, z), (x0 - 2.3, t - .6, z), .07, .07, 6, ALU, cap=False)
    letters(w, "Fred Meyer", (z0 + z1) / 2 - Z_N, y + 5.0, 6.2, .02, .16, res=1)


def build_north_wing():
    top = TOP_NORTH
    # stockrooms behind the garden centre, following the surveyed outline from east to west
    chain = [(-84.9, -247.35), (-115.3, -247.4), (-115.3, -251.45), (-142.4, -251.5), (-144.2, -244.3), (-145.1, -243.3), (-151.4, -246.2), (-154.4, -239.9), (RAMP_X, -239.9)]
    for a, b in zip(chain, chain[1:]):
        w = Wall(a, b); w.q("FM_Stucco", 0, w.L, B - 1, top - .3, 0, LIME if w.L > 20 else OLIVE); w.b("FM_Metal", 0, w.L, top - .32, top, -.3, .06, ALU)
        if w.L > 10: w.b("FM_Concrete", 0, w.L, B - 1, B + .9, 0, .05, WHITE, ends=False); joints(w, 0, w.L, [B + 2.9], [u for u in np.arange(3, w.L, 5)], 0, OLIVE, B + .9, top - .35)
    poly_flat("FM_RoofMembrane", [(-63.0, -239.4), (X_MID, -239.4), (X_MID, -241.5), (RAMP_X + .2, -241.5), (-154.4, -239.9), (-151.4, -246.2), (-145.1, -243.3), (-144.2, -244.3), (-142.4, -251.5), (-115.3, -251.45), (-115.3, -247.4), (-63.0, -247.3)], top - .06)
    w = Wall((RAMP_X, -241.5), (X_MID, -241.5)); w.q("FM_Stucco", 0, w.L, DECK, top, 0, CREAM); w.b("FM_Metal", 0, w.L, top - .05, top + .05, -.3, .05, ALU)
    for px, py, sx, sz in ((395, 925, 5.4, 2.0), (490, 925, 3.4, 1.8), (865, 940, 5.0, 1.6)): hvac(-175.4 + px * .1005, -377.4 + py * .1429, top - .06, sx, sz)
    # low electrical room in the notch by SE Chavez
    for a, b in (((-58.4, -239.4), (-58.4, -247.15)), ((-58.4, -247.15), (-63.0, -247.2))):
        w = Wall(a, b); w.q("FM_Stucco", 0, w.L, B - 1, B + 4.1, 0, OLIVE); w.b("FM_Metal", -.05, w.L, B + 3.95, B + 4.15, -.3, .06, ALU); tile_base(w, 0, w.L, B + 1.0)
    quad("FM_RoofMembrane", [(-63, B + 4.1, -239.4), (-58.4, B + 4.1, -239.4), (-58.4, B + 4.1, -247.1), (-63, B + 4.1, -247.2)], WHITE)
    # glass box at the lot
    gt = TOP_GLASS; x0, x1, zn = -84.9, -63.0, -257.55
    quad("FM_RoofMembrane", [(x0, gt - .05, -247.3), (x1, gt - .05, -247.3), (x1, gt - .05, zn), (x0, gt - .05, zn)], WHITE)
    for i in range(8):
        x, z = -81.5 + (i % 4) * 5.2, -250 if i < 4 else -254.5
        box("FM_Metal", (x, gt + .12, z), (1.3, .34, 1.3), ALU, 0, "bt"); quad("FM_Storefront", [(x - .6, gt + .3, z + .6), (x + .6, gt + .3, z + .6), (x + .6, gt + .3, z - .6), (x - .6, gt + .3, z - .6)], WHITE, SF_GREY)

    def curtain(w, u0, u1, n):
        glazing(w, u0, u1, B + .1, gt - .28, SF_SHOP, n, [B + 1.0, B + 2.45, B + 4.0, B + 4.75], d=-.06, bar=.09, span=[(B + .1, B + 1.0), (B + 4.0, gt - .28)])
        w.q("FM_Concrete", u0, u1, B - 1, B + .12, .02)
        w.b("FM_Metal", u0 - .03, u1 + .03, gt - .28, gt + .06, -.3, .05, ALU)
    w = Wall((x1, -247.2), (x1, zn)); curtain(w, 0, w.L, 6)
    w = Wall((x0, zn), (x0, -247.35)); w.q("FM_Stucco", 0, w.L, B - 1, gt, 0, GREY_PANEL); w.b("FM_Metal", 0, w.L, gt - .28, gt + .06, -.3, .05, ALU)
    w = Wall((x1, zn), (x0, zn)); e0, e1 = x1 - ENT_N[1], x1 - ENT_N[0]; curtain(w, 0, e0, 2); curtain(w, e1, w.L, 5)
    fl = dem(-71.7, zn) + WALK + .015; head = fl + 3.3
    w.q("FM_Storefront", e0, e1, head, gt - .28, -.04, WHITE, SF_GREY); w.b("FM_Metal", e0 - .05, e1 + .05, gt - .28, gt + .06, -.3, .05, ALU)
    for u in (e0, e1): w.b("FM_Metal", u - .1, u + .1, fl - .5, gt, -.1, .08, ALU)
    vestibule(w, e0, e1, head, fl); m = (e0 + e1) / 2
    sliding_doors(w, m - 2.6, fl); sliding_doors(w, m + 2.6, fl); w.b("FM_Metal", m - .6, m + .6, fl, fl + 2.57, -.08, .03, ALU)
    w.q("FM_GlassClear", e0, e1, fl + 2.57, head, -.03, (.20, .27, .28, .17))
    # red entrance canopy with the channel letters standing on it
    cv = head + .15; quad("FM_Metal", [w.p(e0 - .6, cv, 0), w.p(e1 + .6, cv, 0), w.p(e1 + .6, cv, 2.7), w.p(e0 - .6, cv, 2.7)], mul(ALU, .8))
    w.b("FM_Metal", e0 - .6, e1 + .6, cv, cv + .45, 0, 2.7, RED)
    for u in np.linspace(e0 + .6, e1 - .6, 5): quad("FM_Emissive", [w.p(u - .3, cv - .015, 1.2), w.p(u + .3, cv - .015, 1.2), w.p(u + .3, cv - .015, 1.5), w.p(u - .3, cv - .015, 1.5)], WHITE, SW["warm"])
    for u in (e0 - .35, e1 + .35): cyl("FM_Metal", w.p(u, fl - .2, 2.45), w.p(u, cv, 2.45), .09, .09, 8, ALU, cap=False)
    letters(w, "Fred Meyer", m, cv + 1.13, 7.2, 2.3, .2, res=3)


def build_garden_and_dock():
    global OBJ
    OBJ = "FM_Garden"
    g = lambda x, z: dem(x, z) + WALK
    gx0, gx1, gz0, zr = -126.7, -85.1, -257.2, lambda x: -251.5 if x < -115.3 else -247.45
    for a, b in ((gx0, -115.3), (-115.3, gx1)): drape("FM_Concrete", a, b, gz0, zr((a + b) / 2), WALK, 5.5, srgb(214, 206, 194))
    # greenhouse: two translucent gables on steel
    bays = [gx0, -114.6, -102.5]
    for a, b in zip(bays, bays[1:]):
        m = (a + b) / 2; zb = zr(m + 3 if m > -116 else m) ; e, r = B + 3.9, B + 5.35
        for i in range(4):
            z0, z1 = gz0 + (zb - gz0) * i / 4, gz0 + (zb - gz0) * (i + 1) / 4; c = (.80, .90, .84, .62 if i % 2 else .70)
            quad("FM_GlassClear", [(a, e, z1), (m, r, z1), (m, r, z0), (a, e, z0)], c); quad("FM_GlassClear", [(m, r, z1), (b, e, z1), (b, e, z0), (m, r, z0)], c)
        for z in (gz0, (gz0 + zb) / 2, zb - .1):
            for p, q in (((a, e, z), (m, r, z)), ((m, r, z), (b, e, z)), ((a, e, z), (b, e, z))): cyl("FM_Metal", p, q, .05, .05, 4, ALU, cap=False)
        face("FM_GlassClear", [(b, e, gz0), (a, e, gz0), (m, r, gz0)], [(0, 0), (1, 0), (.5, 1)], (.80, .90, .84, .6))
        for x in (a, m, b): cyl("FM_Metal", (x, g(x, gz0) - .1, gz0), (x, e if x != m else e, gz0), .06, .06, 5, ALU, cap=False)
    # open trellis
    for x in np.linspace(-102.5, gx1, 6):
        box("FM_Metal", (x, B + 3.95, (gz0 - 247.45) / 2), (.14, .26, 9.75), DARK, 0, "ns"); cyl("FM_Metal", (x, g(x, gz0) - .1, gz0), (x, B + 3.85, gz0), .07, .07, 5, DARK, cap=False)
    for z in np.linspace(gz0, -247.8, 7): box("FM_Metal", (-93.8, B + 4.15, z), (17.5, .14, .10), DARK, 0, "we")
    # black iron fence with a gate gap, chain-link return
    def fence(x0, z0, x1, z1, reg, h=2.35):
        n = max(1, round(math.hypot(x1 - x0, z1 - z0) / 2.4))
        for i in range(n):
            a, b = (x0 + (x1 - x0) * i / n, z0 + (z1 - z0) * i / n), (x0 + (x1 - x0) * (i + 1) / n, z0 + (z1 - z0) * (i + 1) / n)
            quad("FM_Cutout", [(a[0], g(*a), a[1]), (b[0], g(*b), b[1]), (b[0], g(*b) + h, b[1]), (a[0], g(*a) + h, a[1])], WHITE, reg)
            box("FM_Metal", (a[0], g(*a) + h / 2 + .03, a[1]), (.08, h + .1, .08), BLACK, 0, "b")
        box("FM_Metal", (x1, g(x1, z1) + h / 2 + .03, z1), (.08, h + .1, .08), BLACK, 0, "b")
    fence(-85.3, gz0 - .05, -99.0, gz0 - .05, CU_IRON); fence(-102.4, gz0 - .05, gx0, gz0 - .05, CU_IRON); fence(gx0, gz0, gx0, -251.6, CU_WIRE)
    solid(-99.0, -85.2, B - .5, B + 2.6, gz0 - .1, gz0 + .05); solid(gx0, -102.4, B - .5, B + 2.6, gz0 - .1, gz0 + .05); solid(gx0 - .05, gx0 + .05, B - .5, B + 2.6, gz0, -251.5)
    box("FM_Metal", (-100.7, B + 3.35, gz0 - .08), (3.5, .78, .14), DARK, 0, "b"); quad("FM_Emissive", [(-99.0, B + 3.0, gz0 - .16), (-102.4, B + 3.0, gz0 - .16), (-102.4, B + 3.7, gz0 - .16), (-99.0, B + 3.7, gz0 - .16)], WHITE, EM_GARDEN)
    solid(-102.4, -99.0, B + 2.95, B + 3.75, gz0 - .15, gz0)

    def plants(x0, x1, y, z, h, k):
        n = max(1, round((x1 - x0) / .55))
        for i in range(n):
            s = (k + i // 3) % 4; r = sub(CU_PLANT, (s % 2) * .5 + .005, .5 - (s // 2) * .5 + .005, (s % 2) * .5 + .495, .995 - (s // 2) * .5); x = x0 + (x1 - x0) * (i + .5) / n; d = .30
            quad("FM_Cutout", [(x + d, y, z), (x - d, y, z), (x - d, y + h, z), (x + d, y + h, z)], WHITE, r); quad("FM_Cutout", [(x, y, z + d), (x, y, z - d), (x, y + h, z - d), (x, y + h, z + d)], WHITE, r)
    k = 0
    for cx, cz in ((-123.5, -255.9), (-119.5, -255.9), (-112.0, -255.8), (-107.5, -255.8), (-112.0, -252.2), (-107.5, -252.2), (-96.6, -255.8), (-92.3, -255.8), (-88.0, -255.8), (-96.6, -252.0), (-92.3, -252.0), (-88.0, -252.0)):
        y = g(cx, cz)
        for t in range(3):                            # three-step bench, tall side to the south
            z = cz - .55 + t * .5; h = .45 + .28 * t; box("FM_Stucco", (cx, y + h, z), (3.2, .05, .48), WOOD, 0, ""); plants(cx - 1.5, cx + 1.5, y + h + .02, z, .72, k + t)
        for sx in (-1.5, 1.5):
            for sz, h in ((-.7, .45), (.65, 1.0)): box("FM_Stucco", (cx + sx, y + h / 2, cz + sz), (.07, h, .07), mul(WOOD, .8), 0, "tb")
        solid(cx - 1.6, cx + 1.6, y, y + 1.0, cz - .8, cz + .7); k += 1
    for i, (x, z, c) in enumerate(((-101.9, -249.2, srgb(196, 168, 60)), (-99.9, -249.2, srgb(72, 120, 66)), (-97.9, -249.2, srgb(150, 60, 44)), (-122.5, -252.5, srgb(196, 168, 60)), (-120.5, -252.5, srgb(66, 92, 140)))):
        y = g(x, z); box("FM_Stucco", (x, y + .07, z), (1.2, .14, 1.05), WOOD, 0, "b")
        for L in range(3 + i % 2):
            for s in (-1, 1): box("FM_Stucco", (x + s * .29, y + .25 + .2 * L, z + .01 * s), (.56 - .02 * L, .19, 1.0), mul(c, .8 + .25 * RNG.random()), .03 * s * (L % 2), "b")
        solid(x - .6, x + .6, y, y + .9, z - .5, z + .5)

    # --- loading dock in the north-west corner
    w = Wall((-127.5, -251.5), (-142.4, -251.5)); y = dem(-135, -252) + LOT
    w.b("FM_Concrete", 1.2, 13.6, y - .5, y + 1.15, 0, .9, WHITE)
    for c in (4.2, 10.4):
        w.b("FM_Metal", c - 1.75, c - 1.5, y + 1.15, y + 4.35, 0, .16, YELLOW); w.b("FM_Metal", c + 1.5, c + 1.75, y + 1.15, y + 4.35, 0, .16, YELLOW); w.b("FM_Metal", c - 1.75, c + 1.75, y + 4.1, y + 4.55, 0, .30, DARK)
        for i in range(12): w.b("FM_Metal", c - 1.5, c + 1.5, y + 1.15 + i * .245, y + 1.37 + i * .245, .02, .07, mul(GALV, 1.0 if i % 2 else .82), ends=False, top=True)
        for s in (-1.2, 1.2): w.b("FM_Metal", c + s - .15, c + s + .15, y + .55, y + 1.12, .9, 1.05, BLACK)
        w.b("FM_Metal", c - 1.0, c + 1.0, y + 1.15, y + 1.19, .1, .95, DARK); sconce(w, c, y + 5.0)
    solid(-141.1, -128.7, y - .5, y + 1.15, -252.4, -251.5)
    x, z = -147.4, -251.2; y = dem(x, z) + LOT                 # trash compactor and its roll-off box
    box("FM_Metal", (x, y + 1.35, z - 1.9), (2.4, 2.3, 4.6), srgb(44, 84, 62), 0, "b"); box("FM_Metal", (x, y + .85, z + 2.0), (2.1, 1.5, 3.0), srgb(44, 84, 62), 0, "b"); box("FM_Metal", (x + .6, y + 1.9, z + 2.2), (.8, .7, 1.2), GREY, 0, "b")
    for s in (-1, 1):
        for i in range(5): box("FM_Metal", (x + s * 1.24, y + 1.35, z - 3.9 + i), (.10, 2.2, .12), srgb(38, 72, 54), 0, "b")
        box("FM_Metal", (x + s * .8, y + .12, z - .4), (.16, .22, 8.0), BLACK, 0, "b")
    solid(x - 1.25, x + 1.25, y, y + 2.5, z - 4.2, z + 3.5)
    for bx in (-142.6, -127.9): bollard(bx, -253.1, LOT)




# ------------------------------------------------------------------------------------------------ surface lot
LX0, LX1, LZ0, LZ1 = -160.35, -61.2, -317.5, -257.3
LEAN = math.radians(26)
PITCH = 3.05
STALL_L = 5.2
CARS_LOT, CARS_DECK = [], []


def H(x, z): return dem(x, z) + LOT


def stripe(x0, z0, x1, z1, w=.10, col=WHITE, y=None, lift=.012):
    """Painted line, draped; y fixes the height on the roof deck."""
    L = math.hypot(x1 - x0, z1 - z0); dx, dz = (x1 - x0) / L, (z1 - z0) / L; n = max(1, round(L / 5.0)) if y is None else 1; nx, nz = -dz * w / 2, dx * w / 2; h = (lambda a, b: H(a, b) + lift) if y is None else (lambda a, b: y + lift)
    u0 = RNG.random()
    for i in range(n):
        a = (x0 + dx * L * i / n, z0 + dz * L * i / n); b = (x0 + dx * L * (i + 1) / n, z0 + dz * L * (i + 1) / n); v0 = .48 + .48 * RNG.random(); v1 = min(v0 + w * .25, .995)
        P = [(a[0] + nx, a[1] + nz), (b[0] + nx, b[1] + nz), (b[0] - nx, b[1] - nz), (a[0] - nx, a[1] - nz)]
        quad("FM_Paint", [(p[0], h(*p), p[1]) for p in P], col, (u0 + L * i / n / 4, v0, u0 + L * (i + 1) / n / 4, v1))


def stencil(x, z, w, h, yaw, reg, col=WHITE, y=None):
    """Flat stencil; yaw 0 reads with its top to the north."""
    c, s = math.cos(yaw), math.sin(yaw); f = (lambda a, b: H(a, b) + .016) if y is None else (lambda a, b: y + .016)
    P = [(x + c * a + s * b, z - s * a + c * b) for a, b in ((-w / 2, h / 2), (w / 2, h / 2), (w / 2, -h / 2), (-w / 2, -h / 2))]
    quad("FM_Paint", [(p[0], f(*p), p[1]) for p in P], col, reg)


def wheel_stop(x, z, yaw, y):
    box("FM_Concrete", (x, y + .065, z), (1.8, .13, .16), mul(WHITE, 1.05), yaw, "b")


def park(lst, x, z, yaw, y=None):
    """Car marker with the heading, pitched and rolled onto the surface. Model nose is -z."""
    f = V(-math.sin(yaw), 0, -math.cos(yaw)); r = V(math.cos(yaw), 0, -math.sin(yaw)); g = H if y is None else (lambda a, b: y)
    hp = lambda v: g(x + v[0], z + v[2])
    f[1] = (hp(f * 1.4) - hp(-f * 1.4)) / 2.8; r[1] = (hp(r * .8) - hp(-r * .8)) / 1.6
    f /= np.linalg.norm(f); up_ = np.cross(r, f); up_ /= np.linalg.norm(up_); r = np.cross(f, up_)
    lst.append(((x, g(x, z), z), np.c_[r, up_, -f]))


def column(x, zs, lean, toward, ada=(), corral=(), single=True):
    """Angled stalls stacked along z. lean +1: the line falls to the south going east. toward: side the nose points to."""
    d = (math.cos(LEAN), lean * math.sin(LEAN)); h = STALL_L / 2
    groups, cur = [], [zs[0]]
    for z in zs[1:]:
        if z - cur[-1] > PITCH * 1.3: groups.append(cur); cur = [z]
        else: cur.append(z)
    groups.append(cur)
    for g in groups:
        for z in [q - PITCH / 2 for q in g] + [g[-1] + PITCH / 2]: stripe(x - d[0] * h, z - d[1] * h, x + d[0] * h, z + d[1] * h)
    for i, z in enumerate(zs):
        yaw = math.atan2(-d[0] * toward, -d[1] * toward); nose = (x + d[0] * (h - .55) * toward, z + d[1] * (h - .55) * toward)
        if i in corral: cart_corral(x, z, yaw); continue
        wheel_stop(nose[0], nose[1], yaw, H(*nose))
        if i in ada:
            stencil(x - d[0] * toward * .6, z - d[1] * toward * .6, 1.5, 1.5, yaw, PA_ADA); stencil_hatch(x, z, d, h)
            sx, sz = x + d[0] * toward * (h + .25), z + d[1] * toward * (h + .25); y = H(sx, sz)
            cyl("FM_Metal", (sx, y, sz), (sx, y + 2.0, sz), .03, .03, 5, GALV); q = np.array(Matrix.Rotation(yaw, 3, "Y")); box("FM_Metal", (sx, y + 1.8, sz), (.32, .48, .03), BLUE, yaw); continue
        park(CARS_LOT, x + d[0] * RNG.uniform(-.25, .2) * toward, z + d[1] * RNG.uniform(-.2, .2), yaw + (math.pi if RNG.random() < .14 else 0) + RNG.uniform(-.025, .025))


def stencil_hatch(x, z, d, h):
    """Blue border and hatched access aisle along the north side of an ADA stall."""
    for o, c in ((-PITCH / 2 + .14, BLUE), (PITCH / 2 - .14, BLUE)): stripe(x - d[0] * h, z - d[1] * h + o, x + d[0] * h, z + d[1] * h + o, .14, c)
    for t in np.linspace(-.85, .85, 6): stripe(x + d[0] * h * t - .1, z + d[1] * h * t - PITCH / 2 + .15, x + d[0] * h * t + .75, z + d[1] * h * t - PITCH / 2 + 1.0, .10, BLUE)


def cart_corral(x, z, yaw, y=None):
    R = np.array(Matrix.Rotation(yaw, 3, "Y")); y = H(x, z) if y is None else y; q = lambda a, b, c: V(x, y, z) + R @ V(a, b, c); L = 2.25
    for s in (-.85, .85):
        for v in (.55, 1.0): cyl("FM_Metal", q(s, v, -L), q(s, v, L), .03, .03, 5, GALV, cap=False)
        for c in (-L, 0, L): cyl("FM_Metal", q(s, -.05, c), q(s, 1.03 if c > -L else 2.3, c), .035, .035, 5, GALV)
    for v in (.55, 1.0): cyl("FM_Metal", q(-.85, v, -L), q(.85, v, -L), .03, .03, 5, GALV, cap=False)
    box("FM_Metal", q(0, 1.95, -L), (1.75, .62, .05), RED, yaw, ""); box("FM_Metal", q(0, 1.95, -L), (1.5, .36, .07), WHITE, yaw, "tbwe")
    for lane in (-.4, .4):
        for i in range(5 if lane < 0 else 3): cart(q(lane, .01, -1.55 + .31 * i), yaw + math.pi, i == (4 if lane < 0 else 2))
    mark(f"CORRAL_{len(MARK):03d}", q(0, .6, 0), yaw, (1.9, 1.2, 4.6))


def island(cx, cz, rx, rz, yaw=0.0, n=14):
    """Raised kerb ring round a low bark mound."""
    def ring(k):
        out = []
        for i in range(n):
            t = -2 * math.pi * i / n; c, s = math.cos(t), math.sin(t); a = (rx - k) * math.copysign(abs(c) ** .75, c); b = (rz - k) * math.copysign(abs(s) ** .75, s)
            out.append((cx + a * math.cos(yaw) + b * math.sin(yaw), cz - a * math.sin(yaw) + b * math.cos(yaw)))
        return out
    o, m = ring(0), ring(.17); c = (cx, dem(cx, cz) + KERB + .13, cz)
    for i in range(n):
        j = (i + 1) % n; P = lambda p, l: (p[0], dem(*p) + l, p[1])
        quad("FM_Concrete", [P(o[i], LOT - .1), P(o[j], LOT - .1), P(o[j], KERB), P(o[i], KERB)], WHITE); quad("FM_Concrete", [P(o[i], KERB), P(o[j], KERB), P(m[j], KERB), P(m[i], KERB)], WHITE)
        t = [P(m[i], KERB - .02), P(m[j], KERB - .02), c]; s = UV_SCALE["FM_BarkDust"]; face("FM_BarkDust", t, [(p[0] * s, -p[2] * s) for p in t], WHITE)


def bed(x0, x1, z0, z1, kerb=True):
    drape("FM_BarkDust", x0 + .15, x1 - .15, z0 + .15, z1 - .15, KERB - .01, 8.0)
    if kerb:
        for a, b, c, d in ((x0, x1, z0, z0 + .17), (x0, x1, z1 - .17, z1), (x0, x0 + .17, z0, z1), (x1 - .17, x1, z0, z1)): drape("FM_Concrete", a, b, c, d, KERB, 9.0)
        skirt("FM_Concrete", [(x0, z0), (x0, z1), (x1, z1), (x1, z0), (x0, z0)], KERB, .3)


def hedge(x0, z0, x1, z1, h=.95, w=.95):
    L = math.hypot(x1 - x0, z1 - z0); n = max(1, round(L / 1.3)); d = V(x1 - x0, 0, z1 - z0) / L; s = V(-d[2], 0, d[0]); j = lambda k: RNG.uniform(-k, k); R = []
    for i in range(n + 1):
        p = V(x0, 0, z0) + d * L * i / n; y = dem(p[0], p[2]) + KERB - .05
        R.append([p + s * (o * w / 2 + j(.05)) + V(0, y + v * h + (j(.05) if v else 0), 0) for o, v in ((.94, 0), (1.0, .8), (.72, 1.0), (-.72, 1.0), (-1.0, .8), (-.94, 0))])
    for a, b in zip(R, R[1:]):
        for k in range(5):
            v0, v1 = ((0, .8), (.8, 1), (0, .9), (.8, 1), (0, .8))[k]; c = [mul(WHITE, .62 if k in (0, 4) else 1.0)] * 2 + [mul(WHITE, 1.0)] * 2
            q = [a[k], b[k], b[k + 1], a[k + 1]] if k < 4 else [a[k], b[k], b[k + 1], a[k + 1]]; quad("FM_Cutout", q, c, sub(CU_LEAF, 0, v0, 1, v1))
    for r, rev in ((R[0], False), (R[-1], True)):
        p = r if rev else r[::-1]; u = [(CU_LEAF[0] + .2 * (i % 3) + .02, CU_LEAF[1] + .07 * i) for i in range(6)]; face("FM_Cutout", p, u, mul(WHITE, .8))


def light_pole(x, z, y=None, yaw=0.0, mount=.55, h=8.2):
    y = H(x, z) if y is None else y
    cyl("FM_Concrete", (x, y - .3, z), (x, y + mount, z), .30, .28, 10, WHITE); cyl("FM_Metal", (x, y + mount, z), (x, y + h, z), .085, .06, 8, srgb(74, 66, 58)); R = np.array(Matrix.Rotation(yaw, 3, "Y"))
    for s in (-1, 1):
        q = lambda a, b, c: V(x, y + h, z) + R @ V(a * s, b, c); cyl("FM_Metal", q(0, -.12, 0), q(.55, .02, 0), .035, .035, 5, srgb(74, 66, 58), cap=False); box("FM_Metal", q(.85, .04, 0), (.68, .10, .36), srgb(74, 66, 58), yaw, "")
        c = [q(.55, -.018, -.15), q(1.15, -.018, -.15), q(1.15, -.018, .15), q(.55, -.018, .15)]; quad("FM_Emissive", c if s > 0 else c[::-1], WHITE, SW["led"])
    mark(f"POLE_{len(MARK):03d}", (x, y, z), yaw, (1, h, 1))


def tree(x, z, h, kind="maple"): mark(f"TREE_{kind}_{len(MARK):03d}", (x, dem(x, z) + KERB, z), RNG.uniform(0, 6.28), (h, h, h))


def rng_z(z0, n): return [z0 + PITCH * i for i in range(n)]


def build_lot():
    global OBJ
    OBJ = "FM_Lot"
    shade = np.random.default_rng(9); tone = {}

    def col(x, z):
        k = (round(x, 1), round(z, 1)); tone.setdefault(k, .90 + .22 * shade.random()); return mul(WHITE, tone[k])
    drape("FM_Asphalt", LX0, LX1, LZ0, LZ1, LOT, 4.6, col)
    # driveways: Madison, 38th, Chavez
    drape("FM_Concrete", -124.9, -111.9, -322.5, LZ0, LOT - .01, 3.5); drape("FM_Concrete", -163.9, LX0, -265.5, -256.6, LOT - .005, 3.5)
    drape("FM_Concrete", LX1, lambda z: -57.25, -266.6, -257.9, LOT - .012, 3.5)
    # sidewalks the city data leaves out around this parcel
    W = srgb(226, 222, 214)
    drape("FM_Concrete", X_W - .1, -51.6, -168.25, -165.35, WALK - .03, 6.0, W); skirt("FM_Concrete", [(-51.6, -165.35), (X_W, -165.35)][::-1], WALK - .03, .2, W)
    ch = lambda z: -50.0 if z > -179 else (-49.2 + (z + 214) * .028 if z > -214 else max(-53.3, -49.25 - (-214 - z) * .46)); ch = (lambda f: (lambda z: min(-48.2, f(z))))(ch)
    drape("FM_Concrete", X_E - .1, ch, -222.5, -168.2, WALK - .02, 3.0, W); skirt("FM_Concrete", [(ch(z), z) for z in (-222.5, -218, -214, -206, -194, -180, -168.2)][::-1], WALK - .02, .22, W)
    drape("FM_Concrete", -63.1, -56.9, -257.9, -247.1, WALK + .02, 3.5, W); drape("FM_Concrete", -58.5, lambda z: -55.2 if z > -243 else -56.9, -247.1, -239.4, WALK + .02, 3.5, W)
    for a, b in ((-101.9, -88.3), (-83.8, -70.1)): drape("FM_Concrete", a, b, -322.4, -319.3, .17, 4.5, W); skirt("FM_Concrete", [(b, -322.4), (a, -322.4)], .17, .2, W)
    for a, b in ((X_W, -155.8), (-134.0, -117.2), (-94.5, -72.3)): drape("FM_Concrete", a, b, -165.35, -162.3, WALK - .03, 5.5, W); skirt("FM_Concrete", [(a, -162.3), (b, -162.3)], WALK - .03, .2, W)
    for a, b in ((-206.6, -191.4), (-256.6, -241.2)): drape("FM_Concrete", -163.9, X_W + .05, a, b, .18, 5.0, W); skirt("FM_Concrete", [(-163.9, a), (-163.9, b)], .18, .2, W)
    re = lambda z: -57.3 if z > -275 else -57.3 + (-275 - z) * .30
    drape("FM_Concrete", LX1 + .15, re, -286.2, -266.6, .18, 3.5, W); skirt("FM_Concrete", [(re(z), z) for z in (-266.6, -275, -286.2)], .18, .2, W)
    drape("FM_Concrete", -155.0, -151.2, -250.2, -240.0, LOT + .012, 5, srgb(206, 202, 194)); drape("FM_Concrete", -151.2, -142.3, -246.3, -243.0, LOT + .012, 5, srgb(206, 202, 194))
    for line, l in (([(X_W, -256.6), (-163.9, -256.6)], .18), ([(LX1 + .15, -266.6), (-57.3, -266.6)], .18), ([(-56.9, -257.9), (-63.1, -257.9)], WALK + .02)): skirt("FM_Concrete", line, l, .2, W)      # slab ends at the driveways
    # building apron: yellow fire-lane kerb all along
    drape("FM_Concrete", -127.3, LX1 + .2, -260.4, -257.15, WALK, 4.5, W); skirt("FM_Concrete", [(-127.3, -257.2), (-127.3, -260.4), (LX1 + .2, -260.4)][::-1], WALK, .25, YELLOW); drape("FM_Concrete", -127.3, LX1 + .2, -260.42, -260.24, WALK + .006, 9.0, YELLOW)
    for x in (-121, -104, -87): stencil(x, -261.35, 5.6, .75, math.pi, PA_FIRE, YELLOW)
    drape("FM_Concrete", -153.9, -127.4, -258.6, -251.5, LOT + .012, 6.5, srgb(206, 202, 194)); drape("FM_Concrete", -151.2, -142.3, -251.5, -246.3, LOT + .012, 5, srgb(206, 202, 194))

    # --- stalls, as the 2024 ortho shows them
    column(-157.2, rng_z(-294.3, 8), -1, -1); column(-144.95, [-299.0, -295.95, -292.9, -289.85, -280.4, -277.35, -274.3], +1, +1); column(-139.35, [-297.2, -294.15, -291.1, -288.05, -278.6, -275.55], +1, -1)
    column(-127.95, rng_z(-298.6, 10), -1, +1, corral=(5,)); column(-110.9, rng_z(-301.6, 10), -1, -1, ada=(8, 9))
    column(-99.4, rng_z(-298.8, 9), +1, +1, ada=(7, 8), corral=(3,)); column(-93.8, rng_z(-296.9, 8), +1, -1, ada=(6, 7))
    column(-82.0, [-299.6, -296.55, -293.5, -290.45, -280.6, -277.55, -274.5], -1, +1, corral=(2,)); column(-76.4, [-301.3, -298.25, -295.2, -292.15, -282.4, -279.35, -276.3, -273.25], -1, -1, ada=(7,)); column(-63.95, rng_z(-301.2, 10), +1, +1, corral=(6,))
    for x0, n in ((-151.3, 9), (-109.4, 10)):
        for i in range(n + 1): stripe(x0 - 1.375 + 2.75 * i, -317.2, x0 - 1.375 + 2.75 * i, -312.1)
        for i in range(n): x = x0 + 2.75 * i; wheel_stop(x, -316.7, 0, H(x, -316.7)); park(CARS_LOT, x + RNG.uniform(-.1, .1), -314.5 + RNG.uniform(-.2, .2), (math.pi if RNG.random() < .2 else 0) + RNG.uniform(-.02, .02))
    for x0, z0, x1, z1 in ((-145.0, -301.2, -139.3, -298.5),): pass
    # --- eight kerbed islands, the planted median with its path, and the beds round the edge
    ISL = ((-142.2, -304.2, 6.2, 3.3, 0), (-142.15, -284.3, 3.4, 1.9, -LEAN), (-142.15, -270.6, 3.6, 1.9, 0), (-96.6, -303.9, 4.6, 2.3, 0), (-96.5, -269.9, 4.4, 1.5, 0), (-79.6, -305.3, 6.2, 2.5, 0), (-79.2, -286.5, 3.5, 1.9, LEAN), (-79.2, -270.1, 4.4, 1.8, 0))
    for a in ISL: island(*a)
    bed(-123.5, -116.9, -303.5, -265.6); drape("FM_Concrete", -116.9, -114.0, -303.5, -265.6, WALK, 5.5, W); skirt("FM_Concrete", [(-116.9, -265.6), (-114.0, -265.6), (-114.0, -303.5), (-116.9, -303.5)][::1], WALK, .25, W)
    bed(LX0, -125.0, -319.35, -317.5); bed(-111.8, LX1, -319.35, -317.5); bed(LX1, -56.25, -319.35, -286.2); bed(-80.4, -66.0, -317.5, -312.2); drape("FM_Concrete", -115.8, -112.9, -317.5, -311.6, WALK, 4, W); skirt("FM_Concrete", [(-115.8, -317.5), (-115.8, -311.6), (-112.9, -311.6), (-112.9, -317.5)], WALK, .25, W)
    bed(-162.0, -161.15, -256.3, -246.4); bed(-155.0, -152.4, -256.4, -250.2)
    drape("FM_Concrete", LX0 - .2, LX0, -319.3, -265.6, KERB - .03, 9); skirt("FM_Concrete", [(LX0, -265.6), (LX0, -317.5)], KERB - .03, .25); drape("FM_Concrete", LX1, LX1 + .18, -286.2, -266.6, KERB - .03, 9); skirt("FM_Concrete", [(LX1, -286.2), (LX1, -266.6)], KERB - .03, .25)
    drape("FM_Asphalt", X_W + .2, -155.0, -257.3, RAMP_Z0, LOT + .002, 4.5)
    for a in ((-158.9, -318.45, -126.0, -318.45), (-110.8, -318.45, -62.5, -318.45), (-60.1, -317.5, -60.1, -287.3), (-161.55, -256.0, -161.55, -247.0), (-122.6, -302.6, -122.6, -266.6)): hedge(*a)
    for x, z, h in ((-144.2, -304.3, 9.6), (-140.0, -304.0, 8.6), (-142.2, -284.3, 6.4), (-142.2, -270.6, 6.8), (-120.2, -299.5, 8.4), (-119.6, -291.0, 9.0), (-120.4, -282.0, 8.2), (-119.8, -272.0, 7.4), (-96.6, -304.0, 8.2), (-96.6, -269.9, 5.6), (-82.4, -305.2, 7.8), (-77.0, -305.4, 8.0), (-79.2, -286.5, 7.4), (-79.2, -270.1, 7.0),
                    (-58.3, -314.5, 8.0), (-58.2, -307.0, 7.6), (-58.3, -299.5, 8.2), (-58.3, -291.5, 7.4), (-73.0, -314.8, 6.6)): tree(x, z, h, "cherry" if h < 7.0 else "maple")
    # --- circulation paint: crosswalks, arrows, stop bars
    for cx, w in ((-115.45, 3.0), (-71.7, 4.4)):
        for z in np.arange(-265.3, -260.6, .95): stripe(cx - w / 2, z, cx + w / 2, z, .48)
    for z in np.arange(-311.2, -304.0, .95): stripe(-115.9, z, -113.0, z, .48)
    stencil(-64.2, -264.9, 2.4, 2.4, -math.pi / 2, PA_STOP); stripe(-62.0, -266.3, -62.0, -263.2, .4); stripe(-61.6, -263.0, -67.0, -263.0, .12, YELLOW); stencil(-64.0, -261.7, 1.3, 2.4, math.pi / 2, PA_ARROW, YELLOW); stencil(-69.0, -264.9, 1.3, 2.4, -math.pi / 2, PA_ARROW, YELLOW)
    stencil(-158.4, -262.8, 1.3, 2.4, -math.pi / 2, PA_ARROW, YELLOW); stencil(-118.2, -315.2, 1.3, 2.4, math.pi, PA_ARROW); stencil(-122.6, -315.2, 1.3, 2.4, 0, PA_ARROW); stripe(-124.4, -317.1, -120.9, -317.1, .4)
    for x, d in ((-151.0, 1), (-133.6, 0), (-105.2, 0), (-87.8, 1), (-70.2, 0)):
        for z in (-297.0, -277.0): stencil(x, z, 1.2, 2.3, math.pi * d, PA_ARROW)
    # --- standards: eight in the lot
    for x, z, yaw in ((-142.15, -287.6, 0), (-143.0, -268.6, 0), (-120.2, -286.5, 0), (-120.2, -267.2, 0), (-96.6, -302.0, 0), (-96.6, -271.0, 0), (-79.2, -289.8, 0), (-59.0, -303.0, 0)): light_pole(x, z, None, yaw)

    # --- kerb furniture on both fronts
    for x in np.arange(-79.5, -63.4, 1.75): bollard(x, -259.85)
    for x in (-100.2, -98.4, -103.0): bollard(x, -259.85)
    for x in np.linspace(-92.2, -83.8, 6): bollard(x, -165.85, WALK - .03, srgb(160, 164, 168))
    for x in (-112.4, -111.2, -110.0, -108.8): rack(x, -258.5, WALK)
    for x in (-97.9, -97.0, -96.1): rack(x, -166.6, WALK - .03)
    # kiosk by SE 38th (white booth on the ortho)
    x, z = -156.6, -307.3; y = H(x, z); box("FM_Concrete", (x, y + .02, z), (5.4, .26, 6.6), WHITE, 0, "b"); box("FM_Stucco", (x, y + 1.5, z), (3.4, 2.7, 4.2), CREAM, 0, "b"); box("FM_Stucco", (x, y + .62, z), (3.46, .95, 4.26), OLIVE, 0, "bt"); box("FM_Metal", (x, y + 2.95, z), (3.9, .2, 4.7), ALU, 0, "")
    w = Wall((x + 1.7, z + 1.4), (x + 1.7, z - 1.4)); glazing(w, 0, w.L, y + 1.15, y + 2.4, SF_VINYL, 3, [], d=.02, frame=DARK); solid(x - 1.75, x + 1.75, y - .2, y + 3, z - 2.15, z + 2.15)
    # the real red cabinet at the SE 38th ramp
    x, z = -161.55, -251.5; y = dem(x, z) + KERB; cyl("FM_Metal", (x, y - .2, z), (x, y + 2.9, z), .14, .14, 8, DARK); box("FM_Metal", (x, y + 3.35, z), (.62, 1.1, 3.3), BLACK, 0, "")
    for s in (-1, 1): X = x + s * .325; c = [(X, y + 2.86, z + s * 1.6), (X, y + 2.86, z - s * 1.6), (X, y + 3.84, z - s * 1.6), (X, y + 3.84, z + s * 1.6)]; quad("FM_Emissive", c, WHITE, EM_RAMP)
    mark(f"POLE_{len(MARK):03d}", (x, y, z), 0, (1, 2.9, 1))


def rack(x, z, lift):
    y = dem(x, z) + lift; c = GALV
    cyl("FM_Metal", (x, y - .05, z - .35), (x, y + .82, z - .35), .028, .028, 5, c, cap=False); cyl("FM_Metal", (x, y - .05, z + .35), (x, y + .82, z + .35), .028, .028, 5, c, cap=False); cyl("FM_Metal", (x, y + .81, z - .37), (x, y + .81, z + .37), .028, .028, 5, c, cap=False)


def build_deck():
    global OBJ
    OBJ = "FM_Deck"; y = DECK; Y = YELLOW
    def row(x0, n, z, nose, ends=True, pick=True):
        for i in range(n + 1): stripe(x0 + 2.72 * i - 1.36, z - 2.5, x0 + 2.72 * i - 1.36, z + 2.5, .10, Y, y)
        for i in range(n):
            if pick: park(CARS_DECK, x0 + 2.72 * i, z, 0 if nose < 0 else math.pi, y)
    for z, n in ((-223.7, -1), (-217.7, 1), (-203.7, -1), (-197.7, 1), (-183.3, 1)): row(-139.2, 9, z, n)
    for z in (-220.7, -200.7): stripe(-140.5, z, -116.1, z, .10, Y, y)
    row(-158.6, 18, -171.3, 1); row(-136.0, 11, -238.6, -1)
    for i in range(18): wheel_stop(-158.6 + 2.72 * i, -169.15, 0, y)
    for i in range(14):
        z = -231.0 + 2.72 * i
        if z < -196: stripe(-154.7, z, -149.8, z, .10, Y, y); park(CARS_DECK, -152.3, z + 1.36, math.pi / 2, y) if z < -199 else None
    for z in (-226.5, -221.0, -193.0, -187.5):
        for o in (-1.4, 1.4): stripe(-105.3, z + o, -100.3, z + o, .1, Y, y)
        stencil(-103.6, z, 1.6, 1.6, math.pi / 2, PA_ADA, WHITE, y)
        for t in range(5): stripe(-105 + t, z + 1.5, -104.2 + t, z + 2.5, .1, Y, y)
    for z, d in ((-211.0, 0), (-190.5, 1)):
        for x in (-145.0, -120.0): stencil(x, z, 1.3, 2.4, math.pi / 2 if d else -math.pi / 2, PA_ARROW, WHITE, y)
    cart_corral(-113.0, -201.0, 0, y); x, z = -151.9, -187.4
    box("FM_Concrete", (x, y + .07, z), (5.6, .15, 7.0), WHITE, 0, "b"); box("FM_TileBase", (x, y + 1.5, z), (3.6, 2.8, 3.6), WHITE, 0, "b"); box("FM_Metal", (x, y + 2.95, z), (4.0, .16, 4.0), DARK, 0, ""); solid(x - 1.8, x + 1.8, y, y + 3, z - 1.8, z + 1.8)
    for px, pz in ((-128.0, -220.7), (-128.0, -200.7)): light_pole(px, pz, y, math.pi / 2, .7, 6.4)


def build_pylon():
    """Corner sign asked for in the brief. It hugs the wall at SE Chavez & Hawthorne and keeps the sidewalk walkable."""
    global OBJ
    OBJ = "FM_Lot"
    x, z = -52.3, -167.15; y = dem(x, z) + WALK - .03; yaw = math.pi / 4
    box("FM_TileBase", (x, y + .62, z), (1.95, 1.30, .60), WHITE, yaw, "b"); box("FM_Concrete", (x, y + 1.32, z), (2.1, .14, .74), WHITE, yaw, "b"); R = np.array(Matrix.Rotation(yaw, 3, "Y")); q = lambda a, b, c: V(x, y, z) + R @ V(a, b, c)
    box("FM_Metal", q(0, 2.27, 0), (2.0, 1.76, .44), BLACK, yaw, "b")
    for s in (1, -1): quad("FM_Emissive", [q(-.95 * s, 1.44, .226 * s), q(.95 * s, 1.44, .226 * s), q(.95 * s, 3.10, .226 * s), q(-.95 * s, 3.10, .226 * s)], WHITE, EM_PYLON)
    mark(f"OBOX_{len(MARK):03d}", (x, y + 1.7, z), yaw, (2.1, 3.2, .74))


def colliders():
    """Solid volumes. The two lobbies stay open behind doorways 1.9 m wide."""
    lo = B - 1.5; zs, zi = Z_S, Z_S - VEST_D; a, b = ENT_S[0] + .75, ENT_S[1] - .75
    ry = B + 10.75
    solid(X_MID, a, lo, ry, Z_N, zs); solid(b, X_E, lo, ry, Z_N, zs); solid(a, b, lo, ry, Z_N, zi); solid(a, b, B + 3.5, ry, zi, zs)
    solid(X_MID, X_E, ry, TOP_MAIN, zs - .3, zs); solid(X_MID, X_E, ry, TOP_MAIN, Z_N, Z_N + .3); solid(X_MID, X_MID + .3, ry, TOP_MAIN, Z_N, zs); solid(X_E - .3, X_E, ry, TOP_MAIN, Z_N, zs)
    m = (a + b) / 2; fl = dem(-88, zs) + WALK + .015; mark("FLOOR_S", (m, fl - .15, (zi + zs) / 2), 0, (b - a, .3, VEST_D)); mark("SILL_S", (m, fl, zs), 0, (b - a, 1, 1))
    for u0, u1 in ((a, m - 2.35 - .95), (m - 2.35 + .95, m + 2.35 - .95), (m + 2.35 + .95, b)): solid(u0, u1, fl, B + 3.5, zs - .12, zs)
    z1, z0 = -247.3, -257.55; x0, x1 = -84.9, -63.0; zi = z0 + VEST_D; a, b = ENT_N; m = (a + b) / 2; fl = dem(-71.7, z0) + WALK + .015
    solid(x0, a, lo, TOP_GLASS, z0, z1); solid(b, x1, lo, TOP_GLASS, z0, z1); solid(a, b, lo, TOP_GLASS, zi, z1); solid(a, b, fl + 3.3, TOP_GLASS, z0, zi); mark("FLOOR_N", (m, fl - .15, (zi + z0) / 2), 0, (b - a, .3, VEST_D)); mark("SILL_N", (m, fl, z0), math.pi, (b - a, 1, 1))
    for u0, u1 in ((a, m - 2.6 - .95), (m - 2.6 + .95, m + 2.6 - .95), (m + 2.6 + .95, b)): solid(u0, u1, fl, fl + 3.3, z0, z0 + .12)
    solid(RAMP_X, X_MID, lo, DECK, -241.5, zs); solid(X_W, RAMP_X, lo, DECK, RAMP_Z1, zs); solid(X_W, X_MID, DECK, TOP_DECK_PARAPET, zs - .3, zs); solid(X_W, X_W + .25, DECK, TOP_DECK_PARAPET, RAMP_Z1, zs); solid(RAMP_X, RAMP_X + .25, DECK, TOP_DECK_PARAPET, -239.9, RAMP_Z1)
    solid(-142.4, X_MID, lo, TOP_NORTH, -247.4, -241.5); solid(-142.4, -115.3, lo, TOP_NORTH, -251.5, -247.4); solid(-154.4, -142.4, lo, TOP_NORTH, -244.3, -239.9); solid(X_MID, -63, lo, TOP_NORTH, -247.3, Z_N); solid(-63, -58.4, lo, B + 4.1, -247.15, Z_N); solid(-107.3, X_MID, DECK, DECK + 3.7, -211, -197.5)
    n = 4                                              # the ramp, and its outer wall climbing beside it
    for i in range(n):
        z0, z1 = RAMP_Z0 + 48 / n * i, RAMP_Z0 + 48 / n * (i + 1); solid(X_W, X_W + .25, lo, ramp_y(z1) + 1.1, z0, z1)
    L = math.hypot(RAMP_Z1 - RAMP_Z0, DECK - ramp_y(RAMP_Z0)); t = math.atan2(DECK - ramp_y(RAMP_Z0), RAMP_Z1 - RAMP_Z0); R = np.array(Matrix.Rotation(-t, 3, "X"))
    c = V((X_W + RAMP_X) / 2, (DECK + ramp_y(RAMP_Z0)) / 2, (RAMP_Z0 + RAMP_Z1) / 2) - R @ V(0, .25, 0); mark("RAMP_0", c, 0, (RAMP_X - X_W, .5, L + .1), R)


# ------------------------------------------------------------------------------------------------ export
def to_objects(mats):
    TO_B = Matrix(((1, 0, 0), (0, 0, -1), (0, 1, 0))); objs = {}; stats = {}; sc = bpy.context.scene.collection
    for name in sorted({k[0] for k in BUCKETS}):
        keys = [k for k in BUCKETS if k[0] == name]; v, f, uv, c, s, mi = [], [], [], [], [], []
        for n, k in enumerate(keys):
            b = BUCKETS[k]; o = len(v); v += b.v; f += [tuple(i + o for i in q) for q in b.f]; uv += b.uv; c += b.c; s += b.s; mi += [n] * len(b.f); stats[k[1]] = stats.get(k[1], 0) + sum(len(q) - 2 for q in b.f)
        me = bpy.data.meshes.new(name); me.from_pydata([(p[0], -p[2], p[1]) for p in v], [], f)
        for k in keys: me.materials.append(mats[k[1]])
        me.polygons.foreach_set("material_index", mi); me.polygons.foreach_set("use_smooth", s)
        li = np.empty(len(me.loops), int); me.loops.foreach_get("vertex_index", li); ul = me.uv_layers.new(name="UVMap"); ul.data.foreach_set("uv", np.array(uv, float)[li].ravel())
        ca = me.color_attributes.new("Color", "FLOAT_COLOR", "POINT"); ca.data.foreach_set("color", np.array(c, float).ravel()); me.color_attributes.active_color = ca
        me.validate(); me.update(); ob = bpy.data.objects.new(name, me); sc.objects.link(ob); objs[name] = ob
    root = bpy.data.objects.new("FM_Markers", None); sc.objects.link(root)
    for n, p, R, sca in MARK:
        e = bpy.data.objects.new(n, None); sc.objects.link(e); e.parent = root; r = TO_B @ Matrix(np.array(R).tolist()) @ TO_B.transposed()
        M = Matrix.Translation(TO_B @ Vector(p)) @ r.to_4x4() @ Matrix.Diagonal((sca[0], sca[2], sca[1], 1)); e.matrix_world = M
    return objs, stats


def patch_glb(path):
    """Material flags the exporter guesses at are set here outright; embedded PNGs are checked for brightness."""
    b = path.read_bytes(); n = struct.unpack("<I", b[12:16])[0]; j = json.loads(b[20:20 + n]); bin_ = b[20 + n + 8:]
    for m in j["materials"]:
        k = m["name"]; m.pop("alphaCutoff", None); m["alphaMode"] = {"FM_Paint": "MASK", "FM_Cutout": "MASK", "FM_GlassClear": "BLEND"}.get(k, "OPAQUE")
        if m["alphaMode"] == "MASK": m["alphaCutoff"] = .45
        m["doubleSided"] = k in ("FM_Cutout", "FM_GlassClear"); m.get("pbrMetallicRoughness", {}).pop("baseColorFactor", None)
    worst = 255
    for im in j.get("images", []):
        bv = j["bufferViews"][im["bufferView"]]; png = bin_[bv.get("byteOffset", 0):bv.get("byteOffset", 0) + bv["byteLength"]]; assert png[:4] == b"\x89PNG", im["name"]
        p = TMP / "check.png"; p.write_bytes(png); i = bpy.data.images.load(str(p)); i.colorspace_settings.name = "Non-Color"; a = np.empty(len(i.pixels), np.float32); i.pixels.foreach_get(a); mx = round(float(a.reshape(-1, i.channels)[:, :3].max()) * 255); worst = min(worst, mx)
        print(f"  PNG {im['name']:<28} {i.size[0]}x{i.size[1]}  max RGB {mx}  {len(png) / 1e6:.2f} MB"); bpy.data.images.remove(i); assert mx >= 200, im["name"]
    s = json.dumps(j, separators=(",", ":")).encode(); s += b" " * (-len(s) % 4); rest = b[20 + n:]
    path.write_bytes(struct.pack("<4sII", b"glTF", 2, 20 + len(s) + len(rest)) + struct.pack("<I4s", len(s), b"JSON") + s + rest)
    tris = sum(j["accessors"][p["indices"]]["count"] // 3 for m in j["meshes"] for p in m["primitives"])
    return tris, len(j["materials"]), sum(len(m["primitives"]) for m in j["meshes"]), worst


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True); shutil.rmtree(TMP, ignore_errors=True); TMP.mkdir(parents=True)
    build_store(); build_garden_and_dock(); build_lot(); build_deck(); build_pylon(); colliders()
    RNG.shuffle(CARS_LOT); RNG.shuffle(CARS_DECK)
    for i, (p, R) in enumerate(CARS_LOT[:46]): mark(f"CAR_L{i:02d}", p, 0, (1, 1, 1), R)
    for i, (p, R) in enumerate(CARS_DECK[:12]): mark(f"CAR_D{i:02d}", p, 0, (1, 1, 1), R)
    print("stalls free for cars: lot", len(CARS_LOT), "deck", len(CARS_DECK)); objs, stats = to_objects(make_materials())
    print("triangles by material", stats, "total", sum(stats.values()))
    bpy.ops.export_scene.gltf(filepath=str(OUT), export_format="GLB", export_yup=True, export_apply=False, export_image_format="AUTO", export_vertex_color="ACTIVE", export_all_vertex_colors=False, export_animations=False, export_cameras=False, export_lights=False)
    tris, nm, prims, worst = patch_glb(OUT); print(f"RESULT tris {tris} materials {nm} surfaces {prims} darkest PNG max {worst} size {OUT.stat().st_size / 1e6:.1f} MB markers {len(MARK)}")
    shutil.rmtree(TMP, ignore_errors=True); assert tris <= TRI_BUDGET and nm <= MAT_BUDGET


main()
