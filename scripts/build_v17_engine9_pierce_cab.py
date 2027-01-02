#!/usr/bin/env python3
"""
V17 E9-REAL-COCKPIT  ENGINE 9 PIERCE ENFORCER CAB + DRIVER-SIDE A171 PUMP PANEL
--------------------------------------------------------------------------------
Built from first-hand photos of Portland Fire & Rescue Engine 9 (IMG_3115, 3117, 3118, 3119, 3122, 3123).

  python3 scripts/build_v17_engine9_pierce_cab.py --dry-run           build and audit everything, write nothing
  python3 scripts/build_v17_engine9_pierce_cab.py                     write godot_sim/assets_v4/v17_engine9_pierce_cab.glb
  python3 scripts/build_v17_engine9_pierce_cab.py --render DIR        audit, then write preview PNGs to DIR (no GLB)
  ... --out FILE.glb                                                  write the GLB somewhere else
  ... --render DIR --only dash,wye                                    just the previews whose names contain these

numpy only: meshes, lettering, textures, GLB and previews. Blender is not needed, but its --python runs this file as well (put the
options after a bare --). The GLB is re-read and audited from its own bytes, so the dry run checks exactly what gets exported.

Everything stands in Engine 9's `visual_pivot` space (metres, +X right, +Y up, -Z forward):
  Pierce_DashCluster           arched binnacle at GAUGE_ORIGIN, nine dials, odometer, start switches, grab handles
    Needle_RPM / _MPH / _Water / _Air / _RearAir      point at 12 o'clock with zero rotation, +Z turns them to the left
    Dash_GlassLens, LED_TT_* (6)
  SteeringWheel_Pivot          the column's rake
    Pierce_SteeringWheel       turns about its own Z
  Pierce_CommandZone_Console   Command Zone LCD, LiftMaster remote, rocker bank, Allison keypad
    Anchor_GroundSpeed         where the live speed goes on the LCD
  Overhead_SwitchBank_Left / _Right, LED_* (6 each)
  Mirrors_WestCoast, Mirror_Convex_L / _R
  PumpPanel_A171_Real          origin = PUMP_PANEL_ORIGIN. Local x = 0 is the steel face, -X is toward the operator
    Needle_PumpIntake / Needle_PumpDischarge          true against the printed 0-600 scale, see MASTER_SWEEP
    Waterous_Gated_Wye         comes off when a supply line takes the steamer port
    Steamer_Barrel             shows then, in its place
    PumpPanel_TaskLight

The panel is laid out around hardware that lives elsewhere: PumpPanelController's T-handles, knobs, governor, OLED and line needles,
and the two driver-side PORTS of ModularHoseSystem. LIVE_* and PORT_* below mirror them. The WATER gauge is coolant temperature, as on
the real dash; tank level is the blue bar on the pump panel.
"""
import json
import math
import struct
import sys
import zlib
from contextlib import contextmanager
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
OUT_GLB = ROOT / "godot_sim" / "assets_v4" / "v17_engine9_pierce_cab.glb"
FONTS = Path("/System/Library/Fonts/Supplemental")
S = 2048
TRIS = (10000, 16000)
TAU = 2 * math.pi

# --- shared with engine9_cab_upgrade.gd ---------------------------------------------------------------------------------------------
GAUGE_ORIGIN, GAUGE_PITCH = (-0.620, 1.642, -3.922), -16.0
WHEEL_ORIGIN, WHEEL_PITCH = (-0.620, 1.651, -3.628), -38.0
CZ_ORIGIN, CZ_YAW = (-0.165, 0.0, -3.758), -18.0
BANK_Y, BANK_Z, BANK_PITCH = 2.535, -3.900, 32.0
BANK_X = {"Left": -0.830, "Right": 0.470}
PUMP_ORIGIN = (-1.10, 1.35, -1.15)
DIAL_SWEEP = {"rpm": (130.0, 25.0), "mph": (130.0, 85.0), "air": (125.0, 150.0)}      # half sweep in degrees, full scale
WATER_SWEEP = (115.0, 140.0, 260.0)
MASTER_SWEEP = (130.0, 600.0)
# --- shared with pump_panel_controller.gd and modular_hose_system.gd: (z, y) on the panel --------------------------------------------
Z0, Z1, ZC = -0.19, 0.47, 0.14
LIVE_GAUGE_Z, LIVE_GAUGE_Y, LIVE_HANDLE_Y = (-0.08, 0.065, 0.215, 0.36), 0.125, -0.068
LIVE_KNOB_Z, LIVE_KNOB_Y = (0.25, 0.33, 0.41), -0.215
PORT_STEAMER, PORT_DISCHARGE, PORT_X = (0.14, -0.352), (0.355, -0.352), (-0.105, -0.080)


# =====================================================================================================================================
# 1. LETTERING
# =====================================================================================================================================

class TTF:
    """Just enough TrueType for placards: cmap 4, simple and compound glyf outlines."""

    def __init__(s, name):
        s.d = d = (FONTS / f"{name}.ttf").read_bytes()
        s.U = U = lambda f, o: struct.unpack_from(">" + f, d, o)
        t = {d[12 + 16 * i:16 + 16 * i].decode("latin1"): U("I", 12 + 16 * i + 8)[0] for i in range(U("H", 4)[0])}
        s.glyf, s.hmtx, s.em = t["glyf"], t["hmtx"], U("H", t["head"] + 18)[0]
        n, s.nh = U("H", t["maxp"] + 4)[0], U("H", t["hhea"] + 34)[0]
        s.loca = U(f"{n + 1}I", t["loca"]) if U("h", t["head"] + 50)[0] else [2 * v for v in U(f"{n + 1}H", t["loca"])]
        s.map, c = {}, t["cmap"]
        for i in range(U("H", c + 2)[0]):
            pid, eid, off = U("HHI", c + 4 + 8 * i)
            o = c + off
            if (pid, eid) != (3, 1) or U("H", o)[0] != 4:
                continue
            k = U("H", o + 6)[0] // 2
            end, st, de = U(f"{k}H", o + 14), U(f"{k}H", o + 16 + 2 * k), U(f"{k}h", o + 16 + 4 * k)
            ro = o + 16 + 6 * k
            ra = U(f"{k}H", ro)
            for j in range(k):
                for ch in range(st[j], min(end[j], 0x2122) + 1):
                    g = ch + de[j] if ra[j] == 0 else U("H", ro + 2 * j + ra[j] + 2 * (ch - st[j]))[0]
                    s.map[ch] = (g if ra[j] == 0 or g == 0 else g + de[j]) & 0xFFFF
        s.cache = {}
        s.cap = max(p[:, 1].max() for p in s.glyph("H")[0])

    def glyph(s, ch):
        if ch not in s.cache:
            g = s.map.get(ord(ch), 0)
            s.cache[ch] = (s._outline(g), s.U("H", s.hmtx + 4 * min(g, s.nh - 1))[0])
        return s.cache[ch]

    def _outline(s, g):
        o, e = s.glyf + s.loca[g], s.glyf + s.loca[g + 1]
        U, d = s.U, s.d
        if o == e:
            return []
        nc = U("h", o)[0]
        o += 10
        if nc < 0:
            out = []
            while True:
                fl, gi = U("HH", o)
                o += 4
                x, y = U("hh", o) if fl & 1 else U("bb", o)
                o += 4 if fl & 1 else 2
                o += 2 if fl & 8 else 4 if fl & 64 else 8 if fl & 128 else 0
                out += [c + (np.array((x, y), float) if fl & 2 else 0) for c in s._outline(gi)]
                if not fl & 32:
                    return out
        ends = U(f"{nc}H", o)
        o += 2 * nc
        o += 2 + U("H", o)[0]
        n, fl = ends[-1] + 1, []
        while len(fl) < n:
            f = d[o]
            o += 1
            fl.append(f)
            if f & 8:
                fl += [f] * d[o]
                o += 1
        xy = []
        for short, same in ((2, 16), (4, 32)):
            v, a = 0, []
            for f in fl:
                if f & short:
                    v += d[o] if f & same else -d[o]
                    o += 1
                elif not f & same:
                    v += U("h", o)[0]
                    o += 2
                a.append(v)
            xy.append(a)
        P, out, b = np.array(xy, float).T, [], 0
        for e in ends:
            pts, full = [(P[i], fl[i] & 1) for i in range(b, e + 1)], []
            b = e + 1
            for i, (p, on) in enumerate(pts):
                q, qn = pts[(i + 1) % len(pts)]
                full.append((p, on))
                if not on and not qn:
                    full.append(((p + q) / 2, 1))
            k = next((i for i, p in enumerate(full) if p[1]), 0)
            full, poly, i = full[k:] + full[:k], [], 0
            while i < len(full):
                p = full[i][0]
                poly.append(p)
                if i + 1 < len(full) and not full[i + 1][1]:
                    c, q = full[i + 1][0], full[(i + 2) % len(full)][0]
                    poly += [(1 - t) ** 2 * p + 2 * t * (1 - t) * c + t * t * q for t in (.25, .5, .75)]
                    i += 2
                else:
                    i += 1
            out.append(np.array(poly))
        return out


_FONT = {}


def font(name):
    if name not in _FONT:
        _FONT[name] = TTF(name)
    return _FONT[name]


def raster(glyphs, ss=3):
    """Anti-aliased even-odd fill of pixel-space outlines, one glyph at a time. Returns (x0, y0, mask)."""
    P = np.concatenate([c for g in glyphs for c in g])
    x0, y0 = int(math.floor(P[:, 0].min())) - 1, int(math.floor(P[:, 1].min())) - 1
    W, H = int(math.ceil(P[:, 0].max())) + 2 - x0, int(math.ceil(P[:, 1].max())) + 2 - y0
    acc = np.zeros((H * ss, W * ss), np.uint8)
    for g in glyphs:
        q = np.concatenate(g)
        a0, a1 = int((q[:, 0].min() - x0) * ss), min(W * ss, int((q[:, 0].max() - x0) * ss) + 2)
        t = np.zeros((H * ss, a1 - a0 + 1), np.uint8)
        for c in g:
            p = (c - (x0, y0)) * ss
            for a, b in zip(p, np.roll(p, -1, 0)):
                if a[1] == b[1]:
                    continue
                lo, hi = sorted((a[1], b[1]))
                r = np.arange(max(0, math.ceil(lo - .5)), min(len(t), math.ceil(hi - .5)))
                if len(r):
                    xs = np.ceil(a[0] + (r + .5 - a[1]) * (b[0] - a[0]) / (b[1] - a[1]) - .5) - a0
                    np.bitwise_xor.at(t, (r, np.clip(xs, 0, a1 - a0).astype(int)), 1)
        acc[:, a0:a1] |= np.bitwise_xor.accumulate(t, 1)[:, :-1]
    return x0, y0, acc.reshape(H, ss, W, ss).mean((1, 3))


# =====================================================================================================================================
# 2. TEXTURE ATLASES
# =====================================================================================================================================

def rgb(*c):
    return np.array(c, float) / 255.0


WHITE, BLACK, INK = rgb(238, 240, 240), rgb(14, 15, 17), rgb(24, 26, 30)
PIERCE_RED, STEEL, CHROME = rgb(176, 22, 26), rgb(188, 187, 182), rgb(222, 224, 226)
CHARCOAL, ORANGE = rgb(62, 68, 73), rgb(255, 104, 14)
RED, GREEN, BLUE, YELLOW = rgb(158, 20, 26), rgb(22, 108, 62), rgb(28, 40, 142), rgb(226, 200, 34)
BRASS, PEWTER, FIRE = rgb(188, 150, 74), rgb(146, 138, 112), rgb(190, 18, 20)


def blur(a, n, axis):
    """Periodic box blur, so every tile wraps."""
    k = np.zeros(a.shape[axis])
    k[:n] = 1.0 / n
    sh = [1] * a.ndim
    sh[axis] = -1
    return np.fft.irfft(np.fft.rfft(a, axis=axis) * np.fft.rfft(k).reshape(sh), a.shape[axis], axis=axis)


class Atlas:
    """One material: albedo, height, roughness, metallic and glow, painted together."""

    def __init__(s, name, base=(0.5, 0.5, 0.5), rough=0.5, metal=0.0, glow=False, seed=1, bump=1.0):
        s.name, s.bump, s.glow, s.rng = name, bump, glow, np.random.default_rng(seed)
        s.alb = np.ones((S, S, 3)) * np.asarray(base)
        s.hgt, s.rgh, s.met = np.zeros((S, S)), np.full((S, S), rough), np.full((S, S), metal)
        s.emi = np.zeros((S, S, 3)) if glow else None
        s.used = []

    def region(s, x, y, w, h, wm=None, hm=None):
        """A rectangle of pixels standing for wm x hm metres."""
        assert 0 <= x and 0 <= y and x + w <= S and y + h <= S, (s.name, x, y, w, h)
        for a, b, c, d in s.used:
            assert x >= a + c or a >= x + w or y >= b + d or b >= y + h, f"{s.name}: regions overlap at {(x, y, w, h)} and {(a, b, c, d)}"
        s.used.append((x, y, w, h))
        return Region(s, x, y, w, h, wm or w / 1000.0, hm or (wm or w / 1000.0) * h / w)

    def maps(s):
        gy, gx = np.gradient(s.hgt * s.bump)
        n = np.stack([-gx, gy, np.ones_like(gx)], -1)
        n /= np.linalg.norm(n, axis=-1, keepdims=True)
        orm = np.stack([np.ones((S, S)), np.clip(s.rgh, 0.04, 1), np.clip(s.met, 0, 1)], -1)
        out = {"albedo": np.clip(s.alb, 0, 1), "normal": n * 0.5 + 0.5, "orm": orm}
        if s.glow:
            out["emission"] = np.clip(s.emi, 0, 1)
        return {k: (v * 255 + 0.5).astype(np.uint8) for k, v in out.items()}


class Region:
    """Paints in metres about its own centre, x right and y up. Also hands out its UVs."""

    def __init__(s, at, x, y, w, h, wm, hm):
        s.at, s.x, s.y, s.w, s.h, s.wm, s.hm, s.k = at, x, y, w, h, wm, hm, w / wm

    def uv(s, fx, fy):
        """fx, fy in 0..1 from the lower left corner, kept clear of the neighbours."""
        fx, fy = np.clip(fx, 0, 1), np.clip(fy, 0, 1)
        return np.stack([(s.x + 1.5 + fx * (s.w - 3)) / S, (s.y + 1.5 + (1 - fy) * (s.h - 3)) / S], -1)

    def at_m(s, x, y):
        return s.uv(np.asarray(x) / s.wm + 0.5, np.asarray(y) / s.hm + 0.5)

    def px(s, x, y):
        return s.x + s.w / 2 + x * s.k, s.y + s.h / 2 - y * s.k

    def _put(s, x0, y0, m, c=None, z=None, ro=None, me=None, e=None, a=1.0, flat=False):
        X0, Y0 = max(x0, s.x), max(y0, s.y)
        X1, Y1 = min(x0 + m.shape[1], s.x + s.w), min(y0 + m.shape[0], s.y + s.h)
        if X1 <= X0 or Y1 <= Y0:
            return
        q = np.s_[Y0:Y1, X0:X1]
        k = np.clip(m[Y0 - y0:Y1 - y0, X0 - x0:X1 - x0], 0, 1) * a
        K, t = k[..., None], s.at
        if c is not None:
            t.alb[q] = t.alb[q] * (1 - K) + np.asarray(c) * K
        if flat:
            t.hgt[q] *= 1 - k
        if z is not None:
            t.hgt[q] += z * k
        if ro is not None:
            t.rgh[q] = t.rgh[q] * (1 - k) + ro * k
        if me is not None:
            t.met[q] = t.met[q] * (1 - k) + me * k
        if t.glow and (e is not None or c is not None):
            t.emi[q] = t.emi[q] * (1 - K) + (np.asarray(e) if e is not None else 0.0) * K

    def _sdf(s, x, y, hw, hh, f, rot=0.0, **kw):
        cx, cy = s.px(x, y)
        hw, hh = hw * s.k, hh * s.k
        R = math.hypot(hw, hh) + 2 if rot else 0
        bw, bh = (R, R) if rot else (hw + 2, hh + 2)
        x0, x1, y0, y1 = int(cx - bw), int(cx + bw) + 2, int(cy - bh), int(cy + bh) + 2
        gy, gx = np.mgrid[y0:y1, x0:x1] + 0.5
        dx, dy = gx - cx, cy - gy
        if rot:
            a = math.radians(rot)
            dx, dy = dx * math.cos(a) + dy * math.sin(a), -dx * math.sin(a) + dy * math.cos(a)
        s._put(x0, y0, f(dx, dy, hw, hh), **kw)

    def rect(s, x, y, w, h, c=None, rad=0.0, line=0.0, rot=0.0, **kw):
        """Filled rounded rectangle, or its outline when `line` is given."""
        rr, ln = rad * s.k, line * s.k

        def f(dx, dy, hw, hh):
            qx, qy = np.abs(dx) - hw + rr, np.abs(dy) - hh + rr
            d = np.hypot(np.maximum(qx, 0), np.maximum(qy, 0)) + np.minimum(np.maximum(qx, qy), 0) - rr
            return np.minimum(0.5 - d, d + ln + 0.5) if line else 0.5 - d
        s._sdf(x, y, w / 2, h / 2, f, rot, c=c, **kw)

    def oval(s, x, y, rx, ry, c=None, line=0.0, rot=0.0, **kw):
        def f(dx, dy, hw, hh):
            q = np.hypot(dx / hw, dy / hh)
            d = (q - 1) * q / np.maximum(np.hypot(dx / hw ** 2, dy / hh ** 2), 1e-9)
            return np.minimum(0.5 - d, d + line * s.k + 0.5) if line else 0.5 - d
        s._sdf(x, y, rx, ry, f, rot, c=c, **kw)

    def disc(s, x, y, r, c=None, **kw):
        s.oval(x, y, r, r, c, **kw)

    def arc(s, x, y, r0, r1, a0, a1, c=None, **kw):
        """Ring sector. Angles in degrees from 12 o'clock, positive to the right."""
        def f(dx, dy, hw, hh):
            d, a = np.hypot(dx, dy), np.degrees(np.arctan2(dx, dy))
            mid, half = (a0 + a1) / 2, abs(a1 - a0) / 2
            w = (np.abs((a - mid + 180) % 360 - 180) - half) * d * math.pi / 180
            return np.minimum(np.minimum(r1 * s.k - d, d - r0 * s.k), -w) + 0.5
        s._sdf(x, y, r1, r1, f, c=c, **kw)

    def line(s, x0, y0, x1, y1, w, c=None, **kw):
        L = math.hypot(x1 - x0, y1 - y0)
        s.rect((x0 + x1) / 2, (y0 + y1) / 2, L + w, w, c, rad=w / 2, rot=math.degrees(math.atan2(y1 - y0, x1 - x0)), **kw)

    def poly(s, pts, c=None, **kw):
        x0, y0, m = raster([[np.array([s.px(*p) for p in pts])]])
        s._put(x0, y0, m, c=c, **kw)

    def text(s, body, x, y, h, c=WHITE, f="Arial Bold", w=None, al=0.0, rot=0.0, track=0.0, lead=1.55, sx=1.0, **kw):
        """Capitals h metres tall, centred on (x, y). al: -1 starts at x, 0 centres, +1 ends at x. New lines stack."""
        rows = body.split("\n")
        if len(rows) > 1:
            for i, row in enumerate(rows):
                dy = ((len(rows) - 1) / 2 - i) * h * lead
                a = math.radians(rot)
                s.text(row, x - math.sin(a) * dy, y + math.cos(a) * dy, h, c, f, w, al, rot, track, sx=sx, **kw)
            return
        t, pen, gl = font(f), 0.0, []
        for ch in body:
            o, adv = t.glyph(ch)
            if o:
                gl.append([p + (pen, 0) for p in o])
            pen += adv + track * t.em
        if not gl:
            return
        k = h / t.cap
        lo, hi = min(p[:, 0].min() for g in gl for p in g), max(p[:, 0].max() for g in gl for p in g)
        kx = min(k * sx, w / (hi - lo)) if w else k * sx
        k = min(k, kx * 1.35 / sx)
        mid, a = (lo + hi) / 2 + al * (hi - lo) / 2, math.radians(rot)
        out = []
        for g in gl:
            out.append([])
            for p in g:
                u, v = (p[:, 0] - mid) * kx, (p[:, 1] - t.cap / 2) * k
                X, Y = s.px(x + u * math.cos(a) - v * math.sin(a), y + u * math.sin(a) + v * math.cos(a))
                out[-1].append(np.stack([X, Y], -1))
        x0, y0, m = raster(out)
        s._put(x0, y0, m, c=c, **kw)

    def all(s, c=None, **kw):
        s._put(s.x, s.y, np.ones((s.h, s.w)), c=c, **kw)

    def noise(s, amp=0.02, z=0.0, nx=1, ny=1, ro=0.0):
        """Grain over the whole region: nx, ny are the blur lengths in pixels."""
        n = s.at.rng.normal(size=(s.h, s.w))
        for k, ax in ((min(nx, s.w), 1), (min(ny, s.h), 0)):
            n = blur(n, k, ax) if k > 1 else n
        n /= n.std() + 1e-9
        q = np.s_[s.y:s.y + s.h, s.x:s.x + s.w]
        s.at.alb[q] *= 1 + amp * n[..., None]
        s.at.hgt[q] += z * n
        s.at.rgh[q] += ro * n

    def pebble(s, size, depth, amp=0.06):
        """Leather and moulded-plastic grain: soft cells with dark creases."""
        n = s.at.rng.normal(size=(s.h, s.w))
        for ax in (0, 1):
            n = blur(blur(n, size, ax), size, ax)
        n = np.clip(n / n.std(), -1.6, 1.3)
        q = np.s_[s.y:s.y + s.h, s.x:s.x + s.w]
        s.at.hgt[q] += 0.42 * depth * n
        s.at.alb[q] *= 1 + amp * n[..., None]

    def screw(s, x, y, r, c=CHROME):
        s.disc(x, y, r * 1.25, c * 0.35, z=-0.5)
        s.disc(x, y, r, c, z=2.0, ro=0.22, me=1.0)
        for a in (45, -45):
            s.rect(x, y, r * 1.3, r * 0.32, c * 0.25, rot=a, z=-1.0)

    def pierce(s, x, y, w, oval=True, ink=WHITE, ground=BLACK, ring=None, **kw):
        """The Pierce script in its flattened oval."""
        if oval:
            s.oval(x, y, w / 2, w * 0.165, ring if ring is not None else WHITE, ro=0.25, **kw)
            s.oval(x, y, w * 0.475, w * 0.142, ground, ro=0.3, **kw)
        s.text("Pierce", x, y - w * 0.004, w * 0.135, ink, "Brush Script", w=w * 0.72, sx=1.25, **kw)


