#!/usr/bin/env python3
"""Pull TRUE City of Portland sidewalk polygons (PBOT_Assets/145 — NOT the text annotation sublayer!)."""
import json, ssl, urllib.parse, urllib.request
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
HEADERS = {"User-Agent": "Station9FMA_TrainingSimulator/7.0"}
CTX = ssl.create_default_context()

def main():
    sa = json.loads((DATA_DIR / "study_area.json").read_text())
    st = sa["station"]
    # Cover Station 9 core + Laurelhurst Park!
    bbox = f"{st['lon']-0.015},{st['lat']-0.010},{st['lon']+0.015},{st['lat']+0.015}"
    base = "https://www.portlandmaps.com/arcgis/rest/services/Public/PBOT_Assets/MapServer/145/query"
    all_f, off = [], 0
    while len(all_f) < 6000:
        params = urllib.parse.urlencode({
            "geometry": bbox, "geometryType": "esriGeometryEnvelope", "inSR": "4326",
            "spatialRel": "esriSpatialRelIntersects", "outFields": "OBJECTID,SidewalkType,Material,Width",
            "outSR": "4326", "returnGeometry": "true", "resultOffset": off, "resultRecordCount": 1000, "f": "geojson",
        })
        req = urllib.request.Request(f"{base}?{params}", headers=HEADERS)
        with urllib.request.urlopen(req, timeout=30, context=CTX) as r:
            feats = json.loads(r.read().decode("utf-8", errors="replace")).get("features", [])
        if not feats: break
        all_f.extend(feats)
        if len(feats) < 1000: break
        off += len(feats)
    out_p = DATA_DIR / "pbot_sidewalks_real.geojson"
    out_p.write_text(json.dumps({"type": "FeatureCollection", "features": all_f}))
    print(f"Saved {out_p.name}: {len(all_f)} REAL PortlandMaps PBOT sidewalk features!", flush=True)
    if all_f:
        print("  geom:", all_f[0]["geometry"]["type"], "props:", all_f[0]["properties"], flush=True)

if __name__ == "__main__":
    main()
