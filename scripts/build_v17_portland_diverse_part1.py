#!/usr/bin/env python3
"""
V17 DIVERSE PORTLAND, PART 1: a child, a parent with a stroller, a senior with a cane & a plus-size Portlander
==============================================================================================================
Build all:      /Applications/Blender.app/Contents/MacOS/Blender --background --python scripts/build_v17_portland_diverse_part1.py
Build one:      ... --python scripts/build_v17_portland_diverse_part1.py -- --only stroller --render /tmp/diverse
Check only:     python3 scripts/build_v17_portland_diverse_part1.py --dry-run          (any Python with NumPy; no bpy, writes nothing)

    child        1.19 m   open rain jacket over a striped tee, cuffed jeans, bright sneakers, school pack
    stroller     1.66 m   long knit cardigan, Breton tee, jeans, diaper tote, and a city stroller with a baby in it
    elderly      1.65 m   wool overcoat, button cardigan, scarf, creased slacks, reading glasses, crook cane
    plus_size    1.74 m   open flannel over a tee, jeans, skate shoes; septum ring & nostril stud

Anatomy, cloth, baking & materials live in build_v15_skeleton_npcs.py. What is new here
  * SculptHead: smile, full cheeks, double chin, jowls & eye bags on top of the shared face.
  * SculptPart: geometry may be reshaped after its skin weights were taken, which gives children a big head on the shared
    joints, and parts may be static. Stroller_Root hangs below the Armature, not below a bone, so the stroller never bobs.
  * Everything is authored in skeleton space and scaled by the Armature, like the clips. The handlebar & the cane are fitted
    to walk_stroller & walk_elderly_cane as soon as npc_motion_clips.json has them; until then they use the briefed numbers.
"""

from __future__ import annotations

import argparse
import math
import shutil
import sys
import traceback
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.dont_write_bytecode = True

import numpy as np                                                                       # noqa: E402

import build_v15_skeleton_npcs as lib                                                    # noqa: E402
from build_v15_skeleton_npcs import (                                                     # noqa: E402
    ASSETS, BI, BONES, CHIN_Y, CLIPS, EYE_X, EYE_Y, GRIP, HEAD_US, HEAD_VS, JOINTS, ROW, SKULL, TAU, CitizenSpec, Face, Head, Part, Shell, add_hands, add_head, add_lids,
    backpack, beanie, beard, box_surface, cap, cloth_chino, cloth_denim, cloth_fleece, cloth_jersey, cloth_puffer, cloth_shell, cloth_wool, coffee_cup, collar, curve,
    draped_hood, folds, footwear, front_zip, gauss, glasses, grid_tube, grocery_bag, hair_bun, hair_cap, hair_long, hair_short, knit, leather, lerp, lock, normed, on_shell,
    open_front, pad_grid, paint_head, paint_jacket, paint_strands, plain, pose_matrices, seam, shirt_rings, sleeve, smartphone, smooth, strap_path, superellipse, trousers,
    umbrella, under_shirt, vertex_normals, webbing, weigh, _thread)
from build_v17_citizen_archetypes import _COAT, button, messenger_bag, panel              # noqa: E402

bpy = lib.bpy
Warp = Callable[[np.ndarray], np.ndarray]


# =====================================================================================================================
# 1. PARTS THAT CAN BE RESHAPED OR STAND STILL
# =====================================================================================================================

class SculptPart(Part):
    """
    A Part whose patches may be moved after their weights were taken. `post` maps a tag to a function on positions.
    A static part has no skin: it becomes a node at `origin` below `parent`.
    """

    def __init__(self, name: str, post: Optional[Dict[str, Warp]] = None, static=False, origin=(0, 0, 0), parent: str = "Armature"):
        super().__init__(name)
        self.post, self.static, self.origin, self.parent = post or {}, static, np.array(origin, float), parent

    @classmethod
    def of(cls, part: Part, **kw) -> "SculptPart":
        new = cls(part.name, **kw)
        new.patches, new.raw = part.patches, part.raw
        return new

    def assemble(self, atlases) -> None:
        V, N, T, UV, M, W, mats, base = [], [], [], [], [], [], [], 0
        pieces = []
        for p in self.patches:
            v, _, t, uv = self._mesh_patch(p, atlases)
            move = getattr(p, "post", None)
            pieces.append((v, t, uv, p.mat, p.tag, move))
            if p.mirror:
                twin = p.tag[:-2] + "_l" if p.tag.endswith("_r") else p.tag[:-2] + "_L" if p.tag.endswith("_R") else p.tag
                pieces.append((v * [-1, 1, 1], t[:, ::-1], uv[:, ::-1], p.mat, twin, move))
        pieces += [(v, t, uv, mat, tag, None) for v, t, uv, mat, tag in self.raw]
        for v, t, uv, mat, tag, move in pieces:
            if mat not in mats:
                mats.append(mat)
            W.append(np.zeros((len(v), 19)) if self.static else weigh(tag, v))
            move = move or self.post.get(tag)
            if move is not None:
                v = move(v)
            V.append(v)
            N.append(vertex_normals(v, t))
            T.append(t + base)
            UV.append(uv)
            M.append(np.full(len(t), mats.index(mat)))
            base += len(v)
        self.verts, self.normals, self.weights = np.concatenate(V), np.concatenate(N), np.concatenate(W)
        self.tris, self.uvs, self.mat_idx, self.mats = np.concatenate(T).astype(np.int64), np.concatenate(UV), np.concatenate(M), mats


def reshape(part: Part, fn: Warp, first: int = 0, tags: Tuple[str, ...] = ()) -> None:
    """Sculpts patches before they are sampled, baked & weighted."""
    for p in part.patches[first:]:
        if not tags or p.tag in tags:
            p.surf = (lambda s: lambda u, v: fn(s(u, v)))(p.surf)


def repaint(part: Part, key: str, extra=None, instead=None) -> None:
    """Adds to, or replaces, the paint of every patch with this key."""
    hit = [p for p in part.patches if p.key == key]
    assert hit, f"{part.name} has no patch {key!r}"
    for p in hit:
        p.paint = instead if instead else (lambda old: lambda c: (old(c), extra(c)))(p.paint)


def rot_x(deg: float) -> np.ndarray:
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return np.array([[1, 0, 0], [0, c, -s], [0, s, c]])


def placed(R: np.ndarray, at, about=(0, 0, 0), scale=1.0) -> Warp:
    at, about = np.asarray(at, float), np.asarray(about, float)
    return lambda P: (P - about) * scale @ R.T + at


def blob(centre, radii, axes=None, bump=None, squash=1.0):
    """Ellipsoid with poles along its second axis; add it with both poles."""
    c, r, R = np.asarray(centre, float), np.asarray(radii, float), np.eye(3) if axes is None else np.asarray(axes, float)

    def surf(u, v):
        a, lat = TAU * u[None], (np.pi * (v - 0.5))[:, None]
        ring = np.cos(lat) ** squash
        L = np.stack([ring * np.sin(a), np.sin(lat) * np.ones_like(a), ring * np.cos(a)], -1)
        if bump is not None:
            L = L * (1 + bump(a, v[:, None]))[..., None]
        return c + (L * r) @ R
    return surf


def add_blob(part, centre, radii, nu, nv, mat, tag, px, paint, axes=None, bump=None, squash=1.0, **kw):
    vs = np.linspace(0, 1, nv + 1)
    return part.add(blob(centre, radii, axes, bump, squash), nu, vs, mat, tag, wrap=True, pole_lo=True, pole_hi=True, px=px, paint=paint, **kw)


def on_shoulder(rings, start: float) -> Warp:
    """Lays the head of a sleeve on the shoulder line of its own garment instead of on top of it."""
    R = np.asarray(rings, float)
    k = int(np.argmax(np.where(R[:, 0] > 1.25, R[:, 1], 0)))
    hw, top = R[k:, 1][::-1], R[k:, 0][::-1]                                    # height of the yoke over x
    tip_x = float(np.interp(1.375, R[k:, 0], R[k:, 1]))

    def warp(P):
        x, y, z = P[..., 0], P[..., 1], P[..., 2]
        over = np.maximum(x - tip_x, 0)
        line = np.where(x < tip_x, np.interp(x, hw, top), 1.375 - 0.50 * over - 4.2 * over ** 2)
        line = line + lerp(-0.008, 0.0045, smooth(start, start + 0.035, x)) - 6.5 * z ** 2
        soft = 0.011
        low = line - soft * np.logaddexp(0, (line - y) / soft - 0.35)
        return np.stack([x, np.where(y > 1.20, lerp(y, np.minimum(low, y), smooth(1.20, 1.27, y)), y), z], -1)
    return warp


def soft_sleeve(part: Part, cloth, rings, out: float = 0.0, **kw) -> None:
    """A sleeve that grows out of the shoulder; `out` moves the arm away from a wide body, less so at the shoulder."""
    first = len(part.patches)
    sleeve(part, cloth, **kw)
    lay = on_shoulder(rings, kw["shoulder"][0])
    reshape(part, lambda P: lay(P + np.stack([out * lerp(1.0, 0.42, smooth(1.16, 1.36, P[..., 1])), 0 * P[..., 1], 0 * P[..., 1]], -1)), first)


def slim(part: Part, k: float, mat="Trim") -> None:
    """Thins every tube of a part around its own centre line."""
    ring = np.array([0, 0.25, 0.5, 0.75])
    for p in part.patches:
        if p.mat == mat:
            p.surf = (lambda s: lambda u, v: (lambda C: C + (s(u, v) - C) * k)(s(ring, v).mean(axis=1, keepdims=True)))(p.surf)


def coloured(cloth, rgb, gain=1.14):
    """A neutral cloth in a colour of its own, for slots the game does not tint."""
    def paint(c):
        cloth(c)
        c.col *= np.array(rgb, np.float32) * gain
    return paint


# =====================================================================================================================
# 2. FACES
# =====================================================================================================================

@dataclass
class Flesh:
    """Soft tissue over the shared skull, in millimetres."""
    smile: float = 0.0          # lift of the corners of the mouth
    apple: float = 0.0          # cheeks bunched up below the eyes
    full: float = 0.0           # lower cheeks
    chin2: float = 0.0          # double chin
    nape: float = 0.0           # soft tissue around the neck
    jowl: float = 0.0
    bags: float = 0.0
    fold: float = 0.0           # depth of the nasolabial fold


class SculptHead(Head):
    def __init__(self, face: Face, flesh: Flesh):
        self.flesh = flesh
        super().__init__(face)

    def _rows_at(self, u):
        phi, Y = super()._rows_at(u)
        if self.flesh.smile:
            q = np.abs(superellipse(np.radians(phi), lib._P_FRONT)[0]) * 57.0 / self.f.mouth_w
            lift = self.flesh.smile * (smooth(0.20, 1.02, q) * (1 - smooth(1.25, 2.0, q)) - 0.16 * (1 - smooth(0.2, 0.7, q))) * (np.abs(phi) < 90) * 0.001
            for name, w in (("fold", 0.45), ("lip_lo", 0.9), ("lip_lo_full", 1), ("stomion", 1), ("lip_up_full", 1), ("lip_up", 1), ("subnasale", 0.3)):
                Y[ROW[name]] += lift * w
            for k in range(1, len(Y)):
                Y[k] = np.maximum(Y[k], Y[k - 1] + 0.0007)
            Y = np.minimum(Y, lib.CROWN_Y)
            Y[-1] = lib.CROWN_Y
        return phi, Y

    def surf(self, u, v):
        P, g = super().surf(u, v), self.flesh
        x, h, z = np.abs(P[..., 0]) * 1000, (P[..., 1] - CHIN_Y) * 1000, P[..., 2]
        front = smooth(0.030, -0.030, z)
        r = normed(P * [1, 0, 1] - [0, 0, 0.012])
        out = g.full * gauss(x, 50, 22) * gauss(h, 50, 26) * smooth(0.045, -0.02, z)
        out = out + g.jowl * gauss(x, 43, 11) * gauss(h, 17, 11) * front
        out = out + g.nape * smooth(-118, -60, h) * (1 - smooth(-14, 24, h)) * (0.55 + 0.45 * smooth(0.06, -0.03, z))
        out = out + g.chin2 * np.exp(-(x / 40.0) ** 2.4) * gauss(h, -11, 9.5) * front
        out = out - 0.30 * g.chin2 * gauss(x, 0, 30) * gauss(h, 1.5, 2.8) * front              # crease between the two chins
        fold = x - (17.5 + (71 - h) * 0.56)
        along = smooth(34, 48, h) * (1 - smooth(67, 74, h)) * front
        fwd = g.apple * gauss(x, 36, 13) * gauss(h, 83, 11) * front + g.bags * gauss(x, 30, 10) * gauss(h, 98.5, 3.4) * front
        fwd = fwd + g.fold * (0.7 * gauss(fold, 5.5, 4.5) - gauss(fold, 0, 2.2)) * along
        fwd = fwd - 0.28 * g.smile * gauss(x, self.f.mouth_w + 4.0, 2.6) * gauss(h, 43.5 + g.smile, 4.5) * front      # dimple
        P = P + r * (out * 0.001)[..., None]
        P[..., 2] -= fwd * 0.001
        return P


def kid_warp(keys, wide: float, deep: float, neck: float, eyes: float, low: Optional[float] = None) -> Warp:
    """
    Turns an adult head into a child's: `keys` maps heights, width & depth grow above the neck, and the eyes get larger.
    `low` is the width factor that hanging hair keeps below the chin.
    """
    K = np.array(keys, float)
    eye = np.array([EYE_X * 0.001, EYE_Y])

    def fn(P):
        P = np.array(P, float)
        a = np.stack([np.abs(P[..., 0]), P[..., 1]], -1)
        d = a - eye
        r = np.linalg.norm(d, axis=-1)
        grow = (eyes - 1) * (1 - smooth(0.014, 0.036, r)) * smooth(-0.02, -0.05, P[..., 2])
        a = eye + d * (1 + grow)[..., None]
        x, y = np.sign(P[..., 0]) * np.where(grow > 0, a[..., 0], np.abs(P[..., 0])), np.where(grow > 0, a[..., 1], P[..., 1])
        below = neck if low is None else low
        k = smooth(1.462, 1.530, y + 0.035 * smooth(0.04, -0.04, P[..., 2]) - 0.018)
        Y = np.where(y < K[0, 0], y + K[0, 1] - K[0, 0], np.where(y > K[-1, 0], y + K[-1, 1] - K[-1, 0], curve(K[:, 0], K[:, 1], y)))
        over = y > K[-1, 0]
        Y = np.where(over, K[-1, 1] + (y - K[-1, 0]) * wide, Y)
        return np.stack([x * lerp(below, wide, k), Y, 0.006 + (P[..., 2] - 0.006) * lerp(below, deep, k)], -1)
    return fn


def head_posts(face_warp: Warp, hair_warp: Warp) -> Dict[str, Warp]:
    return {"head": face_warp, "Head": face_warp, "hair_long": hair_warp}


def rosy(strength=0.8, freckles=0.0):
    """Cold-air cheeks & a few freckles."""
    def extra(c):
        x, h = np.abs(c.P[..., 0]) * 1000, (c.P[..., 1] - CHIN_Y) * 1000
        front = smooth(0.0, -0.035, c.P[..., 2])
        lib.flush(c, gauss(x, 40, 15) * gauss(h, 78, 14) * front, strength)
        lib.flush(c, gauss(x, 0, 11) * gauss(h, 76, 8) * front, strength * 0.6)
        if freckles:
            dots = np.clip(c.noise(1.7) - 1.45, 0, 1) * np.clip(gauss(x, 22, 22) * gauss(h, 86, 13), 0, 1) * front
            c.col *= 1 - (freckles * dots)[..., None] * np.array([0.45, 0.85, 1.0], np.float32)
    return extra


