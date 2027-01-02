#!/usr/bin/env python3
"""
V15-C1: real OSM surface parking lots for FMA 09 -> godot_sim/assets_v4/v15_parking_lots.glb

Run scripts/fetch_osm_parking_and_pois.py first, then:
    /Applications/Blender.app/Contents/MacOS/Blender --background --python-exit-code 1 \
        --python scripts/build_v15_parking_lots.py

Nodes: ParkingLots_Chunk_<row>_<col> (4 x 4, one material, one surface each), ParkingLots_FredMeyerHero (hidden by
default in the game), ParkedCar_* / LotLightPole (templates for MultiMesh) and ParkingLots_Data, whose glTF extras hold
the lots, parked cars, poles and wheel stops as JSON in Godot metres.

Paint is not laid over the asphalt: every stripe, ADA panel, hatch and arrow is a constraint in the slab's own Delaunay
triangulation, so it is coplanar with the slab by construction and cannot Z-fight at any distance.

V16 (Wave 8A): the parked fleet adds the sculpted Tesla Model Y, Cybertruck and Cybercab (a lofted low-poly silhouette
stands in when a source GLB is missing). The bake picks each car's model and seats it on the plane through that model's
own four tyres, pushed back far enough that the front tyres clear the wheel stop. Every V16 hero footprint in
godot_sim/scripts/portland_v16_hero_landmarks.gd (HERO_SPECS shell_cut / shell_cuts) is cut out of the asphalt, and no
stall, wheel stop, light pole or parked car comes within HERO_PAD of one.
"""

import base64
import bisect
import json
import math
import random
import re
import shutil
import struct
import sys
import zlib
from collections import defaultdict
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree
from mathutils.geometry import delaunay_2d_cdt

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from geo_utils import DEMSampler, LocalProjection, clean_ring_xy, points_in_poly_np  # noqa: E402

DATA = ROOT / "data"
ASSETS = ROOT / "godot_sim" / "assets_v4"
OUT = ASSETS / "v15_parking_lots.glb"
TMP = Path("/tmp/v15c1_build")

STALL_W, STALL_L, AISLE = 2.6, 5.2, 6.5
LIFT = 0.045                 # slab over the DEM; the drawn terrain is another 0.16 m lower
ROAD_GAP = 0.035             # slab over a service-road ribbon that crosses the lot
TILE = 5.0                   # metres per asphalt tile, and the drape grid
RES = 0.2                    # layout raster
CARS = 340
SIDEWALK_MAX_R = 1920.0
ROAD_HALF = {"motorway": 7.35, "primary": 7.35, "secondary": 6.15, "tertiary": 5.35, "residential": 4.55,
             "unclassified": 4.55}
WALK = 3.16                  # kerb, verge and sidewalk beyond the road edge (build_v6)
ST9_BOX = (-48.0, 19.0, -26.0, 26.0)     # hand-built station site, x/y
POD_ZONES = [(-752.0, 138.5, 14.0), (-180.5, -634.0, 13.0)]   # food cart pods, x/y/r
HERO_GD = ROOT / "godot_sim" / "scripts" / "portland_v16_hero_landmarks.gd"
HERO_PAD = 1.5               # wall buffer around a V16 hero footprint: no stall, stop, pole or car inside it
POLE_REACH = 1.35            # LED heads hang this far from the pole, keep them off hero walls as well
WHEEL_STOP_CLEAR = 0.68      # front tyre's leading edge from the stall head: 10 cm short of the wheel stop's far face
BUMPER_CLEAR = 0.18          # slab under a bumper may rise this far over the tyre plane (kerbs and stops are lower)
SIZE = 1024
# name: x, y, w, h in atlas pixels from the top left
CELLS = {"asphalt": (0, 0, 512, 512), "concrete": (512, 0, 256, 256), "bark": (768, 0, 256, 256),
         "ada": (512, 256, 256, 256), "white": (768, 256, 128, 128), "yellow": (896, 256, 128, 128),
         "blue": (768, 384, 128, 128), "steel": (896, 384, 128, 128), "nopark": (0, 512, 256, 512),
         "adahatch": (256, 512, 256, 512), "arrow": (512, 512, 256, 512), "arrow_left": (768, 512, 256, 512)}
KIND = {"asphalt": 0.0, "white": 0.35, "yellow": 0.35, "blue": 0.35, "ada": 0.35, "nopark": 0.2, "adahatch": 0.2,
        "arrow": 0.2, "arrow_left": 0.2, "concrete": 0.7, "bark": 1.0, "steel": 0.7}


# ================================================================ V16 hero footprints

_RECT2 = r"Rect2\(\s*(-?[\d.]+)\s*,\s*(-?[\d.]+)\s*,\s*(-?[\d.]+)\s*,\s*(-?[\d.]+)\s*\)"


def load_hero_cuts(path=HERO_GD):
    """[(hero id, (x0, y0, x1, y1))] in x/y-north metres from HERO_SPECS in the landmark controller.

    Follows the controller: a spec's `shell_cuts` list wins over its single `shell_cut`; empty rects are skipped.
    Godot Rect2(x, z, w, d) spans z..z+d southwards, i.e. y = -z-d .. -z."""
    if not Path(path).exists():
        print(f"  ! {path} missing: no V16 hero exclusion")
        return []
    src = Path(path).read_text()
    if "const HERO_SPECS" not in src:
        return []
    body = src.split("const HERO_SPECS", 1)[1].split("\n]\n", 1)[0]
    out = []
    for block in re.split(r"\n\t\{\s*\n", body):
        m = re.search(r'"id"\s*:\s*"([^"]+)"', block)
        if not m:
            continue
        many = re.search(r'"shell_cuts"\s*:\s*\[(.*?)\]', block, re.S)
        rects = re.findall(_RECT2, many.group(1)) if many else re.findall(r'"shell_cut"\s*:\s*' + _RECT2, block)
        for r in rects:
            x, z, w, d = map(float, r)
            if w > 0.0 and d > 0.0:
                out.append((m.group(1), (x, -z - d, x + w, -z)))
    return out


# ================================================================ textures

def tile_noise(n, cells, rng):
    g = rng.random((cells, cells))
    t = np.arange(n) * cells / n
    i = t.astype(int)
    f = t - i
    f = f * f * (3 - 2 * f)
    j = (i + 1) % cells
    a = g[np.ix_(i, i)] * (1 - f)[None] + g[np.ix_(i, j)] * f[None]
    b = g[np.ix_(j, i)] * (1 - f)[None] + g[np.ix_(j, j)] * f[None]
    return a * (1 - f)[:, None] + b * f[:, None]


def fbm(n, cells, octaves, rng):
    out, amp, tot = np.zeros((n, n)), 1.0, 0.0
    for k in range(octaves):
        c = cells * 2 ** k
        if c > n:
            break
        out += amp * tile_noise(n, c, rng)
        tot += amp
        amp *= 0.55
    return out / tot


def write_png(path, arr):
    a = np.clip(arr * 255.0 + 0.5, 0, 255).astype(np.uint8)
    h, w, _ = a.shape
    raw = b"".join(b"\0" + a[y].tobytes() for y in range(h))

    def chunk(tag, d):
        return struct.pack(">I", len(d)) + tag + d + struct.pack(">I", zlib.crc32(tag + d))
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                     + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


FONT = {"N": "10001 11001 10101 10011 10001 10001 10001", "O": "01110 10001 10001 10001 10001 10001 01110",
        "P": "11110 10001 10001 11110 10000 10000 10000", "A": "01110 10001 10001 11111 10001 10001 10001",
        "R": "11110 10001 10001 11110 10100 10010 10001", "K": "10001 10010 10100 11000 10100 10010 10001",
        "I": "11111 00100 00100 00100 00100 00100 11111", "G": "01110 10001 10000 10111 10001 10001 01110"}


def draw_text(mask, text, cx, cy, px):
    w = len(text) * 6 * px - px
    for i, ch in enumerate(text):
        for r, row in enumerate(FONT[ch].split()):
            for c, bit in enumerate(row):
                if bit == "1":
                    x, y = int(cx - w / 2 + (i * 6 + c) * px), int(cy - 3.5 * px + r * px)
                    mask[y:y + px, x:x + px] = 1.0


def seg_dist(x, y, a, b):
    (ax, ay), (bx, by) = a, b
    t = np.clip(((x - ax) * (bx - ax) + (y - ay) * (by - ay)) / ((bx - ax) ** 2 + (by - ay) ** 2), 0, 1)
    return np.hypot(x - ax - t * (bx - ax), y - ay - t * (by - ay))


def soft(d, r, e=1.2):
    return np.clip((r - d) / e + 0.5, 0, 1)


def make_atlas():
    rng = np.random.default_rng(1509)
    alb, hgt, rgh = np.zeros((SIZE, SIZE, 3)), np.zeros((SIZE, SIZE)), np.ones((SIZE, SIZE)) * 0.9

    def mix(a, b, t):
        return np.asarray(a) * (1 - t[..., None]) + np.asarray(b) * t[..., None]

    def put(name, c, h, r, gutter=16):
        """Places a cell; tiling cells get a wrapped border so mipmaps never pull in a neighbour."""
        x, y, w, hh = CELLS[name]
        if gutter:
            iw, ih = w - 2 * gutter, hh - 2 * gutter
            ys, xs = (np.arange(hh) - gutter) % ih, (np.arange(w) - gutter) % iw
            c, h, r = c[np.ix_(ys, xs)], h[np.ix_(ys, xs)], r[np.ix_(ys, xs)]
        alb[y:y + hh, x:x + w], hgt[y:y + hh, x:x + w], rgh[y:y + hh, x:x + w] = c, h, r

    def asphalt(n):
        grit = rng.random((n, n))
        mid, big = fbm(n, 64, 3, rng), fbm(n, 5, 4, rng)
        tone = 0.265 + (big - 0.5) * 0.10 + (mid - 0.5) * 0.10 + (grit - 0.5) * 0.10
        c = tone[..., None] * np.array([1.0, 1.0, 1.015])
        stones = np.clip((grit - 0.965) * 30, 0, 1)
        c = mix(c, (0.50, 0.49, 0.46), stones * 0.55)
        crack_f = np.abs(fbm(n, 4, 4, rng) - 0.5)
        crack = np.clip(1 - crack_f / 0.006, 0, 1) * (fbm(n, 3, 2, rng) > 0.5)
        c = mix(c, (0.10, 0.10, 0.105), crack * 0.75)
        oil = np.clip((fbm(n, 6, 3, rng) - 0.66) * 7, 0, 1)
        c = mix(c, (0.13, 0.125, 0.12), oil * 0.28)
        return c, mid * 0.35 + grit * 0.5 - crack * 1.3, 0.90 - oil * 0.25 + (grit - 0.5) * 0.08

    a_c, a_h, a_r = asphalt(480)
    put("asphalt", a_c, a_h, a_r)

    n = 224
    fine, broad = rng.random((n, n)), fbm(n, 4, 4, rng)
    tone = 0.62 + (broad - 0.5) * 0.20 + (fine - 0.5) * 0.07
    pits = np.clip((fbm(n, 40, 2, rng) - 0.74) * 8, 0, 1)
    put("concrete", mix(tone[..., None] * np.array([1.0, 0.985, 0.95]), (0.36, 0.35, 0.33), pits * 0.6),
        broad * 0.2 + fine * 0.15 - pits * 0.6, 0.86 + fine * 0.08)

    chips, lum = np.zeros((n, n)), np.zeros((n, n))
    yy, xx = np.mgrid[0:n, 0:n].astype(float)
    for k in range(900):
        cx, cy, an, ln = rng.random() * n, rng.random() * n, rng.random() * math.pi, 5 + rng.random() * 9
        dx, dy = (xx - cx + n / 2) % n - n / 2, (yy - cy + n / 2) % n - n / 2
        u, v = dx * math.cos(an) + dy * math.sin(an), -dx * math.sin(an) + dy * math.cos(an)
        on = (np.abs(u) < ln) & (np.abs(v) < 1.3 + rng.random() * 1.8)
        chips[on], lum[on] = k / 900 + 0.3, rng.random()
    put("bark", mix((0.13, 0.075, 0.045), (0.42, 0.26, 0.15), np.clip(lum * 0.8 + fine * 0.2, 0, 1)) *
        (0.45 + 0.55 * (chips > 0))[..., None], chips * 2.0, np.full((n, n), 0.96))

    def painted(shape, colour, mask, base_n=None, wear=0.55):
        h, w = shape
        b_c, b_h, b_r = a_c[:h, :w] if h <= 480 else np.vstack([a_c, a_c])[:h, :w], \
            np.vstack([a_h, a_h])[:h, :w], np.vstack([a_r, a_r])[:h, :w]
        nn = max(h, w)
        worn = np.clip((fbm(nn, 10, 5, rng)[:h, :w] - wear) * 9, 0, 1) * 0.75
        speck = np.clip((rng.random((h, w)) - 0.93) * 12, 0, 1) * 0.4
        m = mask * (1 - np.maximum(worn, speck))
        tint = np.asarray(colour) * (0.95 + 0.05 * rng.random((h, w, 1)))
        return b_c * (1 - m[..., None]) + tint * m[..., None], b_h * (1 - 0.6 * m), b_r * (1 - m) + 0.62 * m

    WHITE, YELLOW, BLUE = (0.95, 0.95, 0.92), (0.96, 0.76, 0.10), (0.04, 0.27, 0.72)
    full = np.ones((128, 128))
    for nm, col in (("white", WHITE), ("yellow", YELLOW)):
        put(nm, *painted((128, 128), col, full, wear=0.60), gutter=0)
    # Accessible-stall blue is repainted with the ADA panels: crisper than the white lines
    put("blue", *painted((128, 128), BLUE, full, wear=0.76), gutter=0)
    st = 0.55 + 0.06 * rng.random((128, 128))
    put("steel", st[..., None] * np.array([0.97, 1.0, 1.03]), np.zeros((128, 128)), np.full((128, 128), 0.45), gutter=0)

    y, x = np.mgrid[0:256, 0:256].astype(float)
    c, h, r = painted((256, 256), BLUE, np.ones((256, 256)), wear=0.80)
    border = ((np.minimum(np.minimum(x, 255 - x), np.minimum(y, 255 - y)) > 8) &
              (np.minimum(np.minimum(x, 255 - x), np.minimum(y, 255 - y)) < 18)).astype(float)
    sym = np.maximum.reduce([soft(np.hypot(x - 108, y - 50), 17), soft(seg_dist(x, y, (110, 78), (118, 138)), 10),
                             soft(seg_dist(x, y, (113, 100), (160, 102)), 8), soft(seg_dist(x, y, (118, 138), (166, 138)), 10),
                             soft(seg_dist(x, y, (166, 138), (184, 196)), 10), soft(seg_dist(x, y, (184, 196), (202, 190)), 8)])
    ang = np.arctan2(y - 160, x - 118)
    wheel = soft(np.abs(np.hypot(x - 118, y - 160) - 50), 8) * ~((ang > -1.75) & (ang < 0.15))
    m = np.maximum.reduce([sym, wheel, border])
    put("ada", mix(c, WHITE, m), h, r, gutter=0)

    y, x = np.mgrid[0:512, 0:256].astype(float)
    edge = np.minimum(np.minimum(x, 255 - x), np.minimum(y, 511 - y))
    hatch = np.maximum(soft(np.abs((x + y) % 84 - 42), 9), soft(edge, 10))
    text = np.zeros((512, 256))
    draw_text(text, "NO", 128, 200, 9)
    draw_text(text, "PARKING", 128, 300, 5)
    plate = ((np.abs(x - 128) < 112) & (np.abs(y - 254) < 92)).astype(float)
    put("nopark", *painted((512, 256), YELLOW, np.maximum(hatch * (1 - plate), text)), gutter=0)
    c, h, r = painted((512, 256), WHITE, hatch, wear=0.72)
    b = soft(edge, 10)
    put("adahatch", mix(c, BLUE, b * 0.95), h, r, gutter=0)

    def tri_mask(p, q, s):
        def side(a, b):
            return (x - a[0]) * (b[1] - a[1]) - (y - a[1]) * (b[0] - a[0])
        d = np.stack([side(p, q), side(q, s), side(s, p)])
        return ((d > 0).all(0) | (d < 0).all(0)).astype(float)
    straight = np.maximum(((np.abs(x - 128) < 20) & (y > 170) & (y < 480)).astype(float), tri_mask((128, 30), (48, 190), (208, 190)))
    put("arrow", *painted((512, 256), WHITE, straight), gutter=0)
    left = np.maximum.reduce([((np.abs(x - 170) < 20) & (y > 150) & (y < 480)).astype(float),
                              ((np.abs(y - 150) < 20) & (x > 100) & (x < 190)).astype(float),
                              tri_mask((20, 150), (115, 75), (115, 225))])
    put("arrow_left", *painted((512, 256), WHITE, left), gutter=0)

    gy, gx = np.gradient(hgt)
    # No slope across cell borders
    nrm = np.stack([-gx * 1.1, gy * 1.1, np.ones_like(hgt)], -1)
    nrm /= np.linalg.norm(nrm, axis=-1, keepdims=True)
    orm = np.stack([np.ones_like(rgh), np.clip(rgh, 0, 1), np.zeros_like(rgh)], -1)
    for nm, arr in (("albedo", alb), ("normal", nrm * 0.5 + 0.5), ("orm", orm)):
        write_png(TMP / f"parking_{nm}.png", np.clip(arr, 0, 1))


