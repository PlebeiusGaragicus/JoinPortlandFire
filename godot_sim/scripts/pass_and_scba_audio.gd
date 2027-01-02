class_name PassAndScbaAudio
extends Node
## V15F+: Pure procedural 22050 Hz PCM audio synthesizer for NFPA 1982 P.A.S.S. alarms,
## 3M Scott Air-Pak X3 Pro / EZ-Flo+ demand-valve regulator breathing, 33% Vibralert
## facepiece mechanical rattle, air starvation and Motorola APX emergency mayday tones.
## Zero external WAV dependencies — safe headless & desktop, tanh soft-limited & NaN-safe!

const SR: int = 22050
const PASS_PRE_ALERT_SPAN_S: float = 10.0   # NFPA 1982: 20 s motionless -> 10 s escalating pre-alert -> 30 s 95 dB full alarm

# --- Baked WAV streams (built once, reused forever) ---
var _wav_inhale_rest: AudioStreamWAV
var _wav_inhale_work: AudioStreamWAV
var _wav_inhale_max: AudioStreamWAV
var _wav_inhale_low_air: AudioStreamWAV
var _wav_exhale_rest: AudioStreamWAV
var _wav_exhale_work: AudioStreamWAV
var _wav_exhale_max: AudioStreamWAV
var _wav_vibralert_soft: AudioStreamWAV
var _wav_vibralert_hard: AudioStreamWAV
var _wav_air_gasp: AudioStreamWAV
var _wav_pass_arm: AudioStreamWAV
var _wav_pass_disarm: AudioStreamWAV
var _wav_pass_motion_reset: AudioStreamWAV
var _wav_pass_pre_1: AudioStreamWAV
var _wav_pass_pre_2: AudioStreamWAV
var _wav_pass_pre_3: AudioStreamWAV
var _wav_pass_full_warble: AudioStreamWAV
var _wav_mayday_tritone: AudioStreamWAV

# --- Live telemetry for cylinder-pressure coupling & PASS escalation ---
var cylinder_pressure_pct: float = 1.0      # 0.0 .. 1.0 (0 .. 4500 PSI)
var scba_exertion: float = 0.0              # 0.0 .. 1.0
var pass_pre_alarm_elapsed: float = 0.0     # seconds elapsed since entering MODE_PRE_ALARM
var pass_pre_alarm_progress: float = 0.0    # 0.0 .. 1.0 across the 20 s -> 30 s escalation ramp

# --- Mode-driven continuous player (pre-alarm / full alarm loop) ---
var _pass_mode_player: AudioStreamPlayer
var _pass_mode: int = 0
var _pass_stage_t: float = 0.0
var _pass_stage_idx: int = 0

# --- One-shot SFX pool ---
var _sfx_pool: Array[AudioStreamPlayer] = []
var _sfx_idx: int = 0

# PASS alarm mode constants (mirror TurnoutDonningController.PassState)
const MODE_OFF: int = 0
const MODE_ARMED: int = 1
const MODE_PRE_ALARM: int = 2
const MODE_FULL_ALARM: int = 3


func _ready() -> void:
	name = "PassAndScbaAudio"
	_build_audio_pool()
	_bake_all()


func shutdown() -> void:
	set_process(false)
	_pass_mode = MODE_OFF
	_pass_stage_t = 0.0
	_pass_stage_idx = 0
	pass_pre_alarm_elapsed = 0.0
	pass_pre_alarm_progress = 0.0
	if is_instance_valid(_pass_mode_player):
		_pass_mode_player.stop()
		_pass_mode_player.stream = null
	for sp in _sfx_pool:
		if is_instance_valid(sp):
			sp.stop()
			sp.stream = null


func _exit_tree() -> void:
	shutdown()


