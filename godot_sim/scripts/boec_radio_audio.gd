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
signal mayday_channel_lock_changed(locked: bool, channel: String, reason: String)

const TACTICAL_ROLES: PackedStringArray = ["BOEC", "ENGINE9_OFFICER", "CHIEF_C4", "AMR_MEDIC"]
const TACTICAL_DISPLAY_NAMES := {
	"BOEC": "BOEC DISPATCH",
	"ENGINE9_OFFICER": "CAPT. LINDHOLM (E9)",
	"CHIEF_C4": "CHIEF VANCE (C4)",
	"AMR_MEDIC": "MEDIC 309 (AMR)",
}
const TACTICAL_PEAK_LIMIT: float = 0.82
const TACTICAL_CLIP_CACHE_MAX: int = 24

# Non-overlapping VHF/800 MHz radio channel queue priorities & turnaround timing
const RADIO_PRIORITY_STATUS: int = 0
const RADIO_PRIORITY_TACTICAL: int = 1
const RADIO_PRIORITY_DISPATCH: int = 2
const RADIO_PRIORITY_EMERGENCY: int = 3
const RADIO_QUEUE_MAX: int = 6
const RADIO_CHANNEL_BREATH_S: float = 0.24
const RADIO_EMERGENCY_BREATH_S: float = 0.08
const TONES_TO_VOICE_BREATH_S: float = 0.14
const PREALERT_TO_TONES_GAP_S: float = 0.06
const DEFAULT_TACTICAL_CHANNEL: String = "TAC-2"

## Authentic Portland Fire & Rescue Station 9 (FMA 09) neighborhoods, talkgroups & landmark corridors
const FMA09_DISTRICTS := {
	"Hawthorne": {
		"talkgroup": "TAC-2",
		"keywords": ["hawthorne", "bagdad", "fred meyer", "3702", "3805", "3628", "3739", "clay", "madison"],
		"dispatch_line": "Box Alarm, Hawthorne District — Engine 9, Engine 19, Truck 19, Battalion 4, respond on TAC-2.",
	},
	"Belmont": {
		"talkgroup": "TAC-2",
		"keywords": ["belmont", "horse brass", "4534", "4014", "yamhill", "morrison", "alder", "belmont firehouse"],
		"dispatch_line": "Box Alarm, Belmont Corridor — Engine 9, Engine 19, Truck 19, Battalion 4, respond on TAC-2.",
	},
	"Division": {
		"talkgroup": "TAC-2",
		"keywords": ["division", "clinton", "ivon", "caruthers", "sherman", "grant", "lincoln"],
		"dispatch_line": "Box Alarm, SE Division Corridor — Engine 9, Engine 19, Truck 19, Battalion 4, respond on TAC-2.",
	},
	"Laurelhurst": {
		"talkgroup": "TAC-2",
		"keywords": ["laurelhurst", "firwood", "glisan", "burnside", "peacock", "coe", "stark", "providence"],
		"dispatch_line": "Box Alarm, Laurelhurst District — Engine 9, Engine 19, Truck 19, Battalion 4, respond on TAC-2.",
	},
	"Mt. Tabor": {
		"talkgroup": "TAC-3",
		"keywords": ["tabor", "mt tabor", "mt. tabor", "reservoir", "60th", "50th", "thorburn"],
		"dispatch_line": "Box Alarm, Mt. Tabor District — Engine 9, Engine 19, Truck 19, Battalion 4, respond on TAC-3.",
	},
	"Sunnyside": {
		"talkgroup": "TAC-2",
		"keywords": ["sunnyside", "salmon", "taylor", "main", "market", "34th", "35th", "37th", "39th", "chavez", "1713", "1734", "1800", "1722", "1737"],
		"dispatch_line": "Box Alarm, Sunnyside / SE 39th Corridor — Engine 9, Engine 19, Truck 19, Battalion 4, respond on TAC-2.",
	},
	"Buckman": {
		"talkgroup": "TAC-2",
		"keywords": ["buckman", "20th", "26th", "28th", "30th", "32nd", "washington", "central eastside"],
		"dispatch_line": "Box Alarm, Buckman District — Engine 9, Engine 19, Truck 19, Battalion 4, respond on TAC-2.",
	},
	"Creston": {
		"talkgroup": "TAC-3",
		"keywords": ["creston", "kenilworth", "powell", "42nd", "45th", "47th", "52nd", "woodward", "taggart"],
		"dispatch_line": "Box Alarm, Creston-Kenilworth — Engine 9, Engine 19, Truck 19, Battalion 4, respond on TAC-3.",
	},
}

## Authentic FMA 09 cross-street table keyed by normalized address tokens (longest/specific checked first)
const FMA09_CROSS_STREETS: Array = [
	["1713 se 39th", "SE Hawthorne Blvd & SE Market St"],
	["1734 se 39th", "SE Hawthorne Blvd & SE Market St"],
	["1722 se 39th", "SE Hawthorne Blvd & SE Market St"],
	["1737 se cesar", "SE Hawthorne Blvd & SE Market St"],
	["1800 se 39th", "SE Market St & SE Mill St"],
	["3930 se salmon", "SE Cesar E Chavez Blvd & SE 40th Ave"],
	["3914 se taylor", "SE Cesar E Chavez Blvd & SE 40th Ave"],
	["3702 se hawthorne", "SE 37th Ave & SE 38th Ave"],
	["bagdad", "SE 37th Ave & SE 38th Ave"],
	["3739 se hawthorne", "SE 37th Ave & SE 38th Ave"],
	["3628 se hawthorne", "SE 36th Ave & SE 37th Ave"],
	["3805 se hawthorne", "SE 38th Ave & SE Cesar E Chavez Blvd"],
	["fred meyer", "SE 38th Ave & SE Cesar E Chavez Blvd"],
	["4534 se belmont", "SE 45th Ave & SE 46th Ave"],
	["horse brass", "SE 45th Ave & SE 46th Ave"],
	["4014 se belmont", "SE 40th Ave & SE 41st Ave"],
	["3421 se salmon", "SE 34th Ave & SE 35th Ave"],
	["sunnyside", "SE 34th Ave & SE 35th Ave"],
	["firwood", "SE Cesar E Chavez Blvd & SE Stark St"],
	["laurelhurst", "SE Cesar E Chavez Blvd & SE Stark St"],
	["providence", "NE 47th Ave & NE Glisan St"],
	["mt. tabor", "SE 60th Ave & SE Salmon St"],
	["mt tabor", "SE 60th Ave & SE Salmon St"],
	["belmont firehouse", "SE 35th Ave & SE 36th Ave"],
	["richmond", "SE 41st Ave & SE 42nd Ave"],
	["glencoe", "SE 50th Ave & SE 52nd Ave"],
	["western seminary", "SE 55th Ave & SE Hawthorne Blvd"],
	["parry", "SE 34th Ave & SE Powell Blvd"],
	["trillium", "SE 34th Ave & SE Powell Blvd"],
	["belmont academy", "SE 38th Ave & SE Cesar E Chavez Blvd"],
	["coe circle", "NE Cesar E Chavez Blvd & NE Glisan St"],
	["chavez & se hawthorne", "SE 38th Ave & SE 40th Ave"],
	["belmont st & se 37th", "SE 36th Ave & SE 38th Ave"],
	["division st & se 39th", "SE 38th Ave & SE 40th Ave"],
	["chavez & se division", "SE 38th Ave & SE 40th Ave"],
	["hawthorne blvd & se 34th", "SE 33rd Ave & SE 35th Ave"],
	["chavez & se stark", "SE 38th Ave & SE 40th Ave"],
	["hawthorne & se 37th", "SE 36th Ave & SE 38th Ave"],
	["belmont & se 34th", "SE 33rd Ave & SE 35th Ave"],
	["chavez & se main", "SE Salmon St & SE Madison St"],
	["40th ave & se yamhill", "SE Cesar E Chavez Blvd & SE 41st Ave"],
	["division & 20th", "SE 20th Ave & SE 21st Ave"],
]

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
var last_dispatch_phrase: String = ""
var active_tactical_channel: String = DEFAULT_TACTICAL_CHANNEL
var prealert_chime_enabled: bool = true
var auto_fireground_comms_enabled: bool = true

# Loaded .ogg / .wav assets, or the synthesized stand-ins when a build ships without them
var _wav_prealert: AudioStreamWAV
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
var _prealert_player: AudioStreamPlayer
var _tones_player: AudioStreamPlayer
var _voice_player: AudioStreamPlayer
var _status_player: AudioStreamPlayer
var _tactical_player: AudioStreamPlayer
var _amb_day_player: AudioStreamPlayer
var _amb_night_player: AudioStreamPlayer

# Playback & smoothing state
var _initialized: bool = false
var _pending_tones_after_prealert: bool = false
var _pending_tones_delay: float = 0.0
var _pending_call_idx: int = -1
var _pending_call_delay: float = 0.0
var _pending_call_summary: String = ""
var _pending_squelch: bool = false
var _mayday_priority_locked: bool = false
var _mayday_lock_channel: String = DEFAULT_TACTICAL_CHANNEL
var _mayday_lock_reason: String = ""
var _smoothed_night: float = 0.0
var _smoothed_cab: float = 0.0
var _smoothed_rain: float = 0.0
var _voice_duck_env: float = 0.0
var _manual_cab_override: bool = false
var _cached_audio_mgr: Node = null
var _cached_engine9: Node = null
var _cached_fire_engine: Node = null
var _sibling_scan_cd: float = 0.0
var _last_day_db: float = SILENT_DB
var _last_night_db: float = SILENT_DB

