class_name MtTaborHeroPark
extends Node3D
## V9 MT. TABOR VOLCANIC PARK + HISTORIC OPEN-AIR RESERVOIRS
##   - 9 park MultiMesh layers: ferns, rhododendrons, basalt outcrops, 1911 balustrades, lamps, benches, signs,
##     timber shelters and picnic tables
##   - Rippling water and concrete basin linings for Reservoirs #5 and #6 at their OSM outlines / DEM levels (#1 lies outside the terrain)
##   - 6 pooled warm lights that follow the nearest globe lamps after dusk
##
## Usage (after WeatherLightingController is in the tree and the terrain is loaded):
##   var tabor := MtTaborHeroPark.new()
##   add_child(tabor)
##   tabor.setup(world_data, weather_ctrl)

const DATA_PATH := "res://data/mt_tabor_park_hero.json"
const WATER_SHADER := "res://shaders/laurelhurst_pond_water.gdshader"

const PARK_LAYER: int = 1
const VFX_LAYER: int = 8                    # Layer 4 (1 << 3): visible on main cams, skipped by Engine 9 mirrors (1 | 2)
const CULL_M: float = 420.0                 # added to each chunk's own radius
const CULL_MARGIN: float = 25.0
const CHUNK_M: float = 180.0
const WATER_CULL_M: float = 1200.0              # never drawn from Station 9 (~1780 m away)
const PARK_ATMO_CULL_M: float = 140.0       # strict <= 140 m cull for reservoir mist, falling needles/leaves & park birds!
const LAMP_POOL: int = 6
const LAMP_RANGE_M: float = 110.0
const ACTIVE_M: float = 650.0               # beyond this from the park, _process does nothing but one distance test
const PLACEHOLDER_WATER := "Water_Reservoir_Pond"

# V11 Mt. Tabor West Overlook Viewing Terrace & Historic Soapbox Derby Start-Gate Arch
const OVERLOOK_CULL_M: float = 180.0        # strictly culled at 180 m (zero GPU cost at Station 9!)
const OVERLOOK_COLLIDER_LAYER: int = 16     # Layer 5 solid props collider
const OVERLOOK_POS := Vector2(1938.0, -562.0)           # highest rendered west-facing volcanic crest (~160.3 m)
const DERBY_ARCH_POS := Vector2(2038.38, -537.50)       # SE Salmon Way straightaway (historic Derby course!)
const DERBY_DOWNHILL_DIR := Vector2(-0.978, 0.208)      # downhill along SE Salmon Way (WSW)

var world_data: WorldData
var weather_ctrl: WeatherLightingController
var water_material: ShaderMaterial
var layer_counts: Dictionary = {}
var reservoir_levels: Dictionary = {}       # reservoir number -> water level (m)
var overlook_built: bool = false
var binocular_count: int = 0
var derby_arch_built: bool = false
var derby_pennant_count: int = 0
var overlook_world_pos: Vector3 = Vector3.ZERO
var derby_arch_world_pos: Vector3 = Vector3.ZERO
var reservoir_mist_active: bool = false
var fir_needles_active: bool = false
var park_bird_count: int = 0

var _park_rect: Rect2 = Rect2()
var _reservoir_rects: Array[Rect2] = []
var _reservoir_centers: Array[Vector3] = []
var _lamp_positions: PackedVector3Array = PackedVector3Array()
var _lamp_lights: Array[OmniLight3D] = []
var _globe_mats: Array[StandardMaterial3D] = []
var _lining_mat: StandardMaterial3D
var _rng: RandomNumberGenerator = RandomNumberGenerator.new()
var _puff_tex: GradientTexture2D
var _reservoir_mists: Array[Dictionary] = []
var _tabor_needles: GPUParticles3D
var _tabor_leaves: GPUParticles3D
var _drift_mats: Array[ShaderMaterial] = []
var _drift_base_flutters: PackedFloat32Array = PackedFloat32Array()
var _bird_flocks: Array[Dictionary] = []
var _pennant_mm: MultiMesh
var _pennant_base_pts: Array[Vector3] = []
var _derby_frame: Basis = Basis.IDENTITY
var _live_wind_vec: Vector3 = Vector3(1.2, 0.0, -1.6)
var _atmo_clock: float = 0.0
var _in_atmo_range: bool = false
var _tick: float = 1.0
var _is_setup: bool = false
var _was_active: bool = true


func setup(wd: WorldData, wx: WeatherLightingController) -> void:
	if _is_setup:
		return
	_is_setup = true
	name = "Mt_Tabor_Hero_Park"
	world_data = wd
	weather_ctrl = wx
	_rng.seed = 1911
	_puff_tex = _make_puff_texture()

	var data := _load_data()
	if data.is_empty():
		return
	_build_park_layers(data)
	_build_reservoirs(data)
	_build_lamp_pool()
	_build_west_overlook_terrace()
	_build_soapbox_derby_start_arch()
	_build_tabor_drift_layer()
	_build_tabor_birds()
	_remove_placeholder_water.call_deferred()
	_slow_update(_camera_position())
	print("  MtTaborHeroPark: ", layer_counts, " | reservoir levels ", reservoir_levels,
		" | overlook=", overlook_built, " (", binocular_count, " binoculars) | derby_arch=", derby_arch_built,
		" (", derby_pennant_count, " pennants) | birds=", park_bird_count)


func get_atmosphere_stats() -> Dictionary:
	return {
		"reservoir_mist_active": reservoir_mist_active,
		"fir_needles_active": fir_needles_active,
		"park_bird_count": park_bird_count,
		"reservoir_mist_emitters": _reservoir_mists.size(),
		"park_atmo_cull_m": PARK_ATMO_CULL_M,
		"live_wind_mps": _live_wind_vec.length(),
	}


func _process(delta: float) -> void:
	if not _is_setup:
		return
	if _in_atmo_range:
		var live_cam := _camera_position()
		_animate_tabor_birds(delta, live_cam)
		_animate_derby_pennants(live_cam)
	_tick += delta
	if _tick < 0.25:
		return
	_tick = 0.0
	var cam_pos := _camera_position()
	var active := _distance_to_park(cam_pos) < ACTIVE_M
	if active or _was_active:               # one last pass on the way out switches lights & park VFX off
		_slow_update(cam_pos)
	_was_active = active


# ---------------------------------------------------------------------------------------
# DATA & MESH HELPERS
# ---------------------------------------------------------------------------------------
func _load_data() -> Dictionary:
	var f := FileAccess.open(DATA_PATH, FileAccess.READ)
	if f == null:
		push_warning("MtTaborHeroPark: missing " + DATA_PATH + " (run scripts/build_v9_mt_tabor_park.py)")
		return {}
	var parsed: Variant = JSON.parse_string(f.get_as_text())
	f.close()
	if typeof(parsed) != TYPE_DICTIONARY:
		push_warning("MtTaborHeroPark: invalid JSON in " + DATA_PATH)
		return {}
	return parsed as Dictionary


func _camera_position() -> Vector3:
	if not is_inside_tree():
		return Vector3.ZERO
	var cam := get_viewport().get_camera_3d()
	return cam.global_position if cam else Vector3.ZERO


func _distance_to_park(p: Vector3) -> float:
	var q := Vector2(p.x, p.z)
	return q.distance_to(q.clamp(_park_rect.position, _park_rect.end))


func _find_mesh(n: Node) -> Mesh:
	if n is MeshInstance3D and (n as MeshInstance3D).mesh != null:
		return (n as MeshInstance3D).mesh
	for c in n.get_children():
		var m := _find_mesh(c)
		if m != null:
			return m
	return null


func _load_mesh(path: String) -> Mesh:
	if not ResourceLoader.exists(path):
		push_warning("MtTaborHeroPark: missing " + path + " (reimport the project after building assets)")
		return null
	var sc := load(path) as PackedScene
	if sc == null:
		return null
	var inst := sc.instantiate()
	var found := _find_mesh(inst)
	var out: Mesh = null
	if found != null:
		out = found.duplicate() as Mesh
	inst.free()
	if out != null:
		_polish_mesh(out)
	return out


func _polish_mesh(mesh: Mesh) -> void:
	for s in range(mesh.get_surface_count()):
		var src := mesh.surface_get_material(s) as StandardMaterial3D
		if src == null:
			continue
		var sm := src.duplicate() as StandardMaterial3D
		var nm := src.resource_name.to_lower()
		if "foliage" in nm:
			sm.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA_SCISSOR
			sm.alpha_scissor_threshold = 0.38
			sm.alpha_antialiasing_mode = BaseMaterial3D.ALPHA_ANTIALIASING_ALPHA_TO_COVERAGE
			sm.alpha_antialiasing_edge = 0.30
			sm.cull_mode = BaseMaterial3D.CULL_DISABLED
			sm.backlight_enabled = true
			sm.backlight = Color(0.22, 0.20, 0.16) if "rhodo" in nm else Color(0.16, 0.22, 0.07)
		elif "globe" in nm:
			sm.emission_enabled = true
			sm.emission = Color(1.0, 0.74, 0.43)
			_globe_mats.append(sm)
		mesh.surface_set_material(s, sm)


func _row_transform(r: Array) -> Transform3D:
	# r[1] is the exact DEM height; r[5] seats the prop on the surface that is actually drawn there.
	# r[6], r[7] (ferns, outcrops) are the x / z parts of the ground normal the prop leans with.
	var sc := float(r[4])
	var b := Basis(Vector3.UP, float(r[3]))
	if r.size() > 7:
		var nx := float(r[6])
		var nz := float(r[7])
		var n := Vector3(nx, sqrt(maxf(1.0 - nx * nx - nz * nz, 0.01)), nz).normalized()
		if n.y < 0.9999:
			b = Basis(Quaternion(Vector3.UP, n)) * b
	return Transform3D(b.scaled(Vector3(sc, sc, sc)), Vector3(float(r[0]), float(r[1]) + float(r[5]), float(r[2])))


