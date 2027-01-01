class_name BOECRadioAudio
extends Node
## Portland Fire Bureau BOEC Radio Dispatch Voice & Layered East Portland Ambient City Soundscape.
##   - Authentic Motorola Quick-Call II Station 9 alerting tones (pfbr_station9_tones.wav)
##     sequenced cleanly into 8 radio-bandpass P25/VHF BOEC dispatch callouts (boec_call_01..08.wav)
##     matched to real FMA 09 dispatch targets from sim_runtime.json!
##   - Immediate MVC dispatch radio callout (`announce_mvc`) and crisp procedural tactical radio
##     status chirps/chimes (`play_status_radio`: hydrant connected, fire knockdown, ceiling pulled)!
##   - `announce_call_type(type, address)`: tones + voice when a recorded callout fits the call type,
##     tones + radio squelch burst when none does (medical_overdose, gas_leak, car_fire, ...).
##   - Seamless 12-second East Portland day/night ambient city soundscape loops that crossfade
##     smoothly with `weather_ctrl.night_factor` and automatically lower volume inside Engine 9's cab!

signal dispatch_announced(callout_index: int, summary: String)
signal status_radio_played(event_kind: String)

const AUDIO_DIR := "res://audio/boec"
const TONES_PATH := "res://audio/boec/pfbr_station9_tones.wav"
const AMB_DAY_PATH := "res://audio/boec/amb_portland_day.wav"
const AMB_NIGHT_PATH := "res://audio/boec/amb_portland_night.wav"
const CALL_COUNT: int = 8
const CALL_MVC_INDEX: int = 3
const SR_STATUS: int = 22050

# Call types with a fitting voice callout. First match wins. Types with no recording are left out on purpose:
# a voice reading the wrong incident is worse than no voice.
const CALL_TYPE_VOICES: Array = [
	[3, ["mvc", "motor vehicle", "vehicle crash", "car crash", "entrapment", "extrication", "collision"]],
	[6, ["fuel spill", "hazmat", "hazardous"]],
	[7, ["care facility", "assisted living"]],
	[8, ["brush", "grass fire", "wildland"]],
	[5, ["smoke investigation", "hospital"]],
	[4, ["fire alarm", "school"]],
	[2, ["residential", "house fire", "apartment"]],
	[1, ["structure fire", "commercial", "box alarm", "building fire"]],
]
# Checked first, because some of these also contain words from the table above
const CALL_TYPES_WITHOUT_VOICE: Array[String] = [
	"medical", "overdose", "cardiac", "gas leak", "natural gas", "car fire", "vehicle fire", "into building", "into structure",
]
const SILENT_DB: float = -80.0

var world_data: WorldData
var weather_ctrl: WeatherLightingController

# Tunable mix levels
var tones_volume_db: float = -6.0
var radio_volume_db: float = -4.5
var status_volume_db: float = -7.5
var ambient_base_db: float = -12.5
var cab_ambient_duck_db: float = -7.5
var cab_radio_boost_db: float = 1.5
var rain_ambient_duck_db: float = -5.5
var radio_voice_duck_db: float = -3.5

var ambient_enabled: bool = true
var inside_cab: bool = false
var last_announced_callout: String = ""

# Loaded WAV assets
var _wav_tones: AudioStreamWAV
var _wav_calls: Array[AudioStreamWAV] = []
var _wav_amb_day: AudioStreamWAV
var _wav_amb_night: AudioStreamWAV

# Pre-baked tactical status radio PTT chirps & chimes
var _wav_status_hydrant: AudioStreamWAV
var _wav_status_knockdown: AudioStreamWAV
var _wav_status_ceiling: AudioStreamWAV
var _wav_status_ack: AudioStreamWAV
var _wav_squelch: AudioStreamWAV

# AudioStreamPlayers
var _tones_player: AudioStreamPlayer
var _voice_player: AudioStreamPlayer
var _status_player: AudioStreamPlayer
var _amb_day_player: AudioStreamPlayer
var _amb_night_player: AudioStreamPlayer

