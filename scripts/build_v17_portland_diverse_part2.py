#!/usr/bin/env python3
"""
V17 DIVERSE PORTLANDERS, PART 2: two wheelchair users with their chairs & an Eastside alt Portlander
=====================================================================================================
Build all:      /Applications/Blender.app/Contents/MacOS/Blender --background --python scripts/build_v17_portland_diverse_part2.py
Build one:      ... --python scripts/build_v17_portland_diverse_part2.py -- --only wheelchair --render /tmp/diverse2
Check only:     python3 scripts/build_v17_portland_diverse_part2.py --dry-run          (any Python with NumPy; no bpy, writes nothing)

    wheelchair       1.74 m   rain shell over a hoodie, jeans, sneakers, in a lightweight manual wheelchair
    electric_chair   1.74 m   senior in a fleece jacket & slacks, in a mid-wheel-drive power chair
    portland_alt     1.71 m   dyed hair, piercings, tattoos, thrifted denim jacket with pins & patches, lace-up boots

Anatomy, cloth, hair, baking & the skinned half of the export live in build_v15_skeleton_npcs.py.

The chairs
  * Chair nodes are rigid meshes below "Armature", never skinned. The riders keep the standard standing bind pose: only
    wheelchair_push & electric_chair_drive seat them. Both riders are 1.740 m tall, so Armature scale is 1 and clip
    coordinates are world metres.
  * Wheel_L & Wheel_R have their origin on the axle: roll them with rotation.x. Caster_* have theirs on the swivel stem:
    turn them with rotation.y only, fork & wheel are one mesh.
  * SEATS holds the reference pose: where hips, feet & hands meet the chair. The checks skin the rider with it.
Extra material slots: ChairFrame (near-white, tint it), ChairParts, Emission, PiercingMetal, HairSplit (second colour of a split dye).
"""

from __future__ import annotations

import argparse
import copy
import math
import shutil
import sys
import traceback
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Dict, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.dont_write_bytecode = True

import numpy as np                                                                       # noqa: E402

import build_v15_skeleton_npcs as lib                                                    # noqa: E402
from build_v15_skeleton_npcs import (                                                     # noqa: E402
    ASSETS, BI, BONE_LIST, BONES, CHIN_Y, EYE_X, EYE_Y, GRIP, HEAD_VS, JOINTS, ROW, SKULL, TAU, Build, CitizenSpec, Face, Head, Part, Shell, _JACKET_RINGS,
    _thread, add_hands, add_head, beanie, cloth_chino, cloth_denim, cloth_fleece, cloth_jersey, cloth_shell, coffee_cup, collar, curve, draped_hood,
    flannel, folds, footwear, front_zip, gauss, glasses, grid_tube, hair_bun, hair_cap, hair_shell, hair_short, knit, leather, lerp, lock, normed,
    on_shell, open_front, pad_grid, paint_jacket, paint_strands, plain, scaled_rings, seam, shirt_rings, skin_base, sleeve, smartphone, smooth,
    strap_path, superellipse, trousers, umbrella, under_shirt, webbing, zipper)
from build_v17_citizen_archetypes import button, panel                                    # noqa: E402

bpy = lib.bpy

lib.MATERIAL_SLOTS += ("ChairFrame", "ChairParts", "Emission", "PiercingMetal", "HairSplit")
lib.ATLAS_SIZE.update(ChairFrame=1024, ChairParts=2048, Emission=256, PiercingMetal=256, HairSplit=1024)
lib.FINISH["Emission"] = dict(rough=0.3, glow=2.2)
TINTED = lib.TINTED + ("ChairFrame", "HairSplit")


# =====================================================================================================================
# 1. PRINTS: a small font & a few emblems, drawn in millimetres on any surface
# =====================================================================================================================

_FONT = {
    "A": "01110 10001 10001 11111 10001 10001 10001", "B": "11110 10001 10001 11110 10001 10001 11110", "C": "01110 10001 10000 10000 10000 10001 01110",
    "D": "11110 10001 10001 10001 10001 10001 11110", "E": "11111 10000 10000 11110 10000 10000 11111", "H": "10001 10001 10001 11111 10001 10001 10001",
    "I": "11111 00100 00100 00100 00100 00100 11111", "K": "10001 10010 10100 11000 10100 10010 10001", "L": "10000 10000 10000 10000 10000 10000 11111",
    "M": "10001 11011 10101 10101 10001 10001 10001", "N": "10001 11001 11001 10101 10011 10011 10001", "O": "01110 10001 10001 10001 10001 10001 01110",
    "P": "11110 10001 10001 11110 10000 10000 10000", "R": "11110 10001 10001 11110 10100 10010 10001", "S": "01111 10000 10000 01110 00001 00001 11110",
    "T": "11111 00100 00100 00100 00100 00100 00100", "V": "10001 10001 10001 10001 10001 01010 00100", "W": "10001 10001 10001 10101 10101 11011 10001",
    "X": "10001 10001 01010 00100 01010 10001 10001", "Y": "10001 10001 01010 00100 00100 00100 00100", "0": "01110 10001 10011 10101 11001 10001 01110",
    "3": "11110 00001 00001 01110 00001 00001 11110", "5": "11111 10000 11110 00001 00001 10001 01110", " ": " ".join(["00000"] * 7)}


def text_mask(x, y, text: str, h: float) -> np.ndarray:
    """Coverage of a line of capitals of height h centred on the origin; x runs to the reader's right."""
    grid = np.zeros((11, 6 * len(text) + 5), np.float32)
    for i, ch in enumerate(text):
        grid[2:9, 2 + 6 * i:7 + 6 * i] = [[int(b) for b in row] for row in _FONT[ch].split()]
    px = h / 7.0
    gx, gy = x / px + grid.shape[1] / 2 - 0.5, -y / px + 5.0
    inside = (gx > 0) & (gx < grid.shape[1] - 1) & (gy > 0) & (gy < 10)
    gx, gy = np.clip(gx, 0, grid.shape[1] - 1.001), np.clip(gy, 0, 9.999)
    i, j = gy.astype(int), gx.astype(int)
    fy, fx = gy - i, gx - j
    v = (grid[i, j] * (1 - fx) + grid[i, j + 1] * fx) * (1 - fy) + (grid[i + 1, j] * (1 - fx) + grid[i + 1, j + 1] * fx) * fy
    return smooth(0.40, 0.62, v) * inside


PRIDE = ((0.86, 0.10, 0.12), (0.96, 0.48, 0.08), (0.98, 0.86, 0.14), (0.10, 0.56, 0.24), (0.10, 0.30, 0.76), (0.46, 0.14, 0.58))


def emblem(c, kind: str, x, y, r: float, on=1.0) -> np.ndarray:
    """A round badge of radius r at the origin of x & y. Returns its coverage, for the relief."""
    x, y = x / r, y / r
    q, a = np.hypot(x, y), np.arctan2(y, x)
    e = 0.05
    disc = smooth(1.0, 1.0 - e, q) * on

    def ink(mask, rgb):
        c.blend(np.clip(mask, 0, 1) * disc, rgb, 0.24)
    if kind == "pride":
        for k, rgb in enumerate(PRIDE):
            ink((y <= 1 - k / 3.0) & (y > 1 - (k + 1) / 3.0), rgb)
    elif kind == "rose":                                                     # the city's flower
        ink(disc, (0.95, 0.91, 0.80))
        ink(np.abs(np.abs(x) - 0.55) + 1.6 * np.abs(y + 0.45 - 0.25 * np.abs(x)) < 0.36, (0.12, 0.40, 0.20))
        p = np.hypot(x, y - 0.06)
        ink(smooth(0.66, 0.60, p + 0.05 * np.cos(5 * a)), (0.84, 0.10, 0.20))
        ink((np.sin(2.2 * np.arctan2(y - 0.06, x) + 17 * p) > 0.72) & (p < 0.60), (0.42, 0.02, 0.09))
    elif kind == "hood":                                                     # Mount Hood at dusk
        ink(disc, (0.98, 0.56, 0.30))
        ink(smooth(-0.1, 0.9, y), (0.36, 0.22, 0.52))
        m = 0.58 - 1.05 * np.abs(x + 0.03) + 0.05 * np.sin(13 * x)
        ink(y < m, (0.20, 0.28, 0.46))
        ink((y < m) & (y > 0.20 + 0.10 * np.sin(17 * x)), (0.97, 0.97, 0.98))
        ink(y < -0.42 + 0.17 * np.abs(((x * 3.2) % 1) * 2 - 1), (0.05, 0.20, 0.15))
    elif kind == "cat":
        ink(disc, (0.20, 0.70, 0.68))
        ear = (np.abs(np.abs(x) - 0.38) < 0.20 - 0.36 * (y - 0.28)) & (y > 0.1) & (y < 0.76)
        ink((np.hypot(x, (y + 0.10) * 1.12) < 0.60) | ear, (0.05, 0.05, 0.07))
        ink(np.hypot((np.abs(x) - 0.25) * 1.0, (y + 0.02) * 1.5) < 0.14, (0.98, 0.86, 0.16))
        ink(np.hypot(np.abs(x) - 0.25, (y + 0.02) * 0.5) < 0.05, (0.03, 0.03, 0.04))
        ink(np.hypot(x, (y + 0.26) * 1.4) < 0.07, (0.95, 0.50, 0.58))
    elif kind == "bolt":
        ink(disc, (0.94, 0.14, 0.52))
        ink(np.abs(x - 0.34 * y + np.where(y > 0.0, 0.17, -0.17)) < 0.20 * (1 + np.where(y > 0, 0.3, -y * -0.9)), (0.99, 0.92, 0.20))
    elif kind == "pine":
        ink(disc, (0.93, 0.89, 0.76))
        ink((np.abs(x) < 0.17 + 0.42 * (((0.72 - y) * 2.1) % 1) * (0.4 + 0.6 * np.clip(0.72 - y, 0, 1))) & (y < 0.72) & (y > -0.5), (0.07, 0.33, 0.22))
        ink((np.abs(x) < 0.07) & (y < -0.45) & (y > -0.75), (0.36, 0.20, 0.10))
    elif kind == "smile":
        ink(disc, (0.99, 0.82, 0.10))
        ink(np.hypot((np.abs(x) - 0.30) * 1.5, y - 0.26) < 0.15, (0.05, 0.04, 0.03))
        ink((np.abs(np.hypot(x, y - 0.05) - 0.56) < 0.065) & (y < -0.10), (0.05, 0.04, 0.03))
    elif kind == "bridge":                                                   # St. Johns Bridge
        ink(disc, (0.55, 0.80, 0.90))
        green = (0.05, 0.36, 0.27)
        ink(np.abs(y + 0.22) < 0.06, green)
        ink((np.abs(np.abs(x) - 0.44) < 0.055) & (y > -0.62) & (y < 0.62), green)
        cable = np.where(np.abs(x) < 0.44, -0.14 + 3.7 * x * x, 0.58 - 1.25 * (np.abs(x) - 0.44))
        ink(np.abs(y - cable) < 0.045, green)
        ink((np.abs((x * 9) % 1 - 0.5) < 0.10) & (y < cable) & (y > -0.2), green)
        ink(y < -0.60, (0.12, 0.34, 0.56))
    else:
        raise KeyError(kind)
    ink(smooth(0.85, 0.90, q), (0.93, 0.80, 0.46) if kind in ("rose", "pine", "hood", "bridge") else (0.94, 0.94, 0.95))
    return disc


def relief(c, mask, h: float) -> None:
    c.height += (h * np.clip(mask, 0, 1)).astype(np.float32)


# =====================================================================================================================
# 2. RIGID MESHES & THE SHAPES CHAIRS ARE MADE OF
# =====================================================================================================================

class Rigid(Part):
    """A mesh node that is not skinned. Sculpted in world space, exported around `pivot`."""

    def __init__(self, name: str, pivot=(0.0, 0.0, 0.0)):
        super().__init__(name)
        self.pivot = np.array(pivot, float)


def fillet(pts, bend: float, n: int) -> np.ndarray:
    """Rounds the corners of a polyline."""
    P = np.asarray(pts, float)
    out = [P[0]]
    for a, b, c in zip(P[:-2], P[1:-1], P[2:]):
        la, lc = np.linalg.norm(a - b), np.linalg.norm(c - b)
        t = min(bend, 0.46 * la, 0.46 * lc)
        p, q = b + (a - b) * t / la, b + (c - b) * t / lc
        s = np.linspace(0, 1, n + 1)[:, None]
        out += list((1 - s) ** 2 * p + 2 * s * (1 - s) * b + s * s * q)
    return np.array(out + [P[-1]])


def pipe(part: Part, pts, r, mat, paint, bend=0.05, n=6, arc=2, key="", mirror=False, caps=True, flat=1.0, px=None):
    """A bent tube, mitred exactly at its path points. `flat` squashes it across the plane it bends in."""
    C = fillet(pts, bend, arc) if len(pts) > 2 else np.asarray(pts, float)
    d = np.linalg.norm(np.diff(C, axis=0), axis=1)
    s = np.concatenate([[0], np.cumsum(d)]) / d.sum()
    e = normed(np.diff(C, axis=0))
    T = normed(np.concatenate([e[:1], e[:-1] + e[1:], e[-1:]]))
    ref = np.linalg.svd(C - C.mean(axis=0))[2][2]                             # normal of the plane the tube bends in
    side = normed(np.cross(T, ref))
    up = np.cross(side, T)
    rad = np.broadcast_to(np.asarray(r, float), (len(C),))

    def surf(u, v):
        f = lambda A: np.stack([np.interp(v, s, A[:, k]) for k in range(3)], -1)
        c, x, y, q = f(C), normed(f(side)), normed(f(up)), np.interp(v, s, rad)[:, None]
        a = TAU * u[None]
        return c[:, None] + (q * np.cos(a))[..., None] * x[:, None] + (q * flat * np.sin(a))[..., None] * y[:, None]
    R = float(rad.max())
    return part.add(surf, n, s, mat, "Pelvis", wrap=True, cap_lo=caps, cap_hi=caps, mirror=mirror, key=key, paint=paint,
                    px=px or (max(24, R * 2000 * 3.2), max(24, d.sum() * 1000 * 0.9)))


def lathe(part: Part, C, axis, prof, n, mat, paint, key="", mirror=False, px=(120, 60), phase=0.0):
    """A solid of revolution. prof: (radius, height along the axis) from one end to the other; radius 0 closes it."""
    C, ax, K = np.asarray(C, float), normed(np.asarray(axis, float)), np.array(prof, float)
    e1 = normed(np.cross(ax, [0.0, 0, 1] if abs(ax[2]) < 0.8 else [0, 1.0, 0]))
    e2 = np.cross(ax, e1)
    t = np.linspace(0, 1, len(K))

    def surf(u, v):
        r, h = np.interp(v, t, K[:, 0])[:, None, None], np.interp(v, t, K[:, 1])[:, None, None]
        a = TAU * (u + phase)
        return C + r * (np.cos(a)[:, None] * e1 + np.sin(a)[:, None] * e2)[None] + h * ax
    return part.add(surf, n, t, mat, "Pelvis", wrap=True, pole_lo=K[0, 0] == 0, pole_hi=K[-1, 0] == 0, mirror=mirror, key=key, paint=paint, px=px)


def hoop(part: Part, C, R, half, n, m, mat, paint, key="", p=2.0, px=(60, 400), a0=0.0):
    """A ring around the x axis whose section has the half sizes (radial, along x). One ring vertex points straight down."""
    C = np.asarray(C, float)

    def surf(u, v):
        s, q = superellipse(TAU * u + a0, p)
        b = TAU * v[:, None] - math.pi / 2
        rad = R + half[0] * q[None]
        return np.stack([C[0] + half[1] * s[None] * np.ones_like(b), C[1] + rad * np.sin(b), C[2] - rad * np.cos(b)], -1)
    return part.add(surf, n, m, mat, "Pelvis", wrap=True, key=key, paint=paint, px=px)


UPRIGHT = np.array([[1.0, 0, 0], [0, 0, -1.0], [0, 1.0, 0]])                   # slab lying on its back: its top faces the front


def slab(part: Part, C, hx, hz, prof, mat, paint, R=None, p=5.0, n=16, warp=None, key="", mirror=False, px=(200, 120), face=None, face_px=(300, 300)):
    """
    A cushion, plate or shroud. prof: (inset, height) rows from below to above; both ends close on the centre.
    face=(nu, nv) covers the top with a grid instead, so that stitching & print run straight across it.
    """
    C, rows = np.asarray(C, float), [tuple(q) for q in prof]
    lid = rows[-1]
    rows.append((lid[0] + 0.006, lid[1] - 0.0015) if face else lid)
    k = np.array([0.0] + [1.0] * len(rows))
    if not face:
        k[-1] = 0.0
    ins, h = np.array([rows[0][0]] + [q[0] for q in rows], float), np.array([rows[0][1]] + [q[1] for q in rows], float)
    step = np.maximum(np.hypot(np.diff(ins), np.diff(h)), 0.002)
    step[0] = min(hx, hz) * 0.9
    if not face:
        step[-1] = step[0]
    t = np.concatenate([[0], np.cumsum(step)]) / step.sum()
    R = np.eye(3) if R is None else np.asarray(R, float)

    def surf(u, v):
        kk, ii, y = (np.interp(v, t, a)[:, None] for a in (k, ins, h))
        s, q = superellipse(TAU * u[None], p)
        L = np.stack([(hx - ii) * kk * s, y * np.ones_like(s), (hz - ii) * kk * q], -1)
        if warp is not None:
            L = warp(L)
        return C + L @ R
    body = part.add(surf, n, t, mat, "Pelvis", wrap=True, pole_lo=True, pole_hi=not face, mirror=mirror, key=key, paint=paint, px=px)
    if face:
        def top(u, v):
            a, b = np.meshgrid(2 * u - 1, 2 * v - 1)
            f = np.maximum(np.abs(a), np.abs(b)) / np.maximum((np.abs(a) ** p + np.abs(b) ** p) ** (1 / p), 1e-9)
            L = np.stack([(hx - lid[0]) * a * f, np.full_like(a, lid[1]), (hz - lid[0]) * b * f], -1)
            return C + (warp(L) if warp is not None else L) @ R
        part.add(top, face[0], face[1], mat, "Pelvis", face=tuple(np.array([0, 1.0, 0]) @ R), mirror=mirror, key=key + "top", paint=paint, px=face_px)
    return body