# Non-overlapping priority radio queue & Blue Card ICS fireground state
var _radio_queue: Array[Dictionary] = []
var _channel_breath_t: float = 0.0
var _active_tx_priority: int = -1
var _last_active_msg: String = ""
var _active_incident_addr: String = ""
var _active_incident_type: String = ""
var _ics_poll_accum: float = 0.0
var _ics_on_scene_s: float = 0.0
var _ics_sent_sizeup: bool = false
var _ics_sent_utilities: bool = false
var _ics_sent_can: bool = false
var _ics_sent_par: bool = false
var _ics_sent_evac: bool = false
var _ics_sent_knockdown: bool = false
var _ics_sent_backdraft_eaves: bool = false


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
	_wav_prealert = synthesize_station_prealert_chime()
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


static func _apply_vhf_bandpass_inplace(buf: PackedFloat32Array, sr: int) -> void:
	## Cascaded 320 Hz HPF + 2850 Hz LPF + subtle 1.85 kHz Motorola speaker presence filter for crisp VHF cadence.
	var n := buf.size()
	if n < 4 or sr <= 0:
		return
	var dt := 1.0 / float(sr)
	var rc_hp := 1.0 / (TAU * 320.0)
	var a_hp := rc_hp / (rc_hp + dt)
	var rc_lp := 1.0 / (TAU * 2850.0)
	var a_lp := dt / (rc_lp + dt)
	var w_p := TAU * 1850.0 / float(sr)
	var c_p := 2.0 * 0.80 * cos(w_p)
	var r2_p := 0.80 * 0.80

	var hp_y := 0.0
	var hp_x := 0.0
	var lp1 := 0.0
	var lp2 := 0.0
	var p1 := 0.0
	var p2 := 0.0
	for i in range(n):
		var x := buf[i]
		hp_y = a_hp * (hp_y + x - hp_x)
		hp_x = x
		lp1 += (hp_y - lp1) * a_lp
		lp2 += (lp1 - lp2) * a_lp
		var pres := c_p * p1 - r2_p * p2 + lp2 * 0.16
		p2 = p1
		p1 = pres
		buf[i] = clampf(lp2 * 1.12 + pres * 0.24, -TACTICAL_PEAK_LIMIT, TACTICAL_PEAK_LIMIT)


static func synthesize_station_prealert_chime() -> AudioStreamWAV:
	## PF&R station house pre-alert dual-tone chime (Locution ramp-up chime: warm 659.25 Hz -> 880.0 Hz
	## harmonic chime with soft acoustic decay, waking the bay speakers cleanly before Quick-Call II tones).
	const SR := SR_STATUS
	var d1 := 0.115
	var gap := 0.028
	var d2 := 0.155
	var total := d1 + gap + d2 + 0.030
	var n := int(round(total * float(SR)))
	var buf := PackedFloat32Array()
	buf.resize(n)
	var n1 := int(round(d1 * float(SR)))
	var n_gap := int(round(gap * float(SR)))
	var n2_start := n1 + n_gap
	var n2 := int(round(d2 * float(SR)))

	for i in range(n1):
		var t := float(i) / float(SR)
		var env := minf(1.0, t / 0.010) * exp(-t * 7.5)
		var s := sin(TAU * 659.25 * t) * 0.72 + sin(TAU * 1318.5 * t) * 0.20 + sin(TAU * 1977.75 * t) * 0.06
		buf[i] += s * env * 0.50

	for i in range(n2):
		var idx := n2_start + i
		if idx >= n:
			break
		var t := float(i) / float(SR)
		var env := minf(1.0, t / 0.010) * exp(-t * 6.5) * minf(1.0, float(n2 - i) / 140.0)
		var s := sin(TAU * 880.0 * t) * 0.74 + sin(TAU * 1760.0 * t) * 0.18 + sin(TAU * 2640.0 * t) * 0.05
		buf[idx] += s * env * 0.54

	var wav := AudioStreamWAV.new()
	wav.format = AudioStreamWAV.FORMAT_16_BITS
	wav.mix_rate = SR
	wav.stereo = false
	var bytes := PackedByteArray()
	bytes.resize(n * 2)
	for i in range(n):
		var v := clampi(roundi(clampf(buf[i], -TACTICAL_PEAK_LIMIT, TACTICAL_PEAK_LIMIT) * 32760.0), -32768, 32767)
		bytes.encode_s16(i * 2, v)
	wav.data = bytes
	return wav


static func _synth_two_tone_page(a_s: float, b_s: float) -> AudioStreamWAV:
	## Authentic PF&R Station 9 Motorola Quick-Call II two-tone page (569.1 Hz -> 855.5 Hz)
	## shaped through a 320-2850 Hz VHF radio bandpass with crisp PTT key-click and squelch tail snap.
	const SR := SR_STATUS
	const CLICK_S := 0.016
	const TAIL_S := 0.135
	var n_click := int(CLICK_S * SR)
	var n_a := int(a_s * SR)
	var n_tone := n_a + int(b_s * SR)
	var n_tail := int(TAIL_S * SR)
	var n := n_click + n_tone + n_tail
	var buf := PackedFloat32Array()
	buf.resize(n)

	# 1. Crisp VHF repeater key-up click
	for i in range(n_click):
		var t := float(i) / float(SR)
		buf[i] = (sin(TAU * 1850.0 * t) * 0.34 + sin(TAU * 2900.0 * t) * 0.16) * exp(-t * 240.0)

	# 2. Phase-continuous Quick-Call II reed pair (569.1 Hz -> 855.5 Hz) with light station speaker harmonics
	var w := TAU * 569.1 / float(SR)
	var ph := 0.0
	for i in range(n_tone):
		if i == n_a:
			w = TAU * 855.5 / float(SR)
		ph += w
		var env := minf(1.0, minf(float(i), float(n_tone - i)) / 140.0)
		buf[n_click + i] = (sin(ph) * 0.78 + sin(ph * 2.0) * 0.08 + sin(ph * 3.0) * 0.03) * 0.56 * env

	# 3. Crisp VHF unkey click -> band-limited squelch tail -> gate close thump
	var rng := RandomNumberGenerator.new()
	rng.seed = 909909
	var hi := 0.0
	var lo := 0.0
	var tail_off := n_click + n_tone
	for i in range(n_tail):
		var u := float(i) / float(maxi(1, n_tail))
		var lt := float(i) / float(SR)
		hi += (rng.randf_range(-1.0, 1.0) - hi) * 0.62
		lo += (hi - lo) * 0.14
		var env := (0.12 + 0.52 * minf(1.0, u / 0.12)) if u < 0.74 else (0.64 * maxf(0.0, (1.0 - u) / 0.26))
		var unkey := sin(TAU * 1720.0 * lt) * exp(-u * 24.0) * 0.22
		var thump := sin(TAU * 185.0 * maxf(0.0, (u - 0.74) * TAIL_S)) * exp(-maxf(0.0, (u - 0.74) * TAIL_S) * 115.0) * 0.18 if u > 0.74 else 0.0
		buf[tail_off + i] = (hi - lo) * env * 0.92 + unkey + thump

	_apply_vhf_bandpass_inplace(buf, SR)
	var bytes := PackedByteArray()
	bytes.resize(n * 2)
	for i in range(n):
		bytes.encode_s16(i * 2, clampi(roundi(buf[i] * 32760.0), -32768, 32767))
	var wav := AudioStreamWAV.new()
	wav.format = AudioStreamWAV.FORMAT_16_BITS
	wav.mix_rate = SR
	wav.stereo = false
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
	_prealert_player = AudioStreamPlayer.new()
	_prealert_player.name = "BOEC_Station9_PreAlert"
	_prealert_player.stream = _wav_prealert
	_prealert_player.volume_db = tones_volume_db - 1.5
	_prealert_player.finished.connect(_on_prealert_finished)
	add_child(_prealert_player)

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
	if "fuel" in combined or "hazmat" in combined or "spill" in combined or "powell" in combined or "creston" in combined:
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
	## Plays authentic PF&R station house pre-alert dual-tone chime -> Station 9 Motorola Quick-Call II
	## alerting tones -> matching Portland BOEC dispatch voice callout WAV with authentic BOEC cadence.
	_ensure_initialized()
	var call_idx := resolve_callout_index(call_dict)
	var summary := String(call_dict.get("name", "FMA 09 Dispatch #%d" % call_idx))
	if call_dict.has("category") and not String(call_dict["category"]).is_empty():
		summary = "%s (%s)" % [summary, String(call_dict["category"])]

	# Stop any prior radio announcement cleanly so voices never overlap
	_stop_dispatch_channels()
	_reset_ics_milestones()
	_active_incident_addr = String(call_dict.get("address", call_dict.get("name", ""))).strip_edges()
	_active_incident_type = String(call_dict.get("call_type", call_dict.get("category", ""))).strip_edges().to_lower()
	_pending_call_idx = call_idx
	_pending_call_delay = 0.0
	_pending_call_summary = summary
	_active_tx_priority = RADIO_PRIORITY_DISPATCH
	last_announced_callout = "boec_call_%02d.wav" % call_idx

	var wpos := Vector3(float(call_dict.get("x", 0.0)), 0.0, float(call_dict.get("z", 0.0))) if call_dict.has("x") else Vector3.INF
	var district := resolve_fma09_district(_active_incident_addr if not _active_incident_addr.is_empty() else summary, wpos)
	active_tactical_channel = resolve_tactical_channel(_active_incident_type, district)
	var x_st := String(call_dict.get("cross_streets", "")).strip_edges()
	var box_blk := String(call_dict.get("box", "")).strip_edges()
	var phrase := format_boec_dispatch_phrase(
		_active_incident_type if not _active_incident_type.is_empty() else "structure_fire",
		_active_incident_addr if not _active_incident_addr.is_empty() else summary,
		x_st,
		box_blk,
		wpos
	)
	last_dispatch_phrase = phrase

	_trigger_station_tone_out(call_idx)
	dispatch_announced.emit(call_idx, summary)
	radio_caption.emit(TACTICAL_DISPLAY_NAMES["BOEC"], phrase)