# Playback & smoothing state
var _initialized: bool = false
var _pending_call_idx: int = -1
var _pending_call_delay: float = 0.0
var _pending_call_summary: String = ""
var _pending_squelch: bool = false
var _smoothed_night: float = 0.0
var _smoothed_cab: float = 0.0
var _smoothed_rain: float = 0.0
var _voice_duck_env: float = 0.0
var _manual_cab_override: bool = false
var _cached_audio_mgr: Node = null
var _cached_engine9: Node = null
var _sibling_scan_cd: float = 0.0
var _last_day_db: float = SILENT_DB
var _last_night_db: float = SILENT_DB


func _ready() -> void:
	name = "BOECRadioAudio"
	_ensure_initialized()
	_start_ambient_loops()
	_apply_ambient_mix(0.0)


func setup(wd: WorldData, wx: WeatherLightingController) -> void:
	world_data = wd
	weather_ctrl = wx
	_ensure_initialized()
	if weather_ctrl != null:
		_smoothed_night = clampf(weather_ctrl.night_factor, 0.0, 1.0)
		_smoothed_rain = clampf(weather_ctrl.rain_intensity, 0.0, 1.0)
	if is_inside_tree():
		_start_ambient_loops()
		_apply_ambient_mix(0.0)


func _ensure_initialized() -> void:
	if _initialized:
		return
	_initialized = true
	_load_all_boec_wavs()
	_bake_status_radio_wavs()
	_build_players()


func _load_all_boec_wavs() -> void:
	_wav_tones = _load_wav(TONES_PATH)
	_wav_calls.clear()
	for i in range(1, CALL_COUNT + 1):
		var p := "%s/boec_call_%02d.wav" % [AUDIO_DIR, i]
		_wav_calls.append(_load_wav(p))
	_wav_amb_day = _load_wav(AMB_DAY_PATH)
	if _wav_amb_day != null:
		_enable_seamless_loop(_wav_amb_day)
	_wav_amb_night = _load_wav(AMB_NIGHT_PATH)
	if _wav_amb_night != null:
		_enable_seamless_loop(_wav_amb_night)


func _load_wav(path: String) -> AudioStreamWAV:
	## Loads directly from disk when available (works before editor import),
	## falling back to ResourceLoader for exported PCK builds.
	var wav: AudioStreamWAV = null
	if FileAccess.file_exists(path):
		wav = AudioStreamWAV.load_from_file(path)
	elif ResourceLoader.exists(path):
		var res := load(path) as AudioStreamWAV
		if res != null:
			wav = res.duplicate() as AudioStreamWAV
	if wav != null and wav.get_length() > 0.05:
		return wav
	push_warning("BOECRadioAudio: missing or unreadable WAV at %s (run scripts/generate_boec_radio_audio.py)." % path)
	return null


func _enable_seamless_loop(wav: AudioStreamWAV) -> void:
	var ch := 2 if wav.stereo else 1
	var frames := roundi(wav.get_length() * float(wav.mix_rate))
	if wav.format == AudioStreamWAV.FORMAT_16_BITS and wav.data.size() > 0:
		frames = wav.data.size() / (2 * ch)
		# Godot's resampler reads a few frames past loop_end. Repeat the opening there or the seam ticks.
		wav.data = wav.data + wav.data.slice(0, 8 * ch)
	wav.loop_mode = AudioStreamWAV.LOOP_FORWARD
	wav.loop_begin = 0
	wav.loop_end = maxi(1, frames)


func _build_players() -> void:
	_tones_player = AudioStreamPlayer.new()
	_tones_player.name = "BOEC_Station9_Tones"
	_tones_player.stream = _wav_tones
	_tones_player.volume_db = tones_volume_db
	_tones_player.finished.connect(_on_tones_finished)
	add_child(_tones_player)

	_voice_player = AudioStreamPlayer.new()
	_voice_player.name = "BOEC_Dispatch_Voice"
	_voice_player.volume_db = radio_volume_db
	add_child(_voice_player)

	_status_player = AudioStreamPlayer.new()
	_status_player.name = "BOEC_Status_Radio"
	_status_player.volume_db = status_volume_db
	add_child(_status_player)

	_amb_day_player = AudioStreamPlayer.new()
	_amb_day_player.name = "Portland_Ambient_Day"
	_amb_day_player.stream = _wav_amb_day
	_amb_day_player.volume_db = SILENT_DB
	add_child(_amb_day_player)

	_amb_night_player = AudioStreamPlayer.new()
	_amb_night_player.name = "Portland_Ambient_Night"
	_amb_night_player.stream = _wav_amb_night
	_amb_night_player.volume_db = SILENT_DB
	add_child(_amb_night_player)


