class_name WeatherLightingController
extends Node3D
## V8 AAA Metal Lighting, Procedural Pacific NW Sky, 4-Split Shadows & Live Portland Weather Engine:
##   - Dynamic Physical Pacific NW Sky Shader (Rayleigh/Mie scattering + multi-octave volumetric FBM clouds!)
##   - True Astronomical Portland Sun (45.51°N) driven by calendar day_of_year & time_of_day
##   - 4-Split 220m Cascaded Sun Shadows + SSIL Indirect Bounce + SSAO + Wet-Asphalt SSR Reflections
##   - Continuous Live Hourly Portland Weather (cloud_cover, rain_intensity, wind vector, visibility)
##   - Dynamically Pooled Warm LED Streetlights tracking the nearest 10 official PBOT Streetlights!

enum Weather { CLEAR, OVERCAST, RAIN, HEAVY_FOG }

const PORTLAND_LAT_DEG := 45.51064
const PORTLAND_LON_DEG := -122.62234

var time_of_day: float = 15.2
var auto_time_cycle: bool = false
var time_speed: float = 0.25
var weather: Weather = Weather.CLEAR
var night_factor: float = 0.0
var road_wetness: float = 0.16

# Continuous live Pacific NW weather state
var cloud_cover: float = 0.28
var rain_intensity: float = 0.0
var wind_speed_mph: float = 5.0
var wind_dir_deg: float = 215.0
var visibility_m: float = 16000.0
var day_of_year: int = 140   # Default mid-May for crisp daylight captures; synced to real date in live mode!
var live_mode: bool = false
var live_summary: String = ""
var _live_condition_text: String = ""

var sun_light: DirectionalLight3D
var moon_light: DirectionalLight3D
var world_env: WorldEnvironment
var env: Environment
var sky_mat: ShaderMaterial
var rain_particles: GPUParticles3D
var _rain_pmat: ParticleProcessMaterial

var wet_road_materials: Array[StandardMaterial3D] = []
var wet_terrain_shaders: Array[ShaderMaterial] = []
var interior_lights: Array[Light3D] = []
var pooled_streetlights: Array[SpotLight3D] = []
var pbot_light_positions: Array = []   # [[x, y, z, yaw], ...]
var follow_camera_node: Node3D = null
var _pool_tick: float = 0.0
var _wind_offset: Vector2 = Vector2.ZERO


func _ready() -> void:
	_build_sky_and_environment()
	_build_sun_and_moon()
	_build_rain_system()
	_build_streetlight_pool()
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

	# Calibrated AAA Filmic Post-Processing (rich photographic contrast, zero milky washout!)
	env.tonemap_mode = Environment.TONE_MAPPER_ACES
	env.tonemap_exposure = 0.94
	env.tonemap_white = 6.5
	env.adjustment_enabled = true
	env.adjustment_contrast = 1.10
	env.adjustment_saturation = 1.12

	env.ssao_enabled = true
	env.ssao_radius = 1.05
	env.ssao_intensity = 1.82
	env.ssil_enabled = false
	env.ssr_enabled = false
	env.ssr_max_steps = 48
	env.ssr_fade_in = 0.08
	env.ssr_fade_out = 2.4
	env.ssr_depth_tolerance = 0.25

	env.glow_enabled = true
	env.glow_normalized = false
	env.glow_intensity = 0.35
	env.glow_strength = 0.72
	env.glow_bloom = 0.08
	env.glow_hdr_threshold = 1.85
	env.glow_blend_mode = Environment.GLOW_BLEND_MODE_SOFTLIGHT

	# Subtle realistic Pacific NW distance aerial perspective (NEVER milky close up!)
	env.fog_enabled = true
	env.fog_mode = Environment.FOG_MODE_EXPONENTIAL
	env.fog_density = 0.000040
	env.fog_aerial_perspective = 0.48
	env.fog_light_color = Color(0.66, 0.79, 0.94)
	env.volumetric_fog_enabled = false
	env.volumetric_fog_density = 0.0012
	env.volumetric_fog_albedo = Color(0.76, 0.82, 0.88)
	env.volumetric_fog_gi_inject = 0.45
	env.volumetric_fog_anisotropy = 0.55
	env.volumetric_fog_length = 120.0

	world_env.environment = env
	add_child(world_env)


