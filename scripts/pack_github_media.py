#!/usr/bin/env python3
"""Compact 480p GitHub Media Packer for Portland Fire Station 9 & FMA 09.

Zero external pip dependencies on macOS:
  - 480p JPEG screenshots via native `/usr/bin/sips`
  - 480p looping animated GIFs via native macOS `ImageIO` (`swift`)
  - 480p H.264 MP4 clips via Blender's built-in FFMPEG Video Sequencer
"""

import argparse
import glob
import os
import subprocess
import sys
import tempfile

JXA_GIF_ENCODER = r"""
ObjC.import('Foundation');
ObjC.import('ImageIO');
ObjC.import('stdlib');

function run(argv) {
    if (argv.length < 3) {
        $.exit(1);
    }
    var outPath = argv[0];
    var fps = parseFloat(argv[1]) || 10.0;
    var delay = 1.0 / Math.max(fps, 0.2);
    var frames = argv.slice(2);

    var outURL = $.NSURL.fileURLWithPath(outPath);
    var dest = $.CGImageDestinationCreateWithURL(outURL, $('com.compuserve.gif'), frames.length, null);
    var gifProps = $({
        '{GIF}': {
            'LoopCount': 0
        }
    });
    $.CGImageDestinationSetProperties(dest, gifProps);

    var frameProps = $({
        '{GIF}': {
            'DelayTime': delay,
            'UnclampedDelayTime': delay
        }
    });

    for (var i = 0; i < frames.length; i++) {
        var url = $.NSURL.fileURLWithPath(frames[i]);
        var src = $.CGImageSourceCreateWithURL(url, null);
        if (!src) continue;
        var cgImg = $.CGImageSourceCreateImageAtIndex(src, 0, null);
        if (cgImg) {
            $.CGImageDestinationAddImage(dest, cgImg, frameProps);
        }
    }
    var ok = $.CGImageDestinationFinalize(dest);
    if (!ok) $.exit(1);
}
"""

BLENDER_MP4_SCRIPT = r"""
import bpy, os, sys

argv = sys.argv[sys.argv.index("--") + 1:]
out_mp4 = argv[0]
width = int(argv[1])
height = int(argv[2])
fps = int(argv[3])
frames = argv[4:]

scene = bpy.context.scene
scene.sequence_editor_create()
seq = scene.sequence_editor
strips = seq.strips if hasattr(seq, "strips") else seq.sequences

for idx, fpath in enumerate(frames):
    strips.new_image(name=f"f_{idx:04d}", filepath=os.path.abspath(fpath), channel=1, frame_start=idx + 1)

scene.frame_start = 1
scene.frame_end = len(frames)
scene.render.fps = fps
scene.render.resolution_x = width
scene.render.resolution_y = height
scene.render.resolution_percentage = 100
scene.render.filepath = os.path.abspath(out_mp4)
if hasattr(scene.render.image_settings, "media_type"):
    scene.render.image_settings.media_type = 'VIDEO'
else:
    scene.render.image_settings.file_format = 'FFMPEG'
scene.render.ffmpeg.format = 'MPEG4'
scene.render.ffmpeg.codec = 'H264'
scene.render.ffmpeg.constant_rate_factor = 'MEDIUM'
scene.render.ffmpeg.ffmpeg_preset = 'GOOD'
scene.render.ffmpeg.audio_codec = 'NONE'

bpy.ops.render.render(animation=True)
"""


def pack_image(src: str, dst: str, width: int = 854, quality: int = 82) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(dst)), exist_ok=True)
    cmd = [
        "/usr/bin/sips",
        "--resampleWidth", str(width),
        "-s", "format", "jpeg",
        "-s", "formatOptions", str(quality),
        src,
        "--out", dst,
    ]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    sz_kb = os.path.getsize(dst) / 1024.0
    print(f"[IMG] {os.path.basename(dst)} ({sz_kb:.1f} KB)")


