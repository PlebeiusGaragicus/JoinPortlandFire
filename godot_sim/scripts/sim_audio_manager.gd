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
const PULSE_HZ_MIN: float = 0.35
const PULSE_HZ_MAX: float = 2.20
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
var _flashover_boost: float = 0.0
var _flashover_target: float = 0.0
var _turbulence_norm: float = 0.0
var _pulse_amp: float = 0.0
var _pulse_hz: float = 0.0
var _pulse_phase: float = 0.0
var _pulse_heard_phase: float = 0.0
var _pulse_fed: bool = false
var _steam_target: float = 0.0
var _steam_flash: float = 0.0
var _steam_was_on: bool = false
var _steam_flash_cooldown: float = 0.0
var _steam_flash_wav: AudioStreamWAV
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
	set_process(false)
	if _fire_task >= 0:   # the worker must not outlive this node
		WorkerThreadPool.wait_for_task_completion(_fire_task)
		_fire_task = -1
	_fire_loaded = false
	for clip in _fire_loops:
		var p := _fire_loops[clip] as AudioStreamPlayer
		if is_instance_valid(p):
			p.stop()
			p.stream = null
	for sp in _fire_shots:
		if is_instance_valid(sp):
			sp.stop()
			sp.stream = null
	if is_instance_valid(_inrush_player):
		_inrush_player.stop()
		_inrush_player.stream = null
	if is_instance_valid(_blast_player):
		_blast_player.stop()
		_blast_player.stream = null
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
	var is_flashover: bool = bool(vvdc.get("flashover_active", false))
	var rollover := clampf(_vvdc_num(vvdc, "rollover_intensity", 0.0), 0.0, 1.0)
	_turbulence_norm = clampf(_vvdc_num(vvdc, "turbulence", 0.0), 0.0, 1.0)
	_flashover_target = 1.0 if is_flashover else clampf(rollover * 0.72, 0.0, 1.0)

	_pulse_amp = clampf(_vvdc_num(vvdc, "pulse_amp", 0.0), 0.0, 1.0)
	_pulse_hz = clampf(_vvdc_num(vvdc, "pulse_hz", 0.5), PULSE_HZ_MIN, PULSE_HZ_MAX)
	if vvdc.has("pulse_phase"):
		_pulse_phase = fposmod(_vvdc_num(vvdc, "pulse_phase", _pulse_phase), TAU)
		_pulse_fed = true

	# Explosive water-to-steam phase conversion: fires immediately when water hits hot gases/flames
	# (high water_cooling_kw) and sustains aggressively as dense white steam billows out.
	var steam := clampf(_vvdc_num(vvdc, "steam_fraction", 0.0), 0.0, 1.0)
	var cool_kw := _vvdc_num(vvdc, "water_cooling_kw", 0.0)
	var upper_c := _vvdc_num(vvdc, "temp_upper_c", 600.0)
	var hot := smoothstep(90.0, 420.0, upper_c)
	var steam_layer := 0.0
	if steam > STEAM_MIN:
		var boiling := clampf(_vvdc_num(vvdc, "water_cooling_kw", 1500.0) / 1400.0, 0.0, 1.0)
		steam_layer = lerpf(0.45, 1.0, smoothstep(STEAM_MIN, 0.55, steam)) * lerpf(0.18, 1.0, boiling) * lerpf(0.35, 1.0, hot)
	var active_boil := smoothstep(25.0, 550.0, cool_kw) * smoothstep(105.0, 380.0, upper_c) * 0.94
	_steam_target = clampf(maxf(steam_layer, active_boil), 0.0, 1.0)


func set_fire_audio(intensity: float, dist_m: float) -> void:
	## The simple fire layer stays silent while set_fire_vvdc_audio() is describing a fire.
	super.set_fire_audio(0.0 if _vvdc_on else intensity, dist_m)


func trigger_backdraft_inrush(dist_m: float = -1.0, duration_s: float = INRUSH_CLIP_SEC) -> void:
	## Pass FireZoneDynamics.backdraft_inrush_sec as duration_s to end exactly at the ignition.
	if not _fire_bank_ready(true):
		return
	var dur := clampf(duration_s, 0.8, 3.5) if is_finite(duration_s) else INRUSH_CLIP_SEC
	_play_fire_clip(_inrush_player, "inrush", 0.5, INRUSH_CLIP_SEC / dur, dist_m)
	var near := sqrt(_fire_falloff(_shot_distance(dist_m)))
	if near > 0.15:
		trigger_haptic(0.28 * near, 0.18 * near, minf(dur * 0.75, 1.5))