# ---------------------------------------------------------------------------------------
# 1. PARK MULTIMESH LAYERS
# ---------------------------------------------------------------------------------------
func _build_park_layers(data: Dictionary) -> void:
	var pb: Dictionary = data.get("park_bounds", {})
	if not pb.is_empty():
		var x0 := float(pb["xmin"])
		var z0 := float(pb["zmin"])
		_park_rect = Rect2(x0, z0, float(pb["xmax"]) - x0, float(pb["zmax"]) - z0)
	var globe_y: Dictionary = (data.get("meta", {}) as Dictionary).get("globe_y", {})

	# key, glb, casts sun shadow
	var specs: Array[Array] = [
		["ferns", "res://assets_v4/park_sword_fern.glb", false],
		["rhododendrons", "res://assets_v4/park_rhododendron_bloom.glb", true],
		["outcrops", "res://assets_v4/tabor_basalt_outcrop.glb", false],
		["balustrades", "res://assets_v4/tabor_balustrade_lamp.glb", true],
		["trail_lamps", "res://assets_v4/park_lamp_historic.glb", false],
		["benches", "res://assets_v4/tabor_stone_bench.glb", false],
		["trail_signs", "res://assets_v4/tabor_trail_sign.glb", false],
		["shelters", "res://assets_v4/tabor_picnic_shelter.glb", true],
		["picnic_tables", "res://assets_v4/picnic_table_park.glb", false],
	]
	for sp in specs:
		var key := String(sp[0])
		var rows: Array = data.get(key, [])
		if globe_y.has(key):
			for r: Array in rows:
				_lamp_positions.append(_row_transform(r) * Vector3(0.0, float(globe_y[key]), 0.0))
		var mesh := _load_mesh(String(sp[1]))
		if mesh != null:
			layer_counts[key] = _spawn_chunks(key, mesh, rows, bool(sp[2]))


func _spawn_chunks(key: String, mesh: Mesh, rows: Array, shadows: bool) -> int:
	var buckets: Dictionary = {}
	for r: Array in rows:
		var cell := Vector2i(floori(float(r[0]) / CHUNK_M), floori(float(r[2]) / CHUNK_M))
		if not buckets.has(cell):
			buckets[cell] = []
		(buckets[cell] as Array).append(_row_transform(r))
	var mesh_aabb := mesh.get_aabb()
	var n := 0
	for cell: Vector2i in buckets:
		var tfs: Array = buckets[cell]
		var mm := MultiMesh.new()
		mm.transform_format = MultiMesh.TRANSFORM_3D
		mm.mesh = mesh
		mm.instance_count = tfs.size()
		var box := AABB()
		for i in range(tfs.size()):
			var tf: Transform3D = tfs[i]
			mm.set_instance_transform(i, tf)
			box = tf * mesh_aabb if i == 0 else box.merge(tf * mesh_aabb)
		var mmi := MultiMeshInstance3D.new()
		mmi.name = "Tabor_%s_%d_%d" % [key, cell.x, cell.y]
		mmi.multimesh = mm
		mmi.layers = PARK_LAYER
		# Godot measures visibility range to the AABB centre, so the chunk radius keeps its nearest prop inside CULL_M
		mmi.visibility_range_end = CULL_M + box.size.length() * 0.5
		mmi.visibility_range_end_margin = CULL_MARGIN
		mmi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_ON if shadows else GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		add_child(mmi)
		n += tfs.size()
	return n


# ---------------------------------------------------------------------------------------
# 2. OPEN-AIR RESERVOIRS
# ---------------------------------------------------------------------------------------
func _build_reservoirs(data: Dictionary) -> void:
	var sh := load(WATER_SHADER) as Shader
	if sh == null:
		push_warning("MtTaborHeroPark: missing " + WATER_SHADER)
		return
	water_material = ShaderMaterial.new()
	water_material.shader = sh
	# Clear drinking water over pale concrete: bluer and lighter at the margins than a duck pond
	water_material.set_shader_parameter("deep_emerald_water", Color(0.06, 0.20, 0.24))
	water_material.set_shader_parameter("shallow_water", Color(0.25, 0.37, 0.35))
	water_material.set_shader_parameter("wave_height", 0.36)

	for res: Dictionary in data.get("reservoirs", []):
		if not bool(res.get("rendered", false)):
			continue
		var c: Array = res["center"]
		var center := Vector3(float(c[0]), float(c[1]), float(c[2]))
		var mesh := _water_mesh(res.get("mesh", {}), center)
		if mesh == null:
			continue
		mesh.surface_set_material(0, water_material)
		var num := int(res["number"])
		var mi := MeshInstance3D.new()
		mi.name = "Tabor_Reservoir_%d_Water" % num
		mi.mesh = mesh
		mi.position = center
		mi.layers = PARK_LAYER
		mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		mi.visibility_range_end = WATER_CULL_M + mesh.get_aabb().size.length() * 0.5
		mi.visibility_range_end_margin = CULL_MARGIN
		add_child(mi)
		reservoir_levels[num] = center.y
		_reservoir_centers.append(center)
		_build_lining(num, res.get("lining", {}), center)
		var b: Dictionary = res["bounds"]
		var rx := (float(b["xmax"]) - float(b["xmin"])) * 0.5
		var rz := (float(b["zmax"]) - float(b["zmin"])) * 0.5
		_build_reservoir_mist(num, res.get("mesh", {}), center, rx, rz)
		_reservoir_rects.append(Rect2(float(b["xmin"]), float(b["zmin"]),
			float(b["xmax"]) - float(b["xmin"]), float(b["zmax"]) - float(b["zmin"])).grow(2.0))


func _water_mesh(pm: Dictionary, center: Vector3) -> ArrayMesh:
	## Shader contract: VERTEX is reservoir-local metres, UV2.x = metres to the shoreline.
	var src: Array = pm.get("verts", [])
	var tris: Array = pm.get("tris", [])
	if src.is_empty() or tris.is_empty():
		return null
	var verts := PackedVector3Array()
	var normals := PackedVector3Array()
	var uv := PackedVector2Array()
	var uv2 := PackedVector2Array()
	for v: Array in src:
		var p := Vector3(float(v[0]) - center.x, 0.0, float(v[1]) - center.z)
		verts.append(p)
		normals.append(Vector3.UP)
		uv.append(Vector2(p.x, p.z))
		uv2.append(Vector2(float(v[2]), 0.0))
	var idx := PackedInt32Array()
	idx.resize(tris.size())
	for i in range(tris.size()):
		idx[i] = int(tris[i])
	var arrays: Array = []
	arrays.resize(Mesh.ARRAY_MAX)
	arrays[Mesh.ARRAY_VERTEX] = verts
	arrays[Mesh.ARRAY_NORMAL] = normals
	arrays[Mesh.ARRAY_TEX_UV] = uv
	arrays[Mesh.ARRAY_TEX_UV2] = uv2
	arrays[Mesh.ARRAY_INDEX] = idx
	var mesh := ArrayMesh.new()
	mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays)
	return mesh


func _build_lining(num: int, pm: Dictionary, center: Vector3) -> void:
	## Sloped concrete basin lining and coping: gives the water a clean edge instead of the coarse terrain's sawtooth.
	var src: Array = pm.get("verts", [])
	var tris: Array = pm.get("tris", [])
	if src.is_empty() or tris.is_empty():
		return
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	for v: Array in src:
		var p := Vector3(float(v[0]), float(v[1]), float(v[2])) - center
		st.set_uv(Vector2(p.x, p.z) / 8.0)
		st.add_vertex(p)
	for t in tris:
		st.add_index(int(t))
	st.generate_normals()
	var mesh := st.commit()
	if _lining_mat == null:
		_lining_mat = _make_lining_material()
	mesh.surface_set_material(0, _lining_mat)
	var mi := MeshInstance3D.new()
	mi.name = "Tabor_Reservoir_%d_Lining" % num
	mi.mesh = mesh
	mi.position = center
	mi.layers = PARK_LAYER
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	mi.visibility_range_end = WATER_CULL_M + mesh.get_aabb().size.length() * 0.5
	mi.visibility_range_end_margin = CULL_MARGIN
	add_child(mi)


func _make_lining_material() -> StandardMaterial3D:
	## Weathered grey slabs, 2 m panels with dark joints; the 4 x 4 panel tile covers 8 m.
	var rng := RandomNumberGenerator.new()
	rng.seed = 1911
	var tone := PackedFloat32Array()
	for i in range(16):
		tone.append(rng.randf_range(0.43, 0.52))
	var img := Image.create(128, 128, false, Image.FORMAT_RGB8)
	for y in range(128):
		for x in range(128):
			var v := tone[(y >> 5) * 4 + (x >> 5)] + rng.randf_range(-0.03, 0.03)
			if (x & 31) == 0 or (y & 31) == 0:
				v *= 0.62
			img.set_pixel(x, y, Color(v, v * 0.985, v * 0.94))
	img.generate_mipmaps()
	var mat := StandardMaterial3D.new()
	mat.resource_name = "Tabor_Reservoir_Lining"
	mat.albedo_texture = ImageTexture.create_from_image(img)
	mat.texture_filter = BaseMaterial3D.TEXTURE_FILTER_LINEAR_WITH_MIPMAPS_ANISOTROPIC
	mat.roughness = 0.92
	return mat


func _remove_placeholder_water() -> void:
	## terrain_roads_v4.glb carries flat untextured water discs 1.5 - 2.6 m above these levels. They share one surface
	## with another pond, so the instance gets a copy of its mesh without the triangles inside Reservoirs 5 and 6.
	if not is_inside_tree() or _reservoir_rects.is_empty():
		return
	for n: Node in get_tree().root.find_children("*", "MeshInstance3D", true, false):
		var mi := n as MeshInstance3D
		if is_ancestor_of(mi) or not (mi.mesh is ArrayMesh) or mi.mesh.get_surface_count() != 1:
			continue
		var mat := mi.mesh.surface_get_material(0)
		if mat == null or not mat.resource_name.begins_with(PLACEHOLDER_WATER):
			continue
		var arrays := mi.mesh.surface_get_arrays(0)
		var verts: PackedVector3Array = arrays[Mesh.ARRAY_VERTEX]
		var idx: PackedInt32Array = arrays[Mesh.ARRAY_INDEX]
		var xf := mi.global_transform
		var keep := PackedInt32Array()
		for i in range(0, idx.size() - 2, 3):
			var c := xf * ((verts[idx[i]] + verts[idx[i + 1]] + verts[idx[i + 2]]) / 3.0)
			var inside := false
			for rect in _reservoir_rects:
				inside = inside or rect.has_point(Vector2(c.x, c.z))
			if not inside:
				keep.append_array(PackedInt32Array([idx[i], idx[i + 1], idx[i + 2]]))
		if keep.size() == idx.size():
			continue
		if keep.is_empty():
			mi.visible = false
			continue
		arrays[Mesh.ARRAY_INDEX] = keep
		var trimmed := ArrayMesh.new()
		trimmed.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays)
		trimmed.surface_set_material(0, mat)
		mi.mesh = trimmed


