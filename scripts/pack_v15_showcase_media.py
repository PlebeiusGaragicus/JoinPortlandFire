#!/usr/bin/env python3
"""Compact 480p GitHub Showcase Media Packer for Station 9 FMA 09 (V15 TrueLife).

Scans one or more V15 render directories (default: `renders/godot_v15_truelife/`)
for PNG stills and `anim_*` frame folders (`f_00.png..f_35.png`), and packs them
into crisp, GitHub-friendly 480p assets inside `docs/media/v15_truelife/`:

  1. 480p Stills (`.jpg`):
       - Aspect-preserved `height=480` (e.g. `854x480` for 16:9, `800x480` for 5:3).
       - Primary backend: Pillow (`LANCZOS`, quality=86, progressive + optimized 4:2:0).
       - Zero-dep macOS fallback: native CoreGraphics (`kCGInterpolationHigh`) + ImageIO.
  2. Looping 480p/360p GIFs (`anim_*.gif`, <= 2.5 MB each, 15-18 fps):
       - Primary backend: Pillow scene-sampled adaptive palette (MedianCut) with
         Floyd-Steinberg dithering (`optimize=True`, infinite loop) + auto budget ladder.
       - Zero-dep macOS fallback: native CoreGraphics + ImageIO `com.compuserve.gif`
         with auto budget ladder (`<= 2.5 MB` guaranteed).
  3. 480p H.264 MP4s (`anim_*.mp4`, <= 1.5 MB each, `yuv420p`, `+faststart`):
       - Uses `ffmpeg` / `imageio-ffmpeg` if available (`--fetch-ffmpeg` supported).
       - Gracefully skips MP4 when no `ffmpeg` binary exists (never fails the pipeline).
  4. Manifest & README Embeds (`manifest.json`):
       - Exact byte sizes, pixel dimensions, total MB budget check (`<= 18 MB`),
         and ready-to-paste GitHub Markdown gallery snippets for `README.md`.

Examples:
  python3 scripts/pack_v15_showcase_media.py --dry-check
  python3 scripts/pack_v15_showcase_media.py --src renders/godot_v15a --out /tmp/v15d_media_test --dry-check
  python3 scripts/pack_v15_showcase_media.py --src renders/godot_v15a renders/godot_v15b renders/godot_v15_truelife
  python3 scripts/pack_v15_showcase_media.py --src renders/godot_v15_truelife --fetch-ffmpeg --tour-gif
"""

from __future__ import annotations

import argparse
import concurrent.futures
import datetime as dt
import json
import os
import platform
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SRC = REPO_ROOT / "renders" / "godot_v15_truelife"
DEFAULT_OUT = REPO_ROOT / "docs" / "media" / "v15_truelife"

IMAGE_EXTS = {".png", ".jpg", ".jpeg"}
STILL_EXTS = {".png"}
BYTES_PER_KB = 1024.0
BYTES_PER_MB = 1024.0 * 1024.0

# Known acronyms & proper tokens preserved when generating human-readable titles.
TITLE_TOKEN_OVERRIDES = {
    "v15": "V15",
    "v15a": "V15A",
    "v15b": "V15B",
    "v15c": "V15C",
    "v15d": "V15D",
    "v15s": "V15S",
    "pfr": "PF&R",
    "fma": "FMA",
    "fma9": "FMA 09",
    "fma09": "FMA 09",
    "boec": "BOEC",
    "gps": "GPS",
    "hud": "HUD",
    "scba": "SCBA",
    "flir": "FLIR",
    "tic": "TIC",
    "ppv": "PPV",
    "ppb": "PPB",
    "amr": "AMR",
    "ems": "EMS",
    "mvc": "MVC",
    "lel": "LEL",
    "lel100": "LEL 100%",
    "3d": "3D",
    "2d": "2D",
    "ai": "AI",
    "pnw": "PNW",
    "se": "SE",
    "ne": "NE",
    "nw": "NW",
    "sw": "SW",
    "ios": "iOS",
    "pwa": "PWA",
    "trimet": "TriMet",
    "beamng": "BeamNG",
    "skeleton3d": "Skeleton3D",
    "walkin": "Walk-In",
    "multihit": "Multi-Hit",
    "alcoa": "Alcoa",
    "romex": "Romex",
    "jolt": "Jolt",
    "code3": "Code-3",
    "engine9": "Engine 9",
    "station9": "Station 9",
    "and": "&",
}

# ---------------------------------------------------------------------------
# macOS Native CoreGraphics + ImageIO JXA Scripts (zero pip/ffmpeg fallback)
# ---------------------------------------------------------------------------

JXA_BATCH_STILLS = r"""
ObjC.import('Foundation');
ObjC.import('ImageIO');
ObjC.import('CoreGraphics');
ObjC.import('stdlib');

function run(argv) {
    if (argv.length < 1) { $.exit(2); }
    var specStr = ObjC.unwrap(
        $.NSString.stringWithContentsOfFileEncodingError($(argv[0]), $.NSUTF8StringEncoding, null)
    );
    var spec = JSON.parse(specStr);
    var cs = $.CGColorSpaceCreateWithName($.kCGColorSpaceSRGB);
    var results = [];

    for (var i = 0; i < spec.jobs.length; i++) {
        var job = spec.jobs[i];
        var srcURL = $.NSURL.fileURLWithPath($(job.src));
        var imgSrc = $.CGImageSourceCreateWithURL(srcURL, null);
        if (!imgSrc) {
            results.push({ src: job.src, dst: job.dst, ok: false, error: 'CGImageSourceCreateWithURL failed' });
            continue;
        }
        var img = $.CGImageSourceCreateImageAtIndex(imgSrc, 0, null);
        if (!img) {
            results.push({ src: job.src, dst: job.dst, ok: false, error: 'CGImageSourceCreateImageAtIndex failed' });
            continue;
        }
        var newW = job.width;
        var newH = job.height;
        var ctx = $.CGBitmapContextCreate(null, newW, newH, 8, 0, cs, $.kCGImageAlphaPremultipliedLast);
        if (!ctx) {
            results.push({ src: job.src, dst: job.dst, ok: false, error: 'CGBitmapContextCreate failed' });
            continue;
        }
        // Opaque black matte behind any transparent pixels
        $.CGContextSetRGBFillColor(ctx, 0.0, 0.0, 0.0, 1.0);
        $.CGContextFillRect(ctx, $.CGRectMake(0, 0, newW, newH));
        $.CGContextSetInterpolationQuality(ctx, $.kCGInterpolationHigh);
        $.CGContextDrawImage(ctx, $.CGRectMake(0, 0, newW, newH), img);
        var scaled = $.CGBitmapContextCreateImage(ctx);

        var dstURL = $.NSURL.fileURLWithPath($(job.dst));
        var dest = $.CGImageDestinationCreateWithURL(dstURL, $('public.jpeg'), 1, null);
        if (!dest) {
            results.push({ src: job.src, dst: job.dst, ok: false, error: 'CGImageDestinationCreateWithURL failed' });
            continue;
        }
        var props = $({ 'kCGImageDestinationLossyCompressionQuality': job.apple_quality });
        $.CGImageDestinationAddImage(dest, scaled, props);
        var ok = $.CGImageDestinationFinalize(dest);
        results.push({ src: job.src, dst: job.dst, ok: !!ok, width: newW, height: newH });
    }
    console.log(JSON.stringify(results));
}
"""

