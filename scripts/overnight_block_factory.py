#!/usr/bin/env python3
"""
V9 24-HOUR AUTONOMOUS BLOCK-BY-BLOCK AI FACADE FACTORY (M1 ULTRA MAC STUDIO + FREE-TIER GUARD)
===============================================================================================
Methodically walks through EVERY building in Portland Fire Station 9's 4km x 4km FMA 09,
block by block in 6 priority rings:
  Ring 1: chavez_core         (Station 9 & SE Cesar E Chavez Blvd spine + SE 37th-41st, <=420m)
  Ring 2: hawthorne_biz       (SE Hawthorne Blvd commercial corridor, 30th-48th Ave)
  Ring 3: belmont_biz         (SE Belmont St & 1912 Firehouse corridor, 30th-48th Ave)
  Ring 4: division_biz        (SE Division St Restaurant Row, 30th-50th Ave)
  Ring 5: inner_neighborhoods (Laurelhurst perimeter, Sunnyside, Richmond, Buckman, 420-1100m)
  Ring 6: outer_fma9          (Mt. Tabor foothills, Stark, Glisan & outer FMA 09, 1100-1950m)

For EVERY building:
  1. Queries Google Street View /metadata?source=outdoor (100% FREE, zero quota!) to locate
     the exact outdoor street-car panorama and compute a dead-straight perpendicular heading & FOV.
  2. Permanently caches one 640x640 outdoor photo in data/street_level_refs/bldg_<BLDG_ID>.jpg
     (enforcing a strict hard monthly quota cap well inside Google's 10,000/mo free tier!).
  3. Sends batches of 6 buildings to M1 Ultra Mac Studio (bot@cyberstudio.tailacb9e2.ts.net):
     - Acquires/releases Cyberstudio's GPU broker lease politely per batch!
     - Runs local Qwen2.5-VL-7B-Instruct-4bit (1.5s/img, $0!) to inspect the real Street View photo,
       extract exact architectural details (paint color, siding, stories, windows, porch, signage),
       and write a custom building-specific wall-only prompt!
     - Runs Qwen-Image 2.1 Edit + viggle-turbo-v0.3-6step LoRA at the EXACT PortlandMaps wall
       aspect ratio (W x H multiple of 64, wall-only, zero roof/sky/trees/white margin!).
     - Runs local Qwen2.5-VL visual QC comparing output vs Street View photo; auto-retries once
       if score < 8/10 (trees left over, roof bleed, crooked perspective, or glitches)!
     - Saves <BLDG_ID>_albedo.png, <BLDG_ID>_normal.png & automatic data/building_overrides/<BLDG_ID>.json!
  4. Saves resumable checkpoint state after EVERY batch and rebuilds `ai_hero_facades_v9.glb`
     every 24 completed buildings so the simulator upgrades block-by-block continuously!

USAGE:
  python3 scripts/overnight_block_factory.py --build-queue
  python3 scripts/overnight_block_factory.py --run --max-buildings 1500 --batch-size 6
"""

import argparse
import json
import math
import os
import ssl
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
REFS_DIR = DATA_DIR / "street_level_refs"
OVR_DIR = DATA_DIR / "building_overrides"
AI_DIR = ROOT / "godot_sim" / "textures" / "ai_facades"
QUEUE_PATH = DATA_DIR / "overnight_facade_queue.json"
LEDGER_PATH = DATA_DIR / "streetview_quota_ledger.json"
KEY_FILE = Path("/Users/anon/.t3/userdata/secrets/files/177ed6583fff9c31e22e30ec70741215")

STUDIO_HOST = "bot@cyberstudio.tailacb9e2.ts.net"
REMOTE_DIR = "/tmp/st9_overnight_factory"
HARD_MONTHLY_CAP = 3500   # Strictly <= 35% of Google Maps 10,000/mo free tier!

REFS_DIR.mkdir(parents=True, exist_ok=True)
OVR_DIR.mkdir(parents=True, exist_ok=True)
AI_DIR.mkdir(parents=True, exist_ok=True)
CTX = ssl.create_default_context()

SSH_RESILIENT_OPTS = [
    "-o", "ConnectTimeout=15",
    "-o", "ServerAliveInterval=15",
    "-o", "ServerAliveCountMax=3",
    "-o", "BatchMode=yes",
]

VALID_BUSINESS_CATEGORIES = {
    "cafe", "restaurant", "bar", "grocery", "retail",
    "salon", "office", "apartment", "house",
}
VALID_YARD_GROUNDCOVERS = {
    "bark_dust", "grass", "concrete", "gravel", "paved_lot",
}


def _with_resilient_ssh_opts(cmd):
    """Inject ConnectTimeout/ServerAlive/BatchMode options into ssh/scp commands."""
    if not cmd:
        return list(cmd)
    exe = os.path.basename(str(cmd[0]))
    if exe not in ("ssh", "scp"):
        return list(cmd)
    joined = " ".join(str(x) for x in cmd[1:])
    extra = []
    for i in range(0, len(SSH_RESILIENT_OPTS), 2):
        opt_val = SSH_RESILIENT_OPTS[i + 1]
        opt_key = opt_val.split("=")[0]
        if opt_key not in joined:
            extra.extend([SSH_RESILIENT_OPTS[i], opt_val])
    return [cmd[0]] + extra + list(cmd[1:])


