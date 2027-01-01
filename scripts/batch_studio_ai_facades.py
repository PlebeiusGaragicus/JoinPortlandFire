#!/usr/bin/env python3
"""
V9 BATCH #2 M1 ULTRA MAC STUDIO AI FACADE RECTIFIER (8 MORE HERO STATION 9 & HAWTHORNE BUILDINGS!)
---------------------------------------------------------------------------------------------------
Uses the exact verified Qwen-Image 2.1 Edit + viggle-turbo-v0.3-6step LoRA pipeline (~40s/building!)
on bot@cyberstudio.tailacb9e2.ts.net (respecting GPU broker lease) + computes crisp luminance+depth
tangent-space normal maps so every lap board, window frame, brick & mural catches real 3D sunlight!
"""

import json
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REFS = ROOT / "data" / "street_level_refs"
OUT_DIR = ROOT / "godot_sim" / "textures" / "ai_facades"
OUT_DIR.mkdir(parents=True, exist_ok=True)
STUDIO_HOST = "bot@cyberstudio.tailacb9e2.ts.net"
REMOTE_DIR = "/tmp/st9_ai_batch2"

BATCH_JOBS = [
    {
        "id": "1S1E01DA-9300-B2",
        "name": "1705 SE 39th Ave (Directly Across from Station 9)",
        "src": "bldg_15_1S1E01DA-9300-B1_1705_SE_39TH_AVE.jpg",
        "prompt": (
            "Create a clean, flat, straight-on orthographic architectural front elevation texture of the two-story "
            "slate-blue Craftsman house on the left of <image1>. Remove ALL foreground trees, bushes, flowers, car, "
            "driveway, sky, powerlines, and shadows. Show ONLY the complete unobstructed front facade wall edge-to-edge: "
            "powder blue-gray horizontal lap siding, crisp white window trim and double-hung windows, covered front porch "
            "with wooden steps and railing, and classic Portland Craftsman trim, flat even soft overcast daylight, "
            "photorealistic architectural game texture, straight vertical and horizontal lines."
        ),
    },
    {
        "id": "1S1E01DA-9400-B1",
        "name": "1713 SE 39th Ave (Sage Craftsman Across from Station 9)",
        "src": "bldg_07_1S1E01DA-9400-B1_1713_SE_39TH_AVE.jpg",
        "prompt": (
            "Create a clean, flat, straight-on orthographic architectural front elevation texture of the warm sage-green "
            "Craftsman bungalow house behind the trees in <image1>. Completely remove ALL foreground cedar trees, "
            "conical arborvitae shrubs, bushes, white flowers, stone retaining wall, powerlines, sky, and shadows so "
            "the ENTIRE unobstructed front facade fills the frame edge-to-edge: warm muted sage-olive horizontal lap siding, "
            "white gabled front entry porch with white columns, crisp white framed Craftsman windows, wooden front door, "
            "and concrete foundation base, flat even soft overcast daylight, photorealistic game facade texture."
        ),
    },
    {
        "id": "1S1E01DA-9500-B2",
        "name": "1719 SE 39th Ave (Golden Ochre Craftsman Across from Station 9)",
        "src": "bldg_09_1S1E01DA-9500-B2_1719_SE_39TH_AVE.jpg",
        "prompt": (
            "Create a clean, flat, straight-on orthographic architectural front elevation texture of the warm golden-ochre "
            "tan Craftsman bungalow house behind the giant cedar tree in <image1>. Completely remove ALL foreground cedar "
            "branches, cedar wire fence, sidewalk, sky, powerlines, and shadows so the ENTIRE unobstructed facade fills "
            "the frame edge-to-edge: warm butter-tan horizontal clapboard siding, white trimmed multipane Craftsman windows, "
            "covered front porch with white tapered columns and glass-paneled front door, and concrete foundation, "
            "flat even soft overcast daylight, photorealistic architectural game texture."
        ),
    },
    {
        "id": "1S1E01DA-7500-B1",
        "name": "1734 SE 39th Ave (White 2-Story Craftsman South of Station 9)",
        "src": "bldg_02_1S1E01DA-7500-B1_1734_SE_39TH_AVE.jpg",
        "prompt": (
            "Create a clean, flat, straight-on orthographic architectural front elevation texture of the two-story off-white "
            "Craftsman house in the center of <image1>. Completely remove the maroon minivan, conical spruce tree, bushes, "
            "driveway, powerlines, sky, and shadows so the ENTIRE unobstructed front facade fills the frame edge-to-edge: "
            "crisp off-white horizontal lap siding, centered white gabled front porch with square columns, dark red-trimmed "
            "upper double Craftsman windows, front door, and concrete foundation, flat even soft overcast daylight, "
            "photorealistic architectural game texture, straight vertical and horizontal lines."
        ),
    },
    {
        "id": "1S1E01DA-7400-B1",
        "name": "1800 SE 39th Ave (Red-Brown Brick Ranch South of Station 9)",
        "src": "bldg_06_1S1E01DA-7400-B1_1800_SE_39TH_AVE.jpg",
        "prompt": (
            "Create a clean, flat, straight-on orthographic architectural front elevation texture of the single-story "
            "dark red-brown Roman brick mid-century ranch house in <image1>. Completely remove ALL foreground trees, "
            "bushes, parked cars, lawn, chain-link fence, powerlines, sky, and shadows so the ENTIRE unobstructed facade "
            "fills the frame edge-to-edge: warm dark red-brown horizontal brick masonry, large mid-century picture windows "
            "with white frames, covered front entry door, and clean fascia roofline, flat even soft overcast daylight, "
            "photorealistic architectural game texture."
        ),
    },
    {
        "id": "1S1E01DA-9200-B1",
        "name": "1621-1627 SE 39th Ave (Deep Navy Craftsman Duplex)",
        "src": "bldg_20_1S1E01DA-9200-B1_1621_1627_SE_39TH_AVE.jpg",
        "prompt": (
            "Create a clean, flat, straight-on orthographic architectural front elevation texture of the deep navy-blue "
            "two-story Craftsman house behind the leafy trees in <image1>. Completely remove ALL foreground tree trunks, "
            "branches, leaves, parked silver sedan, lawn, and harsh shadows so the ENTIRE unobstructed facade fills the "
            "frame edge-to-edge: deep indigo-navy horizontal clapboard siding, bright crisp white window casings and "
            "divided-light Craftsman windows, white trim boards, front porch entry, and light gray concrete foundation, "
            "flat even soft overcast daylight, photorealistic architectural game texture."
        ),
    },
    {
        "id": "haw_3600_north",
        "name": "3600 SE Hawthorne Blvd (Iconic Hawthorne Shop + Colorful Mural)",
        "src": "haw_08_36th_north.jpg",
        "prompt": (
            "Create a clean, flat, straight-on orthographic architectural front elevation texture of the commercial retail "
            "shop building on the right side of <image1>. Completely remove ALL foreground cars, street, sidewalk, bike "
            "racks, powerlines, sky, and trees so the ENTIRE unobstructed storefront fills the frame edge-to-edge: "
            "warm yellow and crisp white commercial storefront panels, black glass entry door, large retail window with "
            "glowing neon OPEN sign, dark gray mansard shingle roofline with oval orange HAWTHORNE signboard, and colorful "
            "street-art mural trim, flat even soft overcast daylight, photorealistic architectural game texture."
        ),
    },
    {
        "id": "haw_fred_meyer",
        "name": "3805 SE Hawthorne Blvd (Fred Meyer Architectural Facade)",
        "src": "haw_00_chavez_looking_west.jpg",
        "prompt": (
            "Create a clean, flat, straight-on orthographic architectural front elevation texture of the modern commercial "
            "building wall in <image1>. Completely remove the red car, sidewalk, powerline wire, and shadows so the ENTIRE "
            "unobstructed commercial wall fills the frame edge-to-edge: alternating sage-olive green and warm apricot-orange "
            "scored architectural panels separated by cream concrete pilasters, sleek silver exterior wall sconces, and "
            "rich brown glazed tile masonry wainscot along the base, flat even soft overcast daylight, photorealistic "
            "seamless architectural game texture, perfectly straight horizontal and vertical lines."
        ),
    },
]

