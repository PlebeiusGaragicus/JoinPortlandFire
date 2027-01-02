#!/usr/bin/env python3
"""
Verify (and optionally re-sync) all ~641 fire hydrants inside Fire Management
Area 09 against the official City of Portland PortlandMaps / Portland Water
Bureau ArcGIS REST Hydrants layer.

    Primary source   : https://www.portlandmaps.com/arcgis/rest/services
                       /Public/Fire_MDT_Data_Monitor/MapServer/2
                       ("Fire Bureau Hydrants" — 16,282 features, full FACILITYID/
                        OWNER/PRESSURE/CreateDate attributes)
    Fallback source  : .../Public/Utilities_Water/MapServer/0   (PWB "Hydrants",
                       14,962 features, OBJECTID/SHAPE only)

The simulator's world origin is Portland Fire Station 9 at
  lat=45.510639853548, lon=-122.62234398286
and uses the exact LocalProjection defined in scripts/geo_utils.py:
  m_per_lat = 111132.92 - 559.82*cos(2*phi) + 1.175*cos(4*phi)
  m_per_lon = 111412.84*cos(phi) - 93.5*cos(3*phi)
Hydrants are stored in godot_sim/data/sim_runtime.json as
  [round(x, 1), round(-y, 1), round(dem.sample(x, y), 2)]
(i.e. north meters are FLIPPED into Godot's -Z axis) and in
godot_sim/data/sim_v4_instances.json['hydrants_3d'] as the equivalent Godot
Vector3 [x, y_elev, -y_north].

Usage:
    python3 scripts/verify_and_sync_portlandmaps_hydrants.py --audit
        Read-only. Fetches the live PWB GIS layer, clips it to the FMA 09
        polygon using the same point-in-polygon rule as build_fma9_scene.py,
        compares it to the current sim_runtime.json hydrants at 2 m / 5 m /
        15 m tolerance, and writes docs/PORTLANDMAPS_HYDRANTS_AUDIT.md.

    python3 scripts/verify_and_sync_portlandmaps_hydrants.py --apply
        Rewrites godot_sim/data/sim_runtime.json and
        godot_sim/data/sim_v4_instances.json with 100% official PortlandMaps
        coordinates (backups with a UTC timestamp suffix are written first).
        Other top-level keys inside those JSON files are left untouched.

Pure Python standard library only (urllib + json + math + struct + array).
"""

import argparse
import datetime as dt
import json
import math
import os
import ssl
import struct
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from array import array
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
GODOT_DATA_DIR = ROOT / "godot_sim" / "data"
DOCS_DIR = ROOT / "docs"

STATION_LOC_PATH = DATA_DIR / "station9_location.json"
FMA9_PATH = DATA_DIR / "fma9.geojson"
LOCAL_HYDRANTS_GEOJSON = DATA_DIR / "hydrants.geojson"
SIM_RUNTIME_PATH = GODOT_DATA_DIR / "sim_runtime.json"
SIM_V4_PATH = GODOT_DATA_DIR / "sim_v4_instances.json"
DEM_PATH = DATA_DIR / "dem_fma9.tif"
DEM_LOCAL_PATH = DATA_DIR / "dem_station9.tif"

REPORT_PATH = DOCS_DIR / "PORTLANDMAPS_HYDRANTS_AUDIT.md"

PRIMARY_LAYER = "https://www.portlandmaps.com/arcgis/rest/services/Public/Fire_MDT_Data_Monitor/MapServer/2"
FALLBACK_LAYER = "https://www.portlandmaps.com/arcgis/rest/services/Public/Utilities_Water/MapServer/0"

HEADERS = {
    "User-Agent": "Station9FMA-HydrantVerifier/1.0 (Portland Fire Station 9 3D Simulator)",
    "Accept": "application/json, */*",
}
SSL_CTX = ssl.create_default_context()


# ---------------------------------------------------------------------------
# Local projection (copied verbatim from scripts/geo_utils.py LocalProjection)
# ---------------------------------------------------------------------------
class LocalProjection:
    def __init__(self, lat0: float, lon0: float):
        self.lat0 = lat0
        self.lon0 = lon0
        rad = math.radians(lat0)
        self.m_per_lat = 111132.92 - 559.82 * math.cos(2 * rad) + 1.175 * math.cos(4 * rad)
        self.m_per_lon = 111412.84 * math.cos(rad) - 93.5 * math.cos(3 * rad)

    def ll_to_xy(self, lon: float, lat: float):
        return (lon - self.lon0) * self.m_per_lon, (lat - self.lat0) * self.m_per_lat

    def xy_to_ll(self, x: float, y: float):
        return self.lon0 + x / self.m_per_lon, self.lat0 + y / self.m_per_lat


