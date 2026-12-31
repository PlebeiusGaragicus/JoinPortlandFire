#!/usr/bin/env python3
"""
V4 AAA ASSET DISCOVERY & DOWNLOADER (100% Public-Domain CC0 & Official PortlandMaps GIS!)

1. Official PortlandMaps PBOT GIS:
   - Inspects & downloads PBOT_Sidewalk_Layers (real sidewalks/curbs!),
     PBOT_Assets (exact GPS streetlights & traffic signals!), and Public/Transit (TriMet bus stops!)
2. Poly Haven Official CC0 Public API (api.polyhaven.com):
   - Downloads 4 real 2K HDRI Sky Environments (Daylight, Overcast, Golden Sunset, Twilight/Night)
   - Downloads 12 real 1K/2K PBR Texture Sets (Albedo + Normal_GL + Roughness/ARM!)
   - Searches Poly Haven 3D models (Hydrant, Fire Extinguisher, Trees, Furniture, Streetlamp!)
3. Mint.gg CC0 Open 3D Catalog (raw.githubusercontent.com/mintdotgg/free-3d-models/main/catalog.json):
   - Searches thousands of CC0 .glb assets for highest-triangle-count realistic Cars (Tesla/Toyota/SUV/Sedan/Pickup),
     Fire Engine, City Bus, Realistic Bicycles, Realistic Humans/Firefighters, Realistic Trees, and Lockers!
"""

import json
import ssl
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
AAA_DIR = ROOT / "aaa_assets"
HDRI_DIR = AAA_DIR / "hdri"
TEX_DIR = AAA_DIR / "textures"
MOD_DIR = AAA_DIR / "models"
for d in (AAA_DIR, HDRI_DIR, TEX_DIR, MOD_DIR):
    d.mkdir(parents=True, exist_ok=True)

HEADERS = {"User-Agent": "Station9FMA_TrainingSimulator/4.0 (Portland Fire FMA Familiarization)"}
CTX = ssl.create_default_context()


def http_get_json(url: str, timeout: int = 30):
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=timeout, context=CTX) as r:
        return json.loads(r.read().decode("utf-8", errors="replace"))


def http_download(url: str, dest: Path, timeout: int = 45) -> bool:
    if dest.exists() and dest.stat().st_size > 1024:
        return True
    try:
        req = urllib.request.Request(url, headers=HEADERS)
        with urllib.request.urlopen(req, timeout=timeout, context=CTX) as r:
            data = r.read()
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        return True
    except Exception as e:
        print(f"    [dl err] {dest.name}: {e}", flush=True)
        return False


# =============================================================================
# 1. OFFICIAL PORTLANDMAPS PBOT SIDEWALKS, STREETLIGHTS, SIGNALS & TRIMET STOPS!
# =============================================================================

