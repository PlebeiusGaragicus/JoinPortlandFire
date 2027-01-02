class_name SimAudioManager
extends Node
## SPATIAL SOUND ENGINE: real recorded diesel for Engine 9, everything else synthesized.
##   1. Engine 9: two looping microphone recordings (idle + under load), pitched and crossfaded by a
##      6-speed Allison drivetrain model, muffled through "EngineBus" in the cab. Reverse beeper, air brakes.
##      Recordings dropped into res://audio/custom/ replace the built-in ones (see the README.txt there).
##      On top: turbo spool under load, Jake brake on lift-off, air-dryer sneeze at idle, air horn.
##   2. Dynamic PNW Rain Patter + Rolling Thunder + Urban Portland Ambience + Superman Flight Wind Rush!
##   3. Crisp Pre-Baked WAV One-Shots: Material Footsteps, Jump/Land Thud, Bay 1 Overhead Door Motor,
##      Authentic Motorola Quick-Call II BOEC Station 9 Firehouse Dispatch Alert Tones, Collision Thud & Superman Takeoff!
##   4. V11 fireground foley, synthesized on a worker thread at startup: SCBA breathing and low-air alarm,
##      smoke cough, tool hits on five materials, collapse, hydrant, couplings, pump, fog stream, gas meter.
##      set_*() calls are state: call them every frame or only on change. play_*() calls are one-shots.

const SR_STREAM: float = 22050.0
const SR_AMB_STREAM: float = 14700.0
const SR_SFX: int = 22050

# Engine 9 drivetrain: Cummins L9 450 HP 8.9 L inline-6 turbo-diesel + Allison 3000 EVS 6-speed automatic
const RPM_IDLE: float = 680.0
const RPM_MAX: float = 2150.0
const RPM_AFTER_SHIFT: float = 1300.0
const GEAR_MPS: Array[float] = [0.0, 5.0, 9.5, 14.5, 20.0, 25.0]
const TOP_GEAR_MPS: float = 30.0
const SHIFT_TIME: float = 0.34

# Recorded engine loops, built by scripts/build_v11_diesel_and_foley.py. A custom file wins if present.
const IDLE_CUSTOM := "res://audio/custom/engine9_idle.wav"
const IDLE_BUILTIN := "res://audio/engine9_diesel_idle.wav"
const LOAD_CUSTOM := "res://audio/custom/engine9_load.wav"
const LOAD_BUILTIN := "res://audio/engine9_diesel_load.wav"
const SIREN_CUSTOM := "res://audio/custom/siren_wail.wav"
# Engine speed of the built-in loops (scripts/build_v11_diesel_and_foley.py). They play at rpm / loop rpm,
# so an inline-6 fires 3 times per turn at every rev: 34 Hz at idle, 107 Hz at the governor.
const IDLE_LOOP_RPM: float = 680.0
const LOAD_LOOP_RPM: float = 1700.0
# Custom recordings: playback pitch at RPM_IDLE (x) and RPM_MAX (y)
const IDLE_PITCH := Vector2(0.88, 1.38)
const LOAD_PITCH := Vector2(0.78, 1.55)
# Loudness of the built-in loops; custom recordings are trimmed to match
const IDLE_RMS_DB: float = -18.0
const LOAD_RMS_DB: float = -15.0
const ENGINE_BUS := "EngineBus"
const CAB_CUTOFF_HZ := Vector2(1000.0, 1600.0)  # in the cab: coasting/idle (x), full load (y)
const CAB_BASS_GAIN: float = 1.4                 # low-shelf boost in the cab (+3 dB): the floor carries the bass
const COAST_CUTOFF_HZ: float = 3200.0            # outside, revs up with no fuel: the combustion crackle goes
const JAKE_MIN_MPS: float = 12.0
const OPEN_CUTOFF_HZ: float = 20000.0
const SILENT_DB: float = -80.0
const LOOP_GUARD: int = 4   # frames Godot's resampler may read past loop_end; they must match the loop start
const AMB_PEAK_LIMIT: float = 0.84
const CANOPY_ZONES: Array[Rect2] = [
	Rect2(-664.0, -1346.0, 600.0, 377.0),   # Laurelhurst Park
	Rect2(1604.0, -649.0, 522.0, 1224.0),   # Mt. Tabor Park
]

var _idle_player: AudioStreamPlayer
var _load_player: AudioStreamPlayer
var _beep_player: AudioStreamPlayer
var _idle_trim_db: float = 0.0
var _load_trim_db: float = 0.0
var _idle_is_custom: bool = false
var _load_is_custom: bool = false
var _engine_lpf: AudioEffectLowPassFilter
var _engine_lpf_idx: int = 0
var _engine_shelf: AudioEffectLowShelfFilter
var _engine_shelf_idx: int = 0
var _siren_player: AudioStreamPlayer   # only exists when siren_wail.wav was supplied
var _siren_synth: SirenAudioSynthesizer
var _siren_synth_player: AudioStreamPlayer
var _siren_search_t: float = 0.0
var _amb_player: AudioStreamPlayer
var _amb_pb: AudioStreamGeneratorPlayback
var _sfx_players: Array[AudioStreamPlayer] = []
var _sfx_idx: int = 0

# Pre-baked crisp WAV sound effects
var _wav_step_conc: AudioStreamWAV
var _wav_step_grass: AudioStreamWAV
var _wav_jump: AudioStreamWAV
var _wav_airbrake: AudioStreamWAV
var _wav_wiper: AudioStreamWAV
var _wav_baydoor: AudioStreamWAV
var _wav_dispatch: AudioStreamWAV
var _wav_superman: AudioStreamWAV
var _wav_bump: AudioStreamWAV
var _wav_hydraulic_spread: AudioStreamWAV
var _wav_ecg_beep: AudioStreamWAV
var _wav_trimet_air_brake: AudioStreamWAV
var _wav_shutter_click: AudioStreamWAV
var _wav_objective_chime: AudioStreamWAV
var _wav_radio_order_ack: AudioStreamWAV
var _wav_ppv_fan: AudioStreamWAV
var _wav_hydraulic_rack_loop: AudioStreamWAV
var _wav_hydraulic_rack_latch: AudioStreamWAV
var _wav_brake_governor: AudioStreamWAV
var _wav_tank_baffle: AudioStreamWAV

# Live state fed every frame by main.gd
var engine_rpm_norm: float = 0.0        # 0.0 idle .. 1.0 full throttle
var engine_throttle: float = 0.0
var engine_reverse: bool = false
var engine_audible_gain: float = 0.45   # louder near/inside Engine 9
var engine_inside_cab: bool = false

var weather_rain: float = 0.0           # 0.0 clear .. 1.0 heavy PNW rain
var rain_canopy_mix: float = 0.0        # 0.0 concrete/asphalt .. 1.0 park tree canopy
var rain_surface_mode: String = "auto"  # "auto" | "cab" | "concrete" | "canopy"
var fire_audio_level: float = 0.0       # live smoothed structure fire crackle & roar level
var ppv_audio_level: float = 0.0        # live smoothed Honda 4-stroke PPV blower level
var haptic_enabled: bool = true         # cross-platform gamepad rumble master switch
var last_ecg_bpm: float = 0.0
var superman_speed_norm: float = 0.0    # 0.0 .. 1.0 aerodynamic flight wind rush
var ambient_traffic_gain: float = 0.25

# Drivetrain and engine mix state
var _engine_rpm: float = RPM_IDLE
var _engine_load: float = 0.0
var _gear: int = 0
var _shift_t: float = 0.0
var _engine_gain: float = 0.0
var _load_blend: float = 0.0
var _cab_mix: float = 0.0
var _wander_t: float = 0.0
var _boost: float = 0.0
var _prev_boost: float = 0.0
var _last_turbo_sigh_ms: int = -100000
var _jake_armed: bool = false
var _jake_gain: float = 0.0
var _last_jake_ms: int = -100000
var _dryer_t: float = 20.0
var _prev_speed_mps: float = 0.0
var _decel_mps2: float = 0.0
var _stop_peak_decel: float = 0.0
var _stop_peak_speed: float = 0.0
var _hard_brake_held_s: float = 0.0
var _baffle_pending_t: float = -1.0
var _baffle_pending_intensity: float = 0.0
var _last_baffle_ms: int = -100000
var _last_gov_sneeze_ms: int = -100000
var _air_brake_cycles: int = 0

# V11 foley bank, filled by a worker thread; see _foley_ready()
var _foley: Dictionary = {}
var _foley_task: int = -1
var _foley_loaded: bool = false
var _diesel_sub_player: AudioStreamPlayer
var _turbo_player: AudioStreamPlayer
var _jake_player: AudioStreamPlayer
var _horn_player: AudioStreamPlayer
var _vibralert_player: AudioStreamPlayer
var _breath_player: AudioStreamPlayer
var _pump_player: AudioStreamPlayer
var _water_player: AudioStreamPlayer
var _ppv_player: AudioStreamPlayer
var _rack_hydraulic_player: AudioStreamPlayer

var _rack_hydraulic_active: bool = false
var _rack_hydraulic_gain: float = 0.0
var _rack_hydraulic_timer: float = 0.0

var _ppv_active: bool = false
var _ppv_dist_m: float = 999.0
var _ppv_target: float = 0.0
var _ppv_gain: float = 0.0

var scba_breaths_per_min: float = 0.0    # live cadence; 0 when off air
var _scba_on: bool = false
var _scba_air_pct: float = 100.0
var _scba_air_is_percent: bool = false
var _scba_exertion: float = 0.0
var _scba_exertion_target: float = 0.0
var _breath_phase: float = 0.0
var _vibralert_gain: float = 0.0
var _horn_on: bool = false
var _horn_gain: float = 0.0
var _pump_target: float = 0.0
var _pump_gain: float = 0.0
var _pump_pitch: float = 0.8
var _pump_pitch_target: float = 0.8
var _water_target: float = 0.0
var _water_gain: float = 0.0
var _water_pitch: float = 1.0
var _next_cough_ms: int = 0
var _next_chirp_ms: int = 0

# Synthesis internal filter states
var _rng_state: int = 170697214
var _pink_b0: float = 0.0
var _pink_b1: float = 0.0
var _pink_b2: float = 0.0
var _wind_lp: float = 0.0
var _thunder_timer: float = 14.0
var _thunder_env: float = 0.0
var _thunder_lp: float = 0.0
var _urban_lp: float = 0.0
var _urban_sway_ph: float = 0.0
var _steam_hp_prev: float = 0.0
var _steam_sizzle_env: float = 0.0
var _was_moving_fast: bool = false
var _last_brake_ms: int = 0

# V12 surface-aware rain & structure fire DSP states
var _rain_cab_w: float = 0.0
var _rain_canopy_w: float = 0.0
var _rain_hp_prev: float = 0.0
var _rain_lp_cab: float = 0.0
var _rain_lp_canopy: float = 0.0
var _rain_splat_env: float = 0.0
var _cab_ping_y1: float = 0.0
var _cab_ping_y2: float = 0.0
var _cab_thump_y1: float = 0.0
var _cab_thump_y2: float = 0.0
var _drip_y1: float = 0.0
var _drip_y2: float = 0.0
var _canopy_sway_ph: float = 0.0

var _fire_intensity_target: float = 0.0
var _fire_dist_m: float = 999.0
var _fire_roar_lp1: float = 0.0
var _fire_roar_lp2: float = 0.0
var _fire_mid_lp: float = 0.0
var _fire_turb_lp: float = 0.0
var _fire_pop_y1: float = 0.0
var _fire_pop_y2: float = 0.0
var _fire_pop_c: float = 1.65
var _fire_pop_d: float = 0.94

var _amb_scratch: PackedFloat32Array = PackedFloat32Array()
var _last_amb_peak: float = 0.0


func _ready() -> void:
	name = "SimAudioManager"
	_bake_all_sfx_wavs()
	_setup_players()
	_foley_task = WorkerThreadPool.add_task(_bake_foley_bank, false, "Station 9 foley bank")


func _exit_tree() -> void:
	set_process(false)
	# Wait for the foley worker to finish without spawning child nodes during teardown
	if _foley_task >= 0:
		WorkerThreadPool.wait_for_task_completion(_foley_task)
		_foley_task = -1
	_foley_loaded = false
	_amb_pb = null
	if is_instance_valid(_amb_player):
		_amb_player.stop()
		_amb_player.stream = null
	var players: Array[AudioStreamPlayer] = [
		_idle_player, _load_player, _beep_player, _siren_player,
		_ppv_player, _rack_hydraulic_player, _diesel_sub_player, _turbo_player,
		_jake_player, _horn_player, _vibralert_player, _breath_player,
		_pump_player, _water_player,
	]
	for p in players:
		if is_instance_valid(p):
			p.stop()
			p.stream = null
	for sp in _sfx_players:
		if is_instance_valid(sp):
			sp.stop()
			sp.stream = null


func _randf_fast() -> float:
	_rng_state = int((_rng_state * 1664525 + 1013904223) & 0x7FFFFFFF)
	return (float(_rng_state) / 1073741824.0) - 1.0


func _setup_players() -> void:
	_setup_engine_players()

	_amb_player = AudioStreamPlayer.new()
	_amb_player.name = "Weather_Wind_Ambience_Channel"
	_amb_player.volume_db = -11.0
	_amb_player.playback_type = AudioServer.PLAYBACK_TYPE_STREAM
	var g2 := AudioStreamGenerator.new()
	g2.mix_rate = SR_AMB_STREAM
	g2.buffer_length = 0.12
	_amb_player.stream = g2
	add_child(_amb_player)
	_amb_player.play()
	_amb_pb = _amb_player.get_stream_playback() as AudioStreamGeneratorPlayback

	for i in range(12):
		var sp := AudioStreamPlayer.new()
		sp.name = "SFX_Pool_%d" % i
		sp.playback_type = AudioServer.PLAYBACK_TYPE_STREAM
		add_child(sp)
		_sfx_players.append(sp)

	_ppv_player = _add_loop_player("PPV_Fan_Blower_Loop", _wav_ppv_fan, "Master")
	_ppv_player.playback_type = AudioServer.PLAYBACK_TYPE_STREAM

	_rack_hydraulic_player = _add_loop_player("Ziamatic_Hydraulic_Rack_Loop", _wav_hydraulic_rack_loop, "Master")
	_rack_hydraulic_player.playback_type = AudioServer.PLAYBACK_TYPE_STREAM