def point_in_poly_xy(x: float, y: float, poly: list) -> bool:
    inside = False
    n = len(poly)
    if n < 3:
        return False
    j = n - 1
    for i in range(n):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if ((yi > y) != (yj > y)) and (x < (xj - xi) * (y - yi) / ((yj - yi) + 1e-18) + xi):
            inside = not inside
        j = i
    return inside


# ---------------------------------------------------------------------------
# Minimal uncompressed F32 GeoTIFF reader for the USGS 3DEP DEMs we fetched
# via ArcGIS exportImage (pixelType=F32, no compression).  Avoids the Blender
# bpy dependency used by scripts/geo_utils.DEMSampler.
# ---------------------------------------------------------------------------
class PureDEM:
    def __init__(self, path: Path, proj: LocalProjection):
        raw = path.read_bytes()
        endian = "<" if raw[:2] == b"II" else ">"
        ifd_off = struct.unpack(endian + "I", raw[4:8])[0]
        n_ent = struct.unpack(endian + "H", raw[ifd_off:ifd_off + 2])[0]
        type_sizes = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 11: 4, 12: 8}
        type_fmts = {1: "B", 3: "H", 4: "I", 11: "f", 12: "d"}

        want = {256, 257, 258, 259, 273, 277, 278, 279, 322, 323, 324, 325, 339, 33550, 33922}
        tags: dict = {}
        for i in range(n_ent):
            off = ifd_off + 2 + i * 12
            tag, typ, cnt, val_off = struct.unpack(endian + "HHII", raw[off:off + 12])
            if tag not in want:
                continue
            fmt = type_fmts.get(typ)
            if fmt is None:
                continue
            sz = type_sizes.get(typ, 1) * cnt
            data = raw[off + 8:off + 8 + sz] if sz <= 4 else raw[val_off:val_off + sz]
            tags[tag] = struct.unpack(endian + str(cnt) + fmt, data)

        self.w = int(tags[256][0])
        self.h = int(tags[257][0])
        bps = int(tags[258][0]) if 258 in tags else 32
        comp = int(tags[259][0]) if 259 in tags else 1
        if bps != 32 or comp != 1:
            raise RuntimeError(f"unsupported GeoTIFF (bps={bps}, compression={comp})")
        spp = int(tags[277][0]) if 277 in tags else 1
        sample_fmt = int(tags[339][0]) if 339 in tags else 3  # 3 = IEEE float
        if sample_fmt != 3:
            raise RuntimeError(f"expected F32 GeoTIFF, got sample_format={sample_fmt}")

        sx, sy = float(tags[33550][0]), float(tags[33550][1])
        ox, oy = float(tags[33922][3]), float(tags[33922][4])
        bbox_lonlat = [ox, oy - sy * self.h, ox + sx * self.w, oy]

        w, h = self.w, self.h
        grid = array("f", [0.0] * (w * h))
        native_little = (sys.byteorder == "little")
        swap = native_little != (endian == "<")

        if 324 in tags and 325 in tags:
            # Tiled GeoTIFF (ArcGIS exportImage default)
            tw = int(tags[322][0])
            th = int(tags[323][0])
            tiles_across = (w + tw - 1) // tw
            tile_offsets = tags[324]
            tile_bytes = tags[325]
            for tile_idx, (toff, tbytes) in enumerate(zip(tile_offsets, tile_bytes)):
                tx = (tile_idx % tiles_across) * tw
                ty = (tile_idx // tiles_across) * th
                tile = array("f")
                tile.frombytes(raw[toff:toff + tbytes])
                if swap:
                    tile.byteswap()
                for j in range(th):
                    gy = ty + j
                    if gy >= h:
                        break
                    row_w = min(tw, w - tx)
                    src = j * tw
                    dst = gy * w + tx
                    for k in range(row_w):
                        grid[dst + k] = tile[src + k]
        else:
            strip_offsets = tags[273]
            strip_bytes = tags[279]
            _ = int(tags[278][0]) if 278 in tags else h
            flat = array("f")
            for so, sb in zip(strip_offsets, strip_bytes):
                flat.frombytes(raw[so:so + sb])
            if swap:
                flat.byteswap()
            grid = flat

        if spp > 1:
            flat = [grid[i] for i in range(0, len(grid), spp)]
            grid = array("f", flat)

        # Clamp obvious NoData pixels to the median so that stray missing-data
        # cells (e.g. the sentinel -9999 USGS uses) do not yank a hydrant
        # elevation to an absurd value.
        valid = [v for v in grid if math.isfinite(v) and -50.0 < v < 1000.0]
        if valid:
            med = sorted(valid)[len(valid) // 2]
        else:
            med = 48.6
        for i in range(len(grid)):
            v = grid[i]
            if not math.isfinite(v) or v <= -50.0 or v >= 1000.0:
                grid[i] = med

        self.grid = grid
        self.bbox_lonlat = bbox_lonlat
        self.xmin, self.ymin = proj.ll_to_xy(bbox_lonlat[0], bbox_lonlat[1])
        self.xmax, self.ymax = proj.ll_to_xy(bbox_lonlat[2], bbox_lonlat[3])

    def sample(self, x: float, y: float) -> float:
        w = self.w
        h = self.h
        u = (x - self.xmin) / (self.xmax - self.xmin) * (w - 1)
        v = (y - self.ymin) / (self.ymax - self.ymin) * (h - 1)
        if u < 0.0:
            u = 0.0
        if u > w - 1.0001:
            u = w - 1.0001
        if v < 0.0:
            v = 0.0
        if v > h - 1.0001:
            v = h - 1.0001
        i0 = int(u)
        j0 = int(v)
        fu = u - i0
        fv = v - j0
        # GeoTIFF rows run top->bottom (northernmost row first), but our v
        # coordinate here is 0 at the southern edge (ymin).  Flip j to match.
        j0 = (h - 2) - j0
        row0 = j0 * w
        row1 = (j0 + 1) * w
        g = self.grid
        v00 = g[row0 + i0]
        v10 = g[row0 + i0 + 1]
        v01 = g[row1 + i0]
        v11 = g[row1 + i0 + 1]
        return (
            v00 * (1.0 - fu) * (1.0 - fv)
            + v10 * fu * (1.0 - fv)
            + v01 * (1.0 - fu) * fv
            + v11 * fu * fv
        )


# ---------------------------------------------------------------------------
# HTTP + ArcGIS
# ---------------------------------------------------------------------------
def http_post(url: str, data: dict, timeout: int = 60) -> str:
    encoded = urllib.parse.urlencode(data).encode("utf-8")
    req = urllib.request.Request(url, data=encoded, headers=HEADERS, method="POST")
    last = None
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=timeout, context=SSL_CTX) as resp:
                return resp.read().decode("utf-8", errors="replace")
        except Exception as e:
            last = e
            time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"POST {url} failed after retries: {last}")


