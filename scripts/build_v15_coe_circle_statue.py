#!/usr/bin/env python3
"""
V15-C3: Coe Circle (NE Cesar E Chavez Blvd & NE Glisan St) and the 1910 Laurelhurst entry gates.

Exports godot_sim/assets_v4/v15_coe_circle_monument.glb. Every root node stands on y = 0:
    JoanOfArc_Statue       gilded bronze after Fremiet, faces Godot +Z (south, as the real one does)
    CoeCircle_Pedestal     three granite steps, panelled dado, cornice, four bronze plaques
    CoeCircle_Island       the whole 58.4 m island, moulded to the game's own terrain and kerb line
    Heritage_Lamp          double-acorn cast-iron lamp (one mesh, mounted four times)
    Laurelhurst_Gate_Pier  sandstone pier, footway arch and minor pier (one mesh, mounted six times)

The horse and rider are signed-distance sculptures: meshed fine with OpenVDB, decimated, then the fine surface is
baked back as normal and occlusion maps. Patina is painted from the occlusion.

Run:
    /Applications/Blender.app/Contents/MacOS/Blender --background --python-exit-code 1 \
        --python scripts/build_v15_coe_circle_statue.py [-- --statue-only | --shots | --keep]
"""

import json
import math
import random
import shutil
import struct
import sys
import zlib
from pathlib import Path

import bmesh
import bpy
import numpy as np
import openvdb
from mathutils import Matrix, Vector

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "godot_sim" / "assets_v4" / "v15_coe_circle_monument.glb"
TMP = Path("/tmp/v15c3_build")
SIZE = 1024
TRI_BUDGET = 28000
V = lambda *p: np.array(p, dtype=np.float64)


# ============================================================================== signed-distance sculpting

class Sculpt:
    """Dense distance grid. Each primitive only touches its own bounding box."""

    def __init__(self, lo, hi, h):
        self.lo, self.h = np.array(lo, float), h
        self.n = np.ceil((np.array(hi) - self.lo) / h).astype(int) + 1
        self.f = np.full(self.n, 1.0, np.float32)

    def _sub(self, lo, hi):
        a = np.clip(np.floor((np.array(lo) - self.lo) / self.h).astype(int), 0, self.n)
        b = np.clip(np.ceil((np.array(hi) - self.lo) / self.h).astype(int) + 1, 0, self.n)
        sl = tuple(slice(i, j) for i, j in zip(a, b))
        ax = [(self.lo[i] + self.h * np.arange(a[i], b[i])).astype(np.float32) for i in range(3)]
        return sl, np.meshgrid(*ax, indexing="ij", sparse=True)

    def put(self, fn, lo, hi, k=0.0, cut=False):
        pad = k + 4 * self.h
        sl, p = self._sub(np.array(lo) - pad, np.array(hi) + pad)
        if 0 in self.f[sl].shape:
            return
        a, d = self.f[sl], fn(*p).astype(np.float32)
        if cut:
            a, d = -a, d
        r = np.minimum(a, d)
        if k > 0:
            r = r - np.maximum(k - np.abs(a - d), 0) ** 2 / (4 * k)
        self.f[sl] = -r if cut else r

    def limb(self, pts, radii, k=0.03, squash=1.0, cut=False):
        """Chain of round cones. squash < 1 flattens it across Y."""
        for a, b, ra, rb in zip(pts, pts[1:], radii, radii[1:]):
            a, b = np.array(a, float), np.array(b, float)
            ab, rr = b - a, max(ra, rb)
            den = max(float(ab @ ab), 1e-9)

            def fn(x, y, z):
                t = np.clip(((x - a[0]) * ab[0] + (y - a[1]) * ab[1] + (z - a[2]) * ab[2]) / den, 0, 1)
                return (np.sqrt((x - a[0] - t * ab[0]) ** 2 + ((y - a[1] - t * ab[1]) / squash) ** 2 + (z - a[2] - t * ab[2]) ** 2)
                        - ra - t * (rb - ra)) * min(1.0, 0.5 + squash / 2)
            self.put(fn, np.minimum(a, b) - rr, np.maximum(a, b) + rr, k, cut)

    def blob(self, c, r, k=0.03, rot=None, cut=False):
        """Ellipsoid. rot: 3x3 whose columns are the ellipsoid's axes."""
        c, r = np.array(c, float), np.array(r if np.ndim(r) else [r] * 3, float)
        m = np.eye(3) if rot is None else np.array(rot, float)

        def fn(x, y, z):
            q = [(x - c[0]) * m[0, i] + (y - c[1]) * m[1, i] + (z - c[2]) * m[2, i] for i in range(3)]
            k0 = np.sqrt(sum((q[i] / r[i]) ** 2 for i in range(3)))
            k1 = np.sqrt(sum((q[i] / r[i] ** 2) ** 2 for i in range(3)))
            return k0 * (k0 - 1) / np.maximum(k1, 1e-6)
        R = r.max() if rot is not None else r
        self.put(fn, c - R, c + R, k, cut)

    def strap(self, origin, normal, half, lift, lo, hi, k=0.004):
        """A band of leather lying on whatever is there already: the surface, lifted, between two planes."""
        o, n = np.array(origin, float), np.array(normal, float) / np.linalg.norm(normal)
        sl, p = self._sub(np.array(lo), np.array(hi))
        a = self.f[sl]
        s = np.abs((p[0] - o[0]) * n[0] + (p[1] - o[1]) * n[1] + (p[2] - o[2]) * n[2]) - half
        d = np.maximum(a - lift, s).astype(np.float32)
        # keep the cut ends of the box closed
        for i in range(3):
            d = np.maximum(d, np.abs(p[i] - (lo[i] + hi[i]) / 2) - (hi[i] - lo[i]) / 2 + 2 * self.h)
        self.f[sl] = np.minimum(a, d)

    def mesh(self, name):
        g = openvdb.FloatGrid(0.08)
        band = np.clip(self.f, -0.08, 0.08)
        for ax in range(3):                                   # air all round, so the surface closes
            e = [slice(None)] * 3
            for end in (0, -1):
                e[ax] = end
                band[tuple(e)] = np.maximum(band[tuple(e)], 0.5 * self.h)
        g.copyFromArray(band.astype(np.float32))
        pts, quads = g.convertToQuads(0.0)
        me = bpy.data.meshes.new(name)
        me.from_pydata((pts * self.h + self.lo).tolist(), [], quads[:, ::-1].tolist())
        bm = bmesh.new()
        bm.from_mesh(me)
        # drop floating crumbs
        seen, parts = set(), []
        for v in bm.verts:
            if v in seen:
                continue
            st, comp = [v], []
            seen.add(v)
            while st:
                q = st.pop()
                comp.append(q)
                for e in q.link_edges:
                    o = e.other_vert(q)
                    if o not in seen:
                        seen.add(o)
                        st.append(o)
            parts.append(comp)
        big = max(len(c) for c in parts)
        bmesh.ops.delete(bm, geom=[v for c in parts if len(c) < big * 0.02 for v in c], context="VERTS")
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        bm.to_mesh(me)
        bm.free()
        me.shade_smooth()
        ob = bpy.data.objects.new(name, me)
        bpy.context.scene.collection.objects.link(ob)
        return ob


def spline(pts, n):
    """Catmull-Rom through pts."""
    p = np.array(pts, float)
    p = np.vstack([2 * p[0] - p[1], p, 2 * p[-1] - p[-2]])
    out = []
    for t in np.linspace(0, len(pts) - 1, n):
        i = min(int(t), len(pts) - 2)
        u, (a, b, c, d) = t - i, p[i:i + 4]
        out.append(0.5 * (2 * b + (c - a) * u + (2 * a - 5 * b + 4 * c - d) * u * u + (3 * b - a - 3 * c + d) * u ** 3))
    return np.array(out)


G = 0.16                       # top of the bronze base the hooves stand on


