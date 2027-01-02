class_name WeatherLightingController
extends Node3D
## NEON-LIVING-CITY-ATMOSPHERE AAA Metal 4.0 Lighting, Procedural Pacific NW Sky, Unified Wind Field & Live Portland Weather:
##   - Physical Pacific NW Sky Shader (Cascade golden-hour sunset w/ cool Mt. Tabor shadow fill, crisp PNW morning mist,
##     classic Portland overcast drizzle w/ vivid brick/cedar chroma, cinematic rainy night Code-3 deep indigo sky)
##   - Unified Portland Wind & Gust Vector Field (`get_live_wind_vector() -> Vector3`, m/s) coupling smoke plumes,
##     embers, rain slant, cloud drift & tree sway under prevailing SW/W marine or Gorge East Wind presets
##   - True Astronomical Portland Sun (45.51°N) driven by calendar day_of_year & time_of_day
##   - Realistic Pacific NW Thunderstorm Double-Strike Sheet Lightning (zero extra lights!) + rolling thunder signal
##   - Smooth Shift Clock (live / shift_12x / manual) working in harmony with FirehouseLifeAndUI
##   - Pop-Free Dynamically Pooled Warm Sodium-Amber Streetlamps vs Cool LED Crosswalk Pools
##   - Apple M2 Metal 4.0 60-FPS OPT-5 Preserved (ssil_enabled = false, volumetric fog off in crisp midday,
##     2-split medium sun shadows, dark lights hidden via visible=false, 100% compatible w/ cinematic_post_fx & night_city_atmosphere!)

signal lightning_struck(distance_m: float)
signal shift_time_mode_changed(mode: String)

enum Weather { CLEAR, OVERCAST, RAIN, HEAVY_FOG }

const PORTLAND_LAT_DEG := 45.51064
const PORTLAND_LON_DEG := -122.62234
const SHIFT_12X_HOURS_PER_SEC := 12.0 / 3600.0
const LIGHTNING_RAIN_THRESHOLD := 0.55
const LIGHTNING_INTERVAL_MIN_SEC := 12.0
const LIGHTNING_INTERVAL_MAX_SEC := 28.0
const LIGHTNING_PRIMARY_SEC := 0.08
const LIGHTNING_DIM_END_SEC := 0.14
const LIGHTNING_SECONDARY_END_SEC := 0.28
const LIGHTNING_TOTAL_SEC := 0.68
const BASE_MOON_COLOR := Color(0.54, 0.69, 0.98)

## Hollywood Pacific Northwest signature atmosphere presets (invokable via `apply_atmosphere_preset()`).
const ATMOSPHERE_PRESETS: Dictionary = {
	"pnw_morning_mist": {
		"time_of_day": 7.45,
		"weather": Weather.CLEAR,
		"cloud_cover": 0.34,
		"rain_intensity": 0.0,
		"visibility_m": 2600.0,
		"wind_regime": "morning_calm",
		"wind_speed_mph": 3.2,
		"wind_gust_mph": 5.0,
		"wind_dir_deg": 195.0,
	},
	"cascade_golden_sunset": {
		"time_of_day": 18.85,
		"weather": Weather.CLEAR,
		"cloud_cover": 0.26,
		"rain_intensity": 0.0,
		"visibility_m": 17500.0,
		"wind_regime": "west_marine_breeze",
		"wind_speed_mph": 8.5,
		"wind_gust_mph": 13.5,
		"wind_dir_deg": 275.0,
	},
	"portland_overcast_drizzle": {
		"time_of_day": 13.8,
		"weather": Weather.OVERCAST,
		"cloud_cover": 0.88,
		"rain_intensity": 0.22,
		"visibility_m": 6800.0,
		"wind_regime": "prevailing_marine",
		"wind_speed_mph": 9.5,
		"wind_gust_mph": 15.5,
		"wind_dir_deg": 215.0,
	},
	"rainy_night_code3": {
		"time_of_day": 21.8,
		"weather": Weather.RAIN,
		"cloud_cover": 0.92,
		"rain_intensity": 0.78,
		"visibility_m": 4400.0,
		"wind_regime": "winter_storm_sw",
		"wind_speed_mph": 14.5,
		"wind_gust_mph": 24.5,
		"wind_dir_deg": 205.0,
	},
	"gorge_east_wind": {
		"time_of_day": 16.4,
		"weather": Weather.CLEAR,
		"cloud_cover": 0.18,
		"rain_intensity": 0.0,
		"visibility_m": 19000.0,
		"wind_regime": "gorge_east_wind",
		"wind_speed_mph": 20.0,
		"wind_gust_mph": 32.0,
		"wind_dir_deg": 82.0,
	},
}

## Major Eastside Portland intersections where PBOT upgraded overhead signals/crosswalks to cool 4400K LEDs
## contrasting against classic warm 2400K-2700K sodium-amber residential & mid-block streetlamps.
const _LED_CROSSWALK_NODES: Array = [
	Vector2(-38.0, -157.0),   # SE Chavez & Hawthorne
	Vector2(-41.0, -650.0),   # SE Chavez & Belmont
	Vector2(-28.0,  650.0),   # SE Chavez & Division
	Vector2(-235.0, -157.5),  # SE 37th & Hawthorne (Bagdad / Powell's crosswalk)
	Vector2(-300.0, -645.0),  # SE 34th & Belmont
	Vector2(-240.0,  650.5),  # SE 34th & Division
	Vector2(-36.5,   -5.0),   # Station 9 / SE Chavez apparatus crossing
]

var time_of_day: float = 15.2
var auto_time_cycle: bool = false
var time_speed: float = 0.25
var shift_time_mode: String = "manual"   # "live", "shift_12x", or "manual"
var weather: Weather = Weather.CLEAR
var night_factor: float = 0.0
var road_wetness: float = 0.16

# Continuous live Pacific NW weather state
var cloud_cover: float = 0.28
var rain_intensity: float = 0.0
var wind_speed_mph: float = 5.0
var wind_gust_mph: float = 8.5
var wind_dir_deg: float = 215.0
var wind_regime: String = "prevailing_marine"
var visibility_m: float = 16000.0
var day_of_year: int = 140   # Default mid-May for crisp daylight captures; synced to real date in live mode!
var live_mode: bool = false
var live_summary: String = ""
var active_atmosphere_preset: String = ""
var _live_condition_text: String = ""
var _live_temp_f: float = 58.0

# Lunar phase override (< 0.0 = automatic real 29.53-day synodic cycle from day_of_year; 0..1 = explicit)
var moon_phase: float = -1.0

# Pacific NW Storm Sheet-Lightning state
var lightning_enabled: bool = true
var lightning_flash: float = 0.0
var last_lightning_distance_m: float = 0.0
var _lightning_active: bool = false
var _lightning_elapsed: float = 0.0
var _lightning_countdown: float = 0.0
var _lightning_peak_scale: float = 1.0
var _lightning_dir: Vector2 = Vector2(-0.78, -0.32)

# Base lighting values cached by apply_all() so storm lightning pulses never drift base state
var _base_moon_energy: float = 0.0
var _base_ambient_energy: float = 0.86
var _base_fog_light_color: Color = Color(0.66, 0.79, 0.94)

# Wind-gust turbulence & shift clock smoothing state
var current_wind_gust_mph: float = 5.0
var live_wind_vector: Vector3 = Vector3(1.28, 0.0, -1.83)
var _gust_time: float = 0.0
var _gust_tick: float = 0.0
var _shift_apply_accum: float = 0.0
var _last_processed_tod: float = 15.2
var _external_clock_cooldown: float = 0.0

# Cached foliage-wind subset of wet_terrain_shaders so trees sway in the exact same Portland wind field
var _foliage_wind_mats: Array[ShaderMaterial] = []
var _foliage_cache_src_count: int = -1
var _last_foliage_wind_strength: float = -1.0
var _last_foliage_wind_dir: Vector2 = Vector2.ZERO

var sun_light: DirectionalLight3D
var moon_light: DirectionalLight3D
var world_env: WorldEnvironment
var env: Environment
var sky_mat: ShaderMaterial
var rain_particles: GPUParticles3D
var _rain_pmat: ParticleProcessMaterial
var _rain_streak_mat: StandardMaterial3D

var wet_road_materials: Array[StandardMaterial3D] = []
var wet_terrain_shaders: Array[ShaderMaterial] = []
var interior_lights: Array[Light3D] = []
var pooled_streetlights: Array[SpotLight3D] = []
var pbot_light_positions: Array = []   # [[x, y, z, yaw], ...]
var follow_camera_node: Node3D = null
var _pool_tick: float = 0.0
var _wind_offset: Vector2 = Vector2.ZERO

# V13-A5 Epsilon state guard for apply_all() + zero-allocation streetlight pool scratch buffers
var _has_applied_once: bool = false
var _applied_tod: float = -999.0
var _applied_doy: int = -1
var _applied_weather: int = -1
var _applied_live_mode: bool = false
var _applied_cloud_cover: float = -1.0
var _applied_rain_intensity: float = -1.0
var _applied_wind_speed: float = -1.0
var _applied_wind_gust: float = -1.0
var _applied_wind_dir: float = -999.0
var _applied_wind_regime: String = ""
var _applied_preset: String = ""
var _applied_visibility_m: float = -1.0
var _applied_moon_phase: float = -999.0
var _applied_road_wetness: float = -1.0
var _applied_wet_mat_count: int = -1
var _applied_wet_sh_count: int = -1
var _applied_int_light_count: int = -1
var _applied_ssr_enabled: bool = false
var _applied_vf_enabled: bool = false
var _applied_fog_density: float = -1.0
var apply_all_run_count: int = 0
var apply_all_skip_count: int = 0

