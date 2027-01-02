class_name MaydayVoiceSystem
extends CanvasLayer
## V15F / BLUE CARD MAYDAY LUNAR + IMMEDIATE RIC RESCUE & PRIORITY CHANNEL LOCK:
##   - Live macOS Microphone Capture via Godot 4.8 AudioStreamMicrophone + AudioEffectCapture on a
##     dedicated muted "MaydayMic" bus (zero acoustic feedback!).
##   - Seamless fallback to SIMULATED PTT mode when running headless, without a mic, or if macOS
##     microphone permission is denied (never throws errors or crashes).
##   - Immediate Emergency Radio Priority Channel Lock ("ALL COMPANIES HOLD TRAFFIC") + immediate
##     automatic RIC (Rapid Intervention Crew) dispatch the instant a firefighter declares MAYDAY ([M])
##     OR falls through a collapsed roof/floor (auto-wired to RoofSoundingAndCollapse)!
##   - Clean structured LUNAR (Location, Unit, Name, Assignment, Resources) telemetry parsing with
##     completeness scoring and tailored RIC rescue kit recommendations.
##   - Clean anti-aliased downsample to 16,000 Hz 16-bit mono PCM saved as a standard RIFF WAV to
##     `user://mayday_recordings/mayday_<unix_time>.wav`.
##   - Non-blocking WorkerThreadPool transcription hook for local `mlx_whisper` / `whisper` CLI
##     (or pluggable custom AI command callback).

signal mayday_started(lunar_ctx: Dictionary)
signal mayday_audio_captured(wav_path: String, pcm_mono: PackedFloat32Array, sample_rate: int, lunar_ctx: Dictionary)
signal mayday_transcript_ready(transcript: String, lunar_parsed: Dictionary)
signal rit_dispatch_requested(pos: Vector3, lunar_ctx: Dictionary)
signal mayday_radio_callout(speaker: String, message: String)
signal priority_channel_changed(locked: bool, reason: String)
signal collapse_mayday_triggered(pos: Vector3, surface_type: String, lunar_ctx: Dictionary)
signal mayday_rescue_progress(phase: String, details: Dictionary)
signal mayday_cleared(summary: Dictionary)

enum RescuePhase {
	STANDBY = 0,
	MAYDAY_DECLARED = 1,
	RIT_DISPATCHED = 2,
	RIT_CONTACT_MADE = 3,
	RESCUE_CLEARED = 4,
}

const RESCUE_PHASE_NAMES := {
	RescuePhase.STANDBY: "STANDBY",
	RescuePhase.MAYDAY_DECLARED: "MAYDAY_DECLARED",
	RescuePhase.RIT_DISPATCHED: "RIT_DISPATCHED",
	RescuePhase.RIT_CONTACT_MADE: "RIT_CONTACT_MADE",
	RescuePhase.RESCUE_CLEARED: "RESCUE_CLEARED",
}

const LOW_AIR_MAYDAY_PCT: float = 15.0
const LOW_AIR_RESET_PCT: float = 22.0
const DEFAULT_TAC_CHANNEL: String = "TAC-2"
const AUTO_TRIGGER_POLL_SEC: float = 0.25
const RIT_CONTACT_AUTO_CLEAR_SEC: float = 4.5

const MIC_BUS_NAME: String = "MaydayMic"
const TARGET_SAMPLE_RATE: int = 16000
const RECORDING_DIR: String = "user://mayday_recordings"
const MAX_RECORD_SEC: float = 12.0
const MIN_SPEECH_BEFORE_SILENCE_STOP_SEC: float = 1.2
const SILENCE_AUTO_STOP_SEC: float = 2.5
const VAD_SPEECH_THRESHOLD_DB: float = -38.0
const VAD_HANGOVER_SEC: float = 0.22
const MIC_FALLBACK_TIMEOUT_SEC: float = 0.65
const WAVEFORM_BAR_COUNT: int = 24
const MAX_PCM_SAMPLES: int = TARGET_SAMPLE_RATE * 13

# Layout calibrated for 1600x960 (and clamped dynamically for smaller viewports):
# Clears Dispatch Banner (y <= 144), Top-Left Telemetry (x <= 380), Top-Right Checklist (x >= 1250),
# Tactical Minimap & FLIR TIC PIP (y >= 598), and Bottom Keybar (y >= 906).
# Width 564, top y=110 — compact auto-sized card (NO full-viewport bottom stretch).
const OVERLAY_WIDTH: float = 564.0
const OVERLAY_TOP_Y: float = 110.0
const OVERLAY_SIDE_MARGIN: float = 16.0
const OVERLAY_MAX_HEIGHT: float = 360.0

# HDR-2D safe colors (all channels <= 0.98 so bloom never clips readability)
const COL_BG := Color(0.055, 0.032, 0.036, 0.92)
const COL_INNER_BG := Color(0.038, 0.014, 0.020, 0.88)
const COL_HEADER_BG := Color(0.42, 0.06, 0.08, 0.92)
const COL_BORDER := Color(0.95, 0.24, 0.22, 0.78)
const COL_CRIMSON := Color(0.96, 0.24, 0.22, 0.98)
const COL_AMBER := Color(0.97, 0.74, 0.24, 0.98)
const COL_EMERALD := Color(0.28, 0.90, 0.56, 0.98)
const COL_CYAN := Color(0.32, 0.86, 0.96, 0.98)
const COL_TEXT := Color(0.95, 0.96, 0.98, 0.98)
const COL_MUTED := Color(0.75, 0.79, 0.85, 0.90)

const CHIEF_C4_SPEAKER: String = "BATTALION 4 (C4)"
const CHIEF_C4_PRIORITY_LOCK_MSG: String = "ALL COMPANIES ON TAC-2, HOLD TRAFFIC FOR MAYDAY! Battalion 4 copies Mayday Engine 9 — RIT deployed immediately!"
const CHIEF_C4_MAYDAY_ACK: String = "ALL COMPANIES ON TAC-2, HOLD TRAFFIC FOR MAYDAY! Battalion 4 copies your LUNAR — RIT en route to your location!"
const CHIEF_C4_COLLAPSE_MSG: String = "ALL COMPANIES ON TAC-2, HOLD TRAFFIC FOR MAYDAY — FIREFIGHTER THROUGH THE %s! Battalion 4 deploying RIT immediately with irons, cribbing & spare air!"
const CHIEF_C4_LOW_AIR_MSG: String = "ALL COMPANIES ON TAC-2, HOLD TRAFFIC FOR MAYDAY — ENGINE 9 CRITICAL LOW SCBA AIR (<15%)! Battalion 4 deploying RIT with UAC transfill air pack immediately!"
const CHIEF_C4_PASS_MSG: String = "ALL COMPANIES ON TAC-2, HOLD TRAFFIC FOR MAYDAY — FULL PASS ALARM ACTIVATED ON ENGINE 9! Battalion 4 deploying RIT with TIC and irons immediately!"
const CHIEF_C4_ENTANGLEMENT_MSG: String = "ALL COMPANIES ON TAC-2, HOLD TRAFFIC FOR MAYDAY — ENGINE 9 FIREFIGHTER ENTANGLED / TRAPPED! Battalion 4 deploying RIT with cable cutters and breaching irons!"
const CHIEF_C4_RIT_CONTACT_MSG: String = "Battalion 4 on TAC-2 — RIT reports visual and physical contact with Engine 9 firefighter, transfill air connected, escorting to egress!"
const CHIEF_C4_CLEAR_MSG: String = "ALL COMPANIES ON TAC-2 — MAYDAY CLEARED, FIREFIGHTER ACCOUNTED FOR & PAR CONFIRMED. Resume normal tactical traffic."

const LUNAR_LOCATION_TOKENS: PackedStringArray = [
	"first floor", "1st floor", "second floor", "2nd floor", "third floor", "3rd floor",
	"division 1", "division 2", "division 3", "floor", "roof", "basement", "attic",
	"stairwell", "stairs", "hallway", "bedroom", "closet", "kitchen", "living room",
	"bathroom", "garage", "lobby", "porch", "alpha", "bravo", "charlie", "delta", "division",
]
const LUNAR_UNIT_TOKENS: PackedStringArray = [
	"engine 9", "engine nine", "engine 1", "engine 7", "truck 1", "truck 7", "truck 9",
	"ladder 1", "squad 1", "chief 4", "chief c4", "battalion 4", "medic 309", "amr 309", "ric", "rit",
]
const LUNAR_NAME_TOKENS: PackedStringArray = [
	"lindholm", "reyes", "brooks", "cole", "vance",
]
const LUNAR_ASSIGNMENT_TOKENS: PackedStringArray = [
	"primary search", "secondary search", "search", "ves", "fire attack", "attack line",
	"vertical vent", "ventilation", "vent", "roof ops", "roof", "overhaul", "backup line",
	"hydrant", "water supply", "ric", "rit", "triage",
]
const LUNAR_HAZARD_TOKENS: PackedStringArray = [
	"trapped", "low air", "out of air", "vibralert", "fell", "fall", "collapse", "collapsed", "pinned",
	"lost", "disoriented", "injured", "down", "flashover", "backdraft", "entangled", "pass", "mayday",
]
const LUNAR_ACTION_TOKENS: PackedStringArray = [
	"copy", "rit", "ric", "help", "air", "transfill", "ladder", "hose", "water", "thermal", "evac", "breach", "irons",
]
const WHISPER_CANDIDATE_PATHS: PackedStringArray = [
	"/opt/homebrew/bin/mlx_whisper",
	"/usr/local/bin/mlx_whisper",
	"/opt/homebrew/bin/whisper-cli",
	"/usr/local/bin/whisper-cli",
	"/opt/homebrew/bin/whisper",
	"/usr/local/bin/whisper",
]

var world_data: WorldData = null
var boec_radio: Node = null
var custom_transcriber: Callable = Callable()
var allow_external_whisper_cli: bool = true
var auto_safety_triggers_enabled: bool = true

# Audio pipeline
var _mic_bus_idx: int = -1
var _capture_effect: AudioEffectCapture = null
var _mic_player: AudioStreamPlayer = null
var _tone_player: AudioStreamPlayer = null
var _emergency_chirp_wav: AudioStreamWAV = null
var _mic_hardware_available: bool = false
var _simulated_ptt_mode: bool = false
var _mic_received_any_frame: bool = false
var _mic_zero_frame_timer: float = 0.0

# Recording, Priority Channel & RIC Dispatch state
var _mayday_active: bool = false
var _recording: bool = false
var _rit_dispatched: bool = false
var _rit_dispatched_session: int = -1
var _priority_channel_locked: bool = false
var _priority_channel_reason: String = ""
var _active_tac_channel: String = DEFAULT_TAC_CHANNEL
var _rescue_phase: int = RescuePhase.STANDBY
var _rit_contact_elapsed_sec: float = 0.0
var _mayday_elapsed_sec: float = 0.0
var _last_lunar_transmission: String = ""
var _last_trigger_source: String = ""
var _auto_poll_accum: float = 0.0
var _low_air_latched: bool = false
var _pass_alarm_latched: bool = false
var _overlay_shown: bool = false
var _hud_visible: bool = true
var _session_seq: int = 0
var _file_seq: int = 0
var _record_elapsed_sec: float = 0.0
var _speech_accum_sec: float = 0.0
var _silence_after_speech_sec: float = 0.0
var _current_rms_01: float = 0.0
var _current_db: float = -96.0
var _vad_peak_db: float = -96.0
var _vad_speaking: bool = false
var _vad_hold_timer: float = 0.0
var _blink_t: float = 0.0

# Captured 16 kHz mono PCM & waveform visualization buffers
var _pcm_16k: PackedFloat32Array = PackedFloat32Array()
var _wave_bars: PackedFloat32Array = PackedFloat32Array()
var _wave_peaks: PackedFloat32Array = PackedFloat32Array()
var _active_lunar_ctx: Dictionary = {}
var _last_wav_path: String = ""
var _last_duration_sec: float = 0.0
var _last_transcript: String = ""
var _last_lunar_parsed: Dictionary = {}
var _stop_reason: String = ""

# Sibling auto-hooks (roof collapse, PASS alarm, low SCBA air, RIT rescue, ICS command, debrief)
var _collapse_hooked: bool = false
var _pass_hooked: bool = false
var _rit_hooked: bool = false
var _entangle_hooked: bool = false
var _roof_sounding_ref: Node = null
var _cmd_orders_ref: Node = null
var _turnout_ref: Node = null
var _crewmates_ref: Node = null
var _c4_fleet_ref: Node = null
var _fire_ref: Node = null
var _player_ref: Node3D = null
var _debrief_ref: Node = null

# Async WorkerThreadPool tracking (reaped cleanly so zero threads leak on exit)
var _worker_task_ids: Array[int] = []

# HUD controls
var _root_control: Control = null
var _card_panel: PanelContainer = null
var _title_label: Label = null
var _status_pill_panel: PanelContainer = null
var _status_pill_style: StyleBoxFlat = null
var _status_pill_label: Label = null
var _timer_label: Label = null
var _waveform_canvas: Control = null
var _vu_label: Label = null
var _lunar_labels: Dictionary = {}
var _transcript_label: Label = null
var _footer_label: Label = null


