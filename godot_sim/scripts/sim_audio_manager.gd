extends "res://scripts/audio_manager.gd"
## STRUCTURE FIRE ACOUSTICS. A drop-in SimAudioManager: everything in audio_manager.gd still works, and this adds
## the sounds a crew outside uses to read a compartment fire.
##   set_fire_vvdc_audio(vvdc, dist_m)   state: call every frame with FireZoneDynamics.get_vvdc_state(). {} = no fire.
##   trigger_backdraft_inrush()          air rushing in through the opened door, ending abruptly at its peak
##   trigger_backdraft_explosion()       pressure boom, fireball jet, windows coming down
##   trigger_thermal_glass_pop()         one window failing from heat
## The triggers use the last dist_m unless given one. They never fire by themselves from vvdc["backdraft_stage"].
## Clips are synthesized on a worker thread, or one per frame in builds without threads.

const FIRE_BUS := "FireBus"
const FIRE_REF_M: float = 5.0                       # full level up to here, then -6 dB per doubling of distance
const FIRE_FADE_M := Vector2(130.0, 200.0)          # lost in the city noise between these
const FIRE_CAB_CUTOFF_HZ: float = 650.0
const FIRE_CAB_GAIN: float = 0.50                   # -6 dB through the cab walls, on top of the low-pass
const HRR_FULL_KW: float = 6000.0
const PULSE_AMP_MIN: float = 0.25
const STEAM_MIN: float = 0.15
const INRUSH_CLIP_SEC: float = 1.8
const FIRE_CLIPS: Array[String] = ["crackle", "blaze", "roar", "rumble", "breath_out", "breath_in", "steam",
	"thump", "rattle", "inrush", "explosion", "glass_pop"]
const FIRE_LOOPS: Array[String] = ["crackle", "blaze", "roar", "rumble", "breath_out", "breath_in", "steam"]
# Level of each loop at gain 1
const FIRE_TRIM_DB := {"crackle": -9.0, "blaze": -9.0, "roar": -3.0, "rumble": -2.0, "breath_out": -3.0,
	"breath_in": -7.0, "steam": -4.0}

# Live levels before distance and cab losses, for HUDs and tests
var fire_crackle_level: float = 0.0
var fire_roar_level: float = 0.0
var fire_breath_level: float = 0.0
var fire_steam_level: float = 0.0

var _vvdc_on: bool = false
var _vvdc_dist_m: float = 20.0
var _hrr_kw: float = 0.0
var _hrr_smooth: float = 0.0
var _pulse_amp: float = 0.0
var _pulse_hz: float = 0.0
var _pulse_phase: float = 0.0
var _pulse_heard_phase: float = 0.0
var _pulse_fed: bool = false
var _steam_target: float = 0.0
var _steam_flash: float = 0.0
var _steam_was_on: bool = false
var _fire_distance_gain: float = 0.0
var _fire_cab_mix: float = 0.0

var _fire_bank: Dictionary = {}
var _fire_task: int = -1
var _fire_loaded: bool = false
var _fire_lpf: AudioEffectLowPassFilter
var _fire_loops: Dictionary = {}
var _fire_shots: Array[AudioStreamPlayer] = []
var _fire_shot_idx: int = 0
var _inrush_player: AudioStreamPlayer
var _blast_player: AudioStreamPlayer


func _ready() -> void:
	super._ready()
	_setup_fire_players()
	if OS.has_feature("threads"):
		_fire_task = WorkerThreadPool.add_task(_bake_fire_bank, false, "Structure fire sound bank")


func _exit_tree() -> void:
	if _fire_task >= 0:   # the worker must not outlive this node
		WorkerThreadPool.wait_for_task_completion(_fire_task)
		_fire_task = -1
	super._exit_tree()


func _process(delta: float) -> void:
	super._process(delta)
	_fire_bank_ready(false)
	_update_fire_acoustics(minf(delta, 0.1))


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