var _pool_top_d2: PackedFloat32Array = PackedFloat32Array()
var _pool_top_idx: PackedInt32Array = PackedInt32Array()
var _last_pool_cam_pos: Vector3 = Vector3(1e9, 0.0, 1e9)
var _last_pool_energy: float = -1.0
var _pool_was_zero: bool = false

const _P_WETNESS: StringName = &"wetness"
const _P_WIND_OFFSET: StringName = &"wind_offset"
const _P_WIND_STRENGTH: StringName = &"wind_strength"
const _P_WIND_SPEED: StringName = &"wind_speed"
const _P_WIND_DIR: StringName = &"wind_direction"
const _M_WET_KIND: StringName = &"wet_kind"
const _M_DRY_ALBEDO: StringName = &"dry_albedo"


func _ready() -> void:
	_build_sky_and_environment()
	_build_sun_and_moon()
	_build_rain_system()
	_build_streetlight_pool()
	_last_processed_tod = time_of_day
	_update_wind_and_rain_gusts(0.0, true)
	apply_all()


func _build_sky_and_environment() -> void:
	world_env = WorldEnvironment.new()
	world_env.name = "WorldEnvironment"
	env = Environment.new()
	env.background_mode = Environment.BG_SKY

	var sky := Sky.new()
	var sky_shader := load("res://shaders/portland_sky_aaa.gdshader") as Shader
	if sky_shader:
		sky_mat = ShaderMaterial.new()
		sky_mat.shader = sky_shader
		sky_mat.set_shader_parameter("cloud_cover", cloud_cover)
		sky_mat.set_shader_parameter("rain_intensity", rain_intensity)
		sky_mat.set_shader_parameter("wind_offset", _wind_offset)
		sky_mat.set_shader_parameter("lightning_flash", 0.0)
		sky_mat.set_shader_parameter("lightning_dir", _lightning_dir)
		sky_mat.set_shader_parameter("moon_phase", get_moon_phase())
		sky.sky_material = sky_mat
	else:
		push_warning("Missing portland_sky_aaa.gdshader; falling back to ProceduralSkyMaterial")
		sky.sky_material = ProceduralSkyMaterial.new()
	sky.radiance_size = Sky.RADIANCE_SIZE_256
	sky.process_mode = Sky.PROCESS_MODE_INCREMENTAL
	env.sky = sky

	env.ambient_light_source = Environment.AMBIENT_SOURCE_SKY
	env.ambient_light_sky_contribution = 0.90
	env.reflected_light_source = Environment.REFLECTION_SOURCE_SKY

	# Calibrated AAA Filmic Post-Processing (V15-C4 + cinematic_post_fx.gd handshake preserved!)
	env.tonemap_mode = Environment.TONE_MAPPER_ACES
	env.tonemap_exposure = 0.92
	env.tonemap_white = 7.5
	env.adjustment_enabled = true
	env.adjustment_contrast = 1.08
	env.adjustment_saturation = 1.13

	var _is_web := OS.has_feature("web")
	env.ssao_enabled = not _is_web
	env.ssao_radius = 1.05
	env.ssao_intensity = 1.68
	env.ssil_enabled = false
	env.ssr_enabled = false
	env.ssr_max_steps = 28
	env.ssr_fade_in = 0.08
	env.ssr_fade_out = 2.4
	env.ssr_depth_tolerance = 0.25

	env.glow_enabled = true
	env.glow_normalized = false
	env.glow_intensity = 0.32
	env.glow_strength = 0.68
	env.glow_bloom = 0.05
	env.glow_hdr_threshold = 2.05
	env.glow_blend_mode = Environment.GLOW_BLEND_MODE_SOFTLIGHT

	# Subtle realistic Pacific NW misty aerial perspective toward Mt. Tabor & West Hills (zero milkiness close up!)
	env.fog_enabled = true
	env.fog_mode = Environment.FOG_MODE_EXPONENTIAL
	env.fog_density = 0.000058
	env.fog_aerial_perspective = 0.56
	env.fog_sun_scatter = 0.22
	env.fog_light_color = Color(0.64, 0.78, 0.92)
	env.volumetric_fog_enabled = false
	env.volumetric_fog_density = 0.0010
	env.volumetric_fog_albedo = Color(0.80, 0.85, 0.90)
	env.volumetric_fog_gi_inject = 0.45
	env.volumetric_fog_anisotropy = 0.62
	env.volumetric_fog_length = 115.0
	env.volumetric_fog_detail_spread = 2.0

	world_env.environment = env
	add_child(world_env)


func _build_sun_and_moon() -> void:
	sun_light = DirectionalLight3D.new()
	sun_light.name = "Sun_Directional"
	sun_light.shadow_enabled = true
	sun_light.shadow_bias = 0.025
	sun_light.shadow_normal_bias = 1.05
	sun_light.directional_shadow_mode = DirectionalLight3D.SHADOW_ORTHOGONAL if OS.has_feature("web") else DirectionalLight3D.SHADOW_PARALLEL_2_SPLITS
	sun_light.directional_shadow_max_distance = 55.0 if OS.has_feature("web") else 95.0
	sun_light.directional_shadow_split_1 = 0.16
	sun_light.directional_shadow_split_2 = 0.35
	sun_light.directional_shadow_split_3 = 0.65
	sun_light.directional_shadow_blend_splits = false
	sun_light.light_angular_distance = 0.65
	sun_light.sky_mode = DirectionalLight3D.SKY_MODE_LIGHT_AND_SKY
	add_child(sun_light)

	moon_light = DirectionalLight3D.new()
	moon_light.name = "Moon_Directional"
	moon_light.shadow_enabled = false
	moon_light.light_color = BASE_MOON_COLOR
	moon_light.light_energy = 0.0
	moon_light.rotation_degrees = Vector3(-42.0, 35.0, 0.0)
	moon_light.sky_mode = DirectionalLight3D.SKY_MODE_LIGHT_ONLY
	add_child(moon_light)


func _build_rain_system() -> void:
	rain_particles = GPUParticles3D.new()
	rain_particles.name = "PNW_Rain_Curtain"
	rain_particles.layers = 8   # Layer 8 (visible in main cams, excluded from Mirror SubViewports for 60 FPS!)
	rain_particles.amount = 2600
	rain_particles.lifetime = 0.68
	rain_particles.visibility_aabb = AABB(Vector3(-42, -25, -42), Vector3(84, 52, 84))
	rain_particles.emitting = false

	_rain_pmat = ParticleProcessMaterial.new()
	_rain_pmat.emission_shape = ParticleProcessMaterial.EMISSION_SHAPE_BOX
	_rain_pmat.emission_box_extents = Vector3(26.0, 2.0, 26.0)
	_rain_pmat.particle_flag_align_y = true
	_rain_pmat.direction = Vector3(0.08, -1.0, 0.04).normalized()
	_rain_pmat.spread = 2.8
	_rain_pmat.initial_velocity_min = 21.0
	_rain_pmat.initial_velocity_max = 26.0
	_rain_pmat.gravity = Vector3(0.0, -9.8, 0.0)
	_rain_pmat.turbulence_enabled = true
	_rain_pmat.turbulence_noise_strength = 0.55
	_rain_pmat.turbulence_noise_scale = 3.8
	_rain_pmat.turbulence_noise_speed = Vector3(0.85, 0.15, 0.85)
	_rain_pmat.turbulence_noise_speed_random = 0.25
	_rain_pmat.turbulence_influence_min = 0.02
	_rain_pmat.turbulence_influence_max = 0.08
	rain_particles.process_material = _rain_pmat

	var streak := BoxMesh.new()
	streak.size = Vector3(0.0036, 0.54, 0.0036)
	_rain_streak_mat = StandardMaterial3D.new()
	_rain_streak_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	_rain_streak_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	_rain_streak_mat.albedo_color = Color(0.74, 0.82, 0.92, 0.15)
	streak.material = _rain_streak_mat
	rain_particles.draw_pass_1 = streak
	add_child(rain_particles)


func _build_streetlight_pool() -> void:
	## Pool of 10 real downward-aimed PBOT LED / classic Portland sodium Cobra-Head SpotLights
	## dynamically recycled onto the nearest official Portland streetlights around the active camera at dusk/night!
	for i in range(10):
		var sl := SpotLight3D.new()
		sl.name = "PBOT_LED_Pool_%d" % i
		sl.rotation_degrees = Vector3(-90.0, 0.0, 0.0)
		# Blend crisp 3400K modern Portland LED with occasional warmer 2700K sodium-amber arterial poles
		sl.light_color = Color(1.0, 0.80, 0.54) if (i % 3 == 0) else Color(1.0, 0.88, 0.70)
		sl.light_energy = 0.0
		sl.spot_range = 24.0
		sl.spot_angle = 58.0
		sl.spot_attenuation = 1.25
		sl.shadow_enabled = false
		sl.visible = false           # until _update_streetlight_pool() lights it
		add_child(sl)
		pooled_streetlights.append(sl)
	_pool_top_d2.resize(pooled_streetlights.size())
	_pool_top_idx.resize(pooled_streetlights.size())


