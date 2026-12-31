#!/usr/bin/env python3
"""
Discover and download official City of Portland GIS, USGS 3DEP DEM,
PortlandMaps aerial imagery, and OpenStreetMap data for:
  Portland Fire Station 9 (1706 SE Cesar E Chavez Blvd, Portland, OR 97214)
  and its surrounding Fire Management Area (FMA 9).

Uses only Python standard library for zero external dependency issues.
"""

import json
import math
import os
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)

HEADERS = {
    "User-Agent": "Station9FMA-3DModeler/1.0 (Portland Fire Station 9 3D GIS Project)",
    "Accept": "application/json, */*",
}

SSL_CTX = ssl.create_default_context()


def http_get(url: str, timeout: int = 45, binary: bool = False):
    req = urllib.request.Request(url, headers=HEADERS)
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=timeout, context=SSL_CTX) as resp:
                raw = resp.read()
                if binary:
                    return raw, resp.headers.get("Content-Type", "")
                return raw.decode("utf-8", errors="replace"), resp.headers.get("Content-Type", "")
        except Exception as e:
            if attempt == 2:
                raise
            print(f"  [retry {attempt+1}] {url[:100]} -> {e}", flush=True)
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
            print(f"  [post retry {attempt+1}] {url[:100]} -> {e}", flush=True)
            time.sleep(2.0 * (attempt + 1))


def get_json(url: str, timeout: int = 45):
    txt, _ = http_get(url, timeout=timeout, binary=False)
    return json.loads(txt)


def point_in_ring(lon: float, lat: float, ring: list) -> bool:
    inside = False
    n = len(ring)
    if n < 3:
        return False
    j = n - 1
    for i in range(n):
        xi, yi = ring[i][0], ring[i][1]
        xj, yj = ring[j][0], ring[j][1]
        if ((yi > lat) != (yj > lat)) and (
            lon < (xj - xi) * (lat - yi) / ((yj - yi) + 1e-18) + xi
        ):
            inside = not inside
        j = i
    return inside


def point_in_geom(lon: float, lat: float, geom: dict) -> bool:
    if not geom:
        return False
    gtype = geom.get("type")
    coords = geom.get("coordinates", [])
    if gtype == "Polygon":
        if not coords:
            return False
        if not point_in_ring(lon, lat, coords[0]):
            return False
        for hole in coords[1:]:
            if point_in_ring(lon, lat, hole):
                return False
        return True
    elif gtype == "MultiPolygon":
        for poly in coords:
            if poly and point_in_ring(lon, lat, poly[0]):
                in_hole = any(point_in_ring(lon, lat, h) for h in poly[1:])
                if not in_hole:
                    return True
    return False


def geom_bbox(geom: dict):
    xs, ys = [], []

    def walk(c):
        if isinstance(c, (list, tuple)) and len(c) >= 2 and isinstance(c[0], (int, float)):
            xs.append(c[0])
            ys.append(c[1])
        elif isinstance(c, (list, tuple)):
            for item in c:
                walk(item)

    walk(geom.get("coordinates", []))
    if not xs:
        return None
    return [min(xs), min(ys), max(xs), max(ys)]


def arcgis_query_all(layer_url: str, params: dict, max_records: int = 25000):
    """Query an ArcGIS MapServer/FeatureServer layer with automatic pagination."""
    features = []
    offset = 0
    page_size = 1000
    base_params = dict(params)
    base_params.setdefault("outFields", "*")
    base_params.setdefault("outSR", "4326")
    base_params.setdefault("f", "geojson")

    # First try GeoJSON; if server rejects f=geojson, fall back to f=json
    use_geojson = True
    while len(features) < max_records:
        p = dict(base_params)
        p["resultOffset"] = str(offset)
        p["resultRecordCount"] = str(page_size)
        if not use_geojson:
            p["f"] = "json"
        url = f"{layer_url.rstrip('/')}/query"
        raw = http_post(url, p, timeout=60)
        data = json.loads(raw)
        if "error" in data:
            if use_geojson:
                print(f"  f=geojson failed ({data['error'].get('message')}), retrying f=json", flush=True)
                use_geojson = False
                continue
            raise RuntimeError(f"ArcGIS error: {data['error']}")
        if use_geojson:
            batch = data.get("features", [])
        else:
            batch = esri_json_to_geojson_features(data)

        if not batch:
            break
        features.extend(batch)
        print(f"  fetched {len(features)} features (batch={len(batch)})...", flush=True)

        exceeded = data.get("exceededTransferLimit", False)
        if not exceeded and len(batch) < page_size:
            break
        if len(batch) == 0:
            break
        offset += len(batch)
        # Safety if server ignores resultOffset and repeats identical batch
        if offset > 0 and len(batch) < page_size and not exceeded:
            break

    return {"type": "FeatureCollection", "features": features}


