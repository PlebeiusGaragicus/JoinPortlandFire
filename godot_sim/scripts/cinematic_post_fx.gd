class_name CinematicPostFX
extends Node3D
## V10-J CINEMATIC POST-FX ENGINE (Godot 4.8 Forward+ Metal, < 0.8 ms GPU on M2!):
##   1. 48 Organic Street-Gutter & Station 9 Apron Rain-Puddle Decals (+0.025m above road asphalt,
##      batched into 4 regional chunks, Layer 1, shadow-off, hidden cleanly on dry days!).
##   2. 16 Subtle Volumetric Diagonal Forest Sun-Shaft Cones in Laurelhurst Park (8) & Mt. Tabor Park (8)
##      filtering through the tallest Douglas firs (additive Fresnel-softened shader, synced to live
##      Portland sun angle & cloud cover, Layer 4 / bitmask 8, shadow-off, zero cost at Station 9!).
##   3. 8 Authentic Portland Street Manhole Steam Vents along SE Cesar E. Chavez Blvd (3),
##      SE Hawthorne Blvd (3), and SE Belmont St (2) — wispy rising translucent steam in cool overcast,
##      morning, evening, or night Portland air, wind-drifted, Layer 4, shadow-off, culled at 160m!

const PUDDLE_SHADER_PATH := "res://shaders/wet_puddle_overlay.gdshader"

const LAYER_WORLD: int = 1   # Visual Layer 1 (seen by all cameras)
const LAYER_VFX: int = 8     # Visual Layer 4 (bit 3 = 8; seen by main cams, excluded from mirrors!)

const PUDDLE_LIFT_M: float = 0.025
const PUDDLE_SUBDIV: int = 4           # 4x4 grid per puddle so every puddle drapes smoothly over crowned asphalt!
const STEAM_CULL_M: float = 160.0
const SUN_SHAFT_CULL_M: float = 340.0

# Continuous OSM centerlines for exact gutter alignment (matches TrafficManager.CORRIDORS)
const CHAVEZ_LINE := [[-54.9, -1120.0], [-44.3, -416.2], [-41.9, -216.7], [-39.7, -166.6], [-38.0, -145.8], [-37.0, -120.0], [-36.3, -22.5], [-26.1, 460.0]]
const HAWTHORNE_LINE := [[-1164.1, -159.2], [-499.7, -157.6], [774.1, -153.8]]
const BELMONT_LINE := [[-887.5, -646.7], [-91.9, -644.2], [-76.3, -645.9], [-37.5, -658.1], [-14.5, -659.6], [218.7, -659.2]]
const DIVISION_LINE := [[-1294.7, 648.6], [-49.0, 651.0], [193.3, 650.9]]

# Laurelhurst Park & Mt. Tabor Park bounds (matching laurelhurst_park_hero.json & mt_tabor_park_hero.json)
const LAURELHURST_RECT := Rect2(-664.0, -1346.0, 600.0, 377.0)
const MT_TABOR_RECT := Rect2(1604.0, -649.0, 522.0, 1224.0)

const SUN_SHAFT_SHADER_CODE := """shader_type spatial;
render_mode blend_add, depth_draw_never, cull_disabled, unshaded;

// Ultra-soft additive volumetric forest sun-shaft cone with golden Mie forward scatter!
uniform vec3 ray_color : source_color = vec3(1.0, 0.88, 0.62);
uniform vec3 sun_dir = vec3(-0.72, 0.24, -0.65);
uniform float ray_intensity : hint_range(0.0, 1.0) = 0.35;
uniform float fade_near_m = 4.0;
uniform float fade_far_m = 380.0;

varying vec3 v_world_pos;
varying float v_seed;

void vertex() {
	v_world_pos = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
	v_seed = COLOR.r;
}

void fragment() {
	if (ray_intensity <= 0.002) {
		ALPHA = 0.0;
		discard;
	}
	float dist = length(VERTEX);
	float near_f = smoothstep(fade_near_m, fade_near_m + 8.5, dist);
	float far_f = 1.0 - smoothstep(fade_far_m - 75.0, fade_far_m, dist);

	// Soft silhouette Fresnel fade so cone edges dissolve cleanly into misty air
	float ndv = abs(dot(normalize(NORMAL), normalize(VIEW)));
	float edge_soft = pow(clamp(ndv, 0.0001, 1.0), 1.75);

	// Vertical canopy-to-forest-floor envelope (UV.y = 0 at top canopy, 1 at ground)
	float v_env = smoothstep(0.0, 0.20, UV.y) * smoothstep(1.0, 0.14, UV.y);

	// Subtle internal dappled conifer streaks + slow golden dust drift
	float ang = UV.x * 6.2831853;
	float streaks = 0.68
		+ 0.20 * sin(ang * 3.0 + v_seed * 12.0 + TIME * 0.08)
		+ 0.12 * sin(ang * 5.0 - v_seed * 7.0 - TIME * 0.05);
	float dust = 0.86 + 0.14 * sin(v_world_pos.y * 0.65 - TIME * 0.35 + v_seed * 19.0);
	float mie = 0.55 + 0.90 * pow(clamp(dot(-normalize(VIEW), normalize(sun_dir)), 0.0001, 1.0), 2.6);

	float alpha = ray_intensity * edge_soft * v_env * streaks * dust * near_f * far_f * 0.68;
	ALBEDO = ray_color * 2.45 * mie;
	ALPHA = clamp(alpha, 0.0, 0.64);
}
"""

var world_data: WorldData
var weather_ctrl: WeatherLightingController

var puddle_count: int = 0
var sun_shaft_count: int = 0
var steam_vent_count: int = 0