func announce_mvc(address: String = "", play_tones: bool = false) -> void:
	## Plays the Portland BOEC Motor Vehicle Crash with Entrapment dispatch WAV (boec_call_03.wav).
	_ensure_initialized()
	var clean_addr := address.strip_edges()
	var summary := "MVC with Entrapment"
	if not clean_addr.is_empty():
		summary += " — " + clean_addr

	_stop_dispatch_channels()
	_reset_ics_milestones()
	_active_incident_addr = clean_addr
	_active_incident_type = "mvc"
	active_tactical_channel = resolve_tactical_channel("mvc", resolve_fma09_district(clean_addr))
	_active_tx_priority = RADIO_PRIORITY_DISPATCH
	last_announced_callout = "boec_call_%02d.wav" % CALL_MVC_INDEX
	var phrase := format_boec_dispatch_phrase("mvc", clean_addr if not clean_addr.is_empty() else "SE Cesar E Chavez & SE Hawthorne Blvd")
	last_dispatch_phrase = phrase
	if play_tones:
		_pending_call_idx = CALL_MVC_INDEX
		_pending_call_delay = 0.0
		_pending_call_summary = summary
		_trigger_station_tone_out(CALL_MVC_INDEX)
	else:
		_play_callout_wav(CALL_MVC_INDEX)
	dispatch_announced.emit(CALL_MVC_INDEX, summary)
	radio_caption.emit(TACTICAL_DISPLAY_NAMES["BOEC"], phrase)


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
	## Station 9 pre-alert dual-tone chime -> Quick-Call II tones -> matching voice callout or crisp VHF squelch burst.
	## Emits authentic Portland BOEC Box Alarm / cross-street / TAC-2 radio phrasing on `radio_caption`.
	_ensure_initialized()
	var call_idx := resolve_call_type(call_type)
	var clean_addr := address.strip_edges()
	var summary := call_type.replace("_", " ").strip_edges().capitalize().replace("Mvc", "MVC")
	if summary.is_empty():
		summary = "FMA 09 Dispatch"
	if not clean_addr.is_empty():
		summary += " — " + clean_addr

	_stop_dispatch_channels()
	_reset_ics_milestones()
	_active_incident_addr = clean_addr
	_active_incident_type = call_type.strip_edges().to_lower()
	_pending_call_summary = summary
	_active_tx_priority = RADIO_PRIORITY_DISPATCH
	if call_idx > 0:
		_pending_call_idx = call_idx
		last_announced_callout = "boec_call_%02d.wav" % call_idx
	else:
		_pending_squelch = true
		last_announced_callout = TONES_PATH.get_file()
	var district := resolve_fma09_district(_active_incident_addr)
	active_tactical_channel = resolve_tactical_channel(_active_incident_type, district)
	var phrase := format_boec_dispatch_phrase(
		_active_incident_type,
		clean_addr if not clean_addr.is_empty() else "FMA 09",
		"",
		"",
		Vector3.INF
	)
	last_dispatch_phrase = phrase
	_trigger_station_tone_out(call_idx)
	dispatch_announced.emit(call_idx, summary)
	radio_caption.emit(TACTICAL_DISPLAY_NAMES["BOEC"], phrase)


func _trigger_station_tone_out(fallback_call_idx: int) -> void:
	var radio_boost := cab_radio_boost_db if inside_cab else 0.0
	if prealert_chime_enabled and _prealert_player != null and _prealert_player.is_inside_tree() and _prealert_player.stream != null:
		_pending_tones_after_prealert = true
		_pending_tones_delay = 0.0
		_prealert_player.stop()
		_prealert_player.volume_db = tones_volume_db - 1.5 + radio_boost
		_prealert_player.play()
	elif _tones_player != null and _tones_player.is_inside_tree() and _tones_player.stream != null:
		_tones_player.stop()
		_tones_player.volume_db = tones_volume_db + radio_boost
		_tones_player.play()
	else:
		if fallback_call_idx > 0:
			_play_callout_wav(fallback_call_idx)
		else:
			_pending_call_delay = 0.01


func play_station_prealert_chime() -> void:
	## Plays only the PF&R station house pre-alert dual-tone chime.
	_ensure_initialized()
	if _prealert_player != null and _prealert_player.is_inside_tree() and _prealert_player.stream != null:
		_pending_tones_after_prealert = false
		_prealert_player.stop()
		_prealert_player.volume_db = tones_volume_db - 1.5 + (cab_radio_boost_db if inside_cab else 0.0)
		_prealert_player.play()


func play_station_tones() -> void:
	## Plays the PF&R station house pre-alert dual-tone chime + Station 9 Quick-Call II alerting tones without queuing a voice callout.
	_ensure_initialized()
	_pending_call_idx = -1
	_pending_squelch = false
	_pending_call_delay = 0.0
	_trigger_station_tone_out(0)


func play_status_radio(event_kind: String) -> void:
	## Plays short tactical radio PTT chirp + status chime for firefighter operations without overlapping
	## active voice transmissions:
	##   - "hydrant" / "hydrant_connected" / "water"
	##   - "knockdown" / "fire_knockdown" / "extinguished"
	##   - "ceiling" / "ceiling_pulled" / "overhaul" / "vent"
	##   - default tactical radio unit status ack
	_ensure_initialized()
	if _status_player == null:
		return
	var k := event_kind.strip_edges().to_lower()
	if _mayday_priority_locked:
		return
	if _is_channel_actively_transmitting() or _channel_breath_t > 0.0:
		_enqueue_radio_item({"kind": "status", "event_kind": k, "priority": RADIO_PRIORITY_STATUS, "dedupe_key": "status|" + k})
	else:
		_play_status_now(k)

	# Follow major fireground status milestones with authentic PF&R Ops radio confirmation (non-overlapping!)
	if ("knockdown" in k or "extinguish" in k or "fire_out" in k) and not _ics_sent_knockdown:
		_ics_sent_knockdown = true
		announce_fireground_warning("knockdown_steam", {"address": _active_incident_addr})
	elif ("ceiling" in k or "pull" in k) and is_inside_tree():
		announce_fireground_warning("ceiling_pulled", {"address": _active_incident_addr})


func _play_status_now(k: String) -> void:
	var clip: AudioStreamWAV = _wav_status_ack
	if "hydrant" in k or "water" in k or "supply" in k:
		clip = _wav_status_hydrant
	elif "knockdown" in k or "extinguish" in k or "under_control" in k or "fire_out" in k:
		clip = _wav_status_knockdown
	elif "ceiling" in k or "pull" in k or "overhaul" in k or "vent" in k:
		clip = _wav_status_ceiling

	if clip != null and _status_player != null and _status_player.is_inside_tree():
		_status_player.stop()
		_status_player.stream = clip
		_status_player.volume_db = status_volume_db + (cab_radio_boost_db if inside_cab else 0.0)
		_status_player.play()
		_active_tx_priority = RADIO_PRIORITY_STATUS
		status_radio_played.emit(k)


func stop_radio() -> void:
	## Immediately stops active playback on all radio audio players, clears any queued
	## radio transmissions, and clears active radio subtitle captions so calls never bleed.
	_stop_dispatch_channels()
	_radio_queue.clear()
	_channel_breath_t = 0.0
	_active_tx_priority = -1
	_last_active_msg = ""
	_reset_ics_milestones()
	if _status_player != null:
		_status_player.stop()
	if _tactical_player != null:
		_tactical_player.stop()
	_voice_duck_env = 0.0
	radio_caption.emit("", "")


func get_queue_size() -> int:
	return _radio_queue.size()


func clear_radio_queue() -> void:
	_radio_queue.clear()


func _is_channel_actively_transmitting() -> bool:
	var pa_on := _prealert_player != null and _prealert_player.playing
	var t_on := _tones_player != null and _tones_player.playing
	var v_on := _voice_player != null and _voice_player.playing
	var st_on := _status_player != null and _status_player.playing
	var tac_on := _tactical_player != null and _tactical_player.playing
	return pa_on or t_on or v_on or st_on or tac_on or _pending_tones_after_prealert or _pending_call_idx > 0 or _pending_squelch


