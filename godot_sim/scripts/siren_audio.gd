class_name SirenAudioSynthesizer
extends Node
## V6 Authentic Portland Fire & Rescue Apparatus Siren & Brass Air Horn Synthesizer:
##   - Mode 0: OFF
##   - Mode 1: WAIL (classic 560-1480 Hz sweeping electromechanical Q2B/electronic wail)
##   - Mode 2: YELP (rapid intersection-clearing sweep)
##   - Mode 3: PHASER (urgent high-rate emergency burst)
##   - Air Horn: Dual-tone Grover Stuttertone brass fire engine air horn (hold J / L3!)

var siren_mode: int = 0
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


func _ready() -> void:
	_player = AudioStreamPlayer.new()
	_player.name = "SirenAudioPlayer"
	_player.volume_db = -9.0
	var gen := AudioStreamGenerator.new()
	gen.mix_rate = _sample_rate
	gen.buffer_length = 0.10
	_player.stream = gen
	add_child(_player)
	_player.play()
	_playback = _player.get_stream_playback() as AudioStreamGeneratorPlayback


func cycle_siren() -> String:
	siren_mode = (siren_mode + 1) % 4
	return get_siren_label()


func get_siren_label() -> String:
	if air_horn_active:
		return "AIR HORN"
	match siren_mode:
		0: return "OFF"
		1: return "WAIL"
		2: return "YELP"
		3: return "PHASER"
	return "OFF"


func _process(_delta: float) -> void:
	if _playback == null:
		return
	_player.volume_db = -14.0 if inside_cab else -8.0
	var frames := _playback.get_frames_available()
	if frames <= 0:
		return
	var dt := 1.0 / _sample_rate
	var h_target := 1.0 if air_horn_active else 0.0
	for _i in range(frames):
		_t += dt
		_horn_env = move_toward(_horn_env, h_target, dt * 16.0)
		var sample := 0.0
		if siren_mode > 0:
			var rate := 1.15 if siren_mode == 1 else (6.8 if siren_mode == 2 else 18.5)
			var lfo := 0.5 - 0.5 * cos(_t * rate)
			var freq := lerpf(560.0, 1480.0, lfo)
			_phase_siren = fmod(_phase_siren + freq * dt, 1.0)
			var s1 := sin(_phase_siren * TAU)
			var s2 := 0.36 * sin(_phase_siren * TAU * 2.0)
			var s3 := 0.18 * sin(_phase_siren * TAU * 3.0)
			sample += (s1 + s2 + s3) * 0.24
		if _horn_env > 0.005:
			# Authentic dual-tone Grover brass fire horn (~238 Hz + 302 Hz rich brass harmonic buzz)
			_phase_horn1 = fmod(_phase_horn1 + 238.0 * dt, 1.0)
			_phase_horn2 = fmod(_phase_horn2 + 302.0 * dt, 1.0)
			var h1 := tanh(sin(_phase_horn1 * TAU) * 2.6) + 0.32 * sin(_phase_horn1 * TAU * 3.0)
			var h2 := tanh(sin(_phase_horn2 * TAU) * 2.6) + 0.32 * sin(_phase_horn2 * TAU * 3.0)
			sample += (h1 + h2) * 0.18 * _horn_env
		sample = clampf(sample, -0.88, 0.88)
		_playback.push_frame(Vector2(sample, sample))
