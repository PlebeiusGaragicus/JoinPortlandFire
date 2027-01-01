#!/usr/bin/env python3
"""Cut seamless Engine 9 diesel loops out of real CC0 microphone recordings.

Input  (CC0 1.0, Internet Archive item GOLD_TAPE_40_Motors), in aaa_assets/audio_cc0/:
    diesel_engine.wav, fire_engine_pump.wav, low_engine_roar.wav
Output (16-bit mono 44.1 kHz), in godot_sim/audio/:
    engine9_diesel_idle.wav   steady idle section of diesel_engine.wav
    engine9_diesel_load.wav   fire_engine_pump.wav at power + diesel_engine.wav sped up to working revs
    custom/README.txt         how to drop in recordings of the real Engine 9

Run:  python3 scripts/prepare_real_diesel_audio.py

Needs numpy. If this python3 has none, the script re-runs itself with the Python bundled in Blender,
which the rest of this pipeline already requires. Exits 1 if a loop fails its own quality checks.
"""
import glob
import os
import subprocess
import sys
import wave

try:
    import numpy as np
except ImportError:
    if os.environ.get("S9_AUDIO_REEXEC"):
        sys.exit("numpy is not available, even in Blender's Python.")
    for _py in sorted(glob.glob("/Applications/Blender*.app/Contents/Resources/*/python/bin/python3.*"), reverse=True):
        if subprocess.run([_py, "-I", "-c", "import numpy"], capture_output=True).returncode == 0:
            print(f"numpy not found in {sys.executable}; using {_py}", flush=True)
            os.environ["S9_AUDIO_REEXEC"] = "1"
            os.execv(_py, [_py, "-I", os.path.abspath(__file__)])
    sys.exit("numpy is required: install it for this python3, or install Blender in /Applications.")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_DIR = os.path.join(ROOT, "aaa_assets", "audio_cc0")
OUT_DIR = os.path.join(ROOT, "godot_sim", "audio")
CUSTOM_DIR = os.path.join(OUT_DIR, "custom")
OUT_SR = 44100
XFADE_S = 0.35
BANDS = [(15, 60), (60, 150), (150, 400), (400, 1000), (1000, 3000), (3000, 8000), (8000, 24000)]


def db(v):
    return 20.0 * np.log10(np.maximum(v, 1e-9))


def rms(x):
    return float(np.sqrt(np.mean(np.square(x))))


# ---------------------------------------------------------------- WAV I/O and inspection

def read_wav(path):
    """Any 16/24/32-bit PCM WAV -> (mono float64 in -1..1, sample rate, channels, bits)."""
    with wave.open(path, "rb") as w:
        ch, width, sr = w.getnchannels(), w.getsampwidth(), w.getframerate()
        raw = np.frombuffer(w.readframes(w.getnframes()), np.uint8)
    if width not in (2, 3, 4):
        sys.exit(f"{path}: unsupported sample width {width * 8} bits")
    raw = raw[: len(raw) // (width * ch) * (width * ch)].reshape(-1, width)
    padded = np.zeros((len(raw), 4), np.uint8)
    padded[:, 4 - width:] = raw                       # left-justify in an int32: keeps the sign
    x = padded.view("<i4")[:, 0].astype(np.float64) / 2.0 ** 31
    return x.reshape(-1, ch).mean(axis=1), sr, ch, width * 8


def write_wav16(path, x, sr):
    pcm = np.round(np.clip(x, -1.0, 1.0) * 32767.0).astype("<i2")
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.tobytes())


def band_percent(x, sr):
    p = np.abs(np.fft.rfft(x * np.hanning(len(x)))) ** 2
    f = np.fft.rfftfreq(len(x), 1.0 / sr)
    total = p[f >= 15].sum()
    return [100.0 * p[(f >= a) & (f < b)].sum() / total for a, b in BANDS]


def firing_rate(x, sr, lo=15.0, hi=60.0):
    """Strongest repetition rate in lo..hi Hz by autocorrelation -> (Hz, strength 0..1)."""
    n = 2 * len(x)
    f = np.fft.rfftfreq(n, 1.0 / sr)
    spec = np.fft.rfft(x * np.hanning(len(x)), n)
    spec[(f < 25) | (f > 1200)] = 0
    ac = np.fft.irfft(np.abs(spec) ** 2)
    a, b = int(sr / hi), int(sr / lo)
    k = a + int(np.argmax(ac[a:b]))
    return sr / k, ac[k] / ac[0]


