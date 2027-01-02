#!/usr/bin/env python3
"""
V15-VLM-REPACK: Unified Portland GIS + M1 Ultra Qwen2.5-VL Business & Yard Catalog Builder.

Merges:
  1. data/osm_parking_and_pois.json  (real OpenStreetMap named Portland businesses & surface parking lots)
  2. data/building_overrides/*.json  (M1 Ultra Qwen2.5-VL v15_street_details: signage, awnings, yards, porches)

Produces:
  godot_sim/data/portland_v15_businesses.json  (< 400 KB, Godot-ready runtime catalog)

Every position is in Godot metres: x = east, z = south (-north), origin at Portland Fire Station 9.
Safe to run while the M1 Ultra overnight factory is actively writing into data/building_overrides/.
"""

import argparse
import collections
import difflib
import json
import math
import os
import re
import time
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
OSM_POIS_PATH = DATA_DIR / "osm_parking_and_pois.json"
OVERRIDES_DIR = DATA_DIR / "building_overrides"
STUDY_AREA_PATH = DATA_DIR / "study_area.json"
QUEUE_PATH = DATA_DIR / "overnight_facade_queue.json"
BUILDINGS_GEOJSON_PATH = DATA_DIR / "buildings.geojson"
OSM_ROADS_PATH = DATA_DIR / "osm_fma9.json"
OUT_PATH = ROOT / "godot_sim" / "data" / "portland_v15_businesses.json"

DEDUP_RADIUS_M = 15.0
LARGE_BLDG_NAME_MATCH_RADIUS_M = 35.0
PARKING_PROXIMITY_M = 18.0
EMPTY_STREET_CORRIDOR_M = 55.0
CORNER_STREET_CORRIDOR_M = 30.0
MAX_OUTPUT_BYTES = 400 * 1024

CORRIDOR_ORDER = (
    "hawthorne",
    "division",
    "powell",
    "belmont",
    "glisan",
    "chavez",
    "stark",
    "other",
)

CORRIDOR_PATTERNS = (
    ("chavez", ("chavez", "39th")),
    ("hawthorne", ("hawthorne",)),
    ("belmont", ("belmont",)),
    ("division", ("division",)),
    ("stark", ("stark",)),
    ("glisan", ("glisan",)),
    ("powell", ("powell",)),
)

# Major competing arterials whose storefronts should stay "other" instead of snapping to a nearby corridor
COMPETING_ARTERIALS = (
    "burnside",
    "sandy",
    "foster",
    "clinton",
    "holgate",
    "woodstock",
    "halsey",
    "mcloughlin",
    "mlk",
    "grand",
)

# Fallback Godot axes if data/osm_fma9.json is unavailable
FALLBACK_CORRIDOR_AXES = {
    "chavez": ("x", -40.0),
    "hawthorne": ("z", -157.5),
    "belmont": ("z", -656.7),
    "division": ("z", 600.1),
    "stark": ("z", -960.9),
    "glisan": ("z", -1760.3),
    "powell": ("z", 1460.1),
}

COMMERCIAL_VLM_CATEGORIES = frozenset({
    "cafe",
    "restaurant",
    "bar",
    "grocery",
    "retail",
    "salon",
    "office",
})

VALID_YARD_GROUNDCOVERS = frozenset({
    "bark_dust",
    "grass",
    "concrete",
    "gravel",
    "paved_lot",
})

VALID_AWNING_COLORS = frozenset({
    "black", "blue", "brown", "burgundy", "cream", "gold", "gray", "green",
    "grey", "maroon", "navy", "orange", "pink", "purple", "red", "silver",
    "tan", "teal", "white", "yellow", "beige", "charcoal", "olive", "striped",
})

STOP_TOKENS = frozenset({
    "the", "and", "of", "on", "in", "at", "for", "a", "an", "to", "by",
    "pdx", "portland", "se", "ne", "sw", "nw", "st", "ave", "blvd", "rd",
    "street", "avenue", "boulevard", "inc", "llc", "co", "corp",
})

# Exact lowercase placeholder / non-business strings frequently emitted by VLM OCR
GENERIC_SIGN_EXACT = frozenset({
    "", "none", "n/a", "na", "n.a.", "null", "nil", "unknown", "empty",
    "residential", "house", "home", "apartment", "apartments", "duplex",
    "unreadable", "illegible", "blurry", "blurred", "obscured", "hidden",
    "not visible", "no sign", "none visible", "no text", "no signage",
    "not applicable", "no business", "no name",
    "open", "closed", "exit", "enter", "entrance", "private", "parking",
    "no parking", "no trespassing", "for rent", "for lease", "for sale",
    "now leasing", "leasing", "vacant", "coming soon", "stop", "yield",
    "one way", "do not enter", "speed limit", "slow", "pull", "push",
    "welcome", "alarm", "adt", "loading zone", "reserved", "tow away",
    "fire lane", "bus stop", "trimet", "keep out", "deliveries", "delivery",
    "beware of dog", "private property", "authorized personnel only",
    "employees only", "staff only", "restroom", "restrooms", "atm", "wifi",
})

# Substrings indicating Google Street View watermarks or VLM non-sign descriptions
WATERMARK_OR_META_SUBSTRINGS = (
    "google",
    "googl",
    "g00gle",
    "street view",
    "streetview",
    "copyright",
    "imagery",
    "©",
    "no visible",
    "none visible",
    "no business",
    "no sign",
    "not visible",
    "unreadable",
    "illegible",
    "cannot read",
    "can't read",
    "too blurry",
    "not legible",
    "protected by",
    "security system",
    "beware of",
    "no soliciting",
    "no trespassing",
    "do not park",
)

POLITICAL_OR_YARD_EXACT = frozenset({
    "harris", "walz", "harris walz", "harris wall", "harris wal",
    "trump", "vance", "trump vance", "biden", "biden harris",
    "vote", "blm", "black lives matter", "in this house", "hate has no home here",
})

