#!/usr/bin/env python3
"""
V15 M1 ULTRA HY-MOTION 1.0 AI SKELETAL ANIMATION & BIOMECHANICAL MOTION BAKER
==============================================================================
Stages open-source AI human skeletal motion generation (Tencent HY-Motion 1.0 /
HY-Motion-1.0-Lite + VAST-AI UniRig readiness) on the M1 Ultra Mac Studio
(`bot@cyberstudio.tailacb9e2.ts.net`, respecting Cyberstudio's GPU broker lease)
AND provides a built-in biomechanical motion baker (planted-foot IK gait engine + layered postural
harmonics) that immediately produces 60 FPS Godot 4.8 `Skeleton3D` humanoid keyframe tracks for
22 Portland citizen animation clips. Feet are pinned to the pavement at exactly `move_speed_mps`:

  Locomotion : walk_casual, walk_phone, walk_coffee, walk_groceries, walk_umbrella_rain, walk_brisk,
               jog, flee_sprint, walk_stroller, walk_elderly_cane
  Seated roll: wheelchair_push, electric_chair_drive
  Standing   : idle_chat_a, idle_chat_b, window_shop, film_emergency, cover_ears_siren,
               idle_phone_check, idle_smoke_cough
  Grounded   : sit_bench, injured_triage
  One-shot   : dive_dodge (sideways dive, tuck-and-roll, recovery)

Target Godot 4.8 `Skeleton3D` 19-bone humanoid hierarchy (Y-up, -Z forward, +X right):
  Pelvis -> Spine -> Chest -> Neck -> Head
                   -> Shoulder_L -> UpperArm_L -> Forearm_L -> Hand_L
                   -> Shoulder_R -> UpperArm_R -> Forearm_R -> Hand_R
         -> Thigh_L -> Shin_L -> Foot_L
         -> Thigh_R -> Shin_R -> Foot_R

USAGE:
  python3 scripts/m1_hymotion_rig_pipeline.py                         (same as --bake-biomech-library)
  python3 scripts/m1_hymotion_rig_pipeline.py --probe
  python3 scripts/m1_hymotion_rig_pipeline.py --bake-biomech-library --out godot_sim/assets_v4/npc_motion_clips.json
  python3 scripts/m1_hymotion_rig_pipeline.py --generate-clips --out godot_sim/assets_v4/npc_motion_clips.json
  python3 scripts/m1_hymotion_rig_pipeline.py --generate-clips --run-hymotion --out godot_sim/assets_v4/npc_motion_clips.json
"""

from __future__ import annotations

import argparse
import json
import math
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUT = ROOT / "godot_sim" / "assets_v4" / "npc_motion_clips.json"
STUDIO_HOST = "bot@cyberstudio.tailacb9e2.ts.net"
REMOTE_WORK_DIR = "/tmp/st9_hymotion_pipeline"
FPS = 60
BIOMECH_SOURCE = "biomech_ik_gait_v2"

SSH_RESILIENT_OPTS = [
    "-o", "ConnectTimeout=15",
    "-o", "ServerAliveInterval=15",
    "-o", "ServerAliveCountMax=3",
    "-o", "BatchMode=yes",
]

# =============================================================================
# GODOT 4.8 HUMANOID SKELETON3D SCHEMA & SMPL-22 RETARGETING MAP
# =============================================================================
# Coordinate system: Godot right-handed Y-up, -Z forward, +X right, -X left.
# Right-hand rule rotation sign summary (for downward limbs Thigh/Shin/UpperArm/Forearm):
#   +rx = swing forward (-Z) [hip flexion, elbow flexion, shoulder flexion, ankle dorsiflexion]
#   -rx = swing backward (+Z) [hip extension, knee flexion, ankle plantarflexion]
# For upward torso/head bones (Spine/Chest/Neck/Head):
#   -rx = lean/pitch forward (-Z), +rx = lean/pitch backward (+Z)
#   +ry = yaw left (-X),           -ry = yaw right (+X)
#   +rz = roll/tilt left (-X),     -rz = roll/tilt right (+X)
# For downward arms abduction (lifting outward from torso):
#   UpperArm_L: -rz abducts outward (-X), +rz adducts across chest (+X)
#   UpperArm_R: +rz abducts outward (+X), -rz adducts across chest (-X)

GODOT_HUMANOID_SKELETON: List[Tuple[str, Optional[str], Tuple[float, float, float]]] = [
    ("Pelvis",     None,         ( 0.000,  0.940,  0.000)),
    ("Spine",      "Pelvis",     ( 0.000,  0.110,  0.000)),
    ("Chest",      "Spine",      ( 0.000,  0.165,  0.000)),
    ("Neck",       "Chest",      ( 0.000,  0.225,  0.005)),
    ("Head",       "Neck",       ( 0.000,  0.105,  0.010)),
    ("Shoulder_L", "Chest",      (-0.075,  0.185,  0.000)),
    ("UpperArm_L", "Shoulder_L", (-0.125, -0.015,  0.000)),
    ("Forearm_L",  "UpperArm_L", ( 0.000, -0.280,  0.000)),
    ("Hand_L",     "Forearm_L",  ( 0.000, -0.255,  0.000)),
    ("Shoulder_R", "Chest",      ( 0.075,  0.185,  0.000)),
    ("UpperArm_R", "Shoulder_R", ( 0.125, -0.015,  0.000)),
    ("Forearm_R",  "UpperArm_R", ( 0.000, -0.280,  0.000)),
    ("Hand_R",     "Forearm_R",  ( 0.000, -0.255,  0.000)),
    ("Thigh_L",    "Pelvis",     (-0.095, -0.035,  0.000)),
    ("Shin_L",     "Thigh_L",    ( 0.000, -0.430,  0.000)),
    ("Foot_L",     "Shin_L",     ( 0.000, -0.415,  0.000)),
    ("Thigh_R",    "Pelvis",     ( 0.095, -0.035,  0.000)),
    ("Shin_R",     "Thigh_R",    ( 0.000, -0.430,  0.000)),
    ("Foot_R",     "Shin_R",     ( 0.000, -0.415,  0.000)),
]

BONE_NAMES: List[str] = [b[0] for b in GODOT_HUMANOID_SKELETON]

# SMPL-22 joint index -> Godot 19-bone mapping (spine2 + spine3 compose into Chest)
SMPL22_JOINT_NAMES: List[str] = [
    "pelvis", "left_hip", "right_hip", "spine1", "left_knee", "right_knee",
    "spine2", "left_ankle", "right_ankle", "spine3", "left_foot", "right_foot",
    "neck", "left_collar", "right_collar", "head",
    "left_shoulder", "right_shoulder", "left_elbow", "right_elbow",
    "left_wrist", "right_wrist",
]

SMPL22_TO_GODOT19: Dict[str, List[int]] = {
    "Pelvis":     [0],
    "Spine":      [3],
    "Chest":      [6, 9],
    "Neck":       [12],
    "Head":       [15],
    "Shoulder_L": [13],
    "UpperArm_L": [16],
    "Forearm_L":  [18],
    "Hand_L":     [20],
    "Shoulder_R": [14],
    "UpperArm_R": [17],
    "Forearm_R":  [19],
    "Hand_R":     [21],
    "Thigh_L":    [1],
    "Shin_L":     [4],
    "Foot_L":     [7, 10],
    "Thigh_R":    [2],
    "Shin_R":     [5],
    "Foot_R":     [8, 11],
}

# 22 Portland citizen animation clips (shared between HY-Motion 1.0 prompts & biomech baker).
# `strides` is the number of full gait cycles in the loop: several per loop leave room for breathing (0.25-0.32 Hz),
# glances and sips that do not repeat on every step. Speeds match the playback divisors in living_npcs.gd.
CLIP_SPECIFICATIONS: List[Dict[str, Any]] = [
    {
        "name": "walk_casual",
        "loop": True,
        "duration_s": 3.30,
        "strides": 3,
        "move_speed_mps": 1.35,
        "prompt": "A Portland pedestrian walks casually along a city sidewalk at a relaxed natural pace with subtle arm swing and counter-rotated shoulders.",
    },
    {
        "name": "walk_phone",
        "loop": True,
        "duration_s": 3.60,
        "strides": 3,
        "move_speed_mps": 1.05,
        "prompt": "A person walks slowly on a sidewalk while holding a smartphone in their right hand, looking down at the screen with occasional brief glances ahead.",
    },
    {
        "name": "jog",
        "loop": True,
        "duration_s": 3.50,
        "strides": 5,
        "move_speed_mps": 3.05,
        "prompt": "A neighborhood runner jogs briskly along a sidewalk with slight forward torso lean, springy knees, and rhythmic bent-elbow arm pump.",
    },
    {
        "name": "idle_chat_a",
        "loop": True,
        "duration_s": 6.40,
        "move_speed_mps": 0.0,
        "prompt": "A person stands on a sidewalk having an animated friendly conversation, shifting weight naturally between feet and gesturing with both hands.",
    },
    {
        "name": "idle_chat_b",
        "loop": True,
        "duration_s": 6.40,
        "move_speed_mps": 0.0,
        "prompt": "A person stands listening attentively in a sidewalk conversation, weight shifted onto one leg, nodding gently and resting arms casually.",
    },
    {
        "name": "window_shop",
        "loop": True,
        "duration_s": 6.60,
        "move_speed_mps": 0.0,
        "prompt": "A pedestrian pauses in front of a neighborhood storefront window, leaning slightly closer while scanning left and right across the window display.",
    },
    {
        "name": "sit_bench",
        "loop": True,
        "duration_s": 6.40,
        "move_speed_mps": 0.0,
        "prompt": "A person sits comfortably on a sidewalk bus bench with hands resting on thighs, relaxed breathing, and occasional glances down the street.",
    },
    {
        "name": "film_emergency",
        "loop": True,
        "duration_s": 3.20,
        "move_speed_mps": 0.0,
        "prompt": "A bystander stands in a braced stance holding a smartphone up with both hands to record a passing fire engine, panning their torso smoothly.",
    },
    {
        "name": "cover_ears_siren",
        "loop": True,
        "duration_s": 3.20,
        "move_speed_mps": 0.0,
        "prompt": "A pedestrian flinches at a loud fire engine siren, slightly crouching, hunching shoulders, and pressing both hands firmly over their ears.",
    },
    {
        "name": "flee_sprint",
        "loop": True,
        "duration_s": 3.40,
        "strides": 6,
        "move_speed_mps": 5.20,
        "prompt": "A panicked person sprints urgently away from danger with deep forward lean, high knee drive, and forceful pumping arms.",
    },
    {
        "name": "dive_dodge",
        "loop": False,
        "duration_s": 1.40,
        "move_speed_mps": 3.60,
        "prompt": "A pedestrian quickly crouches and dives sideways out of the roadway onto the curb, tucking into a protective absorb and pushing back up to a kneel.",
    },
    {
        "name": "walk_coffee",
        "loop": True,
        "duration_s": 3.50,
        "strides": 3,
        "move_speed_mps": 1.28,
        "prompt": "A pedestrian walks along a sidewalk holding a takeaway coffee cup level at chest height in their left hand, taking a brief sip every few steps while the right arm swings naturally.",
    },
    {
        "name": "walk_groceries",
        "loop": True,
        "duration_s": 3.45,
        "strides": 3,
        "move_speed_mps": 1.18,
        "prompt": "A person walks home with a heavy grocery bag hanging from their left hand, left shoulder pulled down and torso leaning right to counterbalance, with steady grounded steps.",
    },
    {
        "name": "walk_umbrella_rain",
        "loop": True,
        "duration_s": 4.00,
        "strides": 4,
        "move_speed_mps": 1.25,
        "prompt": "A pedestrian walks briskly through rain holding an open umbrella upright in their right hand, shoulders hunched slightly forward and steps short and quick.",
    },
    {
        "name": "walk_brisk",
        "loop": True,
        "duration_s": 3.7333,
        "strides": 4,
        "move_speed_mps": 1.72,
        "prompt": "An energetic commuter strides quickly along a sidewalk with a purposeful forward lean, crisp bent-elbow arm drive, and a fast heel-to-toe roll.",
    },
    {
        "name": "idle_phone_check",
        "loop": True,
        "duration_s": 7.00,
        "move_speed_mps": 0.0,
        "prompt": "A person stands relaxed with their weight on one hip, looking down at a smartphone in their right hand, scrolling with the thumb and briefly glancing up at traffic.",
    },
    {
        "name": "idle_smoke_cough",
        "loop": True,
        "duration_s": 4.00,
        "move_speed_mps": 0.0,
        "prompt": "A bystander near a structure fire covers their nose and mouth with one raised hand, hunched over and coughing, then looks back over their shoulder toward the fire.",
    },
    {
        "name": "injured_triage",
        "loop": True,
        "duration_s": 6.60,
        "move_speed_mps": 0.0,
        "prompt": "An injured person sits reclined on the ground cradling a hurt arm against their ribs, chest heaving slightly, weakly turning their head toward an approaching medic.",
    },
    {
        "name": "walk_stroller",
        "loop": True,
        "duration_s": 3.20,
        "strides": 3,
        "move_speed_mps": 1.15,
        "prompt": "A parent walks unhurriedly along a sidewalk pushing a baby stroller, both hands resting on the handlebar at waist height with soft elbows, now and then glancing down affectionately at the baby.",
    },
    {
        "name": "walk_elderly_cane",
        "loop": True,
        "duration_s": 3.60,
        "strides": 3,
        "move_speed_mps": 0.85,
        "prompt": "An elderly person walks with short careful steps and a slight forward stoop, planting a walking cane held in the right hand together with the left foot while the left arm swings gently.",
    },
    {
        "name": "wheelchair_push",
        "loop": True,
        "duration_s": 2.80,
        "move_speed_mps": 1.25,
        "prompt": "A manual wheelchair user rolls along a sidewalk, leaning slightly forward and driving both push-rims from behind the top of the wheel forward and down, then letting the hands swing back in a relaxed arc.",
    },
    {
        "name": "electric_chair_drive",
        "loop": True,
        "duration_s": 4.00,
        "move_speed_mps": 1.65,
        "prompt": "A person sits relaxed against the backrest of a motorized power wheelchair, steering with small right-hand joystick corrections, left hand on the armrest, scanning the street left and right.",
    },
]


# =============================================================================
# QUATERNION & ROTATION MATH (PURE STDLIB — ZERO EXTERNAL DEPENDENCIES!)
# =============================================================================

Quat = Tuple[float, float, float, float]  # (x, y, z, w)


def quat_normalize(q: Quat) -> Quat:
    x, y, z, w = q
    n = math.sqrt(x * x + y * y + z * z + w * w)
    if n < 1e-12:
        return (0.0, 0.0, 0.0, 1.0)
    inv = 1.0 / n
    return (x * inv, y * inv, z * inv, w * inv)


def quat_mul(a: Quat, b: Quat) -> Quat:
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return quat_normalize((
        aw * bx + ax * bw + ay * bz - az * by,
        aw * by - ax * bz + ay * bw + az * bx,
        aw * bz + ax * by - ay * bx + az * bw,
        aw * bw - ax * bx - ay * by - az * bz,
    ))


def quat_dot(a: Quat, b: Quat) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2] + a[3] * b[3]


def quat_align_hemisphere(q: Quat, prev: Optional[Quat]) -> Quat:
    if prev is not None and quat_dot(q, prev) < 0.0:
        return (-q[0], -q[1], -q[2], -q[3])
    return q


def euler_deg_to_quat(rx_deg: float, ry_deg: float, rz_deg: float) -> Quat:
    """Intrinsic YXZ (Godot standard Basis.from_euler default) Euler degrees -> unit quaternion (x,y,z,w)."""
    hx = math.radians(rx_deg) * 0.5
    hy = math.radians(ry_deg) * 0.5
    hz = math.radians(rz_deg) * 0.5
    cx, sx = math.cos(hx), math.sin(hx)
    cy, sy = math.cos(hy), math.sin(hy)
    cz, sz = math.cos(hz), math.sin(hz)
    # q = qy * qx * qz
    qx = (sx, 0.0, 0.0, cx)
    qy = (0.0, sy, 0.0, cy)
    qz = (0.0, 0.0, sz, cz)
    return quat_mul(quat_mul(qy, qx), qz)


def axis_angle_to_quat(ax: float, ay: float, az: float) -> Quat:
    angle = math.sqrt(ax * ax + ay * ay + az * az)
    if angle < 1e-10:
        return (0.0, 0.0, 0.0, 1.0)
    half = angle * 0.5
    s = math.sin(half) / angle
    return quat_normalize((ax * s, ay * s, az * s, math.cos(half)))


def quat_angle_deg(a: Quat, b: Quat) -> float:
    d = min(1.0, abs(quat_dot(a, b)))
    return math.degrees(2.0 * math.acos(d))


def quat_from_identity_deg(q: Quat) -> float:
    return quat_angle_deg(q, (0.0, 0.0, 0.0, 1.0))


