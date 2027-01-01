#!/usr/bin/env python3
"""
V14-A4: Portland Fire Station 9 & FMA 09 — Mobile Lite PWA (`assets_mobile/`), Full 4 km WebGL2
Exporter & Native iOS Metal Budget Auditor
===========================================================================================

Supports both:
  A) Ultra-Lean Mobile Lite PWA (`--export-lite`, `--audit` -> `docs/play/lite/index.html`):
     - Bundles `res://scenes/mobile_lite_main.tscn`, `godot_sim/assets_mobile/` (11 decimated
       mobile hero GLBs + `portland_800m_mobile.glb` + `portland_800m_mobile_data.json`, with
       safe fallback to minimal `assets_v4/` if `assets_mobile/` is absent), and core mobile
       GDScripts (`mobile_lite_main.gd`, `mobile_touch_controls.gd`, `mobile_perf_tier.gd`,
       `pump_panel_controller.gd`, `radial_wheel_and_gamepad.gd`, `siren_audio.gd`).
     - Uses `scripts/mobile_safari_shell.html` (V14-A5 custom Safari boot shell) when present,
       injecting `{{GODOT_CONFIG_JSON}}`, `{{PCK_BYTES}}`, `{{WASM_BYTES}}`, `{{BUILD_VERSION}}`,
       and `{{BUILD_DESC}}`, with a clean inline fallback if absent.
     - Enforces strict `<= 55.0 MB` `.pck` and `<= 80.0 MB` total PWA budgets for fast iPhone
       Safari load times and low WebGL2 RAM footprint.
  B) Native iOS Metal IPA Inventory & Size Auditor (`--audit-ios`):
     - Reports exact `assets_mobile/` + iOS Metal ASTC/ETC2 + Godot ARM64 runtime budget (< 350 MB).
  C) Full 4 km x 4 km Desktop WebGL2 GitHub Pages Exporter (`--export` -> `docs/play/index.html`):
     - Unchanged full-city staging pipeline with `<= 48 MB` ReadableStream `.pck` chunking.

Usage:
  python3 scripts/build_mobile_web_export.py --audit
  python3 scripts/build_mobile_web_export.py --audit-ios
  python3 scripts/build_mobile_web_export.py --export-lite
  python3 scripts/build_mobile_web_export.py --check-templates
  python3 scripts/build_mobile_web_export.py --export
"""

from __future__ import annotations

import argparse
import glob
import gzip
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
GODOT_SIM_DIR = REPO_ROOT / "godot_sim"
ASSETS_MOBILE_DIR = GODOT_SIM_DIR / "assets_mobile"
DEFAULT_OUTPUT_HTML = REPO_ROOT / "docs" / "play" / "index.html"
DEFAULT_LITE_OUTPUT_HTML = REPO_ROOT / "docs" / "play" / "lite" / "index.html"
MOBILE_SAFARI_SHELL_TEMPLATE = REPO_ROOT / "scripts" / "mobile_safari_shell.html"
DEFAULT_GODOT_BIN = Path("/Applications/Godot.app/Contents/MacOS/Godot")
DEFAULT_GODOT_VERSION = "4.8.stable"
GITHUB_SAFE_MAX_MB = 94.0

# Strict V14 Mobile Lite PWA & Native iOS Metal budgets
LITE_MAX_PCK_MB = 55.0
LITE_MAX_TOTAL_PWA_MB = 80.0
IOS_MAX_IPA_MB = 350.0
EST_WEB_WASM_RAW_MB = 36.5
EST_WEB_WASM_GZ_MB = 11.5
EST_IOS_ARM64_RUNTIME_MB = 48.0

MOBILE_LITE_SCENES: List[str] = [
    "scenes/mobile_lite_main.tscn",
]

MOBILE_LITE_SCRIPTS: List[str] = [
    "scripts/mobile_lite_main.gd",
    "scripts/mobile_touch_controls.gd",
    "scripts/mobile_perf_tier.gd",
    "scripts/pump_panel_controller.gd",
    "scripts/radial_wheel_and_gamepad.gd",
    "scripts/siren_audio.gd",
]

# Auxiliary compact props still needed alongside `assets_mobile/` (total ~0.9 MB)
MOBILE_LITE_AUX_GLBS: List[str] = [
    "assets/station9_bay1_door.glb",
    "assets_v4/fire_hydrant_real.glb",
    "assets_v4/e9_water_nozzle.glb",
    "assets_v4/pfr_ny_roof_hook.glb",
    "assets_v4/v10_veh_trimet_bus.glb",
]

# Fallback minimal desktop GLBs used ONLY if `godot_sim/assets_mobile/` has not been generated yet
MOBILE_LITE_FALLBACK_GLBS: List[str] = [
    "assets/station9_hero.glb",
    "assets_v4/engine9_exterior_pierce.glb",
    "assets_v4/e9_pump_panel_aaa.glb",
    "assets_v4/v11_chief_c4_truck.glb",
    "assets_v4/v11_chief_c4_tray.glb",
    "assets_v4/v11_amr_ambulance.glb",
    "assets_v4/hero_firefighter_pfr.glb",
    "assets_v4/anim_pedestrian_casual.glb",
]

# Packed for the full game only. Left out of the Lite PWA unless one of its scripts or scenes names them (~0.6 MB of .pck)
MOBILE_LITE_ONLY_IF_REFERENCED: Set[str] = {
    "assets_mobile/v12_stryker_stretcher_mobile.glb",
    "assets_mobile/v12_holmatro_spreader_mobile.glb",
    "assets_mobile/v13_ppv_fan_mobile.glb",
    "audio/boec/pfbr_station9_tones.wav",
    "audio/engine9_diesel_idle.wav",
}

MOBILE_LITE_AUDIO_KEEP: List[str] = [
    "audio/boec/pfbr_station9_tones.wav",
    "audio/engine9_diesel_idle.wav",
]

# Lightweight type stubs written ONLY inside the temporary Mobile Lite staging directory so
# `pump_panel_controller.gd` parses cleanly without dragging 140 KB of heavy desktop scripts.
MOBILE_LITE_STAGING_STUBS: Dict[str, str] = {
    "scripts/engine9_controller.gd": (
        "class_name Engine9Controller\n"
        "extends CharacterBody3D\n"
        "var visual_pivot: Node3D = null\n"
    ),
    "scripts/engine9_cab_upgrade.gd": (
        "class_name Engine9CabUpgrade\n"
        "extends Node3D\n"
    ),
    "scripts/audio_manager.gd": (
        "class_name SimAudioManager\n"
        "extends Node\n"
    ),
}

# Legacy / desktop-only files excluded from the WebGL2 staging copy
EXCLUDED_GLBS: Set[str] = {
    "assets/buildings_inner_600m.glb",
    "assets/buildings_outer_fma9.glb",
    "assets/buildings_outer_roofs.glb",
    "assets/fma9_tactical.glb",
    "assets/fma9_trees.glb",
    "assets/station9_hero.glb",
    "assets/terrain_and_roads.glb",
    "assets_v4/powerlines_fma9_v8.glb",
    "assets_v4/tactical_v4.glb",
    "assets_v4/ai_hero_facades_v9.glb",
    # Desktop-only clutter GLBs skipped on WebGL2 for fast boot & iOS Safari RAM headroom
    "assets_v4/camp_dome_tent_blue.glb",
    "assets_v4/camp_dome_tent_green.glb",
    "assets_v4/camp_fire_ring.glb",
    "assets_v4/camp_seated_person.glb",
    "assets_v4/camp_shopping_cart.glb",
    "assets_v4/camp_tarp_shelter.glb",
    "assets_v4/camp_trash_pile.glb",
    "assets_v4/tabor_balustrade_lamp.glb",
    "assets_v4/tabor_basalt_outcrop.glb",
    "assets_v4/tabor_picnic_shelter.glb",
    "assets_v4/tabor_stone_bench.glb",
    "assets_v4/tabor_trail_sign.glb",
    "assets_v4/bin_compost_green.glb",
    "assets_v4/bin_garbage_gray.glb",
    "assets_v4/bin_recycle_blue.glb",
    "assets_v4/bbq_grill_charcoal.glb",
    "assets_v4/ac_condenser_unit.glb",
    "assets_v4/porch_chair_adirondack.glb",
    "assets_v4/potted_plant_terracotta.glb",
    "assets_v4/little_free_library.glb",
    "assets_v4/mailbox_porch_post.glb",
    "assets_v4/mailbox_usps_blue.glb",
    "assets_v4/trash_can_city.glb",
    "assets_v4/picnic_table_park.glb",
    "assets_v4/cafe_table_umbrella.glb",
    "assets_v4/dog_golden_retriever.glb",
    "assets_v4/dog_labrador_black.glb",
}

