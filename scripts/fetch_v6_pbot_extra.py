#!/usr/bin/env python3
"""Pull remaining high-value exact PortlandMaps PBOT 1:1 streetscape & road-marking layers."""
import json, ssl, urllib.parse, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
HEADERS = {"User-Agent": "Station9FMA_TrainingSimulator/6.0"}
CTX = ssl.create_default_context()

def pull(svc, lid, fname, bbox, limit=5000):
    out_p = DATA_DIR / fname
    if out_p.exists() and out_p.stat().st_size > 500:
        cnt = len(json.loads(out_p.read_text()).get("features", []))
        print(f"  [cached] {fname:32s} ({cnt})", flush=True)
        return
    base = f"https://www.portlandmaps.com/arcgis/rest/services/Public/{svc}/MapServer/{lid}/query"
    all_f, off = [], 0
    while len(all_f) < limit:
        params = urllib.parse.urlencode({
            "geometry": bbox, "geometryType": "esriGeometryEnvelope", "inSR": "4326",
            "spatialRel": "esriSpatialRelIntersects", "outFields": "*", "outSR": "4326",
            "returnGeometry": "true", "resultOffset": off, "resultRecordCount": 1000, "f": "geojson",
        })
        try:
            req = urllib.request.Request(f"{base}?{params}", headers=HEADERS)
            with urllib.request.urlopen(req, timeout=25, context=CTX) as r:
                feats = json.loads(r.read().decode("utf-8", errors="replace")).get("features", [])
        except Exception as e:
            print(f"  [err] {svc}/{lid} ({fname}): {e}", flush=True)
            break
        if not feats: break
        all_f.extend(feats)
        if len(feats) < 1000: break
        off += len(feats)
    out_p.write_text(json.dumps({"type": "FeatureCollection", "features": all_f}))
    print(f"  Saved {fname:32s} <- {svc}/{lid}: {len(all_f)} official features!", flush=True)

def main():
    sa = json.loads((DATA_DIR / "study_area.json").read_text())
    st = sa["station"]
    core_bbox = f"{st['lon']-0.0125},{st['lat']-0.0088},{st['lon']+0.0125},{st['lat']+0.0088}"
    fma_bbox = ",".join(str(x) for x in sa["padded_bbox"])
    targets = [
        ("PBOT_Assets",    193, "pbot_words.geojson",            core_bbox, 3000),
        ("PBOT_Assets",    197, "pbot_area_markings.geojson",    core_bbox, 3000),
        ("PBOT_Assets",    121, "pbot_street_furniture.geojson", core_bbox, 3000),
        ("PBOT_Assets",    142, "pbot_landscaping.geojson",      core_bbox, 3000),
        ("PBOT_Assets",    143, "pbot_islands.geojson",          core_bbox, 2000),
        ("PBOT_Assets",    144, "pbot_corners.geojson",          core_bbox, 3000),
        ("PBOT_Assets",    101, "pbot_warning_signs.geojson",    core_bbox, 2000),
        ("PBOT_Assets",    102, "pbot_pedbike_signs.geojson",    core_bbox, 2000),
        ("PBOT_Assets",    104, "pbot_guide_signs.geojson",      core_bbox, 2000),
        ("Transportation",  74, "pbot_existing_bikeways.geojson", fma_bbox, 4000),
        ("Transportation",  65, "pbot_lines_fma.geojson",        core_bbox, 6000),
        ("Transportation",  67, "pbot_areas_fma.geojson",        core_bbox, 3000),
    ]
    for svc, lid, fn, bb, lim in targets:
        pull(svc, lid, fn, bb, lim)

if __name__ == "__main__":
    main()