func trigger_backdraft_explosion(dist_m: float = -1.0) -> void:
	if not _fire_bank_ready(true):
		return
	if is_instance_valid(_inrush_player):
		_inrush_player.stop()
	_play_fire_clip(_blast_player, "explosion", 2.2, randf_range(0.96, 1.03), dist_m)
	var near := sqrt(_fire_falloff(_shot_distance(dist_m)))   # a pressure wave is felt further off than it is loud
	trigger_haptic(0.85 * near, near, 0.95)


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
	for i in range(8):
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
	_flashover_boost = lerpf(_flashover_boost, _flashover_target, 1.0 - exp(-dt * 3.0))
	_fire_distance_gain = lerpf(_fire_distance_gain, _fire_falloff(_vvdc_dist_m), 1.0 - exp(-dt * 8.0))
	_fire_cab_mix = move_toward(_fire_cab_mix, 1.0 if engine_inside_cab else 0.0, dt * 4.0)

	# Combustion noise power follows heat release, so amplitude follows its square root
	var size := sqrt(clampf(_hrr_smooth / HRR_FULL_KW, 0.0, 1.35))
	var flashed := clampf(maxf(smoothstep(900.0, 3400.0, _hrr_smooth), _flashover_boost), 0.0, 1.0)
	var blaze := smoothstep(250.0, 1500.0, _hrr_smooth)
	var crackle := smoothstep(8.0, 70.0, _hrr_smooth)
	# Turbulent jet-engine flashover roar surges cleanly when rollover/flashover engages
	var jet_boost := 1.0 + 0.24 * _flashover_boost + 0.12 * _turbulence_norm * flashed
	fire_roar_level = clampf(size * smoothstep(90.0, 600.0, _hrr_smooth) * jet_boost, 0.0, 1.35)
	fire_crackle_level = crackle * lerpf(0.40, 1.0, blaze)

	# Breathing: outflow on the positive half of the cycle, suction on the negative half.
	# Syncs cleanly across NIST 0.35..2.20 Hz (slow pumping -> rapid 1.1..2.0 Hz pre-backdraft panting).
	if not _pulse_fed:
		_pulse_phase = fposmod(_pulse_phase + TAU * _pulse_hz * dt, TAU)
	_pulse_fed = false
	var breath_urgency := clampf((_pulse_hz - 0.65) / 1.35, 0.0, 1.0)
	var breath_target := lerpf(0.5, 1.0, smoothstep(PULSE_AMP_MIN, 0.8, _pulse_amp)) if _pulse_amp > PULSE_AMP_MIN else 0.0
	fire_breath_level = move_toward(fire_breath_level, breath_target, dt * lerpf(1.6, 3.2, breath_urgency))
	var wave := sin(_pulse_phase)
	var puff_out := pow(maxf(wave, 0.0), lerpf(1.4, 1.15, breath_urgency))
	var puff_in := pow(maxf(-wave, 0.0), lerpf(1.8, 1.35, breath_urgency))

	# First water on hot gases/flames flashes violently into superheated white steam
	_steam_flash_cooldown = maxf(0.0, _steam_flash_cooldown - dt)
	var steaming := _steam_target > 0.12
	if steaming and not _steam_was_on:
		_steam_flash = 1.0
		if _fire_loaded and _steam_flash_wav != null and _steam_flash_cooldown <= 0.0:
			_steam_flash_cooldown = 1.15
			var p_sf := _fire_shots[_fire_shot_idx]
			_fire_shot_idx = (_fire_shot_idx + 1) % _fire_shots.size()
			var sf_gain := _fire_falloff(_vvdc_dist_m) * (FIRE_CAB_GAIN if engine_inside_cab else 1.0) * clampf(_steam_target * 1.15, 0.35, 1.0)
			if sf_gain >= 0.002:
				p_sf.stream = _steam_flash_wav
				p_sf.volume_db = -1.5 + linear_to_db(sf_gain)
				p_sf.pitch_scale = randf_range(0.95, 1.08)
				p_sf.play()
	_steam_was_on = steaming
	_steam_flash = move_toward(_steam_flash, 0.0, dt * 1.05)
	fire_steam_level = lerpf(fire_steam_level, _steam_target, 1.0 - exp(-dt * (18.0 if _steam_target > fire_steam_level else 2.4)))

	# Air takes the highs with distance, cab glass and steel take nearly everything above the rumble
	var open := maxf(2500.0, OPEN_CUTOFF_HZ * exp(-_vvdc_dist_m / 70.0))
	_fire_lpf.cutoff_hz = open * pow(FIRE_CAB_CUTOFF_HZ / open, _fire_cab_mix)

	if not _fire_loaded:
		_pulse_heard_phase = _pulse_phase
		return
	var g := _fire_distance_gain * lerpf(1.0, FIRE_CAB_GAIN, _fire_cab_mix)
	# A bigger fire pulses slower and sounds deeper; jet-engine flashover roars deeply and violently
	_drive_loop(_fire_loops["crackle"], g * fire_crackle_level * (1.0 - 0.6 * blaze), FIRE_TRIM_DB["crackle"], 1.0)
	_drive_loop(_fire_loops["blaze"], g * crackle * blaze, FIRE_TRIM_DB["blaze"], 1.0)
	_drive_loop(_fire_loops["roar"], g * fire_roar_level, FIRE_TRIM_DB["roar"], lerpf(1.16, 0.84, flashed))
	_drive_loop(_fire_loops["rumble"], g * maxf(size * flashed, _flashover_boost * 0.55), FIRE_TRIM_DB["rumble"], lerpf(1.10, 0.88, flashed))
	# The floor keeps both loops running through the quiet half of each breath
	var hold := 0.0021 if fire_breath_level > 0.01 and g > 0.01 else 0.0
	var out_pitch := lerpf(0.92, 1.06, breath_urgency) + 0.12 * puff_out
	var in_pitch := lerpf(0.86, 1.14, breath_urgency) + 0.25 * puff_in
	_drive_loop(_fire_loops["breath_out"], maxf(hold, g * fire_breath_level * puff_out), FIRE_TRIM_DB["breath_out"], out_pitch)
	_drive_loop(_fire_loops["breath_in"], maxf(hold, g * fire_breath_level * puff_in * lerpf(1.0, 1.28, breath_urgency)), FIRE_TRIM_DB["breath_in"], in_pitch)
	_drive_loop(_fire_loops["steam"], g * fire_steam_level * (1.0 + 0.62 * _steam_flash), FIRE_TRIM_DB["steam"], 1.0 + 0.14 * _steam_flash)

	# Pressure reversals knock on the building: a thump as it pushes out, loose sashes chattering as it sucks in
	if fire_breath_level > 0.2:
		var vol := linear_to_db(fire_breath_level)
		if _pulse_phase < _pulse_heard_phase - PI:
			_play_fire_shot("thump", vol - 1.0, lerpf(0.94, 1.08, breath_urgency) * randf_range(0.96, 1.04), -1.0)
		elif _pulse_heard_phase < PI and _pulse_phase >= PI:
			_play_fire_shot("rattle", vol - lerpf(7.5, 4.2, breath_urgency), lerpf(0.95, 1.14, breath_urgency) * randf_range(0.96, 1.04), -1.0)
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
	## Turbulent jet-engine flashover roar: deep convective flame column + violent sheet-flame shear + entrainment howl.
	var f := Foley.new(3.5, 42)
	f.noise(0.0, 3.5, 0.0, 0.0, 48.0, 390.0, 2.55)
	f.noise(0.0, 3.5, 0.0, 0.0, 360.0, 2100.0, 0.72)
	f.noise(0.0, 3.5, 0.0, 0.0, 1850.0, 5600.0, 0.24)
	f.fold(3.0)
	f.am(2.0, 0.26)          # convective jet puffing; exact whole cycles per 3.0 s loop
	f.am(19.0 / 3.0, 0.21)
	f.am(11.0, 0.14)
	f.drive(1.24)
	return f.to_wav(0.84, true)