func _setup_engine_players() -> void:
	# The bus is created here because the project has no bus layout file. Reuse it after a scene reload.
	var bus := AudioServer.get_bus_index(ENGINE_BUS)
	if bus < 0:
		bus = AudioServer.bus_count
		AudioServer.add_bus(bus)
		AudioServer.set_bus_name(bus, ENGINE_BUS)
		AudioServer.set_bus_send(bus, "Master")
	for i in range(AudioServer.get_bus_effect_count(bus)):
		var fx := AudioServer.get_bus_effect(bus, i)
		if fx is AudioEffectLowPassFilter:
			_engine_lpf = fx
			_engine_lpf_idx = i
		elif fx is AudioEffectLowShelfFilter:
			_engine_shelf = fx
			_engine_shelf_idx = i
	if _engine_lpf == null:
		_engine_lpf = AudioEffectLowPassFilter.new()
		_engine_lpf_idx = AudioServer.get_bus_effect_count(bus)
		AudioServer.add_bus_effect(bus, _engine_lpf)
	_engine_lpf.resonance = 0.5
	_engine_lpf.db = AudioEffectFilter.FILTER_12DB
	if _engine_shelf == null:
		_engine_shelf = AudioEffectLowShelfFilter.new()
		_engine_shelf_idx = AudioServer.get_bus_effect_count(bus)
		AudioServer.add_bus_effect(bus, _engine_shelf)
	_engine_shelf.cutoff_hz = 130.0
	_engine_shelf.resonance = 0.5

	var idle := _load_engine_loop(IDLE_CUSTOM, IDLE_BUILTIN)
	var under_load := _load_engine_loop(LOAD_CUSTOM, LOAD_BUILTIN)
	_idle_is_custom = idle != null and idle.has_meta("custom")
	_load_is_custom = under_load != null and under_load.has_meta("custom")
	_idle_trim_db = _loudness_trim_db(idle, IDLE_RMS_DB)
	_load_trim_db = _loudness_trim_db(under_load, LOAD_RMS_DB)
	_idle_player = _add_loop_player("Engine9_Idle_Recording", idle, ENGINE_BUS)
	_load_player = _add_loop_player("Engine9_Load_Recording", under_load, ENGINE_BUS)
	_beep_player = _add_loop_player("Engine9_Reverse_Alarm", _bake_reverse_alarm(), "Master")
	_beep_player.volume_db = -7.0

	var siren := _load_wav(SIREN_CUSTOM)
	if siren:
		_make_loop(siren, 0.15)
		_siren_player = _add_loop_player("Custom_Siren_Wail", siren, "Master")


func _add_loop_player(node_name: String, stream: AudioStreamWAV, bus_name: String) -> AudioStreamPlayer:
	var p := AudioStreamPlayer.new()
	p.name = node_name
	p.stream = stream
	p.bus = bus_name
	p.volume_db = SILENT_DB
	add_child(p)
	return p


func _load_engine_loop(custom_path: String, builtin_path: String) -> AudioStreamWAV:
	var wav := _load_wav(custom_path)
	if wav:
		wav.set_meta("custom", true)
		_make_loop(wav, 0.35)   # a raw recording has no loop point, so crossfade its end into its start
		return wav
	wav = _load_wav(builtin_path)
	if wav:
		_make_loop(wav, 0.0)    # already seamless
		return wav
	push_warning("Engine 9 sound missing: %s. Run scripts/build_v11_diesel_and_foley.py." % builtin_path)
	return null


func _load_wav(path: String) -> AudioStreamWAV:
	## Reads the WAV itself when it is on disk, so new files work before Godot imports them.
	## Exported builds contain only the imported version.
	var wav: AudioStreamWAV = null
	if FileAccess.file_exists(path):
		wav = AudioStreamWAV.load_from_file(path)
	elif ResourceLoader.exists(path):
		var res := load(path) as AudioStreamWAV
		if res:
			wav = res.duplicate() as AudioStreamWAV
	if wav and wav.get_length() > 0.1:
		return wav
	if wav or FileAccess.file_exists(path):
		push_warning("Cannot use %s: it must be an uncompressed PCM WAV longer than 0.1 s." % path)
	return null


func _make_loop(wav: AudioStreamWAV, xfade_s: float) -> void:
	var ch := 2 if wav.stereo else 1
	var frames := roundi(wav.get_length() * wav.mix_rate)
	wav.loop_mode = AudioStreamWAV.LOOP_FORWARD
	wav.loop_begin = 0
	if wav.format == AudioStreamWAV.FORMAT_16_BITS:
		frames = wav.data.size() / (2 * ch)
		var xf := mini(int(xfade_s * wav.mix_rate), frames / 4)
		if xf > 0:
			# Fade the opening into the tail, then loop back to the point just after that opening
			var d := wav.data
			for i in range(xf):
				var a := (float(i) + 0.5) / float(xf) * PI * 0.5
				for c in range(ch):
					var tail := ((frames - xf + i) * ch + c) * 2
					var head := (i * ch + c) * 2
					var v := float(d.decode_s16(tail)) * cos(a) + float(d.decode_s16(head)) * sin(a)
					d.encode_s16(tail, clampi(roundi(v), -32768, 32767))
			wav.data = d
			# The tail now ends with the opening itself, so its last few frames serve as the guard
			wav.loop_begin = xf - LOOP_GUARD
			frames -= LOOP_GUARD
		else:
			wav.data = wav.data + wav.data.slice(0, LOOP_GUARD * 2 * ch)
	wav.loop_end = frames


func _loudness_trim_db(wav: AudioStreamWAV, target_rms_db: float) -> float:
	if wav == null or wav.format != AudioStreamWAV.FORMAT_16_BITS:
		return 0.0
	var d := wav.data
	var n := d.size() / 2
	var step := maxi(1, n / 50000) | 1   # odd, so stereo files sample both channels
	var sum := 0.0
	var count := 0
	for i in range(0, n, step):
		var v := float(d.decode_s16(i * 2)) / 32768.0
		sum += v * v
		count += 1
	return clampf(target_rms_db - linear_to_db(sqrt(sum / maxf(1.0, count)) + 1e-6), -18.0, 18.0)


func _bake_reverse_alarm() -> AudioStreamWAV:
	## OSHA Reverse Backup Alarm: 1180 Hz, 0.42 s on, 0.48 s off
	var s := PackedFloat32Array()
	s.resize(int(SR_SFX * 0.90))
	for i in range(int(SR_SFX * 0.42)):
		var t := float(i) / float(SR_SFX)
		var env := minf(1.0, minf(t, 0.42 - t) / 0.003)
		s[i] = (sin(TAU * 1180.0 * t) + 0.25 * sin(TAU * 3540.0 * t)) * 0.16 * env
	var wav := _make_wav(s)
	_make_loop(wav, 0.0)
	return wav


func _make_wav(samples: PackedFloat32Array) -> AudioStreamWAV:
	var wav := AudioStreamWAV.new()
	wav.format = AudioStreamWAV.FORMAT_16_BITS
	wav.mix_rate = SR_SFX
	wav.stereo = false
	var n := samples.size()
	var bytes := PackedByteArray()
	bytes.resize(n * 2)
	for i in range(n):
		var raw := samples[i]
		var fin := raw if is_finite(raw) else 0.0
		var safe := clampf(0.92 * tanh(fin / 0.92), -0.95, 0.95)
		var v := clampi(roundi(safe * 32760.0), -31122, 31122)
		bytes.encode_s16(i * 2, v)
	wav.data = bytes
	return wav


func _bake_all_sfx_wavs() -> void:
	var rng := RandomNumberGenerator.new()
	rng.seed = 9091706

	# 1. Boot Footstep on Concrete/Asphalt (crisp 95ms low thud + grit scuff)
	var n_st := int(SR_SFX * 0.095)
	var s_conc := PackedFloat32Array(); s_conc.resize(n_st)
	var lp := 0.0
	for i in range(n_st):
		var t := float(i) / float(SR_SFX)
		var env := exp(-t * 38.0)
		var thud := sin(TAU * (92.0 - t * 320.0) * t) * 0.55
		lp = lp * 0.72 + rng.randf_range(-1.0, 1.0) * 0.28
		s_conc[i] = (thud + lp * 0.65) * env * 0.65
	_wav_step_conc = _make_wav(s_conc)

	# 2. Boot Footstep on Grass/Dirt (softer 110ms muffled rustle)
	var n_gr := int(SR_SFX * 0.11)
	var s_gr := PackedFloat32Array(); s_gr.resize(n_gr)
	lp = 0.0
	for i in range(n_gr):
		var t := float(i) / float(SR_SFX)
		var env := sin(minf(1.0, t / 0.025) * PI * 0.5) * exp(-t * 28.0)
		lp = lp * 0.55 + rng.randf_range(-1.0, 1.0) * 0.45
		s_gr[i] = (sin(TAU * 68.0 * t) * 0.30 + lp * 0.75) * env * 0.48
	_wav_step_grass = _make_wav(s_gr)

	# 3. Jump / Landing Thud (140ms)
	var n_jp := int(SR_SFX * 0.14)
	var s_jp := PackedFloat32Array(); s_jp.resize(n_jp)
	for i in range(n_jp):
		var t := float(i) / float(SR_SFX)
		s_jp[i] = (sin(TAU * (115.0 - t * 480.0) * t) * 0.75 + rng.randf_range(-0.2, 0.2)) * exp(-t * 24.0) * 0.70
	_wav_jump = _make_wav(s_jp)

	# 4. Pierce Enforcer Pneumatic Air-Brake Exhaust "PSSSHHH!" (580ms: brass quick-release snap -> 120 PSI jet -> bleed-down)
	var n_ab := int(SR_SFX * 0.58)
	var s_ab := PackedFloat32Array(); s_ab.resize(n_ab)
	var hp_prev := 0.0
	lp = 0.0
	var ab_mid := 0.0
	for i in range(n_ab):
		var t := float(i) / float(SR_SFX)
		var u := t / 0.58
		var env := minf(1.0, t / 0.004) * (1.0 if t < 0.13 else exp(-(t - 0.13) * 7.2)) * minf(1.0, (0.58 - t) / 0.055)
		var n := rng.randf_range(-1.0, 1.0)
		var hp := n - hp_prev * 0.88
		hp_prev = n
		# High-pressure dry-air jet narrows and drops pitch smoothly as brake chamber pressure vents
		var a := lerpf(0.88, 0.24, clampf(u * 1.12, 0.0, 1.0))
		lp += (hp - lp) * a
		ab_mid += (n - ab_mid) * lerpf(0.32, 0.10, u)
		var pop := (sin(TAU * 118.0 * t) * 0.55 + sin(TAU * 1840.0 * t) * 0.28) * exp(-t * 72.0)
		s_ab[i] = (lp * 0.78 + ab_mid * 0.24) * env + pop * 0.52
	_wav_airbrake = _make_wav(_normalize_samples(s_ab, 0.84))

	# 4b. Wiper Blade Rubber Swish (soft 380ms band-passed squeegee with slight rubber stutter)
	var n_wp := int(SR_SFX * 0.38)
	var s_wp := PackedFloat32Array(); s_wp.resize(n_wp)
	var wp_hi := 0.0
	var wp_lo := 0.0
	for i in range(n_wp):
		var t := float(i) / float(SR_SFX)
		var u := t / 0.38
		var env := sin(PI * sqrt(u)); env *= env
		var n := rng.randf_range(-1.0, 1.0)
		wp_hi += (n - wp_hi) * lerpf(0.30, 0.50, sin(PI * u))
		wp_lo += (wp_hi - wp_lo) * 0.14
		s_wp[i] = (wp_hi - wp_lo) * env * (0.82 + 0.18 * sin(TAU * 41.0 * t)) * 0.95
	_wav_wiper = _make_wav(s_wp)

	# 5. Station 9 Overhead Bay 1 Door Chain-Drive Motor Rumble (1.1s)
	var n_bd := int(SR_SFX * 1.15)
	var s_bd := PackedFloat32Array(); s_bd.resize(n_bd)
	lp = 0.0
	for i in range(n_bd):
		var t := float(i) / float(SR_SFX)
		var env := minf(1.0, t / 0.08) * minf(1.0, (1.15 - t) / 0.15)
		var hum := sin(TAU * 60.0 * t) * 0.35 + sin(TAU * 120.0 * t) * 0.25 + sin(TAU * 180.0 * t) * 0.15
		lp = lp * 0.88 + rng.randf_range(-1.0, 1.0) * 0.12
		var clank := 0.25 * sin(TAU * 19.0 * t) * lp
		s_bd[i] = (hum + clank + lp * 0.45) * env * 0.55
	_wav_baydoor = _make_wav(s_bd)

	# 6. Authentic PF&R BOEC Station 9 Firehouse Alert Tones (Motorola Quick-Call II: 569 Hz -> 855 Hz!)
	var n_dp := int(SR_SFX * 1.45)
	var s_dp := PackedFloat32Array(); s_dp.resize(n_dp)
	for i in range(n_dp):
		var t := float(i) / float(SR_SFX)
		var freq := 569.1 if t < 0.55 else 855.5
		var env := 1.0
		if t < 0.015: env = t / 0.015
		elif t > 0.53 and t < 0.57: env = 0.15
		elif t > 1.35: env = maxf(0.0, (1.45 - t) / 0.10)
		var tone := sin(TAU * freq * t) * 0.72 + sin(TAU * freq * 2.0 * t) * 0.16
		s_dp[i] = tone * env * 0.52
	_wav_dispatch = _make_wav(s_dp)

	# 7. Superman Double-Jump Takeoff Sonic Whoosh (450ms sweeping air rush!)
	var n_sm := int(SR_SFX * 0.45)
	var s_sm := PackedFloat32Array(); s_sm.resize(n_sm)
	lp = 0.0
	for i in range(n_sm):
		var t := float(i) / float(SR_SFX)
		var env := sin(minf(1.0, t / 0.06) * PI * 0.5) * exp(-t * 5.2)
		var alpha := clampf(0.06 + t * 0.55, 0.05, 0.55)
		lp = lp * (1.0 - alpha) + rng.randf_range(-1.0, 1.0) * alpha
		var sweep := sin(TAU * (140.0 + t * 420.0) * t) * 0.25 * exp(-t * 9.0)
		s_sm[i] = (lp * 1.2 + sweep) * env * 0.62
	_wav_superman = _make_wav(s_sm)

	# 8. Solid Collision Thud (160ms)
	var n_bm := int(SR_SFX * 0.16)
	var s_bm := PackedFloat32Array(); s_bm.resize(n_bm)
	for i in range(n_bm):
		var t := float(i) / float(SR_SFX)
		s_bm[i] = (sin(TAU * (75.0 - t * 240.0) * t) * 0.8 + rng.randf_range(-0.3, 0.3)) * exp(-t * 22.0) * 0.72
	_wav_bump = _make_wav(s_bm)

	# 9. V12 Holmatro Jaws of Life Hydraulic Spreader (1.15s: rising pump whine + steel tension groan + crisp door pop)
	_wav_hydraulic_spread = _bake_hydraulic_spread_wav(rng)
	# 10. V12 Lifepak 15 EMS Cardiac Monitor QRS Beep (72ms pure clinical tone)
	_wav_ecg_beep = _bake_ecg_beep_wav()
	# 11. V12 TriMet Gillig Bus Pneumatic Kneel / Air-Brake Exhaust Hiss (920ms)
	_wav_trimet_air_brake = _bake_trimet_air_brake_wav(rng)
	# 12. V12 Photo Mode DSLR Mechanical Focal-Plane Shutter Click (95ms)
	_wav_shutter_click = _bake_shutter_click_wav(rng)
	# 13. V13-B5 Warm Two-Tone Tactical Objective Completion Chime (460ms, peak <= 0.80)
	_wav_objective_chime = _bake_objective_chime_wav()
	# 14. V13-B5 Motorola Push-To-Talk Radio Order Ack Chirp (240ms, peak <= 0.80)
	_wav_radio_order_ack = _bake_radio_order_ack_wav(rng)
	# 15. V13-B5 Seamless Honda 4-Stroke PPV Blower Hum + Rushing Air Loop (1.60s, peak <= 0.80)
	_wav_ppv_fan = _bake_ppv_fan_loop_wav(rng)
	# 16. Ziamatic Quic-Lift Hydraulic Drop-Down Ladder Rack DC Pump Loop + Detent Latch Clunk
	_wav_hydraulic_rack_loop = _bake_hydraulic_rack_loop_wav(rng)
	_wav_hydraulic_rack_latch = _bake_hydraulic_rack_latch_wav(rng)
	# 17. Bendix Air-Brake Governor Quick-Release Sneeze ("PSSSHH!") on hard brake release
	_wav_brake_governor = _bake_brake_governor_sneeze_wav(rng)
	# 18. 500-Gallon NFPA 1901 Baffled Booster Tank Water Surge Thump on hard emergency stops
	_wav_tank_baffle = _bake_tank_baffle_thump_wav(rng)