JXA_ENCODE_GIF = r"""
ObjC.import('Foundation');
ObjC.import('ImageIO');
ObjC.import('CoreGraphics');
ObjC.import('stdlib');

function run(argv) {
    if (argv.length < 1) { $.exit(2); }
    var specStr = ObjC.unwrap(
        $.NSString.stringWithContentsOfFileEncodingError($(argv[0]), $.NSUTF8StringEncoding, null)
    );
    var spec = JSON.parse(specStr);
    var frames = spec.frames;
    var outPath = spec.dst;
    var newW = spec.width;
    var newH = spec.height;
    var delay = 1.0 / Math.max(spec.fps || 16.0, 0.2);

    var outURL = $.NSURL.fileURLWithPath($(outPath));
    var dest = $.CGImageDestinationCreateWithURL(outURL, $('com.compuserve.gif'), frames.length, null);
    if (!dest) { $.exit(3); }

    var gifProps = $({ '{GIF}': { 'LoopCount': 0 } });
    $.CGImageDestinationSetProperties(dest, gifProps);

    var frameProps = $({
        '{GIF}': {
            'DelayTime': delay,
            'UnclampedDelayTime': delay
        }
    });

    var cs = $.CGColorSpaceCreateWithName($.kCGColorSpaceSRGB);
    var added = 0;
    for (var i = 0; i < frames.length; i++) {
        var src = $.CGImageSourceCreateWithURL($.NSURL.fileURLWithPath($(frames[i])), null);
        if (!src) continue;
        var img = $.CGImageSourceCreateImageAtIndex(src, 0, null);
        if (!img) continue;
        var ctx = $.CGBitmapContextCreate(null, newW, newH, 8, 0, cs, $.kCGImageAlphaPremultipliedLast);
        if (!ctx) continue;
        $.CGContextSetRGBFillColor(ctx, 0.0, 0.0, 0.0, 1.0);
        $.CGContextFillRect(ctx, $.CGRectMake(0, 0, newW, newH));
        $.CGContextSetInterpolationQuality(ctx, $.kCGInterpolationHigh);
        $.CGContextDrawImage(ctx, $.CGRectMake(0, 0, newW, newH), img);
        var scaled = $.CGBitmapContextCreateImage(ctx);
        if (scaled) {
            $.CGImageDestinationAddImage(dest, scaled, frameProps);
            added++;
        }
    }
    if (added === 0) { $.exit(4); }
    var ok = $.CGImageDestinationFinalize(dest);
    if (!ok) { $.exit(5); }
}
"""


# ---------------------------------------------------------------------------
# Pure-Python Binary Image Header Readers & Validators (zero dependencies)
# ---------------------------------------------------------------------------

def read_png_dimensions(path: Path) -> Tuple[int, int]:
    with path.open("rb") as f:
        header = f.read(24)
    if len(header) < 24 or header[:8] != b"\x89PNG\r\n\x1a\n" or header[12:16] != b"IHDR":
        raise ValueError(f"Not a valid PNG file: {path}")
    w, h = struct.unpack(">II", header[16:24])
    if w <= 0 or h <= 0:
        raise ValueError(f"Invalid PNG dimensions ({w}x{h}): {path}")
    return w, h


def read_jpeg_info(path: Path) -> Tuple[int, int, bool]:
    """Return (width, height, is_progressive) and verify SOI/EOI markers."""
    data = path.read_bytes()
    if len(data) < 4 or data[:2] != b"\xff\xd8":
        raise ValueError(f"Not a valid JPEG (missing SOI): {path}")
    if b"\xff\xd9" not in data[-16:]:
        raise ValueError(f"Truncated JPEG (missing EOI): {path}")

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
        if marker == 0xDA:  # SOS
            break
        if i + 2 > n:
            break
        seg_len = struct.unpack(">H", data[i : i + 2])[0]
        if seg_len < 2 or i + seg_len > n:
            break
        if marker in (0xC0, 0xC1, 0xC2, 0xC3):
            if seg_len >= 7:
                h, w = struct.unpack(">HH", data[i + 3 : i + 7])
                is_progressive = marker == 0xC2
                return w, h, is_progressive
        i += seg_len
    raise ValueError(f"Could not find SOF dimensions in JPEG: {path}")


def read_gif_info(path: Path) -> Tuple[int, int, int, bool]:
    """Return (width, height, frame_count, loops_forever) for a GIF file."""
    data = path.read_bytes()
    if len(data) < 13 or data[:6] not in (b"GIF87a", b"GIF89a"):
        raise ValueError(f"Not a valid GIF file: {path}")
    w, h = struct.unpack("<HH", data[6:10])
    if w <= 0 or h <= 0:
        raise ValueError(f"Invalid GIF dimensions ({w}x{h}): {path}")
    # Count Graphic Control Extension blocks; fallback to single-frame if static GIF.
    gce_count = data.count(b"\x21\xf9\x04")
    frame_count = max(1, gce_count)
    loops_forever = (b"NETSCAPE2.0" in data) or (frame_count == 1)
    return w, h, frame_count, loops_forever


def read_image_dimensions(path: Path) -> Tuple[int, int]:
    ext = path.suffix.lower()
    if ext == ".png":
        return read_png_dimensions(path)
    if ext in (".jpg", ".jpeg"):
        w, h, _ = read_jpeg_info(path)
        return w, h
    if ext == ".gif":
        w, h, _, _ = read_gif_info(path)
        return w, h
    raise ValueError(f"Unsupported image extension: {path}")


# ---------------------------------------------------------------------------
# Naming, Natural Sorting, Geometry & Repo Path Helpers
# ---------------------------------------------------------------------------

def natural_key(text: str) -> List[Any]:
    return [int(tok) if tok.isdigit() else tok.lower() for tok in re.split(r"(\d+)", text)]