def inspect(name, x, sr, ch, bits):
    print(f"\n{name}: {sr} Hz, {ch} ch, {bits}-bit, {len(x) / sr:.2f} s, "
          f"peak {db(np.abs(x).max()):.1f} dBFS, RMS {db(rms(x)):.1f} dBFS")
    step = 2 * sr
    env = [f"{db(rms(x[i:i + step])):.0f}" for i in range(0, len(x) - step + 1, step)]
    print("  RMS envelope, dBFS per 2 s: " + " ".join(env))
    labels = [f"{a}-{b}" for a, b in BANDS]
    print("  spectrum: " + ", ".join(f"{l} Hz {p:.1f}%" for l, p in zip(labels, band_percent(x, sr))))


# ---------------------------------------------------------------- seamless looping

def lowpass_decimate(x, sr, factor):
    n = len(x) // factor * factor
    spec = np.fft.rfft(x[:n])
    spec = spec[: n // factor // 2 + 1]
    return np.fft.irfft(spec, n // factor) / factor, sr / factor


def find_loop(x, sr, t0, t1, len_min, len_max):
    """Search t0..t1 for the steadiest stretch whose two ends match each other in waveform.

    Returns (start, length, correlation): x[start-XF:start] resembles x[start+length-XF:start+length].
    """
    dec = 16
    lo, lsr = lowpass_decimate(x, sr, dec)
    xf = int(XFADE_S * lsr)
    a, b = int(len_min * lsr), int(len_max * lsr)
    hop = int(0.25 * lsr)
    loud_ref = db(rms(lo[int(t0 * lsr):int(t1 * lsr)]))
    best = None
    for s in range(int(t0 * lsr) + xf, int(t1 * lsr) - a, int(0.05 * lsr)):
        last = min(b, int(t1 * lsr) - s)
        if last <= a:
            break
        tail = lo[s - xf:s]
        zone = lo[s + a - xf:s + last]
        cum = np.concatenate([[0.0], np.cumsum(zone ** 2)])
        energy = cum[xf:] - cum[:-xf]
        ncc = np.correlate(zone, tail, "valid") / np.sqrt(energy * np.sum(tail ** 2) + 1e-20)
        k = int(np.argmax(ncc))
        length = a + k
        levels = np.array([db(rms(lo[i:i + hop])) for i in range(s, s + length - hop + 1, hop)])
        score = ncc[k] - 0.12 * levels.std() + 0.04 * (levels.mean() - loud_ref)
        if best is None or score > best[0]:
            best = (score, s * dec, length * dec)
    _, s, length = best
    # Refine the length to a single sample at full rate
    xf = int(XFADE_S * sr)
    tail = x[s - xf:s]

    def corr(n):
        head = x[s + n - xf:s + n]
        return float(np.dot(tail, head) / np.sqrt(np.dot(tail, tail) * np.dot(head, head)))

    top = min(length + 2 * dec, len(x) - s)
    length = max(range(length - 2 * dec, top + 1), key=corr)
    return s, length, corr(length)


def cut_loop(x, sr, s, length, rho):
    """Overlap-add the audio before the loop into its end. Constant power for the measured correlation."""
    xf = int(XFADE_S * sr)
    y = x[s:s + length].copy()
    t = (np.arange(xf) + 0.5) / xf * np.pi / 2
    fade_out, fade_in = np.cos(t), np.sin(t)
    norm = np.sqrt(1.0 + 2.0 * fade_out * fade_in * max(rho, 0.0))
    y[-xf:] = (y[-xf:] * fade_out + x[s - xf:s] * fade_in) / norm
    return y


# Everything below treats the loop as periodic, so no step can reintroduce a seam.

def circular_resample(y, n):
    spec = np.fft.rfft(y)
    out = np.zeros(n // 2 + 1, complex)
    m = min(len(spec), len(out))
    out[:m] = spec[:m]
    return np.fft.irfft(out, n) * (n / len(y))


def circular_eq(y, sr, gain_db):
    f = np.fft.rfftfreq(len(y), 1.0 / sr)
    f[0] = 1e-3
    return np.fft.irfft(np.fft.rfft(y) * 10.0 ** (gain_db(f) / 20.0), len(y))


def circular_level(y, sr, amount, max_db=4.0, width_s=0.30):
    """Even out slow loudness drift that would be heard as a pulse on every repeat."""
    f = np.fft.rfftfreq(len(y), 1.0 / sr)
    smooth = np.exp(-2.0 * (np.pi * f * width_s) ** 2)
    env = np.sqrt(np.maximum(np.fft.irfft(np.fft.rfft(y ** 2) * smooth, len(y)), 1e-12))
    g = np.clip(amount * (db(rms(y)) - db(env)), -max_db, max_db)
    return y * 10.0 ** (g / 20.0)


def highpass(f, fc, order=4):
    return -10.0 * np.log10(1.0 + (fc / f) ** (2 * order))


def lowpass(f, fc, order=2):
    return -10.0 * np.log10(1.0 + (f / fc) ** (2 * order))


def bell(f, fc, gain, octaves):
    return gain * np.exp(-0.5 * (np.log2(f / fc) / octaves) ** 2)


def finish(y, target_rms_db, ceiling_db=-1.5):
    """Set loudness, round off peaks above the ceiling, start on a rising zero crossing."""
    y = y - y.mean()
    ceil = 10.0 ** (ceiling_db / 20.0)
    knee = 0.7 * ceil
    for _ in range(4):
        y = y * 10.0 ** (target_rms_db / 20.0) / rms(y)
        mag = np.abs(y)
        y = np.where(mag > knee, np.sign(y) * (knee + (ceil - knee) * np.tanh((mag - knee) / (ceil - knee))), y)
    rising = np.flatnonzero((np.roll(y, 1) < 0) & (y >= 0))
    dist = np.minimum(rising, len(y) - rising)
    return np.roll(y, -int(rising[np.argmin(dist)]))


# ---------------------------------------------------------------- the two Engine 9 loops

def make_idle(diesel, sr):
    s, n, rho = find_loop(diesel, sr, 8.0, 50.0, 4.0, 6.0)
    print(f"  diesel_engine.wav {s / sr:.3f} s + {n / sr:.3f} s, end match {rho:.3f}")
    y = circular_resample(cut_loop(diesel, sr, s, n, rho), round(n * OUT_SR / sr))
    y = circular_level(y, OUT_SR, 0.7)
    y = circular_eq(y, OUT_SR, lambda f: (
        highpass(f, 26) + bell(f, 48, 6.0, 0.7)      # sub-bass body
        + bell(f, 1100, 2.5, 0.8)                    # a little clatter, so it survives small speakers
        + lowpass(f, 3800)))                         # tape hiss
    return finish(y, -18.0)


def make_load(pump, diesel, sr):
    s, n, rho = find_loop(pump, sr, 18.0, 90.0, 4.0, 6.0)
    print(f"  fire_engine_pump.wav {s / sr:.3f} s + {n / sr:.3f} s, end match {rho:.3f}")
    m = round(n * OUT_SR / sr)
    roar = circular_level(circular_resample(cut_loop(pump, sr, s, n, rho), m), OUT_SR, 0.7)

    # The diesel layer adds firing pulses. Squeezing a longer loop into the same time raises its revs.
    length = n / sr
    s, n, rho = find_loop(diesel, sr, 20.0, 50.0, length * 1.35, length * 1.70)
    speed = n / sr / length
    print(f"  diesel_engine.wav {s / sr:.3f} s + {n / sr:.3f} s, end match {rho:.3f}, sped up x{speed:.3f}")
    pulse = circular_level(circular_resample(cut_loop(diesel, sr, s, n, rho), m), OUT_SR, 0.7)

    y = roar / rms(roar) + 0.75 * pulse / rms(pulse)
    y = np.tanh(0.55 * y / rms(y))                   # gentle saturation: exhaust under load
    y = circular_eq(y, OUT_SR, lambda f: (
        highpass(f, 28) + bell(f, 62, 4.0, 0.8) + lowpass(f, 4200)))
    return finish(y, -15.0)


# ---------------------------------------------------------------- checks on the written files

def check_loop(path):
    x, sr, ch, bits = read_wav(path)
    wrapped = np.concatenate([x, x[:1]])
    steps = np.abs(np.diff(wrapped))
    step_ratio = steps[-1] / np.percentile(steps, 99)
    # A click is a burst of high frequency: compare the 10 ms around the wrap with the rest of the loop
    f = np.fft.rfftfreq(len(x), 1.0 / sr)
    hf = np.fft.irfft(np.where(f > 1500, np.fft.rfft(x), 0), len(x))
    w = int(0.010 * sr)
    hf = np.roll(hf, w // 2)
    blocks = np.sqrt(np.mean(hf[: len(hf) // w * w].reshape(-1, w) ** 2, axis=1))
    wrap_pct = 100.0 * np.mean(blocks[1:] < blocks[0])
    click_db = db(blocks[0]) - db(np.median(blocks[1:]))
    hop = sr // 4
    tiled = np.concatenate([x, x])
    env = np.array([db(rms(tiled[i:i + hop])) for i in range(0, len(x), hop)])
    rate, strength = firing_rate(x, sr)
    print(f"\n{os.path.relpath(path, ROOT)}")
    print(f"  {bits}-bit, {ch} ch, {sr} Hz, {len(x)} samples, {len(x) / sr:.3f} s, {os.path.getsize(path)} bytes")
    print(f"  RMS {db(rms(x)):.2f} dBFS, peak {db(np.abs(x).max()):.2f} dBFS, DC {x.mean():+.5f}, "
          f"level spread {env.max() - env.min():.2f} dB over 250 ms windows")
    print(f"  strongest repetition {rate:.2f} Hz (strength {strength:.2f})")
    print("  spectrum: " + ", ".join(f"{a}-{b} Hz {p:.1f}%" for (a, b), p in zip(BANDS, band_percent(x, sr))))
    print(f"  wrap: last {x[-1]:+.5f} -> first {x[0]:+.5f}, step {step_ratio:.2f}x the 99th-percentile step, "
          f"HF at wrap {click_db:+.1f} dB vs median (louder than {wrap_pct:.0f}% of the loop)")
    problems = []
    if not 4.0 <= len(x) / sr <= 6.01:
        problems.append("length outside 4-6 s")
    if np.abs(x).max() > 0.99:
        problems.append("clipping")
    if step_ratio > 1.0 or click_db > 6.0:
        problems.append("possible click at the wrap")
    if env.max() - env.min() > 4.0:
        problems.append("uneven level")
    print("  PASS" if not problems else "  FAIL: " + ", ".join(problems))
    return not problems


README = """\
ENGINE 9 - DROP-IN RECORDINGS
=============================

Put your own recordings in this folder with exactly these names, then restart the simulator.
No code changes. Each file is optional and works on its own.

  engine9_idle.wav   Replaces the idle loop.       Engine warm, parked, steady idle.
  engine9_load.wav   Replaces the under-load loop. Engine working: high idle, pumping, or a steady pull.
  siren_wail.wav     Replaces the siren in WAIL mode only. YELP, PHASER and the air horn stay synthesized.

Delete a file (and its .import file, if Godot made one) to go back to the built-in sound.


FILE FORMAT
  Uncompressed PCM WAV, 16 or 24-bit, mono or stereo, 44.1 or 48 kHz.
  Phones usually save .m4a. Renaming it to .wav will not work. Convert it on a Mac in Terminal:

      afconvert -f WAVE -d LEI16@44100 -c 1 "My Recording.m4a" engine9_idle.wav


RECORDING
  - 10 to 30 seconds at ONE steady engine speed. The simulator does the revving by changing pitch.
  - Trim off handling noise, talking, and any engine start or stop at either end.
  - Turn off noise reduction if the app has it. It treats a diesel as noise.
  - Hold the phone 6 to 10 ft away, out of the wind and the exhaust stream. Lower the
    recording level if the meter hits red.
  - For the siren, record whole wail cycles, start to end. Protect your hearing.
  - Record from a safe position with the crew's OK. Never while you are driving.

  You do not need to make a perfect loop: the simulator crossfades the end into the start
  and matches the volume of the engine recordings to the built-in ones.


PITCH
  The idle recording plays at its natural pitch at about 1030 RPM on the simulator's tachometer
  and lower at idle (0.88x at 680 RPM, up to 1.38x at 2150 RPM). The load recording runs from
  0.78x to 1.55x and is natural at about 1100 RPM. To change this, edit IDLE_PITCH and LOAD_PITCH
  at the top of godot_sim/scripts/audio_manager.gd.


BUILT-IN SOUNDS
  ../engine9_diesel_idle.wav and ../engine9_diesel_load.wav are cut from real CC0 1.0
  recordings (Internet Archive, GOLD_TAPE_40_Motors) by scripts/prepare_real_diesel_audio.py.
  They are real engines, but not Engine 9.
"""


def main():
    sources = {}
    for name in ("diesel_engine.wav", "fire_engine_pump.wav", "low_engine_roar.wav"):
        path = os.path.join(SRC_DIR, name)
        if not os.path.isfile(path):
            sys.exit(f"Missing source recording: {path}")
        x, sr, ch, bits = read_wav(path)
        inspect(name, x, sr, ch, bits)
        sources[name] = (x - x.mean(), sr)
    # low_engine_roar.wav never holds one engine speed, so a loop of it would audibly repeat its sweep.
    print("  (inspected only: its revs never settle long enough to loop)")

    diesel, sr = sources["diesel_engine.wav"]
    pump, pump_sr = sources["fire_engine_pump.wav"]
    if sr != pump_sr:
        sys.exit("The source recordings must share one sample rate.")
    os.makedirs(CUSTOM_DIR, exist_ok=True)
    idle_path = os.path.join(OUT_DIR, "engine9_diesel_idle.wav")
    load_path = os.path.join(OUT_DIR, "engine9_diesel_load.wav")
    print("\nIdle loop:")
    write_wav16(idle_path, make_idle(diesel, sr), OUT_SR)
    print("Load loop:")
    write_wav16(load_path, make_load(pump, diesel, sr), OUT_SR)
    with open(os.path.join(CUSTOM_DIR, "README.txt"), "w", encoding="utf-8") as fh:
        fh.write(README)

    ok = [check_loop(p) for p in (idle_path, load_path)]
    return 0 if all(ok) else 1


if __name__ == "__main__":
    sys.exit(main())