func set_pbot_streetlights(coords: Array) -> void:
	pbot_light_positions = coords


func add_station9_practical_lights(st9_z0: float, _chavez_x: float) -> void:
	var interior_specs := [
		["Bay1_Front", Vector3(-13.5, st9_z0 + 5.2, -4.55), Color(1.0, 0.80, 0.52), 4.4, 24.0],
		["Bay1_Rear",  Vector3(-4.5,  st9_z0 + 5.2, -4.55), Color(1.0, 0.82, 0.56), 3.8, 22.0],
		["Bay2_Light", Vector3(-11.0, st9_z0 + 5.2, -10.3), Color(1.0, 0.80, 0.52), 3.8, 22.0],
		["Watch_Off",  Vector3(-21.2, st9_z0 + 3.2, 3.8),   Color(1.0, 0.84, 0.60), 3.2, 16.0],
		["Dayroom_F1", Vector3(-8.0,  st9_z0 + 3.2, 4.4),   Color(1.0, 0.82, 0.58), 3.2, 16.0],
		["Gym_F1",     Vector3(0.5,   st9_z0 + 3.2, 4.4),   Color(0.98, 0.94, 0.84), 2.8, 14.0],
		["Captain_F2", Vector3(-22.0, st9_z0 + 6.9, 3.8),   Color(1.0, 0.82, 0.56), 3.2, 16.0],
		["Bunks_F2",   Vector3(-11.0, st9_z0 + 6.9, 3.8),   Color(1.0, 0.82, 0.56), 3.4, 18.0],
		["Canopy",     Vector3(-21.5, st9_z0 + 3.2, -2.0),  Color(1.0, 0.78, 0.48), 3.2, 16.0],
	]
	for sp in interior_specs:
		var l := OmniLight3D.new()
		var light_tag: String = String(sp[0])
		var is_bay_or_canopy := ("Bay" in light_tag or light_tag == "Canopy")
		l.name = "IntLight_" + light_tag
		l.position = sp[1]
		l.light_color = sp[2]
		l.light_energy = sp[3]
		l.omni_range = sp[4]
		l.omni_attenuation = 1.35
		l.light_volumetric_fog_energy = 2.4
		l.shadow_enabled = false
		l.distance_fade_enabled = true
		l.distance_fade_begin = 34.0 if is_bay_or_canopy else 26.0
		l.distance_fade_length = 14.0 if is_bay_or_canopy else 12.0
		add_child(l)
		interior_lights.append(l)


func register_wet_materials_in_tree(root: Node) -> void:
	if root is MeshInstance3D:
		var mi := root as MeshInstance3D
		if mi.mesh:
			for s in range(mi.mesh.get_surface_count()):
				var mat := mi.get_active_material(s)
				if mat is StandardMaterial3D:
					var sm := mat as StandardMaterial3D
					var nm := sm.resource_name.to_lower()
					var mnm := mi.name.to_lower()
					var is_asphalt := ("asphalt" in nm or "road_" in nm)
					var is_concrete := ("apron" in nm or "concrete" in nm or "sidewalk" in nm or "curb" in nm or "apron" in mnm or "sidewalk" in mnm)
					if is_asphalt or is_concrete:
						var dup := sm.duplicate() as StandardMaterial3D
						dup.set_meta("wet_kind", "asphalt" if is_asphalt else "concrete")
						dup.set_meta("dry_albedo", dup.albedo_color)
						mi.set_surface_override_material(s, dup)
						wet_road_materials.append(dup)
	for c in root.get_children():
		register_wet_materials_in_tree(c)


func set_time_of_day(hours: float) -> void:
	live_mode = false
	active_atmosphere_preset = ""
	if shift_time_mode == "live":
		shift_time_mode = "manual"
	live_summary = ""
	_live_condition_text = ""
	time_of_day = fposmod(hours, 24.0)
	_last_processed_tod = time_of_day
	apply_all()


func set_time(hours: float) -> void:
	set_time_of_day(hours)


func get_atmosphere_preset_names() -> PackedStringArray:
	return PackedStringArray([
		"pnw_morning_mist",
		"cascade_golden_sunset",
		"portland_overcast_drizzle",
		"rainy_night_code3",
		"gorge_east_wind",
	])


func apply_atmosphere_preset(preset_name: String) -> bool:
	## Applies a curated Hollywood Pacific NW sky/weather/wind preset:
	## "pnw_morning_mist", "cascade_golden_sunset", "portland_overcast_drizzle",
	## "rainy_night_code3", or "gorge_east_wind".
	var key := preset_name.strip_edges().to_lower()
	if not ATMOSPHERE_PRESETS.has(key):
		return false
	var p: Dictionary = ATMOSPHERE_PRESETS[key]
	live_mode = false
	if shift_time_mode == "live":
		shift_time_mode = "manual"
	live_summary = ""
	_live_condition_text = ""
	active_atmosphere_preset = key
	time_of_day = fposmod(float(p["time_of_day"]), 24.0)
	_last_processed_tod = time_of_day
	weather = int(p["weather"]) as Weather
	cloud_cover = clampf(float(p["cloud_cover"]), 0.0, 1.0)
	rain_intensity = clampf(float(p["rain_intensity"]), 0.0, 1.0)
	visibility_m = clampf(float(p["visibility_m"]), 100.0, 40000.0)
	wind_regime = String(p["wind_regime"])
	wind_speed_mph = maxf(float(p["wind_speed_mph"]), 0.0)
	wind_gust_mph = maxf(float(p["wind_gust_mph"]), wind_speed_mph)
	wind_dir_deg = fposmod(float(p["wind_dir_deg"]), 360.0)
	if rain_intensity >= LIGHTNING_RAIN_THRESHOLD and _lightning_countdown <= 0.0:
		_lightning_countdown = randf_range(LIGHTNING_INTERVAL_MIN_SEC, LIGHTNING_INTERVAL_MAX_SEC)
	elif rain_intensity < LIGHTNING_RAIN_THRESHOLD:
		_lightning_countdown = 0.0
	_update_wind_and_rain_gusts(0.0, true)
	apply_all(true)
	return true


func set_wind_preset(preset_name: String) -> void:
	## Applies an authentic Portland wind regime ("prevailing_marine", "west_marine_breeze",
	## "gorge_east_wind", "winter_storm_sw", "morning_calm") across rain, clouds, smoke & foliage.
	var key := preset_name.strip_edges().to_lower()
	if not LivePortlandWeather.WIND_PRESETS.has(key):
		key = "prevailing_marine"
	var p: Dictionary = LivePortlandWeather.WIND_PRESETS[key]
	wind_regime = key
	wind_dir_deg = float(p["dir_deg"])
	wind_speed_mph = float(p["speed_mph"])
	wind_gust_mph = float(p["gust_mph"])
	_update_wind_and_rain_gusts(0.0, true)
	_sync_foliage_wind(true)
	apply_all()


func get_live_wind_vector() -> Vector3:
	## Unified physically coherent Portland 3D wind + turbulent gust vector (m/s, world space,
	## blowing TOWARDS direction: +X=East, -Z=North, +Y=Up). Combines live weather or prevailing
	## SW/W marine & Gorge East Wind presets with smooth layered sine/Perlin gust envelopes so
	## fire smoke plumes, embers, rain slant, cloud drift & tree sway share one consistent wind!
	live_wind_vector = LivePortlandWeather.compute_portland_wind_vector(
		wind_speed_mph, wind_dir_deg, wind_gust_mph, rain_intensity, _gust_time, wind_regime
	)
	var horiz_mps := Vector2(live_wind_vector.x, live_wind_vector.z).length()
	current_wind_gust_mph = horiz_mps / LivePortlandWeather.MPH_TO_MPS
	return live_wind_vector


func get_wind_direction_xz() -> Vector2:
	var wv := get_live_wind_vector()
	var hz := Vector2(wv.x, wv.z)
	if hz.length_squared() > 0.0001:
		return hz.normalized()
	return _get_wind_blow_xz()


func set_shift_time_mode(mode: String) -> void:
	## Clean shift-clock mode selector ("live", "shift_12x", "manual") designed to work
	## seamlessly in harmony with FirehouseLifeAndUI without fighting time_of_day updates.
	var norm := mode.strip_edges().to_lower()
	if norm != "live" and norm != "shift_12x" and norm != "manual":
		return
	var changed := (shift_time_mode != norm)
	shift_time_mode = norm
	auto_time_cycle = false
	match shift_time_mode:
		"live":
			live_mode = true
		"shift_12x":
			live_mode = false
			_shift_apply_accum = 0.0
		"manual":
			live_mode = false
	_last_processed_tod = time_of_day
	if changed:
		shift_time_mode_changed.emit(shift_time_mode)


func get_shift_time_mode() -> String:
	if live_mode and shift_time_mode != "live":
		return "live"
	return shift_time_mode


