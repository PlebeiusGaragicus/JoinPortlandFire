#!/usr/bin/env python3
"""Visual Image-First Changelog Generator for Portland Fire Station 9.

Scans `docs/media/v15_truelife/` AND `docs/media/changelog/` (including any nested
folders and optional `captions.json` / `manifest.json` metadata) and generates:
  1. `CHANGELOG.md` — Scannable GitHub Markdown 2-column HTML `<table>` image cards
     grouped into 5 Visual Gallery Categories (zero endless bullet lists).
  2. `docs/changelog.html` — Sleek dark-glass responsive visual gallery webpage with
     category filter pills, hover-zoom cards, full-resolution click lightbox, and
     back links to `index.html` and `play/`.

Adding a future visual update is effortless: drop any JPEG, PNG, WebP, or GIF into
`docs/media/changelog/` (or `docs/media/v15_truelife/`) and re-run this script.

Zero external Python dependencies (Python 3.9+ stdlib only).

Examples:
  python3 scripts/generate_visual_changelog.py --help
  python3 scripts/generate_visual_changelog.py --dry-run
  python3 scripts/generate_visual_changelog.py --verify-links
  python3 scripts/generate_visual_changelog.py --media-dir docs/media/v15_truelife --changelog-dir docs/media/changelog --verify-links
"""

from __future__ import annotations

import argparse
import dataclasses
import datetime as dt
import html
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re
import struct
import sys
from typing import Any, Dict, List, Optional, Sequence, Tuple
from urllib.parse import unquote

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_MEDIA_DIR = REPO_ROOT / "docs" / "media" / "v15_truelife"
DEFAULT_CHANGELOG_DIR = REPO_ROOT / "docs" / "media" / "changelog"
DEFAULT_MD_OUT = REPO_ROOT / "CHANGELOG.md"
DEFAULT_HTML_OUT = REPO_ROOT / "docs" / "changelog.html"

GITHUB_REPO_URL = "https://github.com/PlebeiusGaragicus/JoinPortlandFire"
GITHUB_PAGES_URL = "https://plebeiusgaragicus.github.io/JoinPortlandFire/"
GITHUB_PLAY_URL = "https://plebeiusgaragicus.github.io/JoinPortlandFire/play/"
GITHUB_CHANGELOG_URL = "https://plebeiusgaragicus.github.io/JoinPortlandFire/changelog.html"

STILL_EXTS = {".jpg", ".jpeg", ".png", ".webp"}
IMAGE_EXTS = STILL_EXTS | {".gif"}
MEDIA_EXTS = IMAGE_EXTS | {".mp4"}

# Clean player-facing proper nouns & acronyms for auto-humanized filenames.
# Intentionally strips internal version/wave codes so every card reads cleanly.
STRIP_PREFIX_RE = re.compile(
    r"^(?:\d{4}[-_]\d{2}[-_]\d{2}[-_]+)?(?:(?:anim|video|shot|cap|img)[-_]+)?(?:v\d+[a-z]{0,2}[-_]+)?(?:\d+[a-z]?[-_]+)?",
    re.IGNORECASE,
)

TITLE_TOKEN_OVERRIDES: Dict[str, str] = {
    "pfr": "PF&R",
    "fma": "FMA",
    "fma9": "FMA 09",
    "fma09": "FMA 09",
    "hdr": "HDR",
    "edr": "EDR",
    "boec": "BOEC",
    "gps": "GPS",
    "hud": "HUD",
    "scba": "SCBA",
    "msa": "MSA",
    "g1": "G1",
    "pass": "PASS",
    "lunar": "LUNAR",
    "mayday": "MAYDAY",
    "rit": "RIT",
    "flir": "FLIR",
    "k65": "K65",
    "tic": "TIC",
    "ppv": "PPV",
    "bh20": "BH-20",
    "ppb": "PPB",
    "sert": "SERT",
    "bearcat": "BearCat",
    "mcso": "MCSO",
    "suv": "SUV",
    "pge": "PGE",
    "pbot": "PBOT",
    "amr": "AMR",
    "ems": "EMS",
    "mvc": "MVC",
    "lel": "LEL",
    "lel100": "100% LEL",
    "ac250": "AC-250",
    "lifepak": "LIFEPAK",
    "altair": "ALTAIR",
    "4xr": "4XR",
    "stihl": "Stihl",
    "blowhard": "BlowHard",
    "stryker": "Stryker",
    "holmatro": "Holmatro",
    "1p": "1P",
    "3p": "3P",
    "3d": "3D",
    "pnw": "PNW",
    "se": "SE",
    "ne": "NE",
    "nw": "NW",
    "sw": "SW",
    "trimet": "TriMet",
    "gillig": "Gillig",
    "walkin": "Walk-In",
    "multihit": "Multi-Hit",
    "alcoa": "Alcoa",
    "romex": "Romex",
    "code3": "Code-3",
    "engine9": "Engine 9",
    "station9": "Station 9",
    "truck25": "Truck 25",
    "fredmeyer": "Fred Meyer",
    "coecircle": "Coe Circle",
    "joanofarc": "Joan of Arc",
    "wallhug": "Wall-Hug",
    "curby": "Curby",
    "and": "&",
}


# ---------------------------------------------------------------------------
# Visual Gallery Category Definitions
# ---------------------------------------------------------------------------

@dataclasses.dataclass(frozen=True)
class CategorySpec:
    key: str
    slug: str
    title: str
    pill_label: str
    subtitle: str
    accent: str


CATEGORIES: Tuple[CategorySpec, ...] = (
    CategorySpec(
        key="fire_smoke",
        slug="fire--smoke-realism",
        title="Fire & Smoke Realism",
        pill_label="Fire & Smoke",
        subtitle="Volumetric 6-stage Reading Smoke, HDR flashover & backdraft, and live white-steam water reads.",
        accent="#ff6b35",
    ),
    CategorySpec(
        key="props_gear",
        slug="firefighter-survival--equipment",
        title="Firefighter Survival & Equipment",
        pill_label="Props & Gear",
        subtitle="1P SCBA visor optics, live mic MAYDAY & PASS strobe, PPV fan, LIFEPAK 35, and sculpted hand tools.",
        accent="#e12d39",
    ),
    CategorySpec(
        key="vehicles_fleet",
        slug="vehicles--portland-civic-fleet",
        title="Vehicles & Portland Civic Fleet",
        pill_label="Vehicles & Fleet",
        subtitle="Solid-mass Engine 9, PF&R Truck 25 aerial, walk-in TriMet bus, 19-part Portland cars, and official agency fleet.",
        accent="#38d9f5",
    ),
    CategorySpec(
        key="buildings_portland",
        slug="portland-landmarks-facades--infrastructure",
        title="Portland Landmarks, Facades & Infrastructure",
        pill_label="Buildings & Portland",
        subtitle="1,000+ real Portland facades, Hawthorne Fred Meyer, Coe Circle, Laurelhurst gates, PNW foliage, meters, powerlines, and bins.",
        accent="#2ee58d",
    ),
    CategorySpec(
        key="physics_hud",
        slug="destruction-physics--studio-hud",
        title="Destruction, Physics & Studio HUD",
        pill_label="Physics & HUD",
        subtitle='16"-OC wall skeletons, falling trees, 12 m hydrant geysers, solid collisions, clean HUD, and Safety Officer debrief.',
        accent="#f5b83d",
    ),
)

CATEGORY_BY_KEY: Dict[str, CategorySpec] = {c.key: c for c in CATEGORIES}


# ---------------------------------------------------------------------------
# Curated Visual Card Classification Rules
# pattern -> (category_key, sort_rank, short_bold_title, one_line_caption)
# Ordered from most specific to most general. Zero dev/version jargon!
# ---------------------------------------------------------------------------

