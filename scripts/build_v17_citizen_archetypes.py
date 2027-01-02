#!/usr/bin/env python3
"""
V17 SCULPTED CITIZEN ARCHETYPES: four more Portlanders on the skeleton of v15_skeleton_citizen.glb
===================================================================================================
Build all:      /Applications/Blender.app/Contents/MacOS/Blender --background --python scripts/build_v17_citizen_archetypes.py
Build one:      ... --python scripts/build_v17_citizen_archetypes.py -- --only hiker --render /tmp/hiker
Check only:     /Applications/Blender.app/Contents/Resources/5.3/python/bin/python3.13 scripts/build_v17_citizen_archetypes.py --dry-run
                (any Python with NumPy; no bpy, writes nothing)

    female_coat     1.66 m   wool peacoat, knit scarf, slim jeans, Chelsea boots, messenger bag
    pnw_hiker       1.79 m   Gore-Tex shell over buffalo-check flannel, cargo trousers, hiking boots, roll-top pack
    puffer_casual   1.71 m   baffled down jacket over a hoodie, tapered joggers, chunky runners
    runner_senior   1.75 m   quilted fleece vest over a waffle henley, running tights, running shoes

Anatomy, cloth, baking, checks & export live in build_v15_skeleton_npcs.py. This file only holds what sets these four apart.
"""

from __future__ import annotations

import sys
import traceback
from pathlib import Path
from typing import Dict, List

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.dont_write_bytecode = True

import numpy as np                                                                       # noqa: E402

from build_v15_skeleton_npcs import (                                                     # noqa: E402
    ASSETS, TAU, CitizenSpec, Face, Head, Part, Shell, add_hands, add_head, backpack, beanie, beard, cap, cloth_chino, cloth_denim, cloth_fleece,
    cloth_jersey, cloth_puffer, cloth_shell, cloth_tights, cloth_wool, coffee_cup, collar, curve, draped_hood, flannel, folds, footwear, front_zip,
    glasses, grid_tube, grocery_bag, hair_bun, hair_curly, hair_long, hair_short, knit, leather, lerp, normed, on_shell, open_front, pad_grid,
    paint_jacket, plain, run_cli, scaled_rings, seam, shirt_rings, sleeve, smartphone, smooth, strap_path, superellipse, trousers, umbrella, under_shirt, webbing, zipper,
    _JACKET_RINGS, _thread)


# =====================================================================================================================
# SHARED PIECES
# =====================================================================================================================

def button(part: Part, shell: Shell, phi: float, y: float, r=0.0125, rgb=(0.085, 0.070, 0.060), lift=0.006, key="button") -> None:
    """Four-hole horn button lying on the garment."""
    v = shell.v_of(y)
    c = shell.at(phi, v, lift)
    n = normed(shell.at(phi, v, lift + 0.01) - c)
    x = normed(np.cross([0, 1.0, 0], n))
    up = np.cross(n, x)

    def surf(u, t):
        a = TAU * u
        rad, h = np.interp(t, [0, 0.25, 0.8, 1.0], [1.0, 1.0, 0.82, 0.0]) * r, np.interp(t, [0, 0.25, 0.8, 1.0], [-0.0005, 0.0022, 0.0034, 0.0022])
        return c + (rad[:, None] * np.cos(a))[..., None] * x + (rad[:, None] * np.sin(a))[..., None] * up + h[:, None, None] * n

    def paint(k):
        k.col[:] = np.array(rgb) * (1 + 0.25 * k.noise(4))[..., None]
        k.rough[:] = 0.24
        d = k.P - c
        px, py = d @ x / r, d @ up / r
        for sx in (-0.2, 0.2):
            for sy in (-0.2, 0.2):
                k.blend(smooth(0.11, 0.07, np.hypot(px - sx, py - sy)), (0.01, 0.01, 0.01), 0.9)
    part.add(surf, 8, [0, 0.25, 0.8, 1.0], "Trim", "torso", wrap=True, pole_hi=True, face=tuple(n), px=(60, 30), key=key, paint=paint)


def closed_coat(part: Part, shell: Shell, rows, nu, paint, px=(1060, 640)) -> None:
    """A buttoned or zipped garment: a closed tube with its seam at the back."""
    part.add(lambda u, v: shell.at((180 + 360 * u)[None], v[:, None]), nu, rows, "Jacket", "torso", wrap=True, px=px, paint=paint)

    def lining(u, v):
        """Turned hem, then the inside of the skirt: seen from below & when the wearer sits."""
        return shell.at((180 + 360 * u)[None], np.interp(v, [0, 0.12, 1], [0.0, 0.012, 0.19])[:, None], np.interp(v, [0, 0.12, 1], [0.0, -0.005, -0.006])[:, None])
    part.add(lining, 20, [0, 0.12, 0.55, 1.0], "Trim", "torso", wrap=True, face="inside", px=(120, 60), key="lining", paint=plain((0.15, 0.15, 0.165), 0.7))


def panel(part: Part, shell: Shell, edge0, edge1, y0, y1, thick, nu, nv, paint, px, key, mirror=False, mat="Jacket") -> None:
    """A layer of cloth whose sides follow edge0(t) & edge1(t) in degrees while t runs from y0 to y1."""
    def surf(u, v):
        vv = np.interp(lerp(y0, y1, v), shell.R[:, 0], shell.vk)
        phi = edge0(v)[:, None] * (1 - u) + edge1(v)[:, None] * u
        e = np.minimum(np.minimum(u, 1 - u)[None] * 2.2, np.minimum(v, 1 - v)[:, None] * 5)
        return shell.at(phi, vv[:, None], lerp(-0.0015, thick, smooth(0, 0.22, e) ** 0.5))
    part.add(surf, nu, nv, mat, "torso", face=(0, 0, -1), px=px, key=key, paint=paint, mirror=mirror)