def weathered(head: Head):
    """Seventy-odd years of Oregon weather: age spots, lines of laughter, crepe below the eyes, dry patches."""
    f = head.f

    def extra(c):
        rng = np.random.default_rng(c.seed + 9)
        x, h, z = c.P[..., 0] * 1000, (c.P[..., 1] - CHIN_Y) * 1000, c.P[..., 2]
        ax, front = np.abs(x), smooth(0.0, -0.035, z)
        for _ in range(34):                                                  # lentigines on temples, cheekbones & forehead
            s = rng.choice([-1, 1])
            px, ph = ((s * rng.uniform(42, 66), rng.uniform(70, 150)), (s * rng.uniform(4, 52), rng.uniform(143, 172)))[int(rng.random() < 0.4)]
            size, tone = rng.uniform(1.1, 3.6), rng.uniform(0.16, 0.42)
            d = np.hypot((x - px) / rng.uniform(0.8, 1.3), h - ph) + 0.35 * size * 0.3 * np.sin(5 * np.arctan2(h - ph, x - px) + px)
            c.blend(tone * smooth(size, size * 0.55, d) * (z < 0.045), (0.60, 0.435, 0.335), 0.55)
        web = np.abs(c.noise(3.2))                                           # broken capillaries on cheeks & nose
        lib.flush(c, np.exp(-(web / 0.10) ** 2) * (gauss(ax, 36, 15) * gauss(h, 78, 14) + gauss(ax, 11, 6) * gauss(h, 74, 8)) * front, 0.75)
        c.col *= (1 - 0.030 * np.clip(c.noise(9), -1, 2) * front)[..., None]
        brow = gauss(ax, 32, 24) * smooth(128, 131, h) * (1 - smooth(147, 151, h)) * front * smooth(0.62, 0.34, c.col.mean(-1))
        c.blend(brow * 0.85, (0.60, 0.585, 0.56))                              # eyebrows have gone grey with the hair
        cut = np.zeros_like(c.height)

        def line(d, depth, width, mask):
            nonlocal cut
            cut += depth * np.exp(-(d / width) ** 2) * mask * front
        wob = c.noise(22, 8)
        for hh in (143.5, 149.5, 156, 163):
            line(h - hh - 1.1 * wob - 1.5 * gauss(ax, 0, 22), 0.00022, 0.85, np.exp(-(ax / 42) ** 4))
        r, a = np.hypot(ax - 43, h - 111), np.degrees(np.arctan2(h - 111, ax - 43))
        for a0 in (-48, -30, -13, 4, 21, 38):                                # crow's feet
            line((a - a0 - 4 * np.sin(r / 5)) * r * 0.0175, 0.00024, 0.75, smooth(3, 7, r) * (1 - smooth(15, 24, r)) * (ax > 43))
        fold = ax - (17.5 + (71 - h) * 0.56)
        line(fold, 0.00042, 1.0, smooth(36, 46, h) * (1 - smooth(67, 73, h)))
        line(fold - 9.5 - 1.5 * wob, 0.00020, 0.9, smooth(40, 50, h) * (1 - smooth(60, 70, h)))                     # second laugh line
        line(ax - f.mouth_w - 3.5 + (h - 30) * 0.10, 0.00026, 0.95, smooth(12, 20, h) * (1 - smooth(36, 42, h)))     # marionette
        line(h - 95.5 - 0.0045 * (ax - 30) ** 2 - 0.5 * wob, 0.00020, 0.7, gauss(ax, 29, 13))
        line(h - 91.5 - 0.0060 * (ax - 31) ** 2, 0.00012, 0.7, gauss(ax, 31, 12))
        pleat = np.sin(ax * 1.9 + 0.8 * np.sin(h * 0.4))
        cut += 0.00007 * smooth(0.3, 0.95, pleat) * np.exp(-(ax / 19) ** 4) * gauss(h, 56, 5) * front                  # above the lip
        c.height -= (cut + 0.00005 * np.abs(c.noise(1.9, 1.1)) * gauss(ax, 31, 14) * gauss(h, 99, 7) * front).astype(np.float32)
        c.col *= (1 - 260 * cut)[..., None] * np.array([1.0, 1.0, 1.0], np.float32)
        neck = smooth(0.03, -0.02, z) * (1 - smooth(-16, -6, h))
        c.height += (neck * (0.00022 * c.noise(4.5, 26) - 0.00016 * np.abs(c.noise(16, 2.2)))).astype(np.float32)
        c.rough += (0.055 + 0.02 * np.clip(c.noise(7), 0, 2)).astype(np.float32)
    return extra


def old_hands(part: Part) -> None:
    def extra(c):
        back = smooth(0.0, 0.7, np.cos(TAU * c.U))
        spots = smooth(1.35, 1.75, c.noise(5.5)) * back
        c.blend(0.38 * spots, (0.60, 0.435, 0.335))
        c.height += (back * (0.00028 * np.exp(-(np.abs(c.noise(22, 20)) / 0.13) ** 2) - 0.00006 * np.abs(c.noise(1.4, 1.0)))).astype(np.float32)
    palm = next(p for p in part.patches if p.tag == "hand_r" and p.key != "finger")
    repaint(part, palm.key, extra)


# =====================================================================================================================
# 3. HAIR
# =====================================================================================================================

def pom(part: Part, centre, r, mat, tag, paint, seed=0, nu=10, nv=6) -> None:
    add_blob(part, centre, (r, r, r), nu, nv, mat, tag, (150, 90), paint, bump=lambda a, v: 0.07 * np.sin(5 * a + 9 * v + seed) * np.sin(np.pi * v))


def fuzzy(c) -> None:
    c.col[:] = 0.86
    tuft = c.noise(2.6) + 0.7 * c.noise(1.3)
    c.height += (0.0013 * tuft).astype(np.float32)
    c.col *= (1 + 0.09 * tuft)[..., None]
    c.rough[:] = 0.96


def hair_bob(head: Head) -> Part:
    """Blunt chin-length bob with a full fringe."""
    b = Part("Hair_Bob")
    hair_cap(b, head, 10.0, 0.02)
    R = np.array([  # y, half width, front, back, half angle left open for the face
        (1.706, 0.0690, 0.078, 0.0930, 50), (1.682, 0.0835, 0.089, 0.1090, 51), (1.650, 0.0910, 0.090, 0.1165, 53), (1.610, 0.0955, 0.088, 0.1180, 55),
        (1.570, 0.0985, 0.087, 0.1140, 55), (1.535, 0.1000, 0.088, 0.1080, 53), (1.508, 0.0960, 0.086, 0.1010, 52)])
    vk = (R[0, 0] - R[:, 0]) / (R[0, 0] - R[-1, 0])

    def fall(u, v):
        y, w, f, bk, g = (curve(vk, R[:, k], v)[:, None] for k in range(5))
        phi = np.radians(lerp(g, 360 - g, np.clip((u[None] - 0.05) / 0.90, 0, 1)))
        s, c = superellipse(phi, 2.15)
        tuck = np.clip(np.maximum(0.05 - u, u - 0.95) / 0.05, 0, 1)[None]
        d = 0.0020 * np.sin(phi * 11 + 2 * v[:, None]) * smooth(0.1, 0.5, v)[:, None] - 0.011 * tuck - 0.012 * smooth(0.86, 1.0, v)[:, None]
        z = np.where(c > 0, -(f + d - 0.004) * c, -(bk + d) * c)
        y = y + 0.0035 * np.sin(phi * 17) * smooth(0.85, 1, v)[:, None] + 0.022 * smooth(0.2, -1, c) * smooth(0.6, 1, v)[:, None]      # shorter at the nape
        return np.stack([(w + d) * s, y, z + 0.004], -1)
    b.add(fall, 18, [0.02, 0.16, 0.34, 0.52, 0.70, 0.86, 0.94, 1.0], "Hair", "Head", face="axis", two_sided=True, px=(760, 380), key="fall", paint=paint_strands(0, 0, 80))
    def fringe(u, v):                                                         # one sheet down to the brows, cut in points
        x = lerp(-61, 61, u)
        y = lerp(1.7070 - 0.00014 * np.abs(x), 1.6560 - 0.0000010 * x * x * 2, v[:, None])
        out = np.empty((len(v), len(u), 3))
        for j, row in enumerate(y):
            at = head.find(x, row)
            out[j] = np.stack([head.surf(np.array([p]), np.array([q]))[0, 0] for p, q in zip(*at)])
        n = normed(out - SKULL)
        h = curve([0, 0.25, 0.7, 1.0], [0.0035, 0.0120, 0.0115, 0.0075], v)[:, None] + 0.0011 * np.sin(TAU * 7 * u) * v[:, None]
        out = out + n * h[..., None]
        out[..., 1] += (0.0035 * np.abs(np.sin(np.pi * 7 * u)) * v[:, None] ** 3)
        return out
    grid_u, grid_v = np.linspace(0, 1, 29), np.linspace(0, 1, 9)
    table = fringe(grid_u, grid_v).astype(np.float32)
    sheet = lambda u, v: lib._resample(table, np.asarray(u) * 28, np.asarray(v) * 8).astype(float)
    b.add(sheet, 14, [0, 0.25, 0.5, 0.75, 1.0], "Hair", "Head", face=(0, 0, -1), two_sided=True, px=(420, 170), key="fringe", paint=paint_strands(0, 0, 60))
    return b


def sideburns(part: Part, head: Head) -> None:
    """Carries the beard back to the ear & up to the hair, thinning out into the skin."""
    us = np.linspace(0.70, 0.90, 81)
    heights = np.array([1.530, 1.548, 1.566, 1.590, 1.615, 1.640, 1.668])
    back = np.array([-0.0070, 0.0010, 0.0050, 0.0065, 0.0060, 0.0020, 0.0000])
    front = np.array([-0.0300, -0.0330, -0.0330, -0.0330, -0.0310, -0.0270, -0.0230])
    rows = []
    for y, z0, z1 in zip(heights, front, back):
        v = np.array([np.interp(y, head._rows_at(np.array([u]))[1][:, 0], HEAD_VS) for u in us])
        line = np.stack([head.surf(np.array([u]), np.array([w]))[0, 0] for u, w in zip(us, v)])
        order = np.argsort(line[:, 2])
        z = lerp(z0, z1, np.linspace(0, 1, 9))
        rows.append(np.stack([np.interp(z, line[order, 2], line[order, k]) for k in range(3)], -1))
    grid = np.array(rows)
    out = normed(grid * [1, 0, 1] - [0, 0, 0.012])
    a = np.linspace(0, 1, 9)
    thick = np.array([0.0010, 0.0046, 0.0054, 0.0052, 0.0040, 0.0016, 0.0014])[:, None] * np.interp(a, [0, 0.3, 0.75, 1], [0.75, 1.0, 0.75, -0.35])
    table = (grid + out * thick[..., None]).astype(np.float32)
    part.add(lambda u, v: lib._resample(table, np.asarray(u) * 8, np.asarray(v) * 6).astype(float), 4, 6, "Hair", "Head", face=(1, 0, 0), px=(150, 300), key="sideburn",
             paint=paint_strands(0.0, 0.006, 13, 0.76), mirror=True)


def hair_ponytail(head: Head) -> Part:
    b = Part(PONYTAIL)
    hair_cap(b, head, 6.5, 0.0)
    C = np.array([0, 1.6880, 0.1130])
    pts = [C + [0, -0.004, -0.020], C + [0, 0.006, 0.010], C + [0.002, -0.004, 0.040], C + [0.006, -0.060, 0.062], C + [0.004, -0.140, 0.058], C + [-0.004, -0.225, 0.046],
           C + [-0.002, -0.290, 0.050]]
    b.add(grid_tube(pts, [0.014, 0.015, 0.024, 0.033, 0.032, 0.022, 0.003], [0.014, 0.015, 0.022, 0.026, 0.025, 0.017, 0.003], vk=[0, 0.07, 0.17, 0.38, 0.62, 0.86, 1],
                    ref=(1, 0, 0.01), deform=lambda a, v: 0.0026 * np.sin(5 * a + 6 * v) * np.sin(np.pi * v)), 11, [0, 0.07, 0.15, 0.26, 0.40, 0.56, 0.72, 0.87, 1.0], "Hair",
          "hair_long", wrap=True, cap_hi=True, px=(420, 420), paint=paint_strands(0.0, 0.004, 90))
    ring = [C + [0.0175 * math.cos(t), 0.0175 * math.sin(t), 0.008] for t in np.linspace(0, TAU, 13)]
    b.add(grid_tube(ring, 0.0058, 0.0058, ref=(0, 0, 1)), 5, 12, "Trim", "Head", wrap=True, px=(40, 160), paint=webbing((0.55, 0.20, 0.24)))
    for s in (-1, 1):
        for phi, y0, y1, w in ((77, 1.668, 1.592, 0.0032), (82, 1.666, 1.618, 0.0026)):
            (u0, v0), (u1, v1) = (head.find(np.array([s * phi]), np.array([y])) for y in (y0, y1))
            p, q = head.surf(u0, v0)[0, 0], head.surf(u1, v1)[0, 0]
            lock(b, p + 0.001 * normed(p * [1, 0, 1]), q + 0.005 * normed(q * [1, 0, 1]), (s * 0.003, 0, -0.003), w)
    return b


# =====================================================================================================================
# 4. CONTACT WITH THE MOTION CLIPS
# =====================================================================================================================

PONYTAIL = "Hair_Ponytail"
BAR_BRIEF = np.array([1.000, -0.520])               # y & z of the handlebar in skeleton space
CANE_LENGTH = 0.800


def clip_track(clip: str, bone: str, local) -> np.ndarray:
    """Where a point fixed to a bone (given at rest) travels during a clip."""
    out = []
    for f in range(0, CLIPS[clip]["num_frames"], 2):
        R, T = pose_matrices(clip, f)
        out.append(R[BI[bone]] @ np.asarray(local, float) + T[BI[bone]])
    return np.array(out)


def stroller_bar() -> Tuple[np.ndarray, str]:
    """Height & depth of the handlebar: where both fists of walk_stroller are on average."""
    if "walk_stroller" not in CLIPS:
        return BAR_BRIEF, "briefed position, walk_stroller is not in npc_motion_clips.json yet"
    both = np.concatenate([clip_track("walk_stroller", "Hand_R", GRIP), clip_track("walk_stroller", "Hand_L", GRIP * [-1, 1, 1])])
    at = both[:, 1:].mean(axis=0)
    off = float(np.linalg.norm(at - BAR_BRIEF))
    if off > 0.12:
        return BAR_BRIEF, f"briefed position, the fists of walk_stroller are {off * 100:.0f} cm away from it"
    return at, f"fitted to walk_stroller, fists stay within {np.linalg.norm(both[:, 1:] - at, axis=1).max() * 1000:.0f} mm"


def cane_line() -> Tuple[np.ndarray, float, str]:
    """Direction of the shaft in Hand_R space & distance from the fist to the ferrule."""
    if "walk_elderly_cane" not in CLIPS:
        return np.array([0, 0, -1.0]), CANE_LENGTH, "along Hand_R -Z, walk_elderly_cane is not in npc_motion_clips.json yet"
    n = range(0, CLIPS["walk_elderly_cane"]["num_frames"], 2)
    Rs = [pose_matrices("walk_elderly_cane", f)[0][BI["Hand_R"]] for f in n]
    fist = clip_track("walk_elderly_cane", "Hand_R", GRIP)
    low = fist[:, 1] <= np.quantile(fist[:, 1], 0.6)                          # the cane bears weight while the hand is low
    d = normed(np.mean([R.T @ [0, -1.0, 0] for R, on in zip(Rs, low) if on], axis=0))
    drop = np.array([(R @ d)[1] for R in Rs])
    if (drop[low] > -0.7).any():
        return np.array([0, 0, -1.0]), CANE_LENGTH, "along Hand_R -Z, the hand of walk_elderly_cane turns too much to plant a cane"
    length = float(np.min(fist[:, 1] / -drop))
    tip = fist[:, 1] + drop * length
    return d, length, f"fitted to walk_elderly_cane: axis {np.round(d, 2).tolist()}, ferrule {tip.min() * 1000:.0f} .. {tip.max() * 1000:.0f} mm above the ground"


# =====================================================================================================================
# 5. CHILD
# =====================================================================================================================

KID_KEYS = [(1.400, 1.376), (1.442, 1.398), (1.476, 1.416), (1.502, 1.431), (1.516, 1.444), (1.5585, 1.4935), (1.5805, 1.5200), (1.6285, 1.5760), (1.680, 1.655), (1.740, 1.745)]
_KID_JACKET = [(0.800, 0.1890, 0.140, 0.152, 2.35, 0), (0.828, 0.1890, 0.141, 0.152, 2.35, 0), (0.900, 0.1840, 0.140, 0.146, 2.3, 0), (0.975, 0.1775, 0.139, 0.134, 2.25, 0),
               (1.045, 0.1700, 0.138, 0.122, 2.25, 0), (1.120, 0.1690, 0.136, 0.120, 2.25, 0), (1.200, 0.1730, 0.132, 0.123, 2.3, 0), (1.270, 0.1775, 0.127, 0.125, 2.35, 0),
               (1.318, 0.1775, 0.116, 0.123, 2.35, 0.002), (1.358, 0.1690, 0.101, 0.115, 2.3, 0.005), (1.386, 0.1430, 0.084, 0.104, 2.2, 0.011),
               (1.408, 0.1050, 0.072, 0.094, 2.1, 0.019), (1.426, 0.0800, 0.063, 0.087, 2.0, 0.026)]
_RAINBOW = ((0.86, 0.27, 0.22), (0.95, 0.60, 0.20), (0.96, 0.84, 0.42), (0.35, 0.66, 0.46), (0.27, 0.52, 0.74))


def jean_cuff(part: Part, y0: float, r: float, height=0.040) -> None:
    """Turned-up hem that shows the pale inside of the denim."""
    def surf(u, v):
        k = np.interp(v, [0, 0.12, 0.88, 1], [1.02, 1.11, 1.13, 1.01])[:, None]
        y = y0 + height * np.interp(v, [0, 0.12, 0.88, 1], [0.04, 0.0, 1.0, 0.94])[:, None] + 0.0015 * np.sin(TAU * 2 * u + 1)[None]
        a = TAU * u[None]
        return np.stack([0.095 + r * k * np.sin(a), y * np.ones_like(a), 0.003 + r * 1.13 * k * np.cos(a)], -1)

    def pale(c):
        cloth_denim(c)
        c.col[:] = np.clip(c.col * 1.10, 0, 0.98)
        seam(c, (c.V - 0.80) * c.lv, along=c.U * c.lu, offset=0.0016)
        folds(c, 40, 24, 0.0008)
    part.add(surf, 14, [0, 0.12, 0.88, 1], "Pants", "leg_r", wrap=True, px=(300, 70), key="cuffs", paint=pale, mirror=True)