func _start_ambient_loops() -> void:
	if not ambient_enabled or not is_inside_tree():
		return
	if _amb_day_player != null and _amb_day_player.is_inside_tree() and _amb_day_player.stream != null and not _amb_day_player.playing:
		_amb_day_player.play()
	if _amb_night_player != null and _amb_night_player.is_inside_tree() and _amb_night_player.stream != null and not _amb_night_player.playing:
		_amb_night_player.play()


# ---------------------------------------------------------------------------
# Public Dispatch & Tactical Radio API
# ---------------------------------------------------------------------------

func set_inside_cab(in_cab: bool) -> void:
	_manual_cab_override = true
	inside_cab = in_cab


func clear_inside_cab_override() -> void:
	_manual_cab_override = false


func resolve_callout_index(call_dict: Dictionary) -> int:
	## Maps a DispatchManager call dictionary to the best-matching BOEC callout index (1..8).
	var name_s := String(call_dict.get("name", "")).to_lower()
	var cat_s := String(call_dict.get("category", "")).to_lower()
	var addr_s := String(call_dict.get("address", call_dict.get("street", ""))).to_lower()
	var combined := "%s %s %s" % [name_s, cat_s, addr_s]

	if "mvc" in combined or "crash" in combined or "entrapment" in combined or "collision" in combined:
		return CALL_MVC_INDEX
	if "tabor" in combined or "reservoir" in combined or "brush" in combined or "park" in combined:
		return 8
	if "providence" in combined or "medical" in combined or "hospital" in combined:
		return 5
	if "fuel" in combined or "hazmat" in combined or "spill" in combined or "powell" in combined:
		return 6
	if "school" in combined or "elementary" in combined or "sunnyside" in combined or "academy" in combined or "seminary" in combined or "trillium" in combined or "parry" in combined:
		return 4
	if "care" in combined or "assisted" in combined or "belmont" in combined:
		return 7
	if "bagdad" in combined or "hawthorne" in combined or "commercial" in combined or "division" in combined or "buckman" in combined:
		return 1
	if "chavez" in combined or "residential" in combined or "laurelhurst" in combined or "coe" in combined:
		return 2

	# Deterministic fallback across the 8 callouts using target coords or name hash
	if call_dict.has("x") or call_dict.has("z"):
		var h: int = absi(roundi(float(call_dict.get("x", 0.0)) * 7.0 + float(call_dict.get("z", 0.0)) * 13.0))
		return (h % CALL_COUNT) + 1
	if not combined.strip_edges().is_empty():
		return (absi(combined.hash()) % CALL_COUNT) + 1
	return 1


func announce_dispatch(call_dict: Dictionary) -> void:
	## Plays authentic Station 9 Motorola Quick-Call II alerting tones followed cleanly
	## by the matching Portland BOEC dispatch voice callout WAV.
	_ensure_initialized()
	var call_idx := resolve_callout_index(call_dict)
	var summary := String(call_dict.get("name", "FMA 09 Dispatch #%d" % call_idx))
	if call_dict.has("category") and not String(call_dict["category"]).is_empty():
		summary = "%s (%s)" % [summary, String(call_dict["category"])]

	# Stop any prior radio announcement cleanly so voices never overlap
	_stop_dispatch_channels()
	_pending_call_idx = call_idx
	_pending_call_delay = 0.0
	_pending_call_summary = summary
	last_announced_callout = "boec_call_%02d.wav" % call_idx

	var radio_boost := cab_radio_boost_db if inside_cab else 0.0
	if _tones_player != null and _tones_player.is_inside_tree() and _tones_player.stream != null:
		_tones_player.volume_db = tones_volume_db + radio_boost
		_tones_player.play()
	else:
		# Fallback if tones WAV is missing: play voice directly
		_play_callout_wav(call_idx)
	dispatch_announced.emit(call_idx, summary)


