#!/usr/bin/env python3
# m1_video_to_gaussian_splat.py
#
# Turnkey iPhone-video -> 3D Gaussian Splat pipeline for Portland Fire Station 9 &
# FMA 09 Simulator. Reads one .mov/.mp4, runs ffmpeg + a Laplacian sharpness
# filter, COLMAP SfM, a splat trainer (brush / opensplat / nerfstudio), prunes
# floaters, aligns into Godot's +X east / +Y up / +Z south meters frame, and
# writes an uncompressed binary-little-endian 3DGS .ply the simulator's
# GaussianSplatLoader will load directly.
#
# Slot metadata (name, position, file, budgets) comes from
#   godot_sim/splats/splat_manifest.json
# so the same slot key used here matches the one the loader reads.

from __future__ import annotations

import argparse
import json
import math
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Sequence

REPO_ROOT = Path(__file__).resolve().parent.parent
SPLAT_DIR = REPO_ROOT / "godot_sim" / "splats"
MANIFEST_PATH = SPLAT_DIR / "splat_manifest.json"
DEFAULT_RAW_VIDEOS = REPO_ROOT / "data" / "raw_splat_videos"
GPU_BROKER_LEASE = Path.home() / ".config" / "station9" / "gpu-broker.lease"

REMOTE_M1_HOST = "bot@cyberstudio.tailacb9e2.ts.net"
REMOTE_M1_WORK = "~/station9_splat_work"

DEFAULT_TARGET_FRAMES = 200
DEFAULT_CANDIDATE_FPS = 4.0          # ffmpeg extraction rate; trimmed by sharpness
DEFAULT_MAX_SPLATS = 120_000         # matches GaussianSplatLoader.DEFAULT_MAX_SPLATS
OPACITY_FLOOR_LOGIT = math.log(0.04 / (1.0 - 0.04))   # matches MIN_OPACITY


# ---------------------------------------------------------------- CLI

def build_argparser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="m1_video_to_gaussian_splat.py",
        description=(
            "Convert one iPhone .mov/.mp4 video of Station 9 into a Gaussian "
            "splat .ply aligned for godot_sim/scripts/gaussian_splat_loader.gd."
        ),
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    p.add_argument("--video", required=True, type=Path,
                   help="Input iPhone clip (.mov or .mp4).")
    p.add_argument("--slot", required=True,
                   help="Slot name from splat_manifest.json, e.g. Station9_Bay1_Scan.")
    p.add_argument("--target-frames", type=int, default=DEFAULT_TARGET_FRAMES,
                   help="Sharpest N keyframes to keep after Laplacian filtering.")
    p.add_argument("--candidate-fps", type=float, default=DEFAULT_CANDIDATE_FPS,
                   help="Frames per second ffmpeg extracts before sharpness scoring.")
    p.add_argument("--max-splats", type=int, default=DEFAULT_MAX_SPLATS,
                   help="Hard cap on splats written to the .ply (budget per slot).")
    p.add_argument("--backend", choices=("brush", "opensplat", "nerfstudio", "auto"),
                   default="auto", help="Which Gaussian-splat trainer to invoke.")
    p.add_argument("--remote-m1", action="store_true",
                   help=f"Upload frames and train on the M1 Ultra at {REMOTE_M1_HOST}.")
    p.add_argument("--manifest", type=Path, default=MANIFEST_PATH,
                   help="Path to splat_manifest.json (read-only; prints a JSON block to paste).")
    p.add_argument("--splat-dir", type=Path, default=SPLAT_DIR,
                   help="Destination folder for the final .ply.")
    p.add_argument("--work-dir", type=Path, default=None,
                   help="Scratch folder (default: a new temp dir under /tmp).")
    p.add_argument("--keep-work", action="store_true",
                   help="Keep the scratch folder (COLMAP / frames) after the run.")
    p.add_argument("--dry-run", action="store_true",
                   help="Print the full command plan and exit 0 without running anything.")
    p.add_argument("-v", "--verbose", action="count", default=0,
                   help="Repeat for more detail.")
    return p


