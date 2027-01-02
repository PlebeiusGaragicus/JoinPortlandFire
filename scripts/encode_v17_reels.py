#!/usr/bin/env python3
"""Encodes the V17 gameplay reels as H.264 MP4s for the web, with Blender 5.3's own FFmpeg. No external ffmpeg is needed.

Input: the numbered JPEGs and posters that `--v17-capture-reels` (godot_sim/scripts/main.gd) writes to /tmp/v17_reels:

    /tmp/v17_reels/<reel>/frame_0000.jpg ...
    /tmp/v17_reels/<reel>_poster.jpg            (optional; otherwise the sharpest frame becomes the poster)

Output: <out-dir>/<reel>.mp4 and <out-dir>/<reel>.jpg, 1280x720, 24 fps, H.264 4:2:0, silent, index at the front of the file.

    /Applications/Blender.app/Contents/MacOS/Blender --background --python-exit-code 1 \\
        --python scripts/encode_v17_reels.py -- --in-dir /tmp/v17_reels --out-dir docs/media/v17_showcase

    python3 scripts/encode_v17_reels.py --dry-run          checks the input and prints the plan, writes nothing
"""
import argparse
import os
import re
import shutil
import struct
import sys
import tempfile
from typing import Dict, Iterator, List, Optional, Tuple

try:
    import bpy  # type: ignore
except ImportError:
    bpy = None

REELS = ("house_fire_smoke_explosion", "station9_fma9_showcase", "scba_and_crew_showcase")
SIZE = (1280, 720)
FPS = 24
QUALITY_STEPS = ("HIGH", "MEDIUM", "LOW", "VERYLOW")      # Blender's CRF names, best first
FRAME_RE = re.compile(r"^frame_(\d+)\.jpe?g$", re.IGNORECASE)
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class ReelError(Exception):
    """A reel that cannot be encoded, with the reason."""


# --- Input -------------------------------------------------------------------------------------------------------------

def jpeg_size(path: str) -> Tuple[int, int]:
    """Width and height from the JPEG's frame header."""
    with open(path, "rb") as f:
        if f.read(2) != b"\xff\xd8":
            raise ReelError("%s is not a JPEG" % path)
        while True:
            b = f.read(1)
            while b and b != b"\xff":
                b = f.read(1)
            while b == b"\xff":
                b = f.read(1)
            if not b:
                raise ReelError("%s has no frame header" % path)
            marker = b[0]
            if marker == 0x01 or 0xD0 <= marker <= 0xD7:
                continue
            head = f.read(2)
            if len(head) < 2:
                raise ReelError("%s is cut short" % path)
            length = struct.unpack(">H", head)[0]
            if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
                h, w = struct.unpack(">xHH", f.read(5))
                return w, h
            f.seek(length - 2, os.SEEK_CUR)


def find_frames(folder: str) -> List[str]:
    """The frame files in order. A gap in the numbers means that the capture broke off or was mixed with another one."""
    if not os.path.isdir(folder):
        raise ReelError("no folder %s" % folder)
    found = sorted((int(m.group(1)), n) for n, m in ((n, FRAME_RE.match(n)) for n in os.listdir(folder)) if m)
    if len(found) < 2:
        raise ReelError("%d frames in %s" % (len(found), folder))
    first = found[0][0]
    for i, (number, name) in enumerate(found):
        if number != first + i:
            raise ReelError("frame %04d is missing in %s (next is %s)" % (first + i, folder, name))
    for _, name in (found[0], found[-1]):
        if jpeg_size(os.path.join(folder, name)) != SIZE:
            raise ReelError("%s is %dx%d, not %dx%d" % ((name,) + jpeg_size(os.path.join(folder, name)) + SIZE))
    return [name for _, name in found]


