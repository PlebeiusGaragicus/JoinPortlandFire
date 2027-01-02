#!/usr/bin/env python3
"""
V15-C1: real OpenStreetMap surface parking lots and named business POIs for FMA 09.

Writes data/osm_parking_and_pois.json. Every position is in Godot metres: x = east, z = -north, origin at Station 9,
through the same LocalProjection as the terrain, road and building meshes, so the lots line up with the streets.

    python3 scripts/fetch_osm_parking_and_pois.py            # fetch and write
    python3 scripts/fetch_osm_parking_and_pois.py --raw F    # rebuild from a saved Overpass response
    python3 scripts/fetch_osm_parking_and_pois.py --save-raw F

Data (c) OpenStreetMap contributors, ODbL 1.0.
"""

import argparse
import collections
import json
import math
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
OUT = DATA / "osm_parking_and_pois.json"
MIRRORS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
]
USER_AGENT = "osm-parking-fetch/1.0"

AMENITIES = ("restaurant|cafe|bar|pub|fast_food|bank|pharmacy|fuel|clinic|school|cinema|theatre|library|"
             "community_centre|marketplace|ice_cream")
NOT_SURFACE = {"underground", "multi-storey", "rooftop", "street_side", "lane", "on_kerb", "half_on_kerb", "carports",
               "garage_boxes", "sheds"}
# The Hawthorne Fred Meyer block, modelled separately: (x0, x1, z0, z1)
FRED_MEYER = (-185.0, -60.0, -240.0, -145.0)


class LocalProjection:
    """Same series as geo_utils.LocalProjection, which needs numpy; main() checks the two against each other if it can."""

    def __init__(self, lat0, lon0):
        r = math.radians(lat0)
        self.lat0, self.lon0 = lat0, lon0
        self.m_per_lat = 111132.92 - 559.82 * math.cos(2 * r) + 1.175 * math.cos(4 * r)
        self.m_per_lon = 111412.84 * math.cos(r) - 93.5 * math.cos(3 * r)

    def xz(self, lon, lat):
        return round((lon - self.lon0) * self.m_per_lon, 3), round(-(lat - self.lat0) * self.m_per_lat, 3)


def build_query(bbox):
    w, s, e, n = bbox
    return f"""[out:json][timeout:120][bbox:{s},{w},{n},{e}];
(
  way["amenity"="parking"];
  relation["amenity"="parking"];
  nw["name"]["shop"];
  nw["name"]["amenity"~"^({AMENITIES})$"];
  nw["name"]["office"];
  nw["name"]["craft"];
);
out geom;"""


def fetch(query):
    body = urllib.parse.urlencode({"data": query}).encode()
    for attempt in range(3):
        for url in MIRRORS:
            try:
                print(f"  {url} ...", flush=True)
                req = urllib.request.Request(url, data=body, headers={"User-Agent": USER_AGENT})
                with urllib.request.urlopen(req, timeout=150) as r:
                    data = json.loads(r.read())
                # Overpass reports a timeout in "remark" with HTTP 200 and a cut-off result
                if data.get("elements") and "error" not in data.get("remark", ""):
                    return data, url
                print(f"    incomplete: {data.get('remark', 'no elements')}", flush=True)
            except Exception as exc:
                print(f"    failed: {exc}", flush=True)
            time.sleep(3)
        time.sleep(15 * (attempt + 1))
    raise SystemExit("All Overpass mirrors failed; the existing JSON is left as it was.")


def area(ring):
    return 0.5 * sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(ring, ring[1:] + ring[:1]))


def centroid(ring):
    a = area(ring)
    if abs(a) < 1e-6:
        return sum(p[0] for p in ring) / len(ring), sum(p[1] for p in ring) / len(ring)
    ox, oz = ring[0]
    cx = cz = 0.0
    for (x0, z0), (x1, z1) in zip(ring, ring[1:] + ring[:1]):
        x0, z0, x1, z1 = x0 - ox, z0 - oz, x1 - ox, z1 - oz
        k = x0 * z1 - x1 * z0
        cx += (x0 + x1) * k
        cz += (z0 + z1) * k
    return ox + cx / (6 * a), oz + cz / (6 * a)


def inside(p, ring):
    hit = False
    for (x0, z0), (x1, z1) in zip(ring, ring[1:] + ring[:1]):
        if (z0 > p[1]) != (z1 > p[1]) and p[0] < (x1 - x0) * (p[1] - z0) / (z1 - z0) + x0:
            hit = not hit
    return hit


def ring_of(geom, proj):
    pts = []
    for g in geom:
        p = proj.xz(g["lon"], g["lat"]) if g else None
        if p and (not pts or math.dist(p, pts[-1]) > 0.02):
            pts.append(p)
    if len(pts) > 1 and math.dist(pts[0], pts[-1]) <= 0.02:
        pts.pop()
    return pts


def stitch(parts):
    """Joins open relation members end to end into closed rings."""
    parts = [list(p) for p in parts if len(p) >= 2]
    rings = []
    while parts:
        r = parts.pop()
        grown = True
        while grown and math.dist(r[0], r[-1]) > 0.05:
            grown = False
            for i, q in enumerate(parts):
                if math.dist(r[-1], q[0]) < 0.05:
                    r += q[1:]
                elif math.dist(r[-1], q[-1]) < 0.05:
                    r += q[-2::-1]
                else:
                    continue
                parts.pop(i)
                grown = True
                break
        if math.dist(r[0], r[-1]) <= 0.05:
            r.pop()
        if len(r) >= 3:
            rings.append(r)
    return rings