func set_mayday_priority_lock(locked: bool, channel: String = "", reason: String = "") -> void:
	## Enforces NFPA 1407 / PF&R TAC-2 priority traffic hold during an active MAYDAY.
	var resolved_ch := channel.strip_edges()
	if resolved_ch.is_empty():
		resolved_ch = active_tactical_channel if not active_tactical_channel.is_empty() else DEFAULT_TACTICAL_CHANNEL
	var changed := (_mayday_priority_locked != locked) or (locked and _mayday_lock_channel != resolved_ch)
	_mayday_priority_locked = locked
	_mayday_lock_channel = resolved_ch
	_mayday_lock_reason = reason.strip_edges() if locked else ""
	if locked:
		# Purge non-emergency queued radio traffic so TAC-2 stays strictly clear for MAYDAY & RIT!
		var kept: Array[Dictionary] = []
		for item: Dictionary in _radio_queue:
			if int(item.get("priority", RADIO_PRIORITY_TACTICAL)) >= RADIO_PRIORITY_EMERGENCY:
				kept.append(item)
		_radio_queue = kept
	if changed:
		mayday_channel_lock_changed.emit(_mayday_priority_locked, _mayday_lock_channel, _mayday_lock_reason)


func is_mayday_priority_locked() -> bool:
	return _mayday_priority_locked


func get_active_tactical_channel() -> String:
	return _mayday_lock_channel if _mayday_priority_locked else active_tactical_channel


func is_radio_busy() -> bool:
	return _is_channel_actively_transmitting() or not _radio_queue.is_empty() or _channel_breath_t > 0.0


func get_tactical_profiles() -> PackedStringArray:
	return TACTICAL_ROLES


func normalize_speaker_role(speaker_role: String) -> String:
	var k := speaker_role.strip_edges().to_upper().replace("-", "_").replace(" ", "_")
	if k in TACTICAL_ROLES:
		return k
	if "OFFICER" in k or "LINDHOLM" in k or "E9" in k or "ENGINE9" in k or "CAPT" in k or "INTERIOR" in k or "TRUCK" in k or "T25" in k:
		return "ENGINE9_OFFICER"
	if "CHIEF" in k or "VANCE" in k or "C4" in k or "BATTALION" in k or "COMMAND" in k:
		return "CHIEF_C4"
	if "AMR" in k or "MEDIC" in k or "EMS" in k or "309" in k:
		return "AMR_MEDIC"
	return "BOEC"


func resolve_fma09_district(address: String, world_pos: Vector3 = Vector3.INF) -> String:
	## Resolves any Station 9 FMA 09 address or Godot world coordinate to its authentic Portland neighborhood.
	var low := address.strip_edges().to_lower()
	for district_name: String in FMA09_DISTRICTS.keys():
		var info: Dictionary = FMA09_DISTRICTS[district_name]
		var keywords: Array = info.get("keywords", [])
		for kw: String in keywords:
			if kw in low:
				return district_name
	if world_pos.is_finite():
		var gx := world_pos.x
		var gz := world_pos.z
		if gx > 900.0 and gz > -1050.0 and gz < 300.0:
			return "Mt. Tabor"
		if gz < -920.0:
			return "Laurelhurst"
		if gx < -650.0 and gz < 200.0:
			return "Buckman"
		if gz > 820.0:
			return "Creston"
		if gz > 420.0:
			return "Division"
		if gz < -520.0:
			return "Belmont"
		if absf(gz + 156.0) < 120.0 and gx < 450.0:
			return "Hawthorne"
		return "Sunnyside"
	return "FMA 09"


func _talkgroup_for_district(district: String) -> String:
	if FMA09_DISTRICTS.has(district):
		return str((FMA09_DISTRICTS[district] as Dictionary).get("talkgroup", DEFAULT_TACTICAL_CHANNEL))
	return DEFAULT_TACTICAL_CHANNEL


static func resolve_cross_streets(address: String, world_pos: Vector3 = Vector3.INF) -> String:
	## Resolves authentic FMA 09 Portland cross streets for BOEC CAD dispatch phrasing.
	var low := address.strip_edges().to_lower()
	for entry: Array in FMA09_CROSS_STREETS:
		if String(entry[0]) in low:
			return String(entry[1])
	# Street-corridor fallback when a street name is present without a catalog match
	if "hawthorne" in low:
		return "SE 37th Ave & SE Cesar E Chavez Blvd"
	if "belmont" in low:
		return "SE 37th Ave & SE Cesar E Chavez Blvd"
	if "division" in low:
		return "SE Cesar E Chavez Blvd & SE 40th Ave"
	if "salmon" in low or "taylor" in low or "yamhill" in low or "main" in low:
		return "SE 37th Ave & SE Cesar E Chavez Blvd"
	if "stark" in low or "burnside" in low or "glisan" in low:
		return "SE Cesar E Chavez Blvd & SE 47th Ave"
	if "powell" in low:
		return "SE Cesar E Chavez Blvd & SE 52nd Ave"
	if "39th" in low or "chavez" in low:
		return "SE Hawthorne Blvd & SE Market St"
	if world_pos.is_finite():
		var ew := "SE Hawthorne Blvd"
		if world_pos.z < -1150.0:
			ew = "E Burnside St"
		elif world_pos.z < -800.0:
			ew = "SE Stark St"
		elif world_pos.z < -520.0:
			ew = "SE Belmont St"
		elif world_pos.z < -260.0:
			ew = "SE Salmon St"
		elif world_pos.z > 1050.0:
			ew = "SE Powell Blvd"
		elif world_pos.z > 350.0:
			ew = "SE Division St"
		var ns := "SE Cesar E Chavez Blvd"
		if world_pos.x < -750.0:
			ns = "SE 30th Ave"
		elif world_pos.x < -380.0:
			ns = "SE 34th Ave"
		elif world_pos.x < -140.0:
			ns = "SE 37th Ave"
		elif world_pos.x > 1200.0:
			ns = "SE 60th Ave"
		elif world_pos.x > 680.0:
			ns = "SE 50th Ave"
		elif world_pos.x > 260.0:
			ns = "SE 45th Ave"
		return "%s & %s" % [ns, ew]
	return "SE Hawthorne Blvd & SE Market St"


static func resolve_tactical_channel(call_type: String, district: String = "FMA 09") -> String:
	var k := call_type.strip_edges().to_lower().replace(" ", "_")
	if "gas" in k or "hazmat" in k or "fuel" in k:
		return "TAC-3"
	if "medical" in k or "overdose" in k or "cardiac" in k:
		return "OPS-1"
	if district == "Mt. Tabor" or district == "Creston":
		return "TAC-3" if ("brush" in k or "wildland" in k) else "TAC-2"
	return "TAC-2"


static func resolve_alarm_and_units(call_type: String) -> Dictionary:
	var k := call_type.strip_edges().to_lower().replace(" ", "_")
	match k:
		"structure_fire", "residential", "house_fire":
			return {"alarm": "Box Alarm, Residential Fire", "units": "Engine 9, Engine 19, Truck 19, Battalion 4"}
		"commercial_fire", "commercial":
			return {"alarm": "Box Alarm, Commercial Fire", "units": "Engine 9, Engine 19, Truck 19, Battalion 4"}
		"car_fire", "vehicle_fire":
			return {"alarm": "Vehicle Fire", "units": "Engine 9, Engine 19"}
		"car_into_building":
			return {"alarm": "Technical Rescue, Vehicle Into Building", "units": "Engine 9, Truck 19, Battalion 4, Medic 309"}
		"mvc", "crash":
			return {"alarm": "Motor Vehicle Crash", "units": "Engine 9, Truck 19, Medic 309"}
		"gas_leak", "hazmat":
			return {"alarm": "HazMat Response, Natural Gas Leak", "units": "Engine 9, Truck 19, Battalion 4"}
		"medical_overdose", "overdose":
			return {"alarm": "Code 3 Medical, Unresponsive Overdose", "units": "Engine 9, Medic 309"}
		"medical":
			return {"alarm": "Code 3 Medical Emergency", "units": "Engine 9, Medic 309"}
		_:
			return {"alarm": "Box Alarm, Residential Fire", "units": "Engine 9, Engine 19, Truck 19, Battalion 4"}


static func format_boec_dispatch_phrase(
	call_type: String,
	address: String,
	cross_streets: String = "",
	box_block: String = "",
	world_pos: Vector3 = Vector3.INF
) -> String:
	## Formats authentic Portland BOEC radio cadence:
	## "Box Alarm, Residential Fire, 1713 SE 39th Ave, cross streets SE Hawthorne Blvd & SE Market St,
	##  Engine 9, Engine 19, Truck 19, Battalion 4, respond on TAC-2"
	var clean_addr := address.strip_edges()
	if clean_addr.is_empty():
		clean_addr = "1713 SE 39th Ave"
	var x_st := cross_streets.strip_edges()
	if x_st.is_empty():
		x_st = resolve_cross_streets(clean_addr, world_pos)
	var spec := resolve_alarm_and_units(call_type)
	var tac := resolve_tactical_channel(call_type)
	var blk_tag := (", Fire Block %s" % box_block.strip_edges()) if not box_block.strip_edges().is_empty() else ""
	return "%s, %s%s, cross streets %s, %s, respond on %s" % [
		str(spec["alarm"]),
		clean_addr,
		blk_tag,
		x_st,
		str(spec["units"]),
		tac,
	]


func _units_for_call_type(call_type: String) -> String:
	return str(resolve_alarm_and_units(call_type)["units"])


func format_command_name(address: String, world_pos: Vector3 = Vector3.INF) -> String:
	## Formats authentic Blue Card / PF&R street-named Command (e.g. "39th Street Command", "Hawthorne Command").
	var low := address.strip_edges().to_lower()
	if "39th" in low or "chavez" in low:
		return "39th Street Command"
	if "hawthorne" in low or "bagdad" in low or "fred meyer" in low:
		return "Hawthorne Command"
	if "belmont" in low or "horse brass" in low:
		return "Belmont Command"
	if "division" in low:
		return "Division Command"
	if "salmon" in low:
		return "Salmon Street Command"
	if "taylor" in low:
		return "Taylor Street Command"
	if "stark" in low:
		return "Stark Street Command"
	if "powell" in low:
		return "Powell Command"
	if "glisan" in low:
		return "Glisan Command"
	if "burnside" in low:
		return "Burnside Command"
	var dist := resolve_fma09_district(address, world_pos)
	if dist != "FMA 09":
		return "%s Command" % dist
	return "39th Street Command"


