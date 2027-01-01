#!/usr/bin/env python3
"""
V15 M1 ULTRA HY-MOTION 1.0 AI SKELETAL ANIMATION & BIOMECHANICAL MOTION BAKER
==============================================================================
Stages open-source AI human skeletal motion generation (Tencent HY-Motion 1.0 /
HY-Motion-1.0-Lite + VAST-AI UniRig readiness) on the M1 Ultra Mac Studio
(`bot@cyberstudio.tailacb9e2.ts.net`, respecting Cyberstudio's GPU broker lease)
AND provides a built-in Biomechanically Accurate Multi-Harmonic Fourier /
Mocap-Curve Motion Baker that immediately produces 30 FPS Godot 4.8 `Skeleton3D`
humanoid keyframe tracks for all 11 core Portland citizen animation clips:

  1. walk_casual      (looping sidewalk stroll, heel-strike/toe-off, counter-twist)
  2. walk_phone       (looping smartphone-browsing stroll, flexed right arm & head tilt)
  3. jog              (looping neighborhood runner, flight phase, crisp arm pump)
  4. idle_chat_a      (looping animated speaker, weight shifts & expressive hands)
  5. idle_chat_b      (looping attentive listener, asymmetric stance & nods)
  6. window_shop      (looping storefront browser, leaning & panning gaze)
  7. sit_bench        (looping seated bench posture, relaxed breathing & glances)
  8. film_emergency   (looping bystander filming Engine 9 with raised smartphone)
  9. cover_ears_siren (looping flinch + hands-over-ears Federal Q2B siren reaction)
 10. flee_sprint      (looping urgent full-stride sprint away from hazard)
 11. dive_dodge       (one-shot emergency sideways dive/roll out of roadway + recovery)

Target Godot 4.8 `Skeleton3D` 19-bone humanoid hierarchy (Y-up, -Z forward, +X right):
  Pelvis -> Spine -> Chest -> Neck -> Head
                   -> Shoulder_L -> UpperArm_L -> Forearm_L -> Hand_L
                   -> Shoulder_R -> UpperArm_R -> Forearm_R -> Hand_R
         -> Thigh_L -> Shin_L -> Foot_L
         -> Thigh_R -> Shin_R -> Foot_R

USAGE:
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
FPS = 30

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

# 11 core Portland citizen animation clips (shared between HY-Motion 1.0 prompts & biomech baker)
CLIP_SPECIFICATIONS: List[Dict[str, Any]] = [
    {
        "name": "walk_casual",
        "loop": True,
        "duration_s": 1.10,
        "move_speed_mps": 1.35,
        "prompt": "A Portland pedestrian walks casually along a city sidewalk at a relaxed natural pace with subtle arm swing and counter-rotated shoulders.",
    },
    {
        "name": "walk_phone",
        "loop": True,
        "duration_s": 1.20,
        "move_speed_mps": 1.05,
        "prompt": "A person walks slowly on a sidewalk while holding a smartphone in their right hand, looking down at the screen with occasional brief glances ahead.",
    },
    {
        "name": "jog",
        "loop": True,
        "duration_s": 0.70,
        "move_speed_mps": 3.05,
        "prompt": "A neighborhood runner jogs briskly along a sidewalk with slight forward torso lean, springy knees, and rhythmic bent-elbow arm pump.",
    },
    {
        "name": "idle_chat_a",
        "loop": True,
        "duration_s": 4.00,
        "move_speed_mps": 0.0,
        "prompt": "A person stands on a sidewalk having an animated friendly conversation, shifting weight naturally between feet and gesturing with both hands.",
    },
    {
        "name": "idle_chat_b",
        "loop": True,
        "duration_s": 4.00,
        "move_speed_mps": 0.0,
        "prompt": "A person stands listening attentively in a sidewalk conversation, weight shifted onto one leg, nodding gently and resting arms casually.",
    },
    {
        "name": "window_shop",
        "loop": True,
        "duration_s": 4.20,
        "move_speed_mps": 0.0,
        "prompt": "A pedestrian pauses in front of a neighborhood storefront window, leaning slightly closer while scanning left and right across the window display.",
    },
    {
        "name": "sit_bench",
        "loop": True,
        "duration_s": 4.00,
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
        "duration_s": 2.40,
        "move_speed_mps": 0.0,
        "prompt": "A pedestrian flinches at a loud fire engine siren, slightly crouching, hunching shoulders, and pressing both hands firmly over their ears.",
    },
    {
        "name": "flee_sprint",
        "loop": True,
        "duration_s": 0.567,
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
# BIOMECHANICAL FOURIER / MOCAP-CURVE MOTION BAKER (11 PORTLAND CITIZEN CLIPS)
# =============================================================================

def _clamp(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else (hi if v > hi else v)


def _smoothstep(edge0: float, edge1: float, x: float) -> float:
    if edge1 == edge0:
        return 0.0 if x < edge0 else 1.0
    t = _clamp((x - edge0) / (edge1 - edge0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _bell(u: float, center: float, width: float) -> float:
    """Smooth raised-cosine bell pulse on periodic [0, 1) phase."""
    d = ((u - center + 0.5) % 1.0) - 0.5
    if abs(d) >= width:
        return 0.0
    return 0.5 * (1.0 + math.cos(math.pi * d / width))


def _bell_nonperiodic(u: float, center: float, width: float) -> float:
    d = u - center
    if abs(d) >= width:
        return 0.0
    return 0.5 * (1.0 + math.cos(math.pi * d / width))


def _gait_leg_angles(
    u: float,
    side: int,
    hip_fwd_deg: float,
    hip_back_deg: float,
    knee_stance_deg: float,
    knee_swing_deg: float,
    ankle_heel_deg: float,
    ankle_push_deg: float,
    hip_abd_deg: float = 2.0,
) -> Tuple[Tuple[float, float, float], Tuple[float, float, float], Tuple[float, float, float]]:
    """
    Biomechanical clinical gait Fourier synthesis (Winter / Perry normal gait phases):
      u = 0.00 : Heel strike (hip flexed forward, knee near-extended, ankle dorsiflexed)
      u = 0.14 : Loading response (weight acceptance knee flexion ~12-16 deg)
      u = 0.30 : Mid-stance (thigh near vertical, knee straightens)
      u = 0.52 : Terminal stance / toe-off (hip extended back, ankle plantarflexion push-off)
      u = 0.74 : Mid-swing (peak knee flexion ~60-95 deg for ground clearance)
      u = 0.94 : Terminal swing (shin extends forward preparing heel strike)
    side: -1 for Left, +1 for Right.
    """
    p = (u + (0.0 if side < 0 else 0.5)) % 1.0
    w = 2.0 * math.pi * p

    # Multi-harmonic hip sagittal trajectory (asymmetric: crisp swing forward, steady stance extension)
    hip_x = (
        0.5 * (hip_fwd_deg - hip_back_deg)
        + 0.5 * (hip_fwd_deg + hip_back_deg) * (
            0.94 * math.cos(w - 0.14)
            + 0.14 * math.cos(2.0 * w - 0.45)
            - 0.04 * math.sin(3.0 * w)
        )
    )
    # Subtle frontal plane adduction during single-limb stance, abduction in swing
    hip_z = side * (hip_abd_deg * math.sin(w - 0.3) - 1.2 * math.cos(2.0 * w))
    # Subtle transverse internal/external hip rotation across stance
    hip_y = side * (-3.5 * math.sin(w + 0.25))

    # Classic double-bump clinical knee flexion curve (negative rx bends shin backward!)
    k_load = knee_stance_deg * _bell(p, 0.14, 0.14)
    k_swing = knee_swing_deg * _bell(p, 0.73, 0.22)
    k_base = 3.5 + 1.5 * math.cos(w)
    knee_x = -(k_base + k_load + k_swing)

    # Ankle sagittal rocker (positive rx = dorsiflexion toe-up, negative rx = plantarflexion push-off)
    ank_heel = ankle_heel_deg * _bell(p, 0.98, 0.12)
    ank_flat = -5.5 * _bell(p, 0.09, 0.09)
    ank_mid = (ankle_heel_deg * 0.75) * _bell(p, 0.36, 0.16)
    ank_push = -ankle_push_deg * _bell(p, 0.56, 0.13)
    ank_clear = (ankle_heel_deg * 0.65) * _bell(p, 0.78, 0.15)
    ankle_x = ank_heel + ank_flat + ank_mid + ank_push + ank_clear
    ankle_z = side * (1.8 * math.sin(w))

    return (hip_x, hip_y, hip_z), (knee_x, 0.0, 0.0), (ankle_x, 0.0, ankle_z)


def _bake_clip_frame(clip_name: str, u: float) -> Tuple[Tuple[float, float, float], Dict[str, Tuple[float, float, float]]]:
    """Evaluate exact biomechanical root delta (m) and 19 bone local Euler angles (deg) at phase u in [0, 1)."""
    w = 2.0 * math.pi * u
    a: Dict[str, Tuple[float, float, float]] = {b: (0.0, 0.0, 0.0) for b in BONE_NAMES}
    root = (0.0, 0.0, 0.0)

    if clip_name == "walk_casual":
        # Natural Portland sidewalk stroll (~1.35 m/s)
        bob = -0.022 * math.cos(2.0 * w - 0.25) - 0.004 * math.sin(4.0 * w)
        sway = 0.024 * math.sin(w + 0.15)
        surge = 0.008 * math.sin(2.0 * w)
        root = (sway, bob, surge)

        pelvis_yaw = 6.5 * math.cos(w - 0.12)
        pelvis_list = -3.8 * math.sin(w + 0.18)  # Trendelenburg pelvic drop on swing leg
        pelvis_pitch = -2.2 - 1.4 * math.cos(2.0 * w)
        a["Pelvis"] = (pelvis_pitch, pelvis_yaw, pelvis_list)

        # Counter-rotation through Spine + Chest cancels pelvis yaw and creates natural athletic fluidity
        a["Spine"] = (-1.6 + 0.8 * math.cos(2.0 * w), -4.5 * math.cos(w - 0.22), 2.0 * math.sin(w + 0.25))
        a["Chest"] = (-1.2 + 0.6 * math.cos(2.0 * w - 0.3), -6.5 * math.cos(w - 0.32), 2.2 * math.sin(w + 0.30))
        # Vestibular head stabilization counteracts torso pitch/yaw/roll
        a["Neck"] = (1.8 - 0.7 * math.cos(2.0 * w), 2.8 * math.cos(w - 0.35), -1.0 * math.sin(w + 0.30))
        a["Head"] = (1.2 - 0.5 * math.cos(2.0 * w), 2.2 * math.cos(w - 0.40), -0.8 * math.sin(w + 0.35))

        # Legs (clinical double-bump gait)
        a["Thigh_L"], a["Shin_L"], a["Foot_L"] = _gait_leg_angles(u, -1, 27.0, 17.0, 14.0, 58.0, 9.0, 21.0)
        a["Thigh_R"], a["Shin_R"], a["Foot_R"] = _gait_leg_angles(u, +1, 27.0, 17.0, 14.0, 58.0, 9.0, 21.0)

        # Opposite-phase arm swing with elbow lag and subtle wrist follow-through
        arm_l = -22.0 * math.cos(w - 0.22) - 3.0 * math.sin(2.0 * w)
        arm_r =  22.0 * math.cos(w - 0.22) + 3.0 * math.sin(2.0 * w)
        a["Shoulder_L"] = (0.0, -2.5 * math.cos(w - 0.25), -2.0 + 1.2 * math.sin(w))
        a["Shoulder_R"] = (0.0,  2.5 * math.cos(w - 0.25),  2.0 + 1.2 * math.sin(w))
        a["UpperArm_L"] = (arm_l,  3.0 * math.sin(w), -6.5 - 1.5 * math.cos(w))
        a["UpperArm_R"] = (arm_r, -3.0 * math.sin(w),  6.5 - 1.5 * math.cos(w))
        a["Forearm_L"]  = (18.0 + 13.0 * max(0.0, -math.cos(w - 0.52)), 4.0, 0.0)
        a["Forearm_R"]  = (18.0 + 13.0 * max(0.0,  math.cos(w - 0.52)), -4.0, 0.0)
        a["Hand_L"]     = (4.0 * math.sin(w - 0.8), 0.0, 4.0)
        a["Hand_R"]     = (-4.0 * math.sin(w - 0.8), 0.0, -4.0)

    elif clip_name == "walk_phone":
        # Slower sidewalk stroll while looking at smartphone held in right hand
        bob = -0.015 * math.cos(2.0 * w - 0.20)
        sway = 0.020 * math.sin(w + 0.10)
        root = (sway, bob, 0.005 * math.sin(2.0 * w))

        a["Pelvis"] = (-2.0 - 1.0 * math.cos(2.0 * w), 4.6 * math.cos(w - 0.12), -2.8 * math.sin(w + 0.15))
        a["Spine"]  = (-3.5 + 0.6 * math.cos(2.0 * w), -2.6 * math.cos(w - 0.22), 1.4 * math.sin(w + 0.20))
        a["Chest"]  = (-3.8 + 0.5 * math.cos(2.0 * w), -3.2 * math.cos(w - 0.30), 1.3 * math.sin(w + 0.25))

        # Periodic brief look-up glance to check crosswalk/path
        glance_up = 11.0 * _bell(u, 0.72, 0.18)
        a["Neck"] = (-13.0 + glance_up * 0.55 - 0.8 * math.cos(2.0 * w), -3.5 + 2.0 * math.sin(w), 1.2)
        a["Head"] = (-13.5 + glance_up * 0.65 - 0.7 * math.cos(2.0 * w), -4.0 + 1.8 * math.cos(w), 1.5)

        a["Thigh_L"], a["Shin_L"], a["Foot_L"] = _gait_leg_angles(u, -1, 21.0, 13.0, 11.0, 48.0, 7.5, 16.5)
        a["Thigh_R"], a["Shin_R"], a["Foot_R"] = _gait_leg_angles(u, +1, 21.0, 13.0, 11.0, 48.0, 7.5, 16.5)

        # Left arm relaxed damped swing
        arm_l = -14.5 * math.cos(w - 0.24)
        a["Shoulder_L"] = (0.0, -1.8 * math.cos(w), -2.5)
        a["UpperArm_L"] = (arm_l, 2.5 * math.sin(w), -6.0)
        a["Forearm_L"]  = (16.0 + 9.0 * max(0.0, -math.cos(w - 0.5)), 5.0, 0.0)
        a["Hand_L"]     = (3.0 * math.sin(w - 0.7), 0.0, 4.0)

        # Right arm raised holding phone near solar plexus / chest with gentle thumb-scroll micro-motion
        scroll = 2.4 * math.sin(3.0 * w) + 1.2 * math.cos(5.0 * w)
        a["Shoulder_R"] = (4.0, 6.0, 3.5)
        a["UpperArm_R"] = (28.0 + 2.2 * math.cos(2.0 * w), 14.0, -5.0)
        a["Forearm_R"]  = (94.0 + 2.5 * math.sin(2.0 * w) + 0.5 * scroll, -24.0, 10.0)
        a["Hand_R"]     = (-12.0 + scroll, -14.0, 16.0)

    elif clip_name == "jog":
        # Brisk neighborhood jog (~3.05 m/s) with flight phase bounce and crisp arm pump
        bob = -0.048 * math.cos(2.0 * w - 0.30) + 0.014 - 0.006 * math.cos(4.0 * w)
        sway = 0.018 * math.sin(w + 0.12)
        root = (sway, bob, 0.014 * math.sin(2.0 * w))

        a["Pelvis"] = (-7.5 - 2.6 * math.cos(2.0 * w), 9.5 * math.cos(w - 0.10), -5.2 * math.sin(w + 0.14))
        a["Spine"]  = (-4.5 + 1.4 * math.cos(2.0 * w), -7.0 * math.cos(w - 0.18), 2.8 * math.sin(w + 0.20))
        a["Chest"]  = (-3.5 + 1.2 * math.cos(2.0 * w), -10.5 * math.cos(w - 0.26), 3.2 * math.sin(w + 0.24))
        a["Neck"]   = (5.5 - 1.5 * math.cos(2.0 * w), 4.5 * math.cos(w - 0.28), -1.6 * math.sin(w + 0.22))
        a["Head"]   = (4.8 - 1.2 * math.cos(2.0 * w), 3.8 * math.cos(w - 0.32), -1.4 * math.sin(w + 0.25))

        a["Thigh_L"], a["Shin_L"], a["Foot_L"] = _gait_leg_angles(u, -1, 44.0, 24.0, 24.0, 88.0, 12.0, 28.0, hip_abd_deg=2.5)
        a["Thigh_R"], a["Shin_R"], a["Foot_R"] = _gait_leg_angles(u, +1, 44.0, 24.0, 24.0, 88.0, 12.0, 28.0, hip_abd_deg=2.5)

        arm_l = -42.0 * math.cos(w - 0.18) + 4.0
        arm_r =  42.0 * math.cos(w - 0.18) + 4.0
        a["Shoulder_L"] = (3.0, -5.0 * math.cos(w - 0.20), -3.5)
        a["Shoulder_R"] = (3.0,  5.0 * math.cos(w - 0.20),  3.5)
        a["UpperArm_L"] = (arm_l,  10.0 * math.cos(w - 0.18), -10.5)
        a["UpperArm_R"] = (arm_r, -10.0 * math.cos(w - 0.18),  10.5)
        a["Forearm_L"]  = (88.0 + 14.0 * math.sin(w - 0.35), 14.0, -6.0)
        a["Forearm_R"]  = (88.0 - 14.0 * math.sin(w - 0.35), -14.0, 6.0)
        a["Hand_L"]     = (-6.0 + 5.0 * math.sin(w - 0.5), 0.0, 8.0)
        a["Hand_R"]     = (-6.0 - 5.0 * math.sin(w - 0.5), 0.0, -8.0)

    elif clip_name == "idle_chat_a":
        # Animated speaker in sidewalk conversation: organic weight shift + expressive gesturing
        shift = math.sin(w) + 0.35 * math.sin(2.0 * w + 0.7)
        breath = math.sin(2.0 * w)
        beat_r = _bell(u, 0.24, 0.18) + 0.85 * _bell(u, 0.68, 0.16)
        beat_l = 0.75 * _bell(u, 0.45, 0.18) + 0.65 * _bell(u, 0.82, 0.14)

        root = (0.028 * shift, -0.008 * abs(shift) + 0.003 * breath, 0.006 * math.sin(2.0 * w))
        a["Pelvis"] = (-1.5, 4.5 * math.sin(w + 0.3), -2.4 * shift)
        a["Spine"]  = (-2.0 + 1.2 * breath, 3.2 * math.sin(w - 0.2), 1.8 * shift)
        a["Chest"]  = (-1.5 + 1.8 * breath - 2.2 * beat_r, 5.5 * math.sin(w - 0.4) - 4.0 * beat_r + 3.0 * beat_l, 1.5 * shift)
        a["Neck"]   = (-1.0 + 3.5 * math.sin(3.0 * w), 5.0 * math.sin(w + 0.8), 2.5 * math.sin(2.0 * w))
        a["Head"]   = (-2.0 + 6.5 * math.sin(3.0 * w + 0.3) - 4.0 * beat_r, 7.5 * math.sin(w + 0.6), 4.0 * math.sin(2.0 * w + 0.4))

        # Grounded relaxed stance with subtle knee unlock following weight shift
        a["Thigh_L"] = (5.0 + 3.0 * max(0.0, shift), -6.0, -3.0 + 1.5 * shift)
        a["Shin_L"]  = (-9.0 - 5.5 * max(0.0, shift), 0.0, 0.0)
        a["Foot_L"]  = (4.0 + 2.5 * max(0.0, shift), 4.0, 2.0)
        a["Thigh_R"] = (4.0 + 3.0 * max(0.0, -shift), 8.0, 3.5 + 1.5 * shift)
        a["Shin_R"]  = (-7.5 - 5.5 * max(0.0, -shift), 0.0, 0.0)
        a["Foot_R"]  = (3.5 + 2.5 * max(0.0, -shift), -5.0, -2.0)

        # Expressive talking hand gestures
        a["Shoulder_L"] = (2.0 + 4.0 * beat_l, -2.0, -3.0 - 3.0 * beat_l)
        a["UpperArm_L"] = (14.0 + 28.0 * beat_l + 4.0 * math.sin(2.0 * w), -8.0 - 10.0 * beat_l, -11.0 - 10.0 * beat_l)
        a["Forearm_L"]  = (38.0 + 52.0 * beat_l + 6.0 * math.sin(3.0 * w), 16.0 + 12.0 * beat_l, 0.0)
        a["Hand_L"]     = (-8.0 + 16.0 * beat_l * math.sin(6.0 * w), 12.0 * beat_l, 12.0 * beat_l)

        a["Shoulder_R"] = (2.5 + 5.0 * beat_r, 3.0, 3.5 + 4.0 * beat_r)
        a["UpperArm_R"] = (18.0 + 34.0 * beat_r + 5.0 * math.cos(2.0 * w), 10.0 + 12.0 * beat_r, 12.0 + 12.0 * beat_r)
        a["Forearm_R"]  = (44.0 + 54.0 * beat_r + 7.0 * math.cos(3.0 * w), -18.0 - 14.0 * beat_r, 0.0)
        a["Hand_R"]     = (-10.0 + 18.0 * beat_r * math.cos(6.0 * w), -14.0 * beat_r, -14.0 * beat_r)

    elif clip_name == "idle_chat_b":
        # Attentive listener: asymmetric contrapposto stance, gentle listening nods, relaxed arms
        sway = 0.022 + 0.016 * math.sin(w - 0.5)
        breath = math.sin(2.0 * w + 0.8)
        nod1 = _bell(u, 0.28, 0.11) + 0.8 * _bell(u, 0.39, 0.09)
        nod2 = _bell(u, 0.76, 0.12)
        nod = nod1 + nod2

        root = (sway, -0.010 + 0.004 * breath, 0.004 * math.cos(w))
        a["Pelvis"] = (-1.0, -5.0 + 2.5 * math.sin(w), -3.2 - 1.4 * math.sin(w))
        a["Spine"]  = (-1.2 + 0.9 * breath, 2.5 - 1.5 * math.sin(w), 2.4 + 1.0 * math.sin(w))
        a["Chest"]  = (-1.0 + 1.4 * breath, 4.0 - 1.8 * math.sin(w), 1.8 + 0.8 * math.sin(w))
        a["Neck"]   = (-2.0 - 5.5 * nod, -3.5 + 3.5 * math.sin(w + 1.0), 3.0 * math.sin(w))
        a["Head"]   = (-2.5 - 9.5 * nod, -4.0 + 4.5 * math.sin(w + 0.9), 4.5 * math.cos(w + 0.5))

        # Contrapposto stance: right leg bearing weight, left knee softly relaxed
        a["Thigh_L"] = (9.5 + 2.5 * math.sin(w), -9.0, -4.5)
        a["Shin_L"]  = (-17.0 - 4.0 * math.sin(w), 0.0, 0.0)
        a["Foot_L"]  = (7.5 + 1.5 * math.sin(w), 6.0, 2.5)
        a["Thigh_R"] = (3.0 - 1.5 * math.sin(w), 6.0, 2.5)
        a["Shin_R"]  = (-5.5 + 2.0 * math.sin(w), 0.0, 0.0)
        a["Foot_R"]  = (2.5 - 0.5 * math.sin(w), -4.0, -2.0)

        # Relaxed lightly-crossed/clasped front resting arms with occasional subtle shift
        chin_touch = _bell(u, 0.62, 0.22)
        a["Shoulder_L"] = (1.5, 4.0, -2.0)
        a["UpperArm_L"] = (16.0 + 3.0 * breath, -14.0, 4.0)
        a["Forearm_L"]  = (68.0 + 5.0 * math.sin(w), 28.0, -6.0)
        a["Hand_L"]     = (-6.0, 8.0, 10.0)

        a["Shoulder_R"] = (2.0 + 4.0 * chin_touch, -4.0, 2.5 + 3.0 * chin_touch)
        a["UpperArm_R"] = (18.0 + 22.0 * chin_touch, 16.0, -4.0 + 6.0 * chin_touch)
        a["Forearm_R"]  = (72.0 + 44.0 * chin_touch, -26.0, 8.0)
        a["Hand_R"]     = (-8.0 - 14.0 * chin_touch, -10.0, -10.0)

    elif clip_name == "window_shop":
        # Browsing Hawthorne/Belmont storefront display: lean in, scan left-to-right, gentle point
        lean = 0.55 + 0.45 * math.sin(w - 0.7)
        scan = math.sin(w + 0.4) + 0.3 * math.sin(2.0 * w)
        point_b = _bell(u, 0.58, 0.22)

        root = (0.032 * math.sin(w), -0.018 * lean, -0.045 * lean)
        a["Pelvis"] = (-4.5 * lean, 6.0 * scan, -2.5 * math.sin(w))
        a["Spine"]  = (-5.5 * lean + 1.0 * math.sin(2.0 * w), 5.5 * scan, 1.5 * math.sin(w))
        a["Chest"]  = (-4.5 * lean + 1.2 * math.sin(2.0 * w), 7.5 * scan, 1.2 * math.sin(w))
        a["Neck"]   = (4.0 * lean - 3.0 * math.cos(2.0 * w), 11.0 * scan, 2.0 * math.cos(w))
        a["Head"]   = (5.0 * lean - 4.5 * math.cos(2.0 * w + 0.4), 16.0 * scan, 3.0 * math.cos(w + 0.3))

        a["Thigh_L"] = (10.0 + 5.0 * lean, -5.0, -3.5)
        a["Shin_L"]  = (-16.0 - 7.0 * lean, 0.0, 0.0)
        a["Foot_L"]  = (6.0 + 2.0 * lean, 3.0, 1.5)
        a["Thigh_R"] = (5.0 + 4.0 * lean, 7.0, 3.5)
        a["Shin_R"]  = (-9.0 - 6.0 * lean, 0.0, 0.0)
        a["Foot_R"]  = (4.0 + 2.0 * lean, -4.0, -1.5)

        # Left arm casually behind hip / relaxed; right arm rises gently to inspect/point at display
        a["Shoulder_L"] = (-2.0, -4.0, -2.5)
        a["UpperArm_L"] = (-10.0 + 4.0 * math.sin(w), 6.0, -12.0)
        a["Forearm_L"]  = (32.0 + 8.0 * math.cos(w), 14.0, 0.0)
        a["Hand_L"]     = (-6.0, 4.0, 8.0)

        a["Shoulder_R"] = (3.0 + 5.0 * point_b, 4.0 * point_b, 3.0 + 4.0 * point_b)
        a["UpperArm_R"] = (12.0 + 42.0 * point_b, 8.0 * point_b, 9.0 + 8.0 * point_b)
        a["Forearm_R"]  = (34.0 + 36.0 * point_b, -12.0, 0.0)
        a["Hand_R"]     = (-4.0 - 12.0 * point_b, -6.0, -8.0)

    elif clip_name == "sit_bench":
        # Seated on Portland bus/sidewalk bench: pelvis dropped -0.38m, 86 deg hips, relaxed breathing & glances
        breath = math.sin(2.0 * w)
        glance = math.sin(w - 0.3) + 0.35 * math.sin(2.0 * w + 0.9)
        shift = math.sin(w + 0.6)

        root = (0.012 * shift, -0.380 + 0.004 * breath, 0.010 * math.sin(w))
        a["Pelvis"] = (6.5 + 1.2 * shift, 2.5 * shift, -1.2 * shift)
        a["Spine"]  = (-6.0 + 1.4 * breath, 2.0 * glance, 1.0 * shift)
        a["Chest"]  = (-4.5 + 2.0 * breath, 3.5 * glance, 0.8 * shift)
        a["Neck"]   = (-1.5 + 1.2 * breath, 7.5 * glance, 1.8 * math.sin(w))
        a["Head"]   = (-2.0 + 2.5 * math.cos(2.0 * w), 13.5 * glance, 2.8 * math.sin(w + 0.4))

        # Seated legs: thighs horizontal (+86 deg forward), shins vertical (-84 deg knee bend), feet planted
        ankle_tap = 5.5 * _bell(u, 0.65, 0.14)
        a["Thigh_L"] = (86.0 + 1.5 * shift, -5.0, -5.5)
        a["Shin_L"]  = (-84.0 - 2.0 * shift, 0.0, 0.0)
        a["Foot_L"]  = (-2.0 + ankle_tap, 3.0, 1.5)
        a["Thigh_R"] = (85.0 - 1.5 * shift, 5.5, 5.5)
        a["Shin_R"]  = (-82.0 + 2.0 * shift, 0.0, 0.0)
        a["Foot_R"]  = (-3.0, -3.0, -1.5)

        # Arms resting comfortably toward lap/thighs with subtle fidget
        a["Shoulder_L"] = (2.5, 3.0, -2.5)
        a["UpperArm_L"] = (26.0 + 3.0 * math.sin(w), -10.0, -7.0)
        a["Forearm_L"]  = (56.0 + 5.0 * math.cos(w), 18.0, -5.0)
        a["Hand_L"]     = (-14.0 + 4.0 * math.sin(2.0 * w), 8.0, 6.0)

        a["Shoulder_R"] = (2.5, -3.0, 2.5)
        a["UpperArm_R"] = (28.0 - 3.0 * math.sin(w), 10.0, 7.0)
        a["Forearm_R"]  = (58.0 - 4.0 * math.cos(w), -18.0, 5.0)
        a["Hand_R"]     = (-14.0 - 4.0 * math.sin(2.0 * w), -8.0, -6.0)

    elif clip_name == "film_emergency":
        # Bystander braced & panning smartphone with both hands filming Engine 9 emergency response
        pan = math.sin(w) + 0.22 * math.sin(2.0 * w + 0.5)
        breath = math.sin(2.0 * w)
        micro = 0.9 * math.sin(5.0 * w)

        root = (0.015 * pan, -0.022 + 0.004 * breath, 0.008 * math.cos(w))
        a["Pelvis"] = (2.0, 9.0 * pan, -1.5 * pan)
        a["Spine"]  = (2.5 + 1.0 * breath, 10.5 * pan, 1.0 * pan)
        a["Chest"]  = (3.0 + 1.2 * breath, 13.0 * pan, 0.8 * pan)
        a["Neck"]   = (-2.0, 5.0 * pan, 0.8 * math.sin(w))
        a["Head"]   = (-3.5 + 1.5 * math.sin(2.0 * w), 6.0 * pan, 1.2 * math.sin(w))

        # Braced athletic wider stance
        a["Thigh_L"] = (11.0 + 2.0 * pan, -7.0, -6.5)
        a["Shin_L"]  = (-18.0 - 2.5 * pan, 0.0, 0.0)
        a["Foot_L"]  = (7.0, 5.0, 4.0)
        a["Thigh_R"] = (10.0 - 2.0 * pan, 8.0, 6.5)
        a["Shin_R"]  = (-16.5 + 2.5 * pan, 0.0, 0.0)
        a["Foot_R"]  = (6.5, -5.0, -4.0)

        # Both arms raised forward holding smartphone horizontally at upper-chest / eye level
        a["Shoulder_L"] = (6.0, 8.0, -4.0)
        a["UpperArm_L"] = (64.0 + 2.5 * breath + micro, -24.0, -8.0)
        a["Forearm_L"]  = (76.0 - 2.0 * breath, 30.0, -10.0)
        a["Hand_L"]     = (-14.0 + micro, 18.0, 12.0)

        a["Shoulder_R"] = (6.0, -8.0, 4.0)
        a["UpperArm_R"] = (64.0 + 2.5 * breath - micro, 24.0, 8.0)
        a["Forearm_R"]  = (76.0 - 2.0 * breath, -30.0, 10.0)
        a["Hand_R"]     = (-14.0 - micro, -18.0, -12.0)

    elif clip_name == "cover_ears_siren":
        # Startled flinch & hands pressed tightly over ears as Federal Q2B siren & airhorn pass
        wince = 0.65 + 0.35 * math.sin(w - 0.4) + 0.12 * math.sin(3.0 * w)
        tremor = math.sin(6.0 * w)

        root = (0.010 * math.sin(w), -0.055 - 0.022 * wince, 0.018 * wince)
        a["Pelvis"] = (-5.0 - 2.5 * wince, -4.0 * math.sin(w), 2.0 * math.sin(w))
        a["Spine"]  = (-8.0 - 4.0 * wince, -5.0 * wince, 3.0 * math.sin(w))
        a["Chest"]  = (-7.5 - 3.5 * wince, -6.0 * wince, 2.5 * math.sin(w))
        # Head tucked down & turned slightly away from siren blast
        a["Neck"]   = (-10.0 - 5.0 * wince, -8.0 - 5.0 * wince, 6.0 + 2.5 * tremor * 0.4)
        a["Head"]   = (-9.0 - 5.0 * wince, -10.0 - 6.0 * wince, 7.5 + 1.8 * tremor)

        # Crouched defensive stance
        a["Thigh_L"] = (18.0 + 6.0 * wince, -5.0, -5.0)
        a["Shin_L"]  = (-32.0 - 10.0 * wince, 0.0, 0.0)
        a["Foot_L"]  = (14.0 + 4.0 * wince, 4.0, 3.0)
        a["Thigh_R"] = (17.0 + 6.0 * wince, 6.0, 5.0)
        a["Shin_R"]  = (-30.0 - 10.0 * wince, 0.0, 0.0)
        a["Foot_R"]  = (13.0 + 4.0 * wince, -4.0, -3.0)

        # Shoulders hunched high, elbows raised out & tightly bent (~124 deg) clamping palms to ears
        a["Shoulder_L"] = (12.0 + 4.0 * wince, 8.0, 12.0 + 4.0 * wince)
        a["UpperArm_L"] = (84.0 + 6.0 * wince, -18.0, -48.0 - 5.0 * wince)
        a["Forearm_L"]  = (124.0 + 4.0 * wince + 1.5 * tremor, 36.0, -18.0)
        a["Hand_L"]     = (12.0, 18.0, 22.0)

        a["Shoulder_R"] = (12.0 + 4.0 * wince, -8.0, -12.0 - 4.0 * wince)
        a["UpperArm_R"] = (84.0 + 6.0 * wince, 18.0, 48.0 + 5.0 * wince)
        a["Forearm_R"]  = (124.0 + 4.0 * wince - 1.5 * tremor, -36.0, 18.0)
        a["Hand_R"]     = (12.0, -18.0, -22.0)

    elif clip_name == "flee_sprint":
        # Urgent full-stride sprint (~5.2 m/s): aggressive lean, explosive knee drive & arm pump
        bob = -0.064 * math.cos(2.0 * w - 0.32) + 0.012 - 0.008 * math.cos(4.0 * w)
        sway = 0.022 * math.sin(w + 0.10)
        root = (sway, bob, 0.022 * math.sin(2.0 * w))

        a["Pelvis"] = (-15.5 - 3.8 * math.cos(2.0 * w), 13.5 * math.cos(w - 0.08), -6.8 * math.sin(w + 0.12))
        a["Spine"]  = (-7.5 + 2.2 * math.cos(2.0 * w), -10.5 * math.cos(w - 0.15), 3.6 * math.sin(w + 0.18))
        a["Chest"]  = (-5.5 + 1.8 * math.cos(2.0 * w), -15.5 * math.cos(w - 0.22), 4.2 * math.sin(w + 0.22))
        a["Neck"]   = (12.0 - 2.4 * math.cos(2.0 * w), 6.5 * math.cos(w - 0.25), -2.2 * math.sin(w + 0.20))
        a["Head"]   = (10.5 - 2.0 * math.cos(2.0 * w), 5.5 * math.cos(w - 0.30) + 4.0 * math.sin(w), -2.0 * math.sin(w + 0.24))

        a["Thigh_L"], a["Shin_L"], a["Foot_L"] = _gait_leg_angles(u, -1, 62.0, 32.0, 26.0, 106.0, 15.0, 34.0, hip_abd_deg=3.0)
        a["Thigh_R"], a["Shin_R"], a["Foot_R"] = _gait_leg_angles(u, +1, 62.0, 32.0, 26.0, 106.0, 15.0, 34.0, hip_abd_deg=3.0)

        arm_l = -62.0 * math.cos(w - 0.15) + 8.0
        arm_r =  62.0 * math.cos(w - 0.15) + 8.0
        a["Shoulder_L"] = (5.0, -8.5 * math.cos(w - 0.18), -5.0)
        a["Shoulder_R"] = (5.0,  8.5 * math.cos(w - 0.18),  5.0)
        a["UpperArm_L"] = (arm_l,  14.0 * math.cos(w - 0.15), -14.0)
        a["UpperArm_R"] = (arm_r, -14.0 * math.cos(w - 0.15),  14.0)
        a["Forearm_L"]  = (96.0 + 18.0 * math.sin(w - 0.30), 18.0, -8.0)
        a["Forearm_R"]  = (96.0 - 18.0 * math.sin(w - 0.30), -18.0, 8.0)
        a["Hand_L"]     = (-10.0 + 8.0 * math.sin(w - 0.45), 0.0, 10.0)
        a["Hand_R"]     = (-10.0 - 8.0 * math.sin(w - 0.45), 0.0, -10.0)

    elif clip_name == "dive_dodge":
        # Non-looping 4-phase emergency sideways dive out of roadway onto curb:
        #   0.00..0.22: rapid anticipation crouch
        #   0.22..0.52: explosive lateral-forward leap & aerial tuck/roll
        #   0.52..0.76: ground impact absorption & protective curl
        #   0.76..1.00: push-up recovery to ready crouch
        p_crouch = _bell_nonperiodic(u, 0.14, 0.14)
        p_air    = _bell_nonperiodic(u, 0.36, 0.18)
        p_land   = _bell_nonperiodic(u, 0.64, 0.18)
        p_recov  = _smoothstep(0.68, 1.00, u)
        lateral  = _smoothstep(0.16, 0.62, u) * 0.85

        pelvis_y = (
            -0.24 * p_crouch
            + 0.14 * p_air
            - 0.62 * p_land
            - 0.28 * p_recov * (1.0 - p_land)
        )
        pelvis_z = -0.32 * _smoothstep(0.18, 0.64, u)
        root = (lateral, pelvis_y, pelvis_z)

        roll_body = -52.0 * p_air - 34.0 * p_land - 8.0 * p_recov
        pitch_body = -28.0 * p_crouch - 56.0 * p_air - 42.0 * p_land - 18.0 * p_recov
        yaw_body = -24.0 * p_air - 18.0 * p_land - 8.0 * p_recov

        a["Pelvis"] = (pitch_body, yaw_body, roll_body)
        a["Spine"]  = (-16.0 * p_crouch - 12.0 * p_air - 24.0 * p_land - 10.0 * p_recov, -12.0 * p_air, -14.0 * p_air + 10.0 * p_land)
        a["Chest"]  = (-14.0 * p_crouch - 10.0 * p_air - 22.0 * p_land - 8.0 * p_recov, -14.0 * p_air, -12.0 * p_air + 12.0 * p_land)
        a["Neck"]   = (14.0 * p_crouch + 18.0 * p_air - 12.0 * p_land + 10.0 * p_recov, 14.0 * p_air, 14.0 * p_air)
        a["Head"]   = (16.0 * p_crouch + 20.0 * p_air - 16.0 * p_land + 12.0 * p_recov, 18.0 * p_air, 16.0 * p_air)

        # Legs: deep coil -> explosive kick trailing -> curled absorb -> kneeling push-up
        a["Thigh_L"] = (58.0 * p_crouch - 18.0 * p_air + 76.0 * p_land + 64.0 * p_recov, -8.0, -14.0 * p_air - 6.0 * p_recov)
        a["Shin_L"]  = (-92.0 * p_crouch - 36.0 * p_air - 108.0 * p_land - 96.0 * p_recov, 0.0, 0.0)
        a["Foot_L"]  = (24.0 * p_crouch - 28.0 * p_air + 14.0 * p_land + 18.0 * p_recov, 0.0, 0.0)

        a["Thigh_R"] = (54.0 * p_crouch + 26.0 * p_air + 82.0 * p_land + 44.0 * p_recov, 10.0, 18.0 * p_air + 8.0 * p_recov)
        a["Shin_R"]  = (-86.0 * p_crouch - 58.0 * p_air - 112.0 * p_land - 74.0 * p_recov, 0.0, 0.0)
        a["Foot_R"]  = (22.0 * p_crouch - 22.0 * p_air + 16.0 * p_land + 12.0 * p_recov, 0.0, 0.0)

        # Arms: brace -> outstretched protective dive -> tuck/absorb -> push-off ground
        a["Shoulder_L"] = (10.0 * p_air + 14.0 * p_land, 12.0 * p_land, -10.0 * p_air)
        a["UpperArm_L"] = (30.0 * p_crouch + 112.0 * p_air + 74.0 * p_land + 54.0 * p_recov, -18.0 * p_land, -26.0 * p_air - 16.0 * p_recov)
        a["Forearm_L"]  = (52.0 * p_crouch + 32.0 * p_air + 104.0 * p_land + 46.0 * p_recov, 22.0 * p_land, 0.0)
        a["Hand_L"]     = (-24.0 * p_air - 36.0 * p_recov, 0.0, 12.0)

        a["Shoulder_R"] = (12.0 * p_air + 16.0 * p_land, -12.0 * p_land, 14.0 * p_air)
        a["UpperArm_R"] = (34.0 * p_crouch + 124.0 * p_air + 84.0 * p_land + 62.0 * p_recov, 20.0 * p_land, 34.0 * p_air + 18.0 * p_recov)
        a["Forearm_R"]  = (56.0 * p_crouch + 28.0 * p_air + 110.0 * p_land + 52.0 * p_recov, -22.0 * p_land, 0.0)
        a["Hand_R"]     = (-28.0 * p_air - 40.0 * p_recov, 0.0, -12.0)

    else:
        raise ValueError(f"Unknown clip name: {clip_name}")

    return root, a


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


def bake_biomech_library(out_path: Path, fps: int = FPS) -> Dict[str, Any]:
    """Bake all 11 Portland citizen 30 FPS Skeleton3D animation clips with smooth biomechanical curves."""
    t0 = time.time()
    clips_out: Dict[str, Any] = {}

    for spec in CLIP_SPECIFICATIONS:
        name = spec["name"]
        loop = bool(spec["loop"])
        num_frames = max(12, int(round(spec["duration_s"] * fps)))
        duration_s = round(num_frames / float(fps), 4)

        root_pos: List[List[float]] = []
        bone_tracks: Dict[str, List[List[float]]] = {b: [] for b in BONE_NAMES}
        prev_q: Dict[str, Optional[Quat]] = {b: None for b in BONE_NAMES}

        for i in range(num_frames):
            # Looping clips sample [0, 1) uniformly so frame N wraps cleanly to frame 0;
            # non-looping one-shot clips sample [0, 1] inclusive.
            u = (i / float(num_frames)) if loop else (i / float(max(1, num_frames - 1)))
            rpos, angles = _bake_clip_frame(name, u)
            root_pos.append([round(rpos[0], 4), round(rpos[1], 4), round(rpos[2], 4)])
            for bname in BONE_NAMES:
                rx, ry, rz = angles[bname]
                q = euler_deg_to_quat(rx, ry, rz)
                q = quat_align_hemisphere(q, prev_q[bname])
                prev_q[bname] = q
                bone_tracks[bname].append([round(q[0], 5), round(q[1], 5), round(q[2], 5), round(q[3], 5)])

        stats = _compute_clip_stats(root_pos, bone_tracks)
        clips_out[name] = {
            "name": name,
            "loop": loop,
            "fps": fps,
            "num_frames": num_frames,
            "duration_s": duration_s,
            "move_speed_mps": spec["move_speed_mps"],
            "source": "biomech_fourier_mocap_v1",
            "prompt": spec["prompt"],
            "root_pos": root_pos,
            "bones": bone_tracks,
            "stats": stats,
        }

    payload = {
        "format_version": "1.0",
        "generator": "m1_hymotion_rig_pipeline.py (biomech_fourier_mocap_v1)",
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

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, separators=(",", ":")))
    dt = time.time() - t0
    size_kb = out_path.stat().st_size / 1024.0
    print(f"Baked {len(clips_out)} biomechanical 30 FPS skeletal clips -> {out_path} ({size_kb:.1f} KB, {dt:.2f}s)", flush=True)
    for cname in payload["clip_names"]:
        c = clips_out[cname]
        st = c["stats"]
        print(
            f"  - {cname:18s} | {c['num_frames']:3d}f ({c['duration_s']:4.2f}s, {'loop' if c['loop'] else 'once'}) "
            f"| bob={st['pelvis_bob_mm']:5.1f}mm sway={st['pelvis_sway_mm']:5.1f}mm "
            f"| spine={st['spine_twist_deg']:5.1f}deg chest={st['chest_twist_deg']:5.1f}deg "
            f"| knee={st['peak_knee_flex_deg']:5.1f}deg ankle={st['ankle_range_deg']:4.1f}deg "
            f"| active={st['active_bones']}/19",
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
            fps=req.get("fps", 30),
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
        print("[INFO] Running built-in Biomechanical Fourier/Mocap-Curve Baker for immediate Godot 4.8 readiness...", flush=True)
        return bake_biomech_library(out_path=out_path, fps=FPS)

    if probe.get("gpu_broker", {}).get("overnight_factory_active"):
        msg = f"Overnight facade factory currently holds/uses GPU on {host}; deferring HY-Motion to respect broker."
        if strict:
            raise RuntimeError(msg)
        print(f"[INFO] {msg}", flush=True)
        print("[INFO] Running built-in Biomechanical Fourier/Mocap-Curve Baker without disturbing M1 Ultra GPU...", flush=True)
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
    ap.add_argument("--bake-biomech-library", action="store_true", help="Bake all 11 biomechanical 30 FPS clips immediately")
    ap.add_argument("--generate-clips", action="store_true", help="Generate all 11 clips (HY-Motion 1.0 on M1 Ultra if ready, else biomech baker)")
    ap.add_argument("--run-hymotion", action="store_true", help="Prefer HY-Motion 1.0 inference on M1 Ultra")
    ap.add_argument("--strict-hymotion", action="store_true", help="Fail instead of falling back if HY-Motion weights/GPU unavailable")
    ap.add_argument("--model-id", default="tencent/HY-Motion-1.0-Lite", help="HY-Motion HF repo id")
    ap.add_argument("--host", default=STUDIO_HOST, help="M1 Ultra SSH target")
    ap.add_argument("--out", default=str(DEFAULT_OUT), help="Output path for npc_motion_clips.json")
    args = ap.parse_args()

    if not (args.probe or args.bake_biomech_library or args.generate_clips or args.run_hymotion):
        ap.print_help()
        return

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
