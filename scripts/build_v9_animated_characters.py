#!/usr/bin/env python3
"""
V9 ARTICULATED CHARACTERS - limb-split pedestrians, dogs, cats, crows & cyclists (Blender 5.3)
------------------------------------------------------------------------------------------------
Run:
  /Applications/Blender.app/Contents/MacOS/Blender --background --python scripts/build_v9_animated_characters.py
  (append `-- --preview out.png` for a rendered contact sheet)

Outputs (godot_sim/assets_v4/):
  anim_pedestrian_casual.glb  Body, Head{Hair_Short, Hair_Long, Beanie}, Arm_L/R > Forearm_L/R, Leg_L/R > Shin_L/R, Backpack
  anim_dog_trotting.glb       Body, Head, Tail, Leg_FL/FR/BL/BR
  anim_stray_cat.glb          Body, Head, Tail, Leg_FL/FR/BL/BR
  anim_crow_ground.glb        Body, Head, Wing_L/R
  anim_cyclist_pedaling.glb   Body, Bike_Frame, Head, Wheel_F/R, Crank_Pedals, Leg_L/R > Shin_L/R

Conventions:
  * Real metres, feet/tyres at z = 0, every character FACES Blender +Y (= Godot -Z). _L is -X, _R is +X.
  * Every moving part is its own object whose ORIGIN IS THE JOINT, so Godot only has to rotate the node:
    +rotation.x swings a hanging limb forward, and bends an elbow; -rotation.x bends a knee.
  * Left/right limbs share one mesh, and material names (Jacket, Pants, FurMain, ...) are the tint slots that
    living_npcs.gd overrides per outfit / coat.

The script re-imports every GLB and exits non-zero if a joint node is missing or a pivot has moved.
"""

import math
import sys
import traceback
from pathlib import Path

import bmesh
import bpy
from mathutils import Matrix, Vector

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "godot_sim" / "assets_v4"
TAU = math.tau

# name: (linear-ish base colour, roughness, metallic)
MATERIALS = {
    "Skin": ((0.62, 0.40, 0.29), 0.55, 0.0), "Hair": ((0.10, 0.06, 0.04), 0.70, 0.0),
    "Beanie": ((0.55, 0.55, 0.55), 0.95, 0.0), "Jacket": ((0.70, 0.70, 0.70), 0.82, 0.0),
    "Trim": ((0.20, 0.20, 0.21), 0.75, 0.0), "Pants": ((0.60, 0.60, 0.60), 0.90, 0.0),
    "Shoes": ((0.16, 0.15, 0.15), 0.65, 0.0), "Sole": ((0.72, 0.71, 0.68), 0.80, 0.0),
    "Eye": ((0.012, 0.010, 0.010), 0.12, 0.0), "FurMain": ((0.70, 0.70, 0.70), 0.92, 0.0),
    "FurLight": ((0.85, 0.85, 0.85), 0.92, 0.0), "FurDark": ((0.35, 0.35, 0.35), 0.92, 0.0),
    "Nose": ((0.02, 0.017, 0.017), 0.30, 0.0), "Collar": ((0.55, 0.05, 0.05), 0.60, 0.0),
    "Feather": ((0.012, 0.013, 0.019), 0.38, 0.0), "Beak": ((0.018, 0.018, 0.020), 0.32, 0.0),
    "Frame": ((0.60, 0.60, 0.60), 0.30, 0.25), "Rubber": ((0.018, 0.018, 0.018), 0.85, 0.0),
    "Chrome": ((0.62, 0.63, 0.65), 0.28, 0.95), "Helmet": ((0.80, 0.80, 0.80), 0.35, 0.0),
    "LampWhite": ((0.95, 0.95, 0.88), 0.20, 0.0), "LampRed": ((0.75, 0.02, 0.02), 0.25, 0.0),
}


def material(name):
    m = bpy.data.materials.get(name)
    if m is None:
        col, rough, metal = MATERIALS[name]
        m = bpy.data.materials.new(name)
        m.use_nodes = True
        b = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
        b.inputs["Base Color"].default_value = (*col, 1.0)
        b.inputs["Roughness"].default_value = rough
        b.inputs["Metallic"].default_value = metal
        m.diffuse_color = (*col, 1.0)
        m.use_backface_culling = True
    return m


# =============================================================================
# 1. SHAPE BUILDER - everything is authored in character space, then shifted to its pivot
# =============================================================================

def catmull(ctrl, sub):
    """Smoothly resample rows of numbers through every control row."""
    if sub <= 1 or len(ctrl) < 3:
        return [list(c) for c in ctrl]
    out = []
    for i in range(len(ctrl) - 1):
        p0, p1 = ctrl[max(i - 1, 0)], ctrl[i]
        p2, p3 = ctrl[i + 1], ctrl[min(i + 2, len(ctrl) - 1)]
        for k in range(sub):
            t = k / sub
            out.append([0.5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t * t + (3 * b - a - 3 * c + d) * t ** 3)
                        for a, b, c, d in zip(p0, p1, p2, p3)])
    out.append(list(ctrl[-1]))
    return out