def sculpt_horse(h):
    """Percheron at the walk: near fore lifted, off hind swinging through. Forward +X, left +Y."""
    rng = random.Random(1412)
    s = Sculpt((-1.60, -0.68, -0.05), (1.75, 0.68, 2.92), h)
    z = lambda x, y, q: (x, y, q + G)

    # trunk
    s.blob(z(0.00, 0, 1.38), (0.86, 0.385, 0.415))
    s.blob(z(0.54, 0, 1.44), (0.44, 0.335, 0.47), 0.10)
    s.blob(z(-0.66, 0, 1.47), (0.46, 0.36, 0.41), 0.10)
    s.limb([z(0.48, 0, 1.78), z(0.08, 0, 1.72), z(-0.55, 0, 1.76)], [0.11, 0.09, 0.12], 0.14)
    for y in (-1, 1):
        s.blob(z(-0.66, y * 0.19, 1.44), (0.37, 0.215, 0.40), 0.06)            # croup and thigh
        s.blob(z(-0.90, y * 0.17, 1.34), (0.20, 0.16, 0.34), 0.06)
        s.blob(z(0.86, y * 0.135, 1.40), (0.17, 0.145, 0.22), 0.05)            # breast
        s.limb([z(0.34, y * 0.25, 1.72), z(0.74, y * 0.26, 1.30)], [0.10, 0.13], 0.07)   # shoulder blade
        s.limb([z(0.36, y * 0.29, 1.42), z(0.58, y * 0.27, 1.20)], [0.10, 0.12], 0.05)   # triceps
        for i in range(5):                                                      # a hint of rib
            x = 0.16 - i * 0.105
            s.limb([z(x + .02, y * 0.345, 1.52), z(x - .03, y * 0.375, 1.34), z(x - .01, y * 0.315, 1.16)], [0.02, 0.03, 0.02], 0.05)
        s.limb([z(-0.30, y * 0.33, 1.25), z(-0.52, y * 0.25, 1.12)], [0.06, 0.05], 0.06)   # flank fold
        s.limb([z(-0.48, y * 0.20, 1.80), z(-0.90, y * 0.15, 1.66)], [0.09, 0.08], 0.08)
    s.limb([z(-0.40, 0, 1.96), z(-1.05, 0, 1.80)], [0.030, 0.022], 0.10, cut=True)      # the crease of a draught croup

    # neck, arched and heavy
    s.limb([z(0.56, 0, 1.58), z(0.80, 0, 1.90), z(0.96, 0, 2.15), z(1.10, 0, 2.33), z(1.22, 0, 2.38)],
           [0.36, 0.285, 0.225, 0.165, 0.125], 0.08, squash=0.66)
    s.limb([z(0.30, 0, 1.84), z(0.58, 0, 2.15), z(0.80, 0, 2.38), z(1.02, 0, 2.505), z(1.18, 0, 2.47)],
           [0.06, 0.085, 0.085, 0.075, 0.05], 0.09)                                     # crest
    for y in (-1, 1):
        s.limb([z(1.16, y * .07, 2.24), z(0.98, y * .135, 1.90), z(0.84, y * .16, 1.58)], [0.045, 0.06, 0.07], 0.05)
        s.limb([z(1.10, y * .085, 2.02), z(0.97, y * .105, 1.66)], [0.010, 0.014], 0.05, cut=True)       # jugular groove

    # head, tucked
    poll, u, f = V(1.235, 0, 2.41 + G), V(0.34, 0, -0.94), V(0.94, 0, 0.34)
    H = lambda a, t, y: poll + u * a + f * t + V(0, y, 0)
    s.limb([H(0.0, 0, 0), H(0.28, 0.0, 0)], [0.118, 0.112], 0.05, squash=0.80)
    s.limb([H(0.26, 0.012, 0), H(0.58, 0.008, 0)], [0.100, 0.070], 0.05, squash=0.82)
    s.limb([H(0.04, 0.085, 0), H(0.52, 0.060, 0)], [0.030, 0.022], 0.04)                 # nasal bone
    for y in (-1, 1):
        s.blob(H(0.185, -0.075, y * 0.045), (0.125, 0.060, 0.125), 0.025)                # jowl
        s.limb([H(0.26, 0.012, y * .080), H(0.42, 0.014, y * .060)], [0.016, 0.010], 0.02)     # facial crest
        s.blob(H(0.155, 0.055, y * 0.083), 0.034, 0.022)
        s.blob(H(0.170, 0.052, y * 0.100), (0.020, 0.017, 0.020), 0.0)                   # eye
        s.limb([H(0.135, 0.040, y * .098), H(0.142, 0.072, y * .094)], [0.012, 0.012], 0.010)  # brow
        s.blob(H(0.590, 0.042, y * 0.048), (0.036, 0.024, 0.040), 0.020)
        s.limb([H(0.575, 0.058, y * .078), H(0.612, 0.048, y * .074)], [0.011, 0.014], 0.008, cut=True)  # nostril
        ear = [H(-0.07, 0.000, y * .062), H(-0.14, 0.022, y * .078), H(-0.285, 0.040, y * .066)]
        s.limb(ear, [0.040, 0.041, 0.011], 0.02)
        s.limb([e + f * 0.026 + V(0, y * .010, 0) for e in ear[:2]] + [ear[2] + f * 0.008], [0.014, 0.018, 0.003], 0.006, cut=True)
    s.blob(H(0.610, -0.006, 0), (0.066, 0.064, 0.060), 0.03)
    s.blob(H(0.605, -0.064, 0), (0.046, 0.040, 0.040), 0.02)                             # chin
    for y in (-1, 1):
        s.limb([H(0.50, -0.042, y * .066), H(0.66, -0.034, y * .050)], [0.008, 0.008], 0.008, cut=True)  # mouth

    def hoof(c, pitch, k=0.012):
        """Truncated hoof. c: centre of the sole. pitch > 0 drops the toe."""
        c, q = np.array(c, float), math.radians(pitch)
        ax, up = V(math.cos(q), 0, -math.sin(q)), V(math.sin(q), 0, math.cos(q))

        def fn(x, y, w):
            e, a = (x - c[0]) * up[0] + (w - c[2]) * up[2], (x - c[0]) * ax[0] + (w - c[2]) * ax[2]
            rad = np.sqrt((a + e * 0.42) ** 2 + (y - c[1]) ** 2)
            return np.maximum((rad - (0.112 - 0.26 * e)) * 0.93, np.abs(e - 0.055) - 0.055)
        s.put(fn, c - 0.20, c + 0.20, k)

    def fringe(top, r, drop, n, back):
        """Feathering round the fetlock."""
        for i in range(n):
            a = (i + rng.uniform(-.3, .3)) / n * 2 * math.pi
            d = V(math.cos(a), math.sin(a), 0)
            e = np.array(top) + d * r
            fall = drop * (0.50 - 0.26 * math.cos(a))                                   # long behind, short in front
            s.limb([e + V(0, 0, .05), e + d * .014 + V(back * .3, 0, -fall * .5), e + d * .020 + V(back, 0, -fall)], [0.015, 0.018, 0.011], 0.022)

    # planted off fore
    y = -0.195
    s.limb([z(0.56, y, 1.16), z(0.60, y, 0.90), z(0.61, y, 0.68)], [0.160, 0.112, 0.080], 0.07)
    s.blob(z(0.625, y, 0.655), (0.088, 0.080, 0.092), 0.03)
    s.limb([z(0.605, y, 0.62), z(0.60, y, 0.27)], [0.064, 0.056], 0.03)
    s.limb([z(0.548, y, 0.60), z(0.545, y, 0.28)], [0.026, 0.026], 0.018)
    s.blob(z(0.595, y, 0.225), (0.076, 0.070, 0.072), 0.03)
    s.limb([z(0.61, y, 0.20), z(0.665, y, 0.10)], [0.060, 0.070], 0.03)
    hoof(z(0.69, y, 0.0), 0)
    fringe(z(0.60, y, 0.19), 0.055, 0.135, 15, -0.015)

    # lifted near fore
    y = 0.205
    s.limb([z(0.62, y, 1.20), z(0.88, y, 1.13), z(1.12, y, 1.05)], [0.170, 0.122, 0.086], 0.07)
    s.limb([z(0.66, y + .05, 1.28), z(0.92, y + .04, 1.19)], [0.07, 0.05], 0.05)
    s.blob(z(1.165, y, 1.020), (0.092, 0.082, 0.090), 0.03)
    s.limb([z(1.155, y, 0.98), z(1.075, y, 0.66)], [0.064, 0.056], 0.03)
    s.limb([z(1.100, y, 0.96), z(1.020, y, 0.68)], [0.026, 0.026], 0.018)
    s.blob(z(1.060, y, 0.625), (0.072, 0.070, 0.076), 0.03)
    s.limb([z(1.045, y, 0.60), z(0.975, y, 0.515)], [0.060, 0.068], 0.03)
    hoof(z(0.935, y, 0.415), 52)
    fringe(z(1.035, y, 0.60), 0.050, 0.125, 13, -0.055)

    # planted near hind
    y = 0.205
    s.limb([z(-0.60, y, 1.28), z(-0.66, y, 1.02), z(-0.845, y, 0.74)], [0.225, 0.155, 0.085], 0.08)
    s.limb([z(-0.90, y, 1.05), z(-0.935, y, 0.76)], [0.085, 0.038], 0.05)           # hamstring down to the point of hock
    s.blob(z(-0.862, y, 0.690), (0.090, 0.078, 0.108), 0.03)
    s.blob(z(-0.945, y, 0.750), (0.036, 0.034, 0.050), 0.025)
    s.limb([z(-0.865, y, 0.64), z(-0.850, y, 0.28)], [0.072, 0.061], 0.03)
    s.limb([z(-0.925, y, 0.66), z(-0.910, y, 0.28)], [0.028, 0.027], 0.018)
    s.blob(z(-0.850, y, 0.225), (0.080, 0.073, 0.074), 0.03)
    s.limb([z(-0.835, y, 0.20), z(-0.775, y, 0.10)], [0.062, 0.072], 0.03)
    hoof(z(-0.750, y, 0.0), 0)
    fringe(z(-0.845, y, 0.19), 0.058, 0.135, 15, -0.015)

    # swinging off hind
    y = -0.205
    s.limb([z(-0.56, y, 1.28), z(-0.47, y, 1.02), z(-0.620, y, 0.78)], [0.225, 0.155, 0.086], 0.08)
    s.limb([z(-0.76, y, 1.08), z(-0.710, y, 0.80)], [0.085, 0.038], 0.05)
    s.blob(z(-0.632, y, 0.735), (0.092, 0.078, 0.104), 0.03)
    s.blob(z(-0.715, y, 0.780), (0.036, 0.034, 0.048), 0.025)
    s.limb([z(-0.615, y, 0.69), z(-0.455, y, 0.375)], [0.071, 0.061], 0.03)
    s.limb([z(-0.668, y, 0.665), z(-0.508, y, 0.345)], [0.028, 0.027], 0.018)
    s.blob(z(-0.440, y, 0.330), (0.078, 0.073, 0.076), 0.03)
    s.limb([z(-0.430, y, 0.305), z(-0.395, y, 0.205)], [0.061, 0.070], 0.03)
    hoof(z(-0.395, y, 0.090), 30)
    fringe(z(-0.440, y, 0.300), 0.056, 0.130, 13, -0.030)
    s.limb([z(-0.395, y, 0.10), z(-0.36, y, -0.04)], [0.050, 0.090], 0.04)           # the founder's tuft that carries it

    # tack
    s.strap(z(0.28, 0, 1.3), (1, 0, 0.10), 0.040, 0.014, z(0.05, -.60, 0.85), z(0.50, .60, 1.95))         # girth
    s.strap(z(0.80, 0, 1.52), (0.62, 0, 1), 0.030, 0.015, z(0.28, -.50, 1.20), z(1.25, .50, 1.95))        # breast collar
    s.strap(z(-0.90, 0, 1.50), (0.45, 0, 1), 0.026, 0.014, z(-1.35, -.50, 1.20), z(-0.30, .50, 1.86))     # breeching
    hb = (poll - V(0.35, 0.30, 0.75), poll + V(0.45, 0.30, 0.18))
    s.strap(H(0.075, 0, 0), u + f * 0.25, 0.015, 0.012, poll - V(0.10, 0.30, 0.45), hb[1])                         # browband
    s.strap(H(0.400, 0, 0), u, 0.016, 0.012, poll + V(-0.01, -0.30, -0.75), hb[1])                                    # noseband
    for y in (-1, 1):
        s.limb([H(0.07, -.01, y * .100), H(0.26, -.016, y * .098), H(0.40, -.02, y * .078), H(0.535, -.030, y * .068)], [0.0125] * 4, 0.006)
        s.blob(H(0.540, -0.032, y * .074), (0.032, 0.014, 0.032), 0.004)             # bit boss
        s.blob(H(0.075, 0.000, y * .102), (0.024, 0.014, 0.024), 0.004)
        s.blob(z(0.875, y * .215, 1.475), (0.040, 0.034, 0.040), 0.006)              # collar bosses
        s.blob(z(-0.66, y * .385, 1.392), (0.036, 0.026, 0.036), 0.006)

    # saddlecloth: the back itself, thickened, with a rolled hem and dagged edge
    lo, hi = z(-0.56, -0.60, 1.22), z(0.36, 0.60, 2.05)
    sl, p = s._sub(lo, hi)
    a = s.f[sl]
    hem = z(0, 0, 1.33)[2] + 0.030 * np.cos(p[0] * 2 * math.pi / 0.153)
    wave = 0.006 * np.sin(p[0] * 26 + p[2] * 5)
    edge = np.maximum(np.maximum(hem - p[2], p[0] - 0.30), -0.49 - p[0])
    s.f[sl] = np.minimum(a, np.maximum(a - 0.026 - wave, edge))
    s.f[sl] = np.minimum(s.f[sl], np.sqrt(np.maximum(a - 0.026, 0) ** 2 + np.maximum(np.abs(edge + 0.012) - 0.012, 0) ** 2) - 0.014 + 0.0 * a)

    # mane: two falls of locks off the crest, and a forelock
    crest = spline([z(0.34, 0, 1.94), z(0.58, 0, 2.245), z(0.80, 0, 2.470), z(1.02, 0, 2.580), z(1.20, 0, 2.535)], 27)
    for i, c in enumerate(crest):
        for y in (-1, 1):
            t = i / 26
            L = (0.44 - 0.14 * t) * rng.uniform(.82, 1.12)
            out = 0.155 + 0.05 * (1 - t)
            sw = rng.uniform(-.05, .05)
            pts = spline([c + V(0, y * .006, 0), c + V(-.01, y * .085, -.02), c + V(-.055 + sw * .4, y * out, -L * .48),
                          c + V(-.125 + sw, y * (out + .012), -L * .80), c + V(-.11 + sw * 1.6, y * (out + .004), -L)], 7)
            s.limb(pts, [0.026, 0.031, 0.031, 0.028, 0.023, 0.016, 0.006], 0.012)
    for y in (-.045, -.015, .015, .045):
        s.limb(spline([H(-0.10, 0.02, y * .5), H(-0.02, 0.125, y), H(0.10, 0.120, y * 1.5), H(0.20, 0.098, y * .9)], 6), [0.020, 0.025, 0.025, 0.021, 0.015, 0.005], 0.012)

    # tail
    s.limb([z(-1.02, 0, 1.70), z(-1.17, 0, 1.69), z(-1.27, 0, 1.52), z(-1.33, 0, 1.15)], [0.085, 0.072, 0.066, 0.050], 0.05)
    for i in range(40):
        a = i * 2.39996
        rr = 0.105 * math.sqrt((i + .5) / 40)
        ox, oy = rr * math.cos(a), rr * math.sin(a)
        end, sw = rng.uniform(0.46, 0.70), rng.uniform(-.045, .045)
        pts = spline([z(-1.20 + ox * .4, oy * .4, 1.68), z(-1.300 + ox * .8, oy * .8, 1.46), z(-1.345 + ox * 1.2, oy * 1.25 + sw, 1.15),
                      z(-1.285 + ox * 1.25, oy * 1.3 - sw, 0.84), z(-1.335 + ox * .9, oy * 1.0 + sw, end)], 15)
        s.limb(pts, [0.024 - 0.019 * (k / 14) ** 3 for k in range(15)], 0.006)

    # bronze ground: a shallow rocky slab, hooves sunk a touch
    def slab(x, y, w):
        bump = 0.010 * np.sin(x * 9 + 1.3 * np.sin(y * 7)) * np.cos(y * 11 + x * 3)
        plan = ((np.abs(x + 0.06) / 1.27) ** 5 + (np.abs(y) / 0.56) ** 5) ** 0.2 - 1
        top = G + bump - 0.055 * np.clip(plan + 0.40, 0, 1) / 0.40
        return np.maximum(np.maximum(w - top, -w), plan * 0.52) * 0.9
    s.put(slab, (-1.45, -0.62, 0), (1.30, 0.62, G + 0.02), 0.012)
    return s


POLE = (V(0.110, -0.455, 2.44), V(-0.385, -0.455, 4.46))      # butt and ferrule of the standard, above the bronze base
FIST = POLE[0] + (POLE[1] - POLE[0]) * 0.295


