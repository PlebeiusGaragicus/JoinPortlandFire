class_name SirenAudioSynthesizer
extends Node
## Portland Fire & Rescue Engine 9 siren and air horn synthesizer:
##   - Federal Signal Q2B Mechanical Coaster Siren (Mode 1 + momentary foot pedal + electromagnetic brake-cut):
##     heavy 12V DC series-motor solenoid clunk & wind-up, rich cast-bronze 10-port metallic overtones with
##     chrome projector bell resonance, and haunting nonlinear aerodynamic coast-down (~10.5 s).
##   - Whelen Electronic Siren Modes (295SLSA1 / CenCom): crisp Wail (Mode 2), Yelp (Mode 3), Phaser (Mode 4).
##   - Dual Hadley / Grover Stuttertone Cast-Brass Air Horn: bold major-third dual-trumpet blast with
##     pneumatic reed stutter, valve attack/release puff, and subtle stereo trumpet imaging (hold J / L3 / lanyard).

# Trumpet pitches, a major third apart. Whole numbers: SimAudioManager bakes its horn loop from them too.
const HORN_LOW_HZ: float = 185.0
const HORN_HIGH_HZ: float = 233.0

# Q2B rotor, expressed as the pitch its 10 cast-bronze ports chop (~7,440 RPM at peak)
const ROTOR_TOP_HZ: float = 1240.0
const ROTOR_SPIN_UP_S: float = 1.45
const ROTOR_COAST_S: float = 4.6
const ROTOR_SILENT_HZ: float = 125.0
const ROTOR_PORTS: float = 10.0
const ROTOR_BRAKE_HZ_PER_S: float = 1380.0   # electromagnetic brake shoe arrests full-speed Q2B in ~0.85 s
const WAIL_POWER_S: float = 3.6              # foot on the Q2B floor switch
const WAIL_RELEASE_S: float = 3.2            # foot off: haunting inertial pitch coast

const TABLE_SIZE: int = 2048

const MODE_OFF: int = 0
const MODE_Q2B: int = 1
const MODE_WAIL: int = 2
const MODE_YELP: int = 3
const MODE_PHASER: int = 4

var siren_mode: int = 0
var growler_pressed: bool = false
var brake_cut_active: bool = false
var air_horn_active: bool = false
var inside_cab: bool = false

var _player: AudioStreamPlayer
var _playback: AudioStreamGeneratorPlayback
var _sample_rate: float = 22050.0
var _phase_siren: float = 0.0
var _phase_elec_lfo: float = 0.0
var _phase_horn1: float = 0.0
var _phase_horn2: float = 0.0
var _phase_stutter: float = 0.0
var _horn_env: float = 0.0
var _horn_attack_env: float = 0.0
var _horn_release_env: float = 0.0
var _horn_was_active: bool = false
var _t: float = 0.0
var _rotor_hz: float = 0.0
var _phase_rotor: float = 0.0
var _phase_rev: float = 0.0
var _phase_motor: float = 0.0
var _phase_brake: float = 0.0
var _motor_env: float = 0.0
var _motor_was_on: bool = false
var _solenoid_env: float = 0.0
var _solenoid_ph: float = 0.0
var _brake_cut_timer: float = 0.0
var _brake_env: float = 0.0
var _wail_t: float = 0.0
var _electronic_env: float = 0.0
var _air_lp: float = 0.0
var _horn_air_lp: float = 0.0
var _brake_lp: float = 0.0
var _cab_mix: float = 0.0
var _cab_lp_l: float = 0.0
var _cab_lp_r: float = 0.0
var _rng_state: int = 911092040

# Resonant bell / throat 2-pole filter states (unity-peak normalized, r <= 0.94)
var _bell1_y1: float = 0.0
var _bell1_y2: float = 0.0
var _bell2_y1: float = 0.0
var _bell2_y2: float = 0.0
var _horn_res_y1: float = 0.0
var _horn_res_y2: float = 0.0
var _elec_res_y1: float = 0.0
var _elec_res_y2: float = 0.0
var _bell1_c: float = 0.0
var _bell1_d: float = 0.0
var _bell1_g: float = 0.0
var _bell2_c: float = 0.0
var _bell2_d: float = 0.0
var _bell2_g: float = 0.0
var _horn_res_c: float = 0.0
var _horn_res_d: float = 0.0
var _horn_res_g: float = 0.0
var _elec_res_c: float = 0.0
var _elec_res_d: float = 0.0
var _elec_res_g: float = 0.0

