#!/usr/bin/env python3
"""
Waves MAP-AUDIT-1 and MAP-AUDIT-4: FMA 09 placement sanitizer and verifier.

Finds every hydrant, pole, streetlight, sign, TriMet stop, bike rack, prop, tree and yard plant that stands inside a
surveyed building, a hero landmark footprint or a street driving lane, then
  * slides street infrastructure out to the nearest clear curb / sidewalk spot (max 14 m, dropped if there is none), and
  * removes racks, props, trees and yard plants.
Stage 2 (MAP-AUDIT-4, polish()) then works on what is left:
  * drops stacked trees, streetlights, racks, lids and wall panels, and puts 13 off-grade trees on the DEM,
  * slides the lighter of two items that stand in each other along the sidewalk, and water meter lids out of houses,
  * moves picnic tables out of Firwood Lake and the dispatch targets in front of their buildings (DISPATCH_POINTS).
A second --apply changes nothing. gas_meters and electric_meters are never touched: the game indexes them by row.

Usage:
    python3 scripts/audit_and_sanitize_fma9_placements.py                     # dry run: BEFORE / AFTER table only
    python3 scripts/audit_and_sanitize_fma9_placements.py --apply --verify    # write the three JSONs, then re-check them
    python3 scripts/audit_and_sanitize_fma9_placements.py --verify            # only check what is on disk (exit 1 on overlap)

Coordinates: LocalProjection.ll_to_xy(lon, lat) -> (east, north); Godot x = east, z = -north. Everything below is (x, z).
godot_sim/data/ is gitignored, so --apply copies the originals to --backup-dir before it writes anything.
Needs numpy only. --verify uses its own scalar geometry, not the numpy code that chose the new positions.
"""
import argparse
import collections
import datetime as dt
import json
import math
import os
import re
import sys
import tempfile
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from geo_utils import LocalProjection  # noqa: E402

DATA = ROOT / "data"
V4_PATH = ROOT / "godot_sim/data/sim_v4_instances.json"
RT_PATH = ROOT / "godot_sim/data/sim_runtime.json"
PROPS_PATH = ROOT / "godot_sim/data/living_city_props.json"
HERO_GD = ROOT / "godot_sim/scripts/portland_v16_hero_landmarks.gd"
LANDMARKS_GD = ROOT / "godot_sim/scripts/portland_landmarks_v11.gd"
LAURELHURST_PATH = ROOT / "godot_sim/data/laurelhurst_park_hero.json"
FRED_MEYER_GD = ROOT / "godot_sim/scripts/portland_hero_landmarks.gd"

STATION9_RECT = (-26.0, -15.0, 31.0, 26.0)
# Station 9 apron + Chavez KEEP CLEAR box (build_v6 _in_st9_hero_pad): nothing is ever relocated into it
STATION9_PAD = (-44.5, -17.5, 18.5, 16.5)

# Curb-to-curb half widths of the road mesh the game really draws (build_v6 RoadClearanceIndex.HALF_W)
ROAD_HALF_W = {
    "primary": 7.35, "primary_link": 5.50, "secondary": 6.15, "secondary_link": 4.80, "tertiary": 5.35,
    "tertiary_link": 4.40, "residential": 4.55, "unclassified": 4.55, "living_street": 4.00,
}
SERVICE_HALF_W = 2.60       # Driveways & alleys: not a street lane, but relocated items avoid them when they can
LANE_INSET = 0.35           # In a lane = closer to the centerline than half width - 0.35 m

INFRA = ("hydrants_3d", "power_poles", "streetlights", "signs_stop", "signs_speed20", "signs_pedbike",
         "signs_streetname", "trimet_stops", "trimet_poles")
INFRA_MARGIN = 0.65
# Removed rather than moved: layer -> (wall margin, hero rect padding)
CULL = {
    "bike_racks": (0.55, 1.4),
    "conifers": (1.1, 0.0), "broadleaves": (1.1, 0.0),
    "bushes": (0.30, 0.0), "flowers_white": (0.30, 0.0), "flowers_color": (0.30, 0.0), "flowers": (0.30, 0.0),
    "hedges_boxwood": (0.30, 0.0), "hedges_arborvitae": (0.30, 0.0), "bark_beds": (0.30, 0.0), "grass_tufts": (0.30, 0.0),
}
PROP_RULE = (0.55, 1.4)
# build_v8_living_city_props.py stands these against house walls on purpose (footprint checked to stay outside the wall):
# 0.55 m would delete ~1,600 valid props, so they only have to be outside. --strict-prop-margin applies 0.55 m to them too.
WALL_PROPS = ("bin_garbage_gray", "bin_recycle_blue", "bin_compost_green", "potted_plant_terracotta")
# Layers outside this task's scope: counted for information, never changed
INFO_ONLY = ("signals", "signal_gantries", "water_meters", "fences_picket_red", "fences_cedar_wire", "fences_cedar",
             "fences_chainlink", "retaining_walls", "arbors_red")

DUP_M = 0.65                # Same-layer infrastructure closer than this is a stacked duplicate
SPACING_M = 1.0             # A relocated item keeps this far from others of its layer ...
CROSS_SPACING_M = 0.7       # ... and this far from every other pole, sign, rack and trunk
MAX_MOVE_M = 14.0
WALL_CLEAR_M = 0.75         # Relocated items stand at least this far outside walls and hero rects
CURB_CLEAR_M = 0.45         # ... and this far behind the curb line
SIDEWALK_M = 2.8            # Curb line to the back of the planting strip / sidewalk
HYDRANT_LIFT = 0.14         # hydrants_3d y = hydrants y + sidewalk height

# ---- stage 2 (MAP-AUDIT-4)
CROSS_M = 0.70              # Two different fixtures closer than this stand in each other
APART_M = 0.85              # A moved item ends up at least this far from everything
LID_SINK_M = 0.30           # A water meter lid may be this deep in a surveyed wall (survey noise)
TREE_TWIN_M = 0.70
SIGNS = ("signs_stop", "signs_speed20", "signs_pedbike", "signs_streetname")
# Lightest first: of two items in conflict the lighter one moves. Poles carry wires, hydrants are surveyed, gantries hold
# signals, so those stay. Layers of weight FIXED are only obstacles.
WEIGHT = {"water_meters": 0, "bike_racks": 1, **dict.fromkeys(SIGNS, 2), "conifers": 3, "broadleaves": 3, "streetlights": 4}
FIXED = 9
OBSTACLES = ("hydrants_3d", "power_poles", "trimet_poles", "signal_gantries", "trimet_stops", "gas_meters", "electric_meters")
OBSTACLE_PROPS = ("trash_can_city", "mailbox_usps_blue", "mailbox_porch_post", "little_free_library", "picnic_table_park",
                  "cafe_table_umbrella", "bbq_grill_charcoal", "ac_condenser_unit")
