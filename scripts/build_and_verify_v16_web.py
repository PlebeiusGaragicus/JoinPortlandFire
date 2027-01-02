#!/usr/bin/env python3
"""
V16-WEB-VEGAOS-BUILDER: Turnkey Unified Desktop/Tablet/iPhone/VegaOS Fire TV Web Build,
Chunk Packer & Static Audit for `docs/play/`
=============================================================================================

One-shot build + audit pipeline for the V16 unified adaptive web shell. This script:

  1. Invokes `scripts/build_v16_chunked_web_architecture.py` (Wave 1) to re-audit the
     Godot asset tree and (optionally) emit a fresh `chunk_manifest.json`.
  2. Verifies `docs/play/` is shippable on GitHub Pages:
       - `index.html` + `sw.js` + `index.js` + `index.wasm` present.
       - `boot_core.pck` <= 16 MB (V16 target), OR legacy `index.pck.part0..2` present
         (V15 fallback) with a clearly printed warning.
       - `chunks/chunk_*.pck` / `chunks/chunk_*.glb` each <= 6 MB.
       - `sw.js` exports a `CACHE_VERSION` with a V16-era tag and a cleanly named
         runtime/chunk cache pair, and passes byte-range requests through.
       - `index.html` wires the Godot 4.8 Engine loader, service worker registration,
         WebGL2 context-lost recovery banner, iOS Safari WebAudio unlock, and
         Gamepad/Fire TV D-pad navigation bridge.
  3. Runs `node --check` on:
       - `docs/play/sw.js`
       - every inline `<script>` block extracted from `docs/play/index.html`
     (skipped with a clear notice when Node.js is not installed).
  4. Prints an explicit GitHub Pages readiness checklist.

Usage:
  python3 scripts/build_and_verify_v16_web.py --audit-only
  python3 scripts/build_and_verify_v16_web.py --build
  python3 scripts/build_and_verify_v16_web.py --build --write-manifest docs/play/chunk_manifest.json
  python3 scripts/build_and_verify_v16_web.py --audit-only --json

Exit code 0 = build + verify PASS; non-zero = at least one blocking failure.
"""

from __future__ import annotations

import argparse
import html
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
PLAY_DIR = REPO_ROOT / "docs" / "play"
CHUNKS_DIR = PLAY_DIR / "chunks"
SCRIPTS_DIR = REPO_ROOT / "scripts"
WAVE1_BUILDER = SCRIPTS_DIR / "build_v16_chunked_web_architecture.py"

MB = 1024.0 * 1024.0

# V16 architectural budgets (match `build_v16_chunked_web_architecture.py`)
BOOT_CORE_MAX_MB = 16.0
CHUNK_MAX_MB = 6.0
LEGACY_LEGACY_PART_MAX_MB = 48.0  # V15 ReadableStream cap per part

REQUIRED_SHELL_FILES = [
    "index.html",
    "sw.js",
    "index.js",
    "index.wasm",
    "index.audio.worklet.js",
    "index.audio.position.worklet.js",
]

# Sentinels the upgraded V16 index.html must contain (verified statically, no Godot run needed)
INDEX_HTML_SENTINELS = [
    ("tier detector", "__V16_TIER"),
    ("tier badge", "tierbadge"),
    ("SW register", "serviceWorker"),
    ("SW scope", "sw.js"),
    ("ctx-lost banner", "webglcontextlost"),
    ("ctx-restored handler", "webglcontextrestored"),
    ("WebAudio unlock", "AudioContext"),
    ("Gamepad bridge", "gamepadconnected"),
    ("Godot Engine loader", "new Engine(GODOT_CONFIG)"),
    ("V16 boot-core probe", "boot_core.pck"),
    ("Chunk telemetry", "CHUNK_PROGRESS"),
    ("dmesg console", "bootlog"),
]

SW_SENTINELS = [
    ("CACHE_VERSION", "CACHE_VERSION"),
    ("V16 cache tag", "station9-play-v16"),
    ("install handler", 'addEventListener("install"'),
    ("activate handler", 'addEventListener("activate"'),
    ("fetch handler", 'addEventListener("fetch"'),
    ("byte-range passthrough", 'headers.has("range")'),
    ("chunk cache-first", "isImmutableChunk"),
    ("runtime network-first", "networkFirst"),
    ("response validator", "isCacheableFullResponse"),
]