func advance_time_hours(delta_hours: float) -> float:
	## Smoothly advances time_of_day by delta_hours (handling midnight day_of_year rollover),
	## drifts clouds naturally with Portland wind, and updates sun elevation & streetlight pools without popping.
	if is_zero_approx(delta_hours):
		return time_of_day
	var raw_h := time_of_day + delta_hours
	var day_delta := int(floor(raw_h / 24.0))
	if day_delta != 0:
		day_of_year = posmod((day_of_year - 1) + day_delta, 365) + 1
	time_of_day = fposmod(raw_h, 24.0)
	_last_processed_tod = time_of_day

	# Drift volumetric FBM clouds proportionally without floating-point overflow
	var wind_vec := _get_wind_blow_xz()
	var drift_rate := 0.0028 + wind_speed_mph * 0.00055
	var drift_sec := clampf(absf(delta_hours) * 32.0, 0.0, 120.0) * signf(delta_hours)
	_wind_offset += wind_vec * drift_rate * drift_sec
	_wind_offset = Vector2(fmod(_wind_offset.x, 1024.0), fmod(_wind_offset.y, 1024.0))

	apply_all()
	return time_of_day


func set_weather(w: Weather) -> void:
	live_mode = false
	active_atmosphere_preset = ""
	if shift_time_mode == "live":
		shift_time_mode = "manual"
	live_summary = ""
	_live_condition_text = ""
	weather = w
	match weather:
		Weather.CLEAR:
			cloud_cover = 0.28
			rain_intensity = 0.0
			visibility_m = 18000.0
			wind_speed_mph = 5.5
			wind_gust_mph = 9.0
			wind_dir_deg = 225.0
			wind_regime = "prevailing_marine"
		Weather.OVERCAST:
			cloud_cover = 0.84
			rain_intensity = 0.0
			visibility_m = 9200.0
			wind_speed_mph = 9.0
			wind_gust_mph = 14.5
			wind_dir_deg = 215.0
			wind_regime = "prevailing_marine"
		Weather.RAIN:
			cloud_cover = 0.94
			rain_intensity = 0.85
			visibility_m = 4200.0
			wind_speed_mph = 14.5
			wind_gust_mph = 24.5
			wind_dir_deg = 202.0
			wind_regime = "winter_storm_sw"
		Weather.HEAVY_FOG:
			cloud_cover = 0.72
			rain_intensity = 0.0
			visibility_m = 320.0
			wind_speed_mph = 3.0
			wind_gust_mph = 4.8
			wind_dir_deg = 195.0
			wind_regime = "morning_calm"
	if rain_intensity >= LIGHTNING_RAIN_THRESHOLD and _lightning_countdown <= 0.0:
		_lightning_countdown = randf_range(LIGHTNING_INTERVAL_MIN_SEC, LIGHTNING_INTERVAL_MAX_SEC)
	elif rain_intensity < LIGHTNING_RAIN_THRESHOLD:
		_lightning_countdown = 0.0
	_update_wind_and_rain_gusts(0.0, true)
	apply_all()


func apply_live_weather(data: Dictionary) -> void:
	if not bool(data.get("ok", false)):
		return
	live_mode = true
	active_atmosphere_preset = ""
	shift_time_mode = "live"
	auto_time_cycle = false
	time_of_day = fposmod(float(data.get("local_hour", time_of_day)), 24.0)
	_last_processed_tod = time_of_day
	day_of_year = clampi(int(data.get("day_of_year", day_of_year)), 1, 366)
	cloud_cover = clampf(float(data.get("cloud_cover", 0.28)), 0.0, 1.0)
	rain_intensity = clampf(float(data.get("rain_intensity", 0.0)), 0.0, 1.0)
	wind_speed_mph = maxf(float(data.get("wind_speed_mph", 5.0)), 0.0)
	wind_gust_mph = maxf(float(data.get("wind_gust_mph", maxf(wind_speed_mph * 1.42, wind_speed_mph + 2.5))), wind_speed_mph)
	wind_dir_deg = fposmod(float(data.get("wind_dir_deg", 215.0)), 360.0)
	wind_regime = String(data.get("wind_regime", LivePortlandWeather.classify_wind_regime(wind_speed_mph, wind_dir_deg, rain_intensity)))
	visibility_m = clampf(float(data.get("visibility_m", 16000.0)), 100.0, 40000.0)

	var temp_f := float(data.get("temperature_f", 58.0))
	var cond_text := String(data.get("condition_text", "Partly Cloudy"))
	var rain_mm := float(data.get("rain_mm_h", 0.0))
	_live_condition_text = cond_text
	_live_temp_f = temp_f

	# Keep discrete Weather enum synced for backwards compatibility with audio/wipers/HUD
	if rain_intensity > 0.12:
		weather = Weather.RAIN
	elif visibility_m < 1200.0:
		weather = Weather.HEAVY_FOG
	elif cloud_cover >= 0.65:
		weather = Weather.OVERCAST
	else:
		weather = Weather.CLEAR

	if rain_intensity >= LIGHTNING_RAIN_THRESHOLD and _lightning_countdown <= 0.0:
		_lightning_countdown = randf_range(LIGHTNING_INTERVAL_MIN_SEC, LIGHTNING_INTERVAL_MAX_SEC)
	elif rain_intensity < LIGHTNING_RAIN_THRESHOLD:
		_lightning_countdown = 0.0

	var wind_card := _wind_deg_to_compass(wind_dir_deg)
	var rain_part := (" | %.1f mm/h" % rain_mm) if rain_mm > 0.05 else ""
	live_summary = "LIVE PDX: %.0f°F | %s%s | Clouds %.0f%% | Wind %.0f mph %s (1h auto)" % [
		temp_f, cond_text, rain_part, cloud_cover * 100.0, wind_speed_mph, wind_card
	]
	apply_all()


func get_status_badge() -> String:
	if live_mode and not _live_condition_text.is_empty():
		var wind_card := _wind_deg_to_compass(wind_dir_deg)
		return "LIVE PDX • %.0f°F %s • Wind %s %.0f mph" % [_live_temp_f, _live_condition_text, wind_card, wind_speed_mph]
	var sim_temp := 58.0
	match weather:
		Weather.CLEAR: sim_temp = 64.0
		Weather.OVERCAST: sim_temp = 52.0
		Weather.RAIN: sim_temp = 49.0
		Weather.HEAVY_FOG: sim_temp = 46.0
	return "SIM • %s %.0f°F" % [get_weather_name(), sim_temp]


func _wind_deg_to_compass(deg: float) -> String:
	var dirs := ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]
	return dirs[int(round(fposmod(deg, 360.0) / 45.0)) % 8]


func apply_live_clock(local_hour: float, doy: int) -> void:
	if not live_mode:
		return
	time_of_day = fposmod(local_hour, 24.0)
	_last_processed_tod = time_of_day
	day_of_year = clampi(doy, 1, 366)
	apply_all()


func get_weather_name() -> String:
	if live_mode and not _live_condition_text.is_empty():
		return _live_condition_text
	match weather:
		Weather.CLEAR: return "Clear"
		Weather.OVERCAST: return "PNW Overcast"
		Weather.RAIN: return "PNW Rain"
		Weather.HEAVY_FOG: return "Heavy Fog"
	return "Clear"


func get_time_string() -> String:
	var h := int(floor(time_of_day))
	var m := int(floor((time_of_day - float(h)) * 60.0))
	return "%02d:%02d" % [h, m]


func get_moon_phase() -> float:
	if moon_phase >= 0.0:
		return clampf(moon_phase, 0.0, 1.0)
	# Synodic 29.53-day lunar cycle (day 140 yields a crisp waxing crescent; full moon ~15 days later!)
	var cycle := fposmod(float(day_of_year) - 135.0, 29.530588) / 29.530588
	return clampf(0.5 - 0.5 * cos(TAU * cycle), 0.14, 1.0)


func trigger_lightning_flash(distance_m: float = -1.0) -> float:
	## Triggers a realistic Pacific NW double-strike sheet-lightning flash (0.08s primary ->
	## 0.06s dim -> 0.14s secondary pulse -> smooth decay), lifting storm clouds, moon_light &
	## ambient sky glow (zero extra lights!) and emitting lightning_struck(distance_m).
	var dist := distance_m if distance_m > 0.0 else randf_range(360.0, 2800.0)
	last_lightning_distance_m = dist
	_lightning_active = true
	_lightning_elapsed = 0.0
	_lightning_peak_scale = lerpf(1.0, 0.62, clampf((dist - 360.0) / 2440.0, 0.0, 1.0))

	var az_rad := randf_range(-PI, PI)
	_lightning_dir = Vector2(cos(az_rad), sin(az_rad)).normalized()

	lightning_flash = _eval_lightning_envelope(0.0) * _lightning_peak_scale
	_apply_lightning_lighting()
	lightning_struck.emit(dist)
	return dist


func _eval_lightning_envelope(t: float) -> float:
	if t < 0.0 or t >= LIGHTNING_TOTAL_SEC:
		return 0.0
	if t < LIGHTNING_PRIMARY_SEC:
		var u := t / LIGHTNING_PRIMARY_SEC
		return lerpf(1.0, 0.78, u * u)
	if t < LIGHTNING_DIM_END_SEC:
		var u := (t - LIGHTNING_PRIMARY_SEC) / (LIGHTNING_DIM_END_SEC - LIGHTNING_PRIMARY_SEC)
		return lerpf(0.22, 0.14, sin(u * PI))
	if t < LIGHTNING_SECONDARY_END_SEC:
		var u := (t - LIGHTNING_DIM_END_SEC) / (LIGHTNING_SECONDARY_END_SEC - LIGHTNING_DIM_END_SEC)
		if u < 0.18:
			return lerpf(0.18, 0.88, u / 0.18)
		return lerpf(0.88, 0.56, (u - 0.18) / 0.82)
	var decay_u := (t - LIGHTNING_SECONDARY_END_SEC) / (LIGHTNING_TOTAL_SEC - LIGHTNING_SECONDARY_END_SEC)
	return 0.56 * pow(maxf(1.0 - decay_u, 0.0), 2.3)


