#!/usr/bin/env python3
"""
V9 M1 ULTRA MAC STUDIO PROOF-OF-CONCEPT:
GOOGLE STREET VIEW -> AI RECTIFIED PHOTOGRAPHIC BUILDING FACADE + DEPTH-PRO 3D NORMAL MAP!
------------------------------------------------------------------------------------------
Uses the user's self-hosted Apple M1 Ultra 128GB Cyberstudio (bot@cyberstudio.tailacb9e2.ts.net):
  - Respects Cyberstudio's GPU broker lease (~/.cyberstudio/broker/broker.sock) cleanly!
  - Runs Qwen-Image 2.1 Edit (+ viggle-6step LoRA -> ~48s/facade) to strip foreground trees,
    cars, poles, powerlines & harsh shadows and produce crisp straight-on orthographic front
    facade textures matching each exact real Portland building!
  - Runs Cyberstudio's already-installed Depth Pro on each rectified facade -> converts depth
    gradients cleanly into OpenGL tangent-space Normal Maps for real 3D sunlit relief in Godot 4.8!
"""

import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REFS = ROOT / "data" / "street_level_refs"
OUT_DIR = ROOT / "godot_sim" / "textures" / "ai_facades"
OUT_DIR.mkdir(parents=True, exist_ok=True)
STUDIO_HOST = "bot@cyberstudio.tailacb9e2.ts.net"
REMOTE_DIR = "/tmp/st9_ai_poc"

# 4 Iconic Test Buildings (spanning Craftsman house, tree-occluded apartment, dark shingle Craftsman & Hawthorne commercial!)
POC_JOBS = [
    {
        "id": "1S1E01DA-7600-B1",
        "name": "1722 SE 39th Ave (Craftsman Bungalow)",
        "src": "bldg_01_1S1E01DA-7600-B1_1722_SE_39TH_AVE.jpg",
        "prompt": (
            "Create a clean, flat, straight-on orthographic architectural front elevation texture of the cream "
            "Craftsman bungalow house in the center of <image1>. Remove all trees, bushes, cars, sidewalk, "
            "powerlines, sky, and cast shadows. Show ONLY the complete symmetrical front facade wall edge-to-edge: "
            "off-white horizontal lap siding, front porch with thick white square columns, white porch railing balustrade, "
            "front door, picture window, and concrete foundation base, lit by flat even soft overcast daylight, "
            "photorealistic architectural game texture, straight vertical and horizontal lines."
        ),
    },
    {
        "id": "1S1E01DA-8000-B1",
        "name": "1616 SE 39th Ave (Cesar Apartments — Heavy Tree Occlusion Test!)",
        "src": "bldg_05_1S1E01DA-8000-B1_1616_SE_39TH_AVE.jpg",
        "prompt": (
            "Create a clean, flat, straight-on orthographic architectural front elevation texture of the three-story "
            "beige apartment building in <image1>. Completely remove ALL foreground trees, branches, bushes, wooden utility pole, "
            "powerlines, street, sky, and shadows so the ENTIRE unobstructed facade is clearly visible edge-to-edge: "
            "warm beige horizontal lap siding lower floors, vertical panel upper floor, crisp white framed windows, "
            "white gable entry portico with white glass panel door, and neat architectural trim, flat even soft overcast "
            "daylight, photorealistic seamless game facade texture, perfectly straight vertical and horizontal lines."
        ),
    },
    {
        "id": "1S1E01DA-9700-B1",
        "name": "1737 SE 39th Ave (Dark Shingle Craftsman Bungalow)",
        "src": "bldg_22_1S1E01DA-9700-B1_1737_SE_39TH_AVE.jpg",
        "prompt": (
            "Create a clean, flat, straight-on orthographic architectural front elevation texture of the dark brown-charcoal "
            "Craftsman bungalow house in the center of <image1>. Remove ALL foreground cars, bushes, green privacy screens, "
            "hedges, stone walls, sidewalk, trees, sky, powerlines, and harsh shadows. Show ONLY the complete unobstructed "
            "front facade wall edge-to-edge: dark weathered wood siding, recessed front porch with warm wood door, "
            "tapered brick-and-stone porch columns, dark-framed Craftsman windows, and horizontal trim, lit by flat even "
            "soft overcast daylight, photorealistic architectural game texture, straight vertical and horizontal lines."
        ),
    },
    {
        "id": "haw_3400_north",
        "name": "3400 SE Hawthorne Blvd (Modern Mixed-Use Storefront — Tree & SUV Removal Test!)",
        "src": "haw_04_34th_north.jpg",
        "prompt": (
            "Create a clean, flat, straight-on orthographic architectural front elevation texture of the modern dark charcoal "
            "mixed-use apartment and retail building in <image1>. Completely remove the foreground street tree, black SUV, "
            "parked cars, powerlines, sidewalk, and shadows so the ENTIRE unobstructed facade fills the frame edge-to-edge: "
            "gray concrete panel ground-floor storefront with glass entrance doors and black awning, dark charcoal horizontal "
            "siding upper floors with crisp rectangular modern windows and small black wall sconces, lit by flat even soft "
            "overcast daylight, photorealistic architectural game texture, perfectly straight vertical and horizontal lines."
        ),
    },
]