func _normalize_samples(samples: PackedFloat32Array, target_peak: float) -> PackedFloat32Array:
	var top := 0.00001
	for i in range(samples.size()):
		var raw := samples[i]
		if not is_finite(raw):
			samples[i] = 0.0
		else:
			top = maxf(top, absf(raw))
	var scale := clampf(target_peak / top, 0.0, 8.0)
	var edge := mini(64, samples.size() / 6)
	for i in range(samples.size()):
		var v := samples[i] * scale
		if i < edge:
			v *= float(i) / float(edge)
		elif samples.size() - 1 - i < edge:
			v *= float(samples.size() - 1 - i) / float(edge)
		samples[i] = clampf(AMB_PEAK_LIMIT * tanh(v / AMB_PEAK_LIMIT), -AMB_PEAK_LIMIT, AMB_PEAK_LIMIT)
	return samples


func _bake_hydraulic_spread_wav(rng: RandomNumberGenerator) -> AudioStreamWAV:
	var dur := 1.15
	var n := int(SR_SFX * dur)
	var s := PackedFloat32Array()
	s.resize(n)
	var motor_ph := 0.0
	var gear_ph := 0.0
	var bp_hi := 0.0
	var bp_lo := 0.0
	var snap_y1 := 0.0; var snap_y2 := 0.0
	var body_y1 := 0.0; var body_y2 := 0.0
	var pop_idx := int(SR_SFX * 0.80)
	for i in range(n):
		var t := float(i) / float(SR_SFX)
		var wn := rng.randf_range(-1.0, 1.0)
		bp_hi += (wn - bp_hi) * 0.58
		bp_lo += (bp_hi - bp_lo) * 0.16
		var hiss := bp_hi - bp_lo

		var out := 0.0
		if t < 0.86:
			var u := clampf(t / 0.80, 0.0, 1.0)
			var pump_env := minf(1.0, t / 0.03) * (1.0 if t < 0.80 else maxf(0.0, 1.0 - (t - 0.80) / 0.06))
			var motor_hz := lerpf(320.0, 540.0, u * u)
			motor_ph += TAU * motor_hz / float(SR_SFX)
			gear_ph += TAU * (motor_hz * 0.25) / float(SR_SFX)
			var whine := (sin(motor_ph) * 0.45 + sin(motor_ph * 2.0) * 0.22 + sin(motor_ph * 3.0) * 0.10 + sin(gear_ph) * 0.28)
			var fluid := hiss * (0.28 + 0.32 * u)
			# High-torque steel groan just before the latch/pillar pops
			var groan := 0.0
			if t > 0.52 and t < 0.80:
				var gu := (t - 0.52) / 0.28
				groan = sin(TAU * lerpf(165.0, 235.0, gu) * t) * sin(PI * gu) * 0.35
			out += (whine * 0.52 + fluid + groan) * pump_env

		if i == pop_idx:
			snap_y1 = 1.0
			body_y1 = 0.85
		if i >= pop_idx:
			var pt := float(i - pop_idx) / float(SR_SFX)
			# Sharp sheet-steel snap + resonant frame pop + hydraulic pressure relief
			var snap_y := 1.72 * snap_y1 - 0.945 * snap_y2
			snap_y2 = snap_y1
			snap_y1 = snap_y
			var body_y := 1.93 * body_y1 - 0.968 * body_y2
			body_y2 = body_y1
			body_y1 = body_y
			var crack := wn * exp(-pt * 140.0) * 0.95
			var relief := hiss * exp(-pt * 11.0) * 0.42
			out += (snap_y * 0.65 + body_y * 0.55 + crack + relief)
		s[i] = out
	return _make_wav(_normalize_samples(s, 0.82))


func _bake_ecg_beep_wav() -> AudioStreamWAV:
	var dur := 0.072
	var n := int(SR_SFX * dur)
	var s := PackedFloat32Array()
	s.resize(n)
	for i in range(n):
		var t := float(i) / float(SR_SFX)
		var attack := 0.5 - 0.5 * cos(PI * clampf(t / 0.0035, 0.0, 1.0))
		var release := 0.5 - 0.5 * cos(PI * clampf((dur - t) / 0.008, 0.0, 1.0))
		var env := minf(attack, release)
		var tone := sin(TAU * 2048.0 * t) * 0.94 + sin(TAU * 6144.0 * t) * 0.06
		s[i] = tone * env * 0.72
	return _make_wav(s)


func _bake_trimet_air_brake_wav(rng: RandomNumberGenerator) -> AudioStreamWAV:
	var dur := 0.92
	var n := int(SR_SFX * dur)
	var s := PackedFloat32Array()
	s.resize(n)
	var hp_prev := 0.0
	var lp := 0.0
	var lp2 := 0.0
	for i in range(n):
		var t := float(i) / float(SR_SFX)
		var u := t / dur
		var wn := rng.randf_range(-1.0, 1.0)
		var hp := wn - hp_prev * 0.84
		hp_prev = wn
		# Pneumatic kneel valve exhaust sweeps down smoothly as air bags deflate
		var a := lerpf(0.76, 0.14, clampf(u * 1.15, 0.0, 1.0))
		lp += (hp - lp) * a
		lp2 += (lp - lp2) * 0.45
		var env := minf(1.0, t / 0.008) * (1.0 if t < 0.22 else exp(-(t - 0.22) * 3.8)) * minf(1.0, (dur - t) / 0.07)
		var solenoid := (sin(TAU * 138.0 * t) * 0.60 + sin(TAU * 520.0 * t) * 0.30) * exp(-t * 58.0)
		var settle := 0.0
		if t > 0.62:
			var st := t - 0.62
			settle = sin(TAU * 68.0 * st) * exp(-st * 24.0) * 0.32
		s[i] = lp2 * env * 0.85 + solenoid * 0.50 + settle
	return _make_wav(_normalize_samples(s, 0.80))


func _bake_shutter_click_wav(rng: RandomNumberGenerator) -> AudioStreamWAV:
	var dur := 0.095
	var n := int(SR_SFX * dur)
	var s := PackedFloat32Array()
	s.resize(n)
	var hp_prev := 0.0
	for i in range(n):
		var t := float(i) / float(SR_SFX)
		var wn := rng.randf_range(-1.0, 1.0)
		var hp := wn - hp_prev * 0.88
		hp_prev = wn
		# First curtain + mirror flip
		var c1 := (hp * 0.85 + sin(TAU * 1720.0 * t) * 0.45 + sin(TAU * 3880.0 * t) * 0.28) * exp(-t * 210.0)
		# Second curtain + mirror return 38 ms later
		var c2 := 0.0
		if t >= 0.038:
			var t2 := t - 0.038
			c2 = (hp * 0.72 + sin(TAU * 1340.0 * t2) * 0.50 + sin(TAU * 3120.0 * t2) * 0.24) * exp(-t2 * 185.0)
		s[i] = c1 + c2
	return _make_wav(_normalize_samples(s, 0.78))


func _bake_objective_chime_wav() -> AudioStreamWAV:
	## Crisp warm two-tone completion chime (E5 -> B5 perfect fifth) strictly peak-limited <= 0.80.
	var dur := 0.46
	var n := int(SR_SFX * dur)
	var s := PackedFloat32Array()
	s.resize(n)
	for i in range(n):
		var t := float(i) / float(SR_SFX)
		var out := 0.0
		# Tone 1: E5 (659.25 Hz) warm fundamental + soft chime harmonics
		if t < 0.30:
			var a1 := 0.5 - 0.5 * cos(PI * clampf(t / 0.006, 0.0, 1.0))
			var e1 := a1 * exp(-t * 10.5)
			out += (sin(TAU * 659.25 * t) * 0.74 + sin(TAU * 1318.5 * t) * 0.20 + sin(TAU * 1977.75 * t) * 0.07) * e1
		# Tone 2: B5 (987.77 Hz) bright crisp resolution chime
		if t >= 0.11:
			var t2 := t - 0.11
			var a2 := 0.5 - 0.5 * cos(PI * clampf(t2 / 0.005, 0.0, 1.0))
			var rel2 := clampf((dur - t) / 0.035, 0.0, 1.0)
			var e2 := a2 * exp(-t2 * 7.2) * rel2
			out += (sin(TAU * 987.77 * t2) * 0.78 + sin(TAU * 1975.54 * t2) * 0.18 + sin(TAU * 2963.31 * t2) * 0.06) * e2
		s[i] = out
	return _make_wav(_normalize_samples(s, 0.78))


func _bake_radio_order_ack_wav(rng: RandomNumberGenerator) -> AudioStreamWAV:
	## Tactile Motorola APX P25 push-to-talk talk-permit triple chirp + brief squelch tail (peak <= 0.80).
	var dur := 0.24
	var n := int(SR_SFX * dur)
	var s := PackedFloat32Array()
	s.resize(n)
	var bp_hi := 0.0
	var bp_lo := 0.0
	# Three tight crisp 28 ms talk-permit pips (Motorola cadence)
	var pulses := [[0.004, 910.0], [0.050, 910.0], [0.096, 1365.0]]
	for i in range(n):
		var t := float(i) / float(SR_SFX)
		var wn := rng.randf_range(-1.0, 1.0)
		bp_hi += (wn - bp_hi) * 0.62
		bp_lo += (bp_hi - bp_lo) * 0.18
		var squelch := bp_hi - bp_lo
		var out := 0.0
		for p in pulses:
			var t0: float = p[0]
			var hz: float = p[1]
			var dt_p := t - t0
			if dt_p >= 0.0 and dt_p < 0.028:
				var attack := clampf(dt_p / 0.0025, 0.0, 1.0)
				var release := clampf((0.028 - dt_p) / 0.003, 0.0, 1.0)
				var env := minf(attack, release)
				out += (sin(TAU * hz * dt_p) * 0.82 + sin(TAU * hz * 2.0 * dt_p) * 0.14 + sin(TAU * hz * 3.0 * dt_p) * 0.06) * env
		# Subtle mechanical PTT micro-click at onset + short VHF carrier squelch tail
		if t < 0.010:
			out += squelch * exp(-t * 280.0) * 0.45
		elif t >= 0.132 and t < 0.185:
			var st := t - 0.132
			out += squelch * minf(1.0, st / 0.005) * exp(-st * 48.0) * 0.22
		s[i] = out
	return _make_wav(_normalize_samples(s, 0.78))


func _bake_ppv_fan_loop_wav(rng: RandomNumberGenerator) -> AudioStreamWAV:
	## Seamless 1.60 s Honda 4-stroke PPV blower engine hum + shroud impeller + rushing air layer (peak <= 0.78).
	var dur := 1.60
	var n := int(round(float(SR_SFX) * dur))
	var xfade := int(round(float(SR_SFX) * 0.24))
	var total_n := n + xfade
	var air := PackedFloat32Array()
	air.resize(total_n)
	var hi1 := 0.0
	var hi2 := 0.0
	var lo1 := 0.0
	var lo2 := 0.0
	var lo_rush := 0.0
	for i in range(total_n):
		var wn := rng.randf_range(-1.0, 1.0)
		# Mid-high rushing shroud airflow (300..3600 Hz)
		hi1 += (wn - hi1) * 0.56
		hi2 += (hi1 - hi2) * 0.56
		lo1 += (hi2 - lo1) * 0.08
		var mid_air := hi2 - lo1
		lo2 += (mid_air - lo2) * 0.08
		# Low turbulent jet body
		lo_rush += (wn - lo_rush) * 0.09
		air[i] = (mid_air - lo2) * 1.35 + lo_rush * 0.65
	# Cross-fold airflow noise tail into head for a 100% seamless loop
	for i in range(xfade):
		var a := (float(i) + 0.5) / float(xfade) * PI * 0.5
		air[i] = air[i] * sin(a) + air[n + i] * cos(a)

	# Exact integer harmonic frequencies of 1 / 1.60 s = 0.625 Hz for zero-seam periodic engine + impeller hum
	var f0 := float(SR_SFX) / float(n)
	var s := PackedFloat32Array()
	s.resize(n)
	for i in range(n):
		var ph := TAU * f0 * float(i) / float(SR_SFX)
		# Honda 4-stroke ~3300 RPM: firing 27.5 Hz (44*f0), crank 55 Hz (88*f0), exhaust overtones
		var eng := sin(ph * 44.0) * 0.42 + sin(ph * 88.0 + 0.4) * 0.34 + sin(ph * 132.0 + 1.1) * 0.22 + sin(ph * 176.0 + 1.9) * 0.14 + sin(ph * 264.0 + 0.7) * 0.08
		# 7-blade shroud impeller pass tone (~385 Hz = 616*f0) + soft 2nd harmonic
		var blade := sin(ph * 616.0 + 0.3) * 0.12 + sin(ph * 1232.0 + 1.2) * 0.04
		var flutter := 0.90 + 0.10 * sin(ph * 44.0)
		s[i] = eng * 0.52 + blade + air[i] * 0.62 * flutter

	# Remove DC offset and normalize strictly <= 0.78 without edge fade (looped seamlessly!)
	var mean := 0.0
	for v in s:
		mean += v
	mean /= float(n)
	var top := 0.00001
	for i in range(n):
		s[i] -= mean
		top = maxf(top, absf(s[i]))
	var scale := clampf(0.76 / top, 0.0, 8.0)
	for i in range(n):
		s[i] = clampf(s[i] * scale, -0.82, 0.82)
	var wav := _make_wav(s)
	_make_loop(wav, 0.0)
	return wav


func _bake_hydraulic_rack_loop_wav(rng: RandomNumberGenerator) -> AudioStreamWAV:
	## Seamless 1.20 s 12V DC Ziamatic Quic-Lift electric-over-hydraulic ladder rack pump whine + fluid bypass.
	var dur := 1.20
	var n := int(round(float(SR_SFX) * dur))
	var xfade := int(round(float(SR_SFX) * 0.18))
	var total_n := n + xfade
	var fluid := PackedFloat32Array()
	fluid.resize(total_n)
	var hi := 0.0
	var lo := 0.0
	for i in range(total_n):
		var wn := rng.randf_range(-1.0, 1.0)
		hi += (wn - hi) * 0.52
		lo += (hi - lo) * 0.14
		fluid[i] = (hi - lo) * 1.15
	for i in range(xfade):
		var a := (float(i) + 0.5) / float(xfade) * PI * 0.5
		fluid[i] = fluid[i] * sin(a) + fluid[n + i] * cos(a)

	# Whole-cycle harmonics of f0 = 1 / 1.20 s = 0.833333 Hz for 100% seamless DC hydraulic gear-pump loop
	var f0 := float(SR_SFX) / float(n)
	var s := PackedFloat32Array()
	s.resize(n)
	for i in range(n):
		var ph := TAU * f0 * float(i) / float(SR_SFX)
		# DC motor armature (~285 Hz = 342*f0) + gear-pump tooth whine (~570 Hz, ~855 Hz, ~1140 Hz)
		var motor := sin(ph * 342.0) * 0.42 + sin(ph * 684.0 + 0.4) * 0.28 + sin(ph * 1026.0 + 1.1) * 0.15 + sin(ph * 1368.0 + 0.7) * 0.08
		# Low hydraulic cylinder pressure pulse (~47.5 Hz = 57*f0) + subtle actuator load ripple
		var gear := sin(ph * 57.0) * 0.22 + sin(ph * 114.0 + 0.8) * 0.14
		var ripple := 0.92 + 0.08 * sin(ph * 12.0)
		s[i] = (motor * 0.58 + gear * 0.34 + fluid[i] * 0.38) * ripple

	var mean := 0.0
	for v in s:
		mean += v
	mean /= float(n)
	var top := 0.00001
	for i in range(n):
		s[i] -= mean
		top = maxf(top, absf(s[i]))
	var scale := clampf(0.76 / top, 0.0, 8.0)
	for i in range(n):
		s[i] = clampf(s[i] * scale, -0.82, 0.82)
	var wav := _make_wav(s)
	_make_loop(wav, 0.0)
	return wav