RE_PURE_NUMERIC = re.compile(r"^[\d\s#\-/.:,+()]+$")
RE_YEAR_GOOGLE_FRAG = re.compile(r"^(?:19|20|21)?\d{2}\s+g(?:o|0|$)", re.I)
RE_STREET_ADDR = re.compile(
    r"^\d{1,5}(?:\s*-\s*\d{1,5})?\s+(?:(?:n|s|e|w|ne|nw|se|sw)\.?\s+)?[a-z0-9.\s]+"
    r"\b(?:st|street|ave|avenue|blvd|boulevard|rd|road|dr|drive|ln|lane|ct|court|way|pl|place|pkwy|ter|terrace)\.?$",
    re.I,
)
RE_HOUSE_NUM_PLUS_WORD = re.compile(r"^\d{2,5}\s+[A-Za-z][A-Za-z'\-]{1,20}$")
RE_HEX_COLOR = re.compile(r"^#[0-9a-fA-F]{3}(?:[0-9a-fA-F]{3})?$")
RE_REPEAT_CHAR = re.compile(r"(.)\1{4,}")
RE_FIRST_NUM = re.compile(r"\b(\d{2,5})\b")


class LocalProjection:
    """Identical ellipsoidal series to scripts/fetch_osm_parking_and_pois.py and scripts/geo_utils.py."""

    def __init__(self, lat0: float, lon0: float):
        r = math.radians(lat0)
        self.lat0 = lat0
        self.lon0 = lon0
        self.m_per_lat = 111132.92 - 559.82 * math.cos(2 * r) + 1.175 * math.cos(4 * r)
        self.m_per_lon = 111412.84 * math.cos(r) - 93.5 * math.cos(3 * r)

    def xz(self, lon: float, lat: float) -> tuple[float, float]:
        return (
            round((lon - self.lon0) * self.m_per_lon, 2),
            round(-(lat - self.lat0) * self.m_per_lat, 2),
        )


def strip_accents(text: str) -> str:
    return unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode("ascii")


def norm_text(text: str) -> str:
    s = strip_accents(text).lower().strip()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def name_tokens(text: str) -> set[str]:
    return {t for t in norm_text(text).split() if t and t not in STOP_TOKENS}


def as_bool(val, default: bool = False) -> bool:
    if isinstance(val, bool):
        return val
    if isinstance(val, (int, float)):
        return bool(val)
    if isinstance(val, str):
        v = val.strip().lower()
        if v in ("true", "yes", "1", "y"):
            return True
        if v in ("false", "no", "0", "n", ""):
            return False
    return default


def clean_awning_color(raw) -> str:
    s = str(raw or "").strip().lower()
    if not s or s in ("none", "n/a", "null", "no awning", "none visible", "unknown"):
        return ""
    if RE_HEX_COLOR.match(s):
        return s.lower()
    s = re.sub(r"^(dark|light|bright|pale|deep|muted)\s+", "", s)
    if s in VALID_AWNING_COLORS:
        return "gray" if s == "grey" else s
    # Accept concise single/two-word color descriptions up to 20 chars
    s_clean = re.sub(r"[^a-z0-9#/\-\s]", "", s).strip()
    return s_clean[:20] if len(s_clean) >= 3 else ""


def clean_vlm_sign_text(raw, business_category: str = "") -> tuple[str, bool]:
    """
    Filter OCR artifacts, Google Street View watermarks, house numbers, and generic street/door signage.
    Returns (cleaned_text, was_filtered_artifact).
    """
    if raw is None:
        return "", False
    s = re.sub(r"\s+", " ", str(raw)).strip().strip("\"'`|•·-–—")
    if not s:
        return "", False

    low = strip_accents(s).lower().strip()
    low_clean = re.sub(r"[^a-z0-9\s]", " ", low)
    low_clean = re.sub(r"\s+", " ", low_clean).strip()

    # 1. Google Street View watermarks & VLM non-sign descriptions
    for bad in WATERMARK_OR_META_SUBSTRINGS:
        if bad in low or bad in low_clean:
            return "", True
    if RE_YEAR_GOOGLE_FRAG.match(low):
        return "", True

    # 2. Exact generic / placeholder / regulatory signs
    if low in GENERIC_SIGN_EXACT or low_clean in GENERIC_SIGN_EXACT:
        return "", True

    # 3. Pure digits, house numbers, unit ranges, years, phone numbers
    if RE_PURE_NUMERIC.match(s):
        return "", True

    # 4. Street address plaques (e.g. "5017 E 10th Ave") & political/yard signs
    if RE_STREET_ADDR.match(s):
        return "", True
    if low_clean in POLITICAL_OR_YARD_EXACT:
        return "", True

    # 5. Residential house-specific noise (address plaques like "1823 Riley")
    if business_category == "house":
        if RE_HOUSE_NUM_PLUS_WORD.match(s):
            return "", True

    # 6. Minimum character & OCR sanity checks
    letters = sum(1 for c in s if c.isalpha())
    digits = sum(1 for c in s if c.isdigit())
    alnum = letters + digits
    non_space = sum(1 for c in s if not c.isspace())
    if len(s) < 3 or letters < 2:
        return "", True
    if alnum > 0 and (digits / alnum) > 0.65:
        return "", True
    if non_space > 0 and ((non_space - alnum) / non_space) > 0.45:
        return "", True
    if RE_REPEAT_CHAR.search(low):
        return "", True

    if len(s) > 64:
        s = s[:64].rsplit(" ", 1)[0].strip() or s[:64].strip()
    return s, False


