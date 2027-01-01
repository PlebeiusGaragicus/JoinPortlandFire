class_name SimAudioManager
extends Node
## SPATIAL SOUND ENGINE: real recorded diesel for Engine 9, everything else synthesized.
##   1. Engine 9: two looping microphone recordings (idle + under load), pitched and crossfaded by a
##      6-speed Allison drivetrain model, muffled through "EngineBus" in the cab. Reverse beeper, air brakes.
##      Recordings dropped into res://audio/custom/ replace the built-in ones (see the README.txt there).
##   2. Dynamic PNW Rain Patter + Rolling Thunder + Urban Portland Ambience + Superman Flight Wind Rush!
##   3. Crisp Pre-Baked WAV One-Shots: Material Footsteps, Jump/Land Thud, Bay 1 Overhead Door Motor,
##      Authentic Motorola Quick-Call II BOEC Station 9 Firehouse Dispatch Alert Tones, Collision Thud & Superman Takeoff!

const SR_STREAM: float = 22050.0
const SR_SFX: int = 22050

# Engine 9 drivetrain: 12.8 L inline-6 four-stroke diesel + Allison 6-speed automatic
const RPM_IDLE: float = 680.0
const RPM_MAX: float = 2150.0
const RPM_AFTER_SHIFT: float = 1300.0
const GEAR_MPS: Array[float] = [0.0, 5.0, 9.5, 14.5, 20.0, 25.0]
const TOP_GEAR_MPS: float = 30.0
const SHIFT_TIME: float = 0.34

# Recorded engine loops, built by scripts/prepare_real_diesel_audio.py. A custom file wins if present.
const IDLE_CUSTOM := "res://audio/custom/engine9_idle.wav"
const IDLE_BUILTIN := "res://audio/engine9_diesel_idle.wav"
const LOAD_CUSTOM := "res://audio/custom/engine9_load.wav"
const LOAD_BUILTIN := "res://audio/engine9_diesel_load.wav"
const SIREN_CUSTOM := "res://audio/custom/siren_wail.wav"
# Playback pitch at RPM_IDLE (x) and RPM_MAX (y)
const IDLE_PITCH := Vector2(0.88, 1.38)
const LOAD_PITCH := Vector2(0.78, 1.55)
# Loudness of the built-in loops; custom recordings are trimmed to match
const IDLE_RMS_DB: float = -18.0
const LOAD_RMS_DB: float = -15.0
const ENGINE_BUS := "EngineBus"
const CAB_CUTOFF_HZ: float = 950.0
const OPEN_CUTOFF_HZ: float = 20000.0
const SILENT_DB: float = -80.0

var _idle_player: AudioStreamPlayer
var _load_player: AudioStreamPlayer
var _beep_player: AudioStreamPlayer
var _idle_trim_db: float = 0.0
var _load_trim_db: float = 0.0
var _engine_lpf: AudioEffectLowPassFilter
var _engine_lpf_idx: int = 0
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

# Live state fed every frame by main.gd
var engine_rpm_norm: float = 0.0        # 0.0 idle .. 1.0 full throttle
var engine_throttle: float = 0.0
var engine_reverse: bool = false
var engine_audible_gain: float = 0.45   # louder near/inside Engine 9
var engine_inside_cab: bool = false

var weather_rain: float = 0.0           # 0.0 clear .. 1.0 heavy PNW rain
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

# Synthesis internal filter states
var _rng_state: int = 170697214
var _pink_b0: float = 0.0
var _pink_b1: float = 0.0
var _pink_b2: float = 0.0
var _wind_lp: float = 0.0
var _thunder_timer: float = 14.0
var _thunder_env: float = 0.0
var _thunder_lp: float = 0.0
var _was_moving_fast: bool = false
var _last_brake_ms: int = 0


func _ready() -> void:
	name = "SimAudioManager"
	_bake_all_sfx_wavs()
	_setup_players()


func _randf_fast() -> float:
	_rng_state = int((_rng_state * 1664525 + 1013904223) & 0x7FFFFFFF)
	return (float(_rng_state) / 1073741824.0) - 1.0


func _setup_players() -> void:
	_setup_engine_players()

	_amb_player = AudioStreamPlayer.new()
	_amb_player.name = "Weather_Wind_Ambience_Channel"
	_amb_player.volume_db = -11.0
	var g2 := AudioStreamGenerator.new()
	g2.mix_rate = SR_STREAM
	g2.buffer_length = 0.12
	_amb_player.stream = g2
	add_child(_amb_player)
	_amb_player.play()
	_amb_pb = _amb_player.get_stream_playback() as AudioStreamGeneratorPlayback

	for i in range(6):
		var sp := AudioStreamPlayer.new()
		sp.name = "SFX_Pool_%d" % i
		add_child(sp)
		_sfx_players.append(sp)


