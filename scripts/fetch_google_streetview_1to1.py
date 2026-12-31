#!/usr/bin/env python3
"""
V7 SECURE 1:1 GOOGLE STREET VIEW FACADE & STREETSCAPE CAPTURE ENGINE
--------------------------------------------------------------------
Reads Google Maps API key privately from --key-file (NEVER prints, logs, or writes the key!).
Uses Google Street View Metadata API (FREE) to snap to the exact Street View panorama
location outside each building, computes exact true camera-to-facade heading, and saves
crisp 1024x640 facade photos into `data/street_level_refs/` for 1:1 architectural modeling
(exact siding, porches, fences, bushes, hedges, driveways, signs & utility/gas shutoffs!).
"""

import argparse
import json
import math
import ssl
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
REFS_DIR = DATA_DIR / "street_level_refs"
USAGE_FILE = DATA_DIR / "street_level_usage.json"
MONTHLY_FREE_HARD_CAP = 8500  # Strictly below Google's 10,000/mo free tier so $0 is ever billed!
REFS_DIR.mkdir(parents=True, exist_ok=True)
CTX = ssl.create_default_context()


def _load_usage():
    if USAGE_FILE.exists():
        try: return json.loads(USAGE_FILE.read_text())
        except Exception: pass
    # Seed count from already cached images in street_level_refs!
    cached_n = len(list(REFS_DIR.glob("*.jpg")))
    return {"total_paid_endpoint_calls": cached_n, "monthly_hard_cap": MONTHLY_FREE_HARD_CAP, "by_month": {}}


def _record_usage(usage: dict):
    import datetime
    ym = datetime.datetime.now().strftime("%Y-%m")
    usage["total_paid_endpoint_calls"] = int(usage.get("total_paid_endpoint_calls", 0)) + 1
    bm = usage.setdefault("by_month", {})
    bm[ym] = int(bm.get(ym, 0)) + 1
    usage["monthly_hard_cap"] = MONTHLY_FREE_HARD_CAP
    USAGE_FILE.write_text(json.dumps(usage, indent=2))


def _check_budget(usage: dict, run_calls: int, max_run_calls: int) -> bool:
    import datetime
    ym = datetime.datetime.now().strftime("%Y-%m")
    m_used = int(usage.get("by_month", {}).get(ym, 0))
    if m_used >= MONTHLY_FREE_HARD_CAP:
        print(f"  [BUDGET STOP] Monthly calls ({m_used}) hit hard free-tier cap ({MONTHLY_FREE_HARD_CAP})!", flush=True)
        return False
    if run_calls >= max_run_calls:
        print(f"  [RUN CAP] Reached --max-calls ({max_run_calls}) for this capture batch!", flush=True)
        return False
    return True


def bearing_deg(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return (math.degrees(math.atan2(y, x)) + 360.0) % 360.0


def haversine_m(lat1, lon1, lat2, lon2):
    R = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = math.radians(lat2 - lat1), math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * R * math.asin(min(1.0, math.sqrt(a)))


def fetch_json_safe(url: str):
    req = urllib.request.Request(url, headers={"User-Agent": "Station9FMA_Sim/7.0"})
    with urllib.request.urlopen(req, timeout=20, context=CTX) as r:
        return json.loads(r.read().decode("utf-8", errors="replace"))


def fetch_bytes_safe(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "Station9FMA_Sim/7.0"})
    with urllib.request.urlopen(req, timeout=25, context=CTX) as r:
        return r.read()