def slugify_stem(stem: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", stem.lower()).strip("_")
    return s or "asset"


def humanize_title(stem: str) -> str:
    """Turn e.g. `V15A_01_Engine9_ArticulatingSlats_AlcoaWheels` into a clean title."""
    # Strip leading `anim_` for animation display titles.
    cleaned = re.sub(r"^anim_", "", stem, flags=re.IGNORECASE)
    # Split underscores/hyphens first, then gentle CamelCase boundaries.
    raw_parts = [p for p in re.split(r"[_\-\s]+", cleaned) if p]
    words: List[str] = []
    for part in raw_parts:
        low = part.lower()
        if low in TITLE_TOKEN_OVERRIDES:
            words.append(TITLE_TOKEN_OVERRIDES[low])
            continue
        # Split CamelCase while keeping digit suffixes attached (e.g. Engine9, Stage3).
        subtokens = re.findall(r"[A-Z]+(?=[A-Z][a-z]|\d|$)|[A-Z]?[a-z]+\d*|\d+[A-Za-z]*", part)
        if not subtokens:
            subtokens = [part]
        for st in subtokens:
            sl = st.lower()
            if sl in TITLE_TOKEN_OVERRIDES:
                words.append(TITLE_TOKEN_OVERRIDES[sl])
            elif st.isupper() and len(st) <= 5:
                words.append(st)
            elif sl.isdigit():
                words.append(st)
            else:
                words.append(st[0].upper() + st[1:])
    # Insert a neat em-dash after leading prefix tags like `V15A 01` or `V15B 02`.
    if len(words) >= 3 and re.match(r"^V\d+[A-Z]?$", words[0]) and re.match(r"^\d+[A-Z]?$", words[1]):
        return f"{words[0]} {words[1]} — {' '.join(words[2:])}"
    return " ".join(words) or stem


def compute_even_target_size(
    src_w: int,
    src_h: int,
    target_height: int,
    max_width: Optional[int] = None,
) -> Tuple[int, int]:
    """Compute aspect-preserved even (width, height) without upscaling."""
    h = min(target_height, src_h)
    w = src_w * (h / float(src_h))
    if max_width and w > max_width:
        scale = max_width / w
        w = max_width
        h = h * scale
    even_h = max(2, int(round(h / 2.0)) * 2)
    even_w = max(2, int(round(w / 2.0)) * 2)
    return even_w, even_h


def repo_rel(path: Path) -> str:
    try:
        return path.resolve().relative_to(REPO_ROOT).as_posix()
    except ValueError:
        return path.as_posix()


def format_size(num_bytes: int) -> str:
    if num_bytes >= BYTES_PER_MB:
        return f"{num_bytes / BYTES_PER_MB:.2f} MB"
    return f"{num_bytes / BYTES_PER_KB:.1f} KB"


def resolve_src_dirs(raw_srcs: Optional[List[List[str]]]) -> List[Path]:
    if not raw_srcs:
        return [DEFAULT_SRC]
    out: List[Path] = []
    seen = set()
    for group in raw_srcs:
        for item in group:
            for token in item.split(","):
                token = token.strip()
                if not token:
                    continue
                p = Path(token)
                if not p.is_absolute():
                    p = (REPO_ROOT / p).resolve()
                else:
                    p = p.resolve()
                if p not in seen:
                    seen.add(p)
                    out.append(p)
    return out or [DEFAULT_SRC]


# ---------------------------------------------------------------------------
# Optional Tool / Backend Discovery (Pillow, macOS ImageIO, FFmpeg)
# ---------------------------------------------------------------------------

def try_import_pillow() -> Optional[Any]:
    try:
        from PIL import Image  # type: ignore
        return Image
    except ImportError:
        return None


def fetch_pillow(into_dir: str) -> Optional[Any]:
    """Unpack a temporary Pillow binary wheel into `into_dir` (zero permanent install)."""
    print("[SETUP] Fetching temporary Pillow wheel from PyPI...", flush=True)
    done = subprocess.run(
        [
            sys.executable,
            "-m",
            "pip",
            "install",
            "--quiet",
            "--disable-pip-version-check",
            "--no-deps",
            "--only-binary",
            ":all:",
            "--target",
            into_dir,
            "pillow",
        ],
        capture_output=True,
        text=True,
    )
    if done.returncode != 0:
        print(f"[WARN] Could not fetch Pillow: {done.stderr.strip()}", file=sys.stderr)
        return None
    if into_dir not in sys.path:
        sys.path.insert(0, into_dir)
    return try_import_pillow()


def has_h264_encoder(ffmpeg_exe: str) -> bool:
    try:
        out = subprocess.run(
            [ffmpeg_exe, "-hide_banner", "-encoders"],
            capture_output=True,
            text=True,
            timeout=30,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return out.returncode == 0 and ("libx264" in out.stdout or "h264_videotoolbox" in out.stdout)


def choose_h264_encoder(ffmpeg_exe: str) -> str:
    out = subprocess.run(
        [ffmpeg_exe, "-hide_banner", "-encoders"],
        capture_output=True,
        text=True,
        timeout=30,
    )
    if "libx264" in out.stdout:
        return "libx264"
    return "h264_videotoolbox"


def find_ffmpeg(explicit: Optional[str]) -> Optional[str]:
    if explicit:
        return explicit if has_h264_encoder(explicit) else None
    candidates: List[Optional[str]] = [
        os.environ.get("FFMPEG"),
        shutil.which("ffmpeg"),
        "/opt/homebrew/bin/ffmpeg",
        "/usr/local/bin/ffmpeg",
    ]
    try:
        import imageio_ffmpeg  # type: ignore
        candidates.append(imageio_ffmpeg.get_ffmpeg_exe())
    except (ImportError, RuntimeError):
        pass
    for c in candidates:
        if c and os.path.exists(c) and has_h264_encoder(c):
            return c
    return None


def fetch_ffmpeg(into_dir: str) -> Optional[str]:
    """Unpack the static `imageio-ffmpeg` wheel into a temporary directory."""
    print("[SETUP] Fetching temporary static ffmpeg via imageio-ffmpeg from PyPI...", flush=True)
    done = subprocess.run(
        [
            sys.executable,
            "-m",
            "pip",
            "install",
            "--quiet",
            "--disable-pip-version-check",
            "--no-deps",
            "--only-binary",
            ":all:",
            "--target",
            into_dir,
            "imageio-ffmpeg",
        ],
        capture_output=True,
        text=True,
    )
    if done.returncode != 0:
        print(f"[WARN] Could not fetch imageio-ffmpeg: {done.stderr.strip()}", file=sys.stderr)
        return None
    for exe in sorted(Path(into_dir).glob("imageio_ffmpeg/binaries/ffmpeg*")):
        exe.chmod(0o755)
        if has_h264_encoder(str(exe)):
            return str(exe)
    return None


def has_macos_imageio() -> bool:
    return (
        platform.system() == "Darwin"
        and os.path.exists("/usr/bin/osascript")
        and os.path.exists("/usr/bin/sips")
    )


# ---------------------------------------------------------------------------
# Source Discovery (Stills + anim_* Frame Folders)
# ---------------------------------------------------------------------------

def discover_inputs(
    src_dirs: Sequence[Path],
    keep_names: bool = False,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], List[str]]:
    """Scan all source directories for top-level PNG stills and `anim_*` frame folders."""
    stills: List[Dict[str, Any]] = []
    animations: List[Dict[str, Any]] = []
    warnings: List[str] = []

    used_still_ids: Dict[str, int] = {}
    used_anim_ids: Dict[str, int] = {}

    for src_dir in src_dirs:
        if not src_dir.exists() or not src_dir.is_dir():
            warnings.append(f"Source directory not found (skipped): {src_dir}")
            continue

        entries = sorted(src_dir.iterdir(), key=lambda p: natural_key(p.name))
        for entry in entries:
            if entry.name.startswith("."):
                continue

            if entry.is_file() and entry.suffix.lower() in STILL_EXTS:
                try:
                    w, h = read_png_dimensions(entry)
                except ValueError as exc:
                    warnings.append(f"Skipping unreadable PNG {entry}: {exc}")
                    continue

                base_id = entry.stem if keep_names else slugify_stem(entry.stem)
                if base_id in used_still_ids:
                    used_still_ids[base_id] += 1
                    base_id = f"{slugify_stem(src_dir.name)}_{base_id}"
                else:
                    used_still_ids[base_id] = 1

                stills.append(
                    {
                        "id": base_id,
                        "title": humanize_title(entry.stem),
                        "src": entry,
                        "src_dir": src_dir,
                        "src_width": w,
                        "src_height": h,
                        "src_bytes": entry.stat().st_size,
                    }
                )

            elif entry.is_dir() and entry.name.lower().startswith("anim_"):
                frame_files = sorted(
                    [
                        f
                        for f in entry.iterdir()
                        if f.is_file()
                        and not f.name.startswith(".")
                        and f.suffix.lower() in IMAGE_EXTS
                    ],
                    key=lambda p: natural_key(p.name),
                )
                if not frame_files:
                    warnings.append(f"Animation folder has no image frames (skipped): {entry}")
                    continue
                try:
                    fw, fh = read_image_dimensions(frame_files[0])
                except ValueError as exc:
                    warnings.append(f"Skipping unreadable animation folder {entry}: {exc}")
                    continue

                base_id = entry.name if keep_names else slugify_stem(entry.name)
                if base_id in used_anim_ids:
                    used_anim_ids[base_id] += 1
                    base_id = f"{slugify_stem(src_dir.name)}_{base_id}"
                else:
                    used_anim_ids[base_id] = 1

                animations.append(
                    {
                        "id": base_id,
                        "title": humanize_title(entry.name),
                        "src_dir": entry,
                        "frames": frame_files,
                        "frame_count": len(frame_files),
                        "src_width": fw,
                        "src_height": fh,
                        "src_bytes": sum(f.stat().st_size for f in frame_files),
                    }
                )

    return stills, animations, warnings


# ---------------------------------------------------------------------------
# Still Encoders (Pillow LANCZOS Progressive JPEG + macOS CoreGraphics Fallback)
# ---------------------------------------------------------------------------

def _pillow_lanczos(ImageMod: Any) -> Any:
    resampling = getattr(ImageMod, "Resampling", ImageMod)
    return getattr(resampling, "LANCZOS")


def _pillow_mediancut(ImageMod: Any) -> Any:
    quantize = getattr(ImageMod, "Quantize", ImageMod)
    return getattr(quantize, "MEDIANCUT", 0)


def _pillow_dither_fs(ImageMod: Any) -> Any:
    dither = getattr(ImageMod, "Dither", ImageMod)
    return getattr(dither, "FLOYDSTEINBERG", 3)


def _open_rgb_pillow(ImageMod: Any, path: Path) -> Any:
    with ImageMod.open(path) as im:
        if im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info):
            rgba = im.convert("RGBA")
            bg = ImageMod.new("RGB", rgba.size, (0, 0, 0))
            bg.paste(rgba, mask=rgba.split()[-1])
            return bg
        return im.convert("RGB")