func get_fma09_district_callouts() -> Dictionary:
	## Returns authentic Portland Fire & Rescue FMA 09 district dispatch templates keyed by neighborhood.
	var out: Dictionary = {}
	for district_name: String in FMA09_DISTRICTS.keys():
		var info: Dictionary = FMA09_DISTRICTS[district_name]
		out[district_name] = {
			"talkgroup": str(info.get("talkgroup", "Ops 1")),
			"dispatch_line": str(info.get("dispatch_line", "")),
		}
	return out


func get_fireground_callout(warning_kind: String, context: Dictionary = {}) -> Dictionary:
	## Returns an authentic Portland Fire & Rescue ICS / Blue Card Command radio transmission payload:
	## {"role", "speaker", "message", "priority"}.
	var kind := warning_kind.strip_edges().to_lower().replace("-", "_").replace(" ", "_")
	var addr := str(context.get("address", _active_incident_addr)).strip_edges()
	var raw_pos: Variant = context.get("pos", Vector3.INF)
	var wpos: Vector3 = raw_pos as Vector3 if raw_pos is Vector3 else Vector3.INF
	var district := resolve_fma09_district(addr, wpos)
	var cmd_name := format_command_name(addr, wpos)
	var tac := get_active_tactical_channel() if not active_tactical_channel.is_empty() else _talkgroup_for_district(district)
	var display_addr := addr if not addr.is_empty() else ("%s District" % district)

	match kind:
		"mayday_hold_traffic", "mayday_hold":
			return {
				"role": "CHIEF_C4",
				"speaker": TACTICAL_DISPLAY_NAMES["CHIEF_C4"],
				"message": "ALL COMPANIES ON %s, HOLD TRAFFIC FOR MAYDAY! Battalion 4 copies Mayday Engine 9 — RIT deployed immediately!" % tac,
				"priority": RADIO_PRIORITY_EMERGENCY,
			}
		"initial_sizeup", "sizeup", "on_scene_sizeup":
			return {
				"role": "ENGINE9_OFFICER",
				"speaker": TACTICAL_DISPLAY_NAMES["ENGINE9_OFFICER"],
				"message": "BOEC and companies on %s, Engine 9 on scene, 2-story wood-frame residential, heavy turbulent brown smoke pushing from the eaves, offensive strategy, establishing %s, Engine 9 stretching 1.75 off the preconnect for fire attack, primary search — Engine 19 secure water supply, Truck 19 for vertical vent!" % [tac, cmd_name],
				"priority": RADIO_PRIORITY_TACTICAL,
			}
		"commercial_sizeup":
			return {
				"role": "ENGINE9_OFFICER",
				"speaker": TACTICAL_DISPLAY_NAMES["ENGINE9_OFFICER"],
				"message": "Companies on %s, Engine 9 on scene, commercial storefront at %s, heavy pressurized smoke banking from the roofline, offensive strategy, establishing %s, stretching 1.75 off the preconnect for fire attack, primary search — Truck 19 for vertical vent!" % [tac, display_addr, cmd_name],
				"priority": RADIO_PRIORITY_TACTICAL,
			}
		"command_transfer", "staging_c4", "command_established":
			return {
				"role": "CHIEF_C4",
				"speaker": TACTICAL_DISPLAY_NAMES["CHIEF_C4"],
				"message": "BOEC on %s, Battalion 4 on scene at %s, assuming %s — Command Post Alpha curbside strictly outside the 1.5x collapse zone, Engine 19 and Truck 19 staging clear of Engine 9's pump panel!" % [tac, display_addr, cmd_name],
				"priority": RADIO_PRIORITY_TACTICAL,
			}
		"backdraft_eaves", "brown_smoke_eaves", "attic_push":
			return {
				"role": "CHIEF_C4",
				"speaker": TACTICAL_DISPLAY_NAMES["CHIEF_C4"],
				"message": "Engine 9, Battalion 4 — heavy turbulent brown smoke pushing from the eaves, zero visibility inside, watch for backdraft before forcing entry!",
				"priority": RADIO_PRIORITY_EMERGENCY,
			}
		"backdraft_primed", "pumping_black":
			return {
				"role": "CHIEF_C4",
				"speaker": TACTICAL_DISPLAY_NAMES["CHIEF_C4"],
				"message": "HOLD ENTRY, Engine 9! Battalion 4 from Side Alpha — pressurized black smoke pulsing at the sills, classic backdraft conditions! Vertical vent BEFORE forcing entry!",
				"priority": RADIO_PRIORITY_EMERGENCY,
			}
		"backdraft_inrush", "backdraft_blast":
			return {
				"role": "CHIEF_C4",
				"speaker": TACTICAL_DISPLAY_NAMES["CHIEF_C4"],
				"message": "ALL COMPANIES, EMERGENCY TRAFFIC — SMOKE INRUSH AT ALPHA DOOR, BACKDRAFT IMMINENT! GET DOWN AND CLEAR THE OPENING!",
				"priority": RADIO_PRIORITY_EMERGENCY,
			}
		"flashover_imminent", "rollover":
			return {
				"role": "ENGINE9_OFFICER",
				"speaker": "INTERIOR OFFICER (E9)",
				"message": "%s, Engine 9 Interior — extreme heat banking to the floor, orange rollover across the ceiling! Flashover imminent — cooling overhead right now!" % cmd_name,
				"priority": RADIO_PRIORITY_EMERGENCY,
			}
		"flashover_warning":
			return {
				"role": "CHIEF_C4",
				"speaker": TACTICAL_DISPLAY_NAMES["CHIEF_C4"],
				"message": "Engine 9, Battalion 4 — flow path roaring at Alpha, turbulent black turning orange! Flashover imminent — cool the overhead or withdraw!",
				"priority": RADIO_PRIORITY_EMERGENCY,
			}
		"knockdown_steam", "steam_shift", "fire_knockdown":
			return {
				"role": "CHIEF_C4",
				"speaker": TACTICAL_DISPLAY_NAMES["CHIEF_C4"],
				"message": "All companies, heavy fire knockdown — transitioning to white steam, checking attic extension!",
				"priority": RADIO_PRIORITY_TACTICAL,
			}
		"can_interior_attack", "can_report":
			return {
				"role": "ENGINE9_OFFICER",
				"speaker": TACTICAL_DISPLAY_NAMES["ENGINE9_OFFICER"],
				"message": "%s, Engine 9 CAN report on %s — Conditions: high heat, zero visibility, dark smoke banking to two feet; Actions: advancing 1.75 attack line on seat of fire, primary search underway; Needs: vertical ventilation from Truck 19 and Engine 19 backup line on Alpha!" % [cmd_name, tac],
				"priority": RADIO_PRIORITY_TACTICAL,
			}
		"can_attic_extension":
			return {
				"role": "ENGINE9_OFFICER",
				"speaker": TACTICAL_DISPLAY_NAMES["ENGINE9_OFFICER"],
				"message": "%s, Engine 9 CAN report on %s — Conditions: fire extending into concealed attic joists; Actions: pulling ceiling and hitting overhead hotspots; Needs: Truck 19 roof check and spare Scott cylinders from C4!" % [cmd_name, tac],
				"priority": RADIO_PRIORITY_TACTICAL,
			}
		"can_knockdown":
			return {
				"role": "ENGINE9_OFFICER",
				"speaker": TACTICAL_DISPLAY_NAMES["ENGINE9_OFFICER"],
				"message": "%s, Engine 9 CAN report — Conditions: main body knocked down, white steam lifting; Actions: overhauling void spaces with TIC; Needs: positive-pressure fan at Alpha!" % cmd_name,
				"priority": RADIO_PRIORITY_TACTICAL,
			}
		"can_medic_triage":
			return {
				"role": "AMR_MEDIC",
				"speaker": TACTICAL_DISPLAY_NAMES["AMR_MEDIC"],
				"message": "%s, Medic 309 CAN report — Conditions: patient stable on Alpha curb outside collapse zone; Actions: high-flow O2 and trauma exam complete; Needs: clear egress lane for Legacy Emanuel transport!" % cmd_name,
				"priority": RADIO_PRIORITY_TACTICAL,
			}
		"par_request", "par_check":
			return {
				"role": "CHIEF_C4",
				"speaker": TACTICAL_DISPLAY_NAMES["CHIEF_C4"],
				"message": "All companies on %s, %s — elapsed-time benchmark, give me a PAR check! Engine 9, Engine 19, Truck 19, report crew count and lowest air bottle!" % [tac, cmd_name],
				"priority": RADIO_PRIORITY_TACTICAL,
			}
		"par_response_e9", "par_response":
			return {
				"role": "ENGINE9_OFFICER",
				"speaker": TACTICAL_DISPLAY_NAMES["ENGINE9_OFFICER"],
				"message": "%s, Engine 9 — PAR of 4, all crew accounted for on the attack line, lowest 3M Scott cylinder at 2900 PSI!" % cmd_name,
				"priority": RADIO_PRIORITY_TACTICAL,
			}
		"par_emergency_evac":
			return {
				"role": "CHIEF_C4",
				"speaker": TACTICAL_DISPLAY_NAMES["CHIEF_C4"],
				"message": "ALL COMPANIES, EMERGENCY TRAFFIC — CONDUCTING EMERGENCY PAR ON %s! Engine 9, Engine 19, Truck 19, confirm all personnel out of the 1.5x collapse zone!" % tac,
				"priority": RADIO_PRIORITY_EMERGENCY,
			}
		"utility_control", "utilities_secured":
			return {
				"role": "ENGINE9_OFFICER",
				"speaker": "TRUCK 19 / UTILITIES",
				"message": "%s, utilities update — gas and electric secured on Charlie side, gas meter locked off and main panel shut down!" % cmd_name,
				"priority": RADIO_PRIORITY_TACTICAL,
			}
		"gas_leak_control":
			return {
				"role": "CHIEF_C4",
				"speaker": TACTICAL_DISPLAY_NAMES["CHIEF_C4"],
				"message": "BOEC, Battalion 4 — utilities isolated upwind in %s, NW Natural en route, perimeter secured on %s!" % [district, tac],
				"priority": RADIO_PRIORITY_TACTICAL,
			}
		"emergency_evac", "defensive_transition", "evacuate":
			return {
				"role": "CHIEF_C4",
				"speaker": TACTICAL_DISPLAY_NAMES["CHIEF_C4"],
				"message": "ALL COMPANIES, EMERGENCY TRAFFIC — ROOF RESERVE CRITICAL, EVACUATE THE STRUCTURE IMMEDIATELY, GOING DEFENSIVE, CLEAR THE 1.5x COLLAPSE ZONE!",
				"priority": RADIO_PRIORITY_EMERGENCY,
			}
		"ceiling_pulled", "attic_extension":
			return {
				"role": "ENGINE9_OFFICER",
				"speaker": TACTICAL_DISPLAY_NAMES["ENGINE9_OFFICER"],
				"message": "%s, Engine 9 — ceiling opened, checking attic trusses and voids for hidden fire extension on %s!" % [cmd_name, tac],
				"priority": RADIO_PRIORITY_TACTICAL,
			}
		"hydrant_connected", "water_established":
			return {
				"role": "ENGINE9_OFFICER",
				"speaker": TACTICAL_DISPLAY_NAMES["ENGINE9_OFFICER"],
				"message": "%s, Engine 9 has positive hydrant supply established — 5-inch charged, pump panel flowing 125 PSI to the attack line!" % cmd_name,
				"priority": RADIO_PRIORITY_TACTICAL,
			}
		_:
			return {
				"role": "CHIEF_C4",
				"speaker": TACTICAL_DISPLAY_NAMES["CHIEF_C4"],
				"message": "%s, Battalion 4 monitoring fireground conditions on %s." % [cmd_name, tac],
				"priority": RADIO_PRIORITY_TACTICAL,
			}