func _bake_fire_rumble() -> AudioStreamWAV:
	## Post-flashover freight-train sub-bass (28..112 Hz). Warm tanh drive adds punch on all speakers without clipping.
	var f := Foley.new(3.5, 43)
	f.noise(0.0, 3.5, 0.0, 0.0, 28.0, 112.0, 5.6)
	f.noise(0.0, 3.5, 0.0, 0.0, 95.0, 255.0, 0.92)
	f.fold(3.0)
	f.am(4.0 / 3.0, 0.28)
	f.am(5.0, 0.17)
	f.drive(2.10)
	return f.to_wav(0.84, true)


func _bake_fire_breath_out() -> AudioStreamWAV:
	## Dense pressurized black smoke shoved violently out of eaves, doors, and sashes
	var f := Foley.new(2.4, 44)
	f.noise(0.0, 2.4, 0.0, 0.0, 30.0, 185.0, 3.55)
	f.noise(0.0, 2.4, 0.0, 0.0, 175.0, 940.0, 0.70)
	f.fold(2.0)
	f.drive(1.18)
	return f.to_wav(0.84, true)


func _bake_fire_breath_in() -> AudioStreamWAV:
	## Pre-backdraft negative-pressure vacuum breathing hiss whistling sharply inward through door jambs & window sashes
	var f := Foley.new(2.4, 45)
	f.noise(0.0, 2.4, 0.0, 0.0, 420.0, 2150.0, 1.38)
	f.noise(0.0, 2.4, 0.0, 0.0, 2050.0, 5800.0, 0.74)
	f.noise(0.0, 2.4, 0.0, 0.0, 72.0, 240.0, 1.50)
	f.fold(2.0)
	f.drive(1.10)
	return f.to_wav(0.84, true)


