class_name AerialLODOptimizer
extends Node
## ALTITUDE-ADAPTIVE GOD-MODE LOD: sheds detail that cannot be seen from the air while flying, and restores it on landing.
##   Tier 0  on foot, driving, or flying below 25 m above ground: full detail
##   Tier 1  flying 25-65 m: no grass, hydrants, street props or room interiors; hero trees -> mid trees; no SSR / volumetric fog (preserves exponential distance perspective haze)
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
const AERIAL_FOG_DENSITY := 0.00050
const AERIAL_FOG_DAY_COLOR := Color(0.68, 0.78, 0.90)
const AERIAL_FOG_TWILIGHT_COOL := Color(0.46, 0.54, 0.74)
const AERIAL_FOG_TWILIGHT_WARM := Color(0.92, 0.58, 0.40)
const AERIAL_FOG_NIGHT_COLOR := Color(0.11, 0.16, 0.28)
const AERIAL_FOG_PERSPECTIVE_MIN := 0.48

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
var _fx_saved_ssr: bool = false
var _fx_saved_volumetric_fog: bool = false
var _fx_saved_fog_enabled: bool = false
var _fx_saved_fog_mode: Environment.FogMode = Environment.FOG_MODE_EXPONENTIAL
var _fx_saved_fog_density: float = 0.0
var _fx_saved_fog_light_color: Color = Color.WHITE
var _fx_saved_fog_aerial_perspective: float = 0.0
var _fx_base_fog_density: float = 0.0
var _fx_applied_fog_density: float = -1.0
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


func _compute_aerial_fog_color() -> Color:
	var night_f := clampf(weather.night_factor, 0.0, 1.0)
	var sunset := 0.0
	var sun_tint := AERIAL_FOG_TWILIGHT_WARM
	if is_instance_valid(weather.sun_light):
		var elev_deg := rad_to_deg(-weather.sun_light.rotation.x)
		sunset = clampf(1.0 - absf(elev_deg - 4.0) / 14.0, 0.0, 1.0)
		sun_tint = AERIAL_FOG_TWILIGHT_WARM.lerp(weather.sun_light.light_color, 0.55)
	elif night_f > 0.05 and night_f < 0.95:
		sunset = sin(night_f * PI)

	# Crisp Pacific NW daylight blue-gray, shifting to warm-cool twilight matching sun/sky, then deep night indigo
	var twilight_col := AERIAL_FOG_TWILIGHT_COOL.lerp(sun_tint, 0.52)
	var fog_col := AERIAL_FOG_DAY_COLOR.lerp(twilight_col, sunset * 0.80).lerp(AERIAL_FOG_NIGHT_COLOR, night_f)

	var overcast_f := clampf((weather.cloud_cover - 0.30) / 0.70, 0.0, 1.0)
	var rain_f := clampf(weather.rain_intensity, 0.0, 1.0)
	var vis_fog_f := pow(clampf(1.0 - inverse_lerp(350.0, 10000.0, weather.visibility_m), 0.0, 1.0), 1.55)
	if not weather.live_mode and weather.weather == WeatherLightingController.Weather.HEAVY_FOG:
		vis_fog_f = 1.0
	if overcast_f > 0.25 or vis_fog_f > 0.25 or rain_f > 0.08:
		var gray_haze := Color(0.54, 0.60, 0.68).lerp(Color(0.34, 0.40, 0.50), rain_f * 0.70)
		var mix_w := maxf(maxf(overcast_f, vis_fog_f), rain_f * 0.85) * (1.0 - night_f * 0.74)
		fog_col = fog_col.lerp(gray_haze, mix_w)

	if weather.lightning_flash > 0.001:
		fog_col = fog_col.lerp(Color(0.68, 0.82, 1.0), clampf(weather.lightning_flash, 0.0, 1.0) * 0.42)
	return fog_col


func _suppress_screen_fx() -> void:
	if not is_instance_valid(weather) or weather.env == null:
		return
	var env := weather.env
	if not _fx_suppressed:
		_fx_suppressed = true
		_fx_saved_ssr = env.ssr_enabled
		_fx_saved_volumetric_fog = env.volumetric_fog_enabled
		_fx_saved_fog_enabled = env.fog_enabled
		_fx_saved_fog_mode = env.fog_mode
		_fx_saved_fog_density = env.fog_density
		_fx_saved_fog_light_color = env.fog_light_color
		_fx_saved_fog_aerial_perspective = env.fog_aerial_perspective
		_fx_base_fog_density = env.fog_density
		_fx_applied_fog_density = -1.0
		_fx_weather = _weather_state()
	elif _fx_applied_fog_density >= 0.0 and absf(env.fog_density - _fx_applied_fog_density) > 0.000001:
		# WeatherLightingController.apply_all() refreshed ground-level fog density while flying
		_fx_base_fog_density = env.fog_density

	if env.ssr_enabled:
		env.ssr_enabled = false
	if env.volumetric_fog_enabled:
		env.volumetric_fog_enabled = false

	# Preserve crisp exponential distance perspective haze when volumetric fog is off in Tier 1/2
	if not env.fog_enabled:
		env.fog_enabled = true
	if env.fog_mode != Environment.FOG_MODE_EXPONENTIAL:
		env.fog_mode = Environment.FOG_MODE_EXPONENTIAL
	var target_density := maxf(_fx_base_fog_density, AERIAL_FOG_DENSITY)
	if absf(env.fog_density - target_density) > 0.000001:
		env.fog_density = target_density
	_fx_applied_fog_density = target_density
	var target_color := _compute_aerial_fog_color()
	if not env.fog_light_color.is_equal_approx(target_color):
		env.fog_light_color = target_color
	var target_persp := maxf(_fx_saved_fog_aerial_perspective, AERIAL_FOG_PERSPECTIVE_MIN)
	if absf(env.fog_aerial_perspective - target_persp) > 0.0001:
		env.fog_aerial_perspective = target_persp


func _restore_screen_fx() -> void:
	if not _fx_suppressed:
		return
	_fx_suppressed = false
	_fx_applied_fog_density = -1.0
	if not is_instance_valid(weather) or weather.env == null:
		return
	var env := weather.env
	env.ssr_enabled = _fx_saved_ssr
	env.volumetric_fog_enabled = _fx_saved_volumetric_fog
	env.fog_enabled = _fx_saved_fog_enabled
	env.fog_mode = _fx_saved_fog_mode
	env.fog_density = _fx_saved_fog_density
	env.fog_light_color = _fx_saved_fog_light_color
	env.fog_aerial_perspective = _fx_saved_fog_aerial_perspective
	if _weather_state() != _fx_weather:  # The weather moved on while flying: let it decide again
		weather.apply_all()
