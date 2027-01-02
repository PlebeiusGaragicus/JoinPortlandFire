#!/usr/bin/env python3
"""
MAP-AUDIT-3: full-map placement auditor for FMA 09 (4.3 x 4.5 km). Read-only; needs only numpy.

    python3 scripts/audit_fma9_full_map_qa.py [--out /tmp/fma9_full_map_qa_report.md] [--json all.json] [--fast]

--fast skips the drawn-mesh checks (terrain / road / building / hero GLBs) and runs on survey data alone.
Exit status is 0 unless --strict is given and a P0 or P1 finding exists.

Ground truth
  buildings  data/buildings.geojson, LocalProjection about Station 9, x east, z = -north
  roads      data/osm_fma9.json centrelines with the kerb half widths of build_v6_pbot_roads_and_streetscape.py
             (data/roads.geojson and data/streets.geojson are used as well if they ever appear)
  sidewalks  data/pbot_sidewalks.geojson
  ground     sim_runtime.json["dem"], bilinear exactly as WorldData._sample_dem(), plus the DRAWN surface, which is the
             topmost triangle of terrain_roads_v4.glb / roads_v7_seamless.glb / v15_parking_lots.glb
  heroes     HERO_SPECS shell_cut / shell_cuts parsed out of portland_v16_hero_landmarks.gd

Procedural layers are audited from their own source: GDScript constants are parsed, and the kerb cars of night_city_life.gd
are replayed with Godot's PCG32 generator, because no file stores where they end up.
"""

import argparse
import ctypes
import hashlib
import json
import math
import re
import struct
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from geo_utils import LocalProjection  # noqa: E402

DATA, GDATA = ROOT / "data", ROOT / "godot_sim" / "data"
ASSETS, GD = ROOT / "godot_sim" / "assets_v4", ROOT / "godot_sim" / "scripts"

ROAD_HALF = {"motorway": 7.35, "motorway_link": 5.5, "trunk": 7.35, "primary": 7.35, "primary_link": 5.50, "secondary": 6.15,
             "secondary_link": 4.80, "tertiary": 5.35, "tertiary_link": 4.40, "residential": 4.55, "unclassified": 4.55,
             "living_street": 4.00}
SERVICE_HALF = 2.60
Y_TOL = 0.65            # brief: stored y may differ from the DEM by this much
DUP_M = 0.70            # brief: two assets closer than this are stacked
HYDRANT_M = 3.5         # brief: a parked car's bodywork may not come closer to a hydrant
GRAZE = 0.05            # overlaps shallower than this are survey noise
HERO_PAD = 1.5          # PortlandParkingLots.HERO_PAD
POLE_REACH = 1.35
PROP_HERO_MARGIN = 1.2  # LivingPropsLoader.HERO_CLEAR_MARGIN_M
REACH = 8.0             # building distances are exact up to here
FM_RECT = (-163.9, -322.5, -48.2, -162.3)     # v15_fred_meyer_hero.glb bounds: store, roof deck and north lot
ST9_RECT = (-26.0, -14.5, 4.0, 9.0)           # station9_hero.glb walls
SEV = ("P0", "P1", "P2", "P3")
MARKERS = ("BOX_", "OBOX_", "FLOOR_", "RAMP_", "STAIR_", "STEP_", "SILL_", "CYL_")      # hero collision markers, never drawn


# ====================================================================== findings

class Report:
    def __init__(self):
        self.items, self.notes, self.stats = [], defaultdict(list), {}

    def add(self, sec, sev, kind, file, name, x, z, detail, size=0.0, fix=""):
        self.items.append({"section": sec, "sev": sev, "kind": kind, "file": file, "name": str(name), "x": round(float(x), 2),
                           "z": round(float(z), 2), "detail": detail, "size": round(float(size), 3), "fix": fix})

    def note(self, sec, text):
        self.notes[sec].append(text)


R = Report()


# ====================================================================== parsing helpers

def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


_GD_NAMES = {"__builtins__": {}, "PI": math.pi, "TAU": math.tau, "true": True, "false": False, "null": None, "INF": math.inf,
             "Rect2": lambda *a: tuple(a), "Vector2": lambda *a: tuple(a), "Vector3": lambda *a: tuple(a),
             "Color": lambda *a: tuple(a), "AABB": lambda *a: tuple(a)}


def _literal_end(src, i):
    """Index just past the bracketed GDScript literal that starts at src[i]. Skips strings and comments."""
    depth, n = 0, len(src)
    while i < n:
        c = src[i]
        if c == '"':
            i += 1
            while src[i] != '"':
                i += 2 if src[i] == "\\" else 1
        elif c == "#":
            i = src.index("\n", i)
        elif c in "[{(":
            depth += 1
        elif c in "]})":
            depth -= 1
            if depth == 0:
                return i + 1
        i += 1
    raise ValueError("unbalanced literal")


def gd_literal(src, anchor):
    """The literal after `anchor` (a regex ending just before the value), e.g. a const table, as Python data."""
    m = re.search(anchor, src)
    if not m:
        raise KeyError(anchor)
    i = m.end()
    while src[i] in " \t\r\n":
        i += 1
    if src[i] in "[{":
        text = src[i:_literal_end(src, i)]
    else:
        text = src[i:src.index("\n", i)].split("#")[0]
    return eval(text, dict(_GD_NAMES))  # noqa: S307  (our own repo's constants, no builtins)


def gd_const(src, name):
    return gd_literal(src, r"(?m)^const\s+" + name + r"\b[^=\n]*:?=")


# ====================================================================== geometry

class Dem:
    """WorldData._sample_dem()."""

    def __init__(self, d):
        self.x0, self.x1, self.y0, self.y1 = d["xmin"], d["xmax"], d["ymin"], d["ymax"]
        self.nx, self.ny = d["nx"], d["ny"]
        self.h = np.asarray(d["heights"], float).reshape(self.ny, self.nx)
        self.z0, self.z1 = -self.y1, -self.y0

    def __call__(self, x, z):
        x, z = np.asarray(x, float), np.asarray(z, float)
        fx = np.clip((x - self.x0) / (self.x1 - self.x0) * (self.nx - 1), 0, self.nx - 1.001)
        fy = np.clip((-z - self.y0) / (self.y1 - self.y0) * (self.ny - 1), 0, self.ny - 1.001)
        i, j = fx.astype(int), fy.astype(int)
        u, v = fx - i, fy - j
        h = self.h
        return (h[j, i] * (1 - u) + h[j, i + 1] * u) * (1 - v) + (h[j + 1, i] * (1 - u) + h[j + 1, i + 1] * u) * v

    def inside(self, x, z):
        return self.x0 <= x <= self.x1 and self.z0 <= z <= self.z1