class Part:
    def __init__(self, name, pivot=(0, 0, 0), parent=None):
        self.name, self.pivot, self.parent = name, Vector(pivot), parent
        self.bm = bmesh.new()
        self.slots = []

    def _slot(self, mat):
        if mat not in self.slots:
            self.slots.append(mat)
        return self.slots.index(mat)

    def _close(self, faces, mat):
        mi = self._slot(mat)
        bmesh.ops.recalc_face_normals(self.bm, faces=faces)
        for f in faces:
            f.material_index = mi
            f.smooth = True

    def tube(self, mat, rows, n=12, sub=3, ref=(1, 0, 0), power=2.0):
        """Loft through rows of (x, y, z, r_side, r_other). Ends are rounded off. `ref` is the side axis."""
        # Global detail dial: smooth normals carry the shape, so thin parts need few sides and two spans per control row.
        n, sub = max(5 if n > 3 else 3, round(n * 0.7)), min(sub, 2)
        rows = [[*r[:3], max(r[3], 1e-4), max(r[4] if len(r) > 4 else r[3], 1e-4)] for r in catmull(
            [tuple(r) if len(r) > 4 else (*r, r[3]) for r in rows], sub)]
        pts = [Vector(r[:3]) for r in rows]
        ref = Vector(ref)
        tans = [(pts[min(i + 1, len(pts) - 1)] - pts[max(i - 1, 0)]).normalized() for i in range(len(pts))]
        # Dome both ends so no limb finishes in a flat disc.
        def dome(p, t, a, b):
            h = min(a, b) * 0.55
            return [(p + t * h * s, a * c, b * c) for s, c in ((0.55, 0.84), (0.90, 0.46))], p + t * h
        tail, tip1 = dome(pts[-1], tans[-1], rows[-1][3], rows[-1][4])
        head, tip0 = dome(pts[0], -tans[0], rows[0][3], rows[0][4])
        rings = [(p, tans[0], a, b) for p, a, b in reversed(head)]
        rings += [(p, t, r[3], r[4]) for p, t, r in zip(pts, tans, rows)]
        rings += [(p, tans[-1], a, b) for p, a, b in tail]
        vr = []
        for p, t, a, b in rings:
            side = (ref - t * ref.dot(t)).normalized()
            oth = t.cross(side)
            ring = []
            for k in range(n):
                c, s = math.cos(TAU * k / n), math.sin(TAU * k / n)
                if power != 2.0:
                    c = math.copysign(abs(c) ** (2.0 / power), c)
                    s = math.copysign(abs(s) ** (2.0 / power), s)
                ring.append(self.bm.verts.new(p + side * a * c + oth * b * s))
            vr.append(ring)
        faces = []
        for r0, r1 in zip(vr, vr[1:]):
            for k in range(n):
                faces.append(self.bm.faces.new((r0[k], r0[(k + 1) % n], r1[(k + 1) % n], r1[k])))
        v0, v1 = self.bm.verts.new(tip0), self.bm.verts.new(tip1)
        for k in range(n):
            faces.append(self.bm.faces.new((v0, vr[0][(k + 1) % n], vr[0][k])))
            faces.append(self.bm.faces.new((v1, vr[-1][k], vr[-1][(k + 1) % n])))
        self._close(faces, mat)
        return self

    def ball(self, mat, c, r, u=14, v=9, rot=None):
        r = (r, r, r) if isinstance(r, (int, float)) else r
        m = Matrix.Translation(c) @ (rot or Matrix.Identity(4)) @ Matrix.Diagonal((*r, 1.0))
        res = bmesh.ops.create_uvsphere(self.bm, u_segments=u, v_segments=v, radius=1.0, matrix=m)
        self._close(list({f for vt in res["verts"] for f in vt.link_faces}), mat)
        return self

    def shell(self, mat, grid, thick):
        """Two-sided curved sheet (hair, wings) from a grid of points, offset along its own normals."""
        rows, cols = len(grid), len(grid[0])
        g = [[Vector(p) for p in row] for row in grid]
        def nrm(i, j):
            du = g[min(i + 1, rows - 1)][j] - g[max(i - 1, 0)][j]
            dv = g[i][min(j + 1, cols - 1)] - g[i][max(j - 1, 0)]
            c = du.cross(dv)
            return c.normalized() if c.length > 1e-9 else Vector((0, 0, 1))
        a = [[self.bm.verts.new(g[i][j] + nrm(i, j) * thick * 0.5) for j in range(cols)] for i in range(rows)]
        b = [[self.bm.verts.new(g[i][j] - nrm(i, j) * thick * 0.5) for j in range(cols)] for i in range(rows)]
        faces = []
        for i in range(rows - 1):
            for j in range(cols - 1):
                faces.append(self.bm.faces.new((a[i][j], a[i + 1][j], a[i + 1][j + 1], a[i][j + 1])))
                faces.append(self.bm.faces.new((b[i][j], b[i][j + 1], b[i + 1][j + 1], b[i + 1][j])))
        rim = [(i, 0) for i in range(rows)] + [(rows - 1, j) for j in range(1, cols)] \
            + [(i, cols - 1) for i in range(rows - 2, -1, -1)] + [(0, j) for j in range(cols - 2, 0, -1)]
        for (i0, j0), (i1, j1) in zip(rim, rim[1:] + rim[:1]):
            faces.append(self.bm.faces.new((a[i0][j0], b[i0][j0], b[i1][j1], a[i1][j1])))
        self._close(faces, mat)
        return self

    def torus(self, mat, c, R, r, seg=32, n=8):
        """Wheel-plane torus (axis = X)."""
        c = Vector(c); rings = []
        for i in range(seg):
            a = TAU * i / seg
            d = Vector((0, math.cos(a), math.sin(a)))
            rings.append([self.bm.verts.new(c + d * (R + r * math.cos(TAU * k / n)) + Vector((r * math.sin(TAU * k / n), 0, 0)))
                          for k in range(n)])
        faces = []
        for i in range(seg):
            r0, r1 = rings[i], rings[(i + 1) % seg]
            for k in range(n):
                faces.append(self.bm.faces.new((r0[k], r0[(k + 1) % n], r1[(k + 1) % n], r1[k])))
        self._close(faces, mat)
        return self

    def rod(self, mat, a, b, r, n=8):
        d = Vector(b) - Vector(a)
        return self.tube(mat, [(*a, r), (*b, r)], n=n, sub=1, ref=(0, 1, 0) if abs(d.normalized().x) > 0.8 else (1, 0, 0))

    def mesh(self):
        me = bpy.data.meshes.new(self.name)
        bmesh.ops.translate(self.bm, verts=self.bm.verts, vec=-self.pivot)
        bmesh.ops.triangulate(self.bm, faces=self.bm.faces)
        self.bm.to_mesh(me)
        self.bm.free()
        for s in self.slots:
            me.materials.append(material(s))
        return me


class Character:
    def __init__(self, file, root):
        self.file = file
        self.objs, self.pivots = {}, {}
        self.root = bpy.data.objects.new(root, None)
        bpy.context.scene.collection.objects.link(self.root)

    def add(self, part, mirror_of=None):
        """Link a part at its joint. Pass mirror_of=<name> to reuse an existing limb mesh at a new pivot."""
        if mirror_of:
            me = self.objs[mirror_of].data
            part.bm.free()
        else:
            me = part.mesh()
        ob = bpy.data.objects.new(part.name, me)
        bpy.context.scene.collection.objects.link(ob)
        ob.parent = self.objs[part.parent] if part.parent else self.root
        ob.location = part.pivot - (self.pivots[part.parent] if part.parent else Vector())
        self.objs[part.name], self.pivots[part.name] = ob, part.pivot
        return ob


# =============================================================================
# 2. PEOPLE
# =============================================================================

def build_face(h, z, y=0.0):
    """Head of ~0.235 m height centred on z (chin at z - 0.125)."""
    h.tube("Skin", [(0, y - 0.012, z - 0.20, 0.052, 0.055), (0, y - 0.010, z - 0.10, 0.050, 0.055)], n=12, sub=2)
    h.tube("Skin", [(0, y + 0.030, z - 0.118, 0.026, 0.030), (0, y + 0.016, z - 0.090, 0.052, 0.066), (0, y + 0.004, z - 0.040, 0.069, 0.088),
                    (0, y, z + 0.020, 0.076, 0.096), (0, y - 0.004, z + 0.070, 0.071, 0.088), (0, y - 0.006, z + 0.104, 0.042, 0.054)], n=16, sub=3)
    h.tube("Skin", [(0, y + 0.092, z + 0.018, 0.008, 0.008), (0, y + 0.104, z - 0.012, 0.013, 0.013), (0, y + 0.099, z - 0.024, 0.014, 0.009)], n=8, sub=2)
    for sx in (-1, 1):
        h.ball("Eye", (sx * 0.030, y + 0.0855, z + 0.012), (0.0105, 0.0075, 0.0085), 8, 6)
        h.tube("Hair", [(sx * 0.016, y + 0.0945, z + 0.033, 0.004, 0.003), (sx * 0.046, y + 0.0830, z + 0.034, 0.003, 0.003)], n=6, sub=1, ref=(0, 1, 0))
        h.ball("Skin", (sx * 0.077, y - 0.006, z - 0.006), (0.009, 0.018, 0.029), 8, 6)
    h.tube("Trim", [(-0.022, y + 0.0865, z - 0.056, 0.0028, 0.0035), (0, y + 0.0925, z - 0.058, 0.0030, 0.0035), (0.022, y + 0.0865, z - 0.056, 0.0028, 0.0035)],
           n=6, sub=2, ref=(0, 0, 1))