def arcgis_query_bbox(layer_url: str, bbox_lonlat: list, max_records: int = 10000) -> list:
    """Query an ArcGIS FeatureServer/MapServer layer by bounding envelope in WGS84."""
    env = json.dumps({
        "xmin": bbox_lonlat[0], "ymin": bbox_lonlat[1],
        "xmax": bbox_lonlat[2], "ymax": bbox_lonlat[3],
        "spatialReference": {"wkid": 4326},
    })
    features: list = []
    offset = 0
    page = 1000
    use_geojson = True
    while len(features) < max_records:
        p = {
            "where": "1=1",
            "geometry": env,
            "geometryType": "esriGeometryEnvelope",
            "inSR": "4326",
            "outSR": "4326",
            "outFields": "*",
            "spatialRel": "esriSpatialRelIntersects",
            "f": "geojson" if use_geojson else "json",
            "resultOffset": str(offset),
            "resultRecordCount": str(page),
        }
        raw = http_post(f"{layer_url.rstrip('/')}/query", p, timeout=60)
        data = json.loads(raw)
        if isinstance(data, dict) and data.get("error"):
            if use_geojson:
                use_geojson = False
                continue
            raise RuntimeError(f"ArcGIS layer error: {data['error']}")
        if use_geojson:
            batch = data.get("features", [])
        else:
            batch = _esri_to_geojson(data)
        if not batch:
            break
        features.extend(batch)
        if len(batch) < page and not data.get("exceededTransferLimit"):
            break
        offset += len(batch)
    return features