func _apply_lightning_lighting() -> void:
	var f := clampf(lightning_flash, 0.0, 1.0)
	if sky_mat:
		sky_mat.set_shader_parameter("lightning_flash", f)
		if f > 0.001:
			sky_mat.set_shader_parameter("lightning_dir", _lightning_dir)
	if moon_light:
		if f > 0.001:
			_set_light_energy(moon_light, _base_moon_energy + f * lerpf(1.35, 2.25, night_factor))
			moon_light.light_color = BASE_MOON_COLOR.lerp(Color(0.78, 0.90, 1.0), clampf(f * 1.15, 0.0, 1.0))
		else:
			_set_light_energy(moon_light, _base_moon_energy)
			moon_light.light_color = BASE_MOON_COLOR
	if env:
		if f > 0.001:
			env.ambient_light_energy = _base_ambient_energy + f * lerpf(0.36, 0.62, night_factor)
			env.fog_light_color = _base_fog_light_color.lerp(Color(0.68, 0.82, 1.0), f * 0.42)
		else:
			env.ambient_light_energy = _base_ambient_energy
			env.fog_light_color = _base_fog_light_color


func _step_lightning(delta: float) -> void:
	if _lightning_active:
		_lightning_elapsed += delta
		if _lightning_elapsed >= LIGHTNING_TOTAL_SEC:
			_lightning_active = false
			lightning_flash = 0.0
			_apply_lightning_lighting()
		else:
			lightning_flash = _eval_lightning_envelope(_lightning_elapsed) * _lightning_peak_scale
			_apply_lightning_lighting()

	if lightning_enabled and rain_intensity >= LIGHTNING_RAIN_THRESHOLD:
		if _lightning_countdown <= 0.0:
			_lightning_countdown = randf_range(LIGHTNING_INTERVAL_MIN_SEC, LIGHTNING_INTERVAL_MAX_SEC)
		else:
			_lightning_countdown -= delta
			if _lightning_countdown <= 0.0 and not _lightning_active:
				trigger_lightning_flash()
				_lightning_countdown = randf_range(LIGHTNING_INTERVAL_MIN_SEC, LIGHTNING_INTERVAL_MAX_SEC)
	else:
		_lightning_countdown = 0.0


func _get_wind_blow_xz() -> Vector2:
	# Meteorological wind_dir_deg is the direction wind blows FROM (0=N, 90=E, 180=S, 270=W).
	# In Godot world coordinates (+X=East, -Z=North, +Z=South), air moves toward wind_dir_deg + 180°.
	var blow_rad := deg_to_rad(wind_dir_deg + 180.0)
	return Vector2(sin(blow_rad), -cos(blow_rad))


func _update_wind_and_rain_gusts(delta: float, force: bool = false) -> void:
	_gust_time = fmod(_gust_time + minf(delta, 0.1), 86400.0)
	_gust_tick += delta
	if not force and _gust_tick < 0.10:
		return
	_gust_tick = 0.0

	var wv := get_live_wind_vector()
	var horiz := Vector2(wv.x, wv.z)
	var horiz_mps := horiz.length()
	var gust_vec := horiz / horiz_mps if horiz_mps > 0.001 else _get_wind_blow_xz()

	if _rain_pmat != null and rain_particles != null and (force or rain_particles.emitting):
		var rain_f := clampf(rain_intensity, 0.0, 1.0)
		var wind_tilt := clampf(current_wind_gust_mph / 25.0, 0.03, 0.56)
		_rain_pmat.direction = Vector3(gust_vec.x * wind_tilt, -1.0, gust_vec.y * wind_tilt).normalized()
		var lateral_accel := clampf(horiz_mps * 0.58, 0.2, 9.2)
		_rain_pmat.gravity = Vector3(gust_vec.x * lateral_accel, -9.8, gust_vec.y * lateral_accel)

		var gust_norm := clampf(current_wind_gust_mph / 25.0, 0.0, 1.0)
		_rain_pmat.turbulence_noise_strength = lerpf(0.32, 1.20, maxf(gust_norm, rain_f * 0.65))
		_rain_pmat.turbulence_influence_max = lerpf(0.04, 0.15, gust_norm * 0.75 + rain_f * 0.25)
		_rain_pmat.turbulence_noise_speed = Vector3(gust_vec.x * (0.6 + gust_norm * 1.45), 0.18, gust_vec.y * (0.6 + gust_norm * 1.45))


func _refresh_foliage_wind_cache() -> void:
	if wet_terrain_shaders.size() == _foliage_cache_src_count:
		return
	_foliage_cache_src_count = wet_terrain_shaders.size()
	_foliage_wind_mats.clear()
	for sh_m: ShaderMaterial in wet_terrain_shaders:
		if sh_m == null or sh_m.shader == null:
			continue
		var spath := sh_m.shader.resource_path
		if "foliage_wind" in spath:
			_foliage_wind_mats.append(sh_m)


func _sync_foliage_wind(force: bool = false) -> void:
	## Couples Pacific NW conifer/maple foliage sway to the unified Portland wind & gust vector
	## without overwriting active vehicle-wake gust spikes driven by MultiMeshWorldBuilder.
	_refresh_foliage_wind_cache()
	if _foliage_wind_mats.is_empty():
		return
	var hz := Vector2(live_wind_vector.x, live_wind_vector.z)
	var spd_mps := hz.length()
	var w_dir := hz / spd_mps if spd_mps > 0.001 else _get_wind_blow_xz()
	var target_strength := clampf(0.18 + spd_mps * 0.095, 0.14, 1.45)
	var target_speed := clampf(0.72 + spd_mps * 0.115, 0.65, 2.25)

	# Respect transient Engine 9 vehicle-wake spikes driven by MultiMeshWorldBuilder
	var first_mat := _foliage_wind_mats[0]
	if not force and _last_foliage_wind_strength > 0.0 and first_mat != null:
		var cur_v: Variant = first_mat.get_shader_parameter(_P_WIND_STRENGTH)
		if (cur_v is float or cur_v is int) and float(cur_v) > _last_foliage_wind_strength + 0.16:
			return
	if not force and absf(target_strength - _last_foliage_wind_strength) < 0.015 and w_dir.distance_squared_to(_last_foliage_wind_dir) < 0.0008:
		return

	_last_foliage_wind_strength = target_strength
	_last_foliage_wind_dir = w_dir
	for sh_m: ShaderMaterial in _foliage_wind_mats:
		if sh_m != null:
			sh_m.set_shader_parameter(_P_WIND_STRENGTH, target_strength)
			sh_m.set_shader_parameter(_P_WIND_SPEED, target_speed)
			sh_m.set_shader_parameter(_P_WIND_DIR, w_dir)


func _update_rain_wind_gusts(delta: float, force: bool = false) -> void:
	_update_wind_and_rain_gusts(delta, force)


func _compute_portland_sun_dir() -> Vector3:
	# True astronomical sun position for Portland, OR (45.51064°N, 122.62234°W) & calendar day_of_year
	var lat_rad := deg_to_rad(PORTLAND_LAT_DEG)
	var decl_deg := -23.44 * cos(TAU * float(day_of_year + 10) / 365.0)
	var decl_rad := deg_to_rad(decl_deg)

	# Local solar noon accounting for US Pacific DST (~mid-March to early-Nov) & Portland longitude offset
	var dst_hr := 1.0 if (day_of_year >= 70 and day_of_year <= 308) else 0.0
	var solar_noon := 12.0 + dst_hr + (-PORTLAND_LON_DEG - 120.0) / 15.0
	var hour_angle := deg_to_rad((time_of_day - solar_noon) * 15.0)

	# Exact unit vector pointing TOWARDS the sun (+X=East, +Y=Up, -Z=North, +Z=South)
	var sin_phi := sin(lat_rad)
	var cos_phi := cos(lat_rad)
	var sin_d := sin(decl_rad)
	var cos_d := cos(decl_rad)
	var sin_h := sin(hour_angle)
	var cos_h := cos(hour_angle)

	var sx := -cos_d * sin_h
	var sy := sin_phi * sin_d + cos_phi * cos_d * cos_h
	var sz := sin_phi * cos_d * cos_h - cos_phi * sin_d
	return Vector3(sx, sy, sz).normalized()