def snap_and_capture(label: str, out_name: str, target_lat: float, target_lon: float, api_key: str,
                     forced_heading=None, pitch: float = 5.0, fov: float = 78.0, search_lat=None, search_lon=None):
    dest = REFS_DIR / out_name
    if dest.exists() and dest.stat().st_size > 8000:
        print(f"  [cached] {out_name:44s} ({label})", flush=True)
        return {"file": str(dest), "label": label, "cached": True}

    slat = search_lat if search_lat is not None else target_lat
    slon = search_lon if search_lon is not None else target_lon

    # 1. FREE Street View Metadata API -> get exact street panorama GPS & pano_id!
    meta_q = urllib.parse.urlencode({
        "location": f"{slat:.6f},{slon:.6f}",
        "radius": "45",
        "source": "outdoor",
        "key": api_key,
    })
    try:
        meta = fetch_json_safe(f"https://maps.googleapis.com/maps/api/streetview/metadata?{meta_q}")
    except Exception as e:
        print(f"  [meta err] {out_name}: {type(e).__name__}", flush=True)
        return None

    if meta.get("status") != "OK":
        print(f"  [no pano] {out_name} ({label}): status={meta.get('status')}", flush=True)
        return None

    loc = meta["location"]
    plat, plon = float(loc["lat"]), float(loc["lng"])
    pano_id = meta.get("pano_id", "")
    dist_m = haversine_m(plat, plon, target_lat, target_lon)
    hdg = forced_heading if forced_heading is not None else bearing_deg(plat, plon, target_lat, target_lon)

    # 2. Street View Static API -> crisp 1024x640 facade image aimed straight at building!
    usage = _load_usage()
    if not _check_budget(usage, 0, MONTHLY_FREE_HARD_CAP):
        return None
    img_q = urllib.parse.urlencode({
        "size": "1024x640",
        "pano": pano_id,
        "heading": f"{hdg:.1f}",
        "pitch": f"{pitch:.1f}",
        "fov": f"{fov:.1f}",
        "key": api_key,
    })
    try:
        data = fetch_bytes_safe(f"https://maps.googleapis.com/maps/api/streetview?{img_q}")
        _record_usage(usage)
    except Exception as e:
        print(f"  [img err] {out_name}: {type(e).__name__}", flush=True)
        return None

    if len(data) < 5000:
        print(f"  [small img] {out_name}: {len(data)} bytes", flush=True)
        return None

    dest.write_bytes(data)
    print(f"  [OK] {out_name:44s} | {label:30s} | d={dist_m:4.1f}m hdg={hdg:5.1f} date={meta.get('date','')}", flush=True)
    return {
        "file": str(dest), "label": label, "pano_id": pano_id,
        "pano_lat": plat, "pano_lon": plon, "target_lat": target_lat, "target_lon": target_lon,
        "heading": round(hdg, 1), "dist_m": round(dist_m, 1), "date": meta.get("date", ""),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--key-file", required=True, help="Path to private file containing Google Maps API key")
    ap.add_argument("--limit", type=int, default=22, help="Number of nearest core buildings to capture")
    args = ap.parse_args()

    api_key = Path(args.key_file).read_text().strip()
    if not api_key:
        raise SystemExit("Empty API key file.")

    cat = json.loads((DATA_DIR / "building_catalog.json").read_text())
    st = cat["station9"]
    st_lat, st_lon = st["lat"], st["lon"]
    print(f"=== V7 1:1 Google Street View Capture around Portland Fire Station 9 ({st_lat:.5f}, {st_lon:.5f}) ===", flush=True)

    captured = []
    # A. Key Streetscape & Corridor Context Views (Station 9, Chavez Blvd looking N/S, Laurelhurst Park edge!)
    hero_views = [
        ("Station 9 Front from Chavez", "00_station9_front.jpg",          st_lat, st_lon, None, 6.0, 82.0, st_lat, st_lon - 0.00046),
        ("Chavez Blvd Looking North",   "01_chavez_looking_north.jpg",    st_lat + 0.001, st_lon - 0.00046, 0.0, 2.0, 85.0, st_lat, st_lon - 0.00046),
        ("Chavez Blvd Looking South",   "02_chavez_looking_south.jpg",    st_lat - 0.001, st_lon - 0.00046, 180.0, 2.0, 85.0, st_lat, st_lon - 0.00046),
        ("Across Chavez from Stn 9 W",  "03_across_chavez_west.jpg",      st_lat, st_lon - 0.00080, 270.0, 4.0, 88.0, st_lat, st_lon - 0.00046),
        ("Laurelhurst Park Chavez Edge","04_laurelhurst_park_edge.jpg",   45.5202, -122.6238, 300.0, 2.0, 88.0, 45.5202, -122.6228),
    ]
    for lbl, fn, tlat, tlon, fhdg, pit, fov, slat, slon in hero_views:
        r = snap_and_capture(lbl, fn, tlat, tlon, api_key, fhdg, pit, fov, slat, slon)
        if r: captured.append(r)

    # B. Nearest 22 Core Buildings around Station 9 (exact BLDG_ID + address facade shots!)
    seen_ids = set()
    b_done = 0
    for b in cat["core_buildings"]:
        if b_done >= args.limit:
            break
        bid = b["bldg_id"]
        addr = b.get("address") or bid
        if bid in seen_ids or "1706" in addr:
            continue
        # Filter out tiny detached garages (< 5m or duplicate addresses) on first pass to maximize house/business coverage!
        seen_ids.add(bid)
        safe_addr = "".join(c if c.isalnum() else "_" for c in addr)[:28].strip("_")
        fn = f"bldg_{b_done+1:02d}_{bid}_{safe_addr}.jpg"
        # Search for street panorama slightly toward Chavez Blvd if building is along Chavez (x within 30m of -36)
        slat, slon = b["lat"], b["lon"]
        if abs(b["x_east_m"] - (-36.03)) < 32.0:
            slon = st_lon - 0.00046
        r = snap_and_capture(f"{addr} ({b['bldg_use']})", fn, b["lat"], b["lon"], api_key, None, 5.0, 76.0, slat, slon)
        if r:
            r["bldg_id"] = bid
            r["address"] = addr
            r["bldg_use"] = b["bldg_use"]
            r["x_east_m"] = b["x_east_m"]
            r["y_north_m"] = b["y_north_m"]
            captured.append(r)
            b_done += 1

    # Save clean manifest (ZERO API keys stored!)
    man_p = DATA_DIR / "street_level_manifest.json"
    man_p.write_text(json.dumps({"captured": captured}, indent=2))
    print(f"\n=== Captured {len(captured)} REAL 1:1 Google Street View facade photos -> data/street_level_refs/ ===", flush=True)


if __name__ == "__main__":
    main()
