#!/usr/bin/env python3
"""Player-Facing Gameplay Showcase README.md & docs/index.html Generator for Portland Fire Station 9.

Scans packed showcase screenshots, animated GIFs, and 480p H.264 MP4 clips from
`docs/media/v15_truelife/` (with optional `manifest.json`) and cleanly generates:
  1. `README.md` — Pure player-facing AAA game store showcase with strictly two
     launch paths (Play in Browser + Native macOS Desktop App), hero media & animated
     tour, 4 punchy visual gameplay chapters, prominent link to `CHANGELOG.md`,
     compact controls reference highlighting `[?]`, and a quiet 2-line footer linking
     to the iPhone Gaussian Splatting Guide and Developer & Agent Architecture Reference.
  2. `docs/index.html` — Sleek dark-glass GitHub Pages gameplay portal with inline
     auto-playing video reels, chapter-filtered lightbox gallery, `changelog.html`
     navigation link, unified `play/` browser launcher, and desktop/gamepad/touch controls.

Zero external Python dependencies (Python 3.9+ stdlib only).

Examples:
  python3 scripts/generate_v15_readme_and_docs.py --help
  python3 scripts/generate_v15_readme_and_docs.py --dry-run
  python3 scripts/generate_v15_readme_and_docs.py --verify-links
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
DEFAULT_README_OUT = REPO_ROOT / "README.md"
DEFAULT_HTML_OUT = REPO_ROOT / "docs" / "index.html"

GITHUB_REPO_URL = "https://github.com/PlebeiusGaragicus/JoinPortlandFire"
GITHUB_PAGES_URL = "https://plebeiusgaragicus.github.io/JoinPortlandFire/"
GITHUB_PLAY_URL = "https://plebeiusgaragicus.github.io/JoinPortlandFire/play/"
GITHUB_CHANGELOG_URL = "https://plebeiusgaragicus.github.io/JoinPortlandFire/changelog.html"

BYTES_PER_KB = 1024.0
BYTES_PER_MB = 1024.0 * 1024.0

# Strips version/capture prefixes when auto-humanizing unmapped filenames.
STRIP_PREFIX_RE = re.compile(
    r"^(?:\d{4}[-_]\d{2}[-_]\d{2}[-_]+)?(?:(?:anim|video|shot|cap|img)[-_]+)?(?:v\d+[a-z]{0,2}[-_]+)?(?:\d+[a-z]?[-_]+)?",
    re.IGNORECASE,
)

# Pure player-facing proper nouns & domain acronyms (zero internal/dev jargon).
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

# Automated guard: these internal engineering/version terms must NEVER leak into player-facing README prose.
FORBIDDEN_README_TERMS: Tuple[Tuple[str, str], ...] = (
    (r"\bV1[0-9][A-Z]{0,2}\b", "internal version codename (V1x)"),
    (r"\bTrueLife\b", "internal build codename (TrueLife)"),
    (r"\bWave\s+\d", "internal wave codename"),
    (r"\bFireZoneDynamics\b|\bSCBAMaskOverlay\b", "GDScript class name"),
    (r"\bCFAST\b|\bODEs?\b|\bSFPE\b|\bStefan-Boltzmann\b|\bMulholland\b|\bKawagoe\b|\bFleischmann\b", "fire-physics equation/solver jargon"),
    (r"\bBC7\b|\bASTC\b|\bVRAM\b|\bdraw calls?\b|\bAgX\b|\bPBR\b", "rendering/pipeline internals"),
    (r"\bJolt\b|\bGodot\b|\bMetal 4\.0\b|\bForward\+\b|\bBlender\b|\bM1 Ultra\b", "engine/hardware pipeline internals"),
    (r"station9_simulator\.html|play/lite", "deprecated launcher reference"),
    (r"scripts/[a-zA-Z0-9_]+\.py", "internal build script path"),
)


# ---------------------------------------------------------------------------
# 4 Player-Facing Gameplay Chapters
# ---------------------------------------------------------------------------

@dataclasses.dataclass(frozen=True)
class ChapterSpec:
    key: str
    number: int
    short_label: str
    title: str
    tagline: str
    accent: str
    bullets: Tuple[str, ...]


CHAPTERS: Tuple[ChapterSpec, ...] = (
    ChapterSpec(
        key="fire_smoke",
        number=1,
        short_label="Fire & Reading Smoke",
        title="Fire & Reading Smoke",
        tagline="Every plume tells a story — read the smoke before you force the door.",
        accent="#ff6b35",
        bullets=(
            "**Live Six-Stage Smoke Behavior:** Watch fires evolve from thin, light-grey incipient smoke and pressurized brown attic eaves to turbulent black fire, sudden door-open flashover, backdraft fireballs, and clean white steam when your water hits the seat.",
            "**Radiant Heat & Overhead Hazards:** Intense heat blisters neighboring siding, warps curbside Portland bins, ignites nearby shrubs, and severs overhead PGE powerlines that stay live or arc violently across rain-slicked streets.",
            "**Chief 360° Smoke Size-Up (`[F4]`):** Toggle the Battalion Chief size-up view to read Volume, Velocity, Density, and Color in real time alongside live radio cues.",
        ),
    ),
    ChapterSpec(
        key="scba_survival",
        number=2,
        short_label="Survival & SCBA",
        title="Firefighter Survival & SCBA",
        tagline="Step into blackout smoke where every breath, sound, and radio call counts.",
        accent="#e12d39",
        bullets=(
            "**First-Person SCBA Facepiece (`[Hold O]`):** Go On-Air with realistic breathing, steam fog, beaded water droplets you wipe clear with a gloved hand (`[V]`), and internal lower-visor air-pressure and PASS status LEDs.",
            "**Zero-Visibility Search & Roof Safety:** Orient yourself along walls and hoselines in pitch-black rooms, cut through smoke with the FLIR K65 thermal camera (`[T]`) and ALTAIR 4XR 4-gas detector (`[Z]`), and sound spongy pitched roofs before stepping onto weakened decking.",
            "**Live Mic MAYDAY (`[M]`) & RIT Rescue:** Call an actual voice MAYDAY over your microphone with an on-screen LUNAR guide, trigger your 95 dB PASS strobe (`[Shift+M]`), and watch a Rapid Intervention Team deploy to pull you out.",
        ),
    ),
    ChapterSpec(
        key="portland_fleet",
        number=3,
        short_label="SE Portland & Fleet",
        title="Real SE Portland & Official Fleet",
        tagline="Four square kilometers of Southeast Portland — real blocks, real landmarks, living traffic.",
        accent="#2ee58d",
        bullets=(
            "**Over 1,000 Real Local Facades & Landmarks:** Respond out of Station 9 (`1706 SE Cesar E Chavez Blvd`) past Hawthorne Fred Meyer and its roof parking deck, Coe Circle's gilded Joan of Arc statue, Laurelhurst's 1910 sandstone gates, 42 named Chavez storefronts, neighborhood parking lots, and lush Pacific Northwest foliage.",
            "**Portland's Full Emergency & Civic Fleet:** Share the road with PF&R Truck 25's 100-ft aerial ladder, walk-in TriMet Gillig buses, PPB Interceptors, SERT BearCat, MCSO Sheriff, Federal SUVs, PGE bucket trucks, PBOT crews, garbage trucks, AMR medics, and multi-part Portland commuter traffic.",
            "**49 Authentic BOEC 911 Calls (`[N]`):** Dispatch to house fires, attic extensions, multi-car wrecks, ruptured gas lines, downed wires, and medical calls with street-by-street navigation and a clean top-right tactical radar (`[F3]`).",
        ),
    ),
    ChapterSpec(
        key="apparatus_destruction",
        number=4,
        short_label="Destruction & Apparatus",
        title="Realistic Destruction & Apparatus",
        tagline="Real rigs, real tools, and structures that break apart the way real buildings do.",
        accent="#38d9f5",
        bullets=(
            "**Solid-Mass Engine 9 & Hands-On Equipment:** Roll up articulating aluminum compartment doors, pull attack lines from the live hose bed, work the interactive 3D 1,500 GPM pump panel (`[P]`), throw 24-ft ladders onto any facade, stage the BlowHard BH-20 PPV fan, spread jammed car doors with Holmatro Jaws of Life, and run Stryker LIFEPAK 35 EMS care.",
            '**True Interior Framing & Crash Destruction:** Open walls down to 16"-on-center timber studs, pink insulation, copper pipes, and wiring; vent pitched roofs with a Stihl chainsaw; and respond to multi-hit car crashes with peeling panels, deployed airbags, and engine fires.',
            "**Dynamic Street Consequences & Safety Review:** Struck hydrants erupt into 12-meter water geysers, compromised trees crash across lanes, sheared NW Natural gas meters vent explosive plumes, and preventable accidents trigger an official PF&R Safety Officer debrief.",
        ),
    ),
)

CHAPTER_BY_KEY: Dict[str, ChapterSpec] = {c.key: c for c in CHAPTERS}


# ---------------------------------------------------------------------------
# Curated Visual Showcase Rules (100% Player-Facing Titles & Captions)
# ---------------------------------------------------------------------------

CURATED_ASSET_RULES: Tuple[Tuple[str, str, int, str, str], ...] = (
    # Chapter 1: Fire & Reading Smoke
    (
        r"anim_.*(reading_smoke|smoke|flashover|backdraft|v15s)",
        "fire_smoke",
        10,
        "Volumetric Reading Smoke & HDR Fire in Motion",
        "Watch smoke build from light incipient plumes and brown attic eaves to pumping black fire, HDR flashover, and white steam.",
    ),
    (
        r"(v15s_01|incipient|laminar)",
        "fire_smoke",
        11,
        "Incipient Fire — Laminar Light-Grey Smoke",
        "Early compartment stage with wispy, slow-rising light-grey smoke venting above clean intake air.",
    ),
    (
        r"(v15s_02|attic.*eave|eave.*push|brown.*wood)",
        "fire_smoke",
        12,
        "Attic Eave Push — Pressurized Brown Wood Smoke",
        "Dense brown-tan structural wood smoke pushing out along roof soffits and gable eaves.",
    ),
    (
        r"(v15s_03|vent.*limited|pumping.*black)",
        "fire_smoke",
        13,
        'Vent-Limited "Black Fire" — Pumping Smoke',
        "Fuel-rich, oxygen-starved turbulent black smoke breathing violently at the doorway before ignition.",
    ),
    (
        r"(v15s_04|door.*open|flow.*path|flashover)",
        "fire_smoke",
        14,
        "Door-Open Flow Path — HDR Flashover Ignition",
        "Fresh intake air feeds superheated upper gases, igniting rollover jets and full-room flashover.",
    ),
    (
        r"(v15s_05|backdraft|fireball)",
        "fire_smoke",
        15,
        "Backdraft Detonation — Exterior Fireball",
        "Inrushing oxygen sweeps under trapped gases and erupts into an explosive exterior fireball.",
    ),
    (
        r"(v15s_06|water.*read|water.*steam|chief.*water|white.*steam)",
        "fire_smoke",
        16,
        'Chief 360° "Reading Water" — White Steam Conversion',
        "Interior hoseline knockdown shifts doorway exhaust to soft white steam while remaining brown eaves flag attic extension.",
    ),
    (
        r"(v15fg_03|radiant|exposure|melted.*bin)",
        "fire_smoke",
        17,
        "Radiant Heat Exposure — Blistered Siding & Warped Bins",
        "Radiant heat blisters adjacent homes, melts curbside Portland bins, and ignites nearby shrubs.",
    ),
    (
        r"(v15fg_04|pge|transformer|powerline|downed.*arc|3tier.*wire)",
        "fire_smoke",
        18,
        "Overhead PGE Transformers & Live Arcing Powerlines",
        "Storm- and fire-severed utility lines remain silently energized or erupt in violent arcs across wet streets.",
    ),
    (
        r"anim_.*(radiant|exposure|powerline|arc|pge|v15g)",
        "fire_smoke",
        19,
        "Radiant Fire Spread & Live Arcing Powerlines",
        "Radiant heat pushing across exposures alongside an intermittently arcing downed utility wire.",
    ),

    # Chapter 2: Firefighter Survival & SCBA
    (
        r"anim_.*(scba|visor|mayday|survival|pass|roof|v15f)",
        "scba_survival",
        20,
        "1P SCBA Visor Wipe, PASS Strobe & MAYDAY Survival",
        "First-person facepiece condensation, gloved visor wipe, internal air LEDs, and emergency PASS strobe.",
    ),
    (
        r"(v15fg_01|scba|visor|steam.*droplet|wall.*hug)",
        "scba_survival",
        21,
        "First-Person SCBA Visor, Steam Droplets & Wall-Hug Search",
        "External facepiece fog and droplets you wipe clear with [V], internal MSA G1 air LEDs, and blackout wall orientation.",
    ),
    (
        r"(v15fg_02|mayday|lunar|pass.*strobe|rit)",
        "scba_survival",
        22,
        "Live Mic MAYDAY, LUNAR Card & PASS Rescue Strobe",
        "Call a real voice MAYDAY with [M], follow the LUNAR prompt card, activate your 95 dB PASS strobe, and summon RIT.",
    ),
    (
        r"(blowhard|bh20|ppv)",
        "scba_survival",
        23,
        "BlowHard BH-20 PPV Fan & Smoke Clearing",
        "Stage the battery-powered positive-pressure fan at the front doorway to clear interior smoke.",
    ),
    (
        r"(lifepak|stryker|ems)",
        "scba_survival",
        24,
        "Stryker LIFEPAK 35 Cardiac Monitor & EMS Care",
        "Hands-on emergency medical gear and patient transport alongside AMR crews.",
    ),
    (
        r"(stihl|vent.*saw|flir|k65|altair|4xr|hero.*prop|fireground.*prop)",
        "scba_survival",
        25,
        "Stihl Vent Saw, FLIR K65 TIC & ALTAIR 4XR",
        "Sculpted firefighter tools ready in your hands for thermal search, gas monitoring, and roof cuts.",
    ),
    (
        r"(roof.*sound|collapse|fall.*through)",
        "scba_survival",
        26,
        "Roof Sounding & Structural Fall-Through Hazard",
        "Probe fire-weakened roof decking with a long tool before stepping onto spongy boards.",
    ),

    # Chapter 3: Real SE Portland & Official Fleet
    (
        r"anim_.*(portland|hawthorne|fred|chavez|pnw|aerial|city|v15c|tour)",
        "portland_fleet",
        30,
        "Southeast Portland Corridor & Neighborhood Landmarks",
        "Sweep past real SE Portland storefronts, Hawthorne Fred Meyer, Coe Circle, Laurelhurst gates, and PNW greenery.",
    ),
    (
        r"(v15c_01|fred.*meyer)",
        "portland_fleet",
        31,
        "Hawthorne Fred Meyer — Surface Lot & West Roof Deck",
        "3805 SE Hawthorne flagship with its full north parking lot, covered west roof deck, and neighborhood traffic.",
    ),
    (
        r"(v15c_02|coe.*circle|joan.*arc)",
        "portland_fleet",
        32,
        "Coe Circle — Joan of Arc Equestrian Monument",
        "Portland's gilded bronze Joan of Arc statue centering the historic NE Chavez & Glisan roundabout.",
    ),
    (
        r"(v15c_03|laurelhurst.*gate|sandstone.*gate|parking.*lot)",
        "portland_fleet",
        33,
        "Laurelhurst 1910 Sandstone Gates & Neighborhood Parking",
        "Historic sandstone entry arches at NE Chavez & Stark beside hundreds of real Portland parking lots.",
    ),
    (
        r"(v15c_04|farcry|pnw.*foliage|micro.*landscap|roof.*clear)",
        "portland_fleet",
        34,
        "Lush Pacific Northwest Greenery & Micro-Landscaped Yards",
        "Over 23,000 sword ferns, salal, hydrangeas, and rhododendrons lining 478 residential SE Portland yards.",
    ),
    (
        r"(v15c_05|chavez.*storefront|real.*storefront|facade|parallax)",
        "portland_fleet",
        35,
        "SE Cesar Chavez Blvd Storefronts & Depth-Lit Windows",
        "Real named neighborhood businesses with furnished parallax interiors, utility lines, and curbside bins.",
    ),
    (
        r"(truck25|truck_25|aerial.*ladder)",
        "portland_fleet",
        36,
        "PF&R Truck 25 — 100-ft Aerial Ladder",
        "Portland Fire & Rescue heavy aerial truck staged on scene with outriggers and elevated ladder.",
    ),
    (
        r"(v15a_02|trimet.*exterior|bus.*exterior|bus.*boarding)",
        "portland_fleet",
        37,
        "Walk-In TriMet Gillig Low-Floor Bus",
        "Portland TriMet bus with glowing LED route sign and open front and rear boarding doors.",
    ),
    (
        r"(v15a_03|trimet.*interior|bus.*interior|bus.*aisle)",
        "portland_fleet",
        38,
        "Walk-In TriMet Bus Cabin — Full Walkable Aisle",
        "Step aboard to check riders along the walkable aisle, priority seating, yellow grab rails, and driver seat.",
    ),
    (
        r"(ppb|interceptor|sert|bearcat|mcso|sheriff|federal|bucket.*truck|pbot|garbage.*truck|civic.*fleet|v15l)",
        "portland_fleet",
        39,
        "Portland Law Enforcement, Utility & Civic Fleet",
        "PPB Interceptors, SERT BearCat, MCSO Sheriff, Federal SUVs, PGE bucket trucks, PBOT crews, and garbage trucks.",
    ),
    (
        r"(v15c_06|clearcoat|aaa.*crew)",
        "portland_fleet",
        39,
        "Engine 9 Clearcoat & Animated PF&R Crewmates",
        "Rich crimson clearcoat finish on Engine 9 alongside animated crewmates and crisp HDR LED traffic signals.",
    ),
    (
        r"(v15_00|boot.*splash|splash|minimap|hud)",
        "portland_fleet",
        39,
        "Station 9 Pre-Flight Launch & Clean Studio HUD",
        "Fast startup directly into Station 9 with a crisp top-right radar minimap and uncluttered screen.",
    ),

    # Chapter 4: Realistic Destruction & Apparatus
    (
        r"anim_.*(engine9|slat|bus|trimet|crash|beamng|tree|hydrant|ragdoll|v15a|v15b)",
        "apparatus_destruction",
        40,
        "Solid-Mass Engine 9, Multi-Part Crashes & Destruction",
        "Articulating aluminum roll-up doors, rotating wheels, multi-hit car crashes, falling trees, and 12 m hydrant geysers.",
    ),
    (
        r"(v15a_01_|engine9.*slat|alcoa)",
        "apparatus_destruction",
        41,
        "Solid-Mass Engine 9 — Articulating Roll-Up Doors",
        "Sixteen-slat aluminum compartment doors sliding cleanly into overhead tracks with rotating forged Alcoa wheels.",
    ),
    (
        r"(v15a_01b|rear.*slat|hose.*bed|dual.*wheel)",
        "apparatus_destruction",
        42,
        "Engine 9 Rear Compartments & Live Hose Bed",
        "Reflective chevron rear step, articulating roll-up slats, packed attack and supply lines, and dual rear wheels.",
    ),
    (
        r"(v15a_04|pitched.*roof|unburned.*cut)",
        "apparatus_destruction",
        43,
        "Pitched-Roof Ventilation Walk & Chainsaw Cut",
        "Climb sloped SE Portland Craftsman roofs and open clean vertical ventilation cuts.",
    ),
    (
        r"(v15a_05|throw.*anywhere|tall.*ladder)",
        "apparatus_destruction",
        44,
        "Throw-Anywhere 24-ft Extension Ladder",
        "Throw and climb a 24-ft aluminum extension ladder against any building face in the district.",
    ),
    (
        r"(v15b_01|wall.*skeleton|studs.*batt|romex)",
        "apparatus_destruction",
        45,
        '16"-OC Structural Wall Skeletons',
        "Breaching walls reveals Douglas fir studs, pink fiberglass insulation, copper water pipes, and yellow wiring.",
    ),
    (
        r"(v15b_02|beamng|stage3|car.*crash|portland.*car|peeling|airbag|v15k)",
        "apparatus_destruction",
        46,
        "Multi-Part Vehicle Crashes, Peeling Panels & Airbags",
        "Progressive multi-hit deformation with detaching panels, deployed airbags, jammed extrication doors, and engine fires.",
    ),
    (
        r"(v15b_03|falling.*tree|hydrant.*geyser)",
        "apparatus_destruction",
        47,
        "Falling Roadside Trees & 12 m Sheared Hydrant Geyser",
        "Sheared hydrants erupt 12 meters skyward while struck roadside trees topple dynamically across lanes.",
    ),
    (
        r"(v15b_04|gas.*meter|electric.*meter|nw.*natural|lel100)",
        "apparatus_destruction",
        48,
        "Ruptured NW Natural Gas Meter & PGE Electric Meter",
        "Sheared residential gas service vents a visible vapor plume that pegs your ALTAIR 4XR detector to 100% LEL.",
    ),
    (
        r"(v15b_05|skeleton3d|ragdoll|citizen)",
        "apparatus_destruction",
        49,
        "Articulated Portland Citizens & Realistic Ragdolls",
        "Animated neighborhood pedestrians with realistic full-body physics for emergency rescue and MVC scenes.",
    ),
    (
        r"(v15b_06|safety.*accountability|investigation.*debrief)",
        "apparatus_destruction",
        49,
        "PF&R Safety Officer Accountability Debrief",
        "Apparatus crashes, building strikes, or civilian hazards trigger a formal Safety Officer review and shift debrief.",
    ),
)


# ---------------------------------------------------------------------------
# Data Structures
# ---------------------------------------------------------------------------

@dataclasses.dataclass
class MediaAsset:
    asset_id: str
    kind: str  # "still" | "motion" | "tour"
    chapter: str
    sort_rank: int
    title: str
    description: str
    still_file: Optional[str] = None
    gif_file: Optional[str] = None
    mp4_file: Optional[str] = None
    poster_file: Optional[str] = None
    width: Optional[int] = None
    height: Optional[int] = None
    frames: Optional[int] = None
    fps: Optional[float] = None
    still_bytes: int = 0
    gif_bytes: int = 0
    mp4_bytes: int = 0

    @property
    def primary_file(self) -> str:
        return self.gif_file or self.still_file or self.mp4_file or ""


@dataclasses.dataclass
class MediaBundle:
    media_dir: Path
    readme_prefix: str
    html_prefix: str
    tour_asset: Optional[MediaAsset]
    hero_still: Optional[MediaAsset]
    hero_asset: Optional[MediaAsset]
    motions: List[MediaAsset]
    stills: List[MediaAsset]
    by_chapter: Dict[str, List[MediaAsset]]
    total_bytes: int
    manifest_loaded: bool


@dataclasses.dataclass
class SimMetrics:
    """Retained for CLI backwards compatibility with existing automation."""
    fps_range: str = "60 FPS"
    facade_count: str = "1,000+"
    foliage_count: str = "23,200+"
    parking_lots: str = "333"
    dumpsters: str = "230"
    storefronts: str = "42"
    micro_lots: str = "478"


# ---------------------------------------------------------------------------
# Pure-Python Binary Image Helpers
# ---------------------------------------------------------------------------

def natural_key(text: str) -> List[Any]:
    return [int(tok) if tok.isdigit() else tok.lower() for tok in re.split(r"(\d+)", text)]


def format_size(num_bytes: int) -> str:
    if num_bytes <= 0:
        return "0 KB"
    if num_bytes >= BYTES_PER_MB:
        return f"{num_bytes / BYTES_PER_MB:.2f} MB"
    kb = max(1, int(round(num_bytes / BYTES_PER_KB)))
    return f"{kb} KB"


def read_jpeg_size(path: Path) -> Tuple[Optional[int], Optional[int]]:
    try:
        data = path.read_bytes()
    except OSError:
        return None, None
    if len(data) < 4 or data[:2] != b"\xff\xd8":
        return None, None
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


def read_gif_info(path: Path) -> Tuple[Optional[int], Optional[int], Optional[int]]:
    try:
        data = path.read_bytes()
    except OSError:
        return None, None, None
    if len(data) < 13 or data[:6] not in (b"GIF87a", b"GIF89a"):
        return None, None, None
    w, h = struct.unpack("<HH", data[6:10])
    frames = max(1, data.count(b"\x21\xf9\x04"))
    return w, h, frames


def humanize_title(stem: str) -> str:
    cleaned = STRIP_PREFIX_RE.sub("", stem).strip("_- ")
    if not cleaned:
        cleaned = re.sub(r"^(anim|video)_", "", stem, flags=re.IGNORECASE)
    raw_parts = [p for p in re.split(r"[_\-\s]+", cleaned) if p]
    words: List[str] = []
    for part in raw_parts:
        low = part.lower()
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


def classify_asset(stem: str, is_motion: bool) -> Tuple[str, int, str, str]:
    low = stem.lower()
    for pattern, chap, rank, title, desc in CURATED_ASSET_RULES:
        if re.search(pattern, low):
            if is_motion and "in motion" not in title.lower() and not pattern.startswith("anim_"):
                title = f"{title} (In Motion)"
            return chap, rank, title, desc

    if any(k in low for k in ("smoke", "fire", "flame", "hdr", "attic", "eave", "flashover", "backdraft", "steam", "radiant", "exposure", "powerline", "wire", "pge", "arc")):
        chap, rank = "fire_smoke", 19
    elif any(k in low for k in ("scba", "visor", "mask", "mayday", "lunar", "pass", "rit", "breath", "wall", "roof", "ppv", "blowhard", "lifepak", "stryker", "stihl", "flir", "altair")):
        chap, rank = "scba_survival", 29
    elif any(k in low for k in ("portland", "hawthorne", "fred", "coe", "joan", "laurelhurst", "pnw", "foliage", "chavez", "storefront", "facade", "parking", "aerial", "trimet", "bus", "truck25", "ppb", "sert", "mcso", "pbot", "garbage", "fleet", "clearcoat", "boot")):
        chap, rank = "portland_fleet", 39
    else:
        chap, rank = "apparatus_destruction", 49

    title = humanize_title(stem)
    if is_motion:
        title = f"{title} (In Motion)"
    desc = f"Captured live in-game across Station 9 and Southeast Portland ({CHAPTER_BY_KEY[chap].short_label})."
    return chap, rank, title, desc


def normalize_motion_stem(stem: str) -> str:
    low = stem.lower()
    if low.startswith("video_"):
        return "anim_" + stem[6:]
    return stem


def is_tour_file(name: str) -> bool:
    low = name.lower()
    return any(tok in low for tok in ("highlights_tour", "showcase_tour", "hero_tour", "hero_banner", "v15_tour"))


# ---------------------------------------------------------------------------
# Media Discovery (manifest.json + live directory scan)
# ---------------------------------------------------------------------------

def discover_v15_media(
    media_dir: Path,
    readme_prefix: str,
    html_prefix: str,
) -> MediaBundle:
    manifest_data: Dict[str, Any] = {}
    manifest_path = media_dir / "manifest.json"
    manifest_loaded = False
    if manifest_path.is_file():
        try:
            manifest_data = json.loads(manifest_path.read_text(encoding="utf-8"))
            manifest_loaded = True
        except (OSError, json.JSONDecodeError) as exc:
            print(f"[WARN] Could not parse {manifest_path}: {exc}", file=sys.stderr)

    mf_stills: Dict[str, Dict[str, Any]] = {}
    for s in manifest_data.get("stills", []) or []:
        if isinstance(s, dict) and s.get("file"):
            mf_stills[str(s["file"])] = s

    mf_anims_by_file: Dict[str, Dict[str, Any]] = {}
    for a in manifest_data.get("animations", []) or []:
        if not isinstance(a, dict):
            continue
        if isinstance(a.get("gif"), dict) and a["gif"].get("file"):
            mf_anims_by_file[str(a["gif"]["file"])] = a
        if isinstance(a.get("mp4"), dict) and a["mp4"].get("file"):
            mf_anims_by_file[str(a["mp4"]["file"])] = a

    mf_tour = manifest_data.get("tour_gif") if isinstance(manifest_data.get("tour_gif"), dict) else None

    jpg_files: List[Path] = []
    gif_files: List[Path] = []
    mp4_files: List[Path] = []
    total_bytes = 0

    if media_dir.is_dir():
        for p in sorted(media_dir.iterdir(), key=lambda x: natural_key(x.name)):
            if not p.is_file() or p.name.startswith("."):
                continue
            ext = p.suffix.lower()
            if ext in (".jpg", ".jpeg"):
                jpg_files.append(p)
                total_bytes += p.stat().st_size
            elif ext == ".gif":
                gif_files.append(p)
                total_bytes += p.stat().st_size
            elif ext == ".mp4":
                mp4_files.append(p)
                total_bytes += p.stat().st_size

    jpg_by_stem: Dict[str, Path] = {p.stem.lower(): p for p in jpg_files}

    # 1. Identify optional animated highlights tour GIF (+ optional paired MP4)
    tour_asset: Optional[MediaAsset] = None
    remaining_gifs: List[Path] = []
    remaining_mp4s: List[Path] = list(mp4_files)
    tour_filename_from_mf = str(mf_tour["file"]) if (mf_tour and mf_tour.get("file")) else None

    for gp in gif_files:
        if tour_asset is None and (gp.name == tour_filename_from_mf or is_tour_file(gp.name)):
            gw, gh, gframes = read_gif_info(gp)
            if mf_tour and gp.name == tour_filename_from_mf:
                gw = mf_tour.get("width", gw)
                gh = mf_tour.get("height", gh)
                gframes = mf_tour.get("frames", gframes)
            paired_mp4 = next((mp for mp in remaining_mp4s if mp.stem.lower() == gp.stem.lower()), None)
            if paired_mp4 is not None:
                remaining_mp4s = [mp for mp in remaining_mp4s if mp != paired_mp4]
            tour_asset = MediaAsset(
                asset_id=gp.stem.lower(),
                kind="tour",
                chapter="portland_fleet",
                sort_rank=0,
                title="Portland Fire Station 9 — Gameplay Highlights Tour",
                description="Live tour across volumetric reading smoke, first-person SCBA survival, real Southeast Portland landmarks, and Engine 9 apparatus operations.",
                gif_file=gp.name,
                mp4_file=paired_mp4.name if paired_mp4 else None,
                width=gw,
                height=gh,
                frames=gframes,
                fps=(float(mf_tour["fps"]) if (mf_tour and mf_tour.get("fps")) else None),
                gif_bytes=gp.stat().st_size,
                mp4_bytes=paired_mp4.stat().st_size if paired_mp4 else 0,
            )
        else:
            remaining_gifs.append(gp)

    # 2. Pair motion GIFs and MP4s by normalized stem
    motion_groups: Dict[str, Dict[str, Path]] = {}
    for gp in remaining_gifs:
        key = normalize_motion_stem(gp.stem).lower()
        motion_groups.setdefault(key, {})["gif"] = gp
    for mp in remaining_mp4s:
        key = normalize_motion_stem(mp.stem).lower()
        raw_key = mp.stem.lower()
        if raw_key in motion_groups:
            motion_groups[raw_key]["mp4"] = mp
        else:
            motion_groups.setdefault(key, {})["mp4"] = mp

    used_poster_stills: set[str] = set()
    motions: List[MediaAsset] = []
    for key in sorted(motion_groups.keys(), key=natural_key):
        grp = motion_groups[key]
        gp = grp.get("gif")
        mp = grp.get("mp4")
        rep_stem = (gp.stem if gp else mp.stem) if (gp or mp) else key

        chap, rank, title, desc = classify_asset(rep_stem, is_motion=True)

        mf_entry = None
        if gp and gp.name in mf_anims_by_file:
            mf_entry = mf_anims_by_file[gp.name]
        elif mp and mp.name in mf_anims_by_file:
            mf_entry = mf_anims_by_file[mp.name]

        gw: Optional[int] = None
        gh: Optional[int] = None
        gframes: Optional[int] = None
        fps_val: Optional[float] = None
        if gp:
            gw, gh, gframes = read_gif_info(gp)
        if mf_entry:
            ginfo = mf_entry.get("gif") or {}
            minfo = mf_entry.get("mp4") or {}
            gw = minfo.get("width") or ginfo.get("width") or gw
            gh = minfo.get("height") or ginfo.get("height") or gh
            gframes = mf_entry.get("source_frame_count") or ginfo.get("frames") or minfo.get("frames") or gframes
            fps_val = minfo.get("fps") or ginfo.get("fps")

        poster_name: Optional[str] = None
        stripped = re.sub(r"^(anim|video)_", "", rep_stem.lower())
        for cand_stem in (rep_stem.lower(), key, stripped):
            if cand_stem in jpg_by_stem:
                poster_name = jpg_by_stem[cand_stem].name
                used_poster_stills.add(poster_name)
                break

        motions.append(
            MediaAsset(
                asset_id=key,
                kind="motion",
                chapter=chap,
                sort_rank=rank,
                title=title,
                description=desc,
                gif_file=gp.name if gp else None,
                mp4_file=mp.name if mp else None,
                poster_file=poster_name,
                width=gw,
                height=gh,
                frames=gframes,
                fps=float(fps_val) if fps_val is not None else None,
                gif_bytes=gp.stat().st_size if gp else 0,
                mp4_bytes=mp.stat().st_size if mp else 0,
            )
        )

    # 3. Collect all showcase JPEG stills
    stills: List[MediaAsset] = []
    for jp in jpg_files:
        if jp.name.lower().startswith("anim_") and jp.name in used_poster_stills:
            continue
        chap, rank, title, desc = classify_asset(jp.stem, is_motion=False)
        sw, sh = read_jpeg_size(jp)
        mf_s = mf_stills.get(jp.name)
        if mf_s:
            sw = mf_s.get("width", sw)
            sh = mf_s.get("height", sh)
        stills.append(
            MediaAsset(
                asset_id=jp.stem.lower(),
                kind="still",
                chapter=chap,
                sort_rank=rank,
                title=title,
                description=desc,
                still_file=jp.name,
                width=sw,
                height=sh,
                still_bytes=jp.stat().st_size,
            )
        )

    motions.sort(key=lambda a: (a.sort_rank, natural_key(a.asset_id)))
    stills.sort(key=lambda a: (a.sort_rank, natural_key(a.asset_id)))

    # Assign best fallback JPEG poster to any MP4 without an exact-stem poster
    stills_by_chapter: Dict[str, List[MediaAsset]] = {c.key: [] for c in CHAPTERS}
    for st in stills:
        stills_by_chapter.setdefault(st.chapter, []).append(st)

    for m in motions:
        if m.mp4_file and not m.poster_file:
            chap_stills = stills_by_chapter.get(m.chapter) or []
            if chap_stills:
                pick = chap_stills[0]
                if m.chapter == "fire_smoke":
                    for cs in chap_stills:
                        if any(k in cs.asset_id for k in ("flashover", "backdraft", "v15s_04")):
                            pick = cs
                            break
                m.poster_file = pick.still_file
            elif stills:
                m.poster_file = stills[0].still_file

    if tour_asset and tour_asset.mp4_file and not tour_asset.poster_file and stills:
        tour_asset.poster_file = stills[0].still_file

    by_chapter: Dict[str, List[MediaAsset]] = {c.key: [] for c in CHAPTERS}
    for m in motions:
        by_chapter.setdefault(m.chapter, []).append(m)
    for st in stills:
        by_chapter.setdefault(st.chapter, []).append(st)
    for chap_key in by_chapter:
        by_chapter[chap_key].sort(key=lambda a: (a.sort_rank, 0 if a.kind == "motion" else 1, natural_key(a.asset_id)))

    # Pick signature hero still (prefer dramatic flashover / clearcoat Engine 9 / Fred Meyer)
    hero_still: Optional[MediaAsset] = None
    for pat in ("flashover", "v15s_04", "clearcoat", "v15c_06", "fred", "v15c_01", "engine9", "v15a_01"):
        hit = next((s for s in stills if pat in s.asset_id), None)
        if hit:
            hero_still = hit
            break
    if hero_still is None and stills:
        hero_still = stills[0]

    # Pick primary hero visual for docs/index.html frame (prefer tour, else smoke motion, else hero_still)
    hero_asset: Optional[MediaAsset] = tour_asset
    if hero_asset is None and motions:
        smoke_motions = [m for m in motions if m.chapter == "fire_smoke"]
        hero_asset = smoke_motions[0] if smoke_motions else motions[0]
    if hero_asset is None:
        hero_asset = hero_still

    return MediaBundle(
        media_dir=media_dir,
        readme_prefix=readme_prefix.rstrip("/"),
        html_prefix=html_prefix.rstrip("/"),
        tour_asset=tour_asset,
        hero_still=hero_still,
        hero_asset=hero_asset,
        motions=motions,
        stills=stills,
        by_chapter=by_chapter,
        total_bytes=total_bytes,
        manifest_loaded=manifest_loaded,
    )


# ---------------------------------------------------------------------------
# Metrics & Optional Doc Resolution
# ---------------------------------------------------------------------------

def load_metrics(args: argparse.Namespace) -> SimMetrics:
    m = SimMetrics()
    if args.metrics_json:
        mp = Path(args.metrics_json)
        if not mp.is_file():
            raise FileNotFoundError(f"Metrics JSON not found: {mp}")
        raw = json.loads(mp.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ValueError(f"Metrics JSON must be an object: {mp}")
        merged: Dict[str, Any] = {}
        for section_key in ("summary", "metrics", "telemetry"):
            if isinstance(raw.get(section_key), dict):
                merged.update(raw[section_key])
        merged.update(raw)
        for field_name in ("fps_range", "facade_count", "foliage_count", "parking_lots", "dumpsters", "storefronts", "micro_lots"):
            if field_name in merged and merged[field_name] is not None:
                setattr(m, field_name, str(merged[field_name]))

    for k in ("fps_range", "facade_count", "foliage_count", "parking_lots", "dumpsters", "storefronts", "micro_lots"):
        val = getattr(args, k, None)
        if val:
            setattr(m, k, str(val))
    return m


def resolve_splat_guide_rel(repo_root: Path, explicit: Optional[str]) -> str:
    if explicit:
        return explicit
    for rel in ("docs/IPHONE_GAUSSIAN_SPLAT_HOWTO.md", "docs/STATION9_GAUSSIAN_SPLAT_CAPTURE_GUIDE.md"):
        if (repo_root / rel).is_file():
            return rel
    return "docs/IPHONE_GAUSSIAN_SPLAT_HOWTO.md"


# ---------------------------------------------------------------------------
# README.md Renderer (100% Pure Player-Facing Gameplay Showcase)
# ---------------------------------------------------------------------------

def _render_card_td(asset: MediaAsset, prefix: str) -> str:
    img_file = asset.gif_file or asset.still_file or asset.poster_file or ""
    img_src = html.escape(f"{prefix}/{img_file}", quote=True)
    alt = html.escape(asset.title, quote=True)
    title = html.escape(asset.title)
    desc = html.escape(asset.description)
    mp4_bit = ""
    if asset.mp4_file:
        mp4_href = html.escape(f"{prefix}/{asset.mp4_file}", quote=True)
        mp4_bit = f' · <a href="{mp4_href}">Watch MP4</a>'
    return (
        '    <td width="50%" valign="top">\n'
        f'      <img src="{img_src}" alt="{alt}" width="420" /><br/>\n'
        f'      <strong>{title}</strong><br/>\n'
        f'      <sub>{desc}{mp4_bit}</sub>\n'
        "    </td>"
    )


def _render_two_col_cards(items: Sequence[MediaAsset], prefix: str) -> str:
    if not items:
        return ""
    lines: List[str] = ["<table>"]
    for i in range(0, len(items), 2):
        pair = items[i : i + 2]
        lines.append("  <tr>")
        lines.append(_render_card_td(pair[0], prefix))
        if len(pair) == 2:
            lines.append(_render_card_td(pair[1], prefix))
        else:
            lines.append('    <td width="50%" valign="top"></td>')
        lines.append("  </tr>")
    lines.append("</table>")
    return "\n".join(lines)


def render_readme_md(
    bundle: MediaBundle,
    metrics: SimMetrics,
    repo_root: Path,
    splat_guide_rel: str,
) -> str:
    lines: List[str] = []
    prefix = bundle.readme_prefix

    # Title & Punchy Store-Page Pitch
    lines.append("# Portland Fire Station 9 — Open-World Firefighting Simulator")
    lines.append("")
    lines.append(
        "Step onto the apparatus floor at **Portland Fire & Rescue Station 9** (`1706 SE Cesar E Chavez Blvd`) and respond "
        "across **4 km × 4 km of real Southeast Portland** — from Hawthorne and Belmont to Division, Laurelhurst Park, and Mt. Tabor. "
        "Read living smoke, go on-air in first-person SCBA, drive Engine 9 through rain-slicked streets, work the 3D pump panel, "
        "and command multi-company rescues across 49 authentic 911 calls."
    )
    lines.append("")
    lines.append(
        f"**[▶ Play in Your Browser ↗]({GITHUB_PLAY_URL})** · "
        f"**[Showcase Portal ↗]({GITHUB_PAGES_URL})** · "
        f"**[Visual Changelog (Screenshots)](CHANGELOG.md)**"
    )
    lines.append("")

    # Prominent Hero Visual + Animated Tour
    shown_hero_files: set[str] = set()
    if bundle.hero_still is not None and bundle.hero_still.still_file:
        hs = bundle.hero_still
        shown_hero_files.add(hs.still_file)
        lines.append('<p align="center">')
        lines.append(
            f'  <img src="{html.escape(prefix + "/" + hs.still_file, quote=True)}" '
            f'alt="{html.escape(hs.title, quote=True)}" width="840" />'
        )
        lines.append("</p>")
        lines.append(
            f'<p align="center"><strong>{html.escape(hs.title)}</strong> — '
            f'<sub>{html.escape(hs.description)}</sub></p>'
        )
        lines.append("")

    if bundle.tour_asset is not None and bundle.tour_asset.gif_file:
        ta = bundle.tour_asset
        shown_hero_files.add(ta.gif_file)
        lines.append('<p align="center">')
        lines.append(
            f'  <img src="{html.escape(prefix + "/" + ta.gif_file, quote=True)}" '
            f'alt="{html.escape(ta.title, quote=True)}" width="840" />'
        )
        lines.append("</p>")
        mp4_bit = (
            f' · <a href="{html.escape(prefix + "/" + ta.mp4_file, quote=True)}">Watch Video</a>'
            if ta.mp4_file
            else ""
        )
        lines.append(
            f'<p align="center"><strong>Animated Gameplay Tour</strong> — '
            f'<sub>{html.escape(ta.description)}{mp4_bit}</sub></p>'
        )
        lines.append("")

    # STRICTLY TWO LAUNCH METHODS right near the top
    lines.append("## Play Now")
    lines.append("")
    lines.append("| 1. Play in Your Browser | 2. Native macOS Desktop App |")
    lines.append("| :--- | :--- |")
    launch_cmd_link = (
        "[`Launch_Station9_Simulator.command`](Launch_Station9_Simulator.command)"
        if (repo_root / "Launch_Station9_Simulator.command").is_file()
        else "`Launch_Station9_Simulator.command`"
    )
    lines.append(
        f"| **Instant play — no download required:**<br/>"
        f"Open **[`{GITHUB_PLAY_URL}`]({GITHUB_PLAY_URL})**<br/><br/>"
        f"Automatically adapts visual quality and touch or controller layouts for **Desktop browsers, iPad, iPhone, and Fire TV / VegaOS**. "
        f"| **Full native desktop experience:**<br/>"
        f"Double-click **`Station 9 Simulator.app`** (or {launch_cmd_link})<br/><br/>"
        f"Delivers full native **Apple HDR/EDR** fire lighting, **60 FPS** desktop fidelity, and live microphone MAYDAY radio support. |"
    )
    lines.append("")

    # Animated In-Game Motion Showcase (when motion clips exist)
    if bundle.motions:
        lines.append("## In-Game Motion Showcase")
        lines.append("")
        lines.append(_render_two_col_cards(bundle.motions, prefix))
        lines.append("")

    # 4 Crisp Visual Gameplay Chapters
    lines.append("## Gameplay Highlights")
    lines.append("")

    for chap in CHAPTERS:
        lines.append(f"### {chap.number}. {chap.title}")
        lines.append("")
        lines.append(f"*{chap.tagline}*")
        lines.append("")
        for bullet in chap.bullets:
            lines.append(f"- {bullet}")
        lines.append("")

        chap_all = bundle.by_chapter.get(chap.key, [])
        chap_stills = [a for a in chap_all if a.kind == "still"]
        chap_items = chap_stills if chap_stills else chap_all
        if chap_items:
            lines.append(_render_two_col_cards(chap_items, prefix))
            lines.append("")

    # Prominent Visual Changelog Callout
    lines.append("## Visual Changelog")
    lines.append("")
    lines.append(
        "Browse every new firefighter prop, emergency vehicle, Portland building facade, fire upgrade, "
        "and physics addition visually — organized as scannable screenshots instead of walls of text:"
    )
    lines.append("")
    lines.append(
        f"👉 **[Open the Visual Changelog (`CHANGELOG.md`)](CHANGELOG.md)** · "
        f"**[Interactive Web Gallery ↗]({GITHUB_CHANGELOG_URL})**"
    )
    lines.append("")

    # Clean, Compact Controls Reference highlighting [?]
    lines.append("## Controls")
    lines.append("")
    lines.append(
        "> **Press `[?]` anytime in-game** to open the interactive **Keyboard & Controller Controls Overlay**."
    )
    lines.append("")
    lines.append("| Action | Keyboard & Mouse | Bluetooth Controller (Xbox / PlayStation) |")
    lines.append("| :--- | :--- | :--- |")
    controls_rows: Tuple[Tuple[str, str, str], ...] = (
        ("**In-Game Controls Overlay**", "**`?`** (Toggle full key & controller reference)", "Pause / On-screen help"),
        ("Move · Sprint · Smoke-Layer Crouch · Jump", "`WASD` · `Shift` · `C` Crouch · `Space` (`2×` Aerial)", "`LS` · `L3` · `B`/`○` · `A`/`✕`"),
        ("**SCBA Mask (Go On-Air)**", "**Hold `O`** (1P facepiece + air supply)", "`RB` / `R1`"),
        ("**Wipe SCBA Visor / 1P–3P Camera**", "**`V`** (Wipe visor On-Air; else 1P/3P · `Shift+V` Shoulder)", "`R3`"),
        ("**Live Mic MAYDAY & PASS Panic Strobe**", "**`M`** Mayday Mic (LUNAR) · **`Shift+M`** PASS Panic", "Radial Wheel (`Hold LB`/`L1`)"),
        ("**Chief 360° Smoke Read & Minimap Radar**", "**`F4`** Reading Smoke · **`F3`** Tactical Minimap", "`Back` / `Create` (Minimap)"),
        ("Thermal Camera · 4-Gas Detector · Turnouts", "`T` FLIR K65 · `Z` ALTAIR 4XR · `B` Turnouts (`Shift+B` Rank)", "`D-Up` Thermal · `Start`/`Opt` Gear"),
        ("Interact · Use Tool / Spray · Drop Tool", "`E` Interact · `LMB` Use / Spray · `Q` Drop · `Shift+H` Jaws", "`X`/`□` · `RT`/`R2` · Hold `B`/`○`"),
        ("Drive Engine 9 · 3D Pump Panel · Bay Door", "`F` Drive · `P` 3D Pump Panel · `G` Bay Door", "`Y`/`△` · `D-Right` Pump · `X`/`□` Bay"),
        ("Code-3 Strobes · Siren · Air Horn · Headlights", "`L` Strobes · `H` Siren · `Space` Horn · `K` Headlights", "`D-Up` Strobes · `RB`/`R1` Siren · `L3` Horn"),
        ("911 Dispatch · Command Orders · Gear Menu", "`N` BOEC 911 CAD · `` ` `` Command Wheel · `I` Shift Menu", "`D-Down` 911 · `D-Left` Orders"),
        ("Photo Mode · Clean HUD · Reset", "`F9` Photo Mode · `F1` Hide HUD · `R` Reset", "Keyboard shortcuts"),
    )
    for action, kb, pad in controls_rows:
        lines.append(f"| {action} | {kb} | {pad} |")
    lines.append("")

    # Quiet 2-line footer at the very bottom
    lines.append("---")
    lines.append("")
    lines.append(
        f"- **Scanning real Station 9 bays or rooms:** [iPhone Gaussian Splatting Guide]({splat_guide_rel})"
    )
    lines.append(
        "- **Contributors & AI coding agents:** [Developer & Agent Architecture Reference](docs/AGENT_ARCHITECTURE.md)"
    )
    lines.append("")

    return "\n".join(lines)


# ---------------------------------------------------------------------------
# docs/index.html Renderer (Pure Player-Facing Dark-Glass Showcase Portal)
# ---------------------------------------------------------------------------

def _safe_json_for_script(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, indent=2).replace("</", "<\\/")


def _md_inline_to_html(text: str) -> str:
    escaped = html.escape(text)
    escaped = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", escaped)
    escaped = re.sub(r"`([^`]+)`", r"<code>\1</code>", escaped)
    return escaped


def render_docs_index_html(
    bundle: MediaBundle,
    metrics: SimMetrics,
    repo_root: Path,
    splat_guide_rel: str,
) -> str:
    prefix = bundle.html_prefix

    # Hero media block (inline video when MP4 exists, else GIF/JPG)
    hero_media_html = ""
    if bundle.hero_asset is not None:
        h = bundle.hero_asset
        if h.mp4_file:
            poster_attr = f' poster="{html.escape(prefix + "/" + h.poster_file, quote=True)}"' if h.poster_file else ""
            hero_media_html = (
                f'<video autoplay loop muted playsinline preload="metadata"{poster_attr} '
                f'aria-label="{html.escape(h.title, quote=True)}">\n'
                f'            <source src="{html.escape(prefix + "/" + h.mp4_file, quote=True)}" type="video/mp4" />\n'
                f'          </video>'
            )
        elif h.gif_file:
            hero_media_html = (
                f'<img src="{html.escape(prefix + "/" + h.gif_file, quote=True)}" '
                f'alt="{html.escape(h.title, quote=True)}" width="854" height="480" loading="eager" />'
            )
        elif h.still_file:
            hero_media_html = (
                f'<img src="{html.escape(prefix + "/" + h.still_file, quote=True)}" '
                f'alt="{html.escape(h.title, quote=True)}" width="854" height="480" loading="eager" />'
            )
    if not hero_media_html:
        hero_media_html = (
            '<div style="aspect-ratio:16/9;display:grid;place-items:center;color:#9aa9be;">'
            'Portland Fire Station 9 — Showcase Preview Ready</div>'
        )

    # Inline Motion Reels
    video_cards_html: List[str] = []
    for idx, m in enumerate(bundle.motions):
        chap = CHAPTER_BY_KEY[m.chapter]
        mp4_src = f"{prefix}/{m.mp4_file}" if m.mp4_file else ""
        gif_src = f"{prefix}/{m.gif_file}" if m.gif_file else ""
        poster_src = f"{prefix}/{m.poster_file}" if m.poster_file else ""

        if mp4_src:
            poster_attr = f' poster="{html.escape(poster_src, quote=True)}"' if poster_src else ""
            media_tag = (
                f'<video autoplay loop muted playsinline preload="metadata"{poster_attr}>\n'
                f'              <source src="{html.escape(mp4_src, quote=True)}" type="video/mp4" />\n'
                f'            </video>'
            )
            dl_link = f'<a class="reel-dl" href="{html.escape(mp4_src, quote=True)}" target="_blank" rel="noopener noreferrer">Video ↗</a>'
        else:
            media_tag = f'<img src="{html.escape(gif_src, quote=True)}" alt="{html.escape(m.title, quote=True)}" loading="lazy" decoding="async" />'
            dl_link = f'<a class="reel-dl" href="{html.escape(gif_src, quote=True)}" target="_blank" rel="noopener noreferrer">GIF ↗</a>'

        video_cards_html.append(
            f'''        <article class="reel-card" data-motion-idx="{idx}">
          <div class="reel-stage" role="button" tabindex="0" aria-label="Expand {html.escape(m.title, quote=True)}">
            {media_tag}
            <span class="shot-num" style="border-color:{chap.accent};">{html.escape(chap.short_label)}</span>
          </div>
          <div class="shot-meta">
            <div class="reel-row">
              <div class="shot-title">{html.escape(m.title)}</div>
              {dl_link}
            </div>
            <div class="shot-desc">{html.escape(m.description)}</div>
          </div>
        </article>'''
        )

    motion_section_html = ""
    if video_cards_html:
        motion_section_html = f'''
    <!-- In-Game Motion Showcase -->
    <section id="motion-reels">
      <div class="sec-head">
        <div>
          <div class="sec-kicker">Live In-Engine Clips</div>
          <h2>In-Game Motion Showcase</h2>
        </div>
        <p class="sec-sub">Click any clip for fullscreen theater view</p>
      </div>
      <div class="reels-grid">
{chr(10).join(video_cards_html)}
      </div>
    </section>'''

    # Gallery payload
    gallery_payload: List[Dict[str, Any]] = []
    for chap in CHAPTERS:
        for asset in bundle.by_chapter.get(chap.key, []):
            item: Dict[str, Any] = {
                "id": asset.asset_id,
                "kind": asset.kind,
                "chapter": chap.key,
                "chapterLabel": chap.short_label,
                "accent": chap.accent,
                "title": asset.title,
                "desc": asset.description,
                "src": f"{prefix}/{asset.still_file or asset.gif_file or asset.poster_file or ''}",
            }
            if asset.mp4_file:
                item["mp4"] = f"{prefix}/{asset.mp4_file}"
            if asset.gif_file:
                item["gif"] = f"{prefix}/{asset.gif_file}"
            if asset.poster_file:
                item["poster"] = f"{prefix}/{asset.poster_file}"
            gallery_payload.append(item)

    motion_gallery_indices: List[int] = []
    for m in bundle.motions:
        gidx = next((i for i, g in enumerate(gallery_payload) if g["id"] == m.asset_id and g["kind"] == "motion"), 0)
        motion_gallery_indices.append(gidx)

    filter_buttons_html = ['<button class="filter-pill active" type="button" data-chapter="all" aria-pressed="true">All Highlights</button>']
    for chap in CHAPTERS:
        if bundle.by_chapter.get(chap.key):
            filter_buttons_html.append(
                f'<button class="filter-pill" type="button" data-chapter="{chap.key}" aria-pressed="false">'
                f'{html.escape(chap.short_label)}</button>'
            )

    pillar_cards_html: List[str] = []
    for chap in CHAPTERS:
        clean_bullets = "".join(
            f"<li>{_md_inline_to_html(b)}</li>"
            for b in chap.bullets
        )
        pillar_cards_html.append(
            f'''        <article class="glass-card pillar-card" style="--accent:{chap.accent};">
          <div class="pillar-num">0{chap.number} • {html.escape(chap.short_label)}</div>
          <h3>{html.escape(chap.title)}</h3>
          <p class="pillar-sub">{html.escape(chap.tagline)}</p>
          <ul class="pillar-list">{clean_bullets}</ul>
        </article>'''
        )

    splat_href = splat_guide_rel[len("docs/"):] if splat_guide_rel.startswith("docs/") else ("../" + splat_guide_rel)
    generated_date = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")

    return f'''<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0, viewport-fit=cover" />
  <meta name="theme-color" content="#0b1018" />
  <meta name="apple-mobile-web-app-capable" content="yes" />
  <meta name="apple-mobile-web-app-status-bar-style" content="black-translucent" />
  <meta name="apple-mobile-web-app-title" content="Station 9" />
  <link rel="manifest" href="manifest.webmanifest" />
  <link rel="apple-touch-icon" sizes="180x180" href="apple-touch-icon.png" />
  <link rel="icon" type="image/png" sizes="192x192" href="icon-192.png" />
  <meta name="description" content="Portland Fire Station 9 — Open-World 3D Firefighting Simulator set across 4 km × 4 km of Southeast Portland. Play in your browser or launch the native macOS Desktop App." />
  <title>Portland Fire Station 9 — Open-World Firefighting Simulator</title>
  <style>
    :root {{
      --bg-0: #06090f;
      --bg-1: #0c1320;
      --glass: rgba(14, 21, 34, 0.76);
      --glass-strong: rgba(10, 16, 26, 0.92);
      --border: rgba(255, 255, 255, 0.12);
      --border-hi: rgba(255, 255, 255, 0.24);
      --text: #eef3fa;
      --muted: #9aa9be;
      --crimson: #e12d39;
      --crimson-hi: #ff565e;
      --amber: #ff6b35;
      --gold: #f5b83d;
      --cyan: #38d9f5;
      --emerald: #2ee58d;
      --radius: 16px;
      --shadow: 0 18px 46px rgba(0, 0, 0, 0.52);
    }}

    * {{ box-sizing: border-box; margin: 0; padding: 0; }}
    html {{ scroll-behavior: smooth; background: var(--bg-0); color: var(--text); }}
    body {{
      font-family: -apple-system, BlinkMacSystemFont, "SF Pro Display", "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
      line-height: 1.55;
      background:
        radial-gradient(960px 480px at 12% -6%, rgba(225, 45, 57, 0.22), transparent 64%),
        radial-gradient(900px 500px at 88% 2%, rgba(56, 217, 245, 0.14), transparent 62%),
        radial-gradient(820px 560px at 50% 104%, rgba(255, 107, 53, 0.12), transparent 65%),
        linear-gradient(180deg, var(--bg-0) 0%, var(--bg-1) 52%, var(--bg-0) 100%);
      min-height: 100vh;
      overflow-x: hidden;
      -webkit-font-smoothing: antialiased;
    }}

    a {{ color: var(--cyan); text-decoration: none; }}
    a:hover {{ text-decoration: underline; }}
    code, kbd {{
      font-family: ui-monospace, "SF Mono", Menlo, Consolas, monospace;
      font-size: 0.86em;
    }}
    kbd {{
      display: inline-block;
      padding: 2px 7px;
      border-radius: 6px;
      background: rgba(255, 255, 255, 0.08);
      border: 1px solid rgba(255, 255, 255, 0.18);
      color: #fff;
      font-weight: 600;
      box-shadow: inset 0 -1px 0 rgba(0, 0, 0, 0.45);
    }}

    .wrap {{
      width: 100%;
      max-width: 1240px;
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
      background: rgba(6, 9, 15, 0.82);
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
      letter-spacing: 0.02em;
      color: var(--text);
      font-size: 0.96rem;
    }}
    .brand-badge {{
      width: 36px;
      height: 36px;
      border-radius: 10px;
      background: linear-gradient(135deg, var(--crimson) 0%, #8f141e 100%);
      border: 1px solid rgba(255, 196, 86, 0.58);
      display: grid;
      place-items: center;
      font-weight: 800;
      font-size: 0.84rem;
      color: #fff;
      box-shadow: 0 0 18px rgba(225, 45, 57, 0.38);
      flex-shrink: 0;
    }}
    .brand-sub {{
      display: block;
      font-size: 0.72rem;
      font-weight: 500;
      color: var(--muted);
      letter-spacing: 0.05em;
      text-transform: uppercase;
    }}
    .nav-links {{
      display: flex;
      align-items: center;
      gap: 16px;
      font-size: 0.86rem;
      font-weight: 500;
    }}
    .nav-links a {{ color: var(--muted); transition: color 0.16s ease; }}
    .nav-links a:hover {{ color: var(--text); text-decoration: none; }}
    .nav-changelog {{
      color: var(--gold) !important;
      font-weight: 600;
    }}
    .nav-gh {{
      padding: 7px 13px;
      border-radius: 999px;
      border: 1px solid var(--border-hi);
      background: rgba(255, 255, 255, 0.06);
      color: var(--text) !important;
      font-weight: 600;
      white-space: nowrap;
    }}
    .nav-gh:hover {{ background: rgba(255, 255, 255, 0.13); }}

    /* Hero */
    .hero {{ padding: 34px 0 24px; }}
    .hero-grid {{
      display: grid;
      grid-template-columns: 1.02fr 1.08fr;
      gap: 28px;
      align-items: center;
    }}
    .eyebrow {{
      display: inline-flex;
      align-items: center;
      gap: 8px;
      padding: 5px 12px;
      border-radius: 999px;
      background: rgba(225, 45, 57, 0.16);
      border: 1px solid rgba(255, 86, 94, 0.38);
      color: #ffc5c8;
      font-size: 0.75rem;
      font-weight: 700;
      letter-spacing: 0.07em;
      text-transform: uppercase;
      margin-bottom: 14px;
    }}
    .pulse-dot {{
      width: 8px;
      height: 8px;
      border-radius: 50%;
      background: var(--crimson-hi);
      box-shadow: 0 0 10px var(--crimson-hi);
      animation: pulse 2s infinite;
    }}
    @keyframes pulse {{
      0%, 100% {{ opacity: 1; transform: scale(1); }}
      50% {{ opacity: 0.45; transform: scale(0.82); }}
    }}
    h1 {{
      font-size: clamp(1.9rem, 3.5vw, 3.05rem);
      line-height: 1.09;
      font-weight: 800;
      letter-spacing: -0.02em;
      margin-bottom: 14px;
      background: linear-gradient(180deg, #ffffff 0%, #d3e0f2 100%);
      -webkit-background-clip: text;
      -webkit-text-fill-color: transparent;
    }}
    .hero-lead {{
      color: var(--muted);
      font-size: clamp(0.95rem, 1.25vw, 1.04rem);
      margin-bottom: 20px;
      max-width: 58ch;
    }}
    .hero-lead strong {{ color: var(--text); font-weight: 600; }}

    .cta-row {{
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 12px;
      margin-bottom: 14px;
    }}
    .btn {{
      display: inline-flex;
      align-items: center;
      justify-content: center;
      gap: 9px;
      padding: 13px 20px;
      border-radius: 12px;
      font-weight: 700;
      font-size: 0.94rem;
      cursor: pointer;
      border: 1px solid transparent;
      transition: transform 0.14s ease, box-shadow 0.18s ease, background 0.18s ease, border-color 0.18s ease;
      text-decoration: none !important;
    }}
    .btn:active {{ transform: translateY(1px) scale(0.99); }}
    .btn-play {{
      background: linear-gradient(135deg, #169859 0%, #0c6d3f 100%);
      border-color: rgba(46, 229, 141, 0.68);
      color: #fff;
      box-shadow: 0 10px 28px rgba(46, 229, 141, 0.30);
    }}
    .btn-play:hover {{
      background: linear-gradient(135deg, #1eb56c 0%, #10824c 100%);
      box-shadow: 0 12px 34px rgba(46, 229, 141, 0.44);
    }}
    .btn-crimson {{
      background: linear-gradient(135deg, var(--crimson) 0%, #a51621 100%);
      border-color: rgba(255, 126, 130, 0.55);
      color: #fff;
      box-shadow: 0 10px 26px rgba(225, 45, 57, 0.32);
    }}
    .btn-crimson:hover {{
      background: linear-gradient(135deg, var(--crimson-hi) 0%, var(--crimson) 100%);
    }}
    .btn-secondary {{
      background: rgba(255, 255, 255, 0.06);
      border-color: var(--border-hi);
      color: var(--text);
    }}
    .btn-secondary:hover {{ background: rgba(255, 255, 255, 0.13); }}

    .demo-status {{
      display: inline-flex;
      align-items: center;
      gap: 8px;
      padding: 7px 12px;
      border-radius: 10px;
      font-size: 0.80rem;
      background: rgba(15, 22, 34, 0.84);
      border: 1px solid var(--border);
      color: var(--muted);
    }}
    .demo-status .dot {{
      width: 8px;
      height: 8px;
      border-radius: 50%;
      background: var(--gold);
      flex-shrink: 0;
    }}
    .demo-status.live .dot {{ background: var(--emerald); box-shadow: 0 0 10px var(--emerald); }}
    .demo-status.live {{ color: #c7f9df; border-color: rgba(46, 229, 141, 0.36); }}

    .pwa-install-hint {{
      margin-top: 10px;
      display: none;
      align-items: center;
      flex-wrap: wrap;
      gap: 10px;
      padding: 9px 13px;
      border-radius: 12px;
      background: rgba(56, 217, 245, 0.09);
      border: 1px solid rgba(56, 217, 245, 0.32);
      color: #d6f4ff;
      font-size: 0.80rem;
    }}
    .pwa-install-hint.visible {{ display: flex; }}
    .pwa-install-hint strong {{ color: #fff; }}
    .pwa-install-hint .btn-mini {{
      padding: 5px 11px;
      border-radius: 999px;
      border: 1px solid rgba(46, 229, 141, 0.65);
      background: rgba(22, 152, 89, 0.85);
      color: #fff;
      font-size: 0.76rem;
      font-weight: 700;
      cursor: pointer;
    }}

    /* Hero Preview Frame */
    .hero-frame {{
      position: relative;
      border-radius: 18px;
      overflow: hidden;
      background: #05080d;
      border: 1px solid var(--border-hi);
      box-shadow: var(--shadow), 0 0 0 1px rgba(255, 255, 255, 0.04);
    }}
    .hero-frame::before {{
      content: "";
      display: block;
      height: 3px;
      background: linear-gradient(90deg, var(--crimson), var(--amber), var(--gold), var(--cyan));
    }}
    .hero-frame img, .hero-frame video {{
      display: block;
      width: 100%;
      height: auto;
      aspect-ratio: 16 / 9;
      object-fit: cover;
      background: #04060a;
    }}
    .hero-caption {{
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
      padding: 10px 14px;
      background: rgba(8, 12, 19, 0.94);
      border-top: 1px solid var(--border);
      font-size: 0.78rem;
      color: var(--muted);
    }}
    .hero-caption strong {{ color: var(--gold); letter-spacing: 0.04em; text-transform: uppercase; }}

    /* Two Launch Cards Strip */
    .launch-strip {{
      display: grid;
      grid-template-columns: repeat(2, 1fr);
      gap: 16px;
      margin: 26px 0 34px;
    }}
    .launch-card {{
      background: var(--glass);
      border: 1px solid var(--border);
      border-radius: 16px;
      padding: 18px 20px;
      backdrop-filter: blur(12px);
      -webkit-backdrop-filter: blur(12px);
      position: relative;
      overflow: hidden;
    }}
    .launch-card::after {{
      content: "";
      position: absolute;
      inset: 0 auto 0 0;
      width: 3px;
      background: var(--accent, var(--emerald));
    }}
    .launch-card h3 {{
      font-size: 1.04rem;
      font-weight: 800;
      color: #fff;
      margin-bottom: 5px;
    }}
    .launch-card p {{
      font-size: 0.84rem;
      color: var(--muted);
      margin-bottom: 10px;
    }}
    .launch-card .launch-meta {{
      font-size: 0.78rem;
      color: #c8d7eb;
    }}

    /* Sections */
    section {{ padding: 18px 0 34px; }}
    .sec-head {{
      display: flex;
      flex-wrap: wrap;
      align-items: flex-end;
      justify-content: space-between;
      gap: 10px;
      margin-bottom: 18px;
    }}
    .sec-kicker {{
      font-size: 0.74rem;
      font-weight: 700;
      text-transform: uppercase;
      letter-spacing: 0.09em;
      color: var(--gold);
      margin-bottom: 4px;
    }}
    h2 {{
      font-size: clamp(1.35rem, 2.2vw, 1.85rem);
      font-weight: 800;
      letter-spacing: -0.015em;
    }}
    .sec-sub {{ color: var(--muted); font-size: 0.88rem; }}

    /* Inline Motion Reels Grid */
    .reels-grid {{
      display: grid;
      grid-template-columns: repeat(2, 1fr);
      gap: 16px;
    }}
    .reel-card {{
      border-radius: 15px;
      overflow: hidden;
      background: var(--glass);
      border: 1px solid var(--border);
      display: flex;
      flex-direction: column;
      transition: transform 0.16s ease, border-color 0.18s ease, box-shadow 0.18s ease;
    }}
    .reel-card:hover {{
      transform: translateY(-2px);
      border-color: rgba(255, 107, 53, 0.55);
      box-shadow: 0 16px 36px rgba(0, 0, 0, 0.48);
    }}
    .reel-stage {{
      position: relative;
      width: 100%;
      aspect-ratio: 16 / 9;
      background: #05080d;
      overflow: hidden;
      cursor: pointer;
    }}
    .reel-stage video, .reel-stage img {{
      width: 100%;
      height: 100%;
      object-fit: cover;
      display: block;
    }}
    .reel-row {{
      display: flex;
      align-items: baseline;
      justify-content: space-between;
      gap: 10px;
    }}
    .reel-dl {{
      font-size: 0.74rem;
      font-weight: 700;
      color: var(--cyan);
      white-space: nowrap;
      flex-shrink: 0;
    }}

    /* Filter Bar */
    .filter-bar {{
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
      margin-bottom: 16px;
    }}
    .filter-pill {{
      padding: 7px 13px;
      border-radius: 999px;
      border: 1px solid var(--border);
      background: rgba(255, 255, 255, 0.04);
      color: var(--muted);
      font-size: 0.80rem;
      font-weight: 700;
      cursor: pointer;
      transition: background 0.16s ease, color 0.16s ease, border-color 0.16s ease;
    }}
    .filter-pill:hover {{ background: rgba(255, 255, 255, 0.10); color: #fff; }}
    .filter-pill.active {{
      background: rgba(225, 45, 57, 0.88);
      border-color: rgba(255, 130, 134, 0.65);
      color: #fff;
    }}

    /* Gallery Grid */
    .gallery-grid {{
      display: grid;
      grid-template-columns: repeat(3, 1fr);
      gap: 14px;
    }}
    .shot-card {{
      position: relative;
      border-radius: 14px;
      overflow: hidden;
      background: var(--glass);
      border: 1px solid var(--border);
      cursor: pointer;
      transition: transform 0.16s ease, border-color 0.18s ease, box-shadow 0.18s ease;
      text-align: left;
      color: inherit;
      padding: 0;
      display: flex;
      flex-direction: column;
    }}
    .shot-card:hover, .shot-card:focus-visible {{
      transform: translateY(-3px);
      border-color: rgba(56, 217, 245, 0.55);
      box-shadow: 0 14px 32px rgba(0, 0, 0, 0.45);
      outline: none;
    }}
    .shot-thumb {{
      position: relative;
      width: 100%;
      aspect-ratio: 16 / 9;
      background: #06090f;
      overflow: hidden;
    }}
    .shot-thumb img, .shot-thumb video {{
      width: 100%;
      height: 100%;
      object-fit: cover;
      display: block;
      transition: transform 0.28s ease;
    }}
    .shot-card:hover .shot-thumb img {{ transform: scale(1.04); }}
    .shot-num {{
      position: absolute;
      top: 10px;
      left: 10px;
      padding: 3px 9px;
      border-radius: 999px;
      font-size: 0.68rem;
      font-weight: 700;
      letter-spacing: 0.04em;
      background: rgba(7, 11, 17, 0.84);
      border: 1px solid rgba(255, 255, 255, 0.22);
      color: #fff;
      backdrop-filter: blur(6px);
    }}
    .shot-meta {{
      padding: 11px 13px 13px;
      display: flex;
      flex-direction: column;
      gap: 4px;
    }}
    .shot-title {{ font-size: 0.89rem; font-weight: 700; color: var(--text); }}
    .shot-desc {{ font-size: 0.77rem; color: var(--muted); }}

    .changelog-banner {{
      margin-top: 20px;
      padding: 16px 20px;
      border-radius: 14px;
      background: linear-gradient(135deg, rgba(245, 184, 61, 0.12) 0%, rgba(225, 45, 57, 0.10) 100%);
      border: 1px solid rgba(245, 184, 61, 0.34);
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 14px;
    }}
    .changelog-banner strong {{ color: #fff; font-size: 0.96rem; display: block; }}
    .changelog-banner span {{ color: var(--muted); font-size: 0.83rem; }}

    /* Gameplay Pillars */
    .pillars-grid {{
      display: grid;
      grid-template-columns: repeat(2, 1fr);
      gap: 16px;
    }}
    .glass-card {{
      background: var(--glass);
      border: 1px solid var(--border);
      border-radius: var(--radius);
      padding: 20px;
      backdrop-filter: blur(14px);
      -webkit-backdrop-filter: blur(14px);
      box-shadow: var(--shadow);
    }}
    .pillar-card {{ position: relative; overflow: hidden; }}
    .pillar-card::before {{
      content: "";
      position: absolute;
      inset: 0 0 auto 0;
      height: 3px;
      background: var(--accent, var(--crimson));
    }}
    .pillar-num {{
      font-size: 0.72rem;
      font-weight: 800;
      text-transform: uppercase;
      letter-spacing: 0.08em;
      color: var(--accent, var(--gold));
      margin-bottom: 6px;
    }}
    .pillar-card h3 {{ font-size: 1.08rem; font-weight: 800; margin-bottom: 6px; }}
    .pillar-sub {{ font-size: 0.83rem; color: var(--muted); margin-bottom: 12px; }}
    .pillar-list {{
      list-style: none;
      display: grid;
      gap: 8px;
      font-size: 0.83rem;
      color: #c8d5e8;
    }}
    .pillar-list li {{ padding-left: 14px; position: relative; }}
    .pillar-list li::before {{
      content: "▸";
      position: absolute;
      left: 0;
      color: var(--accent, var(--cyan));
    }}
    .pillar-list strong {{ color: #fff; }}

    /* Controls */
    .controls-grid {{
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 18px;
    }}
    .card-header {{
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
      margin-bottom: 14px;
      padding-bottom: 10px;
      border-bottom: 1px solid var(--border);
    }}
    .card-header h3 {{ font-size: 1.08rem; font-weight: 800; }}
    .tag {{
      font-size: 0.70rem;
      font-weight: 700;
      letter-spacing: 0.06em;
      text-transform: uppercase;
      padding: 4px 9px;
      border-radius: 999px;
      border: 1px solid var(--border-hi);
      color: var(--cyan);
      background: rgba(56, 217, 245, 0.10);
    }}
    .tag.gold {{ color: var(--gold); background: rgba(245, 184, 61, 0.10); border-color: rgba(245, 184, 61, 0.35); }}
    .ctrl-tabs {{
      display: inline-flex;
      background: rgba(255, 255, 255, 0.05);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 3px;
      margin-bottom: 14px;
      gap: 4px;
    }}
    .ctrl-tab {{
      background: transparent;
      border: none;
      color: var(--muted);
      padding: 6px 12px;
      border-radius: 7px;
      font-size: 0.80rem;
      font-weight: 700;
      cursor: pointer;
    }}
    .ctrl-tab.active {{ background: rgba(225, 45, 57, 0.85); color: #fff; }}
    .ctrl-list {{ list-style: none; display: grid; gap: 8px; }}
    .ctrl-item {{
      display: flex;
      align-items: flex-start;
      justify-content: space-between;
      gap: 12px;
      padding: 8px 10px;
      border-radius: 10px;
      background: rgba(255, 255, 255, 0.03);
      border: 1px solid rgba(255, 255, 255, 0.06);
      font-size: 0.84rem;
    }}
    .ctrl-key {{ font-weight: 700; color: #fff; white-space: nowrap; flex-shrink: 0; }}
    .ctrl-val {{ color: var(--muted); text-align: right; }}
    .pill-chip {{
      display: inline-block;
      padding: 2px 8px;
      border-radius: 999px;
      font-size: 0.74rem;
      font-weight: 700;
      border: 1px solid rgba(255, 255, 255, 0.22);
      background: rgba(255, 255, 255, 0.07);
      color: #fff;
    }}
    .pill-crimson {{ background: rgba(225, 45, 57, 0.30); border-color: rgba(255, 86, 94, 0.65); }}
    .pill-gold {{ background: rgba(245, 184, 61, 0.26); border-color: rgba(245, 184, 61, 0.65); }}
    .pill-cyan {{ background: rgba(56, 217, 245, 0.22); border-color: rgba(56, 217, 245, 0.60); }}
    .pill-emerald {{ background: rgba(46, 229, 141, 0.22); border-color: rgba(46, 229, 141, 0.60); }}

    footer {{
      border-top: 1px solid var(--border);
      padding: 24px 0 38px;
      margin-top: 12px;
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

    /* Modals */
    .modal-backdrop {{
      position: fixed;
      inset: 0;
      z-index: 90;
      background: rgba(4, 7, 12, 0.93);
      backdrop-filter: blur(14px);
      -webkit-backdrop-filter: blur(14px);
      display: none;
      align-items: center;
      justify-content: center;
      padding: max(16px, env(safe-area-inset-top)) max(16px, env(safe-area-inset-right)) max(16px, env(safe-area-inset-bottom)) max(16px, env(safe-area-inset-left));
    }}
    .modal-backdrop.open {{ display: flex; }}
    .lightbox-box {{
      width: 100%;
      max-width: 1080px;
      display: flex;
      flex-direction: column;
      gap: 12px;
      position: relative;
    }}
    .lightbox-bar {{
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
    }}
    .lightbox-count {{
      font-size: 0.82rem;
      font-weight: 700;
      color: var(--gold);
      letter-spacing: 0.06em;
    }}
    .icon-btn {{
      width: 40px;
      height: 40px;
      border-radius: 10px;
      border: 1px solid var(--border-hi);
      background: rgba(255, 255, 255, 0.08);
      color: #fff;
      font-size: 1.15rem;
      cursor: pointer;
      display: grid;
      place-items: center;
    }}
    .icon-btn:hover {{ background: rgba(255, 255, 255, 0.16); }}
    .lightbox-stage {{
      position: relative;
      border-radius: 14px;
      overflow: hidden;
      border: 1px solid var(--border-hi);
      background: #000;
    }}
    .lightbox-stage img, .lightbox-stage video {{
      display: block;
      width: 100%;
      max-height: 74vh;
      object-fit: contain;
      margin: 0 auto;
    }}
    .lb-nav {{
      position: absolute;
      top: 50%;
      transform: translateY(-50%);
      width: 44px;
      height: 44px;
      border-radius: 50%;
      border: 1px solid rgba(255, 255, 255, 0.28);
      background: rgba(8, 12, 19, 0.76);
      color: #fff;
      font-size: 1.25rem;
      cursor: pointer;
      display: grid;
      place-items: center;
      z-index: 3;
    }}
    .lb-nav:hover {{ background: rgba(225, 45, 57, 0.88); }}
    .lb-prev {{ left: 12px; }}
    .lb-next {{ right: 12px; }}
    .lightbox-cap {{
      background: var(--glass);
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 12px 15px;
    }}
    .lightbox-cap strong {{ display: block; font-size: 0.96rem; margin-bottom: 2px; }}
    .lightbox-cap span {{ font-size: 0.84rem; color: var(--muted); }}

    /* Browser Player Overlay */
    .player-shell {{
      width: 100%;
      height: 100%;
      display: flex;
      flex-direction: column;
      gap: 10px;
      max-width: 1380px;
    }}
    .player-header {{
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
      padding: 10px 14px;
      border-radius: 12px;
      background: var(--glass-strong);
      border: 1px solid var(--border-hi);
    }}
    .player-frame-wrap {{
      flex: 1;
      min-height: 64vh;
      border-radius: 14px;
      overflow: hidden;
      border: 1px solid var(--border-hi);
      background: #000;
      position: relative;
    }}
    .player-frame-wrap iframe {{
      width: 100%;
      height: 100%;
      min-height: 64vh;
      border: 0;
      display: block;
    }}
    .player-guide {{
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
      padding: 10px 12px;
      border-radius: 12px;
      background: var(--glass);
      border: 1px solid var(--border);
      font-size: 0.78rem;
      color: var(--muted);
    }}

    @media (max-width: 960px) {{
      .hero-grid {{ grid-template-columns: 1fr; }}
      .launch-strip {{ grid-template-columns: 1fr; }}
      .reels-grid {{ grid-template-columns: 1fr; }}
      .gallery-grid {{ grid-template-columns: repeat(2, 1fr); }}
      .pillars-grid {{ grid-template-columns: 1fr; }}
      .controls-grid {{ grid-template-columns: 1fr; }}
    }}
    @media (max-width: 600px) {{
      .nav-links a:not(.nav-gh):not(.nav-changelog) {{ display: none; }}
      .gallery-grid {{ grid-template-columns: 1fr; }}
      .cta-row .btn {{ width: 100%; }}
      .ctrl-item {{ flex-direction: column; gap: 4px; }}
      .ctrl-val {{ text-align: left; }}
    }}
  </style>
</head>
<body>
  <header class="topbar">
    <div class="wrap topbar-inner">
      <div class="brand">
        <div class="brand-badge">E9</div>
        <div>
          Portland Fire Station 9
          <span class="brand-sub">Southeast Portland • FMA 09</span>
        </div>
      </div>
      <nav class="nav-links" aria-label="Primary navigation">
        <a href="#showcase">Showcase</a>
        <a href="#features">Features</a>
        <a class="nav-changelog" href="changelog.html">Visual Changelog</a>
        <a href="#controls">Controls</a>
        <a class="nav-gh" href="{GITHUB_REPO_URL}" target="_blank" rel="noopener noreferrer">GitHub ↗</a>
      </nav>
    </div>
  </header>

  <main class="wrap">
    <!-- Hero Banner -->
    <section class="hero">
      <div class="hero-grid">
        <div>
          <div class="eyebrow"><span class="pulse-dot"></span> 1706 SE Cesar E Chavez Blvd • Portland, OR</div>
          <h1>Portland Fire Station 9</h1>
          <p class="hero-lead">
            Step onto the apparatus floor and respond across <strong>4 km × 4 km of real Southeast Portland</strong>.
            Read living smoke, go on-air in first-person SCBA, call live voice MAYDAYs, drive Engine 9 through rain-slicked
            intersections, and fight fire across over <strong>{html.escape(metrics.facade_count)} real neighborhood buildings</strong>.
          </p>
          <div class="cta-row">
            <a id="playBrowserBtn" class="btn btn-play" href="play/">
              <span>▶</span>
              <span id="playBrowserLabel">Play in Your Browser</span>
            </a>
            <a class="btn btn-crimson" href="#desktop-launch">
              <span></span>
              <span>Native macOS Desktop App</span>
            </a>
            <a class="btn btn-secondary" href="changelog.html">
              Visual Changelog
            </a>
          </div>
          <div id="demoStatusBadge" class="demo-status" role="status" aria-live="polite">
            <span class="dot"></span>
            <span id="demoStatusText">Checking browser play portal…</span>
          </div>
          <div id="pwaInstallHint" class="pwa-install-hint" role="note">
            <span id="pwaInstallText"><strong>Add to Home Screen:</strong> Tap <strong>Share ↑ → Add to Home Screen</strong> on iPhone or iPad for fullscreen browser play.</span>
            <button id="pwaInstallBtn" class="btn-mini" type="button" hidden>＋ Install App</button>
          </div>
        </div>

        <div class="hero-frame">
          {hero_media_html}
          <div class="hero-caption">
            <span><strong>Station 9 &amp; FMA 09</strong> • Open-World Firefighting Simulator</span>
            <span>Reading Smoke • 1P SCBA • Real SE Portland</span>
          </div>
        </div>
      </div>

      <!-- Strictly Two Ways to Play -->
      <div class="launch-strip" id="desktop-launch" aria-label="Ways to play">
        <div class="launch-card" style="--accent: var(--emerald);">
          <h3>1. Play in Your Browser (Instant)</h3>
          <p>Launch straight into Station 9 with no installation — automatically adapts graphics and controls for <strong>Desktop browsers, iPad, iPhone, and Fire TV / VegaOS</strong>.</p>
          <div class="launch-meta"><a href="play/"><strong>Open play/ ↗</strong></a> · Touch &amp; Bluetooth controllers supported</div>
        </div>
        <div class="launch-card" style="--accent: var(--crimson);">
          <h3>2. Native macOS Desktop App (Full Fidelity)</h3>
          <p>Double-click <strong>Station 9 Simulator.app</strong> (or <strong>Launch_Station9_Simulator.command</strong>) for full native <strong>Apple HDR/EDR</strong> fire lighting, <strong>60 FPS</strong> desktop fidelity, and live mic MAYDAY radio.</p>
          <div class="launch-meta">Drag <code>Station 9 Simulator.app</code> onto your Dock for one-click launch</div>
        </div>
      </div>
    </section>
{motion_section_html}

    <!-- Interactive Gameplay Gallery -->
    <section id="showcase">
      <div class="sec-head">
        <div>
          <div class="sec-kicker">In-Game Screenshots &amp; Clips</div>
          <h2>Gameplay Showcase</h2>
        </div>
        <p class="sec-sub">Filter by feature • Click any capture for fullscreen lightbox</p>
      </div>

      <div class="filter-bar" role="toolbar" aria-label="Filter gallery by feature">
        {"".join(filter_buttons_html)}
      </div>

      <div id="galleryGrid" class="gallery-grid"></div>

      <div class="changelog-banner">
        <div>
          <strong>Visual Changelog — See Every New Prop, Vehicle &amp; Facade</strong>
          <span>Browse categorized screenshots of fire upgrades, firefighter gear, Portland civic fleet additions, landmarks, and destruction physics.</span>
        </div>
        <a class="btn btn-secondary" href="changelog.html">Open Visual Changelog →</a>
      </div>
    </section>

    <!-- 4 Gameplay Pillars -->
    <section id="features">
      <div class="sec-head">
        <div>
          <div class="sec-kicker">Authentic Fireground Experience</div>
          <h2>What You Do on Shift</h2>
        </div>
        <p class="sec-sub">From first-due apparatus response and reading smoke to primary search and overhaul</p>
      </div>
      <div class="pillars-grid">
{chr(10).join(pillar_cards_html)}
      </div>
    </section>

    <!-- Controls -->
    <section id="controls">
      <div class="sec-head">
        <div>
          <div class="sec-kicker">Press [?] Anytime In-Game</div>
          <h2>Keyboard, Controller &amp; Touch Controls</h2>
        </div>
        <p class="sec-sub">Press <kbd>?</kbd> anytime in-game to open the interactive Keyboard &amp; Controller overlay</p>
      </div>

      <div class="controls-grid">
        <article class="glass-card">
          <div class="card-header">
            <h3>Keyboard &amp; Mouse</h3>
            <span class="tag gold">Press [?] In-Game</span>
          </div>
          <ul class="ctrl-list">
            <li class="ctrl-item">
              <span class="ctrl-key"><kbd>?</kbd></span>
              <span class="ctrl-val">Open interactive Keyboard &amp; Controller Controls Overlay</span>
            </li>
            <li class="ctrl-item">
              <span class="ctrl-key"><kbd>M</kbd> &amp; <kbd>Shift</kbd>+<kbd>M</kbd></span>
              <span class="ctrl-val">Live Mic MAYDAY (LUNAR) · Manual PASS Panic Alarm Strobe</span>
            </li>
            <li class="ctrl-item">
              <span class="ctrl-key">Hold <kbd>O</kbd> &amp; <kbd>V</kbd></span>
              <span class="ctrl-val">Go On-Air (1P SCBA Visor) · Wipe Visor Droplets / 1P–3P Camera</span>
            </li>
            <li class="ctrl-item">
              <span class="ctrl-key"><kbd>F4</kbd> &amp; <kbd>F3</kbd></span>
              <span class="ctrl-val">Chief 360° Reading Smoke Overlay · Tactical Minimap Radar</span>
            </li>
            <li class="ctrl-item">
              <span class="ctrl-key"><kbd>W</kbd><kbd>A</kbd><kbd>S</kbd><kbd>D</kbd> + <kbd>Shift</kbd> + <kbd>C</kbd></span>
              <span class="ctrl-val">Move, Sprint, Smoke-Layer Crouch · <kbd>Space</kbd> Jump</span>
            </li>
            <li class="ctrl-item">
              <span class="ctrl-key"><kbd>T</kbd> · <kbd>Z</kbd> · <kbd>B</kbd></span>
              <span class="ctrl-val">FLIR K65 Thermal Camera · ALTAIR 4XR Gas Detector · Turnouts</span>
            </li>
            <li class="ctrl-item">
              <span class="ctrl-key"><kbd>F</kbd> · <kbd>P</kbd> · <kbd>L</kbd> · <kbd>H</kbd> · <kbd>K</kbd></span>
              <span class="ctrl-val">Drive Engine 9 · 3D Pump Panel · Strobes · Siren · Headlights</span>
            </li>
            <li class="ctrl-item">
              <span class="ctrl-key"><kbd>E</kbd> · <kbd>N</kbd> · <kbd>`</kbd></span>
              <span class="ctrl-val">Interact (Hose, Doors, Ladders, Victims) · 911 Dispatch · Command Wheel</span>
            </li>
          </ul>
        </article>

        <article class="glass-card">
          <div class="card-header">
            <h3>Controller &amp; Touch Play</h3>
            <span class="tag">Xbox • DualSense • Touch</span>
          </div>

          <div class="ctrl-tabs" role="tablist" aria-label="Controller and touch tabs">
            <button class="ctrl-tab active" type="button" data-mobile-tab="gamepad" role="tab" aria-selected="true">Controller</button>
            <button class="ctrl-tab" type="button" data-mobile-tab="onfoot" role="tab" aria-selected="false">Touch On-Foot</button>
            <button class="ctrl-tab" type="button" data-mobile-tab="driving" role="tab" aria-selected="false">Touch Driving</button>
          </div>

          <ul id="mobileTabGamepad" class="ctrl-list">
            <li class="ctrl-item">
              <span class="ctrl-key"><span class="pill-chip pill-crimson">Hold LB / L1</span></span>
              <span class="ctrl-val">Radial Action &amp; Gear Wheel (SCBA, MAYDAY, Tools, Lights)</span>
            </li>
            <li class="ctrl-item">
              <span class="ctrl-key"><span class="pill-chip pill-cyan">LS / RS / R3</span></span>
              <span class="ctrl-val">Move, Look &amp; toggle 1P–3P Camera · <kbd>B</kbd>/<kbd>○</kbd> Crouch</span>
            </li>
            <li class="ctrl-item">
              <span class="ctrl-key"><span class="pill-chip pill-gold">Y / △</span> &amp; <span class="pill-chip">RT / LT</span></span>
              <span class="ctrl-val">Board / Drive Engine 9 · Throttle &amp; Brake (or Use Tool / Aim)</span>
            </li>
            <li class="ctrl-item">
              <span class="ctrl-key"><span class="pill-chip pill-emerald">D-Pad</span></span>
              <span class="ctrl-val">Up: Thermal/Strobes · Down: 911 CAD · Left: Orders · Right: Pump Panel</span>
            </li>
            <li class="ctrl-item">
              <span class="ctrl-key"><span class="pill-chip">RB / R1</span> &amp; <span class="pill-chip">X / □</span></span>
              <span class="ctrl-val">Toggle SCBA Air / Siren · Context Interact &amp; Bay Door</span>
            </li>
          </ul>

          <ul id="mobileTabOnfoot" class="ctrl-list" hidden>
            <li class="ctrl-item">
              <span class="ctrl-key"><span class="pill-chip pill-cyan">Left Thumbstick</span></span>
              <span class="ctrl-val">Dynamic movement stick • Push forward past 85% to Sprint</span>
            </li>
            <li class="ctrl-item">
              <span class="ctrl-key"><span class="pill-chip">Right Drag Look</span></span>
              <span class="ctrl-val">Smooth look &amp; direct touch on Engine 9's 3D pump panel</span>
            </li>
            <li class="ctrl-item">
              <span class="ctrl-key"><span class="pill-chip pill-crimson">USE / SPRAY</span></span>
              <span class="ctrl-val">Swing tools, cut roof vents, or flow your attack hoseline</span>
            </li>
            <li class="ctrl-item">
              <span class="ctrl-key"><span class="pill-chip pill-gold">ACT</span> &amp; <span class="pill-chip pill-emerald">ON AIR</span></span>
              <span class="ctrl-val">Open doors, rescue victims, stage PPV fans &amp; wipe SCBA visor</span>
            </li>
          </ul>

          <ul id="mobileTabDriving" class="ctrl-list" hidden>
            <li class="ctrl-item">
              <span class="ctrl-key"><span class="pill-chip pill-cyan">◄ STEER ►</span></span>
              <span class="ctrl-val">Smooth analog steering slider or tilt steering</span>
            </li>
            <li class="ctrl-item">
              <span class="ctrl-key"><span class="pill-chip pill-emerald">GAS</span> &amp; <span class="pill-chip pill-crimson">BRAKE</span></span>
              <span class="ctrl-val">Responsive throttle, air brakes &amp; reverse camera</span>
            </li>
            <li class="ctrl-item">
              <span class="ctrl-key"><span class="pill-chip pill-crimson">SIREN</span> &amp; <span class="pill-chip pill-cyan">STROBES</span></span>
              <span class="ctrl-val">Code-3 emergency lighting, siren tones &amp; intersection priority</span>
            </li>
            <li class="ctrl-item">
              <span class="ctrl-key"><span class="pill-chip pill-gold">BAY DOOR</span> &amp; <span class="pill-chip">EXIT</span></span>
              <span class="ctrl-val">Open Station 9 Bay 1 roll-up door or dismount on scene</span>
            </li>
          </ul>
        </article>
      </div>
    </section>
  </main>

  <footer>
    <div class="wrap foot-inner">
      <div>Portland Fire Station 9 &amp; FMA 09 (Updated {generated_date})</div>
      <div>
        <a href="play/">Play in Browser</a> ·
        <a href="changelog.html">Visual Changelog</a> ·
        <a href="{html.escape(splat_href, quote=True)}">iPhone Gaussian Splatting Guide</a> ·
        <a href="AGENT_ARCHITECTURE.md">Developer &amp; Agent Reference</a>
      </div>
    </div>
  </footer>

  <!-- Lightbox Modal -->
  <div id="lightboxModal" class="modal-backdrop" role="dialog" aria-modal="true" aria-label="Media lightbox viewer">
    <div class="lightbox-box">
      <div class="lightbox-bar">
        <span id="lbCounter" class="lightbox-count">1 / 1</span>
        <button id="lbClose" class="icon-btn" type="button" aria-label="Close lightbox">✕</button>
      </div>
      <div class="lightbox-stage">
        <button id="lbPrev" class="lb-nav lb-prev" type="button" aria-label="Previous capture">‹</button>
        <img id="lbImg" src="" alt="" hidden />
        <video id="lbVideo" controls autoplay loop muted playsinline hidden></video>
        <button id="lbNext" class="lb-nav lb-next" type="button" aria-label="Next capture">›</button>
      </div>
      <div class="lightbox-cap">
        <strong id="lbTitle"></strong>
        <span id="lbDesc"></span>
      </div>
    </div>
  </div>

  <!-- Browser Player Modal -->
  <div id="playerModal" class="modal-backdrop" role="dialog" aria-modal="true" aria-label="Station 9 Browser Simulator">
    <div class="player-shell">
      <div class="player-header">
        <div>
          <strong>Portland Fire Station 9</strong>
          <span style="color: var(--muted); font-size: 0.80rem; margin-left: 8px;">Instant Browser Play</span>
        </div>
        <div style="display:flex; gap:8px; align-items:center;">
          <button id="playerFsBtn" class="btn btn-secondary" style="padding:7px 12px; font-size:0.80rem;" type="button">⛶ Fullscreen</button>
          <a href="play/" target="_blank" rel="noopener noreferrer" class="btn btn-secondary" style="padding:7px 12px; font-size:0.80rem;">Open Full Tab ↗</a>
          <button id="playerCloseBtn" class="icon-btn" type="button" aria-label="Close simulator">✕</button>
        </div>
      </div>
      <div id="playerFrameWrap" class="player-frame-wrap">
        <iframe id="playerIframe" title="Portland Fire Station 9 Browser Simulator" allow="fullscreen; autoplay; gamepad"></iframe>
      </div>
      <div class="player-guide">
        <span><strong style="color:#fff;">[?]:</strong> Controls Overlay</span>
        <span>•</span>
        <span><strong style="color:#fff;">WASD / Stick:</strong> Move</span>
        <span>•</span>
        <span><strong style="color:var(--crimson-hi);">[M]:</strong> MAYDAY</span>
        <span>•</span>
        <span><strong style="color:var(--gold);">[F4]:</strong> Reading Smoke</span>
        <span>•</span>
        <span><strong style="color:var(--cyan);">[F]:</strong> Drive Engine 9</span>
      </div>
    </div>
  </div>

  <script>
    (function () {{
      const GALLERY = {_safe_json_for_script(gallery_payload)};
      const MOTION_LIGHTBOX_MAP = {_safe_json_for_script(motion_gallery_indices)};

      const galleryEl = document.getElementById("galleryGrid");
      let activeChapter = "all";
      let filtered = GALLERY.slice();

      function escHtml(s) {{
        return String(s == null ? "" : s)
          .replace(/&/g, "&amp;")
          .replace(/</g, "&lt;")
          .replace(/>/g, "&gt;")
          .replace(/"/g, "&quot;");
      }}

      function renderGallery() {{
        galleryEl.innerHTML = "";
        filtered = activeChapter === "all"
          ? GALLERY.slice()
          : GALLERY.filter((g) => g.chapter === activeChapter);

        filtered.forEach((item) => {{
          const card = document.createElement("button");
          card.type = "button";
          card.className = "shot-card";
          card.setAttribute("aria-label", "Inspect " + item.title);

          let mediaHtml = "";
          if (item.mp4) {{
            const pAttr = item.poster ? ` poster="${{escHtml(item.poster)}}"` : "";
            mediaHtml = `<video autoplay loop muted playsinline preload="metadata"${{pAttr}}><source src="${{escHtml(item.mp4)}}" type="video/mp4" /></video>`;
          }} else {{
            mediaHtml = `<img src="${{escHtml(item.src)}}" alt="${{escHtml(item.title)}}" loading="lazy" decoding="async" />`;
          }}

          card.innerHTML = `
            <div class="shot-thumb">
              ${{mediaHtml}}
              <span class="shot-num" style="border-color:${{escHtml(item.accent)}};">${{escHtml(item.chapterLabel)}}</span>
            </div>
            <div class="shot-meta">
              <div class="shot-title">${{escHtml(item.title)}}</div>
              <div class="shot-desc">${{escHtml(item.desc)}}</div>
            </div>
          `;
          card.addEventListener("click", () => openLightbox(GALLERY.indexOf(item)));
          galleryEl.appendChild(card);
        }});
      }}
      renderGallery();

      document.querySelectorAll(".filter-pill").forEach((btn) => {{
        btn.addEventListener("click", () => {{
          activeChapter = btn.getAttribute("data-chapter") || "all";
          document.querySelectorAll(".filter-pill").forEach((b) => {{
            const on = b === btn;
            b.classList.toggle("active", on);
            b.setAttribute("aria-pressed", on ? "true" : "false");
          }});
          renderGallery();
        }});
      }});

      // Lightbox
      const lbModal = document.getElementById("lightboxModal");
      const lbImg = document.getElementById("lbImg");
      const lbVideo = document.getElementById("lbVideo");
      const lbTitle = document.getElementById("lbTitle");
      const lbDesc = document.getElementById("lbDesc");
      const lbCounter = document.getElementById("lbCounter");
      let currentIdx = 0;
      let touchStartX = null;

      function showShot(idx) {{
        if (!GALLERY.length) return;
        currentIdx = (idx + GALLERY.length) % GALLERY.length;
        const s = GALLERY[currentIdx];
        if (s.mp4) {{
          lbImg.hidden = true;
          lbImg.src = "";
          lbVideo.hidden = false;
          if (s.poster) lbVideo.poster = s.poster;
          else lbVideo.removeAttribute("poster");
          lbVideo.src = s.mp4;
          lbVideo.play().catch(() => {{}});
        }} else {{
          lbVideo.pause();
          lbVideo.hidden = true;
          lbVideo.removeAttribute("src");
          lbImg.hidden = false;
          lbImg.src = s.src;
          lbImg.alt = s.title;
        }}
        lbTitle.textContent = s.title;
        lbDesc.textContent = s.desc;
        lbCounter.textContent = `${{currentIdx + 1}} / ${{GALLERY.length}}`;
      }}

      function openLightbox(idx) {{
        showShot(idx);
        lbModal.classList.add("open");
        document.body.style.overflow = "hidden";
      }}

      function closeLightbox() {{
        lbModal.classList.remove("open");
        lbVideo.pause();
        document.body.style.overflow = "";
      }}

      document.querySelectorAll(".reel-card .reel-stage").forEach((stage) => {{
        const card = stage.closest(".reel-card");
        const mIdx = Number(card ? card.getAttribute("data-motion-idx") : 0);
        const openFn = () => openLightbox(MOTION_LIGHTBOX_MAP[mIdx] || 0);
        stage.addEventListener("click", openFn);
        stage.addEventListener("keydown", (e) => {{
          if (e.key === "Enter" || e.key === " ") {{ e.preventDefault(); openFn(); }}
        }});
      }});

      document.getElementById("lbClose").addEventListener("click", closeLightbox);
      document.getElementById("lbPrev").addEventListener("click", () => showShot(currentIdx - 1));
      document.getElementById("lbNext").addEventListener("click", () => showShot(currentIdx + 1));
      lbModal.addEventListener("click", (e) => {{ if (e.target === lbModal) closeLightbox(); }});
      lbModal.addEventListener("touchstart", (e) => {{
        if (e.touches.length === 1) touchStartX = e.touches[0].clientX;
      }}, {{ passive: true }});
      lbModal.addEventListener("touchend", (e) => {{
        if (touchStartX === null || e.changedTouches.length !== 1) return;
        const dx = e.changedTouches[0].clientX - touchStartX;
        touchStartX = null;
        if (Math.abs(dx) > 45) showShot(currentIdx + (dx < 0 ? 1 : -1));
      }}, {{ passive: true }});

      // Controls tabs
      document.querySelectorAll("[data-mobile-tab]").forEach((btn) => {{
        btn.addEventListener("click", () => {{
          const target = btn.getAttribute("data-mobile-tab");
          document.querySelectorAll("[data-mobile-tab]").forEach((b) => {{
            const on = b === btn;
            b.classList.toggle("active", on);
            b.setAttribute("aria-selected", on ? "true" : "false");
          }});
          document.getElementById("mobileTabGamepad").hidden = target !== "gamepad";
          document.getElementById("mobileTabOnfoot").hidden = target !== "onfoot";
          document.getElementById("mobileTabDriving").hidden = target !== "driving";
        }});
      }});

      // Service Worker & PWA Install Hint
      if ("serviceWorker" in navigator && location.protocol.startsWith("http")) {{
        window.addEventListener("load", () => {{
          navigator.serviceWorker.register("./sw.js").catch(() => {{}});
        }});
      }}
      const pwaHint = document.getElementById("pwaInstallHint");
      const pwaInstallBtn = document.getElementById("pwaInstallBtn");
      const isIOS = /iPhone|iPad|iPod/i.test(navigator.userAgent);
      const isMobile = /Mobi|Android|iPhone|iPad|iPod/i.test(navigator.userAgent);
      const isStandalone = window.matchMedia("(display-mode: standalone)").matches || window.navigator.standalone === true;
      let deferredPrompt = null;
      if (isIOS && !isStandalone && pwaHint) pwaHint.classList.add("visible");
      window.addEventListener("beforeinstallprompt", (e) => {{
        e.preventDefault();
        deferredPrompt = e;
        if (pwaHint && pwaInstallBtn) {{
          pwaInstallBtn.hidden = false;
          pwaHint.classList.add("visible");
        }}
      }});
      if (pwaInstallBtn) {{
        pwaInstallBtn.addEventListener("click", async () => {{
          if (!deferredPrompt) return;
          deferredPrompt.prompt();
          try {{ await deferredPrompt.userChoice; }} catch (_e) {{}}
          deferredPrompt = null;
          pwaHint.classList.remove("visible");
        }});
      }}

      // Browser Play Portal Probe & Modal Launch on Desktop
      const playBtn = document.getElementById("playBrowserBtn");
      const playLabel = document.getElementById("playBrowserLabel");
      const statusBadge = document.getElementById("demoStatusBadge");
      const statusText = document.getElementById("demoStatusText");
      const playerModal = document.getElementById("playerModal");
      const playerIframe = document.getElementById("playerIframe");
      const playerFrameWrap = document.getElementById("playerFrameWrap");
      let playLive = false;

      async function probePlay() {{
        try {{
          const r = await fetch("play/index.html", {{ method: "HEAD", cache: "no-store" }});
          playLive = r.ok;
        }} catch (_e) {{
          playLive = false;
        }}
        if (playLive) {{
          statusBadge.classList.add("live");
          playLabel.textContent = "Play in Your Browser • Live";
          statusText.textContent = "Ready in your browser — auto-adapts for Desktop, iPad, iPhone & Fire TV.";
        }} else {{
          statusText.textContent = "Open play/ directly to launch the adaptive browser version.";
        }}
      }}
      probePlay();

      playBtn.addEventListener("click", (e) => {{
        if (isMobile || !playLive) return;
        e.preventDefault();
        playerIframe.src = "play/index.html";
        playerModal.classList.add("open");
        document.body.style.overflow = "hidden";
      }});

      function closePlayer() {{
        playerModal.classList.remove("open");
        playerIframe.src = "about:blank";
        document.body.style.overflow = "";
        if (document.fullscreenElement && document.exitFullscreen) {{
          document.exitFullscreen().catch(() => {{}});
        }}
      }}
      document.getElementById("playerFsBtn").addEventListener("click", async () => {{
        try {{
          if (playerFrameWrap.requestFullscreen) await playerFrameWrap.requestFullscreen();
          else if (playerFrameWrap.webkitRequestFullscreen) playerFrameWrap.webkitRequestFullscreen();
        }} catch (_e) {{}}
      }});
      document.getElementById("playerCloseBtn").addEventListener("click", closePlayer);
      playerModal.addEventListener("click", (e) => {{ if (e.target === playerModal) closePlayer(); }});

      document.addEventListener("keydown", (e) => {{
        if (lbModal.classList.contains("open")) {{
          if (e.key === "Escape") closeLightbox();
          else if (e.key === "ArrowLeft") showShot(currentIdx - 1);
          else if (e.key === "ArrowRight") showShot(currentIdx + 1);
        }} else if (playerModal.classList.contains("open") && e.key === "Escape") {{
          closePlayer();
        }}
      }});
    }})();
  </script>
</body>
</html>
'''


# ---------------------------------------------------------------------------
# Link, Markdown, HTML5 & Pure-Player-Copy Validators
# ---------------------------------------------------------------------------

VOID_HTML_TAGS = {
    "area", "base", "br", "col", "embed", "hr", "img", "input",
    "link", "meta", "param", "source", "track", "wbr",
}

# Sibling outputs produced by `scripts/generate_visual_changelog.py`
SIBLING_CHANGELOG_TARGETS = {"CHANGELOG.md", "changelog.html"}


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


def extract_markdown_relative_links(md_text: str) -> List[Tuple[str, str]]:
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


def extract_html_relative_links(html_text: str) -> Tuple[List[Tuple[str, str]], List[str]]:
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

    gm = re.search(r"const GALLERY = (\[[\s\S]*?\]);\s*const MOTION_LIGHTBOX_MAP", html_text)
    if gm:
        raw_json = gm.group(1).replace("<\\/", "</")
        try:
            items = json.loads(raw_json)
            for item in items:
                if not isinstance(item, dict):
                    continue
                for field in ("src", "mp4", "gif", "poster"):
                    val = item.get(field)
                    if isinstance(val, str) and not _is_external_or_virtual(val):
                        rel_links.append((f"js.GALLERY.{field}", val))
        except json.JSONDecodeError as exc:
            struct_errors.append(f"Invalid embedded GALLERY JSON: {exc}")
    else:
        struct_errors.append("Missing embedded GALLERY JSON payload")

    return rel_links, struct_errors


def _resolve_link_path(
    url: str,
    base_dir: Path,
    canonical_media_prefix: str,
    actual_media_dir: Path,
) -> Path:
    clean = unquote(url.split("#", 1)[0].split("?", 1)[0]).strip()
    if clean.startswith("./"):
        clean = clean[2:]
    norm_prefix = canonical_media_prefix.strip("/") + "/"
    if clean.startswith(norm_prefix):
        sub = clean[len(norm_prefix) :]
        return actual_media_dir / sub
    return (base_dir / clean).resolve()


def _path_exists_valid(target: Path) -> bool:
    if target.is_file():
        return target.stat().st_size > 0
    if target.is_dir():
        return (target / "index.html").is_file() or any(target.iterdir())
    return False


def _strip_urls_for_prose_audit(md_text: str) -> str:
    """Remove link URLs/src attributes so file paths like docs/media/v15_truelife/ aren't flagged as prose."""
    cleaned = re.sub(r"\((?:https?://|docs/|media/)[^)]+\)", "()", md_text)
    cleaned = re.sub(r"""(?:src|href|poster)=["'][^"']+["']""", "", cleaned, flags=re.IGNORECASE)
    return cleaned