# ---------------------------------------------------------------------------------------
# 3. GLOBE LAMPS & PERIODIC UPDATE
# ---------------------------------------------------------------------------------------
func _build_lamp_pool() -> void:
	for i in range(LAMP_POOL):
		var l := OmniLight3D.new()
		l.name = "TaborGlobe_Pool_%d" % i
		l.light_color = Color(1.0, 0.76, 0.46)
		l.light_energy = 0.0
		l.omni_range = 16.0
		l.omni_attenuation = 1.3
		l.shadow_enabled = false
		l.light_volumetric_fog_energy = 0.8
		l.visible = false
		add_child(l)
		_lamp_lights.append(l)


func _update_lamps(cam_pos: Vector3) -> void:
	var night := weather_ctrl.night_factor
	for m in _globe_mats:
		m.emission_energy_multiplier = lerpf(0.05, 4.2, night)
	var near: Array[Vector2] = []           # (distance, lamp index)
	if night > 0.03:
		for i in range(_lamp_positions.size()):
			var d := _lamp_positions[i].distance_to(cam_pos)
			if d < LAMP_RANGE_M:
				near.append(Vector2(d, float(i)))
		near.sort()
	for i in range(_lamp_lights.size()):
		var l := _lamp_lights[i]
		l.visible = i < near.size()
		if l.visible:
			l.position = _lamp_positions[int(near[i].y)]
			l.light_energy = 3.6 * night * (1.0 - smoothstep(LAMP_RANGE_M * 0.6, LAMP_RANGE_M, near[i].x))


func _sample_live_wind() -> Vector3:
	if weather_ctrl != null:
		if weather_ctrl.has_method("get_live_wind_vector"):
			var v: Variant = weather_ctrl.call("get_live_wind_vector")
			if v is Vector3:
				return v as Vector3
		var a := deg_to_rad(weather_ctrl.wind_dir_deg + 180.0)
		var mps := maxf(weather_ctrl.wind_speed_mph, 0.0) * 0.44704
		return Vector3(sin(a) * mps, 0.0, -cos(a) * mps)
	return Vector3(1.2, 0.0, -1.6)


func _set_emitting(p: GPUParticles3D, on: bool) -> void:
	if p != null and p.emitting != on:
		p.emitting = on


func _slow_update(cam_pos: Vector3) -> void:
	if weather_ctrl == null:
		return
	var park_dist := _distance_to_park(cam_pos)
	var in_park_140 := park_dist <= PARK_ATMO_CULL_M
	_in_atmo_range = in_park_140
	_update_lamps(cam_pos)

	var night := weather_ctrl.night_factor
	var raining := weather_ctrl.rain_intensity > 0.1 or weather_ctrl.weather == WeatherLightingController.Weather.RAIN
	var rain := maxf(clampf(weather_ctrl.rain_intensity, 0.0, 1.0), 0.2) if raining else 0.0
	_live_wind_vec = _sample_live_wind()
	var hz := Vector2(_live_wind_vec.x, _live_wind_vec.z)
	var wind_mps := hz.length()
	var wind_dir := hz / wind_mps if wind_mps > 0.001 else Vector2(sin(deg_to_rad(weather_ctrl.wind_dir_deg + 180.0)), -cos(deg_to_rad(weather_ctrl.wind_dir_deg + 180.0)))
	var gust_norm := clampf(wind_mps / 10.5, 0.0, 1.0)
	var fog := weather_ctrl.env.fog_light_color if weather_ctrl.env != null else Color(0.66, 0.79, 0.94)
	var amb := fog.lerp(Color(0.86, 0.89, 0.92), 0.45 * (1.0 - night))
	var glow := lerpf(0.95, 0.75, night)

	if water_material != null:
		water_material.set_shader_parameter("rain_intensity", rain)
		water_material.set_shader_parameter("wind_dir", wind_dir)
		water_material.set_shader_parameter("wind_strength", clampf(wind_mps / 8.5, 0.0, 1.0))
		water_material.set_shader_parameter("wave_height", clampf(lerpf(0.28, 0.62, gust_norm) + rain * 0.10, 0.22, 0.72))
		water_material.set_shader_parameter("sky_reflection_tint",
			fog.lerp(Color(0.42, 0.55, 0.66), 0.4 * (1.0 - night)))

	# Wind-coupled open-air reservoir mist (strictly <= 140 m per reservoir!)
	var tod := weather_ctrl.time_of_day
	var morning_f := clampf(1.0 - absf(tod - 6.8) / 3.0, 0.0, 1.0)
	var dusk_f := clampf(1.0 - absf(tod - 19.3) / 2.6, 0.0, 1.0)
	var fog_f := 1.0 if weather_ctrl.weather == WeatherLightingController.Weather.HEAVY_FOG else clampf(weather_ctrl.cloud_cover * 0.42, 0.0, 0.42)
	var mist_strength := clampf(maxf(maxf(morning_f, dusk_f), maxf(rain * 0.92, fog_f)), 0.0, 1.0)
	var any_mist := false
	for rec: Dictionary in _reservoir_mists:
		var node: GPUParticles3D = rec["node"]
		var center: Vector3 = rec["center"]
		var in_res_140 := cam_pos.distance_to(center) <= PARK_ATMO_CULL_M
		var active_m := in_res_140 and mist_strength > 0.10
		_set_emitting(node, active_m)
		if active_m:
			any_mist = true
			node.amount_ratio = lerpf(0.40, 1.0, mist_strength)
			var pm: ParticleProcessMaterial = rec["pm"]
			pm.direction = Vector3(wind_dir.x, 0.015, wind_dir.y).normalized()
			pm.initial_velocity_min = clampf(0.05 + wind_mps * 0.018, 0.05, 0.22)
			pm.initial_velocity_max = clampf(0.11 + wind_mps * 0.044, 0.11, 0.38)
			pm.turbulence_noise_strength = lerpf(0.18, 0.46, gust_norm)
			var mat: StandardMaterial3D = rec["mat"]
			var warm_twilight := Color(0.95, 0.86, 0.78)
			var mist_col := amb.lerp(warm_twilight, clampf(maxf(morning_f, dusk_f) * 0.40, 0.0, 0.44))
			mat.albedo_color = Color(mist_col.r * glow, mist_col.g * glow, mist_col.b * glow, lerpf(0.030, 0.062, mist_strength))
	reservoir_mist_active = any_mist

	# Wind-coupled falling Douglas-fir needles & Bigleaf Maple leaves (strictly <= 140 m!)
	var no_heavy_fog := weather_ctrl.weather != WeatherLightingController.Weather.HEAVY_FOG
	fir_needles_active = in_park_140 and rain < 0.45 and night < 0.80 and no_heavy_fog
	var leaves_active := in_park_140 and not raining and night < 0.75 and no_heavy_fog
	var lead := wind_dir * minf(wind_mps, 6.0) * 1.45
	if _tabor_needles != null:
		_set_emitting(_tabor_needles, fir_needles_active)
		if fir_needles_active:
			_tabor_needles.position = cam_pos + Vector3(-lead.x, 3.2, -lead.y)
			_tabor_needles.amount_ratio = clampf(0.40 + gust_norm * 0.60, 0.35, 1.0)
	if _tabor_leaves != null:
		_set_emitting(_tabor_leaves, leaves_active)
		if leaves_active:
			_tabor_leaves.position = cam_pos + Vector3(-lead.x, 2.4, -lead.y)
			_tabor_leaves.amount_ratio = clampf(0.42 + gust_norm * 0.58, 0.35, 1.0)
	if fir_needles_active or leaves_active:
		var drift_xz := wind_dir * clampf(0.30 + wind_mps * 0.30, 0.30, 3.4)
		var drift_y := clampf(_live_wind_vec.y * 0.28, -0.35, 0.60)
		for i in range(_drift_mats.size()):
			var dm := _drift_mats[i]
			dm.set_shader_parameter("wind", Vector3(drift_xz.x, drift_y, drift_xz.y))
			if i < _drift_base_flutters.size():
				dm.set_shader_parameter("flutter", _drift_base_flutters[i] * lerpf(0.90, 1.68, gust_norm))

	# Soaring volcanic-crest & reservoir park birds (strictly <= 140 m per flock!)
	var birds_weather_ok := night < 0.62 and rain < 0.55 and no_heavy_fog
	for flock: Dictionary in _bird_flocks:
		var mmi: MultiMeshInstance3D = flock["mmi"]
		var anchor: Vector3 = flock["anchor"]
		var vis := birds_weather_ok and cam_pos.distance_to(anchor) <= PARK_ATMO_CULL_M
		flock["active"] = vis
		mmi.visible = vis