def local(c, C, R=None) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Millimetres in the axes of a slab, for its painter."""
    L = (c.P - np.asarray(C, np.float32)) @ (np.eye(3) if R is None else np.asarray(R, float)).T * 1000
    return L[..., 0], L[..., 1], L[..., 2]


# --- what chairs are made of ---------------------------------------------------------------------------------------------

def anodized(c) -> None:
    """Brushed & anodised aluminium. Near-white: the game tints it."""
    c.col[:] = (0.90, 0.905, 0.915)
    c.col *= (1 + 0.020 * c.noise(0.5, 14) + 0.020 * c.noise(22))[..., None]
    c.height += (0.000010 * c.noise(0.5, 18)).astype(np.float32)
    c.rough[:] = 0.30 + 0.035 * c.noise(6)
    c.metal[:] = 0.88
    for v0 in (0.0, 1.0):                                                    # weld beads where tubes meet
        d = np.abs(c.V - v0) * c.lv
        bead = np.exp(-((d - 0.004) / 0.0028) ** 2)
        c.height += (0.0007 * bead * (0.7 + 0.3 * np.sin(TAU * c.U * round(c.lu / 0.004)))).astype(np.float32)
        c.rough += (0.18 * bead).astype(np.float32)


def chrome(c) -> None:
    c.col[:] = (0.90, 0.91, 0.925)
    c.col *= (1 + 0.012 * c.noise(9))[..., None]
    c.rough[:] = np.clip(0.11 + 0.025 * c.noise(5), 0.05, 1)
    c.metal[:] = 1.0


def plastic(rgb=(0.085, 0.088, 0.095), rough=0.55):
    def paint(c):
        c.col[:] = rgb
        c.col *= (1 + 0.05 * c.noise(8))[..., None]
        c.height += (0.000045 * c.noise(0.7)).astype(np.float32)
        c.rough[:] = rough + 0.03 * c.noise(7)
    return paint


def rubber(c) -> None:
    plastic((0.070, 0.070, 0.072), 0.88)(c)
    dust = np.clip(c.noise(5) - 0.6, 0, 1)
    c.col += (0.05 * dust)[..., None] * np.array([1.0, 0.95, 0.85], np.float32)


def tyre(blocks: int, depth: float, band: Tuple[float, float, float] = None):
    """Rubber whose outer half carries tread; u runs around the section (0.25: +x, 0 or 1: outwards), v around the wheel."""
    def paint(c):
        rubber(c)
        out = np.cos(TAU * c.U)
        groove = smooth(0.25, 0.6, np.sin(TAU * (c.V * blocks + 0.35 * np.abs(np.sin(TAU * c.U))))) * smooth(0.30, 0.50, out)
        c.height -= (depth * groove + depth * np.exp(-(np.sin(TAU * c.U) / 0.10) ** 2) * (out > 0)).astype(np.float32)
        c.ao *= 1 - 0.45 * groove
        c.col += (0.035 * smooth(0.45, 0.7, out))[..., None] * np.array([1.0, 0.97, 0.90], np.float32)
        ring_ = np.exp(-((out + 0.25) / 0.05) ** 2)
        c.height += (0.0005 * ring_).astype(np.float32)
        if band is not None:
            c.blend(np.exp(-((out + 0.25) / 0.10) ** 4) * (np.sin(TAU * c.V * 2) > -0.6), band, 0.4)
    return paint


def vinyl(rgb=(0.085, 0.085, 0.092), rough=0.46, pipe_rgb=None):
    """Upholstery leatherette."""
    def paint(c):
        leather(c, rough)
        c.col *= (np.array(rgb) / 0.865)[None, None].astype(np.float32)
        folds(c, 70, 60, 0.0010)
        if pipe_rgb is not None:                                             # piping along the widest row
            w = np.median(c.su, axis=1)
            edge = np.argmax(w * (1 + 0.02 * c.V[:, 0]))
            d = (c.V - c.V[edge, :1]) * c.lv
            c.height += (0.0016 * np.exp(-(d / 0.0026) ** 2)).astype(np.float32)
            c.blend(np.exp(-(d / 0.0026) ** 4), pipe_rgb, 0.5)
    return paint


def canvas(rgb):
    def paint(c):
        c.col[:] = rgb
        a, b = _thread(c, 1.7, 1.7)
        w = np.sin(a) * np.sin(b)
        c.height += (0.00011 * w).astype(np.float32)
        c.col *= (1 + 0.07 * w + 0.04 * c.noise(6) + 0.03 * c.noise(0.8, 5))[..., None]
        c.rough[:] = 0.90
        folds(c, 65, 55, 0.0014)
    return paint


def gloss_shell(c) -> None:
    """Painted ABS: near-white metallic paint under lacquer, tinted by the game."""
    c.col[:] = (0.905, 0.910, 0.920)
    fleck = c.noise(0.5)
    c.col *= (1 + 0.030 * fleck)[..., None]
    c.rough[:] = 0.20 + 0.02 * c.noise(12)
    c.metal[:] = 0.45


def glow(rgb):
    def paint(c):
        c.col[:] = rgb
        c.rough[:] = 0.25
        edge = np.minimum(np.minimum(c.U, 1 - c.U) * 6, 1)
        c.col *= (0.80 + 0.20 * edge)[..., None]
    return paint


def caster(name: str, x: float, z: float, r: float, trail: float, top: float, width: float, rim_paint, n=14) -> Rigid:
    """Swivel fork & solid wheel. Forwards is -z, so the wheel trails behind (+z) its stem."""
    b = Rigid(name, (x, top, z - trail))
    sec = min(0.30 * r, width)
    hoop(b, (x, r, z), r - sec, (sec, width), 6, n, "ChairParts", tyre(n, 0.0004), key="castertyre", p=2.6, px=(70, 260))
    hub = r - 1.55 * sec
    lathe(b, (x, r, z), (1, 0, 0), [(0, -0.009), (hub * 0.55, -0.007), (hub + 0.002, -width * 0.7), (hub + 0.002, width * 0.7), (hub * 0.55, 0.007), (0, 0.009)], 8, "ChairParts", rim_paint,
          key="casterhub", px=(150, 110))
    w = width + 0.007
    crown = 2 * r + 0.010
    for s in (-1, 1):                                                        # blades of the fork
        pipe(b, [(x + s * w, r - 0.008, z + 0.002), (x + s * w, r + 0.35 * r, z), (x + s * w * 0.95, crown, z - trail * 0.9)], (0.0085, 0.0085, 0.0085, 0.0100, 0.0120),
             "ChairFrame", anodized, bend=0.03, n=5, arc=2, key="blade", flat=0.38)
        lathe(b, (x + s * (w + 0.003), r, z), (s, 0, 0), [(0.0070, -0.002), (0.0065, 0.003), (0, 0.004)], 6, "ChairParts", chrome, key="bolt", px=(30, 20))
    slab(b, (x, crown + 0.002, z - trail * 0.95), w + 0.006, 0.019, [(0.001, -0.006), (0, 0.003), (0.004, 0.006)], "ChairFrame", anodized, p=3.0, n=8, key="crown", px=(70, 50))
    lathe(b, (x, crown, z - trail), (0, 1, 0), [(0.0105, 0.004), (0.0105, top - crown), (0, top - crown)], 7,
          "ChairParts", chrome, key="stem", px=(60, 50))
    return b


# =====================================================================================================================
# 3. MANUAL WHEELCHAIR
# =====================================================================================================================

WHEEL_X, WHEEL_Y, WHEEL_Z, WHEEL_R = 0.310, 0.305, 0.060, 0.305
PUSHRIM_X, PUSHRIM_R = 0.335, 0.270
CANVAS, TEAL = (0.105, 0.110, 0.125), (0.06, 0.52, 0.52)


def spoked_wheel(name: str, s: int) -> Rigid:
    C = np.array([s * WHEEL_X, WHEEL_Y, WHEEL_Z])
    b = Rigid(name, C)
    hoop(b, C, WHEEL_R - 0.0135, (0.0135, 0.0125), 6, 32, "ChairParts", tyre(110, 0.0006, (0.42, 0.42, 0.44)), key="tyre", px=(90, 1500))
    hoop(b, C, 0.2700, (0.0100, 0.0095), 4, 32, "ChairFrame", anodized, key="rim", a0=math.pi / 4, px=(70, 900))
    hoop(b, C + [s * (PUSHRIM_X - WHEEL_X), 0, 0], PUSHRIM_R, (0.0080, 0.0075), 5, 32, "ChairParts", chrome, key="pushrim", px=(50, 700))
    at = lambda r, a, x: C + [s * x, r * math.sin(a), -r * math.cos(a)]
    for k in range(6):                                                       # tabs that carry the push-rim
        a = TAU * (k + 0.5) / 6
        pipe(b, [at(0.268, a, 0.006), at(0.2695, a, PUSHRIM_X - WHEEL_X - 0.004)], 0.0045, "ChairParts", chrome, n=3, key="tab", caps=False, px=(24, 30))
    for k in range(12):                                                      # crossed spokes, alternating between the flanges
        a, lead = TAU * k / 12, math.radians(38) * (1 if k % 4 < 2 else -1)
        pipe(b, [at(0.023, a + lead, 0.019 if k % 2 else -0.019), at(0.2625, a, 0.0)], 0.0021, "ChairParts", chrome, n=3, key="spoke", caps=False, px=(16, 160))
    prof = [(0, -0.026), (0.0265, -0.023), (0.0265, -0.016), (0.0155, -0.011), (0.0155, 0.011), (0.0265, 0.016), (0.0265, 0.023), (0.014, 0.026), (0.012, 0.035), (0, 0.036)]

    def hub_paint(c):
        chrome(c)
        x = (c.P[..., 0] - C[0]) * s * 1000
        c.blend(smooth(25.5, 26.5, x), (0.07, 0.07, 0.08), 0.35, 0.2)         # quick-release cap
    lathe(b, C, (s, 0, 0), prof, 10, "ChairParts", hub_paint, key="hub", px=(160, 160))
    return b


def wheelchair() -> List[Part]:
    f = Rigid("Wheelchair_Frame")
    M = dict(mirror=True)
    tube = lambda pts, r, key, **kw: pipe(f, pts, r, "ChairFrame", anodized, key=key, **{**M, **kw})
    # side frames: seat rail & foot hanger in one bend, back post with push handle, lower rail
    tube([(0.212, 0.440, 0.185), (0.212, 0.440, -0.225), (0.184, 0.215, -0.318), (0.184, 0.128, -0.330)], 0.0125, "rail", bend=0.075, arc=3)
    tube([(0.212, 0.190, 0.090), (0.212, 0.440, 0.165), (0.206, 0.880, 0.215), (0.206, 0.915, 0.235), (0.206, 0.918, 0.330)], 0.0120, "post", bend=0.045)
    tube([(0.212, 0.190, 0.105), (0.212, 0.190, -0.235), (0.190, 0.262, -0.302)], 0.0115, "lower", bend=0.06)
    tube([(0.212, 0.190, -0.090), (0.212, 0.440, -0.090)], 0.0100, "upright", n=5)
    pipe(f, [(0.206, 0.918, 0.262), (0.206, 0.918, 0.352)], (0.0165, 0.0165), "ChairParts", _grip, n=8, key="grip", mirror=True, px=(150, 130))
    # folding cross-brace under the seat
    for s, z in ((1, 0.000), (-1, 0.026)):
        pipe(f, [(s * 0.208, 0.196, z), (-s * 0.208, 0.428, z)], 0.0110, "ChairFrame", anodized, key="brace")
    lathe(f, (0, 0.312, 0.013), (0, 0, 1), [(0, -0.030), (0.013, -0.030), (0.013, 0.030), (0, 0.030)], 6, "ChairParts", chrome, key="pivot", px=(60, 60))
    # axle plates
    slab(f, (0.229, WHEEL_Y, WHEEL_Z), 0.030, 0.095, [(0, -0.0035), (0, 0.0025), (0.003, 0.0045)], "ChairFrame", _axle_plate, R=[[0, 0, 1.0], [1.0, 0, 0], [0, 1.0, 0]],
         p=4, n=8, key="axleplate", px=(110, 260), **M)
    lathe(f, (0.229, WHEEL_Y, WHEEL_Z), (1, 0, 0), [(0.017, 0.000), (0.017, 0.014), (0.0095, 0.016), (0.0095, 0.060)], 6, "ChairParts", chrome, key="axle", px=(60, 60), **M)
    # casters hang from short outriggers
    tube([(0.196, 0.245, -0.288), (0.240, 0.232, -0.330)], 0.0110, "outrigger", n=5)
    lathe(f, (0.240, 0.205, -0.330), (0, 1, 0), [(0, 0.0), (0.0172, 0.001), (0.0172, 0.049), (0.012, 0.054), (0, 0.055)], 6, "ChairFrame", anodized, key="housing",
          px=(110, 80), **M)
    # armrests & cloth guards
    tube([(0.236, 0.440, 0.120), (0.236, 0.672, 0.120), (0.236, 0.672, -0.130), (0.236, 0.440, -0.130)], 0.0090, "armrest", bend=0.055, n=5)
    slab(f, (0.236, 0.694, -0.010), 0.0225, 0.135, [(0.005, -0.014), (0, -0.006), (0, 0.006), (0.006, 0.0145)], "ChairParts", vinyl(), p=3.6, n=10, key="armpad",
         px=(110, 420), **M)

    def guard(side):
        def paint(c):
            canvas(CANVAS)(c)
            z, y = c.P[..., 2] * 1000 + 5, (c.P[..., 1] - 0.560) * 1000
            edge = np.minimum(108 - np.abs(z), 84 - np.abs(y))
            seam(c, (edge - 7) * 0.001, along=(z + y) * 0.001, offset=0.0015)
            x = -side * z                                                    # reads from outside on both sides
            relief(c, emblem(c, "hood", x, y - 12, 34), 0.0005)
            c.blend(text_mask(x, y + 44, "PDX", 16), (0.93, 0.92, 0.88))
        return paint
    for s in (-1, 1):
        slab(f, (s * 0.2235, 0.560, -0.005), 0.108, 0.084, [(0, -0.002), (0, 0.002)], "ChairParts", guard(s), R=[[0, 0, 1.0], [s, 0, 0], [0, 1.0, 0]], p=7, n=12, face=(3, 3),
             key=f"guard{s}", px=(160, 120), face_px=(380, 300))
    # wheel locks
    tube([(0.216, 0.440, -0.160), (0.266, 0.452, -0.172)], 0.0075, "brakemount", n=4)
    pipe(f, [(0.266, 0.440, -0.172), (0.268, 0.505, -0.190), (0.268, 0.575, -0.222)], 0.0055, "ChairParts", chrome, bend=0.03, n=4, key="lever", **M)
    pipe(f, [(0.268, 0.545, -0.208), (0.268, 0.590, -0.229)], 0.0095, "ChairParts", _grip, n=5, key="levergrip", px=(70, 60), **M)
    pipe(f, [(0.262, 0.470, -0.200), (0.322, 0.470, -0.200)], 0.0065, "ChairParts", chrome, n=5, key="shoe", **M)
    # footrests: flip-up plates with heel loops, and a strap behind the calves
    slab(f, (0.098, 0.1385, -0.362), 0.066, 0.108, [(0.003, -0.0065), (0, 0.002), (0.003, 0.0065)], "ChairParts", _footplate, p=5, n=12, face=(3, 4), key="footplate", px=(200, 160), face_px=(260, 420), **M)
    tube([(0.184, 0.133, -0.330), (0.060, 0.131, -0.340)], 0.0075, "footbar", n=4)

    def strap(u, v):
        x = lerp(-0.196, 0.196, v)
        q = 1 - (x / 0.196) ** 2
        s, c = superellipse(TAU * u, 4)
        return np.stack([x[:, None] * np.ones_like(u), 0.285 + 0.024 * s[None] * np.ones((len(v), 1)), (-0.276 + 0.075 * q)[:, None] + 0.0022 * c[None]], -1)
    f.add(strap, 4, 7, "ChairParts", "Pelvis", wrap=True, px=(90, 420), key="calfstrap", paint=webbing((0.11, 0.112, 0.12)))
    # seat sling, cushion & backrest
    slab(f, (0, 0.452, -0.035), 0.212, 0.205, [(0, -0.003), (0, 0.003)], "ChairParts", canvas(CANVAS), p=9, n=12, key="sling", px=(260, 260))

    def dish(L):
        x, z = L[..., 0] / 0.203, L[..., 2] / 0.215
        top = smooth(0.0, 0.020, L[..., 1])
        L[..., 1] += top * (0.007 * x ** 4 - 0.006 * np.exp(-((z - 0.35) / 0.5) ** 2) * (1 - x * x) - 0.008 * smooth(0.55, 1.0, -z))
        return L

    def seat_paint(c):
        vinyl((0.105, 0.108, 0.120), 0.72, TEAL)(c)
        a, b_ = _thread(c, 3.0, 3.0)                                          # spacer mesh on top
        x, y, z = local(c, (0, 0.480, -0.055))
        mesh = smooth(14, 18, y) * smooth(0.1, 0.5, np.sin(a) * np.sin(b_))
        c.height -= (0.0005 * mesh).astype(np.float32)
        c.col *= (1 - 0.30 * mesh)[..., None]
        seam(c, np.where(y > 8, np.abs(x) - 92, 1e3) * 0.001, along=z * 0.001)
    slab(f, (0, 0.480, -0.055), 0.203, 0.215, [(0.012, -0.024), (0, -0.012), (0.004, 0.013), (0.016, 0.0205)], "ChairParts", seat_paint, p=6, n=16, warp=dish, face=(5, 5),
         key="cushion", px=(520, 130), face_px=(560, 560))
    tilt = math.radians(5.5)
    Rb = np.array([[1.0, 0, 0], [0, -math.sin(tilt), math.cos(tilt)], [0, math.cos(tilt), math.sin(tilt)]])       # its top faces the rear

    def hug(L):
        L[..., 1] -= 0.030 * (L[..., 0] / 0.2) ** 2
        return L

    def back_paint(c):
        canvas(CANVAS)(c)
        x, y, z = local(c, (0, 0.690, 0.188), Rb)
        for zz in (-120, -40, 40, 120):                                       # tension-adjustable straps show through
            seam(c, (z - zz) * 0.001, 0.0016, 0.0014, along=x * 0.001)
        c.blend(np.exp(-((np.abs(x) - 168) / 4.5) ** 4), TEAL, 0.6)
        rear = y > -25
        c.blend(text_mask(x, z - 78, "ROSE CITY", 24) * rear, (0.93, 0.91, 0.85))
        relief(c, emblem(c, "rose", x, z + 18, 42, rear), 0.0008)
    slab(f, (0, 0.690, 0.188), 0.204, 0.190, [(0.018, -0.012), (0.004, -0.008), (0, 0.000), (0.004, 0.007)], "ChairParts", back_paint, R=Rb, p=5.5, n=14, warp=hug, face=(6, 4),
         key="backrest", px=(420, 200), face_px=(620, 560))
    pipe(f, [(-0.206, 0.846, 0.214), (-0.10, 0.846, 0.243), (0.10, 0.846, 0.243), (0.206, 0.846, 0.214)], 0.0080, "ChairFrame", anodized, bend=0.05, n=5, key="rigidizer")
    wheel = lambda c: (plastic((0.13, 0.13, 0.14), 0.4)(c), c.blend(np.exp(-((c.V - 0.5) / 0.30) ** 8), (0.72, 0.73, 0.75), 0.25, 0.9))
    return [f, spoked_wheel("Wheel_L", -1), spoked_wheel("Wheel_R", 1),
            caster("Caster_FL", -0.240, -0.300, 0.076, 0.030, 0.210, 0.0125, wheel), caster("Caster_FR", 0.240, -0.300, 0.076, 0.030, 0.210, 0.0125, wheel)]


def _grip(c) -> None:
    rubber(c)
    c.height += (0.0011 * smooth(-0.2, 0.3, np.sin(TAU * c.V * c.lv / 0.0085))).astype(np.float32)


def _axle_plate(c) -> None:
    anodized(c)
    z, y = (c.P[..., 2] - WHEEL_Z) * 1000, (c.P[..., 1] - WHEEL_Y) * 1000
    for k in range(-3, 4):                                                   # holes for other axle heights
        if k:
            hole = smooth(8.0, 7.2, np.hypot(z, y - 23 * k))
            relief(c, hole, -0.002)
            c.blend(hole, (0.03, 0.03, 0.035), 0.8, 0.1)


def _footplate(c) -> None:
    plastic((0.10, 0.10, 0.11), 0.72)(c)
    x, z = (c.P[..., 0] - 0.098) * 1000, (c.P[..., 2] + 0.362) * 1000
    top = smooth(0.1385, 0.1425, c.P[..., 1])
    rib = smooth(0.2, 0.7, np.sin(x / 2.0)) * (np.abs(x) < 54) * (np.abs(z) < 94)
    c.height += (0.0011 * rib * top).astype(np.float32)
    c.ao *= 1 - 0.35 * (1 - rib) * top


# =====================================================================================================================
# 4. POWER CHAIR
# =====================================================================================================================

DRIVE_X, DRIVE_R, DRIVE_Z = 0.285, 0.180, 0.030
STICK = np.array([0.280, 0.764, -0.220])                                      # where the joystick leaves its pod
KNOB = STICK + [0, 0.036, 0]                                                  # middle of the knob: 0.800 m
RED = (0.80, 0.03, 0.035)


def drive_wheel(name: str, s: int) -> Rigid:
    C = np.array([s * DRIVE_X, DRIVE_R, DRIVE_Z])
    b = Rigid(name, C)
    hoop(b, C, 0.146, (0.034, 0.036), 8, 24, "ChairParts", tyre(26, 0.0042), key="drivetyre", p=3.4, px=(240, 1100))
    prof = [(0, -0.028), (0.114, -0.022), (0.116, 0.022), (0.106, 0.027), (0.096, 0.014), (0.046, 0.016), (0.036, 0.030), (0, 0.033)]

    def alloy(c):
        x, r = (c.P[..., 0] - C[0]) * s * 1000, np.hypot(c.P[..., 1] - C[1], c.P[..., 2] - C[2]) * 1000
        a = np.arctan2(c.P[..., 1] - C[1], c.P[..., 2] - C[2])
        anodized(c)
        c.height[:] = 0
        spoke = np.cos(5 * a)                                                # five spokes over a dark well
        well = smooth(0.25, 0.05, spoke) * smooth(44, 50, r) * (1 - smooth(92, 97, r)) * (x > 0)
        relief(c, well, -0.006)
        c.blend(well, (0.06, 0.06, 0.07), 0.6, 0.2)
        for k in range(5):
            d = np.hypot(r * np.cos(a - TAU * k / 5) - 27, r * np.sin(a - TAU * k / 5))
            c.blend(smooth(5.0, 4.4, d) * (x > 20), (0.25, 0.25, 0.27), 0.3, 1.0)
        c.ao *= 1 - 0.35 * well
    lathe(b, C, (s, 0, 0), prof, 16, "ChairFrame", alloy, key="driverim", px=(620, 380))
    return b


def power_chair() -> List[Part]:
    b = Rigid("PowerChair_Base")
    zc = 0.070

    def hull(L):
        x, y, z = L[..., 0], L[..., 1], L[..., 2]
        nose, tail = smooth(-0.08, -0.27, z), smooth(0.14, 0.27, z)
        L[..., 0] = x * (1 - 0.16 * nose - 0.10 * tail)
        L[..., 2] = z + 0.050 * nose * smooth(0.0, 0.14, y) - 0.022 * tail * smooth(0.02, 0.14, y)
        L[..., 1] = y - 0.030 * nose * smooth(0.08, 0.15, y)
        return L

    def tray_paint(c):
        plastic((0.095, 0.098, 0.105), 0.58)(c)
        x, y, z = local(c, (0, 0.185, zc))
        vent = (np.abs(np.abs(x) - 60) < 42) & (y < -28) & (y > -78)
        slot = smooth(0.1, 0.5, np.sin(y * 0.75)) * vent
        relief(c, slot, -0.0022)
        c.col *= (1 - 0.6 * slot)[..., None]
        c.ao *= 1 - 0.5 * slot
    slab(b, (0, 0.185, zc), 0.208, 0.262, [(0.060, -0.103), (0.022, -0.095), (0.003, -0.060), (0.002, 0.006)], "ChairParts", tray_paint, p=4.5, n=20, key="tray", px=(900, 300))

    def shell_paint(c):
        gloss_shell(c)
        x, y, z = local(c, (0, 0.190, zc))
        seam(c, (np.abs(x) - 96 + 0.10 * np.abs(z)) * 0.001 + (y < 60) * 1.0, 0.0012, 0.0016, stitch=False)
        seam(c, (y - 34) * 0.001, 0.0013, 0.0018, stitch=False)
        sides = np.abs(x) > 150
        accent = np.exp(-((y - 66 - 0.10 * z) / 7) ** 6) * sides * (np.abs(z) < 190)
        c.blend(accent, (0.10, 0.10, 0.11), 0.5, 0.0)
        for k in (-1, 1):                                                    # fasteners
            c.blend(smooth(5, 4.4, np.hypot(x - k * 74, z - 150)) * (y > 90), (0.12, 0.12, 0.13), 0.35, 0.8)
    slab(b, (0, 0.190, zc), 0.216, 0.272, [(0.006, 0.000), (0, 0.010), (0, 0.052), (0.007, 0.092), (0.030, 0.126), (0.066, 0.144)], "ChairFrame", shell_paint, p=4.5, n=20, face=(4, 4), face_px=(420, 520),
         warp=hull, key="shell", px=(1000, 420))
    # mudguards over the drive wheels
    t = np.radians(np.linspace(24, 158, 10))
    arch = np.stack([np.full_like(t, 0.284), DRIVE_R + 0.203 * np.sin(t), DRIVE_Z - 0.203 * np.cos(t)], -1)
    b.add(grid_tube(arch, 0.0055, 0.0420, p=4.0, ref=(1, 0, 0)), 8, 8, "ChairFrame", "Pelvis", wrap=True, cap_lo=True, cap_hi=True, px=(260, 420), key="mudguard", paint=gloss_shell, mirror=True)
    pipe(b, [(0.190, 0.320, 0.030), (0.262, 0.376, 0.030)], 0.014, "ChairParts", plastic(), n=5, key="guardstay", mirror=True)
    lathe(b, (0.196, DRIVE_R, DRIVE_Z), (1, 0, 0), [(0.055, 0.0), (0.055, 0.030), (0.030, 0.040), (0.030, 0.062)], 10, "ChairParts", plastic((0.14, 0.14, 0.15), 0.4), key="motor", px=(200, 90),
          mirror=True)
    # suspension arms to the casters
    pipe(b, [(0.170, 0.190, -0.050), (0.225, 0.190, -0.230), (0.240, 0.182, -0.322)], 0.0165, "ChairParts", plastic((0.13, 0.13, 0.14), 0.42), bend=0.07, n=6, key="armf", mirror=True)
    pipe(b, [(0.150, 0.190, 0.220), (0.200, 0.182, 0.370)], 0.0165, "ChairParts", plastic((0.13, 0.13, 0.14), 0.42), n=6, key="armr", mirror=True)
    for x, z in ((0.240, -0.325), (0.200, 0.373)):
        lathe(b, (x, 0.150, z), (0, 1, 0), [(0, 0.0), (0.0215, 0.001), (0.0215, 0.047), (0.014, 0.053), (0, 0.054)], 8, "ChairFrame", gloss_shell, key="housing", px=(110, 80), mirror=True)
    # lights
    slab(b, (0.088, 0.236, -0.1645), 0.038, 0.0085, [(0, -0.004), (0.003, 0.005)], "Emission", glow((0.96, 0.98, 1.0)), R=UPRIGHT, p=4, n=10, key="headlight", px=(120, 30), mirror=True)
    slab(b, (0.088, 0.236, -0.1615), 0.045, 0.0145, [(0, -0.006), (0.003, 0.004)], "ChairParts", plastic((0.05, 0.05, 0.055), 0.25), R=UPRIGHT, p=4, n=10, key="bezel", px=(120, 50), mirror=True)

    def reflector(c):
        c.col[:] = RED
        x, y = c.P[..., 0] * 1000, c.P[..., 1] * 1000
        c.height += (0.0006 * (np.abs((x / 5) % 1 - 0.5) + np.abs((y / 5) % 1 - 0.5))).astype(np.float32)
        c.rough[:] = 0.12
    slab(b, (0.118, 0.262, 0.3245), 0.040, 0.016, [(0, -0.005), (0.003, 0.006)], "ChairParts", reflector, R=[[1.0, 0, 0], [0, 0, 1.0], [0, 1.0, 0]], p=5, n=10, key="reflector", px=(200, 90), mirror=True)
    # seat lift in a rubber bellows
    bell = [(0.062, 0.0)] + [(0.062 - 0.012 * (k % 2), 0.018 * k + 0.008) for k in range(6)] + [(0.050, 0.118)]
    lathe(b, (0, 0.332, 0.035), (0, 1, 0), bell, 12, "ChairParts", rubber, key="bellows", px=(300, 130))
    # footplate on its centre mast
    pipe(b, [(0, 0.255, -0.120), (0, 0.235, -0.205), (0, 0.150, -0.258), (0, 0.137, -0.330)], 0.0190, "ChairFrame", anodized, bend=0.05, n=7, key="mast", flat=1.5)

    def deck(c):
        plastic((0.10, 0.10, 0.11), 0.70)(c)
        x, y, z = local(c, (0, 0.1425, -0.382))
        top = smooth(1, 6, y)
        dia = np.maximum(smooth(0.80, 0.95, np.sin((x + z) / 3.1)), smooth(0.80, 0.95, np.sin((x - z) / 3.1))) * (np.abs(x) < 158) * (np.abs(z) < 108)
        c.height += (0.0012 * dia * top).astype(np.float32)
        c.blend(np.exp(-((z + 116) / 4) ** 4) * top, (0.95, 0.78, 0.10), 0.5)
    slab(b, (0, 0.1425, -0.382), 0.172, 0.128, [(0.004, -0.0075), (0, 0.003), (0.004, 0.0075)], "ChairParts", deck, p=6, n=16, face=(4, 3), key="deck", px=(420, 160), face_px=(640, 480))

    s = Rigid("PowerChair_Seat")
    slab(s, (0, 0.457, -0.035), 0.212, 0.200, [(0.012, -0.010), (0, 0.000), (0.003, 0.010)], "ChairParts", plastic(), p=6, n=12, key="pan", px=(200, 160))

    def bolster(L):
        x, z = L[..., 0] / 0.235, L[..., 2] / 0.220
        top = smooth(0.0, 0.025, L[..., 1])
        L[..., 1] += top * (0.016 * smooth(0.72, 0.95, np.abs(x)) - 0.006 * np.exp(-((z - 0.35) / 0.5) ** 2) * (np.abs(x) < 0.8) - 0.012 * smooth(0.5, 1.0, -z))
        return L

    def quilt(c, x, t, lines, half):
        """Stitched channels with perforated centre."""
        for q in lines:
            seam(c, np.where(np.abs(x) < half, t - q, 1e3) * 0.001, 0.0022, 0.0022, along=x * 0.001)
        seam(c, (np.abs(x) - half) * 0.001, 0.0018, 0.0020, along=t * 0.001)
        hole = smooth(1.15, 0.85, np.hypot((x + 3.5) % 7 - 3.5, (t + 3.5) % 7 - 3.5)) * (np.abs(x) < half - 8)
        relief(c, hole, -0.0007)
        c.col *= (1 - 0.5 * hole)[..., None]

    def seat_paint(c):
        vinyl((0.100, 0.100, 0.108), 0.44, (0.55, 0.56, 0.58))(c)
        x, y, z = local(c, (0, 0.500, -0.045))
        quilt(c, np.where(y > 10, x, 1e3), z, (-140, -70, 0, 70, 140), 150)
    slab(s, (0, 0.500, -0.045), 0.232, 0.218, [(0.014, -0.032), (0, -0.014), (0.004, 0.020), (0.018, 0.033)], "ChairParts", seat_paint, p=5, n=20, warp=bolster, face=(8, 4),
         key="seat", px=(640, 160), face_px=(640, 600))
    tilt = math.radians(6)
    Rb = np.array([[1.0, 0, 0], [0, math.sin(tilt), -math.cos(tilt)], [0, math.cos(tilt), math.sin(tilt)]])
    Cb = np.array([0, 0.800, 0.233])

    def lumbar(L):
        x, z = L[..., 0] / 0.218, L[..., 2] / 0.270
        front = smooth(0.0, 0.020, L[..., 1])
        L[..., 1] += front * (0.014 * np.exp(-((z + 0.50) / 0.32) ** 2) + 0.030 * np.abs(x) ** 3 * (1 - 0.5 * smooth(0.2, 1, z))) + (1 - front) * 0.012 * x * x
        L[..., 0] *= 1 - 0.13 * smooth(0.25, 1.0, z)
        return L

    def back_paint(c):
        vinyl((0.100, 0.100, 0.108), 0.44, (0.55, 0.56, 0.58))(c)
        x, y, z = local(c, Cb, Rb)
        quilt(c, np.where(y > 8, x, 1e3), z, (-190, -120, -50, 20, 90, 160), 128)
    slab(s, Cb, 0.218, 0.270, [(0.010, -0.032), (0, -0.018), (0.004, 0.016), (0.018, 0.028)], "ChairParts", back_paint, R=Rb, p=4.5, n=20, warp=lumbar, face=(6, 6),
         key="seatback", px=(600, 300), face_px=(540, 660))
    pipe(s, [(0.075, 0.455, 0.120), (0.075, 0.465, 0.245), (0.075, 0.760, 0.273)], 0.0140, "ChairFrame", anodized, bend=0.05, n=6, key="cane", mirror=True, flat=1.5)
    # headrest on a curved bracket
    pipe(s, [(0, 1.000, 0.290), (0, 1.180, 0.318), (0, 1.300, 0.272), (0, 1.322, 0.235)], 0.0095, "ChairParts", chrome, bend=0.08, n=6, arc=3, key="headpost", flat=1.8)
    Ch = np.array([0, 1.325, 0.214])

    def wrap_head(L):
        L[..., 1] += 0.030 * (L[..., 0] / 0.115) ** 2
        return L
    slab(s, Ch, 0.118, 0.052, [(0.012, -0.018), (0, -0.006), (0.003, 0.010), (0.020, 0.024)], "ChairParts", vinyl((0.100, 0.100, 0.108), 0.44, (0.55, 0.56, 0.58)), R=UPRIGHT, p=3.4, n=16,
         warp=wrap_head, key="headrest", px=(360, 190))
    # flip-up armrests
    pipe(s, [(0.215, 0.620, 0.245), (0.285, 0.700, 0.225), (0.285, 0.716, 0.150), (0.285, 0.716, -0.150)], 0.0115, "ChairFrame", anodized, bend=0.05, n=6, key="armtube", mirror=True)
    lathe(s, (0.222, 0.628, 0.243), (1, 0, 0), [(0, -0.018), (0.025, -0.016), (0.025, 0.016), (0, 0.018)], 8, "ChairParts", plastic(), key="pivot", px=(100, 60), mirror=True)
    slab(s, (0.285, 0.737, -0.020), 0.0310, 0.165, [(0.005, -0.018), (0, -0.008), (0, 0.004), (0.008, 0.0145)], "ChairParts", vinyl((0.100, 0.100, 0.108), 0.5), p=3.6, n=12, key="armpad",
         px=(150, 560), mirror=True)
    # canvas tote on the back, covered with stickers
    Ct = np.array([0, 0.740, 0.318])
    Rt = np.array([[1.0, 0, 0], [0, 0, 1.0], [0, 1.0, 0]])                     # its top faces the rear

    def bag(L):
        L[..., 1] += 0.010 * np.sin(L[..., 0] * 21 + 1) * np.cos(L[..., 2] * 17) * (L[..., 1] > 0) - 0.020 * smooth(0.02, 0.15, L[..., 2]) * (L[..., 1] > 0)
        return L

    def tote_paint(c):
        canvas((0.155, 0.215, 0.250))(c)
        x, y, z = local(c, Ct, Rt)
        rear = y > 12
        edge = np.minimum(150 - np.abs(x), 132 - np.abs(z))
        seam(c, (edge - 12) * 0.001, along=(x + z) * 0.001, offset=0.0017)
        flap = smooth(-1.2, 1.2, z - 62) * rear
        relief(c, flap, 0.0016)
        seam(c, np.where(rear, z - 67, 1e3) * 0.001, 0.0010, 0.0006, along=x * 0.001)
        for kind, px, pz, r in (("rose", -92, 14, 33), ("pride", -22, 26, 25), ("bridge", 48, 12, 34), ("cat", 110, 30, 22), ("bolt", -104, -56, 23), ("hood", -44, -42, 34), ("pine", 24, -66, 26),
                                ("smile", 106, -42, 24)):
            relief(c, emblem(c, kind, x - px, z - pz, r, rear), 0.00035)
        box = smooth(44, 43, np.abs(x - 62)) * smooth(11, 10, np.abs(z + 100)) * rear
        c.blend(box, (0.96, 0.94, 0.88), 0.3)
        c.blend(text_mask(x - 62, z + 100, "KEEP PDX WEIRD", 7.5) * box, (0.78, 0.08, 0.16), 0.3)
        c.blend(text_mask(x, z - 92, "PORTLAND", 22) * flap, (0.95, 0.92, 0.82), 0.7)
    slab(s, Ct, 0.152, 0.134, [(0.004, -0.030), (0, 0.010), (0.006, 0.027), (0.018, 0.034)], "ChairParts", tote_paint, R=Rt, p=6, n=16, warp=bag, face=(6, 5), key="tote", px=(420, 120), face_px=(900, 800))
    pipe(s, [(0.090, 0.850, 0.315), (0.090, 0.985, 0.302), (0.090, 1.068, 0.258)], 0.0035, "ChairParts", webbing((0.13, 0.135, 0.15)), bend=0.04, n=4, key="totestrap", mirror=True, flat=4.0)

    j = Rigid("PowerChair_Joystick", (0.280, 0.780, -0.220))
    pod = STICK + [0, -0.024, 0.0]

    def pod_paint(c):
        plastic((0.075, 0.077, 0.083), 0.38)(c)
        x, y, z = local(c, pod)
        seam(c, (y + 4) * 0.001, 0.0008, 0.0010, stitch=False)
        for k, rgb in enumerate(((0.80, 0.10, 0.08), (0.85, 0.85, 0.85), (0.15, 0.50, 0.85))):
            d = np.hypot(x, z + 36 + 9.5 * k - 9.5)
            relief(c, smooth(3.9, 3.3, d) * (y > 10), 0.0007)
            c.blend(smooth(3.6, 3.2, d) * (y > 10), rgb, 0.4)
    slab(j, pod, 0.0290, 0.0540, [(0.007, -0.020), (0, -0.010), (0.001, 0.008), (0.007, 0.0185)], "ChairParts", pod_paint, p=4, n=12, face=(2, 4), key="pod", px=(260, 90), face_px=(200, 360))
    pipe(j, [(0.285, 0.716, -0.140), (0.283, 0.714, -0.185), (0.280, 0.726, -0.205)], 0.0090, "ChairParts", chrome, bend=0.02, n=5, key="podarm")
    lathe(j, STICK, (0, 1, 0), [(0.0215, -0.006), (0.0205, 0.001), (0.0150, 0.004), (0.0160, 0.008), (0.0090, 0.012), (0.0055, 0.024)], 10, "ChairParts", rubber, key="boot",
          px=(160, 90))
    lathe(j, STICK, (0, 1, 0), [(0.0055, 0.022), (0.0125, 0.027), (0.0155, 0.036), (0.0125, 0.045), (0, 0.0470)], 10, "ChairParts", plastic((0.06, 0.06, 0.065), 0.66), key="knob",
          px=(140, 70))

    def battery(c):
        z = (c.P[..., 2] - pod[2]) * 1000
        seg = smooth(0.0, 0.12, np.abs(((z + 22) / 8.8) % 1 - 0.5) * -1 + 0.42) * (np.abs(z) < 22)
        c.col[:] = (0.01, 0.05, 0.02)
        c.blend(seg, (0.10, 1.00, 0.28))
        c.rough[:] = 0.2
    gauge = lambda u, v: np.stack([np.full((len(v), len(u)), pod[0] + 0.0296), pod[1] - 0.001 + lerp(-0.0052, 0.0052, v)[:, None] * np.ones_like(u), pod[2] + lerp(-0.024, 0.024, u)[None] * np.ones((len(v), 1))], -1)
    j.add(gauge, 1, 1, "Emission", "Pelvis", face=(1, 0, 0), px=(200, 50), key="battery", paint=battery)
    slab(j, pod + [0.0, 0.0182, 0.0415], 0.0150, 0.0035, [(0, -0.001), (0.0008, 0.0014)], "Emission", glow((0.10, 1.00, 0.28)), p=5, n=8, key="ready", px=(70, 24))
    grey = lambda c: (plastic((0.12, 0.12, 0.13), 0.45)(c), c.blend(np.exp(-((c.V - 0.5) / 0.27) ** 8), (0.55, 0.56, 0.58), 0.3, 0.8))
    return [b, s, j, drive_wheel("Wheel_L", -1), drive_wheel("Wheel_R", 1)] + \
        [caster(f"Caster_{n}", x, z, 0.0650, 0.030, 0.158, 0.0165, grey) for n, x, z in
         (("FL", -0.240, -0.295), ("FR", 0.240, -0.295), ("RL", -0.200, 0.403), ("RR", 0.200, 0.403))]


# =====================================================================================================================
# 5. HOW THE RIDERS SIT: the reference for wheelchair_push & electric_chair_drive
# =====================================================================================================================

def rot_x(deg: float) -> np.ndarray:
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return np.array([[1.0, 0, 0], [0, c, -s], [0, s, c]])


def rot_y(deg: float) -> np.ndarray:
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return np.array([[c, 0, s], [0, 1.0, 0], [-s, 0, c]])


def hand_frame(side: int, fingers, palm) -> np.ndarray:
    """World rotation of a hand from the directions its fingers & palm point in."""
    y = -normed(np.array(fingers, float))
    x = -side * np.array(palm, float)
    x = normed(x - y * (x @ y))
    return np.stack([x, y, np.cross(x, y)], 1)


FIST = (float(JOINTS["Hand_R"][0] - GRIP[0]), float(GRIP[1] - JOINTS["Hand_R"][1]), 0.0)     # hand-local: towards the palm, along the fingers, to the back
PALM = (0.026, -0.072, -0.004)                                                 # the hollow of a hand that lies on something


@dataclass
class Seat:
    pelvis: Tuple[float, float, float]                                       # world position of the Pelvis joint
    torso: Tuple[float, float, float, float, float]                           # pitch of pelvis, spine, chest, neck, head in degrees, + leans back
    ankle: Tuple[float, float, float]                                        # right one; the left one is its mirror image
    toe_out: float
    hands: Dict[int, Tuple[Tuple[float, float, float], np.ndarray, Tuple[float, float, float]]]   # side -> (wrist, hand rotation, elbow direction)
    grip: Dict[int, Tuple[float, float, float]]                              # what each hand holds ...
    hold: Tuple[float, float, float]                                         # ... with this point of the hand, FIST or PALM
    cushion: float                                                           # height of the seat surface under the sit bones
    plate: float                                                             # top of the footplate
    back: float                                                              # z of the backrest's front at the lumbar
    clip: str

    def solve(self):
        """World rotation & position of every joint."""
        rest = {b["name"]: np.array(b["rest_pos"], float) for b in BONE_LIST}
        W, O = {}, {"Pelvis": np.array(self.pelvis, float)}
        W["Pelvis"] = rot_x(self.torso[0])
        for bone, parent, a in zip(("Spine", "Chest", "Neck", "Head"), ("Pelvis", "Spine", "Chest", "Neck"), self.torso[1:]):
            O[bone], W[bone] = O[parent] + W[parent] @ rest[bone], W[parent] @ rot_x(a)
        frame = lambda y, x: (lambda yy, xx: np.stack([xx, yy, np.cross(xx, yy)], 1))(normed(y), normed(x - normed(y) * (x @ normed(y))))

        def bend(a, b, l0, l1, pole):
            d = b - a
            r = min(np.linalg.norm(d), (l0 + l1) * 0.999)
            d = normed(d)
            q = (l0 ** 2 + r * r - l1 ** 2) / (2 * l0 * r)
            pole = normed(np.asarray(pole, float) - d * (np.asarray(pole, float) @ d))
            return a + l0 * (q * d + math.sqrt(max(0, 1 - q * q)) * pole)
        for s, n in ((-1, "L"), (1, "R")):
            hip = O["Pelvis"] + W["Pelvis"] @ rest[f"Thigh_{n}"]
            ankle = np.array(self.ankle) * [s, 1, 1]
            knee = bend(hip, ankle, 0.43, 0.415, (s * 0.05, 1, -1))
            X = np.array([1.0, 0, 0])
            O[f"Thigh_{n}"], O[f"Shin_{n}"], O[f"Foot_{n}"] = hip, knee, ankle
            W[f"Thigh_{n}"], W[f"Shin_{n}"], W[f"Foot_{n}"] = frame(hip - knee, X), frame(knee - ankle, X), rot_y(-s * self.toe_out)
            O[f"Shoulder_{n}"], W[f"Shoulder_{n}"] = O["Chest"] + W["Chest"] @ rest[f"Shoulder_{n}"], W["Chest"]
            sh = O[f"Shoulder_{n}"] + W["Chest"] @ rest[f"UpperArm_{n}"]
            wrist, Rh, pole = self.hands[s]
            wrist = np.array(wrist, float)
            elbow = bend(sh, wrist, 0.28, 0.255, pole)
            flex = np.cross(normed(sh - elbow), normed(wrist - elbow))         # axis of the elbow hinge
            x_ua = normed(flex) * np.sign(flex[0] or 1)
            W[f"UpperArm_{n}"] = frame(sh - elbow, x_ua)
            W[f"Forearm_{n}"] = frame(elbow - wrist, normed(normed(x_ua) + normed(Rh[:, 0])))
            O[f"UpperArm_{n}"], O[f"Forearm_{n}"], O[f"Hand_{n}"], W[f"Hand_{n}"] = sh, elbow, wrist, Rh
        return W, O

    def skin(self, verts, weights) -> np.ndarray:
        W, O = self.solve()
        R = np.stack([W[b] for b in BONES])
        T = np.stack([O[b] - W[b] @ JOINTS[b] for b in BONES])
        return np.einsum("nb,bij,nj->ni", weights, R, verts) + weights @ T

    def held(self, side: int) -> np.ndarray:
        """World position of the holding point of a hand."""
        W, O = self.solve()
        n = "Hand_L" if side < 0 else "Hand_R"
        return O[n] + W[n] @ (np.array(self.hold) * [-side, 1, 1])


def _wrist(grip, R, side, hold):
    return tuple(np.array(grip) - R @ (np.array(hold) * [-side, 1, 1]))


_RIM = {s: (s * PUSHRIM_X, WHEEL_Y + PUSHRIM_R * math.cos(0.10), WHEEL_Z - PUSHRIM_R * math.sin(0.10)) for s in (-1, 1)}
_KNOB = tuple(KNOB)
_STEER = hand_frame(1, (-0.10, -0.22, -0.97), (-0.35, -0.93, 0.18))
_REST = (-0.285, 0.768, -0.165)                                                # palm of the left hand, lying over the end of its armrest
_LIE = hand_frame(-1, (0.06, -0.12, -0.99), (0.0, -0.99, 0.12))
SEATS: Dict[str, Seat] = {
    "wheelchair": Seat(
        pelvis=(0.0, 0.641, 0.020), torso=(8.0, -7.0, -6.0, 2.0, 1.0), ankle=(0.098, 0.2055, -0.275), toe_out=3.0,
        hands={s: (_wrist(_RIM[s], np.eye(3), s, FIST), np.eye(3), (s * 0.75, 0.0, 1.0)) for s in (-1, 1)}, grip=_RIM, hold=FIST, cushion=0.4965, plate=0.1450, back=0.172, clip="wheelchair_push"),
    "electric_chair": Seat(
        pelvis=(0.0, 0.676, 0.040), torso=(10.0, -4.0, -3.0, -2.0, -1.0), ankle=(0.098, 0.2105, -0.305), toe_out=4.0,
        hands={1: (_wrist(_KNOB, _STEER, 1, PALM), _STEER, (0.30, -1.0, 0.65)), -1: (_wrist(_REST, _LIE, -1, PALM), _LIE, (-0.30, -1.0, 0.65))},
        grip={1: _KNOB, -1: _REST}, hold=PALM, cushion=0.5300, plate=0.1500, back=0.195, clip="electric_chair_drive"),
}


# =====================================================================================================================
# 6. HAIR & JEWELLERY
# =====================================================================================================================

def roots(value=0.80, grow=0.014, dark=0.42, **kw):
    """Strands whose first centimetre has grown out dark."""
    strands = paint_strands(value=value, **kw)

    def paint(c):
        strands(c)
        c.col *= (1 - dark * np.exp(-((c.V * c.lv) / grow) ** 2))[..., None]
    return paint


def split_dye(part: Part, patch) -> None:
    """Left half of a closed shell goes to the slot of the second colour."""
    drop = patch.drop
    both = lambda keep: (lambda u, v, P: (drop(u, v, P) if drop else np.zeros(u.shape, bool)) | (keep * P[..., 0] < 0))
    other = replace(patch, mat="HairSplit", drop=both(-1))
    patch.drop = both(1)
    part.patches.append(other)


def on_skull(head: Head, xmm: float, y: float, lift: float) -> np.ndarray:
    u, v = head.find(np.array([xmm]), np.array([y]))
    p = head.surf(u, v)[0, 0]
    return p + normed(p - SKULL) * lift


def hair_bob(head: Head, name="Hair_Bob", length=1.535, flare=0.0, choppy=0.5, split=False, seed=6) -> Part:
    """Chin-length bob with a fringe."""
    b = Part(name)
    rng = np.random.default_rng(seed)
    hair_cap(b, head, 11.0, 0.04)
    if split:
        split_dye(b, b.patches[-1])
    R = np.array([  # y, half width, front, back, half angle left open for the face
        (1.712, 0.0640, 0.074, 0.0900, 60), (1.684, 0.0860, 0.087, 0.1085, 62), (1.648, 0.1000, 0.088, 0.1150, 64), (1.606, 0.1030 + 0.2 * flare, 0.087, 0.1150, 64),
        (1.566, 0.1000 + 0.6 * flare, 0.087, 0.1080, 60), (length, 0.0940 + flare, 0.089, 0.1010, 54)])
    vk = (R[0, 0] - R[:, 0]) / (R[0, 0] - R[-1, 0])

    def curtain(side):
        def surf(u, v):
            y, w, f, bk, g = (curve(vk, R[:, k], v)[:, None] for k in range(5))
            t = np.clip((u[None] - 0.06) / 0.94, 0, 1)
            phi = np.radians(lerp(g, 180.0, t))
            s, c = superellipse(phi, 2.1)
            tuck = np.clip((0.06 - u) / 0.06, 0, 1)[None]
            d = 0.0034 * np.sin(phi * 10 + side + 2.0 * np.sin(v[:, None] * 6)) * smooth(0.15, 0.6, v)[:, None] - 0.010 * tuck
            d = d + (flare * 0.3 - 0.014 * (1 - 4 * flare)) * smooth(0.82, 1.0, v)[:, None]      # the ends turn under, or out
            ends = (0.0085 * np.sin(phi * 15 + side) + 0.0065 * np.sin(phi * 31 + 2)) * choppy * 1.6 * smooth(0.62, 1.0, v)[:, None]
            rear = 0.016 * smooth(0.4, 1.0, t) * smooth(0.6, 1, v)[:, None]                       # longer in front than at the nape
            z = np.where(c > 0, -(f + d - 0.004) * c, -(bk + d) * c)
            return np.stack([side * (w + d) * s, y + ends + rear, z + 0.004], -1)
        return surf
    for s in (-1, 1):
        b.add(curtain(s), 9, [0.02, 0.20, 0.42, 0.64, 0.84, 1.0], "HairSplit" if split and s < 0 else "Hair", "Head", face="axis", two_sided=True, px=(420, 460), key="curtain",
              paint=roots(0.80, 0.020, 0.30, length=90))

    def fringe(u, v):
        x = lerp(-63.0, 63.0, u)
        top, low = 1.7150 - 0.00010 * np.abs(x), 1.6560 + 0.0035 * np.sin(x * 0.33) * choppy - 0.0190 * np.clip(np.abs(x) / 63, 0, 1) ** 5
        uu, _ = head.find(x, np.full_like(x, 1.68))
        Y = head._rows_at(uu)[1]
        out = np.empty((len(v), len(u), 3))
        for i in range(len(u)):
            yy = lerp(top[i], low[i], v)
            out[:, i] = head.surf(uu[i:i + 1], np.interp(yy, Y[:, i], HEAD_VS))[:, 0]
        return out + normed(out - SKULL) * (lerp(0.0105, 0.0070, v)[:, None] + 0.0012 * np.sin(x * 0.55)[None])[..., None]
    b.add(fringe, 14, 3, "Hair", "Head", face=(0, 0.2, -1), px=(330, 220), key="fringe", paint=roots(0.80, 0.012, 0.30, length=60))
    if split:
        split_dye(b, b.patches[-1])
    for x in np.linspace(-44, 44, 9):                                          # loose points in front of it
        lean = rng.normal(0, 3.0)
        lock(b, on_skull(head, x * 0.92, 1.7120, 0.0085), on_skull(head, x + lean, 1.6500 + rng.uniform(-0.004, 0.005) * (1 + choppy), 0.0085), normed(np.array([x * 0.004, 0.3, -1])) * 0.0055,
             0.0068 + rng.uniform(0, 0.002), n=3, thick=0.28, key="point")
        if split and x < 0:
            b.patches[-1].mat = "HairSplit"
    for s in (-1, 1):                                                          # strands that frame the cheeks
        for x0, y0, z0, dy in ((0.0740, 1.668, -0.046, -0.120), (0.0885, 1.664, -0.026, -0.138)):
            lock(b, (s * x0, y0, z0), (s * (x0 + 0.002 + flare), y0 + dy * lerp(0.9, 1.05, choppy), z0 - 0.010), (s * 0.006, 0, -0.004), 0.0085, n=3, thick=0.3, key="sweep")
            if split and s < 0:
                b.patches[-1].mat = "HairSplit"
    return b


def hair_undercut(head: Head) -> Part:
    """Clippered sides with two razor lines; everything on top is swept over to the right."""
    b = Part("Hair_Undercut")
    rng = np.random.default_rng(31)
    edge = lambda P: 1.690 - 0.016 * smooth(0.02, 0.09, P[..., 2])
    mass = lambda P: smooth(-0.005, 0.005, P[..., 1] - edge(P))

    def thick(P):
        x, z = P[..., 0], P[..., 2]
        return lerp(1.5, 13 + 9 * smooth(0.04, -0.07, z) + 4 * smooth(-0.03, 0.03, x), mass(P))

    def paint(c):
        paint_strands(0.16, length=46)(c)
        on = smooth(0.2, 0.8, mass(c.P))
        h, col, ao = c.height.copy(), c.col.copy(), c.ao.copy()
        stub = c.noise(0.55)
        fade = smooth(1.560, 1.680, c.P[..., 1])
        c.height[:] = lerp(0.00009 * stub, h, on)
        c.col[:] = lerp(np.array((0.64, 0.63, 0.62)) * (0.58 + 0.34 * fade + 0.10 * stub)[..., None], col, on[..., None])
        c.ao[:] = lerp(1.0, ao, on)
        left = smooth(-0.045, -0.055, c.P[..., 0]) * smooth(0.075, 0.060, c.P[..., 2]) * smooth(-0.045, -0.030, c.P[..., 2])
        for k in (0, 1):
            d = (c.P[..., 1] - 1.664 - 0.011 * k + 0.16 * c.P[..., 2]) * 1000
            c.blend(np.exp(-(d / 1.3) ** 4) * left * (1 - on), (0.98, 0.95, 0.92))
        c.ao *= 1 - 0.55 * np.exp(-((c.P[..., 1] - edge(c.P) + 0.004) / 0.005) ** 2)
    s = hair_shell(b, head, thick, nu=28, rows=[1.556, 1.580, 1.606, 1.632, 1.656, 1.672, 1.681, 1.689, 1.698, 1.710, 1.722, 1.731, 1.7372, 1.740], paint=paint,
                   lumps=lambda u, v, P: 2.2 * np.sin(u * TAU * 9 + 7 * v) * mass(P), px=(900, 460))
    V = lambda x, y: (lambda uv: s(*uv)[0, 0])(head.find(np.array([x]), np.array([y])))
    for k, x in enumerate(np.linspace(-38, 34, 12)):                           # the fringe falls across the brow
        w = k / 11
        p = V(x, 1.7080 - 0.00005 * abs(x)) + [-0.003, -0.002, 0.004]
        q = on_skull(head, lerp(6, 58, w), lerp(1.664, 1.628, w ** 1.3) + rng.normal(0, 0.003), 0.012 + 0.004 * (1 - w))
        lock(b, p, q, np.array([0.006, 0.019, -0.020]) * lerp(1.0, 0.8, w), 0.0120 + rng.uniform(0, 0.003), n=4, thick=0.42, key="sweep")
    for k in range(10):                                                        # lifted texture on top
        a, tilt = rng.uniform(-0.5, 0.2), lerp(-0.62, 0.85, k / 9)
        d = lambda q, t: normed(np.array([math.sin(q), math.cos(q) * math.cos(t), math.sin(t) * math.cos(q)]))

        def crown(q, t, lift):
            o, e = SKULL + [0, 0.02, 0], d(q, t)
            r = np.array([0.0735, 0.0800, 0.0930]) + 0.0165
            return o + e / np.linalg.norm(e / r) + e * lift
        p, q = crown(a, tilt, -0.008), crown(a + 0.50, tilt + rng.normal(0, 0.10), 0.0045)
        lock(b, p, q, normed(0.5 * (p + q) - SKULL) * 0.0100, 0.0125, n=3, thick=0.30, key="lift")
    return b


def hair_space_buns(head: Head) -> Part:
    b = Part("Hair_SpaceBuns")
    hair_cap(b, head, 7.0, 0.0)
    for s in (-1, 1):
        ax = normed(np.array([s * 0.62, 0.78, 0.10]))
        C = np.array([s * 0.0530, 1.7360, 0.0100])
        e1 = normed(np.cross(ax, [0, 0, 1.0]))
        e2 = np.cross(ax, e1)

        def bun(u, v, C=C, ax=ax, e1=e1, e2=e2, s=s):
            a, lat = TAU * u, np.pi * (v - 0.5)
            r = 0.0315 * np.cos(lat) ** 0.72
            rad = r[:, None] * (1 + 0.085 * np.sin(5 * (a[None] + s * 2.1 * v[:, None])))
            h = 0.0250 * np.sin(lat) + 0.018
            return C + rad[..., None] * (np.cos(a)[:, None] * e1 + np.sin(a)[:, None] * e2)[None] + ax * h[:, None, None]
        b.add(bun, 14, [0.0, 0.16, 0.34, 0.50, 0.66, 0.84, 1.0], "Hair", "Head", wrap=True, pole_lo=True, pole_hi=True, px=(300, 190), key=f"bun{s}", paint=paint_strands(0.55 * s, 0, 50))
        ring_ = [C + ax * 0.000 + 0.0235 * (math.cos(t) * e1 + math.sin(t) * e2) for t in np.linspace(0, TAU, 13)]
        b.add(grid_tube(ring_, 0.0060, 0.0060, ref=tuple(ax)), 5, 12, "Trim", "Head", wrap=True, px=(40, 160), key="scrunchie",
              paint=lambda c: (webbing((0.86, 0.20, 0.50))(c), relief(c, np.sin(TAU * c.V * 26) * 0.5 + 0.5, 0.0012)))
        for x0, x1, y1, w, bow in ((8, 60, 1.640, 0.0095, 0.0055), (12, 69, 1.575, 0.0070, 0.0060)):    # long pieces left out in front
            tip = on_skull(head, s * x1, max(y1, 1.60), 0.006)
            tip[1] = y1
            lock(b, on_skull(head, s * x0, 1.7130, 0.005), tip, (s * bow, 0.0085, -0.0125), w, n=5, thick=0.3, key="sweep")
        for k, x in enumerate((20, 34, 46)):                                   # baby hairs
            lock(b, on_skull(head, s * x, 1.7030 - 0.0022 * k, 0.001), on_skull(head, s * (x + 9), 1.6900 - 0.004 * k, 0.0015), (0, 0.001, -0.002), 0.0022, n=2, key="baby")
    return b


TITANIUM, GOLD, DARK_STEEL = (0.80, 0.81, 0.84), (0.98, 0.76, 0.36), (0.44, 0.44, 0.48)


def jewel(rgb):
    def paint(c):
        c.col[:] = rgb
        c.rough[:] = 0.14
        c.metal[:] = 0.96
    return paint


def bead(part: Part, p, r: float, rgb, key: str) -> None:
    def surf(u, v):
        a, lat = TAU * u, np.pi * (v - 0.5)
        return np.asarray(p, float) + r * np.stack([np.cos(lat)[:, None] * np.cos(a), np.sin(lat)[:, None] * np.ones_like(a), np.cos(lat)[:, None] * np.sin(a)], -1)
    part.add(surf, 6, 4, "PiercingMetal", "Head", wrap=True, pole_lo=True, pole_hi=True, px=(30, 20), key=key, paint=jewel(rgb))


def wire(part: Part, C, e1, e2, R: float, r: float, t0: float, t1: float, n: int, rgb, key: str) -> np.ndarray:
    """An arc of round wire in the plane of e1 & e2. Returns its two ends."""
    C, e1, e2 = (np.asarray(a, float) for a in (C, e1, e2))
    nz = np.cross(e1, e2)

    def surf(u, v):
        t, a = np.radians(lerp(t0, t1, v)), TAU * u
        rad = np.cos(t)[:, None] * e1 + np.sin(t)[:, None] * e2
        return C + rad[:, None] * (R + r * np.cos(a))[None, :, None] + nz * (r * np.sin(a))[None, :, None]
    part.add(surf, 5, n, "PiercingMetal", "Head", wrap=True, px=(24, 70), key=key, paint=jewel(rgb), cap_lo=t1 - t0 < 359, cap_hi=t1 - t0 < 359)
    return np.stack([C + R * (math.cos(math.radians(t)) * e1 + math.sin(math.radians(t)) * e2) for t in (t0, t1)])


def surface(head: Head, xmm: float, y: float) -> Tuple[np.ndarray, np.ndarray]:
    """Point & outward normal of the face."""
    q = lambda x, yy: head.surf(*head.find(np.array([x]), np.array([yy])))[0, 0]
    p = q(xmm, y)
    n = normed(np.cross(q(xmm + 0.8, y) - q(xmm - 0.8, y), q(xmm, y + 0.0008) - q(xmm, y - 0.0008)))
    return p, n if n @ (p - SKULL) > 0 else -n


def eye_corners(part: Part, head: Head) -> None:
    """Closes the slit between eyeball & nose, through which bright hair behind the head would show from the side."""
    z = head.eye_c[2]

    def wall(u, v):
        return np.stack([np.full((len(v), len(u)), 0.0143), EYE_Y + lerp(-0.0085, 0.0085, v)[:, None] * np.ones_like(u), lerp(z - 0.0085, z + 0.0060, u)[None] * np.ones((len(v), 1))], -1)
    part.add(wall, 1, 1, "Skin", "Head", face=(1, 0, 0), px=(20, 20), key="corner", paint=plain((0.62, 0.34, 0.32), 0.35), mirror=True)


def nose_piercing(head: Head, full=True) -> Part:
    """Septum horseshoe with two beads & a stud in the right nostril; `full` adds a hoop in the left one & a barbell through the brow."""
    b = Part("NosePiercing")
    mid = head.surf(np.array([0.5]), HEAD_VS[[ROW["subnasale"], ROW["under_tip"], ROW["tip"]]])[:, 0]
    root = lerp(mid[0], mid[1], 0.85) * [0, 1, 1]
    down = normed(np.array([0, -1.0, -0.22]))
    R = 0.0052
    C = root + down * (R - 0.0019) + [0, 0, -0.0006]
    ends = wire(b, C, down, (1.0, 0, 0), R, 0.00082, 32, 328, 13, TITANIUM, "septum")
    for p in ends:
        bead(b, p, 0.00170, GOLD, "goldbead")
    nw = head.f.nose_w
    if full:                                                                   # the rim of the left wing lies within the hoop
        p, n = surface(head, -15.2 * nw, CHIN_Y + 0.0690)
        out = normed(n * [1, 0, 1])
        wire(b, p - out * 0.0016 + [0, -0.0016, 0], out, (0, 1.0, 0), 0.0044, 0.00062, -180, 180, 12, GOLD, "nostril")
    p, n = surface(head, 15.0 * nw, CHIN_Y + 0.0745)
    bead(b, p + n * 0.0006, 0.00150, TITANIUM, "bead")
    if full:
        y = EYE_Y + head.f.brow_y * 0.001
        for yy in (y + 0.0155, y + 0.0268):
            p, n = surface(head, 44.0, yy)
            bead(b, p + n * 0.0011, 0.00165, TITANIUM, "bead")
    return b


def ear_jewelry(body: Part) -> Part:
    """Flared tunnels in both lobes, two hoops along each helix & a larger one below the left ear."""
    b = Part("EarJewelry")
    ear = next(p for p in body.patches if p.key == "ear")
    E = lambda u, v: ear.surf(np.array([u % 1.0]), np.array([v]))[0, 0]
    mirror = np.array([-1.0, 1, 1])
    top, low = E(0.25, 0.83), E(0.75, 0.83)
    up = normed(top - low)
    out = normed(np.asarray(ear.face, float))
    fwd = normed(np.cross(up, out))
    lobe = E(0.735, 0.52) + out * 0.0012
    for s in (1, -1):
        m = np.ones(3) if s > 0 else mirror
        o, f_ = out * m, fwd * m

        def tunnel(u, v, o=o, f_=f_, c=lobe * m):
            r = np.interp(v, np.linspace(0, 1, 5), [0.0054, 0.0068, 0.0070, 0.0058, 0.0050])
            h = np.interp(v, np.linspace(0, 1, 5), [-0.0030, -0.0006, 0.0012, 0.0018, -0.0016])
            a = TAU * u
            return c + r[:, None, None] * (np.cos(a)[:, None] * f_ + np.sin(a)[:, None] * normed(np.cross(o, f_)))[None] + h[:, None, None] * o
        b.add(tunnel, 14, 4, "PiercingMetal", "Head", wrap=True, px=(90, 40), key="tunnel", paint=jewel(DARK_STEEL))
        well = lambda u, v, o=o, c=lobe * m, t=tunnel: lerp(c - o * 0.0010, t(u, np.array([0.96]))[0], v[:, None, None])
        b.add(well, 14, 1, "PiercingMetal", "Head", wrap=True, pole_lo=True, face=tuple(o), px=(30, 12), key="well", paint=plain((0.030, 0.028, 0.030), 0.9))
        for a in (0.36, 0.43):                                                 # hoops through the helix
            p = E(a, 0.80) * m
            r = normed((E(a, 0.80) - E(0.45, 0.10)) * m * [1, 1, 1])
            r = normed(r - o * (r @ o))
            wire(b, p + r * 0.0012, r, o, 0.0042, 0.00060, -180, 180, 12, TITANIUM, "helix")
        if s < 0:
            d = -normed(up * m)
            wire(b, (lobe * m) + d * 0.0215, d, f_, 0.0150, 0.00085, -180, 180, 22, TITANIUM, "hoop")
    return b


# =====================================================================================================================
# 7. THE RIDERS
# =====================================================================================================================

def hoodie_cloth(rgb):
    def paint(c):
        cloth_jersey(c, rgb)
        c.col *= (1 + 0.10 * c.noise(0.9, 3))[..., None]
    return paint


def build_wheelchair(spec: CitizenSpec, head: Head) -> List[Part]:
    b = Part("CitizenBody")
    add_head(b, head)
    eye_corners(b, head)
    add_hands(b, 1.0)
    R = scaled_rings(_JACKET_RINGS, 0.985, 0.985)
    R[0] = (0.876, 0.1795, 0.124, 0.1420, 2.35, 0)                              # short: it must not bunch up on the cushion
    R[1] = (0.892, 0.1790, 0.124, 0.1410, 2.35, 0)
    sh = Shell(R)
    gap = lambda v: curve([0, 0.12, 0.45, 0.72, 0.90, 1.0], [24, 21, 16, 18, 29, 35], v)

    def taped(c):
        y = c.P[..., 1]
        for s in (-1, 1):                                                      # reflective piping over the shoulders
            c.blend(np.exp(-(((y - 1.285 - 0.05 * np.cos(TAU * c.U)) * 1000) / 2.2) ** 4) * 0.5, (0.99, 0.99, 0.98), 0.25)
    vs = np.array([0.0, 0.040] + [sh.v_of(y) for y in (0.935, 0.995, 1.060, 1.130, 1.205, 1.275, 1.338, 1.388, 1.422, 1.450)] + [1.0])
    us = np.concatenate([[0, 0.030], np.linspace(0.030, 0.970, 20)[1:-1], [0.970, 1.0]])
    b.add(open_front(sh, gap), us, vs, "Jacket", "torso", face="axis", px=(1060, 640), paint=paint_jacket(sh, cloth_shell, taped))
    b.add(lambda u, v: sh.at(gap(v)[:, None] + 0.5 + 26 * u[None], v[:, None], -0.0085), 2, 8, "Trim", "torso", face=(0, 0, 1), px=(90, 300), key="lining",
          paint=plain((0.16, 0.165, 0.18), 0.6, 0, 0.0001), mirror=True)
    fleece = hoodie_cloth((0.50, 0.235, 0.215))

    def front(c):
        fleece(c)
        folds(c, 60, 80, 0.0017)
        x, y = -c.P[..., 0] * 1000, (c.P[..., 1] - 1.235) * 1000
        ink = text_mask(x, y - 24, "PDX", 30)
        c.blend(0.85 * ink * (c.noise(1.2) > -1.1), (0.92, 0.89, 0.80), 0.7)
        c.blend(0.80 * text_mask(x, y + 2, "ROSE CITY", 9), (0.92, 0.89, 0.80), 0.7)
        pocket = np.maximum(np.abs(x) - 84 + 0.35 * np.clip(y + 120, 0, 90), np.abs(y + 145) - 62)      # kangaroo pocket
        relief(c, smooth(1.0, -1.0, pocket), 0.0022)
        seam(c, (pocket + 6) * 0.001, along=(x + y) * 0.001, offset=0.0015)
    under_shirt(b, shirt_rings(R, 0.011), front, y0=0.905, phi=60, rows=7)
    collar(b, sh, cloth_shell, stand=0.036, fall=0.030, phi0=36, spread=32, out=0.010)
    draped_hood(b, cloth_shell, 1.05)
    b.patches[-1].us, b.patches[-1].vs = np.linspace(0, 1, 9), np.linspace(0, 1, 13)
    b.patches[-1].mat, b.patches[-1].paint = "Trim", lambda c: (fleece(c), folds(c, 60, 46, 0.0030), seam(c, (c.V - 0.5) * c.sv, along=c.U * c.lu))
    front_zip(b, sh, gap)
    pg = pad_grid()

    def flap(c):
        cloth_shell(c)
        e = np.minimum(np.minimum(c.U, 1 - c.U) * c.lu, np.minimum(c.V, 1 - c.V) * c.lv)
        seam(c, e - 0.007, along=c.U * c.lu + c.V * c.lv, offset=0.0015)
    b.add(on_shell(sh, 32, 64, 0.955, 1.025, 0.0065), pg, pg, "Jacket", "torso", face=(0.5, 0, -1), px=(130, 90), key="flap", paint=flap, mirror=True)
    for s in (-1, 1):
        b.add(strap_path(sh, [(s * 15, 1.440), (s * 11, 1.395), (s * 9, 1.345), (s * 10, 1.300)], 0.0048, 0.0048, 0.0010), 4, 3, "Trim", "torso", wrap=True, px=(20, 200), key="cord",
              paint=webbing((0.90, 0.88, 0.83)))
    sleeve(b, cloth_shell, cuff="tab", rows=[0, 0.045, 0.11, 0.19, 0.31, 0.44, 0.54, 0.63, 0.75, 0.88, 1.0])
    trousers(b, cloth_denim, hip=0.975, thigh=0.965, calf=0.96, hem=0.97, break_=0.8, top=0.92)
    footwear(b, "sneaker")
    return [b, hair_short(head, 21.0, 4.5, 11.0, 17), hair_bob(head), beanie(head, 0.012), glasses(head, (0.07, 0.10, 0.17), 24.0, 20.0, 2.5), nose_piercing(head, full=False)] + wheelchair()


def build_electric(spec: CitizenSpec, head: Head) -> List[Part]:
    b = Part("CitizenBody")
    add_head(b, head)
    eye_corners(b, head)
    add_hands(b, 0.98)
    R = scaled_rings(_JACKET_RINGS, 1.0, 1.0)
    R[0] = (0.876, 0.1820, 0.130, 0.1440, 2.35, 0)
    R[1] = (0.892, 0.1830, 0.131, 0.1440, 2.35, 0)
    sh = Shell(R)
    gap = lambda v: curve([0, 0.5, 0.70, 0.88, 1.0], [1.6, 1.6, 7, 23, 33], v)

    def yoke(c):                                                               # nylon shoulders & chest panel over deep fleece
        y = c.P[..., 1]
        on = smooth(1.284, 1.290, y + 0.018 * np.cos(TAU * c.U * 2))
        c.rough[:] = lerp(c.rough, 0.50, on)
        c.height *= (1 - 0.8 * on).astype(np.float32)
        c.col *= (1 - 0.30 * on)[..., None]
        seam(c, y - 1.287 + 0.018 * np.cos(TAU * c.U * 2), 0.0014, 0.0014, along=c.U * c.lu)
    vs = np.array([0.0, 0.040] + [sh.v_of(y) for y in (0.935, 0.995, 1.060, 1.130, 1.205, 1.275, 1.338, 1.388, 1.422, 1.450)] + [1.0])
    us = np.concatenate([[0, 0.030], np.linspace(0.030, 0.970, 23)[1:-1], [0.970, 1.0]])
    b.add(open_front(sh, gap, 0.008), us, vs, "Jacket", "torso", face="axis", px=(1060, 640), paint=paint_jacket(sh, cloth_fleece, yoke))
    front_zip(b, sh, gap, 0.01, 0.985, 3.2)
    collar(b, sh, cloth_fleece, stand=0.044, fall=0.006, phi0=33, spread=28, out=0.0060, droop=0.006)

    def oxford(c):                                                             # blue check shirt
        cloth_jersey(c, (0.80, 0.84, 0.90))
        a, q = _thread(c, 11, 11)
        for t, k in ((a, 0.55), (q, 0.45)):
            c.blend(smooth(0.80, 0.92, np.cos(t)) * k, (0.20, 0.33, 0.58))
        x = (c.U - 0.5) * c.su
        seam(c, np.abs(x) - 0.014)
        for k in range(4):
            d = np.hypot(x, (1 - c.V) * c.lv - 0.030 - 0.062 * k)
            relief(c, smooth(0.0056, 0.0046, d), 0.0012)
            c.blend(smooth(0.0056, 0.0050, d), (0.93, 0.92, 0.88), 0.25)
    under = under_shirt(b, shirt_rings(R, 0.012), oxford, phi=46, rows=8, y0=1.16, neck=False)
    collar(b, under, oxford, stand=0.026, fall=0.050, phi0=12, spread=32, out=0.001, mat="Trim", droop=0.028)
    pg = pad_grid()
    b.add(on_shell(sh, 42, 53, 0.945, 1.065, 0.0035, skew=-9), pg, pg, "Trim", "torso", face=(0.5, 0, -1), px=(50, 120), key="pocketzip", paint=zipper, mirror=True)

    def badge(c):
        c.col[:] = (0.13, 0.20, 0.18)
        x, y = -(c.P[..., 0] - c.P[..., 0].mean()) * 1000, (c.P[..., 1] - c.P[..., 1].mean()) * 1000
        emblem(c, "pine", x, y, 15.5)
        c.rough[:] = 0.8
    b.add(on_shell(sh, -47, -31, 1.215, 1.255, 0.0045), pg, pg, "Trim", "torso", face=(-0.3, 0, -1), px=(110, 90), key="badge", paint=badge)
    sleeve(b, cloth_fleece, rad=0.985, cuff="knit")
    trousers(b, cloth_chino, hip=0.985, thigh=0.985, calf=1.0, hem=1.02, crease=True, break_=0.8, top=0.92)
    footwear(b, "chelsea")
    return [b, hair_short(head, 14.0, 7.0, 4.0, 8), hair_bun(head), beanie(head, 0.006), glasses(head, (0.20, 0.13, 0.075), 24.5, 19.0, 2.5)] + power_chair()


# =====================================================================================================================
# 8. THE ALT PORTLANDER
# =====================================================================================================================

def _ink(c, mask, rgb=(0.115, 0.150, 0.165), a=0.80) -> None:
    c.blend(np.clip(mask, 0, 1) * a * (0.94 + 0.05 * c.noise(1.0)), rgb)


def tattoo_sleeve(side: int):
    """Botanical linework on the right arm, mountains & forest on the left."""
    def paint(c):
        skin_base(c)
        y = (c.P[..., 1] - 0.980) * 1000
        ang = np.arctan2((c.P[..., 2] + 0.0), (c.P[..., 0] * side - 0.2000))    # 0 faces outwards
        arc = ang * 36.0                                                        # millimetres around the arm
        line = lambda d, w=0.55: smooth(w + 0.35, w - 0.15, np.abs(d))
        for yy, w in ((74, 1.9), (69, 0.5), (-88, 0.5), (-92, 1.5)):             # bands at elbow & wrist
            _ink(c, line(y - yy, w))
        if side > 0:
            for cx, cy, r in ((2, 30, 21), (-10, -36, 17), (58, 2, 18), (-62, 14, 18)):
                x, q = arc - cx, y - cy
                d, a = np.hypot(x, q), np.arctan2(q, x)
                petal = r * (0.86 + 0.14 * np.abs(np.cos(2.5 * a + cx)))
                _ink(c, line(d - petal, 0.6))
                _ink(c, line(np.sin(1.5 * a + d / r * 9.0) * 3.0, 0.5) * (d < petal * 0.92))
                c.blend(0.42 * smooth(petal, petal * 0.4, d), (0.80, 0.16, 0.22))
                for k in range(3):                                             # leaves around every rose
                    b = TAU * k / 3 + cx
                    lx, ly = (x * math.cos(b) + q * math.sin(b) - 1.45 * r) / (0.50 * r), (-x * math.sin(b) + q * math.cos(b)) / (0.22 * r)
                    e = lx * lx + ly * ly
                    _ink(c, line((e - 1) * 3.0, 0.5) + line(ly * 3, 0.3) * (e < 1))
                    c.blend(0.45 * (e < 1), (0.16, 0.44, 0.28))
            _ink(c, line(arc - 30 - 12 * np.sin(y / 17), 0.5) + line(arc + 36 - 10 * np.sin(y / 15 + 1), 0.5))
        else:
            ridge = lambda base, h, f, p: base + h * np.abs(((arc / f + p) % 1) * 2 - 1) + 2.0 * np.sin(arc * 0.7)
            peak = ridge(18, 34, 74, 0.5)
            _ink(c, line(y - peak, 0.7))
            _ink(c, (y < peak) * smooth(0.55, 0.85, np.sin(arc * 1.1 + y * 0.9)) * smooth(-8, 20, y - peak + 26) * 0.7)
            _ink(c, line(y - ridge(6, 20, 47, 0.1), 0.5))
            for k in range(3):                                                 # three ranks of firs
                t = arc / (9.5 + 2 * k) + 0.37 * k
                tree = (1 - np.abs((t % 1) * 2 - 1)) * (19 + 5 * np.sin(np.floor(t) * 2.1)) - 20 - 15 * k
                _ink(c, smooth(0.6, -0.6, y - tree) * (y > -36 - 15 * k) * (0.60 + 0.15 * k))
            moon = np.hypot(arc + 6, y - 58)
            _ink(c, line(moon - 8.5, 0.6) + (moon < 8.5) * (np.hypot(arc + 9.5, y - 59.5) > 7.5) * 0.8)
            _ink(c, smooth(0.965, 0.985, np.sin(arc * 0.55 + 1) * np.sin(y * 0.52 + arc * 0.13)) * (y > peak + 5) * (y < 66))
            _ink(c, line(y + 78 - 2.2 * np.sin(arc / 3.2), 0.5) + line(y + 73 - 2.2 * np.sin(arc / 3.2 + 1), 0.5))
        c.height += (0.00022 * np.exp(-(np.abs(c.noise(30, 40)) / 0.10) ** 2)).astype(np.float32)
    return paint


def rolled_arms(b: Part) -> None:
    """Jacket sleeves pushed up below the elbow with turned cuffs, and bare tattooed forearms."""
    end = 1.040
    C = np.array([(0.139, 1.361, 0.006), (0.171, 1.358, 0.005), (0.1925, 1.341, 0.003), (0.2025, 1.303, 0.001), (0.2030, 1.230, 0.002), (0.2010, 1.150, 0.005), (0.2000, 1.100, 0.006), (0.2000, end, 0.003)])
    A = np.array([0.044, 0.051, 0.0565, 0.0580, 0.0565, 0.0545, 0.0540, 0.0530])
    Z = np.array([0.057, 0.066, 0.0690, 0.0655, 0.0615, 0.0585, 0.0580, 0.0570])
    vk = np.array([0, 0.07, 0.17, 0.29, 0.50, 0.72, 0.86, 1.0])
    drape = lambda a, v: 0.0030 * np.sin(v * 30 + 1.2 * np.sin(a)) * smooth(0.55, 0.85, v)

    def denim(c):
        cloth_denim(c)
        folds(c, 58, 30, 0.0019, smooth(0.15, 0.40, c.V))
        seam(c, (np.abs(c.U - 0.5)) * c.lu)
        seam(c, c.P[..., 1] - 1.338 + 0.05 * (np.abs(c.P[..., 0]) - 0.19), along=c.U * c.lu)
    surf = grid_tube(C, A, Z, p=2.05, vk=vk, deform=drape, a0=math.pi)
    b.add(surf, 12, [0, 0.07, 0.15, 0.25, 0.37, 0.49, 0.60, 0.70, 0.79, 0.89, 1.0], "Jacket", "arm_r", wrap=True, px=(360, 330), key="sleeve", paint=denim, mirror=True)

    def cuff(u, v):
        t = np.linspace(0, 1, 6)
        k, h = np.interp(v, t, [1.00, 1.11, 1.13, 1.09, 0.96, 0.80]), np.interp(v, t, [0.036, 0.032, 0.004, -0.008, -0.007, 0.016])
        s, c = superellipse(TAU * u, 2.05)
        return np.stack([0.2000 + 0.0535 * k[:, None] * s, (end + h)[:, None] * np.ones_like(s), 0.003 - 0.0575 * k[:, None] * c], -1)

    def wrong_side(c):                                                         # the pale back of the denim
        cloth_denim(c)
        c.col *= 1.10
        seam(c, (c.V - 0.30) * c.lv, along=c.U * c.lu)
        folds(c, 30, 18, 0.0009)
    b.add(cuff, 12, 5, "Jacket", "arm_r", wrap=True, px=(330, 110), key="cuff", paint=wrong_side, mirror=True)
    F = np.array([(0.2000, 1.075, 0.005), (0.2000, 1.030, 0.002), (0.2000, 0.985, 0.000), (0.2000, 0.935, -0.001), (0.2000, 0.896, 0.000)])
    for s, tag in ((1, "arm_r"), (-1, "arm_l")):
        arm = grid_tube(F, [0.0400, 0.0405, 0.0370, 0.0285, 0.0236], [0.0430, 0.0440, 0.0405, 0.0325, 0.0278], p=2.1, a0=math.pi)
        b.add(lambda u, v, arm=arm, s=s: arm(u, v) * [s, 1, 1], 12, 6, "Skin", tag, wrap=True, px=(330, 300), key=f"forearm{s}", paint=tattoo_sleeve(s))


def doc_boots(b: Part) -> None:
    """Eight-eye boots: the hiker last with a smooth polished upper, air-cushioned sole & yellow welt stitching."""
    first = len(b.patches)
    footwear(b, "hiker")

    def upper(c):
        leather(c, 0.30)
        t = np.clip((0.071 - c.P[..., 2]) / 0.285, 0, 1)
        off = np.abs(c.U - 0.5)
        stay = smooth(0.060, 0.066, off) * (1 - smooth(0.118, 0.124, off)) * smooth(0.50, 0.54, c.V)
        relief(c, stay, 0.0010)
        seam(c, np.where(c.V > 0.5, off - 0.124, 1.0) * c.su, 0.0008, 0.0005, offset=0.0016)
        seam(c, (t - 0.47 + 0.10 * (c.V - 0.4)) * 0.285, 0.0009, 0.0010, offset=0.0018)
        c.blend((1 - smooth(0.055, 0.062, off)) * smooth(0.52, 0.56, c.V) * 0.45, (0.45, 0.44, 0.43), 0.6)
        for vv in np.linspace(0.60, 0.97, 7):
            d = np.hypot((off - 0.085) * c.su, (c.V - vv) * c.sv)
            c.blend(smooth(0.0036, 0.0030, d), (0.66, 0.64, 0.60), 0.25, 0.9)
            c.blend(smooth(0.0021, 0.0017, d), (0.04, 0.04, 0.04))
        c.height += (0.0010 * np.exp(-((t - 0.64 + 0.012 * c.noise(24)) / 0.013) ** 2) * smooth(0.3, 0.6, c.V)).astype(np.float32)
        c.ao *= lerp(0.55, 1.0, smooth(0.0, 0.10, c.V))

    def sole(c):
        c.col[:] = (0.20, 0.135, 0.075)                                        # amber translucent rubber
        c.rough[:] = 0.42
        low = 1 - smooth(0.28, 0.36, c.V)
        tread = smooth(-0.2, 0.2, np.sin(c.U * TAU * 40))
        c.height -= (0.0017 * tread * low).astype(np.float32)
        for v0 in (0.40, 0.48, 0.56):                                          # grooved side wall
            c.height -= (0.0011 * np.exp(-((c.V - v0) / 0.018) ** 2)).astype(np.float32)
        welt = smooth(0.66, 0.70, c.V)
        c.blend(welt, (0.055, 0.050, 0.048), 0.5)
        dash = smooth(-0.35, 0.05, np.sin(TAU * c.U * round(c.lu / 0.0062)))
        stitch = np.exp(-((c.V - 0.83) * c.lv / 0.0014) ** 4) * dash
        c.blend(stitch, (0.98, 0.80, 0.10), 0.6)
        relief(c, stitch, 0.0007)
    for p in b.patches[first:]:
        if p.key == "shoe":
            p.paint = upper
        elif p.key == "outsole":
            p.paint = sole
        elif p.key == "lace":
            p.paint = webbing((0.055, 0.055, 0.06))

    def shaft(u, v):
        a = TAU * u
        y, k = np.interp(v, [0, 0.8, 1], [0.148, 0.184, 0.187]), np.interp(v, [0, 0.8, 1], [0.975, 0.945, 0.86])
        return np.stack([0.0955 + 0.046 * k[:, None] * np.sin(a), y[:, None] * np.ones_like(a), 0.006 + 0.055 * k[:, None] * np.cos(a)], -1)
    b.add(shaft, 14, [0, 0.4, 0.8, 1.0], "Shoes", "shoe_r", wrap=True, px=(300, 80), key="shaft", paint=lambda c: (leather(c, 0.30), seam(c, (c.V - 0.80) * c.lv, along=c.U * c.lu)), mirror=True)


def cuffed_jeans(b: Part) -> None:
    first = len(b.patches)
    hem = 0.118

    def wear(c):                                                               # faded thighs & a mended knee
        y = c.P[..., 1]
        x, q = (c.U - 0.74) * c.su * 1000, (y - 0.505) * 1000
        tear = smooth(1.0, 0.8, np.hypot(x / 26, q / 15) + 0.10 * c.noise(4))
        c.blend(0.8 * tear * smooth(-0.2, 0.3, np.sin(q * 2.6 + 0.4 * c.noise(6))), (0.98, 0.98, 0.97))
        relief(c, tear, -0.0010)
        seam(c, (np.hypot(x / 34, q / 22) - 1) * 0.026, 0.0008, 0.0006)
    trousers(b, cloth_denim, thigh=0.93, calf=0.90, hem=0.95, hip=0.97, hem_y=hem, break_=0.3, top=0.91, paint_more=wear)
    y_of = lambda y: (y - hem) / (1.0 - hem)
    leg = next(p for p in b.patches[first:] if p.key == "leg")
    leg.vs = np.array([y_of(y) for y in (0.176, 0.215, 0.275, 0.345, 0.405, 0.445, 0.485, 0.530, 0.600, 0.690, 0.765, 0.805, 0.845, 0.890, 0.940, 1.0)])
    b.patches[:] = [p for p in b.patches if p.key != "hem"]

    def cuff(u, v):
        t = np.linspace(0, 1, 6)
        y, k = np.interp(v, t, [0.205, 0.203, 0.172, 0.165, 0.167, 0.185]), np.interp(v, t, [1.00, 1.075, 1.095, 1.06, 0.99, 0.90])
        ring_ = leg.surf(u, np.array([y_of(0.188)]))[0]
        c = ring_.mean(axis=0)
        P = c + (ring_ - c)[None] * k[:, None, None] * [1, 0, 1]
        P[..., 1] = y[:, None]
        return P

    def pale(c):
        cloth_denim(c)
        c.col *= 1.12
        seam(c, (c.V - 0.25) * c.lv, along=c.U * c.lu)
    b.add(cuff, 14, 5, "Pants", "leg_r", wrap=True, px=(420, 90), key="turnup", paint=pale, mirror=True)


def graphic_tee(c) -> None:
    """Washed black band tee: a moth over the city's name."""
    cloth_jersey(c, (0.135, 0.130, 0.140))
    c.col *= (1 + 0.10 * c.noise(40))[..., None]
    folds(c, 60, 80, 0.0016)
    x, y = -c.P[..., 0] * 1000, (c.P[..., 1] - 1.245) * 1000
    worn = smooth(-1.9, -0.9, c.noise(1.3))
    bone, pink, teal = (0.93, 0.88, 0.76), (0.94, 0.24, 0.50), (0.16, 0.72, 0.70)
    ax = np.abs(x)
    sun = (np.hypot(x, y - 6) < 54) * (np.sin(y * 0.55) > -0.35 - (y + 10) * 0.02)
    c.blend(0.85 * sun * worn, pink, 0.65)
    up = (((ax - 30) * 0.86 + (y - 20) * 0.50) / 31) ** 2 + ((-(ax - 30) * 0.50 + (y - 20) * 0.86) / 17) ** 2
    lowr = (((ax - 21) * 0.80 - (y + 13) * 0.60) / 21) ** 2 + (((ax - 21) * 0.60 + (y + 13) * 0.80) / 14) ** 2
    wing = np.minimum(up, lowr)
    c.blend((wing < 1) * worn, bone, 0.65)
    c.blend((np.abs(wing - 0.72) < 0.09) * worn, (0.10, 0.10, 0.12))
    c.blend((np.abs(np.hypot(ax - 33, y - 21) - 5.5) < 1.7) * worn, teal)
    c.blend((np.hypot(x / 4.6, (y - 1) / 24) < 1) * worn, (0.10, 0.10, 0.12))
    c.blend((np.hypot(x / 3.4, (y - 1) / 22) < 1) * (np.sin(y * 1.4) > -0.5) * worn, bone)
    c.blend(text_mask(x, y - 72, "HAWTHORNE", 13) * worn, bone, 0.65)
    c.blend(text_mask(x, y + 62, "SE PORTLAND", 8) * worn, teal, 0.65)