CURATED_VISUAL_RULES: Tuple[Tuple[str, str, int, str, str], ...] = (
    # --- 1. Fire & Smoke Realism ---
    (
        r"anim_.*(reading_smoke|smoke|flashover|backdraft|v15s)",
        "fire_smoke",
        10,
        "Volumetric Reading Smoke & HDR Fire (Live Motion)",
        "Cycles laminar incipient smoke, brown attic eaves, pumping black fire, HDR flashover, and white steam.",
    ),
    (
        r"(v15s_01|incipient|laminar)",
        "fire_smoke",
        11,
        "Stage 1: Incipient Laminar Smoke",
        "Thin, slow-rising light-grey smoke venting cleanly above a high neutral plane.",
    ),
    (
        r"(v15s_02|attic.*eave|eave.*push|brown.*wood)",
        "fire_smoke",
        12,
        "Stage 2: Pressurized Brown Attic Eave Smoke",
        "Dense tan-brown structural wood smoke pushing out under roof soffits and eaves.",
    ),
    (
        r"(v15s_03|vent.*limited|pumping.*black)",
        "fire_smoke",
        13,
        "Stage 3: Vent-Limited Pumping Black Fire",
        "Fuel-rich, oxygen-starved turbulent black smoke pulsing hard at the doorway.",
    ),
    (
        r"(v15s_04|door.*open|flow.*path|flashover)",
        "fire_smoke",
        14,
        "Stage 4: Door-Open Flow-Path Flashover",
        "Fresh intake air ignites superheated ceiling gases into blinding HDR rollover flames.",
    ),
    (
        r"(v15s_05|backdraft|fireball)",
        "fire_smoke",
        15,
        "Stage 5: Backdraft Detonation & Fireball",
        "Inrushing air detonates trapped smoke into an over-pressurized exterior fireball.",
    ),
    (
        r"(v15s_06|water.*read|water.*steam|chief.*water|white.*steam)",
        "fire_smoke",
        16,
        "Stage 6: Chief 360° White Steam Water Read",
        "Interior hoseline cooling shifts doorway exhaust to soft white steam while brown eaves flag extension.",
    ),
    (
        r"v15s_",
        "fire_smoke",
        19,
        "Volumetric Reading Smoke & HDR Fire",
        "Real-time compartment smoke dynamics and brilliant HDR fire illumination.",
    ),

    # --- 2. Firefighter Survival & Equipment ---
    (
        r"anim_.*(scba|visor|mayday|survival|pass|v15f)",
        "props_gear",
        20,
        "1P SCBA Visor Wipe, PASS Strobe & MAYDAY (Live Motion)",
        "Gloved visor droplet wipe, internal MSA G1 air LEDs, and emergency PASS alarm strobe.",
    ),
    (
        r"(v15fg_01|scba|visor|steam.*droplet|wall.*hug)",
        "props_gear",
        21,
        "1P SCBA Visor, Steam Droplets & Wall-Hug Search",
        "Fogging facepiece with gloved [V] wipe, internal air-pressure LEDs, and blackout wall orientation.",
    ),
    (
        r"(v15fg_02|mayday|lunar|pass.*strobe|rit)",
        "props_gear",
        22,
        "Live Mic MAYDAY, LUNAR Card & PASS Strobe",
        "Push-to-talk [M] MAYDAY radio with LUNAR card, 95 dB PASS strobe, and RIT rescue dispatch.",
    ),
    (
        r"(blowhard|bh20|bh_20|ppv.*fan|ppv)",
        "props_gear",
        23,
        "BlowHard BH-20 Quickee PPV Fan",
        "Sculpted battery-powered positive-pressure ventilation fan staged at the entryway to clear smoke.",
    ),
    (
        r"(lifepak|stryker|cardiac|ems.*monitor|cot|stretcher)",
        "props_gear",
        24,
        "Stryker LIFEPAK 35 Monitor & EMS Gear",
        "High-detail Stryker LIFEPAK 35 cardiac monitor/defibrillator and patient transport equipment.",
    ),
    (
        r"(stihl|vent.*saw|chainsaw|flir|k65|altair|4xr|hero.*prop|fireground.*prop|tools.*lineup)",
        "props_gear",
        25,
        "Stihl Vent Saw, FLIR K65 TIC & ALTAIR 4XR",
        "Sculpted firefighter hand tools: Stihl MS 462 chainsaw, thermal imaging camera, and 4-gas detector.",
    ),
    (
        r"(holmatro|jaws.*life|extrication)",
        "props_gear",
        26,
        "Holmatro Jaws of Life Extrication",
        "Hydraulic rescue spreader and cutter prying jammed doors on wrecked vehicles.",
    ),
    (
        r"(v15a_04|pitched.*roof|unburned.*cut|roof.*vent)",
        "props_gear",
        27,
        "Pitched-Roof Ventilation Cut",
        "Chainsaw ventilation kerfs on sloped SE Portland Craftsman roofs with realistic footing.",
    ),
    (
        r"(v15a_05|throw.*anywhere|tall.*ladder|extension.*ladder)",
        "props_gear",
        28,
        "Throw-Anywhere 24-ft Extension Ladder",
        "Position and climb the aluminum ground ladder against any building face on the block.",
    ),
    (
        r"(roof.*sound|fall.*through|collapse)",
        "props_gear",
        29,
        "Long-Tool Roof Sounding & Collapse Risk",
        "Probe spongy fire-weakened roof decking with a roof hook before committing weight.",
    ),

    # --- 3. Vehicles & Portland Civic Fleet ---
    (
        r"anim_.*(engine9|slat|bus|trimet|truck25|fleet|crash|beamng|v15a|v15k|v15l)",
        "vehicles_fleet",
        30,
        "Engine 9 Slats, Walk-In TriMet Bus & Fleet (Live Motion)",
        "Articulating roll-up compartments, rotating Alcoa wheels, and multi-part Portland traffic.",
    ),
    (
        r"(v15a_01b|rear.*slat|hose.*bed|dual.*wheel)",
        "vehicles_fleet",
        32,
        "Engine 9 Rear Roll-Up Slats & Live Hose Bed",
        "Articulating rear compartment slats, packed attack/supply hose beds, and dual rear Alcoa wheels.",
    ),
    (
        r"(v15a_01_|engine9.*slat|alcoa|solid.*mass.*engine)",
        "vehicles_fleet",
        31,
        "Solid-Mass Engine 9 & Articulating Roll-Up Slats",
        "16-slat aluminum compartment doors sliding cleanly into overhead tracks with rotating Alcoa wheels.",
    ),
    (
        r"(v15c_06|clearcoat|aaa.*crew|crewmate)",
        "vehicles_fleet",
        33,
        "Engine 9 Clearcoat Finish & PF&R Crewmates",
        "Deep crimson automotive clearcoat alongside animated crewmates and crisp HDR LED signals.",
    ),
    (
        r"(truck25|truck_25|aerial.*ladder|100ft|tiller)",
        "vehicles_fleet",
        34,
        "PF&R Truck 25 — 100-ft Aerial Ladder",
        "Portland Fire & Rescue heavy ladder truck with 100-ft elevated aerial boom and outriggers.",
    ),
    (
        r"(v15a_02|trimet.*exterior|bus.*exterior|bus.*boarding|gillig.*ext)",
        "vehicles_fleet",
        35,
        "Walk-In TriMet Gillig Low-Floor Bus",
        "Authentic Portland TriMet transit bus with LED route headsign and open boarding doorways.",
    ),
    (
        r"(v15a_03|trimet.*interior|bus.*interior|bus.*aisle|gillig.*int)",
        "vehicles_fleet",
        36,
        "Walk-In TriMet Bus Cabin & Aisle",
        "Step right aboard to check passengers along the full walkable aisle, stanchions, and driver cockpit.",
    ),
    (
        r"(v15b_02|beamng|stage3|car.*crash|19part|peeling|airbag|portland.*car|v15k)",
        "vehicles_fleet",
        37,
        "6 Real 19-Part Portland Cars — Peeling Parts & Airbags",
        "Multi-hit crash physics with detaching bumpers/hoods, shattered glass, deployed airbags, and engine fire.",
    ),
    (
        r"(ppb|interceptor|sert|bearcat|mcso|sheriff|federal.*suv|law.*enforce)",
        "vehicles_fleet",
        38,
        "PPB Interceptor, SERT BearCat, MCSO & Federal SUV",
        "Official Portland law-enforcement response fleet securing intersections and tactical perimeters.",
    ),
    (
        r"(pge.*bucket|bucket.*truck|pbot|trimet.*sup|garbage.*truck|civic.*fleet|utility.*fleet|v15l)",
        "vehicles_fleet",
        39,
        "PGE Bucket Truck, PBOT, TriMet Sup & Garbage Truck",
        "Living Portland civic & utility fleet responding to downed powerlines, road closures, and city routes.",
    ),
    (
        r"(chief.*c4|amr|ambulance|pump.*panel)",
        "vehicles_fleet",
        39,
        "Command & EMS Apparatus",
        "Battalion Chief C4, AMR Medic 309, and direct interactive 3D Pierce pump operations.",
    ),

    # --- 4. Portland Landmarks, Facades & Infrastructure ---
    (
        r"anim_.*(portland|hawthorne|fred|chavez|pnw|aerial|city|v15c|radiant|powerline|pge|v15g)",
        "buildings_portland",
        40,
        "SE Portland Landmarks, Facades & Utility Grid (Live Motion)",
        "Real neighborhood storefronts, Fred Meyer, Coe Circle, PNW foliage, and arcing PGE wires.",
    ),
    (
        r"(v15c_05|chavez.*storefront|real.*storefront|parallax.*window|facade)",
        "buildings_portland",
        41,
        "1,000+ Real Portland Facades & Parallax Windows",
        "Real SE Portland storefronts and homes with street-accurate signage and depth-lit interior windows.",
    ),
    (
        r"(v15c_01|fred.*meyer)",
        "buildings_portland",
        42,
        "Hawthorne Fred Meyer & Surface/Roof Parking",
        "3805 SE Hawthorne flagship complete with full north parking lot and covered west roof deck.",
    ),
    (
        r"(v15c_02|coe.*circle|joan.*arc)",
        "buildings_portland",
        43,
        "Coe Circle — Joan of Arc Equestrian Monument",
        "Historic 1925 gilded bronze statue and stone pedestal centering the NE Chavez & Glisan roundabout.",
    ),
    (
        r"(v15c_03|laurelhurst.*gate|sandstone.*gate|parking.*lot)",
        "buildings_portland",
        44,
        "Laurelhurst 1910 Sandstone Gates & Parking Lots",
        "Iconic stone entry piers and iron arches at NE Chavez & Stark beside city-wide neighborhood parking.",
    ),
    (
        r"(v15c_04|farcry|pnw.*foliage|micro.*landscap|roof.*clear)",
        "buildings_portland",
        45,
        "Lush PNW Foliage & Micro-Landscaped Yards",
        "Over 23,000 hand-placed sword ferns, salal, hydrangeas, and rhododendrons across 478 yards.",
    ),
    (
        r"(v15b_04|nw.*natural|gas.*meter|electric.*meter|glass.*dome|pge.*meter|lel100|ac250)",
        "buildings_portland",
        46,
        "NW Natural Gas & PGE Glass-Dome Electric Meters",
        "Authentic residential utility meters — including sheared gas risers venting 100% LEL plumes.",
    ),
    (
        r"(v15fg_04|pge.*trans|transformer|powerline|downed.*arc|3tier.*wire|utility.*grid)",
        "buildings_portland",
        47,
        "PGE Pole Transformers & Downed Powerline Arcs",
        "Overhead utility poles, cylindrical transformers, and live severed lines arcing across wet streets.",
    ),
    (
        r"(v15fg_03|radiant|exposure|curby|dumpster|melted.*bin|bins)",
        "buildings_portland",
        48,
        "Portland Curby Bins, Dumpsters & Radiant Heat",
        "Signature green compost, blue recycling, and yellow glass bins plus 230 dumpsters that warp near fire.",
    ),

    # --- 5. Destruction, Physics & Studio HUD ---
    (
        r"anim_.*(tree|hydrant|ragdoll|skeleton|wall|hud|minimap|v15b)",
        "physics_hud",
        50,
        "Destruction Physics, Hydrant Geysers & Ragdolls (Live Motion)",
        "Falling roadside trees, 12 m exploding hydrant geysers, and realistic collision physics.",
    ),
    (
        r"(v15b_01|wall.*skeleton|studs.*batt|romex|framing)",
        "physics_hud",
        51,
        '16"-OC Structural Wall Skeletons',
        "Breaching drywall exposes Douglas fir studs, pink fiberglass insulation, copper pipes, and wiring.",
    ),
    (
        r"(v15b_03|falling.*tree|hydrant.*geyser|geyser)",
        "physics_hud",
        52,
        "Whole Falling Trees & 12 m Hydrant Geysers",
        "Impact-sheared Portland hydrants erupt 12 meters high while struck roadside trees topple into lanes.",
    ),
    (
        r"(collision|furniture|yard.*prop|street.*sign|pole.*collis)",
        "physics_hud",
        53,
        "Solid Furniture, Yard, Pole & Sign Collisions",
        "Full physical collision across interior furniture, neighborhood yards, utility poles, and street signs.",
    ),
    (
        r"(minimap|radar|studio.*hud|controls.*overlay|v15_00|boot.*splash|splash)",
        "physics_hud",
        54,
        "Top-Right Tactical Minimap & Clean Studio HUD",
        "Uncluttered HUD with zoomable top-right radar, crisp status telemetry, and [?] controls overlay.",
    ),
    (
        r"(v15b_05|skeleton3d|ragdoll|citizen)",
        "physics_hud",
        55,
        "Articulated Citizens & Full-Body Ragdolls",
        "Walking Portland pedestrians with seamless physical ragdoll handoff for rescue and MVC scenes.",
    ),
    (
        r"(v15b_06|safety.*accountability|investigation.*debrief|safety.*officer)",
        "physics_hud",
        56,
        "PF&R Safety Officer Accountability Debrief",
        "Apparatus crashes, building strikes, or civilian hazards trigger formal Safety Officer review.",
    ),
)