def build_child(spec: CitizenSpec, head: Head) -> List[Part]:
    face = kid_warp(KID_KEYS, 1.355, 1.285, 0.92, 1.10)
    post = head_posts(face, kid_warp(KID_KEYS, 1.355, 1.285, 0.92, 1.0, low=1.22))
    b = SculptPart("CitizenBody", post)
    add_head(b, head)
    repaint(b, "head", rosy(0.85, 0.34))
    add_hands(b, 0.90)
    sh = Shell(_KID_JACKET)
    gap = lambda v: curve([0, 0.12, 0.45, 0.72, 0.90, 1.0], [25, 22, 18, 20, 31, 38], v)

    def taped(c):                                                             # storm flap & a reflective band, as on every school run
        y = c.P[..., 1]
        band = smooth(0.0155, 0.0145, np.abs(y - 1.108))
        c.height += (0.0006 * band).astype(np.float32)
        a, d = _thread(c, 3.0, 3.0)
        c.blend(band * (0.90 + 0.10 * np.sin(a + d)), (0.985, 0.985, 0.97), 0.24)
        seam(c, np.abs(y - 1.108) - 0.017, along=c.U * c.lu, offset=0.0014)
        seam(c, y - 0.842, along=c.U * c.lu)
    vs = np.array([0.0, 0.045] + [sh.v_of(y) for y in (0.900, 0.975, 1.045, 1.120, 1.200, 1.270, 1.318, 1.358, 1.386, 1.408)] + [1.0])
    us = np.concatenate([[0, 0.030], np.linspace(0.030, 0.970, 23)[1:-1], [0.970, 1.0]])
    b.add(open_front(sh, gap), us, vs, "Jacket", "torso", face="axis", px=(1060, 660), paint=paint_jacket(sh, cloth_shell, taped))
    b.add(lambda u, v: sh.at(gap(v)[:, None] + 0.5 + 26 * u[None], v[:, None], -0.0085), 2, 8, "Trim", "torso", face=(0, 0, 1), px=(90, 300), key="lining",
          paint=plain((0.90, 0.56, 0.22), 0.6, 0, 0.0001), mirror=True)

    def stripes(c):
        cloth_jersey(c, (0.90, 0.885, 0.84))
        y = c.P[..., 1] + 0.004 * np.sin(c.P[..., 0] * 20)
        k = np.floor((1.424 - y) / 0.030).astype(int)
        t = ((1.424 - y) / 0.030) % 1.0
        edge = smooth(0.0, 0.04, t) * (1 - smooth(0.52, 0.56, t))
        for i, rgb in enumerate(_RAINBOW):
            c.blend(edge * (k % 5 == i), rgb)
        folds(c, 55, 70, 0.0014)
    R = shirt_rings(_KID_JACKET)
    R[-3:, 0] -= 0.042
    under_shirt(b, R, stripes, y0=0.86)
    collar(b, sh, cloth_shell, stand=0.012, fall=0.048, phi0=37, spread=38, out=0.010)
    draped_hood(b, cloth_shell, 1.08, y=1.408, back=0.120)
    front_zip(b, sh, gap)
    pg = pad_grid()

    def pocket(c):
        cloth_shell(c)
        edge = np.minimum(np.minimum(c.U, 1 - c.U) * c.lu, np.minimum(c.V, 1 - c.V) * c.lv)
        seam(c, edge - 0.008, along=c.U * c.lu + c.V * c.lv, offset=0.0016)
        snap = np.hypot((c.U - 0.5) * c.lu, (c.V - 0.80) * c.lv)
        c.height += (0.0012 * smooth(0.0080, 0.0068, snap)).astype(np.float32)
        c.blend(smooth(0.0080, 0.0072, snap), (0.96, 0.80, 0.26), 0.30)
    b.add(on_shell(sh, 32, 70, 0.885, 1.010, 0.0080), pg, pg, "Jacket", "torso", face=(0.5, 0, -1), px=(150, 140), key="pocket", paint=pocket, mirror=True)
    for s in (-1, 1):
        b.add(strap_path(sh, [(s * 38, 1.375), (s * 33, 1.335), (s * 30, 1.295), (s * 31, 1.255)], 0.0055, 0.0055, 0.0065), 4, 4, "Trim", "torso", wrap=True, px=(20, 200),
              key="cord", paint=webbing((0.95, 0.80, 0.30)))
    soft_sleeve(b, cloth_shell, _KID_JACKET, rad=0.96, shoulder=(0.120, 1.366), inset=0.008, cuff="tab")
    trousers(b, cloth_denim, thigh=0.95, calf=0.98, hem=0.97, hip=0.98, hem_y=0.100, break_=0.5)
    jean_cuff(b, 0.094, 0.0575)
    footwear(b, "sneaker")
    repaint(b, "lace", instead=webbing((0.97, 0.52, 0.16)))

    def toy_soles(c):
        c.blend(np.exp(-((c.V - 0.66) / 0.040) ** 2), (0.15, 0.62, 0.66))
        c.blend(1 - smooth(0.24, 0.30, c.V), (0.92, 0.45, 0.20))
    repaint(b, "outsole", toy_soles)

    def sock(c):
        c.col[:] = np.where((np.sin(c.V * 30) > 0)[..., None], (0.93, 0.90, 0.84), (0.84, 0.28, 0.25))
        c.rough[:] = 0.95
    repaint(b, "sock", instead=sock)

    pack = backpack(sh, back=0.152, depth=0.112, waist=0.985)
    b_ = pack
    for s, rgb in ((-1, (0.97, 0.78, 0.24)),):                                 # a woolly charm on the zip
        b_.add(grid_tube([(s * 0.060, 1.170, 0.280), (s * 0.062, 1.145, 0.292), (s * 0.063, 1.125, 0.294)], 0.0022, 0.0022, ref=(0, 0, 1)), 4, 2, "Trim", "backpack", wrap=True,
               px=(16, 40), paint=webbing((0.2, 0.2, 0.22)))
        pom(b_, (s * 0.063, 1.105, 0.296), 0.021, "Trim", "backpack", lambda c: (fuzzy(c), c.blend(np.ones_like(c.U) * 0.85, rgb)), nu=8, nv=5)
    wool = beanie(head, 0.006)
    pom(wool, (0, 1.7860, 0.0220), 0.0265, "Beanie", "Head", fuzzy)
    out = [hair_short(head, 20.0, 9.0, 6.0, 6), hair_long(head, back=0.120, side=0.100, front=0.098, length=1.372, wave=0.8), cap(head), wool]
    return [b] + [SculptPart.of(p, post=post) for p in out] + [pack, umbrella()]


# =====================================================================================================================
# 6. PARENT & STROLLER
# =====================================================================================================================

_LONG_CARDIGAN = [(0.640, 0.1900, 0.150, 0.166, 2.3, 0), (0.668, 0.1890, 0.149, 0.165, 2.3, 0)] + [(0.760, 0.1850, 0.145, 0.160, 2.3, 0)] + \
                 [(y, w + 0.002 + 0.006 * (0.98 < y < 1.15), f + 0.003, k + 0.003, p, d) for y, w, f, k, p, d in _COAT[3:]]


def edge_band(part: Part, sh: Shell, gap, y0, y1, width, lift, paint, key, nv=10, mat="Jacket", inner=1.5, px=(70, 620)) -> None:
    """A strip of cloth along both edges of an open front."""
    at = lambda t: gap(np.interp(lerp(y0, y1, t), sh.R[:, 0], sh.vk))
    panel(part, sh, lambda t: at(t) - inner, lambda t: at(t) + width, y0, y1, lift, [0, 0.10, 0.5, 0.90, 1], nv, paint, px, key, mirror=True, mat=mat)


def diaper_tote(shell: Shell) -> Part:
    """The crossbody bag of build_v17_citizen_archetypes.py, quilted, with a bottle & a muslin in its side pocket."""
    b = messenger_bag(shell)

    def quilt(c):
        cloth_chino(c)
        a, d = TAU * c.U * c.lu / 0.052, TAU * c.V * c.lv / 0.052
        line = np.minimum(np.abs(np.sin((a + d) / 2)), np.abs(np.sin((a - d) / 2)))
        c.height += (0.0022 * smooth(0, 0.55, line)).astype(np.float32)
        c.ao *= 0.70 + 0.30 * smooth(0, 0.3, line)
        edge = np.minimum(np.minimum(c.U, 1 - c.U) * c.lu, np.minimum(c.V, 1 - c.V) * c.lv)
        seam(c, edge - 0.008, along=c.U * c.lu + c.V * c.lv)
    for p in b.patches[:2]:
        p.paint = quilt
    ax = normed(np.array([0.80, 0, -0.60]))
    c0 = np.array([0.128, 0.985, 0.168]) + ax * 0.158

    def bottle(u, v):
        r = np.interp(v, [0, 0.04, 0.60, 0.66, 0.70, 0.84, 0.88, 0.97, 1.0], [0.019, 0.022, 0.022, 0.019, 0.022, 0.022, 0.013, 0.006, 0.002])[:, None]
        y = np.interp(v, [0, 0.60, 0.70, 0.84, 0.88, 1.0], [-0.070, 0.030, 0.035, 0.056, 0.058, 0.084])[:, None]
        return c0 + np.stack([r * np.sin(TAU * u), y * np.ones_like(u), r * np.cos(TAU * u)], -1)

    def milk(c):
        c.col[:] = (0.90, 0.89, 0.85)
        c.rough[:] = 0.28
        c.blend((c.V > 0.63) & (c.V < 0.87), (0.30, 0.58, 0.60), 0.45)
        c.blend(c.V > 0.87, (0.86, 0.66, 0.42), 0.4)
        c.blend((np.abs((c.V * 22) % 1 - 0.5) < 0.09) & (c.U < 0.12) & (c.V < 0.55), (0.25, 0.40, 0.48))
    b.add(bottle, 8, [0, 0.60, 0.70, 0.84, 0.88, 0.97, 1.0], "Trim", "backpack", wrap=True, cap_lo=True, cap_hi=True, px=(120, 130), paint=milk)
    return b


# --- the stroller, in skeleton space: -Z is the way it rolls ------------------------------------------------------------

WHEELS = {  # hub & radius
    "Stroller_Wheel_FL": ((-0.194, 0.115, -1.420), 0.115), "Stroller_Wheel_FR": ((0.194, 0.115, -1.420), 0.115),
    "Stroller_Wheel_RL": ((-0.276, 0.150, -0.820), 0.150), "Stroller_Wheel_RR": ((0.276, 0.150, -0.820), 0.150)}
HOOD_PIVOT, HOOD_R, HOOD_X = np.array([0.0, 0.742, -0.840]), 0.300, 0.204
SEAT = np.array([(0, 0.868, -0.790), (0, 0.700, -0.872), (0, 0.540, -0.950), (0, 0.486, -0.995), (0, 0.470, -1.060), (0, 0.478, -1.160), (0, 0.480, -1.225), (0, 0.440, -1.285),
                 (0, 0.350, -1.335), (0, 0.262, -1.368)])
TEAL, MUSTARD, CHARCOAL = (0.085, 0.255, 0.275), (0.82, 0.55, 0.16), (0.090, 0.094, 0.105)

black_tube = plain((0.045, 0.047, 0.052), 0.48, 0.55, 0.00004)
alloy = plain((0.66, 0.67, 0.69), 0.33, 0.95)


def foam(c) -> None:
    c.col[:] = (0.050, 0.050, 0.054)
    c.height += (0.00022 * c.noise(1.6) + 0.0006 * np.sin(TAU * c.V * c.lv / 0.011) * smooth(0.10, 0.16, c.V) * (1 - smooth(0.84, 0.90, c.V))).astype(np.float32)
    c.rough[:] = 0.93


def stroller_wheel(name: str) -> SculptPart:
    hub, R = WHEELS[name]
    w = SculptPart(name, static=True, origin=hub, parent="Stroller_Root")
    hub = np.array(hub)
    # once around the section: hub cap, dished spokes, rim, tyre & back again
    prof = np.array([(-0.022, 0.0), (-0.019, 0.019), (-0.007, R * 0.64), (-0.015, R * 0.73), (-0.0170, R * 0.86), (-0.0085, R), (0.0085, R), (0.0170, R * 0.86), (0.015, R * 0.73),
                     (0.007, R * 0.64), (0.019, 0.019), (0.022, 0.0)])
    vk = np.linspace(0, 1, len(prof))

    def surf(u, v):
        x, r = np.interp(v, vk, prof[:, 0])[:, None], np.interp(v, vk, prof[:, 1])[:, None]
        a = TAU * u[None]
        return hub + np.stack([x * np.ones_like(a), -r * np.cos(a), r * np.sin(a)], -1)

    def paint(c):
        r = np.hypot(c.P[..., 1] - hub[1], c.P[..., 2] - hub[2]) / R
        a = np.arctan2(c.P[..., 2] - hub[2], c.P[..., 1] - hub[1])
        c.col[:], c.rough[:], c.metal[:] = (0.58, 0.59, 0.61), 0.34, 0.9
        gap = smooth(0.25, 0.45, np.abs(((a / TAU * 6) % 1) - 0.5) * 2 - 0.10 / np.maximum(r, 0.2)) * smooth(0.25, 0.29, r) * (1 - smooth(0.60, 0.635, r))
        c.blend(gap, (0.018, 0.019, 0.021), 0.9, 0.0)
        c.height -= (0.0022 * gap).astype(np.float32)
        tyre = smooth(0.735, 0.755, r)
        c.blend(tyre, (0.055, 0.055, 0.058), 0.86, 0.0)
        tread = smooth(0.955, 0.975, r) * smooth(-0.1, 0.35, np.sin(a * 44 + 1.6 * np.sign(c.P[..., 0] - hub[0])))
        c.height += (0.0016 * tread).astype(np.float32)
        c.col *= (1 - 0.35 * tread)[..., None]
        c.blend(np.exp(-((r - 0.80) / 0.008) ** 2) * 0.8, (0.70, 0.71, 0.72), 0.3)          # reflective ring on the side wall
        c.blend(1 - smooth(0.085, 0.10, r), MUSTARD, 0.4, 0.0)
    w.add(surf, 16, vk, "Stroller", "Pelvis", wrap=True, pole_lo=True, pole_hi=True, px=(520, 230), key="wheel" + name[-2],
          face="tube", paint=paint)
    return w