func _process(delta: float) -> void:
	var dt := clampf(delta if is_finite(delta) else 0.0, 0.0, 0.1)
	# Drive continuous NFPA 1982 PASS pre-alarm escalation (20 s -> 30 s) & 95 dB full warble alarm
	if _pass_mode == MODE_PRE_ALARM:
		pass_pre_alarm_elapsed += dt
		pass_pre_alarm_progress = clampf(pass_pre_alarm_elapsed / PASS_PRE_ALERT_SPAN_S, 0.0, 1.0)
		_pass_stage_t -= dt
		if _pass_stage_t <= 0.0 or (is_instance_valid(_pass_mode_player) and not _pass_mode_player.playing and _pass_stage_t <= 0.05):
			var wav: AudioStreamWAV
			var vol: float
			var pitch: float
			var cadence: float
			if pass_pre_alarm_progress < 0.34:
				# Stage 1 (20.0 - 23.4 s motionless): moderate attention chirps
				_pass_stage_idx = 0
				var sub := pass_pre_alarm_progress / 0.34
				wav = _wav_pass_pre_1
				vol = lerpf(-14.5, -11.5, sub)
				pitch = lerpf(0.98, 1.02, sub)
				cadence = lerpf(0.84, 0.66, sub)
			elif pass_pre_alarm_progress < 0.68:
				# Stage 2 (23.4 - 26.8 s motionless): escalating double-sweep chirps
				_pass_stage_idx = 1
				var sub := (pass_pre_alarm_progress - 0.34) / 0.34
				wav = _wav_pass_pre_2
				vol = lerpf(-10.5, -7.8, sub)
				pitch = lerpf(1.00, 1.05, sub)
				cadence = lerpf(0.58, 0.44, sub)
			else:
				# Stage 3 (26.8 - 30.0 s motionless): urgent loud rapid triple-sweep warning right before full alarm
				_pass_stage_idx = 2
				var sub := clampf((pass_pre_alarm_progress - 0.68) / 0.32, 0.0, 1.0)
				wav = _wav_pass_pre_3
				vol = lerpf(-7.0, -4.8, sub)
				pitch = lerpf(1.02, 1.08, sub)
				cadence = lerpf(0.39, 0.32, sub)
			_play_on_mode_player(wav, vol, pitch)
			_pass_stage_t = cadence
	elif _pass_mode == MODE_FULL_ALARM:
		if is_instance_valid(_pass_mode_player) and not _pass_mode_player.playing:
			_play_on_mode_player(_wav_pass_full_warble, -3.2, 1.0)


# =============================================================================
# PUBLIC API — Scott X3 Pro SCBA Regulator Breathing & Telemetry
# =============================================================================

func set_cylinder_pressure(pressure_pct: float) -> void:
	## Accepts 0..1 fraction or 0..100 percent (or 0..4500 PSI if > 100).
	if not is_finite(pressure_pct):
		return
	if pressure_pct > 100.0:
		cylinder_pressure_pct = clampf(pressure_pct / 4500.0, 0.0, 1.0)
	elif pressure_pct > 1.0:
		cylinder_pressure_pct = clampf(pressure_pct / 100.0, 0.0, 1.0)
	else:
		cylinder_pressure_pct = clampf(pressure_pct, 0.0, 1.0)


func set_scba_telemetry(exertion_01: float, pressure_pct: float) -> void:
	if is_finite(exertion_01):
		scba_exertion = clampf(exertion_01, 0.0, 1.0)
	set_cylinder_pressure(pressure_pct)


func play_scba_inhale(exertion_01: float, low_air: bool, cylinder_pct: float = -1.0) -> void:
	var e := clampf(exertion_01 if is_finite(exertion_01) else 0.0, 0.0, 1.0)
	scba_exertion = e
	if is_finite(cylinder_pct) and cylinder_pct >= 0.0:
		set_cylinder_pressure(cylinder_pct)
	elif low_air and cylinder_pressure_pct > 0.33:
		cylinder_pressure_pct = 0.28
	elif not low_air and cylinder_pressure_pct <= 0.33:
		cylinder_pressure_pct = 0.80

	var p_norm := clampf(cylinder_pressure_pct, 0.0, 1.0)
	var low_pressure_drag := clampf((0.45 - p_norm) / 0.45, 0.0, 1.0)
	var is_low := low_air or p_norm <= 0.33
	var wav := _wav_inhale_rest
	if is_low:
		wav = _wav_inhale_low_air
	elif e >= 0.72:
		wav = _wav_inhale_max
	elif e >= 0.32:
		wav = _wav_inhale_work
	# Higher exertion increases regulator hiss presence; dropping bottle pressure subtly deepens/tightens pull
	var vol := lerpf(-15.0, -7.8, e) + low_pressure_drag * 1.4
	var pitch := lerpf(0.94, 1.19, e) * lerpf(1.02, 0.94, low_pressure_drag) + randf_range(-0.025, 0.025)
	_play_one_shot(wav, vol, clampf(pitch, 0.78, 1.32))


func play_scba_exhale(exertion_01: float) -> void:
	var e := clampf(exertion_01 if is_finite(exertion_01) else 0.0, 0.0, 1.0)
	scba_exertion = e
	var wav := _wav_exhale_rest
	if e >= 0.72:
		wav = _wav_exhale_max
	elif e >= 0.32:
		wav = _wav_exhale_work
	var vol := lerpf(-16.0, -9.6, e)
	var pitch := lerpf(0.92, 1.14, e) + randf_range(-0.025, 0.025)
	_play_one_shot(wav, vol, clampf(pitch, 0.80, 1.28))