def convert_smpl22_to_godot19(
    smpl_axis_angle: Sequence[Sequence[Sequence[float]]],
    root_trans: Optional[Sequence[Sequence[float]]] = None,
) -> Tuple[List[List[float]], Dict[str, List[List[float]]]]:
    """
    Convert 22-joint SMPL axis-angle sequence (T, 22, 3) + root translation (T, 3)
    from SMPL coordinates (+Y up, +Z forward, +X left) into Godot 4.8 Skeleton3D
    19-bone unit quaternions [x, y, z, w] and pelvis translation deltas (+Y up, -Z forward, +X right).
    """
    num_frames = len(smpl_axis_angle)
    bone_tracks: Dict[str, List[List[float]]] = {b: [] for b in BONE_NAMES}
    prev_q: Dict[str, Optional[Quat]] = {b: None for b in BONE_NAMES}
    root_pos_track: List[List[float]] = []

    base_ty = float(root_trans[0][1]) if (root_trans and len(root_trans) > 0) else 0.94

    for t in range(num_frames):
        joints_aa = smpl_axis_angle[t]
        # Proper rotation C = diag(-1, 1, -1) rotates SMPL +Z-forward -> Godot -Z-forward
        smpl_q: List[Quat] = []
        for j_idx in range(22):
            ax, ay, az = joints_aa[j_idx]
            smpl_q.append(axis_angle_to_quat(-float(ax), float(ay), -float(az)))

        for bname, smpl_indices in SMPL22_TO_GODOT19.items():
            q = smpl_q[smpl_indices[0]]
            for extra_idx in smpl_indices[1:]:
                if bname.startswith("Foot_"):
                    # Blend 35% of SMPL toe flexion into ankle/foot bone cleanly
                    ex_aa = joints_aa[extra_idx]
                    q_toe = axis_angle_to_quat(-float(ex_aa[0]) * 0.35, float(ex_aa[1]) * 0.25, -float(ex_aa[2]) * 0.25)
                    q = quat_mul(q, q_toe)
                else:
                    q = quat_mul(q, smpl_q[extra_idx])
            q = quat_align_hemisphere(q, prev_q[bname])
            prev_q[bname] = q
            bone_tracks[bname].append([round(q[0], 5), round(q[1], 5), round(q[2], 5), round(q[3], 5)])

        if root_trans is not None and t < len(root_trans):
            tx, ty, tz = root_trans[t]
            root_pos_track.append([round(-float(tx), 4), round(float(ty) - base_ty, 4), round(-float(tz), 4)])
        else:
            root_pos_track.append([0.0, 0.0, 0.0])

    return root_pos_track, bone_tracks


# =============================================================================
# BIOMECHANICAL MOTION BAKER v2 (22 PORTLAND CITIZEN CLIPS @ 60 FPS)
# =============================================================================
# Feet are solved, not guessed. During stance the sole is pinned to the pavement while the body travels over it at
# exactly `move_speed_mps`; hip, knee and ankle fall out of analytic two-bone IK against the moving pelvis. Swing is a
# clamped cubic spline in joint space whose end slopes match stance, so every leg channel is C1 all the way round.
# Hands that hold or touch something (cup, phone, umbrella, ears, mouth, ribs) are solved with the same IK.

Vec3 = Tuple[float, float, float]
IDENT: Quat = (0.0, 0.0, 0.0, 1.0)
TAU = 2.0 * math.pi
GRAVITY = 9.81

_REST: Dict[str, Vec3] = {n: rp for n, _p, rp in GODOT_HUMANOID_SKELETON}
_PARENT: Dict[str, Optional[str]] = {n: p for n, p, _rp in GODOT_HUMANOID_SKELETON}
PELVIS_H = _REST["Pelvis"][1]
L_THIGH = -_REST["Shin_L"][1]
L_SHIN = -_REST["Foot_L"][1]
L_UPPER = -_REST["Forearm_L"][1]
L_FORE = -_REST["Hand_L"][1]
ANKLE_H = PELVIS_H + _REST["Thigh_L"][1] - L_THIGH - L_SHIN   # 0.060 m sole-to-ankle
# Rigid outsole rocker points in Foot_* space (v15_skeleton_citizen.glb sneaker: heel rear & toe bumper)
HEEL_PT: Vec3 = (0.0, -ANKLE_H, 0.058)
TOE_PT: Vec3 = (0.0, -ANKLE_H + 0.004, -0.165)


def _clamp(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else (hi if v > hi else v)


def _lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def _add(a: Sequence[float], b: Sequence[float]) -> Vec3:
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def _sub(a: Sequence[float], b: Sequence[float]) -> Vec3:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _mul(a: Sequence[float], s: float) -> Vec3:
    return (a[0] * s, a[1] * s, a[2] * s)


def _dot(a: Sequence[float], b: Sequence[float]) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a: Sequence[float], b: Sequence[float]) -> Vec3:
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _unit(a: Sequence[float]) -> Vec3:
    n = math.sqrt(_dot(a, a))
    return _mul(a, 1.0 / n) if n > 1e-9 else (0.0, 1.0, 0.0)


def _vmix(a: Sequence[float], b: Sequence[float], t: float) -> Vec3:
    return (_lerp(a[0], b[0], t), _lerp(a[1], b[1], t), _lerp(a[2], b[2], t))


def quat_inv(q: Quat) -> Quat:
    return (-q[0], -q[1], -q[2], q[3])


def quat_rotate(q: Quat, v: Sequence[float]) -> Vec3:
    x, y, z, w = q
    tx = 2.0 * (y * v[2] - z * v[1])
    ty = 2.0 * (z * v[0] - x * v[2])
    tz = 2.0 * (x * v[1] - y * v[0])
    return (v[0] + w * tx + y * tz - z * ty, v[1] + w * ty + z * tx - x * tz, v[2] + w * tz + x * ty - y * tx)


def quat_log_deg(q: Quat) -> Vec3:
    """Shortest-arc rotation vector in degrees."""
    x, y, z, w = q if q[3] >= 0.0 else (-q[0], -q[1], -q[2], -q[3])
    s = math.sqrt(x * x + y * y + z * z)
    if s < 1e-12:
        return (0.0, 0.0, 0.0)
    k = math.degrees(2.0 * math.atan2(s, w)) / s
    return (x * k, y * k, z * k)


def quat_scale(q: Quat, t: float) -> Quat:
    r = quat_log_deg(q)
    k = math.radians(t)
    return axis_angle_to_quat(r[0] * k, r[1] * k, r[2] * k)


def quat_slerp(a: Quat, b: Quat, t: float) -> Quat:
    return quat_mul(a, quat_scale(quat_mul(quat_inv(a), b), t))


def quat_from_axes(x: Vec3, y: Vec3, z: Vec3) -> Quat:
    m00, m10, m20 = x
    m01, m11, m21 = y
    m02, m12, m22 = z
    tr = m00 + m11 + m22
    if tr > 0.0:
        s = math.sqrt(tr + 1.0) * 2.0
        return quat_normalize(((m21 - m12) / s, (m02 - m20) / s, (m10 - m01) / s, 0.25 * s))
    if m00 > m11 and m00 > m22:
        s = math.sqrt(1.0 + m00 - m11 - m22) * 2.0
        return quat_normalize((0.25 * s, (m01 + m10) / s, (m02 + m20) / s, (m21 - m12) / s))
    if m11 > m22:
        s = math.sqrt(1.0 + m11 - m00 - m22) * 2.0
        return quat_normalize(((m01 + m10) / s, 0.25 * s, (m12 + m21) / s, (m02 - m20) / s))
    s = math.sqrt(1.0 + m22 - m00 - m11) * 2.0
    return quat_normalize(((m02 + m20) / s, (m12 + m21) / s, 0.25 * s, (m10 - m01) / s))


def quat_to_euler_yxz_deg(q: Quat) -> Vec3:
    """Inverse of euler_deg_to_quat (away from +-90 deg pitch)."""
    x, y, z, w = q
    sx = _clamp(2.0 * (w * x - y * z), -1.0, 1.0)
    return (
        math.degrees(math.asin(sx)),
        math.degrees(math.atan2(2.0 * (x * z + w * y), 1.0 - 2.0 * (x * x + y * y))),
        math.degrees(math.atan2(2.0 * (x * y + w * z), 1.0 - 2.0 * (x * x + z * z))),
    )


# --- Smooth periodic envelopes ---------------------------------------------------------------------------------

def _smoother(t: float) -> float:
    t = _clamp(t, 0.0, 1.0)
    return t * t * t * (t * (t * 6.0 - 15.0) + 10.0)


def _bell(u: float, center: float, width: float) -> float:
    """Raised-cosine pulse on periodic [0, 1) phase."""
    d = ((u - center + 0.5) % 1.0) - 0.5
    return 0.0 if abs(d) >= width else 0.5 * (1.0 + math.cos(math.pi * d / width))


def _hold(u: float, start: float, end: float, ease: float) -> float:
    """Periodic ease-in / hold / ease-out window: rises from `start`, is back at zero by `end`."""
    d = (u - start) % 1.0
    span = (end - start) % 1.0
    return 0.0 if d >= span else _smoother(d / ease) * _smoother((span - d) / ease)


def _drift(u: float, seed: float) -> float:
    """Organic postural noise in about [-1, 1] that closes exactly over the loop."""
    return (
        0.50 * math.sin(TAU * u + 1.9 * seed)
        + 0.30 * math.sin(TAU * 2.0 * u + 3.1 * seed + 0.7)
        + 0.16 * math.sin(TAU * 3.0 * u + 4.7 * seed + 1.9)
        + 0.08 * math.sin(TAU * 5.0 * u + 2.3 * seed + 0.4)
    )


def _clamped_spline(xs: Sequence[float], ys: Sequence[float], d0: float, d1: float):
    """C2 cubic spline through the knots with prescribed end slopes."""
    n = len(xs)
    h = [xs[i + 1] - xs[i] for i in range(n - 1)]
    m = [0.0] * n
    m[0], m[-1] = d0, d1
    if n > 2:
        k = n - 2
        diag = [2.0 * (1.0 / h[i] + 1.0 / h[i + 1]) for i in range(k)]
        rhs = [3.0 * ((ys[i + 1] - ys[i]) / h[i] ** 2 + (ys[i + 2] - ys[i + 1]) / h[i + 1] ** 2) for i in range(k)]
        rhs[0] -= d0 / h[0]
        rhs[-1] -= d1 / h[-1]
        for i in range(1, k):
            f = (1.0 / h[i]) / diag[i - 1]
            diag[i] -= f / h[i]
            rhs[i] -= f * rhs[i - 1]
        for i in range(k - 1, -1, -1):
            nxt = m[i + 2] / h[i + 1] if i < k - 1 else 0.0
            m[i + 1] = (rhs[i] - nxt) / diag[i]

    def ev(x: float) -> float:
        i = 0
        while i < n - 2 and x > xs[i + 1]:
            i += 1
        t = (x - xs[i]) / h[i]
        t2, t3 = t * t, t * t * t
        return (
            (2 * t3 - 3 * t2 + 1) * ys[i] + (t3 - 2 * t2 + t) * h[i] * m[i]
            + (-2 * t3 + 3 * t2) * ys[i + 1] + (t3 - t2) * h[i] * m[i + 1]
        )
    return ev


def _keys(u: float, *kv: Tuple[float, float]) -> float:
    """Shape-preserving (PCHIP) keyframe curve: C1, no overshoot, flat ends."""
    n = len(kv)
    if u <= kv[0][0]:
        return kv[0][1]
    if u >= kv[-1][0]:
        return kv[-1][1]
    h = [kv[i + 1][0] - kv[i][0] for i in range(n - 1)]
    s = [(kv[i + 1][1] - kv[i][1]) / h[i] for i in range(n - 1)]

    def slope(i: int) -> float:
        if i == 0 or i == n - 1 or s[i - 1] * s[i] <= 0.0:
            return 0.0
        w1, w2 = 2 * h[i] + h[i - 1], h[i] + 2 * h[i - 1]
        return (w1 + w2) / (w1 / s[i - 1] + w2 / s[i])

    i = 0
    while u > kv[i + 1][0]:
        i += 1
    t = (u - kv[i][0]) / h[i]
    t2, t3 = t * t, t * t * t
    return (
        (2 * t3 - 3 * t2 + 1) * kv[i][1] + (t3 - 2 * t2 + t) * h[i] * slope(i)
        + (-2 * t3 + 3 * t2) * kv[i + 1][1] + (t3 - t2) * h[i] * slope(i + 1)
    )


# --- Pose, forward kinematics & analytic IK ---------------------------------------------------------------------

def _side_suffix(side: int) -> str:
    return "_L" if side < 0 else "_R"


def _solve_leg(root: Vec3, q_pelvis: Quat, side: int, ankle: Vec3, thigh_yaw: float, q_foot: Quat) -> List[float]:
    """Ankle world target -> [thigh_x, thigh_z, knee_flex, ankle_x, ankle_y, ankle_z] degrees."""
    hip = _add(_add(_REST["Pelvis"], root), quat_rotate(q_pelvis, _REST["Thigh" + _side_suffix(side)]))
    d = quat_rotate(quat_inv(q_pelvis), _sub(ankle, hip))
    d = quat_rotate(quat_inv(euler_deg_to_quat(0.0, thigh_yaw, 0.0)), d)
    dist = _clamp(math.sqrt(_dot(d, d)), 0.15, (L_THIGH + L_SHIN) * 0.99995)
    k = math.acos(_clamp((dist * dist - L_THIGH ** 2 - L_SHIN ** 2) / (2.0 * L_THIGH * L_SHIN), -1.0, 1.0))
    y0, z0 = -(L_THIGH + L_SHIN * math.cos(k)), L_SHIN * math.sin(k)
    g = math.asin(_clamp(-d[0] / y0, -1.0, 1.0))
    ax = math.atan2(d[2], d[1]) - math.atan2(z0, y0 * math.cos(g))
    ax = (ax + math.pi) % TAU - math.pi
    tx, tz, kd = math.degrees(ax), math.degrees(g), math.degrees(k)
    q_shin = quat_mul(quat_mul(q_pelvis, euler_deg_to_quat(tx, thigh_yaw, tz)), euler_deg_to_quat(-kd, 0.0, 0.0))
    ex, ey, ez = quat_to_euler_yxz_deg(quat_mul(quat_inv(q_shin), q_foot))
    return [tx, tz, kd, ex, ey, ez]


class _Pose:
    """One frame: pelvis offset from rest plus 19 local bone rotations."""

    def __init__(self) -> None:
        self.root: Vec3 = (0.0, 0.0, 0.0)
        self.q: Dict[str, Quat] = {b: IDENT for b in BONE_NAMES}

    def set(self, bone: str, rx: float, ry: float = 0.0, rz: float = 0.0) -> None:
        self.q[bone] = euler_deg_to_quat(rx, ry, rz)

    def world(self, bone: str) -> Tuple[Vec3, Quat]:
        parent = _PARENT[bone]
        if parent is None:
            return _add(_REST[bone], self.root), self.q[bone]
        pp, pq = self.world(parent)
        return _add(pp, quat_rotate(pq, _REST[bone])), quat_mul(pq, self.q[bone])

    def point(self, bone: str, local: Vec3) -> Vec3:
        p, q = self.world(bone)
        return _add(p, quat_rotate(q, local))

    def set_leg(self, side: int, ch: Sequence[float], thigh_yaw: float) -> None:
        s = _side_suffix(side)
        self.set("Thigh" + s, ch[0], thigh_yaw, ch[1])
        self.set("Shin" + s, -ch[2])
        self.set("Foot" + s, ch[3], ch[4], ch[5])

    def plant(self, side: int, ankle: Vec3, toe_out: float, pitch: float = 0.0, knee_out: Optional[float] = None) -> None:
        """Pin a foot in the world; `toe_out` / `knee_out` open away from the midline."""
        pelvis_yaw = quat_to_euler_yxz_deg(self.q["Pelvis"])[1]
        ty = -side * (toe_out * 0.7 if knee_out is None else knee_out) - pelvis_yaw * 0.75
        q_foot = euler_deg_to_quat(pitch, -side * toe_out, 0.0)
        self.set_leg(side, _solve_leg(self.root, self.q["Pelvis"], side, ankle, ty, q_foot), ty)

    def stand(self, x: float, z: float, feet: Sequence[Tuple[float, float, float]], flex: Sequence[float]) -> None:
        """Stand on two planted feet (x, z, toe_out); pelvis height follows from the minimum knee flexion of each leg."""
        ys: List[float] = []
        for (fx, fz, _to), side, kmin in zip(feet, (-1, 1), flex):
            off = quat_rotate(self.q["Pelvis"], _REST["Thigh" + _side_suffix(side)])
            reach2 = L_THIGH ** 2 + L_SHIN ** 2 + 2.0 * L_THIGH * L_SHIN * math.cos(math.radians(kmin))
            dx, dz = x + off[0] - fx, z + off[2] - fz
            ys.append(ANKLE_H + math.sqrt(max(0.01, reach2 - dx * dx - dz * dz)) - off[1])
        lo = min(ys)
        y = lo - math.log(sum(math.exp(-250.0 * (v - lo)) for v in ys)) / 250.0
        self.root = (x, y - PELVIS_H, z)
        for (fx, fz, to), side in zip(feet, (-1, 1)):
            self.plant(side, (fx, ANKLE_H, fz), to)

    def look(self, yaw: float, pitch: float, roll: float = 0.0, leak: float = 0.12) -> None:
        """Vestibular gaze lock: neck and head cancel torso motion so the face holds a world direction."""
        _p, qc = self.world("Chest")
        want = quat_slerp(euler_deg_to_quat(pitch, yaw, roll), qc, leak)
        r = quat_mul(quat_inv(qc), want)
        self.q["Neck"] = quat_scale(r, 0.42)
        self.q["Head"] = quat_mul(quat_inv(self.q["Neck"]), r)

    def forearm(self, side: int, flex: float, pron: float) -> None:
        """Elbow as a clean hinge followed by pronation (+ turns the thumb inward)."""
        self.q["Forearm" + _side_suffix(side)] = quat_mul(
            euler_deg_to_quat(flex, 0.0, 0.0), euler_deg_to_quat(0.0, side * pron, 0.0))

    def reach(self, side: int, wrist: Vec3, q_hand: Quat, pole: Vec3) -> None:
        """Two-bone arm IK with the elbow toward `pole`; wrist twist is carried by forearm pronation."""
        s = _side_suffix(side)
        _pp, q_sh = self.world("Shoulder" + s)
        sh = self.point("Shoulder" + s, _REST["UpperArm" + s])
        to = _sub(wrist, sh)
        dist = _clamp(math.sqrt(_dot(to, to)), 0.10, (L_UPPER + L_FORE) * 0.995)
        u = _unit(to)
        p = _unit(_sub(pole, _mul(u, _dot(pole, u))))
        ca = _clamp((L_UPPER ** 2 + dist ** 2 - L_FORE ** 2) / (2.0 * L_UPPER * dist), -1.0, 1.0)
        e_dir = _add(_mul(u, ca), _mul(p, math.sqrt(max(0.0, 1.0 - ca * ca))))
        f_dir = _unit(_sub(_mul(u, dist), _mul(e_dir, L_UPPER)))
        ck = _clamp(_dot(e_dir, f_dir), -1.0, 1.0)
        y_ax = _mul(e_dir, -1.0)
        z_ax = _unit(_mul(_add(f_dir, _mul(y_ax, ck)), -1.0))
        q_ua = quat_from_axes(_cross(y_ax, z_ax), y_ax, z_ax)
        q_el = euler_deg_to_quat(math.degrees(math.acos(ck)), 0.0, 0.0)
        loc = quat_mul(quat_inv(quat_mul(q_ua, q_el)), q_hand)
        tw = quat_normalize((0.0, loc[1], 0.0, loc[3]))
        self.q["UpperArm" + s] = quat_mul(quat_inv(q_sh), q_ua)
        self.q["Forearm" + s] = quat_mul(q_el, tw)
        self.q["Hand" + s] = quat_mul(quat_inv(tw), loc)

    def touch(self, side: int, at: Vec3, q_hand: Quat, grip: Vec3, pole: Vec3) -> None:
        """Place hand-local point `grip` (x measured toward the palm) onto world point `at`."""
        self.reach(side, _sub(at, quat_rotate(q_hand, (-side * grip[0], grip[1], grip[2]))), q_hand, pole)


