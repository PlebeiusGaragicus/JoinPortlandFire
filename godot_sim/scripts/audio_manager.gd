class_name SimAudioManager
extends Node
## V6 IMMERSIVE PROCEDURAL SPATIAL SOUND ENGINE (Zero External Audio Dependencies!)
## Synthesizes rich real-time multi-channel firefighter simulator audio:
##   1. Engine 9 inline-6 turbo-diesel (per-cylinder combustion, injector knock, 6-speed Allison, air brakes, reverse beeper)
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
const WT_SIZE: int = 2048
# Cylinders never fire identically: this 6-pulse pattern repeats every 2 revs and makes the idle lope.
const CYL_GAIN: Array[float] = [1.0, 0.80, 1.10, 0.88, 1.05, 0.74]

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

# Synthesis internal phase/filter states
var _engine_rpm: float = RPM_IDLE
var _engine_load: float = 0.0
var _gear: int = 0
var _shift_t: float = 0.0
var _turbo_spool: float = 0.0
var _wt_combustion := PackedFloat32Array()
var _wt_exhaust := PackedFloat32Array()
var _wt_knock := PackedFloat32Array()
var _wt_bark := PackedFloat32Array()
var _ph_fire: float = 0.0
var _cyl: int = 0
var _fire_gain: float = 1.0
var _knock_gain: float = 1.0
var _syn_rpm: float = RPM_IDLE
var _syn_gain: float = 0.0
var _exh_lp1: float = 0.0
var _exh_lp2: float = 0.0
var _body_y1: float = 0.0
var _body_y2: float = 0.0
var _knock_low: float = 0.0
var _knock_band: float = 0.0
var _brown: float = 0.0
var _dc_x: float = 0.0
var _dc_y: float = 0.0
var _ph_turbo: float = 0.0
var _ph_beep: float = 0.0
var _beep_t: float = 0.0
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
	_bake_diesel_wavetables()
	_setup_players()


func _randf_fast() -> float:
	_rng_state = int((_rng_state * 1664525 + 1013904223) & 0x7FFFFFFF)
	return (float(_rng_state) / 1073741824.0) - 1.0


func _setup_players() -> void:
	_diesel_player = AudioStreamPlayer.new()
	_diesel_player.name = "Engine9_Diesel_Channel"
	_diesel_player.volume_db = -7.0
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


func _bake_diesel_wavetables() -> void:
	## One firing interval (phase 0..1) of each combustion component, so the audio loop only does lookups.
	_wt_combustion.resize(WT_SIZE)
	_wt_exhaust.resize(WT_SIZE)
	_wt_knock.resize(WT_SIZE)
	_wt_bark.resize(WT_SIZE)
	for i in range(WT_SIZE):
		var ph := float(i) / float(WT_SIZE)
		# Sharp asymmetric cylinder-pressure spike (x3.9 normalises its peak to ~1)
		_wt_combustion[i] = exp(-ph * 8.5) * sin(ph * TAU) * 3.9
		# Saturated sawtooth exhaust roar at f, 2f and 3f
		var saw := 0.60 * (1.0 - 2.0 * ph) + 0.34 * (1.0 - 2.0 * fmod(ph * 2.0, 1.0)) + 0.22 * (1.0 - 2.0 * fmod(ph * 3.0, 1.0))
		_wt_exhaust[i] = tanh(saw * 1.7)
		_wt_knock[i] = exp(-ph * 22.0)
		# Block ring of each firing (~300 Hz at idle): keeps the chug audible on laptop speakers
		_wt_bark[i] = exp(-ph * 13.0) * sin(ph * TAU * 9.0) * minf(1.0, (1.0 - ph) / 0.1)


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
	# Turbo needs both load and revs, and lags behind them
	var spool := clampf((_engine_load - 0.35) / 0.65, 0.0, 1.0) * clampf((_engine_rpm - 1300.0) / 700.0, 0.0, 1.0)
	_turbo_spool = lerpf(_turbo_spool, spool, 1.0 - exp(-dt * 2.2))


func _process(delta: float) -> void:
	_fill_diesel_stream()
	_fill_ambience_stream(delta)


func _fill_diesel_stream() -> void:
	if _diesel_pb == null:
		return
	var frames := _diesel_pb.get_frames_available()
	if frames <= 0:
		return
	_diesel_pb.push_buffer(_synth_diesel(frames))


func _lp_coef(cutoff_hz: float) -> float:
	return 1.0 - exp(-TAU * cutoff_hz / SR_STREAM)