def choose_poster(in_dir: str, reel: str, frames: List[str]) -> str:
    """The poster the capture picked, or else the sharpest frame. At a fixed JPEG quality, detail costs bytes, so the largest
    file is the sharpest picture. The first and last tenth are left out."""
    picked = os.path.join(in_dir, reel + "_poster.jpg")
    if os.path.isfile(picked):
        jpeg_size(picked)
        return picked
    edge = len(frames) // 10
    inner = frames[edge:len(frames) - edge] or frames
    return max((os.path.join(in_dir, reel, n) for n in inner), key=os.path.getsize)


# --- MP4 ---------------------------------------------------------------------------------------------------------------

CONTAINERS = {b"moov", b"trak", b"mdia", b"minf", b"stbl"}


def boxes(data: bytes, start: int = 0, end: Optional[int] = None) -> Iterator[Tuple[bytes, int, int, int]]:
    """(type, start of box, start of content, end of box) of every box on this level."""
    end = len(data) if end is None else end
    while start + 8 <= end:
        size, kind = struct.unpack_from(">I4s", data, start)
        body = start + 8
        if size == 1:
            size = struct.unpack_from(">Q", data, start + 8)[0]
            body += 8
        elif size == 0:
            size = end - start
        if size < body - start or start + size > end:
            raise ReelError("damaged MP4: box %r at byte %d" % (kind, start))
        yield kind, start, body, start + size
        start += size


def walk(data: bytes, start: int = 0, end: Optional[int] = None) -> Iterator[Tuple[bytes, int, int]]:
    """(type, start of content, end of box) of every box, going into the containers."""
    for kind, _, body, stop in boxes(data, start, end):
        yield kind, body, stop
        if kind in CONTAINERS:
            for inner in walk(data, body, stop):
                yield inner


def faststart(data: bytes) -> bytes:
    """Moves the index (moov) in front of the picture data, so that a browser can start before it has the whole file."""
    top = list(boxes(data))
    kinds = [b[0] for b in top]
    if b"moov" not in kinds or b"mdat" not in kinds:
        raise ReelError("the MP4 has no moov or no mdat box")
    moov_at, mdat_at = kinds.index(b"moov"), kinds.index(b"mdat")
    if moov_at < mdat_at:
        return data
    _, m0, _, m1 = top[moov_at]
    insert = top[mdat_at][1]
    moov = bytearray(data[m0:m1])
    shift = len(moov)                       # what lies between `insert` and the old index moves back by this much
    for kind, body, _ in walk(bytes(moov)):
        if kind not in (b"stco", b"co64"):
            continue
        fmt, step = (">I", 4) if kind == b"stco" else (">Q", 8)
        count = struct.unpack_from(">I", moov, body + 4)[0]
        for i in range(count):
            at = body + 8 + i * step
            offset = struct.unpack_from(fmt, moov, at)[0]
            if insert <= offset < m0:
                offset += shift
                if kind == b"stco" and offset > 0xFFFFFFFF:
                    raise ReelError("the MP4 is too large for 32-bit offsets")
                struct.pack_into(fmt, moov, at, offset)
    return data[:insert] + bytes(moov) + data[insert:m0] + data[m1:]


def inspect_mp4(data: bytes) -> Dict[str, object]:
    """Codec, size, frame count and duration, read from the index."""
    info: Dict[str, object] = {"codec": "", "profile": 0, "size": (0, 0), "frames": 0, "seconds": 0.0, "tracks": 0}
    for kind, body, _ in walk(data):
        if kind == b"trak":
            info["tracks"] = int(info["tracks"]) + 1            # type: ignore[call-overload]
        elif kind == b"mvhd":
            if data[body] == 1:
                scale, length = struct.unpack_from(">IQ", data, body + 20)
            else:
                scale, length = struct.unpack_from(">II", data, body + 12)
            info["seconds"] = length / float(scale or 1)
        elif kind == b"stsz":
            info["frames"] = struct.unpack_from(">I", data, body + 8)[0]
        elif kind == b"stsd":
            entry = body + 8
            info["codec"] = data[entry + 4:entry + 8].decode("latin-1")
            info["size"] = struct.unpack_from(">HH", data, entry + 32)
            avcc = data.find(b"avcC", entry, entry + 400)
            if avcc >= 0:
                info["profile"] = data[avcc + 5]
    return info