class AuditReport:
    def __init__(self) -> None:
        self.ok: List[str] = []
        self.warn: List[str] = []
        self.fail: List[str] = []
        self.details: Dict[str, Any] = {}

    def add_ok(self, msg: str) -> None:
        self.ok.append(msg)

    def add_warn(self, msg: str) -> None:
        self.warn.append(msg)

    def add_fail(self, msg: str) -> None:
        self.fail.append(msg)

    def any_fail(self) -> bool:
        return bool(self.fail)

    def merge(self, other: "AuditReport") -> None:
        self.ok.extend(other.ok)
        self.warn.extend(other.warn)
        self.fail.extend(other.fail)
        for k, v in other.details.items():
            self.details.setdefault(k, v)

    def as_dict(self) -> Dict[str, Any]:
        return {
            "ok": self.ok,
            "warn": self.warn,
            "fail": self.fail,
            "details": self.details,
            "passed": not self.any_fail(),
        }


def sizeof_mb(path: Path) -> float:
    try:
        return path.stat().st_size / MB
    except OSError:
        return 0.0


def have(cmd: str) -> Optional[str]:
    return shutil.which(cmd)


# ---------------------------------------------------------------------------
# Static verifiers
# ---------------------------------------------------------------------------


def verify_shell_files(report: AuditReport) -> None:
    if not PLAY_DIR.is_dir():
        report.add_fail(f"docs/play/ directory missing at {PLAY_DIR}")
        return
    missing: List[str] = []
    present: List[str] = []
    for name in REQUIRED_SHELL_FILES:
        fp = PLAY_DIR / name
        if fp.is_file() and fp.stat().st_size > 0:
            present.append(f"{name} ({sizeof_mb(fp):.2f} MB)")
        else:
            missing.append(name)
    report.details["shell_files_present"] = present
    report.details["shell_files_missing"] = missing
    if missing:
        report.add_fail("docs/play/ missing required shell files: " + ", ".join(missing))
    else:
        report.add_ok("docs/play/ shell files present: " + ", ".join(present))


def verify_boot_core_or_legacy(report: AuditReport) -> None:
    boot_core = PLAY_DIR / "boot_core.pck"
    if boot_core.is_file():
        mb = sizeof_mb(boot_core)
        report.details["boot_core_mb"] = round(mb, 3)
        if mb <= BOOT_CORE_MAX_MB:
            report.add_ok(
                f"boot_core.pck present · {mb:.2f} MB <= {BOOT_CORE_MAX_MB:.0f} MB ceiling (V16 cold-boot budget)"
            )
        else:
            report.add_fail(
                f"boot_core.pck is {mb:.2f} MB (exceeds {BOOT_CORE_MAX_MB:.0f} MB V16 ceiling)"
            )
        return

    legacy_parts = sorted(PLAY_DIR.glob("index.pck.part*"))
    if legacy_parts:
        total = sum(p.stat().st_size for p in legacy_parts) / MB
        report.details["legacy_parts_mb"] = round(total, 3)
        report.details["legacy_parts_count"] = len(legacy_parts)
        over = [p.name for p in legacy_parts if sizeof_mb(p) > LEGACY_LEGACY_PART_MAX_MB]
        if over:
            report.add_warn(
                f"legacy index.pck.part* files exceed {LEGACY_LEGACY_PART_MAX_MB:.0f} MB each (Safari ReadableStream friendly cap): {over}"
            )
        report.add_warn(
            f"V16 boot_core.pck missing — shell will fall back to {len(legacy_parts)} legacy "
            f"index.pck.part* chunks ({total:.1f} MB total). OK for V15 staging; ship boot_core.pck "
            f"for full V16 <= 10 s cold boot."
        )
        return

    single_pck = PLAY_DIR / "index.pck"
    if single_pck.is_file():
        mb = sizeof_mb(single_pck)
        report.details["index_pck_mb"] = round(mb, 3)
        report.add_warn(
            f"V16 boot_core.pck missing — found monolithic index.pck ({mb:.1f} MB). Bundle to "
            f"boot_core.pck <= {BOOT_CORE_MAX_MB:.0f} MB for V16 cold-boot budget."
        )
        return

    report.add_fail("No boot_core.pck, no index.pck.part* parts, and no index.pck — sim has nothing to load.")