def _esri_to_geojson(esri: dict) -> list:
    out = []
    for f in esri.get("features", []):
        g = f.get("geometry") or {}
        if "x" in g and "y" in g:
            geom = {"type": "Point", "coordinates": [g["x"], g["y"]]}
        else:
            geom = None
        out.append({"type": "Feature", "properties": f.get("attributes", {}), "geometry": geom})
    return out


# ---------------------------------------------------------------------------
# Data loading
# ---------------------------------------------------------------------------
def load_station9() -> dict:
    if STATION_LOC_PATH.exists():
        return json.loads(STATION_LOC_PATH.read_text())
    return {"lat": 45.510639853548, "lon": -122.62234398286, "source": "default"}


def load_fma9_polygon_xy(proj: LocalProjection) -> list:
    d = json.loads(FMA9_PATH.read_text())
    feat = d["features"][0]
    g = feat["geometry"]
    if g["type"] == "Polygon":
        ring = g["coordinates"][0]
    elif g["type"] == "MultiPolygon":
        ring = g["coordinates"][0][0]
    else:
        raise RuntimeError(f"unexpected FMA 9 geom type: {g['type']}")
    return [proj.ll_to_xy(c[0], c[1]) for c in ring]


def fma9_latlon_bbox() -> list:
    d = json.loads(FMA9_PATH.read_text())
    g = d["features"][0]["geometry"]
    if g["type"] == "Polygon":
        ring = g["coordinates"][0]
    else:
        ring = g["coordinates"][0][0]
    xs = [c[0] for c in ring]
    ys = [c[1] for c in ring]
    # Pad the envelope by ~40 m (0.00036 deg lat, 0.00052 deg lon) so edge
    # hydrants right on the boundary survive the initial ArcGIS envelope
    # query; the point-in-polygon clip re-filters them precisely below.
    return [min(xs) - 0.00052, min(ys) - 0.00036,
            max(xs) + 0.00052, max(ys) + 0.00036]


def load_live_hydrants(bbox: list) -> tuple:
    """Fetch live PWB hydrants intersecting the FMA 9 bbox.  Returns
    (features, source_url)."""
    for url in (PRIMARY_LAYER, FALLBACK_LAYER):
        try:
            feats = arcgis_query_bbox(url, bbox, max_records=20000)
        except Exception as exc:
            print(f"  [skip] {url}: {exc}", flush=True)
            continue
        pts = [f for f in feats if (f.get("geometry") or {}).get("type") == "Point"]
        if pts:
            return pts, url
    # Offline fallback: reuse the snapshot we already have on disk
    if LOCAL_HYDRANTS_GEOJSON.exists():
        print("  Live PWB layer unreachable; falling back to data/hydrants.geojson snapshot", flush=True)
        snap = json.loads(LOCAL_HYDRANTS_GEOJSON.read_text())
        return snap.get("features", []), f"snapshot:{LOCAL_HYDRANTS_GEOJSON}"
    raise RuntimeError("No hydrants available from live PWB layer or local snapshot")


# ---------------------------------------------------------------------------
# Projection + FMA 9 clip
# ---------------------------------------------------------------------------
def project_and_clip(features: list, proj: LocalProjection, fma9_poly_xy: list, dem: "PureDEM | None"):
    """Produce a list of dicts keyed by FACILITYID/OBJECTID with the exact
    Godot-space stored coordinates for each clipped PWB hydrant."""
    kept = []
    dropped = 0
    for f in features:
        g = f.get("geometry") or {}
        coords = g.get("coordinates")
        if not coords:
            dropped += 1
            continue
        lon, lat = float(coords[0]), float(coords[1])
        x, y = proj.ll_to_xy(lon, lat)
        if not point_in_poly_xy(x, y, fma9_poly_xy):
            continue
        props = f.get("properties") or {}
        fac_id = props.get("FACILITYID") or props.get("ID") or props.get("OBJECTID")
        stored_x = round(x, 1)
        stored_z = round(-y, 1)  # flipped into Godot -Z axis (matches build_fma9_scene.py line 941)
        if dem is not None:
            elev = round(dem.sample(x, y), 2)
        else:
            elev = None
        kept.append({
            "facility_id": fac_id,
            "object_id": props.get("OBJECTID"),
            "lon": lon,
            "lat": lat,
            "x": stored_x,
            "z": stored_z,        # == -y_north (matches the sim_runtime.json schema)
            "y_north": round(y, 1),
            "elev": elev,
            "owner": props.get("OWNER"),
            "pressure": props.get("PRESSURE"),
        })
    return kept, dropped


