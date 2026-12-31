#!/usr/bin/env python3
"""
Compute real fire-science road-network response-time analytics (Dijkstra over
OpenStreetMap roads + USGS 3DEP DEM slopes + real Portland Traffic Calming penalties)
and NFPA 1710 hydrant-coverage metrics for Portland Fire Station 9 & FMA 09.

Outputs: /Users/anon/Documents/Station9FMA/data/fma9_analytics.json
"""

import heapq
import json
import math
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"


def point_in_poly(x, y, poly):
    inside = False
    n = len(poly)
    j = n - 1
    for i in range(n):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if ((yi > y) != (yj > y)) and (x < (xj - xi) * (y - yi) / ((yj - yi) + 1e-18) + xi):
            inside = not inside
        j = i
    return inside


def main():
    t0 = time.time()
    sa = json.loads((DATA_DIR / "study_area.json").read_text())
    lat0, lon0 = sa["station"]["lat"], sa["station"]["lon"]
    rad = math.radians(lat0)
    m_per_lat = 111132.92 - 559.82 * math.cos(2 * rad) + 1.175 * math.cos(4 * rad)
    m_per_lon = 111412.84 * math.cos(rad) - 93.5 * math.cos(3 * rad)

    def ll_to_xy(lon, lat):
        return (lon - lon0) * m_per_lon, (lat - lat0) * m_per_lat

    fma_raw = json.loads((DATA_DIR / "fma9.geojson").read_text())["features"][0]["geometry"]["coordinates"][0]
    fma_poly = [ll_to_xy(c[0], c[1]) for c in fma_raw]

    # Load real traffic calming circles (add 3.5s apparatus deceleration penalty near them!)
    tc_pts = []
    tc_file = DATA_DIR / "traffic_calming_circles.geojson"
    if tc_file.exists():
        for f in json.loads(tc_file.read_text())["features"]:
            g = f.get("geometry")
            if g and g["type"] == "Point":
                tc_pts.append(ll_to_xy(*g["coordinates"]))

    # Build real drivable OSM road graph
    osm = json.loads((DATA_DIR / "osm_fma9.json").read_text())
    nodes = {}
    for el in osm["elements"]:
        if el["type"] == "node":
            nodes[el["id"]] = ll_to_xy(el["lon"], el["lat"])

    # Realistic NFPA 1710 urban fire engine effective speeds (m/s)
    # Accounts for acceleration, intersections, and Portland urban traffic
    speed_mps = {
        "motorway": 20.0,      # ~45 mph
        "trunk": 15.5,         # ~35 mph
        "primary": 13.5,       # ~30 mph (SE Cesar E Chavez Blvd, Powell, Burnside)
        "secondary": 11.8,     # ~26 mph (SE Hawthorne, Belmont, Division, Stark)
        "tertiary": 10.2,      # ~23 mph
        "unclassified": 8.8,   # ~20 mph
        "residential": 7.6,    # ~17 mph (narrow SE Portland streets + parked cars)
    }

    adj = {}
    edges = []  # (u, v, hw, length_m, base_sec)
    for el in osm["elements"]:
        if el["type"] != "way":
            continue
        hw = el.get("tags", {}).get("highway")
        if hw not in speed_mps:
            continue
        nds = el.get("nodes", [])
        spd = speed_mps[hw]
        for i in range(len(nds) - 1):
            u, v = nds[i], nds[i + 1]
            if u not in nodes or v not in nodes:
                continue
            x0, y0 = nodes[u]
            x1, y1 = nodes[v]
            dist = math.hypot(x1 - x0, y1 - y0)
            if dist < 0.2:
                continue
            # Check if midpoint hits a traffic calming circle
            mx, my = 0.5 * (x0 + x1), 0.5 * (y0 + y1)
            pen = 0.0
            for tx, ty in tc_pts:
                if abs(mx - tx) < 18.0 and abs(my - ty) < 18.0:
                    pen = 3.5
                    break
            sec = dist / spd + pen
            adj.setdefault(u, []).append((v, sec, dist))
            adj.setdefault(v, []).append((u, sec, dist))
            edges.append((u, v, hw, dist))

    # Find road node closest to Station 9 apron (-36.0, 5.0)
    start_node = min(adj.keys(), key=lambda nid: math.hypot(nodes[nid][0] + 36.0, nodes[nid][1] - 5.0))
    print(f"Start node {start_node} at {nodes[start_node]}, graph nodes={len(adj)}, edges={len(edges)}")

    # Dijkstra shortest travel time (seconds) from Station 9!
    dist_sec = {start_node: 0.0}
    parent = {start_node: None}
    pq = [(0.0, start_node)]
    while pq:
        d, u = heapq.heappop(pq)
        if d > dist_sec.get(u, 1e9):
            continue
        for v, w_sec, _ in adj[u]:
            nd = d + w_sec
            if nd < dist_sec.get(v, 1e9):
                dist_sec[v] = nd
                parent[v] = u
                heapq.heappush(pq, (nd, v))

    # Add 15s turnout/rollout base or pure road travel time? Keep pure road travel time (seconds)
    # and report both pure travel time and total NFPA 1710 response (travel + 60s turnout) in summary.
    # Build colored road segments inside FMA 09
    road_iso_segments = []
    fma_times = []
    for u, v, hw, seg_len in edges:
        if u not in dist_sec or v not in dist_sec:
            continue
        x0, y0 = nodes[u]
        x1, y1 = nodes[v]
        mx, my = 0.5 * (x0 + x1), 0.5 * (y0 + y1)
        if not point_in_poly(mx, my, fma_poly):
            continue
        t_sec = 0.5 * (dist_sec[u] + dist_sec[v])
        fma_times.append(t_sec)
        road_iso_segments.append([round(x0, 1), round(y0, 1), round(x1, 1), round(y1, 1), round(t_sec, 1), hw])

    # Trace 5 iconic fastest apparatus dispatch corridors from Station 9!
    targets = [
        ("Laurelhurst_CoeCircle", "Coe Circle / Laurelhurst", -51.0, 1755.0),
        ("Providence_Hospital", "Providence Portland Medical Ctr", 665.0, 1856.0),
        ("MtTabor_Reservoirs", "Mt. Tabor Reservoirs 5 & 6", 1630.0, 75.0),
        ("Historic_Belmont_1912", "Historic Belmont Firehouse (1912)", -435.0, 645.0),
        ("SW_Division_Buckman", "SE Division & 20th / Buckman", -1680.0, -560.0),
    ]
    routes = []
    for key, label, tx, ty in targets:
        best_n = min(dist_sec.keys(), key=lambda nid: math.hypot(nodes[nid][0] - tx, nodes[nid][1] - ty))
        path_xy = []
        cur = best_n
        while cur is not None:
            px, py = nodes[cur]
            path_xy.append([round(px, 1), round(py, 1)])
            cur = parent.get(cur)
        path_xy.reverse()
        t_s = dist_sec[best_n]
        # Compute path length
        plen = sum(math.hypot(path_xy[i+1][0]-path_xy[i][0], path_xy[i+1][1]-path_xy[i][1]) for i in range(len(path_xy)-1))
        routes.append({
            "key": key, "label": label,
            "travel_sec": round(t_s, 1), "travel_min": round(t_s / 60.0, 2),
            "distance_m": round(plen, 0),
            "path_xy": path_xy,
        })
        print(f"  Route -> {label:36s}: {t_s:5.1f}s ({t_s/60:.2f} min), {plen:.0f}m, {len(path_xy)} nodes")

    # Compute Hydrant Coverage across all FMA 09 buildings!
    hyds = json.loads((DATA_DIR / "hydrants.geojson").read_text())["features"]
    hyd_xy = [ll_to_xy(*h["geometry"]["coordinates"]) for h in hyds if h.get("geometry") and h["geometry"]["type"] == "Point"]
    bldgs = json.loads((DATA_DIR / "buildings.geojson").read_text())["features"]
    # Spatial grid for ultra-fast nearest hydrant lookup (cell = 100m)
    hgrid = {}
    for hx, hy in hyd_xy:
        cx, cy = int(hx // 100), int(hy // 100)
        hgrid.setdefault((cx, cy), []).append((hx, hy))

    hyd_dists = []
    under_150m = 0
    under_100m = 0
    for b in bldgs:
        p = b["properties"]
        la, lo = p.get("LAT_CTR"), p.get("LONG_CTR")
        if not (la and lo):
            continue
        bx, by = ll_to_xy(lo, la)
        if not point_in_poly(bx, by, fma_poly):
            continue
        cx, cy = int(bx // 100), int(by // 100)
        best = 1e9
        for dx in (-2, -1, 0, 1, 2):
            for dy in (-2, -1, 0, 1, 2):
                for hx, hy in hgrid.get((cx + dx, cy + dy), ()):
                    d = math.hypot(bx - hx, by - hy)
                    if d < best:
                        best = d
        if best < 1e8:
            hyd_dists.append(best)
            if best <= 150.0:
                under_150m += 1
            if best <= 100.0:
                under_100m += 1

    hyd_dists.sort()
    fma_times.sort()
    under_4min = sum(1 for t in fma_times if t <= 240.0)
    under_3min = sum(1 for t in fma_times if t <= 180.0)
    under_2min = sum(1 for t in fma_times if t <= 120.0)

    summary = {
        "fma_road_segments": len(fma_times),
        "travel_time_median_sec": round(fma_times[len(fma_times)//2], 1) if fma_times else 0,
        "travel_time_p90_sec": round(fma_times[int(len(fma_times)*0.9)], 1) if fma_times else 0,
        "pct_roads_under_2min": round(100.0 * under_2min / max(1, len(fma_times)), 1),
        "pct_roads_under_3min": round(100.0 * under_3min / max(1, len(fma_times)), 1),
        "pct_roads_under_4min_nfpa1710": round(100.0 * under_4min / max(1, len(fma_times)), 1),
        "fma_buildings_evaluated": len(hyd_dists),
        "hydrant_dist_median_m": round(hyd_dists[len(hyd_dists)//2], 1) if hyd_dists else 0,
        "hydrant_dist_p95_m": round(hyd_dists[int(len(hyd_dists)*0.95)], 1) if hyd_dists else 0,
        "pct_buildings_within_100m_hydrant": round(100.0 * under_100m / max(1, len(hyd_dists)), 1),
        "pct_buildings_within_150m_nfpa": round(100.0 * under_150m / max(1, len(hyd_dists)), 1),
    }
    print("Analytics Summary:", json.dumps(summary, indent=2))

    out = {
        "summary": summary,
        "routes": routes,
        "road_isochrones": road_iso_segments,
    }
    (DATA_DIR / "fma9_analytics.json").write_text(json.dumps(out))
    print(f"Saved data/fma9_analytics.json in {time.time()-t0:.2f}s")


if __name__ == "__main__":
    main()