func play_vibralert_pulse(severity_01: float) -> void:
	var s := clampf(severity_01 if is_finite(severity_01) else 0.5, 0.0, 1.0)
	var wav := _wav_vibralert_soft if s < 0.52 else _wav_vibralert_hard
	var vol := lerpf(-12.5, -5.5, s)
	var pitch := lerpf(0.96, 1.10, s) + randf_range(-0.015, 0.015)
	_play_one_shot(wav, vol, clampf(pitch, 0.85, 1.22))


func play_air_starvation_gasp() -> void:
	_play_one_shot(_wav_air_gasp, -6.2, 1.0)


# =============================================================================
# PUBLIC API — NFPA 1982 P.A.S.S. Tones
# =============================================================================

func play_pass_arm_chirp() -> void:
	_play_one_shot(_wav_pass_arm, -7.2, 1.0)


func play_pass_disarm_chirp() -> void:
	_play_one_shot(_wav_pass_disarm, -7.8, 1.0)


func play_pass_motion_reset_chirp() -> void:
	_play_one_shot(_wav_pass_motion_reset, -8.5, 1.0)


func set_pass_alarm_mode(mode: int) -> void:
	if mode == _pass_mode:
		return
	_pass_mode = mode
	_pass_stage_idx = 0
	_pass_stage_t = 0.0
	pass_pre_alarm_elapsed = 0.0
	pass_pre_alarm_progress = 0.0
	if is_instance_valid(_pass_mode_player) and _pass_mode_player.playing:
		_pass_mode_player.stop()
	if mode == MODE_FULL_ALARM:
		_play_on_mode_player(_wav_pass_full_warble, -3.2, 1.0)
	elif mode == MODE_PRE_ALARM:
		_play_on_mode_player(_wav_pass_pre_1, -14.5, 0.98)
		_pass_stage_t = 0.84


# =============================================================================
# PUBLIC API — Motorola APX Emergency / Mayday
# =============================================================================

func play_mayday_emergency_tone() -> void:
	_play_one_shot(_wav_mayday_tritone, -4.2, 1.0)


# =============================================================================
# AUDIO INFRASTRUCTURE
# =============================================================================

func _build_audio_pool() -> void:
	for i in range(6):
		var sp := AudioStreamPlayer.new()
		sp.name = "PASS_SFX_%d" % i
		add_child(sp)
		_sfx_pool.append(sp)
	_pass_mode_player = AudioStreamPlayer.new()
	_pass_mode_player.name = "PASS_Mode_Loop"
	add_child(_pass_mode_player)


func _play_one_shot(wav: AudioStreamWAV, vol_db: float, pitch: float) -> void:
	if wav == null or _sfx_pool.is_empty():
		return
	var p := _sfx_pool[_sfx_idx]
	_sfx_idx = (_sfx_idx + 1) % _sfx_pool.size()
	if not is_instance_valid(p) or not p.is_inside_tree():
		return
	p.stream = wav
	p.volume_db = clampf(vol_db if is_finite(vol_db) else -10.0, -80.0, 0.0)
	p.pitch_scale = clampf(pitch if is_finite(pitch) else 1.0, 0.5, 2.0)
	p.play()


func _play_on_mode_player(wav: AudioStreamWAV, vol_db: float, pitch: float) -> void:
	if wav == null or not is_instance_valid(_pass_mode_player) or not _pass_mode_player.is_inside_tree():
		return
	_pass_mode_player.stream = wav
	_pass_mode_player.volume_db = clampf(vol_db if is_finite(vol_db) else -10.0, -80.0, 0.0)
	_pass_mode_player.pitch_scale = clampf(pitch if is_finite(pitch) else 1.0, 0.5, 2.0)
	_pass_mode_player.play()


func _make_wav(samples: PackedFloat32Array, looped: bool = false) -> AudioStreamWAV:
	var n := samples.size()
	var mean := 0.0
	for i in range(n):
		var raw := samples[i]
		if not is_finite(raw):
			samples[i] = 0.0
		else:
			mean += raw
	if n > 0:
		mean /= float(n)
	var fade_in := 0 if looped else mini(16, n / 8)
	var fade_out := 0 if looped else mini(44, n / 6)
	var wav := AudioStreamWAV.new()
	wav.format = AudioStreamWAV.FORMAT_16_BITS
	wav.mix_rate = SR
	wav.stereo = false
	var bytes := PackedByteArray()
	bytes.resize(n * 2)
	for i in range(n):
		var s := samples[i] - mean
		if fade_in > 0 and i < fade_in:
			s *= 0.5 - 0.5 * cos(PI * float(i) / float(fade_in))
		if fade_out > 0 and n - 1 - i < fade_out:
			s *= 0.5 - 0.5 * cos(PI * float(n - 1 - i) / float(fade_out))
		# Soft tanh safety ceiling prevents any harsh digital clipping
		var safe := 0.92 * tanh(s / 0.92) if is_finite(s) else 0.0
		var clamped := clampf(safe, -0.94, 0.94)
		var v := clampi(roundi(clamped * 32760.0), -31122, 31122)
		bytes.encode_s16(i * 2, v)
	if looped and n > 4:
		bytes.append_array(bytes.slice(0, 8))
		wav.loop_mode = AudioStreamWAV.LOOP_FORWARD
		wav.loop_begin = 0
		wav.loop_end = n
	wav.data = bytes
	return wav


