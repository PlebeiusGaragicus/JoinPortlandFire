#!/usr/bin/env python3
"""
V17 SCULPTED PORTLAND CITIZEN on the 19-bone Skeleton3D rig (pure NumPy sculpt + bake, Blender 5.3 export)
==========================================================================================================
Build:          /Applications/Blender.app/Contents/MacOS/Blender --background --python scripts/build_v15_skeleton_npcs.py
Build + sheet:  ... --python scripts/build_v15_skeleton_npcs.py -- --render /tmp/citizen
Check only:     /Applications/Blender.app/Contents/Resources/5.3/python/bin/python3.13 scripts/build_v15_skeleton_npcs.py --dry-run
                (any Python with NumPy; no bpy, writes nothing)

Output: godot_sim/assets_v4/v15_skeleton_citizen.glb
This file is also the library that scripts/build_v17_citizen_archetypes.py builds its four archetypes with.

How it works
  * Every surface is a smooth function S(u, v) -> Godot-space position. The low-poly mesh samples S at a few feature-aligned
    rows & columns (lid edges, vermilion border, nostrils, jawline ...). The texture baker samples the same S at every texel,
    adds pores, wrinkles, weave, folds and seams in metres, and writes the difference as a tangent-space normal map.
  * Geometry, UVs, skin weights and textures never touch bpy, so --dry-run checks exactly what Blender exports.

Contracts (checked by validate_build() before, and verify_glb() after the export)
  * 19 bones with the names, parents & rest offsets of npc_motion_clips.json, every rest rotation Basis.IDENTITY.
  * Body height comes from a uniform scale on the Armature node only: clips write an absolute Pelvis position, so the joint
    offsets may not differ between archetypes, and scaling above the Skeleton3D keeps feet planted at any height.
  * Smartphone & Umbrella ride on Hand_R (pole along Hand_R local -Z), CoffeeCup & GroceryBag on Hand_L.
  * min_y == 0.000, no degenerate faces, textures bright enough to be tinted by living_npcs.gd.
"""

from __future__ import annotations

import argparse
import json
import math
import shutil
import struct
import sys
import time
import traceback
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np

try:
    import bpy
    from mathutils import Quaternion, Vector
except ImportError:                     # --dry-run outside Blender
    bpy = None

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "godot_sim" / "assets_v4"
CLIPS_JSON = ASSETS / "npc_motion_clips.json"
OUT_GLB = ASSETS / "v15_skeleton_citizen.glb"
TAU = math.tau
BASE_HEIGHT = 1.740                     # crown of the sculpt in skeleton space; see CitizenSpec.height

MATERIAL_SLOTS = ("Jacket", "Pants", "Skin", "Hair", "Beanie", "Shoes", "Backpack", "Umbrella", "Trim", "Sole", "Eye",
                  "PhoneBody", "PhoneScreen", "CoffeeCupMat", "GroceryMat", "GlassLens")
HAND_CONTRACT = {"Umbrella": "Hand_R", "Smartphone": "Hand_R", "CoffeeCup": "Hand_L", "GroceryBag": "Hand_L"}


# =====================================================================================================================
# 1. SMALL MATHS
# =====================================================================================================================

