class_name MaydayVoiceSystem
extends CanvasLayer
## V15F — Real Voice-Activated [M] MAYDAY System:
##   - Live macOS Microphone Capture via Godot 4.8 AudioStreamMicrophone + AudioEffectCapture on a
##     dedicated muted "MaydayMic" bus (zero acoustic feedback!).
##   - Seamless fallback to SIMULATED PTT mode when running headless, without a mic, or if macOS
##     microphone permission is denied (never throws errors or crashes).
##   - Real-time 24-band live voice waveform + RMS VU meter + Voice Activity Detection (VAD).
##   - Clean anti-aliased downsample to 16,000 Hz 16-bit mono PCM saved as a standard RIFF WAV to
##     `user://mayday_recordings/mayday_<unix_time>.wav`.
##   - Authentic Portland Fire & Rescue (PF&R) MAYDAY / LUNAR cheat-card overlay positioned cleanly
##     at center-top (y ~ 155) with HDR-2D safe dark-glass crimson styling (alpha 0.88).
##   - Non-blocking WorkerThreadPool transcription hook for local `mlx_whisper` / `whisper` CLI
##     (or pluggable custom AI command callback), parsing spoken LUNAR tokens and emitting signals
##     for RIT dispatch, radio callouts, and future multiplayer / AI Incident Commander integration.

signal mayday_started(lunar_ctx: Dictionary)
signal mayday_audio_captured(wav_path: String, pcm_mono: PackedFloat32Array, sample_rate: int, lunar_ctx: Dictionary)
signal mayday_transcript_ready(transcript: String, lunar_parsed: Dictionary)
signal rit_dispatch_requested(pos: Vector3, lunar_ctx: Dictionary)
signal mayday_radio_callout(speaker: String, message: String)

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

const CHIEF_C4_SPEAKER: String = "CHIEF C4"
const CHIEF_C4_MAYDAY_ACK: String = "ALL COMPANIES HOLD TRAFFIC — EMERGENCY TRAFFIC ENGINE 9! COPY YOUR MAYDAY — RIT DEPLOYED TO YOUR LOCATION!"

