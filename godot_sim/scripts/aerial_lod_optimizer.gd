class_name AerialLODOptimizer
extends Node
## ALTITUDE-ADAPTIVE GOD-MODE LOD: sheds detail that cannot be seen from the air while flying, and restores it on landing.
##   Tier 0  on foot, driving, or flying below 25 m above ground: full detail
##   Tier 1  flying 25-65 m: no grass, hydrants, street props or room interiors; hero trees -> mid trees; no SSR / volumetric fog
##   Tier 2  flying above 65 m: also no street clutter, camps or puddle / steam FX; the whole forest as 18-tri trees
## Climbing switches at the threshold, descending switches HYSTERESIS metres lower, so hovering at a boundary never flickers.
##
## managed_groups keys: living_props, detailed_interiors (hidden from tier 1), camps, post_fx (hidden at tier 2).
## hawthorne_shops, belmont_shops, night_life, park_vfx and tabor_park are accepted but stay visible: they hold storefronts
## that replace removed building shells, parked cars, lit windows and the park water, which would leave holes in the city.

signal tier_changed(tier: int)

const TIER_1_AGL := 25.0
const TIER_2_AGL := 65.0
const HYSTERESIS := 4.0
const CHECK_INTERVAL := 0.25
const HIDE_FROM_TIER := {"living_props": 1, "detailed_interiors": 1, "camps": 2, "post_fx": 2}

var current_tier: int = 0
var altitude_agl: float = 0.0

var world_data: WorldData
var player: PlayerController
var weather: WeatherLightingController
var multimesh: MultiMeshWorldBuilder
var groups: Dictionary = {}

var _tick: float = 0.0
var _hidden: Dictionary = {}            # Node -> [visible, was_processing] to restore
var _fx_suppressed: bool = false
var _fx_saved: Array[bool] = [false, false]   # [ssr, volumetric fog]
var _fx_weather: Array = []


func _ready() -> void:
	process_priority = 100               # After the weather controller, which re-enables SSR and fog whenever it updates


func setup(wd: WorldData, player_ref: PlayerController, wx_ref: WeatherLightingController, mm_ref: MultiMeshWorldBuilder, managed_groups: Dictionary) -> void:
	world_data = wd
	player = player_ref
	weather = wx_ref
	multimesh = mm_ref
	groups = managed_groups


func get_hud_lod_badge() -> String:
	return "" if current_tier == 0 else "AERIAL LOD %d" % current_tier


func _process(delta: float) -> void:
	_tick += delta
	if _tick >= CHECK_INTERVAL:
		_tick = 0.0
		update_now()
	if current_tier > 0:
		_suppress_screen_fx()            # Every frame: the running day cycle rewrites these every frame


## Evaluate the altitude immediately instead of waiting for the next check.
func update_now() -> void:
	if world_data == null or not is_instance_valid(player):
		return
	var pos := player.global_position
	altitude_agl = pos.y - world_data.sample_height(pos.x, pos.z)
	var tier := _tier_for(altitude_agl) if player.is_active and player.is_god_mode else 0
	if tier != current_tier:
		_apply_tier(tier)
	elif tier > 0:
		if is_instance_valid(multimesh):
			multimesh.refresh_aerial_lod()
		_apply_groups()


func _tier_for(agl: float) -> int:
	if agl >= TIER_2_AGL - (HYSTERESIS if current_tier == 2 else 0.0):
		return 2
	if agl >= TIER_1_AGL - (HYSTERESIS if current_tier >= 1 else 0.0):
		return 1
	return 0


func _apply_tier(tier: int) -> void:
	current_tier = tier
	if is_instance_valid(multimesh):
		multimesh.set_aerial_lod_tier(tier)
	_apply_groups()
	if tier > 0:
		_suppress_screen_fx()
	else:
		_restore_screen_fx()
	tier_changed.emit(tier)


func _apply_groups() -> void:
	for key: String in HIDE_FROM_TIER:
		var node := groups.get(key) as Node3D
		if not is_instance_valid(node):
			continue
		if current_tier >= int(HIDE_FROM_TIER[key]):
			if not _hidden.has(node):
				_hidden[node] = [node.visible, node.is_processing()]
			elif node.visible:           # Something else switched it on meanwhile
				_hidden[node][0] = true
			node.visible = false
			node.set_process(false)      # Colliders are left alone, so landing inside a walk-in is safe
		elif _hidden.has(node):
			node.visible = _hidden[node][0]
			node.set_process(_hidden[node][1])
			_hidden.erase(node)


func _weather_state() -> Array:
	return [weather.weather, weather.live_mode, weather.time_of_day, weather.day_of_year, weather.cloud_cover, weather.rain_intensity, weather.visibility_m]


func _suppress_screen_fx() -> void:
	if not is_instance_valid(weather) or weather.env == null:
		return
	var env := weather.env
	if not _fx_suppressed:
		_fx_suppressed = true
		_fx_saved = [env.ssr_enabled, env.volumetric_fog_enabled]
		_fx_weather = _weather_state()
	if env.ssr_enabled:
		env.ssr_enabled = false
	if env.volumetric_fog_enabled:
		env.volumetric_fog_enabled = false


func _restore_screen_fx() -> void:
	if not _fx_suppressed:
		return
	_fx_suppressed = false
	if not is_instance_valid(weather) or weather.env == null:
		return
	weather.env.ssr_enabled = _fx_saved[0]
	weather.env.volumetric_fog_enabled = _fx_saved[1]
	if _weather_state() != _fx_weather:  # The weather moved on while flying: let it decide again
		weather.apply_all()