func announce_mvc(address: String = "", play_tones: bool = false) -> void:
	## Plays the Portland BOEC Motor Vehicle Crash with Entrapment dispatch WAV (boec_call_03.wav).
	_ensure_initialized()
	var summary := "MVC with Entrapment"
	if not address.strip_edges().is_empty():
		summary += " — " + address.strip_edges()

	_stop_dispatch_channels()
	last_announced_callout = "boec_call_%02d.wav" % CALL_MVC_INDEX
	if play_tones and _tones_player != null and _tones_player.is_inside_tree() and _tones_player.stream != null:
		_pending_call_idx = CALL_MVC_INDEX
		_pending_call_delay = 0.0
		_pending_call_summary = summary
		_tones_player.volume_db = tones_volume_db + (cab_radio_boost_db if inside_cab else 0.0)
		_tones_player.play()
	else:
		_play_callout_wav(CALL_MVC_INDEX)
	dispatch_announced.emit(CALL_MVC_INDEX, summary)


func resolve_call_type(call_type: String) -> int:
	## Callout index (1..8) whose recording fits this call type, or 0 if none does.
	var k := call_type.to_lower().replace("_", " ").replace("-", " ").strip_edges()
	for word in CALL_TYPES_WITHOUT_VOICE:
		if word in k:
			return 0
	for row: Array in CALL_TYPE_VOICES:
		for word: String in row[1]:
			if word in k:
				return row[0]
	return 0


func announce_call_type(call_type: String, address: String = "") -> void:
	## Station 9 tones, then the matching voice callout, or a radio squelch burst if there is no recording.
	## The recordings name their own addresses, so show `address` on screen. dispatch_announced carries it,
	## with callout_index 0 when no voice played.
	_ensure_initialized()
	var call_idx := resolve_call_type(call_type)
	var summary := call_type.replace("_", " ").strip_edges().capitalize().replace("Mvc", "MVC")
	if summary.is_empty():
		summary = "FMA 09 Dispatch"
	if not address.strip_edges().is_empty():
		summary += " — " + address.strip_edges()

	_stop_dispatch_channels()
	_pending_call_summary = summary
	if call_idx > 0:
		_pending_call_idx = call_idx
		last_announced_callout = "boec_call_%02d.wav" % call_idx
	else:
		_pending_squelch = true
		last_announced_callout = TONES_PATH.get_file()
	if _tones_player != null and _tones_player.is_inside_tree() and _tones_player.stream != null:
		_tones_player.volume_db = tones_volume_db + (cab_radio_boost_db if inside_cab else 0.0)
		_tones_player.play()
	else:
		_pending_call_delay = 0.01   # no tones to wait for
	dispatch_announced.emit(call_idx, summary)


func play_station_tones() -> void:
	## Plays only the Station 9 Quick-Call II alerting chime without queuing a voice callout.
	_ensure_initialized()
	_pending_call_idx = -1
	_pending_squelch = false
	_pending_call_delay = 0.0
	if _tones_player != null and _tones_player.is_inside_tree() and _tones_player.stream != null:
		_tones_player.stop()
		_tones_player.volume_db = tones_volume_db + (cab_radio_boost_db if inside_cab else 0.0)
		_tones_player.play()


func play_status_radio(event_kind: String) -> void:
	## Plays short tactical radio PTT chirp + status chime for firefighter operations:
	##   - "hydrant" / "hydrant_connected" / "water"
	##   - "knockdown" / "fire_knockdown" / "extinguished"
	##   - "ceiling" / "ceiling_pulled" / "overhaul" / "vent"
	##   - default tactical radio unit status ack
	_ensure_initialized()
	if _status_player == null:
		return
	var k := event_kind.strip_edges().to_lower()
	var clip: AudioStreamWAV = _wav_status_ack
	if "hydrant" in k or "water" in k or "supply" in k:
		clip = _wav_status_hydrant
	elif "knockdown" in k or "extinguish" in k or "under_control" in k or "fire_out" in k:
		clip = _wav_status_knockdown
	elif "ceiling" in k or "pull" in k or "overhaul" in k or "vent" in k:
		clip = _wav_status_ceiling

	if clip != null and _status_player.is_inside_tree():
		_status_player.stop()
		_status_player.stream = clip
		_status_player.volume_db = status_volume_db + (cab_radio_boost_db if inside_cab else 0.0)
		_status_player.play()
		status_radio_played.emit(k)


func stop_radio() -> void:
	_stop_dispatch_channels()
	if _status_player != null:
		_status_player.stop()