def stroller_frame(bar: np.ndarray) -> SculptPart:
    f = SculptPart("Stroller_Frame", static=True, parent="Stroller_Root")
    add = lambda surf, nu, nv, px, paint, **kw: f.add(surf, nu, nv, "Stroller", "Pelvis", px=px, paint=paint, **{"wrap": True, **kw})
    hy, hz = bar
    top = np.array([0.238, hy - 0.052, hz - 0.046])
    foot = np.array([0.166, 0.205, -1.400])
    rail = lambda t: top + (foot - top) * t                                    # the long side rail
    # handlebar: rises out of the rails, sweeps across; foam between the corners
    arc = [top + (foot - top) * 0.10, top, (0.236, hy - 0.016, hz - 0.012), (0.216, hy, hz), (0.170, hy, hz)]
    pts = np.array(arc + [np.array(p) * [-1, 1, 1] for p in arc[::-1]], float)
    add(grid_tube(pts, 0.0115, 0.0115, vk=[0, 0.09, 0.15, 0.20, 0.26, 0.74, 0.80, 0.85, 0.91, 1.0], ref=(0, 0.6, 0.8)), 7, [0, 0.09, 0.15, 0.20, 0.25, 0.75, 0.80, 0.85, 0.91, 1.0],
        (60, 700), black_tube)
    add(grid_tube([(-0.205, hy, hz), (-0.196, hy, hz), (0, hy, hz), (0.196, hy, hz), (0.205, hy, hz)], [0.0125, 0.0165, 0.0168, 0.0165, 0.0125],
                  [0.0125, 0.0165, 0.0168, 0.0165, 0.0125], vk=[0, 0.02, 0.5, 0.98, 1], ref=(0, 1, 0)), 9, [0, 0.02, 0.35, 0.65, 0.98, 1], (110, 420), foam, cap_lo=True, cap_hi=True)
    joint = rail(0.50)
    for s in (-1, 1):
        m = np.array([s, 1, 1])
        add(grid_tube([rail(0.08) * m, rail(0.5) * m, foot * m], 0.0118, 0.0118, ref=(1, 0, 0)), 7, 2, (60, 520), black_tube, key="rail")
        hub = np.array(WHEELS["Stroller_Wheel_RR"][0])
        add(grid_tube([joint * m, (joint * 0.5 + (hub - [0.026, 0, 0]) * 0.5) * m, (hub - [0.026, 0, 0]) * m], 0.0125, 0.0100, ref=(1, 0, 0)), 7, 2, (60, 300), black_tube, key="leg",
            cap_hi=True)
        fork = np.array(WHEELS["Stroller_Wheel_FR"][0]) - [0.028, 0, 0]
        add(grid_tube([(foot + [0, 0.010, 0.006]) * m, (foot * 0.5 + fork * 0.5 + [0, 0.012, -0.012]) * m, fork * m], [0.016, 0.012, 0.010], [0.014, 0.012, 0.012], ref=(1, 0, 0)), 7, 2,
            (60, 120), black_tube, key="fork", cap_lo=True, cap_hi=True)
        for c, r, h in ((joint, 0.030, 0.019), (np.array([HOOD_X, *HOOD_PIVOT[1:]]), 0.022, 0.015)):   # folding joint & hood hinge, with caps
            disc = lambda u, v, c=c * m, r=r, h=h: c + np.stack([(h * np.interp(v, [0, 0.15, 0.85, 1], [-0.9, -1, 1, 0.9]))[:, None] * np.ones_like(u),
                                                               (r * np.interp(v, [0, 0.15, 0.85, 1], [0.86, 1, 1, 0.86]))[:, None] * np.cos(TAU * u),
                                                               (r * np.interp(v, [0, 0.15, 0.85, 1], [0.86, 1, 1, 0.86]))[:, None] * np.sin(TAU * u)], -1)
            add(disc, 10, [0, 0.15, 0.85, 1], (120, 50), plain((0.13, 0.135, 0.145), 0.42), key="joint", cap_lo=True, cap_hi=True)
    y, z = WHEELS["Stroller_Wheel_RR"][0][1:]
    add(grid_tube([(-0.262, y, z), (0.262, y, z)], 0.0090, 0.0090, ref=(0, 1, 0)), 6, 1, (40, 300), alloy)
    add(grid_tube([(-0.235, y + 0.050, z + 0.016), (0, y + 0.052, z + 0.018), (0.235, y + 0.050, z + 0.016)], [0.006, 0.008, 0.006], [0.020, 0.024, 0.020], p=4, ref=(0, 1, 0)), 6, 2,
        (40, 200), plain((0.60, 0.14, 0.10), 0.45))                             # brake pedal
    add(grid_tube([(-0.168, 0.212, -1.392), (0.168, 0.212, -1.392)], [0.008] * 2, [0.040] * 2, p=5, ref=(0, 0.35, -1)), 8, 1, (60, 240), foam, cap_lo=True, cap_hi=True)

    # --- seat: one padded band from the headrest to the leg rest, and side walls
    def pad(c):
        coloured(cloth_chino, (0.30, 0.31, 0.33))(c)
        t = c.V * 11
        d = (t - np.round(t)) / 11 * c.lv
        c.height += (0.0030 * np.abs(np.sin(np.pi * t)) ** 0.6).astype(np.float32)
        seam(c, d, 0.0013, 0.0010, along=c.U * c.lu)
        piping = np.exp(-((np.abs(c.P[..., 0]) - 0.160) / 0.0035) ** 2)
        c.blend(piping, MUSTARD, 0.6)
        folds(c, 50, 40, 0.0008)
    add(grid_tube(SEAT, [0.150, 0.164, 0.168, 0.168, 0.168, 0.166, 0.162, 0.156, 0.150, 0.140], 0.0190, p=5, ref=(0, 0.6, -0.8)), 8, 11, (520, 560), pad, cap_lo=True, cap_hi=True)
    sv = np.linspace(0, 1, len(SEAT))

    def wall(u, v):
        t = lerp(0.06, 0.72, u)
        C = lib.spline(sv, SEAT, t)
        tan = normed(lib.spline(sv, SEAT, t + 0.01) - lib.spline(sv, SEAT, t - 0.01))
        up = np.stack([0 * t, -tan[:, 2], tan[:, 1]], -1)                       # out of the seat
        high = 0.112 * np.sin(np.pi * np.clip(0.18 + 0.80 * u, 0, 1)) ** 0.6
        return C[None] + up[None] * (high * v[:, None])[..., None] + np.array([1.0, 0, 0]) * (0.163 + 0.026 * np.sin(np.pi * 0.6 * v))[:, None, None]
    add(wall, 7, 2, (420, 110), lambda c: (coloured(cloth_chino, TEAL, 1.2)(c), seam(c, (1 - c.V) * c.lv - 0.008, along=c.U * c.lu), folds(c, 50, 40, 0.0014)), wrap=False,
        face=(1, 0, 0), two_sided=True, mirror=True, key="wall")

    # --- basket & what is in it
    def mesh(c):
        c.col[:] = (0.105, 0.108, 0.118)
        a, d = _thread(c, 5.0, 5.0)
        hole = smooth(-0.1, 0.5, np.sin((a + d) / 2) * np.sin((a - d) / 2))
        c.blend(hole, (0.018, 0.018, 0.020), 0.95)
        c.height -= (0.0009 * hole).astype(np.float32)
        c.rough[:] = 0.85
        rim = smooth(0.84, 0.87, c.V)
        c.blend(rim, (0.14, 0.145, 0.155), 0.8)
        seam(c, (c.V - 0.86) * c.lv, along=c.U * c.lu)

    def basket(u, v):
        s, q = superellipse(TAU * u, 5.0)
        y = np.interp(v, [0, 0.10, 1], [0.216, 0.222, 0.345])[:, None]
        k = np.interp(v, [0, 0.10, 1], [0.84, 0.92, 1.0])[:, None]
        return np.stack([0.158 * k * s, y - 0.016 * np.exp(-(s / 0.5) ** 2) * np.interp(v, [0, 1], [0.3, 1])[:, None], -1.065 + 0.185 * k * q], -1)
    add(basket, 14, [0, 0.10, 1], (640, 110), mesh, two_sided=True)
    add(lambda u, v: basket(u, np.array([0.05]))[0][None] * [1, 1, 1] * np.ones((len(v), 1, 1)) + ((np.array([0, 0.2265, -1.065]) - basket(u, np.array([0.05]))[0])[None] * v[:, None, None]),
        14, 1, (120, 60), mesh, pole_hi=True, face=(0, 1, 0), key="floor")
    add(box_surface((-0.055, 0.305, -0.985), (0.170, 0.130, 0.110), 4.5, bulge=0.06), 8, [0, 0.12, 0.88, 1], (300, 130),
        lambda c: (coloured(cloth_chino, (0.62, 0.47, 0.33))(c), folds(c, 40, 30, 0.0018), seam(c, (c.V - 0.7) * c.lv, along=c.U * c.lu)), cap_lo=True, cap_hi=True)     # diaper bag

    def carton(c):
        c.col[:] = (0.90, 0.89, 0.85)
        c.rough[:] = 0.42
        c.blend(c.V > 0.66, (0.16, 0.42, 0.36))
        c.blend(np.abs(c.V - 0.42) < 0.07, (0.84, 0.40, 0.20))
    add(box_surface((0.075, 0.318, -1.030), (0.066, 0.160, 0.066), 7), 8, 1, (120, 110), carton, cap_lo=True, cap_hi=True)
    orange = lambda c: (c.__setattr__("height", c.height + (0.0003 * c.noise(1.6)).astype(np.float32)), c.blend(np.ones_like(c.U), (0.90, 0.46, 0.10), 0.42))
    for p, r in (((0.045, 0.275, -1.140), 0.037), ((-0.030, 0.272, -1.165), 0.035), ((0.008, 0.318, -1.150), 0.034)):
        add_blob(f, p, (r, r * 0.95, r), 8, 5, "Stroller", "Pelvis", (70, 50), orange, key="orange")

    # --- cup holder on the right rail, with the parent's coffee
    c0 = rail(0.10) + [0.056, 0.012, 0.0]
    ring = lambda prof, ys: lambda u, v: c0 + np.stack([np.interp(v, np.linspace(0, 1, len(prof)), prof)[:, None] * np.sin(TAU * u),
                                                        np.interp(v, np.linspace(0, 1, len(ys)), ys)[:, None] * np.ones_like(u),
                                                        np.interp(v, np.linspace(0, 1, len(prof)), prof)[:, None] * np.cos(TAU * u)], -1)
    add(ring([0.030, 0.034, 0.039, 0.042, 0.039], [-0.045, -0.044, 0.018, 0.021, 0.022]), 10, 4, (180, 60), plain((0.06, 0.062, 0.068), 0.5), cap_lo=True)

    def cup(c):
        c.col[:], c.rough[:] = (0.93, 0.91, 0.87), 0.5
        c.blend((c.V > 0.25) & (c.V < 0.58), (0.58, 0.40, 0.25), 0.85)
        c.blend(c.V > 0.70, (0.12, 0.11, 0.105), 0.35)
    add(ring([0.027, 0.030, 0.0335, 0.0355, 0.0355, 0.032, 0.029], [-0.040, 0.010, 0.060, 0.061, 0.068, 0.078, 0.079]), 10, 6, (180, 90), cup, cap_hi=True)
    return f


def stroller_canopy() -> SculptPart:
    """Three panels of canvas between four bows that fold around the hinge on the rails."""
    k = SculptPart("Stroller_Canopy", static=True, origin=HOOD_PIVOT, parent="Stroller_Root")
    lo, hi, panels = 116.0, 36.0, 3

    def dome(u, v, lift=0.0):
        th = np.radians(lerp(lo, hi, v))[:, None]
        a = np.pi * u[None]
        q, side = superellipse(a, 2.7)
        slack = 0.018 * np.abs(np.sin(np.pi * panels * v)) ** 0.8
        r = (HOOD_R + lift - slack[:, None]) * np.maximum(q, 0.02)
        return HOOD_PIVOT + np.stack([(HOOD_X + lift) * side * np.ones_like(th), r * np.sin(th), -r * np.cos(th)], -1)

    def canvas(c):
        coloured(cloth_shell, TEAL, 1.25)(c)
        mid = (c.V > 1 / 3) & (c.V < 2 / 3)
        c.blend(mid, np.array(TEAL) * 1.75)
        for t, wide, rgb in ((0.415, 0.0065, (0.86, 0.80, 0.62)), (0.5, 0.0160, (0.86, 0.80, 0.62)), (0.5, 0.0075, MUSTARD), (0.585, 0.0065, (0.86, 0.80, 0.62))):      # woven stripes
            c.blend(smooth(wide + 0.001, wide - 0.001, np.abs((c.V - t) * c.sv)), rgb)
        for t in (1 / 3, 2 / 3):
            seam(c, (c.V - t) * c.sv, 0.0018, 0.0016, along=c.U * c.su)
        for t in (0.0, 1.0):
            c.blend(np.exp(-(((c.V - t) * c.sv) / 0.009) ** 4), MUSTARD, 0.55)
        folds(c, 60, 60, 0.0018)
        win = np.maximum(np.abs((c.U - 0.5) * c.su / 0.065), np.abs((c.V - 1 / 6) * c.sv / 0.040))        # peek-a-boo window for the parent
        pane = smooth(1.02, 0.98, win)
        c.blend(pane, (0.035, 0.040, 0.045), 0.10)
        c.height -= (0.0010 * pane).astype(np.float32)
        seam(c, (win - 1.12) * 0.05, along=c.U * c.su)
    rows = np.array([0, 1 / 6, 1 / 3, 1 / 2, 2 / 3, 5 / 6, 1.0])
    k.add(dome, 12, rows, "Stroller", "Pelvis", face=(0, 1, -0.2), two_sided=True, px=(820, 520), paint=canvas)
    for j in range(panels + 1):
        def bow(u, v, t=j / panels):
            C = dome(0.03 + 0.94 * v, np.array([t]), -0.0035)[0]
            d = normed(np.gradient(C, axis=0))
            th = math.radians(lerp(lo, hi, t))
            n = np.array([0, math.cos(th), math.sin(th)])                          # across the plane of the bow
            o = normed(np.cross(d, n))
            a = TAU * u
            return C[:, None] + 0.0045 * (np.cos(a)[None, :, None] * n + np.sin(a)[None, :, None] * o[:, None])
        k.add(bow, 4, 9, "Stroller", "Pelvis", wrap=True, px=(24, 300), key="bow", paint=alloy)
    return k


BABY_KEYS = [(1.400, 1.410), (1.442, 1.435), (1.476, 1.456), (1.502, 1.473), (1.516, 1.485), (1.5585, 1.5240), (1.5805, 1.5430), (1.6285, 1.5860), (1.680, 1.655), (1.740, 1.745)]
BABY_FACE = Face(width=1.0, jaw=0.98, chin=-3.5, chin_w=0.90, cheek=2.0, hollow=-1.5, brow=-0.5, nose=0.44, nose_w=0.76, hump=-3.0, lips=1.08, mouth_w=15.0, eye_open=1.22, eye_tilt=1.2,
                 brow_y=1.0, brow_thick=0.30, neck=0.95, adam=0.0, lashes=4.0, age=0.0, stubble=0.0, lip_color=(0.89, 0.53, 0.52))


def stroller_baby() -> SculptPart:
    """Ten months old, strapped in, in a pom-pom hat & a down suit, with a blanket over the legs."""
    b = SculptPart("Stroller_Baby", static=True, parent="Stroller_Root")
    seat, tilt = np.array([0, 0.505, -1.025]), rot_x(21)
    body = placed(tilt, seat)
    neck = body(np.array([[0, 0.236, -0.004]]))[0]
    warp = kid_warp(BABY_KEYS, 1.50, 1.34, 1.12, 1.10)
    head_at = placed(rot_x(7), neck, (0, 1.474, 0.006), 0.640)
    to_head = lambda P: head_at(warp(P))
    head = SculptHead(BABY_FACE, Flesh(smile=3.0, apple=2.6, full=7.5, chin2=3.0))

    # the shared face on fewer columns & rows; everything around the eyes is kept
    half = np.array([0, 2, 3, 5, 6, 7, 9, 11, 13, 18])
    us = HEAD_US[np.unique(np.concatenate([18 - half, 18 + half]))]
    vs = HEAD_VS[[ROW[n] for n in ("neck2", "throat", "menton", "fold", "lip_lo", "stomion", "lip_up", "subnasale", "tip", "mid_nose", "lid_crease_lo", "lid_lo", "lid_up",
                                   "lid_crease_up", "brow", "forehead")]]

    def eye_hole(u, v, P):
        x = np.abs(P[..., 0]) * 1000
        return (v > HEAD_VS[ROW["lid_lo"]]) & (v < HEAD_VS[ROW["lid_up"]]) & (x > 15.2) & (x < 47.4) & (P[..., 2] < -0.03)
    skin = paint_head(head)
    b.add(head.surf, us, vs, "Skin", "head", wrap=True, px=(820, 540), key="babyhead", paint=lambda c: (skin(c), rosy(1.0)(c)), drop=eye_hole)
    lib.add_eyes(b, head)
    b.patches[-1].us = np.linspace(0, 1, 9)
    add_lids(b, head)
    b.raw.clear()                                                              # no lashes at this size
    for p in b.patches:
        p.post = to_head
        if p.key.startswith("lid"):
            p.key, p.px = "baby" + p.key, (90, 12)

    def yarn(c):
        knit(c, 7.5, 0.0019)
        tone = c.col / 0.86
        c.col[:] = tone * np.array((0.86, 0.62, 0.24), np.float32)
        for v0, rgb in ((0.18, (0.88, 0.84, 0.74)), (0.34, (0.16, 0.38, 0.38)), (0.50, (0.88, 0.84, 0.74))):
            c.blend(smooth(0.055, 0.048, np.abs(c.V - v0)) * 0.95, rgb)
    cream = lambda c: (knit(c, 7.5, 0.0019), c.__setattr__("col", c.col / 0.86 * np.array((0.88, 0.84, 0.74), np.float32)))
    hat = beanie(head, 0.004)
    for p, rows, paint in zip(hat.patches[:2], ([0, 0.3, 0.6, 0.85, 1.0], [0, 0.12, 0.28, 0.80, 1.0]), (yarn, cream)):
        b.add(p.surf, 14, rows, "Stroller", "Head", wrap=True, pole_hi=p.pole_hi, px=(360, 150), paint=paint).post = to_head
    pom(b, (0, 1.7800, 0.018), 0.027, "Stroller", "Head", lambda c: (fuzzy(c), c.blend(np.ones_like(c.U) * 0.5, (0.88, 0.84, 0.74))), nu=8, nv=5)
    b.patches[-1].post = to_head
    add_blob(b, (0.0760, 1.6340, 0.012), (0.011, 0.056, 0.036), 6, 4, "Stroller", "Head", (90, 90), cream, mirror=True, key="earflap").post = to_head

    # --- down suit, mittens
    rings = [(0.000, 0.088, 0.075, 0.060, 2.4, 0), (0.040, 0.104, 0.090, 0.068, 2.4, 0), (0.100, 0.106, 0.092, 0.068, 2.35, 0), (0.160, 0.100, 0.080, 0.064, 2.3, 0),
             (0.205, 0.086, 0.064, 0.056, 2.2, 0), (0.232, 0.056, 0.048, 0.046, 2.1, 0), (0.246, 0.046, 0.041, 0.041, 2.0, 0)]
    sh = Shell(rings, puff=lambda phi, v: 0.0075 * (np.abs(np.sin(np.pi * 5 * v)) ** 0.6 - 0.35) * (v < 0.99))

    def down(n):
        def paint(c):
            coloured(cloth_puffer, (0.50, 0.66, 0.56))(c)
            t = c.V * n
            d = (t - np.round(t)) / n * c.lv
            near = np.exp(-(np.abs(d) / 0.012) ** 1.5)
            c.height += (0.0009 * c.noise(7, 40) * near).astype(np.float32)
            seam(c, d, 0.0012, 0.0013, along=c.U * c.lu, offset=0.0001)
        return paint
    local = lambda s: lambda u, v: body(s(u, v))
    b.add(local(lambda u, v: sh.at((180 + 360 * u)[None], v[:, None])), 12, np.linspace(0, 1, 11), "Stroller", "Pelvis", wrap=True, px=(360, 220), paint=down(5))
    arm = grid_tube([(0.070, 0.196, 0.000), (0.100, 0.176, -0.006), (0.120, 0.130, -0.028), (0.112, 0.096, -0.066), (0.086, 0.088, -0.100)], [0.030, 0.037, 0.035, 0.031, 0.027],
                    [0.030, 0.037, 0.035, 0.031, 0.027], ref=(0.3, 0.2, 1), deform=lambda a, v: 0.0050 * (np.abs(np.sin(np.pi * 4 * v)) ** 0.6 - 0.4))
    b.add(local(arm), 8, np.linspace(0, 1, 9), "Stroller", "Pelvis", wrap=True, cap_hi=True, px=(170, 170), key="babyarm", paint=down(4), mirror=True)
    add_blob(b, body(np.array([[0.074, 0.090, -0.118]]))[0], (0.025, 0.022, 0.030), 7, 5, "Stroller", "Pelvis", (70, 50), cream, mirror=True, key="mitten")

    # --- five-point harness over the suit
    strap = webbing((0.12, 0.123, 0.135))
    for s in (-1, 1):
        b.add(local(strap_path(sh, [(s * 128, 0.214), (s * 84, 0.220), (s * 42, 0.190), (s * 22, 0.140), (s * 9, 0.094)], 0.022, 0.0035, 0.0055)), 4, 7, "Stroller", "Pelvis",
              wrap=True, px=(40, 180), key="harness", paint=strap)
        b.add(local(strap_path(sh, [(s * 84, 0.060), (s * 40, 0.076), (s * 9, 0.086)], 0.022, 0.0035, 0.0055)), 4, 3, "Stroller", "Pelvis", wrap=True, px=(40, 120), key="harness2", paint=strap)
    at = sh.at(0, sh.v_of(0.088), 0.010)
    b.add(local(box_surface(at, (0.036, 0.038, 0.013), 4)), 8, [0, 0.15, 0.85, 1], "Stroller", "Pelvis", wrap=True, cap_lo=True, cap_hi=True, px=(70, 60),
          paint=lambda c: (plain((0.07, 0.072, 0.08), 0.35)(c), c.blend(np.hypot((c.P[..., 0]), (c.V - 0.5) * c.lv) < 0.009, (0.78, 0.13, 0.10), 0.4)))

    # --- blanket: over two small legs, tucked in at the sides
    K = np.array([(0.612, -1.112), (0.604, -1.150), (0.588, -1.205), (0.560, -1.262), (0.492, -1.318), (0.410, -1.352), (0.372, -1.360)])
    kv = np.linspace(0, 1, len(K))

    def blanket(u, v):
        C = lib.spline(kv, np.concatenate([np.zeros((len(K), 1)), K], 1), v)
        t = normed(lib.spline(kv, np.concatenate([np.zeros((len(K), 1)), K], 1), np.minimum(v + 0.02, 1)) - lib.spline(kv, np.concatenate([np.zeros((len(K), 1)), K], 1), np.maximum(v - 0.02, 0)))
        n = np.stack([0 * v, -t[:, 2], t[:, 1]], -1)
        s = 2 * u[None] - 1
        legs = np.exp(-((np.abs(s) - 0.42) / 0.27) ** 2)
        h = 0.014 * legs - 0.075 * smooth(0.66, 1.0, np.abs(s)) - 0.010 * np.exp(-(s / 0.16) ** 2) + 0.0035 * np.sin(9 * v[:, None] + 7 * s)
        return C[:, None] + n[:, None] * h[..., None] + np.array([1.0, 0, 0]) * (0.158 * np.sin(s * 1.45) / math.sin(1.45))[..., None]

    def woolly(c):
        knit(c, 6.5, 0.0017, cable=True)
        c.col[:] = c.col / 0.86 * np.array((0.84, 0.77, 0.66), np.float32)
        for v0 in (0.07, 0.13, 0.90):
            c.blend(smooth(0.020, 0.016, np.abs(c.V - v0)), (0.62, 0.25, 0.20))
        x, y = (c.U - 0.5) * c.lu, (c.V - 0.5) * c.lv                             # a knitted fir
        c.blend((np.abs(x) < 0.030 * (((y + 0.06) / 0.040) % 1.0) + 0.004) & (np.abs(y) < 0.060), (0.20, 0.40, 0.34))
    b.add(blanket, 10, [0, 0.06, 0.25, 0.44, 0.64, 0.84, 1.0], "Stroller", "Pelvis", face=(0, 0.8, -0.6), two_sided=True, px=(420, 380), paint=woolly)
    add_blob(b, (0.066, 0.352, -1.372), (0.030, 0.044, 0.036), 8, 5, "Stroller", "Pelvis", (80, 60), coloured(cloth_fleece, (0.62, 0.25, 0.20)), mirror=True, key="bootie",
             axes=rot_x(-25).T)
    return b