def load_packed(name, data):
    img = bpy.data.images.load(str(TMP / f"parking_{name}.png"))
    if data:
        img.colorspace_settings.name = "Non-Color"
    img.pack()
    return img


def atlas_material():
    mat = bpy.data.materials.new("ParkingLot_Asphalt_Atlas")
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")

    def tex(name, data):
        t = nt.nodes.new("ShaderNodeTexImage")
        t.image = load_packed(name, data)
        return t
    nt.links.new(tex("albedo", False).outputs["Color"], bsdf.inputs["Base Color"])
    sep = nt.nodes.new("ShaderNodeSeparateColor")
    nt.links.new(tex("orm", True).outputs["Color"], sep.inputs["Color"])
    nt.links.new(sep.outputs["Green"], bsdf.inputs["Roughness"])
    nt.links.new(sep.outputs["Blue"], bsdf.inputs["Metallic"])
    nm = nt.nodes.new("ShaderNodeNormalMap")
    nt.links.new(tex("normal", True).outputs["Color"], nm.inputs["Color"])
    nt.links.new(nm.outputs["Normal"], bsdf.inputs["Normal"])
    return mat


# ================================================================ world sources

def read_glb(path):
    """[(material name, positions as x/y-north/z-up, triangles)] straight from the file, node transforms are identity."""
    b = path.read_bytes()
    jl = struct.unpack("<I", b[12:16])[0]
    j = json.loads(b[20:20 + jl])
    base = 20 + jl + 8

    def acc(i):
        a = j["accessors"][i]
        v = j["bufferViews"][a["bufferView"]]
        dt = {5126: "<f4", 5125: "<u4", 5123: "<u2"}[a["componentType"]]
        k = {"SCALAR": 1, "VEC3": 3}[a["type"]]
        return np.frombuffer(b, dt, a["count"] * k, base + v.get("byteOffset", 0) + a.get("byteOffset", 0)).reshape(-1, k)
    for nd in j["nodes"]:
        if "mesh" not in nd:
            continue
        assert not any(k in nd for k in ("translation", "rotation", "scale", "matrix")), nd
        for p in j["meshes"][nd["mesh"]]["primitives"]:
            g = acc(p["attributes"]["POSITION"]).astype(np.float64)
            name = j["materials"][p["material"]]["name"] if "material" in p else ""
            yield name, np.stack([g[:, 0], -g[:, 2], g[:, 1]], 1), acc(p["indices"]).reshape(-1, 3).astype(np.int64)


class Surface:
    """Height of the top triangle of a mesh at (x, y), split into tiles so each BVH stays small."""
    CELL = 240.0

    def __init__(self, paths, skip=()):
        vs, ts, off = [], [], 0
        for p in paths:
            for name, v, t in read_glb(p):
                if name in skip:
                    continue
                vs.append(v)
                ts.append(t + off)
                off += len(v)
        self.v, t = np.vstack(vs), np.vstack(ts)
        p = self.v[t]
        nz = (p[:, 1, 0] - p[:, 0, 0]) * (p[:, 2, 1] - p[:, 0, 1]) - (p[:, 1, 1] - p[:, 0, 1]) * (p[:, 2, 0] - p[:, 0, 0])
        self.t = t[np.abs(nz) > 1e-4]
        self.lo = self.v[self.t][:, :, :2].min(1)
        self.hi = self.v[self.t][:, :, :2].max(1)
        self.cache = {}

    def tree(self, k):
        if k not in self.cache:
            lo = np.array(k) * self.CELL
            m = ((self.hi >= lo) & (self.lo <= lo + self.CELL)).all(1)
            t = self.t[m]
            if len(t):
                ids, inv = np.unique(t, return_inverse=True)
                self.cache[k] = BVHTree.FromPolygons(self.v[ids].tolist(), inv.reshape(-1, 3).tolist(), all_triangles=True)
            else:
                self.cache[k] = None
        return self.cache[k]

    def at(self, x, y, top=400.0):
        tr = self.tree((math.floor(x / self.CELL), math.floor(y / self.CELL)))
        hit = tr.ray_cast(Vector((x, y, top)), Vector((0, 0, -1)), 800.0) if tr else (None,)
        return hit[0].z if hit[0] is not None else -1e9

    def many(self, pts):
        return np.array([self.at(x, y) for x, y in pts])


class SegIndex:
    """Centrelines with a half width, for distance queries."""

    def __init__(self):
        self.a, self.b, self.w = [], [], []

    def add(self, pts, w):
        for p, q in zip(pts, pts[1:]):
            if math.dist(p, q) > 0.05:
                self.a.append(p)
                self.b.append(q)
                self.w.append(w)

    def done(self):
        self.a, self.b, self.w = np.array(self.a), np.array(self.b), np.array(self.w)
        self.lo, self.hi = np.minimum(self.a, self.b), np.maximum(self.a, self.b)
        return self

    def near(self, lo, hi, pad):
        m = ((self.hi >= lo - pad) & (self.lo <= hi + pad)).all(1)
        s = SegIndex()
        s.a, s.b, s.w = self.a[m], self.b[m], self.w[m]
        return s

    def gap(self, pts):
        """Distance to the nearest edge (centre distance - half width) for each point, and which segment."""
        best, idx = np.full(len(pts), 1e9), np.full(len(pts), -1)
        for i in range(len(self.a)):
            d = self.b[i] - self.a[i]
            t = np.clip(((pts - self.a[i]) @ d) / (d @ d), 0, 1)
            g = np.hypot(*(pts - self.a[i] - t[:, None] * d).T) - self.w[i]
            m = g < best
            best[m], idx[m] = g[m], i
        return best, idx


# ================================================================ mesh accumulator

class Batch:
    def __init__(self):
        self.pos, self.nrm, self.uv, self.uv2, self.col = [], [], [], [], []

    def tris(self, p, n, uv, kind, tone=1.0, light=None):
        """p (T,3,3), n (T,3,3) or (T,3), uv (T,3,2) in atlas 0..1 with v up."""
        p = np.asarray(p, float)
        if not len(p):
            return
        n = np.asarray(n, float)
        if n.ndim == 2:
            n = np.repeat(n[:, None], 3, 1)
        t = np.ones(p.shape[:2]) * tone
        self.pos.append(p)
        self.nrm.append(n)
        self.uv.append(np.asarray(uv, float))
        lt = np.zeros(p.shape[:2]) if light is None else light
        self.uv2.append(np.stack([lt, np.ones(p.shape[:2]) * kind], -1))
        self.col.append(np.stack([t, t, t, np.ones_like(t)], -1))

    def quad(self, a, b, c, d, cell, size=None, tone=1.0, light=0.0, flip=None):
        """Flat quad; winding is fixed so the face looks along `flip` when given."""
        q = np.array([a, b, c, d], float)
        n = np.cross(q[1] - q[0], q[2] - q[0])
        ln = np.linalg.norm(n)
        if ln < 1e-9:
            n = np.cross(q[2] - q[0], q[3] - q[0])
            ln = np.linalg.norm(n)
            if ln < 1e-9:
                return
        n /= ln
        su, sv = size or (1.0, 1.0)
        st = np.array([[0, 0], [su, 0], [su, sv], [0, sv]], float)
        if flip is not None and n @ np.asarray(flip) < 0:
            q, st, n = q[::-1], st[::-1], -n
        uv = cell_uv(cell, st)
        ix = [[0, 1, 2], [0, 2, 3]]
        self.tris(q[ix], np.array([n, n]), uv[ix], KIND[cell], tone, np.full((2, 3), light))

    def count(self):
        return sum(len(p) for p in self.pos)

    def to_object(self, name, mat, origin=(0, 0, 0)):
        p = np.vstack(self.pos).reshape(-1, 3) - np.array(origin)
        key = np.round(p, 4)
        uniq, inv = np.unique(key, axis=0, return_inverse=True)
        f = inv.reshape(-1, 3)
        ok = (f[:, 0] != f[:, 1]) & (f[:, 1] != f[:, 2]) & (f[:, 0] != f[:, 2])
        first = np.zeros(len(f), bool)
        first[np.unique(np.sort(f, 1), axis=0, return_index=True)[1]] = True      # welding can double a face
        ok &= first
        keep = np.repeat(ok, 3)
        me = bpy.data.meshes.new(name)
        me.vertices.add(len(uniq))
        me.vertices.foreach_set("co", uniq.astype(np.float32).ravel())
        nt = int(ok.sum())
        me.loops.add(nt * 3)
        me.loops.foreach_set("vertex_index", f[ok].ravel().astype(np.int32))
        me.polygons.add(nt)
        me.polygons.foreach_set("loop_start", np.arange(0, nt * 3, 3, dtype=np.int32))
        me.update(calc_edges=True)
        for nm, arrs in (("UVMap", self.uv), ("UV2", self.uv2)):
            me.uv_layers.new(name=nm).data.foreach_set("uv", np.vstack(arrs).reshape(-1, 2)[keep].astype(np.float32).ravel())
        ca = me.color_attributes.new("Color", "FLOAT_COLOR", "CORNER")
        ca.data.foreach_set("color", np.vstack(self.col).reshape(-1, 4)[keep].astype(np.float32).ravel())
        me.color_attributes.active_color_index = 0
        me.polygons.foreach_set("use_smooth", np.ones(nt, bool))
        me.normals_split_custom_set(np.vstack(self.nrm).reshape(-1, 3)[keep].tolist())
        me.materials.append(mat)
        ob = bpy.data.objects.new(name, me)
        ob.location = origin
        bpy.context.scene.collection.objects.link(ob)
        return ob


def cell_uv(cell, st):
    """Atlas UV of 0..1 cell coordinates (t up). Tiling cells keep clear of their wrapped border."""
    x, y, w, h = CELLS[cell]
    g = 16 if cell in ("asphalt", "concrete", "bark") else 3
    u = (x + g + np.clip(st[..., 0], 0, 1) * (w - 2 * g)) / SIZE
    v = 1.0 - (y + h - g - np.clip(st[..., 1], 0, 1) * (h - 2 * g)) / SIZE
    return np.stack([u, v], -1)


# ================================================================ one lot

def rect(u0, v0, u1, v1):
    return np.array([[u0, v0], [u1, v0], [u1, v1], [u0, v1]], float)