func is_radio_busy() -> bool:
	var t_on := _tones_player != null and _tones_player.playing
	var v_on := _voice_player != null and _voice_player.playing
	return t_on or v_on or _pending_call_idx > 0 or _pending_squelch


func get_ambient_mix_state() -> Dictionary:
	return {
		"night_factor": _smoothed_night,
		"inside_cab": inside_cab,
		"day_db": _last_day_db,
		"night_db": _last_night_db,
		"day_playing": _amb_day_player != null and _amb_day_player.playing,
		"night_playing": _amb_night_player != null and _amb_night_player.playing,
		"tones_loaded": _wav_tones != null,
		"calls_loaded": _count_loaded_calls(),
	}


func _count_loaded_calls() -> int:
	var c := 0
	for w in _wav_calls:
		if w != null:
			c += 1
	return c


func _stop_dispatch_channels() -> void:
	_pending_call_idx = -1
	_pending_squelch = false
	_pending_call_delay = 0.0
	if _tones_player != null and _tones_player.playing:
		_tones_player.stop()
	if _voice_player != null and _voice_player.playing:
		_voice_player.stop()


func _on_tones_finished() -> void:
	if _pending_squelch or (_pending_call_idx >= 1 and _pending_call_idx <= CALL_COUNT):
		# Natural 100ms radio breath between Quick-Call tone drop and dispatcher keying up
		_pending_call_delay = 0.10


func _play_callout_wav(call_idx: int) -> void:
	var arr_idx := clampi(call_idx - 1, 0, _wav_calls.size() - 1)
	if _wav_calls.is_empty() or _wav_calls[arr_idx] == null:
		push_warning("BOECRadioAudio: callout WAV #%d is not loaded." % call_idx)
		return
	_play_voice_clip(_wav_calls[arr_idx])


func _play_voice_clip(clip: AudioStreamWAV) -> void:
	if _voice_player == null or not _voice_player.is_inside_tree():
		return
	_voice_player.stop()
	_voice_player.stream = clip
	_voice_player.volume_db = radio_volume_db + (cab_radio_boost_db if inside_cab else 0.0)
	_voice_player.play()


# ---------------------------------------------------------------------------
# Frame Update: Queued Dispatch Sequencing + Day/Night & Cab Ambient Crossfade
# ---------------------------------------------------------------------------

func _process(delta: float) -> void:
	var dt := clampf(delta, 0.0, 0.15)

	# 1. Fire queued BOEC voice callout smoothly right after Quick-Call tones finish
	if (_pending_call_idx > 0 or _pending_squelch) and _pending_call_delay > 0.0:
		_pending_call_delay -= dt
		if _pending_call_delay <= 0.0:
			var idx := _pending_call_idx
			_pending_call_idx = -1
			_pending_call_delay = 0.0
			if _pending_squelch:
				_pending_squelch = false
				_play_voice_clip(_wav_squelch)
			else:
				_play_callout_wav(idx)

	# 2. Auto-detect Engine 9 cab occupancy unless manually overridden
	if not _manual_cab_override:
		_update_auto_cab_detection(dt)

	# 3. Keep active radio players matched to cab/exterior radio gain
	var radio_boost := cab_radio_boost_db if inside_cab else 0.0
	if _tones_player != null and _tones_player.playing:
		_tones_player.volume_db = tones_volume_db + radio_boost
	if _voice_player != null and _voice_player.playing:
		_voice_player.volume_db = radio_volume_db + radio_boost

	# 4. Smoothly crossfade Portland day <-> night ambience & apply cab/rain/radio ducking
	_apply_ambient_mix(dt)


func _update_auto_cab_detection(dt: float) -> void:
	# Prefer SimAudioManager.engine_inside_cab or Engine9Controller (is_driven && is_first_person)
	if not is_instance_valid(_cached_audio_mgr) and not is_instance_valid(_cached_engine9):
		_sibling_scan_cd -= dt
		if _sibling_scan_cd <= 0.0:
			_sibling_scan_cd = 1.0
			var parent_node := get_parent()
			if parent_node != null:
				for c in parent_node.get_children():
					if c is SimAudioManager:
						_cached_audio_mgr = c
					elif c is Engine9Controller:
						_cached_engine9 = c
	if is_instance_valid(_cached_engine9):
		inside_cab = bool(_cached_engine9.get("is_driven")) and bool(_cached_engine9.get("is_first_person"))
	elif is_instance_valid(_cached_audio_mgr):
		inside_cab = bool(_cached_audio_mgr.get("engine_inside_cab"))


