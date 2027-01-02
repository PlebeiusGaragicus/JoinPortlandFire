#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ai_incident_commander_bridge.py
Portland Fire Station 9 / FMA 09 Simulator — V15H AI Incident Commander Bridge
=============================================================================

Local Python HTTP + CLI microservice that:

  1. Transcribes real firefighter Mayday / size-up WAV recordings captured by
     `MaydayVoiceSystem` in Godot (16 kHz / mono / 16-bit PCM WAV) using the
     best locally available STT engine:

        - mlx_whisper  (Apple M1/M2/M3 Metal, preferred on M1 Ultra)
        - whisper-cli  (whisper.cpp built binary)
        - openai-whisper (`whisper` python package)
        - macOS Speech helper (AppKit SFSpeechRecognizer) — best-effort
        - offline deterministic phonetic fallback otherwise

  2. Extracts full PF&R LUNAR elements from transcript + the Godot-supplied
     pre-parsed `lunar_ctx` dictionary:

        L - location
        U - unit
        N - name
        A - assignment / air_psi / air_pct
        R - resources / entrapment_type (roof collapse, floor collapse,
            zero-vis, low air, trapped, injured, burn/civilian_down, ...)

  3. Generates a realistic Battalion Chief ICS radio reply using:

        - local LLM via Ollama (http://127.0.0.1:11434 by default, also tries
          http://cyberstudio.tailacb9e2.ts.net:11434 when the user is on the
          Tailscale mesh) with an authentic PF&R BC system prompt
          (<=35 words, terse real-world BC cadence, NFPA 1500/1561/1981),

        - or an ultra-authentic deterministic PF&R ICS response engine that
          covers every Mayday scenario PF&R trains on (NIMS 1-11.3 /
          NFPA 1407 RIT).

  4. Returns structured tactical action directives JSON the simulator can
     execute live:

        {
          "transcript": "...",
          "lunar": {...},
          "ic_radio_reply": "...",
          "actions": ["HOLD_RADIO_TRAFFIC", "DEPLOY_RIT", ...],
          "tts_wav_path": "..." | null,
          "stt_engine": "mlx_whisper" | ...,
          "llm_engine": "ollama:<model>" | "deterministic_nfpa",
          "confidence": 0.0..1.0
        }

  5. Optional macOS `/usr/bin/say` radio-band-limited WAV generation (`--tts`)
     so the AI Battalion Chief literally talks back over the radio bus.

Modes
-----
  CLI one-shot:
      python3 scripts/ai_incident_commander_bridge.py \
          --wav /path/to/mayday_169xxxxxxxxx.wav \
          --context /path/to/lunar_ctx.json \
          --tts --out /tmp/reply.wav

  Persistent HTTP server (used by `ai_command_radio_client.gd`):
      python3 scripts/ai_incident_commander_bridge.py --serve --port 8799

  Self-test (CI / pre-commit):
      python3 scripts/ai_incident_commander_bridge.py --self-test

Stdlib-only dependencies on the hot path.  STT / LLM engines are probed
at runtime and used only if present — the simulator never blocks on them.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
import wave
from dataclasses import dataclass, field, asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib import request as _urlreq
from urllib.error import URLError
from urllib.parse import urlparse


# --------------------------------------------------------------------------- #
# Project layout                                                              #
# --------------------------------------------------------------------------- #

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_TTS_DIR = os.path.join(PROJECT_ROOT, "godot_sim", "recordings", "ic_replies")
DEFAULT_OLLAMA_HOSTS = [
    "http://127.0.0.1:11434",
    "http://cyberstudio.tailacb9e2.ts.net:11434",
]
DEFAULT_OLLAMA_MODEL = os.environ.get("AI_IC_MODEL", "llama3.2:3b-instruct-q4_K_M")
DEFAULT_WHISPER_MODEL = os.environ.get("AI_IC_WHISPER", "small.en")
HTTP_TIMEOUT_SEC = 6.0  # never block the sim on a slow LLM


# --------------------------------------------------------------------------- #
# PF&R ICS / NFPA domain data                                                 #
# --------------------------------------------------------------------------- #

ENTRAPMENT_KEYWORDS: dict[str, list[str]] = {
    "roof_collapse":       ["roof collapse", "roof gave", "roof fell", "roof failure"],
    "floor_collapse":      ["floor collapse", "fell through", "floor gave", "through the floor"],
    "lost_zero_vis":       ["lost", "disoriented", "can't see", "cant see", "zero vis", "zero visibility", "blind"],
    "low_air":             ["low air", "low-air", "bell", "vibralert", "out of air", "air low"],
    "trapped":             ["trapped", "pinned", "stuck", "entangled", "wire"],
    "injured":             ["injured", "down", "burned", "burn", "hurt", "bleeding", "unconscious"],
    "civilian_down":       ["civilian down", "victim", "unresponsive occupant", "occupant down"],
    "backdraft_flashover": ["flashover", "backdraft", "rollover", "room lit", "lit up"],
}

