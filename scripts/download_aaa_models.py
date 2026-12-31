#!/usr/bin/env python3
"""
Download curated 100% CC0 Public-Domain Realistic 20K-tri PBR .GLB Models
from Mint.gg Catalog + Poly Haven API into /Users/anon/Documents/Station9FMA/aaa_assets/models/!
Also saves preview thumbnails into aaa_assets/previews/ for visual inspection!
"""

import json
import ssl
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
AAA_DIR = ROOT / "aaa_assets"
MOD_DIR = AAA_DIR / "models"
PREV_DIR = AAA_DIR / "previews"
MOD_DIR.mkdir(parents=True, exist_ok=True)
PREV_DIR.mkdir(parents=True, exist_ok=True)

HEADERS = {"User-Agent": "Station9FMA_TrainingSimulator/4.0"}
CTX = ssl.create_default_context()

SELECTED_SLUGS = {
    # Emergency Apparatus & Fire Gear
    "fire_truck_hero":       "red-fire-truck",
    "heavy_rescue_truck":    "heavy-rescue-fire-truck",
    "ambulance_box":         "box-ambulance-truck",
    "firefighter_male":      "firefighter-character",
    "firefighter_female":    "female-firefighter",
    "firefighter_turnout":   "firefighter-uniform",
    "firefighter_helmet":    "firefighter-helmet",
    "fire_extinguisher":     "fire-extinguisher",
    "fire_hydrant":          "red-fire-hydrant",
    "locker_metal":          "metal-school-locker",

    # Portland Transit Buses (we will skin with real TriMet livery!)
    "bus_city_transit":      "city-transit-bus",
    "bus_electric_city":     "electric-city-bus",

    # Real Modern Traffic Cars (Tesla/EV, Toyota SUV/Hatchback/Tacoma, Sedan, Van!)
    "car_tesla_ev_suv":      "silver-electric-suv",
    "car_white_coupe_suv":   "white-coupe-suv",
    "car_black_sedan":       "black-sedan-car",
    "car_green_crossover":   "green-compact-crossover-suv",
    "car_teal_hatchback":    "teal-compact-hatchback",
    "car_pickup_tacoma":     "compact-pickup-truck",
    "car_delivery_van":      "electric-delivery-van",

    # Realistic Bicycles & Cyclist
    "cyclist_woman":         "woman-riding-a-bicycle",
    "bicycle_commuter":      "city-commuter-bicycle",
    "bicycle_mountain":      "red-mountain-bike",

    # Realistic Portland Pedestrian NPCs
    "npc_man_jeans":         "man-in-jeans",
    "npc_man_beanie":        "man-in-beanie-hat",
    "npc_woman_puffer":      "woman-in-puffer-jacket",
    "npc_woman_sweater":     "woman-in-sweater",

    # Realistic Pacific Northwest Trees (for MultiMeshInstance3D GPU instancing!)
    "tree_douglas_fir":      "fir-tree",
    "tree_tall_pine":        "tall-green-pine-tree",
    "tree_sugar_maple":      "sugar-maple-tree",
    "tree_green_oak":        "large-green-oak-tree",

    # Street Furniture (placed at real PBOT GPS coordinates!)
    "streetlight_led":       "modern-led-street-light",
    "traffic_signal_3":      "three-lamp-traffic-light",
    "bus_stop_shelter":      "bus-stop-shelter",
    "stop_sign":             "red-octagonal-stop-sign",
    "bench_park":            "wooden-park-bench",
    "gym_bench_press":       "flat-bench-press",
}


def download(url: str, dest: Path, timeout: int = 45) -> bool:
    if dest.exists() and dest.stat().st_size > 2048:
        return True
    try:
        req = urllib.request.Request(url, headers=HEADERS)
        with urllib.request.urlopen(req, timeout=timeout, context=CTX) as r:
            data = r.read()
        dest.write_bytes(data)
        return True
    except Exception as e:
        print(f"  [err] {dest.name}: {e}", flush=True)
        return False


def main():
    t0 = time.time()
    cat = json.load(open(AAA_DIR / "mint_catalog_full.json"))
    by_slug = {x["slug"]: x for x in cat if isinstance(x, dict) and "slug" in x}

    manifest = {}
    ok_cnt = 0
    for key, slug in SELECTED_SLUGS.items():
        it = by_slug.get(slug)
        if not it:
            print(f"  [missing slug] {key} -> {slug}", flush=True)
            continue
        glb_url = it.get("glbUrl", "")
        img_url = it.get("frontImageUrl") or it.get("imageUrl") or ""
        out_glb = MOD_DIR / f"{key}.glb"
        ok = download(glb_url, out_glb)
        if img_url:
            ext = ".webp" if ".webp" in img_url else (".png" if ".png" in img_url else ".jpg")
            download(img_url, PREV_DIR / f"{key}{ext}")
        if ok:
            ok_cnt += 1
            sz_mb = out_glb.stat().st_size / 1e6
            manifest[key] = {
                "slug": slug,
                "name": it.get("name"),
                "tris": it.get("triangles"),
                "dim": it.get("dimensionsMeters"),
                "glb": str(out_glb),
                "size_mb": round(sz_mb, 2),
            }
            print(f"  OK {key:22s} <- {slug:30s} ({sz_mb:.2f} MB, {it.get('triangles')} tris)", flush=True)

    (AAA_DIR / "models_manifest.json").write_text(json.dumps(manifest, indent=2))
    print(f"\nDownloaded {ok_cnt}/{len(SELECTED_SLUGS)} realistic CC0 .glb models in {time.time()-t0:.1f}s!", flush=True)


if __name__ == "__main__":
    main()