func _apply_ambient_mix(dt: float) -> void:
	if not ambient_enabled:
		_set_player_db(_amb_day_player, SILENT_DB)
		_set_player_db(_amb_night_player, SILENT_DB)
		_last_day_db = SILENT_DB
		_last_night_db = SILENT_DB
		return

	var target_night := clampf(weather_ctrl.night_factor, 0.0, 1.0) if weather_ctrl != null else 0.0
	var target_rain := clampf(weather_ctrl.rain_intensity, 0.0, 1.0) if weather_ctrl != null else 0.0
	var target_cab := 1.0 if inside_cab else 0.0
	var target_duck := 1.0 if is_radio_busy() else 0.0

	if dt > 0.0:
		_smoothed_night = lerpf(_smoothed_night, target_night, 1.0 - exp(-dt * 2.5))
		_smoothed_rain = lerpf(_smoothed_rain, target_rain, 1.0 - exp(-dt * 2.0))
		_smoothed_cab = lerpf(_smoothed_cab, target_cab, 1.0 - exp(-dt * 6.0))
		_voice_duck_env = lerpf(_voice_duck_env, target_duck, 1.0 - exp(-dt * 7.0))
	else:
		_smoothed_night = target_night
		_smoothed_rain = target_rain
		_smoothed_cab = target_cab
		_voice_duck_env = target_duck

	# Equal-power crossfade so total ambient energy stays smooth through Portland dusk & dawn
	var angle := _smoothed_night * PI * 0.5
	var day_gain := cos(angle)
	var night_gain := sin(angle)

	var shared_db := ambient_base_db
	shared_db += cab_ambient_duck_db * _smoothed_cab
	shared_db += rain_ambient_duck_db * _smoothed_rain
	shared_db += radio_voice_duck_db * _voice_duck_env

	_last_day_db = SILENT_DB if day_gain < 0.002 else maxf(SILENT_DB, shared_db + linear_to_db(day_gain))
	_last_night_db = SILENT_DB if night_gain < 0.002 else maxf(SILENT_DB, shared_db + linear_to_db(night_gain))

	_set_player_db(_amb_day_player, _last_day_db)
	_set_player_db(_amb_night_player, _last_night_db)


func _set_player_db(p: AudioStreamPlayer, vol_db: float) -> void:
	if p == null or p.stream == null or not p.is_inside_tree():
		return
	p.volume_db = vol_db
	if vol_db > SILENT_DB + 1.0 and not p.playing:
		p.play()
	elif vol_db <= SILENT_DB + 0.5 and p.playing:
		p.stop()


# ---------------------------------------------------------------------------
# Procedural Tactical Status Radio Chirps (Hydrant / Knockdown / Ceiling / Ack)
# ---------------------------------------------------------------------------

func _bake_status_radio_wavs() -> void:
	var rng := RandomNumberGenerator.new()
	rng.seed = 909503
	# Hydrant connected / water established: ascending confident double chime
	_wav_status_hydrant = _bake_radio_status_clip(rng, [880.0, 1318.5], [0.095, 0.145], 0.032)
	# Fire knockdown / under control: crisp 3-tone confirmation triad
	_wav_status_knockdown = _bake_radio_status_clip(rng, [987.8, 1174.7, 1480.0], [0.080, 0.080, 0.155], 0.025)
	# Ceiling pulled / overhaul: tactical high-low-high double chirp
	_wav_status_ceiling = _bake_radio_status_clip(rng, [1046.5, 784.0, 1046.5], [0.070, 0.070, 0.115], 0.022)
	# Default Motorola MDC-1200 inspired status ack chirp
	_wav_status_ack = _bake_radio_status_clip(rng, [1200.0, 1800.0], [0.060, 0.090], 0.018)
	# Dispatcher keys up with no recorded voice: open carrier, then the squelch closes
	_wav_squelch = _bake_squelch_burst(rng)