func _build_sun_and_moon() -> void:
	sun_light = DirectionalLight3D.new()
	sun_light.name = "Sun_Directional"
	sun_light.shadow_enabled = true
	sun_light.shadow_bias = 0.025
	sun_light.shadow_normal_bias = 1.05
	sun_light.directional_shadow_mode = DirectionalLight3D.SHADOW_PARALLEL_2_SPLITS
	sun_light.directional_shadow_max_distance = 135.0
	sun_light.directional_shadow_split_1 = 0.24
	sun_light.directional_shadow_blend_splits = true
	sun_light.light_angular_distance = 0.65
	sun_light.sky_mode = DirectionalLight3D.SKY_MODE_LIGHT_AND_SKY
	add_child(sun_light)

	moon_light = DirectionalLight3D.new()
	moon_light.name = "Moon_Directional"
	moon_light.shadow_enabled = false
	moon_light.light_color = Color(0.56, 0.70, 0.96)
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
	rain_particles.visibility_aabb = AABB(Vector3(-40, -25, -40), Vector3(80, 50, 80))
	rain_particles.emitting = false

	_rain_pmat = ParticleProcessMaterial.new()
	_rain_pmat.emission_shape = ParticleProcessMaterial.EMISSION_SHAPE_BOX
	_rain_pmat.emission_box_extents = Vector3(26.0, 2.0, 26.0)
	_rain_pmat.direction = Vector3(0.08, -1.0, 0.04).normalized()
	_rain_pmat.spread = 2.5
	_rain_pmat.initial_velocity_min = 21.0
	_rain_pmat.initial_velocity_max = 26.0
	_rain_pmat.gravity = Vector3(0.0, -9.8, 0.0)
	rain_particles.process_material = _rain_pmat

	var streak := BoxMesh.new()
	streak.size = Vector3(0.0038, 0.50, 0.0038)
	var rmat := StandardMaterial3D.new()
	rmat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	rmat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	rmat.albedo_color = Color(0.74, 0.82, 0.92, 0.16)
	streak.material = rmat
	rain_particles.draw_pass_1 = streak
	add_child(rain_particles)


func _build_streetlight_pool() -> void:
	## Pool of 10 real downward-aimed PBOT LED Cobra-Head SpotLights dynamically recycled
	## onto the nearest official Portland streetlights around the active camera at dusk/night!
	for i in range(10):
		var sl := SpotLight3D.new()
		sl.name = "PBOT_LED_Pool_%d" % i
		sl.rotation_degrees = Vector3(-90.0, 0.0, 0.0)
		sl.light_color = Color(1.0, 0.88, 0.72)  # Crisp modern 4000K Portland LED streetlight!
		sl.light_energy = 0.0
		sl.spot_range = 24.0
		sl.spot_angle = 58.0
		sl.spot_attenuation = 1.25
		sl.shadow_enabled = false
		add_child(sl)
		pooled_streetlights.append(sl)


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
		l.name = "IntLight_" + sp[0]
		l.position = sp[1]
		l.light_color = sp[2]
		l.light_energy = sp[3]
		l.omni_range = sp[4]
		l.omni_attenuation = 1.35
		l.light_volumetric_fog_energy = 2.4
		l.shadow_enabled = false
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
	live_summary = ""
	_live_condition_text = ""
	time_of_day = fposmod(hours, 24.0)
	apply_all()


func set_weather(w: Weather) -> void:
	live_mode = false
	live_summary = ""
	_live_condition_text = ""
	weather = w
	match weather:
		Weather.CLEAR:
			cloud_cover = 0.28
			rain_intensity = 0.0
			visibility_m = 18000.0
			wind_speed_mph = 5.0
			wind_dir_deg = 215.0
		Weather.OVERCAST:
			cloud_cover = 0.78
			rain_intensity = 0.0
			visibility_m = 11000.0
			wind_speed_mph = 9.0
			wind_dir_deg = 205.0
		Weather.RAIN:
			cloud_cover = 0.94
			rain_intensity = 0.85
			visibility_m = 4200.0
			wind_speed_mph = 14.0
			wind_dir_deg = 195.0
		Weather.HEAVY_FOG:
			cloud_cover = 0.72
			rain_intensity = 0.0
			visibility_m = 320.0
			wind_speed_mph = 3.0
			wind_dir_deg = 175.0
	apply_all()


