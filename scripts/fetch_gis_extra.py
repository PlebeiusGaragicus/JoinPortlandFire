#!/usr/bin/env python3
"""
Download expanded City of Portland Fire Operations GIS layers,
Urban Forestry real street/park/heritage trees, official Station 9 &
Historic Belmont Firehouse exterior reference photos, and aerial tiles.
"""

import json
import re
import ssl
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
REF_DIR = DATA_DIR / "reference_photos"
REF_DIR.mkdir(parents=True, exist_ok=True)

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) Station9FMA-3DModeler/2.0",
    "Accept": "application/json, text/html, */*",
}
SSL_CTX = ssl.create_default_context()


def http_get(url: str, timeout: int = 45, binary: bool = False):
    req = urllib.request.Request(url, headers=HEADERS)
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=timeout, context=SSL_CTX) as resp:
                raw = resp.read()
                ctype = resp.headers.get("Content-Type", "")
                if binary:
                    return raw, ctype
                return raw.decode("utf-8", errors="replace"), ctype
        except Exception as e:
            if attempt == 2:
                raise
            print(f"  [retry {attempt+1}] {url[:90]} -> {e}", flush=True)
            time.sleep(1.5 * (attempt + 1))


def http_post(url: str, data: dict, timeout: int = 60):
    encoded = urllib.parse.urlencode(data).encode("utf-8")
    req = urllib.request.Request(url, data=encoded, headers=HEADERS, method="POST")
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=timeout, context=SSL_CTX) as resp:
                return resp.read().decode("utf-8", errors="replace")
        except Exception as e:
            if attempt == 2:
                raise
            print(f"  [post retry {attempt+1}] {url[:90]} -> {e}", flush=True)
            time.sleep(1.5 * (attempt + 1))


def esri_to_geojson(esri: dict):
    out = []
    for f in esri.get("features", []):
        props = f.get("attributes", {})
        g = f.get("geometry")
        geom = None
        if g:
            if "x" in g and "y" in g:
                geom = {"type": "Point", "coordinates": [g["x"], g["y"]]}
            elif "rings" in g:
                geom = {"type": "Polygon", "coordinates": g["rings"]}
            elif "paths" in g:
                paths = g["paths"]
                geom = {"type": "LineString", "coordinates": paths[0]} if len(paths) == 1 else {"type": "MultiLineString", "coordinates": paths}
        out.append({"type": "Feature", "properties": props, "geometry": geom})
    return out


def arcgis_query_bbox(layer_url: str, bbox: list, out_fields="*", max_records=30000):
    env = json.dumps({
        "xmin": bbox[0], "ymin": bbox[1], "xmax": bbox[2], "ymax": bbox[3],
        "spatialReference": {"wkid": 4326}
    })
    features = []
    offset = 0
    page = 1000
    use_geojson = True
    while len(features) < max_records:
        p = {
            "geometry": env,
            "geometryType": "esriGeometryEnvelope",
            "inSR": "4326",
            "spatialRel": "esriSpatialRelIntersects",
            "outFields": out_fields,
            "outSR": "4326",
            "resultOffset": str(offset),
            "resultRecordCount": str(page),
            "f": "geojson" if use_geojson else "json",
        }
        raw = http_post(f"{layer_url.rstrip('/')}/query", p, timeout=60)
        data = json.loads(raw)
        if "error" in data:
            if use_geojson:
                use_geojson = False
                continue
            raise RuntimeError(f"ArcGIS error on {layer_url}: {data['error']}")
        batch = data.get("features", []) if use_geojson else esri_to_geojson(data)
        if not batch:
            break
        features.extend(batch)
        if len(features) % 5000 == 0 or len(batch) < page:
            print(f"    {len(features)} features...", flush=True)
        exceeded = data.get("exceededTransferLimit", False)
        if not exceeded and len(batch) < page:
            break
        offset += len(batch)
    return {"type": "FeatureCollection", "features": features}