class Lot:
    def __init__(self, rec, world, rng):
        self.rec, self.w, self.rng = rec, world, rng
        self.ring = np.array(clean_ring_xy([(x, -z) for x, z in rec["polygon"]], 0.15))
        self.holes = [np.array(h) for h in (clean_ring_xy([(x, -z) for x, z in r], 0.15) for r in rec["holes"]) if h]
        if len(self.ring) < 3:
            raise ValueError("degenerate")
        lo, hi = self.ring.min(0), self.ring.max(0)
        self.o = (lo + hi) / 2
        # Main axis: the direction most of the boundary runs in, folded to a quarter turn
        e = np.roll(self.ring, -1, 0) - self.ring
        ln = np.hypot(*e.T)
        a4 = np.arctan2(e[:, 1], e[:, 0]) * 4
        self.th = math.atan2((ln ** 2 * np.sin(a4)).sum(), (ln ** 2 * np.cos(a4)).sum()) / 4
        self.pub = world.public.near(lo, hi, 14.0)
        self.srv = world.service.near(lo, hi, 6.0)
        self.bld = [b for b, bl, bh in world.buildings if (bh >= lo - 4).all() and (bl <= hi + 4).all()]
        ob = world.obstacles
        self.obs = ob[((ob[:, :2] >= lo - 2) & (ob[:, :2] <= hi + 2)).all(1)]
        self.area = rec["area_m2"]
        self.stalls, self.kinds, self.stops, self.poles, self.arrows = [], [], [], [], []
        self.islands, self.corrals, self.cars, self.aprons = [], [], [], []
        self.tone = rng.uniform(0.80, 1.22)      # fresh seal coat to sun-bleached
        self.set_axis(0)

    def set_axis(self, quarter):
        a = self.th + quarter * math.pi / 2
        self.ang = a
        self.R = np.array([[math.cos(a), math.sin(a)], [-math.sin(a), math.cos(a)]])   # world -> local rows

    def loc(self, p):
        return (np.asarray(p) - self.o) @ self.R.T

    def wor(self, p):
        return np.asarray(p) @ self.R + self.o

    def usable(self, pts):
        """Inside the drawn slab: lot minus holes, buildings, public streets and the station site."""
        x, y = pts[:, 0], pts[:, 1]
        ok = points_in_poly_np(x, y, self.ring)
        for h in self.holes + self.bld:
            ok &= ~points_in_poly_np(x, y, h)
        ok &= self.pub.gap(pts)[0] > 0
        ok &= ~((x > ST9_BOX[0]) & (x < ST9_BOX[1]) & (y > ST9_BOX[2]) & (y < ST9_BOX[3]))
        ok &= ~self.w.in_hero(pts)                          # V16 hero buildings draw their own ground
        for other in self.w.claimed_near(self.ring.min(0), self.ring.max(0)):
            ok &= ~points_in_poly_np(x, y, other)
        return ok

    # -------------------------------------------------------- layout

    def layout(self):
        best = None
        for quarter in (0, 1):
            self.set_axis(quarter)
            L = self.loc(self.ring)
            lo, hi = L.min(0) - 7.0, L.max(0) + 7.0
            nu, nv = (np.ceil((hi - lo) / RES)).astype(int)
            uu, vv = np.meshgrid(lo[0] + (np.arange(nu) + 0.5) * RES, lo[1] + (np.arange(nv) + 0.5) * RES)
            P = self.wor(np.stack([uu.ravel(), vv.ravel()], 1))
            inside = self.usable(P)
            bad = ~inside
            sg = self.srv.gap(P)[0]
            bad |= sg < -0.75                                   # keep the mapped aisles drivable (half width 2.6)
            for ox, oy, r in self.obs:
                bad |= np.hypot(P[:, 0] - ox, P[:, 1] - oy) < r
            for ox, oy, r in POD_ZONES:
                bad |= np.hypot(P[:, 0] - ox, P[:, 1] - oy) < r
            bad |= self.w.in_hero(P, HERO_PAD)                 # stalls keep HERO_PAD off every hero wall
            pg = self.pub.gap(P)[0]
            in_b = np.zeros(len(P), bool)
            for b in self.bld:
                in_b |= points_in_poly_np(P[:, 0], P[:, 1], b)
            in_b |= self.w.in_hero(P)
            # A car needs clear ground behind the stall: the lot, an alley or the street itself
            blocked = in_b | ~(inside | (sg < 0) | (pg < 0))

            def sat(m):
                s = np.zeros((nv + 1, nu + 1), np.int32)
                s[1:, 1:] = m.reshape(nv, nu).cumsum(0).cumsum(1)
                return s
            # Grow the unusable mask by one cell so stalls keep off the kerb
            g = bad.reshape(nv, nu).copy()
            g[1:] |= bad.reshape(nv, nu)[:-1]
            g[:-1] |= bad.reshape(nv, nu)[1:]
            g[:, 1:] |= bad.reshape(nv, nu)[:, :-1]
            g[:, :-1] |= bad.reshape(nv, nu)[:, 1:]
            S, B = sat(g), sat(blocked)
            sw, sl, al = round(STALL_W / RES), round(STALL_L / RES), round(5.8 / RES)
            per = round((2 * STALL_L + AISLE) / RES)

            def box(T, r0, r1):
                return T[r1, sw:] - T[r0, sw:] - T[r1, :-sw] + T[r0, :-sw]

            def row(r, up):
                """Stall columns in the row whose low edge is raster row r; `up` = head on the low side."""
                a0, a1 = (r + sl, r + sl + al) if up else (r - al, r)
                if r < 0 or r + sl > nv or a0 < 0 or a1 > nv:
                    return []
                ok = np.flatnonzero((box(S, r, r + sl) == 0) & (box(B, a0, a1) <= sw * al * 0.06))
                out, nxt = [], -1
                ok = ok.tolist()
                i = 0
                while i < len(ok):
                    out.append(ok[i])
                    i = bisect.bisect_left(ok, ok[i] + sw)
                return out
            memo = {}
            for off in range(0, per, 2):
                rows, n = [], 0
                for base in range(off - per, nv, per):
                    for r, up in ((base, True), (base + sl + round(AISLE / RES), False)):
                        if (r, up) not in memo:
                            memo[(r, up)] = row(r, up)
                        cols = memo[(r, up)]
                        if cols:
                            rows.append((r, up, cols))
                            n += len(cols)
                if n and (best is None or n > best[0]):
                    best = (n, quarter, lo.copy(), rows)
        if best is None:
            self.set_axis(0)
            return
        _, quarter, lo, rows = best
        self.set_axis(quarter)
        for ri, (r, up, cols) in enumerate(rows):
            v0 = lo[1] + r * RES
            for c in cols:
                self.stalls.append({"row": ri, "u": lo[0] + c * RES, "v": v0, "up": up})
        self.kinds = ["std"] * len(self.stalls)
        self.assign()

    def assign(self):
        st, kinds, rng = self.stalls, self.kinds, self.rng
        n = len(st)
        ctr = self.wor(np.array([[s["u"] + STALL_W / 2, s["v"] + STALL_L / 2] for s in st]))
        doors = [np.array([p[0], -p[1]]) for p in self.w.poi_xy if math.dist((p[0], -p[1]), self.o) < 60 + math.sqrt(self.area)]
        walls = [q for b in self.bld for q in b]
        target = np.array(doors or walls or [self.o])
        reach = np.min(np.hypot(ctr[:, None, 0] - target[None, :, 0], ctr[:, None, 1] - target[None, :, 1]), 1)
        self.reach = reach

        def neighbour(i, d):
            j = i + d
            return j if 0 <= j < n and st[j]["row"] == st[i]["row"] and abs(abs(st[j]["u"] - st[i]["u"]) - STALL_W) < 0.05 else None

        def ends():
            return [i for i in range(n) if kinds[i] == "std" and (neighbour(i, 1) is None or neighbour(i, -1) is None)]
        commercial = self.rec["access"] not in ("private", "no") and bool(doors)
        # Landscaped row ends on the big lots
        if self.area > 800 and n >= 16:
            runs = defaultdict(int)
            for s in st:
                runs[s["row"]] += 1
            for i in ends():
                if runs[st[i]["row"]] >= 8 and rng.random() < 0.25:
                    kinds[i] = "island"
        # Accessible stalls by the entrance, each with its own hatched access aisle
        if n >= 5:
            want = max(1, self.rec["capacity_disabled"], math.ceil(n / 25))
            for i in np.argsort(reach):
                if want <= 0:
                    break
                if kinds[i] != "std":
                    continue
                j = next((j for j in (neighbour(i, 1), neighbour(i, -1)) if j is not None and kinds[j] == "std"), None)
                if j is not None:
                    kinds[i], kinds[j] = "ada", "adahatch"
                    want -= 1
        if n >= 12:
            e = sorted(ends(), key=lambda i: reach[i])
            for i in e[:1 + n // 60]:
                kinds[i] = "nopark"
        if self.area > 800 and commercial and n >= 20:
            mid = [i for i in range(n) if kinds[i] == "std" and neighbour(i, 1) is not None and neighbour(i, -1) is not None]
            rng.shuffle(mid)
            for i in mid[:1 + n // 70]:
                kinds[i] = "corral"
        # Light poles stand on the head line between two stalls
        if self.area > 500 and n >= 6:
            cand = []
            for i, s in enumerate(st):
                j = neighbour(i, 1)
                if j is not None:
                    cand.append((s["u"] + STALL_W, s["v"] + (0.12 if s["up"] else STALL_L - 0.12)))
            if cand:
                near_hero = self.w.in_hero(self.wor(np.array(cand)), HERO_PAD + POLE_REACH)
                self.w.hero_drops["pole spots"] += int(near_hero.sum())
                cand = [q for q, h in zip(cand, near_hero) if not h]
            rng.shuffle(cand)
            inner = self.wor(np.array(cand)) if cand else np.zeros((0, 2))
            # Interior lines first, then the perimeter
            edge = np.array([min(seg_gap(p, self.ring)) for p in inner]) if len(inner) else []
            got = []
            for k in sorted(range(len(cand)), key=lambda k: -min(edge[k], 6.0)):
                if all(math.dist(cand[k], g) > 26.0 for g in got):
                    got.append(cand[k])
            self.poles = got[:max(1, int(self.area / 550))]
        # Precast wheel stops at every single-row head line (a shared head line is pull-through)
        heads = {(round(s["u"], 1), round(s["v"] + (0 if s["up"] else STALL_L), 1)) for s in st}
        rng.random()                # was a 20 % chance of a lot without stops; still drawn so the arrows keep their layout
        if self.area > 220:
            lines = defaultdict(set)
            for s in st:
                lines[round(s["v"] + (0 if s["up"] else STALL_L), 1)].add(s["up"])
            for i, s in enumerate(st):
                if kinds[i] in ("std", "ada") and len(lines[round(s["v"] + (0 if s["up"] else STALL_L), 1)]) == 1:
                    self.stops.append((s["u"] + STALL_W / 2, s["v"] + (0.5 if s["up"] else STALL_L - 0.5)))
            if self.stops:
                clear = ~self.w.in_hero(self.wor(np.array(self.stops)), HERO_PAD)
                self.w.hero_drops["wheel stops"] += int((~clear).sum())
                self.stops = [q for q, ok in zip(self.stops, clear) if ok]
        # Lane arrows, keeping right in two-way aisles
        done = []
        for i, s in enumerate(st):
            va = s["v"] + STALL_L + AISLE / 2 if s["up"] else s["v"] - AISLE / 2
            for sgn in (1, -1):
                # Both rows of an aisle ask; the first one wins
                if any(g == sgn and abs(va - b) < 1.5 and abs(s["u"] - a) < 21.0 for a, b, g in done):
                    continue
                # Heading +u keeps to the -v side of the aisle
                a = rect(s["u"], va - sgn * 1.6 - 0.65, s["u"] + 2.6, va - sgn * 1.6 + 0.65)
                probe = np.vstack([a, a.mean(0)[None], (a + np.roll(a, 1, 0)) / 2])
                if self.usable(self.wor(probe)).all() and not self.hits_stall(a):
                    done.append((s["u"], va, sgn))
                    self.arrows.append((a, sgn, "arrow_left" if rng.random() < 0.2 else "arrow"))

    def hits_stall(self, r):
        lo, hi = r.min(0), r.max(0)
        return any(s["u"] < hi[0] and s["u"] + STALL_W > lo[0] and s["v"] < hi[1] and s["v"] + STALL_L > lo[1] for s in self.stalls)

    # -------------------------------------------------------- slab

    def paint_rects(self):
        """[(rect, cell, turn)] in local metres; later entries win where two overlap."""
        out, seen = [], set()
        # Every line that bounds an accessible stall or its access aisle is blue, whichever stall draws it
        ada_lines = {(round(s["u"] + du, 1), round(s["v"], 1)) for s, k in zip(self.stalls, self.kinds)
                     if k in ("ada", "adahatch") for du in (0.0, STALL_W)}
        for s, k in zip(self.stalls, self.kinds):
            u, v = s["u"], s["v"]
            # Texture 'up' points to the stall head
            turn = 2 if s["up"] else 0
            if k in ("nopark", "adahatch"):
                out.append((rect(u + 0.08, v + 0.1, u + STALL_W - 0.08, v + STALL_L - 0.1), k, turn))
            for du in (0.0, STALL_W):
                key = (round(u + du, 1), round(v, 1))
                if key in seen or k == "island":
                    continue
                seen.add(key)
                tail = (v + 0.3, v + STALL_L) if s["up"] else (v, v + STALL_L - 0.3)
                out.append((rect(u + du - 0.05, tail[0], u + du + 0.05, tail[1]), "blue" if key in ada_lines else "white", 0))
            if k == "ada":
                vc = v + (2.9 if s["up"] else STALL_L - 2.9)
                out.append((rect(u + 0.5, vc - 0.8, u + 2.1, vc + 0.8), "ada", turn))
        for a, sgn, cell in self.arrows:
            out.append((a, cell, 3 if sgn > 0 else 1))
        return out

    def triangulate(self, paint):
        """Delaunay triangles of the usable lot, cut along every boundary, tile line and painted edge."""
        W = self.w
        L = self.loc(self.ring)
        lo, hi = L.min(0), L.max(0)
        verts, edges = [], []

        def loop(pts, step=None):
            p = []
            for a, b in zip(pts, np.roll(pts, -1, 0)):
                k = max(1, math.ceil(math.dist(a, b) / step)) if step else 1
                p += [a + (b - a) * i / k for i in range(k)]
            b0 = len(verts)
            verts.extend(Vector(map(float, q)) for q in p)
            edges.extend((b0 + i, b0 + (i + 1) % len(p)) for i in range(len(p)))

        def line(a, b):
            verts.extend((Vector(map(float, a)), Vector(map(float, b))))
            edges.append((len(verts) - 2, len(verts) - 1))
        loop(L)
        for h in self.holes + self.bld:
            q = self.loc(h)
            if (q.max(0) >= lo).all() and (q.min(0) <= hi).all():
                loop(q)
        for other in W.claimed_near(self.ring.min(0), self.ring.max(0)):
            loop(self.loc(other))
        loop(self.loc(rect(ST9_BOX[0], ST9_BOX[2], ST9_BOX[1], ST9_BOX[3]))) if self.touches_station() else None
        for x0, y0, x1, y1 in W.hero_near(self.ring.min(0) - 2.0, self.ring.max(0) + 2.0):
            loop(self.loc(rect(x0, y0, x1, y1)))            # crisp cut along the hero wall
        for a, b, w in zip(self.pub.a, self.pub.b, self.pub.w):
            d = (b - a) / math.dist(a, b)
            nrm = np.array([-d[1], d[0]]) * w
            for s in (1, -1):
                line(self.loc(a + nrm * s), self.loc(b + nrm * s))
        for g in np.arange(math.ceil(lo[0] / TILE) * TILE, hi[0], TILE):
            line((g, lo[1] - 0.5), (g, hi[1] + 0.5))
        for g in np.arange(math.ceil(lo[1] / TILE) * TILE, hi[1], TILE):
            line((lo[0] - 0.5, g), (hi[0] + 0.5, g))
        for r, _, _ in paint:
            loop(r)
        cv, _, cf, *_ = delaunay_2d_cdt(verts, edges, [], 0, 0.004, False)
        V = np.array([(p.x, p.y) for p in cv])
        F = np.array([f for f in cf if len(f) == 3], dtype=int)
        p = V[F]
        ar = 0.5 * ((p[:, 1, 0] - p[:, 0, 0]) * (p[:, 2, 1] - p[:, 0, 1]) - (p[:, 1, 1] - p[:, 0, 1]) * (p[:, 2, 0] - p[:, 0, 0]))
        F[ar < 0] = F[ar < 0][:, ::-1]
        F = F[np.abs(ar) > 1e-5]
        cen = V[F].mean(1)
        F = F[self.usable(self.wor(cen))]
        if not len(F):
            raise ValueError("fully covered by buildings or streets")
        ids, inv = np.unique(F, return_inverse=True)
        return V[ids], inv.reshape(-1, 3)

    def walk_mesh(self):
        """The same surface without paint, plus wheel stops and islands, for a walk collider: [vertices], [indices] in Godot axes."""
        V, F = self.triangulate([])
        P = np.column_stack([self.wor(V), [self.top(v) for v in V]])
        vs, fs = [P], [F]
        n = len(P)
        for r, h in [(rect(u - 0.9, v - 0.08, u + 0.9, v + 0.08), 0.14) for u, v in self.stops] + \
                [(rect(s["u"] + 0.1, s["v"] + 0.15, s["u"] + STALL_W - 0.1, s["v"] + STALL_L - 0.15), 0.15)
                 for s, k in zip(self.stalls, self.kinds) if k == "island"]:
            z = self.corners(r)
            w = self.wor(r)
            vs.append(np.vstack([np.column_stack([w, z - 0.03]), np.column_stack([w, z + h])]))
            fs.append(n + np.array([[4, 5, 6], [4, 6, 7]] + [t for i in range(4) for t in
                                    ([i, (i + 1) % 4, 4 + (i + 1) % 4], [i, 4 + (i + 1) % 4, 4 + i])]))
            n += 8
        P = np.vstack(vs)
        return np.stack([P[:, 0], P[:, 2], -P[:, 1]], 1).astype("<f4"), np.vstack(fs).astype("<i4")

    def build_slab(self, batch):
        W = self.w
        paint = self.paint_rects()
        V, F = self.triangulate(paint)
        X = self.wor(V)

        # Height: DEM + LIFT, raised wherever the drawn terrain, a service road or a park path comes close
        z = W.ground(X) + LIFT
        z = np.maximum(z, W.roads.many(X) + ROAD_GAP)
        bary = np.array([[1, 1, 0], [0, 1, 1], [1, 0, 1], [2 / 3, 2 / 3, 2 / 3], [1.6, .2, .2], [.2, 1.6, .2], [.2, .2, 1.6]]) / 2
        big = np.flatnonzero(np.abs(ar_of(V[F])) > 0.35)
        S = (bary @ X[F[big]]).reshape(-1, 2)
        need = np.maximum(W.roads.many(S) + ROAD_GAP - 0.005, W.terrain.many(S) + 0.05).reshape(len(big), -1)
        for _ in range(6):
            short = (need - z[F[big]] @ bary.T).max(1)
            hot = short > 0
            if not hot.any():
                break
            lift = np.zeros(len(z))
            np.maximum.at(lift, F[big][hot].ravel(), np.repeat(short[hot], 3))
            z += lift
        self.V, self.F, self.X, self.z = V, F, X, z
        P = np.column_stack([X, z])
        self.bvh = BVHTree.FromPolygons(P.tolist(), F.tolist(), all_triangles=True)
        fn = np.cross(P[F[:, 1]] - P[F[:, 0]], P[F[:, 2]] - P[F[:, 0]])
        vn = np.zeros_like(P)
        for k in range(3):
            np.add.at(vn, F[:, k], fn)
        vn /= np.linalg.norm(vn, axis=1, keepdims=True)

        # What each triangle shows
        cen = V[F].mean(1)
        cell = np.full(len(F), -1)
        for i, (r, _, _) in enumerate(paint):
            a, b = r.min(0), r.max(0)
            cell[((cen > a) & (cen < b)).all(1)] = i
        # Night light from the poles, baked per vertex
        light = np.zeros(len(V))
        for q in self.poles:
            d2 = ((V - np.array(q)) ** 2).sum(1)
            light += 1.0 / (1.0 + d2 / 60.0) ** 2
        light = np.clip(light, 0, 1)
        m = cell < 0
        tl = np.floor(cen[m] / TILE)
        batch.tris(P[F[m]], vn[F[m]], cell_uv("asphalt", V[F[m]] / TILE - tl[:, None]), 0.0, self.tone, light[F[m]])
        for i, (r, nm, turn) in enumerate(paint):
            m = cell == i
            if not m.any():
                continue
            a, b = r.min(0), r.max(0)
            st = (V[F[m]] - a) / (b - a)
            if nm in ("white", "yellow", "blue"):
                k = (i * 0.137) % 0.8
                st[..., 0] = k + st[..., 0] * 0.15
            elif turn == 1:
                st = np.stack([st[..., 1], 1 - st[..., 0]], -1)
            elif turn == 2:
                st = 1 - st
            elif turn == 3:
                st = np.stack([1 - st[..., 1], st[..., 0]], -1)
            batch.tris(P[F[m]], vn[F[m]], cell_uv(nm, st), KIND[nm], 1.0, light[F[m]])
        self.light = light
        self.slab_tris = len(F)

    def touches_station(self):
        lo, hi = self.ring.min(0), self.ring.max(0)
        return hi[0] > ST9_BOX[0] and lo[0] < ST9_BOX[1] and hi[1] > ST9_BOX[2] and lo[1] < ST9_BOX[3]

    def top(self, p, default=None):
        """Slab height at a local point, or the nearest slab vertex if it is just off the edge."""
        w = self.wor(np.asarray(p, float))
        hit = self.bvh.ray_cast(Vector((w[0], w[1], 500.0)), Vector((0, 0, -1)), 900.0)
        if hit[0] is not None:
            return hit[0].z
        return float(self.z[np.argmin(((self.V - p) ** 2).sum(1))]) if default is None else default

    # -------------------------------------------------------- kerbs, aprons, furniture

    def build_edges(self, batch):
        cnt = defaultdict(int)
        for a, b, c in self.F.tolist():
            for e in ((a, b), (b, c), (c, a)):
                cnt[e] += 1
        bound = [e for e in cnt if (e[1], e[0]) not in cnt]      # interior on the left
        if not bound:
            return
        E = np.array(bound)
        A, B = self.X[E[:, 0]], self.X[E[:, 1]]
        mid, d = (A + B) / 2, B - A
        ln = np.maximum(np.hypot(*d.T), 1e-6)
        out = np.stack([d[:, 1], -d[:, 0]], 1) / ln[:, None]
        open_ = self.srv.gap(mid)[0] < 0.7
        probe = mid + out * 0.7
        for other in self.w.rings_near(mid.min(0) - 1, mid.max(0) + 1):
            if other is not self.ring:
                open_ |= points_in_poly_np(probe[:, 0], probe[:, 1], other)
        wall = np.zeros(len(E), bool)
        for b in self.bld:
            wall |= points_in_poly_np(mid[:, 0] + out[:, 0] * 0.5, mid[:, 1] + out[:, 1] * 0.5, b)
        wall |= self.w.in_hero(mid + out * 0.5)                  # a hero wall: no kerb, the slab runs into the ground
        self.find_aprons(mid, out, ln, wall)
        for c, *_ in self.aprons:
            open_ |= np.hypot(*(mid - c).T) < 3.2

        inward = defaultdict(lambda: np.zeros(2))
        low = defaultdict(bool)
        for i, (a, b) in enumerate(bound):
            inward[a] = inward[a] - out[i]
            inward[b] = inward[b] - out[i]
            if open_[i] or wall[i]:
                low[a] = low[b] = True
        rim = np.unique(E)
        deep = dict(zip(rim.tolist(), np.clip(self.z[rim] - self.w.terrain.many(self.X[rim]) + 0.12, 0.35, 2.5)))
        for i, (a, b) in enumerate(bound):
            da, db = np.array([0, 0, deep[a]]), np.array([0, 0, deep[b]])
            pa, pb = np.append(self.X[a], self.z[a]), np.append(self.X[b], self.z[b])
            o3 = np.append(out[i], 0.0)
            if open_[i] or wall[i]:
                # Plain slab edge, run into the ground
                batch.quad(pa, pb, pb - db, pa - da, "concrete", (1, 0.3), 0.8, flip=o3)
                continue

            def at(k, p):
                n = inward[k]
                l = np.linalg.norm(n)
                n = n / l if l > 0.2 else -out[i]
                n = n / max(n @ -out[i], 0.5)                     # mitre
                h = 0.012 if low[k] else 0.15
                return lambda d, t: np.array([p[0] + n[0] * d, p[1] + n[1] * d, p[2] + h * t])
            fa, fb = at(a, pa), at(b, pb)
            s = min(ln[i] / 2.5, 1.0)
            li = float(self.light[[a, b]].mean())
            up = np.array([0, 0, 1.0])
            batch.quad(pa - da, pb - db, fb(0, 0.8), fa(0, 0.8), "concrete", (s, 0.25), flip=o3)
            batch.quad(fa(0, 0.8), fb(0, 0.8), fb(0.03, 1), fa(0.03, 1), "concrete", (s, 0.03), light=li, flip=o3 + up)
            batch.quad(fa(0.03, 1), fb(0.03, 1), fb(0.13, 1), fa(0.13, 1), "concrete", (s, 0.06), light=li, flip=up)
            batch.quad(fa(0.13, 1), fb(0.13, 1), fb(0.16, -0.05), fa(0.16, -0.05), "concrete", (s, 0.1), light=li, flip=up - o3)
        for c, n, w, length in self.aprons:
            self.build_apron(batch, c, n, w, length)

    def find_aprons(self, mid, out, ln, wall):
        """Up to two curb cuts where the lot faces a street, at mapped driveways first."""
        g, idx = self.pub.gap(mid) if len(self.pub.a) else (np.full(len(mid), 1e9), None)
        cand = []
        for i in np.flatnonzero((g < 5.0) & ~wall & (ln > 0.3)):
            a, b = self.pub.a[idx[i]], self.pub.b[idx[i]]
            t = (b - a) / math.dist(a, b)
            foot = a + t * np.clip((mid[i] - a) @ t, 0, math.dist(a, b))
            v = foot - mid[i]
            L = np.linalg.norm(v)
            if L < 1.0 or (v / L) @ out[i] < 0.9:
                continue
            if len(self.obs) and np.hypot(*(self.obs[:, :2] - mid[i]).T).min() < 3.2:
                continue
            inner = self.loc(mid[i] - out[i] * 2.5)
            free = not self.hits_stall(rect(inner[0] - 2, inner[1] - 2, inner[0] + 2, inner[1] + 2))
            sd = self.srv.gap(mid[i:i + 1])[0][0]
            cand.append((0 if sd < 0 else 1, 0 if free else 1, self.rng.random(), i, v / L, L - self.pub.w[idx[i]] + WALK_OF(self.pub.w[idx[i]])))
        cand.sort(key=lambda c: c[:3])
        for c in cand:
            if len(self.aprons) >= (2 if self.area > 500 else 1):
                break
            m = mid[c[3]]
            if all(np.linalg.norm(m - a[0]) > 14 for a in self.aprons):
                self.aprons.append((m, c[4], 5.4, c[5]))

    def build_apron(self, batch, c, n, width, length):
        """Concrete ramp from the slab over sidewalk and kerb to the gutter, draped on whatever is drawn there."""
        W = self.w
        side = np.array([-n[1], n[0]])
        ns, nc = max(4, math.ceil((length + 0.25) / 0.45)), 6
        rows = []
        for i in range(ns + 1):
            s = -0.15 + (length + 0.3) * i / ns
            half = width / 2 + 0.9 * max(0.0, s / length - 0.55) / 0.45
            rows.append([c + n * s + side * (half * (2 * k / nc - 1)) for k in range(nc + 1)])
        P = np.array(rows)
        q = P.reshape(-1, 2)
        z = np.maximum.reduce([W.ground(q) + 0.02, W.roads.many(q), W.walks.many(q)]).reshape(ns + 1, nc + 1)
        z[0] = np.maximum(z[0], [self.top(self.loc(p)) for p in P[0]])
        # Ease the steps out, never below what is underneath
        ease = z.copy()
        for _ in range(4):
            ease[1:-1] = np.maximum(z[1:-1], (ease[:-2] + ease[1:-1] + ease[2:]) / 3)
        z = ease + 0.018
        P3 = np.dstack([P, z])
        up = np.array([0, 0, 1.0])
        for i in range(ns):
            for k in range(nc):
                batch.quad(P3[i, k], P3[i, k + 1], P3[i + 1, k + 1], P3[i + 1, k], "concrete", (0.4, 0.2), 0.97, flip=up)
            for k, s in ((0, -1), (nc, 1)):
                batch.quad(P3[i, k], P3[i + 1, k], P3[i + 1, k] - up * 0.2, P3[i, k] - up * 0.2, "concrete", (0.3, 0.1), 0.9, flip=np.append(side * s, 0))

    def box(self, batch, r, z0, z1, cell, chamfer=0.0, light=0.0, tone=1.0):
        """Box on a local rect; z0/z1 are 4 corner heights. The top is drawn in by `chamfer`."""
        c = r.mean(0)
        inner = r + np.sign(c - r) * chamfer
        bot = np.column_stack([self.wor(r), z0])
        top = np.column_stack([self.wor(inner), z1])
        ctr = self.wor(c)
        for i in range(4):
            j = (i + 1) % 4
            o = (bot[i] + bot[j]) / 2 - np.append(ctr, bot[:, 2].mean())
            o[2] = 0.0
            batch.quad(bot[i], bot[j], top[j], top[i], cell, (min(1, math.dist(r[i], r[j]) / 2.5), 0.08), tone, light, flip=o)
        batch.quad(*top, cell, tuple(np.minimum(1, (r[2] - r[0]) / 2.5)), tone, light, flip=(0, 0, 1))

    def corners(self, r):
        return np.array([self.top(q) for q in r])

    def build_furniture(self, batch):
        for u, v in self.stops:
            r = rect(u - 0.9, v - 0.08, u + 0.9, v + 0.08)
            z = self.corners(r)
            self.box(batch, r, z - 0.02, z + 0.14, "concrete", 0.025, 0.0, 1.1)
        for s, k in zip(self.stalls, self.kinds):
            u, v = s["u"], s["v"]
            if k == "island":
                r = rect(u + 0.1, v + 0.15, u + STALL_W - 0.1, v + STALL_L - 0.15)
                z = self.corners(r)
                self.box(batch, r, z - 0.03, z + 0.15, "concrete", 0.03)
                b = rect(u + 0.28, v + 0.33, u + STALL_W - 0.28, v + STALL_L - 0.33)
                # Mounded bark: a raised ridge along the middle
                zb = self.corners(b)
                B = np.column_stack([self.wor(b), zb + 0.155])
                m0 = np.append(self.wor([u + STALL_W / 2, v + 1.3]), (zb[0] + zb[1]) / 2 + 0.29)
                m1 = np.append(self.wor([u + STALL_W / 2, v + STALL_L - 1.3]), (zb[2] + zb[3]) / 2 + 0.29)
                for a, c, d, e in ((B[0], B[1], m0, m0), (B[1], B[2], m1, m0), (B[2], B[3], m1, m1), (B[3], B[0], m0, m1)):
                    batch.quad(a, c, d, e, "bark", (1, 0.6), flip=(0, 0, 1))
            elif k == "corral":
                back = v + 0.45 if s["up"] else v + STALL_L - 0.45
                front = v + STALL_L - 0.5 if s["up"] else v + 0.5
                lo, hi = min(back, front), max(back, front)
                t = 0.03
                for x in (u + 0.35, u + STALL_W - 0.35):
                    for y in (lo, (lo + hi) / 2, hi):
                        r = rect(x - t, y - t, x + t, y + t)
                        z = self.corners(r)
                        self.box(batch, r, z - 0.02, z + 1.02, "steel")
                    for h in (0.45, 0.97):
                        r = rect(x - t, lo, x + t, hi)
                        z = self.corners(r)
                        self.box(batch, r, z + h, z + h + 0.05, "steel")
                for h in (0.45, 0.97):
                    r = rect(u + 0.35, back - t, u + STALL_W - 0.35, back + t)
                    z = self.corners(r)
                    self.box(batch, r, z + h, z + h + 0.05, "steel")

    # -------------------------------------------------------- data for the game

    def heading(self, s):
        """Godot yaw that points a model's -Z nose at the stall head."""
        d = np.array([0.0, -1.0 if s["up"] else 1.0]) @ self.R        # world x/y-north
        return math.atan2(-d[0], d[1])

    def park(self, i, rng, model):
        """Seats `model` in stall i on the plane through its own four tyres. False (and why, in World.park_fail) if it
        cannot sit there without a lifted tyre, a bumper in the ground, or a wall through it."""
        geo = self.w.car_geom[model]
        s = self.stalls[i]
        nose = np.array([0.0, -1.0 if s["up"] else 1.0])              # local direction to the stall head
        side = np.array([1.0, 0.0])
        # Long trucks back off the head until the front tyres clear the wheel stop; the tail hangs into the aisle
        shift = max(0.0, geo["tyre_front"] + WHEEL_STOP_CLEAR - STALL_L / 2)
        c = np.array([s["u"] + STALL_W / 2 + rng.uniform(-0.10, 0.10), s["v"] + STALL_L / 2]) - nose * shift
        yaw = self.heading(s) + math.radians(rng.uniform(-1.2, 1.2))
        off = np.array([side * a + nose * b for b in (geo["axle_f"], -geo["axle_r"]) for a in (-geo["track"], geo["track"])])
        tyres = np.array([self.top(c + o) for o in off])
        A = np.column_stack([np.ones(4), off])
        coef = np.linalg.lstsq(A, tyres, rcond=None)[0]             # z0 at the car origin, slope along u, along v
        fold = float(np.abs(A @ coef - tyres).max())
        hw = geo["half_w"] + 0.08
        rel = np.array([side * a + nose * b for a in (-hw, 0.0, hw) for b in np.linspace(geo["front"], -geo["rear"], 6)])
        foot = self.wor(c + rel)
        why = None
        if fold > 0.012:
            why = "fold under a tyre"
        elif self.w.in_building_box(foot):
            why = "building collision box"
        elif self.w.in_hero(foot, HERO_PAD).any():
            why = "V16 hero footprint"
        else:
            under = np.array([self.top(c + q, -1e9) for q in rel])     # off the slab there is nothing to hit
            rise = float((under - (coef[0] + rel @ coef[1:])).max())
            if rise > BUMPER_CLEAR:
                why = "bumper in the ground"
        if why:
            self.w.park_fail[why] += 1
            return False
        self.w.seat.append((fold, rise, shift))
        g = coef[1:] @ self.R
        w = self.wor(c)
        self.cars.append([round(w[0], 2), round(float(coef[0]) + 0.004, 3), round(-w[1], 2), round(yaw, 3),
                          round(-g[0], 4), round(g[1], 4), model])
        return True


def WALK_OF(w):
    """Corridor half widths include the sidewalk; the apron must reach the road edge beyond it."""
    return WALK if any(abs(w - h - WALK) < 1e-6 for h in ROAD_HALF.values()) else 0.05


def ar_of(p):
    return 0.5 * ((p[:, 1, 0] - p[:, 0, 0]) * (p[:, 2, 1] - p[:, 0, 1]) - (p[:, 1, 1] - p[:, 0, 1]) * (p[:, 2, 0] - p[:, 0, 0]))


def seg_gap(p, ring):
    for a, b in zip(ring, np.roll(ring, -1, 0)):
        d = b - a
        t = min(1, max(0, (p - a) @ d / max(d @ d, 1e-9)))
        yield float(np.linalg.norm(p - a - t * d))


# ================================================================ world

class World:
    def __init__(self):
        study = json.loads((DATA / "study_area.json").read_text())
        st = study["station"]
        self.proj = LocalProjection(st["lat"], st["lon"])
        self.dem = DEMSampler(bpy, DATA / "dem_fma9.tif", self.proj)
        self.terrain = Surface([ASSETS / "terrain_roads_v4.glb"], skip=("Terrain_Maquette_Plinth", "Water_Reservoir_Pond"))
        self.roads = Surface([ASSETS / "roads_v7_seamless.glb"])
        self.walks = Surface([ASSETS / "pbot_sidewalks_v4.glb"])
        osm = json.loads((DATA / "osm_fma9.json").read_text())["elements"]
        nodes = {e["id"]: self.proj.ll_to_xy(e["lon"], e["lat"]) for e in osm if e["type"] == "node"}
        self.public, self.service = SegIndex(), SegIndex()
        for e in osm:
            hw = e.get("tags", {}).get("highway", "") if e["type"] == "way" else ""
            pts = [nodes[n] for n in e.get("nodes", []) if n in nodes] if hw else []
            if hw in ROAD_HALF:
                for p, q in zip(pts, pts[1:]):
                    far = math.hypot((p[0] + q[0]) / 2, (p[1] + q[1]) / 2) > SIDEWALK_MAX_R
                    self.public.add([p, q], ROAD_HALF[hw] + (0.05 if far else WALK))
            elif hw == "service":
                self.service.add(pts, 2.6)
        self.public.done()
        self.service.done()
        self.buildings = []
        for f in json.loads((DATA / "buildings.geojson").read_text())["features"]:
            g = f["geometry"]
            if not g:
                continue
            for poly in [g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]:
                r = np.array(clean_ring_xy([self.proj.ll_to_xy(c[0], c[1]) for c in poly[0]], 0.28))
                if len(r) >= 3:
                    self.buildings.append((r, r.min(0), r.max(0)))
        inst = json.loads((ROOT / "godot_sim/data/sim_v4_instances.json").read_text())
        obs = []
        for key, r in {"conifers": 1.0, "broadleaves": 0.9, "streetlights": 0.5, "power_poles": 0.5, "hydrants_3d": 1.2,
                       "gas_meters": 0.6, "electric_meters": 0.5, "trimet_poles": 0.5, "signs_stop": 0.4, "signal_gantries": 0.6,
                       "bushes": 0.8, "bark_beds": 1.2, "fences_cedar": 1.3, "fences_chainlink": 1.3, "fences_cedar_wire": 1.3,
                       "hedges_boxwood": 1.0, "hedges_arborvitae": 1.0, "retaining_walls": 1.2, "bike_racks": 0.7}.items():
            obs += [(t[0], -t[2], r) for t in inst.get(key, [])]
        self.obstacles = np.array(obs)
        self.boxes = np.array(inst["building_obbs"])[:, :5]
        hm = inst["dem_heightmap"]
        self.hm = np.array(hm["heights"]).reshape(hm["n"], hm["n"])
        self.claimed, self.rings, self.poi_xy = [], [], []
        cuts = load_hero_cuts()
        self.hero_ids = [h for h, _ in cuts]
        self.hero = np.array([r for _, r in cuts], float).reshape(-1, 4)       # x0, y0, x1, y1
        self.car_geom = {}
        self.park_fail, self.hero_drops, self.seat = defaultdict(int), defaultdict(int), []

    def hero_near(self, lo, hi):
        """Hero footprints (x0, y0, x1, y1) overlapping the box lo..hi."""
        h = self.hero
        return h[(h[:, 2] >= lo[0]) & (h[:, 0] <= hi[0]) & (h[:, 3] >= lo[1]) & (h[:, 1] <= hi[1])]

    def in_hero(self, pts, pad=0.0):
        """Which points lie inside a V16 hero footprint grown by `pad`."""
        pts = np.asarray(pts, float).reshape(-1, 2)
        out = np.zeros(len(pts), bool)
        if not len(pts) or not len(self.hero):
            return out
        for x0, y0, x1, y1 in self.hero_near(pts.min(0) - pad, pts.max(0) + pad):
            out |= (pts[:, 0] > x0 - pad) & (pts[:, 0] < x1 + pad) & (pts[:, 1] > y0 - pad) & (pts[:, 1] < y1 + pad)
        return out

    def ground(self, pts):
        """The level the road builder used: the DEM, or the drawn terrain + 0.16 where that is higher."""
        return np.maximum(self.dem.sample_array(pts[:, 0], pts[:, 1]), self.terrain.many(pts) + 0.16)

    def collider(self, pts):
        u, v = (pts[:, 0] + 2100) / 4200 * 192, (-pts[:, 1] + 2100) / 4200 * 192
        ok = (u > 0) & (u < 192) & (v > 0) & (v < 192)
        u, v = np.clip(u, 0, 191.999), np.clip(v, 0, 191.999)
        i, j = u.astype(int), v.astype(int)
        a, b = u - i, v - j
        h = self.hm
        return (h[j, i] * (1 - a) + h[j, i + 1] * a) * (1 - b) + (h[j + 1, i] * (1 - a) + h[j + 1, i + 1] * a) * b, ok

    def in_building_box(self, pts):
        """The game collides with one oriented box per building, which is larger than an L-shaped footprint."""
        b = self.boxes[np.hypot(self.boxes[:, 0] - pts[0, 0], self.boxes[:, 1] + pts[0, 1]) < 120.0]
        dx, dz = pts[:, 0][:, None] - b[:, 0], -pts[:, 1][:, None] - b[:, 1]
        c, s = np.cos(b[:, 4]), np.sin(b[:, 4])
        return bool(((np.abs(dx * c - dz * s) < b[:, 2] / 2) & (np.abs(dx * s + dz * c) < b[:, 3] / 2)).any())

    def claimed_near(self, lo, hi):
        return [r for r in self.claimed if (r.max(0) > lo).all() and (r.min(0) < hi).all()]

    def rings_near(self, lo, hi):
        return [r for r in self.rings if (r.max(0) > lo).all() and (r.min(0) < hi).all()]


# ================================================================ MultiMesh templates: colour per vertex,
# UV = roughness/metallic, UV2 = body-paint mask/emission mask

def prop_material():
    m = bpy.data.materials.new("ParkingProp_VertexColor")
    m.use_nodes = True
    nt = m.node_tree
    bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    a = nt.nodes.new("ShaderNodeVertexColor")
    a.layer_name = "Color"
    nt.links.new(a.outputs["Color"], bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = 0.4
    return m


class PropBatch(Batch):
    def add(self, p, n, rgb, rough, metal, paint=0.0, glow=0.0):
        p = np.asarray(p, float)
        s = p.shape[:2]
        self.pos.append(p)
        self.nrm.append(np.asarray(n, float))
        r_arr = np.broadcast_to(np.asarray(rough, float), s)
        m_arr = np.broadcast_to(np.asarray(metal, float), s)
        self.uv.append(np.stack([r_arr, m_arr], axis=-1).copy())
        self.uv2.append(np.broadcast_to([paint, glow], s + (2,)).copy())
        rgb_arr = np.broadcast_to(np.asarray(rgb, float), s + (3,))
        self.col.append(np.concatenate([rgb_arr, np.ones(s + (1,))], axis=-1).copy())


# (source GLB, template node, share of the parked fleet). SE Portland: Subarus and Priuses, and a lot of Teslas.
CAR_MODELS = (
    ("v15_car_subaru_outback.glb", "ParkedCar_Subaru", 0.17),
    ("v15_car_toyota_prius.glb", "ParkedCar_Prius", 0.13),
    ("v15_car_honda_crv.glb", "ParkedCar_CRV", 0.14),
    ("v15_car_rivian_r1s.glb", "ParkedCar_Rivian", 0.08),
    ("v15_car_ford_f150.glb", "ParkedCar_F150", 0.10),
    ("v15_car_tesla_modely.glb", "ParkedCar_ModelY", 0.22),
    ("v15_car_tesla_cybertruck.glb", "ParkedCar_Cybertruck", 0.09),
    ("v15_car_tesla_cybercab.glb", "ParkedCar_Cybercab", 0.07),
)
FALLBACK_CAR = "ParkedCar_Prius"      # a long truck that cannot sit in a stall gets this instead
# Body paint (roughness, metallic, UV2 paint flag). Flag 1.0 = instance colour under clearcoat, 0.75 = instance colour
# as bare metal with no clearcoat (PROP_SHADER), which keeps the Cybertruck raw brushed stainless.
PAINT_FINISH = {
    "ParkedCar_ModelY": (0.18, 0.45, 1.0),
    "ParkedCar_Cybertruck": (0.34, 0.92, 0.75),
    "ParkedCar_Cybercab": (0.20, 0.62, 1.0),
}
DEFAULT_FINISH = (0.22, 0.38, 1.0)
SKIP_CAR_OBJ_PREFIXES = ("Airbag", "Engine_Bay")
SKIP_CAR_MAT_NAMES = {"InteriorDark", "Car_Nylon"}
PAINT_MAT_NAMES = {"Car_Paint", "BodyPaint"}
GLASS_MAT_NAMES = {"Car_Glass", "Windshield_Glass", "GlassTinted"}
HEADLIGHT_MAT_NAMES = {"Headlight_Glass", "HeadlightGlow"}
TAILLIGHT_MAT_NAMES = {"Taillight_Glass", "TaillightRed", "BrakeLight"}
DECIMATE_MIN_TRIS = 200
DECIMATE_RATIOS = {
    "Car_Paint": 0.55,
    "BodyPaint": 0.55,
    "Car_Body": 0.42,
    "Car_Body_Parts": 0.42,
    "BodyCladding": 0.45,
    "TireRubber": 0.35,
    "WheelAlloy": 0.40,
    "ChromeTrim": 0.38,
    "Car_Glass": 0.45,
    "Windshield_Glass": 0.45,
}


def _srgb_to_linear(c):
    c = np.clip(np.asarray(c, dtype=np.float64), 0.0, 1.0)
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def _trace_image_socket(socket, default_chan=None, depth=0):
    """Walk upstream links from a BSDF input socket to find a linked Image Texture, channel index, and scalar factor."""
    if depth > 6 or socket is None or not socket.is_linked:
        return None, default_chan, 1.0
    link = socket.links[0]
    node = link.from_node
    if node.type == "TEX_IMAGE":
        return node.image, default_chan, 1.0
    if node.type in ("SEPARATE_COLOR", "SEPRGB"):
        chan_map = {"Red": 0, "R": 0, "Green": 1, "G": 1, "Blue": 2, "B": 2}
        chan = chan_map.get(link.from_socket.name, default_chan)
        return _trace_image_socket(node.inputs[0], chan, depth + 1)
    if node.type == "MATH" and node.operation == "MULTIPLY":
        scale = 1.0
        linked_inp = None
        for inp in node.inputs:
            if inp.is_linked and linked_inp is None:
                linked_inp = inp
            elif not inp.is_linked:
                scale *= float(inp.default_value)
        img, chan, sub_scale = _trace_image_socket(linked_inp, default_chan, depth + 1)
        return img, chan, scale * sub_scale
    for inp in node.inputs:
        if inp.is_linked:
            return _trace_image_socket(inp, default_chan, depth + 1)
    return None, default_chan, 1.0


def _sample_image_uv(img, tri_uv, img_cache):
    """Sample RGBA float32 pixels from a Blender image at per-triangle-corner UVs (T, 3, 2), inset from tile borders."""
    if img is None or tri_uv is None:
        return None
    key = img.name
    if key not in img_cache:
        n_px = len(img.pixels)
        w, h = img.size[0], img.size[1]
        if w <= 0 or h <= 0 or n_px != w * h * 4:
            img_cache[key] = None
        else:
            buf = np.empty(n_px, dtype=np.float32)
            img.pixels.foreach_get(buf)
            img_cache[key] = buf.reshape(h, w, 4)
    arr = img_cache[key]
    if arr is None:
        return None
    h, w, _ = arr.shape
    cen = tri_uv.mean(axis=1, keepdims=True)
    uv = tri_uv * 0.85 + cen * 0.15
    u = np.where((uv[..., 0] >= 0.0) & (uv[..., 0] <= 1.0), uv[..., 0], uv[..., 0] % 1.0)
    v = np.where((uv[..., 1] >= 0.0) & (uv[..., 1] <= 1.0), uv[..., 1], uv[..., 1] % 1.0)
    ix = np.clip(np.floor(u * (w - 1) + 0.5).astype(np.int32), 0, w - 1)
    iy = np.clip(np.floor(v * (h - 1) + 0.5).astype(np.int32), 0, h - 1)
    return arr[iy, ix]


def car_template(glb, name, mat, finish=DEFAULT_FINISH):
    """One-surface sculpted MultiMesh copy of a V16 vehicle; skips airbags/engine bay and bakes per-corner PBR + paint mask."""
    import bmesh

    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(ASSETS / glb))
    new = [o for o in bpy.data.objects if o not in before]
    batch = PropBatch()
    img_cache = {}

    for o in [o for o in new if o.type == "MESH"]:
        o_base = o.name.split(".")[0]
        if o_base.startswith(SKIP_CAR_OBJ_PREFIXES):
            continue
        is_wheel = o_base.startswith("Wheel")
        is_interior = o_base == "Interior_Cabin"
        neg_scale = o.matrix_world.determinant() < 0.0

        for i, slot in enumerate(o.material_slots):
            if slot.material is None:
                continue
            nm = slot.material.name.split(".")[0]
            if nm in SKIP_CAR_MAT_NAMES:
                continue
            bsdf = None
            if slot.material.use_nodes and slot.material.node_tree is not None:
                bsdf = next((n for n in slot.material.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)

            is_paint = nm in PAINT_MAT_NAMES
            is_glass = nm in GLASS_MAT_NAMES
            is_headlight = nm in HEADLIGHT_MAT_NAMES
            is_taillight = nm in TAILLIGHT_MAT_NAMES

            me = o.data.copy()
            part = bpy.data.objects.new("part", me)
            bpy.context.scene.collection.objects.link(part)
            part.matrix_world = o.matrix_world
            bm = bmesh.new()
            bm.from_mesh(me)
            bmesh.ops.delete(bm, geom=[f for f in bm.faces if f.material_index != i], context="FACES")
            if not bm.faces:
                bm.free()
                bpy.data.objects.remove(part)
                bpy.data.meshes.remove(me)
                continue
            bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=0.0008)
            tri_count = sum(max(len(f.verts) - 2, 1) for f in bm.faces)
            bm.to_mesh(me)
            bm.free()

            if tri_count >= DECIMATE_MIN_TRIS:
                if is_paint:
                    ratio = DECIMATE_RATIOS.get(nm, 0.55)
                elif is_interior:
                    ratio = 0.35
                elif is_wheel:
                    ratio = 0.40
                else:
                    ratio = DECIMATE_RATIOS.get(nm, 0.40)
                if ratio < 0.999:
                    mod = part.modifiers.new("d", "DECIMATE")
                    mod.decimate_type = "COLLAPSE"
                    mod.ratio = ratio
                    mod.delimit = {"UV"}

            ev = part.evaluated_get(bpy.context.evaluated_depsgraph_get())
            em = ev.to_mesh()
            em.calc_loop_triangles()
            n_tris = len(em.loop_triangles)
            if n_tris:
                v = np.array([o.matrix_world @ q.co for q in em.vertices], dtype=np.float64)
                F = np.array([t.vertices[:] for t in em.loop_triangles], dtype=np.int32)
                tri_loops = np.empty(n_tris * 3, dtype=np.int32)
                em.loop_triangles.foreach_get("loops", tri_loops)
                tri_loops = tri_loops.reshape(n_tris, 3)
                if neg_scale:
                    F = F[:, ::-1]
                    tri_loops = tri_loops[:, ::-1]
                P = v[F]
                fn = np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0])
                un = fn / np.maximum(np.linalg.norm(fn, axis=1, keepdims=True), 1e-12)
                # Smooth across edges under 40 degrees
                around = defaultdict(list)
                for t_idx, f in enumerate(F.tolist()):
                    for q in f:
                        around[q].append(t_idx)
                N = np.array([[(fn[[k for k in around[q] if un[k] @ un[t_idx] > 0.766]]).sum(0) for q in f]
                              for t_idx, f in enumerate(F.tolist())], dtype=np.float64)
                N = N.reshape(-1, 3, 3)
                N /= np.maximum(np.linalg.norm(N, axis=2, keepdims=True), 1e-12)

                tri_uv = None
                uv_layer = em.uv_layers.active
                if uv_layer is not None and len(uv_layer.data) == len(em.loops) and len(em.loops) > 0:
                    all_uv = np.empty(len(em.loops) * 2, dtype=np.float32)
                    uv_layer.data.foreach_get("uv", all_uv)
                    tri_uv = all_uv.reshape(len(em.loops), 2)[tri_loops]

                if is_paint:
                    col = [1.0, 1.0, 1.0]
                    rough, metal, paint_flag = finish
                elif is_glass:
                    col = [0.025, 0.032, 0.042]
                    rough = 0.06
                    metal = 0.25
                    paint_flag = 0.0
                elif is_headlight:
                    col = [0.88, 0.92, 0.96]
                    rough = 0.08
                    metal = 0.05
                    paint_flag = 0.0
                elif is_taillight:
                    col = [0.58, 0.03, 0.03]
                    rough = 0.10
                    metal = 0.05
                    paint_flag = 0.0
                else:
                    paint_flag = 0.0
                    # Sample packed albedo/ORM atlas per triangle corner when textured (preserves tires, alloy wheels, trim, chrome)
                    alb_img, _, _ = _trace_image_socket(bsdf.inputs["Base Color"] if bsdf else None)
                    sampled_alb = _sample_image_uv(alb_img, tri_uv, img_cache)
                    if sampled_alb is not None:
                        rgb = sampled_alb[..., :3].astype(np.float64)
                        if alb_img.colorspace_settings.name == "sRGB":
                            rgb = _srgb_to_linear(rgb)
                        lum = rgb[..., 0] * 0.2126 + rgb[..., 1] * 0.7152 + rgb[..., 2] * 0.0722
                        col = np.where((lum < 0.032)[..., None], np.maximum(rgb, 0.026), rgb)
                    elif bsdf is not None and not bsdf.inputs["Base Color"].is_linked:
                        col = list(bsdf.inputs["Base Color"].default_value)[:3]
                    elif nm == "TireRubber":
                        col = [0.042, 0.044, 0.048]
                    elif nm in ("WheelAlloy", "ChromeTrim"):
                        col = [0.76, 0.78, 0.82]
                    else:
                        col = [0.065, 0.068, 0.074]

                    r_img, r_chan, r_scale = _trace_image_socket(bsdf.inputs["Roughness"] if bsdf else None, default_chan=1)
                    sampled_r = _sample_image_uv(r_img, tri_uv, img_cache)
                    if sampled_r is not None and r_chan is not None:
                        rough = np.clip(sampled_r[..., r_chan].astype(np.float64) * r_scale, 0.06, 0.95)
                    elif bsdf is not None and not bsdf.inputs["Roughness"].is_linked:
                        rough = float(np.clip(bsdf.inputs["Roughness"].default_value, 0.06, 0.95))
                    elif nm == "TireRubber":
                        rough = 0.82
                    elif nm in ("WheelAlloy", "ChromeTrim"):
                        rough = 0.20
                    else:
                        rough = 0.65

                    m_img, m_chan, m_scale = _trace_image_socket(bsdf.inputs["Metallic"] if bsdf else None, default_chan=2)
                    sampled_m = _sample_image_uv(m_img, tri_uv, img_cache)
                    if sampled_m is not None and m_chan is not None:
                        metal = np.clip(sampled_m[..., m_chan].astype(np.float64) * m_scale, 0.0, 0.90)
                    elif bsdf is not None and not bsdf.inputs["Metallic"].is_linked:
                        metal = float(np.clip(bsdf.inputs["Metallic"].default_value, 0.0, 0.90))
                    elif nm in ("WheelAlloy", "ChromeTrim"):
                        metal = 0.88
                    else:
                        metal = 0.05

                batch.add(P, N, col, rough, metal, paint_flag)
            ev.to_mesh_clear()
            bpy.data.objects.remove(part)
            bpy.data.meshes.remove(me)
    for o in new:
        bpy.data.objects.remove(o)

    if not batch.pos:
        raise RuntimeError(f"car_template({glb}): no mesh geometry baked for {name}")
    # Normalize tire contact plane to exact Z=0.000 in Blender (= min_y=0.000 in Godot Y-up GLB)
    min_z = min(float(p[:, :, 2].min()) for p in batch.pos)
    if abs(min_z) > 1e-6:
        for p in batch.pos:
            p[:, :, 2] -= min_z
    min_z_after = min(float(p[:, :, 2].min()) for p in batch.pos)
    assert abs(min_z_after) < 1e-5, f"{name}: min_z={min_z_after} != 0"
    ob = batch.to_object(name, mat)
    return ob, batch.count()