func _bake_hydraulic_rack_latch_wav(rng: RandomNumberGenerator) -> AudioStreamWAV:
	## 280 ms Ziamatic hydraulic valve pressure-relief chirp + heavy steel ladder-rack lock detent clunk.
	var dur := 0.28
	var n := int(SR_SFX * dur)
	var s := PackedFloat32Array()
	s.resize(n)
	var bp_hi := 0.0
	var bp_lo := 0.0
	for i in range(n):
		var t := float(i) / float(SR_SFX)
		var wn := rng.randf_range(-1.0, 1.0)
		bp_hi += (wn - bp_hi) * 0.58
		bp_lo += (bp_hi - bp_lo) * 0.18
		var clunk := (
			sin(TAU * 135.0 * t) * 0.62
			+ sin(TAU * 380.0 * t) * 0.44
			+ sin(TAU * 1180.0 * t) * 0.28
			+ sin(TAU * 2420.0 * t) * 0.16
		) * exp(-t * 36.0)
		var relief := (bp_hi - bp_lo) * minf(1.0, t / 0.006) * exp(-t * 16.0) * 0.55
		s[i] = clunk + relief
	return _make_wav(_normalize_samples(s, 0.80))


func _bake_brake_governor_sneeze_wav(rng: RandomNumberGenerator) -> AudioStreamWAV:
	## Authentic Bendix quick-release / air-brake governor sneeze ("POP-PSSSHH!", 440 ms):
	## crisp brass relay unloader snap -> high-pressure dry-air burst -> tight sweeping bleed-down.
	var dur := 0.44
	var n := int(SR_SFX * dur)
	var s := PackedFloat32Array()
	s.resize(n)
	var hp_prev := 0.0
	var lp := 0.0
	var mid := 0.0
	for i in range(n):
		var t := float(i) / float(SR_SFX)
		var u := t / dur
		var wn := rng.randf_range(-1.0, 1.0)
		var hp := wn - hp_prev * 0.90
		hp_prev = wn
		# Brass relay valve quick pop at onset (t = 0..18 ms)
		var pop := (
			sin(TAU * 145.0 * t) * 0.62
			+ sin(TAU * 780.0 * t) * 0.34
			+ sin(TAU * 2150.0 * t) * 0.26
		) * exp(-t * 88.0)
		# High-velocity dry-air exhaust jet narrows rapidly as brake chamber vents
		var jet_env := minf(1.0, t / 0.0035) * (1.0 if t < 0.075 else exp(-(t - 0.075) * 9.5)) * minf(1.0, (dur - t) / 0.045)
		lp += (hp - lp) * lerpf(0.92, 0.26, clampf(u * 1.18, 0.0, 1.0))
		mid += (wn - mid) * lerpf(0.36, 0.12, u)
		# Subtle double-flutter sneeze tail on the Bendix diaphragm
		var flutter := 0.90 + 0.10 * sin(TAU * 52.0 * t)
		s[i] = (lp * 0.84 + mid * 0.20) * jet_env * flutter + pop * 0.58
	return _make_wav(_normalize_samples(s, 0.84))


func _bake_tank_baffle_thump_wav(rng: RandomNumberGenerator) -> AudioStreamWAV:
	## Subtle 500-gallon (1,893 kg) NFPA 1901 baffled poly booster tank water-surge thump on hard emergency stops:
	## muffled hydraulic low-frequency bulkhead slam (38-92 Hz) + muted liquid slosh + damped baffle rebound (~270 ms later).
	var dur := 0.92
	var n := int(SR_SFX * dur)
	var s := PackedFloat32Array()
	s.resize(n)
	var lp1 := 0.0
	var lp2 := 0.0
	var slosh_lp := 0.0
	var ph1 := 0.0
	var ph2 := 0.0
	for i in range(n):
		var t := float(i) / float(SR_SFX)
		var wn := rng.randf_range(-1.0, 1.0)
		lp1 += (wn - lp1) * 0.045
		lp2 += (lp1 - lp2) * 0.032
		slosh_lp += (wn - slosh_lp) * 0.12
		# Primary forward water surge slamming the front poly tank bulkhead (pitch drops 78 -> 38 Hz)
		var f1 := lerpf(38.0, 78.0, exp(-t * 14.0))
		ph1 = fmod(ph1 + TAU * f1 / float(SR_SFX), TAU)
		var env1 := minf(1.0, t / 0.018) * exp(-t * 8.2)
		var impact1 := (sin(ph1) * 0.88 + sin(ph1 * 2.0) * 0.28 + lp2 * 1.45) * env1
		# Damped secondary baffle rebound ~275 ms later
		var impact2 := 0.0
		if t >= 0.275:
			var t2 := t - 0.275
			var f2 := lerpf(42.0, 66.0, exp(-t2 * 12.0))
			ph2 = fmod(ph2 + TAU * f2 / float(SR_SFX), TAU)
			var env2 := minf(1.0, t2 / 0.022) * exp(-t2 * 7.4)
			impact2 = (sin(ph2) * 0.50 + sin(ph2 * 2.0) * 0.14 + lp2 * 0.72) * env2 * 0.52
		# Muted turbulent water swirl rushing through the internal poly baffle ports
		var slosh_env := sin(PI * clampf(t / 0.86, 0.0, 1.0)) * exp(-t * 2.2)
		var swirl := (slosh_lp - lp1) * slosh_env * 0.22
		s[i] = impact1 + impact2 + swirl
	return _make_wav(_normalize_samples(s, 0.82))


static func get_wav_peak(wav: AudioStreamWAV) -> float:
	if wav == null or wav.data.is_empty():
		return 0.0
	if wav.format == AudioStreamWAV.FORMAT_16_BITS:
		var d := wav.data
		var n := d.size() / 2
		var peak := 0.0
		for i in range(n):
			var v := absf(float(d.decode_s16(i * 2)) / 32768.0)
			if v > peak:
				peak = v
		return peak
	return 0.0


func _play_sfx(wav: AudioStreamWAV, vol_db: float = -8.0, pitch: float = 1.0) -> void:
	if wav == null or _sfx_players.is_empty():
		return
	var p := _sfx_players[_sfx_idx]
	_sfx_idx = (_sfx_idx + 1) % _sfx_players.size()
	p.stream = wav
	p.volume_db = vol_db
	p.pitch_scale = pitch
	p.play()


func play_footstep(on_grass: bool = false) -> void:
	var pitch := randf_range(0.90, 1.12)
	_play_sfx(_wav_step_grass if on_grass else _wav_step_conc, -11.0 if on_grass else -9.5, pitch)

func play_jump() -> void:
	_play_sfx(_wav_jump, -10.0, randf_range(0.95, 1.08))

func play_air_brake_release() -> void:
	## Cooldown is shared by every caller, so one stop never hisses twice.
	var now := Time.get_ticks_msec()
	if _last_brake_ms > 0 and now - _last_brake_ms < 1400:
		return
	_last_brake_ms = now
	_air_brake_cycles += 1
	if _air_brake_cycles >= 3:
		_air_brake_cycles = 0
		_dryer_t = minf(_dryer_t, randf_range(3.5, 8.0))
	_play_sfx(_wav_airbrake, -10.0 if engine_inside_cab else -6.5, randf_range(0.95, 1.05))

func play_airbrake() -> void:
	play_air_brake_release()

func play_brake_governor_sneeze() -> void:
	## Crisp Bendix quick-release / governor exhaust ("pssshh") when releasing a hard service-brake application.
	var now := Time.get_ticks_msec()
	if now - _last_gov_sneeze_ms < 1200 or (now - _last_brake_ms < 950 and _last_brake_ms > 0):
		return
	_last_gov_sneeze_ms = now
	_air_brake_cycles += 1
	if _air_brake_cycles >= 3:
		_air_brake_cycles = 0
		_dryer_t = minf(_dryer_t, randf_range(3.0, 7.5))
	_play_sfx(_wav_brake_governor, -11.5 if engine_inside_cab else -7.8, randf_range(0.94, 1.07))

func play_tank_baffle_thump(intensity: float = 0.8) -> void:
	## Subtle 500-gallon baffled poly booster tank water-surge thump behind the cab bulkhead on hard emergency stops.
	var now := Time.get_ticks_msec()
	if now - _last_baffle_ms < 3000:
		return
	_last_baffle_ms = now
	var k := clampf(intensity if is_finite(intensity) else 0.8, 0.25, 1.0)
	var base_db := lerpf(-13.5, -7.2, k) if engine_inside_cab else lerpf(-17.5, -11.0, k)
	_play_sfx(_wav_tank_baffle, base_db, randf_range(0.93, 1.05))
	if engine_inside_cab:
		trigger_haptic(0.0, 0.34 * k, 0.14)

func play_wiper_swish() -> void:
	_play_sfx(_wav_wiper, -21.0, randf_range(0.92, 1.06))

func play_bay_door() -> void:
	_play_sfx(_wav_baydoor, -9.0, 1.0)

func play_dispatch_alert() -> void:
	_play_sfx(_wav_dispatch, -6.5, 1.0)

func play_superman_takeoff() -> void:
	_play_sfx(_wav_superman, -7.5, 1.0)

func play_collision_bump(intensity: float = 1.0) -> void:
	_play_sfx(_wav_bump, lerpf(-16.0, -5.0, clampf(intensity, 0.0, 1.0)), randf_range(0.85, 1.15))

func play_hydraulic_spread() -> void:
	## Holmatro Jaws of Life hydraulic pump whine + steel pop.
	_play_sfx(_wav_hydraulic_spread, -6.5, randf_range(0.97, 1.03))

func play_hydraulic_rack_whine(active: bool = true) -> void:
	## Right-side Ziamatic Quic-Lift hydraulic drop-down ladder rack DC pump whine.
	## Supports toggle (true/false), per-frame state calls, or one-shot pulse (auto-releases cleanly after 6.0 s).
	if active:
		var was_active := _rack_hydraulic_active
		_rack_hydraulic_active = true
		_rack_hydraulic_timer = 6.0
		if not was_active:
			_play_sfx(_wav_hydraulic_rack_latch, -13.0, randf_range(1.12, 1.20))
	else:
		if _rack_hydraulic_active:
			_rack_hydraulic_active = false
			_rack_hydraulic_timer = 0.0
			_play_sfx(_wav_hydraulic_rack_latch, -8.5 if engine_inside_cab else -6.5, randf_range(0.94, 1.04))

func play_ecg_beep(hr_bpm: float = 78.0) -> void:
	## Crisp Lifepak 15 EMS cardiac monitor QRS beep; pitch reflects heart-rate urgency.
	var bpm := clampf(hr_bpm if is_finite(hr_bpm) else 78.0, 30.0, 220.0)
	last_ecg_bpm = bpm
	var pitch := clampf(0.90 + (bpm - 40.0) / 160.0 * 0.24, 0.88, 1.16)
	_play_sfx(_wav_ecg_beep, -9.5, pitch)

func play_trimet_air_brake() -> void:
	## TriMet Gillig bus pneumatic kneel & air-suspension exhaust hiss.
	_play_sfx(_wav_trimet_air_brake, -8.5 if engine_inside_cab else -6.0, randf_range(0.95, 1.05))

func play_shutter_click() -> void:
	## Crisp DSLR mechanical shutter click for Photo Mode.
	_play_sfx(_wav_shutter_click, -7.5, randf_range(0.98, 1.02))

func play_objective_chime() -> void:
	## Crisp warm two-tone tactical objective completion chime.
	_play_sfx(_wav_objective_chime, -7.0, 1.0)

func play_radio_order_ack() -> void:
	## Tactile Motorola push-to-talk radio order acknowledgement chirp.
	_play_sfx(_wav_radio_order_ack, -7.5, randf_range(0.99, 1.01))

func set_ppv_fan_audio(active: bool, dist_m: float) -> void:
	## Continuous Honda 4-stroke PPV blower hum + rushing air layer attenuated smoothly by distance.
	if not is_finite(dist_m):
		return
	_ppv_active = active
	_ppv_dist_m = maxf(0.0, dist_m)
	if not active:
		_ppv_target = 0.0
		return
	var near := pow(clampf(1.0 - maxf(0.0, _ppv_dist_m - 1.5) / 36.5, 0.0, 1.0), 1.55)
	_ppv_target = near * (0.55 if engine_inside_cab else 1.0)

func trigger_haptic(weak: float, strong: float, duration_s: float = 0.14) -> void:
	## Cross-platform gamepad haptic feedback; safe no-op when no joypad is connected.
	if not haptic_enabled:
		return
	if not is_finite(weak) or not is_finite(strong) or not is_finite(duration_s):
		return
	var w := clampf(weak, 0.0, 1.0)
	var s := clampf(strong, 0.0, 1.0)
	var d := clampf(duration_s, 0.01, 2.5)
	if w <= 0.001 and s <= 0.001:
		return
	var pads := Input.get_connected_joypads()
	if pads.is_empty():
		return
	for pad_id in pads:
		Input.start_joy_vibration(pad_id, w, s, d)

func trigger_thunder(intensity: float = 0.85) -> void:
	if not is_finite(intensity):
		return
	_thunder_env = maxf(_thunder_env, clampf(intensity, 0.0, 1.0))

func set_rain_surface(surface_mode: String) -> void:
	## Force or release surface-aware rain acoustics: "auto", "cab", "concrete" (or "asphalt"/"outdoor"), "canopy" (or "park"/"trees").
	var m := surface_mode.strip_edges().to_lower()
	if m in ["cab", "interior", "in_cab", "engine9"]:
		rain_surface_mode = "cab"
	elif m in ["canopy", "park", "trees", "forest"]:
		rain_surface_mode = "canopy"
		rain_canopy_mix = 1.0
	elif m in ["concrete", "asphalt", "outdoor", "street", "pavement"]:
		rain_surface_mode = "concrete"
		rain_canopy_mix = 0.0
	else:
		rain_surface_mode = "auto"

func set_environment_context(actor_pos: Vector3, in_cab: bool = false, near_canopy: bool = false) -> void:
	## Feeds world position & cab/canopy context for surface-aware rain acoustics.
	engine_inside_cab = in_cab
	if rain_surface_mode == "auto":
		var in_park := near_canopy
		if not in_park:
			var p2 := Vector2(actor_pos.x, actor_pos.z)
			for z: Rect2 in CANOPY_ZONES:
				if z.has_point(p2):
					in_park = true
					break
		rain_canopy_mix = 1.0 if in_park else 0.0

func get_active_rain_surface() -> String:
	if rain_surface_mode == "cab" or (rain_surface_mode == "auto" and engine_inside_cab):
		return "cab"
	if rain_surface_mode == "canopy" or (rain_surface_mode == "auto" and rain_canopy_mix > 0.35):
		return "canopy"
	return "concrete"

func set_fire_audio(intensity: float, dist_m: float) -> void:
	## Continuous structure fire furnace roar + stochastic wood crackle/pop that attenuates smoothly with distance.
	if not is_finite(intensity) or not is_finite(dist_m):
		return
	_fire_intensity_target = clampf(intensity, 0.0, 1.0)
	_fire_dist_m = maxf(0.0, dist_m)

func get_last_ambience_peak() -> float:
	return _last_amb_peak