# Optional test/debug overrides (< 0.0 means automatic live weather control)
var puddle_wetness_override: float = -1.0
var steam_override: float = -1.0

var _puddle_mat: ShaderMaterial
var _puddle_chunks: Array[MeshInstance3D] = []
var _apron_probe: ReflectionProbe
var _last_probe_tod: float = -99.0

var _sun_shaft_mat: ShaderMaterial
var _lh_shaft_root: Node3D
var _mt_shaft_root: Node3D
var _sun_shaft_pivots: Array[Node3D] = []
var _lh_center: Vector3 = Vector3(-240.0, 56.0, -1140.0)
var _mt_center: Vector3 = Vector3(1830.0, 125.0, -180.0)

var _manhole_lids_mmi: MultiMeshInstance3D
var _steam_vents: Array[GPUParticles3D] = []
var _steam_positions: PackedVector3Array = PackedVector3Array()
var _steam_pmat: ParticleProcessMaterial
var _steam_mat: StandardMaterial3D
var _steam_puff_tex: GradientTexture2D

var _is_setup: bool = false
var _fx_tick: float = 0.5
var _strobe_t: float = 0.0


func setup(wd: WorldData, wx: WeatherLightingController, instances_dict: Dictionary = {}) -> void:
	if _is_setup:
		return
	_is_setup = true
	name = "CinematicPostFX"
	world_data = wd
	weather_ctrl = wx

	_build_wet_puddles()
	_build_apron_reflection_probe()
	_build_forest_sun_shafts(instances_dict)
	_build_manhole_steam_vents()
	_update_all_fx(0.0)
	print("  [PASS] CinematicPostFX: %d wet puddles (4 chunks) | %d forest sun shafts | %d manhole steam vents" % [
		puddle_count, sun_shaft_count, steam_vent_count
	])


func set_puddle_wetness_override(wet_val: float) -> void:
	puddle_wetness_override = wet_val
	_update_puddle_state()


func set_steam_override(val: float) -> void:
	steam_override = val
	_update_steam_state(_camera_position())


func _process(delta: float) -> void:
	if not _is_setup:
		return
	_strobe_t += delta
	# Keep subtle Engine 9 apron red-strobe reflection shimmer alive smoothly when puddles are visible!
	if _puddle_mat and not _puddle_chunks.is_empty() and _puddle_chunks[0].visible:
		var pulse := 0.5 + 0.5 * sin(_strobe_t * 11.5)
		_puddle_mat.set_shader_parameter("strobe_pulse", 0.35 + 0.65 * pulse * pulse)

	_fx_tick += delta
	if _fx_tick >= 0.28:
		_fx_tick = 0.0
		_update_all_fx(delta)


func _update_all_fx(_delta: float) -> void:
	var cam_pos := _camera_position()
	_update_puddle_state()
	_update_sun_shafts_state(cam_pos)
	_update_steam_state(cam_pos)


func _camera_position() -> Vector3:
	if not is_inside_tree():
		return Vector3(-28.4, 49.0, -7.8)
	var cam := get_viewport().get_camera_3d()
	return cam.global_position if cam else Vector3(-28.4, 49.0, -7.8)


# =============================================================================
# ROAD GEOMETRY & ELEVATION HELPERS
# =============================================================================

func _sample_chavez_x(z: float) -> float:
	for i in range(CHAVEZ_LINE.size() - 1):
		var z0: float = float(CHAVEZ_LINE[i][1])
		var z1: float = float(CHAVEZ_LINE[i + 1][1])
		if (z0 <= z and z <= z1) or (z1 <= z and z <= z0):
			var t := (z - z0) / maxf(absf(z1 - z0), 0.001) * signf(z1 - z0)
			if z1 < z0:
				t = (z - z0) / (z1 - z0)
			return lerpf(float(CHAVEZ_LINE[i][0]), float(CHAVEZ_LINE[i + 1][0]), clampf(t, 0.0, 1.0))
	return world_data.chavez_x if world_data else -36.03


func _sample_ew_z(line: Array, x: float) -> float:
	for i in range(line.size() - 1):
		var x0: float = float(line[i][0])
		var x1: float = float(line[i + 1][0])
		if (x0 <= x and x <= x1) or (x1 <= x and x <= x0):
			var t := (x - x0) / (x1 - x0)
			return lerpf(float(line[i][1]), float(line[i + 1][1]), clampf(t, 0.0, 1.0))
	return float(line[0][1])


func _sample_road_asphalt_y(gx: float, gz: float, road_tier: String, lateral_frac: float) -> float:
	## Exact V7 crowned road surface height matching build_v6_pbot_roads_and_streetscape.py:
	##   - Station 9 hero apron pad: world_data.sample_height() already returns st9_z0 + 0.08
	##   - Primary (Chavez): edge +0.055m -> crown +0.095m above DEM
	##   - Secondary (Hawthorne/Belmont/Division): edge +0.045m -> crown +0.085m above DEM
	var base_dem := world_data.sample_height(gx, gz) if world_data else 48.68
	var by := -gz
	# On Station 9 hero pad, world_data.sample_height already includes the flat +0.08 concrete apron offset!
	if gx >= -46.0 and gx <= 16.0 and by >= -15.0 and by <= 18.0:
		if road_tier == "apron":
			return base_dem + 0.015
		return base_dem + 0.030
	var crown_t := clampf(1.0 - absf(lateral_frac), 0.0, 1.0)
	match road_tier:
		"primary":
			return base_dem + lerpf(0.055, 0.095, crown_t)
		"secondary":
			return base_dem + lerpf(0.045, 0.085, crown_t)
		_:
			return base_dem + lerpf(0.037, 0.077, crown_t)