def solid(at, x, y, c, r, m, e=None, n=56):
    g = at.region(x, y, n, n)
    g.all(c, ro=r, me=m, e=e)
    return g


# --- 2a. dash and Command Zone -------------------------------------------------------------------------------------------------------

FACE_W, FACE_H = 0.62, 0.25
# name: x, y, dial radius on the binnacle face. Spacing measured on IMG_3115.
DIALS = {"RPM": (-0.079, 0.004, 0.060), "MPH": (0.068, 0.010, 0.060), "WATER": (-0.190, 0.016, 0.0365), "OIL": (-0.186, -0.066, 0.0355),
         "DEF": (-0.262, -0.037, 0.0345), "VOLTS": (0.174, 0.044, 0.0350), "FUEL": (0.180, -0.040, 0.0350), "FRONT": (0.246, 0.004, 0.0335),
         "REAR": (0.254, -0.076, 0.0335)}
TELLTALES = {"Code3": (-0.148, 0.090), "Opticom": (-0.118, 0.090), "Siren": (-0.088, 0.090), "Air": (-0.058, 0.090), "Water": (-0.028, 0.090), "Park": (0.016, 0.100)}


def polar(x, y, r, a):
    return x + r * math.sin(math.radians(a)), y + r * math.cos(math.radians(a))


def paint_dial(g, key, half, labels, major, minor, unit, icon=None, pointer=None, glow=0.55):
    """Black Pierce dial, white scale. labels: (fraction of the sweep, text)."""
    x, y, r = DIALS[key]
    ink = WHITE
    e = ink * glow
    big = r > 0.05
    g.disc(x, y, r * 1.02, rgb(7, 8, 9), ro=0.35, flat=True)
    g.disc(x, y, r * 0.97, rgb(17, 18, 20), ro=0.5, z=0.6)
    if big:
        g.arc(x, y, 0, r * 0.90, 122, 238, rgb(40, 46, 52))                     # the grey band behind RPM and MPH
        g.rect(x, y - r * 0.40, r * 1.66, r * 0.16, rgb(17, 18, 20))
    g.arc(x, y, r * 0.855, r * 0.875, -half, half, ink * 0.8, e=e * 0.7)
    for n, r0, w in ((minor, 0.80, 0.012), (major, 0.755, 0.020)):
        for i in range(n + 1):
            a = -half + 2 * half * i / n
            g.line(*polar(x, y, r * r0, a), *polar(x, y, r * 0.90, a), r * w, ink, e=e)
    for t, s in labels:
        X, Y = polar(x, y, r * (0.62 if big else 0.56), -half + 2 * half * t)
        g.text(s, X, Y, r * (0.125 if big else 0.155), ink, "Arial", sx=1.15, e=e)
    if icon:
        icon(g, x, y - r * 0.43, r * 0.15, ink, e)
    for i, s in enumerate(unit.split("\n")):
        g.text(s, x, y - r * ((0.66 if big else 0.64) + 0.18 * i), r * (0.13 if big else 0.135), ink, "Arial", sx=1.15, e=e)
    if pointer is not None:                                                     # gauges that are not animated
        a = -half + 2 * half * pointer
        g.line(*polar(x, y, -r * 0.14, a), *polar(x, y, r * 0.74, a), r * 0.045, ORANGE, e=ORANGE * 0.9)
        g.disc(x, y, r * 0.13, rgb(10, 10, 11), z=1.5)


def icon_waves(g, x, y, s, c, e):
    g.line(x, y - s * 0.3, x, y + s, s * 0.22, c, e=e)
    for i in (0.35, 0.8):
        g.line(x, y + s * i, x + s * 0.5, y + s * i, s * 0.14, c, e=e)
    for k in (-0.5, -0.9):
        for i in range(4):
            g.line(x - s + s * 0.5 * i, y + s * (k + 0.1 * (i % 2)), x - s * 0.5 + s * 0.5 * i, y + s * (k + 0.1 * ((i + 1) % 2)), s * 0.12, c, e=e)


def icon_oil(g, x, y, s, c, e):
    g.poly([(x - s * 1.0, y - s * 0.5), (x + s * 0.5, y - s * 0.5), (x + s * 1.3, y + s * 0.4), (x + s * 0.5, y + s * 0.1), (x - s * 0.9, y + s * 0.2)], c, e=e)
    g.line(x - s * 0.9, y + s * 0.2, x - s * 1.4, y + s * 0.5, s * 0.18, c, e=e)
    g.disc(x + s * 1.4, y - s * 0.3, s * 0.16, c, e=e)


def icon_battery(g, x, y, s, c, e):
    g.rect(x, y, s * 2.0, s * 1.2, c, e=e)
    for k in (-0.6, 0.6):
        g.rect(x + s * k, y + s * 0.75, s * 0.4, s * 0.35, c, e=e)
        g.line(x + s * k - s * 0.25, y, x + s * k + s * 0.25, y, s * 0.16, BLACK)
    g.line(x + s * 0.6, y - s * 0.25, x + s * 0.6, y + s * 0.25, s * 0.16, BLACK)


def icon_fuel(g, x, y, s, c, e):
    g.rect(x - s * 0.2, y, s * 1.1, s * 1.8, c, e=e)
    g.rect(x - s * 0.2, y + s * 0.4, s * 0.75, s * 0.5, BLACK)
    g.line(x + s * 0.35, y - s * 0.5, x + s * 0.8, y - s * 0.5, s * 0.16, c, e=e)
    g.line(x + s * 0.8, y - s * 0.5, x + s * 0.8, y + s * 0.6, s * 0.16, c, e=e)


def icon_def(g, x, y, s, c, e):
    icon_waves(g, x, y - s * 0.25, s * 0.9, c, e)
    g.poly([(x - s * 0.9, y + s * 0.1), (x + s * 0.5, y + s * 1.1), (x + s * 0.9, y + s * 0.5), (x - s * 0.5, y - s * 0.1)], c, e=e)


def icon_brake(letter):
    def f(g, x, y, s, c, e):
        g.disc(x, y, s * 0.8, c, line=s * 0.16, e=e)
        g.text(letter, x, y, s * 0.75, c, e=e)
        for k in (-1, 1):
            g.arc(x, y, s * 1.05, s * 1.22, k * 60, k * 120, c, e=e)
    return f


def rocker_plate(g, labels, x0, pitch, y_label, h, f, lead=1.5, strip=None, glow=0.5):
    """Textured black switch plate with a legend under each rocker and recesses for the rockers."""
    g.all(rgb(25, 24, 25), ro=0.62)
    g.pebble(5, 0.45, 0.05)
    if strip:
        g.rect(0, y_label, strip[0], strip[1], rgb(15, 19, 28), rad=0.0015, ro=0.25, z=0.6, flat=True)
    for i, s in enumerate(labels):
        x = x0 + i * pitch
        g.text(s, x, y_label, h, WHITE, f, w=pitch * 0.90, lead=lead, e=WHITE * glow)


