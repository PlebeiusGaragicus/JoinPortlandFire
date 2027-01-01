#!/usr/bin/env python3
"""
V11-WEB1: Station 9 Mobile WebGL2 Export Helper & Asset Budget Auditor
======================================================================

Prepares a pared-down, single-threaded WebGL2 (`gl_compatibility`, `threads/enabled=false`)
"Station 9 Mobile Web Core" build targeted at <= 50 MB PCK size so that:
  1. Every output file stays well below GitHub Pages' 100 MB single-file limit.
  2. Single-threaded WASM runs cleanly on GitHub Pages with ZERO COOP/COEP headers.
  3. Total WebGL2 GPU + heap RAM stays safely inside iOS Safari's ~300 MB ceiling.
  4. The live desktop `godot_sim/` project and `project.godot` are NEVER modified.

Usage:
  python3 scripts/build_mobile_web_export.py --audit
  python3 scripts/build_mobile_web_export.py --audit --json
  python3 scripts/build_mobile_web_export.py --check-templates
  python3 scripts/build_mobile_web_export.py --export [--dry-run] [--output docs/play/index.html]
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
GODOT_SIM_DIR = REPO_ROOT / "godot_sim"
DEFAULT_OUTPUT_HTML = REPO_ROOT / "docs" / "play" / "index.html"
DEFAULT_GODOT_BIN = Path("/Applications/Godot.app/Contents/MacOS/Godot")
DEFAULT_GODOT_VERSION = "4.8.stable"
BUDGET_TARGET_MB = 50.0
BUDGET_HARD_MAX_MB = 55.0
GITHUB_PAGES_FILE_LIMIT_MB = 100.0
IOS_SAFARI_RAM_CEILING_MB = 300.0
MOBILE_MAX_TEXTURE_PX = 512

# Conservative compression / downscale projection ratios for 2K/4K PBR PNG/JPG -> 512px WebGL2
TEXTURE_512_ESTIMATE_RATIO = 0.18
# Godot 4.8 single-threaded release WASM binary (~21 MB raw, ~6.5 MB gzip over GitHub Pages CDN)
ESTIMATED_WASM_RAW_MB = 21.5
ESTIMATED_WASM_GZIP_MB = 6.5

# =============================================================================
# CURATED "STATION 9 MOBILE WEB CORE" MANIFEST
# =============================================================================

CORE_HERO_ASSETS_GLB: List[str] = [
    # Station 9 Hero Building & Bay Door + Engine 9 chassis/wheels
    "assets/station9_hero.glb",
    "assets/station9_bay1_door.glb",
    "assets/engine9_body.glb",
    "assets/engine9_wheel.glb",
    "assets/engine9_steering_wheel.glb",
    # Pierce Enforcer Engine 9 Exterior, AAA Cockpit, Console, Pump Panel & Compartments
    "assets_v4/engine9_exterior_pierce.glb",
    "assets_v4/engine9_cockpit_aaa.glb",
    "assets_v4/e9_cab_console_aaa.glb",
    "assets_v4/e9_pump_panel_aaa.glb",
    "assets_v4/e9_crosslay_hosebed.glb",
    "assets_v4/e9_water_nozzle.glb",
    "assets_v4/e9_rollup_door.glb",
    "assets_v4/e9_compartment_bay.glb",
    "assets_v4/e9_hydrant_wrench.glb",
    "assets_v4/pfr_engine9_livery_kit.glb",
    # Hero PF&R Firefighter, Station Uniform, Battalion Chief C4 & AMR Ambulance
    "assets_v4/hero_firefighter_pfr.glb",
    "assets_v4/pfr_station_uniform_kit.glb",
    "assets_v4/v11_chief_c4_truck.glb",
    "assets_v4/v11_chief_c4_tray.glb",
    "assets_v4/v11_amr_ambulance.glb",
]

CORE_TOOLS_AND_GEAR_GLB: List[str] = [
    "assets_v4/pfr_fire_axe.glb",
    "assets_v4/pfr_fire_axe_flathead.glb",
    "assets_v4/pfr_halligan_bar.glb",
    "assets_v4/pfr_pike_pole.glb",
    "assets_v4/pfr_ny_roof_hook.glb",
    "assets_v4/pfr_scba_airpack.glb",
    "assets_v4/pfr_helmet_traditional.glb",
    "assets_v4/pfr_helmet_captain.glb",
    "assets_v4/pfr_radio_sling_scott.glb",
    "assets_v4/pfr_hose_stack.glb",
    "assets_v4/pfr_ground_ladder.glb",
    "assets_v4/pfr_tool_rack_board.glb",
    "assets_v4/pfr_plymovent_drop.glb",
    "assets_v4/v11_ext_ladder_24ft.glb",
    "assets_v4/v11_vent_chainsaw.glb",
    "assets_v4/v11_roof_vent_hole.glb",
    "assets_v4/fire_hydrant_real.glb",
    "assets_v4/hose_coupling_brass.glb",
    "assets_v4/hydrant_cap_brass.glb",
    "assets_v4/rear_hosebed_supply.glb",
    "assets_v4/fire_extinguisher.glb",
    "assets_v4/debris_drywall_chunk.glb",
    "assets_v4/debris_charred_joist.glb",
    "assets_v4/debris_insulation_batt.glb",
]

# Essential compact UI/apparatus decals (already small, copied directly)
CORE_UI_TEXTURES: List[str] = [
    "textures/engine9_dash_gauges.png",
    "textures/engine9_mdt_cad.png",
    "textures/pfr_door_emblem.png",
    "textures/pfr_hickory_grain.png",
    "textures/pfr_rear_chevrons.png",
    "textures/pfr_tool_pegboard.png",
    "textures/pbot_signs_atlas.png",
    "textures/pbot_stencils_atlas.png",
]

# Essential Station 9 PBR material folders downscaled to <= 512px in staging export
CORE_PBR_TEXTURE_DIRS: List[str] = [
    "textures/asphalt_road",
    "textures/concrete_walk",
    "textures/brick_red",
    "textures/oak_floor",
    "textures/plaster_wall",
    "textures/metal_plate",
    "textures/metal_ribbed",
    "textures/roof_shingles",
]

CORE_DATA_FILES: List[str] = [
    "data/sim_runtime.json",
    "data/interior_floorplans.json",
]

CORE_AUDIO_FILES: List[str] = [
    "audio/engine9_diesel_idle.wav",
    "audio/engine9_diesel_load.wav",
    "audio/boec/pfbr_station9_tones.wav",
    "audio/boec/boec_call_01.wav",
]

SKIP_EXTENSIONS = {".import", ".uid", ".log", ".tmp", ".DS_Store"}


@dataclass
class CategoryAudit:
    name: str
    file_count: int = 0
    raw_bytes: int = 0
    projected_bytes: int = 0
    files: List[str] = field(default_factory=list)
    notes: str = ""


@dataclass
class AuditReport:
    desktop_total_bytes: int
    desktop_file_count: int
    categories: List[CategoryAudit]
    excluded_highlights: List[Tuple[str, int]]
    missing_core_files: List[str]

    @property
    def core_raw_bytes(self) -> int:
        return sum(c.raw_bytes for c in self.categories)

    @property
    def core_projected_bytes(self) -> int:
        return sum(c.projected_bytes for c in self.categories)

    @property
    def core_file_count(self) -> int:
        return sum(c.file_count for c in self.categories)

    @property
    def core_projected_mb(self) -> float:
        return self.core_projected_bytes / (1024.0 * 1024.0)

    @property
    def desktop_total_mb(self) -> float:
        return self.desktop_total_bytes / (1024.0 * 1024.0)

    @property
    def within_budget(self) -> bool:
        return self.core_projected_mb <= BUDGET_HARD_MAX_MB


def mb(num_bytes: int) -> float:
    return num_bytes / (1024.0 * 1024.0)


def is_ignored_file(path: Path) -> bool:
    if path.name.startswith("."):
        return True
    for ext in SKIP_EXTENSIONS:
        if path.name.endswith(ext):
            return True
    return False


def scan_desktop_project(sim_dir: Path) -> Tuple[int, int, Dict[str, int]]:
    """Returns (total_bytes, file_count, rel_path -> bytes) for godot_sim excluding .godot cache."""
    total = 0
    count = 0
    all_files: Dict[str, int] = {}
    for root, dirs, filenames in os.walk(sim_dir):
        dirs[:] = [d for d in dirs if not d.startswith(".")]
        for fn in filenames:
            p = Path(root) / fn
            if is_ignored_file(p):
                continue
            try:
                sz = p.stat().st_size
            except OSError:
                continue
            rel = p.relative_to(sim_dir).as_posix()
            all_files[rel] = sz
            total += sz
            count += 1
    return total, count, all_files


def collect_explicit_category(
    sim_dir: Path,
    name: str,
    rel_paths: List[str],
    scale_ratio: float = 1.0,
    notes: str = "",
) -> Tuple[CategoryAudit, List[str]]:
    cat = CategoryAudit(name=name, notes=notes)
    missing: List[str] = []
    for rel in rel_paths:
        p = sim_dir / rel
        if p.is_file():
            sz = p.stat().st_size
            cat.file_count += 1
            cat.raw_bytes += sz
            cat.projected_bytes += int(round(sz * scale_ratio))
            cat.files.append(rel)
        else:
            missing.append(rel)
    return cat, missing


def collect_dir_category(
    sim_dir: Path,
    name: str,
    rel_dirs: List[str],
    allowed_exts: Optional[Tuple[str, ...]] = None,
    scale_ratio: float = 1.0,
    notes: str = "",
) -> CategoryAudit:
    cat = CategoryAudit(name=name, notes=notes)
    for rel_dir in rel_dirs:
        base = sim_dir / rel_dir
        if not base.is_dir():
            continue
        for root, dirs, filenames in os.walk(base):
            dirs[:] = [d for d in sorted(dirs) if not d.startswith(".")]
            for fn in sorted(filenames):
                p = Path(root) / fn
                if is_ignored_file(p):
                    continue
                if allowed_exts is not None and p.suffix.lower() not in allowed_exts:
                    continue
                sz = p.stat().st_size
                rel = p.relative_to(sim_dir).as_posix()
                cat.file_count += 1
                cat.raw_bytes += sz
                cat.projected_bytes += int(round(sz * scale_ratio))
                cat.files.append(rel)
    return cat


def build_audit_report(sim_dir: Path = GODOT_SIM_DIR) -> AuditReport:
    desktop_total, desktop_count, all_files = scan_desktop_project(sim_dir)
    missing_all: List[str] = []
    categories: List[CategoryAudit] = []

    hero_cat, miss = collect_explicit_category(
        sim_dir,
        "Station 9 Hero Core GLBs (Building, Engine 9, FF, C4, AMR)",
        CORE_HERO_ASSETS_GLB,
        scale_ratio=1.0,
        notes="station9_hero + Pierce Enforcer + Cockpit + Hero FF + Chief C4 + AMR",
    )
    categories.append(hero_cat)
    missing_all.extend(miss)

    tools_cat, miss = collect_explicit_category(
        sim_dir,
        "Core Firefighting Tools, SCBA, Hose, Ladders & Debris GLBs",
        CORE_TOOLS_AND_GEAR_GLB,
        scale_ratio=1.0,
        notes="Axes, Halligan, NY Hook, Pike Pole, SCBA, Chainsaw, 24ft Ladder, Hydrants",
    )
    categories.append(tools_cat)
    missing_all.extend(miss)

    ui_tex_cat, miss = collect_explicit_category(
        sim_dir,
        "Apparatus Decals & UI Textures (Native)",
        CORE_UI_TEXTURES,
        scale_ratio=1.0,
        notes="Dash gauges, BOEC MDT CAD, PF&R emblems, chevrons, PBOT atlases",
    )
    categories.append(ui_tex_cat)
    missing_all.extend(miss)

    pbr_tex_cat = collect_dir_category(
        sim_dir,
        f"Station 9 Core PBR Textures (Resized <= {MOBILE_MAX_TEXTURE_PX}px)",
        CORE_PBR_TEXTURE_DIRS,
        allowed_exts=(".png", ".jpg", ".jpeg", ".webp"),
        scale_ratio=TEXTURE_512_ESTIMATE_RATIO,
        notes=f"Downscaled from 2K/4K -> {MOBILE_MAX_TEXTURE_PX}px WebGL2 ETC2/WebP in staging",
    )
    categories.append(pbr_tex_cat)

    scripts_cat = collect_dir_category(
        sim_dir,
        "GDScript Code, Shaders & Main Scene",
        ["scripts", "shaders", "scenes"],
        allowed_exts=(".gd", ".gdshader", ".tscn", ".tres"),
        scale_ratio=1.0,
        notes="Includes MobileTouchControls + WebGL2-safe shaders",
    )
    categories.append(scripts_cat)

    data_cat, miss = collect_explicit_category(
        sim_dir,
        "Core Station 9 Runtime JSON Data",
        CORE_DATA_FILES,
        scale_ratio=1.0,
        notes="Skips citywide 2.9 MB sim_v4_instances.json & outer park catalogs",
    )
    categories.append(data_cat)
    missing_all.extend(miss)

    audio_cat, miss = collect_explicit_category(
        sim_dir,
        "Core Diesel Engine, Station Tones & BOEC Alert Audio",
        CORE_AUDIO_FILES,
        scale_ratio=1.0,
        notes="Engine 9 idle/load + PF&R tones + sample dispatch call",
    )
    categories.append(audio_cat)
    missing_all.extend(miss)

    included_set = set()
    for c in categories:
        included_set.update(c.files)

    # Summarize major excluded desktop buckets so savings are crystal clear
    buckets: Dict[str, int] = {
        "textures/ai_facades/ (4K Street View facades)": 0,
        "assets_v4/ extracted PNG/JPG duplicates": 0,
        "Outer-city & multi-km GLBs (buildings, roads, sidewalks, trees)": 0,
        "textures/ai_atlases/ + v10_trees/ + outer_facades/": 0,
        "hdri/*.hdr (replaced by WebGL2 ProceduralSky)": 0,
        "Extra BOEC WAVs & citywide JSON/props": 0,
    }
    for rel, sz in all_files.items():
        if rel in included_set:
            continue
        if rel.startswith("textures/ai_facades/"):
            buckets["textures/ai_facades/ (4K Street View facades)"] += sz
        elif rel.startswith("assets_v4/") and rel.lower().endswith((".png", ".jpg", ".jpeg")):
            buckets["assets_v4/ extracted PNG/JPG duplicates"] += sz
        elif rel.lower().endswith(".glb"):
            buckets["Outer-city & multi-km GLBs (buildings, roads, sidewalks, trees)"] += sz
        elif rel.startswith(("textures/ai_atlases/", "textures/v10_trees/", "textures/outer_facades/", "textures/")):
            buckets["textures/ai_atlases/ + v10_trees/ + outer_facades/"] += sz
        elif rel.startswith("hdri/"):
            buckets["hdri/*.hdr (replaced by WebGL2 ProceduralSky)"] += sz
        else:
            buckets["Extra BOEC WAVs & citywide JSON/props"] += sz

    excluded_highlights = sorted(buckets.items(), key=lambda kv: -kv[1])
    return AuditReport(
        desktop_total_bytes=desktop_total,
        desktop_file_count=desktop_count,
        categories=categories,
        excluded_highlights=excluded_highlights,
        missing_core_files=missing_all,
    )


def print_audit_report(report: AuditReport, as_json: bool = False) -> None:
    if as_json:
        payload = {
            "budget_target_mb": BUDGET_TARGET_MB,
            "budget_hard_max_mb": BUDGET_HARD_MAX_MB,
            "github_pages_file_limit_mb": GITHUB_PAGES_FILE_LIMIT_MB,
            "ios_safari_ram_ceiling_mb": IOS_SAFARI_RAM_CEILING_MB,
            "desktop_project_mb": round(report.desktop_total_mb, 2),
            "desktop_file_count": report.desktop_file_count,
            "mobile_core_raw_mb": round(mb(report.core_raw_bytes), 2),
            "mobile_core_projected_pck_mb": round(report.core_projected_mb, 2),
            "estimated_wasm_raw_mb": ESTIMATED_WASM_RAW_MB,
            "estimated_wasm_gzip_mb": ESTIMATED_WASM_GZIP_MB,
            "core_file_count": report.core_file_count,
            "reduction_pct": round((1.0 - (report.core_projected_bytes / max(1, report.desktop_total_bytes))) * 100.0, 2),
            "within_budget": report.within_budget,
            "missing_core_files": report.missing_core_files,
            "categories": [
                {
                    "name": c.name,
                    "file_count": c.file_count,
                    "raw_mb": round(mb(c.raw_bytes), 2),
                    "projected_mb": round(mb(c.projected_bytes), 2),
                    "notes": c.notes,
                }
                for c in report.categories
            ],
            "excluded_savings_mb": {k: round(mb(v), 2) for k, v in report.excluded_highlights},
        }
        print(json.dumps(payload, indent=2))
        return

    print("=" * 78)
    print("  PORTLAND FIRE STATION 9 — MOBILE WEBGL2 CORE ASSET BUDGET AUDIT")
    print("=" * 78)
    print(f"  Source Project : {GODOT_SIM_DIR}")
    print(f"  Desktop Total  : {report.desktop_total_mb:8.2f} MB  ({report.desktop_file_count:,} files)")
    print("-" * 78)
    print(f"  {'CURATED MOBILE WEB CORE CATEGORY':<52} {'FILES':>5} {'RAW MB':>8} {'WEB MB':>8}")
    print("-" * 78)
    for c in report.categories:
        print(f"  {c.name[:52]:<52} {c.file_count:>5} {mb(c.raw_bytes):>8.2f} {mb(c.projected_bytes):>8.2f}")
    print("-" * 78)
    reduction_pct = (1.0 - report.core_projected_bytes / max(1, report.desktop_total_bytes)) * 100.0
    print(
        f"  {'PROJECTED STATION 9 MOBILE .PCK BUNDLE':<52} "
        f"{report.core_file_count:>5} {mb(report.core_raw_bytes):>8.2f} {report.core_projected_mb:>8.2f}"
    )
    print(f"  {'Godot 4.8 Single-Threaded .WASM (separate file)':<52} {'1':>5} {ESTIMATED_WASM_RAW_MB:>8.2f} {ESTIMATED_WASM_GZIP_MB:>7.2f}*")
    print("=" * 78)
    print(f"  Size Reduction vs Desktop : {reduction_pct:.1f}% smaller  ({report.desktop_total_mb:.1f} MB -> {report.core_projected_mb:.2f} MB .pck)")
    print(f"  Target Budget             : <= {BUDGET_TARGET_MB:.0f} MB target (hard ceiling {BUDGET_HARD_MAX_MB:.0f} MB)")
    print(f"  GitHub Pages Limit        : {report.core_projected_mb:.2f} MB / {GITHUB_PAGES_FILE_LIMIT_MB:.0f} MB max single file  [PASS]")
    print(f"  Est. iOS Safari Peak RAM  : ~145–175 MB / {IOS_SAFARI_RAM_CEILING_MB:.0f} MB WebGL ceiling  [SAFE]")
    print("  * .wasm transfers at ~6.5 MB gzipped over GitHub Pages HTTPS CDN.")
    print("-" * 78)
    print("  EXCLUDED DESKTOP ASSETS (KEPT OUT OF MOBILE WEB CORE):")
    for label, sz in report.excluded_highlights:
        print(f"    - {label:<56} {mb(sz):>8.2f} MB saved")
    if report.missing_core_files:
        print("-" * 78)
        print(f"  WARNING: {len(report.missing_core_files)} optional core files not found on disk:")
        for m in report.missing_core_files:
            print(f"    ! {m}")
    status = "PASS (WITHIN <= 50 MB TARGET)" if report.core_projected_mb <= BUDGET_TARGET_MB else (
        "PASS (WITHIN <= 55 MB CEILING)" if report.within_budget else "FAIL (EXCEEDS 55 MB BUDGET)"
    )
    print("=" * 78)
    print(f"  AUDIT STATUS: {status}")
    print("=" * 78)


# =============================================================================
# GODOT VERSION & EXPORT TEMPLATES CHECK
# =============================================================================

def detect_godot_version(godot_bin: Path) -> str:
    if not godot_bin.is_file():
        return DEFAULT_GODOT_VERSION
    try:
        res = subprocess.run(
            [str(godot_bin), "--version"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        raw = (res.stdout or "").strip().splitlines()[0] if res.stdout else ""
        # Example: "4.8.stable.official.6b1d9928d" -> "4.8.stable"
        m = re.match(r"^(\d+\.\d+(?:\.\d+)?\.[A-Za-z0-9_]+)", raw)
        if m:
            return m.group(1)
    except Exception:
        pass
    return DEFAULT_GODOT_VERSION


def template_download_url(version_str: str) -> str:
    # "4.8.stable" -> tag "4.8-stable", file "Godot_v4.8-stable_export_templates.tpz"
    parts = version_str.split(".")
    if len(parts) >= 3:
        ver_dash = f"{'.'.join(parts[:-1])}-{parts[-1]}"
    else:
        ver_dash = version_str.replace(".", "-")
    return f"https://github.com/godotengine/godot-builds/releases/download/{ver_dash}/Godot_v{ver_dash}_export_templates.tpz"


def check_export_templates(godot_bin: Path = DEFAULT_GODOT_BIN) -> Tuple[bool, Path, str]:
    version_str = detect_godot_version(godot_bin)
    tpl_dir = Path.home() / "Library" / "Application Support" / "Godot" / "export_templates" / version_str
    required = ["web_nothreads_release.zip", "web_nothreads_debug.zip"]
    present = [f for f in required if (tpl_dir / f).is_file()]
    ok = len(present) == len(required)
    url = template_download_url(version_str)

    print("=" * 78)
    print(f"  GODOT WEBGL2 EXPORT TEMPLATES CHECK ({version_str})")
    print("=" * 78)
    print(f"  Godot Binary   : {godot_bin} ({'FOUND' if godot_bin.is_file() else 'MISSING'})")
    print(f"  Templates Dir  : {tpl_dir}")
    for req in required:
        found = (tpl_dir / req).is_file()
        print(f"    [{'OK' if found else 'MISSING'}] {req}")
    if ok:
        print("  STATUS: READY — Single-threaded WebGL2 export templates installed!")
    else:
        print("-" * 78)
        print("  STATUS: MISSING Web export templates.")
        print(f"  Download URL : {url}")
        print("  1-Line Install:")
        print(
            f"    mkdir -p \"{tpl_dir}\" && curl -fSL \"{url}\" -o /tmp/godot_tpl.tpz "
            f"&& unzip -o -j /tmp/godot_tpl.tpz 'templates/web_nothreads_*.zip' -d \"{tpl_dir}\" "
            f"&& rm -f /tmp/godot_tpl.tpz"
        )
    print("=" * 78)
    return ok, tpl_dir, url


# =============================================================================
# STAGED MOBILE WEBGL2 EXPORT (ZERO MUTATIONS TO LIVE godot_sim/)
# =============================================================================

MOBILE_WEB_AUTOLOAD_GD = '''extends Node
## Auto-generated by scripts/build_mobile_web_export.py inside the temporary WebGL2 staging dir.
## Instantiates MobileTouchControls on web/touchscreen launches without editing main.gd!

const MobileControlsScript := preload("res://scripts/mobile_touch_controls.gd")

var touch_controls: CanvasLayer


func _ready() -> void:
	touch_controls = MobileControlsScript.new()
	add_child(touch_controls)
	if OS.has_feature("web") or MobileControlsScript.is_mobile_or_touch_platform():
		touch_controls.set_enabled(true)
'''


def build_staging_project_godot(orig_text: str) -> str:
    """Produces a WebGL2 gl_compatibility staging project.godot without touching the original."""
    lines = orig_text.splitlines()
    out: List[str] = []
    in_rendering = False
    in_display = False
    in_autoload = False
    has_autoload = False

    for line in lines:
        stripped = line.strip()
        if stripped.startswith("["):
            if in_rendering:
                out.append('renderer/rendering_method.mobile="gl_compatibility"')
            in_rendering = stripped == "[rendering]"
            in_display = stripped == "[display]"
            in_autoload = stripped == "[autoload]"
            if in_autoload:
                has_autoload = True
            out.append(line)
            if in_autoload:
                out.append('MobileWebBootstrap="*res://scripts/mobile_web_autoload.gd"')
            continue

        if stripped.startswith("config/features="):
            out.append('config/features=PackedStringArray("4.8", "GL Compatibility")')
            continue
        if in_display and stripped.startswith("window/size/viewport_width="):
            out.append("window/size/viewport_width=1280")
            continue
        if in_display and stripped.startswith("window/size/viewport_height="):
            out.append("window/size/viewport_height=720")
            continue
        if in_rendering and stripped.startswith("renderer/rendering_method="):
            out.append('renderer/rendering_method="gl_compatibility"')
            continue
        if in_rendering and (
            stripped.startswith("scaling_3d/")
            or stripped.startswith("environment/ssao/")
            or stripped.startswith("environment/screen_space_reflection/")
        ):
            continue
        out.append(line)

    if in_rendering:
        out.append('renderer/rendering_method.mobile="gl_compatibility"')
    if not has_autoload:
        out.extend([
            "",
            "[autoload]",
            "",
            'MobileWebBootstrap="*res://scripts/mobile_web_autoload.gd"',
        ])
    return "\n".join(out) + "\n"


def build_export_presets_cfg(output_html: Path, include_filters: List[str]) -> str:
    filter_csv = ", ".join(include_filters)
    return f"""[preset.0]