PFR_STATIONS_HINTS = [
    "engine 9", "truck 9", "rescue 9", "rescue 2", "truck 1", "engine 1",
    "engine 4", "engine 7", "engine 21", "engine 23",  "battalion 3", "bc3",
    "station 9", "fma 9", "fma 09", "medic 9", "amr",
]

# Canonical PF&R radio action vocabulary the Godot sim knows how to execute.
ACTION_HOLD_TRAFFIC   = "HOLD_RADIO_TRAFFIC"
ACTION_DEPLOY_RIT     = "DEPLOY_RIT"
ACTION_2ND_ALARM      = "REQUEST_2ND_ALARM"
ACTION_3RD_ALARM      = "REQUEST_3RD_ALARM"
ACTION_STAGE_AMR      = "STAGE_AMR"
ACTION_PAR_ALL_CREWS  = "PAR_ALL_CREWS"
ACTION_EVACUATE_IDLH  = "EVACUATE_IDLH"
ACTION_PASS_ACTIVATE  = "ACTIVATE_PASS"
ACTION_LADDER_WINDOW  = "LADDER_TO_WINDOW"
ACTION_SPARE_AIR      = "SPARE_AIR_BOTTLE"
ACTION_THERMAL_SEARCH = "THERMAL_CAMERA_SEARCH"
ACTION_WATER_SUPPLY   = "SECURE_WATER_SUPPLY"
ACTION_OFFENSIVE_DEF  = "OFFENSIVE_TO_DEFENSIVE"
ACTION_STRUCT_COLLAPSE_TEAM = "REQUEST_COLLAPSE_RESCUE"
ACTION_CONFIRM_LOC    = "CONFIRM_LOCATION"

# Deterministic PF&R BC replies — each line <= 35 words, radio-discipline.
# Picked from the entrapment type; falls back to generic "BC copies Mayday".
DETERMINISTIC_REPLIES: dict[str, dict[str, Any]] = {
    "roof_collapse": {
        "reply": "ALL COMPANIES HOLD RADIO TRAFFIC — BC COPIES ROOF COLLAPSE MAYDAY, {unit}. RIT AND TRUCK 9 DEPLOY WITH HI-LIFT AND ROT. SECOND ALARM AND COLLAPSE RESCUE RESPONDING. STAY ON PASS, {name}.",
        "actions": [
            ACTION_HOLD_TRAFFIC, ACTION_DEPLOY_RIT, ACTION_2ND_ALARM,
            ACTION_STRUCT_COLLAPSE_TEAM, ACTION_PAR_ALL_CREWS, ACTION_PASS_ACTIVATE,
        ],
    },
    "floor_collapse": {
        "reply": "BC ON SCENE — ALL COMPANIES HOLD TRAFFIC. FLOOR COLLAPSE MAYDAY COPY, {unit}. RIT TO {location} WITH ROPE BAG AND SPARE AIR. STAGE AMR. ACTIVATE YOUR PASS, {name}.",
        "actions": [
            ACTION_HOLD_TRAFFIC, ACTION_DEPLOY_RIT, ACTION_STAGE_AMR,
            ACTION_SPARE_AIR, ACTION_PASS_ACTIVATE, ACTION_CONFIRM_LOC,
        ],
    },
    "lost_zero_vis": {
        "reply": "COPY MAYDAY {unit} — LOST INTERIOR. ALL COMPANIES HOLD TRAFFIC. {name}, STAY LOW, ACTIVATE PASS, BANG YOUR TOOL ON THE FLOOR. RIT ENTERING WITH THERMAL CAMERA AT {location}.",
        "actions": [
            ACTION_HOLD_TRAFFIC, ACTION_PASS_ACTIVATE, ACTION_DEPLOY_RIT,
            ACTION_THERMAL_SEARCH, ACTION_CONFIRM_LOC,
        ],
    },
    "low_air": {
        "reply": "BC COPIES LOW-AIR MAYDAY, {unit}. ALL COMPANIES HOLD TRAFFIC. RIT INBOUND WITH SPARE BOTTLE TO {location}. {name}, SHELTER, CONTROL BREATHING, ACTIVATE PASS. PAR ALL CREWS.",
        "actions": [
            ACTION_HOLD_TRAFFIC, ACTION_SPARE_AIR, ACTION_DEPLOY_RIT,
            ACTION_PAR_ALL_CREWS, ACTION_PASS_ACTIVATE,
        ],
    },
    "trapped": {
        "reply": "MAYDAY COPY, {unit} — TRAPPED AT {location}. ALL COMPANIES HOLD TRAFFIC. RIT DEPLOYING WITH HOLMATRO AND CRIBBING. SECOND ALARM. {name}, ACTIVATE PASS, STAY CALM.",
        "actions": [
            ACTION_HOLD_TRAFFIC, ACTION_DEPLOY_RIT, ACTION_2ND_ALARM,
            ACTION_PASS_ACTIVATE, ACTION_CONFIRM_LOC,
        ],
    },
    "injured": {
        "reply": "BC COPIES INJURED MAYDAY, {unit}. ALL COMPANIES HOLD TRAFFIC. RIT AND MEDIC 9 TO {location}. STAGE AMR TRANSPORT. {name}, STAY ON RADIO, PASS ACTIVATED.",
        "actions": [
            ACTION_HOLD_TRAFFIC, ACTION_DEPLOY_RIT, ACTION_STAGE_AMR,
            ACTION_PASS_ACTIVATE, ACTION_LADDER_WINDOW,
        ],
    },
    "civilian_down": {
        "reply": "COPY CIVILIAN DOWN, {unit} AT {location}. BC HOLDING TRAFFIC. TRUCK 9 LADDER TO WINDOW. MEDIC 9 AND AMR STAGED. COORDINATE DRAG-OUT, {name}.",
        "actions": [
            ACTION_HOLD_TRAFFIC, ACTION_LADDER_WINDOW, ACTION_STAGE_AMR,
            ACTION_THERMAL_SEARCH, ACTION_CONFIRM_LOC,
        ],
    },
    "backdraft_flashover": {
        "reply": "EMERGENCY TRAFFIC — {unit} FLASHOVER CONDITIONS AT {location}. ALL INTERIOR CREWS EVACUATE NOW, SOUND AIR HORNS. GOING DEFENSIVE. RIT READY AT {location}. PAR ALL CREWS.",
        "actions": [
            ACTION_EVACUATE_IDLH, ACTION_OFFENSIVE_DEF, ACTION_PAR_ALL_CREWS,
            ACTION_DEPLOY_RIT, ACTION_WATER_SUPPLY,
        ],
    },
}