def sculpt_rider(h):
    """Plate armour, bare head, laurel. Built above the base by G, hips over the horse's back."""
    rng = random.Random(1429)
    s = Sculpt((-0.85, -0.68, 1.12), (1.10, 0.68, 3.50), h)
    z = lambda x, y, q: (x - 0.10, y, q + G)

    # trunk
    s.blob(z(0.08, 0, 1.99), (0.175, 0.205, 0.15))
    s.limb([z(0.09, 0, 2.08), z(0.10, 0, 2.24)], [0.135, 0.128], 0.05)
    s.blob(z(0.115, 0, 2.47), (0.165, 0.212, 0.235), 0.05)                          # breastplate
    s.limb([z(0.272, 0, 2.60), z(0.292, 0, 2.42), z(0.235, 0, 2.24)], [0.012, 0.014, 0.010], 0.045)      # its keel
    for y in (-1, 1):
        s.blob(z(0.205, y * 0.088, 2.505), (0.085, 0.088, 0.100), 0.05)
        s.limb([z(0.12, y * .21, 2.30), z(0.245, y * .10, 2.285), z(0.285, 0, 2.30)], [0.013] * 3, 0.006)  # plackart edge
        s.limb([z(0.10, y * .200, 2.655), z(0.215, y * .135, 2.655), z(0.255, 0, 2.625)], [0.012] * 3, 0.006)
    s.limb([z(0.09, 0, 2.66), z(0.095, 0, 2.80)], [0.105, 0.078], 0.03)                # gorget
    for q, r in ((2.700, .098), (2.745, .090), (2.790, .084)):
        ring = [z(0.092 + r * math.cos(a), r * math.sin(a), q + 0.012 * math.cos(a)) for a in np.linspace(0, 2 * math.pi, 17)]
        s.limb(ring, [0.0115] * 17, 0.004)

    # faulds and the mail skirt under them
    def fauld(x, y, w):
        t = np.clip((2.20 + G - w) / 0.24, 0, 1)
        r = np.sqrt(((x - (-0.02)) / (0.155 + 0.10 * t)) ** 2 + (y / (0.155 + 0.115 * t)) ** 2)
        lame = 0.012 * (1 - np.mod(t * 4, 1.0))
        return np.maximum((r - 1) * 0.16 + lame, np.abs(w - (2.08 + G)) - 0.12)
    s.put(fauld, z(-0.20, -0.32, 1.95), z(0.42, 0.32, 2.21), 0.010)
    ring = [z(0.085 + .150 * math.cos(a), .158 * math.sin(a), 2.205) for a in np.linspace(0, 2 * math.pi, 21)]
    s.limb(ring, [0.018] * 21, 0.004)                                                  # sword belt

    # legs: thigh, poleyn with fan plate, greave, pointed sabaton
    for y in (-1, 1):
        hip, knee, ank = V(*z(0.13, y * .17, 1.98)), V(*z(0.50, y * .455, 1.74)), V(*z(0.66, y * .510, 1.265))
        s.limb([hip, hip * .45 + knee * .55 + V(0, y * .01, .03), knee], [0.135, 0.120, 0.088], 0.04)
        for t in (0.42, 0.60, 0.78):                                                   # cuisse lames
            c, d = hip * (1 - t) + knee * t + V(0, 0, .024), (knee - hip) / np.linalg.norm(knee - hip)
            r = 0.131 - 0.045 * (t - .42)
            e1 = np.cross(d, V(0, 0, 1)); e1 /= np.linalg.norm(e1); e2 = np.cross(d, e1)
            s.limb([c + e1 * r * math.cos(a) + e2 * r * math.sin(a) for a in np.linspace(0, 2 * math.pi, 15)], [0.0105] * 15, 0.004)
        s.blob(knee + V(.022, 0, .012), (0.098, 0.090, 0.098), 0.012)
        s.limb([knee + V(.10, 0, .045), knee + V(.112, 0, -.01), knee + V(.085, 0, -.07)], [0.010, 0.014, 0.010], 0.02)
        s.blob(knee + V(.000, y * .090, .005), (0.072, 0.020, 0.078), 0.008)           # fan
        for dz in (.066, -.066):
            s.blob(knee + V(.010, 0, dz), (0.097, 0.090, 0.022), 0.006)
        calf = knee * .55 + ank * .45 + V(-.025, 0, 0)
        s.limb([knee + V(0, 0, -.05), calf, ank], [0.078, 0.084, 0.054], 0.03)
        s.limb([knee + V(.078, 0, -.09), knee * .5 + ank * .5 + V(.070, 0, .0), ank + V(.050, 0, .02)], [0.008, 0.010, 0.008], 0.025)
        toe = ank + V(.285, y * .045, -.085)
        s.blob(ank + V(-.020, 0, -.058), (0.062, 0.050, 0.056), 0.03)
        s.limb([ank + V(.01, 0, -.045), ank + V(.13, y * .018, -.070), toe], [0.056, 0.049, 0.015], 0.02)
        for t in (.25, .45, .65):                                                      # sabaton lames
            c = (ank + V(.01, 0, -.045)) * (1 - t) + toe * t
            r = 0.060 - 0.032 * t
            s.limb([c + V(-.01 * abs(math.sin(a)), r * math.cos(a), r * math.sin(a)) for a in np.linspace(-.3, math.pi + .3, 9)], [0.0090] * 9, 0.004)
        s.limb([ank + V(-.07, 0, -.045), ank + V(-.155, 0, -.040)], [0.012, 0.010], 0.008)      # spur
        s.blob(ank + V(-.168, 0, -.040), (0.024, 0.008, 0.024), 0.004)

    def arm(sh, el, fist, y):
        s.limb([sh, el], [0.078, 0.062], 0.03)
        s.limb([el, el * .45 + fist * .55, fist], [0.062, 0.062, 0.042], 0.02)
        out = el - (sh + fist) / 2
        out /= max(np.linalg.norm(out), 1e-6)
        s.blob(el, 0.076, 0.010)                                                       # couter and its wing
        s.blob(el + out * .030, (0.062, 0.062, 0.062), 0.012)
        s.blob(el + V(.045, y * .045, 0), (0.050, 0.022, 0.055), 0.008)
        d = (fist - el) / np.linalg.norm(fist - el)
        s.limb([fist - d * .145, fist - d * .050], [0.052, 0.074], 0.008)              # flared gauntlet cuff
        s.blob(fist, (0.056, 0.050, 0.056), 0.012)
        for lame, r, drop in ((0, .128, .0), (1, .120, .042), (2, .110, .082)):        # pauldron
            c = sh + V(0, y * (.012 + .020 * lame), .030 - drop)
            s.blob(c, (r, r * .86, r * .74), 0.005)
        s.limb([sh + V(-.10, -y * .03, .085), sh + V(0, -y * .055, .118), sh + V(.10, -y * .03, .085)], [0.016] * 3, 0.008)

    fist_r = FIST + V(0, 0, G)
    arm(V(*z(0.09, -.262, 2.640)), V(*z(0.03, -.520, 2.630)), fist_r, -1)
    hand_l = V(*z(0.42, .120, 2.225))
    arm(V(*z(0.09, .262, 2.640)), V(*z(0.06, .400, 2.310)), hand_l, 1)
    ax = (POLE[1] - POLE[0]) / np.linalg.norm(POLE[1] - POLE[0])
    for i in range(4):                                                                 # fingers closed on the staff
        c = fist_r + ax * (-.036 + .024 * i)
        s.limb([c + V(-.030, .034, 0), c + V(.030, .030, 0), c + V(.046, -.004, 0), c + V(.022, -.036, 0)], [0.0135] * 4, 0.004)
        c = hand_l + V(.012, 0, -.034 + .022 * i)
        s.limb([c + V(-.01, -.046, 0), c + V(.045, -.036, 0), c + V(.050, .018, 0), c + V(.018, .038, 0)], [0.0130] * 4, 0.004)

    # head, chin up
    c = V(*z(0.115, 0, 2.975))
    s.limb([V(*z(0.095, 0, 2.78)), c + V(-.015, 0, -.05)], [0.060, 0.058], 0.02)
    s.blob(c + V(-.010, 0, .030), (0.112, 0.090, 0.112), 0.02)
    s.limb([c + V(.030, 0, -.020), c + V(.060, 0, -.092)], [0.074, 0.036], 0.03, squash=0.92)
    s.limb([c + V(.097, 0, .022), c + V(.124, 0, -.022)], [0.011, 0.0155], 0.012)     # nose
    for y in (-1, 1):
        s.limb([c + V(.096, y * .012, .034), c + V(.082, y * .052, .034)], [0.012, 0.010], 0.014)
        s.blob(c + V(.096, y * .034, .012), (0.018, 0.018, 0.013), 0.014, cut=True)
        s.blob(c + V(.079, y * .034, .012), (0.013, 0.014, 0.010), 0.003)
        s.blob(c + V(.062, y * .046, -.030), (0.030, 0.026, 0.026), 0.02)
    s.limb([c + V(.094, -.022, -.056), c + V(.103, 0, -.054), c + V(.094, .022, -.056)], [0.007, 0.010, 0.007], 0.006)
    s.limb([c + V(.090, -.016, -.070), c + V(.097, 0, -.070), c + V(.090, .016, -.070)], [0.006, 0.009, 0.006], 0.006)
    s.blob(c + V(.074, 0, -.098), (0.022, 0.022, 0.019), 0.016)
    for i in range(46):                                                                # hair, swept back to the collar
        a = math.radians(64 + i * (360 - 128) / 45)
        d, q = V(math.cos(a), math.sin(a), 0), 0.006 if i % 2 else -0.004
        L, tw = rng.uniform(.120, .175), rng.uniform(-.012, .012)
        t = V(-d[1], d[0], 0) * tw
        pts = spline([c + V(-.012, 0, .128) + d * .020, c + V(-.010, 0, .078) + d * (.100 + q), c + V(-.014, 0, -.020) + d * (.108 + q) + t,
                      c + V(-.022, 0, -.085) + d * (.112 + q) - t, c + V(-.026, 0, -L) + d * (.106 + rng.uniform(0, .034)) + t * 2], 12)
        s.limb(pts, [0.0165 - 0.011 * (k / 11) ** 3 for k in range(12)], 0.004)
    for i in range(22):                                                                # laurel
        a = i / 22 * 2 * math.pi
        d, t = V(math.cos(a), .88 * math.sin(a), 0), V(-math.sin(a), .88 * math.cos(a), 0) * (1 if a < math.pi else -1)
        b = c + V(-.008, 0, .066 + .014 * math.cos(a)) + d * .124
        s.limb([b, b - t * .020 + V(0, 0, .016) + d * .008, b - t * .042 + V(0, 0, .030 if i % 2 else .004) + d * .012], [0.008, 0.013, 0.004], 0.003)

    # cape, thrown back over the croup
    def cape(x, y, w):
        t = np.clip((2.74 + G - w) / 0.92, 0, 1)
        xc = -0.095 - 0.47 * t ** 1.5 + 0.10 * (y / 0.3) ** 2 * (1 - t) + 0.034 * t * np.cos(y * 38 + 2.2 * t) + 0.015 * t * np.sin(y * 71)
        half = 0.185 + 0.165 * t
        return np.maximum(np.maximum((np.abs(x - xc) - 0.015) * 0.70, np.abs(y) - half), np.abs(w - (2.295 + G)) - 0.455)
    s.put(cape, (-0.72, -0.37, 1.80 + G), (0.10, 0.37, 2.78 + G), 0.014)
    s.limb([z(-0.045, -.17, 2.735), z(0.02, 0, 2.75), z(-0.045, .17, 2.735)], [0.028] * 3, 0.02)

    # saddle: cantle, pommel
    s.limb([z(-0.13, -.19, 1.93), z(-0.185, 0, 2.060), z(-0.13, .19, 1.93)], [0.035, 0.040, 0.035], 0.03)
    s.limb([z(0.36, -.13, 1.93), z(0.400, 0, 2.060), z(0.36, .13, 1.93)], [0.035, 0.040, 0.035], 0.03)
    s.blob(z(0.12, 0, 1.895), (0.30, 0.235, 0.075), 0.03)

    # sword at the left hip
    a, b = V(*z(0.20, .315, 2.185)), V(*z(-0.62, .475, 1.50))
    d = (b - a) / np.linalg.norm(b - a)
    s.limb([a, b], [0.026, 0.017], 0.006)
    s.limb([a - d * .015, a - d * .185], [0.015, 0.014], 0.004)
    s.blob(a - d * .205, 0.030, 0.004)
    q = np.cross(d, V(0, 1, 0)); q /= np.linalg.norm(q)
    s.limb([a - q * .115, a, a + q * .115], [0.014, 0.016, 0.014], 0.004)
    return s


# ============================================================================== mesh building

class Builder:
    def __init__(self):
        self.v, self.f, self.uv, self.m, self.s, self.n = [], [], [], [], [], {}

    def face(self, pts, uvs, mat=0, smooth=False, normals=None):
        i = len(self.v)
        if normals:
            self.n.update({i + k: tuple(q) for k, q in enumerate(normals)})
        self.v += [tuple(p) for p in pts]
        self.f.append(tuple(range(i, i + len(pts))))
        self.uv += [tuple(u) for u in uvs]
        self.m.append(mat)
        self.s.append(smooth)

    def grid(self, rows, uvs, mat=0, smooth=True, close=False):
        """rows: list of equal-length point rows."""
        for j in range(len(rows) - 1):
            n = len(rows[j])
            for i in range(n if close else n - 1):
                k = (i + 1) % n
                self.face([rows[j][i], rows[j][k], rows[j + 1][k], rows[j + 1][i]],
                          [uvs(i, j), uvs(i + 1, j), uvs(i + 1, j + 1), uvs(i, j + 1)], mat, smooth)

    def box(self, c, size, mat=0, rot=None, scale=1.0, taper=1.0):
        c, r = Vector(c), rot or Matrix.Identity(3)
        hx, hy, hz = (q / 2 for q in size)
        P = lambda x, y, z: c + r @ Vector((x * hx * (taper if z > 0 else 1), y * hy * (taper if z > 0 else 1), z * hz))
        for ax, sg in ((0, 1), (0, -1), (1, 1), (1, -1), (2, 1), (2, -1)):
            a, b = [(1, 2), (2, 0), (0, 1)][ax]
            q = []
            for i, j in ((-1, -1), (1, -1), (1, 1), (-1, 1)) if sg > 0 else ((-1, -1), (-1, 1), (1, 1), (1, -1)):
                e = [0, 0, 0]
                e[ax], e[a], e[b] = sg, i, j
                q.append(e)
            sz = (hx, hy, hz)
            fl = (a, b) if b == 2 or ax == 2 else (b, a)
            self.face([P(*e) for e in q], [(e[fl[0]] * sz[fl[0]] * scale + c[fl[0]] * scale, e[fl[1]] * sz[fl[1]] * scale + c[fl[1]] * scale) for e in q], mat)

    def loft(self, plan, profile, mat=0, scale=1.0, cap=True, smooth=False, at=(0, 0)):
        """plan(offset) -> closed polygon; profile: [(offset, z)]. UV in metres round the girth."""
        prev = None
        L = 0.0
        for k, (o, z) in enumerate(profile):
            ring = [(x + at[0], y + at[1], z) for x, y in plan(o)]
            if prev:
                n = len(ring)
                dz = math.hypot(z - profile[k - 1][1], o - profile[k - 1][0])
                u = 0.0
                for i in range(n):
                    j = (i + 1) % n
                    w = math.dist(ring[i][:2], ring[j][:2])
                    self.face([prev[i], prev[j], ring[j], ring[i]], [(u * scale, L * scale), ((u + w) * scale, L * scale), ((u + w) * scale, (L + dz) * scale), (u * scale, (L + dz) * scale)], mat, smooth)
                    u += w
                L += dz
            prev = ring
        if cap:
            self.face(prev, [(p[0] * scale, p[1] * scale) for p in prev], mat)

    def lathe(self, at, profile, seg, mat=0, scale=1.0, flute=0.0, vr=(0, 1)):
        """Solid of revolution. scale: U across the whole turn; vr: V from bottom to top."""
        rows = []
        for r, z in profile:
            rows.append([(at[0] + (r - (flute if i % 2 else 0) * (r > flute * 3)) * math.cos(i / seg * 2 * math.pi),
                          at[1] + (r - (flute if i % 2 else 0) * (r > flute * 3)) * math.sin(i / seg * 2 * math.pi), at[2] + z) for i in range(seg)])
        zs = [p[1] for p in profile]
        zl, zr = min(zs), max(max(zs) - min(zs), 1e-6)
        self.grid(rows, lambda i, j: (i / seg * scale, vr[0] + (vr[1] - vr[0]) * (zs[j] - zl) / zr), mat, True, True)

    def tube(self, pts, r, seg=6, mat=0, caps=True):
        pts = [Vector(p) for p in pts]
        rows = []
        up = Vector((0.31, 0.17, 0.93))
        for i, p in enumerate(pts):
            d = (pts[min(i + 1, len(pts) - 1)] - pts[max(i - 1, 0)]).normalized()
            a = d.cross(up).normalized()
            b = d.cross(a)
            q = r[i] if hasattr(r, "__len__") else r
            rows.append([p - a * math.cos(t) * q + b * math.sin(t) * q for t in (k / seg * 2 * math.pi for k in range(seg))])
        self.grid(rows, lambda i, j: (i / seg, j * 0.25), mat, True, True)
        if caps:
            self.face(rows[0][::-1], [(.5, .5)] * seg, mat)
            self.face(rows[-1], [(.5, .5)] * seg, mat)

    def finish(self, name, mats, weld=True, autosmooth=None):
        me = bpy.data.meshes.new(name)
        me.from_pydata(self.v, [], self.f)
        lay = me.uv_layers.new(name="UVMap")
        lay.data.foreach_set("uv", np.array(self.uv, np.float32).ravel())
        me.polygons.foreach_set("material_index", self.m)
        me.polygons.foreach_set("use_smooth", self.s)
        for m in mats:
            me.materials.append(m)
        if weld:
            bm = bmesh.new()
            bm.from_mesh(me)
            bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-4)
            bmesh.ops.dissolve_degenerate(bm, edges=bm.edges, dist=1e-5)
            bm.to_mesh(me)
            bm.free()
        if self.n and not weld:
            me.normals_split_custom_set_from_vertices([self.n.get(i, (0, 0, 0)) for i in range(len(me.vertices))])
        ob = bpy.data.objects.new(name, me)
        bpy.context.scene.collection.objects.link(ob)
        return ob