func announce_fireground_warning(warning_kind: String, context: Dictionary = {}) -> Dictionary:
	## Queues an authentic PF&R Reading Smoke / Blue Card ICS radio transmission cleanly on the
	## non-overlapping channel and returns the resolved payload dictionary.
	var payload := get_fireground_callout(warning_kind, context)
	queue_tactical_transmission(
		str(payload["role"]),
		str(payload["message"]),
		str(payload["speaker"]),
		int(payload["priority"])
	)
	return payload


static func _classify_tactical_priority(message: String) -> int:
	var up := message.to_upper()
	if "MAYDAY" in up or "EMERGENCY TRAFFIC" in up or "EVACUATE" in up or "BACKDRAFT" in up \
			or "FLASHOVER" in up or "GET DOWN" in up or "COLLAPSE ZONE" in up or "HOLD ENTRY" in up:
		return RADIO_PRIORITY_EMERGENCY
	return RADIO_PRIORITY_TACTICAL


func queue_tactical_transmission(speaker_role: String, message: String, display_speaker: String = "",
		priority: int = RADIO_PRIORITY_TACTICAL) -> void:
	## Enqueues or immediately plays a procedural VHF/800 MHz radio transmission with strict
	## non-overlapping sequencing so radio traffic never stutters, cuts off, or clips!
	_ensure_initialized()
	var role := normalize_speaker_role(speaker_role)
	var clean_msg := message.strip_edges()
	if clean_msg.is_empty():
		clean_msg = "Copy, standing by on %s." % get_active_tactical_channel()
	# NFPA 1407 Radio Discipline: hold all non-emergency traffic while MAYDAY owns the tactical channel!
	if _mayday_priority_locked and priority < RADIO_PRIORITY_EMERGENCY:
		return
	var resolved_speaker := display_speaker.strip_edges()
	if resolved_speaker.is_empty():
		resolved_speaker = str(TACTICAL_DISPLAY_NAMES.get(role, role))

	var dedupe_key := "%s|%s" % [role, clean_msg]
	if _is_channel_actively_transmitting() and _last_active_msg == dedupe_key:
		return
	# Emergency traffic preempts active routine status/tactical traffic cleanly
	if priority >= RADIO_PRIORITY_EMERGENCY and _is_channel_actively_transmitting() and _active_tx_priority < RADIO_PRIORITY_EMERGENCY:
		if _status_player != null:
			_status_player.stop()
		if _tactical_player != null:
			_tactical_player.stop()
		_channel_breath_t = 0.0
	if not _is_channel_actively_transmitting() and _channel_breath_t <= 0.0:
		_play_tactical_now(role, clean_msg, resolved_speaker, priority, dedupe_key)
		return

	_enqueue_radio_item({
		"kind": "tactical",
		"role": role,
		"message": clean_msg,
		"speaker": resolved_speaker,
		"priority": priority,
		"dedupe_key": dedupe_key,
	})


func _enqueue_radio_item(item: Dictionary) -> void:
	var dkey := str(item.get("dedupe_key", ""))
	if not dkey.is_empty():
		for existing: Dictionary in _radio_queue:
			if str(existing.get("dedupe_key", "")) == dkey:
				return
	var prio := int(item.get("priority", RADIO_PRIORITY_TACTICAL))
	# Insert ordered by priority (higher priority goes first; FIFO among equal priorities)
	var insert_at := _radio_queue.size()
	for idx in range(_radio_queue.size()):
		if prio > int(_radio_queue[idx].get("priority", RADIO_PRIORITY_TACTICAL)):
			insert_at = idx
			break
	_radio_queue.insert(insert_at, item)
	# Trim lowest-priority tail entries if queue exceeds RADIO_QUEUE_MAX
	while _radio_queue.size() > RADIO_QUEUE_MAX:
		_radio_queue.pop_back()


func _play_tactical_now(role: String, clean_msg: String, resolved_speaker: String, priority: int, dedupe_key: String) -> void:
	var clip := synthesize_tactical_clip(role, clean_msg)
	last_announced_callout = "%s: %s" % [role, clean_msg]
	_last_active_msg = dedupe_key
	_active_tx_priority = priority
	if _tactical_player != null and _tactical_player.is_inside_tree() and clip != null:
		_tactical_player.stop()
		_tactical_player.stream = clip
		_tactical_player.volume_db = radio_volume_db + (cab_radio_boost_db if inside_cab else 0.0)
		_tactical_player.play()
	radio_caption.emit(resolved_speaker, clean_msg)