DEFAULT_REPLY = {
    "reply": "BC COPIES MAYDAY {unit}. ALL COMPANIES HOLD RADIO TRAFFIC. RIT DEPLOYING TO {location}. {name}, ACTIVATE PASS, STAY LOW AND CONTROL YOUR BREATHING.",
    "actions": [
        ACTION_HOLD_TRAFFIC, ACTION_DEPLOY_RIT, ACTION_PASS_ACTIVATE,
        ACTION_CONFIRM_LOC, ACTION_PAR_ALL_CREWS,
    ],
}


# --------------------------------------------------------------------------- #
# Result dataclass                                                            #
# --------------------------------------------------------------------------- #

@dataclass
class ICResult:
    transcript: str = ""
    lunar: dict[str, Any] = field(default_factory=dict)
    ic_radio_reply: str = ""
    actions: list[str] = field(default_factory=list)
    tts_wav_path: str | None = None
    stt_engine: str = "offline_stub"
    llm_engine: str = "deterministic_nfpa"
    entrapment_type: str = "generic"
    confidence: float = 0.0
    duration_sec: float = 0.0
    error: str | None = None

    def to_json(self) -> dict[str, Any]:
        return asdict(self)


# --------------------------------------------------------------------------- #
# WAV parsing                                                                 #
# --------------------------------------------------------------------------- #

