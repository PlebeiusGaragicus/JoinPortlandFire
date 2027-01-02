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
signal radio_caption(speaker: String, text: String)

const TACTICAL_ROLES: PackedStringArray = ["BOEC", "ENGINE9_OFFICER", "CHIEF_C4", "AMR_MEDIC"]
const TACTICAL_DISPLAY_NAMES := {
	"BOEC": "BOEC DISPATCH",
	"ENGINE9_OFFICER": "CAPT. LINDHOLM (E9)",
	"CHIEF_C4": "CHIEF VANCE (C4)",
	"AMR_MEDIC": "MEDIC 309 (AMR)",
}
const TACTICAL_PEAK_LIMIT: float = 0.82
const TACTICAL_CLIP_CACHE_MAX: int = 24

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

# Loaded .ogg / .wav assets, or the synthesized stand-ins when a build ships without them
var _wav_tones: AudioStream
var _wav_calls: Array[AudioStream] = []
var _wav_amb_day: AudioStream
var _wav_amb_night: AudioStream
var _synth_call: AudioStreamWAV
var _recorded_tones: bool = false
var _recorded_call_count: int = 0

# Pre-baked tactical status radio PTT chirps & chimes
var _wav_status_hydrant: AudioStreamWAV
var _wav_status_knockdown: AudioStreamWAV
var _wav_status_ceiling: AudioStreamWAV
var _wav_status_ack: AudioStreamWAV
var _wav_squelch: AudioStreamWAV

# LRU cache of synthesized procedural tactical radio clips (key: "%s|%s" % [role, clean_msg])
var _tactical_clip_cache: Dictionary = {}
var _tactical_clip_lru: Array[String] = []

# AudioStreamPlayers
var _tones_player: AudioStreamPlayer
var _voice_player: AudioStreamPlayer
var _status_player: AudioStreamPlayer
var _tactical_player: AudioStreamPlayer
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
	_wav_tones = _load_recording(TONES_PATH)
	_recorded_tones = _wav_tones != null
	if not _recorded_tones:
		_wav_tones = _synth_two_tone_page(0.42, 0.62)
	_wav_calls.clear()
	_recorded_call_count = 0
	for i in range(1, CALL_COUNT + 1):
		var clip := _load_recording("%s/boec_call_%02d.wav" % [AUDIO_DIR, i])
		if clip != null:
			_recorded_call_count += 1
		else:
			if _synth_call == null:
				_synth_call = _synth_two_tone_page(0.11, 0.16)
			clip = _synth_call
		_wav_calls.append(clip)
	# No stand-in for the ambience: a missing city bed is silence, never a looping chime
	_wav_amb_day = _load_ambience(AMB_DAY_PATH)
	_wav_amb_night = _load_ambience(AMB_NIGHT_PATH)


func _load_recording(wav_path: String) -> AudioStream:
	## Compact .ogg first, then the imported .wav (both work inside an exported .pck), then the raw .wav on disk.
	## Returns null without logging when the build has none of them.
	for path: String in [wav_path.get_basename() + ".ogg", wav_path]:
		if _is_loadable(path):
			var res := ResourceLoader.load(path) as AudioStream
			if res != null and res.get_length() > 0.05:
				return res
	return _load_raw_wav(wav_path)


func _load_ambience(wav_path: String) -> AudioStream:
	# Raw PCM before the imported copy: only 16-bit data can get the loop-seam padding in _enable_seamless_loop()
	var stream: AudioStream = null
	if not _is_loadable(wav_path.get_basename() + ".ogg"):
		stream = _load_raw_wav(wav_path)
	if stream == null:
		stream = _load_recording(wav_path)
		if stream != null:
			stream = stream.duplicate() as AudioStream   # the loop settings must not leak into the shared resource
	if stream is AudioStreamWAV:
		_enable_seamless_loop(stream as AudioStreamWAV)
	elif stream is AudioStreamOggVorbis:
		(stream as AudioStreamOggVorbis).loop = true
	return stream


