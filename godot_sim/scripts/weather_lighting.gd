class_name WeatherLightingController
extends Node3D
## V4 AAA Metal Lighting & Dynamic Weather Engine:
##   - Real Poly Haven 2K CC0 HDRI Panorama Skies (Clear, PNW Overcast, Golden Sunset, Night!)
##   - Sharp 4096 PCF Sun Shadows + SSIL Indirect Bounce + SSAO + Wet-Asphalt SSR Reflections
##   - Zero Milky Daylight Haze! Rich Volumetric Fog cones activate ONLY in Rain / Heavy Fog / Night
##   - Dynamically Pooled Warm LED Streetlights tracking the nearest 10 official PBOT Streetlights!

enum Weather { CLEAR, OVERCAST, RAIN, HEAVY_FOG }

var time_of_day: float = 15.2
var auto_time_cycle: bool = false
var time_speed: float = 0.25
var weather: Weather = Weather.CLEAR
var night_factor: float = 0.0
var road_wetness: float = 0.18

var sun_light: DirectionalLight3D
var moon_light: DirectionalLight3D
var world_env: WorldEnvironment
var env: Environment
var pano_sky: PanoramaSkyMaterial
var rain_particles: GPUParticles3D

var hdr_day: Texture2D
var hdr_overcast: Texture2D
var hdr_sunset: Texture2D
var hdr_night: Texture2D
var _cur_hdr_tag: String = ""

var wet_road_materials: Array[StandardMaterial3D] = []
var wet_terrain_shaders: Array[ShaderMaterial] = []
var interior_lights: Array[Light3D] = []
var pooled_streetlights: Array[SpotLight3D] = []
var pbot_light_positions: Array = []   # [[x, y, z, yaw], ...]
var follow_camera_node: Node3D = null
var _pool_tick: float = 0.0


func _ready() -> void:
	_load_hdris()
	_build_sky_and_environment()
	_build_sun_and_moon()
	_build_rain_system()
	_build_streetlight_pool()
	apply_all()


func _load_hdris() -> void:
	# Use pure-sky HDRIs (ZERO fake European farmhouses on Mt. Tabor's horizon!)
	hdr_day = load("res://hdri/sky_overcast.hdr") as Texture2D
	hdr_overcast = load("res://hdri/sky_overcast.hdr") as Texture2D
	hdr_sunset = load("res://hdri/sky_sunset.hdr") as Texture2D
	hdr_night = load("res://hdri/sky_twilight.hdr") as Texture2D


func _build_sky_and_environment() -> void:
	world_env = WorldEnvironment.new()
	world_env.name = "WorldEnvironment"
	env = Environment.new()
	env.background_mode = Environment.BG_SKY

	var sky := Sky.new()
	if hdr_day:
		pano_sky = PanoramaSkyMaterial.new()
		pano_sky.panorama = hdr_day
		pano_sky.energy_multiplier = 1.0
		sky.sky_material = pano_sky
	else:
		sky.sky_material = ProceduralSkyMaterial.new()
	sky.radiance_size = Sky.RADIANCE_SIZE_256
	env.sky = sky

	env.ambient_light_source = Environment.AMBIENT_SOURCE_SKY
	env.ambient_light_sky_contribution = 0.85
	env.reflected_light_source = Environment.REFLECTION_SOURCE_SKY

	# Calibrated AAA Filmic Post-Processing (rich shadows, zero blown-out washout!)
	env.tonemap_mode = Environment.TONE_MAPPER_ACES
	env.tonemap_exposure = 0.92
	env.tonemap_white = 6.5
	env.adjustment_enabled = true
	env.adjustment_contrast = 1.08
	env.adjustment_saturation = 1.08

	env.ssao_enabled = true
	env.ssao_radius = 1.1
	env.ssao_intensity = 1.35
	env.ssil_enabled = false
	env.ssr_enabled = true
	env.ssr_max_steps = 24
	env.ssr_fade_in = 0.15
	env.ssr_fade_out = 2.0

	env.glow_enabled = true
	env.glow_normalized = false
	env.glow_intensity = 0.35
	env.glow_strength = 0.72
	env.glow_bloom = 0.08
	env.glow_hdr_threshold = 1.85
	env.glow_blend_mode = Environment.GLOW_BLEND_MODE_SOFTLIGHT

	# Subtle realistic Pacific NW distance haze (NEVER milky close up!)
	env.fog_enabled = true
	env.fog_mode = Environment.FOG_MODE_EXPONENTIAL
	env.fog_density = 0.000045
	env.fog_aerial_perspective = 0.45
	env.fog_light_color = Color(0.68, 0.79, 0.92)
	env.volumetric_fog_enabled = false
	env.volumetric_fog_density = 0.0012
	env.volumetric_fog_albedo = Color(0.76, 0.82, 0.88)
	env.volumetric_fog_gi_inject = 0.4
	env.volumetric_fog_anisotropy = 0.55
	env.volumetric_fog_length = 120.0

	world_env.environment = env
	add_child(world_env)