EXCLUDED_JSONS: Set[str] = {
    "data/living_city_props.json",
    "data/mt_tabor_park_hero.json",
    "data/portland_camps.json",
}

OPTIONAL_HEAVY_GLBS: List[str] = [
    "assets_v4/pbot_sidewalks_v4.glb",       # ~20 MB .scn (terrain_roads_v4 + roads_v7 already provide ground/curbs)
]

CORE_AUDIO_KEEP: Set[str] = {
    "audio/engine9_diesel_idle.wav",
    "audio/engine9_diesel_load.wav",
    "audio/boec/pfbr_station9_tones.wav",
    "audio/boec/boec_call_01.wav",
    "audio/boec/boec_call_02.wav",
    "audio/boec/boec_call_03.wav",
}


def mb(num_bytes: int) -> float:
    return num_bytes / (1024.0 * 1024.0)


def detect_godot_version(godot_bin: Path) -> str:
    if not godot_bin.is_file():
        return DEFAULT_GODOT_VERSION
    try:
        res = subprocess.run([str(godot_bin), "--version"], capture_output=True, text=True, timeout=10, check=False)
        raw = (res.stdout or "").strip().splitlines()[0] if res.stdout else ""
        m = re.match(r"^(\d+\.\d+(?:\.\d+)?\.[A-Za-z0-9_]+)", raw)
        if m:
            return m.group(1)
    except Exception:
        pass
    return DEFAULT_GODOT_VERSION


def template_download_url(version_str: str) -> str:
    parts = version_str.split(".")
    ver_dash = f"{'.'.join(parts[:-1])}-{parts[-1]}" if len(parts) >= 3 else version_str.replace(".", "-")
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
        print(f"    [{'OK' if (tpl_dir / req).is_file() else 'MISSING'}] {req}")
    print("  STATUS:", "READY — Single-threaded WebGL2 export templates installed!" if ok else f"MISSING ({url})")
    print("=" * 78)
    return ok, tpl_dir, url


def build_staging_project_godot(orig_text: str) -> str:
    """Produces a WebGL2 gl_compatibility staging project.godot without touching desktop godot_sim."""
    lines = orig_text.splitlines()
    out: List[str] = []
    in_rendering = False
    in_display = False

    for line in lines:
        stripped = line.strip()
        if stripped.startswith("["):
            if in_rendering:
                out.append('renderer/rendering_method.mobile="gl_compatibility"')
                out.append("lights_and_shadows/directional_shadow/size=1024")
                out.append("lights_and_shadows/directional_shadow/soft_shadow_filter_quality=1")
            in_rendering = stripped == "[rendering]"
            in_display = stripped == "[display]"
            out.append(line)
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
            or stripped.startswith("lights_and_shadows/directional_shadow/")
            or stripped.startswith("anti_aliasing/")
        ):
            continue
        out.append(line)

    if in_rendering:
        out.append('renderer/rendering_method.mobile="gl_compatibility"')
        out.append("lights_and_shadows/directional_shadow/size=1024")
        out.append("lights_and_shadows/directional_shadow/soft_shadow_filter_quality=1")
    return "\n".join(out) + "\n"


CUSTOM_HTML_SHELL = r"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no, viewport-fit=cover" />
  <meta name="apple-mobile-web-app-capable" content="yes" />
  <meta name="apple-mobile-web-app-status-bar-style" content="black-translucent" />
  <meta name="theme-color" content="#0d1014" />
  <title>$GODOT_PROJECT_NAME</title>
  <style>
    :root { color-scheme: dark; }
    html, body {
      margin: 0; padding: 0; width: 100%; height: 100%;
      overflow: hidden; background: #0d1014; color: #e6e6e6;
      font-family: system-ui, -apple-system, BlinkMacSystemFont, sans-serif;
      overscroll-behavior: none;
      touch-action: none; -webkit-user-select: none; user-select: none;
      -webkit-touch-callout: none; -webkit-tap-highlight-color: transparent;
    }
    #canvas {
      display: block; width: 100%; height: 100%;
      outline: none; touch-action: none; background: #10151d;
    }
    /* Linux dmesg-style full-bleed boot console (inspired by portlandoregon.wtf) */
    #loading {
      position: fixed; inset: 0; z-index: 60;
      background: #0d1014;
      display: flex; flex-direction: column; align-items: center; justify-content: flex-start;
      gap: 0.65rem;
      padding: max(1.1rem, env(safe-area-inset-top)) 1rem max(1rem, env(safe-area-inset-bottom));
      box-sizing: border-box; overflow: hidden;
      transition: opacity 0.4s ease;
    }
    #loading.hidden { opacity: 0; pointer-events: none; visibility: hidden; }
    #loading::before {
      content: ""; position: absolute; inset: 0; z-index: -2;
      background: url("../media/showcase/11_aerial_4km_portland_fma09.jpg") center / cover no-repeat;
      filter: brightness(0.75) saturate(0.92);
    }
    #loading::after {
      content: ""; position: absolute; inset: 0; z-index: -1;
      background: linear-gradient(to bottom, rgba(8, 10, 14, 0.80) 0%, rgba(8, 10, 14, 0.56) 48%, rgba(8, 10, 14, 0.84) 100%);
    }
    #bootbar {
      width: min(100%, 62rem);
      display: flex; align-items: center; gap: 0.6rem; flex-wrap: wrap;
    }
    .spinner {
      width: 14px; height: 14px; border-radius: 50%;
      border: 2px solid rgba(255, 255, 255, 0.22);
      border-top-color: #7fd487;
      animation: spin 0.85s linear infinite;
      flex-shrink: 0;
    }
    @keyframes spin { to { transform: rotate(360deg); } }
    #bootbar h1 {
      flex: 1 1 auto; margin: 0;
      font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
      font-size: 0.86rem; font-weight: 700; letter-spacing: 0.04em;
      color: #eef3fa;
      text-shadow: 0 1px 6px rgba(0, 0, 0, 0.95);
    }
    #bootbar button, #bootbar a {
      font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
      font-size: 0.72rem; padding: 0.28rem 0.68rem; border-radius: 999px;
      border: 1px solid rgba(230, 238, 250, 0.22);
      background: rgba(10, 13, 18, 0.62); color: #cdd6e4;
      text-decoration: none; cursor: pointer;
      backdrop-filter: blur(6px); -webkit-backdrop-filter: blur(6px);
    }
    #bootbar button:hover, #bootbar a:hover { background: rgba(30, 38, 50, 0.82); }
    #progwrap {
      width: min(100%, 62rem); height: 5px; border-radius: 999px;
      background: rgba(255, 255, 255, 0.12); overflow: hidden;
    }
    #progfill {
      height: 100%; width: 3%; border-radius: 999px;
      background: linear-gradient(90deg, #e12d39 0%, #f0b45c 55%, #7fd487 100%);
      transition: width 0.16s ease;
    }
    #bootcrash {
      display: none; width: min(100%, 62rem); box-sizing: border-box;
      padding: 0.55rem 0.75rem; border-radius: 8px;
      background: rgba(185, 28, 28, 0.32); border: 1px solid rgba(255, 125, 112, 0.55);
      color: #ffd6d1; font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
      font-size: 0.72rem; line-height: 1.45; white-space: pre-wrap;
    }
    #bootlog {
      width: min(100%, 62rem); flex: 1 1 auto; min-height: 0;
      overflow-y: auto; overflow-x: hidden;
      margin: 0; padding: 0.2rem 0; box-sizing: border-box;
      color: #c2cddc;
      font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
      font-size: 0.72rem; line-height: 1.52;
      white-space: pre-wrap; overflow-wrap: anywhere;
      -webkit-overflow-scrolling: touch;
      text-shadow: 0 1px 5px rgba(0, 0, 0, 0.96), 0 0 16px rgba(0, 0, 0, 0.80);
      scrollbar-width: none;
    }
    #bootlog::-webkit-scrollbar { display: none; }
    #bootlog > div { animation: linein 0.28s ease both; }
    @keyframes linein {
      from { opacity: 0; transform: translateY(0.25rem); }
      to { opacity: 1; transform: none; }
    }
    #bootlog .l-ok { color: #7fd487; }
    #bootlog .l-warn { color: #f0b45c; }
    #bootlog .l-fail { color: #ff7d70; }
    #dmesgToggle {
      position: fixed; top: max(6px, env(safe-area-inset-top)); left: 50%;
      transform: translateX(-50%); z-index: 70;
      display: none;
      font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
      font-size: 0.68rem; padding: 0.22rem 0.62rem; border-radius: 999px;
      border: 1px solid rgba(127, 212, 135, 0.38);
      background: rgba(10, 14, 20, 0.68); color: #b8e8be;
      cursor: pointer;
    }
  </style>
  $GODOT_HEAD_INCLUDE