REMOTE_WORKER = r'''
import json, os, sys, time
from pathlib import Path
import numpy as np
from PIL import Image

sys.path.insert(0, str(Path.home() / ".cyberstudio/app/server/src"))
from cyberstudio.engines import build_engines, JobSpec, Hooks, mlx_set_limits, mlx_tidy
from cyberstudio.gpu import Lease
from cyberstudio import weights as cs_weights

mlx_set_limits()
work_dir = Path("/tmp/st9_ai_poc")
jobs = json.loads((work_dir / "jobs.json").read_text())

broker_sock = Path.home() / ".cyberstudio/broker/broker.sock"
lease = Lease(broker_sock if broker_sock.exists() else None)

engines = build_engines(fake=False)
qwen = engines["qwen-image-2.1"]
prep = engines["preprocess"]

# Resolve installed viggle-6step LoRA weight path via Cyberstudio weights registry!
lora_list = []
try:
    for attr in ("resolve_loras", "lora_paths", "weight_path"):
        if hasattr(cs_weights, attr):
            print("weights helper:", attr, flush=True)
    # Inspect Cyberstudio weights cache for viggle-6step safetensors
    w_roots = [Path.home() / ".cyberstudio", Path.home() / ".cache/huggingface"]
    for wr in w_roots:
        for p in wr.rglob("*viggle*.safetensors"):
            lora_list = [(str(p), 1.0)]
            break
        if lora_list:
            break
except Exception as e:
    print("LoRA lookup note:", e, flush=True)

print(f"Using Qwen 2.1 Edit | viggle LoRA: {lora_list}", flush=True)
use_fast = bool(lora_list)
if use_fast:
    qwen.loras = tuple(lora_list)

def depth_to_normal(depth_img: Image.Image, strength: float = 2.6) -> Image.Image:
    d = np.asarray(depth_img.convert("L"), dtype=np.float32) / 255.0
    # Gentle 3x3 box blur to remove depth quantization noise while keeping crisp architectural window/trim edges!
    d_pad = np.pad(d, 1, mode="edge")
    d_s = (d_pad[:-2,:-2]+d_pad[:-2,1:-1]+d_pad[:-2,2:]+
           d_pad[1:-1,:-2]+d_pad[1:-1,1:-1]+d_pad[1:-1,2:]+
           d_pad[2:,:-2]+d_pad[2:,1:-1]+d_pad[2:,2:]) / 9.0
    gx = (np.roll(d_s, -1, axis=1) - np.roll(d_s, 1, axis=1)) * strength
    gy = (np.roll(d_s, -1, axis=0) - np.roll(d_s, 1, axis=0)) * strength
    nz = np.ones_like(gx)
    inv = 1.0 / np.sqrt(gx*gx + gy*gy + nz*nz)
    nor = np.zeros((d.shape[0], d.shape[1], 3), dtype=np.uint8)
    nor[..., 0] = np.clip((-gx * inv) * 0.5 + 0.5, 0.0, 1.0) * 255.0
    nor[..., 1] = np.clip(( gy * inv) * 0.5 + 0.5, 0.0, 1.0) * 255.0
    nor[..., 2] = np.clip(( nz * inv) * 0.5 + 0.5, 0.0, 1.0) * 255.0
    return Image.fromarray(nor, mode="RGB")

hooks = Hooks(on_step=lambda s, t: print(f"    step {s}/{t}", flush=True))

print("Acquiring polite GPU lease from Cyberstudio broker...", flush=True)
lease.acquire("station9-fma-poc", "V9 Street-View AI Facade PoC", kind="image")
try:
    for j in jobs:
        t0 = time.time()
        src_p = work_dir / j["src"]
        alb_out = work_dir / f"{j['id']}_albedo.png"
        dep_out = work_dir / f"{j['id']}_depth.png"
        nor_out = work_dir / f"{j['id']}_normal.png"
        print(f"\n>>> Rectifying {j['id']} — {j['name']} ...", flush=True)
        spec = JobSpec(
            prompt=j["prompt"],
            seed=1706,
            width=1024,
            height=768,
            steps=6 if use_fast else 16,
            op="edit",
            guidance=1.0,
            images=[src_p],
            scheduler="viggle_turbo" if use_fast else None,
        )
        img = qwen.generate(spec, hooks)
        img.save(alb_out)
        print(f"  Saved rectified facade ({time.time()-t0:.1f}s) -> {alb_out.name}", flush=True)

        # Extract per-pixel Depth Pro map -> OpenGL tangent-space Normal Map!
        t1 = time.time()
        dspec = JobSpec(prompt="", seed=1, width=1024, height=768, steps=1, op="extract", images=[alb_out], params={"kind": "depth"})
        dimg = prep.generate(dspec, hooks)
        dimg.save(dep_out)
        nimg = depth_to_normal(dimg, strength=3.0)
        nimg.save(nor_out)
        print(f"  Generated Depth-Pro Normal Map ({time.time()-t1:.1f}s) -> {nor_out.name}", flush=True)
finally:
    qwen.unload()
    prep.unload()
    print("MLX tidy:", mlx_tidy(), flush=True)
    lease.release()
    print("Released Cyberstudio GPU broker lease cleanly!", flush=True)
'''