# =====================================================================================================================
# 1. FEMALE, WOOL PEACOAT & SCARF
# =====================================================================================================================

_COAT = [(0.700, 0.1830, 0.142, 0.156, 2.3, 0), (0.725, 0.1825, 0.142, 0.156, 2.3, 0), (0.800, 0.1800, 0.138, 0.153, 2.3, 0), (0.880, 0.1805, 0.134, 0.150, 2.3, 0),
         (0.960, 0.1690, 0.123, 0.135, 2.25, 0), (1.045, 0.1440, 0.109, 0.111, 2.15, 0), (1.115, 0.1470, 0.114, 0.111, 2.15, 0), (1.190, 0.1610, 0.1315, 0.116, 2.15, 0),
         (1.245, 0.1690, 0.1365, 0.118, 2.2, 0), (1.330, 0.1710, 0.1160, 0.118, 2.25, 0.002), (1.385, 0.1640, 0.0960, 0.110, 2.25, 0.004), (1.420, 0.1390, 0.0800, 0.099, 2.15, 0.009),
         (1.448, 0.1000, 0.0670, 0.089, 2.05, 0.016), (1.468, 0.0740, 0.0580, 0.083, 2.0, 0.022)]


def messenger_bag(shell: Shell) -> Part:
    """Crossbody bag at the right hip, its strap running over the left shoulder; fills the "Backpack" slot of this archetype."""
    b = Part("Backpack")
    c, H, W, D = np.array([0.128, 0.985, 0.168]), 0.205, 0.275, 0.078
    ax = normed(np.array([0.80, 0, -0.60]))                                  # lies against the back of the hip
    nz = normed(np.array([0.60, 0, 0.80]))
    R = np.stack([ax, [0, 1.0, 0], nz])

    def body(u, v):
        s, q = superellipse(TAU * u, 4.5)
        k = curve([0, 0.08, 0.5, 0.95, 1], [0.90, 1.0, 1.0, 0.96, 0.90], v)[:, None]
        L = np.stack([W / 2 * k * s, ((v - 0.5) * H)[:, None] * np.ones_like(u), D / 2 * k * q], -1)
        return c + L @ R

    def hide(k):
        leather(k, 0.44)
        seam(k, (k.V - 0.07) * k.lv, along=k.U * k.lu)
        folds(k, 60, 50, 0.0008)
    b.add(body, 14, [0, 0.08, 0.5, 0.92, 1.0], "Backpack", "backpack", wrap=True, cap_lo=True, cap_hi=True, px=(620, 220), paint=hide)

    def flap(u, v):                                                          # over the top & down the outside
        t = np.interp(v, [0, 0.22, 0.34, 1.0], [0, 1, 2, 3])
        z = np.interp(t, [0, 1, 2, 3], [-D / 2 + 0.006, D / 2 - 0.006, D / 2 + 0.006, D / 2 + 0.0085])
        corner = 0.030 * smooth(0.80, 1.0, np.abs(2 * u - 1)) ** 2
        y = np.interp(t, [0, 1, 2, 3], [H / 2 + 0.006, H / 2 + 0.010, H / 2 - 0.006, -H * 0.24])[:, None] + corner * smooth(0.6, 1, v)[:, None]
        L = np.stack([((u - 0.5) * (W + 0.012))[None] * np.ones_like(y), y, z[:, None] * np.ones_like(u)], -1)
        return c + L @ R

    def paint_flap(k):
        leather(k, 0.40)
        edge = np.minimum(np.minimum(k.U, 1 - k.U) * k.lu, (1 - k.V) * k.lv)
        seam(k, edge - 0.009, along=k.U * k.lu + k.V * k.lv, offset=0.0016)
        folds(k, 55, 40, 0.0007)
        x, y = (k.U - 0.5) * k.lu, (k.V - 0.90) * k.lv
        tab = smooth(0.0165, 0.0158, np.abs(x)) * smooth(0.022, 0.0213, np.abs(y))
        k.height += (0.0016 * tab).astype(np.float32)
        ring = smooth(0.0075, 0.0068, np.hypot(x, y + 0.006))
        k.blend(ring, (0.95, 0.90, 0.74), 0.22, 0.95)
    b.add(flap, [0, 0.10, 0.5, 0.90, 1.0], [0, 0.11, 0.22, 0.34, 0.70, 1.0], "Backpack", "backpack", face=tuple(nz + [0, 0.6, 0]), two_sided=True, px=(430, 300), paint=paint_flap)
    keys = [(118, 1.055), (80, 1.085), (48, 1.140), (16, 1.215), (-16, 1.300), (-42, 1.375), (-72, 1.424), (-112, 1.418), (-146, 1.350), (-176, 1.245), (-206, 1.140), (-226, 1.070)]

    def paint_strap(k):
        webbing((0.21, 0.155, 0.115))(k)
        seam(k, (np.minimum(k.U, 1 - k.U) - 0.10) * k.lu, 0.0007, 0.0004)
    strap = strap_path(shell, keys, 0.034, 0.0045, 0.0095)
    b.add(strap, 6, 24, "Trim", "torso", wrap=True, px=(110, 900), paint=paint_strap)
    return b