</head>
<body>
  <canvas id="canvas">Your browser does not support WebGL2 HTML5 canvas.</canvas>
  <button id="dmesgToggle" type="button">dmesg</button>

  <div id="loading">
    <div id="bootbar">
      <div class="spinner" id="bootSpin"></div>
      <h1>pf&amp;r-station9-fma09 :: webgl2 boot</h1>
      <button id="copylog" type="button">Copy Log</button>
      <a href="../index.html">← Showcase</a>
    </div>
    <div id="progwrap"><div id="progfill"></div></div>
    <div id="bootcrash"></div>
    <div id="bootlog" role="log" aria-live="polite"></div>
  </div>

  <script>
    // Cap DPR before Godot initializes so iPhone 3x Retina renders at crisp 1x/1.25x instead of 3M+ pixels
    (function () {
      const rawDpr = window.devicePixelRatio || 1;
      const isMobile = /Mobi|Android|iPhone|iPad/i.test(navigator.userAgent);
      const capped = Math.min(rawDpr, isMobile ? 1.0 : 1.25);
      try {
        Object.defineProperty(window, 'devicePixelRatio', { get: () => capped, configurable: true });
      } catch (_e) {}
      window.__RAW_DPR = rawDpr;
      window.__CAPPED_DPR = capped;
    })();
  </script>
  <script src="$GODOT_URL"></script>
  <script>
    const STORE_KEY = 'station9:bootlog:v1';
    const t0 = performance.now();
    const logEl = document.getElementById('bootlog');
    const crashEl = document.getElementById('bootcrash');
    const loadingEl = document.getElementById('loading');
    const progFill = document.getElementById('progfill');
    const copyBtn = document.getElementById('copylog');
    const dmesgBtn = document.getElementById('dmesgToggle');
    const bootLines = [];
    let bootFinished = false;

    function stamp(ms) {
      return '[' + (ms / 1000).toFixed(3).padStart(9) + ']';
    }
    function persistLog() {
      try {
        sessionStorage.setItem(STORE_KEY, JSON.stringify({ lines: bootLines.slice(-140), finished: bootFinished }));
      } catch (_e) {}
    }
    function logLine(text, level) {
      level = level || 'info';
      const s = stamp(performance.now() - t0) + ' ' + text;
      bootLines.push(s);
      const div = document.createElement('div');
      div.className = 'l-' + level;
      div.textContent = s;
      logEl.appendChild(div);
      logEl.scrollTop = logEl.scrollHeight;
      persistLog();
      if (level === 'fail') console.error(s);
      else if (level === 'warn') console.warn(s);
      else console.log(s);
    }

    // Check if previous boot died mid-load (e.g. iOS Safari silent OOM tab reload!)
    try {
      const prevRaw = sessionStorage.getItem(STORE_KEY);
      if (prevRaw) {
        const prev = JSON.parse(prevRaw);
        if (prev && !prev.finished && prev.lines && prev.lines.length > 0) {
          const last = prev.lines[prev.lines.length - 1];
          crashEl.style.display = 'block';
          crashEl.textContent = 'PREVIOUS BOOT TERMINATED EARLY (possible iOS Safari OOM reload)\nLast line reached: ' + last;
          logLine('prev boot died at: ' + last, 'warn');
        }
      }
    } catch (_e) {}
    persistLog();

    copyBtn.addEventListener('click', () => {
      const txt = bootLines.join('\n');
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(txt).then(() => { copyBtn.textContent = 'Copied!'; setTimeout(() => copyBtn.textContent = 'Copy Log', 1500); }).catch(() => {});
      }
    });
    dmesgBtn.addEventListener('click', () => {
      const showing = !loadingEl.classList.contains('hidden');
      loadingEl.classList.toggle('hidden', showing);
      dmesgBtn.textContent = showing ? 'dmesg' : 'hide log';
    });

    window.addEventListener('error', (ev) => {
      logLine('UNCAUGHT ERROR: ' + (ev.message || ev.error || 'unknown'), 'fail');
    });
    window.addEventListener('unhandledrejection', (ev) => {
      logLine('UNHANDLED REJECTION: ' + (ev.reason && ev.reason.message ? ev.reason.message : String(ev.reason)), 'fail');
    });
    document.getElementById('canvas').addEventListener('webglcontextlost', () => {
      logLine('WEBGL CONTEXT LOST (browser reclaimed GPU memory)', 'fail');
      loadingEl.classList.remove('hidden');
      crashEl.style.display = 'block';
      crashEl.textContent = 'WebGL2 context lost — tap Copy Log to report or reload.';
    });
    const _origConErr = console.error.bind(console);
    console.error = function (...args) {
      _origConErr(...args);
      const s = args.map(a => (a && a.stack) ? a.stack : String(a)).join(' ');
      if (s && !s.startsWith('[')) {
        logLine('console.error: ' + s, 'fail');
      }
    };

    // Probe device & WebGL2 capabilities before touching network
    logLine('kernel: Portland Fire Station 9 & FMA 09 (Godot 4.8 WebGL2 + Jolt)', 'ok');
    logLine('ua: ' + navigator.userAgent);
    logLine('hw: cpu=' + (navigator.hardwareConcurrency || '?') + ' · ramHint=' + (navigator.deviceMemory ? navigator.deviceMemory + 'GB' : 'hidden') + ' · screen=' + window.innerWidth + 'x' + window.innerHeight + ' · dpr=' + window.__RAW_DPR + '->' + window.__CAPPED_DPR);
    (function probeGL() {
      try {
        const cv = document.createElement('canvas');
        const gl = cv.getContext('webgl2');
        if (!gl) {
          logLine('webgl2: UNAVAILABLE (check Safari Lockdown Mode / WebGL2 setting)', 'fail');
          return;
        }
        const dbg = gl.getExtension('WEBGL_debug_renderer_info');
        const ren = dbg ? gl.getParameter(dbg.UNMASKED_RENDERER_WEBGL) : gl.getParameter(gl.RENDERER);
        const maxTex = gl.getParameter(gl.MAX_TEXTURE_SIZE);
        logLine('webgl2: OK · gpu="' + ren + '" · maxTex=' + maxTex, 'ok');
        const lose = gl.getExtension('WEBGL_lose_context');
        if (lose) lose.loseContext();
      } catch (e) {
        logLine('webgl2 probe failed: ' + e, 'fail');
      }
    })();

    const GODOT_CONFIG = $GODOT_CONFIG;
    GODOT_CONFIG.ensureCrossOriginIsolationHeaders = false;
    GODOT_CONFIG.onExit = function (code) {
      logLine('godot onExit(' + code + ')', code === 0 ? 'info' : 'fail');
    };
    GODOT_CONFIG.onPrint = function (...args) {
      const msg = args.join(' ').trim();
      if (!msg) return;
      if (msg.indexOf('[BOOT_READY]') !== -1) {
        logLine(msg, 'ok');
        bootFinished = true;
        persistLog();
        progFill.style.width = '100%';
        setTimeout(() => {
          loadingEl.classList.add('hidden');
          dmesgBtn.style.display = 'inline-block';
        }, 280);
      } else if (msg.indexOf('[BOOT]') !== -1 || msg.indexOf('[PASS]') !== -1) {
        logLine(msg, 'ok');
      } else {
        logLine('godot: ' + msg);
      }
    };
    GODOT_CONFIG.onPrintError = function (...args) {
      const msg = args.join(' ').trim();
      if (!msg) return;
      const lvl = msg.toLowerCase().indexOf('warning') !== -1 ? 'warn' : 'fail';
      logLine('godot-err: ' + msg, lvl);
    };
    // __PCK_STREAM_SHIM__
    const engine = new Engine(GODOT_CONFIG);

    function revealFail(err) {
      const m = (err && err.message) ? err.message : String(err);
      logLine('FATAL: ' + m, 'fail');
      crashEl.style.display = 'block';
      crashEl.textContent = 'WebGL2 boot failed: ' + m;
    }

    if (!Engine.isWebGLAvailable()) {
      revealFail('WebGL2 is not available in this browser.');
    } else {
      let lastPctLogged = -10;
      logLine('net: starting WASM + chunked PCK stream ...');
      engine.startGame({
        onProgress: function (current, total) {
          if (total > 0) {
            const pct = Math.min(99, Math.round((current / total) * 100));
            progFill.style.width = Math.max(4, Math.round(pct * 0.80)) + '%';
            if (pct >= lastPctLogged + 20 || pct === 99) {
              lastPctLogged = pct;
              logLine('net: downloaded ' + (current / 1048576).toFixed(1) + ' / ' + (total / 1048576).toFixed(1) + ' MB (' + pct + '%)');
            }
          }
        }
      }).then(() => {
        progFill.style.width = '88%';
        logLine('wasm: Godot 4.8 runtime initialized — booting Station 9 scene ...', 'ok');
        // Safety fallback if [BOOT_READY] wasn't printed within 90s
        setTimeout(() => {
          if (!bootFinished) {
            logLine('watchdog: scene still running after 90s — revealing canvas (tap dmesg to inspect)', 'warn');
            bootFinished = true;
            persistLog();
            loadingEl.classList.add('hidden');
            dmesgBtn.style.display = 'inline-block';
          }
        }, 90000);
      }).catch(revealFail);
    }
  </script>