func _bake_squelch_burst(rng: RandomNumberGenerator) -> AudioStreamWAV:
	var n := int(0.62 * SR_STATUS)
	var buf := PackedFloat32Array()
	buf.resize(n)
	var hi := 0.0
	var lo := 0.0
	for i in range(n):
		var t := float(i) / SR_STATUS
		hi += (rng.randf_range(-1.0, 1.0) - hi) * 0.55
		lo += (hi - lo) * 0.10
		var level := 0.10 + 0.55 * exp(-t * 30.0)   # key-up crash settles to a quiet carrier
		if t > 0.40:
			level = 0.65 * minf(1.0, (t - 0.40) / 0.004)   # unkey: full noise until the squelch snaps shut
		if t > 0.58:
			level *= maxf(0.0, 1.0 - (t - 0.58) / 0.006)
		buf[i] = clampf((hi - lo) * 1.3 * level + 0.35 * sin(TAU * 1750.0 * t) * exp(-t * 240.0), -0.92, 0.92)
	return _samples_to_wav16(buf, SR_STATUS)


func _bake_radio_status_clip(
	rng: RandomNumberGenerator,
	freqs: Array[float],
	durs: Array[float],
	gap_s: float
) -> AudioStreamWAV:
	var pre_s := 0.065
	var post_s := 0.115
	var body_s := 0.0
	for i in range(freqs.size()):
		body_s += durs[i]
		if i < freqs.size() - 1:
			body_s += gap_s
	var total_s := pre_s + body_s + post_s
	var n := int(round(total_s * float(SR_STATUS)))
	var buf := PackedFloat32Array()
	buf.resize(n)

	# 1. Crisp PTT key-up burst + light carrier floor + end VHF squelch tail
	var bp_lo := 0.0
	var bp_hi := 0.0
	var tail_start := pre_s + body_s
	for i in range(n):
		var t := float(i) / float(SR_STATUS)
		var wn := rng.randf_range(-1.0, 1.0)
		bp_hi += (wn - bp_hi) * 0.42
		bp_lo += (bp_hi - bp_lo) * 0.10
		var band_n := (bp_hi - bp_lo) * 2.4

		var s := band_n * 0.024  # Subtle open-channel carrier hiss
		if t < pre_s:
			var click := sin(TAU * 1750.0 * t) * exp(-t * 240.0) * 0.34
			s += band_n * exp(-t * 36.0) * 0.18 + click
		elif t >= tail_start:
			var u := clampf((t - tail_start) / post_s, 0.0, 1.0)
			var tail_env := (0.04 + 0.16 * (u / 0.72)) if u < 0.72 else (0.20 * maxf(0.0, (1.0 - u) / 0.28))
			s += band_n * tail_env
		buf[i] = s

	# 2. Layer crisp status tone chimes (soft 6ms envelope + light 2nd harmonic)
	var cursor := pre_s
	for k in range(freqs.size()):
		var f_hz := freqs[k]
		var d_s := durs[k]
		var i0 := int(round(cursor * float(SR_STATUS)))
		var i1 := mini(n, int(round((cursor + d_s) * float(SR_STATUS))))
		for i in range(i0, i1):
			var lt := float(i - i0) / float(SR_STATUS)
			var env := minf(1.0, minf(lt, d_s - lt) / 0.006)
			var tone := (sin(TAU * f_hz * lt) + 0.10 * sin(TAU * 2.0 * f_hz * lt)) * 0.34 * env
			buf[i] = clampf(buf[i] + tone, -0.92, 0.92)
		cursor += d_s + gap_s

	# 3. Clean 4ms fade at both ends so zero clicks ever occur
	var edge := mini(int(0.004 * float(SR_STATUS)), n / 4)
	for i in range(edge):
		var w := float(i) / float(edge)
		buf[i] *= w
		buf[n - 1 - i] *= w

	return _samples_to_wav16(buf, SR_STATUS)


func _samples_to_wav16(samples: PackedFloat32Array, sr: int) -> AudioStreamWAV:
	var wav := AudioStreamWAV.new()
	wav.format = AudioStreamWAV.FORMAT_16_BITS
	wav.mix_rate = sr
	wav.stereo = false
	var bytes := PackedByteArray()
	bytes.resize(samples.size() * 2)
	for i in range(samples.size()):
		var v := clampi(roundi(samples[i] * 32760.0), -32768, 32767)
		bytes[i * 2] = v & 0xFF
		bytes[i * 2 + 1] = (v >> 8) & 0xFF
	wav.data = bytes
	return wav
