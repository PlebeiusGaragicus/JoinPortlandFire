class_name PassAndScbaAudio
extends Node
## V15F: Pure procedural 22050 Hz PCM audio synthesizer for NFPA 1982 P.A.S.S. alarms,
## 3M Scott / MSA regulator breathing, Vibralert low-air, air starvation and Motorola APX
## emergency mayday tones. Zero external WAV dependencies — safe headless & desktop!
##
## All tones are baked once at _ready() from RandomNumberGenerator + sin waves so the
## node can be instantiated anywhere without touching res:// or the filesystem.

const SR: int = 22050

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


func _process(delta: float) -> void:
	# Drive continuous PASS pre-alarm / full-alarm loops from a single player
	if _pass_mode == MODE_PRE_ALARM:
		_pass_stage_t -= delta
		if _pass_stage_t <= 0.0 or not _pass_mode_player.playing:
			_pass_stage_idx = (_pass_stage_idx + 1) % 3
			var wav := _wav_pass_pre_1
			var vol := -14.0
			if _pass_stage_idx == 1:
				wav = _wav_pass_pre_2
				vol = -11.0
			elif _pass_stage_idx == 2:
				wav = _wav_pass_pre_3
				vol = -8.0
			_play_on_mode_player(wav, vol, 1.0)
			_pass_stage_t = 0.42
	elif _pass_mode == MODE_FULL_ALARM:
		if not _pass_mode_player.playing:
			_play_on_mode_player(_wav_pass_full_warble, -4.0, 1.0)


# =============================================================================
# PUBLIC API — SCBA Regulator Breathing
# =============================================================================

func play_scba_inhale(exertion_01: float, low_air: bool) -> void:
	var e := clampf(exertion_01, 0.0, 1.0)
	var wav := _wav_inhale_rest
	if low_air:
		wav = _wav_inhale_low_air
	elif e >= 0.72:
		wav = _wav_inhale_max
	elif e >= 0.32:
		wav = _wav_inhale_work
	var vol := lerpf(-15.5, -8.0, e)
	var pitch := lerpf(0.94, 1.18, e) + randf_range(-0.03, 0.03)
	_play_one_shot(wav, vol, pitch)


func play_scba_exhale(exertion_01: float) -> void:
	var e := clampf(exertion_01, 0.0, 1.0)
	var wav := _wav_exhale_rest
	if e >= 0.72:
		wav = _wav_exhale_max
	elif e >= 0.32:
		wav = _wav_exhale_work
	var vol := lerpf(-16.5, -10.0, e)
	var pitch := lerpf(0.92, 1.12, e) + randf_range(-0.03, 0.03)
	_play_one_shot(wav, vol, pitch)


func play_vibralert_pulse(severity_01: float) -> void:
	var s := clampf(severity_01, 0.0, 1.0)
	var wav := _wav_vibralert_soft if s < 0.55 else _wav_vibralert_hard
	var vol := lerpf(-13.0, -6.0, s)
	var pitch := lerpf(0.96, 1.08, s)
	_play_one_shot(wav, vol, pitch)


func play_air_starvation_gasp() -> void:
	_play_one_shot(_wav_air_gasp, -6.5, 1.0)


# =============================================================================
# PUBLIC API — NFPA 1982 P.A.S.S. Tones
# =============================================================================

func play_pass_arm_chirp() -> void:
	_play_one_shot(_wav_pass_arm, -7.5, 1.0)


func play_pass_disarm_chirp() -> void:
	_play_one_shot(_wav_pass_disarm, -8.0, 1.0)


func play_pass_motion_reset_chirp() -> void:
	_play_one_shot(_wav_pass_motion_reset, -9.0, 1.0)


func set_pass_alarm_mode(mode: int) -> void:
	if mode == _pass_mode:
		return
	_pass_mode = mode
	_pass_stage_idx = 0
	_pass_stage_t = 0.0
	if _pass_mode_player and _pass_mode_player.playing:
		_pass_mode_player.stop()
	if mode == MODE_FULL_ALARM:
		_play_on_mode_player(_wav_pass_full_warble, -4.0, 1.0)
	elif mode == MODE_PRE_ALARM:
		_play_on_mode_player(_wav_pass_pre_1, -14.0, 1.0)
		_pass_stage_t = 0.42