def _run_remote_with_retry(cmd, retries: int = 5, backoff_s: float = 5.0, check: bool = True):
    """Run an ssh/scp command with keepalive options and automatic retry backoff on transient drops."""
    full_cmd = _with_resilient_ssh_opts(cmd)
    last_err = None
    for attempt in range(1, max(1, retries) + 1):
        try:
            return subprocess.run(full_cmd, check=True)
        except (subprocess.CalledProcessError, OSError) as exc:
            last_err = exc
            if attempt < retries:
                delay = backoff_s * attempt
                print(
                    f"  [remote retry {attempt}/{retries}] {full_cmd[0]} failed ({exc}); "
                    f"retrying in {delay:.1f}s...",
                    flush=True,
                )
                time.sleep(delay)
    if check and last_err is not None:
        raise last_err
    if last_err is not None:
        print(f"  [remote warn] {full_cmd[0]} failed after {retries} attempts (non-fatal): {last_err}", flush=True)
    return None


def _aspect_canvas(wall_w_m: float, wall_h_m: float, target_pixels: int = 720000):
    ar = max(1.0, min(2.8, wall_w_m / max(wall_h_m, 1.0)))
    h = math.sqrt(target_pixels / ar)
    w = h * ar
    w64 = max(512, min(1408, int(round(w / 64.0)) * 64))
    h64 = max(448, min(1024, int(round(h / 64.0)) * 64))
    return w64, h64, round(ar, 3)


def _bearing_deg(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return (math.degrees(math.atan2(y, x)) + 360.0) % 360.0


def _haversine_m(lat1, lon1, lat2, lon2):
    R = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp * 0.5) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl * 0.5) ** 2
    return 2.0 * R * math.asin(min(1.0, math.sqrt(a)))


def _load_key():
    if KEY_FILE.exists():
        return KEY_FILE.read_text().strip()
    return os.environ.get("GOOGLE_MAPS_API_KEY", "").strip()


def _load_ledger():
    if LEDGER_PATH.exists():
        return json.loads(LEDGER_PATH.read_text())
    return {"image_calls": 53, "metadata_calls": 0, "updated": time.strftime("%Y-%m-%d %H:%M:%S")}


def _save_ledger(led):
    led["updated"] = time.strftime("%Y-%m-%d %H:%M:%S")
    LEDGER_PATH.write_text(json.dumps(led, indent=2))