</body>
</html>
"""


def build_export_presets_cfg(output_html: Path, shell_path: Path) -> str:
    return f"""[preset.0]

name="Web"
platform="Web"
runnable=true
advanced_options=false
dedicated_server=false
custom_features="web_full_city"
export_filter="all_resources"
include_filter="*.gd, *.gdshader, *.tscn, *.glb, *.png, *.jpg, *.jpeg, *.json, *.wav, *.ogg"
exclude_filter="hdri/*, splats/*.ply, splats/*.splat"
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
html/export_icon=false
html/custom_html_shell="{shell_path.as_posix()}"
html/head_include=""
html/canvas_resize_policy=2
html/focus_canvas_on_start=true
html/experimental_virtual_keyboard=false
html/ensure_cross_origin_isolation_headers=false
progressive_web_app/enabled=false
"""


def collect_referenced_assets(sim_dir: Path, include_sidewalks: bool) -> List[str]:
    """Collects every active V11 script, shader, scene, GLB, texture, JSON, and core audio file."""
    files: List[str] = []
    skip_glbs = set(EXCLUDED_GLBS)
    if not include_sidewalks:
        skip_glbs.update(OPTIONAL_HEAVY_GLBS)

    for root, dirs, filenames in os.walk(sim_dir):
        dirs[:] = [
            d for d in sorted(dirs)
            if not d.startswith(".")
            and not (Path(root).relative_to(sim_dir) == Path("textures") and d in ("ai_facades",))
            and not (Path(root) == sim_dir and d in ("hdri", "splats", "assets_mobile"))
        ]
        for fn in sorted(filenames):
            if fn.startswith(".") or fn.endswith((".import", ".uid", ".log", ".tmp", ".DS_Store")):
                continue
            p = Path(root) / fn
            rel = p.relative_to(sim_dir).as_posix()

            if rel == "project.godot" or rel == "export_presets.cfg":
                continue
            # Skip extracted GLB PNG duplicates inside assets_v4/ (Godot re-extracts fresh compressed ones from GLB!)
            if rel.startswith("assets_v4/") and p.suffix.lower() in (".png", ".jpg", ".jpeg"):
                continue
            if rel in skip_glbs or rel in EXCLUDED_JSONS:
                continue
            # Skip unused legacy assets/ except station9_bay1_door.glb and engine9 wheel/body/steering
            if rel.startswith("assets/") and rel not in (
                "assets/station9_bay1_door.glb",
                "assets/engine9_body.glb",
                "assets/engine9_wheel.glb",
                "assets/engine9_steering_wheel.glb",
            ):
                continue
            # Keep only core WAV audio to stay crisp & lean for web
            if rel.startswith("audio/") and rel not in CORE_AUDIO_KEEP:
                continue
            # Keep only JSONs, scripts, shaders, scenes, GLBs, and textures
            if p.suffix.lower() not in (".gd", ".gdshader", ".tscn", ".tres", ".glb", ".png", ".jpg", ".jpeg", ".json", ".wav", ".ogg"):
                continue
            files.append(rel)
    return files


def optimize_staging_imports(stage_root: Path, max_tex_px: int, atlas_max_px: int, quality: float) -> int:
    """Rewrites every staging texture .import to Lossy WebP with size limits so .pck fits under 94 MB."""
    updated = 0
    for imp in stage_root.rglob("*.import"):
        try:
            txt = imp.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        if 'importer="texture"' not in txt:
            continue
        rel = imp.relative_to(stage_root).as_posix().lower()
        # Keep crisp readability on UI decals, vehicle liveries, signs & AI building atlases
        if "ai_atlases" in rel or "ai_city_facades_v10" in rel or "terrain_roads_v4" in rel:
            lim = atlas_max_px
            qual = max(quality, 0.72)
        elif any(k in rel for k in ("pfr_c4", "amr_", "ppb_", "trimet_", "dash_gauges", "mdt_cad", "pbot_signs", "pbot_stencils", "emblem", "chevron", "shield", "plate_")):
            lim = 512
            qual = 0.78
        elif "_normal" in rel or "normal." in rel:
            lim = min(max_tex_px, 256)
            qual = 0.65
        else:
            lim = max_tex_px
            qual = quality

        # Force Lossy WebP compression (`compress/mode=1`) which shrinks PNGs 6x-15x inside WebGL2 .pck!
        new_txt = re.sub(r"^compress/mode=\d+", "compress/mode=1", txt, flags=re.M)
        new_txt = re.sub(r"^compress/lossy_quality=[0-9.]+", f"compress/lossy_quality={qual:.2f}", new_txt, flags=re.M)
        new_txt = re.sub(r"^process/size_limit=\d+", f"process/size_limit={lim}", new_txt, flags=re.M)
        new_txt = re.sub(r"^mipmaps/generate=(true|false)", "mipmaps/generate=true", new_txt, flags=re.M)
        if new_txt != txt:
            imp.write_text(new_txt, encoding="utf-8")
            updated += 1
    return updated


def run_staged_export(
    output_html: Path,
    godot_bin: Path,
    include_sidewalks: bool,
    max_tex_px: int,
    atlas_max_px: int,
    quality: float,
    keep_staging: bool,
) -> int:
    tpl_ok, _, _ = check_export_templates(godot_bin)
    if not tpl_ok:
        return 3

    stage_root = Path(tempfile.mkdtemp(prefix=".station9_web_full_", dir=str(REPO_ROOT)))
    env = os.environ.copy()
    # Keep Godot reading user's real ~/Library/Application Support/Godot/export_templates!
    try:
        files = collect_referenced_assets(GODOT_SIM_DIR, include_sidewalks=include_sidewalks)
        raw_mb = sum((GODOT_SIM_DIR / r).stat().st_size for r in files) / 1048576.0
        print(f"[1/5] Staging {len(files)} active V11 4 km Portland files ({raw_mb:.1f} MB raw) -> {stage_root.name}")
        for rel in files:
            src = GODOT_SIM_DIR / rel
            dst = stage_root / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)

        shell_path = stage_root / "_custom_web_shell.html"
        shell_path.write_text(CUSTOM_HTML_SHELL, encoding="utf-8")
        orig_proj = (GODOT_SIM_DIR / "project.godot").read_text(encoding="utf-8")
        (stage_root / "project.godot").write_text(build_staging_project_godot(orig_proj), encoding="utf-8")
        (stage_root / "export_presets.cfg").write_text(build_export_presets_cfg(output_html, shell_path), encoding="utf-8")

        print("[2/5] Running Godot headless --import (Pass 1: extract & register resources)...")
        r1 = subprocess.run([str(godot_bin), "--headless", "--path", str(stage_root), "--import", "--quit"], env=env, check=False)
        if r1.returncode != 0:
            print(f"ERROR: Import Pass 1 failed (rc={r1.returncode})", file=sys.stderr)
            return r1.returncode

        n_opt = optimize_staging_imports(stage_root, max_tex_px=max_tex_px, atlas_max_px=atlas_max_px, quality=quality)
        print(f"[3/5] Rewrote {n_opt} texture .import specs -> Lossy WebP (max={max_tex_px}px, atlases={atlas_max_px}px, q={quality}). Reimporting...")
        r2 = subprocess.run([str(godot_bin), "--headless", "--path", str(stage_root), "--import", "--quit"], env=env, check=False)
        if r2.returncode != 0:
            print(f"ERROR: Import Pass 2 failed (rc={r2.returncode})", file=sys.stderr)
            return r2.returncode

        output_html.parent.mkdir(parents=True, exist_ok=True)
        print(f"[4/5] Exporting single-threaded WebGL2 release -> {output_html}")
        r3 = subprocess.run(
            [str(godot_bin), "--headless", "--path", str(stage_root), "--export-release", "Web", str(output_html)],
            env=env,
            check=False,
        )
        if r3.returncode != 0:
            print(f"ERROR: Godot Web export failed (rc={r3.returncode})", file=sys.stderr)
            return r3.returncode

        print("[5/5] Splitting index.pck into <= 48 MB GitHub Pages chunks & wiring zero-copy ReadableStream loader:")
        pck_path = output_html.with_suffix(".pck")
        if pck_path.is_file():
            # Clean any old chunk files first
            for old_part in output_html.parent.glob(pck_path.name + ".part*"):
                old_part.unlink()
            chunk_bytes = 48 * 1024 * 1024
            raw_size = pck_path.stat().st_size
            orig_sha = hashlib.sha256()
            parts: List[str] = []
            if raw_size > chunk_bytes:
                with pck_path.open("rb") as src_f:
                    idx = 0
                    while True:
                        buf = src_f.read(chunk_bytes)
                        if not buf:
                            break
                        orig_sha.update(buf)
                        part_name = f"{pck_path.name}.part{idx}"
                        (output_html.parent / part_name).write_bytes(buf)
                        parts.append(part_name)
                        idx += 1
                # Verify byte-for-byte SHA-256 reassembly before deleting unsplit index.pck
                check_sha = hashlib.sha256()
                for pn in parts:
                    check_sha.update((output_html.parent / pn).read_bytes())
                assert check_sha.hexdigest() == orig_sha.hexdigest(), "Chunk SHA-256 mismatch!"
                pck_path.unlink()
                shim = (
                    f"const PCK_PARTS = {json.dumps(parts)};\n"
                    f"    const PCK_TOTAL_BYTES = {raw_size};\n"
                    "    const _origFetch = window.fetch.bind(window);\n"
                    "    window.fetch = function (input, init) {\n"
                    "      const url = typeof input === 'string' ? input : (input && input.url ? input.url : '');\n"
                    "      if (url === 'index.pck' || url.endsWith('/index.pck')) {\n"
                    "        const stream = new ReadableStream({\n"
                    "          async start(controller) {\n"
                    "            try {\n"
                    "              for (let pi = 0; pi < PCK_PARTS.length; pi++) {\n"
                    "                const part = PCK_PARTS[pi];\n"
                    "                const pt0 = performance.now();\n"
                    "                logLine('net: fetch ' + part + ' (' + (pi + 1) + '/' + PCK_PARTS.length + ') ...');\n"
                    "                const r = await _origFetch(part, init);\n"
                    "                if (!r.ok) throw new Error('Failed loading ' + part + ': HTTP ' + r.status);\n"
                    "                const reader = r.body.getReader();\n"
                    "                let got = 0;\n"
                    "                while (true) {\n"
                    "                  const { done, value } = await reader.read();\n"
                    "                  if (done) break;\n"
                    "                  got += value.byteLength;\n"
                    "                  controller.enqueue(value);\n"
                    "                }\n"
                    "                logLine('net: ' + part + ' ok (' + (got / 1048576).toFixed(1) + ' MB in ' + ((performance.now() - pt0) / 1000).toFixed(2) + 's)', 'ok');\n"
                    "              }\n"
                    "              controller.close();\n"
                    "            } catch (err) { logLine('net: stream error: ' + err, 'fail'); controller.error(err); }\n"
                    "          }\n"
                    "        });\n"
                    "        return Promise.resolve(new Response(stream, {\n"
                    "          status: 200,\n"
                    "          headers: { 'Content-Type': 'application/octet-stream', 'Content-Length': String(PCK_TOTAL_BYTES) }\n"
                    "        }));\n"
                    "      }\n"
                    "      return _origFetch(input, init);\n"
                    "    };"
                )
                html_txt = output_html.read_text(encoding="utf-8")
                assert "// __PCK_STREAM_SHIM__" in html_txt, "Missing __PCK_STREAM_SHIM__ placeholder!"
                output_html.write_text(html_txt.replace("// __PCK_STREAM_SHIM__", shim, 1), encoding="utf-8")
                print(f"  Split {pck_path.name} ({mb(raw_size):.2f} MB) -> {len(parts)} chunks (SHA-256 verified: {orig_sha.hexdigest()[:12]})")

        oversize = False
        total_out = 0
        for p in sorted(output_html.parent.iterdir()):
            if p.is_file():
                sz_mb = mb(p.stat().st_size)
                total_out += p.stat().st_size
                flag = "  [EXCEEDS 94 MB!]" if sz_mb > GITHUB_SAFE_MAX_MB else "  [OK]"
                if sz_mb > GITHUB_SAFE_MAX_MB:
                    oversize = True
                print(f"  - {p.name:<34} {sz_mb:7.2f} MB{flag}")
        print(f"  TOTAL docs/play/ bundle: {mb(total_out):.2f} MB")
        return 4 if oversize else 0
    finally:
        if not keep_staging and stage_root.exists():
            shutil.rmtree(stage_root, ignore_errors=True)


# =============================================================================
# V14 MOBILE LITE PWA (`assets_mobile/` + `scripts/mobile_safari_shell.html`)
# =============================================================================

FALLBACK_MOBILE_SAFARI_SHELL = r"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no, viewport-fit=cover" />
  <meta name="apple-mobile-web-app-capable" content="yes" />
  <meta name="apple-mobile-web-app-status-bar-style" content="black-translucent" />
  <meta name="apple-mobile-web-app-title" content="Station 9" />
  <meta name="theme-color" content="#0b1018" />
  <title>Portland Fire Station 9 — {{BUILD_VERSION}}</title>
  <style>
    html, body { margin:0; padding:0; width:100%; height:100%; overflow:hidden; background:#070b11; color:#e6ecf5; font-family:system-ui,-apple-system,sans-serif; touch-action:none; }
    #canvas { display:block; width:100%; height:100%; outline:none; background:#0b1018; }
    #loading { position:fixed; inset:0; z-index:60; background:#070b11; display:flex; flex-direction:column; align-items:center; justify-content:center; gap:0.75rem; padding:1.5rem; box-sizing:border-box; }
    #loading.hidden { display:none; }
    #prog { width:min(90vw, 28rem); height:6px; border-radius:999px; background:rgba(255,255,255,0.14); overflow:hidden; }
    #progFill { height:100%; width:4%; background:linear-gradient(90deg,#e12d39,#f5b83d,#2ee58d); transition:width .15s ease; }
    #status { font-family:ui-monospace,SFMono-Regular,Menlo,monospace; font-size:0.78rem; color:#9fb3c8; text-align:center; }
  </style>
</head>
<body>
  <canvas id="canvas">WebGL2 is required.</canvas>
  <div id="loading">
    <h1 style="margin:0;font-size:1rem;letter-spacing:.04em;">PF&amp;R Station 9 :: {{BUILD_VERSION}}</h1>
    <div style="font-size:.82rem;color:#9fb3c8;">{{BUILD_DESC}}</div>
    <div id="prog"><div id="progFill"></div></div>
    <div id="status">Booting WebGL2 runtime...</div>
  </div>
  <script>
    (function () {
      const capped = Math.min(window.devicePixelRatio || 1, 1.0);
      try { Object.defineProperty(window, 'devicePixelRatio', { get: () => capped, configurable: true }); } catch (_e) {}
    })();
  </script>
  <script src="index.js"></script>
  <script>
    const EXPECTED_PCK_BYTES = {{PCK_BYTES}};
    const EXPECTED_WASM_BYTES = {{WASM_BYTES}};
    const GODOT_CONFIG = {{GODOT_CONFIG_JSON}};
    GODOT_CONFIG.ensureCrossOriginIsolationHeaders = false;
    const loadingEl = document.getElementById('loading');
    const progFill = document.getElementById('progFill');
    const statusEl = document.getElementById('status');
    GODOT_CONFIG.onPrint = function (...args) {
      const msg = args.join(' ');
      if (msg.indexOf('[BOOT_READY]') !== -1) loadingEl.classList.add('hidden');
    };
    const engine = new Engine(GODOT_CONFIG);
    engine.startGame({
      onProgress(cur, tot) {
        const denom = tot > 0 ? tot : (EXPECTED_PCK_BYTES + EXPECTED_WASM_BYTES);
        if (denom > 0) {
          const pct = Math.min(99, Math.round((cur / denom) * 100));
          progFill.style.width = Math.max(4, pct) + '%';
          statusEl.textContent = 'Downloading ' + (cur / 1048576).toFixed(1) + ' / ' + (denom / 1048576).toFixed(1) + ' MB (' + pct + '%)';
        }
      }
    }).then(() => {
      progFill.style.width = '100%';
      setTimeout(() => loadingEl.classList.add('hidden'), 1800);
    }).catch((err) => {
      statusEl.textContent = 'Boot error: ' + (err && err.message ? err.message : String(err));
    });
  </script>
</body>
</html>
"""