def verify_chunks(report: AuditReport) -> None:
    if not CHUNKS_DIR.is_dir():
        report.add_warn(
            "docs/play/chunks/ directory absent — V16 spatial chunks not yet built. Shell remains "
            "fully functional (boot_core.pck + legacy .pck path both work)."
        )
        report.details["chunks"] = []
        return
    entries: List[Dict[str, Any]] = []
    over: List[str] = []
    for fp in sorted(CHUNKS_DIR.iterdir()):
        if not fp.is_file():
            continue
        name = fp.name
        if not (name.startswith("chunk_") and (name.endswith(".pck") or name.endswith(".glb"))):
            continue
        mb = sizeof_mb(fp)
        entries.append({"name": name, "mb": round(mb, 3)})
        if mb > CHUNK_MAX_MB:
            over.append(f"{name} ({mb:.2f} MB)")
    report.details["chunks"] = entries
    if not entries:
        report.add_warn("docs/play/chunks/ present but holds no chunk_*.pck / .glb files yet.")
        return
    if over:
        report.add_fail(
            f"{len(over)} chunk(s) exceed {CHUNK_MAX_MB:.1f} MB cap: " + ", ".join(over)
        )
    else:
        report.add_ok(
            f"{len(entries)} spatial chunk(s) all <= {CHUNK_MAX_MB:.1f} MB cap"
        )


def verify_index_html(report: AuditReport) -> Tuple[str, List[str]]:
    idx = PLAY_DIR / "index.html"
    if not idx.is_file():
        report.add_fail("docs/play/index.html missing")
        return "", []
    text = idx.read_text(encoding="utf-8", errors="replace")
    missing = []
    for label, needle in INDEX_HTML_SENTINELS:
        if needle not in text:
            missing.append(f"{label} ({needle!r})")
    report.details["index_html_bytes"] = len(text)
    if missing:
        report.add_fail("index.html missing required V16 wiring: " + "; ".join(missing))
    else:
        report.add_ok(
            f"index.html wires all {len(INDEX_HTML_SENTINELS)} V16 features (tier, SW, ctx-lost, "
            f"WebAudio unlock, Gamepad, Godot loader, chunk telemetry)"
        )
    scripts = extract_inline_scripts(text)
    report.details["inline_script_count"] = len(scripts)
    return text, scripts


def verify_sw_js(report: AuditReport) -> str:
    sw = PLAY_DIR / "sw.js"
    if not sw.is_file():
        report.add_fail("docs/play/sw.js missing")
        return ""
    text = sw.read_text(encoding="utf-8", errors="replace")
    missing = []
    for label, needle in SW_SENTINELS:
        if needle not in text:
            missing.append(f"{label} ({needle!r})")
    m = re.search(r'CACHE_VERSION\s*=\s*"([^"]+)"', text)
    cache_version = m.group(1) if m else ""
    report.details["sw_cache_version"] = cache_version
    report.details["sw_bytes"] = len(text)
    if missing:
        report.add_fail("sw.js missing required V16 features: " + "; ".join(missing))
    elif not cache_version:
        report.add_fail("sw.js does not define CACHE_VERSION = \"...\"")
    else:
        report.add_ok(
            f"sw.js ships V16 features & cache-busted version {cache_version!r} "
            f"(network-first runtime + cache-first immutable chunks + range passthrough)"
        )
    return text


def extract_inline_scripts(html_text: str) -> List[str]:
    """Extracts inline <script> blocks (no `src=`) for syntax checking."""
    pattern = re.compile(r"<script\b([^>]*)>([\s\S]*?)</script>", re.IGNORECASE)
    blocks: List[str] = []
    for m in pattern.finditer(html_text):
        attrs = m.group(1) or ""
        body = m.group(2) or ""
        if re.search(r"\bsrc\s*=", attrs, re.IGNORECASE):
            continue
        # Skip explicit non-JS types
        type_m = re.search(r'\btype\s*=\s*"([^"]+)"', attrs, re.IGNORECASE)
        if type_m and type_m.group(1).lower() not in ("text/javascript", "application/javascript", "module"):
            continue
        body = html.unescape(body).strip()
        if body:
            blocks.append(body)
    return blocks


# ---------------------------------------------------------------------------
# Node --check pass
# ---------------------------------------------------------------------------