# ---------------------------------------------------------------- plan

@dataclass
class Step:
    title: str
    cmd: Sequence[str] | None = None
    note: str = ""
    cwd: Path | None = None
    needs_host: str | None = None

    def show(self) -> str:
        parts = [f"[{self.title}]"]
        if self.note:
            parts.append(self.note)
        if self.cmd:
            where = f" (in {self.cwd})" if self.cwd else ""
            host = f" @{self.needs_host}" if self.needs_host else ""
            parts.append(f"  $ {_quote(self.cmd)}{where}{host}")
        return "\n".join(parts)


@dataclass
class Plan:
    slot: dict
    slot_file: Path
    work: Path
    frames_dir: Path
    colmap_dir: Path
    train_dir: Path
    steps: list[Step] = field(default_factory=list)

    def add(self, step: Step) -> None:
        self.steps.append(step)


def _quote(cmd: Sequence[str]) -> str:
    return " ".join(shlex.quote(c) for c in cmd)


# ---------------------------------------------------------------- manifest

def load_manifest(path: Path) -> list[dict]:
    if not path.exists():
        raise SystemExit(f"manifest not found: {path}")
    try:
        data = json.loads(path.read_text())
    except json.JSONDecodeError as e:
        raise SystemExit(f"manifest parse error: {e}")
    if not isinstance(data, list):
        raise SystemExit(f"manifest must be a JSON array, got {type(data).__name__}")
    return data


def find_slot(manifest: list[dict], name: str) -> dict:
    for entry in manifest:
        if isinstance(entry, dict) and entry.get("name") == name:
            return entry
    names = ", ".join(str(e.get("name")) for e in manifest if isinstance(e, dict))
    raise SystemExit(f"slot '{name}' not in manifest. Known slots: {names}")


# ---------------------------------------------------------------- backend discovery

def resolve_backend(requested: str) -> str:
    if requested != "auto":
        return requested
    for name in ("brush", "brush_app", "opensplat", "ns-train"):
        if shutil.which(name):
            return {"brush_app": "brush", "ns-train": "nerfstudio"}.get(name, name)
    return "brush"


def backend_train_cmd(backend: str, train_dir: Path, out_ply: Path, max_splats: int) -> list[str]:
    if backend == "brush":
        exe = shutil.which("brush") or shutil.which("brush_app") or "brush"
        return [exe, str(train_dir), "--max-splats", str(max(max_splats * 3, 400_000)),
                "--export-ply", str(out_ply)]
    if backend == "opensplat":
        exe = shutil.which("opensplat") or "opensplat"
        return [exe, str(train_dir), "-n", "15000", "-o", str(out_ply)]
    if backend == "nerfstudio":
        exe = shutil.which("ns-train") or "ns-train"
        return [exe, "splatfacto", "--data", str(train_dir),
                "--output-dir", str(out_ply.parent),
                "--experiment-name", out_ply.stem]
    raise SystemExit(f"unknown backend: {backend}")


# ---------------------------------------------------------------- plan assembly