def collect_mobile_lite_manifest(sim_dir: Path) -> Dict[str, Any]:
    """
    Collects the compact V14 Mobile Lite PWA manifest:
      - `res://scenes/mobile_lite_main.tscn`
      - Core mobile GDScripts (`mobile_lite_main.gd`, `mobile_touch_controls.gd`, `mobile_perf_tier.gd`, ...)
      - Dedicated `godot_sim/assets_mobile/` GLBs + `portland_800m_mobile_data.json` (when generated!),
        falling back safely to minimal `assets_v4/` / `assets/` hero GLBs if `assets_mobile/` is absent.
      - Lightweight auxiliary props (`station9_bay1_door.glb`, `fire_hydrant_real.glb`, nozzle, hook, TriMet bus)
      - Core WAV audio, when a Lite script plays it (`MOBILE_LITE_ONLY_IF_REFERENCED`)
    """
    mobile_dir = sim_dir / "assets_mobile"
    has_mobile_pack = mobile_dir.is_dir() and any(mobile_dir.glob("*.glb"))

    categories: Dict[str, List[str]] = {
        "scenes": [],
        "scripts": [],
        "mobile_hero_glbs": [],
        "mobile_district": [],
        "fallback_glbs": [],
        "aux_glbs": [],
        "audio": [],
    }
    missing: List[str] = []

    for rel in MOBILE_LITE_SCENES:
        if (sim_dir / rel).is_file():
            categories["scenes"].append(rel)
        else:
            missing.append(rel)

    for rel in MOBILE_LITE_SCRIPTS:
        if (sim_dir / rel).is_file():
            categories["scripts"].append(rel)
        else:
            missing.append(rel)

    lite_source = "".join(
        (sim_dir / rel).read_text(encoding="utf-8") for rel in categories["scenes"] + categories["scripts"]
    )

    def is_dead_weight(rel: str) -> bool:
        return rel in MOBILE_LITE_ONLY_IF_REFERENCED and Path(rel).stem not in lite_source

    if has_mobile_pack:
        for p in sorted(mobile_dir.iterdir()):
            if not p.is_file() or p.name.startswith("."):
                continue
            rel = p.relative_to(sim_dir).as_posix()
            if is_dead_weight(rel):
                continue
            if p.name.startswith("portland_800m_mobile"):
                categories["mobile_district"].append(rel)
            elif p.suffix.lower() == ".glb":
                categories["mobile_hero_glbs"].append(rel)
    else:
        for rel in MOBILE_LITE_FALLBACK_GLBS:
            if (sim_dir / rel).is_file():
                categories["fallback_glbs"].append(rel)
            else:
                missing.append(rel)

    for rel in MOBILE_LITE_AUX_GLBS:
        if (sim_dir / rel).is_file():
            categories["aux_glbs"].append(rel)

    for rel in MOBILE_LITE_AUDIO_KEEP:
        if (sim_dir / rel).is_file() and not is_dead_weight(rel):
            categories["audio"].append(rel)

    all_files: List[str] = []
    for k in ("scenes", "scripts", "mobile_hero_glbs", "mobile_district", "fallback_glbs", "aux_glbs", "audio"):
        all_files.extend(categories[k])

    return {
        "using_assets_mobile": has_mobile_pack,
        "categories": categories,
        "files": all_files,
        "missing": missing,
    }