# One cycle of each voice, band-limited so nothing aliases at the highest pitch
var _tab_rotor: PackedFloat32Array
var _tab_rotor_low: PackedFloat32Array
var _tab_speaker: PackedFloat32Array
var _tab_horn: PackedFloat32Array


func _ready() -> void:
	# High-RPM Q2B bronze rotor: screaming metallic port-chop with singing 2nd-6th harmonics
	_tab_rotor = _make_table([1.0, 0.78, 0.56, 0.40, 0.28, 0.19, 0.13, 0.08, 0.05, 0.03], 0.88)
	# Low-RPM Q2B rotor growl: thick bronze-vane upper harmonics during motor lug & soulful coast-down
	_tab_rotor_low = _make_table([0.78, 0.98, 0.84, 0.68, 0.52, 0.38, 0.26, 0.18, 0.12, 0.075], 0.74)
	# Whelen SA315P 100W compression-driver horn: punchy odd harmonics + slight throat even presence
	_tab_speaker = _make_table([1.0, 0.16, 0.46, 0.09, 0.24, 0.05, 0.13, 0.03, 0.06], 0.08)
	# Dual Hadley / Grover Stuttertone cast-brass trumpet bell: deep chest + bright brass flare harmonics
	_tab_horn = _make_table([0.74, 0.86, 1.0, 0.98, 0.88, 0.70, 0.52, 0.38, 0.27, 0.19, 0.13, 0.085, 0.055], 0.64)

	# Precompute unity-peak normalized 2-pole metallic bell/throat resonator coefficients
	var b1 := _calc_resonator(1360.0, 290.0)
	_bell1_c = b1.x; _bell1_d = b1.y; _bell1_g = b1.z
	var b2 := _calc_resonator(2740.0, 520.0)
	_bell2_c = b2.x; _bell2_d = b2.y; _bell2_g = b2.z
	var hr := _calc_resonator(840.0, 260.0)
	_horn_res_c = hr.x; _horn_res_d = hr.y; _horn_res_g = hr.z
	var er := _calc_resonator(1920.0, 440.0)
	_elec_res_c = er.x; _elec_res_d = er.y; _elec_res_g = er.z

	_player = AudioStreamPlayer.new()
	_player.name = "SirenAudioPlayer"
	_player.volume_db = -9.0
	_player.playback_type = AudioServer.PLAYBACK_TYPE_STREAM
	var gen := AudioStreamGenerator.new()
	gen.mix_rate = _sample_rate
	gen.buffer_length = 0.10
	_player.stream = gen
	add_child(_player)
	_player.play()
	_playback = _player.get_stream_playback() as AudioStreamGeneratorPlayback


func _calc_resonator(center_hz: float, bw_hz: float) -> Vector3:
	var r := clampf(exp(-PI * bw_hz / _sample_rate), 0.20, 0.94)
	var w := TAU * clampf(center_hz, 80.0, _sample_rate * 0.44) / _sample_rate
	var peak_norm := (1.0 - r) * sqrt(maxf(0.0001, 1.0 - 2.0 * r * cos(2.0 * w) + r * r))
	return Vector3(2.0 * r * cos(w), r * r, peak_norm)


func _reset_filter_states() -> void:
	_air_lp = 0.0
	_horn_air_lp = 0.0
	_brake_lp = 0.0
	_cab_lp_l = 0.0
	_cab_lp_r = 0.0
	_bell1_y1 = 0.0
	_bell1_y2 = 0.0
	_bell2_y1 = 0.0
	_bell2_y2 = 0.0
	_horn_res_y1 = 0.0
	_horn_res_y2 = 0.0
	_elec_res_y1 = 0.0
	_elec_res_y2 = 0.0


## Silences the siren for good and lets go of the generator stream, so nothing is left behind when the game quits. The
## audio thread frees the playback on its next mix: wait a frame or two before calling get_tree().quit().
func shutdown() -> void:
	set_process(false)
	siren_mode = MODE_OFF
	growler_pressed = false
	brake_cut_active = false
	air_horn_active = false
	_horn_env = 0.0
	_horn_attack_env = 0.0
	_horn_release_env = 0.0
	_horn_was_active = false
	_electronic_env = 0.0
	_motor_env = 0.0
	_motor_was_on = false
	_solenoid_env = 0.0
	_brake_cut_timer = 0.0
	_brake_env = 0.0
	_rotor_hz = 0.0
	_wail_t = 0.0
	_reset_filter_states()
	_playback = null
	if is_instance_valid(_player):
		_player.stop()
		_player.stream = null