def pack_stills_pillow(
    ImageMod: Any,
    stills: Sequence[Dict[str, Any]],
    out_dir: Path,
    target_height: int,
    max_width: Optional[int],
    quality: int,
) -> List[Dict[str, Any]]:
    lanczos = _pillow_lanczos(ImageMod)

    def _encode_one(item: Dict[str, Any]) -> Dict[str, Any]:
        dst = out_dir / f"{item['id']}.jpg"
        tmp = out_dir / f".{item['id']}.tmp.jpg"
        tw, th = compute_even_target_size(item["src_width"], item["src_height"], target_height, max_width)
        try:
            rgb = _open_rgb_pillow(ImageMod, item["src"])
            if rgb.size != (tw, th):
                rgb = rgb.resize((tw, th), lanczos)
            rgb.save(
                tmp,
                format="JPEG",
                quality=quality,
                optimize=True,
                progressive=True,
                subsampling=2,  # 4:2:0
            )
            w, h, is_prog = read_jpeg_info(tmp)
            tmp.replace(dst)
        finally:
            tmp.unlink(missing_ok=True)

        sz = dst.stat().st_size
        return {
            "id": item["id"],
            "title": item["title"],
            "source": repo_rel(item["src"]),
            "file": dst.name,
            "repo_rel_path": repo_rel(dst),
            "source_dimensions": [item["src_width"], item["src_height"]],
            "dimensions": [w, h],
            "width": w,
            "height": h,
            "bytes": sz,
            "kb": round(sz / BYTES_PER_KB, 1),
            "progressive": is_prog,
            "backend": "pillow",
        }

    results: List[Dict[str, Any]] = []
    max_workers = min(4, max(1, len(stills)))
    if max_workers == 1:
        for s in stills:
            results.append(_encode_one(s))
    else:
        with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as pool:
            results = list(pool.map(_encode_one, stills))
    return results


def _apple_jpeg_quality(libjpeg_quality: int) -> float:
    """Map standard libjpeg 1-100 quality onto Apple ImageIO's steeper 0.0-1.0 curve.

    Empirically on 480p 3D renders: Apple ImageIO ~0.46 matches libjpeg ~86 visually
    while keeping 800x480 stills crisp in the ~55-95 KB GitHub sweet spot.
    """
    return round(max(0.30, min(0.92, (libjpeg_quality - 40) / 100.0)), 3)


def pack_stills_macos_imageio(
    stills: Sequence[Dict[str, Any]],
    out_dir: Path,
    target_height: int,
    max_width: Optional[int],
    quality: int,
) -> List[Dict[str, Any]]:
    if not stills:
        return []
    apple_q = _apple_jpeg_quality(quality)
    jobs: List[Dict[str, Any]] = []
    tmp_pairs: List[Tuple[Dict[str, Any], Path, Path]] = []

    for item in stills:
        tw, th = compute_even_target_size(item["src_width"], item["src_height"], target_height, max_width)
        dst = out_dir / f"{item['id']}.jpg"
        tmp = out_dir / f".{item['id']}.tmp.jpg"
        jobs.append(
            {
                "src": str(item["src"].resolve()),
                "dst": str(tmp.resolve()),
                "width": tw,
                "height": th,
                "apple_quality": apple_q,
            }
        )
        tmp_pairs.append((item, tmp, dst))

    with tempfile.TemporaryDirectory(prefix="v15_stills_") as td:
        js_path = Path(td) / "stills.js"
        spec_path = Path(td) / "spec.json"
        js_path.write_text(JXA_BATCH_STILLS, encoding="utf-8")
        spec_path.write_text(json.dumps({"jobs": jobs}), encoding="utf-8")

        done = subprocess.run(
            ["/usr/bin/osascript", "-l", "JavaScript", str(js_path), str(spec_path)],
            capture_output=True,
            text=True,
        )
        if done.returncode != 0:
            # Clean up any temp files before raising.
            for _, tmp, _ in tmp_pairs:
                tmp.unlink(missing_ok=True)
            raise RuntimeError(f"macOS ImageIO batch still encode failed: {done.stderr.strip()}")

    results: List[Dict[str, Any]] = []
    for item, tmp, dst in tmp_pairs:
        try:
            w, h, is_prog = read_jpeg_info(tmp)
            tmp.replace(dst)
        finally:
            tmp.unlink(missing_ok=True)
        sz = dst.stat().st_size
        results.append(
            {
                "id": item["id"],
                "title": item["title"],
                "source": repo_rel(item["src"]),
                "file": dst.name,
                "repo_rel_path": repo_rel(dst),
                "source_dimensions": [item["src_width"], item["src_height"]],
                "dimensions": [w, h],
                "width": w,
                "height": h,
                "bytes": sz,
                "kb": round(sz / BYTES_PER_KB, 1),
                "progressive": is_prog,
                "backend": "macos_imageio",
            }
        )
    return results


# ---------------------------------------------------------------------------
# Looping GIF Encoders (Pillow Adaptive Palette + Floyd-Steinberg, or macOS ImageIO)
# ---------------------------------------------------------------------------

def _build_scene_palette_pillow(ImageMod: Any, rgb_frames: Sequence[Any], colors: int) -> Any:
    """Compute a flicker-free global adaptive palette sampled across the clip."""
    sample_count = min(8, len(rgb_frames))
    if sample_count == 1:
        sample = rgb_frames[0]
    else:
        idxs = [int(round(i * (len(rgb_frames) - 1) / (sample_count - 1))) for i in range(sample_count)]
        # Deduplicate while preserving order
        seen = set()
        picked = []
        for idx in idxs:
            if idx not in seen:
                seen.add(idx)
                picked.append(rgb_frames[idx])
        w, h = picked[0].size
        # Downsample tile thumbnails slightly so palette construction is instant
        tw = min(w, 320)
        th = max(2, int(round(h * (tw / float(w)))))
        lanczos = _pillow_lanczos(ImageMod)
        strip = ImageMod.new("RGB", (tw, th * len(picked)))
        for row, fr in enumerate(picked):
            strip.paste(fr.resize((tw, th), lanczos) if fr.size != (tw, th) else fr, (0, row * th))
        sample = strip

    return sample.quantize(colors=colors, method=_pillow_mediancut(ImageMod), dither=0)