func _init() -> void:
	layer = 22
	_wave_bars.resize(WAVEFORM_BAR_COUNT)
	_wave_peaks.resize(WAVEFORM_BAR_COUNT)
	_clear_waveform_bars()


func _ready() -> void:
	name = "MaydayVoiceSystem"
	layer = 22
	_ensure_mic_pipeline()
	_ensure_safety_hooks()
	_build_hud()
	_refresh_overlay_visibility()
	var vp := get_viewport()
	if vp != null and not vp.size_changed.is_connected(_layout_overlay):
		vp.size_changed.connect(_layout_overlay)


func _exit_tree() -> void:
	_stop_mic_stream()
	_wait_all_worker_tasks()


func setup(wd: WorldData = null, boec_radio_ref: Node = null) -> void:
	world_data = wd
	boec_radio = boec_radio_ref
	_ensure_mic_pipeline()
	_ensure_safety_hooks()
	if _root_control == null and is_inside_tree():
		_build_hud()
	_refresh_overlay_visibility()


func set_auto_mayday_enabled(enabled: bool) -> void:
	auto_safety_triggers_enabled = enabled


func get_rescue_phase() -> String:
	return str(RESCUE_PHASE_NAMES.get(_rescue_phase, "STANDBY"))


func get_lunar_transmission_text() -> String:
	return _last_lunar_transmission


func set_custom_transcriber(cb: Callable) -> void:
	custom_transcriber = cb


func is_mayday_active() -> bool:
	return _mayday_active


func is_recording() -> bool:
	return _recording


func is_priority_channel_locked() -> bool:
	return _priority_channel_locked


func set_hud_visible(vis: bool) -> void:
	_hud_visible = vis
	_refresh_overlay_visibility()


func dismiss_overlay() -> void:
	if _recording:
		return
	_overlay_shown = false
	_refresh_overlay_visibility()


## Clears active MAYDAY state and releases the Emergency Radio Priority Channel back to normal ops.
func clear_mayday_and_release_channel(reason: String = "MAYDAY CLEARED — PAR CONFIRMED") -> void:
	var was_locked := _priority_channel_locked
	var was_active := _mayday_active
	var tac := _resolve_tac_channel()
	var summary := {
		"reason": reason,
		"tac_channel": tac,
		"trigger_source": _last_trigger_source,
		"elapsed_sec": _mayday_elapsed_sec,
		"lunar": _active_lunar_ctx.duplicate(true),
		"rescue_phase": "RESCUE_CLEARED",
	}
	_rescue_phase = RescuePhase.RESCUE_CLEARED
	_priority_channel_locked = false
	_priority_channel_reason = ""
	if is_instance_valid(boec_radio) and boec_radio.has_method("set_mayday_priority_lock"):
		boec_radio.call("set_mayday_priority_lock", false, tac, reason)
	_sync_debrief_mayday_telemetry(true)
	if was_locked or was_active:
		var clear_msg := CHIEF_C4_CLEAR_MSG.replace("TAC-2", tac)
		priority_channel_changed.emit(false, reason)
		mayday_rescue_progress.emit("RESCUE_CLEARED", summary)
		mayday_radio_callout.emit(CHIEF_C4_SPEAKER, clear_msg)
		if is_instance_valid(boec_radio) and boec_radio.has_method("announce_tactical_transmission"):
			boec_radio.announce_tactical_transmission("CHIEF_C4", clear_msg, CHIEF_C4_SPEAKER)
		mayday_cleared.emit(summary)
	reset_mayday()


## Records RIT physical contact with the downed/trapped firefighter (auto-called via pfr_crewmates.rit_contact_made).
func mark_rit_contact(rescuers: int = 2, pos: Vector3 = Vector3.INF) -> void:
	if not _mayday_active:
		return
	if _rescue_phase >= RescuePhase.RIT_CONTACT_MADE:
		return
	_rescue_phase = RescuePhase.RIT_CONTACT_MADE
	_rit_contact_elapsed_sec = 0.0
	var tac := _resolve_tac_channel()
	var msg := CHIEF_C4_RIT_CONTACT_MSG.replace("TAC-2", tac)
	mayday_rescue_progress.emit("RIT_CONTACT_MADE", {
		"rescuers": rescuers,
		"pos": pos if pos.is_finite() else _active_lunar_ctx.get("pos", Vector3.ZERO),
		"tac_channel": tac,
		"elapsed_sec": _mayday_elapsed_sec,
	})
	mayday_radio_callout.emit(CHIEF_C4_SPEAKER, msg)
	if is_instance_valid(boec_radio) and boec_radio.has_method("queue_tactical_transmission"):
		boec_radio.call("queue_tactical_transmission", "CHIEF_C4", msg, CHIEF_C4_SPEAKER, 3)
	elif is_instance_valid(boec_radio) and boec_radio.has_method("announce_tactical_transmission"):
		boec_radio.announce_tactical_transmission("CHIEF_C4", msg, CHIEF_C4_SPEAKER)
	if _transcript_label != null:
		_transcript_label.text = "RIT CONTACT MADE (%d) — TRANSFILL AIR CONNECTED · ESCORTING TO EGRESS" % rescuers
		_transcript_label.add_theme_color_override("font_color", COL_EMERALD)
	_update_hud_dynamic()


## Marks the Mayday rescue completely cleared, confirms PAR, and releases TAC-2 back to normal ops.
func mark_rescue_cleared(reason: String = "RIT EXTRICATION COMPLETE — PAR CONFIRMED") -> Dictionary:
	var summary := {
		"reason": reason,
		"tac_channel": _resolve_tac_channel(),
		"trigger_source": _last_trigger_source,
		"elapsed_sec": _mayday_elapsed_sec,
		"lunar": _active_lunar_ctx.duplicate(true),
		"rescue_phase": "RESCUE_CLEARED",
	}
	clear_mayday_and_release_channel(reason)
	return summary


func reset_mayday() -> void:
	_session_seq += 1
	_stop_mic_stream()
	var was_locked := _priority_channel_locked
	var tac := _active_tac_channel
	_mayday_active = false
	_recording = false
	_rit_dispatched = false
	_rit_dispatched_session = -1
	_priority_channel_locked = false
	_priority_channel_reason = ""
	_rescue_phase = RescuePhase.STANDBY
	_rit_contact_elapsed_sec = 0.0
	_mayday_elapsed_sec = 0.0
	_last_lunar_transmission = ""
	_last_trigger_source = ""
	_low_air_latched = false
	_pass_alarm_latched = false
	_overlay_shown = false
	_record_elapsed_sec = 0.0
	_speech_accum_sec = 0.0
	_silence_after_speech_sec = 0.0
	_current_rms_01 = 0.0
	_current_db = -96.0
	_vad_peak_db = -96.0
	_vad_speaking = false
	_vad_hold_timer = 0.0
	_mic_received_any_frame = false
	_mic_zero_frame_timer = 0.0
	_pcm_16k = PackedFloat32Array()
	_active_lunar_ctx = {}
	_last_wav_path = ""
	_last_duration_sec = 0.0
	_last_transcript = ""
	_last_lunar_parsed = {}
	_stop_reason = ""
	_clear_waveform_bars()
	_refresh_overlay_visibility()
	if is_instance_valid(boec_radio) and boec_radio.has_method("set_mayday_priority_lock"):
		boec_radio.call("set_mayday_priority_lock", false, tac, "reset")
	if was_locked:
		priority_channel_changed.emit(false, "reset")


func get_structured_lunar() -> Dictionary:
	if not _last_lunar_parsed.is_empty():
		return _last_lunar_parsed.duplicate(true)
	if not _active_lunar_ctx.is_empty():
		return parse_lunar_tokens(_last_transcript, _active_lunar_ctx)
	return {}


func get_mayday_state() -> Dictionary:
	return {
		"mayday_active": _mayday_active,
		"is_mayday_active": _mayday_active,
		"recording": _recording,
		"is_recording": _recording,
		"rit_dispatched": _rit_dispatched,
		"rit_contact_made": _rescue_phase >= RescuePhase.RIT_CONTACT_MADE,
		"rescue_cleared": _rescue_phase == RescuePhase.RESCUE_CLEARED,
		"rescue_phase": get_rescue_phase(),
		"trigger_source": _last_trigger_source,
		"tac_channel": _active_tac_channel,
		"lunar_transmission": _last_lunar_transmission,
		"priority_channel_locked": _priority_channel_locked,
		"priority_channel_reason": _priority_channel_reason,
		"overlay_shown": _overlay_shown and _hud_visible,
		"simulated_ptt": _simulated_ptt_mode,
		"mic_hardware_available": _mic_hardware_available,
		"record_elapsed_sec": _record_elapsed_sec,
		"speech_accum_sec": _speech_accum_sec,
		"vad_speaking": _vad_speaking,
		"vad_peak_db": _vad_peak_db,
		"current_db": _current_db,
		"current_rms_01": _current_rms_01,
		"sample_rate": TARGET_SAMPLE_RATE,
		"captured_samples": _pcm_16k.size(),
		"last_wav_path": _last_wav_path,
		"last_duration_sec": _last_duration_sec,
		"last_transcript": _last_transcript,
		"last_lunar_parsed": _last_lunar_parsed.duplicate(true),
		"lunar_ctx": _active_lunar_ctx.duplicate(true),
		"stop_reason": _stop_reason,
	}


## Formats a canonical NFPA 1407 / PF&R LUNAR emergency transmission string.
static func format_lunar_transmission(ctx: Dictionary, tac_channel: String = DEFAULT_TAC_CHANNEL) -> String:
	var loc := String(ctx.get("location", "INTERIOR STRUCTURE — FMA 09"))
	var unit := String(ctx.get("unit", "ENGINE 9"))
	var ff_name := String(ctx.get("name", "FF ENGINE 9"))
	var assign := String(ctx.get("assignment", "INTERIOR FIRE ATTACK"))
	var air_psi := int(ctx.get("air_psi", 4500))
	var air_pct := float(ctx.get("air_pct", clampf(float(air_psi) / 45.0, 0.0, 100.0)))
	var resources := String(ctx.get("resources", "RIT TEAM, THERMAL CAMERA, SPARE SCBA AIR"))
	return "MAYDAY, MAYDAY, MAYDAY! %s to Battalion 4 on %s — Location: %s; Unit: %s; Name: %s; Assignment: %s (SCBA %d PSI / %.0f%%); Resources needed: %s!" % [
		unit, tac_channel, loc, unit, ff_name, assign, air_psi, air_pct, resources
	]


## Press [M] once -> DECLARES MAYDAY, locks TAC-2 priority channel, transmits LUNAR, dispatches RIT IMMEDIATELY, and opens live mic recording.
## Press [M] again while recording -> IMMEDIATELY ends transmission, saves WAV, and runs structured LUNAR STT hook.
func trigger_or_toggle_mayday(lunar_ctx: Dictionary = {}) -> void:
	_ensure_mic_pipeline()
	_ensure_safety_hooks()
	if _recording:
		if not lunar_ctx.is_empty():
			_active_lunar_ctx = _normalize_lunar_ctx(lunar_ctx, _active_lunar_ctx)
		finish_mayday_transmission("manual_toggle")
		return
	var ctx := lunar_ctx.duplicate(true)
	if not ctx.has("trigger_source"):
		ctx["trigger_source"] = "MANUAL_MAYDAY_KEY"
	_start_mayday_recording(ctx)


## Automatic NFPA 1407 low SCBA air (<15%) LUNAR Mayday trigger.
func trigger_low_air_mayday(pos: Vector3, air_psi: float = 630.0, air_pct: float = -1.0, extra_ctx: Dictionary = {}) -> Dictionary:
	_ensure_mic_pipeline()
	_ensure_safety_hooks()
	var pct := clampf(air_pct if air_pct >= 0.0 else (air_psi / 45.0), 0.0, 100.0)
	var psi_i := clampi(int(round(air_psi)), 0, 4500)
	var ctx := extra_ctx.duplicate(true)
	ctx["pos"] = pos
	ctx["air_psi"] = psi_i
	ctx["air_pct"] = pct
	ctx["trigger_source"] = "LOW_SCBA_AIR"
	ctx["urgency"] = "CRITICAL"
	if not ctx.has("resources") or String(ctx.get("resources", "")).is_empty():
		ctx["resources"] = "IMMEDIATE RIT RESCUE, UAC TRANSFILL AIR PACK, FLIR K65 TIC"
	if not ctx.has("assignment") or String(ctx.get("assignment", "")).is_empty():
		ctx["assignment"] = "INTERIOR FIRE ATTACK — LOW AIR EMERGENCY (<15%)"
	var tac := _resolve_tac_channel()
	var c4_msg := CHIEF_C4_LOW_AIR_MSG.replace("TAC-2", tac)
	if _recording:
		_active_lunar_ctx = _normalize_lunar_ctx(ctx, _active_lunar_ctx)
		_refresh_lunar_hud_fields()
		_lock_priority_channel("LOW_SCBA_AIR", c4_msg)
		_dispatch_ric_immediately(pos, _active_lunar_ctx, "LOW_SCBA_AIR", true)
	else:
		_start_mayday_recording(ctx, c4_msg)
	return _active_lunar_ctx.duplicate(true)