func _setup_engine_players() -> void:
	# The bus is created here because the project has no bus layout file. Reuse it after a scene reload.
	var bus := AudioServer.get_bus_index(ENGINE_BUS)
	if bus < 0:
		bus = AudioServer.bus_count
		AudioServer.add_bus(bus)
		AudioServer.set_bus_name(bus, ENGINE_BUS)
		AudioServer.set_bus_send(bus, "Master")
	for i in range(AudioServer.get_bus_effect_count(bus)):
		if AudioServer.get_bus_effect(bus, i) is AudioEffectLowPassFilter:
			_engine_lpf = AudioServer.get_bus_effect(bus, i)
			_engine_lpf_idx = i
	if _engine_lpf == null:
		_engine_lpf = AudioEffectLowPassFilter.new()
		_engine_lpf_idx = AudioServer.get_bus_effect_count(bus)
		AudioServer.add_bus_effect(bus, _engine_lpf)
	_engine_lpf.resonance = 0.5
	_engine_lpf.db = AudioEffectFilter.FILTER_12DB

	var idle := _load_engine_loop(IDLE_CUSTOM, IDLE_BUILTIN)
	var under_load := _load_engine_loop(LOAD_CUSTOM, LOAD_BUILTIN)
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
		_make_loop(wav, 0.35)   # a raw recording has no loop point, so crossfade its end into its start
		return wav
	wav = _load_wav(builtin_path)
	if wav:
		_make_loop(wav, 0.0)    # already seamless
		return wav
	push_warning("Engine 9 sound missing: %s. Run scripts/prepare_real_diesel_audio.py." % builtin_path)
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
			wav.loop_begin = xf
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
	var bytes := PackedByteArray()
	bytes.resize(samples.size() * 2)
	for i in range(samples.size()):
		var v := int(clampf(samples[i], -1.0, 1.0) * 32760.0)
		bytes[i * 2] = v & 0xFF
		bytes[i * 2 + 1] = (v >> 8) & 0xFF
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

	# 4. Air-Brake Exhaust "PSSSHHH!" (450ms: valve pop -> full-pressure jet -> bleed-down)
	var n_ab := int(SR_SFX * 0.45)
	var s_ab := PackedFloat32Array(); s_ab.resize(n_ab)
	var hp_prev := 0.0
	lp = 0.0
	for i in range(n_ab):
		var t := float(i) / float(SR_SFX)
		var env := minf(1.0, t / 0.004) * (1.0 if t < 0.09 else exp(-(t - 0.09) * 9.0)) * minf(1.0, (0.45 - t) / 0.05)
		var n := rng.randf_range(-1.0, 1.0)
		var hp := n - hp_prev * 0.86
		hp_prev = n
		# The jet dulls as reservoir pressure drops
		var a := lerpf(0.85, 0.35, t / 0.45)
		lp += (hp - lp) * a
		var pop := sin(TAU * 105.0 * t) * exp(-t * 60.0) * 0.45
		s_ab[i] = lp * env * 0.50 + pop
	_wav_airbrake = _make_wav(s_ab)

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
	_play_sfx(_wav_airbrake, -10.0 if engine_inside_cab else -6.5, randf_range(0.95, 1.05))

func play_airbrake() -> void:
	play_air_brake_release()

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


func update_state(e9_speed_mps: float, e9_throttle: float, e9_driven: bool, e9_1p: bool,
				  dist_to_e9: float, rain_f: float, fly_speed_mps: float, is_flying: bool) -> void:
	var abs_spd := absf(e9_speed_mps)
	engine_reverse = e9_driven and e9_speed_mps < -0.35
	engine_inside_cab = e9_driven and e9_1p
	_update_drivetrain(e9_speed_mps, e9_throttle, minf(get_process_delta_time(), 0.1))

	# Air-brake exhaust when Engine 9 comes to a stop
	if abs_spd > 3.5:
		_was_moving_fast = true
	elif _was_moving_fast and abs_spd < 0.35:
		_was_moving_fast = false
		if e9_driven:
			play_air_brake_release()

	if e9_driven:
		engine_audible_gain = 0.66 if e9_1p else 0.85
	else:
		# Spatial distance falloff from Engine 9 idle diesel!
		engine_audible_gain = clampf(1.0 - dist_to_e9 / 34.0, 0.0, 1.0) * 0.55

	weather_rain = clampf(rain_f, 0.0, 1.0)
	superman_speed_norm = clampf(fly_speed_mps / 75.0, 0.0, 1.0) if is_flying else 0.0