# (layer, x, z) of the trees more than 0.65 m off both the DEM and the drawn ground (MAP-AUDIT-3, full run). The other
# trees that differ from the DEM sit on the drawn ground and are right as they are.
OFF_GRADE_TREES = (
    ("broadleaves", 1899.4, -169.5), ("broadleaves", 1900.7, -162.7), ("broadleaves", 491.9, 1593.8),
    ("broadleaves", 1850.3, -53.4), ("broadleaves", 1849.3, -77.0), ("broadleaves", 1848.5, -73.3),
    ("broadleaves", 1850.4, -80.0), ("broadleaves", 1875.7, -313.3), ("broadleaves", 1876.8, -308.5),
    ("conifers", 540.9, 1509.9), ("conifers", 1848.7, -49.8), ("conifers", 1850.3, -53.4), ("conifers", 1960.2, -420.4))
TABLE_SHORE_M = 2.5         # Picnic table centre to the water's edge
# Dispatch target -> clear point in front of it. Desktop FIRE calls burn at exactly this point, so it is the entrance or
# street facade where there is one, never the middle of the building or of the street.
DISPATCH_POINTS = {
    "Providence Portland Medical Ctr": (740.4, -1846.1), "Mt. Tabor Reservoirs 5 & 6": (1592.7, -120.9),
    "Historic Belmont Firehouse (1912)": (-435.0, -638.5), "SE Division & 20th / Buckman": (-1776.2, 653.6),
    "Richmond Elementary": (168.5, 461.0), "Sunnyside Environmental": (-510.4, -422.0),
    "Laurelhurst": (187.5, -2031.5), "Glencoe Elementary": (918.1, -725.9), "Belmont Academy": (-94.2, -653.9),
    "Trillium Family Services - Parry Center SCIP": (-469.5, 1467.0), "Western Seminary": (1234.3, -160.0),
    "Parry Center for Children (DART)": (-546.3, 1466.3),
    "Fuel / HazMat #1": (-4.0, 1463.7), "Fuel / HazMat #2": (-31.1, 690.0), "Fuel / HazMat #3": (-65.4, -623.5),
    "Life Safety Care Facility #1": (-545.4, 113.4), "Life Safety Care Facility #2": (-1007.6, -1286.7),
    "Life Safety Care Facility #3": (-1509.2, -477.8), "Life Safety Care Facility #4": (509.6, -1374.6),
    "Life Safety Care Facility #5": (-1673.3, -258.4), "Life Safety Care Facility #6": (1059.2, 451.1),
    "Life Safety Care Facility #7": (170.0, 956.2),
}
# Street routes whose end has to change too: name -> (last old vertex that stays, vertices added before the target)
DISPATCH_TAILS = {
    "Historic Belmont Firehouse (1912)": ((-333.6, -645.0), [[-435.0, -645.3]]),
    "SE Division & 20th / Buckman": ((-1659.1, 647.0), [
        [-1668.2, 647.1], [-1692.7, 646.9], [-1723.3, 646.9], [-1732.5, 646.8], [-1739.4, 646.8], [-1745.6, 646.7],
        [-1776.2, 646.6]]),
}
DIVISION_20TH = (-1776.2, 646.6)        # OSM node of the crossing

CELL = 24.0
SEARCH_CELL = 48.0


def cells(x0, z0, x1, z1, size):
    for i in range(math.floor(x0 / size), math.floor(x1 / size) + 1):
        for j in range(math.floor(z0 / size), math.floor(z1 / size) + 1):
            yield i, j


def seg_dist(x, z, ax, az, bx, bz):
    dx, dz = bx - ax, bz - az
    l2 = dx * dx + dz * dz
    t = 0.0 if l2 < 1e-12 else max(0.0, min(1.0, ((x - ax) * dx + (z - az) * dz) / l2))
    return math.hypot(x - ax - t * dx, z - az - t * dz)


def in_ring(x, z, ring):
    inside = False
    ax, az = ring[-1]
    for bx, bz in ring:
        if (az > z) != (bz > z) and x < (ax - bx) * (z - bz) / (az - bz) + bx:
            inside = not inside
        ax, az = bx, bz
    return inside


def parse_rects(text):
    num = r"\s*(-?\d+(?:\.\d+)?)\s*"
    return [tuple(map(float, m)) for m in re.findall(r"Rect2\(" + ",".join([num] * 4) + r"\)", text)]


def gd_const(path, name):
    """Source text of a `const NAME ... = [ ... ]` array, brackets matched."""
    src = path.read_text()
    start = src.index("= [", src.index("const " + name)) + 2
    depth = 0
    for i in range(start, len(src)):
        depth += {"[": 1, "]": -1}.get(src[i], 0)
        if depth == 0:
            return src[start:i + 1]
    raise ValueError(f"{name} in {path.name} is not closed")