def enamel_pin(b: Part, sh: Shell, phi: float, y: float, kind: str, r: float) -> None:
    v = sh.v_of(y)
    C = sh.at(phi, v, 0.0135)
    n = normed(sh.at(phi, v, 0.0235) - C)
    right = normed(np.cross(n, [0, 1.0, 0])) * -1.0
    up = np.cross(right, n) * (1 if np.cross(right, n)[1] > 0 else -1)

    def surf(u, t):
        a = TAU * u
        k, h = np.interp(t, [0, 0.25, 0.8, 1.0], [1.0, 1.0, 0.86, 0.0]) * r, np.interp(t, [0, 0.25, 0.8, 1.0], [-0.004, 0.0010, 0.0022, 0.0022])
        return C + (k[:, None] * np.cos(a))[..., None] * right + (k[:, None] * np.sin(a))[..., None] * up + h[:, None, None] * n

    def paint(c):
        c.col[:] = (0.93, 0.80, 0.46)
        c.rough[:] = 0.25
        d = c.P - C
        x, yy = d @ right * 1000, d @ up * 1000
        if right[0] > 0 and n[2] < 0:
            x = -x                                                             # the reader stands in front
        relief(c, emblem(c, kind, x, yy, r * 930), 0.0003)
    b.add(surf, 12, [0, 0.25, 0.8, 1.0], "Trim", "torso", wrap=True, pole_hi=True, face=tuple(n), px=(190, 90), key=f"pin{kind}", paint=paint)