func render_ambience_test_block(frames: int, delta: float = 0.016) -> PackedFloat32Array:
	## Renders `frames` of the live ambience + surface-aware rain + structure fire DSP chain for verification.
	var n := maxi(1, frames)
	_render_ambience_block(n, maxf(delta, 0.001))
	return _amb_scratch.slice(0, n)


func update_state(e9_speed_mps: float, e9_throttle: float, e9_driven: bool, e9_1p: bool,
				  dist_to_e9: float, rain_f: float, fly_speed_mps: float, is_flying: bool) -> void:
	var safe_spd := e9_speed_mps if is_finite(e9_speed_mps) else 0.0
	var safe_thr := e9_throttle if is_finite(e9_throttle) else 0.0
	var abs_spd := absf(safe_spd)
	engine_reverse = e9_driven and safe_spd < -0.35
	engine_inside_cab = e9_driven and e9_1p
	_update_drivetrain(safe_spd, safe_thr, e9_driven, minf(get_process_delta_time(), 0.1))

	# Air-brake exhaust when Engine 9 comes to a stop + subtle 500-gallon tank baffle surge on hard emergency stops
	if abs_spd > 2.8:
		_was_moving_fast = true
	elif _was_moving_fast and abs_spd < 0.35:
		_was_moving_fast = false
		if e9_driven:
			play_air_brake_release()
			if _stop_peak_decel >= 4.8 and _stop_peak_speed >= 4.8:
				_baffle_pending_t = 0.12
				_baffle_pending_intensity = clampf((_stop_peak_decel - 4.2) / 6.0, 0.38, 1.0)
		_stop_peak_decel = 0.0
		_stop_peak_speed = 0.0
		_hard_brake_held_s = 0.0

	if e9_driven:
		engine_audible_gain = 0.66 if e9_1p else 0.85
	else:
		# Spatial distance falloff from Engine 9 idle diesel!
		var safe_dist := dist_to_e9 if is_finite(dist_to_e9) else 999.0
		engine_audible_gain = clampf(1.0 - safe_dist / 34.0, 0.0, 1.0) * 0.55

	weather_rain = clampf(rain_f if is_finite(rain_f) else 0.0, 0.0, 1.0)
	var safe_fly := fly_speed_mps if is_finite(fly_speed_mps) else 0.0
	superman_speed_norm = clampf(safe_fly / 75.0, 0.0, 1.0) if is_flying else 0.0


func _update_drivetrain(speed: float, throttle: float, driven: bool, dt: float) -> void:
	var safe_dt := maxf(dt, 0.001)
	var spd := absf(speed)
	var prev_spd := absf(_prev_speed_mps)
	var inst_decel := maxf(0.0, (prev_spd - spd) / safe_dt)
	_decel_mps2 = lerpf(_decel_mps2, inst_decel, 1.0 - exp(-safe_dt * 12.0))
	_prev_speed_mps = speed

	# Pedal against the direction of travel is the service brake, not engine load
	var braking := (speed > 0.5 and throttle < 0.0) or (speed < -0.5 and throttle > 0.0)
	var hard_braking := driven and spd > 0.8 and (braking or _decel_mps2 > 3.4)
	engine_throttle = 0.0 if braking else clampf(absf(throttle), 0.0, 1.0)
	_shift_t = maxf(0.0, _shift_t - dt)

	# Track hard brake duration & peak emergency-stop deceleration for governor release sneeze + 500-gal tank baffle thump
	if hard_braking:
		_hard_brake_held_s += dt
		_stop_peak_decel = maxf(_stop_peak_decel, _decel_mps2)
		_stop_peak_speed = maxf(_stop_peak_speed, spd)
	else:
		if driven and _hard_brake_held_s >= 0.28 and spd >= 0.45 and _decel_mps2 < 1.8:
			# Hard service-brake release while rolling: crisp Bendix air-brake governor sneeze ("pssshh!")
			play_brake_governor_sneeze()
			if _stop_peak_decel >= 6.8 and _stop_peak_speed >= 7.0:
				_baffle_pending_t = 0.14
				_baffle_pending_intensity = clampf((_stop_peak_decel - 5.5) / 5.5, 0.35, 0.90)
			_stop_peak_decel = 0.0
			_stop_peak_speed = 0.0
		_hard_brake_held_s = 0.0
		if spd > 1.0 and engine_throttle > 0.20:
			_stop_peak_decel = 0.0
			_stop_peak_speed = 0.0

	var prev_gear := _gear
	var downshifted := false
	var target := RPM_IDLE
	if speed < -0.35:
		_gear = 0
		target = lerpf(RPM_IDLE, 1900.0, clampf(spd / 8.5, 0.0, 1.0))
	else:
		while _gear < GEAR_MPS.size() - 1 and spd >= GEAR_MPS[_gear + 1]:
			_gear += 1
			_shift_t = SHIFT_TIME
		while _gear > 0 and spd < GEAR_MPS[_gear] - 0.9:   # hysteresis: no gear hunting
			_gear -= 1
		downshifted = _gear < prev_gear
		var lo := GEAR_MPS[_gear]
		var hi := GEAR_MPS[_gear + 1] if _gear < GEAR_MPS.size() - 1 else TOP_GEAR_MPS
		var frac := (spd - lo) / (hi - lo)
		target = lerpf(RPM_IDLE if _gear == 0 else RPM_AFTER_SHIFT, RPM_MAX, frac)
		# Torque-converter slip: revs surge ahead of road speed under load, low in the gear
		if _shift_t <= 0.0:
			target += engine_throttle * 380.0 * clampf(1.0 - frac, 0.0, 1.0)
	target = clampf(target, RPM_IDLE, RPM_MAX)

	# Allison 3000 EVS auto-downshift rev-match + Jacobs C-Brake engine-retarder chatter on downshift deceleration
	if downshifted and driven and engine_throttle < 0.12 and spd > 4.6 and (braking or _decel_mps2 > 1.6):
		_engine_rpm = maxf(_engine_rpm, minf(RPM_MAX, target + 160.0))
		_trigger_jake_brake_burst(1550, 1.06)

	# Lifting off after a pull at road speed (or braking down from response speed) drops the Jake brake in
	if engine_throttle > 0.30 or (driven and spd > JAKE_MIN_MPS):
		_jake_armed = true
	elif engine_throttle < 0.05 and _jake_armed:
		if driven and (speed > JAKE_MIN_MPS or (braking and spd > 8.5)):
			_jake_armed = false
			play_jake_brake()
		elif spd < 5.0:
			_jake_armed = false

	var shifting := _shift_t > 0.0
	_engine_rpm = lerpf(_engine_rpm, target, 1.0 - exp(-dt * (13.0 if shifting else 6.0)))
	engine_rpm_norm = clampf((_engine_rpm - RPM_IDLE) / (RPM_MAX - RPM_IDLE), 0.0, 1.0)
	# Fuel is cut briefly during each upshift, then torque comes back in
	var load_target := engine_throttle * (0.18 if shifting else 1.0)
	_engine_load = lerpf(_engine_load, load_target, 1.0 - exp(-dt * (18.0 if shifting else 7.0)))


func _process(delta: float) -> void:
	var dt := minf(delta, 0.1)
	_foley_ready(false)
	_update_engine_audio(delta)
	_update_custom_siren(delta)
	_update_ppv_audio(dt)
	_update_rack_hydraulic_audio(dt)
	_update_foley_loops(dt)
	_fill_ambience_stream(delta)


func _update_rack_hydraulic_audio(dt: float) -> void:
	if _rack_hydraulic_player == null:
		return
	if _rack_hydraulic_active:
		_rack_hydraulic_timer -= dt
		if _rack_hydraulic_timer <= 0.0:
			_rack_hydraulic_active = false
	var target := (0.52 if engine_inside_cab else 0.92) if _rack_hydraulic_active else 0.0
	var rate := 8.5 if target > _rack_hydraulic_gain else 6.0
	_rack_hydraulic_gain = lerpf(_rack_hydraulic_gain, target, 1.0 - exp(-dt * rate))
	if _rack_hydraulic_gain < 0.0005 and target <= 0.0:
		_rack_hydraulic_gain = 0.0
	# Realistic 12V hydraulic motor pitch rises under load and sags cleanly on spin-down
	var pitch := lerpf(0.84, 1.04, clampf(_rack_hydraulic_gain / 0.92, 0.0, 1.0))
	_drive_loop(_rack_hydraulic_player, _rack_hydraulic_gain, -9.5, pitch)


func _update_ppv_audio(dt: float) -> void:
	if _ppv_player == null:
		return
	if _ppv_active:
		var near := pow(clampf(1.0 - maxf(0.0, _ppv_dist_m - 1.5) / 36.5, 0.0, 1.0), 1.55)
		_ppv_target = near * (0.55 if engine_inside_cab else 1.0)
	else:
		_ppv_target = 0.0
	var rate := 5.5 if _ppv_target > _ppv_gain else 4.0
	_ppv_gain = lerpf(_ppv_gain, _ppv_target, 1.0 - exp(-dt * rate))
	if _ppv_gain < 0.0005 and _ppv_target <= 0.0:
		_ppv_gain = 0.0
	ppv_audio_level = _ppv_gain
	var spool := clampf(_ppv_gain / maxf(_ppv_target, 0.05), 0.0, 1.0) if _ppv_active else clampf(_ppv_gain * 1.4, 0.0, 1.0)
	var pitch := lerpf(0.82, 1.02, spool)
	_drive_loop(_ppv_player, _ppv_gain, -9.5, pitch)


func _update_engine_audio(delta: float) -> void:
	var dt := minf(delta, 0.1)
	_engine_gain = lerpf(_engine_gain, engine_audible_gain, 1.0 - exp(-dt * 8.0))
	# The idle loop is only right near idle. Throttle brings the load loop in early; revs bring it in regardless.
	var want := smoothstep(850.0, 1400.0, _engine_rpm + 350.0 * _engine_load)
	_load_blend = lerpf(_load_blend, want, 1.0 - exp(-dt * 9.0))

	# A governed idle hunts slightly; it steadies as the revs climb
	_wander_t = fmod(_wander_t + dt, 1000.0)
	var wander := (sin(_wander_t * 1.9) + 0.6 * sin(_wander_t * 4.3)) * 0.005 * (1.0 - engine_rpm_norm)
	var idle_pitch := minf(_engine_rpm / IDLE_LOOP_RPM, 2.2) + wander
	if _idle_is_custom:
		idle_pitch = minf(lerpf(IDLE_PITCH.x, IDLE_PITCH.y, engine_rpm_norm) + wander, IDLE_PITCH.y)
	var load_pitch := _engine_rpm / LOAD_LOOP_RPM
	if _load_is_custom:
		load_pitch = lerpf(LOAD_PITCH.x, LOAD_PITCH.y, engine_rpm_norm)

	# Equal-power crossfade, so the total level does not dip halfway. Coasting is quieter than pulling.
	var level := _engine_gain * lerpf(0.75, 1.0, maxf(_engine_load, engine_rpm_norm * 0.5))
	_drive_loop(_idle_player, level * cos(_load_blend * PI * 0.5), _idle_trim_db, idle_pitch)
	_drive_loop(_load_player, level * sin(_load_blend * PI * 0.5) * lerpf(0.55, 1.0, _engine_load), _load_trim_db, load_pitch)
	if _foley_loaded and _diesel_sub_player != null:
		# Multi-harmonic Cummins X12/L9 inline-6 sub-firing rumble locked strictly to engine RPM
		var sub_pitch := clampf(_engine_rpm / IDLE_LOOP_RPM + wander * 0.5, 0.70, 3.35)
		var sub_gain := level * lerpf(0.55, 1.0, _engine_load)
		_drive_loop(_diesel_sub_player, sub_gain, -10.5, sub_pitch)
	_update_engine_extras(dt)

	if engine_reverse != _beep_player.playing:
		if engine_reverse:
			_beep_player.play()
		else:
			_beep_player.stop()

	# Cab walls take the clatter and leave the bass. Outside, only coasting dulls the sound.
	_cab_mix = move_toward(_cab_mix, 1.0 if engine_inside_cab else 0.0, dt * 4.0)
	var bus := AudioServer.get_bus_index(ENGINE_BUS)
	if bus >= 0:
		var open := OPEN_CUTOFF_HZ * pow(COAST_CUTOFF_HZ / OPEN_CUTOFF_HZ, engine_rpm_norm * (1.0 - _engine_load))
		var cab := lerpf(CAB_CUTOFF_HZ.x, CAB_CUTOFF_HZ.y, _engine_load)
		_engine_lpf.cutoff_hz = open * pow(cab / open, _cab_mix)
		_engine_shelf.gain = lerpf(1.0, CAB_BASS_GAIN, _cab_mix)
		AudioServer.set_bus_effect_enabled(bus, _engine_lpf_idx, _engine_lpf.cutoff_hz < OPEN_CUTOFF_HZ * 0.95)
		AudioServer.set_bus_effect_enabled(bus, _engine_shelf_idx, _cab_mix > 0.0)


func _update_engine_extras(dt: float) -> void:
	# Pending 500-gallon tank baffle water surge delayed naturally by ~0.12 s behind brake arrest
	if _baffle_pending_t >= 0.0:
		_baffle_pending_t -= dt
		if _baffle_pending_t <= 0.0:
			_baffle_pending_t = -1.0
			play_tank_baffle_thump(_baffle_pending_intensity)

	if not _foley_loaded:
		return
	# Cummins L9 Holset VGT Turbocharger: spools smoothly under throttle/RPM and sighs on sharp boost lift-off
	_prev_boost = _boost
	var boost_target := _engine_load * smoothstep(0.08, 0.68, engine_rpm_norm)
	_boost = lerpf(_boost, boost_target, 1.0 - exp(-dt * (1.7 if boost_target > _boost else 3.9)))
	var turbo_trim := -15.2 if engine_inside_cab else -12.0
	_drive_loop(_turbo_player, _engine_gain * pow(_boost, 1.42), turbo_trim, 0.60 + 0.82 * _boost)

	if _prev_boost > 0.46 and engine_throttle < 0.08 and _boost < _prev_boost and _engine_gain > 0.15:
		var now_ts := Time.get_ticks_msec()
		if now_ts - _last_turbo_sigh_ms > 2200:
			_last_turbo_sigh_ms = now_ts
			var sigh_db := linear_to_db(clampf(_engine_gain * _prev_boost, 0.08, 1.0)) - (13.0 if engine_inside_cab else 9.5)
			_play_foley("turbo_sigh", sigh_db, clampf(0.88 + 0.24 * _prev_boost, 0.85, 1.18))

	# Back on the throttle cancels the Jake brake; while active, pitch tracks live RPM smoothly
	if is_instance_valid(_jake_player) and _jake_player.playing:
		if engine_throttle > 0.10:
			_jake_gain = move_toward(_jake_gain, 0.0, dt * 8.0)
			if _jake_gain <= 0.0:
				_jake_player.stop()
		else:
			var target_jake_pitch := clampf(_engine_rpm / 1680.0, 0.68, 1.24)
			_jake_player.pitch_scale = lerpf(_jake_player.pitch_scale, target_jake_pitch, 1.0 - exp(-dt * 7.0))
		_jake_player.volume_db = linear_to_db(maxf(_jake_gain * _engine_gain, 0.0001)) - (4.5 if engine_inside_cab else 2.6)

	# The Bendix AD-9 air dryer purges now and then while the compressor tops up the tanks at idle
	if engine_rpm_norm < 0.06 and _engine_gain > 0.05:
		_dryer_t -= dt
		if _dryer_t <= 0.0:
			_dryer_t = randf_range(26.0, 56.0)
			play_air_dryer_sneeze()


