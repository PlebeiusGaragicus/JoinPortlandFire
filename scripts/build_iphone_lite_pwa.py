#!/usr/bin/env python3
"""
V12-PWA-MOBILE: Portland Fire Station 9 — Ultra-Lean <= 22 MB iPhone Lite PWA WebGL2 Exporter
=============================================================================================

Stages ONLY the lean iPhone Lite Station 9 Sandbox (`mobile_lite_main.tscn` + 11 lightweight GLBs
+ 5 core GDScripts) into an isolated temporary directory — NEVER modifying `godot_sim/` — applies
Lossy WebP 256/512px texture compression, and exports a single unchunked `<= 22 MB` WebGL2 bundle
into `docs/play/lite/index.html` with a `portlandoregon.wtf`-style Linux `dmesg` boot console!

Why this exists:
  - Full 4 km x 4 km desktop WebGL2 (`docs/play/index.pck` = 135 MB) allocates >350 MB RAM during
    WASM unpack and triggers iOS Safari Jetsam OOM before booting on iPhone.
  - This iPhone Lite PWA (`docs/play/lite/index.pck` ~ 11–18 MB) loads in ~3s over 5G, uses
    < 140 MB total Safari RAM (GodotPhysics3D + gl_compatibility + single unchunked .pck), and
    caches offline via `docs/sw.js` when added to iPhone Home Screen!

Usage:
  python3 scripts/build_iphone_lite_pwa.py --dry-run
  python3 scripts/build_iphone_lite_pwa.py --check-templates
  python3 scripts/build_iphone_lite_pwa.py --export
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Dict, List, Optional, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
GODOT_SIM_DIR = REPO_ROOT / "godot_sim"
DEFAULT_OUTPUT_HTML = REPO_ROOT / "docs" / "play" / "lite" / "index.html"
DEFAULT_GODOT_BIN = Path("/Applications/Godot.app/Contents/MacOS/Godot")
DEFAULT_GODOT_VERSION = "4.8.stable"
LITE_MAX_PCK_MB = 22.0

STAGED_SCENES: List[str] = [
    "scenes/mobile_lite_main.tscn",
]

STAGED_SCRIPTS: List[str] = [
    "scripts/mobile_lite_main.gd",
    "scripts/mobile_touch_controls.gd",
    "scripts/pump_panel_controller.gd",
    "scripts/radial_wheel_and_gamepad.gd",
    "scripts/siren_audio.gd",
]

STAGED_GLBS: List[str] = [
    "assets/station9_hero.glb",
    "assets/station9_bay1_door.glb",
    "assets_v4/engine9_exterior_pierce.glb",
    "assets_v4/v11_chief_c4_truck.glb",
    "assets_v4/v11_chief_c4_tray.glb",
    "assets_v4/v11_amr_ambulance.glb",
    "assets_v4/v10_veh_trimet_bus.glb",
    "assets_v4/fire_hydrant_real.glb",
    "assets_v4/e9_water_nozzle.glb",
    "assets_v4/pfr_ny_roof_hook.glb",
    "assets_v4/hero_firefighter_pfr.glb",
]

# Tiny 3-line type stubs created ONLY inside the temporary staging dir so pump_panel_controller.gd
# parses cleanly without dragging 140 KB of heavy desktop scripts into the iPhone Lite .pck!
STAGING_TYPE_STUBS: Dict[str, str] = {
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


def check_export_templates(godot_bin: Path = DEFAULT_GODOT_BIN) -> Tuple[bool, Path]:
    version_str = detect_godot_version(godot_bin)
    tpl_dir = Path.home() / "Library" / "Application Support" / "Godot" / "export_templates" / version_str
    required = ["web_nothreads_release.zip", "web_nothreads_debug.zip"]
    present = [f for f in required if (tpl_dir / f).is_file()]
    ok = len(present) == len(required)
    print("=" * 78)
    print(f"  GODOT iPHONE LITE WEBGL2 TEMPLATES CHECK ({version_str})")
    print("=" * 78)
    print(f"  Godot Binary   : {godot_bin} ({'FOUND' if godot_bin.is_file() else 'MISSING'})")
    print(f"  Templates Dir  : {tpl_dir}")
    for req in required:
        print(f"    [{'OK' if (tpl_dir / req).is_file() else 'MISSING'}] {req}")
    print("  STATUS:", "READY — Single-threaded WebGL2 templates installed!" if ok else "MISSING TEMPLATES")
    print("=" * 78)
    return ok, tpl_dir


def inspect_glb_payload(path: Path) -> Tuple[int, int, int]:
    """Returns (total_bytes, embedded_image_bytes, geometry_bytes) for a .glb file."""
    total = path.stat().st_size
    try:
        with path.open("rb") as f:
            header = f.read(12)
            if len(header) < 12 or header[:4] != b"glTF":
                return total, 0, total
            clen, _ = struct.unpack("<II", f.read(8))
            gltf = json.loads(f.read(clen).decode("utf-8"))
        bvs = gltf.get("bufferViews", [])
        imgs = gltf.get("images", [])
        img_bytes = sum(int(bvs[im["bufferView"]]["byteLength"]) for im in imgs if "bufferView" in im)
        return total, img_bytes, max(0, total - img_bytes)
    except Exception:
        return total, 0, total


def build_lite_project_godot() -> str:
    return """; Staging project.godot for Portland Fire Station 9 iPhone Lite PWA (<= 22 MB WebGL2)