def _hand(side: int, fingers: Vec3, palm: Vec3) -> Quat:
    """World hand orientation from finger direction and palm normal (the thumb edge is Hand-local -Z)."""
    y = _mul(_unit(fingers), -1.0)
    px = _mul(palm, -float(side))
    x = _unit(_sub(px, _mul(y, _dot(px, y))))
    return quat_from_axes(x, y, _cross(x, y))


PALM: Vec3 = (0.022, -0.055, -0.006)
# Anatomical landmarks in Head space (v15_skeleton_citizen.glb)
MOUTH: Vec3 = (0.0, 0.028, -0.092)
CHIN: Vec3 = (0.0, -0.020, -0.060)


# --- Gait engine ------------------------------------------------------------------------------------------------
# Leg phase p: 0 heel-strike -> loading response -> mid-stance vault -> toe-off at `stance` -> swing -> 1.
# The left leg runs at phase u, the right half a cycle later.

LOOP_START = 0.20      # loops begin in left mid-stance, so the seam never lands on a heel-strike

GAIT_DEFAULTS: Dict[str, float] = dict(
    stance=0.61, under=0.215, heel_end=0.12, heel_rise=0.35, roll_exp=2.0, slap=1.0, width=0.068, toe_out=6.0,
    knee_strike=6.0, ankle_strike=10.0, ankle_push=-18.0,
    knee_swing=58.0, knee_swing_at=0.33, hip_over=3.0, hip_mid=0.50, ankle_clear=3.0,
    bob=0.018, bob_low=0.055, sway=0.020, surge=0.006, yaw=7.0, list=4.0, lean=-2.0, pitch2=1.0,
    spine_lean=-1.5, chest_lean=-1.0, chest_yaw=6.5, chest_lag=0.05, breath=1.0,
    arm=20.0, arm_off=2.0, arm_lag=0.045, arm_abd=6.0, elbow=20.0, elbow_amp=11.0, elbow_lag_s=0.10,
    wrist=5.0, pron=22.0, clav=3.5, clav_up=0.0,
    roll=0.0, side_shift=0.0,
)

GAITS: Dict[str, Dict[str, float]] = {
    "walk_casual": dict(
        under=0.236, bob=0.013, bob_low=0.02, heel_end=0.112, heel_rise=0.28, roll_exp=3.042, knee_strike=3,
        ankle_push=-10.587, knee_swing_at=0.283, hip_over=5.5, hip_mid=0.823, ankle_clear=5.023, slap=0),
    "walk_phone": dict(
        bob=0.011, yaw=6.0, list=3.2, arm=14.0, chest_yaw=6.0, knee_swing=56.0, sway=0.022, spine_lean=-3.0,
        chest_lean=-4.0, arm_off=0.0, under=0.247, bob_low=0.02, heel_end=0.132, heel_rise=0.326, roll_exp=3.2,
        knee_strike=3.343, ankle_push=-8, knee_swing_at=0.307, hip_over=5.469, hip_mid=0.618, ankle_clear=8,
        slap=0.121),
    "walk_coffee": dict(
        bob=0.016, yaw=6.5, arm=19.0, under=0.242, bob_low=0.02, heel_end=0.104, heel_rise=0.305, roll_exp=3.133,
        knee_strike=4.032, ankle_push=-8.901, knee_swing_at=0.284, hip_over=5.5, hip_mid=0.784, ankle_clear=5.785,
        slap=0.159),
    "walk_groceries": dict(
        bob=0.011, yaw=6.0, list=3.0, sway=0.024, width=0.078, stance=0.625, arm=17.0, chest_yaw=6.0, roll=-3.2,
        side_shift=0.012, lean=-3.0, under=0.242, bob_low=0.025, heel_end=0.122, heel_rise=0.286, roll_exp=3.2,
        knee_strike=3.047, ankle_push=-10.309, knee_swing_at=0.261, hip_over=5.5, hip_mid=0.86, ankle_clear=3.692,
        slap=0),
    "walk_umbrella_rain": dict(
        bob=0.011, yaw=6.0, lean=-3.5, spine_lean=-4.0, chest_lean=-5.0, arm=15.0, elbow=32.0, chest_yaw=6.0,
        clav_up=5.0, under=0.243, bob_low=0.02, heel_end=0.13, heel_rise=0.32, roll_exp=3.2, knee_strike=3,
        ankle_push=-8, knee_swing_at=0.25, hip_over=5.5, hip_mid=0.626, ankle_clear=8, slap=0.124),
    "walk_brisk": dict(
        stance=0.585, bob=0.017, yaw=8.0, list=4.6, lean=-4.5, spine_lean=-3.0, chest_lean=-2.0, chest_yaw=7.5,
        arm=29.0, arm_off=3.0, elbow=52.0, elbow_amp=17.0, clav=5.0, width=0.055, toe_out=4.5, under=0.234,
        bob_low=0.02, heel_end=0.105, heel_rise=0.28, roll_exp=3.049, knee_strike=3, ankle_push=-8,
        knee_swing_at=0.3, hip_over=5.5, hip_mid=0.672, ankle_clear=8, slap=0),
    "jog": dict(
        stance=0.37, under=0.131, heel_end=0.07, heel_rise=0.144, width=0.04, toe_out=4.0, knee_strike=21.432,
        ankle_strike=8, knee_swing=85.0, knee_swing_at=0.53, hip_over=18.885, ankle_clear=8.888, bob=0.03,
        bob_low=0.12, sway=0.012, surge=0.01, yaw=8.0, list=4.5, lean=-7.0, pitch2=1.8, spine_lean=-4.0,
        chest_lean=-3.0, chest_yaw=8.0, chest_lag=0.03, arm=32.0, arm_off=-4.0, arm_lag=0.03, arm_abd=10.0,
        elbow=88.0, elbow_amp=14.0, elbow_lag_s=0.08, wrist=5.0, pron=30.0, clav=6.0, roll_exp=1.638,
        ankle_push=-12.795, hip_mid=0.2, slap=0),
    "flee_sprint": dict(
        stance=0.26, under=0.094, heel_end=0.07, heel_rise=0.122, width=0.032, toe_out=3.0, knee_strike=21.355,
        ankle_strike=8, knee_swing=98.0, knee_swing_at=0.55, hip_over=20, ankle_clear=8.016, bob=0.021,
        bob_low=0.09, sway=0.01, surge=0.01, yaw=8.0, list=5.0, lean=-12.0, pitch2=2.2, spine_lean=-7.0,
        chest_lean=-5.0, chest_yaw=8.0, chest_lag=0.03, arm=50.0, arm_off=0.0, arm_lag=0.03, arm_abd=12.0,
        elbow=92.0, elbow_amp=18.0, elbow_lag_s=0.08, wrist=6.0, pron=30.0, clav=8.0, roll_exp=1.6,
        ankle_push=-2.179, hip_mid=0.2, slap=0),
    "walk_stroller": dict(
        bob=0.011, yaw=5.0, list=3.0, lean=-3.0, spine_lean=-3.5, chest_lean=-4.0, chest_yaw=3.5, sway=0.016, clav=1.0,
        under=0.240, bob_low=0.02, heel_end=0.115, heel_rise=0.30, roll_exp=3.1, knee_strike=3.5, ankle_push=-9.0,
        knee_swing_at=0.283, hip_over=5.0, hip_mid=0.78, ankle_clear=6.0, slap=0.05),
    "walk_elderly_cane": dict(
        stance=0.655, bob=0.007, yaw=4.0, list=2.4, lean=-2.5, spine_lean=-5.5, chest_lean=-6.0, chest_yaw=3.5, sway=0.024,
        width=0.082, toe_out=9.0, arm=11.0, arm_off=1.0, arm_abd=9.0, elbow=24.0, elbow_amp=6.0, clav=1.5, pitch2=0.6,
        under=0.262, bob_low=0.02, heel_end=0.130, heel_rise=0.37, roll_exp=2.8, knee_strike=9.0, ankle_strike=5.0,
        ankle_push=-4.0, knee_swing=51.0, knee_swing_at=0.33, hip_over=4.5, hip_mid=0.66, ankle_clear=10.0, slap=0.2),
}


class _Gait:
    """Calibrated cyclic gait: solves pelvis height, heel-strike and push-off angles for the requested ankle/knee poses."""

    def __init__(self, speed: float, period: float, cfg: Dict[str, float]) -> None:
        self.c = dict(GAIT_DEFAULTS, **cfg)
        self.v, self.T = speed, period
        self.stride = speed * period
        self.drop, self.pitch_strike, self.pitch_push = -0.045, 24.0, 55.0
        s = self.c["stance"]
        for _ in range(9):
            # Straightest stance knee (strike or vault) sets the pelvis height, so the leg never locks out
            lo, hi = -0.14, 0.03
            for _bisect in range(15):
                self.drop = 0.5 * (lo + hi)
                if min(self._stance(-1, s * f)[2] for f in (0.0, 0.48, 0.56, 0.64, 0.72, 0.80, 0.90, 1.0)) < self.c["knee_strike"]:
                    hi = self.drop
                else:
                    lo = self.drop
            for _angle in range(3):
                self.pitch_strike = _clamp(self.pitch_strike + 0.7 * (self.c["ankle_strike"] - self._stance(-1, 0.0)[3]), 0.0, 40.0)
                self.pitch_push = _clamp(self.pitch_push - 0.5 * (self.c["ankle_push"] - self._stance(-1, s)[3]), 15.0, 80.0)
        self.swing = {side: self._fit_swing(side) for side in (-1, 1)}

    def pelvis(self, u: float) -> Tuple[Vec3, Quat]:
        c, w = self.c, TAU * u
        y = self.drop - c["bob"] * math.cos(2.0 * (w - TAU * c["bob_low"]))
        root = (c["side_shift"] - c["sway"] * math.sin(w - 0.15), y, c["surge"] * math.sin(2.0 * w - 0.4))
        return root, euler_deg_to_quat(
            c["lean"] - c["pitch2"] * math.cos(2.0 * w - 0.6),
            -c["yaw"] * math.cos(w - 0.10),
            c["roll"] * 0.3 - c["list"] * math.sin(w + 0.30))

    def thigh_yaw(self, side: int, u: float) -> float:
        return 0.8 * self.c["yaw"] * math.cos(TAU * u - 0.10) - side * self.c["toe_out"] * 0.5

    def foot_pitch(self, p: float) -> float:
        c = self.c
        if p < c["heel_end"]:
            # Forefoot is already coming down at contact (`slap` 2 = from rest, 0 = fastest), which cushions the knee
            x = max(0.0, p) / c["heel_end"]
            return self.pitch_strike * (1.0 - x) ** 2 * (1.0 + c["slap"] * x)
        if p > c["heel_rise"]:
            return -self.pitch_push * ((p - c["heel_rise"]) / (c["stance"] - c["heel_rise"])) ** c["roll_exp"]
        return 0.0

    def _stance(self, side: int, p: float) -> List[float]:
        """Leg channels with the sole pinned to ground that recedes at exactly the travel speed."""
        u = p if side < 0 else p + 0.5
        root, qp = self.pelvis(u)
        pitch = self.foot_pitch(p)
        q_foot = euler_deg_to_quat(pitch, -side * self.c["toe_out"], 0.0)
        flat = (side * self.c["width"], ANKLE_H, (p - self.c["under"]) * self.stride)
        pivot = HEEL_PT if pitch > 0.0 else TOE_PT
        q_flat = euler_deg_to_quat(0.0, -side * self.c["toe_out"], 0.0)
        ankle = _sub(_add(flat, quat_rotate(q_flat, pivot)), quat_rotate(q_foot, pivot))
        return _solve_leg(root, qp, side, ankle, self.thigh_yaw(side, u), q_foot)

    def _fit_swing(self, side: int) -> List[Any]:
        c, s, e = self.c, self.c["stance"], 1e-4
        a, b = self._stance(side, s), self._stance(side, 0.0)
        da = [(x - y) / e for x, y in zip(a, self._stance(side, s - e))]
        db = [(y - x) / e for x, y in zip(b, self._stance(side, e))]
        span = 1.0 - s
        at = lambda f: s + f * span  # noqa: E731
        inner: List[List[Tuple[float, float]]] = [[] for _ in range(6)]
        inner[0] = [(at(0.42), _lerp(a[0], b[0], c["hip_mid"])), (at(0.80), b[0] + c["hip_over"])]
        inner[2] = [(at(c["knee_swing_at"]), c["knee_swing"]), (at(0.88), b[2] + 3.0)]
        inner[3] = [(at(0.40), c["ankle_clear"] - 3.0), (at(0.75), c["ankle_clear"])]
        return [
            _clamped_spline([s] + [k[0] for k in inner[i]] + [1.0], [a[i]] + [k[1] for k in inner[i]] + [b[i]], da[i], db[i])
            for i in range(6)
        ]

    def leg(self, side: int, u: float) -> List[float]:
        p = (u if side < 0 else u + 0.5) % 1.0
        if p <= self.c["stance"]:
            return self._stance(side, p)
        return [f(p) for f in self.swing[side]]

    def pose(self, u: float, breath: float, arms: Sequence[int] = (-1, 1)) -> _Pose:
        """Full-body cyclic pose at gait phase `u`; `arms` lists the sides that swing freely."""
        c, w = self.c, TAU * u
        P = _Pose()
        P.root, P.q["Pelvis"] = self.pelvis(u)
        for side in (-1, 1):
            P.set_leg(side, self.leg(side, u), self.thigh_yaw(side, u))
        lag = TAU * c["chest_lag"]
        # Spine first unwinds the pelvis, then the ribcage carries on into counter-rotation.
        total = c["yaw"] * math.cos(w - 0.10) + c["chest_yaw"] * math.cos(w - lag)
        early = c["yaw"] * math.cos(w - 0.5 * lag)
        P.set("Spine", c["spine_lean"] + 0.5 * c["pitch2"] * math.cos(2.0 * w - 0.9) + 0.5 * breath * c["breath"],
              0.55 * early, c["roll"] * 0.35 + 0.50 * c["list"] * math.sin(w + 0.20))
        P.set("Chest", c["chest_lean"] + 0.4 * c["pitch2"] * math.cos(2.0 * w - 1.2) + 1.1 * breath * c["breath"],
              total - 0.55 * early, c["roll"] * 0.35 + 0.62 * c["list"] * math.sin(w + 0.05))
        for side in (-1, 1):
            s = _side_suffix(side)
            ph = w - TAU * c["arm_lag"]
            fwd = side * math.cos(ph)
            P.set("Shoulder" + s, 0.6 * breath, side * c["clav"] * fwd,
                  side * (c["clav_up"] + 1.0 + 0.8 * breath + 1.2 * abs(c["clav"]) * 0.3 * fwd))
            if side in arms:
                lag_e = TAU * c["elbow_lag_s"] / self.T
                trail = side * math.cos(ph - lag_e)
                P.set("UpperArm" + s, c["arm_off"] + c["arm"] * fwd + 0.06 * c["arm"] * math.cos(2.0 * ph),
                      side * 0.15 * c["arm"] * fwd, side * (c["arm_abd"] - 1.5 * fwd))
                P.forearm(side, c["elbow"] + c["elbow_amp"] * trail + 0.15 * c["elbow_amp"] * math.cos(2.0 * (ph - lag_e)),
                          c["pron"] + 5.0 * trail)
                P.set("Hand" + s, 6.0 + c["wrist"] * side * math.sin(ph - lag_e), 0.0, -side * 4.0)
        return P