PARENT_KEYS = [(1.400, 1.400), (1.442, 1.446), (1.476, 1.485), (1.516, 1.530), (1.5585, 1.5685), (1.5805, 1.5875), (1.6285, 1.6290), (1.680, 1.680), (1.740, 1.740)]      # a shorter, softer lower face


def build_stroller(spec: CitizenSpec, head: Head) -> List[Part]:
    post = head_posts(kid_warp(PARENT_KEYS, 1.035, 1.0, 0.93, 1.10), kid_warp(PARENT_KEYS, 1.035, 1.0, 1.0, 1.0))
    b = SculptPart("CitizenBody", post)
    add_head(b, head)
    repaint(b, "head", rosy(0.45, 0.12))
    add_hands(b, 0.91, nails=(0.93, 0.74, 0.71))
    sh = Shell(_LONG_CARDIGAN)
    gap = lambda v: curve([0, 0.20, 0.50, 0.72, 0.88, 1.0], [19, 18, 21, 24, 34, 41], v)

    def chunky(c):
        knit(c, 8.5, 0.0019, cable=True)
        c.col *= (1 + 0.035 * c.noise(18) + 0.05 * np.clip(c.noise(0.8) - 1.4, 0, 1))[..., None]
        folds(c, 90, 130, 0.0026, smooth(1.10, 0.90, c.P[..., 1]))
        folds(c, 70, 50, 0.0018)
        c.ao = np.clip(c.ao * 1.12, 0, 1)

    def rib(c):
        knit(c, 5.5, 0.0017)
        c.ao = np.clip(c.ao * 1.12, 0, 1)
    vs = np.array([0.0, 0.035] + [sh.v_of(y) for y in (0.760, 0.880, 0.960, 1.045, 1.115, 1.190, 1.245, 1.330, 1.385, 1.420, 1.448)] + [1.0])
    us = np.concatenate([[0, 0.030], np.linspace(0.030, 0.970, 19)[1:-1], [0.970, 1.0]])
    b.add(open_front(sh, gap, 0.008), us, vs, "Jacket", "torso", face="axis", px=(1060, 820), paint=chunky)
    b.add(lambda u, v: sh.at(gap(v)[:, None] + 0.5 + 30 * u[None], v[:, None], -0.0095), 2, 8, "Trim", "torso", face=(0, 0, 1), px=(90, 300), key="lining",
          paint=plain((0.42, 0.37, 0.32), 0.9, 0, 0.0002), mirror=True)
    edge_band(b, sh, gap, 0.642, 1.455, 9.0, 0.0085, rib, "band")
    collar(b, sh, rib, stand=0.026, fall=0.056, phi0=40, spread=30, out=0.012, droop=0.010)

    def breton(c):
        cloth_jersey(c, (0.90, 0.885, 0.85))
        y = c.P[..., 1]
        line = smooth(0.20, 0.25, np.abs(((y - 0.8) / 0.021) % 1 - 0.5)) * (1 - smooth(1.345, 1.350, y))
        c.blend(1 - line - smooth(1.345, 1.350, y), (0.095, 0.12, 0.20))
        folds(c, 60, 80, 0.0016)
    under_shirt(b, shirt_rings(_LONG_CARDIGAN, 0.013), breton, phi=52, rows=8, y0=0.86)
    pg = [0, 0.09, 0.5, 0.91, 1.0]
    b.add(on_shell(sh, 38, 80, 0.800, 0.955, 0.0080), pg, pg, "Jacket", "torso", face=(0.6, 0, -1), px=(170, 170), key="pocket",
          paint=lambda c: (chunky(c), c.blend(c.V > 0.86, (0.80, 0.795, 0.785)), seam(c, (c.V - 0.86) * c.lv, 0.002, 0.0016, along=c.U * c.lu)), mirror=True)
    soft_sleeve(b, lambda c: (knit(c, 8.5, 0.0017), c.__setattr__("ao", np.clip(c.ao * 1.12, 0, 1))), _LONG_CARDIGAN, rad=0.90, shoulder=(0.118, 1.370), inset=0.012, cuff="knit", nu=11)
    trousers(b, cloth_denim, thigh=0.91, calf=0.87, hem=0.86, hip=0.96, hem_y=0.108, break_=0.7, top=0.90)
    footwear(b, "runner")
    bar, _ = stroller_bar()
    bag = diaper_tote(sh)
    hair = [hair_bun(head), hair_ponytail(head), hair_long(head, back=0.138, side=0.112, front=0.104, length=1.330, wave=1.25)]
    return [b, *(SculptPart.of(p, post=post) for p in hair), bag, stroller_frame(bar), stroller_canopy(), stroller_baby(),
            *(stroller_wheel(n) for n in WHEELS)]


# =====================================================================================================================
# 7. SENIOR WITH A CANE
# =====================================================================================================================

_OVERCOAT = [(0.670, 0.1880, 0.150, 0.166, 2.3, 0), (0.698, 0.1875, 0.150, 0.166, 2.3, 0), (0.800, 0.1860, 0.146, 0.161, 2.3, 0), (0.880, 0.1880, 0.142, 0.155, 2.3, 0),
             (0.960, 0.1800, 0.137, 0.142, 2.25, 0), (1.045, 0.1690, 0.131, 0.125, 2.2, 0), (1.115, 0.1680, 0.131, 0.123, 2.2, 0), (1.190, 0.1730, 0.132, 0.128, 2.25, 0),
             (1.260, 0.1780, 0.129, 0.132, 2.3, 0), (1.330, 0.1770, 0.118, 0.131, 2.3, 0.002), (1.385, 0.1690, 0.100, 0.121, 2.25, 0.005), (1.420, 0.1440, 0.083, 0.108, 2.15, 0.010),
             (1.448, 0.1030, 0.070, 0.096, 2.05, 0.017), (1.470, 0.0770, 0.060, 0.088, 2.0, 0.023)]


def wool_scarf(part: Part, shell: Shell, rgb, accent) -> None:
    def yarn(c):
        cloth_wool(c)
        a, d = _thread(c, 30, 30)
        check = 0.5 * smooth(-0.1, 0.1, np.sin(a)) + 0.5 * smooth(-0.1, 0.1, np.sin(d))
        c.col[:] = c.col / 0.845 * lerp(np.array(rgb), np.array(accent), check[..., None]).astype(np.float32)
        thin = np.maximum(smooth(0.985, 0.997, np.cos(a - 1.5)), smooth(0.985, 0.997, np.cos(d - 1.5)))
        c.blend(thin * 0.8, (0.88, 0.84, 0.74))
        folds(c, 40, 60, 0.0016)

    def loop(y0, r, thick, tilt, phase):
        t = np.linspace(np.pi, np.pi + TAU, 17)                                # joined at the nape
        pts = np.stack([(0.066 + r) * np.sin(t), y0 + tilt * np.cos(t) + 0.005 * np.sin(2 * t + phase), 0.010 - (0.060 + r) * np.cos(t) - 0.006 * (np.cos(t) < 0)], -1)
        fat = thick * (1 + 0.12 * np.sin(3 * t + phase) + 0.10 * np.cos(t))
        return grid_tube(pts, fat * 0.72, fat * 1.05, ref=(0, 1, 0), deform=lambda a, v: 0.0022 * np.sin(3 * a + 9 * v))
    part.add(loop(1.460, 0.007, 0.0265, -0.012, 0.4), 8, 16, "Trim", "scarf", wrap=True, px=(150, 620), key="scarf", paint=yarn)
    part.add(loop(1.485, -0.002, 0.0205, -0.010, 2.1), 7, 16, "Trim", "scarf", wrap=True, px=(150, 620), key="scarf", paint=yarn)
    add_blob(part, (0.002, 1.446, -0.094), (0.027, 0.033, 0.017), 9, 6, "Trim", "scarf", (150, 90), yarn, key="knot")
    for keys in ([(-9, 1.438), (-10, 1.380), (-11.5, 1.290), (-12, 1.200), (-12.5, 1.120)], [(10, 1.436), (11, 1.375), (12, 1.290), (12.5, 1.215)]):
        part.add(strap_path(shell, keys, 0.058, 0.013, 0.0110), 8, 7, "Trim", "torso", wrap=True, cap_lo=True, cap_hi=True, px=(190, 430), key="tail",
                 paint=lambda c: (yarn(c), c.__setattr__("height", c.height + (0.0012 * np.sin(c.U * TAU * 14) * smooth(0.93, 0.95, c.V)).astype(np.float32))))


def reading_glasses(head: Head) -> Part:
    """Thin gold wire with tortoiseshell tips behind the ears."""
    g = glasses(head, (0.1, 0.1, 0.1), 23.5, 17.5, 2.5)
    slim(g, 0.58)
    gold = plain((0.90, 0.70, 0.36), 0.22, 1.0)

    def temple(c):
        gold(c)
        spot = np.clip(c.noise(4.5) + 0.3, 0, 1)[..., None]
        tip = smooth(0.70, 0.73, c.V)
        c.col += (lerp(np.array((0.16, 0.075, 0.035)), np.array((0.62, 0.34, 0.12)), spot) - c.col) * tip[..., None].astype(np.float32)
        c.metal *= (1 - tip).astype(np.float32)
    for p in g.patches:
        if p.mat == "Trim":
            p.paint = temple if p.key == "temple" else gold
    return g


def cane() -> Part:
    """Crook cane. The fist closes around the handle, which runs along Hand_R Z; from its front end the shaft goes to the ferrule."""
    k = Part("Cane")
    d, length, _ = cane_line()
    z = np.array([0, 0, 1.0])
    hang = d - z * d[2]
    bent = np.linalg.norm(hang) > 0.35
    curl = normed(hang) if bent else np.array([0, 1.0, 0])                        # the hook drops towards the ferrule, or folds up behind the fist
    front = GRIP - z * 0.046
    tip = GRIP + d * length
    line = [GRIP + z * 0.088 + curl * 0.048, GRIP + z * 0.086 + curl * 0.022, GRIP + z * 0.066 + curl * 0.004, GRIP + z * 0.040, GRIP, front if not bent else GRIP - z * 0.030]
    if bent:
        elbow = front + d * 0.026 - z * 0.004
        line.append(elbow)
    start = line[-1]
    line += [start + (tip - start) * t for t in (0.06, 0.13, 0.55, 0.955)]
    line = np.array(line)
    step = np.linalg.norm(np.diff(line, axis=0), axis=1)
    vk = np.concatenate([[0], np.cumsum(step)]) / step.sum()
    n = len(line)
    r = np.concatenate([[0.0100, 0.0112, 0.0118, 0.0122, 0.0122, 0.0118], [0.0112] * (n - 10), [0.0108, 0.0098, 0.0088, 0.0076]])
    side = (1.0, 0.02, 0.03)

    def wood(c):
        grain = c.noise(2.2, 60) + 0.5 * c.noise(0.9, 30)
        c.col[:] = np.array((0.36, 0.185, 0.085)) * (1 + 0.17 * grain)[..., None]
        c.rough[:] = 0.26 + 0.03 * grain
        knot = np.clip(c.noise(7, 11) - 2.0, 0, 1)
        c.blend(knot, (0.13, 0.06, 0.03))
        c.height += (0.00010 * grain).astype(np.float32)
        brass = np.exp(-(((c.V - vk[-4] * 1.02) * c.lv) / 0.0115) ** 6)
        c.blend(brass, (0.88, 0.66, 0.30), 0.22, 1.0)
        c.height += (0.0009 * brass).astype(np.float32)
    k.add(grid_tube(line, r, r, vk=vk, ref=side), 10, np.sort(np.concatenate([vk, 0.5 * (vk[:n - 3] + vk[1:n - 2])])), "Trim", "Hand_R", wrap=True, cap_lo=True, cap_hi=True, px=(90, 900),
          paint=wood)
    foot = [tip - d * 0.046, tip - d * 0.043, tip - d * 0.012, tip - d * 0.0035, tip]

    def rubber(c):
        plain((0.075, 0.072, 0.070), 0.88)(c)
        c.height += (0.0008 * np.sin(c.V * 60) * (c.V > 0.25)).astype(np.float32)
    k.add(grid_tube(foot, [0.0095, 0.0118, 0.0135, 0.0165, 0.0160], [0.0095, 0.0118, 0.0135, 0.0165, 0.0160], vk=[0, 0.07, 0.70, 0.90, 1], ref=side), 10, [0, 0.07, 0.70, 0.90, 1], "Trim",
          "Hand_R", wrap=True, cap_lo=True, cap_hi=True, px=(110, 60), paint=rubber)
    k.tip = tip
    return k