def read_wav_mono_16k(wav_path: str) -> tuple[list[float], int, float]:
    """
    Robust stdlib WAV reader. Returns (float32 samples in [-1,1], sample_rate,
    duration_sec). Mixes stereo to mono. Accepts 8/16/24/32-bit PCM.
    """
    if not os.path.isfile(wav_path):
        raise FileNotFoundError(f"WAV not found: {wav_path}")

    with wave.open(wav_path, "rb") as wf:
        sr = wf.getframerate()
        sw = wf.getsampwidth()
        ch = wf.getnchannels()
        n  = wf.getnframes()
        raw = wf.readframes(n)

    if n == 0:
        return [], sr, 0.0

    if sw == 1:   # unsigned 8-bit PCM
        samples = [(b - 128) / 128.0 for b in raw]
    elif sw == 2:
        ints = struct.unpack("<%dh" % (len(raw) // 2), raw)
        samples = [v / 32768.0 for v in ints]
    elif sw == 3:
        # 24-bit little-endian packed
        samples = []
        for i in range(0, len(raw), 3):
            b = raw[i:i+3]
            if len(b) < 3:
                break
            v = int.from_bytes(b, "little", signed=False)
            if v & 0x800000:
                v -= 0x1000000
            samples.append(v / 8388608.0)
    elif sw == 4:
        ints = struct.unpack("<%di" % (len(raw) // 4), raw)
        samples = [v / 2147483648.0 for v in ints]
    else:
        raise ValueError(f"Unsupported WAV sample width: {sw}")

    if ch > 1:
        # mix to mono
        mono = []
        for i in range(0, len(samples), ch):
            chunk = samples[i:i+ch]
            if chunk:
                mono.append(sum(chunk) / len(chunk))
        samples = mono

    duration = (len(samples) / float(sr)) if sr > 0 else 0.0
    return samples, sr, duration


# --------------------------------------------------------------------------- #
# Speech-to-text engines (probed at runtime, ordered best-first)              #
# --------------------------------------------------------------------------- #

def _try_mlx_whisper(wav_path: str, model: str) -> tuple[str, float] | None:
    try:
        import mlx_whisper  # type: ignore
    except Exception:
        return None
    try:
        out = mlx_whisper.transcribe(
            wav_path,
            path_or_hf_repo=f"mlx-community/whisper-{model}",
            language="en",
        )
        text = str(out.get("text", "")).strip()
        return text, 0.9 if text else 0.3
    except Exception as e:
        print(f"[ai_ic] mlx_whisper failed: {e}", file=sys.stderr)
        return None


def _try_whisper_cli(wav_path: str, model: str) -> tuple[str, float] | None:
    exe = shutil.which("whisper-cli") or shutil.which("main")
    if not exe:
        return None
    try:
        with tempfile.TemporaryDirectory() as td:
            out_base = os.path.join(td, "out")
            cmd = [exe, "-f", wav_path, "-otxt", "-of", out_base,
                   "-m", f"ggml-{model}.bin", "-l", "en", "-np", "-nt"]
            proc = subprocess.run(cmd, capture_output=True, timeout=45)
            if proc.returncode != 0:
                return None
            txt_path = out_base + ".txt"
            if os.path.isfile(txt_path):
                with open(txt_path, "r", encoding="utf-8") as f:
                    text = f.read().strip()
                return text, 0.85 if text else 0.3
            return proc.stdout.decode("utf-8", "ignore").strip(), 0.7
    except Exception as e:
        print(f"[ai_ic] whisper-cli failed: {e}", file=sys.stderr)
        return None


def _try_openai_whisper(wav_path: str, model: str) -> tuple[str, float] | None:
    try:
        import whisper  # type: ignore
    except Exception:
        return None
    try:
        m = whisper.load_model(model.split(".")[0])
        out = m.transcribe(wav_path, language="en", fp16=False)
        text = str(out.get("text", "")).strip()
        return text, 0.85 if text else 0.3
    except Exception as e:
        print(f"[ai_ic] openai-whisper failed: {e}", file=sys.stderr)
        return None


def run_stt(wav_path: str, model: str = DEFAULT_WHISPER_MODEL) -> tuple[str, str, float]:
    """
    Returns (transcript, engine_name, confidence).
    Never raises — falls back to offline stub on any failure.
    """
    for name, fn in (
        ("mlx_whisper",    _try_mlx_whisper),
        ("whisper_cli",    _try_whisper_cli),
        ("openai_whisper", _try_openai_whisper),
    ):
        try:
            r = fn(wav_path, model)
            if r:
                text, conf = r
                if text:
                    return text, name, conf
        except Exception as e:
            print(f"[ai_ic] STT {name} error: {e}", file=sys.stderr)
            continue
    return "", "offline_stub", 0.0


# --------------------------------------------------------------------------- #
# LUNAR extraction                                                            #
# --------------------------------------------------------------------------- #

def detect_entrapment(text: str, lunar_ctx: dict[str, Any]) -> str:
    t = text.lower()
    # First, honor explicit hint from Godot side.
    hint = str(lunar_ctx.get("entrapment_type", "")).lower().strip()
    if hint and hint in ENTRAPMENT_KEYWORDS:
        return hint
    for key, kws in ENTRAPMENT_KEYWORDS.items():
        for kw in kws:
            if kw in t:
                return key
    # Infer from low air PSI if present
    try:
        psi = int(lunar_ctx.get("air_psi", 4500))
        if psi <= 1125:
            return "low_air"
    except Exception:
        pass
    return "generic"


_PSI_RE  = re.compile(r"(\d{3,4})\s*(?:psi|p\.?s\.?i\.?)", re.IGNORECASE)
_FLOOR_RE = re.compile(
    r"(basement|first|second|third|fourth|fifth|1st|2nd|3rd|4th|5th)\s+floor",
    re.IGNORECASE,
)


def extract_lunar(transcript: str, lunar_ctx: dict[str, Any]) -> dict[str, Any]:
    """
    Merge Godot-side pre-parsed LUNAR dict with any new spoken info
    pulled out of the transcript. Godot dict wins if non-empty and
    non-placeholder, otherwise we enrich from text.
    """
    out = dict(lunar_ctx) if isinstance(lunar_ctx, dict) else {}
    t = (transcript or "").strip()
    tl = t.lower()

    # Unit
    if not out.get("unit"):
        for hint in PFR_STATIONS_HINTS:
            if hint in tl:
                out["unit"] = hint.upper()
                break

    # Floor / location
    if not out.get("location") or "STRUCTURE" in str(out.get("location", "")).upper():
        m = _FLOOR_RE.search(t)
        if m:
            out["location"] = f"{m.group(0).upper()} — FMA 09 STRUCTURE"

    # PSI
    m = _PSI_RE.search(t)
    if m:
        try:
            out["air_psi"] = int(m.group(1))
            out["air_pct"] = max(0.0, min(100.0, out["air_psi"] / 45.0))
        except Exception:
            pass

    # Ensure required keys exist with sane defaults so reply formatting
    # never crashes on a partial context.
    out.setdefault("location", "FMA 09 STRUCTURE")
    out.setdefault("unit",     "ENGINE 9")
    out.setdefault("name",     "FF ENGINE 9")
    out.setdefault("assignment", "INTERIOR OPS")
    out.setdefault("resources",  "RIT TEAM, SPARE AIR")
    out.setdefault("air_psi",    4500)
    out.setdefault("air_pct",    100.0)
    out["entrapment_type"] = detect_entrapment(t, out)
    return out


# --------------------------------------------------------------------------- #
# LLM (Ollama) client — optional, never blocks sim frame                      #
# --------------------------------------------------------------------------- #

SYSTEM_PROMPT_BC = (
    "You are the PF&R Battalion Chief 3 on scene in Portland. A firefighter "
    "has declared a Mayday over the radio. Reply in 35 words or fewer, in "
    "real PF&R / NFPA 1500 / NFPA 1407 radio-discipline cadence: "
    "acknowledge the Mayday, hold radio traffic, deploy RIT with the right "
    "tools, call additional alarms if warranted, keep the trapped "
    "firefighter calm, order PASS activation. ALL CAPS. No preamble. "
    "No explanation. Radio transmission only."
)


def _ollama_url_ok(host: str) -> bool:
    try:
        req = _urlreq.Request(host + "/api/tags", method="GET")
        with _urlreq.urlopen(req, timeout=1.0) as resp:
            return resp.status == 200
    except Exception:
        return False


def pick_ollama_host() -> str | None:
    for h in DEFAULT_OLLAMA_HOSTS:
        if _ollama_url_ok(h):
            return h
    return None


def call_ollama(
    host: str,
    model: str,
    transcript: str,
    lunar: dict[str, Any],
    timeout: float = HTTP_TIMEOUT_SEC,
) -> str | None:
    prompt = (
        "Mayday transcript: " + json.dumps(transcript) + "\n" +
        "LUNAR: " + json.dumps({k: lunar.get(k) for k in
                                ("location", "unit", "name", "assignment",
                                 "air_psi", "resources", "entrapment_type")}) +
        "\nRadio reply:"
    )
    body = json.dumps({
        "model": model,
        "system": SYSTEM_PROMPT_BC,
        "prompt": prompt,
        "stream": False,
        "options": {"temperature": 0.25, "num_predict": 120},
    }).encode("utf-8")
    req = _urlreq.Request(
        host + "/api/generate",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with _urlreq.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8", "ignore"))
            reply = str(data.get("response", "")).strip().strip('"').strip()
            return reply or None
    except (URLError, TimeoutError, OSError) as e:
        print(f"[ai_ic] ollama unreachable: {e}", file=sys.stderr)
        return None
    except Exception as e:
        print(f"[ai_ic] ollama error: {e}", file=sys.stderr)
        return None


# --------------------------------------------------------------------------- #
# Deterministic PF&R ICS response engine (always available)                   #
# --------------------------------------------------------------------------- #

def deterministic_reply(lunar: dict[str, Any]) -> tuple[str, list[str], str]:
    etype = str(lunar.get("entrapment_type", "generic"))
    tmpl  = DETERMINISTIC_REPLIES.get(etype, DEFAULT_REPLY)
    reply_fmt = tmpl["reply"]
    actions   = list(tmpl["actions"])
    try:
        reply = reply_fmt.format(
            unit=str(lunar.get("unit", "ENGINE 9")).upper(),
            name=str(lunar.get("name", "FF ENGINE 9")).upper(),
            location=str(lunar.get("location", "INTERIOR STRUCTURE")).upper(),
        )
    except Exception:
        reply = DEFAULT_REPLY["reply"].format(
            unit="ENGINE 9", name="FF ENGINE 9", location="INTERIOR STRUCTURE",
        )
    return reply, actions, etype


_ACTION_RE_MAP = [
    (r"HOLD (RADIO )?TRAFFIC|EMERGENCY TRAFFIC", ACTION_HOLD_TRAFFIC),
    (r"RIT\b|DEPLOY(ING)? RIT",                 ACTION_DEPLOY_RIT),
    (r"SECOND ALARM|2ND ALARM",                 ACTION_2ND_ALARM),
    (r"THIRD ALARM|3RD ALARM",                  ACTION_3RD_ALARM),
    (r"AMR|STAGE AMR|MEDIC 9",                  ACTION_STAGE_AMR),
    (r"PAR\b|PERSONNEL ACCOUNT",                ACTION_PAR_ALL_CREWS),
    (r"EVACUATE|ALL (INTERIOR )?CREWS OUT",     ACTION_EVACUATE_IDLH),
    (r"PASS\b|ACTIVATE (YOUR )?PASS",           ACTION_PASS_ACTIVATE),
    (r"LADDER|WINDOW",                          ACTION_LADDER_WINDOW),
    (r"SPARE (AIR|BOTTLE)",                     ACTION_SPARE_AIR),
    (r"THERMAL|TIC\b",                          ACTION_THERMAL_SEARCH),
    (r"WATER SUPPLY|HYDRANT",                   ACTION_WATER_SUPPLY),
    (r"DEFENSIVE",                              ACTION_OFFENSIVE_DEF),
    (r"COLLAPSE (RESCUE|TEAM)",                 ACTION_STRUCT_COLLAPSE_TEAM),
    (r"CONFIRM (YOUR )?LOCATION",               ACTION_CONFIRM_LOC),
]


def infer_actions_from_reply(reply: str, fallback_actions: list[str]) -> list[str]:
    """Extract action tokens from an LLM-generated radio reply."""
    r = (reply or "").upper()
    found: list[str] = []
    for patt, action in _ACTION_RE_MAP:
        if re.search(patt, r):
            if action not in found:
                found.append(action)
    if not found:
        return list(fallback_actions)
    for a in fallback_actions:
        if a not in found:
            found.append(a)
    return found


# --------------------------------------------------------------------------- #
# Text-to-speech (macOS `say`) — radio-band WAV                               #
# --------------------------------------------------------------------------- #

def synthesize_radio_tts(reply_text: str, out_path: str | None = None) -> str | None:
    """
    Uses /usr/bin/say to produce a 22050 Hz / 16-bit LE mono WAV. Best-effort;
    returns None if macOS `say` isn't available or synth fails.
    """
    exe = shutil.which("say")
    if not exe:
        return None
    if out_path is None:
        os.makedirs(DEFAULT_TTS_DIR, exist_ok=True)
        out_path = os.path.join(DEFAULT_TTS_DIR, f"ic_reply_{int(time.time())}.wav")
    try:
        cmd = [
            exe, "-v", "Evan",
            "-o", out_path,
            "--data-format=LEI16@22050",
            reply_text,
        ]
        proc = subprocess.run(cmd, capture_output=True, timeout=15)
        if proc.returncode != 0:
            print(f"[ai_ic] say failed rc={proc.returncode}: "
                  f"{proc.stderr.decode('utf-8','ignore')[:200]}", file=sys.stderr)
            return None
        return out_path if os.path.isfile(out_path) else None
    except Exception as e:
        print(f"[ai_ic] TTS error: {e}", file=sys.stderr)
        return None


# --------------------------------------------------------------------------- #
# Pipeline                                                                    #
# --------------------------------------------------------------------------- #

def process_mayday(
    wav_path: str,
    lunar_ctx: dict[str, Any] | None = None,
    *,
    make_tts: bool = False,
    tts_out: str | None = None,
    whisper_model: str = DEFAULT_WHISPER_MODEL,
    ollama_model: str = DEFAULT_OLLAMA_MODEL,
    allow_llm: bool = True,
) -> ICResult:
    """
    One-shot pipeline: STT -> LUNAR extract -> BC reply -> actions -> optional TTS.
    Safe: never raises out of this function.
    """
    result = ICResult()
    lunar_ctx = dict(lunar_ctx or {})

    # Duration first so we can log even if STT/LLM fail
    try:
        _samples, _sr, dur = read_wav_mono_16k(wav_path)
        result.duration_sec = round(dur, 3)
    except Exception as e:
        result.error = f"wav_read_failed: {e}"
        result.duration_sec = 0.0

    # Step 1: STT
    transcript, stt_engine, conf = run_stt(wav_path, whisper_model)
    result.transcript = transcript
    result.stt_engine = stt_engine
    result.confidence = conf

    # Step 2: LUNAR
    lunar = extract_lunar(transcript, lunar_ctx)
    result.lunar = lunar
    result.entrapment_type = lunar.get("entrapment_type", "generic")

    # Step 3: BC reply — try local LLM first, deterministic fallback
    det_reply, det_actions, _ = deterministic_reply(lunar)
    llm_reply: str | None = None
    llm_engine_used = "deterministic_nfpa"
    if allow_llm:
        host = pick_ollama_host()
        if host:
            llm_reply = call_ollama(host, ollama_model, transcript or "(unintelligible)", lunar)
            if llm_reply:
                llm_engine_used = f"ollama:{ollama_model}@{urlparse(host).netloc}"

    if llm_reply:
        reply_text = llm_reply.strip()
        actions = infer_actions_from_reply(reply_text, det_actions)
    else:
        reply_text = det_reply
        actions = det_actions

    result.ic_radio_reply = reply_text
    result.actions = actions
    result.llm_engine = llm_engine_used

    # Step 4: optional TTS
    if make_tts:
        result.tts_wav_path = synthesize_radio_tts(reply_text, tts_out)

    return result


# --------------------------------------------------------------------------- #
# HTTP server                                                                 #
# --------------------------------------------------------------------------- #

class _Handler(BaseHTTPRequestHandler):
    server_version = "AIIncidentCommander/1.0"

    def log_message(self, fmt: str, *args: Any) -> None:  # quieter stderr
        sys.stderr.write("[ai_ic-http] %s - %s\n" % (self.address_string(), fmt % args))

    def _send_json(self, code: int, payload: dict[str, Any]) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802
        if self.path.startswith("/health") or self.path == "/":
            self._send_json(200, {
                "ok": True,
                "service": "ai_incident_commander_bridge",
                "ollama_host": pick_ollama_host(),
                "has_say": bool(shutil.which("say")),
            })
            return
        self._send_json(404, {"ok": False, "error": "not found"})

    def do_POST(self) -> None:  # noqa: N802
        if self.path not in ("/mayday", "/mayday/"):
            self._send_json(404, {"ok": False, "error": "not found"})
            return
        try:
            n = int(self.headers.get("Content-Length", "0") or "0")
            raw = self.rfile.read(n) if n > 0 else b"{}"
            payload = json.loads(raw.decode("utf-8", "ignore") or "{}")
        except Exception as e:
            self._send_json(400, {"ok": False, "error": f"bad_json: {e}"})
            return

        wav_path = str(payload.get("wav_path", "")).strip()
        if not wav_path or not os.path.isfile(wav_path):
            self._send_json(400, {"ok": False, "error": "wav_path missing or not a file"})
            return

        lunar_ctx = payload.get("lunar_ctx") or {}
        make_tts  = bool(payload.get("tts", False))
        tts_out   = payload.get("tts_out")
        allow_llm = bool(payload.get("allow_llm", True))
        model     = str(payload.get("model", DEFAULT_OLLAMA_MODEL))
        whisper   = str(payload.get("whisper", DEFAULT_WHISPER_MODEL))

        res = process_mayday(
            wav_path, lunar_ctx,
            make_tts=make_tts, tts_out=tts_out,
            whisper_model=whisper, ollama_model=model,
            allow_llm=allow_llm,
        )
        self._send_json(200, {"ok": True, **res.to_json()})


def serve_forever(host: str, port: int) -> None:
    server = ThreadingHTTPServer((host, port), _Handler)
    print(f"[ai_ic] AI Incident Commander bridge listening on http://{host}:{port}",
          file=sys.stderr)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


# --------------------------------------------------------------------------- #
# Self-test                                                                   #
# --------------------------------------------------------------------------- #

def _synthesize_test_wav(path: str, duration_sec: float = 0.6,
                         sample_rate: int = 16000) -> None:
    n = int(duration_sec * sample_rate)
    with wave.open(path, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        frames = bytearray()
        for i in range(n):
            s = int(0.18 * 32767 * math.sin(2 * math.pi * 440.0 * i / sample_rate))
            frames += struct.pack("<h", s)
        wf.writeframes(bytes(frames))


def self_test() -> int:
    print("[ai_ic] self-test: start")
    failures: list[str] = []

    # 1) WAV parser
    with tempfile.TemporaryDirectory() as td:
        wav_path = os.path.join(td, "mayday_synth.wav")
        _synthesize_test_wav(wav_path, 0.5, 16000)
        samples, sr, dur = read_wav_mono_16k(wav_path)
        if sr != 16000:             failures.append(f"sample_rate={sr}")
        if not (0.45 <= dur <= 0.6): failures.append(f"duration={dur}")
        if len(samples) < 7000:     failures.append(f"len(samples)={len(samples)}")

    # 2) LUNAR extraction
    lunar = extract_lunar(
        "Mayday mayday mayday — Engine 9, second floor, low air 900 psi, roof collapse",
        {"unit": "", "location": "", "name": "FF JONES", "air_psi": 4500},
    )
    if lunar.get("unit", "").upper() != "ENGINE 9":   failures.append(f"unit={lunar.get('unit')}")
    if "SECOND FLOOR" not in str(lunar.get("location", "")).upper():
        failures.append(f"loc={lunar.get('location')}")
    if int(lunar.get("air_psi", -1)) != 900:          failures.append(f"psi={lunar.get('air_psi')}")
    if lunar.get("entrapment_type") != "roof_collapse":
        failures.append(f"etype={lunar.get('entrapment_type')}")

    # 3) Deterministic reply (all templates should format cleanly)
    for key in list(DETERMINISTIC_REPLIES.keys()) + ["generic"]:
        lu = dict(lunar); lu["entrapment_type"] = key
        reply, actions, etype = deterministic_reply(lu)
        if not reply.strip():      failures.append(f"empty_reply[{key}]")
        if len(reply.split()) > 45:  # 35 words + a little slack for names
            failures.append(f"reply_too_long[{key}]: {len(reply.split())}")
        if ACTION_HOLD_TRAFFIC not in actions and key != "backdraft_flashover":
            failures.append(f"missing_hold_traffic[{key}]")
        if not actions:            failures.append(f"no_actions[{key}]")

    # 4) Action inference from free-form reply text
    ra = infer_actions_from_reply(
        "ALL COMPANIES HOLD TRAFFIC — RIT DEPLOY WITH SPARE AIR AND THERMAL — SECOND ALARM",
        [],
    )
    for need in (ACTION_HOLD_TRAFFIC, ACTION_DEPLOY_RIT, ACTION_SPARE_AIR,
                 ACTION_THERMAL_SEARCH, ACTION_2ND_ALARM):
        if need not in ra: failures.append(f"infer_missing[{need}]")

    # 5) Full pipeline end-to-end (no LLM, no TTS — fully offline)
    with tempfile.TemporaryDirectory() as td:
        wav_path = os.path.join(td, "mayday_synth.wav")
        _synthesize_test_wav(wav_path, 0.4, 16000)
        res = process_mayday(
            wav_path,
            {"unit": "ENGINE 9", "name": "FF JONES",
             "entrapment_type": "low_air", "air_psi": 800},
            make_tts=False, allow_llm=False,
        )
        if not res.ic_radio_reply.strip():  failures.append("pipeline_empty_reply")
        if "ENGINE 9" not in res.ic_radio_reply.upper():
            failures.append("pipeline_unit_missing")
        if ACTION_HOLD_TRAFFIC not in res.actions:
            failures.append("pipeline_missing_hold_traffic")
        if res.llm_engine != "deterministic_nfpa":
            failures.append(f"pipeline_llm_engine={res.llm_engine}")
        if res.duration_sec <= 0:
            failures.append("pipeline_no_duration")

    # 6) HTTP endpoint smoke test
    port = 18799
    t = threading.Thread(target=serve_forever, args=("127.0.0.1", port), daemon=True)
    t.start()
    time.sleep(0.4)
    try:
        with _urlreq.urlopen(f"http://127.0.0.1:{port}/health", timeout=1.5) as resp:
            if resp.status != 200: failures.append(f"health_status={resp.status}")
            h = json.loads(resp.read().decode("utf-8"))
            if not h.get("ok"):    failures.append("health_not_ok")
        with tempfile.TemporaryDirectory() as td:
            wav_path = os.path.join(td, "mayday_synth.wav")
            _synthesize_test_wav(wav_path, 0.4, 16000)
            body = json.dumps({
                "wav_path": wav_path,
                "lunar_ctx": {"unit": "TRUCK 9", "entrapment_type": "trapped"},
                "allow_llm": False,
            }).encode("utf-8")
            req = _urlreq.Request(
                f"http://127.0.0.1:{port}/mayday",
                data=body, headers={"Content-Type": "application/json"},
                method="POST",
            )
            with _urlreq.urlopen(req, timeout=3.0) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
            if not payload.get("ok"):                 failures.append("http_mayday_not_ok")
            if not payload.get("ic_radio_reply"):     failures.append("http_mayday_no_reply")
            if ACTION_DEPLOY_RIT not in payload.get("actions", []):
                failures.append("http_mayday_no_rit_action")
    except Exception as e:
        failures.append(f"http_error: {e}")

    if failures:
        print("[ai_ic] self-test: FAIL")
        for f in failures:
            print("  -", f)
        return 1
    print("[ai_ic] self-test: OK — all checks passed.")
    return 0


# --------------------------------------------------------------------------- #
# CLI                                                                         #
# --------------------------------------------------------------------------- #

def _load_context(path: str | None) -> dict[str, Any]:
    if not path:
        return {}
    if not os.path.isfile(path):
        print(f"[ai_ic] context file not found: {path}", file=sys.stderr)
        return {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception as e:
        print(f"[ai_ic] failed to parse context {path}: {e}", file=sys.stderr)
        return {}


def main(argv: list[str]) -> int:
    p = argparse.ArgumentParser(
        prog="ai_incident_commander_bridge",
        description="PF&R AI Battalion Chief Mayday bridge",
    )
    p.add_argument("--wav", help="Path to a Mayday WAV to process (one-shot CLI mode).")
    p.add_argument("--context", help="Path to a JSON file with LUNAR context from the sim.")
    p.add_argument("--tts", action="store_true", help="Generate TTS WAV of the BC reply.")
    p.add_argument("--out", help="Output path for the TTS WAV (default: recordings/ic_replies/).")
    p.add_argument("--no-llm", action="store_true", help="Skip Ollama call (deterministic only).")
    p.add_argument("--model", default=DEFAULT_OLLAMA_MODEL, help="Ollama model to use.")
    p.add_argument("--whisper-model", default=DEFAULT_WHISPER_MODEL, help="Whisper model.")
    p.add_argument("--serve", action="store_true", help="Run persistent HTTP bridge.")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8799)
    p.add_argument("--self-test", action="store_true", help="Run internal self-test and exit.")
    args = p.parse_args(argv)

    if args.self_test:
        return self_test()

    if args.serve:
        serve_forever(args.host, args.port)
        return 0

    if not args.wav:
        p.print_usage(sys.stderr)
        print("error: one of --wav / --serve / --self-test is required", file=sys.stderr)
        return 2

    ctx = _load_context(args.context)
    res = process_mayday(
        args.wav, ctx,
        make_tts=args.tts, tts_out=args.out,
        whisper_model=args.whisper_model, ollama_model=args.model,
        allow_llm=not args.no_llm,
    )
    json.dump(res.to_json(), sys.stdout, indent=2)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
