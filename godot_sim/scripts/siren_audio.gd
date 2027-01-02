class_name SirenAudioSynthesizer
extends Node
## Portland Fire & Rescue Engine 9 siren and air horn synthesizer:
##   - Federal Signal Q2B Mechanical Growler: momentary push-button spins rotor UP while pressed;
##     releasing lets the heavy bronze rotor coast/wind down naturally over ~9 seconds (NO electronic Yelp/Phaser!).
##   - Air Horn: dual-trumpet Grover brass fire engine air horn (hold J / L3 / pull cord)

# Trumpet pitches, a major third apart. Whole numbers: SimAudioManager bakes its horn loop from them too.
const HORN_LOW_HZ: float = 185.0
const HORN_HIGH_HZ: float = 233.0

# Q2B rotor, expressed as the pitch its ports chop
const ROTOR_TOP_HZ: float = 1240.0
const ROTOR_SPIN_UP_S: float = 1.3
const ROTOR_COAST_S: float = 4.2
const ROTOR_SILENT_HZ: float = 130.0
const ROTOR_PORTS: float = 10.0
const WAIL_POWER_S: float = 3.6      # foot on the switch
const WAIL_RELEASE_S: float = 3.0    # foot off: the pitch falls

const TABLE_SIZE: int = 2048

var siren_mode: int = 0
var growler_pressed: bool = false
var air_horn_active: bool = false
var inside_cab: bool = false

var _player: AudioStreamPlayer
var _playback: AudioStreamGeneratorPlayback
var _sample_rate: float = 22050.0
var _phase_siren: float = 0.0
var _phase_horn1: float = 0.0
var _phase_horn2: float = 0.0
var _horn_env: float = 0.0
var _t: float = 0.0
var _rotor_hz: float = 0.0
var _phase_rotor: float = 0.0
var _phase_rev: float = 0.0
var _wail_t: float = 0.0
var _electronic_env: float = 0.0
var _air_lp: float = 0.0

# One cycle of each voice, band-limited so nothing aliases at the highest pitch
var _tab_rotor: PackedFloat32Array
var _tab_speaker: PackedFloat32Array
var _tab_horn: PackedFloat32Array


func _ready() -> void:
	# Ports opening and closing give a lopsided pulse with strong even harmonics
	_tab_rotor = _make_table([1.0, 0.62, 0.40, 0.30, 0.17, 0.12, 0.07, 0.05], 0.9)
	# A siren driver amplifier clips to a near square wave: odd harmonics dominate
	_tab_speaker = _make_table([1.0, 0.16, 0.34, 0.08, 0.18, 0.04, 0.09], 0.0)
	# Brass reed: the bell favors the 3rd to 6th harmonics
	_tab_horn = _make_table([0.62, 0.66, 0.85, 1.0, 0.82, 0.60, 0.42, 0.30, 0.20, 0.14, 0.10, 0.07], 0.7)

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


## Silences the siren for good and lets go of the generator stream, so nothing is left behind when the game quits. The
## audio thread frees the playback on its next mix: wait a frame or two before calling get_tree().quit().
func shutdown() -> void:
	set_process(false)
	siren_mode = 0
	growler_pressed = false
	air_horn_active = false
	_horn_env = 0.0
	_electronic_env = 0.0
	_rotor_hz = 0.0
	_playback = null
	if is_instance_valid(_player):
		_player.stop()
		_player.stream = null


func _exit_tree() -> void:
	shutdown()


func set_growler(pressed: bool) -> void:
	growler_pressed = pressed
	siren_mode = 1 if pressed else 0


func cycle_siren() -> String:
	# Authentic PF&R Engine 9: Federal Q2B Growler ONLY (no 3-mode Yelp/Phaser electronic siren!)
	siren_mode = 1 if siren_mode == 0 else 0
	growler_pressed = (siren_mode == 1)
	return get_siren_label()


func get_siren_label() -> String:
	if air_horn_active:
		return "AIR HORN"
	if siren_mode > 0 or growler_pressed:
		return "Q2B GROWLER"
	if _rotor_hz > ROTOR_SILENT_HZ:
		return "Q2B COAST"
	return "OFF"