def build_elderly(spec: CitizenSpec, head: Head) -> List[Part]:
    b = SculptPart("CitizenBody")
    add_head(b, head)
    repaint(b, "head", weathered(head))
    add_hands(b, 0.97, nails=(0.93, 0.83, 0.77))
    old_hands(b)
    sh = Shell(_OVERCOAT)
    gap = lambda v: curve([0, 0.20, 0.50, 0.70, 0.88, 1.0], [15, 14, 15, 21, 33, 40], v)

    def tweed(c):                                                              # herringbone overcoat
        cloth_wool(c)
        a, d = _thread(c, 20, 3.4)
        bone = np.sin(d + 5.5 * np.abs(((a / TAU) % 1) - 0.5) * 2)
        c.height += (0.00009 * bone).astype(np.float32)
        c.col *= (1 + 0.075 * bone)[..., None]
    vs = np.array([0.0, 0.035] + [sh.v_of(y) for y in (0.800, 0.880, 0.960, 1.045, 1.115, 1.190, 1.260, 1.330, 1.385, 1.420, 1.448)] + [1.0])
    us = np.concatenate([[0, 0.030], np.linspace(0.030, 0.970, 23)[1:-1], [0.970, 1.0]])
    b.add(open_front(sh, gap, 0.009), us, vs, "Jacket", "torso", face="axis", px=(1060, 760), paint=paint_jacket(sh, tweed))
    b.add(lambda u, v: sh.at(gap(v)[:, None] + 0.5 + 30 * u[None], v[:, None], -0.0105), 2, 8, "Trim", "torso", face=(0, 0, 1), px=(90, 300), key="lining",
          paint=plain((0.30, 0.13, 0.13), 0.42, 0, 0.0001), mirror=True)

    def edge(c):
        tweed(c)
        e = np.minimum(np.minimum(c.U, 1 - c.U) * c.lu, np.minimum(c.V, 1 - c.V) * c.lv)
        seam(c, e - 0.007, along=c.U * c.lu + c.V * c.lv, offset=0.0014)
    at = lambda y: gap(np.interp(y, sh.R[:, 0], sh.vk))
    panel(b, sh, lambda t: at(lerp(1.215, 1.418, t)) - 1, lambda t: at(lerp(1.215, 1.418, t)) + np.interp(t, [0, 0.70, 0.79, 1.0], [5, 27, 30, 10]), 1.215, 1.418, 0.0110, 4,
          [0, 0.10, 0.3, 0.5, 0.70, 0.79, 0.90, 1.0], edge, (180, 260), "lapel", mirror=True)
    collar(b, sh, tweed, stand=0.040, fall=0.072, phi0=38, spread=36, out=0.016, droop=0.020)
    pg = pad_grid()
    b.add(on_shell(sh, 40, 76, 0.925, 0.980, 0.0065, skew=-4), pg, pg, "Jacket", "torso", face=(0.5, 0, -1), px=(140, 64), key="flap", paint=edge, mirror=True)
    for y in (0.905, 1.020, 1.135):
        button(b, sh, -float(at(np.array(y))) - 5.0, y, 0.0140, rgb=(0.13, 0.085, 0.055))

    def cardigan(c):
        knit(c, 4.6, 0.0011)
        c.col[:] = c.col / 0.86 * np.array((0.47, 0.50, 0.40), np.float32)
        x, y = c.P[..., 0], c.P[..., 1]
        vee = 1.235 + np.abs(x) * 2.9                                             # V neck over a shirt
        shirt = smooth(-0.002, 0.002, y - vee)
        band = smooth(0.0145, 0.0135, np.where(y < 1.235, np.abs(x), np.abs(y - vee) * 0.33)) * (1 - shirt * 0)
        c.height += (0.0016 * band * (1 - shirt)).astype(np.float32)
        c.blend(band * (1 - shirt), (0.39, 0.415, 0.335))
        seam(c, np.where(y < 1.24, x, 1.0), 0.0014, 0.0014, stitch=False)
        check = np.maximum(smooth(0.80, 0.9, np.cos(TAU * x / 0.016)), smooth(0.80, 0.9, np.cos(TAU * y / 0.016)))[..., None]
        c.col += (lerp(np.array((0.90, 0.89, 0.86)), np.array((0.50, 0.60, 0.74)), 0.8 * check) - c.col) * shirt[..., None].astype(np.float32)
        c.height = np.where(shirt > 0.5, c.height * 0.1, c.height).astype(np.float32)
        folds(c, 60, 80, 0.0016)
    under = under_shirt(b, shirt_rings(_OVERCOAT, 0.015), cardigan, phi=52, rows=10, neck=False, y0=0.845)
    for k, y in enumerate((0.890, 0.965, 1.040, 1.115, 1.190)):
        button(b, under, 0.0, y, 0.0085, rgb=(0.36, 0.22, 0.12), lift=0.0035, key="cardibutton")
    wool_scarf(b, under, (0.50, 0.13, 0.13), (0.16, 0.19, 0.27))
    soft_sleeve(b, tweed, _OVERCOAT, rad=0.98, shoulder=(0.122, 1.368), inset=0.008)

    def slacks(c):
        cloth_chino(c)
        a, d = _thread(c, 1.9, 1.9)
        c.col *= (1 + 0.022 * np.sin(a + d))[..., None]
        c.rough[:] = 0.86
    trousers(b, slacks, thigh=0.97, calf=1.03, hem=1.05, hip=0.985, hem_y=0.060, break_=1.0, crease=True)
    footwear(b, "sneaker")
    repaint(b, "lace", instead=webbing((0.22, 0.17, 0.13)))
    repaint(b, "outsole", lambda c: (c.blend(np.ones_like(c.U), (0.44, 0.38, 0.31), 0.8), c.blend(1 - smooth(0.26, 0.34, c.V), (0.12, 0.11, 0.10))))
    return [b, hair_short(head, 11.0, 6.0, 3.0, 15), hair_bun(head), reading_glasses(head), cane(), coffee_cup(), grocery_bag()]


# =====================================================================================================================
# 8. PLUS-SIZE
# =====================================================================================================================

ARM_OUT = 0.062                         # sideways, hence along the axis of the elbow: bending the arm stays exact
_OVERSHIRT = [(0.770, 0.2400, 0.196, 0.222, 2.35, 0), (0.800, 0.2410, 0.201, 0.223, 2.35, 0), (0.860, 0.2390, 0.222, 0.216, 2.3, 0), (0.925, 0.2330, 0.246, 0.198, 2.25, 0),
              (0.990, 0.2270, 0.258, 0.180, 2.2, 0), (1.060, 0.2220, 0.252, 0.170, 2.2, 0), (1.140, 0.2170, 0.216, 0.168, 2.2, 0), (1.225, 0.2160, 0.192, 0.170, 2.25, 0),
              (1.305, 0.2170, 0.171, 0.168, 2.3, 0.002), (1.375, 0.2120, 0.144, 0.155, 2.3, 0.005), (1.422, 0.1860, 0.113, 0.136, 2.2, 0.011), (1.456, 0.1380, 0.092, 0.120, 2.1, 0.018),
              (1.480, 0.1020, 0.079, 0.108, 2.0, 0.024)]


def heavy_legs(P: np.ndarray) -> np.ndarray:
    """Fuller thighs that touch, soft knees, strong calves, wider hips & seat; the seam on the midline stays where it is."""
    x, y, z = P[..., 0], P[..., 1], P[..., 2]
    kw = curve([0.05, 0.12, 0.24, 0.34, 0.44, 0.52, 0.62, 0.74, 0.86, 1.0], [1.08, 1.15, 1.32, 1.38, 1.28, 1.34, 1.40, 1.36, 1.22, 1.14], y)
    kf = curve([0.05, 0.12, 0.24, 0.34, 0.44, 0.52, 0.62, 0.74, 0.86, 1.0], [1.06, 1.10, 1.20, 1.24, 1.24, 1.32, 1.38, 1.42, 1.48, 1.60], y)
    kb = curve([0.05, 0.12, 0.24, 0.34, 0.44, 0.52, 0.62, 0.74, 0.86, 1.0], [1.06, 1.10, 1.30, 1.36, 1.24, 1.28, 1.36, 1.42, 1.46, 1.34], y)
    out = curve([0.05, 0.24, 0.44, 0.62, 0.76, 1.0], [0.000, 0.006, 0.012, 0.018, 0.012, 0.0], y)
    leg = 0.095 + out + (x - 0.095) * kw
    leg = 0.0035 + np.where(leg - 0.0035 > 0.012, leg - 0.0035, 0.012 * np.exp(np.minimum((leg - 0.0155) / 0.012, 0)))         # thighs press together, not through
    hip = x * lerp(1.0, kw, smooth(0, 0.06, x)) + 0.3 * out * smooth(0.02, 0.10, x)
    return np.stack([lerp(leg, hip, smooth(0.735, 0.815, y)), y, np.where(z < 0, z * kf, z * kb)], -1)


def nose_piercing(head: Head) -> Part:
    """A septum ring & a stud in the left wing of the nose, set into this particular face."""
    k = Part("NosePiercing")
    steel = plain((0.93, 0.91, 0.87), 0.14, 1.0)
    face = lambda x, y: (lambda uv: head.surf(*uv)[0, 0])(head.find(np.array([x]), np.array([y])))
    base = face(0.0, CHIN_Y + 0.0660)
    lip = face(0.0, CHIN_Y + 0.0590)
    c = np.array([0, base[1] - 0.0012, min(base[2], lip[2]) - 0.0026])
    t = np.radians(np.linspace(-62, 242, 13)) + np.pi                             # open at the top, inside the nostrils
    ring = c + np.stack([0.0046 * np.cos(t), 0.0050 * np.sin(t), 0.0010 * (1 + np.sin(t))], -1)
    k.add(grid_tube(ring, 0.00085, 0.00085, ref=(0, 0, 1)), 6, 14, "PiercingMetal", "Head", wrap=True, cap_lo=True, cap_hi=True, px=(30, 120), paint=steel)
    w = 14.2 * head.f.nose_w
    p = face(-w, CHIN_Y + 0.0735)
    n = normed(np.cross(face(-w + 1.5, CHIN_Y + 0.0735) - face(-w - 1.5, CHIN_Y + 0.0735), face(-w, CHIN_Y + 0.0750) - face(-w, CHIN_Y + 0.0720)))
    n = n * np.sign(n @ np.array([-0.4, 0, -1]))
    s = normed(np.cross([0, 1.0, 0], n))
    up = np.cross(n, s)

    def stud(u, v):
        r, h = 0.0017 * np.interp(v, [0, 0.3, 0.7, 1], [1.0, 1.0, 0.72, 0.0]), np.interp(v, [0, 0.3, 0.7, 1], [-0.0006, 0.0005, 0.0012, 0.0015])
        a = TAU * u
        return p + (r[:, None] * np.cos(a))[..., None] * s + (r[:, None] * np.sin(a))[..., None] * up + h[:, None, None] * n
    k.add(stud, 8, [0, 0.3, 0.7, 1], "PiercingMetal", "Head", wrap=True, pole_hi=True, face=tuple(n), px=(60, 40), paint=steel)
    return k


def build_plus(spec: CitizenSpec, head: Head) -> List[Part]:
    b = SculptPart("CitizenBody")
    add_head(b, head)
    repaint(b, "head", rosy(0.55))
    sh = Shell(_OVERSHIRT)
    gap = lambda v: curve([0, 0.15, 0.45, 0.70, 0.88, 1.0], [30, 27, 21, 20, 29, 36], v)

    def plaid(c):
        """Flannel in tones of one colour, so that any outfit tint gives a true plaid."""
        cloth_wool(c)
        a, d = _thread(c, 58, 58)
        warp, weft = smooth(-0.08, 0.08, np.sin(a)), smooth(-0.08, 0.08, np.sin(d))
        ta, td = _thread(c, 1.7, 1.7)
        twill = smooth(-0.3, 0.3, np.sin(ta + td))
        tone = 1.0 - 0.34 * lerp(warp, weft, twill) - 0.14 * warp * weft
        thin = np.maximum(smooth(0.975, 0.992, np.cos(a - 1.5)), smooth(0.975, 0.992, np.cos(d - 1.5)))
        c.col[:] = np.clip(c.col / 0.845 * (0.93 * tone)[..., None], 0, 1)
        c.blend(thin * 0.75, (0.985, 0.975, 0.94))
        c.height += (0.00005 * np.sin(ta + td)).astype(np.float32)

    def shirt_edge(c):
        plaid(c)
        e = np.minimum(np.minimum(c.U, 1 - c.U) * c.lu, np.minimum(c.V, 1 - c.V) * c.lv)
        seam(c, e - 0.006, along=c.U * c.lu + c.V * c.lv, offset=0.0015)
    vs = np.array([0.0, 0.040] + [sh.v_of(y) for y in (0.860, 0.925, 0.990, 1.060, 1.140, 1.225, 1.305, 1.375, 1.422, 1.456)] + [1.0])
    us = np.concatenate([[0, 0.030], np.linspace(0.030, 0.970, 25)[1:-1], [0.970, 1.0]])
    b.add(open_front(sh, gap, 0.008), us, vs, "Jacket", "torso", face="axis", px=(1100, 700), paint=paint_jacket(sh, plaid))
    b.add(lambda u, v: sh.at(gap(v)[:, None] + 0.5 + 24 * u[None], v[:, None], -0.0090), 2, 8, "Trim", "torso", face=(0, 0, 1), px=(90, 300), key="lining",
          paint=plain((0.25, 0.24, 0.24), 0.9, 0, 0.0001), mirror=True)
    edge_band(b, sh, gap, 0.774, 1.445, 7.0, 0.0050, shirt_edge, "placket", nv=9)
    for y in (0.850, 0.945, 1.040, 1.135, 1.230, 1.320):
        g = float(gap(np.array(sh.v_of(y))))
        button(b, sh, -g - 3.0, y, 0.0065, rgb=(0.80, 0.77, 0.70), lift=0.0058, key="snap")

    def tee(c):
        cloth_jersey(c, (0.235, 0.245, 0.265))
        c.col *= (1 + 0.10 * c.noise(0.9, 3.5))[..., None]
        x, y = c.P[..., 0], c.P[..., 1] - 1.215                                    # Mt. Hood behind firs, in a ring
        r = np.hypot(x, y)
        disc = smooth(0.064, 0.062, r)
        c.blend(disc, (0.86, 0.55, 0.24))
        ridge = 0.030 - np.abs(x + 0.004) * 1.05 + 0.003 * np.sin(x * 400)
        c.blend(disc * (y < ridge), (0.30, 0.42, 0.52))
        c.blend(disc * (y < ridge) * (y > ridge - 0.018 + 0.006 * np.sin(x * 330)), (0.93, 0.93, 0.90))
        firs = -0.030 + 0.026 * (1 - 2 * np.abs((x / 0.017) % 1 - 0.5)) * (0.6 + 0.4 * np.sin(np.floor(x / 0.017) * 2.3))
        c.blend(disc * (y < firs), (0.10, 0.20, 0.17))
        c.blend(np.exp(-((r - 0.068) / 0.0014) ** 2), (0.90, 0.86, 0.76))
        # pulled across the belly, slack below it
        yy = c.P[..., 1]
        c.height += (0.0015 * np.sin(yy * 210 + 2.5 * np.abs(x) * 18) * gauss(yy, 0.86, 0.045)).astype(np.float32)
        folds(c, 80, 46, 0.0017)
    R = np.array(_OVERSHIRT)
    R[:, 1:4] -= 0.013
    R = np.concatenate([R[R[:, 0] < 1.39], [(1.414, 0.155, 0.096, 0.118, 2.15, 0.010), (1.446, 0.1120, 0.0770, 0.1040, 2.05, 0.016), (1.466, 0.0830, 0.0660, 0.0940, 2.0, 0.021)]])
    R[0, 2] -= 0.010                                                           # the hem falls back in below the belly
    under_shirt(b, R, tee, phi=58, rows=12, y0=0.778)
    collar(b, sh, plaid, stand=0.030, fall=0.062, phi0=34, spread=38, out=0.010)
    pg = pad_grid()
    for s in (-1, 1):
        b.add(on_shell(sh, s * 31, s * 54, 1.205, 1.305, 0.0055), pg, pg, "Jacket", "torso", face=(s * 0.4, 0, -1), px=(120, 120), key="chest", paint=shirt_edge)
        b.add(on_shell(sh, s * 30, s * 55, 1.282, 1.316, 0.0090), pg, [0, 0.2, 0.8, 1], "Jacket", "torso", face=(s * 0.4, 0, -1), px=(120, 44), key="chestflap", paint=shirt_edge)
    first = len(b.patches)
    add_hands(b, 1.10)
    reshape(b, lambda P: P + [ARM_OUT, 0, 0], first)
    soft_sleeve(b, plaid, _OVERSHIRT, ARM_OUT, rad=1.27, shoulder=(0.115, 1.372), inset=0.0)
    first = len(b.patches)
    trousers(b, cloth_denim, thigh=1.0, calf=1.0, hem=1.06, hip=1.0, hem_y=0.056, break_=1.5, top=0.97)
    reshape(b, heavy_legs, first)
    footwear(b, "sneaker")
    follow = {"Hand_R": lambda P: P + [ARM_OUT, 0, 0], "Hand_L": lambda P: P - [ARM_OUT, 0, 0]}              # after UVs, the screen of the phone is mapped by position
    held = [SculptPart.of(p, post=follow) for p in (smartphone(), coffee_cup(), grocery_bag(), umbrella())]
    whiskers = beard(head, 11.0, 6.0)
    sideburns(whiskers, head)
    return [b, hair_short(head, 20.0, 5.0, 8.0, 31), hair_bob(head), beanie(head, 0.016), whiskers, glasses(head, (0.07, 0.065, 0.07), 25.0, 19.5, 2.8), nose_piercing(head), *held]