def load_mobile_safari_shell_template() -> Tuple[str, str]:
    """
    Cross-agent contract with V14-A5:
      If `scripts/mobile_safari_shell.html` exists, read it as the HTML shell template.
      Otherwise use the inline fallback template.
    """
    if MOBILE_SAFARI_SHELL_TEMPLATE.is_file():
        return MOBILE_SAFARI_SHELL_TEMPLATE.read_text(encoding="utf-8"), str(MOBILE_SAFARI_SHELL_TEMPLATE)
    return FALLBACK_MOBILE_SAFARI_SHELL, "<inline-fallback>"


def prepare_staging_safari_shell(template_text: str) -> str:
    """
    Prepares the template for Godot's `html/custom_html_shell`:
      Godot replaces `$GODOT_CONFIG` with the exact generated JSON config during export.
      If the template uses `{{GODOT_CONFIG_JSON}}` (V14-A5 contract), temporarily map it to
      `$GODOT_CONFIG` for Godot export while keeping `{{PCK_BYTES}}`, `{{WASM_BYTES}}`,
      `{{BUILD_VERSION}}`, and `{{BUILD_DESC}}` intact for post-export exact byte injection.
    """
    if "{{GODOT_CONFIG_JSON}}" in template_text and "$GODOT_CONFIG" not in template_text:
        return template_text.replace("{{GODOT_CONFIG_JSON}}", "$GODOT_CONFIG")
    return template_text


def finalize_mobile_safari_html(
    html_text: str,
    *,
    pck_bytes: int,
    wasm_bytes: int,
    build_version: str,
    build_desc: str,
    godot_config_override: Optional[Dict[str, Any]] = None,
) -> str:
    """Replaces all V14-A5 contract placeholders with exact post-export build metadata."""
    out = html_text
    if "{{GODOT_CONFIG_JSON}}" in out:
        cfg = godot_config_override or {
            "args": [],
            "canvasResizePolicy": 2,
            "emscriptenPoolSize": 8,
            "ensureCrossOriginIsolationHeaders": False,
            "executable": "index",
            "experimentalVK": False,
            "fileSizes": {"index.pck": pck_bytes, "index.wasm": wasm_bytes},
            "focusCanvas": True,
            "gdextensionLibs": [],
            "godotPoolSize": 4,
        }
        out = out.replace("{{GODOT_CONFIG_JSON}}", json.dumps(cfg, separators=(",", ":")))
    out = out.replace("{{PCK_BYTES}}", str(int(pck_bytes)))
    out = out.replace("{{WASM_BYTES}}", str(int(wasm_bytes)))
    out = out.replace("{{BUILD_VERSION}}", build_version)
    out = out.replace("{{BUILD_DESC}}", build_desc)
    return out


def build_mobile_lite_project_godot() -> str:
    return """; Staging project.godot for Portland Fire Station 9 — V14 Mobile Lite PWA (<= 55 MB .pck)

config_version=5

[application]

config/name="Portland Fire Station 9 — Mobile Lite"
config/description="60 FPS iPhone Safari WebGL2 PWA featuring decimated Station 9, Engine 9, Chief C4, AMR, and 800m real Portland district."
run/main_scene="res://scenes/mobile_lite_main.tscn"
config/features=PackedStringArray("4.8", "GL Compatibility")

[display]

window/size/viewport_width=1280
window/size/viewport_height=720
window/stretch/mode="canvas_items"
window/stretch/aspect="expand"

[physics]

3d/physics_engine="DEFAULT"

[rendering]

renderer/rendering_method="gl_compatibility"
renderer/rendering_method.mobile="gl_compatibility"
lights_and_shadows/directional_shadow/size=512
lights_and_shadows/directional_shadow/soft_shadow_filter_quality=0
textures/vram_compression/import_etc2_astc=false
"""


def build_mobile_lite_export_presets(output_html: Path, shell_path: Path) -> str:
    return f"""[preset.0]

name="WebLite"
platform="Web"
runnable=true
advanced_options=false
dedicated_server=false
custom_features="web_iphone_lite,mobile_assets_pack"
export_filter="all_resources"
include_filter="*.gd, *.tscn, *.glb, *.json, *.wav, *.ogg"
exclude_filter=""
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
vram_texture_compression/for_desktop=false
vram_texture_compression/for_mobile=false
html/export_icon=false
html/custom_html_shell="{shell_path.as_posix()}"
html/head_include=""
html/canvas_resize_policy=2
html/focus_canvas_on_start=true
html/experimental_virtual_keyboard=false
html/ensure_cross_origin_isolation_headers=false
progressive_web_app/enabled=false
"""