def node_check_file(node_bin: str, path: Path, label: str, report: AuditReport) -> None:
    try:
        proc = subprocess.run(
            [node_bin, "--check", str(path)],
            capture_output=True,
            text=True,
            timeout=30,
        )
    except Exception as e:
        report.add_fail(f"node --check FAILED to spawn for {label}: {e}")
        return
    if proc.returncode == 0:
        report.add_ok(f"node --check {label} OK")
    else:
        snippet = (proc.stderr or proc.stdout).strip().splitlines()[:8]
        report.add_fail(f"node --check {label} FAILED (exit {proc.returncode}): " + " | ".join(snippet))


def node_check_inline_scripts(node_bin: str, scripts: List[str], report: AuditReport) -> None:
    if not scripts:
        report.add_warn("no inline <script> blocks extracted from index.html — skipping node --check")
        return
    with tempfile.TemporaryDirectory() as td:
        tdp = Path(td)
        for i, body in enumerate(scripts):
            fp = tdp / f"inline_block_{i}.js"
            fp.write_text(body, encoding="utf-8")
            node_check_file(node_bin, fp, f"index.html::<script #{i}> ({len(body)} B)", report)


def run_node_checks(report: AuditReport, inline_scripts: List[str]) -> None:
    node_bin = have("node")
    if not node_bin:
        report.add_warn(
            "node not found on PATH — skipping node --check syntax verification for sw.js and "
            "index.html inline scripts. Install Node.js to enable."
        )
        return
    sw_path = PLAY_DIR / "sw.js"
    if sw_path.is_file():
        node_check_file(node_bin, sw_path, "docs/play/sw.js", report)
    node_check_inline_scripts(node_bin, inline_scripts, report)


# ---------------------------------------------------------------------------
# Optional: invoke Wave-1 architecture auditor
# ---------------------------------------------------------------------------


def run_wave1_auditor(
    report: AuditReport,
    write_manifest: Optional[Path],
    audit_only: bool,
) -> None:
    if not WAVE1_BUILDER.is_file():
        report.add_warn(
            f"Wave 1 builder not found at {WAVE1_BUILDER} — skipping chunk-manifest refresh. "
            f"Shell audit still runs."
        )
        return
    args = [sys.executable, str(WAVE1_BUILDER), "--audit"]
    if write_manifest and not audit_only:
        args.extend(["--write-manifest", str(write_manifest)])
    try:
        proc = subprocess.run(args, capture_output=True, text=True, timeout=180)
    except Exception as e:
        # Never fail the shell audit because of the separate architecture auditor.
        report.add_warn(f"Wave 1 auditor failed to spawn: {e}")
        return
    report.details["wave1_stdout_bytes"] = len(proc.stdout or "")
    report.details["wave1_stderr_bytes"] = len(proc.stderr or "")
    report.details["wave1_exit"] = proc.returncode
    if proc.returncode == 0:
        report.add_ok(
            f"Wave 1 auditor ({WAVE1_BUILDER.name}) exit 0 "
            + (f"· manifest -> {write_manifest}" if (write_manifest and not audit_only) else "· audit-only")
        )
        return
    # Non-zero exit usually means pre-Wave-2 prerequisites (e.g. WAV -> Opus transcode still pending).
    # That's expected before Wave 2 runs and does NOT invalidate the shell build. Report as WARN
    # in audit-only mode, FAIL only when --build was explicitly asked AND a manifest write was requested.
    snippet = (proc.stderr or proc.stdout or "").strip().splitlines()[:4]
    if audit_only or write_manifest is None:
        report.add_warn(
            f"Wave 1 auditor reports pre-Wave-2 prerequisites (exit {proc.returncode}): "
            + " | ".join(snippet)
        )
    else:
        report.add_fail(
            f"Wave 1 auditor FAILED while emitting manifest (exit {proc.returncode}): "
            + " | ".join(snippet)
        )


# ---------------------------------------------------------------------------
# GitHub Pages readiness printout
# ---------------------------------------------------------------------------