def knit_scarf(part: Part, rgb=(0.800, 0.720, 0.590)) -> None:
    def yarn(k):
        knit(k, 6.0, 0.0018)
        k.col[:] = k.col / 0.86 * np.array(rgb, np.float32)
        k.col *= (1 + 0.05 * k.noise(2.2))[..., None]

    def loop(y0, r, thick, tilt, phase):
        t = np.linspace(0, TAU, 17)
        pts = np.stack([(0.066 + r) * np.sin(t), y0 + tilt * np.cos(t) + 0.005 * np.sin(2 * t + phase), 0.010 - (0.060 + r) * np.cos(t) - 0.006 * (np.cos(t) < 0)], -1)
        fat = thick * (1 + 0.12 * np.sin(3 * t + phase) + 0.10 * np.cos(t))
        return grid_tube(pts, fat * 0.72, fat * 1.05, ref=(0, 1, 0), deform=lambda a, v: 0.0022 * np.sin(3 * a + 9 * v))
    part.add(loop(1.462, 0.006, 0.0285, -0.012, 0.4), 9, 16, "Trim", "scarf", wrap=True, px=(150, 620), key="scarf", paint=yarn)
    part.add(loop(1.490, -0.003, 0.0235, -0.010, 2.1), 8, 16, "Trim", "scarf", wrap=True, px=(150, 620), key="scarf", paint=yarn)

    def tail(x0, x1, y1, z1, width):
        pts = [(x0 * 0.15, 1.480, -0.070), (x0 * 0.6, 1.452, -0.108), (x0 * 0.9 + x1 * 0.1, 1.380, -0.126), (lerp(x0, x1, 0.55), 1.285, -0.149), (x1, y1, z1)]
        return grid_tube(pts, [width * 0.80, width * 0.80, width * 0.9, width, width * 1.02], [0.011, 0.012, 0.0095, 0.0085, 0.0080], p=3.2, ref=(0.02, 0.05, -1),
                         deform=lambda a, v: 0.0012 * np.sin(5 * a + 4 * v))

    def paint_tail(k):
        yarn(k)
        for v0 in (0.84, 0.89, 0.94):
            k.blend(np.exp(-(((k.V - v0) * k.lv) / 0.0042) ** 4), (0.42, 0.14, 0.13))
    part.add(tail(0.020, 0.034, 1.130, -0.146, 0.040), 10, 8, "Trim", "torso", wrap=True, cap_hi=True, px=(190, 430), key="tail", paint=paint_tail)
    part.add(tail(-0.016, -0.026, 1.200, -0.149, 0.037), 10, 6, "Trim", "torso", wrap=True, cap_hi=True, px=(190, 430), key="tail", paint=paint_tail)


def build_coat(spec: CitizenSpec, head: Head) -> List[Part]:
    b = Part("CitizenBody")
    add_head(b, head)
    add_hands(b, 0.90, nails=(0.78, 0.30, 0.34))
    sh = Shell(_COAT)

    def princess(c):                                                          # shaped seams front & back, vent
        y = c.P[..., 1]
        sway = 0.030 * np.exp(-((y - 1.05) / 0.10) ** 2)
        for u0 in (0.36, 0.64, 0.12, 0.88):
            seam(c, (c.U - u0 - sway * np.sign(u0 - 0.5) * (0.2 if abs(u0 - 0.5) < 0.2 else -0.2)) * c.su + (y > 1.34) * 1.0, stitch=False)
        seam(c, np.minimum(c.U, 1 - c.U) * c.su + (y > 0.86) * 1.0, 0.0020, 0.0022, stitch=False)
    rows = [0, 0.032] + [sh.v_of(y) for y in (0.800, 0.880, 0.960, 1.010, 1.055, 1.115, 1.190, 1.245, 1.290, 1.335, 1.385, 1.420, 1.448)] + [1.0]
    closed_coat(b, sh, rows, 24, paint_jacket(sh, cloth_wool, princess))

    def edge_paint(c):
        cloth_wool(c)
        edge = np.minimum(np.minimum(c.U, 1 - c.U) * c.lu, np.minimum(c.V, 1 - c.V) * c.lv)
        seam(c, edge - 0.008, along=c.U * c.lu + c.V * c.lv, offset=0.0014)
        folds(c, 80, 90, 0.0010)
    # double-breasted front: the right side laps over the left
    panel(b, sh, lambda t: -24 - 3 * np.sin(np.pi * t), lambda t: 21 + 2 * np.sin(np.pi * t), 0.703, 1.285, 0.0055, [0, 0.07, 0.5, 0.93, 1], 9, edge_paint, (230, 560), "lap")
    for y in (0.930, 1.025, 1.120, 1.215):
        for phi in (-15.5, 13.0):
            button(b, sh, phi, y, 0.0135, lift=0.0055)
    # notched lapels & a broad collar that frame the scarf
    panel(b, sh, lambda t: lerp(3, 17, t), lambda t: np.interp(t, [0, 0.72, 0.80, 1.0], [7, 47, 50, 37]), 1.262, 1.415, 0.0105, 4, [0, 0.10, 0.3, 0.55, 0.72, 0.80, 0.92, 1.0],
          edge_paint, (180, 260), "lapel", mirror=True)
    collar(b, sh, cloth_wool, stand=0.040, fall=0.078, phi0=27, spread=46, out=0.018, droop=0.022)
    pg = pad_grid()
    b.add(on_shell(sh, 34, 70, 0.935, 0.985, 0.0060, skew=-5), pg, pg, "Jacket", "torso", face=(0.5, 0, -1), px=(130, 60), key="flap", paint=edge_paint, mirror=True)
    b.add(on_shell(sh, 128, 232, 1.030, 1.068, 0.0050), [0, 0.05, 0.28, 0.5, 0.72, 0.95, 1], pg, "Jacket", "torso", face=(0, 0, 1), px=(260, 60), paint=edge_paint)
    for phi in (134, 226):
        button(b, sh, phi, 1.049, 0.0115, lift=0.0050)
    sleeve(b, cloth_wool, rad=0.875, shoulder=(0.134, 1.362), inset=0.013)
    knit_scarf(b)
    trousers(b, cloth_denim, thigh=0.90, calf=0.84, hem=0.835, hip=0.955, hem_y=0.128, break_=0.8, top=0.90)
    footwear(b, "chelsea")
    return [b, hair_long(head, back=0.136, side=0.112, front=0.104, length=1.318), hair_bun(head), beanie(head, 0.022), glasses(head, (0.20, 0.095, 0.045), 23.5, 21.5, 2.25),
            messenger_bag(sh), smartphone(), coffee_cup(), grocery_bag(), umbrella()]