def check_mp4(data: bytes, frames: int) -> Dict[str, object]:
    """Raises if Safari, Chrome or iOS would have trouble with the file."""
    info = inspect_mp4(data)
    faults = []
    if info["codec"] not in ("avc1", "avc3"):
        faults.append("codec %s" % info["codec"])
    if info["profile"] not in (66, 77, 100):                  # Baseline, Main, High; 122 and 244 are 10 bit and 4:4:4
        faults.append("H.264 profile %s" % info["profile"])
    if tuple(info["size"]) != SIZE:                           # type: ignore[arg-type]
        faults.append("size %s" % (info["size"],))
    if info["frames"] != frames:
        faults.append("%s frames instead of %d" % (info["frames"], frames))
    if info["tracks"] != 1:
        faults.append("%s tracks instead of 1" % info["tracks"])
    if faults:
        raise ReelError("unusable MP4: " + ", ".join(faults))
    return info


# --- Blender -----------------------------------------------------------------------------------------------------------

def setup_scene(folder: str, frames: List[str]) -> "bpy.types.Scene":
    """A scene with nothing in it but the JPEGs as one strip."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    se = scene.sequence_editor_create()
    strips = getattr(se, "strips", None)
    if strips is None:                                        # before Blender 4.4
        strips = se.sequences
    strip = strips.new_image(name="reel", filepath=os.path.join(folder, frames[0]), channel=1, frame_start=1, fit_method="FIT")
    for name in frames[1:]:
        strip.elements.append(name)
    for length in ("frame_final_duration", "duration"):       # a strip that kept the length of one picture ends in black
        if hasattr(strip, length):
            if getattr(strip, length) != len(frames):
                setattr(strip, length, len(frames))
            if getattr(strip, length) != len(frames):
                raise ReelError("the strip is %s frames long instead of %d" % (getattr(strip, length), len(frames)))
            break
    scene.frame_start = 1
    scene.frame_end = len(frames)
    scene.frame_step = 1

    r = scene.render
    r.resolution_x, r.resolution_y = SIZE
    r.resolution_percentage = 100
    r.pixel_aspect_x = r.pixel_aspect_y = 1.0
    r.fps, r.fps_base = FPS, 1.0
    r.use_sequencer = True
    r.use_compositing = False
    r.use_stamp = False
    # The frames are finished pictures. Any other view transform would grade them a second time.
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    scene.view_settings.exposure = 0.0
    scene.view_settings.gamma = 1.0

    if hasattr(r.image_settings, "media_type"):               # Blender 5: FFMPEG is only on offer for videos
        r.image_settings.media_type = "VIDEO"
    r.image_settings.file_format = "FFMPEG"
    r.image_settings.color_mode = "RGB"
    f = r.ffmpeg
    f.format = "MPEG4"
    f.codec = "H264"
    f.ffmpeg_preset = "GOOD"
    f.gopsize = FPS                                           # one key frame a second, for clean loops and seeking
    f.audio_codec = "NONE"
    return scene


def render_mp4(scene: "bpy.types.Scene", quality: str) -> bytes:
    with tempfile.TemporaryDirectory(prefix="v17_reel_") as tmp:
        scene.render.ffmpeg.constant_rate_factor = quality
        scene.render.filepath = os.path.join(tmp, "reel.mp4")
        bpy.ops.render.render(animation=True)
        made = [n for n in os.listdir(tmp) if n.lower().endswith(".mp4")]      # Blender may add the frame range
        if len(made) != 1:
            raise ReelError("Blender wrote %s" % (made or "no MP4"))
        with open(os.path.join(tmp, made[0]), "rb") as f:
            return f.read()


def write_file(path: str, data: bytes) -> None:
    """All or nothing: the page never gets half a video."""
    part = path + ".part"
    with open(part, "wb") as f:
        f.write(data)
    os.replace(part, path)


def encode(folder: str, frames: List[str], out: str, quality: str, max_mb: float) -> str:
    scene = setup_scene(folder, frames)
    for step in QUALITY_STEPS[QUALITY_STEPS.index(quality):]:
        data = faststart(render_mp4(scene, step))
        info = check_mp4(data, len(frames))
        mb = len(data) / 1e6
        if mb <= max_mb:
            write_file(out, data)
            return "%.2f MB, CRF %s, %s frames, %.2f s, H.264 profile %s" % (mb, step, info["frames"], info["seconds"], info["profile"])
        print("  [INFO] %.1f MB at CRF %s is over %.0f MB" % (mb, step, max_mb), flush=True)
    raise ReelError("over %.0f MB at every quality" % max_mb)


# --- Command line ------------------------------------------------------------------------------------------------------

def parse_args(argv: List[str]) -> argparse.Namespace:
    p = argparse.ArgumentParser(prog="encode_v17_reels.py", description="V17 gameplay reels -> H.264 MP4 for the web")
    p.add_argument("--in-dir", default="/tmp/v17_reels")
    p.add_argument("--out-dir", default=os.path.join(REPO, "docs", "media", "v17_showcase"))
    p.add_argument("--reel", action="append", choices=REELS, help="only this reel; may be repeated")
    p.add_argument("--quality", default="HIGH", choices=QUALITY_STEPS, help="CRF to start with; lowered until --max-mb is met")
    p.add_argument("--max-mb", type=float, default=12.0)
    p.add_argument("--dry-run", action="store_true", help="check the input and print the plan; works in plain python3")
    return p.parse_args(argv)


def main() -> int:
    # Blender passes its own arguments along; ours come after "--"
    if "--" in sys.argv:
        argv = sys.argv[sys.argv.index("--") + 1:]
    else:
        argv = [] if bpy is not None else sys.argv[1:]
    args = parse_args(argv)
    in_dir, out_dir = os.path.abspath(args.in_dir), os.path.abspath(args.out_dir)
    if bpy is None and not args.dry_run:
        print("[FAIL] Run this inside Blender, or add --dry-run. See the top of the file.", file=sys.stderr)
        return 2
    print("=== V17 reels: %s -> %s%s ===" % (in_dir, out_dir, " (dry run)" if args.dry_run else ""), flush=True)
    failed = 0
    for reel in args.reel or REELS:
        folder = os.path.join(in_dir, reel)
        try:
            frames = find_frames(folder)
            poster = choose_poster(in_dir, reel, frames)
            plan = "%d frames = %.1f s, poster %s" % (len(frames), len(frames) / float(FPS), os.path.relpath(poster, in_dir))
            if args.dry_run:
                print("  [READY] %s: %s" % (reel, plan), flush=True)
                continue
            print("  [ENCODE] %s: %s" % (reel, plan), flush=True)
            os.makedirs(out_dir, exist_ok=True)
            result = encode(folder, frames, os.path.join(out_dir, reel + ".mp4"), args.quality, args.max_mb)
            shutil.copyfile(poster, os.path.join(out_dir, reel + ".jpg"))
            print("  [PASS] %s.mp4: %s" % (reel, result), flush=True)
        except ReelError as e:
            failed += 1
            print("  [%s] %s: %s" % ("NOT READY" if args.dry_run else "FAIL", reel, e), flush=True)
    print("=== %d of %d reels %s ===" % (len(args.reel or REELS) - failed, len(args.reel or REELS), "ready" if args.dry_run else "encoded"), flush=True)
    return 1 if failed and not args.dry_run else 0


if __name__ == "__main__":
    code = main()
    if code:
        sys.exit(code)