func _normalize_peak(samples: PackedFloat32Array, target_peak: float) -> PackedFloat32Array:
	var top := 0.00001
	for i in range(samples.size()):
		var v := samples[i]
		if not is_finite(v):
			samples[i] = 0.0
		else:
			top = maxf(top, absf(v))
	var lim := clampf(target_peak if is_finite(target_peak) else 0.84, 0.1, 0.90)
	var scale := clampf(lim / top, 0.0, 8.0)
	for i in range(samples.size()):
		var scaled := samples[i] * scale
		samples[i] = clampf(0.92 * tanh(scaled / 0.92), -0.94, 0.94)
	return samples


# =============================================================================
# PROCEDURAL AUDIO BAKING
# =============================================================================

func _bake_all() -> void:
	var rng := RandomNumberGenerator.new()
	rng.seed = 19820101  # NFPA 1982 :)

	# ---- Scott Air-Pak X3 Pro / EZ-Flo+ Demand-Valve Inhales ----
	_wav_inhale_rest = _bake_inhale(rng, 0.94, 420.0, 0.38, false)
	_wav_inhale_work = _bake_inhale(rng, 0.66, 545.0, 0.70, false)
	_wav_inhale_max = _bake_inhale(rng, 0.45, 670.0, 0.98, false)
	_wav_inhale_low_air = _bake_inhale(rng, 0.72, 335.0, 0.64, true)

	# ---- Scott Air-Pak X3 Pro / AV-3000 HT Diaphragm Exhales ----
	_wav_exhale_rest = _bake_exhale(rng, 1.08, 172.0, 0.36)
	_wav_exhale_work = _bake_exhale(rng, 0.78, 232.0, 0.66)
	_wav_exhale_max = _bake_exhale(rng, 0.54, 298.0, 0.95)

	# ---- Scott 33% Vibralert EoSTI facepiece tactile pneumatic hammer rattle ----
	_wav_vibralert_soft = _bake_vibralert(rng, 25.0, 0.40)
	_wav_vibralert_hard = _bake_vibralert(rng, 34.0, 0.58)

	# ---- Air Starvation Gasp (choked dry regulator at 0 PSI) ----
	_wav_air_gasp = _bake_air_gasp(rng)

	# ---- PASS Arm Chirp: crisp rising piezo double chirp (2.15 kHz -> 2.88 kHz) ----
	_wav_pass_arm = _bake_twin_chirp(2150.0, 2880.0, 0.085, 0.050, 0.092)

	# ---- PASS Disarm Chirp: crisp falling piezo double chirp (2.88 kHz -> 1.90 kHz) ----
	_wav_pass_disarm = _bake_twin_chirp(2880.0, 1900.0, 0.085, 0.050, 0.092)

	# ---- PASS Motion Reset Chirp: single crisp piezo ack (2.56 kHz, 0.095s) ----
	_wav_pass_motion_reset = _bake_single_chirp(2560.0, 0.095)

	# ---- NFPA 1982 PASS Pre-Alarm 3-Stage Escalating Piezo Chirps (20 s -> 30 s) ----
	_wav_pass_pre_1 = _bake_pre_alarm_stage(2020.0, 2620.0, 0.34, 3.6)
	_wav_pass_pre_2 = _bake_pre_alarm_stage(2240.0, 3040.0, 0.36, 6.0)
	_wav_pass_pre_3 = _bake_pre_alarm_stage(2480.0, 3540.0, 0.38, 8.6)

	# ---- NFPA 1982 PASS Full Alarm: 95 dB seamless dual-tone warble distress beacon (30 s+) ----
	_wav_pass_full_warble = _bake_full_alarm()

	# ---- Motorola APX Emergency / Mayday piercing tri-tone ----
	_wav_mayday_tritone = _bake_mayday_tritone()