func _process(delta: float) -> void:
	# Detect external time_of_day drivers (e.g. FirehouseLifeAndUI.step_shift_clock) so we NEVER fight them!
	if absf(time_of_day - _last_processed_tod) > 0.00001:
		_external_clock_cooldown = 0.55
		_last_processed_tod = time_of_day
	elif _external_clock_cooldown > 0.0:
		_external_clock_cooldown = maxf(0.0, _external_clock_cooldown - delta)

	if auto_time_cycle:
		live_mode = false
		time_of_day = fposmod(time_of_day + delta * time_speed, 24.0)
		_last_processed_tod = time_of_day
		apply_all()
	elif shift_time_mode == "shift_12x" and not live_mode and _external_clock_cooldown <= 0.0:
		var raw_h := time_of_day + delta * SHIFT_12X_HOURS_PER_SEC
		if raw_h >= 24.0:
			day_of_year = posmod(day_of_year, 365) + 1
		time_of_day = fposmod(raw_h, 24.0)
		_last_processed_tod = time_of_day
		_shift_apply_accum += delta
		if _shift_apply_accum >= 0.25:
			_shift_apply_accum = 0.0
			apply_all()

	_step_lightning(delta)
	_update_wind_and_rain_gusts(delta, false)

	# Smoothly drift volumetric FBM clouds & sync foliage sway with live Portland wind (~2 Hz so Metal doesn't re-bake sky cubemap every frame!)
	_pool_tick += delta
	if _pool_tick >= 0.45:
		_pool_tick = 0.0
		if sky_mat:
			var hz := Vector2(live_wind_vector.x, live_wind_vector.z)
			var wind_vec := hz.normalized() if hz.length_squared() > 0.0001 else _get_wind_blow_xz()
			var drift_speed := 0.0028 + current_wind_gust_mph * 0.00055
			_wind_offset += wind_vec * drift_speed * 0.45
			_wind_offset = Vector2(fmod(_wind_offset.x, 1024.0), fmod(_wind_offset.y, 1024.0))
			sky_mat.set_shader_parameter(_P_WIND_OFFSET, _wind_offset)
		_sync_foliage_wind(false)
		if follow_camera_node and not pbot_light_positions.is_empty():
			_update_streetlight_pool(follow_camera_node.global_position)

	if rain_particles and rain_particles.emitting and follow_camera_node:
		var hz_r := Vector2(live_wind_vector.x, live_wind_vector.z)
		var wind_vec := hz_r.normalized() if hz_r.length_squared() > 0.0001 else _get_wind_blow_xz()
		var upwind_shift := clampf(current_wind_gust_mph / 25.0, 0.0, 0.56) * 7.5
		rain_particles.global_position = follow_camera_node.global_position + Vector3(-wind_vec.x * upwind_shift, 16.0, -wind_vec.y * upwind_shift)


func _set_light_energy(l: Light3D, energy: float) -> void:
	## A light at zero energy still costs every pixel it covers, so a dark one is taken out of the scene altogether.
	l.light_energy = energy
	l.visible = energy > 0.001


func _pbot_streetlight_color(px: float, pz: float, rain_night_w: float) -> Color:
	## Deterministic Portland streetlamp identity per pole: crisp cool 4400K LED pools at major
	## crosswalks/intersections contrasting warmly against 2400K-2700K sodium-amber arterial & side-street poles!
	for ci in range(_LED_CROSSWALK_NODES.size()):
		var c: Vector2 = _LED_CROSSWALK_NODES[ci]
		var dx := px - c.x
		var dz := pz - c.y
		if dx * dx + dz * dz < 1024.0:  # within 32 m of a major crosswalk/crossing
			return Color(0.76, 0.90, 1.0).lerp(Color(0.68, 0.86, 1.0), rain_night_w * 0.45)
	var h := fposmod(sin(px * 12.9898 + pz * 78.233) * 43758.5453, 1.0)
	var is_arterial := (absf(px + 36.0) < 26.0 or absf(pz + 157.0) < 26.0 or absf(pz + 650.0) < 26.0 or absf(pz - 650.0) < 26.0)
	if h < (0.48 if is_arterial else 0.24):
		return Color(0.82, 0.92, 1.0).lerp(Color(0.74, 0.88, 1.0), rain_night_w * 0.40)
	return Color(1.0, 0.72, 0.36).lerp(Color(1.0, 0.65, 0.28), rain_night_w * 0.45)


func _update_streetlight_pool(cam_pos: Vector3) -> void:
	# Smooth pop-free dusk/storm energy ramp + soft outer distance fade (zero per-tick array allocations!)
	var dusk_w := smoothstep(0.02, 0.85, night_factor)
	var rain_w := smoothstep(0.10, 0.75, rain_intensity)
	var energy := dusk_w * 14.5 + rain_w * 3.6
	var pool_n := pooled_streetlights.size()
	if energy < 0.02:
		if not _pool_was_zero:
			for i in range(pool_n):
				_set_light_energy(pooled_streetlights[i], 0.0)
			_pool_was_zero = true
			_last_pool_energy = 0.0
		return
	var moved_dx := cam_pos.x - _last_pool_cam_pos.x
	var moved_dz := cam_pos.z - _last_pool_cam_pos.z
	if not _pool_was_zero and (moved_dx * moved_dx + moved_dz * moved_dz) < 4.0 and absf(energy - _last_pool_energy) < 0.05:
		return
	_pool_was_zero = false
	_last_pool_cam_pos = cam_pos
	_last_pool_energy = energy

	if _pool_top_d2.size() != pool_n:
		_pool_top_d2.resize(pool_n)
		_pool_top_idx.resize(pool_n)
	var found := 0
	var max_d2 := 22500.0  # within 150m
	var light_n := pbot_light_positions.size()
	for idx in range(light_n):
		var p: Array = pbot_light_positions[idx]
		var dx: float = float(p[0]) - cam_pos.x
		var dz: float = float(p[2]) - cam_pos.z
		var d2 := dx * dx + dz * dz
		if d2 >= max_d2:
			continue
		if found == pool_n and d2 >= _pool_top_d2[pool_n - 1]:
			continue
		var ins := found if found < pool_n else (pool_n - 1)
		if found < pool_n:
			found += 1
		while ins > 0 and d2 < _pool_top_d2[ins - 1]:
			_pool_top_d2[ins] = _pool_top_d2[ins - 1]
			_pool_top_idx[ins] = _pool_top_idx[ins - 1]
			ins -= 1
		_pool_top_d2[ins] = d2
		_pool_top_idx[ins] = idx

	var rain_night_w := clampf(dusk_w * rain_w, 0.0, 1.0)
	for i in range(pool_n):
		var sl := pooled_streetlights[i]
		if i < found:
			var d2: float = _pool_top_d2[i]
			var p: Array = pbot_light_positions[_pool_top_idx[i]]
			var px := float(p[0])
			var pz := float(p[2])
			var dist_fade := 1.0 - smoothstep(115.0, 150.0, sqrt(d2))
			sl.global_position = Vector3(px, float(p[1]) + 8.15, pz)
			sl.light_color = _pbot_streetlight_color(px, pz, rain_night_w)
			_set_light_energy(sl, energy * dist_fade)
		else:
			_set_light_energy(sl, 0.0)