## Automatic NFPA 1407 / NFPA 1982 PASS full-alarm LUNAR Mayday trigger.
func trigger_pass_alarm_mayday(pos: Vector3, extra_ctx: Dictionary = {}) -> Dictionary:
	_ensure_mic_pipeline()
	_ensure_safety_hooks()
	var air_psi := _read_live_scba_psi(4500)
	var ctx := extra_ctx.duplicate(true)
	ctx["pos"] = pos
	if not ctx.has("air_psi"):
		ctx["air_psi"] = air_psi
		ctx["air_pct"] = clampf(float(air_psi) / 45.0, 0.0, 100.0)
	ctx["trigger_source"] = "PASS_FULL_ALARM"
	ctx["urgency"] = "CRITICAL"
	if not ctx.has("resources") or String(ctx.get("resources", "")).is_empty():
		ctx["resources"] = "IMMEDIATE RIT RESCUE, FLIR K65 TIC, SPARE SCBA AIR, STOKES BASKET"
	if not ctx.has("assignment") or String(ctx.get("assignment", "")).is_empty():
		ctx["assignment"] = "DOWNED / MOTIONLESS FIREFIGHTER — PASS FULL ALARM"
	var tac := _resolve_tac_channel()
	var c4_msg := CHIEF_C4_PASS_MSG.replace("TAC-2", tac)
	if _recording:
		_active_lunar_ctx = _normalize_lunar_ctx(ctx, _active_lunar_ctx)
		_refresh_lunar_hud_fields()
		_lock_priority_channel("PASS_FULL_ALARM", c4_msg)
		_dispatch_ric_immediately(pos, _active_lunar_ctx, "PASS_FULL_ALARM", true)
	else:
		_start_mayday_recording(ctx, c4_msg)
	return _active_lunar_ctx.duplicate(true)


## Automatic NFPA 1407 wire/debris entanglement or entrapment LUNAR Mayday trigger.
func trigger_entanglement_mayday(pos: Vector3, hazard_desc: String = "WIRE / DEBRIS ENTANGLEMENT", extra_ctx: Dictionary = {}) -> Dictionary:
	_ensure_mic_pipeline()
	_ensure_safety_hooks()
	var air_psi := _read_live_scba_psi(4500)
	var ctx := extra_ctx.duplicate(true)
	ctx["pos"] = pos
	if not ctx.has("air_psi"):
		ctx["air_psi"] = air_psi
		ctx["air_pct"] = clampf(float(air_psi) / 45.0, 0.0, 100.0)
	ctx["trigger_source"] = "ENTANGLEMENT_TRAP"
	ctx["hazard_desc"] = hazard_desc
	ctx["urgency"] = "CRITICAL"
	if not ctx.has("resources") or String(ctx.get("resources", "")).is_empty():
		ctx["resources"] = "IMMEDIATE RIT RESCUE, CABLE CUTTERS, BREACHING IRONS, UAC TRANSFILL AIR"
	if not ctx.has("assignment") or String(ctx.get("assignment", "")).is_empty():
		ctx["assignment"] = "INTERIOR OPS — TRAPPED (%s)" % hazard_desc.to_upper()
	var tac := _resolve_tac_channel()
	var c4_msg := CHIEF_C4_ENTANGLEMENT_MSG.replace("TAC-2", tac)
	if _recording:
		_active_lunar_ctx = _normalize_lunar_ctx(ctx, _active_lunar_ctx)
		_refresh_lunar_hud_fields()
		_lock_priority_channel("ENTANGLEMENT_TRAP", c4_msg)
		_dispatch_ric_immediately(pos, _active_lunar_ctx, "ENTANGLEMENT_TRAP", true)
	else:
		_start_mayday_recording(ctx, c4_msg)
	return _active_lunar_ctx.duplicate(true)


## Unified convenience dispatcher for low_air / pass_alarm / entanglement / collapse / manual triggers.
func trigger_mayday_for_reason(trigger_kind: String, pos: Vector3, extra_ctx: Dictionary = {}) -> Dictionary:
	var k := trigger_kind.strip_edges().to_lower().replace("-", "_").replace(" ", "_")
	match k:
		"low_air", "low_scba_air", "scba_low_air":
			return trigger_low_air_mayday(pos, float(extra_ctx.get("air_psi", 630.0)), float(extra_ctx.get("air_pct", -1.0)), extra_ctx)
		"pass", "pass_alarm", "pass_full_alarm":
			return trigger_pass_alarm_mayday(pos, extra_ctx)
		"entanglement", "entangled", "trapped", "entanglement_trap":
			return trigger_entanglement_mayday(pos, str(extra_ctx.get("hazard_desc", "WIRE / DEBRIS ENTANGLEMENT")), extra_ctx)
		"collapse", "structural_collapse", "roof_collapse", "floor_collapse":
			return trigger_collapse_mayday(pos, str(extra_ctx.get("surface_type", "roof")), str(extra_ctx.get("building_id", "")), float(extra_ctx.get("drop_m", 2.9)))
		_:
			var ctx := extra_ctx.duplicate(true)
			ctx["pos"] = pos
			ctx["trigger_source"] = "MANUAL_MAYDAY_KEY"
			trigger_or_toggle_mayday(ctx)
			return _active_lunar_ctx.duplicate(true)


## Automatic structural collapse MAYDAY: fires immediately when a firefighter falls through a compromised roof/floor!
## Locks Emergency Radio Priority Channel, populates CRITICAL LUNAR telemetry, dispatches RIC immediately, and opens mic.
func trigger_collapse_mayday(pos: Vector3, surface_type: String = "roof", building_id: String = "", drop_m: float = 2.9) -> Dictionary:
	_ensure_mic_pipeline()
	var surf_upper := surface_type.strip_edges().to_upper()
	if surf_upper.is_empty():
		surf_upper = "ROOF"
	var air_psi := _read_live_scba_psi(4500)
	var tac := _resolve_tac_channel()

	var street_tag := ""
	if world_data != null:
		street_tag = " — %s" % world_data.find_nearest_street(pos.x, pos.z).to_upper()
	var loc_str := "%s COLLAPSE FALL-THROUGH (%.1f m DROP)%s" % [surf_upper, drop_m, street_tag]
	var ctx := {
		"pos": pos,
		"location": loc_str,
		"unit": "ENGINE 9",
		"name": "FF ENGINE 9",
		"assignment": "VERTICAL VENTILATION / ROOF OPS" if surf_upper == "ROOF" else "INTERIOR STRUCTURAL OPS",
		"air_psi": air_psi,
		"air_pct": clampf(float(air_psi) / 45.0, 0.0, 100.0),
		"resources": "IMMEDIATE RIT RESCUE, BREACHING IRONS, CRIBBING, STOKES BASKET, SPARE SCBA AIR",
		"trigger_source": "STRUCTURAL_COLLAPSE",
		"surface_type": surface_type,
		"building_id": building_id,
		"drop_m": drop_m,
		"urgency": "CRITICAL",
	}

	_debrief_ref = _find_sibling(_debrief_ref, "record_tactical_telemetry")
	if is_instance_valid(_debrief_ref):
		_debrief_ref.call("record_tactical_telemetry", "roof_collapse_fall", true)

	var collapse_msg := (CHIEF_C4_COLLAPSE_MSG % surf_upper).replace("TAC-2", tac)
	if _recording:
		_active_lunar_ctx = _normalize_lunar_ctx(ctx, _active_lunar_ctx)
		_refresh_lunar_hud_fields()
		_lock_priority_channel("STRUCTURAL %s COLLAPSE" % surf_upper, collapse_msg)
		_dispatch_ric_immediately(pos, _active_lunar_ctx, "STRUCTURAL %s COLLAPSE" % surf_upper, true)
	else:
		_start_mayday_recording(ctx, collapse_msg)

	collapse_mayday_triggered.emit(pos, surface_type, _active_lunar_ctx.duplicate(true))
	return _active_lunar_ctx.duplicate(true)


## Completes an active Mayday transmission immediately (also called on [M] toggle, VAD silence, or 12s timeout).
func finish_mayday_transmission(reason: String = "manual") -> void:
	if not _recording:
		return
	_finish_recording(reason)


## Injects mono float PCM (-1..1) directly into the live recording pipeline (for automated verification,
## network voice replay, or simulated mic sources).
func inject_pcm_samples(samples: PackedFloat32Array, sample_rate: int = TARGET_SAMPLE_RATE) -> void:
	if not _recording or samples.is_empty():
		return
	var sr := sample_rate if sample_rate > 0 else TARGET_SAMPLE_RATE
	_mic_received_any_frame = true
	_simulated_ptt_mode = false
	_ingest_pcm_chunk(samples, sr)


# =============================================================================
# SIBLING AUTO-HOOKS (COLLAPSE / PASS ALARM / LOW SCBA AIR / ENTANGLEMENT / RIT)
# =============================================================================

func _find_sibling(known: Node, method: String) -> Node:
	if is_instance_valid(known):
		return known
	if get_parent() != null:
		for ch in get_parent().get_children():
			if ch != self and ch.has_method(method):
				return ch
	return null


func _resolve_tac_channel() -> String:
	if is_instance_valid(boec_radio) and boec_radio.has_method("get_active_tactical_channel"):
		var ch := str(boec_radio.call("get_active_tactical_channel")).strip_edges()
		if not ch.is_empty():
			_active_tac_channel = ch
			return ch
	return _active_tac_channel if not _active_tac_channel.is_empty() else DEFAULT_TAC_CHANNEL


func _read_live_scba_psi(fallback_psi: int = 4500) -> int:
	_turnout_ref = _find_sibling(_turnout_ref, "get_scba_pass_telemetry")
	if is_instance_valid(_turnout_ref):
		var scba: Dictionary = _turnout_ref.call("get_scba_pass_telemetry")
		return clampi(int(round(float(scba.get("air_psi", float(fallback_psi))))), 0, 4500)
	return fallback_psi


func _get_actor_world_pos() -> Vector3:
	if not is_instance_valid(_player_ref) and get_parent() != null:
		var p: Variant = get_parent().get("player")
		if is_instance_valid(p) and p is Node3D:
			_player_ref = p as Node3D
	if is_instance_valid(_player_ref):
		return _player_ref.global_position
	return Vector3.ZERO


func _ensure_safety_hooks() -> void:
	_ensure_collapse_hook()
	if get_parent() == null:
		return
	if not _pass_hooked or not is_instance_valid(_turnout_ref):
		_turnout_ref = _find_sibling(_turnout_ref, "get_scba_pass_telemetry")
		if is_instance_valid(_turnout_ref) and _turnout_ref.has_signal("pass_full_alarm_triggered"):
			var cb_pass := Callable(self, "_on_pass_full_alarm_triggered")
			if not _turnout_ref.is_connected("pass_full_alarm_triggered", cb_pass):
				_turnout_ref.connect("pass_full_alarm_triggered", cb_pass)
			_pass_hooked = true
	if not _rit_hooked or not is_instance_valid(_crewmates_ref):
		_crewmates_ref = _find_sibling(_crewmates_ref, "deploy_rit_rescue")
		if is_instance_valid(_crewmates_ref) and _crewmates_ref.has_signal("rit_contact_made"):
			var cb_rit := Callable(self, "_on_rit_contact_made")
			if not _crewmates_ref.is_connected("rit_contact_made", cb_rit):
				_crewmates_ref.connect("rit_contact_made", cb_rit)
			_rit_hooked = true
	if not _entangle_hooked:
		for ch in get_parent().get_children():
			if ch == self:
				continue
			for sig_name: String in ["firefighter_entangled", "firefighter_trapped", "entanglement_triggered"]:
				if ch.has_signal(sig_name):
					var cb_ent := Callable(self, "_on_entanglement_detected")
					if not ch.is_connected(sig_name, cb_ent):
						ch.connect(sig_name, cb_ent)
					_entangle_hooked = true


func _ensure_collapse_hook() -> void:
	if _collapse_hooked and is_instance_valid(_roof_sounding_ref):
		return
	if get_parent() == null:
		return
	for ch in get_parent().get_children():
		if ch != self and ch.has_signal("firefighter_fell_through"):
			_roof_sounding_ref = ch
			var cb := Callable(self, "_on_structural_collapse_fall_through")
			if not ch.is_connected("firefighter_fell_through", cb):
				ch.connect("firefighter_fell_through", cb)
			_collapse_hooked = true
			return


func _on_structural_collapse_fall_through(pos: Vector3, surface_type: String, building_id: String, drop_m: float) -> void:
	trigger_collapse_mayday(pos, surface_type, building_id, drop_m)


func _on_pass_full_alarm_triggered(pos: Vector3) -> void:
	if not auto_safety_triggers_enabled or _pass_alarm_latched:
		return
	_pass_alarm_latched = true
	trigger_pass_alarm_mayday(pos)


func _on_entanglement_detected(pos: Vector3, hazard_desc: String = "WIRE / DEBRIS ENTANGLEMENT") -> void:
	if not auto_safety_triggers_enabled:
		return
	trigger_entanglement_mayday(pos, hazard_desc)