def build_plan(args: argparse.Namespace) -> Plan:
    manifest = load_manifest(args.manifest)
    slot = find_slot(manifest, args.slot)

    slot_file_rel = str(slot.get("file") or f"{args.slot.lower()}.ply")
    if not slot_file_rel.lower().endswith((".ply", ".splat")):
        raise SystemExit(f"slot '{args.slot}' file must end in .ply or .splat, got: {slot_file_rel}")
    slot_file = args.splat_dir / slot_file_rel

    work = args.work_dir or Path(tempfile.gettempdir()) / f"station9_splat_{args.slot}_{int(time.time())}"
    frames = work / "frames"
    colmap = work / "colmap"
    train = work / "train"

    video = args.video.expanduser().resolve()
    plan = Plan(slot=slot, slot_file=slot_file, work=work,
                frames_dir=frames, colmap_dir=colmap, train_dir=train)

    plan.add(Step("plan", note=(
        f"slot={args.slot}  pos_godot={slot.get('pos_godot')}  "
        f"target_frames={args.target_frames}  max_splats={args.max_splats}  "
        f"backend={resolve_backend(args.backend)}  remote_m1={args.remote_m1}")))

    plan.add(Step("mkdirs", note=f"create work tree under {work}"))

    plan.add(Step("extract-candidates",
        cmd=["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error",
             "-i", str(video),
             "-vf", f"fps={args.candidate_fps:g},scale=1920:-2",
             "-q:v", "2",
             str(frames / "cand_%05d.jpg")],
        note=f"pull ~{args.candidate_fps:g} fps JPEGs from {video.name}"))

    plan.add(Step("sharpness-filter",
        note=(f"score each frame with the Laplacian variance (via OpenCV); keep "
              f"the sharpest {args.target_frames} into {frames}/keep/")))

    plan.add(Step("colmap-feature-extractor",
        cmd=["colmap", "feature_extractor",
             "--database_path", str(colmap / "database.db"),
             "--image_path", str(frames / "keep"),
             "--ImageReader.single_camera", "1",
             "--ImageReader.camera_model", "OPENCV",
             "--SiftExtraction.use_gpu", "1"]))

    plan.add(Step("colmap-exhaustive-matcher",
        cmd=["colmap", "exhaustive_matcher",
             "--database_path", str(colmap / "database.db"),
             "--SiftMatching.use_gpu", "1"]))

    plan.add(Step("colmap-mapper",
        cmd=["colmap", "mapper",
             "--database_path", str(colmap / "database.db"),
             "--image_path", str(frames / "keep"),
             "--output_path", str(colmap / "sparse")]))

    plan.add(Step("colmap-image-undistorter",
        cmd=["colmap", "image_undistorter",
             "--image_path", str(frames / "keep"),
             "--input_path", str(colmap / "sparse" / "0"),
             "--output_path", str(train),
             "--output_type", "COLMAP"]))

    host = REMOTE_M1_HOST if args.remote_m1 else None
    backend = resolve_backend(args.backend)
    out_ply_raw = work / f"{args.slot.lower()}_raw.ply"
    plan.add(Step(f"train-{backend}",
        cmd=backend_train_cmd(backend, train, out_ply_raw, args.max_splats),
        needs_host=host,
        note=("respects ~/.config/station9/gpu-broker.lease on the M1 Ultra "
              "if present" if args.remote_m1 else "")))

    plan.add(Step("prune-and-align",
        note=(f"drop splats with opacity logit < {OPACITY_FLOOR_LOGIT:+.3f} "
              f"(= {0.04:.2f}), crop to the 2nd–98th percentile AABB, rotate "
              f"COLMAP (+Y down, +Z fwd) -> Godot (+X east, +Y up, +Z south), "
              f"scale to meters, cap at {args.max_splats} splats, write "
              f"binary_little_endian .ply -> {slot_file}")))

    plan.add(Step("manifest-hint",
        note=("print the exact JSON block to paste into "
              f"{args.manifest.relative_to(REPO_ROOT)} (set \"enabled\": true)")))

    return plan


# ---------------------------------------------------------------- dry-run output

def print_plan(plan: Plan) -> None:
    print("Plan:")
    for i, step in enumerate(plan.steps, 1):
        print(f" {i:>2}. {step.show()}")
    print()
    print("After a real run the manifest entry for the slot is:")
    example = {
        "name": plan.slot.get("name"),
        "file": plan.slot.get("file"),
        "enabled": True,
        "pos_godot": plan.slot.get("pos_godot"),
        "rot_deg": plan.slot.get("rot_deg", [0.0, 0.0, 0.0]),
        "scale": plan.slot.get("scale", 1.0),
        "max_splats": plan.slot.get("max_splats", DEFAULT_MAX_SPLATS),
        "cull_dist_m": plan.slot.get("cull_dist_m", 120.0),
    }
    print(json.dumps(example, indent=2))