def build_alt(spec: CitizenSpec, head: Head) -> List[Part]:
    b = Part("CitizenBody")
    add_head(b, head)
    eye_corners(b, head)
    b.raw = [(v, t, uv, "Eye", tag) for v, t, uv, _, tag in b.raw]             # lashes: black as the pupil, whatever colour the hair is dyed
    face = next(p for p in b.patches if p.key == "head")
    bare = face.paint

    def made_up(c):                                                            # winged liner & a little shadow
        bare(c)
        x, y = c.P[..., 0] * 1000, c.P[..., 1]
        ax, front = np.abs(x), smooth(0.0, -0.035, c.P[..., 2])
        _, hi = head.lid_lines(x)
        up = (y - hi) * 1000
        lid = smooth(EYE_X - 16, EYE_X - 8, ax) * front
        c.blend(0.30 * lid * np.exp(-((up - 3.0) / 3.2) ** 2) * (1 - smooth(50, 56, ax)), (0.50, 0.20, 0.38), 0.4)
        wing = np.exp(-((up - 0.6 - 0.42 * np.clip(ax - 45, 0, 9)) / lerp(1.0, 0.45, smooth(46, 54, ax))) ** 2)
        c.blend(0.92 * wing * lid * (1 - smooth(52.5, 54.5, ax)) * (up > -1.5), (0.05, 0.04, 0.05), 0.45)
    face.paint = made_up
    add_hands(b, 0.93, nails=(0.10, 0.10, 0.12))
    R = scaled_rings(_JACKET_RINGS, 1.020, 1.030)
    R[0] = (0.900, 0.1790, 0.1290, 0.1420, 2.35, 0)
    R[1] = (0.938, 0.1800, 0.1290, 0.1420, 2.35, 0)
    R[2, 0:4] = (0.950, 0.1840, 0.1315, 0.1440)
    R[3, 0:4] = (0.990, 0.1830, 0.1310, 0.1400)
    sh = Shell(R)
    gap = lambda v: curve([0, 0.10, 0.45, 0.72, 0.90, 1.0], [30, 28, 24, 25, 33, 38], v)
    rivet = (0.72, 0.45, 0.24)

    def trucker(c):                                                            # seams of a classic denim jacket, sewn-on patches
        x, y = c.P[..., 0], c.P[..., 1]
        phi = 360 * (c.U - 0.5)
        front = np.abs(c.U - 0.5) > 0.25
        seam(c, y - 0.944, 0.0016, 0.0018, along=c.U * c.lu)
        for p0 in (62, 84):
            seam(c, np.where(front & (y < 1.27), np.abs(np.abs(180 - np.abs(phi)) - p0 + 26 * (y - 0.95) * (-1 if p0 == 62 else 0.5)) * 0.0026, 1.0))
        for u0 in (0.40, 0.60):
            seam(c, np.where((y < 1.32) & (y > 0.945), (c.U - u0) * c.su - 0.05 * np.sign(u0 - 0.5) * (y - 1.1), 1.0))
        c.col *= (1 + 0.07 * np.exp(-((y - 0.943) / 0.006) ** 2) + 0.05 * c.noise(30))[..., None]
        rear = c.P[..., 2] > 0.02
        for kind, px, py, r in (("bridge", 92, 1.030, 30), ("pride", -98, 1.020, 24)):
            relief(c, emblem(c, kind, x * 1000 - px, (y - py) * 1000, r, rear), 0.0012)
        for kind, px, py, r in (("bolt", 128, 1.060, 17), ("smile", -126, 1.085, 15)):
            relief(c, emblem(c, kind, -(x * 1000 - px), (y - py) * 1000, r, ~rear), 0.0012)
    vs = np.array([0.0, sh.v_of(0.940), sh.v_of(0.950)] + [sh.v_of(y) for y in (0.995, 1.050, 1.120, 1.200, 1.275, 1.338, 1.388, 1.422, 1.450)] + [1.0])
    us = np.concatenate([[0, 0.030], np.linspace(0.030, 0.970, 23)[1:-1], [0.970, 1.0]])
    b.add(open_front(sh, gap, 0.009), us, vs, "Jacket", "torso", face="axis", px=(1100, 620), paint=paint_jacket(sh, cloth_denim, trucker))
    b.add(lambda u, v: sh.at(gap(v)[:, None] + 0.5 + 26 * u[None], v[:, None], -0.0095), 2, 8, "Trim", "torso", face=(0, 0, 1), px=(90, 300), key="lining",
          paint=lambda c: (cloth_denim(c), c.col.__imul__(np.array((0.50, 0.58, 0.68), np.float32))), mirror=True)
    under_shirt(b, shirt_rings(R, 0.014), graphic_tee, phi=60, y0=0.885)
    b.patches[-2].px = (620, 820)

    def edge_paint(c):
        cloth_denim(c)
        e = np.minimum(np.minimum(c.U, 1 - c.U) * c.lu, np.minimum(c.V, 1 - c.V) * c.lv)
        seam(c, e - 0.007, along=c.U * c.lu + c.V * c.lv, offset=0.0014)
        c.col *= (1 + 0.10 * np.exp(-(e / 0.003) ** 2))[..., None]
        folds(c, 60, 60, 0.0008)
    panel(b, sh, lambda t: gap(lerp(0.70, 1.0, t)) - 1.5, lambda t: gap(lerp(0.70, 1.0, t)) + np.interp(t, [0, 0.70, 0.80, 1.0], [3, 24, 27, 12]), 1.235, 1.425, 0.0100, 4,
          [0, 0.10, 0.35, 0.60, 0.72, 0.82, 1.0], edge_paint, (200, 260), "lapel", mirror=True)
    collar(b, sh, cloth_denim, stand=0.032, fall=0.070, phi0=35, spread=40, out=0.014, droop=0.022)
    pg = pad_grid()

    def pocket(c):
        edge_paint(c)
        d = np.hypot((c.U - 0.5) * c.lu, (c.V - 0.28) * c.lv)
        relief(c, smooth(0.0075, 0.0063, d), 0.0014)
        c.blend(smooth(0.0075, 0.0066, d), rivet, 0.3, 0.9)
    b.add(on_shell(sh, 39, 69, 1.205, 1.258, 0.0060), pg, pg, "Jacket", "torso", face=(0.5, 0, -1), px=(170, 90), key="flap", paint=pocket, mirror=True)
    for y in (0.925, 0.995, 1.070, 1.145):
        button(b, sh, gap(np.array([sh.v_of(y)]))[0] + 4.0, y, 0.0085, rivet, 0.0025)
        button(b, sh, -gap(np.array([sh.v_of(y)]))[0] - 4.0, y, 0.0085, rivet, 0.0025)
    for phi, y, kind, r in ((-46, 1.352, "pride", 0.0120), (-58, 1.318, "cat", 0.0130), (-42, 1.300, "rose", 0.0135), (47, 1.350, "hood", 0.0135), (58, 1.312, "smile", 0.0110)):
        enamel_pin(b, sh, phi, y, kind, r)

    def back_patch(c):
        """Embroidered back patch: roses around a bridge."""
        c.col[:] = (0.075, 0.070, 0.085)
        x, y = c.P[..., 0] * 1000, (c.P[..., 1] - 1.205) * 1000
        emblem(c, "bridge", x, y + 2, 44)
        for px, py in ((-60, 4), (60, 4)):
            emblem(c, "rose", x - px, y - py, 17)
        c.blend(text_mask(x, y - 62, "KEEP PORTLAND", 14), (0.97, 0.80, 0.22))
        c.blend(text_mask(x, y + 64, "WEIRD", 22), (0.96, 0.30, 0.55))
        edge = np.minimum(np.minimum(c.U, 1 - c.U) * c.lu, np.minimum(c.V, 1 - c.V) * c.lv)
        c.blend(smooth(0.0055, 0.0045, edge), (0.93, 0.30, 0.52))
        a, q = _thread(c, 1.3, 0.8)
        c.height += (0.00016 * np.sin(a) * np.sin(q)).astype(np.float32)
        c.col *= (1 + 0.07 * np.sin(q))[..., None]
        c.rough[:] = 0.78
    b.add(on_shell(sh, 139, 221, 1.110, 1.300, 0.0032, rim=0.06), [0, 0.05, 0.28, 0.5, 0.72, 0.95, 1], [0, 0.05, 0.35, 0.65, 0.95, 1], "Trim", "torso", face=(0, 0, 1), px=(620, 620),
          key="backpatch", paint=back_patch)
    rolled_arms(b)
    cuffed_jeans(b)
    doc_boots(b)
    return [b, hair_undercut(head), hair_bob(head, "Hair_PunkBob", 1.540, flare=0.010, choppy=1.0, split=True, seed=12), hair_space_buns(head), nose_piercing(head), ear_jewelry(b),
            glasses(head, (0.62, 0.60, 0.56), 24.0, 22.5, 2.05), canvas_tote(), coffee_cup(), smartphone(), umbrella()]