# ---------------------------------------------------------------------------
# Data Structures
# ---------------------------------------------------------------------------

@dataclasses.dataclass
class VisualEntry:
    entry_id: str
    category: str
    sort_rank: int
    title: str
    caption: str
    source_tag: str  # "changelog" | "showcase"
    is_motion: bool
    is_tour: bool
    md_image_rel: str        # Relative to repo root for CHANGELOG.md
    html_image_rel: str      # Relative to docs/ for docs/changelog.html
    disk_image_path: Path
    md_mp4_rel: Optional[str] = None
    html_mp4_rel: Optional[str] = None
    disk_mp4_path: Optional[Path] = None
    html_poster_rel: Optional[str] = None
    disk_poster_path: Optional[Path] = None
    width: Optional[int] = None
    height: Optional[int] = None
    date_label: Optional[str] = None


@dataclasses.dataclass
class ScanResult:
    entries: List[VisualEntry]
    tour_entry: Optional[VisualEntry]
    by_category: Dict[str, List[VisualEntry]]
    scanned_dirs: List[Tuple[str, Path, bool]]  # (label, path, existed)
    total_files_found: int


# ---------------------------------------------------------------------------
# Pure-Python Helpers
# ---------------------------------------------------------------------------

def natural_key(text: str) -> List[Any]:
    return [int(tok) if tok.isdigit() else tok.lower() for tok in re.split(r"(\d+)", text)]


def read_image_dims(path: Path) -> Tuple[Optional[int], Optional[int]]:
    ext = path.suffix.lower()
    try:
        data = path.read_bytes()
    except OSError:
        return None, None
    if ext == ".png" and len(data) >= 24 and data[:8] == b"\x89PNG\r\n\x1a\n":
        w, h = struct.unpack(">II", data[16:24])
        return w, h
    if ext == ".gif" and len(data) >= 10 and data[:6] in (b"GIF87a", b"GIF89a"):
        w, h = struct.unpack("<HH", data[6:10])
        return w, h
    if ext in (".jpg", ".jpeg") and len(data) >= 4 and data[:2] == b"\xff\xd8":
        i = 2
        n = len(data)
        while i < n - 1:
            if data[i] != 0xFF:
                i += 1
                continue
            while i < n and data[i] == 0xFF:
                i += 1
            if i >= n:
                break
            marker = data[i]
            i += 1
            if marker in (0xD8, 0xD9, 0x01) or (0xD0 <= marker <= 0xD7):
                continue
            if marker == 0xDA or i + 2 > n:
                break
            seg_len = struct.unpack(">H", data[i : i + 2])[0]
            if seg_len < 2 or i + seg_len > n:
                break
            if marker in (0xC0, 0xC1, 0xC2, 0xC3) and seg_len >= 7:
                h, w = struct.unpack(">HH", data[i + 3 : i + 7])
                return w, h
            i += seg_len
    return None, None


def humanize_stem(stem: str) -> str:
    cleaned = STRIP_PREFIX_RE.sub("", stem).strip("_- ")
    if not cleaned:
        cleaned = re.sub(r"^(anim|video)_", "", stem, flags=re.IGNORECASE)
    raw_parts = [p for p in re.split(r"[_\-\s]+", cleaned) if p]
    words: List[str] = []
    for part in raw_parts:
        low = part.lower()
        # Drop stray version codenames like v15, v15a, v15fg
        if re.match(r"^v\d+[a-z]{0,2}$", low):
            continue
        if low in TITLE_TOKEN_OVERRIDES:
            words.append(TITLE_TOKEN_OVERRIDES[low])
            continue
        subtokens = re.findall(r"[A-Z]+(?=[A-Z][a-z]|\d|$)|[A-Z]?[a-z]+\d*|\d+[A-Za-z]*", part)
        if not subtokens:
            subtokens = [part]
        for st in subtokens:
            sl = st.lower()
            if re.match(r"^v\d+[a-z]{0,2}$", sl):
                continue
            if sl in TITLE_TOKEN_OVERRIDES:
                words.append(TITLE_TOKEN_OVERRIDES[sl])
            elif st.isupper() and len(st) <= 5:
                words.append(st)
            elif sl.isdigit():
                words.append(st)
            else:
                words.append(st[0].upper() + st[1:])
    return " ".join(words) or stem


def extract_date_from_path(rel_posix: str) -> Optional[str]:
    m = re.search(r"(20\d{2}-\d{2}-\d{2})", rel_posix)
    return m.group(1) if m else None


def is_tour_name(name: str) -> bool:
    low = name.lower()
    return any(tok in low for tok in ("highlights_tour", "showcase_tour", "hero_tour", "hero_banner", "v15_tour"))


def classify_visual(stem: str, rel_posix: str, is_motion: bool) -> Tuple[str, int, str, str]:
    probe = f"{rel_posix.lower()} {stem.lower()}"
    for pattern, cat_key, rank, title, caption in CURATED_VISUAL_RULES:
        if re.search(pattern, probe):
            if is_motion and "(live motion)" not in title.lower() and not pattern.startswith("anim_"):
                title = f"{title} (Motion)"
            return cat_key, rank, title, caption

    # Keyword fallback for newly dropped props, vehicles, facades, fire, or HUD captures
    low = probe
    if any(k in low for k in ("smoke", "fire", "flame", "flashover", "backdraft", "steam", "attic", "eave", "rollover")):
        cat_key, rank = "fire_smoke", 18
    elif any(k in low for k in ("scba", "visor", "mask", "mayday", "lunar", "pass", "rit", "ppv", "blowhard", "lifepak", "stryker", "stihl", "saw", "flir", "tic", "altair", "4xr", "halligan", "holmatro", "jaws", "ladder", "turnout", "helmet", "tool", "prop", "gear")):
        cat_key, rank = "props_gear", 28
    elif any(k in low for k in ("engine9", "truck", "aerial", "bus", "trimet", "gillig", "car", "vehicle", "fleet", "ppb", "interceptor", "sert", "bearcat", "mcso", "sheriff", "federal", "bucket", "pbot", "garbage", "amr", "ambulance", "subaru", "prius", "civic", "tacoma", "sprinter", "airbag", "crash", "wheel")):
        cat_key, rank = "vehicles_fleet", 38
    elif any(k in low for k in ("facade", "building", "storefront", "hawthorne", "fred", "chavez", "coe", "joan", "laurelhurst", "gate", "parking", "foliage", "pnw", "fern", "meter", "transformer", "powerline", "wire", "pge", "curby", "dumpster", "bin", "radiant", "exposure", "landmark", "portland")):
        cat_key, rank = "buildings_portland", 48
    else:
        cat_key, rank = "physics_hud", 58

    title = humanize_stem(stem)
    if is_motion:
        title = f"{title} (Motion)"
    cat = CATEGORY_BY_KEY[cat_key]
    caption = f"Visual update in {cat.title} — captured directly in-engine."
    return cat_key, rank, title, caption


def _load_sidecar_captions(directory: Path) -> Dict[str, Dict[str, Any]]:
    """Load optional captions.json / changelog.json metadata from a media folder."""
    merged: Dict[str, Dict[str, Any]] = {}
    for fname in ("captions.json", "changelog.json"):
        p = directory / fname
        if not p.is_file():
            continue
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            print(f"[WARN] Could not parse sidecar metadata {p}: {exc}", file=sys.stderr)
            continue
        if isinstance(raw, dict):
            entries = raw.get("entries") if isinstance(raw.get("entries"), dict) else raw
            for k, v in entries.items():
                if isinstance(v, dict):
                    merged[str(k).lower()] = v
    return merged


def _compute_prefixes(target_dir: Path, repo_root: Path, default_rel_under_docs: str) -> Tuple[str, str]:
    """Return (md_prefix_from_repo_root, html_prefix_from_docs_dir)."""
    docs_root = (repo_root / "docs").resolve()
    resolved = target_dir.resolve()
    try:
        rel_repo = resolved.relative_to(repo_root.resolve()).as_posix()
        md_prefix = rel_repo.rstrip("/")
    except ValueError:
        md_prefix = f"docs/{default_rel_under_docs}".rstrip("/")

    try:
        rel_docs = resolved.relative_to(docs_root).as_posix()
        html_prefix = rel_docs.rstrip("/")
    except ValueError:
        html_prefix = default_rel_under_docs.rstrip("/")
    return md_prefix, html_prefix


def _normalize_motion_stem(stem: str) -> str:
    low = stem.lower()
    if low.startswith("video_"):
        return "anim_" + stem[6:]
    return stem