# =====================================================================================================================
# 9. THE FOUR
# =====================================================================================================================

@dataclass
class DiverseSpec(CitizenSpec):
    floor: int = 0                              # least triangles
    flesh: Flesh = None
    rig_scale: Optional[float] = None           # of the Armature; otherwise it follows from the height
    walk: str = "walk_casual"                   # the clip this person is seen in most

    @property
    def scale(self) -> float:
        return self.rig_scale or self.height / lib.BASE_HEIGHT


_HELD = ("Smartphone", "CoffeeCup", "GroceryBag", "Umbrella")
STATIC = ("Stroller_Frame", "Stroller_Canopy", "Stroller_Baby") + tuple(WHEELS)
CONTRACT = {**lib.HAND_CONTRACT, "Cane": "Hand_R"}
SLOTS = lib.MATERIAL_SLOTS + ("Stroller", "PiercingMetal")

SPECS: Dict[str, DiverseSpec] = {
    "child": DiverseSpec(
        "child", ASSETS / "v17_citizen_child.glb", "v17_child", 0.68 * 1.745, 14_500,
        Face(width=0.97, jaw=0.90, chin=-3.0, chin_w=0.80, cheek=2.2, hollow=-1.4, brow=-0.4, nose=0.56, nose_w=0.80, hump=-2.8, lips=1.02, mouth_w=19.0, eye_open=1.12, eye_tilt=1.6,
             brow_y=1.0, brow_thick=0.60, neck=0.92, adam=0.0, lashes=5.4, age=0.0, stubble=0.0, lip_color=(0.875, 0.545, 0.530)),
        build_child, ("CitizenBody", "Hair_Short", "Hair_Long", "Cap", "Beanie", "Backpack", "Umbrella"), seed=41, floor=11_000,
        flesh=Flesh(smile=4.4, apple=2.4, full=5.0, chin2=2.0), rig_scale=0.68),
    "stroller": DiverseSpec(
        "stroller", ASSETS / "v17_citizen_parent_stroller.glb", "v17_stroller", 1.66, 17_000,
        Face(width=0.99, jaw=0.90, chin=-1.6, chin_w=0.78, cheek=3.0, hollow=-0.9, brow=0.2, nose=0.80, nose_w=0.88, hump=-0.8, lips=1.10, mouth_w=23.0, eye_open=0.98, eye_tilt=1.8,
             brow_y=1.2, brow_thick=0.90, neck=0.80, adam=0.0, lashes=5.6, age=0.16, stubble=0.0, lip_color=(0.845, 0.500, 0.490)),
        build_stroller, ("CitizenBody", "Hair_Bun", PONYTAIL, "Hair_Long", "Backpack") + STATIC, seed=42, floor=13_500, atlas={"Stroller": 2048},
        flesh=Flesh(smile=3.6, apple=2.0, full=3.0), walk="walk_stroller"),
    "elderly": DiverseSpec(
        "elderly", ASSETS / "v17_citizen_elderly.glb", "v17_elderly", 1.65, 15_500,
        Face(width=0.99, jaw=1.00, chin=0.8, chin_w=1.0, cheek=3.4, hollow=2.4, brow=2.8, nose=1.10, nose_w=1.12, hump=0.9, lips=0.66, mouth_w=23.6, eye_open=0.84, eye_tilt=-0.4,
             brow_y=-0.8, brow_thick=1.05, neck=0.95, adam=2.0, lashes=2.8, age=1.0, stubble=0.10, lip_color=(0.84, 0.620, 0.590)),
        build_elderly, ("CitizenBody", "Hair_Short", "Hair_Bun", "Glasses", "Cane", "CoffeeCup", "GroceryBag"), seed=43, floor=12_000, atlas={"Trim": 2048},
        flesh=Flesh(smile=2.2, apple=1.2, jowl=3.6, bags=1.1, fold=1.3, chin2=2.2, nape=1.0), walk="walk_elderly_cane"),
    "plus_size": DiverseSpec(
        "plus_size", ASSETS / "v17_citizen_plus_size.glb", "v17_plus", 1.74, 16_000,
        Face(width=1.06, jaw=1.17, chin=-0.6, chin_w=1.12, cheek=3.2, hollow=-2.2, brow=1.8, nose=0.95, nose_w=1.08, hump=-0.3, lips=1.10, mouth_w=23.8, eye_open=0.98, eye_tilt=1.3,
             brow_y=0.6, brow_thick=1.15, neck=1.46, adam=0.0, lashes=4.6, age=0.10, stubble=0.06, lip_color=(0.855, 0.560, 0.540)),
        build_plus, ("CitizenBody", "Hair_Short", "Hair_Bob", "Beanie", "Beard", "Glasses", "NosePiercing") + _HELD, seed=44, floor=12_500, atlas={"PiercingMetal": 128},
        flesh=Flesh(smile=2.4, apple=1.8, full=11.0, chin2=17.0, nape=9.0, jowl=4.5)),
}
ALIASES = {"parent_stroller": "stroller", "senior": "elderly", "plus": "plus_size"}


def assemble(spec: DiverseSpec, bake=True, tex_scale=1.0) -> lib.Build:
    make = spec.build
    sculpted = SculptHead(spec.face, spec.flesh)
    shared = lib.CitizenSpec(spec.key, spec.out, spec.prefix, spec.height, spec.budget, spec.face, lambda s, _: make(spec, sculpted), spec.parts, spec.seed, spec.atlas)
    b = lib.assemble(shared, bake, tex_scale)
    b.spec = spec
    used = {m for p in b.parts for m in p.mats}
    b.textures = {m: t for m, t in b.textures.items() if m in used}
    return b


# =====================================================================================================================
# 10. CHECKS
# =====================================================================================================================

def skinned(part: Part, clip: str, frame: int) -> np.ndarray:
    R, T = pose_matrices(clip, frame)
    return np.einsum("vb,bij,vj->vi", part.weights, R, part.verts) + part.weights @ T


def winding(points: np.ndarray, tri: np.ndarray) -> np.ndarray:
    """Generalised winding number: > 0.5 is inside, also for a garment that is open at the neck & hem."""
    out = np.zeros(len(points))
    for i in range(0, len(points), 200):
        a, b, c = (tri[None, :, k] - points[i:i + 200, None] for k in range(3))
        la, lb, lc = (np.linalg.norm(q, axis=-1) for q in (a, b, c))
        num = (a * np.cross(b, c)).sum(-1)
        den = la * lb * lc + (a * b).sum(-1) * lc + (b * c).sum(-1) * la + (c * a).sum(-1) * lb
        out[i:i + 200] = np.arctan2(num, den).sum(-1) / TAU
    return np.abs(out)


def _slot_tris(body: Part, slots) -> np.ndarray:
    return body.tris[np.isin(body.mat_idx, [body.mats.index(s) for s in slots if s in body.mats])]


def arm_clearance(b: lib.Build, clip: str, frames=12) -> Tuple[float, float]:
    """Deepest point of a forearm, elbow or hand inside the torso during a clip, and the share of those vertices that are inside."""
    body = next(p for p in b.parts if p.name == "CitizenBody")
    W = body.weights
    arm = W[:, [BI[f"{n}_{s}"] for n in ("Forearm", "Hand") for s in "LR"]].sum(1) > 0.5
    trunk = W[:, [BI[n] for n in ("Pelvis", "Spine", "Chest", "Thigh_L", "Thigh_R")]].sum(1) > 0.5
    tri = _slot_tris(body, ("Jacket",))
    tri = tri[trunk[tri].all(axis=1)]
    worst, share, n = 0.0, 0.0, CLIPS[clip]["num_frames"]
    for f in np.linspace(0, n - 1, frames).astype(int):
        P = skinned(body, clip, f)
        c, pts = P[tri], P[arm]
        near = pts[(pts > c.min((0, 1)) - 0.01).all(1) & (pts < c.max((0, 1)) + 0.01).all(1)]
        if not len(near):
            continue
        inside = near[winding(near, c) > 0.5]
        share = max(share, len(inside) / len(pts))
        if len(inside):
            mid = np.concatenate([c.mean(1), c.reshape(-1, 3), (c[:, 0] + c[:, 1]) / 2, (c[:, 1] + c[:, 2]) / 2])
            worst = max(worst, float(np.sqrt(((inside[:, None] - mid[None]) ** 2).sum(-1)).min(1).max()))
    return worst, share


def stretch(b: lib.Build, clip: str, frames=12) -> float:
    """Longest any edge of 12 mm or more gets, relative to its length at rest. Torn skin gives two-digit numbers."""
    body = next(p for p in b.parts if p.name == "CitizenBody")
    e = np.unique(np.sort(np.concatenate([body.tris[:, [0, 1]], body.tris[:, [1, 2]], body.tris[:, [2, 0]]]), axis=1), axis=0)
    rest = np.linalg.norm(body.verts[e[:, 0]] - body.verts[e[:, 1]], axis=1)
    e, rest = e[rest > 0.012], rest[rest > 0.012]
    return max(float((np.linalg.norm(P[e[:, 0]] - P[e[:, 1]], axis=1) / rest).max())
               for P in (skinned(body, clip, f) for f in np.linspace(0, CLIPS[clip]["num_frames"] - 1, frames).astype(int)))


def validate(b: lib.Build) -> dict:
    """Every contract of these assets on the arrays that are exported. Raises AssertionError, returns the numbers."""
    spec, names = b.spec, [p.name for p in b.parts]
    assert sorted(names) == sorted(spec.parts), f"{spec.key}: parts {names} != {spec.parts}"
    bones, slots, tris, notes = set(), set(), {}, []
    for p in b.parts:
        V, T, W, static = p.verts, p.tris, p.weights, getattr(p, "static", False)
        assert np.isfinite(V).all() and np.isfinite(p.normals).all() and np.isfinite(p.uvs).all(), f"{p.name}: not finite"
        assert T.min() >= 0 and len(np.unique(T)) == len(V), f"{p.name}: loose or missing vertices"
        area = 0.5 * np.linalg.norm(np.cross(V[T[:, 1]] - V[T[:, 0]], V[T[:, 2]] - V[T[:, 0]]), axis=1)
        assert (area >= 1e-9).all(), f"{p.name}: {(area < 1e-9).sum()} degenerate faces, smallest {area.min():.2e} m2"
        assert len(np.unique(np.sort(T, axis=1), axis=0)) == len(T), f"{p.name}: duplicate faces"
        assert p.uvs.min() > -1e-6 and p.uvs.max() < 1 + 1e-6, f"{p.name}: UVs leave the texture"
        d = p.uvs[:, 1:] - p.uvs[:, :1]
        flat = np.abs(d[:, 0, 0] * d[:, 1, 1] - d[:, 0, 1] * d[:, 1, 0]) < 1e-12
        assert flat.mean() < 0.02, f"{p.name}: {flat.sum()} faces without texture area"
        assert static == (p.name in STATIC), f"{p.name}: wrong kind of node"
        if static:
            assert not W.any(), f"{p.name} must not be skinned"
        else:
            assert np.allclose(W.sum(1), 1, atol=1e-9) and (W >= 0).all() and ((W > 0).sum(1) <= 4).all(), f"{p.name}: bad weights"
            bones |= {BONES[i] for i in np.where(W.max(0) > 0)[0]}
        if p.name in CONTRACT:
            assert (W[:, BI[CONTRACT[p.name]]] == 1).all(), f"{p.name} must be rigid on {CONTRACT[p.name]}"
        if p.name in ("NosePiercing", "Glasses"):
            assert (W[:, BI["Head"]] == 1).all(), f"{p.name} must be rigid on Head"
        slots |= set(p.mats)
        tris[p.name] = len(T)
    part = {p.name: p for p in b.parts}
    assert slots <= set(SLOTS), f"unknown material slots {slots - set(SLOTS)}"
    total = sum(tris.values())
    assert spec.floor <= total <= spec.budget, f"{spec.key}: {total} triangles, wanted {spec.floor} .. {spec.budget}: {tris}"
    assert bones == set(BONES), f"{spec.key}: bones without a vertex: {set(BONES) - bones}"
    body = part["CitizenBody"]
    low = float(body.verts[:, 1].min())
    top = float(body.verts[np.unique(_slot_tris(body, ("Skin",)))][:, 1].max()) * spec.scale
    assert abs(low) < 1e-9, f"{spec.key}: min_y {low}"
    assert abs(top - spec.height) < 0.002, f"{spec.key}: crown at {top:.4f} m, wanted {spec.height:.4f}"
    for p in b.parts:
        if p.name != "Cane":
            assert p.verts[:, 1].min() > -1e-9, f"{spec.key}: {p.name} hangs below the ground"
    # --- contact & motion
    if "Umbrella" in part:
        um = part["Umbrella"].verts - JOINTS["Hand_R"]
        mid = 0.5 * (um.min(0) + um.max(0))
        assert int(np.abs(mid).argmax()) == 2 and mid[2] < -0.3, "umbrella is not along Hand_R -Z"
    if "Cane" in part:
        d, length, how = cane_line()
        tip = part["Cane"].verts @ d - GRIP @ d
        assert abs(tip.max() - length) < 0.004, f"cane ends {tip.max():.3f} m from the fist, wanted {length:.3f}"
        notes.append(f"cane {length * spec.scale:.3f} m from fist to ferrule, {how}")
    if "Stroller_Frame" in part:
        for n, (hub, r) in WHEELS.items():
            q = part[n].verts
            assert abs(q[:, 1].min()) < 1e-9, f"{n} touches the ground at {q[:, 1].min():.4f}"
            assert np.allclose(0.5 * (q.min(0) + q.max(0)), hub, atol=1e-6), f"{n}: its hub is not its origin"
        bar, how = stroller_bar()
        notes.append(f"handlebar at y {bar[0]:.3f} z {bar[1]:.3f} in skeleton space, {how}; wheel radii " + " / ".join(f"{WHEELS[n][1] * spec.scale:.4f} m" for n in
                     ("Stroller_Wheel_FL", "Stroller_Wheel_RL")))
        feet = body.verts[:, 1] < 0.12
        clip = spec.walk if spec.walk in CLIPS else "walk_casual"
        reach = min(float(skinned(body, clip, f)[feet][:, 2].min()) for f in range(0, CLIPS[clip]["num_frames"], 6))
        notes.append(f"toes of {clip} reach z {reach:.2f}, rear axle at {WHEELS['Stroller_Wheel_RL'][0][2]:.2f}")
        assert reach > WHEELS["Stroller_Wheel_RL"][0][2] + 0.03, "the parent kicks the rear axle"
    clips = [c for c in dict.fromkeys(("walk_casual", "walk_brisk", "idle_chat_b", spec.walk)) if c in CLIPS]
    motion = {c: (*arm_clearance(b, c), stretch(b, c)) for c in clips}
    for c, (deep, share, long) in motion.items():
        assert long < 4.0, f"{spec.key}: an edge gets {long:.1f} times as long in {c}"
        assert not c.startswith("walk") or deep < ARM_LIMIT, f"{spec.key}: an arm is {deep * 1000:.0f} mm inside the torso in {c}"
    notes.append("arm inside torso / longest edge: " + ", ".join(f"{c} {d * 1000:.0f} mm ({s:.1%}) / x{x:.2f}" for c, (d, s, x) in motion.items()))
    # --- textures
    textures = {}
    for slot, maps in b.textures.items():
        for kind, img in maps.items():
            mx, mean = int(round(float(img.max()) * 255)), float(img.mean())
            floor = 200 if slot in lib.TINTED or kind != "albedo" else 24
            assert np.isfinite(img).all() and mx >= floor and mean > 0.04, f"{slot} {kind}: too dark (max {mx}, mean {mean:.3f})"
            textures[f"{slot}_{kind}"] = (img.shape[1], mx, mean)
        if slot in lib.TINTED:
            assert float(maps["albedo"].mean()) > 0.55, f"{slot}: albedo {maps['albedo'].mean():.2f} would turn muddy when tinted"
    if b.textures:
        for slot in ("Skin", "Jacket", "Pants"):
            assert textures[f"{slot}_albedo"][0] == textures[f"{slot}_normal"][0] == 2048, f"{slot} must be 2048 px"
        assert slots - {"GlassLens"} <= set(b.textures), f"no textures for {slots - set(b.textures)}"
    b.stats = dict(key=spec.key, file=spec.out.name, height=top, min_y=low, total=total, tris=tris, bones=len(bones), slots=sorted(slots), textures=textures,
                   verts=sum(len(p.verts) for p in b.parts), head=lib.head_tris(body), notes=notes)
    return b.stats


ARM_LIMIT = 0.030


# =====================================================================================================================
# 11. BLENDER: EXPORT, CHECK, RENDER
# =====================================================================================================================