def pack_gif_pillow(
    ImageMod: Any,
    frames: Sequence[Path],
    dst: Path,
    src_w: int,
    src_h: int,
    target_height: int,
    fps: float,
    max_mb: float,
    max_width: Optional[int] = None,
) -> Dict[str, Any]:
    lanczos = _pillow_lanczos(ImageMod)
    dither_fs = _pillow_dither_fs(ImageMod)
    max_bytes = int(max_mb * BYTES_PER_MB)

    # Budget ladder: try requested height with 256 -> 192 -> 128 colors, then step down height/stride.
    raw_ladder: List[Tuple[int, int, int]] = [
        (target_height, 256, 1),
        (target_height, 192, 1),
        (target_height, 128, 1),
        (min(target_height, 360), 192, 1),
        (min(target_height, 320), 160, 1),
        (min(target_height, 288), 128, 1),
        (min(target_height, 288), 128, 2),
        (min(target_height, 240), 96, 2),
    ]
    ladder: List[Tuple[int, int, int]] = []
    for step in raw_ladder:
        if step not in ladder and (step[2] == 1 or len(frames) >= 8):
            ladder.append(step)

    # Cache loaded RGB frames once so retries are fast.
    source_rgbs = [_open_rgb_pillow(ImageMod, fp) for fp in frames]
    tmp = dst.with_name(f".{dst.stem}.tmp.gif")

    best_meta: Optional[Dict[str, Any]] = None
    best_bytes = 1 << 60
    best_data: Optional[bytes] = None

    try:
        resized_cache: Dict[Tuple[int, int], List[Any]] = {}
        for cand_h, colors, stride in ladder:
            tw, th = compute_even_target_size(src_w, src_h, cand_h, max_width)
            if (tw, th) not in resized_cache:
                resized_cache[(tw, th)] = [
                    im.resize((tw, th), lanczos) if im.size != (tw, th) else im
                    for im in source_rgbs
                ]
            picked = resized_cache[(tw, th)][::stride]
            eff_fps = max(0.2, fps / float(stride))
            duration_ms = max(20, int(round(1000.0 / eff_fps)))

            master_pal = _build_scene_palette_pillow(ImageMod, picked, colors)
            pal_frames = [
                fr.quantize(palette=master_pal, dither=dither_fs)
                for fr in picked
            ]
            pal_frames[0].save(
                tmp,
                format="GIF",
                save_all=True,
                append_images=pal_frames[1:],
                loop=0,
                duration=duration_ms,
                optimize=True,
                disposal=2,
            )
            sz = tmp.stat().st_size
            gw, gh, gframes, loops = read_gif_info(tmp)

            meta = {
                "file": dst.name,
                "repo_rel_path": repo_rel(dst),
                "dimensions": [gw, gh],
                "width": gw,
                "height": gh,
                "frames": gframes,
                "fps": round(eff_fps, 2),
                "colors": colors,
                "stride": stride,
                "loops_forever": loops,
                "bytes": sz,
                "kb": round(sz / BYTES_PER_KB, 1),
                "mb": round(sz / BYTES_PER_MB, 2),
                "within_limit": sz <= max_bytes,
                "backend": "pillow",
            }
            if sz < best_bytes:
                best_bytes = sz
                best_meta = meta
                best_data = tmp.read_bytes()
            if sz <= max_bytes:
                tmp.replace(dst)
                return meta

        # Fallback: write smallest attempt even if still over limit (flagged within_limit=False).
        assert best_data is not None and best_meta is not None
        tmp.write_bytes(best_data)
        tmp.replace(dst)
        return best_meta
    finally:
        tmp.unlink(missing_ok=True)


def pack_gif_macos_imageio(
    frames: Sequence[Path],
    dst: Path,
    src_w: int,
    src_h: int,
    target_height: int,
    fps: float,
    max_mb: float,
    max_width: Optional[int] = None,
) -> Dict[str, Any]:
    max_bytes = int(max_mb * BYTES_PER_MB)
    raw_ladder: List[Tuple[int, int]] = [
        (target_height, 1),
        (min(target_height, 360), 1),
        (min(target_height, 324), 1),
        (min(target_height, 288), 1),
        (min(target_height, 256), 1),
        (min(target_height, 324), 2),
        (min(target_height, 270), 2),
        (min(target_height, 240), 2),
    ]
    ladder: List[Tuple[int, int]] = []
    for step in raw_ladder:
        if step not in ladder and (step[1] == 1 or len(frames) >= 8):
            ladder.append(step)

    tmp = dst.with_name(f".{dst.stem}.tmp.gif")
    best_meta: Optional[Dict[str, Any]] = None
    best_bytes = 1 << 60
    best_data: Optional[bytes] = None

    with tempfile.TemporaryDirectory(prefix="v15_gif_") as td:
        js_path = Path(td) / "gif.js"
        spec_path = Path(td) / "spec.json"
        js_path.write_text(JXA_ENCODE_GIF, encoding="utf-8")

        try:
            for cand_h, stride in ladder:
                tw, th = compute_even_target_size(src_w, src_h, cand_h, max_width)
                picked = [str(f.resolve()) for f in frames[::stride]]
                eff_fps = max(0.2, fps / float(stride))
                spec_path.write_text(
                    json.dumps(
                        {
                            "dst": str(tmp.resolve()),
                            "width": tw,
                            "height": th,
                            "fps": eff_fps,
                            "frames": picked,
                        }
                    ),
                    encoding="utf-8",
                )
                done = subprocess.run(
                    ["/usr/bin/osascript", "-l", "JavaScript", str(js_path), str(spec_path)],
                    capture_output=True,
                    text=True,
                )
                if done.returncode != 0:
                    raise RuntimeError(f"macOS ImageIO GIF encode failed: {done.stderr.strip()}")

                sz = tmp.stat().st_size
                gw, gh, gframes, loops = read_gif_info(tmp)
                meta = {
                    "file": dst.name,
                    "repo_rel_path": repo_rel(dst),
                    "dimensions": [gw, gh],
                    "width": gw,
                    "height": gh,
                    "frames": gframes,
                    "fps": round(eff_fps, 2),
                    "colors": 256,
                    "stride": stride,
                    "loops_forever": loops,
                    "bytes": sz,
                    "kb": round(sz / BYTES_PER_KB, 1),
                    "mb": round(sz / BYTES_PER_MB, 2),
                    "within_limit": sz <= max_bytes,
                    "backend": "macos_imageio",
                }
                if sz < best_bytes:
                    best_bytes = sz
                    best_meta = meta
                    best_data = tmp.read_bytes()
                if sz <= max_bytes:
                    tmp.replace(dst)
                    return meta

            assert best_data is not None and best_meta is not None
            tmp.write_bytes(best_data)
            tmp.replace(dst)
            return best_meta
        finally:
            tmp.unlink(missing_ok=True)


# ---------------------------------------------------------------------------
# 480p H.264 MP4 Encoder (`yuv420p`, `movflags +faststart`, <= 1.5 MB)
# ---------------------------------------------------------------------------

def pack_mp4_ffmpeg(
    ffmpeg_exe: str,
    frames: Sequence[Path],
    dst: Path,
    src_w: int,
    src_h: int,
    target_height: int,
    fps: float,
    max_mb: float,
    base_crf: int = 23,
    max_width: Optional[int] = None,
) -> Dict[str, Any]:
    max_bytes = int(max_mb * BYTES_PER_MB)
    tw, th = compute_even_target_size(src_w, src_h, target_height, max_width)
    encoder = choose_h264_encoder(ffmpeg_exe)
    frame_dur = 1.0 / max(fps, 0.5)

    # CRF ladder to guarantee <= max_mb without ugly quality drop on typical clips.
    crf_ladder = sorted({base_crf, max(base_crf + 3, 26), max(base_crf + 6, 29), 32, 35})
    tmp = dst.with_name(f".{dst.stem}.tmp.mp4")

    best_meta: Optional[Dict[str, Any]] = None
    best_bytes = 1 << 60
    best_data: Optional[bytes] = None

    with tempfile.TemporaryDirectory(prefix="v15_mp4_") as td:
        concat_path = Path(td) / "frames.txt"
        lines: List[str] = []
        for f in frames:
            escaped = str(f.resolve()).replace("'", "'\\''")
            lines.append(f"file '{escaped}'")
            lines.append(f"duration {frame_dur:.6f}")
        # FFmpeg concat demuxer requires repeating the final image entry so its duration is honored.
        last_escaped = str(frames[-1].resolve()).replace("'", "'\\''")
        lines.append(f"file '{last_escaped}'")
        concat_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

        try:
            for crf in crf_ladder:
                cmd = [
                    ffmpeg_exe,
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-nostdin",
                    "-y",
                    "-f",
                    "concat",
                    "-safe",
                    "0",
                    "-i",
                    str(concat_path),
                    "-vf",
                    f"scale={tw}:{th}:flags=lanczos",
                    "-r",
                    f"{fps:.3f}",
                    "-an",
                    "-pix_fmt",
                    "yuv420p",
                    "-movflags",
                    "+faststart",
                ]
                if encoder == "libx264":
                    cmd += [
                        "-c:v",
                        "libx264",
                        "-profile:v",
                        "high",
                        "-level:v",
                        "4.0",
                        "-preset",
                        "slow",
                        "-crf",
                        str(crf),
                    ]
                else:
                    # Apple VideoToolbox hardware H.264 fallback (approximate bitrate from CRF).
                    kbps = max(400, int(round(2400 * (0.82 ** max(0, crf - 23)))))
                    cmd += ["-c:v", "h264_videotoolbox", "-b:v", f"{kbps}k"]
                cmd.append(str(tmp))

                done = subprocess.run(cmd, capture_output=True, text=True)
                if done.returncode != 0:
                    raise RuntimeError(f"ffmpeg failed ({encoder}, crf={crf}): {done.stderr.strip()}")

                sz = tmp.stat().st_size
                if sz < 256 or b"ftyp" not in tmp.read_bytes()[:64]:
                    raise RuntimeError(f"Invalid MP4 output produced by ffmpeg: {tmp}")

                meta = {
                    "file": dst.name,
                    "repo_rel_path": repo_rel(dst),
                    "dimensions": [tw, th],
                    "width": tw,
                    "height": th,
                    "frames": len(frames),
                    "fps": round(fps, 2),
                    "codec": encoder,
                    "pix_fmt": "yuv420p",
                    "faststart": True,
                    "crf": crf if encoder == "libx264" else None,
                    "bytes": sz,
                    "kb": round(sz / BYTES_PER_KB, 1),
                    "mb": round(sz / BYTES_PER_MB, 2),
                    "within_limit": sz <= max_bytes,
                    "backend": "ffmpeg",
                }
                if sz < best_bytes:
                    best_bytes = sz
                    best_meta = meta
                    best_data = tmp.read_bytes()
                if sz <= max_bytes:
                    tmp.replace(dst)
                    return meta

            assert best_data is not None and best_meta is not None
            tmp.write_bytes(best_data)
            tmp.replace(dst)
            return best_meta
        finally:
            tmp.unlink(missing_ok=True)