def scan_media_sources(
    media_dir: Path,
    changelog_dir: Path,
    repo_root: Path,
) -> ScanResult:
    """Scan both changelog_dir (priority) and media_dir for visual entries."""
    sources: List[Tuple[str, Path, str, str]] = []
    cl_md_pre, cl_html_pre = _compute_prefixes(changelog_dir, repo_root, "media/changelog")
    v15_md_pre, v15_html_pre = _compute_prefixes(media_dir, repo_root, "media/v15_truelife")

    # Changelog additions scanned first so custom drops in docs/media/changelog/ take precedence on stem conflicts.
    sources.append(("changelog", changelog_dir, cl_md_pre, cl_html_pre))
    if media_dir.resolve() != changelog_dir.resolve():
        sources.append(("showcase", media_dir, v15_md_pre, v15_html_pre))

    scanned_dirs: List[Tuple[str, Path, bool]] = []
    all_entries: List[VisualEntry] = []
    tour_entry: Optional[VisualEntry] = None
    seen_stems: set[str] = set()
    total_files_found = 0

    for source_tag, root_dir, md_prefix, html_prefix in sources:
        existed = root_dir.is_dir()
        scanned_dirs.append((source_tag, root_dir, existed))
        if not existed:
            continue

        sidecar = _load_sidecar_captions(root_dir)
        files: List[Path] = []
        for p in sorted(root_dir.rglob("*"), key=lambda x: natural_key(x.relative_to(root_dir).as_posix())):
            if not p.is_file():
                continue
            if any(part.startswith(".") for part in p.relative_to(root_dir).parts):
                continue
            if p.suffix.lower() in MEDIA_EXTS:
                files.append(p)

        total_files_found += len(files)

        stills: List[Path] = [p for p in files if p.suffix.lower() in STILL_EXTS]
        gifs: List[Path] = [p for p in files if p.suffix.lower() == ".gif"]
        mp4s: List[Path] = [p for p in files if p.suffix.lower() == ".mp4"]

        still_by_relstem: Dict[str, Path] = {}
        for sp in stills:
            rel_s = sp.relative_to(root_dir).with_suffix("").as_posix().lower()
            still_by_relstem[rel_s] = sp
            still_by_relstem.setdefault(sp.stem.lower(), sp)

        mp4_by_norm: Dict[str, Path] = {}
        for mp in mp4s:
            mp4_by_norm[mp.stem.lower()] = mp
            mp4_by_norm[_normalize_motion_stem(mp.stem).lower()] = mp

        used_mp4s: set[Path] = set()
        used_anim_posters: set[Path] = set()

        # 1. Process GIFs (and pair matching MP4 / poster)
        for gp in gifs:
            rel_posix = gp.relative_to(root_dir).as_posix()
            norm_key = _normalize_motion_stem(gp.stem).lower()
            if norm_key in seen_stems:
                continue
            seen_stems.add(norm_key)

            paired_mp4 = mp4_by_norm.get(gp.stem.lower()) or mp4_by_norm.get(norm_key)
            if paired_mp4:
                used_mp4s.add(paired_mp4)

            stripped = re.sub(r"^(anim|video)_", "", gp.stem.lower())
            poster_path: Optional[Path] = None
            for cand in (gp.stem.lower(), norm_key, stripped):
                if cand in still_by_relstem:
                    poster_path = still_by_relstem[cand]
                    if poster_path.name.lower().startswith("anim_"):
                        used_anim_posters.add(poster_path)
                    break

            is_tour = is_tour_name(gp.name)
            cat_key, rank, title, caption = classify_visual(gp.stem, rel_posix, is_motion=True)
            meta = sidecar.get(rel_posix.lower()) or sidecar.get(gp.name.lower()) or {}
            if meta.get("category") in CATEGORY_BY_KEY:
                cat_key = str(meta["category"])
            if meta.get("title"):
                title = str(meta["title"]).strip()
            if meta.get("caption"):
                caption = str(meta["caption"]).strip()
            if is_tour and not meta.get("title"):
                title = "Highlights Tour — SE Portland & Station 9"
                caption = "Animated tour spanning volumetric Reading Smoke, SCBA survival, real Portland landmarks, and apparatus."

            w, h = read_image_dims(gp)
            mp4_rel_posix = paired_mp4.relative_to(root_dir).as_posix() if paired_mp4 else None
            poster_rel_posix = poster_path.relative_to(root_dir).as_posix() if poster_path else None

            entry = VisualEntry(
                entry_id=f"{source_tag}:{rel_posix}",
                category=cat_key,
                sort_rank=(0 if source_tag == "changelog" else 100) + rank,
                title=title,
                caption=caption,
                source_tag=source_tag,
                is_motion=True,
                is_tour=is_tour,
                md_image_rel=f"{md_prefix}/{rel_posix}",
                html_image_rel=f"{html_prefix}/{rel_posix}",
                disk_image_path=gp,
                md_mp4_rel=f"{md_prefix}/{mp4_rel_posix}" if mp4_rel_posix else None,
                html_mp4_rel=f"{html_prefix}/{mp4_rel_posix}" if mp4_rel_posix else None,
                disk_mp4_path=paired_mp4,
                html_poster_rel=f"{html_prefix}/{poster_rel_posix}" if poster_rel_posix else None,
                disk_poster_path=poster_path,
                width=w,
                height=h,
                date_label=str(meta["date"]) if meta.get("date") else extract_date_from_path(rel_posix),
            )
            if is_tour and tour_entry is None:
                tour_entry = entry
            else:
                all_entries.append(entry)

        # 2. Process Still Images (JPEG / PNG / WebP)
        for sp in stills:
            if sp in used_anim_posters:
                continue
            rel_posix = sp.relative_to(root_dir).as_posix()
            stem_key = sp.stem.lower()
            if stem_key in seen_stems:
                continue
            seen_stems.add(stem_key)

            cat_key, rank, title, caption = classify_visual(sp.stem, rel_posix, is_motion=False)
            meta = sidecar.get(rel_posix.lower()) or sidecar.get(sp.name.lower()) or {}
            if meta.get("category") in CATEGORY_BY_KEY:
                cat_key = str(meta["category"])
            if meta.get("title"):
                title = str(meta["title"]).strip()
            if meta.get("caption"):
                caption = str(meta["caption"]).strip()

            w, h = read_image_dims(sp)
            all_entries.append(
                VisualEntry(
                    entry_id=f"{source_tag}:{rel_posix}",
                    category=cat_key,
                    sort_rank=(0 if source_tag == "changelog" else 100) + rank,
                    title=title,
                    caption=caption,
                    source_tag=source_tag,
                    is_motion=False,
                    is_tour=False,
                    md_image_rel=f"{md_prefix}/{rel_posix}",
                    html_image_rel=f"{html_prefix}/{rel_posix}",
                    disk_image_path=sp,
                    width=w,
                    height=h,
                    date_label=str(meta["date"]) if meta.get("date") else extract_date_from_path(rel_posix),
                )
            )

    all_entries.sort(key=lambda e: (e.sort_rank, natural_key(e.entry_id)))

    # Assign fallback chapter posters to MP4 motions that had no dedicated poster
    by_category: Dict[str, List[VisualEntry]] = {c.key: [] for c in CATEGORIES}
    for e in all_entries:
        by_category.setdefault(e.category, []).append(e)

    for e in all_entries:
        if e.html_mp4_rel and not e.html_poster_rel:
            chap_stills = [x for x in by_category.get(e.category, []) if not x.is_motion]
            if chap_stills:
                e.html_poster_rel = chap_stills[0].html_image_rel
                e.disk_poster_path = chap_stills[0].disk_image_path

    return ScanResult(
        entries=all_entries,
        tour_entry=tour_entry,
        by_category=by_category,
        scanned_dirs=scanned_dirs,
        total_files_found=total_files_found,
    )


# ---------------------------------------------------------------------------
# CHANGELOG.md Renderer (Pure 2-Column HTML Table Image Cards)
# ---------------------------------------------------------------------------

def _render_md_card_td(entry: VisualEntry) -> str:
    img_src = html.escape(entry.md_image_rel, quote=True)
    alt = html.escape(entry.title, quote=True)
    title_html = html.escape(entry.title)
    cap_html = html.escape(entry.caption)
    extra = ""
    if entry.date_label:
        extra += f" · {html.escape(entry.date_label)}"
    if entry.md_mp4_rel:
        mp4_href = html.escape(entry.md_mp4_rel, quote=True)
        extra += f' · <a href="{mp4_href}">MP4</a>'
    return (
        '    <td width="50%" valign="top">\n'
        f'      <img src="{img_src}" alt="{alt}" width="420" /><br/>\n'
        f'      <strong>{title_html}</strong><br/>\n'
        f'      <sub>{cap_html}{extra}</sub>\n'
        "    </td>"
    )


def _render_md_table(items: Sequence[VisualEntry]) -> str:
    lines: List[str] = ["<table>"]
    for i in range(0, len(items), 2):
        pair = items[i : i + 2]
        lines.append("  <tr>")
        lines.append(_render_md_card_td(pair[0]))
        if len(pair) == 2:
            lines.append(_render_md_card_td(pair[1]))
        else:
            lines.append('    <td width="50%" valign="top"></td>')
        lines.append("  </tr>")
    lines.append("</table>")
    return "\n".join(lines)