# =====================================================================================================================
# 2. PNW HIKER, GORE-TEX SHELL OVER FLANNEL
# =====================================================================================================================

def build_hiker(spec: CitizenSpec, head: Head) -> List[Part]:
    b = Part("CitizenBody")
    add_head(b, head)
    add_hands(b, 1.06)
    R = scaled_rings(_JACKET_RINGS, 1.045, 1.06, above=lambda y: 1 + 0.02 * smooth(1.05, 1.28, y))
    R[0] = (0.795, 0.1955, 0.138, 0.162, 2.35, 0)
    R[1] = (0.825, 0.1965, 0.139, 0.162, 2.35, 0)
    R[-3:, 1:4] = np.array(_JACKET_RINGS)[-3:, 1:4] * [1.06, 1.05, 1.03]
    sh = Shell(R)
    gap = lambda v: curve([0, 0.12, 0.45, 0.72, 0.90, 1.0], [21, 18, 13, 17, 31, 38], v)

    def taped(c):                                                             # welded zips, storm yoke, hem cord
        y = c.P[..., 1]
        a = (c.U - 0.5) * c.su
        for s in (-1, 1):
            d = np.hypot((np.abs(c.U - 0.5) - 0.335) * c.su + 0.10 * (y - 1.22), np.clip(np.abs(y - 1.225) - 0.065, 0, None))
            c.height += (0.0011 * smooth(0.0085, 0.0070, d) - 0.0015 * np.exp(-(d / 0.0011) ** 2)).astype(np.float32)
            c.blend(np.exp(-(d / 0.0010) ** 2), (0.13, 0.13, 0.14))
        seam(c, y - 0.830 + 0 * a, along=c.U * c.lu)
    vs = np.array([0.0, 0.04] + [sh.v_of(y) for y in (0.880, 0.975, 1.045, 1.120, 1.200, 1.275, 1.338, 1.388, 1.422, 1.450)] + [1.0])
    us = np.concatenate([[0, 0.030], np.linspace(0.030, 0.970, 23)[1:-1], [0.970, 1.0]])
    b.add(open_front(sh, gap, 0.009), us, vs, "Jacket", "torso", face="axis", px=(1060, 700), paint=paint_jacket(sh, cloth_shell, taped))
    b.add(lambda u, v: sh.at(gap(v)[:, None] + 0.5 + 26 * u[None], v[:, None], -0.0095), 2, 8, "Trim", "torso", face=(0, 0, 1), px=(90, 300), key="lining",
          paint=plain((0.20, 0.21, 0.22), 0.6, 0, 0.0001), mirror=True)
    shirt = shirt_rings(R, 0.014)

    def plaid(c):
        flannel(c)
        x = (c.U - 0.5) * c.su                                                 # placket with pearl snaps
        seam(c, np.abs(x) - 0.016)
        folds(c, 70, 90, 0.0013)
        for k in range(8):
            d = np.hypot(x, (c.V - 0.06 - 0.118 * k) * c.sv)
            c.height += (0.0012 * smooth(0.0062, 0.0052, d)).astype(np.float32)
            c.blend(smooth(0.0062, 0.0056, d), (0.80, 0.78, 0.73), 0.18)
            c.blend(smooth(0.0068, 0.0064, d) * smooth(0.0052, 0.0056, d), (0.45, 0.44, 0.42), 0.25, 0.9)
    under = under_shirt(b, shirt, plaid, phi=60, y0=0.865, neck=False)
    collar(b, under, flannel, stand=0.026, fall=0.062, phi0=13, spread=34, out=0.008, mat="Trim", droop=0.030)
    collar(b, sh, cloth_shell, stand=0.040, fall=0.030, phi0=35, spread=30, out=0.010)
    draped_hood(b, cloth_shell, 1.18, y=1.468, back=0.108)
    front_zip(b, sh, gap)
    pg = pad_grid()

    def flap_paint(c):
        cloth_shell(c)
        e = np.minimum(np.minimum(c.U, 1 - c.U) * c.lu, np.minimum(c.V, 1 - c.V) * c.lv)
        seam(c, e - 0.007, along=c.U * c.lu + c.V * c.lv, offset=0.0015)
    b.add(on_shell(sh, 30, 64, 0.885, 1.005, 0.0075), pg, pg, "Jacket", "torso", face=(0.5, 0, -1), px=(140, 130), key="pocket", paint=flap_paint, mirror=True)
    b.add(on_shell(sh, 28, 66, 0.985, 1.020, 0.0115), pg, [0, 0.15, 0.85, 1], "Jacket", "torso", face=(0.5, 0, -1), px=(140, 50), key="flap", paint=flap_paint, mirror=True)
    for s in (-1, 1):
        b.add(strap_path(sh, [(s * 39, 1.425), (s * 33, 1.375), (s * 27, 1.315), (s * 27, 1.275)], 0.0045, 0.0045, 0.0065), 4, 4, "Trim", "torso", wrap=True, px=(20, 200),
              key="cord", paint=webbing((0.80, 0.44, 0.13)))
    sleeve(b, cloth_shell, rad=1.07, shoulder=(0.150, 1.360), cuff="tab")
    trousers(b, cloth_chino, thigh=1.06, calf=1.08, hem=1.10, hip=1.03, hem_y=0.078, break_=1.5, pockets=True)
    footwear(b, "hiker")
    return [b, hair_short(head, 23.0, 8.0, 7.0, 4), beanie(head, 0.006), cap(head), glasses(head, (0.05, 0.05, 0.055), 25.0, 18.0, 3.2), beard(head, 11.0, 6.5),
            backpack(sh, back=0.156, depth=0.140), smartphone(), coffee_cup(), grocery_bag(), umbrella()]