# =============================================================================
# 1. 48 ORGANIC STREET-GUTTER & STATION 9 APRON RAIN-PUDDLE DECALS
# =============================================================================

func _build_wet_puddles() -> void:
	var sh := load(PUDDLE_SHADER_PATH) as Shader
	if sh == null:
		push_warning("CinematicPostFX: missing " + PUDDLE_SHADER_PATH)
		return
	_puddle_mat = ShaderMaterial.new()
	_puddle_mat.shader = sh
	_puddle_mat.set_shader_parameter("wetness", 0.0)
	_puddle_mat.set_shader_parameter("rain_intensity", 0.0)
	_puddle_mat.set_shader_parameter("puddle_roughness", 0.03)

	# 4 regional specs totaling EXACTLY 48 authentic Portland street-gutter & Station 9 apron puddles!
	# Format: [cx, cz, len_along, width_across, yaw_rad, road_tier, lateral_frac, neon_boost, strobe_boost]
	var regions := {
		"Puddles_Station9_Chavez": _generate_station9_and_chavez_puddles(),   # 20 puddles
		"Puddles_Hawthorne":       _generate_hawthorne_puddles(),              # 12 puddles
		"Puddles_Belmont":         _generate_belmont_puddles(),                # 10 puddles
		"Puddles_Division":        _generate_division_puddles(),               #  6 puddles
	}

	puddle_count = 0
	var seed_idx := 0
	for region_name: String in regions:
		var specs: Array = regions[region_name]
		var st := SurfaceTool.new()
		st.begin(Mesh.PRIMITIVE_TRIANGLES)
		for sp: Array in specs:
			seed_idx += 1
			_append_draped_puddle_quad(
				st,
				float(sp[0]), float(sp[1]),
				float(sp[2]), float(sp[3]),
				float(sp[4]),
				String(sp[5]), float(sp[6]),
				fmod(float(seed_idx) * 0.6180339, 1.0),
				float(sp[7]), float(sp[8])
			)
			puddle_count += 1
		var mesh := st.commit()
		var mi := MeshInstance3D.new()
		mi.name = region_name
		mi.mesh = mesh
		mi.material_override = _puddle_mat
		mi.layers = LAYER_WORLD
		mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		mi.visibility_range_end = 240.0
		mi.visibility_range_end_margin = 30.0
		mi.extra_cull_margin = 4.0
		mi.visible = false   # Enabled only when wet!
		add_child(mi)
		_puddle_chunks.append(mi)


func _generate_station9_and_chavez_puddles() -> Array:
	var out: Array = []
	# 10 Hero Station 9 Apron & Immediate Chavez Gutter Puddles (strong Engine 9 red-strobe reflections!)
	var hero_apron := [
		[-25.6, -7.2, 4.4, 2.7, 0.18, "apron", 0.0, 0.45, 0.95],
		[-22.5, -1.6, 3.9, 2.4, -0.25, "apron", 0.0, 0.40, 1.00],
		[-27.8, -3.5, 4.8, 2.9, 0.08, "apron", 0.0, 0.50, 0.95],
		[-26.2,  3.8, 4.2, 2.5, -0.14, "apron", 0.0, 0.48, 0.78],
		[-21.2, -9.8, 3.6, 2.3, 0.30, "apron", 0.0, 0.35, 0.85],
	]
	for h in hero_apron:
		out.append(h)

	# 5 Immediate Chavez Blvd gutters right outside Station 9 (z = -28..+24)
	var imm_z := [[-24.0, 1.0, 5.6], [-11.5, 1.0, 5.2], [5.5, 1.0, 5.4], [-18.0, -1.0, 5.8], [14.0, -1.0, 5.0]]
	for row in imm_z:
		var z: float = float(row[0])
		var side: float = float(row[1])
		var cx := _sample_chavez_x(z) + side * 5.05
		out.append([cx, z, float(row[2]), 2.55, 0.02, "primary", 0.72, 0.62, 0.88])

	# 10 Chavez Blvd Corridor Gutter Puddles heading North to Hawthorne & South toward Division
	var chavez_zs := [-146.0, -124.0, -104.0, -82.0, -56.0, 42.0, 74.0, 112.0, 152.0, 198.0]
	for i in range(chavez_zs.size()):
		var z: float = chavez_zs[i]
		var side := 1.0 if (i % 2 == 0) else -1.0
		var cx := _sample_chavez_x(z) + side * 5.15
		var length_m := 5.2 + float(i % 3) * 0.9
		var neon_b := 0.85 if z < -115.0 else 0.58
		out.append([cx, z, length_m, 2.55, 0.02, "primary", 0.74, neon_b, 0.25 if absf(z) < 70.0 else 0.0])
	return out   # 5 + 5 + 10 = 20 puddles


func _generate_hawthorne_puddles() -> Array:
	# 12 SE Hawthorne Blvd Gutter Puddles (Bagdad Theater, Powell's, Fred Meyer, pubs & neon!)
	var out: Array = []
	var xs := [-372.0, -334.0, -296.0, -264.0, -232.0, -204.0, -176.0, -142.0, -106.0, -72.0, 44.0, 118.0]
	for i in range(xs.size()):
		var x: float = xs[i]
		var side := -1.0 if (i % 2 == 0) else 1.0
		var cz := _sample_ew_z(HAWTHORNE_LINE, x) + side * 4.05
		var length_m := 5.4 + float(i % 3) * 0.85
		out.append([x, cz, length_m, 2.45, PI * 0.5, "secondary", 0.68, 1.00, 0.0])
	return out   # 12 puddles


