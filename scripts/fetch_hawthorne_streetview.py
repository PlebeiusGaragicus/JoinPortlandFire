#!/usr/bin/env python3
"""
V9 SE HAWTHORNE BLVD 1:1 GOOGLE STREET VIEW BUSINESS CORRIDOR CAPTURE
---------------------------------------------------------------------
Captures & permanently caches 28 strategic high-value Street View photos up and down
SE Hawthorne Blvd (SE 33rd Ave -> SE 43rd Ave, both North & South storefronts,
Bagdad Theater, 39th & Hawthorne intersection, Powell's/Quarterworld/cafes/shops!).
Uses existing free-tier budget guard & permanent disk cache (NEVER re-fetches cached files!).
"""

import argparse
import json
import math
from pathlib import Path
from fetch_google_streetview_1to1 import DATA_DIR, REFS_DIR, snap_and_capture, _load_usage

# SE Hawthorne Blvd runs E-W at lat ≈ 45.51225!
# Station 9 / SE Cesar E Chavez Blvd (39th) is at lon = -122.62282.
# Each ~28-35m east/west step captures a crisp wide storefront block on North (hdg=0) & South (hdg=180) sides!
HAWTHORNE_LAT = 45.51225

TARGETS = [
    # (filename, label, lat, lon, heading, pitch, fov)
    # Iconic Landmarks & Wide Corridor Sweeps
    ("haw_00_chavez_looking_west.jpg",  "Hawthorne & Chavez Looking W",   45.51225, -122.62282, 270.0, 5.0, 82.0),
    ("haw_01_chavez_looking_east.jpg",  "Hawthorne & Chavez Looking E",   45.51225, -122.62282,  90.0, 5.0, 82.0),
    ("haw_02_bagdad_theater_front.jpg", "Bagdad Theater 3702 SE Hawth N", 45.51225, -122.62565,   0.0, 8.0, 78.0),
    ("haw_03_bagdad_block_south.jpg",   "3700 Block SE Hawthorne South",  45.51225, -122.62565, 180.0, 6.0, 80.0),
    # 34th - 36th Ave Business District (Shops, Cafes, Vintage, Bookstores)
    ("haw_04_34th_north.jpg",           "3400 SE Hawthorne North Shops",  45.51225, -122.62900,   0.0, 6.0, 82.0),
    ("haw_05_34th_south.jpg",           "3400 SE Hawthorne South Shops",  45.51225, -122.62900, 180.0, 6.0, 82.0),
    ("haw_06_35th_north.jpg",           "3500 SE Hawthorne North Shops",  45.51225, -122.62780,   0.0, 6.0, 82.0),
    ("haw_07_35th_south.jpg",           "3500 SE Hawthorne South Shops",  45.51225, -122.62780, 180.0, 6.0, 82.0),
    ("haw_08_36th_north.jpg",           "3600 SE Hawthorne North Shops",  45.51225, -122.62670,   0.0, 6.0, 82.0),
    ("haw_09_36th_south.jpg",           "3600 SE Hawthorne South Shops",  45.51225, -122.62670, 180.0, 6.0, 82.0),
    # 37th - 39th Ave Heart of Hawthorne (Powell's Books, Bagdad, Corner Shops)
    ("haw_10_37th_e_north.jpg",         "3720 SE Hawthorne North Shops",  45.51225, -122.62480,   0.0, 6.0, 82.0),
    ("haw_11_37th_e_south.jpg",         "3720 SE Hawthorne South Shops",  45.51225, -122.62480, 180.0, 6.0, 82.0),
    ("haw_12_38th_north.jpg",           "3800 SE Hawthorne North Shops",  45.51225, -122.62380,   0.0, 6.0, 82.0),
    ("haw_13_38th_south.jpg",           "3800 SE Hawthorne South Shops",  45.51225, -122.62380, 180.0, 6.0, 82.0),
    # 39th & Hawthorne (Fred Meyer / Corner Brick Retail right north of Station 9!)
    ("haw_14_39th_nw_corner.jpg",       "39th & Hawthorne NW Corner",     45.51225, -122.62310, 330.0, 6.0, 82.0),
    ("haw_15_39th_sw_corner.jpg",       "39th & Hawthorne SW Corner",     45.51225, -122.62310, 210.0, 6.0, 82.0),
    ("haw_16_39th_ne_corner.jpg",       "39th & Hawthorne NE Corner",     45.51225, -122.62245,  30.0, 6.0, 82.0),
    ("haw_17_39th_se_corner.jpg",       "39th & Hawthorne SE Corner",     45.51225, -122.62245, 150.0, 6.0, 82.0),
    # 40th - 43rd Ave East Hawthorne (Cafes, Restaurants, Historic Commercial)
    ("haw_18_40th_north.jpg",           "4000 SE Hawthorne North Shops",  45.51225, -122.62145,   0.0, 6.0, 82.0),
    ("haw_19_40th_south.jpg",           "4000 SE Hawthorne South Shops",  45.51225, -122.62145, 180.0, 6.0, 82.0),
    ("haw_20_41st_north.jpg",           "4100 SE Hawthorne North Shops",  45.51225, -122.62030,   0.0, 6.0, 82.0),
    ("haw_21_41st_south.jpg",           "4100 SE Hawthorne South Shops",  45.51225, -122.62030, 180.0, 6.0, 82.0),
    ("haw_22_42nd_north.jpg",           "4200 SE Hawthorne North Shops",  45.51225, -122.61910,   0.0, 6.0, 82.0),
    ("haw_23_42nd_south.jpg",           "4200 SE Hawthorne South Shops",  45.51225, -122.61910, 180.0, 6.0, 82.0),
    # Also 33rd Ave West Anchor (Vintage / Cafes)
    ("haw_24_33rd_north.jpg",           "3300 SE Hawthorne North Shops",  45.51225, -122.63020,   0.0, 6.0, 82.0),
    ("haw_25_33rd_south.jpg",           "3300 SE Hawthorne South Shops",  45.51225, -122.63020, 180.0, 6.0, 82.0),
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--key-file", required=True)
    args = ap.parse_args()
    api_key = Path(args.key_file).read_text().strip()
    if not api_key:
        raise SystemExit("Empty key file")

    print(f"=== Capturing {len(TARGETS)} SE Hawthorne Blvd Business Corridor Street View Photos (Permanently Cached!) ===", flush=True)
    results = []
    for fname, label, lat, lon, hdg, pitch, fov in TARGETS:
        res = snap_and_capture(label, fname, lat, lon, api_key, forced_heading=hdg, pitch=pitch, fov=fov)
        if res:
            results.append(res)

    out_m = DATA_DIR / "hawthorne_street_manifest.json"
    out_m.write_text(json.dumps({"captured": results}, indent=2))
    usage = _load_usage()
    print(f"\nDone! Captured/cached {len(results)}/{len(TARGETS)} Hawthorne photos -> {out_m.name} | Total API calls logged: {usage.get('total_paid_endpoint_calls')}/8500 free cap!", flush=True)


if __name__ == "__main__":
    main()