# ---------------------------------------------------------------------------------------
# 4. V11 MT. TABOR WEST OVERLOOK VIEWING TERRACE (Binocular Viewers & Volcanic Plaque)
# ---------------------------------------------------------------------------------------
func _build_west_overlook_terrace() -> void:
	## Iconic west-facing basalt viewing terrace at Mt. Tabor's highest rendered crest (gx=1938, gz=-562):
	##   - Basalt retaining foundation + flagstone viewing deck + cedar/stone west overlook parapet
	##   - 2 cast-iron & chrome Portland Parks coin-operated scenic binocular viewers aimed at Downtown & Station 9
	##   - Weathered volcanic basalt & cast-bronze Extinct Cinder Cone Geological Interpretive Plaque
	if world_data == null:
		return
	var cx := OVERLOOK_POS.x
	var cz := OVERLOOK_POS.y
	var deck_y := world_data.sample_height(cx, cz) + 0.14
	var min_ground_y := deck_y
	for dx: float in [-2.6, 0.0, 2.6]:
		for dz: float in [-3.8, 0.0, 3.8]:
			min_ground_y = minf(min_ground_y, world_data.sample_height(cx + dx, cz + dz))
	var base_drop := maxf(deck_y - min_ground_y + 1.15, 1.45)

	var root := Node3D.new()
	root.name = "Tabor_West_Overlook_Terrace"
	root.position = Vector3(cx, deck_y, cz)
	add_child(root)
	overlook_world_pos = root.position

	var st_stone := SurfaceTool.new(); st_stone.begin(Mesh.PRIMITIVE_TRIANGLES)
	var st_iron := SurfaceTool.new(); st_iron.begin(Mesh.PRIMITIVE_TRIANGLES)
	var st_chrome := SurfaceTool.new(); st_chrome.begin(Mesh.PRIMITIVE_TRIANGLES)
	var st_bronze := SurfaceTool.new(); st_bronze.begin(Mesh.PRIMITIVE_TRIANGLES)
	var st_plaque_txt := SurfaceTool.new(); st_plaque_txt.begin(Mesh.PRIMITIVE_TRIANGLES)

	var col_basalt := Color(0.27, 0.27, 0.29)
	var col_basalt_dark := Color(0.20, 0.20, 0.22)
	var col_flagstone := Color(0.38, 0.37, 0.35)
	var col_cedar := Color(0.42, 0.27, 0.15)
	var col_iron := Color(0.12, 0.13, 0.14)
	var col_chrome := Color(0.86, 0.88, 0.90)
	var col_brass := Color(0.82, 0.64, 0.24)
	var col_bronze_bg := Color(0.24, 0.17, 0.10)

	# Deep basalt dry-stone retaining plinth + flagstone terrace deck (4.4 m E-W x 7.4 m N-S)
	var deck_w := 4.4
	var deck_l := 7.4
	_tabor_add_box(st_stone, Vector3(0.0, -base_drop * 0.5, 0.0), Vector3(deck_w, base_drop, deck_l), Basis.IDENTITY, col_basalt)
	_tabor_add_box(st_stone, Vector3(0.0, 0.05, 0.0), Vector3(deck_w + 0.14, 0.10, deck_l + 0.14), Basis.IDENTITY, col_flagstone)

	# Uphill east entry basalt steps transitioning smoothly onto the crest turf
	for s in range(2):
		var step_x := deck_w * 0.5 + 0.26 + float(s) * 0.42
		var step_y := 0.04 + float(s) * 0.14
		_tabor_add_box(st_stone, Vector3(step_x, step_y - 0.32, 0.0), Vector3(0.44, 0.68, 2.8), Basis.IDENTITY, col_basalt_dark)

	# Low west basalt parapet wall + cedar handrail + corner stone piers (leaves panorama completely open!)
	var west_x := -deck_w * 0.5 + 0.24
	_tabor_add_box(st_stone, Vector3(west_x, 0.42, 0.0), Vector3(0.42, 0.78, deck_l), Basis.IDENTITY, col_basalt_dark)
	_tabor_add_box(st_stone, Vector3(west_x, 0.85, 0.0), Vector3(0.48, 0.09, deck_l + 0.12), Basis.IDENTITY, col_cedar)
	for sz: float in [-deck_l * 0.5 + 0.26, deck_l * 0.5 - 0.26]:
		# North & south return wings
		_tabor_add_box(st_stone, Vector3(-0.75, 0.42, sz), Vector3(2.9, 0.78, 0.40), Basis.IDENTITY, col_basalt_dark)
		_tabor_add_box(st_stone, Vector3(-0.75, 0.85, sz), Vector3(3.0, 0.09, 0.46), Basis.IDENTITY, col_cedar)
		# Corner basalt bollard piers
		_tabor_add_box(st_stone, Vector3(west_x, 0.54, sz), Vector3(0.56, 1.02, 0.56), Basis.IDENTITY, col_basalt)

	# 2 Cast-Iron & Chrome Portland Parks Coin-Operated Scenic Binocular Viewers aimed West!
	# North scope aims at Downtown Portland & West Hills; South scope aims at Station 9 & Hawthorne!
	var viewer_specs: Array[Array] = [
		[Vector3(west_x + 0.68, 0.10, -2.10), deg_to_rad(4.6), deg_to_rad(-2.5)],    # Downtown Portland (-X, slight +Z)
		[Vector3(west_x + 0.68, 0.10, 2.10), deg_to_rad(15.9), deg_to_rad(-4.5)],    # Station 9 / Hawthorne
	]
	for vs: Array in viewer_specs:
		var vp: Vector3 = vs[0]
		var aim_yaw: float = float(vs[1])        # 0 = due West (-X), + rotates slightly South (+Z)
		var aim_pitch: float = float(vs[2])
		_build_coin_binocular_viewer(vp, aim_yaw, aim_pitch, st_iron, st_chrome, col_iron, col_chrome, col_brass)
		binocular_count += 1

	# Weathered Basalt & Bronze Extinct Cinder Cone Geological Interpretive Plaque
	var plaque_pos := Vector3(west_x + 0.86, 0.10, 0.0)
	_build_volcanic_plaque(plaque_pos, st_stone, st_bronze, st_plaque_txt, col_basalt, col_bronze_bg)

	# Commit shared PBR meshes with strict 180 m culling (zero GPU cost at Station 9!)
	var mat_stone := _tabor_make_vc_mat("Tabor_Overlook_Basalt", 0.88, 0.04)
	var mat_iron := _tabor_make_vc_mat("Tabor_Overlook_CastIron", 0.44, 0.82)
	var mat_chrome := _tabor_make_vc_mat("Tabor_Overlook_Chrome", 0.16, 0.94)
	var mat_bronze := _tabor_make_vc_mat("Tabor_Overlook_Bronze", 0.36, 0.86)
	var mat_bronze_txt := StandardMaterial3D.new()
	mat_bronze_txt.resource_name = "Tabor_Overlook_PlaqueText"
	mat_bronze_txt.albedo_color = Color(0.92, 0.76, 0.38)
	mat_bronze_txt.metallic = 0.82
	mat_bronze_txt.roughness = 0.28

	_tabor_commit(root, "Overlook_Basalt", st_stone, mat_stone, true)
	_tabor_commit(root, "Overlook_CastIron", st_iron, mat_iron, false)
	_tabor_commit(root, "Overlook_Chrome", st_chrome, mat_chrome, false)
	_tabor_commit(root, "Overlook_Bronze", st_bronze, mat_bronze, false)
	_tabor_commit(root, "Overlook_PlaqueText", st_plaque_txt, mat_bronze_txt, false)

	# Solid Layer-5 walkable terrace + parapet colliders
	var body := StaticBody3D.new()
	body.name = "Overlook_Colliders"
	body.collision_layer = OVERLOOK_COLLIDER_LAYER
	body.collision_mask = 0
	root.add_child(body)
	_tabor_add_collider(body, Vector3(0.0, -0.45, 0.0), Vector3(deck_w, 1.10, deck_l), Basis.IDENTITY)
	_tabor_add_collider(body, Vector3(west_x, 0.48, 0.0), Vector3(0.50, 0.90, deck_l), Basis.IDENTITY)
	_tabor_add_collider(body, plaque_pos + Vector3(0.0, 0.56, 0.0), Vector3(0.70, 1.12, 1.04), Basis.IDENTITY)
	for vs: Array in viewer_specs:
		_tabor_add_collider(body, (vs[0] as Vector3) + Vector3(0.0, 0.74, 0.0), Vector3(0.46, 1.48, 0.46), Basis.IDENTITY)

	overlook_built = true


func _build_coin_binocular_viewer(
	base: Vector3, aim_yaw_south: float, aim_pitch: float,
	st_iron: SurfaceTool, st_chrome: SurfaceTool,
	col_iron: Color, col_chrome: Color, col_brass: Color
) -> void:
	# Fluted cast-iron octagonal base flange + tapered pedestal column + viewing step ring
	_tabor_add_cylinder(st_iron, base, 0.24, 0.08, Basis.IDENTITY, col_iron, 8)
	_tabor_add_cylinder(st_iron, base + Vector3(0.0, 0.08, 0.0), 0.14, 0.18, Basis.IDENTITY, col_iron, 8)
	_tabor_add_cylinder(st_iron, base + Vector3(0.0, 0.26, 0.0), 0.085, 0.88, Basis.IDENTITY, col_iron, 8)
	# Coin mechanism box + brass quarter slot & return cup
	var coin_p := base + Vector3(0.0, 1.02, 0.0)
	_tabor_add_box(st_iron, coin_p, Vector3(0.18, 0.26, 0.18), Basis.IDENTITY, col_iron)
	_tabor_add_box(st_chrome, coin_p + Vector3(0.095, 0.03, 0.0), Vector3(0.025, 0.10, 0.08), Basis.IDENTITY, col_brass)
	# Swivel neck & forked cast-iron yoke aimed West (-X rotated slightly South by aim_yaw_south)
	var head_p := base + Vector3(0.0, 1.38, 0.0)
	var yaw_b := Basis(Vector3.UP, aim_yaw_south)
	_tabor_add_cylinder(st_chrome, base + Vector3(0.0, 1.14, 0.0), 0.048, 0.20, Basis.IDENTITY, col_chrome, 8)
	_tabor_add_box(st_iron, head_p - Vector3(0.0, 0.08, 0.0), Vector3(0.10, 0.08, 0.26), yaw_b, col_iron)
	for sz: float in [-0.11, 0.11]:
		_tabor_add_box(st_iron, head_p + yaw_b * Vector3(0.0, 0.0, sz), Vector3(0.07, 0.14, 0.04), yaw_b, col_iron)

	# Twin shiny chrome optical barrels aimed West (-X) with flared objective hoods, eyepieces & handles
	var aim_b := yaw_b * Basis(Vector3.FORWARD, -aim_pitch)
	var barrel_rot := aim_b * Basis(Vector3.FORWARD, PI * 0.5)   # Maps cylinder +Y axis to local -X (West!)
	for sz: float in [-0.075, 0.075]:
		var b_start := head_p + aim_b * Vector3(0.12, 0.03, sz)
		_tabor_add_cylinder(st_chrome, b_start, 0.052, 0.34, barrel_rot, col_chrome, 8)
		# Flared chrome objective lens hood at west tip
		_tabor_add_cylinder(st_chrome, b_start + aim_b * Vector3(-0.34, 0.0, 0.0), 0.064, 0.12, barrel_rot, col_chrome * 0.94, 8)
		# Black rubber eyepiece cup at east (viewer) end
		_tabor_add_cylinder(st_iron, b_start + aim_b * Vector3(0.06, 0.0, 0.0), 0.036, 0.07, barrel_rot, Color(0.06, 0.06, 0.07), 8)
	# Central bridge housing & twin chrome aiming handles
	_tabor_add_box(st_chrome, head_p + aim_b * Vector3(-0.04, 0.03, 0.0), Vector3(0.24, 0.09, 0.18), aim_b, col_chrome * 0.92)
	for sz: float in [-0.17, 0.17]:
		_tabor_add_box(st_chrome, head_p + aim_b * Vector3(0.04, -0.02, sz), Vector3(0.04, 0.14, 0.04), aim_b, col_chrome)


