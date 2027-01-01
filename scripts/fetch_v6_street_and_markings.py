#!/usr/bin/env python3
"""
V6 OFFICIAL PORTLANDMAPS PBOT ROAD MARKINGS, CURBS, BIKEWAYS, SIGNS & PAVEMENT FETCHER
Queries public City of Portland ArcGIS REST services (PBOT_Assets, PBOT_Planning, Transportation)
and caches official GeoJSON layers inside data/ for 1:1 Portland driving-simulator accuracy!
"""

import json
import ssl
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
HEADERS = {"User-Agent": "Station9FMA_TrainingSimulator/6.0 (Portland Fire FMA Familiarization)"}
CTX = ssl.create_default_context()


def http_get_json(url: str, timeout: int = 35):
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=timeout, context=CTX) as r:
        return json.loads(r.read().decode("utf-8", errors="replace"))


def pull_layer(svc: str, lid: int, out_name: str, bbox_str: str, max_recs: int = 6000, force: bool = False):
    out_p = DATA_DIR / out_name
    if (not force) and out_p.exists() and out_p.stat().st_size > 1500:
        cnt = len(json.loads(out_p.read_text()).get("features", []))
        print(f"  [cached] {out_name:30s} ({cnt} features)", flush=True)
        return cnt
    base = f"https://www.portlandmaps.com/arcgis/rest/services/Public/{svc}/MapServer/{lid}/query"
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
        try:
            js = http_get_json(f"{base}?{params}", timeout=40)
        except Exception as e:
            print(f"  [err] {svc}/{lid} ({out_name}): {e}", flush=True)
            break
        feats = js.get("features", [])
        if not feats:
            break
        all_feats.extend(feats)
        if len(feats) < 1000:
            break
        offset += len(feats)
    out_p.write_text(json.dumps({"type": "FeatureCollection", "features": all_feats}))
    print(f"  Saved {out_name:30s} <- {svc}/{lid}: {len(all_feats)} official PBOT features!", flush=True)
    return len(all_feats)


def main():
    sa = json.loads((DATA_DIR / "study_area.json").read_text())
    st = sa["station"]
    # Dense 950m core around Station 9 (Chavez Blvd, Hawthorne, Belmont, Stark, Division!)
    core_bbox = f"{st['lon']-0.0125},{st['lat']-0.0088},{st['lon']+0.0125},{st['lat']+0.0088}"
    fma_bbox = ",".join(str(x) for x in sa["padded_bbox"])
    base = "https://www.portlandmaps.com/arcgis/rest/services/Public"

    print("=== 1. Discovering ALL Official PortlandMaps PBOT Road Markings, Curbs, Bikeways & Signs ===", flush=True)
    discovered = {}
    for svc in ("PBOT_Assets", "Transportation", "PBOT_Planning", "PBOT_Sidewalk_Layers"):
        try:
            meta = http_get_json(f"{base}/{svc}/MapServer?f=pjson")
            layers = [(l["id"], l["name"], l.get("subLayerIds")) for l in meta.get("layers", [])]
            discovered[svc] = [(i, nm) for i, nm, subs in layers if not subs]
            print(f"\n[{svc}] ({len(discovered[svc])} queryable leaf layers):", flush=True)
            for i, nm in discovered[svc]:
                print(f"    {i:3d}: {nm}", flush=True)
        except Exception as e:
            print(f"  [warn] {svc}: {e}", flush=True)

    (DATA_DIR / "pbot_layers_catalog.json").write_text(json.dumps(discovered, indent=2))

    # Auto-match & pull the highest-value driving simulator layers across the FULL 4km x 4km FMA 09!
    import sys
    force_fma = "--expand-fma" in sys.argv
    wanted = [
        ("PBOT_Assets",          ["line marking", "pavement line", "striping", "line_marking"], "pbot_line_markings.geojson", fma_bbox, 28000),
        ("PBOT_Assets",          ["word", "symbol", "pavement mark"],                           "pbot_symbols.geojson",       fma_bbox, 14000),
        ("PBOT_Assets",          ["crosswalk"],                                                 "pbot_crosswalks.geojson",    fma_bbox,  9000),
        ("PBOT_Assets",          ["curb"],                                                      "pbot_curbs.geojson",         core_bbox, 6000),
        ("PBOT_Assets",          ["sign"],                                                      "pbot_signs.geojson",         fma_bbox, 14000),
        ("PBOT_Sidewalk_Layers", ["curb"],                                                      "pbot_curbs_sw.geojson",      core_bbox, 6000),
        ("Transportation",       ["bicycle", "bike"],                                           "pbot_bikeways.geojson",      fma_bbox,  4000),
        ("PBOT_Planning",        ["bicycle", "bike"],                                           "pbot_bikeways_plan.geojson", fma_bbox,  4000),
        ("PBOT_Planning",        ["crosswalk", "crossing"],                                     "pbot_crossings.geojson",     fma_bbox,  6000),
    ]
    print("\n=== 2. Downloading Matched Official PBOT Layers ===", flush=True)
    pulled_files = set()
    for svc, kws, out_name, bbox, limit in wanted:
        if out_name in pulled_files:
            continue
        for lid, lname in discovered.get(svc, []):
            ln = lname.lower()
            if "ramp" in ln or "hazard" in ln or "gap" in ln or "planned" in ln or "recommended" in ln or "pole" in ln:
                continue
            if any(kw in ln for kw in kws):
                do_force = force_fma and (bbox == fma_bbox) and out_name in ("pbot_line_markings.geojson", "pbot_symbols.geojson", "pbot_crosswalks.geojson", "pbot_signs.geojson", "pbot_crossings.geojson")
                cnt = pull_layer(svc, lid, out_name, bbox, limit, force=do_force)
                if cnt > 0:
                    pulled_files.add(out_name)
                    break


if __name__ == "__main__":
    main()