func _on_rit_contact_made(pos: Vector3, rescuers: int) -> void:
	mark_rit_contact(rescuers, pos)


func _poll_auto_mayday_triggers(dt: float) -> void:
	_auto_poll_accum += dt
	if _auto_poll_accum < AUTO_TRIGGER_POLL_SEC:
		return
	var step_dt := _auto_poll_accum
	_auto_poll_accum = 0.0

	if not is_instance_valid(_turnout_ref):
		_turnout_ref = _find_sibling(_turnout_ref, "get_scba_pass_telemetry")
	if not is_instance_valid(_turnout_ref):
		return
	var scba: Dictionary = _turnout_ref.call("get_scba_pass_telemetry")
	var air_psi := float(scba.get("air_psi", 4500.0))
	var air_pct := clampf(float(scba.get("air_pct", air_psi / 45.0)), 0.0, 100.0)
	var on_air := bool(scba.get("is_on_air", _turnout_ref.get("is_on_air") == true))
	var pass_name := str(scba.get("pass_state_name", "ARMED")).to_upper()

	# Reset latches cleanly after bottle refill / PASS reset
	if air_pct >= LOW_AIR_RESET_PCT:
		_low_air_latched = false
	if not ("FULL" in pass_name):
		_pass_alarm_latched = false

	# Rescue clearance monitoring after RIT contact is established
	if _mayday_active and _rescue_phase == RescuePhase.RIT_CONTACT_MADE:
		_rit_contact_elapsed_sec += step_dt
		var air_restored := air_pct >= 50.0
		var pass_ok := not ("FULL" in pass_name)
		var out_of_danger := _rit_contact_elapsed_sec >= RIT_CONTACT_AUTO_CLEAR_SEC
		if not is_instance_valid(_fire_ref):
			_fire_ref = _find_sibling(_fire_ref, "get_fire_center")
		if is_instance_valid(_fire_ref) and _fire_ref.has_method("get_fire_center"):
			var fpos := _fire_ref.call("get_fire_center") as Vector3
			if _get_actor_world_pos().distance_to(fpos) >= 14.0 and _rit_contact_elapsed_sec >= 1.5:
				out_of_danger = true
		if air_restored and pass_ok and out_of_danger:
			mark_rescue_cleared("RIT TRANSFILL & EGRESS CONFIRMED — PAR ACCOUNTED")
			return

	if not auto_safety_triggers_enabled:
		return

	# Auto-trigger 1: Low SCBA Air (< 15%) while on air -> full NFPA 1407 LUNAR Mayday!
	if on_air and air_pct < LOW_AIR_MAYDAY_PCT and not _low_air_latched and not _mayday_active:
		_low_air_latched = true
		trigger_low_air_mayday(_get_actor_world_pos(), air_psi, air_pct)
		return

	# Auto-trigger 2: PASS Full Alarm active (telemetry fallback if signal wasn't connected yet)
	if "FULL" in pass_name and not _pass_alarm_latched and not _mayday_active:
		_pass_alarm_latched = true
		trigger_pass_alarm_mayday(_get_actor_world_pos())


func _sync_debrief_mayday_telemetry(cleared: bool) -> void:
	_debrief_ref = _find_sibling(_debrief_ref, "record_tactical_telemetry")
	if not is_instance_valid(_debrief_ref):
		return
	_debrief_ref.call("record_tactical_telemetry", "mayday_triggered", true)
	_debrief_ref.call("record_tactical_telemetry", "mayday_cleared", cleared)
	_debrief_ref.call("record_tactical_telemetry", "mayday_trigger_source", _last_trigger_source)
	var lunar_ok := (
		not String(_active_lunar_ctx.get("location", "")).is_empty()
		and not String(_active_lunar_ctx.get("unit", "")).is_empty()
		and not String(_active_lunar_ctx.get("name", "")).is_empty()
		and not String(_active_lunar_ctx.get("assignment", "")).is_empty()
		and not String(_active_lunar_ctx.get("resources", "")).is_empty()
	)
	_debrief_ref.call("record_tactical_telemetry", "mayday_lunar_complete", lunar_ok)


func _lock_priority_channel(reason: String, announcement: String) -> void:
	var tac := _resolve_tac_channel()
	var changed := not _priority_channel_locked or _priority_channel_reason != reason
	_priority_channel_locked = true
	_priority_channel_reason = reason
	_last_trigger_source = reason
	var resolved_ann := announcement.replace("TAC-2", tac)
	var lunar_tx := format_lunar_transmission(_active_lunar_ctx, tac)
	_last_lunar_transmission = lunar_tx

	# Preempt routine radio traffic immediately and lock TAC-2 for emergency MAYDAY traffic
	if is_instance_valid(boec_radio):
		if boec_radio.has_method("stop_radio"):
			boec_radio.call("stop_radio")
		if boec_radio.has_method("set_mayday_priority_lock"):
			boec_radio.call("set_mayday_priority_lock", true, tac, reason)
		if boec_radio.has_method("queue_tactical_transmission"):
			boec_radio.call("queue_tactical_transmission", "ENGINE9_OFFICER", lunar_tx, "ENGINE 9 (MAYDAY)", 3)
			boec_radio.call("queue_tactical_transmission", "CHIEF_C4", resolved_ann, CHIEF_C4_SPEAKER, 3)
		elif boec_radio.has_method("announce_tactical_transmission"):
			boec_radio.announce_tactical_transmission("CHIEF_C4", resolved_ann, CHIEF_C4_SPEAKER)
	mayday_radio_callout.emit(CHIEF_C4_SPEAKER, resolved_ann)
	_sync_debrief_mayday_telemetry(false)
	if changed:
		priority_channel_changed.emit(true, reason)


func _dispatch_ric_immediately(pos: Vector3, ctx: Dictionary, reason: String, force_retarget: bool = false) -> void:
	if _rit_dispatched and _rit_dispatched_session == _session_seq and not force_retarget:
		return
	_rit_dispatched = true
	_rit_dispatched_session = _session_seq
	if _rescue_phase < RescuePhase.RIT_DISPATCHED:
		_rescue_phase = RescuePhase.RIT_DISPATCHED
	var ctx_copy := ctx.duplicate(true)
	ctx_copy["priority_channel_locked"] = _priority_channel_locked
	ctx_copy["tac_channel"] = _resolve_tac_channel()
	ctx_copy["lunar_transmission"] = _last_lunar_transmission
	rit_dispatch_requested.emit(pos, ctx_copy)
	mayday_rescue_progress.emit("RIT_DISPATCHED", {
		"pos": pos,
		"reason": reason,
		"tac_channel": _active_tac_channel,
		"lunar": ctx_copy,
	})
	# Sync with Blue Card IncidentCommandOrders so RIC status & PAR board reflect immediate dispatch
	_cmd_orders_ref = _find_sibling(_cmd_orders_ref, "deploy_ric")
	if is_instance_valid(_cmd_orders_ref) and _cmd_orders_ref.has_method("deploy_ric"):
		if not bool(_cmd_orders_ref.get("_ric_deployed")) or force_retarget:
			_cmd_orders_ref.call("deploy_ric", pos, "MAYDAY — %s" % reason)
	# Ensure Battalion 4 command mode is activated even if main.gd signal isn't attached
	_c4_fleet_ref = _find_sibling(_c4_fleet_ref, "set_mayday_command_mode")
	if is_instance_valid(_c4_fleet_ref) and _c4_fleet_ref.has_method("set_mayday_command_mode"):
		_c4_fleet_ref.call("set_mayday_command_mode", true, pos)


# =============================================================================
# INPUT & PER-FRAME UPDATE
# =============================================================================

func _unhandled_input(event: InputEvent) -> void:
	if not _overlay_shown or _recording:
		return
	if event is InputEventKey:
		var kev := event as InputEventKey
		if kev.pressed and not kev.echo and kev.keycode == KEY_ESCAPE:
			dismiss_overlay()
			var vp := get_viewport()
			if vp != null:
				vp.set_input_as_handled()


func _process(delta: float) -> void:
	_reap_completed_worker_tasks()
	if not _collapse_hooked or not _pass_hooked or not _rit_hooked:
		_ensure_safety_hooks()
	_poll_auto_mayday_triggers(delta)
	if _mayday_active:
		_mayday_elapsed_sec += delta
	if not _overlay_shown and not _recording:
		return
	_blink_t += delta

	if _recording:
		_record_elapsed_sec += delta
		var got_live_audio := _poll_mic_capture()
		if not got_live_audio:
			if not _mic_received_any_frame:
				_mic_zero_frame_timer += delta
				if not _mic_hardware_available or _mic_zero_frame_timer >= MIC_FALLBACK_TIMEOUT_SEC:
					_simulated_ptt_mode = true
			_decay_waveform_bars(delta)
			if _simulated_ptt_mode:
				_animate_simulated_carrier_bars(_blink_t)
			_vad_hold_timer = maxf(0.0, _vad_hold_timer - delta)
			if _vad_hold_timer <= 0.0:
				_vad_speaking = false
				_current_rms_01 = lerpf(_current_rms_01, 0.0, 1.0 - exp(-10.0 * delta))
				_current_db = lerpf(_current_db, -96.0, 1.0 - exp(-6.0 * delta))

		if _vad_speaking:
			_speech_accum_sec += delta
			_silence_after_speech_sec = 0.0
		elif _speech_accum_sec >= MIN_SPEECH_BEFORE_SILENCE_STOP_SEC:
			_silence_after_speech_sec += delta
			if _silence_after_speech_sec >= SILENCE_AUTO_STOP_SEC:
				_finish_recording("vad_silence")
				return

		if _record_elapsed_sec >= MAX_RECORD_SEC:
			_finish_recording("max_duration")
			return
	else:
		_decay_waveform_bars(delta)

	_update_hud_dynamic()


# =============================================================================
# MICROPHONE PIPELINE (GODOT 4.8 AudioStreamMicrophone + AudioEffectCapture)
# =============================================================================

func _ensure_mic_pipeline() -> void:
	var idx := AudioServer.get_bus_index(MIC_BUS_NAME)
	if idx == -1:
		AudioServer.add_bus()
		idx = AudioServer.bus_count - 1
		AudioServer.set_bus_name(idx, MIC_BUS_NAME)
	_mic_bus_idx = idx
	# Mute output to Master so live microphone input NEVER feeds back into speakers!
	AudioServer.set_bus_mute(_mic_bus_idx, true)

	_capture_effect = null
	var eff_count := AudioServer.get_bus_effect_count(_mic_bus_idx)
	for i in range(eff_count):
		var eff := AudioServer.get_bus_effect(_mic_bus_idx, i)
		if eff is AudioEffectCapture:
			_capture_effect = eff as AudioEffectCapture
			break
	if _capture_effect == null:
		_capture_effect = AudioEffectCapture.new()
		_capture_effect.buffer_length = 2.0
		AudioServer.add_bus_effect(_mic_bus_idx, _capture_effect, 0)

	if _mic_player == null or not is_instance_valid(_mic_player):
		_mic_player = AudioStreamPlayer.new()
		_mic_player.name = "MaydayMicInputPlayer"
		_mic_player.bus = MIC_BUS_NAME
		_mic_player.stream = AudioStreamMicrophone.new()
		add_child(_mic_player)

	if _tone_player == null or not is_instance_valid(_tone_player):
		_tone_player = AudioStreamPlayer.new()
		_tone_player.name = "MaydayEmergencyTonePlayer"
		_tone_player.bus = "Master"
		_tone_player.volume_db = -8.0
		add_child(_tone_player)
		_emergency_chirp_wav = _bake_emergency_button_chirp()

	var driver := AudioServer.get_driver_name()
	var devices := AudioServer.get_input_device_list()
	var input_enabled := bool(ProjectSettings.get_setting("audio/driver/enable_input", false))
	_mic_hardware_available = (
		input_enabled
		and driver != "Dummy"
		and DisplayServer.get_name() != "headless"
		and not devices.is_empty()
	)


func _start_mic_stream() -> void:
	_ensure_mic_pipeline()
	if _capture_effect != null:
		_capture_effect.clear_buffer()
	_mic_received_any_frame = false
	_mic_zero_frame_timer = 0.0
	_simulated_ptt_mode = not _mic_hardware_available
	if _mic_hardware_available and is_instance_valid(_mic_player) and _mic_player.is_inside_tree():
		if not _mic_player.playing:
			_mic_player.play()


func _stop_mic_stream() -> void:
	if is_instance_valid(_mic_player) and _mic_player.playing:
		_mic_player.stop()
	if _capture_effect != null:
		_capture_effect.clear_buffer()


func _poll_mic_capture() -> bool:
	if not _mic_hardware_available or _capture_effect == null:
		return false
	var avail := _capture_effect.get_frames_available()
	if avail <= 0:
		return false
	var stereo: PackedVector2Array = _capture_effect.get_buffer(avail)
	if stereo.is_empty():
		return false
	var mono := PackedFloat32Array()
	mono.resize(stereo.size())
	var peak := 0.0
	for i in range(stereo.size()):
		var f := stereo[i]
		var s := 0.5 * (f.x + f.y)
		mono[i] = s
		peak = maxf(peak, absf(s))
	if peak <= 1e-6 and not _mic_received_any_frame:
		return false
	_mic_received_any_frame = true
	_simulated_ptt_mode = false
	_ingest_pcm_chunk(mono, int(round(AudioServer.get_mix_rate())))
	return true