class World:
    """Surveyed buildings, hero rects, streets, traffic islands and the DEM, in Godot (x, z)."""

    def __init__(self, dem):
        loc = json.loads((DATA / "station9_location.json").read_text())
        proj = LocalProjection(loc["lat"], loc["lon"])

        def xz(c):
            e, n = proj.ll_to_xy(c[0], c[1])
            return e, -n

        def polygons(path):
            for f in json.loads(path.read_text())["features"]:
                g = f.get("geometry") or {}
                polys = {"Polygon": [g.get("coordinates")], "MultiPolygon": g.get("coordinates")}.get(g.get("type"), [])
                for p in polys:
                    yield (f.get("properties") or {}), [[xz(c) for c in ring] for ring in p]

        self.dem = dem
        self.xz = xz
        self.bld, self.bld_addr = [], []
        self.bld_grid = collections.defaultdict(list)
        for props, rings in polygons(DATA / "buildings.geojson"):
            self._index(self.bld_grid, rings[0], len(self.bld), 1.5)
            self.bld.append(rings)
            self.bld_addr.append(props.get("BLDG_ADDR"))

        specs = parse_rects(gd_const(HERO_GD, "HERO_SPECS"))
        fred = parse_rects(gd_const(FRED_MEYER_GD, "SHELL_CUTS"))
        if len(specs) < 100 or not fred:
            raise SystemExit("Hero rects could not be read from the GDScript sources")
        self.spec_rect_count = len(specs)
        self.rects = [r for r in dict.fromkeys(specs + fred + [STATION9_RECT]) if r[2] > 0.0 and r[3] > 0.0]
        self.rect_grid = collections.defaultdict(list)
        for i, (x, z, w, d) in enumerate(self.rects):
            for c in cells(x - 1.5, z - 1.5, x + w + 1.5, z + d + 1.5, CELL):
                self.rect_grid[c].append(i)

        osm = json.loads((DATA / "osm_fma9.json").read_text())["elements"]
        nodes = {e["id"]: xz((e["lon"], e["lat"])) for e in osm if e["type"] == "node"}
        self.roads = []      # (ax, az, bx, bz, half width, is_service)
        self.road_grid = collections.defaultdict(list)
        for e in osm:
            hw = (e.get("tags") or {}).get("highway") if e["type"] == "way" else None
            half = SERVICE_HALF_W if hw == "service" else ROAD_HALF_W.get(hw)
            if half is None:
                continue
            pts = [nodes[n] for n in e["nodes"] if n in nodes]
            for (ax, az), (bx, bz) in zip(pts, pts[1:]):
                for c in cells(min(ax, bx) - half, min(az, bz) - half, max(ax, bx) + half, max(az, bz) + half, CELL):
                    self.road_grid[c].append(len(self.roads))
                self.roads.append((ax, az, bx, bz, half, hw == "service"))

        # Planted traffic circles and raised medians stand in the street but are not driving lane
        self.islands = []
        self.island_grid = collections.defaultdict(list)
        for name in ("traffic_calming_circles", "pbot_islands"):
            for _props, rings in polygons(DATA / f"{name}.geojson"):
                self._index(self.island_grid, rings[0], len(self.islands), 0.0)
                self.islands.append(rings[0])
        self._near_cache = {}

    @staticmethod
    def _index(grid, ring, idx, pad):
        xs, zs = [p[0] for p in ring], [p[1] for p in ring]
        for c in cells(min(xs) - pad, min(zs) - pad, max(xs) + pad, max(zs) + pad, CELL):
            grid[c].append(idx)

    # -- scalar tests: detection and --verify -------------------------------------------------------------------------
    def hit_building(self, x, z, margin):
        """'inside', 'wall' (within margin of a wall) or ''. A courtyard (polygon hole) is outside."""
        near = ""
        for i in self.bld_grid.get((math.floor(x / CELL), math.floor(z / CELL)), ()):
            rings = self.bld[i]
            if sum(in_ring(x, z, r) for r in rings) % 2:
                return "inside"
            if margin > 0.0 and not near and any(
                    seg_dist(x, z, *r[k - 1], *r[k]) < margin for r in rings for k in range(len(r))):
                near = "wall"
        return near

    def hit_hero(self, x, z, pad):
        for i in self.rect_grid.get((math.floor(x / CELL), math.floor(z / CELL)), ()):
            rx, rz, w, d = self.rects[i]
            if rx - pad <= x <= rx + w + pad and rz - pad <= z <= rz + d + pad:
                return True
        return False

    def on_island(self, x, z):
        return any(in_ring(x, z, self.islands[i])
                   for i in self.island_grid.get((math.floor(x / CELL), math.floor(z / CELL)), ()))

    def hit_lane(self, x, z):
        for i in self.road_grid.get((math.floor(x / CELL), math.floor(z / CELL)), ()):
            ax, az, bx, bz, half, service = self.roads[i]
            if not service and seg_dist(x, z, ax, az, bx, bz) < half - LANE_INSET:
                return not self.on_island(x, z)
        return False

    def curb_gap(self, x, z):
        """Metres behind the nearest curb line (negative on the roadway), 99 if no street is near."""
        return min((seg_dist(x, z, *self.roads[i][:4]) - self.roads[i][4]
                    for i in self.road_grid.get((math.floor(x / CELL), math.floor(z / CELL)), ()) if not self.roads[i][5]), default=99.0)

    def wall_depth(self, x, z):
        """Metres behind the nearest wall for a point inside a building, else 0."""
        depth = 0.0
        for i in self.bld_grid.get((math.floor(x / CELL), math.floor(z / CELL)), ()):
            rings = self.bld[i]
            if sum(in_ring(x, z, r) for r in rings) % 2:
                depth = max(depth, min(seg_dist(x, z, *r[k - 1], *r[k]) for r in rings for k in range(len(r))))
        return depth

    def reason(self, x, z, margin, pad):
        b = self.hit_building(x, z, margin)
        if b == "inside":
            return "inside"
        if self.hit_hero(x, z, pad):
            return "hero"
        return b or ("lane" if self.hit_lane(x, z) else "")

    def dem_y(self, x, z):
        """Same bilinear sample as world_data.gd _sample_dem()."""
        d = self.dem
        nx, ny, h = d["nx"], d["ny"], d["heights"]
        fx = min(max((x - d["xmin"]) / (d["xmax"] - d["xmin"]) * (nx - 1), 0.0), nx - 1.001)
        fz = min(max((-z - d["ymin"]) / (d["ymax"] - d["ymin"]) * (ny - 1), 0.0), ny - 1.001)
        i, j = int(fx), int(fz)
        tx, tz = fx - i, fz - j
        a = h[j * nx + i] * (1 - tx) + h[j * nx + i + 1] * tx
        b = h[(j + 1) * nx + i] * (1 - tx) + h[(j + 1) * nx + i + 1] * tx
        return a * (1 - tz) + b * tz

    # -- numpy search for a new spot ----------------------------------------------------------------------------------
    def _near(self, x, z):
        """Everything that can matter to a search disc around (x, z)."""
        key = (math.floor(x / SEARCH_CELL), math.floor(z / SEARCH_CELL))
        if key not in self._near_cache:
            r = MAX_MOVE_M + 12.0
            box = (key[0] * SEARCH_CELL - r, key[1] * SEARCH_CELL - r,
                   (key[0] + 1) * SEARCH_CELL + r, (key[1] + 1) * SEARCH_CELL + r)
            self._near_cache[key] = tuple(
                sorted({i for c in cells(*box, CELL) for i in grid.get(c, ())})
                for grid in (self.bld_grid, self.rect_grid, self.road_grid))
        return self._near_cache[key]

    def find_clear_spot(self, x, z, blockers, wall_min=WALL_CLEAR_M, hero_min=WALL_CLEAR_M, along=False):
        """
        Best clear spot within MAX_MOVE_M on a 0.2 m lattice, or None. With a sidewalk in reach the item goes to it (the
        pull outweighs the longer move), so no hydrant ends up on a porch or in a back yard; otherwise just past the wall.
        blockers: [(x, z, min distance)]. along=True keeps the item's own distance to the curb: it slides along the
        sidewalk instead of across it (an item that is not near a street just takes the shortest way).
        """
        n = int(MAX_MOVE_M / 0.2)
        ox, oz = np.meshgrid(np.arange(-n, n + 1) * 0.2, np.arange(-n, n + 1) * 0.2)
        px, pz = np.round(round(x, 1) + ox.ravel(), 1), np.round(round(z, 1) + oz.ravel(), 1)
        move = np.hypot(px - x, pz - z)
        ok = move <= MAX_MOVE_M
        x0, z0, x1, z1 = STATION9_PAD
        ok &= ~((px >= x0) & (px <= x1) & (pz >= z0) & (pz <= z1))
        for bx, bz, r in blockers:
            ok &= np.hypot(px - bx, pz - bz) >= r
        px, pz, move = px[ok], pz[ok], move[ok]
        blds, rects, roads = self._near(x, z)

        def seg_np(ax, az, bx, bz):
            dx, dz = bx - ax, bz - az
            l2 = dx * dx + dz * dz
            t = 0.0 if l2 < 1e-12 else np.clip(((px - ax) * dx + (pz - az) * dz) / l2, 0.0, 1.0)
            return np.hypot(px - ax - t * dx, pz - az - t * dz)

        wall, hero = np.full(px.shape, 99.0), np.full(px.shape, 99.0)
        inside = np.zeros(px.shape, dtype=bool)
        for i in blds:
            ring = self.bld[i][0]           # Outer ring only: a courtyard is no place for a hydrant either
            xs, zs = [p[0] for p in ring], [p[1] for p in ring]
            reach = MAX_MOVE_M + 2.0
            if min(xs) > x + reach or max(xs) < x - reach or min(zs) > z + reach or max(zs) < z - reach:
                continue
            odd = np.zeros(px.shape, dtype=bool)
            for k in range(len(ring)):
                (ax, az), (bx, bz) = ring[k - 1], ring[k]
                wall = np.minimum(wall, seg_np(ax, az, bx, bz))
                if az != bz:
                    odd ^= ((az > pz) != (bz > pz)) & (px < (ax - bx) * (pz - bz) / (az - bz) + bx)
            inside |= odd
        for i in rects:
            rx, rz, w, d = self.rects[i]
            gx = np.maximum(np.maximum(rx - px, px - rx - w), 0.0)
            gz = np.maximum(np.maximum(rz - pz, pz - rz - d), 0.0)
            hero = np.minimum(hero, np.maximum(gx, gz) if hero_min > WALL_CLEAR_M else np.hypot(gx, gz))      # 0 inside
        curb = np.full(px.shape, 99.0)
        drive = np.full(px.shape, 99.0)
        for i in roads:
            ax, az, bx, bz, half, service = self.roads[i]
            gap = seg_np(ax, az, bx, bz) - half
            if service:
                drive = np.minimum(drive, gap)
            else:
                curb = np.minimum(curb, gap)
        ok = ~inside & (wall >= wall_min + 1e-6) & (hero >= hero_min + 1e-6) & (curb >= CURB_CLEAR_M)
        if not ok.any():
            return None
        cost = move + 6.0 * (drive < 0.3)
        home = self.curb_gap(x, z) if along else 99.0
        if home < 6.0:
            cost = cost + 2.0 * np.abs(curb - max(home, CURB_CLEAR_M))
        elif not along and (curb[ok] <= SIDEWALK_M).any():
            cost = cost + 1.5 * np.maximum(curb - SIDEWALK_M, 0.0)
        k = int(np.argmin(np.where(ok, cost, np.inf)))
        return float(px[k]), float(pz[k]), {"move": float(move[k]), "wall": float(min(wall[k], hero[k])), "curb": float(curb[k])}


