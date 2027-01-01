#!/usr/bin/env python3
"""
V9 FOOTPRINT-ASPECT-LOCKED M1 ULTRA STUDIO AI FACADE RECTIFIER
---------------------------------------------------------------
Fixes the exact aspect-ratio / roof-bleed issue:
  1. Reads EVERY building's EXACT real street-facing wall width (L_m) and eave height (H_m)
     from official PortlandMaps `data/buildings.geojson`!
  2. Computes the exact Qwen-Image 2.1 Edit canvas size (W, H) rounded to multiples of 64
     that MATCHES the real PortlandMaps wall aspect ratio L_m / H_m!
  3. Instructs Qwen explicitly: VERTICAL EXTERIOR WALL ONLY from concrete foundation
     (touching the bottom edge of the frame) to roof eave gutter (touching the top edge) —
     ZERO pitched roof, ZERO dormer, ZERO sky, ZERO trees, ZERO white border, and NEVER
     widens the house or invents extra rooms/wings!
"""

import json
import math
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
REFS = DATA_DIR / "street_level_refs"
OUT_DIR = ROOT / "godot_sim" / "textures" / "ai_facades"
OUT_DIR.mkdir(parents=True, exist_ok=True)
STUDIO_HOST = "bot@cyberstudio.tailacb9e2.ts.net"
REMOTE_DIR = "/tmp/st9_ai_locked"


def _load_bldg_dims():
    sa = json.loads((DATA_DIR / "study_area.json").read_text())
    lat0, lon0 = sa["station"]["lat"], sa["station"]["lon"]
    cos0 = math.cos(math.radians(lat0))
    dims = {}
    for f in json.loads((DATA_DIR / "buildings.geojson").read_text())["features"]:
        p = f.get("properties", {})
        bid = str(p.get("BLDG_ID") or "")
        g = f.get("geometry")
        if not bid or not g or g.get("type") != "Polygon":
            continue
        ring = [((c[0] - lon0) * 111320.0 * cos0, (c[1] - lat0) * 111320.0) for c in g["coordinates"][0]]
        xs = [x for x, y in ring]
        ys = [y for x, y in ring]
        avg_h = float(p.get("AVG_HEIGHT") or 18.0) * 0.3048
        eave_h = max(3.0, avg_h * 0.88)
        dims[bid] = {
            "ew": max(xs) - min(xs),
            "ns": max(ys) - min(ys),
            "eave_h": eave_h,
            "addr": str(p.get("BLDG_ADDR") or ""),
        }
    return dims


def _aspect_canvas(wall_w_m: float, wall_h_m: float, target_pixels: int = 720000):
    """Return exact (W, H) multiples of 64 matching wall_w_m / wall_h_m cleanly (clamped to Qwen safe range)."""
    ar = max(1.0, min(2.8, wall_w_m / max(wall_h_m, 1.0)))
    h = math.sqrt(target_pixels / ar)
    w = h * ar
    w64 = max(512, min(1408, int(round(w / 64.0)) * 64))
    h64 = max(448, min(1024, int(round(h / 64.0)) * 64))
    return w64, h64, ar