# =====================================================================================================================
# 3. PUFFER JACKET OVER A HOODIE
# =====================================================================================================================

BAFFLES = 8


def _pillow(t):
    """Cross-section of down baffles: full in the middle, pinched at the stitching."""
    return np.abs(np.sin(np.pi * t)) ** 0.62


def build_puffer(spec: CitizenSpec, head: Head) -> List[Part]:
    b = Part("CitizenBody")
    add_head(b, head)
    add_hands(b, 0.95)
    R = scaled_rings(_JACKET_RINGS, 1.0, 1.0, inset=0.004)
    R[0] = (0.868, 0.1850, 0.128, 0.150, 2.35, 0)
    R[1] = (0.885, 0.1860, 0.130, 0.151, 2.35, 0)
    R[2, 1:4] = (0.1810, 0.127, 0.145)
    R[3, 1:4] = (0.1745, 0.124, 0.131)
    R[4, 1:4] = (0.1690, 0.123, 0.121)
    amp = lambda v: 0.0165 * (1 - 0.55 * smooth(0.80, 1.0, v))
    sh = Shell(R, puff=lambda phi, v: amp(v) * (_pillow(v * BAFFLES) - 0.35) * (1 + 0.10 * np.sin(np.radians(phi) * 7 + 2.4 * np.floor(v * BAFFLES))))

    def quilted(n, axis_len=None):
        def paint(c):
            cloth_puffer(c)
            t = c.V * n
            d = (t - np.round(t)) / n * c.lv
            near = np.exp(-(np.abs(d) / 0.020) ** 1.5)
            gather = c.noise(9, 70) + 0.6 * c.noise(4.5, 50)                    # puckers run out of the stitching
            c.height += (0.00125 * gather * near).astype(np.float32)
            folds(c, 48, 40, 0.0016, 1 - near)
            seam(c, d, 0.0013, 0.0016, along=c.U * c.lu, offset=0.0001)
            c.ao *= (1 - 0.45 * np.exp(-(d / 0.0045) ** 2)).astype(np.float32)
        return paint
    steps = np.array([0.0, 0.16, 0.5, 0.84])
    rows = np.concatenate([(k + steps) / BAFFLES for k in range(BAFFLES)] + [[1.0]])
    closed_coat(b, sh, rows, 20, quilted(BAFFLES))

    def zip_paint(c):
        zipper(c)
    v0, v1 = 0.004, 0.995

    def zip_strip(u, v):
        return sh.at(lerp(-3.6, 3.6, u)[None], np.clip(v, v0, v1)[:, None], np.interp(u, [0, 0.5, 1], [0.0005, 0.0045, 0.0005])[None])
    b.add(zip_strip, 2, v1 * rows, "Trim", "torso", face=(0, 0, -1), px=(70, 620), key="zip", paint=zip_paint)
    # zipped-up funnel collar made of two more baffles
    top = sh.at(0, 1.0)

    def funnel(u, v):
        phi = 180 + 360 * u
        base = sh.at(phi, 0.985, 0.0)
        n = normed((base - [0, 0, 0.014]) * [1, 0, 1])
        h = np.interp(v, [0, 0.42, 0.78, 0.90, 1.0], [-0.006, 0.026, 0.046, 0.045, 0.012])
        w = np.interp(v, [0, 0.21, 0.42, 0.62, 0.78, 0.90, 1.0], [0.002, 0.013, 0.003, 0.012, 0.004, -0.007, -0.009])
        P = base[None] + n[None] * w[:, None, None]
        P[..., 1] += h[:, None] - 0.008 * np.exp(-(np.minimum(phi % 360, 360 - phi % 360) / 40) ** 2) * smooth(0, 0.4, v)[:, None]
        return P
    b.add(funnel, 18, [0, 0.21, 0.42, 0.62, 0.78, 0.90, 1.0], "Jacket", "torso", wrap=True, px=(520, 130), paint=quilted(2), face="axis")
    draped_hood(b, lambda c: (cloth_puffer(c), quilted(5)(c)), 1.15, y=1.490, back=0.118)
    hoodie = lambda c: (cloth_jersey(c, (0.60, 0.60, 0.605)), c.__setattr__("col", c.col * (1 + 0.10 * c.noise(0.9, 3))[..., None].astype(np.float32)))

    def hem_rib(u, v):                                                          # the hoodie shows below the jacket
        P = rib.at(360 * u, 0.0)
        return np.stack([P + [0, dy, 0] for dy in np.interp(v, [0, 1], [-0.050, 0.014])])
    rib = Shell([(0.868, 0.1825, 0.1225, 0.1465, 2.75, 0), (0.95, 0.17, 0.12, 0.13, 2.75, 0)])
    b.add(hem_rib, 20, 1, "Trim", "torso", wrap=True, px=(560, 60), paint=lambda c: (hoodie(c), knit(c, 4.0, 0.0009)))
    for s in (-1, 1):
        b.add(strap_path(sh, [(s * 20, 1.462), (s * 15, 1.420), (s * 13, 1.365), (s * 14, 1.320)], 0.0050, 0.0050, 0.0050), 4, 4, "Trim", "torso", wrap=True, px=(20, 200),
              key="cord", paint=webbing((0.86, 0.86, 0.84)))
    pg = pad_grid()
    b.add(on_shell(sh, 44, 56, 0.935, 1.055, 0.0035, skew=-10), pg, pg, "Trim", "torso", face=(0.5, 0, -1), px=(50, 120), key="pocketzip", paint=zip_paint, mirror=True)
    b.add(on_shell(sh, -44, -27, 1.262, 1.300, 0.0045), pg, pg, "Trim", "torso", face=(-0.3, 0, -1), px=(70, 50), paint=_label)
    nb = 8
    srows = np.concatenate([(k + np.array([0.0, 0.2, 0.75])) / nb for k in range(nb)] + [[1.0]])
    sleeve(b, quilted(nb), rad=0.965, rows=srows, nu=10, cuff="knit", end=0.886, shoulder=(0.145, 1.358),
           puff=lambda a, v: 0.0135 * (_pillow(v * nb) - 0.35) * (1 - 0.35 * smooth(0.8, 1, v)))
    trousers(b, lambda c: (cloth_jersey(c), folds(c, 60, 36, 0.0012)), thigh=1.03, calf=0.98, hem=0.80, hip=0.985, top=0.92, hem_y=0.118, break_=1.5)

    def ankle(u, v):
        a = TAU * u
        y = np.interp(v, [0, 0.5, 1], [0.074, 0.100, 0.128])
        r = np.interp(v, [0, 0.12, 0.88, 1], [0.94, 1.0, 1.03, 0.98])
        return np.stack([0.0950 + 0.0435 * r[:, None] * np.sin(a), y[:, None] * np.ones_like(a), 0.004 + 0.0525 * r[:, None] * np.cos(a)], -1)
    b.add(ankle, 12, [0, 0.12, 0.88, 1], "Pants", "leg_r", wrap=True, px=(260, 60), key="anklerib", paint=lambda c: knit(c, 3.6, 0.0009), mirror=True)
    footwear(b, "runner")
    return [b, hair_curly(head, 30.0, 8), hair_short(head, 17.0, 4.5, 12.0, 9), beanie(head, 0.018), glasses(head, (0.06, 0.06, 0.07), 24.0, 20.5, 2.1),
            backpack(sh, back=0.168, depth=0.120), smartphone(), coffee_cup(), grocery_bag(), umbrella()]