def canvas_tote() -> Part:
    """Screen-printed canvas tote with records & a sunflower; it hangs where the grocery bag of the others hangs."""
    b = Part("GroceryBag")
    hold, cx, top, H, W, D = np.array([-0.1690, 0.7265, 0.0]), -0.2360, 0.5950, 0.370, 0.345, 0.085

    half = np.array([0, 0.030, 0.050, 0.15, 0.25, 0.35, 0.450, 0.470])
    LOOP = np.concatenate([half, half + 0.5, [1.0]])
    LX = np.array([0, 0.80, 1, 1.06, 1.08, 1.06, 1, 0.80, 0, -0.80, -1, -1.06, -1.08, -1.06, -1, -0.80, 0])
    LZ = np.array([1, 0.99, 0.92, 0.46, 0, -0.46, -0.92, -0.99, -1, -0.99, -0.92, -0.46, 0, 0.46, 0.92, 0.99, 1])

    def cloth(c):
        canvas((0.865, 0.820, 0.715))(c)

    def bag(u, v):
        s, q = np.interp(u, LOOP, LX), np.interp(u, LOOP, LZ)
        k = np.interp(v, [0, 0.06, 0.25, 0.7, 1.0], [0.80, 0.95, 1.0, 0.92, 0.80])[:, None]
        sag = 0.006 * np.sin(v[:, None] * 9 + 3 * s) + 0.004 * np.sin(5 * TAU * u + 4 * v[:, None])
        return np.stack([cx + (D / 2 * k + sag * 0.7) * s, (top - H * (1 - v))[:, None] + 0.008 * np.cos(2 * TAU * u) * v[:, None], (W / 2 * lerp(1.0, 0.97, v)[:, None]) * q + sag * 0.4], -1)

    def paint(c):
        cloth(c)
        seam(c, (c.V - 0.95) * c.lv, along=c.U * c.lu)
        for s in (-1, 1):                                                      # the same print on both broad sides
            on = c.P[..., 0] * s > cx * s
            x, y = -s * c.P[..., 2] * 1000, (c.P[..., 1] - top + 0.195) * 1000
            rose = np.hypot(x, y - 12)
            a = np.arctan2(y - 12, x)
            c.blend((rose < 55 + 4 * np.cos(5 * a)) * on, (0.82, 0.12, 0.22))
            c.blend((np.sin(2.0 * a + rose * 0.24) > 0.66) * (rose < 50) * on, (0.99, 0.72, 0.68))
            c.blend(text_mask(x, y - 96, "BELMONT", 21) * on, (0.07, 0.25, 0.26))
            c.blend(text_mask(x, y + 74, "BOOKS RECORDS", 11) * on, (0.07, 0.25, 0.26))
    b.add(bag, LOOP, [0, 0.06, 0.25, 0.5, 0.75, 1.0], "GroceryMat", "Hand_L", wrap=True, cap_lo=True, px=(900, 480), paint=paint)
    b.add(lambda u, v: lerp(bag(u, np.array([1.0]))[0], (bag(u, np.array([1.0]))[0] - [cx, 0, 0]) * [0.9, 1, 0.96] + [cx, -0.050, 0], v[:, None, None]), LOOP, 1, "GroceryMat", "Hand_L", wrap=True, cap_hi=True,
          face=(0, 1, 0), px=(240, 50), paint=lambda c: (cloth(c), c.col.__imul__(lerp(0.9, 0.35, c.V)[..., None])))
    for s in (-1, 1):
        x0, h = cx + s * 0.033, hold + [s * 0.003, 0, 0]
        pts = [(x0, top - 0.060, -0.080), (x0, top + 0.005, -0.076), (lerp(x0, h[0], 0.7), h[1] - 0.030, -0.045), (h[0], h[1], -0.020), (h[0], h[1], 0.020), (lerp(x0, h[0], 0.7), h[1] - 0.030, 0.045),
               (x0, top + 0.005, 0.076), (x0, top - 0.060, 0.080)]
        b.add(grid_tube(pts, 0.0028, 0.0095, p=3, ref=(0.2, 0, 1)), 5, 12, "GroceryMat", "Hand_L", wrap=True, px=(70, 420), key="handle", paint=webbing((0.80, 0.74, 0.62)))

    def sleeve_art(k):
        def paint_(c):
            c.col[:] = ((0.93, 0.44, 0.16), (0.14, 0.42, 0.60))[k]
            x, y = c.P[..., 2] * 1000 * (1 if k else -1) - 14, (c.P[..., 1] - top + 0.02) * 1000
            r = np.hypot(x, y)
            c.blend((np.sin(r * 0.42) > 0) * (r < 90), ((0.98, 0.84, 0.40), (0.95, 0.90, 0.80))[k])
            c.rough[:] = 0.35
        return paint_
    for k, (x, z, y) in enumerate(((-0.014, 0.012, 0.022), (0.012, -0.022, 0.034))):   # two records look out
        q = np.array([cx + x, top - 0.120 + y, z])
        b.add(lambda u, v, q=q: np.stack([q[0] + 0.0035 * np.cos(TAU * u)[None] * np.ones((len(v), 1)), q[1] + lerp(-0.14, 0.125, v)[:, None] * np.ones_like(u),
                                          q[2] + 0.1325 * superellipse(TAU * u, 9)[0][None] * np.ones((len(v), 1))], -1), 8, 1, "GroceryMat", "Hand_L", wrap=True, cap_hi=True, px=(360, 330), key=f"record{k}", paint=sleeve_art(k))
    C, ax = np.array([cx + 0.004, top + 0.075, 0.118]), normed(np.array([-0.55, 0.60, -0.10]))
    e1 = normed(np.cross(ax, [0, 1.0, 0]))
    e2 = np.cross(ax, e1)

    def flower(u, v):
        a = TAU * u
        r = np.interp(v, [0, 0.4, 1], [0, 0.017, 0.046])[:, None] * (1 - 0.20 * (v > 0.9)[:, None] * (np.arange(len(u)) % 2)[None])
        h = np.interp(v, [0, 0.4, 1], [0.006, 0.004, 0.010])[:, None, None]
        return C + r[..., None] * (np.cos(a)[:, None] * e1 + np.sin(a)[:, None] * e2)[None] + h * ax

    def petals(c):
        c.col[:] = np.array((0.97, 0.70, 0.07)) * (1 + 0.12 * np.sin(TAU * c.U * 18) + 0.05 * c.noise(3))[..., None]
        c.blend(smooth(0.42, 0.37, c.V), (0.22, 0.11, 0.045), 0.9)
        relief(c, np.sin(TAU * c.U * 18) * 0.5 + 0.5, 0.0012)
        c.height += (0.0006 * c.noise(1.4) * (c.V < 0.4)).astype(np.float32)
    b.add(flower, 18, [0, 0.4, 1.0], "GroceryMat", "Hand_L", wrap=True, pole_lo=True, face=tuple(ax), two_sided=True, px=(260, 90), paint=petals)
    b.add(grid_tube([C - [0, 0.14, 0.02], C - [0, 0.05, 0.012], C + ax * 0.004], 0.0035, 0.0035, ref=(0, 0, 1)), 5, 3, "GroceryMat", "Hand_L", wrap=True, px=(24, 120), paint=plain((0.20, 0.42, 0.14), 0.6))
    return b