# Lofted low-poly stand-ins, used only when a Tesla source GLB is missing. Nose at t = 0. Rows are
# (t, bottom, beltline, top, belt half width, top half width, roof glass, side glass): heights in metres, half widths as a
# share of W / 2, and a row's two flags colour the span to the next row. `crown` bows the roof across.
SILHOUETTES = {
    # Fastback crossover: rounded nose, panoramic glass roof running into the rear glass, ducktail lip
    "ParkedCar_ModelY": {"L": 4.75, "W": 1.92, "H": 1.62, "crown": 0.05, "axles": (1.49, 1.40), "tyre": 0.71,
                         "hub": (0.10, 0.105, 0.11), "front_lamp": ("pair", 0.52, 0.05), "rear_lamp": ("bar", 0.90, 0.05),
                         "stations": [(0.00, 0.30, 0.55, 0.62, 0.80, 0.55, 0, 0), (0.04, 0.22, 0.68, 0.74, 0.93, 0.80, 0, 0),
                                      (0.14, 0.20, 0.80, 0.86, 0.98, 0.88, 0, 0), (0.30, 0.20, 0.88, 0.95, 1.00, 0.88, 1, 1),
                                      (0.45, 0.20, 0.92, 1.50, 1.00, 0.72, 1, 1), (0.58, 0.20, 0.93, 1.57, 1.00, 0.74, 1, 1),
                                      (0.72, 0.20, 0.94, 1.51, 1.00, 0.72, 1, 1), (0.86, 0.22, 0.95, 1.26, 0.98, 0.68, 0, 0),
                                      (0.95, 0.28, 0.96, 1.05, 0.95, 0.72, 0, 0), (1.00, 0.36, 0.92, 0.99, 0.86, 0.66, 0, 0)]},
    # Stainless origami wedge: flat nose under a full-width lightbar, one straight roof line from the apex down the vault
    "ParkedCar_Cybertruck": {"L": 5.68, "W": 2.03, "H": 1.79, "crown": 0.0, "axles": (1.94, 1.70), "tyre": 0.89,
                             "hub": (0.07, 0.072, 0.078), "front_lamp": ("bar", 0.985, 0.03), "rear_lamp": ("bar", 1.16, 0.04),
                             "stations": [(0.00, 0.42, 0.95, 1.02, 0.92, 0.88, 0, 0), (0.02, 0.35, 1.04, 1.10, 1.00, 0.95, 0, 0),
                                          (0.27, 0.35, 1.10, 1.24, 1.00, 0.93, 1, 1), (0.50, 0.35, 1.14, 1.79, 1.00, 0.70, 1, 1),
                                          (0.62, 0.35, 1.15, 1.66, 1.00, 0.72, 0, 0), (0.99, 0.40, 1.17, 1.25, 1.00, 0.96, 0, 0),
                                          (1.00, 0.45, 1.10, 1.22, 0.98, 0.94, 0, 0)]},
    # Two-seat robotaxi coupe: short glass band, solid fastback (no rear window) into a tail clamshell and full-width bar
    "ParkedCar_Cybercab": {"L": 4.35, "W": 1.85, "H": 1.38, "crown": 0.04, "axles": (1.40, 1.36), "tyre": 0.73,
                           "hub": (0.62, 0.50, 0.32), "front_lamp": ("bar", 0.56, 0.03), "rear_lamp": ("bar", 0.82, 0.04),
                           "stations": [(0.00, 0.30, 0.55, 0.60, 0.78, 0.55, 0, 0), (0.05, 0.22, 0.66, 0.72, 0.93, 0.80, 0, 0),
                                        (0.22, 0.20, 0.76, 0.82, 1.00, 0.86, 1, 1), (0.38, 0.20, 0.82, 1.28, 1.00, 0.68, 0, 1),
                                        (0.52, 0.20, 0.84, 1.34, 1.00, 0.68, 0, 1), (0.62, 0.20, 0.85, 1.28, 1.00, 0.66, 0, 0),
                                        (0.90, 0.24, 0.88, 0.96, 0.98, 0.80, 0, 0), (1.00, 0.34, 0.85, 0.90, 0.90, 0.76, 0, 0)]},
}
TYRE_W = 0.25