def run_staged_lite_export(
    output_html: Path,
    godot_bin: Path,
    max_tex_px: int,
    quality: float,
    build_version: str,
    build_desc: str,
    keep_staging: bool,
) -> int:
    tpl_ok, _, _ = check_export_templates(godot_bin)
    if not tpl_ok:
        return 3

    manifest = collect_mobile_lite_manifest(GODOT_SIM_DIR)
    shell_template, shell_src = load_mobile_safari_shell_template()
    stage_root = Path(tempfile.mkdtemp(prefix=".station9_web_lite_", dir=str(REPO_ROOT)))
    env = os.environ.copy()

    try:
        files = manifest["files"]
        raw_mb = sum((GODOT_SIM_DIR / r).stat().st_size for r in files) / 1048576.0
        pack_mode = "godot_sim/assets_mobile/" if manifest["using_assets_mobile"] else "FALLBACK assets_v4/"
        print(f"[1/5] Staging {len(files)} Mobile Lite files ({raw_mb:.2f} MB raw, pack={pack_mode}) -> {stage_root.name}")
        print(f"      HTML shell template: {shell_src}")
        for rel in files:
            src = GODOT_SIM_DIR / rel
            dst = stage_root / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)

        for stub_rel, stub_txt in MOBILE_LITE_STAGING_STUBS.items():
            stub_dst = stage_root / stub_rel
            if not stub_dst.exists():
                stub_dst.parent.mkdir(parents=True, exist_ok=True)
                stub_dst.write_text(stub_txt, encoding="utf-8")

        shell_path = stage_root / "_mobile_safari_shell_staging.html"
        shell_path.write_text(prepare_staging_safari_shell(shell_template), encoding="utf-8")
        (stage_root / "project.godot").write_text(build_mobile_lite_project_godot(), encoding="utf-8")
        (stage_root / "export_presets.cfg").write_text(build_mobile_lite_export_presets(output_html, shell_path), encoding="utf-8")

        print("[2/5] Running Godot headless --import (Pass 1: extract & register mobile resources)...")
        r1 = subprocess.run([str(godot_bin), "--headless", "--path", str(stage_root), "--import", "--quit"], env=env, check=False)
        if r1.returncode != 0:
            print(f"ERROR: Mobile Lite Import Pass 1 failed (rc={r1.returncode})", file=sys.stderr)
            return r1.returncode

        n_opt = optimize_staging_imports(stage_root, max_tex_px=max_tex_px, atlas_max_px=512, quality=quality)
        print(f"[3/5] Rewrote {n_opt} staging texture .import specs -> Lossy WebP (max={max_tex_px}px, q={quality}). Reimporting...")
        r2 = subprocess.run([str(godot_bin), "--headless", "--path", str(stage_root), "--import", "--quit"], env=env, check=False)
        if r2.returncode != 0:
            print(f"ERROR: Mobile Lite Import Pass 2 failed (rc={r2.returncode})", file=sys.stderr)
            return r2.returncode

        output_html.parent.mkdir(parents=True, exist_ok=True)
        print(f"[4/5] Exporting single-threaded WebGL2 Mobile Lite release -> {output_html}")
        r3 = subprocess.run(
            [str(godot_bin), "--headless", "--path", str(stage_root), "--export-release", "WebLite", str(output_html)],
            env=env,
            check=False,
        )
        if r3.returncode != 0:
            print(f"ERROR: Godot WebLite export failed (rc={r3.returncode})", file=sys.stderr)
            return r3.returncode

        print("[5/5] Injecting exact V14-A5 Safari shell placeholders & enforcing <= 55 MB .pck / <= 80 MB PWA budget:")
        pck_path = output_html.with_suffix(".pck")
        wasm_path = output_html.with_suffix(".wasm")
        pck_bytes = pck_path.stat().st_size if pck_path.is_file() else 0
        wasm_bytes = wasm_path.stat().st_size if wasm_path.is_file() else 0

        final_html = finalize_mobile_safari_html(
            output_html.read_text(encoding="utf-8"),
            pck_bytes=pck_bytes,
            wasm_bytes=wasm_bytes,
            build_version=build_version,
            build_desc=build_desc,
        )
        output_html.write_text(final_html, encoding="utf-8")

        total_bytes = 0
        for p in sorted(output_html.parent.iterdir()):
            if p.is_file():
                total_bytes += p.stat().st_size
                print(f"  - {p.name:<34} {mb(p.stat().st_size):7.2f} MB")

        pck_mb = mb(pck_bytes)
        total_mb = mb(total_bytes)
        pck_ok = pck_mb <= LITE_MAX_PCK_MB
        total_ok = total_mb <= LITE_MAX_TOTAL_PWA_MB
        print(f"  PCK SIZE        : {pck_mb:6.2f} MB / {LITE_MAX_PCK_MB:.1f} MB -> {'PASS' if pck_ok else 'EXCEEDS BUDGET!'}")
        print(f"  TOTAL PWA SIZE  : {total_mb:6.2f} MB / {LITE_MAX_TOTAL_PWA_MB:.1f} MB -> {'PASS' if total_ok else 'EXCEEDS BUDGET!'}")
        return 0 if (pck_ok and total_ok) else 4
    finally:
        if not keep_staging and stage_root.exists():
            shutil.rmtree(stage_root, ignore_errors=True)


def run_audit_lite() -> int:
    """
    Audits the Mobile Lite PWA bundle manifest, `assets_mobile/` assets, `mobile_safari_shell.html`
    template integration, and strict `<= 55 MB` .pck / `<= 80 MB` total PWA budgets WITHOUT running Godot.
    """
    manifest = collect_mobile_lite_manifest(GODOT_SIM_DIR)
    shell_txt, shell_src = load_mobile_safari_shell_template()
    required_placeholders = ("{{GODOT_CONFIG_JSON}}", "{{PCK_BYTES}}", "{{WASM_BYTES}}", "{{BUILD_VERSION}}", "{{BUILD_DESC}}")
    present_ph = [ph for ph in required_placeholders if ph in shell_txt]

    print("=" * 88)
    print("  V14-A4 MOBILE LITE PWA BUDGET AUDIT (docs/play/lite/)")
    print("=" * 88)
    print(f"  Asset Source   : {'godot_sim/assets_mobile/ (ACTIVE)' if manifest['using_assets_mobile'] else 'FALLBACK assets_v4/ (assets_mobile missing!)'}")
    print(f"  HTML Template  : {shell_src}")
    print(f"  Placeholders   : {len(present_ph)}/{len(required_placeholders)} matched ({', '.join(present_ph)})")
    print("-" * 88)
    print(f"  {'CATEGORY':22s} {'FILES':>6s} {'RAW MB':>9s} {'GZ MB':>9s}  DETAILS")
    print("-" * 88)

    total_raw = 0
    total_gz = 0
    for cat_key, label in (
        ("scenes", "Scenes (.tscn)"),
        ("scripts", "Mobile GDScripts"),
        ("mobile_hero_glbs", "Mobile Hero GLBs"),
        ("mobile_district", "800m District Pack"),
        ("fallback_glbs", "Fallback Hero GLBs"),
        ("aux_glbs", "Auxiliary Prop GLBs"),
        ("audio", "Core WAV Audio"),
    ):
        rels = manifest["categories"][cat_key]
        if not rels:
            continue
        cat_raw = 0
        cat_gz = 0
        for rel in rels:
            data = (GODOT_SIM_DIR / rel).read_bytes()
            cat_raw += len(data)
            cat_gz += len(gzip.compress(data, compresslevel=6))
        total_raw += cat_raw
        total_gz += cat_gz
        sample = ", ".join(Path(r).name for r in rels[:3])
        if len(rels) > 3:
            sample += f", ... (+{len(rels) - 3})"
        print(f"  {label:22s} {len(rels):6d} {mb(cat_raw):9.2f} {mb(cat_gz):9.2f}  {sample}")

    # Godot .pck stores imported resources uncompressed (Lossy WebP textures + binary mesh scenes),
    # typically ~1.10x–1.22x of compact mobile GLBs + WAVs + scripts.
    raw_mb = mb(total_raw)
    gz_mb = mb(total_gz)
    est_pck_mb = raw_mb * 1.18
    est_total_raw_mb = est_pck_mb + EST_WEB_WASM_RAW_MB + 0.5
    est_total_gz_mb = gz_mb * 1.05 + EST_WEB_WASM_GZ_MB + 0.2

    pck_pass = est_pck_mb <= LITE_MAX_PCK_MB
    pwa_raw_pass = est_total_raw_mb <= LITE_MAX_TOTAL_PWA_MB
    pwa_gz_pass = est_total_gz_mb <= LITE_MAX_TOTAL_PWA_MB

    print("-" * 88)
    print(f"  TOTAL STAGED ASSETS           : {len(manifest['files']):3d} files | {raw_mb:6.2f} MB raw | {gz_mb:6.2f} MB gzipped")
    print(f"  EST. docs/play/lite/index.pck : {est_pck_mb:6.2f} MB   (Hard cap <= {LITE_MAX_PCK_MB:4.1f} MB) -> {'PASS' if pck_pass else 'FAIL'}")
    print(f"  EST. TOTAL PWA ON DISK        : {est_total_raw_mb:6.2f} MB   (Hard cap <= {LITE_MAX_TOTAL_PWA_MB:4.1f} MB) -> {'PASS' if pwa_raw_pass else 'FAIL'}")
    print(f"  EST. TOTAL PWA OVER-THE-WIRE  : {est_total_gz_mb:6.2f} MB   (Gzipped Safari download)  -> {'PASS' if pwa_gz_pass else 'FAIL'}")

    if manifest["missing"]:
        print("\n  MISSING OPTIONAL/REQUIRED FILES:")
        for m in manifest["missing"]:
            print(f"    - {m}")
    print("=" * 88)
    return 0 if (pck_pass and pwa_raw_pass) else 4