def smooth(e0: float, e1: float, x):
    t = np.clip((np.asarray(x, np.float64) - e0) / (e1 - e0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def gauss(x, c, s):
    return np.exp(-((x - c) / s) ** 2)


def lerp(a, b, t):
    return a + (b - a) * t


def normed(a):
    return a / np.maximum(np.linalg.norm(a, axis=-1, keepdims=True), 1e-12)


def _slopes(xk, yk):
    """Fritsch-Carlson slopes along axis 0: smooth between keys, never overshooting them."""
    h = np.diff(xk).reshape((-1,) + (1,) * (yk.ndim - 1))
    d = np.diff(yk, axis=0) / h
    m = np.empty_like(yk)
    m[0], m[-1] = d[0], d[-1]
    if len(xk) > 2:
        w1, w2 = 2 * h[1:] + h[:-1], h[1:] + 2 * h[:-1]
        same = d[1:] * d[:-1] > 0
        safe = np.where(same, (w1 / np.where(same, d[:-1], 1)) + (w2 / np.where(same, d[1:], 1)), 1)
        m[1:-1] = np.where(same, (w1 + w2) / safe, 0.0)
    return m


def curve(xk, yk, x):
    """Monotone cubic through (xk, yk). yk may be (K,) or (K, ...); the result has the shape of x + yk.shape[1:]."""
    xk, yk, x = np.asarray(xk, np.float64), np.asarray(yk, np.float64), np.asarray(x, np.float64)
    m = _slopes(xk, yk)
    i = np.clip(np.searchsorted(xk, x, side="right") - 1, 0, len(xk) - 2)
    ext = (1,) * (yk.ndim - 1)
    h = (xk[i + 1] - xk[i]).reshape(x.shape + ext)
    t = np.clip((x - xk[i]).reshape(x.shape + ext) / h, 0.0, 1.0)
    t2, t3 = t * t, t * t * t
    return ((2 * t3 - 3 * t2 + 1) * yk[i] + (t3 - 2 * t2 + t) * h * m[i]
            + (-2 * t3 + 3 * t2) * yk[i + 1] + (t3 - t2) * h * m[i + 1])


def spline(xk, yk, x):
    """Catmull-Rom through (xk, yk): rounder than curve(), used for centre lines."""
    xk, yk, x = np.asarray(xk, np.float64), np.asarray(yk, np.float64), np.asarray(x, np.float64)
    if len(xk) < 3:
        return np.stack([np.interp(x, xk, yk[:, k]) for k in range(yk.shape[1])], -1)
    m = np.gradient(yk, xk, axis=0)
    i = np.clip(np.searchsorted(xk, x, side="right") - 1, 0, len(xk) - 2)
    h = (xk[i + 1] - xk[i])[:, None]
    t = np.clip((x - xk[i])[:, None] / h, 0, 1)
    t2, t3 = t * t, t * t * t
    return ((2 * t3 - 3 * t2 + 1) * yk[i] + (t3 - 2 * t2 + t) * h * m[i]
            + (-2 * t3 + 3 * t2) * yk[i + 1] + (t3 - t2) * h * m[i + 1])


def superellipse(a, p):
    """Unit superellipse (sin-like, cos-like) at angle a."""
    s, c = np.sin(a), np.cos(a)
    k = (2.0 / p - 1.0) / 2.0
    return s * (s * s + 0.004) ** k / 1.004 ** k, c * (c * c + 0.004) ** k / 1.004 ** k


def linspace_t(n: int) -> np.ndarray:
    return np.linspace(0.0, 1.0, n)


# =====================================================================================================================
# 2. SURFACE PATCHES, PARTS AND THEIR TEXTURE ATLASES
# =====================================================================================================================

Surface = Callable[[np.ndarray, np.ndarray], np.ndarray]     # (nu,), (nv,) -> (nv, nu, 3) in Godot space


@dataclass
class Patch:
    surf: Surface
    us: np.ndarray
    vs: np.ndarray
    mat: str
    tag: str
    wrap: bool = False                         # u = 0 and u = 1 are the same line
    pole_lo: bool = False                      # first / last row is a single point
    pole_hi: bool = False
    cap_lo: bool = False                       # close the end with a fan
    cap_hi: bool = False
    face: object = "tube"                      # "tube": away from each row's centre, "inside": towards it, "axis": away from the body axis, or a vector
    px: Tuple[float, float] = (64, 64)         # wanted texels, scaled with everything else in the atlas
    key: str = ""                              # patches with one key share one piece of the atlas
    paint: Optional[Callable] = None
    drop: Optional[Callable] = None            # (u, v, P) of quad centres -> bool
    uv: Optional[Callable] = None              # own UVs (U, V, P) -> (..., 2), not baked
    mirror: bool = False                       # add the x-mirrored twin too; its tag swaps _r for _l
    two_sided: bool = False
    flat: bool = False
    P: np.ndarray = None
    N: np.ndarray = None
    flip: bool = False


class Part:
    """One mesh node. Collects patches, then welds them into arrays."""

    def __init__(self, name: str):
        self.name = name
        self.patches: List[Patch] = []
        self.raw: List[tuple] = []

    def add(self, surf, nu, nv, mat, tag, **kw) -> Patch:
        us = np.asarray(nu, np.float64) if np.ndim(nu) else linspace_t(int(nu) + 1)
        vs = np.asarray(nv, np.float64) if np.ndim(nv) else linspace_t(int(nv) + 1)
        p = Patch(surf, us, vs, mat, tag, **kw)
        p.key = p.key or f"{self.name}:{len(self.patches)}"
        self.patches.append(p)
        return p

    def add_raw(self, verts, tris, loop_uv, mat, tag, face=None) -> None:
        """Loose triangles with per-corner UVs in atlas space."""
        v, t, uv = np.asarray(verts, float), np.asarray(tris, int), np.asarray(loop_uv, float).reshape(-1, 3, 2)
        if face is not None:
            n = np.cross(v[t[:, 1]] - v[t[:, 0]], v[t[:, 2]] - v[t[:, 0]]) @ np.asarray(face, float)
            bad = n < 0
            t, uv = t.copy(), uv.copy()
            t[bad], uv[bad] = t[bad][:, ::-1], uv[bad][:, ::-1]
        self.raw.append((v, t, uv, mat, tag))

    def assemble(self, atlases: Dict[str, "Atlas"]) -> None:
        V, N, T, UV, M, W, mats = [], [], [], [], [], [], []
        base = 0

        def push(v, n, t, uv, mat, tag):
            nonlocal base
            if mat not in mats:
                mats.append(mat)
            V.append(v)
            N.append(n)
            T.append(t + base)
            UV.append(uv)
            M.append(np.full(len(t), mats.index(mat)))
            W.append(weigh(tag, v))
            base += len(v)
        for p in self.patches:
            v, n, t, uv = self._mesh_patch(p, atlases)
            push(v, n, t, uv, p.mat, p.tag)
            if p.mirror:
                swap = lambda s: s[:-2] + "_l" if s.endswith("_r") else s[:-2] + "_L" if s.endswith("_R") else s
                push(v * [-1, 1, 1], n * [-1, 1, 1], t[:, ::-1], uv[:, ::-1], p.mat, swap(p.tag))
        for v, t, uv, mat, tag in self.raw:
            push(v, vertex_normals(v, t), t, uv, mat, tag)
        self.verts, self.normals = np.concatenate(V), np.concatenate(N)
        self.tris, self.uvs = np.concatenate(T).astype(np.int64), np.concatenate(UV)
        self.mat_idx, self.mats, self.weights = np.concatenate(M), mats, np.concatenate(W)

    @staticmethod
    def sample(p: Patch) -> None:
        """Low-poly positions, winding & smooth vertex normals of a patch."""
        P = np.asarray(p.surf(p.us, p.vs), np.float64)
        du, dv = np.diff(P[:-1] + P[1:], axis=1), np.diff(P[:, :-1] + P[:, 1:], axis=0)
        fn = np.cross(du, dv)
        mid = 0.25 * (P[:-1, :-1] + P[1:, :-1] + P[:-1, 1:] + P[1:, 1:])
        if isinstance(p.face, str):
            away = mid * [1, 0, 1] if p.face == "axis" else mid - mid.mean(axis=1, keepdims=True)
            away = -away if p.face == "inside" else away
        else:
            away = np.asarray(p.face, np.float64)
        p.flip = float((fn * away).sum()) < 0
        p.P = P

    def _mesh_patch(self, p: Patch, atlases):
        nv, nu = len(p.vs), len(p.us)
        cols = nu - 1 if p.wrap else nu
        idx = np.arange(nv * cols).reshape(nv, cols)
        if p.wrap:
            idx = np.concatenate([idx, idx[:, :1]], axis=1)
        idx = idx.copy()
        if p.pole_lo:
            idx[0] = idx[0, 0]
        if p.pole_hi:
            idx[-1] = idx[-1, 0]
        pos = p.P[:, :cols].reshape(-1, 3)
        U, V = np.meshgrid(p.us, p.vs)
        if p.uv is not None:
            guv = np.asarray(p.uv(U, V, p.P), np.float64)
        else:
            guv = atlases[p.mat].place(p, U, V)
        a, b, c, d = idx[:-1, :-1], idx[:-1, 1:], idx[1:, 1:], idx[1:, :-1]
        ua, ub, uc, ud = guv[:-1, :-1], guv[:-1, 1:], guv[1:, 1:], guv[1:, :-1]
        short = np.linalg.norm(pos[a] - pos[c], axis=-1) <= np.linalg.norm(pos[b] - pos[d], axis=-1) + 1e-7
        keep = np.ones(a.shape, bool)
        if p.drop is not None:
            um, vm = np.meshgrid(0.5 * (p.us[1:] + p.us[:-1]), 0.5 * (p.vs[1:] + p.vs[:-1]))
            keep = ~np.asarray(p.drop(um, vm, 0.25 * (p.P[:-1, :-1] + p.P[1:, :-1] + p.P[:-1, 1:] + p.P[1:, 1:])), bool)
        s = short[..., None]
        t1 = np.where(s, np.stack([a, b, c], -1), np.stack([a, b, d], -1))[keep]
        t2 = np.where(s, np.stack([a, c, d], -1), np.stack([b, c, d], -1))[keep]
        s = s[..., None]
        u1 = np.where(s, np.stack([ua, ub, uc], -2), np.stack([ua, ub, ud], -2))[keep]
        u2 = np.where(s, np.stack([ua, uc, ud], -2), np.stack([ub, uc, ud], -2))[keep]
        tri, tuv = np.concatenate([t1, t2]), np.concatenate([u1, u2])
        for lo in (True, False):
            if not (p.cap_lo if lo else p.cap_hi):
                continue
            row = 0 if lo else -1
            centre = len(pos)
            pos = np.concatenate([pos, p.P[row, :-1].mean(axis=0)[None]])
            i0, i1 = idx[row, :-1], idx[row, 1:]
            e0, e1 = guv[row, :-1], guv[row, 1:]
            inset = guv[1 if lo else -2].mean(axis=0)
            fan = np.stack([np.full_like(i0, centre), i1, i0] if lo else [np.full_like(i0, centre), i0, i1], -1)
            fuv = np.stack([np.broadcast_to(inset, e0.shape), e1, e0] if lo else [np.broadcast_to(inset, e0.shape), e0, e1], -2)
            tri, tuv = np.concatenate([tri, fan]), np.concatenate([tuv, fuv])
        solid = (tri[:, 0] != tri[:, 1]) & (tri[:, 1] != tri[:, 2]) & (tri[:, 0] != tri[:, 2])
        tri, tuv = tri[solid], tuv[solid]
        if p.flip:
            tri, tuv = tri[:, ::-1], tuv[:, ::-1]
        if p.flat:
            pos, tri = pos[tri].reshape(-1, 3), np.arange(len(tri) * 3).reshape(-1, 3)
        nrm = vertex_normals(pos, tri)
        if not p.flat:
            grid = nrm[idx]
            p.N = grid
        used = np.unique(tri)
        remap = np.zeros(len(pos), np.int64)
        remap[used] = np.arange(len(used))
        pos, nrm, tri = pos[used], nrm[used], remap[tri]
        if p.two_sided:
            n = len(pos)
            pos, nrm = np.concatenate([pos, pos - nrm * 0.0012]), np.concatenate([nrm, -nrm])
            tri, tuv = np.concatenate([tri, tri[:, ::-1] + n]), np.concatenate([tuv, tuv[:, ::-1]])
        return pos, nrm, tri, tuv


def vertex_normals(pos, tri):
    """Angle-weighted, like Blender's own smooth shading."""
    a, b, c = pos[tri[:, 0]], pos[tri[:, 1]], pos[tri[:, 2]]
    fn = normed(np.cross(b - a, c - a))
    out = np.zeros_like(pos)
    for k, (p, q, r) in enumerate(((a, b, c), (b, c, a), (c, a, b))):
        ang = np.arccos(np.clip((normed(q - p) * normed(r - p)).sum(-1), -1, 1))
        np.add.at(out, tri[:, k], fn * ang[:, None])
    return normed(out)


class Atlas:
    """Texture set of one material. Every patch key gets a rectangle; all are scaled together until they fill the square."""
    PAD = 4

    def __init__(self, mat: str, size: int):
        self.mat, self.size = mat, size
        self.want: Dict[str, Tuple[float, float]] = {}
        self.owner: Dict[str, Patch] = {}
        self.rects: Dict[str, Tuple[int, int, int, int]] = {}

    def register(self, p: Patch) -> None:
        if p.key not in self.want:
            self.want[p.key], self.owner[p.key] = p.px, p

    def _shelves(self, s: float):
        rects, x, y, shelf = {}, 0, 0, 0
        for key, (w, h) in sorted(self.want.items(), key=lambda kv: (-kv[1][1], kv[0])):
            w = min(int(round(w * s)) + 2 * self.PAD, self.size)
            h = min(int(round(h * s)) + 2 * self.PAD, self.size)
            if x + w > self.size:
                x, y, shelf = 0, y + shelf, 0
            if y + h > self.size:
                return None
            rects[key] = (x, y, w, h)
            x, shelf = x + w, max(shelf, h)
        return rects

    def pack(self) -> None:
        lo, hi = 0.01, 64.0
        for _ in range(40):
            mid = math.sqrt(lo * hi)
            lo, hi = (mid, hi) if self._shelves(mid) else (lo, mid)
        self.rects = self._shelves(lo)

    def place(self, p: Patch, U, V):
        x, y, w, h = self.rects[p.key]
        q = self.PAD
        return np.stack([(x + q + U * (w - 2 * q)) / self.size, (y + q + V * (h - 2 * q)) / self.size], -1)

    def bake(self, seed: int) -> Dict[str, np.ndarray]:
        n = self.size
        alb = np.full((n, n, 3), 0.86, np.float32)
        nrm = np.full((n, n, 3), (0.5, 0.5, 1.0), np.float32)
        orm = np.full((n, n, 3), (1.0, 0.7, 0.0), np.float32)
        for i, (key, p) in enumerate(sorted(self.owner.items())):
            x, y, w, h = self.rects[key]
            c = Texels(p, w, h, self.PAD, seed * 1000 + i)
            if p.paint is not None:
                p.paint(c)
            s = np.s_[y:y + h, x:x + w]
            alb[s], nrm[s], orm[s] = c.finish()
        return {"albedo": alb, "normal": nrm, "orm": orm}


class Texels:
    """What a paint function works on: one atlas rectangle with its 3D positions and the layers to paint."""

    def __init__(self, p: Patch, w: int, h: int, pad: int, seed: int):
        self.patch, self.w, self.h, self.seed = p, w, h, seed
        u = (np.arange(w) + 0.5 - pad) / (w - 2 * pad)
        v = (np.arange(h) + 0.5 - pad) / (h - 2 * pad)
        self.u = np.mod(u, 1.0) if p.wrap else np.clip(u, 0, 1)
        self.v = np.clip(v, 0, 1)
        self.U, self.V = (a.astype(np.float32) for a in np.meshgrid(self.u, self.v))
        # Smooth curved surfaces do not need an evaluation per texel; half the rate is plenty & four times faster
        k = 2 if w * h > 250_000 else 1
        cu = np.linspace(0, 1, max(8, w // k))
        cv = np.linspace(0, 1, max(8, h // k))
        P = np.asarray(p.surf(cu, cv), np.float32)
        gu, gv = np.gradient(P, cu, axis=1), np.gradient(P, cv, axis=0)
        if p.wrap:
            e = (P[:, 1] - P[:, -2]) / (cu[2] - cu[0])
            gu[:, 0] = gu[:, -1] = e
        up = lambda A: _resample(A, self.u * (len(cu) - 1), self.v * (len(cv) - 1))
        self.P, self.du, self.dv = up(P), up(gu), up(gv)
        self.su = np.maximum(np.linalg.norm(self.du, axis=-1), 1e-4)       # metres per unit of u, v
        self.sv = np.maximum(np.linalg.norm(self.dv, axis=-1), 1e-4)
        self.lu, self.lv = float(np.median(self.su)), float(np.median(self.sv))
        self.height = np.zeros((h, w), np.float32)                         # metres
        self.col = np.full((h, w, 3), 0.86, np.float32)
        self.rough = np.full((h, w), 0.7, np.float32)
        self.metal = np.zeros((h, w), np.float32)
        self.ao = np.ones((h, w), np.float32)
        self._k = 0

    def noise(self, mm_u: float, mm_v: Optional[float] = None) -> np.ndarray:
        """Smooth periodic noise, standard deviation 1, with features of the given size on the real surface."""
        self._k += 1
        mm_v = mm_u if mm_v is None else mm_v
        rng = np.random.default_rng(self.seed * 77 + self._k)
        su = max(0.35, mm_u * 0.001 / self.lu * self.w / 3.2)
        sv = max(0.35, mm_v * 0.001 / self.lv * self.h / 3.2)
        # Coarse noise is made on a coarse grid
        ru, rv = max(1, int(su / 2.5)), max(1, int(sv / 2.5))
        w, h = max(8, self.w // ru), max(8, self.h // rv)
        su, sv = su * w / self.w, sv * h / self.h
        f = np.fft.rfft2(rng.standard_normal((h, w)).astype(np.float32))
        fu, fv = np.fft.rfftfreq(w), np.fft.fftfreq(h)[:, None]
        g = np.exp(-2 * np.pi ** 2 * ((fu * su) ** 2 + (fv * sv) ** 2))
        g[0, 0] = 0
        n = np.fft.irfft2(f * g, s=(h, w)).astype(np.float32)
        n /= max(float(n.std()), 1e-9)
        if (w, h) != (self.w, self.h):
            n = _resample(n[..., None], np.arange(self.w) * w / self.w, np.arange(self.h) * h / self.h, True)[..., 0]
        return n

    def blend(self, mask, rgb, rough=None, metal=None) -> None:
        m = np.clip(mask, 0, 1).astype(np.float32)
        self.col += (np.asarray(rgb, np.float32) - self.col) * m[..., None]
        if rough is not None:
            self.rough += (rough - self.rough) * m
        if metal is not None:
            self.metal += (metal - self.metal) * m

    def finish(self):
        p = self.patch
        hu = np.gradient(self.height, axis=1) * (self.w / self.su)
        hv = np.gradient(self.height, axis=0) * (self.h / self.sv)
        tu, tv = self.du / self.su[..., None], self.dv / self.sv[..., None]
        fine = np.cross(tu, tv)
        fl = np.linalg.norm(fine, axis=-1, keepdims=True)
        sign = -1.0 if p.flip else 1.0
        fine = np.where(fl > 0.08, fine / np.maximum(fl, 1e-6), 0) * sign
        low = fine
        if p.N is not None:
            g = p.N.astype(np.float32)
            low = _resample(g, np.interp(self.u, p.us, np.arange(len(p.us))), np.interp(self.v, p.vs, np.arange(len(p.vs))))
            low = low / np.maximum(np.linalg.norm(low, axis=-1, keepdims=True), 1e-6)
        fine = np.where(fl > 0.08, fine, low)
        # never let a crease of the sculpt turn further than the low-poly shading can carry
        d = (fine * low).sum(-1, keepdims=True)
        fine = np.where(d < 0.35, fine + low * np.clip(0.9 - d, 0, 2), fine)
        fine = fine / np.maximum(np.linalg.norm(fine, axis=-1, keepdims=True), 1e-6)
        high = fine - tu * hu[..., None] - tv * hv[..., None]
        t = tu - low * (tu * low).sum(-1, keepdims=True)
        t /= np.maximum(np.linalg.norm(t, axis=-1, keepdims=True), 1e-6)
        b = np.cross(low, t)
        b *= np.where((b * tv).sum(-1, keepdims=True) < 0, -1.0, 1.0)
        ts = np.stack([(high * t).sum(-1), (high * b).sum(-1), np.maximum((high * low).sum(-1), 0.12)], -1)
        ts /= np.linalg.norm(ts, axis=-1, keepdims=True)
        # cavities of the painted relief gather dirt & shade
        broad = _blur(self.height, max(2, int(0.0022 / self.lu * self.w)), max(2, int(0.0022 / self.lv * self.h)))
        cav = np.clip((broad - self.height) / 0.0011, 0, 1)
        ao = np.clip(self.ao * (1 - 0.55 * cav), 0.2, 1)
        col = np.clip(self.col * (1 - 0.30 * (1 - ao))[..., None], 0, 1)
        orm = np.stack([ao, np.clip(self.rough, 0.03, 1), np.clip(self.metal, 0, 1)], -1)
        return col, (ts * 0.5 + 0.5).astype(np.float32), orm.astype(np.float32)


def _resample(A, x, y, wrap=False):
    """Bilinear on a tensor grid of fractional indices."""
    h, w = A.shape[:2]
    if wrap:
        x0, y0 = np.floor(x).astype(int), np.floor(y).astype(int)
        fx, fy = (x - x0).astype(np.float32), (y - y0).astype(np.float32)
        x0, x1, y0, y1 = x0 % w, (x0 + 1) % w, y0 % h, (y0 + 1) % h
    else:
        x0 = np.clip(np.floor(x).astype(int), 0, max(w - 2, 0))
        y0 = np.clip(np.floor(y).astype(int), 0, max(h - 2, 0))
        fx, fy = np.clip(x - x0, 0, 1).astype(np.float32), np.clip(y - y0, 0, 1).astype(np.float32)
        x1, y1 = np.minimum(x0 + 1, w - 1), np.minimum(y0 + 1, h - 1)
    fx, fy = fx[None, :, None], fy[:, None, None]
    R0 = A[y0][:, x0] * (1 - fx) + A[y0][:, x1] * fx
    R1 = A[y1][:, x0] * (1 - fx) + A[y1][:, x1] * fx
    return R0 * (1 - fy) + R1 * fy


def _blur(a, ru, rv):
    for axis, r in ((1, min(ru, a.shape[1] // 3)), (0, min(rv, a.shape[0] // 3))):
        if r < 1:
            continue
        for _ in range(2):
            pad = [(0, 0), (0, 0)]
            pad[axis] = (r + 1, r)
            c = np.cumsum(np.pad(a, pad, mode="edge"), axis=axis, dtype=np.float64)
            n = a.shape[axis]
            hi = np.take(c, np.arange(2 * r + 1, 2 * r + 1 + n), axis=axis)
            lo = np.take(c, np.arange(0, n), axis=axis)
            a = ((hi - lo) / (2 * r + 1)).astype(np.float32)
    return a


def grid_tube(centre, ra, rb, p=2.0, vk=None, ref=(0, 0, 1), deform=None, a0=0.0) -> Surface:
    """
    Tube along a centre line. Cross-sections are superellipses with half axes ra (sideways) and rb (along `ref`).
    deform(a, v) adds metres to the radius; a = 0 points sideways, a = pi/2 along ref.
    """
    C = np.asarray(centre, np.float64)
    vk = linspace_t(len(C)) if vk is None else np.asarray(vk, np.float64)
    ra, rb = np.broadcast_to(np.asarray(ra, float), (len(C),)), np.broadcast_to(np.asarray(rb, float), (len(C),))
    ref = np.asarray(ref, np.float64)

    def surf(u, v):
        c = spline(vk, C, v)
        e = 1e-3
        t = normed(spline(vk, C, np.minimum(v + e, 1)) - spline(vk, C, np.maximum(v - e, 0)))
        side = normed(np.cross(t, ref))
        up = np.cross(side, t)
        a = TAU * u + a0
        sa, ca = superellipse(a, p)
        A, B = curve(vk, ra, v)[:, None], curve(vk, rb, v)[:, None]
        if deform is not None:
            d = deform(a[None, :], v[:, None])
            A, B = A + d, B + d
        return c[:, None] + (A * ca)[..., None] * side[:, None] + (B * sa)[..., None] * up[:, None]
    return surf


def box_surface(centre, size, p=6.0, axes=None, bulge=0.0) -> Surface:
    """Rounded box as a closed tube along its second axis; cap both ends."""
    c, (sx, sy, sz) = np.asarray(centre, float), size
    R = np.eye(3) if axes is None else np.asarray(axes, float)

    def surf(u, v):
        sa, ca = superellipse(TAU * u + math.pi / 4, p)
        edge = np.minimum(v, 1 - v)
        k = 1 - 0.06 * (1 - smooth(0, 0.08, edge)) + bulge * np.sin(np.pi * v)
        y = (v - 0.5) * sy
        L = np.stack([0.5 * sx * k[:, None] * sa, np.broadcast_to(y[:, None], (len(v), len(u))), 0.5 * sz * k[:, None] * ca], -1)
        return c + L @ R
    return surf


# =====================================================================================================================
# 3. SKELETON AND SKIN WEIGHTS
# =====================================================================================================================

def load_skeleton():
    data = json.loads(CLIPS_JSON.read_text(encoding="utf-8"))
    skel = data["skeleton"]
    order, bones, world = list(skel["bone_order"]), list(skel["bones"]), {}
    for b in bones:
        rest = np.array(b["rest_pos"], float)
        world[b["name"]] = rest if b["parent"] is None else world[b["parent"]] + rest
    assert len(order) == 19 and [b["name"] for b in bones] == order, "npc_motion_clips.json: unexpected skeleton"
    return order, bones, world, data["clips"]


BONES, BONE_LIST, JOINTS, CLIPS = load_skeleton()
BI = {n: i for i, n in enumerate(BONES)}


def weigh(tag: str, P: np.ndarray) -> np.ndarray:
    """Smooth weights over the 19 bones (at most 4 per vertex) from rest-pose positions, so touching surfaces always agree."""
    x, y, z = P[:, 0], P[:, 1], P[:, 2]
    ax = np.abs(x)
    W = np.zeros((len(P), 19))

    def put(bone, w):
        W[:, BI[bone]] += w

    def legs(total, spread=0.055):
        """Shares `total` between both thighs, evenly on the midline."""
        r = smooth(-spread, spread, x)
        put("Thigh_R", total * r)
        put("Thigh_L", total * (1 - r))

    side = "L" if tag.endswith("_l") else "R"
    if tag in BI:
        put(tag, 1.0)
    elif tag == "head":
        # The skull is rigid, the throat is shared with the neck
        front = smooth(0.02, -0.06, z)
        head = smooth(1.492 - 0.012 * front, 1.535 - 0.022 * front, y)
        chest = (1 - smooth(1.405, 1.462, y)) * (1 - head)
        put("Head", head)
        put("Chest", chest)
        put("Neck", 1 - head - chest)
    elif tag == "hair_long":
        loose = (1 - smooth(1.36, 1.50, y)) * 0.55
        put("Head", 1 - loose)
        put("Chest", loose)
    elif tag == "scarf":
        up = smooth(1.44, 1.52, y) * 0.35
        put("Neck", up)
        put("Chest", 1 - up)
    elif tag == "backpack":
        low = (1 - smooth(1.04, 1.26, y)) * 0.35
        put("Spine", low)
        put("Chest", 1 - low)
    elif tag == "torso":
        pel, che = 1 - smooth(0.95, 1.08, y), smooth(1.08, 1.24, y)
        spi = 1 - pel - che
        thigh = (1 - smooth(0.800, 0.965, y)) * 0.97                        # like the trousers below, so hips never poke through
        pel = pel * (1 - thigh)
        sh = smooth(0.105, 0.190, ax) * smooth(1.24, 1.37, y)
        ua = smooth(0.165, 0.225, ax) * smooth(1.20, 1.34, y) * 0.55
        sh = sh * 0.60 * (1 - ua)
        neck = smooth(1.430, 1.490, y) * 0.35
        rest = (1 - sh - ua) * (1 - neck)
        for b, w in (("Pelvis", pel), ("Spine", spi), ("Chest", che)):
            put(b, w * rest)
        put("Neck", neck * (1 - sh - ua))
        legs(thigh * rest)
        r = (x > 0).astype(float)
        for s, m in (("R", r), ("L", 1 - r)):
            put(f"Shoulder_{s}", sh * m)
            put(f"UpperArm_{s}", ua * m)
    elif tag.startswith("arm"):
        out = smooth(0.150, 0.225, ax)
        cap = smooth(1.300, 1.400, y)
        ch = cap * (1 - out) * 0.45
        sh = cap * (1 - 0.72 * out) * 0.60 * (1 - ch)
        arm = 1 - ch - sh
        elbow, wrist = 1 - smooth(1.055, 1.155, y), 1 - smooth(0.838, 0.886, y)
        put("Chest", ch)
        put(f"Shoulder_{side}", sh)
        put(f"UpperArm_{side}", arm * (1 - elbow))
        put(f"Forearm_{side}", arm * elbow * (1 - wrist))
        put(f"Hand_{side}", arm * elbow * wrist)
    elif tag.startswith("hand"):
        fa = smooth(0.838, 0.886, y)
        put(f"Forearm_{side}", fa)
        put(f"Hand_{side}", 1 - fa)
    elif tag.startswith("leg"):
        # Same rule on both sides of the midline, so the two trouser halves never part
        hip = smooth(0.800, 0.960, y)
        spine = smooth(0.955, 1.03, y) * 0.35
        th = (1 - hip) * (1 - spine)
        own = lerp(1.0, smooth(-0.055, 0.055, ax), smooth(0.760, 0.845, y))
        knee, ankle = 1 - smooth(0.405, 0.545, y), 1 - smooth(0.050, 0.118, y)
        put("Spine", spine)
        put("Pelvis", hip * (1 - spine))
        other = "L" if side == "R" else "R"
        upper = th * (1 - knee)
        put(f"Thigh_{side}", upper * own)
        put(f"Thigh_{other}", upper * (1 - own))
        put(f"Shin_{side}", th * knee * (1 - ankle))
        put(f"Foot_{side}", th * knee * ankle)
    elif tag.startswith("shoe"):
        sh = smooth(0.085, 0.165, y) * 0.75
        put(f"Shin_{side}", sh)
        put(f"Foot_{side}", 1 - sh)
    else:
        raise KeyError(tag)
    W[W < 1e-3] = 0
    cut = np.sort(W, axis=1)[:, -4][:, None]
    W[W < cut] = 0
    return W / W.sum(axis=1, keepdims=True)


def quat_matrix(q):
    x, y, z, w = q
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def pose_matrices(clip: str, frame: int):
    """Skinning rotation & translation of every bone: posed = R @ v + t."""
    c = CLIPS[clip]
    G, O = {}, {}
    R, T = np.zeros((19, 3, 3)), np.zeros((19, 3))
    for b in BONE_LIST:
        n, par, off = b["name"], b["parent"], np.array(b["rest_pos"], float)
        r = quat_matrix(c["bones"][n][frame]) if n in c["bones"] else np.eye(3)
        if par is None:
            G[n], O[n] = r, off + np.array(c["root_pos"][frame])
        else:
            G[n], O[n] = G[par] @ r, O[par] + G[par] @ off
        R[BI[n]], T[BI[n]] = G[n], O[n] - G[n] @ JOINTS[n]
    return R, T


# =====================================================================================================================
# 4. THE HEAD: one continuous skull, face & neck surface with feature-aligned rows
# =====================================================================================================================

@dataclass
class Face:
    """Morphs of the head. Lengths in millimetres, added to or scaling the neutral face."""
    width: float = 1.0          # cranium & cheekbones
    jaw: float = 1.0            # width of the jaw
    chin: float = 0.0           # projection
    chin_w: float = 1.0
    cheek: float = 3.2          # cheekbone projection
    hollow: float = 1.2         # hollow below it
    brow: float = 3.2           # brow ridge
    nose: float = 1.0           # projection
    nose_w: float = 1.0
    hump: float = 0.0           # bridge profile, < 0 is scooped
    lips: float = 1.0           # fullness
    mouth_w: float = 23.5       # half width
    eye_open: float = 1.0
    eye_tilt: float = 1.4
    brow_y: float = 0.0
    brow_thick: float = 1.25
    neck: float = 1.0
    adam: float = 2.5
    lashes: float = 4.2
    age: float = 0.25           # 0 smooth .. 1 deeply lined
    stubble: float = 0.25
    lip_color: Tuple[float, float, float] = (0.86, 0.610, 0.575)


EYE_X, EYE_Y, CHIN_Y, CROWN_Y = 31.5, 1.6285, 1.516, 1.740          # mm, m, m, m
_HALF_X = np.array([0, 4.6, 9.2, 15.0, 20.0, 25.5, 31.5, 37.0, 42.5, 47.6, 55.0])    # columns over the face, mm at eye level
_HALF_PHI = np.array([64, 79, 94, 110, 128, 146, 163, 180.0])                         # the rest in degrees from the front
_P_FRONT, _W_EYE = 2.28, 74.0


def _phi_columns():
    f = _HALF_X / _W_EYE
    phi = np.degrees(np.arcsin(f ** (_P_FRONT / 2)))
    return np.concatenate([phi, _HALF_PHI])


_PHI = _phi_columns()
HEAD_NU = 2 * (len(_PHI) - 1)
_COL_TEX = np.concatenate([np.ones(len(_HALF_X) - 1), 1.25 * np.ones(1), 1.75 * np.ones(len(_HALF_PHI) - 1)])
HEAD_US = np.concatenate([[0], np.cumsum(np.concatenate([_COL_TEX[::-1], _COL_TEX]))]) / (2 * _COL_TEX.sum())
_PHI_ALL = np.concatenate([-_PHI[::-1], _PHI[1:]])

# rows: name, height at the front, side & back (metres)
_ROWS = [
    ("neck0", 1.400, 1.402, 1.424), ("neck1", 1.442, 1.452, 1.474), ("neck2", 1.476, 1.497, 1.522),
    ("throat", 1.5020, 1.530, 1.556), ("under", 1.5095, 1.5440, 1.5700), ("menton", 1.5180, 1.5560, 1.5800),
    ("pogonion", 1.5290, 1.5660, 1.5880), ("fold", 1.5405, 1.5745, 1.5950), ("lip_lo", 1.5480, 1.5815, 1.6010),
    ("lip_lo_full", 1.5530, 1.5870, 1.6060), ("stomion", 1.5585, 1.5920, 1.6100), ("lip_up_full", 1.5630, 1.5970, 1.6140),
    ("lip_up", 1.5680, 1.6020, 1.6180), ("subnasale", 1.5805, 1.6080, 1.6230), ("under_tip", 1.5835, 1.6130, 1.6270),
    ("tip", 1.5920, 1.6180, 1.6310), ("supratip", 1.6020, 1.6230, 1.6350), ("mid_nose", 1.6115, 1.6280, 1.6390),
    ("lid_crease_lo", 1.6185, 1.6325, 1.6430), ("lid_lo", 1.6245, 1.6365, 1.6470), ("lid_up", 1.6335, 1.6420, 1.6520),
    ("lid_crease_up", 1.6372, 1.6465, 1.6560), ("socket", 1.6430, 1.6515, 1.6600), ("brow", 1.6510, 1.6580, 1.6655),
    ("brow_top", 1.6605, 1.6665, 1.6740), ("forehead", 1.6760, 1.6800, 1.6860), ("hairline", 1.6945, 1.6970, 1.7010),
    ("vertex1", 1.7130, 1.7150, 1.7170), ("vertex2", 1.7280, 1.7290, 1.7300), ("vertex3", 1.7368, 1.7370, 1.7374),
    ("crown", 1.740, 1.740, 1.740),
]
ROW = {r[0]: i for i, r in enumerate(_ROWS)}
# Steep, detailed rows get a larger share of the texture than flat ones
_ROW_TEX = np.array([10, 9, 7, 6, 6, 8, 9, 8, 6, 7, 7, 6, 11, 7, 9, 9, 9, 8, 7, 11, 5, 7, 9, 10, 11, 12, 11, 9, 7, 5], float)
HEAD_VS = np.concatenate([[0], np.cumsum(_ROW_TEX)]) / _ROW_TEX.sum()


def _dome(y, ym, yt, p=2.25):
    """1 at ym, 0 at the crown, like the top of a skull."""
    q = np.clip((y - ym) / (yt - ym), 0, 1)
    return (1 - q ** p) ** (1 / p)


class Head:
    def __init__(self, face: Face):
        self.f = face
        self.eye_c = np.array([EYE_X * 0.001, EYE_Y, 0.0])
        self.eye_r = np.array([16.2, 13.4, 12.4])                    # mm; wider than deep, so it fills the lids to the corners
        x = np.array([EYE_X])
        self.eye_c[2] = -(self._depth_at(x, np.array([EYE_Y]))[0] - 4.6 - self.eye_r[2]) * 0.001

    # --- rows -----------------------------------------------------------------------------------------------------
    def _phi(self, u):
        return curve(HEAD_US, _PHI_ALL, u)

    def lid_lines(self, xmm):
        """Lower & upper lid edge (metres) at lateral positions in mm."""
        f = self.f
        e = (np.abs(xmm) - EYE_X) / 15.2
        c = np.clip(1 - np.abs(e) ** 2.2, 0, 1)
        tilt = f.eye_tilt * 0.5 * np.clip(e, -1.6, 1.6)
        hi = 5.1 * c ** 0.82 * (1 - 0.13 * np.clip(e, -1, 1)) * f.eye_open
        lo = -4.3 * c ** 0.95 * (1 + 0.16 * np.clip(e, -1, 1)) * (0.5 + 0.5 * f.eye_open)
        return EYE_Y + (lo + tilt - 0.35) * 0.001, EYE_Y + (hi + tilt + 0.35) * 0.001

    def _rows_at(self, u):
        phi = self._phi(u)
        a = np.abs(phi)
        fx, _ = superellipse(np.radians(phi), _P_FRONT)
        x = fx * _W_EYE
        ax = np.abs(x)
        side, back = smooth(20, 92, a), smooth(95, 172, a)
        R = np.array([r[1:] for r in _ROWS])
        Y = R[:, :1] + (R[:, 1:2] - R[:, :1]) * side + (R[:, 2:3] - R[:, 1:2]) * back
        front = a < 90

        def put(name, y, w):
            Y[ROW[name]] = lerp(Y[ROW[name]], y, np.where(front, w, 0))
        # eyelids
        lo, hi = self.lid_lines(x)
        w = smooth(12.0, 15.6, ax) * (1 - smooth(49, 62, ax))
        put("lid_lo", lo, w)
        put("lid_up", hi, w)
        put("lid_crease_lo", lo - 0.0058, w)
        put("lid_crease_up", hi + 0.0034, w)
        put("socket", hi + 0.0094, w * 0.8)
        # eyebrows: inner end low, arch at two thirds
        by = EYE_Y + (self.f.brow_y + 20.5 + 3.4 * gauss(ax, 41, 15)) * 0.001
        put("brow", by, smooth(4, 14, ax) * (1 - smooth(58, 68, ax)))
        # lips: the head narrows here, so the lateral position is rescaled
        xm = np.abs(fx) * 57.0
        q = xm / self.f.mouth_w
        inside = np.clip(1 - q ** 2, 0, 1)
        m = 1.5585 + (0.35 * gauss(xm, 0, 5) - 0.7 * gauss(xm, 9, 6) + 0.5 * smooth(14, 26, xm)) * 0.001
        bow = (6.9 + 1.4 * gauss(xm, 4.6, 3.4) - 1.0 * gauss(xm, 0, 2.2)) * inside ** 0.72 * (0.75 + 0.25 * self.f.lips)
        low = 8.4 * inside ** 0.62 * (0.7 + 0.3 * self.f.lips)
        wm = 1 - smooth(1.05, 1.55, q)
        put("stomion", m, wm)
        put("lip_up", m + (bow + 1.0) * 0.001, wm)
        put("lip_up_full", m + (bow * 0.5 + 0.6) * 0.001, wm)
        put("lip_lo", m - (low + 1.0) * 0.001, wm)
        put("lip_lo_full", m - (low * 0.48 + 0.6) * 0.001, wm)
        # the wings of the nose reach lower than its base line
        wing = gauss(np.abs(fx) * 70.0, 14.0, 6.5)
        put("subnasale", Y[ROW["subnasale"]] + 0.0005, wing)
        for k in range(1, len(_ROWS)):                                # keep rows in order whatever the morphs do
            Y[k] = np.maximum(Y[k], Y[k - 1] + 0.0007)
        Y = np.minimum(Y, CROWN_Y)
        Y[-1] = CROWN_Y
        return phi, Y

    # --- skull & neck ----------------------------------------------------------------------------------------------
    def _slices(self, y):
        f = self.f
        jaw = f.jaw * (1 - smooth(1.572, 1.60, y)) + f.width * smooth(1.572, 1.60, y)
        W = curve([1.500, 1.516, 1.524, 1.533, 1.545, 1.560, 1.576, 1.592, 1.610, 1.630, 1.655],
                  [0.022, 0.030, 0.0385, 0.0455, 0.0515, 0.0570, 0.0618, 0.0668, 0.0715, 0.0738, 0.0752], y) * jaw
        W = W * lerp(f.chin_w, 1.0, smooth(1.518, 1.548, y))
        F = curve([1.500, 1.516, 1.5225, 1.530, 1.5405, 1.552, 1.5585, 1.570, 1.582, 1.600, 1.620, 1.634, 1.655, 1.672],
                  [0.070, 0.0815, 0.0875, 0.0898, 0.0872, 0.0880, 0.0885, 0.0892, 0.0892, 0.0895, 0.0905, 0.0922, 0.0955, 0.0950], y)
        B = curve([1.500, 1.535, 1.560, 1.580, 1.600, 1.630, 1.660], [0.040, 0.050, 0.064, 0.078, 0.089, 0.0985, 0.1005], y)
        W, F, B = W * _dome(y, 1.655, CROWN_Y, 2.15), F * _dome(y, 1.668, CROWN_Y, 2.35), B * _dome(y, 1.660, CROWN_Y, 2.2)
        return W, F + f.chin * 0.001 * gauss(y, 1.528, 0.012), B

    def _neck(self, y):
        n = self.f.neck
        W = curve([1.39, 1.425, 1.460, 1.500, 1.540, 1.58], [0.072, 0.0580, 0.0500, 0.0468, 0.0480, 0.053], y) * n
        F = curve([1.39, 1.425, 1.460, 1.495, 1.512, 1.53], [0.046, 0.0410, 0.0405, 0.0415, 0.0440, 0.050], y) * lerp(n, 1, 0.5)
        B = curve([1.39, 1.425, 1.460, 1.500, 1.540, 1.58], [0.086, 0.0780, 0.0700, 0.0660, 0.0660, 0.072], y) * lerp(n, 1, 0.5)
        return W, F, B

    def _base(self, phi, y, k):
        """Position without features. k: 0 neck .. 1 skull."""
        fx, fz = superellipse(np.radians(phi), _P_FRONT)
        Wh, Fh, Bh = self._slices(y)
        Wn, Fn, Bn = self._neck(y)
        W, F, B = lerp(Wn, Wh, k), lerp(Fn, Fh, k), lerp(Bn, Bh, k)
        mid = lerp(0.014, 0.010, k)
        return np.stack([W * fx, y, mid - np.where(fz > 0, (F + mid) * fz, (B - mid) * fz)], -1)

    def _depth_at(self, xmm, y):
        """Forward position (mm) of the featureless face at lateral xmm."""
        W, F, _ = self._slices(y)
        fx = np.clip(np.abs(xmm) * 0.001 / W, 0, 1)
        fz = (1 - fx ** _P_FRONT) ** (1 / _P_FRONT)
        return ((F + 0.010) * fz - 0.010) * 1000

    # --- features, in millimetres ------------------------------------------------------------------------------------
    def _features(self, x, h):
        """Forward & outward displacement at lateral x and height h above the chin (mm)."""
        f = self.f
        ax = np.abs(x)
        fwd, out = np.zeros_like(x), np.zeros_like(x)
        # nose: bridge, tip, wings, nostrils
        ridge = curve([58, 62.0, 64.2, 66.3, 69.0, 72.5, 76.5, 81, 88, 97, 106, 114, 121, 128],
                      [0, 0.6, 3.2, 10.5, 16.6, 19.8, 21.0, 20.0, 16.8, 12.8, 8.8, 5.4, 2.0, 0], h) * f.nose
        ridge += f.hump * gauss(h, 98, 9)
        wid = curve([60, 68, 76, 84, 96, 110, 124], [12.0, 12.0, 11.6, 9.9, 8.4, 7.8, 10.0], h) * f.nose_w
        fwd += ridge * np.exp(-(ax / wid) ** 2.5)
        wing = gauss(ax, 14.0 * f.nose_w, 5.0) * gauss(h, 71.5, 6.4)
        fwd += 10.5 * wing
        fwd -= 2.2 * gauss(ax, 19.5 * f.nose_w, 2.6) * gauss(h, 73, 7)                       # groove behind the wing
        fwd -= 1.4 * gauss(ax, 9.3 * f.nose_w, 2.2) * gauss(h, 77, 4.5)                      # between tip & wing
        fwd -= 9.5 * gauss(ax, 6.9 * f.nose_w, 3.0) * gauss(h, 66.2, 1.9)                    # nostril
        # brow ridge, sockets, temples
        fwd += f.brow * (gauss(ax, 24, 15) * gauss(h, 133 + f.brow_y * 0.5, 6.5) + 0.35 * gauss(ax, 0, 9) * gauss(h, 135, 8))
        fwd -= 5.0 * gauss(ax, 31, 15.5) * gauss(h, 114, 9.5)
        fwd -= 5.4 * gauss(ax, 15.2, 5.6) * gauss(h, 116, 8.5)
        fwd -= 1.3 * gauss(ax, 30, 12) * gauss(h, 99, 4.5) * (0.5 + f.age)                   # tear trough
        out -= 2.4 * gauss(ax, 66, 13) * gauss(h, 139, 16)
        # cheeks
        fwd += f.cheek * gauss(ax, 42, 15) * gauss(h, 92, 11)
        out += 0.85 * f.cheek * gauss(ax, 60, 13) * gauss(h, 94, 10)
        fwd -= f.hollow * gauss(ax, 42, 11) * gauss(h, 61, 13)
        out -= 0.8 * f.hollow * gauss(ax, 56, 12) * gauss(h, 62, 14)
        fold = ax - (17.5 + (71 - h) * 0.56)                                                # nostril wing to mouth corner
        along = smooth(36, 46, h) * (1 - smooth(68, 74, h))
        fwd += (0.35 + 1.1 * f.age) * (gauss(fold, 4.8, 4.6) - 0.9 * gauss(fold, 0, 2.3)) * along
        # muzzle, philtrum, lips, chin
        fwd += 2.2 * np.exp(-(ax / 25.0) ** 2.6) * gauss(h, 46, 17)
        phil = smooth(51, 54, h) * (1 - smooth(61, 65, h))
        fwd += (0.9 * gauss(ax, 4.5, 1.8) - 1.3 * gauss(ax, 0, 2.5)) * phil
        fwd += 4.2 * gauss(ax, 0, 16 * f.chin_w) * gauss(h, 11.5, 9.5) - 2.6 * gauss(ax, 0, 19) * gauss(h, 27.5, 4.2)
        fwd -= 1.1 * gauss(ax, f.mouth_w + 1.5, 3.0) * gauss(h, 42.5, 4.0)                   # corner of the mouth
        # angle of the jaw
        out += 1.6 * f.jaw * gauss(ax, 53, 9) * gauss(h, 36, 12)
        return fwd, out

    def _lips(self, x, y, Y):
        """Roll of the lips, from the rows themselves."""
        f = self.f
        q = np.clip(np.abs(x) / f.mouth_w, 0, 1.2)
        side = np.clip(1 - q ** 2.4, 0, 1) ** 0.7
        m, up, lo = Y[ROW["stomion"]][None], Y[ROW["lip_up"]][None], Y[ROW["lip_lo"]][None]
        a = np.clip((y - m) / np.maximum(up - m, 1e-5), 0, 1)
        b = np.clip((m - y) / np.maximum(m - lo, 1e-5), 0, 1)
        up_roll = 2.5 * f.lips * (np.sin(np.pi * a ** 0.80)) ** 0.9 * (1 + 0.30 * gauss(x, 0, 4)) * (a > 0)
        lo_roll = 3.1 * f.lips * (np.sin(np.pi * b ** 0.78)) ** 0.9 * (1 - 0.16 * gauss(x, 0, 3)) * (b > 0)
        seam = -2.4 * np.exp(-((y - m) * 1000 / 1.3) ** 2)
        return (up_roll + lo_roll + seam) * side + seam * 0.25 * gauss(np.abs(x), f.mouth_w, 3)

    def surf(self, u, v):
        phi, Yr = self._rows_at(u)
        y = curve(HEAD_VS, Yr, v)
        k = smooth(HEAD_VS[ROW["throat"]] - 0.012, HEAD_VS[ROW["menton"]], v)[:, None]
        P = self._base(phi[None, :], y, k)
        x, h = P[..., 0] * 1000, (y - CHIN_Y) * 1000
        ax = np.abs(x)
        face = (1 - smooth(70, 100, np.abs(phi)))[None, :] * smooth(0.0, 0.7, k)
        fwd, out = self._features(x, h)
        fwd = (fwd + self._lips(x, y, Yr)) * face
        out = out * face
        # lids drape over the eyeball
        d = -P[..., 2] * 1000 + fwd
        ex, ey = ax - self.eye_c[0] * 1000, (y - self.eye_c[1]) * 1000
        rx, ry, rz = self.eye_r + [0.6, 1.5, 1.35]
        q = (ex / rx) ** 2 + (ey / ry) ** 2
        ball = -self.eye_c[2] * 1000 + rz * np.sqrt(np.clip(1 - q, 0, 1))
        w = 2.2
        mix = np.clip(0.5 + 0.5 * (ball - d) / w, 0, 1)
        drape = d + (ball - d) * mix + w * mix * (1 - mix) * 0.5
        d = np.where((q < 1) & (face > 0.5), lerp(d, drape, smooth(1.0, 0.72, q)), d)
        # neck muscles & larynx
        nk = 1 - k
        sterno = gauss(np.abs(phi)[None, :], 18 + (y - 1.40) * 560, 13) * smooth(1.40, 1.43, y) * (1 - smooth(1.515, 1.555, y))
        d = d + nk * self.f.adam * gauss(ax, 0, 9) * gauss(y, 1.474, 0.013)
        r = np.stack([P[..., 0], np.zeros_like(y), P[..., 2] - 0.012], -1)
        r = normed(r)
        P = np.stack([P[..., 0], y, -d * 0.001], -1)
        push = (out + nk * 2.6 * sterno) * 0.001
        return P + r * push[..., None]

    def find(self, xmm, y):
        """(u, v) of points on the face given lateral mm & height."""
        uu = np.linspace(0.18, 0.82, 400)
        fx, _ = superellipse(np.radians(self._phi(uu)), _P_FRONT)
        u = np.interp(np.asarray(xmm) / _W_EYE, fx, uu)
        _, Y = self._rows_at(u)
        v = np.array([np.interp(yy, Y[:, i], HEAD_VS) for i, yy in enumerate(y)])
        return u, v


def rasterize_hairs(c: Texels, head: Head, strokes, width: float) -> np.ndarray:
    """Draws fine hairs, given as (n, steps, 2) arrays of (x mm, y m), into the head texture. Returns coverage 0..1."""
    n, steps, _ = strokes.shape
    u, v = head.find(strokes[..., 0].ravel(), strokes[..., 1].ravel())
    X = (u * (c.w - 2 * Atlas.PAD) + Atlas.PAD).reshape(n, steps)
    Y = (v * (c.h - 2 * Atlas.PAD) + Atlas.PAD).reshape(n, steps)
    fine = np.linspace(0, steps - 1, 36)
    i0 = np.minimum(fine.astype(int), steps - 2)
    f = fine - i0
    X, Y = X[:, i0] * (1 - f) + X[:, i0 + 1] * f, Y[:, i0] * (1 - f) + Y[:, i0 + 1] * f
    taper = np.sqrt(np.clip(1 - np.linspace(0, 1, 36) ** 2, 0.05, 1))[None] * np.ones((n, 1))
    out = np.zeros((c.h, c.w), np.float32)
    r = int(math.ceil(width)) + 1
    for dy in range(-r, r + 1):
        for dx in range(-r, r + 1):
            xi, yi = np.floor(X).astype(int) + dx, np.floor(Y).astype(int) + dy
            d2 = (xi + 0.5 - X) ** 2 + (yi + 0.5 - Y) ** 2
            val = np.exp(-d2 / (0.5 * (width * taper) ** 2)) * np.minimum(1, 0.35 + taper)
            ok = (xi >= 0) & (xi < c.w) & (yi >= 0) & (yi < c.h)
            np.maximum.at(out, (yi[ok], xi[ok]), val[ok].astype(np.float32))
    return out


def brow_strokes(face: Face, side: int, rng) -> np.ndarray:
    n = int(330 * face.brow_thick)
    a = rng.beta(1.15, 1.25, n)                                        # 0 at the nose .. 1 at the temple
    x0 = 12.5 + a * 39.0
    thick = (4.9 * (1 - a) ** 0.55 * smooth(-0.10, 0.10, a) + 1.1) * face.brow_thick
    arch = EYE_Y * 1000 + face.brow_y + 19.2 + 4.6 * np.sin(np.clip(a, 0, 1) ** 1.25 * np.pi * 0.86) - 2.4 * a
    b = rng.uniform(-0.5, 0.5, n)
    y0 = arch + b * thick
    lean = np.radians(lerp(74, 12, np.clip(a * 1.9, 0, 1)) - b * 42 * np.clip(a * 3, 0, 1) + rng.normal(0, 7, n))
    length = rng.uniform(4.5, 8.0, n) * (1 - 0.35 * a)
    s = np.linspace(0, 1, 5)[None]
    bend = lean[:, None] - 0.55 * s
    x = x0[:, None] + length[:, None] * s * np.cos(bend)
    y = y0[:, None] + length[:, None] * s * np.sin(bend) * 0.75
    return np.stack([side * x, y * 0.001], -1)


def skin_base(c: Texels, seed_mm=1.0) -> None:
    """Bright neutral-warm skin: living_npcs.gd multiplies it with one of ten skin tones."""
    c.col[:] = (0.945, 0.905, 0.878)
    blotch, fine = c.noise(14), c.noise(2.2)
    c.col *= (1 + 0.010 * blotch + 0.008 * fine)[..., None]
    c.col[..., 1] -= 0.008 * np.clip(blotch, 0, 2)
    c.col[..., 2] -= 0.010 * np.clip(blotch, 0, 2)
    # pores & the fine net of lines between them
    pores = np.clip(c.noise(0.85) - 0.55, 0, None)
    net = np.abs(c.noise(1.5))
    c.height += (-0.000034 * pores - 0.000016 * np.clip(0.35 - net, 0, 1) / 0.35 + 0.000012 * c.noise(4.0)).astype(np.float32)
    c.rough[:] = 0.50 + 0.022 * c.noise(3.0) + 0.02 * pores


def flush(c: Texels, mask, amount=1.0) -> None:
    """Blood close below the surface."""
    m = (np.clip(mask, 0, 1) * amount)[..., None]
    c.col *= 1 - m * np.array([0.015, 0.150, 0.165], np.float32)


def paint_head(head: Head):
    f = head.f

    def paint(c: Texels):
        rng = np.random.default_rng(c.seed)
        skin_base(c)
        x, y = c.P[..., 0] * 1000, c.P[..., 1]
        ax, h, z = np.abs(x), (y - CHIN_Y) * 1000, c.P[..., 2]
        front = smooth(0.0, -0.035, z)
        _, Y = head._rows_at(c.u)
        # blood: cheeks, nose, ears' surroundings, chin, lids
        flush(c, gauss(ax, 40, 17) * gauss(h, 84, 15) * front, 0.55)
        flush(c, gauss(ax, 0, 15) * gauss(h, 75, 9) * front, 0.95)
        flush(c, gauss(ax, 0, 15) * gauss(h, 11, 9) * front, 0.40)
        lo, hi = head.lid_lines(x)
        eye = np.exp(-(np.clip((ax - EYE_X) / 17.5, -2, 2)) ** 4) * front
        flush(c, eye * np.exp(-((y - hi) * 1000 / 4.0) ** 2), 0.55)
        flush(c, eye * np.exp(-((y - lo) * 1000 / 4.5) ** 2), 0.80)
        # thin skin below the eye lets the veins through
        under = gauss(ax, 27, 13) * np.exp(-((y - lo + 0.0065) * 1000 / 4.6) ** 2) * front
        c.col *= 1 - (under * (0.06 + 0.09 * f.age))[..., None] * np.array([1.0, 0.95, 0.62], np.float32)
        # soft occlusion where the sculpt is deep
        deep = (0.75 * eye * np.exp(-(((y - hi) * 1000 - 3.6) / 1.5) ** 2)
                + 0.55 * gauss(ax, 16, 5) * gauss(h, 117, 6) * front
                + 0.62 * gauss(ax, 18.8 * f.nose_w, 1.7) * gauss(h, 70.5, 5.5) * front
                + 0.40 * gauss(ax, 0, 22) * gauss(h, 27.5, 3.0) * front)
        nostril = np.exp(-((ax - 6.9 * f.nose_w) / 3.1) ** 2 - ((h - 66.0) / 2.0) ** 2) * front
        c.ao *= 1 - np.clip(deep, 0, 1) * 0.55
        c.col *= 1 - np.clip(deep, 0, 1)[..., None] * np.array([0.10, 0.17, 0.19], np.float32)
        c.blend(np.clip(nostril * 1.5 - 0.35, 0, 1), (0.16, 0.065, 0.055), 0.8)
        # lips
        m, up, low = Y[ROW["stomion"]][None], Y[ROW["lip_up"]][None], Y[ROW["lip_lo"]][None]
        edge = 0.0006
        lip = smooth(low - edge, low + edge, y) * (1 - smooth(up - edge, up + edge, y)) * front
        lip = lip * (1 - smooth(f.mouth_w - 1.5, f.mouth_w + 1.2, ax))
        c.blend(lip * (0.86 + 0.06 * c.noise(2.5)), f.lip_color, 0.34)
        ridge = c.noise(1.05, 9.0)
        c.height += (lip * (0.00006 * ridge - 0.00003 * np.abs(c.noise(0.6, 6.0)))).astype(np.float32)
        c.blend(np.exp(-((y - m) * 1000 / 0.62) ** 2) * (1 - smooth(f.mouth_w - 1, f.mouth_w + 2.5, ax)) * front * 0.92,
                (0.30, 0.12, 0.11), 0.5)
        rim = (np.exp(-((y - up) * 1000 / 0.8) ** 2)) * (1 - smooth(f.mouth_w * 0.7, f.mouth_w, ax)) * front
        c.height += (0.00022 * rim).astype(np.float32)
        # waterline & base of the lashes
        c.blend(eye * np.exp(-(((y - hi) * 1000 + 0.1) / 0.75) ** 2) * (ax < EYE_X + 16.5), (0.16, 0.10, 0.085), 0.5)
        c.blend(0.55 * eye * np.exp(-(((y - lo) * 1000 - 0.1) / 0.6) ** 2) * (ax < EYE_X + 15.5), (0.42, 0.25, 0.22), 0.4)
        c.height -= (0.00042 * eye * np.exp(-(((y - hi) * 1000 - 3.5 - 0.5 * f.age) / 0.75) ** 2)).astype(np.float32)
        # T-zone shines, cheeks are matte
        tz = np.clip(gauss(ax, 0, 15) * gauss(h, 82, 22) + 0.9 * gauss(ax, 0, 34) * gauss(h, 155, 17), 0, 1) * front
        c.rough -= (0.15 * tz).astype(np.float32)
        c.rough += (0.07 * gauss(ax, 46, 18) * gauss(h, 70, 24) * front).astype(np.float32)
        c.rough -= (0.10 * eye * np.exp(-((y - hi) * 1000 - 2) ** 2 / 9)).astype(np.float32)
        # pores are largest on nose & inner cheeks
        big = np.clip(c.noise(1.05) - 0.75, 0, None) * np.clip(gauss(ax, 0, 26) * gauss(h, 78, 16), 0, 1) * front
        c.height -= (0.00006 * big).astype(np.float32)
        # lines of expression
        age = f.age
        wob = c.noise(26, 9) * 0.9
        for k, hh in enumerate((147, 153.5, 160.5)):
            c.height -= (0.00016 * age * np.exp(-((h - hh - wob - 1.6 * gauss(ax, 0, 20)) / 0.8) ** 2)
                         * np.exp(-(ax / 44) ** 4) * front).astype(np.float32)
        for s in (-1, 1):
            c.height -= (0.00014 * age * np.exp(-((x * s - 6.0 - 0.12 * (h - 135)) / 0.8) ** 2) * gauss(h, 135, 7) * front).astype(np.float32)
        fan_r, fan_a = np.hypot(ax - 44, h - 112), np.degrees(np.arctan2(h - 112, ax - 44))
        for a0 in (-30, -10, 10, 30):
            c.height -= (0.00013 * age * np.exp(-((fan_a - a0) * fan_r * 0.0175 / 0.7) ** 2)
                         * smooth(4, 7, fan_r) * (1 - smooth(13, 19, fan_r)) * (ax > 44) * front).astype(np.float32)
        fold = ax - (17.5 + (71 - h) * 0.56)
        c.height -= (0.00022 * (0.10 + age) * np.exp(-(fold / 0.9) ** 2) * smooth(40, 48, h) * (1 - smooth(67, 72, h)) * front).astype(np.float32)
        for yy in (1.452, 1.478):
            c.height -= (0.00018 * np.exp(-((y - yy - 0.006 * gauss(x, 0, 30)) / 0.0008) ** 2) * smooth(0.02, -0.02, z)).astype(np.float32)
        # freckles & a few moles
        fr = np.clip(c.noise(1.5) - 1.75, 0, 1) * np.clip(gauss(ax, 26, 24) * gauss(h, 88, 15), 0, 1) * front
        c.col *= 1 - (0.20 * fr)[..., None] * np.array([0.55, 0.9, 1.0], np.float32)
        # roots of beard & hair: a shadow that suits every hair colour and hides the edge of the hair shells
        grain = np.clip(0.55 + 0.45 * c.noise(0.55), 0, 1)
        beard = np.clip(smooth(-14, 4, h) * (1 - smooth(54, 66, h - 0.10 * np.clip(ax - 28, 0, 40) * 2.2))
                        * (1 - 0.9 * gauss(ax, 0, 25) * gauss(h, 42, 6.5))
                        + 0.0, 0, 1) * smooth(0.035, -0.02, z) * (1 - lip)
        c.col *= 1 - (f.stubble * beard * (0.10 + 0.34 * grain))[..., None] * np.array([1.0, 0.94, 0.88], np.float32)
        scalp = scalp_mask(c.P, 0.004 * c.noise(7.0) * 0.5)
        c.col *= 1 - (scalp * (0.34 + 0.22 * grain))[..., None] * np.array([1.0, 1.04, 1.07], np.float32)
        c.rough += (0.12 * scalp).astype(np.float32)
        # eyebrows, hair by hair
        for s in (-1, 1):
            cov = rasterize_hairs(c, head, brow_strokes(f, s, rng), 1.15 * c.w / 2048)
            soft = _blur(cov, 7, 7)
            c.blend(soft * 0.50, (0.40, 0.29, 0.235), 0.62)
            c.blend(cov * 0.88, (0.155, 0.098, 0.072), 0.55)
            c.height += (0.00010 * cov).astype(np.float32)
    return paint


def above_hairline(P):
    """Metres above a hairline that recedes at the temples and runs around the ears to the nape."""
    y, z = P[..., 1], P[..., 2]
    line = curve([-0.11, -0.090, -0.070, -0.050, -0.030, -0.012, 0.012, 0.040, 0.065, 0.10],
                 [1.696, 1.697, 1.705, 1.695, 1.660, 1.633, 1.652, 1.606, 1.572, 1.556], z)
    return y - line


def scalp_mask(P, wobble=0.0):
    return smooth(-0.004, 0.006, above_hairline(P) + wobble)


# --- eyes, lids, lashes, ears ------------------------------------------------------------------------------------------

IRIS_MM = 6.1


def add_eyes(part: Part, head: Head) -> None:
    c, r = head.eye_c, head.eye_r * 0.001

    def ball(u, v):
        a, lat = TAU * u, v * np.radians(84)
        s, cz = np.sin(lat), np.cos(lat)
        bulge = 0.00085 * np.exp(-(s * r[0] * 1000 / 5.6) ** 4)                          # cornea
        rx = lerp(r[1], r[0], smooth(0.35, 1.0, s))                                      # round around the iris
        x = c[0] + rx[:, None] * s[:, None] * np.cos(a)
        y = c[1] + r[1] * s[:, None] * np.sin(a)
        z = c[2] - (r[2] * cz + bulge)[:, None] * np.ones_like(a)
        return np.stack([x, y, z], -1)

    def uv(U, V, P):
        return np.stack([0.5 + (P[..., 0] - c[0]) / 0.0350, 0.5 + (P[..., 1] - c[1]) / 0.0350], -1)
    part.add(ball, 12, [0, 0.20, 0.34, 0.62, 1.0], "Eye", "Head", wrap=True, pole_lo=True, face=(0, 0, -1), uv=uv, mirror=True)


def add_lids(part: Part, head: Head) -> None:
    """Thickness of the lids: a moist strip from each lid edge back to the eyeball, and lashes."""
    X = np.linspace(EYE_X - 16.4, EYE_X + 16.0, 11)

    def strip(upper):
        def surf(u, v):
            xm = np.interp(u, linspace_t(11), X)
            lo, hi = head.lid_lines(xm)
            y = hi if upper else lo
            uu, vv = head.find(xm, y)
            edge = np.stack([head.surf(np.array([a]), np.array([b]))[0, 0] for a, b in zip(uu, vv)])
            back = edge + np.array([0, -0.0004 if upper else 0.0004, 0.0046])
            back[:, 0] = lerp(edge[:, 0], EYE_X * 0.001, 0.05)
            return edge[None] * (1 - v[:, None, None]) + back[None] * v[:, None, None]
        return surf

    def wet(c):
        skin_base(c)
        c.blend(np.ones_like(c.U), (0.83, 0.60, 0.565), 0.22)
        c.blend(np.exp(-(c.U / 0.10) ** 2), (0.80, 0.44, 0.42), 0.15)                    # inner corner
        c.blend(smooth(0.35, 1.0, c.V) * 0.55, (0.34, 0.20, 0.19), 0.2)
    for upper in (True, False):
        part.add(strip(upper), linspace_t(11), 1, "Skin", "Head", face=(0, -1 if upper else 1, 0), px=(150, 18),
                 key=f"lid{upper}", paint=wet, mirror=True)

    n = 13
    xm = np.linspace(EYE_X - 11.5, EYE_X + 15.2, n)
    lo, hi = head.lid_lines(xm)
    uu, vv = head.find(xm, hi)
    root = np.stack([head.surf(np.array([a]), np.array([b]))[0, 0] for a, b in zip(uu, vv)]) + [0, -0.0003, -0.0002]
    a = (xm - EYE_X) / 15.0
    L = head.f.lashes * (0.72 + 0.28 * np.clip(a + 0.3, 0, 1))
    tip = root + np.stack([L * 0.75 * np.clip(a + 0.10, -0.6, 1), L * 0.46, -L * 0.86], -1) * 0.001

    wide = np.array([0.00080, 0, 0])
    V = np.stack([root - wide, root + wide, tip], 1).reshape(-1, 3)
    T = np.arange(3 * n).reshape(-1, 3)
    uv = np.tile([[0.49, 0.45], [0.51, 0.45], [0.50, 0.55]], (n, 1))
    for s in (1, -1):
        part.add_raw(V * [s, 1, 1], T if s > 0 else T[:, ::-1], uv if s > 0 else uv.reshape(-1, 3, 2)[:, ::-1].reshape(-1, 2), "Hair", "Head",
                     face=(0, 0.6, -0.8))


def add_ears(part: Part) -> None:
    """Helix, antihelix, concha, tragus & lobe as a relief over an ear-shaped disc, closed behind by a turned rim."""
    C, up = np.array([0.0790, 1.6230, 0.0190]), normed(np.array([0.06, 1, 0.20]))
    fwd = normed(np.array([-0.16, 0.16, -1.0]))
    out = normed(np.cross(fwd, up))
    out = out * np.sign(out[0])
    out = normed(out + np.array([0.05, 0, -0.16]))                       # flares away from the skull at the back
    fwd = normed(np.cross(up, out))
    fwd = fwd * -np.sign(fwd[2])

    def outline(a):
        """Half extents in mm; a = 0 forward, pi/2 up."""
        ca, sa = np.cos(a), np.sin(a)
        r_back = lerp(13.5, 19.0, smooth(-0.9, 0.5, sa))
        x = np.where(ca > 0, 12.0 * ca, r_back * ca)
        ytop, ybot = 30.0, 29.5
        y = np.where(sa > 0, ytop * sa, ybot * sa)
        x = x * (1 + 0.22 * smooth(-0.3, -0.85, sa)) + np.where(sa < 0, 2.5 * sa ** 2, 0)
        return x, y

    def relief(a, r):
        ca, sa = np.cos(a), np.sin(a)
        rear = smooth(0.35, -0.25, ca)
        lobe = smooth(-0.55, -0.9, sa)
        helix = 5.2 * np.exp(-((r - 0.93) / 0.085) ** 2) * np.maximum(rear, smooth(0.15, 0.6, sa)) * (1 - 0.75 * lobe)
        scapha = -1.6 * np.exp(-((r - 0.77) / 0.07) ** 2) * (1 - lobe)
        anti = 4.0 * np.exp(-((r - 0.60) / 0.10) ** 2) * rear * (1 - lobe)
        concha = -5.5 * np.exp(-(r / 0.40) ** 2.6)
        crus = 3.4 * np.exp(-((a - 0.55) / 0.34) ** 2) * np.exp(-((r - 0.36) / 0.17) ** 2)
        tragus = 5.2 * np.exp(-((((a + 0.18 + np.pi) % TAU - np.pi)) / 0.42) ** 2) * np.exp(-((r - 0.55) / 0.17) ** 2)
        antitr = 3.4 * np.exp(-((((a + 1.25 + np.pi) % TAU - np.pi)) / 0.38) ** 2) * np.exp(-((r - 0.50) / 0.12) ** 2)
        front_low = -3.2 * smooth(0.55, 1.0, r) * smooth(0.2, 0.9, ca) * smooth(0.8, 0.2, sa)
        return helix + scapha + anti + concha + crus + tragus + antitr + front_low + 1.5 * lobe

    def surf(u, v):
        a = TAU * u
        x, y = outline(a)
        r = curve([0, 0.80, 0.90, 1.0], [0, 1.0, 1.03, 0.66], v)[:, None]
        rr = np.minimum(r, 1.0)
        rear = smooth(0.3, -0.3, np.cos(a))[None]
        h = relief(a[None], rr)
        behind = smooth(0.80, 1.0, v)[:, None]
        h = h * (1 - behind) + behind * (-9.0 * rear - 4.5)
        h = h + 3.5 * rear * rr
        X, Yy = x[None] * r, y[None] * r
        return C + (fwd * X[..., None] + up * Yy[..., None] + out * h[..., None]) * 0.001

    def paint(c):
        skin_base(c)
        r = np.clip(c.V / 0.8, 0, 1.2)
        flush(c, 0.55 + 0.5 * smooth(0.5, 1.0, r), 1.15)
        pit = np.exp(-(r / 0.30) ** 2)
        c.blend(0.75 * pit, (0.50, 0.27, 0.235), 0.6)
        c.ao *= 1 - 0.5 * np.exp(-(r / 0.42) ** 2)
        c.ao *= 1 - 0.35 * np.exp(-((r - 0.77) / 0.05) ** 2)
        c.rough[:] = 0.46
    part.add(surf, 12, [0, 0.26, 0.48, 0.63, 0.745, 0.83, 1.0], "Skin", "Head", wrap=True, pole_lo=True, face=tuple(out),
             px=(260, 250), key="ear", paint=paint, mirror=True)


def add_head(part: Part, head: Head) -> None:
    def eye_hole(u, v, P):
        ax = np.abs(P[..., 0]) * 1000
        return (v > HEAD_VS[ROW["lid_lo"]]) & (v < HEAD_VS[ROW["lid_up"]]) & (ax > 15.2) & (ax < 47.4) & (P[..., 2] < -0.03)
    part.add(head.surf, HEAD_US, HEAD_VS, "Skin", "head", wrap=True, pole_hi=True, px=(2048, 1330), key="head",
             paint=paint_head(head), drop=eye_hole)
    add_eyes(part, head)
    add_lids(part, head)
    add_ears(part)


def eye_texture(seed: int) -> np.ndarray:
    """512 px eye, 35 mm across: radial fibres, collarette, limbal ring, pupil & a veined sclera shaded by the lids."""
    n = 512
    rng = np.random.default_rng(seed)
    y, x = (np.mgrid[0:n, 0:n].astype(np.float32) + 0.5) / n * 35.0 - 17.5
    r, a = np.hypot(x, y), np.arctan2(y, x)
    img = np.full((n, n, 3), (0.925, 0.905, 0.885), np.float32)
    img *= (1 - 0.16 * smooth(6, 16, r))[..., None]
    img[..., 1] -= 0.06 * smooth(8, 16, np.abs(x))
    img[..., 2] -= 0.07 * smooth(8, 16, np.abs(x))
    for _ in range(46):                                                # vessels wander in from the corners
        side = rng.choice([-1, 1])
        px, py = side * rng.uniform(14, 17), rng.uniform(-8, 8)
        head, width = math.pi * (side > 0) + rng.normal(0, 0.35), rng.uniform(0.07, 0.13)
        for _ in range(int(rng.uniform(40, 100))):
            head += rng.normal(0, 0.16)
            px, py = px + 0.11 * math.cos(head), py + 0.11 * math.sin(head)
            i, j = int((py + 17.5) / 35 * n), int((px + 17.5) / 35 * n)
            if math.hypot(px, py) < IRIS_MM + 0.8 or not (2 <= i < n - 2 and 2 <= j < n - 2):
                break
            s = np.s_[i - 2:i + 3, j - 2:j + 3]
            m = 0.24 * np.exp(-((x[s] - px) ** 2 + (y[s] - py) ** 2) / width ** 2)
            img[s] *= 1 - m[..., None] * np.array([0.10, 0.62, 0.60], np.float32)
    R = IRIS_MM
    q = np.clip(r / R, 0, 1)
    fib = np.zeros_like(r)
    for k, amp in ((23, 0.20), (41, 0.30), (67, 0.28), (113, 0.25), (181, 0.15)):
        fib += amp * np.sin(k * a + rng.uniform(0, TAU) + 1.6 * np.sin(3 * a + k) + 2.2 * q * np.sin(k * 0.37 + 5 * a))
    fib = 0.5 + 0.5 * np.clip(fib * 1.5, -1, 1)
    outer, inner = np.array([0.255, 0.265, 0.215]), np.array([0.46, 0.315, 0.155])        # hazel green, amber collarette
    iris = outer + (inner - outer) * (1 - smooth(0.42, 0.68, q + 0.10 * (fib - 0.5)))[..., None]
    iris = iris * (0.55 + 0.95 * fib)[..., None] * (1.0 + 0.35 * smooth(-3, -6, y) * (q > 0.4))[..., None]
    iris *= (1 - 0.72 * smooth(0.80, 0.98, q))[..., None]
    iris *= smooth(0.34, 0.39, q)[..., None]
    iris = np.maximum(iris, 0.012)
    img += (iris - img) * (1 - smooth(R - 0.35, R + 0.35, r))[..., None]
    return np.clip(img * (1 - 0.34 * smooth(1.5, 7.5, y) - 0.10 * smooth(-3, -8, y))[..., None], 0, 1).astype(np.float32)


# =====================================================================================================================
# 5. HANDS
# =====================================================================================================================
# Hand_R hangs at (0.200, 0.850, 0) with the palm facing the thigh (-X) and the thumb in front (-Z). The fingers close around
# GRIP: a cup, an umbrella shaft or the edge of a phone held there is really held.

GRIP = np.array([0.1560, 0.7660, 0.0])
_FINGERS = (                                # z & y of the knuckle, phalanges (mm), radius (mm), bend of the three joints (deg)
    ("index", -0.0290, 0.7690, (39, 24, 19), 8.3, (16, 34, 24)),
    ("middle", -0.0095, 0.7645, (43, 27, 20), 8.6, (20, 38, 26)),
    ("ring", 0.0100, 0.7675, (40, 25, 20), 8.1, (24, 40, 28)),
    ("pinky", 0.0280, 0.7755, (32, 19, 17), 7.0, (28, 42, 28)),
)


def add_hands(part: Part, size: float = 1.0, nails: Tuple[float, float, float] = (0.955, 0.80, 0.765), n_side: int = 6) -> None:
    wrist = JOINTS["Hand_R"]

    def sized(surf):
        def scaled(u, v):
            P = surf(u, v)
            k = lerp(size, 1.0, smooth(0.835, 0.872, P[..., 1]))[..., None]
            return wrist + (P - wrist) * lerp(1.0, k, np.array([1.0, 1.0 - 0.6, 1.0]))
        return scaled

    def knuckles(a, v):
        """Tendons & knuckles on the back, the pad of the thumb and the hollow of the palm inside."""
        palm, back = smooth(0.25, 0.9, np.cos(a)), smooth(0.25, 0.9, -np.cos(a))
        return 0.0016 * back * np.exp(-((v - 0.86) / 0.09) ** 2) - 0.0030 * palm * np.exp(-((v - 0.60) / 0.20) ** 2)

    palm = grid_tube([(0.2000, 0.908, 0.000), (0.2000, 0.856, -0.001), (0.1985, 0.822, -0.002), (0.1975, 0.788, -0.001),
                      (0.1955, 0.768, 0.000), (0.1925, 0.757, 0.000)],
                     [0.0235, 0.0200, 0.0185, 0.0155, 0.0115, 0.0050], [0.0275, 0.0275, 0.0385, 0.0410, 0.0385, 0.0300],
                     p=2.25, vk=[0, 0.22, 0.5, 0.8, 0.94, 1.0], deform=knuckles, a0=math.pi)

    def paint_palm(c):
        skin_base(c)
        x, y, z = c.P[..., 0], c.P[..., 1], c.P[..., 2] * 1000
        a = TAU * c.U
        back, inner = smooth(0.0, 0.7, np.cos(a)), smooth(0.0, 0.7, -np.cos(a))
        c.col *= 1 + (0.05 * inner)[..., None]
        flush(c, inner * 0.5 + back * np.exp(-((y - 0.765) / 0.009) ** 2), 0.55)
        for zk, h in ((-29, 1.0), (-9.5, 1.0), (10, 0.9), (28, 0.7)):                     # extensor tendons
            fan = z * 1.0 - zk * smooth(0.90, 0.77, y) * 1.0 - zk * 0.25
            c.height += (0.00035 * h * back * np.exp(-(fan / 2.2) ** 2) * smooth(0.765, 0.80, y)).astype(np.float32)
        vein = np.abs(c.noise(30, 24))
        c.height += (0.00022 * back * np.exp(-(vein / 0.10) ** 2)).astype(np.float32)
        for k, off in enumerate((0.0, 0.016)):                                          # lines of the palm
            c.height -= (0.0004 * inner * np.exp(-((y - 0.800 - off + 0.00025 * z + 0.0012 * np.sin(z / 9)) / 0.0011) ** 2)).astype(np.float32)
        c.height -= (0.00025 * back * np.exp(-((y - 0.767 - 0.0016 * c.noise(5, 3)) / 0.0008) ** 2)).astype(np.float32)
    part.add(sized(palm), 10, [0, 0.22, 0.46, 0.70, 0.88, 1.0], "Skin", "hand_r", wrap=True, cap_hi=True, px=(300, 290),
             paint=paint_palm, mirror=True)

    def digit(base, direction, lens, rad, bends, inward, root=1.16):
        """Centre line & radii of a finger that bends towards `inward`."""
        d, n = normed(np.array(direction, float)), normed(np.array(inward, float))
        pts, at, ang = [np.array(base) - d * 0.020, np.array(base)], np.array(base), 0.0
        for L, b in zip(lens, bends):
            ang += math.radians(b)
            step = (d * math.cos(ang) + n * math.sin(ang)) * L * 0.001
            pts += [at + step * 0.5, at + step]
            at = at + step
        pts.append(at + normed(pts[-1] - pts[-2]) * rad * 0.00055)
        k = np.array([root, 1.08, 0.96, 1.00, 0.90, 0.94, 0.86, 0.76, 0.34]) * rad * 0.001
        vk = np.array([0, 0.10, 0.25, 0.40, 0.53, 0.66, 0.79, 0.94, 1.0])
        return grid_tube(pts, k * 0.97, k, p=2.1, vk=vk, ref=np.cross(n, d), a0=math.pi)

    def paint_finger(c):
        skin_base(c)
        back, pad = smooth(0.1, 0.8, np.cos(TAU * c.U)), smooth(0.1, 0.8, -np.cos(TAU * c.U))
        flush(c, 0.9 * np.exp(-((c.V - 0.90) / 0.10) ** 2) + 0.6 * back * (gauss(c.V, 0.40, 0.05) + gauss(c.V, 0.66, 0.04)), 0.75)
        for v0, n in ((0.40, 4), (0.66, 3)):
            for k in range(n):
                c.height -= (0.00028 * back * np.exp(-((c.V - v0 - (k - (n - 1) / 2) * 0.021) / 0.0055) ** 2)).astype(np.float32)
                c.height -= (0.00035 * pad * (k < 2) * np.exp(-((c.V - v0 - (k - 0.5) * 0.016) / 0.006) ** 2)).astype(np.float32)
        across = np.minimum(np.abs(c.U), np.abs(1 - c.U)) / 0.165
        nail = (np.clip(across, 0, 2) ** 4 + np.abs((c.V - 0.905) / 0.072) ** 4) ** 0.25
        on = 1 - smooth(0.93, 1.03, nail)
        c.blend(on, nails, 0.26)
        c.blend(on * smooth(0.945, 0.962, c.V), (0.96, 0.92, 0.87), 0.30)
        c.blend(on * np.exp(-((c.V - 0.838) / 0.012) ** 2) * 0.55, (0.97, 0.88, 0.85))
        c.height += (0.00030 * on - 0.0004 * np.exp(-((nail - 1.03) / 0.06) ** 2)).astype(np.float32)
    rows = [0.04, 0.25, 0.40, 0.53, 0.66, 0.80, 0.94, 1.0]
    for name, z, y, lens, rad, bends in _FINGERS:
        surf = digit((0.1972, y + 0.002, z), (-0.06, -1, 0.045 * z / 0.03), lens, rad, bends, (-1, 0, 0))
        part.add(sized(surf), n_side, rows, "Skin", "hand_r", wrap=True, cap_hi=True, px=(150, 250), key="finger",
                 paint=paint_finger, mirror=True)
    # The thumb lies across the grip from the other side
    surf = digit((0.1870, 0.823, -0.026), (-0.34, -0.72, -0.62), (30, 29, 22), 9.6, (4, 16, 18), (-0.80, -0.30, 0.42), 1.55)
    part.add(sized(surf), n_side, rows, "Skin", "hand_r", wrap=True, cap_hi=True, px=(150, 250), key="finger",
             paint=paint_finger, mirror=True)


# =====================================================================================================================
# 6. CLOTH
# =====================================================================================================================
# Tinted slots are painted near-white. Everything is in metres on the real garment, so threads keep their size everywhere.

def _neutral(c: Texels, value=0.88, tone=(1.0, 0.996, 0.990)):
    c.col[:] = value * np.array(tone, np.float32)


def _thread(c: Texels, mm_u: float, mm_v: float):
    """Phases of warp & weft; whole numbers of threads around closed tubes."""
    nu = max(1, round(c.lu * 1000 / mm_u))
    return TAU * nu * c.U, TAU * c.V * c.lv * 1000 / mm_v


def folds(c: Texels, mm_u, mm_v, depth, mask=1.0) -> None:
    """Drapery: rounded folds with sharp valleys, warped so that none is straight."""
    n = c.noise(mm_u, mm_v) + 0.45 * c.noise(mm_u * 0.5, mm_v * 0.5)
    ridge = 1 - np.sqrt(n * n + 0.05)
    c.height += (depth * np.clip(ridge, -1.4, 1) * mask).astype(np.float32)
    c.col *= (1 + 0.035 * np.clip(ridge, -1.2, 1) * mask)[..., None]


def crush(c: Texels, v0, spread, depth, n=5) -> None:
    """Creases that run around a bent joint."""
    w = 0.012 * c.noise(38, 60)
    t = (c.V - v0 + w) / spread
    wave = np.sin(t * n * np.pi + 1.3 * np.sin(TAU * c.U * 1 + 0.7))
    c.height += (depth * wave * np.exp(-t * t * 1.6) * (0.55 + 0.45 * np.sin(TAU * c.U + 1.1))).astype(np.float32)


def seam(c: Texels, d, width=0.0011, depth=0.0009, stitch=True, along=None, offset=0.0045) -> None:
    """A seam where the signed distance d (metres) is zero, with a row of stitches on either side."""
    c.height -= (depth * np.exp(-(d / width) ** 2)).astype(np.float32)
    c.height += (depth * 0.5 * np.exp(-((np.abs(d) - 2.6 * width) / (1.7 * width)) ** 2)).astype(np.float32)
    c.ao *= 1 - 0.35 * np.exp(-(d / width) ** 2)
    if stitch:
        s = c.V * c.lv if along is None else along
        dash = smooth(-0.15, 0.25, np.sin(TAU * s / 0.0034))
        line = np.exp(-((np.abs(d) - offset) / 0.00045) ** 2) * dash
        c.height += (0.00030 * line).astype(np.float32)
        c.col *= (1 + 0.07 * line)[..., None]


def cloth_shell(c: Texels) -> None:
    """Waterproof ripstop shell."""
    _neutral(c, 0.875)
    a, b = _thread(c, 0.9, 0.9)
    c.height += (0.000018 * np.sin(a) * np.sin(b)).astype(np.float32)
    a, b = _thread(c, 5.2, 5.2)
    rip = np.maximum(smooth(0.93, 0.99, np.cos(a)), smooth(0.93, 0.99, np.cos(b)))
    c.height += (0.000050 * rip).astype(np.float32)
    c.col *= (1 + 0.030 * rip + 0.012 * c.noise(40))[..., None]
    c.rough[:] = 0.63 + 0.03 * c.noise(18) - 0.03 * rip
    c.height += (0.00007 * c.noise(7, 9)).astype(np.float32)


def cloth_wool(c: Texels) -> None:
    """Melton peacoat wool: felted diagonal weave with loose fibres."""
    _neutral(c, 0.845)
    a, b = _thread(c, 2.1, 2.1)
    c.height += (0.000075 * np.sin(a + b) + 0.00009 * c.noise(0.9) + 0.00006 * c.noise(2.6)).astype(np.float32)
    fibre = np.maximum(np.clip(c.noise(0.45, 3.2) - 1.2, 0, 1), np.clip(c.noise(3.2, 0.45) - 1.2, 0, 1))
    c.col *= (1 + 0.040 * c.noise(1.4) + 0.030 * c.noise(5) + 0.14 * fibre)[..., None]
    c.rough[:] = 0.93


def cloth_puffer(c: Texels) -> None:
    """Downproof nylon with a soft sheen."""
    _neutral(c, 0.885)
    a, b = _thread(c, 0.8, 0.8)
    c.height += (0.000012 * np.sin(a) * np.sin(b) + 0.00030 * c.noise(11, 14)).astype(np.float32)
    c.col *= (1 + 0.012 * c.noise(30))[..., None]
    c.rough[:] = 0.40 + 0.04 * c.noise(15)


def cloth_fleece(c: Texels) -> None:
    _neutral(c, 0.860)
    pile = c.noise(1.9) + 0.6 * c.noise(0.9)
    c.height += (0.00019 * pile).astype(np.float32)
    c.col *= (1 + 0.045 * pile)[..., None]
    c.rough[:] = 0.95


def cloth_denim(c: Texels) -> None:
    _neutral(c, 0.850, (0.985, 0.995, 1.0))
    a, b = _thread(c, 1.5, 1.5)
    tw = np.sin(a + b)
    slub = c.noise(0.8, 16)
    c.height += (0.000060 * tw + 0.00002 * slub).astype(np.float32)
    c.col *= (1 + 0.050 * tw + 0.035 * slub + 0.020 * c.noise(0.7))[..., None]
    c.rough[:] = 0.84


def cloth_chino(c: Texels) -> None:
    _neutral(c, 0.880, (1.0, 0.995, 0.985))
    a, b = _thread(c, 1.1, 1.1)
    c.height += (0.000035 * np.sin(a + b * 0.9) + 0.00001 * c.noise(0.7)).astype(np.float32)
    c.col *= (1 + 0.022 * np.sin(a + b * 0.9) + 0.015 * c.noise(24))[..., None]
    c.rough[:] = 0.80


def cloth_tights(c: Texels) -> None:
    _neutral(c, 0.870)
    a, b = _thread(c, 1.2, 1.2)
    c.height += (0.000022 * np.abs(np.sin(a)) * (0.6 + 0.4 * np.sin(b))).astype(np.float32)
    c.rough[:] = 0.64 + 0.02 * c.noise(20)


def cloth_jersey(c: Texels, rgb=None) -> None:
    _neutral(c, 0.88)
    if rgb is not None:
        c.col[:] = rgb
    a, b = _thread(c, 1.4, 1.1)
    c.height += (0.000040 * np.abs(np.sin(a / 2)) * (0.7 + 0.3 * np.cos(b))).astype(np.float32)
    c.col *= (1 + 0.012 * c.noise(0.8, 5) + 0.008 * c.noise(0.7))[..., None]
    c.rough[:] = 0.90


def knit(c: Texels, mm=5.0, depth=0.0011, cable=False) -> None:
    """Chunky V stitches in columns, optionally with cables."""
    a, b = _thread(c, mm, mm * 0.78)
    q = np.abs((a / TAU) % 1.0 - 0.5) * 2
    v = np.sin(b + q * 2.4)
    rib = np.sqrt(np.clip(np.sin(np.pi * ((a / TAU) % 1.0)), 0, 1))
    c.height += (depth * (0.62 * rib + 0.26 * v * rib)).astype(np.float32)
    c.ao *= 0.62 + 0.38 * rib
    c.height += (0.00005 * c.noise(0.6, 1.2)).astype(np.float32)
    if cable:
        t, _ = _thread(c, mm * 7, 1)
        tw = np.sin(t) * np.cos(TAU * c.V * c.lv / 0.045)
        c.height += (depth * 0.8 * tw * (np.abs(np.sin(t)) > 0.3)).astype(np.float32)
    c.col *= (1 + 0.05 * c.noise(1.1) + 0.03 * v)[..., None]
    c.rough[:] = 0.94


def leather(c: Texels, rough=0.50) -> None:
    _neutral(c, 0.865, (1.0, 0.985, 0.965))
    cell = c.noise(1.3)
    c.height += (0.000045 * np.abs(cell) + 0.00014 * c.noise(14, 9)).astype(np.float32)
    c.col *= (1 + 0.030 * c.noise(12) + 0.015 * cell)[..., None]
    c.rough[:] = rough + 0.05 * c.noise(9)


def plain(rgb, rough=0.6, metal=0.0, grain=0.0):
    def paint(c):
        c.col[:] = rgb
        c.rough[:] = rough
        c.metal[:] = metal
        if grain:
            c.height += (grain * c.noise(1.2)).astype(np.float32)
            c.col *= (1 + 0.03 * c.noise(2.0))[..., None]
    return paint


def webbing(rgb=(0.15, 0.155, 0.165)):
    def paint(c):
        c.col[:] = rgb
        a, b = _thread(c, 2.4, 2.0)
        c.height += (0.00016 * np.sin(a) * np.sin(b)).astype(np.float32)
        c.col *= (1 + 0.12 * np.sin(a) * np.sin(b))[..., None]
        edge = np.minimum(c.U, 1 - c.U)
        c.height -= (0.0003 * np.exp(-((edge - 0.1) / 0.02) ** 2)).astype(np.float32)
        c.rough[:] = 0.82
    return paint


def zipper(c: Texels) -> None:
    """Woven tape with a metal coil along v."""
    webbing((0.13, 0.135, 0.145))(c)
    x = np.abs(c.U - 0.5) * c.lu * 1000
    s = np.sin(TAU * c.V * c.lv * 1000 / 2.3 + np.pi * (c.U > 0.5))
    on = 1 - smooth(2.0, 2.5, x)
    c.height += (on * (0.0007 + 0.0005 * smooth(-0.3, 0.3, s))).astype(np.float32)
    c.blend(on * smooth(-0.4, 0.1, s), (0.66, 0.65, 0.62), 0.30, 0.9)


def flannel(c: Texels) -> None:
    """Brushed buffalo-check flannel: red, black & a cream overcheck. Twill shows where the colours cross."""
    a, b = _thread(c, 46, 46)
    warp, weft = smooth(-0.06, 0.06, np.sin(a)), smooth(-0.06, 0.06, np.sin(b))
    red, black, cream = np.array([0.62, 0.115, 0.095]), np.array([0.095, 0.085, 0.09]), np.array([0.80, 0.74, 0.62])
    ta, tb = _thread(c, 1.6, 1.6)
    tw = smooth(-0.3, 0.3, np.sin(ta + tb))[..., None]
    A = lerp(red, black, warp[..., None])
    Bc = lerp(red, black, weft[..., None])
    line = lambda p: smooth(0.985, 0.997, np.cos(p - 1.5))[..., None]
    A, Bc = lerp(A, cream, line(a)), lerp(Bc, cream, line(b))
    c.col[:] = lerp(A, Bc, tw) * (1 + 0.06 * c.noise(1.0))[..., None]
    c.height += (0.00005 * np.sin(ta + tb) + 0.00006 * c.noise(0.8)).astype(np.float32)
    c.rough[:] = 0.93


CLOTH = {"shell": cloth_shell, "wool": cloth_wool, "puffer": cloth_puffer, "fleece": cloth_fleece, "denim": cloth_denim,
         "chino": cloth_chino, "tights": cloth_tights}


# =====================================================================================================================
# 7. GARMENTS
# =====================================================================================================================

class Shell:
    """The outer surface of a torso garment as at(phi, v, off): phi in degrees from the front, v from hem to neckline."""

    def __init__(self, rings, puff=None):
        """rings: (y, half width, front, back, exponent, drop of the front) bottom to top."""
        R = np.array(rings, float)
        self.R, self.puff = R, puff
        y = R[:, 0]
        step = np.hypot(np.diff(y), np.diff(R[:, 1])) + 1e-6
        self.vk = np.concatenate([[0], np.cumsum(step)]) / step.sum()
        self.length = float(step.sum())

    def v_of(self, y: float) -> float:
        return float(np.interp(y, self.R[:, 0], self.vk))

    def at(self, phi, v, off=0.0):
        phi, v = np.broadcast_arrays(np.asarray(phi, float), np.asarray(v, float))
        shape = phi.shape
        phi, v = phi.ravel(), v.ravel()
        y, w, f, b, p, dr = (curve(self.vk, self.R[:, k], v) for k in range(6))
        a = np.radians(phi)
        s, c = superellipse(a, p)
        mid = 0.5 * (b - f) * 0.35
        fr = np.clip(c, 0, 1) ** 1.5
        P = np.stack([w * s, y - dr * fr, np.where(c > 0, mid - (f + mid) * c, mid - (b - mid) * c)], -1)
        n = normed(np.stack([s / np.maximum(w, 1e-3), np.zeros_like(s), -c / np.maximum(0.5 * (f + b), 1e-3)], -1))
        # the yoke faces up, not sideways
        slope = np.clip(-(np.interp(v + 0.02, self.vk, self.R[:, 1]) - np.interp(v - 0.02, self.vk, self.R[:, 1]))
                        / np.maximum(np.interp(v + 0.02, self.vk, y_k := self.R[:, 0]) - np.interp(v - 0.02, self.vk, y_k), 5e-3), -0.3, 3.0)
        n = normed(n + np.stack([0 * s, slope * np.ones_like(s), 0 * s], -1) * 0.8)
        d = np.broadcast_to(np.asarray(off, float), shape).ravel()
        if self.puff is not None:
            d = d + self.puff(phi, v)
        return (P + n * d[:, None]).reshape(shape + (3,))


def open_front(shell: Shell, gap_deg, lip=0.0075) -> Surface:
    """A jacket sheet from the right front edge around the back to the left one. gap_deg(v): half angle left open."""
    def surf(u, v):
        g = gap_deg(v)[:, None]
        e = 0.030
        t = np.clip((u[None] - e) / (1 - 2 * e), 0, 1)
        phi = lerp(g, 360 - g, t)
        fold = np.clip(np.maximum(e - u, u - (1 - e)) / e, 0, 1)[None]                    # the edge turns inwards
        P = shell.at(phi, v[:, None] * np.ones_like(u), -lip * np.sin(fold * np.pi / 2))
        turn = np.where(u < 0.5, 1, -1)[None] * (1 - np.cos(fold * np.pi / 2)) * 0.004
        P[..., 0] += turn
        return P
    return surf


def on_shell(shell: Shell, phi0, phi1, y0, y1, thick, rim=0.18, skew=0.0) -> Surface:
    """A pad sewn onto a garment: pocket, flap, patch or placket."""
    v0, v1 = shell.v_of(y0), shell.v_of(y1)

    def surf(u, v):
        phi = lerp(phi0, phi1, u)[None] + skew * (v[:, None] - 0.5)
        vv = lerp(v0, v1, v)[:, None] * np.ones_like(u)
        e = np.minimum(np.minimum(u, 1 - u)[None], np.minimum(v, 1 - v)[:, None])
        return shell.at(phi, vv, lerp(-0.002, thick, smooth(0, rim, e) ** 0.5))
    return surf


def strap_path(shell: Shell, keys, width, thick=0.004, lift=0.003) -> Surface:
    """A strap lying on a garment through (phi, y) keys."""
    K = np.array(keys, float)
    vk = linspace_t(len(K))

    def surf(u, v):
        phi, y = spline(vk, K, v).T
        vv = np.array([shell.v_of(a) for a in y])
        C = shell.at(phi, vv, lift)
        out = normed(shell.at(phi, vv, lift + 0.01) - C)
        t = normed(np.gradient(C, axis=0)) if len(v) > 2 else normed(np.broadcast_to(C[-1] - C[0], C.shape))
        side = np.cross(t, out)
        a = TAU * u
        s, c = superellipse(a, 5.0)
        return C[:, None] + side[:, None] * (s * width / 2)[None, :, None] + out[:, None] * (c * thick / 2)[None, :, None]
    return surf


def sleeve(part: Part, cloth, rad=1.0, flare=1.0, puff=None, rows=None, cuff="fold", nu=12, paint_more=None, end=0.874,
           shoulder=(0.145, 1.361), mat="Jacket", inset=0.006) -> Surface:
    """Set-in sleeve from inside the armhole over the deltoid down to the wrist."""
    sx, sy = shoulder
    C = [(sx, sy, 0.006), (0.171, 1.358, 0.005), (0.1925, 1.341, 0.003), (0.2025, 1.303, 0.001), (0.2030, 1.230, 0.002), (0.2010, 1.150, 0.005),
         (0.2000, 1.100, 0.007), (0.2000, 1.030, 0.003), (0.2000, 0.940, -0.002), (0.2000, end, -0.003)]
    C = np.array(C) - np.array([0, 0.3, 0.9, 1.0, 0.8, 0.35, 0, 0, 0, 0])[:, None] * [inset, 0, 0]
    A = np.array([0.042, 0.049, 0.054, 0.0555, 0.0535, 0.0505, 0.0500, 0.0480, 0.0430, 0.0385 * flare]) * rad
    Bz = np.array([0.055, 0.064, 0.066, 0.063, 0.0585, 0.0550, 0.0540, 0.0520, 0.0460, 0.0410 * flare]) * rad
    vk = np.array([0, 0.045, 0.11, 0.19, 0.335, 0.48, 0.57, 0.695, 0.86, 1.0])

    def drape(a, v):
        sag = 0.0022 * np.sin(v * 31 + 1.2 * np.sin(a)) * np.exp(-((v - 0.56) / 0.16) ** 2)
        sag = sag + 0.0020 * np.sin(v * 46 + a) * smooth(0.80, 0.97, v)
        return sag + (puff(a, v) if puff else 0.0)
    surf = grid_tube(C, A, Bz, p=2.05, vk=vk, deform=drape, a0=math.pi)

    def paint(c):
        cloth(c)
        if puff is None:
            folds(c, 62, 30, 0.0016, smooth(0.10, 0.30, c.V))
            crush(c, 0.57, 0.17, 0.0014, 5)
            crush(c, 0.10, 0.12, 0.0012, 3)
            crush(c, 0.94, 0.09, 0.0013, 4)
        seam(c, (np.abs(c.U - 0.5) - 0.0) * c.lu)
        if cuff == "fold":
            seam(c, (c.V - 0.925) * c.lv, along=c.U * c.lu)
        if paint_more:
            paint_more(c)
    rows = rows if rows is not None else [0, 0.045, 0.10, 0.17, 0.27, 0.38, 0.47, 0.54, 0.61, 0.70, 0.80, 0.89, 1.0]
    part.add(surf, nu, rows, mat, "arm_r", wrap=True, px=(330, 560), key="sleeve", paint=paint, mirror=True)
    # cuff: a rolled band that closes the sleeve against the wrist
    w = JOINTS["Hand_R"]
    band = {"fold": (0.0435 * rad * flare, 0.030), "knit": (0.0345 * rad, 0.046), "tab": (0.0425 * rad * flare, 0.034)}[cuff]

    def roll(u, v):
        prof = np.array([(0.95, 1.0), (1.02, 0.86), (1.03, 0.14), (0.97, -0.02), (0.66, 0.12)])
        q = np.stack([np.interp(v, linspace_t(5), prof[:, k]) for k in (0, 1)], -1)
        s, c = superellipse(TAU * u, 2.05)
        y = end - 0.010 + band[1] * q[:, 1]
        if cuff == "knit":
            y = y - 0.018
        r = band[0] * q[:, 0]
        return np.stack([w[0] + r[:, None] * s, np.broadcast_to(y[:, None], (len(v), len(u))), -0.003 - r[:, None] * 1.07 * c], -1)

    def paint_cuff(c):
        if cuff == "knit":
            if mat == "Trim":
                cloth(c)
            tone = c.col.copy()
            knit(c, 3.4, 0.0008)
            c.col[:] = tone * np.clip(c.ao, 0.6, 1)[..., None]
        else:
            cloth(c)
            seam(c, (c.V - 0.35) * c.lv, along=c.U * c.lu)
    part.add(roll, 10, linspace_t(5), mat, "arm_r", wrap=True, px=(250, 90), key="cuff", paint=paint_cuff, mirror=True)
    return surf


def trousers(part: Part, cloth, thigh=1.0, calf=1.0, hem=1.0, hip=1.0, break_=1.0, pockets=False, crease=False, hem_y=0.052, paint_more=None, top=0.94) -> None:
    """One half of a pair of trousers: hem, calf, knee, thigh, then half a pelvis that meets its twin on the midline."""
    K = np.array([  # y, centre x, centre z, half width, front, back, exponent, pull of the inner side to the midline
        (hem_y, 0.0950, 0.002, 0.0560 * hem, 0.064 * hem, 0.062 * hem, 2.1, 0),
        (hem_y + 0.030, 0.0950, 0.003, 0.0570 * hem, 0.065 * hem, 0.064 * hem, 2.1, 0),
        (0.150, 0.0950, 0.006, 0.0565 * (hem + calf) / 2, 0.060 * (hem + calf) / 2, 0.066 * (hem + calf) / 2, 2.05, 0),
        (0.240, 0.0950, 0.010, 0.0600 * calf, 0.060 * calf, 0.072 * calf, 2.0, 0),
        (0.340, 0.0950, 0.010, 0.0645 * calf, 0.063 * calf, 0.077 * calf, 2.0, 0),
        (0.420, 0.0950, 0.004, 0.0630 * calf, 0.067 * calf, 0.069 * calf, 2.0, 0),
        (0.480, 0.0950, -0.002, 0.0655 * (thigh + calf) / 2, 0.071 * (thigh + calf) / 2, 0.067 * (thigh + calf) / 2, 2.05, 0),
        (0.560, 0.0945, 0.000, 0.0705 * thigh, 0.078 * thigh, 0.075 * thigh, 2.05, 0),
        (0.660, 0.0930, 0.002, 0.0790 * thigh, 0.089 * thigh, 0.087 * thigh, 2.05, 0),
        (0.750, 0.0915, 0.003, 0.0860 * thigh, 0.097 * thigh, 0.098 * thigh, 2.1, 0.1),
        (0.805, 0.0900, 0.004, 0.0890 * thigh, 0.100 * thigh, 0.108 * thigh, 2.15, 0.65),
        (0.860, 0.0870, 0.004, 0.0900 * hip, 0.104 * hip, 0.118 * hip, 2.2, 1),
        (0.930, 0.0850, 0.003, 0.0860 * hip, 0.104 * hip, 0.112 * hip, 2.2, 1),
        (1.000, 0.0800, 0.001, 0.0780 * hip, 0.100 * hip, 0.098 * hip, 2.2, 1)])
    K[-2, [1, 3, 4, 5]] *= top                                         # slimmer where a jacket covers them
    K[-1, [1, 3, 4, 5]] *= top ** 2
    vk = (K[:, 0] - K[0, 0]) / (K[-1, 0] - K[0, 0])

    def surf(u, v):
        y, cx, cz, w, f, b, p, mid = (curve(vk, K[:, k], v)[:, None] for k in range(8))
        a = TAU * u[None] + math.pi                                    # u = 0 on the inner side
        s, c = np.sin(a), np.cos(a)                                    # c: +1 outside, s: +1 front
        e = 2.0 / p
        so, co = np.sign(s) * np.abs(s) ** e, np.sign(c) * (c * c + 0.004) ** (e / 2)
        # trousers stack above the shoe & bag at the knee
        stack = np.exp(-((y - hem_y - 0.045) / 0.050) ** 2) * break_
        d = 0.0030 * stack * np.sin((y - hem_y) * 190 + 0.9 * np.sin(a) + 0.6)
        d = d + 0.0022 * np.exp(-((y - 0.455) / 0.055) ** 2) * np.sin(y * 150 + 1.5 * so) * np.where(so < 0, 1.0, 0.45)
        d = d + 0.0022 * np.exp(-((y - 0.800) / 0.045) ** 2) * np.sin(y * 120 + 2.0 * co) * np.clip(so, 0, 1)
        x = cx + (w + d) * co
        inner = np.clip(-co, 0, 1)
        x = lerp(x, np.where(co < 0, lerp(cx, 0.0, smooth(0, 0.75, inner)), x), mid)
        z = cz - np.where(so > 0, (f + d) * so, (b + d) * so)
        # seat: two rounded halves with a shallow groove between them
        seat = np.exp(-((y - 0.858) / 0.050) ** 2) * np.clip(-so, 0, 1)
        z = z + 0.011 * hip * seat * np.exp(-((x - 0.072) / 0.045) ** 2)
        return np.stack([x, np.broadcast_to(y, x.shape), z], -1)

    def paint(c):
        cloth(c)
        y = c.P[..., 1]
        folds(c, 75, 42, 0.0017, 0.35 + 0.65 * smooth(0.42, 0.52, y) * (1 - smooth(0.60, 0.72, y)) + 0.5 * smooth(0.70, 0.82, y))
        c.height += (0.0016 * np.exp(-((y - 0.465) / 0.050) ** 2) * np.sin(y * 260 + 3.0 * np.sin(TAU * c.U) + 0.8 * c.noise(40))).astype(np.float32)
        c.height += (0.0018 * np.exp(-((y - hem_y - 0.05) / 0.045) ** 2) * np.sin(y * 300 + 2.0 * np.sin(TAU * c.U * 2) + 0.7 * c.noise(40))).astype(np.float32)
        worn = np.clip(gauss(c.U, 0.75, 0.10), 0, 1) * (gauss(y, 0.48, 0.055) + 0.75 * gauss(y, 0.66, 0.10))
        c.col *= (1 + 0.060 * worn)[..., None]
        for u0 in (0.0, 1.0):
            seam(c, (c.U - u0) * c.su, offset=0.0035)
        seam(c, (c.U - 0.5) * c.su, offset=0.0035)
        seam(c, y - hem_y - 0.026, along=c.U * c.lu, offset=0.0020)
        if crease:
            c.height += (0.0007 * np.exp(-((c.U - 0.75) * c.su / 0.0018) ** 2) * (1 - smooth(0.78, 0.86, y))).astype(np.float32)
        if paint_more:
            paint_more(c)
    rows = (np.array([hem_y, hem_y + 0.022, hem_y + 0.048, 0.128, 0.180, 0.260, 0.345, 0.405, 0.445, 0.485, 0.530, 0.600, 0.690, 0.765, 0.805, 0.845,
                      0.890, 0.940, 1.0]) - hem_y) / (1.0 - hem_y)
    part.add(surf, 14, rows, "Pants", "leg_r", wrap=True, px=(440, 1000), key="leg", paint=paint, mirror=True)

    def inside_hem(u, v):
        P = surf(u, np.array([0.0]))[0]
        c = P.mean(axis=0)
        return np.stack([P, c + (P - c) * [0.80, 1, 0.80] + [0, 0.022, 0]])[np.round(v).astype(int)]
    part.add(inside_hem, 10, 1, "Pants", "leg_r", wrap=True, face=(0, -1, 0), px=(160, 30), key="hem", paint=cloth, mirror=True)
    if pockets:                                                        # bellows pocket on the thigh
        def cargo(u, v):
            base = surf(lerp(0.40, 0.66, u), lerp(0.555, 0.715, v))
            e = np.minimum(np.minimum(u, 1 - u)[None], np.minimum(v, 1 - v)[:, None])
            return base + (normed((base - [0.093, 0, 0.0]) * [1, 0, 1]) * (lerp(-0.002, 0.013, smooth(0, 0.16, e) ** 0.5))[..., None])

        def paint_cargo(c):
            cloth(c)
            seam(c, (np.minimum(c.U, 1 - c.U) - 0.10) * c.lu)
            seam(c, (c.V - 0.72) * c.lv, 0.0016, 0.0020, along=c.U * c.lu)
            seam(c, (c.V - 0.10) * c.lv, along=c.U * c.lu)
            folds(c, 30, 24, 0.0008)
        part.add(cargo, [0, 0.12, 0.5, 0.88, 1], [0, 0.10, 0.66, 0.74, 0.92, 1], "Pants", "leg_r", face=(1, 0, -0.4), px=(170, 200),
                 key="cargo", paint=paint_cargo, mirror=True)


# =====================================================================================================================
# 8. FOOTWEAR
# =====================================================================================================================

def _footprint(u, grow=0.0):
    """Outline of a right shoe (x, z), u = 0 at the heel, running outside first. 285 mm long."""
    a = TAU * u
    s, c = np.sin(a), np.cos(a)
    z = np.where(c > 0, 0.071 * np.abs(c) ** 0.95, -0.214 * np.abs(c) ** 0.90) * 1.0
    t = np.clip((0.071 - z) / 0.285, 0, 1)
    half = curve([0, 0.06, 0.16, 0.34, 0.52, 0.70, 0.84, 0.94, 1.0], [0.0, 0.021, 0.0315, 0.0325, 0.0375, 0.0455, 0.0410, 0.0262, 0.0], t)
    bend = curve([0, 0.3, 0.6, 1.0], [0.0, 0.002, 0.0, -0.012], t)                       # toes point slightly inwards
    half = half + grow * np.minimum(1, half / 0.02)
    x = np.sign(s) * half + bend
    return 0.097 + x, z - grow * np.sign(-c) * np.abs(c) ** 4, t


def footwear(part: Part, style: str, sole_mat="Sole") -> None:
    """style: sneaker, runner, hiker or chelsea."""
    o = {"sneaker": dict(top=0.108, sole=0.026, heel=0.030, toe=0.050, grow=0.0020, ank=(0.041, 0.050)),
         "runner": dict(top=0.100, sole=0.030, heel=0.038, toe=0.046, grow=0.0055, ank=(0.040, 0.049)),
         "hiker": dict(top=0.158, sole=0.030, heel=0.036, toe=0.060, grow=0.0050, ank=(0.046, 0.055)),
         "chelsea": dict(top=0.168, sole=0.022, heel=0.036, toe=0.049, grow=0.0025, ank=(0.040, 0.050))}[style]

    def ground(t):
        """Height at which the upper meets the sole."""
        spring = 0.008 * smooth(0.80, 1.0, t)
        return lerp(o["heel"], o["sole"], smooth(0.22, 0.42, t)) + spring * 0.6

    def upper(u, v):
        fx, fz, t = _footprint(u)
        base = ground(t) - 0.004
        ax, az = o["ank"]
        a = TAU * u
        ox, oz = 0.0955 + ax * np.sin(a), 0.006 + az * np.cos(a)
        front = smooth(0.25, 0.95, t)
        v = v[:, None]
        # toe box: straight up over the toes, then along the instep to the ankle
        rise = 1 - (1 - np.clip(v / 0.46, 0, 1)) ** 2.3
        toe_y = base + (o["toe"] - base) * rise
        run = smooth(0.18, 1.0, v) ** lerp(0.92, 1.12, front)
        x, z = lerp(fx, ox, run), lerp(fz, oz, run)
        bulge = np.sin(np.pi * np.clip(v / 0.5, 0, 1)) * 0.0035
        x = x + bulge * np.sign(np.sin(a)) * np.abs(np.sin(a)) ** 0.5
        z = z - bulge * np.sign(-np.cos(a)) * np.abs(np.cos(a)) ** 2
        instep = lerp(toe_y, o["top"] - 0.006, smooth(0.30, 1.0, v) ** 1.25)
        wall = base + (o["top"] - base + 0.004 * smooth(0.3, 0.0, t)) * v
        y = lerp(wall, instep, front)
        if style in ("sneaker", "runner"):                             # heel tab & low sides
            y = y - 0.016 * v * np.exp(-((t - 0.32) / 0.13) ** 2) + 0.006 * v ** 2 * np.exp(-(t / 0.1) ** 2)
        return np.stack([x, y, z], -1)

    def paint_upper(c):
        t = np.clip((0.071 - c.P[..., 2]) / 0.285, 0, 1)
        _, _, t0 = _footprint(c.u)
        t0 = t0[None] * np.ones_like(c.V)
        y = c.P[..., 1]
        leather(c, {"sneaker": 0.46, "runner": 0.62, "hiker": 0.66, "chelsea": 0.34}[style])
        if style == "runner":                                          # engineered mesh with welded overlays
            a, b = _thread(c, 3.0, 2.6)
            holes = smooth(0.35, 0.75, np.sin(a) * np.sin(b))
            mesh = smooth(0.38, 0.46, t0) * (1 - smooth(0.20, 0.26, c.V) * 0) * smooth(0.16, 0.24, c.V)
            c.height -= (0.0006 * holes * mesh).astype(np.float32)
            c.col *= 1 - (0.38 * holes * mesh)[..., None]
            stripe = smooth(0.0, 0.25, np.sin((t * 30 + c.V * 5.0))) * np.exp(-((t - 0.46) / 0.14) ** 2) * smooth(0.1, 0.2, c.V) * (1 - smooth(0.66, 0.78, c.V))
            c.height += (0.0008 * stripe).astype(np.float32)
            c.blend(stripe * 0.75, (0.97, 0.97, 0.96), 0.35)
        elif style == "chelsea":                                       # elastic gore
            gore = smooth(0.034, 0.028, np.abs(c.P[..., 2] - 0.006)) * smooth(0.52, 0.56, c.V)
            a, _ = _thread(c, 2.2, 2)
            c.height += (gore * (0.0005 * np.sin(a) - 0.0008)).astype(np.float32)
            c.blend(gore, (0.20, 0.19, 0.185), 0.85)
            seam(c, np.abs(c.P[..., 2] - 0.006) - 0.031 + (c.V < 0.5) * 1.0)
            c.height += (0.0007 * np.exp(-((t - 0.56 + 0.02 * c.noise(20)) / 0.02) ** 2) * smooth(0.3, 0.5, c.V)).astype(np.float32)
            seam(c, (c.V - 0.955) * c.lv, along=c.U * c.lu)
        else:
            cap = (t0 - 0.80) * 0.285 + 0.018 * smooth(0.2, 0.6, c.V)   # toe cap
            seam(c, cap)
            if style == "hiker":
                c.blend(smooth(-0.001, 0.001, cap), (0.34, 0.33, 0.32), 0.72)
                c.blend(smooth(0.10, 0.02, t0) * (1 - smooth(0.55, 0.62, c.V)), (0.34, 0.33, 0.32), 0.72)
            seam(c, (t0 - 0.20) * 0.285 + 0.05 * (c.V - 0.5))           # heel counter
            c.height += (0.0011 * smooth(0.21, 0.19, t0 + 0.18 * (c.V - 0.5)) * (1 - smooth(0.70, 0.76, c.V))).astype(np.float32)
            quarter = (t0 - 0.50 + 0.16 * (c.V - 0.5)) * 0.285
            seam(c, quarter)
            seam(c, (c.V - 0.86) * c.lv, 0.0016, 0.0016, along=c.U * c.lu)   # padded collar
        if style != "chelsea":                                         # eyelets in a raised stay beside the tongue
            off = np.abs(c.U - 0.5)
            stay = smooth(0.060, 0.066, off) * (1 - smooth(0.112, 0.118, off)) * smooth(0.52, 0.55, c.V)
            c.height += (0.0010 * stay).astype(np.float32)
            c.blend(stay * 0.35, (0.55, 0.54, 0.52))
            c.blend((1 - smooth(0.055, 0.062, off)) * smooth(0.52, 0.56, c.V) * 0.55, (0.42, 0.41, 0.40), 0.85)
            for vv in np.linspace(0.60, 0.97, 5 if style != "hiker" else 7):
                d = np.hypot((off - 0.085) * c.su, (c.V - vv) * c.sv)
                c.blend(smooth(0.0036, 0.0030, d), (0.60, 0.58, 0.54), 0.3, 0.8)
                c.blend(smooth(0.0021, 0.0017, d), (0.04, 0.04, 0.04))
        c.height += (0.0009 * np.exp(-((t - 0.66 + 0.012 * c.noise(24)) / 0.014) ** 2) * smooth(0.3, 0.6, c.V)).astype(np.float32)   # flex crease
        c.ao *= lerp(0.55, 1.0, smooth(0.0, 0.10, c.V))
        scuff = np.clip(c.noise(5) - 1.5, 0, 1) * smooth(0.25, 0.0, c.V)
        c.col *= 1 - (0.18 * scuff)[..., None]
    part.add(upper, 22, [0, 0.13, 0.28, 0.46, 0.66, 0.84, 1.0], "Shoes", "shoe_r", wrap=True, px=(520, 300), key="shoe", paint=paint_upper,
             mirror=True)

    def sock(u, v):
        ax, az = o["ank"]
        a = TAU * u
        y = np.array([o["top"] - 0.004, o["top"] - 0.030])
        k = np.array([0.97, 0.80])
        i = np.round(v).astype(int)
        return np.stack([0.0955 + k[i][:, None] * ax * np.sin(a), y[i][:, None] * np.ones_like(a), 0.006 + k[i][:, None] * az * np.cos(a)], -1)
    part.add(sock, 10, 1, "Trim", "shoe_r", wrap=True, face=(0, 1, 0), cap_hi=True, px=(60, 24), key="sock", paint=plain((0.10, 0.10, 0.11), 0.95), mirror=True)

    def sole(u, v):
        """Outsole from its centre line over the tread edge up the side wall."""
        g = o["grow"]
        prof = np.array([(0.90, 0.0, 0.0), (1.0, g * 0.6, 0.0025), (1.0, g * 1.25, 0.45), (1.0, g, 0.90), (0.97, 0.0, 1.0)])
        k, gr, h = (np.interp(v, linspace_t(5), prof[:, q]) for q in range(3))
        fx, fz, t = _footprint(u)
        gx, gz = fx - 0.097, fz
        n = normed(np.stack([gx, gz * 0.35], -1))
        x = 0.097 + gx * k[:, None] + n[:, 0] * gr[:, None]
        z = -0.0715 + (gz + 0.0715) * k[:, None] + n[:, 1] * gr[:, None] * 1.5
        top = ground(t)
        y = np.where(v[:, None] <= 0, 0.0, top[None] * h[:, None])
        return np.stack([x, y + 0.007 * smooth(0.86, 1.0, t) * (v[:, None] > 0) * (1 - h[:, None]), z], -1)

    def paint_sole(c):
        base = {"sneaker": (0.90, 0.885, 0.85), "runner": (0.93, 0.93, 0.91), "hiker": (0.115, 0.11, 0.105), "chelsea": (0.12, 0.105, 0.095)}[style]
        c.col[:] = base
        c.rough[:] = 0.72 if style != "runner" else 0.58
        _, _, t = _footprint(c.u)
        t = t[None] * np.ones_like(c.V)
        y = c.P[..., 1]
        tread = smooth(-0.2, 0.2, np.sin(c.U * TAU * (34 if style == "hiker" else 52)))
        low = 1 - smooth(0.28, 0.36, c.V)
        c.height -= (0.0017 * tread * low).astype(np.float32)
        c.ao *= 1 - 0.4 * tread * low
        if style == "sneaker":
            c.height -= (0.0008 * np.exp(-((c.V - 0.55) / 0.02) ** 2)).astype(np.float32)
            c.blend(np.exp(-((c.V - 0.66) / 0.022) ** 2), (0.30, 0.30, 0.32))
        elif style == "runner":                                        # sculpted foam with a coloured outsole
            c.height += (0.0011 * np.sin(c.V * 16 + 4 * np.sin(t * 9))).astype(np.float32)
            c.blend(low, (0.16, 0.165, 0.18), 0.8)
        elif style == "hiker":
            c.blend(np.exp(-((c.V - 0.68) / 0.035) ** 2), (0.62, 0.40, 0.14))
        else:
            seam(c, (c.V - 0.90) * c.lv, along=c.U * c.lu, offset=0.0018)
        c.col *= 1 - (0.12 * np.clip(c.noise(6) - 0.4, 0, 1) * smooth(0.6, 0.2, c.V))[..., None]
    part.add(sole, 22, linspace_t(5), sole_mat, "shoe_r", wrap=True, cap_lo=True, px=(520, 90), key="outsole", paint=paint_sole, mirror=True)

    if style == "chelsea":                                             # pull tab
        def tab(u, v):
            a = np.pi * v
            return np.stack([0.0955 + (u[None] - 0.5) * 0.018 * np.ones((len(v), 1)), (o["top"] - 0.010 + 0.022 * np.sin(a))[:, None] * np.ones_like(u),
                             (0.057 + 0.0035 - 0.006 * (1 - np.cos(a)) / 2)[:, None] * np.ones_like(u)], -1)
        part.add(tab, 1, 4, "Trim", "shoe_r", face="axis", two_sided=True, px=(40, 60), key="tab", paint=webbing((0.24, 0.20, 0.15)), mirror=True)
        return
    # tongue, and laces that cross it
    rows = 5 if style != "hiker" else 7
    lv = np.linspace(0.60, 0.97, rows)

    def lace(k):
        v0 = lv[k]

        def surf(u, v):
            uu = lerp(0.5 - 0.085, 0.5 + 0.085, v)
            P = upper(uu, np.array([v0 - 0.018, v0, v0 + 0.018]))
            C = P[1]
            along = normed(P[2] - P[0])
            out = normed(np.cross(np.gradient(C, axis=0), along))
            out = out * np.sign(out[:, 1:2] - out[:, 2:3] + 1e-9)
            a = TAU * u
            lift = 0.0010 + 0.0042 * np.sin(np.pi * v) ** 0.5
            slant = 0.005 * (v - 0.5) * (1 if k % 2 else -1) * 2
            return (C + out * lift[:, None] + along * slant[:, None])[:, None] + along[:, None] * (np.cos(a) * 0.0036)[None, :, None] \
                + out[:, None] * (np.sin(a) * 0.0016)[None, :, None]
        return surf
    tone = {"sneaker": (0.90, 0.89, 0.86), "runner": (0.88, 0.89, 0.90), "hiker": (0.58, 0.42, 0.20)}[style]
    for k in range(rows):
        part.add(lace(k), 3, 3, "Trim", "shoe_r", wrap=True, px=(20, 60), key="lace", paint=webbing(tone), mirror=True)


# =====================================================================================================================
# 9. HAIR, HATS, BEARD & GLASSES: shells grown from the actual skull, so they fit every face
# =====================================================================================================================

SKULL = np.array([0.0, 1.640, 0.006])


def _roll_rows(n, shift):
    """Shifts every row of a u-periodic image by its own number of texels: strands that sweep sideways."""
    w, rows = n.shape[1], np.arange(n.shape[0])[:, None]
    whole = np.floor(shift).astype(int)[:, None]
    f = (shift[:, None] - whole).astype(np.float32)
    at = np.arange(w)[None] + whole
    return n[rows, at % w] * (1 - f) + n[rows, (at + 1) % w] * f


def paint_strands(sweep=0.0, curl=0.0, length=34.0, value=0.80):
    """Strands that run along v, in locks of three sizes."""
    def paint(c):
        c.col[:] = value * np.array((1.0, 0.985, 0.965), np.float32)
        sh = (sweep * c.V[:, 0] + curl * np.sin(c.V[:, 0] * c.lv * TAU / 0.030)) * c.w
        g = lambda a, b: _roll_rows(c.noise(a, b), sh)
        big, mid, fine, hair = g(11, length * 1.8), g(4.2, length * 1.3), g(1.5, length), g(0.55, length * 0.8)
        c.height += (0.00050 * big + 0.00024 * mid + 0.00011 * fine + 0.00005 * hair).astype(np.float32)
        light = 0.045 * big + 0.060 * mid + 0.095 * fine + 0.110 * hair
        c.col *= np.clip(1 + light, 0.45, 1.35)[..., None]
        c.ao *= np.clip(0.86 + 0.16 * mid + 0.08 * big, 0.35, 1)
        c.rough[:] = np.clip(0.96 - 0.06 * fine, 0.8, 1.0)              # living_npcs.gd multiplies this with 0.56
    return paint


def hair_shell(part: Part, head: Head, thick, nu=26, rows=None, drop_above=None, paint=None, lumps=None, key="", px=(900, 420)) -> Surface:
    """Hair as a shell over the scalp. thick(P) in mm; outside the hairline it dives below the skin."""
    vt = lambda back: float(np.interp(back, head._rows_at(np.array([0.0]))[1][:, 0], HEAD_VS))
    rows = np.array(rows if rows is not None else [1.556, 1.570, 1.586, 1.604, 1.622, 1.640, 1.657, 1.672, 1.686, 1.699, 1.711, 1.722, 1.731, 1.7372, 1.740])
    vs = np.array([vt(b) for b in rows[:-1]] + [1.0])

    def surf(u, v):
        P = head.surf(u, v)
        m = scalp_mask(P)
        d = normed(P - SKULL - [0, 0, 0.0])
        d = normed(d * [1, 0.85, 1])
        t = thick(P) * m ** 0.75 * lerp(0.42, 1.0, smooth(0.0, 0.020, above_hairline(P))) - 3.2 * (1 - m)
        if lumps is not None:
            t = t + lumps(u[None], v[:, None], P) * m
        return P + d * (t * 0.001)[..., None]

    def gone(u, v, P):
        uu, vv = u[0], v[:, 0]
        q = head.surf(uu, vv)
        m = scalp_mask(q)
        out = m < 0.02
        out = out & np.roll(out, 1, 1) & np.roll(out, -1, 1)
        out[:-1] &= (m < 0.02)[1:]
        if drop_above is not None:
            out = out | (q[..., 1] > drop_above(q))
        return out
    part.add(surf, nu, vs, "Hair", "Head", wrap=True, pole_hi=True, px=px, key=key or f"{part.name}:shell",
             paint=paint or paint_strands(), drop=gone)
    return surf


def lock(part: Part, root, tip, bow, width, tag="Head", key="lock", thick=0.35, n=4) -> None:
    """One curved, pointed lock of hair from root to tip, bowed by a vector."""
    root, tip, bow = (np.asarray(a, float) for a in (root, tip, bow))

    def surf(u, v):
        c = root + (tip - root) * v[:, None] + bow * (4 * v * (1 - v))[:, None]
        t = normed(tip - root + bow * (4 - 8 * v)[:, None])
        out = normed(c - SKULL + [0, 0.0, 0.0])
        side = normed(np.cross(t, out))
        out = np.cross(side, t)
        w = width * np.sqrt(np.clip(1 - v, 0.0, 1)) * (0.72 + 0.28 * smooth(0, 0.25, v))
        w = np.maximum(w, 0.0004)
        a = (u - 0.5) * np.pi
        return c[:, None] + side[:, None] * (np.sin(a)[None] * w[:, None])[..., None] + out[:, None] * ((np.cos(a)[None]) * w[:, None] * thick)[..., None]
    mid = 0.5 * (root + tip) + bow
    part.add(surf, 2, n, "Hair", tag, face=tuple(mid - SKULL), px=(60, 150), key=key, paint=paint_strands(length=60))


def hair_short(head: Head, top=19.0, sides=5.5, quiff=9.0, seed=1) -> Part:
    b = Part("Hair_Short")

    def thick(P):
        h = smooth(1.630, 1.705, P[..., 1])
        front = smooth(-0.02, -0.085, P[..., 2]) * smooth(1.685, 1.705, P[..., 1])
        return lerp(sides, top, h) + quiff * front * (1 - 0.35 * smooth(0, 0.05, np.abs(P[..., 0] - 0.018)))
    lump = lambda u, v, P: 1.7 * np.sin(u * TAU * 11 + 5 * v) * smooth(1.66, 1.71, P[..., 1]) + 1.2 * np.sin(u * TAU * 7 - 9 * v)
    s = hair_shell(b, head, thick, paint=paint_strands(0.05), lumps=lump)
    rng = np.random.default_rng(seed)
    V = lambda y, phi: head.find(np.array([phi]), np.array([y]))
    for k, x in enumerate(np.linspace(-40, 40, 11)):                     # fringe, brushed up & over to one side
        u, v = V(1.7085 - 0.00006 * abs(x), x)
        p = s(u, v)[0, 0]
        q = p + np.array([0.016 + rng.normal(0, 0.004), 0.014 + rng.normal(0, 0.003), 0.010 + 0.0002 * abs(x)])
        lock(b, p + [-0.004, -0.006, 0.003], q, (0.001, 0.006, -0.0075), 0.0075 + rng.uniform(0, 0.002))
    for a in np.linspace(-1.9, 1.9, 9):                                  # crown & nape break up the outline
        u = np.array([(a / TAU) % 1.0])
        v = np.array([np.interp(1.712 + rng.normal(0, 0.006), head._rows_at(u)[1][:, 0], HEAD_VS)])
        p, q = s(u, v)[0, 0], s(u + 0.02, v - 0.055)[0, 0]
        lock(b, p - normed(p - SKULL) * 0.003, q + normed(q - SKULL) * 0.0035, normed(p - SKULL) * 0.0035, 0.0085)
    return b


def hair_cap(part: Part, head: Head, thick=9.0, sweep=0.10) -> Surface:
    return hair_shell(part, head, lambda P: thick * (0.75 + 0.45 * smooth(1.66, 1.72, P[..., 1])), nu=24,
                      rows=[1.558, 1.580, 1.606, 1.632, 1.656, 1.678, 1.698, 1.715, 1.729, 1.7372, 1.740],
                      paint=paint_strands(sweep, length=60),
                      lumps=lambda u, v, P: 1.1 * np.sin(u * TAU * 9 + 3 * v) - 3.5 * np.exp(-((P[..., 0] - 0.012) / 0.006) ** 2)
                      * smooth(1.69, 1.71, P[..., 1]) * smooth(0.03, -0.01, P[..., 2]))


def hair_long(head: Head, back=0.128, side=0.108, front=0.108, length=1.335, wave=1.0) -> Part:
    b = Part("Hair_Long")
    hair_cap(b, head, 10.5)
    R = np.array([  # y, half width, front, back, half angle left open for the face
        (1.705, 0.0680, 0.078, 0.0920, 66), (1.682, 0.0815, 0.088, 0.1075, 68), (1.650, 0.0895, 0.088, 0.1135, 70), (1.610, 0.0950, 0.086, 0.1135, 71),
        (1.560, 0.0900, 0.085, 0.1060, 67), (1.505, 0.0900, 0.088, 0.1030, 60), (1.455, lerp(0.092, side, 0.5), lerp(0.090, front, 0.6), lerp(0.104, back, 0.55), 53),
        (1.405, side, front, back, 49), (length, side * 0.98, front * 1.02, back * 0.99, 50)])
    vk = (R[0, 0] - R[:, 0]) / (R[0, 0] - R[-1, 0])

    def surf(u, v):
        y, w, f, bk, g = (curve(vk, R[:, k], v)[:, None] for k in range(5))
        t = np.clip((u[None] - 0.05) / 0.90, 0, 1)
        phi = np.radians(lerp(g, 360 - g, t))
        s, c = superellipse(phi, 2.1)
        tuck = np.clip(np.maximum(0.05 - u, u - 0.95) / 0.05, 0, 1)[None]
        d = wave * 0.0042 * np.sin(phi * 9 + 2.2 * np.sin(v[:, None] * 7)) * smooth(0.10, 0.45, v)[:, None]
        d = d + wave * 0.0035 * np.sin(v[:, None] * 17 + 2 * np.sin(phi * 3)) * smooth(0.45, 0.9, v)[:, None] - 0.011 * tuck
        d = d - 0.018 * smooth(0.90, 1.0, v)[:, None]                                     # ends turn in
        ragged = (0.012 * np.sin(phi * 13) + 0.009 * np.sin(phi * 29 + 1)) * smooth(0.80, 1.0, v)[:, None]
        z = np.where(c > 0, -(f + d - 0.004) * c, 0.0) + np.where(c <= 0, -(bk + d) * c, 0.0)
        return np.stack([(w + d) * s, y + ragged, z + 0.004], -1)
    b.add(surf, 18, [0.02, 0.12, 0.26, 0.40, 0.54, 0.68, 0.82, 0.93, 1.0], "Hair", "hair_long", face="axis", two_sided=True, px=(760, 560), key="fall",
                 paint=paint_strands(0.0, 0.0016, 90))
    for s in (-1, 1):                                                    # parted in the middle, swept around the face
        for k, (x0, y0, z0, x1, y1, z1, w) in enumerate((
                (0.004, 1.7180, -0.0830, 0.0800, 1.6450, -0.0330, 0.0150), (0.004, 1.7290, -0.0660, 0.0880, 1.6400, -0.0160, 0.0170),
                (0.005, 1.7080, -0.0910, 0.0785, 1.5950, -0.0440, 0.0120), (0.040, 1.6950, -0.0720, 0.0900, 1.5150, -0.0450, 0.0110),
                (0.005, 1.7390, -0.0430, 0.0900, 1.6600, 0.0060, 0.0180))):
            lock(b, (s * x0, y0, z0), (s * x1, y1, z1), (s * 0.0165, 0.0135, -0.0120 if k in (0, 2) else -0.0070), w, thick=0.24, key="sweep", n=4)
    return b


def hair_bun(head: Head) -> Part:
    b = Part("Hair_Bun")
    hair_cap(b, head, 6.5, 0.0)
    C, ax = np.array([0, 1.7130, 0.1120]), normed(np.array([0, 0.50, 0.86]))
    up = normed(np.cross(ax, [1, 0, 0]))

    def bun(u, v):
        a, lat = TAU * u, np.pi * (v - 0.5)
        r = 0.0335 * np.cos(lat) ** 0.75 * np.ones_like(lat)
        twist = a[None] + 1.9 * v[:, None]
        rad = r[:, None] * (1 + 0.075 * np.sin(twist * 5))
        h = 0.027 * np.sin(lat) + 0.008
        return C + rad[..., None] * (np.cos(a)[None, :, None] * np.array([1.0, 0, 0]) + np.sin(a)[None, :, None] * up) + ax * h[:, None, None]
    b.add(bun, 14, [0.0, 0.14, 0.30, 0.46, 0.62, 0.78, 0.92, 1.0], "Hair", "Head", wrap=True, pole_lo=True, pole_hi=True, px=(300, 200),
          paint=paint_strands(0.55, 0, 50))
    ring = [C - ax * 0.011 + 0.0215 * (math.cos(t) * np.array([1.0, 0, 0]) + math.sin(t) * up) for t in np.linspace(0, TAU, 13)]
    b.add(grid_tube(ring, 0.0055, 0.0055, ref=tuple(ax)), 5, 12, "Trim", "Head", wrap=True, px=(40, 160), paint=webbing((0.17, 0.15, 0.16)))
    rng = np.random.default_rng(5)
    for s in (-1, 1):                                                    # loose strands at temples & nape
        def on_face(phi, y, lift):
            u, v = head.find(np.array([s * phi]), np.array([y]))
            p = head.surf(u, v)[0, 0]
            return p + lift * normed(p * [1, 0, 1])
        lock(b, on_face(77, 1.668, 0.001), on_face(78, 1.598, 0.005), (s * 0.003, 0, -0.003), 0.0030)
        lock(b, on_face(82, 1.666, 0.001), on_face(81, 1.622, 0.004), (s * 0.002, 0, -0.002), 0.0026)
    for x in (-0.030, -0.010, 0.014, 0.034):
        p = np.array([x, 1.580, 0.073 - 6 * x * x])
        lock(b, p, p + [rng.normal(0, 0.006), -0.030, 0.002], (0, 0, 0.007), 0.0035)
    return b


def hair_curly(head: Head, size=27.0, seed=3) -> Part:
    b = Part("Hair_Curly")
    rng = np.random.default_rng(seed)
    K = rng.normal(0, 1, (14, 3))
    K = normed(K) * rng.uniform(150, 260, (14, 1))
    ph = rng.uniform(0, TAU, 14)

    def lumps(u, v, P):
        n = sum(np.sin(P @ k + q) for k, q in zip(K, ph)) / math.sqrt(7)
        return 4.6 * n * smooth(1.58, 1.64, P[..., 1])

    def thick(P):
        y, z = P[..., 1], P[..., 2]
        return lerp(9, size, smooth(1.575, 1.672, y)) * (1 - 0.22 * smooth(-0.05, -0.09, z))

    def coils(c):
        c.col[:] = 0.80 * np.array((1.0, 0.985, 0.965), np.float32)
        bend = c.noise(26)
        ring = np.sin(TAU * (c.V * c.lv / 0.0085) + 5.0 * np.sin(TAU * c.U * round(c.lu / 0.016) + 1.5 * bend) + 3 * bend)
        strand = np.sin(TAU * (c.V * c.lv / 0.0021) + 15.0 * np.sin(TAU * c.U * round(c.lu / 0.016) + 1.5 * bend) + 9 * bend)
        clump = c.noise(8)
        c.height += (0.0006 * ring + 0.0009 * clump + 0.00014 * strand + 0.0001 * c.noise(1.0)).astype(np.float32)
        c.col *= np.clip(1 + 0.13 * ring + 0.14 * clump + 0.10 * strand + 0.05 * c.noise(0.8), 0.35, 1.4)[..., None]
        c.ao *= np.clip(0.78 + 0.20 * ring + 0.20 * clump, 0.25, 1)
        c.rough[:] = 1.0
    s = hair_shell(b, head, thick, nu=28, paint=coils, lumps=lumps)
    for k in range(20):                                                  # ringlets that leave the outline
        a = rng.uniform(-math.pi, math.pi)
        x = 66 * math.sin(a)
        y = rng.uniform(1.690, 1.735) if math.cos(a) > 0 else rng.uniform(1.600, 1.735)
        if math.cos(a) > 0:
            u, v = head.find(np.array([x]), np.array([max(y, 1.702)]))
        else:
            u = np.array([(0.18 * abs(x) / 66) % 1.0 if x < 0 else 1 - 0.18 * x / 66])
            v = np.array([np.interp(y, head._rows_at(u)[1][:, 0], HEAD_VS)])
        p = s(u, v)[0, 0]
        d = normed(p - SKULL)
        t = normed(np.cross(d, rng.normal(0, 1, 3)))
        lock(b, p - d * 0.007 - t * 0.008, p - d * 0.004 + t * 0.010, d * 0.0100, 0.0052, key="curl", thick=0.8)
    return b


def beard(head: Head, length=8.0, moustache=5.0) -> Part:
    b = Part("Beard")

    def mask(P, u):
        x, h, z = np.abs(P[..., 0]) * 1000, (P[..., 1] - CHIN_Y) * 1000, P[..., 2]
        _, Y = head._rows_at(u)
        rim = (Y[ROW["lip_up"]] - CHIN_Y) * 1000
        below = (Y[ROW["lip_lo"]] - CHIN_Y) * 1000
        mouth = head.f.mouth_w
        top = curve([0, mouth * 0.9, mouth + 3, 38, 50, 60, 72, 90], [0, 0, 24, 44, 62, 84, 112, 118], x)
        top = np.where(x < mouth + 3, np.maximum(below - 1.5, top), top)
        chin = smooth(top + 2.5, top - 3.5, h) * smooth(-13, -3, h)
        # the moustache follows the lip, runs past the corners of the mouth & down into the beard
        roof = 63.5 - 0.020 * np.clip(x - 4, 0, None) ** 2
        tache = smooth(rim - 1.5, rim + 1.5, h) * smooth(roof + 2, roof - 3, h) * (x < mouth + 1)
        corner = smooth(mouth - 0.5, mouth + 2.5, x) * smooth(mouth + 13, mouth + 7, x) * smooth(58, 50, h) * smooth(10, 20, h)
        side = smooth(0.016, 0.004, z)
        return np.clip(chin, 0, 1) * side, np.clip(np.maximum(tache, corner), 0, 1) * (z < -0.03)

    def surf(u, v):
        P = head.surf(u, v)
        m, t = mask(P, u)
        h = (P[..., 1] - CHIN_Y) * 1000
        ax = np.abs(P[..., 0]) * 1000
        long = length * (0.48 + 0.75 * np.exp(-(ax / 30) ** 2) * smooth(30, 0, h)) * m ** 0.6
        d = normed(np.stack([P[..., 0], -0.022 * np.exp(-((h + 2) / 14) ** 2), P[..., 2] - 0.012], -1))
        clump = 0.9 * np.sin(ax * 0.55 + 0.11 * h) * m
        off = np.maximum(long + clump, moustache * t ** 0.6) - 2.8 * (1 - np.maximum(m, t))
        return P + d * (off * 0.001)[..., None]

    def gone(u, v, P):
        uu = u[0]
        q = head.surf(uu, v[:, 0])
        m, t = mask(q, uu)
        on = np.maximum(m, t) > 0.05
        near = on | np.roll(on, 1, 1) | np.roll(on, -1, 1)
        near[1:] |= on[:-1]
        near[:-1] |= on[1:]
        return ~near | (q[..., 2] > 0.022)
    us = HEAD_US[(HEAD_US > 0.20) & (HEAD_US < 0.80)]
    R = lambda n: HEAD_VS[ROW[n]]
    vs = np.array([R("under"), R("menton"), R("pogonion"), R("fold"), R("lip_lo"), R("stomion"), R("lip_up"), lerp(R("lip_up"), R("subnasale"), 0.5), R("subnasale"),
                   R("tip"), R("mid_nose"), R("lid_lo"), R("socket")])

    def whiskers(c):
        paint_strands(0.0, 0.006, 13, 0.76)(c)
        c.height += (0.00022 * c.noise(1.3, 7)).astype(np.float32)
    b.add(surf, us, vs, "Hair", "Head", face="axis", px=(560, 260), paint=whiskers, drop=gone)
    return b


def _hat_ring(head: Head, phi, y, grow):
    W, F, B = head._slices(y)
    s, c = superellipse(np.radians(phi), 2.15)
    return np.stack([(W + grow) * s, y, 0.010 - np.where(c > 0, (F + 0.010 + grow) * c, (B - 0.010 + grow) * c)], -1)


def _under_hat(part: Part, head: Head, line, thick=5.0) -> None:
    hair_shell(part, head, lambda P: thick * np.ones(P.shape[:-1]), nu=20, rows=[1.556, 1.574, 1.594, 1.616, 1.638, 1.660, 1.690, 1.740],
               drop_above=line, paint=paint_strands(0, 0, 20), px=(500, 200))


def beanie(head: Head, slouch=0.014) -> Part:
    b = Part("Beanie")
    line = lambda c: 1.6560 + 0.0200 * smooth(-0.3, 1.0, c)              # edge: above the brows, lower behind

    def rings(u, v, rows):
        phi = 360 * u[None] - 180
        c = np.cos(np.radians(phi))
        e = line(c)
        q = np.stack([np.interp(v, rows[0], rows[k]) for k in (1, 2)], -1)
        k = q[:, :1]
        y = e + (1.7395 - e) * np.clip(k, None, 1)
        P = _hat_ring(head, phi, np.minimum(y, 1.7392), q[:, 1:])
        return P, k

    def dome(u, v):
        rows = (np.array([0, 0.3, 0.55, 0.75, 0.9, 1.0]), np.array([0.30, 0.52, 0.72, 0.87, 0.96, 1.0]), np.array([9.5, 10.5, 11.5, 12.5, 11.0, 2.0]) * 0.001)
        P, k = rings(u, v, rows)
        lift = smooth(0.45, 1.0, k)
        P[..., 1] += 0.021 * lift
        P[..., 2] += slouch * lift
        ease = smooth(0.93, 1.0, v)[:, None]
        P[..., 0] *= 1 - ease
        P[..., 2] = lerp(P[..., 2], 0.016 + slouch, ease)
        P[..., 1] = lerp(P[..., 1], 1.7405 + 0.0235, ease)
        gather = 0.0022 * np.sin(np.radians(360 * u[None]) * 9) * smooth(0.6, 0.9, v)[:, None] * (1 - ease)
        return P + normed(P - SKULL) * gather[..., None]

    def rim(u, v):
        rows = (np.array([0, 0.12, 0.28, 0.80, 0.93, 1.0]), np.array([0.10, 0.00, 0.02, 0.40, 0.45, 0.38]), np.array([7.0, 9.5, 14.0, 15.5, 13.5, 9.0]) * 0.001)
        return rings(u, v, rows)[0]
    b.add(dome, 22, [0, 0.25, 0.5, 0.7, 0.86, 0.95, 1.0], "Beanie", "Head", wrap=True, pole_hi=True, px=(620, 260), paint=lambda c: knit(c, 5.4, 0.0015))

    def paint_rim(c):
        knit(c, 5.4, 0.0016)
        patch = (np.abs((c.U - 0.5 - 0.09) * c.lu) < 0.017) & (np.abs(c.V - 0.52) * c.lv < 0.014)
        c.height[patch] = 0.0016
        c.blend(patch, (0.50, 0.33, 0.17), 0.55)
        mark = patch & (np.hypot((c.U - 0.59) * c.lu, (c.V - 0.52) * c.lv) < 0.008)
        c.blend(mark, (0.24, 0.15, 0.08), 0.6)
    b.add(rim, 22, [0, 0.12, 0.28, 0.54, 0.80, 0.93, 1.0], "Beanie", "Head", wrap=True, px=(620, 130), paint=paint_rim)
    _under_hat(b, head, lambda P: 1.668 + 0.02 * smooth(0.05, -0.08, P[..., 2]))
    return b


def cap(head: Head) -> Part:
    b = Part("Cap")
    edge = lambda c: 1.6640 + 0.0135 * smooth(-0.6, 1.0, c)

    def dome(u, v):
        phi = 360 * u[None] - 180
        c = np.cos(np.radians(phi))
        k = np.interp(v, [0, 0.16, 0.45, 0.70, 0.88, 1.0], [0.0, 0.18, 0.56, 0.82, 0.96, 1.0])[:, None]
        e = edge(c)
        y = e + (1.7392 - e) * k
        grow = np.interp(v, [0, 0.16, 0.6, 0.9, 1], [8.0, 9.5, 11.5, 10.0, 0])[:, None] * 0.001 + 0.006 * smooth(0.3, 1, c) * np.sin(np.pi * np.clip(k, 0, 1))
        P = _hat_ring(head, phi, y, grow)
        P[..., 1] += 0.0165 * smooth(0.15, 1.0, k)
        ease = smooth(0.92, 1.0, v)[:, None]
        P[..., 0] *= 1 - ease
        P[..., 2] = lerp(P[..., 2], 0.012, ease)
        P[..., 1] = lerp(P[..., 1], 1.7570, ease)
        return P

    def paint(c):
        cloth_chino(c)
        for k in range(6):                                               # six panels with taped seams & eyelets
            d = ((c.U - k / 6 + 0.5) % 1.0 - 0.5) * c.su
            seam(c, d, along=c.V * c.lv, offset=0.0040)
            d2 = np.hypot(((c.U - (k + 0.5) / 6 + 0.5) % 1.0 - 0.5) * c.su, (c.V - 0.70) * c.lv)
            c.height += (0.0006 * np.exp(-((d2 - 0.0034) / 0.0011) ** 2)).astype(np.float32)
            c.blend(d2 < 0.0020, (0.12, 0.12, 0.12))
        seam(c, (c.V - 0.115) * c.lv, along=c.U * c.lu, offset=0.0016)
        d = np.hypot((c.U - 0.5) * c.su, (c.V - 0.40) * c.sv)             # round woven badge with a mountain
        disc = smooth(0.0225, 0.0215, d)
        c.height += (0.0011 * disc).astype(np.float32)
        x, y = (c.U - 0.5) * c.su, (c.V - 0.40) * c.sv
        c.blend(disc, (0.90, 0.86, 0.74), 0.85)
        c.blend(disc * (y < 0.011 - np.abs(x) * 1.15) * (y > -0.010), (0.16, 0.26, 0.24), 0.85)
        c.blend(disc * (y < 0.011 - np.abs(x) * 1.15) * (y > 0.0045 + 0.002 * np.sin(x * 1500)), (0.96, 0.96, 0.94), 0.85)
        c.blend(np.exp(-((d - 0.0205) / 0.0010) ** 2), (0.55, 0.24, 0.12), 0.85)
    b.add(dome, 22, [0, 0.10, 0.28, 0.48, 0.68, 0.84, 0.94, 1.0], "Beanie", "Head", wrap=True, pole_hi=True, px=(620, 300), paint=paint)

    def brim(u, v):
        ang = lerp(-61, 61, u)
        c = np.cos(np.radians(ang))
        root = _hat_ring(head, ang, edge(c) + 0.001, 0.0085)
        reach = 0.072 * np.clip(1 - np.abs(np.abs(u - 0.5) * 2) ** 2.6, 0, 1) ** 0.62
        P = root[None] + np.stack([0 * u, -0.10 * reach, -reach], -1)[None] * v[:, None, None]
        P[..., 1] += -2.6 * P[..., 0] ** 2 * v[:, None] + 0.0035 * np.sin(np.pi * v)[:, None]
        P[..., 0] *= 1 + 0.02 * v[:, None]
        return P

    def paint_brim(c):
        cloth_chino(c)
        for k in range(6):
            line = np.exp(-(((c.V - 0.14 - 0.15 * k) * c.sv) / 0.0008) ** 2)
            c.height -= (0.0004 * line).astype(np.float32)
    b.add(brim, 10, [0, 0.5, 1.0], "Beanie", "Head", face=(0, 1, 0), two_sided=True, px=(260, 110), paint=paint_brim)
    b.add(lambda u, v: np.stack([0.0065 * np.sin(np.pi / 2 * v)[:, None] * np.cos(TAU * u), (1.7568 + 0.0032 * np.cos(np.pi / 2 * v))[:, None] * np.ones_like(u),
                                 0.012 + 0.0065 * np.sin(np.pi / 2 * v)[:, None] * np.sin(TAU * u)], -1), 6, 2, "Beanie", "Head", wrap=True, pole_lo=True,
          face=(0, 1, 0), px=(20, 12), paint=cloth_chino)
    _under_hat(b, head, lambda P: 1.676 + 0.012 * smooth(0.05, -0.08, P[..., 2]))
    return b


def glasses(head: Head, frame=(0.095, 0.075, 0.065), w=24.5, h=19.5, p=2.9) -> Part:
    """Acetate frame sitting on this particular nose, lenses in their own slot."""
    b = Part("Glasses")
    cx, cy = 0.0335, EYE_Y - 0.003
    z0 = head.eye_c[2] - head.eye_r[2] * 0.001 - 0.0135

    def rim_line(t):
        s, c = superellipse(t, p)
        x = cx + 0.001 * w * s * (1 - 0.05 * c * 0)
        y = cy + 0.001 * h * c * lerp(1.0, 0.94, smooth(0.2, 1, s))
        return np.stack([x, y, z0 + 2.6 * (x - 0.010) ** 2], -1)

    def rim(u, v):
        t = TAU * v
        C = rim_line(t)
        d = normed(rim_line(t + 0.01) - rim_line(t - 0.01))
        out = normed(C - [cx, cy, z0])
        nz = np.cross(d, out)
        a = TAU * u + math.pi / 4
        return C[:, None] + out[:, None] * (np.cos(a) * 0.0023)[None, :, None] + nz[:, None] * (np.sin(a) * 0.0022)[None, :, None]
    dark = lambda c: (plain(frame, 0.22)(c), c.blend(np.clip(c.noise(5) - 0.6, 0, 1) * 0.8, tuple(3.2 * np.array(frame))))
    b.add(rim, 4, 16, "Trim", "Head", wrap=True, px=(30, 160), key="rim", paint=dark, mirror=True)

    def lens(u, v):
        P = rim_line(TAU * u)
        c = np.array([cx, cy, z0 + 2.6 * (cx - 0.010) ** 2 - 0.0012])
        return c + (P - c)[None] * v[:, None, None]
    b.add(lens, 16, 1, "GlassLens", "Head", wrap=True, pole_lo=True, face=(0, 0, -1), uv=lambda U, V, P: np.stack([U, V], -1), mirror=True)
    top = rim_line(np.array([math.radians(68)]))[0]
    ear = np.array([0.0790, 1.6420, 0.012])
    b.add(grid_tube([top + [0, 0, 0.000], top + [0.0055, 0.0005, 0.003], [0.0775, 1.6400, -0.045], ear, ear + [0.000, -0.020, 0.020]], [0.0026, 0.0024, 0.0020, 0.0018, 0.0016],
                    [0.0013] * 5, vk=[0, 0.07, 0.5, 0.84, 1], ref=(1, 0.1, 0)), 4, [0, 0.07, 0.5, 0.84, 1], "Trim", "Head", wrap=True, cap_hi=True, px=(24, 160),
          key="temple", paint=dark, mirror=True)
    i = rim_line(np.array([math.radians(-62)]))[0]
    b.add(grid_tube([i, [i[0] * 0.5, i[1] + 0.003, i[2] - 0.0022], [-i[0] * 0.5, i[1] + 0.003, i[2] - 0.0022], i * [-1, 1, 1]], 0.0022, 0.0019, ref=(0, 0, 1)), 4, 3, "Trim", "Head",
          wrap=True, px=(24, 40), paint=dark)
    return b


# =====================================================================================================================
# 10. THINGS PEOPLE CARRY
# =====================================================================================================================

def smartphone() -> Part:
    """Right edge in the palm of Hand_R, fingers behind it, thumb in front. The screen faces Hand_R -Z: back at its owner."""
    b = Part("Smartphone")
    w, h, d = 0.0735, 0.1500, 0.0082
    c = np.array([GRIP[0] - 0.0035, 0.7600, -0.0430])

    def outline(u, k=1.0, inset=0.0):
        s, q = superellipse(TAU * u, 7.0)
        return (w / 2 - inset) * s * k, (h / 2 - inset) * q * k

    def body(u, v):
        prof = np.array([(0.0016, -0.5), (0.0003, -0.38), (0.0, 0.0), (0.0003, 0.38), (0.0016, 0.5)])
        rows = [outline(u, 1, np.interp(t, linspace_t(5), prof[:, 0])) + (d * np.interp(t, linspace_t(5), prof[:, 1]),) for t in v]
        return np.stack([np.stack([c[0] + x, c[1] + y, np.full_like(x, c[2] + z)], -1) for x, y, z in rows])
    b.add(body, 16, linspace_t(5), "PhoneBody", "Hand_R", wrap=True, cap_hi=True, px=(300, 40), paint=plain((0.30, 0.31, 0.34), 0.28, 0.75))

    def screen(u, v):
        x, y = outline(u, 1.0, 0.0022)
        return np.stack([c[0] + x[None] * v[:, None], c[1] + y[None] * v[:, None], np.full((len(v), len(u)), c[2] - d / 2 - 0.0004)], -1)
    b.add(screen, 16, 1, "PhoneScreen", "Hand_R", wrap=True, pole_lo=True, face=(0, 0, -1),
          uv=lambda U, V, P: np.stack([0.5 - (P[..., 0] - c[0]) / w, 0.5 + (P[..., 1] - c[1]) / h * -1], -1))
    # the user looks from above the thumb: fingertips (-Y) are the top of the phone
    b.add(box_surface(c + [-0.018, -0.052, d / 2 + 0.0012], (0.027, 0.029, 0.0028), 5.0), 8, [0, 0.1, 0.9, 1], "PhoneBody", "Hand_R", wrap=True,
          cap_lo=True, cap_hi=True, px=(60, 60), paint=plain((0.24, 0.25, 0.28), 0.22, 0.6))
    for dy in (-0.007, 0.007):
        for dx in ((-0.006, 0.006) if dy < 0 else (-0.006,)):
            q = c + [-0.018 + dx, -0.052 + dy, d / 2 + 0.0026]
            b.add(lambda u, v, q=q: q + np.stack([0.0052 * (1 - 0.35 * v)[:, None] * np.cos(TAU * u), 0.0052 * (1 - 0.35 * v)[:, None] * np.sin(TAU * u),
                                                  (0.0012 * np.minimum(1, 3 * v))[:, None] * np.ones_like(u)], -1), 8, [0, 0.35, 1], "PhoneBody", "Hand_R",
                  wrap=True, cap_hi=True, face=(0, 0, 1), px=(30, 12), key="cam", paint=plain((0.05, 0.055, 0.075), 0.05, 0.1))
    return b


def phone_texture() -> np.ndarray:
    """512 px lock screen: dusk over Mt. Hood, clock bars, two message cards & a red REC dot. Row 0 is the bottom."""
    n = 512
    y, x = (np.mgrid[0:n, 0:n].astype(np.float32) + 0.5) / n
    img = np.stack([0.30 + 0.66 * (1 - y) ** 1.2, 0.46 + 0.34 * (1 - y), 0.78 + 0.05 * y], -1)
    ridge = 0.44 - 1.25 * np.abs(x - 0.52) + 0.035 * np.sin(x * 61) + 0.02 * np.sin(x * 143)
    hill = 0.20 + 0.05 * np.sin(x * 7 + 1) + 0.012 * np.sin(x * 90)
    img[y < ridge] = (0.86, 0.90, 0.97)
    img[(y < ridge) & (np.sin(x * 70 + y * 60) > 0.35)] = (0.52, 0.60, 0.74)
    img[y < hill] = (0.10, 0.20, 0.22)

    def card(x0, x1, y0, y1, rgb, rad=0.022):
        d = np.hypot(np.maximum(np.abs(x - (x0 + x1) / 2) - (x1 - x0) / 2 + rad, 0), (np.maximum(np.abs(y - (y0 + y1) / 2) - (y1 - y0) / 2 + rad, 0)))
        m = smooth(rad + 0.003, rad - 0.003, d)[..., None]
        img[:] = img * (1 - m) + np.array(rgb, np.float32) * m
    for k, (a, b_) in enumerate(((0.22, 0.33), (0.36, 0.47), (0.53, 0.64), (0.67, 0.78))):
        card(a, b_, 0.76, 0.86, (0.98, 0.99, 1.0), 0.02)
        card(a + 0.032, b_ - 0.032, 0.78, 0.84, (0.42, 0.55, 0.80), 0.01)
    card(0.492, 0.508, 0.825, 0.840, (1, 1, 1), 0.007)
    card(0.492, 0.508, 0.782, 0.797, (1, 1, 1), 0.007)
    for y0, rgb in ((0.545, (0.96, 0.97, 1.0)), (0.425, (0.90, 0.95, 1.0))):
        card(0.09, 0.91, y0, y0 + 0.10, rgb)
        card(0.13, 0.20, y0 + 0.022, y0 + 0.078, (0.20, 0.62, 0.42), 0.02)
        card(0.24, 0.62, y0 + 0.060, y0 + 0.075, (0.22, 0.25, 0.32), 0.006)
        card(0.24, 0.84, y0 + 0.028, y0 + 0.040, (0.55, 0.58, 0.64), 0.006)
    card(0.88, 0.92, 0.945, 0.965, (1.0, 0.16, 0.12), 0.01)
    card(0.36, 0.64, 0.022, 0.030, (1, 1, 1), 0.004)
    edge = np.minimum(np.minimum(x, 1 - x) * 0.5, np.minimum(y, 1 - y))
    img[edge < 0.008] = (0.02, 0.02, 0.025)
    return np.clip(img, 0, 1)


def umbrella() -> Part:
    """Pole along Hand_R local -Z: walk_umbrella_rain turns that axis straight up, so the canopy opens over the head."""
    b = Part("Umbrella")
    gx, gy = GRIP[0] + 0.0165, GRIP[1] - 0.0100
    top, rim_r, drop = -0.860, 0.535, 0.185
    Z = lambda z: np.array([gx, gy, z])
    b.add(grid_tube([Z(0.046), Z(-0.10), Z(-0.45), Z(top - 0.045)], [0.0052, 0.0052, 0.0046, 0.0030], [0.0052, 0.0052, 0.0046, 0.0030], ref=(0, 1, 0)),
          6, 3, "Trim", "Hand_R", wrap=True, cap_hi=True, px=(24, 260), paint=plain((0.50, 0.51, 0.53), 0.26, 0.9))
    hook = [Z(-0.062), Z(-0.02), Z(0.050), Z(0.080), Z(0.1050) + [0, 0.010, 0], Z(0.1130) + [0, 0.030, 0], Z(0.1000) + [0, 0.049, 0], Z(0.0780) + [0, 0.054, 0]]

    def wood(c):
        g = c.noise(2.0, 40)
        c.col[:] = np.array((0.42, 0.235, 0.115)) * (1 + 0.16 * g)[..., None]
        c.rough[:] = 0.30
        c.blend(c.V < 0.05, (0.66, 0.62, 0.50), 0.25, 0.9)
    b.add(grid_tube(hook, [0.0100, 0.0112, 0.0112, 0.0108, 0.0104, 0.0100, 0.0096, 0.0088], [0.0100, 0.0112, 0.0112, 0.0108, 0.0104, 0.0100, 0.0096, 0.0088],
                    vk=[0, 0.16, 0.42, 0.54, 0.66, 0.78, 0.90, 1.0], ref=(1, 0, 0)), 8, [0, 0.16, 0.42, 0.54, 0.66, 0.78, 0.90, 1.0], "Trim", "Hand_R",
          wrap=True, cap_lo=True, cap_hi=True, px=(60, 260), paint=wood)

    def dish(a, t, inner=0.0):
        """Canopy point: a around, t from ferrule to rim; cloth hangs between eight ribs."""
        rib = np.abs(np.sin(4 * a))
        r = rim_r * np.sin(t * 1.42) / math.sin(1.42) * (1 - 0.052 * rib * t ** 2)
        z = top + drop * t ** 2.1 + 0.021 * rib * np.sin(np.pi * np.clip(t, 0, 1)) + inner
        return np.stack([gx + r * np.cos(a), gy + r * np.sin(a), z * np.ones_like(r)], -1)

    def canopy(u, v):
        return dish(TAU * u[None], v[:, None])

    def cloth(c):
        cloth_shell(c)
        for k in range(8):
            d = ((c.U - k / 8 + 0.5) % 1.0 - 0.5) * c.su
            seam(c, d, 0.0016, 0.0008)
        folds(c, 90, 220, 0.0016, 0.6)
        seam(c, (c.V - 0.975) * c.lv, stitch=False)
        c.rough[:] = 0.42
    b.add(canopy, 16, [0, 0.25, 0.5, 0.76, 1.0], "Umbrella", "Hand_R", wrap=True, pole_lo=True, face=(0, 0, -1), two_sided=True, px=(1000, 300), paint=cloth)
    steel = plain((0.46, 0.47, 0.49), 0.30, 0.9)
    for k in range(8):
        a = TAU * k / 8
        pts = [dish(np.array(a), np.array(t), 0.0040) for t in (0.03, 0.5, 1.012)]
        b.add(grid_tube(pts, 0.0016, 0.0016, ref=(0.01, 0.02, 1)), 3, 2, "Trim", "Hand_R", wrap=True, px=(8, 90), key="rib", paint=steel)
        q = dish(np.array(a), np.array(0.46), 0.005)
        b.add(grid_tube([Z(top + 0.225), q], 0.0014, 0.0014, ref=(0.01, 0.02, 1)), 3, 1, "Trim", "Hand_R", wrap=True, px=(8, 90), key="rib", paint=steel)
    b.add(grid_tube([Z(top + 0.24), Z(top + 0.205)], 0.0095, 0.0095, ref=(0, 1, 0)), 6, 1, "Trim", "Hand_R", wrap=True, cap_lo=True, cap_hi=True, px=(30, 20),
          paint=plain((0.11, 0.11, 0.12), 0.5))
    return b


def coffee_cup() -> Part:
    """Kraft-sleeved paper cup in Hand_L, lid towards Hand_L -Z, which walk_coffee holds upright."""
    b = Part("CoffeeCup")
    c = GRIP * [-1, 1, 1] + [-0.0015, 0.0010, 0]
    z0, z1 = 0.0560, -0.0560

    def ring(r, z, u):
        a = TAU * u
        return np.stack([c[0] + r[:, None] * np.sin(a), c[1] + r[:, None] * np.cos(a), z[:, None] * np.ones_like(a)], -1)
    R = lambda z: np.interp(z0 - z, [0, z0 - z1], [0.0285, 0.0395])

    def cup(u, v):
        z = np.interp(v, [0, 0.05, 1], [z0 - 0.002, z0, z1])
        return ring(np.where(v < 0.02, R(z) - 0.002, R(z)), z, u)

    def paint_cup(k):
        k.col[:] = (0.955, 0.945, 0.915)
        k.rough[:] = 0.46
        k.height += (0.00006 * k.noise(2.0)).astype(np.float32)
        seam(k, (k.U - 0.02) * k.lu, 0.0008, 0.0004, stitch=False)

    b.add(cup, 16, [0, 0.05, 1], "CoffeeCupMat", "Hand_L", wrap=True, cap_lo=True, px=(480, 210), paint=paint_cup)

    def sleeve_(u, v):
        z = np.interp(v, [0, 1], [0.030, -0.030])
        return ring(R(z) + 0.0013, z, u)

    def paint_sleeve(k):
        k.col[:] = np.array((0.70, 0.505, 0.325)) * (1 + 0.05 * k.noise(1.2, 9) + 0.03 * k.noise(0.6))[..., None]
        k.rough[:] = 0.88
        k.height += (0.00032 * np.sin(TAU * k.U * round(k.lu / 0.0032))).astype(np.float32)
        x, y = ((k.U - 0.52 + 0.5) % 1 - 0.5) * k.su * 1000, (k.V - 0.5) * k.sv * 1000                 # stamp: a bean in a ring over two lines
        r_ = np.hypot(x, y - 5)
        ink = np.maximum(np.exp(-((r_ - 12.5) / 0.9) ** 2), np.exp(-((r_ - 10.6) / 0.45) ** 2))
        bean = ((x * 0.8 + (y - 5) * 0.6) / 4.2) ** 2 + ((-x * 0.6 + (y - 5) * 0.8) / 6.6) ** 2
        ink = np.maximum(ink, (bean < 1) * (np.abs(x * 0.8 + (y - 5) * 0.6 + 0.9 * np.sin((-x * 0.6 + (y - 5) * 0.8) / 2.6)) > 0.55))
        for yy, half in ((-13.0, 15), (-17.5, 10)):
            ink = np.maximum(ink, (np.abs(y - yy) < 1.3) * (np.abs(x) < half) * (np.sin(x * 2.3 + yy) + np.sin(x * 1.1) > -0.75))
        k.blend(0.92 * ink, (0.205, 0.105, 0.065))
    b.add(sleeve_, 16, 1, "CoffeeCupMat", "Hand_L", wrap=True, px=(480, 130), paint=paint_sleeve)

    def lid(u, v):
        r = np.interp(v, linspace_t(8), [0.0400, 0.0424, 0.0424, 0.0405, 0.0392, 0.0355, 0.0335, 0.0])
        z = z1 + np.interp(v, linspace_t(8), [0.0035, 0.0030, -0.0015, -0.0025, -0.0110, -0.0125, -0.0085, -0.0085])
        return ring(r, z, u)

    def paint_lid(k):
        k.col[:] = (0.125, 0.115, 0.11)
        k.rough[:] = 0.34
        d = np.hypot(k.P[..., 0] - c[0], k.P[..., 1] - c[1] - 0.0345) * 1000
        k.blend(np.exp(-(d / 2.6) ** 4) * (k.V > 0.55), (0.03, 0.02, 0.015), 0.7)
        k.height -= (0.0010 * np.exp(-(d / 3.4) ** 4) * (k.V > 0.55)).astype(np.float32)
    b.add(lid, 16, linspace_t(8), "CoffeeCupMat", "Hand_L", wrap=True, pole_hi=True, face=(0, 0, -1), px=(400, 120), paint=paint_lid)
    return b


def grocery_bag() -> Part:
    """Kraft bag hanging from the closed fingers of Hand_L by twisted handles; a baguette, leeks & kale look out."""
    b = Part("GroceryBag")
    hold = np.array([-0.1690, 0.7265, 0.0])
    cx, top, H, wx, wz = -0.2440, 0.6350, 0.335, 0.150, 0.265
    rng = np.random.default_rng(11)
    # Rectangle with small chamfers, measured along its edge so that the print on it stays straight
    q_ = np.array([0, 0.085, 0.0955, 0.25, 0.4045, 0.415])
    LOOP = np.concatenate([q_, q_ + 0.5, [1.0]])
    LX = np.array([0, 0.93, 1, 1, 1, 0.93, 0, -0.93, -1, -1, -1, -0.93, 0])
    LZ = np.array([1, 1, 0.965, 0, -0.965, -1, -1, -1, -0.965, 0, 0.965, 1, 1])

    def bag(u, v):
        s, q = np.interp(u, LOOP, LX), np.interp(u, LOOP, LZ)
        y = top - H * (1 - v)
        puff_ = 0.006 * np.sin(np.pi * v)[:, None] + 0.0028 * np.sin(TAU * u * 3 + 9 * v[:, None]) * smooth(0, 0.2, v)[:, None]
        x = (wx / 2 + puff_) * s * (1 - 0.05 * v[:, None])
        z = (wz / 2 + puff_ * 0.6) * q
        z = z - 0.011 * np.sign(q) * np.exp(-(s / 0.35) ** 2) * smooth(0.1, 0.9, v)[:, None]
        return np.stack([cx + x, y[:, None] + 0.003 * np.sin(TAU * u * 5) * v[:, None], z], -1)

    def kraft(k, logo=True):
        k.col[:] = np.array((0.735, 0.560, 0.380)) * (1 + 0.035 * k.noise(0.8, 7) + 0.03 * k.noise(9))[..., None]
        k.rough[:] = 0.86
        n = np.abs(k.noise(34)) + 0.5 * np.abs(k.noise(15))
        k.height += (-0.0011 * np.exp(-(n / 0.16) ** 2) + 0.0004 * k.noise(12)).astype(np.float32)
        k.col *= (1 - 0.07 * np.exp(-(n / 0.14) ** 2))[..., None]
        if logo:
            for u0 in (0.25, 0.75):                                          # printed market stamp on both broad sides
                x, y = (k.P[..., 2] * (1 if u0 < 0.5 else -1)) * 1000, (k.P[..., 1] - top + 0.5 * H) * 1000
                x = np.where((k.U < 0.5) == (u0 < 0.5), x, 1e3)
                r_ = np.hypot(x, y)
                ink = np.exp(-((r_ - 62) / 2.2) ** 2) + np.exp(-((r_ - 55) / 0.9) ** 2)
                leaf = lambda a: ((x * math.cos(a) + y * math.sin(a) - 22) / 22) ** 2 + ((-x * math.sin(a) + y * math.cos(a)) / (9.5)) ** 2 < 1
                for a in (0.5, 1.57, 2.64):
                    ink = np.maximum(ink, leaf(a) * (np.abs(-x * math.sin(a) + y * math.cos(a)) > 0.9))
                ink = np.maximum(ink, (np.abs(x) < 1.6) * (y < 2) * (y > -28))
                ink = np.maximum(ink, (np.abs(y + 36) < 3.4) * (np.abs(x) < 36) * (np.sin(x * 0.9) + np.sin(x * 0.47 + 1) > -0.7))
                k.blend(np.clip(ink, 0, 1) * 0.90, (0.13, 0.30, 0.20))
    b.add(bag, LOOP, [0, 0.02, 0.35, 0.7, 1.0], "GroceryMat", "Hand_L", wrap=True,
          cap_lo=True, px=(640, 330), paint=kraft)
    inner = lambda u, v: np.stack([bag(u, np.array([1.0]))[0] * [1, 1, 1], (bag(u, np.array([1.0]))[0] - [cx, 0, 0]) * [0.97, 1, 0.98] + [cx, -0.055, 0]])[np.round(v).astype(int)]
    b.add(inner, LOOP, 1, "GroceryMat", "Hand_L", wrap=True, cap_hi=True, face=(0, 1, 0), px=(200, 50), paint=lambda k: (kraft(k, False), k.blend(smooth(0, 1, k.V), (0.22, 0.14, 0.08))))

    for sx in (-1, 1):                                                       # twisted paper handles meet in the fist
        x0 = cx + sx * wx * 0.46
        pts = [(x0, top - 0.035, -0.058), (x0, top + 0.010, -0.056), (lerp(x0, hold[0], 0.72), hold[1] - 0.026, -0.043), (hold[0] + sx * 0.0022, hold[1], -0.022),
               (hold[0] + sx * 0.0022, hold[1], 0.022), (lerp(x0, hold[0], 0.72), hold[1] - 0.026, 0.043), (x0, top + 0.010, 0.056), (x0, top - 0.035, 0.058)]
        b.add(grid_tube(pts, 0.0026, 0.0026, ref=(1, 0.05, 0)), 4, 10, "GroceryMat", "Hand_L", wrap=True, px=(20, 200), key="handle",
              paint=lambda k: (k.blend(np.ones_like(k.U), (0.78, 0.63, 0.45), 0.85), setattr(k, "height", k.height + (0.0005 * np.sin(TAU * (k.V * 40 + k.U))).astype(np.float32))))

    def crust(k):
        slash = np.sin(TAU * (k.V * 5.5 + 0.35 * k.U))
        cut = smooth(0.55, 0.85, slash) * smooth(0.25, 0.75, np.cos(TAU * (k.U - 0.5)))
        k.col[:] = np.array((0.70, 0.415, 0.175)) * (1 + 0.10 * k.noise(7) + 0.05 * k.noise(1.5))[..., None]
        k.blend(cut, (0.93, 0.80, 0.56))
        k.blend(0.7 * np.exp(-((slash - 0.5) / 0.14) ** 2) * smooth(0.25, 0.75, np.cos(TAU * (k.U - 0.5))), (0.36, 0.17, 0.065))
        k.blend(np.clip(k.noise(4) - 1.0, 0, 0.5), (0.95, 0.90, 0.80))
        k.height += (0.0022 * np.exp(-((slash - 0.5) / 0.25) ** 2) + 0.0003 * k.noise(2)).astype(np.float32)
        k.rough[:] = 0.62
    b.add(grid_tube([(cx - 0.012, top - 0.16, 0.070), (cx - 0.020, top + 0.02, 0.096), (cx - 0.030, top + 0.145, 0.118), (cx - 0.033, top + 0.190, 0.1265)],
                    [0.028, 0.030, 0.026, 0.006], [0.025, 0.027, 0.023, 0.005], vk=[0, 0.5, 0.88, 1], ref=(1, 0, 0), a0=0.5), 8, [0.35, 0.55, 0.75, 0.88, 0.96, 1.0],
          "GroceryMat", "Hand_L", wrap=True, cap_hi=True, px=(190, 300), paint=crust)

    def leaf(root, tip, width, curl, key, paint):
        root, tip = np.array(root), np.array(tip)
        t = normed(tip - root)
        side = normed(np.cross(t, [0.3, 0.1, 1.0]) + rng.normal(0, 0.35, 3))
        side = normed(side - t * (side @ t))
        out = np.cross(side, t)

        def surf(u, v):
            w = width * np.sin(np.pi * np.clip(0.12 + 0.86 * v, 0, 1)) ** 0.7
            s = 2 * u[None] - 1
            frill = 0.22 * np.sin(v[:, None] * 19 + 3 * s) * np.abs(s)
            p = root + (tip - root) * v[:, None, None] + out * (curl * v[:, None, None] ** 2 * 0.05)
            return p + side * (s * w[:, None])[..., None] + out * (w[:, None] * (0.38 * s ** 2 + frill))[..., None]
        b.add(surf, 2, 4, "GroceryMat", "Hand_L", face=tuple(out), two_sided=True, px=(90, 150), key=key, paint=paint)

    def kale(k):
        vein = np.exp(-((k.U - 0.5) / 0.03) ** 2) + 0.6 * np.exp(-(((np.abs(k.U - 0.5) * 1.3 - k.V) * 7 % 1 - 0.5) / 0.10) ** 2)
        k.col[:] = np.array((0.215, 0.385, 0.125)) * (1 + 0.16 * k.noise(5))[..., None]
        k.blend(0.6 * np.clip(vein, 0, 1), (0.55, 0.68, 0.36))
        k.height += (0.0012 * k.noise(5) + 0.0006 * np.clip(vein, 0, 1)).astype(np.float32)
        k.rough[:] = 0.55

    def leek(k):
        f = smooth(0.15, 0.6, k.V)[..., None]
        k.col[:] = lerp(np.array((0.86, 0.90, 0.70)), np.array((0.25, 0.47, 0.20)), f) * (1 + 0.12 * np.sin(k.U * TAU * 9)[..., None] * 0.6)
        k.height += (0.0004 * np.sin(k.U * TAU * 9)).astype(np.float32)
        k.rough[:] = 0.45
    for x, z, h, lean in ((0.022, -0.085, 0.100, -0.022), (-0.020, -0.100, 0.085, -0.045), (0.000, -0.052, 0.072, 0.012), (-0.034, -0.060, 0.090, -0.012)):
        leaf((cx + x, top - 0.050, z), (cx + x * 1.6 - 0.008, top + h, z + lean), 0.029, rng.uniform(-0.5, 0.9), "kale", kale)
    for x, z, h, lean in ((0.030, 0.020, 0.090, -0.010), (0.014, 0.038, 0.105, 0.010), (0.036, 0.046, 0.070, 0.030)):
        leaf((cx + x * 0.5, top - 0.05, z), (cx + x - 0.030, top + h * 0.75, z + lean), 0.0125, rng.uniform(-0.6, 0.6), "leek", leek)
    return b


def backpack(shell: Shell, back=0.140, depth=0.125, waist=1.035) -> Part:
    """Roll-top commuter pack. `back` is where the wearer's back (or hood) ends; the straps follow the jacket."""
    b = Part("Backpack")
    H, W = 0.400, 0.282

    def main(u, v):
        s, c = superellipse(TAU * u, 3.6)
        k = curve([0, 0.05, 0.2, 0.6, 0.85, 0.96, 1.0], [0.84, 0.95, 1.0, 0.99, 0.90, 0.80, 0.66], v)[:, None]
        d = curve([0, 0.05, 0.3, 0.7, 0.92, 1.0], [0.80, 0.94, 1.0, 0.92, 0.62, 0.40], v)[:, None]
        sagg = 0.004 * np.sin(v[:, None] * 13 + 2 * s) * np.clip(c, 0, 1)
        return np.stack([W / 2 * k * s, (waist + H * v)[:, None] * np.ones_like(u), back + depth / 2 * (1 - 0.15 * (1 - d)) + (depth / 2 * d + sagg) * c - 0.010 * (1 - d)], -1)

    def paint_main(c):
        cloth_shell(c)
        a, bb = _thread(c, 1.9, 1.9)
        c.height += (0.00007 * np.sin(a) * np.sin(bb)).astype(np.float32)
        folds(c, 70, 60, 0.0016)
        for u0 in (0.13, 0.87):
            seam(c, (c.U - u0) * c.lu, 0.0016, 0.0014)
        seam(c, (c.V - 0.10) * c.lv, along=c.U * c.lu)
        seam(c, (c.V - 0.80) * c.lv, 0.0020, 0.0018, along=c.U * c.lu)
        c.blend(1 - smooth(0.085, 0.095, c.V), (0.26, 0.255, 0.25), 0.80)
    b.add(main, 16, [0, 0.05, 0.18, 0.36, 0.56, 0.74, 0.88, 0.96, 1.0], "Backpack", "backpack", wrap=True, cap_lo=True, cap_hi=True, px=(700, 420), paint=paint_main)

    def on_pack(x0, x1, y0, y1, thick):
        v0, v1 = (y0 - waist) / H, (y1 - waist) / H

        def surf(u, v):
            vv = lerp(v0, v1, v)
            base = main(np.linspace(0, 1, 721), vv)
            out = np.empty((len(v), len(u), 3))
            half = np.r_[540:721, 0:181]
            for j in range(len(v)):
                xs = base[j, half, 0]
                for k in range(3):
                    out[j, :, k] = np.interp(lerp(x0, x1, u), xs, base[j, half, k])
            e = np.minimum(np.minimum(u, 1 - u)[None], np.minimum(v, 1 - v)[:, None])
            out[..., 2] += lerp(-0.003, thick, smooth(0, 0.14, e) ** 0.5)
            return out
        return surf

    def paint_pocket(c):
        cloth_shell(c)
        folds(c, 50, 40, 0.0012)
        zipper_line = np.exp(-(((c.V - 0.80) * c.lv) / 0.0036) ** 4)
        teeth = np.sin(TAU * c.U * c.lu / 0.0026)
        c.height += (zipper_line * (-0.0007 + 0.0005 * teeth)).astype(np.float32)
        c.blend(zipper_line, (0.15, 0.15, 0.16), 0.5)
        seam(c, (np.minimum(c.U, 1 - c.U) - 0.09) * c.lu)
        x, y = (c.U - 0.5) * c.lu, (c.V - 0.45) * c.lv
        tab = smooth(0.0190, 0.0182, np.abs(x)) * smooth(0.0120, 0.0112, np.abs(y))
        c.height += (0.0012 * tab).astype(np.float32)
        c.blend(tab, (0.46, 0.29, 0.15), 0.5)
        c.blend(tab * (np.abs(np.hypot(x, y) - 0.0070) < 0.0009), (0.22, 0.12, 0.06))
    edge = [0, 0.07, 0.5, 0.93, 1]
    b.add(on_pack(-0.100, 0.100, waist + 0.040, waist + 0.190, 0.024), edge, edge, "Backpack", "backpack", face=(0, 0, 1), px=(300, 220), paint=paint_pocket)
    for s in (-1, 1):                                                        # lash straps with buckles over the roll-top
        b.add(on_pack(s * 0.072 - 0.011, s * 0.072 + 0.011, waist + 0.200, waist + 0.385, 0.0040), [0, 0.5, 1], [0, 0.1, 0.5, 0.9, 1], "Trim", "backpack", face=(0, 0, 1),
              px=(40, 200), key="lash", paint=webbing())
        b.add(box_surface((s * 0.072, waist + 0.275, back + depth * 0.966), (0.030, 0.034, 0.010), 5), 8, [0, 0.15, 0.85, 1], "Trim", "backpack", wrap=True, cap_lo=True,
              cap_hi=True, px=(60, 60), key="buckle", paint=plain((0.10, 0.10, 0.11), 0.42))
    b.add(grid_tube([(-0.030, waist + H - 0.010, back + 0.035), (-0.024, waist + H + 0.024, back + 0.030), (0.024, waist + H + 0.024, back + 0.030), (0.030, waist + H - 0.010, back + 0.035)],
                    0.0065, 0.0035, ref=(0, 0, 1)), 4, 6, "Trim", "backpack", wrap=True, px=(30, 90), paint=webbing())
    keys = [(170, 1.270), (148, 1.345), (126, 1.395), (96, 1.424), (62, 1.412), (44, 1.360), (42, 1.270), (52, 1.180), (78, 1.110), (112, 1.085)]

    def paint_strap(c):
        webbing((0.17, 0.172, 0.18))(c)
        folds(c, 40, 30, 0.0008)
        for w in (0.10, 0.40):
            seam(c, (np.minimum(c.U, 1 - c.U) - w) * c.lu, 0.0008, 0.0005)
    sh = strap_path(shell, keys, 0.046, 0.011, 0.0075)
    b.add(sh, [0, 0.14, 0.36, 0.5, 0.64, 0.86, 1.0], 12, "Trim", "torso", wrap=True, px=(150, 560), key="strap", paint=paint_strap, mirror=True)
    chest = strap_path(shell, [(-43, 1.300), (0, 1.298), (43, 1.300)], 0.018, 0.004, 0.0150)
    b.add(chest, 4, 4, "Trim", "torso", wrap=True, px=(40, 160), key="sternum", paint=webbing())
    return b


# =====================================================================================================================
# 11. PUTTING A CITIZEN TOGETHER
# =====================================================================================================================

ATLAS_SIZE: Dict[str, int] = {"Skin": 2048, "Jacket": 2048, "Pants": 2048, "Hair": 1024, "Beanie": 1024, "Shoes": 1024, "Backpack": 1024, "Umbrella": 1024, "Trim": 1024,
              "Sole": 512, "PhoneBody": 256, "CoffeeCupMat": 512, "GroceryMat": 1024}
# normal strength, roughness where there is no ORM map, clearcoat, double sided
FINISH = {"Eye": dict(rough=0.04, coat=1.0, coat_rough=0.04), "PhoneScreen": dict(rough=0.10, glow=1.8), "GlassLens": dict(rough=0.04, alpha=0.22)}


@dataclass
class CitizenSpec:
    key: str
    out: Path
    prefix: str                                 # of texture names
    height: float                               # metres, reached by scaling the Armature node
    budget: int
    face: Face
    build: Callable[["CitizenSpec", Head], List[Part]] = None
    parts: Tuple[str, ...] = ()                 # mesh nodes this archetype must have
    seed: int = 1
    atlas: Dict[str, int] = field(default_factory=dict)          # texture sizes that differ from ATLAS_SIZE

    @property
    def scale(self) -> float:
        return self.height / BASE_HEIGHT


@dataclass
class Build:
    spec: CitizenSpec
    parts: List[Part]
    textures: Dict[str, Dict[str, np.ndarray]]
    seconds: float = 0.0
    stats: dict = field(default_factory=dict)


def assemble(spec: CitizenSpec, bake: bool = True, tex_scale: float = 1.0) -> Build:
    t0 = time.time()
    head = Head(spec.face)
    parts = spec.build(spec, head)
    atlases = {m: Atlas(m, max(64, int(n * tex_scale))) for m, n in {**ATLAS_SIZE, **spec.atlas}.items()}
    for part in parts:
        for p in part.patches:
            Part.sample(p)
            if p.uv is None:
                atlases[p.mat].register(p)
    atlases = {m: a for m, a in atlases.items() if a.want}
    for a in atlases.values():
        a.pack()
    for part in parts:
        part.assemble(atlases)
    # Stand on the ground to the last digit: the deepest tread vertex defines zero
    low = min(float(p.verts[:, 1].min()) for p in parts if p.name == "CitizenBody")
    assert abs(low) < 0.004, f"{spec.key}: soles are {low:.4f} m off the ground"
    for part in parts:
        if part.name == "CitizenBody":
            foot = part.verts[:, 1] < 0.02
            part.verts[foot, 1] = np.maximum(part.verts[foot, 1] - low * (1 - part.verts[foot, 1] / 0.02), 0.0)
    textures = {}
    if bake:
        for i, (m, a) in enumerate(sorted(atlases.items())):
            maps = a.bake(spec.seed * 100 + i)
            maps["orm"] = maps["orm"].reshape(a.size // 2, 2, a.size // 2, 2, 3).mean(axis=(1, 3)) if a.size >= 512 else maps["orm"]
            textures[m] = maps
        textures["Eye"] = {"albedo": eye_texture(spec.seed)}
        textures["PhoneScreen"] = {"albedo": phone_texture()}
    return Build(spec, parts, textures, time.time() - t0)


# --- the v15 citizen: open rain jacket over a tee, jeans & sneakers ----------------------------------------------------------

def under_shirt(part: Part, rings, paint, phi=62.0, rows=9, neck=True, top_w=0.0610, tag="torso", y0=0.93) -> Shell:
    """The visible front of a shirt inside an open jacket, and its ribbed neckline."""
    sh = Shell(rings)
    v0 = sh.v_of(y0)
    part.add(lambda u, v: sh.at(lerp(-phi, phi, u)[None], lerp(v0, 1, v)[:, None]), 10, rows, "Trim", tag, face=(0, 0, -1), px=(330, 460), paint=paint)
    if neck:
        def rib(u, v):
            a = TAU * v
            r = np.array([0.0042 * math.cos(t) for t in TAU * u]), np.array([0.0085 * math.sin(t) for t in TAU * u])
            P = sh.at(360 * v, 0.985)
            n = normed((P - [0, 0, 0.012]) * [1, 0, 1])
            return P[:, None] + n[:, None] * r[0][None, :, None] + np.array([0, 1.0, 0]) * r[1][None, :, None] + 0 * a[:, None, None]
        part.add(rib, 5, 20, "Trim", tag, wrap=True, px=(40, 300), paint=lambda c: (paint(c), knit(c, 2.2, 0.0005)))
    return sh


def collar(part: Part, shell: Shell, cloth, stand=0.036, fall=0.052, spread=36.0, phi0=24.0, out=0.010, mat="Jacket", y=None, droop=0.018, key="") -> None:
    """Shirt-style collar: up around the neck, folded over and down onto the jacket."""
    v_top = 1.0 if y is None else shell.v_of(y)

    def surf(u, v):
        phi = lerp(phi0, 360 - phi0, u)
        base = shell.at(phi, v_top)
        n = normed((base - [0, 0, 0.012]) * [1, 0, 1])
        front = np.exp(-(np.minimum(phi, 360 - phi) / spread) ** 2)
        h = np.interp(v, [0, 0.38, 0.50, 1.0], [-0.010, stand, stand + 0.001, stand - fall])[:, None] * np.ones_like(u)
        w = np.interp(v, [0, 0.38, 0.50, 0.62, 1.0], [0.0, -0.001, 0.006, out, out + 0.016])[:, None] * np.ones_like(u)
        if fall < 0.035:                                               # a stand collar folds inwards instead
            h = np.interp(v, [0, 0.38, 0.50, 0.62, 1.0], [-0.010, stand, stand + 0.0015, stand, stand - 0.016])[:, None] * np.ones_like(u)
            w = np.interp(v, [0, 0.38, 0.50, 0.62, 1.0], [0.0, out * 0.4, out * 0.4 - 0.003, out * 0.4 - 0.006, -0.008])[:, None] * np.ones_like(u)
        drop = front * (droop * smooth(0.4, 1, v)[:, None] + 0.010)
        w = w + front * 0.010 * smooth(0.5, 1, v)[:, None]
        P = base[None] + n[None] * w[..., None]
        P[..., 1] += h - drop
        return P

    def paint(c):
        cloth(c)
        edge = np.minimum(np.minimum(c.U, 1 - c.U) * c.lu, (1 - c.V) * c.lv)
        seam(c, edge - 0.006, along=c.U * c.lu + c.V * c.lv, offset=0.0015)
        folds(c, 50, 30, 0.0008)
    part.add(surf, 18, [0, 0.38, 0.50, 0.62, 0.82, 1.0], mat, "torso", face="axis", px=(460, 120), key=key or f"collar{mat}", paint=paint)


def draped_hood(part: Part, cloth, size=1.0, y=1.464, back=0.100, seam_mid=True) -> None:
    """A hood lying on the shoulders: a soft roll around the neck that widens & hangs down behind."""
    def surf(u, v):
        phi = lerp(46, 314, v)
        a = np.radians(phi)
        rear = smooth(0.1, -1.0, np.cos(a))
        C = np.stack([0.0860 * np.sin(a) * (1 + 0.10 * rear), y - 0.030 * (1 - rear) - 0.004 * rear, 0.012 - (0.074 + (back - 0.074) * rear) * np.cos(a)], -1)
        ends = np.clip(np.minimum(v, 1 - v) / 0.10, 0, 1) ** 0.5
        ra = lerp(0.013, 0.036 * size, rear) * ends + 0.001
        rb = lerp(0.016, 0.050 * size, rear) * ends + 0.001
        t = normed(np.gradient(C, axis=0)) if len(v) > 2 else normed(np.broadcast_to(C[-1] - C[0], C.shape))
        outw = normed(np.stack([np.sin(a), 0 * a, -np.cos(a)], -1))
        up = np.array([0, 1.0, 0])
        b = TAU * u + np.pi
        cb, sb = np.cos(b)[None], np.sin(b)[None]
        sag = rear[:, None] * np.clip(-sb, 0, 1) ** 1.5
        crease = 0.10 * np.sin(3 * b + 2 * v * np.pi * 2)[None] if np.ndim(v) == 0 else 0.07 * np.sin(3 * b[None] + 9 * v[:, None])
        R1 = ra[:, None] * (1 + crease)
        P = C[:, None] + outw[:, None] * (R1 * cb)[..., None] + up * (rb[:, None] * sb * (1 + 0.55 * sag) * (1 + crease))[..., None]
        P = P + outw[:, None] * (-0.010 * sag * size)[..., None]
        point = np.exp(-((phi - 180) / 34) ** 2)[:, None] * sag
        P[..., 1] -= 0.020 * size * point
        return P + 0 * t[:, None]

    def paint(c):
        cloth(c)
        folds(c, 60, 46, 0.0030)
        if seam_mid:
            seam(c, (c.V - 0.5) * c.sv, along=c.U * c.lu)
        seam(c, (c.U - 0.30) * c.su)
    part.add(surf, 10, 14, "Jacket", "torso", wrap=True, px=(330, 480), key="hood", paint=paint, cap_lo=True, cap_hi=True)


def pad_grid(n=1):
    return np.concatenate([[0, 0.09], np.linspace(0.09, 0.91, n + 2)[1:-1], [0.91, 1.0]])


def front_zip(part: Part, shell: Shell, gap_deg, v0=0.01, v1=0.97, width=3.2, mirror=True) -> None:
    def surf(u, v):
        vv = lerp(v0, v1, v)
        g = gap_deg(vv)[:, None]
        return shell.at(g - width * 0.55 + width * u[None], vv[:, None], -0.0015 + 0.0015 * np.sin(np.pi * u)[None])
    part.add(surf, 2, 9, "Trim", "torso", face=(0, 0, -1), px=(50, 420), key="zip", paint=zipper, mirror=mirror)


def paint_jacket(shell: Shell, cloth, extra=None):
    def paint(c):
        cloth(c)
        y = shell.R[0, 0] + 0 * c.V
        y = c.P[..., 1]
        folds(c, 95, 55, 0.0022, smooth(0.0, 0.10, c.V) * (1 - 0.5 * smooth(1.30, 1.40, y)))
        folds(c, 46, 120, 0.0012, smooth(1.02, 0.90, y))
        seam(c, (c.V - 0.040) * c.lv, along=c.U * c.lu)                                     # hem
        for u0 in (0.25, 0.75):
            seam(c, (c.U - u0) * c.su * (y < 1.33) + (y >= 1.33) * 1.0)
        seam(c, (y - 1.335 + 0.012 * np.cos(TAU * c.U * 2)) * 1.0, along=c.U * c.lu)            # yoke
        edge = (np.minimum(c.U, 1 - c.U) - 0.052) * c.lu
        seam(c, edge)
        if extra:
            extra(c)
    return paint


_JACKET_RINGS = [  # y, half width, front, back, exponent, how far the front hangs lower
    (0.842, 0.1870, 0.130, 0.150, 2.35, 0), (0.868, 0.1870, 0.131, 0.150, 2.35, 0), (0.915, 0.1830, 0.128, 0.144, 2.3, 0), (0.975, 0.1740, 0.123, 0.130, 2.25, 0),
    (1.045, 0.1660, 0.121, 0.117, 2.25, 0), (1.120, 0.1710, 0.126, 0.120, 2.25, 0), (1.200, 0.1805, 0.131, 0.126, 2.3, 0), (1.275, 0.1870, 0.130, 0.129, 2.35, 0),
    (1.338, 0.1860, 0.119, 0.127, 2.35, 0.002), (1.388, 0.1770, 0.101, 0.117, 2.3, 0.005), (1.422, 0.1500, 0.083, 0.105, 2.2, 0.011),
    (1.450, 0.1060, 0.070, 0.094, 2.1, 0.019), (1.472, 0.0780, 0.061, 0.087, 2.0, 0.026)]


def scaled_rings(rings, w=1.0, d=1.0, inset=0.0, above=None):
    R = np.array(rings, float)
    k = np.ones(len(R)) if above is None else above(R[:, 0])
    R[:, 1] = R[:, 1] * w * k - inset
    R[:, 2] = R[:, 2] * d - inset
    R[:, 3] = R[:, 3] * d - inset
    return R


_SHIRT_TOP = [(1.414, 0.126, 0.072, 0.096, 2.15, 0.010), (1.444, 0.0890, 0.0585, 0.0860, 2.05, 0.016), (1.463, 0.0620, 0.0495, 0.0790, 2.0, 0.021)]


def shirt_rings(rings, inset=0.012):
    R = scaled_rings(rings, inset=inset)
    return np.concatenate([R[(R[:, 0] < 1.39)], np.array(_SHIRT_TOP)])


def build_v15(spec: CitizenSpec, head: Head) -> List[Part]:
    b = Part("CitizenBody")
    add_head(b, head)
    add_hands(b)
    sh = Shell(_JACKET_RINGS)
    gap = lambda v: curve([0, 0.12, 0.45, 0.72, 0.90, 1.0], [27, 24, 17, 19, 30, 36], v)
    vs = np.array([0.0, 0.045] + [sh.v_of(y) for y in (0.915, 0.975, 1.045, 1.120, 1.200, 1.275, 1.338, 1.388, 1.422, 1.450)] + [1.0])
    us = np.concatenate([[0, 0.030], np.linspace(0.030, 0.970, 25)[1:-1], [0.970, 1.0]])
    b.add(open_front(sh, gap), us, vs, "Jacket", "torso", face="axis", px=(1060, 640), paint=paint_jacket(sh, cloth_shell))

    def lining(u, v):                                                      # inside of the open fronts & the hem
        vv = lerp(0.0, 1.0, v)
        g = gap(vv)[:, None]
        return sh.at(g + 0.5 + 26 * u[None], vv[:, None], -0.0085)
    b.add(lining, 2, 8, "Trim", "torso", face=(0, 0, 1), px=(90, 300), key="lining", paint=plain((0.16, 0.165, 0.18), 0.6, 0, 0.0001), mirror=True)
    tee = lambda c: (cloth_jersey(c, (0.83, 0.82, 0.79)), folds(c, 60, 80, 0.0015))
    under_shirt(b, shirt_rings(_JACKET_RINGS), tee, y0=0.90)
    collar(b, sh, cloth_shell, stand=0.030, fall=0.060, phi0=33, spread=40)
    draped_hood(b, cloth_shell, 0.95)
    front_zip(b, sh, gap)

    def flap_paint(c):
        cloth_shell(c)
        e = np.minimum(np.minimum(c.U, 1 - c.U) * c.lu, c.V * c.lv)
        seam(c, e - 0.008, along=c.U * c.lu + c.V * c.lv, offset=0.0016)
        snap = np.hypot((c.U - 0.5) * c.lu, (c.V - 0.22) * c.lv)
        c.height += (0.0011 * smooth(0.0068, 0.0058, snap)).astype(np.float32)
        c.blend(smooth(0.0068, 0.0060, snap), (0.42, 0.42, 0.42), 0.35, 0.7)
    pg = pad_grid()
    b.add(on_shell(sh, 34, 68, 0.925, 1.000, 0.0065), pg, pg, "Jacket", "torso", face=(0.5, 0, -1), px=(130, 90), key="flap", paint=flap_paint, mirror=True)
    b.add(on_shell(sh, -56, -31, 1.185, 1.300, 0.0060), pg, pg, "Jacket", "torso", face=(-0.4, 0, -1), px=(110, 130), key="chest", paint=flap_paint)
    for s in (-1, 1):                                                      # drawcords of the hood
        b.add(strap_path(sh, [(s * 36, 1.408), (s * 31, 1.365), (s * 28, 1.325), (s * 29, 1.285)], 0.0042, 0.0042, 0.0060), 4, 5, "Trim", "torso", wrap=True, px=(20, 200),
              key="cord", paint=webbing((0.74, 0.73, 0.70)))
    sleeve(b, cloth_shell)
    trousers(b, cloth_denim)
    footwear(b, "sneaker")
    return [b, hair_short(head), hair_long(head, back=0.156), hair_bun(head), hair_curly(head), beanie(head), cap(head), glasses(head), beard(head),
            backpack(sh, back=0.142), smartphone(), umbrella(), coffee_cup(), grocery_bag()]


V15_PARTS = ("CitizenBody", "Hair_Short", "Hair_Long", "Hair_Bun", "Hair_Curly", "Beanie", "Cap", "Glasses", "Beard", "Backpack", "Smartphone", "Umbrella",
             "CoffeeCup", "GroceryBag")
V15 = CitizenSpec("v15_citizen", OUT_GLB, "v15_citizen", 1.740, 16_500, Face(), build_v15, V15_PARTS, seed=15)


# =====================================================================================================================
# 12. CHECKS THAT NEED NO BLENDER
# =====================================================================================================================

TINTED = ("Jacket", "Pants", "Skin", "Hair", "Beanie", "Shoes", "Backpack", "Umbrella")


def validate_build(b: Build) -> dict:
    """Every contract of this asset, on the very arrays that are exported. Raises AssertionError, returns the numbers."""
    spec, names = b.spec, [p.name for p in b.parts]
    assert sorted(names) == sorted(spec.parts), f"{spec.key}: parts {names} != {spec.parts}"
    used_bones, slots, tris = set(), set(), {}
    for p in b.parts:
        V, T, W = p.verts, p.tris, p.weights
        assert np.isfinite(V).all() and np.isfinite(p.normals).all() and np.isfinite(p.uvs).all(), f"{p.name}: not finite"
        assert T.min() >= 0 and T.max() < len(V) and len(np.unique(T)) == len(V), f"{p.name}: loose or missing vertices"
        area = 0.5 * np.linalg.norm(np.cross(V[T[:, 1]] - V[T[:, 0]], V[T[:, 2]] - V[T[:, 0]]), axis=1)
        bad = int((area < 1e-9).sum())
        assert bad == 0, f"{p.name}: {bad} degenerate faces, smallest {area.min():.2e} m2"
        assert np.allclose(W.sum(axis=1), 1, atol=1e-9) and (W >= 0).all() and ((W > 0).sum(axis=1) <= 4).all(), f"{p.name}: bad weights"
        assert p.uvs.min() > -1e-6 and p.uvs.max() < 1 + 1e-6, f"{p.name}: UVs leave the texture"
        used_bones |= {BONES[i] for i in np.where(W.max(axis=0) > 0)[0]}
        slots |= set(p.mats)
        tris[p.name] = len(T)
        if p.name in HAND_CONTRACT:
            assert (W[:, BI[HAND_CONTRACT[p.name]]] == 1).all(), f"{p.name} must be rigid on {HAND_CONTRACT[p.name]}"
    assert slots <= set(MATERIAL_SLOTS), f"unknown material slots {slots - set(MATERIAL_SLOTS)}"
    total = sum(tris.values())
    assert total <= spec.budget, f"{spec.key}: {total} triangles, budget {spec.budget}"
    body = next(p for p in b.parts if p.name == "CitizenBody")
    low, skin = float(body.verts[:, 1].min()), body.verts[np.unique(body.tris[[body.mats[m] == "Skin" for m in body.mat_idx]])]
    top = float(skin[:, 1].max()) * spec.scale
    assert abs(low) < 1e-9, f"{spec.key}: min_y {low}"
    assert abs(top - spec.height) < 0.002, f"{spec.key}: crown at {top:.4f} m, wanted {spec.height}"
    assert used_bones == set(BONES), f"{spec.key}: bones without a vertex: {set(BONES) - used_bones}"
    assert min(float(p.verts[:, 1].min()) for p in b.parts) > -1e-9, f"{spec.key}: something hangs below the ground"
    # the pole of the umbrella & the cup's axis lie along local -Z of their hands
    um = next(p for p in b.parts if p.name == "Umbrella").verts - JOINTS["Hand_R"]
    mid = 0.5 * (um.min(axis=0) + um.max(axis=0))
    assert int(np.abs(mid).argmax()) == 2 and mid[2] < -0.3, f"umbrella centre {mid} is not along Hand_R -Z"
    textures = {}
    for slot, maps in b.textures.items():
        for kind, img in maps.items():
            assert np.isfinite(img).all(), f"{slot} {kind}: not finite"
            mx, mean = int(round(float(img.max()) * 255)), float(img.mean())
            # black rubber may be dark; whatever gets tinted, and every data map, may not
            floor = 200 if slot in TINTED or kind != "albedo" else 24
            assert mx >= floor and mean > 0.04, f"{slot} {kind}: too dark (max {mx}, mean {mean:.3f})"
            textures[f"{slot}_{kind}"] = (img.shape[1], mx, mean)
        if slot in TINTED:
            a = maps["albedo"]
            assert float(a.mean()) > 0.55, f"{slot}: albedo {a.mean():.2f} would turn muddy when tinted"
    if b.textures:
        assert textures["Skin_albedo"][0] == textures["Skin_normal"][0] == 2048, "skin must be 2048 px"
        assert slots - {"GlassLens"} <= set(b.textures), f"no textures for {slots - set(b.textures)}"
    b.stats = dict(key=spec.key, file=spec.out.name, height=top, min_y=low, total=total, tris=tris, bones=len(used_bones), slots=sorted(slots), textures=textures,
                   verts=sum(len(p.verts) for p in b.parts), head=head_tris(body))
    return b.stats


def head_tris(body: Part) -> int:
    """Skin, eye & lash triangles above the jaw line's lowest row."""
    c = body.verts[body.tris]
    slot = np.array([body.mats[m] in ("Skin", "Eye", "Hair") for m in body.mat_idx])
    return int((slot & (c[..., 1].mean(axis=1) > CHIN_Y - 0.008) & (np.abs(c[..., 0]).max(axis=1) < 0.13)).sum())


def print_stats(rows: Sequence[dict]) -> None:
    print("\n" + "=" * 126)
    print(f"{'GLB':34s} {'height':>7s} {'min_y':>7s} {'bones':>6s} {'body':>6s} {'(head)':>7s} {'props':>6s} {'total':>7s} {'verts':>7s} {'nodes':>6s} {'slots':>6s}  textures")
    print("-" * 126)
    for s in rows:
        body = s["tris"]["CitizenBody"]
        big = sum(1 for k, v in s["textures"].items() if v[0] >= 2048)
        print(f"{s['file']:34s} {s['height']:6.3f}m {s['min_y']:7.3f} {s['bones']:3d}/19 {body:6d} {s['head']:7d} {s['total'] - body:6d} {s['total']:7d} {s['verts']:7d} "
              f"{len(s['tris']):6d} {len(s['slots']):6d}  {len(s['textures'])} maps, {big} at 2048 px, darkest max {min((v[1] for v in s['textures'].values()), default=0)}")
    print("=" * 126)


# =====================================================================================================================
# 13. BLENDER: MATERIALS, ARMATURE, EXPORT
# =====================================================================================================================

def g2b(p) -> "Vector":
    """Godot (+Y up, -Z forward) to Blender (+Z up)."""
    return Vector((float(p[0]), -float(p[2]), float(p[1])))


def packed_image(name: str, rgb: np.ndarray, tmp: Path, is_data: bool):
    """Blender 5.3 may pack a black PNG when a generated image is packed right away, so: save, drop, load from disk, check, pack."""
    tmp.mkdir(parents=True, exist_ok=True)
    h, w, _ = rgb.shape
    raw = bpy.data.images.new(name + "_raw", width=w, height=h, alpha=False)
    if is_data:
        raw.colorspace_settings.name = "Non-Color"
    px = np.ones((h, w, 4), np.float32)
    px[..., :3] = np.clip(rgb, 0, 1)                                    # row 0 is v = 0, as in Blender
    raw.pixels.foreach_set(px.ravel())
    raw.update()
    path = tmp / f"{name}.png"
    raw.filepath_raw = str(path)
    raw.file_format = "PNG"
    raw.save()
    bpy.data.images.remove(raw)
    img = bpy.data.images.load(str(path), check_existing=False)
    img.name = name
    if is_data:
        img.colorspace_settings.name = "Non-Color"
    buf = np.empty(len(img.pixels), np.float32)
    img.pixels.foreach_get(buf)
    mx = int(round(float(buf.reshape(-1, img.channels)[:, :3].max()) * 255))
    want = int(round(float(np.clip(rgb, 0, 1).max()) * 255))
    assert abs(mx - want) <= 2, f"{name}: reloaded PNG has max {mx}, painted {want}"
    img.pack()
    return img


def make_materials(b: Build, tmp: Path) -> dict:
    occlusion = bpy.data.node_groups.new("glTF Material Output", "ShaderNodeTree")       # the exporter reads occlusion from here
    occlusion.interface.new_socket("Occlusion", in_out="INPUT", socket_type="NodeSocketFloat")
    mats = {}
    for slot in sorted({m for p in b.parts for m in p.mats}):
        maps, fin = b.textures.get(slot, {}), FINISH.get(slot, {})
        m = bpy.data.materials.new(slot)
        m.use_nodes = True
        m.use_backface_culling = True                                   # thin things have a modelled back
        nt = m.node_tree
        nt.nodes.clear()
        out, bsdf = nt.nodes.new("ShaderNodeOutputMaterial"), nt.nodes.new("ShaderNodeBsdfPrincipled")
        nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
        bsdf.inputs["Roughness"].default_value = fin.get("rough", 0.7)
        bsdf.inputs["Metallic"].default_value = 0.0

        def image(kind):
            node = nt.nodes.new("ShaderNodeTexImage")
            node.image = packed_image(f"{b.spec.prefix}_{slot.lower()}_{kind}", maps[kind], tmp, kind != "albedo")
            return node
        if "albedo" in maps:
            albedo = image("albedo")
            nt.links.new(albedo.outputs["Color"], bsdf.inputs["Base Color"])
            if "glow" in fin:
                nt.links.new(albedo.outputs["Color"], bsdf.inputs["Emission Color"])
                bsdf.inputs["Emission Strength"].default_value = fin["glow"]
        if "normal" in maps:
            nm = nt.nodes.new("ShaderNodeNormalMap")
            nt.links.new(image("normal").outputs["Color"], nm.inputs["Color"])
            nt.links.new(nm.outputs["Normal"], bsdf.inputs["Normal"])
        if "orm" in maps:
            sep = nt.nodes.new("ShaderNodeSeparateColor")
            nt.links.new(image("orm").outputs["Color"], sep.inputs["Color"])
            nt.links.new(sep.outputs["Green"], bsdf.inputs["Roughness"])
            nt.links.new(sep.outputs["Blue"], bsdf.inputs["Metallic"])
            group = nt.nodes.new("ShaderNodeGroup")
            group.node_tree = occlusion
            nt.links.new(sep.outputs["Red"], group.inputs["Occlusion"])
        if "coat" in fin:
            bsdf.inputs["Coat Weight"].default_value = fin["coat"]
            bsdf.inputs["Coat Roughness"].default_value = fin["coat_rough"]
        if "alpha" in fin:
            bsdf.inputs["Base Color"].default_value = (0.90, 0.94, 0.95, 1.0)
            bsdf.inputs["Alpha"].default_value = fin["alpha"]
        mats[slot] = m
    return mats


def make_armature(scale: float):
    """19 bones, each along Blender +Z with its Z axis towards -Y: in glTF & Godot that is Basis.IDENTITY at rest."""
    data = bpy.data.armatures.new("CitizenArmature")
    obj = bpy.data.objects.new("Armature", data)
    bpy.context.scene.collection.objects.link(obj)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.mode_set(mode="EDIT")
    made = {}
    for b in BONE_LIST:
        eb = data.edit_bones.new(b["name"])
        eb.head = g2b(JOINTS[b["name"]])
        eb.tail = eb.head + Vector((0.0, 0.0, 0.095))
        eb.align_roll(Vector((0.0, -1.0, 0.0)))
        eb.use_connect = False
        if b["parent"] is not None:
            eb.parent = made[b["parent"]]
        made[b["name"]] = eb
    for name, eb in made.items():
        m = eb.matrix.to_3x3()
        for k, want in enumerate(((1, 0, 0), (0, 0, 1), (0, -1, 0))):
            assert (m.col[k] - Vector(want)).length < 1e-4, f"{name}: axis {k} is {m.col[k]}"
    bpy.ops.object.mode_set(mode="OBJECT")
    obj.scale = (scale, scale, scale)                                   # height of this person; joint offsets stay those of the clips
    bpy.context.view_layer.update()
    return obj


def make_object(part: Part, mats: dict, arm):
    me = bpy.data.meshes.new(part.name + "_Mesh")
    co = np.stack([part.verts[:, 0], -part.verts[:, 2], part.verts[:, 1]], -1)
    me.from_pydata(co.tolist(), [], part.tris.tolist())
    for slot in part.mats:
        me.materials.append(mats[slot])
    me.polygons.foreach_set("material_index", part.mat_idx.astype(np.int32))
    me.polygons.foreach_set("use_smooth", np.ones(len(part.tris), bool))
    me.uv_layers.new(name="UVMap").data.foreach_set("uv", part.uvs.astype(np.float32).ravel())
    me.update()
    assert len(me.polygons) == len(part.tris), f"{part.name}: Blender dropped faces"
    obj = bpy.data.objects.new(part.name, me)
    bpy.context.scene.collection.objects.link(obj)
    obj.parent = arm
    mod = obj.modifiers.new("Armature", "ARMATURE")
    mod.object = arm
    mod.use_vertex_groups = True
    for i, bone in enumerate(BONES):
        group = obj.vertex_groups.new(name=bone)
        w = np.round(part.weights[:, i], 5)
        for value in np.unique(w[w > 0]):
            group.add(np.where(w == value)[0].tolist(), float(value), "REPLACE")
    return obj


def export_citizen(b: Build, render: Optional[str] = None) -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    tmp = Path(f"/tmp/p2b_{b.spec.key}_tex")
    shutil.rmtree(tmp, ignore_errors=True)
    try:
        mats = make_materials(b, tmp)
        arm = make_armature(b.spec.scale)
        objects = {p.name: make_object(p, mats, arm) for p in b.parts}
        b.spec.out.parent.mkdir(parents=True, exist_ok=True)
        bpy.ops.object.select_all(action="SELECT")
        bpy.ops.export_scene.gltf(
            filepath=str(b.spec.out), export_format="GLB", use_selection=True, export_yup=True, export_apply=False, export_skins=True,
            export_all_influences=False, export_def_bones=False, export_animations=False, export_materials="EXPORT", export_texcoords=True,
            export_normals=True, export_tangents=False, export_image_format="AUTO")
        verify_glb(b)
        if render:
            render_sheet(b, objects, mats, arm, render)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# --- the exported file, read back byte by byte --------------------------------------------------------------------------

_COMPONENT = {5120: np.int8, 5121: np.uint8, 5122: np.int16, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
_WIDTH = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}


def read_glb(path: Path):
    raw = path.read_bytes()
    magic, _, _ = struct.unpack_from("<III", raw, 0)
    assert magic == 0x46546C67, f"{path} is not a GLB"
    n = struct.unpack_from("<I", raw, 12)[0]
    gltf, data = json.loads(raw[20:20 + n]), raw[28 + n:]

    def accessor(i):
        a = gltf["accessors"][i]
        v = gltf["bufferViews"][a["bufferView"]]
        dt, w = np.dtype(_COMPONENT[a["componentType"]]), _WIDTH[a["type"]]
        at, step = v.get("byteOffset", 0) + a.get("byteOffset", 0), v.get("byteStride", 0) or dt.itemsize * w
        if step == dt.itemsize * w:
            out = np.frombuffer(data, dt, a["count"] * w, at).reshape(a["count"], w)
        else:
            out = np.stack([np.frombuffer(data, dt, w, at + k * step) for k in range(a["count"])])
        if a.get("normalized"):
            out = out.astype(np.float64) / np.iinfo(dt).max
        return out
    return gltf, data, accessor, len(raw)


def verify_glb(b: Build, check_images: bool = True) -> None:
    spec = b.spec
    gltf, data, accessor, size = read_glb(spec.out)
    nodes = gltf["nodes"]
    parent = {c: i for i, n in enumerate(nodes) for c in n.get("children", [])}
    joints = gltf["skins"][0]["joints"]
    names = [nodes[j]["name"] for j in joints]
    assert sorted(names) == sorted(BONES), f"bones {names}"
    for j in joints:
        n = nodes[j]
        want = next(q for q in BONE_LIST if q["name"] == n["name"])
        assert np.allclose(n.get("translation", [0, 0, 0]), want["rest_pos"], atol=1e-4), f"{n['name']} rests at {n.get('translation')}"
        r = np.array(n.get("rotation", [0, 0, 0, 1.0]))
        assert abs(abs(r[3]) - 1) < 1e-5, f"{n['name']} rest rotation {r} is not the identity"
        assert np.allclose(n.get("scale", [1, 1, 1]), 1, atol=1e-5), f"{n['name']} is scaled"
        assert want["parent"] is None or nodes[parent[j]]["name"] == want["parent"], f"{n['name']} has the wrong parent"

    def world(i):
        n = nodes[i]
        M = np.eye(4)
        M[:3, :3] = quat_matrix(n.get("rotation", [0, 0, 0, 1.0])) * np.array(n.get("scale", [1, 1, 1.0]))
        M[:3, 3] = n.get("translation", [0, 0, 0])
        return (world(parent[i]) if i in parent else np.eye(4)) @ M
    meshes = {n["name"]: n for n in nodes if "mesh" in n}
    assert set(spec.parts) <= set(meshes), f"missing nodes {set(spec.parts) - set(meshes)}"
    total, low, high = 0, 9.0, -9.0
    for name, n in meshes.items():
        skin = gltf["skins"][n["skin"]]
        ibm = accessor(skin["inverseBindMatrices"]).reshape(-1, 4, 4).transpose(0, 2, 1).astype(np.float64)
        bind = np.stack([world(j) for j in skin["joints"]]) @ ibm
        for prim in gltf["meshes"][n["mesh"]]["primitives"]:
            at, idx = prim["attributes"], accessor(prim["indices"]).reshape(-1, 3)
            P, J, W = accessor(at["POSITION"]).astype(np.float64), accessor(at["JOINTS_0"]), accessor(at["WEIGHTS_0"]).astype(np.float64)
            assert "JOINTS_1" not in at, f"{name}: more than 4 influences"
            M = np.einsum("ij,ijkl->ikl", W / W.sum(axis=1, keepdims=True), bind[J])
            Q = np.einsum("ikl,il->ik", M[:, :3, :3], P) + M[:, :3, 3]                  # as Godot shows it at rest
            total += len(idx)
            area = np.linalg.norm(np.cross(Q[idx[:, 1]] - Q[idx[:, 0]], Q[idx[:, 2]] - Q[idx[:, 0]]), axis=1) / 2
            assert area.min() > 1e-10, f"{name}: degenerate face in the GLB"
            slot = gltf["materials"][prim["material"]]["name"]
            if name == "CitizenBody":
                low = min(low, Q[:, 1].min())
                high = max(high, Q[:, 1].max()) if slot == "Skin" else high
            if name in HAND_CONTRACT:
                top = J[np.arange(len(J)), W.argmax(axis=1)]
                assert {nodes[skin["joints"][k]]["name"] for k in np.unique(top)} == {HAND_CONTRACT[name]}, f"{name} hangs on the wrong bone"
    assert abs(low) < 0.001 and abs(high - spec.height) < 0.003, f"{spec.key}: GLB spans {low:.4f} .. {high:.4f} m"
    assert total == b.stats["total"] and total <= spec.budget, f"GLB has {total} triangles, built {b.stats['total']}"
    have = {m["name"] for m in gltf["materials"]}
    assert have == set(b.stats["slots"]), f"material slots {have}"
    dark = []
    painted = {f"{spec.prefix}_{k.rsplit('_', 1)[0].lower()}_{k.rsplit('_', 1)[1]}": v[1] for k, v in b.stats["textures"].items()}
    if check_images:
        tmp = Path(f"/tmp/p2b_{spec.key}_verify")
        tmp.mkdir(parents=True, exist_ok=True)
        try:
            for k, im in enumerate(gltf["images"]):
                v = gltf["bufferViews"][im["bufferView"]]
                png = data[v.get("byteOffset", 0):v.get("byteOffset", 0) + v["byteLength"]]
                assert png[:8] == b"\x89PNG\r\n\x1a\n", f"image {k} is no PNG"
                (tmp / f"{k}.png").write_bytes(png)
                img = bpy.data.images.load(str(tmp / f"{k}.png"), check_existing=False)
                buf = np.empty(len(img.pixels), np.float32)
                img.pixels.foreach_get(buf)
                mx = int(round(float(buf.reshape(-1, img.channels)[:, :3].max()) * 255))
                bpy.data.images.remove(img)
                if mx < painted.get(im.get("name"), 200) - 2:
                    dark.append((im.get("name"), mx))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    assert not dark, f"dark textures in the GLB: {dark}"
    print(f"  [glb] {spec.out.name}: {size / 1e6:.1f} MB, {total} tris, 19/19 bones, {low:.4f} .. {high:.4f} m, {len(gltf.get('images', []))} textures verified")


# =====================================================================================================================
# 14. CYCLES CONTACT SHEET
# =====================================================================================================================

RENDER_TINTS = {
    "v15_citizen": dict(Jacket="1f5f4a", Pants="2b3a55", Beanie="c8552b", Shoes="53402f", Backpack="c8552b", Skin="dfae89", Hair="47291a", Umbrella="7f2432"),
    "female_coat": dict(Jacket="c19a68", Pants="2c2d33", Beanie="6b2836", Shoes="2e211a", Backpack="6b2836", Skin="e9bd9d", Hair="7a3219", Umbrella="2c7874"),
    "pnw_hiker": dict(Jacket="d4573f", Pants="a39274", Beanie="2f4a3a", Shoes="6d5038", Backpack="2f4a3a", Skin="dfae89", Hair="47291a", Umbrella="233b5c"),
    "puffer_casual": dict(Jacket="d9a520", Pants="3b3d42", Beanie="20242c", Shoes="dfe3e6", Backpack="20242c", Skin="7b4c31", Hair="15110f", Umbrella="3d4550"),
    "runner_senior": dict(Jacket="5b6b7c", Pants="20232a", Beanie="e06a3a", Shoes="c9d24a", Backpack="e06a3a", Skin="d29d76", Hair="a29e98", Umbrella="c99624"),
}


def _linear(h: str):
    c = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    return [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in c]


def render_sheet(b: Build, objects: dict, mats: dict, arm, prefix: str) -> None:
    """Macro portrait, upper body with coffee, full front & full back, tinted like living_npcs.gd does it."""
    sc, spec = bpy.context.scene, b.spec
    for slot, tint in RENDER_TINTS[spec.key].items():
        if slot not in mats:
            continue
        nt = mats[slot].node_tree
        bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
        link = bsdf.inputs["Base Color"].links[0]
        mul = nt.nodes.new("ShaderNodeVectorMath")
        mul.operation = "MULTIPLY"
        nt.links.new(link.from_socket, mul.inputs[0])
        mul.inputs[1].default_value = _linear(tint)
        nt.links.new(mul.outputs["Vector"], bsdf.inputs["Base Color"])
        if slot == "Skin":
            bsdf.inputs["Subsurface Weight"].default_value = 0.18
            bsdf.inputs["Subsurface Radius"].default_value = (1.0, 0.35, 0.20)
            bsdf.inputs["Subsurface Scale"].default_value = 0.006

    def look(obj, pos, at):
        obj.location = g2b(pos)
        obj.rotation_euler = (g2b(at) - g2b(pos)).to_track_quat("-Z", "Y").to_euler()

    def area(name, pos, at, size, power, color):
        light = bpy.data.lights.new(name, "AREA")
        light.size, light.energy, light.color = size, power, color
        obj = bpy.data.objects.new(name, light)
        sc.collection.objects.link(obj)
        look(obj, pos, at)
    area("Key", (-1.9, 2.7, -2.5), (0, 1.35, 0), 1.3, 130, (1.0, 0.95, 0.88))
    area("Fill", (2.6, 1.7, -2.0), (0, 1.2, 0), 2.4, 38, (0.78, 0.87, 1.0))
    area("Rim", (1.5, 2.5, 2.6), (0, 1.35, 0), 1.0, 120, (0.88, 0.94, 1.0))
    area("Back", (-1.8, 1.9, 2.8), (0, 1.1, 0), 1.8, 70, (1.0, 0.96, 0.90))
    world = bpy.data.worlds.new("Overcast")
    world.use_nodes = True
    bg = next(n for n in world.node_tree.nodes if n.type == "BACKGROUND")
    bg.inputs["Color"].default_value, bg.inputs["Strength"].default_value = (0.42, 0.48, 0.56, 1.0), 0.42
    sc.world = world
    floor = bpy.data.meshes.new("Floor")
    floor.from_pydata([(-6, -6, 0), (6, -6, 0), (6, 6, 0), (-6, 6, 0)], [], [(0, 1, 2, 3)])
    slab = bpy.data.materials.new("Slab")
    slab.use_nodes = True
    pb = next(n for n in slab.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    pb.inputs["Base Color"].default_value, pb.inputs["Roughness"].default_value = (0.16, 0.165, 0.175, 1.0), 0.55
    floor.materials.append(slab)
    sc.collection.objects.link(bpy.data.objects.new("Floor", floor))

    def pose(clip, frame):
        for pbone in arm.pose.bones:
            pbone.rotation_mode = "QUATERNION"
            q = CLIPS[clip]["bones"].get(pbone.name) if clip else None
            x, y, z, w = q[frame] if q else (0.0, 0.0, 0.0, 1.0)
            pbone.rotation_quaternion = Quaternion((w, x, y, z))           # bone axes are Godot's axes
            pbone.location = CLIPS[clip]["root_pos"][frame] if clip and pbone.name == "Pelvis" else (0.0, 0.0, 0.0)
        bpy.context.view_layer.update()

    cam = bpy.data.objects.new("Camera", bpy.data.cameras.new("Camera"))
    sc.collection.objects.link(cam)
    sc.camera = cam
    sc.render.engine = "CYCLES"
    sc.cycles.samples = 96
    sc.cycles.use_denoising = True
    W, H = 720, 960
    sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = W, H, 100
    sc.render.image_settings.file_format = "PNG"
    k = spec.scale
    hair = "Hair_Curly" if spec.key == "puffer_casual" else "Hair_Long" if spec.key == "female_coat" else "Hair_Short"
    extra = ["Beard"] if spec.key == "pnw_hiker" else ["Glasses"] if spec.key == "runner_senior" else []
    views = [("portrait", (0.22, 1.635, -0.98), (0.0, 1.605, 0.0), 85, None, 0, [hair] + extra),
             ("coffee", (-1.05, 1.48, -1.75), (-0.02, 1.27, -0.05), 62, "walk_coffee", 0, [hair, "CoffeeCup"] + extra),
             ("front", (-0.95, 1.15, -4.2), (0.0, 0.87, 0.0), 62, None, 0, [hair] + extra),
             ("back", (1.25, 1.25, 4.1), (0.0, 0.87, 0.0), 62, None, 0, [hair] + (["Backpack"] if "Backpack" in objects else []))]
    out = Path(prefix)
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet = np.ones((H, W * 4, 4), np.float32)
    for i, (name, pos, at, lens, clip, frame, shown) in enumerate(views):
        for n, obj in objects.items():
            obj.hide_render = n != "CitizenBody" and n not in shown
        pose(clip, frame)
        look(cam, [v * k for v in pos], [v * k for v in at])
        cam.data.lens, cam.data.clip_start = lens, 0.02
        path = f"{prefix}_{spec.key}_{name}.png"
        sc.render.filepath = path
        bpy.ops.render.render(write_still=True)
        img = bpy.data.images.load(path, check_existing=False)
        px = np.empty(len(img.pixels), np.float32)
        img.pixels.foreach_get(px)
        sheet[:, i * W:(i + 1) * W, :3] = px.reshape(H, W, img.channels)[..., :3]
        bpy.data.images.remove(img)
    img = bpy.data.images.new("sheet", W * 4, H, alpha=False)
    img.pixels.foreach_set(sheet.ravel())
    img.update()
    img.filepath_raw = f"{prefix}_{spec.key}_sheet.png"
    img.file_format = "PNG"
    img.save()
    print(f"  [render] {prefix}_{spec.key}_sheet.png")


# =====================================================================================================================
# 15. COMMAND LINE
# =====================================================================================================================

def run_cli(specs: Dict[str, CitizenSpec], aliases: Dict[str, str], doc: str) -> int:
    argv = sys.argv[1:]
    if "--" in argv:
        argv = argv[argv.index("--") + 1:]
    elif bpy is not None and not (sys.argv and sys.argv[0].endswith(".py")):
        argv = [a for a in argv if a == "--dry-run"]                       # Blender's own arguments
    ap = argparse.ArgumentParser(description=doc, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true", help="build & check everything in NumPy, write nothing")
    ap.add_argument("--render", metavar="PREFIX", help="also render a Cycles sheet: portrait, coffee, front, back")
    if len(specs) > 1:
        ap.add_argument("--only", choices=sorted([*specs, *aliases]), help="build a single archetype")
    args = ap.parse_args(argv)
    if bpy is None and not args.dry_run:
        print("Run this inside Blender, or pass --dry-run.", file=sys.stderr)
        return 2
    only = getattr(args, "only", None)
    todo = [specs[aliases.get(only, only)]] if only else list(specs.values())
    rows = []
    for spec in todo:
        b = assemble(spec)
        s = validate_build(b)
        rows.append(s)
        print(f"[{spec.key}] {spec.height:.2f} m, built & baked in {b.seconds:.0f} s: " + ", ".join(f"{n} {t}" for n, t in s["tris"].items()))
        print("  " + "  ".join(f"{k} {v[0]}px max {v[1]}" for k, v in s["textures"].items() if k.endswith("albedo")))
        if not args.dry_run:
            export_citizen(b, args.render)
    print_stats(rows)
    print("dry run passed, nothing written" if args.dry_run else "all GLBs written & verified")
    return 0


if __name__ == "__main__":
    try:
        code = run_cli({V15.key: V15}, {}, __doc__)
    except Exception:
        traceback.print_exc()
        code = 1
    sys.exit(code)