# =============================================================================
# PUBLIC API — Motorola APX Emergency / Mayday
# =============================================================================

func play_mayday_emergency_tone() -> void:
	_play_one_shot(_wav_mayday_tritone, -4.5, 1.0)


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
	if not p.is_inside_tree():
		return
	p.stream = wav
	p.volume_db = vol_db
	p.pitch_scale = pitch
	p.play()


func _play_on_mode_player(wav: AudioStreamWAV, vol_db: float, pitch: float) -> void:
	if wav == null or _pass_mode_player == null or not _pass_mode_player.is_inside_tree():
		return
	_pass_mode_player.stream = wav
	_pass_mode_player.volume_db = vol_db
	_pass_mode_player.pitch_scale = pitch
	_pass_mode_player.play()


func _make_wav(samples: PackedFloat32Array) -> AudioStreamWAV:
	var wav := AudioStreamWAV.new()
	wav.format = AudioStreamWAV.FORMAT_16_BITS
	wav.mix_rate = SR
	wav.stereo = false
	var bytes := PackedByteArray()
	bytes.resize(samples.size() * 2)
	for i in range(samples.size()):
		var v := int(clampf(samples[i], -1.0, 1.0) * 32760.0)
		bytes[i * 2] = v & 0xFF
		bytes[i * 2 + 1] = (v >> 8) & 0xFF
	wav.data = bytes
	return wav


# =============================================================================
# PROCEDURAL AUDIO BAKING
# =============================================================================

func _bake_all() -> void:
	var rng := RandomNumberGenerator.new()
	rng.seed = 19820101  # NFPA 1982 :)

	# ---- Regulator Breathing: Inhales (demand-valve air rush + soft diaphragm click) ----
	_wav_inhale_rest = _bake_inhale(rng, 0.90, 380.0, 0.42, false)
	_wav_inhale_work = _bake_inhale(rng, 0.65, 520.0, 0.70, false)
	_wav_inhale_max = _bake_inhale(rng, 0.45, 640.0, 0.95, false)
	_wav_inhale_low_air = _bake_inhale(rng, 0.70, 280.0, 0.55, true)

	# ---- Regulator Breathing: Exhales (warm muffled flutter-valve release) ----
	_wav_exhale_rest = _bake_exhale(rng, 1.05, 180.0, 0.38)
	_wav_exhale_work = _bake_exhale(rng, 0.78, 240.0, 0.65)
	_wav_exhale_max = _bake_exhale(rng, 0.55, 300.0, 0.92)

	# ---- Vibralert Low-Air / EoSTI rapid mechanical tactile rattle + bell ----
	_wav_vibralert_soft = _bake_vibralert(rng, 22.0, 0.34)
	_wav_vibralert_hard = _bake_vibralert(rng, 34.0, 0.52)

	# ---- Air Starvation Gasp (choked regulator at 0 PSI) ----
	_wav_air_gasp = _bake_air_gasp(rng)

	# ---- PASS Arm Chirp: rising 2-tone double chirp (2.1 kHz -> 2.8 kHz) ----
	_wav_pass_arm = _bake_twin_chirp(2100.0, 2800.0, 0.085, 0.055, 0.085)

	# ---- PASS Disarm Chirp: falling 2-tone double chirp (2.8 kHz -> 1.9 kHz) ----
	_wav_pass_disarm = _bake_twin_chirp(2800.0, 1900.0, 0.085, 0.055, 0.085)

	# ---- PASS Motion Reset Chirp: single crisp ack (2.5 kHz, 0.09s) ----
	_wav_pass_motion_reset = _bake_single_chirp(2500.0, 0.09)

	# ---- PASS Pre-Alarm 3-Stage Warble (escalating urgency ~2.0 -> 3.1 kHz) ----
	_wav_pass_pre_1 = _bake_pre_alarm_stage(2000.0, 2450.0, 0.36, 3.5)
	_wav_pass_pre_2 = _bake_pre_alarm_stage(2250.0, 2850.0, 0.36, 5.0)
	_wav_pass_pre_3 = _bake_pre_alarm_stage(2550.0, 3100.0, 0.36, 7.0)

	# ---- PASS Full Alarm: NFPA 1982 continuous dual-frequency sweep warble ----
	_wav_pass_full_warble = _bake_full_alarm()

	# ---- Motorola APX Emergency / Mayday piercing tri-tone ----
	_wav_mayday_tritone = _bake_mayday_tritone()