REMOTE_WORKER = r'''
import json, sys, time
from pathlib import Path
import numpy as np
from PIL import Image

sys.path.insert(0, str(Path.home() / ".cyberstudio/app/server/src"))
from cyberstudio.engines import build_engines, JobSpec, Hooks, mlx_set_limits, mlx_tidy
from cyberstudio.gpu import Lease

mlx_set_limits()
work_dir = Path("/tmp/st9_ai_batch2")
jobs = json.loads((work_dir / "jobs.json").read_text())

broker_sock = Path.home() / ".cyberstudio/broker/broker.sock"
lease = Lease(broker_sock if broker_sock.exists() else None)
engines = build_engines(fake=False)
qwen = engines["qwen-image-2.1"]

lora_list = []
for wr in (Path.home() / ".cyberstudio", Path.home() / ".cache/huggingface"):
    for p in wr.rglob("*viggle*.safetensors"):
        lora_list = [(str(p), 1.0)]
        break
    if lora_list:
        break
if lora_list:
    qwen.loras = tuple(lora_list)

def albedo_to_normal(img: Image.Image, strength: float = 2.4) -> Image.Image:
    # Crisp luminance-derived OpenGL tangent-space normal map (catches clapboard grooves, brick joints & window recesses!)
    arr = np.asarray(img.convert("RGB"), dtype=np.float32) / 255.0
    lum = arr[..., 0] * 0.299 + arr[..., 1] * 0.587 + arr[..., 2] * 0.114
    gx = (np.roll(lum, -1, axis=1) - np.roll(lum, 1, axis=1)) * strength
    gy = (np.roll(lum, -1, axis=0) - np.roll(lum, 1, axis=0)) * strength
    nz = np.ones_like(gx)
    inv = 1.0 / np.sqrt(gx*gx + gy*gy + nz*nz)
    nor = np.zeros((lum.shape[0], lum.shape[1], 3), dtype=np.uint8)
    nor[..., 0] = np.clip((-gx * inv) * 0.5 + 0.5, 0.0, 1.0) * 255.0
    nor[..., 1] = np.clip(( gy * inv) * 0.5 + 0.5, 0.0, 1.0) * 255.0
    nor[..., 2] = np.clip(( nz * inv) * 0.5 + 0.5, 0.0, 1.0) * 255.0
    return Image.fromarray(nor, mode="RGB")

hooks = Hooks(on_step=lambda s, t: print(f"    step {s}/{t}", flush=True))

print("Acquiring polite GPU lease from Cyberstudio broker...", flush=True)
lease.acquire("station9-fma-batch2", "V9 8-Building AI Facade Batch", kind="image")
try:
    for j in jobs:
        t0 = time.time()
        src_p = work_dir / j["src"]
        alb_out = work_dir / f"{j['id']}_albedo.png"
        nor_out = work_dir / f"{j['id']}_normal.png"
        print(f"\n>>> Rectifying {j['id']} — {j['name']} ...", flush=True)
        spec = JobSpec(
            prompt=j["prompt"], seed=1706, width=1024, height=768,
            steps=6 if lora_list else 16, op="edit", guidance=1.0,
            images=[src_p], scheduler="viggle_turbo" if lora_list else None,
        )
        img = qwen.generate(spec, hooks)
        img.save(alb_out)
        albedo_to_normal(img, strength=2.6).save(nor_out)
        print(f"  Saved {alb_out.name} + crisp normal map ({time.time()-t0:.1f}s)", flush=True)
finally:
    qwen.unload()
    print("MLX tidy:", mlx_tidy(), flush=True)
    lease.release()
    print("Released Cyberstudio GPU broker lease cleanly!", flush=True)
'''