class Polygons:
    """Signed distance to many polygons (negative inside, even-odd over all rings), hashed into 16 m cells."""
    CELL = 16.0

    def __init__(self, polys, reach=REACH):
        """polys: list of (rings [(n, 2) arrays, not closed], info)."""
        self.rings = [p[0] for p in polys]
        self.info = [p[1] for p in polys]
        self.reach = reach
        self.edges, self.bbox, self.area = [], np.zeros((len(polys), 4)), np.zeros(len(polys))
        grid = defaultdict(list)
        for k, rings in enumerate(self.rings):
            a = np.vstack(rings)
            b = np.vstack([np.roll(r, -1, axis=0) for r in rings])
            self.edges.append(np.hstack([a, b]))
            self.bbox[k] = (*a.min(0), *a.max(0))
            self.area[k] = abs(ring_area(rings[0])) - sum(abs(ring_area(r)) for r in rings[1:])
            lo = np.floor((a.min(0) - reach) / self.CELL).astype(int)
            hi = np.floor((a.max(0) + reach) / self.CELL).astype(int)
            for i in range(lo[0], hi[0] + 1):
                for j in range(lo[1], hi[1] + 1):
                    grid[i, j].append(k)
        self.grid, self._cache = grid, {}

    def _cell(self, key):
        c = self._cache.get(key)
        if c is None:
            ids = self.grid.get(key)
            if not ids:
                c = ()
            else:
                n = np.array([len(self.edges[k]) for k in ids])
                c = (np.array(ids), np.vstack([self.edges[k] for k in ids]), np.concatenate([[0], np.cumsum(n)[:-1]]))
            self._cache[key] = c
        return c

    def query(self, pts):
        """(signed distance capped at reach, polygon index or -1) per point."""
        pts = np.asarray(pts, float).reshape(-1, 2)
        dist, who = np.full(len(pts), self.reach), np.full(len(pts), -1)
        if not len(pts):
            return dist, who
        cells = np.floor(pts / self.CELL).astype(int)
        order = np.lexsort((cells[:, 1], cells[:, 0]))
        cuts = np.flatnonzero(np.any(np.diff(cells[order], axis=0) != 0, axis=1)) + 1
        for grp in np.split(order, cuts):
            c = self._cell(tuple(cells[grp[0]]))
            if not c:
                continue
            ids, e, starts = c
            for g in np.array_split(grp, max(1, len(grp) * len(e) // 4_000_000 + 1)):
                px, pz = pts[g, 0, None], pts[g, 1, None]
                ax, az, bx, bz = e.T
                dx, dz = bx - ax, bz - az
                t = np.clip(((px - ax) * dx + (pz - az) * dz) / np.maximum(dx * dx + dz * dz, 1e-12), 0, 1)
                d = np.minimum.reduceat(np.hypot(px - ax - t * dx, pz - az - t * dz), starts, axis=1)
                up = (az > pz) != (bz > pz)
                with np.errstate(divide="ignore", invalid="ignore"):
                    hit = up & (px < dx * (pz - az) / np.where(dz == 0, 1e-12, dz) + ax)
                odd = np.add.reduceat(hit.astype(np.int32), starts, axis=1) % 2 == 1
                sd = np.where(odd, -d, d)
                best = sd.argmin(axis=1)
                val = sd[np.arange(len(g)), best]
                near = val < self.reach
                dist[g[near]], who[g[near]] = val[near], ids[best[near]]
        return dist, who


def ring_area(r):
    return 0.5 * float(np.sum(r[:, 0] * np.roll(r[:, 1], -1) - np.roll(r[:, 0], -1) * r[:, 1]))


def clip_rect(ring, r):
    """Sutherland-Hodgman. The area of the result is right for concave rings as well."""
    pts = [tuple(p) for p in ring]
    for ax, lim, keep in ((0, r[0], 1), (0, r[2], -1), (1, r[1], 1), (1, r[3], -1)):
        out = []
        for p, q in zip(pts, pts[1:] + pts[:1]):
            ip, iq = (p[ax] - lim) * keep >= 0, (q[ax] - lim) * keep >= 0
            if ip:
                out.append(p)
            if ip != iq:
                t = (lim - p[ax]) / (q[ax] - p[ax])
                out.append((p[0] + t * (q[0] - p[0]), p[1] + t * (q[1] - p[1])))
        pts = out
        if len(pts) < 3:
            return 0.0
    return abs(ring_area(np.array(pts)))


class Lines:
    """Distance from a point to road centrelines, hashed into 24 m cells."""
    CELL = 24.0

    def __init__(self, ways, reach=22.0):
        """ways: (name, class, half width, points)"""
        self.ways, self.seg, self.grid = ways, [], defaultdict(list)
        for w, (_, _, _, pts) in enumerate(ways):
            for a, b in zip(pts[:-1], pts[1:]):
                n = max(1, int(math.hypot(b[0] - a[0], b[1] - a[1]) // 40) + 1)
                for i in range(n):
                    p = [a[k] + (b[k] - a[k]) * i / n for k in (0, 1)]
                    q = [a[k] + (b[k] - a[k]) * (i + 1) / n for k in (0, 1)]
                    s = len(self.seg)
                    self.seg.append((*p, *q, w))
                    for cx in range(math.floor((min(p[0], q[0]) - reach) / self.CELL), math.floor((max(p[0], q[0]) + reach) / self.CELL) + 1):
                        for cz in range(math.floor((min(p[1], q[1]) - reach) / self.CELL), math.floor((max(p[1], q[1]) + reach) / self.CELL) + 1):
                            self.grid[cx, cz].append(s)
        self.seg = np.array(self.seg, float).reshape(-1, 5)
        self.half = np.array([w[2] for w in ways], float)
        self.grid = {k: np.array(v) for k, v in self.grid.items()}

    def near(self, x, z):
        """{way: centreline distance} for every way within reach."""
        ids = self.grid.get((math.floor(x / self.CELL), math.floor(z / self.CELL)))
        if ids is None:
            return {}
        ax, az, bx, bz, w = self.seg[ids].T
        dx, dz = bx - ax, bz - az
        t = np.clip(((x - ax) * dx + (z - az) * dz) / np.maximum(dx * dx + dz * dz, 1e-9), 0, 1)
        d = np.hypot(x - ax - t * dx, z - az - t * dz)
        out = {}
        for k, v in zip(w.astype(int), d):
            if v < out.get(k, 1e9):
                out[k] = float(v)
        return out

    def edge(self, x, z):
        """(distance to the nearest kerb, negative on asphalt; way index or -1)"""
        best = min(((d - self.half[w], w) for w, d in self.near(x, z).items()), default=(99.0, -1))
        return best


def box_points(x, z, yaw, hx, hz, step=0.4):
    """Samples of a box in Godot's Basis(UP, yaw): local x -> (cos, -sin), local z -> (sin, cos)."""
    nx, nz = max(2, int(2 * hx / step) + 2), max(2, int(2 * hz / step) + 2)
    u, v = np.meshgrid(np.linspace(-hx, hx, nx), np.linspace(-hz, hz, nz))
    c, s = math.cos(yaw), math.sin(yaw)
    return np.column_stack([x + u.ravel() * c + v.ravel() * s, z - u.ravel() * s + v.ravel() * c])


def box_distance(x, z, yaw, hx, hz, px, pz):
    """Plan distance from a point to the box, 0 inside."""
    c, s = math.cos(yaw), math.sin(yaw)
    dx, dz = px - x, pz - z
    return math.hypot(max(abs(dx * c - dz * s) - hx, 0.0), max(abs(dx * s + dz * c) - hz, 0.0))


def rect_sd(x, z, r):
    """Signed distance to (x0, z0, x1, z1), negative inside."""
    dx, dz = max(r[0] - x, x - r[2]), max(r[1] - z, z - r[3])
    return max(dx, dz) if dx <= 0 and dz <= 0 else math.hypot(max(dx, 0), max(dz, 0))


class Points:
    """Fixed-radius neighbour search."""

    def __init__(self, rows, cell=4.0):
        self.rows, self.cell, self.grid = rows, cell, defaultdict(list)
        for i, r in enumerate(rows):
            self.grid[math.floor(r[0] / cell), math.floor(r[1] / cell)].append(i)

    def near(self, x, z, rad):
        c = self.cell
        for i in range(math.floor((x - rad) / c), math.floor((x + rad) / c) + 1):
            for j in range(math.floor((z - rad) / c), math.floor((z + rad) / c) + 1):
                for k in self.grid.get((i, j), ()):
                    d = math.hypot(self.rows[k][0] - x, self.rows[k][1] - z)
                    if d <= rad:
                        yield d, k


# ====================================================================== GLB

_COMP = {5121: "u1", 5123: "<u2", 5125: "<u4", 5126: "<f4"}


def open_glb(path):
    raw = Path(path).read_bytes()
    n = struct.unpack_from("<I", raw, 12)[0]
    return json.loads(raw[20:20 + n]), memoryview(raw)[28 + n:]


def accessor(g, blob, i):
    a = g["accessors"][i]
    bv = g["bufferViews"][a["bufferView"]]
    k = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}[a["type"]]
    dt = np.dtype(_COMP[a["componentType"]])
    off = bv.get("byteOffset", 0) + a.get("byteOffset", 0)
    stride = bv.get("byteStride", 0)
    if stride and stride != dt.itemsize * k:
        return np.ndarray((a["count"], k), dt, blob, off, (stride, dt.itemsize)).copy()
    return np.frombuffer(blob, dt, a["count"] * k, off).reshape(-1, k)


def node_matrices(g):
    out, nodes = {}, g["nodes"]

    def local(n):
        if "matrix" in n:
            return np.array(n["matrix"], float).reshape(4, 4).T
        x, y, z, w = n.get("rotation", (0, 0, 0, 1))
        m = np.eye(4)
        m[:3, :3] = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                              [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                              [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]]) * np.array(n.get("scale", (1, 1, 1)))
        m[:3, 3] = n.get("translation", (0, 0, 0))
        return m

    stack = [(i, np.eye(4)) for i in g["scenes"][g.get("scene", 0)]["nodes"]]
    while stack:
        i, parent = stack.pop()
        out[i] = parent @ local(nodes[i])
        stack += [(c, out[i]) for c in nodes[i].get("children", ())]
    return out


def glb_tris(path, want=lambda name: True):
    """[(node name, material name, (n, 3, 3) world triangles)]"""
    g, blob = open_glb(path)
    out = []
    for i, m in node_matrices(g).items():
        n = g["nodes"][i]
        if "mesh" not in n or not want(n.get("name", "")):
            continue
        for p in g["meshes"][n["mesh"]]["primitives"]:
            if p.get("mode", 4) != 4:
                continue
            v = accessor(g, blob, p["attributes"]["POSITION"]) @ m[:3, :3].T + m[:3, 3]
            idx = accessor(g, blob, p["indices"]).ravel() if "indices" in p else np.arange(len(v))
            mat = g["materials"][p["material"]].get("name", "") if "material" in p else ""
            out.append((n.get("name", ""), mat, v[idx[:len(idx) // 3 * 3]].reshape(-1, 3, 3)))
    return out


class Surface:
    """Topmost triangle under a point, hashed by 6 m cells."""
    CELL = 6.0

    def __init__(self, tris):
        t = np.asarray(tris, float)
        e1, e2 = t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]
        det = e1[:, 0] * e2[:, 2] - e1[:, 2] * e2[:, 0]
        ok = np.abs(det) > 1e-7                         # kerb faces and skirts have no plan area
        self.t, self.e1, self.e2, self.det = t[ok], e1[ok], e2[ok], det[ok]
        lo = np.floor(self.t[:, :, [0, 2]].min(1) / self.CELL).astype(np.int64)
        hi = np.floor(self.t[:, :, [0, 2]].max(1) / self.CELL).astype(np.int64)
        n = hi - lo + 1
        cnt = n[:, 0] * n[:, 1]
        tid = np.repeat(np.arange(len(cnt)), cnt)
        k = np.arange(len(tid)) - np.repeat(np.cumsum(cnt) - cnt, cnt)
        cx, cz = lo[tid, 0] + k % n[tid, 0], lo[tid, 1] + k // n[tid, 0]
        key = (cx + 50000) * 100000 + cz + 50000
        o = np.argsort(key, kind="stable")
        self.key, self.tid = key[o], tid[o]

    def __call__(self, x, z):
        key = (math.floor(x / self.CELL) + 50000) * 100000 + math.floor(z / self.CELL) + 50000
        a, b = np.searchsorted(self.key, (key, key + 1))
        if a == b:
            return math.nan
        k = self.tid[a:b]
        dx, dz = x - self.t[k, 0, 0], z - self.t[k, 0, 2]
        u = (dx * self.e2[k, 2] - dz * self.e2[k, 0]) / self.det[k]
        v = (self.e1[k, 0] * dz - self.e1[k, 2] * dx) / self.det[k]
        hit = (u >= -1e-4) & (v >= -1e-4) & (u + v <= 1.0001)
        if not hit.any():
            return math.nan
        k, u, v = k[hit], u[hit], v[hit]
        return float((self.t[k, 0, 1] + u * self.e1[k, 1] + v * self.e2[k, 1]).max())


# ====================================================================== the world

class World:
    def __init__(self, fast):
        self.fast = fast
        st9 = load(DATA / "station9_location.json")
        self.proj = LocalProjection(st9["lat"], st9["lon"])
        self.rt = load(GDATA / "sim_runtime.json")
        self.inst = load(GDATA / "sim_v4_instances.json")
        self.web = load(ROOT / "docs/play/data/sim_runtime_web.json")
        self.dem = Dem(self.rt["dem"])
        self._buildings()
        self._roads()
        self._water_and_parks()
        self._heroes()
        self._lots()
        self.hydrants = self._merge_hydrants()
        self.trees = [(t[0], t[2]) for k in ("conifers", "broadleaves") for t in self.inst[k]]
        self.terrain = self.road_mesh = self.lot_mesh = None
        if not fast:
            self._drawn()

    def xz(self, c):
        x, y = self.proj.ll_to_xy(c[0], c[1])
        return x, -y

    def _rings(self, geom):
        polys = [geom["coordinates"]] if geom["type"] == "Polygon" else geom["coordinates"]
        for poly in polys:
            rings = [np.array([self.xz(c) for c in (r[:-1] if r[0] == r[-1] else r)]) for r in poly]
            rings = [r for r in rings if len(r) >= 3]
            if rings:
                yield rings

    def _buildings(self):
        feats, polys = load(DATA / "buildings.geojson")["features"], []
        for f in feats:
            for rings in self._rings(f["geometry"]):
                polys.append((rings, f["properties"]))
        self.n_features = len(feats)
        self.bld = Polygons(polys)
        self.by_id = defaultdict(list)
        for k, p in enumerate(self.bld.info):
            self.by_id[p["BLDG_ID"]].append(k)
        self.obbs = [list(b[:5]) for b in self.inst["building_obbs"]] + [list(b[:5]) for b in self.inst["walkin_colliders"]]
        d, who = self.bld.query([(b[0], b[1]) for b in self.obbs])
        self.obb_poly = np.where(d < 0.5, who, -1)
        for i in np.flatnonzero(self.obb_poly < 0):             # the box centre of an L or U shaped building lies in its courtyard
            x, z, lu, lv, yaw = self.obbs[i]
            u, v, bb = np.array([math.cos(yaw), -math.sin(yaw)]), np.array([math.sin(yaw), math.cos(yaw)]), self.bld.bbox
            for k in np.flatnonzero((bb[:, 0] < x) & (bb[:, 2] > x) & (bb[:, 1] < z) & (bb[:, 3] > z)):
                q = self.bld.rings[k][0] - (x, z)
                ext = [(float((q @ a).min()), float((q @ a).max())) for a in (u, v)]
                if all(abs(lo + hi) < 3.0 and abs(hi - lo - size) < 3.0 for (lo, hi), size in zip(ext, (lu, lv))):
                    self.obb_poly[i] = k
                    break
        self.solid = set(self.obb_poly.tolist())
        self.walks = Polygons([(r, f["properties"]) for f in load(DATA / "pbot_sidewalks.geojson")["features"] for r in self._rings(f["geometry"])], 2.0)

    def label(self, k):
        p = self.bld.info[k]
        extra = "" if p.get("BLDG_STAT") == "EXISTING" and not p.get("RETIRED_DATE") else f", {p.get('BLDG_STAT')}{', retired' if p.get('RETIRED_DATE') else ''}"
        ghost = "" if k in self.solid else ", no in-game collider"
        return f"{p['BLDG_ID']} ({(p.get('BLDG_ADDR') or 'no address').strip()}{extra}{ghost})"

    def _roads(self):
        els = load(DATA / "osm_fma9.json")["elements"]
        nodes = {e["id"]: self.xz((e["lon"], e["lat"])) for e in els if e["type"] == "node"}
        self.osm, self.osm_nodes = els, nodes
        roads, service = [], []
        for e in els:
            t = e.get("tags") or {}
            hw = t.get("highway")
            if e["type"] != "way" or not hw:
                continue
            pts = [nodes[n] for n in e["nodes"] if n in nodes]
            if len(pts) < 2 or t.get("tunnel") == "yes":
                continue
            if hw in ROAD_HALF:
                roads.append((t.get("name", hw), hw, ROAD_HALF[hw], pts))
            elif hw == "service":
                service.append((t.get("name") or t.get("service") or "service way", t.get("service", ""), SERVICE_HALF, pts))
        for extra in ("roads.geojson", "streets.geojson"):
            if (DATA / extra).is_file():
                for f in load(DATA / extra)["features"]:
                    g = f["geometry"]
                    for ln in ([g["coordinates"]] if g["type"] == "LineString" else g["coordinates"]):
                        roads.append((str(f["properties"].get("name", extra)), "residential", 4.55, [self.xz(c) for c in ln]))
        self.roads, self.service = Lines(roads), Lines(service)

    def _water_and_parks(self):
        water, parks = [], []
        for e in self.osm:
            t = e.get("tags") or {}
            if e["type"] != "way" or len(e.get("nodes", ())) < 4:
                continue
            pts = [self.osm_nodes[n] for n in e["nodes"] if n in self.osm_nodes]
            if len(pts) < 4:
                continue
            ring = [np.array(pts[:-1] if pts[0] == pts[-1] else pts)]
            if t.get("natural") == "water" or t.get("landuse") == "reservoir" or t.get("man_made") == "reservoir_covered":
                water.append((ring, {"name": t.get("name", "water")}))
            if t.get("leisure") in ("park", "garden", "pitch", "playground") or t.get("landuse") == "cemetery":
                parks.append((ring, {"name": t.get("name", t.get("leisure", "park"))}))
        lp, mt = load(GDATA / "laurelhurst_park_hero.json"), load(GDATA / "mt_tabor_park_hero.json")
        self.laurel, self.tabor = lp, mt
        water.append(([np.array(lp["pond_outline"], float)[:, :2], np.array(lp["pond_island"], float)[:, :2]], {"name": "Firwood Lake"}))
        for r in mt["reservoirs"]:
            if r.get("rendered"):
                water.append(([np.array(r["outline"], float)[:, :2]], {"name": r["name"]}))
        self.water, self.parks = Polygons(water, 4.0), Polygons(parks, 4.0)

    def _heroes(self):
        self.hero_src = (GD / "portland_v16_hero_landmarks.gd").read_text(encoding="utf-8")
        self.heroes, self.cuts, self._hero_surf = [], [], {}
        for s in gd_const(self.hero_src, "HERO_SPECS"):
            rects = s["shell_cuts"] if "shell_cuts" in s else [s["shell_cut"]]
            rects = [(x, z, x + w, z + d) for x, z, w, d in rects if w > 0 and d > 0]
            glb = ASSETS / s["glb"].rsplit("/", 1)[1]
            self.heroes.append({**s, "rects": rects, "path": glb, "on_disk": glb.is_file()})
            if glb.is_file():
                self.cuts += [(s["id"], r) for r in rects]

    def hero_at(self, x, z, pad=0.0):
        """(hero id, signed distance) of the nearest cut rect closer than pad, else None"""
        best = min(((rect_sd(x, z, r), h) for h, r in self.cuts), default=(99, ""))
        return (best[1], best[0]) if best[0] < pad else None

    def hero_surface(self, hid):
        if hid not in self._hero_surf:
            h = next(h for h in self.heroes if h["id"] == hid)
            t = [x[2] for x in glb_tris(h["path"], lambda n: not n.startswith(MARKERS))]
            self._hero_surf[hid] = Surface(np.concatenate(t)) if t else None
        return self._hero_surf[hid]

    def hero_height(self, hid, x, z):
        """Top of the hero model above the DEM at (x, z), NaN where it has nothing."""
        s = None if self.fast else self.hero_surface(hid)
        return s(x, z) - float(self.dem(x, z)) if s else math.nan

    def _lots(self):
        self.lot_file = "godot_sim/assets_v4/v15_parking_lots.glb (ParkingLots_Data extras)"
        brief = GDATA / "parking_lots_fma9.json"
        if brief.is_file():
            self.lot_info, self.lot_file = load(brief), "godot_sim/data/parking_lots_fma9.json"
        else:
            g, _ = open_glb(ASSETS / "v15_parking_lots.glb")
            self.lot_info = json.loads(next(n["extras"]["parking_json"] for n in g["nodes"] if "parking_json" in n.get("extras", {})))
        src = (GD / "portland_parking_lots.gd").read_text(encoding="utf-8")
        self.lot_box = dict(zip(gd_const(src, "CAR_NODES"), gd_const(src, "CAR_BOX")))
        pk = load(DATA / "osm_parking_and_pois.json")["parking_lots"]
        self.lot_polys = Polygons([([np.array(p["polygon"][:-1] if p["polygon"][0] == p["polygon"][-1] else p["polygon"], float)], p) for p in pk], 6.0)

    def _merge_hydrants(self):
        """Everything the game treats as a hydrant: hydrants_3d (drawn) and sim_runtime (hookups)."""
        rows = [(h[0], h[2], "sim_v4_instances.json hydrants_3d") for h in self.inst["hydrants_3d"]]
        grid = Points(rows)
        for h in self.rt["hydrants"]:
            if not any(True for _ in grid.near(h[0], h[1], 1.0)):
                rows.append((h[0], h[1], "sim_runtime.json hydrants"))
        return Points(rows, 8.0)

    def _drawn(self):
        t = glb_tris(ASSETS / "terrain_roads_v4.glb", lambda n: n.startswith("Terrain"))
        self.terrain = Surface(np.concatenate([x[2] for x in t if "Plinth" not in x[1]]))
        core = np.concatenate([x[2] for x in t if "Core" in x[0]])
        self.core = float(core[:, :, 0].max())
        extra = [x[2] for x in glb_tris(ASSETS / "landmarks_v4.glb")]           # Reservoir 6 wall and other built ground
        for r in self.tabor["reservoirs"]:
            if r.get("lining"):
                extra.append(np.array(r["lining"]["verts"], float)[np.array(r["lining"]["tris"]).reshape(-1, 3)])
        self.built_mesh = Surface(np.concatenate(extra))
        r = glb_tris(ASSETS / "roads_v7_seamless.glb")
        self.road_mesh = Surface(np.concatenate([x[2] for x in r if "Asphalt" in x[1]]))
        self.path_mesh = Surface(np.concatenate([x[2] for x in r if "Asphalt" not in x[1]]))
        self.lot_mesh = Surface(np.concatenate([x[2] for x in glb_tris(ASSETS / "v15_parking_lots.glb", lambda n: n.startswith("ParkingLots_Chunk"))]))

    def drawn(self, x, z):
        """Height of what the player sees underfoot, NaN without meshes."""
        if self.fast:
            return math.nan
        ys = [s(x, z) for s in (self.terrain, self.road_mesh, self.path_mesh, self.lot_mesh)]
        ys = [y for y in ys if not math.isnan(y)]
        return max(ys) if ys else math.nan

    def gap(self, x, y, z):
        """y minus the drawn surface it most plausibly stands on (ground, or a wall / lining top near y)."""
        y0 = self.drawn(x, z)
        if self.fast:
            return math.nan
        b = self.built_mesh(x, z)
        return min((y - q for q in (y0, b) if not math.isnan(q)), key=abs, default=math.nan)

    def drawn_asphalt(self, x, z):
        return "" if self.fast else ("drawn asphalt" if not math.isnan(self.road_mesh(x, z)) else "no asphalt drawn here")


# ====================================================================== the generic footprint test

def check_box(w, sec, file, name, x, z, yaw=0.0, hx=0.15, hz=0.15, kinds=("building", "hero", "road", "water", "hydrant"), what="item", road_ok=0.0, sev0="P0"):
    """Tests a plan box against the survey. Returns the set of problem kinds found."""
    pts, hit = box_points(x, z, yaw, hx, hz), set()
    if "building" in kinds:
        d, who = w.bld.query(pts)
        i = int(d.argmin())
        if d[i] < -GRAZE:
            cd = float(w.bld.query([(x, z)])[0][0])
            share = float((d < -GRAZE).mean())
            sev = sev0 if cd < 0 or -d[i] > 0.8 else ("P1" if -d[i] > 0.3 else "P2")
            R.add(sec, sev, f"{what} in building", file, name, x, z,
                  f"{-d[i]:.2f} m inside {w.label(who[i])}, {share * 100:.0f}% of its footprint", -d[i])
            hit.add("building")
    if "hero" in kinds and "building" not in hit:
        best = min(((rect_sd(px, pz, r), h) for px, pz in pts for h, r in near_cuts(w, x, z)), default=(9, ""))
        if best[0] < -GRAZE:
            centre_in = any(rect_sd(x, z, r) < 0 for _, r in near_cuts(w, x, z))
            top = w.hero_height(best[1], x, z)
            txt = f"{-best[0]:.2f} m inside shell_cut of {best[1]}, clear of the surveyed wall" + ("" if math.isnan(top) else f"; hero geometry reaches {top:.1f} m above grade here")
            sev = "P2" if top > 0.5 or math.isnan(top) and w.fast else "P3"
            if centre_in and "landmarks_v11" in file:
                sev, txt = "P1", txt + ". PortlandLandmarksV11 is a panel owner, so the cut deletes it: it is missing in game"
            R.add(sec, sev, f"{what} in hero rect", file, name, x, z, txt, -best[0])
            hit.add("hero")
        for nm, r in (("Station 9", ST9_RECT),):
            s = min(rect_sd(px, pz, r) for px, pz in pts)
            if s < -GRAZE:
                R.add(sec, sev0, f"{what} in hero rect", file, name, x, z, f"{-s:.2f} m inside {nm}", -s)
                hit.add("hero")
    if "road" in kinds:
        e = min((w.roads.edge(px, pz) for px, pz in pts), default=(9, -1))
        if e[0] < -GRAZE - road_ok:
            ce = w.roads.edge(x, z)[0]
            walk = float(w.walks.query([(x, z)])[0][0]) < 0
            seen = w.drawn_asphalt(x, z)
            sev = "P3" if walk or -e[0] < 0.35 else ("P1" if ce < -0.8 else "P2")
            R.add(sec, sev, f"{what} on road", file, name, x, z,
                  f"{-e[0]:.2f} m past the kerb of {w.roads.ways[e[1]][0]} ({w.roads.ways[e[1]][1]}), centre {ce:+.2f} m from kerb"
                  + (", PBOT surveys this spot as sidewalk" if walk else "") + (f", {seen}" if seen else ""), -e[0])
            hit.add("road")
    if "water" in kinds:
        d, who = w.water.query(pts)
        i = int(d.argmin())
        if d[i] < -GRAZE:
            R.add(sec, "P1" if d[i] < -0.5 else "P2", f"{what} in water", file, name, x, z, f"{-d[i]:.2f} m inside {w.water.info[who[i]]['name']}", -d[i])
            hit.add("water")
    if "hydrant" in kinds:
        for d, k in w.hydrants.near(x, z, math.hypot(hx, hz) + 1.0):
            b = box_distance(x, z, yaw, hx, hz, *w.hydrants.rows[k][:2])
            if b < 0.35:
                R.add(sec, "P1", f"{what} on hydrant", file, name, x, z, f"{b:.2f} m from hydrant at ({w.hydrants.rows[k][0]}, {w.hydrants.rows[k][1]})", 1 - b)
                hit.add("hydrant")
    return hit


def near_cuts(w, x, z, pad=12.0):
    return [(h, r) for h, r in w.cuts if rect_sd(x, z, r) < pad]


# ====================================================================== 1. parking

F32 = lambda v: ctypes.c_float(v).value  # noqa: E731


class Pcg:
    """Godot's RandomNumberGenerator (PCG32, default increment)."""
    M = (1 << 64) - 1

    def __init__(self, seed):
        self.inc = ((1442695040888963407 << 1) | 1) & self.M
        self.state = 0
        self.u32()
        self.state = (self.state + seed) & self.M
        self.u32()

    def u32(self):
        old = self.state
        self.state = (old * 6364136223846793005 + self.inc) & self.M
        x = (((old >> 18) ^ old) >> 27) & 0xFFFFFFFF
        r = old >> 59
        return ((x >> r) | (x << (-r & 31))) & 0xFFFFFFFF

    def randf(self):
        e = self.u32()
        if e == 0:
            return 0.0
        return math.ldexp(F32(self.u32() | 0x80000001), -32 - (32 - e.bit_length()))

    def below(self, n):
        t = (-n & 0xFFFFFFFF) % n
        while True:
            r = self.u32()
            if r >= t:
                return r % n

    def shuffle(self, a):
        for i in range(len(a) - 1, 0, -1):
            j = self.below(i + 1)
            a[i], a[j] = a[j], a[i]


def v_len(x, y):
    return F32(math.sqrt(F32(F32(x * x) + F32(y * y))))


class KerbCars:
    """Replays NightCityLifeController._build_parked_cars(). Same rules, same random stream, single-precision vectors."""
    KEEP = 16.0

    def __init__(self, w):
        src = (GD / "night_city_life.gd").read_text(encoding="utf-8")
        c = lambda n: gd_const(src, n)  # noqa: E731
        self.w = w
        res = lambda p: (ASSETS / p.rsplit("/", 1)[1]).is_file() if p else False  # noqa: E731
        self.models = {k: v for k, v in c("CAR_MODELS").items() if res(v[0]) or res(v[6])}
        self.half_road, self.offset, self.spacing = c("RES_HALF_ROAD"), c("CURB_OFFSET"), c("MIN_CAR_SPACING")
        self.rng = Pcg(int(re.search(r"_rng\.seed = (\d+)", src)[1]))
        self.chavez = F32(w.rt["chavez_x"])
        hyd = [(h[0], h[2]) for h in w.inst["hydrants_3d"]] + [(h[0], h[1]) for h in w.rt["hydrants"]]
        self.hyd = Points([(F32(a), F32(b)) for a, b in hyd], 8.0)
        self.obs, self.keep, self.mouth = defaultdict(list), defaultdict(list), defaultdict(list)
        self.cars, self.pos = [], []
        for k in ("conifers", "broadleaves", "streetlights", "signs_stop", "signs_speed20", "signs_pedbike", "signs_streetname", "trimet_poles", "bike_racks"):
            self.obstacles(w.inst.get(k, []))
        self.streets = {}
        for nm, lines in c("RESIDENTIAL_CENTERLINES").items():
            self.streets[nm] = [self.line(f) for f in lines]
        for ln in w.rt["traffic_lanes"]:
            if ln.get("hw") == "residential":
                nm = ln["name"].replace("Southeast ", "SE ").replace("Avenue", "Ave").replace("Street", "St")
                self.streets.setdefault(nm, [[(F32(a), F32(b)) for a, b in ln["pts"]]])
        self.arterials = c("CITY_ARTERIALS")
        self.keepouts(self.streets)
        for ln in w.rt["traffic_lanes"]:
            if ln.get("hw") != "residential":
                pts = [(F32(a), F32(b)) for a, b in ln["pts"]]
                for a, b in zip(pts, pts[1:]):
                    self.keepout(a, b, "", self.clearance(ln.get("hw")))
        for hw, text in self.arterials.items():
            for pts in self.decode(text):
                for a, b in zip(pts, pts[1:]):
                    self.keepout(a, b, "", self.clearance(hw))
        for m, p, d in re.findall(r'\["(\w+)",\s*Vector2\(([^)]*)\),\s*Vector2\(([^)]*)\)', src.split("func _place_driveway_cars", 1)[1].split("\nfunc ", 1)[0]):
            self.queue(m, tuple(map(float, p.split(","))), tuple(map(float, d.split(","))), "driveway", "")
        self.plan_quota = self.core(c("CURB_PLAN"))
        for k in ("power_poles", "signal_gantries"):
            self.obstacles(w.inst.get(k, []))
        m = [float(t) for t in c("SERVICE_MOUTHS").split()]
        for p in zip(m[::2], m[1::2]):
            self.mouth[self.cell(p)].append(p)
        self.city_streets = {nm: self.decode(t) for nm, t in c("CITY_CENTERLINES").items()}
        self.keepouts(self.city_streets)
        self.zone_quota = self.city(c("CITY_CAR_ZONES"), c("CITY_CAR_MIN_R"), c("CITY_CAR_MAX_R"), c("CITY_CAR_CELL"))

    line = staticmethod(lambda f: [(F32(a), F32(b)) for a, b in zip(f[::2], f[1::2])])
    clearance = staticmethod(lambda hw: 12.8 if hw == "primary" else 11.6 if hw == "secondary" else 10.8)

    def decode(self, text):
        out = [self.line([float(t) for t in part.split()]) for part in text.split(";")]
        return [ln for ln in out if len(ln) >= 2]

    def cell(self, p):
        return math.floor(p[0] / self.KEEP), math.floor(p[1] / self.KEEP)

    def obstacles(self, rows):
        for r in rows:
            p = (F32(r[0]), F32(r[2]))
            self.obs[self.cell(p)].append(p)

    def keepouts(self, table):
        for nm, lines in table.items():
            for ln in lines:
                for a, b in zip(ln, ln[1:]):
                    self.keepout(a, b, nm, self.half_road + 5.4)

    def keepout(self, a, b, street, clear):
        n = max(1, math.ceil(math.dist(a, b) / 12.0))
        cells = set()
        for i in range(n):
            p = [a[k] + (b[k] - a[k]) * i / n for k in (0, 1)]
            q = [a[k] + (b[k] - a[k]) * (i + 1) / n for k in (0, 1)]
            lo = self.cell([min(p[k], q[k]) - clear for k in (0, 1)])
            hi = self.cell([max(p[k], q[k]) + clear for k in (0, 1)])
            cells |= {(x, z) for x in range(lo[0], hi[0] + 1) for z in range(lo[1], hi[1] + 1)}
        for c in cells:
            self.keep[c].append((a, b, street, clear))

    @staticmethod
    def length(ln):
        return sum(v_len(F32(b[0] - a[0]), F32(b[1] - a[1])) for a, b in zip(ln, ln[1:]))

    @staticmethod
    def at(ln, s):
        left = max(s, 0.0)
        for a, b in zip(ln, ln[1:]):
            seg = v_len(F32(b[0] - a[0]), F32(b[1] - a[1]))
            if left <= seg and seg > 0.001:
                t = F32(left / seg)
                return F32(a[0] + F32(t * F32(b[0] - a[0]))), F32(a[1] + F32(t * F32(b[1] - a[1])))
            left -= seg
        return ln[-1]

    def pick(self, avoid):
        total = sum(v[4] for k, v in self.models.items() if k != avoid)
        r = self.rng.randf() * total
        for k, v in self.models.items():
            if k != avoid:
                r -= v[4]
                if r <= 0:
                    return k
        return next(iter(self.models))

    def slot(self, street, ln, s, side, model, spaced=True):
        """(position, heading) when the game would accept this kerb slot."""
        hw, hl = self.models[model][1], self.models[model][2]
        p, back, front = self.at(ln, s), self.at(ln, s - hl), self.at(ln, s + hl)
        dx, dz = F32(front[0] - back[0]), F32(front[1] - back[1])
        n = v_len(dx, dz)
        if n < hl * 1.9 or v_len(F32(p[0] - F32(F32(back[0] + front[0]) * 0.5)), F32(p[1] - F32(F32(back[1] + front[1]) * 0.5))) > 0.22:
            return None
        d = (F32(F32(dx / n) * side), F32(F32(dz / n) * side))
        off = F32(min(self.offset, self.half_road - hw - 0.12))
        pos = (F32(p[0] + F32(-d[1] * off)), F32(p[1] + F32(d[0] * off)))
        for k in (0.0, hl, -hl):
            qx, qz = pos[0] + d[0] * k, pos[1] + d[1] * k
            if abs(qx - self.chavez) <= 10.5 or (-70 < qx < 45 and -62 < qz < 62):
                return None
        if spaced and any(v_len(F32(o[0] - pos[0]), F32(o[1] - pos[1])) < self.spacing for o in self.pos):
            return None
        if any(d_ < 5.0 for d_, _ in self.hyd.near(pos[0], pos[1], 5.0)):
            return None
        cell = self.cell(pos)
        for a, b, nm, clear in self.keep.get(cell, ()):
            if nm == street:
                continue
            ex, ez = b[0] - a[0], b[1] - a[1]
            t = min(1.0, max(0.0, ((pos[0] - a[0]) * ex + (pos[1] - a[1]) * ez) / max(ex * ex + ez * ez, 1e-12)))
            if math.hypot(pos[0] - a[0] - ex * t, pos[1] - a[1] - ez * t) < clear:
                return None
        for cx in range(cell[0] - 1, cell[0] + 2):
            for cz in range(cell[1] - 1, cell[1] + 2):
                for o in self.obs.get((cx, cz), ()):
                    rx, rz = o[0] - pos[0], o[1] - pos[1]
                    if abs(rx * d[0] + rz * d[1]) < hl + 0.35 and abs(-rx * d[1] + rz * d[0]) < hw + 0.35:
                        return None
                for m in self.mouth.get((cx, cz), ()):
                    if math.hypot(m[0] - pos[0], m[1] - pos[1]) < hl + 4.2:
                        return None
        return pos, d

    def place(self, street, ln, s, side, model):
        got = self.slot(street, ln, s, side, model)
        if not got:
            return False
        a = math.radians(self.rng.randf() * 2.0 - 1.0)
        d = got[1]
        self.queue(model, got[0], (d[0] * math.cos(a) - d[1] * math.sin(a), d[0] * math.sin(a) + d[1] * math.cos(a)), "kerb", street)
        return True

    def queue(self, model, pos, d, kind, street):
        self.cars.append({"model": model, "x": pos[0], "z": pos[1], "yaw": math.atan2(d[0], d[1]), "kind": kind, "street": street})
        self.pos.append(pos)

    def core(self, plan):
        last, want = "", 0
        for street, quota, ax, az in plan:
            want += quota
            cands = []
            for ln in self.streets.get(street, ()):
                total, s = self.length(ln), 3.0
                while s < total - 3.0:
                    p = self.at(ln, s)
                    dist = v_len(F32(p[0] - ax), F32(p[1] - az))
                    if dist < 260.0:
                        for side in (-1.0, 1.0):
                            cands.append((dist + self.rng.randf() * 45.0, len(cands), ln, s, side))
                    s += 3.0
            placed = 0
            for _, _, ln, s, side in sorted(cands):
                if placed >= quota:
                    break
                model = self.pick(last)
                if self.place(street, ln, s, side, model):
                    placed, last = placed + 1, model
        return want

    def city(self, zones, rmin, rmax, size):
        cells = [{} for _ in zones]
        for table in (self.city_streets, self.streets):
            for street, lines in table.items():
                for ln in lines:
                    total, s = self.length(ln), 4.0 + self.rng.randf() * 4.0
                    while s < total - 4.0:
                        p = self.at(ln, s)
                        if rmin < v_len(*p) < rmax:
                            for zi, (_, (x, z, rw, rd), _) in enumerate(zones):
                                if x <= p[0] < x + rw and z <= p[1] < z + rd:
                                    side = 1.0 if self.rng.randf() < 0.5 else -1.0
                                    cells[zi].setdefault((math.floor(p[0] / size), math.floor(p[1] / size)), []).append((street, ln, s, side))
                                    break
                        s += 6.0
        last = ""
        for zi, zone in enumerate(zones):
            placed, blocks = 0, list(cells[zi].values())
            self.rng.shuffle(blocks)
            for b in blocks:
                self.rng.shuffle(b)
            while placed < zone[2] and blocks:
                for bi in range(len(blocks) - 1, -1, -1):
                    if placed >= zone[2]:
                        break
                    parked = False
                    while not parked and blocks[bi]:
                        c = blocks[bi].pop()
                        model = self.pick(last)
                        parked = self.place(*c, model)
                        if parked:
                            placed, last = placed + 1, model
                    if not blocks[bi]:
                        blocks.pop(bi)
        return sum(z[2] for z in zones)


def audit_car(w, sec, file, name, x, z, yaw, hx, hz, lot, skip_pos=None):
    """One parked car: walls, heroes, hydrants, lanes, trunks and posts."""
    check_box(w, sec, file, name, x, z, yaw, hx, hz, ("building", "hero", "water"), "parked car")
    for d, k in w.hydrants.near(x, z, math.hypot(hx, hz) + HYDRANT_M):
        b = box_distance(x, z, yaw, hx, hz, *w.hydrants.rows[k][:2])
        if b < HYDRANT_M:
            R.add(sec, "P0" if b < 0.3 else "P1" if b < 2.0 else "P2", "parked car blocks hydrant", file, name, x, z,
                  f"bodywork {b:.2f} m (centre {d:.2f} m) from the hydrant at ({w.hydrants.rows[k][0]}, {w.hydrants.rows[k][1]}), {w.hydrants.rows[k][2]}", HYDRANT_M - b)
    worst = None
    for px, pz in box_points(x, z, yaw, hx, hz, 0.8):
        for k, d in w.roads.near(px, pz).items():
            nm, hw, half, _ = w.roads.ways[k]
            lane = half if lot else max(1.5, half - 2.7)          # a kerb car may use the parking strip of its street
            if d < lane - 0.1 and (worst is None or lane - d > worst[0]):
                worst = (lane - d, nm, hw, d)
    if worst:
        R.add(sec, "P1" if worst[0] > 0.8 else "P2", "parked car in driving lane", file, name, x, z,
              f"{worst[0]:.2f} m into {worst[1]} ({worst[2]}), nearest bodywork {worst[3]:.2f} m from the centreline", worst[0])
    best = min(((d, k) for px, pz in box_points(x, z, yaw, hx, hz, 0.8) for k, d in w.service.near(px, pz).items()), default=(9, -1))
    if best[0] < 0.45 and lot:
        R.add(sec, "P2", "parked car across service way", file, name, x, z, f"stands on the centreline of a {w.service.ways[best[1]][0]} ({best[0]:.2f} m)", 1 - best[0])
    for d, k in w.solids.near(x, z, math.hypot(hx, hz) + 0.3):
        q = w.solids.rows[k]
        if box_distance(x, z, yaw, hx, hz, q[0], q[1]) < 0.1:
            R.add(sec, "P1", "post or trunk through parked car", file, name, x, z, f"{q[2]} at ({q[0]}, {q[1]}) stands in the bodywork", 1)


def audit_parking(w):
    sec, f = "1. Parking lots & parked cars", w.lot_file
    info = w.lot_info
    if not (GDATA / "parking_lots_fma9.json").is_file():
        R.note(sec, "`godot_sim/data/parking_lots_fma9.json` does not exist. The game and the web build read lots, cars and poles from the glTF extras of "
                    "`v15_parking_lots.glb`, so that is what was audited.")
    w.solids = Points([(t[0], t[2], k) for k in ("conifers", "broadleaves", "streetlights", "power_poles", "signs_stop", "signs_speed20", "signs_pedbike",
                                                  "signs_streetname", "trimet_poles", "signal_gantries") for t in w.inst[k]], 4.0)
    cars, dropped = [], 0
    for c in info["cars"]:
        if c[6]:
            continue
        bx = w.lot_box.get(c[7] if len(c) > 7 else "", (1.9, 1.7, 5.0))
        hx, hz = bx[0] / 2, bx[2] / 2
        if any(rect_sd(px, pz, r) < HERO_PAD for px, pz in box_points(c[0], c[2], c[3], hx + 0.08, hz) for _, r in near_cuts(w, c[0], c[2])):
            dropped += 1
            continue
        cars.append((c, hx, hz))
        nm = f"{c[7] if len(c) > 7 else 'car'}"
        audit_car(w, sec, f, nm, c[0], c[2], c[3], hx, hz, True)
        if float(w.lot_polys.query([(c[0], c[2])])[0][0]) > 0:
            R.add(sec, "P2", "parked car outside its lot", f, nm, c[0], c[2], "centre is outside every OSM parking polygon", 1)
    grid = Points([(c[0], c[2]) for c, _, _ in cars], 8.0)
    for i, (c, hx, hz) in enumerate(cars):
        for _, k in grid.near(c[0], c[2], 6.5):
            o, ox, oz = cars[k]
            if k > i and min(box_distance(c[0], c[2], c[3], hx, hz, *p) for p in box_points(o[0], o[2], o[3], ox, oz)) < 0.02:
                R.add(sec, "P1", "parked cars overlap", f, c[7], c[0], c[2], f"bodywork intersects the car at ({o[0]}, {o[2]})", 1)
    poles, pdrop = [], 0
    for p in info["poles"]:
        if p[4]:
            continue
        if w.hero_at(p[0], p[2], HERO_PAD + POLE_REACH):
            pdrop += 1
            continue
        poles.append(p)
        check_box(w, sec, f, "LotLightPole", p[0], p[2], 0, 0.14, 0.14, ("building", "hero", "road", "water", "hydrant"), "lot light pole")
        near = w.service.near(p[0], p[2])
        if near:
            k = min(near, key=near.get)
            if near[k] < 1.3:
                R.add(sec, "P1" if near[k] < 0.8 else "P2", "lot light pole in service lane", f, "LotLightPole", p[0], p[2],
                      f"{near[k]:.2f} m from the centreline of a {w.service.ways[k][0]}", 1.3 - near[k])
        for _, k in grid.near(p[0], p[2], 4.0):
            c, hx, hz = cars[k]
            if box_distance(c[0], c[2], c[3], hx, hz, p[0], p[2]) < 0.1:
                R.add(sec, "P1", "lot light pole through car", f, "LotLightPole", p[0], p[2], f"inside the car at ({c[0]}, {c[2]})", 1)
    w.lot_cars, w.lot_poles = cars, poles
    # Web copy
    wf = "docs/play/data/sim_runtime_web.json"
    for key, rows, n in (("parked_cars", [(c[0], c[2]) for c, _, _ in cars], dropped), ("lot_poles", [(p[0], p[2]) for p in poles], pdrop)):
        g = Points(rows, 4.0)
        lost = [r for r in w.web[key] if not any(True for _ in g.near(r[0], r[2], 0.3))]
        for r in lost:
            h = w.hero_at(r[0], r[2], HERO_PAD + POLE_REACH)
            R.add(sec, "P2" if h else "P3", f"web {key} not in desktop set", wf, key, r[0], r[2],
                  f"desktop drops it beside hero {h[0]} ({h[1]:+.2f} m), the web build still draws it" if h else "no desktop counterpart", 1)
        R.note(sec, f"Web `{key}`: {len(w.web[key])} rows, {len(lost)} without a desktop counterpart.")

    # Kerb cars
    kf = "godot_sim/scripts/night_city_life.gd"
    k = KerbCars(w)
    w.kerb = k
    n_kerb = sum(c["kind"] == "kerb" for c in k.cars)
    R.note(sec, f"Kerb cars replayed from `night_city_life.gd`: {n_kerb} kerb cars + {len(k.cars) - n_kerb} driveway cars for a quota of {k.plan_quota} + {k.zone_quota}. "
                f"Positions come from the game's own seed and rules; a float rounding difference could still move some of them, so the rules are also swept below.")
    for c in k.cars:
        m = k.models[c["model"]]
        audit_car(w, sec, kf, f"{c['model']} ({c['street'] or 'driveway'})", c["x"], c["z"], c["yaw"], m[5], m[2], c["kind"] != "kerb")
    # Seed-independent: every slot the rules accept
    bad = defaultdict(list)
    total = 0
    model = "ford_f150" if "ford_f150" in k.models else next(iter(k.models))
    m = k.models[model]
    slots = []
    for table in (k.city_streets, k.streets):
        for street, lines in table.items():
            for ln in lines:
                s, end = 3.0, k.length(ln) - 3.0
                while s < end:
                    for side in (-1.0, 1.0):
                        got = k.slot(street, ln, s, side, model, spaced=False)
                        if got:
                            slots.append((street, got[0], got[1]))
                    s += 3.0
    total = len(slots)
    samples = [box_points(p[0], p[1], math.atan2(d[0], d[1]), m[5], m[2], 0.9) for _, p, d in slots]
    dist, who = w.bld.query(np.vstack(samples))
    n0 = len(samples[0])
    for i, (street, p, d) in enumerate(slots):
        ds = dist[i * n0:(i + 1) * n0]
        if ds.min() < -GRAZE:
            bad["building"].append((street, p, float(-ds.min()), w.label(who[i * n0 + int(ds.argmin())])))
        yaw = math.atan2(d[0], d[1])
        for _, q in w.hydrants.near(p[0], p[1], m[2] + HYDRANT_M + 1):
            b = box_distance(p[0], p[1], yaw, m[5], m[2], *w.hydrants.rows[q][:2])
            if b < HYDRANT_M:
                bad["hydrant"].append((street, p, b, ""))
                break
    R.note(sec, f"Rule sweep with the longest pickup ({model}): {total} legal kerb slots; {len(bad['building'])} would touch a surveyed building and "
                f"{len(bad['hydrant'])} leave the bodywork closer than {HYDRANT_M} m to a hydrant (the 5.0 m test is measured from the car's centre, so a {2 * m[2]:.1f} m truck can stop "
                f"{5 - m[2]:.1f} m from one).")
    groups = defaultdict(list)
    for street, p, d, lab in bad["building"]:
        groups[street, lab].append((d, p))
    for (street, lab), v in sorted(groups.items(), key=lambda t: -max(t[1])[0]):
        d, p = max(v)
        R.add(sec, "P2" if d > 0.3 else "P3", "kerb rule allows a car in a building", kf, street, p[0], p[1], f"{len(v)} legal slots touch {lab}, worst {d:.2f} m deep", d)
    R.stats[sec] = f"{len(cars)} lot cars ({dropped} dropped at runtime near heroes), {len(poles)} lot poles ({pdrop} dropped), {len(k.cars)} kerb and driveway cars, {total} legal kerb slots"


# ====================================================================== 2. pods, camps, street furniture, parks

def audit_street_life(w):
    sec = "2. Pods, camps, bubblers, TriMet signs & parks"
    n = 0
    f = "godot_sim/scripts/portland_food_cart_pods.gd"
    src = (GD / "portland_food_cart_pods.gd").read_text(encoding="utf-8")
    for pod in gd_literal(src.split("func _get_pod_specs", 1)[1], r"return\s"):
        pid, boxes = pod["id"], []
        for c in pod["carts"]:
            boxes.append((c["name"], *c["pos"], c["yaw"], c["len"] / 2, c["dep"] / 2))
        for i, t in enumerate(pod["picnic_tables"]):
            boxes.append((f"picnic table {i + 1}", *t["pos"], t["yaw"], 0.91, 0.73))
        boxes.append(("fire pit", *pod["fire_pit"], 0, 0.6, 0.6))
        ax, az = pod["arch_pos"]
        for s in (-1, 1):
            boxes.append((f"arch post {s:+d}", ax + math.cos(pod["arch_yaw"]) * s * pod["arch_span"] / 2, az, 0, 0.15, 0.15))
        (sx, sz), (sw, sd) = pod["shelter_center"], pod["shelter_size"]
        boxes.append((f"{pod['shelter_kind']} roof", sx, sz, 0, sw / 2 + 0.3, sd / 2 + 0.27))
        boxes.append(("courtyard pad", *pod["center"], 0, pod["pad_size"][0] / 2, pod["pad_size"][1] / 2))
        for nm, x, z, yaw, hx, hz in boxes:
            n += 1
            check_box(w, sec, f, f"{pid}: {nm}", x, z, yaw, hx, hz, what="pod item")
            for _, k in w.solids.near(x, z, math.hypot(hx, hz)):
                q = w.solids.rows[k]
                if "pad" not in nm and "roof" not in nm and box_distance(x, z, yaw, hx, hz, q[0], q[1]) < 0.05:
                    R.add(sec, "P1", "post or trunk through pod item", f, f"{pid}: {nm}", x, z, f"{q[2]} at ({q[0]}, {q[1]})", 1)
            for c, cx, cz in w.lot_cars:
                if math.hypot(c[0] - x, c[2] - z) < 14 and min(box_distance(c[0], c[2], c[3], cx, cz, *p) for p in box_points(x, z, yaw, hx, hz)) < 0.05:
                    R.add(sec, "P1", "parked car in pod", f, f"{pid}: {nm}", x, z, f"lot car at ({c[0]}, {c[2]})", 1)
        # The furniture is overlapped only by the pad it stands on; items against items
        solid = boxes[:len(pod["carts"]) + len(pod["picnic_tables"]) + 1]
        for i, a in enumerate(solid):
            for b in solid[i + 1:]:
                if min(box_distance(*a[1:], *p) for p in box_points(*b[1:])) < 0.02:
                    R.add(sec, "P2", "pod items overlap", f, f"{pid}: {a[0]}", a[1], a[2], f"intersects {b[0]} at ({b[1]}, {b[2]})", 1)
        x, z = pod["center"]
        hx, hz = pod["pad_size"][0] / 2, pod["pad_size"][1] / 2
        base = float(w.dem(x, z))
        rise = [(float(w.dem(x + i * hx, z + j * hz)) - base, x + i * hx, z + j * hz) for i in (-1, 1) for j in (-1, 1)]
        for r, cx, cz in rise:
            if abs(r) > 0.10:
                R.add("5. Elevation", "P1" if abs(r) > Y_TOL else "P2" if abs(r) > 0.3 else "P3", "pod pad off grade", f, f"{pid} pad corner", cx, cz,
                      f"flat pad sits {abs(r):.2f} m {'below' if r > 0 else 'above'} the DEM at this corner", abs(r))

    f = "godot_sim/data/portland_camps.json"
    src = (GD / "portland_street_camps.gd").read_text(encoding="utf-8")
    aabb = gd_const(src, "PROP_FALLBACK_AABB")
    for camp in load(GDATA / "portland_camps.json")["camps"]:
        for prop, rows in camp["props"].items():
            (ox, _, oz), (sx, _, sz) = aabb[prop]
            for r in rows:
                n += 1
                check_box(w, sec, f, f"{camp['id']}: {prop}", r[0], r[2], r[3], sx * r[4] / 2, sz * r[4] / 2, what="camp prop")
                elevation(w, f, prop, r[0], r[1], r[2])

    f = "godot_sim/scripts/portland_landmarks_v11.gd"
    src = (GD / "portland_landmarks_v11.gd").read_text(encoding="utf-8")
    fx2 = (ASSETS / "v16_hero_div_fx2_stations.glb").is_file()
    w.furniture = []
    for const, what, half in (("BENSON_BUBBLERS", "Benson Bubbler", 0.42), ("TRIMET_SIGNS", "TriMet LED sign", 0.12), ("GREENWAY_SIGNS", "greenway sign", 0.08)):
        for s in gd_const(src, const):
            if fx2 and s.get("fx2"):
                continue
            n += 1
            w.furniture.append((s["x"], s["z"], what))
            check_box(w, sec, f, s["name"], s["x"], s["z"], s["yaw"], half, half, what=what)
            for c, hx, hz in w.lot_cars:
                if box_distance(c[0], c[2], c[3], hx, hz, s["x"], s["z"]) < half:
                    R.add(sec, "P1", f"{what} in parked car", f, s["name"], s["x"], s["z"], f"lot car at ({c[0]}, {c[2]})", 1)

    half = {"willows": (0.5, 0.5), "park_lamps": (0.25, 0.25), "rhododendrons": (0.6, 0.6), "boulders": (0.5, 0.5), "ferns": (0.3, 0.3),
            "balustrades": (0.3, 0.3), "shelters": (3.2, 3.2), "trail_lamps": (0.25, 0.25), "trail_signs": (0.3, 0.1), "benches": (0.9, 0.3),
            "picnic_tables": (0.95, 0.75), "outcrops": (0.6, 0.6)}
    for data, f in ((w.laurel, "godot_sim/data/laurelhurst_park_hero.json"), (w.tabor, "godot_sim/data/mt_tabor_park_hero.json")):
        for key, (hx, hz) in half.items():
            for r in data.get(key, []):
                n += 1
                sc = r[4]
                shore = key == "boulders" and float(w.water.query([(r[0], r[2])])[0][0]) > -1.0       # the pond edge is lined with them
                kinds = ("building", "hero", "road", "hydrant") + (() if shore else ("water",))
                check_box(w, sec, f, key, r[0], r[2], r[3], hx * sc, hz * sc, kinds, f"park {key[:-1]}", sev0="P1")
                elevation(w, f, key, r[0], r[1] + r[5], r[2])
        for r in data.get("lily_pads", []) + data.get("ducks", []):
            n += 1
            if float(w.water.query([(r[0], r[2])])[0][0]) > 0.3:
                R.add(sec, "P2", "pond prop on land", f, "duck or lily pad", r[0], r[2], "outside the pond outline", 1)
    f = "godot_sim/scripts/mt_tabor_hero_park.gd"
    src = (GD / "mt_tabor_hero_park.gd").read_text(encoding="utf-8")
    ox, oz = gd_const(src, "OVERLOOK_POS")
    check_box(w, sec, f, "West Overlook terrace", ox, oz, 0, 2.27, 3.77, what="overlook")
    (dx, dz), (ex, ez) = gd_const(src, "DERBY_ARCH_POS"), gd_const(src, "DERBY_DOWNHILL_DIR")
    for s in (-1, 1):                                     # cross = UP x forward = (fz, -fx)
        check_box(w, sec, f, f"Derby arch pylon {s:+d}", dx + ez * s * 4.85, dz - ex * s * 4.85, math.atan2(ex, ez), 0.29, 0.56, what="derby arch pylon")
    f = "godot_sim/scripts/laurelhurst_cinematic_vfx.gd"
    src = (GD / "laurelhurst_cinematic_vfx.gd").read_text(encoding="utf-8")
    for nm in ("start_xz", "end_xz"):
        x, z = map(float, re.search(nm + r" := Vector2\(([^)]*)\)", src)[1].split(","))
        d = float(w.water.query([(x, z)])[0][0])
        if d < -0.3:
            R.add(sec, "P2", "footbridge end in water", f, nm, x, z, f"{-d:.2f} m out from the bank", -d)
        n += 1
    R.stats[sec] = f"{n + 3} placed items"


# ====================================================================== 3. dispatch

def audit_dispatch(w):
    sec = "3. Dispatch targets"
    f = "godot_sim/data/sim_runtime.json dispatch_targets"
    src = (GD / "dispatch_manager.gd").read_text(encoding="utf-8")
    scenes = gd_const(src, "LANDMARK_SCENES")
    crossings = intersections(w)

    def place(x, z):
        d, k = w.bld.query([(x, z)])
        e, r = w.roads.edge(x, z)
        if r < 0:
            s = w.roads.seg
            dx, dz = s[:, 2] - s[:, 0], s[:, 3] - s[:, 1]
            t = np.clip(((x - s[:, 0]) * dx + (z - s[:, 1]) * dz) / np.maximum(dx * dx + dz * dz, 1e-9), 0, 1)
            q = np.hypot(x - s[:, 0] - t * dx, z - s[:, 1] - t * dz) - w.roads.half[s[:, 4].astype(int)]
            e, r = float(q.min()), int(s[int(q.argmin()), 4])
        return float(d[0]), int(k[0]), e, r

    for t in w.rt["dispatch_targets"]:
        x, z, nm = t["x"], t["z"], t["name"]
        d, k, e, r = place(x, z)
        if not w.dem.inside(x, z):
            R.add(sec, "P0", "target out of bounds", f, nm, x, z, "outside the DEM", 9)
        scene = scenes.get(nm)
        burns = not (t["category"].startswith(("Fuel", "Life Safety")) or nm.startswith(("Mt. Tabor", "Coe Circle")))     # _landmark_call_type
        web = abs(x) <= 1200 and abs(z) <= 1200                                                                            # fire_and_hose.js _buildTargets
        use = ("desktop flames use this raw point (category FIRE)" if burns else f"desktop uses scene point {tuple(scene[0])}" if scene else "desktop has no LANDMARK_SCENES entry") \
            + (", web flames too" if web else ", web skips it (beyond 1200 m)")
        if d < 0:
            sev = "P1" if (burns or web) and -d > 3.5 else "P2" if (burns or web) and -d > 0.5 else "P3"
            R.add(sec, sev, "target buried in building", f, nm, x, z, f"{-d:.1f} m behind the nearest wall of {w.label(k)} ({w.bld.area[k]:.0f} m2), {e:.0f} m from the kerb; {use}", -d)
        else:
            wd = float(w.water.query([(x, z)])[0][0])
            if wd < 0:
                R.add(sec, "P1", "target in water", f, nm, x, z, f"{-wd:.1f} m from shore", -wd)
            pd, pk = w.parks.query([(x, z)])
            if d > 30 - 22 and d >= REACH and pd[0] < 0:
                R.add(sec, "P2", "target in open park", f, nm, x, z, f"no building within {REACH:.0f} m, {-pd[0]:.1f} m or more inside {w.parks.info[pk[0]]['name']}", 1)
            elif d >= REACH and e > 15:
                R.add(sec, "P2", "target in the open", f, nm, x, z, f"no building within {REACH:.0f} m and {e:.0f} m from the nearest kerb", 1)
        if e < -0.5 and not nm.startswith("Coe"):                     # a crash on the Coe Circle roadway is the intent
            bd = f", nearest building {d:.1f} m away" if d < REACH else ""
            R.add(sec, "P1" if (burns or web) and -e > 1.5 else "P2", "target on road", f, nm, x, z, f"{-e:.1f} m past the kerb of {w.roads.ways[r][0]}{bd}; {use}", -e)
        elevation(w, f, "dispatch_targets", x, t["y"], z, nm)
        for m in re.finditer(r"(SE|NE) (\w+) & (\d+)", nm):
            want = crossings.get((m[2].lower(), m[3]))
            if want:
                gap = min(math.dist(want_, (x, z)) for want_ in want)
                if gap > 30:
                    p = min(want, key=lambda q: math.dist(q, (x, z)))
                    R.add(sec, "P1", "target far from its named intersection", f, nm, x, z, f"{gap:.0f} m from the OSM node of that crossing at ({p[0]:.1f}, {p[1]:.1f})", gap)
        if nm.startswith("Coe Circle"):
            p = w.web["hero_placements"]["coe_circle"]
            gap = math.hypot(x - p["x"], z - p["z"])
            if gap > 45:                                               # the ring road has a 33 m radius
                R.add(sec, "P1", "target far from its landmark", f, nm, x, z, f"{gap:.0f} m from the Coe Circle monument at ({p['x']}, {p['z']})", gap)
    for nm, pts in scenes.items():
        for i, (x, z) in enumerate(pts):
            d, k, e, r = place(x, z)
            tag = "scene point" if i == 0 else f"bystander {i}"
            fs = "godot_sim/scripts/dispatch_manager.gd LANDMARK_SCENES"
            if d < -GRAZE:
                R.add(sec, "P0" if i == 0 else "P1", "scene point in building", fs, f"{nm}: {tag}", x, z, f"{-d:.2f} m inside {w.label(k)}", -d)
            elif float(w.water.query([(x, z)])[0][0]) < 0:
                R.add(sec, "P1", "scene point in water", fs, f"{nm}: {tag}", x, z, "inside a pond or reservoir", 1)
            elif i and e < -1.0:
                R.add(sec, "P3", "bystander on road", fs, f"{nm}: {tag}", x, z, f"{-e:.1f} m onto {w.roads.ways[r][0]}", -e)
    names = {t["name"] for t in w.rt["dispatch_targets"]}
    for nm in scenes.keys() - names:
        R.add(sec, "P2", "orphan scene entry", "godot_sim/scripts/dispatch_manager.gd", nm, *scenes[nm][0], "no dispatch target has this name", 1)
    fc = "godot_sim/scripts/dispatch_manager.gd CATALOG"
    cat = gd_const(src, "CATALOG")
    for c in cat:
        d, k, e, r = place(c["x"], c["z"])
        if d < -GRAZE:
            deep = -d > 3.0
            R.add(sec, "P1" if deep else "P3", "catalog call in building", fc, c["id"], c["x"], c["z"],
                  f"{-d:.2f} m inside {w.label(k)}" + ("" if deep else ", at the facade, which is where these calls are meant to burn"), -d)
        if not w.dem.inside(c["x"], c["z"]):
            R.add(sec, "P0", "target out of bounds", fc, c["id"], c["x"], c["z"], "outside the DEM", 9)
        if float(w.water.query([(c["x"], c["z"])])[0][0]) < 0:
            R.add(sec, "P1", "target in water", fc, c["id"], c["x"], c["z"], "inside a pond or reservoir", 1)
    wf = "docs/play/data/sim_runtime_web.json dispatch_targets"
    web = {t["name"]: t for t in w.web["dispatch_targets"]}
    for t in w.rt["dispatch_targets"]:
        o = web.pop(t["name"], None)
        if o is None:
            R.add(sec, "P2", "target missing on web", wf, t["name"], t["x"], t["z"], "desktop only", 1)
        elif math.hypot(o["x"] - t["x"], o["z"] - t["z"]) > 0.2 or abs(o["y"] - t["y"]) > 0.2:
            R.add(sec, "P1", "web target differs", wf, t["name"], o["x"], o["z"], f"desktop has ({t['x']}, {t['z']})", 1)
    for nm, o in web.items():
        R.add(sec, "P2", "target only on web", wf, nm, o["x"], o["z"], "no desktop counterpart", 1)
    R.stats[sec] = f"{len(names)} landmark targets (desktop and web), {sum(map(len, scenes.values()))} scene points, {len(cat)} catalog calls"


def intersections(w):
    """{(street word, avenue number): [crossing points]}"""
    by = defaultdict(lambda: defaultdict(set))
    for e in w.osm:
        nm = (e.get("tags") or {}).get("name", "")
        if e["type"] == "way" and (e.get("tags") or {}).get("highway") in ROAD_HALF:
            for n in e["nodes"]:
                by[n][nm].add(1)
    out = defaultdict(list)
    for n, names in by.items():
        ave = [m[1] for s in names for m in [re.search(r"(\d+)\w* Avenue", s)] if m]
        st = [s.split()[1].lower() for s in names if s.startswith(("Southeast", "Northeast")) and not re.search(r"\d", s) and len(s.split()) > 2]
        for a in ave:
            for s in st:
                if n in w.osm_nodes:
                    out[s, a].append(w.osm_nodes[n])
    return out


# ====================================================================== 4. hero shell cuts

def audit_heroes(w):
    sec, f = "4. Hero shell_cut hygiene", "godot_sim/scripts/portland_v16_hero_landmarks.gd"
    obb_grid = Points([(b[0], b[1]) for b in w.obbs], 16.0)
    shells = {}
    if not w.fast:
        names = gd_const(w.hero_src, "SHELL_GLBS")
        cen, src_id = [], []
        for i, nm in enumerate(names):
            if (ASSETS / nm).is_file():
                for _, _, t in glb_tris(ASSETS / nm):
                    cen.append(t.mean(1)[:, [0, 2]])
                    src_id.append(np.full(len(t), i))
        cen, src_id = np.concatenate(cen), np.concatenate(src_id)
        in_cut = np.zeros(len(cen), bool)
        zone = np.zeros(len(cen), bool)
        for _, r in w.cuts:
            for a, pad in ((in_cut, 0.0), (zone, 30.0)):
                a |= (cen[:, 0] >= r[0] - pad) & (cen[:, 0] < r[2] + pad) & (cen[:, 1] >= r[1] - pad) & (cen[:, 1] < r[3] + pad)
        z = np.flatnonzero(zone)
        d, who = w.bld.query(cen[z])
        ok = d < 1.0                                                    # eaves and porches
        shells = {"cen": cen[z[ok]], "cut": in_cut[z[ok]], "who": who[ok]}
        total = np.bincount(shells["who"], minlength=len(w.bld.info))
        gone = np.bincount(shells["who"], weights=shells["cut"], minlength=len(w.bld.info)).astype(int)
    own_all, n_cut, stale = {}, 0, 0
    for h in w.heroes:
        named = w.by_id.get(h.get("bldg_id", ""), ())
        reach = {k: min((max(w.bld.bbox[k, 0] - r[2], r[0] - w.bld.bbox[k, 2], w.bld.bbox[k, 1] - r[3], r[1] - w.bld.bbox[k, 3]) for r in h["rects"]), default=-1) for k in named}
        own = {k for k in named if reach[k] < 0}
        if named and not own:
            k = min(named, key=reach.get)
            R.add(sec, "P2", "hero bldg_id is another building", f, h["id"], w.bld.rings[k][0][0, 0], w.bld.rings[k][0][0, 1],
                  f"bldg_id {h['bldg_id']} is {w.bld.info[k].get('BLDG_ADDR')}, {reach[k]:.0f} m from the cut for \"{h['address']}\"", reach[k])
        for ox, oz in h.get("old_obbs", ()):
            near = [(d, k) for d, k in obb_grid.near(ox, oz, 1.5)]
            d, k = w.bld.query([(ox, oz)])
            if d[0] < 1.0:
                own.add(int(k[0]))
            stale += not near
        own_all[h["id"]] = own
    R.note(sec, f"{stale} old_obbs entries match no collider record any more, because those records were already deleted from `sim_v4_instances.json`. Harmless.")
    owner = {k: h for h, ks in own_all.items() for k in ks}
    if not w.fast:                                                      # party walls: a triangle on a hero's own outline is the hero's
        own_poly = Polygons([(w.bld.rings[k], {}) for k in sorted(owner)], 2.0)
        mine = own_poly.query(shells["cen"])[0] < 0.6
        alien = np.array([k not in owner for k in shells["who"]])
        keep = ~(mine & alien)
        total = np.bincount(shells["who"][keep], minlength=len(w.bld.info))
        gone = np.bincount(shells["who"][keep], weights=shells["cut"][keep], minlength=len(w.bld.info)).astype(int)
    for h in w.heroes:
        own = own_all[h["id"]]
        if not h["on_disk"]:
            R.add(sec, "P1", "hero GLB missing", f, h["id"], *(h["rects"][0][:2] if h["rects"] else (0, 0)), h["glb"], 1)
            continue
        if not h["rects"]:
            R.note(sec, f"`{h['id']}` has an empty cut on purpose (street furniture, no building).")
            continue
        if not w.by_id.get(h.get("bldg_id", "")):
            R.add(sec, "P2", "hero bldg_id not in survey", f, h["id"], *h["rects"][0][:2], f"bldg_id {h.get('bldg_id')} is not in buildings.geojson", 1)
        touch = defaultdict(float)
        for r in h["rects"]:
            n_cut += 1
            b = w.bld.bbox
            for k in np.flatnonzero((b[:, 0] < r[2]) & (b[:, 2] > r[0]) & (b[:, 1] < r[3]) & (b[:, 3] > r[1])):
                a = clip_rect(w.bld.rings[k][0], r)
                if a > 0.05:
                    touch[int(k)] += a
            if not any(clip_rect(w.bld.rings[k][0], r) > 0.5 * min(w.bld.area[k], (r[2] - r[0]) * (r[3] - r[1])) for k in touch):
                R.add(sec, "P3", "cut without a building", f, h["id"], (r[0] + r[2]) / 2, (r[1] + r[3]) / 2, f"rect {tuple(round(v, 2) for v in r)} has no surveyed footprint that fills it", 1)
        for k in own:
            if w.bld.area[k] <= 0:
                continue
            cov = touch.get(k, 0) / w.bld.area[k]
            cx, cz = (w.bld.bbox[k, 0] + w.bld.bbox[k, 2]) / 2, (w.bld.bbox[k, 1] + w.bld.bbox[k, 3]) / 2
            left = "" if w.fast else f", {total[k] - gone[k]} of {total[k]} old shell triangles survive"
            if cov < 0.97:
                surv = 1 if w.fast else total[k] - gone[k]
                if surv:
                    R.add(sec, "P1" if cov < 0.6 else "P2", "own footprint not fully cut", f, h["id"], cx, cz,
                          f"cut covers {cov * 100:.0f}% of {w.label(k)}{left}", 1 - cov)
            elif not w.fast and total[k] and total[k] - gone[k] > 0:
                R.add(sec, "P3", "old shell fragments left", f, h["id"], cx, cz, f"{w.label(k)}{left} (eaves or porch just outside the cut)", 1)
        foreign = {k: a for k, a in touch.items() if k not in own}
        for k, a in sorted(foreign.items(), key=lambda t: -t[1]):
            share = a / max(w.bld.area[k], 0.01)
            cx, cz = (w.bld.bbox[k, 0] + w.bld.bbox[k, 2]) / 2, (w.bld.bbox[k, 1] + w.bld.bbox[k, 3]) / 2
            other = owner.get(k)
            if other and other != h["id"]:
                if share > 0.02:                                        # both old shells go anyway
                    R.add(sec, "P3", "cut overlaps another hero's building", f, h["id"], cx, cz, f"{a:.1f} m2 of {w.label(k)}, which belongs to {other}", a)
                continue
            lost = 0 if w.fast else int(gone[k])
            tot = 0 if w.fast else int(total[k])
            if not w.fast and lost == 0:
                continue                                                # the rect brushes the polygon but no triangle is removed
            filled = None
            if not w.fast:
                bb = w.bld.bbox[k]
                gx, gz = np.meshgrid(np.arange(bb[0] + 0.5, bb[2], 1.2), np.arange(bb[1] + 0.5, bb[3], 1.2))
                q = np.column_stack([gx.ravel(), gz.ravel()])
                dq, wq = w.bld.query(q)
                q = q[(dq < 0) & (wq == k)]
                in_cut_q = [p for p in q if any(rect_sd(p[0], p[1], r) < 0 for r in h["rects"])]
                filled = sum(w.hero_height(h["id"], *p) > 2.0 for p in in_cut_q) / max(len(in_cut_q), 1)
            collider = next((True for i, b in enumerate(w.obbs) if w.obb_poly[i] == k and any(rect_sd(b[0], b[1], r) < 0 for r in h["rects"])), False)
            modelled = filled is not None and filled > 0.6
            if modelled:
                R.add(sec, "P3", "neighbour replaced by hero model", f, h["id"], cx, cz,
                      f"{w.label(k)}: {share * 100:.0f}% in the cut, {lost}/{tot} triangles removed, hero model covers {filled * 100:.0f}% of that part. Looks intended; old_obbs does not list it", a)
            else:
                frac = lost / tot if tot else share
                sev = "P0" if frac > 0.5 and w.bld.area[k] > 25 else "P1" if frac > 0.08 and a > 4 else "P2" if a > 2 else "P3"
                R.add(sec, sev, "hole cut in neighbouring building", f, h["id"], cx, cz,
                      f"{a:.1f} m2 ({share * 100:.0f}%) of {w.label(k)}" + (f"; {lost} of {tot} shell triangles deleted, hero model covers {filled * 100:.0f}% of the cut part" if tot else "")
                      + ("; its collider is deleted too" if collider else "; its collider stays, so the hole is an invisible wall" if k in w.solid and frac > 0.3 else ""), max(a, frac * 10))
    # colliders that survive inside a cut because no centre fell in one are harmless to draw but solid to walk into
    for i, b in enumerate(w.obbs):
        k = w.obb_poly[i]
        if k >= 0 and k in owner and not any(rect_sd(b[0], b[1], r) < 0 for _, r in near_cuts(w, b[0], b[1])):
            h = next(x for x in w.heroes if x["id"] == owner[k])
            if h["on_disk"] and h["rects"] and not any(math.dist((b[0], b[1]), o) < 1.5 for o in h["old_obbs"]):
                R.add(sec, "P1", "old collider left in hero", f, h["id"], b[0], b[1], f"{b[2]:.1f} x {b[3]:.1f} m box of {w.label(k)} is outside every cut and no old_obbs entry matches it", b[2] * b[3])
    # Web table
    wf = "docs/play/src/world.js HERO_SHELL_CUTS"
    js = (ROOT / "docs/play/src/world.js").read_text(encoding="utf-8")
    m = re.search(r"export const HERO_SHELL_CUTS = ", js)
    table = eval(re.sub(r"//[^\n]*", "", re.sub(r"(?m)^\s*(\w+):", r'"\1":', js[m.end():_literal_end(js, m.end())])), {"__builtins__": {}})  # noqa: S307
    web = {k: (v if isinstance(v[0], list) else [v]) for k, v in table.items()}
    miss = bad = 0
    for h in w.heroes:
        if not h["on_disk"] or not h["rects"]:
            continue
        rs = web.get(h["path"].stem)
        if rs is None:
            miss += 1
            R.add(sec, "P2", "web shell cut missing", wf, h["path"].stem, *h["rects"][0][:2], "no entry, so the web build falls back to the GLB's bounding box + 1 m", 1)
            continue
        for r in h["rects"]:
            gx, gz = np.meshgrid(np.linspace(r[0], r[2], 22)[1:-1], np.linspace(r[1], r[3], 22)[1:-1])
            miss_share = float(np.mean([min(rect_sd(x, z, q) for q in rs) > 0.3 for x, z in zip(gx.ravel(), gz.ravel())]))
            lost = miss_share * (r[2] - r[0]) * (r[3] - r[1])
            if miss_share > 0.03 and lost > 2:
                bad += 1
                R.add(sec, "P2" if lost > 20 else "P3", "web shell cut smaller than desktop", wf, h["path"].stem, (r[0] + r[2]) / 2, (r[1] + r[3]) / 2,
                      f"desktop rect {tuple(round(v, 1) for v in r)}: {lost:.0f} m2 ({miss_share * 100:.0f}%) not cut on the web, so old shell pieces can show inside the hero", lost)
    R.note(sec, f"Web `HERO_SHELL_CUTS`: {miss} heroes missing, {bad} desktop rects not fully covered.")
    R.stats[sec] = f"{len(w.heroes)} heroes, {n_cut} cut rects, " + ("survey areas only" if w.fast else f"{len(shells['cen'])} shell triangles around the cuts")


# ====================================================================== 5. elevation

ELEV = defaultdict(list)


def elevation(w, file, layer, x, y, z, name=""):
    """Queues one stored height; judged per layer in finish_elevation()."""
    ELEV[file, layer].append((x, y, z, name))


MOUNTED = {"gas_meters", "electric_meters", "signals"}       # hung on walls and mast arms


def audit_elevation(w):
    sec = "5. Elevation"
    f = "godot_sim/data/sim_v4_instances.json"
    for k, rows in w.inst.items():
        if isinstance(rows, list) and rows and isinstance(rows[0], list) and k not in ("building_obbs", "walkin_colliders", "ai_facade_footprints"):
            for r in rows:
                elevation(w, f, k, r[0], r[1], r[2])
    f = "godot_sim/data/living_city_props.json"
    for k, rows in load(GDATA / "living_city_props.json").items():
        for r in rows:
            elevation(w, f, k, r[0], r[1], r[2])
    for c, _, _ in w.lot_cars:
        elevation(w, w.lot_file, "cars", c[0], c[1], c[2])
    for p in w.lot_poles:
        elevation(w, w.lot_file, "poles", p[0], p[1], p[2])
    for h in w.rt["hydrants"]:
        elevation(w, "godot_sim/data/sim_runtime.json", "hydrants", h[0], h[2], h[1])
    for h in w.inst["building_obbs"]:
        if not all(map(math.isfinite, h[:7])) or not w.dem.inside(h[0], h[1]):
            R.add(sec, "P1", "bad building_obbs row", "godot_sim/data/sim_v4_instances.json", "building_obbs", h[0], h[1], str(h), 1)
    biz = load(GDATA / "portland_v15_businesses.json")
    R.note(sec, "`portland_v15_businesses.json` stores only x / z, no heights, so it can float nowhere. Its coordinates are checked in section 7.")
    table, n = [], 0
    for (file, layer), rows in ELEV.items():
        a = np.array([(r[0], r[1], r[2]) for r in rows], float)
        n += len(a)
        fin = np.isfinite(a).all(1)
        for i in np.flatnonzero(~fin):
            R.add(sec, "P0", "NaN or Inf coordinates", file, layer, 0, 0, str(rows[i]), 9)
        dem = np.full(len(a), np.nan)
        dem[fin] = w.dem(a[fin, 0], a[fin, 2])
        off = a[:, 1] - dem
        vis = np.array([w.gap(*q) if ok else math.nan for q, ok in zip(a, fin)])
        drawn = a[:, 1] - vis
        med = float(np.nanmedian(off))
        vmed = float(np.nanmedian(vis)) if np.isfinite(vis).any() else math.nan
        over = np.flatnonzero(np.abs(off) > Y_TOL)
        genuine = 0
        for i in over:
            seen = vis[i]
            real = not math.isfinite(seen) or abs(seen) > Y_TOL
            if layer in MOUNTED:
                real = abs(off[i] - med) > 1.5
            genuine += bool(real)
            where = "floats" if off[i] > 0 else "is buried"
            nm = rows[i][3] or layer
            vtxt = "" if not math.isfinite(seen) else f"; {abs(seen):.2f} m {'above' if seen > 0 else 'below'} the drawn surface"
            sev = ("P1" if abs(seen if math.isfinite(seen) else off[i]) > 1.0 else "P2") if real else "P3"
            R.add(sec, sev, f"{where} vs DEM" if real else "DEM grid artefact, sits on drawn ground", file, nm, a[i, 0], a[i, 2],
                  f"y {a[i, 1]:.2f}, DEM {dem[i]:.2f}, off by {off[i]:+.2f} m{vtxt}", abs(off[i]))
        only = [] if layer in MOUNTED else [i for i in np.flatnonzero(np.abs(vis) > Y_TOL) if abs(off[i]) <= Y_TOL]
        for i in only:
            R.add(sec, "P2" if abs(vis[i]) > 1.0 else "P3", "matches DEM but not the drawn surface", file, rows[i][3] or layer, a[i, 0], a[i, 2],
                  f"y {a[i, 1]:.2f}, drawn ground {drawn[i]:.2f}: {abs(vis[i]):.2f} m {'above' if vis[i] > 0 else 'below'} it (DEM offset only {off[i]:+.2f})", abs(vis[i]))
        for i in np.flatnonzero(fin):
            if not w.dem.inside(a[i, 0], a[i, 2]):
                R.add(sec, "P1", "outside the DEM", file, layer, a[i, 0], a[i, 2], "no terrain is drawn here", 9)
        table.append((file.rsplit("/", 1)[-1], layer, len(a), med, vmed, float(np.nanmax(np.abs(off))), len(over), genuine, len(only)))
    R.elev = sorted(table, key=lambda t: (-t[7], -t[6], -t[8]))
    for b in biz["businesses"]:
        n += 1
        if not (math.isfinite(b["x"]) and math.isfinite(b["z"])):
            R.add(sec, "P0", "NaN or Inf coordinates", "godot_sim/data/portland_v15_businesses.json", b["name"], 0, 0, str(b["id"]), 9)
    R.stats[sec] = f"{n} stored heights or positions in {len(table)} layers"


# ====================================================================== 6. duplicates

FOLIAGE = {"grass_tufts", "bushes", "flowers_white", "flowers_color", "hedges_boxwood", "hedges_arborvitae", "bark_beds", "ferns", "rhododendrons", "flowers"}
PANELS = {"fences_picket_red", "fences_cedar_wire", "fences_cedar", "fences_chainlink", "retaining_walls"}
HARD = {"hydrants_3d": "hydrant", "power_poles": "pole", "streetlights": "streetlight", "signs_stop": "sign", "signs_speed20": "sign", "signs_pedbike": "sign",
        "signs_streetname": "sign", "trimet_poles": "sign", "signal_gantries": "gantry", "bike_racks": "rack", "conifers": "tree", "broadleaves": "tree",
        "trash_can_city": "prop", "mailbox_usps_blue": "prop", "mailbox_porch_post": "prop", "little_free_library": "prop", "picnic_table_park": "prop",
        "cafe_table_umbrella": "prop", "bbq_grill_charcoal": "prop", "ac_condenser_unit": "prop", "trimet_stops": "stop", "gas_meters": "meter",
        "electric_meters": "meter", "water_meters": "lid"}


def audit_duplicates(w):
    sec = "6. Duplicates & stacks"
    layers = {("sim_v4_instances.json", k): [(r[0], r[2], r[3] if len(r) > 3 else 0.0) for r in v] for k, v in w.inst.items()
              if isinstance(v, list) and v and isinstance(v[0], list) and k not in ("building_obbs", "walkin_colliders", "ai_facade_footprints")}
    layers.update({("living_city_props.json", k): [(r[0], r[2], r[3]) for r in v] for k, v in load(GDATA / "living_city_props.json").items()})
    layers["sim_runtime.json", "hydrants"] = [(h[0], h[1], 0.0) for h in w.rt["hydrants"]]
    layers["v15_parking_lots.glb", "lot_poles"] = [(p[0], p[2], p[3]) for p in w.lot_poles]
    layers["laurelhurst_park_hero.json", "park_lamps"] = [(r[0], r[2], r[3]) for r in w.laurel["park_lamps"]]
    for k in ("trail_lamps", "trail_signs", "benches", "picnic_tables", "shelters", "balustrades"):
        layers["mt_tabor_park_hero.json", k] = [(r[0], r[2], r[3]) for r in w.tabor[k]]
    counts, n = [], 0
    for (file, k), rows in layers.items():
        n += len(rows)
        g, seen = Points(rows, 1.0), []
        for i, r in enumerate(rows):
            for d, j in g.near(r[0], r[1], DUP_M):
                if j > i:
                    seen.append((d, i, j))
        if not seen:
            continue
        exact = sum(d < 0.05 for d, _, _ in seen)
        counts.append((file, k, len(rows), len(seen), exact))
        for d, i, j in seen:
            turn = abs((rows[i][2] - rows[j][2] + math.pi / 2) % math.pi - math.pi / 2)
            if k in PANELS and (d > 0.1 or turn > 0.3):
                continue                                                  # corner of two runs
            if k in FOLIAGE and d > 0.15:
                continue
            firm = k in ("hydrants_3d", "hydrants", "power_poles", "streetlights", "signal_gantries", "lot_poles", "trimet_poles")
            sev = "P3" if k in FOLIAGE else "P1" if firm or d < 0.15 and k not in PANELS and k != "water_meters" else "P2"
            R.add(sec, sev, f"stacked {k}", f"godot_sim/data/{file}" if file.endswith("json") else f"godot_sim/assets_v4/{file}", f"{k} #{i} + #{j}", rows[i][0], rows[i][1],
                  f"{d:.2f} m apart, twin at ({rows[j][0]}, {rows[j][1]})", DUP_M - d)
    R.dups = sorted(counts, key=lambda t: -t[3])
    hard = [(r[0], r[1], k) for (_, k), rows in layers.items() if k in HARD for r in rows] + [(p[0], p[2], "lot_poles") for p in w.lot_poles]
    hard += [(x, z, what) for x, z, what in w.furniture]
    kind = {**HARD, "lot_poles": "pole", "Benson Bubbler": "fountain", "TriMet LED sign": "sign", "greenway sign": "sign"}
    g, cross = Points(hard, 1.0), Counter()
    for i, (x, z, a) in enumerate(hard):
        for d, j in g.near(x, z, DUP_M):
            b = hard[j][2]
            if j > i and a != b:
                pair = tuple(sorted((a, b)))
                cross[pair] += 1
                ka, kb = kind[a], kind[b]
                if "lid" in (ka, kb) and "tree" not in (ka, kb) or {ka, kb} <= {"meter", "prop"}:
                    sev = "P3"
                elif {ka, kb} == {"sign"} or "stop" in (ka, kb):
                    sev = "P3"                                            # blades and plates share a post in real life
                else:
                    sev = "P1" if d < 0.35 else "P2"
                R.add(sec, sev, f"{pair[0]} x {pair[1]}", "cross-layer", f"{a} / {b}", x, z, f"{d:.2f} m apart, other at ({hard[j][0]}, {hard[j][1]})", DUP_M - d)
    R.cross = cross.most_common()
    a = Points([(h[0], h[2]) for h in w.inst["hydrants_3d"]], 2.0)
    for h in w.rt["hydrants"]:
        m = min((d for d, _ in a.near(h[0], h[1], 2.0)), default=None)
        if m is None or m > 0.5:
            R.add(sec, "P1", "hydrant layers disagree", "godot_sim/data/sim_runtime.json hydrants", "hydrant", h[0], h[1],
                  "no drawn hydrant in hydrants_3d within 2 m, so the hookup is invisible" if m is None else f"{m:.2f} m from the drawn hydrant", 1)
    b = Points([(h[0], h[1]) for h in w.rt["hydrants"]], 2.0)
    for h in w.inst["hydrants_3d"]:
        if not any(True for _ in b.near(h[0], h[2], 2.0)):
            R.add(sec, "P1", "hydrant layers disagree", "godot_sim/data/sim_v4_instances.json hydrants_3d", "hydrant", h[0], h[2], "drawn, but sim_runtime.json has no hookup within 2 m", 1)
    R.stats[sec] = f"{n} assets in {len(layers)} layers, {len(hard)} posts and fixtures cross-checked"


# ====================================================================== 7. everything else with coordinates

def audit_rest(w):
    sec = "7. Living-city props, businesses & colliders"
    f = "godot_sim/data/living_city_props.json"
    size = {"bin_garbage_gray": (0.3, 0.33), "bin_recycle_blue": (0.3, 0.33), "bin_compost_green": (0.3, 0.33), "trash_can_city": (0.3, 0.3), "mailbox_usps_blue": (0.3, 0.27),
            "mailbox_porch_post": (0.12, 0.2), "little_free_library": (0.25, 0.2), "porch_chair_adirondack": (0.38, 0.45), "potted_plant_terracotta": (0.2, 0.2),
            "ac_condenser_unit": (0.4, 0.4), "picnic_table_park": (0.95, 0.75), "cafe_table_umbrella": (0.9, 0.9), "traffic_cone_orange": (0.15, 0.15), "bbq_grill_charcoal": (0.3, 0.3)}
    props, cleared, n = load(GDATA / "living_city_props.json"), 0, 0
    for k, (hx, hz) in size.items():
        for r in props.get(k, []):
            if w.hero_at(r[0], r[2], PROP_HERO_MARGIN):
                cleared += 1
                continue
            n += 1
            kinds = ("building", "road", "water", "hydrant")
            if k == "traffic_cone_orange":
                kinds = ("building", "water")
            if k in ("porch_chair_adirondack", "potted_plant_terracotta"):      # stand on porches, which the survey counts as house
                d = float(w.bld.query([(r[0], r[2])])[0][0])
                if d < -2.5:
                    R.add(sec, "P2", "porch prop deep in house", f, k, r[0], r[2], f"{-d:.2f} m inside the footprint, deeper than a porch", -d)
                kinds = ("road", "water")
            check_box(w, sec, f, k, r[0], r[2], r[3], hx * r[4], hz * r[4], kinds, k, sev0="P1")
    R.note(sec, f"{cleared} living-city props stand in a hero rect and are hidden at runtime by LivingPropsLoader; 32 static dogs in the JSON are no longer spawned.")
    f = "godot_sim/data/portland_v15_businesses.json"
    biz = load(GDATA / "portland_v15_businesses.json")
    d, who = w.bld.query([(b["x"], b["z"]) for b in biz["businesses"]])
    for b, di in zip(biz["businesses"], d):
        n += 1
        if not w.dem.inside(b["x"], b["z"]):
            R.add(sec, "P2", "business out of bounds", f, b["name"], b["x"], b["z"], "outside the DEM", 9)
            continue
        e, r = w.roads.edge(b["x"], b["z"])
        if e < -0.3:
            R.add(sec, "P2", "business on road", f, b["name"], b["x"], b["z"], f"{-e:.1f} m onto {w.roads.ways[r][0]}", -e)
        elif di >= REACH and b["category"] not in ("fuel", "community", "auto"):
            R.add(sec, "P3", "business without a building", f, b["name"], b["x"], b["z"], f"no surveyed building within {REACH:.0f} m ({b['category']})", 1)
    for y in biz["yard_profiles"]:
        n += 1
        ks = w.by_id.get(y["bldg_id"])
        if not ks:
            R.add(sec, "P2", "yard profile without building", f, y["bldg_id"], y["x"], y["z"], "bldg_id is not in buildings.geojson", 1)
            continue
        gap = min(float(np.hypot(max(w.bld.bbox[k, 0] - y["x"], y["x"] - w.bld.bbox[k, 2], 0), max(w.bld.bbox[k, 1] - y["z"], y["z"] - w.bld.bbox[k, 3], 0))) for k in ks)
        if gap > 2:
            R.add(sec, "P2", "yard profile off its building", f, y["bldg_id"], y["x"], y["z"], f"{gap:.1f} m from that building", gap)
    f = "godot_sim/data/sim_v4_instances.json building_obbs"
    for b, k in zip(w.obbs, w.obb_poly):
        if k < 0:
            R.add(sec, "P1" if b[2] * b[3] > 30 else "P2", "collider without a surveyed building", f, "OBB", b[0], b[1], f"{b[2]:.1f} x {b[3]:.1f} m solid box matches no surveyed footprint", b[2] * b[3])
    f = "godot_sim/data/sim_v4_instances.json"
    d, who = w.bld.query([(r[0], r[2]) for r in w.inst["water_meters"]])
    for r, di, k in zip(w.inst["water_meters"], d, who):
        if di < -0.3:
            R.add(sec, "P2" if di < -0.8 else "P3", "water meter lid under a house", f, "water_meters", r[0], r[2], f"{-di:.2f} m inside {w.label(k)}", -di)
    for key in ("gas_meters", "electric_meters"):
        d, who = w.bld.query([(r[0], r[2]) for r in w.inst[key]])
        for r, di, k in zip(w.inst[key], d, who):
            if di < -0.6 or di > 1.5:
                R.add(sec, "P2", "wall meter off its wall", f, key, r[0], r[2], f"{abs(di):.2f} m {'inside ' + w.label(k) if di < 0 else 'from the nearest surveyed wall'}", abs(di))
    R.hidden = []
    for key in ("conifers", "broadleaves", "bushes", "flowers_white", "flowers_color", "hedges_boxwood", "hedges_arborvitae", "bark_beds", "grass_tufts",
                "fences_picket_red", "fences_cedar_wire", "fences_cedar", "fences_chainlink", "retaining_walls"):
        pts = [(r[0], r[2]) for r in w.inst.get(key, [])]
        if pts:
            d = w.bld.query(pts)[0]
            R.hidden.append((key, len(pts), int((d < -0.3).sum()), sum(w.roads.edge(*p)[0] < -0.35 for p in pts)))
    # streets drawn through houses
    f, deep, rows = "data/osm_fma9.json roads vs data/buildings.geojson", {}, []
    for wi, (nm, hw, half, pts) in enumerate(w.roads.ways):
        for a, b in zip(pts, pts[1:]):
            ln = math.dist(a, b)
            if ln < 0.1:
                continue
            ux, uz = (b[0] - a[0]) / ln, (b[1] - a[1]) / ln
            for s in np.arange(1.0, ln, 2.5):
                for o in (0.0, half * 0.35, half * 0.7, half - 0.4):
                    for side in ((1,) if o == 0 else (1, -1)):
                        rows.append((a[0] + ux * s - uz * o * side, a[1] + uz * s + ux * o * side, half - o, wi))
    a = np.array(rows)
    d, who = w.bld.query(a[:, :2])
    for i in np.flatnonzero(d < -0.25):
        k = int(who[i])
        if a[i, 2] > deep.get(k, (0,))[0]:
            deep[k] = (a[i, 2], i)
    for k, (v, i) in deep.items():
        nm, hw, half, _ = w.roads.ways[int(a[i, 3])]
        seen = w.drawn_asphalt(a[i, 0], a[i, 1])
        R.add(sec, "P1" if v > half * 0.6 and w.bld.info[k].get("BLDG_STAT") == "EXISTING" else "P2", "street asphalt runs into a building", f, nm, a[i, 0], a[i, 1],
              f"{w.label(k)} stands at least {v:.1f} m inside the {2 * half:.1f} m wide {hw} street" + (f", {seen}" if seen else ""), v)
    if not w.fast:
        t = w.lot_mesh.t
        cen, area = t.mean(1)[:, [0, 2]], np.abs(w.lot_mesh.det) / 2
        d, who = w.bld.query(cen)
        lot = np.bincount(who[d < -0.5], weights=area[d < -0.5], minlength=1) if (d < -0.5).any() else []
        for k in np.flatnonzero(np.asarray(lot) > 6):
            c = cen[(who == k) & (d < -0.5)].mean(0)
            R.add(sec, "P2" if lot[k] > 40 else "P3", "parking lot slab under a building", w.lot_file, "lot slab", c[0], c[1], f"{lot[k]:.0f} m2 of asphalt inside {w.label(k)}", lot[k])
        terrain_holes(w, "5. Elevation")
    R.stats[sec] = f"{n} props, businesses and yard profiles, {len(w.obbs)} building colliders, {len(a)} road samples"

    sec = "8. Primary layers (owned by MAP-AUDIT-1)"
    f, rows = "godot_sim/data/sim_v4_instances.json", []
    for k, hx, road_ok in (("hydrants_3d", 0.18, 0.0), ("power_poles", 0.16, 0.0), ("streetlights", 0.12, 0.0), ("signs_stop", 0.05, 0.0), ("signs_speed20", 0.05, 0.0),
                           ("signs_pedbike", 0.05, 0.0), ("signs_streetname", 0.05, 0.0), ("trimet_poles", 0.05, 0.0), ("signal_gantries", 0.15, 0.0), ("bike_racks", 0.3, 0.0)):
        pts = [(r[0], r[2]) for r in w.inst[k]]
        d, who = w.bld.query(pts)
        nb = nr = nh = 0
        for (x, z), di, wi in zip(pts, d, who):
            if di < -GRAZE:
                h = w.hero_at(x, z)
                nb, nh = nb + 1, nh + bool(h)
                R.add(sec, "P2", f"{k} in building", f, k, x, z, f"{-di:.2f} m inside {w.label(wi)}" + (f", hidden by hero cut {h[0]}" if h else ""), -di)
            e, r = w.roads.edge(x, z)
            if e < -0.35:
                nr += 1
                R.add(sec, "P2" if e < -1 else "P3", f"{k} on road", f, k, x, z, f"{-e:.2f} m past the kerb of {w.roads.ways[r][0]}, {w.drawn_asphalt(x, z)}", -e)
        rows.append((k, len(pts), nb, nh, nr))
    R.primary = rows
    R.stats[sec] = f"{sum(r[1] for r in rows)} hydrants, poles, lights, signs and racks"


def terrain_holes(w, sec):
    """Spots where neither terrain, road nor sidewalk is drawn: the seam around the HD core patch at 25 cm, the whole map at 12 m.
    Spots under a building are skipped because nobody sees them."""
    c, tf = w.core, "godot_sim/assets_v4/terrain_roads_v4.glb"
    walk = Surface(np.concatenate([x[2] for x in glb_tris(ASSETS / "pbot_sidewalks_v4.glb")]))
    empty = lambda x, z: all(math.isnan(m(x, z)) for m in (w.terrain, w.road_mesh, w.path_mesh, w.lot_mesh, walk))  # noqa: E731
    for nm, at in (("north", lambda s, o: (s, -o)), ("south", lambda s, o: (s, o)), ("west", lambda s, o: (-o, s)), ("east", lambda s, o: (o, s))):
        runs, area = [], 0.0
        for s in np.arange(-c - 4, c + 4, 1.0):
            o = [v for v in np.arange(c - 3, c + 6, 0.25) if empty(*at(s, v))]
            if o:
                o = [v for v, d in zip(o, w.bld.query([at(s, v) for v in o])[0]) if d > 0]
            if o:
                area += len(o) * 0.25
                if runs and s - runs[-1][1] <= 2.0:
                    runs[-1][1:] = [s, min(runs[-1][2], o[0]), max(runs[-1][3], o[-1])]
                else:
                    runs.append([s, s, o[0], o[-1]])
        runs = [r for r in runs if r[1] - r[0] >= 3]
        if runs:
            big = max(runs, key=lambda r: r[1] - r[0])
            x, z = at((big[0] + big[1]) / 2, (big[2] + big[3]) / 2)
            span = ", ".join(f"{r[0]:.0f}..{r[1]:.0f}" for r in runs)
            R.add(sec, "P0" if area > 50 else "P1", "crack in the drawn terrain", tf, f"{nm} seam of Terrain_Core400m", x, z,
                  f"about {area:.0f} m2 of open slot outside buildings, {min(r[2] for r in runs):.2f}..{max(r[3] for r in runs):.2f} m {nm} of the origin, "
                  f"at {'x' if nm in ('north', 'south') else 'z'} = {span}. The DEM collider still carries the player", area)
    for x in np.arange(w.dem.x0 + 3, w.dem.x1 - 3, 12.0):
        for z in np.arange(w.dem.z0 + 3, w.dem.z1 - 3, 12.0):
            if max(abs(x), abs(z)) > c + 6 and empty(x, z):
                R.add(sec, "P1", "hole in the drawn terrain", "godot_sim/assets_v4/terrain_roads_v4.glb", "Terrain_FMA9", x, z, "no ground drawn here", 1)


# ====================================================================== report

def write_report(w, path, secs, started):
    items = R.items
    by = Counter(i["sev"] for i in items)
    L = ["# FMA 09 full-map placement audit (MAP-AUDIT-3)", "",
         f"Generated by `scripts/audit_fma9_full_map_qa.py` on {time.strftime('%Y-%m-%d %H:%M')} in {secs:.0f} s"
         + (" with `--fast`: no drawn-mesh checks." if w.fast else "."), "",
         f"**{by['P0']} P0, {by['P1']} P1, {by['P2']} P2, {by['P3']} P3.** "
         "P0 breaks something the player sees or walks into. P1 is a clear misplacement. P2 is marginal or partly hidden at runtime. P3 is noise, style or an artefact kept for completeness.", "",
         "Coordinates are Godot metres: x east, z south, Station 9 at the origin.", ""]
    L += ["## Ground truth", "",
          f"- {w.n_features} building features ({len(w.bld.info)} polygons), {len(w.obbs)} in-game colliders",
          f"- {len(w.roads.ways)} OSM road ways with kerb half widths, {len(w.service.ways)} service ways, {len(w.walks.info)} PBOT sidewalk polygons"
          + ("" if (DATA / 'roads.geojson').is_file() else " (`data/roads.geojson` and `data/streets.geojson` do not exist)"),
          f"- {len(w.heroes)} heroes, {len(w.cuts)} active cut rects",
          f"- DEM {w.dem.nx} x {w.dem.ny}, x {w.dem.x0:.0f}..{w.dem.x1:.0f}, z {w.dem.z0:.0f}..{w.dem.z1:.0f}", "", "Input fingerprints (rerun if these changed):", ""]
    L += [f"- `{p.relative_to(ROOT)}` {h}" for p, h in started.items()] + [""]
    L += ["## Summary by section", "", "| Section | Checked | P0 | P1 | P2 | P3 |", "|---|---|--:|--:|--:|--:|"]
    secn = sorted({i["section"] for i in items} | set(R.stats))
    for s in secn:
        c = Counter(i["sev"] for i in items if i["section"] == s)
        L.append(f"| {s} | {R.stats.get(s, '')} | " + " | ".join(str(c[v]) for v in SEV) + " |")
    L += ["", "## Summary by problem", "", "| Sev | Problem | Count | File |", "|---|---|--:|---|"]
    grp = Counter((i["sev"], i["kind"], i["file"]) for i in items)
    for (sev, kind, file), c in sorted(grp.items(), key=lambda t: (t[0][0], -t[1])):
        L.append(f"| {sev} | {kind} | {c} | `{file}` |")
    for s in secn:
        L += ["", f"## {s}", ""]
        if s in R.stats:
            L += [f"Checked: {R.stats[s]}.", ""]
        L += [t if t.startswith("  ") else f"- {t}" for t in R.notes.get(s, [])] + [""]
        if s.startswith("5."):
            L += ["| File | Layer | Rows | Median vs DEM | Median vs drawn | Max abs vs DEM | > 0.65 m | Genuine | Drawn-only |", "|---|---|--:|--:|--:|--:|--:|--:|--:|"]
            L += [f"| {a} | {b} | {c} | {d:+.2f} | {e:+.2f} | {m:.2f} | {o} | {g} | {v} |" for a, b, c, d, e, m, o, g, v in R.elev] + [""]
        if s.startswith("6."):
            L += ["| File | Layer | Rows | Pairs < 0.7 m | Exact (< 5 cm) |", "|---|---|--:|--:|--:|"] + [f"| {a} | {b} | {c} | {d} | {e} |" for a, b, c, d, e in R.dups]
            L += ["", "| Cross-layer pair < 0.7 m | Count |", "|---|--:|"] + [f"| {a} x {b} | {c} |" for (a, b), c in R.cross] + [""]
        if s.startswith("8."):
            L += ["| Layer | Rows | In building | of those hidden by a hero cut | On road |", "|---|--:|--:|--:|--:|"] + [f"| {a} | {b} | {c} | {d} | {e} |" for a, b, c, d, e in R.primary] + [""]
        if s.startswith("7."):
            L += ["Raw rows of the plant and fence layers. `multimesh_world.gd` prunes these against the building boxes when it loads, so they are counted, not listed.", "",
                  "| Layer | Rows | > 0.3 m inside a building | On road asphalt |", "|---|--:|--:|--:|"] + [f"| {a} | {b} | {c} | {d} |" for a, b, c, d in R.hidden] + [""]
        mine = sorted((i for i in items if i["section"] == s), key=lambda i: (i["sev"], i["kind"], -i["size"]))
        if not mine:
            L.append("No anomalies.")
        for sev in SEV:
            part = [i for i in mine if i["sev"] == sev]
            if not part:
                continue
            L += [f"### {sev} ({len(part)})", "", "| Problem | Item | x | z | Detail | File |", "|---|---|--:|--:|---|---|"]
            clean = lambda t: str(t).replace("|", "/").replace("\n", " ")  # noqa: E731
            L += [f"| {i['kind']} | {clean(i['name'])} | {i['x']} | {i['z']} | {clean(i['detail'])} | {i['file'].rsplit('/', 1)[-1]} |" for i in part] + [""]
    L += ["## Not covered", "",
          "- Roll carts and dumpsters of `portland_bins_and_dumpsters.gd`, plants of `portland_micro_landscaping.gd`, fleet vehicles of `portland_civic_and_agency_fleet.gd` and moving "
          "traffic or pedestrians: they are generated at runtime and were not replayed.",
          "- Nothing was checked in a running game. Tree and fence pruning by `multimesh_world.gd` is not simulated.", ""]
    Path(path).write_text("\n".join(L), encoding="utf-8")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", default="/tmp/fma9_full_map_qa_report.md")
    ap.add_argument("--json", help="also write every finding as JSON")
    ap.add_argument("--fast", action="store_true", help="skip the GLB checks")
    ap.add_argument("--strict", action="store_true", help="exit 1 when a P0 or P1 finding exists")
    a = ap.parse_args()
    t0 = time.time()
    inputs = [GDATA / "sim_v4_instances.json", GDATA / "sim_runtime.json", GDATA / "living_city_props.json", ASSETS / "v15_parking_lots.glb",
              ROOT / "docs/play/data/sim_runtime_web.json", GD / "portland_v16_hero_landmarks.gd", GD / "night_city_life.gd"]
    marks = {p: hashlib.sha1(p.read_bytes()).hexdigest()[:12] for p in inputs}
    w = World(a.fast)
    print(f"world loaded in {time.time() - t0:.1f} s")
    for step in (audit_parking, audit_street_life, audit_dispatch, audit_heroes, audit_elevation, audit_duplicates, audit_rest):
        t = time.time()
        step(w)
        print(f"  {step.__name__}: {time.time() - t:.1f} s, {len(R.items)} findings so far")
    write_report(w, a.out, time.time() - t0, marks)
    if a.json:
        Path(a.json).write_text(json.dumps(R.items, indent=1), encoding="utf-8")
    c = Counter(i["sev"] for i in R.items)
    print(f"{a.out}: " + ", ".join(f"{c[s]} {s}" for s in SEV) + f" in {time.time() - t0:.1f} s")
    return 1 if a.strict and c["P0"] + c["P1"] else 0


if __name__ == "__main__":
    sys.exit(main())