func _update_drivetrain(speed: float, throttle: float, dt: float) -> void:
	var spd := absf(speed)
	# Pedal against the direction of travel is the service brake, not engine load
	var braking := (speed > 0.5 and throttle < 0.0) or (speed < -0.5 and throttle > 0.0)
	engine_throttle = 0.0 if braking else clampf(absf(throttle), 0.0, 1.0)
	_shift_t = maxf(0.0, _shift_t - dt)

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
		var lo := GEAR_MPS[_gear]
		var hi := GEAR_MPS[_gear + 1] if _gear < GEAR_MPS.size() - 1 else TOP_GEAR_MPS
		var frac := (spd - lo) / (hi - lo)
		target = lerpf(RPM_IDLE if _gear == 0 else RPM_AFTER_SHIFT, RPM_MAX, frac)
		# Torque-converter slip: revs surge ahead of road speed under load, low in the gear
		if _shift_t <= 0.0:
			target += engine_throttle * 380.0 * clampf(1.0 - frac, 0.0, 1.0)
	target = clampf(target, RPM_IDLE, RPM_MAX)

	var shifting := _shift_t > 0.0
	_engine_rpm = lerpf(_engine_rpm, target, 1.0 - exp(-dt * (13.0 if shifting else 6.0)))
	engine_rpm_norm = clampf((_engine_rpm - RPM_IDLE) / (RPM_MAX - RPM_IDLE), 0.0, 1.0)
	# Fuel is cut briefly during each upshift, then torque comes back in
	var load_target := engine_throttle * (0.18 if shifting else 1.0)
	_engine_load = lerpf(_engine_load, load_target, 1.0 - exp(-dt * (18.0 if shifting else 7.0)))


func _process(delta: float) -> void:
	_update_engine_audio(delta)
	_update_custom_siren(delta)
	_fill_ambience_stream(delta)


func _update_engine_audio(delta: float) -> void:
	var dt := minf(delta, 0.1)
	_engine_gain = lerpf(_engine_gain, engine_audible_gain, 1.0 - exp(-dt * 8.0))
	# The load recording takes over with throttle first, and with revs even when coasting
	var want := smoothstep(0.06, 0.95, 0.70 * _engine_load + 0.45 * engine_rpm_norm)
	_load_blend = lerpf(_load_blend, want, 1.0 - exp(-dt * 9.0))

	# A governed idle hunts slightly; it steadies as the revs climb
	_wander_t = fmod(_wander_t + dt, 1000.0)
	var wander := (1.6 + sin(_wander_t * 1.9) + 0.6 * sin(_wander_t * 4.3)) * 0.004 * (1.0 - engine_rpm_norm)
	var idle_pitch := minf(lerpf(IDLE_PITCH.x, IDLE_PITCH.y, engine_rpm_norm) + wander, IDLE_PITCH.y)
	var load_pitch := lerpf(LOAD_PITCH.x, LOAD_PITCH.y, engine_rpm_norm)

	# Equal-power crossfade, so the total level does not dip halfway
	var level := _engine_gain * lerpf(0.78, 1.0, maxf(_engine_load, engine_rpm_norm))
	_drive_loop(_idle_player, level * cos(_load_blend * PI * 0.5), _idle_trim_db, idle_pitch)
	_drive_loop(_load_player, level * sin(_load_blend * PI * 0.5), _load_trim_db, load_pitch)

	if engine_reverse != _beep_player.playing:
		if engine_reverse:
			_beep_player.play()
		else:
			_beep_player.stop()

	# Cab walls muffle the engine; outside, the filter is bypassed completely
	_cab_mix = move_toward(_cab_mix, 1.0 if engine_inside_cab else 0.0, dt * 4.0)
	var bus := AudioServer.get_bus_index(ENGINE_BUS)
	if bus >= 0:
		_engine_lpf.cutoff_hz = OPEN_CUTOFF_HZ * pow(CAB_CUTOFF_HZ / OPEN_CUTOFF_HZ, _cab_mix)
		AudioServer.set_bus_effect_enabled(bus, _engine_lpf_idx, _cab_mix > 0.0)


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
	# Occasional distant PNW thunder rumble during Rain!
	if weather_rain > 0.6:
		_thunder_timer -= delta
		if _thunder_timer <= 0.0:
			_thunder_timer = randf_range(16.0, 32.0)
			_thunder_env = 0.85
	_thunder_env = move_toward(_thunder_env, 0.0, delta * 0.28)

	var frames := _amb_pb.get_frames_available()
	if frames <= 0:
		return
	var rain_g := weather_rain * (0.32 if engine_inside_cab else 0.56)
	var wind_g := 0.08 + superman_speed_norm * 0.58
	var wind_cut := lerpf(0.035, 0.24, superman_speed_norm)
	for _i in range(frames):
		var w := _randf_fast()
		# Paul Kellet fast pink noise filter for organic rain & Portland urban ambience!
		_pink_b0 = 0.997 * _pink_b0 + w * 0.029
		_pink_b1 = 0.985 * _pink_b1 + w * 0.032
		_pink_b2 = 0.950 * _pink_b2 + w * 0.048
		var pink := (_pink_b0 + _pink_b1 + _pink_b2 + w * 0.08) * 1.45

		_wind_lp = _wind_lp * (1.0 - wind_cut) + w * wind_cut
		var s := pink * (0.12 + rain_g) + _wind_lp * wind_g
		if _thunder_env > 0.01:
			_thunder_lp = _thunder_lp * 0.985 + w * 0.015
			s += _thunder_lp * _thunder_env * 3.2
		s = clampf(s, -0.85, 0.85)
		_amb_pb.push_frame(Vector2(s, s))