def select(obs, active=None):
    bpy.ops.object.select_all(action="DESELECT")
    for o in obs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = active or obs[0]


def join(obs, name):
    select(obs)
    if len(obs) > 1:
        bpy.ops.object.join()
    o = bpy.context.view_layer.objects.active
    o.name = o.data.name = name
    return o


def copy(ob):
    o = ob.copy()
    o.data = ob.data.copy()
    bpy.context.scene.collection.objects.link(o)
    return o


def tris(ob):
    return sum(len(p.vertices) - 2 for p in ob.data.polygons)


def decimate(ob, target):
    lo = copy(ob)
    m = lo.modifiers.new("d", "DECIMATE")
    m.ratio = target / tris(ob)
    select([lo])
    bpy.ops.object.modifier_apply(modifier="d")
    lo.data.shade_smooth()
    return lo


# ============================================================================== textures

def noise(n, cells, seed, octaves=5, gain=0.5, stretch=(1, 1)):
    """Tileable value noise, 0..1."""
    rng = np.random.default_rng(seed)
    out, amp, tot = np.zeros((n, n)), 1.0, 0.0
    for o in range(octaves):
        cy, cx = min(int(cells * stretch[0]) << o, n // 2), min(int(cells * stretch[1]) << o, n // 2)
        g = rng.random((cy, cx))
        y, x = np.arange(n) * cy / n, np.arange(n) * cx / n
        iy, ix = y.astype(int), x.astype(int)
        fy, fx = y - iy, x - ix
        fy, fx = (fy * fy * (3 - 2 * fy))[:, None], (fx * fx * (3 - 2 * fx))[None]
        a, b = g[iy][:, ix], g[iy][:, (ix + 1) % cx]
        c, d = g[(iy + 1) % cy][:, ix], g[(iy + 1) % cy][:, (ix + 1) % cx]
        out += amp * ((a * (1 - fx) + b * fx) * (1 - fy) + (c * (1 - fx) + d * fx) * fy)
        tot += amp
        amp *= gain
    out /= tot
    return (out - out.min()) / (out.max() - out.min())


def normal_from(h, strength):
    dx = (np.roll(h, -1, 1) - np.roll(h, 1, 1)) * strength
    dy = (np.roll(h, -1, 0) - np.roll(h, 1, 0)) * strength
    n = np.stack([-dx, -dy, np.ones_like(h)], -1)
    return n / np.linalg.norm(n, axis=-1, keepdims=True) * 0.5 + 0.5


def mix(a, b, t):
    return np.array(a) * (1 - t[..., None]) + np.array(b) * t[..., None]


def to_png(name, arr):
    """Row 0 is the bottom of the image, as in Blender. Values are stored as they are (sRGB for colour)."""
    a = (np.clip(arr, 0, 1) * 255 + 0.5).astype(np.uint8)[::-1]
    h, w, c = a.shape
    raw = b"".join(b"\0" + a[y].tobytes() for y in range(h))
    chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    p = TMP / f"v15c3_{name}.png"
    p.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6 if c == 4 else 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))
    return p


def packed(path, data):
    img = bpy.data.images.load(str(path))
    img.colorspace_settings.name = "Non-Color" if data else "sRGB"
    img.pack()
    return img


def read_image(img):
    a = np.empty(len(img.pixels), np.float32)
    img.pixels.foreach_get(a)
    return a.reshape(img.size[1], img.size[0], img.channels)


def stretch_albedo(a):
    """Dark maps are stored at full range; the gain comes back as a linear base colour factor."""
    peak = float(np.percentile(a[..., :3].max(-1), 99.5))
    g = min(0.92 / peak, 4.0)
    if g <= 1.02:
        return a, 1.0
    a = a.copy()
    a[..., :3] = np.clip(a[..., :3] * g, 0, 1)
    return a, (1 / g) ** 2.2


def material(name, alb, nor=None, orm=None, rough=0.8, metal=0.0, clip=False, double=False, emit=None):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out, b = nt.nodes.new("ShaderNodeOutputMaterial"), nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(b.outputs[0], out.inputs[0])
    b.inputs["Roughness"].default_value, b.inputs["Metallic"].default_value = rough, metal

    def tex(path, data):
        t = nt.nodes.new("ShaderNodeTexImage")
        t.image = packed(path, data)
        return t
    if isinstance(alb, tuple):
        b.inputs["Base Color"].default_value = (*alb, 1)
    else:
        alb, gain = stretch_albedo(alb)
        t = tex(to_png(name + "_albedo", alb), False)
        src = t.outputs["Color"]
        if gain < 1:
            mx = nt.nodes.new("ShaderNodeMix")
            mx.data_type, mx.blend_type = "RGBA", "MULTIPLY"
            mx.inputs[0].default_value, mx.inputs[7].default_value = 1.0, (gain, gain, gain, 1)
            nt.links.new(src, mx.inputs[6])
            src = mx.outputs[2]
        nt.links.new(src, b.inputs["Base Color"])
        if clip:
            gt = nt.nodes.new("ShaderNodeMath")
            gt.operation, gt.inputs[1].default_value = "GREATER_THAN", 0.45
            nt.links.new(t.outputs["Alpha"], gt.inputs[0])
            nt.links.new(gt.outputs[0], b.inputs["Alpha"])
    if nor is not None:
        nm = nt.nodes.new("ShaderNodeNormalMap")
        nt.links.new(tex(to_png(name + "_normal", nor), True).outputs["Color"], nm.inputs["Color"])
        nt.links.new(nm.outputs[0], b.inputs["Normal"])
    if orm is not None:
        sp = nt.nodes.new("ShaderNodeSeparateColor")
        nt.links.new(tex(to_png(name + "_orm", orm), True).outputs["Color"], sp.inputs[0])
        nt.links.new(sp.outputs[1], b.inputs["Roughness"])
        nt.links.new(sp.outputs[2], b.inputs["Metallic"])
    if emit:
        b.inputs["Emission Color"].default_value = (*emit, 1)
        b.inputs["Emission Strength"].default_value = 1.0
    m.use_backface_culling = not (clip or double)
    return m


# ============================================================================== statue

def accessories():
    """Thin work that a voxel grid would lose: staff, cloth, reins, leathers, irons."""
    b = Builder()
    up = V(0, 0, G)
    a, e = POLE[0] + up, POLE[1] + up
    d = (e - a) / np.linalg.norm(e - a)
    b.tube([a, a + d * .9, e], [0.021, 0.020, 0.015], 8)
    b.tube([e - d * .03, e, e + d * .03, e + d * .05], [0.015, 0.034, 0.034, 0.016], 8)
    side = np.cross(d, V(0, 1, 0))
    b.tube([e + d * .04, e + d * .11, e + d * .27], [0.012, 0.044, 0.002], 6, caps=False)      # spearhead
    b.tube([a - d * .03, a], [0.028, 0.028], 8)

    # the standard: deep folds falling back off the staff, swallow-tailed
    nu, nv = 19, 8
    def cloth(i, j, off):
        s, t = i / (nu - 1), j / (nv - 1)                         # s: away from the staff, t: down the hoist
        hoist = e - d * (0.06 + 1.02 * t)
        fly = 1.08 * (1 - 0.36 * (1 - abs(2 * t - 1)) * s)
        sag = 0.50 * s ** 1.35 * (1 - 0.30 * t)
        y = 0.095 * s ** .6 * math.sin(s * 12.0 + t * 2.6) + 0.045 * s * math.sin(t * 9 + s * 4)
        return hoist + V(-fly * s * (0.80 - 0.15 * t), y + off, -sag)
    for off, flip in ((0.007, False), (-0.007, True)):
        rows = [[cloth(i, j, off) for i in range(nu)] for j in range(nv)]
        if flip:
            rows = rows[::-1]
        b.grid(rows, lambda i, j: (i / nu, j / nv))
    edge = [(i, 0) for i in range(nu)] + [(nu - 1, j) for j in range(1, nv)] + [(i, nv - 1) for i in range(nu - 2, -1, -1)]
    for (i, j), (k, l) in zip(edge, edge[1:]):
        b.face([cloth(i, j, .007), cloth(i, j, -.007), cloth(k, l, -.007), cloth(k, l, .007)], [(0, 0), (0, .1), (.1, .1), (.1, 0)])

    for y in (-1, 1):
        bit = V(1.41, y * .082, 1.89) + up
        hand = V(0.335, .120 + y * .012, 2.225) + up
        pts = spline([bit, V(1.16, y * .215, 1.985) + up, V(0.86, y * .262, 2.05) + up, V(0.60, .03 + y * .175, 2.13) + up, hand], 12)
        b.tube(pts, 0.0115, 5)
        ank = V(0.56, y * .510, 1.265) + up
        b.tube(spline([V(0.20, y * .400, 1.72) + up, V(0.42, y * .500, 1.50) + up, ank + V(.085, y * .030, .075)], 5), 0.015, 5)
        arch = [ank + V(.085, y * .012 + .078 * math.sin(t), -.118 + .175 * (math.cos(t) + 1) / 2) for t in np.linspace(-2.75, 2.75, 11)]
        b.tube(arch + [arch[0]], 0.0125, 5, caps=False)
        b.box(ank + V(.085, y * .012, -.122), (0.085, 0.120, 0.018))
    ob = b.finish("acc", [])
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(ob.data)
    bm.free()
    return ob


def build_statue():
    hi = [sculpt_horse(0.0095).mesh("horse_hi"), sculpt_rider(0.0075).mesh("rider_hi")]
    print("  sculpted:", [tris(o) for o in hi], flush=True)
    acc = accessories()
    lo = [decimate(hi[0], 7400), decimate(hi[1], 5600), copy(acc)]
    for o in lo:
        o.data.uv_layers.new(name="UVMap") if not o.data.uv_layers else None
        o.data.uv_layers[0].name = "UVMap"
    high, low = join(hi + [acc], "high"), join(lo, "JoanOfArc_Statue")

    select([low])
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.smart_project(angle_limit=math.radians(64), island_margin=0.003, area_weight=0.4)
    bpy.ops.uv.select_all(action="SELECT")
    bpy.ops.uv.pack_islands(margin=0.003, rotate=True)
    bpy.ops.object.mode_set(mode="OBJECT")

    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.device = "CPU"
    bk = sc.render.bake
    bk.use_selected_to_active, bk.cage_extrusion, bk.max_ray_distance, bk.margin = True, 0.03, 0.07, 6
    tmp = bpy.data.materials.new("bake")
    tmp.use_nodes = True
    low.data.materials.clear()
    low.data.materials.append(tmp)
    low.data.polygons.foreach_set("material_index", [0] * len(low.data.polygons))
    node = tmp.node_tree.nodes.new("ShaderNodeTexImage")
    tmp.node_tree.nodes.active = node
    got = {}
    sc.world = sc.world or bpy.data.worlds.new("w")
    sc.world.light_settings.distance = 0.22
    for kind, smp in (("NORMAL", 4), ("AO", 48)):
        img = bpy.data.images.new(kind, SIZE, SIZE, float_buffer=True, is_data=True)
        node.image = img
        sc.cycles.samples = smp
        select([high, low], low)
        bpy.ops.object.bake(type=kind)
        got[kind] = read_image(img)[..., :3].copy()
    bpy.data.objects.remove(high)

    miss = (np.abs(got["NORMAL"]).sum(-1) < 0.05)
    ao = np.where(miss, 1.0, got["AO"][..., 0])
    fine, blot, speck = noise(SIZE, 90, 3, 3), noise(SIZE, 9, 4, 5), noise(SIZE, 160, 5, 2)
    crev = np.clip((0.66 - ao) / 0.46, 0, 1) ** 1.15
    green = np.clip(crev * 1.25 - 0.22 + (blot - .5) * .75, 0, 1) * np.clip(crev * 2.2, 0, 1)
    gold = mix((1.0, 0.845, 0.485), (0.975, 0.765, 0.355), blot) * (0.96 + 0.05 * fine[..., None])
    alb = mix(gold, (0.50, 0.335, 0.135), np.clip(crev * 1.05, 0, 0.88))
    for c, v in enumerate((0.315, 0.485, 0.395)):
        alb[..., c] += (v - alb[..., c]) * green * 0.72
    rough = np.clip(0.235 + 0.10 * blot + 0.05 * speck + 0.42 * crev, 0.18, 0.85)
    orm = np.stack([np.clip(0.30 + ao * 0.75, 0, 1), rough, np.clip(1.0 - 0.72 * green, 0, 1)], -1)
    n = got["NORMAL"] * 2 - 1
    n[..., :2] += (normal_from(fine, 1.1)[..., :2] * 2 - 1) * 0.35               # leaf over chased metal
    n[got["NORMAL"].sum(-1) < 0.05] = (0, 0, 1)
    n /= np.maximum(np.linalg.norm(n, axis=-1, keepdims=True), 1e-5)
    low.data.materials.clear()
    low.data.materials.append(material("JoanOfArc_GildedBronze", alb, n * .5 + .5, orm))
    low.data.transform(Matrix.Rotation(-math.pi / 2, 4, "Z"))                       # +X forward -> Blender -Y -> Godot +Z
    return low