func _drive_loop(p: AudioStreamPlayer, gain: float, trim_db: float, pitch: float) -> void:
	if p.stream == null:
		return
	p.pitch_scale = pitch
	p.volume_db = maxf(SILENT_DB, linear_to_db(maxf(gain, 0.0001)) + trim_db)
	if gain > 0.002 and not p.playing:
		p.play(randf() * p.stream.get_length() * 0.5)
	elif gain < 0.001 and p.playing:
		p.stop()


func _update_custom_siren(delta: float) -> void:
	## Plays siren_wail.wav in WAIL mode in place of the synthesized siren owned by engine9_controller.gd.
	if _siren_player == null:
		return
	if not is_instance_valid(_siren_synth):
		_siren_search_t -= delta
		if _siren_search_t > 0.0:
			return
		_siren_search_t = 1.0
		_siren_synth_player = get_tree().root.find_child("SirenAudioPlayer", true, false) as AudioStreamPlayer
		if _siren_synth_player:
			_siren_synth = _siren_synth_player.get_parent() as SirenAudioSynthesizer
		if _siren_synth == null:
			return
	# The air horn shares the synthesizer's output, so hand back to it while the horn is held
	var wail := _siren_synth.siren_mode == 1 and not _siren_synth.air_horn_active
	_siren_synth_player.stream_paused = wail
	_siren_player.volume_db = -14.0 if _siren_synth.inside_cab else -8.0
	if wail and not _siren_player.playing:
		_siren_player.play()
	elif not wail and _siren_player.playing:
		_siren_player.stop()


func _fill_ambience_stream(delta: float) -> void:
	if _amb_pb == null:
		return
	var frames := _amb_pb.get_frames_available()
	if frames <= 0:
		return
	_render_ambience_block(frames, delta)
	for i in range(frames):
		var s := _amb_scratch[i]
		_amb_pb.push_frame(Vector2(s, s))


func _render_ambience_block(frames: int, delta: float) -> void:
	var dt := clampf(delta, 0.001, 0.12)
	# Occasional distant PNW thunder rumble during Rain!
	if weather_rain > 0.6:
		_thunder_timer -= dt
		if _thunder_timer <= 0.0:
			_thunder_timer = randf_range(16.0, 32.0)
			_thunder_env = 0.85
	_thunder_env = move_toward(_thunder_env, 0.0, dt * 0.28)

	# Smoothly blend rain surface acoustics (metallic cab roof vs concrete/asphalt splatter vs park tree canopy)
	var active_surf := get_active_rain_surface()
	var target_cab := 1.0 if active_surf == "cab" else 0.0
	var target_canopy := clampf(1.0 if rain_surface_mode == "canopy" else rain_canopy_mix, 0.0, 1.0) if active_surf != "cab" else 0.0
	if active_surf == "concrete":
		target_canopy = 0.0
	var surf_k := 1.0 - exp(-dt * 7.5)
	_rain_cab_w = lerpf(_rain_cab_w, target_cab, surf_k)
	_rain_canopy_w = lerpf(_rain_canopy_w, target_canopy, surf_k)
	var conc_w := clampf(1.0 - _rain_cab_w - _rain_canopy_w, 0.0, 1.0)

	# Smooth structure fire distance attenuation & cab muffling
	var fire_near := pow(clampf(1.0 - maxf(0.0, _fire_dist_m - 3.0) / 52.0, 0.0, 1.0), 1.6)
	var fire_target := _fire_intensity_target * fire_near * (0.58 if engine_inside_cab else 1.0)
	fire_audio_level = lerpf(fire_audio_level, fire_target, 1.0 - exp(-dt * 6.0))

	if _amb_scratch.size() < frames:
		_amb_scratch.resize(frames)

	var rain_f := weather_rain
	var do_conc := rain_f > 0.005 and conc_w > 0.01
	var do_cab := rain_f > 0.005 and _rain_cab_w > 0.01
	var do_canopy := rain_f > 0.005 and _rain_canopy_w > 0.01
	var do_fire := fire_audio_level > 0.004
	var do_thunder := _thunder_env > 0.01
	var do_urban := ambient_traffic_gain > 0.01
	var do_simple_steam := do_fire and _water_gain > 0.05

	var wind_g := 0.07 + superman_speed_norm * 0.56
	var wind_cut := lerpf(0.035, 0.24, superman_speed_norm)
	var wind_keep := 1.0 - wind_cut
	var conc_gain := conc_w * rain_f
	var cab_gain := _rain_cab_w * rain_f
	var canopy_gain := _rain_canopy_w * rain_f
	var fire_gain := fire_audio_level * 0.62
	var thunder_gain := _thunder_env * 2.8
	var urban_gain := clampf(ambient_traffic_gain, 0.0, 1.0) * (0.045 if engine_inside_cab else 0.11)
	var steam_gain := fire_audio_level * _water_gain * 0.42

	# Precompute thresholds & hoist DSP state into stack locals (ultra-low CPU <= 10 ms/sec!)
	var cab_drop_thr := 1.0 - (0.0008 + 0.0055 * rain_f)
	var conc_splat_thr := 1.0 - (0.0012 + 0.0070 * rain_f)
	var canopy_drip_thr := 1.0 - (0.0005 + 0.0024 * rain_f)
	var fire_pop_thr := 1.0 - (0.0006 + 0.0050 * fire_audio_level)
	var steam_spit_thr := 1.0 - (0.0020 + 0.0080 * _water_gain)
	var knee := 0.62
	var headroom := AMB_PEAK_LIMIT - knee

	var rng_s := _rng_state
	var pb0 := _pink_b0
	var pb1 := _pink_b1
	var wlp := _wind_lp
	var ulp := _urban_lp
	var usway := _urban_sway_ph
	var shp := _steam_hp_prev
	var ssiz := _steam_sizzle_env
	var rhp := _rain_hp_prev
	var rsplat := _rain_splat_env
	var rlp_cab := _rain_lp_cab
	var rlp_can := _rain_lp_canopy
	var cp1 := _cab_ping_y1
	var cp2 := _cab_ping_y2
	var ct1 := _cab_thump_y1
	var ct2 := _cab_thump_y2
	var dr1 := _drip_y1
	var dr2 := _drip_y2
	var sway_ph := _canopy_sway_ph
	var fturb := _fire_turb_lp
	var fr1 := _fire_roar_lp1
	var fr2 := _fire_roar_lp2
	var fmid := _fire_mid_lp
	var fp1 := _fire_pop_y1
	var fp2 := _fire_pop_y2
	var fpc := _fire_pop_c
	var fpd := _fire_pop_d
	var tlp := _thunder_lp
	var buf := _amb_scratch
	var peak := 0.0

	for i in range(frames):
		rng_s = (rng_s * 1664525 + 1013904223) & 0x7FFFFFFF
		var w := float(rng_s) * 9.313225746154785e-10 - 1.0

		# Fast 2-pole pink noise filter for organic rain & Portland urban ambience
		pb0 = 0.992 * pb0 + w * 0.042
		pb1 = 0.945 * pb1 + w * 0.070
		var pink := (pb0 + pb1 + w * 0.08) * 1.28

		wlp = wlp * wind_keep + w * wind_cut
		var s := pink * 0.10 + wlp * wind_g

		if do_urban:
			# Distant Portland SE Hawthorne / I-84 urban traffic wash
			usway += 0.00009
			if usway > TAU:
				usway -= TAU
			ulp += (pink - ulp) * 0.045
			s += ulp * (0.78 + 0.22 * sin(usway)) * urban_gain

		if do_conc:
			# Crisp concrete/asphalt splatter: high-pass sheen + micro-splash impulses
			var hp := w - rhp * 0.84
			rhp = w
			if w > conc_splat_thr:
				rsplat = minf(1.0, rsplat + 0.44)
			rsplat *= 0.955
			s += (pink * 0.44 + hp * (0.14 + rsplat * 0.30)) * conc_gain

		if do_cab:
			# Metallic cab-roof patter: muffled exterior + resonant steel roof panel pings/thumps
			rlp_cab += (pink - rlp_cab) * 0.20
			if w > cab_drop_thr:
				var hit := 0.32 + 0.45 * absf(w)
				cp1 += hit
				ct1 += hit * 0.85
			var ping := 1.692 * cp1 - 0.933 * cp2
			cp2 = cp1
			cp1 = ping
			var thump := 1.909 * ct1 - 0.951 * ct2
			ct2 = ct1
			ct1 = thump
			s += (rlp_cab * 0.34 + ping * 0.22 + thump * 0.18) * cab_gain

		if do_canopy:
			# Muffled park tree canopy rush: soft leafy mid-band wind sway + occasional heavy leaf drips
			sway_ph += 0.00027
			if sway_ph > TAU:
				sway_ph -= TAU
			rlp_can += (pink - rlp_can) * 0.28
			if w > canopy_drip_thr:
				dr1 += 0.48
			var drip := 1.939 * dr1 - 0.960 * dr2
			dr2 = dr1
			dr1 = drip
			var sway := 0.82 + 0.18 * sin(sway_ph)
			s += (rlp_can * 0.48 * sway + drip * 0.15) * canopy_gain

		if do_fire:
			# Low turbulent furnace roar + stochastic wood crackle/pop pops
			fturb += (w - fturb) * 0.0033
			fr1 += (w - fr1) * 0.068
			fr2 += (fr1 - fr2) * 0.052
			fmid += (pink - fmid) * 0.18
			var draft := 0.72 + 0.65 * absf(fturb * 5.2)
			if w > fire_pop_thr:
				rng_s = (rng_s * 1664525 + 1013904223) & 0x7FFFFFFF
				var r2 := float(rng_s) * 4.656612873077393e-10
				fpc = 0.82 + 0.86 * r2
				fpd = 0.86 + 0.05 * r2
				fp1 += 0.55 + 0.45 * r2
			var pop := fpc * fp1 - fpd * fp2
			fp2 = fp1
			fp1 = pop
			s += (fr2 * 2.3 * draft + fmid * 0.24 + pop * 0.48) * fire_gain

		if do_simple_steam:
			# Superheated 1700:1 knockdown steam sizzle & droplet spit when 150 GPM stream strikes active flames
			var st_hp := w - shp * 0.91
			shp = w
			if w > steam_spit_thr:
				ssiz = minf(1.0, ssiz + 0.62)
			ssiz *= 0.925
			s += (st_hp * (0.46 + ssiz * 0.64) + pink * 0.18) * steam_gain

		if do_thunder:
			tlp = tlp * 0.978 + w * 0.022
			s += tlp * thunder_gain

		# Smooth tanh soft-clipping limiter strictly bounded < AMB_PEAK_LIMIT + NaN guard (zero harsh clipping!)
		if not is_finite(s):
			s = 0.0
		elif s > knee:
			var ex := s - knee
			s = knee + headroom * tanh(ex / headroom)
		elif s < -knee:
			var ex := -s - knee
			s = -knee - headroom * tanh(ex / headroom)
		buf[i] = s
		var al := s if s >= 0.0 else -s
		if al > peak:
			peak = al

	_rng_state = rng_s
	_pink_b0 = pb0
	_pink_b1 = pb1
	_wind_lp = wlp
	_urban_lp = ulp
	_urban_sway_ph = usway
	_steam_hp_prev = shp
	_steam_sizzle_env = ssiz
	_rain_hp_prev = rhp
	_rain_splat_env = rsplat
	_rain_lp_cab = rlp_cab
	_rain_lp_canopy = rlp_can
	_cab_ping_y1 = cp1
	_cab_ping_y2 = cp2
	_cab_thump_y1 = ct1
	_cab_thump_y2 = ct2
	_drip_y1 = dr1
	_drip_y2 = dr2
	_canopy_sway_ph = sway_ph
	_fire_turb_lp = fturb
	_fire_roar_lp1 = fr1
	_fire_roar_lp2 = fr2
	_fire_mid_lp = fmid
	_fire_pop_y1 = fp1
	_fire_pop_y2 = fp2
	_fire_pop_c = fpc
	_fire_pop_d = fpd
	_thunder_lp = tlp
	_last_amb_peak = peak


# ---------------------------------------------------------------------------
# V11 apparatus one-shots and air horn
# ---------------------------------------------------------------------------

func play_air_horn(active: bool) -> void:
	## Hold-style: true while the lanyard is pulled, false to release.
	## SirenAudioSynthesizer.air_horn_active already sounds a horn. Drive one of the two, not both.
	_horn_on = active


func play_jake_brake() -> void:
	## Engine compression brake bark. Also fires by itself when the throttle is released above 12 m/s or on downshift decel.
	_trigger_jake_brake_burst(3200, 1.0)


func _trigger_jake_brake_burst(cooldown_ms: int, pitch_boost: float) -> void:
	var now := Time.get_ticks_msec()
	if now - _last_jake_ms < cooldown_ms or not _foley_ready(true) or not is_instance_valid(_jake_player):
		return
	_last_jake_ms = now
	_jake_gain = 1.0
	_jake_player.pitch_scale = clampf((_engine_rpm / 1680.0) * pitch_boost, 0.72, 1.24)
	_jake_player.volume_db = linear_to_db(maxf(_engine_gain, 0.0001)) - (4.5 if engine_inside_cab else 2.6)
	_jake_player.play()


func play_air_dryer_sneeze() -> void:
	var vol := linear_to_db(clampf(_engine_gain, 0.05, 1.0)) - (11.0 if engine_inside_cab else 6.0)
	_play_foley("dryer", vol, randf_range(0.94, 1.06))


# ---------------------------------------------------------------------------
# V11 SCBA and smoke
# ---------------------------------------------------------------------------

func set_scba_state(on_air: bool, exertion: float, air_pct: float) -> void:
	## exertion 0 rest .. 1 sprinting or swinging a tool. air_pct may be 0..100 or a 0..1 fraction:
	## the scale is taken as 0..100 once any value above 1 has been seen.
	if not is_finite(exertion) or not is_finite(air_pct):
		return
	if air_pct > 1.0:
		_scba_air_is_percent = true
	_scba_air_pct = clampf(air_pct if _scba_air_is_percent else air_pct * 100.0, 0.0, 100.0)
	_scba_exertion_target = clampf(exertion, 0.0, 1.0)
	if on_air and not _scba_on:
		_scba_exertion = _scba_exertion_target
		_breath_phase = 0.92   # first breath follows the regulator click by about a quarter second
	_scba_on = on_air


func play_scba_click() -> void:
	_play_foley("scba_click", -7.0, randf_range(0.97, 1.03))


func play_turnout_rustle() -> void:
	_play_foley("turnout", -9.0, randf_range(0.90, 1.10))


func play_smoke_cough() -> void:
	## Safe to call every frame in smoke: coughs come 2.5 to 5 s apart.
	var now := Time.get_ticks_msec()
	if now < _next_cough_ms:
		return
	_next_cough_ms = now + randi_range(2500, 5000)
	_play_foley("cough", -6.5, randf_range(0.88, 1.10))


# ---------------------------------------------------------------------------
# V11 breaching, hydrant, pump and gas meter
# ---------------------------------------------------------------------------

func play_tool_hit(material_type: String = "wood") -> void:
	## "drywall", "wood", "glass", "metal" or "masonry". Common synonyms work; anything else sounds like wood.
	var m := material_type.to_lower()
	var clip := "hit_wood"
	if "drywall" in m or "plaster" in m or "ceiling" in m or "gypsum" in m:
		clip = "hit_drywall"
	elif "glass" in m or "window" in m:
		clip = "hit_glass"
	elif "metal" in m or "steel" in m or "car" in m or "vehicle" in m:
		clip = "hit_metal"
	elif "masonry" in m or "brick" in m or "concrete" in m or "stone" in m or "block" in m:
		clip = "hit_masonry"
	_play_foley(clip, -5.0, randf_range(0.90, 1.10))