func _ingest_pcm_chunk(mono: PackedFloat32Array, src_rate: int) -> void:
	if mono.is_empty():
		return
	# 1. RMS VU & Voice Activity Detection
	var sum_sq := 0.0
	var peak := 0.0
	for i in range(mono.size()):
		var s := mono[i]
		sum_sq += s * s
		var a := absf(s)
		if a > peak:
			peak = a
	var rms := sqrt(sum_sq / float(mono.size()))
	var db := _linear_to_db_safe(rms)
	var peak_db := _linear_to_db_safe(peak)
	_current_rms_01 = clampf(rms * 3.2, 0.0, 1.0)
	_current_db = db
	if peak_db > _vad_peak_db:
		_vad_peak_db = peak_db
	var is_voice := db >= VAD_SPEECH_THRESHOLD_DB or peak_db >= (VAD_SPEECH_THRESHOLD_DB + 6.0)
	if is_voice:
		_vad_speaking = true
		_vad_hold_timer = VAD_HANGOVER_SEC
		var chunk_sec := float(mono.size()) / float(maxi(src_rate, 1))
		if chunk_sec > 0.15:
			_speech_accum_sec += chunk_sec
			_silence_after_speech_sec = 0.0
	elif _vad_hold_timer <= 0.0:
		_vad_speaking = false

	# 2. Update 24-bar live voice waveform spectrum/envelope
	_update_waveform_from_pcm(mono)

	# 3. Anti-aliased downsample to 16,000 Hz mono & append to recording buffer
	var downsampled := _downsample_to_16k(mono, src_rate)
	var room := MAX_PCM_SAMPLES - _pcm_16k.size()
	if room > 0 and not downsampled.is_empty():
		if downsampled.size() <= room:
			_pcm_16k.append_array(downsampled)
		else:
			_pcm_16k.append_array(downsampled.slice(0, room))


func _update_waveform_from_pcm(mono: PackedFloat32Array) -> void:
	var n := mono.size()
	if n <= 0:
		return
	# Partition into 24 overlapping slices and blend subtle harmonic tilt for lively broadcast voice bars
	var span := maxi(1, n / WAVEFORM_BAR_COUNT)
	for b in range(WAVEFORM_BAR_COUNT):
		var start_i := mini(n - 1, (b * n) / WAVEFORM_BAR_COUNT)
		var end_i := mini(n, start_i + maxi(span, 4))
		var e_sq := 0.0
		var prev := mono[start_i]
		var hf_diff := 0.0
		var cnt := maxi(1, end_i - start_i)
		for i in range(start_i, end_i):
			var v := mono[i]
			e_sq += v * v
			hf_diff += absf(v - prev)
			prev = v
		var bar_rms := sqrt(e_sq / float(cnt))
		var bar_hf := (hf_diff / float(cnt)) * 0.65
		var center_weight := 0.68 + 0.32 * sin(PI * (float(b) + 0.5) / float(WAVEFORM_BAR_COUNT))
		var level := clampf((bar_rms * 3.4 + bar_hf * 1.1) * center_weight, 0.0, 1.0)
		_wave_bars[b] = maxf(level, lerpf(_wave_bars[b], level, 0.55))
		_wave_peaks[b] = maxf(_wave_peaks[b], _wave_bars[b])


func _decay_waveform_bars(delta: float) -> void:
	var bar_k := exp(-10.0 * delta)
	var peak_k := exp(-3.0 * delta)
	for b in range(WAVEFORM_BAR_COUNT):
		_wave_bars[b] *= bar_k
		if _wave_bars[b] < 0.005:
			_wave_bars[b] = 0.0
		_wave_peaks[b] = maxf(_wave_bars[b], _wave_peaks[b] * peak_k)


func _animate_simulated_carrier_bars(t: float) -> void:
	for b in range(WAVEFORM_BAR_COUNT):
		var u := (float(b) + 0.5) / float(WAVEFORM_BAR_COUNT)
		var env := sin(PI * u)
		var carrier := 0.10 + 0.14 * absf(sin(t * 5.2 + float(b) * 0.42)) * absf(cos(t * 2.3 - float(b) * 0.19))
		_wave_bars[b] = maxf(_wave_bars[b], carrier * env)
		_wave_peaks[b] = maxf(_wave_peaks[b], _wave_bars[b])


func _clear_waveform_bars() -> void:
	for b in range(WAVEFORM_BAR_COUNT):
		_wave_bars[b] = 0.0
		_wave_peaks[b] = 0.0


static func _linear_to_db_safe(amp: float) -> float:
	if amp <= 1e-6:
		return -96.0
	return clampf(20.0 * (log(amp) / log(10.0)), -96.0, 0.0)


static func _downsample_to_16k(mono: PackedFloat32Array, src_rate: int) -> PackedFloat32Array:
	if mono.is_empty():
		return PackedFloat32Array()
	if src_rate <= 0 or src_rate == TARGET_SAMPLE_RATE:
		return mono.duplicate()
	var n_src := mono.size()
	var ratio := float(src_rate) / float(TARGET_SAMPLE_RATE)
	var n_out := maxi(1, int(floor(float(n_src) / ratio)))
	var out := PackedFloat32Array()
	out.resize(n_out)
	if src_rate > TARGET_SAMPLE_RATE and n_src >= 3:
		# Lightweight 3-tap low-pass filter before linear interpolation to reduce decimation aliasing
		var filtered := PackedFloat32Array()
		filtered.resize(n_src)
		filtered[0] = 0.75 * mono[0] + 0.25 * mono[1]
		for i in range(1, n_src - 1):
			filtered[i] = 0.25 * mono[i - 1] + 0.50 * mono[i] + 0.25 * mono[i + 1]
		filtered[n_src - 1] = 0.25 * mono[n_src - 2] + 0.75 * mono[n_src - 1]
		for o in range(n_out):
			var pos := float(o) * ratio
			var i0 := mini(int(pos), n_src - 1)
			var i1 := mini(i0 + 1, n_src - 1)
			var frac := pos - float(i0)
			out[o] = lerpf(filtered[i0], filtered[i1], frac)
	else:
		for o in range(n_out):
			var pos := float(o) * ratio
			var i0 := mini(int(pos), n_src - 1)
			var i1 := mini(i0 + 1, n_src - 1)
			var frac := pos - float(i0)
			out[o] = lerpf(mono[i0], mono[i1], frac)
	return out


# =============================================================================
# MAYDAY / LUNAR WORKFLOW, IMMEDIATE RIC & WAV RECORDING
# =============================================================================

func _start_mayday_recording(lunar_ctx: Dictionary, priority_msg: String = CHIEF_C4_PRIORITY_LOCK_MSG) -> void:
	_session_seq += 1
	_active_lunar_ctx = _normalize_lunar_ctx(lunar_ctx)
	_mayday_active = true
	_recording = true
	_rit_dispatched = false
	_rit_dispatched_session = -1
	_rescue_phase = RescuePhase.MAYDAY_DECLARED
	_rit_contact_elapsed_sec = 0.0
	_mayday_elapsed_sec = 0.0
	_overlay_shown = true
	_record_elapsed_sec = 0.0
	_speech_accum_sec = 0.0
	_silence_after_speech_sec = 0.0
	_current_rms_01 = 0.0
	_current_db = -96.0
	_vad_peak_db = -96.0
	_vad_speaking = false
	_vad_hold_timer = 0.0
	_last_wav_path = ""
	_last_duration_sec = 0.0
	_last_transcript = ""
	_last_lunar_parsed = {}
	_stop_reason = ""
	_pcm_16k = PackedFloat32Array()
	_clear_waveform_bars()

	_start_mic_stream()
	_play_emergency_chirp()

	# IMMEDIATE Emergency Radio Priority Channel Lock + Automatic RIC Dispatch on MAYDAY declaration!
	var trig_reason := String(_active_lunar_ctx.get("trigger_source", "MAYDAY_KEY"))
	_lock_priority_channel(trig_reason, priority_msg)
	var pos: Vector3 = _active_lunar_ctx.get("pos", Vector3.ZERO) as Vector3
	_dispatch_ric_immediately(pos, _active_lunar_ctx, trig_reason, false)

	_refresh_lunar_hud_fields()
	_refresh_overlay_visibility()
	_update_hud_dynamic()
	mayday_started.emit(_active_lunar_ctx.duplicate(true))


func _finish_recording(reason: String) -> void:
	_recording = false
	_stop_reason = reason
	_stop_mic_stream()

	# If running in SIMULATED PTT or ended instantaneously with 0 mic frames, synthesize a valid
	# brief 16 kHz radio carrier/squelch PCM clip so WAV storage and downstream hooks always work cleanly.
	if _pcm_16k.is_empty():
		_pcm_16k = _synthesize_simulated_ptt_pcm(0.6)
	var duration_sec := maxf(_record_elapsed_sec, float(_pcm_16k.size()) / float(TARGET_SAMPLE_RATE))
	_last_duration_sec = duration_sec

	var wav_path := _save_mayday_wav(_pcm_16k)
	_last_wav_path = wav_path
	var ctx_copy := _active_lunar_ctx.duplicate(true)
	ctx_copy["wav_path"] = wav_path
	ctx_copy["duration_sec"] = duration_sec
	ctx_copy["simulated_ptt"] = _simulated_ptt_mode
	ctx_copy["vad_peak_db"] = _vad_peak_db
	ctx_copy["stop_reason"] = reason
	ctx_copy["priority_channel_locked"] = _priority_channel_locked
	_active_lunar_ctx = ctx_copy

	var pos: Vector3 = ctx_copy.get("pos", Vector3.ZERO) as Vector3
	var tac := _resolve_tac_channel()
	var ack_msg := CHIEF_C4_MAYDAY_ACK.replace("TAC-2", tac)
	_last_lunar_transmission = format_lunar_transmission(ctx_copy, tac)
	ctx_copy["tac_channel"] = tac
	ctx_copy["lunar_transmission"] = _last_lunar_transmission
	_active_lunar_ctx = ctx_copy
	# Emit audio capture and ensure RIT is dispatched (no-op duplicate guard if already dispatched at start)
	mayday_audio_captured.emit(wav_path, _pcm_16k, TARGET_SAMPLE_RATE, ctx_copy.duplicate(true))
	if not _rit_dispatched or _rit_dispatched_session != _session_seq:
		_dispatch_ric_immediately(pos, ctx_copy, reason, false)
	mayday_radio_callout.emit(CHIEF_C4_SPEAKER, ack_msg)
	if is_instance_valid(boec_radio):
		if boec_radio.has_method("queue_tactical_transmission"):
			boec_radio.call("queue_tactical_transmission", "CHIEF_C4", ack_msg, CHIEF_C4_SPEAKER, 3)
		elif boec_radio.has_method("announce_tactical_transmission"):
			boec_radio.announce_tactical_transmission("CHIEF_C4", ack_msg, CHIEF_C4_SPEAKER)

	if _transcript_label != null:
		_transcript_label.text = "%s LOCKED · RIT EN ROUTE — Parsing LUNAR (%.1fs WAV)..." % [tac, duration_sec]
		_transcript_label.add_theme_color_override("font_color", COL_AMBER)
	_update_hud_dynamic()

	# Spawn non-blocking WorkerThreadPool transcription / structured LUNAR command parser hook
	_launch_transcription_worker(_session_seq, wav_path, duration_sec, ctx_copy.duplicate(true))


func _normalize_lunar_ctx(raw: Dictionary, fallback: Dictionary = {}) -> Dictionary:
	var merged := fallback.duplicate(true)
	for k in raw.keys():
		merged[k] = raw[k]

	var pos := Vector3.ZERO
	var raw_pos: Variant = merged.get("pos", merged.get("position", Vector3.ZERO))
	if raw_pos is Vector3:
		pos = raw_pos
	merged["pos"] = pos

	var loc := String(merged.get("location", "")).strip_edges()
	if loc.is_empty():
		if world_data != null:
			var street := world_data.find_nearest_street(pos.x, pos.z)
			var block := world_data.find_fire_block(pos.x, pos.z)
			loc = "%s (BLK %s)" % [street.to_upper(), block]
		else:
			loc = "INTERIOR STRUCTURE — FMA 09"
	merged["location"] = loc

	var unit := String(merged.get("unit", "")).strip_edges()
	if unit.is_empty():
		unit = "ENGINE 9"
	merged["unit"] = unit

	var ff_name := String(merged.get("name", "")).strip_edges()
	if ff_name.is_empty():
		ff_name = "FF ENGINE 9"
	merged["name"] = ff_name

	var assignment := String(merged.get("assignment", "")).strip_edges()
	if assignment.is_empty():
		assignment = "INTERIOR SEARCH / FIRE ATTACK"
	merged["assignment"] = assignment

	var has_psi := merged.has("air_psi")
	var has_pct := merged.has("air_pct")
	var air_psi := int(merged.get("air_psi", 4500))
	var air_pct := float(merged.get("air_pct", 100.0))
	if has_psi and not has_pct:
		air_pct = clampf(float(air_psi) / 45.0, 0.0, 100.0)
	elif has_pct and not has_psi:
		air_psi = int(round(clampf(air_pct, 0.0, 100.0) * 45.0))
	merged["air_psi"] = clampi(air_psi, 0, 4500)
	merged["air_pct"] = clampf(air_pct, 0.0, 100.0)

	var resources := String(merged.get("resources", "")).strip_edges()
	if resources.is_empty():
		resources = "RIC TEAM, FLIR THERMAL CAMERA, SPARE SCBA AIR"
	merged["resources"] = resources

	merged["timestamp_unix"] = int(Time.get_unix_time_from_system())
	return merged