# =====================================================================================================================
# 9. THE THREE
# =====================================================================================================================

WHEELCHAIR_NODES = ("Wheelchair_Frame", "Wheel_L", "Wheel_R", "Caster_FL", "Caster_FR")
POWERCHAIR_NODES = ("PowerChair_Base", "PowerChair_Seat", "PowerChair_Joystick", "Wheel_L", "Wheel_R", "Caster_FL", "Caster_FR", "Caster_RL", "Caster_RR")
MIN_TRIS = {"wheelchair": 13_000, "electric_chair": 13_500, "portland_alt": 13_500}

SPECS: Dict[str, CitizenSpec] = {
    "wheelchair": CitizenSpec(
        "wheelchair", ASSETS / "v17_citizen_wheelchair.glb", "v17_wheelchair", 1.740, 17_000,
        Face(width=0.985, jaw=0.98, chin=0.4, chin_w=0.96, cheek=3.9, hollow=1.0, brow=2.4, nose=0.95, nose_w=1.02, hump=0.3, lips=1.10, mouth_w=23.6, eye_open=1.05, eye_tilt=1.7, brow_y=0.2,
             brow_thick=1.25, neck=0.98, adam=1.6, lashes=4.8, age=0.10, stubble=0.12, lip_color=(0.855, 0.575, 0.550)),
        build_wheelchair, ("CitizenBody", "Hair_Short", "Hair_Bob", "Beanie", "Glasses", "NosePiercing") + WHEELCHAIR_NODES, seed=41),
    "electric_chair": CitizenSpec(
        "electric_chair", ASSETS / "v17_citizen_electric_chair.glb", "v17_powerchair", 1.740, 17_500,
        Face(width=1.0, jaw=1.0, chin=0.3, chin_w=1.02, cheek=3.5, hollow=2.2, brow=2.9, nose=1.05, nose_w=1.10, hump=0.8, lips=0.80, mouth_w=23.8, eye_open=0.90, eye_tilt=0.4, brow_y=-0.5,
             brow_thick=1.15, neck=0.98, adam=1.8, lashes=3.4, age=0.95, stubble=0.05),
        build_electric, ("CitizenBody", "Hair_Short", "Hair_Bun", "Beanie", "Glasses") + POWERCHAIR_NODES, seed=42),
    "portland_alt": CitizenSpec(
        "portland_alt", ASSETS / "v17_citizen_portland_alt.glb", "v17_alt", 1.710, 16_500,
        Face(width=0.970, jaw=0.930, chin=0.2, chin_w=0.86, cheek=4.7, hollow=1.5, brow=1.2, nose=0.88, nose_w=0.93, hump=-0.5, lips=1.16, mouth_w=22.6, eye_open=1.14, eye_tilt=2.6, brow_y=1.0,
             brow_thick=1.05, neck=0.88, adam=0.4, lashes=6.4, age=0.02, stubble=0.0, lip_color=(0.70, 0.33, 0.39)),
        build_alt, ("CitizenBody", "Hair_Undercut", "Hair_PunkBob", "Hair_SpaceBuns", "NosePiercing", "EarJewelry", "Glasses", "GroceryBag", "CoffeeCup", "Smartphone", "Umbrella"), seed=43,
        atlas={"Trim": 2048}),
}
TINTS = {
    "wheelchair": dict(Jacket="2f7f86", Pants="2b3a55", Beanie="d99a2b", Shoes="c9cdd2", Skin="a8704a", Hair="2c1c12", ChairFrame="2f6fb5"),
    "electric_chair": dict(Jacket="7a3b4e", Pants="6f6656", Beanie="2f4a3a", Shoes="3a2a20", Skin="e2b594", Hair="b9b4ad", ChairFrame="b3202a"),
    "portland_alt": dict(Jacket="5f86ad", Pants="23262f", Shoes="4a1218", Skin="ecc3a4", Hair="12b5b0", HairSplit="e0287d", Umbrella="6c4278"),
}