func _exit_tree() -> void:
	shutdown()


func set_growler(pressed: bool) -> void:
	growler_pressed = pressed
	if pressed:
		brake_cut_active = false
		_brake_cut_timer = 0.0
		if siren_mode == MODE_OFF:
			siren_mode = MODE_Q2B
	elif siren_mode == MODE_Q2B:
		siren_mode = MODE_OFF


func set_brake_cut(active: bool) -> void:
	## Optional Pierce Enforcer dash/officer Q2B electromagnetic siren brake button.
	brake_cut_active = active
	if active:
		growler_pressed = false
		if siren_mode == MODE_Q2B:
			siren_mode = MODE_OFF


func trigger_q2b_brake(duration_s: float = 0.75) -> void:
	## Momentary Q2B brake-cut pulse: immediately drops motor torque and arrests the coasting bronze rotor.
	growler_pressed = false
	if siren_mode == MODE_Q2B:
		siren_mode = MODE_OFF
	_brake_cut_timer = maxf(_brake_cut_timer, clampf(duration_s if is_finite(duration_s) else 0.75, 0.15, 2.0))


func set_horn(active: bool) -> void:
	air_horn_active = active


func cycle_siren() -> String:
	# Cycle: OFF -> Q2B Mechanical Growler -> Electronic Wail -> Yelp -> Phaser -> OFF
	siren_mode = (siren_mode + 1) % 5
	growler_pressed = false
	if siren_mode == MODE_Q2B:
		brake_cut_active = false
		_brake_cut_timer = 0.0
		_wail_t = 0.0
	return get_siren_label()


func get_siren_label() -> String:
	if air_horn_active:
		return "AIR HORN"
	if growler_pressed or siren_mode == MODE_Q2B:
		return "Q2B GROWLER"
	if siren_mode == MODE_WAIL:
		return "WAIL"
	if siren_mode == MODE_YELP:
		return "YELP"
	if siren_mode == MODE_PHASER:
		return "PHASER"
	if _rotor_hz > ROTOR_SILENT_HZ:
		if brake_cut_active or _brake_cut_timer > 0.0:
			return "Q2B BRAKE"
		return "Q2B COAST"
	return "OFF"


func _make_table(harmonics: Array[float], phase_step: float) -> PackedFloat32Array:
	var tab := PackedFloat32Array()
	tab.resize(TABLE_SIZE)
	var top := 0.00001
	for i in range(TABLE_SIZE):
		var v := 0.0
		for h in range(harmonics.size()):
			v += harmonics[h] * sin(TAU * float(i) / TABLE_SIZE * (h + 1) + phase_step * h)
		tab[i] = v
		top = maxf(top, absf(v))
	for i in range(TABLE_SIZE):
		tab[i] /= top
	return tab


func _sample_table(tab: PackedFloat32Array, phase_01: float) -> float:
	var p := fposmod(phase_01, 1.0) if is_finite(phase_01) else 0.0
	var idx_f := p * float(TABLE_SIZE)
	var i0 := int(idx_f) & (TABLE_SIZE - 1)
	var i1 := (i0 + 1) & (TABLE_SIZE - 1)
	var frac := idx_f - floorf(idx_f)
	return lerpf(tab[i0], tab[i1], frac)