# ============================================================================== other materials

def leaf_atlas():
    """Four cells: box sprig, rose with blooms, closed foliage (opaque), and rhododendron | daffodil halves."""
    n, c = SIZE, SIZE // 2
    rng = np.random.default_rng(39)
    rgb, al, ht = np.zeros((n, n, 3)) + (.16, .25, .10), np.zeros((n, n)), np.zeros((n, n))

    def leaf(x, y, L, W, a, col, h):
        R = int(max(L, W)) + 2
        x0, x1, y0, y1 = int(x) - R, int(x) + R, int(y) - R, int(y) + R
        if x0 < 0 or y0 < 0 or x1 >= n or y1 >= n:
            return
        yy, xx = np.mgrid[y0:y1, x0:x1]
        p, q = (xx - x) * math.cos(a) + (yy - y) * math.sin(a), -(xx - x) * math.sin(a) + (yy - y) * math.cos(a)
        w = W * np.sqrt(np.clip(1 - (p / L) ** 2, 0, 1)) * (1 - .25 * p / L)
        m = np.abs(q) < w
        sh = (0.80 + 0.28 * q / max(W, 1)) * np.where(np.abs(q) < max(.07 * W, .6), 1.22, 1)
        rgb[y0:y1, x0:x1][m] = (np.array(col) * sh[..., None])[m]
        al[y0:y1, x0:x1][m] = 1
        ht[y0:y1, x0:x1][m] = (h + .35 * (1 - np.abs(q) / np.maximum(w, 1)))[m]

    def green(base):
        return np.array(base) * rng.uniform(.72, 1.25) + rng.uniform(-.02, .03, 3)

    def sprigs(cx, L, base):
        """Twigs fanning up from the foot of the cell, leaves in pairs, ragged at the edge."""
        for i in range(34):
            a = math.pi / 2 + rng.uniform(-1.05, 1.05)
            reach, x, y = c * rng.uniform(.50, .93) * (1 - .38 * abs(a - math.pi / 2)), cx, c * .04
            k = int(reach / (L * .62))
            for j in range(k):
                x, y, a = x + math.cos(a) * L * .62, y + math.sin(a) * L * .62, a + rng.uniform(-.09, .09)
                if abs(x - cx) > c * .44 or y > c * .955:
                    break
                for sd in (-1, 1):
                    q = a + sd * rng.uniform(.6, 1.1)
                    leaf(x + math.cos(q) * L * .8, y + math.sin(q) * L * .8, L * rng.uniform(.75, 1.1), L * rng.uniform(.34, .46), q, green(base) * (.62 + .25 * i / 34 + .30 * j / k), i / 34)
    sprigs(c * .5, 15, (.30, .46, .17))
    sprigs(c * 1.5, 19, (.27, .43, .17))
    for i in range(15):
        t, r = i * 2.4, c * .30 * math.sqrt((i + .5) / 15)
        x, y = c * 1.5 + r * math.cos(t), c * .56 + r * math.sin(t)
        col = [(.84, .13, .20), (.93, .45, .55), (.96, .82, .74)][i % 3]
        for ring, k in ((23, 8), (15, 6), (8, 5)):
            for p in range(k):
                a = p / k * 2 * math.pi + ring
                leaf(x + ring * .62 * math.cos(a), y + ring * .62 * math.sin(a), ring * .72, ring * .55, a + math.pi / 2, np.array(col) * (1.12 - ring * .012), 1.2 + .1 * (23 - ring) / 23)
    al[c:, :c] = 1
    for i in range(2600):
        leaf(rng.uniform(14, c - 14), rng.uniform(c + 14, n - 14), 15 * rng.uniform(.7, 1.1), 7, rng.uniform(0, math.pi), green((.25, .39, .14)) * (.55 + .6 * i / 2600), i / 2600)
    h = c // 2
    for i in range(44):                                          # rhododendron whorls
        t, r = rng.uniform(0, 2 * math.pi), math.sqrt(rng.uniform(0, 1))
        x, y = c + h * .5 + h * .30 * r * math.cos(t), c * 1.5 + c * .34 * r * math.sin(t)
        for k in range(8):
            a = k / 8 * 2 * math.pi + i
            leaf(x + 21 * math.cos(a), y + 21 * math.sin(a), 23, 7.5, a, green((.22, .36, .15)) * (.72 + .4 * i / 44), i / 44)
    for i in range(95):                                          # daffodils
        q = rng.uniform(-1, 1)
        L = rng.uniform(.26, .58) * c * (1 - .35 * abs(q))
        for s in np.linspace(0, 1, 9):
            leaf(c + h * (1.5 + q * (.16 + .26 * s * s)), c + 14 + L * s, L / 11 + 4, 2.9, math.pi / 2 - q * .5 * s, green((.36, .54, .22)), .3)
    for i in range(30):
        x, y = c + h * 1.5 + rng.uniform(-.38, .38) * h, c + rng.uniform(.40, .86) * c
        for k in range(6):
            a = k / 6 * 2 * math.pi + i
            leaf(x + 9 * math.cos(a), y + 9 * math.sin(a), 10, 5, a, (.98, .88, .30), 1)
        leaf(x, y, 6, 6, 0, (.98, .62, .10), 1.4)
    return np.concatenate([rgb, al[..., None]], -1), normal_from(ht, 1.6)