func _save_mayday_wav(pcm: PackedFloat32Array) -> String:
	var dir_abs := ProjectSettings.globalize_path(RECORDING_DIR)
	DirAccess.make_dir_recursive_absolute(dir_abs)
	_file_seq += 1
	var ts := int(Time.get_unix_time_from_system())
	var file_name := "mayday_%d.wav" % ts
	var wav_path := "%s/%s" % [RECORDING_DIR, file_name]
	if FileAccess.file_exists(wav_path):
		wav_path = "%s/mayday_%d_%d.wav" % [RECORDING_DIR, ts, _file_seq]

	var wav_bytes := encode_wav_bytes(pcm, TARGET_SAMPLE_RATE)
	var f := FileAccess.open(wav_path, FileAccess.WRITE)
	if f == null:
		push_warning("MaydayVoiceSystem: could not open WAV file for write: %s" % wav_path)
		return ""
	f.store_buffer(wav_bytes)
	f.flush()
	f.close()
	return wav_path


## Encodes mono float PCM (-1.0..1.0) into a standard 44-byte header + 16-bit signed LE RIFF WAVE byte array.
static func encode_wav_bytes(pcm: PackedFloat32Array, sample_rate: int = TARGET_SAMPLE_RATE) -> PackedByteArray:
	var num_samples := pcm.size()
	var data_bytes := num_samples * 2
	var chunk_size := 36 + data_bytes
	var byte_rate := sample_rate * 2
	var buf := PackedByteArray()
	buf.resize(44 + data_bytes)

	# "RIFF"
	buf[0] = 0x52; buf[1] = 0x49; buf[2] = 0x46; buf[3] = 0x46
	buf.encode_u32(4, chunk_size)
	# "WAVE"
	buf[8] = 0x57; buf[9] = 0x41; buf[10] = 0x56; buf[11] = 0x45
	# "fmt "
	buf[12] = 0x66; buf[13] = 0x6D; buf[14] = 0x74; buf[15] = 0x20
	buf.encode_u32(16, 16)          # PCM fmt chunk size
	buf.encode_u16(20, 1)           # AudioFormat = 1 (PCM)
	buf.encode_u16(22, 1)           # NumChannels = 1 (Mono)
	buf.encode_u32(24, sample_rate) # SampleRate = 16000
	buf.encode_u32(28, byte_rate)   # ByteRate = SampleRate * 1 * 2
	buf.encode_u16(32, 2)           # BlockAlign = 2
	buf.encode_u16(34, 16)          # BitsPerSample = 16
	# "data"
	buf[36] = 0x64; buf[37] = 0x61; buf[38] = 0x74; buf[39] = 0x61
	buf.encode_u32(40, data_bytes)

	for i in range(num_samples):
		var clamped := clampf(pcm[i], -1.0, 1.0)
		var s16 := clampi(int(round(clamped * 32767.0)), -32768, 32767)
		buf.encode_s16(44 + i * 2, s16)
	return buf


static func _synthesize_simulated_ptt_pcm(duration_sec: float) -> PackedFloat32Array:
	var n := maxi(1600, int(round(duration_sec * float(TARGET_SAMPLE_RATE))))
	var out := PackedFloat32Array()
	out.resize(n)
	var rng := RandomNumberGenerator.new()
	rng.seed = 9091500
	for i in range(n):
		var t := float(i) / float(TARGET_SAMPLE_RATE)
		var env := minf(t / 0.03, 1.0) * minf((duration_sec - t) / 0.05, 1.0)
		# Crisp Motorola APX PTT key-up tone followed by subtle VHF carrier hiss
		var tone := 0.0
		if t < 0.09:
			tone = sin(TAU * 1320.0 * t) * 0.22
		elif t < 0.16:
			tone = sin(TAU * 1760.0 * t) * 0.20
		var hiss := rng.randf_range(-0.015, 0.015)
		out[i] = clampf((tone + hiss) * env, -0.85, 0.85)
	return out


static func _bake_emergency_button_chirp() -> AudioStreamWAV:
	var sr := 22050
	var dur := 0.28
	var n := int(sr * dur)
	var data := PackedByteArray()
	data.resize(n * 2)
	for i in range(n):
		var t := float(i) / float(sr)
		var freq := 1850.0 if t < 0.12 else 2350.0
		var env := minf(t / 0.01, 1.0) * minf((dur - t) / 0.03, 1.0)
		var s := sin(TAU * freq * t) * 0.26 * env
		data.encode_s16(i * 2, clampi(int(round(s * 32767.0)), -32768, 32767))
	var wav := AudioStreamWAV.new()
	wav.format = AudioStreamWAV.FORMAT_16_BITS
	wav.mix_rate = sr
	wav.stereo = false
	wav.data = data
	return wav


func _play_emergency_chirp() -> void:
	if is_instance_valid(_tone_player) and _tone_player.is_inside_tree() and _emergency_chirp_wav != null:
		if AudioServer.get_driver_name() != "Dummy":
			_tone_player.stop()
			_tone_player.stream = _emergency_chirp_wav
			_tone_player.play()


# =============================================================================
# PLUGGABLE ASYNC AI TRANSCRIPTION / STRUCTURED LUNAR PARSER (WorkerThreadPool)
# =============================================================================

func _launch_transcription_worker(session_seq: int, wav_path: String, duration_sec: float, lunar_ctx: Dictionary) -> void:
	var wav_abs := ProjectSettings.globalize_path(wav_path) if not wav_path.is_empty() else ""
	var custom_cb := custom_transcriber
	var use_cli := allow_external_whisper_cli

	var task_id := WorkerThreadPool.add_task(func() -> void:
		var result := _run_transcription_job(wav_path, wav_abs, duration_sec, lunar_ctx, custom_cb, use_cli)
		call_deferred("_on_transcription_worker_done", session_seq, String(result["transcript"]), result["lunar_parsed"] as Dictionary)
	, false, "MaydayVoiceTranscription")
	_worker_task_ids.append(task_id)


func _run_transcription_job(
	wav_path: String,
	wav_abs: String,
	duration_sec: float,
	lunar_ctx: Dictionary,
	custom_cb: Callable,
	use_cli: bool
) -> Dictionary:
	var transcript := ""
	var transcriber := "placeholder"

	# 1. Optional pluggable custom AI/STT hook (multiplayer / remote Whisper / Gemini Live)
	if custom_cb.is_valid():
		var custom_res: Variant = custom_cb.call(wav_abs, lunar_ctx)
		if custom_res is String and not (custom_res as String).strip_edges().is_empty():
			transcript = (custom_res as String).strip_edges()
			transcriber = "custom"

	# 2. Optional local mlx_whisper / whisper CLI on disk
	if transcript.is_empty() and use_cli and not wav_abs.is_empty() and FileAccess.file_exists(wav_abs):
		var bin_info := _find_local_whisper_binary()
		if not bin_info.is_empty():
			var cli_text := _execute_whisper_cli(String(bin_info["path"]), String(bin_info["kind"]), wav_abs)
			if not cli_text.is_empty():
				transcript = cli_text
				transcriber = String(bin_info["kind"])

	# 3. Clean structured fallback when no local Whisper binary is installed
	if transcript.is_empty():
		transcript = "Voice Mayday WAV saved (%.1fs) — Ready for Whisper / AI Command" % duration_sec
		transcriber = "placeholder"

	var parsed := parse_lunar_tokens(transcript, lunar_ctx)
	parsed["transcriber"] = transcriber
	parsed["wav_path"] = wav_path
	parsed["duration_sec"] = duration_sec
	return {"transcript": transcript, "lunar_parsed": parsed}


static func _find_local_whisper_binary() -> Dictionary:
	var home := OS.get_environment("HOME")
	var paths: Array[String] = []
	for p in WHISPER_CANDIDATE_PATHS:
		paths.append(p)
	if not home.is_empty():
		paths.append(home.path_join(".local/bin/mlx_whisper"))
		paths.append(home.path_join(".local/bin/whisper"))
		paths.append(home.path_join(".local/bin/whisper-cli"))
	for p in paths:
		if FileAccess.file_exists(p):
			var lower := p.get_file().to_lower()
			var kind := "mlx_whisper" if "mlx_whisper" in lower else "whisper"
			return {"path": p, "kind": kind}
	return {}


static func _execute_whisper_cli(bin_path: String, kind: String, wav_abs: String) -> String:
	var out_dir := wav_abs.get_base_dir()
	var args: PackedStringArray
	if kind == "mlx_whisper":
		args = PackedStringArray([wav_abs, "--output-format", "txt", "--output-dir", out_dir, "--language", "en"])
	elif bin_path.get_file().to_lower() == "whisper-cli":
		args = PackedStringArray(["-f", wav_abs, "-nt"])
	else:
		args = PackedStringArray([wav_abs, "--output_format", "txt", "--output_dir", out_dir, "--language", "en"])

	var output: Array = []
	var exit_code := OS.execute(bin_path, args, output, true)
	if exit_code != 0:
		return ""

	var txt_path := wav_abs.get_basename() + ".txt"
	if FileAccess.file_exists(txt_path):
		var f := FileAccess.open(txt_path, FileAccess.READ)
		if f != null:
			var text := f.get_as_text().strip_edges()
			f.close()
			DirAccess.remove_absolute(txt_path)
			if not text.is_empty():
				return text

	var joined := ""
	for line in output:
		var s := String(line).strip_edges()
		if not s.is_empty():
			joined = s if joined.is_empty() else (joined + " " + s)
	return joined.strip_edges()