func _bake_fire_steam() -> AudioStreamWAV:
	## Superheated 1700:1 knockdown steam conversion: searing pressurized hiss, rapid water-on-charcoal
	## sizzle/spit droplets, and turbulent boiling expansion rush. Also bakes one-shot _steam_flash_wav.
	var sf := Foley.new(1.42, 52)
	sf.noise(0.0, 1.34, 0.006, 0.28, 3600.0, 15000.0, 2.65)
	sf.noise(0.0, 1.20, 0.014, 0.34, 460.0, 2850.0, 1.35)
	sf.noise(0.0, 0.76, 0.010, 0.18, 92.0, 420.0, 1.25)
	sf.grains(0.008, 1.18, 360.0, 70.0, 2400.0, 11200.0, 0.0017, 1.12, 0.30)
	sf.drive(1.22)
	_steam_flash_wav = sf.to_wav(0.88)

	var f := Foley.new(2.9, 46)
	f.noise(0.0, 2.9, 0.0, 0.0, 3800.0, 14800.0, 2.20)
	f.noise(0.0, 2.9, 0.0, 0.0, 460.0, 2500.0, 0.76)
	f.noise(0.0, 2.9, 0.0, 0.0, 105.0, 420.0, 0.58)
	f.grains(0.0, 2.85, 265.0, 265.0, 2200.0, 10200.0, 0.0016, 1.02, 1.02)
	f.fold(2.5)
	f.am(5.2, 0.13)
	f.am(14.8, 0.16)
	f.drive(1.12)
	return f.to_wav(0.85, true)


func _bake_fire_thump() -> AudioStreamWAV:
	var f := Foley.new(0.75, 47)
	f.modes(0.0, [[34.0, 0.95, 0.11], [52.0, 1.0, 0.085], [88.0, 0.55, 0.05]])
	f.noise(0.0, 0.55, 0.04, 0.13, 45.0, 260.0, 1.7)
	f.drive(1.5)
	return f.to_wav(0.90)


func _bake_fire_rattle() -> AudioStreamWAV:
	## Panes chattering frantically in loose sashes as negative pressure pulls inward
	var f := Foley.new(0.60, 48)
	var t := 0.0
	while t < 0.46:
		f.modes(t, [[230.0, 0.72, 0.010], [640.0, 0.52, 0.008], [1780.0, 0.55, 0.006], [3250.0, 0.30, 0.004]],
			exp(-t / 0.16) * f.rng.randf_range(0.55, 1.0))
		t += f.rng.randf_range(0.8, 1.2) / lerpf(38.0, 20.0, t / 0.46)
	return f.to_wav(0.84)