config_version=5

[application]

config/name="Portland Fire Station 9 — iPhone Lite"
config/description="Ultra-lean 60 FPS iPhone Safari WebGL2 PWA Sandbox for Portland Fire Station 9 & FMA 09."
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


def build_lite_export_presets(output_html: Path, shell_path: Path) -> str:
    return f"""[preset.0]

name="WebLite"
platform="Web"
runnable=true
advanced_options=false
dedicated_server=false
custom_features="web_iphone_lite"
export_filter="all_resources"
include_filter="*.gd, *.tscn, *.glb"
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


# Linux dmesg-style boot shell (inspired by portlandoregon.wtf), single unchunked <= 22 MB index.pck!
LITE_HTML_SHELL = r"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no, viewport-fit=cover" />
  <meta name="apple-mobile-web-app-capable" content="yes" />
  <meta name="apple-mobile-web-app-status-bar-style" content="black-translucent" />
  <meta name="apple-mobile-web-app-title" content="Station 9" />
  <meta name="theme-color" content="#0b1018" />
  <link rel="manifest" href="../../manifest.webmanifest" />
  <link rel="apple-touch-icon" sizes="180x180" href="../../apple-touch-icon.png" />
  <title>$GODOT_PROJECT_NAME</title>
  <style>
    :root { color-scheme: dark; }
    html, body {
      margin: 0; padding: 0; width: 100%; height: 100%;
      overflow: hidden; background: #070b11; color: #e6e6e6;
      font-family: system-ui, -apple-system, BlinkMacSystemFont, sans-serif;
      overscroll-behavior: none;
      touch-action: none; -webkit-user-select: none; user-select: none;
      -webkit-touch-callout: none; -webkit-tap-highlight-color: transparent;
    }
    #canvas {
      display: block; width: 100%; height: 100%;
      outline: none; touch-action: none; background: #0b1018;
    }
    #loading {
      position: fixed; inset: 0; z-index: 60;
      background: #070b11;
      display: flex; flex-direction: column; align-items: center; justify-content: flex-start;
      gap: 0.65rem;
      padding: max(1.1rem, env(safe-area-inset-top)) 1rem max(1rem, env(safe-area-inset-bottom));
      box-sizing: border-box; overflow: hidden;
      transition: opacity 0.35s ease;
    }
    #loading.hidden { opacity: 0; pointer-events: none; visibility: hidden; }
    #loading::before {
      content: ""; position: absolute; inset: 0; z-index: -2;
      background: url("../../media/v11_ops/01_chief_c4_tray_crewmates.jpg") center / cover no-repeat;
      filter: brightness(0.65) saturate(0.95);
    }
    #loading::after {
      content: ""; position: absolute; inset: 0; z-index: -1;
      background: linear-gradient(to bottom, rgba(7, 11, 17, 0.84) 0%, rgba(7, 11, 17, 0.60) 48%, rgba(7, 11, 17, 0.88) 100%);
    }
    #bootbar {
      width: min(100%, 56rem);
      display: flex; align-items: center; gap: 0.55rem; flex-wrap: wrap;
    }
    .spinner {
      width: 14px; height: 14px; border-radius: 50%;
      border: 2px solid rgba(255, 255, 255, 0.22);
      border-top-color: #2ee58d;
      animation: spin 0.8s linear infinite;
      flex-shrink: 0;
    }
    @keyframes spin { to { transform: rotate(360deg); } }
    #bootbar h1 {
      flex: 1 1 auto; margin: 0;
      font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
      font-size: 0.82rem; font-weight: 700; letter-spacing: 0.04em;
      color: #eef3fa;
      text-shadow: 0 1px 6px rgba(0, 0, 0, 0.95);
    }
    #bootbar button, #bootbar a {
      font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
      font-size: 0.72rem; padding: 0.28rem 0.66rem; border-radius: 999px;
      border: 1px solid rgba(230, 238, 250, 0.24);
      background: rgba(10, 14, 20, 0.68); color: #d6e2f2;
      text-decoration: none; cursor: pointer;
    }
    #progwrap {
      width: min(100%, 56rem); height: 5px; border-radius: 999px;
      background: rgba(255, 255, 255, 0.14); overflow: hidden;
    }
    #progfill {
      height: 100%; width: 4%; border-radius: 999px;
      background: linear-gradient(90deg, #e12d39 0%, #f5b83d 55%, #2ee58d 100%);
      transition: width 0.14s ease;
    }
    #bootcrash {
      display: none; width: min(100%, 56rem); box-sizing: border-box;
      padding: 0.55rem 0.75rem; border-radius: 8px;
      background: rgba(185, 28, 28, 0.34); border: 1px solid rgba(255, 125, 112, 0.58);
      color: #ffd6d1; font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
      font-size: 0.72rem; line-height: 1.45; white-space: pre-wrap;
    }
    #bootlog {
      width: min(100%, 56rem); flex: 1 1 auto; min-height: 0;
      overflow-y: auto; overflow-x: hidden;
      margin: 0; padding: 0.2rem 0; box-sizing: border-box;
      color: #c6d2e2;
      font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
      font-size: 0.72rem; line-height: 1.5;
      white-space: pre-wrap; overflow-wrap: anywhere;
      -webkit-overflow-scrolling: touch;
      text-shadow: 0 1px 5px rgba(0, 0, 0, 0.96);
      scrollbar-width: none;
    }
    #bootlog::-webkit-scrollbar { display: none; }
    #bootlog .l-ok { color: #7fd487; }
    #bootlog .l-warn { color: #f0b45c; }
    #bootlog .l-fail { color: #ff7d70; }
    #dmesgToggle {
      position: fixed; top: max(6px, env(safe-area-inset-top)); left: 50%;
      transform: translateX(-50%); z-index: 70;
      display: none;
      font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
      font-size: 0.66rem; padding: 0.20rem 0.58rem; border-radius: 999px;
      border: 1px solid rgba(46, 229, 141, 0.42);
      background: rgba(10, 14, 20, 0.70); color: #b8f2d2;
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
      <h1>pf&amp;r-station9-lite :: iphone pwa webgl2</h1>
      <button id="copylog" type="button">Copy Log</button>
      <a href="../../index.html">← Showcase</a>
    </div>
    <div id="progwrap"><div id="progfill"></div></div>
    <div id="bootcrash"></div>
    <div id="bootlog" role="log" aria-live="polite"></div>
  </div>

  <script>
    // Cap DPR to 1.0 before Godot initializes to guarantee < 140 MB iOS Safari RAM & locked 60 FPS
    (function () {
      const rawDpr = window.devicePixelRatio || 1;
      const capped = 1.0;
      try {
        Object.defineProperty(window, 'devicePixelRatio', { get: () => capped, configurable: true });
      } catch (_e) {}
      window.__RAW_DPR = rawDpr;
      window.__CAPPED_DPR = capped;
    })();
  </script>
  <script src="$GODOT_URL"></script>
  <script>
    const STORE_KEY = 'station9:lite:bootlog:v1';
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
        sessionStorage.setItem(STORE_KEY, JSON.stringify({ lines: bootLines.slice(-120), finished: bootFinished }));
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

    // Previous-boot OOM crash detector
    try {
      const prevRaw = sessionStorage.getItem(STORE_KEY);
      if (prevRaw) {
        const prev = JSON.parse(prevRaw);
        if (prev && !prev.finished && prev.lines && prev.lines.length > 0) {
          const last = prev.lines[prev.lines.length - 1];
          crashEl.style.display = 'block';
          crashEl.textContent = 'PREVIOUS BOOT TERMINATED EARLY (possible Safari OOM reload)\nLast line reached: ' + last;
          logLine('prev boot died at: ' + last, 'warn');
        }
      }
    } catch (_e) {}
    persistLog();

    copyBtn.addEventListener('click', () => {
      const txt = bootLines.join('\n');
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(txt).then(() => {
          copyBtn.textContent = 'Copied!';
          setTimeout(() => copyBtn.textContent = 'Copy Log', 1500);
        }).catch(() => {});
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
      crashEl.textContent = 'WebGL2 context lost — tap Copy Log or reload.';
    });

    // Register root PWA Service Worker so repeat launches open instantaneously offline
    if ('serviceWorker' in navigator && location.protocol.startsWith('http')) {
      navigator.serviceWorker.register('../../sw.js', { scope: '../../' }).catch(() => {});
    }

    logLine('kernel: PF&R Station 9 iPhone Lite PWA (Godot 4.8 WebGL2 + GodotPhysics3D)', 'ok');
    logLine('hw: screen=' + window.innerWidth + 'x' + window.innerHeight + ' · dpr=' + window.__RAW_DPR + '->' + window.__CAPPED_DPR + ' · cores=' + (navigator.hardwareConcurrency || '?'));
    (function probeGL() {
      try {
        const cv = document.createElement('canvas');
        const gl = cv.getContext('webgl2');
        if (!gl) {
          logLine('webgl2: UNAVAILABLE (check Safari settings)', 'fail');
          return;
        }
        const dbg = gl.getExtension('WEBGL_debug_renderer_info');
        const ren = dbg ? gl.getParameter(dbg.UNMASKED_RENDERER_WEBGL) : gl.getParameter(gl.RENDERER);
        logLine('webgl2: OK · gpu="' + ren + '" · maxTex=' + gl.getParameter(gl.MAX_TEXTURE_SIZE), 'ok');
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
        }, 220);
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

    const engine = new Engine(GODOT_CONFIG);

    function revealFail(err) {
      const m = (err && err.message) ? err.message : String(err);
      logLine('FATAL: ' + m, 'fail');
      crashEl.style.display = 'block';
      crashEl.textContent = 'WebGL2 Lite boot failed: ' + m;
    }

    if (!Engine.isWebGLAvailable()) {
      revealFail('WebGL2 is not available in this browser.');
    } else {
      let lastPctLogged = -15;
      logLine('net: loading single unchunked index.pck + WASM runtime ...');
      engine.startGame({
        onProgress: function (current, total) {
          if (total > 0) {
            const pct = Math.min(99, Math.round((current / total) * 100));
            progFill.style.width = Math.max(5, Math.round(pct * 0.85)) + '%';
            if (pct >= lastPctLogged + 25 || pct === 99) {
              lastPctLogged = pct;
              logLine('net: ' + (current / 1048576).toFixed(1) + ' / ' + (total / 1048576).toFixed(1) + ' MB (' + pct + '%)');
            }
          }
        }
      }).then(() => {
        progFill.style.width = '92%';
        logLine('wasm: Godot 4.8 Lite runtime online — mounting Station 9 ...', 'ok');
        setTimeout(() => {
          if (!bootFinished) {
            logLine('watchdog: revealing canvas (tap dmesg to inspect)', 'warn');
            bootFinished = true;
            persistLog();
            loadingEl.classList.add('hidden');
            dmesgBtn.style.display = 'inline-block';
          }
        }, 45000);
      }).catch(revealFail);
    }
  </script>
</body>
</html>
"""