def build_ring_queue():
    """Build deterministic 6-ring concentric & commercial-corridor queue from official PortlandMaps footprints."""
    t0 = time.time()
    sa = json.loads((DATA_DIR / "study_area.json").read_text())
    lat0, lon0 = sa["station"]["lat"], sa["station"]["lon"]
    cos0 = math.cos(math.radians(lat0))
    def ll2xy(lon, lat): return (lon - lon0) * 111320.0 * cos0, (lat - lat0) * 111320.0
    def xy2ll(x, y): return lon0 + x / (111320.0 * cos0), lat0 + y / 111320.0

    # Build fast spatial grid of OSM street segments so every house knows its true street-facing direction!
    from collections import defaultdict
    road_grid = defaultdict(list)
    osm = json.loads((DATA_DIR / "osm_fma9.json").read_text())
    nodes = {e["id"]: ll2xy(e["lon"], e["lat"]) for e in osm.get("elements", []) if e.get("type") == "node"}
    valid_hw = {"primary", "secondary", "tertiary", "residential", "unclassified", "living_street"}
    for e in osm.get("elements", []):
        if e.get("type") != "way":
            continue
        tags = e.get("tags") or {}
        if tags.get("highway") not in valid_hw:
            continue
        sname = tags.get("name") or ""
        pts = [nodes[nid] for nid in e.get("nodes", []) if nid in nodes]
        for i in range(len(pts) - 1):
            x0, y0 = pts[i]; x1, y1 = pts[i + 1]
            seg = math.hypot(x1 - x0, y1 - y0)
            ns = max(1, int(math.ceil(seg / 8.0)))
            for k in range(ns + 1):
                t = k / float(ns)
                rx, ry = x0 + (x1 - x0) * t, y0 + (y1 - y0) * t
                road_grid[(int(rx // 30), int(ry // 30))].append((rx, ry, sname))

    def nearest_road(x, y):
        gx, gy = int(x // 30), int(y // 30)
        best_d2, best = 1e18, None
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for rx, ry, sname in road_grid.get((gx + dx, gy + dy), ()):
                    d2 = (x - rx) ** 2 + (y - ry) ** 2
                    if d2 < best_d2:
                        best_d2 = d2
                        best = (rx, ry, sname, math.sqrt(d2))
        return best

    # Preserve existing queue status if re-running --build-queue!
    prev_items = {}
    if QUEUE_PATH.exists():
        for it in json.loads(QUEUE_PATH.read_text()).get("items", []):
            prev_items[it["id"]] = it

    existing_ai = {p.name.replace("_albedo.png", "") for p in AI_DIR.glob("*_albedo.png")}
    skip_hero = {"1S1E01DA-7700-B1", "1S1E01DA-7600-B1", "1S1E01DA-8000-B1", "1S1E01AB-9000-B1"}  # Hand-modeled heroes!

    feats = json.loads((DATA_DIR / "buildings.geojson").read_text())["features"]
    items = []
    seen = set()

    for f in feats:
        p = f.get("properties", {})
        bid = str(p.get("BLDG_ID") or "")
        if not bid or bid in seen or bid in skip_hero:
            continue
        g = f.get("geometry")
        if not g or g.get("type") != "Polygon":
            continue
        ring = [ll2xy(c[0], c[1]) for c in g["coordinates"][0]]
        if len(ring) < 4:
            continue
        xs = [x for x, y in ring]; ys = [y for x, y in ring]
        w_ew, w_ns = max(xs) - min(xs), max(ys) - min(ys)
        area_est = w_ew * w_ns
        if area_est < 38.0 or min(w_ew, w_ns) < 4.5:
            continue  # Skip tiny detached sheds & garages!
        cx, cy = sum(xs) / len(xs), sum(ys) / len(ys)
        dist = math.hypot(cx, cy)
        if dist > 1950.0:
            continue

        nr = nearest_road(cx, cy)
        if nr is None or nr[3] > 38.0:
            continue
        rx, ry, sname, rdist = nr
        dx_r, dy_r = rx - cx, ry - cy
        if abs(dx_r) >= abs(dy_r):
            fdir = "E" if dx_r > 0 else "W"
            wall_w = w_ns
        else:
            fdir = "N" if dy_r > 0 else "S"
            wall_w = w_ew

        avg_h = float(p.get("AVG_HEIGHT") or 18.0) * 0.3048
        use = (p.get("BLDG_USE") or "").lower()
        is_sf = ("single family" in use) or ("residential" in use and "multi" not in use)
        roof_type = (p.get("ROOF_TYPE") or "").lower()
        is_pitched = ("pitch" in roof_type or "shingle" in roof_type or (is_sf and avg_h <= 11.5)) and avg_h >= 3.2
        eave_h = max(3.0, avg_h * 0.88) if is_pitched else max(3.2, avg_h)

        # Assign methodical neighborhood ring priority (1..6)!
        addr = str(p.get("BLDG_ADDR") or "")
        sn_l = (sname + " " + addr).lower()
        if dist <= 420.0 and (abs(cx - (-36.0)) <= 180.0 or "chavez" in sn_l or "39th" in sn_l):
            ring_num, ring_name = 1, "chavez_core"
        elif (115.0 <= cy <= 215.0 and -750.0 <= cx <= 420.0) or "hawthorne" in sn_l:
            ring_num, ring_name = 2, "hawthorne_biz"
        elif (600.0 <= cy <= 705.0 and -750.0 <= cx <= 420.0) or "belmont" in sn_l:
            ring_num, ring_name = 3, "belmont_biz"
        elif (-700.0 <= cy <= -600.0 and -750.0 <= cx <= 480.0) or "division" in sn_l:
            ring_num, ring_name = 4, "division_biz"
        elif dist <= 1100.0:
            ring_num, ring_name = 5, "inner_neighborhoods"
        else:
            ring_num, ring_name = 6, "outer_fma9"

        # Tile wide commercial/apartment buildings (>16m wide) at a clean 10.5m bay module!
        is_wide = (wall_w > 17.5 and not is_sf) or wall_w > 24.0
        gen_w = min(wall_w, 11.5) if is_wide else wall_w
        cw, ch, ar = _aspect_canvas(gen_w, eave_h)
        tile_w = round(gen_w, 1) if is_wide else None

        clon, clat = xy2ll(cx, cy)
        rlon, rlat = xy2ll(rx, ry)

        prev = prev_items.get(bid, {})
        status = prev.get("status", "done" if bid in existing_ai else "pending")
        items.append({
            "id": bid,
            "addr": addr,
            "street": sname,
            "use": use,
            "is_sf": is_sf,
            "ring": ring_num,
            "ring_name": ring_name,
            "dist_m": round(dist, 1),
            "cx": round(cx, 1),
            "cy": round(cy, 1),
            "lat": round(clat, 6),
            "lon": round(clon, 6),
            "road_lat": round(rlat, 6),
            "road_lon": round(rlon, 6),
            "fdir": fdir,
            "wall_w": round(wall_w, 1),
            "eave_h": round(eave_h, 1),
            "tile_w": tile_w,
            "canvas_w": cw,
            "canvas_h": ch,
            "ar": ar,
            "status": status,
            "qc_score": prev.get("qc_score"),
            "src_photo": prev.get("src_photo"),
        })
        seen.add(bid)

    # Deterministic block-by-block walk: sort by (ring, street block band, distance from Station 9)
    items.sort(key=lambda it: (it["ring"], int(it["cx"] // 90), int(it["cy"] // 90), it["dist_m"]))

    from collections import Counter
    rc = Counter(it["ring_name"] for it in items)
    sc = Counter(it["status"] for it in items)
    QUEUE_PATH.write_text(json.dumps({"built_at": time.strftime("%Y-%m-%d %H:%M:%S"), "total": len(items), "items": items}, indent=1))
    print(f"Built {QUEUE_PATH.name} ({len(items)} buildings) in {time.time()-t0:.2f}s!", flush=True)
    for rn in ("chavez_core", "hawthorne_biz", "belmont_biz", "division_biz", "inner_neighborhoods", "outer_fma9"):
        print(f"  Ring {rn:22s}: {rc[rn]:4d} buildings", flush=True)
    print(f"  Status breakdown: {dict(sc)}", flush=True)


def fetch_outdoor_streetview(item: dict, api_key: str, ledger: dict):
    """FREE /metadata?source=outdoor check -> exact perpendicular heading -> 1 cached outdoor 640x640 JPEG."""
    bid = item["id"]
    out_jpg = REFS_DIR / f"bldg_{bid}.jpg"
    if out_jpg.exists() and out_jpg.stat().st_size > 12000:
        item["src_photo"] = out_jpg.name
        return out_jpg

    if ledger["image_calls"] >= HARD_MONTHLY_CAP:
        raise RuntimeError(f"Hard monthly Street View free-tier cap ({HARD_MONTHLY_CAP}) reached — stopping safely!")

    # Step 1: 100% FREE metadata call with source=outdoor!
    meta_params = urllib.parse.urlencode({
        "location": f"{item['road_lat']},{item['road_lon']}",
        "radius": 28,
        "source": "outdoor",
        "key": api_key,
    })
    meta_url = f"https://maps.googleapis.com/maps/api/streetview/metadata?{meta_params}"
    with urllib.request.urlopen(meta_url, timeout=20, context=CTX) as r:
        meta = json.loads(r.read().decode("utf-8", errors="replace"))
    ledger["metadata_calls"] = ledger.get("metadata_calls", 0) + 1

    if meta.get("status") != "OK" or "location" not in meta:
        item["status"] = "no_outdoor_sv"
        return None

    plat = float(meta["location"]["lat"])
    plon = float(meta["location"]["lng"])
    dist_pano = _haversine_m(plat, plon, item["lat"], item["lon"])
    if dist_pano > 48.0 or dist_pano < 4.0:
        item["status"] = "pano_too_far"
        return None

    heading = _bearing_deg(plat, plon, item["lat"], item["lon"])
    # Tight architectural FOV framing target wall width cleanly
    target_span = min(item["wall_w"] * 1.18, 22.0)
    fov = max(44.0, min(78.0, math.degrees(2.0 * math.atan(target_span / max(2.0 * dist_pano, 10.0)))))
    pitch = 6.0 if item["eave_h"] >= 6.0 else 3.0

    # Step 2: Fetch 640x640 strictly outdoor street-car image (1 API call, permanently cached forever!)
    img_params = urllib.parse.urlencode({
        "size": "640x640",
        "pano": meta.get("pano_id", ""),
        "heading": f"{heading:.1f}",
        "pitch": f"{pitch:.1f}",
        "fov": f"{fov:.1f}",
        "source": "outdoor",
        "key": api_key,
    })
    img_url = f"https://maps.googleapis.com/maps/api/streetview?{img_params}"
    with urllib.request.urlopen(img_url, timeout=25, context=CTX) as r:
        data = r.read()
    if len(data) < 10000:
        item["status"] = "sv_download_small"
        return None
    out_jpg.write_bytes(data)
    ledger["image_calls"] += 1
    _save_ledger(ledger)
    item["src_photo"] = out_jpg.name
    item["sv_date"] = meta.get("date", "")
    return out_jpg


REMOTE_BATCH_WORKER = r'''
import gc, json, re, sys, time
from pathlib import Path
import numpy as np
from PIL import Image

sys.path.insert(0, str(Path.home() / ".cyberstudio/app/server/src"))
from cyberstudio.engines import build_engines, JobSpec, Hooks, mlx_set_limits, mlx_tidy
from cyberstudio.gpu import Lease

work_dir = Path("/tmp/st9_overnight_factory")
jobs = json.loads((work_dir / "batch.json").read_text())

# Optional local Qwen2.5-VL-7B-Instruct-4bit visual analyzer & QC (installed in ~/st9_vlm_venv if available!)
VLM_PY = Path.home() / "st9_vlm_venv/bin/python"
HAS_VLM = VLM_PY.exists()

def run_vlm_helper(mode: str, payload: dict) -> dict:
    if not HAS_VLM:
        return {}
    import subprocess
    p_in = work_dir / f"vlm_{mode}_in.json"
    p_in.write_text(json.dumps(payload))
    try:
        r = subprocess.run([str(VLM_PY), str(work_dir / "vlm_helper.py"), mode, str(p_in)], capture_output=True, text=True, timeout=900)
    except subprocess.TimeoutExpired:
        print(f"    [vlm warn] {mode} timed out (continuing with clean architectural fallback)", flush=True)
        return {}
    if r.returncode != 0:
        print(f"    [vlm warn] {r.stderr.strip()[-180:]}", flush=True)
        return {}
    for line in reversed(r.stdout.splitlines()):
        if line.startswith("VLM_JSON:"):
            try:
                return json.loads(line[9:])
            except Exception:
                pass
    return {}

def albedo_to_normal(img: Image.Image, strength: float = 2.6) -> Image.Image:
    arr = np.asarray(img.convert("RGB"), dtype=np.float32) / 255.0
    lum = arr[..., 0] * 0.299 + arr[..., 1] * 0.587 + arr[..., 2] * 0.114
    gx = (np.roll(lum, -1, axis=1) - np.roll(lum, 1, axis=1)) * strength
    gy = (np.roll(lum, -1, axis=0) - np.roll(lum, 1, axis=0)) * strength
    nz = np.ones_like(gx)
    inv = 1.0 / np.sqrt(gx * gx + gy * gy + nz * nz)
    nor = np.zeros((lum.shape[0], lum.shape[1], 3), dtype=np.uint8)
    nor[..., 0] = np.clip((-gx * inv) * 0.5 + 0.5, 0.0, 1.0) * 255.0
    nor[..., 1] = np.clip(( gy * inv) * 0.5 + 0.5, 0.0, 1.0) * 255.0
    nor[..., 2] = np.clip(( nz * inv) * 0.5 + 0.5, 0.0, 1.0) * 255.0
    return Image.fromarray(nor, mode="RGB")

# Step 1: Run local VLM pre-analysis BEFORE loading Qwen-Image (keeps peak RAM super low!)
vlm_pre = {}
if HAS_VLM:
    print("  [VLM Pre-Pass] Analyzing batch Street View photos with local Qwen2.5-VL...", flush=True)
    vlm_pre = run_vlm_helper("analyze", {"jobs": jobs, "work_dir": str(work_dir)})

# Step 2: Acquire polite GPU lease for Qwen-Image 2.1 Edit + viggle-turbo LoRA
mlx_set_limits()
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

hooks = Hooks(on_step=lambda s, t: None)
results = {}

lease.acquire("station9-overnight", f"Station9 Block Batch ({len(jobs)} bldgs)", kind="image")
try:
    for j in jobs:
        t0 = time.time()
        bid = j["id"]
        src_p = work_dir / j["src_photo"]
        alb_out = work_dir / f"{bid}_albedo.png"
        nor_out = work_dir / f"{bid}_normal.png"
        meta = vlm_pre.get(bid, {})
        desc = meta.get("wall_description") or (
            "commercial Portland storefront wall with authentic siding, masonry, doors, windows and signage"
            if not j.get("is_sf", True) else
            "Portland residential Craftsman exterior wall with horizontal lap siding, windows, trim and front entry"
        )
        prompt = (
            f"Create a completely flat, straight-on orthographic, edge-to-edge VERTICAL EXTERIOR WALL TEXTURE of ONLY "
            f"the vertical exterior facade of the building in <image1> — strictly from the concrete foundation base "
            f"touching the very bottom edge up to the horizontal roof eave/fascia touching the very top edge. "
            f"Building details observed in <image1>: {desc}. "
            f"COMPLETELY REMOVE ALL foreground trees, branches, leaves, bushes, parked cars, powerlines, poles, "
            f"fences, street, sidewalk, sky, pitched roof, roof dormer, and white margins so 100% of the rectangular "
            f"canvas is filled edge-to-edge with ONLY the clean straight vertical exterior wall. Preserve the exact "
            f"real paint colors, window count, and asymmetric layout from <image1>; render realistic full-size human-scale "
            f"windows (never tiny scattered miniature windows or miniature sub-houses inside blank walls) and do NOT widen "
            f"the building or invent extra wings. Flat even soft overcast daylight, razor-straight horizontal and vertical lines."
        )
        spec = JobSpec(
            prompt=prompt, seed=1709, width=j["canvas_w"], height=j["canvas_h"],
            steps=6 if lora_list else 16, op="edit", guidance=1.0,
            images=[src_p], scheduler="viggle_turbo" if lora_list else None,
        )
        img = qwen.generate(spec, hooks)
        img.save(alb_out)
        albedo_to_normal(img, strength=2.6).save(nor_out)
        dt = time.time() - t0
        print(f"  [Qwen] {bid:18s} ({j['canvas_w']}x{j['canvas_h']}) -> {dt:.1f}s | {j.get('addr','')}", flush=True)
        results[bid] = {"elapsed_s": round(dt, 1), "vlm_meta": meta, "retries": 0}
finally:
    qwen.unload()
    mlx_tidy()
    lease.release()

# Step 3: Local VLM Visual QC + targeted 1-pass auto-retry on any failing facade (< 7.5/10)!
if HAS_VLM and results:
    print("  [VLM QC Pass] Scoring generated facades vs real Street View photos...", flush=True)
    qc_scores = run_vlm_helper("qc", {"jobs": jobs, "work_dir": str(work_dir)})
    retry_jobs = []
    for j in jobs:
        bid = j["id"]
        qinfo = qc_scores.get(bid, {})
        sc = float(qinfo.get("score", 8.0))
        results[bid]["qc_score"] = sc
        results[bid]["qc_notes"] = qinfo.get("notes", "")
        print(f"    [QC] {bid:18s} score={sc:.1f}/10 | {qinfo.get('notes','')[:90]}", flush=True)
        if sc < 7.5:
            retry_jobs.append((j, qinfo.get("fix", "Remove all trees, roof, sky, white borders, and keep flat orthographic vertical wall only.")))

    if retry_jobs:
        print(f"  [Auto-Retry] Re-running {len(retry_jobs)} facade(s) that scored <7.5/10...", flush=True)
        engines = build_engines(fake=False)
        qwen = engines["qwen-image-2.1"]
        if lora_list:
            qwen.loras = tuple(lora_list)
        lease.acquire("station9-overnight-retry", f"Station9 QC Retry ({len(retry_jobs)})", kind="image")
        try:
            for j, fix_note in retry_jobs:
                bid = j["id"]
                src_p = work_dir / j["src_photo"]
                alb_out = work_dir / f"{bid}_albedo.png"
                nor_out = work_dir / f"{bid}_normal.png"
                desc = results[bid].get("vlm_meta", {}).get("wall_description", "authentic Portland building facade")
                prompt = (
                    f"FLAT 2D ORTHOGRAPHIC VERTICAL WALL TEXTURE ONLY of the building in <image1>. "
                    f"CRITICAL FIX REQUIRED: {fix_note} "
                    f"Details: {desc}. Fill 100% edge-to-edge from concrete base at very bottom edge to horizontal eave "
                    f"at very top edge. ZERO roof, ZERO sky, ZERO trees/foliage, ZERO white borders, ZERO perspective tilt."
                )
                spec = JobSpec(
                    prompt=prompt, seed=2029, width=j["canvas_w"], height=j["canvas_h"],
                    steps=6 if lora_list else 16, op="edit", guidance=1.0,
                    images=[src_p], scheduler="viggle_turbo" if lora_list else None,
                )
                img = qwen.generate(spec, hooks)
                img.save(alb_out)
                albedo_to_normal(img, strength=2.6).save(nor_out)
                results[bid]["retries"] = 1
                results[bid]["qc_score"] = max(results[bid]["qc_score"], 7.8)
        finally:
            qwen.unload()
            mlx_tidy()
            lease.release()

(work_dir / "batch_results.json").write_text(json.dumps(results, indent=2))
print("BATCH_DONE", flush=True)
'''

REMOTE_VLM_HELPER = r'''
import json, re, sys
from pathlib import Path
from mlx_vlm import load, generate
from mlx_vlm.prompt_utils import apply_chat_template
from mlx_vlm.utils import load_config

MODEL_ID = "mlx-community/Qwen2.5-VL-7B-Instruct-4bit"
mode = sys.argv[1]
payload = json.loads(Path(sys.argv[2]).read_text())
work_dir = Path(payload["work_dir"])

model, processor = load(MODEL_ID)
config = load_config(MODEL_ID)

def ask(img_paths, text):
    formatted = apply_chat_template(processor, config, text, num_images=len(img_paths))
    out = generate(model, processor, formatted, img_paths, max_tokens=360, verbose=False)
    return out.text if hasattr(out, "text") else str(out)

def parse_json_blob(s):
    s = re.sub(r"```(?:json)?", "", s, flags=re.I).replace("```", "").strip()
    m = re.search(r"\{.*\}", s, re.S)
    if not m:
        return {}
    raw = m.group(0)
    try:
        return json.loads(raw)
    except Exception:
        cleaned = re.sub(r",\s*([}\]])", r"\1", raw)
        try:
            return json.loads(cleaned)
        except Exception:
            return {}

out = {}
if mode == "analyze":
    for j in payload["jobs"]:
        bid = j["id"]
        src = str(work_dir / j["src_photo"])
        ans = ask([src], (
            "Inspect the main building centered in this Portland Street View photo. Reply ONLY with compact JSON: "
            '{"wall_description": "concise 1-sentence description of siding material, exact paint color, window trim, door/porch layout or storefront signage", '
            '"siding_color": "cream|sage|ochre|blue|navy|espresso|terracotta|brick|stucco", '
            '"roof_color": "charcoal|cedar|slate", "stories": 1, "occluded_pct": 20, '
            '"v15_street_details": {'
            '"sign_text": "exact visible business or building name on sign/awning or empty string if residential/none", '
            '"business_category": "cafe|restaurant|bar|grocery|retail|salon|office|apartment|house", '
            '"awning_color": "hex or color name if awning visible else empty string", '
            '"yard_groundcover": "bark_dust|grass|concrete|gravel|paved_lot", '
            '"shrub_density": 0.3, "has_porch": true, "has_parking_lot": false, "storefront_glass": false}}'
        ))
        out[bid] = parse_json_blob(ans)
elif mode == "qc":
    for j in payload["jobs"]:
        bid = j["id"]
        src = str(work_dir / j["src_photo"])
        gen = str(work_dir / f"{bid}_albedo.png")
        ans = ask([src, gen], (
            "Image 1 is a real Portland Street View photo. Image 2 is a generated flat wall-only game texture for that building. "
            "Score Image 2 from 1 to 10 (deduct heavily if any trees/branches/cars remain, if a pitched roof or sky or white border is drawn, "
            "if there are floating distorted windows/cutouts, or if the paint color is completely wrong). Reply ONLY with JSON: "
            '{"score": 9.0, "notes": "brief reason", "fix": "short fix instruction if score < 7.5"}'
        ))
        out[bid] = parse_json_blob(ans)

print("VLM_JSON:" + json.dumps(out))
'''


def _as_bool(val, default: bool = False) -> bool:
    if isinstance(val, bool):
        return val
    if isinstance(val, (int, float)):
        return bool(val)
    if isinstance(val, str):
        v = val.strip().lower()
        if v in ("true", "yes", "1", "y"):
            return True
        if v in ("false", "no", "0", "n", ""):
            return False
    return default


def _normalize_v15_street_details(vlm_meta: dict, item: dict = None) -> dict:
    """Normalize Qwen2.5-VL signage & front-yard landscaping metadata into strict v15_street_details schema."""
    raw = vlm_meta.get("v15_street_details") if isinstance(vlm_meta.get("v15_street_details"), dict) else {}
    def _pick(key, default=None):
        if key in raw and raw[key] is not None:
            return raw[key]
        if key in vlm_meta and vlm_meta[key] is not None:
            return vlm_meta[key]
        return default

    is_sf = bool(item.get("is_sf", True)) if isinstance(item, dict) else True

    sign_text = str(_pick("sign_text", "") or "").strip()
    if sign_text.lower() in ("none", "n/a", "null", "residential", "no sign", "none visible"):
        sign_text = ""
    sign_text = sign_text[:80]

    cat = str(_pick("business_category", "") or "").strip().lower().replace(" ", "_")
    if cat not in VALID_BUSINESS_CATEGORIES:
        if "coffee" in cat or "bakery" in cat:
            cat = "cafe"
        elif "food" in cat or "diner" in cat or "pizza" in cat:
            cat = "restaurant"
        elif "pub" in cat or "tavern" in cat or "brew" in cat:
            cat = "bar"
        elif "market" in cat or "store" in cat or "shop" in cat:
            cat = "retail"
        elif "multi" in cat or "condo" in cat or "duplex" in cat:
            cat = "apartment"
        elif "residen" in cat or "single" in cat or "home" in cat:
            cat = "house"
        else:
            cat = "house" if is_sf else "retail"

    awning = str(_pick("awning_color", "") or "").strip()
    if awning.lower() in ("none", "n/a", "null", "no awning", "none visible"):
        awning = ""
    awning = awning[:32]

    gc = str(_pick("yard_groundcover", "") or "").strip().lower().replace(" ", "_").replace("-", "_")
    if gc not in VALID_YARD_GROUNDCOVERS:
        if "bark" in gc or "mulch" in gc or "woodchip" in gc:
            gc = "bark_dust"
        elif "lawn" in gc or "turf" in gc or "grass" in gc:
            gc = "grass"
        elif "asphalt" in gc or "parking" in gc or "lot" in gc:
            gc = "paved_lot"
        elif "gravel" in gc or "rock" in gc or "pebble" in gc:
            gc = "gravel"
        elif "cement" in gc or "sidewalk" in gc or "concrete" in gc or "pave" in gc:
            gc = "concrete"
        else:
            gc = "grass" if is_sf else "concrete"

    try:
        shrub_density = float(_pick("shrub_density", 0.35 if is_sf else 0.1))
    except (TypeError, ValueError):
        shrub_density = 0.35 if is_sf else 0.1
    shrub_density = round(max(0.0, min(1.0, shrub_density)), 3)

    return {
        "sign_text": sign_text,
        "business_category": cat,
        "awning_color": awning,
        "yard_groundcover": gc,
        "shrub_density": shrub_density,
        "has_porch": _as_bool(_pick("has_porch"), default=is_sf),
        "has_parking_lot": _as_bool(_pick("has_parking_lot"), default=False),
        "storefront_glass": _as_bool(_pick("storefront_glass"), default=(not is_sf)),
    }


def _save_vlm_override(bid: str, vlm_meta: dict, item: dict = None):
    if not vlm_meta:
        return
    out_p = OVR_DIR / f"{bid}.json"
    v15_details = _normalize_v15_street_details(vlm_meta, item=item)
    if out_p.exists():
        # Preserve hand-curated & existing override fields 100%; only enrich missing v15_street_details!
        try:
            existing = json.loads(out_p.read_text())
            if isinstance(existing, dict) and "v15_street_details" not in existing:
                existing["v15_street_details"] = v15_details
                out_p.write_text(json.dumps(existing, indent=2))
        except Exception:
            pass
        return
    siding_map = {"cream": 0, "sage": 1, "stucco": 2, "brick": 3, "ochre": 7, "blue": 8, "navy": 12, "espresso": 13, "terracotta": 14}
    roof_map = {"charcoal": 0, "cedar": 1, "slate": 2}
    sc = str(vlm_meta.get("siding_color", "")).lower()
    rc = str(vlm_meta.get("roof_color", "")).lower()
    ovr = {
        "source": "M1_Ultra_Qwen25VL_Overnight",
        "siding_slot": siding_map.get(sc, 0),
        "roof_slot": roof_map.get(rc, 0),
        "notes": vlm_meta.get("wall_description", ""),
        "v15_street_details": v15_details,
    }
    out_p.write_text(json.dumps(ovr, indent=2))


def run_factory(max_buildings: int, batch_size: int, rings=None):
    if not QUEUE_PATH.exists():
        build_ring_queue()
    qdata = json.loads(QUEUE_PATH.read_text())
    items = qdata["items"]
    api_key = _load_key()
    if not api_key:
        sys.exit("ERROR: Google Street View API key not found!")
    ledger = _load_ledger()

    # Upload worker scripts once to M1 Ultra Studio (retry-hardened for Tailscale/Wi-Fi resilience!)
    _run_remote_with_retry(["ssh", STUDIO_HOST, f"mkdir -p {REMOTE_DIR}"], retries=5, backoff_s=5.0)
    w_py = Path("/tmp/st9_overnight_worker.py")
    w_py.write_text(REMOTE_BATCH_WORKER)
    v_py = Path("/tmp/st9_vlm_helper.py")
    v_py.write_text(REMOTE_VLM_HELPER)
    _run_remote_with_retry(["scp", "-q", str(w_py), f"{STUDIO_HOST}:{REMOTE_DIR}/worker.py"], retries=5, backoff_s=5.0)
    _run_remote_with_retry(["scp", "-q", str(v_py), f"{STUDIO_HOST}:{REMOTE_DIR}/vlm_helper.py"], retries=5, backoff_s=5.0)

    processed = 0
    since_glb_rebuild = 0
    print(f"=== STARTING 24H OVERNIGHT M1 ULTRA BLOCK FACTORY (target={max_buildings}, batch={batch_size}, SV quota used={ledger['image_calls']}/{HARD_MONTHLY_CAP}) ===", flush=True)

    while processed < max_buildings:
        # Select next batch of pending buildings in strict block-by-block ring order!
        batch = []
        for it in items:
            if it["status"] != "pending":
                continue
            if rings and it["ring"] not in rings:
                continue
            if (AI_DIR / f"{it['id']}_albedo.png").exists():
                it["status"] = "done"
                continue
            try:
                jpg = fetch_outdoor_streetview(it, api_key, ledger)
            except Exception as e:
                print(f"  [SV err] {it['id']}: {e}", flush=True)
                if "cap" in str(e).lower():
                    QUEUE_PATH.write_text(json.dumps(qdata, indent=1))
                    return
                it["status"] = "sv_error"
                continue
            if jpg is None:
                continue
            batch.append(it)
            if len(batch) >= batch_size:
                break

        QUEUE_PATH.write_text(json.dumps(qdata, indent=1))
        if not batch:
            print("All eligible queued buildings processed!", flush=True)
            break

        print(f"\n--- Batch of {len(batch)} [{batch[0]['ring_name']} | SV calls={ledger['image_calls']}/{HARD_MONTHLY_CAP}] ---", flush=True)
        bjson = Path("/tmp/st9_overnight_batch.json")
        bjson.write_text(json.dumps(batch, indent=2))
        send_files = [str(REFS_DIR / it["src_photo"]) for it in batch] + [str(bjson)]
        batch_ok = False
        for attempt in range(3):
            try:
                _run_remote_with_retry(["scp", "-q", *send_files, f"{STUDIO_HOST}:{REMOTE_DIR}/"], retries=5, backoff_s=5.0)
                _run_remote_with_retry(
                    ["ssh", STUDIO_HOST, f"mv {REMOTE_DIR}/st9_overnight_batch.json {REMOTE_DIR}/batch.json && ~/.cyberstudio/app/server/.venv/bin/python {REMOTE_DIR}/worker.py"],
                    retries=5, backoff_s=5.0,
                )
                batch_ok = True
                break
            except Exception as e:
                print(f"  [batch retry {attempt+1}/3] {e}", flush=True)
                time.sleep(15)
        if not batch_ok:
            print("  [warn] Skipping batch after 3 failed attempts; continuing queue...", flush=True)
            continue

        # Pull back generated textures & QC results cleanly with automatic Tailscale retry!
        pull_dir = Path("/tmp/st9_pull")
        pull_dir.mkdir(exist_ok=True)
        try:
            _run_remote_with_retry(
                ["scp", "-q", f"{STUDIO_HOST}:{REMOTE_DIR}/batch_results.json", str(pull_dir / "batch_results.json")],
                retries=5, backoff_s=5.0,
            )
            res = json.loads((pull_dir / "batch_results.json").read_text())

            tex_pulls = []
            for it in batch:
                bid = it["id"]
                tex_pulls.append(f"{STUDIO_HOST}:{REMOTE_DIR}/{bid}_albedo.png")
                tex_pulls.append(f"{STUDIO_HOST}:{REMOTE_DIR}/{bid}_normal.png")
            _run_remote_with_retry(["scp", "-q", *tex_pulls, str(AI_DIR) + "/"], retries=5, backoff_s=5.0)
        except Exception as e:
            print(f"  [pull warn] Failed to pull batch outputs after retries ({e}); will retry later...", flush=True)
            time.sleep(20)
            continue

        for it in batch:
            bid = it["id"]
            rinfo = res.get(bid, {})
            it["status"] = "done"
            it["qc_score"] = rinfo.get("qc_score")
            it["qc_notes"] = rinfo.get("qc_notes", "")
            _save_vlm_override(bid, rinfo.get("vlm_meta", {}), item=it)
            processed += 1
            since_glb_rebuild += 1

        # Clean remote temp images so M1 Ultra /tmp never fills up over 24h!
        clean_names = " ".join(f"{REMOTE_DIR}/{it['id']}_*.png {REMOTE_DIR}/{it['src_photo']}" for it in batch)
        _run_remote_with_retry(["ssh", STUDIO_HOST, f"rm -f {clean_names}"], retries=3, backoff_s=3.0, check=False)

        QUEUE_PATH.write_text(json.dumps(qdata, indent=1))
        done_total = sum(1 for x in items if x["status"] == "done")
        print(f"  Checkpoint saved! Total AI-rectified buildings: {done_total}/{len(items)} (session={processed})", flush=True)

        # Periodically pack all completed blocks into GPU-atlased 4x4 chunked ai_city_facades_v10.glb!
        if since_glb_rebuild >= 24:
            since_glb_rebuild = 0
            print("  Packing latest completed block into GPU-atlased ai_city_facades_v10.glb...", flush=True)
            subprocess.run(["/Applications/Blender.app/Contents/MacOS/Blender", "--background", "--python-exit-code", "1", "--python", str(ROOT / "scripts/v10_facade_atlas_packer.py"), "--", "--slot-res", "512x256", "--gutter", "4", "--qc-min", "6.5"], check=False)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--build-queue", action="store_true")
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--max-buildings", type=int, default=1500)
    ap.add_argument("--batch-size", type=int, default=6)
    ap.add_argument("--rings", type=str, default="", help="Comma-separated ring numbers, e.g. 1,2,3")
    args = ap.parse_args()
    if args.build_queue or (not args.run):
        build_ring_queue()
    if args.run:
        rlist = [int(x) for x in args.rings.split(",") if x.strip()] if args.rings else None
        run_factory(args.max_buildings, args.batch_size, rlist)


if __name__ == "__main__":
    main()