static func _is_loadable(path: String) -> bool:
	if not ResourceLoader.exists(path):
		return false
	# In a fresh clone the .import file is there but the imported data is not, and load() would print errors
	var import_path := path + ".import"
	if not FileAccess.file_exists(import_path):
		return true
	var cfg := ConfigFile.new()
	if cfg.load(import_path) != OK:
		return false
	var target := str(cfg.get_value("remap", "path", ""))
	return not target.is_empty() and FileAccess.file_exists(target)


static func _load_raw_wav(path: String) -> AudioStreamWAV:
	if not FileAccess.file_exists(path):
		return null
	var f := FileAccess.open(path, FileAccess.READ)
	if f == null or f.get_length() < 44:
		return null
	var head := f.get_buffer(12)
	f.close()
	# Git LFS pointers and truncated files would make load_from_file() print errors
	if head.slice(0, 4).get_string_from_ascii() != "RIFF" or head.slice(8, 12).get_string_from_ascii() != "WAVE":
		return null
	var wav := AudioStreamWAV.load_from_file(path)
	return wav if wav != null and wav.get_length() > 0.05 else null


static func _synth_two_tone_page(a_s: float, b_s: float) -> AudioStreamWAV:
	## Station 9 two-tone page (569.1 then 855.5 Hz) and a squelch tail, for builds without the recordings.
	## 11 kHz covers the radio voice band, and keeps this under 3 ms.
	const SR := 11025
	const TAIL_S := 0.13
	var n_a := int(a_s * SR)
	var n_tone := n_a + int(b_s * SR)
	var n := n_tone + int(TAIL_S * SR)
	var bytes := PackedByteArray()
	bytes.resize(n * 2)
	var w := TAU * 569.1 / SR
	var ph := 0.0
	for i in range(n_tone):
		if i == n_a:
			w = TAU * 855.5 / SR             # phase carries over, so the step does not click
		ph += w
		bytes.encode_s16(i * 2, int(sin(ph) * 15000.0 * minf(1.0, minf(i, n_tone - i) * 0.015)))
	var rng := RandomNumberGenerator.new()
	rng.seed = 909909
	var hi := 0.0
	var lo := 0.0
	var n_tail := n - n_tone
	for i in range(n_tail):
		hi += (rng.randf_range(-1.0, 1.0) - hi) * 0.75
		lo += (hi - lo) * 0.18
		bytes.encode_s16((n_tone + i) * 2, int((hi - lo) * 13000.0 * minf(1.0, minf(i * 0.03, (n_tail - i) * 0.02))))
	var wav := AudioStreamWAV.new()
	wav.format = AudioStreamWAV.FORMAT_16_BITS
	wav.mix_rate = SR
	wav.data = bytes
	return wav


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
	_status_player.playback_type = AudioServer.PLAYBACK_TYPE_STREAM
	add_child(_status_player)

	_tactical_player = AudioStreamPlayer.new()
	_tactical_player.name = "BOEC_Tactical_Fireground_Radio"
	_tactical_player.volume_db = radio_volume_db
	_tactical_player.playback_type = AudioServer.PLAYBACK_TYPE_STREAM
	add_child(_tactical_player)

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
		# Not in the tree yet: nothing to wait for
		_play_callout_wav(call_idx)
	dispatch_announced.emit(call_idx, summary)
	radio_caption.emit(TACTICAL_DISPLAY_NAMES["BOEC"], summary)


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
	radio_caption.emit(TACTICAL_DISPLAY_NAMES["BOEC"], summary)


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
	radio_caption.emit(TACTICAL_DISPLAY_NAMES["BOEC"], summary)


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
	## Immediately stops active playback on all radio audio players, clears any queued
	## radio transmissions, and clears active radio subtitle captions so calls never bleed.
	_stop_dispatch_channels()
	if _status_player != null:
		_status_player.stop()
	if _tactical_player != null:
		_tactical_player.stop()
	_voice_duck_env = 0.0
	radio_caption.emit("", "")