def atlas_dash():
    at = Atlas("E9V17_Dash", CHARCOAL, 0.62, 0.0, glow=True, seed=9, bump=0.9)
    R = {}
    g = R["face"] = at.region(0, 0, 2048, 826, FACE_W, FACE_H)
    g.all(rgb(31, 32, 36), ro=0.66)
    g.pebble(3, 0.55, 0.10)
    g.rect(-0.088, 0.090, 0.150, 0.020, rgb(13, 13, 14), rad=0.004, ro=0.25, z=-1.0, flat=True)      # message strip, carries the telltales
    for (n, (x, y)), s in zip(TELLTALES.items(), ("CODE 3", "OPTICOM", "SIREN", "AIR", "TANK", "PARK")):
        g.rect(x, y, 0.0225, 0.0085, rgb(6, 6, 7), rad=0.001)
        g.text(s, x, y + (0.0068 if n != "Park" else 0.0085), 0.0026, rgb(170, 174, 178), "Arial", e=rgb(70, 72, 74))
    g.pierce(-0.010 + 0.060, 0.100, 0.022, ground=PIERCE_RED, e=rgb(150, 20, 16))
    g.text("PUMP\nENGAGED", 0.085, 0.100, 0.0026, rgb(80, 84, 88), "Arial")
    tri = lambda n, s: [(i / n, t) for i, t in enumerate(s)]
    paint_dial(g, "RPM", 130, tri(5, ("0", "5", "10", "15", "20", "25")), 5, 25, "RPM")
    x, y, r = DIALS["RPM"]
    g.text("X100", x, y - r * 0.40, r * 0.095, WHITE, "Arial", sx=1.1, e=WHITE * 0.5)
    paint_dial(g, "MPH", 130, [(0, "0")] + [(v / 85, str(v)) for v in range(5, 86, 10)], 17, 17, "MPH")
    x, y, r = DIALS["MPH"]
    for v in range(20, 141, 20):
        X, Y = polar(x, y, r * 0.38, -130 + 260 * v / 1.609 / 85)
        g.text(str(v), X, Y, r * 0.078, rgb(186, 190, 194), "Arial", e=WHITE * 0.35)
    g.text("KM/H", x, y - r * 0.40, r * 0.085, WHITE, "Arial", e=WHITE * 0.4)
    paint_dial(g, "WATER", 115, tri(4, ("140", "170", "200", "230", "260")), 4, 12, "WATER", icon_waves)
    g.text("°F", DIALS["WATER"][0] + 0.0078, DIALS["WATER"][1] - 0.0082, 0.0036, WHITE, "Arial", e=WHITE * 0.5)
    paint_dial(g, "OIL", 120, tri(5, ("0", "20", "40", "60", "80", "100")), 5, 10, "", icon_oil, pointer=0.42)
    paint_dial(g, "DEF", 112, tri(4, ("E", "1/4", "1/2", "3/4", "F")), 4, 8, "DEF", icon_def, pointer=0.36)
    paint_dial(g, "VOLTS", 120, tri(3, ("10", "12", "14", "16")), 3, 6, "VOLTS", icon_battery, pointer=0.63)
    x, y, r = DIALS["VOLTS"]
    g.arc(x, y, r * 0.80, r * 0.845, 55, 112, rgb(206, 168, 46), e=rgb(110, 84, 14))
    paint_dial(g, "FUEL", 112, tri(4, ("E", "1/4", "1/2", "3/4", "F")), 4, 8, "FUEL", icon_fuel, pointer=0.93)
    for key, a, b in (("FRONT", "F", "FRONT\nAIR"), ("REAR", "R", "REAR\nAIR")):
        paint_dial(g, key, 125, tri(5, ("0", "30", "60", "90", "120", "150")), 5, 15, b, icon_brake(a))
    for key in ("OIL", "FRONT", "REAR"):
        x, y, r = DIALS[key]
        g.text("PSI", x, y - r * 0.215, r * 0.10, WHITE, "Arial", e=WHITE * 0.5)
    # Amber message centre: 55159 MILES / 43 F
    g.rect(0.0, -0.084, 0.114, 0.050, rgb(9, 9, 10), rad=0.002, ro=0.2, z=-1.0, flat=True)
    g.rect(0.0, -0.084, 0.106, 0.043, ORANGE, ro=0.2, e=rgb(255, 92, 8))
    for s, a, x, y in (("43°F", -1, -0.050, -0.0695), ("55159", 1, 0.050, -0.0680), ("MILES", 1, 0.050, -0.0745)):
        g.text(s, x, y, 0.0046, rgb(74, 22, 0), "Arial Bold", al=a, track=0.04, e=rgb(70, 18, 0))
    for sx in (-1, 1):                                                          # blank telltale tiles either side
        for i in range(2):
            for j in range(2):
                g.rect(sx * (0.0735 + 0.027 * i), -0.078 - 0.018 * j, 0.0255, 0.0165, rgb(22, 23, 26), rad=0.0012, z=1.0, ro=0.45)
    g.text("ULTRA LOW SULFUR\nDIESEL FUEL ONLY", 0.178, -0.093, 0.0036, WHITE, "Arial", w=0.052, e=WHITE * 0.2)

    # Command Zone display and its bezel
    g = R["cz"] = at.region(0, 834, 900, 783, 0.270, 0.235)
    g.all(rgb(88, 92, 98), ro=0.55)
    g.pebble(3, 0.3, 0.03)
    g.rect(0, 0.002, 0.236, 0.196, rgb(58, 61, 66), rad=0.010, ro=0.55, z=-2.5)
    for sx in (-1, 1):
        for sy in (-1, 1):
            g.disc(sx * 0.124, sy * 0.106, 0.006, rgb(8, 8, 9), z=-3)
    g.rect(0.006, 0.094, 0.130, 0.019, rgb(24, 25, 28), rad=0.006)
    g.oval(0.006, 0.094, 0.029, 0.0085, WHITE, ro=0.3)
    g.oval(0.006, 0.094, 0.0275, 0.0073, PIERCE_RED, ro=0.3)
    g.text("Pierce", 0.004, 0.094, 0.0092, WHITE, "Brush Script", sx=1.2)
    cx, cy, w, h = 0.0, 0.0135, 0.206, 0.130
    g.rect(cx, cy, w + 0.008, h + 0.008, rgb(12, 12, 14), rad=0.002, z=-2, ro=0.3)
    scr = rgb(5, 7, 16)
    lit = lambda c, k=0.9: dict(c=c, e=np.asarray(c) * k)
    g.rect(cx, cy, w, h, **lit(scr), ro=0.12, flat=True)
    L = lambda fx, fy: (cx + (fx - 0.5) * w, cy + (fy - 0.5) * h)               # 0..1 on the LCD from the lower left
    g.text("1/02/2027", *L(0.085, 0.925), 0.0038, **lit(WHITE), f="Arial")
    g.text("GROUND SPEED", *L(0.125, 0.825), 0.0036, **lit(WHITE), f="Arial")
    g.text("44 F", *L(0.630, 0.950), 0.0036, **lit(WHITE), f="Arial")
    x, y = L(0.46, 0.545)
    r = 0.0455
    g.disc(x, y, r, **lit(rgb(150, 156, 166)))
    g.disc(x, y, r * 0.94, **lit(rgb(36, 40, 54)))
    lime = rgb(128, 226, 22)
    g.arc(x, y, r * 0.58, r * 0.92, -104, -22, **lit(lime))
    g.arc(x, y, r * 0.58, r * 0.92, 74, 104, **lit(lime))
    for a in (-84, -63, -42, 42, 63, 84):
        g.line(*polar(x, y, r * 0.82, a), *polar(x, y, r * 0.92, a), 0.0006, **lit(BLACK))
    g.disc(x, y, r * 0.60, **lit(WHITE))
    g.disc(x, y, r * 0.565, **lit(rgb(4, 5, 10)))
    for s, a in (("F", -14), ("F", 14), ("1/2", -56), ("1/2", 56), ("E", -107), ("E", 107)):
        g.text(s, *polar(x, y, r * 0.75, a), 0.0044, **lit(WHITE), f="Arial")
    p = [polar(x, y - 0.002, r * 0.34, a) for a in (0, 120, 240)]
    for a, b in zip(p, p[1:] + p[:1]):
        g.line(*a, *b, 0.0012, **lit(WHITE))
    g.pierce(x, y + r * 0.77, 0.019, **dict(e=WHITE * 0.8))
    cyan = rgb(44, 150, 226)
    icon_fuel(g, x - r * 0.66, y - r * 0.52, 0.0042, cyan, cyan * 0.9)
    icon_def(g, x + r * 0.66, y - r * 0.50, 0.0042, cyan, cyan * 0.9)
    g.rect(x, y - r * 0.80, 0.045, 0.021, **lit(WHITE), rad=0.003)
    g.rect(x, y - r * 0.80, 0.0434, 0.0194, **lit(rgb(6, 7, 14)), rad=0.0025)
    x, y = L(0.815, 0.58)                                                       # rig plan view
    g.rect(x, y, 0.058, 0.104, **lit(WHITE), line=0.0009)
    g.rect(x, y, 0.055, 0.101, **lit(rgb(12, 17, 48)))
    g.rect(x, y + 0.043, 0.030, 0.006, **lit(rgb(60, 92, 138)), rad=0.002)
    g.rect(x, y - 0.018, 0.034, 0.044, **lit(rgb(50, 92, 142)))
    g.rect(x, y - 0.018, 0.022, 0.044, **lit(rgb(126, 172, 206)))
    for i, yy in enumerate((0.030, 0.019, 0.008)):
        for sx in (-1, 1):
            g.rect(x + sx * 0.0115, y + yy, 0.0062, 0.0072, **lit(rgb(200, 30, 40) if i == 0 and sx < 0 else rgb(76, 84, 106)), rad=0.0008)
    for i in range(5):                                                          # soft-key bar
        X, Y = L(0.1 + 0.2 * i, 0.055)
        g.rect(X, Y, w / 5 - 0.001, h * 0.105, **lit(rgb(22, 42, 76)))
        g.rect(X, Y + h * 0.047, w / 5 - 0.001, 0.0008, **lit(rgb(84, 150, 206)))
    X, Y = L(0.1, 0.055)
    g.poly([(X - 0.006, Y), (X, Y + 0.005), (X + 0.006, Y)], **lit(cyan))
    g.rect(X, Y - 0.0018, 0.008, 0.005, **lit(cyan))
    X, Y = L(0.3, 0.055)
    for d in (-0.002, 0.002):
        g.rect(X + d, Y + d * 0.5, 0.006, 0.008, **lit(cyan), rot=-14)
    g.pierce(*L(0.5, 0.055), 0.020, e=WHITE * 0.7)
    g.disc(*L(0.9, 0.055), 0.0045, **lit(rgb(238, 74, 20)))
    for i in range(5):                                                          # five keys below the glass
        X = -0.082 + 0.041 * i
        g.rect(X, -0.083, 0.030, 0.030, rgb(18, 19, 21), rad=0.003, z=2, ro=0.45)
        if i != 2:
            g.rect(X + 0.002, -0.077, 0.0016, 0.009, rgb(222, 216, 196), e=rgb(120, 112, 90))
    for a in range(0, 360, 90):
        X, Y = polar(0, -0.083, 0.010, a)
        g.poly([polar(X, Y, 0.0032, a + k) for k in (0, 120, 240)], rgb(222, 216, 196), e=rgb(120, 112, 90))
    g.disc(0, -0.083, 0.0024, rgb(222, 216, 196), e=rgb(120, 112, 90))

    # Allison push-button selector
    g = R["allison"] = at.region(908, 834, 420, 554, 0.125, 0.165)
    g.all(rgb(44, 47, 51), ro=0.6)
    g.pebble(3, 0.4, 0.05)
    g.text("Allison", 0.008, 0.073, 0.0085, rgb(28, 30, 33), "Arial Black", w=0.062, z=2.5)
    g.text("Transmission", 0.012, 0.0625, 0.0048, rgb(28, 30, 33), "Arial Bold", w=0.056, z=2)
    g.disc(-0.036, 0.069, 0.0075, rgb(28, 30, 33), z=2.5)
    g.arc(-0.036, 0.069, 0.003, 0.0052, -60, 130, rgb(150, 154, 158), z=1)
    g.rect(0, 0.042, 0.052, 0.027, rgb(7, 8, 9), rad=0.002, ro=0.15, z=-2, flat=True)
    g.rect(0, 0.042, 0.048, 0.023, rgb(56, 62, 62), rad=0.001, ro=0.12)
    for sx in (-1, 1):
        g.text("N", sx * 0.011, 0.041, 0.0155, rgb(40, 255, 140), "Arial", w=0.013, e=rgb(24, 255, 120))
    for sx, s in ((-1, "SELECT"), (1, "MONITOR")):
        g.rect(sx * 0.036, 0.042, 0.009, 0.029, rgb(152, 156, 158) if sx < 0 else rgb(22, 23, 25), rad=0.001)
        g.text(s, sx * 0.036, 0.042, 0.0036, INK if sx < 0 else WHITE, rot=-90 if sx > 0 else 90, w=0.025)
    g.rect(0, -0.0285, 0.092, 0.094, rgb(34, 36, 40), rad=0.005, z=-1.5)
    R["keys"] = []
    for i, s in enumerate(("R", "MODE", "N", "up", "D", "down")):
        X, Y = -0.0215 + 0.043 * (i % 2), 0.0015 - 0.030 * (i // 2)
        R["keys"].append((X, Y))
        g.rect(X, Y, 0.034, 0.024, rgb(14, 15, 16), rad=0.003, z=-1)
        g.rect(X, Y - 0.001, 0.031, 0.021, rgb(52, 56, 62), rad=0.003, z=1.5, ro=0.5)
        if s in ("up", "down"):
            k = 1 if s == "up" else -1
            g.poly([(X - 0.0075, Y), (X, Y + k * 0.0075), (X + 0.0075, Y)], WHITE, e=WHITE * 0.5)
            g.rect(X, Y - k * 0.0025, 0.008, 0.005, WHITE, e=WHITE * 0.5)
            g.text("+" if k > 0 else "-", X, Y + k * 0.001, 0.005, INK)
        else:
            g.text(s, X, Y - 0.001, 0.0105 if len(s) == 1 else 0.0050, WHITE, "Arial Bold", e=WHITE * 0.5)

    # ENG BRK / AIR HORN / MIRROR HEAT bank
    g = R["rockers"] = at.region(908, 1396, 900, 283, 0.270, 0.085)
    rocker_plate(g, ("", "ENG ON\nBRK OFF", "ENG  HI\nBRK MED\n     LO", "AIR\nHORN", "MIRROR\nHEAT"), -0.088, 0.044, -0.031, 0.0036, "Arial")
    for sx in (-1, 1):
        for sy in (-1, 1):
            g.screw(sx * 0.126, sy * 0.033, 0.0038, rgb(180, 176, 168))

    g = R["remote"] = at.region(1336, 834, 340, 190, 0.100, 0.056)             # LiftMaster, three bay doors
    g.all(rgb(30, 32, 35), ro=0.5)
    g.pebble(2, 0.25, 0.04)
    g.rect(0, 0.008, 0.090, 0.022, rgb(15, 16, 18), rad=0.002, z=-1.5)
    for X, w, s, c in ((-0.032, 0.022, "BACK", rgb(196, 40, 40)), (0.0, 0.034, "FRONT", rgb(52, 160, 70)), (0.0325, 0.021, "MCS", rgb(198, 196, 60))):
        g.rect(X, 0.008, w, 0.016, rgb(38, 40, 44), rad=0.002, z=2)
        g.rect(X, 0.009, w * 0.78, 0.0085, WHITE, ro=0.6, z=0.4)
        g.rect(X, 0.0042, w * 0.78, 0.0012, c)
        g.text(s, X, 0.0092, 0.0050, INK, "Arial", w=w * 0.70)
    g.text("LiftMaster", 0.0, -0.016, 0.0062, rgb(136, 140, 146), "Arial Bold", w=0.046)
    g.disc(0.012, -0.0065, 0.0012, rgb(90, 20, 20))

    g = R["pumpdrive"] = at.region(1336, 1032, 160, 107, 0.045, 0.030)
    g.all(rgb(236, 184, 30), ro=0.45)
    g.text("PUMP\nIN\nDRIVE", 0, 0, 0.0052, INK, "Arial", track=0.08, lead=1.6)

    g = R["start"] = at.region(1700, 834, 150, 500, 0.045, 0.150)              # WAIT TO START / START
    g.all(rgb(52, 56, 60), ro=0.55)
    g.pebble(2, 0.25, 0.04)
    for sy in (-1, 1):
        g.screw(0, sy * 0.068, 0.0032)
    for Y, a, b, c in ((0.030, "WAIT\nTO\nSTART", 0.0036, rgb(226, 142, 128)), (-0.030, "START", 0.0042, rgb(140, 46, 46))):
        g.rect(0, Y, 0.032, 0.054, rgb(14, 15, 17), rad=0.004, z=-1)
        g.rect(0, Y, 0.027, 0.049, rgb(28, 30, 33), rad=0.003, z=2)
        up = Y > 0
        g.rect(0, Y + (0.011 if up else -0.014), 0.014, 0.014, c, rad=0.001, ro=0.25, e=c * (0.55 if up else 0.15))
        g.text(a, 0, Y - (0.011 if up else -0.006), b, rgb(168, 172, 176), "Arial", w=0.020, e=WHITE * 0.2)

    for key, x, c in (("paddle", 1336, None), ("paddle_lens", 1436, rgb(52, 74, 78))):
        g = R[key] = at.region(x, 1150, 92, 206, 0.026, 0.058)
        g.all(rgb(27, 27, 29), ro=0.42)
        g.pebble(2, 0.2, 0.05)
        if c is None:
            for Y in (-0.020, -0.017, -0.014, 0.014, 0.017, 0.020):
                g.rect(0, Y, 0.020, 0.0012, rgb(12, 12, 13), z=-1.5)
        else:
            g.rect(0, 0.0165, 0.0130, 0.0115, rgb(10, 10, 11), z=-1)
            g.rect(0, 0.0165, 0.0115, 0.0100, c, ro=0.2, e=c * 0.12)
            g.rect(0, -0.013, 0.0145, 0.0125, rgb(22, 22, 24), line=0.0004)
    g = R["brakeknob"] = at.region(1540, 1032, 144, 144, 0.044, 0.044)
    g.all(rgb(232, 188, 24), ro=0.4)
    g.text("PARKING\nBRAKE", 0, 0.004, 0.0044, INK, "Arial", w=0.030)
    g.text("PUSH TO\nRELEASE", 0, -0.010, 0.0028, INK, "Arial", w=0.026)

    g = R["pebble"] = at.region(0, 1625, 420, 420, 0.16)
    g.all(CHARCOAL, ro=0.60)
    g.pebble(4, 0.8, 0.05)
    R["black"] = solid(at, 430, 1625, rgb(20, 21, 23), 0.55, 0.0)
    R["gloss"] = solid(at, 494, 1625, rgb(12, 12, 14), 0.22, 0.1)
    R["chrome"] = solid(at, 558, 1625, CHROME, 0.10, 1.0)
    R["smoke"] = solid(at, 622, 1625, rgb(96, 100, 106), 0.20, 0.9)
    R["needle"] = solid(at, 686, 1625, ORANGE, 0.35, 0.0, rgb(255, 84, 10))
    R["yellow"] = solid(at, 750, 1625, rgb(232, 188, 24), 0.40, 0.0)
    R["steel"] = solid(at, 814, 1625, STEEL, 0.34, 1.0)
    g = R["rubber"] = at.region(430, 1690, 340, 340, 0.12)
    g.all(rgb(23, 23, 25), ro=0.66)
    g.pebble(3, 0.9, 0.10)
    return at, R


# --- 2b. overhead banks, wheel, mirrors ----------------------------------------------------------------------------------------------

BANKS = {
    "Left": [("EMERGENCY\nMASTER", "G"), ("LOAD\nMANAGER", "G"), ("PERIMETER\nLIGHTS", "G"), ("SIREN\nBRAKE", "R"), ("FOG\nLIGHTS", "G"), ("EMERGENCY\nLIGHT\nDIMMER", "G")],
    "Right": [("DRIVER\nALLEY\nLIGHTS", "R"), ("DRIVER\nSCENE\nLIGHTS", "R"), ("FRONT\nSCENE\nLIGHTS", "R"), ("REAR\nSCENE\nLIGHTS", "R"), ("OFFICER\nSCENE\nLIGHTS", "G"), ("OFFICER\nALLEY\nLIGHTS", "G")],
}
BANK_LEDS = {"Left": ("EmergencyMaster", "LoadManager", "PerimeterLights", "SirenBrake", "FogLights", "LightDimmer"),
             "Right": ("DriverAlley", "DriverScene", "FrontScene", "RearScene", "OfficerScene", "OfficerAlley")}
BANK_X0, BANK_PITCH_X, BANK_SW_Y = -0.1095, 0.0438, 0.014


def atlas_cab():
    at = Atlas("E9V17_Cab", rgb(150, 152, 150), 0.5, 0.0, glow=True, seed=18, bump=1.0)
    R = {}
    for i, side in enumerate(("Left", "Right")):
        g = R[side] = at.region(0, 720 * i, 2048, 716, 0.300, 0.105)
        rocker_plate(g, [t for t, _ in BANKS[side]], BANK_X0, BANK_PITCH_X, -0.0375, 0.0042, "Verdana", lead=1.42, strip=(0.270, 0.0215))
        for sx in (-1, 1):
            for sy in (-1, 1):
                g.disc(sx * 0.139, sy * 0.0405, 0.0068, rgb(10, 10, 10), z=-3)
    g = R["hammer"] = at.region(0, 1440, 600, 600, 0.20)                       # hammertone powder coat on aluminium
    g.all(rgb(146, 149, 147), ro=0.42)
    g.pebble(6, 1.2, 0.045)
    g.noise(0.012, 0.15)
    g = R["leather"] = at.region(608, 1440, 600, 600, 0.13)
    g.all(rgb(31, 30, 32), ro=0.50)
    g.pebble(4, 0.75, 0.12)
    g = R["emblem"] = at.region(1216, 1440, 520, 248, 0.1048, 0.050)
    g.all(rgb(198, 200, 204), ro=0.20, me=1.0)
    g.noise(0.03, 0.1, nx=40)
    g.oval(0, 0, 0.0465, 0.0195, rgb(226, 228, 230), ro=0.12, me=1.0, z=2)
    g.oval(0, 0, 0.0445, 0.0178, rgb(10, 10, 12), ro=0.22, me=0.0, z=-3)
    g.text("Pierce", 0, -0.0005, 0.0205, rgb(224, 226, 230), "Brush Script", w=0.066, sx=1.2, ro=0.14, me=1.0, z=3)
    g = R["maplight"] = at.region(1216, 1696, 340, 340, 0.104)
    g.all(rgb(152, 154, 150), ro=0.40)
    g.noise(0.01)
    for a in (90, 270):
        g.screw(*polar(0, 0, 0.044, a), 0.0036, rgb(150, 146, 136))
    g.rect(0, 0.034, 0.030, 0.015, rgb(120, 122, 120), rad=0.001, z=-1.5)
    g.rect(0.002, 0.034, 0.013, 0.012, rgb(176, 178, 174), rad=0.001, z=3)
    g.disc(0, -0.006, 0.029, rgb(26, 26, 27), z=-2)
    g = R["lens"] = at.region(1560, 1696, 120, 120, 0.040)
    g.all(rgb(236, 222, 196), ro=0.15, e=rgb(150, 126, 92))
    for i in range(-3, 4):
        g.rect(0, i * 0.0055, 0.04, 0.0008, rgb(200, 186, 160), z=-1, e=rgb(120, 100, 72))
    g = R["paddle"] = at.region(1744, 1440, 140, 300, 0.026, 0.0557)
    g.all(rgb(31, 31, 32), ro=0.42)
    g.pebble(3, 0.5, 0.06)
    g.rect(0, 0.0125, 0.0165, 0.0125, rgb(12, 12, 13), rad=0.0006, z=-2)
    g.rect(0, -0.0135, 0.0165, 0.0130, rgb(20, 20, 21), line=0.0004, z=-1)
    g = R["ev2"] = at.region(1690, 1750, 260, 120, 0.060)
    g.all(WHITE * 0.96, ro=0.5)
    g.text("EV2", 0, 0.0058, 0.0048, rgb(44, 48, 60), "Arial")
    g.text("19.3", -0.010, -0.0050, 0.0050, rgb(36, 40, 70), "Brush Script", w=0.014)
    g.text("TONS", 0.013, -0.0050, 0.0048, rgb(44, 48, 60), "Arial")
    g.rect(-0.010, -0.0092, 0.022, 0.0005, rgb(44, 48, 60))
    g = R["brushed"] = at.region(1690, 1880, 250, 160, 0.10)
    g.all(rgb(190, 191, 190), ro=0.28, me=1.0)
    g.noise(0.05, 0.3, nx=90, ro=0.03)
    R["black"] = solid(at, 1900, 1440, rgb(20, 21, 22), 0.50, 0.0)
    R["chrome"] = solid(at, 1960, 1440, CHROME, 0.09, 1.0)
    R["screw"] = solid(at, 1900, 1500, rgb(150, 138, 120), 0.28, 1.0)
    R["dark"] = solid(at, 1960, 1500, rgb(9, 9, 10), 0.75, 0.0)
    return at, R


# --- 2c. A171 steel face -------------------------------------------------------------------------------------------------------------

FACE_Y0, FACE_Y1 = -0.500, 0.215
# z, plate colour, label, label ink, dial. The four live ones carry PumpPanelController's needles, so their dials are blank.
GAUGES_A = [(-0.0800, RED, "PRECONNECT 1\n1 3/4\" CROSSLAY\nWATER-FOAM", RED, "live"), (-0.0075, GREEN, "CENTER\n1 3/4\" CROSSLAY\nWATER-FOAM", RED, "rest"),
            (0.0650, BLUE, "PRECONNECT 2\n1 3/4\" CROSSLAY", INK, "live"), (0.1400, rgb(122, 84, 112), "2 1/2\" DRIVER\nREAR DISCHARGE\nWATER-FOAM", RED, "rest"),
            (0.2150, rgb(196, 156, 40), "NO. 3 DRIVER\nSIDE DISCHARGE", INK, "live"), (0.2875, rgb(92, 142, 126), "OFFICER\nREAR 1 3/4\"", INK, "rest"),
            (0.3600, rgb(206, 208, 206), "NO. 4 OFFICER\nSIDE DISCHARGE", INK, "live")]
GAUGES_B = [(-0.0800, rgb(206, 104, 116), "NO. 5 DRIVER\nSIDE DISCHARGE", INK, "bhl"), (-0.0075, BLUE, "NO. 2 OFFICER\nSIDE DISCHARGE", INK, "bhl"),
            (0.0650, YELLOW, "LDH\nSIDE DISCHARGE", INK, "ldh")]
GAUGE_B_Y = 0.040
VALVE_KNOBS = [(0.406, 0.186, BLACK), (0.0450, -0.456, WHITE), (0.2350, -0.462, RED), (0.2900, -0.462, BLACK), (0.3550, -0.450, rgb(58, 96, 78)), (0.4350, -0.456, BLACK)]
RING_VALVE = (0.150, -0.192)
DISCHARGES = [(-0.135, -0.372, "brass"), (0.140, 0.036, "chrome"), (*PORT_DISCHARGE, "chrome")]
HOSE_OUTLET = (-0.035, -0.352)


def warning(g, x, y, w, h, lines, side=0.30):
    """ANSI placard: orange header, pictogram box, grey copy."""
    g.rect(x, y, w, h, WHITE, rad=0.0012, ro=0.4, me=0.0, z=1.0, flat=True)
    g.rect(x, y + h * 0.40, w * 0.96, h * 0.17, rgb(206, 78, 34), ro=0.4)
    g.text("WARNING", x + w * 0.04, y + h * 0.40, h * 0.10, INK, "Arial Black", w=w * 0.5)
    s = min(w * side, h * 0.62)
    g.rect(x - w * 0.46 + s / 2, y - h * 0.10, s, h * 0.66, INK, line=0.0004)
    g.disc(x - w * 0.46 + s / 2, y - h * 0.06, s * 0.34, rgb(176, 30, 30), line=s * 0.07)
    g.line(x - w * 0.46 + s * 0.28, y - h * 0.06 + s * 0.22, x - w * 0.46 + s * 0.72, y - h * 0.06 - s * 0.22, s * 0.07, rgb(176, 30, 30))
    for i in range(lines):
        k = 0.50 if i % 4 == 3 else 0.9
        X = x - w * 0.46 + s + w * 0.03
        g.rect(X + (w * 0.92 - s) * k / 2, y + h * 0.20 - i * h * 0.60 / lines, (w * 0.92 - s) * k, h * 0.24 / lines, rgb(92, 94, 98))


def atlas_face():
    at = Atlas("E9V17_PumpFace", STEEL, 0.30, 1.0, seed=71, bump=0.8)
    whole = at.region(0, 0, S, S)
    whole.noise(0.032, 0.20, nx=420, ro=0.025)                                   # long brushed grain
    whole.noise(0.018, 0.10, nx=60, ro=0.015)
    whole.noise(0.030, 0.0, nx=300, ny=300, ro=0.02)
    at.used.clear()
    W = Z1 - Z0
    g = at.region(0, 0, round(S * W / (FACE_Y1 - FACE_Y0)), S, W, FACE_Y1 - FACE_Y0)
    cz, cy = (Z0 + Z1) / 2, (FACE_Y0 + FACE_Y1) / 2
    px = g.px
    g.px = lambda z, y: px(z - cz, y - cy)                                      # paint in panel coordinates from here on
    paint = dict(me=0.0, ro=0.42, flat=True)
    # Panel breaks and fasteners
    for z in (Z0 + 0.007, Z1 - 0.007):
        g.rect(z, cy, 0.0006, 0.715, rgb(70, 68, 64), z=-2, ro=0.6)
        for y in np.linspace(-0.47, 0.19, 9):
            g.screw(z + (0.004 if z < 0 else -0.004), y, 0.0026)
    g.rect(ZC, -0.312, W, 0.0009, rgb(40, 38, 36), z=-3, ro=0.7)
    for z in np.linspace(-0.16, 0.44, 7):
        g.screw(z, -0.3195, 0.0022)
    # Hose-handling tape: BHL PRESSURES, FOG NOZZLE. The T-handle hides the 500' figure in both photos, so only its first digit is drawn.
    for s, y, w in (("BHL PRESSURES:", 0.1495, 0.068), ("FOG NOZZLE", 0.1355, 0.056)):
        g.rect(-0.149, y, w + 0.005, 0.0125, WHITE, **paint, z=0.8)
        g.text(s, -0.149, y, 0.0072, INK, "Arial", w=w)
    for i, (a, b) in enumerate((("150'", "110psi"), ("200'", "125psi"), ("250'", "140psi"), ("300'", "150psi"), ("400'", "160psi"), ("500'", "1"))):
        y = 0.1180 - 0.0140 * i
        last = i == 5
        g.rect(-0.1485 + (0.006 if last else 0), y, 0.070 + (0.012 if last else 0), 0.0098, WHITE, **paint, z=0.8)
        g.text(a, -0.1810, y, 0.0062, INK, "Arial", al=-1)
        g.text(b, -0.1165 if not last else -0.1115, y, 0.0062, INK, "Arial", al=1)
    g.rect(0.065, 0.1635, 0.082, 0.0125, rgb(18, 18, 20), **paint, z=0.8)
    g.text("2.5\" PRECONNECT 70 PSI", 0.065, 0.1635, 0.0066, WHITE, "Arial", w=0.076)
    # Pierce pump rating plate
    g.rect(-0.140, 0.190, 0.086, 0.036, CHROME, rad=0.002, ro=0.15, z=1.5)
    g.rect(-0.140, 0.190, 0.082, 0.032, rgb(15, 15, 17), rad=0.0015, **paint)
    g.pierce(-0.140, 0.2005, 0.020)
    for j, row in enumerate((("RATED", "GPM", "PSI", "RPM"), ("100%", "1500", "150", "1262"), ("70%", "1050", "200", "1338"), ("50%", "750", "250", "1440"))):
        for k, s in enumerate(row):
            z = -0.168 + 0.0186 * k
            if j:
                g.rect(z, 0.1935 - 0.0052 * j, 0.0165, 0.0042, rgb(150, 152, 150), **paint)
            g.text(s, z, 0.1935 - 0.0052 * j, 0.0026, INK if j else WHITE, "Arial")
    g.rect(0.135, 0.186, 0.046, 0.050, CHROME, rad=0.002, ro=0.15, z=1.5)        # foam system instructions
    g.rect(0.135, 0.186, 0.042, 0.046, rgb(206, 208, 204), **paint)
    g.text("FOAM SYSTEM INSTRUCTIONS", 0.135, 0.190, 0.0022, INK, "Arial Bold", w=0.038)
    for i in range(8):
        g.rect(0.135 - 0.002 * (i % 3), 0.1865 - 0.0022 * i, 0.034 - 0.004 * (i % 3), 0.0009, rgb(90, 92, 94))
    for a, b, c, d in ((0.120, 0.204, 0.150, 0.204), (0.120, 0.204, 0.120, 0.194), (0.136, 0.204, 0.136, 0.195), (0.150, 0.204, 0.150, 0.196), (0.120, 0.197, 0.143, 0.197)):
        g.line(a, b, c, d, 0.0005, INK)
    for z, y in ((0.120, 0.2), (0.136, 0.2), (0.150, 0.2)):
        g.rect(z, y, 0.005, 0.0035, INK, line=0.0004)
    g.rect(0.350, 0.186, 0.044, 0.050, CHROME, rad=0.002, ro=0.15, z=1.5)        # foam specifications
    g.rect(0.350, 0.186, 0.040, 0.046, rgb(206, 208, 204), **paint)
    g.text("HUSKY FOAM\nSYSTEM SPECIFICATIONS", 0.350, 0.203, 0.0023, INK, "Arial Bold", w=0.036)
    for i in range(12):
        g.rect(0.350 - 0.0015 * (i % 4), 0.1955 - 0.0024 * i, 0.034 - 0.003 * (i % 4), 0.0009, rgb(90, 92, 94))
    # Brackets behind the gauges and their T-handles
    for row, y in ((GAUGES_A, LIVE_GAUGE_Y), (GAUGES_B, GAUGE_B_Y)):
        for z, c, *_ in row:
            g.rect(z, y - 0.034, 0.055, 0.026, rgb(182, 182, 178), rad=0.002, ro=0.24, z=1.5)
            for k in (-0.010, 0.010):
                g.screw(z + k, y - 0.0315, 0.0026)
    # Bays of the four live discharge handles
    for z, c in zip(LIVE_GAUGE_Z, (RED, BLUE, rgb(196, 156, 40), rgb(206, 208, 206))):
        g.rect(z, LIVE_HANDLE_Y, 0.116, 0.060, CHROME, rad=0.004, ro=0.2, z=1.5)
        g.rect(z, LIVE_HANDLE_Y, 0.110, 0.054, rgb(50, 50, 50), rad=0.003, ro=0.35, z=-2.5, flat=True)
        g.rect(z, LIVE_HANDLE_Y - 0.0225, 0.090, 0.0050, c, **paint)
        g.text("PULL TO OPEN", z, LIVE_HANDLE_Y - 0.0225, 0.0026, WHITE if c.mean() < 0.6 else INK, "Arial")
    # Governor: blue PumpBoss housing round the live OLED, two buttons and knob
    z, y = -0.050, -0.2265
    g.rect(z, y, 0.236, 0.153, rgb(14, 15, 18), rad=0.010, **paint, z=3)
    g.rect(z, y, 0.226, 0.143, rgb(25, 46, 92), rad=0.008, **paint)
    g.rect(z, y, 0.219, 0.136, rgb(150, 168, 196), rad=0.006, line=0.0007, **paint)
    g.text("PUMPBOSS", z, -0.1650, 0.0075, WHITE, "Arial Bold Italic", w=0.070)
    g.text("PRESSURE GOVERNOR", 0.030, -0.1655, 0.0036, rgb(170, 190, 220), "Arial", w=0.040)
    g.rect(-0.060, -0.2085, 0.150, 0.069, rgb(8, 9, 11), rad=0.003, me=0.0, ro=0.2, z=-1.5, flat=True)
    for s, zz in (("IDLE", -0.105), ("MAX", -0.045)):
        g.text(s, zz, -0.2505, 0.0050, WHITE, "Arial")
    g.text("PRESSET", -0.145, -0.262, 0.0034, WHITE, "Arial")
    g.rect(-0.145, -0.274, 0.018, 0.014, rgb(28, 132, 66), rad=0.002, **paint, z=2)
    g.disc(0.030, -0.270, 0.0320, rgb(12, 13, 16), me=0.0, ro=0.4, z=-1, flat=True)
    g.text("INC", 0.054, -0.246, 0.0034, WHITE, "Arial")
    g.text("DEC", 0.008, -0.246, 0.0034, WHITE, "Arial")
    for s, zz, yy in (("GOV", 0.042, -0.1840), ("PUMP OK", 0.042, -0.2085), ("SUPPLY", 0.245, -0.2770)):     # status lamps, lit by engine9_cab_upgrade.gd
        if s == "SUPPLY":
            g.rect(zz, yy - 0.0045, 0.030, 0.027, rgb(14, 15, 18), rad=0.002, **paint, z=1)
        g.text(s, zz, yy, 0.0034, WHITE, "Arial", w=0.022)
    # Water level: blue plate for the five live LEDs
    z, y = 0.360, 0.032
    g.rect(z, y, 0.056, 0.092, CHROME, rad=0.003, ro=0.15, z=2)
    g.rect(z, y, 0.050, 0.086, rgb(26, 108, 186), rad=0.002, **paint)
    g.text("Water Level", z, y + 0.0355, 0.0052, WHITE, "Arial Bold", w=0.042)
    for i, s in enumerate(("Refill", "1/4", "1/2", "3/4", "Full")):
        yy = WATER_LED_Y0 + WATER_LED_DY * i
        g.rect(z - 0.0125, yy, 0.019, 0.0075, rgb(14, 16, 20), **paint)
        g.text(s, z - 0.0130, yy, 0.0042, WHITE, "Arial Bold")
        for k in range(3 * i):                                                  # bubbles rising on the right
            g.disc(z + 0.0135 + 0.0035 * (k % 3) + 0.001 * (k % 2), yy - 0.005 + 0.0035 * (k // 3), 0.0009, WHITE, line=0.0004)
    for sz in (-1, 1):
        for sy in (-1, 1):
            g.screw(z + sz * 0.0225, y + sy * 0.0405, 0.0020)
    # Master drain and tank fill
    g.rect(0.2125, 0.040, 0.046, 0.046, CHROME, rad=0.006, ro=0.15, z=1.5)
    g.rect(0.2125, 0.040, 0.042, 0.042, rgb(24, 25, 27), rad=0.005, **paint)
    g.text("MASTER\nDRAIN", 0.2125, 0.0535, 0.0034, WHITE, "Arial")
    g.rect(0.2850, 0.040, 0.050, 0.036, rgb(182, 182, 178), rad=0.002, ro=0.24, z=1.5)
    g.rect(0.2850, 0.054, 0.044, 0.0035, rgb(12, 12, 13), z=-2)
    for k in (-0.014, 0.014):
        g.screw(0.285 + k, 0.046, 0.0028)
    # Legends over the live intake pulls
    for zz, s, c in zip(LIVE_KNOB_Z, ("TANK TO\nPUMP", "HYDRANT\nINTAKE", "QUICK\n125 PSI"), (RED, rgb(20, 112, 60), INK)):
        g.oval(zz, -0.168, 0.0335, 0.0125, CHROME, ro=0.15, z=1.5)
        g.oval(zz, -0.168, 0.0315, 0.0108, c, **paint)
        g.oval(zz, -0.168, 0.0245, 0.0080, rgb(208, 210, 206), **paint)
        g.text(s, zz, -0.168, 0.0036, INK, "Arial", lead=1.5)
        g.disc(zz, LIVE_KNOB_Y, 0.0265, rgb(196, 196, 192), ro=0.2, z=1.5)
        g.disc(zz, LIVE_KNOB_Y, 0.0205, rgb(52, 52, 52), ro=0.35, z=-1.5)
    # Black escutcheons behind the plumbing
    for z, y, r in [(a, b, 0.0500) for a, b, _ in DISCHARGES if b < 0] + [(0.140, 0.036, 0.0360), (*HOSE_OUTLET, 0.0455)]:
        g.disc(z, y, r, rgb(178, 178, 174), ro=0.2, z=1.5)
        g.disc(z, y, r - 0.0025, rgb(30, 30, 32), me=0.2, ro=0.38, flat=True)
        for a in range(45, 405, 90):
            g.screw(*polar(z, y, r * 0.86, a), 0.0024)
    g.disc(*PORT_STEAMER, 0.0950, rgb(64, 58, 58), me=0.9, ro=0.22, z=1.5)
    for a in range(20, 380, 60):
        g.screw(*polar(*PORT_STEAMER, 0.0880, a), 0.0030)
    # Lower placards
    g.rect(0.140, -0.4680, 0.096, 0.038, rgb(150, 26, 24), rad=0.0015, **paint, z=1.2)
    g.rect(0.140, -0.4560, 0.056, 0.0085, WHITE, **paint)
    g.text("WATEROUS", 0.140, -0.4560, 0.0060, INK, "Arial Black", w=0.050, track=0.06)
    g.rect(0.140, -0.4735, 0.090, 0.0215, rgb(20, 20, 22), **paint)
    for i, (a, b) in enumerate((("PUMP MODEL", "CSU"), ("PUMP RATIO", "2.27"), ("RATED GPM", "1500"), ("SERIES", "TWO STAGE"))):
        g.text(a, 0.098, -0.4660 - 0.0050 * i, 0.0026, rgb(186, 186, 182), "Arial", al=-1)
        g.text(b, 0.146, -0.4660 - 0.0050 * i, 0.0026, rgb(186, 186, 182), "Arial", al=-1)
    warning(g, 0.437, -0.372, 0.046, 0.058, 9)
    warning(g, 0.437, -0.262, 0.046, 0.040, 6)
    g.text("A171", -0.140, -0.4440, 0.0200, WHITE, "Georgia Bold Italic", rot=6, me=0.0, ro=0.4)
    return at, {"face": g, "strip": at.region(1896, 0, 150, S, 0.053)}


# --- 2d. gauges, placards, castings, hose, tread plate --------------------------------------------------------------------------------

WATER_LED_Y0, WATER_LED_DY = 0.0000, 0.0140


def psi_dial(g, half, full, step, minor, caption=None, rest=False, tag=None):
    """White liquid-filled Pierce gauge, red tick ring."""
    r = g.wm / 2
    g.all(rgb(232, 234, 232), ro=0.16, me=0.0)
    g.disc(0, 0, r, rgb(232, 234, 232))
    red = rgb(176, 34, 36)
    g.arc(0, 0, r * 0.905, r * 0.925, -half - 16, half, red)
    n = int(full / minor)
    for i in range(-2, n + 1):
        a = -half + 2 * half * i / n
        g.line(*polar(0, 0, r * (0.80 if i % 5 == 0 else 0.84), a), *polar(0, 0, r * 0.90, a), r * (0.020 if i % 5 == 0 else 0.012), INK if i % 5 == 0 else red)
    for v in range(0, full + 1, step):
        a = -half + 2 * half * v / full
        g.text(str(v), *polar(0, 0, r * (0.60 if 0 < v < full else 0.62), a), r * 0.150, INK, "Arial Bold")
    g.text("-30\"", -r * 0.22, -r * 0.56, r * 0.095, INK, "Arial Bold")
    g.text("inHg", -r * 0.42, -r * 0.70, r * 0.075, INK, "Arial")
    g.text("psi", r * 0.42, -r * 0.70, r * 0.085, INK, "Arial")
    g.pierce(0, -r * 0.77, r * 0.52, ink=INK, ground=rgb(232, 234, 232), ring=red)
    if caption:
        g.text(caption, 0, -r * 0.24, r * 0.105, INK, "Arial Bold", w=r * 1.05)
    if rest:                                                                    # needle parked on the zero pin
        g.line(*polar(0, 0, -r * 0.16, -half), *polar(0, 0, r * 0.76, -half), r * 0.035, red)
    if tag:
        g.rect(0, -r * 0.08, r * 0.74, r * 0.30, tag[1], ro=0.5, z=1)
        g.text(tag[0], 0, -r * 0.08, r * 0.175, INK, "Arial")
    if rest:
        g.disc(0, 0, r * 0.07, INK, z=1.5)


def atlas_parts():
    at = Atlas("E9V17_PumpParts", STEEL, 0.3, 1.0, seed=31, bump=1.0)
    R = {}
    for i, s in enumerate(("PUMP INTAKE", "PUMP DISCHARGE")):
        psi_dial(at.region(608 * i, 0, 600, 600, 0.094), MASTER_SWEEP[0], 600, 100, 10, s)
        R[("master_in", "master_out")[i]] = Region(at, 608 * i, 0, 600, 600, 0.094, 0.094)
    for i, (k, kw) in enumerate((("live", {}), ("rest", dict(rest=True)), ("bhl", dict(rest=True, tag=("BHL", WHITE))), ("ldh", dict(rest=True, tag=("LDH", YELLOW))))):
        g = R[k] = at.region(1216 + 304 * (i % 2), 304 * (i // 2), 300, 300, 0.050)
        psi_dial(g, 135, 400, 100, 10, **kw)
    ovals = GAUGES_A + GAUGES_B + [(0, INK, "TANK FILL", INK, ""), (0, BLACK, "TANK TO PUMP", INK, "")]
    R["ovals"] = []
    for i, (_, c, s, ink, _) in enumerate(ovals):
        g = at.region(341 * (i % 6), 612 + 112 * (i // 6), 337, 108, 0.068)
        g.all(c, ro=0.35, me=0.0)
        g.oval(0, 0, 0.0340, 0.0109, CHROME, line=0.0012, ro=0.12, me=1.0, z=2)
        g.oval(0, 0, 0.0252, 0.0084, CHROME, ro=0.12, me=1.0, z=1)
        g.oval(0, 0, 0.0244, 0.0077, rgb(206, 208, 204), ro=0.35, me=0.0)
        g.text(s, 0, 0, 0.0031 if s.count("\n") == 2 else 0.0040, ink, "Arial Bold", w=0.038, lead=1.45)
        R["ovals"].append(g)
    g = R["foam"] = at.region(0, 840, 400, 400, 0.052)                          # Class A Foam 0.3
    g.all(rgb(20, 20, 22), ro=0.4, me=0.0)
    g.rect(0, 0, 0.0475, 0.0475, rgb(188, 26, 32), rad=0.002, z=2, ro=0.35)
    g.rect(0.001, 0.0195, 0.036, 0.0060, WHITE, z=0.6)
    g.text("CLASS A FOAM", 0.001, 0.0195, 0.0036, INK, "Arial", w=0.032)
    g.text("HUSKY 3", 0.006, 0.0125, 0.0036, rgb(224, 226, 226), "Arial Black", w=0.020)
    g.rect(-0.0155, 0.0110, 0.0065, 0.0065, rgb(74, 196, 62), rad=0.0008, z=1)
    g.rect(-0.0090, 0.0000, 0.0150, 0.0062, rgb(60, 6, 10), rad=0.0006, ro=0.15)
    g.text("0.3", -0.0075, 0.0000, 0.0048, rgb(255, 92, 96), "Arial Bold", track=0.06)
    for Y, c, X in ((-0.0090, rgb(150, 160, 170), -0.011), (-0.0165, rgb(150, 160, 170), -0.011), (-0.0115, rgb(240, 204, 30), 0.002)):
        g.rect(X, Y, 0.0065, 0.0065, c, rad=0.0008, z=1)
    g.pierce(0.000, -0.0205, 0.016)
    for sx in (-1, 1):
        for sy in (-1, 1):
            g.screw(sx * 0.0212, sy * 0.0212, 0.0017)
    g = R["sight"] = at.region(408, 840, 232, 400, 0.030)
    g.all(rgb(26, 24, 24), ro=0.45, me=0.0)
    g.rect(0, 0, 0.021, 0.042, rgb(128, 24, 28), rad=0.001, z=-1)
    g.rect(0, 0, 0.0105, 0.033, rgb(34, 12, 14), rad=0.005, z=-2, ro=0.1)
    g.rect(0, 0, 0.0065, 0.030, rgb(184, 184, 176), rad=0.003, ro=0.08)
    for i in range(11):
        g.rect(0, -0.0135 + 0.0027 * i, 0.0065, 0.0005, rgb(60, 60, 60))
    for sx in (-1, 1):
        for sy in (-1, 1):
            g.screw(sx * 0.0122, sy * 0.0235, 0.0016)
    g = R["primer"] = at.region(648, 840, 340, 320, 0.046)
    g.all(rgb(178, 158, 102), ro=0.3, me=1.0)
    g.noise(0.03, 0.1, nx=60)
    g.text("PRIMER\nFIRE PUMP", 0, 0.0125, 0.0042, INK, "Arial", me=0.0)
    g.text("TRIDENT\nAIR\nPRIMER", -0.0150, -0.0070, 0.0024, INK, "Arial Black", w=0.012, me=0.0)
    g.text("PUSH\nTO\nPRIME", 0.0150, -0.0060, 0.0026, INK, "Arial", me=0.0)
    g = R["bridge"] = at.region(648, 1168, 340, 72, 0.046)                      # small rail placards: PULL
    g.all(rgb(206, 204, 196), ro=0.6, me=0.0)
    g.text("PULL", 0, 0, 0.0062, INK, "Arial Bold", track=0.1)
    g = R["knobs"] = {}
    for i, c in enumerate((BLACK, WHITE, RED, rgb(58, 96, 78))):
        k = at.region(996 + 184 * i, 840, 180, 180, 0.034)
        k.all(c * 0.35 + 0.02, ro=0.4, me=0.0)
        k.disc(0, 0, 0.0155, c, z=1)
        k.oval(0, 0, 0.0145, 0.0048, rgb(196, 198, 194), rot=30 if i == 0 else 0, z=1.5)
        k.text(("TANK DRAIN", "NO. 1 DRIVER", "NO. 3 DRIVER", "PRIMER DRAIN")[i], 0, 0, 0.0021, INK, "Arial", w=0.023, rot=30 if i == 0 else 0)
        k.text("OPEN", 0, 0.0100, 0.0026, WHITE if c.mean() < 0.6 else INK, "Arial")
        g[tuple(c)] = k
    g = R["steamervalve"] = at.region(996, 1028, 212, 212, 0.040)               # centre of the yellow-ringed intake valve
    g.all(rgb(20, 20, 22), ro=0.4, me=0.0)
    g.disc(0, 0, 0.0150, WHITE)
    g.disc(0, 0, 0.0142, rgb(196, 40, 40), line=0.0030)
    g.text("INTAKE\nVALVE", 0, 0.0, 0.0030, INK, "Arial")
    g.poly([(-0.003, 0.0085), (0.0, 0.0115), (0.003, 0.0085)], WHITE)
    g = R["screen"] = at.region(1216, 1028, 212, 212, 0.046)                    # strainer in each wye inlet
    g.all(rgb(10, 10, 11), ro=0.6, me=0.0)
    for i in range(-3, 4):
        bow = 1 - 0.02 * i * i
        g.rect(i * 0.0062, 0, 0.0011, 0.044 * bow, rgb(200, 202, 200), me=1.0, ro=0.25, z=2)
        g.rect(0, i * 0.0062, 0.044 * bow, 0.0011, rgb(200, 202, 200), me=1.0, ro=0.25, z=2)
    g = R["chock"] = at.region(1436, 1028, 300, 212, 0.120)
    g.all(rgb(30, 32, 35), ro=0.75, me=0.0)
    g.pebble(4, 0.9, 0.10)
    g.text("E9", 0, -0.004, 0.044, rgb(196, 200, 200), "Arial Black", track=0.04, z=0.4)
    g = R["master_light"] = at.region(1744, 1028, 200, 110, 0.040)
    g.all(CHROME, ro=0.12, me=1.0)
    for k in (-1, 1):
        g.disc(k * 0.012, 0, 0.0060, rgb(190, 192, 194), z=3)
    g.poly([(-0.005, 0.007), (0.005, 0.007), (0.0, -0.007)], WHITE, me=0.0)

    # Tread plate: alternating raised lozenges, 32 mm grid like the running board's
    g = R["tread"] = at.region(0, 1248, 800, 800, 0.160)
    g.all(rgb(170, 168, 162), ro=0.30, me=1.0)
    g.noise(0.05, 0.25, nx=40, ny=40, ro=0.04)
    for i in range(-1, 11):
        for j in range(-1, 11):
            z, y = -0.080 + 0.016 * (i + 0.5), -0.080 + 0.016 * (j + 0.5)
            a = 45 if (i + j) % 2 else -45
            for k, c, h in ((1.0, rgb(196, 194, 188), 1.6), (0.72, rgb(222, 220, 214), 1.6), (0.40, rgb(232, 231, 226), 1.4)):
                g.oval(z, y, 0.0092 * (0.75 + 0.25 * k), 0.0030 * k, c, rot=a, z=h, ro=0.18)
    # Woven hose jackets: ribs run round the hose
    for i, (k, c) in enumerate((("hose_red", rgb(176, 42, 40)), ("hose_teal", rgb(74, 142, 128)), ("hose_blue", rgb(54, 70, 132)), ("hose_yellow", rgb(206, 186, 38)))):
        g = R[k] = at.region(808 + 204 * i, 1248, 200, 400, 0.060)
        g.all(c, ro=0.82, me=0.0)
        yy, xx = np.mgrid[0:400, 0:200]
        q = np.s_[g.y:g.y + 400, g.x:g.x + 200]
        rib = 0.5 + 0.5 * np.cos(yy * TAU / 8)
        at.hgt[q] += 1.3 * rib + 0.5 * np.cos(xx * TAU / 5 + (yy // 8 % 2) * math.pi)
        at.alb[q] *= (0.78 + 0.26 * rib)[..., None]
        g.noise(0.07, 0.1, nx=3)
        g.noise(0.06, 0.0, nx=50, ny=50)
    g = R["bay"] = at.region(1624, 1248, 424, 560, 0.212, 0.280)                # crosslay hose folds, IMG_3122 upper left
    g.all(rgb(12, 12, 13), ro=0.8, me=0.0)
    for X, w, c in ((-0.068, 0.056, rgb(150, 76, 70)), (-0.004, 0.050, rgb(70, 128, 112)), (0.062, 0.058, rgb(52, 66, 124))):
        for j in range(18):
            Y = -0.082 + 0.0108 * j
            k = 0.82 + 0.18 * at.rng.random()
            dx = 0.003 * at.rng.normal()
            g.rect(X + dx, Y, w, 0.0112, c * 0.28, rad=0.005)
            g.rect(X + dx, Y + 0.0006, w, 0.0082, c * k, rad=0.0040, z=4, ro=0.85)
            g.rect(X + dx, Y + 0.0022, w * 0.94, 0.0022, c * min(1.25, k * 1.35), rad=0.001)
    for X, w, c in ((-0.068, 0.056, rgb(140, 62, 58)), (0.060, 0.062, rgb(206, 190, 42))):
        for j in range(4):
            g.rect(X, -0.1300 + 0.0112 * j, w, 0.0092, c * (0.9 + 0.05 * j), rad=0.0045, z=4)
    g = R["brushed"] = at.region(808, 1656, 400, 392, 0.20)
    g.all(rgb(188, 187, 182), ro=0.30, me=1.0)
    g.noise(0.028, 0.14, nx=180, ro=0.02)
    g = R["net"] = at.region(1216, 1656, 190, 190, 0.03)
    g.all(rgb(20, 20, 22), ro=0.85, me=0.0)
    for i in range(12):
        g.rect(0, -0.0145 + 0.0026 * i, 0.03, 0.0012, rgb(34, 34, 37), z=1.2)
    g = R["rope"] = at.region(1414, 1656, 200, 190, 0.03)
    g.all(rgb(168, 164, 152), ro=0.9, me=0.0)
    for i in range(-6, 12):
        g.line(-0.018 + 0.005 * i, -0.016, -0.006 + 0.005 * i, 0.016, 0.0009, rgb(96, 92, 84), z=-2)
    X = iter(range(1216, 2048, 60))
    for k, c, r, m in (("chrome", CHROME, 0.08, 1.0), ("satin", rgb(198, 198, 196), 0.24, 1.0), ("brass", BRASS, 0.24, 1.0), ("pewter", PEWTER, 0.34, 1.0), ("red", FIRE, 0.24, 0.0), ("iron", rgb(88, 90, 92), 0.36, 0.9),
                       ("black", rgb(20, 20, 22), 0.45, 0.0), ("rubber", rgb(17, 17, 18), 0.80, 0.0), ("yellow", rgb(232, 214, 24), 0.35, 0.0), ("paint", rgb(164, 16, 22), 0.20, 0.0), ("white", WHITE, 0.4, 0.0), ("dark", rgb(8, 8, 9), 0.8, 0.0)):
        R[k] = solid(at, next(X), 1856, c, r, m)
    X = iter(range(1216, 2048, 60))
    R["plates"] = {tuple(c): solid(at, next(X), 1920, c, 0.35, 0.0) for c in {tuple(c): c for _, c, *_ in GAUGES_A + GAUGES_B}.values()}
    return at, R


# =====================================================================================================================================
# 3. GEOMETRY. Every part is modelled x right, y up, z toward the viewer, then placed by the matrix stack.
# =====================================================================================================================================

def T(x=0.0, y=0.0, z=0.0):
    m = np.eye(4)
    m[:3, 3] = (x, y, z)
    return m


def Rot(deg, axis):
    a = math.radians(deg)
    i, j = {"X": (1, 2), "Y": (2, 0), "Z": (0, 1)}[axis]
    m = np.eye(4)
    m[i, i] = m[j, j] = math.cos(a)
    m[i, j], m[j, i] = -math.sin(a), math.sin(a)
    return m


PANEL = np.array([[0, 0, -1, 0], [0, 1, 0, 0], [1, 0, 0, 0], [0, 0, 0, 1]], float)     # panel frame: x = +Z, y = +Y, z = -X


def unit(v):
    v = np.asarray(v, float)
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-12)


def wave(t):
    """0..1..0: lets a tile repeat without a seam."""
    return 1 - np.abs(1 - np.mod(t, 2))


def snap(a):
    """Slides a run of tile coordinates so every mirrored fold falls on a row of vertices instead of inside a quad."""
    a = np.asarray(a, float)
    at = {0: a[0], len(a) - 1: a[-1]}
    for k in range(math.ceil(a[0]), math.floor(a[-1]) + 1):
        i = int(np.abs(a - k).argmin())
        if i not in at:
            at[i] = k
    i = sorted(at)
    return np.interp(np.arange(len(a)), i, [at[j] for j in i]) if len(i) > 2 else a


class Geo:
    def __init__(s, mat):
        s.mat, s.P, s.N, s.T, s.F, s.n, s.M, s.q = mat, [], [], [], [], 0, np.eye(4), 1.0

    @contextmanager
    def at(s, *ms):
        old = s.M
        for m in ms:
            s.M = s.M @ m
        yield
        s.M = old

    def add(s, P, N, uv, F):
        P, N, uv, F = (np.asarray(a, t) for a, t in ((P, float), (N, float), (uv, float), (F, int)))
        P = P @ s.M[:3, :3].T + s.M[:3, 3]
        N = unit(N @ np.linalg.inv(s.M[:3, :3]))
        a, b, c = P[F[:, 0]], P[F[:, 1]], P[F[:, 2]]
        X = np.cross(b - a, c - a)
        keep = np.linalg.norm(X, axis=1) > 2e-9                                 # collapsed at a pole or a corner
        flip = (X * (N[F[:, 0]] + N[F[:, 1]] + N[F[:, 2]])).sum(1) < 0
        F = np.where(flip[:, None], F[:, ::-1], F)[keep]
        s.P.append(P)
        s.N.append(N)
        s.T.append(uv)
        s.F.append(F + s.n)
        s.n += len(P)

    def grid(s, P, N, uv, wrap=False):
        """Quads over an (m, n) lattice."""
        m, n = P.shape[:2]
        i = np.arange(m * n).reshape(m, n)
        q = np.stack([i[:-1, :-1], i[1:, :-1], i[1:, 1:], i[:-1, 1:]], -1).reshape(-1, 4)
        s.add(P.reshape(-1, 3), N.reshape(-1, 3), uv.reshape(-1, 2), np.concatenate([q[:, [0, 1, 2]], q[:, [0, 2, 3]]]))

    def quad(s, w, h, rg, sub=None):
        """Flat card facing +z. sub = (x0, y0, x1, y1) in the region's own metres, default all of it."""
        x0, y0, x1, y1 = sub or (-rg.wm / 2, -rg.hm / 2, rg.wm / 2, rg.hm / 2)
        P = [(-w / 2, -h / 2, 0), (w / 2, -h / 2, 0), (w / 2, h / 2, 0), (-w / 2, h / 2, 0)]
        s.add(P, [(0, 0, 1)] * 4, rg.at_m([x0, x1, x1, x0], [y0, y0, y1, y1]), [(0, 1, 2), (0, 2, 3)])

    def poly(s, pts, n, rg, tile=None):
        """Flat convex polygon in space, wrapped with a tile of the region's own size."""
        p = np.asarray(pts, float)
        n = unit(n)
        u = unit(p[1] - p[0])
        v = np.cross(n, u)
        a, b = (p - p.mean(0)) @ u, (p - p.mean(0)) @ v
        k = max(1.0, np.ptp(a) / rg.wm, np.ptp(b) / rg.hm) * (tile or 1.0)
        s.add(p, np.tile(n, (len(p), 1)), rg.at_m(a / k, b / k), [(0, i, i + 1) for i in range(1, len(p) - 1)])

    def tiles(s, w, h, rg):
        """Flat plate facing +z covered with whole and part copies of a tile."""
        nx, ny = math.ceil(w / rg.wm - 1e-6), math.ceil(h / rg.hm - 1e-6)
        for i in range(nx):
            for j in range(ny):
                x0, y0 = i * rg.wm, j * rg.hm
                a, b = min(rg.wm, w - x0), min(rg.hm, h - y0)
                with s.at(T(x0 + a / 2 - w / 2, y0 + b / 2 - h / 2)):
                    s.quad(a, b, rg, (-rg.wm / 2, -rg.hm / 2, -rg.wm / 2 + a, -rg.hm / 2 + b))

    def box(s, w, h, d, rg, bevel=0.0, front=None, skip=""):
        """Box standing on z = 0, front face at z = d. `front` maps one region over the front. skip: any of b(ack) l r t u(nder) f."""
        c = np.array([(x, y, z) for z in (0, 1) for y in (-.5, .5) for x in (-.5, .5)]) * (w, h, d)
        b = min(bevel, w * .4, h * .4, d * .8)
        faces = {"b": ((1, 0, 2, 3), (0, 0, -1)), "f": ((4, 5, 7, 6), (0, 0, 1)), "l": ((0, 4, 6, 2), (-1, 0, 0)), "r": ((5, 1, 3, 7), (1, 0, 0)), "t": ((6, 7, 3, 2), (0, 1, 0)), "u": ((0, 1, 5, 4), (0, -1, 0))}
        P, N, U, F, at = [], [], [], [], {}
        for k, (ix, n) in faces.items():
            n = np.array(n, float)
            q = c[list(ix)]
            mid = q.mean(0)
            ins = q - np.sign(q - mid) * b * (np.abs(n) < 0.5)
            if b and k != "f":                                                  # only the front edges are rounded
                ins = q.copy()
                ins[:, 2] = np.where(q[:, 2] > d / 2, q[:, 2] - b, q[:, 2])
                if abs(n[0]) < .5:
                    ins[:, 0] = np.where(q[:, 2] > d / 2, q[:, 0], q[:, 0])
            if k not in skip:
                F += [(len(P), len(P) + 1, len(P) + 2), (len(P), len(P) + 2, len(P) + 3)]
            for i, v in zip(ix, ins):
                at[k, i] = len(P)
                P.append(v)
                N.append(n)
            g = front if k == "f" and front is not None else rg
            U += list(g.uv(np.array([0, 1, 1, 0]), np.array([0, 0, 1, 1])))
        if b:
            for k, (i, j) in (("u", (4, 5)), ("r", (5, 7)), ("t", (7, 6)), ("l", (6, 4))):
                if k in skip:
                    continue
                n0 = len(P)
                for key, i_ in ((k, i), (k, j), ("f", j), ("f", i)):
                    P.append(P[at[key, i_]])
                    N.append(N[at[key, i_]])
                U += list((front or rg).uv(np.array([.02, .98, .98, .02]), np.array([.02, .02, .04, .04])) if front is None else rg.uv(np.array([.1, .9, .9, .1]), np.array([.1, .1, .3, .3])))
                F += [(n0, n0 + 1, n0 + 2), (n0, n0 + 2, n0 + 3)]
        s.add(P, N, U, F)

    def pad(s, outline, z0, z1, rg, bevel=0.002, front=None, inner=None, wall=True):
        """Extruded convex outline with a rounded front edge. inner = region for a flat front, None keeps rg."""
        o = np.asarray(outline, float)
        n = len(o)
        d = unit(np.roll(o, -1, 0) - o)
        en = np.stack([d[:, 1], -d[:, 0]], -1)
        vn = unit(en + np.roll(en, 1, 0))
        ins = o - vn * bevel / np.maximum((vn * en).sum(1), 0.5)[:, None]
        run = np.r_[0, np.cumsum(np.linalg.norm(np.roll(o, -1, 0) - o, axis=1))]
        closed = np.r_[np.arange(n), 0]
        rows = ([(o, z0, 0.0)] if wall else []) + [(o, z1 - bevel, 0.0), (ins, z1, 0.85)]
        P = np.stack([np.c_[a[closed], np.full(n + 1, z)] for a, z, _ in rows])
        N = np.stack([np.c_[vn[closed] * math.cos(k), np.full(n + 1, math.sin(k))] for *_, k in rows])
        uv = np.stack([rg.uv(wave(run / rg.wm), np.full(n + 1, min(0.95, 0.1 + 0.25 * i))) for i in range(len(rows))])
        s.grid(P, N, uv)
        g = front or inner or rg
        k = 1.0 if front else max(1.0, np.ptp(o[:, 0]) / g.wm, np.ptp(o[:, 1]) / g.hm)
        s.add(np.c_[ins, np.full(n, z1)], [(0, 0, 1)] * n, g.at_m(ins[:, 0] / k, ins[:, 1] / k), [(0, i, i + 1) for i in range(1, n - 1)])

    def lathe(s, prof, seg, rg, lobes=0, deep=0.0, sharp=42.0, a0=0.0, a1=TAU):
        """Solid of revolution about z. prof = (radius, z) from the back outer edge round to the front centre; material lies on its left."""
        seg = max(6, 2 * round(seg * s.q / 2)) if not lobes else seg
        p = np.asarray(prof, float)
        d = unit(np.diff(p, axis=0))
        en = np.stack([d[:, 1], -d[:, 0]], -1)
        run = np.r_[0, np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))]
        th = np.linspace(a0, a1, seg + 1)
        k = 1 + deep * np.cos(lobes * th) if lobes else np.ones(seg + 1)
        for i in range(len(d)):
            na = [en[i], en[i]]
            for e, j in ((0, i - 1), (1, i + 1)):
                if 0 <= j < len(d) and en[i] @ en[j] > math.cos(math.radians(sharp)):
                    na[e] = unit(en[i] + en[j])
            P = np.stack([np.stack([p[i + e, 0] * k * np.cos(th), p[i + e, 0] * k * np.sin(th), np.full(seg + 1, p[i + e, 1])], -1) for e in (0, 1)])
            N = np.stack([np.stack([na[e][0] * np.cos(th), na[e][0] * np.sin(th), np.full(seg + 1, na[e][1])], -1) for e in (0, 1)])
            rep = max(1, round(TAU * p[:, 0].max() / rg.wm / 2)) * 2
            uv = np.stack([rg.uv(wave(th / TAU * rep), np.full(seg + 1, float(wave(run[i + e] / rg.hm)) * 0.9 + 0.05)) for e in (0, 1)])
            s.grid(P, N, uv)

    def disc(s, r, z, rg, seg=24, ry=None, dome=0.0):
        """Round face mapped flat onto a region. dome raises the middle."""
        seg = max(6, 2 * round(seg * s.q / 2))
        th = np.linspace(0, TAU, seg, endpoint=False)
        ry = ry or r
        P = np.c_[r * np.cos(th), ry * np.sin(th), np.full(seg, z)]
        if dome:
            P = np.r_[P, [(0, 0, z + dome)]]
            N = np.r_[unit(np.c_[np.cos(th) * dome, np.sin(th) * dome, np.full(seg, r * 0.6)]), [(0, 0, 1)]]
            F = [(i, (i + 1) % seg, seg) for i in range(seg)]
        else:
            N, F = np.tile((0, 0, 1.0), (seg, 1)), [(0, i, i + 1) for i in range(1, seg - 1)]
        s.add(P, N, rg.at_m(P[:, 0] * rg.wm / 2 / r, P[:, 1] * rg.hm / 2 / ry), F)

    def sweep(s, path, ra, rg, seg=10, rb=None, up=(0, 0, 1), caps=True, power=2.0):
        """Tube of (super)elliptic section. ra lies across `up`, rb along it; either may vary along the path."""
        seg = max(4, 2 * round(seg * s.q / 2))
        p = np.asarray(path, float)
        n = len(p)
        ra = np.broadcast_to(np.asarray(ra, float), n)
        rb = ra if rb is None else np.broadcast_to(np.asarray(rb, float), n)
        t = unit(np.gradient(p, axis=0))
        side = np.zeros_like(p)
        ref = unit(np.cross(t[0], up)) if np.linalg.norm(np.cross(t[0], up)) > 0.05 else unit(np.cross(t[0], (0.3, 1, 0.2)))
        for i in range(n):
            ref = unit(ref - t[i] * (ref @ t[i]))
            side[i] = ref
        bi = np.cross(side, t)
        th = np.linspace(0, TAU, seg + 1)
        c, q = np.cos(th), np.sin(th)
        e = 2.0 / power
        cx, qx = np.sign(c) * np.abs(c) ** e, np.sign(q) * np.abs(q) ** e
        P = p[:, None] + side[:, None] * (ra[:, None] * cx)[..., None] + bi[:, None] * (rb[:, None] * qx)[..., None]
        nc, nq = np.sign(c) * np.abs(c) ** (2 - e), np.sign(q) * np.abs(q) ** (2 - e)
        N = unit(side[:, None] * (rb[:, None] * nc)[..., None] + bi[:, None] * (ra[:, None] * nq)[..., None])
        run = np.r_[0, np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))]
        rep = max(1, round(math.pi * (ra.max() + rb.max()) / rg.wm / 2)) * 2
        uv = rg.uv(np.tile(wave(th / TAU * rep), (n, 1)), np.tile(wave(snap(run / rg.hm))[:, None], (1, seg + 1)))
        s.grid(P, N, uv)
        if caps:
            for i, k in ((0, -1), (n - 1, 1)):
                s.add(P[i, :-1], np.tile(t[i] * k, (seg, 1)), rg.uv(0.5 + 0.4 * c[:-1], 0.5 + 0.4 * q[:-1]), [(0, j, j + 1) for j in range(1, seg - 1)])

    def mesh(s):
        P, N, uv, F = (np.concatenate(a) for a in (s.P, s.N, s.T, s.F))
        used = np.unique(F)
        re = np.zeros(len(P), int)
        re[used] = np.arange(len(used))
        P, N, uv, F = P[used], N[used], uv[used], re[F]
        key = np.round(np.c_[P * 1e5, N * 500, uv * 16384]).astype(np.int64)
        _, first, inv = np.unique(key, axis=0, return_index=True, return_inverse=True)
        return P[first], N[first], uv[first], inv.reshape(-1)[F]


def rrect(w, h, r, n=3, cx=0.0, cy=0.0):
    a = np.linspace(0, math.pi / 2, n)
    out = []
    for k, (sx, sy) in enumerate(((1, 1), (-1, 1), (-1, -1), (1, -1))):
        t = a + k * math.pi / 2
        out.append(np.c_[cx + sx * (w / 2 - r) + r * np.cos(t), cy + sy * (h / 2 - r) + r * np.sin(t)])
    return np.concatenate(out)


def ellipse(rx, ry, n):
    t = np.linspace(0, TAU, n, endpoint=False)
    return np.c_[rx * np.cos(t), ry * np.sin(t)]


def spline(pts, n=5):
    P = np.asarray(pts, float)
    P = np.r_[[2 * P[0] - P[1]], P, [2 * P[-1] - P[-2]]]
    t = np.linspace(0, 1, n, endpoint=False)[:, None]
    out = [0.5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t ** 2 + (3 * b - a - 3 * c + d) * t ** 3) for a, b, c, d in zip(P, P[1:], P[2:], P[3:])]
    return np.r_[np.concatenate(out), P[-2:-1]]


def ring(r0, r1, z0, z1, lip=0.3):
    """Bezel profile: outside wall, rounded crown, inside wall down to the dial."""
    m, w = (r0 + r1) / 2, (r1 - r0) / 2
    return [(r1, z0), (r1, z1 - w * 0.6), (m + w * lip, z1), (m - w * lip, z1), (r0, z1 - w * 1.2)]


# =====================================================================================================================================
# 4. PARTS
# =====================================================================================================================================

class Node:
    def __init__(s, name, geo=None, xf=None, kids=()):
        s.name, s.geo, s.xf, s.kids = name, geo, np.eye(4) if xf is None else xf, list(kids)


def arch(x, half=0.325, top=0.128, drop=0.046):
    return top - drop * (np.abs(x) / half) ** 2.6


def binnacle_outline(grow=0.0, n=22):
    """Arched instrument opening, IMG_3115: flat foot, rounded lower corners, one sweep over the top. Counter-clockwise from the foot."""
    w, yb, r = 0.312 + grow, -0.1245 - grow, 0.022
    a = np.linspace(-math.pi / 2, 0, 4)
    right = np.c_[w - r + r * np.cos(a), yb + r + r * np.sin(a)]
    x = w * np.cos(np.linspace(0, math.pi, n))
    return np.r_[right, np.c_[x, arch(x, 0.325, 0.1235) + grow][0:], np.c_[-right[::-1, 0], right[::-1, 1]]]


def rocker(g, R, lens, tilt, z=0.0, skirt=0.0):
    """Carling-style rocker: raised bezel, then a paddle of two facets with the top or bottom pressed."""
    out, inn = rrect(0.0345, 0.0665, 0.0070, 3), rrect(0.0275, 0.0595, 0.0045, 3)
    c = np.r_[np.arange(len(out)), 0]
    m = (out + inn) / 2
    nrm = unit(out - out.mean(0))
    rows = ((out, z, nrm, 0.3), (m, z + 0.0035, nrm * 0.3, 1.0), (inn, z + 0.0005, -nrm, 0.3))
    g.grid(np.stack([np.c_[a[c], np.full(len(c), zz)] for a, zz, *_ in rows]), unit(np.stack([np.c_[b[c], np.full(len(c), k)] for _, _, b, k in rows])),
           np.stack([R["black"].uv(np.linspace(.1, .9, len(c)), np.full(len(c), .2 + .3 * i)) for i in range(3)]))
    pw, ph, up, lo = 0.0252, 0.0560, 0.0085 + tilt, 0.0085 - tilt
    ys, zs = (-ph / 2, -0.002, ph / 2), (z + lo, z + 0.0050, z + up)
    pg = R[lens]
    for i in range(2):
        n = unit((0, -(zs[i + 1] - zs[i]), ys[i + 1] - ys[i]))
        P = [(-pw / 2, ys[i], zs[i]), (pw / 2, ys[i], zs[i]), (pw / 2, ys[i + 1], zs[i + 1]), (-pw / 2, ys[i + 1], zs[i + 1])]
        f = [(y / ph) + 0.5 for y in (ys[i], ys[i], ys[i + 1], ys[i + 1])]
        g.add(P, [n] * 4, pg.uv(np.array([0, 1, 1, 0]), np.array(f)), [(0, 1, 2), (0, 2, 3)])
    for sx in (-1, 1):
        g.add([(sx * pw / 2, y, zz) for y, zz in zip(ys, zs)] + [(sx * pw / 2, y, z) for y in ys], [(sx, 0, 0)] * 6, R["black"].uv(np.tile([.1, .5, .9], 2), np.repeat([.9, .1], 3)), [(0, 1, 4), (0, 4, 3), (1, 2, 5), (1, 5, 4)])
    for k in (0, 2):
        y, zz, n = ys[k], zs[k], (0, k - 1, 0)
        g.add([(-pw / 2, y, z), (pw / 2, y, z), (pw / 2, y, zz), (-pw / 2, y, zz)], [n] * 4, R["black"].uv(np.array([.1, .9, .9, .1]), np.array([.1, .1, .9, .9])), [(0, 1, 2), (0, 2, 3)])
    return zs, ys


def dash_cluster(R, mat):
    g = Geo(mat)
    # Face, then the hood: inner wall, rolled lip, outer wall back over the dash
    o = binnacle_outline()
    f = R["face"]
    g.add(np.c_[o, np.full(len(o), 0.006)], [(0, 0, 1)] * len(o), f.at_m(o[:, 0], o[:, 1]), [(0, i, i + 1) for i in range(1, len(o) - 1)])
    n = len(o)
    c = np.r_[np.arange(n), 0]
    d = unit(np.roll(o, -1, 0) - np.roll(o, 1, 0))
    nrm = np.stack([d[:, 1], -d[:, 0]], -1)
    lip = 0.016 + 0.046 * np.clip((o[:, 1] + 0.06) / 0.16, 0, 1) ** 1.3           # deep brow on top, shallow at the foot
    rows = ((0.0, 0.006, -1.0, 0.0), (0.004, lip - 0.004, -1.0, 0.15), (0.009, lip, 0.0, 1.0), (0.015, lip - 0.006, 1.0, 0.2), (0.017, -0.060, 1.0, 0.0))
    run = snap(np.r_[0, np.cumsum(np.linalg.norm(np.diff(o[c], axis=0), axis=1))] / R["pebble"].wm)
    P = np.stack([np.c_[(o + nrm * k)[c], np.broadcast_to(z, n)[c]] for k, z, *_ in rows])
    N = unit(np.stack([np.c_[nrm[c] * a, np.full(n + 1, b)] for *_, a, b in rows]))
    pe = R["pebble"]
    g.grid(P, N, np.stack([pe.uv(wave(run), np.full(n + 1, v)) for v in (0.05, 0.30, 0.36, 0.42, 0.95)]))
    tail = np.stack([P[-1], P[-1] * (0.93, 0.52, 1) + (0, -0.020, -0.190)])     # fairs the hood into the dash top behind it
    g.grid(tail, unit(np.stack([np.c_[nrm[c], np.full(n + 1, k)] for k in (0.0, -0.4)])), np.stack([pe.uv(wave(run), np.full(n + 1, v)) for v in (0.95, 0.05)]))
    for k, (x, y, r) in DIALS.items():
        with g.at(T(x, y, 0.006)):
            big = r > 0.05
            g.lathe([(r * 1.07, 0), (r * 1.05, 0.0065), (r * 1.00, 0.0072), (r * 0.965, 0.0005)][0 if big else 1:], 36 if big else 24, R["smoke"], sharp=70)
    with g.at(T(0, -0.084, 0.006)):
        for sx, sy, w, h in ((0, 1, 0.116, 0.0025), (0, -1, 0.116, 0.0025), (1, 0, 0.0025, 0.050), (-1, 0, 0.0025, 0.050)):
            with g.at(T(sx * 0.0568, sy * 0.0248)):
                g.box(w, h, 0.003, R["gloss"], skip="b")
    with g.at(T(0.236, -0.1135, 0.006)):                                         # trip reset stem
        g.lathe([(0.0055, 0), (0.0055, 0.003), (0.0026, 0.004), (0.0026, 0.012), (0, 0.0125)], 10, R["black"])

    # Everything else is placed in truck space
    back = np.linalg.inv(T(*GAUGE_ORIGIN) @ Rot(GAUGE_PITCH, "X"))
    with g.at(back):
        dash_body(g, pe)
        with g.at(T(*WHEEL_ORIGIN), Rot(WHEEL_PITCH, "X")):                     # column shroud and turn stalk
            g.lathe([(0.062, -0.300), (0.058, -0.110), (0.050, -0.060), (0.040, -0.045)], 14, pe)
            g.sweep(spline([(-0.050, 0.010, -0.085), (-0.110, 0.022, -0.078), (-0.170, 0.030, -0.070)], 3), (0.006, 0.006, 0.006, 0.007, 0.0085, 0.010, 0.0095), R["black"], 8)
        with g.at(T(-1.005, 1.665, -3.925), Rot(20, "Y"), Rot(-16, "X")):       # WAIT TO START / START
            g.pad(rrect(0.100, 0.215, 0.016, 3), -0.10, 0.0, pe, 0.006)
            with g.at(T(0, 0.012, 0)):
                g.pad(rrect(0.045, 0.150, 0.005, 3), 0.0, 0.003, R["black"], 0.001, front=R["start"])
        for sx in (-1, 1):                                                      # black moulded A-pillar grab handles
            px, dx = sx * 1.132, -sx * 0.052
            path = spline([(px, 1.800, -4.300), (px + dx * 0.9, 1.815, -4.262), (px + dx, 1.900, -4.255), (px + dx, 2.220, -4.255), (px + dx * 0.9, 2.305, -4.262), (px, 2.320, -4.300)], 2)
            g.sweep(path, 0.0165, R["rubber"], 8, rb=0.0200, up=(1, 0, 0))
            for y in (1.800, 2.320):
                with g.at(T(px + sx * 0.008, y, -4.305), Rot(-sx * 90, "Y")):
                    g.box(0.040, 0.075, 0.020, R["black"], 0.005, skip="b")

    kids = []
    for name, key, ln in (("Needle_RPM", "RPM", 0.80), ("Needle_MPH", "MPH", 0.80), ("Needle_Water", "WATER", 0.78), ("Needle_Air", "FRONT", 0.78), ("Needle_RearAir", "REAR", 0.78)):
        x, y, r = DIALS[key]
        k = Geo(mat)
        needle(k, r * ln, r * 0.16, r * 0.062 if r > 0.05 else r * 0.085, R["needle"])
        k.lathe([(r * 0.14, 0.0), (r * 0.12, 0.0040), (0, 0.0046)], 10, R["gloss"])
        kids.append(Node(name, k, T(x, y, 0.0080)))
    return Node("Pierce_DashCluster", g, T(*GAUGE_ORIGIN) @ Rot(GAUGE_PITCH, "X"), kids)


def dash_body(g, pe):
    """Dash top and front. Stands in for the cockpit shell's plain slab (x +-1.14, y 1.36-1.60), which would bury the lower dials: the front is
    cut down under the binnacle so its foot sits on the ledge."""
    full = [(-3.830, 1.360), (-3.830, 1.575), (-3.855, 1.600), (-4.330, 1.600)]                       # (z, y), front foot to windshield
    low = [(-3.830, 1.360), (-3.830, 1.482), (-3.850, 1.500), (-3.955, 1.506), (-3.995, 1.600), (-4.330, 1.600)]
    xl, xr = -0.958, -0.282
    for x0, x1, pr in ((-1.140, xl, full), (xl, xr, low), (xr, 1.140, full)):
        k = max(1, round((x1 - x0) / pe.wm))
        x = np.linspace(x0, x1, k + 1)
        for (za, ya), (zb, yb) in zip(pr, pr[1:]):
            P = np.stack([np.stack([x, np.full(k + 1, y), np.full(k + 1, z)], -1) for z, y in ((za, ya), (zb, yb))])
            n = unit((0, za - zb, yb - ya))
            g.grid(P, np.tile(n, (2, k + 1, 1)), pe.uv(np.tile(wave(np.arange(k + 1)), (2, 1)), np.array([[0.02] * (k + 1), [min(0.98, math.hypot(za - zb, yb - ya) / pe.hm)] * (k + 1)])))
    for x, s in ((xl, 1), (xr, -1)):                                            # cheeks of the cut-out
        g.poly([(x, y, z) for z, y in [full[2], full[1]] + low[1:5]], (s, 0, 0), pe)


def needle(g, tip, tail, w, rg):
    """Ridged pointer along +Y."""
    for sx in (-1, 1):
        P = [(sx * w / 2, -tail, 0), (0, -tail, 0.0022), (0, tip, 0.0012), (sx * w * 0.14, tip, 0)]
        g.add(P, [unit((sx * 0.5, 0, 1))] * 4, rg.uv(np.array([.2, .8, .8, .2]), np.array([.1, .1, .9, .9])), [(0, 1, 2), (0, 2, 3)])


def glass(mat):
    g = Geo(mat)
    o = binnacle_outline(-0.0005, 14)
    bow = 0.0165 + 0.004 * (1 - (o[:, 0] / 0.32) ** 2)
    g.add(np.c_[o, bow], unit(np.c_[o[:, 0] * 0.25, o[:, 1] * 0.1, np.ones(len(o))]), np.c_[o[:, 0] + 0.5, 0.5 - o[:, 1]], [(0, i, i + 1) for i in range(1, len(o) - 1)])
    return Node("Dash_GlassLens", g)


def steering_wheel(R, mat):
    """Two broad spokes, leather-wrapped rim, moulded horn pad, silver Pierce oval. Lies in its own xy plane, face toward +z."""
    g = Geo(mat)
    le = R["leather"]
    rim, seg, n = 0.235, 48, 10
    th, ph = np.linspace(0, TAU, seg + 1), np.linspace(0, TAU, n + 1)
    tt, pp = np.meshgrid(th, ph, indexing="ij")
    a, b = 0.0155 * (1 + 0.05 * np.cos(pp)), 0.0180                             # slightly deep section, like the real grip
    rr = rim + a * np.cos(pp)
    P = np.stack([rr * np.cos(tt), rr * np.sin(tt), b * np.sin(pp)], -1)
    N = unit(np.stack([np.cos(pp) * np.cos(tt) / 0.0155, np.cos(pp) * np.sin(tt) / 0.0155, np.sin(pp) / b], -1))
    g.grid(P, N, le.uv(wave(tt / TAU * 12), wave(pp / TAU * 2) * 0.9 + 0.05))
    # Pad and spokes as one lofted skin: half height h(u), crown z(u, v)
    m, k = 27, 7
    u, v = np.meshgrid(np.linspace(-1, 1, m), np.linspace(-1, 1, k), indexing="ij")
    au = np.abs(u)
    bell = lambda k: np.where(au < k, np.cos(np.minimum(au / k, 1) * math.pi / 2) ** 1.5, 0.0)
    half = 0.029 + 0.058 * bell(0.80) + 0.010 * np.clip((au - 0.80) / 0.2, 0, 1) ** 2
    mid = -0.012 - 0.022 * bell(0.85)
    x = 0.224 * u
    dome = np.sqrt(np.clip(1 - np.abs(v) ** 3.0, 0, 1))
    z = -0.006 + (0.012 + 0.031 * bell(0.86)) * dome
    P = np.stack([x, mid + half * v, z], -1)
    N = unit(np.cross(np.gradient(P, axis=0), np.gradient(P, axis=1)))
    N[:, 0] = unit(N[:, 0] * (1, 1, 0) + (0, -0.6, 0.35))
    N[:, -1] = unit(N[:, -1] * (1, 1, 0) + (0, 0.6, 0.35))
    across = wave(u * 13 / 8 + 2)                                               # folds land on columns of vertices
    g.grid(P, N, le.uv(across, P[..., 1] / 0.20 + 0.5))
    B = np.stack([np.stack([x[:, j], P[:, j, 1], np.full(m, -0.018)], -1) for j in (0, -1)], 1)
    for j, ny in ((0, -1), (1, 1)):                                             # skirt under each long edge
        e = np.stack([P[:, -j], B[:, j]], 1)
        g.grid(e, np.tile((0.0, ny, 0.0), (m, 2, 1)), le.uv(across[:, :2], np.tile((0.1, 0.25), (m, 1))))
    g.grid(B, np.tile((0.0, 0.0, -1.0), (m, 2, 1)), le.uv(across[:, :2], np.tile((0.1, 0.9), (m, 1))))
    with g.at(T(0, 0, -0.045)):
        g.lathe([(0.040, 0), (0.046, 0.030)], 16, R["black"])
    with g.at(T(0, -0.030, 0.0345)):
        g.pad(ellipse(0.0515, 0.0240, 26), -0.004, 0.0035, R["chrome"], 0.0022, front=R["emblem"])
    return Node("SteeringWheel_Pivot", None, T(*WHEEL_ORIGIN) @ Rot(WHEEL_PITCH, "X"), [Node("Pierce_SteeringWheel", g)])


CZ_W = 0.310
# Side profile of the pod (z, y): LCD face, rocker face, keypad slope
CZ_PROFILE = [(-0.235, 1.380), (-0.235, 1.790), (-0.118, 1.822), (-0.100, 1.815), (-0.018, 1.577), (0.055, 1.500), (0.195, 1.398), (0.198, 1.380)]


def slope(i):
    """Frame on a face of the pod: x across, y up the slope, z out."""
    (z0, y0), (z1, y1) = CZ_PROFILE[i + 1], CZ_PROFILE[i]
    L = math.hypot(z1 - z0, y1 - y0)
    m = np.eye(4)
    m[:3, 1] = (0, (y1 - y0) / L, (z1 - z0) / L)
    m[:3, 2] = np.cross((1, 0, 0), m[:3, 1])
    m[:3, 3] = (0, (y0 + y1) / 2, (z0 + z1) / 2)
    return m, L


def command_zone(R, mat):
    g = Geo(mat)
    pr, pe = np.array(CZ_PROFILE), R["pebble"]
    d = unit(np.diff(pr, axis=0))
    en = np.stack([d[:, 1], -d[:, 0]], -1)                                       # (z, y) normals, outward for this winding
    en *= np.sign((pr[:, 0] * np.roll(pr[:, 1], -1) - np.roll(pr[:, 0], -1) * pr[:, 1]).sum())
    b, w = 0.010, CZ_W / 2
    for i, e in enumerate(en):
        x = np.array([-w, -w + b, w - b, w])
        z = [[pr[i + k, 0] - (e[0] * b if j in (0, 3) else 0) for j in range(4)] for k in (0, 1)]
        y = [[pr[i + k, 1] - (e[1] * b if j in (0, 3) else 0) for j in range(4)] for k in (0, 1)]
        P = np.stack([np.stack([x, y[k], z[k]], -1) for k in (0, 1)])
        N = np.stack([np.stack([(sx, e[1] * c, e[0] * c) for sx, c in ((-1, 0), (0, 1), (0, 1), (1, 0))])] * 2)
        L = np.linalg.norm(pr[i + 1] - pr[i])
        g.grid(P, N, pe.uv(np.tile([0, .06, .94, 1], (2, 1)), np.array([[0.0] * 4, [min(1, L / pe.hm)] * 4])))
    mid = np.r_[pr, [(-0.05, 1.38)]]
    for sx in (-1, 1):                                                          # cheeks, fanned from inside the pod
        o = pr.copy()
        cz, cy = -0.120, 1.480
        o = np.array([p - unit(p - (cz, cy)) * b * 0.7 for p in o])
        P = np.r_[[(sx * w, cy, cz)], np.c_[np.full(len(o), sx * w), o[:, 1], o[:, 0]]]
        g.add(P, [(sx, 0, 0)] * len(P), pe.uv(wave((P[:, 2] + 0.3) / pe.wm), wave((P[:, 1] - 1.3) / pe.hm)), [(0, i, i + 1) for i in range(1, len(o))])

    m, L = slope(3)
    with g.at(m, T(0, -0.004, 0)):                                              # display, clipped remote
        g.pad(rrect(0.270, 0.235, 0.012, 4), -0.002, 0.014, R["pebble"], 0.004, front=R["cz"])
        sub = R["cz"]
        for i in range(5):
            x = -0.082 + 0.041 * i
            with g.at(T(x, -0.083, 0.014)):
                g.box(0.030, 0.030, 0.0035, R["black"], 0.0010, front=Crop(sub, x, -0.083, 0.030, 0.030), skip="b")
        with g.at(T(-0.090, 0.093, 0.020), Rot(-13, "Z"), Rot(8, "X")):
            g.box(0.100, 0.056, 0.015, R["black"], 0.004, front=R["remote"])
            with g.at(T(0, 0.018, -0.008)):
                g.box(0.040, 0.014, 0.010, R["steel"])
        anchor = Node("Anchor_GroundSpeed", None, np.linalg.inv(np.eye(4)) @ m @ T(0, -0.004, 0) @ T(-0.0770, 0.0340, 0.0152))
    m, L = slope(4)
    with g.at(m, T(0.004, 0.002, 0)):
        g.pad(rrect(0.270, 0.085, 0.006, 3), 0.0, 0.003, R["black"], 0.001, front=R["rockers"])
        for i in range(5):
            with g.at(T(-0.088 + 0.044 * i, 0.0105, 0.003), Rot(0, "Z")):
                rocker(g, R, "paddle" if i in (1, 2) else "paddle_lens", -0.0025 if i == 1 else 0.0025)
    m, L = slope(5)
    with g.at(m):
        with g.at(T(0.022, 0.0, 0)):
            g.pad(rrect(0.125, 0.165, 0.007, 3), 0.0, 0.007, pe, 0.002, front=R["allison"])
            for x, y in R["keys"]:
                with g.at(T(x, y - 0.001, 0.007)):
                    g.box(0.031, 0.021, 0.0022, R["black"], 0.0008, front=Crop(R["allison"], x, y - 0.001, 0.031, 0.021), skip="b")
        with g.at(T(0.1185, 0.052, 0.0006)):
            g.quad(0.045, 0.030, R["pumpdrive"])
        with g.at(T(-0.098, 0.020, 0)):                                         # yellow parking brake
            g.lathe([(0.0165, 0), (0.0150, 0.008), (0.0085, 0.010), (0.0085, 0.026)], 12, R["steel"])
            g.pad(ellipse(0.0215, 0.0215, 14), 0.024, 0.038, R["yellow"], 0.003, front=R["brakeknob"])
    return Node("Pierce_CommandZone_Console", g, T(*CZ_ORIGIN) @ Rot(CZ_YAW, "Y"), [anchor])


class Crop:
    """Part of a region, for a key whose legend is painted on the plate around it."""

    def __init__(s, rg, x, y, w, h):
        s.rg, s.x, s.y, s.wm, s.hm = rg, x, y, w, h

    def uv(s, fx, fy):
        return s.rg.at_m(s.x + (np.asarray(fx) - 0.5) * s.wm, s.y + (np.asarray(fy) - 0.5) * s.hm)

    def at_m(s, x, y):
        return s.rg.at_m(s.x + np.asarray(x), s.y + np.asarray(y))


def overhead(side, R, mat, leds):
    """Hammertone header, switch plate, six rockers, swivel map light on its underside. Origin on the plate's centre."""
    g = Geo(mat)
    ha, W = R["hammer"], 0.460
    xf = T(BANK_X[side], BANK_Y, BANK_Z) @ Rot(BANK_PITCH, "X")
    with g.at(np.linalg.inv(xf)):                                               # the header in truck space
        pr = np.array([(-3.800, 2.620), (-3.850, 2.606), (-3.945, 2.462), (-3.955, 2.458), (-4.138, 2.488), (-4.138, 2.620)])     # (z, y)
        x0, x1 = BANK_X[side] - W / 2, BANK_X[side] + W / 2
        for a, b in zip(pr, pr[1:]):
            n = np.array((0, -(a[0] - b[0]), (a[1] - b[1])))
            n = unit(n if n @ (0, *((a + b) / 2 - pr.mean(0))[::-1]) > 0 else -n)
            g.poly([(x0, *b[::-1]), (x1, *b[::-1]), (x1, *a[::-1]), (x0, *a[::-1])], n, ha)
        for x, s in ((x0, -1), (x1, 1)):
            g.poly([(x, y, z) for z, y in pr], (s, 0, 0), ha)
        out = -1 if side == "Left" else 1
        with g.at(T(BANK_X[side] - out * 0.125, 2.4735, -4.050), Rot(9.3, "X"), Rot(90, "X")):        # map light
            g.lathe([(0.052, 0), (0.049, 0.0045)], 22, R["black"])
            g.disc(0.049, 0.0045, R["maplight"], 22)
            with g.at(T(0, -0.006, 0.0045), Rot(18, "X")):
                g.lathe([(0.0285, -0.004), (0.0270, 0.008), (0.0195, 0.017), (0.0165, 0.010)], 14, R["black"])
                g.disc(0.0166, 0.010, R["lens"], 14)
        if side == "Left":
            with g.at(T(BANK_X[side] - 0.120, 2.4733, -4.050), Rot(9.3, "X"), Rot(90, "X"), T(0, 0, 0.001)):
                g.quad(0.060, 0.060 * 120 / 260, R["ev2"])
    g.pad(rrect(0.300, 0.105, 0.0075, 4), 0.003, 0.010, R["black"], 0.0015, front=R[side])
    for sx in (-1, 1):
        for sy in (-1, 1):
            with g.at(T(sx * 0.139, sy * 0.0405, 0.010)):
                g.lathe([(0.0052, 0), (0.0044, 0.0028), (0.0026, 0.0032), (0, 0.0012)], 6, R["screw"])
    kids = []
    for i, ((_, c), name) in enumerate(zip(BANKS[side], BANK_LEDS[side])):
        press = 0.0022 if i in ((0, 5) if side == "Left" else (4, 5)) else -0.0022
        x = BANK_X0 + BANK_PITCH_X * i
        with g.at(T(x, BANK_SW_Y, 0.010)):
            zs, ys = rocker(g, R, "paddle", press)
        k = Geo(leds[c])
        k.box(0.0142, 0.0102, 0.0016, FLAT, 0.0004, skip="b")
        y = 0.0125
        f = (y - ys[1]) / (ys[2] - ys[1])
        tilt = math.degrees(math.atan2(zs[2] - zs[1], ys[2] - ys[1]))
        kids.append(Node("LED_" + name, k, T(x, BANK_SW_Y + y, 0.010 + zs[1] + (zs[2] - zs[1]) * f - 0.0004) @ Rot(tilt, "X")))
    return Node("Overhead_SwitchBank_" + side, g, xf, kids)


class _Flat:
    wm = hm = 1.0

    def uv(s, fx, fy):
        return np.stack(np.broadcast_arrays(np.asarray(fx, float), 1 - np.asarray(fy, float)), -1)

    def at_m(s, x, y):
        return s.uv(np.asarray(x) + 0.5, np.asarray(y) + 0.5)


FLAT = _Flat()
MIRRORS = {"L": ((-1.472, 2.06, -3.932), 18.0), "R": ((1.468, 2.06, -3.928), -28.0)}          # the live glass engine9_controller.gd hangs up


def mirrors(R, mat, lens):
    """Black-faced split mirror head in a bright shell, IMG_3117: flat glass above, convex below, tube arm swept under the door."""
    g = Geo(mat)
    kids = []
    for key, (pos, yaw) in MIRRORS.items():
        s = -1 if key == "L" else 1
        xf = T(*pos) @ Rot(yaw, "Y")
        with g.at(xf, T(0, -0.085, 0)):
            o = np.r_[rrect(0.262, 0.655, 0.070, 5)]
            o[:, 1] = np.where(o[:, 1] > 0.2575, np.minimum(o[:, 1], 0.3275), o[:, 1])
            n = len(o)
            c = np.r_[np.arange(n), 0]
            nr = unit(np.stack([(np.roll(o, -1, 0) - np.roll(o, 1, 0))[:, 1], -(np.roll(o, -1, 0) - np.roll(o, 1, 0))[:, 0]], -1))
            run = np.linspace(0, 6, n + 1)
            for rg, rows in ((R["black"], ((-0.013, -0.006, 0, 1), (-0.011, 0.004, 0, 1), (0.0, 0.002, 1, 0.3))), (R["chrome"], ((0.0, 0.002, 1, 0.1), (-0.004, -0.030, 1, -0.2), (-0.050, -0.066, 0.5, -1)))):
                g.grid(np.stack([np.c_[(o + nr * k)[c], np.full(n + 1, z)] for k, z, *_ in rows]), unit(np.stack([np.c_[nr[c] * a, np.full(n + 1, b)] for *_, a, b in rows])),
                       np.stack([rg.uv(wave(run), np.full(n + 1, 0.2 + 0.3 * i)) for i in range(3)]))
            q = o - nr * 0.050
            g.add(np.c_[q, np.full(n, -0.066)], [(0, 0, -1)] * n, R["chrome"].uv(q[:, 0] + .5, q[:, 1] * .5 + .5), [(0, i, i + 1) for i in range(1, n - 1)])
            q = o - nr * 0.010
            g.add(np.c_[q, np.full(n, -0.009)], [(0, 0, 1)] * n, R["dark"].uv(q[:, 0] + .5, q[:, 1] + .5), [(0, i, i + 1) for i in range(1, n - 1)])
            with g.at(T(0, -0.1455, 0.0005)):                                    # bar between the two glasses
                g.box(0.240, 0.011, 0.004, R["black"], 0.001, skip="b")
        k = Geo(lens)
        w, h, sx, sy = 0.238, 0.164, 9, 5
        u, v = np.meshgrid(np.linspace(-1, 1, sx), np.linspace(-1, 1, sy), indexing="ij")
        pinch = np.where(v < -0.2, 1 - 0.20 * (np.maximum(-v - 0.2, 0) / 0.8) ** 2.2, 1.0)
        P = np.stack([u * w / 2 * pinch, v * h / 2, 0.006 * (1 - 0.5 * u ** 2 - 0.5 * v ** 2)], -1)
        k.grid(P, unit(np.stack([u * 0.10, v * 0.10, np.ones_like(u)], -1)), FLAT.uv(u / 2 + .5, v / 2 + .5))
        kids.append(Node(f"Mirror_Convex_{key}", k, xf @ T(0, -0.316, -0.002)))
        p0 = (xf @ (0, -0.400, -0.030, 1))[:3]
        end = np.array((s * 1.200, 1.345, -4.020))
        g.sweep(spline([p0, p0 + (0, -0.035, 0), p0 * 0.72 + end * 0.28 + (0, -0.055, 0), p0 * 0.28 + end * 0.72 + (0, -0.030, 0), end], 2), 0.0165, R["brushed"], 8)
    return Node("Mirrors_WestCoast", g, None, kids)


# --- pump panel -----------------------------------------------------------------------------------------------------------------------

def gauge_small(g, R, z, y, colour, dial, label):
    with g.at(T(z, y)):
        g.box(0.0580, 0.0590, 0.0035, R["plates"][tuple(colour)], skip="b")
        g.lathe([(0.0290, 0.0035), (0.0278, 0.0205), (0.0242, 0.0140)], 25, R["chrome"])
        g.disc(0.0243, 0.0140, R[dial], 25)
    with g.at(T(z, y - 0.0385)):                                                # pull handle: shaft, then its oval name plate
        g.lathe([(0.0058, 0), (0.0050, 0.0185)], 8, R["chrome"])
        with g.at(Rot(-4, "Z"), Rot(-8, "X")):
            g.pad(ellipse(0.0340, 0.0109, 18), 0.0165, 0.0235, R["chrome"], 0.0020, front=label, wall=False)


def valve_knob(g, R, z, y, colour):
    with g.at(T(z, y)):
        g.lathe([(0.0090, 0), (0.0165, 0.009), (0.0172, 0.017), (0.0140, 0.020)], 16, R["chrome"], lobes=8, deep=0.05)
        g.disc(0.0142, 0.0200, R["knobs"][tuple(colour)], 16)


def discharge(g, R, z, y, metal, k=1.0, out=0.0):
    """2.5 in. outlet with its cap on: bell, swivel collar, lugs, cap."""
    with g.at(T(z, y), np.diag((k, k, 1.0, 1.0))):
        g.lathe([(0.0440, 0), (0.0420, 0.008), (0.0335, 0.014), (0.0375, 0.029)], 20, R["chrome"])
        g.lathe([(0.0380, 0.029), (0.0385, 0.046), (0.0340, 0.049)], 20, R[metal])
        g.lathe([(0.0340, 0.049), (0.0355, 0.057), (0.0355, 0.071), (0.0310, 0.0765), (0, 0.0780)], 20, R["chrome"])
        for i in range(3):
            with g.at(Rot(30 + 120 * i, "Z"), T(0.0385, 0, 0.033)):
                g.box(0.010, 0.012, 0.012, R[metal], skip="b")
            with g.at(Rot(90 + 120 * i, "Z"), T(0.0355, 0, 0.058)):
                g.box(0.010, 0.010, 0.012, R["chrome"], skip="b")


def crosslay(g, R):
    """Upper left: hose bed end behind its black web net."""
    z0, z1, y0, y1 = Z0 + 0.012, 0.030, 0.219, 0.494
    zc, yc, w, h = (z0 + z1) / 2, (y0 + y1) / 2, z1 - z0, y1 - y0
    n = 7
    u, v = np.meshgrid(np.linspace(-1, 1, n), np.linspace(-1, 1, 2), indexing="ij")
    P = np.stack([zc + u * w / 2, yc + v * h / 2, 0.006 + 0.020 * (1 - u ** 4)], -1)
    g.grid(P, unit(np.stack([0.5 * u ** 3, 0 * u, np.ones_like(u)], -1)), R["bay"].uv(u / 2 + .5, v / 2 + .5))
    for x, yy, a, b, mt in ((zc, y1 + 0.003, w + 0.020, 0.010, "paint"), (zc, y0 - 0.004, w + 0.020, 0.010, "brushed"), (z0 - 0.005, yc, 0.011, h, "paint"), (z1 + 0.003, yc, 0.007, h, "brushed")):
        with g.at(T(x, yy)):
            g.box(a, b, 0.046, R[mt], 0.002, skip="b")
    bulge = lambda fu, fv: 0.034 + 0.014 * (1 - (2 * fu - 1) ** 2) * (1 - 0.5 * (2 * fv - 1) ** 2)
    for i in range(4):
        fu = 0.13 + 0.245 * i
        t = np.linspace(0, 1, 7)
        web(g, np.c_[z0 + fu * w + 0.006 * np.sin(t * 3 + i), y0 + t * h, bulge(fu, t)], 0.0105, (1, 0, 0), R["net"])
    for i in range(5):
        fv = 0.10 + 0.195 * i
        t = np.linspace(0, 1, 7)
        web(g, np.c_[z0 + t * w, y0 + fv * h + 0.006 * np.sin(t * 5 + 2 * i), bulge(t, fv) + 0.0015], 0.0105 if i % 4 else 0.016, (0, 1, 0), R["net"])
    for x, yy in ((zc + 0.020, y0 + 0.106 * h), (zc - 0.008, y0 + 0.895 * h)):
        with g.at(T(x, yy, 0.0520)):
            g.quad(0.040, 0.0085, R["bridge"])
    # Teal line flaked over the sill
    g.sweep(spline([(-0.045, 0.262, 0.020), (-0.046, 0.256, 0.058), (-0.046, 0.226, 0.066), (-0.043, 0.196, 0.050), (-0.042, 0.176, 0.030)], 2), 0.0225, R["hose_teal"], 11, rb=(0.0070, 0.0085, 0.0098, 0.0100, 0.0095, 0.0088, 0.0080, 0.0076, 0.0070), up=(0, 0, 1), power=3.0)


def web(g, p, w, across, rg):
    """Flat strap along a path."""
    a = np.asarray(across, float) * w / 2
    n = np.tile(unit(np.cross(across, p[-1] - p[0])), (len(p), 2, 1))
    n = n * np.sign(n[0, 0, 2])
    t = np.linspace(0, 4, len(p))
    g.grid(np.stack([p - a, p + a], 1), n, rg.uv(np.tile((0.1, 0.9), (len(p), 1)), np.stack([wave(t), wave(t)], 1)))


MASTERS = ((0.180, "master_in", "Needle_PumpIntake"), (0.325, "master_out", "Needle_PumpDischarge"))
MASTER_Y = 0.357
TRAY_X = 0.016                                                                  # the truck's own grab rail runs up behind the gauges


def gauge_tray(g, R):
    """Upper right: twin 6 in. master gauges in the tread-plate tray, polished light shield over them."""
    z0, z1 = 0.040, Z1 + 0.004
    zc, w = (z0 + z1) / 2, z1 - z0
    with g.at(T(zc, 0.348, TRAY_X)):
        g.quad(w, 0.264, R["brushed"])
    for z, dial, _ in MASTERS:
        with g.at(T(z, MASTER_Y, TRAY_X)):
            g.lathe([(0.0600, 0), (0.0600, 0.016), (0.0560, 0.022), (0.0465, 0.0170), (0.0462, 0.0110)], 40, R["chrome"])
            g.disc(0.0464, 0.0110, R[dial], 40)
    with g.at(T(0.2525, 0.2860, TRAY_X)):
        g.pad(rrect(0.040, 0.022, 0.004, 2), 0, 0.005, R["chrome"], 0.0015, front=R["master_light"])
    # Header: red cap, stainless brow, tilted shield
    with g.at(T(zc, 0.4975, 0)):
        g.box(w + 0.010, 0.014, 0.088, R["paint"], 0.003, skip="b")
    with g.at(T(zc, 0.4740, 0)):
        g.box(w, 0.034, 0.070, R["brushed"], 0.002, skip="b")
    with g.at(T(zc, 0.4470, 0.0700), Rot(-22, "X")):
        g.box(w - 0.020, 0.030, 0.0035, R["chrome"], 0.001)
    # Tray: floor, lip, two raked cheeks
    y0, y1, d = 0.226, 0.262, 0.088
    with g.at(T(zc, 0.246, d / 2), Rot(-90, "X")):
        g.tiles(w, d, R["tread"])
    with g.at(T(zc, 0.226, d / 2), Rot(90, "X")):
        g.quad(w, d, R["brushed"])
    for z, n in ((d, 1), (d - 0.004, -1)):
        with g.at(T(zc, (y0 + y1) / 2, z), Rot(0 if n > 0 else 180, "Y")):
            g.tiles(w + 0.004, y1 - y0, R["tread"])
    with g.at(T(zc, y1, d - 0.002), Rot(-90, "X")):
        g.quad(w + 0.004, 0.004, R["satin"])
    for z in (z0 - 0.002, z1 + 0.002):
        o = [(y0, 0), (y0, d), (y1 + 0.006, d), (0.378, 0.030), (0.386, 0)]
        for s in (-1, 1):
            g.poly([(z + s * 0.002, y, x) for y, x in o], (s, 0, 0), R["tread"])
        for a, b in zip(o[1:], o[2:]):
            n = (0, b[1] - a[1], a[0] - b[0])
            g.poly([(z - 0.002, *a), (z + 0.002, *a), (z + 0.002, *b), (z - 0.002, *b)], n if n[1] * 0.5 + n[2] > 0 else tuple(-np.array(n)), R["satin"])


def step_well(g, R):
    """Running board with the hose well let into it, E9 wheel chock, flaked LDH and its gate valve."""
    top, drop, x0, x1 = -0.530, 0.052, Z0 - 0.018, Z1 + 0.016                     # height of the board, depth of its apron
    d0, d1 = -0.050, 0.212                                                       # from behind the panel out to the nosing
    wz, wx = (-0.044, 0.440), (0.034, 0.158)
    tr, br = R["tread"], R["brushed"]
    with g.at(T(ZC, (FACE_Y0 + top) / 2, 0.003)):
        g.tiles(x1 - x0 - 0.02, FACE_Y0 - top, tr)
    flat = lambda a, b, c, d: ((a + b) / 2, (c + d) / 2, b - a, d - c)
    for cx, cd, w, h in (flat(x0, x1, d0, wx[0]), flat(x0, x1, wx[1], d1), flat(x0, wz[0], *wx), flat(wz[1], x1, *wx)):
        with g.at(T(cx, top, cd), Rot(-90, "X")):
            g.tiles(w, h, tr)
    with g.at(T((x0 + x1) / 2, top - drop / 2, d1)):
        g.tiles(x1 - x0, drop, tr)
    for x, s in ((x0, -1), (x1, 1)):
        g.poly([(x, top, d0), (x, top, d1), (x, top - drop, d1), (x, top - drop, d0)], (s, 0, 0), tr)
    with g.at(T((x0 + x1) / 2, top - drop, (d0 + d1) / 2), Rot(90, "X")):
        g.quad(x1 - x0, d1 - d0, br)
    # Well liner and the tapered pan that hangs under it
    dp, (a, b), (c, d) = 0.095, wz, wx
    ins = [((a, top, c), (b, top, c), (b, top - dp, c), (a, top - dp, c), (0, 0, 1)), ((a, top, d), (b, top, d), (b, top - dp, d), (a, top - dp, d), (0, 0, -1)),
           ((a, top, c), (a, top, d), (a, top - dp, d), (a, top - dp, c), (1, 0, 0)), ((b, top, c), (b, top, d), (b, top - dp, d), (b, top - dp, c), (-1, 0, 0)), ((a, top - dp, c), (b, top - dp, c), (b, top - dp, d), (a, top - dp, d), (0, 1, 0))]
    for *q, n in ins:
        g.poly(q, n, R["iron"])
    y0, y1, e = top - drop, top - dp - 0.030, 0.050
    for z, s in ((d + 0.012, 1), (c - 0.012, -1)):
        g.poly([(a - 0.02, y0, z), (b + 0.02, y0, z), (b - e, y1, z), (a + e, y1, z)], (0, 0, s), br)
    g.poly([(a + e, y1, c - 0.012), (b - e, y1, c - 0.012), (b - e, y1, d + 0.012), (a + e, y1, d + 0.012)], (0, -1, 0), br)
    for p, q, s in ((a - 0.02, a + e, -1), (b + 0.02, b - e, 1)):
        g.poly([(p, y0, c - 0.012), (p, y0, d + 0.012), (q, y1, d + 0.012), (q, y1, c - 0.012)], (s * (y0 - y1), -abs(q - p), 0), tr)
    # Chock: moulded urethane wedge, E9 on the face that looks out
    with g.at(T(-0.122, top, 0.132), Rot(-10, "Y")):
        o = np.array([(-0.060, 0), (0.060, 0), (0.060, 0.050), (0.046, 0.074), (-0.030, 0.082), (-0.052, 0.066)])
        with g.at(T(0, 0, -0.055)):
            g.pad(o, 0, 0.110, R["rubber"], 0.008, front=Crop(R["chock"], 0, -0.040, 0.120, 0.085))
        rope = [(0.010, 0.074, -0.030), (-0.010, 0.088, -0.004), (-0.036, 0.084, 0.026), (-0.030, 0.078, 0.062), (0.016, 0.082, 0.050), (0.052, 0.068, 0.030), (0.068, 0.030, 0.040), (0.074, 0.004, 0.058)]
        g.sweep(spline(rope, 2), 0.0042, R["rope"], 6)
    # LDH hanging from its outlet into the well, then flaked at both ends
    z, y = HOSE_OUTLET
    red = R["hose_red"]
    p = spline([(z, y - 0.004, 0.052), (z + 0.004, y - 0.032, 0.082), (z + 0.020, y - 0.100, 0.094), (z + 0.044, y - 0.170, 0.097), (z + 0.066, y - 0.215, 0.100), (z + 0.080, y - 0.248, 0.098)], 2)
    k = np.linspace(0, 1, len(p))
    g.sweep(p, 0.030 + 0.016 * np.clip(k * 2.2, 0, 1), red, 12, rb=0.029 - 0.019 * np.clip(k * 1.8, 0, 1), up=(0.1, 0.2, 1), power=2.3)
    fold = lambda x, r: spline([(x - r, top - 0.070, 0), (x - r * 0.95, top - 0.005, 0), (x, top + 0.030, 0), (x + r * 0.95, top - 0.005, 0), (x + r * 1.5, top - 0.070, 0)], 2)
    for x, r, dz in ((0.118, 0.026, 0.098), (0.392, 0.022, 0.096)):
        with g.at(T(0, 0, dz)):
            g.sweep(fold(x, r), 0.043, red, 10, rb=0.0095, up=(1, 0.1, 0), power=3.0)
    with g.at(T(0.462, top + 0.016, 0.100), Rot(18, "Z")):
        g.sweep(spline([(-0.040, -0.012, 0), (0.016, -0.010, 0), (0.030, 0.008, 0), (0.014, 0.026, 0), (-0.036, 0.022, 0)], 2), 0.043, red, 10, rb=0.0085, up=(0, 1, 0), power=3.0)
    with g.at(T(0.270, top - 0.045, 0.096)):                                    # gate valve lying in the well
        with g.at(Rot(90, "Y")):
            g.lathe([(0.034, -0.058), (0.034, -0.036), (0.026, -0.030), (0.026, 0.030), (0.034, 0.034), (0.034, 0.058)], 14, R["satin"])
        with g.at(Rot(-90, "X")):
            g.lathe([(0.018, 0.010), (0.018, 0.040), (0.027, 0.042), (0.027, 0.058), (0.022, 0.064), (0, 0.065)], 14, R["pewter"])
        g.sweep([(-0.024, 0.050, 0.004), (-0.085, 0.040, 0.012)], 0.0052, R["satin"], 7)
        ball(g, (-0.090, 0.039, 0.013), 0.0105, R["rubber"])


def ball(g, at, r, rg, seg=11):
    a = np.linspace(-math.pi / 2, math.pi / 2, 5)
    with g.at(T(*at)):
        g.lathe(np.c_[r * np.cos(a), r * np.sin(a)], seg, rg, sharp=80)


def wye(R, mat):
    """Waterous dual gated wye on the steamer: red casting, two screened 2.5 in. swivels, brass-capped valves with their levers thrown out."""
    g = Geo(mat)
    g.q = 0.72
    with g.at(PANEL):
        with g.at(T(0, 0, 0.020)):
            g.lathe([(0.0620, 0), (0.0620, 0.016), (0.0520, 0.019), (0.0460, 0.030), (0.0420, 0.060), (0.0250, 0.074), (0, 0.078)], 24, R["red"])
        for s in (-1, 1):
            with g.at(T(s * 0.020, -0.004, 0.062), Rot(s * 30, "Y"), Rot(6, "X")):
                with g.at(T(s * 0.022, 0, 0)):
                    g.lathe([(0.0370, -0.030), (0.0360, 0.022)], 16, R["red"])
                    g.pad(rrect(0.082, 0.082, 0.010, 3), 0.020, 0.033, R["red"], 0.002)
                    for a in (45, 135, 225, 315):
                        with g.at(T(0.0465 * math.cos(math.radians(a)), 0.0465 * math.sin(math.radians(a)), 0.033)):
                            g.lathe([(0.0055, 0), (0.0050, 0.0050), (0, 0.0056)], 7, R["satin"])
                    g.lathe([(0.0375, 0.033), (0.0340, 0.044)], 20, R["red"])
                    g.lathe([(0.0340, 0.042), (0.0385, 0.046), (0.0385, 0.074), (0.0300, 0.076), (0.0290, 0.056)], 20, R["iron"])
                    g.disc(0.0291, 0.0565, R["screen"], 20, dome=0.007)
                    for a in (20, 140, 260):
                        with g.at(Rot(a, "Z"), T(0.0395, 0, 0.056)):
                            g.box(0.012, 0.013, 0.015, R["iron"], skip="b")
            with g.at(T(s * 0.0400, 0.026, 0.076), Rot(-90, "X")):              # bonnet, brass cap, nut
                g.lathe([(0.0265, -0.012), (0.0255, 0.020)], 14, R["red"])
                g.lathe([(0.0255, 0.020), (0.0310, 0.022), (0.0315, 0.036), (0.0285, 0.042), (0.0070, 0.045)], 18, R["pewter"])
                g.lathe([(0.0070, 0.044), (0.0070, 0.050), (0, 0.0505)], 6, R["brass"])
            g.sweep([(s * 0.064, 0.052, 0.078), (s * 0.108, 0.038, 0.094)], 0.0048, R["satin"], 7)
            ball(g, (s * 0.112, 0.0367, 0.0955), 0.0100, R["black"])
    return Node("Waterous_Gated_Wye", g, T(0, PORT_STEAMER[1], PORT_STEAMER[0]))


def steamer_barrel(R, mat):
    """Bare 6 in. steamer, lip on the plane where ModularHoseSystem seats the supply coupling. Shown only while the wye is off."""
    g = Geo(mat)
    with g.at(PANEL):
        x = -PORT_X[0]
        g.lathe([(0.0570, 0.020), (0.0570, x - 0.024), (0.0620, x - 0.020), (0.0620, x), (0.0480, x), (0.0460, 0.040), (0, 0.040)], 16, R["satin"])
    return Node("Steamer_Barrel", g, T(0, PORT_STEAMER[1], PORT_STEAMER[0]))


def pump_panel(Rf, face_mat, R, mat, flood):
    face, g = Geo(face_mat), Geo(mat)
    g.q = 0.72
    with face.at(PANEL, T(ZC, (FACE_Y0 + FACE_Y1) / 2, 0.0)):
        face.quad(Z1 - Z0, FACE_Y1 - FACE_Y0, Rf["face"])
    kids = []
    with g.at(PANEL):
        W = Z1 - Z0
        with g.at(T(ZC, 0.0, -0.076)):                                          # steel module sunk into the body side, rubber seal round it
            g.box(W, 1.0, 0.0755, R["brushed"], skip="bf")
            with g.at(T(0, 0, 0.038)):
                g.box(W + 0.018, 1.018, 0.030, R["rubber"], skip="b")
        with g.at(T(ZC, 0.357, -0.0005)):
            g.quad(W, 0.286, R["brushed"])
        for z in (Z0 - 0.001, Z1 + 0.001):                                      # edge angles
            with g.at(T(z, (FACE_Y0 + FACE_Y1) / 2 - (0.0 if z < 0 else 0.0), 0)):
                g.box(0.010, FACE_Y1 - FACE_Y0, 0.012, R["satin"], 0.002, skip="b")
        crosslay(g, R)
        gauge_tray(g, R)
        for i, (z, c, _, _, dial) in enumerate(GAUGES_A):
            gauge_small(g, R, z, LIVE_GAUGE_Y, c, dial, R["ovals"][i])
        for i, (z, c, _, _, dial) in enumerate(GAUGES_B):
            gauge_small(g, R, z, GAUGE_B_Y, c, dial, R["ovals"][7 + i])
        for z in LIVE_GAUGE_Z:                                                  # glands the live T-handles slide through
            with g.at(T(z, LIVE_HANDLE_Y)):
                g.lathe([(0.0220, 0), (0.0180, 0.010), (0.0120, 0.018), (0.0078, 0.018)], 14, R["chrome"])
        for z in LIVE_KNOB_Z:
            with g.at(T(z, LIVE_KNOB_Y)):
                g.lathe([(0.0150, 0), (0.0130, 0.005), (0.0090, 0.008), (0.0062, 0.008)], 12, R["chrome"])
        for z, key, w, h, d in ((0.1970, "foam", 0.052, 0.052, 0.012), (0.2450, "sight", 0.030, 0.052, 0.010), (0.2960, "primer", 0.046, 0.0433, 0.006)):
            with g.at(T(z, 0.1870)):
                g.pad(rrect(w, h, 0.004, 2), 0, d, R["black"] if key != "primer" else R["brass"], 0.0015, front=R[key])
        with g.at(T(0.2960, 0.1840, 0.006)):
            g.lathe([(0.0050, 0), (0.0048, 0.009), (0, 0.010)], 10, R["black"])
        for z, y, c in VALVE_KNOBS:
            valve_knob(g, R, z, y, c)
        with g.at(T(0.2125, 0.0340)):                                           # master drain: raked lever on a boss
            g.lathe([(0.0080, 0), (0.0075, 0.012), (0, 0.013)], 10, R["satin"])
            with g.at(Rot(26, "Z"), T(0, 0, 0.011)):
                g.box(0.044, 0.0085, 0.007, R["satin"], 0.002)
        with g.at(T(0.2850, 0.0250)):
            g.lathe([(0.0058, 0), (0.0050, 0.0185)], 8, R["chrome"])
            g.pad(ellipse(0.0310, 0.0105, 18), 0.0165, 0.0235, R["chrome"], 0.0016, front=R["ovals"][10])
        with g.at(T(*RING_VALVE)):                                              # intake valve: yellow ring, steel bowl, crank knob
            g.lathe([(0.0440, 0), (0.0435, 0.014), (0.0395, 0.0155)], 32, R["yellow"])
            g.lathe([(0.0395, 0.0155), (0.0330, 0.0170), (0.0215, 0.0090), (0.0180, 0.0135)], 26, R["satin"])
            g.disc(0.0182, 0.0135, R["steamervalve"], 20)
            with g.at(T(-0.0300, 0.0160, 0.014)):
                g.lathe([(0.0042, 0), (0.0042, 0.006), (0.0062, 0.010), (0.0062, 0.024), (0, 0.026)], 8, R["chrome"])
        for (z, y, metal), k in zip(DISCHARGES, (1.0, 0.72, 1.0)):
            discharge(g, R, z, y, metal, k)
        for (z, y, _), k in zip(DISCHARGES, (-1.0, 0.72, 1.0)):                  # cap chains
            p = [(z + 0.030 * k, y - 0.020, 0.064), (z + 0.042 * k, y - 0.044, 0.048), (z + 0.048 * k, y - 0.030, 0.022), (z + 0.046 * k, y + 0.004, 0.004)]
            g.sweep(spline(p, 2), 0.0013, R["chrome"], 4, caps=False)
        with g.at(T(*HOSE_OUTLET), Rot(28, "X")):                               # LDH outlet: red adapter, grey Storz ring
            g.lathe([(0.0340, -0.012), (0.0330, 0.022)], 18, R["red"])
            g.lathe([(0.0330, 0.020), (0.0395, 0.023), (0.0395, 0.046), (0.0340, 0.050), (0.0280, 0.050)], 18, R["iron"])
        with g.at(T(*PORT_STEAMER)):                                            # steamer port flange: wears the wye, or the bare barrel
            g.lathe([(0.0880, 0), (0.0860, 0.010), (0.0640, 0.014), (0.0600, 0.026), (0.0500, 0.028), (0.0480, 0.018), (0, 0.018)], 28, R["satin"])
        step_well(g, R)
    lamp = Geo(flood)
    with lamp.at(PANEL, T((0.040 + Z1) / 2, 0.4560, 0.040), Rot(90, "X")):
        lamp.box(0.340, 0.022, 0.008, FLAT, 0.002, skip="b")
    for z, _, name in MASTERS:
        k = Geo(mat)
        with k.at(PANEL):
            needle(k, 0.0350, 0.0150, 0.0052, R["black"])
            k.lathe([(0.0052, 0), (0.0048, 0.0036), (0, 0.0042)], 12, R["black"])
        kids.append(Node(name, k, T(-0.0130 - TRAY_X, MASTER_Y, z)))
    return Node("PumpPanel_A171_Real", [face, g], T(*PUMP_ORIGIN), kids + [wye(R, mat), steamer_barrel(R, mat), Node("PumpPanel_TaskLight", lamp)])


# =====================================================================================================================================
# 5. ASSEMBLY, GLB, AUDIT
# =====================================================================================================================================

PLAIN = {                                                                       # untextured: base colour, metallic, roughness, emission
    "E9V17_Glass": dict(c=(0.55, 0.60, 0.64, 0.07), m=0.0, r=0.04, blend=True),
    "E9V17_LED_Green": dict(c=(0.05, 0.34, 0.16, 1), m=0.0, r=0.18, e=(0.03, 0.30, 0.12)),
    "E9V17_LED_Red": dict(c=(0.42, 0.03, 0.05, 1), m=0.0, r=0.18, e=(0.36, 0.02, 0.03)),
    "E9V17_LED_Amber": dict(c=(0.45, 0.26, 0.03, 1), m=0.0, r=0.18, e=(0.36, 0.18, 0.01)),
    "E9V17_LED_Blue": dict(c=(0.04, 0.22, 0.42, 1), m=0.0, r=0.18, e=(0.02, 0.18, 0.36)),
    "E9V17_MirrorGlass": dict(c=(0.62, 0.68, 0.72, 1), m=1.0, r=0.03),
    "Pump_TaskLight_Lens": dict(c=(0.96, 0.98, 1.0, 1), m=0.0, r=0.10, e=(1.0, 1.0, 0.96)),
}


def build():
    atlases, regions = {}, {}
    for key, f in (("dash", atlas_dash), ("cab", atlas_cab), ("face", atlas_face), ("parts", atlas_parts)):
        atlases[key], regions[key] = f()
    name = {k: a.name for k, a in atlases.items()}
    led = {"G": "E9V17_LED_Green", "R": "E9V17_LED_Red", "A": "E9V17_LED_Amber", "B": "E9V17_LED_Blue"}
    dash = dash_cluster(regions["dash"], name["dash"])
    dash.kids.append(glass("E9V17_Glass"))
    for k, c in (("Code3", "R"), ("Opticom", "G"), ("Siren", "A"), ("Park", "R"), ("Air", "G"), ("Water", "B")):
        g = Geo(led[c])
        g.box(0.0200, 0.0065, 0.0022, FLAT, 0.0005, skip="b")
        dash.kids.append(Node("LED_TT_" + k, g, T(*TELLTALES[k], 0.006)))
    nodes = [dash, steering_wheel(regions["cab"], name["cab"]), command_zone(regions["dash"], name["dash"])]
    nodes += [overhead(s, regions["cab"], name["cab"], led) for s in ("Left", "Right")]
    nodes += [mirrors(regions["cab"], name["cab"], "E9V17_MirrorGlass"), pump_panel(regions["face"], name["face"], regions["parts"], name["parts"], "Pump_TaskLight_Lens")]
    return nodes, {a.name: a.maps() for a in atlases.values()}


def png(a):
    """8-bit RGB, each row with whichever of Sub and Up packs better."""
    h, w, _ = a.shape
    sub = a.copy()
    sub[:, 1:] -= a[:, :-1]
    up = a.copy()
    up[1:] -= a[:-1]
    cost = [np.abs(x.astype(np.int8).astype(int)).sum((1, 2)) for x in (sub, up)]
    pick = cost[1] < cost[0]
    raw = np.concatenate([np.where(pick, 2, 1).astype(np.uint8)[:, None], np.where(pick[:, None], up.reshape(h, -1), sub.reshape(h, -1))], 1)
    chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw.tobytes(), 7)) + chunk(b"IEND", b"")


def quat(R):
    w = math.sqrt(max(0, 1 + R[0, 0] + R[1, 1] + R[2, 2])) / 2
    q = np.array([math.copysign(math.sqrt(max(0, 1 + R[i, i] - R[j, j] - R[k, k])) / 2, R[k, j] - R[j, k]) for i, j, k in ((0, 1, 2), (1, 2, 0), (2, 0, 1))] + [w])
    return [float(v) for v in q / np.linalg.norm(q)]


def glb(nodes, maps):
    buf = bytearray()
    J = {"asset": {"version": "2.0", "generator": "build_v17_engine9_pierce_cab.py"}, "scene": 0, "scenes": [{"name": "v17_engine9_pierce_cab", "nodes": []}], "nodes": [], "meshes": [], "materials": [], "accessors": [],
         "bufferViews": [], "images": [], "textures": [], "samplers": [{"magFilter": 9729, "minFilter": 9987, "wrapS": 33071, "wrapT": 33071}]}

    def view(b, target=None):
        while len(buf) % 4:
            buf.append(0)
        J["bufferViews"].append({"buffer": 0, "byteOffset": len(buf), "byteLength": len(b), **({"target": target} if target else {})})
        buf.extend(b)
        return len(J["bufferViews"]) - 1

    def acc(a, ctype, kind, target, bounds=False):
        J["accessors"].append({"bufferView": view(a.tobytes(), target), "componentType": ctype, "count": len(a), "type": kind})
        if bounds:
            J["accessors"][-1].update(min=[float(v) for v in a.min(0)], max=[float(v) for v in a.max(0)])
        return len(J["accessors"]) - 1

    mats = {}
    for name, m in maps.items():
        tx = {}
        for k, a in m.items():
            J["images"].append({"name": f"{name}_{k}", "mimeType": "image/png", "bufferView": view(png(a))})
            J["textures"].append({"sampler": 0, "source": len(J["images"]) - 1})
            tx[k] = {"index": len(J["textures"]) - 1}
        d = {"name": name, "pbrMetallicRoughness": {"baseColorTexture": tx["albedo"], "metallicRoughnessTexture": tx["orm"], "metallicFactor": 1.0, "roughnessFactor": 1.0}, "normalTexture": tx["normal"]}
        if "emission" in tx:
            d.update(emissiveTexture=tx["emission"], emissiveFactor=[1.0, 1.0, 1.0])
        mats[name] = len(J["materials"])
        J["materials"].append(d)
    for name, p in PLAIN.items():
        d = {"name": name, "pbrMetallicRoughness": {"baseColorFactor": list(p["c"]), "metallicFactor": p["m"], "roughnessFactor": p["r"]}}
        if "e" in p:
            d["emissiveFactor"] = list(p["e"])
        if p.get("blend"):
            d["alphaMode"] = "BLEND"
        mats[name] = len(J["materials"])
        J["materials"].append(d)

    def put(n):
        d, i = {"name": n.name}, len(J["nodes"])
        J["nodes"].append(d)
        if n.geo:
            pr = []
            for g in n.geo if isinstance(n.geo, list) else [n.geo]:
                P, N, uv, F = g.mesh()
                wide = len(P) > 65535
                pr.append({"attributes": {"POSITION": acc(P.astype("<f4"), 5126, "VEC3", 34962, True), "NORMAL": acc(N.astype("<f4"), 5126, "VEC3", 34962), "TEXCOORD_0": acc(uv.astype("<f4"), 5126, "VEC2", 34962)},
                           "indices": acc(F.astype("<u4" if wide else "<u2").reshape(-1), 5125 if wide else 5123, "SCALAR", 34963), "material": mats[g.mat]})
            d["mesh"] = len(J["meshes"])
            J["meshes"].append({"name": n.name, "primitives": pr})
        if np.abs(n.xf[:3, 3]).max() > 1e-9:
            d["translation"] = [round(float(v), 7) for v in n.xf[:3, 3]]
        if np.abs(n.xf[:3, :3] - np.eye(3)).max() > 1e-9:
            d["rotation"] = quat(n.xf[:3, :3])
        kids = [put(k) for k in n.kids]
        if kids:
            d["children"] = kids
        return i

    J["scenes"][0]["nodes"] = [put(n) for n in nodes]
    while len(buf) % 4:
        buf.append(0)
    J["buffers"] = [{"byteLength": len(buf)}]
    js = json.dumps(J, separators=(",", ":")).encode()
    js += b" " * (-len(js) % 4)
    return struct.pack("<III", 0x46546C67, 2, 28 + len(js) + len(buf)) + struct.pack("<II", len(js), 0x4E4F534A) + js + struct.pack("<II", len(buf), 0x004E4942) + bytes(buf)


REQUIRED = ["Pierce_DashCluster", "Needle_RPM", "Needle_MPH", "Needle_Water", "Needle_Air", "Dash_GlassLens", "Pierce_SteeringWheel", "Pierce_CommandZone_Console", "Overhead_SwitchBank_Left", "Overhead_SwitchBank_Right",
            "Mirrors_WestCoast", "PumpPanel_A171_Real", "Needle_PumpIntake", "Needle_PumpDischarge", "Waterous_Gated_Wye", "Steamer_Barrel"] + ["LED_" + n for s in BANK_LEDS.values() for n in s] + ["LED_TT_" + n for n in TELLTALES]


def unpng(b):
    """Decodes what png() writes."""
    w, h = struct.unpack(">II", b[16:24])
    o, z = 8, b""
    while o < len(b):
        n, t = struct.unpack(">I4s", b[o:o + 8])
        z += b[o + 8:o + 8 + n] if t == b"IDAT" else b""
        o += 12 + n
    raw = np.frombuffer(zlib.decompress(z), np.uint8).reshape(h, 1 + 3 * w)
    out = np.zeros((h, w, 3), np.uint8)
    for y in range(h):
        r = raw[y, 1:].reshape(w, 3)
        out[y] = np.cumsum(r, 0, dtype=np.uint8) if raw[y, 0] == 1 else r + (out[y - 1] if y else 0)
    return out


def audit(data):
    """Reads the finished bytes back. Returns (report lines, problems)."""
    n = struct.unpack("<I", data[12:16])[0]
    J, B = json.loads(data[20:20 + n]), data[28 + n:]
    bad, rows, total, surfaces = [], [], 0, 0

    def arr(i):
        a = J["accessors"][i]
        v = J["bufferViews"][a["bufferView"]]
        k = {"SCALAR": 1, "VEC2": 2, "VEC3": 3}[a["type"]]
        r = np.frombuffer(B, {5123: "<u2", 5125: "<u4", 5126: "<f4"}[a["componentType"]], a["count"] * k, v["byteOffset"])
        return r.reshape(-1, k) if k > 1 else r
    names = [d["name"] for d in J["nodes"]]
    bad += [f"missing node {r}" for r in REQUIRED if r not in names]
    bad += [f"duplicate node name {x}" for x in {x for x in names if names.count(x) > 1}]
    for d in J["nodes"]:
        if "mesh" not in d:
            rows.append((d["name"], 0, 0, "-"))
            continue
        tr, used, lo, hi = 0, [], np.full(3, 9e9), np.full(3, -9e9)
        for p in J["meshes"][d["mesh"]]["primitives"]:
            P, N, U = (arr(p["attributes"][k]).astype(float) for k in ("POSITION", "NORMAL", "TEXCOORD_0"))
            F = arr(p["indices"]).reshape(-1, 3).astype(int)
            X = np.cross(P[F[:, 1]] - P[F[:, 0]], P[F[:, 2]] - P[F[:, 0]])
            area = np.linalg.norm(X, axis=1) / 2
            deg = int((area < 1e-10).sum() + ((F[:, 0] == F[:, 1]) | (F[:, 1] == F[:, 2]) | (F[:, 0] == F[:, 2])).sum())
            wrong = int(((X * N[F].sum(1)).sum(1) < 0).sum())
            key = np.sort(F, 1)
            dup = len(key) - len(np.unique(key, axis=0))
            for what, k in (("degenerate faces", deg), ("faces wound against their normals", wrong), ("doubled faces", dup), ("bad normals", int((np.abs(np.linalg.norm(N, axis=1) - 1) > 1e-3).sum())),
                            ("UVs off the sheet", int(((U < -1e-6) | (U > 1 + 1e-6)).any(1).sum())), ("non-finite numbers", int((~np.isfinite(P)).sum() + (~np.isfinite(N)).sum() + (~np.isfinite(U)).sum()))):
                if k:
                    bad.append(f"{d['name']}: {k} {what}")
            tr += len(F)
            surfaces += 1
            used.append(J["materials"][p["material"]]["name"])
            lo, hi = np.minimum(lo, P.min(0)), np.maximum(hi, P.max(0))
        total += tr
        rows.append((d["name"], tr, len(used), ", ".join(used)))
    if not TRIS[0] <= total <= TRIS[1]:
        bad.append(f"{total} triangles, outside {TRIS[0]}-{TRIS[1]}")
    tex = []
    for im in J["images"]:
        v = J["bufferViews"][im["bufferView"]]
        a = unpng(B[v["byteOffset"]:v["byteOffset"] + v["byteLength"]])
        mean, std = a.mean(), a.std()
        tex.append((im["name"], a.shape, mean, std, v["byteLength"]))
        if a.shape != (S, S, 3):
            bad.append(f"{im['name']} is {a.shape}")
        if std < 1.0 or (mean < 8 and "emission" not in im["name"]) or a.max() < 60:
            bad.append(f"{im['name']} is blank or black (mean {mean:.1f}, spread {std:.1f})")
    return rows, total, surfaces, tex, bad


# =====================================================================================================================================
# 6. PREVIEW: a small textured z-buffer renderer, so the asset can be looked at without Blender or Godot
# =====================================================================================================================================

def flatten(nodes, M=None, skip=()):
    out = []
    for n in nodes:
        if n.name in skip:
            continue
        X = (np.eye(4) if M is None else M) @ n.xf
        for g in (n.geo if isinstance(n.geo, list) else [n.geo]) if n.geo else []:
            P, N, uv, F = g.mesh()
            out.append((P @ X[:3, :3].T + X[:3, 3], N @ X[:3, :3].T, uv, F, g.mat))
        out += flatten(n.kids, X, skip)
    return out


def sky(d):
    """Soft studio for the reflections: bright strip overhead, darker ground."""
    y = d[..., 1]
    return (0.30 + 0.38 * np.clip(y + 0.15, 0, 1) + 0.55 * np.exp(-((y - 0.55) / 0.16) ** 2) + 0.16 * np.exp(-((d[..., 0] * 0.6 + d[..., 2] * 0.8 - 0.35) / 0.20) ** 2) - 0.14 * np.clip(-y, 0, 1))[..., None]


def view(parts, maps, eye, target, fov, W, H, near=0.04, ss=2, glow=1.0):
    W, H = W * ss, H * ss
    eye = np.asarray(eye, float)
    f = unit(np.asarray(target, float) - eye)
    r = unit(np.cross(f, (0, 1, 0)))
    R = np.stack([r, np.cross(r, f), -f])
    k = H / 2 / math.tan(math.radians(fov) / 2)
    Z = np.full((H, W), np.inf)
    gb = np.zeros((H, W, 8))                                                     # material, u, v, nx ny nz, facing, lit
    names = list(maps) + list(PLAIN)
    tang = {}
    for mi, (P, N, uv, F, mat) in enumerate(parts):
        if PLAIN.get(mat, {}).get("blend"):
            continue
        V = (P - eye) @ R.T
        z = -V[:, 2]
        sx, sy = V[:, 0] / np.maximum(z, 1e-6) * k + W / 2, H / 2 - V[:, 1] / np.maximum(z, 1e-6) * k
        for t in F:
            zz = z[t]
            if zz.min() < near:
                continue
            x, y = sx[t], sy[t]
            x0, x1, y0, y1 = int(max(x.min(), 0)), int(min(x.max() + 1, W)), int(max(y.min(), 0)), int(min(y.max() + 1, H))
            d = (x[1] - x[0]) * (y[2] - y[0]) - (x[2] - x[0]) * (y[1] - y[0])
            if x1 <= x0 or y1 <= y0 or d >= 0:                                    # back faces culled, as in the engine
                continue
            gx, gy = np.arange(x0, x1) + 0.5, (np.arange(y0, y1) + 0.5)[:, None]
            b = ((gx - x[0]) * (y[2] - y[0]) - (gy - y[0]) * (x[2] - x[0])) / d
            c = ((gy - y[0]) * (x[1] - x[0]) - (gx - x[0]) * (y[1] - y[0])) / d
            a = 1 - b - c
            m = (a >= 0) & (b >= 0) & (c >= 0)
            if not m.any():
                continue
            w = np.stack([a / zz[0], b / zz[1], c / zz[2]], -1)
            iz = w.sum(-1)
            dep = 1 / np.where(iz > 0, iz, 1)
            m &= dep < Z[y0:y1, x0:x1]
            if not m.any():
                continue
            w = (w / iz[..., None])[m]
            Z[y0:y1, x0:x1][m] = dep[m]
            o = np.empty((len(w), 8))
            o[:, 0] = names.index(mat) + 1
            o[:, 1:3] = w @ uv[t]
            o[:, 3:6] = w @ N[t]
            E = np.linalg.lstsq(np.stack([uv[t[1]] - uv[t[0]], uv[t[2]] - uv[t[0]]]), np.stack([P[t[1]] - P[t[0]], P[t[2]] - P[t[0]]]), rcond=None)[0] if mat in maps else np.zeros((2, 3))
            tang[len(tang) + 1] = unit(E[0]) if np.linalg.norm(E[0]) else np.array((1.0, 0, 0))
            o[:, 6], o[:, 7] = len(tang), dep[m]
            gb[y0:y1, x0:x1][m] = o
    img = np.ones((H, W, 3)) * (0.62, 0.67, 0.72) * np.linspace(1.05, 0.85, H)[:, None, None]
    gy, gx = np.mgrid[0:H, 0:W] + 0.5
    ray = unit(np.stack([(gx - W / 2) / k, (H / 2 - gy) / k, -np.ones((H, W))], -1) @ R)
    TT = np.array([(1, 0, 0)] + [tang[i] for i in range(1, len(tang) + 1)], float)
    for i, name in enumerate(names):
        m = gb[..., 0] == i + 1
        if not m.any():
            continue
        q, n = gb[m], unit(gb[m][:, 3:6])
        if name in maps:
            t = maps[name]
            X, Y = (np.clip(q[:, 1] * S, 0, S - 1)).astype(int), (np.clip(q[:, 2] * S, 0, S - 1)).astype(int)
            alb, orm, nm = (t["albedo"][Y, X] / 255.0) ** 2.2, t["orm"][Y, X] / 255.0, t["normal"][Y, X] / 127.5 - 1
            emi = (t["emission"][Y, X] / 255.0) ** 2.2 if "emission" in t else 0.0
            ta = TT[q[:, 6].astype(int)]
            ta = unit(ta - n * (ta * n).sum(1, keepdims=True))
            bi = np.cross(n, ta)
            n = unit(ta * nm[:, :1] + bi * nm[:, 1:2] + n * nm[:, 2:])
            ro, me = orm[:, 1:2], orm[:, 2:]
        else:
            p = PLAIN[name]
            alb, emi = np.tile(p["c"][:3], (len(q), 1)), np.tile(p.get("e", (0, 0, 0)), (len(q), 1)) * 1.5
            ro, me = np.full((len(q), 1), p["r"]), np.full((len(q), 1), p["m"])
        v = -ray[m]
        nv = np.clip((n * v).sum(1, keepdims=True), 0.02, 1)
        sun = np.clip(n @ unit((-0.45, 0.75, 0.50)), 0, 1)[:, None]
        refl = 2 * nv * n - v
        env = sky(refl) * (1 - ro) + (0.34 + 0.22 * n[:, 1:2]) * ro
        F0 = 0.04 * (1 - me) + alb * me
        Fr = F0 + (np.maximum(1 - ro, F0) - F0) * (1 - nv) ** 5
        h = unit(unit((-0.45, 0.75, 0.50)) + v)
        sp = np.clip((n * h).sum(1, keepdims=True), 0, 1) ** (2 / np.maximum(ro, 0.08) ** 2)
        img[m] = (alb * (1 - me) * (0.42 + 0.16 * n[:, 1:2] + 0.85 * sun) + Fr * (env * 1.25 + sp * 0.9) + emi * glow) ** (1 / 2.2)
    return (np.clip(img, 0, 1).reshape(H // ss, ss, W // ss, ss, 3).mean((1, 3)) * 255 + 0.5).astype(np.uint8)


EYE = (-0.62, 2.06, -3.26)
PX, PY, PZ = PUMP_ORIGIN
SHOTS = {
    "cab_driver_view": (EYE, (-0.52, 1.70, -4.0), 62, 1280, 800),
    "cab_dash_close": ((-0.62, 1.95, -3.40), (-0.62, 1.645, -3.92), 50, 1280, 700),
    "cab_dash_face": ((-0.62, 1.82, -3.38), (-0.62, 1.642, -3.92), 48, 1400, 640),
    "cab_wheel": (EYE, (-0.62, 1.62, -3.66), 52, 1000, 900),
    "cab_command_zone": ((-0.42, 1.90, -3.28), (-0.155, 1.62, -3.82), 42, 1000, 1000),
    "cab_overhead_left": ((-0.80, 2.24, -3.45), (-0.83, 2.515, -3.93), 46, 1280, 700),
    "cab_overhead_right": ((0.40, 2.24, -3.45), (0.47, 2.515, -3.93), 46, 1280, 700),
    "cab_mirror": (EYE, (-1.45, 1.93, -3.93), 42, 800, 1000),
    "pump_front": ((PX - 2.30, PY + 0.02, PZ + 0.14), (PX, PY - 0.06, PZ + 0.14), 36, 1000, 1400),
    "pump_operator": ((PX - 1.14, PY + 0.04, PZ + 0.18), (PX, PY - 0.02, PZ + 0.14), 45, 1100, 1100),
    "pump_gauges": ((PX - 0.62, PY + 0.14, PZ + 0.10), (PX, PY + 0.09, PZ + 0.10), 42, 1400, 1000),
    "pump_wye": ((PX - 0.60, PY - 0.20, PZ + 0.16), (PX, PY - 0.35, PZ + 0.14), 44, 1200, 900),
    "pump_step": ((PX - 0.95, PY - 0.05, PZ + 0.05), (PX - 0.10, PY - 0.52, PZ + 0.14), 44, 1300, 900),
    "pump_quarter": ((PX - 1.50, PY + 0.35, PZ - 0.95), (PX, PY - 0.05, PZ + 0.14), 44, 1000, 1200),
}


def render(nodes, maps, out, only=None):
    out.mkdir(parents=True, exist_ok=True)
    cab, pump = flatten(nodes[:-1]), flatten(nodes[-1:], skip=("Steamer_Barrel",))           # the game shows it only without the wye
    for name, (eye, tgt, fov, w, h) in SHOTS.items():
        if only and not any(o in name for o in only):
            continue
        (out / f"v17_e9_{name}.png").write_bytes(png(view(cab if name.startswith("cab") else pump, maps, eye, tgt, fov, w, h)))
        print("  rendered", out / f"v17_e9_{name}.png")
    if not only:
        for n, m in maps.items():
            (out / f"{n}_albedo.png").write_bytes(png(m["albedo"]))


def main(argv):
    opt = lambda k: argv[argv.index(k) + 1] if k in argv else None
    nodes, maps = build()
    data = glb(nodes, maps)
    rows, total, surfaces, tex, bad = audit(data)
    print(f"{'node':<32}{'tris':>7}{'surf':>6}  material")
    for name, n, s, m in rows:
        print(f"{name:<32}{n:>7}{s:>6}  {m}")
    led = [n for n, *_ in rows if n.startswith("LED_")]
    print(f"{'TOTAL':<32}{total:>7}{surfaces:>6}  budget {TRIS[0]}-{TRIS[1]} tris, {len(led)} LED lenses drawn as one MultiMesh")
    for name, sh, mean, std, size in tex:
        print(f"  {name:<28}{sh[1]}x{sh[0]}  mean {mean:6.1f}  spread {std:5.1f}  {size / 1e6:5.2f} MB")
    print(f"  GLB {len(data) / 1e6:.1f} MB")
    for b in bad:
        print("  PROBLEM:", b)
    print("AUDIT", "FAILED" if bad else "PASSED: 0 degenerate faces, no black or blank textures")
    if bad:
        return 1
    if opt("--render"):
        render(nodes, maps, Path(opt("--render")), (opt("--only") or "").split(",") if opt("--only") else None)
    elif "--dry-run" in argv:
        print("dry run: nothing written")
    else:
        out = Path(opt("--out") or OUT_GLB)
        out.write_bytes(data)
        print("wrote", out)
    return 0


if __name__ == "__main__":
    args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    code = main(args)
    if code:
        sys.exit(code)