func _build_volcanic_plaque(
	base: Vector3, st_stone: SurfaceTool, st_bronze: SurfaceTool, st_txt: SurfaceTool,
	col_basalt: Color, col_bronze_bg: Color
) -> void:
	# Carved weathered Columbia River basalt monolith pedestal
	_tabor_add_box(st_stone, base + Vector3(0.0, 0.44, 0.0), Vector3(0.58, 0.88, 0.96), Basis.IDENTITY, col_basalt)
	_tabor_add_box(st_stone, base + Vector3(0.0, 0.08, 0.0), Vector3(0.72, 0.16, 1.12), Basis.IDENTITY, col_basalt * 0.84)

	# Canted bronze interpretive tablet facing East (+X) & tilted 36 deg upward for easy reading on terrace!
	var tilt_b := Basis(Vector3.UP, PI * 0.5) * Basis(Vector3.RIGHT, deg_to_rad(-54.0))
	var tablet_p := base + Vector3(0.08, 0.94, 0.0)
	_tabor_add_box(st_stone, tablet_p - tilt_b * Vector3(0.0, 0.0, 0.06), Vector3(0.94, 0.60, 0.12), tilt_b, col_basalt * 0.90)
	_tabor_add_box(st_bronze, tablet_p, Vector3(0.86, 0.52, 0.036), tilt_b, col_bronze_bg)
	# Raised bronze trim frame & corner rivets
	var col_rim := Color(0.76, 0.58, 0.28)
	_tabor_add_box(st_bronze, tablet_p + tilt_b * Vector3(0.0, 0.245, 0.020), Vector3(0.86, 0.03, 0.018), tilt_b, col_rim)
	_tabor_add_box(st_bronze, tablet_p + tilt_b * Vector3(0.0, -0.245, 0.020), Vector3(0.86, 0.03, 0.018), tilt_b, col_rim)
	_tabor_add_box(st_bronze, tablet_p + tilt_b * Vector3(-0.415, 0.0, 0.020), Vector3(0.03, 0.52, 0.018), tilt_b, col_rim)
	_tabor_add_box(st_bronze, tablet_p + tilt_b * Vector3(0.415, 0.0, 0.020), Vector3(0.03, 0.52, 0.018), tilt_b, col_rim)

	# Crisp raised bronze TextMesh inscription
	_tabor_append_text(st_txt, "MT. TABOR VOLCANIC PARK", 0.072, 0.78, Transform3D(tilt_b, tablet_p + tilt_b * Vector3(0.0, 0.145, 0.026)))
	_tabor_append_text(st_txt, "ELEV. 636 FT — EXTINCT BORING LAVA CINDER CONE", 0.044, 0.78, Transform3D(tilt_b, tablet_p + tilt_b * Vector3(0.0, 0.025, 0.026)))
	_tabor_append_text(st_txt, "ERUPTED ~300,000 YRS AGO  •  PORTLAND PARKS", 0.036, 0.76, Transform3D(tilt_b, tablet_p + tilt_b * Vector3(0.0, -0.095, 0.026)))
	_tabor_append_text(st_txt, "WEST OVERLOOK  —  VIEW OF DOWNTOWN & WEST HILLS", 0.032, 0.76, Transform3D(tilt_b, tablet_p + tilt_b * Vector3(0.0, -0.175, 0.026)))


# ---------------------------------------------------------------------------------------
# 5. V11 HISTORIC MT. TABOR ADULT SOAPBOX DERBY START-GATE BANNER ARCH
# ---------------------------------------------------------------------------------------
func _build_soapbox_derby_start_arch() -> void:
	## Iconic Eastside Portland landmark spanning SE Salmon Way (the real Mt. Tabor Adult Soapbox Derby course!):
	##   - Twin barn-red & cream Douglas fir A-frame pylons seated outside the asphalt (9.0 m clear span x 4.85 m high!)
	##   - Double-sided painted timber truss start-gate banner ("MT. TABOR ADULT SOAPBOX DERBY") + checkered flags
	##   - 22 colorful triangular carnival pennant flags batched into a single MultiMesh (strict 180 m culling!)
	if world_data == null:
		return
	var cx := DERBY_ARCH_POS.x
	var cz := DERBY_ARCH_POS.y
	var road_y := world_data.sample_height(cx, cz)

	# Local frame: +Z = downhill along SE Salmon Way (WSW), +X = perpendicular across road, +Y = UP
	var fwd := Vector3(DERBY_DOWNHILL_DIR.x, 0.0, DERBY_DOWNHILL_DIR.y).normalized()
	var cross := Vector3.UP.cross(fwd).normalized()
	var frame := Basis(cross, Vector3.UP, fwd)

	var root := Node3D.new()
	root.name = "Tabor_Soapbox_Derby_StartGate"
	root.position = Vector3(cx, road_y, cz)
	add_child(root)
	derby_arch_world_pos = root.position

	var st_wood := SurfaceTool.new(); st_wood.begin(Mesh.PRIMITIVE_TRIANGLES)
	var st_txt_red := SurfaceTool.new(); st_txt_red.begin(Mesh.PRIMITIVE_TRIANGLES)
	var st_txt_navy := SurfaceTool.new(); st_txt_navy.begin(Mesh.PRIMITIVE_TRIANGLES)

	var col_red := Color(0.74, 0.14, 0.12)
	var col_cream := Color(0.94, 0.90, 0.78)
	var col_green := Color(0.14, 0.36, 0.22)
	var col_cedar := Color(0.48, 0.30, 0.16)
	var col_black := Color(0.08, 0.08, 0.09)
	var col_white := Color(0.95, 0.95, 0.93)

	var half_span := 4.85                     # 9.0 m unobstructed inner roadway span!
	var clear_h := 4.85                       # Clears fire engines & traffic cleanly
	var top_h := 6.05

	var body := StaticBody3D.new()
	body.name = "Derby_Arch_Colliders"
	body.collision_layer = OVERLOOK_COLLIDER_LAYER
	body.collision_mask = 0
	root.add_child(body)

	# Twin A-frame wooden truss pylons grounded individually at each road shoulder!
	for side: float in [-1.0, 1.0]:
		var wx := cx + cross.x * (side * half_span)
		var wz := cz + cross.z * (side * half_span)
		var py := world_data.sample_height(wx, wz) - road_y
		var foot_drop := 0.70
		var tower_h := top_h - (py - foot_drop)
		var tower_cy := (py - foot_drop) + tower_h * 0.5
		# Front & back vertical Douglas fir posts per pylon
		for dz: float in [-0.36, 0.36]:
			var p := frame * Vector3(side * half_span, tower_cy, dz)
			_tabor_add_box(st_wood, p, Vector3(0.24, tower_h, 0.24), frame, col_red)
		# Concrete-trimmed cedar footing plinth + horizontal ladder rungs + diagonal X-brace
		_tabor_add_box(st_wood, frame * Vector3(side * half_span, py + 0.18, 0.0), Vector3(0.56, 0.95, 1.12), frame, col_cedar)
		for ry: float in [1.4, 2.8, 4.2, 5.5]:
			_tabor_add_box(st_wood, frame * Vector3(side * half_span, ry, 0.0), Vector3(0.18, 0.14, 0.88), frame, col_cream)
		# Vintage painted racing chevron accent board mounted on the outer face of each pylon
		_tabor_add_box(st_wood, frame * Vector3(side * (half_span + 0.18), 2.1, 0.0), Vector3(0.08, 1.60, 0.76), frame, col_green)
		_tabor_add_box(st_wood, frame * Vector3(side * (half_span + 0.23), 2.1, 0.0), Vector3(0.04, 1.32, 0.54), frame, col_cream)
		# Finial flagpole cap atop each pylon
		_tabor_add_box(st_wood, frame * Vector3(side * half_span, top_h + 0.35, 0.0), Vector3(0.12, 0.72, 0.12), frame, col_cream)
		# Solid Layer-5 collider ONLY on the roadside pylon towers (roadway remains 100% open!)
		_tabor_add_collider(body, frame * Vector3(side * half_span, clear_h * 0.5, 0.0), Vector3(0.58, clear_h + 1.0, 1.12), frame)

	# Overhead painted wooden truss banner bridge (9.9 m wide x 1.18 m tall)
	var ban_w := half_span * 2.0 + 0.40
	var ban_h := 1.16
	var ban_y := clear_h + ban_h * 0.5
	_tabor_add_box(st_wood, frame * Vector3(0.0, ban_y, 0.0), Vector3(ban_w, ban_h, 0.22), frame, col_cream)
	_tabor_add_box(st_wood, frame * Vector3(0.0, clear_h + ban_h + 0.08, 0.0), Vector3(ban_w + 0.48, 0.18, 0.38), frame, col_red)
	_tabor_add_box(st_wood, frame * Vector3(0.0, clear_h - 0.06, 0.0), Vector3(ban_w + 0.32, 0.16, 0.32), frame, col_green)

	# Iconic black-and-white checkered racing flag blocks at both ends of banner (both sides!)
	for end_s: float in [-1.0, 1.0]:
		var base_x := end_s * (half_span - 0.85)
		for fz: float in [0.125, -0.125]:
			for cx_i in range(3):
				for cy_i in range(3):
					var sq_col := col_black if ((cx_i + cy_i) % 2 == 0) else col_white
					var sq_p := frame * Vector3(base_x + (float(cx_i) - 1.0) * 0.24, ban_y + (float(cy_i) - 1.0) * 0.24, fz)
					_tabor_add_box(st_wood, sq_p, Vector3(0.23, 0.23, 0.025), frame, sq_col)

	# Double-sided Start-Gate Banner TextMesh readable from BOTH downhill & uphill!
	for fz: float in [0.135, -0.135]:
		var tb := frame if fz > 0.0 else frame * Basis(Vector3.UP, PI)
		_tabor_append_text(st_txt_red, "MT. TABOR ADULT SOAPBOX DERBY", 0.38, ban_w - 2.6, Transform3D(tb, frame * Vector3(0.0, ban_y + 0.20, fz)))
		_tabor_append_text(st_txt_navy, "OFFICIAL START GATE  •  SE SALMON WAY  •  EST. 1997", 0.17, ban_w - 2.8, Transform3D(tb, frame * Vector3(0.0, ban_y - 0.24, fz)))

	# Catenary pennant rope wire beneath header + 22 colorful triangular carnival pennants in 1 MultiMesh!
	var rope_pts: Array[Vector3] = []
	var pennant_count := 22
	for i in range(pennant_count):
		var t := (float(i) + 0.5) / float(pennant_count)
		var px := lerpf(-half_span + 0.35, half_span - 0.35, t)
		var sag := 0.34 * 4.0 * t * (1.0 - t)
		rope_pts.append(frame * Vector3(px, clear_h - 0.16 - sag, 0.0))
	for i in range(rope_pts.size() - 1):
		var a := rope_pts[i]
		var b := rope_pts[i + 1]
		_tabor_add_box(st_wood, (a + b) * 0.5, Vector3(a.distance_to(b), 0.022, 0.022), frame, col_black)

	var pen_mesh := _make_pennant_triangle_mesh()
	var pen_mm := MultiMesh.new()
	pen_mm.transform_format = MultiMesh.TRANSFORM_3D
	pen_mm.use_colors = true
	pen_mm.mesh = pen_mesh
	pen_mm.instance_count = pennant_count
	var palette: Array[Color] = [
		Color(0.92, 0.18, 0.16), Color(0.98, 0.78, 0.12), Color(0.08, 0.72, 0.78),
		Color(0.96, 0.44, 0.10), Color(0.14, 0.30, 0.68), Color(0.18, 0.68, 0.32),
	]
	for i in range(pennant_count):
		var flutter := Basis(Vector3.RIGHT, deg_to_rad(8.0 if (i % 2 == 0) else -8.0))
		pen_mm.set_instance_transform(i, Transform3D(frame * flutter, rope_pts[i]))
		pen_mm.set_instance_color(i, palette[i % palette.size()])
	var pen_mmi := MultiMeshInstance3D.new()
	pen_mmi.name = "Derby_Pennant_Flags_MM"
	pen_mmi.multimesh = pen_mm
	pen_mmi.layers = PARK_LAYER
	pen_mmi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	pen_mmi.visibility_range_end = OVERLOOK_CULL_M
	pen_mmi.visibility_range_end_margin = 15.0
	root.add_child(pen_mmi)
	_pennant_mm = pen_mm
	_pennant_base_pts = rope_pts
	_derby_frame = frame
	derby_pennant_count = pennant_count

	# Commit arch wood & double-sided banner text with strict 180 m culling
	var mat_wood := _tabor_make_vc_mat("Tabor_Derby_Wood", 0.80, 0.04)
	var mat_red := StandardMaterial3D.new()
	mat_red.resource_name = "Tabor_Derby_TextRed"
	mat_red.albedo_color = Color(0.76, 0.11, 0.10)
	mat_red.roughness = 0.55
	var mat_navy := StandardMaterial3D.new()
	mat_navy.resource_name = "Tabor_Derby_TextNavy"
	mat_navy.albedo_color = Color(0.10, 0.18, 0.32)
	mat_navy.roughness = 0.58

	_tabor_commit(root, "Derby_Arch_Wood", st_wood, mat_wood, true)
	_tabor_commit(root, "Derby_Arch_Title", st_txt_red, mat_red, false)
	_tabor_commit(root, "Derby_Arch_Subtitle", st_txt_navy, mat_navy, false)
	derby_arch_built = true