def esri_json_to_geojson_features(esri: dict):
    gtype = esri.get("geometryType", "")
    out = []
    for f in esri.get("features", []):
        props = f.get("attributes", {})
        g = f.get("geometry")
        geom = None
        if g:
            if "x" in g and "y" in g:
                geom = {"type": "Point", "coordinates": [g["x"], g["y"]]}
            elif "rings" in g:
                rings = g["rings"]
                if len(rings) == 1:
                    geom = {"type": "Polygon", "coordinates": rings}
                else:
                    geom = {"type": "Polygon", "coordinates": rings}
            elif "paths" in g:
                paths = g["paths"]
                if len(paths) == 1:
                    geom = {"type": "LineString", "coordinates": paths[0]}
                else:
                    geom = {"type": "MultiLineString", "coordinates": paths}
        out.append({"type": "Feature", "properties": props, "geometry": geom})
    return out


def step1_geocode_station9():
    print("\n=== STEP 1: Geocode Portland Fire Station 9 ===", flush=True)
    # Try PortlandMaps / ArcGIS World Geocoder / Nominatim
    station = {
        "address": "1706 SE Cesar E Chavez Blvd, Portland, OR 97214",
        "lon": -122.62265,
        "lat": 45.51055,
        "source": "fallback",
    }
    try:
        q = urllib.parse.urlencode({
            "SingleLine": "1706 SE Cesar E Chavez Blvd, Portland, OR 97214",
            "f": "json",
            "outFields": "*",
            "maxLocations": "3",
        })
        url = f"https://geocode.arcgis.com/arcgis/rest/services/World/GeocodeServer/findAddressCandidates?{q}"
        res = get_json(url)
        cands = res.get("candidates", [])
        if cands:
            best = cands[0]
            station["lon"] = best["location"]["x"]
            station["lat"] = best["location"]["y"]
            station["score"] = best.get("score")
            station["matched_address"] = best.get("address")
            station["source"] = "arcgis_world_geocoder"
            print(f"  ArcGIS geocode: {station['matched_address']} -> ({station['lat']:.6f}, {station['lon']:.6f})", flush=True)
    except Exception as e:
        print(f"  ArcGIS geocode failed: {e}", flush=True)

    if station["source"] == "fallback":
        try:
            q = urllib.parse.urlencode({
                "q": "1706 SE Cesar E Chavez Blvd, Portland, OR 97214",
                "format": "json",
                "limit": "3",
            })
            res = get_json(f"https://nominatim.openstreetmap.org/search?{q}")
            if res:
                station["lat"] = float(res[0]["lat"])
                station["lon"] = float(res[0]["lon"])
                station["matched_address"] = res[0].get("display_name")
                station["source"] = "nominatim"
                print(f"  Nominatim geocode: ({station['lat']:.6f}, {station['lon']:.6f})", flush=True)
        except Exception as e:
            print(f"  Nominatim geocode failed: {e}", flush=True)

    (DATA_DIR / "station9_location.json").write_text(json.dumps(station, indent=2))
    return station