func play_structural_collapse() -> void:
	_play_foley("collapse", -2.5, randf_range(0.92, 1.04))


func play_hydrant_wrench() -> void:
	_play_foley("hydrant", -6.0, randf_range(0.94, 1.05))


func play_coupling_click() -> void:
	_play_foley("coupling", -7.5, randf_range(0.95, 1.06))


func set_pump_and_water_audio(pump_psi: float, spraying: bool, dist_to_pump_m: float) -> void:
	## The pump fades out 40 m from the panel. The stream is at the player's nozzle, so distance does not dim it.
	if not is_finite(pump_psi) or not is_finite(dist_to_pump_m):
		return
	var p := clampf(pump_psi / 250.0, 0.0, 1.0)
	var near := pow(clampf(1.0 - dist_to_pump_m / 40.0, 0.0, 1.0), 1.5)
	_pump_target = (0.25 + 0.75 * p) * near if pump_psi > 3.0 else 0.0
	_pump_pitch_target = 0.72 + 0.68 * p
	_water_target = clampf(sqrt(p * 1.6), 0.30, 1.0) if spraying else 0.0
	if spraying:
		_water_pitch = 0.85 + 0.30 * p


func play_gas_meter_chirp(urgency: float) -> void:
	## Safe to call every frame. urgency 0..1 (LEL% / 100): chirps go from 1.3 s apart to 0.14 s, and rise in pitch.
	var now := Time.get_ticks_msec()
	if now < _next_chirp_ms or not is_finite(urgency):
		return
	var u := clampf(urgency, 0.0, 1.0)
	_next_chirp_ms = now + roundi(1000.0 * lerpf(1.3, 0.14, sqrt(u)))
	_play_foley("chirp", lerpf(-14.0, -9.0, u), lerpf(1.0, 1.28, u))


# ---------------------------------------------------------------------------
# V11 foley playback
# ---------------------------------------------------------------------------

func _play_foley(clip: String, vol_db: float, pitch: float = 1.0) -> void:
	if _foley_ready(true):
		_play_sfx(_foley.get(clip) as AudioStreamWAV, vol_db, pitch)


func _foley_ready(wait: bool) -> bool:
	## True once the worker thread has finished baking. wait = true blocks for whatever is left of it.
	if _foley_loaded:
		return true
	if _foley_task < 0 or not (wait or WorkerThreadPool.is_task_completed(_foley_task)):
		return false
	WorkerThreadPool.wait_for_task_completion(_foley_task)
	_foley_task = -1
	_foley_loaded = true
	_diesel_sub_player = _add_loop_player("Engine9_Cummins_Sub", _foley["diesel_sub"], ENGINE_BUS)
	_turbo_player = _add_loop_player("Engine9_Turbo", _foley["turbo"], ENGINE_BUS)
	_jake_player = _add_loop_player("Engine9_Jake_Brake", _foley["jake"], ENGINE_BUS)
	_horn_player = _add_loop_player("Engine9_Air_Horn", _foley["horn"], "Master")
	_vibralert_player = _add_loop_player("SCBA_Low_Air_Alarm", _foley["vibralert"], "Master")
	_breath_player = _add_loop_player("SCBA_Breathing", null, "Master")
	_pump_player = _add_loop_player("Engine9_Fire_Pump", _foley["pump"], "Master")
	_water_player = _add_loop_player("Nozzle_Stream", _foley["water"], "Master")
	return true


func _update_foley_loops(dt: float) -> void:
	if not _foley_loaded:
		return
	_update_scba(dt)

	# The reed starts flat and pulls up to pitch as air pressure builds
	_horn_gain = move_toward(_horn_gain, 1.0 if _horn_on else 0.0, dt * (14.0 if _horn_on else 9.0))
	_drive_loop(_horn_player, _horn_gain, -11.0 if engine_inside_cab else -6.0, 0.94 + 0.06 * _horn_gain)

	# The pump is a heavy impeller: it changes speed slowly. The nozzle bale opens and shuts fast.
	_pump_gain = lerpf(_pump_gain, _pump_target, 1.0 - exp(-dt * 3.0))
	_pump_pitch = lerpf(_pump_pitch, _pump_pitch_target, 1.0 - exp(-dt * 1.8))
	_drive_loop(_pump_player, _pump_gain, -11.0, _pump_pitch)
	_water_gain = lerpf(_water_gain, _water_target, 1.0 - exp(-dt * 9.0))
	_drive_loop(_water_player, _water_gain, -9.0, _water_pitch)


func _update_scba(dt: float) -> void:
	var breathing := _scba_on and _scba_air_pct > 0.0
	# Breathing rate follows effort with a few seconds of lag
	_scba_exertion = lerpf(_scba_exertion, _scba_exertion_target, 1.0 - exp(-dt * 0.7))
	scba_breaths_per_min = lerpf(14.0, 28.0, _scba_exertion) if breathing else 0.0
	if breathing:
		var before := _breath_phase
		_breath_phase = fmod(_breath_phase + dt * scba_breaths_per_min / 60.0, 1.0)
		if _breath_phase < before:
			_play_breath("scba_in", -11.0)
		elif before < 0.42 and _breath_phase >= 0.42:
			_play_breath("scba_out", -13.0)
	elif _breath_player.playing:
		_breath_player.volume_db -= dt * 120.0
		if _breath_player.volume_db < -60.0:
			_breath_player.stop()

	# NFPA 1981 EoSTI low-air Vibralert (<33% cylinder pressure): rattles hardest while air flows in
	var alarm := 0.0
	if breathing and _scba_air_pct <= 33.0:
		var sev := clampf(1.0 - _scba_air_pct / 33.0, 0.25, 1.0)
		alarm = (1.0 if _breath_phase < 0.42 else 0.38) * sev
	_vibralert_gain = move_toward(_vibralert_gain, alarm, dt * 8.0)
	_drive_loop(_vibralert_player, _vibralert_gain, -11.0, lerpf(0.96, 1.08, _vibralert_gain))


func _play_breath(clip: String, vol_db: float) -> void:
	_breath_player.stream = _foley[clip]
	_breath_player.volume_db = vol_db + 4.0 * _scba_exertion
	_breath_player.pitch_scale = lerpf(0.90, 1.14, _scba_exertion) * randf_range(0.97, 1.03)
	_breath_player.play()


# ---------------------------------------------------------------------------
# V11 foley synthesis. Runs on a worker thread: no nodes, no shared state except _foley.
# ---------------------------------------------------------------------------

func _bake_foley_bank() -> void:
	_foley = {
		"diesel_sub": _bake_diesel_sub(), "turbo": _bake_turbo(), "turbo_sigh": _bake_turbo_sigh(),
		"jake": _bake_jake(), "dryer": _bake_dryer(),
		"horn": _bake_horn(), "scba_in": _bake_scba_in(), "scba_out": _bake_scba_out(), "vibralert": _bake_vibralert(),
		"scba_click": _bake_scba_click(), "turnout": _bake_turnout(), "cough": _bake_cough(),
		"hit_drywall": _bake_hit_drywall(), "hit_wood": _bake_hit_wood(), "hit_glass": _bake_hit_glass(),
		"hit_metal": _bake_hit_metal(), "hit_masonry": _bake_hit_masonry(), "collapse": _bake_collapse(),
		"hydrant": _bake_hydrant(), "coupling": _bake_coupling(), "pump": _bake_pump(),
		"water": _bake_water(), "chirp": _bake_chirp(),
	}


func _bake_diesel_sub() -> AudioStreamWAV:
	## Cummins L9 450 HP 8.9 L inline-6 turbo-diesel firing layer at exact IDLE_LOOP_RPM (680 RPM = 34.0 Hz firing).
	## Exact 3.0 s loop = 34 crank revolutions = 102 inline-6 firing pulses -> 100% seamless loop!
	var f := Foley.new(3.3, 22)
	# High-pressure common-rail piezo injector clatter & exhaust rustle gated strictly to 34 Hz firing rate
	f.noise(0.0, 3.3, 0.0, 0.0, 1050.0, 3100.0, 0.19)
	f.noise(0.0, 3.3, 0.0, 0.0, 220.0, 680.0, 0.18)
	f.fold(3.0)
	f.am(34.0, 0.62)
	# Multi-harmonic Cummins L9 inline-6 block & exhaust stack rumble (whole cycles over 3.0 s)
	var harmonics := [
		[17.0, 0.15, 0.3],        # half-order diesel lope (51 cycles / 3 s)
		[68.0 / 3.0, 0.19, 0.9],  # 2x crank sub-harmonic (68 cycles / 3 s)
		[34.0, 1.00, 0.0],        # primary 6-cyl firing fundamental (34 Hz @ 680 RPM -> 107.5 Hz @ 2150 RPM)
		[68.0, 0.76, 0.65],       # 2nd firing harmonic (deep iron cylinder block warmth)
		[102.0, 0.52, 1.35],      # 3rd firing harmonic (4-inch exhaust stack resonance)
		[136.0, 0.32, 2.05],      # 4th firing harmonic (punchy Cummins L9 midrange bark)
		[170.0, 0.19, 0.50],      # 5th firing harmonic
		[204.0, 0.10, 1.15],      # 6th firing harmonic
	]
	for h: Array in harmonics:
		f.tone(h[0], h[1], h[2])
	f.drive(1.42)
	return f.to_wav(0.82, true)


func _bake_turbo() -> AudioStreamWAV:
	## Cummins L9 Holset VGT turbocharger spool whine: smooth compressor rush + crisp multi-blade impeller whistle.
	var f := Foley.new(1.7, 1)
	f.noise(0.0, 1.7, 0.0, 0.0, 1850.0, 7400.0, 0.90)
	f.fold(1.5)
	# Organic impeller chorus (exact whole cycles over 1.5 s) + 2nd harmonic turbine whistle
	for d: float in [-2.0, 0.0, 2.0]:
		f.tone(2520.0 + d, 0.145, absf(d) * 0.6)
	f.tone(5040.0, 0.052, 1.2)
	return f.to_wav(0.72, true)


func _bake_turbo_sigh() -> AudioStreamWAV:
	## Holset VGT variable-vane bypass sigh / soft charge-air flutter when lifting off hard under boost.
	var f := Foley.new(0.58, 23)
	f.noise(0.0, 0.54, 0.014, 0.14, 1400.0, 5600.0, 1.15)
	f.noise(0.0, 0.42, 0.020, 0.11, 520.0, 1650.0, 0.55)
	f.am(19.0, 0.34)
	f.drive(1.08)
	return f.to_wav(0.72)


func _bake_jake() -> AudioStreamWAV:
	## Cummins L9 Jacobs C-Brake compression-release retarder chatter:
	## staccato 6-cylinder (1-5-3-6-2-4) exhaust valve barks slowing organically under downshift deceleration!
	var f := Foley.new(1.85, 2)
	var t := 0.0
	var k := 0
	while t < 1.66:
		var u := t / 1.66
		var bank_w := [1.0, 0.78, 0.95, 1.04, 0.82, 0.92][k % 6] as float
		var a := (1.0 - 0.38 * u) * minf(1.0, 0.48 + t * 12.0) * bank_w
		# Exhaust stack compression-release bark + crisp metallic valve-bridge transient
		f.modes(t, [
			[92.0, 1.10, 0.0095],
			[184.0, 0.96, 0.0072],
			[375.0, 0.78, 0.0048],
			[790.0, 0.58, 0.0032],
			[1580.0, 0.40, 0.0020],
			[2640.0, 0.22, 0.0014],
		], a)
		f.noise(t, 0.012, 0.00035, 0.0024, 340.0, 4800.0, 0.82 * a)
		t += f.rng.randf_range(0.96, 1.04) / lerpf(92.0, 50.0, u)
		k += 1
	f.drive(1.95)
	return f.to_wav(0.86)


func _bake_dryer() -> AudioStreamWAV:
	## Bendix AD-9 air-dryer governor cut-out purge sneeze ("POP-PSSSHHH!").
	var f := Foley.new(0.78, 3)
	f.modes(0.0, [[132.0, 0.92, 0.016], [880.0, 0.42, 0.005], [2240.0, 0.28, 0.0035]])
	f.noise(0.0, 0.52, 0.003, 0.095, 1300.0, 9600.0, 1.85)
	f.noise(0.32, 0.38, 0.006, 0.055, 1950.0, 9600.0, 0.65)
	f.drive(1.12)
	return f.to_wav(0.82)


func _bake_horn() -> AudioStreamWAV:
	## Dual Hadley / Grover Stuttertone cast-brass trumpets (major third): spun-brass bell formant + pneumatic reed flutter.
	var f := Foley.new(1.0, 4)
	for hz: float in [SirenAudioSynthesizer.HORN_LOW_HZ, SirenAudioSynthesizer.HORN_HIGH_HZ]:
		for h in range(1, 16):
			var fh := hz * float(h)
			var bell_gain := 1.0 / (1.0 + pow((fh - 840.0) / 660.0, 2.0))
			var fund_boost := 0.58 if h <= 2 else 0.36 / float(h)
			f.tone(fh, (fund_boost + bell_gain) * (1.0 if h < 10 else 0.50), float(h * h) * 0.65)
	f.am(21.0, 0.085)   # signature Grover Stuttertone cast-reed chatter shimmer
	f.drive(1.24)
	return f.to_wav(0.86, true)


func _bake_scba_in() -> AudioStreamWAV:
	## Scott EZ-Flo+ positive-pressure demand-valve inhale: crisp diaphragm click + AV-3000 mask resonance + orifice jet.
	var f := Foley.new(0.86, 5)
	f.modes(0.0, [[440.0, 0.55, 0.008], [1420.0, 0.52, 0.005], [2750.0, 0.42, 0.0035]], 0.62)
	f.noise(0.01, 0.80, 0.05, 0.0, 380.0, 1750.0, 1.05)                   # hollow AV-3000 mask-cup resonance
	f.noise(0.02, 0.78, 0.14, 0.0, 1950.0, 6200.0, 0.62)                  # pressurized demand-valve orifice hiss
	f.modes(0.81, [[680.0, 0.36, 0.006], [1650.0, 0.38, 0.004]], 0.38)    # silicone diaphragm seat click
	return f.to_wav(0.78)


func _bake_scba_out() -> AudioStreamWAV:
	## Warm muffled AV-3000 exhale with rubber mushroom-valve flutter.
	var f := Foley.new(1.06, 6)
	f.noise(0.0, 1.06, 0.04, 0.42, 160.0, 780.0, 1.48)
	f.noise(0.0, 0.84, 0.03, 0.28, 720.0, 2400.0, 0.32)
	f.am(28.0, 0.46)                                                       # silicone exhalation flapper flutter
	f.modes(0.0, [[215.0, 0.48, 0.016], [430.0, 0.42, 0.012]], 0.54)
	return f.to_wav(0.76)


func _bake_vibralert() -> AudioStreamWAV:
	## Scott Vibralert EoSTI (<33% PSI): facepiece-mounted pneumatic hammer piston rattle + metallic bell ring.
	var f := Foley.new(1.12, 7)
	for k in range(31):
		var at := float(k) / 28.0
		if at < 1.09:
			f.modes(at, [[295.0, 1.05, 0.009], [590.0, 0.68, 0.008], [1680.0, 0.52, 0.005], [2520.0, 0.36, 0.004]],
				f.rng.randf_range(0.85, 1.0))
			f.noise(at, 0.014, 0.001, 0.005, 2200.0, 6800.0, 0.24)
	f.fold(1.0)
	return f.to_wav(0.82, true)