def make_static(part: SculptPart, mats: dict, parent, arm):
    still = Part(part.name)
    still.verts, still.tris, still.uvs = part.verts - part.origin, part.tris, part.uvs
    still.mat_idx, still.mats, still.weights = part.mat_idx, part.mats, part.weights
    obj = lib.make_object(still, mats, arm)
    obj.modifiers.clear()
    obj.vertex_groups.clear()
    obj.parent = parent
    obj.location = lib.g2b(part.origin)                                          # Stroller_Root sits at the origin
    return obj


def export(b: lib.Build, render: Optional[str] = None) -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    tmp = Path(f"/tmp/diverse1_{b.spec.key}_tex")
    shutil.rmtree(tmp, ignore_errors=True)
    try:
        mats = lib.make_materials(b, tmp)
        arm = lib.make_armature(b.spec.scale)
        root = None
        if any(getattr(p, "static", False) for p in b.parts):
            root = bpy.data.objects.new("Stroller_Root", None)
            bpy.context.scene.collection.objects.link(root)
            root.parent = arm
        objects = {p.name: make_static(p, mats, root, arm) if getattr(p, "static", False) else lib.make_object(p, mats, arm) for p in b.parts}
        b.spec.out.parent.mkdir(parents=True, exist_ok=True)
        bpy.ops.object.select_all(action="SELECT")
        bpy.ops.export_scene.gltf(
            filepath=str(b.spec.out), export_format="GLB", use_selection=True, export_yup=True, export_apply=False, export_skins=True,
            export_all_influences=False, export_def_bones=False, export_animations=False, export_materials="EXPORT", export_texcoords=True,
            export_normals=True, export_tangents=False, export_image_format="AUTO")
        verify(b)
        if render:
            render_sheet(b, objects, mats, arm, Path(render))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def verify(b: lib.Build) -> None:
    """Reads the GLB back byte by byte: bones, weights, heights, static nodes & every texture."""
    spec = b.spec
    gltf, data, accessor, size = lib.read_glb(spec.out)
    nodes = gltf["nodes"]
    parent = {c: i for i, n in enumerate(nodes) for c in n.get("children", [])}
    joints = gltf["skins"][0]["joints"]
    assert sorted(nodes[j]["name"] for j in joints) == sorted(BONES), "wrong bones"
    for j in joints:
        n, want = nodes[j], next(q for q in lib.BONE_LIST if q["name"] == nodes[j]["name"])
        assert np.allclose(n.get("translation", [0, 0, 0]), want["rest_pos"], atol=1e-4), f"{n['name']} rests at {n.get('translation')}"
        assert abs(abs(n.get("rotation", [0, 0, 0, 1.0])[3]) - 1) < 1e-5 and np.allclose(n.get("scale", [1, 1, 1]), 1, atol=1e-5), f"{n['name']} is turned or scaled"
        assert want["parent"] is None or nodes[parent[j]]["name"] == want["parent"], f"{n['name']} has the wrong parent"

    def world(i):
        n, M = nodes[i], np.eye(4)
        M[:3, :3] = lib.quat_matrix(n.get("rotation", [0, 0, 0, 1.0])) * np.array(n.get("scale", [1, 1, 1.0]))
        M[:3, 3] = n.get("translation", [0, 0, 0])
        return (world(parent[i]) if i in parent else np.eye(4)) @ M
    meshes = {n["name"]: i for i, n in enumerate(nodes) if "mesh" in n}
    assert set(meshes) == set(spec.parts), f"mesh nodes {set(meshes) ^ set(spec.parts)}"
    total, low, high = 0, 9.0, -9.0
    for name, i in meshes.items():
        static = name in STATIC
        assert ("skin" in nodes[i]) != static, f"{name}: skin on the wrong kind of node"
        if static:
            up = parent[i]
            assert nodes[up]["name"] == "Stroller_Root" and nodes[parent[up]]["name"] == "Armature", f"{name} hangs below {nodes[up]['name']}"
        else:
            skin = gltf["skins"][nodes[i]["skin"]]
            bind = np.stack([world(j) for j in skin["joints"]]) @ accessor(skin["inverseBindMatrices"]).reshape(-1, 4, 4).transpose(0, 2, 1).astype(np.float64)
        floor = 9.0
        for prim in gltf["meshes"][nodes[i]["mesh"]]["primitives"]:
            at, idx = prim["attributes"], accessor(prim["indices"]).reshape(-1, 3)
            P = accessor(at["POSITION"]).astype(np.float64)
            if static:
                M = np.broadcast_to(world(i), (len(P), 4, 4))
            else:
                J, W = accessor(at["JOINTS_0"]), accessor(at["WEIGHTS_0"]).astype(np.float64)
                assert "JOINTS_1" not in at, f"{name}: more than 4 influences"
                M = np.einsum("ij,ijkl->ikl", W / W.sum(1, keepdims=True), bind[J])
                if name in CONTRACT:
                    assert {nodes[skin["joints"][k]]["name"] for k in np.unique(J[np.arange(len(J)), W.argmax(1)])} == {CONTRACT[name]}, f"{name} hangs on the wrong bone"
            Q = np.einsum("ikl,il->ik", M[:, :3, :3], P) + M[:, :3, 3]
            total += len(idx)
            area = np.linalg.norm(np.cross(Q[idx[:, 1]] - Q[idx[:, 0]], Q[idx[:, 2]] - Q[idx[:, 0]]), axis=1) / 2
            assert area.min() > 1e-10, f"{name}: degenerate face in the GLB"
            floor = min(floor, Q[:, 1].min())
            if name == "CitizenBody" and gltf["materials"][prim["material"]]["name"] == "Skin":
                high = max(high, Q[:, 1].max())
        low = floor if name == "CitizenBody" else low
        assert name not in WHEELS or abs(floor) < 0.001, f"{name} touches the ground at {floor:.4f}"
    assert abs(low) < 0.001 and abs(high - spec.height) < 0.003, f"{spec.key}: GLB spans {low:.4f} .. {high:.4f} m"
    assert total == b.stats["total"], f"GLB has {total} triangles, built {b.stats['total']}"
    assert {m["name"] for m in gltf["materials"]} == set(b.stats["slots"]), "material slots differ"
    painted = {f"{spec.prefix}_{k.rsplit('_', 1)[0].lower()}_{k.rsplit('_', 1)[1]}": v[1] for k, v in b.stats["textures"].items()}
    tmp, bad = Path(f"/tmp/diverse1_{spec.key}_verify"), []
    tmp.mkdir(parents=True, exist_ok=True)
    try:
        for k, im in enumerate(gltf["images"]):
            v = gltf["bufferViews"][im["bufferView"]]
            path = tmp / f"{k}.png"
            path.write_bytes(data[v.get("byteOffset", 0):v.get("byteOffset", 0) + v["byteLength"]])
            img = bpy.data.images.load(str(path), check_existing=False)
            px = np.empty(len(img.pixels), np.float32)
            img.pixels.foreach_get(px)
            mx = int(round(float(px.reshape(-1, img.channels)[:, :3].max()) * 255))
            bpy.data.images.remove(img)
            if not im.get("name", "").startswith(spec.prefix + "_") or mx < painted.get(im.get("name"), 200) - 2:
                bad.append((im.get("name"), mx))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    assert not bad, f"dark or misnamed textures in the GLB: {bad}"
    print(f"  [glb] {spec.out.name}: {size / 1e6:.1f} MB, {total} tris, 19/19 bones, {low:.4f} .. {high:.4f} m, {len(gltf['images'])} textures verified")


RENDER_TINTS = {
    "child": dict(Jacket="e0b020", Pants="41597a", Beanie="c8452b", Shoes="2f8f8a", Backpack="2a5d8f", Skin="e9bd9d", Hair="6a4226", Umbrella="c8452b"),
    "stroller": dict(Jacket="e6dcc6", Pants="2b3a55", Beanie="6b3e2e", Shoes="bfc3c9", Backpack="8a5a3c", Skin="d29d76", Hair="47291a"),
    "elderly": dict(Jacket="5a5f6b", Pants="4b4238", Beanie="6b2836", Shoes="53402f", Skin="f2cfb6", Hair="c9c7c2"),
    "plus_size": dict(Jacket="a8402c", Pants="2b3a55", Beanie="2f4a3a", Shoes="25252a", Skin="e9bd9d", Hair="1f8f92", Umbrella="233b5c"),
}
# name, camera, target, lens, clip, frame, accessories on show (static parts always are)
VIEWS = {
    "child": [("portrait", (0.26, 1.64, -1.12), (0, 1.60, 0), 80, None, 0, ["Hair_Short"]), ("walk", (-1.5, 1.25, -3.6), (0, 0.90, 0), 60, "walk_casual", 20, ["Cap", "Backpack"]),
              ("front", (-0.9, 1.15, -4.2), (0, 0.88, 0), 62, None, 0, ["Beanie"]), ("back", (1.5, 1.35, 3.9), (0, 0.88, 0), 62, None, 0, ["Hair_Long", "Backpack"])],
    "stroller": [("portrait", (0.24, 1.635, -0.98), (0, 1.605, 0), 85, None, 0, [PONYTAIL]), ("push", (-3.9, 1.45, -2.9), (0, 0.80, -0.66), 50, "walk_stroller", 30, ["Hair_Bun", "Backpack"]),
                 ("baby", (-0.55, 1.10, -2.35), (0, 0.72, -1.02), 75, "walk_stroller", 30, ["Hair_Bun"]), ("back", (2.5, 1.7, 3.1), (0, 0.85, -0.4), 50, "walk_stroller", 30, ["Hair_Long", "Backpack"])],
    "elderly": [("portrait", (0.24, 1.635, -0.98), (0, 1.60, 0), 85, None, 0, ["Hair_Short", "Glasses"]), ("cane", (2.3, 1.3, -3.7), (0, 0.87, 0), 62, "walk_elderly_cane", 30, ["Hair_Short", "Glasses", "Cane"]),
                ("front", (0.95, 1.15, -4.2), (0, 0.87, 0), 62, None, 0, ["Hair_Bun"]), ("back", (1.25, 1.25, 4.1), (0, 0.87, 0), 62, None, 0, ["Hair_Bun"])],
    "plus_size": [("portrait", (-0.24, 1.625, -1.04), (0, 1.59, 0), 82, None, 0, ["Hair_Bob", "NosePiercing"]), ("coffee", (-1.5, 1.45, -3.6), (0, 0.95, 0), 62, "walk_coffee", 0, ["Hair_Short", "Beard", "CoffeeCup"]),
                  ("side", (-4.2, 1.15, -1.1), (0, 0.87, 0), 62, "walk_casual", 40, ["Hair_Bob"]), ("back", (1.25, 1.25, 4.1), (0, 0.87, 0), 62, None, 0, ["Beanie"])],
}


def render_sheet(b: lib.Build, objects: dict, mats: dict, arm, folder: Path) -> None:
    """Four Cycles views per person, tinted like living_npcs.gd does it, then side by side on one sheet."""
    sc, spec, k = bpy.context.scene, b.spec, b.spec.scale
    for slot, tint in RENDER_TINTS[spec.key].items():
        if slot not in mats:
            continue
        nt = mats[slot].node_tree
        bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
        mul = nt.nodes.new("ShaderNodeVectorMath")
        mul.operation = "MULTIPLY"
        nt.links.new(bsdf.inputs["Base Color"].links[0].from_socket, mul.inputs[0])
        mul.inputs[1].default_value = lib._linear(tint)
        nt.links.new(mul.outputs["Vector"], bsdf.inputs["Base Color"])
        if slot == "Skin":
            bsdf.inputs["Subsurface Weight"].default_value, bsdf.inputs["Subsurface Scale"].default_value = 0.18, 0.006
            bsdf.inputs["Subsurface Radius"].default_value = (1.0, 0.35, 0.20)

    def look(obj, pos, at):
        obj.location = lib.g2b(pos)
        obj.rotation_euler = (lib.g2b(at) - lib.g2b(pos)).to_track_quat("-Z", "Y").to_euler()
    for name, pos, at, wide, power, rgb in (("Key", (-1.9, 2.7, -2.9), (0, 1.25, -0.2), 1.3, 150, (1.0, 0.95, 0.88)), ("Fill", (2.6, 1.7, -2.4), (0, 1.1, -0.2), 2.4, 45, (0.78, 0.87, 1.0)),
                                            ("Rim", (1.5, 2.5, 2.6), (0, 1.3, 0), 1.0, 120, (0.88, 0.94, 1.0)), ("Back", (-1.8, 1.9, 2.8), (0, 1.1, 0), 1.8, 75, (1.0, 0.96, 0.90))):
        light = bpy.data.lights.new(name, "AREA")
        light.size, light.energy, light.color = wide, power, rgb
        obj = bpy.data.objects.new(name, light)
        sc.collection.objects.link(obj)
        look(obj, pos, at)
    sky = bpy.data.worlds.new("Overcast")
    sky.use_nodes = True
    bg = next(n for n in sky.node_tree.nodes if n.type == "BACKGROUND")
    bg.inputs["Color"].default_value, bg.inputs["Strength"].default_value = (0.42, 0.48, 0.56, 1.0), 0.42
    sc.world = sky
    ground = bpy.data.meshes.new("Floor")
    ground.from_pydata([(-6, -6, 0), (6, -6, 0), (6, 6, 0), (-6, 6, 0)], [], [(0, 1, 2, 3)])
    slab = bpy.data.materials.new("Slab")
    slab.use_nodes = True
    pb = next(n for n in slab.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    pb.inputs["Base Color"].default_value, pb.inputs["Roughness"].default_value = (0.16, 0.165, 0.175, 1.0), 0.55
    ground.materials.append(slab)
    sc.collection.objects.link(bpy.data.objects.new("Floor", ground))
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
    sc.cycles.samples, sc.cycles.use_denoising = 32, True
    W, H = 540, 720
    sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = W, H, 100
    sc.render.image_settings.file_format = "PNG"
    folder.mkdir(parents=True, exist_ok=True)
    sheet = np.ones((H, W * 4, 4), np.float32)
    for i, (name, pos, at, lens, clip, frame, shown) in enumerate(VIEWS[spec.key]):
        for n, obj in objects.items():
            obj.hide_render = not (n == "CitizenBody" or n in STATIC or n in shown) or (name == "portrait" and n in STATIC)
        clip = clip if clip in CLIPS else "walk_casual" if clip else None
        for bone in arm.pose.bones:
            bone.rotation_mode = "QUATERNION"
            x, y, z, w = CLIPS[clip]["bones"][bone.name][frame] if clip and bone.name in CLIPS[clip]["bones"] else (0.0, 0.0, 0.0, 1.0)
            bone.rotation_quaternion = lib.Quaternion((w, x, y, z))                  # bone axes are Godot's axes
            bone.location = CLIPS[clip]["root_pos"][frame] if clip and bone.name == "Pelvis" else (0.0, 0.0, 0.0)
        look(cam, [v * k for v in pos], [v * k for v in at])
        cam.data.lens, cam.data.clip_start = lens, 0.02
        path = str(folder / f"{spec.key}_{name}.png")
        sc.render.filepath = path
        bpy.context.view_layer.update()
        bpy.ops.render.render(write_still=True)
        img = bpy.data.images.load(path, check_existing=False)
        px = np.empty(len(img.pixels), np.float32)
        img.pixels.foreach_get(px)
        sheet[:, i * W:(i + 1) * W, :3] = px.reshape(H, W, img.channels)[..., :3]
        bpy.data.images.remove(img)
    img = bpy.data.images.new("sheet", W * 4, H, alpha=False)
    img.pixels.foreach_set(sheet.ravel())
    img.update()
    img.filepath_raw, img.file_format = str(folder / f"{spec.key}_sheet.png"), "PNG"
    img.save()
    print(f"  [render] {folder / (spec.key + '_sheet.png')}")


# =====================================================================================================================
# 12. COMMAND LINE
# =====================================================================================================================

def main() -> int:
    argv = sys.argv[1:]
    if "--" in argv:
        argv = argv[argv.index("--") + 1:]
    elif bpy is not None and not (sys.argv and sys.argv[0].endswith(".py")):
        argv = [a for a in argv if a == "--dry-run"]                               # Blender's own arguments
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--only", choices=sorted([*SPECS, *ALIASES]), help="build a single citizen")
    ap.add_argument("--dry-run", action="store_true", help="build & check everything in NumPy, write nothing")
    ap.add_argument("--render", metavar="DIR", help="also render a sheet of four Cycles views per citizen into DIR")
    args = ap.parse_args(argv)
    if bpy is None and not args.dry_run:
        print("Run this inside Blender, or pass --dry-run.", file=sys.stderr)
        return 2
    rows = []
    for spec in ([SPECS[ALIASES.get(args.only, args.only)]] if args.only else SPECS.values()):
        b = assemble(spec)
        s = validate(b)
        rows.append(s)
        print(f"[{spec.key}] {s['height']:.3f} m, Armature scale {spec.scale:.4f}, built & baked in {b.seconds:.0f} s: " + ", ".join(f"{n} {t}" for n, t in s["tris"].items()))
        print("  " + "  ".join(f"{k} {v[0]}px max {v[1]}" for k, v in s["textures"].items() if k.endswith("albedo")))
        for line in s["notes"]:
            print("  " + line)
        if not args.dry_run:
            export(b, args.render)
        del b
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