func _make_table(harmonics: Array[float], phase_step: float) -> PackedFloat32Array:
	var tab := PackedFloat32Array()
	tab.resize(TABLE_SIZE)
	var top := 0.0
	for i in range(TABLE_SIZE):
		var v := 0.0
		for h in range(harmonics.size()):
			v += harmonics[h] * sin(TAU * float(i) / TABLE_SIZE * (h + 1) + phase_step * h)
		tab[i] = v
		top = maxf(top, absf(v))
	for i in range(TABLE_SIZE):
		tab[i] /= top
	return tab


func _process(_delta: float) -> void:
	if _playback == null:
		return
	_player.volume_db = -14.0 if inside_cab else -8.0
	var frames := _playback.get_frames_available()
	if frames <= 0:
		return
	var out := PackedVector2Array()
	out.resize(frames)
	if siren_mode == 0 and not air_horn_active and _horn_env < 0.005 and _electronic_env < 0.005 and _rotor_hz < ROTOR_SILENT_HZ:
		_rotor_hz = 0.0
		_wail_t = 0.0
		_playback.push_buffer(out)   # silence, without running the synthesis loop
		return

	var dt := 1.0 / _sample_rate
	var horn_target := 1.0 if air_horn_active else 0.0
	var electronic_target := 0.0
	var sweep_rate := 6.8
	for i in range(frames):
		_t += dt
		var sample := 0.0

		# Authentic Federal Signal Q2B Mechanical Growler:
		# Motor torque drives rotor UP while button is held (or siren_mode > 0);
		# releasing lets the heavy rotor coast/wind down naturally with zero electronic modes.
		var powered := growler_pressed or siren_mode > 0
		if powered:
			_rotor_hz += (ROTOR_TOP_HZ - _rotor_hz) * dt / ROTOR_SPIN_UP_S
		elif _rotor_hz > 0.0:
			_rotor_hz -= _rotor_hz * dt / ROTOR_COAST_S
		if _rotor_hz > ROTOR_SILENT_HZ:
			_phase_rotor = fmod(_phase_rotor + _rotor_hz * dt, 1.0)
			_phase_rev = fmod(_phase_rev + _rotor_hz * dt / ROTOR_PORTS, 1.0)
			var tone := _tab_rotor[int(_phase_rotor * TABLE_SIZE)]
			# Air rushing through the ports, and a slight growl from the rotor running off true
			_air_lp += (randf() * 2.0 - 1.0 - _air_lp) * 0.45
			var air := _air_lp * (0.10 + 0.07 * tone)
			var growl := 1.0 + 0.09 * sin(_phase_rev * TAU)
			var speed := (_rotor_hz - ROTOR_SILENT_HZ) / (900.0 - ROTOR_SILENT_HZ)
			var loud := minf(1.15, speed * sqrt(speed))
			sample += (tone * growl + air) * loud * 0.62

		_electronic_env = move_toward(_electronic_env, electronic_target, dt * 60.0)
		if _electronic_env > 0.005:
			var freq := lerpf(560.0, 1480.0, 0.5 - 0.5 * cos(_t * sweep_rate))
			_phase_siren = fmod(_phase_siren + freq * dt, 1.0)
			sample += _tab_speaker[int(_phase_siren * TABLE_SIZE)] * 0.36 * _electronic_env

		_horn_env = move_toward(_horn_env, horn_target, dt * 16.0)
		if _horn_env > 0.005:
			# The reeds start flat and pull up to pitch as air pressure builds
			var bend := (0.94 + 0.06 * _horn_env) * dt
			_phase_horn1 = fmod(_phase_horn1 + HORN_LOW_HZ * bend, 1.0)
			_phase_horn2 = fmod(_phase_horn2 + HORN_HIGH_HZ * bend, 1.0)
			sample += (_tab_horn[int(_phase_horn1 * TABLE_SIZE)] + _tab_horn[int(_phase_horn2 * TABLE_SIZE)]) * 0.27 * _horn_env

		sample = 0.88 * tanh(sample * 1.15)   # siren and horn together compress instead of clipping
		out[i] = Vector2(sample, sample)
	_playback.push_buffer(out)
