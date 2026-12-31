#!/usr/bin/env python3
"""
Pull additional official City of Portland public GIS layers specifically valuable
for Firefighter FMA Familiarization & Training Simulation:
  - Pressurized Water Mains (Utilities_Water/8) -> main pipe diameters feeding hydrants!
  - Blocked Streets & Traffic Calming lines (Fire_MDT_Data_Monitor/5, 8)
  - Target Hazards: Gas Stations, Long-Term Care Facilities, Hazardous Substance Sites,
    Seismic Bridge Vulnerability (PBEM_CommunityDisaster_Resources / Hazards)
  - High-resolution 3x3 PortlandMaps Summer 2024 aerial orthophoto tiles around Station 9
    for photorealistic ground detailing under 3D buildings & streets.
"""

import json
import ssl
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
TILES_DIR = DATA_DIR / "ortho_tiles"
TILES_DIR.mkdir(parents=True, exist_ok=True)

HEADERS = {"User-Agent": "Station9FMA-TrainingSim/3.0", "Accept": "application/json, */*"}
SSL_CTX = ssl.create_default_context()


def http_get(url, timeout=45, binary=False):
    req = urllib.request.Request(url, headers=HEADERS)
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=timeout, context=SSL_CTX) as resp:
                raw = resp.read()
                return raw if binary else raw.decode("utf-8", errors="replace")
        except Exception as e:
            if attempt == 2:
                raise
            time.sleep(1.5 * (attempt + 1))


def http_post(url, data, timeout=60):
    encoded = urllib.parse.urlencode(data).encode("utf-8")
    req = urllib.request.Request(url, data=encoded, headers=HEADERS, method="POST")
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=timeout, context=SSL_CTX) as resp:
                return resp.read().decode("utf-8", errors="replace")
        except Exception as e:
            if attempt == 2:
                raise
            time.sleep(1.5 * (attempt + 1))


def esri_to_geojson(esri):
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


def arcgis_query_bbox(layer_url, bbox, out_fields="*", max_records=15000):
    env = json.dumps({"xmin": bbox[0], "ymin": bbox[1], "xmax": bbox[2], "ymax": bbox[3], "spatialReference": {"wkid": 4326}})
    features = []
    offset = 0
    page = 1000
    use_geojson = True
    while len(features) < max_records:
        p = {
            "geometry": env, "geometryType": "esriGeometryEnvelope", "inSR": "4326",
            "spatialRel": "esriSpatialRelIntersects", "outFields": out_fields, "outSR": "4326",
            "resultOffset": str(offset), "resultRecordCount": str(page),
            "f": "geojson" if use_geojson else "json",
        }
        data = json.loads(http_post(f"{layer_url.rstrip('/')}/query", p, timeout=60))
        if "error" in data:
            if use_geojson:
                use_geojson = False
                continue
            raise RuntimeError(str(data["error"]))
        batch = data.get("features", []) if use_geojson else esri_to_geojson(data)
        if not batch:
            break
        features.extend(batch)
        if not data.get("exceededTransferLimit", False) and len(batch) < page:
            break
        offset += len(batch)
    return {"type": "FeatureCollection", "features": features}


def main():
    sa = json.loads((DATA_DIR / "study_area.json").read_text())
    fma_bbox = sa["fma_bbox"]
    padded_bbox = sa["padded_bbox"]
    st = sa["station"]
    base = "https://www.portlandmaps.com/arcgis/rest/services/Public"

    print("=== 1. Pull Water Mains & Target Hazards from PortlandMaps ===", flush=True)
    layers = [
        ("water_mains.geojson", f"{base}/Utilities_Water/MapServer/8", fma_bbox, 12000),
        ("blocked_streets.geojson", f"{base}/Fire_MDT_Data_Monitor/MapServer/5", padded_bbox, 500),
        ("traffic_calming_lines.geojson", f"{base}/Fire_MDT_Data_Monitor/MapServer/8", padded_bbox, 3000),
        ("gas_stations.geojson", f"{base}/PBEM_CommunityDisaster_Resources/MapServer/6", padded_bbox, 200),
        ("long_term_care.geojson", f"{base}/PBEM_CommunityDisaster_Resources/MapServer/9", padded_bbox, 200),
        ("hazmat_sites.geojson", f"{base}/PBEM_CommunityDisaster_Hazards/MapServer/0", padded_bbox, 200),
        ("seismic_bridges.geojson", f"{base}/PBEM_CommunityDisaster_Hazards/MapServer/1", padded_bbox, 200),
    ]
    for fname, url, bb, lim in layers:
        try:
            print(f"  Querying {fname}...", flush=True)
            fc = arcgis_query_bbox(url, bb, max_records=lim)
            (DATA_DIR / fname).write_text(json.dumps(fc))
            print(f"    Saved {fname}: {len(fc['features'])} features", flush=True)
            if fc["features"]:
                print(f"    sample: {dict(list(fc['features'][0]['properties'].items())[:6])}", flush=True)
        except Exception as e:
            print(f"    Skip {fname}: {e}", flush=True)

    print("\n=== 2. Pull High-Res Summer 2024 Ortho around Station 9 (400m x 400m core) ===", flush=True)
    # 200m half-span around Station 9 -> ~0.00256 deg lon, ~0.00180 deg lat (2000x2000px = 20cm/pixel!)
    ep = f"{base}/Aerial_Photos_Summer_2024/MapServer/export"
    core_bb = [st["lon"] - 0.00256, st["lat"] - 0.00180, st["lon"] + 0.00256, st["lat"] + 0.00180]
    try:
        q = urllib.parse.urlencode({
            "bbox": ",".join(map(str, core_bb)), "bboxSR": "4326", "imageSR": "4326",
            "size": "2048,2048", "format": "jpg", "f": "image",
        })
        raw = http_get(f"{ep}?{q}", timeout=60, binary=True)
        if len(raw) > 50000:
            (TILES_DIR / "ortho_station9_400m.jpg").write_bytes(raw)
            (TILES_DIR / "ortho_station9_400m_meta.json").write_text(json.dumps({"bbox": core_bb, "bytes": len(raw)}, indent=2))
            print(f"  Saved ortho_station9_400m.jpg ({len(raw)} bytes)", flush=True)
    except Exception as e:
        print(f"  Ortho core failed: {e}", flush=True)

    print("\n=== DONE PULLING TRAINING GIS LAYERS ===", flush=True)


if __name__ == "__main__":
    main()