func set_fire_vvdc_audio(vvdc: Dictionary, dist_m: float) -> void:
	if not is_finite(dist_m):
		return
	_vvdc_dist_m = maxf(0.0, dist_m)
	_vvdc_on = not vvdc.is_empty()
	if _vvdc_on:
		super.set_fire_audio(0.0, _vvdc_dist_m)   # the simple fire layer would double this one
	_hrr_kw = clampf(_vvdc_num(vvdc, "hrr_kw", 0.0), 0.0, 20000.0)

	_pulse_amp = clampf(_vvdc_num(vvdc, "pulse_amp", 0.0), 0.0, 1.0)
	_pulse_hz = clampf(_vvdc_num(vvdc, "pulse_hz", 0.5), 0.35, 0.85)
	if vvdc.has("pulse_phase"):
		_pulse_phase = fposmod(_vvdc_num(vvdc, "pulse_phase", _pulse_phase), TAU)
		_pulse_fed = true

	# Steam hangs in the room after the nozzle shuts, but it only roars while water is boiling off hot surfaces
	var steam := clampf(_vvdc_num(vvdc, "steam_fraction", 0.0), 0.0, 1.0)
	_steam_target = 0.0
	if steam > STEAM_MIN:
		var boiling := clampf(_vvdc_num(vvdc, "water_cooling_kw", 1500.0) / 1500.0, 0.0, 1.0)
		var hot := smoothstep(90.0, 420.0, _vvdc_num(vvdc, "temp_upper_c", 600.0))
		_steam_target = lerpf(0.45, 1.0, smoothstep(STEAM_MIN, 0.55, steam)) * lerpf(0.15, 1.0, boiling) * lerpf(0.35, 1.0, hot)


func set_fire_audio(intensity: float, dist_m: float) -> void:
	## The simple fire layer stays silent while set_fire_vvdc_audio() is describing a fire.
	super.set_fire_audio(0.0 if _vvdc_on else intensity, dist_m)


func trigger_backdraft_inrush(dist_m: float = -1.0, duration_s: float = INRUSH_CLIP_SEC) -> void:
	## Pass FireZoneDynamics.backdraft_inrush_sec as duration_s to end exactly at the ignition.
	if not _fire_bank_ready(true):
		return
	var dur := clampf(duration_s, 1.2, 3.0) if is_finite(duration_s) else INRUSH_CLIP_SEC
	_play_fire_clip(_inrush_player, "inrush", -1.0, INRUSH_CLIP_SEC / dur, dist_m)


func trigger_backdraft_explosion(dist_m: float = -1.0) -> void:
	if not _fire_bank_ready(true):
		return
	_inrush_player.stop()
	_play_fire_clip(_blast_player, "explosion", 5.0, randf_range(0.96, 1.03), dist_m)
	var near := sqrt(_fire_falloff(_shot_distance(dist_m)))   # a pressure wave is felt further off than it is loud
	trigger_haptic(0.8 * near, near, 0.8)


func trigger_thermal_glass_pop(dist_m: float = -1.0) -> void:
	_play_fire_shot("glass_pop", 0.0, randf_range(0.92, 1.08), dist_m)


# ---------------------------------------------------------------------------
# Playback
# ---------------------------------------------------------------------------

func _vvdc_num(vvdc: Dictionary, key: String, fallback: float) -> float:
	var v: Variant = vvdc.get(key)
	if (v is float or v is int) and is_finite(float(v)):
		return float(v)
	return fallback


func _setup_fire_players() -> void:
	# Same pattern as EngineBus: made in code, reused after a scene reload
	var bus := AudioServer.get_bus_index(FIRE_BUS)
	if bus < 0:
		bus = AudioServer.bus_count
		AudioServer.add_bus(bus)
		AudioServer.set_bus_name(bus, FIRE_BUS)
		AudioServer.set_bus_send(bus, "Master")
	for i in range(AudioServer.get_bus_effect_count(bus)):
		if AudioServer.get_bus_effect(bus, i) is AudioEffectLowPassFilter:
			_fire_lpf = AudioServer.get_bus_effect(bus, i)
	if _fire_lpf == null:
		_fire_lpf = AudioEffectLowPassFilter.new()
		_fire_lpf.resonance = 0.5
		_fire_lpf.db = AudioEffectFilter.FILTER_12DB
		AudioServer.add_bus_effect(bus, _fire_lpf)
		var limiter := AudioEffectHardLimiter.new()   # the explosion is meant to hit this
		limiter.ceiling_db = -1.0
		AudioServer.add_bus_effect(bus, limiter)
	_fire_lpf.cutoff_hz = OPEN_CUTOFF_HZ

	for clip in FIRE_LOOPS:
		_fire_loops[clip] = _add_fire_player("Fire_" + clip)
	_inrush_player = _add_fire_player("Fire_backdraft_inrush")
	_blast_player = _add_fire_player("Fire_backdraft_explosion")
	for i in range(5):
		_fire_shots.append(_add_fire_player("Fire_Shot_%d" % i))