def step2_discover_portlandmaps():
    print("\n=== STEP 2: Discover PortlandMaps & ArcGIS Online Services ===", flush=True)
    catalog = {"portlandmaps_folders": {}, "inspected_services": {}, "agol_search": {}}

    base = "https://www.portlandmaps.com/arcgis/rest/services"
    try:
        root = get_json(f"{base}?f=json")
        folders = root.get("folders", [])
        catalog["root_folders"] = folders
        catalog["root_services"] = root.get("services", [])
        print(f"  Root folders: {folders}", flush=True)
    except Exception as e:
        print(f"  Failed reading PortlandMaps root: {e}", flush=True)
        folders = ["Public"]

    for folder in folders:
        if folder.lower() not in ("public", "cop_opendata", "basemaps") and "open" not in folder.lower() and "fire" not in folder.lower():
            continue
        try:
            finfo = get_json(f"{base}/{folder}?f=json")
            catalog["portlandmaps_folders"][folder] = finfo.get("services", [])
            print(f"  Folder {folder}: {len(finfo.get('services', []))} services", flush=True)
        except Exception as e:
            print(f"  Failed folder {folder}: {e}", flush=True)

    # Identify interesting services to inspect layers
    keywords = [
        "fire", "safety", "fma", "building", "cop_opendata", "elevation",
        "aerial_photos", "street", "park", "pbem", "basemap_color", "bds",
        "hydrant", "water", "contour"
    ]
    candidates = []
    for folder, svcs in catalog["portlandmaps_folders"].items():
        for s in svcs:
            name = s.get("name", "")
            stype = s.get("type", "")
            lname = name.lower()
            if stype in ("MapServer", "FeatureServer", "ImageServer"):
                if any(k in lname for k in keywords):
                    candidates.append((name, stype))

    # Prioritize aerials: keep only the newest few aerial services
    aerials = sorted([c for c in candidates if "aerial_photos" in c[0].lower()], reverse=True)
    non_aerials = [c for c in candidates if "aerial_photos" not in c[0].lower()]
    # Pick top 6 most recent aerial services
    selected = non_aerials + aerials[:8]
    print(f"  Selected {len(selected)} candidate PortlandMaps services to inspect (plus {len(aerials)} total aerials)", flush=True)
    catalog["all_aerial_services"] = [a[0] for a in aerials]

    for name, stype in selected:
        url = f"{base}/{name}/{stype}"
        try:
            info = get_json(f"{url}?f=json", timeout=20)
            layers = [{"id": l.get("id"), "name": l.get("name")} for l in info.get("layers", [])]
            catalog["inspected_services"][f"{name}/{stype}"] = {
                "url": url,
                "serviceDescription": info.get("serviceDescription", "")[:200],
                "layers": layers,
            }
            if layers:
                layer_names = ", ".join(f"{l['id']}:{l['name']}" for l in layers[:10])
                if len(layers) > 10:
                    layer_names += f" ... (+{len(layers)-10} more)"
                print(f"    {name}/{stype}: [{layer_names}]", flush=True)
        except Exception as e:
            print(f"    [skip] {name}/{stype}: {e}", flush=True)

    # Also search ArcGIS Online for City of Portland Fire Management Areas & Buildings
    for label, query in [
        ("fma", 'title:"Fire Management" Portland'),
        ("fma_pdx", 'FIRE_MANAGEMENT_AREAS Portland'),
        ("buildings_pdx", 'title:"Buildings" "Portland" type:"Feature Service"'),
    ]:
        try:
            q = urllib.parse.urlencode({"q": query, "num": "10", "f": "json"})
            res = get_json(f"https://www.arcgis.com/sharing/rest/search?{q}", timeout=20)
            items = [
                {
                    "title": it.get("title"),
                    "type": it.get("type"),
                    "owner": it.get("owner"),
                    "url": it.get("url"),
                }
                for it in res.get("results", [])
                if it.get("url")
            ]
            catalog["agol_search"][label] = items
            print(f"  AGOL search '{label}': {len(items)} items with URL", flush=True)
            for it in items[:5]:
                print(f"    - {it['title']} ({it['owner']}): {it['url']}", flush=True)
        except Exception as e:
            print(f"  AGOL search '{label}' failed: {e}", flush=True)

    (DATA_DIR / "gis_catalog.json").write_text(json.dumps(catalog, indent=2))
    return catalog


def find_layer_urls(catalog: dict, name_substrings: list, service_hint: str = ""):
    matches = []
    for svc_key, sdata in catalog.get("inspected_services", {}).items():
        if service_hint and service_hint.lower() not in svc_key.lower():
            continue
        for l in sdata.get("layers", []):
            lname = (l.get("name") or "").lower()
            if any(sub.lower() in lname for sub in name_substrings):
                matches.append((f"{sdata['url']}/{l['id']}", svc_key, l.get("name")))
    return matches


