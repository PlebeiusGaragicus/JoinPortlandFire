#!/usr/bin/env python3
"""
V17 WAVE E9-REAL-REF: ENGINE 9 (PIERCE ENFORCER, UNIT A171) REAL EQUIPMENT KIT  (Blender 5.3 BMesh + NumPy)

Modelled from first-hand photos of the real rig in Station 9, Bay 1.

Run:
  python3 scripts/build_v17_engine9_real_equipment.py --dry-run          geometry, fit and budget checks, writes nothing
  blender --background --python scripts/build_v17_engine9_real_equipment.py
  blender --background --python scripts/build_v17_engine9_real_equipment.py -- --render /tmp/e9_real

Writes ONLY godot_sim/assets_v4/v17_engine9_real_equipment.glb (plus PNGs in the --render directory).

Conventions
  * Engine 9 `visual_pivot` space, metres: -Z front, +Z rear, -X driver, +X officer, Y = 0 at the tyre contact.
  * All geometry is built in NumPy, so --dry-run checks exactly what Blender exports.
  * Surfaces are found by sampling the real shell (engine9_exterior_pierce.glb at the scale engine9_controller.gd
    applies) and everything already bolted to it (livery kit, pump panel, crosslay, tailboard). Plates and decals take
    their back edge from that sample, so they follow the hull instead of floating off it.
  * `Mount` frames: a = right, b = up, w = outward, as seen by someone facing that side of the truck.

Shared with godot_sim/scripts/engine9_real_equipment.gd, marked [gd] below: RACK_PIVOT, RACK_LOWER_DEG and the hose
inlet points. Change both files together.
"""
import argparse
import json
import math
import struct
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path

import numpy as np

try:
    import bmesh
    import bpy
except ImportError:                       # outside Blender only --dry-run is possible
    bpy = None

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "godot_sim" / "assets_v4"
OUT_GLB = ASSETS / "v17_engine9_real_equipment.glb"
ENGINE_SCALE = np.array([2.58 / 3.91, 3.08 / 4.10, 1.0])      # engine9_controller.gd
TRI_BUDGET = (14000, 22000)
SHARP_DEG = 40.0
PI = math.pi

# --- [gd] shared with engine9_real_equipment.gd ------------------------------------------------------------------
RACK_PIVOT = (1.245, 2.254, 2.280)
RACK_LOWER_DEG = -168.0
INLETS = {
    "driver_0": (-1.190, 1.900, -1.215),
    "officer_0": (1.190, 1.690, -1.265),
    "officer_1": (1.190, 1.690, -1.155),
    "booster_0": (1.140, 2.160, -0.930),
    "rear_175": (-0.683, 2.160, 4.800),
    "rear_250": (-0.288, 3.000, 4.650),
    "rear_hydrant_1": (0.128, 2.921, 4.850),
    "rear_hydrant_2": (0.571, 2.921, 4.850),
}

# Roll-up bays cut by engine9_compartments.gd: side, along-truck range, height range. Kept clear for doors and hoods.
BAYS = [(-1, -0.545, 0.470, 0.745, 2.270), (-1, 0.660, 1.660, 0.745, 2.270), (-1, 1.890, 3.080, 1.545, 2.270),
        (1, -0.545, 0.470, 0.745, 1.515), (1, 0.660, 1.660, 0.745, 1.515), (1, 3.310, 4.460, 0.745, 1.515),
        (0, -0.540, 0.540, 0.990, 2.170)]
REAR_BED_CUT = (np.array([-0.730, 2.60, 3.437]), np.array([0.730, 3.12, 4.573]))
LIVERY_BED = (np.array([-0.95, 2.832, 0.0]), np.array([0.95, 3.332, 0.725]))

EXPECTED = ["Preconnect_Driver_Panel", "DriverPanel_A171_Accents", "Preconnect_Officer_Panel", "Booster_Reel_Officer", "Rear_HoseBeds", "HydrantGate_1",
            "HydrantGate_2", "Rear_Engine9_Plate", "TrafficCone_0", "TrafficCone_1", "TrafficCone_2", "TrafficCone_3",
            "TrafficCone_4", "LadderRack_BaseMount", "LadderRack_ArmPivot", "LadderRack_Frame", "Ladder_24ft_Ext",
            "Ladder_14ft_Roof", "Rack_PikePoles_NYHook", "Holiday_Wreath", "Front_Bell_Q2B_Lights", "Side_PFREmblems",
            "Cab_Pierce_Console_Accents"]
RACK_NODES = ("LadderRack_Frame", "Ladder_24ft_Ext", "Ladder_14ft_Roof", "Rack_PikePoles_NYHook")


# =====================================================================================================================
# GLB READING
# =====================================================================================================================

CTYPE = {5120: "i1", 5121: "u1", 5122: "<i2", 5123: "<u2", 5125: "<u4", 5126: "<f4"}
NCOMP = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}


def read_glb(path):
    raw = path.read_bytes()
    assert raw[:4] == b"glTF", f"{path.name} is not a GLB"
    n = struct.unpack("<I", raw[12:16])[0]
    return json.loads(raw[20:20 + n]), raw[28 + n:]


def accessor(g, blob, i):
    a = g["accessors"][i]
    view = g["bufferViews"][a["bufferView"]]
    dt, nc = np.dtype(CTYPE[a["componentType"]]), NCOMP[a["type"]]
    off = view.get("byteOffset", 0) + a.get("byteOffset", 0)
    size = dt.itemsize * nc
    stride = view.get("byteStride", size)
    buf = np.frombuffer(blob, np.uint8, (a["count"] - 1) * stride + size, off)
    idx = np.arange(a["count"])[:, None] * stride + np.arange(size)
    return np.ascontiguousarray(buf[idx]).view(dt).reshape(a["count"], nc)


def node_matrix(n):
    if "matrix" in n:
        return np.array(n["matrix"], float).reshape(4, 4).T
    m = np.eye(4)
    x, y, z, w = n.get("rotation", (0, 0, 0, 1))
    m[:3, :3] = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                          [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                          [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]]) * np.array(n.get("scale", (1, 1, 1)))
    m[:3, 3] = n.get("translation", (0, 0, 0))
    return m


def glb_triangles(name, offset=(0, 0, 0), scale=(1, 1, 1)):
    """World-space triangles (T, 3, 3) of every mesh in an assets_v4 GLB."""
    g, blob = read_glb(ASSETS / name)
    out = []

    def walk(i, parent):
        n = g["nodes"][i]
        m = parent @ node_matrix(n)
        if "mesh" in n:
            for pr in g["meshes"][n["mesh"]]["primitives"]:
                v = accessor(g, blob, pr["attributes"]["POSITION"]).astype(float) @ m[:3, :3].T + m[:3, 3]
                ix = accessor(g, blob, pr["indices"]).astype(int).ravel() if "indices" in pr else np.arange(len(v))
                out.append(v[ix].reshape(-1, 3, 3))
        for c in n.get("children", ()):
            walk(c, m)
    for r in g["scenes"][g.get("scene", 0)]["nodes"]:
        walk(r, np.eye(4))
    return np.concatenate(out) * np.array(scale) + np.array(offset)


# =====================================================================================================================
# MOUNT FRAMES & HULL SAMPLING
# =====================================================================================================================

class Mount:
    """Right / up / outward frame of one face of the truck. `w` is measured from the truck's origin, not from the skin."""
    AXES = {"L": ((0, 0, 1), (0, 1, 0), (-1, 0, 0)), "R": ((0, 0, -1), (0, 1, 0), (1, 0, 0)),
            "F": ((-1, 0, 0), (0, 1, 0), (0, 0, -1)), "B": ((1, 0, 0), (0, 1, 0), (0, 0, 1)),
            "T": ((1, 0, 0), (0, 0, -1), (0, 1, 0))}

    def __init__(self, side):
        self.side = side
        self.M = np.eye(4)
        self.M[:3, :3] = np.array(self.AXES[side], float).T

    def a(self, along):
        """Frame coordinate of a world Z (sides) or X (front / rear / top)."""
        return -along if self.side in "RF" else along


class Hull:
    """Orthographic height maps of the truck, 4 mm per sample: outermost surface per side."""
    RES = 0.004
    EXT = {"L": (-5.1, 5.1, 0.0, 3.3), "R": (-5.1, 5.1, 0.0, 3.3), "F": (-1.4, 1.4, 0.0, 3.3), "B": (-1.4, 1.4, 0.0, 3.3),
           "T": (-1.4, 1.4, -5.1, 5.1)}

    def __init__(self, tris):
        self.maps = {}
        for side in "LRFBT":
            p = tris @ Mount(side).M[:3, :3]
            n = np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])[:, 2]
            self.maps[side] = self._raster(p[np.abs(n) > 1e-9], *self.EXT[side])

    def _raster(self, p, a0, a1, b0, b1):
        k = 1.0 / self.RES
        W, H = int(round((a1 - a0) * k)), int(round((b1 - b0) * k))
        z = np.full((H, W), -np.inf)
        q = p.copy()
        q[..., 0], q[..., 1] = (p[..., 0] - a0) * k - 0.5, (p[..., 1] - b0) * k - 0.5
        lo = np.ceil(q[..., :2].min(1)).astype(int)
        hi = np.floor(q[..., :2].max(1)).astype(int) + 1
        ok = (hi > lo).all(1) & (hi[:, 0] > 0) & (hi[:, 1] > 0) & (lo[:, 0] < W) & (lo[:, 1] < H)
        for (A, B, C), (x0, y0), (x1, y1) in zip(q[ok], lo[ok], hi[ok]):
            x0, y0, x1, y1 = max(x0, 0), max(y0, 0), min(x1, W), min(y1, H)
            area = (B[0] - A[0]) * (C[1] - A[1]) - (B[1] - A[1]) * (C[0] - A[0])
            if x1 <= x0 or y1 <= y0 or abs(area) < 1e-12:
                continue
            gx, gy = np.arange(x0, x1), np.arange(y0, y1)[:, None]
            w1 = ((gx - A[0]) * (C[1] - A[1]) - (gy - A[1]) * (C[0] - A[0])) / area
            w2 = ((B[0] - A[0]) * (gy - A[1]) - (B[1] - A[1]) * (gx - A[0])) / area
            d = np.where((w1 >= -1e-6) & (w2 >= -1e-6) & (w1 + w2 <= 1 + 1e-6), A[2] + w1 * (B[2] - A[2]) + w2 * (C[2] - A[2]), -np.inf)
            np.maximum(z[y0:y1, x0:x1], d, out=z[y0:y1, x0:x1])
        return z

    def out(self, side, a, b, win=0.010):
        """Outermost w within +/-win of (a, b)."""
        z = self.maps[side]
        a0, _, b0, _ = self.EXT[side]
        k, r = 1.0 / self.RES, int(round(win / self.RES))
        i, j = int((b - b0) * k), int((a - a0) * k)
        return float(z[max(i - r, 0):i + r + 1, max(j - r, 0):j + r + 1].max(initial=-np.inf))


SHELL = DRESSED = None            # Hull of the bare shell, and of the shell with everything already mounted on it
OBSTACLES = {}


def in_box(t, box):
    c = t.mean(1)
    return ((c > box[0]) & (c < box[1])).all(1)


def load_truck():
    global SHELL, DRESSED
    shell = glb_triangles("engine9_exterior_pierce.glb", scale=ENGINE_SCALE)
    livery = glb_triangles("pfr_engine9_livery_kit.glb")
    livery = livery[~in_box(livery, LIVERY_BED) & ~in_box(livery, REAR_BED_CUT)]       # replaced by engine9_compartments.gd
    OBSTACLES.update({
        "Pierce shell": shell, "livery kit": livery,
        "pump panel": glb_triangles("e9_pump_panel_aaa.glb", (-1.10, 1.35, -1.15)),
        "crosslay": glb_triangles("e9_crosslay_hosebed.glb", (0.0, 2.845, 0.36)),
        "tailboard": glb_triangles("v15_e9_rear_body_mass.glb", (0.0, 0.200, 0.0))})
    SHELL = Hull(shell)
    DRESSED = Hull(np.concatenate(list(OBSTACLES.values())))


# =====================================================================================================================
# FONTS (TrueType outlines, so lettering is identical in and outside Blender)
# =====================================================================================================================

FONT_DIR = Path("/System/Library/Fonts/Supplemental")
SERIF, SANS, NARROW, BLACK, SCRIPT, COND, UI = ("Georgia Bold.ttf", "Arial Bold.ttf", "Arial Narrow Bold.ttf", "Arial Black.ttf",
                                                "Brush Script.ttf", "DIN Condensed Bold.ttf", "Verdana Bold.ttf")


class Font:
    _cache = {}

    @classmethod
    def get(cls, name):
        if name not in cls._cache:
            cls._cache[name] = cls(FONT_DIR / name)
        return cls._cache[name]

    def __init__(self, path):
        if not path.exists():
            raise SystemExit(f"font missing: {path} (this builder needs the fonts that ship with macOS)")
        d = self.d = path.read_bytes()
        self.t = {}
        for i in range(struct.unpack(">H", d[4:6])[0]):
            tag, _, off, _ = struct.unpack(">4sIII", d[12 + 16 * i:28 + 16 * i])
            self.t[tag.decode()] = off
        self.em = struct.unpack(">H", d[self.t["head"] + 18:self.t["head"] + 20])[0]
        long = struct.unpack(">h", d[self.t["head"] + 50:self.t["head"] + 52])[0]
        ng = struct.unpack(">H", d[self.t["maxp"] + 4:self.t["maxp"] + 6])[0]
        o = self.t["loca"]
        self.loca = np.frombuffer(d, ">u4" if long else ">u2", ng + 1, o).astype(int) * (1 if long else 2)
        self.nh = struct.unpack(">H", d[self.t["hhea"] + 34:self.t["hhea"] + 36])[0]
        self.cmap = {}
        o = self.t["cmap"]
        for i in range(struct.unpack(">H", d[o + 2:o + 4])[0]):
            plat, _, sub = struct.unpack(">HHI", d[o + 4 + 8 * i:o + 12 + 8 * i])
            s = o + sub
            if struct.unpack(">H", d[s:s + 2])[0] != 4 or plat not in (0, 3):
                continue
            n = struct.unpack(">H", d[s + 6:s + 8])[0] // 2
            end = np.frombuffer(d, ">u2", n, s + 14).astype(int)
            start = np.frombuffer(d, ">u2", n, s + 16 + 2 * n).astype(int)
            delta = np.frombuffer(d, ">u2", n, s + 16 + 4 * n).astype(int)
            ro = s + 16 + 6 * n
            rng = np.frombuffer(d, ">u2", n, ro).astype(int)
            for c in range(32, 0x2123):
                k = int(np.searchsorted(end, c))
                if k < n and start[k] <= c:
                    if rng[k] == 0:
                        gid = (c + delta[k]) & 0xFFFF
                    else:
                        p = ro + 2 * k + rng[k] + 2 * (c - start[k])
                        gid = struct.unpack(">H", d[p:p + 2])[0]
                        gid = (gid + delta[k]) & 0xFFFF if gid else 0
                    if gid:
                        self.cmap[c] = gid
            break

    def advance(self, gid):
        i = min(gid, self.nh - 1)
        return struct.unpack(">H", self.d[self.t["hmtx"] + 4 * i:self.t["hmtx"] + 4 * i + 2])[0]

    def glyph(self, gid, steps=5):
        """Closed contours [(N, 2)] in font units, y up."""
        d, a, b = self.d, self.loca[gid], self.loca[gid + 1]
        if a == b:
            return []
        p = self.t["glyf"] + a
        nc = struct.unpack(">h", d[p:p + 2])[0]
        p += 10
        if nc < 0:
            out = []
            while True:
                fl, sub = struct.unpack(">HH", d[p:p + 4])
                p += 4
                dx, dy = struct.unpack(">hh" if fl & 1 else ">bb", d[p:p + (4 if fl & 1 else 2)])
                p += 4 if fl & 1 else 2
                m = np.eye(2)
                if fl & 8:
                    m *= struct.unpack(">h", d[p:p + 2])[0] / 16384
                    p += 2
                elif fl & 0x40:
                    m = np.diag(np.array(struct.unpack(">hh", d[p:p + 4])) / 16384)
                    p += 4
                elif fl & 0x80:
                    m = np.array(struct.unpack(">4h", d[p:p + 8])).reshape(2, 2) / 16384
                    p += 8
                out += [c @ m + (dx, dy) for c in self.glyph(sub, steps)]
                if not fl & 0x20:
                    return out
        ends = np.frombuffer(d, ">u2", nc, p).astype(int)
        p += 2 * nc
        p += 2 + struct.unpack(">H", d[p:p + 2])[0]
        n = ends[-1] + 1
        flags = []
        while len(flags) < n:
            f = d[p]
            p += 1
            flags.append(f)
            if f & 8:
                flags += [f] * d[p]
                p += 1
        xy = np.zeros((n, 2))
        for ax, (short, same) in enumerate(((2, 16), (4, 32))):
            v = 0
            for i, f in enumerate(flags):
                if f & short:
                    v += d[p] if f & same else -d[p]
                    p += 1
                elif not f & same:
                    v += struct.unpack(">h", d[p:p + 2])[0]
                    p += 2
                xy[i, ax] = v
        out, s = [], 0
        for e in ends:
            pts = [(xy[i], flags[i] & 1) for i in range(s, e + 1)]
            s = e + 1
            if len(pts) < 3:
                continue
            full = []
            for i, (q, on) in enumerate(pts):            # insert the implied on-curve points
                r, ron = pts[i - 1]
                if not on and not ron:
                    full.append(((q + r) / 2, 1))
                full.append((q, on))
            k = next(i for i, (_, on) in enumerate(full) if on)
            full = full[k:] + full[:k] + [full[k]]
            c, i = [full[0][0]], 1
            while i < len(full):
                if full[i][1]:
                    c.append(full[i][0])
                    i += 1
                else:
                    p0, p1, p2 = c[-1], full[i][0], full[i + 1][0]
                    for t in np.linspace(0, 1, steps + 1)[1:]:
                        c.append((1 - t) ** 2 * p0 + 2 * t * (1 - t) * p1 + t * t * p2)
                    i += 2
            out.append(np.array(c[:-1]))
        return out


def text_outline(s, font, height=None, width=None, track=0.0, steps=5):
    """Contours centred on the origin, y up. `height` is the height of the capitals."""
    f = Font.get(font)
    x, cs = 0.0, []
    for ch in s:
        gid = f.cmap.get(ord(ch), 0)
        cs += [c + (x, 0) for c in f.glyph(gid, steps)]
        x += f.advance(gid) + track * f.em
    p = np.concatenate(cs)
    cap = np.concatenate(f.glyph(f.cmap[ord("H")]))[:, 1].max()
    k = min(height / cap if height else 1e9, width / np.ptp(p[:, 0]) if width else 1e9)
    mid = np.array([(p[:, 0].min() + p[:, 0].max()) / 2, cap / 2])
    return [(c - mid) * k for c in cs]


# =====================================================================================================================
# TEXTURE SHEETS
# =====================================================================================================================