const LUNAR_LOCATION_TOKENS: PackedStringArray = [
	"first floor", "1st floor", "second floor", "2nd floor", "third floor", "3rd floor",
	"floor", "roof", "basement", "attic", "stairwell", "stairs", "hallway", "bedroom",
	"kitchen", "garage", "lobby", "alpha", "bravo", "charlie", "delta", "division",
]
const LUNAR_HAZARD_TOKENS: PackedStringArray = [
	"trapped", "low air", "out of air", "fell", "fall", "collapse", "collapsed", "pinned",
	"lost", "disoriented", "injured", "down", "flashover", "entangled", "pass", "mayday",
]
const LUNAR_ACTION_TOKENS: PackedStringArray = [
	"copy", "rit", "help", "air", "ladder", "hose", "water", "thermal", "evac", "breach",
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

# Recording & VAD state
var _mayday_active: bool = false
var _recording: bool = false
var _rit_dispatched: bool = false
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

# Async WorkerThreadPool tracking (reaped cleanly so zero threads leak on exit)
var _worker_task_ids: Array[int] = []

# HUD controls
var _root_control: Control = null
var _card_panel: PanelContainer = null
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
	if _root_control == null and is_inside_tree():
		_build_hud()
	_refresh_overlay_visibility()


func set_custom_transcriber(cb: Callable) -> void:
	custom_transcriber = cb


func is_mayday_active() -> bool:
	return _mayday_active


func is_recording() -> bool:
	return _recording


func set_hud_visible(vis: bool) -> void:
	_hud_visible = vis
	_refresh_overlay_visibility()


func dismiss_overlay() -> void:
	if _recording:
		return
	_overlay_shown = false
	_refresh_overlay_visibility()


func reset_mayday() -> void:
	_session_seq += 1
	_stop_mic_stream()
	_mayday_active = false
	_recording = false
	_rit_dispatched = false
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


func get_mayday_state() -> Dictionary:
	return {
		"mayday_active": _mayday_active,
		"is_mayday_active": _mayday_active,
		"recording": _recording,
		"is_recording": _recording,
		"rit_dispatched": _rit_dispatched,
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


## Press [M] once -> DECLARES MAYDAY and opens priority live mic recording (12s max or 2.5s post-speech silence).
## Press [M] again while recording -> IMMEDIATELY ends transmission, saves WAV, dispatches RIT, and runs STT hook.
func trigger_or_toggle_mayday(lunar_ctx: Dictionary = {}) -> void:
	_ensure_mic_pipeline()
	if _recording:
		if not lunar_ctx.is_empty():
			_active_lunar_ctx = _normalize_lunar_ctx(lunar_ctx, _active_lunar_ctx)
		finish_mayday_transmission("manual_toggle")
		return
	_start_mayday_recording(lunar_ctx)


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
# MAYDAY / LUNAR WORKFLOW & WAV RECORDING
# =============================================================================

func _start_mayday_recording(lunar_ctx: Dictionary) -> void:
	_session_seq += 1
	_active_lunar_ctx = _normalize_lunar_ctx(lunar_ctx)
	_mayday_active = true
	_recording = true
	_rit_dispatched = false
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
	if is_instance_valid(boec_radio) and boec_radio.has_method("play_status_radio"):
		boec_radio.play_status_radio("ack")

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
	_active_lunar_ctx = ctx_copy

	var pos: Vector3 = ctx_copy.get("pos", Vector3.ZERO) as Vector3
	_rit_dispatched = true

	# Emit audio capture, RIT dispatch, and Chief C4 emergency radio hold-traffic callout!
	mayday_audio_captured.emit(wav_path, _pcm_16k, TARGET_SAMPLE_RATE, ctx_copy.duplicate(true))
	rit_dispatch_requested.emit(pos, ctx_copy.duplicate(true))
	mayday_radio_callout.emit(CHIEF_C4_SPEAKER, CHIEF_C4_MAYDAY_ACK)
	if is_instance_valid(boec_radio) and boec_radio.has_method("announce_tactical_transmission"):
		boec_radio.announce_tactical_transmission("CHIEF_C4", CHIEF_C4_MAYDAY_ACK, CHIEF_C4_SPEAKER)

	if _transcript_label != null:
		_transcript_label.text = "RIT DISPATCHED — Processing voice transmission (%.1fs WAV)..." % duration_sec
		_transcript_label.add_theme_color_override("font_color", COL_AMBER)
	_update_hud_dynamic()

	# Spawn non-blocking WorkerThreadPool transcription / LUNAR command parser hook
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
		resources = "RIT TEAM, THERMAL CAMERA, SPARE SCBA AIR"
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
# PLUGGABLE ASYNC AI TRANSCRIPTION / LOCAL WHISPER HOOK (WorkerThreadPool)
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


## Parses spoken firefighter MAYDAY / LUNAR keywords (floor, roof, trapped, low air, basement, attic, fell, copy, ...)
## into a structured tactical command dictionary ready for RIT or AI Incident Commander dispatch.
static func parse_lunar_tokens(text: String, base_ctx: Dictionary = {}) -> Dictionary:
	var lower := text.to_lower()
	var detected: PackedStringArray = PackedStringArray()
	var loc_hints: PackedStringArray = PackedStringArray()
	var hazard_hints: PackedStringArray = PackedStringArray()
	var action_hints: PackedStringArray = PackedStringArray()

	for tok in LUNAR_LOCATION_TOKENS:
		if lower.find(tok) != -1:
			loc_hints.append(tok)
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

	var urgency := "HIGH"
	if (
		hazard_hints.has("trapped")
		or hazard_hints.has("low air")
		or hazard_hints.has("out of air")
		or hazard_hints.has("collapse")
		or hazard_hints.has("collapsed")
		or hazard_hints.has("fell")
		or hazard_hints.has("pinned")
		or hazard_hints.has("flashover")
		or float(base_ctx.get("air_pct", 100.0)) <= 33.0
	):
		urgency = "CRITICAL"

	var lunar_summary := {
		"location": String(base_ctx.get("location", "UNKNOWN")),
		"unit": String(base_ctx.get("unit", "ENGINE 9")),
		"name": String(base_ctx.get("name", "FF ENGINE 9")),
		"assignment": String(base_ctx.get("assignment", "INTERIOR OPS")),
		"air_psi": int(base_ctx.get("air_psi", 4500)),
		"resources": String(base_ctx.get("resources", "RIT TEAM")),
	}
	if not loc_hints.is_empty():
		lunar_summary["spoken_location"] = ", ".join(loc_hints).to_upper()
	if not hazard_hints.is_empty():
		lunar_summary["spoken_hazard"] = ", ".join(hazard_hints).to_upper()

	return {
		"transcript": text,
		"detected_tokens": detected,
		"location_hints": loc_hints,
		"hazard_hints": hazard_hints,
		"action_hints": action_hints,
		"needs_rit": true,
		"urgency": urgency,
		"lunar": lunar_summary,
	}


func _on_transcription_worker_done(session_seq: int, transcript: String, lunar_parsed: Dictionary) -> void:
	if session_seq != _session_seq:
		return
	_last_transcript = transcript
	_last_lunar_parsed = lunar_parsed.duplicate(true)
	if _transcript_label != null:
		var tokens: PackedStringArray = lunar_parsed.get("detected_tokens", PackedStringArray())
		if not tokens.is_empty():
			_transcript_label.text = "\"%s\"  [LUNAR: %s]" % [transcript, ", ".join(tokens).to_upper()]
		else:
			_transcript_label.text = transcript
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
	# Thin 1.5 px crimson border (PanelContainer border widths are int-pixel;
	# 2 px top + 1 px sides reads as a crisp ~1.5 px matte bezel at 1600x960).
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

	var title_lbl := Label.new()
	title_lbl.text = "EMERGENCY TRAFFIC — MAYDAY ACTIVE"
	title_lbl.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	title_lbl.add_theme_font_size_override("font_size", 15)
	title_lbl.add_theme_color_override("font_color", COL_TEXT)
	hdr_hb.add_child(title_lbl)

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
	_vu_label.text = "16kHz MONO | STANDBY"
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

	# 5. Transcript & RIT Command acknowledgement line
	# NOTE: AUTOWRAP with a 0-width minimum makes Godot's Label report a 1-px-wide /
	# hundreds-of-px-tall minimum size, which stretches the parent PanelContainer to
	# ~1100 px tall. A concrete horizontal minimum keeps the card compact.
	_transcript_label = Label.new()
	_transcript_label.text = "CHANNEL PRIORITY OPEN — RIT STANDBY ON FMA 09 TAC"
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
	# Hard-clear any stretched anchors that could pin the card to the viewport bottom.
	_card_panel.anchor_left = 0.0
	_card_panel.anchor_top = 0.0
	_card_panel.anchor_right = 0.0
	_card_panel.anchor_bottom = 0.0
	_card_panel.size_flags_horizontal = Control.SIZE_SHRINK_BEGIN
	_card_panel.size_flags_vertical = Control.SIZE_SHRINK_BEGIN
	_card_panel.custom_minimum_size = Vector2(w, 0.0)
	_card_panel.position = Vector2(left_x, top_y)
	# Shrink the PanelContainer to its content's minimum height, then clamp to the
	# compact max (V15FG_02: no full-viewport stretch under the footer row).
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
	if _transcript_label != null and _recording:
		_transcript_label.text = "CHANNEL PRIORITY OPEN — SPEAK LUNAR REPORT CLEARLY"
		_transcript_label.add_theme_color_override("font_color", COL_CYAN)


func _update_hud_dynamic() -> void:
	if _card_panel == null or not is_instance_valid(_card_panel):
		return
	var blink_on := fmod(_blink_t, 0.72) < 0.44
	if _recording:
		_timer_label.text = "%04.1fs / %.0fs" % [_record_elapsed_sec, MAX_RECORD_SEC]
		var dot := "●" if blink_on else "○"
		if _simulated_ptt_mode:
			_status_pill_label.text = "%s SIMULATED PTT — SPEAK / PRESS [M] TO TRANSMIT" % dot
			_status_pill_label.add_theme_color_override("font_color", COL_AMBER)
			_status_pill_style.border_color = COL_AMBER
		else:
			_status_pill_label.text = "%s MIC LIVE — SPEAK YOUR MAYDAY (LUNAR)" % dot
			_status_pill_label.add_theme_color_override("font_color", COL_CRIMSON if blink_on else COL_TEXT)
			_status_pill_style.border_color = COL_CRIMSON
		if _vad_speaking:
			_vu_label.text = "VU: %.0f dB | VOICE ACTIVE" % _current_db
			_vu_label.add_theme_color_override("font_color", COL_EMERALD)
		elif _simulated_ptt_mode:
			_vu_label.text = "16kHz SIM PTT"
			_vu_label.add_theme_color_override("font_color", COL_AMBER)
		else:
			_vu_label.text = "VU: %.0f dB | LISTENING" % _current_db
			_vu_label.add_theme_color_override("font_color", COL_MUTED)
		_footer_label.text = "[M] TRANSMIT NOW   |   AUTO-SENDS AFTER 2.5s SILENCE"
	else:
		_timer_label.text = "SAVED %.1fs" % _last_duration_sec
		_status_pill_label.text = "✓ EMERGENCY TRAFFIC TRANSMITTED — RIT DEPLOYED"
		_status_pill_label.add_theme_color_override("font_color", COL_EMERALD)
		_status_pill_style.border_color = COL_EMERALD
		_vu_label.text = "CHIEF C4 COPIED"
		_vu_label.add_theme_color_override("font_color", COL_EMERALD)
		_footer_label.text = "[M] TRANSMIT FOLLOW-UP MAYDAY   |   [ESC] DISMISS OVERLAY"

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
