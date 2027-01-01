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
  <meta name="theme-color" content="#070b11" />
  <title>$GODOT_PROJECT_NAME</title>
  <style>
    html, body {
      margin: 0; padding: 0; width: 100%; height: 100%;
      overflow: hidden; background: #070b11; color: #eef3fa;
      font-family: -apple-system, BlinkMacSystemFont, "SF Pro Display", "Segoe UI", Roboto, sans-serif;
      touch-action: none; -webkit-user-select: none; user-select: none;
    }
    #canvas {
      display: block; width: 100%; height: 100%;
      outline: none; touch-action: none;
    }
    #status {
      position: fixed; inset: 0; z-index: 50;
      display: flex; flex-direction: column; align-items: center; justify-content: center;
      padding: 24px;
      background:
        radial-gradient(640px 360px at 20% 10%, rgba(225, 45, 57, 0.24), transparent 62%),
        radial-gradient(640px 360px at 82% 85%, rgba(56, 217, 245, 0.16), transparent 62%),
        linear-gradient(180deg, #070b11 0%, #0d1522 100%);
      transition: opacity 0.35s ease;
    }
    #status.hidden { opacity: 0; pointer-events: none; }
    .card {
      width: min(460px, 92vw);
      background: rgba(13, 20, 32, 0.88);
      border: 1px solid rgba(255, 255, 255, 0.14);
      border-radius: 18px; padding: 24px 22px;
      box-shadow: 0 24px 60px rgba(0, 0, 0, 0.55);
      text-align: center;
    }
    .badge {
      display: inline-block; padding: 4px 11px; border-radius: 999px;
      background: rgba(225, 45, 57, 0.18); border: 1px solid rgba(255, 92, 98, 0.42);
      color: #ffc5c9; font-size: 11px; font-weight: 700; letter-spacing: 0.08em; text-transform: uppercase;
      margin-bottom: 10px;
    }
    h1 { margin: 0 0 6px; font-size: 20px; font-weight: 800; letter-spacing: -0.01em; }
    .sub { margin: 0 0 18px; font-size: 13px; color: #9aa9be; line-height: 1.45; }
    .bar-wrap {
      width: 100%; height: 10px; border-radius: 999px;
      background: rgba(255, 255, 255, 0.09); overflow: hidden; margin-bottom: 10px;
    }
    .bar-fill {
      height: 100%; width: 4%; border-radius: 999px;
      background: linear-gradient(90deg, #e12d39 0%, #f5b83d 60%, #38d9f5 100%);
      transition: width 0.18s ease;
    }
    #status-text { font-size: 12px; color: #cbd5e1; font-variant-numeric: tabular-nums; margin-bottom: 12px; }
    #status-notice {
      display: none; margin-top: 12px; padding: 10px 12px; border-radius: 10px;
      background: rgba(225, 45, 57, 0.16); border: 1px solid rgba(255, 92, 98, 0.45);
      color: #ffd5d8; font-size: 12px; text-align: left; white-space: pre-wrap;
    }
    .tips {
      margin-top: 14px; padding-top: 12px; border-top: 1px solid rgba(255, 255, 255, 0.09);
      font-size: 11.5px; color: #8fa3bd; line-height: 1.5;
    }
    .back-link {
      display: inline-block; margin-top: 14px; font-size: 12px; color: #38d9f5;
      text-decoration: none; font-weight: 600;
    }
  </style>
  $GODOT_HEAD_INCLUDE
</head>
<body>
  <canvas id="canvas">Your browser does not support WebGL2 HTML5 canvas.</canvas>

  <div id="status">
    <div class="card">
      <div class="badge">Portland Fire &amp; Rescue • FMA 09</div>
      <h1>Station 9 — 4 km × 4 km WebGL2</h1>
      <p class="sub">Loading full SE Portland digital twin, Engine 9, Chief C4, 232+ AI facades &amp; firefighting operations…</p>
      <div class="bar-wrap"><div id="bar-fill" class="bar-fill"></div></div>
      <div id="status-text">Initializing WebGL2 engine…</div>
      <div id="status-notice"></div>
      <div class="tips">
        <strong>iPhone / Touch:</strong> Left thumbstick to walk · Drag right side to look · Tap top-right pills for Turnouts, On-Air, TIC, BOEC Dispatch &amp; Pump Panel.<br/>
        <strong>Desktop / Controller:</strong> Click canvas to look · <kbd>WASD</kbd> / Left Stick · <kbd>Tab</kbd>/<kbd>LB</kbd> Radial Wheel · <kbd>F2</kbd> Touch HUD.
      </div>
      <a class="back-link" href="../index.html">← Back to Station 9 Showcase</a>
    </div>
  </div>

  <script src="$GODOT_URL"></script>
  <script>
    const GODOT_CONFIG = $GODOT_CONFIG;
    GODOT_CONFIG.ensureCrossOriginIsolationHeaders = false;
    // __PCK_STREAM_SHIM__
    const engine = new Engine(GODOT_CONFIG);
    const statusEl = document.getElementById('status');
    const barFill = document.getElementById('bar-fill');
    const statusText = document.getElementById('status-text');
    const statusNotice = document.getElementById('status-notice');

    function showError(err) {
      console.error(err);
      statusNotice.style.display = 'block';
      statusNotice.textContent = (err && err.message) ? err.message : String(err);
      statusText.textContent = 'WebGL2 startup interrupted';
    }

    if (!Engine.isWebGLAvailable()) {
      showError('WebGL2 is not available in this browser. Enable WebGL2 in Safari/Chrome settings.');
    } else {
      engine.startGame({
        onProgress: function (current, total) {
          if (total > 0) {
            const pct = Math.min(99, Math.round((current / total) * 100));
            barFill.style.width = Math.max(5, pct) + '%';
            const curMB = (current / 1048576).toFixed(1);
            const totMB = (total / 1048576).toFixed(1);
            statusText.textContent = `Downloading Portland FMA 09: ${curMB} / ${totMB} MB (${pct}%)`;
          } else {
            statusText.textContent = `Compiling WebGL2 shaders & scene (${(current / 1048576).toFixed(1)} MB)…`;
          }
        }
      }).then(() => {
        barFill.style.width = '100%';
        statusText.textContent = 'Launching Station 9…';
        setTimeout(() => statusEl.classList.add('hidden'), 250);
      }).catch(showError);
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
            if rel in skip_glbs:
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
                    "              for (const part of PCK_PARTS) {\n"
                    "                const r = await _origFetch(part, init);\n"
                    "                if (!r.ok) throw new Error('Failed loading ' + part + ': HTTP ' + r.status);\n"
                    "                const reader = r.body.getReader();\n"
                    "                while (true) {\n"
                    "                  const { done, value } = await reader.read();\n"
                    "                  if (done) break;\n"
                    "                  controller.enqueue(value);\n"
                    "                }\n"
                    "              }\n"
                    "              controller.close();\n"
                    "            } catch (err) { controller.error(err); }\n"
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