def cap_grid(z, y, r, drop_front, drop_back, flare=1.0, rows=7, cols=20):
    """Skull cap: pole on the crown, hem height varying from forehead to nape."""
    grid = []
    for i in range(rows):
        t = i / (rows - 1)
        row = []
        for j in range(cols + 1):
            a = TAU * j / cols
            front = 0.5 + 0.5 * math.sin(a)
            hem = drop_back + (drop_front - drop_back) * (front ** 1.6)
            th = t * hem
            w = math.sin(min(th, math.pi * 0.5)) if th < math.pi * 0.5 else 1.0 + (flare - 1.0) * (th - math.pi * 0.5)
            zz = math.cos(th) if th < math.pi * 0.5 else -(th - math.pi * 0.5) * 1.15
            row.append((r[0] * max(w, 0.02) * math.cos(a), y + r[1] * max(w, 0.02) * math.sin(a), z + r[2] * zz))
        grid.append(row)
    return grid


def build_pedestrian():
    c = Character("anim_pedestrian_casual.glb", "Pedestrian")
    b = Part("Body")
    b.tube("Pants", [(0, -0.004, 0.800, 0.085, 0.080), (0, -0.006, 0.860, 0.150, 0.106), (0, -0.004, 0.930, 0.158, 0.110), (0, 0.0, 1.010, 0.146, 0.100)], n=18, sub=3, power=2.3)
    b.tube("Jacket", [(0, -0.002, 0.872, 0.168, 0.120), (0, 0.0, 0.905, 0.173, 0.125), (0, 0.004, 1.010, 0.163, 0.119), (0, 0.006, 1.130, 0.172, 0.122),
                      (0, 0.002, 1.260, 0.190, 0.125), (0, -0.006, 1.370, 0.182, 0.110), (0, -0.010, 1.425, 0.126, 0.082), (0, -0.008, 1.462, 0.074, 0.068)], n=22, sub=3, power=2.35)
    b.tube("Trim", [(0, -0.002, 0.868, 0.169, 0.121), (0, -0.001, 0.898, 0.1755, 0.1275)], n=22, sub=1, power=2.35)                 # ribbed hem
    b.tube("Trim", [(0, 0.131, 0.90, 0.0055, 0.004), (0, 0.1255, 1.02, 0.0055, 0.004), (0, 0.1305, 1.14, 0.0055, 0.004), (0, 0.1285, 1.26, 0.0055, 0.004),
                    (0, 0.1060, 1.37, 0.0055, 0.004), (0, 0.0760, 1.435, 0.0055, 0.004)], n=6, sub=3)                                       # zipper
    hood = [(0.082 * math.cos(a), -0.020 + 0.080 * math.sin(a), 1.452 - 0.016 * math.sin(a), 0.030 - 0.012 * max(math.sin(a), 0), 0.022)
            for a in [math.radians(d) for d in range(70, -251, -32)]]
    b.tube("Jacket", hood, n=9, sub=2, ref=(0, 0, 1))                                                                                       # hood roll
    for sx in (-1, 1):
        b.ball("Jacket", (sx * 0.170, -0.008, 1.372), (0.066, 0.064, 0.056), 12, 8)
        b.tube("Trim", [(sx * 0.120, 0.106, 1.065, 0.003, 0.003), (sx * 0.145, 0.088, 0.975, 0.003, 0.003)], n=6, sub=1)                   # pocket welt
    c.add(b)

    bp = Part("Backpack", (0, -0.12, 1.36))
    bp.tube("Trim", [(0, -0.178, 0.985, 0.115, 0.052), (0, -0.196, 1.06, 0.138, 0.076), (0, -0.196, 1.22, 0.138, 0.076), (0, -0.176, 1.36, 0.108, 0.050)], n=16, sub=3, power=3.0)
    bp.tube("Beanie", [(0, -0.268, 1.030, 0.084, 0.018), (0, -0.276, 1.10, 0.096, 0.026), (0, -0.270, 1.175, 0.088, 0.018)], n=12, sub=2, power=3.0)
    for sx in (-1, 1):
        bp.tube("Trim", [(sx * 0.098, -0.150, 1.345, 0.020, 0.007), (sx * 0.108, -0.060, 1.438, 0.020, 0.007), (sx * 0.112, 0.060, 1.405, 0.020, 0.007),
                         (sx * 0.118, 0.123, 1.28, 0.020, 0.006), (sx * 0.138, 0.110, 1.12, 0.018, 0.006), (sx * 0.172, 0.0, 1.03, 0.012, 0.010), (sx * 0.125, -0.140, 1.03, 0.012, 0.010)], n=8, sub=3)
    c.add(bp)

    h = Part("Head", (0, -0.008, 1.470))
    build_face(h, 1.618)
    c.add(h)
    s = Part("Hair_Short", (0, -0.008, 1.470), "Head")
    s.shell("Hair", cap_grid(1.628, -0.006, (0.084, 0.105, 0.112), 1.02, 1.98), 0.012)
    c.add(s)
    lg = Part("Hair_Long", (0, -0.008, 1.470), "Head")
    lg.shell("Hair", cap_grid(1.628, -0.010, (0.088, 0.108, 0.113), 1.00, 2.62, 1.16, rows=10), 0.014)
    lg.tube("Hair", [(0, -0.088, 1.60, 0.070, 0.036), (0, -0.108, 1.50, 0.088, 0.040), (0, -0.112, 1.40, 0.082, 0.034), (0, -0.108, 1.31, 0.040, 0.016)], n=12, sub=3)
    c.add(lg)
    bn = Part("Beanie", (0, -0.008, 1.470), "Head")
    bn.shell("Beanie", cap_grid(1.640, -0.006, (0.088, 0.108, 0.110), 1.22, 1.72), 0.014)
    bn.tube("Beanie", [(0.090 * math.cos(a), -0.006 + 0.110 * math.sin(a), 1.652 - 0.020 * (1 - math.sin(a)) * 0.9, 0.018, 0.010)
                       for a in [TAU * k / 16 for k in range(17)]], n=8, sub=1, ref=(0, 0, 1))                                              # folded cuff
    bn.ball("Beanie", (0, -0.008, 1.764), 0.020, 10, 7)
    c.add(bn)

    # Arms: shoulder 1.40, elbow 1.125, fingertips ~0.80
    for tag, sx in (("L", -1), ("R", 1)):
        x = sx * 0.205
        a, f = Part(f"Arm_{tag}", (x, -0.006, 1.400)), Part(f"Forearm_{tag}", (x, -0.006, 1.125), f"Arm_{tag}")
        if sx < 0:
            a.tube("Jacket", [(x, -0.006, 1.412, 0.030, 0.038), (x, -0.006, 1.380, 0.049, 0.057), (x, -0.006, 1.28, 0.049, 0.055), (x, -0.006, 1.135, 0.046, 0.049), (x, -0.006, 1.105, 0.043, 0.046)], n=14, sub=3)
            f.tube("Jacket", [(x, -0.006, 1.150, 0.042, 0.045), (x, -0.006, 1.115, 0.046, 0.049), (x, -0.004, 1.01, 0.043, 0.046), (x, -0.002, 0.915, 0.038, 0.041)], n=14, sub=3)
            f.tube("Trim", [(x, -0.002, 0.925, 0.0385, 0.0415), (x, -0.001, 0.895, 0.036, 0.039)], n=14, sub=1)
            f.tube("Skin", [(x, 0.0, 0.905, 0.024, 0.029), (x, 0.002, 0.868, 0.024, 0.041), (x, 0.006, 0.832, 0.020, 0.039), (x, 0.014, 0.795, 0.014, 0.026)], n=10, sub=3)
            f.tube("Skin", [(x, 0.030, 0.875, 0.012, 0.013), (x, 0.052, 0.842, 0.011, 0.011), (x, 0.054, 0.818, 0.009, 0.009)], n=8, sub=2)
        c.add(a, None if sx < 0 else "Arm_L")
        c.add(f, None if sx < 0 else "Forearm_L")

    # Legs: hip 0.88, knee 0.46, sole 0.00 (heel y = -0.075, toe y = +0.185)
    for tag, sx in (("L", -1), ("R", 1)):
        x = sx * 0.088
        t, s = Part(f"Leg_{tag}", (x, 0, 0.880)), Part(f"Shin_{tag}", (x, 0, 0.460), f"Leg_{tag}")
        if sx < 0:
            t.tube("Pants", [(x, -0.004, 0.905, 0.066, 0.078), (x, -0.004, 0.84, 0.080, 0.090), (x, 0.0, 0.70, 0.076, 0.082), (x, 0.004, 0.55, 0.064, 0.068), (x, 0.004, 0.46, 0.058, 0.061), (x, 0.002, 0.435, 0.054, 0.056)], n=16, sub=3)
            s.tube("Pants", [(x, 0.002, 0.490, 0.053, 0.055), (x, 0.002, 0.45, 0.058, 0.060), (x, -0.006, 0.34, 0.058, 0.063), (x, -0.006, 0.20, 0.052, 0.056), (x, -0.004, 0.105, 0.053, 0.058), (x, -0.004, 0.085, 0.052, 0.057)], n=16, sub=3)
            s.tube("Shoes", [(x, -0.012, 0.110, 0.038, 0.044), (x, -0.010, 0.070, 0.042, 0.056)], n=12, sub=2)
            s.tube("Shoes", [(x, -0.060, 0.052, 0.034, 0.034), (x, -0.020, 0.056, 0.041, 0.040), (x, 0.060, 0.049, 0.045, 0.034), (x, 0.130, 0.040, 0.046, 0.025), (x, 0.166, 0.034, 0.034, 0.018)], n=14, sub=3)
            s.tube("Sole", [(x, -0.066, 0.0125, 0.036, 0.0125), (x, -0.020, 0.0125, 0.042, 0.0125), (x, 0.040, 0.0125, 0.045, 0.0125), (x, 0.120, 0.0125, 0.050, 0.0125), (x, 0.172, 0.0125, 0.036, 0.0125)], n=12, sub=3, power=3.0)
        c.add(t, None if sx < 0 else "Leg_L")
        c.add(s, None if sx < 0 else "Shin_L")
    return c