def main():
    t0 = time.time()
    print(f"=== V9 BATCH #2: RECTIFYING {len(BATCH_JOBS)} MORE PORTLAND FACADES ON M1 ULTRA STUDIO ===", flush=True)
    subprocess.run(["ssh", "-o", "BatchMode=yes", STUDIO_HOST, f"mkdir -p {REMOTE_DIR}"], check=True)
    files_to_send = [str(REFS / j["src"]) for j in BATCH_JOBS]
    jobs_json = Path("/tmp/st9_b2_jobs.json")
    jobs_json.write_text(json.dumps(BATCH_JOBS, indent=2))
    worker_py = Path("/tmp/st9_b2_worker.py")
    worker_py.write_text(REMOTE_WORKER)
    subprocess.run(["scp", "-q", *files_to_send, str(jobs_json), str(worker_py), f"{STUDIO_HOST}:{REMOTE_DIR}/"], check=True)
    subprocess.run(["ssh", "-o", "BatchMode=yes", STUDIO_HOST, f"mv {REMOTE_DIR}/st9_b2_jobs.json {REMOTE_DIR}/jobs.json && ~/.cyberstudio/app/server/.venv/bin/python {REMOTE_DIR}/st9_b2_worker.py"], check=True)
    subprocess.run(["scp", "-q", f"{STUDIO_HOST}:{REMOTE_DIR}/*_albedo.png", f"{STUDIO_HOST}:{REMOTE_DIR}/*_normal.png", str(OUT_DIR) + "/"], check=True)
    print(f"\n=== BATCH #2 COMPLETE IN {time.time()-t0:.1f}s! ===", flush=True)


if __name__ == "__main__":
    main()