func _synth_diesel(frames: int) -> PackedVector2Array:
	var out := PackedVector2Array()
	out.resize(frames)   # zero-filled = silence
	var gain_step := (engine_audible_gain - _syn_gain) / float(frames)
	var engine_on := _syn_gain > 0.004 or engine_audible_gain > 0.004
	if not engine_on:
		_syn_gain = engine_audible_gain
		if not engine_reverse:
			return out

	var dt := 1.0 / SR_STREAM
	# Firing frequency = rpm / 60 * 3 (six cylinders, one power stroke each per two revs)
	var inc := _syn_rpm / 20.0 * dt
	var inc_step := (_engine_rpm / 20.0 * dt - inc) / float(frames)
	_syn_rpm = _engine_rpm

	var rn := engine_rpm_norm
	var load_f := _engine_load
	var cab := engine_inside_cab
	var a_exh := _lp_coef((560.0 + 480.0 * rn + 700.0 * load_f) * (0.62 if cab else 1.0))
	# State-variable band-pass for the injector clatter, centred in 800-2200 Hz (duller through the cab wall)
	var f_knock := 2.0 * sin(PI * (1150.0 if cab else 1400.0) / SR_STREAM)
	var a_brown := _lp_coef(150.0 + 330.0 * rn)
	# Exhaust-stack resonance: two-pole resonator, 118 Hz at idle rising with gas temperature
	var body_r := 0.985
	var body_w := TAU * (118.0 + 52.0 * rn) / SR_STREAM
	var body_c := 2.0 * body_r * cos(body_w)
	var body_in := (1.0 - body_r * body_r) * sin(body_w)   # unity gain at resonance

	var g_comb := 0.95 + 0.45 * load_f
	var g_roar := 0.30 + 0.30 * rn + 0.45 * load_f
	var g_sub := 0.34 + 0.16 * load_f
	var g_bark := lerpf(1.05, 0.42, rn) * (0.75 if cab else 1.0) * (1.0 + 0.4 * load_f)
	var g_knock := lerpf(2.7, 1.0, rn) * (0.55 if cab else 1.0) * (1.0 + 0.35 * load_f)
	var g_breath := 0.35 + 1.0 * rn + 1.5 * load_f
	var g_turbo := (0.03 + 0.03 * _turbo_spool) * smoothstep(0.0, 0.25, _turbo_spool)
	var turbo_inc := lerpf(2200.0, 4400.0, _turbo_spool) * dt
	var jitter := lerpf(0.16, 0.05, rn)   # cycle-to-cycle combustion scatter is worst at idle

	for i in range(frames):
		var s := 0.0
		if engine_on:
			inc += inc_step
			_syn_gain += gain_step
			_ph_fire += inc
			if _ph_fire >= 1.0:
				_ph_fire -= 1.0
				_cyl = (_cyl + 1) % 6
				_fire_gain = CYL_GAIN[_cyl] + _randf_fast() * jitter
				_knock_gain = CYL_GAIN[(_cyl + 2) % 6] + _randf_fast() * 0.30
			var idx := int(_ph_fire * WT_SIZE) & (WT_SIZE - 1)
			var comb := _wt_combustion[idx] * _fire_gain
			var white := _randf_fast()

			# Combustion pulse + saturated roar + half-rate crank thump, low-passed by the exhaust system
			var x := comb * g_comb + _wt_exhaust[idx] * _fire_gain * g_roar + sin((float(_cyl & 1) + _ph_fire) * PI) * g_sub
			_exh_lp1 += (x - _exh_lp1) * a_exh
			_exh_lp2 += (_exh_lp1 - _exh_lp2) * a_exh
			var body := comb * body_in + body_c * _body_y1 - body_r * body_r * _body_y2
			_body_y2 = _body_y1
			_body_y1 = body

			# Injector clatter: 800-2200 Hz noise burst at the start of every firing
			_knock_low += f_knock * _knock_band
			_knock_band += f_knock * (white - _knock_low - 0.9 * _knock_band)
			var knock := _knock_band * _wt_knock[idx] * _knock_gain * g_knock

			# Cooling fan + exhaust breath
			_brown += (white - _brown) * a_brown

			var mix := _exh_lp2 * 0.55 + body * 0.50 + _wt_bark[idx] * _fire_gain * g_bark + knock + _brown * g_breath
			if g_turbo > 0.0005:
				# Frequency-smeared so it reads as rushing air, not a motor tone
				_ph_turbo = fposmod(_ph_turbo + turbo_inc * (1.0 + white * 0.9), 1.0)
				mix += sin(_ph_turbo * TAU) * g_turbo
			# DC blocker, then soft saturation: bounded by tanh, so it cannot clip
			_dc_y = mix - _dc_x + 0.9975 * _dc_y
			_dc_x = mix
			s = tanh(_dc_y * 0.80) * _syn_gain * 0.85
		# OSHA Reverse Backup Alarm (1180 Hz pulsed 0.45s ON / 0.45s OFF!)
		if engine_reverse:
			_beep_t = fmod(_beep_t + dt, 0.90)
			if _beep_t < 0.42:
				_ph_beep = fmod(_ph_beep + 1180.0 * dt, 1.0)
				s += (sin(_ph_beep * TAU) + 0.25 * sin(_ph_beep * TAU * 3.0)) * 0.16
		out[i] = Vector2(s, s)
	return out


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