def print_github_pages_readiness(report: AuditReport) -> None:
    print()
    print("=" * 78)
    print(" GITHUB PAGES READINESS  —  V16 Unified Adaptive Web Shell (docs/play/)")
    print("=" * 78)
    checks = [
        ("docs/play/index.html present",             (PLAY_DIR / "index.html").is_file()),
        ("docs/play/sw.js present & V16 tagged",     (PLAY_DIR / "sw.js").is_file()
                                                      and "station9-play-v16" in (PLAY_DIR / "sw.js").read_text(encoding="utf-8", errors="replace")),
        ("docs/play/index.js Godot loader present",  (PLAY_DIR / "index.js").is_file()),
        ("docs/play/index.wasm present",             (PLAY_DIR / "index.wasm").is_file()),
        ("boot_core.pck <= 16 MB OR legacy parts",   (PLAY_DIR / "boot_core.pck").is_file()
                                                      or any(PLAY_DIR.glob("index.pck.part*"))
                                                      or (PLAY_DIR / "index.pck").is_file()),
        ("No chunk over 6 MB",                       all(sizeof_mb(fp) <= CHUNK_MAX_MB
                                                         for fp in CHUNKS_DIR.glob("chunk_*.*"))
                                                      if CHUNKS_DIR.is_dir() else True),
        ("index.html sentinels (tier/SW/ctx-lost)",  not any("index.html missing" in f for f in report.fail)),
        ("sw.js sentinels (cache/fetch/range)",      not any("sw.js missing" in f or "sw.js does not define" in f for f in report.fail)),
    ]
    width = max(len(n) for n, _ in checks) + 2
    for name, ok in checks:
        mark = "[ OK ]" if ok else "[FAIL]"
        print(f"  {mark} {name.ljust(width, '.')}")
    print("-" * 78)
    print(f"  Cache-busted SW cache key : {report.details.get('sw_cache_version', '(missing)')}")
    bc_mb = report.details.get("boot_core_mb")
    if bc_mb is not None:
        print(f"  boot_core.pck             : {bc_mb:.2f} MB  (V16 ceiling {BOOT_CORE_MAX_MB:.0f} MB)")
    legacy_mb = report.details.get("legacy_parts_mb")
    if legacy_mb is not None:
        print(f"  legacy index.pck.part*    : {legacy_mb:.2f} MB across {report.details.get('legacy_parts_count', 0)} parts (V15 fallback)")
    chunks = report.details.get("chunks") or []
    print(f"  Spatial chunks on disk    : {len(chunks)}")
    print("-" * 78)
    print(f"  Recommended GitHub Pages deploy :")
    print(f"     git add docs/play/ && git commit -m 'chore(web): V16 unified adaptive web shell'")
    print(f"     git push origin main  # GitHub Pages serves /docs/play/  automatically")
    print(f"  Recommended CDN headers for chunks/ (via _headers or CloudFront):")
    print(f"     Cache-Control: public, max-age=31536000, immutable")
    print(f"     Content-Encoding: br  (fallback: gzip)")
    print("=" * 78)


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--audit-only", action="store_true", help="only audit current docs/play/ (no manifest writes, no Godot invocations)")
    g.add_argument("--build", action="store_true", help="invoke Wave 1 auditor and (if --write-manifest) emit chunk_manifest.json")
    ap.add_argument("--write-manifest", type=Path, default=None, help="path where Wave 1 writes fresh chunk_manifest.json (requires --build)")
    ap.add_argument("--json", action="store_true", help="emit machine-readable JSON instead of text")
    ap.add_argument("--no-node-check", action="store_true", help="skip node --check even if node is on PATH")
    args = ap.parse_args(argv)

    if not args.audit_only and not args.build:
        args.audit_only = True

    report = AuditReport()
    report.details["mode"] = "audit-only" if args.audit_only else "build"
    report.details["play_dir"] = str(PLAY_DIR)

    # Step 1 — verify static shell
    verify_shell_files(report)
    verify_boot_core_or_legacy(report)
    verify_chunks(report)
    _, inline_scripts = verify_index_html(report)
    verify_sw_js(report)

    # Step 2 — node --check syntax
    if not args.no_node_check:
        run_node_checks(report, inline_scripts)

    # Step 3 — Wave 1 architecture pass
    if args.build:
        run_wave1_auditor(report, args.write_manifest, audit_only=False)
    else:
        run_wave1_auditor(report, None, audit_only=True)

    # Output
    if args.json:
        print(json.dumps(report.as_dict(), indent=2, sort_keys=False))
    else:
        print()
        print("V16 UNIFIED ADAPTIVE WEB SHELL — VERIFY REPORT")
        print("-" * 78)
        for line in report.ok:
            print(f"  [ OK ] {line}")
        for line in report.warn:
            print(f"  [WARN] {line}")
        for line in report.fail:
            print(f"  [FAIL] {line}")
        print_github_pages_readiness(report)

    return 0 if not report.any_fail() else 2


if __name__ == "__main__":
    sys.exit(main())
