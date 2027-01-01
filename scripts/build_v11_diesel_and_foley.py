#!/usr/bin/env python3
"""Build the V11 Engine 9 diesel loops from real CC0 truck recordings.

Why: the earlier loops were real microphone recordings but the wrong engines. The idle fired at 22 Hz
(an inline-6 at 680 RPM fires at 34 Hz) and the "load" loop was pump roar with no firing beat, so the
simulator could only slide the pitch of a texture, never rev an engine.

Sources (CC0 1.0, USC Cinema / Sunset Editorial collection, archive.org item GOLD_TAPE_14_Trucks):
    G14-08-Diesel Truck.wav        four-stroke inline-6: idles near 800 RPM, then pulls at about 1740 RPM
    G14-07-Low Rumbling Truck.wav  50 s of very steady 70 Hz exhaust rumble
Output (16-bit mono 44.1 kHz), in godot_sim/audio/:
    engine9_diesel_idle.wav   exactly  680 RPM (34 Hz firing)
    engine9_diesel_load.wav   exactly 1700 RPM (85 Hz firing)

audio_manager.gd plays each at pitch = rpm / recorded rpm, so the firing rate is right at every rev.
If you change IDLE_RPM or LOAD_RPM here, change IDLE_LOOP_RPM / LOAD_LOOP_RPM there.
The firefighter and fireground foley is baked in audio_manager.gd itself and needs no files.

Each recording is time-warped to a constant crank speed, cut to whole engine cycles, and layered with a
quiet synthesized cylinder thump, because the tapes were rolled off below about 70 Hz.

Run:  python3 scripts/build_v11_diesel_and_foley.py [--src DIR] [--out DIR]
DIR caches the downloads (about 19 MB); the default is station9_cc0_trucks in the temp folder.
Running scripts/prepare_real_diesel_audio.py afterwards would put the old loops back.
"""
import argparse
import glob
import hashlib
import os
import subprocess
import sys
import tempfile
import urllib.parse
import wave

try:
    import numpy as np
except ImportError:
    if os.environ.get("S9_AUDIO_REEXEC"):
        sys.exit("numpy is not available, even in Blender's Python.")
    for _py in sorted(glob.glob("/Applications/Blender*.app/Contents/Resources/*/python/bin/python3.*"), reverse=True):
        if subprocess.run([_py, "-I", "-c", "import numpy"], capture_output=True).returncode == 0:
            os.environ["S9_AUDIO_REEXEC"] = "1"
            os.execv(_py, [_py, "-I", os.path.abspath(__file__)] + sys.argv[1:])
    sys.exit("numpy is required: install it for this python3, or install Blender in /Applications.")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE_URL = "https://archive.org/download/GOLD_TAPE_14_Trucks/"
SOURCES = {
    "G14-08-Diesel Truck.wav": "a3696a987abbe62c2e82f663f51ec58d3340c77b24d2921b6431ab554dd4899a",
    "G14-07-Low Rumbling Truck.wav": "976714f73fd70b0fc9c36146e0e9b0019ca09b69abb6ca6e9f6e7265b4f9ab57",
}
SR = 44100
XFADE_S = 0.30
IDLE_RPM = 680.0
LOAD_RPM = 1700.0
BANDS = [(15, 40), (40, 80), (80, 150), (150, 300), (300, 600), (600, 1200), (1200, 3000), (3000, 8000), (8000, 20000)]


def db(v):
    return 20.0 * np.log10(np.maximum(v, 1e-9))


def rms(x):
    return float(np.sqrt(np.mean(np.square(x))))


def fetch(src_dir):
    os.makedirs(src_dir, exist_ok=True)
    for name, want in SOURCES.items():
        path = os.path.join(src_dir, name)
        if not os.path.isfile(path):
            print(f"downloading {name}")
            # curl, because Blender's Python does not see the certificates in the macOS keychain
            subprocess.run(["curl", "-fL", "--silent", "--show-error", "-o", path + ".part",
                            BASE_URL + urllib.parse.quote(name)], check=True)
            os.replace(path + ".part", path)
        with open(path, "rb") as fh:
            got = hashlib.sha256(fh.read()).hexdigest()
        if got != want:
            sys.exit(f"{path}: checksum mismatch, delete it and run again")