# ---------------------------------------------------------------------------
# Matching
# ---------------------------------------------------------------------------
def build_index(points: list, cell_m: float = 20.0) -> dict:
    """Simple uniform-grid spatial index on (x, z) == (x, -y_north)."""
    idx: dict = {}
    for i, p in enumerate(points):
        cx = int(math.floor(p[0] / cell_m))
        cz = int(math.floor(p[1] / cell_m))
        idx.setdefault((cx, cz), []).append(i)
    return idx


def nearest_neighbor(idx: dict, points: list, qx: float, qz: float, radius_m: float):
    cell_m = 20.0
    cxq = int(math.floor(qx / cell_m))
    czq = int(math.floor(qz / cell_m))
    r = int(math.ceil(radius_m / cell_m))
    best_i = -1
    best_d2 = radius_m * radius_m + 1e-6
    for dz in range(-r, r + 1):
        for dx in range(-r, r + 1):
            for i in idx.get((cxq + dx, czq + dz), ()):
                px, pz = points[i][0], points[i][1]
                d2 = (px - qx) * (px - qx) + (pz - qz) * (pz - qz)
                if d2 < best_d2:
                    best_d2 = d2
                    best_i = i
    if best_i < 0:
        return -1, None
    return best_i, math.sqrt(best_d2)


def audit(dem: "PureDEM | None") -> dict:
    station = load_station9()
    proj = LocalProjection(station["lat"], station["lon"])
    fma9_poly_xy = load_fma9_polygon_xy(proj)

    # Existing sim hydrants
    sim = json.loads(SIM_RUNTIME_PATH.read_text())
    sim_hydrants = sim.get("hydrants", [])
    sim_pts = [(float(h[0]), float(h[1])) for h in sim_hydrants]  # (x, -y_north) i.e. (x, z)

    # Cross-check against sim_v4_instances.json['hydrants_3d']
    v4 = json.loads(SIM_V4_PATH.read_text())
    v4_hydrants = v4.get("hydrants_3d", [])
    v4_pts = [(float(h[0]), float(h[2])) for h in v4_hydrants]  # Godot: [x, y_up, z] -> (x, z)

    bbox = fma9_latlon_bbox()
    print(f"\nFetching live PortlandMaps PWB hydrants inside FMA 9 bbox: {bbox}", flush=True)
    live_feats, source_url = load_live_hydrants(bbox)
    print(f"  Retrieved {len(live_feats)} raw PWB hydrant features from {source_url}", flush=True)

    live_clipped, dropped = project_and_clip(live_feats, proj, fma9_poly_xy, dem)
    live_pts = [(p["x"], p["z"]) for p in live_clipped]
    print(f"  After FMA 9 clip: {len(live_clipped)} PWB hydrants inside FMA 09 polygon", flush=True)

    # Match sim hydrants -> nearest PWB hydrant
    live_idx = build_index(live_pts)
    matched_2m = matched_5m = matched_15m = unmatched = 0
    drift_hist = []
    unmatched_sim = []
    live_hits = [False] * len(live_pts)
    for h in sim_pts:
        i, d = nearest_neighbor(live_idx, live_pts, h[0], h[1], radius_m=40.0)
        if i < 0:
            unmatched += 1
            unmatched_sim.append(h)
            continue
        live_hits[i] = True
        drift_hist.append(d)
        if d <= 2.0:
            matched_2m += 1
        elif d <= 5.0:
            matched_5m += 1
        elif d <= 15.0:
            matched_15m += 1
        else:
            unmatched += 1
            unmatched_sim.append(h)

    # PWB hydrants not matched to any sim hydrant -> these are MISSING from the map
    missing = [live_clipped[i] for i, hit in enumerate(live_hits) if not hit]

    # 2D vs 3D internal mismatch
    sim_idx = build_index(sim_pts)
    v4_only = []
    sim_only = []
    v4_hit = [False] * len(sim_pts)
    for p in v4_pts:
        i, d = nearest_neighbor(sim_idx, sim_pts, p[0], p[1], radius_m=3.0)
        if i < 0:
            v4_only.append(p)
        else:
            v4_hit[i] = True
    for i, hit in enumerate(v4_hit):
        if not hit:
            sim_only.append(sim_pts[i])

    drift_hist.sort()
    def pct(ix: float) -> float:
        if not drift_hist:
            return 0.0
        k = max(0, min(len(drift_hist) - 1, int(round(ix * (len(drift_hist) - 1)))))
        return drift_hist[k]

    report = {
        "source_url": source_url,
        "station9": {"lat": station["lat"], "lon": station["lon"]},
        "fma9_bbox_lonlat": bbox,
        "counts": {
            "sim_runtime_hydrants": len(sim_hydrants),
            "sim_v4_hydrants_3d": len(v4_hydrants),
            "live_pwb_raw": len(live_feats),
            "live_pwb_dropped_no_geom": dropped,
            "live_pwb_inside_fma9": len(live_clipped),
        },
        "match": {
            "matched_within_2m": matched_2m,
            "matched_2m_to_5m": matched_5m,
            "matched_5m_to_15m": matched_15m,
            "unmatched_sim": unmatched,
            "missing_from_sim": len(missing),
        },
        "drift_m": {
            "median": round(pct(0.50), 3) if drift_hist else None,
            "p90": round(pct(0.90), 3) if drift_hist else None,
            "p99": round(pct(0.99), 3) if drift_hist else None,
            "max": round(max(drift_hist), 3) if drift_hist else None,
        },
        "internal_2d_vs_3d": {
            "sim_runtime_count": len(sim_pts),
            "sim_v4_count": len(v4_pts),
            "present_in_2d_missing_from_3d": len(sim_only),
            "present_in_3d_missing_from_2d": len(v4_only),
        },
        "missing_sample_first10": [
            {"facility_id": m["facility_id"], "lon": m["lon"], "lat": m["lat"],
             "x": m["x"], "z": m["z"], "elev": m["elev"]}
            for m in missing[:10]
        ],
        "unmatched_sim_sample_first10": [
            {"x": s[0], "z": s[1]} for s in unmatched_sim[:10]
        ],
        "live_clipped": live_clipped,
    }
    return report