def car_geometry(glb, name):
    """What park() needs, in metres from the template origin (nose towards glTF -Z): overall length each way, body half
    width, axle distances, wheel centre offset and the front tyre's leading edge. Read from the source GLB's JSON (the
    same node transforms car_template bakes), or from SILHOUETTES when the GLB is missing."""
    path = ASSETS / glb
    if not path.exists():
        s = SILHOUETTES[name]
        return {"front": s["L"] / 2, "rear": s["L"] / 2, "half_w": s["W"] / 2, "axle_f": s["axles"][0],
                "axle_r": s["axles"][1], "track": s["W"] / 2 + 0.015 - TYRE_W / 2, "tyre_front": s["axles"][0] + s["tyre"] / 2,
                "height": s["H"]}
    b = path.read_bytes()
    jl = struct.unpack("<I", b[12:16])[0]
    j = json.loads(b[20:20 + jl])
    box = {}

    def walk(k, t, sc):
        nd = j["nodes"][k]
        assert "matrix" not in nd and nd.get("rotation", [0, 0, 0, 1]) == [0, 0, 0, 1], f"{glb}: rotated node {nd.get('name')}"
        t = [a + c * d for a, c, d in zip(t, sc, nd.get("translation", [0, 0, 0]))]
        sc = [a * c for a, c in zip(sc, nd.get("scale", [1, 1, 1]))]
        if "mesh" in nd:
            lo, hi = [1e9] * 3, [-1e9] * 3
            for p in j["meshes"][nd["mesh"]]["primitives"]:
                a = j["accessors"][p["attributes"]["POSITION"]]
                for q in range(3):
                    v0, v1 = t[q] + a["min"][q] * sc[q], t[q] + a["max"][q] * sc[q]
                    lo[q], hi[q] = min(lo[q], v0, v1), max(hi[q], v0, v1)
            box[nd.get("name", "")] = (lo, hi)
        for ch in nd.get("children", []):
            walk(ch, t, sc)
    for k in j["scenes"][j.get("scene", 0)]["nodes"]:
        walk(k, [0.0] * 3, [1.0] * 3)
    parts = [v for k, v in box.items() if not k.startswith(SKIP_CAR_OBJ_PREFIXES)]
    lo = [min(v[0][q] for v in parts) for q in range(3)]
    hi = [max(v[1][q] for v in parts) for q in range(3)]
    chassis = box.get("Chassis_Body", (lo, hi))
    half_w = max(-chassis[0][0], chassis[1][0])
    if "Wheel_FL" in box and "Wheel_RL" in box:
        fl, rl = box["Wheel_FL"], box["Wheel_RL"]
        axle_f, axle_r = -(fl[0][2] + fl[1][2]) / 2, (rl[0][2] + rl[1][2]) / 2
        track, tyre_front = abs(fl[0][0] + fl[1][0]) / 2, -fl[0][2]
    else:                                   # no named wheels: typical overhangs
        axle_f, axle_r, track = -lo[2] - 0.95, hi[2] - 1.0, half_w - 0.15
        tyre_front = axle_f + 0.36
    return {"front": -lo[2], "rear": hi[2], "half_w": half_w, "axle_f": axle_f, "axle_r": axle_r, "track": track,
            "tyre_front": tyre_front, "height": hi[1] - lo[1]}