func _bake_inhale(rng: RandomNumberGenerator, dur: float, diaphragm_hz: float, intensity: float, low_air: bool) -> AudioStreamWAV:
	## Positive-pressure Scott X3 Pro / EZ-Flo+ demand-valve inhale:
	## tilt-valve opening click -> high-pressure intermediate orifice hiss inside AV-3000 HT nosecup/visor
	## resonance cavity -> soft silicone seat closing tick (+ bone-conducted 33% Vibralert mask rattle when low_air).
	var n := int(SR * dur)
	var s := PackedFloat32Array(); s.resize(n)
	var sr_f := float(SR)

	# Unity-peak normalized dual AV-3000 HT facepiece cavities (nosecup ~440 Hz + polycarbonate visor ~1420 Hz)
	var r1 := exp(-PI * 195.0 / sr_f)
	var w1 := TAU * lerpf(420.0, 560.0, intensity) / sr_f
	var c1 := 2.0 * r1 * cos(w1)
	var d1 := r1 * r1
	var g1 := (1.0 - r1) * sqrt(maxf(0.0001, 1.0 - 2.0 * r1 * cos(2.0 * w1) + d1))
	var m1_y1 := 0.0; var m1_y2 := 0.0

	var r2 := exp(-PI * 340.0 / sr_f)
	var w2 := TAU * lerpf(1260.0, 1680.0, intensity) / sr_f
	var c2 := 2.0 * r2 * cos(w2)
	var d2 := r2 * r2
	var g2 := (1.0 - r2) * sqrt(maxf(0.0001, 1.0 - 2.0 * r2 * cos(2.0 * w2) + d2))
	var m2_y1 := 0.0; var m2_y2 := 0.0

	var jet_lp := 0.0
	var jet_hp := 0.0
	var jet_air_hp := 0.0
	var reed_ph := 0.0
	var reed_hz := lerpf(940.0, 1340.0, intensity)

	for i in range(n):
		var t := float(i) / sr_f
		var u := t / dur
		# Demand valve cracks open sharply, delivers positive-pressure jet, seals smoothly at end of breath
		var open_env := 0.5 - 0.5 * cos(PI * clampf(t / 0.019, 0.0, 1.0))
		var body_env := sin(PI * pow(clampf(u, 0.0, 1.0), 0.68))
		var flow_env := open_env * (0.26 + 0.74 * body_env) * (0.54 + 0.46 * intensity)

		var nz := rng.randf_range(-1.0, 1.0)
		# High-pressure orifice jet hiss (2.0..7.2 kHz, sharper turbulent shear under heavy exertion)
		jet_lp += (nz - jet_lp) * lerpf(0.42, 0.72, intensity)
		jet_hp += (jet_lp - jet_hp) * lerpf(0.14, 0.24, intensity)
		var orifice_hiss := jet_lp - jet_hp
		# Upper micro-orifice sibilance (4..8 kHz)
		jet_air_hp += (nz - jet_air_hp) * 0.52
		var upper_jet := (nz - jet_air_hp) * (0.14 + 0.24 * intensity)

		# AV-3000 HT facepiece & nosecup enclosed formant coloration
		var cav1 := c1 * m1_y1 - d1 * m1_y2 + nz * g1
		m1_y2 = m1_y1; m1_y1 = cav1
		var cav2 := c2 * m2_y1 - d2 * m2_y2 + nz * g2
		m2_y2 = m2_y1; m2_y1 = cav2

		# Subtle EZ-Flo+ positive-pressure tilt-valve pneumatic whisper
		reed_ph = fmod(reed_ph + TAU * reed_hz / sr_f, TAU)
		var valve_whisp := sin(reed_ph) * 0.036 * intensity * body_env

		# Crisp silicone diaphragm & tilt-lever opening click at t=0..15ms
		var open_click := (
			sin(TAU * diaphragm_hz * t) * 0.48
			+ sin(TAU * (diaphragm_hz * 2.72) * t) * 0.34
			+ sin(TAU * 2820.0 * t) * 0.22
		) * exp(-t * 102.0) * (0.46 + 0.34 * intensity)

		# Soft silicone demand-valve closing seat tick near end of inhale
		var close_click := 0.0
		var t_close := t - (dur - 0.034)
		if t_close >= 0.0:
			close_click = (sin(TAU * 690.0 * t_close) * 0.46 + sin(TAU * 1580.0 * t_close) * 0.34) * exp(-t_close * 135.0) * 0.24

		var air_flow := (orifice_hiss * (0.62 + 0.44 * intensity) + upper_jet + cav1 * 0.44 + cav2 * 0.32 + valve_whisp) * flow_env

		if low_air:
			# 33% EoSTI: restricted low-pressure pull + bone-conducted Scott Vibralert hammer rattle inside mask!
			var cyc := fmod(t * 28.0, 1.0)
			var strike := exp(-cyc * 6.0)
			var pulse := 0.70 + 0.30 * strike
			var rattle := (
				sin(TAU * 285.0 * t) * 0.22
				+ sin(TAU * 570.0 * t) * 0.14
				+ sin(TAU * 1620.0 * t) * 0.15
				+ sin(TAU * 2480.0 * t) * 0.09
			) * (0.28 + 0.72 * strike) * flow_env
			air_flow = air_flow * pulse + rattle

		s[i] = air_flow + open_click + close_click
	return _make_wav(_normalize_peak(s, 0.84))