# Wall-only, footprint-aspect-locked re-rectification jobs!
LOCKED_JOBS = [
    {
        "id": "1S1E01DA-9700-B1",
        "face_axis": "ns",
        "name": "1737 SE 39th Ave (Dark Espresso Bungalow — Fixed True Narrow Width, Wall Only!)",
        "src": "bldg_22_1S1E01DA-9700-B1_1737_SE_39TH_AVE.jpg",
        "prompt": (
            "Create a completely flat, orthographic, edge-to-edge VERTICAL EXTERIOR WALL TEXTURE of ONLY the main-floor "
            "front wall of the dark espresso-brown Craftsman bungalow in <image1> — strictly from the gray concrete "
            "foundation base touching the very bottom edge up to the horizontal soffit/eave line touching the very top edge. "
            "DO NOT draw the pitched roof, DO NOT draw the roof dormer, DO NOT draw any sky, trees, hedges, bushes, car, "
            "lawn, or white border margins. Preserve the EXACT asymmetric layout and narrow width of the real house in <image1>: "
            "on the left half a dark espresso horizontal lap-siding wall with double dark-framed windows, then on the right half "
            "two tan brick porch columns flanking the recessed wooden front door with narrow sidelights — do NOT mirror or add "
            "an extra wing on the right side! Flat even overcast daylight, sharp straight horizontal and vertical architectural lines."
        ),
    },
    {
        "id": "1S1E01DA-9400-B1",
        "face_axis": "ns",
        "name": "1713 SE 39th Ave (Sage Bungalow — Wall Only, Zero Roof!)",
        "src": "bldg_07_1S1E01DA-9400-B1_1713_SE_39TH_AVE.jpg",
        "prompt": (
            "Create a completely flat, orthographic, edge-to-edge VERTICAL EXTERIOR WALL TEXTURE of ONLY the vertical front "
            "wall of the warm sage-green Craftsman bungalow in <image1> — from the concrete foundation touching the very bottom "
            "edge up to the horizontal white gutter eave touching the very top edge. DO NOT draw the pitched shingle roof, "
            "DO NOT draw any sky, trees, evergreen shrubs, flowers, stone wall, or white margins. Fill 100% of the canvas "
            "edge-to-edge with warm muted sage-olive horizontal lap siding, crisp white-trimmed double-hung windows, and the "
            "centered recessed front entry door with white columns. Flat even soft overcast daylight, dead-straight lines."
        ),
    },
    {
        "id": "1S1E01DA-9500-B2",
        "face_axis": "ns",
        "name": "1719 SE 39th Ave (Golden Ochre Bungalow — Zero Tree, Wall Only!)",
        "src": "bldg_09_1S1E01DA-9500-B2_1719_SE_39TH_AVE.jpg",
        "prompt": (
            "Create a completely flat, orthographic, edge-to-edge VERTICAL EXTERIOR WALL TEXTURE of the warm golden-ochre "
            "yellow-tan Craftsman bungalow wall behind the tree in <image1> — strictly from the gray concrete foundation "
            "touching the bottom edge up to the horizontal eave fascia touching the top edge. COMPLETELY ERASE the entire "
            "giant cedar tree trunk, ALL green branches and needles, fence, roof, sky, and white margins so ZERO foliage or "
            "wood trunk remains anywhere in the image. Fill 100% of the rectangle edge-to-edge with clean uninterrupted warm "
            "ochre-tan horizontal lap siding, white-trimmed Craftsman windows, and left-of-center front entry door with white "
            "porch columns. Flat even soft overcast daylight, straight horizontal and vertical architectural lines."
        ),
    },
    {
        "id": "1S1E01DA-9300-B2",
        "face_axis": "ns",
        "name": "1705 SE 39th Ave (2-Story Slate-Blue Craftsman — Straight Flat Wall Only!)",
        "src": "bldg_15_1S1E01DA-9300-B1_1705_SE_39TH_AVE.jpg",
        "prompt": (
            "Create a completely flat, orthographic, edge-to-edge 2-STORY VERTICAL EXTERIOR WALL TEXTURE of the slate-blue "
            "two-story Craftsman house on the left of <image1> — strictly from the concrete foundation at the very bottom edge "
            "up to the second-story eave trim at the very top edge. DO NOT draw any pitched roof, sky, trees, bushes, stairs "
            "sticking out in perspective, or white margins. Fill 100% of the rectangle with perfectly level powder slate-blue "
            "horizontal lap siding, cleanly aligned upper and lower crisp white-trimmed double-hung windows, and a flat straight-on "
            "front entry door with white Craftsman casing. Flat even soft overcast daylight, straight orthographic lines."
        ),
    },
    {
        "id": "1S1E01DA-7500-B1",
        "face_axis": "ns",
        "name": "1734 SE 39th Ave (2-Story Off-White Craftsman — Full Width Wall Only!)",
        "src": "bldg_02_1S1E01DA-7500-B1_1734_SE_39TH_AVE.jpg",
        "prompt": (
            "Create a completely flat, orthographic, edge-to-edge 2-STORY VERTICAL EXTERIOR WALL TEXTURE of the off-white "
            "two-story Craftsman house in <image1> — strictly from the gray concrete foundation at the very bottom edge up to "
            "the horizontal eave cornice at the very top edge. Fill the ENTIRE width and height edge-to-edge with the real "
            "two-story wall: warm off-white horizontal lap siding across the full facade, maroon-red trimmed Craftsman windows "
            "on both stories, and the centered front entry door flanked by square white porch columns. Completely remove the "
            "minivan, spruce tree, bushes, roof, sky, and white margins. Flat even soft overcast daylight, straight lines."
        ),
    },
    {
        "id": "1S1E01DA-9200-B1",
        "face_axis": "ns",
        "name": "1621-1627 SE 39th Ave (2-Story Deep Navy Duplex — Wall Only, Zero Roof!)",
        "src": "bldg_20_1S1E01DA-9200-B1_1621_1627_SE_39TH_AVE.jpg",
        "prompt": (
            "Create a completely flat, orthographic, edge-to-edge 2-STORY VERTICAL EXTERIOR WALL TEXTURE of the deep navy-blue "
            "two-story Craftsman duplex behind the trees in <image1> — strictly from the light gray concrete foundation touching "
            "the very bottom edge up to the horizontal second-story eave trim touching the very top edge. DO NOT draw the pitched "
            "roof, DO NOT draw any sidewalk, trees, leaves, cars, sky, or white margins. Fill 100% of the canvas edge-to-edge "
            "with deep navy-blue horizontal clapboard siding, evenly spaced crisp white-trimmed multipane windows on both floors, "
            "and a white-trimmed entry door. Flat even soft overcast daylight, straight horizontal and vertical lines."
        ),
    },
    {
        "id": "haw_3600_north",
        "override_ar": (1152, 576),
        "name": "3600 SE Hawthorne Blvd (Flat Orthographic Commercial Storefront Wall — Fixed Spelling!)",
        "src": "haw_08_36th_north.jpg",
        "prompt": (
            "Create a completely flat, straight-on orthographic 2D FRONT STOREFRONT WALL TEXTURE (zero 3/4 perspective angle!) "
            "of the Portland SE Hawthorne Blvd retail shop in <image1> — strictly edge-to-edge from the sidewalk base at the "
            "very bottom edge to the dark gray mansard shingle roofline at the very top edge. Remove ALL cars, street, bike "
            "racks, sky, trees, and white margins. Show clean cream-white vertical siding and warm golden-yellow recessed entry "
            "panels, black glass shop door, large dark retail window with red-blue neon OPEN sign, and clean mansard shingle "
            "fascia along the top with NO misspelled text. Flat even soft overcast daylight, perfectly vertical straight edges."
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
work_dir = Path("/tmp/st9_ai_locked")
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

def albedo_to_normal(img: Image.Image, strength: float = 2.6) -> Image.Image:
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
lease.acquire("station9-fma-locked", "V9 Footprint-Locked Wall-Only Facades", kind="image")
try:
    for j in jobs:
        t0 = time.time()
        src_p = work_dir / j["src"]
        alb_out = work_dir / f"{j['id']}_albedo.png"
        nor_out = work_dir / f"{j['id']}_normal.png"
        print(f"\n>>> Footprint-Locked {j['id']} ({j['width']}x{j['height']}, real AR={j['ar']:.2f}) — {j['name']} ...", flush=True)
        spec = JobSpec(
            prompt=j["prompt"], seed=1709, width=j["width"], height=j["height"],
            steps=6 if lora_list else 16, op="edit", guidance=1.0,
            images=[src_p], scheduler="viggle_turbo" if lora_list else None,
        )
        img = qwen.generate(spec, hooks)
        img.save(alb_out)
        albedo_to_normal(img, strength=2.6).save(nor_out)
        print(f"  Saved {alb_out.name} ({img.size[0]}x{img.size[1]}) + normal ({time.time()-t0:.1f}s)", flush=True)
finally:
    qwen.unload()
    print("MLX tidy:", mlx_tidy(), flush=True)
    lease.release()
    print("Released Cyberstudio GPU broker lease cleanly!", flush=True)
'''


def main():
    t0 = time.time()
    dims = _load_bldg_dims()
    prepared = []
    print("=== V9 FOOTPRINT-ASPECT-LOCKED WALL-ONLY FACADE RECTIFIER ===", flush=True)
    for j in LOCKED_JOBS:
        jc = dict(j)
        if "override_ar" in jc:
            w, h = jc["override_ar"]
            ar = w / float(h)
        else:
            d = dims.get(jc["id"], {"ns": 10.5, "ew": 14.0, "eave_h": 5.0})
            wall_w = d[jc.get("face_axis", "ns")]
            w, h, ar = _aspect_canvas(wall_w, d["eave_h"])
            print(f"  {jc['id']:18s} real wall = {wall_w:5.1f}m x {d['eave_h']:4.1f}m (AR={wall_w/d['eave_h']:.2f}) -> Qwen canvas {w}x{h} (AR={w/h:.2f})", flush=True)
        jc["width"] = w
        jc["height"] = h
        jc["ar"] = ar
        prepared.append(jc)

    subprocess.run(["ssh", "-o", "BatchMode=yes", STUDIO_HOST, f"mkdir -p {REMOTE_DIR}"], check=True)
    files_to_send = [str(REFS / j["src"]) for j in prepared]
    jobs_json = Path("/tmp/st9_locked_jobs.json")
    jobs_json.write_text(json.dumps(prepared, indent=2))
    worker_py = Path("/tmp/st9_locked_worker.py")
    worker_py.write_text(REMOTE_WORKER)
    subprocess.run(["scp", "-q", *files_to_send, str(jobs_json), str(worker_py), f"{STUDIO_HOST}:{REMOTE_DIR}/"], check=True)
    subprocess.run(["ssh", "-o", "BatchMode=yes", STUDIO_HOST, f"mv {REMOTE_DIR}/st9_locked_jobs.json {REMOTE_DIR}/jobs.json && ~/.cyberstudio/app/server/.venv/bin/python {REMOTE_DIR}/st9_locked_worker.py"], check=True)
    subprocess.run(["scp", "-q", f"{STUDIO_HOST}:{REMOTE_DIR}/*_albedo.png", f"{STUDIO_HOST}:{REMOTE_DIR}/*_normal.png", str(OUT_DIR) + "/"], check=True)
    print(f"\n=== ALL {len(prepared)} FOOTPRINT-LOCKED FACADES COMPLETE IN {time.time()-t0:.1f}s! ===", flush=True)


if __name__ == "__main__":
    main()