func _make_pennant_triangle_mesh() -> ArrayMesh:
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	var p0 := Vector3(-0.15, 0.0, 0.0)
	var p1 := Vector3(0.15, 0.0, 0.0)
	var p2 := Vector3(0.0, -0.34, 0.0)
	for v: Vector3 in [p0, p1, p2]:
		st.set_normal(Vector3.BACK)
		st.add_vertex(v)
	var mesh := st.commit()
	var mat := StandardMaterial3D.new()
	mat.resource_name = "Tabor_Derby_Pennant"
	mat.vertex_color_use_as_albedo = true
	mat.cull_mode = BaseMaterial3D.CULL_DISABLED
	mat.roughness = 0.86
	mesh.surface_set_material(0, mat)
	return mesh


func _tabor_make_vc_mat(mat_name: String, rough: float, metal: float) -> StandardMaterial3D:
	var m := StandardMaterial3D.new()
	m.resource_name = mat_name
	m.vertex_color_use_as_albedo = true
	m.roughness = rough
	m.metallic = metal
	return m


func _tabor_commit(parent: Node3D, node_name: String, st: SurfaceTool, mat: Material, casts_shadow: bool) -> void:
	var mesh := st.commit()
	if mesh == null or mesh.get_surface_count() == 0:
		return
	mesh.surface_set_material(0, mat)
	var mi := MeshInstance3D.new()
	mi.name = node_name
	mi.mesh = mesh
	mi.layers = PARK_LAYER
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_ON if casts_shadow else GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	mi.visibility_range_end = OVERLOOK_CULL_M
	mi.visibility_range_end_margin = 15.0
	parent.add_child(mi)


func _tabor_add_collider(body: StaticBody3D, pos: Vector3, size: Vector3, rot: Basis) -> void:
	var cs := CollisionShape3D.new()
	var sh := BoxShape3D.new()
	sh.size = size
	cs.shape = sh
	cs.transform = Transform3D(rot, pos)
	body.add_child(cs)


func _tabor_add_box(st: SurfaceTool, center: Vector3, size: Vector3, rot: Basis, col: Color) -> void:
	var hx := size.x * 0.5
	var hy := size.y * 0.5
	var hz := size.z * 0.5
	var faces := [
		[Vector3.UP,      [Vector3(-hx, hy, -hz), Vector3(hx, hy, -hz), Vector3(hx, hy, hz), Vector3(-hx, hy, hz)]],
		[Vector3.DOWN,    [Vector3(-hx, -hy, hz), Vector3(hx, -hy, hz), Vector3(hx, -hy, -hz), Vector3(-hx, -hy, -hz)]],
		[Vector3.RIGHT,   [Vector3(hx, -hy, -hz), Vector3(hx, -hy, hz), Vector3(hx, hy, hz), Vector3(hx, hy, -hz)]],
		[Vector3.LEFT,    [Vector3(-hx, -hy, hz), Vector3(-hx, -hy, -hz), Vector3(-hx, hy, -hz), Vector3(-hx, hy, hz)]],
		[Vector3.BACK,    [Vector3(-hx, -hy, hz), Vector3(-hx, hy, hz), Vector3(hx, hy, hz), Vector3(hx, -hy, hz)]],
		[Vector3.FORWARD, [Vector3(hx, -hy, -hz), Vector3(hx, hy, -hz), Vector3(-hx, hy, -hz), Vector3(-hx, -hy, -hz)]],
	]
	for f: Array in faces:
		var n := (rot * (f[0] as Vector3)).normalized()
		var pts: Array = f[1]
		var w0 := center + rot * (pts[0] as Vector3)
		var w1 := center + rot * (pts[1] as Vector3)
		var w2 := center + rot * (pts[2] as Vector3)
		var w3 := center + rot * (pts[3] as Vector3)
		for v: Vector3 in [w0, w1, w2, w0, w2, w3]:
			st.set_normal(n)
			st.set_color(col)
			st.add_vertex(v)


func _tabor_add_cylinder(
	st: SurfaceTool, base_center: Vector3, radius: float, height: float,
	rot: Basis, col: Color, sides: int = 8
) -> void:
	for i in range(sides):
		var a0 := float(i) * TAU / float(sides)
		var a1 := float(i + 1) * TAU / float(sides)
		var p0 := Vector3(cos(a0) * radius, 0.0, sin(a0) * radius)
		var p1 := Vector3(cos(a1) * radius, 0.0, sin(a1) * radius)
		var t0 := p0 + Vector3(0.0, height, 0.0)
		var t1 := p1 + Vector3(0.0, height, 0.0)
		var n := (rot * Vector3(cos((a0 + a1) * 0.5), 0.0, sin((a0 + a1) * 0.5))).normalized()
		var w0 := base_center + rot * p0
		var w1 := base_center + rot * p1
		var wt0 := base_center + rot * t0
		var wt1 := base_center + rot * t1
		for v: Vector3 in [w0, w1, wt1, w0, wt1, wt0]:
			st.set_normal(n)
			st.set_color(col)
			st.add_vertex(v)
		var top_c := base_center + rot * Vector3(0.0, height, 0.0)
		var up_n := (rot * Vector3.UP).normalized()
		for v: Vector3 in [top_c, wt1, wt0]:
			st.set_normal(up_n)
			st.set_color(col * 1.04)
			st.add_vertex(v)


func _tabor_append_text(st: SurfaceTool, text: String, height: float, max_w: float, xf: Transform3D) -> void:
	var tm := TextMesh.new()
	tm.text = text
	tm.font_size = 44
	tm.pixel_size = height / 44.0
	tm.depth = 0.0
	tm.curve_step = 2.8
	tm.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	tm.vertical_alignment = VERTICAL_ALIGNMENT_CENTER
	if tm.get_surface_count() == 0:
		return
	var w := tm.get_aabb().size.x
	var s := minf(1.0, max_w / w) if w > 0.001 else 1.0
	st.append_from(tm, 0, Transform3D(xf.basis * Basis.from_scale(Vector3(s, s, 1.0)), xf.origin))