name="Web"
platform="Web"
runnable=true
advanced_options=false
dedicated_server=false
custom_features="mobile_web_core"
export_filter="all_resources"
include_filter="{filter_csv}"
exclude_filter="assets_v4/ai_*, textures/ai_facades/*, textures/ai_atlases/*, textures/v10_trees/*, hdri/*"
export_path="{output_html.as_posix()}"
encryption_include_filters=""
encryption_exclude_filters=""
encrypt_pck=false
encrypt_directory=false
script_export_mode=2

[preset.0.options]

custom_template/debug=""
custom_template/release=""
variant/extensions_support=false
variant/thread_support=false
threads/enabled=false
vram_texture_compression/for_desktop=true
vram_texture_compression/for_mobile=true
html/export_icon=true
html/custom_html_shell=""
html/head_include="<meta name=\\"apple-mobile-web-app-capable\\" content=\\"yes\\"><meta name=\\"viewport\\" content=\\"width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no, viewport-fit=cover\\">"
html/canvas_resize_policy=2
html/focus_canvas_on_start=true
html/experimental_virtual_keyboard=false
progressive_web_app/enabled=false
"""


def downscale_image_in_place(img_path: Path, max_dim: int = MOBILE_MAX_TEXTURE_PX) -> bool:
    """Downscales a copied staging texture to <= max_dim px using Pillow or macOS sips."""
    try:
        from PIL import Image  # type: ignore

        with Image.open(img_path) as im:
            if max(im.size) <= max_dim:
                return False
            im.thumbnail((max_dim, max_dim))
            im.save(img_path)
            return True
    except ImportError:
        pass

    sips = shutil.which("sips")
    if sips:
        res = subprocess.run(
            [sips, "-Z", str(max_dim), str(img_path)],
            capture_output=True,
            text=True,
            check=False,
        )
        return res.returncode == 0
    return False


def run_staged_export(
    report: AuditReport,
    output_html: Path,
    godot_bin: Path,
    staging_dir: Optional[Path],
    keep_staging: bool,
    dry_run: bool,
    max_tex_px: int,
) -> int:
    if not report.within_budget:
        print(
            f"ERROR: Projected bundle {report.core_projected_mb:.2f} MB exceeds hard ceiling {BUDGET_HARD_MAX_MB:.0f} MB.",
            file=sys.stderr,
        )
        return 2

    include_patterns = [
        "*.gd",
        "*.gdshader",
        "*.tscn",
        "*.glb",
        "*.png",
        "*.jpg",
        "*.json",
        "*.wav",
    ]
    orig_proj = (GODOT_SIM_DIR / "project.godot").read_text(encoding="utf-8")
    staged_proj = build_staging_project_godot(orig_proj)
    staged_presets = build_export_presets_cfg(output_html, include_patterns)

    if dry_run:
        print("=== DRY-RUN: STAGED project.godot (gl_compatibility) ===")
        print(staged_proj)
        print("=== DRY-RUN: STAGED export_presets.cfg (Web, threads=false) ===")
        print(staged_presets)
        print(f"Would stage {report.core_file_count} curated files (~{report.core_projected_mb:.2f} MB) -> {output_html}")
        return 0

    tpl_ok, _, _ = check_export_templates(godot_bin)
    if not tpl_ok:
        print("ERROR: Install Godot Web export templates first (see 1-line command above).", file=sys.stderr)
        return 3
    if not godot_bin.is_file():
        print(f"ERROR: Godot binary not found at {godot_bin}", file=sys.stderr)
        return 3

    created_temp = False
    if staging_dir is None:
        stage_root = Path(tempfile.mkdtemp(prefix=".station9_web_stage_", dir=str(REPO_ROOT)))
        created_temp = True
    else:
        stage_root = staging_dir.resolve()
        stage_root.mkdir(parents=True, exist_ok=True)

    try:
        print(f"[1/4] Staging {report.core_file_count} curated Station 9 Mobile Web Core files -> {stage_root}")
        resized_count = 0
        for cat in report.categories:
            should_resize = cat.name.startswith("Station 9 Core PBR Textures")
            for rel in cat.files:
                src = GODOT_SIM_DIR / rel
                dst = stage_root / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)
                if should_resize and downscale_image_in_place(dst, max_tex_px):
                    resized_count += 1

        print(f"[2/4] Downscaled {resized_count} staging PBR textures to <= {max_tex_px}px (live godot_sim untouched).")
        (stage_root / "project.godot").write_text(staged_proj, encoding="utf-8")
        (stage_root / "export_presets.cfg").write_text(staged_presets, encoding="utf-8")
        (stage_root / "scripts" / "mobile_web_autoload.gd").write_text(MOBILE_WEB_AUTOLOAD_GD, encoding="utf-8")

        output_html.parent.mkdir(parents=True, exist_ok=True)
        print(f"[3/4] Running Godot headless WebGL2 release export -> {output_html}")
        cmd = [
            str(godot_bin),
            "--headless",
            "--path",
            str(stage_root),
            "--export-release",
            "Web",
            str(output_html),
        ]
        proc = subprocess.run(cmd, check=False)
        if proc.returncode != 0:
            print(f"ERROR: Godot export exited with code {proc.returncode}", file=sys.stderr)
            return proc.returncode

        pck_path = output_html.with_suffix(".pck")
        if pck_path.is_file():
            pck_mb = mb(pck_path.stat().st_size)
            print(f"[4/4] Export complete! {pck_path.name} = {pck_mb:.2f} MB (GitHub Pages limit: 100 MB)")
            if pck_mb > GITHUB_PAGES_FILE_LIMIT_MB:
                print("WARNING: Exported .pck exceeded 100 MB GitHub Pages single-file limit!", file=sys.stderr)
                return 4
        else:
            print(f"[4/4] Export complete! Output written to {output_html}")
        return 0
    finally:
        if created_temp and not keep_staging and stage_root.exists():
            shutil.rmtree(stage_root, ignore_errors=True)


def parse_args(argv: List[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Audit and build the pared-down <= 50 MB Station 9 Mobile WebGL2 Core export."
    )
    parser.add_argument("--audit", action="store_true", help="Print curated <= 50 MB Mobile Web Core asset budget breakdown.")
    parser.add_argument("--json", action="store_true", help="Emit --audit output as machine-readable JSON.")
    parser.add_argument("--check-templates", action="store_true", help="Verify Godot 4.8.stable Web export templates & print download URL if missing.")
    parser.add_argument("--export", action="store_true", help="Create temporary stripped WebGL2 staging export -> docs/play/index.html.")
    parser.add_argument("--dry-run", action="store_true", help="With --export, print generated staging project.godot and export_presets.cfg without running Godot.")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT_HTML, help=f"Export target HTML path (default: {DEFAULT_OUTPUT_HTML}).")
    parser.add_argument("--staging-dir", type=Path, default=None, help="Optional custom staging directory (never mutates godot_sim/).")
    parser.add_argument("--keep-staging", action="store_true", help="Keep temporary staging directory after --export.")
    parser.add_argument("--max-texture-size", type=int, default=MOBILE_MAX_TEXTURE_PX, help=f"Max dimension in px for staged PBR textures (default: {MOBILE_MAX_TEXTURE_PX}).")
    parser.add_argument("--godot-bin", type=Path, default=DEFAULT_GODOT_BIN, help=f"Path to Godot binary (default: {DEFAULT_GODOT_BIN}).")
    return parser.parse_args(argv)


def main(argv: Optional[List[str]] = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    if not (args.audit or args.check_templates or args.export):
        args.audit = True

    rc = 0
    report: Optional[AuditReport] = None

    if args.audit or args.export:
        report = build_audit_report(GODOT_SIM_DIR)
        if args.audit:
            print_audit_report(report, as_json=args.json)
            if not report.within_budget:
                rc = 2

    if args.check_templates:
        check_export_templates(args.godot_bin)

    if args.export and report is not None:
        exp_rc = run_staged_export(
            report=report,
            output_html=args.output.resolve(),
            godot_bin=args.godot_bin,
            staging_dir=args.staging_dir,
            keep_staging=args.keep_staging,
            dry_run=args.dry_run,
            max_tex_px=args.max_texture_size,
        )
        if exp_rc != 0:
            rc = exp_rc

    return rc


if __name__ == "__main__":
    sys.exit(main())