# --- The 22 clips -----------------------------------------------------------------------------------------------
# u is phase across the whole loop, cyc the number of strides in it, breath a slow sinusoid (0.25-0.32 Hz).

def _clip_walk_casual(u: float, g: _Gait, cyc: int, breath: float) -> _Pose:
    P = g.pose(LOOP_START + u * cyc, breath)
    glance = _hold(u, 0.18, 0.46, 0.09)
    back = _hold(u, 0.62, 0.84, 0.08)
    P.look(15.0 * glance - 9.0 * back + 1.5 * _drift(u, 1.0), -4.0 + 2.0 * glance - 2.0 * back + 0.8 * _drift(u, 2.0),
           1.5 * glance)
    return P


PHONE_Q_R = _hand(1, (-0.18, 0.56, -0.81), (-0.97, 0.0, 0.10))


def _clip_walk_phone(u: float, g: _Gait, cyc: int, breath: float) -> _Pose:
    P = g.pose(LOOP_START + u * cyc, breath, arms=(-1,))
    up = _hold(u, 0.60, 0.86, 0.08)
    P.look(-5.0 + 4.0 * up + 0.8 * _drift(u, 3.0), -31.0 + 27.0 * up + 0.8 * _drift(u, 4.0), -1.5)
    scroll = (1.0 - up) * math.sin(TAU * 6.0 * u) ** 3
    q = quat_mul(PHONE_Q_R, euler_deg_to_quat(2.2 * scroll - 5.0 * up, 0.0, 1.8 * scroll))
    y = 1.115 + 0.45 * P.root[1] + 0.003 * breath
    P.reach(1, (0.105 + 0.3 * P.root[0], y - 0.035 * up, -0.265), q, (0.55, -1.0, 0.15))
    return P


def _clip_walk_coffee(u: float, g: _Gait, cyc: int, breath: float) -> _Pose:
    P = g.pose(LOOP_START + u * cyc, breath, arms=(1,))
    sip = _hold(u, 0.46, 0.86, 0.15)
    P.look(9.0 * _hold(u, 0.05, 0.34, 0.09) + 1.0 * _drift(u, 5.0), -4.0 + 7.0 * sip + 0.7 * _drift(u, 6.0))
    level = _hand(-1, (0.55, 0.0, -0.84), (0.84, 0.0, 0.55))
    tipped = _hand(-1, (0.90, 0.20, -0.35), (0.40, -0.45, 0.78))
    q = quat_slerp(level, tipped, sip)
    grip = (0.040, -0.075, -0.055)                    # cup rim centre relative to the wrist
    rest_rim = (-0.085 + 0.25 * P.root[0], 1.235 + 0.25 * P.root[1], -0.315)
    at = _vmix(rest_rim, P.point("Head", (MOUTH[0], MOUTH[1], MOUTH[2] - 0.020)), sip)
    at = (at[0], at[1], at[2] - 0.05 * math.sin(math.pi * sip))
    P.touch(-1, at, q, grip, (-0.75, -1.0, 0.10))
    return P


def _clip_walk_groceries(u: float, g: _Gait, cyc: int, breath: float) -> _Pose:
    P = g.pose(LOOP_START + u * cyc, breath, arms=(1,))
    w = TAU * (LOOP_START + u * cyc)
    # Loaded left side: clavicle dragged down, arm long and heavy, bag pendulum trailing the step
    P.set("Shoulder_L", 1.0, 1.0 * math.cos(w), 6.5 + 0.9 * math.cos(2.0 * w - 1.2))
    P.set("UpperArm_L", 1.0 - 4.0 * math.cos(w - 0.55), -3.0, -11.0 + 0.8 * math.sin(w))
    P.forearm(-1, 9.0 - 2.0 * math.cos(w - 0.9) + 1.0 * math.cos(2.0 * w - 1.2), 14.0)
    P.set("Hand_L", 2.0 + 2.0 * math.sin(w - 0.9), 0.0, 3.0)
    P.look(-7.0 * _hold(u, 0.30, 0.62, 0.10) + 1.2 * _drift(u, 7.0), -6.0 + 0.9 * _drift(u, 8.0), 1.0)
    return P


def _clip_walk_umbrella_rain(u: float, g: _Gait, cyc: int, breath: float) -> _Pose:
    P = g.pose(LOOP_START + u * cyc, breath, arms=(-1,))
    gust = _drift(u, 9.0)
    P.look(6.0 * _hold(u, 0.55, 0.82, 0.08) + 1.0 * gust, -11.0 + 5.0 * _hold(u, 0.55, 0.82, 0.08))
    # Pole runs along Hand_R local -Z (thumb side) and stays vertical, nodding a few degrees with the gusts
    q = quat_mul(euler_deg_to_quat(1.8 * gust - 3.0, 0.0, 2.0 + 1.5 * _drift(u, 10.0)),
                 _hand(1, (-0.50, 0.0, -0.87), (-0.87, 0.0, 0.50)))
    P.reach(1, (0.150 + 0.35 * P.root[0], 1.215 + 0.35 * P.root[1], -0.255 + 0.006 * gust), q, (0.60, -1.0, 0.10))
    return P


def _clip_walk_brisk(u: float, g: _Gait, cyc: int, breath: float) -> _Pose:
    P = g.pose(LOOP_START + u * cyc, breath)
    P.look(-10.0 * _hold(u, 0.36, 0.58, 0.07) + 1.0 * _drift(u, 11.0), -3.0 + 0.7 * _drift(u, 12.0))
    return P


def _clip_jog(u: float, g: _Gait, cyc: int, breath: float) -> _Pose:
    P = g.pose(LOOP_START + u * cyc, breath)
    P.look(8.0 * _hold(u, 0.30, 0.55, 0.09) + 1.0 * _drift(u, 13.0), -5.0 + 0.8 * _drift(u, 14.0), leak=0.15)
    return P


def _clip_flee_sprint(u: float, g: _Gait, cyc: int, breath: float) -> _Pose:
    P = g.pose(LOOP_START + u * cyc, breath)
    back = _hold(u, 0.34, 0.68, 0.13)                 # panicked look over the left shoulder
    P.look(44.0 * back + 1.5 * _drift(u, 15.0), -5.0 - 3.0 * back, 4.0 * back, leak=0.16)
    return P


def _torso(P: _Pose, pelvis: Vec3, spine: Vec3, chest: Vec3, breath: float, depth: float = 1.0) -> None:
    P.set("Pelvis", *pelvis)
    P.set("Spine", spine[0] + 0.5 * depth * breath, spine[1], spine[2])
    P.set("Chest", chest[0] + 1.3 * depth * breath, chest[1], chest[2])


def _clavicles(P: _Pose, breath: float, left: Vec3 = (0, 0, 0), right: Vec3 = (0, 0, 0)) -> None:
    """(pitch, protraction, elevation) per side, riding on the breath."""
    for side, (rx, pro, up) in ((-1, left), (1, right)):
        P.set("Shoulder" + _side_suffix(side), rx, side * pro, side * (up + 1.0 * breath))


def _clip_idle_chat_a(u: float, _g: Any, _c: int, breath: float) -> _Pose:
    P = _Pose()
    # Weight starts on the left hip, crosses to the right for the second half of the story
    sh = 2.0 * _hold(u, 0.40, 0.94, 0.16) - 1.0
    r1, r2 = _hold(u, 0.06, 0.34, 0.09), _hold(u, 0.60, 0.86, 0.09)
    l1 = _hold(u, 0.20, 0.40, 0.08)
    both = _hold(u, 0.62, 0.84, 0.08)
    beat = math.sin(TAU * 10.0 * u)
    _torso(P, (-1.5, 4.0 * sh + 1.0 * _drift(u, 1.3), 3.4 * sh),
           (-1.5, -2.0 * sh + 3.0 * (r1 - l1), -2.4 * sh), (-4.0 - 1.5 * both, 4.0 * (r1 - l1), -2.0 * sh), breath)
    P.stand(0.034 * sh + 0.003 * _drift(u, 2.2), 0.004 * _drift(u, 3.3), ((-0.115, 0.015, 12.0), (0.120, -0.030, 14.0)), (4.0, 4.0))
    _clavicles(P, breath, (0, 2.0 + 3.0 * l1, 1.0 + 2.0 * l1), (0, 2.0 + 3.0 * r1, 1.0 + 2.0 * r1))
    nod = _bell(u, 0.14, 0.04) + _bell(u, 0.24, 0.04) + _bell(u, 0.70, 0.04) + 0.7 * _bell(u, 0.79, 0.04)
    P.look(10.0 * _hold(u, 0.42, 0.60, 0.07) - 4.0 * r1 + 1.5 * _drift(u, 4.4), 1.0 - 5.5 * nod + 1.0 * _drift(u, 5.5),
           3.5 * sh + 2.0 * _drift(u, 6.6))
    for side, a, b in ((-1, l1, both), (1, r1, r2)):
        rest_p = (side * 0.145, 1.035 + 0.008 * _drift(u, 7.7 + side), -0.215)
        up_p = (side * 0.245, 1.185 + 0.018 * beat * a, -0.335)
        open_p = (side * 0.290, 1.120 + 0.014 * beat * b, -0.300)
        rest_q = _hand(side, (-side * 0.62, -0.10, -0.78), (-side * 0.5, -0.35, 0.60))
        up_q = _hand(side, (-side * 0.22, 0.45, -0.86), (-side * 0.80, 0.50, 0.05))
        open_q = _hand(side, (side * 0.28, 0.12, -0.95), (-side * 0.25, 0.95, 0.05))
        pos = _vmix(_vmix(rest_p, up_p, a), open_p, b)
        q = quat_slerp(quat_slerp(rest_q, up_q, a), open_q, b)
        q = quat_mul(q, euler_deg_to_quat(5.0 * beat * max(a, b), 0.0, 0.0))
        P.reach(side, _add(pos, (P.root[0], 0.0, 0.0)), q, (side * 0.55, -1.0, 0.35))
    return P


def _clip_idle_chat_b(u: float, _g: Any, _c: int, breath: float) -> _Pose:
    P = _Pose()
    ease = _drift(u, 1.1)
    hip = 1.0 - 0.35 * _hold(u, 0.44, 0.70, 0.12)
    # Contrapposto slouch: right leg bears weight, left knee soft, ribcage settles back over the hip
    _torso(P, (1.5, -5.0 + 1.0 * ease, 4.6 * hip), (-3.0, 2.5, -3.4 * hip), (-5.0, 3.5 + 1.0 * ease, -2.6 * hip), breath)
    P.stand(0.046 * hip + 0.003 * ease, 0.006 + 0.004 * _drift(u, 2.1), ((-0.135, -0.060, 17.0), (0.085, 0.020, 9.0)), (4.0, 3.5))
    _clavicles(P, breath, (0, 3.0, -1.0), (0, 3.0, 0.5))
    nod = sum(a * _bell(u, c, 0.035) for a, c in ((1.0, 0.16), (0.8, 0.225), (0.5, 0.285), (0.9, 0.80), (0.6, 0.865)))
    chin = _hold(u, 0.42, 0.74, 0.11)
    P.look(3.0 - 7.0 * _hold(u, 0.34, 0.50, 0.06) + 1.5 * _drift(u, 3.1), 0.0 - 11.0 * nod - 3.0 * chin, -4.5 + 6.0 * chin + 1.5 * _drift(u, 4.1))
    rx = P.root[0]
    # Left forearm folded across the stomach; right hand rests on it, then drifts up to the chin
    P.reach(-1, (0.015 + rx, 1.045, -0.195), _hand(-1, (0.93, 0.08, -0.15), (0.15, -0.25, 0.95)), (-0.9, -1.0, 0.25))
    rest_p, rest_q = (0.055 + rx, 1.085, -0.215), _hand(1, (-0.93, -0.12, -0.05), (0.0, -0.45, 0.90))
    chin_q = _hand(1, (-0.50, 0.83, 0.10), (-0.35, 0.15, 0.92))
    chin_at = P.point("Head", (CHIN[0] + 0.010, CHIN[1] - 0.018, CHIN[2] - 0.022))
    chin_w = _sub(chin_at, quat_rotate(chin_q, (0.0, -0.075, 0.0)))
    w = _vmix(rest_p, chin_w, chin)
    w = (w[0], w[1], w[2] - 0.05 * math.sin(math.pi * chin))
    P.reach(1, w, quat_slerp(rest_q, chin_q, chin), (0.45, -1.0, -0.10))
    return P


def _clip_window_shop(u: float, _g: Any, _c: int, breath: float) -> _Pose:
    P = _Pose()
    lean = 0.35 + 0.65 * _hold(u, 0.28, 0.80, 0.15)
    scan = 1.0 - 2.0 * _hold(u, 0.16, 0.66, 0.15)     # left of the display -> right -> back
    sh = 2.0 * _hold(u, 0.20, 0.72, 0.17) - 1.0
    point = _hold(u, 0.44, 0.74, 0.10)
    _torso(P, (-7.0 * lean, 3.5 * scan, 3.4 * sh), (-5.0 * lean - 1.0, 4.0 * scan, -2.2 * sh),
           (-4.0 * lean - 2.5, 5.0 * scan, -2.0 * sh), breath)
    P.stand(0.034 * sh, 0.030 * lean + 0.003 * _drift(u, 1.2), ((-0.120, 0.010, 11.0), (0.115, -0.050, 13.0)),
            (4.0 + 3.0 * lean, 4.0 + 3.0 * lean))
    _clavicles(P, breath, (0, -4.0, 0.0), (0, 1.0 + 5.0 * point, 1.0 + 2.0 * point))
    detail = _bell(u, 0.36, 0.05) + _bell(u, 0.56, 0.05)
    P.look(27.0 * scan + 5.0 * _bell(u, 0.06, 0.06) + 1.5 * _drift(u, 2.2), -8.0 - 6.0 * lean - 5.0 * detail, -3.5 * scan + 3.0 * point)
    # Left hand parked in the small of the back; right lifts to point something out
    P.reach(-1, _add(P.point("Pelvis", (-0.085, 0.085, 0.155)), (0, 0.004 * breath, 0)),
            _hand(-1, (0.92, -0.25, 0.15), (0.05, 0.10, 0.98)), (-1.0, -0.35, 0.75))
    rest_p = _add(P.point("Pelvis", (0.245, -0.035, -0.045)), (0, 0, 0))
    pt = P.point("Chest", (0.155, 0.070, -0.455))
    P.reach(1, _vmix(rest_p, pt, point), quat_slerp(
        _hand(1, (-0.05, -0.97, -0.22), (-0.90, 0.0, 0.40)),
        _hand(1, (-0.20, 0.10, -0.97), (-0.70, -0.70, 0.05)), point), (0.60, -1.0, 0.45))
    return P


def _clip_sit_bench(u: float, _g: Any, _c: int, breath: float) -> _Pose:
    P = _Pose()
    gl, gr = _hold(u, 0.10, 0.38, 0.09), _hold(u, 0.56, 0.84, 0.10)
    sh = _drift(u, 1.4)
    P.root = (0.008 * sh, -0.380 + 0.0015 * breath, 0.006 * _drift(u, 2.4))
    _torso(P, (9.0 + 0.8 * sh, 1.5 * sh, 1.2 * sh), (-9.0, 2.5 * gl - 2.5 * gr, -0.8 * sh),
           (-7.0, 4.0 * gl - 4.0 * gr, -0.6 * sh), breath)
    tap = sum(_bell(u, c, 0.022) for c in (0.42, 0.47, 0.52))
    # Heel stays down; the toe taps by pivoting the ankle about it
    pitch = 11.0 * tap
    q_tap = euler_deg_to_quat(pitch, 8.0, 0.0)
    flat = (-0.150, ANKLE_H, -0.430)
    ank = _sub(_add(flat, quat_rotate(euler_deg_to_quat(0.0, 8.0, 0.0), HEEL_PT)), quat_rotate(q_tap, HEEL_PT))
    P.plant(-1, ank, 8.0, pitch, knee_out=7.0)
    P.plant(1, (0.145, ANKLE_H, -0.375), 10.0, knee_out=8.0)
    _clavicles(P, breath, (0, 4.0, -0.5), (0, 4.0, -0.5))
    P.look(38.0 * gl - 30.0 * gr + 2.0 * _drift(u, 3.4), -7.0 + 5.0 * gl + 4.0 * gr + 1.0 * _drift(u, 4.4), 2.0 * gl - 2.0 * gr)
    for side in (-1, 1):
        fid = _drift(u, 5.4 + side)
        at = P.point("Thigh" + _side_suffix(side), (-side * 0.015, -0.315 + 0.008 * fid, -0.088))
        P.touch(side, at, _hand(side, (-side * 0.28, -0.10 + 0.03 * fid, -0.95), (0.0, -0.99, 0.08)), PALM,
                (side * 0.8, -0.7, 0.6))
    return P