func _bake_inhale(rng: RandomNumberGenerator, dur: float, diaphragm_hz: float, intensity: float, low_air: bool) -> AudioStreamWAV:
	var n := int(SR * dur)
	var s := PackedFloat32Array(); s.resize(n)
	var lp := 0.0
	var hp := 0.0
	var bp := 0.0
	for i in range(n):
		var t := float(i) / float(SR)
		var u := t / dur
		var env := sin(PI * pow(u, 0.72)) * (0.55 + 0.45 * intensity)
		var nz := rng.randf_range(-1.0, 1.0)
		# Band-pass: open up at higher exertion for sharper air rush
		var bp_k: float = lerpf(0.26, 0.48, intensity)
		lp += (nz - lp) * bp_k
		hp += (lp - hp) * lerpf(0.05, 0.13, intensity)
		bp = lp - hp
		var click_env: float = exp(-t * 48.0) * (0.35 + 0.25 * intensity)
		var click := sin(TAU * diaphragm_hz * t) * click_env
		var stutter := 0.0
		if low_air:
			# Choked stutter — low air feels ragged/restricted
			stutter = sin(TAU * 11.0 * t) * 0.18 * smoothstep(0.1, 0.6, u)
		s[i] = clampf(bp * (0.68 + 0.32 * intensity) + click + stutter, -1.0, 1.0) * env
	return _make_wav(s)


func _bake_exhale(rng: RandomNumberGenerator, dur: float, flutter_hz: float, intensity: float) -> AudioStreamWAV:
	var n := int(SR * dur)
	var s := PackedFloat32Array(); s.resize(n)
	var lp := 0.0
	var hp := 0.0
	for i in range(n):
		var t := float(i) / float(SR)
		var u := t / dur
		var env := sin(PI * pow(u, 0.62)) * (0.80 + 0.20 * sin(TAU * (flutter_hz * 0.12) * t)) * (0.55 + 0.45 * intensity)
		var nz := rng.randf_range(-1.0, 1.0)
		lp += (nz - lp) * lerpf(0.18, 0.30, intensity)
		hp += (lp - hp) * 0.04
		var flutter := sin(TAU * flutter_hz * t) * 0.10 * (0.5 + 0.5 * intensity)
		s[i] = ((lp - hp) * 0.78 + flutter) * env
	return _make_wav(s)


func _bake_vibralert(rng: RandomNumberGenerator, trem_hz: float, dur: float) -> AudioStreamWAV:
	var n := int(SR * dur)
	var s := PackedFloat32Array(); s.resize(n)
	for i in range(n):
		var t := float(i) / float(SR)
		var env: float = minf(1.0, t / 0.008) * minf(1.0, (dur - t) / 0.04)
		var trem := 0.55 + 0.45 * sin(TAU * trem_hz * t)
		var bell := sin(TAU * 1620.0 * t) * 0.5 + sin(TAU * 2430.0 * t) * 0.35 + sin(TAU * 3240.0 * t) * 0.15
		var rattle := rng.randf_range(-1.0, 1.0) * 0.18
		s[i] = (bell + rattle) * trem * env * 0.50
	return _make_wav(s)


func _bake_air_gasp(rng: RandomNumberGenerator) -> AudioStreamWAV:
	var dur := 0.52
	var n := int(SR * dur)
	var s := PackedFloat32Array(); s.resize(n)
	var lp := 0.0
	var hp := 0.0
	for i in range(n):
		var t := float(i) / float(SR)
		var env: float = exp(-t * 3.2) * (1.0 - smoothstep(0.38, 0.52, t))
		var click_env: float = exp(-t * 78.0) * 0.6
		var click := sin(TAU * 1850.0 * t) * click_env
		var nz := rng.randf_range(-1.0, 1.0)
		lp += (nz - lp) * 0.20
		hp += (lp - hp) * 0.09
		var choke := sin(TAU * 140.0 * t) * 0.25 * smoothstep(0.02, 0.1, t)
		s[i] = ((lp - hp) * 0.85 + click + choke) * env
	return _make_wav(s)