func is_radio_busy() -> bool:
	var t_on := _tones_player != null and _tones_player.playing
	var v_on := _voice_player != null and _voice_player.playing
	var st_on := _status_player != null and _status_player.playing
	var tac_on := _tactical_player != null and _tactical_player.playing
	return t_on or v_on or st_on or tac_on or _pending_call_idx > 0 or _pending_squelch


func get_tactical_profiles() -> PackedStringArray:
	return TACTICAL_ROLES


func normalize_speaker_role(speaker_role: String) -> String:
	var k := speaker_role.strip_edges().to_upper().replace("-", "_").replace(" ", "_")
	if k in TACTICAL_ROLES:
		return k
	if "OFFICER" in k or "LINDHOLM" in k or "E9" in k or "ENGINE9" in k or "CAPT" in k:
		return "ENGINE9_OFFICER"
	if "CHIEF" in k or "VANCE" in k or "C4" in k or "BATTALION" in k:
		return "CHIEF_C4"
	if "AMR" in k or "MEDIC" in k or "EMS" in k or "309" in k:
		return "AMR_MEDIC"
	return "BOEC"


func announce_tactical_transmission(speaker_role: String, message: String, display_speaker: String = "") -> void:
	## Plays a zero-dependency procedural Motorola APX MDC-1200 + distinct bandpass formant radio
	## transmission + squelch tail for BOEC, ENGINE9_OFFICER, CHIEF_C4, or AMR_MEDIC, and emits radio_caption.
	## Optional `display_speaker` overrides the HUD caption badge (e.g. "FF REYES (E9)") while keeping the
	## normalized `speaker_role` voice/mic audio profile and full 2-arg backwards compatibility.
	_ensure_initialized()
	var role := normalize_speaker_role(speaker_role)
	var clean_msg := message.strip_edges()
	if clean_msg.is_empty():
		clean_msg = "Copy, standing by on FMA 09 tactical."
	var resolved_speaker := display_speaker.strip_edges()
	if resolved_speaker.is_empty():
		resolved_speaker = str(TACTICAL_DISPLAY_NAMES.get(role, role))
	var clip := synthesize_tactical_clip(role, clean_msg)
	last_announced_callout = "%s: %s" % [role, clean_msg]
	if _tactical_player != null and _tactical_player.is_inside_tree() and clip != null:
		_tactical_player.stop()
		_tactical_player.stream = clip
		_tactical_player.volume_db = radio_volume_db + (cab_radio_boost_db if inside_cab else 0.0)
		_tactical_player.play()
	radio_caption.emit(resolved_speaker, clean_msg)