def build_cyclist():
    """Wheels r = 0.34 at y = +/-0.51, bottom bracket (y -0.06, z 0.29), crank 0.17. Crank rest pose: right pedal down."""
    c = Character("anim_cyclist_pedaling.glb", "Cyclist")
    R, bb, hub_f, hub_r = 0.34, Vector((0, -0.06, 0.29)), Vector((0, 0.51, 0.34)), Vector((0, -0.51, 0.34))
    seat_c, head_t, head_b = Vector((0, -0.205, 0.80)), Vector((0, 0.335, 0.86)), Vector((0, 0.375, 0.72))
    f = Part("Bike_Frame")
    for a, b, r in ((bb, seat_c, 0.017), (bb, head_b, 0.020), (seat_c - Vector((0, 0, 0.03)), head_t - Vector((0, 0, 0.03)), 0.016), (head_t, head_b, 0.021)):
        f.rod("Frame", a, b, r, 10)
    for sx in (-1, 1):
        o = Vector((sx * 0.055, 0, 0))
        f.rod("Frame", bb + o * 0.5, hub_r + o, 0.009)
        f.rod("Frame", seat_c + o * 0.4, hub_r + o, 0.008)
        f.tube("Frame", [(sx * 0.030, 0.385, 0.70, 0.011), (sx * 0.050, 0.420, 0.58, 0.011), (sx * 0.050, 0.51, 0.34, 0.008)], n=8, sub=3)
        f.tube("Chrome", [(0, 0.345, 0.965, 0.012), (sx * 0.12, 0.352, 0.972, 0.012), (sx * 0.22, 0.372, 0.972, 0.012)], n=8, sub=2, ref=(0, 0, 1))
        f.tube("Rubber", [(sx * 0.215, 0.372, 0.972, 0.016), (sx * 0.275, 0.335, 0.968, 0.016)], n=8, sub=1, ref=(0, 0, 1))
        f.rod("Chrome", (sx * 0.19, 0.395, 0.962), (sx * 0.25, 0.420, 0.935), 0.005, 6)
    f.ball("Frame", bb, (0.040, 0.030, 0.030), 10, 7)
    f.rod("Chrome", head_t, (0, 0.335, 0.965), 0.014)
    f.rod("Chrome", seat_c, (0, -0.228, 0.905), 0.013)
    f.tube("Rubber", [(0, -0.36, 0.925, 0.070, 0.022), (0, -0.28, 0.925, 0.072, 0.024), (0, -0.18, 0.922, 0.030, 0.019), (0, -0.09, 0.918, 0.018, 0.014)], n=12, sub=3)
    for c0, lo, hi in ((hub_r, 30, 200), (hub_f, 35, 160)):                                                     # fenders
        f.tube("Trim", [(0, c0.y + 0.372 * math.cos(math.radians(d)), c0.z + 0.372 * math.sin(math.radians(d)), 0.027, 0.003) for d in range(lo, hi, 15)], n=8, sub=1)
    f.tube("LampWhite", [(0, 0.395, 0.905, 0.022), (0, 0.425, 0.905, 0.026)], n=10, sub=1)
    f.tube("LampRed", [(0, -0.245, 0.845, 0.018), (0, -0.262, 0.843, 0.020)], n=10, sub=1)
    f.tube("Trim", [(0.05, -0.40, 0.735, 0.010), (0.05, -0.62, 0.735, 0.010)], n=6, sub=1)                     # rear rack + pannier
    f.tube("Trim", [(-0.05, -0.40, 0.735, 0.010), (-0.05, -0.62, 0.735, 0.010)], n=6, sub=1)
    f.tube("Helmet", [(0.120, -0.52, 0.46, 0.048, 0.110), (0.125, -0.52, 0.56, 0.058, 0.135), (0.120, -0.52, 0.73, 0.050, 0.140)], n=14, sub=3, power=3.2)
    c.add(f)

    for nm, hub in (("Wheel_F", hub_f), ("Wheel_R", hub_r)):
        w = Part(nm, hub)
        if nm == "Wheel_F":
            w.torus("Rubber", hub, R - 0.016, 0.016, 32, 7).torus("Chrome", hub, R - 0.038, 0.009, 32, 5)
            w.rod("Chrome", hub + Vector((-0.050, 0, 0)), hub + Vector((0.050, 0, 0)), 0.017, 10)
            for k in range(20):
                a = TAU * k / 20
                sx = 0.030 if k % 2 else -0.030
                d = Vector((0, math.cos(a), math.sin(a)))
                w.tube("Chrome", [(*(hub + Vector((sx, 0, 0)) + d * 0.014), 0.0016), (*(hub + d * (R - 0.040)), 0.0016)], n=3, sub=1)
        c.add(w, None if nm == "Wheel_F" else "Wheel_F")

    k = Part("Crank_Pedals", bb)
    k.torus("Chrome", bb + Vector((0.045, 0, 0)), 0.078, 0.005, 28, 6)
    for q in range(5):
        a = TAU * q / 5
        k.rod("Chrome", bb + Vector((0.045, 0, 0)), bb + Vector((0.045, 0.076 * math.cos(a), 0.076 * math.sin(a))), 0.006, 6)
    for sx in (-1, 1):
        e = bb + Vector((sx * 0.072, 0, -sx * 0.17))
        k.rod("Chrome", bb + Vector((sx * 0.060, 0, 0)), e, 0.010)
        k.rod("Rubber", e, e + Vector((sx * 0.085, 0, 0)), 0.014)
    c.add(k)

    # Rider: hips (y -0.215, z 0.965), shoulders (y 0.115, z 1.375), hands on the grips
    b = Part("Body")
    b.tube("Pants", [(0, -0.275, 0.945, 0.110, 0.085), (0, -0.225, 0.985, 0.152, 0.115), (0, -0.165, 1.055, 0.142, 0.105)], n=18, sub=3)
    b.tube("Jacket", [(0, -0.215, 1.000, 0.155, 0.116), (0, -0.155, 1.085, 0.152, 0.114), (0, -0.060, 1.205, 0.168, 0.118), (0, 0.045, 1.320, 0.180, 0.110), (0, 0.105, 1.385, 0.130, 0.084), (0, 0.135, 1.425, 0.066, 0.062)], n=20, sub=3)
    b.tube("Trim", [(0, -0.226, 0.988, 0.153, 0.115), (0, -0.208, 1.012, 0.158, 0.119)], n=20, sub=1)
    b.tube("LampWhite", [(0, -0.115, 1.140, 0.1625, 0.1185), (0, -0.095, 1.166, 0.1655, 0.1200)], n=20, sub=1)     # reflective band
    for sx in (-1, 1):
        b.tube("Jacket", [(sx * 0.150, 0.062, 1.372, 0.056, 0.058), (sx * 0.205, 0.110, 1.330, 0.055, 0.056), (sx * 0.245, 0.185, 1.195, 0.046, 0.048), (sx * 0.255, 0.225, 1.120, 0.043, 0.044),
                          (sx * 0.250, 0.285, 1.050, 0.038, 0.040), (sx * 0.246, 0.325, 1.005, 0.033, 0.035)], n=12, sub=3)
        b.ball("Trim", (sx * 0.245, 0.354, 0.985), (0.036, 0.046, 0.032), 10, 8)
    c.add(b)

    h = Part("Head", (0, 0.135, 1.420))
    build_face(h, 1.575, 0.165)
    h.shell("Helmet", cap_grid(1.598, 0.158, (0.096, 0.128, 0.120), 1.18, 1.48), 0.020)
    for x in (-0.045, 0.0, 0.045):
        h.tube("Trim", [(x, 0.262, 1.655, 0.007, 0.005), (x, 0.205, 1.714 - abs(x) * 0.28, 0.008, 0.005), (x, 0.110, 1.714 - abs(x) * 0.28, 0.007, 0.005)], n=6, sub=3)
    h.tube("Trim", [(-0.086, 0.165, 1.585, 0.006, 0.003), (-0.060, 0.190, 1.490, 0.006, 0.003), (0, 0.200, 1.455, 0.006, 0.003), (0.060, 0.190, 1.490, 0.006, 0.003), (0.086, 0.165, 1.585, 0.006, 0.003)], n=6, sub=3, ref=(0, 1, 0))
    c.add(h)

    # Thigh 0.43, shin 0.46 to the pedal axle. Authored hanging straight down; Godot solves the 2-bone IK.
    hip_y, hip_z, knee_z = -0.215, 0.965, 0.965 - 0.43
    for tag, sx in (("L", -1), ("R", 1)):
        x = sx * 0.105
        t, s = Part(f"Leg_{tag}", (x, hip_y, hip_z)), Part(f"Shin_{tag}", (x, hip_y, knee_z), f"Leg_{tag}")
        if sx < 0:
            t.tube("Pants", [(x, hip_y, hip_z + 0.02, 0.070, 0.080), (x, hip_y, hip_z - 0.07, 0.077, 0.084), (x, hip_y, hip_z - 0.24, 0.064, 0.069), (x, hip_y, knee_z, 0.054, 0.057), (x, hip_y, knee_z - 0.02, 0.050, 0.052)], n=14, sub=3)
            s.tube("Pants", [(x, hip_y, knee_z + 0.025, 0.050, 0.052), (x, hip_y, knee_z - 0.02, 0.053, 0.056), (x, hip_y - 0.008, knee_z - 0.13, 0.051, 0.057), (x, hip_y - 0.004, knee_z - 0.30, 0.037, 0.041), (x, hip_y, knee_z - 0.365, 0.035, 0.038)], n=14, sub=3)
            z0 = knee_z - 0.46 + 0.014                                                                             # sole rests on the pedal
            s.tube("Shoes", [(x, hip_y - 0.095, z0 + 0.052, 0.032, 0.032), (x, hip_y - 0.05, z0 + 0.056, 0.038, 0.042), (x, hip_y + 0.03, z0 + 0.046, 0.042, 0.034), (x, hip_y + 0.10, z0 + 0.034, 0.041, 0.024), (x, hip_y + 0.135, z0 + 0.030, 0.030, 0.018)], n=12, sub=3)
            s.tube("Shoes", [(x, hip_y - 0.030, z0 + 0.120, 0.034, 0.038), (x, hip_y - 0.035, z0 + 0.060, 0.037, 0.046)], n=12, sub=2)
            s.tube("Sole", [(x, hip_y - 0.100, z0 + 0.010, 0.032, 0.010), (x, hip_y, z0 + 0.010, 0.040, 0.010), (x, hip_y + 0.08, z0 + 0.010, 0.044, 0.010), (x, hip_y + 0.138, z0 + 0.012, 0.030, 0.010)], n=10, sub=3, power=3.0)
        c.add(t, None if sx < 0 else "Leg_L")
        c.add(s, None if sx < 0 else "Shin_L")
    return c