def read_wav(path):
    with wave.open(path, "rb") as w:
        ch, width, sr = w.getnchannels(), w.getsampwidth(), w.getframerate()
        raw = np.frombuffer(w.readframes(w.getnframes()), np.uint8).reshape(-1, width)
    padded = np.zeros((len(raw), 4), np.uint8)
    padded[:, 4 - width:] = raw
    return padded.view("<i4")[:, 0].reshape(-1, ch).mean(axis=1) / 2.0 ** 31, sr


def write_wav16(path, x):
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(np.round(np.clip(x, -1.0, 1.0) * 32767.0).astype("<i2").tobytes())


# ------------------------------------------------ lock a recording to one engine speed

def track_rate(x, sr, guess, tol, win=0.35, hop=0.05):
    """Repetition rate over time, from the summed strength of its first 8 harmonics."""
    n = int(win * sr)
    nfft = 8 * n
    bins = np.arange(nfft // 2 + 1) * sr / nfft
    times, rates = [], []
    for i in range(0, len(x) - n, int(hop * sr)):
        mag = np.sqrt(np.abs(np.fft.rfft(x[i:i + n] * np.hanning(n), nfft)))
        cand = np.linspace(guess * (1 - tol), guess * (1 + tol), 161)
        score = sum(np.interp(cand * h, bins, mag) for h in range(1, 9))
        best = cand[int(np.argmax(score))]
        times.append((i + n / 2) / sr)
        rates.append(best)
        guess += 0.5 * (best - guess)
    k = np.hanning(7)[1:-1]
    return np.array(times), np.convolve(np.pad(rates, 2, "edge"), k / k.sum(), "valid")


def lock_speed(x, sr, t0, t1, guess, target_hz, tol=0.08):
    """Resample x[t0:t1] so its repetition rate is target_hz throughout."""
    x = x[int(t0 * sr):int(t1 * sr)]
    x = x - x.mean()
    times, rates = track_rate(x, sr, guess, tol)
    t = np.arange(len(x)) / sr
    f = np.interp(t, times, rates)
    phase = np.concatenate([[0.0], np.cumsum(f[:-1]) / sr])
    out_t = np.interp(np.arange(int(phase[-1] / target_hz * SR)) * target_hz / SR, phase, t) * sr
    # Band-limited interpolation: oversample 4x by FFT, then read it linearly
    spec = np.fft.rfft(x)
    up = np.fft.irfft(np.concatenate([spec, np.zeros(len(x) * 2 - len(spec) + 1)]), 4 * len(x)) * 4
    y = np.interp(out_t * 4, np.arange(len(up)), up)
    print(f"  {t0:.1f}-{t1:.1f} s: {rates.min():.1f}-{rates.max():.1f} Hz locked to {target_hz:.0f} Hz")
    return y


def cut_cycles(y, n):
    """Steadiest n samples (whole engine cycles) whose start continues from its end, crossfaded shut."""
    xf = int(XFADE_S * SR)
    best = None
    env = np.convolve(y ** 2, np.ones(SR // 4) / (SR // 4), "same")
    for s in range(xf, len(y) - n, 64):
        a, b = y[s - xf:s], y[s + n - xf:s + n]
        rho = float(a @ b / np.sqrt((a @ a) * (b @ b)))
        score = rho - 0.10 * db(np.sqrt(env[s:s + n:2000])).std()
        if best is None or score > best[0]:
            best = (score, s, rho)
    _, s, rho = best
    out = y[s:s + n].copy()
    t = (np.arange(xf) + 0.5) / xf * np.pi / 2
    norm = np.sqrt(1.0 + 2.0 * np.cos(t) * np.sin(t) * max(rho, 0.0))
    out[-xf:] = (out[-xf:] * np.cos(t) + y[s - xf:s] * np.sin(t)) / norm
    print(f"  {n / SR:.3f} s loop, end match {rho:.2f}")
    return out / rms(out)


# ------------------------------------------------ everything below treats the loop as periodic

def eq(y, gain_db):
    f = np.fft.rfftfreq(len(y), 1.0 / SR)
    f[0] = 1e-3
    return np.fft.irfft(np.fft.rfft(y) * 10.0 ** (gain_db(f) / 20.0), len(y))


def hp(f, fc, order=2):
    return -10.0 * np.log10(1.0 + (fc / f) ** (2 * order))


def lp(f, fc, order=2):
    return -10.0 * np.log10(1.0 + (f / fc) ** (2 * order))


def bell(f, fc, gain, octaves):
    return gain * np.exp(-0.5 * (np.log2(f / fc) / octaves) ** 2)


def level(y, width_s=0.25, max_db=4.0):
    f = np.fft.rfftfreq(len(y), 1.0 / SR)
    smooth = np.exp(-2.0 * (np.pi * f * width_s) ** 2)
    env = np.sqrt(np.maximum(np.fft.irfft(np.fft.rfft(y ** 2) * smooth, len(y)), 1e-12))
    return y * 10.0 ** (np.clip(db(rms(y)) - db(env), -max_db, max_db) / 20.0)


def cylinder_thump(n, firing_hz, modes, seed, uneven=1.0):
    """One damped low-frequency knock per firing. Six slightly unequal cylinders give the lope."""
    rng = np.random.default_rng(seed)
    gain = 1.0 + uneven * np.array([0.04, -0.10, -0.01, 0.14, -0.14, 0.06])
    late = np.array([0.0, 0.018, -0.012, 0.008, -0.020, 0.010]) / firing_hz
    hits = np.zeros(n)
    for k in range(round(n / SR * firing_hz)):
        at = (k / firing_hz + late[k % 6] + rng.normal(0, 0.004) / firing_hz) * SR
        i = int(np.floor(at))
        v = gain[k % 6] * (1.0 + rng.normal(0, 0.05))
        hits[i % n] += v * (1 - (at - i))
        hits[(i + 1) % n] += v * (at - i)
    t = np.arange(n) / SR
    ring = sum(a * np.sin(2 * np.pi * f * t) * np.exp(-t / tau) for f, a, tau in modes)
    y = np.fft.irfft(np.fft.rfft(hits) * np.fft.rfft(ring), n)
    y -= y.mean()
    return y / rms(y)


def finish(y, target_rms_db, ceiling_db=-1.5):
    ceil = 10.0 ** (ceiling_db / 20.0)
    knee = 0.7 * ceil
    y = y - y.mean()
    for _ in range(4):
        y = y * 10.0 ** (target_rms_db / 20.0) / rms(y)
        m = np.abs(y)
        y = np.where(m > knee, np.sign(y) * (knee + (ceil - knee) * np.tanh((m - knee) / (ceil - knee))), y)
    rising = np.flatnonzero((np.roll(y, 1) < 0) & (y >= 0))
    return np.roll(y, -int(rising[np.argmin(np.minimum(rising, len(y) - rising))]))


def make_idle(truck, rumble, sr):
    fire = IDLE_RPM / 20.0
    n = round(SR * 180 / fire)                       # 30 engine cycles
    print("Idle:")
    clatter = level(cut_cycles(lock_speed(truck, sr, 20.7, 28.4, 42.6, fire), n))
    body = cut_cycles(lock_speed(rumble, sr, 28.0, 38.0, 70.0, 2 * fire, 0.05), n)
    thump = cylinder_thump(n, fire, [(52, 1.0, 0.022), (96, 0.55, 0.012), (34, 0.25, 0.030)], 9)
    y = (1.00 * eq(clatter, lambda f: hp(f, 60) + bell(f, 160, 2.0, 0.8) + lp(f, 2600, 1) + lp(f, 7000))
         + 0.80 * eq(body, lambda f: hp(f, 30) + lp(f, 320))
         + 0.55 * thump)
    return finish(y, -18.0)


def make_load(truck, rumble, sr):
    fire = LOAD_RPM / 20.0
    n = round(SR * 300 / fire)                       # 50 engine cycles
    print("Load:")
    pull = level(cut_cycles(lock_speed(truck, sr, 1.7, 6.1, 87.5, fire, 0.05), n))
    body = cut_cycles(lock_speed(rumble, sr, 8.0, 20.0, 70.0, fire, 0.05), n)
    thump = cylinder_thump(n, fire, [(78, 1.0, 0.011), (150, 0.6, 0.007), (48, 0.9, 0.018)], 13, uneven=2.2)
    y = (1.00 * eq(pull, lambda f: hp(f, 60) + bell(f, 170, 2.0, 0.8) + lp(f, 3200, 1) + lp(f, 8000))
         + 0.50 * eq(body, lambda f: hp(f, 30) + lp(f, 400))
         + 0.75 * thump)
    y = np.tanh(0.75 * y / rms(y))                   # exhaust rasp of an engine working hard
    return finish(eq(y, lambda f: hp(f, 24) + lp(f, 7500)), -15.0)


# ------------------------------------------------ measure the written files

def check(path, rpm):
    x, sr = read_wav(path)
    fire = rpm / 20.0
    p = np.abs(np.fft.rfft(x)) ** 2
    f = np.fft.rfftfreq(len(x), 1.0 / sr)
    bands = [10 * np.log10(p[(f >= a) & (f < b)].sum() / p[f > 15].sum()) for a, b in BANDS]
    # Share of 20-400 Hz energy that sits on firing harmonics, and strength of repetition per firing
    low = (f > 20) & (f < 400)
    near = np.abs(f / fire - np.round(f / fire)) * fire < 1.0
    ac = np.fft.irfft(np.where(f < 1500, p, 0))
    k = round(sr / fire)
    beat = ac[k - 8:k + 9].max() / ac[0]
    steps = np.abs(np.diff(np.concatenate([x, x[:1]])))
    seam = steps[-1] / np.percentile(steps, 99)
    env = [db(rms(x[i:i + sr // 4])) for i in range(0, len(x) - sr // 4, sr // 4)]
    peak = db(np.abs(x).max())
    print(f"{os.path.basename(path)}: {len(x) / sr:.3f} s, RMS {db(rms(x)):.1f}, peak {peak:.1f} dBFS, "
          f"firing {fire:.0f} Hz beat {beat:.2f}, on-harmonic {100 * p[low & near].sum() / p[low].sum():.0f}%, "
          f"seam step {seam:.2f}, level spread {np.ptp(env):.1f} dB")
    print("  dB by band: " + "  ".join(f"{a}-{b}: {v:.1f}" for (a, b), v in zip(BANDS, bands)))
    ok = peak < -1.0 and seam < 1.0 and beat > 0.35 and np.ptp(env) < 3.0
    if not ok:
        print("  FAILED quality check")
    return ok


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default=os.path.join(tempfile.gettempdir(), "station9_cc0_trucks"))
    ap.add_argument("--out", default=os.path.join(ROOT, "godot_sim", "audio"))
    a = ap.parse_args()
    fetch(a.src)
    truck, sr = read_wav(os.path.join(a.src, "G14-08-Diesel Truck.wav"))
    rumble, sr2 = read_wav(os.path.join(a.src, "G14-07-Low Rumbling Truck.wav"))
    assert sr == sr2
    idle = os.path.join(a.out, "engine9_diesel_idle.wav")
    load = os.path.join(a.out, "engine9_diesel_load.wav")
    write_wav16(idle, make_idle(truck, rumble, sr))
    write_wav16(load, make_load(truck, rumble, sr))
    return 0 if all([check(idle, IDLE_RPM), check(load, LOAD_RPM)]) else 1


if __name__ == "__main__":
    sys.exit(main())