## Parses spoken firefighter MAYDAY / LUNAR speech into clean structured L-U-N-A-R telemetry,
## completeness score, urgency tier, and tailored RIC rescue kit recommendations.
static func parse_lunar_tokens(text: String, base_ctx: Dictionary = {}) -> Dictionary:
	var lower := text.to_lower()
	var detected: PackedStringArray = PackedStringArray()
	var loc_hints: PackedStringArray = PackedStringArray()
	var unit_hints: PackedStringArray = PackedStringArray()
	var name_hints: PackedStringArray = PackedStringArray()
	var assign_hints: PackedStringArray = PackedStringArray()
	var hazard_hints: PackedStringArray = PackedStringArray()
	var action_hints: PackedStringArray = PackedStringArray()

	for tok in LUNAR_LOCATION_TOKENS:
		if lower.find(tok) != -1:
			loc_hints.append(tok)
			if not detected.has(tok):
				detected.append(tok)
	for tok in LUNAR_UNIT_TOKENS:
		if lower.find(tok) != -1:
			unit_hints.append(tok)
			if not detected.has(tok):
				detected.append(tok)
	for tok in LUNAR_NAME_TOKENS:
		if lower.find(tok) != -1:
			name_hints.append(tok)
			if not detected.has(tok):
				detected.append(tok)
	for tok in LUNAR_ASSIGNMENT_TOKENS:
		if lower.find(tok) != -1:
			assign_hints.append(tok)
			if not detected.has(tok):
				detected.append(tok)
	for tok in LUNAR_HAZARD_TOKENS:
		if lower.find(tok) != -1:
			hazard_hints.append(tok)
			if not detected.has(tok):
				detected.append(tok)
	for tok in LUNAR_ACTION_TOKENS:
		if lower.find(tok) != -1:
			action_hints.append(tok)
			if not detected.has(tok):
				detected.append(tok)

	# Parse spoken SCBA PSI (e.g. "1200 psi", "500 psi", "quarter tank", "out of air")
	var base_air_psi := int(base_ctx.get("air_psi", 4500))
	var spoken_air_psi := _parse_spoken_air_psi(lower, base_air_psi)

	# Build structured L-U-N-A-R fields combining spoken telemetry with live sensor/GPS context
	var loc_val := String(base_ctx.get("location", "")).strip_edges()
	if not loc_hints.is_empty():
		var spoken_loc := ", ".join(loc_hints).to_upper()
		loc_val = spoken_loc if loc_val.is_empty() else "%s (%s)" % [spoken_loc, loc_val]
	var unit_val := String(base_ctx.get("unit", "")).strip_edges()
	if not unit_hints.is_empty():
		unit_val = unit_hints[0].replace("nine", "9").to_upper()
	var name_val := String(base_ctx.get("name", "")).strip_edges()
	if not name_hints.is_empty():
		name_val = name_hints[0].capitalize()
	else:
		var rx_name := RegEx.new()
		if rx_name.compile("(?:this is|firefighter|captain|engineer)\\s+([a-z]{3,16})") == OK:
			var m := rx_name.search(lower)
			if m != null:
				name_val = m.get_string(1).capitalize()
	var assign_val := String(base_ctx.get("assignment", "")).strip_edges()
	if not assign_hints.is_empty():
		assign_val = ", ".join(assign_hints).to_upper()

	var ric_kit := _recommend_ric_kit(loc_hints, hazard_hints, action_hints, spoken_air_psi)
	var resources_val := String(base_ctx.get("resources", "")).strip_edges()
	if not ric_kit.is_empty():
		resources_val = ", ".join(ric_kit)

	# Evaluate LUNAR completeness (0..5)
	var missing: PackedStringArray = PackedStringArray()
	var present := 0
	if not loc_val.is_empty() and loc_val != "UNKNOWN":
		present += 1
	else:
		missing.append("L:Location")
	if not unit_val.is_empty():
		present += 1
	else:
		missing.append("U:Unit")
	if not name_val.is_empty():
		present += 1
	else:
		missing.append("N:Name")
	if not assign_val.is_empty():
		present += 1
	else:
		missing.append("A:Assignment/Air")
	if not resources_val.is_empty():
		present += 1
	else:
		missing.append("R:Resources")

	var urgency := "HIGH"
	if (
		String(base_ctx.get("urgency", "")) == "CRITICAL"
		or String(base_ctx.get("trigger_source", "")) == "STRUCTURAL_COLLAPSE"
		or hazard_hints.has("trapped")
		or hazard_hints.has("low air")
		or hazard_hints.has("out of air")
		or hazard_hints.has("vibralert")
		or hazard_hints.has("collapse")
		or hazard_hints.has("collapsed")
		or hazard_hints.has("fell")
		or hazard_hints.has("pinned")
		or hazard_hints.has("flashover")
		or hazard_hints.has("backdraft")
		or spoken_air_psi <= 1500
		or float(base_ctx.get("air_pct", 100.0)) <= 33.0
	):
		urgency = "CRITICAL"

	var lunar_summary := {
		"location": loc_val if not loc_val.is_empty() else "UNKNOWN",
		"unit": unit_val if not unit_val.is_empty() else "ENGINE 9",
		"name": name_val if not name_val.is_empty() else "FF ENGINE 9",
		"assignment": assign_val if not assign_val.is_empty() else "INTERIOR OPS",
		"air_psi": spoken_air_psi,
		"resources": resources_val if not resources_val.is_empty() else "RIC TEAM",
	}
	if not loc_hints.is_empty():
		lunar_summary["spoken_location"] = ", ".join(loc_hints).to_upper()
	if not hazard_hints.is_empty():
		lunar_summary["spoken_hazard"] = ", ".join(hazard_hints).to_upper()

	return {
		"transcript": text,
		"detected_tokens": detected,
		"location_hints": loc_hints,
		"unit_hints": unit_hints,
		"name_hints": name_hints,
		"assignment_hints": assign_hints,
		"hazard_hints": hazard_hints,
		"action_hints": action_hints,
		"spoken_air_psi": spoken_air_psi,
		"recommended_ric_kit": ric_kit,
		"completeness_count": present,
		"completeness_pct": roundi(float(present) * 20.0),
		"missing_fields": missing,
		"needs_rit": true,
		"priority_channel_locked": bool(base_ctx.get("priority_channel_locked", true)),
		"urgency": urgency,
		"lunar": lunar_summary,
		"lunar_structured": {
			"L": lunar_summary["location"],
			"U": lunar_summary["unit"],
			"N": lunar_summary["name"],
			"A": "%s (%d PSI)" % [lunar_summary["assignment"], spoken_air_psi],
			"R": lunar_summary["resources"],
		},
	}


static func _parse_spoken_air_psi(lower: String, fallback_psi: int) -> int:
	if "out of air" in lower or "zero air" in lower or "empty bottle" in lower:
		return 0
	var rx := RegEx.new()
	if rx.compile("(\\d{3,4})\\s*(?:psi|pounds)") == OK:
		var m := rx.search(lower)
		if m != null:
			return clampi(int(m.get_string(1)), 0, 4500)
	if "quarter tank" in lower or "quarter air" in lower:
		return 1125
	if "half tank" in lower or "half air" in lower:
		return 2250
	if "vibralert" in lower or "low air" in lower:
		return mini(fallback_psi, 1450)
	return clampi(fallback_psi, 0, 4500)


static func _recommend_ric_kit(
	loc_hints: PackedStringArray,
	hazard_hints: PackedStringArray,
	action_hints: PackedStringArray,
	air_psi: int
) -> PackedStringArray:
	var kit: PackedStringArray = PackedStringArray(["RIC TEAM", "FLIR K65 TIC"])
	if air_psi <= 1800 or hazard_hints.has("low air") or hazard_hints.has("out of air") or hazard_hints.has("vibralert") or action_hints.has("air") or action_hints.has("transfill"):
		kit.append("UAC TRANSFILL AIR PACK")
	if hazard_hints.has("collapse") or hazard_hints.has("collapsed") or hazard_hints.has("fell") or hazard_hints.has("pinned") or hazard_hints.has("trapped"):
		kit.append("BREACHING IRONS & CRIBBING")
	if hazard_hints.has("entangled"):
		kit.append("CABLE CUTTERS")
	if loc_hints.has("roof") or loc_hints.has("second floor") or loc_hints.has("2nd floor") or loc_hints.has("third floor") or loc_hints.has("3rd floor") or action_hints.has("ladder"):
		kit.append("24-FT GROUND LADDER")
	if hazard_hints.has("injured") or hazard_hints.has("down"):
		kit.append("STOKES BASKET / AMR ALS")
	return kit


func _on_transcription_worker_done(session_seq: int, transcript: String, lunar_parsed: Dictionary) -> void:
	if session_seq != _session_seq:
		return
	_last_transcript = transcript
	_last_lunar_parsed = lunar_parsed.duplicate(true)
	# Merge parsed LUNAR upgrades into the live HUD card
	if lunar_parsed.has("lunar") and lunar_parsed["lunar"] is Dictionary:
		var lu: Dictionary = lunar_parsed["lunar"]
		for k: String in ["location", "unit", "name", "assignment", "resources"]:
			if not String(lu.get(k, "")).is_empty() and String(lu.get(k, "")) != "UNKNOWN":
				_active_lunar_ctx[k] = lu[k]
		if lu.has("air_psi"):
			_active_lunar_ctx["air_psi"] = int(lu["air_psi"])
			_active_lunar_ctx["air_pct"] = clampf(float(lu["air_psi"]) / 45.0, 0.0, 100.0)
		_refresh_lunar_hud_fields()
	if _transcript_label != null:
		var tokens: PackedStringArray = lunar_parsed.get("detected_tokens", PackedStringArray())
		var comp_n := int(lunar_parsed.get("completeness_count", 5))
		if not tokens.is_empty():
			_transcript_label.text = "\"%s\"  [LUNAR %d/5: %s]" % [transcript, comp_n, ", ".join(tokens).to_upper()]
		else:
			_transcript_label.text = "%s  [LUNAR %d/5 READY]" % [transcript, comp_n]
		_transcript_label.add_theme_color_override("font_color", COL_EMERALD)
	mayday_transcript_ready.emit(transcript, lunar_parsed.duplicate(true))


func _reap_completed_worker_tasks() -> void:
	if _worker_task_ids.is_empty():
		return
	var remaining: Array[int] = []
	for tid in _worker_task_ids:
		if WorkerThreadPool.is_task_completed(tid):
			WorkerThreadPool.wait_for_task_completion(tid)
		else:
			remaining.append(tid)
	_worker_task_ids = remaining


func _wait_all_worker_tasks() -> void:
	for tid in _worker_task_ids:
		WorkerThreadPool.wait_for_task_completion(tid)
	_worker_task_ids.clear()


# =============================================================================
# HUD OVERLAY (HDR-2D SAFE CRIMSON DARK-GLASS LUNAR CARD + 24-BAR WAVEFORM)
# =============================================================================

func _build_hud() -> void:
	if _root_control != null and is_instance_valid(_root_control):
		return

	_root_control = Control.new()
	_root_control.name = "MaydayOverlayRoot"
	_root_control.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	_root_control.mouse_filter = Control.MOUSE_FILTER_IGNORE
	add_child(_root_control)

	_card_panel = PanelContainer.new()
	_card_panel.name = "MaydayLunarCard"
	_card_panel.mouse_filter = Control.MOUSE_FILTER_IGNORE
	# Explicit zero anchors + shrink-begin — the card MUST NOT stretch to the
	# bottom of the viewport (V15FG_02 fix: no ~400 px empty red box below).
	_card_panel.anchor_left = 0.0
	_card_panel.anchor_top = 0.0
	_card_panel.anchor_right = 0.0
	_card_panel.anchor_bottom = 0.0
	_card_panel.size_flags_horizontal = Control.SIZE_SHRINK_BEGIN
	_card_panel.size_flags_vertical = Control.SIZE_SHRINK_BEGIN
	_card_panel.clip_contents = false
	var card_style := StyleBoxFlat.new()
	card_style.bg_color = COL_BG
	card_style.border_color = COL_BORDER
	card_style.set_border_width_all(1)
	card_style.border_width_top = 2
	card_style.set_corner_radius_all(8)
	card_style.content_margin_left = 14
	card_style.content_margin_right = 14
	card_style.content_margin_top = 10
	card_style.content_margin_bottom = 10
	card_style.shadow_color = Color(0.0, 0.0, 0.0, 0.55)
	card_style.shadow_size = 12
	_card_panel.add_theme_stylebox_override("panel", card_style)
	_root_control.add_child(_card_panel)

	var main_vb := VBoxContainer.new()
	main_vb.mouse_filter = Control.MOUSE_FILTER_IGNORE
	main_vb.add_theme_constant_override("separation", 7)
	_card_panel.add_child(main_vb)

	# 1. Header bar
	var hdr_panel := PanelContainer.new()
	hdr_panel.mouse_filter = Control.MOUSE_FILTER_IGNORE
	var hdr_style := StyleBoxFlat.new()
	hdr_style.bg_color = COL_HEADER_BG
	hdr_style.set_corner_radius_all(5)
	hdr_style.content_margin_left = 10
	hdr_style.content_margin_right = 10
	hdr_style.content_margin_top = 5
	hdr_style.content_margin_bottom = 5
	hdr_panel.add_theme_stylebox_override("panel", hdr_style)
	main_vb.add_child(hdr_panel)

	var hdr_hb := HBoxContainer.new()
	hdr_hb.mouse_filter = Control.MOUSE_FILTER_IGNORE
	hdr_hb.add_theme_constant_override("separation", 8)
	hdr_panel.add_child(hdr_hb)

	_title_label = Label.new()
	_title_label.text = "TAC-2 HOLD TRAFFIC — MAYDAY ACTIVE · RIT EN ROUTE"
	_title_label.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_title_label.add_theme_font_size_override("font_size", 13)
	_title_label.add_theme_color_override("font_color", COL_TEXT)
	hdr_hb.add_child(_title_label)

	_timer_label = Label.new()
	_timer_label.text = "00:00.0 / 12.0s"
	_timer_label.add_theme_font_size_override("font_size", 13)
	_timer_label.add_theme_color_override("font_color", COL_AMBER)
	hdr_hb.add_child(_timer_label)

	# 2. Blinking MIC LIVE / SIMULATED PTT status pill
	_status_pill_panel = PanelContainer.new()
	_status_pill_panel.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_status_pill_style = StyleBoxFlat.new()
	_status_pill_style.bg_color = Color(0.26, 0.04, 0.05, 0.90)
	_status_pill_style.border_color = COL_CRIMSON
	_status_pill_style.set_border_width_all(1)
	_status_pill_style.set_corner_radius_all(5)
	_status_pill_style.content_margin_left = 10
	_status_pill_style.content_margin_right = 10
	_status_pill_style.content_margin_top = 4
	_status_pill_style.content_margin_bottom = 4
	_status_pill_panel.add_theme_stylebox_override("panel", _status_pill_style)
	main_vb.add_child(_status_pill_panel)

	var pill_hb := HBoxContainer.new()
	pill_hb.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_status_pill_panel.add_child(pill_hb)

	_status_pill_label = Label.new()
	_status_pill_label.text = "● MIC LIVE — SPEAK YOUR MAYDAY (LUNAR)"
	_status_pill_label.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_status_pill_label.add_theme_font_size_override("font_size", 13)
	_status_pill_label.add_theme_color_override("font_color", COL_CRIMSON)
	pill_hb.add_child(_status_pill_label)

	_vu_label = Label.new()
	_vu_label.text = "16kHz MONO | RIC ACTIVE"
	_vu_label.add_theme_font_size_override("font_size", 11)
	_vu_label.add_theme_color_override("font_color", COL_MUTED)
	pill_hb.add_child(_vu_label)

	# 3. Live 24-bar voice waveform visualizer well
	var wave_panel := PanelContainer.new()
	wave_panel.mouse_filter = Control.MOUSE_FILTER_IGNORE
	var wave_style := StyleBoxFlat.new()
	wave_style.bg_color = COL_INNER_BG
	wave_style.border_color = Color(0.95, 0.28, 0.24, 0.32)
	wave_style.set_border_width_all(1)
	wave_style.set_corner_radius_all(5)
	wave_style.content_margin_left = 8
	wave_style.content_margin_right = 8
	wave_style.content_margin_top = 5
	wave_style.content_margin_bottom = 5
	wave_panel.add_theme_stylebox_override("panel", wave_style)
	main_vb.add_child(wave_panel)

	_waveform_canvas = Control.new()
	_waveform_canvas.name = "MaydayWaveform24Bar"
	_waveform_canvas.custom_minimum_size = Vector2(0.0, 52.0)
	_waveform_canvas.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_waveform_canvas.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_waveform_canvas.draw.connect(_on_waveform_draw)
	wave_panel.add_child(_waveform_canvas)

	# 4. PF&R LUNAR Cheat Card (read aloud by firefighter)
	var lunar_panel := PanelContainer.new()
	lunar_panel.mouse_filter = Control.MOUSE_FILTER_IGNORE
	var lunar_style := StyleBoxFlat.new()
	lunar_style.bg_color = COL_INNER_BG
	lunar_style.border_color = Color(1.0, 1.0, 1.0, 0.14)
	lunar_style.set_border_width_all(1)
	lunar_style.set_corner_radius_all(5)
	lunar_style.content_margin_left = 10
	lunar_style.content_margin_right = 10
	lunar_style.content_margin_top = 6
	lunar_style.content_margin_bottom = 6
	lunar_panel.add_theme_stylebox_override("panel", lunar_style)
	main_vb.add_child(lunar_panel)

	var lunar_vb := VBoxContainer.new()
	lunar_vb.mouse_filter = Control.MOUSE_FILTER_IGNORE
	lunar_vb.add_theme_constant_override("separation", 3)
	lunar_panel.add_child(lunar_vb)

	var lunar_title := Label.new()
	lunar_title.text = "PF&R LUNAR REPORT CHEAT CARD — READ ALOUD:"
	lunar_title.add_theme_font_size_override("font_size", 11)
	lunar_title.add_theme_color_override("font_color", COL_AMBER)
	lunar_vb.add_child(lunar_title)

	_lunar_labels.clear()
	var rows := [
		["L", "LOCATION"],
		["U", "UNIT"],
		["N", "NAME"],
		["A", "ASSIGNMENT / AIR"],
		["R", "RESOURCES"],
	]
	for r in rows:
		var key: String = r[0]
		var tag: String = r[1]
		var hb := HBoxContainer.new()
		hb.mouse_filter = Control.MOUSE_FILTER_IGNORE
		hb.add_theme_constant_override("separation", 8)
		lunar_vb.add_child(hb)

		var badge := Label.new()
		badge.text = "[%s] %s:" % [key, tag]
		badge.custom_minimum_size = Vector2(150.0, 0.0)
		badge.add_theme_font_size_override("font_size", 12)
		badge.add_theme_color_override("font_color", COL_CRIMSON)
		hb.add_child(badge)

		var val := Label.new()
		val.text = "--"
		val.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		val.clip_text = true
		val.add_theme_font_size_override("font_size", 12)
		val.add_theme_color_override("font_color", COL_TEXT)
		hb.add_child(val)
		_lunar_labels[key] = val

	# 5. Transcript & RIC Command acknowledgement line
	_transcript_label = Label.new()
	_transcript_label.text = "PRIORITY CH LOCKED — ALL TRAFFIC HOLD · RIC DISPATCHED"
	_transcript_label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_transcript_label.custom_minimum_size = Vector2(OVERLAY_WIDTH - 60.0, 32.0)
	_transcript_label.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_transcript_label.clip_text = true
	_transcript_label.add_theme_font_size_override("font_size", 12)
	_transcript_label.add_theme_color_override("font_color", COL_CYAN)
	main_vb.add_child(_transcript_label)

	# 6. Footer controls
	_footer_label = Label.new()
	_footer_label.text = "[M] TRANSMIT NOW   |   AUTO-SENDS AFTER 2.5s SILENCE"
	_footer_label.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	_footer_label.add_theme_font_size_override("font_size", 11)
	_footer_label.add_theme_color_override("font_color", COL_MUTED)
	main_vb.add_child(_footer_label)

	_layout_overlay()


