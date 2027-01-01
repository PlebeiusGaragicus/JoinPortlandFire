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
const CULL_M: float = 420.0                 # added to each chunk's own radius
const CULL_MARGIN: float = 25.0
const CHUNK_M: float = 180.0
const WATER_CULL_M: float = 1200.0              # never drawn from Station 9 (~1780 m away)
const LAMP_POOL: int = 6
const LAMP_RANGE_M: float = 110.0
const ACTIVE_M: float = 650.0               # beyond this from the park, _process does nothing but one distance test
const PLACEHOLDER_WATER := "Water_Reservoir_Pond"

var world_data: WorldData
var weather_ctrl: WeatherLightingController
var water_material: ShaderMaterial
var layer_counts: Dictionary = {}
var reservoir_levels: Dictionary = {}       # reservoir number -> water level (m)

var _park_rect: Rect2 = Rect2()
var _reservoir_rects: Array[Rect2] = []
var _lamp_positions: PackedVector3Array = PackedVector3Array()
var _lamp_lights: Array[OmniLight3D] = []
var _globe_mats: Array[StandardMaterial3D] = []
var _lining_mat: StandardMaterial3D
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

	var data := _load_data()
	if data.is_empty():
		return
	_build_park_layers(data)
	_build_reservoirs(data)
	_build_lamp_pool()
	_remove_placeholder_water.call_deferred()
	_slow_update(_camera_position())
	print("  MtTaborHeroPark: ", layer_counts, " | reservoir levels ", reservoir_levels)


func _process(delta: float) -> void:
	if not _is_setup:
		return
	_tick += delta
	if _tick < 0.25:
		return
	_tick = 0.0
	var cam_pos := _camera_position()
	var active := _distance_to_park(cam_pos) < ACTIVE_M
	if active or _was_active:               # one last pass on the way out switches the lights off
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
		_build_lining(num, res.get("lining", {}), center)
		var b: Dictionary = res["bounds"]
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


func _slow_update(cam_pos: Vector3) -> void:
	if weather_ctrl == null:
		return
	_update_lamps(cam_pos)
	if water_material == null:
		return
	var raining := weather_ctrl.rain_intensity > 0.1 or weather_ctrl.weather == WeatherLightingController.Weather.RAIN
	var rain := maxf(clampf(weather_ctrl.rain_intensity, 0.0, 1.0), 0.2) if raining else 0.0
	# wind_dir_deg is where the wind blows FROM; +X = East, -Z = North
	var a := deg_to_rad(weather_ctrl.wind_dir_deg + 180.0)
	var fog := weather_ctrl.env.fog_light_color if weather_ctrl.env != null else Color(0.66, 0.79, 0.94)
	water_material.set_shader_parameter("rain_intensity", rain)
	water_material.set_shader_parameter("wind_dir", Vector2(sin(a), -cos(a)))
	water_material.set_shader_parameter("wind_strength", clampf(weather_ctrl.wind_speed_mph * 0.44704 / 9.0, 0.0, 1.0))
	water_material.set_shader_parameter("sky_reflection_tint",
		fog.lerp(Color(0.42, 0.55, 0.66), 0.4 * (1.0 - weather_ctrl.night_factor)))