def normalize_osm_category(osm_tag: str) -> str:
    tag = (osm_tag or "").strip().lower()
    if ":" not in tag:
        return "retail"
    prefix, val = tag.split(":", 1)
    # Handle semicolon-separated OSM values like "shop:books;wool"
    val0 = val.split(";", 1)[0].strip()

    if prefix == "office":
        return "office"
    if prefix == "amenity":
        if val0 in ("restaurant", "fast_food"):
            return "restaurant"
        if val0 in ("cafe", "ice_cream"):
            return "cafe"
        if val0 in ("bar", "pub"):
            return "bar"
        if val0 in ("clinic", "pharmacy"):
            return "health"
        if val0 == "fuel":
            return "fuel"
        if val0 == "bank":
            return "bank"
        if val0 in ("school", "library"):
            return "school"
        if val0 in ("cinema", "theatre"):
            return "entertainment"
        if val0 == "community_centre":
            return "community"
        if val0 == "marketplace":
            return "grocery"
        return "retail"
    if prefix == "craft":
        if val0 in ("brewery", "winery"):
            return "bar"
        if val0 == "dental_technician":
            return "health"
        return "craft"
    if prefix == "shop":
        if val0 in ("bakery", "pastry", "confectionery"):
            return "bakery"
        if val0 in ("deli",):
            return "restaurant"
        if val0 in ("coffee",):
            return "cafe"
        if val0 in ("alcohol", "wine"):
            return "bar"
        if val0 in ("supermarket", "convenience", "greengrocer", "cheese", "seafood", "spices"):
            return "grocery"
        if val0 in ("hairdresser", "beauty", "tattoo", "massage", "pet_grooming"):
            return "salon"
        if val0 in ("chemist", "optician", "hearing_aids", "herbalist"):
            return "health"
        if val0 in ("car_repair", "car_parts", "tyres", "car", "motorcycle", "motorcycle_repair"):
            return "auto"
        return "retail"
    return "retail"


def pt_seg_dist(px: float, pz: float, ax: float, az: float, bx: float, bz: float) -> float:
    dx, dz = bx - ax, bz - az
    l2 = dx * dx + dz * dz
    if l2 < 1e-9:
        return math.hypot(px - ax, pz - az)
    t = max(0.0, min(1.0, ((px - ax) * dx + (pz - az) * dz) / l2))
    return math.hypot(px - (ax + t * dx), pz - (az + t * dz))


def pt_in_poly(px: float, pz: float, poly: list) -> bool:
    inside = False
    n = len(poly)
    if n < 3:
        return False
    for i in range(n):
        x0, z0 = poly[i]
        x1, z1 = poly[(i + 1) % n]
        if (z0 > pz) != (z1 > pz) and px < (x1 - x0) * (pz - z0) / (z1 - z0) + x0:
            inside = not inside
    return inside


def pt_poly_dist(px: float, pz: float, poly: list) -> float:
    if not poly or len(poly) < 3:
        return float("inf")
    if pt_in_poly(px, pz, poly):
        return 0.0
    n = len(poly)
    return min(
        pt_seg_dist(px, pz, poly[i][0], poly[i][1], poly[(i + 1) % n][0], poly[(i + 1) % n][1])
        for i in range(n)
    )


class CorridorTagger:
    """Tags each (x, z, street) to chavez|hawthorne|belmont|division|stark|glisan|powell|other."""

    def __init__(self, proj: LocalProjection):
        self.cell_size = 100.0
        self.grid: dict[tuple[int, int], list[tuple[str, float, float, float, float]]] = collections.defaultdict(list)
        self.has_osm_roads = False
        self._load_osm_roads(proj)

    def _load_osm_roads(self, proj: LocalProjection) -> None:
        if not OSM_ROADS_PATH.exists():
            return
        try:
            raw = json.loads(OSM_ROADS_PATH.read_text(encoding="utf-8"))
        except Exception:
            return
        nodes = {}
        for el in raw.get("elements", []):
            if el.get("type") == "node" and "lon" in el and "lat" in el:
                nodes[el["id"]] = proj.xz(el["lon"], el["lat"])
        cs = self.cell_size
        count = 0
        for el in raw.get("elements", []):
            if el.get("type") != "way":
                continue
            tags = el.get("tags") or {}
            if not tags.get("highway"):
                continue
            nm = norm_text(tags.get("name", ""))
            if not nm:
                continue
            matched_corr = None
            for corr, pats in CORRIDOR_PATTERNS:
                if any(p in nm for p in pats):
                    matched_corr = corr
                    break
            if not matched_corr:
                continue
            pts = [nodes[nid] for nid in el.get("nodes", []) if nid in nodes]
            for i in range(len(pts) - 1):
                ax, az = pts[i]
                bx, bz = pts[i + 1]
                ix0 = int(math.floor(min(ax, bx) / cs))
                ix1 = int(math.floor(max(ax, bx) / cs))
                iz0 = int(math.floor(min(az, bz) / cs))
                iz1 = int(math.floor(max(az, bz) / cs))
                seg = (matched_corr, ax, az, bx, bz)
                for ix in range(ix0, ix1 + 1):
                    for iz in range(iz0, iz1 + 1):
                        self.grid[(ix, iz)].append(seg)
                count += 1
        self.has_osm_roads = count > 0

    def _nearest_corridor(self, x: float, z: float) -> tuple[str, float]:
        if not self.has_osm_roads:
            best_c, best_d = "other", float("inf")
            for corr, (axis, val) in FALLBACK_CORRIDOR_AXES.items():
                d = abs(x - val) if axis == "x" else abs(z - val)
                if d < best_d:
                    best_c, best_d = corr, d
            return best_c, best_d

        gx = int(math.floor(x / self.cell_size))
        gz = int(math.floor(z / self.cell_size))
        best_c, best_d = "other", float("inf")
        for dx in (-1, 0, 1):
            for dz in (-1, 0, 1):
                for corr, ax, az, bx, bz in self.grid.get((gx + dx, gz + dz), ()):
                    d = pt_seg_dist(x, z, ax, az, bx, bz)
                    if d < best_d:
                        best_d = d
                        best_c = corr
        return best_c, best_d

    def tag(self, x: float, z: float, street: str = "", address: str = "") -> str:
        # 1. Explicit street / address match always wins
        combined = norm_text(f"{street} {address}")
        if combined:
            for corr, pats in CORRIDOR_PATTERNS:
                if any(p in combined for p in pats):
                    return corr
            # Do not steal storefronts addressed on competing major Portland arterials
            if any(art in combined for art in COMPETING_ARTERIALS):
                return "other"

        # 2. Spatial proximity to true OSM corridor centerlines
        corr, dist = self._nearest_corridor(x, z)
        if not norm_text(street) and not norm_text(address):
            return corr if dist <= EMPTY_STREET_CORRIDOR_M else "other"
        return corr if dist <= CORNER_STREET_CORRIDOR_M else "other"