func apply_all(force: bool = false) -> void:
	if sun_light == null or env == null:
		return

	# V13-A5 Epsilon state guard: skip redundant sky-rebake + shader/material sweeps when nothing changed meaningfully!
	if not force and _has_applied_once:
		var tod_delta := absf(time_of_day - _applied_tod)
		if tod_delta > 12.0:
			tod_delta = 24.0 - tod_delta
		var env_drifted := (
			env.ssr_enabled != _applied_ssr_enabled
			or env.volumetric_fog_enabled != _applied_vf_enabled
			or absf(env.fog_density - _applied_fog_density) > 0.00001
		)
		var unchanged := (
			tod_delta < 0.002
			and day_of_year == _applied_doy
			and int(weather) == _applied_weather
			and live_mode == _applied_live_mode
			and absf(cloud_cover - _applied_cloud_cover) < 0.002
			and absf(rain_intensity - _applied_rain_intensity) < 0.002
			and absf(wind_speed_mph - _applied_wind_speed) < 0.05
			and absf(wind_gust_mph - _applied_wind_gust) < 0.05
			and absf(wind_dir_deg - _applied_wind_dir) < 0.5
			and wind_regime == _applied_wind_regime
			and active_atmosphere_preset == _applied_preset
			and absf(visibility_m - _applied_visibility_m) < 5.0
			and absf(moon_phase - _applied_moon_phase) < 0.002
			and wet_road_materials.size() == _applied_wet_mat_count
			and wet_terrain_shaders.size() == _applied_wet_sh_count
			and interior_lights.size() == _applied_int_light_count
			and not env_drifted
		)
		if unchanged:
			apply_all_skip_count += 1
			return

	apply_all_run_count += 1
	var prev_road_wetness := _applied_road_wetness
	var prev_wet_mat_count := _applied_wet_mat_count
	var prev_wet_sh_count := _applied_wet_sh_count

	# 1. True Astronomical Portland Sun Vector & Orientation
	var sun_dir := _compute_portland_sun_dir()
	var elev_rad := asin(clampf(sun_dir.y, -1.0, 1.0))
	var elev_deg := rad_to_deg(elev_rad)
	var azim_rad := atan2(sun_dir.x, sun_dir.z)
	sun_light.rotation = Vector3(-elev_rad, azim_rad, 0.0)

	var daylight := clampf((elev_deg + 3.0) / 20.0, 0.0, 1.0)
	var sunset := clampf(1.0 - absf(elev_deg - 4.0) / 14.5, 0.0, 1.0)
	# Smooth Cascade golden-hour curve (17:30-19:30 late afternoon -> low sun; zero at crisp midday > 34°!)
	var golden_hour := smoothstep(34.0, 12.0, elev_deg) * smoothstep(-2.0, 5.5, elev_deg)
	var is_evening := smoothstep(13.0, 16.0, time_of_day)
	var cascade_sunset_w := clampf(maxf(sunset, golden_hour * 0.84) * (0.45 + 0.55 * is_evening), 0.0, 1.0)
	var warm_sky_w := clampf(maxf(sunset, golden_hour * 0.78), 0.0, 1.0)
	night_factor = clampf(1.0 - (elev_deg + 6.0) / 13.0, 0.0, 1.0)

	# 2. Continuous Weather Factors (cloud_cover, rain_intensity, visibility_m)
	var fog_f := clampf(1.0 - inverse_lerp(350.0, 10000.0, visibility_m), 0.0, 1.0)
	fog_f = pow(fog_f, 1.55)
	if not live_mode and weather == Weather.HEAVY_FOG:
		fog_f = 1.0

	var is_raining := (rain_intensity > 0.08 or (not live_mode and weather == Weather.RAIN))
	var rain_f := clampf(rain_intensity, 0.0, 1.0)
	if is_raining and rain_f < 0.15:
		rain_f = 0.15

	var overcast_f := clampf((cloud_cover - 0.30) / 0.70, 0.0, 1.0)
	# Crisp Pacific NW morning mist envelope (05:45-09:45 cool marine valley inversion, boosted when visibility < 7km)
	var morning_window := smoothstep(5.4, 7.0, time_of_day) * (1.0 - smoothstep(8.5, 10.6, time_of_day))
	var morning_mist_w := clampf(morning_window * (0.35 + 0.65 * clampf(1.0 - inverse_lerp(1500.0, 8000.0, visibility_m), 0.0, 1.0)) * (1.0 - rain_f * 0.75), 0.0, 1.0)
	if active_atmosphere_preset == "pnw_morning_mist":
		morning_mist_w = maxf(morning_mist_w, 0.85)
	# Classic Portland overcast drizzle (high wet-asphalt specularity + soft diffuse skylight without color washout)
	var overcast_drizzle_w := clampf(overcast_f * maxf(smoothstep(0.06, 0.32, rain_f), smoothstep(0.72, 0.92, cloud_cover) * 0.65) * (1.0 - night_factor * 0.85), 0.0, 1.0)
	if active_atmosphere_preset == "portland_overcast_drizzle":
		overcast_drizzle_w = maxf(overcast_drizzle_w, 0.90)
	var rainy_night_w := clampf(night_factor * smoothstep(0.18, 0.65, rain_f), 0.0, 1.0)

	# Keep clear dry baseline <= 0.165 so NightCityAtmosphere._effective_wetness() cleanly zeroes on dry days!
	var drizzle_wet_boost := overcast_drizzle_w * (0.26 if rain_f > 0.06 else 0.14)
	var dew_wet_boost := morning_mist_w * 0.14 if visibility_m < 4500.0 else 0.0
	road_wetness = clampf(0.14 + maxf(cloud_cover - 0.35, 0.0) * 0.44 + fog_f * 0.48 + rain_f * 0.86 + drizzle_wet_boost + dew_wet_boost, 0.14, 0.98)

	# 3. Update Dynamic AAA Pacific NW Sky Shader Uniforms
	var clear_golden := warm_sky_w * (1.0 - overcast_f * 0.60) * (1.0 - rain_f * 0.75)
	var clear_cascade_set := cascade_sunset_w * (1.0 - overcast_f * 0.60) * (1.0 - rain_f * 0.75)
	if sky_mat:
		var moon_dir := moon_light.global_basis.z if moon_light.is_inside_tree() else Vector3(-0.42, 0.67, 0.61)
		sky_mat.set_shader_parameter("cloud_cover", cloud_cover)
		sky_mat.set_shader_parameter("rain_intensity", rain_f)
		sky_mat.set_shader_parameter(_P_WIND_OFFSET, _wind_offset)
		sky_mat.set_shader_parameter("fog_haze", clampf(maxf(fog_f, morning_mist_w * 0.26), 0.0, 1.0))
		sky_mat.set_shader_parameter("sun_dir_fallback", sun_dir)
		sky_mat.set_shader_parameter("moon_dir", moon_dir.normalized())
		sky_mat.set_shader_parameter("moon_phase", get_moon_phase())
		sky_mat.set_shader_parameter("sky_energy", lerpf(lerpf(1.08, 1.20, clear_golden), 0.82, rain_f * 0.44))

	# 4. Crisp Dappled PNW Sun & Moon Curves (warm Cascade brick/bark key + cool Mt. Tabor shadow fill!)
	var _web_compat := OS.has_feature("web")
	var midday_sun_col := Color(1.0, 0.958, 0.885)
	var morning_sun_col := Color(1.0, 0.885, 0.76)
	var golden_sun_col := Color(1.0, 0.72, 0.39)
	var sunset_sun_col := Color(1.0, 0.50, 0.19)
	var clear_sun_col := midday_sun_col.lerp(golden_sun_col, golden_hour * 0.84).lerp(sunset_sun_col, sunset * 0.88)
	clear_sun_col = clear_sun_col.lerp(morning_sun_col, morning_mist_w * 0.55)
	# Crisp silver-blue marine overcast skylight preserves vivid brick, red cedar & wet Douglas firs without gray washout
	var overcast_sun_col := Color(0.84, 0.89, 0.96)
	var sun_col := clear_sun_col.lerp(overcast_sun_col, overcast_f * 0.46 * (1.0 - sunset * 0.52))
	sun_light.light_color = sun_col

	var cloud_atten := clampf(1.0 - pow(maxf(cloud_cover - 0.18, 0.0) / 0.82, 1.35) * 0.70, 0.26, 1.0)
	var rain_atten := 1.0 - rain_f * 0.34
	var fog_atten := 1.0 - fog_f * 0.52
	# Balanced golden boost warms brick & fir trunks while keeping white paint & cherry blossoms unclipped!
	var golden_sun_boost := lerpf(1.0, 1.38, clear_cascade_set)
	var raw_sun_energy := 2.95 * daylight * golden_sun_boost * cloud_atten * rain_atten * fog_atten
	sun_light.light_energy = maxf(0.0, raw_sun_energy) if elev_deg > -1.5 else 0.0
	sun_light.light_volumetric_fog_energy = lerpf(0.92, 1.65, maxf(clear_golden, morning_mist_w * 0.65))
	sun_light.light_angular_distance = lerpf(0.72, 3.25, clampf(overcast_f * 0.85 + fog_f * 0.45 + morning_mist_w * 0.25, 0.0, 1.0))
	sun_light.shadow_enabled = (sun_light.light_energy > 0.14 and elev_deg > 2.0)
	if not _web_compat and night_factor < 0.5:
		sun_light.directional_shadow_mode = DirectionalLight3D.SHADOW_PARALLEL_2_SPLITS
		sun_light.directional_shadow_max_distance = 95.0
		sun_light.directional_shadow_split_1 = 0.16
		sun_light.directional_shadow_split_2 = 0.35
		sun_light.directional_shadow_split_3 = 0.65
		sun_light.directional_shadow_blend_splits = false

	_base_moon_energy = night_factor * (0.60 - overcast_f * 0.18)

	# 5. Filmic ACES / AgX Exposure & Warm-Key / Cool Mt. Tabor Shadow Fill Balance
	# Preserves ALL cinematic_post_fx.gd handshakes (glow_hdr_threshold >= 1.38, day bloom 0.05, night exp 1.22)!
	var night_rain_fill_opt := (night_factor > 0.65 and rain_intensity > 0.35)
	env.ssao_enabled = (not _web_compat) and (not night_rain_fill_opt)
	env.ssil_enabled = false
	# Cool alpine-indigo Mt. Tabor shadow fill against Cascade golden sun; crisp pearl mist in morning;
	# rich deep midnight indigo at rainy night Code-3!
	var day_amb_col := Color(0.50, 0.71, 0.90).lerp(Color(0.36, 0.48, 0.76), clear_cascade_set * 0.64)
	day_amb_col = day_amb_col.lerp(Color(0.62, 0.76, 0.90), morning_mist_w * 0.46)
	day_amb_col = day_amb_col.lerp(Color(0.45, 0.56, 0.70), overcast_f * 0.44 * (1.0 - night_factor))
	var night_amb_col := Color(0.10, 0.16, 0.31).lerp(Color(0.075, 0.135, 0.285), rainy_night_w)
	env.ambient_light_color = day_amb_col.lerp(night_amb_col, night_factor)
	env.ambient_light_sky_contribution = lerpf(0.84, 0.90, night_factor)
	var overcast_sculpt := lerpf(1.0, 0.92, overcast_drizzle_w)
	_base_ambient_energy = lerpf(0.92, 0.50, night_factor) * lerpf(1.0, 0.78, clear_golden) * overcast_sculpt * (1.0 - rain_f * 0.14)
	env.tonemap_exposure = lerpf(0.92, 1.22, night_factor)
	env.tonemap_white = lerpf(7.5, 6.4, night_factor)
	env.adjustment_contrast = lerpf(1.08, 1.15, maxf(clear_golden, overcast_drizzle_w * 0.45))
	# Preserve rich brick, Western red cedar & wet conifer greens during overcast drizzle!
	env.adjustment_saturation = lerpf(1.13, 1.20, maxf(clear_golden, overcast_drizzle_w * 0.72))
	env.glow_blend_mode = Environment.GLOW_BLEND_MODE_SCREEN if night_factor > 0.30 else Environment.GLOW_BLEND_MODE_SOFTLIGHT
	env.glow_hdr_threshold = lerpf(2.05, 1.38, night_factor)
	env.glow_intensity = lerpf(0.32, 0.62, night_factor)
	env.glow_bloom = lerpf(0.05, 0.14, night_factor) + fog_f * 0.08

	# 6. PNW Misty Distance Aerial Perspective (Morning Mist, Cascade Sunset, Overcast Drizzle, Rainy Indigo Night!)
	var fog_col := Color(0.64, 0.79, 0.93).lerp(Color(0.74, 0.84, 0.93), morning_mist_w * 0.68)
	fog_col = fog_col.lerp(Color(0.97, 0.65, 0.36), golden_hour * 0.68).lerp(Color(0.97, 0.54, 0.26), sunset * 0.72)
	var night_fog_col := Color(0.042, 0.072, 0.155).lerp(Color(0.028, 0.054, 0.132), rainy_night_w)
	fog_col = fog_col.lerp(night_fog_col, night_factor)
	if overcast_f > 0.25 or fog_f > 0.25:
		var gray_fog := Color(0.47, 0.55, 0.63).lerp(Color(0.24, 0.31, 0.42), rain_f * 0.70)
		fog_col = fog_col.lerp(gray_fog, maxf(overcast_f, fog_f) * (1.0 - night_factor * 0.76))
	_base_fog_light_color = fog_col
	env.fog_density = 0.000058 + morning_mist_w * 0.00018 + clear_golden * 0.000028 + overcast_f * 0.00020 + rain_f * 0.00054 + fog_f * 0.0042
	env.fog_aerial_perspective = lerpf(0.56, 0.42, clampf(fog_f * 0.8 + night_factor * 0.4, 0.0, 1.0))
	env.fog_sun_scatter = lerpf(0.20, 0.52, maxf(clear_golden, morning_mist_w * 0.58)) * (1.0 - overcast_f * 0.65) * (1.0 - night_factor)

	# Keep volumetric fog off in crisp midday (locked 60 FPS), smoothly engaging for golden-hour shafts, morning mist, rain, fog & night!
	var golden_shaft_w := smoothstep(0.32, 0.72, clear_golden) * (1.0 - night_factor * 0.8)
	var mist_shaft_w := smoothstep(0.45, 0.85, morning_mist_w) * (1.0 - night_factor * 0.9)
	var vf_needed := (not _web_compat) and (is_raining or fog_f > 0.45 or night_factor > 0.42 or golden_shaft_w > 0.05 or mist_shaft_w > 0.05)
	env.volumetric_fog_enabled = vf_needed
	var vf_ramp := maxf(
		maxf(smoothstep(0.08, 0.35, rain_f), smoothstep(0.45, 0.75, fog_f)),
		maxf(smoothstep(0.42, 0.72, night_factor), maxf(golden_shaft_w, mist_shaft_w))
	)
	var vf_target_density := 0.00050 * golden_shaft_w + 0.00068 * mist_shaft_w + 0.0010 * maxf(rain_f, maxf(fog_f, night_factor)) + rain_f * 0.0056 + fog_f * 0.020 + night_factor * 0.0018
	env.volumetric_fog_density = vf_target_density * vf_ramp if vf_needed else 0.0010
	env.volumetric_fog_anisotropy = clampf(lerpf(0.60, 0.82, maxf(rain_f * 0.85, maxf(golden_shaft_w * 0.90, mist_shaft_w * 0.78))), 0.45, 0.84)
	var vf_alb := fog_col.lerp(Color(0.78, 0.85, 0.92), 0.26)
	if golden_shaft_w > 0.15 and not is_raining:
		vf_alb = vf_alb.lerp(Color(1.0, 0.82, 0.52), golden_shaft_w * 0.78)
	elif mist_shaft_w > 0.15 and not is_raining:
		vf_alb = vf_alb.lerp(Color(0.86, 0.91, 0.97), mist_shaft_w * 0.65)
	if is_raining and night_factor > 0.20:
		vf_alb = Color(0.18, 0.29, 0.45)
	env.volumetric_fog_albedo = vf_alb
	if night_rain_fill_opt:
		env.ssr_max_steps = 22
		env.ssr_depth_tolerance = 0.25
		env.volumetric_fog_detail_spread = 1.6
		env.volumetric_fog_length = 96.0
	else:
		env.ssr_max_steps = 28
		env.ssr_depth_tolerance = 0.25
		env.volumetric_fog_detail_spread = 2.0
		env.volumetric_fog_length = 115.0

	# Apply base lighting + active sheet-lightning flash overlay (zero extra lights!)
	_apply_lightning_lighting()

	# 7. Wind-Tilted Turbulent Rain / Drizzle Curtain Scaled Continuously by rain_intensity & day/night luminance
	if rain_particles:
		rain_particles.emitting = is_raining
		rain_particles.amount_ratio = clampf(rain_f, 0.15, 1.0) if is_raining else 0.0
		if _rain_streak_mat:
			var r_col := Color(0.76, 0.84, 0.94).lerp(Color(0.56, 0.70, 0.88), night_factor * 0.65)
			var r_alpha := lerpf(0.12, 0.22, night_factor) * lerpf(0.55, 1.0, rain_f)
			_rain_streak_mat.albedo_color = Color(r_col.r, r_col.g, r_col.b, r_alpha)
		if _rain_pmat:
			_rain_pmat.initial_velocity_min = lerpf(15.5, 25.0, rain_f)
			_rain_pmat.initial_velocity_max = lerpf(19.5, 30.0, rain_f)
			_update_wind_and_rain_gusts(0.0, true)

	# Enable Screen-Space Reflections when roads are wet/rainy (Forward+ desktop only; WebGL2 uses dielectric Fresnel puddles!)
	env.ssr_enabled = (not _web_compat) and (road_wetness > 0.45 or is_raining or fog_f > 0.45)

	# 8. Wet PNW Asphalt & Concrete Apron Dielectric Reflections (METALLIC = 0.0; only sweep when wetness or list changes!)
	var wetness_changed := (
		force
		or not _has_applied_once
		or absf(road_wetness - prev_road_wetness) > 0.002
		or wet_road_materials.size() != prev_wet_mat_count
		or wet_terrain_shaders.size() != prev_wet_sh_count
	)
	if wetness_changed:
		var conc_rgh := lerpf(0.84, 0.19, road_wetness)
		var conc_spec := lerpf(0.32, 0.86, road_wetness)
		var dark_k := lerpf(1.0, 0.60, road_wetness)
		var asph_rgh := lerpf(0.78, 0.068, road_wetness)
		var asph_spec := lerpf(0.36, 0.98, road_wetness)
		var dark_a := lerpf(1.0, 0.54, road_wetness)
		for mat in wet_road_materials:
			if mat != null:
				var kind := str(mat.get_meta(_M_WET_KIND, "asphalt"))
				var dry_col: Color = mat.get_meta(_M_DRY_ALBEDO, Color.WHITE)
				mat.metallic = 0.0
				if kind == "concrete":
					mat.roughness = conc_rgh
					mat.metallic_specular = conc_spec
					mat.albedo_color = Color(dry_col.r * dark_k, dry_col.g * dark_k, dry_col.b * dark_k, dry_col.a)
				else:
					mat.roughness = asph_rgh
					mat.metallic_specular = asph_spec
					mat.albedo_color = Color(dry_col.r * dark_a, dry_col.g * dark_a, dry_col.b * dark_a, dry_col.a)
		for sh_m in wet_terrain_shaders:
			if sh_m != null:
				sh_m.set_shader_parameter(_P_WETNESS, road_wetness)

	_sync_foliage_wind(true)

	var int_energy := lerpf(3.0, 9.8, maxf(night_factor, rain_f * 0.55))
	for il in interior_lights:
		if is_instance_valid(il):
			il.light_energy = int_energy
	if follow_camera_node:
		_update_streetlight_pool(follow_camera_node.global_position)

	# Snapshot applied state for epsilon guard
	_has_applied_once = true
	_applied_tod = time_of_day
	_applied_doy = day_of_year
	_applied_weather = int(weather)
	_applied_live_mode = live_mode
	_applied_cloud_cover = cloud_cover
	_applied_rain_intensity = rain_intensity
	_applied_wind_speed = wind_speed_mph
	_applied_wind_gust = wind_gust_mph
	_applied_wind_dir = wind_dir_deg
	_applied_wind_regime = wind_regime
	_applied_preset = active_atmosphere_preset
	_applied_visibility_m = visibility_m
	_applied_moon_phase = moon_phase
	_applied_road_wetness = road_wetness
	_applied_wet_mat_count = wet_road_materials.size()
	_applied_wet_sh_count = wet_terrain_shaders.size()
	_applied_int_light_count = interior_lights.size()
	_applied_ssr_enabled = env.ssr_enabled
	_applied_vf_enabled = env.volumetric_fog_enabled
	_applied_fog_density = env.fog_density
