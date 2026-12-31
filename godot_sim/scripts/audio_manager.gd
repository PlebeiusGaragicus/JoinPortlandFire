class_name SimAudioManager
extends Node
## V6 IMMERSIVE PROCEDURAL SPATIAL SOUND ENGINE (Zero External Audio Dependencies!)
## Synthesizes rich real-time multi-channel firefighter simulator audio:
##   1. Engine 9 Heavy Cummins Diesel Rumble + Turbo Spool + Allison Gear Shifts + Air-Brake Hiss + Reverse Beeper!
##   2. Dynamic PNW Rain Patter + Rolling Thunder + Urban Portland Ambience + Superman Flight Wind Rush!
##   3. Crisp Pre-Baked WAV One-Shots: Material Footsteps, Jump/Land Thud, Bay 1 Overhead Door Motor,
##      Authentic Motorola Quick-Call II BOEC Station 9 Firehouse Dispatch Alert Tones, Collision Thud & Superman Takeoff!

const SR_STREAM: float = 22050.0
const SR_SFX: int = 22050

var _diesel_player: AudioStreamPlayer
var _diesel_pb: AudioStreamGeneratorPlayback
var _amb_player: AudioStreamPlayer
var _amb_pb: AudioStreamGeneratorPlayback
var _sfx_players: Array[AudioStreamPlayer] = []
var _sfx_idx: int = 0

# Pre-baked crisp WAV sound effects
var _wav_step_conc: AudioStreamWAV
var _wav_step_grass: AudioStreamWAV
var _wav_jump: AudioStreamWAV
var _wav_airbrake: AudioStreamWAV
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

# Synthesis internal phase/filter states
var _ph_cyl: float = 0.0
var _ph_sub: float = 0.0
var _ph_turbo: float = 0.0
var _ph_beep: float = 0.0
var _beep_t: float = 0.0
var _lp_diesel: float = 0.0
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
	_diesel_player = AudioStreamPlayer.new()
	_diesel_player.name = "Engine9_Diesel_Channel"
	_diesel_player.volume_db = -10.0
	var g1 := AudioStreamGenerator.new()
	g1.mix_rate = SR_STREAM
	g1.buffer_length = 0.12
	_diesel_player.stream = g1
	add_child(_diesel_player)
	_diesel_player.play()
	_diesel_pb = _diesel_player.get_stream_playback() as AudioStreamGeneratorPlayback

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

	# 4. Pneumatic Air-Brake Hiss (420ms sharp burst -> decaying steam hiss!)
	var n_ab := int(SR_SFX * 0.42)
	var s_ab := PackedFloat32Array(); s_ab.resize(n_ab)
	var hp_prev := 0.0
	for i in range(n_ab):
		var t := float(i) / float(SR_SFX)
		var env := minf(1.0, t / 0.015) * exp(-t * 7.8)
		var n := rng.randf_range(-1.0, 1.0)
		var hp := n - hp_prev * 0.82
		hp_prev = n
		s_ab[i] = hp * env * 0.48
	_wav_airbrake = _make_wav(s_ab)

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

func play_airbrake() -> void:
	var now := Time.get_ticks_msec()
	if now - _last_brake_ms < 1400:
		return
	_last_brake_ms = now
	_play_sfx(_wav_airbrake, -8.5 if not engine_inside_cab else -12.5, randf_range(0.94, 1.06))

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
	# Realistic 5-speed Allison automatic gear shift curve for Engine 9!
	var gear_spd := fmod(abs_spd, 6.2) / 6.2 if abs_spd > 1.5 else (abs_spd / 6.2)
	var target_rpm := clampf(0.14 + gear_spd * 0.62 + absf(e9_throttle) * 0.32, 0.12, 1.0)
	engine_rpm_norm = lerpf(engine_rpm_norm, target_rpm, 0.18)
	engine_throttle = absf(e9_throttle)
	engine_reverse = e9_driven and e9_speed_mps < -0.35
	engine_inside_cab = e9_driven and e9_1p

	# Trigger authentic pneumatic air-brake release hiss when Engine 9 comes to a stop!
	if e9_driven:
		if abs_spd > 3.5:
			_was_moving_fast = true
		elif _was_moving_fast and abs_spd < 0.35:
			_was_moving_fast = false
			play_airbrake()
		engine_audible_gain = 0.58 if e9_1p else 0.85
	else:
		# Spatial distance falloff from Engine 9 idle diesel!
		engine_audible_gain = clampf(1.0 - dist_to_e9 / 34.0, 0.0, 1.0) * 0.55

	weather_rain = clampf(rain_f, 0.0, 1.0)
	superman_speed_norm = clampf(fly_speed_mps / 75.0, 0.0, 1.0) if is_flying else 0.0


func _process(delta: float) -> void:
	_fill_diesel_stream()
	_fill_ambience_stream(delta)


func _fill_diesel_stream() -> void:
	if _diesel_pb == null:
		return
	var frames := _diesel_pb.get_frames_available()
	if frames <= 0:
		return
	var dt := 1.0 / SR_STREAM
	var cyl_freq := lerpf(32.0, 128.0, engine_rpm_norm)
	var turbo_freq := lerpf(1150.0, 2750.0, engine_rpm_norm)
	var lp_a := 0.18 if engine_inside_cab else 0.34
	var gain := engine_audible_gain
	for _i in range(frames):
		var s := 0.0
		if gain > 0.005:
			_ph_cyl = fmod(_ph_cyl + cyl_freq * dt, 1.0)
			_ph_sub = fmod(_ph_sub + cyl_freq * 0.5 * dt, 1.0)
			_ph_turbo = fmod(_ph_turbo + turbo_freq * dt, 1.0)
			# Throaty 6-cyl Cummins diesel combustion pulse + sub-bass rumble + mechanical injector clatter
			var pulse := sin(_ph_cyl * TAU) + 0.65 * sin(_ph_sub * TAU) + 0.42 * sin(_ph_cyl * TAU * 2.0) + 0.22 * sin(_ph_cyl * TAU * 3.0)
			var clatter := _randf_fast() * (0.28 + 0.35 * engine_throttle)
			_lp_diesel = _lp_diesel * (1.0 - lp_a) + (pulse * 0.36 + clatter * 0.22) * lp_a
			var turbo := sin(_ph_turbo * TAU) * (0.045 * engine_throttle * engine_rpm_norm)
			s = (_lp_diesel * 1.45 + turbo) * gain
		# OSHA Reverse Backup Alarm (1180 Hz pulsed 0.45s ON / 0.45s OFF!)
		if engine_reverse:
			_beep_t = fmod(_beep_t + dt, 0.90)
			if _beep_t < 0.42:
				_ph_beep = fmod(_ph_beep + 1180.0 * dt, 1.0)
				s += (sin(_ph_beep * TAU) + 0.25 * sin(_ph_beep * TAU * 3.0)) * 0.16
		s = clampf(s, -0.88, 0.88)
		_diesel_pb.push_frame(Vector2(s, s))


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