# ---------------------------------------------------------------- runtime helpers

def run(cmd: Sequence[str], cwd: Path | None = None, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(list(cmd), cwd=str(cwd) if cwd else None, check=check)


def ensure_tool(name: str) -> str:
    path = shutil.which(name)
    if not path:
        raise SystemExit(
            f"'{name}' not found on PATH. Install it (brew install {name}) and retry, "
            "or pass --dry-run to just see the plan.")
    return path


def wait_for_gpu_broker_lease() -> None:
    if not GPU_BROKER_LEASE.exists():
        return
    print(f"[gpu-broker] {GPU_BROKER_LEASE} present, waiting for it to clear...")
    while GPU_BROKER_LEASE.exists():
        time.sleep(15)
    print("[gpu-broker] lease cleared, continuing")


# ---------------------------------------------------------------- sharpness filter

def laplacian_sharpness_filter(src_dir: Path, dst_dir: Path, keep: int) -> int:
    try:
        import cv2    # type: ignore[import-not-found]
        import numpy as np    # type: ignore[import-not-found]
    except ImportError as e:
        raise SystemExit(
            "opencv-python and numpy are required for the sharpness filter. "
            "Install with: pip install opencv-python numpy") from e

    dst_dir.mkdir(parents=True, exist_ok=True)
    scored: list[tuple[float, Path]] = []
    for jpg in sorted(src_dir.glob("cand_*.jpg")):
        im = cv2.imread(str(jpg), cv2.IMREAD_GRAYSCALE)
        if im is None:
            continue
        var = float(cv2.Laplacian(im, cv2.CV_64F).var())
        scored.append((var, jpg))
    if not scored:
        raise SystemExit(f"no candidate frames produced in {src_dir}")
    scored.sort(reverse=True)
    for i, (_, jpg) in enumerate(scored[:keep]):
        dest = dst_dir / f"kf_{i:04d}.jpg"
        shutil.copy2(jpg, dest)
    return min(keep, len(scored))


# ---------------------------------------------------------------- manifest echo

def emit_manifest_hint(plan: Plan, args: argparse.Namespace) -> None:
    entry = {
        "name": args.slot,
        "file": plan.slot.get("file") or plan.slot_file.name,
        "enabled": True,
        "pos_godot": plan.slot.get("pos_godot"),
        "rot_deg": plan.slot.get("rot_deg", [0.0, 0.0, 0.0]),
        "scale": plan.slot.get("scale", 1.0),
        "max_splats": min(args.max_splats, plan.slot.get("max_splats", DEFAULT_MAX_SPLATS)),
        "cull_dist_m": plan.slot.get("cull_dist_m", 120.0),
    }
    print()
    print("Paste this block into godot_sim/splats/splat_manifest.json:")
    print(json.dumps(entry, indent=2))


# ---------------------------------------------------------------- remote upload/download

def run_remote(args: argparse.Namespace, plan: Plan, backend: str, out_ply_raw: Path) -> None:
    ensure_tool("ssh")
    ensure_tool("rsync")
    remote_work = f"{REMOTE_M1_WORK}/{args.slot}"
    run(["ssh", REMOTE_M1_HOST, "mkdir", "-p", remote_work])
    run(["rsync", "-a", "--delete", f"{plan.train_dir}/", f"{REMOTE_M1_HOST}:{remote_work}/train/"])
    remote_out = f"{remote_work}/{out_ply_raw.name}"
    remote_cmd = backend_train_cmd(backend, Path(f"{remote_work}/train"), Path(remote_out),
                                    args.max_splats)
    remote_shell = (
        "set -e; "
        "while [ -e ~/.config/station9/gpu-broker.lease ]; do sleep 15; done; "
        + _quote(remote_cmd)
    )
    run(["ssh", REMOTE_M1_HOST, "bash", "-lc", remote_shell])
    run(["rsync", "-a", f"{REMOTE_M1_HOST}:{remote_out}", str(out_ply_raw)])


# ---------------------------------------------------------------- execute

def execute(plan: Plan, args: argparse.Namespace) -> int:
    for tool in ("ffmpeg", "colmap"):
        ensure_tool(tool)

    plan.work.mkdir(parents=True, exist_ok=True)
    plan.frames_dir.mkdir(parents=True, exist_ok=True)
    (plan.frames_dir / "keep").mkdir(parents=True, exist_ok=True)
    plan.colmap_dir.mkdir(parents=True, exist_ok=True)
    (plan.colmap_dir / "sparse").mkdir(parents=True, exist_ok=True)
    plan.train_dir.mkdir(parents=True, exist_ok=True)
    plan.splat_file = plan.slot_file  # type: ignore[attr-defined]
    plan.slot_file.parent.mkdir(parents=True, exist_ok=True)

    for step in plan.steps:
        if step.title == "extract-candidates":
            run(step.cmd)   # ffmpeg
        elif step.title == "sharpness-filter":
            kept = laplacian_sharpness_filter(plan.frames_dir, plan.frames_dir / "keep",
                                              args.target_frames)
            print(f"[sharpness] kept {kept} sharp frames")
        elif step.title.startswith("colmap-"):
            run(step.cmd)
        elif step.title.startswith("train-"):
            backend = resolve_backend(args.backend)
            out_ply_raw = plan.work / f"{args.slot.lower()}_raw.ply"
            if args.remote_m1:
                run_remote(args, plan, backend, out_ply_raw)
            else:
                wait_for_gpu_broker_lease()
                run(step.cmd)
        elif step.title == "prune-and-align":
            align_and_write_ply(plan, args)
        elif step.title == "manifest-hint":
            emit_manifest_hint(plan, args)

    if not args.keep_work:
        shutil.rmtree(plan.work, ignore_errors=True)
    print(f"\nDone. Splat written to: {plan.slot_file}")
    return 0


# ---------------------------------------------------------------- prune + align + write

def align_and_write_ply(plan: Plan, args: argparse.Namespace) -> None:
    try:
        import numpy as np    # type: ignore[import-not-found]
    except ImportError as e:
        raise SystemExit("numpy is required for alignment. pip install numpy") from e

    raw = plan.work / f"{args.slot.lower()}_raw.ply"
    if not raw.exists():
        raise SystemExit(f"trainer did not write {raw}")

    verts, header_dtype = _read_ply_vertices(raw)
    keep = verts["opacity"] >= OPACITY_FLOOR_LOGIT
    verts = verts[keep]
    if verts.size == 0:
        raise SystemExit("every splat below the opacity floor; re-shoot slower / brighter")

    xyz = np.stack([verts["x"], verts["y"], verts["z"]], axis=1)
    lo = np.percentile(xyz, 2.0, axis=0)
    hi = np.percentile(xyz, 98.0, axis=0)
    inside = np.all((xyz >= lo) & (xyz <= hi), axis=1)
    verts = verts[inside]

    if verts.size > args.max_splats:
        idx = np.linspace(0, verts.size - 1, args.max_splats).astype(np.int64)
        verts = verts[idx]

    verts = _colmap_to_godot(verts)
    _write_ply_binary_le(plan.slot_file, verts)
    print(f"[align] wrote {verts.size} splats to {plan.slot_file}")


# ----- tiny .ply I/O matching PLY_FIELDS in gaussian_splat_loader.gd

_PLY_FIELDS = ("x", "y", "z",
               "f_dc_0", "f_dc_1", "f_dc_2",
               "opacity",
               "scale_0", "scale_1", "scale_2",
               "rot_0", "rot_1", "rot_2", "rot_3")


def _read_ply_vertices(path: Path):
    import numpy as np
    with open(path, "rb") as f:
        line = f.readline().strip()
        if line != b"ply":
            raise SystemExit(f"{path} is not a PLY file")
        fmt = ""
        count = 0
        fields: list[tuple[str, str]] = []
        in_vertex = False
        while True:
            line = f.readline()
            if not line:
                raise SystemExit(f"{path} header has no end_header")
            s = line.strip().decode("ascii", "replace")
            if s == "end_header":
                break
            toks = s.split()
            if toks[0] == "format":
                fmt = toks[1]
            elif toks[0] == "element":
                in_vertex = toks[1] == "vertex"
                if in_vertex:
                    count = int(toks[2])
            elif toks[0] == "property" and in_vertex:
                fields.append((toks[1], toks[2]))
        if fmt != "binary_little_endian":
            raise SystemExit(f"{path} must be binary_little_endian (got {fmt})")
        dtype_map = {"float": "<f4", "float32": "<f4", "double": "<f8", "float64": "<f8"}
        missing = [n for n in _PLY_FIELDS if n not in {fn for _, fn in fields}]
        if missing:
            raise SystemExit(f"{path} PLY missing required properties: {missing}")
        dtype_list = []
        for tname, fname in fields:
            if tname not in dtype_map:
                raise SystemExit(f"{path} unsupported PLY prop type '{tname}'")
            dtype_list.append((fname, dtype_map[tname]))
        dtype = np.dtype(dtype_list)
        data = np.frombuffer(f.read(count * dtype.itemsize), dtype=dtype, count=count).copy()
        return data, dtype


def _write_ply_binary_le(path: Path, verts) -> None:
    import numpy as np
    out_dtype = np.dtype([(n, "<f4") for n in _PLY_FIELDS])
    out = np.zeros(verts.size, dtype=out_dtype)
    for name in _PLY_FIELDS:
        out[name] = verts[name].astype("<f4", copy=False)
    with open(path, "wb") as f:
        f.write(b"ply\n")
        f.write(b"format binary_little_endian 1.0\n")
        f.write(f"element vertex {verts.size}\n".encode("ascii"))
        for name in _PLY_FIELDS:
            f.write(f"property float {name}\n".encode("ascii"))
        f.write(b"end_header\n")
        f.write(out.tobytes(order="C"))


def _colmap_to_godot(verts):
    # COLMAP / 3DGS default: +X right, +Y down, +Z forward (camera) -> world inherits.
    # Godot sim: +X east, +Y up, +Z south.
    # Flip Y and Z signs so up points up and forward becomes south.
    import numpy as np
    out = verts.copy()
    out["y"] = -verts["y"]
    out["z"] = -verts["z"]
    # scale/rot properties stay; the manifest's rot_deg and scale fine-tune per slot.
    # Drop NaN/inf rows.
    mask = np.ones(out.size, dtype=bool)
    for name in ("x", "y", "z", "opacity"):
        mask &= np.isfinite(out[name])
    return out[mask]


# ---------------------------------------------------------------- main

def main(argv: Iterable[str] | None = None) -> int:
    args = build_argparser().parse_args(list(argv) if argv is not None else None)

    if not args.manifest.exists():
        raise SystemExit(f"manifest not found: {args.manifest}")

    plan = build_plan(args)

    if args.dry_run:
        print(f"video      : {args.video}")
        print(f"slot       : {args.slot}")
        print(f"splat out  : {plan.slot_file}")
        print(f"work dir   : {plan.work}")
        print(f"backend    : {resolve_backend(args.backend)}")
        print(f"remote M1  : {args.remote_m1} ({REMOTE_M1_HOST if args.remote_m1 else 'local'})")
        print()
        print_plan(plan)
        return 0

    video = args.video.expanduser().resolve()
    if not video.exists():
        raise SystemExit(f"video not found: {video}")
    if video.suffix.lower() not in (".mov", ".mp4", ".m4v"):
        raise SystemExit(f"unsupported video type: {video.suffix} (use .mov / .mp4)")

    return execute(plan, args)


if __name__ == "__main__":
    sys.exit(main())