def render_changelog_md(scan: ScanResult) -> str:
    lines: List[str] = []
    lines.append("# Visual Changelog — Portland Fire Station 9")
    lines.append("")
    lines.append(
        "A visual gallery of every new prop, emergency vehicle, Portland landmark, fire realism upgrade, "
        "and physics improvement — shown as screenshots instead of walls of bullet points."
    )
    lines.append("")
    lines.append(
        f"**[← Back to Game Overview](README.md)** · "
        f"**[Interactive Visual Gallery ↗]({GITHUB_CHANGELOG_URL})** · "
        f"**[Play in Browser ↗]({GITHUB_PLAY_URL})**"
    )
    lines.append("")

    # Category jump bar
    jump_links = [f"[{c.pill_label}](#{c.slug})" for c in CATEGORIES]
    lines.append("**Jump to:** " + " · ".join(jump_links))
    lines.append("")

    # Featured Highlights Tour GIF if present
    if scan.tour_entry is not None:
        t = scan.tour_entry
        lines.append('<p align="center">')
        lines.append(
            f'  <img src="{html.escape(t.md_image_rel, quote=True)}" '
            f'alt="{html.escape(t.title, quote=True)}" width="840" />'
        )
        lines.append("</p>")
        mp4_bit = (
            f' · <a href="{html.escape(t.md_mp4_rel, quote=True)}">Watch MP4</a>'
            if t.md_mp4_rel
            else ""
        )
        lines.append(
            f'<p align="center"><strong>{html.escape(t.title)}</strong> — '
            f'<sub>{html.escape(t.caption)}{mp4_bit}</sub></p>'
        )
        lines.append("")

    # Visual Gallery Categories
    total_cards = len(scan.entries)
    for cat in CATEGORIES:
        cat_items = scan.by_category.get(cat.key, [])
        if total_cards > 0 and not cat_items:
            continue
        lines.append(f"## {cat.title}")
        lines.append("")
        if cat_items:
            lines.append(_render_md_table(cat_items))
        else:
            lines.append(f"*{cat.subtitle} Visual captures appear here automatically once packed.*")
        lines.append("")

    lines.append("---")
    lines.append("")
    lines.append(
        "> **How new additions appear here:** Drop any JPEG, PNG, WebP, or GIF into "
        "`docs/media/changelog/` (or `docs/media/v15_truelife/`) and re-run "
        "`python3 scripts/generate_visual_changelog.py --verify-links`."
    )
    lines.append("")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# docs/changelog.html Renderer (Dark-Glass Responsive Gallery + Lightbox)
# ---------------------------------------------------------------------------

def _safe_json_for_script(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, indent=2).replace("</", "<\\/")