# =============================================================================
# 3. ANIMALS
# =============================================================================

def add_quad_legs(c, fx, fy, fz, bx, by, bz, front, back):
    for tag, x, y, z, rows, src in (("FL", -fx, fy, fz, front, None), ("FR", fx, fy, fz, None, "Leg_FL"),
                                    ("BL", -bx, by, bz, back, None), ("BR", bx, by, bz, None, "Leg_BL")):
        p = Part(f"Leg_{tag}", (x, y, z))
        for mat, rr, n in rows or []:
            p.tube(mat, [(x + r[0], y + r[1], *r[2:]) for r in rr], n=n, sub=3)
        c.add(p, src)


def build_dog():
    c = Character("anim_dog_trotting.glb", "Dog")
    b = Part("Body")
    b.tube("FurMain", [(0, -0.330, 0.400, 0.062, 0.068), (0, -0.270, 0.395, 0.094, 0.100), (0, -0.130, 0.385, 0.096, 0.100), (0, 0.030, 0.368, 0.108, 0.122),
                       (0, 0.155, 0.372, 0.110, 0.132), (0, 0.245, 0.400, 0.086, 0.108), (0, 0.300, 0.430, 0.056, 0.075)], n=18, sub=4)
    b.tube("FurMain", [(0, 0.190, 0.420, 0.086, 0.092), (0, 0.270, 0.475, 0.070, 0.076), (0, 0.330, 0.525, 0.060, 0.064)], n=14, sub=3)   # neck
    b.tube("FurLight", [(0, 0.296, 0.455, 0.046, 0.034), (0, 0.276, 0.385, 0.062, 0.044), (0, 0.205, 0.285, 0.056, 0.036), (0, 0.050, 0.256, 0.050, 0.018), (0, -0.140, 0.292, 0.040, 0.014)], n=12, sub=3)
    b.tube("Collar", [(0, 0.274, 0.486, 0.0790, 0.0830), (0, 0.294, 0.502, 0.0755, 0.0800)], n=16, sub=1)
    b.ball("Chrome", (0, 0.351, 0.440), (0.011, 0.004, 0.013), 8, 6)
    c.add(b)
    h = Part("Head", (0, 0.320, 0.515))
    h.tube("FurMain", [(0, 0.300, 0.520, 0.054, 0.056), (0, 0.345, 0.548, 0.070, 0.066), (0, 0.395, 0.552, 0.068, 0.062), (0, 0.438, 0.535, 0.048, 0.047), (0, 0.470, 0.520, 0.037, 0.035)], n=16, sub=4)
    h.tube("FurLight", [(0, 0.430, 0.522, 0.042, 0.036), (0, 0.490, 0.514, 0.035, 0.030), (0, 0.532, 0.510, 0.027, 0.024)], n=14, sub=3)
    h.ball("Nose", (0, 0.549, 0.525), (0.017, 0.012, 0.013), 10, 7)
    h.tube("Nose", [(-0.026, 0.500, 0.494, 0.003), (0, 0.538, 0.492, 0.003), (0.026, 0.500, 0.494, 0.003)], n=6, sub=3, ref=(0, 0, 1))
    for sx in (-1, 1):
        h.ball("Eye", (sx * 0.040, 0.432, 0.566), (0.009, 0.008, 0.009), 8, 6)
        h.tube("FurDark", [(sx * 0.050, 0.345, 0.600, 0.022, 0.013), (sx * 0.078, 0.350, 0.584, 0.030, 0.013), (sx * 0.090, 0.362, 0.535, 0.032, 0.012), (sx * 0.084, 0.370, 0.494, 0.018, 0.009)], n=10, sub=3, ref=(0, 1, 0))
    c.add(h)
    t = Part("Tail", (0, -0.345, 0.430))
    t.tube("FurMain", [(0, -0.325, 0.425, 0.028, 0.028), (0, -0.395, 0.462, 0.029, 0.033), (0, -0.470, 0.520, 0.030, 0.040), (0, -0.520, 0.585, 0.022, 0.030)], n=10, sub=3)
    t.tube("FurLight", [(0, -0.505, 0.560, 0.022, 0.030), (0, -0.532, 0.605, 0.015, 0.018), (0, -0.540, 0.630, 0.006, 0.006)], n=10, sub=3)
    c.add(t)
    front = [("FurMain", [(0, 0, 0.375, 0.040, 0.062), (0, -0.004, 0.300, 0.038, 0.050), (0, 0.000, 0.200, 0.027, 0.031), (0, 0.004, 0.110, 0.022, 0.024), (0, 0.006, 0.055, 0.022, 0.025)], 12),
             ("FurLight", [(0, 0.000, 0.045, 0.024, 0.024), (0, 0.016, 0.026, 0.029, 0.023), (0, 0.045, 0.018, 0.024, 0.016)], 12)]
    back = [("FurMain", [(0, 0.005, 0.390, 0.046, 0.082), (0, 0.018, 0.300, 0.044, 0.072), (0, 0.000, 0.215, 0.030, 0.041), (0, -0.040, 0.150, 0.022, 0.026), (0, -0.030, 0.090, 0.020, 0.022), (0, -0.018, 0.050, 0.021, 0.024)], 12),
            ("FurLight", [(0, -0.022, 0.045, 0.023, 0.023), (0, -0.004, 0.026, 0.028, 0.023), (0, 0.026, 0.018, 0.023, 0.016)], 12)]
    add_quad_legs(c, 0.078, 0.185, 0.345, 0.076, -0.255, 0.375, front, back)
    return c