func _process(_delta: float) -> void:
	if _playback == null or not is_instance_valid(_player):
		return
	_player.volume_db = -13.0 if inside_cab else -7.2
	var frames := _playback.get_frames_available()
	if frames <= 0:
		return
	var out := PackedVector2Array()
	out.resize(frames)
	var braking_now := brake_cut_active or _brake_cut_timer > 0.0
	var any_active := siren_mode != MODE_OFF or growler_pressed or air_horn_active or braking_now
	if (not any_active and _horn_env < 0.003 and _horn_release_env < 0.003
			and _electronic_env < 0.003 and _rotor_hz < ROTOR_SILENT_HZ
			and _solenoid_env < 0.003 and _brake_env < 0.003):
		_rotor_hz = 0.0
		_wail_t = 0.0
		_motor_env = 0.0
		_motor_was_on = false
		_reset_filter_states()
		_playback.push_buffer(out)   # silence, without running the synthesis loop
		return

	var dt := 1.0 / _sample_rate
	var horn_target := 1.0 if air_horn_active else 0.0
	if air_horn_active and not _horn_was_active:
		_horn_attack_env = 1.0
	elif not air_horn_active and _horn_was_active and _horn_env > 0.15:
		_horn_release_env = 1.0
	_horn_was_active = air_horn_active

	var elec_mode := siren_mode if siren_mode >= MODE_WAIL and siren_mode <= MODE_PHASER else MODE_OFF
	var electronic_target := 1.0 if elec_mode != MODE_OFF else 0.0
	var lfo_hz := 0.175
	var freq_lo := 605.0
	var freq_hi := 1545.0
	if elec_mode == MODE_YELP:
		lfo_hz = 3.18
		freq_lo = 610.0
		freq_hi = 1585.0
	elif elec_mode == MODE_PHASER:
		lfo_hz = 9.80
		freq_lo = 690.0
		freq_hi = 1680.0

	var wail_cycle := WAIL_POWER_S + WAIL_RELEASE_S
	var cab_target := 1.0 if inside_cab else 0.0
	var cab_alpha := 1.0 - exp(-TAU * 1500.0 * dt)
	var rng_s := _rng_state
	var b1_c := _bell1_c; var b1_d := _bell1_d; var b1_g := _bell1_g
	var b2_c := _bell2_c; var b2_d := _bell2_d; var b2_g := _bell2_g
	var hr_c := _horn_res_c; var hr_d := _horn_res_d; var hr_g := _horn_res_g
	var er_c := _elec_res_c; var er_d := _elec_res_d; var er_g := _elec_res_g

	for i in range(frames):
		_t += dt
		rng_s = (rng_s * 1664525 + 1013904223) & 0x7FFFFFFF
		var wn := float(rng_s) * 9.313225746154785e-10 - 1.0
		var sample_l := 0.0
		var sample_r := 0.0

		if _brake_cut_timer > 0.0:
			_brake_cut_timer = maxf(0.0, _brake_cut_timer - dt)
		var brake_engaged := brake_cut_active or _brake_cut_timer > 0.0

		# 1. Federal Signal Q2B Mechanical Coaster Siren:
		# Momentary foot pedal pins 12V DC series motor torque ON; Mode 1 rides realistic Q2B foot-switch cadence.
		# Engaging brake-cut disconnects the motor solenoid and applies the electromagnetic brake shoe.
		var motor_on := growler_pressed and not brake_engaged
		if not motor_on and not brake_engaged and siren_mode == MODE_Q2B:
			_wail_t = fmod(_wail_t + dt, wail_cycle)
			motor_on = _wail_t < WAIL_POWER_S
		elif not motor_on:
			_wail_t = 0.0

		if motor_on and not _motor_was_on:
			# Crisp heavy 100A foot-switch solenoid clunk at engagement
			_solenoid_env = 1.0
			_solenoid_ph = 0.0
		_motor_was_on = motor_on
		_solenoid_env = maxf(0.0, _solenoid_env - dt * 28.0)

		if motor_on:
			# Heavy DC series-wound motor: massive starting torque tapering asymptotically with back-EMF
			var headroom := maxf(0.0, 1.0 - _rotor_hz / ROTOR_TOP_HZ)
			var spin_rate := ((ROTOR_TOP_HZ - _rotor_hz) / ROTOR_SPIN_UP_S) + 115.0 * pow(headroom, 0.72)
			_rotor_hz = minf(ROTOR_TOP_HZ, _rotor_hz + spin_rate * dt)
		elif _rotor_hz > 0.0:
			# Nonlinear aerodynamic vane drag (fast initial drop from peak shriek) + low-friction bearing coast
			var norm_r := clampf(_rotor_hz / ROTOR_TOP_HZ, 0.0, 1.0)
			var aero_visc := (0.44 + 0.96 * pow(norm_r, 1.35)) / ROTOR_COAST_S
			var decel := _rotor_hz * aero_visc + 7.5
			if brake_engaged:
				# Electromagnetic brake shoe arrests the heavy cast-bronze rotor smoothly in ~0.85 s
				decel += ROTOR_BRAKE_HZ_PER_S * (0.45 + 0.55 * norm_r)
			_rotor_hz = maxf(0.0, _rotor_hz - decel * dt)

		_motor_env = move_toward(_motor_env, 1.0 if motor_on else 0.0, dt * 15.0)
		var want_brake_fx := 1.0 if (brake_engaged and _rotor_hz > 45.0) else 0.0
		_brake_env = move_toward(_brake_env, want_brake_fx, dt * 24.0)

		var q2b_sig := 0.0
		if _solenoid_env > 0.004:
			_solenoid_ph = fmod(_solenoid_ph + 215.0 * dt, 1.0)
			q2b_sig += (sin(_solenoid_ph * TAU) * 0.65 + sin(_solenoid_ph * TAU * 3.1) * 0.35) * _solenoid_env * _solenoid_env * 0.14

		if _rotor_hz > ROTOR_SILENT_HZ:
			var speed := clampf((_rotor_hz - ROTOR_SILENT_HZ) / (ROTOR_TOP_HZ - ROTOR_SILENT_HZ), 0.0, 1.0)
			_phase_rev = fmod(_phase_rev + (_rotor_hz / ROTOR_PORTS) * dt, 1.0)
			var wobble := sin(_phase_rev * TAU)
			var wobble2 := sin(_phase_rev * TAU * 2.0 + 0.6)
			# Subtle cast-rotor eccentricity micro-pitch flutter & rich mechanical shaft growl
			var inst_hz := _rotor_hz * (1.0 + 0.0042 * wobble + 0.0014 * wobble2)
			_phase_rotor = fmod(_phase_rotor + inst_hz * dt, 1.0)

			var tone_lo := _sample_table(_tab_rotor_low, _phase_rotor)
			var tone_hi := _sample_table(_tab_rotor, _phase_rotor)
			var tone := lerpf(tone_lo, tone_hi, smoothstep(0.06, 0.65, speed))

			# Chrome projector bell & cast-housing metallic overtone resonances (~1.36 kHz & ~2.74 kHz)
			var bell1 := b1_c * _bell1_y1 - b1_d * _bell1_y2 + tone * b1_g
			_bell1_y2 = _bell1_y1
			_bell1_y1 = bell1
			var bell2 := b2_c * _bell2_y1 - b2_d * _bell2_y2 + tone * b2_g
			_bell2_y2 = _bell2_y1
			_bell2_y1 = bell2
			var metallic_body := tone * 0.76 + bell1 * 0.28 + bell2 * (0.16 + 0.14 * speed)

			# Pressurized air chopped through the 10 stator ports + heavy DC armature brush whine under power
			_air_lp += (wn - _air_lp) * lerpf(0.24, 0.56, speed)
			var air := _air_lp * (0.085 + 0.095 * tone) * (0.38 + 0.62 * speed)
			var growl := 1.0 + 0.09 * wobble + 0.03 * wobble2
			var motor_hum := 0.0
			if _motor_env > 0.005:
				_phase_motor = fmod(_phase_motor + (165.0 + 360.0 * speed) * dt, 1.0)
				motor_hum = (sin(_phase_motor * TAU) * 0.68 + sin(_phase_motor * TAU * 2.0) * 0.32) * 0.068 * _motor_env

			var fade_in := smoothstep(0.0, 0.055, speed)
			var loud := fade_in * minf(1.14, 0.13 + 1.06 * pow(speed, 1.22))
			q2b_sig += (metallic_body * growl + air + motor_hum) * loud * 0.58

		# Electromagnetic brake-cut shoe scrape & low coil hum while arresting rotor
		if _brake_env > 0.004:
			var b_speed := clampf(_rotor_hz / ROTOR_TOP_HZ, 0.0, 1.0)
			_phase_brake = fmod(_phase_brake + (120.0 + 220.0 * b_speed) * dt, 1.0)
			_brake_lp += (wn - _brake_lp) * (0.28 + 0.24 * b_speed)
			var brake_rub := (_brake_lp * 0.22 + sin(_phase_brake * TAU) * 0.14) * _brake_env * (0.35 + 0.65 * b_speed)
			q2b_sig += brake_rub * 0.45

		sample_l += q2b_sig
		sample_r += q2b_sig

		# 2. Whelen Electronic Siren Modes: Wail / Yelp / Phaser (continuous phase — zero clicks!)
		_electronic_env = move_toward(_electronic_env, electronic_target, dt * 34.0)
		if _electronic_env > 0.003:
			_phase_elec_lfo = fmod(_phase_elec_lfo + lfo_hz * dt, 1.0)
			var sweep := 0.5 - 0.5 * cos(_phase_elec_lfo * TAU)
			if elec_mode == MODE_WAIL:
				# Authentic Whelen Wail slight asymmetric VCO rise/fall contour
				sweep = pow(sweep, 0.90)
			elif elec_mode == MODE_PHASER:
				# Urgent Piercer/Phaser fast-rise priority sweep
				sweep = pow(sweep, 0.68)
			# Exponential pitch curve sounds linear to the human ear like real siren VCOs
			var freq := freq_lo * pow(freq_hi / freq_lo, sweep)
			_phase_siren = fmod(_phase_siren + freq * dt, 1.0)
			var raw_elec := _sample_table(_tab_speaker, _phase_siren)
			# Subtle 100W bumper speaker throat resonance (~1.92 kHz)
			var elec_res := er_c * _elec_res_y1 - er_d * _elec_res_y2 + raw_elec * er_g
			_elec_res_y2 = _elec_res_y1
			_elec_res_y1 = elec_res
			var elec := (raw_elec * 0.80 + elec_res * 0.26) * 0.42 * _electronic_env
			sample_l += elec
			sample_r += elec

		# 3. Dual Hadley / Grover Stuttertone Cast-Brass Air Horn
		_horn_env = move_toward(_horn_env, horn_target, dt * (24.0 if air_horn_active else 14.5))
		_horn_attack_env = maxf(0.0, _horn_attack_env - dt * 26.0)
		_horn_release_env = maxf(0.0, _horn_release_env - dt * 16.0)
		if _horn_env > 0.003 or _horn_release_env > 0.003:
			# Cast-brass reeds start ~8% flat and snap taut as 120 PSI hits the diaphragms
			var bend := (0.92 + 0.08 * sqrt(maxf(_horn_env, 0.0))) * dt
			_phase_horn1 = fmod(_phase_horn1 + HORN_LOW_HZ * bend, 1.0)
			_phase_horn2 = fmod(_phase_horn2 + (HORN_HIGH_HZ + 0.42) * bend, 1.0)
			_phase_stutter = fmod(_phase_stutter + 21.5 * dt, 1.0)
			var stutter := 0.945 + 0.055 * sin(_phase_stutter * TAU)
			var h1 := _sample_table(_tab_horn, _phase_horn1)
			var h2 := _sample_table(_tab_horn, _phase_horn2)
			var horn_sum := (h1 + h2) * 0.5
			var horn_res := hr_c * _horn_res_y1 - hr_d * _horn_res_y2 + horn_sum * hr_g
			_horn_res_y2 = _horn_res_y1
			_horn_res_y1 = horn_res
			# Deep cast-brass chest body + initial 120 PSI valve snap & lanyard-release air puff
			var sub_brass := (sin(_phase_horn1 * TAU) + sin(_phase_horn2 * TAU)) * 0.15
			_horn_air_lp += (wn - _horn_air_lp) * 0.46
			var valve_air := _horn_air_lp * (_horn_attack_env * 0.24 + _horn_release_env * 0.11)
			# Subtle dual-trumpet stereo width (left roof/bumper trumpet slightly L, right trumpet slightly R)
			var horn_l := ((h1 * 0.36 + h2 * 0.26) + horn_res * 0.22 + sub_brass) * stutter * _horn_env + valve_air
			var horn_r := ((h1 * 0.26 + h2 * 0.36) + horn_res * 0.22 + sub_brass) * stutter * _horn_env + valve_air
			sample_l += horn_l
			sample_r += horn_r

		# Smooth cab acoustic insulation (glass + aluminum firewall rolls off harsh highs inside Engine 9)
		_cab_mix = move_toward(_cab_mix, cab_target, dt * 8.0)
		_cab_lp_l += (sample_l - _cab_lp_l) * cab_alpha
		_cab_lp_r += (sample_r - _cab_lp_r) * cab_alpha
		sample_l = lerpf(sample_l, _cab_lp_l, _cab_mix * 0.82)
		sample_r = lerpf(sample_r, _cab_lp_r, _cab_mix * 0.82)

		# Smooth zero-clipping tanh soft limiter strictly bounded within [-0.95, 0.95] + NaN guard
		if not is_finite(sample_l):
			sample_l = 0.0
		if not is_finite(sample_r):
			sample_r = 0.0
		sample_l = clampf(0.90 * tanh(sample_l * 1.10), -0.95, 0.95)
		sample_r = clampf(0.90 * tanh(sample_r * 1.10), -0.95, 0.95)
		out[i] = Vector2(sample_l, sample_r)

	_rng_state = rng_s
	_playback.push_buffer(out)