def fetch_pbot_infrastructure():
    print("\n=== 1. Fetching Official PortlandMaps PBOT Sidewalks, Streetlights, Signals & TriMet Stops ===", flush=True)
    sa = json.loads((DATA_DIR / "study_area.json").read_text())
    st = sa["station"]
    # Focus dense sidewalks/streetlights on 850m core around Station 9 (and full FMA for signals/stops!)
    core_bbox = f"{st['lon']-0.011},{st['lat']-0.008},{st['lon']+0.011},{st['lat']+0.008}"
    fma_bbox = ",".join(str(x) for x in sa["padded_bbox"])
    base = "https://www.portlandmaps.com/arcgis/rest/services/Public"

    # Discover exact sublayer IDs first!
    for svc in ("PBOT_Sidewalk_Layers", "PBOT_Assets", "Transit"):
        try:
            meta = http_get_json(f"{base}/{svc}/MapServer?f=pjson")
            layers = [(l["id"], l["name"]) for l in meta.get("layers", [])]
            print(f"  {svc}: {layers[:25]}", flush=True)
        except Exception as e:
            print(f"  [warn] {svc}: {e}", flush=True)
            continue

        def pull_layer(lid, out_name, bbox_str, max_recs=4000):
            out_p = DATA_DIR / out_name
            if out_p.exists() and out_p.stat().st_size > 2000:
                cnt = len(json.loads(out_p.read_text()).get("features", []))
                print(f"    [cached] {out_name} ({cnt} features)", flush=True)
                return
            all_feats = []
            offset = 0
            while len(all_feats) < max_recs:
                params = urllib.parse.urlencode({
                    "geometry": bbox_str,
                    "geometryType": "esriGeometryEnvelope",
                    "inSR": "4326",
                    "spatialRel": "esriSpatialRelIntersects",
                    "outFields": "*",
                    "outSR": "4326",
                    "returnGeometry": "true",
                    "resultOffset": offset,
                    "resultRecordCount": 1000,
                    "f": "geojson",
                })
                url = f"{base}/{svc}/MapServer/{lid}/query?{params}"
                try:
                    js = http_get_json(url, timeout=40)
                except Exception as e:
                    print(f"    [err] {svc}/{lid}: {e}", flush=True)
                    break
                feats = js.get("features", [])
                if not feats:
                    break
                all_feats.extend(feats)
                if len(feats) < 1000:
                    break
                offset += len(feats)
            out_p.write_text(json.dumps({"type": "FeatureCollection", "features": all_feats}))
            print(f"    Saved {out_name}: {len(all_feats)} official features!", flush=True)

        for lid, lname in layers:
            ln = lname.lower()
            if svc == "PBOT_Sidewalk_Layers":
                if "sidewalk" in ln and "ramp" not in ln and "hazard" not in ln and "gap" not in ln:
                    pull_layer(lid, "pbot_sidewalks.geojson", core_bbox, 4000)
                elif "curb" in ln and "ramp" in ln:
                    pull_layer(lid, "pbot_curb_ramps.geojson", core_bbox, 2000)
            elif svc == "PBOT_Assets":
                if "street" in ln and "light" in ln and "pole" not in ln:
                    pull_layer(lid, "pbot_streetlights.geojson", fma_bbox, 4000)
                elif "light" in ln and "pole" in ln and not (DATA_DIR / "pbot_streetlights.geojson").exists():
                    pull_layer(lid, "pbot_streetlights.geojson", fma_bbox, 4000)
                elif "traffic" in ln and "signal" in ln and "pole" not in ln:
                    pull_layer(lid, "pbot_signals.geojson", fma_bbox, 1000)
                elif "crosswalk" in ln or "marked" in ln:
                    pull_layer(lid, "pbot_crosswalks.geojson", core_bbox, 1000)
            elif svc == "Transit":
                if "stop" in ln:
                    pull_layer(lid, "trimet_stops.geojson", fma_bbox, 1000)


# =============================================================================
# 2. POLY HAVEN CC0 4K HDRI SKIES + 2K PBR TEXTURES + PHOTOREALISTIC 3D PROPS!
# =============================================================================

def _pick_polyhaven_asset(catalog: dict, keywords: list, avoid: list = ()):
    best_id, best_score = None, -1
    for aid, info in catalog.items():
        hay = (aid + " " + info.get("name", "") + " " + " ".join(info.get("tags", [])) + " " + " ".join(info.get("categories", []))).lower()
        if any(a in hay for a in avoid):
            continue
        score = sum(3 if kw in aid.lower() else (2 if kw in hay else 0) for kw in keywords)
        if score > best_score:
            best_score = score
            best_id = aid
    return best_id if best_score > 0 else None