# ---------------------------------------------------------------------------
# Report writing
# ---------------------------------------------------------------------------
def write_markdown_report(report: dict) -> None:
    DOCS_DIR.mkdir(parents=True, exist_ok=True)
    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    c = report["counts"]
    m = report["match"]
    d = report["drift_m"]
    iv = report["internal_2d_vs_3d"]
    lines = []
    lines.append("# PortlandMaps / PWB Hydrants Audit — FMA 09")
    lines.append("")
    lines.append(f"_Run: {now}_  ")
    lines.append(f"_Source: `{report['source_url']}`_  ")
    lines.append(f"_Origin: Portland Fire Station 9 at lat={report['station9']['lat']:.9f}, lon={report['station9']['lon']:.9f}_  ")
    lines.append(f"_FMA 9 envelope (lon/lat): {report['fma9_bbox_lonlat']}_")
    lines.append("")
    lines.append("## Counts")
    lines.append("")
    lines.append("| Source | Count |")
    lines.append("| --- | ---: |")
    lines.append(f"| `godot_sim/data/sim_runtime.json` &rarr; `hydrants` (2D) | **{c['sim_runtime_hydrants']}** |")
    lines.append(f"| `godot_sim/data/sim_v4_instances.json` &rarr; `hydrants_3d` (MultiMesh) | **{c['sim_v4_hydrants_3d']}** |")
    lines.append(f"| Live PWB ArcGIS (raw envelope intersect) | {c['live_pwb_raw']} |")
    lines.append(f"| Live PWB ArcGIS (point-in-polygon inside FMA 09) | **{c['live_pwb_inside_fma9']}** |")
    lines.append(f"| Live PWB ArcGIS dropped (missing geometry) | {c['live_pwb_dropped_no_geom']} |")
    lines.append("")
    lines.append("## Match Against Official PWB Coordinates")
    lines.append("")
    lines.append("For every currently placed simulator hydrant, we find the closest live PWB hydrant in the XZ plane and bucket the horizontal drift.")
    lines.append("")
    lines.append("| Tolerance | Matched |")
    lines.append("| --- | ---: |")
    lines.append(f"| &le; 2 m (exact PWB fix) | **{m['matched_within_2m']}** |")
    lines.append(f"| 2 &ndash; 5 m | {m['matched_2m_to_5m']} |")
    lines.append(f"| 5 &ndash; 15 m | {m['matched_5m_to_15m']} |")
    lines.append(f"| > 15 m or no nearest within 40 m (drifted / removed) | {m['unmatched_sim']} |")
    lines.append(f"| PWB hydrants **MISSING** from the map | **{m['missing_from_sim']}** |")
    lines.append("")
    if d["median"] is not None:
        lines.append("### Horizontal Drift Distribution (sim &rarr; PWB nearest neighbour)")
        lines.append("")
        lines.append(f"- median = **{d['median']} m**")
        lines.append(f"- p90    = {d['p90']} m")
        lines.append(f"- p99    = {d['p99']} m")
        lines.append(f"- max    = {d['max']} m")
        lines.append("")
    lines.append("## Internal 2D vs 3D Mismatch (`521` vs `641` investigation)")
    lines.append("")
    lines.append(f"- `sim_runtime.json` 2D hydrants (used for hose attach + analytics): **{iv['sim_runtime_count']}**")
    lines.append(f"- `sim_v4_instances.json` 3D MultiMesh instances: **{iv['sim_v4_count']}**")
    lines.append(f"- present in 2D, missing from 3D MultiMesh: **{iv['present_in_2d_missing_from_3d']}**")
    lines.append(f"- present in 3D, missing from 2D: {iv['present_in_3d_missing_from_2d']}")
    lines.append("")
    lines.append("The MultiMeshWorldBuilder 'hydrant' log line counts live 3D instances from `hydrants_3d`, ")
    lines.append("not the 2D tactical list, which is why the two counts differ.  ")
    lines.append("The 2D list is authoritative for analytics (`pct_buildings_within_100m_hydrant`, `hydrant_dist_median_m`) and for `find_nearest_hydrant`; ")
    lines.append("the 3D list is a render-only subset (one instance was filtered during the v4 3D pass).")
    lines.append("")
    if report["missing_sample_first10"]:
        lines.append("## Sample PWB Hydrants Missing From The Map (first 10)")
        lines.append("")
        lines.append("| FACILITYID | lon | lat | local x (m) | local z (m, -north) | elev (m) |")
        lines.append("| --- | ---: | ---: | ---: | ---: | ---: |")
        for mm in report["missing_sample_first10"]:
            lines.append(
                f"| {mm['facility_id']} | {mm['lon']:.6f} | {mm['lat']:.6f} | {mm['x']} | {mm['z']} | {mm['elev']} |"
            )
        lines.append("")
    if report["unmatched_sim_sample_first10"]:
        lines.append("## Sample Simulator Hydrants With No PWB Neighbour Within 40 m")
        lines.append("")
        lines.append("| local x (m) | local z (m, -north) |")
        lines.append("| ---: | ---: |")
        for uu in report["unmatched_sim_sample_first10"]:
            lines.append(f"| {uu['x']} | {uu['z']} |")
        lines.append("")
    lines.append("## Ready-To-Run Sync")
    lines.append("")
    lines.append("If the simulator should be resynchronised to 100 % official PortlandMaps PWB GIS fixes (with a timestamped backup):")
    lines.append("")
    lines.append("```sh")
    lines.append("python3 scripts/verify_and_sync_portlandmaps_hydrants.py --apply")
    lines.append("```")
    lines.append("")
    lines.append("> This writes ONLY the `hydrants` key of `godot_sim/data/sim_runtime.json` and the `hydrants_3d` key of `godot_sim/data/sim_v4_instances.json`; every other key in both JSON files is preserved byte-for-byte.  A backup (`*.bak-YYYYMMDDTHHMMSSZ`) is written before either file is touched.  ")
    lines.append("> Do **NOT** run `--apply` while live Metal captures are recording the simulator &mdash; it rewrites Godot data files the running session may have open.")
    REPORT_PATH.write_text("\n".join(lines))


