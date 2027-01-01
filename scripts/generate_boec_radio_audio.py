#!/usr/bin/env python3
"""Generate authentic Portland Fire Bureau BOEC radio dispatch voices,
Motorola Quick-Call II Station 9 alerting tones, and seamless East Portland
day/night ambient city soundscape loops.

Reads real FMA 09 dispatch targets from:
    godot_sim/data/sim_runtime.json

Outputs (16-bit mono 44.1 kHz PCM WAV) into godot_sim/audio/boec/:
    pfbr_station9_tones.wav   Motorola Quick-Call II 2-tone (788.5 Hz 1.0s + 1185.2 Hz 2.5s) + mic-key click
    boec_call_01.wav .. 08    8 radio-bandpass P25/VHF Portland BOEC Fire Dispatch voice callouts
    amb_portland_day.wav      Seamless 12.0s loop: Portland breeze, distant arterial hum & Oregon crows
    amb_portland_night.wav    Seamless 12.0s loop: East Portland night crickets, distant city hum & breeze

Offline / local only (macOS `say` + `afconvert` + NumPy DSP, zero paid APIs).
If the current python3 lacks NumPy, automatically re-execs with Blender's bundled Python.
"""
import glob
import json
import math
import os
import subprocess
import sys
import tempfile
import wave

try:
    import numpy as np
except ImportError:
    if os.environ.get("S9_BOEC_REEXEC"):
        sys.exit("NumPy is not available, even in Blender's Python.")
    for _py in sorted(
        glob.glob("/Applications/Blender*.app/Contents/Resources/*/python/bin/python3.*"),
        reverse=True,
    ):
        if subprocess.run([_py, "-I", "-c", "import numpy"], capture_output=True).returncode == 0:
            print(f"NumPy not found in {sys.executable}; re-execing with {_py}", flush=True)
            os.environ["S9_BOEC_REEXEC"] = "1"
            os.execv(_py, [_py, "-I", os.path.abspath(__file__), *sys.argv[1:]])
    sys.exit("NumPy is required: install NumPy or Blender in /Applications.")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SIM_RUNTIME_JSON = os.path.join(ROOT, "godot_sim", "data", "sim_runtime.json")
OUT_DIR = os.path.join(ROOT, "godot_sim", "audio", "boec")

SR = 44100
AMBIENT_SEC = 12.0
AMBIENT_N = int(round(AMBIENT_SEC * SR))


# ---------------------------------------------------------------------------
# WAV & DSP Utilities
# ---------------------------------------------------------------------------

def db(v: float | np.ndarray) -> float | np.ndarray:
    return 20.0 * np.log10(np.maximum(v, 1e-9))


def rms(x: np.ndarray) -> float:
    if len(x) == 0:
        return 0.0
    return float(np.sqrt(np.mean(np.square(x, dtype=np.float64))))


def read_wav16(path: str) -> tuple[np.ndarray, int]:
    with wave.open(path, "rb") as w:
        ch, width, sr = w.getnchannels(), w.getsampwidth(), w.getframerate()
        raw = w.readframes(w.getnframes())
    if width != 2:
        raise ValueError(f"{path}: expected 16-bit PCM WAV, got {width * 8}-bit")
    pcm = np.frombuffer(raw, dtype="<i2").astype(np.float64) / 32768.0
    if ch > 1:
        pcm = pcm.reshape(-1, ch).mean(axis=1)
    return pcm, sr


def write_wav16(path: str, x: np.ndarray, sr: int = SR) -> None:
    x = np.asarray(x, dtype=np.float64)
    x = x - np.mean(x)
    # Soft safety guard (never clip hard)
    peak = float(np.max(np.abs(x))) if len(x) else 0.0
    if peak > 0.96:
        x = x * (0.96 / peak)
    pcm = np.round(np.clip(x, -1.0, 1.0) * 32767.0).astype("<i2")
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.tobytes())