def step3_fetch_fma(catalog: dict, station: dict):
    print("\n=== STEP 3: Fetch Fire Management Area 9 (FMA 9) ===", flush=True)
    fma_candidates = find_layer_urls(
        catalog,
        ["fire management", "fma", "fire_management", "management area", "station area", "fire district", "fire response"],
    )

    # Also inspect AGOL items
    for label in ("fma", "fma_pdx"):
        for it in catalog.get("agol_search", {}).get(label, []):
            url = it.get("url", "")
            if not url:
                continue
            if url.rstrip("/").endswith(("FeatureServer", "MapServer")):
                try:
                    info = get_json(f"{url}?f=json", timeout=20)
                    for l in info.get("layers", []):
                        fma_candidates.append((f"{url.rstrip('/')}/{l['id']}", f"AGOL:{it['title']}", l.get("name")))
                except Exception:
                    pass
            elif "/FeatureServer/" in url or "/MapServer/" in url:
                fma_candidates.append((url, f"AGOL:{it['title']}", it.get("title")))

    print(f"  Found {len(fma_candidates)} FMA candidate layers:", flush=True)
    for c in fma_candidates:
        print(f"    {c}", flush=True)

    fma_all = None
    fma9_feature = None
    used_source = None

    for url, svc, lname in fma_candidates:
        try:
            print(f"  Trying FMA layer: {url} ({lname})", flush=True)
            fc = arcgis_query_all(url, {"where": "1=1"}, max_records=500)
            feats = fc.get("features", [])
            if not feats:
                continue
            # Check if polygons and contains station 9
            poly_feats = [f for f in feats if f.get("geometry") and f["geometry"].get("type") in ("Polygon", "MultiPolygon")]
            if not poly_feats:
                print(f"    Skipping (not polygons: {len(feats)} features)", flush=True)
                continue
            # Test point in polygon
            hit = None
            for f in poly_feats:
                if point_in_geom(station["lon"], station["lat"], f["geometry"]):
                    hit = f
                    break
            if hit:
                print(f"  MATCH! Point-in-polygon hit in {lname}: props={hit['properties']}", flush=True)
                fma_all = {"type": "FeatureCollection", "features": poly_feats}
                fma9_feature = hit
                used_source = {"url": url, "service": svc, "layer_name": lname}
                break
            else:
                print(f"    Loaded {len(poly_feats)} polygons, sample props={poly_feats[0]['properties']}", flush=True)
        except Exception as e:
            print(f"    Failed: {e}", flush=True)

    if fma9_feature is None:
        print("  WARNING: No direct FMA polygon layer found yet; trying spatial query on all Fire_Integration_Layers...", flush=True)
        for svc_key, sdata in catalog.get("inspected_services", {}).items():
            if "fire" not in svc_key.lower() and "safety" not in svc_key.lower():
                continue
            for l in sdata.get("layers", []):
                url = f"{sdata['url']}/{l['id']}"
                try:
                    pt_geom = json.dumps({"x": station["lon"], "y": station["lat"], "spatialReference": {"wkid": 4326}})
                    fc = arcgis_query_all(url, {
                        "geometry": pt_geom,
                        "geometryType": "esriGeometryPoint",
                        "inSR": "4326",
                        "spatialRel": "esriSpatialRelIntersects",
                    }, max_records=20)
                    feats = [f for f in fc.get("features", []) if f.get("geometry") and f["geometry"].get("type") in ("Polygon", "MultiPolygon")]
                    if feats:
                        props_str = json.dumps(feats[0].get("properties", {})).lower()
                        print(f"    Spatial hit in {svc_key}/{l['id']} ({l['name']}): {props_str[:200]}", flush=True)
                        if any(k in props_str or k in l["name"].lower() for k in ("fma", "09", "9", "station", "management")):
                            # Pull whole layer too
                            full_fc = arcgis_query_all(url, {"where": "1=1"}, max_records=500)
                            fma_all = full_fc
                            fma9_feature = feats[0]
                            used_source = {"url": url, "service": svc_key, "layer_name": l["name"]}
                            break
                except Exception:
                    pass
            if fma9_feature:
                break

    if fma9_feature:
        (DATA_DIR / "fma_all.geojson").write_text(json.dumps(fma_all))
        (DATA_DIR / "fma9.geojson").write_text(json.dumps({
            "type": "FeatureCollection",
            "source": used_source,
            "features": [fma9_feature],
        }, indent=2))
        bbox = geom_bbox(fma9_feature["geometry"])
        print(f"  Saved FMA 9! BBox: {bbox}", flush=True)
        return fma9_feature, bbox, used_source
    else:
        print("  ERROR: Could not find FMA 9 polygon automatically.", flush=True)
        return None, None, None