func synthesize_tactical_clip(speaker_role: String, message: String) -> AudioStreamWAV:
	## Procedurally synthesizes an authentic Motorola APX MDC-1200 pre-key chirp, profile-distinct
	## bandpass formant cadence, and post-transmission VHF/P25 squelch tail (peak <= 0.82).
	## Results are cached in an LRU dictionary (max 24 entries) so repeated messages incur zero hitch.
	var role := normalize_speaker_role(speaker_role)
	var clean_msg := message.strip_edges()
	var cache_key := "%s|%s" % [role, clean_msg]
	if _tactical_clip_cache.has(cache_key):
		var cached := _tactical_clip_cache[cache_key] as AudioStreamWAV
		if cached != null:
			_tactical_clip_lru.erase(cache_key)
			_tactical_clip_lru.append(cache_key)
			return cached
	var rng := RandomNumberGenerator.new()
	rng.seed = int(absi(role.hash() * 31 + clean_msg.hash() + 9091200))

	# Distinct radio voice/mic profiles for all 4 Portland emergency channels
	var f0_base := 196.0
	var f1_base := 560.0
	var f2_base := 1620.0
	var syllable_rate := 5.2
	var bp_hi_a := 0.56
	var bp_lo_a := 0.09
	var hiss_floor := 0.020
	var fireground_crackle := 0.0
	var ems_telemetry := false
	var locution_chime := false
	var drive_g := 1.45
	var mdc_bits: int = 0xB5A3
	var tail_dur := 0.115

	match role:
		"BOEC":
			# Clean dispatch center console + Portland Station 9 locution ping
			f0_base = 198.0
			f1_base = 590.0
			f2_base = 1780.0
			syllable_rate = 5.0
			bp_hi_a = 0.62
			bp_lo_a = 0.08
			hiss_floor = 0.014
			locution_chime = true
			drive_g = 1.25
			mdc_bits = 0x9091
			tail_dur = 0.095
		"ENGINE9_OFFICER":
			# Capt. Lindholm — handheld lapel mic with subtle fireground hiss & crackle
			f0_base = 142.0
			f1_base = 510.0
			f2_base = 1480.0
			syllable_rate = 5.8
			bp_hi_a = 0.50
			bp_lo_a = 0.12
			hiss_floor = 0.068
			fireground_crackle = 0.24
			drive_g = 1.85
			mdc_bits = 0xE901
			tail_dur = 0.145
		"CHIEF_C4":
			# Battalion Chief Vance — deep command channel mobile dash mic
			f0_base = 106.0
			f1_base = 420.0
			f2_base = 1220.0
			syllable_rate = 4.3
			bp_hi_a = 0.44
			bp_lo_a = 0.065
			hiss_floor = 0.036
			drive_g = 1.65
			mdc_bits = 0xC404
			tail_dur = 0.130
		"AMR_MEDIC":
			# Medic 309 — EMS telemetry / ambulance cab mic
			f0_base = 176.0
			f1_base = 640.0
			f2_base = 1920.0
			syllable_rate = 6.2
			bp_hi_a = 0.64
			bp_lo_a = 0.14
			hiss_floor = 0.048
			ems_telemetry = true
			drive_g = 1.55
			mdc_bits = 0x309A
			tail_dur = 0.120

	var pre_locution_s := 0.14 if locution_chime else 0.0
	var mdc_s := 0.105
	var gap_s := 0.045
	var word_count := maxi(2, clean_msg.split(" ", false).size())
	var body_s := clampf(float(word_count) * (1.15 / syllable_rate) + 0.35, 0.55, 1.35)
	var total_s := pre_locution_s + mdc_s + gap_s + body_s + tail_dur
	var n := int(round(total_s * float(SR_STATUS)))
	var buf := PackedFloat32Array()
	buf.resize(n)

	# 1. Optional BOEC Portland Station 9 locution pre-chime (clean quick 569->855 Hz console cue)
	var cursor_i := 0
	if locution_chime:
		var n_loc := int(round(pre_locution_s * float(SR_STATUS)))
		for i in range(n_loc):
			var t := float(i) / float(SR_STATUS)
			var f_hz := 569.1 if t < 0.068 else 855.5
			var seg_t := t if t < 0.068 else (t - 0.068)
			var seg_d := 0.068 if t < 0.068 else (pre_locution_s - 0.068)
			var env := minf(1.0, minf(seg_t, seg_d - seg_t) / 0.005)
			buf[i] = (sin(TAU * f_hz * t) * 0.78 + sin(TAU * f_hz * 2.0 * t) * 0.12) * env * 0.42
		cursor_i = n_loc

	# 2. Authentic Motorola APX MDC-1200 MSK 1200/1800 Hz pre-key chirp (phase-continuous 1200 bps)
	var n_mdc := int(round(mdc_s * float(SR_STATUS)))
	var mdc_ph := 0.0
	var bit_samples := maxi(1, int(round(float(SR_STATUS) / 1200.0)))
	for i in range(n_mdc):
		var bit_idx := i / bit_samples
		var bit_val := (mdc_bits >> (bit_idx % 16)) & 1
		var hz := 1800.0 if bit_val == 1 else 1200.0
		mdc_ph += TAU * hz / float(SR_STATUS)
		var env := minf(1.0, minf(float(i), float(n_mdc - 1 - i)) / 48.0)
		var out_idx := cursor_i + i
		if out_idx < n:
			buf[out_idx] += sin(mdc_ph) * 0.36 * env
	cursor_i += n_mdc + int(round(gap_s * float(SR_STATUS)))

	# 3. Profile-specific bandpass vocal formant cadence + channel ambience
	var n_body := int(round(body_s * float(SR_STATUS)))
	var glot_ph := 0.0
	var f1_y1 := 0.0; var f1_y2 := 0.0
	var f2_y1 := 0.0; var f2_y2 := 0.0
	var bp_hi := 0.0; var bp_lo := 0.0
	var crack_env := 0.0
	var syl_len := maxi(1, int(round(float(SR_STATUS) / syllable_rate)))
	var msg_len := maxi(1, clean_msg.length())

	for i in range(n_body):
		var out_idx := cursor_i + i
		if out_idx >= n:
			break
		var t := float(i) / float(SR_STATUS)
		var syl_idx := i / syl_len
		var syl_u := float(i % syl_len) / float(syl_len)
		var ch_code := clean_msg.unicode_at(syl_idx % msg_len) if not clean_msg.is_empty() else (65 + syl_idx)
		var is_pause := (ch_code == 32 or ch_code == 44 or ch_code == 46) and (syl_idx % 4 == 3)

		# Pitch intonation contour & vowel formant shift per syllable
		var pitch_var := 1.0 + 0.08 * sin(float(syl_idx) * 1.7 + float(ch_code % 7)) - 0.06 * (t / body_s)
		var f0 := f0_base * pitch_var
		glot_ph += f0 / float(SR_STATUS)
		if glot_ph >= 1.0:
			glot_ph -= 1.0
		# Soft sawtooth-like glottal excitation
		var glot := (1.0 - 2.0 * glot_ph) * (0.65 + 0.35 * sin(TAU * glot_ph))

		var v_sel := float(ch_code % 5) / 4.0
		var f1_hz := f1_base * lerpf(0.84, 1.24, v_sel)
		var f2_hz := f2_base * lerpf(0.82, 1.20, 1.0 - v_sel)
		var w1 := TAU * f1_hz / float(SR_STATUS)
		var w2 := TAU * f2_hz / float(SR_STATUS)
		var r1 := 0.945
		var r2 := 0.930
		var f1 := 2.0 * r1 * cos(w1) * f1_y1 - r1 * r1 * f1_y2 + glot * 0.14
		f1_y2 = f1_y1; f1_y1 = f1
		var f2 := 2.0 * r2 * cos(w2) * f2_y1 - r2 * r2 * f2_y2 + glot * 0.09
		f2_y2 = f2_y1; f2_y1 = f2

		var wn := rng.randf_range(-1.0, 1.0)
		var syl_env := 0.0 if is_pause else (sin(PI * clampf(syl_u, 0.0, 1.0)) * (0.72 + 0.28 * sin(PI * clampf(syl_u * 2.0, 0.0, 1.0))))
		var fric := wn * 0.16 * (1.0 if (syl_u < 0.16 or syl_u > 0.86) and not is_pause else 0.0)
		var raw := (f1 * 0.65 + f2 * 0.45 + fric) * syl_env

		# Channel ambience: lapel fireground crackle / mobile low hum / EMS telemetry pulse
		var amb := wn * hiss_floor
		if fireground_crackle > 0.0:
			if wn > 0.994:
				crack_env = 0.75
			crack_env *= 0.93
			amb += wn * crack_env * fireground_crackle
		elif ems_telemetry:
			var beat_u := fmod(t, 0.78)
			if beat_u < 0.055:
				var b_env := sin(PI * beat_u / 0.055)
				amb += sin(TAU * 2048.0 * t) * 0.085 * b_env
		elif role == "CHIEF_C4":
			amb += sin(TAU * 92.0 * t) * 0.032

		# Radio bandpass + PTT soft-limiter saturation
		var sig := tanh((raw + amb) * drive_g)
		bp_hi += (sig - bp_hi) * bp_hi_a
		bp_lo += (bp_hi - bp_lo) * bp_lo_a
		buf[out_idx] = (bp_hi - bp_lo) * 1.65

	# 4. Post-transmission VHF/P25 squelch tail ("KSSSHK!")
	var tail_start := mini(n, cursor_i + n_body)
	var tail_n := maxi(1, n - tail_start)
	var sq_hi := 0.0
	var sq_lo := 0.0
	for i in range(tail_n):
		var out_idx := tail_start + i
		var u := float(i) / float(tail_n)
		var wn := rng.randf_range(-1.0, 1.0)
		sq_hi += (wn - sq_hi) * 0.56
		sq_lo += (sq_hi - sq_lo) * 0.11
		var env := 0.08 + 0.58 * minf(1.0, u / 0.14) if u < 0.70 else 0.66 * maxf(0.0, (1.0 - u) / 0.30)
		var unkey_click := sin(TAU * 1650.0 * (float(i) / float(SR_STATUS))) * exp(-u * 18.0) * 0.18
		buf[out_idx] = (sq_hi - sq_lo) * env * 1.45 + unkey_click

	# Peak-limit strictly <= TACTICAL_PEAK_LIMIT (0.82) + smooth 4 ms fades at both ends
	var peak := 0.00001
	for v in buf:
		peak = maxf(peak, absf(v))
	var norm_g := clampf(TACTICAL_PEAK_LIMIT / peak, 0.0, 8.0)
	var edge := mini(int(0.004 * float(SR_STATUS)), n / 4)
	for i in range(n):
		var v := buf[i] * norm_g
		if i < edge:
			v *= float(i) / float(edge)
		elif n - 1 - i < edge:
			v *= float(n - 1 - i) / float(edge)
		buf[i] = clampf(v, -TACTICAL_PEAK_LIMIT, TACTICAL_PEAK_LIMIT)

	var wav := _samples_to_wav16(buf, SR_STATUS)
	_cache_tactical_clip(cache_key, wav)
	return wav