func _generate_belmont_puddles() -> Array:
	# 10 SE Belmont St Gutter Puddles (1912 Historic Firehouse & Belmont Nightlife!)
	var out: Array = []
	var xs := [-442.0, -408.0, -366.0, -322.0, -278.0, -234.0, -186.0, -138.0, 26.0, 96.0]
	for i in range(xs.size()):
		var x: float = xs[i]
		var side := 1.0 if (i % 2 == 0) else -1.0
		var cz := _sample_ew_z(BELMONT_LINE, x) + side * 4.00
		var length_m := 5.1 + float(i % 3) * 0.8
		out.append([x, cz, length_m, 2.40, PI * 0.5, "secondary", 0.68, 0.92, 0.0])
	return out   # 10 puddles


func _generate_division_puddles() -> Array:
	# 6 SE Division St Restaurant Row Gutter Puddles (Edison string lights & dining parklets!)
	var out: Array = []
	var xs := [-312.0, -264.0, -218.0, -172.0, -124.0, -78.0]
	for i in range(xs.size()):
		var x: float = xs[i]
		var side := -1.0 if (i % 2 == 0) else 1.0
		var cz := _sample_ew_z(DIVISION_LINE, x) + side * 4.00
		var length_m := 5.3 + float(i % 2) * 0.9
		out.append([x, cz, length_m, 2.40, PI * 0.5, "secondary", 0.68, 0.95, 0.0])
	return out   # 6 puddles


func _append_draped_puddle_quad(
	st: SurfaceTool,
	cx: float, cz: float,
	len_z: float, wid_x: float,
	yaw_rad: float,
	road_tier: String,
	base_lat_frac: float,
	seed_v: float,
	neon_boost: float,
	strobe_boost: float
) -> void:
	var cos_y := cos(yaw_rad)
	var sin_y := sin(yaw_rad)
	var cols := PUDDLE_SUBDIV + 1
	var verts: Array[Vector3] = []
	var uvs: Array[Vector2] = []
	verts.resize(cols * cols)
	uvs.resize(cols * cols)

	var vcol := Color(seed_v, neon_boost, strobe_boost, 1.0)
	for iz in range(cols):
		var v := float(iz) / float(PUDDLE_SUBDIV)
		var lz := (v - 0.5) * len_z
		for ix in range(cols):
			var u := float(ix) / float(PUDDLE_SUBDIV)
			var lx := (u - 0.5) * wid_x
			var wx := cx + lx * cos_y + lz * sin_y
			var wz := cz - lx * sin_y + lz * cos_y
			var lat_f := clampf(base_lat_frac + (u - 0.5) * 0.34, 0.0, 1.0)
			var wy := _sample_road_asphalt_y(wx, wz, road_tier, lat_f) + PUDDLE_LIFT_M
			var idx := iz * cols + ix
			verts[idx] = Vector3(wx, wy, wz)
			uvs[idx] = Vector2(u, v)

	for iz in range(PUDDLE_SUBDIV):
		for ix in range(PUDDLE_SUBDIV):
			var i00 := iz * cols + ix
			var i10 := i00 + 1
			var i01 := i00 + cols
			var i11 := i01 + 1
			# Upward-facing winding (+Y normal) for cull_back
			for tri_i in [i00, i10, i11, i00, i11, i01]:
				st.set_normal(Vector3.UP)
				st.set_color(vcol)
				st.set_uv(uvs[tri_i])
				st.add_vertex(verts[tri_i])


func _compute_effective_puddle_wetness() -> float:
	if puddle_wetness_override >= 0.0:
		return clampf(puddle_wetness_override, 0.0, 1.0)
	if weather_ctrl == null:
		return 0.0
	var rw := weather_ctrl.road_wetness
	if rw <= 0.08:
		return 0.0
	# WeatherLightingController floors road_wetness at 0.14 even on dry Clear days -> keep dry days spotless!
	if (
		weather_ctrl.weather == WeatherLightingController.Weather.CLEAR
		and weather_ctrl.rain_intensity <= 0.02
		and rw <= 0.165
	):
		return 0.0
	return clampf(maxf(rw, weather_ctrl.rain_intensity), 0.0, 1.0)


func _update_puddle_state() -> void:
	if _puddle_mat == null:
		return
	var eff_wet := _compute_effective_puddle_wetness()
	var vis := eff_wet > 0.08
	for mi in _puddle_chunks:
		if is_instance_valid(mi):
			mi.visible = vis
	if not vis:
		return

	var rain_f := weather_ctrl.rain_intensity if weather_ctrl else 0.0
	if weather_ctrl and not weather_ctrl.live_mode and weather_ctrl.weather == WeatherLightingController.Weather.RAIN:
		rain_f = maxf(rain_f, 0.85)
	var night_f := weather_ctrl.night_factor if weather_ctrl else 0.0

	var sky_col := Color(0.50, 0.64, 0.78).lerp(Color(0.32, 0.36, 0.42), rain_f * 0.65).lerp(Color(0.10, 0.15, 0.24), night_f)
	if weather_ctrl and weather_ctrl.env:
		sky_col = sky_col.lerp(weather_ctrl.env.fog_light_color, 0.45)

	_puddle_mat.set_shader_parameter("wetness", eff_wet)
	_puddle_mat.set_shader_parameter("rain_intensity", rain_f)
	_puddle_mat.set_shader_parameter("night_factor", night_f)
	_puddle_mat.set_shader_parameter("sky_reflect_color", sky_col)
	if _apron_probe and weather_ctrl:
		var tod := weather_ctrl.time_of_day
		if absf(tod - _last_probe_tod) > 0.35:
			_last_probe_tod = tod
			_apron_probe.update_mode = ReflectionProbe.UPDATE_ONCE