def step4_fetch_fire_assets(catalog: dict, bbox: list):
    print("\n=== STEP 4: Fetch Fire Stations & Fire Hydrants ===", flush=True)
    results = {}
    env = json.dumps({
        "xmin": bbox[0], "ymin": bbox[1], "xmax": bbox[2], "ymax": bbox[3],
        "spatialReference": {"wkid": 4326}
    })

    # Fire Stations
    st_layers = find_layer_urls(catalog, ["fire station", "fire_station", "stations"])
    for url, svc, lname in st_layers:
        if "police" in lname.lower() or "transit" in lname.lower() or "pump" in lname.lower() or "weather" in lname.lower() or "rail" in lname.lower():
            continue
        try:
            fc = arcgis_query_all(url, {"where": "1=1"}, max_records=200)
            if fc["features"]:
                (DATA_DIR / "fire_stations.geojson").write_text(json.dumps(fc))
                print(f"  Saved {len(fc['features'])} fire stations from {svc}/{lname}", flush=True)
                results["fire_stations"] = {"count": len(fc["features"]), "url": url}
                break
        except Exception as e:
            print(f"  Fire stations failed on {url}: {e}", flush=True)

    # Fire Hydrants
    hyd_layers = find_layer_urls(catalog, ["hydrant"])
    for url, svc, lname in hyd_layers:
        try:
            fc = arcgis_query_all(url, {
                "geometry": env,
                "geometryType": "esriGeometryEnvelope",
                "inSR": "4326",
                "spatialRel": "esriSpatialRelIntersects",
            }, max_records=5000)
            if fc["features"]:
                (DATA_DIR / "hydrants.geojson").write_text(json.dumps(fc))
                print(f"  Saved {len(fc['features'])} fire hydrants from {svc}/{lname}", flush=True)
                results["hydrants"] = {"count": len(fc["features"]), "url": url}
                break
        except Exception as e:
            print(f"  Hydrants failed on {url}: {e}", flush=True)

    return results


