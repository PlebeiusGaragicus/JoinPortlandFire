#!/usr/bin/env python3
"""Compress the BOEC radio recordings to small Ogg Vorbis files for the web, iOS and VegaOS builds.

Input : godot_sim/audio/boec/*.wav   (never modified or deleted)
Output: godot_sim/audio/boec/*.ogg   (mono, 22.05 kHz, Vorbis -q:a 2; boec_radio_audio.gd prefers these)

Run:  python3 scripts/compress_boec_audio_ogg.py                 encode whatever is missing or out of date
      python3 scripts/compress_boec_audio_ogg.py --force         encode everything again
      python3 scripts/compress_boec_audio_ogg.py --fetch-ffmpeg  no ffmpeg here? use a temporary copy from PyPI

The format is Vorbis and not Opus because Godot cannot play Opus.

ffmpeg is looked for in --ffmpeg, $FFMPEG, PATH, Homebrew and the imageio-ffmpeg package. Without one the script explains
what to do and exits 0, since the game plays the WAVs just as well. It exits 1 if an encode fails.

Godot only sees a new .ogg once it has been imported: open the editor, or run Godot with --headless --import.
"""
import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BOEC_DIR = ROOT / "godot_sim" / "audio" / "boec"
SAMPLE_RATE = 22050
QUALITY = "2"
MAX_DRIFT_S = 0.05
MB = 1_000_000


def has_vorbis(exe):
    try:
        out = subprocess.run([exe, "-hide_banner", "-encoders"], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return False
    return out.returncode == 0 and "libvorbis" in out.stdout


def find_ffmpeg(explicit):
    if explicit:
        return explicit if has_vorbis(explicit) else None
    candidates = [os.environ.get("FFMPEG"), shutil.which("ffmpeg"), "/opt/homebrew/bin/ffmpeg", "/usr/local/bin/ffmpeg"]
    try:
        import imageio_ffmpeg
        candidates.append(imageio_ffmpeg.get_ffmpeg_exe())
    except (ImportError, RuntimeError):
        pass
    return next((c for c in candidates if c and has_vorbis(c)), None)


def fetch_ffmpeg(into):
    """Unpack the imageio-ffmpeg wheel (a static ffmpeg) into a temporary directory. Nothing is installed."""
    print("Fetching a temporary ffmpeg (about 21 MB) from PyPI...", flush=True)
    done = subprocess.run(
        [sys.executable, "-m", "pip", "install", "--quiet", "--disable-pip-version-check", "--no-deps",
         "--only-binary", ":all:", "--target", into, "imageio-ffmpeg"], capture_output=True, text=True)
    if done.returncode != 0:
        print(done.stderr.strip(), file=sys.stderr)
        return None
    for exe in Path(into).glob("imageio_ffmpeg/binaries/ffmpeg*"):
        exe.chmod(0o755)
        if has_vorbis(str(exe)):
            return str(exe)
    return None


def wav_seconds(path):
    with wave.open(str(path), "rb") as w:
        return w.getnframes() / w.getframerate()


def ogg_info(path):
    """(sample rate, channels, seconds), read from the Vorbis header and the last Ogg page."""
    data = path.read_bytes()
    head = data.find(b"\x01vorbis")
    last = data.rfind(b"OggS")
    if data[:4] != b"OggS" or head < 0 or last <= 0:
        raise ValueError("not an Ogg Vorbis file")
    channels = data[head + 11]
    rate = int.from_bytes(data[head + 12:head + 16], "little")
    frames = int.from_bytes(data[last + 6:last + 14], "little")
    return rate, channels, frames / rate


def check(wav, ogg):
    rate, channels, seconds = ogg_info(ogg)
    if (rate, channels) != (SAMPLE_RATE, 1):
        raise ValueError(f"expected mono {SAMPLE_RATE} Hz, got {channels} ch {rate} Hz")
    if abs(seconds - wav_seconds(wav)) > MAX_DRIFT_S:
        raise ValueError(f"lasts {seconds:.2f} s, the WAV lasts {wav_seconds(wav):.2f} s")


def encode(ffmpeg, wav, ogg):
    """Encode next to the target and swap it in only once it checks out, so a failure never leaves a broken .ogg."""
    tmp = ogg.with_name(f".{ogg.stem}.tmp")
    try:
        done = subprocess.run(
            [ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y", "-i", str(wav), "-map_metadata", "-1",
             "-vn", "-ac", "1", "-ar", str(SAMPLE_RATE), "-c:a", "libvorbis", "-q:a", QUALITY,
             "-fflags", "+bitexact", "-flags:a", "+bitexact", "-f", "ogg", str(tmp)],   # Same input, same bytes
            capture_output=True, text=True)
        if done.returncode != 0:
            raise ValueError(done.stderr.strip() or f"ffmpeg exited with {done.returncode}")
        check(wav, tmp)
        tmp.replace(ogg)
    finally:
        tmp.unlink(missing_ok=True)


def up_to_date(wav, ogg):
    if not ogg.exists() or ogg.stat().st_mtime < wav.stat().st_mtime:
        return False
    try:
        check(wav, ogg)
    except (ValueError, IndexError, ZeroDivisionError):
        return False
    return True


def main():
    ap = argparse.ArgumentParser(description="Compress godot_sim/audio/boec/*.wav to Ogg Vorbis. The WAVs are kept.")
    ap.add_argument("--force", action="store_true", help="encode files that are already up to date")
    ap.add_argument("--ffmpeg", help="ffmpeg executable to use")
    ap.add_argument("--fetch-ffmpeg", action="store_true", help="download a temporary ffmpeg from PyPI if none is found")
    args = ap.parse_args()

    wavs = sorted(BOEC_DIR.glob("*.wav"))
    if not wavs:
        print(f"No WAVs in {BOEC_DIR}. Create them first: python3 scripts/generate_boec_radio_audio.py")
        return 0

    todo = [w for w in wavs if args.force or not up_to_date(w, w.with_suffix(".ogg"))]
    failed = []
    with tempfile.TemporaryDirectory(prefix="s9_ffmpeg_") as tmp:
        if todo:
            ffmpeg = find_ffmpeg(args.ffmpeg)
            if ffmpeg is None and args.fetch_ffmpeg and not args.ffmpeg:
                ffmpeg = fetch_ffmpeg(tmp)
            if ffmpeg is None:
                print(f"{len(todo)} of {len(wavs)} WAVs need encoding, but no ffmpeg with libvorbis was found.\n"
                      "Run again with --fetch-ffmpeg, or: brew install ffmpeg\n"
                      "Nothing was changed. The game keeps playing the WAVs.")
                return 0
            for wav in todo:
                try:
                    encode(ffmpeg, wav, wav.with_suffix(".ogg"))
                except (ValueError, IndexError, ZeroDivisionError, OSError, wave.Error) as e:
                    failed.append(wav.name)
                    print(f"FAILED {wav.name}: {e}", file=sys.stderr)

    wav_total = ogg_total = 0
    for wav in wavs:
        ogg = wav.with_suffix(".ogg")
        if wav.name in failed or not ogg.exists():
            continue
        before, after = wav.stat().st_size, ogg.stat().st_size
        wav_total += before
        ogg_total += after
        print(f"{wav.stem:<24}{before / 1000:>8.1f} KB -> {after / 1000:>6.1f} KB  {'encoded' if wav in todo else 'up to date'}")
    if wav_total:
        print(f"Total: {wav_total / MB:.3f} MB -> {ogg_total / MB:.3f} MB, "
              f"{(wav_total - ogg_total) / MB:.3f} MB saved ({100 * (1 - ogg_total / wav_total):.1f}%)")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