class ParkingLotIndex:
    """Spatial index over OSM surface parking lot polygons for fast proximity queries."""

    def __init__(self, lots: list[dict]):
        self.cell_size = 80.0
        self.grid: dict[tuple[int, int], list[tuple[float, float, float, float, list]]] = collections.defaultdict(list)
        cs = self.cell_size
        for lot in lots:
            poly = lot.get("polygon") or []
            if len(poly) < 3:
                continue
            xs = [p[0] for p in poly]
            zs = [p[1] for p in poly]
            minx, maxx = min(xs), max(xs)
            minz, maxz = min(zs), max(zs)
            entry = (minx, maxx, minz, maxz, poly)
            ix0 = int(math.floor((minx - PARKING_PROXIMITY_M) / cs))
            ix1 = int(math.floor((maxx + PARKING_PROXIMITY_M) / cs))
            iz0 = int(math.floor((minz - PARKING_PROXIMITY_M) / cs))
            iz1 = int(math.floor((maxz + PARKING_PROXIMITY_M) / cs))
            for ix in range(ix0, ix1 + 1):
                for iz in range(iz0, iz1 + 1):
                    self.grid[(ix, iz)].append(entry)

    def has_nearby_lot(self, x: float, z: float, max_dist: float = PARKING_PROXIMITY_M) -> bool:
        gx = int(math.floor(x / self.cell_size))
        gz = int(math.floor(z / self.cell_size))
        for minx, maxx, minz, maxz, poly in self.grid.get((gx, gz), ()):
            if x < minx - max_dist or x > maxx + max_dist or z < minz - max_dist or z > maxz + max_dist:
                continue
            if pt_poly_dist(x, z, poly) <= max_dist:
                return True
        return False


def load_building_lookup(proj: LocalProjection, needed_ids: set[str]) -> dict[str, dict]:
    """Resolve bldg_id -> Godot (x, z), address, street, fdir via overnight queue + buildings.geojson fallback."""
    lookup: dict[str, dict] = {}
    if QUEUE_PATH.exists():
        try:
            qdata = json.loads(QUEUE_PATH.read_text(encoding="utf-8"))
            for it in qdata.get("items", []):
                bid = str(it.get("id") or "")
                if not bid or (needed_ids and bid not in needed_ids):
                    continue
                if "lon" in it and "lat" in it:
                    x, z = proj.xz(float(it["lon"]), float(it["lat"]))
                else:
                    continue
                lookup[bid] = {
                    "x": x,
                    "z": z,
                    "address": str(it.get("addr") or "").strip(),
                    "street": str(it.get("street") or "").strip(),
                    "fdir": str(it.get("fdir") or "").strip(),
                    "is_sf": bool(it.get("is_sf", True)),
                    "use": str(it.get("use") or "").strip(),
                }
        except Exception as exc:
            print(f"[warn] Could not read {QUEUE_PATH.name}: {exc}")

    missing = needed_ids - set(lookup.keys())
    if missing and BUILDINGS_GEOJSON_PATH.exists():
        try:
            bg = json.loads(BUILDINGS_GEOJSON_PATH.read_text(encoding="utf-8"))
            for feat in bg.get("features", []):
                props = feat.get("properties") or {}
                bid = str(props.get("BLDG_ID") or "")
                if bid not in missing:
                    continue
                geom = feat.get("geometry") or {}
                gtype = geom.get("type")
                coords = geom.get("coordinates") or []
                ring = None
                if gtype == "Polygon" and coords:
                    ring = coords[0]
                elif gtype == "MultiPolygon" and coords and coords[0]:
                    ring = coords[0][0]
                if not ring:
                    continue
                pts = [proj.xz(float(c[0]), float(c[1])) for c in ring]
                cx = round(sum(p[0] for p in pts) / len(pts), 2)
                cz = round(sum(p[1] for p in pts) / len(pts), 2)
                addr = str(props.get("BLDG_ADDR") or "").strip()
                use = str(props.get("BLDG_USE") or "").lower()
                is_sf = ("single family" in use) or ("residential" in use and "multi" not in use)
                lookup[bid] = {
                    "x": cx,
                    "z": cz,
                    "address": addr,
                    "street": "",
                    "fdir": "",
                    "is_sf": is_sf,
                    "use": use,
                }
                missing.discard(bid)
                if not missing:
                    break
        except Exception as exc:
            print(f"[warn] Fallback lookup in {BUILDINGS_GEOJSON_PATH.name} failed: {exc}")

    return lookup


def extract_housenumbers(text: str) -> set[str]:
    return set(RE_FIRST_NUM.findall(text or ""))


def name_similarity(name_a: str, name_b: str) -> float:
    na, nb = norm_text(name_a), norm_text(name_b)
    if not na or not nb:
        return 0.0
    if na == nb:
        return 1.0
    if na in nb or nb in na:
        shorter = min(len(na), len(nb))
        if shorter >= 5:
            return 0.92
    ta, tb = name_tokens(name_a), name_tokens(name_b)
    tok_score = 0.0
    if ta and tb:
        overlap = len(ta & tb)
        tok_score = overlap / min(len(ta), len(tb))
    seq_score = difflib.SequenceMatcher(None, na, nb).ratio()
    return max(tok_score * 0.95, seq_score)