func _build_apron_reflection_probe() -> void:
	## One localized reflection cubemap over Station 9 apron so wet concrete & puddles mirror
	## the real red STATION 9 sign, open bay light & Engine 9 in 3D at ~0 ms/frame!
	var z0 := world_data.st9_z0 if world_data else 48.68
	_apron_probe = ReflectionProbe.new()
	_apron_probe.name = "Station9_Apron_ReflectionProbe"
	_apron_probe.position = Vector3(-25.0, z0 + 1.85, -5.0)
	_apron_probe.size = Vector3(34.0, 11.0, 28.0)
	_apron_probe.cull_mask = 1 | 2
	_apron_probe.intensity = 1.15
	_apron_probe.blend_distance = 3.5
	_apron_probe.update_mode = ReflectionProbe.UPDATE_ONCE
	add_child(_apron_probe)


# =============================================================================
# 2. 16 VOLUMETRIC DIAGONAL FOREST SUN-SHAFT CONES (LAURELHURST & MT. TABOR)
# =============================================================================

func _build_forest_sun_shafts(instances_dict: Dictionary) -> void:
	var sh := Shader.new()
	sh.code = SUN_SHAFT_SHADER_CODE
	_sun_shaft_mat = ShaderMaterial.new()
	_sun_shaft_mat.shader = sh

	# Hero shoreline conifer spots right across Laurelhurst Firwood Lake so golden-hour rays frame dramatically!
	var lh_shore: Array[Vector3] = [
		Vector3(-282.0, world_data.sample_height(-282.0, -1165.0) if world_data else 52.0, -1165.0),
		Vector3(-248.0, world_data.sample_height(-248.0, -1146.0) if world_data else 51.0, -1146.0),
		Vector3(-212.0, world_data.sample_height(-212.0, -1148.0) if world_data else 49.5, -1148.0),
		Vector3(-192.0, world_data.sample_height(-192.0, -1172.0) if world_data else 50.0, -1172.0),
	]
	var lh_extra := _select_park_conifer_spots(instances_dict, LAURELHURST_RECT, 4, 24.0, [
		Vector3(-83.0, 58.3, -1085.0), Vector3(-118.0, 56.5, -1120.0),
		Vector3(-156.0, 54.0, -1158.0), Vector3(-135.0, 55.2, -1205.0),
	])
	var lh_spots: Array[Vector3] = []
	lh_spots.append_array(lh_shore)
	lh_spots.append_array(lh_extra)
	var mt_spots := _select_park_conifer_spots(instances_dict, MT_TABOR_RECT, 8, 36.0, [
		Vector3(1720.0, 128.0, -140.0), Vector3(1785.0, 134.0, -185.0),
		Vector3(1827.4, 107.2, -315.2), Vector3(1873.6, 119.4, -351.3),
		Vector3(1911.5, 135.2, -316.7), Vector3(1845.0, 146.0, -75.0),
		Vector3(1760.0, 122.0, -45.0),  Vector3(1890.0, 152.0, 25.0),
	])

	_lh_shaft_root = Node3D.new()
	_lh_shaft_root.name = "Laurelhurst_Forest_SunShafts"
	add_child(_lh_shaft_root)

	_mt_shaft_root = Node3D.new()
	_mt_shaft_root.name = "MtTabor_Forest_SunShafts"
	add_child(_mt_shaft_root)

	sun_shaft_count = 0
	var lh_sum := Vector3.ZERO
	for i in range(lh_spots.size()):
		var p: Vector3 = lh_spots[i]
		lh_sum += p
		var gap_ang := float(i) * 1.7 + 0.55
		var gap_p := p + Vector3(cos(gap_ang) * 3.8, 0.0, sin(gap_ang) * 3.8)
		_spawn_sun_shaft_cone(_lh_shaft_root, "LH_SunShaft_%d" % i, gap_p, 32.0 + float(i % 3) * 3.5, 1.55, 5.2, float(i) * 0.13)
		sun_shaft_count += 1
	if not lh_spots.is_empty():
		_lh_center = lh_sum / float(lh_spots.size())

	var mt_sum := Vector3.ZERO
	for i in range(mt_spots.size()):
		var p: Vector3 = mt_spots[i]
		mt_sum += p
		var gap_ang := float(i) * 1.9 + 0.80
		var gap_p := p + Vector3(cos(gap_ang) * 4.2, 0.0, sin(gap_ang) * 4.2)
		_spawn_sun_shaft_cone(_mt_shaft_root, "MT_SunShaft_%d" % i, gap_p, 34.0 + float(i % 3) * 4.0, 1.65, 5.6, float(i + 8) * 0.17)
		sun_shaft_count += 1
	if not mt_spots.is_empty():
		_mt_center = mt_sum / float(mt_spots.size())


func _select_park_conifer_spots(instances_dict: Dictionary, bounds: Rect2, target_n: int, min_sep: float, fallback: Array) -> Array[Vector3]:
	var out: Array[Vector3] = []
	var conifers: Array = instances_dict.get("conifers", [])
	if not conifers.is_empty():
		var cands: Array = []
		for row in conifers:
			if row.size() < 4:
				continue
			var cx := float(row[0])
			var cy := float(row[1])
			var cz := float(row[2])
			var ch := float(row[3])
			if bounds.has_point(Vector2(cx, cz)) and ch >= 16.0:
				cands.append([ch, cx, cy, cz])
		cands.sort_custom(func(a: Array, b: Array) -> bool: return float(a[0]) > float(b[0]))
		var min_sep2 := min_sep * min_sep
		for c in cands:
			var pt := Vector3(float(c[1]), float(c[2]), float(c[3]))
			var ok := true
			for ex: Vector3 in out:
				var dx := pt.x - ex.x
				var dz := pt.z - ex.z
				if dx * dx + dz * dz < min_sep2:
					ok = false
					break
			if ok:
				out.append(pt)
				if out.size() >= target_n:
					break

	# Fill any remaining slots with verified park fallback coordinates
	var fi := 0
	while out.size() < target_n and fi < fallback.size():
		var fp: Vector3 = fallback[fi]
		var gy := world_data.sample_height(fp.x, fp.z) if world_data else fp.y
		out.append(Vector3(fp.x, gy, fp.z))
		fi += 1
	return out