def noise(h, w, cell, seed):
    """Smooth tileable value noise, 0..1."""
    rng = np.random.default_rng(seed)
    gh, gw = max(h // cell, 1), max(w // cell, 1)
    g = rng.random((gh, gw)).astype(np.float32)
    y, x = np.arange(h) / h * gh, np.arange(w) / w * gw
    iy, ix = y.astype(int), x.astype(int)
    fy, fx = (y - iy)[:, None], (x - ix)[None]
    fy, fx = fy * fy * (3 - 2 * fy), fx * fx * (3 - 2 * fx)
    a, b = g[iy % gh], g[(iy + 1) % gh]
    return ((a[:, ix % gw] * (1 - fx) + a[:, (ix + 1) % gw] * fx) * (1 - fy) + (b[:, ix % gw] * (1 - fx) + b[:, (ix + 1) % gw] * fx) * fy).astype(np.float32)


def raster(contours, W, H, ss=4):
    """Anti-aliased non-zero fill. Contours in pixels, y down. Returns (alpha, x0, y0) for the covered window."""
    p = np.concatenate(contours)
    x0, y0 = max(int(p[:, 0].min()) - 1, 0), max(int(p[:, 1].min()) - 1, 0)
    x1, y1 = min(int(p[:, 0].max()) + 2, W), min(int(p[:, 1].max()) + 2, H)
    if x1 <= x0 or y1 <= y0:
        return None
    a = np.concatenate(contours)
    b = np.concatenate([np.roll(c, -1, 0) for c in contours])
    a, b = (a - (x0, y0)) * ss, (b - (x0, y0)) * ss
    w, h = (x1 - x0) * ss, (y1 - y0) * ss
    r0 = np.clip(np.ceil(np.minimum(a[:, 1], b[:, 1]) - 0.5), 0, h).astype(int)
    r1 = np.clip(np.ceil(np.maximum(a[:, 1], b[:, 1]) - 0.5), 0, h).astype(int)
    n = r1 - r0
    e = np.repeat(np.arange(len(a)), n)
    row = np.arange(n.sum()) - np.repeat(np.cumsum(n) - n, n) + r0[e]
    t = (row + 0.5 - a[e, 1]) / (b[e, 1] - a[e, 1])
    col = np.clip(np.ceil(a[e, 0] + t * (b[e, 0] - a[e, 0]) - 0.5), 0, w).astype(int)
    acc = np.zeros((h, w + 1), np.int32)
    np.add.at(acc, (row, col), np.where(b[e, 1] > a[e, 1], 1, -1))
    cov = (np.cumsum(acc, 1)[:, :w] != 0).astype(np.float32)
    return cov.reshape(h // ss, ss, w // ss, ss).mean((1, 3)), x0, y0


def smooth_closed(pts, n=6):
    """Closed Catmull-Rom curve through pts."""
    P = np.array(pts, float)
    t = (np.arange(n) / n)[:, None]
    out = []
    for i in range(len(P)):
        a, b, c, d = P[i - 1], P[i], P[(i + 1) % len(P)], P[(i + 2) % len(P)]
        out.append(0.5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t * t + (3 * b - a - 3 * c + d) * t ** 3))
    return np.concatenate(out)


def circle(cx, cy, r, n=72, ry=None):
    q = np.arange(n) / n * 2 * PI
    return np.stack([cx + r * np.cos(q), cy + (ry or r) * np.sin(q)], 1)


def rrect(x0, y0, x1, y1, r, n=6):
    out = []
    for cx, cy, q0 in ((x1 - r, y0 + r, -PI / 2), (x1 - r, y1 - r, 0), (x0 + r, y1 - r, PI / 2), (x0 + r, y0 + r, PI)):
        q = q0 + np.linspace(0, PI / 2, n)
        out.append(np.stack([cx + r * np.cos(q), cy + r * np.sin(q)], 1))
    return np.concatenate(out)


def stroke(pts, width, closed=False):
    """Polyline as a set of overlapping quads and round joints."""
    P = np.array(pts, float)
    out = []
    for i in range(len(P) if closed else len(P) - 1):
        a, b = P[i], P[(i + 1) % len(P)]
        d = b - a
        L = np.hypot(*d)
        if L < 1e-6:
            continue
        n = np.array([-d[1], d[0]]) / L * width / 2
        out.append(np.array([a + n, b + n, b - n, a - n]))
    if width > 2.5:
        out += [circle(*q, width / 2, 10)[::-1] for q in P]
    return out


GOLD = None


def gold_tile():
    """Engine-turned 23k leaf: mottled swirls, 512 px tile."""
    global GOLD
    if GOLD is None:
        m = 0.55 * noise(512, 512, 24, 3) + 0.30 * noise(512, 512, 9, 4) + 0.15 * noise(512, 512, 64, 5)
        m = np.clip((m - 0.25) * 1.9, 0, 1)[..., None]
        GOLD = np.array([0.62, 0.46, 0.17]) * (1 - m) + np.array([0.97, 0.86, 0.52]) * m
    return GOLD


class Region:
    """A named rectangle of a sheet, drawn in its own pixel space (origin top left, y down)."""

    def __init__(self, sheet, x, y, w, h):
        self.s, self.x, self.y, self.w, self.h = sheet, x, y, w, h

    def uv(self, pad=1.0):
        W, H = self.s.w, self.s.h
        return ((self.x + pad) / W, 1 - (self.y + self.h - pad) / H, (self.x + self.w - pad) / W, 1 - (self.y + pad) / H)

    def fill(self, contours, col, rough=None, metal=None, emit=None, alpha=1.0):
        contours = [contours] if isinstance(contours, np.ndarray) else contours
        r = raster(contours, self.w, self.h)
        if r is None:
            return self
        a, x0, y0 = r
        a = a * alpha
        sl = np.s_[self.y + y0:self.y + y0 + a.shape[0], self.x + x0:self.x + x0 + a.shape[1]]
        s = self.s
        if isinstance(col, str):                       # "gold"
            g = gold_tile()
            c = g[np.arange(a.shape[0])[:, None] % 512, np.arange(a.shape[1]) % 512]
            rough, metal = 0.30 if rough is None else rough, 0.60 if metal is None else metal
        else:
            c = np.array(col, np.float32)
        s.rgb[sl] += (c - s.rgb[sl]) * a[..., None]
        if rough is not None:
            s.rough[sl] += (rough - s.rough[sl]) * a
        if metal is not None:
            s.metal[sl] += (metal - s.metal[sl]) * a
        if emit is not None:
            s.emit[sl] += (np.array(emit, np.float32) - s.emit[sl]) * a[..., None]
        elif s.emit[sl].any():
            s.emit[sl] *= (1 - a)[..., None]
        return self

    def bg(self, col, rough=0.5, metal=0.0, emit=None):
        return self.fill(np.array([[-4, -4], [self.w + 4, -4], [self.w + 4, self.h + 4], [-4, self.h + 4]], float), col, rough, metal, emit)

    def mottle(self, amount, cell=32, seed=1):
        s = self.s
        sl = np.s_[self.y:self.y + self.h, self.x:self.x + self.w]
        s.rgb[sl] *= (1 + amount * (noise(self.h, self.w, cell, seed) - 0.5) * 2)[..., None]
        return self

    def text(self, s, x, y, col, height=None, width=None, font=SANS, track=0.0, warp=None, shade=None, **kw):
        cs = [c * (1, -1) for c in text_outline(s, font, height, width, track)]
        if warp:
            cs = [warp(c) for c in cs]
        if shade:                                      # (dx, dy, colour): sign painter's drop shade
            self.fill([c + (x + shade[0], y + shade[1]) for c in cs], shade[2], 0.4, 0.0)
        return self.fill([c + (x, y) for c in cs], col, **kw)


class Sheet:
    def __init__(self, name, w, h, emissive=False):
        self.name, self.w, self.h, self.emissive = name, w, h, emissive
        self.rgb = np.full((h, w, 3), 0.5, np.float32)
        self.rough = np.full((h, w), 0.5, np.float32)
        self.metal = np.zeros((h, w), np.float32)
        self.emit = np.zeros((h, w, 3), np.float32)
        self.height = self.alpha = None
        self.nstrength = 1.0
        self.regions = {}
        self._x = self._y = self._row = 0

    def slot(self, name, w, h):
        """Shelf packer. Add tall regions first."""
        if self._x + w > self.w:
            self._x, self._y, self._row = 0, self._y + self._row, 0
        assert self._y + h <= self.h, f"{self.name}: no room for {name} ({w}x{h})"
        r = self.regions[name] = Region(self, self._x, self._y, w, h)
        self._x += w
        self._row = max(self._row, h)
        return r

    def uv(self, name, pad=1.0):
        return self.regions[name].uv(pad)

    def normal(self):
        h = self.height
        dx = (np.roll(h, -1, 1) - np.roll(h, 1, 1)) * self.nstrength
        dy = (np.roll(h, -1, 0) - np.roll(h, 1, 0)) * self.nstrength
        n = np.dstack([-dx, dy, np.ones_like(h)])       # row 0 is the top, so +dy is OpenGL green-up
        return n / np.linalg.norm(n, axis=2, keepdims=True) * 0.5 + 0.5

    def orm(self):
        return np.dstack([np.ones_like(self.rough), np.clip(self.rough, 0.04, 1), np.clip(self.metal, 0, 1)])


K, WH, RED = (0.02, 0.02, 0.022), (0.95, 0.95, 0.93), (0.60, 0.028, 0.040)
PAINT = (0.560, 0.045, 0.062)       # Pierce red as it reads on the shell's own diffuse map
BLUE, AMBER, GREEN = (0.03, 0.16, 0.80), (0.95, 0.50, 0.04), (0.08, 0.85, 0.28)

# name: (sRGB, roughness, metallic)
SWATCHES = {
    "paint": (PAINT, 0.24, 0.10), "red_rack": ((0.50, 0.035, 0.055), 0.34, 0.15), "chrome": ((0.90, 0.91, 0.93), 0.07, 1.0),
    "alu": ((0.78, 0.79, 0.81), 0.34, 0.95), "steel": ((0.62, 0.63, 0.65), 0.30, 1.0), "dark": ((0.20, 0.205, 0.215), 0.42, 0.85),
    "brass": ((0.80, 0.62, 0.30), 0.24, 1.0), "rubber": ((0.075, 0.075, 0.080), 0.86, 0.0), "webbing": ((0.045, 0.046, 0.052), 0.93, 0.0),
    "plastic": ((0.085, 0.088, 0.095), 0.50, 0.0), "fiberglass": ((0.93, 0.70, 0.07), 0.30, 0.0), "rope": ((0.76, 0.72, 0.62), 0.92, 0.0),
    "orange": ((0.96, 0.27, 0.06), 0.48, 0.0), "white": ((0.93, 0.93, 0.91), 0.38, 0.0), "yellow": ((0.93, 0.76, 0.08), 0.40, 0.0),
    "valve_red": ((0.70, 0.05, 0.05), 0.30, 0.10), "cast": ((0.43, 0.42, 0.37), 0.52, 0.85), "gunmetal": ((0.30, 0.31, 0.33), 0.44, 0.9),
    "berry": ((0.74, 0.03, 0.05), 0.16, 0.0), "ribbon": ((0.60, 0.02, 0.05), 0.38, 0.05), "cone_wood": ((0.34, 0.22, 0.14), 0.85, 0.0),
    "twig": ((0.13, 0.22, 0.11), 0.90, 0.0), "cab_grey": ((0.33, 0.35, 0.37), 0.62, 0.0), "blue_tag": ((0.06, 0.18, 0.58), 0.35, 0.0),
    "green_tag": ((0.04, 0.38, 0.20), 0.35, 0.0), "glass": ((0.80, 0.84, 0.88), 0.06, 0.20),
}
HOSES = {"olive": (0.50, 0.46, 0.27), "hivis": (0.73, 0.73, 0.10), "navy": (0.10, 0.15, 0.32), "teal": (0.10, 0.50, 0.44),
         "crimson": (0.60, 0.13, 0.11), "pink": (0.66, 0.33, 0.29), "booster": (0.42, 0.08, 0.075), "yellow": (0.86, 0.80, 0.10)}
HOSE_TILE_M = 1.28


def sheet_hardware():
    s = Sheet("Hardware", 1024, 1024)
    for i, (name, (col, rough, metal)) in enumerate(SWATCHES.items()):
        r = s.slot(name, 128, 128)
        r.bg(col, rough, metal).mottle(0.07 if metal > 0.5 else 0.05, 32, 40 + i)
        sl = np.s_[r.y:r.y + 128, r.x:r.x + 128]
        s.rough[sl] += 0.10 * (noise(128, 128, 8, 90 + i) - 0.5)
        if name == "cone_wood":
            s.rgb[sl] *= (0.7 + 0.6 * noise(128, 128, 10, 7))[..., None]
        if name in ("webbing", "rope"):
            y, x = np.mgrid[0:128, 0:128]
            s.rgb[sl] *= (1 + 0.22 * (((x // 4 + y // 4) % 2) - 0.5))[..., None]
        if name == "ribbon":                              # tartan, like the real bow
            y, x = np.mgrid[0:128, 0:128]
            s.rgb[sl] = np.where(((x % 42 < 5) | (y % 42 < 5))[..., None], np.array([0.12, 0.26, 0.14]), s.rgb[sl])
            s.rgb[sl] = np.where(((x % 42 == 12) | (y % 42 == 12))[..., None], np.array([0.85, 0.72, 0.40]), s.rgb[sl])
    return s


def sheet_steel():
    s = Sheet("Steel", 1024, 1024)
    rng = np.random.default_rng(171)
    g = rng.random((1024, 1)).astype(np.float32)
    g = (g + np.roll(g, 1, 0) * 0.6 + np.roll(g, 2, 0) * 0.3) / 1.9
    f = 0.60 * g + 0.25 * noise(1024, 1024, 128, 2) + 0.15 * rng.random((1024, 1024)).astype(np.float32)
    smear = noise(1024, 1024, 256, 8)
    s.rgb = (0.66 + 0.16 * f)[..., None] * np.array([1.0, 0.995, 0.975], np.float32)
    s.rough, s.metal = 0.24 + 0.14 * f + 0.10 * smear, np.full((1024, 1024), 0.95, np.float32)
    s.height, s.nstrength = f, 0.22
    return s


def sheet_diamond():
    """Alternating +/-45 degree lozenges, 6 x 6 in a 0.20 m tile."""
    s = Sheet("Diamond", 1024, 1024)
    n, m = 1024, 6
    y, x = np.mgrid[0:n, 0:n].astype(np.float32) + 0.5
    c = n / m
    h = np.zeros((n, n), np.float32)
    for i in range(-1, m + 1):
        for j in range(-1, m + 1):
            q = 1 if (i + j) % 2 else -1
            dx, dy = x - (i + 0.5) * c, y - (j + 0.5) * c
            u, v = (dx + q * dy) * 0.7071, (dx - q * dy) * 0.7071
            h = np.maximum(h, np.clip(1.35 * (1 - (u / (c * 0.62)) ** 2 - np.abs(v) / (c * 0.17)), 0, 1))
    g = noise(n, n, 6, 9)
    edge = np.clip(1 - np.abs(h - 0.12) * 7, 0, 1)
    s.rgb = ((0.66 + 0.20 * h - 0.18 * edge + 0.05 * g)[..., None] * np.array([1.0, 1.0, 1.01])).astype(np.float32)
    s.rough, s.metal = 0.40 - 0.22 * h + 0.10 * g, np.full((n, n), 0.92, np.float32)
    s.height, s.nstrength = h, 5.0
    return s


def sheet_hose():
    """One strip per jacket colour: U runs along the hose and repeats every 1.28 m, V across the flat."""
    s = Sheet("Hose", 2048, 1024)
    s.height, s.nstrength = np.zeros((1024, 2048), np.float32), 1.5
    y, x = np.mgrid[0:128, 0:2048].astype(np.float32)
    for i, (name, col) in enumerate(HOSES.items()):
        r = s.slot(name, 2048, 128)
        sl = np.s_[r.y:r.y + 128]
        wear, dirt = noise(128, 2048, 16, 60 + i), noise(128, 2048, 64, 80 + i)
        edge = np.clip(np.abs(y - 63.5) / 63.5, 0, 1) ** 6
        if name == "booster":
            h = 0.25 * np.sin(x * 2 * PI / 8) * 0.3
            s.rough[sl], lum = 0.34 + 0.12 * wear, 0.90 + 0.20 * dirt
        else:
            h = 0.5 + 0.25 * np.sin(x * 2 * PI / 8 + PI * (y // 4 % 2)) + 0.25 * np.sin(y * 2 * PI / 8)
            s.rough[sl], lum = 0.86, (0.72 + 0.20 * h + 0.26 * (wear - 0.5)) * (1 - 0.30 * dirt * (name in ("olive", "hivis", "pink")))
        s.height[sl] = h
        s.rgb[sl] = np.array(col) * (lum * (1 + 0.15 * edge))[..., None] + 0.04 * edge[..., None]
        if name in ("hivis", "olive"):
            for q in (420, 1444):
                r.text("PORTLAND FIRE  E9", q, 64, K, height=30, font=BLACK, alpha=0.38)
    return s


def maltese(r):
    """PF&R cross: gold-leaf arms, black fields, silver centre with the red rose, EST. 1883."""
    W = r.w
    r.bg(PAINT, 0.26, 0.08)
    R = W * 0.415
    c = np.array([W / 2, W / 2])

    def rot(p, k):
        q = k * PI / 2
        return np.array(p) @ np.array([[math.cos(q), math.sin(q)], [-math.sin(q), math.cos(q)]])

    def arm(f, lift=0.0):
        half = [(0.255 * f, -0.40), (0.30 * f, -0.47), (0.60 * f, -0.755 - lift), (0.655 * f, -0.83 - lift), (0.60 * f, -0.905 * (0.5 + 0.5 * f) - lift),
                (0.47 * f, -0.915 * (0.5 + 0.5 * f) - lift), (0.30 * f, -0.985 * (0.45 + 0.55 * f) - lift), (0.13 * f, -1.06 * (0.45 + 0.55 * f) - lift)]
        pts = half + [(0.0, -1.075 * (0.45 + 0.55 * f) - lift)] + [(-x, y) for x, y in half[::-1]]
        return smooth_closed(pts, 5)
    for k in range(4):                                   # folded ribbon between the arms
        q = k * PI / 2 + PI / 4
        u, v = np.array([math.cos(q), math.sin(q)]), np.array([-math.sin(q), math.cos(q)])
        for g, col in ((0.012, K), (0.0, "gold")):
            r.fill(np.array([u * 0.40 + v * (0.175 + g), u * (0.865 + g) + v * (0.175 + g), u * (0.865 + g) - v * (0.175 + g), u * 0.40 - v * (0.175 + g)]) * R + c, col)
        for t in (-0.085, 0.085):
            r.fill(stroke([(u * 0.45 + v * t) * R + c, (u * 0.865 + v * t) * R + c], R * 0.010), K)
    for k in range(4):
        r.fill(rot(arm(1.03), k) * R * 1.012 + c, K)
        r.fill(rot(arm(1.0), k) * R + c, "gold")
        inner = (rot(arm(0.80), k) + rot((0, -0.030), k)) * R + c
        r.fill((inner - inner.mean(0)) * 1.02 + inner.mean(0), (0.10, 0.07, 0.03))
        r.fill(inner, K, 0.28)
    r.fill(circle(*c, R * 0.585), K)
    r.fill(circle(*c, R * 0.570), "gold")
    r.fill(circle(*c, R * 0.445), K)
    r.fill(circle(*c, R * 0.432), (0.72, 0.72, 0.70), 0.30, 0.55)
    silver = noise(W, W, 14, 21)
    yy, xx = np.mgrid[0:W, 0:W]
    disc = np.hypot(xx - c[0], yy - c[1]) < R * 0.430
    sl = np.s_[r.y:r.y + W, r.x:r.x + W]
    r.s.rgb[sl][disc] *= (0.80 + 0.42 * silver[disc])[:, None]

    def put(word, y, h, w=None, bend=0.0, col="gold"):
        r.text(word, c[0], c[1] + y * R, col, height=h * R, width=w * R if w else None, font=SANS,
               warp=(lambda p: np.stack([p[:, 0], p[:, 1] + bend * p[:, 0] ** 2 / R], 1)) if bend else None)
    put("PORTLAND", -0.800, 0.100, 0.72, 0.30)
    put("FIRE", -0.665, 0.105, 0.34, 0.15)
    put("RESCUE", 0.775, 0.115, 0.66, -0.25)
    put("EST. 1883", 0.505, 0.062, 0.46, -0.55, K)
    # Hydrant on the left arm, Star of Life on the right
    hx, hy = c[0] - 0.775 * R, c[1]
    u = R * 0.165
    for p in (rrect(-0.55, 1.15, 0.55, 1.35, 0.05), rrect(-0.38, -0.62, 0.38, 1.20, 0.04), rrect(-0.50, -0.78, 0.50, -0.60, 0.05),
              circle(0, -0.82, 0.36), rrect(-0.62, 0.02, 0.62, 0.42, 0.08), rrect(-0.10, -1.30, 0.10, -1.05, 0.05)):
        r.fill(p * u + (hx, hy), "gold")
    for q in (0, PI / 3, 2 * PI / 3):
        d, n = np.array([math.sin(q), math.cos(q)]), np.array([math.cos(q), -math.sin(q)])
        r.fill(np.array([d + n * 0.30, d - n * 0.30, -d - n * 0.30, -d + n * 0.30]) * R * 0.155 + (c[0] + 0.775 * R, c[1]), "gold")
    r.fill(stroke(np.array([(0.10 * math.sin(t * 9), t) for t in np.linspace(-0.8, 0.8, 24)]) * R * 0.15 + (c[0] + 0.775 * R, c[1]), R * 0.012), K)
    r.fill(stroke(np.array([(0, -0.9), (0, 0.9)]) * R * 0.15 + (c[0] + 0.775 * R, c[1]), R * 0.010), K)
    rose(r, c[0] + R * 0.02, c[1] - R * 0.02, R * 0.40)


def rose(r, cx, cy, R):
    dark, leaf = (0.16, 0.01, 0.02), (0.02, 0.26, 0.15)
    for q, L in ((2.45, 1.05), (0.72, 1.00), (-0.55, 0.92)):
        d, n = np.array([math.cos(q), math.sin(q)]), np.array([-math.sin(q), math.cos(q)])
        pts = [d * 0.25, d * 0.55 + n * 0.28, d * 0.82 + n * 0.20, d * L, d * 0.82 - n * 0.20, d * 0.55 - n * 0.28]
        p = smooth_closed(pts, 6) * R + (cx, cy)
        r.fill((p - p.mean(0)) * 1.07 + p.mean(0), K)
        r.fill(p, leaf, 0.35)
        r.fill(stroke(np.array([d * 0.3, d * L * 0.95]) * R + (cx, cy), R * 0.02), K)
    for ring, (n, rad, size, shade, tw) in enumerate(((7, 0.50, 0.40, 0.82, 0.2), (6, 0.33, 0.34, 1.0, 0.6), (5, 0.18, 0.26, 1.15, 0.1), (3, 0.08, 0.16, 0.92, 0.8))):
        for k in range(n):
            q = 2 * PI * k / n + tw
            d, t = np.array([math.cos(q), math.sin(q)]), np.array([-math.sin(q), math.cos(q)])
            c0 = d * rad
            pts = [c0 + d * size * 0.62 + t * size * 0.35, c0 + d * size * 0.72 - t * size * 0.15, c0 + d * size * 0.30 - t * size * 0.85,
                   c0 - d * size * 0.45 - t * size * 0.55, c0 - d * size * 0.55 + t * size * 0.45, c0 + d * size * 0.20 + t * size * 0.90]
            p = smooth_closed(pts, 6) * R + (cx, cy)
            r.fill((p - p.mean(0)) * 1.06 + p.mean(0), dark)
            r.fill(p, np.array([0.66, 0.035, 0.065]) * shade * (1 + 0.10 * math.sin(3.1 * k + ring)), 0.30)
    r.fill(stroke([(cx + R * 0.13 * (1 - i / 22) * math.cos(i * 0.55), cy + R * 0.13 * (1 - i / 22) * math.sin(i * 0.55)) for i in range(20)], R * 0.018), dark)


# Mustang crest, traced from the crew-door photo on a 650 x 1050 grid
CREST_OUT = [(55, 180), (70, 112), (140, 66), (312, 38), (480, 66), (556, 112), (572, 180), (578, 420), (570, 610), (540, 760), (470, 872), (400, 940), (330, 990),
             (255, 940), (175, 872), (100, 760), (66, 610), (55, 400)]
CREST_IN = [(92, 320), (120, 286), (215, 256), (312, 246), (420, 256), (512, 286), (542, 320), (548, 450), (542, 620), (512, 750), (445, 858), (330, 966),
            (205, 858), (130, 750), (98, 620), (88, 450)]
HORSE = [
    [(506, 292), (484, 322), (466, 352), (440, 376), (414, 410), (407, 450), (418, 490), (446, 497), (476, 510), (492, 530), (499, 500), (514, 455), (516, 410), (509, 376), (512, 335)],
    [(424, 505), (455, 511), (478, 528), (492, 554), (494, 570), (470, 577), (453, 572), (455, 555), (440, 540), (428, 522)],
    [(440, 594), (462, 580), (490, 576), (502, 592), (498, 615), (485, 632), (480, 612), (470, 606), (462, 632), (445, 624)],
    [(303, 291), (340, 270), (400, 262), (450, 272), (495, 299), (478, 318), (440, 308), (416, 293), (380, 281), (340, 283)],
    [(205, 385), (250, 338), (300, 303), (360, 289), (408, 298), (432, 312), (380, 318), (330, 338), (290, 343), (250, 358)],
    [(143, 582), (168, 500), (203, 425), (250, 383), (312, 363), (275, 400), (252, 435), (215, 452), (185, 502)],
    [(170, 800), (140, 740), (131, 680), (150, 610), (188, 540), (224, 482), (250, 452), (243, 510), (236, 560), (232, 606), (205, 592), (171, 640), (151, 690), (152, 740)],
    [(181, 822), (190, 760), (177, 700), (190, 650), (235, 634), (246, 680), (276, 712), (241, 714), (223, 740), (215, 792), (207, 742), (196, 742)],
    [(470, 325), (400, 322), (330, 349), (276, 420), (250, 500), (247, 590), (269, 670), (320, 736), (388, 774), (424, 820), (438, 902), (476, 842), (483, 782), (450, 736),
     (390, 720), (330, 689), (286, 620), (267, 540), (275, 460), (310, 396), (370, 350), (436, 344)],
    [(442, 361), (380, 364), (325, 394), (290, 450), (280, 540), (300, 620), (345, 680), (408, 709), (370, 650), (341, 580), (332, 500), (350, 440), (395, 395)],
    [(404, 407), (370, 430), (349, 480), (350, 550), (380, 622), (445, 720), (437, 670), (411, 610), (389, 550), (380, 490), (390, 440)],
    [(235, 902), (221, 850), (250, 800), (247, 760), (290, 738), (348, 768), (300, 790), (280, 830), (270, 892), (262, 842), (241, 842)],
    [(309, 942), (301, 850), (325, 810), (351, 794), (346, 840), (326, 880)],
    [(364, 917), (386, 870), (366, 830), (368, 795), (400, 800), (413, 840), (400, 880)],
]
HORSE_EYE = [(491, 410), (500, 420), (499, 448), (489, 462), (485, 438)]


def crest(r, cx, cy, h):
    k = h / 952.0

    def at(p, n=6):
        return (smooth_closed(p, n) - (315, 514)) * k + (cx, cy)
    r.fill(at(CREST_OUT), K, 0.30)
    r.fill(at(CREST_IN), WH, 0.30)
    for p in HORSE:
        r.fill(at(p), K, 0.30)
    r.fill(at(HORSE_EYE), WH)
    r.text("ENGINE NINE", cx - 1 * k, cy + (160 - 514) * k, WH, height=112 * k, width=436 * k, font=COND,
           warp=lambda p: np.stack([p[:, 0], p[:, 1] + 0.00058 / k * p[:, 0] ** 2], 1))


def oval_badge(r, word, field=K, ink=(0.86, 0.87, 0.88), rim=(0.82, 0.83, 0.85)):
    w, h = r.w, r.h
    r.bg(PAINT, 0.26, 0.08)
    r.fill(circle(w / 2, h / 2, w * 0.49, 96, h * 0.48), rim, 0.12, 1.0)
    r.fill(circle(w / 2, h / 2, w * 0.455, 96, h * 0.395), field, 0.25, 0.0)
    r.text(word, w / 2, h / 2, ink, height=h * 0.42, width=w * 0.66, font=SCRIPT, rough=0.15, metal=0.9)


def sheet_emblems():
    s = Sheet("Emblems", 2048, 2048)
    maltese(s.slot("maltese", 1024, 1024))
    # Crew door panel: crest toward the cab, gold leaf toward the pump. 1024 x 530 px over 1.00 x 0.518 m
    for side in ("crew_L", "crew_R"):
        if side == "crew_R":                     # second shelf beside the cross
            r = s.regions[side] = Region(s, 1024, 512, 1024, 512)
        else:
            r = s.slot(side, 1024, 512)
        r.bg(PAINT, 0.24, 0.10).mottle(0.03, 128, 5)
        m = 1 if side == "crew_L" else -1
        crest(r, 512 - m * 300, 262, 440)
        tx = 512 + m * 185
        r.text("PORTLAND", tx, 190, "gold", height=92, width=520, font=SERIF, track=0.02, shade=(5, 6, K),
               warp=lambda p: np.stack([p[:, 0], p[:, 1] + 0.00095 * p[:, 0] ** 2], 1))
        r.text("FIRE & RESCUE", tx, 335, "gold", height=70, width=520, font=SERIF, track=0.02, shade=(4, 5, K))
        bx = 512 - m * 300 + m * 180
        r.fill(rrect(bx - 62, 452, bx + 62, 490, 6), K, 0.3)
        r.text("TAK-4", bx, 471, (0.80, 0.10, 0.10), height=24, width=100, font=BLACK)
    r = s.slot("paramedic", 2048, 256)           # 1.20 x 0.15 m inside the white belt stripe
    r.bg((0.90, 0.90, 0.88), 0.34)
    r.text("PARAMEDIC", 1024, 130, (0.66, 0.03, 0.06), height=168, width=1720, font=SERIF, track=0.05, shade=(5, 4, (0.10, 0.02, 0.02)), rough=0.3)
    r = s.slot("cone", 1024, 512)                # traffic cone unrolled, tip at the top
    r.bg((0.97, 0.26, 0.05), 0.46).mottle(0.05, 64, 12)
    for y0, y1 in ((72, 196), (250, 320)):
        r.fill(np.array([(-5, y0), (1030, y0), (1030, y1), (-5, y1)], float), (0.90, 0.90, 0.88), 0.30, 0.10)
    for x in (256, 768):                         # stencil bridges cut through the letters
        r.text("E9", x, 408, K, height=84, width=150, font=BLACK)
        for bx in (x - 46, x + 42):
            r.fill(np.array([(bx - 4, 350), (bx + 4, 350), (bx + 4, 462), (bx - 4, 462)], float), (0.97, 0.26, 0.05), 0.46)
    r = s.slot("engine9", 1024, 224)
    r.bg((0.55, 0.030, 0.055), 0.26, 0.08)
    r.fill(stroke(rrect(10, 10, 1014, 214, 12), 4, True), (0.30, 0.01, 0.02))
    r.text("ENGINE  9", 508, 112, "gold", height=124, width=900, font=SERIF, track=0.03, shade=(8, 8, K))
    r.fill(np.array([(510, 0), (514, 0), (514, 224), (510, 224)], float), (0.12, 0.01, 0.02))
    r = s.slot("portland", 1024, 192)
    r.bg(PAINT, 0.24, 0.10)
    r.text("PORTLAND", 512, 100, "gold", height=112, width=900, font=SERIF, track=0.06, shade=(6, 7, K),
           warp=lambda p: np.stack([p[:, 0], p[:, 1] + 0.00012 * p[:, 0] ** 2], 1))
    oval_badge(s.slot("pierce", 512, 192), "Pierce")
    oval_badge(s.slot("enforcer", 512, 160), "Enforcer")
    r = s.regions["hubcap"] = Region(s, 1024, 1504, 256, 256)       # free corner under the nameplate
    r.bg((0.80, 0.81, 0.82), 0.25, 0.8)
    r.fill(circle(128, 128, 92, 64, 40), (0.70, 0.05, 0.07), 0.3, 0.0)
    r.fill(circle(128, 128, 82, 64, 32), (0.92, 0.92, 0.92), 0.3, 0.0)
    r.text("Pierce", 128, 128, (0.70, 0.05, 0.07), height=38, width=130, font=SCRIPT)
    return s


def gauge(r, vmax, step, minor, lines, tag=None, needle=0.0):
    """White-faced Pierce pressure gauge. `needle`: reading shown."""
    W, c = r.w, r.w / 2
    R = W * 0.485
    r.bg((0.80, 0.81, 0.82), 0.12, 1.0)
    r.fill(circle(c, c, R), (0.88, 0.89, 0.90), 0.10, 1.0)
    r.fill(circle(c, c, R * 0.86), (0.25, 0.25, 0.26), 0.3, 0.5)
    r.fill(circle(c, c, R * 0.83), WH, 0.22, 0.0)

    def pol(v, q):
        t = math.radians(225 - 270 * v / vmax)
        return np.array([c + R * q * math.cos(t), c - R * q * math.sin(t)])
    for i in range(int(round(vmax / minor)) + 1):
        v = i * minor
        big = abs(v / step - round(v / step)) < 1e-6
        r.fill(stroke([pol(v, 0.70 if big else 0.74), pol(v, 0.80)], R * (0.022 if big else 0.010)), (0.75, 0.05, 0.05) if not big else K)
    r.fill(stroke([pol(v, 0.735) for v in np.linspace(0, vmax, 50)], R * 0.008), (0.75, 0.05, 0.05))
    for i in range(int(round(vmax / step)) + 1):
        x, y = pol(i * step, 0.54)
        r.text(str(int(i * step)), x, y, K, height=R * (0.13 if vmax > 500 else 0.15), font=NARROW)
    for word, dy, h, col in lines:
        r.text(word, c, c + dy * R, col, height=h * R, font=NARROW if col is K else SCRIPT)
    a, b = pol(needle, 0.66), pol(needle, -0.18)
    r.fill(stroke([b, a], R * 0.045), K, 0.4)
    r.fill(circle(c, c, R * 0.09), K, 0.3)
    r.fill(circle(c, c, R * 0.04), (0.6, 0.6, 0.6), 0.2, 1.0)


def lens(r, col, glow):
    """Whelen Super-LED lens: moulded optics grid behind a tinted dome."""
    w, h = r.w, r.h
    r.bg((0.80, 0.81, 0.83), 0.10, 1.0)
    r.fill(rrect(5, 5, w - 5, h - 5, 34), np.array(col) * 0.30, 0.10, 0.0, np.array(col) * glow * 0.2)
    nx, ny = 8, 5
    for i in range(nx):
        for j in range(ny):
            x, y = w * (0.105 + 0.79 * i / (nx - 1)), h * (0.16 + 0.68 * j / (ny - 1))
            r.fill(circle(x, y, 13, 20), np.array(col) * 0.85, 0.08, 0.0, np.array(col) * glow)
            r.fill(circle(x - 3, y - 3, 4.5, 12), np.clip(np.array(col) * 1.1 + 0.22, 0, 1), 0.06, 0.0, np.array(col) * glow * 1.5)


def sheet_decals():
    s = Sheet("Decals", 2048, 1024, emissive=True)
    gauge(s.slot("g_intake", 384, 384), 600, 100, 20, [("PUMP INTAKE", 0.20, 0.085, K), ("-30\"", 0.36, 0.07, K), ("Pierce", 0.60, 0.12, (0.72, 0.05, 0.07))], needle=42)
    gauge(s.slot("g_disch", 384, 384), 600, 100, 20, [("PUMP DISCHARGE", 0.20, 0.085, K), ("psi", 0.36, 0.07, K), ("Pierce", 0.60, 0.12, (0.72, 0.05, 0.07))], needle=0)
    r = s.slot("q2b", 384, 384)                   # Federal Q2B grille: perforated face, slotted rim, script F
    r.bg((0.86, 0.87, 0.89), 0.10, 1.0)
    for i in range(40):
        for j in range(40):
            x, y = 9 + i * 9.4 + (j % 2) * 4.7, 9 + j * 9.4
            if 69 < math.hypot(x - 192, y - 192) < 171:
                r.fill(circle(x, y, 3.2, 10), K, 0.8, 0.0)
    r.fill(circle(192, 192, 66), K, 0.5)
    r.fill(circle(192, 192, 61), (0.84, 0.85, 0.87), 0.14, 1.0)
    for i in range(16):
        q = 2 * PI * i / 16
        r.fill(stroke([(192 + 48 * math.cos(q), 192 + 48 * math.sin(q)), (192 + 57 * math.cos(q), 192 + 57 * math.sin(q))], 5), K)
    r.text("F", 192, 192, K, height=56, font=SERIF)
    for name, col, glow in (("lens_red", (0.85, 0.02, 0.04), 0.16), ("lens_blue", (0.02, 0.13, 0.92), 0.20), ("lens_amber", (0.95, 0.45, 0.02), 0.10)):
        lens(s.slot(name, 256, 256), col, glow)
    r = s.slot("water_level", 128, 384)
    r.bg((0.03, 0.28, 0.52), 0.3)
    r.text("Water", 64, 32, WH, height=22, font=SANS)
    r.text("Level", 64, 62, WH, height=22, font=SANS)
    for i, (word, col) in enumerate((("Full", GREEN), ("3/4", AMBER), ("1/2", AMBER), ("1/4", AMBER), ("Refill", (0.95, 0.06, 0.04)))):
        y = 112 + i * 58
        r.fill(rrect(6, y - 15, 62, y + 15, 4), K)
        r.text(word, 34, y, WH, height=14)
        r.fill(circle(90, y, 15), (0.10, 0.10, 0.10))
        r.fill(circle(90, y, 12), col, 0.15, 0.0, np.array(col) * (1.0 if i < 4 else 0.25))
        r.fill(stroke([(112, y - 14), (118, y), (112, y + 14)], 3), WH)
    for name in ("g_red", "g_green"):
        gauge(s.slot(name, 256, 256), 400, 100, 20, [("psi", 0.30, 0.10, K), ("Pierce", 0.60, 0.15, (0.72, 0.05, 0.07))], needle=0)
    r = s.slot("headlamp", 256, 256)
    r.bg((0.76, 0.78, 0.80), 0.10, 0.9)
    for i in range(0, 256, 16):
        r.fill(np.array([(i, 0), (i + 7, 0), (i + 7, 256), (i, 256)], float), (0.90, 0.92, 0.94), 0.05, 0.4, (0.10, 0.10, 0.09))
    r = s.slot("projector", 256, 256)
    r.bg((0.62, 0.64, 0.66), 0.10, 0.9)
    for q, col in ((100, (0.90, 0.91, 0.92)), (80, (0.10, 0.11, 0.13)), (68, (0.55, 0.62, 0.70)), (30, (0.85, 0.90, 0.95))):
        r.fill(circle(128, 128, q), col, 0.05, 0.5, (0.08, 0.08, 0.08) if q == 30 else None)
    r = s.slot("danger", 256, 256)                # powered equipment rack controls
    r.bg((0.24, 0.22, 0.20), 0.4)
    r.fill(rrect(10, 10, 130, 172, 4), (0.90, 0.90, 0.88))
    r.fill(rrect(10, 10, 130, 44, 4), (0.78, 0.05, 0.05))
    r.text("DANGER", 70, 28, WH, height=18, width=100)
    for i in range(8):
        r.fill(np.array([(20, 56 + i * 14), (120 - 13 * (i % 3), 56 + i * 14), (120 - 13 * (i % 3), 61 + i * 14), (20, 61 + i * 14)], float), K)
    r.fill(circle(212, 44, 13), GREEN, 0.2, 0.0, np.array(GREEN) * 0.9)
    for y in (48, 120):
        r.fill(circle(168, y, 17), K, 0.5)
        r.fill(stroke([(168, y), (150, y - 22)], 7), (0.7, 0.7, 0.7), 0.2, 1.0)
    r.text("MASTER", 176, 82, WH, height=13)
    r.text("LIFT", 212, 120, WH, height=15)
    r.text("POWERED", 128, 204, WH, height=22, width=190)
    r.text("EQUIPMENT RACK", 128, 234, WH, height=22, width=226)
    r = s.slot("foam", 256, 256)
    r.bg((0.66, 0.05, 0.08), 0.3)
    r.fill(rrect(6, 6, 250, 40, 4), WH)
    r.text("CLASS A SILV-EX", 128, 23, K, height=18, width=220, font=NARROW)
    r.fill(rrect(40, 96, 156, 158, 6), (0.10, 0.01, 0.01), 0.1)
    r.text("0.3", 100, 127, (1.0, 0.16, 0.10), height=42, font=COND, emit=(1.0, 0.10, 0.05))
    for x, y, col in ((206, 84, (0.75, 0.75, 0.75)), (206, 150, AMBER), (64, 196, (0.8, 0.8, 0.8)), (206, 204, (0.8, 0.8, 0.8)), (36, 66, GREEN)):
        r.fill(rrect(x - 17, y - 17, x + 17, y + 17, 5), col, 0.4)
    r.text("Pierce", 120, 230, WH, height=24, font=SCRIPT)
    r = s.slot("governor", 192, 256)
    r.bg((0.05, 0.10, 0.22), 0.35)
    r.text("PUMPBOSS", 96, 18, WH, height=15)
    r.fill(rrect(44, 34, 148, 76, 4), (0.12, 0.01, 0.01), 0.1)
    r.text("0700", 96, 55, (1.0, 0.15, 0.1), height=27, font=COND, emit=(1.0, 0.10, 0.05))
    for i in range(5):
        r.fill(rrect(34 + i * 26, 92, 46 + i * 26, 132, 2), (0.75, 0.78, 0.80))
    r.fill(rrect(44, 146, 148, 180, 4), (0.12, 0.01, 0.01), 0.1)
    r.text("000", 96, 163, (1.0, 0.15, 0.1), height=23, font=COND, emit=(1.0, 0.10, 0.05))
    r.fill(circle(96, 220, 26), (0.02, 0.02, 0.02), 0.5)
    r.fill(circle(96, 220, 11), (0.85, 0.1, 0.08))
    for x, y, col in ((18, 52, (0.5, 0.75, 0.9)), (174, 52, (0.9, 0.5, 0.5)), (20, 200, (0.5, 0.75, 0.9)), (172, 200, (0.5, 0.9, 0.6))):
        r.fill(rrect(x - 12, y - 10, x + 12, y + 10, 4), col)
    r = s.slot("bhl", 192, 256)
    r.bg((0.70, 0.705, 0.69), 0.32, 0.9)
    r.fill(rrect(4, 4, 188, 50, 3), WH)
    r.text("BHL PRESSURES", 96, 18, K, height=14, font=NARROW)
    r.text("FOG NOZZLE", 96, 38, K, height=14, font=NARROW)
    for i, (a, b) in enumerate(((150, 110), (200, 125), (250, 140), (300, 150), (400, 160), (500, 175))):
        r.fill(rrect(4, 62 + i * 32, 188, 86 + i * 32, 2), WH)
        r.text(f"{a}'", 34, 74 + i * 32, K, height=14)
        r.text(f"{b}psi", 142, 74 + i * 32, K, height=14)
    r = s.slot("warning", 160, 192)
    r.bg(WH, 0.35)
    r.fill(np.array([(0, 0), (160, 0), (160, 30), (0, 30)], float), (0.95, 0.42, 0.05))
    r.text("WARNING", 84, 16, K, height=16)
    r.fill(stroke(rrect(14, 42, 62, 92, 4), 4, True), K)
    r.fill(stroke([(24, 84), (40, 58), (54, 78)], 6), K)
    for i in range(8):
        r.fill(np.array([(74 if i < 4 else 12, 46 + i * 17), (148 - 11 * (i % 3), 46 + i * 17), (148 - 11 * (i % 3), 52 + i * 17), (74 if i < 4 else 12, 52 + i * 17)], float), K)
    r = s.slot("shore", 192, 160)
    r.bg((0.62, 0.63, 0.64), 0.35, 0.9)
    r.fill(rrect(10, 8, 182, 50, 5), K)
    r.text("KUSSMAUL", 96, 20, WH, height=14)
    r.text("AUTO EJECT 120V", 96, 38, WH, height=12, font=NARROW)
    r.fill(circle(166, 76, 11), GREEN, 0.2, 0.0, np.array(GREEN) * 1.0)
    r = s.slot("waterous", 256, 128)
    r.bg((0.62, 0.05, 0.05), 0.3)
    r.text("WATEROUS", 128, 24, WH, height=24, width=200)
    for i in range(5):
        for x in (20, 138):
            r.fill(np.array([(x, 50 + i * 14), (x + 98, 50 + i * 14), (x + 98, 58 + i * 14), (x, 58 + i * 14)], float), (0.30, 0.02, 0.02))
    r = s.slot("primer", 192, 160)
    r.bg((0.66, 0.60, 0.44), 0.35, 0.7)
    r.text("PRIMER", 96, 22, K, height=17)
    r.text("FIRE PUMP", 96, 46, K, height=17)
    r.fill(circle(96, 104, 22), K, 0.5)
    r.text("PUSH", 160, 92, K, height=12)
    r.text("TO PRIME", 156, 116, K, height=11)
    for n in ("24", "14"):
        r = s.slot("tip" + n, 128, 128)
        r.bg((0.88, 0.88, 0.87), 0.4, 0.1)
        r.text(n, 64, 64, K, height=78, width=100, font=SANS)
    r = s.slot("a171", 256, 128)
    r.bg((0.70, 0.70, 0.69), 0.30, 0.95)
    r.text("A171", 128, 64, WH, height=70, width=220, font=SERIF, shade=(3, 3, (0.15, 0.15, 0.15)))
    r = s.slot("pull", 192, 96)
    r.bg((0.66, 0.66, 0.63), 0.7)
    r.text("PULL", 96, 48, K, height=52, width=160, font=NARROW)
    r = s.slot("e9", 256, 160)
    r.bg((0.075, 0.075, 0.080), 0.88)
    r.text("E9", 128, 80, (0.82, 0.82, 0.78), height=104, font=BLACK, rough=0.7)
    for x in (88, 172):
        r.fill(np.array([(x - 4, 0), (x + 4, 0), (x + 4, 160), (x - 4, 160)], float), (0.075, 0.075, 0.080))
    r = s.slot("duo", 256, 64)
    r.bg((0.74, 0.08, 0.08), 0.35)
    r.text("DUO-SAFETY", 128, 32, WH, height=32, width=220, font=NARROW)
    for n, col in (("tag_red", (0.70, 0.05, 0.07)), ("tag_blue", (0.06, 0.18, 0.58)), ("tag_green", (0.04, 0.38, 0.20)), ("tag_grey", (0.42, 0.43, 0.44))):
        r = s.slot(n, 128, 64)
        r.bg((0.74, 0.745, 0.75), 0.25, 0.95)
        r.fill(circle(64, 32, 60, 40, 27), col, 0.3, 0.0)
        r.fill(circle(64, 32, 52, 40, 20), WH, 0.3, 0.0)
        for y in (27, 37):
            r.fill(np.array([(30, y - 3), (98, y - 3), (98, y + 2), (30, y + 2)], float), col)
    return s


def rocker_panel(r, labels, lamps):
    w, h = r.w, r.h
    r.bg((0.33, 0.35, 0.37), 0.62)
    r.fill(rrect(4, 4, w - 4, h - 4, 22), (0.090, 0.085, 0.085), 0.55)
    for x, y in ((40, 44), (w - 40, 44), (40, h - 44), (w - 40, h - 44)):
        r.fill(circle(x, y, 17), (0.50, 0.44, 0.42), 0.3, 0.9)
        r.fill(circle(x, y, 7, 6), K)
    r.fill(rrect(84, h - 92, w - 84, h - 10, 8), (0.045, 0.055, 0.085), 0.4)
    for i, (word, (col, on)) in enumerate(zip(labels, lamps)):
        x = 142 + i * (w - 284) / 5
        r.fill(rrect(x - 62, 18, x + 62, h - 104, 24), (0.065, 0.065, 0.068), 0.5)
        r.fill(rrect(x - 44, 34, x + 44, h - 120, 14), (0.030, 0.030, 0.032), 0.6)
        r.fill(rrect(x - 40, 62, x + 40, h - 124, 10), (0.135, 0.135, 0.14), 0.48)
        r.fill(rrect(x - 27, 76, x + 27, 112, 3), np.array(col) * (1.0 if on else 0.55), 0.15, 0.0, np.array(col) * (1.3 if on else 0.18))
        r.fill(rrect(x - 27, h - 176, x + 27, h - 134, 3), (0.085, 0.085, 0.088), 0.4)
        lines = word.split("|")
        for k, t in enumerate(lines):
            r.text(t, x, h - 51 + (k - (len(lines) - 1) / 2) * 24, WH, height=15, width=132 if len(t) > 8 else None, font=UI, emit=(0.18, 0.18, 0.18))


def dial(r, cap, vmax, step, minor, sweep, fmt=str, sub=""):
    """Black-faced cab gauge without a needle: engine9_cab_upgrade.gd turns real ones in front of it."""
    c, R = r.w / 2, r.w * 0.49
    r.bg((0.045, 0.047, 0.052), 0.5)
    r.fill(circle(c, c, R), (0.030, 0.032, 0.036), 0.42)

    def pol(v, q):
        t = math.radians(sweep - 2 * sweep * v / vmax)          # + is counter-clockwise from 12 o'clock
        return np.array([c - R * q * math.sin(t), c - R * q * math.cos(t)])
    for i in range(int(round(vmax / minor)) + 1):
        v = i * minor
        big = abs(v / step - round(v / step)) < 1e-6
        r.fill(stroke([pol(v, 0.78 if big else 0.84), pol(v, 0.94)], R * (0.030 if big else 0.014)), WH, emit=(0.30, 0.30, 0.30))
    for i in range(int(round(vmax / step)) + 1):
        r.text(fmt(i * step), *pol(i * step, 0.60), WH, height=R * 0.15, font=SANS, emit=(0.35, 0.35, 0.35))
    r.text(cap, c, c + R * 0.62, WH, height=R * 0.13, font=UI, emit=(0.35, 0.35, 0.35))
    if sub:
        r.text(sub, c, c + R * 0.38, WH, height=R * 0.10, font=UI, emit=(0.25, 0.25, 0.25))


def sheet_cab():
    s = Sheet("Cab", 2048, 2048, emissive=True)
    g, rd = (0.10, 0.80, 0.34), (1.0, 0.07, 0.12)
    rocker_panel(s.slot("rockers_a", 1024, 352), ["EMERGENCY|MASTER", "LOAD|MANAGER", "PERIMETER|LIGHTS", "SIREN|BRAKE", "FOG|LIGHTS", "EMERGENCY|LIGHT|DIMMER"],
                 [(g, 0), ((0.66, 1.0, 0.86), 1), ((0.76, 1.0, 0.70), 1), (rd, 1), (g, 0), (g, 0)])
    rocker_panel(s.slot("rockers_b", 1024, 352), ["DRIVER|ALLEY|LIGHTS", "DRIVER|SCENE|LIGHTS", "FRONT|SCENE|LIGHTS", "REAR|SCENE|LIGHTS", "OFFICER|SCENE|LIGHTS", "OFFICER|ALLEY|LIGHTS"],
                 [(rd, 0), (rd, 0), ((1.0, 0.25, 0.08), 1), ((1.0, 0.25, 0.08), 1), (g, 0), (g, 0)])
    r = s.slot("czone", 1024, 768)                 # Pierce Command Zone display with its soft keys
    r.bg((0.20, 0.21, 0.23), 0.55)
    r.fill(rrect(8, 8, 1016, 760, 40), (0.25, 0.265, 0.285), 0.55)
    r.fill(circle(512, 50, 92, 64, 32), (0.80, 0.80, 0.80), 0.2, 0.9)
    r.fill(circle(512, 50, 84, 64, 26), (0.72, 0.05, 0.07), 0.3)
    r.text("Pierce", 512, 51, WH, height=34, font=SCRIPT)
    scr = (0.02, 0.05, 0.11)
    r.fill(rrect(108, 92, 916, 640, 8), (0.01, 0.01, 0.01), 0.15)
    r.fill(rrect(120, 104, 904, 628, 4), scr, 0.08, 0.0, (0.010, 0.030, 0.075))
    lit = (0.75, 0.78, 0.82)
    r.text("ENGINE 9   A171", 236, 128, WH, height=17, font=UI, emit=lit)
    r.text("43 F", 850, 128, WH, height=17, font=UI, emit=lit)
    r.text("GROUND SPEED", 226, 178, WH, height=16, font=UI, emit=lit)
    r.text("0 MPH", 210, 222, WH, height=26, font=UI, emit=lit)
    cx, cy = 480, 356
    r.fill(circle(cx, cy, 196), (0.55, 0.57, 0.60), 0.1, 0.0, (0.28, 0.29, 0.31))
    r.fill(circle(cx, cy, 184), (0.03, 0.04, 0.06), 0.1, 0.0, (0.01, 0.012, 0.02))
    for q0, q1, full in ((196, 104, 0.90), (-16, 76, 0.55)):            # fuel left, DEF right
        for col, e, a, b in (((0.20, 0.22, 0.24), 0.06, q0, q1), ((0.36, 0.86, 0.10), 0.85, q0, q0 + (q1 - q0) * full)):
            q = np.radians(np.linspace(a, b, 24))
            ring = np.concatenate([np.stack([cx + 172 * np.cos(q), cy - 172 * np.sin(q)], 1), np.stack([cx + 124 * np.cos(q), cy - 124 * np.sin(q)], 1)[::-1]])
            r.fill(ring, col, 0.1, 0.0, np.array(col) * e)
    for word, x, y in (("E", cx - 142, cy + 76), ("1/2", cx - 142, cy - 54), ("F", cx - 52, cy - 142), ("E", cx + 142, cy + 76), ("1/2", cx + 142, cy - 54), ("F", cx + 52, cy - 142)):
        r.text(word, x, y, WH, height=20, font=UI, emit=lit)
    r.fill(circle(cx, cy, 108), (0.85, 0.86, 0.88), 0.1, 0.0, (0.45, 0.46, 0.48))
    r.fill(circle(cx, cy, 98), (0.02, 0.03, 0.05), 0.1, 0.0, (0.01, 0.01, 0.02))
    r.fill(stroke([(cx, cy - 50), (cx + 46, cy + 32), (cx - 46, cy + 32)], 6, True), WH, emit=lit)
    r.fill(rrect(cx - 88, cy + 112, cx + 88, cy + 172, 10), (0.02, 0.03, 0.05), 0.1, 0.0, (0.01, 0.01, 0.02))
    r.fill(stroke(rrect(cx - 88, cy + 112, cx + 88, cy + 172, 10), 4, True), WH, emit=lit)
    r.fill(stroke(rrect(720, 160, 890, 540, 6), 4, True), WH, emit=lit)                       # truck plan view
    r.fill(rrect(758, 180, 852, 520, 14), (0.30, 0.34, 0.40), 0.1, 0.0, (0.12, 0.14, 0.17))
    r.fill(rrect(770, 372, 840, 500, 4), (0.55, 0.72, 0.90), 0.1, 0.0, (0.28, 0.40, 0.55))
    for x in (776, 818):
        for y in (214, 262, 310):
            r.fill(rrect(x, y, x + 18, y + 22, 2), rd if y == 214 else (0.25, 0.10, 0.10), 0.1, 0.0, (0.6, 0.03, 0.03) if y == 214 else None)
    r.fill(np.array([(120, 574), (904, 574), (904, 628), (120, 628)], float), (0.05, 0.16, 0.30), 0.1, 0.0, (0.02, 0.09, 0.20))
    for i, word in enumerate(("HOME", "INFO", "PIERCE", "SETUP", "BRT")):
        r.text(word, 198 + i * 157, 602, WH, height=16, font=UI, emit=lit)
        r.fill(rrect(160 + i * 148, 664, 268 + i * 148, 736, 10), (0.09, 0.09, 0.10), 0.5)
        r.text("|" if i != 2 else "+", 214 + i * 148, 700, WH, height=24, font=UI)
    dial(s.slot("mph", 512, 512), "MPH", 70, 10, 2, 135)
    dial(s.slot("rpm", 512, 512), "RPM", 2500, 500, 100, 135, lambda v: str(int(v // 100)), "x100")
    r = s.slot("allison", 352, 640)
    r.bg((0.10, 0.10, 0.105), 0.55)
    r.fill(stroke(rrect(8, 8, 344, 632, 18), 5, True), (0.22, 0.22, 0.23))
    r.text("Allison", 176, 38, WH, height=32, font=SANS)
    r.text("Transmission", 176, 72, WH, height=18, font=SANS)
    r.fill(rrect(86, 96, 266, 196, 8), (0.01, 0.03, 0.02), 0.1)
    for x in (134, 218):
        r.text("N", x, 146, (0.15, 1.0, 0.45), height=62, font=COND, emit=(0.12, 1.0, 0.40))
    r.text("SELECT", 44, 146, WH, height=11, font=UI)
    r.text("MONITOR", 308, 146, WH, height=11, width=64, font=UI)
    for i, (a, b) in enumerate((("R", "MODE"), ("N", "UP"), ("D", "DN"))):
        for x, word in ((92, a), (260, b)):
            y = 268 + i * 132
            r.fill(rrect(x - 66, y - 50, x + 66, y + 50, 12), (0.045, 0.045, 0.048), 0.5)
            r.fill(rrect(x - 58, y - 43, x + 58, y + 43, 10), (0.17, 0.17, 0.175), 0.45)
            if word in ("UP", "DN"):
                d = -1 if word == "UP" else 1
                r.fill(stroke([(x - 24, y - 12 * d), (x, y + 18 * d), (x + 24, y - 12 * d)], 7, True), WH, emit=(0.3, 0.3, 0.3))
            else:
                r.text(word, x, y, WH, height=46 if len(word) == 1 else 22, font=SANS, emit=(0.3, 0.3, 0.3))
    dial(s.slot("air", 288, 288), "AIR PSI", 150, 30, 15, 130)
    dial(s.slot("water", 288, 288), "GAL", 500, 100, 50, 130)
    r = s.slot("odo", 320, 192)
    o = (1.0, 0.42, 0.03)
    r.bg((0.05, 0.05, 0.055), 0.5)
    r.fill(rrect(10, 10, 310, 182, 6), o, 0.15, 0.0, np.array(o) * 0.95)
    for word, x, y in (("43°F", 70, 52), ("55159", 236, 52), ("MILES", 236, 88), ("TRIP 009.0", 160, 146)):
        r.text(word, x, y, (0.20, 0.07, 0.01), height=27, font=COND, emit=(0.03, 0.01, 0.0))
    return s


def sheet_pine():
    """Alpha-cut Douglas fir sprigs, stem at the bottom of each cell."""
    s = Sheet("Pine", 1024, 1024)
    s.alpha = np.zeros((1024, 1024), np.float32)
    s.rgb[:] = (0.13, 0.21, 0.11)
    s.rough[:] = 0.72
    rng = np.random.default_rng(1225)
    for c in range(4):
        r = s.slot(f"sprig{c}", 256, 1024)
        frost = 0.10 + 0.12 * (c % 2)

        def needles(x0, y0, x1, y1, L, n):
            d = np.array([x1 - x0, y1 - y0])
            d = d / np.hypot(*d)
            for k in range(n):
                t = k / n
                p = np.array([x0 + (x1 - x0) * t, y0 + (y1 - y0) * t])
                for side in (-1, 1):
                    q = side * math.radians(rng.uniform(34, 62))
                    e = np.array([d[0] * math.cos(q) - d[1] * math.sin(q), d[0] * math.sin(q) + d[1] * math.cos(q)])
                    ln = L * (1 - 0.55 * t ** 2) * rng.uniform(0.8, 1.15)
                    tip = p + e * ln
                    nrm = np.array([-e[1], e[0]]) * 3.3
                    quad = np.array([p + nrm, p + e * ln * 0.7 + nrm * 0.8, tip, p + e * ln * 0.7 - nrm * 0.8, p - nrm])
                    shade = rng.uniform(0.62, 1.25)
                    col = np.array([0.20, 0.36, 0.17]) * shade + frost * rng.random() * np.array([0.5, 0.62, 0.58])
                    a = raster([quad], 256, 1024, 2)
                    if a is None:
                        continue
                    r.fill(quad, col, 0.70)
                    sl = np.s_[r.y + a[2]:r.y + a[2] + a[0].shape[0], r.x + a[1]:r.x + a[1] + a[0].shape[1]]
                    s.alpha[sl] = np.maximum(s.alpha[sl], a[0])
        needles(128, 1016, 128, 40, 74, 64)
        for k in range(6):
            y = 850 - k * 128
            for side in (-1, 1):
                needles(128, y, 128 + side * 84 * (1 - 0.06 * k), y - 120, 34, 15)
        stem = stroke([(128, 1020), (128, 60)], 8)
        r.fill(stem, (0.24, 0.17, 0.10), 0.85)
        a = raster(stem, 256, 1024)
        sl = np.s_[r.y + a[2]:r.y + a[2] + a[0].shape[0], r.x + a[1]:r.x + a[1] + a[0].shape[1]]
        s.alpha[sl] = np.maximum(s.alpha[sl], a[0])
    return s


SHEETS = {"hw": sheet_hardware, "steel": sheet_steel, "diamond": sheet_diamond, "hose": sheet_hose, "emb": sheet_emblems, "dec": sheet_decals,
          "cab": sheet_cab, "pine": sheet_pine}
MAT = {}                # key -> Sheet, filled by main()
TILE = {"steel": 2.0, "diamond": 5.0}        # texture repeats per metre


# =====================================================================================================================
# GEOMETRY KERNEL
# =====================================================================================================================

def T(x, y, z):
    m = np.eye(4)
    m[:3, 3] = (x, y, z)
    return m


def R(rx=0.0, ry=0.0, rz=0.0):
    """Degrees, applied X then Y then Z."""
    m = np.eye(4)
    for q, (i, j) in ((rx, (1, 2)), (ry, (2, 0)), (rz, (0, 1))):
        c, s = math.cos(math.radians(q)), math.sin(math.radians(q))
        r = np.eye(4)
        r[i, i], r[i, j], r[j, i], r[j, j] = c, -s, s, c
        m = r @ m
    return m


def unit(v):
    v = np.asarray(v, float)
    return v / np.linalg.norm(v)


def lerp(a, b, t):
    return a + (b - a) * t


def curve(pts, n):
    """Open Catmull-Rom through pts, n samples per span."""
    P = np.array(pts, float)
    P = np.concatenate([[2 * P[0] - P[1]], P, [2 * P[-1] - P[-2]]])
    out = []
    for i in range(1, len(P) - 2):
        a, b, c, d = P[i - 1:i + 3]
        for t in np.arange(n) / n:
            out.append(0.5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t * t + (3 * b - a - 3 * c + d) * t ** 3))
    return np.array(out + [P[-2]])


def triangulate(contours):
    """Ear clipping with bridged holes. Returns (points, triangles)."""
    def area(p):
        x, y = p[:, 0], p[:, 1]
        return 0.5 * float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y))
    cs = sorted(contours, key=lambda c: -abs(area(c)))
    outer = cs[0] if area(cs[0]) > 0 else cs[0][::-1]
    poly = [tuple(p) for p in outer]
    for h in sorted(cs[1:], key=lambda c: -c[:, 0].max()):
        h = h[::-1] if area(h) > 0 else h
        i = int(h[:, 0].argmax())
        h = [tuple(p) for p in np.roll(h, -i, 0)]
        m = np.array(h[0])

        def blocked(j):
            q = np.array(poly[j])
            loops = [np.array(poly), np.array(h)]
            for L in loops:
                a, b = L, np.roll(L, -1, 0)
                d1, d2 = q - m, b - a
                den = d1[0] * d2[:, 1] - d1[1] * d2[:, 0]
                den = np.where(np.abs(den) < 1e-14, 1e-14, den)
                t = ((a[:, 0] - m[0]) * d2[:, 1] - (a[:, 1] - m[1]) * d2[:, 0]) / den
                u = ((a[:, 0] - m[0]) * d1[1] - (a[:, 1] - m[1]) * d1[0]) / den
                if ((t > 1e-6) & (t < 1 - 1e-6) & (u > -1e-9) & (u < 1 + 1e-9)).any():
                    return True
            return False
        for j in np.argsort([np.hypot(p[0] - m[0], p[1] - m[1]) for p in poly]):
            if not blocked(j):
                poly = poly[:j + 1] + h + [h[0]] + poly[j:]
                break
        else:
            raise RuntimeError("no bridge to a glyph hole")
    P = np.array(poly)
    idx, tris = list(range(len(P))), []

    def cross(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
    while len(idx) > 3:
        best = None
        for k in range(len(idx)):
            i0, i1, i2 = idx[k - 1], idx[k], idx[(k + 1) % len(idx)]
            a, b, c = P[i0], P[i1], P[i2]
            cr = cross(a, b, c)
            if cr <= 1e-13:
                continue
            o = P[[i for i in idx if i not in (i0, i1, i2)]]
            keep = ~((np.abs(o - a).max(1) < 1e-12) | (np.abs(o - b).max(1) < 1e-12) | (np.abs(o - c).max(1) < 1e-12))
            o = o[keep]
            e = [(q[0] - p[0]) * (o[:, 1] - p[1]) - (q[1] - p[1]) * (o[:, 0] - p[0]) for p, q in ((a, b), (b, c), (c, a))]
            if ((e[0] >= 0) & (e[1] >= 0) & (e[2] >= 0)).any():
                continue
            s = [np.hypot(*(a - b)), np.hypot(*(b - c)), np.hypot(*(c - a))]
            q = cr / max(s) ** 2
            if best is None or q > best[0]:
                best = (q, k, (i0, i1, i2))
            if q > 0.5:
                break
        if best is None:
            break
        tris.append(best[2])
        idx.pop(best[1])
    if len(idx) == 3 and cross(*P[idx]) > 1e-13:
        tris.append(tuple(idx))
    return P, tris


class Piece:
    __slots__ = ("v", "f", "uv", "mat")


class Part:
    """One exported object. Pieces share vertices internally, so smooth shading never bleeds from one piece to the next."""

    def __init__(self, name, origin=(0, 0, 0), parent=None):
        self.name, self.origin, self.parent = name, np.array(origin, float), parent
        self.pieces = []
        self.M = np.eye(4)

    @contextmanager
    def at(self, m):
        old = self.M
        self.M = old @ (m.M if isinstance(m, Mount) else m)
        try:
            yield self
        finally:
            self.M = old

    def add(self, v, faces, mat, uvs=None, facing=None):
        """faces: index tuples (any n-gon, fanned). uvs: per face corner, or None for a swatch / tiled projection.
        Closed pieces are turned outward; open ones toward `facing` (local direction)."""
        v = np.asarray(v, float)
        key, _, sub = mat.partition(":")
        tri, tuv = [], []
        for k, f in enumerate(faces):
            for j in range(1, len(f) - 1):
                t = (f[0], f[j], f[j + 1])
                if np.linalg.norm(np.cross(v[t[1]] - v[t[0]], v[t[2]] - v[t[0]])) < 2e-9:
                    continue
                tri.append(t)
                if uvs is not None:
                    tuv.append((uvs[k][0], uvs[k][j], uvs[k][j + 1]))
        if not tri:
            return
        tri = np.array(tri)
        n = np.cross(v[tri[:, 1]] - v[tri[:, 0]], v[tri[:, 2]] - v[tri[:, 0]])
        if facing is not None:
            s = (n @ np.asarray(facing, float)).sum()
        else:
            s = (n * (v[tri].mean(1) - v.mean(0))).sum()
        if uvs is None:
            ax = np.abs(n).argmax(1)
            iu = np.array([(2, 1), (0, 2), (0, 1)])[ax]
            c = v[tri]
            tuv = np.stack([np.take_along_axis(c, iu[:, None, :1], 2)[..., 0], np.take_along_axis(c, iu[:, None, 1:], 2)[..., 0]], -1)
            if key == "hw":                           # spread the piece over its swatch
                u0, v0, u1, v1 = MAT["hw"].uv(sub, 20)
                lo = tuv.reshape(-1, 2).min(0)
                ext = np.maximum(np.ptp(tuv.reshape(-1, 2), 0), 1e-6)
                tuv = (tuv - lo) / np.maximum(ext, 0.05) * (u1 - u0, v1 - v0) + (u0, v0)
            else:
                tuv = tuv * TILE[key]
        tuv = np.array(tuv, float)
        det = np.linalg.det(self.M[:3, :3])
        if (s < 0) != (det < 0):
            tri, tuv = tri[:, ::-1], tuv[:, ::-1]
        used, inv = np.unique(tri, return_inverse=True)
        p = Piece()
        p.v = v[used] @ self.M[:3, :3].T + self.M[:3, 3]
        p.f, p.uv, p.mat = inv.reshape(-1, 3), tuv, key
        self.pieces.append(p)

    # --- primitives -------------------------------------------------------------------------------------------------

    def box(self, c, s, mat, rot=None, ch=0.0, skip=()):
        """Box centred on c. ch: 45 degree chamfer on the edges parallel to the longest axis. skip: faces to leave out, e.g. "-z"."""
        h = np.array(s, float) / 2
        with self.at(T(*c) @ (rot if rot is not None else np.eye(4))):
            if ch > 0:
                ax = int(np.argmax(h))
                i, j = [k for k in range(3) if k != ax]
                a, b = h[i], h[j]
                ch = min(ch, a * 0.8, b * 0.8)
                prof = [(a, -b + ch), (a, b - ch), (a - ch, b), (-a + ch, b), (-a, b - ch), (-a, -b + ch), (-a + ch, -b), (a - ch, -b)]
                v = np.zeros((16, 3))
                for e, q in enumerate((-h[ax], h[ax])):
                    for k, (x, y) in enumerate(prof):
                        v[e * 8 + k, [i, j, ax]] = x, y, q
                f = [(k, (k + 1) % 8, 8 + (k + 1) % 8, 8 + k) for k in range(8)] + [tuple(range(7, -1, -1)), tuple(range(8, 16))]
                self.add(v, f, mat)
                return
            v = np.array([(x, y, z) for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)]) * h
            f = {"-x": (0, 1, 3, 2), "+x": (4, 6, 7, 5), "-y": (0, 4, 5, 1), "+y": (2, 3, 7, 6), "-z": (0, 2, 6, 4), "+z": (1, 5, 7, 3)}
            self.add(v, [q for k, q in f.items() if k not in skip], mat)

    def rings(self, rg, mat, closed=True, cap=(True, True), uv=None, loop=False, facing=None):
        """Skin point rings. uv: None, or (u per ring, v per point incl. the closing one)."""
        n, m = len(rg[0]), len(rg)
        v = np.concatenate([np.asarray(r, float) for r in rg])
        f, t = [], []
        for i in range(m if loop else m - 1):
            i2 = (i + 1) % m
            for j in range(n if closed else n - 1):
                k = (j + 1) % n
                f.append((i * n + j, i * n + k, i2 * n + k, i2 * n + j))
                if uv:
                    f_u0, f_u1 = uv[0][i], uv[0][i + 1]
                    t.append(((f_u0, uv[1][j]), (f_u0, uv[1][j + 1]), (f_u1, uv[1][j + 1]), (f_u1, uv[1][j])))
        if closed and not loop:
            for on, base, rev in ((cap[0], 0, True), (cap[1], (m - 1) * n, False)):
                if on:
                    q = [base + k for k in range(n)]
                    f.append(tuple(q[::-1] if rev else q))
                    if uv:
                        t.append([(uv[0][0], uv[1][0])] * n)
        self.add(v, f, mat, t if uv else None, facing)

    def sweep(self, path, prof, mat, up=None, cap=True, loop=False, uv=None, scale=None):
        """Sweep a closed 2D profile [(side, up)] or a radius (8-gon) along a path."""
        P = np.asarray(path, float)
        m = len(P)
        if not isinstance(prof, (list, np.ndarray)):
            prof = ngon(prof, 8)
        prof = np.asarray(prof, float)
        side, rg, run = None, [], [0.0]
        for i in range(m):
            t = unit(P[(i + 1) % m] - P[i - 1]) if loop else unit(P[min(i + 1, m - 1)] - P[max(i - 1, 0)])
            if up is not None:
                side = unit(np.cross(t, up))
            elif side is None:
                side = unit(np.cross(t, (0, 0, 1) if abs(t[2]) < 0.8 else (1, 0, 0)))
            else:
                side = unit(side - t * (side @ t))
            nrm = np.cross(side, t)
            k = 1.0 if scale is None else scale[i]
            rg.append(P[i] + np.outer(prof[:, 0] * k, side) + np.outer(prof[:, 1] * k, nrm))
            if i:
                run.append(run[-1] + np.linalg.norm(P[i] - P[i - 1]))
        if loop:
            run.append(run[-1] + np.linalg.norm(P[0] - P[-1]))
        self.rings(rg, mat, cap=(cap, cap), loop=loop, uv=uv(run, prof) if uv else None)

    def hose(self, path, width, thick, colour, up, cap=True, u0=0.0):
        """Flat lay-down hose: 6-sided section, jacket strip mapped across the flat on both faces."""
        a, b = width / 2, thick / 2
        prof = [(a, 0), (a * 0.86, b), (-a * 0.86, b), (-a, 0), (-a * 0.86, -b), (a * 0.86, -b)]
        _, v0, _, v1 = MAT["hose"].uv(colour, 5)
        vs = [v0, lerp(v0, v1, 0.07), lerp(v0, v1, 0.93), v1, lerp(v0, v1, 0.93), lerp(v0, v1, 0.07), v0]
        self.sweep(path, prof, "hose", up=up, cap=cap, uv=lambda run, _: ([u0 + r / HOSE_TILE_M for r in run], vs))

    def tube(self, path, r, colour, n=8, cap=True):
        _, v0, _, v1 = MAT["hose"].uv(colour, 5)
        vs = [lerp(v0, v1, abs(2 * k / n - 1)) for k in range(n + 1)]
        self.sweep(path, ngon(r, n), "hose", cap=cap, uv=lambda run, _: ([q / HOSE_TILE_M for q in run], vs))

    def lathe(self, prof, o, axis, mat, n=16, cap=(True, True), uv=None, rfn=None, face=None):
        """prof: [(radius, height along axis)]. face: (sheet key, region) for a flat textured disc on the far end."""
        ax = unit(axis)
        up = np.array((0.0, 1.0, 0.0)) if abs(ax[1]) < 0.9 else np.array((0.0, 0.0, -1.0))
        a = unit(np.cross(up, ax))
        b = np.cross(ax, a)
        o = np.asarray(o, float)
        q = np.arange(n) / n * 2 * PI + PI / n
        rg = []
        for r, h in prof:
            k = max(r, 1e-5) * (np.array([rfn(x) for x in q]) if rfn else 1.0)
            rg.append(o + ax * h + np.outer(np.cos(q) * k, a) + np.outer(np.sin(q) * k, b))
        self.rings(rg, mat, cap=(cap[0], cap[1] and face is None), uv=uv)
        if face:
            u0, v0, u1, v1 = MAT[face[0]].uv(face[1], 2)
            uvs = [[(lerp(u0, u1, 0.5 + 0.5 * math.cos(x)), lerp(v0, v1, 0.5 + 0.5 * math.sin(x))) for x in q]]
            self.add(rg[-1], [tuple(range(n))], face[0], uvs, facing=ax)

    def bolt(self, c, axis, r=0.007, mat="hw:chrome"):
        self.lathe([(r, 0), (0.0, r * 0.45)], c, axis, mat, 6, (False, False))

    def quad(self, c, w, h, face, rot=None):
        """Textured rectangle facing local +Z."""
        u0, v0, u1, v1 = MAT[face[0]].uv(face[1], 1.5)
        with self.at(T(*c) @ (rot if rot is not None else np.eye(4))):
            self.add([(-w / 2, -h / 2, 0), (w / 2, -h / 2, 0), (w / 2, h / 2, 0), (-w / 2, h / 2, 0)], [(0, 1, 2, 3)], face[0],
                     [((u0, v0), (u1, v0), (u1, v1), (u0, v1))], facing=(0, 0, 1))

    def plate(self, poly, face, mat, back, bevel=0.004, region=None, front=None):
        """Prism in a mount frame: poly [(a, b)] star-shaped about its middle, front at w = face, sides running back to
        the hull (a Seat) or to a constant depth. region: (sheet key, name) mapped over the bounding box of the front."""
        P = np.array(poly, float)
        c = (P.min(0) + P.max(0)) / 2
        d = P - c
        L = np.linalg.norm(d, axis=1, keepdims=True)
        Q = c + d * (1 - bevel * 1.3 / np.maximum(L, 1e-6))
        n, rows = len(P), 2 if bevel else 1
        bk = np.minimum(back.depths(P), face - bevel - 0.0008) if isinstance(back, Seat) else np.full(n, back)
        v = np.concatenate([np.c_[P, bk], np.c_[P, np.full(n, face - bevel)], np.c_[Q, np.full(n, face)]])
        sides = [(r * n + j, r * n + (j + 1) % n, (r + 1) * n + (j + 1) % n, (r + 1) * n + j) for r in range(rows) for j in range(n)]
        self.add(np.r_[v, [[*c, face - 0.5]]], sides, mat)
        fv = np.r_[v[2 * n:], [[*c, face]]]
        ff = [(j, (j + 1) % n, n) for j in range(n)]
        if region is None:
            self.add(fv, ff, front or mat, facing=(0, 0, 1))
        else:
            u0, v0, u1, v1 = MAT[region[0]].uv(region[1], 2)
            lo, hi = Q.min(0), Q.max(0)
            uv = [(lerp(u0, u1, (x - lo[0]) / (hi[0] - lo[0])), lerp(v0, v1, (y - lo[1]) / (hi[1] - lo[1]))) for x, y, _ in fv]
            self.add(fv, ff, region[0], [[uv[i] for i in f] for f in ff], facing=(0, 0, 1))

    def skin(self, side, grid, region, off=0.0025, win=0.016, clear=None):
        """Decal draped over the truck. grid[r][c] = (a, b, u, v) with u, v in 0..1 of the region."""
        u0, v0, u1, v1 = MAT[region[0]].uv(region[1], 2)
        nr, nc = len(grid), len(grid[0])
        v, uv = [], []
        for row in grid:
            for a, b, s, t in row:
                w = DRESSED.out(side, a, b, win)
                bare = SHELL.out(side, a, b, win)
                if w > bare + 0.030:                       # a rail or mirror stands in front here: follow the paint
                    w = bare + 0.012
                v.append((a, b, w + off))
                uv.append((lerp(u0, u1, s), lerp(v0, v1, t)))
        v = np.array(v)
        f = [(r * nc + c, r * nc + c + 1, (r + 1) * nc + c + 1, (r + 1) * nc + c) for r in range(nr - 1) for c in range(nc - 1)]
        self.add(v, f, region[0], [[uv[i] for i in q] for q in f], facing=(0, 0, 1))

    # --- totals -----------------------------------------------------------------------------------------------------

    def tris(self):
        return sum(len(p.f) for p in self.pieces)

    def soup(self):
        return np.concatenate([p.v[p.f] for p in self.pieces])

    def bounds(self):
        v = np.concatenate([p.v for p in self.pieces])
        return v.min(0), v.max(0)


def ngon(r, n, ry=None):
    q = np.arange(n) / n * 2 * PI + PI / n
    return np.stack([np.cos(q) * r, np.sin(q) * (ry or r)], 1)


def rect(a0, b0, a1, b1, step=None):
    """Counter-clockwise rectangle, edges subdivided so a plate's back can follow the hull."""
    c = [(a0, b0), (a1, b0), (a1, b1), (a0, b1)]
    if not step:
        return c
    out = []
    for i in range(4):
        p, q = np.array(c[i]), np.array(c[(i + 1) % 4])
        k = max(1, int(math.ceil(np.linalg.norm(q - p) / step)))
        out += [tuple(p + (q - p) * j / k) for j in range(k)]
    return out


def round_rect(a0, b0, a1, b1, r, n=3):
    return [tuple(p) for p in rrect(a0, b0, a1, b1, r, n)]


class Seat:
    """Back edge that follows the truck. Every edge is sampled along its length, so the skin never crosses it between corners."""

    def __init__(self, side, dressed=True, gap=0.0015):
        self.side, self.hull, self.gap = side, DRESSED if dressed else SHELL, gap

    def depths(self, P):
        m = []
        for p, q in zip(P, np.roll(P, -1, 0)):
            n = max(2, int(np.linalg.norm(q - p) / 0.003))
            m.append(max(self.hull.out(self.side, *(p + (q - p) * t), 0.005) for t in np.linspace(0, 1, n)))
        return np.maximum(m, np.roll(m, 1)) + self.gap


def proud(side, a0, b0, a1, b1, at_least=0.0, gap=0.003, hull=None):
    """A face depth that stands clear of everything under the rectangle."""
    (A0, _, B0, _), k = Hull.EXT[side], 1 / Hull.RES
    z = (hull or DRESSED).maps[side][int((b0 - B0) * k):int((b1 - B0) * k) + 1, int((a0 - A0) * k):int((a1 - A0) * k) + 1]
    return max(float(z.max()) + gap, at_least)


# =====================================================================================================================
# 1. PUMP HOUSE: SPEEDLAY NETS, PANELS AND BOOSTER REEL
# =====================================================================================================================

PH_Z = (-1.344, -0.786)           # pump house along the truck: aft of the crew-door panel, ahead of the handrail at -0.74


def fold_stack(p, a, w, b0, b1, face, depth, colour, t=0.027, seed=0, fine=True):
    """Flat-folded hose seen end on: one scalloped ribbon, a rounded nose per fold, closed at the sides."""
    rng = np.random.default_rng(seed)
    n = max(1, int(round((b1 - b0) / t)))
    t = (b1 - b0) / n
    pts = [(b0, face - depth)]
    for i in range(n):
        y, j = b0 + i * t, rng.uniform(-0.006, 0.0)
        pts.append((y + 0.0015, face - t * 0.45 + j))
        pts += [(y + t * 0.25, face - t * 0.10 + j), (y + t * 0.75, face - t * 0.10 + j)] if fine else [(y + t * 0.5, face - t * 0.05 + j)]
    pts += [(b1, face - t * 0.5), (b1, face - depth)]
    m = len(pts)
    run = np.r_[0, np.cumsum([math.dist(pts[i], pts[i + 1]) for i in range(m - 1)])] / HOSE_TILE_M
    _, v0, _, v1 = MAT["hose"].uv(colour, 5)
    v = [(a + s * w / 2, y, x) for s in (-1, 1) for y, x in pts]
    f = [(i, i + 1, m + i + 1, m + i) for i in range(m - 1)]
    uv = [[(run[i], v0), (run[i + 1], v0), (run[i + 1], v1), (run[i], v1)] for i in range(m - 1)]
    p.add(v, f, "hose", uv, facing=(0, 0.3, 1))
    d = face - t * 0.45 - 0.006
    for s in (-1, 1):
        x = a + s * w * 0.499
        p.add([(x, b0, face - depth), (x, b0, d), (x, b1, d), (x, b1, face - depth)], [(0, 1, 2, 3)], "hose", [[(0, v0), (0.05, v0), (0.05, v1), (0, v1)]], facing=(s, 0, 0))


def pull_loop(p, a, b_lip, drop, w_lip, colour, width=0.078, lean=0.0):
    """Preconnect loop hanging out over the bottom lip of a chute."""
    path = curve([(a, b_lip + 0.028, w_lip - 0.050), (a, b_lip + 0.026, w_lip - 0.004), (a + lean * 0.3, b_lip - drop * 0.25, w_lip + 0.034),
                  (a + lean * 0.8, b_lip - drop * 0.80, w_lip + 0.044), (a + lean, b_lip - drop, w_lip + 0.030), (a + lean * 0.9, b_lip - drop * 0.84, w_lip + 0.016),
                  (a + lean * 0.1, b_lip - 0.008, w_lip + 0.008)], 2)
    flat_strip(p, path, width, 0.013, colour, (1.0, 0.0, 0.0))


def flat_strip(p, path, width, thick, colour, across, u0=0.0):
    """Lay-flat hose whose flat always runs along `across`, for loops that turn back on themselves."""
    _, v0, _, v1 = MAT["hose"].uv(colour, 5)
    across, h, t = np.array(across, float), width / 2, thick / 2
    rg, run = [], [u0]
    for i, c in enumerate(path):
        d = unit(path[min(i + 1, len(path) - 1)] - path[max(i - 1, 0)])
        s = unit(across - d * (d @ across))
        n = np.cross(s, d)
        rg.append([c + s * x + n * y for x, y in ((h, t), (-h, t), (-h, -t), (h, -t))])
        if i:
            run.append(run[-1] + math.dist(path[i], path[i - 1]) / HOSE_TILE_M)
    p.rings(rg, "hose", uv=(run, [v0, v1, v1, v0, v0]))


def cargo_net(p, a0, a1, b0, b1, w):
    """Black cargo webbing with PULL tags at both ends, buckled at the corners."""
    def strap(c0, c1, width, lift):
        c0, c1 = np.array((*c0, w + lift)), np.array((*c1, w + lift))
        d = unit(c1 - c0)
        s = np.cross((0, 0, 1), d) * width / 2
        v = [c0 - s, c0 + s, c1 + s, c1 - s, c0 - s - (0, 0, 0.003), c0 + s - (0, 0, 0.003), c1 + s - (0, 0, 0.003), c1 - s - (0, 0, 0.003)]
        p.add(v, [(0, 1, 2, 3), (0, 3, 7, 4), (1, 5, 6, 2)], "hw:webbing", facing=(0, 0, 1))
    n = max(3, int(round((a1 - a0) / 0.062)))
    for i in range(n):
        a = lerp(a0 + 0.022, a1 - 0.022, i / (n - 1))
        strap((a, b0), (a, b1), 0.021, 0.0)
    m = int(round((b1 - b0) / 0.085))
    for i in range(1, m):
        b = lerp(b0, b1, i / m)
        strap((a0 + 0.006, b - 0.004 * (i % 2)), (a1 - 0.006, b + 0.004 * (i % 2)), 0.019, 0.0035)
    for b in (b0, b1):
        strap((a0 - 0.008, b), (a1 + 0.008, b), 0.034, 0.006)
        p.quad(((a0 + a1) / 2 + 0.02, b, w + 0.0075), 0.060, 0.028, ("dec", "pull"))
        for a in (a0 - 0.003, a1 + 0.003):
            p.box((a, b, w + 0.006), (0.016, 0.040, 0.010), "hw:steel")


def chute(p, a0, a1, b0, b1, w, side):
    """Open-fronted preconnect chute: painted rim on a black liner, back edge cut to the hull."""
    rim = 0.016
    back = Seat(side)
    liner = proud(side, a0 + rim, b0 + rim, a1 - rim, b1 - rim)
    for (x0, y0, x1, y1) in ((a0, b0, a1, b0 + rim), (a0, b1 - rim, a1, b1), (a0, b0 + rim, a0 + rim, b1 - rim), (a1 - rim, b0 + rim, a1, b1 - rim)):
        p.plate(rect(x0, y0, x1, y1, 0.22), w, "hw:paint", back, 0)
    p.add([(a, b, liner) for a, b in rect(a0 + rim * 0.8, b0 + rim * 0.8, a1 - rim * 0.8, b1 - rim * 0.8)], [(0, 1, 2, 3)], "hw:webbing", facing=(0, 0, 1))


def capped_discharge(p, a, b, w, tilt=25.0, mat="hw:chrome", r=0.034, tag="tag_grey"):
    """2.5" discharge on its round flange, elbowed down, chrome cap with lugs."""
    d = (0, -math.sin(math.radians(tilt)), math.cos(math.radians(tilt)))
    p.lathe([(r * 1.75, 0), (r * 1.65, 0.006)], (a, b, w), (0, 0, 1), "hw:gunmetal", 12, (False, True))
    p.lathe([(r * 1.05, 0.012), (r * 1.05, 0.030), (r * 1.28, 0.034), (r * 1.28, 0.058), (r * 1.08, 0.062), (r * 1.08, 0.082), (r * 0.5, 0.090)], (a, b, w + 0.002), d, mat, 11, (False, True))
    p.quad((a, b + r * 1.75 + 0.014, w + 0.004), 0.046, 0.022, ("dec", tag))


def gated_wye(p, a, b, w):
    """Red cast dual gated wye: twin 2.5" swivel inlets, bronze bonnets, quarter-turn handles."""
    p.lathe([(0.072, 0), (0.070, 0.011), (0.056, 0.014), (0.056, 0.040)], (a, b, w), (0, 0, 1), "hw:gunmetal", 12, (False, False))
    p.box((a, b, w + 0.052), (0.150, 0.066, 0.034), "hw:valve_red", ch=0.014)
    for s in (-1, 1):
        x = a + s * 0.056
        d = unit((s * 0.42, -0.34, 0.84))
        o = np.array((x, b, w + 0.046))
        p.lathe([(0.038, 0), (0.042, 0.018), (0.050, 0.021), (0.050, 0.032)], o, d, "hw:valve_red", 10, (False, False))
        p.lathe([(0.050, 0.032), (0.046, 0.034), (0.046, 0.066), (0.034, 0.066), (0.032, 0.046)], o, d, "hw:gunmetal", 10, (False, True))
        p.lathe([(0.027, 0), (0.027, 0.022), (0.012, 0.033)], (x, b + 0.031, w + 0.052), (0, 1, 0), "hw:cast", 10, (False, True))
        h0 = np.array((x, b + 0.056, w + 0.052))
        h1 = h0 + np.array((s * 0.078, 0.018, 0.012))
        p.sweep([h0, h1], ngon(0.0055, 5), "hw:steel", cap=False)
        p.lathe([(0.004, -0.010), (0.011, 0.0), (0.004, 0.010)], h1, h1 - h0, "hw:plastic", 6)


def hand_knob(p, a, b, w, mat):
    p.lathe([(0.021, 0), (0.020, 0.012)], (a, b, w), (0, 0, 1), "hw:chrome", 10, (False, True))
    p.lathe([(0.0145, 0.012), (0.0125, 0.0145)], (a, b, w), (0, 0, 1), mat, 6, (False, True))


def panel_screws(p, a0, b0, a1, b1, w, nb=3):
    for a in (a0, a1):
        for j in range(nb):
            p.bolt((a, lerp(b0, b1, j / (nb - 1)), w), (0, 0, 1), 0.005)


def step_well(p, a0, a1, side, chock_a, hose_from, hose_to):
    """Diamond-plate well resting on the running board's raised edge (Y 0.565): lipped tray, wheel chock on its rope, crimson pony hose."""
    y, w0, w1 = 0.5665, 1.078, 1.190
    p.box(((a0 + a1) / 2, y + 0.003, (w0 + w1) / 2), (a1 - a0, 0.006, w1 - w0), "diamond", skip=("-y",))
    p.box(((a0 + a1) / 2, y + 0.028, w1 + 0.004), (a1 - a0, 0.056, 0.008), "diamond")
    for a in (a0, a1):
        p.box((a, y + 0.022, (w0 + w1) / 2), (0.006, 0.044, w1 - w0), "diamond")
    f = y + 0.007
    # Wheel chock: wedge with ribbed face, E9 stencilled on the outboard flank
    L, H, d0, d1 = 0.200, 0.135, w0 + 0.006, w1 - 0.006
    prof = [(-L / 2, 0), (L / 2, 0), (L / 2, 0.050), (L * 0.18, H), (-L * 0.20, H), (-L / 2, 0.070)]
    v = [(chock_a + x, f + yy, d) for d in (d0, d1) for x, yy in prof]
    p.add(v, [(0, 1, 2, 3, 4, 5), (11, 10, 9, 8, 7, 6)] + [(i, (i + 1) % 6, 6 + (i + 1) % 6, 6 + i) for i in range(6)], "hw:rubber")
    p.quad((chock_a - 0.004, f + 0.058, d1 + 0.0008), 0.105, 0.064, ("dec", "e9"))
    p.sweep(curve([(chock_a - 0.050, f + H - 0.004, d0 + 0.05), (chock_a - 0.030, f + H + 0.034, d0 + 0.045), (chock_a + 0.030, f + H + 0.032, d0 + 0.05),
                   (chock_a + 0.052, f + H - 0.006, d0 + 0.055)], 2), ngon(0.0065, 5), "hw:rope", cap=False)
    # Pony hose laid in serpentine humps on edge
    n = 4
    pts = []
    for i in range(n * 2 + 1):
        pts.append((lerp(hose_from, hose_to, i / (n * 2)), f + (0.0085 if i % 2 == 0 else 0.062), (w0 + w1) / 2 - 0.004))
    flat_strip(p, curve(pts, 3), 0.072, 0.014, "crimson", (0.0, 0.0, 1.0))


def build_driver_panel():
    """Upper pump house above the live stainless panel (Y 0.84-1.86): net, teal preconnect, steel face, cap rail.

    The instruments, wye, handwheel and step well are a child of their own. v17_engine9_pierce_cab.glb brings a live
    A171 panel with the same hardware, and the controller hides this child when that one is mounted."""
    p = Part("Preconnect_Driver_Panel", (-1.10, 1.35, -1.065))
    q = Part("DriverPanel_A171_Accents", (-1.10, 1.35, -1.065), parent="Preconnect_Driver_Panel")
    m = Mount("L")
    z0, z1 = PH_Z
    with p.at(m):
        # One straight-out 1.75" preconnect in the forward chute
        c0, c1, cb, ct, cw = z0, z0 + 0.258, 2.085, 2.760, 1.152
        chute(p, c0, c1, cb, ct, cw, "L")
        mid = (c0 + c1) / 2
        for k, a in enumerate((mid - 0.056, mid + 0.056)):
            fold_stack(p, a, 0.098, cb + 0.018, ct - 0.090 - 0.05 * k, cw - 0.010, 0.060, "teal", 0.030, seed=k, fine=False)
        cargo_net(p, c0 + 0.014, c1 - 0.014, cb + 0.050, ct - 0.034, cw + 0.004)
        pull_loop(p, mid, cb + 0.016, 0.190, cw + 0.002, "teal")
        # Gauge cabinet: twin 0-600 master gauges under a hood, over a diamond-plate shelf
        g0, g1 = c1 + 0.002, z1
        gw = proud("L", g0, 1.884, g1, 2.760, 1.112)
        p.plate(rect(g0, 1.884, g1, 2.760, 0.15), gw, "steel", Seat("L"), 0)
        p.plate(rect(g0 - 0.004, 2.762, g1 + 0.004, 2.784), gw + 0.016, "hw:paint", Seat("L", False), 0.003)
        panel_screws(p, g0 + 0.008, 1.900, g1 - 0.008, 2.745, gw, 3)
    with q.at(m):
        ga = (g0 + g1) / 2
        q.box((ga, 2.700, gw + 0.020), (g1 - g0 - 0.02, 0.006, 0.045), "hw:chrome", R(-24))
        for a, face in ((ga - 0.073, "g_intake"), (ga + 0.073, "g_disch")):
            q.lathe([(0.070, 0), (0.070, 0.012), (0.066, 0.018)], (a, 2.580, gw), (0, 0, 1), "hw:chrome", 22, (False, False), face=("dec", face))
        q.box((ga, 2.478, gw + 0.028), (g1 - g0, 0.007, 0.056), "diamond")
        q.box((ga, 2.491, gw + 0.055), (g1 - g0, 0.032, 0.005), "diamond")
        for a in (g0 + 0.003, g1 - 0.003):
            q.add([(a + s, b, w) for s in (-0.003, 0.003) for b, w in ((2.478, gw), (2.478, gw + 0.056), (2.506, gw + 0.056), (2.580, gw))],
                  [(0, 1, 2, 3), (7, 6, 5, 4), (0, 4, 5, 1), (1, 5, 6, 2), (2, 6, 7, 3)], "diamond")
        # Governor, foam and water level, then the line gauges
        x0 = g0 + 0.012
        for name, a, b, w, h in (("governor", x0 + 0.040, 2.385, 0.078, 0.104), ("foam", x0 + 0.132, 2.385, 0.092, 0.092), ("water_level", g1 - 0.038, 2.352, 0.056, 0.168)):
            q.plate(round_rect(a - w / 2, b - h / 2, a + w / 2, b + h / 2, 0.005, 2), gw + 0.007, "hw:chrome", gw, 0.002, region=("dec", name))
        for i, (a, tag) in enumerate(((x0 + 0.030, "red"), (x0 + 0.098, "green"), (x0 + 0.166, "red"))):
            q.lathe([(0.030, 0), (0.028, 0.011)], (a, 2.272, gw), (0, 0, 1), "hw:chrome", 16, (False, False), face=("dec", "g_" + tag))
            q.quad((a, 2.228, gw + 0.003), 0.052, 0.024, ("dec", ("tag_red", "tag_green", "tag_blue")[i]))
            hand_knob(q, a, 2.178, gw, ("hw:valve_red", "hw:green_tag", "hw:blue_tag")[i])
        q.quad((x0 + 0.040, 2.070, gw + 0.0012), 0.078, 0.104, ("dec", "bhl"))
        q.quad((x0 + 0.130, 2.085, gw + 0.0012), 0.084, 0.070, ("dec", "primer"))
        q.quad((g1 - 0.040, 2.075, gw + 0.0012), 0.060, 0.072, ("dec", "warning"))
        q.quad((x0 + 0.075, 1.945, gw + 0.0012), 0.130, 0.065, ("dec", "a171"))
        q.quad((g1 - 0.072, 1.945, gw + 0.0012), 0.116, 0.058, ("dec", "waterous"))
        # Wing ahead of the live panel: gated wye, yellow LDH handwheel
        wa0, wa1 = -1.618, -1.352
        ww = proud("L", wa0, 0.890, wa1, 1.300, 1.078)
        q.plate(rect(wa0, 0.890, wa1, 1.300, 0.11), ww, "steel", Seat("L"), 0)
        gated_wye(q, (wa0 + wa1) / 2 - 0.010, 0.990, ww)
        ra, rb = (wa0 + wa1) / 2, 1.190
        q.lathe([(0.030, 0), (0.030, 0.014), (0.022, 0.030)], (ra, rb, ww), (0, 0, 1), "hw:chrome", 12, (False, True))
        t = np.arange(18) / 18 * 2 * PI
        q.sweep(np.c_[ra + 0.064 * np.cos(t), rb + 0.064 * np.sin(t), np.full(18, ww + 0.024)], ngon(0.0085, 4), "hw:yellow", loop=True)
        q.lathe([(0.060, 0.020), (0.028, 0.026)], (ra, rb, ww), (0, 0, 1), "hw:steel", 12, (False, False))
        q.sweep([(ra - 0.060, rb + 0.022, ww + 0.024), (ra - 0.066, rb + 0.026, ww + 0.060)], ngon(0.006, 6), "hw:chrome")
        panel_screws(q, wa0 + 0.010, 0.902, wa1 - 0.010, 1.286, ww, 3)
        step_well(q, -1.530, -0.790, "L", -1.395, -1.235, -0.840)
    return [p, q]


def build_officer_panel():
    p = Part("Preconnect_Officer_Panel", (1.10, 1.35, -1.065))
    m = Mount("R")
    a0, a1 = m.a(PH_Z[1]), m.a(PH_Z[0])           # left edge is the rear of the pump house seen from this side
    with p.at(m):
        c0, c1, cb, ct, cw = a1 - 0.268, a1, 1.890, 2.760, 1.152
        chute(p, c0, c1, cb, ct, cw, "R")
        l0, l1 = m.a(INLETS["officer_1"][2]), m.a(INLETS["officer_0"][2])
        fold_stack(p, l0, 0.100, cb + 0.018, ct - 0.13, cw - 0.010, 0.060, "yellow", 0.030, seed=5, fine=False)
        fold_stack(p, l1, 0.100, cb + 0.018, ct - 0.08, cw - 0.010, 0.060, "pink", 0.030, seed=6, fine=False)
        cargo_net(p, c0 + 0.014, c1 - 0.014, cb + 0.055, ct - 0.034, cw + 0.004)
        pull_loop(p, l0, cb + 0.016, 0.205, cw + 0.002, "yellow", lean=-0.012)
        pull_loop(p, l1, cb + 0.016, 0.400, cw + 0.002, "pink", lean=0.004)
        # Stainless house beside it, red cap rail, drip ledge
        gw = proud("R", a0, 0.890, c0, 2.760, proud("R", a0, 0.890, a1, 1.886, 1.094))
        p.plate(rect(a0, 1.890, c0 - 0.002, 2.760, 0.15), gw, "steel", Seat("R"), 0)
        p.plate(rect(a0 - 0.004, 2.762, c1 + 0.004, 2.784), gw + 0.014, "hw:paint", Seat("R", False), 0.003)
        panel_screws(p, a0 + 0.012, 1.910, c0 - 0.014, 2.740, gw, 3)
        p.plate(rect(a0, 0.890, a1, 1.886, 0.13), gw, "steel", Seat("R"), 0)
        p.box(((a0 + c0) / 2, 1.872, gw + 0.016), (c0 - a0 - 0.01, 0.010, 0.036), "hw:chrome", R(20))
        panel_screws(p, a0 + 0.012, 0.906, a1 - 0.012, 1.860, gw, 4)
        ac = (a0 + a1) / 2
        p.quad((a0 + 0.125, 1.740, gw + 0.0012), 0.120, 0.120, ("dec", "danger"))
        p.quad((a0 + 0.125, 1.618, gw + 0.0012), 0.062, 0.074, ("dec", "warning"))
        p.plate(round_rect(a0 + 0.018, 1.690, a0 + 0.058, 1.800, 0.006, 2), gw + 0.004, "hw:chrome", gw, 0.002)
        p.plate(round_rect(a1 - 0.118, 1.345, a1 - 0.028, 1.475, 0.006, 2), gw + 0.004, "hw:chrome", gw, 0.002)
        capped_discharge(p, ac + 0.012, 1.625, gw)
        capped_discharge(p, a1 - 0.072, 1.195, gw, mat="hw:brass", tag="tag_red")
        gated_wye(p, a0 + 0.114, 1.415, gw)
        # 5" Storz LDH with its cap
        s0 = (a0 + 0.342, 1.330, gw)
        d = unit((0, -0.30, 0.95))
        p.lathe([(0.088, 0), (0.084, 0.008)], s0, (0, 0, 1), "hw:gunmetal", 16, (False, True))
        p.lathe([(0.060, 0), (0.060, 0.034), (0.070, 0.038), (0.070, 0.058)], s0, d, "hw:alu", 16, (False, False))
        p.lathe([(0.066, 0.058), (0.080, 0.062), (0.080, 0.088), (0.066, 0.095), (0.030, 0.097), (0.024, 0.113)], s0, d, "hw:gunmetal", 18,
                (False, True), rfn=lambda q: 1 + 0.045 * (math.cos(3 * q) > 0.6))
        for i, mat in enumerate(("hw:dark", "hw:blue_tag", "hw:dark", "hw:brass", "hw:green_tag", "hw:blue_tag")):
            hand_knob(p, a0 + 0.045 + i * 0.056, 1.130, gw, mat)
        for i, mat in enumerate(("hw:dark", "hw:valve_red", "hw:dark")):
            hand_knob(p, a1 - 0.072, 1.060 - i * 0.056, gw, mat)
        # Red suction feeding the pony hose down into the well
        o = (ac + 0.055, 1.010, gw)
        p.lathe([(0.046, 0), (0.044, 0.012), (0.034, 0.014), (0.034, 0.030)], o, (0, 0, 1), "hw:valve_red", 12, (False, False))
        p.lathe([(0.036, 0.026), (0.042, 0.032), (0.040, 0.054)], o, (0, -0.35, 0.94), "hw:gunmetal", 12, (False, True))
        x = o[0]
        flat_strip(p, curve([(x, 0.992, gw + 0.046), (x, 0.920, gw + 0.064), (x - 0.01, 0.780, gw + 0.052), (x - 0.02, 0.650, gw + 0.040), (x - 0.05, 0.590, gw + 0.044)], 2),
                   0.066, 0.016, "crimson", (1.0, 0.0, 0.0))
        step_well(p, a0 + 0.004, 1.530, "R", 1.385, 1.235, 0.850)
    return p


def build_booster_reel():
    """Hannay-style reel on the raised roof above the officer pump house, hose over the side rollers to its nozzle."""
    p = Part("Booster_Reel_Officer", (0.66, 2.92, -1.05))
    roof = lambda x, z: SHELL.out("T", x, -z, 0.030) + 0.001
    cx, cz, rd, hw = 0.660, -1.050, 0.232, 0.150
    cy = 2.914 + 0.030 + rd
    # Drum flanges and hub
    for s in (-1, 1):
        prof = [(rd * 0.60, 0), (rd - 0.006, 0), (rd, 0.008), (rd - 0.006, 0.016), (rd * 0.66, 0.008), (rd * 0.28, 0.018), (0.046, 0.052)]
        p.lathe(prof, (cx, cy, cz + s * (hw - 0.014)), (0, 0, s), "hw:chrome", 18, (False, True))
    # Hose wound on the drum: one lathe with a bulge per wrap, a second partial lay on top
    _, v0, _, v1 = MAT["hose"].uv("booster", 5)

    def wraps(r0, n, rh, z0):
        prof, vs = [], []
        for i in range(n):
            for k, (dr, dz) in enumerate(((0.0, -0.98), (0.92, 0.0))):
                prof.append((r0 + rh * dr, z0 + (2 * i + 1 + dz) * rh))
                vs.append(lerp(v0, v1, (0.1, 0.5)[k]))
        prof.append((r0, z0 + 2 * n * rh))
        vs.append(v0)
        N = 16
        p.lathe(prof, (cx, cy, cz), (0, 0, 1), "hose", N, (False, False), uv=(vs, [i / N for i in range(N + 1)]))
        q = p.pieces[-1]                       # the jacket strip's length runs round the drum
        q.uv = q.uv[..., ::-1].copy()
    wraps(0.150, 7, 0.0195, -0.1365)
    wraps(0.184, 3, 0.0195, -0.045)
    # Frame: two A-stands on a base pan, rewind motor inboard
    pan_y = 2.9165
    p.box((cx, pan_y + 0.004, cz), (0.400, 0.008, 0.400), "diamond")
    for s in (-1, 1):
        z = cz + s * (hw + 0.030)
        for dx in (-0.140, 0.140):
            p.sweep([(cx + dx, pan_y + 0.006, z), (cx, cy, z)], [(0.016, -0.006), (0.016, 0.006), (-0.016, 0.006), (-0.016, -0.006)], "hw:dark", up=(0, 0, 1))
        p.lathe([(0.030, -0.012), (0.030, 0.012)], (cx, cy, z), (0, 0, 1), "hw:steel", 12)
    p.lathe([(0.044, 0), (0.048, 0.006), (0.048, 0.090), (0.036, 0.100)], (cx - 0.120, pan_y + 0.066, cz - hw - 0.040), (0, 0, -1), "hw:plastic", 12)
    p.box((cx - 0.120, pan_y + 0.012, cz - hw - 0.085), (0.080, 0.012, 0.080), "hw:dark")
    # Chrome feed piping into the hub swivel
    p.sweep(curve([(cx, cy, cz + hw + 0.040), (cx, cy, cz + hw + 0.086), (cx, cy - 0.060, cz + hw + 0.104), (cx, pan_y + 0.010, cz + hw + 0.104)], 2), ngon(0.016, 7), "hw:chrome")
    # Roller fairlead on the roof edge: horizontal roller between two spool rollers
    fx = 0.985
    fy = roof(fx, -0.930) + 0.001
    for s in (-1, 1):
        z = -0.930 + s * 0.115
        p.box((fx, roof(fx, z) + 0.024, z), (0.046, 0.048, 0.050), "hw:chrome", ch=0.006)
        p.lathe([(0.026, 0), (0.016, 0.022), (0.013, 0.045), (0.016, 0.068), (0.027, 0.086), (0.020, 0.096)],
                (fx, roof(fx, z) + 0.046, z), (0, 1, 0), "hw:chrome", 9)
    p.lathe([(0.016, -0.094), (0.016, 0.094)], (fx, fy + 0.030, -0.930), (0, 0, 1), "hw:steel", 12)
    # Hose: off the top of the drum, over the roller, down the stainless to the holster
    hx, nz = 1.124, -0.930
    top = cy + 0.205
    path = curve([(cx + 0.02, top, -0.990), (cx + 0.130, top - 0.046, -0.975), (0.890, 3.165, -0.948), (0.957, fy + 0.076, -0.934), (1.022, fy + 0.050, nz), (1.086, 2.868, nz),
                  (hx, 2.790, nz), (hx, 2.480, nz)], 2)
    p.tube(path, 0.0185, "booster", 7)
    # Nozzle: chrome swivel, black bale and pistol grip, in a stainless cup bracketed to the panel
    n0 = (hx, 2.484, nz)
    dn = (0, -1, 0)
    p.lathe([(0.023, 0), (0.024, 0.050), (0.019, 0.056)], n0, dn, "hw:chrome", 12)
    p.lathe([(0.018, 0.054), (0.018, 0.090), (0.026, 0.100), (0.026, 0.150), (0.021, 0.176)], n0, dn, "hw:plastic", 10)
    p.lathe([(0.020, 0.174), (0.027, 0.182), (0.029, 0.250), (0.030, 0.290), (0.024, 0.292)], n0, dn, "hw:chrome", 14)
    b = curve([(hx, 2.372, nz - 0.026), (hx + 0.010, 2.340, nz - 0.060), (hx + 0.014, 2.300, nz - 0.066), (hx + 0.014, 2.286, nz - 0.020)], 2)
    p.sweep(b, [(0.008, -0.005), (0.008, 0.005), (-0.008, 0.005), (-0.008, -0.005)], "hw:plastic", up=(1, 0, 0))
    p.sweep([(hx, 2.380, nz + 0.018), (hx + 0.004, 2.318, nz + 0.050), (hx + 0.004, 2.290, nz + 0.056)], [(0.011, -0.013), (0.011, 0.013), (-0.011, 0.013), (-0.011, -0.013)], "hw:plastic", up=(1, 0, 0))
    p.lathe([(0.036, 0), (0.036, 0.084), (0.033, 0.084), (0.033, 0.006)], (hx + 0.010, 2.186, nz), (0, 1, 0), "hw:steel", 16, (True, True))
    p.box((1.0985, 2.226, nz - 0.030), (0.006, 0.050, 0.080), "hw:steel")
    p.box((1.108, 2.226, nz - 0.030), (0.020, 0.040, 0.012), "hw:steel")
    return p


# =====================================================================================================================
# 2. REAR: HOSE BEDS, HYDRANT GATES, NAMEPLATE, CONES
# =====================================================================================================================

BED_X = (-0.792, -0.480, -0.095, 0.350, 0.792)          # between the shell's corner posts
BED_Y, BED_Z0, BED_Z1 = 2.854, 3.434, 4.650


def bed_stack(p, x0, x1, n, layers, colour, t, seed, front=BED_Z1 - 0.020, back=BED_Z0 + 0.02):
    """n side-by-side flat loads with scalloped rear noses and a plain top running forward."""
    w = (x1 - x0 - 0.012) / n
    for i in range(n):
        a = x0 + 0.006 + (i + 0.5) * w
        fold_stack(p, a, w * 0.965, BED_Y + 0.006, BED_Y + 0.006 + layers[i] * t, front - 0.006 * ((i + seed) % 2), front - back, colour, t, seed * 10 + i)


def coupling(p, o, d, r, mat="hw:gunmetal", bore=True):
    p.lathe([(r * 0.80, 0), (r * 0.86, r * 0.5), (r * 1.06, r * 0.55), (r * 1.06, r * 1.25), (r * 0.92, r * 1.30), (r * 0.92, r * 1.55), (r * 1.12, r * 1.60),
             (r * 1.12, r * 2.35), (r * 0.80, r * 2.35), (r * 0.76, r * 1.9)], o, d, mat, 10, (False, True), rfn=None)


def build_hose_beds():
    """Four compartments on the rear deck. Replaces the look of engine9_compartments.gd's Rear_Supply_HoseBed."""
    p = Part("Rear_HoseBeds", (0.0, BED_Y, 4.05))
    w = BED_X[-1] - BED_X[0]
    p.box((0, BED_Y - 0.001, (BED_Z0 + BED_Z1) / 2), (w, 0.006, BED_Z1 - BED_Z0), "steel", skip=("-y",))
    p.box((0, BED_Y + 0.150, BED_Z0), (w, 0.300, 0.006), "steel")
    # Rear sill: diamond plate down to the deck lip, with a shelf the gates and couplings rest on
    deck = lambda z: max(SHELL.out("T", x, -z, 0.020) for x in np.linspace(BED_X[0], BED_X[-1], 25)) + 0.002
    lip = deck(BED_Z1 - 0.012)
    p.box((0, (lip + BED_Y) / 2, BED_Z1 - 0.006), (w, BED_Y - lip, 0.010), "diamond")
    p.box((0, BED_Y + 0.001, BED_Z1 + 0.046), (w, 0.007, 0.094), "diamond")
    p.box((0, BED_Y - 0.016, BED_Z1 + 0.091), (w, 0.040, 0.006), "diamond")
    edge = [(BED_Y - 0.002, BED_Z1 - 0.004), (BED_Y - 0.002, 4.345)] + [(min(deck(z), BED_Y - 0.003), z) for z in (4.38, 4.41, 4.44, 4.47, 4.50, 4.53, 4.58)] + [(lip, BED_Z1 - 0.004)]
    n = len(edge)
    for a in (BED_X[0] + 0.003, BED_X[-1] - 0.003):      # close the wedge under the floor where the deck falls away
        p.add([(a + s, y, z) for s in (-0.003, 0.003) for y, z in edge], [tuple(range(n)), (n, *range(2 * n - 1, n, -1))] + [(k, (k + 1) % n, n + (k + 1) % n, n + k) for k in range(n)], "steel")
    # Dividers with the radiused upper corner; outer walls stand a little taller
    for i, x in enumerate(BED_X):
        top = BED_Y + (0.385 if i in (0, 4) else 0.365)
        q = [PI / 2 - k * PI / 8 for k in range(5)]
        prof = [(BED_Y, BED_Z0), (top, BED_Z0)] + [(top - 0.09 + 0.09 * math.sin(a), BED_Z1 - 0.10 + 0.09 * math.cos(a)) for a in q] + [(BED_Y, BED_Z1 - 0.010)]
        n = len(prof)
        v = [(x + s, y, z) for s in (-0.0025, 0.0025) for y, z in prof]
        p.add(v, [tuple(range(n)), tuple(range(2 * n - 1, n - 1, -1))] + [(k, (k + 1) % n, n + (k + 1) % n, n + k) for k in range(n)], "steel")
    # Bay 1: 600 ft of 1.75", folds under, four flats draped over the lip
    b0, b1 = BED_X[0], BED_X[1]
    bed_stack(p, b0 + 0.004, b1 - 0.004, 3, (6, 6, 6), "olive", 0.030, 1, front=4.560)
    for i in range(4):
        x = -0.758 + i * 0.050
        z = BED_Z1 + 0.100 + 0.006 * (i % 2)
        low = INLETS["rear_175"][1] - 0.010 + 0.018 * ((i * 2) % 3)
        pts = [(x, 3.046, 4.420), (x, 3.060, 4.600), (x, 3.005, z - 0.010), (x, 2.820, z + 0.030), (x, 2.500, z + 0.046), (x, low + 0.05, z + 0.050),
               (x, low, z + 0.032), (x, low + 0.05, z + 0.016), (x, 2.560, z + 0.014), (x, 2.835, z + 0.004)]
        flat_strip(p, np.array(pts), 0.049, 0.011, "olive", (1.0, 0.0, 0.0), 0.17 * i)
    p.hose([(b0 + 0.02, 3.082, 4.535), (b1 - 0.02, 3.082, 4.535)], 0.070, 0.034, "hivis", up=(0, 0, 1))
    coupling(p, (-0.535, 2.889, BED_Z1 + 0.020), (0.05, -0.10, 1), 0.030, "hw:alu")
    # Bay 2: 600 ft of 2.5" with the navy bundle and its aluminum coupling on top
    b0, b1 = BED_X[1], BED_X[2]
    bed_stack(p, b0 + 0.004, b1 - 0.004, 3, (6, 5, 6), "hivis", 0.0290, 2)
    for k, (y, z, lean) in enumerate(((3.052, 4.585, 0.02), (3.050, 4.490, -0.015), (3.098, 4.540, 0.0))):
        p.hose(curve([(b0 + 0.030, y, z - lean), ((b0 + b1) / 2, y + 0.010, z), (b1 - 0.030, y, z + lean)], 2), 0.082, 0.046, "navy", up=(0, 0, 1))
    p.lathe([(0.030, 0), (0.036, 0.004), (0.036, 0.046), (0.030, 0.050), (0.036, 0.054), (0.036, 0.104), (0.030, 0.108)], (-0.342, 3.128, 4.585), (1, 0.04, 0), "hw:alu", 12)
    # Bays 3 and 4: 3" hydrant supply
    for k, (b0, b1, layers) in enumerate(((BED_X[2], BED_X[3], (7, 6, 7, 7)), (BED_X[3], BED_X[4], (7, 7, 6, 7)))):
        bed_stack(p, b0 + 0.004, b1 - 0.004, 4, layers, "hivis", 0.0290, 3 + k)
        m = (b0 + b1) / 2
        p.hose(curve([(b0 + 0.045, 3.082, 4.540), (m - 0.05, 3.100, 4.560), (m + 0.08, 3.098, 4.550), (b1 - 0.045, 3.078, 4.530)], 2), 0.105, 0.048, "hivis", up=(0, 0, 1), u0=0.3 * k)
    return p


def build_hydrant_gate(i):
    """3" hydrant gate: swivel, ball-bodied gate, bonnet and handwheel, threaded outlet facing rearward."""
    x, y, z = INLETS[f"rear_hydrant_{i}"]
    z0 = BED_Z1 - 0.010
    p = Part(f"HydrantGate_{i}", (x, y, z0), parent="Rear_HoseBeds")
    d = (0, 0, 1)
    o = (x, y, z0)
    p.lathe([(0.046, 0), (0.049, 0.004), (0.049, 0.034), (0.041, 0.038)], o, d, "hw:brass", 12, rfn=lambda q: 1 + 0.06 * (math.cos(3 * q) > 0.7))
    p.lathe([(0.038, 0.036), (0.046, 0.046), (0.053, 0.064), (0.053, 0.096), (0.038, 0.122)], o, d, "hw:chrome", 14, (False, False))
    p.lathe([(0.038, 0.120), (0.050, 0.124), (0.050, 0.140), (0.044, 0.142), (0.044, 0.196), (0.036, 0.196), (0.034, 0.160)], o, d, "hw:brass", 12, (False, False))
    p.lathe([(0.0345, 0.160), (0.0345, 0.161)], o, d, "hw:dark", 12, (False, True))
    p.lathe([(0.032, 0), (0.030, 0.016), (0.012, 0.034), (0.009, 0.060)], (x, y + 0.044, z0 + 0.080), (0, 1, 0), "hw:chrome", 10, (False, True))
    q = np.arange(12) / 12 * 2 * PI
    hy = y + 0.106
    p.sweep(np.c_[x + 0.046 * np.cos(q), np.full(12, hy), z0 + 0.080 + 0.046 * np.sin(q)], ngon(0.006, 4), "hw:valve_red", loop=True)
    for k in range(3):
        a = k * 2 * PI / 3
        p.sweep([(x, hy - 0.004, z0 + 0.080), (x + 0.045 * math.cos(a), hy, z0 + 0.080 + 0.045 * math.sin(a))], ngon(0.005, 4), "hw:valve_red", cap=False)
    p.box((x, y - 0.0555, z0 + 0.080), (0.060, 0.014, 0.060), "hw:dark")
    return p


def build_rear_plate():
    p = Part("Rear_Engine9_Plate", (0.0, 2.355, 4.735))
    m = Mount("B")
    back = Seat("B")
    with p.at(m):
        face = proud("B", -0.598, 2.214, 0.598, 2.500, 4.7425)
        p.plate(rect(-0.598, 2.214, 0.598, 2.500, 0.30), face, "diamond", back, 0.003)
        p.plate(round_rect(-0.440, 2.256, 0.440, 2.449, 0.008, 2), face + 0.007, "hw:paint", face, 0.002, region=("emb", "engine9"))
        for s in (-1, 1):
            for b in (2.270, 2.435):
                p.bolt((s * 0.424, b, face + 0.007), (0, 0, 1), 0.006)
                p.bolt((s * 0.575, b, face), (0, 0, 1), 0.007)
            p.box((s * 0.505, 2.352, face + 0.006), (0.055, 0.110, 0.012), "hw:chrome", ch=0.004)
            p.box((s * 0.505, 2.352, face + 0.0125), (0.030, 0.080, 0.003), "hw:dark")
        # Vertical Whelen stacks. The upper three lamps are the live brake / turn / reverse lenses already on the truck
        # (engine9_controller.gd lights them), so the chrome surround leaves them open and adds the fourth lens below.
        for s in (-1, 1):
            cx, b0, b1, wz = s * 0.900, 0.932, 1.628, 4.762
            for a0, e0, a1, e1 in ((cx - 0.121, b0, cx - 0.102, b1), (cx + 0.102, b0, cx + 0.121, b1), (cx - 0.121, b0 - 0.011, cx + 0.121, b0 + 0.011),
                                   (cx - 0.121, b1 - 0.011, cx + 0.121, b1 + 0.011), (cx - 0.102, 1.062, cx + 0.102, 1.074)):
                p.plate(rect(a0, e0, a1, e1), wz, "hw:chrome", back, 0.004)
            p.plate(round_rect(cx - 0.094, 0.948, cx + 0.094, 1.056, 0.022, 3), 4.757, "hw:chrome", back, 0.006, region=("dec", "lens_blue" if s < 0 else "lens_red"))
            p.quad((cx, b1 + 0.001, wz + 0.0006), 0.060, 0.018, ("emb", "pierce"))
        # Kussmaul auto-eject with the yellow twist-lock still in it, left rear
        sx, sy = -0.885, 1.745
        p.plate(round_rect(sx - 0.072, sy - 0.060, sx + 0.072, sy + 0.060, 0.008, 2), 4.727, "hw:alu", back, 0.002, region=("dec", "shore"))
        o, d = (sx - 0.008, sy - 0.024, 4.727), unit((0.10, -0.42, 0.90))
        p.lathe([(0.033, 0), (0.033, 0.010), (0.027, 0.014)], o, (0, 0, 1), "hw:dark", 14, (False, True))
        p.lathe([(0.024, 0.006), (0.027, 0.010), (0.027, 0.050), (0.023, 0.054)], o, d, "hw:yellow", 14, (False, True), rfn=lambda q: 1 + 0.03 * math.cos(10 * q))
        p.lathe([(0.021, 0.052), (0.021, 0.084), (0.015, 0.092)], o, d, "hw:white", 12, (False, True))
        p.lathe([(0.012, 0.090), (0.0095, 0.112), (0.0085, 0.135)], o, d, "hw:rubber", 10, (False, True))
        # Steamer-side Pierce oval on the tail
        p.plate([tuple(q) for q in circle(0.0, 0.868, 0.115, 20, 0.032)], proud("B", -0.115, 0.836, 0.115, 0.900), "hw:chrome", back, 0.001, region=("emb", "pierce"))
    return p


CONE_X, CONE_Z, CONE_Y = 0.566, 4.886, 0.7705
CONE_NEST = 0.036


def build_cone(i):
    """28" traffic cone. UVs unroll onto one strip so the collars and both E9 stencils are in the texture."""
    y = CONE_Y + i * CONE_NEST
    p = Part(f"TrafficCone_{i}", (CONE_X, y, CONE_Z))
    u0, v0, u1, v1 = MAT["emb"].uv("cone", 2)
    with p.at(T(CONE_X, y, CONE_Z) @ R(0, (0, 2.5, -3, 1.5, -1)[i], 0)):
        h, r0, r1, n = 0.700, 0.113, 0.026, 16
        ys = [0.030, 0.045, h]
        rs = [0.124] + [lerp(r0, r1, (q - 0.030) / (h - 0.030)) for q in ys[1:]]
        rg = [[(r * math.sin(2 * PI * j / n), q, r * math.cos(2 * PI * j / n)) for j in range(n)] for q, r in zip(ys, rs)]
        p.rings(rg, "emb", cap=(False, False), uv=([0] * 3, [0] * (n + 1)))
        # u round the cone, v up it
        pc = p.pieces[-1]
        loc = (pc.v - p.M[:3, 3]) @ p.M[:3, :3]
        ang = (np.arctan2(loc[:, 0], loc[:, 2]) / (2 * PI) + 0.25) % 1.0
        vv = loc[:, 1] / h
        a = ang[pc.f]
        a = np.where(np.ptp(a, axis=1)[:, None] > 0.5, np.where(a < 0.5, a + 1.0, a), a)
        # the seam column wraps past u1 onto plain orange only outside the stencils, so clamp it there
        pc.uv = np.stack([lerp(u0, u1, np.clip(a, 0, 1)), lerp(v0, v1, vv[pc.f] * 0.98)], -1)
        o = (lerp(u0, u1, 0.5), lerp(v0, v1, 0.02))
        top = rg[-1]
        p.add(top, [tuple(range(n))], "emb", [[(o[0], v1 - 0.004)] * n], facing=(0, 1, 0))
        b, c = 0.145, 0.022
        sq = [(b, -b + c), (b, b - c), (b - c, b), (-b + c, b), (-b, b - c), (-b, -b + c), (-b + c, -b), (b - c, -b)]
        base = [[(x * k, q, z * k) for x, z in sq] for q, k in ((0.0, 1.0), (0.022, 1.0), (0.031, 0.965))]
        p.rings(base, "emb", uv=([o[1]] * 3, [o[0]] * 9))
        p.pieces[-1].uv[:] = o
    return p


# =====================================================================================================================
# 3. HYDRAULIC LADDER RACK (authored stowed; swings about RACK_PIVOT's Z axis)
# =====================================================================================================================

ARM_Z = (-0.060, 4.615)
BEAM_Y = 3.290                    # centre of the cross beams, above the hose-bed walls
LAD_X = (0.440, 0.920)            # ladder rails, inboard and outboard


def build_rack_mount():
    """Fixed half of the hinge: painted brackets on the body at each end of the equipment side."""
    p = Part("LadderRack_BaseMount", RACK_PIVOT)
    px, py, _ = RACK_PIVOT
    with p.at(Mount("R")):
        for z in ARM_Z:
            a = -z
            p.plate(rect(a - 0.046, py - 0.088, a + 0.046, py + 0.088, 0.09), 1.146, "hw:red_rack", Seat("R"), 0.003)
            for da in (-0.034, 0.034):
                for db in (-0.070, 0.070):
                    p.bolt((a + da, py + db, 1.146), (0, 0, 1), 0.008)
            p.box((a, py, 1.170), (0.050, 0.090, 0.052), "hw:red_rack", ch=0.010)
    return p


def build_rack_frame():
    p = Part("LadderRack_Frame", RACK_PIVOT, parent="LadderRack_ArmPivot")
    px, py, _ = RACK_PIVOT
    for e, z in enumerate(ARM_Z):
        out = -1 if e == 0 else 1
        # Rotary hub with the Pierce cap facing out, arm standing off the body, then the beam over the bed
        p.lathe([(0.070, -0.040), (0.074, -0.034), (0.074, 0.034), (0.066, 0.040)], (px, py, z), (0, 0, out), "hw:red_rack", 18)
        p.lathe([(0.058, 0.040), (0.058, 0.046), (0.054, 0.049)], (px, py, z), (0, 0, out), "hw:white", 20, (False, False), face=("emb", "hubcap"))
        ax = px + 0.008
        p.box((ax, (py + BEAM_Y) / 2 + 0.030, z), (0.056, BEAM_Y - py - 0.006, 0.066), "hw:red_rack", ch=0.006)
        p.box(((ax + 0.028 + 0.180) / 2, BEAM_Y, z), (ax + 0.028 - 0.180, 0.050, 0.066), "hw:red_rack", ch=0.006)
        v = [(x, y, z + s) for s in (-0.006, 0.006) for x, y in ((ax - 0.020, BEAM_Y - 0.190), (ax - 0.020, BEAM_Y - 0.020), (ax - 0.230, BEAM_Y - 0.020))]
        p.add(v, [(0, 1, 2), (5, 4, 3), (0, 3, 4, 1), (1, 4, 5, 2), (2, 5, 3, 0)], "hw:red_rack")
        # Lift cylinder alongside the arm
        cx = ax + 0.046
        p.lathe([(0.019, 0), (0.021, 0.006), (0.021, 0.420), (0.016, 0.428)], (cx, py + 0.110, z), (0, 1, 0), "hw:dark", 10)
        p.lathe([(0.010, 0.425), (0.010, 0.690)], (cx, py + 0.110, z), (0, 1, 0), "hw:chrome", 8, (False, False))
        p.box((cx - 0.006, py + 0.822, z), (0.046, 0.046, 0.034), "hw:red_rack")
        p.box((cx - 0.006, py + 0.100, z), (0.046, 0.030, 0.034), "hw:red_rack")
        # Clamp dogs, and the scene light on the arm
        for x in LAD_X:
            p.box((x - 0.030 if x < 0.6 else x + 0.030, BEAM_Y + 0.160, z), (0.010, 0.270, 0.040), "hw:red_rack")
            p.box((x - 0.018 if x < 0.6 else x + 0.018, BEAM_Y + 0.290, z), (0.034, 0.010, 0.040), "hw:steel")
        p.box((ax + 0.034, BEAM_Y - 0.120, z), (0.016, 0.140, 0.056), "hw:chrome")
        p.quad((ax + 0.0428, BEAM_Y - 0.120, z), 0.040, 0.110, ("dec", "headlamp"), R(0, 90))
    # Longitudinal channels tying the two arms, and ladder saddles
    zc, L = sum(ARM_Z) / 2, ARM_Z[1] - ARM_Z[0]
    for x in (0.340, 1.045):
        p.box((x, BEAM_Y + 0.008, zc), (0.040, 0.034, L - 0.060), "hw:red_rack", ch=0.005)
    for z in (0.90, 2.28, 3.66):
        p.box((0.692, BEAM_Y - 0.004, z), (0.690, 0.024, 0.040), "hw:red_rack")
    for z in (0.250, 2.280, 4.300):
        for x in LAD_X:
            p.box((x, BEAM_Y + 0.052, z), (0.044, 0.054, 0.060), "hw:red_rack")
        p.box((0.680, BEAM_Y + 0.018, z), (0.700, 0.020, 0.050), "hw:red_rack")
    p.box((0.110 + 0.070, BEAM_Y + 0.040, ARM_Z[1]), (0.010, 0.060, 0.050), "hw:red_rack")
    return p


def beam(p, x, y, z0, z1, h, w, mat="hw:alu"):
    """Ladder beam: I-section read as a box with a recessed outer web."""
    a, b, q = w / 2, h / 2, h * 0.24
    prof = [(a, -b), (a, -b + q), (a * 0.45, -b + q * 1.3), (a * 0.45, b - q * 1.3), (a, b - q), (a, b), (-a, b), (-a, b - q), (-a * 0.45, b - q * 1.3), (-a * 0.45, -b + q * 1.3), (-a, -b + q), (-a, -b)]
    rg = [[(x + u, y + v, z) for u, v in prof] for z in (z0, z1)]
    n = len(prof)
    v = np.concatenate([np.array(r) for r in rg])
    f = [(j, (j + 1) % n, n + (j + 1) % n, n + j) for j in range(n)]
    for base in (0, n):                       # end caps: two flanges and the web
        f += [(base + 0, base + 1, base + 10, base + 11), (base + 4, base + 5, base + 6, base + 7), (base + 2, base + 3, base + 8, base + 9)]
    ctr = np.array([x, y, (z0 + z1) / 2])
    v2 = v - ctr
    with p.at(T(*ctr)):
        p.add(v2, f[:n], mat)
        for base, s in ((0, -1), (n, 1)):
            p.add(v2[base:base + n], [(0, 1, 10, 11), (4, 5, 6, 7), (2, 3, 8, 9)], mat, facing=(0, 0, s))


def rungs(p, x0, x1, y, zs, r=0.0165):
    for z in zs:
        p.lathe([(r, x0), (r, x1)], (0, y, z), (1, 0, 0), "hw:alu", 6, (False, False))


def build_ladder_14():
    """14 ft straight (roof) ladder, lower of the two, hooks folded at the forward tip."""
    y = BEAM_Y + 0.079 + 0.0365
    z0, z1 = 0.165, 4.432                     # 4.267 m
    p = Part("Ladder_14ft_Roof", (sum(LAD_X) / 2, y, (z0 + z1) / 2), parent="LadderRack_ArmPivot")
    for s, x in zip((-1, 1), LAD_X):
        beam(p, x, y, z0, z1, 0.071, 0.030)
        p.box((x, y, z1 + 0.004), (0.034, 0.075, 0.030), "hw:dark")                                 # butt spurs
        p.box((x, y, z0 - 0.002), (0.033, 0.074, 0.040), "hw:alu")
        p.quad((x + s * 0.0158, y, z1 - 0.060), 0.055, 0.050, ("dec", "tip14"), R(0, 90 * s))
        p.quad((x, y, z1 + 0.0195), 0.030, 0.050, ("dec", "tip14"))
        # Folding roof hook lying along the beam
        hx = x - s * 0.030
        p.sweep(curve([(hx, y, z0 + 0.020), (hx, y, z0 + 0.240), (hx, y + 0.006, z0 + 0.300), (hx - s * 0.030, y + 0.010, z0 + 0.322), (hx - s * 0.064, y + 0.008, z0 + 0.300)], 2),
                ngon(0.0085, 6), "hw:steel")
        p.box((hx + s * 0.006, y, z0 + 0.060), (0.030, 0.034, 0.050), "hw:steel")
    n = 13
    rungs(p, LAD_X[0], LAD_X[1], y, [lerp(z0 + 0.14, z1 - 0.18, i / (n - 1)) for i in range(n)])
    return p


def build_ladder_24():
    """24 ft two-section extension ladder nested: bed section below, fly above, halyard and pawls."""
    y = BEAM_Y + 0.079 + 0.073 + 0.004 + 0.040
    z0, z1 = 0.060, 4.560
    p = Part("Ladder_24ft_Ext", (sum(LAD_X) / 2, y, (z0 + z1) / 2), parent="LadderRack_ArmPivot")
    yf = y + 0.076
    x0, x1 = LAD_X
    f0, f1 = x0 + 0.040, x1 - 0.040
    for s, x in zip((-1, 1), LAD_X):
        beam(p, x, y, z0, z1, 0.078, 0.032)
        p.box((x, y, z1 + 0.004), (0.036, 0.082, 0.034), "hw:dark")
        p.quad((x + s * 0.0168, y, z1 - 0.070), 0.062, 0.056, ("dec", "tip24"), R(0, 90 * s))
        p.quad((x, y, z1 + 0.0215), 0.032, 0.056, ("dec", "tip24"))
        p.quad((x + s * 0.0168, y, 3.980), 0.150, 0.036, ("dec", "duo"), R(0, 90 * s))
        xf = f0 if s < 0 else f1
        beam(p, xf, yf, z0 - 0.050, z1 - 0.170, 0.066, 0.028)
        for z in (z0 + 0.30, z1 - 0.34):                                                            # slide guides
            p.box((x - s * 0.018, y + 0.044, z), (0.050, 0.014, 0.090), "hw:steel")
        p.box((xf - s * 0.022, yf - 0.016, z1 - 0.260), (0.020, 0.052, 0.100), "hw:dark")   # pawls
    n = 14
    rungs(p, x0, x1, y, [lerp(z0 + 0.13, z1 - 0.15, i / (n - 1)) for i in range(n)])
    rungs(p, f0, f1, yf, [lerp(z0 + 0.10, z1 - 0.31, i / (n - 2)) for i in range(n - 1)], 0.0150)
    # Halyard over the pulley at the bed section's tip, tied off on a rung
    xm = (x0 + x1) / 2 + 0.030
    zp = z0 + 0.13
    p.lathe([(0.030, -0.011), (0.022, -0.004), (0.022, 0.004), (0.030, 0.011)], (xm, y + 0.044, zp), (1, 0, 0), "hw:steel", 12)
    for dy, za in ((0.026, zp - 0.006), (0.000, zp + 0.010)):
        p.sweep([(xm, y + 0.044 + dy - 0.004, za), (xm + 0.010, y + 0.036 + dy, 2.2), (xm, y + 0.030 + dy, z1 - 0.20)], ngon(0.0055, 5), "hw:rope", cap=False)
    k = z1 - 0.15
    p.sweep(curve([(xm, y + 0.050, k - 0.05), (xm + 0.014, y + 0.026, k + 0.016), (xm - 0.012, y - 0.022, k + 0.010), (xm - 0.014, y - 0.010, k - 0.022), (xm + 0.014, y + 0.026, k - 0.016),
                   (xm + 0.030, y + 0.012, k + 0.026), (xm + 0.022, y - 0.034, k + 0.022)], 2), ngon(0.0065, 5), "hw:rope")
    return p


def build_poles():
    """Two yellow fibreglass pike poles and a steel New York hook lying on the beams beneath the ladders, heads to the rear."""
    y = BEAM_Y + 0.0285 + 0.0165
    xs = (0.580, 0.650, 0.770)
    p = Part("Rack_PikePoles_NYHook", (0.667, y, 2.60), parent="LadderRack_ArmPivot")
    for i, x in enumerate(xs[:2]):
        z0, z1 = 1.980 + 0.05 * i, 4.400 + 0.05 * i
        p.lathe([(0.0165, 0), (0.0165, z1 - z0)], (x, y, z0), (0, 0, 1), "hw:fiberglass", 9)
        p.lathe([(0.0180, 0), (0.0180, 0.154)], (x, y, z0 - 0.004), (0, 0, 1), "hw:rubber", 9)
        p.lathe([(0.0175, 0), (0.0200, 0.006), (0.0200, 0.085), (0.0120, 0.110), (0.0085, 0.190), (0.0015, 0.255)], (x, y, z1 - 0.030), (0, 0, 1), "hw:dark", 10)
        hk = curve([(x, y, z1 + 0.085), (x + 0.018, y - 0.004, z1 + 0.118), (x + 0.036, y - 0.006, z1 + 0.108), (x + 0.040, y - 0.006, z1 + 0.062)], 2)
        p.sweep(hk, ngon(0.0075, 6), "hw:dark", scale=np.linspace(1, 0.35, len(hk)))
    # NY roof hook: solid steel shaft, chisel hook head, pry butt
    x, z0, z1 = xs[2], 2.420, 4.420
    p.lathe([(0.0125, 0), (0.0125, z1 - z0)], (x, y, z0), (0, 0, 1), "hw:steel", 10)
    p.lathe([(0.0150, 0.40), (0.0150, 0.57)], (x, y, z0), (0, 0, 1), "hw:rubber", 10)
    p.sweep([(x, y, z1 - 0.02), (x, y, z1 + 0.090), (x, y, z1 + 0.170)], [(0.020, -0.010), (0.020, 0.010), (-0.020, 0.010), (-0.020, -0.010)], "hw:dark", up=(0, 1, 0), scale=[0.8, 1.0, 0.45])
    hk = curve([(x, y, z1 + 0.060), (x + 0.050, y, z1 + 0.072), (x + 0.076, y, z1 + 0.046), (x + 0.080, y, z1 + 0.004)], 2)
    p.sweep(hk, [(0.014, -0.007), (0.014, 0.007), (-0.014, 0.007), (-0.014, -0.007)], "hw:dark", up=(0, 1, 0), scale=np.linspace(1, 0.35, len(hk)))
    p.sweep([(x, y, z0 + 0.01), (x, y - 0.002, z0 - 0.060), (x, y - 0.006, z0 - 0.110)], [(0.022, -0.009), (0.022, 0.009), (-0.022, 0.009), (-0.022, -0.009)], "hw:dark", up=(0, 1, 0), scale=[0.7, 1.0, 0.8])
    for z in (2.560, 4.300):                            # one webbing keeper across all three
        p.box(((xs[0] + xs[2]) / 2, y + 0.0185, z), (xs[2] - xs[0] + 0.046, 0.003, 0.034), "hw:webbing")
        for x in (xs[0] - 0.0215, xs[2] + 0.0215):
            p.box((x, y + 0.001, z), (0.003, 0.038, 0.034), "hw:webbing")
    return p


# =====================================================================================================================
# 4. FRONT, EMBLEMS, WREATH, CAB
# =====================================================================================================================

def build_wreath():
    """Douglas fir ring on the grille: bumpy green core, three rings of needle sprigs, cones, berries and a bow."""
    c = np.array((0.0, 1.520))
    rng = np.random.default_rng(1883)
    m = Mount("F")
    back = max(SHELL.out("F", c[0] + 0.15 * math.cos(q), c[1] + 0.15 * math.sin(q), 0.05) for q in np.linspace(0, 2 * PI, 24))
    w0 = back + 0.0365
    p = Part("Holiday_Wreath", (0.0, c[1], -w0))
    Rm = 0.134
    with p.at(m):
        n = 20
        rg = []
        for i in range(n):
            a = 2 * PI * i / n
            e = np.array([math.cos(a), math.sin(a), 0])
            r = 0.034 * (1 + 0.12 * math.sin(5 * a) + 0.10 * rng.random())
            rg.append([np.array([*c, w0]) + e * (Rm + r * math.cos(t)) + np.array([0, 0, r * math.sin(t)]) for t in np.arange(5) / 5 * 2 * PI])
        p.rings(rg, "hw:twig", loop=True)
        # Sprigs: bent two-segment cards, swirling one way round the ring
        for ring, (count, rad, lift, tilt, L, q0, q1) in enumerate(((38, 0.022, 0.008, 16, 0.086, 30, 62), (34, 0.014, 0.034, 26, 0.088, 8, 40), (34, -0.004, 0.044, 14, 0.090, -14, 16),
                                                                    (32, -0.022, 0.026, 30, 0.070, -58, -28))):
            for k in range(count):
                a = 2 * PI * (k + rng.uniform(-0.3, 0.3)) / count
                e, t = np.array([math.cos(a), math.sin(a), 0]), np.array([-math.sin(a), math.cos(a), 0])
                q = math.radians(rng.uniform(q0, q1))
                d = t * math.cos(q) + e * math.sin(q)
                out = math.radians(tilt * rng.uniform(0.5, 1.1))
                d = unit(d * math.cos(out) + np.array([0, 0, 1]) * math.sin(out))
                ln = L * rng.uniform(0.85, 1.12)
                o = np.array([*c, w0]) + e * (Rm + rad) + np.array([0, 0, lift * 0.8])
                s = unit(np.cross(d, (0, 0, 1))) * 0.025
                roll = rng.uniform(-0.5, 0.5)
                s = s * math.cos(roll) + np.cross(d, s) * math.sin(roll)
                mid = o + d * ln * 0.55
                tip = o + d * ln - np.array([0, 0, ln * 0.16])
                u0, v0, u1, v1 = MAT["pine"].uv(f"sprig{(k + ring) % 4}", 3)
                vm = lerp(v0, v1, 0.55)
                p.add([o - s, o + s, mid - s, mid + s, tip - s, tip + s], [(0, 1, 3, 2), (2, 3, 5, 4)], "pine",
                      [((u0, v0), (u1, v0), (u1, vm), (u0, vm)), ((u0, vm), (u1, vm), (u1, v1), (u0, v1))], facing=(0, 0, 1))

        def on_ring(deg, dr=0.0, dw=0.0):
            a = math.radians(deg)
            return np.array([c[0] + (Rm + dr) * math.cos(a), c[1] + (Rm + dr) * math.sin(a), w0 + dw])
        # Pinecones, scales as a ruffled lathe
        for deg, s in ((128, 0.9), (52, 0.9), (262, 1.15), (284, 1.0)):
            o = on_ring(deg, -0.012, 0.040)
            d = unit((math.cos(math.radians(deg * 3)), math.sin(math.radians(deg * 3)) - 0.4, 0.9))
            prof = [(0.008, 0), (0.021, 0.007), (0.015, 0.015), (0.022, 0.020), (0.014, 0.029), (0.018, 0.034), (0.004, 0.052)]
            p.lathe([(r * s, h * s) for r, h in prof], o, d, "hw:cone_wood", 8, rfn=lambda q: 1 + 0.10 * math.cos(3 * q))
        # Winter berries in clusters
        for deg in (150, 20, 350, 215, 240, 312):
            for k in range(3):
                o = on_ring(deg + rng.uniform(-7, 7), rng.uniform(-0.022, 0.026), 0.058 + 0.010 * rng.random())
                r = 0.0095
                p.lathe([(r * 0.5, -r * 0.85), (r, 0.0), (r * 0.5, r * 0.85)], o, (0.2, 0.1, 1), "hw:berry", 6, (False, True))
        # Tartan-red bow at twelve o'clock: two loops, two tails, knot
        o = on_ring(90, 0.004, 0.066)
        for s in (-1, 1):
            loop = curve([o, o + (s * 0.034, 0.030, 0.014), o + (s * 0.078, 0.034, 0.016), o + (s * 0.086, 0.004, 0.012), o + (s * 0.050, -0.010, 0.002), o], 2)
            p.sweep(loop, [(0.017, -0.0009), (0.017, 0.0009), (-0.017, 0.0009), (-0.017, -0.0009)], "hw:ribbon", up=(0, 0, 1), cap=False)
            tail = curve([o, o + (s * 0.020, -0.036, 0.010), o + (s * 0.034, -0.074, 0.004), o + (s * 0.058, -0.112, 0.008)], 2)
            p.sweep(tail, [(0.014, -0.0009), (0.014, 0.0009), (-0.014, 0.0009), (-0.014, -0.0009)], "hw:ribbon", up=(0, 0, 1))
        p.lathe([(0.006, -0.012), (0.015, -0.006), (0.015, 0.006), (0.006, 0.012)], o + (0, 0, 0.006), (1, 0, 0), "hw:ribbon", 8)
    return p


def glyph_solid(p, s, font, height, back, depth, mat, place, steps=2, walls=True):
    """Raised lettering whose back follows the surface. place(x, y) -> (a, b)."""
    P, tris = triangulate(text_outline(s, font, height=height, steps=steps))
    a = np.array([place(*q) for q in P])
    w = np.array([back(*q) for q in a]) + depth
    p.add(np.c_[a, w], tris, mat, facing=(0, 0, 1))
    for c in text_outline(s, font, height=height, steps=steps) if walls else ():
        q = np.array([place(*t) for t in c])
        f = np.array([back(*t) for t in q])
        n = len(q)
        p.add(np.r_[np.c_[q, f + depth], np.c_[q, f]], [(j, n + j, n + (j + 1) % n, (j + 1) % n) for j in range(n)], mat)
        if np.sum(q[:, 0] * np.roll(q[:, 1], -1) - np.roll(q[:, 0], -1) * q[:, 1]) > 0:      # a hole: its walls face inward
            pc = p.pieces[-1]
            pc.f, pc.uv = pc.f[:, ::-1], pc.uv[:, ::-1]


def build_front():
    p = Part("Front_Bell_Q2B_Lights", (0.0, 0.90, -4.62))
    m = Mount("F")
    with p.at(m):
        # Chrome locomotive bell on its bracket, officer side of centre (a = -X, so officer is at negative a)
        bx, bw, by = -0.300, 4.915, 0.884
        bump = max(DRESSED.out("F", a, 0.845, 0.02) for a in (-0.42, -0.36, -0.30, -0.24, -0.18))
        p.plate(rect(-0.425, 0.800, -0.175, 0.876, 0.08), bump + 0.012, "hw:chrome", Seat("F"), 0.003)
        p.box((bx, 0.866, (bump + 5.040) / 2), (0.240, 0.014, 5.040 - bump), "hw:chrome", ch=0.004)
        p.box((bx, 0.838, (bump + 4.985) / 2), (0.120, 0.048, 4.985 - bump), "hw:chrome", ch=0.006)
        p.lathe([(0.048, 0), (0.048, 0.008), (0.020, 0.012), (0.014, 0.030)], (bx, 0.872, bw), (0, 1, 0), "hw:chrome", 12, (False, False))
        prof = [(0.110, 0.006), (0.130, 0.000), (0.134, 0.009), (0.106, 0.048), (0.088, 0.092), (0.081, 0.128), (0.0845, 0.133), (0.079, 0.139), (0.074, 0.194), (0.060, 0.212), (0.026, 0.219)]
        p.lathe(prof, (bx, by + 0.014, bw), (0, 1, 0), "hw:chrome", 21)
        top = by + 0.014 + 0.217
        p.lathe([(0.020, 0), (0.016, 0.016), (0.009, 0.026), (0.009, 0.038), (0.018, 0.048), (0.006, 0.058)], (bx, top, bw), (0, 1, 0), "hw:chrome", 8)
        # Eagle finial: body, head and two swept wings
        ey = top + 0.056
        p.lathe([(0.004, 0), (0.012, 0.014), (0.010, 0.030), (0.006, 0.040), (0.002, 0.048)], (bx, ey, bw), (0, 1, 0.25), "hw:chrome", 6)
        for s in (-1, 1):
            p.add([(bx + s * 0.004, ey + 0.030, bw), (bx + s * 0.040, ey + 0.042, bw - 0.006), (bx + s * 0.056, ey + 0.026, bw - 0.010), (bx + s * 0.030, ey + 0.014, bw - 0.004), (bx + s * 0.006, ey + 0.010, bw),
                   (bx + s * 0.024, ey + 0.026, bw + 0.007)], [(0, 1, 5), (1, 2, 5), (2, 3, 5), (3, 4, 5), (4, 0, 5), (1, 0, 4, 3, 2)], "hw:chrome")
        # Federal Q2B, centred and hung through the bumper face
        qy, r = 0.728, 0.144
        face = max(DRESSED.out("F", a, qy + b, 0.02) for a in (-0.1, 0, 0.1) for b in (-0.08, 0.0, 0.08)) + 0.002
        p.plate(rect(-0.095, qy - 0.080, 0.095, qy + 0.080, 0.09), face + 0.010, "hw:chrome", Seat("F"), 0.003)
        p.lathe([(0.070, 0.009), (0.070, 0.030), (0.112, 0.056), (0.126, 0.072)], (0, qy, face), (0, 0, 1), "hw:chrome", 18, (False, False))
        q0 = face + 0.072
        p.lathe([(x, 0.0200 * i + dz) for i in range(5) for x, dz in ((0.118, 0.0), (r, 0.0100))], (0, qy, q0), (0, 0, 1), "hw:chrome", 18, (False, False))   # stator fins
        qf = q0 + 0.090
        p.lathe([(0.120, 0), (r, 0.004), (r, 0.018), (0.136, 0.025)], (0, qy, qf), (0, 0, 1), "hw:chrome", 24, (False, False), face=("dec", "q2b"))
        # PORTLAND on a raked red fascia between grille and windshield
        b0, b1 = 1.7475, 1.838
        w_lo, w_hi = 4.1665, 4.0480
        n = 9
        xs = np.linspace(-0.400, 0.400, n)
        u0, v0, u1, v1 = MAT["emb"].uv("portland", 2)
        bow = lambda x: 0.006 * (1 - (x / 0.4) ** 2)
        front = [[(x, b, w + bow(x)) for x in xs] for b, w in ((b0, w_lo), (b1, w_hi))]
        v = [q for row in front for q in row]
        f = [(i, i + 1, n + i + 1, n + i) for i in range(n - 1)]
        uv = [[(lerp(u0, u1, (v[i][0] + 0.4) / 0.8), v0 if i < n else v1) for i in q] for q in f]
        p.add(v, f, "emb", uv, facing=(0, 0.6, 1))
        rim = [(x, b0, w_lo + bow(x)) for x in xs] + [(0.400, lerp(b0, b1, t), lerp(w_lo, w_hi, t)) for t in (1 / 3, 2 / 3)] + [(x, b1, w_hi + bow(x)) for x in xs[::-1]] \
            + [(-0.400, lerp(b1, b0, t), lerp(w_hi, w_lo, t)) for t in (1 / 3, 2 / 3)]
        k = len(rim)
        v = rim + [(a, b, min(w - 0.001, d)) for (a, b, w), d in zip(rim, Seat("F").depths(np.array(rim)[:, :2]))]
        p.add(np.r_[v, [[0, (b0 + b1) / 2, 4.0]]], [(i, (i + 1) % k, k + (i + 1) % k, k + i) for i in range(k)], "hw:paint")
        # Red 9 at the top of the windshield (white face, red shade) and on a chrome bumper panel, driver side
        pts = np.array([(a, b, SHELL.out("F", a, b, 0.006)) for a in np.linspace(-0.065, 0.065, 9) for b in np.linspace(2.235, 2.435, 9)])
        rake = np.polyfit(pts[:, 1], pts[:, 2], 1)                 # one flat pane, so the two layers stay parallel
        proud = (pts[:, 2] - np.polyval(rake, pts[:, 1])).max() + 0.0015
        glass = lambda a, b: np.polyval(rake, b) + proud
        glyph_solid(p, "9", SERIF, 0.150, glass, 0.0015, "hw:valve_red", lambda x, y: (x - 0.007, y + 2.335), walls=False)
        glyph_solid(p, "9", SERIF, 0.150, glass, 0.0035, "hw:white", lambda x, y: (x + 0.003, y + 2.339), walls=False)
        bp = max(DRESSED.out("F", a, b, 0.02) for a in np.linspace(0.73, 0.93, 5) for b in (0.68, 0.74, 0.80))
        p.plate(round_rect(0.720, 0.655, 0.940, 0.835, 0.012, 3), bp + 0.006, "hw:chrome", Seat("F"), 0.003)
        glyph_solid(p, "9", SERIF, 0.120, lambda a, b: bp + 0.006, 0.0030, "hw:valve_red", lambda x, y: (x + 0.830, y + 0.748))
        # Quad bezels: blue Whelens officer side, red driver side, headlamps below
        for s, col in ((-1, "lens_blue"), (1, "lens_red")):
            for (cb, hh), lamps in (((1.455, 0.069), (col, col)), ((1.284, 0.063), ("headlamp", "projector"))):
                a0, a1 = sorted((s * 0.566, s * 0.896))
                wf = max(SHELL.out("F", a, b, 0.02) for a in np.linspace(a0, a1, 7) for b in (cb - hh, cb, cb + hh)) + 0.022
                p.plate(round_rect(a0, cb - hh, a1, cb + hh, 0.022, 3), wf, "hw:chrome", Seat("F", False), 0.008)
                for k, name in enumerate(lamps if s > 0 else lamps[::-1]):
                    ca = lerp(a0, a1, 0.27 + 0.46 * k)
                    p.plate(round_rect(ca - 0.068, cb - hh + 0.018, ca + 0.068, cb + hh - 0.018, 0.018, 2), wf + 0.011, "hw:chrome", wf, 0.005, region=("dec", name))
    return p


def rect_grid(a0, b0, a1, b1, na, nb):
    return [[(lerp(a0, a1, i / na), lerp(b0, b1, j / nb), i / na, j / nb) for i in range(na + 1)] for j in range(nb + 1)]


def build_emblems():
    p = Part("Side_PFREmblems", (0.0, 1.50, 0.0))
    for side in "LR":
        m = Mount(side)
        with p.at(m):
            # Front doors: Red Rose Maltese cross, breaking through the belt stripe as on the real doors
            a, b, r = m.a(-3.190), 1.470, 0.280               # clear of the mirror arm
            wf = max(DRESSED.out(side, a + r * f * math.cos(t), b + r * f * math.sin(t), 0.02) for f in (0.1, 0.3, 0.5, 0.7, 0.9, 0.97) for t in np.linspace(0, 2 * PI, 40)) + 0.0015
            p.plate([tuple(q) for q in circle(a, b, r, 32)], wf, "hw:paint", Seat(side, gap=0.0005), 0, region=("emb", "maltese"))
            a0, a1 = sorted((m.a(-3.255), m.a(-3.050)))
            p.skin(side, rect_grid(a0, 1.832, a1, 1.896, 4, 1), ("emb", "enforcer"))
            # Crew doors: mustang crest and gold leaf on Pierce red, over the older generic emblem
            a0, a1 = sorted((m.a(-2.358), m.a(-1.3505)))
            wf = proud(side, a0, 1.345, a1, 1.832, gap=0.002)
            p.plate(rect(a0, 1.345, a1, 1.832, 0.17), wf, "hw:paint", Seat(side), 0, region=("emb", "crew_" + side))
            # PARAMEDIC inside the white belt stripe aft of the rear wheel
            a0, a1 = sorted((m.a(3.225), m.a(4.425)))
            p.skin(side, rect_grid(a0, 1.5855, a1, 1.7355, 14, 2), ("emb", "paramedic"), win=0.024)
    return p


GAUGE_O, GAUGE_PITCH = (-0.620, 1.642, -3.922), -16.0       # engine9_cab_upgrade.gd
DIALS = (("mph", -0.146, 0.004, 0.0630), ("rpm", 0.024, 0.004, 0.0630), ("air", 0.186, 0.045, 0.0370), ("water", 0.186, -0.052, 0.0370))


def build_cab():
    """Driver-view accents (layer 4). Dial faces sit behind the live needles of engine9_cab_upgrade.gd, on their centres and scales."""
    p = Part("Cab_Pierce_Console_Accents", (-0.40, 1.90, -3.90))
    with p.at(T(*GAUGE_O) @ R(GAUGE_PITCH)):
        for name, x, y, r in DIALS:
            p.lathe([(r, 0.0074), (r, 0.0080)], (x, y, 0), (0, 0, 1), "hw:plastic", 24, (False, False), face=("cab", name))
        p.box((-0.2555, 0.052, 0.0095), (0.052, 0.034, 0.006), "hw:plastic")
        p.quad((-0.2555, 0.052, 0.0130), 0.048, 0.029, ("cab", "odo"))
    # Twin overhead rocker panels either side of the CenCom head, hung from the headliner
    for x, name in ((-0.738, "rockers_a"), (0.372, "rockers_b")):
        w, h, q = 0.300, 0.103, 32.0
        with p.at(T(x, 2.530, -3.900)):
            f = R(q)
            c = [(f @ np.array([0, s * h / 2, 0, 1]))[:3] for s in (-1, 1)]
            prof = [(c[0][1], c[0][2]), (c[1][1], c[1][2]), (0.0885, c[1][2] - 0.004), (0.0885, c[0][2] - 0.050), (c[0][1] + 0.012, c[0][2] - 0.040)]
            n = len(prof)
            v = [(s * w / 2, yy, zz) for s in (-1, 1) for yy, zz in prof]
            p.add(v, [tuple(range(n)), tuple(range(2 * n - 1, n - 1, -1))] + [(k, (k + 1) % n, n + (k + 1) % n, n + k) for k in range(n)], "hw:cab_grey")
            with p.at(f):
                p.quad((0, 0, 0.0016), w - 0.006, h - 0.004, ("cab", name))
                for i in range(6):                              # rocker caps, tipped toward whichever half is pressed
                    a = (142 + i * (1024 - 284) / 5) / 1024 * (w - 0.006) - (w - 0.006) / 2
                    p.add([(a + sx * 0.0112, yy, zz) for sx in (-1, 1) for yy, zz in ((-0.0160, 0.0016), (-0.0160, 0.0052), (-0.0050, 0.0030), (-0.0050, 0.0016))],
                          [(0, 1, 2, 3), (7, 6, 5, 4), (0, 4, 5, 1), (1, 5, 6, 2)], "hw:plastic")
    # Command Zone display on a stalk from the dash top, turned to the driver
    o = np.array((0.420, 1.790, -3.940))
    f = T(*o) @ R(-8, -26)
    with p.at(f):
        p.box((0, 0, -0.016), (0.212, 0.160, 0.030), "hw:cab_grey", ch=0.008)
        p.quad((0, 0, 0.0002), 0.204, 0.153, ("cab", "czone"))
    p.sweep(curve([o + (0.010, -0.010, -0.030), o + (0.012, -0.090, -0.046), o + (0.010, -0.188, -0.040)], 3), ngon(0.011, 8), "hw:dark")
    p.lathe([(0.036, 0), (0.036, 0.006), (0.016, 0.014)], (o[0] + 0.010, 1.6005, o[2] - 0.040), (0, 1, 0), "hw:dark", 12)
    # Allison keypad on a wedge at the right end of the gauge binnacle
    with p.at(T(-0.2665, 1.6005, -3.868)):
        w, d, h = 0.058, 0.066, 0.078
        v = [(s * w / 2, y, z) for s in (-1, 1) for y, z in ((0, d / 2), (0.006, d / 2), (h, -d / 2 + 0.006), (h, -d / 2), (0, -d / 2))]
        p.add(v, [(0, 1, 2, 3, 4), (9, 8, 7, 6, 5)] + [(k, (k + 1) % 5, 5 + (k + 1) % 5, 5 + k) for k in range(5)], "hw:cab_grey")
        a, b = np.array((0, 0.006, d / 2)), np.array((0, h, -d / 2 + 0.006))
        mid, L = (a + b) / 2, np.linalg.norm(b - a)
        q = math.degrees(math.atan2(b[2] - a[2], b[1] - a[1]))
        p.quad(mid + unit(np.cross((1, 0, 0), b - a)) * 0.0010, 0.0535, L * 0.95, ("cab", "allison"), R(q))
    return p


def build_parts():
    parts = build_driver_panel() + [build_officer_panel(), build_booster_reel(), build_hose_beds(), build_hydrant_gate(1), build_hydrant_gate(2), build_rear_plate()]
    parts += [build_cone(i) for i in range(5)]
    parts += [build_rack_mount(), build_rack_frame(), build_ladder_24(), build_ladder_14(), build_poles(), build_wreath(), build_front(), build_emblems(), build_cab()]
    return parts


# =====================================================================================================================
# CHECKS
# =====================================================================================================================

def seg_hits_tri(p, q, t, eps=1e-5):
    """Does segment p-q cross triangle t? Touching within eps does not count. All (N, 3) / (N, 3, 3)."""
    e1, e2, d = t[:, 1] - t[:, 0], t[:, 2] - t[:, 0], q - p
    h = np.cross(d, e2)
    a = (e1 * h).sum(1)
    ok = np.abs(a) > 1e-14
    f = 1.0 / np.where(ok, a, 1.0)
    s = p - t[:, 0]
    u = f * (s * h).sum(1)
    k = np.cross(s, e1)
    v = f * (d * k).sum(1)
    w = f * (e2 * k).sum(1)
    L = np.maximum(np.linalg.norm(d, axis=1), 1e-9)
    e = np.minimum(eps * 20 / L, 0.2)
    return ok & (u > eps) & (v > eps) & (u + v < 1 - eps) & (w > e) & (w < 1 - e)


def tris_cross(ta, tb):
    hit = np.zeros(len(ta), bool)
    for k in range(3):
        hit |= seg_hits_tri(ta[:, k], ta[:, (k + 1) % 3], tb) | seg_hits_tri(tb[:, k], tb[:, (k + 1) % 3], ta)
    return hit


def crossing_pairs(A, B, chunk=400):
    """Index pairs of intersecting triangles between two soups."""
    lo, hi = A.min((0, 1)), A.max((0, 1))
    bl, bh = B.min(1), B.max(1)
    near = np.nonzero(((bh >= lo) & (bl <= hi)).all(1))[0]
    if not len(near):
        return np.zeros((0, 2), int)
    bl, bh = bl[near], bh[near]
    al, ah = A.min(1), A.max(1)
    out = []
    for i in range(0, len(A), chunk):
        m = ((ah[i:i + chunk, None] > bl) & (al[i:i + chunk, None] < bh)).all(2)
        ia, ib = np.nonzero(m)
        if not len(ia):
            continue
        ia, ib = ia + i, near[ib]
        hit = tris_cross(A[ia], B[ib])
        out.append(np.stack([ia[hit], ib[hit]], 1))
    return np.concatenate(out) if out else np.zeros((0, 2), int)


def point_cloud(soup, step=0.02):
    """Samples on a triangle soup, no gap wider than about `step`."""
    out = [soup.reshape(-1, 3)]
    L = np.linalg.norm(soup - np.roll(soup, 1, 1), axis=2).max(1)
    for n in np.unique(np.ceil(L / step).astype(int)):
        if n < 2:
            continue
        t = soup[np.ceil(L / step).astype(int) == n]
        n = min(n, 60)
        i, j = np.meshgrid(np.arange(n + 1), np.arange(n + 1))
        ok = i + j <= n
        w = np.stack([i[ok], j[ok], n - i[ok] - j[ok]], 1) / n
        out.append(np.einsum("kv,tvc->tkc", w, t).reshape(-1, 3))
    return np.concatenate(out)


class Cloud:
    """Points in a hash grid, for distance queries up to one cell."""

    def __init__(self, pts, cell=0.012):
        self.cell = cell
        self.lo = np.floor(pts.min(0) / cell).astype(np.int64) - 2
        k = self._key(np.floor(pts / cell).astype(np.int64))
        o = np.argsort(k)
        self.k, self.p = k[o], pts[o]

    def _key(self, c):
        c = c - self.lo
        return (c[:, 0] * 8192 + c[:, 1]) * 8192 + c[:, 2]

    def dist(self, q):
        """Distance from each query point to the cloud; the cell size where nothing is that close."""
        c = np.floor(q / self.cell).astype(np.int64)
        best = np.full(len(q), self.cell)
        for d in np.ndindex(3, 3, 3):
            k = self._key(c + np.array(d) - 1)
            a = np.searchsorted(self.k, k)
            n = np.searchsorted(self.k, k, "right") - a
            i = np.repeat(np.arange(len(q)), n)
            if len(i):
                j = np.arange(len(i)) - np.repeat(np.cumsum(n) - n, n) + a[i]
                np.minimum.at(best, i, np.linalg.norm(q[i] - self.p[j], axis=1))
        return best


def swing_pairs(A, B):
    """Candidate pairs for a rotation about RACK_PIVOT's Z axis: a triangle's Z range and radius range never change."""
    def span(t):
        p = t[..., :2] - np.array(RACK_PIVOT[:2])
        e = np.roll(p, -1, 1) - p
        u = np.clip(-(p * e).sum(2) / np.maximum((e * e).sum(2), 1e-12), 0, 1)
        near = np.linalg.norm(p + u[..., None] * e, axis=2).min(1)
        w = p[..., 0] * e[..., 1] - p[..., 1] * e[..., 0]
        near = np.where((w > 0).all(1) | (w < 0).all(1), 0.0, near)              # the axis passes through it
        return t[..., 2].min(1), t[..., 2].max(1), near, np.linalg.norm(p, axis=2).max(1)
    a, b = span(A), span(B)
    out = []
    for i in range(0, len(A), 200):
        s = slice(i, i + 200)
        m = (a[1][s, None] > b[0]) & (a[0][s, None] < b[1]) & (a[3][s, None] > b[2]) & (a[2][s, None] < b[3])
        x, y = np.nonzero(m)
        out.append(np.stack([x + i, y], 1))
    return np.concatenate(out)


def rotate_rack(soup, deg):
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    o = np.array(RACK_PIVOT)
    return (soup - o) @ np.array([[c, s, 0], [-s, c, 0], [0, 0, 1]]) + o


def check_loose_pieces(part, hull):
    """Every piece must touch the truck or another piece that does (bounding boxes grown by 3 mm)."""
    lo = np.array([p.v.min(0) for p in part.pieces]) - 0.003
    hi = np.array([p.v.max(0) for p in part.pieces]) + 0.003
    touch = ((hi[:, None] >= lo[None]) & (lo[:, None] <= hi[None])).all(2)
    if hull is None:
        seen = np.arange(len(lo)) == 0
    else:
        pts = [point_cloud(p.v[p.f], 0.012) for p in part.pieces]
        d = hull.dist(np.concatenate(pts)) < 0.009
        seen = np.array([c.any() for c in np.split(d, np.cumsum([len(q) for q in pts])[:-1])])
    while True:
        new = touch[seen].any(0) & ~seen
        if not new.any():
            return np.nonzero(~seen)[0]
        seen |= new


# Contacts that are intended: a part covering or wrapping something already on the truck.
# Each holds only inside its box (min, max).
ALLOWED = {
    ("Front_Bell_Q2B_Lights", "Pierce shell"): ("bezels enclose the lamps sculpted into the shell", (-0.92, 1.19, -4.20), (0.92, 1.55, -3.95)),
    ("Side_PFREmblems", "livery kit"): ("the crew-door plate swallows the older emblem", (-1.11, 1.30, -2.37), (1.11, 1.84, -1.34)),
    ("Rear_HoseBeds", "livery kit"): ("a 12 mm sliver of the old hose box stays buried inside the stacks", (-0.745, 2.84, 3.42), (0.745, 2.98, 4.15)),
}
REAL_CAB = "v17_engine9_pierce_cab.glb"           # optional: the live cab and A171 panel of another builder


def run_checks(parts):
    by = {p.name: p for p in parts}
    fails = []

    def need(ok, msg):
        print(f"  [{'ok' if ok else 'FAIL'}] {msg}")
        if not ok:
            fails.append(msg)
    print("\n== PARTS ==")
    print(f"  {'node':28s} {'tris':>6s}  {'mats':>4s}  bounds min -> max (m, visual_pivot space)")
    total = 0
    for p in parts:
        lo, hi = p.bounds()
        total += p.tris()
        print(f"  {p.name:28s} {p.tris():6d}  {len({q.mat for q in p.pieces}):4d}  " + " ".join(f"{v:7.3f}" for v in lo) + "  -> " + " ".join(f"{v:7.3f}" for v in hi))
    names = [p.name for p in parts] + ["LadderRack_ArmPivot"]
    print("\n== STRUCTURE ==")
    need(sorted(names) == sorted(EXPECTED), f"{len(EXPECTED)} named nodes, LadderRack_ArmPivot at {RACK_PIVOT}")
    need(TRI_BUDGET[0] <= total <= TRI_BUDGET[1], f"{total} triangles, budget {TRI_BUDGET[0]}-{TRI_BUDGET[1]}")
    bad = sum(int((np.linalg.norm(np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]), axis=1) < 2e-9).sum()) for t in (p.soup() for p in parts))
    need(bad == 0, f"{bad} degenerate faces")
    dup = 0
    for p in parts:
        for q in p.pieces:
            dup += len(q.f) - len({tuple(sorted(f)) for f in q.f})
    need(dup == 0, f"{dup} duplicate faces")
    need(all(np.isfinite(q.v).all() and np.isfinite(q.uv).all() for p in parts for q in p.pieces), "all coordinates and UVs finite")
    need(all(min(s.w, s.h) >= 1024 and max(s.w, s.h) <= 2048 for s in MAT.values()), "textures: " + ", ".join(f"{s.name} {s.w}x{s.h}" for s in MAT.values()))

    print("\n== FIT AGAINST THE REAL HULL ==")
    shell = OBSTACLES["Pierce shell"]
    lo, hi = shell.min((0, 1)), shell.max((0, 1))
    print("  engine9_exterior_pierce.glb at ENGINE_SCALE: " + " ".join(f"{v:.3f}" for v in lo) + " -> " + " ".join(f"{v:.3f}" for v in hi))
    need(np.allclose(hi - lo, (2.58, 3.08, 9.40), atol=0.02) or np.allclose((hi - lo)[2], 9.40, atol=0.02), "shell measures as engine9_controller.gd scales it")
    outside = [p for p in parts if p.name != "Cab_Pierce_Console_Accents"]
    hull = Cloud(np.concatenate([point_cloud(t, 0.008) for t in OBSTACLES.values()]))
    for p in outside:
        soup = p.soup()
        msg = []
        for k, t in OBSTACLES.items():
            c = crossing_pairs(soup, t)
            n = len(c)
            if not n:
                continue
            x, y = soup[c[:, 0]], t[c[:, 1]]                    # where the boxes of the crossing triangles meet
            lo, hi = np.maximum(x.min(1), y.min(1)), np.minimum(x.max(1), y.max(1))
            why, a, b = ALLOWED.get((p.name, k), ("", (0, 0, 0), (0, 0, 0)))
            stray = ((lo < np.array(a) - 1e-3) | (hi > np.array(b) + 1e-3)).any(1)
            if stray.any():
                need(False, f"{p.name} cuts {k}: {stray.sum()} triangle pairs around {lo[stray].min(0).round(3)} .. {hi[stray].max(0).round(3)}")
            else:
                msg.append(why)
        alone = p.name in RACK_NODES or p.name.startswith(("TrafficCone_", "HydrantGate_"))      # rests on another part of the kit
        if not alone:
            gap = hull.dist(point_cloud(soup, 0.012)).min()
            need(gap < 0.012, f"{p.name}: seated, sampled gap {gap * 1000:.1f} mm" + (f"  ({'; '.join(msg)})" if msg else ""))
        rest = {"Ladder_24ft_Ext": "Ladder_14ft_Roof", "HydrantGate_1": "Rear_HoseBeds", "HydrantGate_2": "Rear_HoseBeds", "LadderRack_Frame": "LadderRack_BaseMount"}.get(p.name, "LadderRack_Frame")
        loose = check_loose_pieces(p, None if p.name.startswith("TrafficCone_") else Cloud(point_cloud(by[rest].soup(), 0.008)) if alone else
                                   Cloud(np.concatenate([hull.p, point_cloud(by[p.parent].soup(), 0.008)])) if p.parent else hull)

        if len(loose):
            need(False, f"{p.name}: {len(loose)} loose pieces, first at {p.pieces[loose[0]].v.mean(0).round(3)}")
    cab = by["Cab_Pierce_Console_Accents"].soup()
    for name in ("engine9_cockpit_aaa.glb", "e9_cab_console_aaa.glb"):
        t = glb_triangles(name)
        if "cockpit" in name:                     # the old gauge cluster already stands half sunk in this slab
            t = t[~((np.ptp(t[..., 1], axis=1) < 1e-4) & (np.abs(t[:, 0, 1] - 1.600) < 2e-3))]
        n = len(crossing_pairs(cab, t))
        need(not n, f"Cab_Pierce_Console_Accents clears {name}" + (f": {n} crossings" if n else ""))
    if (ASSETS / REAL_CAB).exists():
        t = glb_triangles(REAL_CAB)
        t = t[t[..., 2].min(1) > -2.0]           # the A171 panel; the dash is on the cab camera's own layer, never drawn with this kit
        for p in outside:
            if p.name != "DriverPanel_A171_Accents":
                n = len(crossing_pairs(p.soup(), t))
                if n:
                    need(False, f"{p.name} cuts {REAL_CAB}: {n} triangle pairs")
        print(f"  [--] {REAL_CAB} is present: the controller shows its dash and A171 panel instead of Cab_Pierce_Console_Accents and DriverPanel_A171_Accents")
    need(abs(by["TrafficCone_0"].bounds()[0][1] - 0.7695) < 0.004, "bottom cone rests on the tailboard (Y 0.769)")
    for i in (1, 2):
        g = by[f"HydrantGate_{i}"].bounds()[0][1]
        need(abs(g - (BED_Y + 0.0045)) < 0.004, f"HydrantGate_{i} rests on the bed sill ({(g - BED_Y - 0.0045) * 1000:+.1f} mm)")
    samples = {p.name: point_cloud(p.soup(), 0.02) for p in outside if p.name not in RACK_NODES}
    clear = len(fails)
    for (side, u0, u1, y0, y1) in BAYS:
        for name, q in samples.items():
            if side == 0:
                k = (np.abs(q[:, 0]) < u1 + 0.05) & (q[:, 2] > 4.60) & (q[:, 2] < 4.765)
            else:
                k = (q[:, 0] * side > 1.0) & (q[:, 0] * side < 1.130) & (q[:, 2] > u0 - 0.05) & (q[:, 2] < u1 + 0.05)
            k &= (q[:, 1] > y0) & (q[:, 1] < y1 + 0.035)
            if k.any():
                need(False, f"{name} blocks the roll-up door at side {side}, {u0}..{u1}: {q[k].min(0).round(3)} .. {q[k].max(0).round(3)}")
    need(len(fails) == clear, "roll-up doors, hoods and lift bars of all seven bays clear")

    print("\n== LADDER RACK SWING ==")
    static = dict(OBSTACLES)
    static.update({p.name: p.soup() for p in outside if p.name not in RACK_NODES and p.name != "LadderRack_BaseMount"})
    owner_of = np.concatenate([np.full(len(t), i) for i, t in enumerate(static.values())])
    fixed = np.concatenate(list(static.values()))
    fl, fh = fixed[..., :2].min(1), fixed[..., :2].max(1)
    rack = {n: by[n].soup() for n in RACK_NODES}
    steps = np.linspace(0, RACK_LOWER_DEG, 57)
    worst, reach = [], 0.0
    for n, s in rack.items():
        ia, ib = swing_pairs(s, fixed).T
        for deg in steps:
            t = rotate_rack(s, deg)
            reach = max(reach, t[..., 0].max())
            tl, th = t[..., :2].min(1), t[..., :2].max(1)
            m = (th[ia] > fl[ib]).all(1) & (tl[ia] < fh[ib]).all(1)
            a, b = ia[m], ib[m]
            hit = tris_cross(t[a], fixed[b])
            for k in np.unique(owner_of[b[hit]]):
                c = a[hit][owner_of[b[hit]] == k]
                worst.append((round(float(deg), 1), n, list(static)[k], len(c), t[c].reshape(-1, 3).mean(0).round(3).tolist()))
    for w in worst[:8]:
        print("   ", w)
    need(not worst, f"rack clears the truck and its equipment at all {len(steps)} poses from stowed to {RACK_LOWER_DEG:.0f} deg")
    low = {n: rotate_rack(s, RACK_LOWER_DEG) for n, s in rack.items()}
    for n in RACK_NODES[1:]:
        l, h = low[n].min((0, 1)), low[n].max((0, 1))
        print(f"    lowered {n:24s} X {l[0]:.2f}..{h[0]:.2f}  Y {l[1]:.2f}..{h[1]:.2f}  centre height {(l[1] + h[1]) / 2:.2f} m")
    mid = np.mean([(low[n].min((0, 1)) + low[n].max((0, 1)))[1] / 2 for n in RACK_NODES[1:]])
    need(1.0 <= mid <= 1.4, f"lowered rack centred at {mid:.2f} m, widest reach during the swing X = {reach:.2f} m")
    need(min(low[n].min((0, 1))[1] for n in RACK_NODES) > 0.15, "lowered rack stays clear of the ground")
    need(min(low[n].min((0, 1))[0] for n in RACK_NODES[1:]) > 1.25, "lowered equipment stands outboard of the body")
    top = max(s[..., 1].max() for s in rack.values())
    need(top < 4.20, f"travel height {top:.2f} m (Bay 1 opening is clear to 4.40 m)")

    print("\n== [gd] HOSE INLETS ==")
    owner = {"driver_0": "Preconnect_Driver_Panel", "officer_0": "Preconnect_Officer_Panel", "officer_1": "Preconnect_Officer_Panel", "booster_0": "Booster_Reel_Officer",
             "rear_175": "Rear_HoseBeds", "rear_250": "Rear_HoseBeds", "rear_hydrant_1": "HydrantGate_1", "rear_hydrant_2": "HydrantGate_2"}
    for k, pos in INLETS.items():
        d = np.linalg.norm(point_cloud(by[owner[k]].soup(), 0.01) - pos, axis=1).min()
        need(d < 0.11, f"{k:15s} {pos}  {d * 1000:.0f} mm from {owner[k]}")

    print(f"\n{'DRY RUN PASSED' if not fails else 'DRY RUN FAILED: ' + str(len(fails)) + ' problem(s)'}   {total} triangles, {len(EXPECTED)} nodes")
    return not fails


# =====================================================================================================================
# BLENDER EXPORT
# =====================================================================================================================

def to_blender(v):
    """Godot Y-up -> Blender Z-up."""
    return np.stack([v[:, 0], -v[:, 2], v[:, 1]], 1)


def pack_image(name, arr, data, tmp):
    h, w, c = arr.shape
    img = bpy.data.images.new(name, w, h, alpha=c == 4)
    if data:
        img.colorspace_settings.name = "Non-Color"
    px = np.ones((h, w, 4), np.float32)
    px[..., :c] = np.flipud(np.clip(arr, 0, 1))
    img.pixels.foreach_set(px.ravel())
    img.update()
    path = tmp / f"{name}.png"
    img.filepath_raw = str(path)
    img.file_format = "PNG"
    img.save()
    bpy.data.images.remove(img)
    img = bpy.data.images.load(str(path))
    img.name = name
    if data:
        img.colorspace_settings.name = "Non-Color"
    img.pack()
    return img


def make_material(key, sheet, tmp):
    m = bpy.data.materials.new("E9R_" + sheet.name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out, b = nt.nodes.new("ShaderNodeOutputMaterial"), nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(b.outputs["BSDF"], out.inputs["Surface"])
    m.use_backface_culling = key != "pine"           # needle cards show both sides

    def image(suffix, arr, data):
        t = nt.nodes.new("ShaderNodeTexImage")
        t.image = pack_image(f"e9r_{sheet.name.lower()}_{suffix}", arr, data, tmp)
        return t
    alb = image("albedo", sheet.rgb if sheet.alpha is None else np.dstack([sheet.rgb, sheet.alpha]), False)
    nt.links.new(alb.outputs["Color"], b.inputs["Base Color"])
    if sheet.alpha is not None:                      # exported as alphaMode MASK, cutoff 0.5
        gt = nt.nodes.new("ShaderNodeMath")
        gt.operation = "GREATER_THAN"
        gt.inputs[1].default_value = 0.5
        nt.links.new(alb.outputs["Alpha"], gt.inputs[0])
        nt.links.new(gt.outputs["Value"], b.inputs["Alpha"])
    sep = nt.nodes.new("ShaderNodeSeparateColor")
    nt.links.new(image("orm", sheet.orm(), True).outputs["Color"], sep.inputs["Color"])
    nt.links.new(sep.outputs["Green"], b.inputs["Roughness"])
    nt.links.new(sep.outputs["Blue"], b.inputs["Metallic"])
    if sheet.height is not None:
        nm = nt.nodes.new("ShaderNodeNormalMap")
        nt.links.new(image("normal", sheet.normal(), True).outputs["Color"], nm.inputs["Color"])
        nt.links.new(nm.outputs["Normal"], b.inputs["Normal"])
    if sheet.emissive:
        nt.links.new(image("emission", sheet.emit, False).outputs["Color"], b.inputs["Emission Color"])
        b.inputs["Emission Strength"].default_value = 1.6
    return m


def make_object(part, mats, root):
    keys = sorted({q.mat for q in part.pieces})
    v, f, uv, mi, base = [], [], [], [], 0
    for q in part.pieces:
        v.append(q.v - part.origin)
        f.append(q.f + base)
        uv.append(q.uv)
        mi.append(np.full(len(q.f), keys.index(q.mat)))
        base += len(q.v)
    v, f, uv, mi = to_blender(np.concatenate(v)), np.concatenate(f), np.concatenate(uv), np.concatenate(mi)
    me = bpy.data.meshes.new(part.name)
    me.from_pydata(v.tolist(), [], f.tolist())
    assert len(me.polygons) == len(f), f"{part.name}: Blender dropped faces"
    me.uv_layers.new(name="UVMap").data.foreach_set("uv", uv.reshape(-1).astype(np.float32))
    me.polygons.foreach_set("material_index", mi.astype(np.int32))
    for k in keys:
        me.materials.append(mats[k])
    bm = bmesh.new()
    bm.from_mesh(me)
    for face in bm.faces:
        face.smooth = True
    limit = math.radians(SHARP_DEG)
    for e in bm.edges:
        e.smooth = len(e.link_faces) == 2 and e.calc_face_angle(0.0) <= limit
    bm.to_mesh(me)
    bm.free()
    ob = bpy.data.objects.new(part.name, me)
    bpy.context.scene.collection.objects.link(ob)
    place(ob, part.origin, root)
    return ob


def place(ob, origin, parent):
    """Parents without any rotation or scale, so location is a plain offset between origins."""
    ob["origin"] = [float(x) for x in origin]
    o = np.array(origin, float)
    if parent is not None:
        ob.parent = parent
        o = o - np.array(parent["origin"])
    ob.location = (o[0], -o[2], o[1])


def empty(name, origin, parent):
    ob = bpy.data.objects.new(name, None)
    bpy.context.scene.collection.objects.link(ob)
    place(ob, origin, parent)
    return ob


def export(parts):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    with tempfile.TemporaryDirectory(prefix="e9r_") as tmp:
        mats = {k: make_material(k, s, Path(tmp)) for k, s in MAT.items()}
        root = empty("Engine9_RealEquipment", (0, 0, 0), None)
        made = {"LadderRack_ArmPivot": empty("LadderRack_ArmPivot", RACK_PIVOT, root)}
        for p in parts:                                  # parents precede their children in build_parts()
            made[p.name] = make_object(p, mats, made[p.parent] if p.parent else root)
        for ob in bpy.context.scene.objects:             # helper property must not end up in the GLB's extras
            del ob["origin"]
        bpy.context.view_layer.update()
        bpy.ops.export_scene.gltf(filepath=str(OUT_GLB), export_format="GLB", export_yup=True, export_materials="EXPORT")
    verify_glb(parts)


def verify_glb(parts):
    """Reads the file back: names, hierarchy, triangle count, bounds and material modes."""
    g, blob = read_glb(OUT_GLB)
    idx = {n.get("name"): i for i, n in enumerate(g["nodes"])}
    missing = [n for n in EXPECTED if n not in idx]
    assert not missing, f"missing nodes in GLB: {missing}"
    kids = {g["nodes"][c]["name"] for c in g["nodes"][idx["LadderRack_ArmPivot"]].get("children", ())}
    assert kids == set(RACK_NODES), f"LadderRack_ArmPivot children: {kids}"
    assert np.allclose(g["nodes"][idx["LadderRack_ArmPivot"]]["translation"], RACK_PIVOT, atol=1e-4)
    tris = sum(g["accessors"][pr["indices"]]["count"] // 3 for m in g["meshes"] for pr in m["primitives"])
    want = sum(p.tris() for p in parts)
    assert abs(tris - want) <= 8, f"{tris} triangles in the GLB, {want} built"
    soup = glb_triangles(OUT_GLB.name)
    lo, hi = np.min([p.bounds()[0] for p in parts], 0), np.max([p.bounds()[1] for p in parts], 0)
    assert np.allclose(soup.min((0, 1)), lo, atol=2e-3) and np.allclose(soup.max((0, 1)), hi, atol=2e-3), "bounds moved during export"
    for m in g["materials"]:
        assert "baseColorTexture" in m["pbrMetallicRoughness"] and "metallicRoughnessTexture" in m["pbrMetallicRoughness"], f"{m['name']} lost a texture"
        assert (m.get("alphaMode", "OPAQUE") == "MASK") == (m["name"] == "E9R_Pine"), f"{m['name']}: alphaMode {m.get('alphaMode')}"
    surfaces = sum(len(m["primitives"]) for m in g["meshes"])
    print(f"[E9R] {OUT_GLB.name}: {OUT_GLB.stat().st_size / 1e6:.1f} MB, {tris} triangles, {len(idx)} nodes, {surfaces} surfaces, {len(g['materials'])} materials")


def render(out_dir):
    """Eight Cycles views of the kit on the dressed truck, with the rack stowed and lowered."""
    from mathutils import Matrix, Vector
    out_dir.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene

    def load(name, off=(0, 0, 0), scale=None):
        before = set(bpy.data.objects)
        bpy.ops.import_scene.gltf(filepath=str(ASSETS / name))
        new = [o for o in bpy.data.objects if o not in before]
        m = Matrix.Translation((off[0], -off[2], off[1]))
        if scale is not None:
            m = m @ Matrix.Diagonal((scale[0], scale[2], scale[1], 1.0))
        for o in new:
            if o.parent is None:
                o.matrix_world = m @ o.matrix_world
        return {o.name: o for o in new}
    load("engine9_exterior_pierce.glb", scale=ENGINE_SCALE)
    load("pfr_engine9_livery_kit.glb")
    load("e9_pump_panel_aaa.glb", (-1.10, 1.35, -1.15))
    load("e9_crosslay_hosebed.glb", (0, 2.845, 0.36))
    load("v15_e9_rear_body_mass.glb", (0, 0.2, 0))
    kit = load(OUT_GLB.name)
    sc.render.engine = "CYCLES"
    try:
        prefs = bpy.context.preferences.addons["cycles"].preferences
        prefs.compute_device_type = "METAL"
        prefs.get_devices()
        for dev in prefs.devices:
            dev.use = dev.type == "METAL"
        sc.cycles.device = "GPU"
    except Exception:
        pass
    sc.cycles.samples = 28
    sc.cycles.use_denoising = True
    sc.render.resolution_x, sc.render.resolution_y = 960, 640
    sc.render.image_settings.file_format = "PNG"
    world = bpy.data.worlds.new("Bay")
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs[0].default_value = (0.62, 0.66, 0.72, 1)
    world.node_tree.nodes["Background"].inputs[1].default_value = 0.8
    sc.world = world
    bpy.ops.mesh.primitive_plane_add(size=60)
    floor = bpy.data.materials.new("BayFloor")
    floor.use_nodes = True
    floor.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.30, 0.29, 0.27, 1)
    floor.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = 0.55
    bpy.context.active_object.data.materials.append(floor)
    bv = lambda p: Vector((p[0], -p[2], p[1]))
    for loc, tgt, e, sx, sy in (((0, 6.5, 0), (0, 0, 0), 900, 3, 10), ((6, 4, -6), (0, 1.5, -2), 700, 3, 3), ((-6, 4, 5), (0, 1.5, 2), 700, 3, 3), ((6, 3.5, 5), (0, 1.5, 2), 500, 3, 3)):
        ld = bpy.data.lights.new("Softbox", "AREA")
        ld.shape, ld.size, ld.size_y, ld.energy = "RECTANGLE", sx, sy, e
        lo = bpy.data.objects.new("Softbox", ld)
        lo.location = bv(loc)
        lo.rotation_euler = (bv(tgt) - lo.location).to_track_quat("-Z", "Y").to_euler()
        sc.collection.objects.link(lo)
    cam = bpy.data.objects.new("Cam", bpy.data.cameras.new("Cam"))
    sc.collection.objects.link(cam)
    sc.camera = cam
    arm = kit["LadderRack_ArmPivot"]
    arm.rotation_mode = "XYZ"
    for name, eye, tgt, mm, low in (
            ("01_front", (1.6, 1.9, -8.6), (0, 1.5, -4.4), 50, 0), ("02_officer_34", (6.2, 2.4, -7.2), (0.2, 1.7, -1.2), 35, 0),
            ("03_officer_panel", (4.0, 1.9, -1.05), (1.1, 1.8, -1.05), 42, 0), ("04_driver_panel", (-4.0, 1.9, -1.2), (-1.1, 1.8, -1.2), 42, 0),
            ("05_rear", (0.0, 2.1, 9.6), (0, 2.0, 4.6), 42, 0), ("06_rear_officer_34", (4.2, 2.9, 9.0), (0.4, 1.9, 3.6), 38, 0),
            ("07_rack_lowered", (7.0, 2.4, 7.0), (1.2, 1.7, 2.0), 35, 1), ("08_driver_side", (-9.0, 2.0, -1.0), (0, 1.6, 0.0), 35, 0)):
        arm.rotation_euler = (0, -math.radians(RACK_LOWER_DEG) * low, 0)      # Godot +Z is Blender -Y
        cam.location = bv(eye)
        cam.rotation_euler = (bv(tgt) - cam.location).to_track_quat("-Z", "Y").to_euler()
        cam.data.lens = mm
        sc.render.filepath = str(out_dir / f"e9_real_{name}.png")
        bpy.ops.render.render(write_still=True)
        print(f"[E9R] rendered {sc.render.filepath}")


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else ([] if bpy else sys.argv[1:])
    ap = argparse.ArgumentParser(description="Engine 9 real equipment kit")
    ap.add_argument("--dry-run", action="store_true", help="build and check everything in NumPy, write nothing")
    ap.add_argument("--render", metavar="DIR", type=Path, help="render inspection views after the export")
    args = ap.parse_args(argv)
    if bpy is None and not args.dry_run:
        ap.error("the export needs Blender; outside it only --dry-run works")
    load_truck()
    MAT.update({k: f() for k, f in SHEETS.items()})
    parts = build_parts()
    ok = run_checks(parts)
    if args.dry_run or not ok:
        sys.exit(0 if ok else 1)
    export(parts)
    if args.render:
        render(args.render)


if __name__ == "__main__":
    main()