def build_cat():
    c = Character("anim_stray_cat.glb", "Cat")
    b = Part("Body")
    b.tube("FurMain", [(0, -0.172, 0.188, 0.030, 0.036), (0, -0.140, 0.186, 0.048, 0.054), (0, -0.060, 0.178, 0.050, 0.054), (0, 0.030, 0.178, 0.049, 0.056), (0, 0.095, 0.188, 0.046, 0.056), (0, 0.135, 0.205, 0.034, 0.042)], n=16, sub=4)
    b.tube("FurMain", [(0, 0.095, 0.200, 0.038, 0.042), (0, 0.135, 0.224, 0.032, 0.035), (0, 0.160, 0.240, 0.030, 0.031)], n=12, sub=3)
    b.tube("FurLight", [(0, 0.152, 0.212, 0.022, 0.016), (0, 0.139, 0.180, 0.030, 0.022), (0, 0.095, 0.140, 0.028, 0.016), (0, 0.0, 0.128, 0.026, 0.010), (0, -0.090, 0.136, 0.022, 0.010)], n=10, sub=3)
    for y, r in ((-0.115, 0.0505), (-0.070, 0.0515), (-0.025, 0.0510), (0.020, 0.0510)):                          # tabby saddle bands
        b.tube("FurDark", [(0.94 * r * math.cos(a), y, 0.1795 + (r + 0.0045) * math.sin(a), 0.0055, 0.0022) for a in [math.radians(d) for d in range(15, 166, 15)]], n=6, sub=1, ref=(0, 1, 0))
    c.add(b)
    h = Part("Head", (0, 0.155, 0.235))
    h.tube("FurMain", [(0, 0.142, 0.240, 0.032, 0.032), (0, 0.166, 0.252, 0.043, 0.039), (0, 0.192, 0.253, 0.042, 0.037), (0, 0.214, 0.246, 0.029, 0.026)], n=16, sub=4)
    h.tube("FurLight", [(0, 0.206, 0.237, 0.024, 0.017), (0, 0.222, 0.237, 0.016, 0.012)], n=12, sub=3)
    h.ball("Collar", (0, 0.2325, 0.2435), (0.0048, 0.0036, 0.0036), 8, 6)
    for sx in (-1, 1):
        h.ball("LampWhite", (sx * 0.0185, 0.2145, 0.2585), (0.0078, 0.0055, 0.0072), 10, 7)
        h.ball("Eye", (sx * 0.0192, 0.2188, 0.2588), (0.0026, 0.0026, 0.0060), 8, 6)
        h.tube("FurMain", [(sx * 0.025, 0.170, 0.275, 0.017, 0.010), (sx * 0.028, 0.169, 0.290, 0.010, 0.006), (sx * 0.030, 0.168, 0.3015, 0.002, 0.002)], n=8, sub=2)
        h.tube("Collar", [(sx * 0.0255, 0.1790, 0.277, 0.010, 0.003), (sx * 0.0285, 0.1745, 0.292, 0.003, 0.002)], n=6, sub=1)
        for dz in (-0.003, 0.003):
            h.tube("LampWhite", [(sx * 0.014, 0.222, 0.238 + dz * 0.5, 0.0005), (sx * 0.052, 0.215, 0.238 + dz * 2, 0.0003)], n=3, sub=1, ref=(0, 0, 1))
    c.add(h)
    t = Part("Tail", (0, -0.172, 0.205))
    t.tube("FurMain", [(0, -0.160, 0.200, 0.013), (0, -0.205, 0.206, 0.0125), (0, -0.250, 0.234, 0.0120), (0, -0.272, 0.276, 0.0115), (0, -0.284, 0.316, 0.0110)], n=10, sub=4)
    t.tube("FurDark", [(0, -0.283, 0.311, 0.0116), (0, -0.300, 0.342, 0.0105), (0, -0.325, 0.355, 0.0070)], n=10, sub=3)
    c.add(t)
    front = [("FurMain", [(0, 0, 0.190, 0.018, 0.029), (0, -0.002, 0.150, 0.017, 0.022), (0, 0.0, 0.095, 0.0125, 0.0145), (0, 0.002, 0.045, 0.0110, 0.0125)], 10),
             ("FurLight", [(0, 0.000, 0.038, 0.0118, 0.0130), (0, 0.006, 0.015, 0.0140, 0.0130), (0, 0.020, 0.010, 0.0120, 0.0090)], 10)]
    back = [("FurMain", [(0, 0.004, 0.196, 0.021, 0.042), (0, 0.010, 0.150, 0.021, 0.036), (0, 0.000, 0.105, 0.015, 0.021), (0, -0.018, 0.070, 0.0110, 0.0130), (0, -0.012, 0.038, 0.0105, 0.0120)], 10),
            ("FurLight", [(0, -0.012, 0.034, 0.0115, 0.0125), (0, -0.004, 0.014, 0.0138, 0.0125), (0, 0.012, 0.010, 0.0118, 0.0090)], 10)]
    add_quad_legs(c, 0.032, 0.100, 0.170, 0.034, -0.130, 0.180, front, back)
    return c