def _clip_film_emergency(u: float, _g: Any, _c: int, breath: float) -> _Pose:
    P = _Pose()
    pan = math.sin(TAU * u) + 0.12 * math.sin(TAU * 2.0 * u + 0.5)
    jit = math.sin(TAU * 9.0 * u) + 0.6 * math.sin(TAU * 13.0 * u + 1.0)
    yaw = 24.0 * pan
    _torso(P, (1.0, 0.22 * yaw, -1.6 * pan), (-1.5, 0.30 * yaw, 1.0 * pan), (1.0, 0.36 * yaw, 0.6 * pan), breath)
    P.stand(-0.018 * pan, 0.006 * math.cos(TAU * u), ((-0.165, -0.060, 12.0), (0.165, 0.055, 17.0)), (9.0, 9.0))
    _clavicles(P, breath, (0, 9.0, 4.0), (0, 9.0, 4.0))
    peek = _hold(u, 0.58, 0.82, 0.08)                 # eyes leave the screen for the real thing
    P.look(yaw + 9.0 * peek, 1.5 + 4.0 * peek, -2.0 * peek)
    frame = euler_deg_to_quat(0.0, yaw, 0.0)
    centre = (P.root[0], 1.535 + 0.004 * breath + 0.0010 * jit, P.root[2])
    for side in (-1, 1):
        # Screen normal is Hand-local -Z, turned back toward the face
        q = quat_mul(frame, _hand(side, (-side * 0.14, 0.985, -0.08), (-side * 0.98, -0.14, 0.05)))
        if side < 0:
            q = quat_mul(frame, _hand(-1, (0.30, 0.94, -0.10), (0.93, -0.30, 0.20)))
        P.reach(side, _add(centre, quat_rotate(frame, (side * 0.062 + 0.02, -0.055 - 0.01 * (side < 0), -0.400))), q,
                (side * 0.55, -1.0, 0.05))
    return P


def _clip_cover_ears_siren(u: float, _g: Any, _c: int, breath: float) -> _Pose:
    P = _Pose()
    w = 0.55 + 0.45 * _hold(u, 0.08, 0.72, 0.13)      # each wail of the Q2B drives the duck deeper
    jerk = _bell(u, 0.15, 0.07)
    tr = math.sin(TAU * 21.0 * u) * w
    _torso(P, (-5.0 - 4.0 * w, 4.0, 1.5), (-8.0 - 7.0 * w - 2.0 * jerk, 4.0 * w, 1.5 * w), (-9.0 - 7.0 * w - 2.0 * jerk, 5.0 * w, 2.0 * w), breath, 0.7)
    P.stand(0.010 * _drift(u, 1.6), 0.050 + 0.020 * w, ((-0.140, -0.045, 10.0), (0.135, 0.050, 15.0)), (20.0 + 20.0 * w, 20.0 + 20.0 * w))
    _clavicles(P, breath, (0, 9.0, 9.0 + 5.0 * w), (0, 9.0, 9.0 + 5.0 * w))
    P.look(18.0 + 6.0 * w + 0.5 * tr, -20.0 - 14.0 * w - 4.0 * jerk, 5.0 + 3.0 * w)
    _hp, hq = P.world("Head")
    for side in (-1, 1):
        q = quat_mul(hq, _hand(side, (-side * 0.16, 0.62, 0.76), (-side * 0.98, -0.10, 0.0)))
        at = P.point("Head", (side * (0.090 - 0.002 * w), 0.066, 0.012))
        P.touch(side, at, q, PALM, (side * 1.0, -0.60 - 0.15 * w, -0.35))
    return P


def _clip_idle_phone_check(u: float, _g: Any, _c: int, breath: float) -> _Pose:
    P = _Pose()
    ease = _drift(u, 1.7)
    up = _hold(u, 0.62, 0.84, 0.065)
    _torso(P, (2.0, -3.0 + 1.0 * ease, 4.8), (-4.0, 1.5, -3.4), (-7.5 + 3.0 * up, 2.0 + 3.0 * up, -2.4), breath)
    P.stand(0.048 + 0.004 * ease, 0.008 + 0.003 * _drift(u, 2.7), ((-0.125, -0.075, 18.0), (0.088, 0.020, 8.0)), (4.0, 3.0))
    _clavicles(P, breath, (0, 1.0, -1.0), (0, 5.0, 1.0))
    P.look(-4.0 + 26.0 * up + 1.2 * _drift(u, 3.7), -36.0 + 33.0 * up + 1.0 * _drift(u, 4.7), -2.5 + 2.0 * up)
    # Thumb-scroll: quick flick, slower recovery, pausing to read and while looking up
    flick = sum(_bell(u, c, 0.020) - 0.35 * _bell(u, c + 0.035, 0.030) for c in (0.06, 0.13, 0.20, 0.34, 0.41, 0.50, 0.92))
    q = quat_mul(PHONE_Q_R, euler_deg_to_quat(4.5 * flick - 4.0 * up, 0.0, 4.0 * flick))
    P.reach(1, (0.120 + 0.5 * P.root[0], 1.125 - 0.030 * up + 0.003 * breath, -0.255), q, (0.50, -1.0, 0.20))
    # Left hand hooked at the jacket pocket
    P.reach(-1, P.point("Pelvis", (-0.222, 0.030, -0.055)), _hand(-1, (0.25, -0.90, -0.34), (0.93, 0.25, 0.10)), (-0.7, -0.35, 0.95))
    return P


def _clip_idle_smoke_cough(u: float, _g: Any, _c: int, breath: float) -> _Pose:
    P = _Pose()
    cough = sum(a * (_bell(u, c, 0.030) - 0.25 * _bell(u, c + 0.045, 0.040)) for a, c in ((1.0, 0.10), (0.85, 0.185), (0.6, 0.265), (0.9, 0.86)))
    fit = _hold(u, 0.78, 0.42, 0.16)                  # doubled-over phase wraps the loop point
    back = _hold(u, 0.42, 0.74, 0.10)                 # wary look over the left shoulder at the fire
    _torso(P, (-6.0 - 5.0 * fit - 1.5 * cough, -8.0 + 7.0 * back, 2.0), (-8.0 - 6.0 * fit - 4.0 * cough, 6.0 * back - 2.0, 0.0),
           (-8.0 - 5.0 * fit - 5.5 * cough, 8.0 * back - 2.0, 0.0), breath)
    k = 15.0 + 11.0 * fit + 4.0 * cough
    P.stand(0.016 - 0.030 * back, 0.030 + 0.025 * fit, ((-0.130, 0.060, 14.0), (0.130, -0.070, 10.0)), (k, k))
    _clavicles(P, breath, (0, 5.0, 2.0 + 2.0 * cough), (0, 10.0, 6.0 + 3.0 * cough))
    P.look(-12.0 + 62.0 * back, -14.0 - 9.0 * fit - 6.0 * cough + 8.0 * back, 2.0 + 3.0 * back, leak=0.10)
    _hp, hq = P.world("Head")
    # Right hand clamps over nose and mouth with the forearm shielding the face; it stays there as the head turns
    q = quat_mul(hq, _hand(1, (-0.86, 0.50, 0.08), (0.10, -0.02, 0.99)))
    P.touch(1, P.point("Head", (0.004, 0.036, -0.106 - 0.006 * (1.0 - fit))), q, (0.018, -0.070, 0.0), (0.75, -0.80, -0.55))
    brace = P.point("Thigh_L", (-0.010, -0.235, -0.100))
    guard = P.point("Spine", (-0.030, 0.050, -0.175))
    P.touch(-1, _vmix(guard, brace, fit), quat_slerp(
        _hand(-1, (0.93, 0.05, -0.15), (0.12, 0.0, 0.99)), _hand(-1, (0.40, -0.80, -0.40), (0.25, -0.35, 0.88)), fit),
        PALM, (-0.9, -0.5, 0.35))
    return P


def _clip_injured_triage(u: float, _g: Any, _c: int, breath: float) -> _Pose:
    P = _Pose()
    turn = _hold(u, 0.26, 0.66, 0.13)                 # medic approaching from the patient's right
    wince = _bell(u, 0.76, 0.07)
    shiver = math.sin(TAU * 27.0 * u) * 0.35
    heave = breath + 0.25 * math.sin(TAU * 4.0 * u + 0.6)
    P.root = (0.0, 0.141 - PELVIS_H, 0.0)
    _torso(P, (31.0, -3.0, -1.5), (-9.0 - 2.0 * wince, -3.0 * turn, 3.0), (-8.0 - 3.0 * wince, -5.0 * turn, 3.5), heave, 1.5)
    # Left leg lies out along the pavement on its heel; right knee is drawn up, sole flat
    P.plant(-1, (-0.170, 0.080, -0.815), 20.0, 64.0 - 2.0 * wince, knee_out=10.0)
    P.plant(1, (0.170, ANKLE_H, -0.470 + 0.0 * wince), 10.0, 0.0, knee_out=4.0 + 2.0 * _drift(u, 1.8))
    _clavicles(P, heave, (0, 8.0, 5.0 + 3.0 * wince), (0, 9.0, 2.0 + 2.0 * wince))
    P.look(4.0 - 40.0 * turn + shiver, -17.0 + 13.0 * turn - 7.0 * wince + 1.5 * _drift(u, 2.8), 7.0 - 11.0 * turn + 2.0 * wince, leak=0.18)
    # Hurt left arm folded over the ribs, right hand cupped beneath its forearm
    P.touch(-1, P.point("Chest", (0.050, -0.045 + 0.006 * wince, -0.150)), quat_mul(P.world("Chest")[1], _hand(-1, (0.95, 0.20, -0.05), (0.05, 0.0, 0.99))),
            PALM, (-0.85, -1.0, 0.10))
    fa = P.point("Forearm_L", (0.0, -0.165, 0.0))
    cradle = _add(fa, quat_rotate(P.world("Chest")[1], (0.0, -0.040, -0.040)))
    P.touch(1, cradle, quat_mul(P.world("Chest")[1], _hand(1, (-0.96, 0.05, -0.10), (0.0, 0.55, 0.83))), PALM, (0.85, -1.0, 0.05))
    return P


# --- Strollers, canes & wheelchairs -----------------------------------------------------------------------------
# What these people hold or sit in does not belong to their skeleton: it rolls or stands on the pavement. So the hands are
# solved against points fixed in the character root, which the citizen GLBs put their hardware at.

STROLLER_BAR: Vec3 = (0.185, 1.000, -0.520)        # where the right palm lies on the push handlebar (left is mirrored)
CANE_REACH = 0.850                                 # wrist to rubber tip, along Hand_R -Y
CANE_STANCE = 0.47                                 # share of the stride the cane stays planted, from the left heel-strike on
CANE_X = 0.262
CHAIR_AXLE: Vec3 = (0.343, 0.305, 0.060)           # outboard push-rim plane, axle height & depth
CHAIR_WHEEL_R, CHAIR_RIM_R = 0.305, 0.270
CHAIR_STROKES = 2
CHAIR_CATCH, CHAIR_RELEASE = -20.0, 32.0           # degrees from the top of the rim, + toward the front
CHAIR_CONTACT_AT = 0.40                            # stroke phase of the catch; the loop seam lies in the recovery
JOYSTICK: Vec3 = (0.280, 0.800, -0.220)            # centre of the knob (matches build_v17_portland_diverse_part2.py)
ARMREST_WRIST: Vec3 = (-0.293, 0.802, -0.097)
FIST: Vec3 = (0.044, -0.084, 0.0)                  # centre of the closed fist from the wrist, x toward the palm
# Pelvis joint & right ankle joint (the left one is mirrored), matched to build_v17_portland_diverse_part2.py cushions/footplates.
SEATS: Dict[str, Tuple[Vec3, Vec3]] = {
    "wheelchair_push": ((0.0, 0.641, 0.020), (0.098, 0.2055, -0.275)),
    "electric_chair_drive": ((0.0, 0.676, 0.040), (0.098, 0.2105, -0.305)),
}


def _clip_walk_stroller(u: float, g: _Gait, cyc: int, breath: float) -> _Pose:
    P = g.pose(LOOP_START + u * cyc, breath, arms=())
    P.root = (P.root[0], P.root[1], P.root[2] - 0.040)   # walks close up to the bar, which keeps the elbows soft
    baby = _hold(u, 0.14, 0.52, 0.13)                 # a fond look under the canopy
    side = _hold(u, 0.66, 0.90, 0.10)
    P.look(-2.0 * baby + 9.0 * side + 1.0 * _drift(u, 16.0), -6.0 - 25.0 * baby + 3.0 * side + 0.7 * _drift(u, 17.0),
           5.0 * baby)
    # The bar hardly moves: paving joints come up through the frame as a couple of millimetres
    buzz = 0.0016 * math.sin(TAU * 7.0 * u) + 0.0010 * math.sin(TAU * 11.0 * u + 0.9)
    for s in (-1, 1):
        q = _hand(s, (-s * 0.20, -0.16, -0.97), (-s * 0.10, -0.98, 0.16))
        P.touch(s, (s * STROLLER_BAR[0], STROLLER_BAR[1] + buzz, STROLLER_BAR[2]), q, (0.016, -0.070, 0.0),
                (s * 0.55, -1.0, 0.25))
    return P


def _cane_path(speed: float, period: float):
    """(tilt of the cane in degrees, + = tip ahead of the hand; wrist height; wrist z) over one stride, C1 all round."""
    stride, e = speed * period, 1e-4
    hand_z = lambda p: -0.110 - 0.075 * math.cos(TAU * (p - 0.03))  # noqa: E731

    def planted(p: float) -> Tuple[float, float]:
        tip_z = -0.325 + p * stride                   # recedes at exactly the walking speed
        tilt = math.asin(_clamp((hand_z(p) - tip_z) / CANE_REACH, -0.9, 0.9))
        return math.degrees(tilt), CANE_REACH * math.cos(tilt)

    a, b, a1, b1 = planted(CANE_STANCE), planted(0.0), planted(CANE_STANCE - e), planted(e)
    mid = CANE_STANCE + 0.5 * (1.0 - CANE_STANCE)
    tilt_sw = _clamped_spline([CANE_STANCE, mid, 1.0], [a[0], _lerp(a[0], b[0], 0.55), b[0]], (a[0] - a1[0]) / e, (b1[0] - b[0]) / e)
    y_sw = _clamped_spline([CANE_STANCE, mid, 1.0], [a[1], max(a[1], b[1]) + 0.050, b[1]], (a[1] - a1[1]) / e, (b1[1] - b[1]) / e)

    def at(p: float) -> Tuple[float, float, float]:
        p %= 1.0
        tilt, y = planted(p) if p <= CANE_STANCE else (tilt_sw(p), y_sw(p))
        return tilt, y, hand_z(p)
    return at


def _clip_walk_elderly_cane(u: float, g: _Gait, cyc: int, breath: float) -> _Pose:
    P = g.pose(LOOP_START + u * cyc, breath, arms=(-1,))
    watch = _hold(u, 0.10, 0.40, 0.11)                # eyes on the pavement, then up & along the street
    P.look(7.0 * _hold(u, 0.52, 0.84, 0.11) + 1.2 * _drift(u, 18.0), -7.0 - 9.0 * watch + 0.9 * _drift(u, 19.0), 1.0)
    if not hasattr(g, "cane"):
        g.cane = _cane_path(g.v, g.T)
    P.set("Shoulder_R", 0.0, 1.5, -3.0)               # leaning on it a little
    tilt, y, z = g.cane(LOOP_START + u * cyc)
    r = math.radians(tilt)
    # Fingers run down the shaft, palm toward the thigh
    q = _hand(1, (0.0, -math.cos(r), -math.sin(r)), (-1.0, 0.0, 0.0))
    P.reach(1, (CANE_X, y, z), q, (0.45, -0.25, 1.0))
    return P


def _sit(P: _Pose, clip: str, pelvis: Vec3, spine: Vec3, chest: Vec3, breath: float, knee_out: float, foot_pitch: float = 0.0) -> None:
    """Seated on a chair that rolls: hips stay on the cushion, both soles on the footplates."""
    at, ankle = SEATS[clip]
    P.root = _sub(at, _REST["Pelvis"])
    _torso(P, pelvis, spine, chest, breath)
    for s in (-1, 1):
        P.plant(s, (s * ankle[0], ankle[1], ankle[2]), 3.5, foot_pitch, knee_out=knee_out)


def _push_stroke(period: float):
    """Angle on the rim (deg), lift off it & outward swing (m) and effort over one stroke. While they touch, hand and rim turn together."""
    rate = math.degrees(1.25 / CHAIR_WHEEL_R) * period                    # wheel degrees per stroke
    span = (CHAIR_RELEASE - CHAIR_CATCH) / rate
    back = _clamped_spline([span, span + 0.06, span + 0.48 * (1.0 - span) + 0.06, 0.90, 1.0],
                           [CHAIR_RELEASE, CHAIR_RELEASE + 6.0, 12.0, CHAIR_CATCH - 7.0, CHAIR_CATCH], rate, rate)

    def at(p: float) -> Tuple[float, float, float]:
        p = (p - CHAIR_CONTACT_AT) % 1.0
        if p <= span:
            return CHAIR_CATCH + rate * p, 0.0, _smoother(p / span * 1.6)
        t = (p - span) / (1.0 - span)
        return back(p), math.sin(math.pi * t) ** 2, 1.0 - _smoother(t * 1.5)
    return at