func _layout_overlay() -> void:
	if _card_panel == null or not is_instance_valid(_card_panel):
		return
	var vp_size := Vector2(1600.0, 960.0)
	var vp := get_viewport()
	if vp != null:
		var r := vp.get_visible_rect().size
		if r.x > 100.0 and r.y > 100.0:
			vp_size = r
	var w := minf(OVERLAY_WIDTH, maxf(320.0, vp_size.x - OVERLAY_SIDE_MARGIN * 2.0))
	var left_x := floorf((vp_size.x - w) * 0.5)
	var top_y := minf(OVERLAY_TOP_Y, maxf(18.0, vp_size.y * 0.12))
	_card_panel.anchor_left = 0.0
	_card_panel.anchor_top = 0.0
	_card_panel.anchor_right = 0.0
	_card_panel.anchor_bottom = 0.0
	_card_panel.size_flags_horizontal = Control.SIZE_SHRINK_BEGIN
	_card_panel.size_flags_vertical = Control.SIZE_SHRINK_BEGIN
	_card_panel.custom_minimum_size = Vector2(w, 0.0)
	_card_panel.position = Vector2(left_x, top_y)
	_card_panel.reset_size()
	var content_h := _card_panel.get_combined_minimum_size().y
	if content_h <= 0.0:
		content_h = _card_panel.size.y
	var final_h := clampf(content_h, 0.0, OVERLAY_MAX_HEIGHT)
	_card_panel.size = Vector2(w, final_h)


func _refresh_overlay_visibility() -> void:
	var vis := _overlay_shown and _hud_visible
	visible = vis
	if _root_control != null and is_instance_valid(_root_control):
		_root_control.visible = vis
	if vis:
		_layout_overlay()


func _refresh_lunar_hud_fields() -> void:
	if _lunar_labels.is_empty():
		return
	(_lunar_labels["L"] as Label).text = String(_active_lunar_ctx.get("location", "FMA 09 STRUCTURE"))
	(_lunar_labels["U"] as Label).text = String(_active_lunar_ctx.get("unit", "ENGINE 9"))
	(_lunar_labels["N"] as Label).text = String(_active_lunar_ctx.get("name", "FF ENGINE 9"))
	var air_psi := int(_active_lunar_ctx.get("air_psi", 4500))
	var air_pct := float(_active_lunar_ctx.get("air_pct", 100.0))
	var assign_lbl := _lunar_labels["A"] as Label
	assign_lbl.text = "%s  |  AIR: %d PSI (%.0f%%)" % [
		String(_active_lunar_ctx.get("assignment", "INTERIOR OPS")),
		air_psi,
		air_pct,
	]
	if air_pct <= 33.0:
		assign_lbl.add_theme_color_override("font_color", COL_CRIMSON)
	elif air_pct <= 55.0:
		assign_lbl.add_theme_color_override("font_color", COL_AMBER)
	else:
		assign_lbl.add_theme_color_override("font_color", COL_TEXT)
	(_lunar_labels["R"] as Label).text = String(_active_lunar_ctx.get("resources", "RIT TEAM, SPARE AIR"))
	var tac := _resolve_tac_channel()
	var trig_tag := String(_active_lunar_ctx.get("trigger_source", "MANUAL_MAYDAY")).replace("_", " ")
	if _title_label != null:
		_title_label.text = "%s HOLD TRAFFIC — MAYDAY (%s) · %s" % [tac, trig_tag, get_rescue_phase().replace("_", " ")]
	if _transcript_label != null and _recording:
		_transcript_label.text = "ALL COMPANIES ON %s, HOLD TRAFFIC FOR MAYDAY · BATTALION 4 & RIT ALERTED" % tac
		_transcript_label.add_theme_color_override("font_color", COL_CYAN)


func _update_hud_dynamic() -> void:
	if _card_panel == null or not is_instance_valid(_card_panel):
		return
	var blink_on := fmod(_blink_t, 0.72) < 0.44
	var tac := _resolve_tac_channel()
	var phase_txt := get_rescue_phase().replace("_", " ")
	if _title_label != null:
		var trig_tag := _last_trigger_source.replace("_", " ") if not _last_trigger_source.is_empty() else "MAYDAY"
		_title_label.text = "%s HOLD TRAFFIC — %s · %s" % [tac, trig_tag, phase_txt]
	if _recording:
		_timer_label.text = "%04.1fs / %.0fs" % [_record_elapsed_sec, MAX_RECORD_SEC]
		var dot := "●" if blink_on else "○"
		if _simulated_ptt_mode:
			_status_pill_label.text = "%s %s LOCKED · SIM PTT (PRESS [M] TO SEND LUNAR)" % [dot, tac]
			_status_pill_label.add_theme_color_override("font_color", COL_AMBER)
			_status_pill_style.border_color = COL_AMBER
		else:
			_status_pill_label.text = "%s %s LOCKED · MIC LIVE — SPEAK LUNAR" % [dot, tac]
			_status_pill_label.add_theme_color_override("font_color", COL_CRIMSON if blink_on else COL_TEXT)
			_status_pill_style.border_color = COL_CRIMSON
		if _vad_speaking:
			_vu_label.text = "VU: %.0f dB | %s" % [_current_db, phase_txt]
			_vu_label.add_theme_color_override("font_color", COL_EMERALD)
		elif _simulated_ptt_mode:
			_vu_label.text = phase_txt
			_vu_label.add_theme_color_override("font_color", COL_AMBER)
		else:
			_vu_label.text = "VU: %.0f dB | %s" % [_current_db, phase_txt]
			_vu_label.add_theme_color_override("font_color", COL_MUTED)
		_footer_label.text = "[M] TRANSMIT LUNAR NOW   |   AUTO-SENDS AFTER 2.5s SILENCE"
	else:
		_timer_label.text = "SAVED %.1fs" % _last_duration_sec
		if _rescue_phase == RescuePhase.RIT_CONTACT_MADE:
			_status_pill_label.text = "✓ RIT CONTACT MADE — TRANSFILL AIR CONNECTED · ESCORTING OUT"
		else:
			_status_pill_label.text = "✓ LUNAR TRANSMITTED ON %s — BATTALION 4 & RIT EN ROUTE" % tac
		_status_pill_label.add_theme_color_override("font_color", COL_EMERALD)
		_status_pill_style.border_color = COL_EMERALD
		_vu_label.text = ("%s LOCKED" % tac) if _priority_channel_locked else "PAR CLEARED"
		_vu_label.add_theme_color_override("font_color", COL_EMERALD)
		_footer_label.text = "[M] FOLLOW-UP MAYDAY   |   [ESC] DISMISS OVERLAY"

	if _waveform_canvas != null and is_instance_valid(_waveform_canvas):
		_waveform_canvas.queue_redraw()


func _on_waveform_draw() -> void:
	if _waveform_canvas == null:
		return
	var sz := _waveform_canvas.size
	if sz.x <= 8.0 or sz.y <= 8.0:
		return
	var mid_y := sz.y * 0.5
	# Subtle center reference axis
	_waveform_canvas.draw_line(
		Vector2(0.0, mid_y),
		Vector2(sz.x, mid_y),
		Color(0.95, 0.28, 0.24, 0.22),
		1.0
	)
	var gap := 4.0
	var bar_w := maxf(4.0, (sz.x - gap * float(WAVEFORM_BAR_COUNT - 1)) / float(WAVEFORM_BAR_COUNT))
	var max_half_h := maxf(4.0, mid_y - 3.0)
	for b in range(WAVEFORM_BAR_COUNT):
		var x := float(b) * (bar_w + gap)
		var val := clampf(_wave_bars[b], 0.0, 1.0)
		var peak := clampf(_wave_peaks[b], 0.0, 1.0)
		var half_h := maxf(2.0, val * max_half_h)
		var col: Color
		if not _recording:
			col = Color(0.28, 0.90, 0.56, 0.55)
		elif _simulated_ptt_mode:
			col = COL_AMBER.lerp(COL_CRIMSON, val)
		elif val > 0.68:
			col = COL_CRIMSON
		elif val > 0.32:
			col = COL_AMBER
		else:
			col = COL_EMERALD
		_waveform_canvas.draw_rect(
			Rect2(x, mid_y - half_h, bar_w, half_h * 2.0),
			col,
			true
		)
		if peak > 0.08:
			var py_top := mid_y - peak * max_half_h
			var py_bot := mid_y + peak * max_half_h
			var pcol := Color(0.96, 0.96, 0.98, 0.65)
			_waveform_canvas.draw_rect(Rect2(x, py_top - 1.5, bar_w, 2.0), pcol, true)
			_waveform_canvas.draw_rect(Rect2(x, py_bot - 0.5, bar_w, 2.0), pcol, true)