func announce_tactical_transmission(speaker_role: String, message: String, display_speaker: String = "") -> void:
	## Plays or queues a zero-dependency procedural Motorola APX MDC-1200 + distinct bandpass formant radio
	## transmission + squelch tail for BOEC, ENGINE9_OFFICER, CHIEF_C4, or AMR_MEDIC, and emits radio_caption.
	## Optional `display_speaker` overrides the HUD caption badge (e.g. "FF REYES (E9)") while keeping the
	## normalized `speaker_role` voice/mic audio profile and full 2-arg backwards compatibility.
	var prio := _classify_tactical_priority(message)
	queue_tactical_transmission(speaker_role, message, display_speaker, prio)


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
	# Preceded by an 8 ms PTT switch key-click and shaped through a 300-3000 Hz radio bandpass!
	var n_mdc := int(round(mdc_s * float(SR_STATUS)))
	var mdc_ph := 0.0
	var mdc_bp_hi := 0.0
	var mdc_bp_lo := 0.0
	var bit_samples := maxi(1, int(round(float(SR_STATUS) / 1200.0)))
	var mdc_preamble: int = 0x0709   # Authentic alternating sync preamble + unit ID data word
	for i in range(n_mdc):
		var bit_idx := i / bit_samples
		var word_v := mdc_preamble if bit_idx < 12 else mdc_bits
		var bit_val := (word_v >> (bit_idx % 16)) & 1
		var hz := 1800.0 if bit_val == 1 else 1200.0
		mdc_ph += TAU * hz / float(SR_STATUS)
		var env := minf(1.0, minf(float(i), float(n_mdc - 1 - i)) / 36.0)
		var ptt_click := sin(TAU * 1950.0 * (float(i) / float(SR_STATUS))) * exp(-float(i) / 42.0) * 0.28
		var raw_mdc := sin(mdc_ph) * 0.40 * env + ptt_click
		mdc_bp_hi += (raw_mdc - mdc_bp_hi) * 0.58
		mdc_bp_lo += (mdc_bp_hi - mdc_bp_lo) * 0.09
		var out_idx := cursor_i + i
		if out_idx < n:
			buf[out_idx] += (mdc_bp_hi - mdc_bp_lo) * 1.15
	cursor_i += n_mdc + int(round(gap_s * float(SR_STATUS)))

	# 3. Profile-specific 3-formant vocal cadence + 300-2950 Hz Motorola speaker-mic bandpass coloration
	var n_body := int(round(body_s * float(SR_STATUS)))
	var glot_ph := 0.0
	var f1_y1 := 0.0; var f1_y2 := 0.0
	var f2_y1 := 0.0; var f2_y2 := 0.0
	var f3_y1 := 0.0; var f3_y2 := 0.0
	var scba_y1 := 0.0; var scba_y2 := 0.0
	var bp1_hi := 0.0; var bp1_lo := 0.0
	var bp2_hi := 0.0; var bp2_lo := 0.0
	var pres_y1 := 0.0; var pres_y2 := 0.0
	var crack_env := 0.0
	var syl_len := maxi(1, int(round(float(SR_STATUS) / syllable_rate)))
	var msg_len := maxi(1, clean_msg.length())
	var f3_base := 2620.0 if role != "CHIEF_C4" else 2380.0
	var w_pres := TAU * 1920.0 / float(SR_STATUS)
	var cos_pres := cos(w_pres)
	var w_scba := TAU * 1140.0 / float(SR_STATUS)
	var cos_scba := cos(w_scba)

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
		var f3_hz := f3_base * lerpf(0.92, 1.08, v_sel)
		var w1 := TAU * f1_hz / float(SR_STATUS)
		var w2 := TAU * f2_hz / float(SR_STATUS)
		var w3 := TAU * f3_hz / float(SR_STATUS)
		var r1 := 0.945
		var r2 := 0.930
		var r3 := 0.905
		var f1 := 2.0 * r1 * cos(w1) * f1_y1 - r1 * r1 * f1_y2 + glot * 0.14
		f1_y2 = f1_y1; f1_y1 = f1
		var f2 := 2.0 * r2 * cos(w2) * f2_y1 - r2 * r2 * f2_y2 + glot * 0.09
		f2_y2 = f2_y1; f2_y1 = f2
		var f3 := 2.0 * r3 * cos(w3) * f3_y1 - r3 * r3 * f3_y2 + glot * 0.045
		f3_y2 = f3_y1; f3_y1 = f3

		var wn := rng.randf_range(-1.0, 1.0)
		var syl_env := 0.0 if is_pause else (sin(PI * clampf(syl_u, 0.0, 1.0)) * (0.72 + 0.28 * sin(PI * clampf(syl_u * 2.0, 0.0, 1.0))))
		var fric := wn * 0.16 * (1.0 if (syl_u < 0.16 or syl_u > 0.86) and not is_pause else 0.0)
		var raw := (f1 * 0.62 + f2 * 0.44 + f3 * 0.24 + fric) * syl_env

		# Subtle SCBA voice-amplifier chamber coloration on interior fireground officer mic
		if role == "ENGINE9_OFFICER":
			var scba := 2.0 * 0.84 * cos_scba * scba_y1 - 0.84 * 0.84 * scba_y2 + raw * 0.24
			scba_y2 = scba_y1; scba_y1 = scba
			raw = raw * 0.78 + scba * 0.34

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
			amb += sin(TAU * 108.0 * t) * 0.028

		# 2-stage cascaded 300-2950 Hz radio bandpass + 1.9 kHz Motorola speaker-mic presence peak + AGC compander
		var comp := tanh((raw + amb) * drive_g)
		bp1_hi += (comp - bp1_hi) * bp_hi_a
		bp1_lo += (bp1_hi - bp1_lo) * bp_lo_a
		var stage1 := bp1_hi - bp1_lo
		bp2_hi += (stage1 - bp2_hi) * minf(bp_hi_a + 0.08, 0.72)
		bp2_lo += (bp2_hi - bp2_lo) * maxf(bp_lo_a * 0.92, 0.06)
		var stage2 := bp2_hi - bp2_lo
		var pres := 2.0 * 0.82 * cos_pres * pres_y1 - 0.82 * 0.82 * pres_y2 + stage2 * 0.22
		pres_y2 = pres_y1; pres_y1 = pres
		buf[out_idx] = (stage2 * 1.38 + pres * 0.42)

	# 4. Crisp 3-stage VHF/800 MHz repeater squelch tail (unkey click -> band-limited noise -> squelch-gate snap!)
	var tail_start := mini(n, cursor_i + n_body)
	var tail_n := maxi(1, n - tail_start)
	var sq_hi := 0.0
	var sq_lo := 0.0
	for i in range(tail_n):
		var out_idx := tail_start + i
		var u := float(i) / float(tail_n)
		var lt := float(i) / float(SR_STATUS)
		var wn := rng.randf_range(-1.0, 1.0)
		sq_hi += (wn - sq_hi) * 0.60
		sq_lo += (sq_hi - sq_lo) * 0.14
		var env := 0.10 + 0.64 * minf(1.0, u / 0.12) if u < 0.74 else 0.74 * maxf(0.0, (1.0 - u) / 0.26)
		var unkey_click := (sin(TAU * 1650.0 * lt) * 0.18 + sin(TAU * 2880.0 * lt) * 0.10) * exp(-u * 22.0)
		var gate_thump := 0.0
		if u > 0.74:
			var gt := (u - 0.74) * tail_dur
			gate_thump = sin(TAU * 185.0 * gt) * exp(-gt * 110.0) * 0.22
		buf[out_idx] = (sq_hi - sq_lo) * env * 1.52 + unkey_click + gate_thump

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
	_pending_tones_after_prealert = false
	_pending_tones_delay = 0.0
	_pending_call_idx = -1
	_pending_squelch = false
	_pending_call_delay = 0.0
	_pending_call_summary = ""
	if _prealert_player != null:
		_prealert_player.stop()
	if _tones_player != null:
		_tones_player.stop()
	if _voice_player != null:
		_voice_player.stop()


func _on_prealert_finished() -> void:
	if _pending_tones_after_prealert:
		_pending_tones_delay = PREALERT_TO_TONES_GAP_S


func _on_tones_finished() -> void:
	if _pending_squelch or (_pending_call_idx >= 1 and _pending_call_idx <= CALL_COUNT):
		# Crisp 140ms VHF repeater turnaround breath between Quick-Call tone drop and BOEC keying up
		_pending_call_delay = TONES_TO_VOICE_BREATH_S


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

	# 0. Chain PF&R Station House pre-alert dual-tone chime -> Motorola Quick-Call II Station 9 tones
	if _pending_tones_after_prealert and _pending_tones_delay > 0.0:
		_pending_tones_delay -= dt
		if _pending_tones_delay <= 0.0:
			_pending_tones_after_prealert = false
			_pending_tones_delay = 0.0
			if _tones_player != null and _tones_player.is_inside_tree() and _tones_player.stream != null:
				_tones_player.stop()
				_tones_player.volume_db = tones_volume_db + (cab_radio_boost_db if inside_cab else 0.0)
				_tones_player.play()
			elif _pending_call_idx > 0 or _pending_squelch:
				_pending_call_delay = 0.02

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

	# 1B. Non-overlapping VHF/800 MHz priority queue pump with natural repeater turnaround breath
	if _is_channel_actively_transmitting():
		var next_prio := int(_radio_queue[0].get("priority", RADIO_PRIORITY_TACTICAL)) if not _radio_queue.is_empty() else RADIO_PRIORITY_TACTICAL
		var target_breath := RADIO_EMERGENCY_BREATH_S if next_prio >= RADIO_PRIORITY_EMERGENCY else RADIO_CHANNEL_BREATH_S
		_channel_breath_t = maxf(_channel_breath_t, target_breath)
	else:
		_active_tx_priority = -1
		if _channel_breath_t > 0.0:
			_channel_breath_t = maxf(0.0, _channel_breath_t - dt)
		if _channel_breath_t <= 0.0 and not _radio_queue.is_empty():
			var next_item: Dictionary = _radio_queue.pop_front()
			var item_kind := str(next_item.get("kind", "tactical"))
			if item_kind == "status":
				_play_status_now(str(next_item.get("event_kind", "ack")))
			else:
				_play_tactical_now(
					str(next_item.get("role", "BOEC")),
					str(next_item.get("message", "")),
					str(next_item.get("speaker", "")),
					int(next_item.get("priority", RADIO_PRIORITY_TACTICAL)),
					str(next_item.get("dedupe_key", ""))
				)

	# 2. Auto-detect Engine 9 cab occupancy unless manually overridden
	if not _manual_cab_override:
		_update_auto_cab_detection(dt)

	# 2B. Disciplined 1 Hz Blue Card ICS Fireground Comms Monitor (paused during MAYDAY priority channel hold)
	if auto_fireground_comms_enabled and not _mayday_priority_locked and is_inside_tree():
		_step_blue_card_ics_comms(dt)

	# 3. Keep active radio players matched to cab/exterior radio gain
	var radio_boost := cab_radio_boost_db if inside_cab else 0.0
	if _prealert_player != null and _prealert_player.playing:
		_prealert_player.volume_db = tones_volume_db - 1.5 + radio_boost
	if _tones_player != null and _tones_player.playing:
		_tones_player.volume_db = tones_volume_db + radio_boost
	if _voice_player != null and _voice_player.playing:
		_voice_player.volume_db = radio_volume_db + radio_boost
	if _tactical_player != null and _tactical_player.playing:
		_tactical_player.volume_db = radio_volume_db + radio_boost

	# 4. Smoothly crossfade Portland day <-> night ambience & apply cab/rain/radio ducking
	_apply_ambient_mix(dt)


