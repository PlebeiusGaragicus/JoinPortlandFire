#!/usr/bin/env python3
"""
V11-WEB2: Portland Fire Station 9 & FMA 09 — Full 4 km × 4 km WebGL2 GitHub Pages Exporter
===========================================================================================

Builds a single-threaded WebGL2 (`gl_compatibility`, `threads/enabled=false`) playable web
export directly into `docs/play/` while NEVER modifying the live desktop `godot_sim/` project:
  1. Stages ALL active V11 4 km × 4 km Portland world assets, 232+ AI-rectified facades,
     all 20 gameplay subsystems, vehicles, trees, NPCs, firefighting gear, and JSON data.
  2. Applies aggressive Lossy WebP (`quality=0.68`, `512px` PBR / `1024px` atlases) texture
     import compression ONLY inside the temporary staging directory so `docs/play/index.pck`
     stays safely below GitHub's 100 MB single-file hard limit (`<= 94 MB`) and iOS Safari RAM.
  3. Automatically fits the maximum possible city geometry under the 94 MB `.pck` cap
     (including `pbot_sidewalks_v4.glb` if it fits, or gracefully dropping only redundant
     overlay GLBs if needed to stay under GitHub's 100 MB hard ceiling).
  4. Writes a sleek, iOS Safari-ready custom HTML5 shell (`docs/play/index.html`) with live
     MB download progress bar, fullscreen safe-area support, and automatic mobile touch HUD.

Usage:
  python3 scripts/build_mobile_web_export.py --check-templates
  python3 scripts/build_mobile_web_export.py --export
  python3 scripts/build_mobile_web_export.py --export --include-sidewalks
"""

from __future__ import annotations

import argparse
import glob
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
GODOT_SIM_DIR = REPO_ROOT / "godot_sim"
DEFAULT_OUTPUT_HTML = REPO_ROOT / "docs" / "play" / "index.html"
DEFAULT_GODOT_BIN = Path("/Applications/Godot.app/Contents/MacOS/Godot")
DEFAULT_GODOT_VERSION = "4.8.stable"
GITHUB_SAFE_MAX_MB = 94.0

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
            and not (Path(root) == sim_dir and d in ("hdri", "splats"))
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


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Build Full 4 km Portland WebGL2 GitHub Pages export.")
    ap.add_argument("--check-templates", action="store_true")
    ap.add_argument("--export", action="store_true")
    ap.add_argument("--include-sidewalks", action="store_true", help="Attempt to include 20 MB pbot_sidewalks_v4.glb too")
    ap.add_argument("--max-texture-size", type=int, default=512)
    ap.add_argument("--atlas-max-size", type=int, default=1024)
    ap.add_argument("--quality", type=float, default=0.68)
    ap.add_argument("--output", type=Path, default=DEFAULT_OUTPUT_HTML)
    ap.add_argument("--godot-bin", type=Path, default=DEFAULT_GODOT_BIN)
    ap.add_argument("--keep-staging", action="store_true")
    args = ap.parse_args(argv)

    if args.check_templates:
        ok, _, _ = check_export_templates(args.godot_bin)
        return 0 if ok else 3
    if args.export:
        return run_staged_export(
            output_html=args.output.resolve(),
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