func _bake_fire_inrush() -> AudioStreamWAV:
	## Hollywood Pre-Backdraft Vacuum Inrush Breathing Hiss: accelerating rhythmic negative-pressure suction gulps
	## with a rising-pitch door-jamb vacuum whistle rushing into the compartment right up to ignition,
	## layered with dry timber creaking & thermal glass stress ticks!
	var f := Foley.new(INRUSH_CLIP_SEC, 49)
	# Layered negative-pressure gravity current: low cavity suction -> midrange whoosh -> razor door-gap vacuum hiss
	f.noise(0.0, INRUSH_CLIP_SEC, 0.72, 0.0, 36.0, 240.0, 2.45)
	f.noise(0.08, INRUSH_CLIP_SEC - 0.08, 1.12, 0.0, 240.0, 1350.0, 1.85)
	f.noise(0.28, INRUSH_CLIP_SEC - 0.28, 1.18, 0.0, 1050.0, 4600.0, 1.72)
	f.noise(0.52, INRUSH_CLIP_SEC - 0.52, 1.05, 0.0, 3400.0, 8800.0, 0.85)

	# Accelerate rhythmic NIST vacuum gulps (1.55 Hz -> 3.55 Hz) + rising door-gap whistle -> eerie apex catch!
	var sr_f := float(Foley.SR)
	var n := f.b.size()
	var wh_ph := 0.0
	for i in range(n):
		var t := float(i) / sr_f
		var u := float(i) / float(n)
		var gulp := 0.5 - 0.5 * cos(TAU * (1.55 * t + 0.56 * t * t))
		var surge := lerpf(0.30 + 0.70 * gulp, 1.0, smoothstep(0.72, 0.96, u))
		var ramp := 0.16 + 0.84 * pow(u, 1.42)
		# Hair-raising split-second vacuum catch in the final ~24 ms right before the blast detonates
		var apex_catch := 1.0 - 0.55 * smoothstep(0.975, 0.998, u)
		# Rising air-gap vacuum whistle (620 Hz -> 2550 Hz) as intake velocity spikes
		var wh_hz := 620.0 * pow(2550.0 / 620.0, pow(u, 1.35))
		wh_ph = fmod(wh_ph + TAU * wh_hz / sr_f, TAU)
		var whistle := (sin(wh_ph) * 0.72 + sin(wh_ph * 2.0) * 0.22) * pow(u, 1.65) * 0.22 * surge
		f.b[i] = (f.b[i] * ramp * surge + whistle) * apex_catch

	# Structural framing creak / dry timber groan under violent negative pressure
	var creak_times := [0.22, 0.68, 1.12, 1.46]
	for ct: float in creak_times:
		var c_dur := 0.24
		var c_i0 := roundi(ct * sr_f)
		var c_n := mini(roundi(c_dur * sr_f), n - c_i0)
		var ph := 0.0
		for k in range(c_n):
			var ku := float(k) / float(maxi(1, c_n))
			var env := sin(PI * ku) * (0.35 + 0.65 * (ct / INRUSH_CLIP_SEC))
			var hz := lerpf(240.0, 760.0, ku) * (1.0 + 0.08 * sin(TAU * 28.0 * ku))
			ph = fmod(ph + TAU * hz / sr_f, TAU)
			f.b[c_i0 + k] += (sin(ph) * 0.42 + sin(ph * 2.0) * 0.24 + sin(ph * 3.0) * 0.14) * env * 0.24

	# Accelerating high-frequency thermal glass stress ticks & sash chatter right up to ignition
	f.grains(0.18, INRUSH_CLIP_SEC - 0.22, 9.0, 50.0, 2400.0, 7800.0, 0.0045, 0.14, 0.54)
	f.grains(0.95, INRUSH_CLIP_SEC - 0.98, 14.0, 44.0, 520.0, 1950.0, 0.007, 0.16, 0.46)

	f.drive(1.16)
	return f.to_wav(0.92)