def main():
    t0 = time.time()
    print("=== V9 M1 ULTRA MAC STUDIO AI FACADE + DEPTH-PRO PROOF-OF-CONCEPT ===", flush=True)
    subprocess.run(["ssh", "-o", "BatchMode=yes", STUDIO_HOST, f"mkdir -p {REMOTE_DIR}"], check=True)
    files_to_send = [str(REFS / j["src"]) for j in POC_JOBS]
    jobs_json = Path("/tmp/st9_poc_jobs.json")
    jobs_json.write_text(json.dumps(POC_JOBS, indent=2))
    worker_py = Path("/tmp/st9_poc_worker.py")
    worker_py.write_text(REMOTE_WORKER)
    subprocess.run(["scp", "-q", *files_to_send, str(jobs_json), str(worker_py), f"{STUDIO_HOST}:{REMOTE_DIR}/"], check=True)
    subprocess.run(["ssh", "-o", "BatchMode=yes", STUDIO_HOST, f"mv {REMOTE_DIR}/st9_poc_jobs.json {REMOTE_DIR}/jobs.json && ~/.cyberstudio/app/server/.venv/bin/python {REMOTE_DIR}/st9_poc_worker.py"], check=True)
    # Download rectified facades + depth + normal maps back into godot_sim/textures/ai_facades/!
    subprocess.run(["scp", "-q", f"{STUDIO_HOST}:{REMOTE_DIR}/*_albedo.png", f"{STUDIO_HOST}:{REMOTE_DIR}/*_normal.png", f"{STUDIO_HOST}:{REMOTE_DIR}/*_depth.png", str(OUT_DIR) + "/"], check=True)
    print(f"\n=== STUDIO AI FACADE PoC COMPLETE in {time.time()-t0:.1f}s! Outputs in {OUT_DIR} ===", flush=True)


if __name__ == "__main__":
    main()