func _bake_twin_chirp(f1: float, f2: float, len1: float, gap: float, len2: float) -> AudioStreamWAV:
	var dur := len1 + gap + len2 + 0.02
	var n := int(SR * dur)
	var s := PackedFloat32Array(); s.resize(n)
	for i in range(n):
		var t := float(i) / float(SR)
		var v := 0.0
		if t < len1:
			var u := t / len1
			var env := sin(u * PI) * 0.72
			v = sin(TAU * f1 * t) * env
		elif t >= len1 + gap and t < len1 + gap + len2:
			var t2 := t - (len1 + gap)
			var u := t2 / len2
			var env := sin(u * PI) * 0.72
			v = sin(TAU * f2 * t) * env
		s[i] = v
	return _make_wav(s)


func _bake_single_chirp(f: float, dur: float) -> AudioStreamWAV:
	var n := int(SR * dur)
	var s := PackedFloat32Array(); s.resize(n)
	for i in range(n):
		var t := float(i) / float(SR)
		var u := t / dur
		var env := sin(u * PI) * 0.65
		s[i] = sin(TAU * f * t) * env
	return _make_wav(s)


func _bake_pre_alarm_stage(f_lo: float, f_hi: float, dur: float, urgency: float) -> AudioStreamWAV:
	var n := int(SR * dur)
	var s := PackedFloat32Array(); s.resize(n)
	var warble_hz: float = lerpf(3.5, 7.5, clampf(urgency / 8.0, 0.0, 1.0))
	for i in range(n):
		var t := float(i) / float(SR)
		var u := t / dur
		var attack: float = minf(1.0, t / 0.006)
		var decay: float = 1.0 - smoothstep(dur - 0.02, dur, t)
		var env := attack * decay * 0.72
		var sweep := 0.5 + 0.5 * sin(TAU * warble_hz * t)
		var f: float = lerpf(f_lo, f_hi, sweep)
		s[i] = sin(TAU * f * t) * env
	return _make_wav(s)


func _bake_full_alarm() -> AudioStreamWAV:
	# NFPA 1982 continuous dual-frequency sweep warble: 1.85 kHz <-> 3.35 kHz
	# alternating + rapid trill at ~1.5 Hz. Baked as a ~1.33s loop-ready chunk.
	var dur := 1.334
	var n := int(SR * dur)
	var s := PackedFloat32Array(); s.resize(n)
	for i in range(n):
		var t := float(i) / float(SR)
		# 1.5 Hz square-ish alternation between 1.85 and 3.35 kHz, with a fine 22 Hz trill modulation
		var slow: float = sign(sin(TAU * 1.5 * t))
		var f: float = 3350.0 if slow > 0.0 else 1850.0
		var trill := 0.90 + 0.10 * sin(TAU * 22.0 * t)
		var env: float = minf(1.0, t / 0.002) * (1.0 if t < dur - 0.004 else (dur - t) / 0.004)
		s[i] = sin(TAU * f * t) * trill * env * 0.78
	return _make_wav(s)


func _bake_mayday_tritone() -> AudioStreamWAV:
	# Motorola APX emergency "tri-tone": three rising high-priority chirps
	var parts := [
		{"f": 1050.0, "len": 0.14},
		{"f": 1550.0, "len": 0.14},
		{"f": 2050.0, "len": 0.24},
	]
	var gap := 0.04
	var dur := 0.0
	for p in parts:
		dur += float(p["len"]) + gap
	dur += 0.02
	var n := int(SR * dur)
	var s := PackedFloat32Array(); s.resize(n)
	for i in range(n):
		var t := float(i) / float(SR)
		var cursor := 0.0
		var v := 0.0
		for p in parts:
			var pl: float = float(p["len"])
			var pf: float = float(p["f"])
			if t >= cursor and t < cursor + pl:
				var u := (t - cursor) / pl
				var env := sin(u * PI) * 0.80
				v = sin(TAU * pf * t) * env + sin(TAU * pf * 2.0 * t) * env * 0.28
				break
			cursor += pl + gap
		s[i] = v
	return _make_wav(s)