# ---------------------------------------------------------------------------------------
# 6. WIND-COUPLED MT. TABOR ATMOSPHERE (Reservoir Mist, Fir Needles/Leaves, Soaring Birds)
#    All effects strictly distance-culled <= 140 m, Layer 4 (mirror-excluded), 0 shadows!
# ---------------------------------------------------------------------------------------
const TABOR_DRIFT_SHADER := """
shader_type particles;
uniform vec3 box = vec3(18.0, 4.0, 18.0);
uniform vec3 wind = vec3(0.4, 0.0, 0.2);
uniform float fall_speed = 0.65;
uniform float flutter = 0.55;
uniform vec2 size_range = vec2(0.8, 1.3);
uniform vec3 col_a : source_color = vec3(1.0);
uniform vec3 col_b : source_color = vec3(1.0);

float rnd(uint n) {
	n = (n ^ 61u) ^ (n >> 16u);
	n *= 9u;
	n = n ^ (n >> 4u);
	n *= 0x27d4eb2du;
	n = n ^ (n >> 15u);
	return float(n & 0xffffffu) / 16777215.0;
}

void start() {
	uint s = NUMBER * 7u + RANDOM_SEED;
	vec3 p = (vec3(rnd(s), rnd(s + 1u), rnd(s + 2u)) * 2.0 - 1.0) * box;
	TRANSFORM = mat4(1.0);
	TRANSFORM[3].xyz = (EMISSION_TRANSFORM * vec4(p, 1.0)).xyz;
	CUSTOM = vec4(rnd(s + 3u) * 6.2831853, 0.0, mix(0.7, 2.2, rnd(s + 4u)), mix(size_range.x, size_range.y, rnd(s + 5u)));
	COLOR = vec4(mix(col_a, col_b, rnd(s + 6u)), 1.0);
	VELOCITY = wind;
}

void process() {
	CUSTOM.x = mod(CUSTOM.x + CUSTOM.z * DELTA, 6.2831853);
	CUSTOM.y = min(CUSTOM.y + DELTA / max(LIFETIME, 0.01), 1.0);
	float a = CUSTOM.x;
	VELOCITY = wind + vec3(cos(a) * flutter, -fall_speed * (1.0 + 0.35 * sin(a * 2.0)), sin(a) * flutter);
	float env = smoothstep(0.0, 0.10, CUSTOM.y) * (1.0 - smoothstep(0.90, 1.0, CUSTOM.y));
	float s = max(CUSTOM.w * env, 0.0001);
	float ca = cos(a), sa = sin(a);
	float cb = cos(a * 2.0), sb = sin(a * 2.0);
	mat3 ry = mat3(vec3(ca, 0.0, -sa), vec3(0.0, 1.0, 0.0), vec3(sa, 0.0, ca));
	mat3 rx = mat3(vec3(1.0, 0.0, 0.0), vec3(0.0, cb, sb), vec3(0.0, -sb, cb));
	mat3 m = ry * rx * s;
	TRANSFORM[0].xyz = m[0];
	TRANSFORM[1].xyz = m[1];
	TRANSFORM[2].xyz = m[2];
}
"""

const TABOR_BIRD_SHADER := """
shader_type spatial;
render_mode cull_disabled, unshaded, shadows_disabled;

varying flat float v_species;

void vertex() {
	v_species = INSTANCE_CUSTOM.y;
	float side = sign(VERTEX.x);
	float span = abs(VERTEX.x);
	VERTEX.x = side * span * cos(INSTANCE_CUSTOM.x);
	VERTEX.y += span * sin(INSTANCE_CUSTOM.x);
}

void fragment() {
	vec3 raven = vec3(0.016, 0.018, 0.024);
	vec3 hawk = vec3(0.125, 0.078, 0.046);
	ALBEDO = mix(raven, hawk, clamp(v_species, 0.0, 1.0));
}
"""


func _make_puff_texture() -> GradientTexture2D:
	var g := Gradient.new()
	g.offsets = PackedFloat32Array([0.0, 0.35, 0.72, 1.0])
	g.colors = PackedColorArray([Color(1, 1, 1, 1), Color(1, 1, 1, 0.60), Color(1, 1, 1, 0.16), Color(1, 1, 1, 0)])
	var t := GradientTexture2D.new()
	t.gradient = g
	t.width = 128
	t.height = 128
	t.fill = GradientTexture2D.FILL_RADIAL
	t.fill_from = Vector2(0.5, 0.5)
	t.fill_to = Vector2(1.0, 0.5)
	return t


func _fade_ramp(rise: float, fall: float) -> GradientTexture1D:
	var g := Gradient.new()
	g.offsets = PackedFloat32Array([0.0, rise, fall, 1.0])
	g.colors = PackedColorArray([Color(1, 1, 1, 0), Color.WHITE, Color.WHITE, Color(1, 1, 1, 0)])
	var t := GradientTexture1D.new()
	t.gradient = g
	return t


func _points_image(pts: PackedVector3Array) -> Image:
	var img := Image.create_empty(pts.size(), 1, false, Image.FORMAT_RGBF)
	for i in range(pts.size()):
		img.set_pixel(i, 0, Color(pts[i].x, pts[i].y, pts[i].z))
	return img


func _build_reservoir_mist(num: int, pm_data: Dictionary, center: Vector3, rx: float, rz: float) -> void:
	var src: Array = pm_data.get("verts", [])
	var pts := PackedVector3Array()
	for v: Array in src:
		if float(v[2]) > 2.2:
			pts.append(Vector3(float(v[0]) - center.x, _rng.randf_range(0.18, 0.68), float(v[1]) - center.z))
	if pts.is_empty():
		return
	var pm := ParticleProcessMaterial.new()
	pm.emission_shape = ParticleProcessMaterial.EMISSION_SHAPE_POINTS
	pm.emission_point_texture = ImageTexture.create_from_image(_points_image(pts))
	pm.emission_point_count = pts.size()
	pm.direction = Vector3(0.85, 0.015, 0.25).normalized()
	pm.spread = 46.0
	pm.flatness = 0.98
	pm.initial_velocity_min = 0.05
	pm.initial_velocity_max = 0.14
	pm.gravity = Vector3.ZERO
	pm.turbulence_enabled = true
	pm.turbulence_noise_strength = 0.22
	pm.turbulence_noise_scale = 5.0
	pm.turbulence_influence_min = 0.015
	pm.turbulence_influence_max = 0.048
	pm.scale_min = 0.88
	pm.scale_max = 1.55
	pm.angle_min = -3.5
	pm.angle_max = 3.5
	pm.angular_velocity_min = -0.35
	pm.angular_velocity_max = 0.35
	pm.color_ramp = _fade_ramp(0.32, 0.68)

	var mat := StandardMaterial3D.new()
	mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	mat.albedo_color = Color(0.85, 0.90, 0.94, 0.052)
	mat.albedo_texture = _puff_tex
	mat.vertex_color_use_as_albedo = true
	mat.billboard_mode = BaseMaterial3D.BILLBOARD_PARTICLES
	mat.billboard_keep_scale = true
	mat.particles_anim_h_frames = 1
	mat.particles_anim_v_frames = 1
	mat.particles_anim_loop = false
	mat.proximity_fade_enabled = true
	mat.proximity_fade_distance = 2.6
	mat.distance_fade_mode = BaseMaterial3D.DISTANCE_FADE_PIXEL_ALPHA
	mat.distance_fade_min_distance = 4.0
	mat.distance_fade_max_distance = 12.0

	var quad := QuadMesh.new()
	quad.size = Vector2(20.0, 1.8)
	quad.material = mat

	var p := GPUParticles3D.new()
	p.name = "Tabor_Reservoir_%d_Mist" % num
	p.layers = VFX_LAYER
	p.amount = 52
	p.lifetime = 19.0
	p.process_material = pm
	p.draw_pass_1 = quad
	p.visibility_aabb = AABB(Vector3(-rx - 10.0, -2.0, -rz - 10.0), Vector3(rx * 2.0 + 20.0, 6.0, rz * 2.0 + 20.0))
	p.local_coords = false
	p.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	p.visibility_range_end = PARK_ATMO_CULL_M
	p.visibility_range_end_margin = 16.0
	p.position = center
	p.preprocess = 10.0
	p.emitting = false
	add_child(p)
	_reservoir_mists.append({"node": p, "pm": pm, "mat": mat, "center": center, "rx": rx, "rz": rz})
	layer_counts["reservoir_%d_mist" % num] = 52


func _build_tabor_drift_layer() -> void:
	var sh := Shader.new()
	sh.code = TABOR_DRIFT_SHADER
	var maple_half := PackedVector2Array([
		Vector2(0.0, 0.078), Vector2(0.009, 0.056), Vector2(0.021, 0.054), Vector2(0.013, 0.021),
		Vector2(0.040, 0.044), Vector2(0.062, 0.040), Vector2(0.050, 0.020), Vector2(0.030, 0.004),
		Vector2(0.046, -0.020), Vector2(0.020, -0.024), Vector2(0.003, -0.030), Vector2(0.002, -0.075),
	])
	_tabor_needles = _make_tabor_drift_emitter(
		"Tabor_DouglasFir_Needles", 96, 10.0, sh, _tabor_needle_mesh(),
		Color(0.24, 0.38, 0.16), Color(0.47, 0.33, 0.15), 0.72, 0.60
	)
	_tabor_leaves = _make_tabor_drift_emitter(
		"Tabor_Maple_Leaves", 68, 11.0, sh, _tabor_fan_mesh(maple_half, 0.010),
		Color(0.92, 0.64, 0.14), Color(0.71, 0.28, 0.07), 0.48, 0.52
	)
	layer_counts["fir_needles"] = 96
	layer_counts["maple_leaves"] = 68


func _make_tabor_drift_emitter(
	nm: String, amount: int, life: float, sh: Shader, mesh: ArrayMesh,
	col_a: Color, col_b: Color, fall: float, flutter: float
) -> GPUParticles3D:
	var pm := ShaderMaterial.new()
	pm.shader = sh
	pm.set_shader_parameter("col_a", col_a)
	pm.set_shader_parameter("col_b", col_b)
	pm.set_shader_parameter("fall_speed", fall)
	pm.set_shader_parameter("flutter", flutter)
	_drift_mats.append(pm)
	_drift_base_flutters.append(flutter)
	var mat := StandardMaterial3D.new()
	mat.vertex_color_use_as_albedo = true
	mat.vertex_color_is_srgb = false
	mat.cull_mode = BaseMaterial3D.CULL_DISABLED
	mat.roughness = 0.75
	mat.backlight_enabled = true
	mat.backlight = Color(0.35, 0.28, 0.20)
	mesh.surface_set_material(0, mat)
	var p := GPUParticles3D.new()
	p.name = nm
	p.layers = VFX_LAYER
	p.amount = amount
	p.lifetime = life
	p.process_material = pm
	p.draw_pass_1 = mesh
	p.visibility_aabb = AABB(Vector3(-36.0, -14.0, -36.0), Vector3(72.0, 28.0, 72.0))
	p.local_coords = false
	p.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	p.visibility_range_end = PARK_ATMO_CULL_M
	p.visibility_range_end_margin = 14.0
	p.preprocess = life * 0.5
	p.emitting = false
	add_child(p)
	return p