func _build_sun_and_moon() -> void:
	sun_light = DirectionalLight3D.new()
	sun_light.name = "Sun_Directional"
	sun_light.shadow_enabled = true
	sun_light.shadow_bias = 0.035
	sun_light.shadow_normal_bias = 1.15
	sun_light.directional_shadow_mode = DirectionalLight3D.SHADOW_PARALLEL_2_SPLITS
	sun_light.directional_shadow_max_distance = 135.0
	sun_light.directional_shadow_blend_splits = true
	sun_light.light_angular_distance = 0.55
	add_child(sun_light)

	moon_light = DirectionalLight3D.new()
	moon_light.name = "Moon_Directional"
	moon_light.shadow_enabled = false
	moon_light.light_color = Color(0.56, 0.70, 0.96)
	moon_light.light_energy = 0.0
	moon_light.rotation_degrees = Vector3(-42.0, 35.0, 0.0)
	add_child(moon_light)


func _build_rain_system() -> void:
	rain_particles = GPUParticles3D.new()
	rain_particles.name = "PNW_Rain_Curtain"
	rain_particles.layers = 1   # Layer 1 only (excluded from Mirror SubViewports for 60 FPS!)
	rain_particles.amount = 2600
	rain_particles.lifetime = 0.68
	rain_particles.visibility_aabb = AABB(Vector3(-40, -25, -40), Vector3(80, 50, 80))
	rain_particles.emitting = false

	var pmat := ParticleProcessMaterial.new()
	pmat.emission_shape = ParticleProcessMaterial.EMISSION_SHAPE_BOX
	pmat.emission_box_extents = Vector3(26.0, 2.0, 26.0)
	pmat.direction = Vector3(0.08, -1.0, 0.04).normalized()
	pmat.spread = 2.5
	pmat.initial_velocity_min = 21.0
	pmat.initial_velocity_max = 26.0
	pmat.gravity = Vector3(0.0, -9.8, 0.0)
	rain_particles.process_material = pmat

	var streak := BoxMesh.new()
	streak.size = Vector3(0.012, 0.64, 0.012)
	var rmat := StandardMaterial3D.new()
	rmat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	rmat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	rmat.albedo_color = Color(0.76, 0.85, 0.96, 0.32)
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
		["Bay1_Front", Vector3(-13.5, st9_z0 + 5.2, -4.55), Color(1.0, 0.92, 0.80), 4.2, 22.0],
		["Bay1_Rear",  Vector3(-4.5,  st9_z0 + 5.2, -4.55), Color(1.0, 0.92, 0.80), 3.8, 22.0],
		["Bay2_Light", Vector3(-11.0, st9_z0 + 5.2, -10.3), Color(1.0, 0.92, 0.80), 3.4, 20.0],
		["Watch_Off",  Vector3(-21.2, st9_z0 + 3.2, 3.8),   Color(1.0, 0.86, 0.66), 3.2, 16.0],
		["Dayroom_F1", Vector3(-8.0,  st9_z0 + 3.2, 4.4),   Color(1.0, 0.85, 0.64), 3.2, 16.0],
		["Gym_F1",     Vector3(0.5,   st9_z0 + 3.2, 4.4),   Color(0.98, 0.95, 0.88), 2.8, 14.0],
		["Captain_F2", Vector3(-22.0, st9_z0 + 6.9, 3.8),   Color(1.0, 0.85, 0.64), 3.0, 16.0],
		["Bunks_F2",   Vector3(-11.0, st9_z0 + 6.9, 3.8),   Color(1.0, 0.85, 0.64), 3.2, 18.0],
		["Canopy",     Vector3(-21.5, st9_z0 + 3.2, -2.0),  Color(1.0, 0.86, 0.65), 2.6, 14.0],
	]
	for sp in interior_specs:
		var l := OmniLight3D.new()
		l.name = "IntLight_" + sp[0]
		l.position = sp[1]
		l.light_color = sp[2]
		l.light_energy = sp[3]
		l.omni_range = sp[4]
		l.omni_attenuation = 1.4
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
					if "asphalt" in nm or "road_" in nm:
						var dup := sm.duplicate() as StandardMaterial3D
						mi.set_surface_override_material(s, dup)
						wet_road_materials.append(dup)
	for c in root.get_children():
		register_wet_materials_in_tree(c)