class PointGrid:
    """Points with a 2 m hash, for neighbour queries up to a few metres."""

    def __init__(self, pts=()):
        self.g = collections.defaultdict(list)
        for p in pts:
            self.add(*p)

    def add(self, x, z):
        self.g[(math.floor(x / 2), math.floor(z / 2))].append((x, z))

    def near(self, x, z, r):
        return [p for c in cells(x - r, z - r, x + r, z + r, 2) for p in self.g.get(c, ())
                if math.hypot(p[0] - x, p[1] - z) < r]


def prop_rule(name, strict):
    return (0.0, PROP_RULE[1]) if name in WALL_PROPS and not strict else PROP_RULE


def merge_hydrants(v4_rows, rt_rows):
    """
    One row [x, y_3d, z] per real hydrant, in hydrants_3d order. The two tables had drifted apart: a pair within 8 m is the
    same hydrant (its later 3D position wins), and a hydrant only `hydrants` knew is added at the end.
    """
    rows = [list(r) for r in v4_rows]
    have = {(r[0], r[2]) for r in rows}
    rt_pos = {(r[0], r[1]) for r in rt_rows}
    loose = [(r[0], r[2]) for r in rows if (r[0], r[2]) not in rt_pos]
    for x, z, y in rt_rows:
        if (x, z) in have:
            continue
        twin = min(loose, key=lambda p: math.hypot(p[0] - x, p[1] - z), default=None)
        if twin is not None and math.hypot(twin[0] - x, twin[1] - z) < 8.0:
            loose.remove(twin)
        else:
            rows.append([x, round(y + HYDRANT_LIFT, 2), z])
    return rows


def sanitize(world, v4, rt, props, strict):
    """Edits the three dicts in place -> {layer: stats}."""
    stats = {}

    def audit(rows, margin, pad):
        return [world.reason(r[0], r[2], margin, pad) for r in rows]

    def entry(name, rows, why):
        c = collections.Counter(w for w in why if w)
        stats[name] = {"before": len(rows), "inside": c["inside"], "wall": c["wall"], "hero": c["hero"], "lane": c["lane"],
                       "moved": 0, "dup": 0, "dropped": 0, "added": 0, "after": 0, "spots": [], "lost": []}
        return stats[name]

    # Racks, plants and trees first, so relocated infrastructure only has to avoid what stays
    for name, rule in CULL.items():
        rows = v4.get(name)
        if not isinstance(rows, list):
            continue
        why = audit(rows, *rule)
        s = entry(name, rows, why)
        v4[name] = [r for r, w in zip(rows, why) if not w]
        s["dropped"], s["after"] = len(rows) - len(v4[name]), len(v4[name])
    for name, rows in props.items():
        why = audit(rows, *prop_rule(name, strict))
        s = entry("props/" + name, rows, why)
        props[name] = [r for r, w in zip(rows, why) if not w]
        s["dropped"], s["after"] = len(rows) - len(props[name]), len(props[name])

    rt_before = rt["hydrants"]
    rt_why = [world.reason(r[0], r[1], INFRA_MARGIN, 0.0) for r in rt_before]
    v4_hydrants_why = audit(v4["hydrants_3d"], INFRA_MARGIN, 0.0)
    table = {name: v4[name] for name in INFRA}
    table["hydrants_3d"] = merge_hydrants(v4["hydrants_3d"], rt_before)

    # Stacked duplicates go first (a clean copy is kept over one that has to move)
    reasons, keep = {}, {}
    for name, rows in table.items():
        why = reasons[name] = audit(rows, INFRA_MARGIN, 0.0)
        s = entry(name, rows, why)
        seen, kept = PointGrid(), [False] * len(rows)
        for i in sorted(range(len(rows)), key=lambda i: (bool(why[i]), i)):
            x, z = rows[i][0], rows[i][2]
            if seen.near(x, z, DUP_M):
                s["dup"] += 1
            else:
                kept[i] = True
                seen.add(x, z)
        keep[name] = kept

    standing = {name: PointGrid((r[0], r[2]) for r, k, w in zip(table[name], keep[name], reasons[name]) if k and not w)
                for name in INFRA}
    others = PointGrid((r[0], r[2]) for name in ("conifers", "broadleaves", "bike_racks", "signals", "signal_gantries")
                       for r in v4[name])
    for rows in props.values():
        for r in rows:
            others.add(r[0], r[2])

    reach = MAX_MOVE_M + SPACING_M
    for name, rows in table.items():
        s, out = stats[name], []
        for r, k, w in zip(rows, keep[name], reasons[name]):
            if not k:
                continue
            if w:
                x, z = r[0], r[2]
                blockers = [(*p, CROSS_SPACING_M) for p in others.near(x, z, reach)]
                for other, grid in standing.items():
                    blockers += [(*p, SPACING_M if other == name else CROSS_SPACING_M) for p in grid.near(x, z, reach)]
                spot = world.find_clear_spot(x, z, blockers)
                if spot is None:
                    s["dropped"] += 1
                    s["lost"].append((x, z))
                    continue
                nx, nz, info = spot
                # Follow the DEM to the new spot but keep the item's own sidewalk lift and fine-DEM correction
                y = round(r[1] + world.dem_y(nx, nz) - world.dem_y(x, z), 2)
                r = [nx, y, nz, *r[3:]]
                standing[name].add(nx, nz)
                s["moved"] += 1
                s["spots"].append(info)
            out.append(r)
        v4[name] = out
        s["after"] = len(out)

    s = stats["hydrants_3d"]
    s["added"] = s["before"] - len(v4_hydrants_why)
    c = collections.Counter(v4_hydrants_why)
    s.update({"before": len(v4_hydrants_why), **{k: c[k] for k in ("inside", "wall", "hero", "lane")}})
    c = collections.Counter(w for w in rt_why if w)
    stats["rt.hydrants"] = {**s, "before": len(rt_before), "added": 0, "spots": [], "lost": [],
                            **{k: c[k] for k in ("inside", "wall", "hero", "lane")}}
    # `hydrants` keeps its own order (north to south) and its ground-level y
    rt["hydrants"] = sorted(([r[0], r[2], round(r[1] - HYDRANT_LIFT, 2)] for r in v4["hydrants_3d"]),
                            key=lambda r: (r[1], r[0]))
    return stats