def is_ocr_typo_variant(vlm_sign: str, osm_name: str) -> bool:
    """True when vlm_sign is just a minor OCR corruption of osm_name (e.g. 'Wolfsbume Tattoo' vs 'Wolfsbane Tattoo Collective')."""
    v_toks = [t for t in norm_text(vlm_sign).split() if t not in STOP_TOKENS]
    o_toks = [t for t in norm_text(osm_name).split() if t not in STOP_TOKENS]
    if not v_toks or not o_toks:
        return False
    # If every token in vlm_sign fuzzy-matches an OSM token (>= 0.72) and vlm_sign adds no extra words, it's redundant/typo
    if len(v_toks) <= len(o_toks):
        if all(max(difflib.SequenceMatcher(None, vt, ot).ratio() for ot in o_toks) >= 0.72 for vt in v_toks):
            return True
    return False


def is_same_osm_business(a: dict, b: dict, dist_m: float) -> bool:
    """True when two OSM POIs within 15 m represent duplicate node+way entries for the same business."""
    na, nb = norm_text(a["name"]), norm_text(b["name"])
    if na == nb:
        return True
    ta, tb = name_tokens(a["name"]), name_tokens(b["name"])
    if ta and tb and (ta <= tb or tb <= ta):
        # Complete token subset (e.g. "Urban Farmacy" vs "Urban Farmacy Dispensary")
        pref_a = a["osm_tag"].split(":", 1)[0]
        pref_b = b["osm_tag"].split(":", 1)[0]
        if a["category"] == b["category"] or (pref_a == pref_b and dist_m <= 5.0):
            return True
    return False


def osm_richness_score(p: dict) -> tuple:
    tag = p.get("osm_tag", "")
    specific_tag = 0 if tag.endswith(":yes") else 1
    return (
        specific_tag,
        1 if p.get("address") else 0,
        1 if p.get("brand") else 0,
        1 if p.get("cuisine") else 0,
        1 if p.get("_polygon") else 0,
        len(p.get("name", "")),
    )


def deduplicate_osm_pois(raw_pois: list[dict], tagger: CorridorTagger, lot_index: ParkingLotIndex) -> tuple[list[dict], int]:
    """Normalize and spatially deduplicate OSM POIs within 15 m."""
    normalized = []
    for p in raw_pois:
        name = re.sub(r"\s+", " ", str(p.get("name") or "")).strip()
        if not name:
            continue
        x = round(float(p["x"]), 2)
        z = round(float(p["z"]), 2)
        street = str(p.get("street") or "").strip()
        hnum = str(p.get("housenumber") or "").strip()
        address = f"{hnum} {street}".strip() if (hnum and street) else (street or hnum)
        osm_tag = str(p.get("category") or "shop:yes").strip()
        cat = normalize_osm_category(osm_tag)
        corr = tagger.tag(x, z, street=street, address=address)
        poly = p.get("polygon") or []
        rec = {
            "id": str(p.get("id") or ""),
            "name": name,
            "category": cat,
            "osm_tag": osm_tag,
            "corridor": corr,
            "x": x,
            "z": z,
            "source": "osm",
            "address": address,
            "street": street,
            "housenumber": hnum,
            "brand": str(p.get("brand") or "").strip(),
            "cuisine": str(p.get("cuisine") or "").strip(),
            "levels": int(p.get("levels") or 0),
            "has_parking_lot": lot_index.has_nearby_lot(x, z),
            "_polygon": poly,
        }
        normalized.append(rec)

    # Sort richest first so surviving canonical records keep the best OSM tags/metadata
    normalized.sort(key=lambda r: (osm_richness_score(r), r["id"]), reverse=True)

    cell = DEDUP_RADIUS_M
    grid: dict[tuple[int, int], list[dict]] = collections.defaultdict(list)
    kept: list[dict] = []
    merged_dups = 0

    for rec in normalized:
        gx = int(math.floor(rec["x"] / cell))
        gz = int(math.floor(rec["z"] / cell))
        dup_target = None
        best_d = float("inf")
        for dx in (-1, 0, 1):
            for dz in (-1, 0, 1):
                for other in grid.get((gx + dx, gz + dz), ()):
                    d = math.hypot(rec["x"] - other["x"], rec["z"] - other["z"])
                    if d <= DEDUP_RADIUS_M and d < best_d and is_same_osm_business(rec, other, d):
                        best_d = d
                        dup_target = other
        if dup_target is not None:
            merged_dups += 1
            # Fill any missing fields from the duplicate
            for field in ("address", "street", "housenumber", "brand", "cuisine"):
                if not dup_target[field] and rec[field]:
                    dup_target[field] = rec[field]
            if not dup_target["levels"] and rec["levels"]:
                dup_target["levels"] = rec["levels"]
            if not dup_target["_polygon"] and rec["_polygon"]:
                dup_target["_polygon"] = rec["_polygon"]
            if rec["has_parking_lot"]:
                dup_target["has_parking_lot"] = True
            continue

        kept.append(rec)
        grid[(gx, gz)].append(rec)

    return kept, merged_dups


def read_building_overrides() -> tuple[list[tuple[str, dict]], int, int]:
    """
    Safely scan all data/building_overrides/*.json files.
    Tolerates partial/corrupted JSON from concurrent M1 Ultra overnight writes.
    Returns (v15_records, total_files_scanned, bad_json_skipped).
    """
    if not OVERRIDES_DIR.exists():
        return [], 0, 0

    v15_records: list[tuple[str, dict]] = []
    scanned = 0
    bad_skipped = 0

    for fp in sorted(OVERRIDES_DIR.glob("*.json")):
        scanned += 1
        try:
            raw_text = fp.read_text(encoding="utf-8")
            if not raw_text.strip():
                bad_skipped += 1
                continue
            data = json.loads(raw_text)
        except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError):
            bad_skipped += 1
            continue

        if not isinstance(data, dict):
            bad_skipped += 1
            continue

        sd = data.get("v15_street_details")
        if not isinstance(sd, dict) or not sd:
            continue

        bid = str(data.get("bldg_id") or fp.stem).strip()
        if not bid:
            continue
        v15_records.append((bid, sd))

    return v15_records, scanned, bad_skipped