def silhouette_template(name, mat):
    """Lofted low-poly MultiMesh template from SILHOUETTES (Blender axes: nose +Y, tyres on Z = 0), on the same
    UV/UV2/vertex-colour contract as car_template."""
    s = SILHOUETTES[name]
    L, hw, crown = s["L"], s["W"] / 2, s["crown"]
    rough_p, metal_p, flag_p = PAINT_FINISH.get(name, DEFAULT_FINISH)
    PAINT = ((1.0, 1.0, 1.0), rough_p, metal_p, flag_p)
    GLASS = ((0.025, 0.032, 0.042), 0.06, 0.25, 0.0)
    TRIM = ((0.045, 0.047, 0.052), 0.60, 0.05, 0.0)
    TYRE = ((0.042, 0.044, 0.048), 0.82, 0.0, 0.0)
    HUB = (tuple(s["hub"]), 0.30, 0.80, 0.0)
    HEAD = ((0.88, 0.92, 0.96), 0.08, 0.05, 0.0)
    TAIL = ((0.58, 0.03, 0.03), 0.10, 0.05, 0.0)
    b = PropBatch()

    def tri(p0, p1, p2, look, mtl):
        p0, p1, p2 = (np.asarray(q, float) for q in (p0, p1, p2))
        n = np.cross(p1 - p0, p2 - p0)
        ln = np.linalg.norm(n)
        if ln < 1e-9:
            return
        n /= ln
        if n @ np.asarray(look, float) < 0:
            p1, p2, n = p2, p1, -n
        b.add([[p0, p1, p2]], [[n, n, n]], *mtl)

    def quad(p0, p1, p2, p3, look, mtl):
        tri(p0, p1, p2, look, mtl)
        tri(p0, p2, p3, look, mtl)

    rings, mids, flags = [], [], []
    for t, zb, zl, zt, wb, wt, roof_glass, side_glass in s["stations"]:
        y = L / 2 - t * L
        cz = crown * min(1.0, max(0.0, zt - zl) / 0.3)
        ring = [(-0.90 * wb * hw, zb), (-wb * hw, zb + 0.16), (-wb * hw, zl), (-wt * hw, zt), (0.0, zt + cz),
                (wt * hw, zt), (wb * hw, zl), (wb * hw, zb + 0.16), (0.90 * wb * hw, zb)]
        rings.append(np.array([[x, y, z] for x, z in ring]))
        mids.append(np.array([0.0, y, (zb + zl) / 2]))
        flags.append((roof_glass, side_glass))
    n_e = len(rings[0])
    for i in range(len(rings) - 1):
        r0, r1 = rings[i], rings[i + 1]
        roof_glass, side_glass = flags[i]
        axis = (mids[i] + mids[i + 1]) / 2
        for k in range(n_e):
            k1 = (k + 1) % n_e
            if k == n_e - 1:
                mtl = TRIM                                             # underside
            elif k in (2, 5):
                mtl = GLASS if side_glass else PAINT
            elif k in (3, 4):
                mtl = GLASS if roof_glass else PAINT
            else:
                mtl = PAINT
            face = (r0[k] + r0[k1] + r1[k1] + r1[k]) / 4
            quad(r0[k], r0[k1], r1[k1], r1[k], face - axis, mtl)
    for ring, look in ((rings[0], (0, 1, 0)), (rings[-1], (0, -1, 0))):
        c = ring.mean(0)
        for k in range(n_e):
            tri(c, ring[k], ring[(k + 1) % n_e], look, PAINT)

    def lamps(spec, station, y, look, mtl):
        kind, zc, h = spec
        _, _, _, _, wb, wt, _, _ = station
        span = 0.78 * min(wb, wt) * hw
        runs = [(-span, span)] if kind == "bar" else [(-span, -0.30 * span), (0.30 * span, span)]
        for x0, x1 in runs:
            quad((x0, y, zc - h / 2), (x1, y, zc - h / 2), (x1, y, zc + h / 2), (x0, y, zc + h / 2), look, mtl)
    lamps(s["front_lamp"], s["stations"][0], L / 2 + 0.004, (0, 1, 0), HEAD)
    lamps(s["rear_lamp"], s["stations"][-1], -L / 2 - 0.004, (0, -1, 0), TAIL)

    r, seg = s["tyre"] / 2, 12
    xc = hw + 0.015 - TYRE_W / 2
    ang = [-math.pi / 2 + 2 * math.pi * i / seg for i in range(seg + 1)]
    for yw in (s["axles"][0], -s["axles"][1]):
        for sgn in (-1.0, 1.0):
            xi, xo = sgn * (xc - TYRE_W / 2), sgn * (xc + TYRE_W / 2)
            for a0, a1 in zip(ang, ang[1:]):
                p = [(yw + rr * math.cos(a), r + rr * math.sin(a)) for rr in (r, 0.62 * r) for a in (a0, a1)]
                am = (a0 + a1) / 2
                quad((xi, *p[0]), (xo, *p[0]), (xo, *p[1]), (xi, *p[1]), (0, math.cos(am), math.sin(am)), TYRE)
                quad((xo, *p[0]), (xo, *p[1]), (xo, *p[3]), (xo, *p[2]), (sgn, 0, 0), TYRE)          # sidewall
                tri((xo, yw, r), (xo, *p[2]), (xo, *p[3]), (sgn, 0, 0), HUB)                      # aero cover
    min_z = min(float(p[:, :, 2].min()) for p in b.pos)
    assert abs(min_z) < 1e-6, f"{name}: tyres at z={min_z}"
    return b.to_object(name, mat), b.count()