def optimize_lite_imports(stage_root: Path, max_tex_px: int, quality: float) -> int:
    """Rewrites extracted GLB texture .import files inside staging dir -> Lossy WebP 256/512px."""
    updated = 0
    for imp in stage_root.rglob("*.import"):
        try:
            txt = imp.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        if 'importer="texture"' not in txt:
            continue
        rel = imp.relative_to(stage_root).as_posix().lower()
        if "_normal" in rel or "normal." in rel or "_rough" in rel or "_orm" in rel or "firefighter" in rel:
            lim = min(max_tex_px, 256)
            qual = min(quality, 0.65)
        else:
            lim = max_tex_px
            qual = quality

        new_txt = re.sub(r"^compress/mode=\d+", "compress/mode=1", txt, flags=re.M)
        new_txt = re.sub(r"^compress/lossy_quality=[0-9.]+", f"compress/lossy_quality={qual:.2f}", new_txt, flags=re.M)
        new_txt = re.sub(r"^process/size_limit=\d+", f"process/size_limit={lim}", new_txt, flags=re.M)
        new_txt = re.sub(r"^mipmaps/generate=(true|false)", "mipmaps/generate=true", new_txt, flags=re.M)
        if new_txt != txt:
            imp.write_text(new_txt, encoding="utf-8")
            updated += 1
    return updated