def render_changelog_html(scan: ScanResult) -> str:
    entries_payload: List[Dict[str, Any]] = []
    for e in scan.entries:
        cat = CATEGORY_BY_KEY[e.category]
        item: Dict[str, Any] = {
            "id": e.entry_id,
            "category": e.category,
            "categoryLabel": cat.pill_label,
            "categoryTitle": cat.title,
            "accent": cat.accent,
            "title": e.title,
            "caption": e.caption,
            "src": e.html_image_rel,
            "isMotion": e.is_motion,
        }
        if e.html_mp4_rel:
            item["mp4"] = e.html_mp4_rel
        if e.html_poster_rel:
            item["poster"] = e.html_poster_rel
        if e.date_label:
            item["date"] = e.date_label
        if e.width and e.height:
            item["dims"] = f"{e.width}×{e.height}"
        entries_payload.append(item)

    # Filter pills (All + 5 Categories)
    filter_pills: List[str] = [
        f'<button class="filter-pill active" type="button" data-cat="all" aria-pressed="true">'
        f'All <span class="pill-count">{len(scan.entries)}</span></button>'
    ]
    for cat in CATEGORIES:
        cnt = len(scan.by_category.get(cat.key, []))
        filter_pills.append(
            f'<button class="filter-pill" type="button" data-cat="{cat.key}" '
            f'style="--pill-accent:{cat.accent};" aria-pressed="false">'
            f'{html.escape(cat.pill_label)} <span class="pill-count">{cnt}</span></button>'
        )

    # Optional Featured Tour Strip
    tour_section_html = ""
    if scan.tour_entry is not None:
        t = scan.tour_entry
        if t.html_mp4_rel:
            poster_attr = f' poster="{html.escape(t.html_poster_rel, quote=True)}"' if t.html_poster_rel else ""
            tour_media = (
                f'<video autoplay loop muted playsinline preload="metadata"{poster_attr} '
                f'aria-label="{html.escape(t.title, quote=True)}">\n'
                f'          <source src="{html.escape(t.html_mp4_rel, quote=True)}" type="video/mp4" />\n'
                f'        </video>'
            )
        else:
            tour_media = (
                f'<img src="{html.escape(t.html_image_rel, quote=True)}" '
                f'alt="{html.escape(t.title, quote=True)}" loading="eager" />'
            )
        tour_section_html = f'''
    <section class="featured-tour" aria-label="Featured highlights reel">
      <div class="tour-frame">
        {tour_media}
        <div class="tour-bar">
          <strong>{html.escape(t.title)}</strong>
          <span>{html.escape(t.caption)}</span>
        </div>
      </div>
    </section>'''

    generated_date = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")

    return f'''<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0, viewport-fit=cover" />
  <meta name="theme-color" content="#080c14" />
  <link rel="manifest" href="manifest.webmanifest" />
  <link rel="apple-touch-icon" sizes="180x180" href="apple-touch-icon.png" />
  <link rel="icon" type="image/png" sizes="192x192" href="icon-192.png" />
  <meta name="description" content="Portland Fire Station 9 Visual Changelog — browse screenshots and motion clips of new fire realism, equipment, Portland fleet vehicles, landmarks, and physics updates." />
  <title>Visual Changelog — Portland Fire Station 9</title>
  <style>
    :root {{
      --bg-0: #06090f;
      --bg-1: #0c1320;
      --glass: rgba(14, 21, 34, 0.78);
      --glass-strong: rgba(10, 16, 26, 0.92);
      --border: rgba(255, 255, 255, 0.11);
      --border-hi: rgba(255, 255, 255, 0.24);
      --text: #eef3fa;
      --muted: #98a7bd;
      --crimson: #e12d39;
      --crimson-hi: #ff565e;
      --amber: #ff6b35;
      --gold: #f5b83d;
      --cyan: #38d9f5;
      --emerald: #2ee58d;
      --shadow: 0 18px 46px rgba(0, 0, 0, 0.52);
    }}

    * {{ box-sizing: border-box; margin: 0; padding: 0; }}
    html {{ scroll-behavior: smooth; background: var(--bg-0); color: var(--text); }}
    body {{
      font-family: -apple-system, BlinkMacSystemFont, "SF Pro Display", "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
      line-height: 1.5;
      background:
        radial-gradient(920px 460px at 14% -8%, rgba(225, 45, 57, 0.20), transparent 64%),
        radial-gradient(880px 480px at 86% 2%, rgba(56, 217, 245, 0.13), transparent 62%),
        radial-gradient(760px 520px at 50% 106%, rgba(255, 107, 53, 0.10), transparent 65%),
        linear-gradient(180deg, var(--bg-0) 0%, var(--bg-1) 52%, var(--bg-0) 100%);
      min-height: 100vh;
      overflow-x: hidden;
      -webkit-font-smoothing: antialiased;
    }}

    a {{ color: var(--cyan); text-decoration: none; }}
    a:hover {{ text-decoration: underline; }}

    .wrap {{
      width: 100%;
      max-width: 1280px;
      margin: 0 auto;
      padding: 0 max(16px, env(safe-area-inset-left)) 0 max(16px, env(safe-area-inset-right));
    }}

    /* Top Nav */
    .topbar {{
      position: sticky;
      top: 0;
      z-index: 40;
      backdrop-filter: blur(18px);
      -webkit-backdrop-filter: blur(18px);
      background: rgba(6, 9, 15, 0.84);
      border-bottom: 1px solid var(--border);
    }}
    .topbar-inner {{
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      min-height: 62px;
      padding: 8px 0;
    }}
    .brand {{
      display: flex;
      align-items: center;
      gap: 10px;
      font-weight: 700;
      color: var(--text);
      font-size: 0.96rem;
      text-decoration: none !important;
    }}
    .brand-badge {{
      width: 36px;
      height: 36px;
      border-radius: 10px;
      background: linear-gradient(135deg, var(--crimson) 0%, #8f141e 100%);
      border: 1px solid rgba(255, 196, 86, 0.56);
      display: grid;
      place-items: center;
      font-weight: 800;
      font-size: 0.84rem;
      color: #fff;
      box-shadow: 0 0 18px rgba(225, 45, 57, 0.36);
      flex-shrink: 0;
    }}
    .brand-sub {{
      display: block;
      font-size: 0.71rem;
      font-weight: 500;
      color: var(--muted);
      letter-spacing: 0.05em;
      text-transform: uppercase;
    }}
    .nav-links {{
      display: flex;
      align-items: center;
      gap: 10px;
      font-size: 0.85rem;
      font-weight: 600;
    }}
    .nav-btn {{
      padding: 7px 14px;
      border-radius: 999px;
      border: 1px solid var(--border-hi);
      background: rgba(255, 255, 255, 0.06);
      color: var(--text) !important;
      white-space: nowrap;
      text-decoration: none !important;
      transition: background 0.16s ease, transform 0.12s ease;
    }}
    .nav-btn:hover {{ background: rgba(255, 255, 255, 0.14); }}
    .nav-play {{
      background: linear-gradient(135deg, #169859 0%, #0c6d3f 100%);
      border-color: rgba(46, 229, 141, 0.65);
      color: #fff !important;
      box-shadow: 0 6px 20px rgba(46, 229, 141, 0.28);
    }}
    .nav-play:hover {{
      background: linear-gradient(135deg, #1eb56c 0%, #10824c 100%);
    }}

    /* Header Hero */
    .hero {{
      padding: 34px 0 18px;
      display: flex;
      flex-wrap: wrap;
      align-items: flex-end;
      justify-content: space-between;
      gap: 16px;
    }}
    .kicker {{
      font-size: 0.74rem;
      font-weight: 700;
      letter-spacing: 0.09em;
      text-transform: uppercase;
      color: var(--gold);
      margin-bottom: 6px;
    }}
    h1 {{
      font-size: clamp(1.8rem, 3.2vw, 2.7rem);
      font-weight: 800;
      line-height: 1.12;
      letter-spacing: -0.02em;
      background: linear-gradient(180deg, #ffffff 0%, #d3e0f2 100%);
      -webkit-background-clip: text;
      -webkit-text-fill-color: transparent;
      margin-bottom: 8px;
    }}
    .lead {{
      color: var(--muted);
      font-size: 0.96rem;
      max-width: 64ch;
    }}
    .count-chip {{
      padding: 8px 14px;
      border-radius: 12px;
      background: var(--glass);
      border: 1px solid var(--border);
      font-size: 0.82rem;
      color: var(--muted);
      white-space: nowrap;
    }}
    .count-chip strong {{ color: #fff; }}

    /* Optional Featured Tour */
    .featured-tour {{ margin: 6px 0 24px; }}
    .tour-frame {{
      border-radius: 18px;
      overflow: hidden;
      background: #05080d;
      border: 1px solid var(--border-hi);
      box-shadow: var(--shadow);
    }}
    .tour-frame::before {{
      content: "";
      display: block;
      height: 3px;
      background: linear-gradient(90deg, var(--crimson), var(--amber), var(--gold), var(--cyan));
    }}
    .tour-frame img, .tour-frame video {{
      display: block;
      width: 100%;
      max-height: 460px;
      object-fit: cover;
      background: #04060a;
    }}
    .tour-bar {{
      display: flex;
      flex-wrap: wrap;
      align-items: baseline;
      justify-content: space-between;
      gap: 10px;
      padding: 11px 16px;
      background: rgba(8, 12, 19, 0.94);
      border-top: 1px solid var(--border);
      font-size: 0.84rem;
    }}
    .tour-bar strong {{ color: #fff; }}
    .tour-bar span {{ color: var(--muted); }}

    /* Filter Bar */
    .filter-wrap {{
      position: sticky;
      top: 62px;
      z-index: 30;
      padding: 12px 0;
      background: linear-gradient(180deg, rgba(6, 9, 15, 0.94) 0%, rgba(6, 9, 15, 0.80) 85%, transparent 100%);
      backdrop-filter: blur(12px);
      -webkit-backdrop-filter: blur(12px);
      margin-bottom: 14px;
    }}
    .filter-bar {{
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 8px;
    }}
    .filter-pill {{
      display: inline-flex;
      align-items: center;
      gap: 7px;
      padding: 8px 14px;
      border-radius: 999px;
      border: 1px solid var(--border);
      background: rgba(255, 255, 255, 0.05);
      color: var(--muted);
      font-size: 0.82rem;
      font-weight: 700;
      cursor: pointer;
      transition: background 0.16s ease, color 0.16s ease, border-color 0.16s ease, transform 0.12s ease;
    }}
    .filter-pill:hover {{
      background: rgba(255, 255, 255, 0.11);
      color: #fff;
      border-color: var(--pill-accent, var(--border-hi));
    }}
    .filter-pill.active {{
      background: rgba(225, 45, 57, 0.90);
      border-color: rgba(255, 134, 138, 0.72);
      color: #fff;
      box-shadow: 0 6px 20px rgba(225, 45, 57, 0.28);
    }}
    .pill-count {{
      display: inline-grid;
      place-items: center;
      min-width: 20px;
      height: 18px;
      padding: 0 5px;
      border-radius: 999px;
      font-size: 0.70rem;
      background: rgba(0, 0, 0, 0.30);
      color: inherit;
    }}

    /* Visual Gallery Cards */
    .gallery-grid {{
      display: grid;
      grid-template-columns: repeat(3, 1fr);
      gap: 16px;
      padding-bottom: 36px;
    }}
    .card {{
      position: relative;
      border-radius: 15px;
      overflow: hidden;
      background: var(--glass);
      border: 1px solid var(--border);
      cursor: pointer;
      text-align: left;
      color: inherit;
      padding: 0;
      display: flex;
      flex-direction: column;
      transition: transform 0.18s ease, border-color 0.18s ease, box-shadow 0.20s ease;
    }}
    .card:hover, .card:focus-visible {{
      transform: translateY(-4px);
      border-color: var(--card-accent, var(--cyan));
      box-shadow: 0 18px 38px rgba(0, 0, 0, 0.52);
      outline: none;
    }}
    .card-media {{
      position: relative;
      width: 100%;
      aspect-ratio: 16 / 9;
      background: #05080d;
      overflow: hidden;
    }}
    .card-media img, .card-media video {{
      width: 100%;
      height: 100%;
      object-fit: cover;
      display: block;
      transition: transform 0.34s cubic-bezier(0.22, 1, 0.36, 1);
    }}
    .card:hover .card-media img, .card:hover .card-media video {{
      transform: scale(1.06);
    }}
    .card-badge {{
      position: absolute;
      top: 10px;
      left: 10px;
      padding: 3px 10px;
      border-radius: 999px;
      font-size: 0.69rem;
      font-weight: 700;
      letter-spacing: 0.04em;
      background: rgba(6, 10, 17, 0.84);
      border: 1px solid var(--card-accent, rgba(255, 255, 255, 0.25));
      color: #fff;
      backdrop-filter: blur(6px);
    }}
    .card-motion {{
      position: absolute;
      bottom: 10px;
      right: 10px;
      padding: 2px 8px;
      border-radius: 999px;
      font-size: 0.67rem;
      font-weight: 700;
      letter-spacing: 0.05em;
      text-transform: uppercase;
      background: rgba(225, 45, 57, 0.88);
      color: #fff;
    }}
    .card-body {{
      padding: 13px 15px 15px;
      display: flex;
      flex-direction: column;
      gap: 4px;
    }}
    .card-title {{
      font-size: 0.93rem;
      font-weight: 700;
      color: var(--text);
      line-height: 1.3;
    }}
    .card-caption {{
      font-size: 0.80rem;
      color: var(--muted);
      line-height: 1.42;
    }}

    .empty-state {{
      grid-column: 1 / -1;
      text-align: center;
      padding: 56px 24px;
      border-radius: 16px;
      background: var(--glass);
      border: 1px dashed var(--border-hi);
      color: var(--muted);
    }}
    .empty-state strong {{
      display: block;
      color: #fff;
      font-size: 1.05rem;
      margin-bottom: 6px;
    }}

    /* Footer */
    footer {{
      border-top: 1px solid var(--border);
      padding: 24px 0 38px;
      color: var(--muted);
      font-size: 0.82rem;
    }}
    .foot-inner {{
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
    }}

    /* Full-Resolution Click Lightbox */
    .modal-backdrop {{
      position: fixed;
      inset: 0;
      z-index: 90;
      background: rgba(4, 7, 12, 0.94);
      backdrop-filter: blur(14px);
      -webkit-backdrop-filter: blur(14px);
      display: none;
      align-items: center;
      justify-content: center;
      padding: max(16px, env(safe-area-inset-top)) max(16px, env(safe-area-inset-right)) max(16px, env(safe-area-inset-bottom)) max(16px, env(safe-area-inset-left));
    }}
    .modal-backdrop.open {{ display: flex; }}
    .lb-box {{
      width: 100%;
      max-width: 1180px;
      display: flex;
      flex-direction: column;
      gap: 12px;
    }}
    .lb-bar {{
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
    }}
    .lb-meta-top {{
      display: flex;
      align-items: center;
      gap: 10px;
    }}
    .lb-count {{
      font-size: 0.84rem;
      font-weight: 700;
      color: var(--gold);
      letter-spacing: 0.05em;
    }}
    .lb-cat {{
      padding: 3px 10px;
      border-radius: 999px;
      font-size: 0.72rem;
      font-weight: 700;
      background: rgba(255, 255, 255, 0.08);
      border: 1px solid var(--border-hi);
      color: #fff;
    }}
    .lb-actions {{
      display: flex;
      align-items: center;
      gap: 8px;
    }}
    .lb-open-full {{
      padding: 7px 12px;
      border-radius: 10px;
      border: 1px solid var(--border-hi);
      background: rgba(255, 255, 255, 0.07);
      color: var(--text) !important;
      font-size: 0.78rem;
      font-weight: 600;
      text-decoration: none !important;
    }}
    .lb-open-full:hover {{ background: rgba(255, 255, 255, 0.16); }}
    .icon-btn {{
      width: 40px;
      height: 40px;
      border-radius: 10px;
      border: 1px solid var(--border-hi);
      background: rgba(255, 255, 255, 0.08);
      color: #fff;
      font-size: 1.12rem;
      cursor: pointer;
      display: grid;
      place-items: center;
    }}
    .icon-btn:hover {{ background: rgba(255, 255, 255, 0.18); }}
    .lb-stage {{
      position: relative;
      border-radius: 14px;
      overflow: hidden;
      border: 1px solid var(--border-hi);
      background: #000;
    }}
    .lb-stage img, .lb-stage video {{
      display: block;
      width: 100%;
      max-height: 76vh;
      object-fit: contain;
      margin: 0 auto;
    }}
    .lb-nav {{
      position: absolute;
      top: 50%;
      transform: translateY(-50%);
      width: 46px;
      height: 46px;
      border-radius: 50%;
      border: 1px solid rgba(255, 255, 255, 0.28);
      background: rgba(8, 12, 19, 0.78);
      color: #fff;
      font-size: 1.35rem;
      cursor: pointer;
      display: grid;
      place-items: center;
      z-index: 3;
    }}
    .lb-nav:hover {{ background: rgba(225, 45, 57, 0.90); }}
    .lb-prev {{ left: 12px; }}
    .lb-next {{ right: 12px; }}
    .lb-cap {{
      background: var(--glass-strong);
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 13px 16px;
    }}
    .lb-cap strong {{ display: block; font-size: 0.98rem; margin-bottom: 3px; color: #fff; }}
    .lb-cap span {{ font-size: 0.85rem; color: var(--muted); }}

    @media (max-width: 980px) {{
      .gallery-grid {{ grid-template-columns: repeat(2, 1fr); }}
    }}
    @media (max-width: 620px) {{
      .gallery-grid {{ grid-template-columns: 1fr; }}
      .nav-btn.hide-sm {{ display: none; }}
    }}
  </style>
</head>
<body>
  <header class="topbar">
    <div class="wrap topbar-inner">
      <a class="brand" href="index.html">
        <div class="brand-badge">E9</div>
        <div>
          Portland Fire Station 9
          <span class="brand-sub">Visual Changelog</span>
        </div>
      </a>
      <nav class="nav-links" aria-label="Navigation">
        <a class="nav-btn" href="index.html">← Showcase</a>
        <a class="nav-btn nav-play" href="play/">▶ Play in Browser</a>
        <a class="nav-btn hide-sm" href="{GITHUB_REPO_URL}" target="_blank" rel="noopener noreferrer">GitHub ↗</a>
      </nav>
    </div>
  </header>

  <main class="wrap">
    <section class="hero">
      <div>
        <div class="kicker">Visual Updates • Image-First Gallery</div>
        <h1>Visual Changelog</h1>
        <p class="lead">
          Every new firefighter prop, emergency vehicle, real Portland building facade, fire upgrade, and physics detail — viewable as images. Click any card for full resolution.
        </p>
      </div>
      <div class="count-chip"><strong id="visibleCount">{len(scan.entries)}</strong> visual cards</div>
    </section>
{tour_section_html}

    <div class="filter-wrap">
      <div class="filter-bar" role="toolbar" aria-label="Filter visual changelog by category">
        {"".join(filter_pills)}
      </div>
    </div>

    <section aria-label="Visual changelog gallery">
      <div id="galleryGrid" class="gallery-grid"></div>
    </section>
  </main>

  <footer>
    <div class="wrap foot-inner">
      <div>Portland Fire Station 9 — Visual Changelog (Updated {generated_date})</div>
      <div>
        <a href="index.html">← Back to Showcase</a> ·
        <a href="play/">Play in Browser</a> ·
        <a href="{GITHUB_REPO_URL}" target="_blank" rel="noopener noreferrer">GitHub ↗</a>
      </div>
    </div>
  </footer>

  <!-- Full-Resolution Click Lightbox -->
  <div id="lightboxModal" class="modal-backdrop" role="dialog" aria-modal="true" aria-label="Full resolution image viewer">
    <div class="lb-box">
      <div class="lb-bar">
        <div class="lb-meta-top">
          <span id="lbCounter" class="lb-count">1 / 1</span>
          <span id="lbCat" class="lb-cat"></span>
        </div>
        <div class="lb-actions">
          <a id="lbOpenFull" class="lb-open-full" href="#" target="_blank" rel="noopener noreferrer">Full Res ↗</a>
          <button id="lbClose" class="icon-btn" type="button" aria-label="Close lightbox">✕</button>
        </div>
      </div>
      <div class="lb-stage">
        <button id="lbPrev" class="lb-nav lb-prev" type="button" aria-label="Previous image">‹</button>
        <img id="lbImg" src="" alt="" hidden />
        <video id="lbVideo" controls autoplay loop muted playsinline hidden></video>
        <button id="lbNext" class="lb-nav lb-next" type="button" aria-label="Next image">›</button>
      </div>
      <div class="lb-cap">
        <strong id="lbTitle"></strong>
        <span id="lbCaption"></span>
      </div>
    </div>
  </div>

  <script>
    (function () {{
      const ENTRIES = {_safe_json_for_script(entries_payload)};
      const gridEl = document.getElementById("galleryGrid");
      const visibleCountEl = document.getElementById("visibleCount");
      let activeCat = "all";
      let visibleItems = ENTRIES.slice();

      function esc(s) {{
        return String(s == null ? "" : s)
          .replace(/&/g, "&amp;")
          .replace(/</g, "&lt;")
          .replace(/>/g, "&gt;")
          .replace(/"/g, "&quot;");
      }}

      function render() {{
        visibleItems = activeCat === "all"
          ? ENTRIES.slice()
          : ENTRIES.filter((item) => item.category === activeCat);
        visibleCountEl.textContent = String(visibleItems.length);
        gridEl.innerHTML = "";

        if (!visibleItems.length) {{
          const empty = document.createElement("div");
          empty.className = "empty-state";
          empty.innerHTML = "<strong>No visuals in this category yet</strong>New screenshots and motion clips appear here automatically as they are added.";
          gridEl.appendChild(empty);
          return;
        }}

        visibleItems.forEach((item, idx) => {{
          const card = document.createElement("button");
          card.type = "button";
          card.className = "card";
          card.style.setProperty("--card-accent", item.accent);
          card.setAttribute("aria-label", "View full resolution: " + item.title);

          let mediaHtml = "";
          if (item.mp4) {{
            const pAttr = item.poster ? ` poster="${{esc(item.poster)}}"` : "";
            mediaHtml = `<video autoplay loop muted playsinline preload="metadata"${{pAttr}}><source src="${{esc(item.mp4)}}" type="video/mp4" /></video>`;
          }} else {{
            mediaHtml = `<img src="${{esc(item.src)}}" alt="${{esc(item.title)}}" loading="lazy" decoding="async" />`;
          }}
          const motionBadge = item.isMotion ? `<span class="card-motion">Motion</span>` : "";

          card.innerHTML = `
            <div class="card-media">
              ${{mediaHtml}}
              <span class="card-badge">${{esc(item.categoryLabel)}}</span>
              ${{motionBadge}}
            </div>
            <div class="card-body">
              <div class="card-title">${{esc(item.title)}}</div>
              <div class="card-caption">${{esc(item.caption)}}</div>
            </div>
          `;
          card.addEventListener("click", () => openLightbox(idx));
          gridEl.appendChild(card);
        }});
      }}

      document.querySelectorAll(".filter-pill").forEach((btn) => {{
        btn.addEventListener("click", () => {{
          activeCat = btn.getAttribute("data-cat") || "all";
          document.querySelectorAll(".filter-pill").forEach((b) => {{
            const on = b === btn;
            b.classList.toggle("active", on);
            b.setAttribute("aria-pressed", on ? "true" : "false");
          }});
          render();
        }});
      }});

      const lbModal = document.getElementById("lightboxModal");
      const lbImg = document.getElementById("lbImg");
      const lbVideo = document.getElementById("lbVideo");
      const lbTitle = document.getElementById("lbTitle");
      const lbCaption = document.getElementById("lbCaption");
      const lbCounter = document.getElementById("lbCounter");
      const lbCat = document.getElementById("lbCat");
      const lbOpenFull = document.getElementById("lbOpenFull");
      let currentIdx = 0;
      let touchStartX = null;

      function showIndex(idx) {{
        if (!visibleItems.length) return;
        currentIdx = (idx + visibleItems.length) % visibleItems.length;
        const item = visibleItems[currentIdx];
        if (item.mp4) {{
          lbImg.hidden = true;
          lbImg.src = "";
          lbVideo.hidden = false;
          if (item.poster) lbVideo.poster = item.poster;
          else lbVideo.removeAttribute("poster");
          lbVideo.src = item.mp4;
          lbVideo.play().catch(() => {{}});
          lbOpenFull.href = item.mp4;
        }} else {{
          lbVideo.pause();
          lbVideo.hidden = true;
          lbVideo.removeAttribute("src");
          lbImg.hidden = false;
          lbImg.src = item.src;
          lbImg.alt = item.title;
          lbOpenFull.href = item.src;
        }}
        lbTitle.textContent = item.title;
        lbCaption.textContent = item.caption;
        lbCat.textContent = item.categoryLabel;
        lbCounter.textContent = `${{currentIdx + 1}} / ${{visibleItems.length}}`;
      }}

      function openLightbox(idx) {{
        showIndex(idx);
        lbModal.classList.add("open");
        document.body.style.overflow = "hidden";
      }}

      function closeLightbox() {{
        lbModal.classList.remove("open");
        lbVideo.pause();
        document.body.style.overflow = "";
      }}

      document.getElementById("lbClose").addEventListener("click", closeLightbox);
      document.getElementById("lbPrev").addEventListener("click", () => showIndex(currentIdx - 1));
      document.getElementById("lbNext").addEventListener("click", () => showIndex(currentIdx + 1));
      lbModal.addEventListener("click", (e) => {{ if (e.target === lbModal) closeLightbox(); }});
      lbModal.addEventListener("touchstart", (e) => {{
        if (e.touches.length === 1) touchStartX = e.touches[0].clientX;
      }}, {{ passive: true }});
      lbModal.addEventListener("touchend", (e) => {{
        if (touchStartX === null || e.changedTouches.length !== 1) return;
        const dx = e.changedTouches[0].clientX - touchStartX;
        touchStartX = null;
        if (Math.abs(dx) > 45) showIndex(currentIdx + (dx < 0 ? 1 : -1));
      }}, {{ passive: true }});

      document.addEventListener("keydown", (e) => {{
        if (!lbModal.classList.contains("open")) return;
        if (e.key === "Escape") closeLightbox();
        else if (e.key === "ArrowLeft") showIndex(currentIdx - 1);
        else if (e.key === "ArrowRight") showIndex(currentIdx + 1);
      }});

      render();
    }})();
  </script>
</body>
</html>
'''