def fetch_polyhaven_pack():
    print("\n=== 2. Downloading Poly Haven CC0 HDRI Skies, 1K/2K PBR Texture Sets & 3D Models ===", flush=True)

    # A. 4 Real HDRI Skies (Daylight, Overcast PNW, Golden Sunset, Blue-Hour Twilight/Night!)
    hdris = http_get_json("https://api.polyhaven.com/assets?t=hdris")
    hdri_wants = {
        "sky_daylight.hdr":  (["clear", "sunny", "sky", "blue", "outdoor", "noon"], ["night", "indoor", "studio", "sunset", "overcast"]),
        "sky_overcast.hdr":  (["overcast", "cloudy", "grey", "outdoor", "sky"], ["night", "indoor", "studio", "sunset"]),
        "sky_sunset.hdr":    (["sunset", "golden", "evening", "outdoor", "sky"], ["night", "indoor", "studio"]),
        "sky_twilight.hdr":  (["night", "twilight", "dusk", "moon", "outdoor", "street"], ["indoor", "studio", "day"]),
    }
    for fname, (kws, avoid) in hdri_wants.items():
        aid = _pick_polyhaven_asset(hdris, kws, avoid)
        if not aid:
            continue
        files = http_get_json(f"https://api.polyhaven.com/files/{aid}")
        hdr_node = files.get("hdri", {}).get("2k", {}).get("hdr") or files.get("hdri", {}).get("1k", {}).get("hdr")
        if hdr_node and hdr_node.get("url"):
            ok = http_download(hdr_node["url"], HDRI_DIR / fname)
            print(f"  HDRI {fname} <- {aid} ({'OK' if ok else 'FAIL'})", flush=True)

    # B. 12 Real PBR Texture Sets (Albedo + Normal_GL + Roughness!)
    texs = http_get_json("https://api.polyhaven.com/assets?t=textures")
    tex_wants = {
        "brick_red":      (["red", "brick", "wall"], ["moss", "damaged", "cobble", "floor"]),
        "asphalt_road":   (["asphalt", "road", "tarmac"], ["snow", "mud"]),
        "concrete_walk":  (["concrete", "pavement", "sidewalk", "floor"], ["damaged", "moss", "tiles"]),
        "metal_ribbed":   (["corrugated", "metal", "sheet", "steel"], ["rust", "wood"]),
        "wood_siding":    (["wood", "planks", "siding", "painted", "cladding"], ["bark", "floor", "log"]),
        "roof_shingles":  (["roof", "shingles", "slate", "tiles"], ["brick", "wood"]),
        "oak_floor":      (["wood", "floor", "oak", "parquet", "planks"], ["damaged", "bark"]),
        "metal_plate":    (["metal", "plate", "steel", "brushed", "iron"], ["rust", "corrugated"]),
        "leather_dark":   (["leather", "dark", "black", "brown"], ["red", "white"]),
        "tree_bark":      (["bark", "pine", "tree", "trunk"], ["moss", "snow"]),
        "grass_pnw":      (["grass", "lawn", "green"], ["dry", "dead", "snow"]),
        "plaster_wall":   (["plaster", "stucco", "wall", "painted"], ["brick", "damaged"]),
    }
    manifest_tex = {}
    for key, (kws, avoid) in tex_wants.items():
        aid = _pick_polyhaven_asset(texs, kws, avoid)
        if not aid:
            print(f"  [miss] texture {key}", flush=True)
            continue
        files = http_get_json(f"https://api.polyhaven.com/files/{aid}")
        tdir = TEX_DIR / key
        tdir.mkdir(parents=True, exist_ok=True)
        got = {}
        for mkey, out_fn in (("Diffuse", "albedo.jpg"), ("nor_gl", "normal.jpg"), ("Rough", "roughness.jpg"), ("AO", "ao.jpg")):
            node = files.get(mkey, {}).get("1k", {})
            item = node.get("jpg") or node.get("png")
            if item and item.get("url"):
                ext = ".png" if "png" in item["url"].lower() else ".jpg"
                dest = tdir / (out_fn.replace(".jpg", ext))
                if http_download(item["url"], dest):
                    got[mkey] = str(dest)
        manifest_tex[key] = {"asset_id": aid, "files": got}
        print(f"  PBR {key:14s} <- {aid:28s} ({list(got.keys())})", flush=True)

    # C. Discover & Download Real CC0 3D Models from Poly Haven (Hydrant, Fire Extinguisher, Street Lamp, Trees, Furniture!)
    models = http_get_json("https://api.polyhaven.com/assets?t=models")
    ph_model_hits = {}
    for aid, info in models.items():
        hay = (aid + " " + info.get("name", "") + " " + " ".join(info.get("tags", [])) + " " + " ".join(info.get("categories", []))).lower()
        for bucket, kws in (
            ("hydrant", ["hydrant"]),
            ("extinguisher", ["extinguisher"]),
            ("tree", ["tree", "pine", "fir", "spruce", "maple", "oak", "sapling", "jacaranda"]),
            ("streetlamp", ["street", "lamp", "lantern", "bollard"]),
            ("sofa", ["sofa", "couch"]),
            ("chair", ["office_chair", "dining_chair", "armchair"]),
            ("cabinet", ["cabinet", "locker", "shelf", "rack", "tool"]),
        ):
            if any(kw in hay for kw in kws):
                ph_model_hits.setdefault(bucket, []).append((aid, info.get("name", aid)))
    print("  Poly Haven 3D Model Candidates:", {k: v[:6] for k, v in ph_model_hits.items()}, flush=True)
    (AAA_DIR / "polyhaven_manifest.json").write_text(json.dumps({"textures": manifest_tex, "model_candidates": ph_model_hits}, indent=2))