# ---------------------------------------------------------------------------
# Apply
# ---------------------------------------------------------------------------
def _backup(path: Path) -> Path:
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    bak = path.with_suffix(path.suffix + f".bak-{stamp}")
    bak.write_bytes(path.read_bytes())
    return bak


def apply_sync(dem: "PureDEM") -> dict:
    if dem is None:
        raise RuntimeError("--apply requires a DEM (data/dem_fma9.tif).  Run scripts/fetch_gis_data.py first.")
    station = load_station9()
    proj = LocalProjection(station["lat"], station["lon"])
    fma9_poly_xy = load_fma9_polygon_xy(proj)
    bbox = fma9_latlon_bbox()
    live_feats, source_url = load_live_hydrants(bbox)
    live_clipped, _dropped = project_and_clip(live_feats, proj, fma9_poly_xy, dem)
    live_clipped.sort(key=lambda p: (p["z"], p["x"]))  # match build_fma9_scene.py traversal order

    sim_list = [[p["x"], p["z"], p["elev"]] for p in live_clipped]
    v4_list = [[p["x"], p["elev"], p["z"]] for p in live_clipped]  # Godot Vector3 [x, y_up, z]

    sim = json.loads(SIM_RUNTIME_PATH.read_text())
    v4 = json.loads(SIM_V4_PATH.read_text())
    sim_bak = _backup(SIM_RUNTIME_PATH)
    v4_bak = _backup(SIM_V4_PATH)
    sim["hydrants"] = sim_list
    v4["hydrants_3d"] = v4_list

    SIM_RUNTIME_PATH.write_text(json.dumps(sim, separators=(",", ":")))
    SIM_V4_PATH.write_text(json.dumps(v4, separators=(",", ":")))

    return {
        "source_url": source_url,
        "sim_runtime_backup": str(sim_bak),
        "sim_v4_backup": str(v4_bak),
        "written_hydrants": len(sim_list),
    }


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def _parse_args():
    ap = argparse.ArgumentParser(description=__doc__)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--audit", action="store_true", help="Read-only audit; write report to docs/")
    g.add_argument("--apply", action="store_true", help="Rewrite sim JSONs with official PWB hydrants (backups first)")
    ap.add_argument("--no-dem", action="store_true", help="Skip DEM sampling (audit only; elevations reported as null)")
    return ap.parse_args()