# ---------------------------------------------------------------------------
# Link, Markdown & HTML5 Validators
# ---------------------------------------------------------------------------

VOID_HTML_TAGS = {
    "area", "base", "br", "col", "embed", "hr", "img", "input",
    "link", "meta", "param", "source", "track", "wbr",
}


class _HTMLAuditor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.stack: List[str] = []
        self.errors: List[str] = []
        self.links: List[Tuple[str, str]] = []
        self.has_title = False
        self.has_main = False

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        t = tag.lower()
        if t == "title":
            self.has_title = True
        if t == "main":
            self.has_main = True
        if t not in VOID_HTML_TAGS:
            self.stack.append(t)
        for k, v in attrs:
            if not v:
                continue
            kl = k.lower()
            if kl in ("src", "href", "poster"):
                self.links.append((f"<{t} {kl}>", v))

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in VOID_HTML_TAGS:
            return
        if not self.stack:
            self.errors.append(f"Unexpected closing tag </{t}>")
            return
        if self.stack[-1] == t:
            self.stack.pop()
        elif t in self.stack:
            while self.stack and self.stack[-1] != t:
                unclosed = self.stack.pop()
                self.errors.append(f"Unclosed tag <{unclosed}> before </{t}>")
            if self.stack:
                self.stack.pop()
        else:
            self.errors.append(f"Mismatched closing tag </{t}> (expected </{self.stack[-1]}>)")


def _is_external_or_virtual(url: str) -> bool:
    u = url.strip()
    if not u or u.startswith(("#", "http://", "https://", "mailto:", "javascript:", "data:", "about:")):
        return True
    if "${" in u:
        return True
    return False


def _extract_md_links(md_text: str) -> List[Tuple[str, str]]:
    found: List[Tuple[str, str]] = []
    stripped = re.sub(r"```[\s\S]*?```", "", md_text)
    for m in re.finditer(r"!?\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)", stripped):
        url = m.group(1).strip()
        if not _is_external_or_virtual(url):
            found.append(("markdown", url))
    for m in re.finditer(
        r"""<(?:img|video|source|a)\b[^>]*?\b(?:src|href|poster)=["']([^"']+)["']""",
        stripped,
        re.IGNORECASE,
    ):
        url = m.group(1).strip()
        if not _is_external_or_virtual(url):
            found.append(("md-html", url))
    return found