# =====================================================================================================================
# 10. CHECKS
# =====================================================================================================================

def seat_report(b: Build) -> Optional[dict]:
    """Skins the rider with the reference pose and measures where the body meets the chair."""
    seat = SEATS.get(b.spec.key)
    if seat is None:
        return None
    assert abs(b.spec.scale - 1) < 1e-9, f"{b.spec.key}: a seated rider must have Armature scale 1"
    body = next(p for p in b.parts if p.name == "CitizenBody")
    P = seat.skin(body.verts, body.weights)
    W, O = seat.solve()
    x, y, z = P.T
    hips = (np.abs(x) < 0.17) & (y > 0.35) & (z > -0.15) & (z < seat.back)
    shoes = np.zeros(len(P), bool)
    shoes[np.unique(body.tris[[body.mats[m] == "Sole" for m in body.mat_idx]])] = True
    spine = (np.abs(x) < 0.10) & (y > seat.cushion + 0.10) & (y < seat.cushion + 0.33)
    r = dict(W=W, O=O, posed=P, sink=seat.cushion - float(y[hips].min()), foot=float(y[shoes].min()) - seat.plate, toe=float(z[shoes].min()), heel=float(z[shoes].max()),
             lean=float(z[spine].max()) - seat.back, top=float(y.max()), grip={s: float(np.linalg.norm(seat.held(s) - g)) for s, g in seat.grip.items()})
    assert -0.004 <= r["sink"] <= 0.030, f"{b.spec.key}: the rider sinks {r['sink'] * 1000:.0f} mm into the cushion"
    assert abs(r["foot"]) < 0.004, f"{b.spec.key}: soles are {r['foot'] * 1000:.1f} mm above the footplate"
    assert -0.045 < r["lean"] < 0.025, f"{b.spec.key}: the back is {r['lean'] * 1000:.0f} mm behind the front of the backrest"
    assert all(d < 0.005 for d in r["grip"].values()), f"{b.spec.key}: hands miss their grip by {r['grip']}"
    return r