def step5_fetch_buildings(catalog: dict, bbox: list, station: dict):
    print("\n=== STEP 5: Fetch Portland LiDAR 3D Building Footprints ===", flush=True)
    # Candidate building layers, prioritizing OpenData Property / Buildings with height fields
    bldg_layers = find_layer_urls(catalog, ["building"])
    # Also add AGOL building services
    for it in catalog.get("agol_search", {}).get("buildings_pdx", []):
        u = it.get("url", "")
        if u and ("FeatureServer" in u or "MapServer" in u):
            if u.rstrip("/").endswith(("FeatureServer", "MapServer")):
                bldg_layers.append((f"{u.rstrip('/')}/0", f"AGOL:{it['title']}", it["title"]))
            else:
                bldg_layers.append((u, f"AGOL:{it['title']}", it["title"]))

    # Rank candidates: prefer layers having AVG_HEIGHT / MAX_HEIGHT / ROOF_ELEV / SURF_ELEV
    ranked = []
    for url, svc, lname in bldg_layers:
        if any(bad in lname.lower() for bad in ("demolish", "permit", "height", "assessment", "historic", "label", "inspection", "point")):
            continue
        try:
            meta = get_json(f"{url}?f=json", timeout=15)
            if meta.get("geometryType") != "esriGeometryPolygon":
                continue
            fields = {f["name"].upper() for f in meta.get("fields", [])}
            score = 0
            for good in ("MAX_HEIGHT", "AVG_HEIGHT", "ROOF_ELEV", "SURF_ELEV", "BLDG_USE", "NUM_STORY", "BLDG_ID", "BLDG_ADDR", "HEIGHT"):
                if good in fields:
                    score += 10
            if "cop_opendata_property" in svc.lower():
                score += 15
            if "basemap_color_buildings" in svc.lower():
                score += 5
            ranked.append((score, url, svc, lname, sorted(fields)))
            print(f"  Building layer candidate (score={score}): {svc} / {lname} -> fields={len(fields)}", flush=True)
        except Exception as e:
            print(f"  [skip] {url}: {e}", flush=True)

    ranked.sort(key=lambda x: -x[0])
    if not ranked:
        print("  ERROR: No polygon building layers found!", flush=True)
        return None

    env = json.dumps({
        "xmin": bbox[0], "ymin": bbox[1], "xmax": bbox[2], "ymax": bbox[3],
        "spatialReference": {"wkid": 4326}
    })

    for score, url, svc, lname, fields in ranked:
        try:
            print(f"  Querying buildings from {url} (score={score})...", flush=True)
            # First test Station 9 exact building footprint
            st_env = json.dumps({
                "xmin": station["lon"] - 0.0008, "ymin": station["lat"] - 0.0006,
                "xmax": station["lon"] + 0.0008, "ymax": station["lat"] + 0.0006,
                "spatialReference": {"wkid": 4326}
            })
            st_fc = arcgis_query_all(url, {
                "geometry": st_env,
                "geometryType": "esriGeometryEnvelope",
                "inSR": "4326",
                "spatialRel": "esriSpatialRelIntersects",
            }, max_records=100)
            if not st_fc["features"]:
                print(f"    No buildings near Station 9 in {url}, trying next...", flush=True)
                continue
            print(f"    Found {len(st_fc['features'])} nearby buildings; sample props: {st_fc['features'][0]['properties']}", flush=True)
            (DATA_DIR / "station9_nearby_buildings.geojson").write_text(json.dumps(st_fc, indent=2))

            # Now query ALL buildings in the FMA 9 expanded bbox
            fc = arcgis_query_all(url, {
                "geometry": env,
                "geometryType": "esriGeometryEnvelope",
                "inSR": "4326",
                "spatialRel": "esriSpatialRelIntersects",
            }, max_records=35000)
            if fc["features"]:
                (DATA_DIR / "buildings.geojson").write_text(json.dumps(fc))
                print(f"  SUCCESS: Saved {len(fc['features'])} buildings from {svc}/{lname}!", flush=True)
                return {"url": url, "count": len(fc["features"]), "fields": fields}
        except Exception as e:
            print(f"  Failed querying {url}: {e}", flush=True)

    return None


def step6_fetch_dem(bbox: list, station: dict):
    print("\n=== STEP 6: Fetch USGS 3DEP Bare-Earth LiDAR DEM ===", flush=True)
    base_url = "https://elevation.nationalmap.gov/arcgis/rest/services/3DEPElevation/ImageServer/exportImage"

    # 1) Full FMA 9 DEM (512x512 float32 GeoTIFF)
    w, h = 512, 512
    params = urllib.parse.urlencode({
        "bbox": f"{bbox[0]},{bbox[1]},{bbox[2]},{bbox[3]}",
        "bboxSR": "4326",
        "imageSR": "4326",
        "size": f"{w},{h}",
        "format": "tiff",
        "pixelType": "F32",
        "interpolation": "RSP_BilinearInterpolation",
        "f": "image",
    })
    raw, ctype = http_get(f"{base_url}?{params}", timeout=60, binary=True)
    (DATA_DIR / "dem_fma9.tif").write_bytes(raw)
    meta = {"bbox": bbox, "width": w, "height": h, "content_type": ctype, "bytes": len(raw)}
    (DATA_DIR / "dem_fma9_meta.json").write_text(json.dumps(meta, indent=2))
    print(f"  Saved dem_fma9.tif ({len(raw)} bytes, type={ctype})", flush=True)

    # 2) High-res local DEM around Station 9 (~160m x 160m)
    dlon = 0.0011
    dlat = 0.00075
    sbbox = [station["lon"] - dlon, station["lat"] - dlat, station["lon"] + dlon, station["lat"] + dlat]
    params2 = urllib.parse.urlencode({
        "bbox": f"{sbbox[0]},{sbbox[1]},{sbbox[2]},{sbbox[3]}",
        "bboxSR": "4326",
        "imageSR": "4326",
        "size": "128,128",
        "format": "tiff",
        "pixelType": "F32",
        "interpolation": "RSP_BilinearInterpolation",
        "f": "image",
    })
    raw2, ctype2 = http_get(f"{base_url}?{params2}", timeout=60, binary=True)
    (DATA_DIR / "dem_station9.tif").write_bytes(raw2)
    (DATA_DIR / "dem_station9_meta.json").write_text(json.dumps({
        "bbox": sbbox, "width": 128, "height": 128, "content_type": ctype2, "bytes": len(raw2)
    }, indent=2))
    print(f"  Saved dem_station9.tif ({len(raw2)} bytes, type={ctype2})", flush=True)