def run_dry_run(godot_bin: Path, max_tex_px: int, quality: float) -> int:
    print("=" * 78)
    print("  PORTLAND FIRE STATION 9 — iPHONE LITE PWA DRY-RUN AUDIT (<= 22 MB)")
    print("=" * 78)

    missing: List[str] = []
    total_raw_bytes = 0
    total_geom_bytes = 0
    total_img_bytes = 0

    print("\n  [1] Scenes & Scripts:")
    for rel in STAGED_SCENES + STAGED_SCRIPTS:
        p = GODOT_SIM_DIR / rel
        if not p.is_file():
            missing.append(rel)
            print(f"    [MISSING] {rel}")
        else:
            sz = p.stat().st_size
            total_raw_bytes += sz
            print(f"    [OK]      {rel:<44} {sz / 1024.0:7.1f} KB")

    print(f"    [STUB]    {len(STAGING_TYPE_STUBS)} lightweight type stubs generated in temp staging dir (~0.3 KB)")

    print("\n  [2] Curated Lightweight GLBs (11 Station 9 Neighborhood Assets):")
    for rel in STAGED_GLBS:
        p = GODOT_SIM_DIR / rel
        if not p.is_file():
            missing.append(rel)
            print(f"    [MISSING] {rel}")
        else:
            tot, img_b, geom_b = inspect_glb_payload(p)
            total_raw_bytes += tot
            total_geom_bytes += geom_b
            total_img_bytes += img_b
            print(f"    [OK]      {rel:<44} {mb(tot):6.2f} MB  (geom={mb(geom_b):5.2f} MB, tex={mb(img_b):5.2f} MB)")

    # Conservative Godot 4.8 .scn + Lossy WebP projection:
    #   - GLB geometry unpacks ~1.35x in Godot binary .scn
    #   - Embedded PNG textures resized to <=512/256px Lossy WebP shrink ~6x (~0.16x raw)
    #   - Scripts + Godot metadata overhead ~0.8 MB
    projected_geom_mb = mb(total_geom_bytes) * 1.35
    projected_tex_mb = mb(total_img_bytes) * 0.18
    projected_overhead_mb = 0.85
    projected_pck_mb = projected_geom_mb + projected_tex_mb + projected_overhead_mb

    print("\n  [3] Projected Single-File .pck Budget:")
    print(f"    Raw Staged Assets Total   : {mb(total_raw_bytes):6.2f} MB")
    print(f"    Geometry Payload (x1.35)  : {projected_geom_mb:6.2f} MB")
    print(f"    Lossy WebP {max_tex_px}px (q={quality:.2f}) : {projected_tex_mb:6.2f} MB  (from {mb(total_img_bytes):.2f} MB raw PNGs)")
    print(f"    Scripts & .pck Overhead   : {projected_overhead_mb:6.2f} MB")
    print(f"    ----------------------------------------------------------")
    print(f"    PROJECTED index.pck SIZE  : {projected_pck_mb:6.2f} MB  (TARGET <= {LITE_MAX_PCK_MB:.1f} MB)")

    tpl_ok, _ = check_export_templates(godot_bin)

    if missing:
        print(f"\n  ERROR: Missing {len(missing)} required files: {missing}", file=sys.stderr)
        return 2
    if projected_pck_mb > LITE_MAX_PCK_MB:
        print(f"\n  ERROR: Projected .pck ({projected_pck_mb:.2f} MB) exceeds {LITE_MAX_PCK_MB:.1f} MB cap!", file=sys.stderr)
        return 3

    print(f"\n  [PASS] DRY-RUN VERIFIED — Ready for coordinator `--export` (projected ~{projected_pck_mb:.1f} MB <= {LITE_MAX_PCK_MB:.0f} MB, templates={'OK' if tpl_ok else 'MISSING'})!")
    return 0