def build_crow():
    c = Character("anim_crow_ground.glb", "Crow")
    b = Part("Body")
    b.tube("Feather", [(0, -0.135, 0.098, 0.020, 0.014), (0, -0.090, 0.112, 0.040, 0.034), (0, -0.030, 0.128, 0.053, 0.050), (0, 0.030, 0.148, 0.053, 0.053), (0, 0.072, 0.172, 0.040, 0.042), (0, 0.092, 0.190, 0.028, 0.030)], n=16, sub=4)
    for k in range(-2, 3):                                                                                       # fanned tail
        b.tube("Feather", [(k * 0.006, -0.110, 0.106, 0.012, 0.004), (k * 0.011, -0.175, 0.090, 0.015, 0.003), (k * 0.015, -0.228 + abs(k) * 0.006, 0.076, 0.010, 0.002)], n=8, sub=3)
    for sx in (-1, 1):
        b.tube("Feather", [(sx * 0.024, 0.000, 0.098, 0.019, 0.023), (sx * 0.025, 0.004, 0.068, 0.010, 0.012)], n=10, sub=2)
        b.tube("Beak", [(sx * 0.025, 0.004, 0.070, 0.0045), (sx * 0.026, -0.006, 0.040, 0.0038), (sx * 0.026, 0.004, 0.006, 0.0040)], n=6, sub=2)
        for dx, dy in ((-0.014, 0.034), (0.0, 0.040), (0.014, 0.034), (0.0, -0.028)):
            b.tube("Beak", [(sx * 0.026, 0.004, 0.005, 0.0042), (sx * 0.026 + dx, 0.004 + dy, 0.0032, 0.0026)], n=6, sub=1)
    c.add(b)
    h = Part("Head", (0, 0.080, 0.182))
    h.tube("Feather", [(0, 0.070, 0.176, 0.030, 0.032), (0, 0.092, 0.200, 0.032, 0.034), (0, 0.112, 0.213, 0.0315, 0.029), (0, 0.135, 0.211, 0.020, 0.019)], n=14, sub=4)
    h.tube("Beak", [(0, 0.130, 0.2115, 0.0125, 0.0130), (0, 0.160, 0.2095, 0.0095, 0.0110), (0, 0.187, 0.2030, 0.0030, 0.0040)], n=10, sub=3)
    for sx in (-1, 1):
        h.ball("Eye", (sx * 0.0255, 0.1235, 0.2185), (0.0042, 0.0050, 0.0050), 8, 6)
        h.ball("LampWhite", (sx * 0.0288, 0.1260, 0.2205), 0.0011, 6, 4)
    c.add(h)
    # Folded wings; spreading them is a rotation about the shoulder in Godot.
    for tag, sx in (("L", -1), ("R", 1)):
        w = Part(f"Wing_{tag}", (sx * 0.044, 0.052, 0.168))
        w.tube("Feather", [(sx * 0.046, 0.058, 0.158, 0.010, 0.030), (sx * 0.056, 0.015, 0.148, 0.012, 0.043), (sx * 0.055, -0.045, 0.132, 0.011, 0.040), (sx * 0.044, -0.110, 0.112, 0.008, 0.026), (sx * 0.030, -0.170, 0.096, 0.004, 0.011)], n=12, sub=4)
        for q in range(3):                                                                                       # primaries
            w.tube("Feather", [(sx * 0.058, -0.030 - q * 0.02, 0.120 - q * 0.006, 0.006, 0.014), (sx * 0.049, -0.100 - q * 0.02, 0.100 - q * 0.004, 0.005, 0.013), (sx * 0.034, -0.165 - q * 0.014, 0.088 - q * 0.003, 0.002, 0.006)], n=8, sub=3)
        c.add(w)
    return c