def compact_business_record(b: dict) -> dict:
    """Produce a compact, clean Godot-friendly business dict omitting empty/default fields."""
    out = {
        "id": b["id"],
        "name": b["name"],
        "category": b["category"],
        "corridor": b["corridor"],
        "x": b["x"],
        "z": b["z"],
        "source": b["source"],
    }
    if b.get("osm_tag"):
        out["osm_tag"] = b["osm_tag"]
    if b.get("address"):
        out["address"] = b["address"]
    if b.get("brand"):
        out["brand"] = b["brand"]
    if b.get("cuisine"):
        out["cuisine"] = b["cuisine"]
    if b.get("levels"):
        out["levels"] = b["levels"]
    if b.get("bldg_id"):
        out["bldg_id"] = b["bldg_id"]
    if b.get("fdir"):
        out["fdir"] = b["fdir"]
    if b.get("awning_color"):
        out["awning_color"] = b["awning_color"]
    if b.get("storefront_glass"):
        out["storefront_glass"] = True
    if b.get("has_parking_lot"):
        out["has_parking_lot"] = True
    if b.get("has_porch"):
        out["has_porch"] = True
    if b.get("yard_groundcover"):
        out["yard_groundcover"] = b["yard_groundcover"]
    if b.get("shrub_density") is not None:
        out["shrub_density"] = b["shrub_density"]
    if b.get("vlm_sign"):
        out["vlm_sign"] = b["vlm_sign"]
    return out


def compact_yard_record(y: dict) -> dict:
    out = {
        "bldg_id": y["bldg_id"],
        "x": y["x"],
        "z": y["z"],
        "corridor": y["corridor"],
        "category": y["business_category"],
        "groundcover": y["yard_groundcover"],
        "shrub_density": y["shrub_density"],
        "has_porch": y["has_porch"],
        "has_parking_lot": y["has_parking_lot"],
        "storefront_glass": y["storefront_glass"],
    }
    if y.get("fdir"):
        out["fdir"] = y["fdir"]
    if y.get("awning_color"):
        out["awning_color"] = y["awning_color"]
    if y.get("sign_text"):
        out["sign_text"] = y["sign_text"]
    if y.get("address"):
        out["address"] = y["address"]
    return out