def validate(b: Build) -> dict:
    """The contracts of lib.validate_build(), for bodies with rigid chairs and without an umbrella."""
    spec, names = b.spec, [p.name for p in b.parts]
    assert sorted(names) == sorted(spec.parts), f"{spec.key}: parts {names} != {spec.parts}"
    bones, slots, tris = set(), set(), {}
    for p in b.parts:
        V, T, W = p.verts, p.tris, p.weights
        assert np.isfinite(V).all() and np.isfinite(p.normals).all() and np.isfinite(p.uvs).all(), f"{p.name}: not finite"
        assert T.min() >= 0 and T.max() < len(V) and len(np.unique(T)) == len(V), f"{p.name}: loose or missing vertices"
        area = 0.5 * np.linalg.norm(np.cross(V[T[:, 1]] - V[T[:, 0]], V[T[:, 2]] - V[T[:, 0]]), axis=1)
        assert area.min() > 1e-9, f"{p.name}: {int((area <= 1e-9).sum())} degenerate faces, smallest {area.min():.2e} m2 in {p.mats[p.mat_idx[area.argmin()]]} at {V[T[area.argmin()]].mean(axis=0).round(4)}"
        assert p.uvs.min() > -1e-6 and p.uvs.max() < 1 + 1e-6, f"{p.name}: UVs leave the texture"
        assert V[:, 1].min() > -1e-9, f"{p.name}: hangs {V[:, 1].min():.4f} m below the ground"
        if not isinstance(p, Rigid):
            assert np.allclose(W.sum(axis=1), 1, atol=1e-9) and (W >= 0).all() and ((W > 0).sum(axis=1) <= 4).all(), f"{p.name}: bad weights"
            bones |= {BONES[i] for i in np.where(W.max(axis=0) > 0)[0]}
        elif p.name.startswith(("Wheel_", "Caster_")):
            assert abs(V[:, 1].min()) < 1e-6, f"{p.name}: {V[:, 1].min():.5f} m off the ground"
        if p.name in lib.HAND_CONTRACT:
            assert (W[:, BI[lib.HAND_CONTRACT[p.name]]] == 1).all(), f"{p.name} must be rigid on {lib.HAND_CONTRACT[p.name]}"
        if p.name.startswith("Hair_") or p.name in ("Beanie", "Glasses", "NosePiercing", "EarJewelry"):
            assert (W[:, BI["Head"]] == 1).all(), f"{p.name} must be rigid on Head"
        slots |= set(p.mats)
        tris[p.name] = len(T)
    assert slots <= set(lib.MATERIAL_SLOTS), f"unknown material slots {slots - set(lib.MATERIAL_SLOTS)}"
    total = sum(tris.values())
    assert MIN_TRIS[spec.key] <= total <= spec.budget, f"{spec.key}: {total} triangles, wanted {MIN_TRIS[spec.key]} to {spec.budget}: {tris}"
    body = next(p for p in b.parts if p.name == "CitizenBody")
    low = float(body.verts[:, 1].min())
    top = float(body.verts[np.unique(body.tris[[body.mats[m] == "Skin" for m in body.mat_idx]])][:, 1].max()) * spec.scale
    assert abs(low) < 1e-9 and abs(top - spec.height) < 0.002, f"{spec.key}: body spans {low:.4f} .. {top:.4f} m, wanted {spec.height}"
    assert bones == set(BONES), f"{spec.key}: bones without a vertex: {set(BONES) - bones}"
    textures = {}
    for slot, maps in b.textures.items():
        for kind, img in maps.items():
            mx, mean = int(round(float(img.max()) * 255)), float(img.mean())
            floor = 200 if slot in TINTED or kind != "albedo" else 24
            assert np.isfinite(img).all() and mx >= floor and mean > 0.04, f"{slot} {kind}: too dark (max {mx}, mean {mean:.3f})"
            textures[f"{slot}_{kind}"] = (img.shape[1], mx, mean)
        assert slot not in TINTED or float(maps["albedo"].mean()) > 0.55, f"{slot}: albedo {maps['albedo'].mean():.2f} would turn muddy when tinted"
    if b.textures:
        assert all(textures[k][0] == 2048 for k in ("Skin_albedo", "Skin_normal", "Jacket_albedo", "Jacket_normal", "Pants_albedo", "Pants_normal"))
        assert slots - {"GlassLens"} <= set(b.textures), f"no textures for {slots - set(b.textures)}"
    b.stats = dict(key=spec.key, file=spec.out.name, height=top, min_y=low, total=total, tris=tris, bones=len(bones), slots=sorted(slots), textures=textures,
                   verts=sum(len(p.verts) for p in b.parts), head=lib.head_tris(body), seat=seat_report(b))
    return b.stats


def print_seat(key: str, r: dict) -> None:
    seat, O = SEATS[key], r["O"]
    f = lambda p: "(" + ", ".join(f"{v:+.3f}" for v in p) + ")"
    print(f"  seated reference for {seat.clip} (metres, chair space = Armature space, scale 1):")
    print(f"    root_pos (Pelvis - rest)   {f(O['Pelvis'] - JOINTS['Pelvis'])}    torso pitch pelvis/spine/chest/neck/head {seat.torso} deg")
    for label, bones in (("Pelvis", ("Pelvis",)), ("hips", ("Thigh_L", "Thigh_R")), ("knees", ("Shin_L", "Shin_R")), ("ankles", ("Foot_L", "Foot_R")), ("shoulders", ("UpperArm_L", "UpperArm_R")),
                         ("elbows", ("Forearm_L", "Forearm_R")), ("wrists", ("Hand_L", "Hand_R")), ("Head", ("Head",))):
        print(f"    {label:10s} " + "   ".join(f"{b} {f(O[b])}" for b in bones))
    print("    hands hold   " + "   ".join(f"{'L' if s < 0 else 'R'} {f(seat.held(s))}" for s in (-1, 1)))
    print(f"    cushion {seat.cushion:.3f} m, body sinks in {r['sink'] * 1000:.0f} mm | footplate {seat.plate:.3f} m, soles {r['foot'] * 1000:+.1f} mm, heel z {r['heel']:+.3f}, toe z {r['toe']:+.3f}"
          f" | back to backrest {r['lean'] * 1000:+.0f} mm | grip error {max(r['grip'].values()) * 1000:.1f} mm | crown {r['top']:.3f} m")


# =====================================================================================================================
# 11. BLENDER: EXPORT, VERIFICATION & CONTACT SHEET
# =====================================================================================================================

def make_rigid(part: Rigid, mats: dict, arm):
    me = bpy.data.meshes.new(part.name + "_Mesh")
    v = part.verts - part.pivot
    me.from_pydata(np.stack([v[:, 0], -v[:, 2], v[:, 1]], -1).tolist(), [], part.tris.tolist())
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
    obj.location = lib.g2b(part.pivot)
    return obj


def verify_glb(b: Build, check_images: bool = True) -> None:
    """Chair nodes are checked here, everything skinned by lib.verify_glb() on a view of the file without them."""
    gltf, data, accessor, size = lib.read_glb(b.spec.out)
    rigid = {p.name: p for p in b.parts if isinstance(p, Rigid)}
    parent = {c: n.get("name") for n in gltf["nodes"] for c in n.get("children", [])}
    view, count = copy.deepcopy(gltf), 0
    for i, n in enumerate(gltf["nodes"]):
        if n.get("name") not in rigid or "mesh" not in n:
            continue
        p = rigid.pop(n["name"])
        assert "skin" not in n and parent.get(i) == "Armature", f"{p.name}: must be an unskinned child of Armature, is below {parent.get(i)}"
        at = np.array(n.get("translation", [0, 0, 0]))
        assert np.allclose(at, p.pivot, atol=1e-4) and np.allclose(n.get("rotation", [0, 0, 0, 1]), [0, 0, 0, 1], atol=1e-5) and np.allclose(n.get("scale", [1, 1, 1]), 1, atol=1e-5), f"{p.name}: origin {at}"
        P = []
        for prim in gltf["meshes"][n["mesh"]]["primitives"]:
            V, T = accessor(prim["attributes"]["POSITION"]).astype(np.float64) + at, accessor(prim["indices"]).reshape(-1, 3)
            assert np.linalg.norm(np.cross(V[T[:, 1]] - V[T[:, 0]], V[T[:, 2]] - V[T[:, 0]]), axis=1).min() > 2e-10, f"{p.name}: degenerate face in the GLB"
            count += len(T)
            P.append(V)
        P = np.concatenate(P)
        assert np.allclose(P.min(axis=0), p.verts.min(axis=0), atol=1e-4) and np.allclose(P.max(axis=0), p.verts.max(axis=0), atol=1e-4), f"{p.name}: moved"
        del view["nodes"][i]["mesh"]
    assert not rigid, f"missing chair nodes {sorted(rigid)}"
    soft = [p for p in b.parts if not isinstance(p, Rigid)]
    twin = Build(replace(b.spec, parts=tuple(p.name for p in soft)), soft, b.textures, stats={**b.stats, "total": b.stats["total"] - count})
    read = lib.read_glb
    lib.read_glb = lambda path: (view, data, accessor, size)
    try:
        lib.verify_glb(twin, check_images)
    finally:
        lib.read_glb = read
    if count:
        print(f"  [glb] chair: {count} tris in {sum(isinstance(p, Rigid) for p in b.parts)} unskinned nodes, {b.stats['total']} tris in all")


def export(b: Build, render: Optional[str]) -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    tmp = Path(f"/tmp/p2b_{b.spec.key}_tex")
    shutil.rmtree(tmp, ignore_errors=True)
    try:
        mats = lib.make_materials(b, tmp)
        arm = lib.make_armature(b.spec.scale)
        objects = {p.name: make_rigid(p, mats, arm) if isinstance(p, Rigid) else lib.make_object(p, mats, arm) for p in b.parts}
        b.spec.out.parent.mkdir(parents=True, exist_ok=True)
        bpy.ops.object.select_all(action="SELECT")
        bpy.ops.export_scene.gltf(
            filepath=str(b.spec.out), export_format="GLB", use_selection=True, export_yup=True, export_apply=False, export_skins=True,
            export_all_influences=False, export_def_bones=False, export_animations=False, export_materials="EXPORT", export_texcoords=True,
            export_normals=True, export_tangents=False, export_image_format="AUTO")
        verify_glb(b)
        if render:
            render_sheet(b, objects, mats, arm, Path(render))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


SEATED_VIEWS = (("portrait", (0.30, 0.98, -0.98), (0.0, 0.0, 0.0), 80, 0), ("front", (-1.35, 1.25, -2.9), (0.0, 0.70, -0.02), 58, 0), ("side", (3.3, 0.95, -0.35), (0.0, 0.70, -0.02), 58, 1),
                ("back", (1.45, 1.35, 2.8), (0.0, 0.70, 0.02), 58, 1))
ALT_VIEWS = (("portrait", (0.24, 1.635, -0.92), (0.0, 1.612, 0.0), 85, 0), ("bob", (-0.55, 1.60, -0.95), (0.0, 1.600, 0.0), 78, 1), ("front", (-0.95, 1.15, -4.2), (0.0, 0.87, 0.0), 62, 0),
             ("back", (1.25, 1.25, 4.1), (0.0, 0.87, 0.0), 62, 2))
STYLES = {"wheelchair": (("Hair_Short", "NosePiercing"), ("Hair_Bob", "Glasses")), "electric_chair": (("Hair_Short", "Glasses"), ("Hair_Bun",)),
          "portland_alt": (("Hair_Undercut", "NosePiercing", "EarJewelry"), ("Hair_PunkBob", "NosePiercing", "EarJewelry"), ("Hair_SpaceBuns", "NosePiercing", "EarJewelry", "GroceryBag"))}


def render_sheet(b: Build, objects: dict, mats: dict, arm, folder: Path) -> None:
    """Cycles contact sheet: riders sit in their chairs in the reference pose, the alt Portlander shows every hairstyle."""
    from mathutils import Matrix
    sc, spec, seat = bpy.context.scene, b.spec, SEATS.get(b.spec.key)
    for slot, tint in TINTS[spec.key].items():
        if slot not in mats:
            continue
        nt = mats[slot].node_tree
        bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
        source = bsdf.inputs["Base Color"].links[0].from_socket
        mul = nt.nodes.new("ShaderNodeVectorMath")
        mul.operation = "MULTIPLY"
        nt.links.new(source, mul.inputs[0])
        mul.inputs[1].default_value = lib._linear(tint)
        nt.links.new(mul.outputs["Vector"], bsdf.inputs["Base Color"])
        if slot == "Skin":
            bsdf.inputs["Subsurface Weight"].default_value = 0.18
            bsdf.inputs["Subsurface Radius"].default_value = (1.0, 0.35, 0.20)
            bsdf.inputs["Subsurface Scale"].default_value = 0.006

    def look(obj, pos, at):
        obj.location = lib.g2b(pos)
        obj.rotation_euler = (lib.g2b(at) - lib.g2b(pos)).to_track_quat("-Z", "Y").to_euler()
    for name, pos, size, power, color in (("Key", (-1.9, 2.7, -2.5), 1.3, 130, (1.0, 0.95, 0.88)), ("Fill", (2.6, 1.7, -2.0), 2.4, 38, (0.78, 0.87, 1.0)), ("Rim", (1.5, 2.5, 2.6), 1.0, 120, (0.88, 0.94, 1.0)),
                                          ("Back", (-1.8, 1.9, 2.8), 1.8, 70, (1.0, 0.96, 0.90))):
        light = bpy.data.lights.new(name, "AREA")
        light.size, light.energy, light.color = size, power, color
        obj = bpy.data.objects.new(name, light)
        sc.collection.objects.link(obj)
        look(obj, pos, (0, 0.9 if seat else 1.25, 0))
    world = bpy.data.worlds.new("Overcast")
    world.use_nodes = True
    bg = next(n for n in world.node_tree.nodes if n.type == "BACKGROUND")
    bg.inputs["Color"].default_value, bg.inputs["Strength"].default_value = (0.42, 0.48, 0.56, 1.0), 0.42
    sc.world = world
    floor = bpy.data.meshes.new("Floor")
    floor.from_pydata([(-6, -6, 0), (6, -6, 0), (6, 6, 0), (-6, 6, 0)], [], [(0, 1, 2, 3)])
    slab_mat = bpy.data.materials.new("Slab")
    slab_mat.use_nodes = True
    pb = next(n for n in slab_mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    pb.inputs["Base Color"].default_value, pb.inputs["Roughness"].default_value = (0.16, 0.165, 0.175, 1.0), 0.55
    floor.materials.append(slab_mat)
    sc.collection.objects.link(bpy.data.objects.new("Floor", floor))
    k, views = spec.scale, ALT_VIEWS
    if seat:
        W, O = seat.solve()
        for bone in BONE_LIST:
            pb_ = arm.pose.bones[bone["name"]]
            pb_.rotation_mode = "QUATERNION"
            m = W[bone["name"]] if bone["parent"] is None else W[bone["parent"]].T @ W[bone["name"]]
            pb_.rotation_quaternion = Matrix(m.tolist()).to_quaternion()        # bone axes are Godot's axes
        arm.pose.bones["Pelvis"].location = (O["Pelvis"] - JOINTS["Pelvis"]).tolist()
        bpy.context.view_layer.update()
        eyes = O["Head"] + [0, EYE_Y - JOINTS["Head"][1] - 0.020, 0]
        views = (("portrait", tuple(eyes + [0.24, 0.02, -0.98]), tuple(eyes), 85, 0),) + SEATED_VIEWS[1:]
    cam = bpy.data.objects.new("Camera", bpy.data.cameras.new("Camera"))
    sc.collection.objects.link(cam)
    sc.camera = cam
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
    sc.cycles.samples = 32
    sc.cycles.use_denoising = True
    w, h = 540, 720
    sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = w, h, 100
    sc.render.image_settings.file_format = "PNG"
    folder.mkdir(parents=True, exist_ok=True)
    sheet = np.ones((h, w * len(views), 4), np.float32)
    chair = {p.name for p in b.parts if isinstance(p, Rigid)}
    for i, (name, pos, at, lens, style) in enumerate(views):
        for n, obj in objects.items():
            obj.hide_render = n != "CitizenBody" and n not in chair and n not in STYLES[spec.key][style]
        look(cam, [v * k for v in pos], [v * k for v in at])
        cam.data.lens, cam.data.clip_start = lens, 0.02
        path = folder / f"{spec.prefix}_{name}.png"
        sc.render.filepath = str(path)
        bpy.ops.render.render(write_still=True)
        img = bpy.data.images.load(str(path), check_existing=False)
        px = np.empty(len(img.pixels), np.float32)
        img.pixels.foreach_get(px)
        sheet[:, i * w:(i + 1) * w, :3] = px.reshape(h, w, img.channels)[..., :3]
        bpy.data.images.remove(img)
    img = bpy.data.images.new("sheet", w * len(views), h, alpha=False)
    img.pixels.foreach_set(sheet.ravel())
    img.update()
    img.filepath_raw = str(folder / f"{spec.prefix}_sheet.png")
    img.file_format = "PNG"
    img.save()
    print(f"  [render] {img.filepath_raw}")


# =====================================================================================================================
# 12. COMMAND LINE
# =====================================================================================================================

def main() -> int:
    argv = sys.argv[1:]
    if "--" in argv:
        argv = argv[argv.index("--") + 1:]
    elif bpy is not None and not sys.argv[0].endswith(".py"):
        argv = [a for a in argv if a == "--dry-run"]                           # Blender's own arguments
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--only", choices=sorted(SPECS), help="build a single citizen")
    ap.add_argument("--dry-run", action="store_true", help="build & check everything in NumPy, write nothing")
    ap.add_argument("--render", metavar="DIR", help="also render a Cycles contact sheet into DIR")
    args = ap.parse_args(argv)
    if bpy is None and not args.dry_run:
        print("Run this inside Blender, or pass --dry-run.", file=sys.stderr)
        return 2
    rows = []
    for spec in [SPECS[args.only]] if args.only else list(SPECS.values()):
        b = lib.assemble(spec)
        s = validate(b)
        rows.append(s)
        print(f"[{spec.key}] {spec.height:.2f} m, built & baked in {b.seconds:.0f} s: " + ", ".join(f"{n} {t}" for n, t in s["tris"].items()))
        print("  " + "  ".join(f"{k} {v[0]}px max {v[1]}" for k, v in s["textures"].items() if k.endswith("albedo")))
        if s["seat"]:
            print_seat(spec.key, s["seat"])
        if not args.dry_run:
            export(b, args.render)
    lib.print_stats(rows)
    print("dry run passed, nothing written" if args.dry_run else "all GLBs written & verified")
    return 0


if __name__ == "__main__":
    try:
        code = main()
    except Exception:
        traceback.print_exc()
        code = 1
    sys.exit(code)