func _add_fire_player(node_name: String) -> AudioStreamPlayer:
	var p := _add_loop_player(node_name, null, FIRE_BUS)
	p.playback_type = AudioServer.PLAYBACK_TYPE_STREAM   # web sample playback would skip the bus filter
	return p


func _fire_falloff(dist_m: float) -> float:
	return FIRE_REF_M / maxf(dist_m, FIRE_REF_M) * (1.0 - smoothstep(FIRE_FADE_M.x, FIRE_FADE_M.y, dist_m))


func _shot_distance(dist_m: float) -> float:
	return dist_m if is_finite(dist_m) and dist_m >= 0.0 else _vvdc_dist_m


func _play_fire_clip(p: AudioStreamPlayer, clip: String, vol_db: float, pitch: float, dist_m: float) -> void:
	var gain := _fire_falloff(_shot_distance(dist_m)) * (FIRE_CAB_GAIN if engine_inside_cab else 1.0)
	if gain < 0.002:
		return
	p.stream = _fire_bank[clip]
	p.volume_db = vol_db + linear_to_db(gain)
	p.pitch_scale = pitch
	p.play()


func _play_fire_shot(clip: String, vol_db: float, pitch: float, dist_m: float) -> void:
	if not _fire_bank_ready(true):
		return
	var p := _fire_shots[_fire_shot_idx]
	_fire_shot_idx = (_fire_shot_idx + 1) % _fire_shots.size()
	_play_fire_clip(p, clip, vol_db, pitch, dist_m)