def _resolve_frames(pattern_or_dir: str) -> list[str]:
    if os.path.isdir(pattern_or_dir):
        frames = sorted(
            glob.glob(os.path.join(pattern_or_dir, "*.png"))
            + glob.glob(os.path.join(pattern_or_dir, "*.jpg"))
        )
    else:
        frames = sorted(glob.glob(pattern_or_dir))
    if not frames:
        raise FileNotFoundError(f"No frames matched: {pattern_or_dir}")
    return frames


def pack_gif(frames_input: list[str], dst: str, width: int = 640, fps: float = 10.0) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(dst)), exist_ok=True)
    with tempfile.TemporaryDirectory() as td:
        resized = []
        for idx, p in enumerate(frames_input):
            rp = os.path.join(td, f"f_{idx:04d}.png")
            subprocess.run(
                ["/usr/bin/sips", "--resampleWidth", str(width), "-s", "format", "png", os.path.abspath(p), "--out", rp],
                check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
            )
            resized.append(rp)
        js_path = os.path.join(td, "enc.js")
        with open(js_path, "w") as tf:
            tf.write(JXA_GIF_ENCODER)
        cmd = ["/usr/bin/osascript", "-l", "JavaScript", js_path, os.path.abspath(dst), str(fps)] + resized
        subprocess.run(cmd, check=True)
    sz_kb = os.path.getsize(dst) / 1024.0
    print(f"[GIF] {os.path.basename(dst)} ({len(frames_input)} frames @ {fps:.2f} fps, {sz_kb:.1f} KB)")


def pack_mp4(frames_input: list[str], dst: str, width: int = 854, height: int = 480, fps: int = 15) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(dst)), exist_ok=True)
    with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False) as tf:
        tf.write(BLENDER_MP4_SCRIPT)
        py_path = tf.name
    try:
        cmd = [
            "/Applications/Blender.app/Contents/MacOS/Blender",
            "--background", "--factory-startup",
            "--python", py_path, "--",
            dst, str(width), str(height), str(fps),
        ] + frames_input
        subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL)
    finally:
        if os.path.exists(py_path):
            os.remove(py_path)
    sz_kb = os.path.getsize(dst) / 1024.0
    print(f"[MP4] {os.path.basename(dst)} ({len(frames_input)} frames @ {fps} fps, {sz_kb:.1f} KB)")


def main() -> int:
    ap = argparse.ArgumentParser(description="Pack 480p screenshots, GIFs, and MP4s for GitHub")
    sub = ap.add_subparsers(dest="mode", required=True)

    p_img = sub.add_parser("img", help="Resize PNG/JPG to compact 480p JPEG")
    p_img.add_argument("src")
    p_img.add_argument("dst")
    p_img.add_argument("--width", type=int, default=854)
    p_img.add_argument("--quality", type=int, default=82)

    p_gif = sub.add_parser("gif", help="Encode image sequence to compact looping GIF")
    p_gif.add_argument("dst")
    p_gif.add_argument("frames", nargs="+")
    p_gif.add_argument("--width", type=int, default=640)
    p_gif.add_argument("--fps", type=float, default=10.0)

    p_mp4 = sub.add_parser("mp4", help="Encode image sequence to compact 480p H.264 MP4")
    p_mp4.add_argument("dst")
    p_mp4.add_argument("frames", nargs="+")
    p_mp4.add_argument("--width", type=int, default=854)
    p_mp4.add_argument("--height", type=int, default=480)
    p_mp4.add_argument("--fps", type=int, default=15)

    args = ap.parse_args()
    if args.mode == "img":
        pack_image(args.src, args.dst, args.width, args.quality)
    elif args.mode == "gif":
        resolved = []
        for f in args.frames:
            resolved.extend(_resolve_frames(f))
        pack_gif(resolved, args.dst, args.width, args.fps)
    elif args.mode == "mp4":
        resolved = []
        for f in args.frames:
            resolved.extend(_resolve_frames(f))
        pack_mp4(resolved, args.dst, args.width, args.height, args.fps)
    return 0


if __name__ == "__main__":
    sys.exit(main())