def _label(c) -> None:
    """Woven brand label: a line of firs over a river."""
    c.col[:] = (0.86, 0.85, 0.81)
    c.rough[:] = 0.8
    x, y = (c.U - 0.5) * c.lu * 1000, (c.V - 0.5) * c.lv * 1000
    edge = np.minimum(np.minimum(c.U, 1 - c.U) * c.lu, np.minimum(c.V, 1 - c.V) * c.lv) * 1000
    c.blend(edge < 1.6, (0.10, 0.12, 0.13))
    saw = np.abs((x / 7.0) % 1.0 - 0.5) * 2
    c.blend((y < 8 - 13 * saw) & (y > -4) & (np.abs(x) < 17), (0.10, 0.24, 0.20))
    c.blend((np.abs(y + 7.5 - 1.2 * np.sin(x / 3.0)) < 1.1) & (np.abs(x) < 17), (0.16, 0.34, 0.50))


# =====================================================================================================================
# 4. RUNNER, FLEECE VEST OVER A HENLEY
# =====================================================================================================================

def build_runner(spec: CitizenSpec, head: Head) -> List[Part]:
    b = Part("CitizenBody")
    add_head(b, head)
    add_hands(b, 0.99)
    R = scaled_rings(_JACKET_RINGS, 0.945, 0.935)
    R[0] = (0.868, 0.1800, 0.124, 0.1445, 2.3, 0)
    R[1] = (0.890, 0.1795, 0.124, 0.1440, 2.3, 0)
    R[2, 1:4] = (0.1755, 0.122, 0.140)
    R[3, 1:4] = (0.1660, 0.116, 0.128)
    R[-4:, 1] = (0.1630, 0.1380, 0.1010, 0.0745)
    diamonds = lambda phi, v: 0.0034 * np.abs(np.sin(np.pi * v * 9)) ** 0.7 * (v < 0.78)
    sh = Shell(R, puff=diamonds)
    gap = lambda v: curve([0, 0.5, 0.74, 0.90, 1.0], [1.2, 1.2, 8, 24, 33], v)

    def vest(c):
        cloth_fleece(c)
        y = c.P[..., 1]
        body = smooth(1.262, 1.256, y)
        # quilted nylon body below a fleece yoke
        c.rough[:] = lerp(c.rough, 0.52, body)
        c.height *= (1 - 0.85 * body).astype(np.float32)
        t = c.V * 9
        d = (t - np.round(t)) / 9 * c.lv
        near = np.exp(-(np.abs(d) / 0.014) ** 1.5) * body
        c.height += (0.0008 * (c.noise(8, 50) + 0.5 * c.noise(4, 40)) * near).astype(np.float32)
        seam(c, np.where(body > 0.5, d, 1.0), 0.0012, 0.0012, along=c.U * c.lu, offset=0.0001)
        seam(c, y - 1.259, 0.0016, 0.0014, along=c.U * c.lu)
        for u0 in (0.25, 0.75):
            seam(c, (c.U - u0) * c.su)
        seam(c, (np.minimum(c.U, 1 - c.U) - 0.05) * c.lu)
        seam(c, (c.V - 0.03) * c.lv, along=c.U * c.lu)
        c.blend(np.exp(-((y - 1.248) / 0.0028) ** 4) * 0.85, (0.985, 0.985, 0.97), 0.25)   # reflective piping
    vs = np.sort(np.concatenate([[0.0, 0.03], np.linspace(0.03, sh.v_of(1.259), 15)[1:], [sh.v_of(y) for y in (1.300, 1.338, 1.388, 1.422, 1.450)], [1.0]]))
    us = np.concatenate([[0, 0.030], np.linspace(0.030, 0.970, 21)[1:-1], [0.970, 1.0]])
    b.add(open_front(sh, gap, 0.008), us, vs, "Jacket", "torso", face="axis", px=(1060, 600), paint=vest)
    front_zip(b, sh, gap, 0.01, 0.985, 3.0)
    collar(b, sh, cloth_fleece, stand=0.044, fall=0.006, phi0=33, spread=26, out=0.0055, droop=0.006)

    def waffle(c):
        cloth_jersey(c, (0.560, 0.575, 0.600))
        p, q = _thread(c, 4.2, 4.2)
        cell = np.maximum(np.cos(p), np.cos(q))
        c.height += (0.00042 * smooth(-0.2, 0.9, cell)).astype(np.float32)
        c.ao *= lerp(0.72, 1.0, smooth(-0.3, 0.7, cell))
        c.col *= (1 + 0.05 * c.noise(0.9, 2.5))[..., None]

    def henley(c):
        waffle(c)
        x, top = (c.U - 0.5) * c.su, (1 - c.V) * c.lv
        on = smooth(0.0125, 0.0118, np.abs(x)) * smooth(0.132, 0.130, top)
        c.height = np.where(on > 0.5, 0.0012, c.height).astype(np.float32)
        seam(c, np.where(top < 0.13, np.abs(x) - 0.0112, 1.0))
        for k in range(3):
            d = np.hypot(x, top - 0.026 - 0.042 * k)
            c.height += (0.0013 * smooth(0.0056, 0.0046, d)).astype(np.float32)
            c.blend(smooth(0.0056, 0.0050, d), (0.88, 0.86, 0.80), 0.25)
    under_shirt(b, shirt_rings(R, 0.011), henley, phi=44, rows=8, y0=1.14)
    hem = Shell([(0.868, 0.1775, 0.1190, 0.1415, 2.8, 0), (0.95, 0.168, 0.115, 0.13, 2.8, 0)])

    def tail(u, v):
        P = hem.at(360 * u, 0.0)
        return np.stack([P + [0, dy, 0] for dy in np.interp(v, [0, 1], [-0.046, 0.014])])
    b.add(tail, 20, 1, "Trim", "torso", wrap=True, px=(560, 60), paint=waffle)

    def armhole(u, v):                                                         # bound edge where the vest ends & the sleeve begins
        t = TAU * v
        C = np.stack([0.1625 + 0.0110 * np.sin(t) - 0.010 * smooth(0.3, 1, np.sin(t)), 1.3290 + 0.0690 * np.sin(t), 0.005 - 0.0690 * np.cos(t)], -1)
        out = normed(np.stack([0 * t + 0.25, np.sin(t), -np.cos(t)], -1))
        a = TAU * u
        return C[:, None] + out[:, None] * (0.0036 * np.cos(a))[None, :, None] + np.array([1.0, 0, 0]) * (0.0060 * np.sin(a))[None, :, None]
    b.add(armhole, 5, 16, "Trim", "torso", wrap=True, px=(40, 300), key="binding", paint=webbing((0.11, 0.115, 0.125)), mirror=True)
    pg = pad_grid()
    b.add(on_shell(sh, 42, 52, 0.935, 1.050, 0.0035, skew=-9), pg, pg, "Trim", "torso", face=(0.5, 0, -1), px=(50, 120), key="pocketzip", paint=zipper, mirror=True)
    b.add(on_shell(sh, -46, -30, 1.290, 1.324, 0.0040), pg, pg, "Trim", "torso", face=(-0.3, 0, -1), px=(70, 50), paint=_label)
    sleeve(b, waffle, rad=0.875, shoulder=(0.140, 1.355), cuff="knit", mat="Trim", end=0.880)

    def sporty(c):
        y = c.P[..., 1]
        side = (c.U - 0.56 - 0.05 * np.sin((y - 0.3) * 7)) * c.su
        c.height += (0.0004 * smooth(0.016, 0.014, np.abs(side))).astype(np.float32)
        c.blend(smooth(0.016, 0.0150, np.abs(side)) * 0.55, (0.58, 0.58, 0.60), 0.62)
        dash = (np.abs(side - 0.021) < 0.0022) & (y < 0.44) & (np.sin(y * 420) > -0.3)
        c.blend(dash, (0.99, 0.99, 0.985), 0.22)
    trousers(b, cloth_tights, thigh=0.895, calf=0.865, hem=0.690, hip=0.965, top=0.91, hem_y=0.088, break_=0.35, paint_more=sporty)
    footwear(b, "runner")
    return [b, hair_short(head, 14.0, 6.0, 5.0, 12), hair_long(head, back=0.128, side=0.104, front=0.100, length=1.375, wave=0.7), cap(head),
            glasses(head, (0.34, 0.34, 0.36), 24.0, 17.5, 2.6), beard(head, 6.0, 4.5), smartphone(), coffee_cup(), grocery_bag(), umbrella()]