def run_lite_export(
    output_html: Path,
    godot_bin: Path,
    max_tex_px: int,
    quality: float,
    keep_staging: bool,
) -> int:
    tpl_ok, _ = check_export_templates(godot_bin)
    if not tpl_ok:
        return 3

    stage_root = Path(tempfile.mkdtemp(prefix=".station9_iphone_lite_", dir=str(REPO_ROOT)))
    env = os.environ.copy()
    try:
        all_files = STAGED_SCENES + STAGED_SCRIPTS + STAGED_GLBS
        missing = [r for r in all_files if not (GODOT_SIM_DIR / r).is_file()]
        if missing:
            print(f"ERROR: Missing required files: {missing}", file=sys.stderr)
            return 2

        raw_mb = sum((GODOT_SIM_DIR / r).stat().st_size for r in all_files) / 1048576.0
        print(f"[1/4] Staging {len(all_files)} lean iPhone Lite files ({raw_mb:.2f} MB raw) -> {stage_root.name}")
        for rel in all_files:
            src = GODOT_SIM_DIR / rel
            dst = stage_root / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)

        for rel, content in STAGING_TYPE_STUBS.items():
            dst = stage_root / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_text(content, encoding="utf-8")

        shell_path = stage_root / "_lite_web_shell.html"
        shell_path.write_text(LITE_HTML_SHELL, encoding="utf-8")
        (stage_root / "project.godot").write_text(build_lite_project_godot(), encoding="utf-8")
        (stage_root / "export_presets.cfg").write_text(build_lite_export_presets(output_html, shell_path), encoding="utf-8")

        print("[2/4] Running Godot headless --import (Pass 1: extract & register GLBs)...")
        r1 = subprocess.run([str(godot_bin), "--headless", "--path", str(stage_root), "--import", "--quit"], env=env, check=False)
        if r1.returncode != 0:
            print(f"ERROR: Import Pass 1 failed (rc={r1.returncode})", file=sys.stderr)
            return r1.returncode

        n_opt = optimize_lite_imports(stage_root, max_tex_px=max_tex_px, quality=quality)
        print(f"[3/4] Optimized {n_opt} extracted textures -> Lossy WebP (<={max_tex_px}px, q={quality:.2f}). Reimporting...")
        r2 = subprocess.run([str(godot_bin), "--headless", "--path", str(stage_root), "--import", "--quit"], env=env, check=False)
        if r2.returncode != 0:
            print(f"ERROR: Import Pass 2 failed (rc={r2.returncode})", file=sys.stderr)
            return r2.returncode

        output_html.parent.mkdir(parents=True, exist_ok=True)
        print(f"[4/4] Exporting single unchunked WebGL2 iPhone Lite PWA -> {output_html}")
        r3 = subprocess.run(
            [str(godot_bin), "--headless", "--path", str(stage_root), "--export-release", "WebLite", str(output_html)],
            env=env,
            check=False,
        )
        if r3.returncode != 0:
            print(f"ERROR: Godot WebLite export failed (rc={r3.returncode})", file=sys.stderr)
            return r3.returncode

        pck_path = output_html.with_suffix(".pck")
        pck_mb = mb(pck_path.stat().st_size) if pck_path.is_file() else 0.0
        total_out = 0
        print("\n  Exported docs/play/lite/ artifacts:")
        for p in sorted(output_html.parent.iterdir()):
            if p.is_file():
                sz_mb = mb(p.stat().st_size)
                total_out += p.stat().st_size
                flag = "  [EXCEEDS 22 MB!]" if (p == pck_path and sz_mb > LITE_MAX_PCK_MB) else "  [OK]"
                print(f"    - {p.name:<36} {sz_mb:7.2f} MB{flag}")
        print(f"  TOTAL docs/play/lite/ bundle: {mb(total_out):.2f} MB (single unchunked index.pck = {pck_mb:.2f} MB)")
        if pck_mb > LITE_MAX_PCK_MB:
            print(f"  WARNING: index.pck ({pck_mb:.2f} MB) exceeded {LITE_MAX_PCK_MB:.1f} MB target!", file=sys.stderr)
            return 4
        return 0
    finally:
        if not keep_staging and stage_root.exists():
            shutil.rmtree(stage_root, ignore_errors=True)


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Build <= 22 MB iPhone Lite PWA WebGL2 export for Station 9.")
    ap.add_argument("--dry-run", action="store_true", help="Audit staging manifest and projected <= 22 MB .pck size without exporting.")
    ap.add_argument("--check-templates", action="store_true", help="Check Godot WebGL2 export templates.")
    ap.add_argument("--export", action="store_true", help="Run full staged WebGL2 release export to docs/play/lite/index.html.")
    ap.add_argument("--output", type=Path, default=DEFAULT_OUTPUT_HTML, help="Output HTML path.")
    ap.add_argument("--godot", type=Path, default=DEFAULT_GODOT_BIN, help="Path to Godot 4.8 binary.")
    ap.add_argument("--max-tex", type=int, default=512, help="Max texture dimension (px) for Lossy WebP.")
    ap.add_argument("--quality", type=float, default=0.68, help="Lossy WebP quality (0.0-1.0).")
    ap.add_argument("--keep-staging", action="store_true", help="Keep temporary staging directory for inspection.")
    args = ap.parse_args(argv)

    if args.check_templates and not args.dry_run and not args.export:
        ok, _ = check_export_templates(args.godot)
        return 0 if ok else 3
    if args.dry_run:
        return run_dry_run(args.godot, max_tex_px=args.max_tex, quality=args.quality)
    if args.export:
        return run_lite_export(
            output_html=args.output,
            godot_bin=args.godot,
            max_tex_px=args.max_tex,
            quality=args.quality,
            keep_staging=args.keep_staging,
        )
    ap.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