def fetch_station_photos():
    print("\n=== 1. Fetch Official Station 9 & Historic Belmont Firehouse Photos ===", flush=True)
    pages = [
        ("station9", "https://www.portland.gov/fire-and-rescue/station-9"),
        ("belmont_firehouse", "https://www.portland.gov/fire/historic-belmont-firehouse"),
    ]
    for tag, url in pages:
        try:
            html, _ = http_get(url, timeout=30)
            # Extract image URLs from og:image and img tags
            imgs = []
            for m in re.finditer(r'(?:property="og:image"\s+content="|src=")([^"]+\.(?:jpg|jpeg|png|webp)[^"]*)', html, re.I):
                u = m.group(1)
                if u.startswith("/"):
                    u = "https://www.portland.gov" + u
                elif not u.startswith("http"):
                    continue
                if any(skip in u.lower() for skip in ("logo", "icon", "favicon", "seal", "avatar")):
                    continue
                if u not in imgs:
                    imgs.append(u)
            print(f"  {tag}: found {len(imgs)} candidate photos", flush=True)
            saved = 0
            for idx_i, iu in enumerate(imgs[:4]):
                try:
                    raw, ctype = http_get(iu, timeout=30, binary=True)
                    if len(raw) < 12000:
                        continue
                    ext = ".png" if "png" in ctype.lower() or iu.lower().endswith(".png") else ".jpg"
                    if "webp" in ctype.lower() or ".webp" in iu.lower():
                        ext = ".webp"
                    outp = REF_DIR / f"{tag}_{idx_i+1}{ext}"
                    outp.write_bytes(raw)
                    print(f"    Saved {outp.name} ({len(raw)} bytes) <- {iu[:100]}", flush=True)
                    saved += 1
                    if saved >= 2:
                        break
                except Exception as e:
                    print(f"    skip img {iu[:80]}: {e}", flush=True)
        except Exception as e:
            print(f"  Failed page {url}: {e}", flush=True)


def fetch_fire_ops_and_civic(bbox: list):
    print("\n=== 2. Fetch Expanded Portland Fire Ops, Fire Blocks, Schools, BEECN, Neighborhoods ===", flush=True)
    base = "https://www.portlandmaps.com/arcgis/rest/services/Public"
    layers = [
        ("fire_blocks.geojson", f"{base}/Public_Safety_Boundaries/MapServer/8", "*", 2000),
        ("fire_fdcs.geojson", f"{base}/Fire_MDT_Data_Monitor/MapServer/3", "*", 3000),
        ("fire_locked_gates.geojson", f"{base}/Fire_MDT_Data_Monitor/MapServer/4", "*", 1000),
        ("traffic_calming_pts.geojson", f"{base}/Fire_MDT_Data_Monitor/MapServer/6", "*", 3000),
        ("traffic_calming_islands.geojson", f"{base}/Fire_MDT_Data_Monitor/MapServer/7", "*", 3000),
        ("traffic_calming_circles.geojson", f"{base}/Fire_MDT_Data_Monitor/MapServer/9", "*", 1000),
        ("schools.geojson", f"{base}/Public_Safety_Places/MapServer/3", "*", 500),
        ("hospitals.geojson", f"{base}/Public_Safety_Places/MapServer/2", "*", 200),
        ("beecn_sites.geojson", f"{base}/PBEM_CommunityDisaster_Resources/MapServer/0", "*", 200),
        ("net_staging.geojson", f"{base}/PBEM_CommunityDisaster_Resources/MapServer/1", "*", 200),
        ("neighborhoods.geojson", f"{base}/BDS_Boundary/MapServer/6", "*", 200),
        ("historic_districts.geojson", f"{base}/BDS_Boundary/MapServer/21", "*", 200),
    ]
    for fname, url, fields, limit in layers:
        try:
            print(f"  Querying {fname} <- {url.split('/Public/')[1]}", flush=True)
            fc = arcgis_query_bbox(url, bbox, out_fields=fields, max_records=limit)
            (DATA_DIR / fname).write_text(json.dumps(fc))
            print(f"    Saved {fname}: {len(fc['features'])} features", flush=True)
        except Exception as e:
            print(f"    FAILED {fname}: {e}", flush=True)