ORDER = ("hydrants_3d", "rt.hydrants") + INFRA[1:] + tuple(CULL)


def print_changes(stats):
    names = [n for n in ORDER if n in stats] + [n for n in stats if n.startswith("props/")]
    print("\nBEFORE -> AFTER   (inside = in a building, wall = within the wall margin, hero = in a hero rect, lane = in a lane)")
    head = f"{'layer':32s}{'before':>7s} |{'inside':>7s}{'wall':>6s}{'hero':>6s}{'lane':>6s} |{'moved':>6s}{'dup':>5s}{'dropped':>8s}{'added':>6s} |{'after':>6s}"
    print(head + "\n" + "-" * len(head))
    total = collections.Counter()
    for n in names:
        s = stats[n]
        print(f"{n:32s}{s['before']:7d} |{s['inside']:7d}{s['wall']:6d}{s['hero']:6d}{s['lane']:6d} |"
              f"{s['moved']:6d}{s['dup']:5d}{s['dropped']:8d}{s['added']:6d} |{s['after']:6d}")
        if n != "rt.hydrants":
            total.update({k: v for k, v in s.items() if isinstance(v, int)})
    print("-" * len(head))
    s = total
    print(f"{'TOTAL (rt.hydrants = same items)':32s}{s['before']:7d} |{s['inside']:7d}{s['wall']:6d}{s['hero']:6d}{s['lane']:6d} |"
          f"{s['moved']:6d}{s['dup']:5d}{s['dropped']:8d}{s['added']:6d} |{s['after']:6d}")
    spots = [i for st in stats.values() for i in st["spots"]]
    if spots:
        for key, label in (("move", "distance moved"), ("wall", "clear of wall / hero rect"), ("curb", "behind the curb line")):
            v = sorted(i[key] for i in spots)
            print(f"  relocated: {label:26s} min {v[0]:5.2f}  median {v[len(v) // 2]:5.2f}  p90 {v[int(.9 * (len(v) - 1))]:5.2f}  max {v[-1]:5.2f} m")
    for n, st in stats.items():
        if st["lost"] and n in INFRA:
            print(f"  no clear spot within {MAX_MOVE_M:.0f} m, dropped from {n}: " + ", ".join(f"({x}, {z})" for x, z in st["lost"]))


# ---------------------------------------------------------------------------------------------- stage 2: MAP-AUDIT-4

def street_furniture():
    """(x, z) of the bubblers, LED signs and greenway signs that portland_landmarks_v11.gd places itself."""
    num = r"\s*(-?\d+(?:\.\d+)?)"
    out = [(float(a), float(b)) for name in ("BENSON_BUBBLERS", "TRIMET_SIGNS", "GREENWAY_SIGNS")
           for a, b in re.findall(r'"x":' + num + r'\s*,\s*"z":' + num, gd_const(LANDMARKS_GD, name))]
    if len(out) < 20:
        raise SystemExit("Street furniture could not be read from portland_landmarks_v11.gd")
    return out


def fixtures(v4, props):
    """Every item that takes up space on the ground: [(layer, row or None, x, z)]."""
    out = [(n, r, r[0], r[2]) for n in (*WEIGHT, *OBSTACLES) for r in v4.get(n, ())]
    out += [(n, r, r[0], r[2]) for n in OBSTACLE_PROPS for r in props.get(n, ())]
    return out + [("street furniture", None, x, z) for x, z in street_furniture()]


def conflicts(items):
    """Pairs (i, j, distance) of different kinds within CROSS_M. Signs may share a post; anything may stand at a TriMet stop."""
    grid = collections.defaultdict(list)
    for i, (_n, _r, x, z) in enumerate(items):
        grid[(math.floor(x), math.floor(z))].append(i)
    plates = (*SIGNS, "trimet_poles", "street furniture")
    still = (*OBSTACLES, *OBSTACLE_PROPS, "street furniture")
    out = []
    for i, (a, _r, x, z) in enumerate(items):
        for c in cells(x - CROSS_M, z - CROSS_M, x + CROSS_M, z + CROSS_M, 1):
            for j in grid.get(c, ()):
                b = items[j][0]
                if j <= i or a == b or "trimet_stops" in (a, b) or (a in plates and b in plates) or (a in still and b in still):
                    continue
                d = math.hypot(items[j][2] - x, items[j][3] - z)
                if d < CROSS_M:
                    out.append((i, j, d))
    return out