func _update_fire_acoustics(dt: float) -> void:
	# A flame front grows and dies over about a second, so the sound never steps
	_hrr_smooth = lerpf(_hrr_smooth, _hrr_kw, 1.0 - exp(-dt * 3.5))
	_fire_distance_gain = lerpf(_fire_distance_gain, _fire_falloff(_vvdc_dist_m), 1.0 - exp(-dt * 8.0))
	_fire_cab_mix = move_toward(_fire_cab_mix, 1.0 if engine_inside_cab else 0.0, dt * 4.0)

	# Combustion noise power follows heat release, so amplitude follows its square root
	var size := sqrt(clampf(_hrr_smooth / HRR_FULL_KW, 0.0, 1.3))
	var flashed := smoothstep(900.0, 3500.0, _hrr_smooth)
	var blaze := smoothstep(250.0, 1500.0, _hrr_smooth)
	var crackle := smoothstep(8.0, 70.0, _hrr_smooth)
	fire_roar_level = size * smoothstep(90.0, 600.0, _hrr_smooth)
	fire_crackle_level = crackle * lerpf(0.40, 1.0, blaze)

	# Breathing: outflow on the positive half of the cycle, suction on the negative half
	if not _pulse_fed:
		_pulse_phase = fposmod(_pulse_phase + TAU * _pulse_hz * dt, TAU)
	_pulse_fed = false
	var breath_target := lerpf(0.5, 1.0, smoothstep(PULSE_AMP_MIN, 0.8, _pulse_amp)) if _pulse_amp > PULSE_AMP_MIN else 0.0
	fire_breath_level = move_toward(fire_breath_level, breath_target, dt * 1.6)
	var wave := sin(_pulse_phase)
	var puff_out := pow(maxf(wave, 0.0), 1.4)
	var puff_in := pow(maxf(-wave, 0.0), 1.8)

	# First water on hot fuel flashes hardest
	var steaming := _steam_target > 0.0
	if steaming and not _steam_was_on:
		_steam_flash = 1.0
	_steam_was_on = steaming
	_steam_flash = move_toward(_steam_flash, 0.0, dt * 1.1)
	fire_steam_level = lerpf(fire_steam_level, _steam_target, 1.0 - exp(-dt * (16.0 if _steam_target > fire_steam_level else 2.2)))

	# Air takes the highs with distance, cab glass and steel take nearly everything above the rumble
	var open := maxf(2500.0, OPEN_CUTOFF_HZ * exp(-_vvdc_dist_m / 70.0))
	_fire_lpf.cutoff_hz = open * pow(FIRE_CAB_CUTOFF_HZ / open, _fire_cab_mix)

	if not _fire_loaded:
		_pulse_heard_phase = _pulse_phase
		return
	var g := _fire_distance_gain * lerpf(1.0, FIRE_CAB_GAIN, _fire_cab_mix)
	# A bigger fire pulses slower and sounds deeper
	_drive_loop(_fire_loops["crackle"], g * fire_crackle_level * (1.0 - 0.6 * blaze), FIRE_TRIM_DB["crackle"], 1.0)
	_drive_loop(_fire_loops["blaze"], g * crackle * blaze, FIRE_TRIM_DB["blaze"], 1.0)
	_drive_loop(_fire_loops["roar"], g * fire_roar_level, FIRE_TRIM_DB["roar"], lerpf(1.15, 0.85, flashed))
	_drive_loop(_fire_loops["rumble"], g * size * flashed, FIRE_TRIM_DB["rumble"], lerpf(1.10, 0.90, flashed))
	# The floor keeps both loops running through the quiet half of each breath
	var hold := 0.0021 if fire_breath_level > 0.01 and g > 0.01 else 0.0
	_drive_loop(_fire_loops["breath_out"], maxf(hold, g * fire_breath_level * puff_out), FIRE_TRIM_DB["breath_out"], 0.92 + 0.12 * puff_out)
	_drive_loop(_fire_loops["breath_in"], maxf(hold, g * fire_breath_level * puff_in), FIRE_TRIM_DB["breath_in"], 0.85 + 0.25 * puff_in)
	_drive_loop(_fire_loops["steam"], g * fire_steam_level * (1.0 + 0.5 * _steam_flash), FIRE_TRIM_DB["steam"], 1.0 + 0.10 * _steam_flash)

	# Pressure reversals knock on the building: a thump as it pushes out, loose sashes as it sucks in
	if fire_breath_level > 0.2:
		var vol := linear_to_db(fire_breath_level)
		if _pulse_phase < _pulse_heard_phase - PI:
			_play_fire_shot("thump", vol - 1.0, randf_range(0.94, 1.05), -1.0)
		elif _pulse_heard_phase < PI and _pulse_phase >= PI:
			_play_fire_shot("rattle", vol - 8.0, randf_range(0.93, 1.07), -1.0)
	_pulse_heard_phase = _pulse_phase


func _fire_bank_ready(wait: bool) -> bool:
	## wait = true blocks for whatever is left of the bake.
	if _fire_loaded:
		return true
	if _fire_task >= 0:
		if not wait and not WorkerThreadPool.is_task_completed(_fire_task):
			return false
		WorkerThreadPool.wait_for_task_completion(_fire_task)
		_fire_task = -1
	elif wait:
		_bake_fire_bank()
	else:
		_bake_next_fire_clip()
	if _fire_bank.size() < FIRE_CLIPS.size() or _fire_loops.is_empty():
		return false
	_fire_loaded = true
	for clip in FIRE_LOOPS:
		(_fire_loops[clip] as AudioStreamPlayer).stream = _fire_bank[clip]
	return true


# ---------------------------------------------------------------------------
# Synthesis. Runs on a worker thread: no nodes, no shared state except _fire_bank.
# ---------------------------------------------------------------------------

func _bake_fire_bank() -> void:
	while _fire_bank.size() < FIRE_CLIPS.size():
		_bake_next_fire_clip()