func _bake_scba_click() -> AudioStreamWAV:
	var f := Foley.new(0.55, 8)
	f.modes(0.0, [[1500.0, 0.6, 0.005], [3100.0, 0.5, 0.004], [420.0, 0.4, 0.008]], 0.7)
	f.noise(0.03, 0.08, 0.02, 0.0, 1500.0, 5000.0, 0.15)                  # quarter turn
	f.modes(0.12, [[1900.0, 0.8, 0.007], [3900.0, 0.6, 0.006], [560.0, 0.6, 0.010]])
	f.noise(0.15, 0.38, 0.01, 0.10, 2500.0, 9500.0, 0.7)                  # seal hiss
	return f.to_wav(0.8)


func _bake_turnout() -> AudioStreamWAV:
	var f := Foley.new(1.25, 9)
	for hit: Array in [[0.0, 0.8], [0.17, 1.0], [0.38, 0.7], [1.0, 0.6]]:
		f.noise(hit[0], 0.24, 0.05, 0.07, 300.0, 3200.0, hit[1])
	for k in range(26):                                                    # zipper teeth
		f.modes(0.40 + 0.20 * pow(float(k) / 26.0, 0.8), [[3400.0, 0.3, 0.002], [5200.0, 0.2, 0.0015]], 0.6)
	f.grains(0.68, 0.30, 900.0, 1500.0, 1200.0, 5500.0, 0.0012, 0.35, 0.55)   # velcro
	return f.to_wav(0.75)


func _bake_cough() -> AudioStreamWAV:
	var f := Foley.new(0.85, 10)
	for c: Array in [[0.0, 1.0, 150.0], [0.36, 0.75, 128.0]]:
		var at: float = c[0]
		var amp: float = c[1]
		f.noise(at, 0.30, 0.004, 0.045, 350.0, 2800.0, 1.5 * amp)
		f.noise(at + 0.05, 0.28, 0.03, 0.08, 700.0, 4500.0, 0.35 * amp)
		var t := 0.012
		while t < 0.19:                                                    # throat pulses through mouth resonances
			var v := amp * exp(-t / 0.07) * f.rng.randf_range(0.7, 1.0)
			f.modes(at + t, [[560.0, 0.8, 0.010], [1180.0, 0.5, 0.007], [2450.0, 0.25, 0.004]], v)
			t += f.rng.randf_range(0.93, 1.07) / lerpf(c[2], 88.0, t / 0.19)
	f.drive(1.2)
	return f.to_wav(0.8)


func _bake_hit_drywall() -> AudioStreamWAV:
	var f := Foley.new(0.75, 11)
	f.modes(0.0, [[95.0, 1.0, 0.030], [170.0, 0.6, 0.025]])
	f.noise(0.0, 0.25, 0.001, 0.045, 150.0, 2200.0, 1.6)
	f.noise(0.01, 0.30, 0.01, 0.06, 1500.0, 6500.0, 0.35)                 # paper face tearing
	f.grains(0.05, 0.62, 170.0, 20.0, 600.0, 3000.0, 0.004, 0.22, 0.05)   # crumbs
	return f.to_wav(0.85)


func _bake_hit_wood() -> AudioStreamWAV:
	var f := Foley.new(0.60, 12)
	f.modes(0.0, [[180.0, 1.0, 0.035], [410.0, 0.7, 0.028], [760.0, 0.5, 0.020], [1320.0, 0.3, 0.012]])
	f.noise(0.0, 0.08, 0.0005, 0.010, 400.0, 6000.0, 1.6)
	f.grains(0.025, 0.28, 75.0, 20.0, 1200.0, 5000.0, 0.003, 0.50, 0.12)  # splinters
	return f.to_wav(0.88)


func _bake_hit_glass() -> AudioStreamWAV:
	var f := Foley.new(1.45, 13)
	f.modes(0.0, [[240.0, 0.4, 0.020], [1900.0, 0.5, 0.012]])
	f.noise(0.0, 0.15, 0.0005, 0.020, 2800.0, 13000.0, 1.8)
	f.grains(0.0, 0.30, 320.0, 160.0, 2400.0, 9500.0, 0.022, 0.30, 0.20)  # pane bursts
	f.grains(0.30, 0.95, 110.0, 14.0, 2800.0, 10000.0, 0.035, 0.22, 0.05) # shards land
	return f.to_wav(0.85)


func _bake_hit_metal() -> AudioStreamWAV:
	var f := Foley.new(1.1, 14)
	f.modes(0.0, [[88.0, 0.9, 0.040], [310.0, 0.7, 0.09], [523.0, 0.6, 0.15], [887.0, 0.6, 0.18],
		[1390.0, 0.5, 0.14], [2210.0, 0.4, 0.10], [3480.0, 0.3, 0.06]])
	f.noise(0.0, 0.08, 0.0005, 0.008, 800.0, 9000.0, 1.8)
	f.grains(0.02, 0.20, 60.0, 20.0, 900.0, 3500.0, 0.010, 0.25, 0.08)    # sheet metal buckles
	return f.to_wav(0.88)


func _bake_hit_masonry() -> AudioStreamWAV:
	var f := Foley.new(0.85, 15)
	f.modes(0.0, [[130.0, 0.8, 0.020], [1150.0, 0.5, 0.008], [2300.0, 0.4, 0.006]])
	f.noise(0.0, 0.15, 0.0005, 0.016, 500.0, 7000.0, 1.8)
	f.grains(0.04, 0.72, 130.0, 14.0, 300.0, 2200.0, 0.006, 0.40, 0.08)   # chips and mortar
	return f.to_wav(0.88)


func _bake_collapse() -> AudioStreamWAV:
	var f := Foley.new(3.1, 16)
	for c: Array in [[0.0, 0.8], [0.14, 0.5], [0.33, 0.9], [0.50, 1.0]]:   # timbers let go
		f.modes(c[0], [[150.0, 0.9, 0.045], [360.0, 0.7, 0.030], [820.0, 0.5, 0.018]], c[1])
		f.noise(c[0], 0.10, 0.0005, 0.014, 500.0, 6000.0, 1.5 * (c[1] as float))
	f.modes(0.56, [[38.0, 1.0, 0.35], [61.0, 0.9, 0.25], [92.0, 0.6, 0.15]], 1.3)
	f.noise(0.50, 2.5, 0.12, 0.55, 70.0, 900.0, 2.6)
	f.noise(0.60, 2.4, 0.30, 0.70, 1200.0, 6000.0, 0.45)                  # dust and plaster
	f.grains(0.50, 2.35, 240.0, 9.0, 220.0, 2600.0, 0.008, 0.45, 0.10)
	f.drive(0.9)
	return f.to_wav(0.9)


func _bake_hydrant() -> AudioStreamWAV:
	var f := Foley.new(1.25, 17)
	var iron := [[140.0, 0.9, 0.030], [690.0, 0.7, 0.13], [1130.0, 0.6, 0.18], [1840.0, 0.5, 0.13], [2950.0, 0.35, 0.08], [4300.0, 0.2, 0.05]]
	f.modes(0.0, iron)
	f.noise(0.0, 0.05, 0.0005, 0.006, 1000.0, 9000.0, 1.2)
	f.modes(0.13, iron, 0.35)
	var t := 0.34
	while t < 1.08:                                                        # dry stem threads stick and slip
		var env := sin(PI * (t - 0.34) / 0.74)
		f.modes(t, [[410.0, 0.5, 0.010], [980.0, 0.4, 0.008], [1720.0, 0.2, 0.006]], 0.55 * env)
		t += f.rng.randf_range(0.85, 1.15) / lerpf(44.0, 78.0, (t - 0.34) / 0.74)
	return f.to_wav(0.88)


func _bake_coupling() -> AudioStreamWAV:
	var f := Foley.new(0.40, 18)
	f.modes(0.0, [[2650.0, 0.6, 0.040], [4120.0, 0.5, 0.045], [6100.0, 0.3, 0.030]], 0.5)
	f.noise(0.02, 0.09, 0.02, 0.0, 1800.0, 6000.0, 0.20)
	f.modes(0.12, [[520.0, 0.8, 0.015], [2380.0, 0.7, 0.050], [3870.0, 0.5, 0.055], [5750.0, 0.3, 0.035]])
	f.noise(0.12, 0.03, 0.0005, 0.003, 1500.0, 9000.0, 0.8)
	return f.to_wav(0.85)


func _bake_pump() -> AudioStreamWAV:
	var f := Foley.new(2.3, 19)
	f.noise(0.0, 2.3, 0.0, 0.0, 120.0, 900.0, 0.9)                        # water churning in the volute
	f.fold(2.0)
	for p: Array in [[58.0, 0.35], [116.0, 0.60], [232.0, 0.38], [348.0, 0.26], [351.0, 0.10], [696.0, 0.16], [1392.0, 0.07]]:
		f.tone(p[0], p[1], (p[0] as float) * 0.37)
	f.am(2.0, 0.06)
	return f.to_wav(0.7, true)


func _bake_water() -> AudioStreamWAV:
	## High-pressure 150 GPM 1.75" attack hose nozzle stream:
	## razor-crisp brass orifice atomization hiss + dense water column body + pressurized hoseline thrum.
	var f := Foley.new(2.8, 20)
	f.noise(0.0, 2.8, 0.0, 0.0, 2400.0, 11800.0, 1.38)                    # crisp 150 GPM orifice jet hiss
	f.noise(0.0, 2.8, 0.0, 0.0, 310.0, 2600.0, 1.18)                      # dense turbulent water column core
	f.noise(0.0, 2.8, 0.0, 0.0, 68.0, 380.0, 1.08)                        # pressurized 1.75" hoseline hydraulic thrum
	f.grains(0.0, 2.75, 210.0, 210.0, 1550.0, 7400.0, 0.0017, 0.38, 0.38) # atomized droplet spray sheen
	f.fold(2.5)
	f.am(2.0, 0.055)
	f.am(7.2, 0.065)
	f.drive(1.08)
	return f.to_wav(0.80, true)


func _bake_chirp() -> AudioStreamWAV:
	var f := Foley.new(0.10, 21)
	f.tone(2900.0, 0.8)
	f.tone(5800.0, 0.12)
	f.tone(8700.0, 0.18)
	return f.to_wav(0.7)


class Foley extends RefCounted:
	## Small offline synthesizer: everything adds into one mono buffer.
	const SR := 32000
	var b := PackedFloat32Array()
	var rng := RandomNumberGenerator.new()

	func _init(dur: float, noise_seed: int) -> void:
		b.resize(roundi(dur * SR))
		rng.seed = 90911 + noise_seed * 7919

	func modes(at: float, list: Array, amp: float = 1.0) -> void:
		## Struck resonances, each [Hz, level, decay seconds]
		var i0 := roundi(at * SR)
		for m: Array in list:
			var w: float = TAU * (m[0] as float) / SR
			var r := exp(-1.0 / ((m[2] as float) * SR))
			var c := 2.0 * r * cos(w)
			var d := r * r
			var y2 := 0.0
			var y1 := r * sin(w) * (m[1] as float) * amp
			for i in range(i0, mini(b.size(), i0 + int((m[2] as float) * SR * 7.0))):
				b[i] += y2
				var y := c * y1 - d * y2
				y2 = y1
				y1 = y

	func tone(hz: float, amp: float, phase: float = 0.0) -> void:
		var w := TAU * hz / SR
		for i in range(b.size()):
			b[i] += amp * sin(w * i + phase)

	func noise(at: float, dur: float, attack: float, decay: float, lo_hz: float, hi_hz: float, amp: float) -> void:
		## Band-limited noise. decay 0 holds the level; both kinds fade over the last 20 ms or quarter.
		var i0 := roundi(at * SR)
		var n := mini(roundi(dur * SR), b.size() - i0)
		var k_hi := 1.0 - exp(-TAU * hi_hz / SR)
		var k_lo := 1.0 - exp(-TAU * lo_hz / SR)
		var fall := exp(-1.0 / (decay * SR)) if decay > 0.0 else 1.0
		var rise := 1.0 / maxf(1.0, attack * SR)
		var tail := minf(0.02 * SR, n * 0.25) if attack > 0.0 else 0.0
		var env := amp
		var h1 := 0.0
		var h2 := 0.0
		var l1 := 0.0
		var l2 := 0.0
		for i in range(n):
			h1 += (rng.randf_range(-1.0, 1.0) - h1) * k_hi
			h2 += (h1 - h2) * k_hi
			l1 += (h2 - l1) * k_lo
			var band := h2 - l1
			l2 += (band - l2) * k_lo
			var g := env * minf(1.0, i * rise)
			if n - i < tail:
				g *= (n - i) / tail
			b[i0 + i] += (band - l2) * g
			env *= fall

	func grains(at: float, dur: float, rate0: float, rate1: float, hz0: float, hz1: float, decay: float, amp0: float, amp1: float) -> void:
		## Random debris: knocks per second, pitch range, and level from start to end
		var t := 0.0
		while t < dur:
			var u := t / dur
			var hz := hz0 * pow(hz1 / hz0, rng.randf())
			modes(at + t, [[hz, 1.0, decay * rng.randf_range(0.6, 1.4)]], lerpf(amp0, amp1, u) * rng.randf_range(0.3, 1.0))
			t += -log(maxf(rng.randf(), 0.0001)) / lerpf(rate0, rate1, u)

	func am(hz: float, depth: float) -> void:
		for i in range(b.size()):
			b[i] *= 1.0 - depth * (0.5 - 0.5 * cos(TAU * hz * i / SR))

	func drive(g: float) -> void:
		for i in range(b.size()):
			b[i] = tanh(b[i] * g)

	func fold(loop_s: float) -> void:
		## Crossfade everything past loop_s into the start, which makes noise loop seamlessly
		var n := roundi(loop_s * SR)
		var x := b.size() - n
		for i in range(x):
			var a := (i + 0.5) / x * PI * 0.5
			b[i] = b[i] * sin(a) + b[n + i] * cos(a)
		b.resize(n)

	func to_wav(peak: float, looped: bool = false) -> AudioStreamWAV:
		var n := b.size()
		var mean := 0.0
		for i in range(n):
			var raw := b[i]
			if not is_finite(raw):
				b[i] = 0.0
			else:
				mean += raw
		if n > 0:
			mean /= float(n)
		var top := 0.000001
		for v in b:
			top = maxf(top, absf(v - mean))
		var safe_peak := clampf(peak if is_finite(peak) else 0.85, 0.0, 0.94)
		var norm_g := safe_peak / top
		var fade_in := 0 if looped else mini(16, n / 8)
		var fade_out := 0 if looped else mini(64, n / 6)
		var bytes := PackedByteArray()
		bytes.resize(n * 2)
		for i in range(n):
			var s := (b[i] - mean) * norm_g
			if fade_in > 0 and i < fade_in:
				s *= float(i) / float(fade_in)
			if fade_out > 0 and n - 1 - i < fade_out:
				s *= float(n - 1 - i) / float(fade_out)
			# Smooth tanh safety ceiling guarantees zero harsh digital clipping & zero NaNs
			var safe := 0.94 * tanh(s / 0.94) if is_finite(s) else 0.0
			bytes.encode_s16(i * 2, clampi(roundi(safe * 32760.0), -31122, 31122))
		var wav := AudioStreamWAV.new()
		wav.format = AudioStreamWAV.FORMAT_16_BITS
		wav.mix_rate = SR
		if looped and n > LOOP_GUARD:
			bytes.append_array(bytes.slice(0, LOOP_GUARD * 2))
		wav.data = bytes
		if looped:
			wav.loop_mode = AudioStreamWAV.LOOP_FORWARD
			wav.loop_end = n
		return wav