def ashlar(n, courses, per, seed, joint=5):
    """Coursed masonry: joint mask, per-block value."""
    y, x = np.mgrid[0:n, 0:n]
    row = (y * courses // n)
    xo = (x + (row % 2) * (n // per // 2)) % n
    col = xo * per // n
    ch, cw = n / courses, n / per
    dy, dx = np.minimum(y % ch, ch - y % ch), np.minimum(xo % cw, cw - xo % cw)
    val = np.random.default_rng(seed).random((courses, per))[row, col]
    return np.clip(np.minimum(dx, dy) / joint, 0, 1), val


def text_mask(lines, w, h, font_scale=1.0):
    """Lettering rendered by Cycles into a w x h mask. lines: [(text, x 0..1, y 0..1, size as a share of h)]."""
    sc = bpy.data.scenes.new("txt")
    cam = bpy.data.objects.new("c", bpy.data.cameras.new("c"))
    cam.data.type, cam.data.ortho_scale, cam.location = "ORTHO", max(w, h) / h, (w / h / 2, 0.5, 5)
    sc.collection.objects.link(cam)
    sc.camera = cam
    m = bpy.data.materials.new("e")
    m.use_nodes = True
    m.node_tree.nodes.clear()
    e, o = m.node_tree.nodes.new("ShaderNodeEmission"), m.node_tree.nodes.new("ShaderNodeOutputMaterial")
    m.node_tree.links.new(e.outputs[0], o.inputs[0])
    font = next((bpy.data.fonts.load(f) for f in ("/System/Library/Fonts/Supplemental/Times New Roman Bold.ttf", "/System/Library/Fonts/Supplemental/Georgia Bold.ttf") if Path(f).exists()), None)
    for t, x, y, s in lines:
        cu = bpy.data.curves.new("t", "FONT")
        cu.body, cu.size, cu.align_x, cu.align_y = t, s * 1.38, "CENTER", "CENTER"
        if font:
            cu.font = font
        cu.materials.append(m)
        ob = bpy.data.objects.new("t", cu)
        ob.location = (x * w / h, y, 0)
        sc.collection.objects.link(ob)
    sc.render.engine, sc.cycles.samples, sc.cycles.use_denoising = "CYCLES", 16, False
    sc.render.resolution_x, sc.render.resolution_y = w, h
    sc.view_settings.view_transform = "Raw"
    sc.render.image_settings.file_format = "PNG"
    sc.render.filepath = str(TMP / "v15c3_text.png")
    bpy.ops.render.render(write_still=True, scene=sc.name)
    img = bpy.data.images.load(sc.render.filepath)
    img.colorspace_settings.name = "Non-Color"
    a = read_image(img)[..., 0].copy()
    bpy.data.images.remove(img)
    bpy.data.scenes.remove(sc)
    return np.clip(a, 0, 1)


SAND = ((.80, .69, .50), (.66, .55, .39))

# signage atlas cells, as u0, v0, u1, v1
CELL_FRONT = (0.0, 0.5, 0.75, 1.0)
CELL_SIDE = (0.0, 0.25, 0.75, 0.5)
CELL_GATE = (0.0, 0.0, 0.75, 0.25)
CELL_CARVED = (0.78, 0.0, 1.0, 1.0)


def signage():
    n = SIZE
    alb, h = np.zeros((n, n, 3)), np.zeros((n, n))
    orm = np.ones((n, n, 3))
    nz, bl = noise(n, 60, 11, 4), noise(n, 7, 12, 5)

    def plate(cell, lines):
        x0, y0, x1, y1 = (int(round(q * n)) for q in cell)
        w, hh = x1 - x0, y1 - y0
        t = text_mask(lines, w, hh)
        yy, xx = np.mgrid[0:hh, 0:w]
        e = np.minimum(np.minimum(xx, w - 1 - xx), np.minimum(yy, hh - 1 - yy))
        rim = ((e < 11) | ((e > 17) & (e < 21))).astype(float)
        up = np.maximum(t, rim)
        sl = (slice(y0, y1), slice(x0, x1))
        g = np.clip(bl[sl] * 1.5 - .62, 0, 1) * (1 - up) * .8
        a = mix((.215, .150, .085), (.300, .215, .120), nz[sl])
        a = mix(a, (.20, .34, .28), g)
        alb[sl] = mix(a, (.93, .76, .42), up)
        orm[sl] = np.stack([1 - .3 * (1 - up) * (e < 26), .58 - .30 * up + .1 * nz[sl], 1 - .6 * g], -1)
        h[sl] = up * 3.0 + nz[sl] * .25
    plate(CELL_FRONT, [("JOAN OF ARC", .5, .765, .160), ("MAID OF ORLEANS", .5, .590, .072), ("PRESENTED BY", .5, .430, .066),
                       ("HENRY WALDO COE", .5, .305, .100), ("\u2014  1925  \u2014", .5, .155, .092)])
    plate(CELL_SIDE, [("JEANNE D'ARC", .5, .68, .235), ("AFTER EMMANUEL FR\u00c9MIET", .5, .42, .105), ("DEDICATED MEMORIAL DAY 1925", .5, .235, .095)])
    plate(CELL_GATE, [("LAURELHURST", .5, .64, .245), ("HISTORIC NEIGHBORHOOD", .5, .37, .110), ("ESTABLISHED 1909", .5, .215, .085)])
    x0, x1 = int(CELL_CARVED[0] * n), n
    w = x1 - x0
    t = text_mask([(ch, .5, 1 - (i + .72) / 11.45, .063) for i, ch in enumerate("LAURELHURST")], w, n)
    sl = (slice(0, n), slice(x0, x1))
    base = mix(SAND[0], SAND[1], np.clip(bl[sl] * .7 + nz[sl] * .4 - .1, 0, 1))
    alb[sl] = base * (1 - .50 * t[..., None])
    orm[sl] = np.stack([1 - .45 * t, .90 + 0 * t, 0 * t], -1)
    h[sl] = -t * 3.2 + nz[sl] * .9
    return alb, normal_from(h, .9), orm


def build_materials():
    n = SIZE
    M = {}
    a, b, c, d = noise(n, 5, 20, 6, .55), noise(n, 120, 21, 3), noise(n, 220, 22, 2), noise(n, 16, 23, 5)
    g = mix((.68, .645, .585), (.82, .78, .71), a)                                  # granite, lichen in the hollows
    g = mix(g, (.30, .29, .28), np.clip(c * 3.2 - 2.05, 0, .8))
    g = mix(g, (.94, .92, .87), np.clip(b * 3.0 - 2.05, 0, .7))
    g = mix(g, (.45, .47, .36), np.clip(d * 1.8 - 1.15, 0, .42))
    M["granite"] = material("Coe_Pedestal_Granite", g, normal_from(b * .6 + c * .5 + d, 1.3), rough=.74)
    j, v = ashlar(n, 6, 3, 30)
    s = mix(SAND[0], SAND[1], np.clip(a * .55 + b * .30 + v * .28 - .05, 0, 1)) * (.62 + .38 * j[..., None])
    s = mix(s, (.36, .33, .26), np.clip(d * 1.9 - 1.22, 0, .5))
    M["sand"] = material("Laurelhurst_Sandstone", s, normal_from(j * 2.2 + b * 1.1 + d * 1.2, 1.3), rough=.90)
    t, u = noise(n, 150, 40, 3), noise(n, 6, 41, 5)
    blade = noise(n, 40, 42, 4, .7, (1, 5))
    l = mix((.205, .335, .105), (.40, .52, .20), np.clip(t * .55 + blade * .55 - .05, 0, 1))
    l = mix(l, (.47, .52, .25), np.clip(u * 1.5 - .95, 0, .17))
    M["lawn"] = material("Coe_Lawn_Turf", l, normal_from(t + blade * 1.4, 2.2), rough=.93)
    chips = np.zeros((n, n))
    rng = np.random.default_rng(50)
    tone = np.zeros((n, n))
    for i in range(5200):
        x, y, L, W, q = rng.integers(0, n), rng.integers(0, n), rng.uniform(9, 26), rng.uniform(3, 7), rng.uniform(0, math.pi)
        R = int(L) + 1
        yy, xx = np.mgrid[-R:R, -R:R]
        m = (np.abs(xx * math.cos(q) + yy * math.sin(q)) < L) & (np.abs(-xx * math.sin(q) + yy * math.cos(q)) < W)
        iy, ix = (yy[m] + y) % n, (xx[m] + x) % n
        chips[iy, ix], tone[iy, ix] = i / 5200 + .3, rng.random()
    M["bark"] = material("Coe_Bark_Dust", mix((.150, .095, .060), (.37, .245, .155), np.clip(tone * .8 + b * .3 - .1, 0, 1)), normal_from(chips * 2 + b * .5, 1.5), rough=.95)
    k = mix((.215, .215, .225), (.37, .37, .375), np.clip(a * .5 + b * .5, 0, 1))
    k = mix(k, (.35, .38, .27), np.clip(d * 1.9 - 1.25, 0, .45))
    M["basalt"] = material("Coe_Basalt_Curb", k, normal_from(d * 2 + b, 1.8), rough=.82)
    j, v = ashlar(n, 8, 8, 60, 9)
    bump = np.sqrt(j)
    k = mix((.47, .245, .175), (.64, .375, .275), np.clip(v * .8 + b * .25, 0, 1))
    k = mix((.30, .29, .24), k, np.clip(j * 1.7, 0, 1))
    M["brick"] = material("Coe_Brick_Apron", k, normal_from(bump * 4 + b * .5, 1.4), rough=.88)
    al, nn = leaf_atlas()
    M["leaf"] = material("Coe_Foliage", al, nn, rough=.72, clip=True)
    al, nn, orm = signage()
    M["sign"] = material("Coe_Signage", al, nn, orm)
    M["iron"] = material("Heritage_Cast_Iron", (.022, .038, .032), rough=.46, metal=.55)
    M["globe"] = material("Heritage_Lamp_Globe", (.96, .91, .78), rough=.22, emit=(1.0, .74, .42))
    return M


# ============================================================================== pedestal

PED_H = 3.06                  # top of the cornice: the statue stands here


def plan_rect(hx, hy, ch):
    """Rectangle with cut corners, offset outward by o."""
    def f(o):
        x, y, c = hx + o, hy + o, ch + o * 0.586
        return [(x - c, -y), (x, -y + c), (x, y - c), (x - c, y), (-x + c, y), (-x, y - c), (-x, -y + c), (-x + c, -y)]
    return f


def quad(b, c, right, up, w, h, cell, mat):
    c, r, u = Vector(c), Vector(right) * w / 2, Vector(up) * h / 2
    x0, y0, x1, y1 = cell
    b.face([c - r - u, c + r - u, c + r + u, c - r + u], [(x0, y0), (x1, y0), (x1, y1), (x0, y1)], mat)


def panel(b, c, right, w, h, cell, depth, stone, sign, scale):
    """Moulded frame standing off the wall, bronze plate proud of the field inside it."""
    c, r, u = Vector(c), Vector(right), Vector((0, 0, 1))
    out = r.cross(u)
    def ring(hw, hh, o):
        return [c + r * a * hw + u * e * hh + out * o for a, e in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    q = [ring(w / 2 + .085, h / 2 + .085, 0), ring(w / 2 + .070, h / 2 + .070, depth), ring(w / 2 + .030, h / 2 + .030, depth), ring(w / 2 + .012, h / 2 + .012, .008)]
    for e, f in zip(q, q[1:]):
        for i in range(4):
            k = (i + 1) % 4
            L = (e[k] - e[i]).length
            b.face([e[i], e[k], f[k], f[i]], [(0, 0), (L * scale, 0), (L * scale, .06), (0, .06)], stone)
    p = [ring(w / 2, h / 2, .006), ring(w / 2 - .008, h / 2 - .008, .022)]
    x0, y0, x1, y1 = cell
    uv = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    for i in range(4):
        k = (i + 1) % 4
        b.face([p[0][i], p[0][k], p[1][k], p[1][i]], [uv[i], uv[k], uv[k], uv[i]], sign)
    b.face(p[1], uv, sign)


def build_pedestal(M):
    """2.75 x 1.42 m shaft measured from the photographs, on three steps. Long axis runs north-south (Blender Y)."""
    b, S = Builder(), 0.55
    pl = plan_rect(0.66, 1.315, 0.13)
    for o0, z0, z1 in ((0.62, 0.0, 0.20), (0.42, 0.20, 0.38), (0.23, 0.38, 0.56)):
        b.loft(pl, [(o0, z0), (o0, z1 - .022), (o0 - .022, z1)], 0, S)
    b.loft(pl, [(.120, .56), (.120, .70), (.105, .725), (.085, .735), (.070, .765), (.035, .790), (.012, .800), (0, .825),
                (0, 2.52), (.018, 2.535), (.018, 2.565), (.035, 2.580), (.060, 2.625), (.095, 2.665), (.125, 2.680), (.135, 2.690),
                (.135, 2.815), (.120, 2.840), (.050, 2.860), (.030, 2.900), (.030, PED_H - .015), (.015, PED_H)], 0, S)
    panel(b, (0, -1.315, 1.66), (1, 0, 0), .90, .60, CELL_FRONT, .030, 0, 1, S)
    panel(b, (0, 1.315, 1.66), (-1, 0, 0), .90, .60, CELL_FRONT, .030, 0, 1, S)
    panel(b, (.66, 0, 1.66), (0, 1, 0), 1.80, .60, CELL_SIDE, .030, 0, 1, S)
    panel(b, (-.66, 0, 1.66), (0, -1, 0), 1.80, .60, CELL_SIDE, .030, 0, 1, S)
    for sx in (-1, 1):                                                                # cornice dentils
        for k in range(11):
            b.box((sx * (.66 + .055), -1.10 + k * .22, 2.600), (.075, .095, .070), 0, None, S)
    for sy in (-1, 1):
        for k in range(5):
            b.box((-.44 + k * .22, sy * (1.315 + .055), 2.600), (.095, .075, .070), 0, None, S)
    return b.finish("CoeCircle_Pedestal", [M["granite"], M["sign"]], weld=False)


# ============================================================================== island

RINGS = [0, 3, 6, 9, 12, 15, 18, 20.5, 23, 25.5, 27.2, 28.15, 28.95]
KERB_R = 29.2                 # OSM way 142981974, 61 points, 29.18 to 29.31 m from its centroid
STATUE_XY = (-1.78, -12.45)   # where three Street View bearings cross, from the centre of the circle (Blender XY)
BED_R = 4.3
# Heights in cm above the DEM at the centre, every 5 degrees from Godot +X toward +Z. One column per ring, then the foot
# of the kerb. Highest of the game's terrain, pavement and road under each spot, smoothed, with turf depth added.
GROUND = [
    [2, -3, -4, -10, -22, -34, -48, -57, -31, -40, -54, -55, -56, -102],
    [2, -4, -6, -13, -25, -38, -52, -63, -37, -46, -60, -62, -63, -110],
    [2, -5, -7, -14, -28, -42, -57, -68, -42, -52, -66, -67, -68, -114],
    [2, -5, -8, -16, -30, -45, -62, -74, -47, -58, -71, -72, -73, -120],
    [2, -6, -9, -17, -32, -50, -68, -80, -50, -62, -77, -77, -78, -124],
    [2, -7, -11, -19, -35, -54, -73, -85, -68, -72, -83, -83, -83, -129],
    [2, -7, -13, -20, -38, -57, -78, -90, -87, -86, -89, -89, -89, -135],
    [2, -8, -13, -21, -40, -61, -81, -95, -99, -96, -95, -94, -93, -139],
    [2, -8, -14, -23, -43, -63, -84, -99, -108, -104, -100, -99, -98, -144],
    [2, -9, -15, -25, -44, -65, -86, -102, -113, -108, -104, -103, -101, -147],
    [2, -9, -17, -28, -46, -66, -87, -103, -114, -111, -109, -107, -104, -150],
    [2, -10, -18, -31, -48, -67, -88, -104, -111, -111, -110, -109, -106, -152],
    [2, -10, -19, -34, -50, -68, -88, -103, -103, -105, -110, -109, -108, -154],
    [2, -10, -20, -36, -52, -70, -89, -104, -85, -96, -108, -110, -112, -158],
    [2, -9, -20, -37, -54, -72, -90, -104, -79, -93, -108, -113, -117, -164],
    [2, -10, -21, -38, -55, -73, -91, -104, -84, -95, -110, -116, -122, -168],
    [2, -10, -20, -39, -56, -73, -91, -104, -84, -96, -111, -118, -124, -170],
    [2, -10, -21, -39, -56, -74, -91, -104, -83, -96, -112, -119, -125, -171],
    [2, -9, -21, -39, -56, -73, -91, -103, -80, -95, -112, -119, -124, -171],
    [2, -9, -21, -38, -55, -72, -89, -102, -78, -93, -111, -117, -122, -168],
    [2, -9, -20, -37, -53, -70, -87, -98, -77, -91, -108, -114, -119, -165],
    [2, -9, -19, -36, -51, -67, -83, -94, -74, -89, -106, -111, -116, -162],
    [2, -8, -19, -34, -49, -63, -81, -94, -68, -87, -103, -108, -112, -158],
    [2, -9, -17, -32, -45, -62, -80, -93, -78, -88, -100, -104, -108, -154],
    [2, -9, -16, -29, -43, -61, -78, -92, -92, -94, -99, -102, -104, -150],
    [2, -8, -15, -25, -42, -59, -76, -90, -97, -100, -98, -99, -99, -145],
    [2, -8, -13, -23, -39, -56, -73, -86, -98, -98, -97, -96, -95, -141],
    [2, -7, -11, -20, -37, -53, -69, -83, -95, -94, -91, -91, -89, -135],
    [2, -7, -9, -17, -34, -50, -66, -78, -88, -87, -86, -84, -83, -129],
    [2, -6, -7, -16, -31, -47, -61, -73, -77, -76, -77, -77, -77, -123],
    [2, -5, -7, -14, -28, -42, -56, -66, -61, -62, -67, -68, -70, -116],
    [2, -5, -6, -15, -25, -37, -51, -59, -38, -44, -58, -60, -62, -108],
    [2, -4, -5, -13, -23, -33, -44, -53, -24, -35, -50, -53, -56, -102],
    [2, -3, -4, -12, -21, -31, -40, -47, -19, -27, -41, -46, -49, -95],
    [2, -2, -2, -10, -18, -27, -36, -42, -14, -22, -36, -39, -42, -88],
    [2, -1, -1, -8, -16, -24, -31, -36, -9, -16, -27, -32, -35, -81],
    [2, -1, 0, -6, -13, -20, -26, -30, -4, -10, -21, -25, -29, -75],
    [2, 0, 1, -4, -10, -16, -20, -24, 4, -3, -13, -18, -21, -67],
    [2, 1, 3, -2, -7, -12, -16, -19, 11, 4, -8, -11, -13, -59],
    [2, 2, 5, -1, -5, -8, -12, -13, 19, 12, 0, -2, -3, -49],
    [2, 3, 6, 2, -2, -4, -6, -7, 30, 21, 7, 7, 8, -38],
    [2, 3, 7, 4, 2, 1, -1, -2, 25, 24, 15, 17, 18, -28],
    [2, 4, 9, 8, 6, 6, 4, 3, 15, 22, 21, 25, 28, -18],
    [2, 4, 10, 10, 10, 10, 8, 7, 12, 24, 28, 32, 37, -9],
    [2, 5, 10, 13, 14, 13, 11, 10, 12, 29, 37, 39, 45, -1],
    [2, 5, 10, 15, 17, 16, 14, 14, 15, 34, 43, 46, 54, 7],
    [2, 5, 10, 18, 20, 18, 18, 18, 21, 39, 49, 53, 61, 14],
    [2, 5, 11, 20, 22, 21, 21, 22, 32, 47, 54, 60, 66, 19],
    [2, 6, 12, 19, 23, 25, 25, 28, 47, 58, 60, 66, 71, 24],
    [2, 6, 12, 20, 25, 27, 28, 33, 69, 73, 67, 72, 77, 29],
    [2, 6, 13, 20, 25, 29, 31, 37, 80, 81, 73, 77, 80, 33],
    [2, 6, 13, 20, 24, 28, 33, 41, 75, 79, 77, 80, 82, 35],
    [2, 6, 13, 20, 24, 28, 32, 40, 75, 81, 78, 81, 83, 36],
    [2, 6, 14, 20, 24, 28, 31, 39, 74, 80, 76, 80, 83, 36],
    [2, 6, 13, 20, 24, 27, 31, 39, 74, 79, 76, 80, 83, 35],
    [2, 6, 13, 20, 24, 27, 31, 38, 73, 79, 75, 79, 82, 34],
    [2, 6, 13, 20, 23, 27, 30, 37, 73, 77, 74, 78, 81, 33],
    [2, 6, 13, 19, 23, 26, 29, 35, 71, 75, 70, 75, 79, 31],
    [2, 6, 12, 19, 23, 25, 28, 33, 72, 71, 65, 71, 76, 29],
    [2, 6, 12, 19, 22, 25, 25, 29, 59, 62, 57, 64, 70, 23],
    [2, 5, 11, 18, 22, 22, 21, 24, 40, 49, 49, 57, 64, 16],
    [2, 4, 10, 17, 21, 20, 18, 18, 24, 36, 41, 49, 55, 8],
    [2, 4, 9, 16, 19, 15, 14, 12, 13, 25, 33, 40, 45, -2],
    [2, 3, 7, 13, 15, 12, 9, 7, 5, 16, 25, 30, 34, -13],
    [2, 3, 6, 11, 10, 7, 3, 1, -1, 8, 15, 19, 23, -24],
    [2, 2, 6, 8, 6, 2, -3, -7, -5, 2, 6, 10, 13, -33],
    [2, 1, 5, 6, 1, -4, -10, -14, -6, -2, -3, 0, 2, -44],
    [2, 0, 3, 3, -4, -10, -17, -21, 1, -3, -11, -10, -9, -55],
    [2, 0, 2, 0, -8, -16, -24, -28, -1, -7, -20, -20, -20, -67],
    [2, -1, 1, -3, -12, -21, -31, -36, -10, -18, -29, -30, -31, -78],
    [2, -2, -1, -5, -15, -25, -37, -43, -18, -26, -38, -39, -41, -87],
    [2, -3, -3, -8, -18, -29, -41, -50, -27, -33, -46, -48, -49, -95],
]

BASE = -min(r[-1] for r in GROUND) / 100.0
PAD = None


def lawn(x, y):
    """Turf height above the island's own y = 0."""
    r, a = math.hypot(x, y), math.atan2(-y, x) % (2 * math.pi)        # Godot Z = -Blender Y
    t = a / (2 * math.pi) * 72
    i, t = int(t) % 72, t - int(t)
    r = min(r, RINGS[-1] - 1e-6)
    k = max(j for j in range(len(RINGS)) if RINGS[j] <= r)
    u = (r - RINGS[k]) / (RINGS[k + 1] - RINGS[k])
    g, h = GROUND[i], GROUND[(i + 1) % 72]
    z = ((g[k] * (1 - u) + g[k + 1] * u) * (1 - t) + (h[k] * (1 - u) + h[k + 1] * u) * t) / 100 + BASE
    if PAD is not None:
        d = math.dist((x, y), STATUE_XY)
        w = min(max((d - BED_R - .7) / 4.0, 0), 1)
        z = PAD * (1 - w * w * (3 - 2 * w)) + z * w * w * (3 - 2 * w)
    return z


def bush(b, at, r, h, cell, rng, cards=9, core=(0, .5, .5, 1)):
    """Lumpy closed core with leaf sprays standing out of it."""
    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=2, radius=1)
    ph = rng.uniform(0, 9)
    put = {}
    for v in bm.verts:
        q = v.co.copy()
        k = 1 + .16 * math.sin(q.x * 4 + ph) * math.cos(q.y * 5 - ph) + rng.uniform(-.06, .06)
        put[v] = Vector((at[0] + q.x * r * .86 * k, at[1] + q.y * r * .86 * k, at[2] + max(h * .46 + q.z * h * .50 * k, -.06)))
    u0, v0, u1, v1 = core
    for f in bm.faces:
        if f.calc_center_median().z < -.72:
            continue
        uv = []
        for v in f.verts:
            a = (math.atan2(v.co.y, v.co.x) / math.pi)
            uv.append((u0 + .03 + (u1 - u0 - .06) * (.5 + .5 * math.sin(a * 4.7 + v.co.z)), v0 + .03 + (v1 - v0 - .06) * (v.co.z * .5 + .5)))
        b.face([put[v] for v in f.verts], uv, 1, True, [v.co for v in f.verts])
    bm.free()
    x0, y0, x1, y1 = cell
    for i in range(cards):
        a, e = i * 2.39996 + ph, math.asin(.05 + .93 * (i + .5) / cards)
        n = Vector((math.cos(a) * math.cos(e), math.sin(a) * math.cos(e), math.sin(e)))
        c = Vector((at[0] + n.x * r * .80, at[1] + n.y * r * .80, at[2] + h * .46 + n.z * h * .44))
        s = (r + h) * .5 * rng.uniform(.80, 1.10)
        rt = n.cross(Vector((0, 0, 1)) if abs(n.z) < .95 else Vector((1, 0, 0))).normalized()
        up = (rt.cross(n) * rng.choice((-1, 1)) + n * rng.uniform(.35, .95)).normalized()
        rt = (rt + n * rng.uniform(-.35, .35)).normalized()
        if rt.cross(up).dot(n) < 0:
            rt = -rt
        q = [c - rt * s * .55 - up * s * .5, c + rt * s * .55 - up * s * .5, c + rt * s * .55 + up * s * .5, c - rt * s * .55 + up * s * .5]
        q = [Vector((p.x, p.y, max(p.z, at[2] - .04))) for p in q]
        b.face(q, [(x0, y0), (x1, y0), (x1, y1), (x0, y1)], 1, False, [(n + (w - c).normalized() * .5 + Vector((0, 0, .25))).normalized() for w in q])


C_BOX, C_ROSE, C_RHODO, C_DAFF = (.01, .01, .49, .49), (.51, .01, .99, .49), (.505, .51, .745, .99), (.755, .505, .995, .99)


def shrub_sectors():
    """Perimeter beds, as [centre angle, half width] in degrees from Godot +X toward +Z. The west side is the thick
    rhododendron bank of the photographs; north and south stay open so the statue reads from 39th."""
    return [(180, 27), (222, 9), (138, 9), (322, 11), (38, 11), (0, 7)]


def build_island(M):
    global PAD
    sx, sy = STATUE_XY
    PAD = max(lawn(sx + BED_R * q * math.cos(a), sy + BED_R * q * math.sin(a)) for a in np.linspace(0, 6.28, 24) for q in (0, .5, 1)) + .03
    rng = random.Random(1925)
    b = Builder()                                    # 0 lawn 1 leaf 2 bark 3 basalt 4 brick
    N = 72
    pt = lambda r, i, dz=0.0: (r * math.cos(i / N * 2 * math.pi), -r * math.sin(i / N * 2 * math.pi), lawn(r * math.cos(i / N * 2 * math.pi), -r * math.sin(i / N * 2 * math.pi)) + dz)
    bed = lambda i: any(abs(((i + .5) * 360 / N - c + 180) % 360 - 180) < w for c, w in shrub_sectors())
    R = [2.2, 4.5, 7, 9.5, 12, 14, 16, 18, 20.5, 23, 25.5, 27.2, 28.15]
    step = lambda r: 6 if r <= 4.5 else 2 if r <= 12 else 1          # each divides the one before it
    planar = lambda p, s: [(q[0] * s, q[1] * s) for q in p]
    for i in range(0, N, 6):
        p = [(0, 0, lawn(0, 0)), pt(R[0], i + 6), pt(R[0], i)]
        b.face(p, planar(p, .30), 0, True)
    for j in range(len(R) - 1):
        st = step(R[j + 1])
        st0 = step(R[j])
        for i in range(0, N, st0):
            outer = [pt(R[j + 1], i + k) for k in range(0, st0 + 1, st)]
            p = [pt(R[j], i), pt(R[j], i + st0)] + outer[::-1]
            dirt = R[j] >= 23 and R[j + 1] <= 27.2 and bed(i)
            if len(p) == 4:
                b.face(p, planar(p, .5 if dirt else .30), 2 if dirt else 0, True)
            else:
                for q in ([p[0], p[1], outer[-1]],) + tuple([p[0], outer[k + 1], outer[k]] for k in range(len(outer) - 1)):
                    b.face(q, planar(q, .30), 0, True)
    # brick apron, kerb
    foot = [GROUND[i][-1] / 100 + BASE for i in range(N)]
    for i in range(N):
        k = (i + 1) % N
        a0, a1 = i * 2 * math.pi / N * 28.5, (i + 1) * 2 * math.pi / N * 28.5
        t0, t1 = lawn(*pt(28.94, i)[:2]), lawn(*pt(28.94, k)[:2])
        c = lambda r, j, z: (r * math.cos(j / N * 2 * math.pi), -r * math.sin(j / N * 2 * math.pi), z)
        U = lambda q0, q1, v0, v1: [(q0, v0), (q1, v0), (q1, v1), (q0, v1)]
        b.face([pt(28.15, i, -.005), pt(28.15, k, -.005), c(28.93, k, t1 - .01), c(28.93, i, t0 - .01)], U(a0 * 1.2, a1 * 1.2, 0, .95), 4, True)
        for q0, q1, z0, z1, e0, e1, v0, v1 in ((28.93, 28.945, t0 - .03, t0 + .015, t1 - .03, t1 + .015, 0, .05), (28.945, 29.165, t0 + .015, t0 + .012, t1 + .015, t1 + .012, .05, .27),
                                             (29.165, KERB_R, t0 + .012, t0 - .022, t1 + .012, t1 - .022, .27, .32), (KERB_R, KERB_R + .015, t0 - .022, foot[i], t1 - .022, foot[k], .32, .80)):
            b.face([c(q0, i, z0), c(q0, k, e0), c(q1, k, e1), c(q1, i, z1)], U(a0 * .8, a1 * .8, v0 * .8, v1 * .8), 3, q0 == 29.165)
    # the bed round the monument: basalt edging, bark, box, roses, daffodils
    n = 36
    P = lambda r, i, z: (sx + r * math.cos(i / n * 2 * math.pi), sy + r * math.sin(i / n * 2 * math.pi), z)
    for i in range(n):
        u0, u1 = i / n * 2 * math.pi * BED_R * .8, (i + 1) / n * 2 * math.pi * BED_R * .8
        for q0, q1, z0, z1, mt in ((BED_R + .09, BED_R + .075, PAD - .10, PAD + .11, 3), (BED_R + .075, BED_R - .075, PAD + .11, PAD + .11, 3), (BED_R - .075, BED_R - .08, PAD + .11, PAD + .03, 3)):
            b.face([P(q0, i, z0), P(q0, i + 1, z0), P(q1, i + 1, z1), P(q1, i, z1)], [(u0, 0), (u1, 0), (u1, .15), (u0, .15)], mt)
    for i in range(0, n, 2):
        p = [P(BED_R - .08, i, PAD + .05), P(BED_R - .08, i + 1, PAD + .05), P(BED_R - .08, i + 2, PAD + .05), P(1.1, i + 2, PAD + .07), P(1.1, i, PAD + .07)]
        b.face(p, planar(p, .5), 2)
    z = PAD + .04
    for i in range(14):
        a = (i + .5) / 14 * 2 * math.pi
        bush(b, (sx + 2.72 * math.cos(a), sy + 2.72 * math.sin(a), z), .56, .62, C_BOX, rng, 7)
    for i in range(12):
        a = i / 12 * 2 * math.pi
        bush(b, (sx + 3.55 * math.cos(a), sy + 3.55 * math.sin(a), z), .40, .58, C_ROSE, rng, 7)
    for i in range(26):
        a = (i + .5) / 26 * 2 * math.pi
        c = Vector((sx + 4.02 * math.cos(a), sy + 4.02 * math.sin(a), z))
        for t in (a + math.pi / 2, a + 2.5):
            r = Vector((math.cos(t), math.sin(t), 0)) * .30
            x0, y0, x1, y1 = C_DAFF
            b.face([c - r, c + r, c + r + Vector((0, 0, .44)), c - r + Vector((0, 0, .44))], [(x0, y0), (x1, y0), (x1, y1), (x0, y1)], 1)
    # perimeter evergreens with a few roses in front
    for cen, w in shrub_sectors():
        k = max(2, round(w * 2 * math.pi / 180 * 25.1 / 2.35))
        for i in range(k):
            a = math.radians(cen - w + (i + .5) * 2 * w / k)
            rr = 25.3 + rng.uniform(-.35, .35)
            x, y = rr * math.cos(a), -rr * math.sin(a)
            big = rng.uniform(1.05, 1.35)
            bush(b, (x, y, lawn(x, y) - .05), big, big * (1.45 if cen == 180 else 1.10), C_RHODO, rng, 10)
            if i % 2 == 0:
                x, y = 23.55 * math.cos(a), -23.55 * math.sin(a)
                bush(b, (x, y, lawn(x, y)), .45, .62, C_ROSE, rng, 6)
    return b.finish("CoeCircle_Island", [M["lawn"], M["leaf"], M["bark"], M["basalt"], M["brick"]], weld=False)


# ============================================================================== lamp and gate

LAMP_GLOBE_Z, LAMP_ARM = 3.52, 0.46


def build_lamp(M):
    b = Builder()
    b.lathe((0, 0, 0), [(.235, 0), (.235, .10), (.205, .14), (.195, .34), (.165, .40), (.120, .52), (.128, .56), (.095, .62)], 12, 0)
    b.lathe((0, 0, 0), [(.088, .62), (.062, 2.82)], 16, 0, flute=.011)
    b.lathe((0, 0, 0), [(.062, 2.80), (.092, 2.84), (.092, 2.89), (.060, 2.94), (.052, 3.22), (.085, 3.27), (.060, 3.33), (.030, 3.44), (.050, 3.49), (.004, 3.62)], 10, 0)
    for s in (-1, 1):
        b.tube([(s * .04, 0, 3.10), (s * .20, 0, 3.02), (s * .36, 0, 3.06), (s * LAMP_ARM, 0, 3.20), (s * LAMP_ARM, 0, 3.31)], [.026, .024, .023, .024, .026], 6, 0, False)
        b.tube([(s * .05, 0, 2.90), (s * .17, 0, 2.90), (s * .22, 0, 2.97), (s * .17, 0, 3.02)], [.013, .012, .011, .007], 5, 0, False)
        c = (s * LAMP_ARM, 0, 0)
        b.lathe(c, [(.030, 3.28), (.085, 3.33), (.100, 3.36), (.092, 3.375)], 10, 0)
        b.lathe(c, [(.088, 3.37), (.150, 3.45), (.168, 3.54), (.155, 3.62), (.118, 3.69)], 12, 1)
        b.lathe(c, [(.126, 3.685), (.122, 3.705), (.070, 3.77), (.028, 3.80), (.034, 3.825), (.003, 3.90)], 10, 0)
    return b.finish("Heritage_Lamp", [M["iron"], M["globe"]])


GATE_GROUND = 0.45            # pavement level inside the mesh; the rest is footing, for the low side
GATE_SPAN = 3.75              # main pier to minor pier


def build_gate(M):
    """After the 1910 gate at 39th and Stark: main pier at the kerb (origin), footway arch to +X, minor pier beyond."""
    b, S = Builder(), 0.50                       # 0 sandstone 1 signage 2 iron 3 globe
    G0 = GATE_GROUND

    def pier(cx, half, top, ball, corbel):
        sq = lambda o: [(half + o, -half - o), (half + o, half + o), (-half - o, half + o), (-half - o, -half - o)]
        ch = half * .10
        sq = plan_rect(half, half, ch)
        b.loft(sq, [(.085, 0), (.085, G0 + .52), (.065, G0 + .56), (.015, G0 + .60), (0, G0 + .62), (0, top - .78), (.020, top - .77), (.020, top - .72), (0, top - .70),
                    (0, top - .46), (.100, top - .46), (.100, top - .20), (.125, top - .18), (.125, top - .05), (.060, top), (-half * .45, top + .05)], 0, S, True, False, (cx, 0))
        w = half * 2
        for ax in range(4):
            r = Matrix.Rotation(ax * math.pi / 2, 3, "Z")
            for k in range(corbel):
                t = (k + .5) / corbel * w - half
                b.box(Vector((cx, 0, top - .535)) + r @ Vector((t, -half - .045, 0)), (w / corbel * .55, .09, .15), 0, r, S)
            b.box(Vector((cx, 0, top - .50)) + r @ Vector((0, -half - .075, 0)), (w * .15, .13, .46), 0, r, S, 1.25)
        z = top + .04
        b.lathe((cx, 0, z), [(half * .46, 0), (half * .30, .07), (half * .33, .10)] + [(ball * math.sin(t), .07 + ball + -ball * math.cos(t)) for t in np.linspace(.55, math.pi - .02, 9)], 16, 0, .15, 0.0, (.19, .31))
    pier(0, .60, G0 + 4.72, .335, 5)
    pier(GATE_SPAN, .36, G0 + 3.42, .185, 3)

    # arch: elliptic soffit, scrolled back rising to the keystone
    x0, x1, D = .58, GATE_SPAN - .34, .25
    m, hw = (x0 + x1) / 2, (x1 - x0) / 2
    n = 20
    lo = [(x0 + (x1 - x0) * i / n, G0 + 2.40 + .44 * math.sqrt(max(1 - ((x0 + (x1 - x0) * i / n - m) / (hw + .02)) ** 2, 0))) for i in range(n + 1)]
    def back(x):
        t = abs(x - m) / hw
        return G0 + 3.10 + .34 * (.5 + .5 * math.cos(min(t / .78, 1) * math.pi)) + .05 * max(t - .8, 0) / .2
    hi = [(x, back(x)) for x, _ in lo]
    for sy in (-1, 1):
        for i in range(n):
            q = [(lo[i][0], sy * D, lo[i][1]), (lo[i + 1][0], sy * D, lo[i + 1][1]), (hi[i + 1][0], sy * D, hi[i + 1][1]), (hi[i][0], sy * D, hi[i][1])]
            q = q if sy < 0 else q[::-1]
            b.face(q, [(p[0] * S, p[2] * S) for p in q], 0)
            # hood mould
            e = [(hi[i][0], hi[i][1] - .11), (hi[i + 1][0], hi[i + 1][1] - .11), (hi[i + 1][0], hi[i + 1][1] + .03), (hi[i][0], hi[i][1] + .03)]
            f = [(p[0], sy * (D + .055), p[1]) for p in e]
            b.face(f if sy < 0 else f[::-1], [(p[0] * S, p[1] * S) for p in (e if sy < 0 else e[::-1])], 0)
            g = [(e[0][0], sy * D, e[0][1]), (e[1][0], sy * D, e[1][1]), f[1], f[0]]
            b.face(g if sy < 0 else g[::-1], [(p[0] * S, p[1]) for p in g], 0)
    for i in range(n):
        b.face([(lo[i][0], D, lo[i][1]), (lo[i + 1][0], D, lo[i + 1][1]), (lo[i + 1][0], -D, lo[i + 1][1]), (lo[i][0], -D, lo[i][1])], [(i * .07, 0), (i * .07 + .07, 0), (i * .07 + .07, .25), (i * .07, .25)], 0, True)
        t = D + .055
        b.face([(hi[i][0], -t, hi[i][1] + .03), (hi[i + 1][0], -t, hi[i + 1][1] + .03), (hi[i + 1][0], t, hi[i + 1][1] + .03), (hi[i][0], t, hi[i][1] + .03)], [(i * .07, 0), (i * .07 + .07, 0), (i * .07 + .07, .3), (i * .07, .3)], 0, True)
    for sy in (-1, 1):                                                                 # volutes and the keystone between them
        for sx in (-1, 1):
            pts = []
            for k in range(14):
                t = k / 13
                a = math.pi / 2 - sx * (t * 3.1 * math.pi) if sx > 0 else math.pi / 2 + t * 3.1 * math.pi
                r = .165 * (1 - t) + .030
                pts.append((m + sx * .235 + r * math.cos(a), sy * (D + .06), G0 + 3.235 + r * math.sin(a)))
            b.tube(pts, [.040 - .016 * k / 13 for k in range(14)], 5, 0, True)
        b.box((m, sy * (D + .045), G0 + 3.06), (.20, .14, .52), 0, Matrix.Rotation(0, 3, "Z"), S, 1.45)
    b.box((m, 0, G0 + 3.50), (.34, D * 2 + .10, .07), 0, None, S)
    for x in (x0 + .07, x1 - .07):                                                     # impost blocks
        b.box((x, 0, G0 + 2.33), (.13, D * 2 + .07, .13), 0, None, S)

    # lettering, plaques, lanterns on both faces
    for sy in (-1, 1):
        r = (1 if sy < 0 else -1, 0, 0)
        panel(b, (0, sy * .60, G0 + 2.48), r, .50, 2.55, CELL_CARVED, .022, 0, 1, S)
        quad(b, (0, sy * .688, G0 + .30), r, (0, 0, 1), .84, .28, CELL_GATE, 1)
        y = sy * .60
        zt = G0 + 4.12
        b.tube([(0, y, zt), (0, y + sy * .20, zt + .07), (0, y + sy * .36, zt + .05), (0, y + sy * .40, zt - .04)], .016, 5, 2, False)
        b.tube([(0, y, zt - .24), (0, y + sy * .11, zt - .13), (0, y + sy * .20, zt + .06)], .011, 5, 2, False)
        c = (0, y + sy * .40, zt - .46)
        b.lathe(c, [(.030, -.02), (.085, .00), (.092, .03)], 6, 2)
        b.lathe(c, [(.082, .03), (.112, .29)], 6, 3)
        b.lathe(c, [(.140, .28), (.135, .31), (.060, .39), (.022, .41), (.016, .45)], 6, 2)
        for k in range(6):
            a = k / 6 * 2 * math.pi
            b.tube([(c[0] + .088 * math.cos(a), c[1] + .088 * math.sin(a), c[2] + .03), (c[0] + .117 * math.cos(a), c[1] + .117 * math.sin(a), c[2] + .29)], .008, 3, 2, False)
    return b.finish("Laurelhurst_Gate_Pier", [M["sand"], M["sign"], M["iron"], M["globe"]], weld=False)


# ============================================================================== export and checks

def verify():
    raw = OUT.read_bytes()
    n = struct.unpack("<I", raw[12:16])[0]
    js, blob = json.loads(raw[20:20 + n]), raw[28 + n:]
    total, ok = 0, True
    for nd in js["nodes"]:
        if "mesh" not in nd:
            continue
        t = sum(js["accessors"][p["indices"]]["count"] // 3 for p in js["meshes"][nd["mesh"]]["primitives"])
        ac = [js["accessors"][p["attributes"]["POSITION"]] for p in js["meshes"][nd["mesh"]]["primitives"]]
        lo, hi = [min(a["min"][i] for a in ac) for i in range(3)], [max(a["max"][i] for a in ac) for i in range(3)]
        total += t
        ok &= abs(lo[1]) < 5e-4
        print(f"  {nd['name']:24s} {t:6d} tris  min_y {lo[1]:+.4f}  size {hi[0]-lo[0]:.2f} x {hi[1]-lo[1]:.2f} x {hi[2]-lo[2]:.2f}")
    for im in js["images"]:
        bv = js["bufferViews"][im["bufferView"]]
        p = TMP / "check.png"
        p.write_bytes(blob[bv.get("byteOffset", 0):bv.get("byteOffset", 0) + bv["byteLength"]])
        i = bpy.data.images.load(str(p))
        i.colorspace_settings.name = "Non-Color"
        a = read_image(i)
        mx, me = int(round(float(a[..., :3].max()) * 255)), float(a[..., :3].mean()) * 255
        ok &= mx >= 200 and im["mimeType"] == "image/png"
        print(f"  {im['name']:44s} {i.size[0]}x{i.size[1]}  max RGB {mx}  mean {me:.0f}")
        bpy.data.images.remove(i)
    print(f"  TOTAL {total} / {TRI_BUDGET} tris, {len(js['images'])} PNGs, {len(raw)/1e6:.1f} MB")
    if not ok or total > TRI_BUDGET:
        raise SystemExit("CHECK FAILED")


def main(args):
    reset()
    st = build_statue()
    M = build_materials()
    obs = [st, build_pedestal(M), build_island(M), build_lamp(M), build_gate(M)]
    for o in obs:                                                     # tangents need triangles
        m = o.modifiers.new('t', 'TRIANGULATE')
        m.keep_custom_normals = True
    select(obs)
    bpy.ops.export_scene.gltf(filepath=str(OUT), export_format="GLB", use_selection=True, export_apply=True, export_yup=True, export_normals=True,
                              export_tangents=True, export_materials="EXPORT", export_image_format="AUTO", export_animations=False)
    verify()
    sx, sy = STATUE_XY
    print(f"  for portland_monuments_v15.gd: ISLAND_DATUM {BASE:.3f} (island y = DEM(centre) - this)  BED_PAD {PAD:.3f}  PED_H {PED_H}", flush=True)
    if "--shots" in args:
        st.location = (sx, sy, PAD + PED_H - .03)
        obs[1].location = (sx, sy, PAD - .03)
        lamps = [obs[3]] + [copy(obs[3]) for _ in range(3)]
        for l, a in zip(lamps, (45, 135, 225, 315)):
            x, y = sx + 5.6 * math.cos(math.radians(a)), sy + 5.6 * math.sin(math.radians(a))
            l.location = (x, y, lawn(x, y) - .03)
        obs[4].location = (60, 0, 0)
        pad = Vector((sx, sy, PAD))
        shoot("/tmp/v15c3_s1.png", pad + Vector((11, -6.5, 2.2)), pad + Vector((0, 0, 3.3)), 42)
        shoot("/tmp/v15c3_s2.png", pad + Vector((-3.0, -7.4, 1.9)), pad + Vector((0, 0, 3.6)), 32)
        shoot("/tmp/v15c3_s3.png", (34, -44, 24), (0, -4, 1), 30, (1300, 850))
        shoot("/tmp/v15c3_s4.png", (55.5, -8.0, 2.1), (61.7, 0, 2.5), 34, (1000, 900))
        shoot("/tmp/v15c3_s5.png", pad + Vector((.9, -3.6, 2.1)), pad + Vector((0, -1.3, 1.75)), 50, (1000, 700))
    if "--keep" not in args:
        shutil.rmtree(TMP, ignore_errors=True)


def reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    shutil.rmtree(TMP, ignore_errors=True)
    TMP.mkdir(parents=True)


def shoot(path, eye, aim, lens=50, res=(900, 1100), samples=40):
    sc = bpy.context.scene
    if not sc.camera:
        sc.camera = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
        sc.collection.objects.link(sc.camera)
        for rot, e, ang, col in (((52, 0, 145), 3.6, 2, (1, .93, .82)), ((60, 0, -60), 0.8, 40, (.75, .85, 1))):
            l = bpy.data.lights.new("s", "SUN")
            l.energy, l.angle, l.color = e, math.radians(ang), col
            o = bpy.data.objects.new("s", l)
            o.rotation_euler = [math.radians(q) for q in rot]
            sc.collection.objects.link(o)
        w = sc.world or bpy.data.worlds.new("w")
        sc.world = w
        w.use_nodes = True
        nt = w.node_tree
        nt.nodes.clear()
        bg, out = nt.nodes.new("ShaderNodeBackground"), nt.nodes.new("ShaderNodeOutputWorld")
        tc, sep, rmp = nt.nodes.new("ShaderNodeTexCoord"), nt.nodes.new("ShaderNodeSeparateXYZ"), nt.nodes.new("ShaderNodeValToRGB")
        nt.links.new(tc.outputs["Generated"], sep.inputs[0])
        nt.links.new(sep.outputs[2], rmp.inputs[0])
        el = rmp.color_ramp.elements
        el[0].position, el[0].color, el[1].position, el[1].color = 0.0, (.10, .12, .08, 1), 1.0, (.16, .32, .62, 1)
        for p, c in ((.02, (.22, .24, .2, 1)), (.05, (.80, .84, .88, 1)), (.35, (.36, .55, .85, 1))):
            k = el.new(p)
            k.color = c
        nt.links.new(rmp.outputs[0], bg.inputs[0])
        nt.links.new(bg.outputs[0], out.inputs[0])
    sc.camera.location = eye
    sc.camera.rotation_euler = (Vector(aim) - Vector(eye)).to_track_quat("-Z", "Y").to_euler()
    sc.camera.data.lens = lens
    sc.camera.data.clip_end = 500
    sc.render.engine, sc.cycles.samples, sc.cycles.use_denoising = "CYCLES", samples, True
    sc.render.resolution_x, sc.render.resolution_y = res
    sc.view_settings.view_transform = "AgX"
    sc.render.filepath = str(path)
    bpy.ops.render.render(write_still=True)


if __name__ == "__main__":
    args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    if "--statue-only" in args:
        reset()
        st = build_statue()
        print("statue tris", tris(st), flush=True)
        shoot("/tmp/v15c3_r_left.png", (7.5, -1.2, 2.2), (0, 0, 2.3), 62)
        shoot("/tmp/v15c3_r_q.png", (-4.6, -5.6, 2.0), (0, 0, 2.3), 62)
    else:
        main(args)