func _reset_ics_milestones() -> void:
	_ics_on_scene_s = 0.0
	_ics_sent_sizeup = false
	_ics_sent_utilities = false
	_ics_sent_can = false
	_ics_sent_par = false
	_ics_sent_evac = false
	_ics_sent_knockdown = false
	_ics_sent_backdraft_eaves = false


func _step_blue_card_ics_comms(dt: float) -> void:
	_ics_poll_accum += dt
	if _ics_poll_accum < 1.0:
		return
	var step_s := _ics_poll_accum
	_ics_poll_accum = 0.0
	if not is_instance_valid(_cached_fire_engine) or not is_instance_valid(_cached_engine9):
		var parent_node := get_parent()
		if parent_node != null:
			for c in parent_node.get_children():
				if not is_instance_valid(_cached_engine9) and c is Engine9Controller:
					_cached_engine9 = c
				elif not is_instance_valid(_cached_fire_engine) and c.has_method("get_fire_status") and c.has_method("get_fire_center"):
					_cached_fire_engine = c
	if not is_instance_valid(_cached_fire_engine) or not is_instance_valid(_cached_engine9):
		return
	var st_v: Variant = _cached_fire_engine.call("get_fire_status")
	if not (st_v is Dictionary):
		return
	var st := st_v as Dictionary
	if not bool(st.get("active", false)) or bool(st.get("extinguished", false)):
		if _ics_on_scene_s > 0.0:
			_reset_ics_milestones()
		return
	var fire_pos: Vector3 = _cached_fire_engine.call("get_fire_center") as Vector3
	var e9_node := _cached_engine9 as Node3D
	var e9_pos: Vector3 = e9_node.global_position if e9_node.is_inside_tree() else e9_node.position
	var d_scene := Vector2(e9_pos.x - fire_pos.x, e9_pos.z - fire_pos.z).length()
	if d_scene > 48.0:
		return

	_ics_on_scene_s += step_s
	var addr := str(st.get("address", _active_incident_addr)).strip_edges()
	var ctx := {"address": addr, "pos": fire_pos}

	# Priority 1: Emergency Evacuation / Defensive Transition when roof/attic structural flashover goes critical
	var attic_cells := int(st.get("attic_cells", 0))
	var max_temp := float(st.get("max_temp_c", 22.0))
	var flashed := bool(st.get("flashover", false))
	var bd_primed := bool(st.get("backdraft_primed", false))
	if not _ics_sent_evac and flashed and attic_cells >= 4 and max_temp >= 720.0:
		_ics_sent_evac = true
		announce_fireground_warning("emergency_evac", ctx)
		return

	# Priority 2: Initial Blue Card On-Scene Size-Up right as Engine 9 arrives
	if not _ics_sent_sizeup and _ics_on_scene_s >= 2.0:
		_ics_sent_sizeup = true
		var sizeup_kind := "commercial_sizeup" if _active_incident_type == "commercial_fire" else "initial_sizeup"
		announce_fireground_warning(sizeup_kind, ctx)
		return

	# Priority 3: Heavy brown eave smoke / backdraft entry warning if attic + vent-limited before forcing entry
	if not _ics_sent_backdraft_eaves and _ics_on_scene_s >= 10.0 and (bd_primed or (attic_cells >= 1 and bool(st.get("vent_limited", false)))):
		_ics_sent_backdraft_eaves = true
		announce_fireground_warning("backdraft_eaves", ctx)
		return

	# Priority 4: Utility Control ("Gas and electric secured on Charlie side")
	if not _ics_sent_utilities and _ics_on_scene_s >= 24.0:
		_ics_sent_utilities = true
		announce_fireground_warning("utility_control", ctx)
		return

	# Priority 5: Authentic Blue Card CAN Report (Conditions, Actions, Needs)
	if not _ics_sent_can and _ics_on_scene_s >= 44.0:
		_ics_sent_can = true
		var can_kind := "can_attic_extension" if attic_cells > 0 else ("can_knockdown" if float(st.get("knockdown_pct", 0.0)) >= 65.0 else "can_interior_attack")
		announce_fireground_warning(can_kind, ctx)
		return

	# Priority 6: PAR (Personnel Accountability Report) benchmark check
	if not _ics_sent_par and _ics_on_scene_s >= 72.0:
		_ics_sent_par = true
		announce_fireground_warning("par_request", ctx)
		announce_fireground_warning("par_response_e9", ctx)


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
	## Authentic VHF/800 MHz key-up with Motorola MDC-1200 micro-chirp, open carrier, and crisp squelch tail snap.
	var n := int(0.64 * SR_STATUS)
	var buf := PackedFloat32Array()
	buf.resize(n)
	var hi := 0.0
	var lo := 0.0
	var mdc_ph := 0.0
	var bit_samples := maxi(1, int(round(float(SR_STATUS) / 1200.0)))
	var n_mdc := int(0.085 * SR_STATUS)
	for i in range(n):
		var t := float(i) / SR_STATUS
		hi += (rng.randf_range(-1.0, 1.0) - hi) * 0.58
		lo += (hi - lo) * 0.12
		var level := 0.08 + 0.45 * exp(-t * 32.0)   # key-up crash settles to a quiet carrier
		if t > 0.44:
			level = 0.68 * minf(1.0, (t - 0.44) / 0.004)   # unkey: crisp repeater noise until squelch snaps shut
		if t > 0.60:
			level *= maxf(0.0, 1.0 - (t - 0.60) / 0.008)
		var mdc := 0.0
		if i < n_mdc:
			var bval := (0x9091 >> ((i / bit_samples) % 16)) & 1
			mdc_ph += TAU * (1800.0 if bval == 1 else 1200.0) / float(SR_STATUS)
			var menv := minf(1.0, minf(float(i), float(n_mdc - 1 - i)) / 32.0)
			mdc = sin(mdc_ph) * 0.28 * menv
		var snap := sin(TAU * 185.0 * maxf(0.0, t - 0.60)) * exp(-maxf(0.0, t - 0.60) * 110.0) * 0.18 if t > 0.60 else 0.0
		buf[i] = clampf((hi - lo) * 1.35 * level + mdc + 0.30 * sin(TAU * 1750.0 * t) * exp(-t * 240.0) + snap, -TACTICAL_PEAK_LIMIT, TACTICAL_PEAK_LIMIT)
	_apply_vhf_bandpass_inplace(buf, SR_STATUS)
	return _samples_to_wav16(buf, SR_STATUS)


func _bake_radio_status_clip(
	rng: RandomNumberGenerator,
	freqs: Array[float],
	durs: Array[float],
	gap_s: float
) -> AudioStreamWAV:
	var pre_s := 0.082
	var post_s := 0.125
	var body_s := 0.0
	for i in range(freqs.size()):
		body_s += durs[i]
		if i < freqs.size() - 1:
			body_s += gap_s
	var total_s := pre_s + body_s + post_s
	var n := int(round(total_s * float(SR_STATUS)))
	var buf := PackedFloat32Array()
	buf.resize(n)

	# 1. Authentic Motorola MDC-1200 PTT micro-chirp + light carrier floor + crisp 3-stage VHF squelch tail
	var bp_lo := 0.0
	var bp_hi := 0.0
	var mdc_ph := 0.0
	var bit_samples := maxi(1, int(round(float(SR_STATUS) / 1200.0)))
	var tail_start := pre_s + body_s
	for i in range(n):
		var t := float(i) / float(SR_STATUS)
		var wn := rng.randf_range(-1.0, 1.0)
		bp_hi += (wn - bp_hi) * 0.48
		bp_lo += (bp_hi - bp_lo) * 0.12
		var band_n := (bp_hi - bp_lo) * 2.4

		var s := band_n * 0.022  # Subtle open-channel carrier hiss
		if t < pre_s:
			var bval := (0xB5A3 >> ((i / bit_samples) % 16)) & 1
			mdc_ph += TAU * (1800.0 if bval == 1 else 1200.0) / float(SR_STATUS)
			var menv := minf(1.0, minf(t, pre_s - t) / 0.004)
			var click := sin(TAU * 1850.0 * t) * exp(-t * 240.0) * 0.30
			s += sin(mdc_ph) * 0.24 * menv + band_n * exp(-t * 38.0) * 0.16 + click
		elif t >= tail_start:
			var u := clampf((t - tail_start) / post_s, 0.0, 1.0)
			var tail_env := (0.06 + 0.22 * (u / 0.72)) if u < 0.72 else (0.28 * maxf(0.0, (1.0 - u) / 0.28))
			var unkey := sin(TAU * 1650.0 * (t - tail_start)) * exp(-u * 20.0) * 0.12
			var thump := sin(TAU * 185.0 * maxf(0.0, (u - 0.72) * post_s)) * exp(-maxf(0.0, (u - 0.72) * post_s) * 110.0) * 0.14 if u > 0.72 else 0.0
			s += band_n * tail_env + unkey + thump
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
			buf[i] = clampf(buf[i] + tone, -TACTICAL_PEAK_LIMIT, TACTICAL_PEAK_LIMIT)
		cursor += d_s + gap_s

	# 2B. Crisp VHF radio bandpass shaping (320-2850 Hz) before edge fades
	_apply_vhf_bandpass_inplace(buf, SR_STATUS)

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