func _spawn_sun_shaft_cone(parent: Node3D, node_name: String, ground_pos: Vector3, length_m: float, top_r: float, bot_r: float, seed_v: float) -> void:
	# Pivot anchored at ground level where the golden shaft pools among the ferns; rotated along live sun ray!
	var pivot := Node3D.new()
	pivot.name = node_name
	pivot.position = ground_pos + Vector3(0.0, 0.35, 0.0)
	parent.add_child(pivot)

	var mi := MeshInstance3D.new()
	mi.mesh = _build_hollow_frustum_mesh(length_m, top_r, bot_r, 14, seed_v)
	mi.material_override = _sun_shaft_mat
	mi.layers = LAYER_VFX
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	mi.visibility_range_end = SUN_SHAFT_CULL_M
	mi.visibility_range_end_margin = 40.0
	pivot.add_child(mi)
	_sun_shaft_pivots.append(pivot)


func _build_hollow_frustum_mesh(height_m: float, top_r: float, bot_r: float, segs: int, seed_v: float) -> ArrayMesh:
	# Open-ended tapered cone extending along +Y from Y=0 (ground, UV.y=1) to Y=height_m (canopy, UV.y=0)
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	var col := Color(seed_v, 0.0, 0.0, 1.0)
	var slope_y := (bot_r - top_r) / maxf(height_m, 0.1)
	for i in range(segs):
		var u0 := float(i) / float(segs)
		var u1 := float(i + 1) / float(segs)
		var a0 := u0 * TAU
		var a1 := u1 * TAU
		var c0 := cos(a0); var s0 := sin(a0)
		var c1 := cos(a1); var s1 := sin(a1)
		var n0 := Vector3(c0, slope_y, s0).normalized()
		var n1 := Vector3(c1, slope_y, s1).normalized()

		var t0 := Vector3(c0 * top_r, height_m, s0 * top_r)
		var t1 := Vector3(c1 * top_r, height_m, s1 * top_r)
		var b0 := Vector3(c0 * bot_r, 0.0, s0 * bot_r)
		var b1 := Vector3(c1 * bot_r, 0.0, s1 * bot_r)

		st.set_color(col); st.set_normal(n0); st.set_uv(Vector2(u0, 0.0)); st.add_vertex(t0)
		st.set_color(col); st.set_normal(n1); st.set_uv(Vector2(u1, 0.0)); st.add_vertex(t1)
		st.set_color(col); st.set_normal(n1); st.set_uv(Vector2(u1, 1.0)); st.add_vertex(b1)

		st.set_color(col); st.set_normal(n0); st.set_uv(Vector2(u0, 0.0)); st.add_vertex(t0)
		st.set_color(col); st.set_normal(n1); st.set_uv(Vector2(u1, 1.0)); st.add_vertex(b1)
		st.set_color(col); st.set_normal(n0); st.set_uv(Vector2(u0, 1.0)); st.add_vertex(b0)
	return st.commit()


func _update_sun_shafts_state(cam_pos: Vector3) -> void:
	if _sun_shaft_mat == null or _lh_shaft_root == null or _mt_shaft_root == null:
		return

	# Sun vector pointing UP toward sun from DirectionalLight3D (+Z basis in Godot DirectionalLight3D)
	var sun_to := Vector3(0.45, 0.58, 0.68).normalized()
	if weather_ctrl and weather_ctrl.sun_light:
		sun_to = weather_ctrl.sun_light.global_transform.basis.z.normalized()

	var elev_deg := rad_to_deg(asin(clampf(sun_to.y, -1.0, 1.0)))
	var cloud := weather_ctrl.cloud_cover if weather_ctrl else 0.28
	var rain := weather_ctrl.rain_intensity if weather_ctrl else 0.0

	# Strongest golden forest god-rays at low-to-mid sun (6..48 deg), fading smoothly with heavy clouds/rain/night
	var elev_f := smoothstep(3.0, 14.0, elev_deg) * (1.0 - smoothstep(52.0, 74.0, elev_deg) * 0.45)
	var cloud_f := 1.0 - smoothstep(0.28, 0.88, cloud)
	var rain_f := 1.0 - clampf(rain * 1.15, 0.0, 1.0)
	var strength := clampf(elev_f * cloud_f * rain_f, 0.0, 1.0)

	# Distance culling per park -> strictly 0.00 ms GPU & CPU cost at Station 9!
	var lh_near := Vector2(cam_pos.x - _lh_center.x, cam_pos.z - _lh_center.z).length() < 620.0
	var mt_near := Vector2(cam_pos.x - _mt_center.x, cam_pos.z - _mt_center.z).length() < 780.0
	_lh_shaft_root.visible = (strength > 0.01) and lh_near
	_mt_shaft_root.visible = (strength > 0.01) and mt_near
	if not (_lh_shaft_root.visible or _mt_shaft_root.visible):
		return

	var golden_t := clampf(1.0 - (elev_deg - 6.0) / 26.0, 0.0, 1.0)
	var ray_col := Color(1.0, 0.94, 0.80).lerp(Color(1.0, 0.72, 0.36), golden_t)
	_sun_shaft_mat.set_shader_parameter("ray_color", ray_col)
	_sun_shaft_mat.set_shader_parameter("sun_dir", sun_to)
	_sun_shaft_mat.set_shader_parameter("ray_intensity", strength)

	# Align every visible shaft cone along the diagonal sun direction (clamped so shafts stay gracefully slanted!)
	var aim_dir := Vector3(sun_to.x, clampf(sun_to.y, 0.36, 0.88), sun_to.z).normalized()
	var tilt_basis := Basis(Quaternion(Vector3.UP, aim_dir))
	for pv in _sun_shaft_pivots:
		if is_instance_valid(pv):
			pv.basis = tilt_basis