def pole_template(mat):
    """7.6 m square steel pole on a concrete base, two LED shoebox heads on arms along X."""
    b = PropBatch()

    def tube(z0, z1, r0, r1, rgb, rough, metal, n=8):
        for i in range(n):
            a, c = 2 * math.pi * i / n, 2 * math.pi * (i + 1) / n
            d0, d1 = np.array([math.cos(a), math.sin(a), 0]), np.array([math.cos(c), math.sin(c), 0])
            q = [d0 * r0 + [0, 0, z0], d1 * r0 + [0, 0, z0], d1 * r1 + [0, 0, z1], d0 * r1 + [0, 0, z1]]
            b.add([[q[0], q[1], q[2]], [q[0], q[2], q[3]]], [[d0, d1, d1], [d0, d1, d0]], rgb, rough, metal)
            b.add([[d0 * r1 + [0, 0, z1], d1 * r1 + [0, 0, z1], [0, 0, z1]]], [[[0, 0, 1]] * 3], rgb, rough, metal)

    def block(lo, hi, rgb, rough, metal, glow_under=False):
        x, y, z = zip(lo, hi)
        for ax in range(3):
            for s in (0, 1):
                n = np.zeros(3)
                n[ax] = 2 * s - 1
                o = [k for k in range(3) if k != ax]
                q = []
                for i, j in ((0, 0), (1, 0), (1, 1), (0, 1)):
                    p = np.zeros(3)
                    p[ax], p[o[0]], p[o[1]] = (x, y, z)[ax][s], (x, y, z)[o[0]][i], (x, y, z)[o[1]][j]
                    q.append(p)
                if np.cross(q[1] - q[0], q[2] - q[0]) @ n < 0:
                    q.reverse()
                led = glow_under and ax == 2 and s == 0
                b.add([[q[0], q[1], q[2]], [q[0], q[2], q[3]]], np.broadcast_to(n, (2, 3, 3)), (0.95, 0.95, 0.92) if led else rgb,
                      rough, 0.0 if led else metal, 0.0, 1.0 if led else 0.0)
    bronze = (0.055, 0.050, 0.046)
    tube(-0.3, 0.62, 0.28, 0.27, (0.50, 0.49, 0.46), 0.85, 0.0, 12)
    tube(0.62, 0.66, 0.17, 0.17, bronze, 0.45, 0.6)
    tube(0.66, 7.60, 0.085, 0.060, bronze, 0.45, 0.6)
    for s in (-1, 1):
        lo, hi = sorted((s * 0.05, s * 0.75))
        block((lo, -0.03, 7.42), (hi, 0.03, 7.50), bronze, 0.45, 0.6)
        lo, hi = sorted((s * 0.70, s * 1.32))
        block((lo, -0.17, 7.40), (hi, 0.17, 7.52), bronze, 0.45, 0.6, True)
    return b.to_object("LotLightPole", mat), b.count()