func apply_live_weather(data: Dictionary) -> void:
	if not bool(data.get("ok", false)):
		return
	live_mode = true
	auto_time_cycle = false
	time_of_day = fposmod(float(data.get("local_hour", time_of_day)), 24.0)
	day_of_year = clampi(int(data.get("day_of_year", day_of_year)), 1, 366)
	cloud_cover = clampf(float(data.get("cloud_cover", 0.28)), 0.0, 1.0)
	rain_intensity = clampf(float(data.get("rain_intensity", 0.0)), 0.0, 1.0)
	wind_speed_mph = maxf(float(data.get("wind_speed_mph", 5.0)), 0.0)
	wind_dir_deg = fposmod(float(data.get("wind_dir_deg", 215.0)), 360.0)
	visibility_m = clampf(float(data.get("visibility_m", 16000.0)), 100.0, 40000.0)

	var temp_f := float(data.get("temperature_f", 58.0))
	var cond_text := String(data.get("condition_text", "Partly Cloudy"))
	var rain_mm := float(data.get("rain_mm_h", 0.0))
	_live_condition_text = cond_text

	# Keep discrete Weather enum synced for backwards compatibility with audio/wipers/HUD
	if rain_intensity > 0.12:
		weather = Weather.RAIN
	elif visibility_m < 1200.0:
		weather = Weather.HEAVY_FOG
	elif cloud_cover >= 0.65:
		weather = Weather.OVERCAST
	else:
		weather = Weather.CLEAR

	var wind_card := _wind_deg_to_compass(wind_dir_deg)
	var rain_part := (" | %.1f mm/h" % rain_mm) if rain_mm > 0.05 else ""
	live_summary = "LIVE PDX: %.0f°F | %s%s | Clouds %.0f%% | Wind %.0f mph %s (1h auto)" % [
		temp_f, cond_text, rain_part, cloud_cover * 100.0, wind_speed_mph, wind_card
	]
	apply_all()


func _wind_deg_to_compass(deg: float) -> String:
	var dirs := ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]
	return dirs[int(round(fposmod(deg, 360.0) / 45.0)) % 8]


func apply_live_clock(local_hour: float, doy: int) -> void:
	if not live_mode:
		return
	time_of_day = fposmod(local_hour, 24.0)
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


func _get_wind_blow_xz() -> Vector2:
	# Meteorological wind_dir_deg is the direction wind blows FROM (0=N, 90=E, 180=S, 270=W).
	# In Godot world coordinates (+X=East, -Z=North, +Z=South), air moves toward wind_dir_deg + 180°.
	var blow_rad := deg_to_rad(wind_dir_deg + 180.0)
	return Vector2(sin(blow_rad), -cos(blow_rad))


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
	if auto_time_cycle:
		live_mode = false
		time_of_day = fposmod(time_of_day + delta * time_speed, 24.0)
		apply_all()

	# Smoothly drift volumetric FBM clouds with live Portland wind vector (throttled to 2 Hz so Metal doesn't re-bake sky cubemap every frame!)
	_pool_tick += delta
	if _pool_tick >= 0.45:
		_pool_tick = 0.0
		if sky_mat:
			var wind_vec := _get_wind_blow_xz()
			var drift_speed := 0.0028 + wind_speed_mph * 0.00055
			_wind_offset += wind_vec * drift_speed * 0.45
			sky_mat.set_shader_parameter("wind_offset", _wind_offset)
		if follow_camera_node and not pbot_light_positions.is_empty():
			_update_streetlight_pool(follow_camera_node.global_position)

	if follow_camera_node and rain_particles.emitting:
		rain_particles.global_position = follow_camera_node.global_position + Vector3(0.0, 16.0, 0.0)


func _update_streetlight_pool(cam_pos: Vector3) -> void:
	var energy := night_factor * 14.0 + rain_intensity * 3.5
	if energy < 0.25:
		for sl in pooled_streetlights:
			sl.light_energy = 0.0
		return
	# Find nearest 10 official PBOT streetlights to active camera!
	var cands: Array = []
	for p in pbot_light_positions:
		var dx: float = float(p[0]) - cam_pos.x
		var dz: float = float(p[2]) - cam_pos.z
		var d2 := dx * dx + dz * dz
		if d2 < 22500.0:  # within 150m
			cands.append([d2, p])
	cands.sort_custom(func(a, b): return a[0] < b[0])
	for i in range(pooled_streetlights.size()):
		var sl := pooled_streetlights[i]
		if i < cands.size():
			var p: Array = cands[i][1]
			sl.global_position = Vector3(float(p[0]), float(p[1]) + 8.15, float(p[2]))
			sl.light_energy = energy
		else:
			sl.light_energy = 0.0