func _bake_fire_explosion() -> AudioStreamWAV:
	## Hollywood Backdraft Deflagration Boom (4.85 s, tanh soft-limited):
	##   1. Razor-sharp transient overpressure ignition crack (0.00-0.15 s)
	##   2. Cinema 28-65 Hz chest-thumping sub-bass shockwave (exponential 65 -> 28 Hz sweep + resonant cavity modes)
	##   3. Mid-range turbulent incandescent fireball jet & venting roar
	##   4. Heavy structural timber crackle & stud/joist fractures under overpressure
	##   5. Violent multi-pane window blowout + cascading glass shard shatter & trailing ember rain
	var f := Foley.new(4.85, 50)
	var sr_f := float(Foley.SR)
	var n := f.b.size()

	# Layer 1: Razor-sharp overpressure transient crack & structural wall slap
	f.noise(0.0, 0.15, 0.0003, 0.019, 280.0, 9800.0, 2.75)
	f.modes(0.0, [[175.0, 0.98, 0.030], [420.0, 0.74, 0.018], [960.0, 0.48, 0.011]], 1.28)

	# Layer 2: Cinema 28-65 Hz sub-bass deflagration boom (65 -> 28 Hz sweep + warm 2nd harmonic + resonant modes)
	var sub_n := mini(roundi(1.35 * sr_f), n)
	var sub_ph := 0.0
	for i in range(sub_n):
		var t := float(i) / sr_f
		var hz := lerpf(28.0, 65.0, exp(-t * 5.2))
		sub_ph = fmod(sub_ph + TAU * hz / sr_f, TAU)
		var env := minf(1.0, t / 0.002) * exp(-t * 3.1)
		f.b[i] += (sin(sub_ph) * 1.58 + sin(sub_ph * 2.0) * 0.48 + sin(sub_ph * 3.0) * 0.14) * env
	f.modes(0.0, [[29.0, 1.65, 0.50], [39.0, 1.45, 0.38], [51.0, 1.15, 0.27], [63.0, 0.88, 0.18]], 1.28)
	f.noise(0.0, 1.65, 0.002, 0.28, 28.0, 145.0, 6.5)

	# Layer 3: Mid-range turbulent fireball whoosh & incandescent flame-tongue venting roar
	f.noise(0.04, 3.4, 0.075, 0.70, 78.0, 680.0, 3.65)
	f.noise(0.06, 2.7, 0.095, 0.50, 500.0, 3200.0, 1.22)
	f.noise(0.08, 2.0, 0.12, 0.38, 1450.0, 5400.0, 0.46)
	# Organic fireball billowing modulation on the first 3.5 s
	var billow_n := mini(roundi(3.5 * sr_f), n)
	for i in range(roundi(0.10 * sr_f), billow_n):
		var t := float(i) / sr_f
		f.b[i] *= 0.86 + 0.14 * sin(TAU * 4.3 * t) + 0.08 * sin(TAU * 10.7 * t)
	f.drive(1.36)

	# Layer 4: Structural framing crackle, joist snaps & violent window glass blowout + cascading shard shatter
	f.grains(0.08, 1.85, 28.0, 8.0, 155.0, 890.0, 0.016, 0.52, 0.16)
	f.grains(0.03, 0.48, 300.0, 200.0, 2200.0, 10200.0, 0.018, 0.30, 0.24)
	f.grains(0.46, 2.65, 155.0, 8.5, 2650.0, 11200.0, 0.031, 0.25, 0.06)
	f.grains(0.55, 3.45, 34.0, 3.5, 145.0, 880.0, 0.014, 0.42, 0.09)
	f.grains(0.85, 3.80, 100.0, 10.0, 1800.0, 7800.0, 0.0028, 0.24, 0.04)
	f.drive(1.06)
	return f.to_wav(0.92)


func _bake_fire_glass_pop() -> AudioStreamWAV:
	## Thermal Window Failure: crisp high-frequency tempered glass stress crack + rapid fracture-web
	## crazing + blowout burst + cascading sparkling tinkling shard shatter rain.
	var f := Foley.new(2.15, 51)
	# Initial thermal fracture snap & stressed pane ring
	f.modes(0.0, [[1680.0, 0.95, 0.006], [3550.0, 0.88, 0.005], [5900.0, 0.55, 0.004], [380.0, 0.65, 0.014]])
	f.noise(0.0, 0.055, 0.0003, 0.0055, 1800.0, 13200.0, 2.4)
	# Rapid thermal micro-crazing web snapping across tempered pane
	f.grains(0.010, 0.105, 175.0, 75.0, 2400.0, 8400.0, 0.0032, 0.62, 0.28)
	# Pane lets go under compartment overpressure
	f.noise(0.125, 0.14, 0.001, 0.025, 340.0, 1800.0, 0.55)
	f.noise(0.125, 0.13, 0.0008, 0.022, 2800.0, 12800.0, 1.05)
	f.grains(0.125, 0.42, 330.0, 200.0, 2600.0, 11400.0, 0.018, 0.32, 0.24)
	# Cascading tinkling shards hitting porch/asphalt with natural glittering tail
	f.grains(0.50, 1.48, 170.0, 7.0, 3100.0, 11800.0, 0.032, 0.26, 0.05)
	return f.to_wav(0.89)