def _clip_wheelchair_push(u: float, _g: Any, _c: int, breath: float) -> _Pose:
    P = _Pose()
    stroke = _push_stroke(2.80 / CHAIR_STROKES)
    p = u * CHAIR_STROKES
    w = TAU * (p - CHAIR_CONTACT_AT)
    drive = 0.5 - 0.5 * math.cos(w + 0.60)            # trunk follows the arms: forward through the push, back in the recovery
    _sit(P, "wheelchair_push", (6.5 - 2.0 * drive, 0.0, 0.0), (-7.0 - 4.0 * drive, 0.6 * _drift(u, 20.0), 0.0),
         (-4.5 - 5.5 * drive, 0.8 * _drift(u, 21.0), 0.0), breath, 2.0)
    _clavicles(P, breath, (0, 1.0 + 6.0 * drive, 1.0), (0, 1.0 + 6.0 * drive, 1.0))
    P.look(8.0 * _hold(u, 0.12, 0.44, 0.12) - 7.0 * _hold(u, 0.58, 0.90, 0.12), -4.0 + 0.8 * _drift(u, 22.0))
    ang, off, _effort = stroke(p)
    a = math.radians(ang)
    rad = CHAIR_RIM_R + 0.045 * off
    for s in (-1, 1):
        at = (s * (CHAIR_AXLE[0] + 0.030 * off), CHAIR_AXLE[1] + rad * math.cos(a), CHAIR_AXLE[2] - rad * math.sin(a))
        # The fist closes round the tube and turns with it as far as the wrist allows
        k = -0.30 * a
        q = _hand(s, (0.0, -math.cos(k), -math.sin(k)), (-s, 0.0, 0.0))
        P.touch(s, at, q, FIST, (s * 0.75, 0.0, 1.0))
    return P


def _clip_electric_chair_drive(u: float, _g: Any, _c: int, breath: float) -> _Pose:
    P = _Pose()
    gl, gr = _hold(u, 0.06, 0.42, 0.13), _hold(u, 0.52, 0.90, 0.13)
    lean = _drift(u, 23.0)
    _sit(P, "electric_chair_drive", (10.0, 0.0, 0.5 * lean), (-4.0, 1.5 * gl - 1.5 * gr, -0.4 * lean),
         (-3.0, 2.5 * gl - 2.5 * gr, -0.3 * lean), breath, 3.0)
    _clavicles(P, breath, (0, 1.0, 0.0), (0, 4.0, 0.5))
    P.look(30.0 * gl - 27.0 * gr + 1.5 * _drift(u, 24.0), -4.0 + 2.0 * (gl + gr) + 0.8 * _drift(u, 25.0), 1.5 * gl - 1.5 * gr)
    # Joystick: the knob sits in the fist, thumb on top, and gets small corrections from the wrist
    sx, sz = _drift(2.0 * u, 26.0), _drift(2.0 * u, 27.0)
    q = quat_mul(_hand(1, (0.0, 0.0, -1.0), (-1.0, 0.0, 0.0)), euler_deg_to_quat(1.5 * sz, 0.0, 2.5 * sx))
    P.touch(1, (JOYSTICK[0] + 0.004 * sx, JOYSTICK[1], JOYSTICK[2] - 0.004 * sz), q, FIST, (0.50, -0.60, 1.0))
    P.reach(-1, (ARMREST_WRIST[0], ARMREST_WRIST[1] + 0.001 * breath, ARMREST_WRIST[2]), _hand(-1, (0.0, 0.0, -1.0), (0.0, -1.0, 0.0)),
            (-0.50, -0.60, 1.0))
    return P


# Contact spheres (bone, local centre, radius) fitted to v15_skeleton_citizen.glb, used to keep bodies on the ground
BODY_SPHERES: List[Tuple[str, Vec3, float]] = [
    ("Pelvis", (-0.085, -0.030, 0.020), 0.100), ("Pelvis", (0.085, -0.030, 0.020), 0.100),
    ("Spine", (0.0, 0.080, 0.000), 0.118), ("Chest", (0.0, 0.080, 0.000), 0.122),
    ("Head", (0.0, 0.095, 0.010), 0.098),
] + [
    (b + s, c, r) for s in ("_L", "_R") for b, c, r in (
        ("UpperArm", (0.0, -0.010, 0.0), 0.064), ("Forearm", (0.0, 0.0, 0.0), 0.052), ("Hand", (0.0, 0.0, 0.0), 0.032),
        ("Hand", (0.0, -0.095, -0.006), 0.014), ("Shin", (0.0, 0.0, 0.0), 0.068),
        ("Foot", HEEL_PT, 0.0), ("Foot", TOE_PT, 0.0), ("Foot", (0.0, -ANKLE_H, -0.105), 0.0))
]


def _ground_clearance(P: _Pose, soft: float = 0.0) -> float:
    """Height of the lowest body point above the pavement (optionally soft-min for smooth contact hand-over)."""
    cache = {b: P.world(b) for b in {s[0] for s in BODY_SPHERES}}
    hs = [cache[b][0][1] + quat_rotate(cache[b][1], c)[1] - r for b, c, r in BODY_SPHERES]
    lo = min(hs)
    return lo if soft <= 0.0 else lo - math.log(sum(math.exp(-soft * (h - lo)) for h in hs)) / soft


def _dive_pose(u: float) -> _Pose:
    """One-shot evasive dive toward +X: load, drive, reach, shoulder-tuck roll (-360 deg pitch), rise to a ready kneel."""
    P = _Pose()
    yaw = _keys(u, (0.0, 0.0), (0.10, -22.0), (0.27, -74.0), (0.66, -80.0), (0.80, -74.0), (1.0, -42.0))
    pitch = _keys(u, (0.0, -2.0), (0.14, -32.0), (0.27, -56.0), (0.37, -84.0), (0.46, -136.0), (0.56, -232.0), (0.66, -318.0),
                  (0.74, -362.0), (0.82, -380.0), (1.0, -370.0))
    roll = _keys(u, (0.0, 0.0), (0.27, 4.0), (0.48, 20.0), (0.62, 14.0), (0.78, 0.0), (1.0, 2.0))
    P.set("Pelvis", pitch, yaw, roll)
    tuck = _keys(u, (0.0, 0.0), (0.14, 0.42), (0.29, 0.02), (0.35, 0.15), (0.45, 1.0), (0.62, 1.0), (0.76, 0.45), (1.0, 0.18))
    P.set("Spine", -3.0 - 27.0 * tuck)
    P.set("Chest", -2.0 - 25.0 * tuck)
    chin = _keys(u, (0.0, 0.0), (0.14, 16.0), (0.29, 26.0), (0.35, 6.0), (0.43, -40.0), (0.62, -32.0), (0.78, 12.0), (1.0, 8.0))
    look = _keys(u, (0.0, 0.0), (0.10, -24.0), (0.30, 0.0), (0.45, 16.0), (0.66, 8.0), (0.84, 26.0), (1.0, 6.0))
    P.set("Neck", 0.45 * chin, 0.45 * look)
    P.set("Head", 0.55 * chin, 0.55 * look)
    legs = {
        -1: ([(0.0, 6), (0.14, 66), (0.28, -14), (0.37, -8), (0.48, 84), (0.62, 104), (0.76, 96), (0.88, 74), (1.0, 60)],
             [(0.0, 8), (0.14, 88), (0.28, 12), (0.37, 26), (0.48, 104), (0.62, 118), (0.76, 112), (0.88, 92), (1.0, 84)],
             [(0.0, 2), (0.14, 22), (0.28, -30), (0.38, -24), (0.50, 0), (0.70, 10), (0.84, 18), (1.0, 14)]),
        1: ([(0.0, 6), (0.14, 60), (0.26, 34), (0.37, 10), (0.48, 92), (0.62, 110), (0.76, 78), (0.88, 42), (1.0, 20)],
            [(0.0, 8), (0.14, 84), (0.26, 58), (0.37, 42), (0.48, 110), (0.62, 122), (0.76, 118), (0.88, 104), (1.0, 92)],
            [(0.0, 2), (0.14, 24), (0.30, -26), (0.38, -20), (0.50, 0), (0.70, 0), (0.84, -18), (1.0, -24)]),
    }
    for side, (hip, knee, ank) in legs.items():
        s = _side_suffix(side)
        P.set("Thigh" + s, _keys(u, *hip), -side * 4.0, side * _keys(u, (0.0, 2.0), (0.30, 7.0), (0.5, 3.0), (1.0, 6.0)))
        P.set("Shin" + s, -_keys(u, *knee))
        P.set("Foot" + s, _keys(u, *ank))
    for side in (-1, 1):
        s, lead = _side_suffix(side), 8.0 * side
        P.set("Shoulder" + s, 0.0, side * _keys(u, (0.0, 0.0), (0.33, 12.0), (0.5, 9.0), (1.0, 2.0)),
              side * _keys(u, (0.0, 0.0), (0.33, 14.0), (0.5, 3.0), (1.0, 1.0)))
        P.set("UpperArm" + s, _keys(u, (0.0, 2.0), (0.14, -34.0), (0.32, 132.0 + lead), (0.43, 92.0 + lead), (0.54, 58.0), (0.66, 48.0), (0.84, 52.0), (1.0, 30.0 + lead)),
              0.0, side * _keys(u, (0.0, 6.0), (0.14, 16.0), (0.33, 12.0), (0.5, 20.0), (0.8, 14.0), (1.0, 10.0)))
        P.forearm(side, _keys(u, (0.0, 16.0), (0.14, 46.0), (0.32, 20.0), (0.43, 84.0), (0.54, 114.0), (0.66, 108.0), (0.84, 42.0), (1.0, 48.0)), 25.0)
        P.set("Hand" + s, -_keys(u, (0.0, 0.0), (0.20, 4.0), (0.36, 48.0), (0.50, 20.0), (0.70, 10.0), (0.84, 30.0), (1.0, 8.0)))
    return P


def _dive_recover(P: _Pose, u: float) -> float:
    """Out of the roll the feet find the ground: left sole flat in front, right toes tucked behind. Returns the blend weight."""
    w = _smoother((u - 0.66) / 0.14)
    if w <= 0.0:
        return 0.0
    face = euler_deg_to_quat(0.0, -60.0, 0.0)
    base = (0.82, 0.0, -0.315)
    heel_up = _keys(u, (0.66, 62.0), (0.84, 58.0), (1.0, 36.0))
    q_rear = quat_mul(face, euler_deg_to_quat(-heel_up, -6.0, 0.0))
    toe = _add(base, quat_rotate(face, (0.105, TOE_PT[1] + ANKLE_H, 0.150)))
    ankles = {
        -1: (_add(base, quat_rotate(face, (-0.105, ANKLE_H, -0.285))), quat_mul(face, euler_deg_to_quat(0.0, 8.0, 0.0))),
        1: (_sub(toe, quat_rotate(q_rear, TOE_PT)), q_rear),
    }
    yaw = quat_to_euler_yxz_deg(P.q["Pelvis"])[1]
    keep = P.root
    P.root = (keep[0], _keys(u, (0.66, 0.40), (0.78, 0.515), (1.0, 0.735)) - PELVIS_H, keep[2])
    fk = dict(P.q)
    for side, (ankle, q_foot) in ankles.items():
        ty = -side * 5.0 + 0.6 * (-60.0 - yaw)
        P.set_leg(side, _solve_leg(P.root, P.q["Pelvis"], side, ankle, ty, q_foot), ty)
        for b in ("Thigh", "Shin", "Foot"):
            n = b + _side_suffix(side)
            P.q[n] = quat_slerp(fk[n], P.q[n], w)
    return w


def _bake_dive(num_frames: int) -> List[_Pose]:
    us = [i / float(num_frames - 1) for i in range(num_frames)]
    poses = [_dive_pose(u) for u in us]
    weight, height = [], []
    for u, P in zip(us, poses):
        P.root = (
            _keys(u, (0.0, 0.0), (0.14, 0.03), (0.27, 0.20), (0.44, 0.50), (0.72, 0.80), (1.0, 0.85)), 0.0,
            _keys(u, (0.0, 0.0), (0.18, -0.02), (0.64, -0.30), (1.0, -0.32)))
        weight.append(_dive_recover(P, u))
        height.append(P.root[1])
        P.root = (P.root[0], 0.0, P.root[2])
    # Until the feet are planted again, whatever body part is lowest carries the weight
    fit = [-_ground_clearance(P, soft=90.0) for P in poses]
    last = num_frames - 1
    fit = [sum(k * fit[min(max(i + o, 0), last)] for o, k in ((-2, 1), (-1, 4), (0, 6), (1, 4), (2, 1))) / 16.0
           for i in range(num_frames)]
    for u, P, y, w, h in zip(us, poses, fit, weight, height):
        # Airborne between push-off and hand contact: the pelvis follows its own shallow arc, not the nearest limb
        arc = _keys(u, (0.20, 0.800), (0.27, 0.770), (0.36, 0.745), (0.47, 0.700)) - PELVIS_H
        air = _smoother((u - 0.20) / 0.07) * _smoother((0.47 - u) / 0.08)
        P.root = (P.root[0], _lerp(_lerp(y, arc, air), h, w), P.root[2])
    # Contact hand-overs (hands -> shoulders, hips -> feet) can still dip: lift them with a widened, smoothed envelope
    dip = [max(0.0, -_ground_clearance(P)) for P in poses]
    wide = [max(dip[max(0, i - 3):i + 4]) for i in range(num_frames)]
    for i, P in enumerate(poses):
        near = wide[max(0, i - 3):i + 4]
        P.root = (P.root[0], P.root[1] + sum(near) / len(near), P.root[2])
    return poses


_CLIP_BUILDERS = {
    "walk_casual": _clip_walk_casual, "walk_phone": _clip_walk_phone, "jog": _clip_jog,
    "idle_chat_a": _clip_idle_chat_a, "idle_chat_b": _clip_idle_chat_b, "window_shop": _clip_window_shop,
    "sit_bench": _clip_sit_bench, "film_emergency": _clip_film_emergency, "cover_ears_siren": _clip_cover_ears_siren,
    "flee_sprint": _clip_flee_sprint, "walk_coffee": _clip_walk_coffee, "walk_groceries": _clip_walk_groceries,
    "walk_umbrella_rain": _clip_walk_umbrella_rain, "walk_brisk": _clip_walk_brisk,
    "idle_phone_check": _clip_idle_phone_check, "idle_smoke_cough": _clip_idle_smoke_cough,
    "injured_triage": _clip_injured_triage,
    "walk_stroller": _clip_walk_stroller, "walk_elderly_cane": _clip_walk_elderly_cane,
    "wheelchair_push": _clip_wheelchair_push, "electric_chair_drive": _clip_electric_chair_drive,
}


def _bake_clip_poses(spec: Dict[str, Any], num_frames: int, fps: int) -> Tuple[List[_Pose], Optional[_Gait]]:
    name = spec["name"]
    if name == "dive_dodge":
        return _bake_dive(num_frames), None
    cyc = int(spec.get("strides", 0))
    gait = _Gait(spec["move_speed_mps"], num_frames / float(fps) / cyc, GAITS[name]) if cyc else None
    breaths = max(1, int(round(num_frames / float(fps) * 0.285)))
    build = _CLIP_BUILDERS[name]
    poses = []
    for i in range(num_frames):
        # Uniform [0, 1) sampling: frame N would land exactly back on frame 0
        u = i / float(num_frames)
        poses.append(build(u, gait, cyc, math.sin(TAU * breaths * u - 0.8)))
    return poses, gait