func _bake_exhale(rng: RandomNumberGenerator, dur: float, flutter_hz: float, intensity: float) -> AudioStreamWAV:
	## Warm muffled AV-3000 HT facepiece exhalation with silicone mushroom-valve diaphragm flutter.
	var n := int(SR * dur)
	var s := PackedFloat32Array(); s.resize(n)
	var sr_f := float(SR)
	var lp1 := 0.0
	var lp2 := 0.0
	var hp := 0.0
	var flap_hz := lerpf(24.0, 37.0, intensity)
	var valve_ph := 0.0
	for i in range(n):
		var t := float(i) / sr_f
		var u := t / dur
		var attack := 0.5 - 0.5 * cos(PI * clampf(t / 0.025, 0.0, 1.0))
		var taper := pow(maxf(0.0, 1.0 - u), 0.76) * sin(PI * clampf(u, 0.0, 1.0))
		var flap_mod := 0.72 + 0.28 * sin(TAU * flap_hz * t)
		var env := attack * (0.24 + 0.76 * taper) * flap_mod * (0.52 + 0.48 * intensity)

		var nz := rng.randf_range(-1.0, 1.0)
		lp1 += (nz - lp1) * lerpf(0.15, 0.29, intensity)
		lp2 += (lp1 - lp2) * lerpf(0.21, 0.35, intensity)
		hp += (lp2 - hp) * 0.030
		var warm_breath := lp2 - hp

		# Silicone exhalation diaphragm lip buzz + soft opening release pop + closing seat puff
		var inst_f := flutter_hz * (1.0 - 0.20 * u)
		valve_ph = fmod(valve_ph + TAU * inst_f / sr_f, TAU)
		var flutter := (sin(valve_ph) * 0.13 + sin(valve_ph * 2.0) * 0.05) * (0.45 + 0.55 * intensity) * flap_mod
		var pop := (sin(TAU * 210.0 * t) * 0.56 + sin(TAU * 425.0 * t) * 0.32) * exp(-t * 70.0) * (0.18 + 0.16 * intensity)

		s[i] = (warm_breath * 1.18 + flutter) * env + pop
	return _make_wav(_normalize_peak(s, 0.80))


func _bake_vibralert(rng: RandomNumberGenerator, trem_hz: float, dur: float) -> AudioStreamWAV:
	## Scott X3 Pro patented 33% Vibralert EoSTI mechanical end-of-service rattle inside the mask:
	## tactile pneumatic hammer piston impacts against the EZ-Flo+ housing + bone-conducted thrum + pulsed bleed air.
	var n := int(SR * dur)
	var s := PackedFloat32Array(); s.resize(n)
	var sr_f := float(SR)
	var hp_prev := 0.0
	var bp := 0.0
	for i in range(n):
		var t := float(i) / sr_f
		var env: float = minf(1.0, t / 0.007) * minf(1.0, (dur - t) / 0.042)
		var cycle_pos := fmod(t * trem_hz, 1.0)
		# Crisp mechanical hammer piston strike + secondary bounce per cycle
		var strike := exp(-cycle_pos * 6.4) + 0.24 * exp(-absf(cycle_pos - 0.42) * 18.0)
		var trem := 0.24 + 0.76 * minf(1.0, strike)
		# Bone-conducted low facepiece chassis vibration felt right against jaw/mask cup (285 / 570 Hz)
		var tactile := sin(TAU * 285.0 * t) * 0.58 + sin(TAU * 570.0 * t) * 0.36
		# Metallic/polymer EZ-Flo+ regulator housing rattle overtones
		var clatter := sin(TAU * 1580.0 * t) * 0.46 + sin(TAU * 2480.0 * t) * 0.32 + sin(TAU * 3550.0 * t) * 0.18
		# Pulsed intermediate air bleed venting through the Vibralert piston port
		var nz := rng.randf_range(-1.0, 1.0)
		var hp := nz - hp_prev * 0.84
		hp_prev = nz
		bp += (hp - bp) * 0.50
		s[i] = (tactile * 0.68 + clatter * 0.74 + bp * 0.36) * trem * env
	return _make_wav(_normalize_peak(s, 0.86))