func _bake_next_fire_clip() -> void:
	var clip: String = FIRE_CLIPS[_fire_bank.size()]
	_fire_bank[clip] = call("_bake_fire_" + clip)


func _bake_fire_crackle() -> AudioStreamWAV:
	## Incipient fire: separate wood pops over a faint flutter of flame
	var f := Foley.new(4.4, 40)
	f.noise(0.0, 4.4, 0.0, 0.0, 180.0, 900.0, 0.10)
	f.grains(0.0, 4.3, 9.0, 9.0, 1100.0, 5200.0, 0.0022, 0.55, 0.55)
	f.grains(0.0, 4.3, 2.2, 2.2, 480.0, 1300.0, 0.006, 1.0, 1.0)
	f.fold(4.0)
	return f.to_wav(0.8, true)


func _bake_fire_blaze() -> AudioStreamWAV:
	## Involved framing: dense crackle with heavy timber cracks
	var f := Foley.new(3.9, 41)
	f.noise(0.0, 3.9, 0.0, 0.0, 300.0, 2600.0, 0.35)
	f.grains(0.0, 3.8, 75.0, 75.0, 900.0, 6000.0, 0.0020, 0.50, 0.50)
	f.grains(0.0, 3.8, 5.0, 5.0, 170.0, 700.0, 0.014, 1.1, 1.1)
	f.fold(3.5)
	f.drive(1.1)
	return f.to_wav(0.8, true)


func _bake_fire_roar() -> AudioStreamWAV:
	var f := Foley.new(3.5, 42)
	f.noise(0.0, 3.5, 0.0, 0.0, 70.0, 420.0, 2.0)
	f.noise(0.0, 3.5, 0.0, 0.0, 350.0, 1500.0, 0.45)
	f.fold(3.0)
	f.am(2.0, 0.22)          # flame puffing; whole cycles per loop
	f.am(19.0 / 3.0, 0.18)
	f.am(11.0, 0.12)
	f.drive(1.0)
	return f.to_wav(0.8, true)


func _bake_fire_rumble() -> AudioStreamWAV:
	## Post-flashover freight train. The drive adds overtones that small speakers can play.
	var f := Foley.new(3.5, 43)
	f.noise(0.0, 3.5, 0.0, 0.0, 28.0, 110.0, 5.0)
	f.fold(3.0)
	f.am(4.0 / 3.0, 0.25)
	f.am(5.0, 0.15)
	f.drive(2.2)
	return f.to_wav(0.8, true)


func _bake_fire_breath_out() -> AudioStreamWAV:
	## Smoke shoved out of every gap
	var f := Foley.new(2.4, 44)
	f.noise(0.0, 2.4, 0.0, 0.0, 45.0, 210.0, 3.0)
	f.noise(0.0, 2.4, 0.0, 0.0, 200.0, 800.0, 0.45)
	f.fold(2.0)
	return f.to_wav(0.8, true)


func _bake_fire_breath_in() -> AudioStreamWAV:
	## Air whistling back in through door and sash cracks
	var f := Foley.new(2.4, 45)
	f.noise(0.0, 2.4, 0.0, 0.0, 420.0, 1700.0, 1.0)
	f.noise(0.0, 2.4, 0.0, 0.0, 90.0, 260.0, 1.2)
	f.fold(2.0)
	return f.to_wav(0.8, true)


func _bake_fire_steam() -> AudioStreamWAV:
	## Boiling on hot fuel: a bright pressurized hiss, spitting droplets and a body of expanding steam.
	## The nozzle loop in audio_manager.gd is lower pitched and smooth.
	var f := Foley.new(2.9, 46)
	f.noise(0.0, 2.9, 0.0, 0.0, 5000.0, 15000.0, 1.7)
	f.noise(0.0, 2.9, 0.0, 0.0, 160.0, 600.0, 0.35)
	f.grains(0.0, 2.85, 170.0, 170.0, 2600.0, 9000.0, 0.0016, 0.85, 0.85)
	f.fold(2.5)
	f.am(6.0, 0.10)
	f.am(17.2, 0.15)
	return f.to_wav(0.8, true)