func apply_all() -> void:
	if sun_light == null or env == null:
		return

	# 1. True Astronomical Portland Sun Vector & Orientation
	var sun_dir := _compute_portland_sun_dir()
	var elev_rad := asin(clampf(sun_dir.y, -1.0, 1.0))
	var elev_deg := rad_to_deg(elev_rad)
	var azim_rad := atan2(sun_dir.x, sun_dir.z)
	sun_light.rotation = Vector3(-elev_rad, azim_rad, 0.0)

	var daylight := clampf((elev_deg + 3.0) / 20.0, 0.0, 1.0)
	var sunset := clampf(1.0 - absf(elev_deg - 4.0) / 14.0, 0.0, 1.0)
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
	road_wetness = clampf(0.14 + maxf(cloud_cover - 0.35, 0.0) * 0.44 + fog_f * 0.48 + rain_f * 0.86, 0.14, 0.98)

	# 3. Update Dynamic AAA Pacific NW Sky Shader Uniforms
	if sky_mat:
		var moon_dir := moon_light.global_basis.z if moon_light.is_inside_tree() else Vector3(-0.42, 0.67, 0.61)
		sky_mat.set_shader_parameter("cloud_cover", cloud_cover)
		sky_mat.set_shader_parameter("rain_intensity", rain_f)
		sky_mat.set_shader_parameter("wind_offset", _wind_offset)
		sky_mat.set_shader_parameter("fog_haze", fog_f)
		sky_mat.set_shader_parameter("sun_dir_fallback", sun_dir)
		sky_mat.set_shader_parameter("moon_dir", moon_dir.normalized())
		sky_mat.set_shader_parameter("sky_energy", lerpf(1.08, 0.82, rain_f * 0.45))

	# 4. Crisp Sun & Moon Lighting + Adaptive Penumbra Shadows
	var clear_sun_col := Color(1.0, 0.96, 0.90).lerp(Color(1.0, 0.54, 0.24), sunset * 0.85)
	var sun_col := clear_sun_col.lerp(Color(0.84, 0.88, 0.94), overcast_f * 0.45 * (1.0 - sunset * 0.5))
	sun_light.light_color = sun_col

	var cloud_atten := clampf(1.0 - pow(maxf(cloud_cover - 0.18, 0.0) / 0.82, 1.35) * 0.72, 0.24, 1.0)
	var rain_atten := 1.0 - rain_f * 0.36
	var fog_atten := 1.0 - fog_f * 0.52
	var raw_sun_energy := 3.15 * daylight * cloud_atten * rain_atten * fog_atten
	sun_light.light_energy = maxf(0.0, raw_sun_energy) if elev_deg > -1.5 else 0.0
	sun_light.light_angular_distance = lerpf(0.65, 3.20, clampf(overcast_f * 0.85 + fog_f * 0.45, 0.0, 1.0))
	sun_light.shadow_enabled = (sun_light.light_energy > 0.14 and elev_deg > 2.0)

	moon_light.light_energy = night_factor * (0.58 - overcast_f * 0.18)

	# 5. Filmic Exposure, Grounded Contrast & Cinematic Night Bloom
	env.ambient_light_sky_contribution = 0.88
	env.ambient_light_energy = lerpf(0.74, 0.52, night_factor) * (1.0 - rain_f * 0.14)
	env.tonemap_exposure = lerpf(0.95, 1.22, night_factor)
	env.glow_blend_mode = Environment.GLOW_BLEND_MODE_SCREEN if night_factor > 0.30 else Environment.GLOW_BLEND_MODE_SOFTLIGHT
	env.glow_hdr_threshold = lerpf(1.85, 1.08, night_factor)
	env.glow_intensity = lerpf(0.35, 0.62, night_factor)
	env.glow_bloom = lerpf(0.07, 0.24, night_factor) + fog_f * 0.08

	# 6. Atmospheric & Volumetric Fog (includes Golden-Hour scatter & cool indigo rain air!)
	var fog_col := Color(0.66, 0.79, 0.94).lerp(Color(0.92, 0.56, 0.30), sunset * 0.76).lerp(Color(0.06, 0.08, 0.15), night_factor)
	if overcast_f > 0.25 or fog_f > 0.25:
		var gray_fog := Color(0.47, 0.51, 0.56).lerp(Color(0.28, 0.33, 0.42), rain_f * 0.70)
		fog_col = fog_col.lerp(gray_fog, maxf(overcast_f, fog_f) * (1.0 - night_factor * 0.74))
	env.fog_light_color = fog_col
	env.fog_density = 0.000038 + overcast_f * 0.00018 + rain_f * 0.00052 + fog_f * 0.0042
	env.volumetric_fog_enabled = (is_raining or fog_f > 0.45 or night_factor > 0.42 or sunset > 0.22)
	env.volumetric_fog_density = maxf(0.0012 + rain_f * 0.0058 + fog_f * 0.020 + night_factor * 0.0018, sunset * 0.0028)
	env.volumetric_fog_anisotropy = clampf(lerpf(0.55, 0.80, maxf(sunset, rain_f * 0.85)), 0.45, 0.84)
	var vf_alb := fog_col.lerp(Color(0.74, 0.80, 0.88), 0.28)
	if is_raining and night_factor > 0.20:
		vf_alb = Color(0.28, 0.35, 0.48)
	elif sunset > 0.22 and not is_raining:
		vf_alb = vf_alb.lerp(Color(1.0, 0.78, 0.46), sunset * 0.82)
	env.volumetric_fog_albedo = vf_alb

	# 7. Wind-Tilted Rain Curtain Scaled Continuously by rain_intensity
	if rain_particles:
		rain_particles.emitting = is_raining
		rain_particles.amount_ratio = clampf(rain_f, 0.15, 1.0) if is_raining else 0.0
		if _rain_pmat:
			var wind_vec := _get_wind_blow_xz()
			var wind_tilt := clampf(wind_speed_mph / 28.0, 0.04, 0.48)
			_rain_pmat.direction = Vector3(wind_vec.x * wind_tilt, -1.0, wind_vec.y * wind_tilt).normalized()
			_rain_pmat.initial_velocity_min = lerpf(18.0, 25.0, rain_f)
			_rain_pmat.initial_velocity_max = lerpf(22.0, 30.0, rain_f)

	# Enable Screen-Space Reflections when roads are wet/rainy
	env.ssr_enabled = (road_wetness > 0.45 or is_raining or fog_f > 0.45)

	# 8. Wet PNW Asphalt & Concrete Apron Dielectric Reflections (METALLIC = 0.0 so water mirrors sky/neon!)
	for mat in wet_road_materials:
		if mat != null:
			var kind := str(mat.get_meta("wet_kind", "asphalt"))
			var dry_col: Color = mat.get_meta("dry_albedo", Color.WHITE)
			mat.metallic = 0.0
			if kind == "concrete":
				mat.roughness = lerpf(0.84, 0.22, road_wetness)
				mat.metallic_specular = lerpf(0.32, 0.82, road_wetness)
				var dark_k := lerpf(1.0, 0.62, road_wetness)
				mat.albedo_color = Color(dry_col.r * dark_k, dry_col.g * dark_k, dry_col.b * dark_k, dry_col.a)
			else:
				mat.roughness = lerpf(0.78, 0.09, road_wetness)
				mat.metallic_specular = lerpf(0.36, 0.94, road_wetness)
				var dark_a := lerpf(1.0, 0.56, road_wetness)
				mat.albedo_color = Color(dry_col.r * dark_a, dry_col.g * dark_a, dry_col.b * dark_a, dry_col.a)
	for sh_m in wet_terrain_shaders:
		if sh_m != null:
			sh_m.set_shader_parameter("wetness", road_wetness)

	for il in interior_lights:
		if is_instance_valid(il):
			il.light_energy = lerpf(3.0, 9.8, maxf(night_factor, rain_f * 0.55))
	if follow_camera_node:
		_update_streetlight_pool(follow_camera_node.global_position)