def smooth_envelope(n: int, fade_in_s: float, fade_out_s: float, sr: int = SR) -> np.ndarray:
    env = np.ones(n, dtype=np.float64)
    fi = min(int(round(fade_in_s * sr)), n // 2)
    fo = min(int(round(fade_out_s * sr)), n // 2)
    if fi > 0:
        env[:fi] = 0.5 * (1.0 - np.cos(np.pi * np.linspace(0.0, 1.0, fi)))
    if fo > 0:
        env[-fo:] = 0.5 * (1.0 + np.cos(np.pi * np.linspace(0.0, 1.0, fo)))
    return env


def fft_bandpass(
    x: np.ndarray,
    sr: int,
    lo_hz: float,
    hi_hz: float,
    order_lo: int = 6,
    order_hi: int = 6,
    presence_hz: float = 1650.0,
    presence_db: float = 0.0,
    presence_oct: float = 0.75,
) -> np.ndarray:
    """Smooth Butterworth-magnitude zero-phase bandpass + optional radio presence EQ."""
    n = len(x)
    nfft = 1 << (n - 1).bit_length()
    spec = np.fft.rfft(x, nfft)
    f = np.fft.rfftfreq(nfft, 1.0 / sr)
    f_safe = np.maximum(f, 1.0)
    hp = 1.0 / np.sqrt(1.0 + (lo_hz / f_safe) ** (2 * order_lo))
    lp = 1.0 / np.sqrt(1.0 + (f_safe / hi_hz) ** (2 * order_hi))
    hp[0] = 0.0
    gain = hp * lp
    if abs(presence_db) > 1e-4:
        bell_db = presence_db * np.exp(-0.5 * (np.log2(f_safe / presence_hz) / presence_oct) ** 2)
        gain *= 10.0 ** (bell_db / 20.0)
    y = np.fft.irfft(spec * gain, nfft)[:n]
    return y


def soft_limit(x: np.ndarray, ceiling_db: float = -1.5) -> np.ndarray:
    ceil = 10.0 ** (ceiling_db / 20.0)
    knee = 0.72 * ceil
    mag = np.abs(x)
    return np.where(
        mag > knee,
        np.sign(x) * (knee + (ceil - knee) * np.tanh((mag - knee) / max(ceil - knee, 1e-6))),
        x,
    )


def radio_agc_compress(x: np.ndarray, sr: int = SR, drive: float = 1.65) -> np.ndarray:
    """Broadcast/Motorola Quantar-style speech AGC + mild soft-clip compression."""
    # Fast smoothed RMS envelope via FFT Gaussian smoothing (35 ms window)
    n = len(x)
    nfft = 1 << (n - 1).bit_length()
    f = np.fft.rfftfreq(nfft, 1.0 / sr)
    win = np.exp(-2.0 * (np.pi * f * 0.032) ** 2)
    env = np.sqrt(np.maximum(np.fft.irfft(np.fft.rfft(x * x, nfft) * win, nfft)[:n], 1e-10))
    # Compress dynamic range gently on active speech while keeping pauses from pumping hard
    speech_thresh = max(rms(x) * 0.35, 1e-4)
    target = speech_thresh * 2.1
    gain = np.where(env > speech_thresh * 0.25, (target / (env + speech_thresh * 0.35)) ** 0.55, 1.0)
    gain = np.clip(gain, 0.45, 2.4)
    y = x * gain
    # Normalize before asymmetric mild tanh saturation (classic FM/handset speaker grit)
    y_rms = rms(y)
    if y_rms > 1e-7:
        y = y / (y_rms * 3.8)
    y = np.tanh(drive * y + 0.04 * y * y) / np.tanh(drive)
    return y


def make_ptt_squelch_open(rng: np.random.Generator, dur_s: float = 0.14, sr: int = SR) -> np.ndarray:
    """Crisp 0.14s VHF/UHF 800MHz PTT key-up mic click + open carrier burst."""
    n = int(round(dur_s * sr))
    t = np.arange(n, dtype=np.float64) / sr
    # Sharp mechanical/electronic mic-key click in first 8 ms
    click = np.sin(2.0 * np.pi * (1720.0 - 4200.0 * t) * t) * np.exp(-t * 280.0) * 0.42
    click += rng.standard_normal(n) * np.exp(-t * 420.0) * 0.22
    # Band-limited carrier open hiss burst fading into steady channel floor
    noise = rng.standard_normal(n)
    noise = fft_bandpass(noise, sr, 520.0, 3250.0, order_lo=4, order_hi=4, presence_hz=1900.0, presence_db=2.5)
    noise /= max(rms(noise), 1e-6)
    burst_env = (0.045 + 0.13 * np.exp(-t * 24.0)) * smooth_envelope(n, 0.003, 0.012, sr)
    # Subtle P25 talk-permit micro-tick at 18ms (authentic Motorola Astro 25 console feel)
    tick = np.sin(2.0 * np.pi * 1580.0 * t) * np.exp(-((t - 0.018) / 0.007) ** 2) * 0.09
    out = click + noise * burst_env + tick
    return soft_limit(out, -3.0)


def make_ptt_squelch_tail(rng: np.random.Generator, dur_s: float = 0.14, sr: int = SR) -> np.ndarray:
    """Crisp 0.14s VHF/UHF end-of-transmission squelch-crash tail ('ksshh-chk!')."""
    n = int(round(dur_s * sr))
    t = np.arange(n, dtype=np.float64) / sr
    noise = rng.standard_normal(n)
    noise = fft_bandpass(noise, sr, 680.0, 3400.0, order_lo=4, order_hi=5, presence_hz=2200.0, presence_db=3.5)
    noise /= max(rms(noise), 1e-6)
    # Classic FM squelch tail rises slightly for 85ms then snaps shut cleanly
    u = t / dur_s
    tail_env = np.where(u < 0.72, 0.055 + 0.16 * (u / 0.72) ** 0.7, 0.215 * np.maximum(0.0, (1.0 - u) / 0.28))
    tail_env *= smooth_envelope(n, 0.006, 0.008, sr)
    # Muted squelch-gate close thump at ~74% mark
    gate_t = t - dur_s * 0.74
    gate_click = np.sin(2.0 * np.pi * 420.0 * np.maximum(gate_t, 0.0)) * np.exp(-((gate_t) / 0.0045) ** 2) * 0.16
    out = noise * tail_env + gate_click
    return soft_limit(out, -3.0)


# ---------------------------------------------------------------------------
# 1. Authentic PF&R Station 9 Motorola Quick-Call II Alerting Tones
# ---------------------------------------------------------------------------

def generate_station9_tones(rng: np.random.Generator) -> np.ndarray:
    """Motorola Quick-Call II Station 9 alert:
    - 0.08s crisp PTT open / mic-key click
    - 1.00s Tone A @ 788.5 Hz (10ms smooth raised-cosine fade in/out)
    - 0.035s inter-tone relay transition
    - 2.50s Tone B @ 1185.2 Hz (10ms smooth raised-cosine fade in/out)
    - 0.14s dispatch mic-key click + VHF squelch tail
    """
    pre = make_ptt_squelch_open(rng, dur_s=0.09, sr=SR)

    def make_qc2_tone(freq_hz: float, dur_s: float) -> np.ndarray:
        n = int(round(dur_s * SR))
        t = np.arange(n, dtype=np.float64) / SR
        # Pure QC-II carrier + tiny realistic FM modulator / firehouse PA speaker harmonics
        sig = (
            1.000 * np.sin(2.0 * np.pi * freq_hz * t)
            + 0.042 * np.sin(2.0 * np.pi * 2.0 * freq_hz * t + 0.35)
            + 0.022 * np.sin(2.0 * np.pi * 3.0 * freq_hz * t + 1.10)
        )
        # Ultra-subtle PA speaker room-air stability (0.04% slow shimmer, natural, never warbly)
        sig *= 1.0 + 0.008 * np.sin(2.0 * np.pi * 1.4 * t)
        env = smooth_envelope(n, 0.010, 0.010, SR)
        return sig * env * 0.56

    tone_a = make_qc2_tone(788.5, 1.00)
    gap_n = int(round(0.035 * SR))
    gap = np.zeros(gap_n, dtype=np.float64)
    tone_b = make_qc2_tone(1185.2, 2.50)

    # Crisp dispatch mic-key click right after Tone B drops + brief squelch settle
    post_click = make_ptt_squelch_tail(rng, dur_s=0.14, sr=SR)
    # Add extra crisp mechanical dispatch desk-mic switch click right at the tail onset
    t_clk = np.arange(len(post_click), dtype=np.float64) / SR
    mic_click = np.sin(2.0 * np.pi * 1950.0 * t_clk) * np.exp(-((t_clk - 0.012) / 0.003) ** 2) * 0.22
    post_click = post_click + mic_click

    y = np.concatenate([pre, tone_a, gap, tone_b, post_click, np.zeros(int(0.03 * SR))])

    # Subtle continuous VHF station-alerting carrier floor underneath
    carrier = fft_bandpass(rng.standard_normal(len(y)), SR, 380.0, 3100.0, order_lo=4, order_hi=4)
    carrier = carrier / max(rms(carrier), 1e-6) * 0.011
    carrier *= smooth_envelope(len(y), 0.015, 0.035, SR)
    y = y + carrier

    # Pass through authentic radio/PA passband so harmonics sit naturally in radio bandwidth
    y = fft_bandpass(y, SR, 300.0, 3250.0, order_lo=4, order_hi=5, presence_hz=1200.0, presence_db=1.0)
    y = y - np.mean(y)
    # Calibrate RMS to -12.5 dBFS, ceiling -2.0 dBFS
    cur = rms(y)
    if cur > 1e-7:
        y = y * (10.0 ** (-12.5 / 20.0) / cur)
    y = soft_limit(y, -2.0)
    return y


# ---------------------------------------------------------------------------
# 2. Offline macOS TTS + 800 MHz P25 / VHF Fire Radio DSP Callouts
# ---------------------------------------------------------------------------

def load_dispatch_targets() -> list[dict]:
    if not os.path.exists(SIM_RUNTIME_JSON):
        print(f"WARNING: {SIM_RUNTIME_JSON} not found; using built-in FMA 09 targets.")
        return []
    with open(SIM_RUNTIME_JSON, "r", encoding="utf-8") as f:
        data = json.load(f)
    targets = data.get("dispatch_targets", [])
    print(f"Loaded {len(targets)} real FMA 09 dispatch targets from sim_runtime.json")
    return targets


def build_boec_callout_scripts(targets: list[dict]) -> list[dict]:
    """Build 8 authentic Portland Fire Bureau BOEC voice callouts aligned with real FMA 09 targets."""
    names = {t.get("name", "") for t in targets}
    # Confirm key targets exist in sim_runtime.json for traceability
    has_prov = any("Providence" in n for n in names)
    has_tabor = any("Tabor" in n for n in names)
    has_sunny = any("Sunnyside" in n for n in names)
    has_belmont = any("Belmont" in n for n in names)
    print(
        f"  Target alignment check -> Providence:{has_prov}, Mt.Tabor:{has_tabor}, "
        f"Sunnyside:{has_sunny}, Belmont:{has_belmont}"
    )

    # Note: Digits formatted for authentic BOEC radio cadence ("37 02" -> "thirty-seven oh two",
    # "Gleeson" -> authentic local Portland pronunciation of NE Glisan Street!).
    return [
        {
            "file": "boec_call_01.wav",
            "tag": "Commercial Structure Fire (Hawthorne / Bagdad Theater)",
            "voice": "Samantha",
            "rate": 172,
            "presence_hz": 1750.0,
            "text": (
                "Station 9. Box Alarm, Commercial Structure Fire. "
                "37 02 Southeast Hawthorne Boulevard, Bagdad Theater. "
                "Fire Block zero nine, twelve. "
                "Engine 9, Truck 1, Battalion 4, respond on Ops 2."
            ),
        },
        {
            "file": "boec_call_02.wav",
            "tag": "Residential Structure Fire (1713 SE Cesar Chavez Blvd / Laurelhurst)",
            "voice": "Samantha",
            "rate": 168,
            "presence_hz": 1520.0,
            "text": (
                "Station 9. Residential Structure Fire. "
                "17 13 Southeast Cesar Chavez Boulevard, cross of Southeast Salmon Street. "
                "Fire Block zero nine, zero four. "
                "Engine 9, Engine 25, Truck 7, Battalion 4, respond on Ops 2."
            ),
        },
        {
            "file": "boec_call_03.wav",
            "tag": "MVC with Entrapment (SE Cesar Chavez & SE Hawthorne)",
            "voice": "Samantha",
            "rate": 176,
            "presence_hz": 1900.0,
            "text": (
                "Station 9. Motor Vehicle Crash with Entrapment. "
                "Southeast Cesar Chavez Boulevard and Southeast Hawthorne Boulevard. "
                "Engine 9, Truck 1, Rescue 9, Battalion 4, respond on Ops 3."
            ),
        },
        {
            "file": "boec_call_04.wav",
            "tag": "School Fire Alarm (Sunnyside Environmental / FMA 09 Schools)",
            "voice": "Samantha",
            "rate": 170,
            "presence_hz": 1620.0,
            "text": (
                "Station 9. Commercial Fire Alarm, School Occupancy. "
                "34 21 Southeast Salmon Street, Sunnyside Environmental School. "
                "Fire Block zero nine, zero eight. "
                "Engine 9, Truck 1, respond on Ops 2."
            ),
        },
        {
            "file": "boec_call_05.wav",
            "tag": "Hospital Box Alarm (Providence Portland Medical Center)",
            "voice": "Samantha",
            "rate": 174,
            "presence_hz": 1700.0,
            "text": (
                "Station 9. Box Alarm, Hospital Wing Smoke Investigation. "
                "48 05 Northeast Gleeson Street, Providence Portland Medical Center. "
                "Engine 9, Engine 28, Truck 7, Battalion 4, respond on Ops 4."
            ),
        },
        {
            "file": "boec_call_06.wav",
            "tag": "Fuel / HazMat Spill (SE Powell Blvd Corridor)",
            "voice": "Samantha",
            "rate": 169,
            "presence_hz": 1560.0,
            "text": (
                "Station 9. Hazardous Materials Response, Commercial Fuel Spill. "
                "39 hundred block, Southeast Powell Boulevard. "
                "Engine 9, HazMat 7, Battalion 4, respond on Ops 3."
            ),
        },
        {
            "file": "boec_call_07.wav",
            "tag": "Life Safety Care Facility Alarm (SE Belmont Corridor)",
            "voice": "Samantha",
            "rate": 171,
            "presence_hz": 1680.0,
            "text": (
                "Station 9. Life Safety Care Facility Alarm, assisted living occupancy. "
                "35 34 Southeast Belmont Street, near Southeast 35th Avenue. "
                "Engine 9, Truck 1, Rescue 9, respond on Ops 2."
            ),
        },
        {
            "file": "boec_call_08.wav",
            "tag": "Brush & Park Fire (Mt. Tabor Reservoirs 5 & 6)",
            "voice": "Samantha",
            "rate": 175,
            "presence_hz": 1820.0,
            "text": (
                "Station 9. Urban Brush Fire and Park Response. "
                "Southeast 60th Avenue and Southeast Salmon Street, Mount Tabor Reservoirs 5 and 6. "
                "Engine 9, Brush 19, Battalion 4, respond on Ops 3."
            ),
        },
    ]


def synthesize_tts_wav(text: str, voice: str, rate: int, tmp_dir: str, stem: str) -> np.ndarray:
    aiff_path = os.path.join(tmp_dir, f"{stem}.aiff")
    wav_path = os.path.join(tmp_dir, f"{stem}.wav")

    res_say = subprocess.run(
        ["say", "-v", voice, "-r", str(rate), "-o", aiff_path, text],
        capture_output=True,
        text=True,
    )
    if res_say.returncode != 0:
        raise RuntimeError(f"macOS `say` failed ({res_say.returncode}): {res_say.stderr.strip()}")

    res_conv = subprocess.run(
        ["afconvert", "-f", "WAVE", "-d", f"LEI16@{SR}", "-c", "1", aiff_path, wav_path],
        capture_output=True,
        text=True,
    )
    if res_conv.returncode != 0:
        raise RuntimeError(f"`afconvert` failed ({res_conv.returncode}): {res_conv.stderr.strip()}")

    x, sr = read_wav16(wav_path)
    if sr != SR:
        raise RuntimeError(f"Unexpected converted sample rate {sr} != {SR}")
    if len(x) < int(0.5 * SR) or rms(x) < 1e-4:
        raise RuntimeError(
            f"macOS `say` produced silent/empty audio ({len(x)} samples, rms={rms(x):.6f}). "
            "Ensure macOS speechsynthesisd is accessible (outside restricted sandbox)."
        )

    # Trim excess leading/trailing silence while retaining clean 45ms breathing room
    mag = np.abs(x)
    active = np.flatnonzero(mag > 0.008)
    if len(active) > 0:
        pad = int(0.045 * SR)
        a = max(0, int(active[0]) - pad)
        b = min(len(x), int(active[-1]) + pad)
        x = x[a:b]
    return x


def apply_p25_vhf_radio_dsp(
    voice_raw: np.ndarray,
    rng: np.random.Generator,
    presence_hz: float = 1700.0,
) -> np.ndarray:
    """Apply authentic 800 MHz P25 / VHF Portland BOEC Fire Dispatch radio chain:
    1. Bandpass filter 340 Hz – 3,100 Hz + Motorola mobile speaker presence peak
    2. Broadcast AGC + mild soft-clip compression
    3. Subtle P25 / VHF carrier floor hiss + crisp 0.14s PTT squelch bursts at start & end
    """
    # Step 1: Remove DC & shape voice into tight fire-radio passband (340 - 3,100 Hz)
    v = voice_raw - np.mean(voice_raw)
    v = fft_bandpass(
        v, SR,
        lo_hz=340.0, hi_hz=3100.0,
        order_lo=6, order_hi=6,
        presence_hz=presence_hz, presence_db=3.6, presence_oct=0.72,
    )

    # Step 2: AGC leveling + mild soft-clip saturation
    v = radio_agc_compress(v, sr=SR, drive=1.65)

    # Re-filter post-saturation so nonlinear harmonics stay tightly inside 340–3,100 Hz
    v = fft_bandpass(
        v, SR,
        lo_hz=340.0, hi_hz=3100.0,
        order_lo=5, order_hi=6,
        presence_hz=presence_hz, presence_db=1.2, presence_oct=0.80,
    )

    # Subtle 20ms P25 IMBE vocoder texture (very gentle — keeps voice 100% intelligible!)
    frame_n = int(0.020 * SR)
    t_all = np.arange(len(v), dtype=np.float64) / SR
    p25_mod = 1.0 + 0.018 * np.sin(2.0 * np.pi * (SR / frame_n) * t_all)
    v = v * p25_mod

    # Normalize speech segment RMS to -14.5 dBFS
    v_rms = rms(v)
    if v_rms > 1e-7:
        v = v * (10.0 ** (-14.5 / 20.0) / v_rms)

    # Step 3: Add subtle open-channel VHF/P25 carrier hiss + tiny 60Hz dispatch-console hum
    lead_carrier = np.zeros(int(0.075 * SR), dtype=np.float64)
    tail_carrier = np.zeros(int(0.085 * SR), dtype=np.float64)
    body = np.concatenate([lead_carrier, v, tail_carrier])

    hiss = fft_bandpass(rng.standard_normal(len(body)), SR, 380.0, 3250.0, order_lo=4, order_hi=5)
    hiss = hiss / max(rms(hiss), 1e-6) * 0.014  # ~-37 dBFS authentic open-radio hiss
    # Slight speech-correlated RF flutter (gentle FM compander breath)
    body = body + hiss

    # Frame with crisp 0.14s PTT squelch open at start and 0.14s squelch tail at end
    ptt_start = make_ptt_squelch_open(rng, dur_s=0.14, sr=SR)
    ptt_end = make_ptt_squelch_tail(rng, dur_s=0.14, sr=SR)
    pad_end = np.zeros(int(0.04 * SR), dtype=np.float64)

    # Short 12ms crossfade between PTT bursts and carrier body for click-free splices
    def crossfade_concat(a: np.ndarray, b: np.ndarray, xf_s: float = 0.012) -> np.ndarray:
        xf = min(int(round(xf_s * SR)), len(a) // 3, len(b) // 3)
        w = np.linspace(0.0, 1.0, xf)
        mid = a[-xf:] * (1.0 - w) + b[:xf] * w
        return np.concatenate([a[:-xf], mid, b[xf:]])

    out = crossfade_concat(ptt_start, body, 0.012)
    out = crossfade_concat(out, ptt_end, 0.012)
    out = np.concatenate([out, pad_end])

    out = out - np.mean(out)
    # Final target RMS around -14.5 dBFS, peak ceiling -1.5 dBFS (zero clipping!)
    out = soft_limit(out, ceiling_db=-1.5)
    return out


# ---------------------------------------------------------------------------
# 3. Seamless 12-Second East Portland Ambient Soundscape Loops
# ---------------------------------------------------------------------------

def periodic_colored_noise(
    n: int,
    sr: int,
    rng: np.random.Generator,
    lo_hz: float,
    hi_hz: float,
    slope_exp: float = 1.0,
    order_lo: int = 3,
    order_hi: int = 3,
) -> np.ndarray:
    """Synthesize mathematically 100% periodic colored noise on an N-sample circle (ZERO loop seam!)."""
    f = np.fft.rfftfreq(n, 1.0 / sr)
    f_safe = np.maximum(f, 0.5)
    phases = rng.uniform(0.0, 2.0 * np.pi, size=len(f))
    amp = (1.0 / (f_safe ** slope_exp))
    amp *= 1.0 / np.sqrt(1.0 + (lo_hz / f_safe) ** (2 * order_lo))
    amp *= 1.0 / np.sqrt(1.0 + (f_safe / hi_hz) ** (2 * order_hi))
    amp[0] = 0.0
    if n % 2 == 0:
        phases[-1] = 0.0
    spec = amp * np.exp(1j * phases)
    y = np.fft.irfft(spec, n)
    r = rms(y)
    return y / r if r > 1e-12 else y


def circular_add(buf: np.ndarray, clip: np.ndarray, start_idx: int) -> None:
    """Add `clip` into circular buffer `buf` wrapping cleanly around boundaries."""
    n = len(buf)
    idx = (np.arange(len(clip)) + start_idx) % n
    np.add.at(buf, idx, clip)


def synthesize_oregon_crow_caw(
    rng: np.random.Generator,
    dur_s: float = 0.34,
    f0_start: float = 385.0,
    f0_end: float = 305.0,
    distance: float = 1.0,
) -> np.ndarray:
    """Realistic American Crow (Corvus brachyrhynchos) harsh nasal glottal caw
    synthesized via jittered pulse-train harmonics through 3 vocal-tract formants.
    """
    n = int(round(dur_s * SR))
    t = np.arange(n, dtype=np.float64) / SR
    u = t / dur_s

    # Classic slightly arched then falling crow pitch contour + coarse vocal-cord rasp
    f0 = f0_start + 35.0 * np.sin(np.pi * u) - (f0_start - f0_end) * (u ** 1.3)
    rasp = 14.0 * np.sin(2.0 * np.pi * 42.0 * t + rng.uniform(0, 6.28))
    phase = 2.0 * np.pi * np.cumsum(f0 + rasp) / SR

    # Rich glottal sawtooth/pulse-like source (harmonics 1..11 with natural rolloff)
    src = np.zeros(n, dtype=np.float64)
    for k in range(1, 12):
        # Slight detuned roughness on higher harmonics gives authentic crow 'caw' rasp
        jitter = 0.015 * np.sin(2.0 * np.pi * (28.0 + 7.0 * k) * t)
        src += (1.0 / (k ** 0.82)) * np.sin(k * phase + jitter)

    # Add small breathy turbulent grit
    grit = fft_bandpass(rng.standard_normal(n), SR, 700.0, 2900.0, 3, 3)
    grit = grit / max(rms(grit), 1e-6) * 0.22
    src = src / max(rms(src), 1e-6) + grit

    # Shape with crow vocal-tract formants (~980 Hz, ~1,820 Hz, ~2,750 Hz) in FFT domain
    nfft = 1 << (n - 1).bit_length()
    spec = np.fft.rfft(src, nfft)
    f = np.fft.rfftfreq(nfft, 1.0 / SR)
    f_safe = np.maximum(f, 1.0)
    formant_db = (
        10.0 * np.exp(-0.5 * ((f_safe - 980.0) / 210.0) ** 2)
        + 12.0 * np.exp(-0.5 * ((f_safe - 1820.0) / 290.0) ** 2)
        + 6.5 * np.exp(-0.5 * ((f_safe - 2750.0) / 380.0) ** 2)
    )
    hp = 1.0 / np.sqrt(1.0 + (480.0 / f_safe) ** 6)
    # Distance air absorption rolls off high frequencies naturally
    air_lp_hz = max(2100.0, 3600.0 / max(distance, 0.7))
    lp = 1.0 / np.sqrt(1.0 + (f_safe / air_lp_hz) ** 6)
    caw = np.fft.irfft(spec * hp * lp * (10.0 ** (formant_db / 20.0)), nfft)[:n]

    # Sharp energetic onset, sustained harsh middle, natural tapering tail
    env = (
        np.minimum(1.0, t / 0.028) ** 0.7
        * np.exp(-1.5 * np.maximum(0.0, u - 0.58) / 0.42)
        * smooth_envelope(n, 0.012, 0.045, SR)
    )
    # Subtle tremolo flutter (~34 Hz) gives crow throaty texture
    caw *= env * (0.86 + 0.14 * np.sin(2.0 * np.pi * 34.0 * t))
    caw = caw / max(rms(caw), 1e-6) * (0.042 / max(distance, 0.8))

    # Add faint neighborhood outdoor slap-back reflection (45ms & 95ms)
    echo_n = n + int(0.14 * SR)
    out = np.zeros(echo_n, dtype=np.float64)
    out[:n] += caw
    d1 = int(0.046 * SR)
    d2 = int(0.098 * SR)
    out[d1:d1 + n] += caw * 0.24
    out[d2:d2 + n] += caw * 0.11
    return out


def synthesize_pnw_bird_chirp(f_lo: float = 2850.0, f_hi: float = 3650.0, dur_s: float = 0.16) -> np.ndarray:
    """Soft distant Pacific NW robin/songbird 2-note whistle."""
    n = int(round(dur_s * SR))
    t = np.arange(n, dtype=np.float64) / SR
    u = t / dur_s
    freq = f_lo + (f_hi - f_lo) * np.sin(np.pi * u) ** 1.2
    phase = 2.0 * np.pi * np.cumsum(freq) / SR
    sig = (np.sin(phase) + 0.12 * np.sin(2.0 * phase)) * np.sin(np.pi * u) ** 1.6
    return sig * 0.014


def align_loop_zero_crossing(y: np.ndarray) -> np.ndarray:
    """Circularly rotate a periodic buffer to start cleanly on a rising zero-crossing."""
    y = y - np.mean(y)
    rising = np.flatnonzero((np.roll(y, 1) < 0.0) & (y >= 0.0))
    if len(rising) == 0:
        return y
    dist = np.minimum(rising, len(y) - rising)
    return np.roll(y, -int(rising[np.argmin(dist)]))


def generate_ambient_day(rng: np.random.Generator) -> np.ndarray:
    """Seamless 12.0s daytime East Portland soundscape:
    - Gentle neighborhood breeze & tree-canopy leaf rustle
    - Distant arterial traffic hum (SE Cesar Chavez / Hawthorne / I-84 wash)
    - Occasional distant Oregon crow caws & subtle songbird whistles
    """
    n = AMBIENT_N
    t = np.arange(n, dtype=np.float64) / SR
    w0 = 2.0 * np.pi / AMBIENT_SEC  # Fundamental loop frequency (all modulators integer multiples!)

    # Layer 1: Distant arterial city/traffic hum (warm 45 - 420 Hz pink/brown bed)
    traffic_low = periodic_colored_noise(n, SR, rng, lo_hz=42.0, hi_hz=360.0, slope_exp=1.05)
    traffic_mid = periodic_colored_noise(n, SR, rng, lo_hz=240.0, hi_hz=950.0, slope_exp=0.85)
    # Slow periodic swells of distant arterial vehicles passing along Chavez/Hawthorne
    pass_1 = np.exp(-((np.sin(0.5 * w0 * (t - 3.4))) / 0.24) ** 2)
    pass_2 = np.exp(-((np.sin(0.5 * w0 * (t - 9.1))) / 0.28) ** 2)
    traffic = traffic_low * (0.044 + 0.014 * pass_1 + 0.011 * pass_2) + traffic_mid * (0.014 + 0.012 * pass_1 + 0.009 * pass_2)

    # Layer 2: Gentle Portland neighborhood breeze & Douglas fir / maple leaf rustle
    breeze_body = periodic_colored_noise(n, SR, rng, lo_hz=150.0, hi_hz=1150.0, slope_exp=0.75)
    leaf_shimmer = periodic_colored_noise(n, SR, rng, lo_hz=950.0, hi_hz=3600.0, slope_exp=0.60)
    gust_env = 0.72 + 0.24 * np.sin(w0 * t + 0.4) + 0.14 * np.sin(2.0 * w0 * t + 1.9) + 0.08 * np.sin(3.0 * w0 * t + 0.8)
    breeze = breeze_body * (0.022 * gust_env) + leaf_shimmer * (0.0085 * gust_env ** 1.3)

    y = traffic + breeze

    # Layer 3: Authentic distant Oregon Crow caws (2 calls, natural irregular cadence)
    # Call A: 2-caw crow ~2.3s (medium-distant)
    caw_a1 = synthesize_oregon_crow_caw(rng, dur_s=0.33, f0_start=390.0, f0_end=310.0, distance=1.35)
    caw_a2 = synthesize_oregon_crow_caw(rng, dur_s=0.36, f0_start=375.0, f0_end=295.0, distance=1.42)
    circular_add(y, caw_a1, int(2.25 * SR))
    circular_add(y, caw_a2, int(2.78 * SR))

    # Call B: farther 3-caw crow ~7.8s (softer, slightly lower pitch)
    caw_b1 = synthesize_oregon_crow_caw(rng, dur_s=0.29, f0_start=345.0, f0_end=285.0, distance=2.25)
    caw_b2 = synthesize_oregon_crow_caw(rng, dur_s=0.30, f0_start=350.0, f0_end=280.0, distance=2.30)
    caw_b3 = synthesize_oregon_crow_caw(rng, dur_s=0.34, f0_start=338.0, f0_end=270.0, distance=2.40)
    circular_add(y, caw_b1, int(7.80 * SR))
    circular_add(y, caw_b2, int(8.26 * SR))
    circular_add(y, caw_b3, int(8.74 * SR))

    # Subtle distant Pacific NW songbird notes (Laurelhurst / backyard trees)
    circular_add(y, synthesize_pnw_bird_chirp(2920.0, 3580.0, 0.14), int(5.15 * SR))
    circular_add(y, synthesize_pnw_bird_chirp(3180.0, 2740.0, 0.15), int(5.42 * SR))
    circular_add(y, synthesize_pnw_bird_chirp(2750.0, 3420.0, 0.13), int(10.55 * SR))

    # Periodic circular master EQ & loudness calibration (-23.5 dBFS RMS, zero clip, zero wrap click)
    f = np.fft.rfftfreq(n, 1.0 / SR)
    f_safe = np.maximum(f, 0.5)
    hp = 1.0 / np.sqrt(1.0 + (32.0 / f_safe) ** 6)
    lp = 1.0 / np.sqrt(1.0 + (f_safe / 6500.0) ** 4)
    hp[0] = 0.0
    y = np.fft.irfft(np.fft.rfft(y) * hp * lp, n)
    y = y * (10.0 ** (-23.5 / 20.0) / max(rms(y), 1e-8))
    y = soft_limit(y, ceiling_db=-4.0)
    return align_loop_zero_crossing(y)


def synthesize_cricket_chirp(
    rng: np.random.Generator,
    carrier_hz: float,
    n_pulses: int = 3,
    pulse_ms: float = 19.0,
    gap_ms: float = 14.0,
    amp: float = 0.015,
) -> np.ndarray:
    """Authentic organic field-cricket multi-syllable stridulation chirp
    (subtle frequency-modulated carrier + narrowband wing-file noise -> zero robotic beep!).
    """
    step_s = (pulse_ms + gap_ms) / 1000.0
    pulse_s = pulse_ms / 1000.0
    total_s = n_pulses * step_s + 0.015
    n = int(round(total_s * SR))
    t = np.arange(n, dtype=np.float64) / SR
    env = np.zeros(n, dtype=np.float64)
    for p in range(n_pulses):
        t0 = p * step_s
        mask = (t >= t0) & (t < t0 + pulse_s)
        u = (t[mask] - t0) / pulse_s
        # Crisp natural wing-stroke envelope with slight crescendo across syllables
        env[mask] = (np.sin(np.pi * u) ** 1.55) * (0.82 + 0.18 * (p / max(n_pulses - 1, 1)))
    # Natural micro-FM + tiny wing-scrape breath noise inside narrow cricket band
    fm = 18.0 * np.sin(2.0 * np.pi * 65.0 * t + rng.uniform(0.0, 6.28))
    phase = 2.0 * np.pi * np.cumsum(np.full(n, carrier_hz) + fm) / SR
    sig = (
        np.sin(phase)
        + 0.24 * np.sin(phase * 1.009 + 0.4)
        + 0.12 * np.sin(2.0 * phase + 0.9)
    )
    scrape = fft_bandpass(rng.standard_normal(n), SR, carrier_hz * 0.88, carrier_hz * 1.14, 4, 4)
    scrape = scrape / max(rms(scrape), 1e-6) * 0.35
    return (sig + scrape) * env * amp


def generate_ambient_night(rng: np.random.Generator) -> np.ndarray:
    """Seamless 12.0s nighttime East Portland soundscape:
    - Quiet distant East Portland arterial/city hum
    - Cool gentle night breeze through backyard Douglas firs & maples
    - Delicate distant tree-cricket chorus + natural East Portland yard field crickets
    """
    n = AMBIENT_N
    t = np.arange(n, dtype=np.float64) / SR
    w0 = 2.0 * np.pi / AMBIENT_SEC

    # Layer 1: Quiet hushed East Portland night city hum (deep 38 - 310 Hz)
    city_hum = periodic_colored_noise(n, SR, rng, lo_hz=38.0, hi_hz=300.0, slope_exp=1.12)
    hum_mod = 0.86 + 0.14 * np.sin(w0 * t + 1.1)
    y = city_hum * (0.048 * hum_mod)

    # Layer 2: Soft cool night breeze & subtle fir-needle rustle (160 - 2,400 Hz)
    night_wind = periodic_colored_noise(n, SR, rng, lo_hz=150.0, hi_hz=1100.0, slope_exp=0.82)
    night_air = periodic_colored_noise(n, SR, rng, lo_hz=1200.0, hi_hz=3600.0, slope_exp=0.70)
    wind_mod = 0.72 + 0.22 * np.sin(w0 * t + 2.2) + 0.10 * np.sin(2.0 * w0 * t + 0.5)
    y += night_wind * (0.022 * wind_mod) + night_air * (0.0055 * wind_mod)

    # Layer 3: Delicate distant snowy tree-cricket chorus (narrowband filtered noise pulses
    # + gentle harmonic shimmer, strictly phase-aligned away from the wrap seam!)
    cr_band_a = periodic_colored_noise(n, SR, rng, lo_hz=3450.0, hi_hz=3850.0, slope_exp=0.0, order_lo=6, order_hi=6)
    cr_band_b = periodic_colored_noise(n, SR, rng, lo_hz=3950.0, hi_hz=4350.0, slope_exp=0.0, order_lo=6, order_hi=6)
    # Soft rhythmic chorus (~2.5 Hz & ~2.25 Hz exact integer cycles over 12.0s; steady baseline near t=0)
    pulse_a = 0.35 + 0.65 * (0.5 - 0.5 * np.cos(2.0 * np.pi * (30.0 / AMBIENT_SEC) * t)) ** 1.6
    pulse_b = 0.35 + 0.65 * (0.5 - 0.5 * np.cos(2.0 * np.pi * (27.0 / AMBIENT_SEC) * t + 0.6)) ** 1.8
    # Faint warm tone fused into the narrowband noise for authentic distant cricket shimmer
    f_t1 = round(3640.0 * AMBIENT_SEC) / AMBIENT_SEC
    f_t2 = round(4120.0 * AMBIENT_SEC) / AMBIENT_SEC
    chorus_a = (cr_band_a * 0.72 + np.sin(2.0 * np.pi * f_t1 * t) * 0.28) * pulse_a * 0.0072
    chorus_b = (cr_band_b * 0.75 + np.sin(2.0 * np.pi * f_t2 * t) * 0.25) * pulse_b * 0.0052
    y += chorus_a + chorus_b

    # Layer 4: Closer East Portland yard field-cricket chirps (staggered natural cadence,
    # well clear of t = 0.0s / 12.0s seam for zero wrap click!)
    cricket_events = [
        # (start_s, carrier_hz, pulses, amp)
        (0.75, 4340.0, 3, 0.013),
        (1.95, 4330.0, 3, 0.012),
        (3.30, 4355.0, 4, 0.014),
        (4.75, 4325.0, 3, 0.011),
        (6.25, 4345.0, 3, 0.013),
        (7.60, 4335.0, 3, 0.012),
        (9.05, 4350.0, 4, 0.013),
        (10.55, 4330.0, 3, 0.012),
        # Second softer farther cricket at slightly higher pitch
        (1.35, 4720.0, 3, 0.0075),
        (3.95, 4710.0, 3, 0.0070),
        (6.90, 4730.0, 3, 0.0075),
        (9.75, 4715.0, 3, 0.0070),
    ]
    for st_s, chz, npulses, amp in cricket_events:
        chirp = synthesize_cricket_chirp(rng, chz, n_pulses=npulses, pulse_ms=19.0, gap_ms=14.0, amp=amp)
        circular_add(y, chirp, int(round(st_s * SR)))

    # Periodic circular master EQ & loudness calibration (-24.5 dBFS RMS, zero clip, zero wrap click)
    f = np.fft.rfftfreq(n, 1.0 / SR)
    f_safe = np.maximum(f, 0.5)
    hp = 1.0 / np.sqrt(1.0 + (30.0 / f_safe) ** 6)
    lp = 1.0 / np.sqrt(1.0 + (f_safe / 8200.0) ** 4)
    hp[0] = 0.0
    y = np.fft.irfft(np.fft.rfft(y) * hp * lp, n)
    y = y * (10.0 ** (-24.5 / 20.0) / max(rms(y), 1e-8))
    y = soft_limit(y, ceiling_db=-5.0)
    return align_loop_zero_crossing(y)


# ---------------------------------------------------------------------------
# Verification & Quality Report
# ---------------------------------------------------------------------------

def verify_wav(path: str, is_loop: bool = False) -> tuple[bool, dict]:
    x, sr = read_wav16(path)
    dur_s = len(x) / sr
    r = rms(x)
    r_db = float(db(r))
    pk = float(np.max(np.abs(x))) if len(x) else 0.0
    pk_db = float(db(pk))
    dc = float(np.mean(x)) if len(x) else 0.0
    size_bytes = os.path.getsize(path)

    problems = []
    if sr != SR:
        problems.append(f"sr={sr} != {SR}")
    if dur_s < 0.5:
        problems.append(f"too short ({dur_s:.3f}s)")
    if r < 0.01:
        problems.append(f"RMS too low ({r_db:.1f} dBFS)")
    if pk >= 0.99:
        problems.append(f"clipping (peak={pk:.4f})")
    if abs(dc) > 0.01:
        problems.append(f"DC offset ({dc:+.5f})")

    loop_info = {}
    if is_loop:
        if abs(dur_s - AMBIENT_SEC) > 0.05:
            problems.append(f"loop duration {dur_s:.3f}s != {AMBIENT_SEC:.1f}s")
        wrapped = np.concatenate([x, x[:1]])
        steps = np.abs(np.diff(wrapped))
        step_ratio = float(steps[-1] / max(float(np.percentile(steps, 99)), 1e-9))
        f = np.fft.rfftfreq(len(x), 1.0 / sr)
        hf = np.fft.irfft(np.where(f > 1500.0, np.fft.rfft(x), 0.0), len(x))
        w = int(0.010 * sr)
        hf_r = np.roll(hf, w // 2)
        blocks = np.sqrt(np.mean(hf_r[: len(hf_r) // w * w].reshape(-1, w) ** 2, axis=1))
        click_db = float(db(blocks[0]) - db(np.median(blocks[1:])))
        loop_info = {"step_ratio": step_ratio, "click_db": click_db}
        if step_ratio > 1.25 or click_db > 6.5:
            problems.append(f"loop wrap click (step_ratio={step_ratio:.2f}, click_db={click_db:+.1f} dB)")

    stats = {
        "file": os.path.basename(path),
        "bytes": size_bytes,
        "dur_s": dur_s,
        "rms_db": r_db,
        "peak_db": pk_db,
        "peak_lin": pk,
        "dc": dc,
        "ok": len(problems) == 0,
        "problems": problems,
        **loop_info,
    }
    return stats["ok"], stats


def main() -> int:
    os.makedirs(OUT_DIR, exist_ok=True)
    rng = np.random.default_rng(20260909)

    print("=== Generating Portland Fire Bureau BOEC Radio & Ambient Audio Assets ===")
    targets = load_dispatch_targets()
    scripts = build_boec_callout_scripts(targets)

    generated: list[tuple[str, bool]] = []

    # 1. Station 9 Motorola Quick-Call II Two-Tone Alert
    tones_path = os.path.join(OUT_DIR, "pfbr_station9_tones.wav")
    print("\n[1/11] Synthesizing pfbr_station9_tones.wav (QC-II 788.5 Hz 1.0s + 1185.2 Hz 2.5s)...")
    tones_sig = generate_station9_tones(rng)
    write_wav16(tones_path, tones_sig, SR)
    generated.append((tones_path, False))

    # 2. Eight BOEC Dispatch Voice Callouts via macOS `say` + P25/VHF Radio DSP
    with tempfile.TemporaryDirectory(prefix="boec_tts_") as tmp_dir:
        for idx, item in enumerate(scripts, start=1):
            fname = item["file"]
            out_path = os.path.join(OUT_DIR, fname)
            print(f"[{idx + 1}/11] Synthesizing {fname} ({item['tag']})...")
            raw_voice = synthesize_tts_wav(
                text=item["text"],
                voice=item["voice"],
                rate=item["rate"],
                tmp_dir=tmp_dir,
                stem=f"call_{idx:02d}",
            )
            radio_voice = apply_p25_vhf_radio_dsp(
                raw_voice,
                rng=rng,
                presence_hz=item["presence_hz"],
            )
            write_wav16(out_path, radio_voice, SR)
            generated.append((out_path, False))

    # 3. Seamless 12s Portland Day & Night Ambient Loops
    day_path = os.path.join(OUT_DIR, "amb_portland_day.wav")
    print("\n[10/11] Synthesizing amb_portland_day.wav (12.0s seamless Portland day + crows)...")
    write_wav16(day_path, generate_ambient_day(rng), SR)
    generated.append((day_path, True))

    night_path = os.path.join(OUT_DIR, "amb_portland_night.wav")
    print("[11/11] Synthesizing amb_portland_night.wav (12.0s seamless East Portland night + crickets)...")
    write_wav16(night_path, generate_ambient_night(rng), SR)
    generated.append((night_path, True))

    # 4. Verify all generated WAV files
    print("\n=== WAV Verification Summary (44.1 kHz, 16-bit Mono PCM) ===")
    all_ok = True
    for path, is_loop in generated:
        ok, st = verify_wav(path, is_loop=is_loop)
        all_ok = all_ok and ok
        extra = ""
        if is_loop:
            extra = f" | wrap step={st['step_ratio']:.2f}x, HF={st['click_db']:+.1f} dB"
        status = "PASS" if ok else f"FAIL ({', '.join(st['problems'])})"
        print(
            f"  [{status:4s}] {st['file']:26s} | {st['dur_s']:5.2f}s | {st['bytes']:7d} B | "
            f"RMS {st['rms_db']:6.2f} dBFS | Peak {st['peak_db']:6.2f} dBFS ({st['peak_lin']:.3f}){extra}"
        )

    if not all_ok:
        print("\nERROR: One or more WAV assets failed verification!", file=sys.stderr)
        return 1
    print(f"\nSUCCESS: All {len(generated)} BOEC radio & ambient WAV files generated and verified in {OUT_DIR}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