func _tabor_needle_mesh() -> ArrayMesh:
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	var blades := [
		[Vector3(0.0, 0.0, -0.024), Vector3(0.0045, 0.002, 0.028), Vector3(-0.0045, 0.0, 0.026)],
		[Vector3(-0.002, 0.0, -0.020), Vector3(-0.015, 0.004, 0.022), Vector3(-0.008, -0.001, 0.024)],
		[Vector3(0.002, 0.0, -0.020), Vector3(0.015, 0.003, 0.022), Vector3(0.008, -0.001, 0.024)],
	]
	for tri: Array in blades:
		for v: Vector3 in tri:
			st.set_normal(Vector3.UP)
			st.add_vertex(v)
	return st.commit()


func _tabor_fan_mesh(half: PackedVector2Array, lift: float) -> ArrayMesh:
	var ring := PackedVector2Array(half)
	for i in range(half.size() - 1, -1, -1):
		if half[i].x > 0.0001:
			ring.append(Vector2(-half[i].x, half[i].y))
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	for i in range(ring.size()):
		var p := ring[i]
		var q := ring[(i + 1) % ring.size()]
		for v: Vector3 in [Vector3(0.0, lift, 0.0), Vector3(p.x, 0.0, p.y), Vector3(q.x, 0.0, q.y)]:
			st.set_normal(Vector3.UP)
			st.add_vertex(v)
	return st.commit()


func _make_tabor_bird_mesh() -> ArrayMesh:
	var verts := PackedVector3Array()
	var norms := PackedVector3Array()
	for side: float in [-1.0, 1.0]:
		var nose := Vector3(0.0, 0.0, -0.22)
		var tail := Vector3(0.0, 0.0, 0.28)
		var wrist := Vector3(side * 0.25, 0.0, -0.12)
		var tip := Vector3(side * 0.54, 0.0, 0.11)
		verts.append_array(PackedVector3Array([nose, wrist, tail, wrist, tip, tail.lerp(wrist, 0.45)]))
	for _i in range(verts.size()):
		norms.append(Vector3.UP)
	var arr: Array = []
	arr.resize(Mesh.ARRAY_MAX)
	arr[Mesh.ARRAY_VERTEX] = verts
	arr[Mesh.ARRAY_NORMAL] = norms
	var sh := Shader.new()
	sh.code = TABOR_BIRD_SHADER
	var mat := ShaderMaterial.new()
	mat.shader = sh
	var m := ArrayMesh.new()
	m.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arr)
	m.surface_set_material(0, mat)
	return m


func _build_tabor_birds() -> void:
	_bird_flocks.clear()
	park_bird_count = 0
	var bird_mesh := _make_tabor_bird_mesh()
	var zones: Array[Dictionary] = []
	if overlook_world_pos != Vector3.ZERO:
		zones.append({"name": "Tabor_Birds_Overlook", "anchor": overlook_world_pos + Vector3(-14.0, 24.0, 0.0), "count": 4, "hawks": 2})
	for idx in range(_reservoir_centers.size()):
		var rc := _reservoir_centers[idx]
		zones.append({"name": "Tabor_Birds_Res_%d" % idx, "anchor": rc + Vector3(0.0, 25.0, 0.0), "count": 4 if idx == 0 else 3, "hawks": 1})

	for z: Dictionary in zones:
		var anchor: Vector3 = z["anchor"]
		var count: int = int(z["count"])
		var hawks: int = int(z["hawks"])
		var birds: Array[Dictionary] = []
		for i in range(count):
			var is_hawk := i < hawks
			var rx := _rng.randf_range(30.0, 52.0) if is_hawk else _rng.randf_range(20.0, 38.0)
			var rz := _rng.randf_range(20.0, 36.0) if is_hawk else _rng.randf_range(16.0, 30.0)
			birds.append({
				"offset": Vector3(_rng.randf_range(-14.0, 14.0), _rng.randf_range(-5.0, 12.0), _rng.randf_range(-14.0, 14.0)),
				"rx": rx,
				"rz": rz,
				"figure8": (i % 2 == 0),
				"heading": _rng.randf_range(0.0, TAU),
				"t": _rng.randf_range(0.0, TAU),
				"speed": _rng.randf_range(7.4, 9.6) if is_hawk else _rng.randf_range(8.2, 10.8),
				"phase": _rng.randf_range(0.0, TAU),
				"size": _rng.randf_range(1.25, 1.48) if is_hawk else _rng.randf_range(0.92, 1.12),
				"species": 1.0 if is_hawk else 0.0,
			})
		var mm := MultiMesh.new()
		mm.transform_format = MultiMesh.TRANSFORM_3D
		mm.use_custom_data = true
		mm.mesh = bird_mesh
		mm.instance_count = count
		var mmi := MultiMeshInstance3D.new()
		mmi.name = String(z["name"])
		mmi.multimesh = mm
		mmi.position = anchor
		mmi.custom_aabb = AABB(Vector3(-74.0, -24.0, -74.0), Vector3(148.0, 56.0, 148.0))
		mmi.layers = VFX_LAYER
		mmi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		mmi.visibility_range_end = PARK_ATMO_CULL_M
		mmi.visibility_range_end_margin = 16.0
		mmi.visible = false
		add_child(mmi)
		_bird_flocks.append({"anchor": anchor, "birds": birds, "mm": mm, "mmi": mmi, "active": false})
		park_bird_count += count
	layer_counts["park_birds"] = park_bird_count


func _animate_tabor_birds(delta: float, cam_pos: Vector3) -> void:
	_atmo_clock += delta
	var w_xz := Vector2(_live_wind_vec.x, _live_wind_vec.z)
	var w_mps := w_xz.length()
	var w_dir := w_xz / w_mps if w_mps > 0.05 else Vector2(0.6, -0.8)
	var thermal_lift := clampf(_live_wind_vec.y * 1.6 + w_mps * 0.30, -1.5, 5.2)
	var gust_glide := clampf(w_mps / 9.0, 0.0, 1.0)
	var cull_sq := PARK_ATMO_CULL_M * PARK_ATMO_CULL_M

	for flock: Dictionary in _bird_flocks:
		if not bool(flock["active"]):
			continue
		var anchor: Vector3 = flock["anchor"]
		if cam_pos.distance_squared_to(anchor) > cull_sq:
			continue
		var mm: MultiMesh = flock["mm"]
		var birds: Array = flock["birds"]
		for i in range(birds.size()):
			var b: Dictionary = birds[i]
			var t: float = float(b["t"])
			var rx: float = float(b["rx"])
			var rz: float = float(b["rz"])
			var ph: float = float(b["phase"])
			var pos: Vector3
			var vel: Vector3
			var acc: Vector3
			if bool(b["figure8"]):
				pos = Vector3(rx * sin(t), 0.0, rz * 0.5 * sin(2.0 * t))
				vel = Vector3(rx * cos(t), 0.0, rz * cos(2.0 * t))
				acc = Vector3(-rx * sin(t), 0.0, -2.0 * rz * sin(2.0 * t))
			else:
				pos = Vector3(rx * cos(t), 0.0, rz * sin(t))
				vel = Vector3(-rx * sin(t), 0.0, rz * cos(t))
				acc = Vector3(-rx * cos(t), 0.0, -rz * sin(t))
			var turn := Basis(Vector3.UP, float(b["heading"]))
			var world_vel := turn * vel
			var vel_len := maxf(world_vel.length(), 1.0)
			var ground_dir := world_vel / vel_len
			var wind_align := Vector2(ground_dir.x, ground_dir.z).dot(w_dir)
			var eff_speed := clampf(float(b["speed"]) + wind_align * minf(w_mps * 0.45, 3.4), 4.4, 14.0)
			b["t"] = fposmod(t + delta * eff_speed / vel_len, TAU)

			var crab_dir := (ground_dir - Vector3(_live_wind_vec.x, 0.0, _live_wind_vec.z) * 0.068).normalized()
			if crab_dir.length_squared() < 0.01:
				crab_dir = ground_dir
			var world_acc := turn * acc
			var curvature := world_acc.dot(Vector3.UP.cross(ground_dir)) / (vel_len * vel_len)
			var bank := clampf(atan(eff_speed * eff_speed * curvature / 9.81), -0.64, 0.64)
			var size: float = float(b["size"])
			var orient := Basis.looking_at(crab_dir, Vector3.UP) * Basis(Vector3.BACK, bank) * Basis.from_scale(Vector3.ONE * size)
			var wind_sway := Vector3(w_dir.x, 0.0, w_dir.y) * sin(_atmo_clock * 0.34 + ph) * clampf(w_mps * 0.48, 0.6, 4.4)
			var bob := (1.5 + thermal_lift * 0.38) * sin(_atmo_clock * 0.23 + ph) + thermal_lift * 0.48
			mm.set_instance_transform(i, Transform3D(orient, (b["offset"] as Vector3) + turn * pos + wind_sway + Vector3.UP * bob))

			var species: float = float(b["species"])
			var flap_bias := clampf(0.40 - wind_align * 0.18 - gust_glide * 0.24 - species * 0.18, 0.06, 0.62)
			var burst := smoothstep(1.0 - flap_bias, 0.96, sin(_atmo_clock * 0.40 + ph * 2.1))
			var wing := lerpf(0.16, 0.28, gust_glide) + 0.04 * sin(_atmo_clock * 1.5 + ph) + burst * 0.44 * sin(_atmo_clock * (11.0 if species > 0.5 else 14.2) + ph)
			mm.set_instance_custom_data(i, Color(wing, species, 0.0, 0.0))


func _animate_derby_pennants(cam_pos: Vector3) -> void:
	if _pennant_mm == null or _pennant_base_pts.is_empty():
		return
	if cam_pos.distance_squared_to(derby_arch_world_pos) > (PARK_ATMO_CULL_M * PARK_ATMO_CULL_M):
		return
	var w_xz := Vector3(_live_wind_vec.x, 0.0, _live_wind_vec.z)
	var w_mps := w_xz.length()
	var along_z := w_xz.dot(_derby_frame.z)
	var base_lean := clampf(along_z * 0.085, -0.58, 0.58)
	var amp := clampf(0.08 + w_mps * 0.032, 0.08, 0.34)
	var freq := lerpf(3.2, 8.8, clampf(w_mps / 10.0, 0.0, 1.0))
	for i in range(_pennant_base_pts.size()):
		var phase := _atmo_clock * freq + float(i) * 0.55
		var swing := base_lean + amp * sin(phase) + amp * 0.35 * sin(phase * 1.9 + float(i))
		_pennant_mm.set_instance_transform(i, Transform3D(_derby_frame * Basis(Vector3.RIGHT, swing), _pennant_base_pts[i]))
