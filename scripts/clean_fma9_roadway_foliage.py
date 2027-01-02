#!/usr/bin/env python3
"""
Clean roadway-intrusive foliage (trees, bushes, hedges, flowers, bark beds, grass tufts)
from godot_sim/data/sim_v4_instances.json using exact City of Portland OSM road centerlines
(data/osm_fma9.json) while preserving real planted traffic-calming circles and PBOT islands.

Usage:
    python3 scripts/clean_fma9_roadway_foliage.py [--dry-run]
"""
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INST_PATH = ROOT / "godot_sim" / "data" / "sim_v4_instances.json"
OSM_PATH = ROOT / "data" / "osm_fma9.json"

LAT0, LON0 = 45.510639853548, -122.62234398286
_R = math.radians(LAT0)
K_LAT = 111132.92 - 559.82 * math.cos(2.0 * _R) + 1.175 * math.cos(4.0 * _R)
K_LON = 111412.84 * math.cos(_R) - 93.5 * math.cos(3.0 * _R)


def xz(lon: float, lat: float) -> tuple[float, float]:
    return (lon - LON0) * K_LON, -(lat - LAT0) * K_LAT


# Realistic paved carriageway half-widths (curb-to-curb / 2, minus 0.35m trunk radius margin)
HW_HALF_W = {
    "trunk": 7.5,
    "primary": 6.8,
    "secondary": 5.8,
    "tertiary": 4.8,
    "residential": 3.8,
    "unclassified": 3.6,
    "living_street": 3.0,
}


def load_islands() -> list[tuple[float, float, float]]:
    """Return (cx, cz, radius) discs for real planted PBOT calming circles and islands."""
    discs: list[tuple[float, float, float]] = []
    for rel in [
        "data/traffic_calming_circles.geojson",
        "data/traffic_calming_islands.geojson",
        "data/pbot_islands.geojson",
    ]:
        p = ROOT / rel
        if not p.exists():
            continue
        gj = json.loads(p.read_text())
        for ft in gj.get("features", []):
            g = ft.get("geometry") or {}
            gt = g.get("type")
            coords = g.get("coordinates")
            if not coords:
                continue
            pts = []
            if gt == "Point":
                pts = [xz(coords[0], coords[1])]
                discs.append((pts[0][0], pts[0][1], 4.2))
                continue
            elif gt == "LineString":
                pts = [xz(c[0], c[1]) for c in coords]
            elif gt == "Polygon":
                pts = [xz(c[0], c[1]) for c in coords[0]]
            elif gt == "MultiPolygon":
                for poly in coords:
                    pts.extend(xz(c[0], c[1]) for c in poly[0])
            if pts:
                cx = sum(q[0] for q in pts) / len(pts)
                cz = sum(q[1] for q in pts) / len(pts)
                rad = max(2.2, max(math.hypot(q[0] - cx, q[1] - cz) for q in pts))
                discs.append((cx, cz, min(rad, 14.0)))
    return discs


def load_road_grid():
    osm = json.loads(OSM_PATH.read_text())
    nodes = {
        e["id"]: xz(e["lon"], e["lat"])
        for e in osm.get("elements", [])
        if e.get("type") == "node"
    }
    grid: dict[tuple[int, int], list[tuple[float, float, float, float, float]]] = {}
    seg_count = 0
    for e in osm.get("elements", []):
        if e.get("type") != "way":
            continue
        tags = e.get("tags", {})
        hw = tags.get("highway", "")
        if hw not in HW_HALF_W:
            continue
        hw_w = HW_HALF_W[hw]
        pts = [nodes[nid] for nid in e.get("nodes", []) if nid in nodes]
        for i in range(len(pts) - 1):
            ax, az = pts[i]
            bx, bz = pts[i + 1]
            if max(abs(ax), abs(az), abs(bx), abs(bz)) > 2600:
                continue
            seg = (ax, az, bx, bz, hw_w)
            seg_count += 1
            x0, x1 = min(ax, bx) - hw_w, max(ax, bx) + hw_w
            z0, z1 = min(az, bz) - hw_w, max(az, bz) + hw_w
            for gx in range(int(math.floor(x0 / 60)), int(math.floor(x1 / 60)) + 1):
                for gz in range(int(math.floor(z0 / 60)), int(math.floor(z1 / 60)) + 1):
                    grid.setdefault((gx, gz), []).append(seg)
    return grid, seg_count


def pt_seg_d(px: float, pz: float, ax: float, az: float, bx: float, bz: float) -> float:
    dx, dz = bx - ax, bz - az
    l2 = dx * dx + dz * dz
    t = 0.0 if l2 < 1e-6 else max(0.0, min(1.0, ((px - ax) * dx + (pz - az) * dz) / l2))
    return math.hypot(px - (ax + t * dx), pz - (az + t * dz))


def main() -> int:
    dry_run = "--dry-run" in sys.argv
    inst = json.loads(INST_PATH.read_text())
    grid, seg_count = load_road_grid()
    islands = load_islands()
    island_grid: dict[tuple[int, int], list[tuple[float, float, float]]] = {}
    for cx, cz, rad in islands:
        for gx in range(int(math.floor((cx - rad) / 60)), int(math.floor((cx + rad) / 60)) + 1):
            for gz in range(int(math.floor((cz - rad) / 60)), int(math.floor((cz + rad) / 60)) + 1):
                island_grid.setdefault((gx, gz), []).append((cx, cz, rad))

    def on_island(px: float, pz: float) -> bool:
        for cx, cz, rad in island_grid.get((int(math.floor(px / 60)), int(math.floor(pz / 60))), ()):
            if math.hypot(px - cx, pz - cz) <= rad:
                return True
        return False

    def in_roadway(px: float, pz: float, inset: float = 0.35) -> bool:
        if on_island(px, pz):
            return False
        for ax, az, bx, bz, hw_w in grid.get((int(math.floor(px / 60)), int(math.floor(pz / 60))), ()):
            if pt_seg_d(px, pz, ax, az, bx, bz) < hw_w - inset:
                return True
        return False

    keys = [
        ("conifers", 0.25),
        ("broadleaves", 0.25),
        ("bushes", 0.35),
        ("flowers_white", 0.35),
        ("flowers_color", 0.35),
        ("hedges_boxwood", 0.35),
        ("hedges_arborvitae", 0.35),
        ("bark_beds", 0.35),
        ("grass_tufts", 0.35),
    ]
    total_removed = 0
    print(f"Loaded {seg_count} OSM roadway segments & {len(islands)} PBOT planted islands/circles.")
    for k, inset in keys:
        arr = inst.get(k)
        if not isinstance(arr, list):
            continue
        kept = []
        removed = 0
        for item in arr:
            if not isinstance(item, list) or len(item) < 2:
                kept.append(item)
                continue
            px, pz = float(item[0]), float(item[1])
            if in_roadway(px, pz, inset):
                removed += 1
            else:
                kept.append(item)
        total_removed += removed
        print(f"  {k:20s}: removed {removed:4d} roadway intrusions ({len(arr):5d} -> {len(kept):5d})")
        if not dry_run:
            inst[k] = kept

    print(f"TOTAL roadway foliage intrusions removed: {total_removed}")
    if not dry_run and total_removed > 0:
        INST_PATH.write_text(json.dumps(inst, separators=(",", ":")))
        print(f"Wrote cleaned {INST_PATH} ({INST_PATH.stat().st_size / 1e6:.2f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