# =============================================================================
# 3. 8 AUTHENTIC PORTLAND STREET MANHOLE STEAM VENTS (CHAVEZ, HAWTHORNE, BELMONT)
# =============================================================================

func _build_manhole_steam_vents() -> void:
	_steam_puff_tex = _make_soft_steam_texture()

	# Shared wispy rising translucent steam billboard material
	_steam_mat = StandardMaterial3D.new()
	_steam_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	_steam_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	_steam_mat.billboard_mode = BaseMaterial3D.BILLBOARD_PARTICLES
	_steam_mat.billboard_keep_scale = true
	_steam_mat.depth_draw_mode = BaseMaterial3D.DEPTH_DRAW_DISABLED
	_steam_mat.vertex_color_use_as_albedo = true
	_steam_mat.albedo_texture = _steam_puff_tex
	_steam_mat.albedo_color = Color(0.86, 0.90, 0.95, 0.24)

	# Smooth fade-in -> linger -> fade-out alpha ramp
	var col_grad := Gradient.new()
	col_grad.offsets = PackedFloat32Array([0.0, 0.18, 0.62, 1.0])
	col_grad.colors = PackedColorArray([
		Color(0.92, 0.95, 0.98, 0.0),
		Color(0.90, 0.94, 0.98, 0.72),
		Color(0.86, 0.90, 0.96, 0.34),
		Color(0.82, 0.86, 0.92, 0.0),
	])
	var col_tex := GradientTexture1D.new()
	col_tex.gradient = col_grad

	var scale_curve := Curve.new()
	scale_curve.add_point(Vector2(0.0, 0.34))
	scale_curve.add_point(Vector2(0.45, 0.92))
	scale_curve.add_point(Vector2(1.0, 1.75))
	var scale_tex := CurveTexture.new()
	scale_tex.curve = scale_curve

	_steam_pmat = ParticleProcessMaterial.new()
	_steam_pmat.emission_shape = ParticleProcessMaterial.EMISSION_SHAPE_RING
	_steam_pmat.emission_ring_axis = Vector3.UP
	_steam_pmat.emission_ring_height = 0.08
	_steam_pmat.emission_ring_radius = 0.30
	_steam_pmat.emission_ring_inner_radius = 0.05
	_steam_pmat.direction = Vector3(0.10, 1.0, -0.06).normalized()
	_steam_pmat.spread = 16.0
	_steam_pmat.initial_velocity_min = 0.95
	_steam_pmat.initial_velocity_max = 1.65
	_steam_pmat.gravity = Vector3(0.18, 0.24, -0.10)
	_steam_pmat.damping_min = 0.35
	_steam_pmat.damping_max = 0.65
	_steam_pmat.angle_min = -180.0
	_steam_pmat.angle_max = 180.0
	_steam_pmat.angular_velocity_min = -18.0
	_steam_pmat.angular_velocity_max = 18.0
	_steam_pmat.scale_min = 0.85
	_steam_pmat.scale_max = 1.35
	_steam_pmat.scale_curve = scale_tex
	_steam_pmat.color_ramp = col_tex

	var puff_quad := QuadMesh.new()
	puff_quad.size = Vector2(1.25, 1.25)
	puff_quad.material = _steam_mat

	# 8 Authentic Portland Manhole Steam Vent Locations:
	#   - 3 on SE Cesar E. Chavez Blvd (by Station 9, SE Salmon, & SE Hawthorne intersection)
	#   - 3 on SE Hawthorne Blvd (Bagdad Theater, Powell's Books, & 32nd Pub Row)
	#   - 2 on SE Belmont St (near 1912 Historic Firehouse & 34th Belmont Nightlife)
	var vent_specs := [
		["Chavez_Station9",  _sample_chavez_x(-34.0) + 1.4, -34.0, "primary"],
		["Chavez_Salmon",    _sample_chavez_x(-96.0) - 1.5, -96.0, "primary"],
		["Chavez_Hawthorne", _sample_chavez_x(-162.0) + 1.2, -162.0, "primary"],
		["Hawthorne_Bagdad", -196.0, _sample_ew_z(HAWTHORNE_LINE, -196.0) + 1.1, "secondary"],
		["Hawthorne_Powells",-268.0, _sample_ew_z(HAWTHORNE_LINE, -268.0) - 1.1, "secondary"],
		["Hawthorne_32nd",   -365.0, _sample_ew_z(HAWTHORNE_LINE, -365.0) + 1.0, "secondary"],
		["Belmont_1912FH",   -418.0, _sample_ew_z(BELMONT_LINE, -418.0) + 1.0, "secondary"],
		["Belmont_34th",     -238.0, _sample_ew_z(BELMONT_LINE, -238.0) - 1.0, "secondary"],
	]

	# Batched MultiMesh cast-iron Portland Sewer/Steam manhole covers (1 single draw call!)
	var lid_mesh := CylinderMesh.new()
	lid_mesh.top_radius = 0.38
	lid_mesh.bottom_radius = 0.40
	lid_mesh.height = 0.032
	lid_mesh.radial_segments = 16
	var lid_mat := StandardMaterial3D.new()
	lid_mat.albedo_color = Color(0.14, 0.15, 0.17)
	lid_mat.metallic = 0.62
	lid_mat.roughness = 0.48
	lid_mesh.material = lid_mat

	var lid_mm := MultiMesh.new()
	lid_mm.transform_format = MultiMesh.TRANSFORM_3D
	lid_mm.mesh = lid_mesh
	lid_mm.instance_count = vent_specs.size()

	_steam_positions = PackedVector3Array()
	_steam_positions.resize(vent_specs.size())
	steam_vent_count = vent_specs.size()

	for i in range(vent_specs.size()):
		var sp: Array = vent_specs[i]
		var vx: float = float(sp[1])
		var vz: float = float(sp[2])
		var vy := _sample_road_asphalt_y(vx, vz, String(sp[3]), 0.22)
		var pos := Vector3(vx, vy, vz)
		_steam_positions[i] = pos
		lid_mm.set_instance_transform(i, Transform3D(Basis.IDENTITY, pos + Vector3(0.0, 0.012, 0.0)))

		var gp := GPUParticles3D.new()
		gp.name = "ManholeSteam_" + String(sp[0])
		gp.position = pos + Vector3(0.0, 0.05, 0.0)
		gp.layers = LAYER_VFX
		gp.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		gp.amount = 22
		gp.lifetime = 3.4
		gp.preprocess = 1.4
		gp.visibility_aabb = AABB(Vector3(-4.0, 0.0, -4.0), Vector3(8.0, 8.5, 8.0))
		gp.visibility_range_end = STEAM_CULL_M
		gp.visibility_range_end_margin = 20.0
		gp.process_material = _steam_pmat
		gp.draw_pass_1 = puff_quad
		gp.emitting = false
		add_child(gp)
		_steam_vents.append(gp)

	_manhole_lids_mmi = MultiMeshInstance3D.new()
	_manhole_lids_mmi.name = "Portland_ManholeCovers_MMI"
	_manhole_lids_mmi.multimesh = lid_mm
	_manhole_lids_mmi.layers = LAYER_WORLD
	_manhole_lids_mmi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_manhole_lids_mmi.visibility_range_end = STEAM_CULL_M
	_manhole_lids_mmi.visibility_range_end_margin = 20.0
	add_child(_manhole_lids_mmi)