def validate_markdown(md_text: str) -> List[str]:
    errs: List[str] = []
    if md_text.count("```") % 2 != 0:
        errs.append("Unbalanced fenced code block (```) in README.md")
    if md_text.count("<table>") != md_text.count("</table>"):
        errs.append("Unbalanced <table> tags in README.md")
    if not md_text.startswith("# "):
        errs.append("README.md does not begin with top-level H1 heading")

    prose = _strip_urls_for_prose_audit(md_text)
    for pattern, reason in FORBIDDEN_README_TERMS:
        m = re.search(pattern, prose)
        if m:
            errs.append(f"Player-facing README purity violation ({reason}): matched {m.group(0)!r}")
    return errs


def verify_all_outputs(
    md_text: str,
    html_text: str,
    bundle: MediaBundle,
    readme_base_dir: Path,
    html_base_dir: Path,
    strict_sibling_docs: bool = False,
) -> Tuple[int, int, List[str], List[str]]:
    errors: List[str] = []
    warnings: List[str] = []
    errors.extend(validate_markdown(md_text))

    md_links = extract_markdown_relative_links(md_text)
    seen_md: set[Tuple[str, str]] = set()
    md_checked = 0
    for ctx, url in md_links:
        key = (ctx, url)
        if key in seen_md:
            continue
        seen_md.add(key)
        md_checked += 1
        target = _resolve_link_path(url, readme_base_dir, bundle.readme_prefix, bundle.media_dir)
        if not _path_exists_valid(target):
            if not strict_sibling_docs and Path(url).name in SIBLING_CHANGELOG_TARGETS:
                warnings.append(f"[NOTE] Sibling changelog output not yet generated ({url}) — run scripts/generate_visual_changelog.py")
            else:
                errors.append(f"[README broken link] ({ctx}) {url} -> {target}")

    html_links, html_struct_errs = extract_html_relative_links(html_text)
    errors.extend(f"[HTML structure] {e}" for e in html_struct_errs)
    seen_html: set[Tuple[str, str]] = set()
    html_checked = 0
    for ctx, url in html_links:
        key = (ctx, url)
        if key in seen_html:
            continue
        seen_html.add(key)
        html_checked += 1
        target = _resolve_link_path(url, html_base_dir, bundle.html_prefix, bundle.media_dir)
        if not _path_exists_valid(target):
            if not strict_sibling_docs and Path(url).name in SIBLING_CHANGELOG_TARGETS:
                warnings.append(f"[NOTE] Sibling changelog output not yet generated ({url}) — run scripts/generate_visual_changelog.py")
            else:
                errors.append(f"[docs/index.html broken link] ({ctx}) {url} -> {target}")

    return md_checked, html_checked, errors, warnings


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
            "Player-facing README.md & docs/index.html showcase generator for Portland Fire Station 9. "
            "Scans showcase media in docs/media/v15_truelife/ and produces pure gameplay copy with "
            "strictly two launch options (Play in Browser + Native macOS Desktop App) and a prominent Visual Changelog link."
        )
    )
    ap.add_argument(
        "--media-dir",
        default=str(DEFAULT_MEDIA_DIR),
        help="Directory containing packed showcase JPEGs, GIFs, MP4s & optional manifest.json (default: docs/media/v15_truelife).",
    )
    ap.add_argument(
        "--repo-root",
        default=str(REPO_ROOT),
        help="Repository root directory (default: auto-detected).",
    )
    ap.add_argument(
        "--readme-out",
        default=None,
        help="Destination path for README.md (default: <repo-root>/README.md).",
    )
    ap.add_argument(
        "--html-out",
        default=None,
        help="Destination path for docs/index.html (default: <repo-root>/docs/index.html).",
    )
    ap.add_argument(
        "--readme-media-prefix",
        default="docs/media/v15_truelife",
        help="Relative media path prefix emitted inside README.md (default: docs/media/v15_truelife).",
    )
    ap.add_argument(
        "--html-media-prefix",
        default="media/v15_truelife",
        help="Relative media path prefix emitted inside docs/index.html (default: media/v15_truelife).",
    )
    ap.add_argument("--metrics-json", default=None, help="Optional JSON file for world-scale counts (facade_count, etc.).")
    ap.add_argument("--fps-range", default=None, help="Optional override (retained for CLI compatibility).")
    ap.add_argument("--vram-gb", default=None, help="Optional override (retained for CLI compatibility).")
    ap.add_argument("--boot-sec", default=None, help="Optional override (retained for CLI compatibility).")
    ap.add_argument("--facade-count", default=None, help="Override Portland facade count string (default: '1,000+').")
    ap.add_argument("--atlas-count", default=None, help="Optional override (retained for CLI compatibility).")
    ap.add_argument("--foliage-count", default=None, help="Override PNW foliage count string.")
    ap.add_argument("--parking-lots", default=None, help="Override parking lot count string.")
    ap.add_argument("--dumpsters", default=None, help="Override dumpster count string.")
    ap.add_argument("--storefronts", default=None, help="Override storefront count string.")
    ap.add_argument("--micro-lots", default=None, help="Override micro-landscaped lot count string.")
    ap.add_argument(
        "--splat-guide",
        default=None,
        help="Override relative path to Gaussian Splatting guide (default: docs/IPHONE_GAUSSIAN_SPLAT_HOWTO.md).",
    )
    ap.add_argument(
        "--no-legacy-archive",
        action="store_true",
        help="Retained for CLI compatibility (legacy versioned archives are omitted by default).",
    )
    ap.add_argument(
        "--allow-empty-media",
        action="store_true",
        help="Allow writing outputs even if --media-dir contains zero media assets.",
    )
    ap.add_argument(
        "--strict-sibling-docs",
        action="store_true",
        help="Fail --verify-links if sibling CHANGELOG.md / docs/changelog.html do not exist on disk yet.",
    )
    ap.add_argument(
        "--dry-run",
        action="store_true",
        help="Generate and validate in memory without modifying README.md or docs/index.html.",
    )
    ap.add_argument(
        "--dump-preview-dir",
        default=None,
        help="Optional scratch directory to write preview README.md & docs/index.html when using --dry-run.",
    )
    ap.add_argument(
        "--verify-links",
        action="store_true",
        help="Verify every relative image, GIF, MP4, HTML, and doc link in README.md and docs/index.html (+ purity & HTML5 AST audit).",
    )
    return ap.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)

    repo_root = Path(args.repo_root).resolve()
    media_dir = Path(args.media_dir)
    if not media_dir.is_absolute():
        media_dir = (repo_root / media_dir).resolve()
    else:
        media_dir = media_dir.resolve()

    readme_out = Path(args.readme_out).resolve() if args.readme_out else (repo_root / "README.md")
    html_out = Path(args.html_out).resolve() if args.html_out else (repo_root / "docs" / "index.html")

    if not media_dir.exists() or not media_dir.is_dir():
        if not args.dry_run and not args.allow_empty_media:
            print(
                f"[ERROR] Media directory does not exist: {media_dir}\n"
                "Pack showcase media first, or run with --dry-run / --allow-empty-media.",
                file=sys.stderr,
            )
            return 1

    try:
        metrics = load_metrics(args)
    except (OSError, ValueError) as exc:
        print(f"[ERROR] Failed to load metrics: {exc}", file=sys.stderr)
        return 1

    bundle = discover_v15_media(media_dir, args.readme_media_prefix, args.html_media_prefix)
    total_assets = len(bundle.stills) + len(bundle.motions) + (1 if bundle.tour_asset else 0)
    if total_assets == 0 and not args.dry_run and not args.allow_empty_media:
        print(f"[ERROR] No showcase JPEGs, GIFs, or MP4s found in {media_dir}.", file=sys.stderr)
        return 1

    splat_guide_rel = resolve_splat_guide_rel(repo_root, args.splat_guide)
    md_text = render_readme_md(
        bundle=bundle,
        metrics=metrics,
        repo_root=repo_root,
        splat_guide_rel=splat_guide_rel,
    )
    html_text = render_docs_index_html(
        bundle=bundle,
        metrics=metrics,
        repo_root=repo_root,
        splat_guide_rel=splat_guide_rel,
    )

    mode_label = "DRY-RUN" if args.dry_run else "WRITE"
    print(f"=== Station 9 Player Showcase README & Docs Generator [{mode_label}] ===")
    print(f"Media source  : {media_dir} ({'found' if media_dir.is_dir() else 'not created yet'}, manifest={'yes' if bundle.manifest_loaded else 'no'})")
    print(
        f"Discovered    : {len(bundle.stills)} stills, {len(bundle.motions)} motion reels "
        f"({sum(1 for m in bundle.motions if m.gif_file)} GIF, {sum(1 for m in bundle.motions if m.mp4_file)} MP4), "
        f"tour={'yes' if bundle.tour_asset else 'no'} | total={format_size(bundle.total_bytes)}"
    )
    print(f"Hero visual   : {bundle.hero_asset.primary_file if bundle.hero_asset else '(none yet)'}")
    print(f"Splat guide   : {splat_guide_rel}")
    for chap in CHAPTERS:
        cnt = len(bundle.by_chapter.get(chap.key, []))
        print(f"  Chapter {chap.number} ({chap.short_label:<22}): {cnt} asset(s)")
    if total_assets == 0:
        print("[NOTE] No final captures packed yet — rendered clean player-facing showcase scaffolding.")

    # Always run pure-player-copy & structural Markdown audit even without --verify-links
    purity_errs = validate_markdown(md_text)
    if purity_errs:
        for err in purity_errs:
            print(f"  [FAIL] {err}", file=sys.stderr)
        return 2

    if args.verify_links:
        md_checked, html_checked, errors, warnings = verify_all_outputs(
            md_text=md_text,
            html_text=html_text,
            bundle=bundle,
            readme_base_dir=repo_root,
            html_base_dir=repo_root / "docs",
            strict_sibling_docs=args.strict_sibling_docs,
        )
        for w in warnings:
            print(f"  {w}")
        print(
            f"[VERIFY] Checked {md_checked} README.md links & {html_checked} docs/index.html links "
            "(+ pure-player-copy, Markdown & HTML5 AST structural audit)"
        )
        if errors:
            for err in errors:
                print(f"  [FAIL] {err}", file=sys.stderr)
            print(f"[ERROR] Verification failed with {len(errors)} error(s).", file=sys.stderr)
            return 2
        print("[VERIFY] PASS — 100% pure gameplay copy, valid Markdown/HTML5, and 0 broken relative links!")

    if args.dry_run:
        print(
            f"[DRY-RUN] Preview sizes: README.md={len(md_text):,} bytes ({md_text.count(chr(10))} lines), "
            f"docs/index.html={len(html_text):,} bytes ({html_text.count(chr(10))} lines)"
        )
        if args.dump_preview_dir:
            pdir = Path(args.dump_preview_dir).resolve()
            atomic_write_text(pdir / "README.md", md_text)
            atomic_write_text(pdir / "docs" / "index.html", html_text)
            print(f"[DRY-RUN] Wrote preview copies into {pdir}")
        print("[DRY-RUN] No repository files were modified.")
        return 0

    atomic_write_text(readme_out, md_text)
    atomic_write_text(html_out, html_text)
    print(f"[WROTE] {readme_out} ({len(md_text):,} bytes)")
    print(f"[WROTE] {html_out} ({len(html_text):,} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