def build_catalog(out_path: Path = OUT_PATH) -> dict:
    t0 = time.time()

    study = json.loads(STUDY_AREA_PATH.read_text(encoding="utf-8"))
    st = study["station"]
    proj = LocalProjection(float(st["lat"]), float(st["lon"]))
    tagger = CorridorTagger(proj)

    # 1. Load OSM POIs & surface parking lots
    osm_data = json.loads(OSM_POIS_PATH.read_text(encoding="utf-8"))
    raw_pois = osm_data.get("pois", [])
    raw_lots = osm_data.get("parking_lots", [])
    lot_index = ParkingLotIndex(raw_lots)

    osm_businesses, osm_dups_removed = deduplicate_osm_pois(raw_pois, tagger, lot_index)

    # Build spatial index over deduplicated OSM businesses for VLM merging
    cell = LARGE_BLDG_NAME_MATCH_RADIUS_M
    osm_grid: dict[tuple[int, int], list[dict]] = collections.defaultdict(list)
    for b in osm_businesses:
        gx = int(math.floor(b["x"] / cell))
        gz = int(math.floor(b["z"] / cell))
        osm_grid[(gx, gz)].append(b)

    # 2. Safely scan all data/building_overrides/*.json
    v15_raw, files_scanned, bad_json_skipped = read_building_overrides()
    needed_bids = {bid for bid, _ in v15_raw}
    bldg_lookup = load_building_lookup(proj, needed_bids)

    yard_profiles: list[dict] = []
    vlm_commercial_candidates: list[dict] = []
    artifacts_filtered = 0
    unresolved_coords = 0

    for bid, sd in v15_raw:
        loc = bldg_lookup.get(bid)
        if not loc:
            unresolved_coords += 1
            continue

        x, z = loc["x"], loc["z"]
        address = loc["address"]
        street = loc["street"]
        fdir = loc["fdir"]
        corridor = tagger.tag(x, z, street=street, address=address)

        raw_cat = str(sd.get("business_category") or "").strip().lower().replace(" ", "_")
        if raw_cat not in COMMERCIAL_VLM_CATEGORIES and raw_cat not in ("apartment", "house"):
            raw_cat = "house" if loc.get("is_sf", True) else "retail"

        sign_clean, was_artifact = clean_vlm_sign_text(sd.get("sign_text"), business_category=raw_cat)
        if was_artifact:
            artifacts_filtered += 1

        awning = clean_awning_color(sd.get("awning_color"))
        gc = str(sd.get("yard_groundcover") or "grass").strip().lower().replace(" ", "_").replace("-", "_")
        if gc not in VALID_YARD_GROUNDCOVERS:
            gc = "grass" if raw_cat == "house" else "concrete"
        try:
            shrub = round(max(0.0, min(1.0, float(sd.get("shrub_density", 0.3)))), 2)
        except (TypeError, ValueError):
            shrub = 0.3

        has_porch = as_bool(sd.get("has_porch"), default=False)
        has_lot = as_bool(sd.get("has_parking_lot"), default=False)
        glass = as_bool(sd.get("storefront_glass"), default=False)

        yard_rec = {
            "bldg_id": bid,
            "x": x,
            "z": z,
            "corridor": corridor,
            "fdir": fdir,
            "business_category": raw_cat,
            "yard_groundcover": gc,
            "shrub_density": shrub,
            "has_porch": has_porch,
            "has_parking_lot": has_lot,
            "storefront_glass": glass,
            "awning_color": awning,
            "sign_text": sign_clean,
            "address": address,
        }
        yard_profiles.append(yard_rec)

        if raw_cat in COMMERCIAL_VLM_CATEGORIES:
            vlm_commercial_candidates.append(yard_rec)

    # 3. Merge VLM commercial storefronts with OSM POIs (spatial dedup within 15 m + large-building name match)
    vlm_merged_into_osm = 0
    vlm_standalone: list[dict] = []
    vlm_dups_removed = 0
    vlm_unnamed_skipped = 0

    for cand in vlm_commercial_candidates:
        cx, cz = cand["x"], cand["z"]
        cand_hnums = extract_housenumbers(cand["address"])
        cand_sign = cand["sign_text"]

        gx = int(math.floor(cx / cell))
        gz = int(math.floor(cz / cell))

        best_osm = None
        best_score = -1.0

        for dx in (-1, 0, 1):
            for dz in (-1, 0, 1):
                for osm_b in osm_grid.get((gx + dx, gz + dz), ()):
                    d_centroid = math.hypot(cx - osm_b["x"], cz - osm_b["z"])
                    if d_centroid > LARGE_BLDG_NAME_MATCH_RADIUS_M:
                        continue
                    poly = osm_b.get("_polygon") or []
                    in_poly = pt_in_poly(cx, cz, poly) if poly else False
                    d_eff = 0.0 if in_poly else d_centroid

                    sim = name_similarity(cand_sign, osm_b["name"]) if cand_sign else 0.0
                    osm_hnums = extract_housenumbers(osm_b.get("housenumber") or osm_b.get("address", ""))
                    same_hnum = bool(cand_hnums and osm_hnums and (cand_hnums & osm_hnums))
                    disjoint_hnum = bool(cand_hnums and osm_hnums and not (cand_hnums & osm_hnums))

                    if d_eff <= DEDUP_RADIUS_M:
                        # Within 15 m spatial dedup radius (or inside OSM building polygon):
                        # if both have distinct named businesses at explicitly different street numbers, don't cross-merge
                        if disjoint_hnum and cand_sign and sim < 0.35 and d_eff > 6.0:
                            continue
                        score = (2.0 * sim) + (0.6 if same_hnum else 0.0) + max(0.0, 1.0 - d_eff / DEDUP_RADIUS_M)
                        if score > best_score:
                            best_score = score
                            best_osm = osm_b
                    elif cand_sign and sim >= 0.72 and (d_eff <= LARGE_BLDG_NAME_MATCH_RADIUS_M):
                        # Large commercial footprint (e.g. cinema/grocery) where entrance node is >15m from centroid
                        if disjoint_hnum and sim < 0.88:
                            continue
                        score = (2.0 * sim) + (0.6 if same_hnum else 0.0) + max(0.0, 0.5 - d_eff / 70.0)
                        if score > best_score:
                            best_score = score
                            best_osm = osm_b

        if best_osm is not None:
            vlm_merged_into_osm += 1
            best_osm["source"] = "osm+vlm"
            if not best_osm.get("bldg_id"):
                best_osm["bldg_id"] = cand["bldg_id"]
            if not best_osm.get("fdir") and cand["fdir"]:
                best_osm["fdir"] = cand["fdir"]
            if cand["awning_color"] and not best_osm.get("awning_color"):
                best_osm["awning_color"] = cand["awning_color"]
            if cand["storefront_glass"]:
                best_osm["storefront_glass"] = True
            if cand["has_parking_lot"]:
                best_osm["has_parking_lot"] = True
            if cand["has_porch"]:
                best_osm["has_porch"] = True
            if not best_osm.get("yard_groundcover"):
                best_osm["yard_groundcover"] = cand["yard_groundcover"]
                best_osm["shrub_density"] = cand["shrub_density"]
            if not best_osm.get("address") and cand["address"]:
                best_osm["address"] = cand["address"]
            # Record clean VLM fascia sign when informative and not an OCR typo of the canonical OSM name
            if cand_sign:
                n_sign, n_osm = norm_text(cand_sign), norm_text(best_osm["name"])
                if n_sign != n_osm and not is_ocr_typo_variant(cand_sign, best_osm["name"]):
                    if not best_osm.get("vlm_sign"):
                        best_osm["vlm_sign"] = cand_sign
            continue

        # Not near an OSM business: only emit standalone VLM storefront if it has a clean real business name
        if not cand_sign:
            vlm_unnamed_skipped += 1
            continue

        # Spatial dedup (within 15 m) & same-parcel/same-name dedup among standalone VLM storefronts
        cand_parcel = cand["bldg_id"].rsplit("-B", 1)[0]
        matched_vlm = None
        for existing in vlm_standalone:
            d = math.hypot(cx - existing["x"], cz - existing["z"])
            ex_parcel = existing["bldg_id"].rsplit("-B", 1)[0]
            same_name = norm_text(cand_sign) == norm_text(existing["name"])
            if d <= DEDUP_RADIUS_M or (same_name and (cand_parcel == ex_parcel or d <= LARGE_BLDG_NAME_MATCH_RADIUS_M)):
                matched_vlm = existing
                break

        if matched_vlm is not None:
            vlm_dups_removed += 1
            if cand["storefront_glass"]:
                matched_vlm["storefront_glass"] = True
            if cand["has_parking_lot"]:
                matched_vlm["has_parking_lot"] = True
            if cand["has_porch"]:
                matched_vlm["has_porch"] = True
            if cand["awning_color"] and not matched_vlm.get("awning_color"):
                matched_vlm["awning_color"] = cand["awning_color"]
            if len(cand["address"]) > len(matched_vlm.get("address", "")):
                matched_vlm["address"] = cand["address"]
            continue

        vlm_standalone.append({
            "id": f"vlm_{cand['bldg_id']}",
            "name": cand_sign,
            "category": cand["business_category"],
            "corridor": cand["corridor"],
            "x": cx,
            "z": cz,
            "source": "vlm",
            "address": cand["address"],
            "bldg_id": cand["bldg_id"],
            "fdir": cand["fdir"],
            "awning_color": cand["awning_color"],
            "storefront_glass": cand["storefront_glass"],
            "has_parking_lot": cand["has_parking_lot"] or lot_index.has_nearby_lot(cx, cz),
            "has_porch": cand["has_porch"],
            "yard_groundcover": cand["yard_groundcover"],
            "shrub_density": cand["shrub_density"],
        })

    # 4. Assemble final sorted compact lists
    all_businesses = [compact_business_record(b) for b in (osm_businesses + vlm_standalone)]
    all_businesses.sort(key=lambda b: (CORRIDOR_ORDER.index(b["corridor"]), b["name"].lower(), b["id"]))

    compact_yards = [compact_yard_record(y) for y in yard_profiles]
    compact_yards.sort(key=lambda y: (CORRIDOR_ORDER.index(y["corridor"]), y["bldg_id"]))

    corridor_counts = {c: 0 for c in CORRIDOR_ORDER}
    for b in all_businesses:
        corridor_counts[b["corridor"]] += 1

    category_counts = dict(collections.Counter(b["category"] for b in all_businesses).most_common())
    source_counts = dict(collections.Counter(b["source"] for b in all_businesses))

    meta = {
        "version": "v15",
        "generator": "scripts/extract_v15_business_catalog.py",
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "axes": osm_data.get("axes", "Godot metres: x east, z south, origin at Station 9"),
        "attribution": "(c) OpenStreetMap contributors, ODbL 1.0 + M1 Ultra Qwen2.5-VL",
        "dedup_radius_m": DEDUP_RADIUS_M,
        "counts": {
            "osm_pois_raw": len(raw_pois),
            "osm_pois_deduped": len(osm_businesses),
            "osm_dups_removed": osm_dups_removed,
            "osm_parking_lots": len(raw_lots),
            "override_files_scanned": files_scanned,
            "override_files_with_v15": len(v15_raw),
            "override_files_skipped_bad_json": bad_json_skipped,
            "vlm_unresolved_coords": unresolved_coords,
            "vlm_artifacts_filtered": artifacts_filtered,
            "vlm_commercial_candidates": len(vlm_commercial_candidates),
            "vlm_merged_into_osm": vlm_merged_into_osm,
            "vlm_standalone_storefronts": len(vlm_standalone),
            "vlm_dups_removed": vlm_dups_removed,
            "vlm_unnamed_skipped": vlm_unnamed_skipped,
            "vlm_storefronts_total": vlm_merged_into_osm + len(vlm_standalone),
            "businesses_total": len(all_businesses),
            "yard_profiles_total": len(compact_yards),
        },
        "sources": source_counts,
        "corridors": corridor_counts,
        "categories": category_counts,
    }

    payload = {
        "meta": meta,
        "businesses": all_businesses,
        "yard_profiles": compact_yards,
    }

    encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")

    # Safety valve if overnight factory grows yard_profiles to thousands of buildings: strip optional address strings from yard_profiles first
    if len(encoded) >= MAX_OUTPUT_BYTES:
        for y in payload["yard_profiles"]:
            y.pop("address", None)
        encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if len(encoded) >= MAX_OUTPUT_BYTES:
        for b in payload["businesses"]:
            b.pop("yard_groundcover", None)
            b.pop("shrub_density", None)
        encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = out_path.with_suffix(".json.tmp")
    tmp_path.write_bytes(encoded)
    os.replace(tmp_path, out_path)

    # Round-trip JSON verification
    verified = json.loads(out_path.read_text(encoding="utf-8"))
    assert isinstance(verified, dict) and set(verified.keys()) == {"meta", "businesses", "yard_profiles"}
    assert len(encoded) < MAX_OUTPUT_BYTES, f"Output {len(encoded)} bytes exceeds {MAX_OUTPUT_BYTES} bytes!"

    elapsed = time.time() - t0
    print(f"=== V15 Business & Yard Catalog Built ({elapsed:.2f}s) ===")
    print(f"Output: {out_path.relative_to(ROOT)} ({len(encoded) / 1024:.1f} KB, {len(encoded):,} bytes)")
    print(
        f"OSM POIs: {len(raw_pois)} raw -> {len(osm_businesses)} deduplicated "
        f"({osm_dups_removed} same-business duplicates within {DEDUP_RADIUS_M:.0f}m merged; "
        f"{len(raw_lots)} surface parking lots indexed)"
    )
    print(
        f"Overrides: {files_scanned} scanned, {len(v15_raw)} with v15_street_details, "
        f"{bad_json_skipped} bad/partial JSON skipped, {artifacts_filtered} OCR/watermark artifacts filtered"
    )
    print(
        f"VLM Storefronts: {vlm_merged_into_osm + len(vlm_standalone)} total "
        f"({vlm_merged_into_osm} merged onto OSM POIs + {len(vlm_standalone)} new standalone VLM storefronts; "
        f"{vlm_dups_removed} duplicate VLM storefronts merged, {vlm_unnamed_skipped} unnamed commercial skipped)"
    )
    print(f"Catalog Totals: {len(all_businesses)} businesses, {len(compact_yards)} yard_profiles")
    print("Corridor Breakdown (businesses):")
    for corr in CORRIDOR_ORDER:
        print(f"  {corr:10s}: {corridor_counts[corr]:4d}")
    print("JSON Validation: PASS (0 errors)")
    return verified


def main() -> None:
    ap = argparse.ArgumentParser(description="Merge OSM Portland POIs + M1 Ultra Qwen2.5-VL v15_street_details.")
    ap.add_argument("--out", type=Path, default=OUT_PATH, help="Output JSON path")
    args = ap.parse_args()
    build_catalog(out_path=args.out)


if __name__ == "__main__":
    main()