# =============================================================================
# 3. MINT.GG CC0 PUBLIC-DOMAIN GLB CATALOG DISCOVERY (CARS, BUS, FIRETRUCK, TREES, BIKES, HUMANS!)
# =============================================================================

def discover_mint_cc0_models():
    print("\n=== 3. Querying Mint.gg CC0 Public-Domain 3D Model Catalog (Cars, Bus, Fire Engine, Bikes, Trees, Humans, Lockers) ===", flush=True)
    url = "https://raw.githubusercontent.com/mintdotgg/free-3d-models/main/catalog.json"
    try:
        cat = http_get_json(url, timeout=45)
    except Exception as e:
        print(f"  [warn] Mint catalog fetch failed: {e}", flush=True)
        return

    items = cat if isinstance(cat, list) else (cat.get("models") or cat.get("items") or list(cat.values()))
    print(f"  Loaded {len(items)} CC0 models from Mint catalog!", flush=True)
    if items and isinstance(items[0], dict):
        print(f"  Sample schema keys: {list(items[0].keys())}", flush=True)

    queries = {
        "cars_tesla_toyota": ["tesla", "toyota", "subaru", "civic", "camry", "prius", "sedan", "suv", "pickup", "truck", "van", "hatchback", "crossover", "car"],
        "fire_engine":       ["fire truck", "firetruck", "fire engine", "fire_truck", "pumper", "ladder truck"],
        "city_bus":          ["city bus", "transit bus", "public bus", "bus"],
        "bicycles":          ["bicycle", "bike", "road bike", "mountain bike"],
        "trees_realistic":   ["pine tree", "fir tree", "spruce", "oak tree", "maple tree", "douglas", "cypress", "birch", "tree"],
        "humans_firefighter":["firefighter", "fireman", "human", "pedestrian", "person", "man", "woman", "civilian", "character"],
        "lockers_gear":      ["locker", "helmet", "fire extinguisher", "hydrant", "street light", "street lamp", "traffic light"],
    }
    results = {}
    for bucket, kws in queries.items():
        matches = []
        for it in items:
            if not isinstance(it, dict): continue
            title = str(it.get("title") or it.get("name") or it.get("id") or "")
            cat_s = str(it.get("category") or "")
            tags_s = " ".join(str(t) for t in (it.get("tags") or [])) if isinstance(it.get("tags"), list) else str(it.get("tags") or "")
            hay = f"{title} {cat_s} {tags_s}".lower()
            if any(kw in hay for kw in kws):
                # Prefer higher polygon/file-size realistic models over ultra-blocky low-poly!
                tris = int(it.get("triangles") or it.get("triangleCount") or it.get("polyCount") or it.get("fileSize") or 0)
                glb = it.get("glbUrl") or it.get("glb") or it.get("modelUrl") or it.get("downloadUrl") or ""
                if glb:
                    matches.append({"title": title, "category": cat_s, "tris": tris, "glb": glb, "url": it.get("url", "")})
        matches.sort(key=lambda x: x["tris"], reverse=True)
        results[bucket] = matches[:20]
        print(f"  Mint [{bucket:18s}]: {len(matches)} matches -> top 5: {[(m['title'], m['tris']) for m in matches[:5]]}", flush=True)

    (AAA_DIR / "mint_candidates.json").write_text(json.dumps(results, indent=2))


def main():
    t0 = time.time()
    fetch_pbot_infrastructure()
    fetch_polyhaven_pack()
    discover_mint_cc0_models()
    print(f"\n=== AAA Asset Discovery & PBR Pack Download Finished in {time.time()-t0:.1f}s ===", flush=True)


if __name__ == "__main__":
    main()