def twins(rows, reach, same_yaw=False):
    """Indices of rows that repeat an earlier kept row."""
    grid, drop = collections.defaultdict(list), set()
    for i, r in enumerate(rows):
        near = (k for c in cells(r[0] - reach, r[2] - reach, r[0] + reach, r[2] + reach, 2) for k in grid.get(c, ()))
        if any(math.hypot(rows[k][0] - r[0], rows[k][2] - r[2]) < reach and not (
                same_yaw and abs((rows[k][3] - r[3] + math.pi / 2) % math.pi - math.pi / 2) > 0.3) for k in near):
            drop.add(i)
        else:
            grid[(math.floor(r[0] / 2), math.floor(r[2] / 2))].append(i)
    return drop


TWIN_RULES = (("conifers", TREE_TWIN_M, False), ("broadleaves", TREE_TWIN_M, False), ("streetlights", TREE_TWIN_M, False),
              ("bike_racks", 0.15, False), ("water_meters", 0.35, False), ("retaining_walls", 0.10, True))


def path_len(path):
    return sum(math.dist(a, b) for a, b in zip(path, path[1:]))


def move_target(world, t):
    """Puts a dispatch target on its DISPATCH_POINTS entry and bends the end of its route to it -> metres moved."""
    want = DISPATCH_POINTS.get(t["name"])
    if want is None or (t["x"], t["z"]) == want:
        return 0.0
    gone, path, old_len = math.dist((t["x"], t["z"]), want), t["path"], path_len(t["path"])
    if len(path) == 4 and path[1][0] == path[2][0] and path[2][1] == path[3][1]:       # schematic route: Chavez, then across
        path = [*path[:2], [path[2][0], want[1]], list(want)]
        # Same estimates as export_godot_assets.py
        t["eta_min"] = round(max(0.8, math.hypot(*want) / 520.0), 2)
        t["dist_km"] = round(math.hypot(*want) * 1.28 / 1000.0, 2)
    else:
        last, extra = DISPATCH_TAILS.get(t["name"], (tuple(path[-2]), []))
        keep = [tuple(p) for p in path].index(last) + 1
        path = [*path[:keep], *[list(p) for p in extra], list(want)]
        grow = path_len(path) / old_len
        t["eta_min"], t["dist_km"] = round(t["eta_min"] * grow, 2), round(t["dist_km"] * grow, 2)
    t.update({"x": want[0], "z": want[1], "y": round(world.dem_y(*want), 2), "path": path})
    return gone


class Park:
    """Firwood Lake and everything a picnic table must not stand on in Laurelhurst Park."""

    def __init__(self):
        self.d = json.loads(LAURELHURST_PATH.read_text())
        self.shore = self.d["pond_outline"]

    def shore_gap(self, x, z):
        """Metres from the water's edge, negative in the lake (the island counts as lake)."""
        d = min(seg_dist(x, z, *self.shore[k - 1], *self.shore[k]) for k in range(len(self.shore)))
        return -d if in_ring(x, z, self.shore) else d

    def dry_spot(self, world, x, z, v4, props, footpaths):
        """Nearest level, dry, open piece of lawn."""
        keep = [(r[0], r[2], 2.6) for n in ("conifers", "broadleaves") for r in v4[n]]
        keep += [(r[0], r[2], 2.0) for rows in props.values() for r in rows]
        keep += [(r[0], r[2], 1.8) for n in ("willows", "park_lamps", "rhododendrons", "boulders", "ferns") for r in self.d[n]]
        keep = [k for k in keep if abs(k[0] - x) < 45 and abs(k[1] - z) < 45]
        paths = [p for p in footpaths if min(p[0], p[2]) - 45 < x < max(p[0], p[2]) + 45 and min(p[1], p[3]) - 45 < z < max(p[1], p[3]) + 45]
        ring = sorted((math.hypot(i, j) * 0.5, i * 0.5, j * 0.5) for i in range(-80, 81) for j in range(-80, 81) if i * i + j * j <= 6400)
        for move, dx, dz in ring:
            px, pz = round(x + dx, 3), round(z + dz, 3)
            if self.shore_gap(px, pz) < TABLE_SHORE_M or any(math.hypot(px - a, pz - b) < r for a, b, r in keep) \
                    or any(seg_dist(px, pz, *p) < 2.6 for p in paths) or world.reason(px, pz, 2.0, 1.4):
                continue
            hs = [world.dem_y(px + a, pz + b) for a, b in ((0, 0), (1, 0), (-1, 0), (0, 1), (0, -1))]
            if max(hs) - min(hs) <= 0.25:
                return px, pz, move
        return None


def footpath_segments(world_proj_xz):
    osm = json.loads((DATA / "osm_fma9.json").read_text())["elements"]
    nodes = {e["id"]: world_proj_xz((e["lon"], e["lat"])) for e in osm if e["type"] == "node"}
    out = []
    for e in osm:
        if e["type"] == "way" and (e.get("tags") or {}).get("highway") in ("footway", "path", "cycleway", "steps", "pedestrian"):
            pts = [nodes[n] for n in e["nodes"] if n in nodes]
            out += [(*a, *b) for a, b in zip(pts, pts[1:])]
    return out


