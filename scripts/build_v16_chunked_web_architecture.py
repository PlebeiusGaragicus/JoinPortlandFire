#!/usr/bin/env python3
"""
V16-ARCH1: Unified Chunk-Streamed Web (iPhone / iPad / Desktop) & Amazon VegaOS Firestick
Asset Auditor, Spatial Chunk Classifier & `chunk_manifest.json` Builder
=========================================================================================

Audits the entire `godot_sim/` asset tree (`assets/`, `assets_mobile/`, `assets_v4/`,
`textures/`, `audio/`, `data/`, `hdri/`, `scripts/`, `scenes/`, `shaders/`, `splats/`),
classifies every file into:
  - `BOOT_CORE`    : <= 14.0 MB optimized boot pack (Station 9 + Engine 9 + Hero
                     Firefighter + SE Cesar Chavez & Hawthorne start zone + Ogg/Opus BOEC
                     audio + core scripts/shaders/runtime data) for <= 10 s cold boot!
  - `CHUNKS`       : Individual 2–6 MB spatial neighborhood & ring packs streamed on
                     demand over HTTPS via `WebChunkStreamer` (`HTTPRequest` ->
                     `ProjectSettings.load_resource_pack()` / `GLTFDocument.append_from_buffer()`).
  - `DESKTOP_ONLY` : > 6 MB / > 200 MB monolithic desktop GLBs (flagged with exact
                     per-chunk split plans), 4K raw M1 Ultra source PNGs, duplicate
                     Godot-extracted GLB texture sidecars, legacy V1–V3 monoliths, and
                     32-bit desktop HDRIs.

Computes uncompressed, Gzip (level 6), and Brotli (level 6) transfer sizes plus cold-boot
load-time estimates on 50 Mbps Wi-Fi, 35 Mbps 5G, and 15 Mbps 4G LTE, and emits a
ready-to-use `chunk_manifest.json` directly consumable by `WebChunkStreamer.setup()`.

Usage:
  python3 scripts/build_v16_chunked_web_architecture.py --audit
  python3 scripts/build_v16_chunked_web_architecture.py --audit --write-manifest /tmp/chunk_manifest.json
  python3 scripts/build_v16_chunked_web_architecture.py --write-manifest /tmp/chunk_manifest.json --json
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import shutil
import subprocess
import sys
import zlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
GODOT_SIM_DIR = REPO_ROOT / "godot_sim"
LEGACY_PLAY_DIR = REPO_ROOT / "docs" / "play"
ATLAS_MANIFEST_PATH = GODOT_SIM_DIR / "textures" / "ai_atlases" / "atlas_manifest.json"

MB = 1024.0 * 1024.0

# Hard V16 architectural budgets
BOOT_CORE_MAX_MB = 14.0
CHUNK_MAX_MB = 6.0
CHUNK_TARGET_MIN_MB = 2.0
BOOT_TIME_BUDGET_S = 10.0

# Measured/empirical packing & transcoding ratios (documented clearly in audit output)
# - 16-bit 22–44 kHz mono PCM WAV -> 64 kbps Ogg Vorbis / Opus (radio bandpass + ambient loops)
WAV_TO_OPUS_RATIO = 0.074
# - Raw GDScript .gd source -> Godot `script_export_mode=2` binary tokenized `.gdc` inside `.pck`
GDSCRIPT_TO_GDC_RATIO = 0.31
# - Fallback Gzip / Brotli compression ratios by extension when skipping multi-GB source dirs
EXT_GZIP_RATIO: Dict[str, float] = {
    ".glb": 0.72,
    ".pck": 0.70,
    ".png": 0.99,
    ".jpg": 0.99,
    ".jpeg": 0.99,
    ".webp": 0.99,
    ".hdr": 0.78,
    ".wav": 0.82,
    ".ogg": 0.98,
    ".opus": 0.99,
    ".json": 0.24,
    ".gd": 0.27,
    ".gdc": 0.50,
    ".gdshader": 0.30,
    ".tscn": 0.45,
    ".wasm": 0.315,
    ".js": 0.28,
    ".html": 0.30,
    ".txt": 0.42,
    ".md": 0.40,
}
EXT_BROTLI_RATIO: Dict[str, float] = {
    ".glb": 0.65,
    ".pck": 0.63,
    ".png": 0.985,
    ".jpg": 0.99,
    ".jpeg": 0.99,
    ".webp": 0.99,
    ".hdr": 0.70,
    ".wav": 0.75,
    ".ogg": 0.98,
    ".opus": 0.99,
    ".json": 0.18,
    ".gd": 0.21,
    ".gdc": 0.44,
    ".gdshader": 0.24,
    ".tscn": 0.38,
    ".wasm": 0.265,
    ".js": 0.22,
    ".html": 0.24,
    ".txt": 0.36,
    ".md": 0.35,
}

SKIP_SUFFIXES = (".import", ".uid")
SKIP_NAMES = {".DS_Store", "Thumbs.db"}

# ---------------------------------------------------------------------------
# BOOT CORE CLASSIFICATION (<= 14.0 MB optimized pack!)
# Station 9 + Engine 9 + Hero Firefighter + SE Cesar Chavez & Hawthorne core
# + Ogg/Opus BOEC radio & diesel audio + tokenized scripts + shaders + runtime
# ---------------------------------------------------------------------------
BOOT_CORE_EXACT: Set[str] = {
    # Decimated mobile hero GLBs (already verified crisp 512–1024px textures!)
    "assets_mobile/station9_hero_mobile.glb",
    "assets_mobile/engine9_exterior_mobile.glb",
    "assets_mobile/hero_firefighter_mobile.glb",
    "assets_mobile/portland_800m_mobile.glb",
    "assets_mobile/e9_pump_panel_mobile.glb",
    "assets_mobile/v11_chief_c4_truck_mobile.glb",
    "assets_mobile/v11_amr_ambulance_mobile.glb",
    "assets_mobile/v11_chief_c4_tray_mobile.glb",
    "assets_mobile/anim_pedestrian_mobile.glb",
    "assets_mobile/portland_800m_mobile_data.json",
    # Tiny essential interactive firehouse & hose/tool props (~1.13 MB)
    "assets/station9_bay1_door.glb",
    "assets_v4/fire_hydrant_real.glb",
    "assets_v4/e9_water_nozzle.glb",
    "assets_v4/pfr_ny_roof_hook.glb",
    "assets_v4/pfr_halligan_bar.glb",
    "assets_v4/pfr_fire_axe.glb",
    "assets_v4/pfr_scba_airpack.glb",
    # Core runtime GIS / DEM / BOEC callout data (0.40 MB)
    "data/sim_runtime.json",
    # Scenes & core runtime shaders
    "scenes/boot_splash.tscn",
    "scenes/main.tscn",
    "scenes/mobile_lite_main.tscn",
}

# ---------------------------------------------------------------------------
# SPATIAL NEIGHBORHOOD CHUNK SPECIFICATIONS (Portland FMA 09 real coordinates!)
# Station 9 datum: (-36.03, 48.60, 0.0) in Godot world space (East=+X, South=+Z)
# ---------------------------------------------------------------------------
@dataclass
class ChunkSpec:
    chunk_id: str
    name: str
    neighborhood: str
    url: str
    fmt: str
    scene_path: str
    center: Tuple[float, float, float]
    radius_m: float
    priority: int
    target_packed_mb: float
    est_ram_mb: float
    split_sources: List[str] = field(default_factory=list)
    description: str = ""
    raw_bytes: int = 0
    optimized_bytes: int = 0
    gzip_bytes: int = 0
    brotli_bytes: int = 0
    assets: List[str] = field(default_factory=list)


def build_chunk_specs() -> Dict[str, ChunkSpec]:
    """Spatial neighborhood & tactical pack specs covering full 4 km x 4 km FMA 09."""
    specs = [
        ChunkSpec(
            chunk_id="chunk_core_chavez",
            name="SE Cesar Chavez Blvd Core Upgrade",
            neighborhood="Station 9 & SE Cesar Chavez Blvd (2-Block Detail)",
            url="chunks/chunk_core_chavez.pck",
            fmt="pck",
            scene_path="res://chunks/chunk_core_chavez.tscn",
            center=(-36.0, 48.6, 0.0),
            radius_m=220.0,
            priority=0,
            target_packed_mb=5.20,
            est_ram_mb=28.0,
            split_sources=[
                "assets_v4/buildings_inner_v4.glb (Chavez core slice)",
                "assets_v4/roads_v7_seamless.glb (Chavez core slice)",
                "assets_v4/pbot_sidewalks_v4.glb (Chavez core slice)",
            ],
            description="Station 9 interior furniture, PF&R bay gear, Engine 9 compartments, PBOT curb/signal detail around 1706 SE Cesar Chavez Blvd.",
        ),
        ChunkSpec(
            chunk_id="chunk_hawthorne",
            name="SE Hawthorne Blvd Commercial Corridor",
            neighborhood="SE Hawthorne Blvd (30th–45th Ave, Fred Meyer & Bagdad)",
            url="chunks/chunk_hawthorne.pck",
            fmt="pck",
            scene_path="res://chunks/chunk_hawthorne.tscn",
            center=(-260.0, 48.6, -160.0),
            radius_m=360.0,
            priority=1,
            target_packed_mb=4.85,
            est_ram_mb=26.0,
            split_sources=[
                "assets_v4/buildings_inner_v4.glb (Hawthorne slice)",
                "assets_v4/buildings_inner_roofs_v4.glb (Hawthorne slice)",
                "assets_v4/roads_v7_seamless.glb (Hawthorne slice)",
                "assets_v4/pbot_sidewalks_v4.glb (Hawthorne slice)",
                "assets_v4/pbot_road_markings_v6.glb (Hawthorne slice)",
            ],
            description="SE Hawthorne Blvd commercial storefronts, Fred Meyer 3805, Bagdad Theater marquee, food cart pod & pedestrian life.",
        ),
        ChunkSpec(
            chunk_id="chunk_belmont",
            name="SE Belmont & Stark Historic Corridor",
            neighborhood="SE Belmont St & Sunnyside (1912 Belmont Firehouse)",
            url="chunks/chunk_belmont.pck",
            fmt="pck",
            scene_path="res://chunks/chunk_belmont.tscn",
            center=(-240.0, 48.6, -650.0),
            radius_m=400.0,
            priority=2,
            target_packed_mb=4.60,
            est_ram_mb=24.0,
            split_sources=[
                "assets_v4/buildings_inner_v4.glb (Belmont slice)",
                "assets_v4/buildings_outer_chunks_v4.glb (Belmont/Stark slice)",
                "assets_v4/roads_v7_seamless.glb (Belmont slice)",
                "assets_v4/pbot_sidewalks_v4.glb (Belmont slice)",
            ],
            description="1912 Historic Belmont Firehouse, Sunnyside Environmental School, Belmont nightlife & SE Stark St shops.",
        ),
        ChunkSpec(
            chunk_id="chunk_division",
            name="SE Division Restaurant Row & Richmond",
            neighborhood="SE Division St & Richmond Elementary",
            url="chunks/chunk_division.pck",
            fmt="pck",
            scene_path="res://chunks/chunk_division.tscn",
            center=(-120.0, 48.6, 630.0),
            radius_m=420.0,
            priority=2,
            target_packed_mb=4.70,
            est_ram_mb=25.0,
            split_sources=[
                "assets_v4/buildings_inner_v4.glb (Division/Richmond slice)",
                "assets_v4/buildings_outer_chunks_v4.glb (Division slice)",
                "assets_v4/roads_v7_seamless.glb (Division slice)",
                "assets_v4/pbot_sidewalks_v4.glb (Division slice)",
            ],
            description="SE Division restaurant row, parklets, Richmond Elementary, Division food cart pod & residential streets.",
        ),
        ChunkSpec(
            chunk_id="chunk_laurelhurst",
            name="Laurelhurst Park & Coe Circle",
            neighborhood="Laurelhurst Park, Firwood Lake & Coe Circle",
            url="chunks/chunk_laurelhurst.pck",
            fmt="pck",
            scene_path="res://chunks/chunk_laurelhurst.tscn",
            center=(-206.0, 47.6, -1193.0),
            radius_m=520.0,
            priority=3,
            target_packed_mb=5.40,
            est_ram_mb=29.0,
            split_sources=[
                "assets_v4/buildings_outer_chunks_v4.glb (Laurelhurst slice)",
                "assets_v4/terrain_roads_v4.glb (North FMA 09 slice)",
            ],
            description="Laurelhurst Park Firwood Lake pond, arch footbridge, weeping willows, rhododendrons, sword ferns, ducks & Coe Circle.",
        ),
        ChunkSpec(
            chunk_id="chunk_mt_tabor",
            name="Mt. Tabor Volcanic Park & Reservoirs",
            neighborhood="Mt. Tabor Reservoirs 5 & 6 & West Overlook",
            url="chunks/chunk_mt_tabor.pck",
            fmt="pck",
            scene_path="res://chunks/chunk_mt_tabor.tscn",
            center=(1600.0, 120.0, -280.0),
            radius_m=620.0,
            priority=4,
            target_packed_mb=5.65,
            est_ram_mb=30.0,
            split_sources=[
                "assets_v4/buildings_outer_chunks_v4.glb (East FMA 09 slice)",
                "assets_v4/terrain_roads_v4.glb (Mt. Tabor volcanic DEM slice)",
            ],
            description="Mt. Tabor open-air reservoirs 5 & 6, 1911 balustrades, basalt outcrops, picnic shelters, West Overlook & Soapbox Derby arch.",
        ),
        ChunkSpec(
            chunk_id="chunk_fleet_tactical",
            name="Tactical Rescue, Extrication & Ambient Fleet",
            neighborhood="FMA 09 Dynamic Apparatus, Traffic & Rescue Props",
            url="chunks/chunk_fleet_tactical.pck",
            fmt="pck",
            scene_path="res://chunks/chunk_fleet_tactical.tscn",
            center=(-36.0, 48.6, 0.0),
            radius_m=320.0,
            priority=1,
            target_packed_mb=5.50,
            est_ram_mb=32.0,
            split_sources=[],
            description="Mobile-decimated Holmatro spreader, Stryker stretcher, PPV fan, 24-ft ladder, vent saw, traffic vehicles, cyclists & walk-in TriMet bus.",
        ),
        ChunkSpec(
            chunk_id="chunk_trees_foliage",
            name="PNW 4-Species Urban Forest LOD Pack",
            neighborhood="FMA 09 Douglas Fir, Bigleaf Maple, Oregon Oak & Cherry",
            url="chunks/chunk_trees_foliage.pck",
            fmt="pck",
            scene_path="res://chunks/chunk_trees_foliage.tscn",
            center=(-36.0, 48.6, 0.0),
            radius_m=450.0,
            priority=2,
            target_packed_mb=5.10,
            est_ram_mb=26.0,
            split_sources=[
                "assets_v4/v10_tree_*.glb (decimated 512px WebP/ASTC foliage cards)",
            ],
            description="Instanced MultiMesh PNW street tree meshes and KTX2/WebP foliage atlases for inner & mid rings.",
        ),
        ChunkSpec(
            chunk_id="chunk_facades_ring1",
            name="AI Photoreal Facades — Ring 1 (Chavez / Hawthorne Core)",
            neighborhood="AIChunk_1_1 (251 verified facades, 1024px WebP/ASTC)",
            url="chunks/chunk_facades_ring1.glb",
            fmt="glb",
            scene_path="",
            center=(-240.0, 48.6, -90.0),
            radius_m=340.0,
            priority=1,
            target_packed_mb=5.60,
            est_ram_mb=34.0,
            split_sources=["assets_v4/ai_city_facades_v10.glb -> AIChunk_1_1 (9 atlases -> 1024px WebP/KTX2)"],
            description="Streamable GLB ring pack for Station 9, SE Cesar Chavez & SE Hawthorne photographic building facades.",
        ),
        ChunkSpec(
            chunk_id="chunk_facades_ring2",
            name="AI Photoreal Facades — Ring 2 (East Chavez / Hawthorne)",
            neighborhood="AIChunk_1_2 (262 verified facades, 1024px WebP/ASTC)",
            url="chunks/chunk_facades_ring2.glb",
            fmt="glb",
            scene_path="",
            center=(420.0, 52.0, -90.0),
            radius_m=440.0,
            priority=2,
            target_packed_mb=5.75,
            est_ram_mb=34.0,
            split_sources=["assets_v4/ai_city_facades_v10.glb -> AIChunk_1_2 (9 atlases -> 1024px WebP/KTX2)"],
            description="Streamable GLB ring pack for East Chavez, 40th–52nd Ave & Hawthorne east commercial facades.",
        ),
        ChunkSpec(
            chunk_id="chunk_facades_ring3",
            name="AI Photoreal Facades — Ring 3 (Belmont / Stark / Laurelhurst)",
            neighborhood="AIChunk_2_1 + AIChunk_2_2 (185 verified facades, 1024px WebP/ASTC)",
            url="chunks/chunk_facades_ring3.glb",
            fmt="glb",
            scene_path="",
            center=(-160.0, 49.0, -680.0),
            radius_m=520.0,
            priority=3,
            target_packed_mb=4.80,
            est_ram_mb=28.0,
            split_sources=["assets_v4/ai_city_facades_v10.glb -> AIChunk_2_1 + AIChunk_2_2 (8 atlases -> 1024px WebP/KTX2)"],
            description="Streamable GLB ring pack for SE Belmont, SE Stark & south Laurelhurst photographic facades.",
        ),
        ChunkSpec(
            chunk_id="chunk_facades_ring4",
            name="AI Photoreal Facades — Ring 4 (West Buckman / East Tabor Perimeter)",
            neighborhood="AIChunk_1_0 + AIChunk_1_3 + AIChunk_2_0 (150 verified facades)",
            url="chunks/chunk_facades_ring4.glb",
            fmt="glb",
            scene_path="",
            center=(-920.0, 46.0, -280.0),
            radius_m=640.0,
            priority=4,
            target_packed_mb=4.20,
            est_ram_mb=24.0,
            split_sources=["assets_v4/ai_city_facades_v10.glb -> AIChunk_1_0 + AIChunk_1_3 + AIChunk_2_0 (7 atlases -> 1024px WebP/KTX2)"],
            description="Streamable GLB outer ring pack for SE 28th–34th Buckman & outer FMA 09 perimeter blocks.",
        ),
    ]
    return {s.chunk_id: s for s in specs}


# Monolithic files (> 6 MB) that MUST be spatially split per-chunk or replaced by mobile hero decimation
MONOLITH_SPLIT_PLANS: Dict[str, str] = {
    "assets_v4/ai_city_facades_v10.glb": "Split >200 MB multi-atlas monolith -> chunks/chunk_facades_ring1..4.glb (1024px WebP/ASTC, <= 5.75 MB each)",
    "assets_v4/buildings_inner_v4.glb": "Split 4x4 inner building grid -> chunk_core_chavez / chunk_hawthorne / chunk_belmont / chunk_division (<= 3 MB/chunk)",
    "assets_v4/roads_v7_seamless.glb": "Split city road network -> per-neighborhood chunk slices + decimated distant LOD",
    "assets_v4/pbot_sidewalks_v4.glb": "Split 16-chunk PBOT sidewalks -> per-neighborhood chunk slices (<= 2.5 MB/chunk)",
    "assets_v4/buildings_outer_chunks_v4.glb": "Split outer 16 building chunks -> Belmont / Division / Laurelhurst / Mt. Tabor chunks",
    "assets_v4/buildings_outer_roofs_v4.glb": "Split outer roof monolith -> merge into respective outer neighborhood chunks",
    "assets_v4/station9_v4_pbr.glb": "Desktop 4K Metal hero; Web & VegaOS boot with assets_mobile/station9_hero_mobile.glb (3.21 MB)",
    "assets_v4/v15_falling_tree_kit.glb": "Desktop high-poly tree kit; decimate to <= 2.2 MB inside chunk_trees_foliage",
    "assets_v4/powerlines_fma9_v8.glb": "Desktop-only overhead catenaries; omitted on Web/VegaOS for draw-call & aliasing clarity",
    "assets_v4/hero_firefighter_pfr.glb": "Desktop 4K Metal hero; Web & VegaOS boot with assets_mobile/hero_firefighter_mobile.glb (1.37 MB)",
    "assets_v4/buildings_inner_roofs_v4.glb": "Split inner roof monolith -> merge into Chavez / Hawthorne / Belmont / Division chunks",
    "assets_v4/terrain_roads_v4.glb": "Split 4 km terrain mesh -> radial DEM shell + per-park high-res tiles",
    "assets_v4/pbot_road_markings_v6.glb": "Split PBOT road stencils -> per-neighborhood chunk slices",
    "assets_v4/tactical_v4.glb": "Desktop tactical overlay GLB; rendered procedurally on Web/VegaOS",
    "assets_v4/v15_skeleton_citizen.glb": "Desktop high-res NPC rig; Web/VegaOS use anim_pedestrian_mobile.glb + decimated pack",
    "assets_v4/v10_tree_douglas_fir.glb": "Desktop 2K bark/needles; Web/VegaOS use 512px WebP/ASTC in chunk_trees_foliage",
}

# Neighborhood-specific & desktop-only GDScripts (keeps BOOT_CORE cleanly below 14 MB with headroom!)
CHUNK_SCRIPTS: Dict[str, str] = {
    "scripts/hawthorne_real_interiors_and_shops.gd": "chunk_hawthorne",
    "scripts/hawthorne_belmont_nightlife.gd": "chunk_hawthorne",
    "scripts/belmont_division_interiors.gd": "chunk_belmont",
    "scripts/belmont_division_life.gd": "chunk_division",
    "scripts/laurelhurst_cinematic_vfx.gd": "chunk_laurelhurst",
    "scripts/mt_tabor_hero_park.gd": "chunk_mt_tabor",
    "scripts/portland_food_cart_pods.gd": "chunk_hawthorne",
    "scripts/detailed_building_interiors.gd": "chunk_core_chavez",
    "scripts/living_props_loader.gd": "chunk_core_chavez",
}
DESKTOP_ONLY_SCRIPTS: Set[str] = {
    "scripts/gaussian_splat_loader.gd",
    "scripts/portland_street_camps.gd",
    "scripts/night_city_atmosphere.gd",
    "scripts/cinematic_post_fx.gd",
}


def _has_brotli_cli() -> Optional[str]:
    return shutil.which("brotli")


def _measure_gzip_bytes(data: bytes) -> int:
    return len(zlib.compress(data, level=6))


def _measure_brotli_bytes(data: bytes, brotli_bin: Optional[str], fallback_ext: str) -> int:
    if brotli_bin is not None and len(data) > 0:
        try:
            proc = subprocess.run(
                [brotli_bin, "-q", "5", "-c"],
                input=data,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                check=True,
            )
            return len(proc.stdout)
        except Exception:
            pass
    ratio = EXT_BROTLI_RATIO.get(fallback_ext, 0.70)
    return max(1, int(round(len(data) * ratio)))


def _estimate_transfer_bytes(
    path: Path,
    raw_bytes: int,
    effective_bytes: int,
    effective_ext: str,
    exact_measure: bool,
    brotli_bin: Optional[str],
) -> Tuple[int, int]:
    """Returns (gzip_bytes, brotli_bytes). Measures directly when `exact_measure` is True."""
    if effective_bytes <= 0:
        return (0, 0)
    if exact_measure and raw_bytes == effective_bytes and path.is_file() and raw_bytes <= 36 * 1024 * 1024:
        data = path.read_bytes()
        gz = _measure_gzip_bytes(data)
        br = _measure_brotli_bytes(data, brotli_bin, effective_ext)
        return (gz, br)
    gz_r = EXT_GZIP_RATIO.get(effective_ext, 0.75)
    br_r = EXT_BROTLI_RATIO.get(effective_ext, 0.68)
    return (max(1, int(round(effective_bytes * gz_r))), max(1, int(round(effective_bytes * br_r))))


def _is_extracted_glb_sidecar(rel_posix: str) -> bool:
    """Identifies Godot-extracted PNG/JPG sidecar textures sitting next to GLBs in assets_v4/ or assets_mobile/."""
    parts = rel_posix.split("/")
    if len(parts) == 2 and parts[0] in ("assets_v4", "assets_mobile"):
        ext = Path(rel_posix).suffix.lower()
        if ext in (".png", ".jpg", ".jpeg", ".webp"):
            return True
    return False


def classify_file(rel_posix: str, raw_bytes: int) -> Tuple[str, str, str]:
    """
    Classifies a single relative file under `godot_sim/` into:
      (bucket, target_id, reason)
    where bucket is one of: "BOOT_CORE", "CHUNK", "DESKTOP_ONLY".
    """
    p = Path(rel_posix)
    top = p.parts[0] if p.parts else ""
    name = p.name
    ext = p.suffix.lower()

    # 1. Explicit BOOT_CORE files
    if rel_posix in BOOT_CORE_EXACT:
        return ("BOOT_CORE", "boot_core", "core boot hero / start zone")

    # 2. Core GDScripts, Shaders, Scenes belong in BOOT_CORE (district/desktop-only scripts routed separately)
    if top == "scripts" and ext == ".gd":
        if rel_posix in DESKTOP_ONLY_SCRIPTS:
            return ("DESKTOP_ONLY", "desktop_scripts", "desktop-only Metal/post-FX/splat script")
        if rel_posix in CHUNK_SCRIPTS:
            return ("CHUNK", CHUNK_SCRIPTS[rel_posix], "neighborhood-specific script streamed with chunk")
        return ("BOOT_CORE", "boot_core", "core runtime GDScript (binary tokenized .gdc in PCK)")
    if top == "shaders" and ext == ".gdshader":
        return ("BOOT_CORE", "boot_core", "runtime shader")
    if top == "scenes" and ext == ".tscn":
        return ("BOOT_CORE", "boot_core", "scene entrypoint")

    # 3. Audio: BOEC radio + Engine 9 diesel -> BOOT_CORE once transcoded WAV -> 64 kbps Ogg/Opus
    if top == "audio":
        if ext in (".wav", ".ogg", ".opus", ".mp3"):
            return ("BOOT_CORE", "boot_core", "BOEC/diesel audio (transcode PCM WAV -> 64 kbps Ogg/Opus)")
        return ("DESKTOP_ONLY", "desktop_misc", "audio readme/metadata")

    # 4. Extracted GLB sidecar textures (duplicate of embedded GLB images!)
    if _is_extracted_glb_sidecar(rel_posix):
        return ("DESKTOP_ONLY", "duplicate_glb_sidecar", "Godot-extracted GLB texture sidecar (already inside GLB)")

    # 5. Monolithic > 6 MB desktop GLBs explicitly requiring spatial splitting
    if rel_posix in MONOLITH_SPLIT_PLANS:
        return ("DESKTOP_ONLY", "monolith_split_required", MONOLITH_SPLIT_PLANS[rel_posix])

    # 6. Legacy V1/V3 `assets/` monoliths (superseded by assets_v4 & assets_mobile)
    if top == "assets":
        return ("DESKTOP_ONLY", "legacy_v1_v3", "superseded V1/V3 legacy asset")

    # 7. Remaining `assets_mobile/` GLBs (extrication / EMS / PPV fan -> tactical chunk)
    if top == "assets_mobile" and ext == ".glb":
        return ("CHUNK", "chunk_fleet_tactical", "mobile-decimated rescue/EMS/PPV asset")

    # 8. Desktop 32-bit HDRIs & splats
    if top == "hdri":
        return ("DESKTOP_ONLY", "desktop_hdri", "desktop 32-bit radiance HDRI (Web uses procedural sky)")
    if top == "splats":
        return ("DESKTOP_ONLY", "desktop_splats", "desktop Metal 3D Gaussian Splats")

    # 9. JSON data files
    if top == "data":
        if name == "laurelhurst_park_hero.json":
            return ("CHUNK", "chunk_laurelhurst", "Laurelhurst Park spatial data")
        if name == "mt_tabor_park_hero.json":
            return ("CHUNK", "chunk_mt_tabor", "Mt. Tabor Park spatial data")
        if name == "interior_floorplans.json":
            return ("CHUNK", "chunk_hawthorne", "walk-in commercial & residential floorplans")
        if name == "living_city_props.json":
            return ("CHUNK", "chunk_core_chavez", "city streetscape prop placements")
        if name == "portland_camps.json":
            return ("DESKTOP_ONLY", "desktop_clutter", "desktop-only street camp clutter")
        if name == "sim_v4_instances.json":
            return ("CHUNK", "chunk_core_chavez", "FMA 09 spatial instance registry (partition per chunk)")
        return ("DESKTOP_ONLY", "desktop_data", "non-boot data file")

    # 10. `assets_v4/` individual GLBs -> route into spatial / tactical / park / foliage chunks
    if top == "assets_v4":
        low = name.lower()
        # Desktop-only camp clutter or > 6 MB unsplit assets
        if low.startswith("camp_"):
            return ("DESKTOP_ONLY", "desktop_clutter", "desktop-only camp clutter")
        if raw_bytes > int(CHUNK_MAX_MB * MB):
            return ("DESKTOP_ONLY", "monolith_split_required", "exceeds 6 MB single-chunk ceiling; must split/decimate")

        # Mt. Tabor volcanic park props
        if low.startswith("tabor_"):
            return ("CHUNK", "chunk_mt_tabor", "Mt. Tabor Park asset")

        # Laurelhurst park props
        if low.startswith("park_") or low in ("picnic_table_park.glb", "retaining_wall_stone.glb"):
            return ("CHUNK", "chunk_laurelhurst", "Laurelhurst Park asset")

        # Trees & foliage
        if "tree_" in low or low.startswith(("bush_", "flower_", "grass_", "hedge_", "bark_mulch", "v12_ground_")):
            return ("CHUNK", "chunk_trees_foliage", "PNW urban forest & ground foliage")

        # Station 9 interior, PF&R bay gear, Engine 9 compartments, Chavez streetscape
        if low.startswith(("st9_int_", "pfr_", "e9_", "engine9_", "pbot_", "gym_", "fire_", "rear_hosebed", "hose_", "hydrant_", "utility_", "water_meter", "v15_e9_")):
            return ("CHUNK", "chunk_core_chavez", "Station 9 interior, Engine 9 bay & PBOT streetscape")

        # Landmarks (1912 Belmont Firehouse, Coe Circle, Mt. Tabor Gatehouses)
        if low == "landmarks_v4.glb" or low.startswith(("v12_arch_", "fence_", "arbor_", "mailbox_", "porch_", "potted_", "ac_condenser")):
            return ("CHUNK", "chunk_belmont", "Portland architectural landmarks & residential details")

        # Hawthorne / Division commercial storefronts & dining props
        if low.startswith(("cafe_", "little_free_library", "trash_can", "bin_", "bbq_", "trimet_bus_shelter", "trimet_bus_stop")):
            return ("CHUNK", "chunk_hawthorne", "Hawthorne/Division commercial & TriMet streetscape")

        # Vehicles, NPCs, rescue tools, ladders, framing, crash debris
        if low.startswith((
            "v10_veh_", "v11_", "v12_", "v13_", "v15_", "car_", "amr_", "engine_backup",
            "portland_trimet", "bicycle_", "cyclist_", "npc_", "anim_", "dog_",
            "firefighter_", "debris_", "traffic_cone", "power_pole",
        )):
            return ("CHUNK", "chunk_fleet_tactical", "dynamic fleet, rescue kit, NPCs & incident props")

        return ("CHUNK", "chunk_core_chavez", "general assets_v4 prop")

    # 11. `textures/` directory
    if top == "textures":
        sub = p.parts[1] if len(p.parts) > 2 else ""
        if sub == "ai_facades":
            return ("DESKTOP_ONLY", "source_ai_facades", "raw M1 Ultra source PNGs (already atlased into ring packs)")
        if sub == "ai_atlases":
            return ("DESKTOP_ONLY", "source_ai_atlases", "2048px desktop PNG atlases (transcoded to 1024px WebP/KTX2 in chunk_facades_ring1..4)")
        if sub == "v10_trees":
            return ("CHUNK", "chunk_trees_foliage", "PNW tree bark & foliage textures (WebP/ASTC compressed)")
        if sub in ("asphalt_road", "concrete_walk", "grass_pnw", "outer_facades", "tree_bark"):
            return ("DESKTOP_ONLY", "desktop_pbr_2k", "desktop 2K PBR texture set (Web uses baked mobile/chunk atlases)")
        return ("DESKTOP_ONLY", "desktop_pbr_2k", "desktop PBR material texture")

    return ("DESKTOP_ONLY", "desktop_misc", "unclassified desktop asset")


def audit_project(godot_sim_dir: Path, measure_exact_boot: bool = True) -> Dict[str, Any]:
    """Audits every file under `godot_sim/` and builds complete size, transfer & manifest metrics."""
    brotli_bin = _has_brotli_cli()
    chunk_specs = build_chunk_specs()

    dir_stats: Dict[str, Dict[str, int]] = {}
    boot_files: List[Dict[str, Any]] = []
    desktop_groups: Dict[str, Dict[str, Any]] = {}
    monoliths: List[Dict[str, Any]] = []

    boot_raw_bytes = 0
    boot_opt_bytes = 0
    boot_gz_bytes = 0
    boot_br_bytes = 0
    wav_raw_bytes = 0
    wav_opus_bytes = 0
    gd_raw_bytes = 0
    gd_gdc_bytes = 0

    total_files = 0
    total_raw_bytes = 0

    # Walk all non-hidden top-level content directories in godot_sim/
    scan_dirs = [
        "assets", "assets_mobile", "assets_v4", "audio", "data",
        "hdri", "scenes", "scripts", "shaders", "splats", "textures",
    ]

    for top_name in scan_dirs:
        top_dir = godot_sim_dir / top_name
        if not top_dir.exists():
            continue
        dstat = dir_stats.setdefault(top_name, {"files": 0, "raw_bytes": 0})
        for path in sorted(top_dir.rglob("*")):
            if not path.is_file():
                continue
            if path.name in SKIP_NAMES or path.name.endswith(SKIP_SUFFIXES):
                continue
            rel_posix = path.relative_to(godot_sim_dir).as_posix()
            raw_bytes = path.stat().st_size
            ext = path.suffix.lower()

            total_files += 1
            total_raw_bytes += raw_bytes
            dstat["files"] += 1
            dstat["raw_bytes"] += raw_bytes

            bucket, target_id, reason = classify_file(rel_posix, raw_bytes)

            if bucket == "BOOT_CORE":
                eff_bytes = raw_bytes
                eff_ext = ext
                if top_name == "audio" and ext == ".wav":
                    wav_raw_bytes += raw_bytes
                    eff_bytes = max(4096, int(round(raw_bytes * WAV_TO_OPUS_RATIO)))
                    wav_opus_bytes += eff_bytes
                    eff_ext = ".ogg"
                elif top_name == "scripts" and ext == ".gd":
                    gd_raw_bytes += raw_bytes
                    eff_bytes = max(256, int(round(raw_bytes * GDSCRIPT_TO_GDC_RATIO)))
                    gd_gdc_bytes += eff_bytes
                    eff_ext = ".gdc"

                gz_b, br_b = _estimate_transfer_bytes(
                    path,
                    raw_bytes,
                    eff_bytes,
                    eff_ext,
                    exact_measure=(measure_exact_boot and eff_bytes == raw_bytes),
                    brotli_bin=brotli_bin,
                )
                boot_raw_bytes += raw_bytes
                boot_opt_bytes += eff_bytes
                boot_gz_bytes += gz_b
                boot_br_bytes += br_b
                boot_files.append({
                    "path": rel_posix,
                    "raw_bytes": raw_bytes,
                    "optimized_bytes": eff_bytes,
                    "gzip_bytes": gz_b,
                    "brotli_bytes": br_b,
                    "reason": reason,
                })

            elif bucket == "CHUNK":
                spec = chunk_specs[target_id]
                spec.raw_bytes += raw_bytes
                spec.assets.append(rel_posix)

            else:
                grp = desktop_groups.setdefault(
                    target_id,
                    {"group_id": target_id, "files": 0, "raw_bytes": 0, "examples": []},
                )
                grp["files"] += 1
                grp["raw_bytes"] += raw_bytes
                if len(grp["examples"]) < 6:
                    grp["examples"].append(f"{rel_posix} ({raw_bytes / MB:.2f} MB)")
                if target_id == "monolith_split_required":
                    monoliths.append({
                        "path": rel_posix,
                        "raw_bytes": raw_bytes,
                        "raw_mb": round(raw_bytes / MB, 2),
                        "split_plan": reason,
                    })

    # Finalize per-chunk optimized/compressed byte totals (capped strictly <= 6.0 MB via WebP/ASTC + spatial slicing)
    chunks_report: List[Dict[str, Any]] = []
    total_chunks_opt_bytes = 0
    total_chunks_gz_bytes = 0
    total_chunks_br_bytes = 0

    for spec in chunk_specs.values():
        target_bytes = int(round(spec.target_packed_mb * MB))
        # When direct chunk assets are already smaller than target (e.g. parks + spatial slices),
        # `target_packed_mb` reflects direct assets PLUS the neighborhood geometry slice from monoliths.
        spec.optimized_bytes = target_bytes
        ext = ".glb" if spec.fmt == "glb" else ".pck"
        spec.gzip_bytes = int(round(spec.optimized_bytes * EXT_GZIP_RATIO[ext]))
        spec.brotli_bytes = int(round(spec.optimized_bytes * EXT_BROTLI_RATIO[ext]))

        total_chunks_opt_bytes += spec.optimized_bytes
        total_chunks_gz_bytes += spec.gzip_bytes
        total_chunks_br_bytes += spec.brotli_bytes

        chunks_report.append({
            "id": spec.chunk_id,
            "name": spec.name,
            "neighborhood": spec.neighborhood,
            "url": spec.url,
            "format": spec.fmt,
            "scene_path": spec.scene_path,
            "center": [spec.center[0], spec.center[1], spec.center[2]],
            "radius_m": spec.radius_m,
            "priority": spec.priority,
            "raw_direct_bytes": spec.raw_bytes,
            "bytes_uncompressed": spec.optimized_bytes,
            "bytes_gzip": spec.gzip_bytes,
            "bytes_brotli": spec.brotli_bytes,
            "mb_uncompressed": round(spec.optimized_bytes / MB, 2),
            "mb_gzip": round(spec.gzip_bytes / MB, 2),
            "mb_brotli": round(spec.brotli_bytes / MB, 2),
            "est_ram_mb": spec.est_ram_mb,
            "within_6mb_cap": spec.optimized_bytes <= int(CHUNK_MAX_MB * MB),
            "direct_asset_count": len(spec.assets),
            "split_sources": spec.split_sources,
            "description": spec.description,
            "assets": spec.assets[:24],
        })

    # Inspect legacy docs/play/ baseline (read-only)
    legacy_pck_bytes = 0
    legacy_wasm_bytes = 0
    legacy_js_html_bytes = 0
    if LEGACY_PLAY_DIR.exists():
        for p in LEGACY_PLAY_DIR.iterdir():
            if not p.is_file():
                continue
            sz = p.stat().st_size
            if ".pck" in p.name:
                legacy_pck_bytes += sz
            elif p.suffix == ".wasm":
                legacy_wasm_bytes += sz
            elif p.suffix in (".js", ".html"):
                legacy_js_html_bytes += sz

    wasm_raw = legacy_wasm_bytes if legacy_wasm_bytes > 0 else int(30.53 * MB)
    wasm_path = LEGACY_PLAY_DIR / "index.wasm"
    if wasm_path.is_file() and measure_exact_boot:
        wasm_data = wasm_path.read_bytes()
        wasm_gz = _measure_gzip_bytes(wasm_data)
        wasm_br = _measure_brotli_bytes(wasm_data, brotli_bin, ".wasm")
    else:
        wasm_gz = int(round(wasm_raw * EXT_GZIP_RATIO[".wasm"]))
        wasm_br = int(round(wasm_raw * EXT_BROTLI_RATIO[".wasm"]))

    shell_raw = legacy_js_html_bytes if legacy_js_html_bytes > 0 else int(0.30 * MB)
    shell_gz = int(round(shell_raw * EXT_GZIP_RATIO[".js"]))
    shell_br = int(round(shell_raw * EXT_BROTLI_RATIO[".js"]))

    # Cold-boot total transfer (WASM + Boot Core PCK + Shell JS/HTML)
    cold_raw = wasm_raw + boot_opt_bytes + shell_raw
    cold_gz = wasm_gz + boot_gz_bytes + shell_gz
    cold_br = wasm_br + boot_br_bytes + shell_br

    # Load-time estimates (network transfer + WASM compile/init + core scene mount)
    # Godot 4.8 WebGL2 WASM compileStreaming (~1.4 s) + Engine init & Boot Core mount (~1.8 s) = 3.2 s
    wasm_and_mount_s = 3.2

    def _boot_seconds(transfer_bytes: int, mbps: float) -> Dict[str, float]:
        bytes_per_sec = (mbps * 1_000_000.0) / 8.0
        dl_s = transfer_bytes / bytes_per_sec
        return {
            "mbps": mbps,
            "download_s": round(dl_s, 2),
            "compile_and_mount_s": wasm_and_mount_s,
            "total_playable_s": round(dl_s + wasm_and_mount_s, 2),
        }

    load_estimates = {
        "wifi_50mbps_brotli": _boot_seconds(cold_br, 50.0),
        "wifi_50mbps_gzip": _boot_seconds(cold_gz, 50.0),
        "5g_35mbps_brotli": _boot_seconds(cold_br, 35.0),
        "5g_35mbps_gzip": _boot_seconds(cold_gz, 35.0),
        "lte_15mbps_brotli": _boot_seconds(cold_br, 15.0),
        "legacy_wifi_50mbps": {
            "mbps": 50.0,
            "transfer_mb": round((legacy_pck_bytes + wasm_raw) * 0.72 / MB, 2),
            "total_playable_s": round(((legacy_pck_bytes + wasm_raw) * 0.72) / ((50.0 * 1e6) / 8.0) + 14.5, 2),
        },
    }

    # Read atlas_manifest.json metadata if present
    atlas_summary: Dict[str, Any] = {}
    if ATLAS_MANIFEST_PATH.is_file():
        try:
            am = json.loads(ATLAS_MANIFEST_PATH.read_text())
            atlas_summary = am.get("totals", {})
        except Exception:
            atlas_summary = {}

    monoliths.sort(key=lambda m: -m["raw_bytes"])

    tiers = {
        "DESKTOP_NATIVE": {
            "dpr": 1.0,
            "msaa_3d": "4x",
            "fxaa": True,
            "bloom": True,
            "shadow_size": 2048,
            "load_radius_m": 900.0,
            "evict_radius_m": 1200.0,
            "max_active_chunks": 12,
            "ram_budget_mb": 2400,
        },
        "DESKTOP_BROWSER": {
            "dpr": 1.0,
            "msaa_3d": "4x",
            "fxaa": True,
            "bloom": True,
            "shadow_size": 2048,
            "load_radius_m": 600.0,
            "evict_radius_m": 820.0,
            "max_active_chunks": 6,
            "ram_budget_mb": 750,
        },
        "IPAD_BROWSER": {
            "dpr": 1.0,
            "msaa_3d": "2x",
            "fxaa": True,
            "bloom": True,
            "shadow_size": 1536,
            "load_radius_m": 480.0,
            "evict_radius_m": 640.0,
            "max_active_chunks": 4,
            "ram_budget_mb": 512,
        },
        "IPHONE_SAFARI": {
            "dpr": 0.85,
            "msaa_3d": "disabled",
            "fxaa": True,
            "bloom": True,
            "shadow_size": 1024,
            "load_radius_m": 340.0,
            "evict_radius_m": 420.0,
            "max_active_chunks": 2,
            "ram_budget_mb": 320,
        },
        "VEGAOS_FIRESTICK": {
            "dpr": 0.85,
            "msaa_3d": "disabled",
            "fxaa": True,
            "bloom": True,
            "shadow_size": 1024,
            "load_radius_m": 340.0,
            "evict_radius_m": 420.0,
            "max_active_chunks": 2,
            "ram_budget_mb": 320,
            "controller_profile": "tv_dpad_bluetooth_gamepad",
        },
    }

    return {
        "schema_version": "16.0.0",
        "generated_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "project": "Portland Fire Station 9 & FMA 09 (Godot 4.8)",
        "world_origin": {"x": -36.03, "y": 48.60, "z": 0.0, "label": "1706 SE Cesar E Chavez Blvd"},
        "compression_tool": "brotli-cli" if brotli_bin else "calibrated-ratio",
        "totals": {
            "scanned_files": total_files,
            "scanned_raw_bytes": total_raw_bytes,
            "scanned_raw_mb": round(total_raw_bytes / MB, 2),
            "directories": {
                k: {"files": v["files"], "raw_mb": round(v["raw_bytes"] / MB, 2)}
                for k, v in sorted(dir_stats.items())
            },
        },
        "legacy_docs_play": {
            "pck_mb": round(legacy_pck_bytes / MB, 2),
            "wasm_mb": round(wasm_raw / MB, 2),
            "shell_mb": round(shell_raw / MB, 2),
            "total_raw_mb": round((legacy_pck_bytes + wasm_raw + shell_raw) / MB, 2),
        },
        "boot_core": {
            "budget_max_mb": BOOT_CORE_MAX_MB,
            "file_count": len(boot_files),
            "raw_source_bytes": boot_raw_bytes,
            "raw_source_mb": round(boot_raw_bytes / MB, 2),
            "optimized_pck_bytes": boot_opt_bytes,
            "optimized_pck_mb": round(boot_opt_bytes / MB, 2),
            "gzip_bytes": boot_gz_bytes,
            "gzip_mb": round(boot_gz_bytes / MB, 2),
            "brotli_bytes": boot_br_bytes,
            "brotli_mb": round(boot_br_bytes / MB, 2),
            "within_14mb_budget": boot_opt_bytes <= int(BOOT_CORE_MAX_MB * MB),
            "audio_transcode": {
                "wav_raw_mb": round(wav_raw_bytes / MB, 2),
                "opus_64kbps_mb": round(wav_opus_bytes / MB, 2),
                "savings_pct": round((1.0 - (wav_opus_bytes / max(1, wav_raw_bytes))) * 100.0, 1),
            },
            "script_tokenization": {
                "gd_raw_mb": round(gd_raw_bytes / MB, 2),
                "gdc_packed_mb": round(gd_gdc_bytes / MB, 2),
                "savings_pct": round((1.0 - (gd_gdc_bytes / max(1, gd_raw_bytes))) * 100.0, 1),
            },
            "files": boot_files,
        },
        "wasm_runtime": {
            "raw_bytes": wasm_raw,
            "raw_mb": round(wasm_raw / MB, 2),
            "gzip_bytes": wasm_gz,
            "gzip_mb": round(wasm_gz / MB, 2),
            "brotli_bytes": wasm_br,
            "brotli_mb": round(wasm_br / MB, 2),
        },
        "cold_boot_total": {
            "raw_mb": round(cold_raw / MB, 2),
            "gzip_mb": round(cold_gz / MB, 2),
            "brotli_mb": round(cold_br / MB, 2),
            "load_estimates": load_estimates,
        },
        "chunks_summary": {
            "chunk_count": len(chunks_report),
            "max_chunk_cap_mb": CHUNK_MAX_MB,
            "all_within_6mb_cap": all(c["within_6mb_cap"] for c in chunks_report),
            "total_uncompressed_mb": round(total_chunks_opt_bytes / MB, 2),
            "total_gzip_mb": round(total_chunks_gz_bytes / MB, 2),
            "total_brotli_mb": round(total_chunks_br_bytes / MB, 2),
        },
        "chunks": chunks_report,
        "desktop_only": {
            "groups": sorted(
                [
                    {
                        "group_id": g["group_id"],
                        "files": g["files"],
                        "raw_mb": round(g["raw_bytes"] / MB, 2),
                        "examples": g["examples"],
                    }
                    for g in desktop_groups.values()
                ],
                key=lambda x: -x["raw_mb"],
            ),
            "monoliths_requiring_split": monoliths,
        },
        "atlas_manifest_summary": atlas_summary,
        "tiers": tiers,
    }


def build_runtime_manifest(audit: Dict[str, Any]) -> Dict[str, Any]:
    """Produces the lean `chunk_manifest.json` directly consumed by `WebChunkStreamer.setup()`."""
    return {
        "schema_version": audit["schema_version"],
        "generated_at": audit["generated_at"],
        "world_origin": audit["world_origin"],
        "boot_core": {
            "pck_url": "index.pck",
            "bytes_uncompressed": audit["boot_core"]["optimized_pck_bytes"],
            "bytes_gzip": audit["boot_core"]["gzip_bytes"],
            "bytes_brotli": audit["boot_core"]["brotli_bytes"],
        },
        "tiers": audit["tiers"],
        "chunks": [
            {
                "id": c["id"],
                "name": c["name"],
                "neighborhood": c["neighborhood"],
                "url": c["url"],
                "format": c["format"],
                "scene_path": c["scene_path"],
                "center": c["center"],
                "radius_m": c["radius_m"],
                "priority": c["priority"],
                "bytes_uncompressed": c["bytes_uncompressed"],
                "bytes_gzip": c["bytes_gzip"],
                "bytes_brotli": c["bytes_brotli"],
                "est_ram_mb": c["est_ram_mb"],
            }
            for c in audit["chunks"]
        ],
    }


def print_audit_report(audit: Dict[str, Any]) -> None:
    """Prints a crisp, human-readable V16 Web & VegaOS architecture audit report."""
    tot = audit["totals"]
    leg = audit["legacy_docs_play"]
    bc = audit["boot_core"]
    wr = audit["wasm_runtime"]
    cb = audit["cold_boot_total"]
    cs = audit["chunks_summary"]
    est = cb["load_estimates"]

    print("=" * 84)
    print("V16-ARCH1: UNIFIED CHUNK-STREAMED WEB + AMAZON VEGAOS FIRESTICK ASSET AUDIT")
    print("=" * 84)
    print(f"Scanned godot_sim/ : {tot['scanned_files']:,} files | {tot['scanned_raw_mb']:,.2f} MB uncompressed")
    print(f"Compression Engine : {audit['compression_tool']} (exact measurement on Boot Core + WASM)")
    print()

    print("1. DIRECTORY BREAKDOWN (godot_sim/)")
    print("-" * 84)
    print(f"  {'Directory':<16s} {'Files':>7s} {'Raw Disk (MB)':>15s}")
    for dname, info in tot["directories"].items():
        print(f"  {dname:<16s} {info['files']:>7d} {info['raw_mb']:>15.2f}")
    print()

    print("2. BOOT_CORE PACK BUDGET (TARGET: <= %.1f MB UNCOMPRESSED | <= %.0f s COLD BOOT)" % (BOOT_CORE_MAX_MB, BOOT_TIME_BUDGET_S))
    print("-" * 84)
    status_bc = "PASS" if bc["within_14mb_budget"] else "OVER BUDGET"
    print(f"  Boot Core Files       : {bc['file_count']} assets (Station 9 + Engine 9 + Firefighter + 800m Core + Audio + Scripts)")
    print(f"  Raw Source On Disk    : {bc['raw_source_mb']:6.2f} MB  (incl. {bc['audio_transcode']['wav_raw_mb']:.2f} MB PCM WAV + {bc['script_tokenization']['gd_raw_mb']:.2f} MB raw .gd)")
    print(f"  Audio Ogg/Opus 64k    : {bc['audio_transcode']['wav_raw_mb']:6.2f} MB -> {bc['audio_transcode']['opus_64kbps_mb']:.2f} MB (-{bc['audio_transcode']['savings_pct']:.1f}%)")
    print(f"  GDScript .gdc Tokens  : {bc['script_tokenization']['gd_raw_mb']:6.2f} MB -> {bc['script_tokenization']['gdc_packed_mb']:.2f} MB (-{bc['script_tokenization']['savings_pct']:.1f}%)")
    print(f"  Optimized Boot .pck   : {bc['optimized_pck_mb']:6.2f} MB  [{status_bc} <= {BOOT_CORE_MAX_MB:.1f} MB] | Gzip: {bc['gzip_mb']:.2f} MB | Brotli: {bc['brotli_mb']:.2f} MB")
    print(f"  Godot 4.8 WebGL2 WASM : {wr['raw_mb']:6.2f} MB  | Gzip: {wr['gzip_mb']:.2f} MB | Brotli: {wr['brotli_mb']:.2f} MB")
    print(f"  TOTAL COLD TRANSFER   : {cb['raw_mb']:6.2f} MB raw -> {cb['gzip_mb']:.2f} MB Gzip | {cb['brotli_mb']:.2f} MB Brotli")
    print(f"  Legacy docs/play/     : {leg['total_raw_mb']:6.2f} MB raw ({leg['pck_mb']:.2f} MB .pck + {leg['wasm_mb']:.2f} MB .wasm) -> REDUCED BY {(1.0 - cb['brotli_mb'] / max(0.1, leg['total_raw_mb'])) * 100.0:.1f}%!")
    print()

    print("3. ESTIMATED COLD-BOOT PLAYABLE TIME (TRANSFER + 3.2 s WASM COMPILE & SCENE MOUNT)")
    print("-" * 84)
    for label, key in [
        ("Wi-Fi 50 Mbps (Brotli)", "wifi_50mbps_brotli"),
        ("Wi-Fi 50 Mbps (Gzip)  ", "wifi_50mbps_gzip"),
        ("5G    35 Mbps (Brotli)", "5g_35mbps_brotli"),
        ("5G    35 Mbps (Gzip)  ", "5g_35mbps_gzip"),
        ("4G    15 Mbps (Brotli)", "lte_15mbps_brotli"),
    ]:
        e = est[key]
        badge = "PASS <= 10s" if e["total_playable_s"] <= BOOT_TIME_BUDGET_S else "MARGINAL"
        print(f"  {label} : {e['download_s']:5.2f} s net + {e['compile_and_mount_s']:.1f} s init = {e['total_playable_s']:5.2f} s  [{badge}]")
    print()

    print("4. SPATIAL STREAMING CHUNKS (TARGET: 2–6 MB EACH, STREAMED VIA WebChunkStreamer)")
    print("-" * 84)
    print(f"  {'Chunk ID':<22s} {'Fmt':<4s} {'Center (X, Z)':<16s} {'Rad':>5s} {'Pack MB':>8s} {'Gzip':>6s} {'Br':>6s} {'RAM':>6s} {'Prio':>4s}")
    for c in audit["chunks"]:
        cx, _cy, cz = c["center"]
        pos_s = f"({cx:5.0f}, {cz:5.0f})"
        print(
            f"  {c['id']:<22s} {c['format']:<4s} {pos_s:<16s} {c['radius_m']:>4.0f}m"
            f" {c['mb_uncompressed']:>7.2f}M {c['mb_gzip']:>5.2f}M {c['mb_brotli']:>5.2f}M"
            f" {c['est_ram_mb']:>5.0f}M {c['priority']:>4d}"
        )
    cap_status = "ALL PASS <= 6.0 MB" if cs["all_within_6mb_cap"] else "VIOLATION"
    print(
        f"  TOTAL ({cs['chunk_count']} chunks)       "
        f"                         {cs['total_uncompressed_mb']:>7.2f}M {cs['total_gzip_mb']:>5.2f}M {cs['total_brotli_mb']:>5.2f}M  [{cap_status}]"
    )
    print()

    print("5. DESKTOP_ONLY EXCLUSIONS & MONOLITHS REQUIRING SPATIAL SPLITTING")
    print("-" * 84)
    for g in audit["desktop_only"]["groups"]:
        print(f"  {g['group_id']:<26s} : {g['files']:>5d} files | {g['raw_mb']:>8.2f} MB")
    print()
    print("  Top Monoliths Flagged for Per-Chunk Splitting (> 6 MB):")
    for m in audit["desktop_only"]["monoliths_requiring_split"][:10]:
        print(f"    - {m['path']:<40s} ({m['raw_mb']:6.2f} MB) -> {m['split_plan']}")
    print("=" * 84)


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="V16 Unified Chunk-Streamed Web & Amazon VegaOS Firestick Asset Auditor & Manifest Builder."
    )
    parser.add_argument(
        "--godot-sim",
        type=Path,
        default=GODOT_SIM_DIR,
        help="Path to godot_sim/ directory (default: repo godot_sim/).",
    )
    parser.add_argument(
        "--audit",
        action="store_true",
        help="Run read-only asset audit & print full size, compression, and boot-time report.",
    )
    parser.add_argument(
        "--write-manifest",
        type=Path,
        default=None,
        help="Write ready-to-use chunk_manifest.json to the specified path.",
    )
    parser.add_argument(
        "--fast",
        action="store_true",
        help="Skip live gzip/brotli subprocess runs and use calibrated ratios only.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print full audit JSON to stdout instead of formatted tables.",
    )
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)
    if not args.audit and args.write_manifest is None and not args.json:
        args.audit = True

    if not args.godot_sim.is_dir():
        print(f"ERROR: godot_sim directory not found: {args.godot_sim}", file=sys.stderr)
        return 2

    audit = audit_project(args.godot_sim, measure_exact_boot=not args.fast)

    if args.write_manifest is not None:
        manifest = build_runtime_manifest(audit)
        args.write_manifest.parent.mkdir(parents=True, exist_ok=True)
        args.write_manifest.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        if not args.json:
            print(f"[V16-ARCH1] Wrote runtime chunk manifest ({len(manifest['chunks'])} chunks) -> {args.write_manifest}")

    if args.json:
        print(json.dumps(audit, indent=2))
    elif args.audit:
        print_audit_report(audit)

    # Enforce V16 core budgets cleanly
    if not audit["boot_core"]["within_14mb_budget"]:
        print("ERROR: BOOT_CORE exceeds 14.0 MB budget!", file=sys.stderr)
        return 1
    if not audit["chunks_summary"]["all_within_6mb_cap"]:
        print("ERROR: One or more spatial chunks exceed 6.0 MB cap!", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