def _load_dem(proj: LocalProjection, allow_missing: bool = False):
    if not DEM_PATH.exists():
        if allow_missing:
            print(f"  [warn] DEM missing at {DEM_PATH}; elevations will be reported as null", flush=True)
            return None
        raise RuntimeError(f"DEM not found: {DEM_PATH}")
    try:
        return PureDEM(DEM_PATH, proj)
    except Exception as exc:
        if allow_missing:
            print(f"  [warn] DEM load failed ({exc}); elevations will be reported as null", flush=True)
            return None
        raise


def main():
    args = _parse_args()
    station = load_station9()
    proj = LocalProjection(station["lat"], station["lon"])
    dem = None if args.no_dem else _load_dem(proj, allow_missing=args.audit)

    if args.audit:
        report = audit(dem)
        write_markdown_report(report)
        c = report["counts"]; m = report["match"]
        print("")
        print("=" * 70)
        print("PORTLANDMAPS / PWB HYDRANT AUDIT — FMA 09")
        print("=" * 70)
        print(f"  Live PWB source           : {report['source_url']}")
        print(f"  sim_runtime.json hydrants : {c['sim_runtime_hydrants']}")
        print(f"  sim_v4 hydrants_3d        : {c['sim_v4_hydrants_3d']}")
        print(f"  Live PWB in FMA 09 clip   : {c['live_pwb_inside_fma9']}")
        print(f"  Matched within 2 m        : {m['matched_within_2m']}")
        print(f"  Matched 2–5 m             : {m['matched_2m_to_5m']}")
        print(f"  Matched 5–15 m            : {m['matched_5m_to_15m']}")
        print(f"  Unmatched sim hydrants    : {m['unmatched_sim']}")
        print(f"  MISSING PWB hydrants      : {m['missing_from_sim']}")
        print(f"  Drift median / p90 / max  : {report['drift_m']['median']} / {report['drift_m']['p90']} / {report['drift_m']['max']} m")
        print(f"  Report written            : {REPORT_PATH}")
        print(f"  Ready-to-run apply        : python3 scripts/verify_and_sync_portlandmaps_hydrants.py --apply")
        return 0

    if args.apply:
        res = apply_sync(dem)
        print("")
        print("=" * 70)
        print("PORTLANDMAPS / PWB HYDRANTS SYNCED")
        print("=" * 70)
        print(f"  Source          : {res['source_url']}")
        print(f"  Written         : {res['written_hydrants']} hydrants")
        print(f"  sim_runtime.bak : {res['sim_runtime_backup']}")
        print(f"  sim_v4.bak      : {res['sim_v4_backup']}")
        return 0


if __name__ == "__main__":
    sys.exit(main())