def _extract_html_links(html_text: str) -> Tuple[List[Tuple[str, str]], List[str]]:
    auditor = _HTMLAuditor()
    auditor.feed(html_text)
    auditor.close()

    struct_errors = list(auditor.errors)
    if auditor.stack:
        struct_errors.append(f"Unclosed HTML tags at EOF: {auditor.stack}")
    if not auditor.has_title:
        struct_errors.append("Missing <title> element")
    if not auditor.has_main:
        struct_errors.append("Missing <main> landmark")

    rel_links: List[Tuple[str, str]] = []
    for ctx, url in auditor.links:
        if not _is_external_or_virtual(url):
            rel_links.append((ctx, url))

    m = re.search(r"const ENTRIES = (\[[\s\S]*?\]);\s*const gridEl", html_text)
    if m:
        raw_json = m.group(1).replace("<\\/", "</")
        try:
            items = json.loads(raw_json)
            for item in items:
                if not isinstance(item, dict):
                    continue
                for field in ("src", "mp4", "poster"):
                    val = item.get(field)
                    if isinstance(val, str) and not _is_external_or_virtual(val):
                        rel_links.append((f"js.ENTRIES.{field}", val))
        except json.JSONDecodeError as exc:
            struct_errors.append(f"Invalid embedded ENTRIES JSON: {exc}")
    else:
        struct_errors.append("Missing embedded ENTRIES JSON payload")

    return rel_links, struct_errors


def _path_exists_valid(target: Path) -> bool:
    if target.is_file():
        return target.stat().st_size > 0
    if target.is_dir():
        return (target / "index.html").is_file() or any(target.iterdir())
    return False


def verify_outputs(
    md_text: str,
    html_text: str,
    scan: ScanResult,
    repo_root: Path,
) -> Tuple[int, int, List[str]]:
    errors: List[str] = []
    if not md_text.startswith("# "):
        errors.append("CHANGELOG.md does not begin with top-level H1 heading")
    if md_text.count("<table>") != md_text.count("</table>"):
        errors.append("Unbalanced <table> tags in CHANGELOG.md")

    # Map virtual relative media paths -> real disk paths (supports external --media-dir / --changelog-dir)
    md_disk_map: Dict[str, Path] = {}
    html_disk_map: Dict[str, Path] = {}
    all_visuals = list(scan.entries) + ([scan.tour_entry] if scan.tour_entry else [])
    for e in all_visuals:
        md_disk_map[e.md_image_rel] = e.disk_image_path
        html_disk_map[e.html_image_rel] = e.disk_image_path
        if e.md_mp4_rel and e.disk_mp4_path:
            md_disk_map[e.md_mp4_rel] = e.disk_mp4_path
        if e.html_mp4_rel and e.disk_mp4_path:
            html_disk_map[e.html_mp4_rel] = e.disk_mp4_path
        if e.html_poster_rel and e.disk_poster_path:
            html_disk_map[e.html_poster_rel] = e.disk_poster_path

    md_links = _extract_md_links(md_text)
    seen_md: set[Tuple[str, str]] = set()
    md_checked = 0
    for ctx, url in md_links:
        key = (ctx, url)
        if key in seen_md:
            continue
        seen_md.add(key)
        md_checked += 1
        clean = unquote(url.split("#", 1)[0].split("?", 1)[0]).strip()
        target = md_disk_map.get(clean) or (repo_root / clean).resolve()
        if not _path_exists_valid(target):
            errors.append(f"[CHANGELOG.md broken link] ({ctx}) {url} -> {target}")

    html_links, struct_errs = _extract_html_links(html_text)
    errors.extend(f"[docs/changelog.html structure] {e}" for e in struct_errs)
    seen_html: set[Tuple[str, str]] = set()
    html_checked = 0
    docs_root = (repo_root / "docs").resolve()
    for ctx, url in html_links:
        key = (ctx, url)
        if key in seen_html:
            continue
        seen_html.add(key)
        html_checked += 1
        clean = unquote(url.split("#", 1)[0].split("?", 1)[0]).strip()
        target = html_disk_map.get(clean) or (docs_root / clean).resolve()
        if not _path_exists_valid(target):
            errors.append(f"[docs/changelog.html broken link] ({ctx}) {url} -> {target}")

    return md_checked, html_checked, errors


# ---------------------------------------------------------------------------
# Atomic File Writer & CLI
# ---------------------------------------------------------------------------

def atomic_write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp.{os.getpid()}")
    try:
        tmp.write_text(content, encoding="utf-8")
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(
        description=(
            "Image-first Visual Changelog generator for Portland Fire Station 9. "
            "Scans docs/media/v15_truelife/ and docs/media/changelog/ to build "
            "CHANGELOG.md (2-column image cards) and docs/changelog.html (filterable gallery + lightbox)."
        )
    )
    ap.add_argument(
        "--media-dir",
        default=str(DEFAULT_MEDIA_DIR),
        help="Primary showcase media directory (default: docs/media/v15_truelife).",
    )
    ap.add_argument(
        "--changelog-dir",
        default=str(DEFAULT_CHANGELOG_DIR),
        help="Incremental visual changelog drops directory (default: docs/media/changelog).",
    )
    ap.add_argument(
        "--repo-root",
        default=str(REPO_ROOT),
        help="Repository root directory (default: auto-detected).",
    )
    ap.add_argument(
        "--md-out",
        default=None,
        help="Destination path for CHANGELOG.md (default: <repo-root>/CHANGELOG.md).",
    )
    ap.add_argument(
        "--html-out",
        default=None,
        help="Destination path for docs/changelog.html (default: <repo-root>/docs/changelog.html).",
    )
    ap.add_argument(
        "--allow-empty-media",
        action="store_true",
        help="Allow writing outputs even when zero visual captures exist yet.",
    )
    ap.add_argument(
        "--dry-run",
        action="store_true",
        help="Generate and validate in memory without modifying CHANGELOG.md or docs/changelog.html.",
    )
    ap.add_argument(
        "--dump-preview-dir",
        default=None,
        help="Optional scratch directory to write preview CHANGELOG.md & docs/changelog.html during --dry-run.",
    )
    ap.add_argument(
        "--verify-links",
        action="store_true",
        help="Strictly verify every relative image, GIF, MP4, and page link exists on disk (+ HTML5 AST audit).",
    )
    return ap.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)

    repo_root = Path(args.repo_root).resolve()

    def _resolve_dir(raw: str) -> Path:
        p = Path(raw)
        return p.resolve() if p.is_absolute() else (repo_root / p).resolve()

    media_dir = _resolve_dir(args.media_dir)
    changelog_dir = _resolve_dir(args.changelog_dir)

    md_out = Path(args.md_out).resolve() if args.md_out else (repo_root / "CHANGELOG.md")
    html_out = Path(args.html_out).resolve() if args.html_out else (repo_root / "docs" / "changelog.html")

    scan = scan_media_sources(media_dir=media_dir, changelog_dir=changelog_dir, repo_root=repo_root)
    total_visuals = len(scan.entries) + (1 if scan.tour_entry else 0)

    if total_visuals == 0 and not args.dry_run and not args.allow_empty_media:
        print(
            "[ERROR] Zero visual captures found in scanned media directories:\n"
            f"  - {media_dir} ({'exists' if media_dir.is_dir() else 'missing'})\n"
            f"  - {changelog_dir} ({'exists' if changelog_dir.is_dir() else 'missing'})\n"
            "Pack showcase media first or pass --dry-run / --allow-empty-media.",
            file=sys.stderr,
        )
        return 1

    md_text = render_changelog_md(scan)
    html_text = render_changelog_html(scan)

    mode_label = "DRY-RUN" if args.dry_run else "WRITE"
    print(f"=== Station 9 Visual Changelog Generator [{mode_label}] ===")
    for label, path, existed in scan.scanned_dirs:
        print(f"Scan ({label:<9}): {path} ({'found' if existed else 'not created yet'})")
    print(
        f"Visual cards  : {len(scan.entries)} gallery cards"
        + (" + 1 featured tour" if scan.tour_entry else "")
        + f" (from {scan.total_files_found} media file(s))"
    )
    for cat in CATEGORIES:
        cnt = len(scan.by_category.get(cat.key, []))
        print(f"  {cat.pill_label:<22}: {cnt} card(s)")
    if total_visuals == 0:
        print("[NOTE] No final captures packed yet — rendered clean empty-safe gallery scaffolding.")

    if args.verify_links:
        md_checked, html_checked, errors = verify_outputs(
            md_text=md_text,
            html_text=html_text,
            scan=scan,
            repo_root=repo_root,
        )
        print(
            f"[VERIFY] Checked {md_checked} CHANGELOG.md links & {html_checked} docs/changelog.html links "
            "(+ Markdown & HTML5 AST structural audit)"
        )
        if errors:
            for err in errors:
                print(f"  [FAIL] {err}", file=sys.stderr)
            print(f"[ERROR] Verification failed with {len(errors)} error(s).", file=sys.stderr)
            return 2
        print("[VERIFY] PASS — 100% valid Markdown, valid HTML5, and 0 broken relative links!")

    if args.dry_run:
        print(
            f"[DRY-RUN] Preview sizes: CHANGELOG.md={len(md_text):,} bytes ({md_text.count(chr(10))} lines), "
            f"docs/changelog.html={len(html_text):,} bytes ({html_text.count(chr(10))} lines)"
        )
        if args.dump_preview_dir:
            pdir = Path(args.dump_preview_dir).resolve()
            atomic_write_text(pdir / "CHANGELOG.md", md_text)
            atomic_write_text(pdir / "docs" / "changelog.html", html_text)
            print(f"[DRY-RUN] Wrote preview copies into {pdir}")
        print("[DRY-RUN] No repository files were modified.")
        return 0

    atomic_write_text(md_out, md_text)
    atomic_write_text(html_out, html_text)
    print(f"[WROTE] {md_out} ({len(md_text):,} bytes)")
    print(f"[WROTE] {html_out} ({len(html_text):,} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