def polish(world, v4, rt, props):
    """Stage 2, edits the dicts in place -> [(what, count, note)] for the report."""
    log, lost = [], []

    # 1. Trees onto the DEM, before anything moves them
    n = 0
    for name, x, z in OFF_GRADE_TREES:
        for r in v4[name]:
            if (r[0], r[2]) == (x, z):
                y = round(world.dem_y(x, z), 2)
                n += r[1] != y
                r[1] = y
    log.append(("off-grade trees set to DEM height", n, ""))

    # 2. Duplicates
    for name, reach, same_yaw in TWIN_RULES:
        drop = twins(v4[name], reach, same_yaw)
        v4[name] = [r for i, r in enumerate(v4[name]) if i not in drop]
        log.append((f"stacked {name} dropped (< {reach} m)", len(drop), f"{len(v4[name])} left"))
    firs = PointGrid((r[0], r[2]) for r in v4["conifers"])
    before = len(v4["broadleaves"])
    v4["broadleaves"] = [r for r in v4["broadleaves"] if not firs.near(r[0], r[2], TREE_TWIN_M)]
    log.append(("broadleaves growing out of a conifer dropped", before - len(v4["broadleaves"]), f"{len(v4['broadleaves'])} left"))

    # 3. Picnic tables out of the lake
    park, n = Park(), 0
    wet = [r for r in props["picnic_table_park"] if park.shore_gap(r[0], r[2]) < 0.0]
    if wet:
        dry = sorted(r[1] - world.dem_y(r[0], r[2]) for r in props["picnic_table_park"] if r not in wet)
        footpaths = footpath_segments(world.xz)
        for r in wet:
            spot = park.dry_spot(world, r[0], r[2], v4, {k: [q for q in v if q is not r] for k, v in props.items()}, footpaths)
            if spot is None:
                lost.append(f"picnic table ({r[0]}, {r[2]})")
                continue
            r[0], r[2] = spot[:2]
            r[1] = round(world.dem_y(*spot[:2]) + dry[len(dry) // 2], 3)
            n += 1
            log.append((f"  picnic table now at ({r[0]}, {r[2]})", 1, f"moved {spot[2]:.1f} m, {park.shore_gap(r[0], r[2]):.1f} m from the water"))
    log.append(("picnic tables moved out of Firwood Lake", n, ""))

    # 4. Lids out of houses, then the lighter item of every pair that stands in each other. Moving one item never creates a
    # new conflict, because every spot is APART_M from everything else.
    items = fixtures(v4, props)
    where = collections.defaultdict(set)
    for i, it in enumerate(items):
        where[(math.floor(it[2] / 4), math.floor(it[3] / 4))].add(i)

    def near(x, z, r):
        return [i for c in cells(x - r, z - r, x + r, z + r, 4) for i in where.get(c, ()) if math.hypot(items[i][2] - x, items[i][3] - z) < r]

    def relocate(i, along):
        name, row, x, z = items[i]
        # Plates on one post move together
        group = [k for k in near(x, z, 0.15) if items[k][0] in SIGNS] if name in SIGNS else [i]
        blockers = [(items[k][2], items[k][3], APART_M) for k in near(x, z, MAX_MOVE_M + 1.0) if k not in group]
        spot = world.find_clear_spot(x, z, blockers, along=along, wall_min=1.15 if name in ("conifers", "broadleaves") else WALL_CLEAR_M,
                                     hero_min=1.45 if name == "bike_racks" else WALL_CLEAR_M)
        if spot is None:
            lost.append(f"{name} ({x}, {z})")
            return None
        for k in group:
            kn, kr, kx, kz = items[k]
            nx, nz = round(spot[0] + kx - x, 2), round(spot[1] + kz - z, 2)
            kr[1] = round(kr[1] + world.dem_y(nx, nz) - world.dem_y(kx, kz), 2)
            kr[0], kr[2] = nx, nz
            where[(math.floor(kx / 4), math.floor(kz / 4))].discard(k)
            where[(math.floor(nx / 4), math.floor(nz / 4))].add(k)
            items[k] = (kn, kr, nx, nz)
        return spot[2]

    moves = [m for m in (relocate(i, False) for i, it in enumerate(list(items)) if it[0] == "water_meters" and world.wall_depth(it[2], it[3]) > LID_SINK_M) if m]
    far = sorted(m["move"] for m in moves)
    log.append(("water meter lids moved out of houses", len(moves), f"{far[0]:.1f} to {far[-1]:.1f} m" if far else ""))
    kinds, far = collections.Counter(), []
    for _round in range(4):
        pairs = conflicts(items)
        if not pairs:
            break
        for i, j, _d in sorted(pairs, key=lambda p: p[2]):
            if math.hypot(items[i][2] - items[j][2], items[i][3] - items[j][3]) >= CROSS_M:
                continue                                    # an earlier move already solved it
            a, b = sorted((i, j), key=lambda k: (WEIGHT.get(items[k][0], FIXED), -k))
            m = relocate(a, True)
            if m:
                kinds[f"{items[a][0]} off {items[b][0]}"] += 1
                far.append((m["move"], items[a][0], items[a][2], items[a][3]))
    far.sort()
    log.append(("items slid apart", len(far), f"median {far[len(far) // 2][0]:.2f} m, max {far[-1][0]:.2f} m" if far else ""))
    log += [("  " + k, c, "") for k, c in kinds.most_common()]
    log += [(f"  long move: {n} to ({x}, {z})", 1, f"{m:.1f} m") for m, n, x, z in far if m > 3.0]

    # 5. Dispatch targets
    gone = [(t["name"], move_target(world, t)) for t in rt["dispatch_targets"]]
    log.append(("dispatch targets moved", sum(g > 0 for _n, g in gone), ""))
    log += [(f"  {name}", 1, f"{g:.1f} m") for name, g in gone if g > 0]
    return log, sorted(set(lost))


def verify_polish(world, v4, rt, props):
    """Stage 2 guarantees -> list of problems."""
    out = []
    print("\nSTAGE 2 GUARANTEES")

    def check(what, bad):
        print(f"  {what:74s}{len(bad):5d}")
        if bad:
            out.append(f"{what}: {len(bad)}, e.g. {bad[:3]}")

    for name, reach, same_yaw in TWIN_RULES:
        check(f"{name} stacked within {reach} m", [(v4[name][i][0], v4[name][i][2]) for i in sorted(twins(v4[name], reach, same_yaw))])
    items = fixtures(v4, props)
    check(f"different fixtures within {CROSS_M} m of each other", [(items[i][0], items[j][0], items[i][2], items[i][3]) for i, j, _d in conflicts(items)])
    check("water meter lids under a house", [(r[0], r[2]) for r in v4["water_meters"] if world.wall_depth(r[0], r[2]) > LID_SINK_M])
    trees = {(n, r[0], r[2]): r[1] for n in ("conifers", "broadleaves") for r in v4[n]}
    check("listed trees off the DEM", [k for k in OFF_GRADE_TREES if k in trees and abs(trees[k] - world.dem_y(*k[1:])) > 0.01])
    park = Park()
    check("picnic tables in or at the water", [(r[0], r[2]) for r in props["picnic_table_park"] if park.shore_gap(r[0], r[2]) < 0.9])
    ts = rt["dispatch_targets"]
    check("dispatch targets without the point chosen for them",
          [n for n, p in DISPATCH_POINTS.items() if [(t["x"], t["z"]) for t in ts if t["name"] == n] != [p]])
    check("dispatch targets in a building", [t["name"] for t in ts if world.hit_building(t["x"], t["z"], 0.0)])
    check("dispatch targets on a roadway (Coe Circle is a crash on the ring)",
          [t["name"] for t in ts if not t["name"].startswith("Coe") and world.curb_gap(t["x"], t["z"]) < 0.0])
    check("dispatch targets off the DEM or off the end of their route",
          [t["name"] for t in ts if abs(t["y"] - world.dem_y(t["x"], t["z"])) > 0.65 or math.dist(t["path"][-1], (t["x"], t["z"])) > 0.2])
    check("SE Division & 20th more than 30 m from that crossing",
          [t["name"] for t in ts if t["name"].startswith("SE Division & 20th") and math.dist((t["x"], t["z"]), DIVISION_20TH) > 30.0])
    return out


def print_polish(log, lost):
    print("\nSTAGE 2")
    for what, n, note in log:
        print(f"  {what:74s}{n:5d}  {note}")
    if lost:
        print(f"  no clear spot within {MAX_MOVE_M:.0f} m, left where they are: " + ", ".join(lost))


def verify(world, strict):
    """Re-reads the files from disk and checks every item -> list of problems."""
    v4, rt, props = (json.loads(p.read_text()) for p in (V4_PATH, RT_PATH, PROPS_PATH))
    layers = [(n, v4[n], INFRA_MARGIN, 0.0) for n in INFRA]
    layers.insert(1, ("rt.hydrants", [[x, y, z] for x, z, y in rt["hydrants"]], INFRA_MARGIN, 0.0))
    layers += [(n, v4[n], *rule) for n, rule in CULL.items() if n in v4]
    layers += [("props/" + n, rows, *prop_rule(n, strict)) for n, rows in props.items()]
    problems = []
    print("\nPOST-AUDIT VERIFICATION (read back from disk)")
    head = f"{'layer':32s}{'items':>7s}{'in bldg':>9s}{'wall gap':>9s}{'in hero':>9s}{'in lane':>9s}{'stacked':>9s}"
    print(head + "\n" + "-" * len(head))
    for name, rows, margin, pad in layers:
        c = collections.Counter()
        infra = name in INFRA or name == "rt.hydrants"
        size = {len(r) for r in rows}
        want = {3} if name in ("hydrants_3d", "rt.hydrants", "trimet_stops") else {4} if infra or name == "bike_racks" else {5}
        if rows and size != want:
            problems.append(f"{name}: row lengths {size}, expected {want}")
        if not all(isinstance(v, (int, float)) and math.isfinite(v) for r in rows for v in r):
            problems.append(f"{name}: non-numeric value")
        seen = PointGrid()
        for r in rows:
            x, z = r[0], r[2]
            b = world.hit_building(x, z, margin)
            c["inside"] += b == "inside"
            c["wall"] += b == "wall"
            c["hero"] += world.hit_hero(x, z, pad)
            c["lane"] += world.hit_lane(x, z)
            if infra:
                c["stacked"] += bool(seen.near(x, z, DUP_M))
                seen.add(x, z)
        cols = [c[k] for k in ("inside", "wall", "hero", "lane", "stacked")]
        print(f"{name:32s}{len(rows):7d}" + "".join(f"{v:9d}" for v in cols))
        if any(cols):
            problems.append(f"{name}: {dict(c)}")
    a = sorted((r[0], r[2], round(r[1] - HYDRANT_LIFT, 2)) for r in v4["hydrants_3d"])
    b = sorted((r[0], r[1], r[2]) for r in rt["hydrants"])
    if a != b:
        problems.append("hydrants_3d and sim_runtime hydrants differ")
    print(f"hydrant tables identical: {a == b} ({len(a)} / {len(b)})")
    bad = [t.get("name") for t in rt["dispatch_targets"]
           if not all(math.isfinite(t[k]) for k in "xyz") or max(abs(t["x"]), abs(t["z"])) > 2600.0
           or len(t.get("path", [])) < 2 or math.hypot(t["path"][-1][0] - t["x"], t["path"][-1][1] - t["z"]) > 150.0]
    print(f"dispatch targets valid: {len(rt['dispatch_targets']) - len(bad)} / {len(rt['dispatch_targets'])}")
    problems += [f"dispatch target {n!r} is invalid" for n in bad]
    info = []
    for n in INFO_ONLY:
        inside = sum(world.hit_building(r[0], r[2], 0.0) == "inside" for r in v4.get(n, ()))
        if inside:
            info.append(f"{n} {inside}")
    if info:
        print("out of scope, unchanged, still inside buildings: " + ", ".join(info))
    return problems + verify_polish(world, v4, rt, props)


def dump_like(raw, before, after):
    """json.dumps in the style the file already has."""
    for kw in ({}, {"separators": (",", ":")}):
        for ascii_ in (True, False):
            if json.dumps(before, ensure_ascii=ascii_, **kw) == raw.rstrip("\n"):
                return json.dumps(after, ensure_ascii=ascii_, **kw) + ("\n" if raw.endswith("\n") else "")
    return json.dumps(after)


def write_all(raws, results, backup_dir):
    changed = []
    for path, raw in raws.items():
        text = dump_like(raw, json.loads(raw), results[path])
        if text != raw:
            changed.append((path, raw, text))
    if not changed:
        print("\nNothing to change: files left as they are.")
        return
    stale = [p.name for p, raw in raws.items() if p.read_text() != raw]
    if stale:
        raise SystemExit(f"Changed by someone else while this ran, nothing written: {', '.join(stale)}")
    dest = Path(backup_dir) / dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    dest.mkdir(parents=True)
    for path, raw, _text in changed:
        (dest / path.name).write_text(raw)
    for path, _raw, text in changed:
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(text)
        os.replace(tmp, path)
        print(f"Wrote {path.relative_to(ROOT)} ({len(text) / 1e6:.2f} MB)")
    print(f"Originals saved in {dest}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true", help="write the sanitized JSON files")
    ap.add_argument("--verify", action="store_true", help="check the files on disk, exit 1 on any overlap")
    ap.add_argument("--strict-prop-margin", action="store_true", help="0.55 m wall margin for bins and potted plants too")
    ap.add_argument("--backup-dir", default=os.path.join(tempfile.gettempdir(), "station9_map_audit_backup"))
    args = ap.parse_args()

    raws = {p: p.read_text() for p in (V4_PATH, RT_PATH, PROPS_PATH)}
    results = {p: json.loads(raw) for p, raw in raws.items()}
    world = World(results[RT_PATH]["dem"])
    probe = [world.bld_addr[i] for i in world.bld_grid[(math.floor(105 / CELL), math.floor(97 / CELL))]
             if in_ring(105, 97, world.bld[i][0])]
    if probe != ["1828 SE 40TH AVE"]:
        raise SystemExit(f"Projection check failed: (105, 97) is in {probe}, expected 1828 SE 40TH AVE")
    print(f"{len(world.bld)} building polygons, {world.spec_rect_count} HERO_SPECS rects ({len(world.rects)} distinct non-empty "
          f"with Fred Meyer + Station 9), {len(world.roads)} road segments, {len(world.islands)} traffic islands; projection OK")

    if args.apply or not args.verify:
        print_changes(sanitize(world, results[V4_PATH], results[RT_PATH], results[PROPS_PATH], args.strict_prop_margin))
        print_polish(*polish(world, results[V4_PATH], results[RT_PATH], results[PROPS_PATH]))
        for path, raw in raws.items():      # Only the audited layers may differ
            before = json.loads(raw)
            allowed = set(before) if path == PROPS_PATH else {"hydrants", "dispatch_targets"} if path == RT_PATH \
                else set(INFRA) | set(CULL) | {"water_meters", "retaining_walls"}
            if list(before) != list(results[path]) or any(before[k] != results[path][k] for k in before if k not in allowed):
                raise SystemExit(f"{path.name}: a key outside the audited layers changed, nothing written")
        if args.apply:
            write_all(raws, results, args.backup_dir)
        else:
            print("\nDry run: nothing written (use --apply).")
    if args.verify:
        problems = verify(world, args.strict_prop_margin)
        print("\nRESULT: " + ("PASS, 0 overlaps in every audited layer and all stage 2 guarantees hold" if not problems else "FAIL\n  " + "\n  ".join(problems)))
        return 1 if problems else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