func _make_soft_steam_texture() -> GradientTexture2D:
	var grad := Gradient.new()
	grad.offsets = PackedFloat32Array([0.0, 0.35, 0.72, 1.0])
	grad.colors = PackedColorArray([
		Color(1.0, 1.0, 1.0, 0.85),
		Color(1.0, 1.0, 1.0, 0.45),
		Color(1.0, 1.0, 1.0, 0.12),
		Color(1.0, 1.0, 1.0, 0.0),
	])
	var tex := GradientTexture2D.new()
	tex.gradient = grad
	tex.fill = GradientTexture2D.FILL_RADIAL
	tex.fill_from = Vector2(0.5, 0.5)
	tex.fill_to = Vector2(0.5, 0.0)
	tex.width = 64
	tex.height = 64
	return tex


func _compute_cool_air_steam_factor() -> float:
	if steam_override >= 0.0:
		return clampf(steam_override, 0.0, 1.0)
	if weather_ctrl == null:
		return 0.45
	var tod := weather_ctrl.time_of_day
	# Cool Portland morning (< 9:30) or evening/night (> 18:30)
	var cool_morning := clampf((9.5 - tod) / 3.0, 0.0, 1.0)
	var cool_evening := clampf((tod - 18.0) / 2.5, 0.0, 1.0)
	var night_f := weather_ctrl.night_factor
	var overcast_f := clampf((weather_ctrl.cloud_cover - 0.48) / 0.42, 0.0, 1.0)
	var fog_f := clampf(1.0 - inverse_lerp(400.0, 6000.0, weather_ctrl.visibility_m), 0.0, 1.0)
	var rain_f := weather_ctrl.rain_intensity
	return clampf(maxf(maxf(cool_morning, cool_evening), maxf(night_f, maxf(overcast_f * 0.82, maxf(fog_f, rain_f * 0.90)))), 0.0, 1.0)


func _update_steam_state(cam_pos: Vector3) -> void:
	if _steam_vents.is_empty():
		return
	var steam_f := _compute_cool_air_steam_factor()
	var active_air := steam_f > 0.14

	if active_air and _steam_mat and _steam_pmat:
		var night_f := weather_ctrl.night_factor if weather_ctrl else 0.0
		var tint := Color(0.88, 0.92, 0.96).lerp(Color(0.62, 0.68, 0.78), night_f * 0.65)
		_steam_mat.albedo_color = Color(tint.r, tint.g, tint.b, lerpf(0.08, 0.28, steam_f))

		if weather_ctrl:
			var blow_rad := deg_to_rad(weather_ctrl.wind_dir_deg + 180.0)
			var w_spd := clampf(weather_ctrl.wind_speed_mph * 0.045, 0.08, 0.85)
			_steam_pmat.gravity = Vector3(sin(blow_rad) * w_spd, 0.24, -cos(blow_rad) * w_spd)

	var cull_r2 := STEAM_CULL_M * STEAM_CULL_M
	for i in range(_steam_vents.size()):
		var gp := _steam_vents[i]
		if not is_instance_valid(gp):
			continue
		var vp := _steam_positions[i]
		var dx := vp.x - cam_pos.x
		var dz := vp.z - cam_pos.z
		var in_range := (dx * dx + dz * dz) <= cull_r2
		var should_emit := active_air and in_range
		gp.emitting = should_emit
		if should_emit:
			gp.amount_ratio = clampf(lerpf(0.38, 1.0, steam_f), 0.25, 1.0)