def _compute_clip_stats(
    root_pos: List[List[float]],
    bone_tracks: Dict[str, List[List[float]]],
) -> Dict[str, Any]:
    ys = [p[1] for p in root_pos]
    xs = [p[0] for p in root_pos]
    active_bones = 0
    total_range = 0.0
    per_bone_range: Dict[str, float] = {}

    for bname, qs in bone_tracks.items():
        if not qs:
            continue
        q0 = (qs[0][0], qs[0][1], qs[0][2], qs[0][3])
        max_delta = 0.0
        max_from_id = 0.0
        for q in qs:
            qt = (q[0], q[1], q[2], q[3])
            max_delta = max(max_delta, quat_angle_deg(q0, qt))
            max_from_id = max(max_from_id, quat_from_identity_deg(qt))
        # Also measure pairwise spread against mid-frame for periodic peaks
        qmid = qs[len(qs) // 2]
        qmid_t = (qmid[0], qmid[1], qmid[2], qmid[3])
        for q in qs:
            max_delta = max(max_delta, quat_angle_deg(qmid_t, (q[0], q[1], q[2], q[3])))
        per_bone_range[bname] = round(max_delta, 2)
        if max_delta > 0.5 or max_from_id > 1.0:
            active_bones += 1
        total_range += max_delta

    peak_knee = max(
        max((quat_from_identity_deg(tuple(q)) for q in bone_tracks["Shin_L"]), default=0.0),
        max((quat_from_identity_deg(tuple(q)) for q in bone_tracks["Shin_R"]), default=0.0),
    )
    peak_ankle = max(
        per_bone_range.get("Foot_L", 0.0),
        per_bone_range.get("Foot_R", 0.0),
    )
    return {
        "pelvis_bob_mm": round((max(ys) - min(ys)) * 1000.0, 1),
        "pelvis_sway_mm": round((max(xs) - min(xs)) * 1000.0, 1),
        "spine_twist_deg": per_bone_range.get("Spine", 0.0),
        "chest_twist_deg": per_bone_range.get("Chest", 0.0),
        "peak_knee_flex_deg": round(peak_knee, 1),
        "ankle_range_deg": round(peak_ankle, 1),
        "active_bones": active_bones,
        "mean_bone_motion_deg": round(total_range / max(1, len(bone_tracks)), 2),
    }


def _fk_positions(root: Sequence[float], rots: Dict[str, Sequence[float]]) -> Dict[str, Tuple[Vec3, Quat]]:
    out: Dict[str, Tuple[Vec3, Quat]] = {}
    for b in BONE_NAMES:
        q = quat_normalize(tuple(rots[b]))  # type: ignore[arg-type]
        par = _PARENT[b]
        if par is None:
            out[b] = (_add(_REST[b], root), q)
        else:
            pp, pq = out[par]
            out[b] = (_add(pp, quat_rotate(pq, _REST[b])), quat_mul(pq, q))
    return out


def measure_foot_slip(clip: Dict[str, Any]) -> Tuple[float, float, float]:
    """
    Independent check on the baked keys: run FK, add `move_speed_mps` travel, and watch whichever sole point is
    touching the pavement. Returns (worst slip in mm per frame, deepest sole penetration in mm,
    fraction of frames with a sole planted).
    """
    n, v, dt = clip["num_frames"], clip["move_speed_mps"], 1.0 / clip["fps"]
    frames = [_fk_positions(clip["root_pos"][i], {b: clip["bones"][b][i] for b in BONE_NAMES}) for i in range(n)]
    worst, deepest = 0.0, 0.0
    planted = [False] * n
    for foot in ("Foot_L", "Foot_R"):
        for pt in (HEEL_PT, TOE_PT):
            ps = [_add(f[foot][0], quat_rotate(f[foot][1], pt)) for f in frames]
            floor = pt[1] + ANKLE_H                   # sole thickness offset at this point when flat
            for i in range(n):
                a, b = ps[i], ps[(i + 1) % n]
                deepest = max(deepest, -a[1])
                # 0.15 mm = key rounding noise; anything higher is a foot still landing or already lifting
                if abs(a[1] - floor) < 0.00015 and abs(b[1] - floor) < 0.00015:
                    planted[i] = True
                    worst = max(worst, math.hypot(b[0] - a[0], b[2] - a[2] - v * dt))
    return worst * 1000.0, deepest * 1000.0, sum(planted) / float(n)


def measure_loop(clip: Dict[str, Any]) -> Dict[str, float]:
    """Angular step statistics; for loops the N-1 -> 0 step is compared with its neighbours (C1 continuity)."""
    n, loop = clip["num_frames"], clip["loop"]
    max_step, wrap_step, wrap_err, inner_err = 0.0, 0.0, 0.0, 0.0
    for qs in clip["bones"].values():
        q = [quat_normalize(tuple(k)) for k in qs]
        r = [quat_log_deg(quat_mul(quat_inv(q[i]), q[(i + 1) % n])) for i in range(n if loop else n - 1)]
        max_step = max([max_step] + [math.sqrt(_dot(x, x)) for x in r])
        if loop:
            bend = []
            for i in range(n):
                d = _sub(r[i], _mul(_add(r[i - 1], r[(i + 1) % n]), 0.5))
                bend.append(math.sqrt(_dot(d, d)))
            wrap_step = max(wrap_step, math.sqrt(_dot(r[-1], r[-1])))
            wrap_err = max(wrap_err, bend[-1])
            inner_err = max(inner_err, max(bend[:-1]))
    return {"max_step_deg": max_step, "wrap_step_deg": wrap_step, "wrap_c1_error_deg": wrap_err, "inner_c1_error_deg": inner_err}


# Joint ranges in degrees for hinge-like channels, generous enough for cloth & style: nothing may fold the wrong way
STRICT_CLIPS = ("walk_stroller", "walk_elderly_cane", "wheelchair_push", "electric_chair_drive")


def check_joint_limits(clip: Dict[str, Any]) -> List[str]:
    """Knees & elbows bend one way only, wrists, necks & spines stay within human range (looping clips)."""
    bad: List[str] = []
    for bone, qs in clip["bones"].items():
        kind = bone.split("_")[0]
        swing = [quat_from_identity_deg(tuple(q)) for q in qs]
        rx = [quat_log_deg(tuple(q))[0] for q in qs]
        if kind == "Shin" and (max(rx) > 1.0 or min(rx) < -150.0):
            bad.append(f"{bone} bends {min(rx):.0f}..{max(rx):.0f} deg")
        if kind == "Forearm":
            # Elbow flexion alone: how far the forearm axis leaves the upper arm's
            flex = [math.degrees(math.acos(_clamp(quat_rotate(tuple(q), (0.0, -1.0, 0.0))[1] * -1.0, -1.0, 1.0))) for q in qs]
            ahead = [quat_rotate(tuple(q), (0.0, -1.0, 0.0))[2] for q in qs]
            if max(flex) > 152.0 or max(ahead) > 0.02:
                bad.append(f"{bone} bends to {max(flex):.0f} deg, {max(ahead):.2f} backward")
        limit = {"Spine": 35.0, "Chest": 35.0, "Neck": 50.0, "Head": 60.0, "Hand": 88.0, "Foot": 62.0, "Shoulder": 30.0}.get(kind)
        if limit is not None and max(swing) > limit:
            bad.append(f"{bone} turned {max(swing):.0f} deg")
    return bad


def check_hardware(clip: Dict[str, Any]) -> Dict[str, float]:
    """How well hands & feet stay on what they hold: everything in millimetres, measured on the baked keys by FK."""
    name, n, out = clip["name"], clip["num_frames"], {}
    frames = [_fk_positions(clip["root_pos"][i], {b: clip["bones"][b][i] for b in BONE_NAMES}) for i in range(n)]

    def grip(i: int, side: int, local: Vec3) -> Vec3:
        p, q = frames[i]["Hand" + _side_suffix(side)]
        return _add(p, quat_rotate(q, (-side * local[0], local[1], local[2])))

    def length(v: Vec3) -> float:
        return math.sqrt(_dot(v, v))
    if name == "walk_stroller":
        out["hand_off_bar_mm"] = 1000.0 * max(length(_sub(grip(i, s, (0.016, -0.070, 0.0)), (s * STROLLER_BAR[0], STROLLER_BAR[1], STROLLER_BAR[2])))
                                              for i in range(n) for s in (-1, 1))
    elif name == "walk_elderly_cane":
        tips = [_add(f["Hand_R"][0], quat_rotate(f["Hand_R"][1], (0.0, -CANE_REACH, 0.0))) for f in frames]
        strides = next(s["strides"] for s in CLIP_SPECIFICATIONS if s["name"] == name)
        step = clip["move_speed_mps"] / clip["fps"]
        # Leaving & reaching the ground tangentially, the tip skims it for a frame or two outside the planted phase
        down = [abs(t[1]) < 0.0006 and (LOOP_START + strides * i / float(n)) % 1.0 <= CANE_STANCE for i, t in enumerate(tips)]
        out["cane_planted"] = sum(down) / float(n)
        out["cane_slip_mm_per_frame"] = 1000.0 * max([math.hypot(tips[(i + 1) % n][0] - tips[i][0], tips[(i + 1) % n][2] - tips[i][2] - step)
                                                      for i in range(n) if down[i] and down[(i + 1) % n]] or [99.0])
        out["cane_below_ground_mm"] = 1000.0 * max(0.0, -min(t[1] for t in tips))
        out["cane_clearance_mm"] = 1000.0 * max(t[1] for t in tips)
    elif name in SEATS:
        seat, ankle = SEATS[name]
        out["hip_off_seat_mm"] = 1000.0 * max(length(_sub(f["Pelvis"][0], seat)) for f in frames)
        out["foot_off_plate_mm"] = 1000.0 * max(length(_sub(f["Foot" + _side_suffix(s)][0], (s * ankle[0], ankle[1], ankle[2])))
                                                for f in frames for s in (-1, 1))
    if name == "wheelchair_push":
        stroke = _push_stroke(clip["duration_s"] / CHAIR_STROKES)
        err, touching = 0.0, 0
        for i in range(n):
            ang, off, _e = stroke(i / float(n) * CHAIR_STROKES)
            if off > 0.0:
                continue
            touching += 1
            a = math.radians(ang)
            for s in (-1, 1):
                rim = (s * CHAIR_AXLE[0], CHAIR_AXLE[1] + CHAIR_RIM_R * math.cos(a), CHAIR_AXLE[2] - CHAIR_RIM_R * math.sin(a))
                err = max(err, length(_sub(grip(i, s, FIST), rim)))
        out["hand_off_rim_mm"], out["rim_contact"] = 1000.0 * err, touching / float(n)
    elif name == "electric_chair_drive":
        out["hand_off_joystick_mm"] = 1000.0 * max(length(_sub(grip(i, 1, FIST), JOYSTICK)) for i in range(n))
    return out


HARDWARE_LIMITS = {"hand_off_bar_mm": 4.0, "cane_slip_mm_per_frame": 0.5, "cane_below_ground_mm": 1.0, "hip_off_seat_mm": 1.0,
                   "foot_off_plate_mm": 2.0, "hand_off_rim_mm": 3.0, "hand_off_joystick_mm": 9.0}


def validate_library(payload: Dict[str, Any]) -> List[str]:
    """Contract checks for living_npcs.gd / build_v15_skeleton_npcs.py. Returns a list of problems (empty = pass)."""
    bad: List[str] = []
    bones = payload["skeleton"]["bones"]
    if [(b["name"], b["parent"], tuple(b["rest_pos"])) for b in bones] != [(n, p, tuple(r)) for n, p, r in GODOT_HUMANOID_SKELETON]:
        bad.append("skeleton differs from GODOT_HUMANOID_SKELETON")
    if payload["clip_names"] != [s["name"] for s in CLIP_SPECIFICATIONS] or list(payload["clips"]) != payload["clip_names"]:
        bad.append("clip list mismatch")
    for name, c in payload["clips"].items():
        n = c["num_frames"]
        if list(c["bones"]) != BONE_NAMES or len(c["root_pos"]) != n or any(len(t) != n for t in c["bones"].values()):
            bad.append(f"{name}: track shape")
            continue
        flat = [x for p in c["root_pos"] for x in p] + [x for t in c["bones"].values() for q in t for x in q]
        if not all(math.isfinite(x) for x in flat):
            bad.append(f"{name}: non-finite value")
            continue
        err = max(abs(math.sqrt(sum(x * x for x in q)) - 1.0) for t in c["bones"].values() for q in t)
        if err >= 1e-4:
            bad.append(f"{name}: quaternion norm error {err:.2e}")
        m = measure_loop(c)
        if c["loop"] and m["max_step_deg"] >= 18.0:
            bad.append(f"{name}: {m['max_step_deg']:.1f} deg frame step")
        if c["loop"] and m["wrap_c1_error_deg"] > max(0.25, 1.05 * m["inner_c1_error_deg"]):
            bad.append(f"{name}: loop seam kink {m['wrap_c1_error_deg']:.3f} deg")
        if c["loop"]:
            bad += [f"{name}: {b}" for b in check_joint_limits(c)]
        if name in STRICT_CLIPS:
            if m["max_step_deg"] >= 10.0 or m["wrap_c1_error_deg"] >= 0.5:
                bad.append(f"{name}: step {m['max_step_deg']:.1f} deg, seam {m['wrap_c1_error_deg']:.2f} deg")
            bad += [f"{name}: {k} = {v:.2f}" for k, v in check_hardware(c).items() if v > HARDWARE_LIMITS.get(k, math.inf)]
            if name == "walk_elderly_cane" and check_hardware(c)["cane_planted"] < CANE_STANCE - 0.02:
                bad.append(f"{name}: the arm does not reach, the cane hovers")
        if c["loop"] and c["move_speed_mps"] > 0.0:
            slip, deep, contact = measure_foot_slip(c)
            want = min(1.0, 2.0 * GAITS[name]["stance"] if "stance" in GAITS[name] else 1.0) if name in GAITS else 0.0
            if contact < 0.85 * want:
                bad.append(f"{name}: soles planted only {contact:.0%} of the loop")
            if slip > 0.5:
                bad.append(f"{name}: foot slip {slip:.2f} mm/frame")
            if deep > 2.0:
                bad.append(f"{name}: sole {deep:.1f} mm below ground")
    return bad


def bake_biomech_library(out_path: Path, fps: int = FPS) -> Dict[str, Any]:
    """Bake all 22 Portland citizen Skeleton3D clips, validate them, then write the JSON library."""
    t0 = time.time()
    clips_out: Dict[str, Any] = {}

    for spec in CLIP_SPECIFICATIONS:
        name = spec["name"]
        loop = bool(spec["loop"])
        num_frames = max(12, int(round(spec["duration_s"] * fps)))
        poses, gait = _bake_clip_poses(spec, num_frames, fps)

        root_pos = [[round(v, 5) for v in P.root] for P in poses]
        bone_tracks: Dict[str, List[List[float]]] = {}
        for bname in BONE_NAMES:
            prev: Optional[Quat] = None
            track: List[List[float]] = []
            for P in poses:
                prev = quat_align_hemisphere(quat_normalize(P.q[bname]), prev)
                track.append([round(v, 5) for v in prev])
            bone_tracks[bname] = track

        clip = {
            "name": name,
            "loop": loop,
            "fps": fps,
            "num_frames": num_frames,
            "duration_s": round(num_frames / float(fps), 4),
            "move_speed_mps": spec["move_speed_mps"],
            "source": BIOMECH_SOURCE,
            "prompt": spec["prompt"],
            "root_pos": root_pos,
            "bones": bone_tracks,
            "stats": _compute_clip_stats(root_pos, bone_tracks),
        }
        m = measure_loop(clip)
        clip["stats"]["max_frame_step_deg"] = round(m["max_step_deg"], 2)
        if loop:
            clip["stats"]["loop_wrap_step_deg"] = round(m["wrap_step_deg"], 3)
            clip["stats"]["loop_wrap_c1_error_deg"] = round(m["wrap_c1_error_deg"], 4)
        if gait is not None:
            clip["stats"]["strides_per_loop"] = int(spec["strides"])
            clip["stats"]["stride_length_m"] = round(gait.stride, 3)
            clip["stats"]["foot_slip_mm_per_frame"] = round(measure_foot_slip(clip)[0], 3)
        if name in STRICT_CLIPS:
            clip["stats"].update({k: round(v, 3) for k, v in check_hardware(clip).items()})
        clips_out[name] = clip

    payload = {
        "format_version": "1.0",
        "generator": f"m1_hymotion_rig_pipeline.py ({BIOMECH_SOURCE})",
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "fps": fps,
        "coord_system": "godot_y_up_neg_z_forward_pos_x_right",
        "rotation_format": "quaternion_xyzw",
        "hymotion_upgrade_compatible": True,
        "skeleton": {
            "bone_count": len(GODOT_HUMANOID_SKELETON),
            "bone_order": BONE_NAMES,
            "bones": [
                {"name": n, "parent": p, "rest_pos": [rp[0], rp[1], rp[2]]}
                for (n, p, rp) in GODOT_HUMANOID_SKELETON
            ],
            "smpl22_to_godot19": SMPL22_TO_GODOT19,
        },
        "clip_count": len(clips_out),
        "clip_names": [s["name"] for s in CLIP_SPECIFICATIONS],
        "clips": clips_out,
    }

    problems = validate_library(payload)
    for p in problems:
        print(f"  [FAIL] {p}", flush=True)
    if problems:
        raise RuntimeError(f"Motion library failed {len(problems)} checks; {out_path} was not written")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, separators=(",", ":")))
    dt = time.time() - t0
    size_kb = out_path.stat().st_size / 1024.0
    print(f"Baked {len(clips_out)} biomechanical {fps} FPS skeletal clips -> {out_path} ({size_kb:.1f} KB, {dt:.2f}s)", flush=True)
    for cname in payload["clip_names"]:
        c = clips_out[cname]
        st = c["stats"]
        seam = f"wrap={st['loop_wrap_c1_error_deg']:.3f}deg" if c["loop"] else "one-shot"
        slip = f" slip={st['foot_slip_mm_per_frame']:.2f}mm/f" if "foot_slip_mm_per_frame" in st else ""
        print(
            f"  - {cname:18s} | {c['num_frames']:3d}f ({c['duration_s']:4.2f}s, {'loop' if c['loop'] else 'once'}) "
            f"| {c['move_speed_mps']:4.2f}m/s | bob={st['pelvis_bob_mm']:5.1f}mm sway={st['pelvis_sway_mm']:5.1f}mm "
            f"| knee={st['peak_knee_flex_deg']:5.1f}deg ankle={st['ankle_range_deg']:4.1f}deg "
            f"| step={st['max_frame_step_deg']:4.1f}deg {seam}{slip}",
            flush=True,
        )
    return payload


# =============================================================================
# RESILIENT REMOTE SSH/SCP HELPERS & M1 ULTRA READ-ONLY PROBE
# =============================================================================

def _with_ssh_opts(cmd: Sequence[str]) -> List[str]:
    if not cmd:
        return []
    exe = os.path.basename(str(cmd[0]))
    if exe not in ("ssh", "scp"):
        return list(cmd)
    joined = " ".join(str(x) for x in cmd[1:])
    extra: List[str] = []
    for i in range(0, len(SSH_RESILIENT_OPTS), 2):
        opt_val = SSH_RESILIENT_OPTS[i + 1]
        opt_key = opt_val.split("=")[0]
        if opt_key not in joined:
            extra.extend([SSH_RESILIENT_OPTS[i], opt_val])
    return [cmd[0]] + extra + list(cmd[1:])


def _run_remote(
    cmd: Sequence[str],
    retries: int = 3,
    backoff_s: float = 3.0,
    capture: bool = False,
    stdin_text: Optional[str] = None,
) -> subprocess.CompletedProcess:
    full_cmd = _with_ssh_opts(cmd)
    last_err: Optional[Exception] = None
    for attempt in range(1, max(1, retries) + 1):
        try:
            return subprocess.run(
                full_cmd,
                check=True,
                capture_output=capture,
                text=True if (capture or stdin_text is not None) else False,
                input=stdin_text,
            )
        except (subprocess.CalledProcessError, OSError) as exc:
            last_err = exc
            if attempt < retries:
                time.sleep(backoff_s * attempt)
    assert last_err is not None
    raise last_err