func _cache_tactical_clip(cache_key: String, wav: AudioStreamWAV) -> void:
	if wav == null:
		return
	_tactical_clip_cache[cache_key] = wav
	_tactical_clip_lru.erase(cache_key)
	_tactical_clip_lru.append(cache_key)
	while _tactical_clip_cache.size() > TACTICAL_CLIP_CACHE_MAX:
		if not _tactical_clip_lru.is_empty():
			var oldest_key: String = _tactical_clip_lru.pop_front()
			_tactical_clip_cache.erase(oldest_key)
		else:
			var fallback_key: Variant = _tactical_clip_cache.keys()[0]
			_tactical_clip_cache.erase(fallback_key)


func get_ambient_mix_state() -> Dictionary:
	return {
		"night_factor": _smoothed_night,
		"inside_cab": inside_cab,
		"day_db": _last_day_db,
		"night_db": _last_night_db,
		"day_playing": _amb_day_player != null and _amb_day_player.playing,
		"night_playing": _amb_night_player != null and _amb_night_player.playing,
		"tones_loaded": _recorded_tones,
		"calls_loaded": _recorded_call_count,
		"calls_synthesized": _wav_calls.size() - _recorded_call_count,
	}


func _stop_dispatch_channels() -> void:
	_pending_call_idx = -1
	_pending_squelch = false
	_pending_call_delay = 0.0
	_pending_call_summary = ""
	if _tones_player != null:
		_tones_player.stop()
	if _voice_player != null:
		_voice_player.stop()


func _on_tones_finished() -> void:
	if _pending_squelch or (_pending_call_idx >= 1 and _pending_call_idx <= CALL_COUNT):
		# Natural 100ms radio breath between Quick-Call tone drop and dispatcher keying up
		_pending_call_delay = 0.10


func _play_callout_wav(call_idx: int) -> void:
	var arr_idx := clampi(call_idx - 1, 0, _wav_calls.size() - 1)
	if _wav_calls.is_empty():
		return
	_play_voice_clip(_wav_calls[arr_idx])


func _play_voice_clip(clip: AudioStream) -> void:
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
	if _tactical_player != null and _tactical_player.playing:
		_tactical_player.volume_db = radio_volume_db + radio_boost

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