func _bake_air_gasp(rng: RandomNumberGenerator) -> AudioStreamWAV:
	## Choked dry SCBA demand-valve pull at 0 PSI: hard diaphragm click + vacuum whistle + restricted gasp.
	var dur := 0.56
	var n := int(SR * dur)
	var s := PackedFloat32Array(); s.resize(n)
	var sr_f := float(SR)
	var lp := 0.0
	var hp := 0.0
	var choke_ph := 0.0
	for i in range(n):
		var t := float(i) / sr_f
		var u := t / dur
		var env: float = minf(1.0, t / 0.008) * exp(-t * 2.9) * (1.0 - smoothstep(0.40, dur, t))
		var click := (sin(TAU * 1880.0 * t) * 0.62 + sin(TAU * 820.0 * t) * 0.38) * exp(-t * 82.0)
		var nz := rng.randf_range(-1.0, 1.0)
		lp += (nz - lp) * 0.24
		hp += (lp - hp) * 0.10
		choke_ph = fmod(choke_ph + TAU * lerpf(185.0, 115.0, u) / sr_f, TAU)
		var choke := (sin(choke_ph) * 0.28 + sin(choke_ph * 3.0) * 0.10) * smoothstep(0.02, 0.10, t)
		s[i] = ((lp - hp) * 1.10 + choke) * env + click * 0.65
	return _make_wav(_normalize_peak(s, 0.84))


func _bake_twin_chirp(f1: float, f2: float, len1: float, gap: float, len2: float) -> AudioStreamWAV:
	var dur := len1 + gap + len2 + 0.025
	var n := int(SR * dur)
	var s := PackedFloat32Array(); s.resize(n)
	var sr_f := float(SR)
	var ph1 := 0.0
	var ph2 := 0.0
	for i in range(n):
		var t := float(i) / sr_f
		var v := 0.0
		if t < len1:
			var env := minf(1.0, t / 0.0035) * minf(1.0, (len1 - t) / 0.007)
			ph1 = fmod(ph1 + TAU * f1 / sr_f, TAU)
			v = (sin(ph1) * 0.82 + sin(ph1 * 2.0) * 0.18 + sin(ph1 * 3.0) * 0.06) * env
		elif t >= len1 + gap and t < len1 + gap + len2:
			var t2 := t - (len1 + gap)
			var env := minf(1.0, t2 / 0.0035) * minf(1.0, (len2 - t2) / 0.007)
			ph2 = fmod(ph2 + TAU * f2 / sr_f, TAU)
			v = (sin(ph2) * 0.82 + sin(ph2 * 2.0) * 0.18 + sin(ph2 * 3.0) * 0.06) * env
		s[i] = v
	return _make_wav(_normalize_peak(s, 0.82))


func _bake_single_chirp(f: float, dur: float) -> AudioStreamWAV:
	var n := int(SR * dur)
	var s := PackedFloat32Array(); s.resize(n)
	var sr_f := float(SR)
	var ph := 0.0
	for i in range(n):
		var t := float(i) / sr_f
		var env := minf(1.0, t / 0.0035) * minf(1.0, (dur - t) / 0.009)
		ph = fmod(ph + TAU * f / sr_f, TAU)
		s[i] = (sin(ph) * 0.84 + sin(ph * 2.0) * 0.16 + sin(ph * 3.0) * 0.05) * env
	return _make_wav(_normalize_peak(s, 0.78))


func _bake_pre_alarm_stage(f_lo: float, f_hi: float, dur: float, urgency: float) -> AudioStreamWAV:
	## Phase-integrated NFPA 1982 escalating pre-alarm piezo sweep chirp (20 s -> 30 s, zero FM aliasing or clicks!).
	var n := int(SR * dur)
	var s := PackedFloat32Array(); s.resize(n)
	var sr_f := float(SR)
	var u_norm := clampf(urgency / 8.8, 0.0, 1.0)
	var warble_hz: float = lerpf(4.4, 9.6, u_norm)
	var pulses := 2.0 if u_norm < 0.50 else 3.0
	var ph := 0.0
	var ph_sub := 0.0
	for i in range(n):
		var t := float(i) / sr_f
		var u := t / dur
		var attack: float = minf(1.0, t / 0.004)
		var decay: float = 1.0 - smoothstep(dur - 0.016, dur, t)
		# Crisp attention-getting piezo pulse articulation inside the burst
		var gate := 0.34 + 0.66 * pow(0.5 - 0.5 * cos(TAU * pulses * u), 0.52)
		var env := attack * decay * gate
		var sweep := 0.5 - 0.5 * cos(TAU * warble_hz * t)
		var f: float = f_lo * pow(f_hi / f_lo, sweep)
		ph = fmod(ph + TAU * f / sr_f, TAU)
		ph_sub = fmod(ph_sub + TAU * (f * 0.75) / sr_f, TAU)
		# Authentic ceramic piezo horn spectrum (smoothly band-limited below Nyquist 11025 Hz)
		var h3 := 0.08 * (1.0 - smoothstep(3000.0, 3450.0, f))
		var dual := sin(ph) * 0.76 + sin(ph * 2.0) * 0.20 + sin(ph * 3.0) * h3 + sin(ph_sub) * (0.10 * u_norm)
		s[i] = dual * env
	return _make_wav(_normalize_peak(s, 0.85))