# ================================================================ main

def main():
    shutil.rmtree(TMP, ignore_errors=True)
    TMP.mkdir(parents=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    make_atlas()
    data = json.loads((DATA / "osm_parking_and_pois.json").read_text())
    W = World()
    W.poi_xy = [(p["x"], p["z"]) for p in data["pois"]]
    recs = data["parking_lots"]
    bounds = (W.terrain.v[:, 0].min(), W.terrain.v[:, 0].max(), W.terrain.v[:, 1].min(), W.terrain.v[:, 1].max())
    W.rings = [np.array(clean_ring_xy([(x, -z) for x, z in r["polygon"]], 0.15)) for r in recs]
    chunks, hero = defaultdict(Batch), Batch()
    lots, skipped, n_slab = [], defaultdict(list), 0
    for i, rec in enumerate(recs):
        x, y = rec["x"], -rec["z"]
        if not all(bounds[0] + 12 < px < bounds[1] - 12 and bounds[2] + 12 < -pz < bounds[3] - 12 for px, pz in rec["polygon"]):
            skipped["past the terrain edge"].append(rec["id"])
            continue
        rng = random.Random(rec["id"])
        col = min(3, int((x - bounds[0]) / (bounds[1] - bounds[0]) * 4))
        row = min(3, int((y - bounds[2]) / (bounds[3] - bounds[2]) * 4))
        b = hero if rec["is_fred_meyer_hero"] else chunks[(row, col)]
        try:
            lot = Lot(rec, W, rng)
            lot.ring = W.rings[i]
            lot.layout()
            lot.build_slab(b)
            n_slab += lot.slab_tris
        except ValueError as exc:
            skipped[str(exc)].append(rec["id"])
            continue
        lot.build_edges(b)
        lot.build_furniture(b)
        lot.walk = lot.walk_mesh()
        W.claimed.append(lot.ring)
        lots.append(lot)
        if i % 50 == 0:
            print(f"  lot {i}/{len(recs)}", flush=True)

    # Parked cars: every lot gets a share, big lots less than proportionally. Each car's model is picked here, so it
    # is seated on its own wheelbase and track and kept clear of hero walls at its own length.
    fleet = [(glb, nm, share) for glb, nm, share in CAR_MODELS if (ASSETS / glb).exists() or nm in SILHOUETTES]
    for glb, nm, _ in CAR_MODELS:
        if (ASSETS / glb).exists():
            continue
        print(f"  ! {glb} missing: " + ("lofted silhouette for " + nm if nm in SILHOUETTES else f"no {nm} in the fleet"))
    W.car_geom = {nm: car_geometry(glb, nm) for glb, nm, _ in fleet}
    names, shares = [nm for _, nm, _ in fleet], [share for _, _, share in fleet]
    fallback = FALLBACK_CAR if FALLBACK_CAR in W.car_geom else names[0]
    rng = random.Random(1509)
    open_st = {id(l): [i for i, k in enumerate(l.kinds) if k == "std"] for l in lots}
    want = {id(l): len(open_st[id(l)]) ** 0.75 for l in lots if not l.rec["is_fred_meyer_hero"]}
    scale = CARS / sum(want.values())
    carry = 0.0
    for l in sorted(lots, key=lambda l: l.rec["id"]):
        q = want.get(id(l), 4 / scale) * scale + carry
        n = min(int(q), len(open_st[id(l)]) * 7 // 10)
        carry = min(q - n, 3.0) if id(l) in want else carry
        # Busiest near the door, with gaps
        pick = sorted(open_st[id(l)], key=lambda i: l.reach[i] * rng.uniform(0.5, 1.8))
        for i in pick:
            if len(l.cars) >= n:
                break
            model = rng.choices(names, shares)[0]
            if not l.park(i, rng, model) and model != fallback:
                l.park(i, rng, fallback)
        carry += n - len(l.cars)

    mat = atlas_material()
    tris = {}
    for (r, c), b in sorted(chunks.items()):
        allp = np.vstack(b.pos).reshape(-1, 3)
        o = np.round((allp.min(0) + allp.max(0)) / 2)
        nm = f"ParkingLots_Chunk_{r}_{c}"
        b.to_object(nm, mat, tuple(o))
        tris[nm] = b.count()
    if hero.pos:
        o = np.round(np.vstack(hero.pos).reshape(-1, 3).mean(0))
        hero.to_object("ParkingLots_FredMeyerHero", mat, tuple(o))
        tris["ParkingLots_FredMeyerHero"] = hero.count()
    pm = prop_material()
    for glb, nm, _ in fleet:
        if (ASSETS / glb).exists():
            tris[nm] = car_template(glb, nm, pm, PAINT_FINISH.get(nm, DEFAULT_FINISH))[1]
        else:
            tris[nm] = silhouette_template(nm, pm)[1]
    tris["LotLightPole"] = pole_template(pm)[1]

    info = {"lots": [], "cars": [], "poles": [], "walk": [], "car_models": names}
    for l in lots:
        h = int(l.rec["is_fred_meyer_hero"])
        k = l.kinds
        info["lots"].append({"id": l.rec["id"], "name": l.rec["name"], "x": l.rec["x"], "z": l.rec["z"], "area": l.area,
                             "stalls": sum(q in ("std", "ada") for q in k), "ada": k.count("ada"), "cars": len(l.cars), "hero": h})
        info["cars"] += [c[:6] + [h, c[6]] for c in l.cars]        # x, y, z, yaw, normal x, z, hero, model node
        for q in l.poles:
            w = l.wor(np.array(q))
            arm = np.array([0.0, 1.0]) @ l.R          # heads reach over the stalls on both sides
            info["poles"].append([round(w[0], 2), round(l.top(np.array(q)), 3), round(-w[1], 2), round(math.atan2(arm[1], arm[0]), 3), h])
        v, f = l.walk
        lo, hi = v.min(0), v.max(0)
        info["walk"].append({"lo": [round(float(q), 2) for q in lo], "hi": [round(float(q), 2) for q in hi],
                             "v": base64.b64encode(v.tobytes()).decode(), "i": base64.b64encode(f.tobytes()).decode()})
    e = bpy.data.objects.new("ParkingLots_Data", None)
    e["parking_json"] = json.dumps(info, separators=(",", ":"), ensure_ascii=False)
    bpy.context.scene.collection.objects.link(e)

    bpy.ops.export_scene.gltf(filepath=str(OUT), export_format="GLB", export_yup=True, export_extras=True, export_animations=False,
                              export_normals=True, export_texcoords=True, export_vertex_color="ACTIVE", export_image_format="AUTO",
                              export_apply=False, export_cameras=False, export_lights=False)
    print(f"slab triangles {n_slab:,}, walk data {sum(len(w['v']) + len(w['i']) for w in info['walk']) / 1e6:.2f} MB")
    report(lots, W, tris, skipped, info)
    shutil.rmtree(TMP)


def report(lots, W, tris, skipped, info):
    """Checks the finished lots against the meshes the game draws, at random points rather than at the built vertices."""
    rng = np.random.default_rng(5)
    dt, dr, dc, low_car = [], [], [], []
    for l in lots:
        k = min(200, 20 + int(l.area / 8))
        a = np.abs(ar_of(l.V[l.F]))
        f = rng.choice(len(l.F), k, p=a / a.sum())
        w = rng.dirichlet((1, 1, 1), k)
        p = (w[:, :, None] * np.column_stack([l.X, l.z])[l.F[f]]).sum(1)
        t = W.terrain.many(p[:, :2])
        dt.append((p[:, 2] - t)[t > -1e8])
        r = W.roads.many(p[:, :2])
        dr.append((p[:, 2] - r)[r > -1e8])
        h, ok = W.collider(p[:, :2])
        dc.append((p[:, 2] - h)[ok])
    dt, dr, dc = map(np.concatenate, (dt, dr, dc))
    kinds = [k for l in lots for k in l.kinds]
    print("\n=== V15 parking lots ===")
    print(f"lots built {len(lots)}; skipped", {k: len(v) for k, v in skipped.items()})
    print("stalls", {k: kinds.count(k) for k in sorted(set(kinds))}, f"| lots without stalls {sum(not l.stalls for l in lots)}")
    print(f"wheel stops {sum(len(l.stops) for l in lots)}, arrows {sum(len(l.arrows) for l in lots)}, aprons {sum(len(l.aprons) for l in lots)}, "
          f"poles {len(info['poles'])}, cars {len(info['cars'])}")
    print(f"slab - drawn terrain: min {dt.min():.3f}, median {np.median(dt):.3f}, max {dt.max():.3f} m; below {(dt < 0).sum()}/{len(dt)}")
    print(f"slab - road ribbons : min {dr.min():.3f}, median {np.median(dr):.3f} m; under 5 mm {(dr < 0.005).sum()}/{len(dr)}")
    print(f"slab - walk collider: p2 {np.percentile(dc, 2):.3f}, median {np.median(dc):.3f}, p98 {np.percentile(dc, 98):.3f} m")
    mix = defaultdict(int)
    for c in info["cars"]:
        mix[c[7]] += 1
    print("fleet", dict(sorted(mix.items(), key=lambda kv: -kv[1])), "| not parked:", dict(W.park_fail))
    if W.seat:
        fold, rise, shift = np.array(W.seat).T
        print(f"seating: tyre off plane max {fold.max() * 1000:.1f} mm, slab under a bumper max {rise.max():+.3f} m "
              f"(limit {BUMPER_CLEAR}), {int((shift > 0).sum())} long cars backed off the head by up to {shift.max():.2f} m")
        assert fold.max() <= 0.012 and rise.max() <= BUMPER_CLEAR
    # No stall, stop, pole or car may come near a V16 hero wall
    stall_c = np.vstack([l.wor(np.array([[s["u"] + du, s["v"] + dv] for s in l.stalls for du in (0, STALL_W) for dv in (0, STALL_L)]))
                         for l in lots if l.stalls] or [np.zeros((0, 2))])
    pole_p = np.array([[p[0], -p[2]] for p in info["poles"]]).reshape(-1, 2)
    car_p = np.array([[c[0], -c[2]] for c in info["cars"]]).reshape(-1, 2)
    stop_p = np.vstack([l.wor(np.array(l.stops)) for l in lots if l.stops] or [np.zeros((0, 2))])
    bad = {k: int(W.in_hero(p, pad).sum()) for k, p, pad in (("stall corners", stall_c, HERO_PAD - 0.01),
                                                           ("poles", pole_p, HERO_PAD + POLE_REACH - 0.01),
                                                           ("cars", car_p, HERO_PAD), ("wheel stops", stop_p, HERO_PAD))}
    print(f"V16 heroes: {len(set(W.hero_ids))} specs, {len(W.hero)} footprints, removed {dict(W.hero_drops)}; inside +pad {bad}")
    assert not any(bad.values()), bad
    for k, v in tris.items():
        print(f"   {k:<28}{v:>8,} tris")
    lot_keys = [k for k in tris if k.startswith("ParkingLots_Chunk")]
    print(f"chunks {len(lot_keys)}, {sum(tris[k] for k in lot_keys):,} tris, 1 material each")

    b = OUT.read_bytes()
    jl = struct.unpack("<I", b[12:16])[0]
    j = json.loads(b[20:20 + jl])
    for m in j["meshes"]:
        assert len(m["primitives"]) == 1, m["name"]
    for nd in j["nodes"]:
        if nd.get("name", "").startswith("ParkedCar_") and "mesh" in nd:
            pr = j["meshes"][nd["mesh"]]["primitives"][0]
            pos_acc = j["accessors"][pr["attributes"]["POSITION"]]
            min_y = float(pos_acc["min"][1])
            sz = [round(pos_acc["max"][k] - pos_acc["min"][k], 2) for k in range(3)]
            print(f"   {nd['name']:<28} min_y={min_y:.4f} size={sz}")
            assert abs(min_y) < 1e-3, f"{nd['name']} min_y={min_y}"
    for im in j["images"]:
        v = j["bufferViews"][im["bufferView"]]
        raw = b[20 + jl + 8 + v.get("byteOffset", 0):][:v["byteLength"]]
        f = TMP / "check.png"
        f.write_bytes(raw)
        t = bpy.data.images.load(str(f), check_existing=False)
        px = np.array(t.pixels[:]).reshape(-1, t.channels)[:, :3]
        peak = int(round(px.max() * 255))
        print(f"   PNG {im['name']:<20}{t.size[0]}x{t.size[1]} max RGB {peak} mean {px.mean() * 255:.0f}")
        assert peak >= 200, "black texture"
        bpy.data.images.remove(t)
    print(f"-> {OUT} ({len(b) / 1e6:.2f} MB)")


if __name__ == "__main__":
    main()