# =====================================================================================================================
# THE FOUR
# =====================================================================================================================

_HELD = ("Smartphone", "CoffeeCup", "GroceryBag", "Umbrella")

SPECS: Dict[str, CitizenSpec] = {
    "female_coat": CitizenSpec(
        "female_coat", ASSETS / "v17_citizen_female_coat.glb", "v17_coat", 1.66, 15_500,
        Face(width=0.955, jaw=0.90, chin=-0.5, chin_w=0.80, cheek=3.7, hollow=0.3, brow=0.7, nose=0.84, nose_w=0.87, hump=-1.0, lips=1.22, mouth_w=22.3, eye_open=1.16,
             eye_tilt=2.3, brow_y=1.6, brow_thick=0.82, neck=0.86, adam=0.0, lashes=6.2, age=0.04, stubble=0.0, lip_color=(0.84, 0.475, 0.480)),
        build_coat, ("CitizenBody", "Hair_Long", "Hair_Bun", "Beanie", "Glasses", "Backpack") + _HELD, seed=21),
    "pnw_hiker": CitizenSpec(
        "pnw_hiker", ASSETS / "v17_citizen_pnw_hiker.glb", "v17_hiker", 1.79, 15_500,
        Face(width=1.025, jaw=1.10, chin=1.4, chin_w=1.16, cheek=3.6, hollow=1.5, brow=4.6, nose=1.07, nose_w=1.08, hump=1.5, lips=0.84, mouth_w=24.6, eye_open=0.88,
             eye_tilt=0.9, brow_y=-1.6, brow_thick=1.55, neck=1.12, adam=3.4, lashes=3.6, age=0.52, stubble=0.70),
        build_hiker, ("CitizenBody", "Hair_Short", "Beanie", "Cap", "Glasses", "Beard", "Backpack") + _HELD, seed=22),
    "puffer_casual": CitizenSpec(
        "puffer_casual", ASSETS / "v17_citizen_puffer_casual.glb", "v17_puffer", 1.71, 15_500,
        Face(width=0.985, jaw=0.965, chin=0.2, chin_w=0.94, cheek=3.0, hollow=0.6, brow=1.7, nose=0.90, nose_w=1.02, hump=-0.5, lips=1.16, mouth_w=23.0, eye_open=1.07,
             eye_tilt=1.9, brow_y=0.4, brow_thick=1.15, neck=0.95, adam=1.0, lashes=5.0, age=0.03, stubble=0.05, lip_color=(0.855, 0.575, 0.550)),
        build_puffer, ("CitizenBody", "Hair_Curly", "Hair_Short", "Beanie", "Glasses", "Backpack") + _HELD, seed=23),
    "runner_senior": CitizenSpec(
        "runner_senior", ASSETS / "v17_citizen_runner_senior.glb", "v17_runner", 1.75, 15_500,
        Face(width=0.99, jaw=0.985, chin=0.6, chin_w=1.0, cheek=3.9, hollow=2.7, brow=3.5, nose=1.06, nose_w=1.07, hump=1.0, lips=0.74, mouth_w=23.8, eye_open=0.90,
             eye_tilt=0.3, brow_y=-0.6, brow_thick=1.30, neck=0.96, adam=3.2, lashes=3.2, age=1.0, stubble=0.22),
        build_runner, ("CitizenBody", "Hair_Short", "Hair_Long", "Cap", "Glasses", "Beard") + _HELD, seed=24, atlas={"Trim": 2048}),
}
ALIASES = {"coat": "female_coat", "hiker": "pnw_hiker", "puffer": "puffer_casual", "runner": "runner_senior"}


if __name__ == "__main__":
    try:
        code = run_cli(SPECS, ALIASES, __doc__)
    except Exception:
        traceback.print_exc()
        code = 1
    sys.exit(code)