def step7_fetch_osm(bbox: list, station: dict):
    print("\n=== STEP 7: Fetch OpenStreetMap Roads, Parks, Water, and Station 9 Details ===", flush=True)
    s, w, n, e = bbox[1], bbox[0], bbox[3], bbox[2]

    # Single clean Overpass query for roads, parks, water, and fire-related features
    query = f"""
[out:json][timeout:60];
(
  way["highway"~"^(motorway|trunk|primary|secondary|tertiary|unclassified|residential|service|footway|path|cycleway)$"]({s},{w},{n},{e});
  way["leisure"~"^(park|pitch|playground|garden|recreation_ground)$"]({s},{w},{n},{e});
  relation["leisure"="park"]({s},{w},{n},{e});
  way["natural"="water"]({s},{w},{n},{e});
  way["landuse"~"^(grass|meadow|forest|cemetery|recreation_ground)$"]({s},{w},{n},{e});
  node["emergency"="fire_hydrant"]({s},{w},{n},{e});
  way["amenity"="fire_station"]({s},{w},{n},{e});
  node["amenity"="fire_station"]({s},{w},{n},{e});
);
out body;
>;
out skel qt;
"""
    overpass_urls = [
        "https://overpass-api.de/api/interpreter",
        "https://overpass.kumi.systems/api/interpreter",
    ]
    osm_data = None
    for ov in overpass_urls:
        try:
            print(f"  Querying Overpass ({ov})...", flush=True)
            raw = http_post(ov, {"data": query}, timeout=90)
            osm_data = json.loads(raw)
            print(f"  Overpass returned {len(osm_data.get('elements', []))} elements", flush=True)
            break
        except Exception as exc:
            print(f"  Overpass {ov} failed: {exc}", flush=True)

    if osm_data:
        (DATA_DIR / "osm_fma9.json").write_text(json.dumps(osm_data))

    # Also grab detailed OSM objects within 100m of Station 9
    s2, w2, n2, e2 = station["lat"] - 0.001, station["lon"] - 0.0014, station["lat"] + 0.001, station["lon"] + 0.0014
    q_st9 = f"""
[out:json][timeout:30];
(
  way({s2},{w2},{n2},{e2});
  node({s2},{w2},{n2},{e2});
);
out body;
>;
out skel qt;
"""
    for ov in overpass_urls:
        try:
            raw = http_post(ov, {"data": q_st9}, timeout=45)
            d = json.loads(raw)
            (DATA_DIR / "osm_station9.json").write_text(json.dumps(d, indent=2))
            print(f"  Saved detailed OSM around Station 9 ({len(d.get('elements', []))} elements)", flush=True)
            break
        except Exception as exc:
            print(f"  Station 9 OSM query failed on {ov}: {exc}", flush=True)