func _bake_full_alarm() -> AudioStreamWAV:
	## NFPA 1982 95 dB full distress alarm (30 s+): razor-sharp phase-integrated dual-tone piezo warble
	## (primary 1.88 <-> 3.55 kHz + harmonic counter-tone 2.42 <-> 2.96 kHz) in the iconic 3-burst distress beacon!
	var dur := 1.333333
	var n := roundi(float(SR) * dur)
	var s := PackedFloat32Array(); s.resize(n)
	var sr_f := float(SR)
	var ph1 := 0.0
	var ph2 := 0.0
	for i in range(n):
		var u := float(i) / float(n)
		# 3 urgent sweeps per 1.333 s cycle (2.25 Hz primary beacon cadence, whole cycles for seamless looping)
		var beat_u := fmod(u * 3.0, 1.0)
		# Steep smooth S-curve between 1.88 kHz low carrier and 3.55 kHz piercing shriek (zero phase jump!)
		var hi_w := smoothstep(0.05, 0.13, beat_u) * (1.0 - smoothstep(0.54, 0.62, beat_u))
		var micro_fm := 1.0 + 0.042 * sin(TAU * 21.0 * u)
		var f1 := lerpf(1880.0, 3550.0, hi_w) * micro_fm
		# Secondary dual-tone ceramic transducer harmonic moving in complementary pitch interval
		var f2 := lerpf(2420.0, 2960.0, 1.0 - hi_w) * (1.0 - 0.025 * sin(TAU * 21.0 * u))
		ph1 = fmod(ph1 + TAU * f1 / sr_f, TAU)
		ph2 = fmod(ph2 + TAU * f2 / sr_f, TAU)
		# Smoothly band-limited piezo harmonics (zero step clicks, strictly below Nyquist 11025 Hz)
		var h3 := 0.09 * (1.0 - smoothstep(3000.0, 3450.0, f1))
		var trill := 0.86 + 0.14 * sin(TAU * 27.0 * u)
		# Authentic Scott Pak-Alert triple-pulse distress breath at loop seam -> guaranteed zero-click loop!
		var cadence := smoothstep(0.0, 0.014, u) * (1.0 - smoothstep(0.952, 0.992, u))
		var tone1 := sin(ph1) * 0.72 + sin(ph1 * 2.0) * 0.22 + sin(ph1 * 3.0) * h3
		var tone2 := sin(ph2) * 0.34 + sin(ph2 * 2.0) * 0.09
		s[i] = (tone1 + tone2) * trill * cadence
	return _make_wav(_normalize_peak(s, 0.88), true)


func _bake_mayday_tritone() -> AudioStreamWAV:
	# Motorola APX emergency "tri-tone": three crisp phase-integrated rising high-priority chirps
	var parts := [
		{"f": 1050.0, "len": 0.14},
		{"f": 1550.0, "len": 0.14},
		{"f": 2050.0, "len": 0.24},
	]
	var gap := 0.04
	var dur := 0.0
	for p in parts:
		dur += float(p["len"]) + gap
	dur += 0.025
	var n := int(SR * dur)
	var s := PackedFloat32Array(); s.resize(n)
	var sr_f := float(SR)
	var ph := 0.0
	var prev_idx := -1
	for i in range(n):
		var t := float(i) / sr_f
		var cursor := 0.0
		var v := 0.0
		var active_idx := -1
		for idx in range(parts.size()):
			var p: Dictionary = parts[idx]
			var pl: float = float(p["len"])
			var pf: float = float(p["f"])
			if t >= cursor and t < cursor + pl:
				active_idx = idx
				if active_idx != prev_idx:
					ph = 0.0
				var dt_p := t - cursor
				var env := minf(1.0, dt_p / 0.004) * minf(1.0, (pl - dt_p) / 0.008)
				ph = fmod(ph + TAU * pf / sr_f, TAU)
				v = (sin(ph) * 0.76 + sin(ph * 2.0) * 0.22 + sin(ph * 3.0) * 0.08) * env
				break
			cursor += pl + gap
		prev_idx = active_idx
		s[i] = v
	return _make_wav(_normalize_peak(s, 0.85))