REMOTE_PROBE_PY = r'''
import json, os, shutil, subprocess, sys
from pathlib import Path

info = {
    "hostname": os.uname().nodename,
    "kernel": os.uname().release,
    "arch": os.uname().machine,
    "cpu_brand": "",
    "ram_gb": 0.0,
    "disk_root": {},
    "python_envs": {},
    "hf_cache": {
        "path": str(Path.home() / ".cache/huggingface/hub"),
        "model_count": 0,
        "hymotion_1_0": False,
        "hymotion_1_0_lite": False,
        "unirig": False,
        "cached_motion_models": [],
    },
    "smplx_assets_found": False,
    "gpu_broker": {
        "socket_exists": (Path.home() / ".cyberstudio/broker/broker.sock").exists(),
        "broker_running": False,
        "overnight_factory_active": False,
    },
}

try:
    info["cpu_brand"] = subprocess.check_output(["/usr/sbin/sysctl", "-n", "machdep.cpu.brand_string"], text=True).strip()
except Exception:
    pass
try:
    ram_b = int(subprocess.check_output(["/usr/sbin/sysctl", "-n", "hw.memsize"], text=True).strip())
    info["ram_gb"] = round(ram_b / (1024 ** 3), 1)
except Exception:
    pass

du = shutil.disk_usage("/")
info["disk_root"] = {
    "total_gb": round(du.total / (1024 ** 3), 1),
    "used_gb": round(du.used / (1024 ** 3), 1),
    "free_gb": round(du.free / (1024 ** 3), 1),
}

env_candidates = [
    ("cyberstudio_venv", Path.home() / ".cyberstudio/app/server/.venv/bin/python"),
    ("st9_vlm_venv", Path.home() / "st9_vlm_venv/bin/python"),
    ("system_python3", Path("/usr/bin/python3")),
]
probe_snippet = (
    "import json, sys\n"
    "out = {'python': sys.version.split()[0], 'modules': {}, 'mps_available': False}\n"
    "for m in ('torch', 'mlx', 'mlx_vlm', 'transformers', 'diffusers', 'huggingface_hub', 'scipy', 'numpy', 'smplx', 'einops', 'trimesh'):\n"
    "    try:\n"
    "        mod = __import__(m)\n"
    "        out['modules'][m] = str(getattr(mod, '__version__', 'installed'))\n"
    "        if m == 'torch':\n"
    "            out['mps_available'] = bool(mod.backends.mps.is_available())\n"
    "    except Exception:\n"
    "        pass\n"
    "print(json.dumps(out))\n"
)
for label, py_path in env_candidates:
    if py_path.exists():
        try:
            r = subprocess.run([str(py_path), "-c", probe_snippet], capture_output=True, text=True, timeout=20)
            if r.returncode == 0 and r.stdout.strip():
                data = json.loads(r.stdout.strip().splitlines()[-1])
                data["path"] = str(py_path)
                info["python_envs"][label] = data
        except Exception as exc:
            info["python_envs"][label] = {"path": str(py_path), "error": str(exc)}

hub = Path.home() / ".cache/huggingface/hub"
if hub.exists():
    dirs = sorted(p.name for p in hub.iterdir() if p.is_dir() and p.name.startswith("models--"))
    info["hf_cache"]["model_count"] = len(dirs)
    for d in dirs:
        dl = d.lower()
        if "hy-motion-1.0-lite" in dl:
            info["hf_cache"]["hymotion_1_0_lite"] = True
            info["hf_cache"]["cached_motion_models"].append(d)
        elif "hy-motion-1.0" in dl or "hymotion" in dl:
            info["hf_cache"]["hymotion_1_0"] = True
            info["hf_cache"]["cached_motion_models"].append(d)
        elif "unirig" in dl:
            info["hf_cache"]["unirig"] = True
            info["hf_cache"]["cached_motion_models"].append(d)

for sp in (Path.home() / "models/smplx", Path.home() / ".cache/smplx", Path.home() / "models/smpl"):
    if sp.exists() and any(sp.iterdir()):
        info["smplx_assets_found"] = True

try:
    ps = subprocess.check_output(["ps", "aux"], text=True)
    info["gpu_broker"]["broker_running"] = ("cyberstudio-broker" in ps)
    info["gpu_broker"]["overnight_factory_active"] = ("st9_overnight_factory" in ps)
except Exception:
    pass

mps_ok = any(e.get("mps_available") for e in info["python_envs"].values() if isinstance(e, dict))
hymotion_ready = bool(info["hf_cache"]["hymotion_1_0"] or info["hf_cache"]["hymotion_1_0_lite"])
info["readiness"] = {
    "pytorch_mps_ready": mps_ok,
    "hymotion_weights_cached": hymotion_ready,
    "unirig_weights_cached": bool(info["hf_cache"]["unirig"]),
    "gpu_broker_available": bool(info["gpu_broker"]["socket_exists"] and info["gpu_broker"]["broker_running"]),
    "can_run_hymotion_now": bool(mps_ok and hymotion_ready and not info["gpu_broker"]["overnight_factory_active"]),
    "recommended_mode": (
        "run_hymotion" if (mps_ok and hymotion_ready and not info["gpu_broker"]["overnight_factory_active"])
        else "bake_biomech_library (stage tencent/HY-Motion-1.0-Lite into HF cache for neural inference)"
    ),
}
print("PROBE_JSON:" + json.dumps(info))
'''


def probe_m1_ultra(host: str = STUDIO_HOST, as_json: bool = False) -> Dict[str, Any]:
    """Strictly read-only probe of M1 Ultra Mac Studio readiness (zero GPU/service impact)."""
    proc = _run_remote(
        ["ssh", host, "/usr/bin/python3 -"],
        retries=3,
        backoff_s=3.0,
        capture=True,
        stdin_text=REMOTE_PROBE_PY,
    )
    data: Dict[str, Any] = {}
    for line in reversed(proc.stdout.splitlines()):
        if line.startswith("PROBE_JSON:"):
            data = json.loads(line[11:])
            break
    if not data:
        raise RuntimeError(f"Failed to parse probe response from {host}: {proc.stdout[-300:]}")

    if as_json:
        print(json.dumps(data, indent=2), flush=True)
    else:
        print(f"=== M1 ULTRA HY-MOTION / UNIRIG READINESS PROBE ({host}) ===", flush=True)
        print(f"  Host          : {data.get('hostname')} | {data.get('cpu_brand')} | {data.get('ram_gb')} GB RAM | Darwin {data.get('kernel')}", flush=True)
        dr = data.get("disk_root", {})
        print(f"  Root Disk (/) : {dr.get('free_gb')} GB free / {dr.get('total_gb')} GB total", flush=True)
        for label, env in data.get("python_envs", {}).items():
            mods = env.get("modules", {})
            mps = env.get("mps_available", False)
            mod_str = ", ".join(f"{k}={v}" for k, v in sorted(mods.items()))
            print(f"  Env {label:16s}: Python {env.get('python')} | MPS={mps} | {mod_str}", flush=True)
        hf = data.get("hf_cache", {})
        print(
            f"  HF Cache      : {hf.get('model_count')} cached repos | "
            f"HY-Motion-1.0={hf.get('hymotion_1_0')} | "
            f"HY-Motion-1.0-Lite={hf.get('hymotion_1_0_lite')} | "
            f"UniRig={hf.get('unirig')}",
            flush=True,
        )
        print(f"  SMPL-X Models : {data.get('smplx_assets_found')}", flush=True)
        gb = data.get("gpu_broker", {})
        print(
            f"  GPU Broker    : running={gb.get('broker_running')} | socket={gb.get('socket_exists')} | "
            f"overnight_factory_active={gb.get('overnight_factory_active')}",
            flush=True,
        )
        rd = data.get("readiness", {})
        print(f"  Readiness     : MPS={rd.get('pytorch_mps_ready')} | HY-Motion={rd.get('hymotion_weights_cached')} | CanRunNow={rd.get('can_run_hymotion_now')}", flush=True)
        print(f"  Next Action   : {rd.get('recommended_mode')}", flush=True)
    return data


# =============================================================================
# REMOTE HY-MOTION 1.0 WORKER (RESPECTS CYBERSTUDIO GPU BROKER LEASE!)
# =============================================================================

REMOTE_HYMOTION_WORKER = r'''
import json, sys, time
from pathlib import Path

sys.path.insert(0, str(Path.home() / ".cyberstudio/app/server/src"))
from cyberstudio.gpu import Lease

work_dir = Path("/tmp/st9_hymotion_pipeline")
req = json.loads((work_dir / "clips_request.json").read_text())
model_id = req.get("model_id", "tencent/HY-Motion-1.0-Lite")
clips = req["clips"]

import torch
device = torch.device("mps" if torch.backends.mps.is_available() else "cpu")

broker_sock = Path.home() / ".cyberstudio/broker/broker.sock"
lease = Lease(broker_sock if broker_sock.exists() else None)

# Acquire polite GPU broker lease (never preempts Cyberstudio calls or running image jobs!)
lease.acquire("station9-hymotion", f"Station9 HY-Motion ({len(clips)} clips)", kind="image")
try:
    from huggingface_hub import snapshot_download
    model_dir = Path(snapshot_download(model_id, local_files_only=True))
    # Support official HY-Motion 1.0 inference entrypoints when installed in venv or repo cache
    if str(model_dir) not in sys.path:
        sys.path.insert(0, str(model_dir))

    try:
        from hymotion.pipeline import HYMotionPipeline  # type: ignore
    except ImportError as exc:
        raise RuntimeError(
            f"HY-Motion weights found at {model_dir}, but `hymotion` Python package is not installed in venv: {exc}"
        )

    pipe = HYMotionPipeline.from_pretrained(str(model_dir), torch_dtype=torch.float16).to(device)
    out_raw = {}
    for c in clips:
        t0 = time.time()
        res = pipe(
            prompt=c["prompt"],
            duration_s=c["duration_s"],
            fps=req.get("fps", 60),
            seed=1709,
        )
        # Expected SMPL-22 axis-angle (T, 22, 3) & root translation (T, 3)
        out_raw[c["name"]] = {
            "smpl_axis_angle": res["poses_22"].detach().cpu().float().tolist(),
            "root_trans": res["root_trans"].detach().cpu().float().tolist(),
            "elapsed_s": round(time.time() - t0, 2),
        }
        print(f"  [HY-Motion] {c['name']:18s} -> {out_raw[c['name']]['elapsed_s']}s", flush=True)
    (work_dir / "hymotion_raw_smpl22.json").write_text(json.dumps(out_raw))
finally:
    if torch.backends.mps.is_available():
        torch.mps.empty_cache()
    lease.release()
print("HYMOTION_BATCH_DONE", flush=True)
'''


def run_hymotion_on_m1(
    out_path: Path,
    host: str = STUDIO_HOST,
    model_id: str = "tencent/HY-Motion-1.0-Lite",
    strict: bool = False,
) -> Dict[str, Any]:
    """
    Run HY-Motion 1.0 text-to-motion on M1 Ultra when weights & GPU broker are ready,
    retargeting SMPL-22 -> Godot 19-bone Skeleton3D. Falls back cleanly to the built-in
    biomechanical baker if weights are not yet cached (unless strict=True).
    """
    probe = probe_m1_ultra(host=host, as_json=False)
    rd = probe.get("readiness", {})
    if not rd.get("hymotion_weights_cached"):
        msg = (
            f"HY-Motion weights ({model_id}) are not yet cached on {host}. "
            f"Stage them via huggingface-cli on {host} when ready."
        )
        if strict:
            raise RuntimeError(msg)
        print(f"[INFO] {msg}", flush=True)
        print("[INFO] Running built-in Biomechanical IK Gait Baker for immediate Godot 4.8 readiness...", flush=True)
        return bake_biomech_library(out_path=out_path, fps=FPS)

    if probe.get("gpu_broker", {}).get("overnight_factory_active"):
        msg = f"Overnight facade factory currently holds/uses GPU on {host}; deferring HY-Motion to respect broker."
        if strict:
            raise RuntimeError(msg)
        print(f"[INFO] {msg}", flush=True)
        print("[INFO] Running built-in Biomechanical IK Gait Baker without disturbing M1 Ultra GPU...", flush=True)
        return bake_biomech_library(out_path=out_path, fps=FPS)

    # Stage & execute remote HY-Motion worker politely through GPU broker
    _run_remote(["ssh", host, f"mkdir -p {REMOTE_WORK_DIR}"])
    w_local = Path("/tmp/st9_hymotion_worker.py")
    r_local = Path("/tmp/st9_hymotion_req.json")
    w_local.write_text(REMOTE_HYMOTION_WORKER)
    r_local.write_text(json.dumps({"model_id": model_id, "fps": FPS, "clips": CLIP_SPECIFICATIONS}, indent=2))

    _run_remote(["scp", "-q", str(w_local), f"{host}:{REMOTE_WORK_DIR}/worker.py"])
    _run_remote(["scp", "-q", str(r_local), f"{host}:{REMOTE_WORK_DIR}/clips_request.json"])

    try:
        _run_remote(["ssh", host, f"~/.cyberstudio/app/server/.venv/bin/python {REMOTE_WORK_DIR}/worker.py"])
        raw_local = Path("/tmp/st9_hymotion_raw_smpl22.json")
        _run_remote(["scp", "-q", f"{host}:{REMOTE_WORK_DIR}/hymotion_raw_smpl22.json", str(raw_local)])
        raw_data = json.loads(raw_local.read_text())
    except Exception as exc:
        if strict:
            raise
        print(f"[WARN] Remote HY-Motion run did not complete ({exc}); falling back cleanly to biomechanical baker.", flush=True)
        return bake_biomech_library(out_path=out_path, fps=FPS)

    clips_out: Dict[str, Any] = {}
    for spec in CLIP_SPECIFICATIONS:
        name = spec["name"]
        raw = raw_data[name]
        root_pos, bone_tracks = convert_smpl22_to_godot19(raw["smpl_axis_angle"], raw.get("root_trans"))
        num_frames = len(root_pos)
        clips_out[name] = {
            "name": name,
            "loop": bool(spec["loop"]),
            "fps": FPS,
            "num_frames": num_frames,
            "duration_s": round(num_frames / float(FPS), 4),
            "move_speed_mps": spec["move_speed_mps"],
            "source": model_id,
            "prompt": spec["prompt"],
            "root_pos": root_pos,
            "bones": bone_tracks,
            "stats": _compute_clip_stats(root_pos, bone_tracks),
        }

    payload = {
        "format_version": "1.0",
        "generator": f"m1_hymotion_rig_pipeline.py ({model_id})",
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "fps": FPS,
        "coord_system": "godot_y_up_neg_z_forward_pos_x_right",
        "rotation_format": "quaternion_xyzw",
        "hymotion_upgrade_compatible": True,
        "skeleton": {
            "bone_count": len(GODOT_HUMANOID_SKELETON),
            "bone_order": BONE_NAMES,
            "bones": [
                {"name": n, "parent": p, "rest_pos": [rp[0], rp[1], rp[2]]}
                for (n, p, rp) in GODOT_HUMANOID_SKELETON
            ],
            "smpl22_to_godot19": SMPL22_TO_GODOT19,
        },
        "clip_count": len(clips_out),
        "clip_names": [s["name"] for s in CLIP_SPECIFICATIONS],
        "clips": clips_out,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, separators=(",", ":")))
    print(f"Retargeted {len(clips_out)} HY-Motion 1.0 SMPL-22 clips -> {out_path}", flush=True)
    return payload


# =============================================================================
# CLI ENTRYPOINT
# =============================================================================

def main() -> None:
    ap = argparse.ArgumentParser(
        description="M1 Ultra HY-Motion 1.0 AI Animation Pipeline & Biomechanical Skeleton3D Baker"
    )
    ap.add_argument("--probe", action="store_true", help="Read-only readiness probe of M1 Ultra Mac Studio")
    ap.add_argument("--json", action="store_true", help="Output --probe result as JSON")
    ap.add_argument("--bake-biomech-library", action="store_true", help="Bake all 22 biomechanical 60 FPS clips immediately")
    ap.add_argument("--generate-clips", action="store_true", help="Generate all 22 clips (HY-Motion 1.0 on M1 Ultra if ready, else biomech baker)")
    ap.add_argument("--run-hymotion", action="store_true", help="Prefer HY-Motion 1.0 inference on M1 Ultra")
    ap.add_argument("--strict-hymotion", action="store_true", help="Fail instead of falling back if HY-Motion weights/GPU unavailable")
    ap.add_argument("--model-id", default="tencent/HY-Motion-1.0-Lite", help="HY-Motion HF repo id")
    ap.add_argument("--host", default=STUDIO_HOST, help="M1 Ultra SSH target")
    ap.add_argument("--out", default=str(DEFAULT_OUT), help="Output path for npc_motion_clips.json")
    args = ap.parse_args()

    if not (args.probe or args.bake_biomech_library or args.generate_clips or args.run_hymotion):
        args.bake_biomech_library = True              # a bare run rebuilds the library locally

    out_path = Path(args.out)
    if args.probe:
        probe_m1_ultra(host=args.host, as_json=args.json)

    if args.bake_biomech_library:
        bake_biomech_library(out_path=out_path, fps=FPS)
    elif args.generate_clips or args.run_hymotion:
        run_hymotion_on_m1(
            out_path=out_path,
            host=args.host,
            model_id=args.model_id,
            strict=args.strict_hymotion,
        )


if __name__ == "__main__":
    main()