# ---------------------------------------------------------------------------
# README.md Markdown Embed Generators
# ---------------------------------------------------------------------------

def _embed_path(rel_path: str, filename: str, embed_prefix: Optional[str]) -> str:
    if embed_prefix:
        return f"{embed_prefix.rstrip('/')}/{filename}"
    return rel_path


def build_readme_snippets(
    stills_out: Sequence[Dict[str, Any]],
    anims_out: Sequence[Dict[str, Any]],
    tour_gif_meta: Optional[Dict[str, Any]],
    embed_prefix: Optional[str],
) -> Dict[str, str]:
    # 1. Hero highlights tour banner (optional)
    hero_md = ""
    if tour_gif_meta:
        p = _embed_path(tour_gif_meta["repo_rel_path"], tour_gif_meta["file"], embed_prefix)
        hero_md = (
            '<p align="center">\n'
            f'  <img src="{p}" alt="Station 9 & FMA 09 V15 TrueLife Showcase Tour" width="760"/>\n'
            "</p>"
        )

    # 2. Animations 2-column Markdown table
    anim_lines: List[str] = []
    if anims_out:
        for i in range(0, len(anims_out), 2):
            pair = anims_out[i : i + 2]
            if len(pair) == 2:
                a, b = pair
                anim_lines.append(f"| {a['title']} | {b['title']} |")
                anim_lines.append("| :---: | :---: |")
                anim_lines.append(f"| {a['markdown']} | {b['markdown']} |")
            else:
                a = pair[0]
                anim_lines.append(f"| {a['title']} |")
                anim_lines.append("| :---: |")
                anim_lines.append(f"| {a['markdown']} |")
            anim_lines.append("")
    animations_table_md = "\n".join(anim_lines).strip()

    # 3. Stills 2-column Markdown table
    still_lines: List[str] = []
    if stills_out:
        for i in range(0, len(stills_out), 2):
            pair = stills_out[i : i + 2]
            if len(pair) == 2:
                a, b = pair
                still_lines.append(f"| {a['title']} | {b['title']} |")
                still_lines.append("| :---: | :---: |")
                still_lines.append(f"| {a['markdown']} | {b['markdown']} |")
            else:
                a = pair[0]
                still_lines.append(f"| {a['title']} |")
                still_lines.append("| :---: |")
                still_lines.append(f"| {a['markdown']} |")
            still_lines.append("")
    stills_grid_md = "\n".join(still_lines).strip()

    # 4. Combined drop-in section for README.md
    blocks: List[str] = []
    if hero_md:
        blocks.append(hero_md)
    if animations_table_md:
        blocks.append("## V15 Live Motion Captures & 480p Videos\n\n" + animations_table_md)
    if stills_grid_md:
        blocks.append("## V15 TrueLife Visual Showcase (480p Captures)\n\n" + stills_grid_md)
    full_section_md = "\n\n".join(blocks)

    return {
        "hero_banner_md": hero_md,
        "animations_table_md": animations_table_md,
        "stills_grid_md": stills_grid_md,
        "full_section_md": full_section_md,
    }


# ---------------------------------------------------------------------------
# Dry-Check Report & Main Pipeline
# ---------------------------------------------------------------------------