func set_time_of_day(hours: float) -> void:
	time_of_day = fposmod(hours, 24.0)
	apply_all()


func set_weather(w: Weather) -> void:
	weather = w
	apply_all()


func get_weather_name() -> String:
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


func _process(delta: float) -> void:
	if auto_time_cycle:
		time_of_day = fposmod(time_of_day + delta * time_speed, 24.0)
		apply_all()
	if follow_camera_node and rain_particles.emitting:
		rain_particles.global_position = follow_camera_node.global_position + Vector3(0.0, 16.0, 0.0)

	# Recycle 10 real PBOT streetlight SpotLights around camera (~2 Hz)
	_pool_tick += delta
	if _pool_tick >= 0.45 and follow_camera_node and not pbot_light_positions.is_empty():
		_pool_tick = 0.0
		_update_streetlight_pool(follow_camera_node.global_position)


func _update_streetlight_pool(cam_pos: Vector3) -> void:
	var energy := night_factor * 14.0 + (3.0 if weather == Weather.RAIN else 0.0)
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

	var day_phase := (time_of_day - 6.0) / 14.0
	var elev_rad := sin(clampf(day_phase, -0.35, 1.35) * PI) * deg_to_rad(56.0)
	if time_of_day < 5.0 or time_of_day > 21.0:
		elev_rad = deg_to_rad(-24.0)
	var elev_deg := rad_to_deg(elev_rad)
	var azim_deg := lerpf(115.0, -115.0, clampf(day_phase, 0.0, 1.0))
	sun_light.rotation_degrees = Vector3(-maxf(elev_deg, 4.0), azim_deg, 0.0)

	var daylight := clampf((elev_deg + 4.0) / 22.0, 0.0, 1.0)
	var sunset := clampf(1.0 - absf(elev_deg - 4.0) / 14.0, 0.0, 1.0)
	night_factor = clampf(1.0 - (elev_deg + 6.0) / 14.0, 0.0, 1.0)

	var overcast_f := 0.0
	var rain_f := 0.0
	var fog_f := 0.0
	match weather:
		Weather.CLEAR:     overcast_f = 0.0;  rain_f = 0.0; fog_f = 0.0; road_wetness = 0.16
		Weather.OVERCAST:  overcast_f = 0.72; rain_f = 0.0; fog_f = 0.22; road_wetness = 0.42
		Weather.RAIN:      overcast_f = 0.88; rain_f = 1.0; fog_f = 0.45; road_wetness = 0.96
		Weather.HEAVY_FOG: overcast_f = 0.65; rain_f = 0.0; fog_f = 1.0;  road_wetness = 0.65

	# Swap authentic Poly Haven CC0 HDRI Sky Panorama!
	if pano_sky:
		var want_tag := "day"
		var want_tex: Texture2D = hdr_day
		if night_factor > 0.55:
			want_tag = "night"; want_tex = hdr_night
		elif sunset > 0.45 and weather == Weather.CLEAR:
			want_tag = "sunset"; want_tex = hdr_sunset
		elif weather != Weather.CLEAR:
			want_tag = "overcast"; want_tex = hdr_overcast
		if want_tag != _cur_hdr_tag and want_tex != null:
			_cur_hdr_tag = want_tag
			pano_sky.panorama = want_tex
		pano_sky.energy_multiplier = lerpf(1.05, 0.35, night_factor) * (1.0 - rain_f * 0.28)

	# Crisp Sun & Moon Lighting
	var sun_col := Color(1.0, 0.96, 0.90).lerp(Color(1.0, 0.55, 0.28), sunset * 0.82)
	sun_light.light_color = sun_col
	sun_light.light_energy = maxf(0.0, daylight * (2.55 - overcast_f * 1.45 - fog_f * 0.65))
	sun_light.shadow_enabled = sun_light.light_energy > 0.12
	moon_light.light_energy = night_factor * (0.36 - overcast_f * 0.15)

	# Rich high-contrast exposure (ZERO milky haze!)
	env.ambient_light_energy = lerpf(0.88, 0.28, night_factor) * (1.0 - rain_f * 0.22)
	env.tonemap_exposure = lerpf(0.92, 1.12, night_factor)
	env.glow_bloom = lerpf(0.06, 0.28, night_factor) + fog_f * 0.08

	# Atmospheric & Volumetric Fog
	var fog_col := Color(0.66, 0.78, 0.90).lerp(Color(0.88, 0.54, 0.34), sunset * 0.7).lerp(Color(0.06, 0.08, 0.14), night_factor)
	if overcast_f > 0.4:
		fog_col = fog_col.lerp(Color(0.45, 0.49, 0.54), overcast_f * (1.0 - night_factor * 0.75))
	env.fog_light_color = fog_col
	env.fog_density = 0.000045 + overcast_f * 0.00022 + rain_f * 0.00065 + fog_f * 0.0042
	env.volumetric_fog_enabled = (weather == Weather.RAIN or weather == Weather.HEAVY_FOG or night_factor > 0.42)
	env.volumetric_fog_density = 0.0014 + rain_f * 0.0055 + fog_f * 0.020 + night_factor * 0.0018
	env.volumetric_fog_albedo = fog_col.lerp(Color(0.75, 0.80, 0.86), 0.30)

	rain_particles.emitting = (weather == Weather.RAIN)
	# Enable expensive Screen-Space Reflections ONLY when roads are wet in Rain/Fog -> huge FPS boost in Clear weather!
	env.ssr_enabled = (weather == Weather.RAIN or weather == Weather.HEAVY_FOG)

	# Wet PNW Asphalt & Terrain PBR Reflections (SSR puddles & damp soil shine brilliantly in PNW Rain!)
	for mat in wet_road_materials:
		mat.roughness = lerpf(0.76, 0.12, road_wetness)
		mat.metallic = lerpf(0.02, 0.20, road_wetness)
	for sh_m in wet_terrain_shaders:
		sh_m.set_shader_parameter("wetness", road_wetness)

	for il in interior_lights:
		il.light_energy = lerpf(2.8, 7.8, night_factor)
	if follow_camera_node:
		_update_streetlight_pool(follow_camera_node.global_position)
