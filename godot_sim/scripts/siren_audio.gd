class_name SirenAudioSynthesizer
extends Node
## Zero-Asset Procedural Fire Engine Audio Synthesizer (Godot 4 AudioStreamGenerator):
##   - Mode 0: Off
##   - Mode 1: Classic Wail Siren (rising/falling 620-1380 Hz sweeping tone!)
##   - Mode 2: Urgent Yelp Siren (rapid intersection-clearing sweep!)
##   - Air Horn: Dual-tone brass Grover Stuttertone fire engine air horn (hold key/trigger!)

var siren_mode: int = 0  # 0=Off, 1=Wail, 2=Yelp
var air_horn_active: bool = false

var _player: AudioStreamPlayer
var _playback: AudioStreamGeneratorPlayback
var _sample_rate: float = 22050.0
var _phase_siren: float = 0.0
var _phase_horn1: float = 0.0
var _phase_horn2: float = 0.0
var _t: float = 0.0


func _ready() -> void:
	_player = AudioStreamPlayer.new()
	_player.name = "SirenAudioPlayer"
	_player.volume_db = -10.0
	var gen := AudioStreamGenerator.new()
	gen.mix_rate = _sample_rate
	gen.buffer_length = 0.12
	_player.stream = gen
	add_child(_player)
	_player.play()
	_playback = _player.get_stream_playback() as AudioStreamGeneratorPlayback


func cycle_siren() -> String:
	siren_mode = (siren_mode + 1) % 3
	match siren_mode:
		0: return "OFF"
		1: return "WAIL"
		2: return "YELP"
	return "OFF"


func get_siren_label() -> String:
	if air_horn_active:
		return "AIR HORN"
	match siren_mode:
		0: return "OFF"
		1: return "WAIL"
		2: return "YELP"
	return "OFF"


func _process(_delta: float) -> void:
	if _playback == null:
		return
	var frames := _playback.get_frames_available()
	if frames <= 0:
		return
	var dt := 1.0 / _sample_rate
	for _i in range(frames):
		_t += dt
		var sample := 0.0
		if siren_mode > 0:
			var lfo := 0.5 - 0.5 * cos(_t * (1.25 if siren_mode == 1 else 7.2))
			var freq := lerpf(610.0, 1420.0, lfo)
			_phase_siren = fmod(_phase_siren + freq * dt, 1.0)
			# Rich electromechanical siren harmonic wave
			var s1 := sin(_phase_siren * TAU)
			var s2 := 0.35 * sin(_phase_siren * TAU * 2.0)
			var s3 := 0.18 * sin(_phase_siren * TAU * 3.0)
			sample += (s1 + s2 + s3) * 0.24
		if air_horn_active:
			# Dual-tone Grover fire engine brass air horn (~245 Hz + 311 Hz minor-third chord!)
			_phase_horn1 = fmod(_phase_horn1 + 245.0 * dt, 1.0)
			_phase_horn2 = fmod(_phase_horn2 + 311.0 * dt, 1.0)
			var h1 := signf(sin(_phase_horn1 * TAU)) * 0.5 + sin(_phase_horn1 * TAU) * 0.5
			var h2 := signf(sin(_phase_horn2 * TAU)) * 0.5 + sin(_phase_horn2 * TAU) * 0.5
			sample += (h1 + h2) * 0.26
		sample = clampf(sample, -0.85, 0.85)
		_playback.push_frame(Vector2(sample, sample))