def polygons(el, proj):
    """[(outer, [holes])] for a closed way or multipolygon relation."""
    if el["type"] == "way":
        g = el.get("geometry", [])
        closed = len(g) >= 4 and g[0] == g[-1]
        r = ring_of(g, proj)
        return [(r, [])] if closed and len(r) >= 3 else []
    role = collections.defaultdict(list)
    for m in el.get("members", []):
        if m["type"] == "way" and m.get("geometry"):
            g = m["geometry"]
            pts = [proj.xz(p["lon"], p["lat"]) for p in g if p]
            role["inner" if m.get("role") == "inner" else "outer"].append(pts)
    outers, inners = stitch(role["outer"]), stitch(role["inner"])
    return [(o, [h for h in inners if inside(h[0], o)]) for o in outers]


def category(t):
    for k in ("amenity", "shop", "craft", "office"):
        if t.get(k) and (k != "amenity" or t[k] in AMENITIES.split("|")):
            return f"{k}:{t[k]}"
    return "other"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw")
    ap.add_argument("--save-raw")
    args = ap.parse_args()

    study = json.loads((DATA / "study_area.json").read_text())
    st, bbox = study["station"], study["padded_bbox"]
    proj = LocalProjection(st["lat"], st["lon"])
    try:
        import geo_utils
        ref = geo_utils.LocalProjection(st["lat"], st["lon"])
        assert abs(ref.m_per_lat - proj.m_per_lat) < 1e-6 and abs(ref.m_per_lon - proj.m_per_lon) < 1e-6
    except ImportError:
        pass

    if args.raw:
        raw, source = json.loads(Path(args.raw).read_text()), args.raw
    else:
        raw, source = fetch(build_query(bbox))
        if args.save_raw:
            Path(args.save_raw).write_text(json.dumps(raw))
    elements = raw["elements"]

    lots, pois, skipped = [], [], collections.Counter()
    for el in elements:
        t = el.get("tags", {})
        if t.get("amenity") == "parking" and el["type"] != "node":
            kind = t.get("parking", "")
            if kind in NOT_SURFACE or t.get("location") == "underground" or int_or(t.get("layer"), 0) != 0:
                skipped[kind or "off-ground layer"] += 1
                continue
            for part, (outer, holes) in enumerate(polygons(el, proj)):
                cx, cz = centroid(outer)
                fm = FRED_MEYER[0] <= cx <= FRED_MEYER[1] and FRED_MEYER[2] <= cz <= FRED_MEYER[3]
                lots.append({
                    "id": f"{el['type'][0]}{el['id']}" + (f"_{part}" if part else ""),
                    "name": t.get("name", ""),
                    "operator": t.get("operator", ""),
                    "access": t.get("access", ""),
                    "surface": t.get("surface", ""),
                    "capacity": int_or(t.get("capacity"), 0),
                    "capacity_disabled": int_or(t.get("capacity:disabled"), 0),
                    "x": round(cx, 2), "z": round(cz, 2),
                    "area_m2": round(abs(area(outer)) - sum(abs(area(h)) for h in holes), 1),
                    "is_fred_meyer_hero": fm,
                    "polygon": outer,
                    "holes": holes,
                })
        if t.get("name") and category(t) != "other":
            if el["type"] == "node":
                (x, z), poly = proj.xz(el["lon"], el["lat"]), []
            else:
                parts = polygons(el, proj)
                if not parts:
                    skipped["poi without area"] += 1
                    continue
                poly = max(parts, key=lambda p: abs(area(p[0])))[0]
                x, z = centroid(poly)
            pois.append({
                "name": t["name"], "category": category(t),
                "street": t.get("addr:street", ""), "housenumber": t.get("addr:housenumber", ""),
                "x": round(x, 2), "z": round(z, 2), "polygon": poly,
                "brand": t.get("brand", ""), "cuisine": t.get("cuisine", ""),
                "levels": int_or(t.get("building:levels"), 0), "id": f"{el['type'][0]}{el['id']}",
            })
    lots.sort(key=lambda l: l["id"])
    pois.sort(key=lambda p: (p["street"], p["name"], p["id"]))

    OUT.write_text(json.dumps({
        "attribution": "(c) OpenStreetMap contributors, ODbL 1.0",
        "source": source, "osm_timestamp": raw.get("osm3s", {}).get("timestamp_osm_base", ""),
        "bbox_wsen": bbox, "axes": "Godot metres: x east, z south, origin at Station 9",
        "parking_lots": lots, "pois": pois,
    }, ensure_ascii=False, separators=(",", ":")))

    print(f"{len(lots)} surface lots ({sum(l['is_fred_meyer_hero'] for l in lots)} Fred Meyer), "
          f"{sum(l['area_m2'] for l in lots):,.0f} m2; skipped {dict(skipped)}")
    print(f"{len(pois)} named POIs:", dict(collections.Counter(p["category"].split(":")[0] for p in pois)))
    for s in ("Hawthorne", "Belmont", "Division", "Stark", "Chávez", "Powell", "Glisan"):
        print(f"   {s:<10}{sum(s in p['street'] for p in pois):>4}")
    print(f"-> {OUT} ({OUT.stat().st_size / 1024:.0f} KB)")


def int_or(v, default):
    try:
        return int(v)
    except (TypeError, ValueError):
        return default


if __name__ == "__main__":
    main()