# =============================================================================
# 4. EXPORT, VERIFY, PREVIEW
# =============================================================================

QUAD = {"Body": None, "Head": None, "Tail": None, "Leg_FL": None, "Leg_FR": None, "Leg_BL": None, "Leg_BR": None}
SPECS = [  # builder, required {node: parent}, (min height, max height), triangle budget
    (build_pedestrian, {"Body": None, "Head": None, "Backpack": None, "Hair_Short": "Head", "Hair_Long": "Head", "Beanie": "Head", "Arm_L": None, "Arm_R": None,
                        "Forearm_L": "Arm_L", "Forearm_R": "Arm_R", "Leg_L": None, "Leg_R": None, "Shin_L": "Leg_L", "Shin_R": "Leg_R"}, (1.70, 1.80), 13000),
    (build_dog, QUAD, (0.58, 0.68), 5000),
    (build_cat, QUAD, (0.28, 0.38), 5500),
    (build_crow, {"Body": None, "Head": None, "Wing_L": None, "Wing_R": None}, (0.22, 0.26), 4500),
    (build_cyclist, {"Body": None, "Bike_Frame": None, "Head": None, "Wheel_F": None, "Wheel_R": None, "Crank_Pedals": None, "Leg_L": None, "Leg_R": None,
                     "Shin_L": "Leg_L", "Shin_R": "Leg_R"}, (1.70, 1.80), 13000),
]


def export(c):
    bpy.ops.object.select_all(action="DESELECT")
    for ob in [c.root, *c.objs.values()]:
        ob.select_set(True)
    bpy.context.view_layer.objects.active = c.root
    bpy.ops.export_scene.gltf(filepath=str(OUT / c.file), export_format="GLB", use_selection=True, export_apply=False, export_yup=True,
                              export_materials="EXPORT", export_animations=False, export_skins=False, export_morph=False, export_texcoords=False)


def verify(c, need, height, budget):
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(OUT / c.file))
    bpy.context.view_layer.update()
    new = {o.name.split(".")[0]: o for o in bpy.data.objects if o not in before}
    lo, hi, tris = 1e9, -1e9, 0
    for nm, par in need.items():
        assert nm in new, f"{c.file}: joint node {nm} missing"
        o = new[nm]
        if par:
            assert o.parent and o.parent.name.split(".")[0] == par, f"{c.file}: {nm} must be a child of {par}"
        err = (o.matrix_world.translation - c.pivots[nm]).length
        assert err < 1e-4, f"{c.file}: {nm} pivot moved by {err:.4f} m"
        zs = [(o.matrix_world @ v.co).z for v in o.data.vertices]
        lo, hi = min(lo, *zs), max(hi, *zs)
        tris += len(o.data.polygons)
    print("     ", ", ".join(f"{nm} {len(new[nm].data.polygons)}" for nm in need), flush=True)
    assert abs(lo) < 0.012, f"{c.file}: feet at {lo:.4f}"
    assert height[0] <= hi <= height[1], f"{c.file}: height {hi:.3f} outside {height}"
    assert tris <= budget, f"{c.file}: {tris} tris > {budget}"
    for o in [o for o in bpy.data.objects if o not in before]:
        bpy.data.objects.remove(o, do_unlink=True)
    print(f"  OK {c.file:30s} {tris:6d} tris  {hi - lo:.3f} m tall  nodes: {', '.join(need)}", flush=True)


def preview(chars, path):
    sc = bpy.context.scene
    for c, x, k in zip(chars, (-1.6, -0.5, 0.35, 0.95, 2.3), (1, 1, 1.6, 1.8, 1)):
        c.root.location.x = x
        c.root.scale = (k, k, k)
        c.root.rotation_euler.z = math.radians(-55)
    for nm in ("Hair_Long", "Beanie"):
        chars[0].objs[nm].hide_render = True
    bpy.ops.mesh.primitive_plane_add(size=30)
    for en, rot in ((3.5, (50, 0, 30)), (1.2, (60, 0, -120))):
        l = bpy.data.objects.new("sun", bpy.data.lights.new("sun", "SUN")); l.data.energy = en
        l.rotation_euler = [math.radians(a) for a in rot]; sc.collection.objects.link(l)
    w = bpy.data.worlds.new("w"); sc.world = w; w.use_nodes = True
    w.node_tree.nodes["Background"].inputs[0].default_value = (0.5, 0.6, 0.75, 1)
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam")); sc.collection.objects.link(cam); sc.camera = cam
    cam.data.lens = 50; cam.location = (0.35, 6.6, 1.5)
    cam.rotation_euler = (Vector((0.35, 0, 0.82)) - cam.location).to_track_quat("-Z", "Y").to_euler()
    sc.render.engine = "BLENDER_EEVEE"
    sc.render.resolution_x, sc.render.resolution_y = 1900, 900
    sc.render.filepath = str(path)
    bpy.ops.render.render(write_still=True)


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    OUT.mkdir(parents=True, exist_ok=True)
    chars = []
    for build, need, height, budget in SPECS:
        c = build()
        bpy.context.view_layer.update()
        export(c)
        verify(c, need, height, budget)
        chars.append(c)
        for nm, ob in c.objs.items():      # free the joint names so the next character exports them unsuffixed
            ob.name = f"{c.root.name}__{nm}"
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    if "--preview" in argv:
        preview(chars, Path(argv[argv.index("--preview") + 1]).resolve())
    print(f"V9 animated characters: {len(chars)} articulated GLBs -> {OUT}", flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        traceback.print_exc()
        sys.exit(1)