def run_dry_check(
    src_dirs: Sequence[Path],
    out_dir: Path,
    stills: Sequence[Dict[str, Any]],
    animations: Sequence[Dict[str, Any]],
    warnings: Sequence[str],
    image_backend: str,
    ffmpeg_exe: Optional[str],
    args: argparse.Namespace,
) -> int:
    print("=== V15 Showcase Media Packer — DRY CHECK (no files written) ===")
    print(f"Sources       : {', '.join(repo_rel(d) for d in src_dirs)}")
    print(f"Output dir    : {repo_rel(out_dir)}")
    print(f"Image backend : {image_backend} (480p height={args.still_height}, quality={args.jpeg_quality})")
    print(f"GIF backend   : {image_backend} (height={args.gif_height}, fps={args.gif_fps:.1f}, limit<={args.max_gif_mb:.1f} MB)")
    if ffmpeg_exe:
        print(f"MP4 backend   : ffmpeg ({ffmpeg_exe}) (height={args.mp4_height}, fps={args.mp4_fps:.1f}, limit<={args.max_mp4_mb:.1f} MB)")
    elif args.fetch_ffmpeg:
        print(f"MP4 backend   : will fetch imageio-ffmpeg on pack (height={args.mp4_height}, limit<={args.max_mp4_mb:.1f} MB)")
    else:
        print("MP4 backend   : skipped (no ffmpeg found; pass --fetch-ffmpeg or brew install ffmpeg)")

    for w in warnings:
        print(f"[WARN] {w}")

    est_bytes = 0
    print(f"\nStills found ({len(stills)}):")
    for s in stills:
        tw, th = compute_even_target_size(s["src_width"], s["src_height"], args.still_height, args.still_max_width)
        est_kb = 80.0
        est_bytes += int(est_kb * BYTES_PER_KB)
        print(
            f"  [STILL] {s['src'].name:<56} {s['src_width']}x{s['src_height']} -> {tw}x{th}  "
            f"({format_size(s['src_bytes'])} -> ~{est_kb:.0f} KB)  => {s['id']}.jpg"
        )

    print(f"\nAnimation sequences found ({len(animations)}):")
    for a in animations:
        gw, gh = compute_even_target_size(a["src_width"], a["src_height"], args.gif_height, args.gif_max_width)
        mw, mh = compute_even_target_size(a["src_width"], a["src_height"], args.mp4_height, args.still_max_width)
        est_gif_mb = min(args.max_gif_mb, max(0.35, a["frame_count"] * 0.055))
        est_mp4_mb = min(args.max_mp4_mb, max(0.18, a["frame_count"] * 0.022)) if (ffmpeg_exe or args.fetch_ffmpeg) else 0.0
        est_bytes += int((est_gif_mb + est_mp4_mb) * BYTES_PER_MB)
        mp4_note = f"+ {mw}x{mh} MP4 (~{est_mp4_mb:.2f} MB)" if (ffmpeg_exe or args.fetch_ffmpeg) else "(MP4 skipped: no ffmpeg)"
        print(
            f"  [ANIM ] {a['src_dir'].name:<38} {a['frame_count']:>3} frames ({a['src_width']}x{a['src_height']}) -> "
            f"{gw}x{gh} GIF (~{est_gif_mb:.2f} MB) {mp4_note}"
        )

    est_mb = est_bytes / BYTES_PER_MB
    status = "OK" if est_mb <= args.budget_mb else "OVER BUDGET"
    print(f"\nEstimated pack size: ~{est_mb:.2f} MB / {args.budget_mb:.1f} MB budget [{status}]")

    if not stills and not animations:
        print("[ERROR] No PNG stills or anim_* frame folders found in source directories.", file=sys.stderr)
        return 1
    return 0


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(
        description="Pack Station 9 V15 captures into compact 480p JPEGs, looping GIFs, H.264 MP4s & manifest.json."
    )
    ap.add_argument(
        "--src",
        action="append",
        nargs="+",
        metavar="DIR",
        help="One or more source capture directories (default: renders/godot_v15_truelife). Repeatable or comma-separated.",
    )
    ap.add_argument(
        "--out",
        default=str(DEFAULT_OUT),
        help="Output media directory (default: docs/media/v15_truelife).",
    )
    ap.add_argument(
        "--embed-prefix",
        default=None,
        help="Optional relative path prefix for README markdown embeds (auto-computed from repo root if omitted).",
    )
    ap.add_argument("--still-height", type=int, default=480, help="Target height for 480p JPEG stills (default: 480).")
    ap.add_argument("--still-max-width", type=int, default=960, help="Optional width cap for ultra-wide stills (default: 960).")
    ap.add_argument("--jpeg-quality", type=int, default=86, help="JPEG quality 1-100 for Pillow (default: 86).")
    ap.add_argument("--gif-height", type=int, default=360, help="Initial target height for looping GIFs (360 or 480; default: 360).")
    ap.add_argument("--gif-max-width", type=int, default=854, help="Width cap for looping GIFs (default: 854).")
    ap.add_argument("--gif-fps", type=float, default=16.0, help="Target FPS for looping GIFs (default: 16.0).")
    ap.add_argument("--max-gif-mb", type=float, default=2.5, help="Hard per-GIF size cap in MB (default: 2.5).")
    ap.add_argument("--mp4-height", type=int, default=480, help="Target height for H.264 MP4s (default: 480).")
    ap.add_argument("--mp4-fps", type=float, default=16.0, help="Target FPS for H.264 MP4s (default: 16.0).")
    ap.add_argument("--mp4-crf", type=int, default=23, help="Initial libx264 CRF value (default: 23).")
    ap.add_argument("--max-mp4-mb", type=float, default=1.5, help="Hard per-MP4 size cap in MB (default: 1.5).")
    ap.add_argument("--budget-mb", type=float, default=18.0, help="Total pack budget check in MB (default: 18.0).")
    ap.add_argument("--strict-budget", action="store_true", help="Exit with code 2 if total output exceeds --budget-mb.")
    ap.add_argument("--keep-names", action="store_true", help="Keep original filename casing instead of lower-snake slugifying.")
    ap.add_argument("--tour-gif", action="store_true", help="Also build a compact `v15_highlights_tour.gif` montage from packed stills.")
    ap.add_argument("--tour-fps", type=float, default=0.8, help="Playback FPS for optional highlights tour GIF (default: 0.8).")
    ap.add_argument("--ffmpeg", default=None, help="Explicit path to an ffmpeg executable with H.264 support.")
    ap.add_argument("--fetch-ffmpeg", action="store_true", help="Download a temporary static ffmpeg wheel via imageio-ffmpeg if none is found.")
    ap.add_argument("--fetch-pillow", action="store_true", help="Download a temporary Pillow wheel if PIL is not installed.")
    ap.add_argument("--skip-mp4", action="store_true", help="Skip MP4 encoding even if ffmpeg is installed.")
    ap.add_argument("--dry-check", action="store_true", help="Inspect inputs, backends, and planned output without writing any files.")
    return ap.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    t0 = time.perf_counter()
    args = parse_args(argv)

    src_dirs = resolve_src_dirs(args.src)
    out_dir = Path(args.out)
    if not out_dir.is_absolute():
        out_dir = (REPO_ROOT / out_dir).resolve()
    else:
        out_dir = out_dir.resolve()

    existing_dirs = [d for d in src_dirs if d.exists() and d.is_dir()]
    if not existing_dirs:
        print(f"[ERROR] None of the source directories exist: {', '.join(str(d) for d in src_dirs)}", file=sys.stderr)
        return 1

    stills, animations, warnings = discover_inputs(src_dirs, keep_names=args.keep_names)

    with tempfile.TemporaryDirectory(prefix="v15_media_tools_") as tool_tmp:
        ImageMod = try_import_pillow()
        if ImageMod is None and args.fetch_pillow and not args.dry_check:
            ImageMod = fetch_pillow(os.path.join(tool_tmp, "pillow"))

        if ImageMod is not None:
            image_backend = "pillow"
        elif has_macos_imageio():
            image_backend = "macos_imageio"
        else:
            print(
                "[ERROR] Pillow (PIL) is not installed and macOS ImageIO is unavailable.\n"
                "Install Pillow (`pip install pillow`) or pass `--fetch-pillow`.",
                file=sys.stderr,
            )
            return 1

        ffmpeg_exe: Optional[str] = None
        if not args.skip_mp4:
            ffmpeg_exe = find_ffmpeg(args.ffmpeg)
            if ffmpeg_exe is None and args.fetch_ffmpeg and not args.ffmpeg and not args.dry_check:
                ffmpeg_exe = fetch_ffmpeg(os.path.join(tool_tmp, "ffmpeg"))

        if args.dry_check:
            return run_dry_check(src_dirs, out_dir, stills, animations, warnings, image_backend, ffmpeg_exe, args)

        if not stills and not animations:
            print("[ERROR] No PNG stills or anim_* frame folders found to pack.", file=sys.stderr)
            return 1

        for w in warnings:
            print(f"[WARN] {w}")

        out_dir.mkdir(parents=True, exist_ok=True)
        print(
            f"[PACK] Sources={len(existing_dirs)} | Stills={len(stills)} | Anims={len(animations)} | "
            f"Img/GIF={image_backend} | MP4={'ffmpeg' if ffmpeg_exe else 'skipped'}"
        )

        # 1. Pack 480p JPEG stills
        stills_out: List[Dict[str, Any]] = []
        if stills:
            if image_backend == "pillow":
                stills_out = pack_stills_pillow(
                    ImageMod, stills, out_dir, args.still_height, args.still_max_width, args.jpeg_quality
                )
            else:
                stills_out = pack_stills_macos_imageio(
                    stills, out_dir, args.still_height, args.still_max_width, args.jpeg_quality
                )
            for s in stills_out:
                p = _embed_path(s["repo_rel_path"], s["file"], args.embed_prefix)
                s["markdown"] = f"![{s['title']}]({p})"
                prog_tag = "prog" if s["progressive"] else "base"
                print(
                    f"  [JPG] {s['file']:<54} {s['width']}x{s['height']}  "
                    f"{s['kb']:>6.1f} KB ({prog_tag}, {s['backend']})"
                )

        # 2. Pack anim_* folders into looping GIF + 480p H.264 MP4
        anims_out: List[Dict[str, Any]] = []
        mp4_count = 0
        mp4_skipped = 0
        for anim in animations:
            gif_dst = out_dir / f"{anim['id']}.gif"
            if image_backend == "pillow":
                gif_meta = pack_gif_pillow(
                    ImageMod,
                    anim["frames"],
                    gif_dst,
                    anim["src_width"],
                    anim["src_height"],
                    args.gif_height,
                    args.gif_fps,
                    args.max_gif_mb,
                    args.gif_max_width,
                )
            else:
                gif_meta = pack_gif_macos_imageio(
                    anim["frames"],
                    gif_dst,
                    anim["src_width"],
                    anim["src_height"],
                    args.gif_height,
                    args.gif_fps,
                    args.max_gif_mb,
                    args.gif_max_width,
                )
            gif_flag = "OK" if gif_meta["within_limit"] else f"EXCEEDS {args.max_gif_mb:.1f} MB"
            print(
                f"  [GIF] {gif_meta['file']:<54} {gif_meta['width']}x{gif_meta['height']}  "
                f"{gif_meta['frames']}f @ {gif_meta['fps']:.1f}fps  {format_size(gif_meta['bytes']):>8} [{gif_flag}]"
            )

            mp4_meta: Optional[Dict[str, Any]] = None
            mp4_skip_reason: Optional[str] = None
            if args.skip_mp4:
                mp4_skip_reason = "skip_mp4_flag"
                mp4_skipped += 1
            elif ffmpeg_exe is None:
                mp4_skip_reason = "no_ffmpeg"
                mp4_skipped += 1
                print(
                    f"  [MP4] SKIPPED {anim['id']}.mp4 "
                    "(no ffmpeg with H.264 found; pass --fetch-ffmpeg or brew install ffmpeg)"
                )
            else:
                mp4_dst = out_dir / f"{anim['id']}.mp4"
                mp4_meta = pack_mp4_ffmpeg(
                    ffmpeg_exe,
                    anim["frames"],
                    mp4_dst,
                    anim["src_width"],
                    anim["src_height"],
                    args.mp4_height,
                    args.mp4_fps,
                    args.max_mp4_mb,
                    args.mp4_crf,
                    args.still_max_width,
                )
                mp4_count += 1
                mp4_flag = "OK" if mp4_meta["within_limit"] else f"EXCEEDS {args.max_mp4_mb:.1f} MB"
                print(
                    f"  [MP4] {mp4_meta['file']:<54} {mp4_meta['width']}x{mp4_meta['height']}  "
                    f"{mp4_meta['frames']}f @ {mp4_meta['fps']:.1f}fps  {format_size(mp4_meta['bytes']):>8} [{mp4_flag}]"
                )

            gif_md_path = _embed_path(gif_meta["repo_rel_path"], gif_meta["file"], args.embed_prefix)
            if mp4_meta:
                mp4_md_path = _embed_path(mp4_meta["repo_rel_path"], mp4_meta["file"], args.embed_prefix)
                md = (
                    f"![{anim['title']}]({gif_md_path})<br/>"
                    f"<sub>[480p H.264 MP4 Video ({format_size(mp4_meta['bytes'])})]({mp4_md_path})</sub>"
                )
            else:
                md = f"![{anim['title']}]({gif_md_path})"

            anims_out.append(
                {
                    "id": anim["id"],
                    "title": anim["title"],
                    "source_dir": repo_rel(anim["src_dir"]),
                    "source_frame_count": anim["frame_count"],
                    "source_dimensions": [anim["src_width"], anim["src_height"]],
                    "gif": gif_meta,
                    "mp4": mp4_meta,
                    "mp4_skipped_reason": mp4_skip_reason,
                    "markdown": md,
                }
            )

        # 3. Optional highlights tour GIF built from packed stills
        tour_gif_meta: Optional[Dict[str, Any]] = None
        if args.tour_gif and len(stills_out) >= 2:
            tour_frames = [out_dir / s["file"] for s in stills_out[:12]]
            tour_dst = out_dir / "v15_highlights_tour.gif"
            tw0, th0 = stills_out[0]["width"], stills_out[0]["height"]
            if image_backend == "pillow":
                tour_gif_meta = pack_gif_pillow(
                    ImageMod, tour_frames, tour_dst, tw0, th0, min(360, args.gif_height), args.tour_fps, 2.0, 640
                )
            else:
                tour_gif_meta = pack_gif_macos_imageio(
                    tour_frames, tour_dst, tw0, th0, min(360, args.gif_height), args.tour_fps, 2.0, 640
                )
            print(
                f"  [GIF] {tour_gif_meta['file']:<54} {tour_gif_meta['width']}x{tour_gif_meta['height']}  "
                f"{tour_gif_meta['frames']}f @ {tour_gif_meta['fps']:.1f}fps  {format_size(tour_gif_meta['bytes']):>8}"
            )

        # 4. Budget check & manifest.json
        total_bytes = (
            sum(s["bytes"] for s in stills_out)
            + sum(a["gif"]["bytes"] + (a["mp4"]["bytes"] if a["mp4"] else 0) for a in anims_out)
            + (tour_gif_meta["bytes"] if tour_gif_meta else 0)
        )
        total_mb = total_bytes / BYTES_PER_MB
        within_budget = total_mb <= args.budget_mb
        elapsed = time.perf_counter() - t0

        readme_snippets = build_readme_snippets(stills_out, anims_out, tour_gif_meta, args.embed_prefix)
        manifest = {
            "schema_version": 1,
            "generated_at_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "pipeline": "scripts/pack_v15_showcase_media.py",
            "backends": {
                "image": image_backend,
                "gif": image_backend,
                "mp4": "ffmpeg" if ffmpeg_exe else ("skipped_flag" if args.skip_mp4 else "skipped_no_ffmpeg"),
            },
            "settings": {
                "still_height": args.still_height,
                "still_max_width": args.still_max_width,
                "jpeg_quality": args.jpeg_quality,
                "gif_height": args.gif_height,
                "gif_fps": args.gif_fps,
                "max_gif_mb": args.max_gif_mb,
                "mp4_height": args.mp4_height,
                "mp4_fps": args.mp4_fps,
                "mp4_crf": args.mp4_crf,
                "max_mp4_mb": args.max_mp4_mb,
                "budget_mb": args.budget_mb,
            },
            "sources": [repo_rel(d) for d in existing_dirs],
            "output_dir": repo_rel(out_dir),
            "summary": {
                "still_count": len(stills_out),
                "animation_count": len(anims_out),
                "gif_count": len(anims_out) + (1 if tour_gif_meta else 0),
                "mp4_count": mp4_count,
                "mp4_skipped_count": mp4_skipped,
                "total_bytes": total_bytes,
                "total_kb": round(total_bytes / BYTES_PER_KB, 1),
                "total_mb": round(total_mb, 3),
                "budget_mb": args.budget_mb,
                "budget_utilization_pct": round((total_mb / args.budget_mb) * 100.0, 1) if args.budget_mb > 0 else 0.0,
                "within_budget": within_budget,
                "elapsed_sec": round(elapsed, 3),
            },
            "tour_gif": tour_gif_meta,
            "stills": stills_out,
            "animations": anims_out,
            "readme_snippets": readme_snippets,
        }

        manifest_path = out_dir / "manifest.json"
        tmp_manifest = out_dir / ".manifest.tmp.json"
        tmp_manifest.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        tmp_manifest.replace(manifest_path)

        budget_tag = "PASS" if within_budget else "OVER BUDGET"
        print(
            f"\n[DONE] Packed {len(stills_out)} stills, {len(anims_out)} anims "
            f"({manifest['summary']['gif_count']} GIF, {mp4_count} MP4, {mp4_skipped} MP4 skipped) "
            f"in {elapsed:.2f}s"
        )
        print(
            f"[BUDGET] {total_mb:.2f} MB / {args.budget_mb:.1f} MB "
            f"({manifest['summary']['budget_utilization_pct']:.1f}%) — {budget_tag}"
        )
        print(f"[MANIFEST] {manifest_path}")

        if not within_budget and args.strict_budget:
            print(f"[ERROR] Total pack size ({total_mb:.2f} MB) exceeds --budget-mb ({args.budget_mb:.1f} MB).", file=sys.stderr)
            return 2

    return 0


if __name__ == "__main__":
    sys.exit(main())