func _bake_fire_thump() -> AudioStreamWAV:
	var f := Foley.new(0.75, 47)
	f.modes(0.0, [[34.0, 0.9, 0.10], [52.0, 1.0, 0.08], [88.0, 0.5, 0.05]])
	f.noise(0.0, 0.55, 0.05, 0.13, 50.0, 260.0, 1.6)
	f.drive(1.5)
	return f.to_wav(0.9)


func _bake_fire_rattle() -> AudioStreamWAV:
	## Panes chattering in loose sashes, dying out as the suction settles
	var f := Foley.new(0.60, 48)
	var t := 0.0
	while t < 0.45:
		f.modes(t, [[230.0, 0.7, 0.010], [640.0, 0.5, 0.008], [1750.0, 0.5, 0.006], [3100.0, 0.25, 0.004]],
			exp(-t / 0.16) * f.rng.randf_range(0.5, 1.0))
		t += f.rng.randf_range(0.8, 1.2) / lerpf(34.0, 19.0, t / 0.45)
	return f.to_wav(0.8)


func _bake_fire_inrush() -> AudioStreamWAV:
	## Rises all the way to the cut-off: bands enter low to high as the gravity current speeds up
	var f := Foley.new(INRUSH_CLIP_SEC, 49)
	f.noise(0.0, 1.8, 0.9, 0.0, 70.0, 320.0, 2.0)
	f.noise(0.15, 1.65, 1.4, 0.0, 280.0, 1100.0, 1.5)
	f.noise(0.45, 1.35, 1.3, 0.0, 900.0, 3600.0, 1.3)
	for i in range(f.b.size()):
		var u := float(i) / f.b.size()
		f.b[i] *= 0.12 + 0.88 * u * u
	return f.to_wav(0.9)


func _bake_fire_explosion() -> AudioStreamWAV:
	var f := Foley.new(4.2, 50)
	# Overpressure front
	f.noise(0.0, 0.12, 0.0004, 0.016, 250.0, 7000.0, 2.2)
	f.modes(0.0, [[26.0, 1.5, 0.42], [41.0, 1.4, 0.30], [63.0, 1.0, 0.20], [97.0, 0.7, 0.11]], 1.3)
	f.noise(0.0, 1.3, 0.003, 0.22, 35.0, 240.0, 6.0)
	# Fireball venting through the opening
	f.noise(0.05, 2.9, 0.10, 0.60, 80.0, 700.0, 3.2)
	f.noise(0.08, 2.2, 0.12, 0.42, 600.0, 3200.0, 0.9)
	f.drive(1.3)
	# Windows let go with the front, then land
	f.grains(0.03, 0.45, 260.0, 190.0, 2200.0, 9000.0, 0.018, 0.24, 0.20)
	f.grains(0.48, 2.6, 130.0, 8.0, 2500.0, 9500.0, 0.028, 0.20, 0.05)
	f.grains(0.60, 3.2, 26.0, 4.0, 180.0, 900.0, 0.012, 0.35, 0.08)
	return f.to_wav(0.95)


func _bake_fire_glass_pop() -> AudioStreamWAV:
	## The crack runs across the pane, a beat passes, then the glass falls out
	var f := Foley.new(1.9, 51)
	f.modes(0.0, [[1450.0, 0.9, 0.006], [3300.0, 0.8, 0.005], [390.0, 0.7, 0.014]])
	f.noise(0.0, 0.05, 0.0003, 0.005, 1500.0, 12000.0, 2.2)
	f.grains(0.012, 0.09, 140.0, 60.0, 2200.0, 6500.0, 0.003, 0.60, 0.25)
	f.noise(0.13, 0.12, 0.001, 0.022, 2600.0, 12000.0, 0.9)
	f.grains(0.13, 0.42, 300.0, 200.0, 2600.0, 9500.0, 0.016, 0.28, 0.22)
	f.grains(0.55, 1.25, 150.0, 8.0, 3000.0, 10500.0, 0.028, 0.22, 0.05)
	return f.to_wav(0.88)