def step8_fetch_aerials(catalog: dict, bbox: list, station: dict):
    print("\n=== STEP 8: Fetch Aerial Orthophotos (Station 9 Close-up & FMA 9 Overview) ===", flush=True)
    base = "https://www.portlandmaps.com/arcgis/rest/services"
    # Find newest summer aerial photo service on PortlandMaps
    aerial_svcs = catalog.get("all_aerial_services", [])
    preferred = [s for s in aerial_svcs if "summer" in s.lower() and "202" in s]
    if not preferred:
        preferred = [s for s in aerial_svcs if "202" in s or "multi" in s.lower()]
    preferred.sort(reverse=True)
    print(f"  Preferred PortlandMaps aerials: {preferred[:5]}", flush=True)

    # Candidates: PortlandMaps aerial MapServers + ESRI World Imagery fallback
    endpoints = [f"{base}/{s}/MapServer/export" for s in preferred[:3]]
    endpoints.append("https://services.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/export")

    # 1) High-res Station 9 close-up (~90m x 90m)
    # At lat 45.51: 1 deg lat = 111132m, 1 deg lon = 77900m -> 45m half-width => dlat=0.000405, dlon=0.000578
    st_bbox = [
        station["lon"] - 0.00062,
        station["lat"] - 0.00044,
        station["lon"] + 0.00062,
        station["lat"] + 0.00044,
    ]
    for ep in endpoints:
        try:
            q = urllib.parse.urlencode({
                "bbox": f"{st_bbox[0]},{st_bbox[1]},{st_bbox[2]},{st_bbox[3]}",
                "bboxSR": "4326",
                "imageSR": "4326",
                "size": "1200,1200",
                "format": "png",
                "f": "image",
            })
            raw, ctype = http_get(f"{ep}?{q}", timeout=45, binary=True)
            if len(raw) > 15000 and ("image" in ctype.lower() or raw[:4] == b"\x89PNG"):
                (DATA_DIR / "aerial_station9.png").write_bytes(raw)
                (DATA_DIR / "aerial_station9_meta.json").write_text(json.dumps({
                    "bbox": st_bbox, "source": ep, "bytes": len(raw)
                }, indent=2))
                print(f"  Saved aerial_station9.png ({len(raw)} bytes) from {ep}", flush=True)
                break
        except Exception as e:
            print(f"  Aerial Station 9 failed on {ep}: {e}", flush=True)

    # 2) Full FMA 9 aerial ortho texture (2048x2048 JPG)
    for ep in endpoints:
        try:
            q = urllib.parse.urlencode({
                "bbox": f"{bbox[0]},{bbox[1]},{bbox[2]},{bbox[3]}",
                "bboxSR": "4326",
                "imageSR": "4326",
                "size": "2048,2048",
                "format": "jpg",
                "f": "image",
            })
            raw, ctype = http_get(f"{ep}?{q}", timeout=60, binary=True)
            if len(raw) > 20000 and ("image" in ctype.lower() or raw[:2] == b"\xff\xd8"):
                (DATA_DIR / "aerial_fma9.jpg").write_bytes(raw)
                (DATA_DIR / "aerial_fma9_meta.json").write_text(json.dumps({
                    "bbox": bbox, "source": ep, "bytes": len(raw)
                }, indent=2))
                print(f"  Saved aerial_fma9.jpg ({len(raw)} bytes) from {ep}", flush=True)
                break
        except Exception as e:
            print(f"  Aerial FMA 9 failed on {ep}: {e}", flush=True)


def main():
    station = step1_geocode_station9()
    catalog = step2_discover_portlandmaps()
    fma9_feat, fma_bbox, fma_src = step3_fetch_fma(catalog, station)

    if fma_bbox is None:
        # Fallback ~2.4km x 2.0km bounding box centered on Station 9 if FMA discovery needs refinement
        print("  Using temporary fallback bbox around Station 9 (~2.4km x 2.0km) so other layers still download...", flush=True)
        fma_bbox = [
            station["lon"] - 0.016,
            station["lat"] - 0.010,
            station["lon"] + 0.016,
            station["lat"] + 0.010,
        ]

    # Expand bbox slightly (~200m buffer) for smooth terrain & surrounding context
    buf_lon = 0.0026
    buf_lat = 0.0018
    padded_bbox = [
        fma_bbox[0] - buf_lon,
        fma_bbox[1] - buf_lat,
        fma_bbox[2] + buf_lon,
        fma_bbox[3] + buf_lat,
    ]
    (DATA_DIR / "study_area.json").write_text(json.dumps({
        "station": station,
        "fma_bbox": fma_bbox,
        "padded_bbox": padded_bbox,
        "fma_source": fma_src,
    }, indent=2))

    step4_fetch_fire_assets(catalog, padded_bbox)
    step5_fetch_buildings(catalog, padded_bbox, station)
    step6_fetch_dem(padded_bbox, station)
    step7_fetch_osm(padded_bbox, station)
    step8_fetch_aerials(catalog, padded_bbox, station)

    print("\n=== DONE FETCHING GIS DATA ===", flush=True)


if __name__ == "__main__":
    main()