def fetch_urban_forest_trees(fma_bbox: list):
    print("\n=== 3. Fetch Official Portland Urban Forestry Trees (Heritage, Park, Street) ===", flush=True)
    base = "https://www.portlandmaps.com/arcgis/rest/services/Public/Parks_UF_Tree_Layers/MapServer"
    # First check field names so we only pull minimal fields (fast & compact!)
    for fname, lid, limit in [
        ("trees_heritage.geojson", 15, 500),
        ("trees_park.geojson", 14, 12000),
        ("trees_street.geojson", 13, 30000),
    ]:
        url = f"{base}/{lid}"
        try:
            meta_txt, _ = http_get(f"{url}?f=json", timeout=20)
            meta = json.loads(meta_txt)
            fnames = [f["name"] for f in meta.get("fields", [])]
            keep = [f for f in fnames if any(k in f.lower() for k in ("dbh", "diam", "height", "size", "func", "type", "species", "common", "genus", "family", "condition", "park"))]
            out_fields = ",".join(keep[:8]) if keep else "*"
            print(f"  Querying {fname} (layer {lid}, fields={out_fields})...", flush=True)
            fc = arcgis_query_bbox(url, fma_bbox, out_fields=out_fields, max_records=limit)
            (DATA_DIR / fname).write_text(json.dumps(fc))
            print(f"    Saved {fname}: {len(fc['features'])} trees", flush=True)
        except Exception as e:
            print(f"    FAILED {fname}: {e}", flush=True)


def fetch_landmark_aerials(padded_bbox: list):
    print("\n=== 4. Fetch Landmark Close-Up Aerials & FMA 09 Ortho ===", flush=True)
    # 1. Historic Belmont Firehouse (900 SE 35th Ave: ~45.5165, -122.6285)
    # 2. Mt. Tabor Reservoirs 5 & 6 (~45.5117, -122.5965)
    ep_2024 = "https://www.portlandmaps.com/arcgis/rest/services/Public/Aerial_Photos_Summer_2024/MapServer/export"
    ep_esri = "https://services.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/export"

    # Historic Belmont Firehouse close-up
    bf_bbox = [-122.6290, 45.5160, -122.6278, 45.5170]
    try:
        q = urllib.parse.urlencode({
            "bbox": ",".join(map(str, bf_bbox)), "bboxSR": "4326", "imageSR": "4326",
            "size": "800,800", "format": "png", "f": "image"
        })
        raw, _ = http_get(f"{ep_2024}?{q}", timeout=30, binary=True)
        if len(raw) > 20000:
            (REF_DIR / "aerial_belmont_firehouse.png").write_bytes(raw)
            print(f"  Saved aerial_belmont_firehouse.png ({len(raw)} bytes)", flush=True)
    except Exception as e:
        print(f"  Belmont aerial failed: {e}", flush=True)

    # Full FMA 09 ESRI World Imagery ortho (for optional ground-drape material!)
    try:
        q = urllib.parse.urlencode({
            "bbox": ",".join(map(str, padded_bbox)), "bboxSR": "4326", "imageSR": "4326",
            "size": "2048,2048", "format": "jpg", "f": "image"
        })
        raw, _ = http_get(f"{ep_esri}?{q}", timeout=60, binary=True)
        if len(raw) > 50000:
            (DATA_DIR / "aerial_fma9_esri.jpg").write_bytes(raw)
            print(f"  Saved aerial_fma9_esri.jpg ({len(raw)} bytes)", flush=True)
    except Exception as e:
        print(f"  ESRI FMA 09 ortho failed: {e}", flush=True)


def main():
    sa = json.loads((DATA_DIR / "study_area.json").read_text())
    fma_bbox = sa["fma_bbox"]
    padded_bbox = sa["padded_bbox"]

    fetch_station_photos()
    fetch_fire_ops_and_civic(padded_bbox)
    fetch_urban_forest_trees(fma_bbox)
    fetch_landmark_aerials(padded_bbox)
    print("\n=== DONE FETCHING EXPANDED GIS & REFERENCE DATA ===", flush=True)


if __name__ == "__main__":
    main()