def run_audit_ios() -> int:
    """
    Audits the Native iOS Metal IPA asset inventory & estimated IPA size (< 350 MB budget).
    """
    manifest = collect_mobile_lite_manifest(GODOT_SIM_DIR)
    print("=" * 88)
    print("  V14-A4 NATIVE iOS METAL IPA ASSET INVENTORY & BUDGET AUDIT (< 350 MB)")
    print("=" * 88)

    # Core iOS bundle = mobile_lite_main + assets_mobile + aux props + ALL scripts & shaders + core audio
    ios_categories: Dict[str, List[Path]] = {
        "Mobile Hero GLBs (assets_mobile)": [],
        "800m District GLB + JSON": [],
        "Auxiliary Prop GLBs": [],
        "All Scenes & GDScripts & Shaders": [],
        "Core BOEC & Engine 9 Audio": [],
    }

    if ASSETS_MOBILE_DIR.is_dir():
        for p in sorted(ASSETS_MOBILE_DIR.iterdir()):
            if not p.is_file() or p.name.startswith("."):
                continue
            if p.name.startswith("portland_800m_mobile"):
                ios_categories["800m District GLB + JSON"].append(p)
            elif p.suffix.lower() == ".glb":
                ios_categories["Mobile Hero GLBs (assets_mobile)"].append(p)

    for rel in MOBILE_LITE_AUX_GLBS:
        p = GODOT_SIM_DIR / rel
        if p.is_file():
            ios_categories["Auxiliary Prop GLBs"].append(p)

    for sub in ("scenes", "scripts", "shaders"):
        d = GODOT_SIM_DIR / sub
        if d.is_dir():
            for p in sorted(d.rglob("*")):
                if p.is_file() and p.suffix.lower() in (".tscn", ".gd", ".gdshader", ".tres"):
                    ios_categories["All Scenes & GDScripts & Shaders"].append(p)

    for rel in sorted(CORE_AUDIO_KEEP):
        p = GODOT_SIM_DIR / rel
        if p.is_file():
            ios_categories["Core BOEC & Engine 9 Audio"].append(p)

    print(f"  {'COMPONENT':36s} {'FILES':>6s} {'RAW MB':>9s} {'IPA ZIP MB':>11s}")
    print("-" * 88)
    total_raw = 0
    total_zip = 0
    for label, paths in ios_categories.items():
        r_bytes = sum(p.stat().st_size for p in paths)
        # ASTC 6x6/8x8 Metal VRAM textures + ZIP deflate inside .ipa
        z_bytes = sum(len(gzip.compress(p.read_bytes(), compresslevel=6)) for p in paths)
        total_raw += r_bytes
        total_zip += z_bytes
        print(f"  {label:36s} {len(paths):6d} {mb(r_bytes):9.2f} {mb(z_bytes):11.2f}")

    # ASTC Metal texture expansion inside .pck (~1.35x on GLB textures) + Godot 4.8 ARM64 Metal engine
    astc_pck_raw_mb = mb(total_raw) * 1.35
    astc_pck_zip_mb = mb(total_zip) * 1.25
    est_ipa_mb = astc_pck_zip_mb + EST_IOS_ARM64_RUNTIME_MB
    est_unpacked_mb = astc_pck_raw_mb + EST_IOS_ARM64_RUNTIME_MB * 1.45

    print(f"  {'Godot 4.8 iOS ARM64 Metal Runtime':36s} {'1':>6s} {EST_IOS_ARM64_RUNTIME_MB * 1.45:9.2f} {EST_IOS_ARM64_RUNTIME_MB:11.2f}")
    print("-" * 88)
    print(f"  ASSETS PACK STATUS            : {'godot_sim/assets_mobile/ READY' if manifest['using_assets_mobile'] else 'MISSING — run build_mobile_asset_pack.py!'}")
    print(f"  EST. NATIVE iOS .IPA SIZE     : {est_ipa_mb:6.2f} MB   (Budget < {IOS_MAX_IPA_MB:5.1f} MB) -> {'PASS' if est_ipa_mb < IOS_MAX_IPA_MB else 'FAIL'}")
    print(f"  EST. INSTALLED APP FOOTPRINT  : {est_unpacked_mb:6.2f} MB   (On-device storage)")
    print(f"  HEADROOM REMAINING FOR iOS    : {max(0.0, IOS_MAX_IPA_MB - est_ipa_mb):6.2f} MB   (Room for full audio / extra districts)")
    print("=" * 88)
    return 0 if (manifest["using_assets_mobile"] and est_ipa_mb < IOS_MAX_IPA_MB) else 4


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Build & Audit Portland Fire Station 9 Mobile Lite PWA, Full 4 km WebGL2, and Native iOS Metal budgets.")
    ap.add_argument("--check-templates", action="store_true")
    ap.add_argument("--audit", action="store_true", help="Audit Mobile Lite PWA manifest & <= 55 MB .pck / <= 80 MB PWA budgets")
    ap.add_argument("--audit-ios", action="store_true", help="Audit Native iOS Metal IPA asset inventory & < 350 MB budget")
    ap.add_argument("--export-lite", action="store_true", help="Export compact Mobile Lite PWA into docs/play/lite/index.html")
    ap.add_argument("--export", action="store_true", help="Export Full 4 km desktop WebGL2 bundle into docs/play/index.html")
    ap.add_argument("--include-sidewalks", action="store_true", help="Attempt to include 20 MB pbot_sidewalks_v4.glb too (full export)")
    ap.add_argument("--max-texture-size", type=int, default=512)
    ap.add_argument("--atlas-max-size", type=int, default=1024)
    ap.add_argument("--quality", type=float, default=0.68)
    ap.add_argument("--output", type=Path, default=None, help="Output HTML path (defaults to docs/play/lite/index.html for --export-lite, docs/play/index.html for --export)")
    ap.add_argument("--build-version", type=str, default="v14-mobile-lite", help="Value injected into {{BUILD_VERSION}}")
    ap.add_argument("--build-desc", type=str, default="Portland Fire Station 9 & 800m FMA 09 Mobile Edition (WebP + WebGL2 mobile textures)", help="Value injected into {{BUILD_DESC}}")
    ap.add_argument("--godot-bin", type=Path, default=DEFAULT_GODOT_BIN)
    ap.add_argument("--keep-staging", action="store_true")
    args = ap.parse_args(argv)

    if args.audit or args.audit_ios:
        rc = 0
        if args.audit:
            rc = max(rc, run_audit_lite())
        if args.audit_ios:
            rc = max(rc, run_audit_ios())
        return rc
    if args.check_templates:
        ok, _, _ = check_export_templates(args.godot_bin)
        return 0 if ok else 3
    if args.export_lite:
        out_html = (args.output or DEFAULT_LITE_OUTPUT_HTML).resolve()
        return run_staged_lite_export(
            output_html=out_html,
            godot_bin=args.godot_bin,
            max_tex_px=args.max_texture_size,
            quality=args.quality,
            build_version=args.build_version,
            build_desc=args.build_desc,
            keep_staging=args.keep_staging,
        )
    if args.export:
        out_html = (args.output or DEFAULT_OUTPUT_HTML).resolve()
        return run_staged_export(
            output_html=out_html,
            godot_bin=args.godot_bin,
            include_sidewalks=args.include_sidewalks,
            max_tex_px=args.max_texture_size,
            atlas_max_px=args.atlas_max_size,
            quality=args.quality,
            keep_staging=args.keep_staging,
        )
    check_export_templates(args.godot_bin)
    return 0


if __name__ == "__main__":
    sys.exit(main())
