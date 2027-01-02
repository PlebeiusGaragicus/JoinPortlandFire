class_name LaurelhurstCinematicVFX
extends Node3D
## V8 LAURELHURST PARK HERO LAYER + CINEMATIC PARTICLES
##   - 7 park MultiMesh layers, animated mallards and the reflective pond at its real OSM outline / DEM level
##   - Warm globe-lamp lighting at dusk, drifting pond mist
##   - Rain mist + ground splashes, Engine 9 tyre spray + exhaust, drifting leaves + blossoms
##
## Usage (after WeatherLightingController and Engine9Controller are in the tree):
##   var park_vfx := LaurelhurstCinematicVFX.new()
##   add_child(park_vfx)
##   park_vfx.setup(world_data, weather_ctrl, engine9)

const DATA_PATH := "res://data/laurelhurst_park_hero.json"
const WATER_SHADER := "res://shaders/laurelhurst_pond_water.gdshader"

## Render layer for everything here. NOTE: Engine 9's mirror cameras use cull_mask 1 | 2, so layer 1 IS drawn
## in the mirrors; layer value 8 is the one they skip (cab, chase and player cameras all include 8).
const PARK_LAYER: int = 1
const VFX_LAYER: int = 8

const CULL_M: float = 380.0
const CULL_MARGIN: float = 25.0
const WATER_MIST_CULL_M: float = 140.0
const PARK_ATMO_CULL_M: float = 140.0
const PARK_BIRD_COUNT: int = 6
const WATER_MIST_HEIGHT_M: float = 0.35
const BRIDGE_COLLISION_LAYER: int = 2 | 16   # Solid Layer 2 (Structures) + Layer 5 (Park Props) walkable collider
const CHUNK_M: float = 120.0
const LAMP_POOL: int = 8
const LAMP_RANGE_M: float = 95.0
const GLOBE_Y: float = 3.415
const DUCK_DRAFT: float = 0.045
const SPLASH_POINTS: int = 384
const SPLASH_RADIUS: float = 15.0
const STATION_FOOTPRINT := Rect2(-25.5, -14.0, 29.0, 22.5)   # x, z: no splashes inside Station 9

var world_data: WorldData
var weather_ctrl: WeatherLightingController
var engine9: Engine9Controller

var pond_center: Vector3 = Vector3.ZERO
var pond_rx: float = 0.0
var pond_rz: float = 0.0
var water_material: ShaderMaterial
var layer_counts: Dictionary = {}
var bridge_root: Node3D
var bridge_center: Vector3 = Vector3.ZERO
var bridge_built: bool = false
var bridge_lantern_count: int = 0
var legacy_bridge_hidden_count: int = 0
var water_mist_active: bool = false
var pond_mist_active: bool = false
var fir_needles_active: bool = false
var park_bird_count: int = 0

var _park_rect: Rect2 = Rect2()
var _pond_poly: PackedVector2Array = PackedVector2Array()
var _duck_rows: Array = []
var _duck_mm: MultiMesh
var _duck_t: float = 0.0
var _lamp_positions: PackedVector3Array = PackedVector3Array()
var _lamp_lights: Array[OmniLight3D] = []
var _globe_mats: Array[StandardMaterial3D] = []
var _probe: ReflectionProbe
var _probe_key: Vector3 = Vector3(-99.0, 0.0, 0.0)   # time of day, clouds, night factor at last capture

var _pond_mist: GPUParticles3D
var _pond_mist_pm: ParticleProcessMaterial
var _pond_mist_mat: StandardMaterial3D
var _water_mist: GPUParticles3D
var _water_mist_mat: StandardMaterial3D
var _water_mist_pm: ParticleProcessMaterial
var _rain_mist: GPUParticles3D
var _rain_mist_pm: ParticleProcessMaterial
var _rain_mist_mat: StandardMaterial3D
var _splash: GPUParticles3D
var _splash_mat: StandardMaterial3D
var _splash_img: Image
var _splash_tex: ImageTexture
var _splash_anchor: Vector3 = Vector3(1e9, 0.0, 1e9)
var _spray: Array[GPUParticles3D] = []
var _spray_pm: ParticleProcessMaterial
var _spray_mat: StandardMaterial3D
var _exhaust: GPUParticles3D
var _exhaust_mat: StandardMaterial3D
var _leaves: GPUParticles3D
var _petals: GPUParticles3D
var _fir_needles: GPUParticles3D
var _drift_mats: Array[ShaderMaterial] = []
var _drift_base_flutters: PackedFloat32Array = PackedFloat32Array()
var _park_birds: Array[Dictionary] = []
var _park_birds_mm: MultiMesh
var _park_birds_mmi: MultiMeshInstance3D
var _birds_anchor: Vector3 = Vector3.ZERO
var _bird_clock: float = 0.0
var _birds_in_range: bool = false
var _live_wind_vec: Vector3 = Vector3(1.2, 0.0, -1.6)

var _puff_tex: GradientTexture2D
var _rng: RandomNumberGenerator = RandomNumberGenerator.new()
var _tick: float = 1.0
var _is_setup: bool = false


func setup(wd: WorldData, wx: WeatherLightingController, e9: Engine9Controller) -> void:
	if _is_setup:
		return
	_is_setup = true
	name = "Laurelhurst_Cinematic_VFX"
	world_data = wd
	weather_ctrl = wx
	engine9 = e9
	_rng.seed = 1909
	_puff_tex = _make_puff_texture()

	var data := _load_data()
	if not data.is_empty():
		_build_park_layers(data)
		_build_pond(data)
		_build_arch_footbridge(data)
		_build_lamp_pool()
		_build_pond_mist(data)
		_build_water_mist_layer(data)
		_build_park_birds(data)
		_hide_placeholder_pond.call_deferred()

	_build_rain_layer()
	_build_engine_fx()
	_build_drift_layer()
	_slow_update(_camera_position())
	print("  LaurelhurstCinematicVFX: ", layer_counts)


func get_atmosphere_stats() -> Dictionary:
	return {
		"pond_mist_active": pond_mist_active,
		"water_mist_active": water_mist_active,
		"fir_needles_active": fir_needles_active,
		"park_bird_count": park_bird_count,
		"park_atmo_cull_m": PARK_ATMO_CULL_M,
		"live_wind_mps": _live_wind_vec.length(),
	}


func _process(delta: float) -> void:
	if not _is_setup:
		return
	var cam_pos := _camera_position()
	_animate_ducks(delta, cam_pos)
	if _birds_in_range:
		_animate_park_birds(delta, cam_pos)
	_update_engine_fx()
	_tick += delta
	if _tick >= 0.25:
		_tick = 0.0
		_slow_update(cam_pos)


# ---------------------------------------------------------------------------------------
# DATA & MESH HELPERS
# ---------------------------------------------------------------------------------------
func _load_data() -> Dictionary:
	var f := FileAccess.open(DATA_PATH, FileAccess.READ)
	if f == null:
		push_warning("LaurelhurstCinematicVFX: missing " + DATA_PATH + " (run scripts/build_v8_laurelhurst_hero_park.py)")
		return {}
	var parsed: Variant = JSON.parse_string(f.get_as_text())
	f.close()
	if typeof(parsed) != TYPE_DICTIONARY:
		push_warning("LaurelhurstCinematicVFX: invalid JSON in " + DATA_PATH)
		return {}
	return parsed as Dictionary


func _camera_position() -> Vector3:
	if not is_inside_tree():
		return Vector3.ZERO
	var cam := get_viewport().get_camera_3d()
	return cam.global_position if cam else Vector3.ZERO


func _distance_to_park(p: Vector3) -> float:
	if _park_rect.has_area():
		var q := Vector2(p.x, p.z)
		return q.distance_to(q.clamp(_park_rect.position, _park_rect.end))
	return p.distance_to(pond_center) if pond_center != Vector3.ZERO else 9999.0


func _distance_to_pond(p: Vector3) -> float:
	if pond_center == Vector3.ZERO:
		return 9999.0
	var q := Vector2(p.x, p.z)
	var lo := Vector2(pond_center.x - pond_rx, pond_center.z - pond_rz)
	var hi := Vector2(pond_center.x + pond_rx, pond_center.z + pond_rz)
	return q.distance_to(q.clamp(lo, hi))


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
		push_warning("LaurelhurstCinematicVFX: missing " + path + " (reimport the project after building assets)")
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
		elif "lily" in nm:
			sm.cull_mode = BaseMaterial3D.CULL_DISABLED
		elif "globe" in nm:
			sm.emission_enabled = true
			sm.emission = Color(1.0, 0.74, 0.43)
			_globe_mats.append(sm)
		mesh.surface_set_material(s, sm)


func _row_transform(r: Array) -> Transform3D:
	# gy is the exact DEM height; r[5] seats the prop on the rendered terrain, which is drawn slightly below it
	var sc := float(r[4])
	var drop := float(r[5]) if r.size() > 5 else 0.0
	return Transform3D(
		Basis(Vector3.UP, float(r[3])).scaled(Vector3(sc, sc, sc)),
		Vector3(float(r[0]), float(r[1]) + drop, float(r[2]))
	)


# ---------------------------------------------------------------------------------------
# 1. PARK MULTIMESH LAYERS
# ---------------------------------------------------------------------------------------
func _build_park_layers(data: Dictionary) -> void:
	var pb: Dictionary = data.get("park_bounds", {})
	if not pb.is_empty():
		var x0 := float(pb["xmin"])
		var z0 := float(pb["zmin"])
		_park_rect = Rect2(x0, z0, float(pb["xmax"]) - x0, float(pb["zmax"]) - z0)

	# key, glb, casts sun shadow
	var specs: Array[Array] = [
		["ferns", "res://assets_v4/park_sword_fern.glb", false],
		["rhododendrons", "res://assets_v4/park_rhododendron_bloom.glb", true],
		["willows", "res://assets_v4/park_weeping_willow.glb", true],
		["boulders", "res://assets_v4/park_boulder_mossy.glb", false],
		["lily_pads", "res://assets_v4/park_lily_pad.glb", false],
		["park_lamps", "res://assets_v4/park_lamp_historic.glb", true],
	]
	for sp in specs:
		var key := String(sp[0])
		var rows: Array = data.get(key, [])
		if key == "park_lamps":
			for r: Array in rows:
				_lamp_positions.append(_row_transform(r) * Vector3(0.0, GLOBE_Y, 0.0))
		var mesh := _load_mesh(String(sp[1]))
		if mesh != null:
			layer_counts[key] = _spawn_chunks(key, mesh, rows, bool(sp[2]))

	_duck_rows = data.get("ducks", [])
	var duck_mesh := _load_mesh("res://assets_v4/park_duck_mallard.glb")
	if duck_mesh != null and not _duck_rows.is_empty():
		_duck_mm = MultiMesh.new()
		_duck_mm.transform_format = MultiMesh.TRANSFORM_3D
		_duck_mm.mesh = duck_mesh
		_duck_mm.instance_count = _duck_rows.size()
		layer_counts["ducks"] = _duck_rows.size()


func _spawn_chunks(key: String, mesh: Mesh, rows: Array, shadows: bool) -> int:
	var buckets: Dictionary = {}
	for r: Array in rows:
		var cell := Vector2i(floori(float(r[0]) / CHUNK_M), floori(float(r[2]) / CHUNK_M))
		if not buckets.has(cell):
			buckets[cell] = []
		(buckets[cell] as Array).append(_row_transform(r))
	var n := 0
	for cell: Vector2i in buckets:
		var tfs: Array = buckets[cell]
		var mm := MultiMesh.new()
		mm.transform_format = MultiMesh.TRANSFORM_3D
		mm.mesh = mesh
		mm.instance_count = tfs.size()
		for i in range(tfs.size()):
			mm.set_instance_transform(i, tfs[i])
		var mmi := MultiMeshInstance3D.new()
		mmi.name = "Park_%s_%d_%d" % [key, cell.x, cell.y]
		mmi.multimesh = mm
		_configure_culling(mmi, shadows)
		add_child(mmi)
		n += tfs.size()
	return n


func _configure_culling(gi: GeometryInstance3D, shadows: bool) -> void:
	gi.layers = PARK_LAYER
	gi.visibility_range_end = CULL_M
	gi.visibility_range_end_margin = CULL_MARGIN
	gi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_ON if shadows else GeometryInstance3D.SHADOW_CASTING_SETTING_OFF


# ---------------------------------------------------------------------------------------
# 2. POND SURFACE & DUCKS
# ---------------------------------------------------------------------------------------
func _build_pond(data: Dictionary) -> void:
	var pc: Array = data.get("pond_center", [])
	if pc.size() < 3:
		return
	pond_center = Vector3(float(pc[0]), float(pc[1]), float(pc[2]))
	pond_rx = float(data.get("pond_rx", 0.0))
	pond_rz = float(data.get("pond_rz", 0.0))

	for q: Array in data.get("pond_outline", []):
		_pond_poly.append(Vector2(float(q[0]), float(q[1])))
	var pm: Dictionary = data.get("pond_mesh", {})
	var src: Array = pm.get("verts", [])
	var tris: Array = pm.get("tris", [])
	if src.is_empty() or tris.is_empty():
		return
	var verts := PackedVector3Array()
	var normals := PackedVector3Array()
	var uv := PackedVector2Array()
	var uv2 := PackedVector2Array()
	for v: Array in src:
		var p := Vector3(float(v[0]) - pond_center.x, 0.0, float(v[1]) - pond_center.z)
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

	water_material = ShaderMaterial.new()
	water_material.shader = load(WATER_SHADER) as Shader
	mesh.surface_set_material(0, water_material)

	var mi := MeshInstance3D.new()
	mi.name = "Laurelhurst_Pond_Surface"
	mi.mesh = mesh
	mi.position = pond_center
	mi.layers = PARK_LAYER
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	add_child(mi)

	# Mirrors the surrounding firs and willows in dry weather, when the simulator keeps SSR off
	_probe = ReflectionProbe.new()
	_probe.name = "Laurelhurst_Pond_Probe"
	_probe.update_mode = ReflectionProbe.UPDATE_ONCE
	_probe.size = Vector3(pond_rx * 2.0 + 6.0, 3.0, pond_rz * 2.0 + 6.0)
	_probe.origin_offset = Vector3(0.0, 1.2, 0.0)
	_probe.position = pond_center
	_probe.max_distance = 260.0
	_probe.ambient_mode = ReflectionProbe.AMBIENT_DISABLED
	_probe.enable_shadows = false
	_probe.cull_mask = 1 | 8
	add_child(_probe)

	if _duck_mm != null:
		var dmi := MultiMeshInstance3D.new()
		dmi.name = "Park_ducks"
		dmi.multimesh = _duck_mm
		dmi.custom_aabb = AABB(
			pond_center - Vector3(pond_rx, 0.5, pond_rz), Vector3(pond_rx * 2.0, 1.5, pond_rz * 2.0))
		_configure_culling(dmi, false)
		add_child(dmi)
		_pose_ducks()


func _animate_ducks(delta: float, cam_pos: Vector3) -> void:
	if _duck_mm == null:
		return
	if _distance_to_pond(cam_pos) > PARK_ATMO_CULL_M:
		return
	_duck_t += delta
	_pose_ducks()


func _pose_ducks() -> void:
	var wind_chop := clampf(Vector2(_live_wind_vec.x, _live_wind_vec.z).length() / 10.0, 0.0, 1.0)
	for i in range(_duck_rows.size()):
		var r: Array = _duck_rows[i]
		var a := float(r[6])
		var w := float(r[7])
		var t := fposmod(_duck_t / maxf(float(r[8]), 1.0) + float(r[9]) / TAU, 1.0) * TAU
		var frame := Basis(Vector3.UP, float(r[3]))
		var p := frame * Vector3(a * sin(t), 0.0, w * sin(2.0 * t))
		var d := frame * Vector3(a * cos(t), 0.0, 2.0 * w * cos(2.0 * t))
		var bob := sin(_duck_t * lerpf(1.7, 2.5, wind_chop) + float(i) * 2.1)
		var pos := Vector3(float(r[0]) + p.x, float(r[1]) - DUCK_DRAFT + bob * lerpf(0.006, 0.015, wind_chop), float(r[2]) + p.z)
		# The mesh faces -Z
		var b := Basis(Vector3.UP, atan2(-d.x, -d.z)) * Basis(Vector3.RIGHT, bob * lerpf(0.018, 0.042, wind_chop))
		var s := float(r[4])
		_duck_mm.set_instance_transform(i, Transform3D(b.scaled(Vector3(s, s, s)), pos))


func _hide_placeholder_pond() -> void:
	## landmarks_v4.glb carries an older elliptical pond disc (~0.3 m above water) AND a legacy floating brown
	## cedar footbridge slab (mat "Laurelhurst_Bridge_Cedar"). Both share CoeCircle_LaurelhurstPond_Mesh with
	## Coe Circle, so ONLY those surfaces are blanked at runtime without ever touching Coe Circle, terrain, or water!
	if not is_inside_tree() or get_parent() == null:
		return
	var blank_shader := Shader.new()
	blank_shader.code = "shader_type spatial;\nrender_mode unshaded, shadows_disabled;\nvoid fragment() { discard; }\n"
	var blank := ShaderMaterial.new()
	blank.shader = blank_shader
	for n: Node in get_parent().find_children("*", "MeshInstance3D", true, false):
		if is_ancestor_of(n):
			continue
		var mi := n as MeshInstance3D
		if mi.mesh == null:
			continue
		var node_nm := mi.name.to_lower()
		var is_protected := ("terrain" in node_nm or "ground" in node_nm or "water" in node_nm or "reservoir" in node_nm)
		var hid_bridge_surface := false
		for s in range(mi.mesh.get_surface_count()):
			var mat := mi.mesh.surface_get_material(s)
			if mat == null:
				continue
			var rname := mat.resource_name
			var rlow := rname.to_lower()
			if rname.begins_with("Laurelhurst_Pond_Water"):
				mi.set_surface_override_material(s, blank)
			elif (
				rname.begins_with("Laurelhurst_Bridge")
				or ("laurelhurst" in rlow and ("bridge" in rlow or "footbridge" in rlow))
			):
				mi.set_surface_override_material(s, blank)
				hid_bridge_surface = true
				legacy_bridge_hidden_count += 1
		if (
			not hid_bridge_surface
			and not is_protected
			and "laurelhurst" in node_nm
			and ("bridge" in node_nm or "footbridge" in node_nm)
		):
			mi.visible = false
			legacy_bridge_hidden_count += 1


# ---------------------------------------------------------------------------------------
# 2B. PACIFIC NW LAURELHURST PARK CURVED TIMBER-AND-STONE ARCH FOOTBRIDGE
# ---------------------------------------------------------------------------------------
func _bridge_arch_y(u: float, y_start: float, y_end: float, arch_rise: float) -> float:
	return lerpf(y_start, y_end, u) + 4.0 * arch_rise * u * (1.0 - u)


func _bridge_arch_slope(u: float, y_start: float, y_end: float, arch_rise: float, span_len: float) -> float:
	return ((y_end - y_start) + 4.0 * arch_rise * (1.0 - 2.0 * u)) / maxf(span_len, 0.1)


func _add_st_box(
	st: SurfaceTool,
	center: Vector3,
	size: Vector3,
	rot_basis: Basis,
	col: Color
) -> void:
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
	for f in faces:
		var n: Vector3 = (rot_basis * (f[0] as Vector3)).normalized()
		var pts: Array = f[1]
		var w0 := center + rot_basis * (pts[0] as Vector3)
		var w1 := center + rot_basis * (pts[1] as Vector3)
		var w2 := center + rot_basis * (pts[2] as Vector3)
		var w3 := center + rot_basis * (pts[3] as Vector3)
		for tri in [w0, w1, w2, w0, w2, w3]:
			st.set_normal(n)
			st.set_color(col)
			st.add_vertex(tri)


func _add_st_tapered_prism(
	st: SurfaceTool,
	base_center: Vector3,
	bot_w: float, bot_d: float,
	top_w: float, top_d: float,
	height_m: float,
	col_bot: Color,
	col_top: Color
) -> void:
	var bhw := bot_w * 0.5; var bhd := bot_d * 0.5
	var thw := top_w * 0.5; var thd := top_d * 0.5
	var b0 := base_center + Vector3(-bhw, 0.0, -bhd)
	var b1 := base_center + Vector3(bhw, 0.0, -bhd)
	var b2 := base_center + Vector3(bhw, 0.0, bhd)
	var b3 := base_center + Vector3(-bhw, 0.0, bhd)
	var t0 := base_center + Vector3(-thw, height_m, -thd)
	var t1 := base_center + Vector3(thw, height_m, -thd)
	var t2 := base_center + Vector3(thw, height_m, thd)
	var t3 := base_center + Vector3(-thw, height_m, thd)
	var quads := [
		[b0, b1, t1, t0, col_bot, col_top],
		[b1, b2, t2, t1, col_bot, col_top],
		[b2, b3, t3, t2, col_bot, col_top],
		[b3, b0, t0, t3, col_bot, col_top],
		[t0, t1, t2, t3, col_top, col_top],
	]
	for q in quads:
		var p0: Vector3 = q[0]; var p1: Vector3 = q[1]; var p2: Vector3 = q[2]; var p3: Vector3 = q[3]
		var c_lo: Color = q[4]; var c_hi: Color = q[5]
		var n := (p2 - p0).cross(p1 - p0).normalized()
		if n.length_squared() < 0.001:
			n = Vector3.UP
		for tri in [[p0, c_lo], [p1, c_lo], [p2, c_hi], [p0, c_lo], [p2, c_hi], [p3, c_hi]]:
			st.set_normal(n)
			st.set_color(tri[1])
			st.add_vertex(tri[0])


func _build_arch_footbridge(data: Dictionary) -> void:
	## Authentic Pacific Northwest Laurelhurst Park Curved Timber-and-Stone Arch Footbridge
	## spanning cleanly across Firwood Lake's western narrows onto the duck island:
	##   - Columbia River basalt battered stone abutments & curved arch haunches seated into the pond bed
	##   - Weathered Douglas fir curved arch stringers, individual deck planks & vertical timber railings
	##   - Subtle forged-iron cap bolts & 4 warm glowing cast-iron corner post lanterns (zero new lights!)
	##   - Solid Layer-2/5 walkable curved ramp collider + side guardrails so firefighters cross smoothly
	if pond_center == Vector3.ZERO and not data.has("pond_center"):
		return
	var start_xz := Vector2(-254.6, -1200.4)   # Solid west park shoreline bank
	var end_xz := Vector2(-240.2, -1192.4)     # Solid Firwood Lake duck island landing
	var span_vec := end_xz - start_xz
	var span_len := span_vec.length()          # ~16.47 m
	var half_len := span_len * 0.5
	var deck_w := 2.60
	var half_w := deck_w * 0.5
	var arch_rise := 1.35                      # ~1.7 m clearance over water at midspan; max grade ~18 deg

	var water_y := pond_center.y
	var y_start_world := maxf(world_data.sample_height(start_xz.x, start_xz.y) if world_data else water_y + 0.36, water_y + 0.22)
	var y_end_world := maxf(world_data.sample_height(end_xz.x, end_xz.y) if world_data else water_y + 0.18, water_y + 0.14)
	var y0 := y_start_world - water_y          # Local Y relative to water surface
	var y1 := y_end_world - water_y
	var bed_y := -1.85                         # Seated 1.85 m into the pond bed below water surface

	# Bridge local frame: +Z along span (west shore -> duck island), +X across width, +Y up
	var fwd := Vector3(span_vec.x, 0.0, span_vec.y).normalized()
	var right := Vector3.UP.cross(fwd).normalized()
	var bridge_basis := Basis(right, Vector3.UP, fwd)
	bridge_center = Vector3((start_xz.x + end_xz.x) * 0.5, water_y, (start_xz.y + end_xz.y) * 0.5)

	bridge_root = Node3D.new()
	bridge_root.name = "Laurelhurst_Arch_Footbridge"
	bridge_root.transform = Transform3D(bridge_basis, bridge_center)
	add_child(bridge_root)

	var st_stone := SurfaceTool.new(); st_stone.begin(Mesh.PRIMITIVE_TRIANGLES)
	var st_timber := SurfaceTool.new(); st_timber.begin(Mesh.PRIMITIVE_TRIANGLES)
	var st_iron := SurfaceTool.new(); st_iron.begin(Mesh.PRIMITIVE_TRIANGLES)
	var st_glass := SurfaceTool.new(); st_glass.begin(Mesh.PRIMITIVE_TRIANGLES)

	# 1. STONE-FACED BASALT ABUTMENTS, GRANITE COPING, WING WALLS & ARCH HAUNCHES
	var col_moss_base := Color(0.24, 0.27, 0.22)
	var col_basalt := Color(0.37, 0.36, 0.34)
	var col_granite := Color(0.50, 0.49, 0.46)
	for end_i in range(2):
		var sgn := -1.0 if end_i == 0 else 1.0
		var z_abut := sgn * (half_len - 0.55)
		var end_y := y0 if end_i == 0 else y1
		var pier_h := (end_y - 0.10) - bed_y
		# Main battered masonry abutment seated deeply into the pond bed
		_add_st_tapered_prism(st_stone, Vector3(0.0, bed_y, z_abut), deck_w + 1.50, 2.75, deck_w + 0.78, 1.95, pier_h, col_moss_base, col_basalt)
		# Bevelled granite cap coping stone
		_add_st_box(st_stone, Vector3(0.0, end_y - 0.04, z_abut), Vector3(deck_w + 0.96, 0.16, 2.15), Basis.IDENTITY, col_granite)
		# Flared entry stone wing-walls & approach curb apron
		for sx: float in [-1.0, 1.0]:
			var wing_z := z_abut + sgn * 1.45
			var wing_x := sx * (half_w + 0.46)
			_add_st_tapered_prism(st_stone, Vector3(wing_x, bed_y + 0.4, wing_z), 0.68, 1.90, 0.44, 1.60, (end_y + 0.56) - (bed_y + 0.4), col_moss_base, col_basalt)
			_add_st_box(st_stone, Vector3(wing_x, end_y + 0.60, wing_z), Vector3(0.52, 0.10, 1.72), Basis.IDENTITY, col_granite)
		# Stone approach threshold slab blending smoothly into the park path / island earth
		var app_z := z_abut + sgn * 1.55
		var app_pitch := sgn * 0.11
		_add_st_box(st_stone, Vector3(0.0, end_y - 0.12, app_z), Vector3(deck_w + 0.16, 0.24, 1.70), Basis(Vector3.RIGHT, app_pitch), col_basalt.lerp(col_granite, 0.4))
		# Stone arch spandrel haunches springing into the water beneath the timber arch
		for hi in range(3):
			var frac := 0.06 + float(hi) * 0.055
			var u_h := frac if end_i == 0 else (1.0 - frac)
			var zh := (u_h - 0.5) * span_len
			var arch_y := _bridge_arch_y(u_h, y0, y1, arch_rise) - 0.34
			var col_h := maxf(arch_y - (bed_y + 0.25), 0.45)
			for sx: float in [-1.0, 1.0]:
				_add_st_tapered_prism(st_stone, Vector3(sx * 1.08, bed_y + 0.25, zh), 0.54, 0.96, 0.38, 0.78, col_h, col_moss_base, col_basalt)

	# 2. WEATHERED DOUGLAS FIR CURVED ARCH STRINGERS & CROSS-BEAMS
	var col_fir_beam := Color(0.30, 0.21, 0.14)
	var col_fir_rail := Color(0.37, 0.26, 0.17)
	var col_iron := Color(0.11, 0.12, 0.13)
	var seg_n := 16
	for i in range(seg_n):
		var u_a := float(i) / float(seg_n)
		var u_b := float(i + 1) / float(seg_n)
		var u_m := (u_a + u_b) * 0.5
		var ya := _bridge_arch_y(u_a, y0, y1, arch_rise)
		var yb := _bridge_arch_y(u_b, y0, y1, arch_rise)
		var za := (u_a - 0.5) * span_len
		var zb := (u_b - 0.5) * span_len
		var zm := (za + zb) * 0.5
		var ym := (ya + yb) * 0.5
		var chord := Vector2(zb - za, yb - ya).length() + 0.06
		var pitch := -atan2(yb - ya, zb - za)
		var rb := Basis(Vector3.RIGHT, pitch)
		# Outer heavy laminated Douglas fir arch beams + center spine stringer
		for bx: float in [-1.06, 0.0, 1.06]:
			var bw := 0.22 if absf(bx) > 0.5 else 0.16
			var bh := 0.34 if absf(bx) > 0.5 else 0.24
			_add_st_box(st_timber, Vector3(bx, ym - 0.20, zm), Vector3(bw, bh, chord), rb, col_fir_beam)
		# Transverse cross-tie beam & forged iron tie bolts every 2 segments
		if i % 2 == 1:
			_add_st_box(st_timber, Vector3(0.0, ym - 0.24, zm), Vector3(deck_w + 0.18, 0.14, 0.14), Basis.IDENTITY, col_fir_beam * 0.92)
			for sx: float in [-1.0, 1.0]:
				_add_st_box(st_iron, Vector3(sx * 1.22, ym - 0.20, zm), Vector3(0.07, 0.18, 0.09), Basis.IDENTITY, col_iron)
		# Continuous curved top handrail & lower rail on both sides
		for sx: float in [-1.0, 1.0]:
			var rx := sx * (half_w + 0.03)
			_add_st_box(st_timber, Vector3(rx, ym + 1.03, zm), Vector3(0.14, 0.07, chord + 0.02), rb, col_fir_rail * 1.06)
			_add_st_box(st_timber, Vector3(rx, ym + 0.22, zm), Vector3(0.08, 0.06, chord + 0.02), rb, col_fir_rail * 0.94)
			# Side timber toe-curb along deck edges
			_add_st_box(st_timber, Vector3(sx * (half_w - 0.04), ym + 0.07, zm), Vector3(0.10, 0.09, chord + 0.02), rb, col_fir_beam * 1.05)

	# 3. INDIVIDUAL WEATHERED DOUGLAS FIR DECK PLANKS (46 planks following arch curvature)
	var plank_n := 46
	var plank_step := span_len / float(plank_n)
	for i in range(plank_n):
		var u := (float(i) + 0.5) / float(plank_n)
		var zp := (u - 0.5) * span_len
		var yp := _bridge_arch_y(u, y0, y1, arch_rise)
		var slope := _bridge_arch_slope(u, y0, y1, arch_rise, span_len)
		var rb := Basis(Vector3.RIGHT, -atan(slope))
		var shade := 0.86 + 0.22 * fposmod(sin(float(i) * 12.9898) * 43758.5453, 1.0)
		var pcol := Color(0.41 * shade, 0.31 * shade, 0.22 * shade)
		_add_st_box(st_timber, Vector3(0.0, yp, zp), Vector3(deck_w + 0.14, 0.075, plank_step * 0.88), rb, pcol)

	# 4. TIMBER NEWEL POSTS, VERTICAL BALUSTERS, FORGED IRON CAP BOLTS & 4 CORNER POST LANTERNS
	var post_n := 8
	for i in range(post_n + 1):
		var u := float(i) / float(post_n)
		var zp := (u - 0.5) * span_len
		var yp := _bridge_arch_y(u, y0, y1, arch_rise)
		var is_corner := (i == 0 or i == post_n)
		var post_w := 0.22 if is_corner else 0.13
		var post_h := 1.30 if is_corner else 1.12
		for sx: float in [-1.0, 1.0]:
			var px := sx * (half_w + 0.03)
			_add_st_box(st_timber, Vector3(px, yp + post_h * 0.5 - 0.04, zp), Vector3(post_w, post_h, post_w), Basis.IDENTITY, col_fir_rail)
			# Forged-iron base bracket & cap bolt on every post
			_add_st_box(st_iron, Vector3(px, yp + 0.06, zp), Vector3(post_w + 0.03, 0.09, post_w + 0.03), Basis.IDENTITY, col_iron)
			if not is_corner:
				_add_st_box(st_iron, Vector3(px, yp + post_h - 0.02, zp), Vector3(post_w + 0.03, 0.035, post_w + 0.03), Basis.IDENTITY, col_iron)
				_add_st_box(st_iron, Vector3(px, yp + post_h + 0.015, zp), Vector3(0.045, 0.035, 0.045), Basis.IDENTITY, col_iron)
			else:
				# Cast-iron bridge post lantern mounted atop each of the 4 corner newel posts
				var ly := yp + post_h - 0.04
				_add_st_box(st_iron, Vector3(px, ly + 0.04, zp), Vector3(0.26, 0.08, 0.26), Basis.IDENTITY, col_iron)
				_add_st_box(st_iron, Vector3(px, ly + 0.12, zp), Vector3(0.18, 0.08, 0.18), Basis.IDENTITY, col_iron)
				# 4 lantern corner mullions
				for mx: float in [-0.085, 0.085]:
					for mz: float in [-0.085, 0.085]:
						_add_st_box(st_iron, Vector3(px + mx, ly + 0.29, zp + mz), Vector3(0.022, 0.28, 0.022), Basis.IDENTITY, col_iron)
				# Flared pagoda hood & finial
				_add_st_tapered_prism(st_iron, Vector3(px, ly + 0.43, zp), 0.30, 0.30, 0.12, 0.12, 0.12, col_iron, col_iron)
				_add_st_box(st_iron, Vector3(px, ly + 0.58, zp), Vector3(0.045, 0.07, 0.045), Basis.IDENTITY, col_iron)
				# Warm frosted amber lantern glass core
				_add_st_box(st_glass, Vector3(px, ly + 0.29, zp), Vector3(0.145, 0.24, 0.145), Basis.IDENTITY, Color(1.0, 0.88, 0.66))
				# Register world lantern position into existing ZERO-shadow lamp pool!
				var world_lantern := bridge_center + bridge_basis * Vector3(px, ly + 0.29, zp)
				_lamp_positions.append(world_lantern)
				bridge_lantern_count += 1

	# Vertical timber balusters along both curved railings (28 per side)
	var bal_n := 28
	for i in range(bal_n):
		var u := (float(i) + 0.5) / float(bal_n)
		var zb := (u - 0.5) * span_len
		var yb := _bridge_arch_y(u, y0, y1, arch_rise)
		for sx: float in [-1.0, 1.0]:
			var bx := sx * (half_w + 0.03)
			_add_st_box(st_timber, Vector3(bx, yb + 0.62, zb), Vector3(0.045, 0.78, 0.045), Basis.IDENTITY, col_fir_rail * 0.96)

	# 5. CREATE 4 LEAN MESH INSTANCES (Layer 1, culled cleanly at CULL_M = 380m!)
	var mat_stone := StandardMaterial3D.new()
	mat_stone.vertex_color_use_as_albedo = true
	mat_stone.roughness = 0.88
	mat_stone.metallic = 0.02

	var mat_timber := StandardMaterial3D.new()
	mat_timber.vertex_color_use_as_albedo = true
	mat_timber.roughness = 0.84
	mat_timber.metallic = 0.02

	var mat_iron := StandardMaterial3D.new()
	mat_iron.albedo_color = col_iron
	mat_iron.metallic = 0.82
	mat_iron.roughness = 0.36

	var mat_glass := StandardMaterial3D.new()
	mat_glass.albedo_color = Color(1.0, 0.90, 0.72)
	mat_glass.roughness = 0.22
	mat_glass.emission_enabled = true
	mat_glass.emission = Color(1.0, 0.72, 0.36)
	mat_glass.emission_energy_multiplier = 0.08
	_globe_mats.append(mat_glass)

	var parts := [
		["Laurelhurst_Bridge_Stonework", st_stone.commit(), mat_stone, true],
		["Laurelhurst_Bridge_Timber", st_timber.commit(), mat_timber, true],
		["Laurelhurst_Bridge_Ironwork", st_iron.commit(), mat_iron, false],
		["Laurelhurst_Bridge_LanternGlass", st_glass.commit(), mat_glass, false],
	]
	for p in parts:
		var mi := MeshInstance3D.new()
		mi.name = String(p[0])
		mi.mesh = p[1] as Mesh
		mi.material_override = p[2] as Material
		_configure_culling(mi, bool(p[3]))
		bridge_root.add_child(mi)

	# 6. SOLID WALKABLE RAMP COLLIDER (Layer 2 | Layer 5) + SIDE GUARDRAILS
	var body := StaticBody3D.new()
	body.name = "Laurelhurst_Bridge_Collider"
	body.collision_layer = BRIDGE_COLLISION_LAYER
	body.collision_mask = 0
	bridge_root.add_child(body)

	var col_segs := 10
	for i in range(col_segs):
		var ua := float(i) / float(col_segs)
		var ub := float(i + 1) / float(col_segs)
		var za := (ua - 0.5) * span_len
		var zb := (ub - 0.5) * span_len
		var ya := _bridge_arch_y(ua, y0, y1, arch_rise)
		var yb := _bridge_arch_y(ub, y0, y1, arch_rise)
		var seg_len := Vector2(zb - za, yb - ya).length() + 0.14
		var pitch := -atan2(yb - ya, zb - za)
		var cs := CollisionShape3D.new()
		var box := BoxShape3D.new()
		box.size = Vector3(deck_w + 0.12, 0.24, seg_len)
		cs.shape = box
		cs.transform = Transform3D(Basis(Vector3.RIGHT, pitch), Vector3(0.0, (ya + yb) * 0.5 - 0.08, (za + zb) * 0.5))
		body.add_child(cs)

	# Smooth approach ramps onto west shore & duck island
	for end_i in range(2):
		var sgn := -1.0 if end_i == 0 else 1.0
		var ey := y0 if end_i == 0 else y1
		var cs_app := CollisionShape3D.new()
		var b_app := BoxShape3D.new()
		b_app.size = Vector3(deck_w + 0.16, 0.24, 1.85)
		cs_app.shape = b_app
		cs_app.transform = Transform3D(
			Basis(Vector3.RIGHT, sgn * 0.11),
			Vector3(0.0, ey - 0.12, sgn * (half_len + 0.90))
		)
		body.add_child(cs_app)

	# Left & right railing guard colliders so firefighters never slip off the curved bridge
	var rail_segs := 6
	for i in range(rail_segs):
		var ua := float(i) / float(rail_segs)
		var ub := float(i + 1) / float(rail_segs)
		var za := (ua - 0.5) * span_len
		var zb := (ub - 0.5) * span_len
		var ya := _bridge_arch_y(ua, y0, y1, arch_rise)
		var yb := _bridge_arch_y(ub, y0, y1, arch_rise)
		var seg_len := Vector2(zb - za, yb - ya).length() + 0.08
		var pitch := -atan2(yb - ya, zb - za)
		for sx: float in [-1.0, 1.0]:
			var cs_r := CollisionShape3D.new()
			var b_r := BoxShape3D.new()
			b_r.size = Vector3(0.18, 1.06, seg_len)
			cs_r.shape = b_r
			cs_r.transform = Transform3D(
				Basis(Vector3.RIGHT, pitch),
				Vector3(sx * (half_w + 0.06), (ya + yb) * 0.5 + 0.54, (za + zb) * 0.5)
			)
			body.add_child(cs_r)

	bridge_built = true
	layer_counts["arch_footbridge"] = 1
	layer_counts["bridge_lanterns"] = bridge_lantern_count


# ---------------------------------------------------------------------------------------
# 3. LAMPS & POND MIST
# ---------------------------------------------------------------------------------------
func _build_lamp_pool() -> void:
	for i in range(LAMP_POOL):
		var l := OmniLight3D.new()
		l.name = "ParkGlobe_Pool_%d" % i
		l.light_color = Color(1.0, 0.76, 0.46)
		l.light_energy = 0.0
		l.omni_range = 15.0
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
	var near: Array[Vector2] = []                          # (distance, lamp index)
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
			l.light_energy = 3.4 * night * (1.0 - smoothstep(LAMP_RANGE_M * 0.6, LAMP_RANGE_M, near[i].x))


func _build_pond_mist(data: Dictionary) -> void:
	# Emit wide, flat horizontal mist ribbons over open water (never rotated into vertical columns!)
	var src: Array = (data.get("pond_mesh", {}) as Dictionary).get("verts", [])
	var pts := PackedVector3Array()
	for v: Array in src:
		if float(v[2]) > 2.5:
			pts.append(Vector3(float(v[0]) - pond_center.x, _rng.randf_range(0.20, 0.65), float(v[1]) - pond_center.z))
	if pts.is_empty():
		return
	_pond_mist_pm = ParticleProcessMaterial.new()
	_set_emission_points(_pond_mist_pm, ImageTexture.create_from_image(_points_image(pts)), pts.size())
	_pond_mist_pm.direction = Vector3(1.0, 0.02, 0.3).normalized()
	_pond_mist_pm.spread = 55.0
	_pond_mist_pm.flatness = 0.96
	_pond_mist_pm.initial_velocity_min = 0.05
	_pond_mist_pm.initial_velocity_max = 0.16
	_pond_mist_pm.gravity = Vector3.ZERO
	_pond_mist_pm.turbulence_enabled = true
	_pond_mist_pm.turbulence_noise_strength = 0.18
	_pond_mist_pm.turbulence_noise_scale = 4.6
	_pond_mist_pm.turbulence_influence_min = 0.015
	_pond_mist_pm.turbulence_influence_max = 0.045
	_pond_mist_pm.scale_min = 0.85
	_pond_mist_pm.scale_max = 1.55
	_pond_mist_pm.angle_min = -4.0
	_pond_mist_pm.angle_max = 4.0
	_pond_mist_pm.color_ramp = _fade_ramp(0.32, 0.68)
	_pond_mist_mat = _puff_material(Color(0.82, 0.87, 0.92, 0.055), 2.4, 3.5, 11.0)
	_pond_mist = _emitter("Pond_Mist", 76, 18.0, _pond_mist_pm, _quad(Vector2(16.0, 2.0), _pond_mist_mat),
		AABB(Vector3(-pond_rx - 10.0, -3.0, -pond_rz - 10.0), Vector3(pond_rx * 2.0 + 20.0, 8.0, pond_rz * 2.0 + 20.0)))
	_pond_mist.position = pond_center
	_pond_mist.preprocess = 12.0
	_pond_mist.visibility_range_end = PARK_ATMO_CULL_M
	_pond_mist.visibility_range_end_margin = 16.0
	add_child(_pond_mist)


func _build_water_mist_layer(data: Dictionary) -> void:
	## Whisper-soft wide horizontal Firwood Lake Morning/Dusk Mist Ribbons hugging 0.15–0.65 m above
	## open water & drifting around the arch footbridge piers (Layer 4, culled at 240 m, ~0.055 opacity).
	var src: Array = (data.get("pond_mesh", {}) as Dictionary).get("verts", [])
	var pts := PackedVector3Array()
	for v: Array in src:
		if float(v[2]) > 1.8:
			pts.append(Vector3(float(v[0]) - pond_center.x, _rng.randf_range(0.15, 0.65), float(v[1]) - pond_center.z))
	# Seed additional low-hugging mist ribbons directly around the arch footbridge piers & narrows!
	if bridge_center != Vector3.ZERO:
		var bc_local := bridge_center - pond_center
		for i in range(18):
			var ang := float(i) * (TAU / 18.0) + _rng.randf_range(-0.18, 0.18)
			var rad := _rng.randf_range(2.2, 11.5)
			pts.append(Vector3(
				bc_local.x + cos(ang) * rad,
				_rng.randf_range(0.15, 0.62),
				bc_local.z + sin(ang) * rad
			))
	if pts.is_empty():
		return
	_water_mist_pm = ParticleProcessMaterial.new()
	_set_emission_points(_water_mist_pm, ImageTexture.create_from_image(_points_image(pts)), pts.size())
	_water_mist_pm.direction = Vector3(0.85, 0.01, 0.25).normalized()
	_water_mist_pm.spread = 48.0
	_water_mist_pm.flatness = 0.98
	_water_mist_pm.initial_velocity_min = 0.03
	_water_mist_pm.initial_velocity_max = 0.11
	_water_mist_pm.gravity = Vector3.ZERO
	_water_mist_pm.turbulence_enabled = true
	_water_mist_pm.turbulence_noise_strength = 0.20
	_water_mist_pm.turbulence_noise_scale = 5.0
	_water_mist_pm.turbulence_influence_min = 0.015
	_water_mist_pm.turbulence_influence_max = 0.045
	_water_mist_pm.scale_min = 0.90
	_water_mist_pm.scale_max = 1.55
	# Keep ribbons strictly horizontal (never spinning vertical into isolated puff columns!)
	_water_mist_pm.angle_min = -3.5
	_water_mist_pm.angle_max = 3.5
	_water_mist_pm.angular_velocity_min = -0.35
	_water_mist_pm.angular_velocity_max = 0.35
	_water_mist_pm.color_ramp = _fade_ramp(0.32, 0.68)

	_water_mist_mat = _puff_material(Color(0.86, 0.91, 0.95, 0.055), 2.6, 4.0, 12.0)
	_water_mist = _emitter(
		"Firwood_Lake_Water_Mist",
		60,
		20.0,
		_water_mist_pm,
		_quad(Vector2(22.0, 1.75), _water_mist_mat),
		AABB(Vector3(-pond_rx - 12.0, -2.0, -pond_rz - 12.0), Vector3(pond_rx * 2.0 + 24.0, 6.0, pond_rz * 2.0 + 24.0))
	)
	_water_mist.position = pond_center
	_water_mist.preprocess = 12.0
	_water_mist.visibility_range_end = WATER_MIST_CULL_M
	_water_mist.visibility_range_end_margin = 16.0
	add_child(_water_mist)
	layer_counts["water_mist"] = 60


# ---------------------------------------------------------------------------------------
# 3B. WIND-COUPLED SOARING LAURELHURST PARK BIRDS (1 MultiMesh, <= 140 m cull, 0 shadows)
# ---------------------------------------------------------------------------------------
const PARK_BIRD_SHADER := """
shader_type spatial;
render_mode cull_disabled, unshaded, shadows_disabled;

// INSTANCE_CUSTOM.x = wing flap angle (radians); INSTANCE_CUSTOM.y = hawk/crow shade (0=crow, 1=hawk)
varying flat float v_species;

void vertex() {
	v_species = INSTANCE_CUSTOM.y;
	float side = sign(VERTEX.x);
	float span = abs(VERTEX.x);
	VERTEX.x = side * span * cos(INSTANCE_CUSTOM.x);
	VERTEX.y += span * sin(INSTANCE_CUSTOM.x);
}

void fragment() {
	vec3 crow = vec3(0.018, 0.020, 0.026);
	vec3 hawk = vec3(0.115, 0.072, 0.044);
	ALBEDO = mix(crow, hawk, clamp(v_species, 0.0, 1.0));
}
"""


func _make_park_bird_mesh() -> ArrayMesh:
	# 4-triangle swept soaring silhouette (1.0 m base wingspan, nose toward -Z)
	var verts := PackedVector3Array()
	var norms := PackedVector3Array()
	for side: float in [-1.0, 1.0]:
		var nose := Vector3(0.0, 0.0, -0.22)
		var tail := Vector3(0.0, 0.0, 0.28)
		var wrist := Vector3(side * 0.25, 0.0, -0.12)
		var tip := Vector3(side * 0.52, 0.0, 0.11)
		verts.append_array(PackedVector3Array([nose, wrist, tail, wrist, tip, tail.lerp(wrist, 0.45)]))
	for _i in range(verts.size()):
		norms.append(Vector3.UP)
	var arr: Array = []
	arr.resize(Mesh.ARRAY_MAX)
	arr[Mesh.ARRAY_VERTEX] = verts
	arr[Mesh.ARRAY_NORMAL] = norms
	var sh := Shader.new()
	sh.code = PARK_BIRD_SHADER
	var mat := ShaderMaterial.new()
	mat.shader = sh
	var m := ArrayMesh.new()
	m.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arr)
	m.surface_set_material(0, mat)
	return m


func _build_park_birds(_data: Dictionary) -> void:
	if pond_center == Vector3.ZERO:
		return
	_birds_anchor = pond_center + Vector3(0.0, 26.0, 0.0)
	_park_birds.clear()
	for i in range(PARK_BIRD_COUNT):
		var is_hawk := i < 2
		var rx := _rng.randf_range(34.0, 56.0) if is_hawk else _rng.randf_range(22.0, 42.0)
		var rz := _rng.randf_range(20.0, 34.0) if is_hawk else _rng.randf_range(16.0, 28.0)
		_park_birds.append({
			"offset": Vector3(_rng.randf_range(-16.0, 16.0), _rng.randf_range(-6.0, 12.0), _rng.randf_range(-12.0, 12.0)),
			"rx": rx,
			"rz": rz,
			"figure8": (i % 2 == 0),
			"heading": _rng.randf_range(0.0, TAU),
			"t": _rng.randf_range(0.0, TAU),
			"speed": _rng.randf_range(7.2, 9.4) if is_hawk else _rng.randf_range(8.0, 10.6),
			"phase": _rng.randf_range(0.0, TAU),
			"size": _rng.randf_range(1.22, 1.42) if is_hawk else _rng.randf_range(0.88, 1.08),
			"species": 1.0 if is_hawk else 0.0,
		})
	_park_birds_mm = MultiMesh.new()
	_park_birds_mm.transform_format = MultiMesh.TRANSFORM_3D
	_park_birds_mm.use_custom_data = true
	_park_birds_mm.mesh = _make_park_bird_mesh()
	_park_birds_mm.instance_count = _park_birds.size()
	_park_birds_mmi = MultiMeshInstance3D.new()
	_park_birds_mmi.name = "Laurelhurst_Park_Birds"
	_park_birds_mmi.multimesh = _park_birds_mm
	_park_birds_mmi.position = _birds_anchor
	_park_birds_mmi.custom_aabb = AABB(Vector3(-82.0, -24.0, -68.0), Vector3(164.0, 56.0, 136.0))
	_park_birds_mmi.layers = VFX_LAYER
	_park_birds_mmi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_park_birds_mmi.visibility_range_end = PARK_ATMO_CULL_M
	_park_birds_mmi.visibility_range_end_margin = 16.0
	_park_birds_mmi.visible = false
	add_child(_park_birds_mmi)
	park_bird_count = _park_birds.size()
	layer_counts["park_birds"] = park_bird_count


func _animate_park_birds(delta: float, cam_pos: Vector3) -> void:
	if _park_birds_mmi == null or not _park_birds_mmi.visible:
		return
	if cam_pos.distance_squared_to(_birds_anchor) > (PARK_ATMO_CULL_M * PARK_ATMO_CULL_M):
		return
	_bird_clock += delta
	var w_xz := Vector2(_live_wind_vec.x, _live_wind_vec.z)
	var w_mps := w_xz.length()
	var w_dir := w_xz / w_mps if w_mps > 0.05 else Vector2(0.6, -0.8)
	var thermal_lift := clampf(_live_wind_vec.y * 1.4 + w_mps * 0.25, -1.5, 4.5)
	var gust_glide := clampf(w_mps / 9.0, 0.0, 1.0)
	for i in range(_park_birds.size()):
		var b: Dictionary = _park_birds[i]
		var t: float = float(b["t"])
		var rx: float = float(b["rx"])
		var rz: float = float(b["rz"])
		var ph: float = float(b["phase"])
		var is_fig8: bool = bool(b["figure8"])
		var pos: Vector3
		var vel: Vector3
		var acc: Vector3
		if is_fig8:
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
		# Couple groundspeed & crabbing to live Portland wind: hover slower into headwind, sweep downwind
		var wind_align := Vector2(ground_dir.x, ground_dir.z).dot(w_dir)
		var eff_speed := clampf(float(b["speed"]) + wind_align * minf(w_mps * 0.45, 3.2), 4.2, 13.5)
		b["t"] = fposmod(t + delta * eff_speed / vel_len, TAU)

		# Crab nose slightly into crosswind while banking smoothly along turn curvature
		var crab_dir := (ground_dir - Vector3(_live_wind_vec.x, 0.0, _live_wind_vec.z) * 0.065).normalized()
		if crab_dir.length_squared() < 0.01:
			crab_dir = ground_dir
		var world_acc := turn * acc
		var curvature := world_acc.dot(Vector3.UP.cross(ground_dir)) / (vel_len * vel_len)
		var bank := clampf(atan(eff_speed * eff_speed * curvature / 9.81), -0.62, 0.62)
		var size: float = float(b["size"])
		var orient := Basis.looking_at(crab_dir, Vector3.UP) * Basis(Vector3.BACK, bank) * Basis.from_scale(Vector3.ONE * size)
		var wind_sway := Vector3(w_dir.x, 0.0, w_dir.y) * sin(_bird_clock * 0.35 + ph) * clampf(w_mps * 0.45, 0.5, 4.0)
		var bob := (1.4 + thermal_lift * 0.35) * sin(_bird_clock * 0.24 + ph) + thermal_lift * 0.45
		var loc_pos := (b["offset"] as Vector3) + turn * pos + wind_sway + Vector3.UP * bob
		_park_birds_mm.set_instance_transform(i, Transform3D(orient, loc_pos))

		# Hawks glide more on wind thermals; headwinds prompt brief wingbeat bursts
		var species: float = float(b["species"])
		var flap_bias := clampf(0.42 - wind_align * 0.18 - gust_glide * 0.22 - species * 0.16, 0.08, 0.65)
		var burst := smoothstep(1.0 - flap_bias, 0.96, sin(_bird_clock * 0.42 + ph * 2.1))
		var wing := lerpf(0.16, 0.26, gust_glide) + 0.04 * sin(_bird_clock * 1.6 + ph) + burst * 0.44 * sin(_bird_clock * (11.5 if species > 0.5 else 14.5) + ph)
		_park_birds_mm.set_instance_custom_data(i, Color(wing, species, 0.0, 0.0))


# ---------------------------------------------------------------------------------------
# 4. PARTICLE HELPERS
# ---------------------------------------------------------------------------------------
func _make_puff_texture() -> GradientTexture2D:
	var g := Gradient.new()
	g.offsets = PackedFloat32Array([0.0, 0.35, 0.7, 1.0])
	g.colors = PackedColorArray([Color(1, 1, 1, 1), Color(1, 1, 1, 0.62), Color(1, 1, 1, 0.16), Color(1, 1, 1, 0)])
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


func _growth_curve(from: float, to: float) -> CurveTexture:
	var c := Curve.new()
	c.max_value = maxf(maxf(from, to), 1.0)
	c.add_point(Vector2(0.0, from))
	c.add_point(Vector2(1.0, to))
	var t := CurveTexture.new()
	t.curve = c
	return t


## Soft unshaded billboard. near0..near1 fades it out right in front of the lens (0, 0 disables that).
func _puff_material(col: Color, soften: float, near0: float, near1: float) -> StandardMaterial3D:
	var m := StandardMaterial3D.new()
	m.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	m.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	m.albedo_color = col
	m.albedo_texture = _puff_tex
	m.vertex_color_use_as_albedo = true
	m.billboard_mode = BaseMaterial3D.BILLBOARD_PARTICLES
	m.billboard_keep_scale = true
	m.particles_anim_h_frames = 1
	m.particles_anim_v_frames = 1
	m.particles_anim_loop = false
	if soften > 0.0:
		m.proximity_fade_enabled = true
		m.proximity_fade_distance = soften
	if near1 > near0:
		m.distance_fade_mode = BaseMaterial3D.DISTANCE_FADE_PIXEL_ALPHA
		m.distance_fade_min_distance = near0
		m.distance_fade_max_distance = near1
	return m


func _quad(size: Vector2, mat: Material) -> QuadMesh:
	var q := QuadMesh.new()
	q.size = size
	q.material = mat
	return q


func _emitter(nm: String, amount: int, life: float, pm: Material, mesh: Mesh, box: AABB) -> GPUParticles3D:
	var p := GPUParticles3D.new()
	p.name = nm
	p.layers = VFX_LAYER
	p.amount = amount
	p.lifetime = life
	p.process_material = pm
	p.draw_pass_1 = mesh
	p.visibility_aabb = box
	p.local_coords = false
	p.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	p.emitting = false
	return p


func _set_emitting(p: GPUParticles3D, on: bool) -> void:
	# Assigning emitting every tick would restart the system
	if p != null and p.emitting != on:
		p.emitting = on


func _points_image(pts: PackedVector3Array) -> Image:
	var img := Image.create_empty(pts.size(), 1, false, Image.FORMAT_RGBF)
	for i in range(pts.size()):
		img.set_pixel(i, 0, Color(pts[i].x, pts[i].y, pts[i].z))
	return img


func _set_emission_points(pm: ParticleProcessMaterial, tex: Texture2D, count: int) -> void:
	pm.emission_shape = ParticleProcessMaterial.EMISSION_SHAPE_POINTS
	pm.emission_point_texture = tex
	pm.emission_point_count = count


# ---------------------------------------------------------------------------------------
# 4A. RAIN MIST & GROUND SPLASHES
# ---------------------------------------------------------------------------------------
func _build_rain_layer() -> void:
	_rain_mist_pm = ParticleProcessMaterial.new()
	_rain_mist_pm.emission_shape = ParticleProcessMaterial.EMISSION_SHAPE_BOX
	_rain_mist_pm.emission_box_extents = Vector3(24.0, 1.3, 24.0)
	_rain_mist_pm.spread = 35.0
	_rain_mist_pm.initial_velocity_min = 0.5
	_rain_mist_pm.initial_velocity_max = 1.4
	_rain_mist_pm.gravity = Vector3(0.0, -0.04, 0.0)
	_rain_mist_pm.turbulence_enabled = true
	_rain_mist_pm.turbulence_noise_strength = 0.6
	_rain_mist_pm.turbulence_noise_scale = 3.5
	_rain_mist_pm.turbulence_influence_min = 0.04
	_rain_mist_pm.turbulence_influence_max = 0.12
	_rain_mist_pm.scale_min = 0.7
	_rain_mist_pm.scale_max = 1.6
	_rain_mist_pm.angle_min = -180.0
	_rain_mist_pm.angle_max = 180.0
	_rain_mist_pm.angular_velocity_min = -9.0
	_rain_mist_pm.angular_velocity_max = 9.0
	_rain_mist_pm.color_ramp = _fade_ramp(0.30, 0.60)
	_rain_mist_mat = _puff_material(Color(0.7, 0.75, 0.8, 0.075), 1.0, 2.0, 7.0)
	_rain_mist = _emitter("Rain_Mist", 72, 4.5, _rain_mist_pm, _quad(Vector2(5.5, 3.0), _rain_mist_mat),
		AABB(Vector3(-36, -8, -36), Vector3(72, 18, 72)))
	add_child(_rain_mist)

	var pts := PackedVector3Array()
	pts.resize(SPLASH_POINTS)
	_splash_img = _points_image(pts)
	_splash_tex = ImageTexture.create_from_image(_splash_img)
	var pm := ParticleProcessMaterial.new()
	_set_emission_points(pm, _splash_tex, SPLASH_POINTS)
	pm.direction = Vector3.UP
	pm.spread = 38.0
	pm.initial_velocity_min = 0.35
	pm.initial_velocity_max = 0.95
	pm.gravity = Vector3(0.0, -5.5, 0.0)
	pm.scale_min = 0.5
	pm.scale_max = 1.35
	pm.scale_curve = _growth_curve(0.35, 1.0)
	pm.color_ramp = _fade_ramp(0.10, 0.35)
	_splash_mat = _puff_material(Color(0.8, 0.86, 0.92, 0.42), 0.0, 0.4, 1.4)
	_splash = _emitter("Rain_Ground_Splash", 1100, 0.26, pm, _quad(Vector2(0.13, 0.085), _splash_mat),
		AABB(Vector3(-17, -14, -17), Vector3(34, 28, 34)))
	add_child(_splash)


func _scatter_splashes(cam_pos: Vector3) -> void:
	## Re-seats the splash points on the real ground around the camera, so they follow hills as well as flat road.
	_splash_anchor = cam_pos
	var base := Vector3(cam_pos.x, world_data.sample_height(cam_pos.x, cam_pos.z), cam_pos.z)
	var near_pond := not _pond_poly.is_empty() and cam_pos.distance_to(pond_center) < pond_rx + SPLASH_RADIUS + 20.0
	for i in range(SPLASH_POINTS):
		var gx := base.x
		var gz := base.z
		for _try in range(4):
			var a := _rng.randf() * TAU
			var r := SPLASH_RADIUS * sqrt(_rng.randf())
			gx = base.x + cos(a) * r
			gz = base.z + sin(a) * r
			if not STATION_FOOTPRINT.has_point(Vector2(gx, gz)):
				break
		var y := world_data.sample_height(gx, gz) + 0.03 - base.y
		# Deep indoors, or over the pond (its shader draws the rings): park the point out of sight
		if STATION_FOOTPRINT.has_point(Vector2(gx, gz)) or (near_pond and Geometry2D.is_point_in_polygon(Vector2(gx, gz), _pond_poly)):
			y = -12.0
		_splash_img.set_pixel(i, 0, Color(gx - base.x, y, gz - base.z))
	_splash_tex.update(_splash_img)
	_splash.position = base


# ---------------------------------------------------------------------------------------
# 4B. ENGINE 9 WET-TYRE SPRAY & DIESEL EXHAUST
# ---------------------------------------------------------------------------------------
func _build_engine_fx() -> void:
	if engine9 == null:
		return
	_spray_pm = ParticleProcessMaterial.new()
	_spray_pm.emission_shape = ParticleProcessMaterial.EMISSION_SHAPE_BOX
	_spray_pm.emission_box_extents = Vector3(0.26, 0.06, 0.12)
	_spray_pm.direction = Vector3(0.0, 0.42, 1.0)
	_spray_pm.spread = 17.0
	_spray_pm.initial_velocity_min = 1.4
	_spray_pm.initial_velocity_max = 3.6
	_spray_pm.gravity = Vector3(0.0, -2.6, 0.0)
	_spray_pm.damping_min = 0.6
	_spray_pm.damping_max = 1.6
	_spray_pm.scale_min = 0.55
	_spray_pm.scale_max = 1.25
	_spray_pm.scale_curve = _growth_curve(0.35, 1.7)
	_spray_pm.angle_min = -180.0
	_spray_pm.angle_max = 180.0
	_spray_pm.color_ramp = _fade_ramp(0.08, 0.28)
	_spray_mat = _puff_material(Color(0.75, 0.8, 0.85, 0.30), 0.12, 0.6, 2.2)
	for side: float in [-1.0, 1.0]:
		# Rear dual-tyre contact patch of the scaled Pierce body (axle z = +2.5, tread edge z = +3.0)
		var p := _emitter("E9_Tyre_Spray_%s" % ("L" if side < 0.0 else "R"), 110, 0.85, _spray_pm,
			_quad(Vector2(0.72, 0.72), _spray_mat), AABB(Vector3(-5, -2, -24), Vector3(10, 7, 48)))
		p.position = Vector3(side * 0.98, 0.24, 3.0)
		engine9.add_child(p)
		_spray.append(p)

	var pm := ParticleProcessMaterial.new()
	pm.emission_shape = ParticleProcessMaterial.EMISSION_SHAPE_SPHERE
	pm.emission_sphere_radius = 0.05
	pm.direction = Vector3(1.0, 0.45, 0.25)                 # side-exit pipe behind the officer door
	pm.spread = 14.0
	pm.initial_velocity_min = 0.45
	pm.initial_velocity_max = 0.95
	pm.gravity = Vector3(0.0, 0.55, 0.0)                    # hot gas rises
	pm.damping_min = 0.25
	pm.damping_max = 0.5
	pm.scale_min = 0.6
	pm.scale_max = 1.1
	pm.scale_curve = _growth_curve(0.35, 2.4)
	pm.angle_min = -180.0
	pm.angle_max = 180.0
	pm.color_ramp = _fade_ramp(0.10, 0.30)
	_exhaust_mat = _puff_material(Color(0.5, 0.5, 0.52, 0.10), 0.3, 0.5, 1.8)
	_exhaust = _emitter("E9_Diesel_Exhaust", 40, 2.0, pm, _quad(Vector2(0.38, 0.38), _exhaust_mat),
		AABB(Vector3(-8, -2, -30), Vector3(16, 10, 60)))
	_exhaust.position = Vector3(1.24, 0.52, 1.1)
	engine9.add_child(_exhaust)


func _update_engine_fx() -> void:
	if engine9 == null or _exhaust == null:
		return
	var v := engine9.speed_mps
	var speed := absf(v)
	var wet := _is_raining() or weather_ctrl.road_wetness > 0.45
	var spraying := wet and speed > 4.0
	for p in _spray:
		_set_emitting(p, spraying)
	if spraying:
		var k := clampf((speed - 4.0) / 18.0, 0.0, 1.0)
		_spray_pm.direction = Vector3(0.0, 0.42, signf(v))
		_spray_pm.initial_velocity_max = lerpf(2.4, 6.5, k)
		for p in _spray:
			p.amount_ratio = lerpf(0.30, 1.0, k)
	# Crew leaves the engine idling with the lightbar on, so it only stops smoking once shut down
	var running := engine9.is_driven or engine9.strobes_on or speed > 0.2
	_set_emitting(_exhaust, running)
	if running:
		_exhaust.amount_ratio = lerpf(0.45, 1.0, clampf(absf(engine9.last_throttle), 0.0, 1.0))


# ---------------------------------------------------------------------------------------
# 4C. DRIFTING LEAVES & BLOSSOM PETALS
# ---------------------------------------------------------------------------------------
const DRIFT_SHADER := """
shader_type particles;
uniform vec3 box = vec3(18.0, 4.0, 18.0);
uniform vec3 wind = vec3(0.4, 0.0, 0.2);
uniform float fall_speed = 0.45;
uniform float flutter = 0.45;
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
	// x tumble angle, y normalised age, z tumble rate, w size
	CUSTOM = vec4(rnd(s + 3u) * 6.2831853, 0.0, mix(0.7, 2.1, rnd(s + 4u)), mix(size_range.x, size_range.y, rnd(s + 5u)));
	COLOR = vec4(mix(col_a, col_b, rnd(s + 6u)), 1.0);
	VELOCITY = wind;
}

void process() {
	CUSTOM.x = mod(CUSTOM.x + CUSTOM.z * DELTA, 6.2831853);
	CUSTOM.y = min(CUSTOM.y + DELTA / max(LIFETIME, 0.01), 1.0);
	float a = CUSTOM.x;
	VELOCITY = wind + vec3(cos(a) * flutter, -fall_speed * (1.0 + 0.35 * sin(a * 2.0)), sin(a) * flutter);
	// Lift and settle by scale: cut-out geometry cannot fade by alpha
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


func _build_drift_layer() -> void:
	var sh := Shader.new()
	sh.code = DRIFT_SHADER
	# Bigleaf-maple silhouette (half outline, mirrored), cupped petal & Douglas-fir needle fascicle; metres
	var half := PackedVector2Array([
		Vector2(0.0, 0.078), Vector2(0.009, 0.056), Vector2(0.021, 0.054), Vector2(0.013, 0.021),
		Vector2(0.040, 0.044), Vector2(0.062, 0.040), Vector2(0.050, 0.020), Vector2(0.030, 0.004),
		Vector2(0.046, -0.020), Vector2(0.020, -0.024), Vector2(0.003, -0.030), Vector2(0.002, -0.075)])
	var petal := PackedVector2Array([
		Vector2(0.0, 0.020), Vector2(0.009, 0.022), Vector2(0.015, 0.012), Vector2(0.014, 0.0), Vector2(0.006, -0.016)])
	_leaves = _drift_emitter("Drifting_Maple_Leaves", 120, 11.0, sh, _fan_mesh(half, 0.010), Color(0.93, 0.66, 0.13),
		Color(0.72, 0.27, 0.06), 0.50, 0.55)
	_petals = _drift_emitter("Drifting_Blossom_Petals", 170, 12.0, sh, _fan_mesh(petal, -0.005), Color(0.98, 0.66, 0.78),
		Color(1.0, 0.95, 0.95), 0.30, 0.38)
	_fir_needles = _drift_emitter("Drifting_DouglasFir_Needles", 110, 10.0, sh, _needle_mesh(), Color(0.25, 0.39, 0.16),
		Color(0.49, 0.34, 0.15), 0.72, 0.62)
	layer_counts["fir_needles"] = 110


func _drift_emitter(nm: String, amount: int, life: float, sh: Shader, mesh: ArrayMesh, a: Color, b: Color,
		fall: float, flutter: float) -> GPUParticles3D:
	var pm := ShaderMaterial.new()
	pm.shader = sh
	pm.set_shader_parameter("col_a", a)
	pm.set_shader_parameter("col_b", b)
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
	mat.backlight = Color(0.35, 0.28, 0.2)
	mesh.surface_set_material(0, mat)
	var p := _emitter(nm, amount, life, pm, mesh, AABB(Vector3(-40, -14, -40), Vector3(80, 28, 80)))
	p.visibility_range_end = PARK_ATMO_CULL_M
	p.visibility_range_end_margin = 14.0
	p.preprocess = life * 0.6
	add_child(p)
	return p


func _needle_mesh() -> ArrayMesh:
	# Slender 3-needle Douglas-fir fascicle (6 triangles, ~0.052 m) that twirls crisply in park gusts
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


func _fan_mesh(half: PackedVector2Array, lift: float) -> ArrayMesh:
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


# ---------------------------------------------------------------------------------------
# 5. WEATHER-DRIVEN UPDATE (4 Hz)
# ---------------------------------------------------------------------------------------
func _is_raining() -> bool:
	return weather_ctrl.rain_intensity > 0.1 or weather_ctrl.weather == WeatherLightingController.Weather.RAIN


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


func _wind_xz() -> Vector2:
	var hz := Vector2(_live_wind_vec.x, _live_wind_vec.z)
	if hz.length_squared() > 0.0001:
		return hz.normalized()
	if weather_ctrl != null:
		var a := deg_to_rad(weather_ctrl.wind_dir_deg + 180.0)
		return Vector2(sin(a), -cos(a))
	return Vector2(0.6, -0.8)


func _tint(mat: StandardMaterial3D, ambience: Color, brightness: float, alpha: float) -> void:
	if mat != null:
		mat.albedo_color = Color(ambience.r * brightness, ambience.g * brightness, ambience.b * brightness, alpha)


func _slow_update(cam_pos: Vector3) -> void:
	if weather_ctrl == null:
		return
	var night := weather_ctrl.night_factor
	var raining := _is_raining()
	var rain := clampf(weather_ctrl.rain_intensity, 0.0, 1.0)
	if raining:
		rain = maxf(rain, 0.2)
	_live_wind_vec = _sample_live_wind()
	var wind := _wind_xz()
	var wind_mps := Vector2(_live_wind_vec.x, _live_wind_vec.z).length()
	var gust_norm := clampf(wind_mps / 10.5, 0.0, 1.0)

	# Unshaded puffs must follow the scene's own light level or they glow after dark
	var fog := weather_ctrl.env.fog_light_color if weather_ctrl.env != null else Color(0.66, 0.79, 0.94)
	var amb := fog.lerp(Color(0.86, 0.89, 0.92), 0.45 * (1.0 - night))
	var glow := lerpf(0.95, 0.75, night)

	var park_dist := _distance_to_park(cam_pos)
	var pond_center_dist := cam_pos.distance_to(pond_center) if pond_center != Vector3.ZERO else 9999.0
	var in_park_140 := park_dist <= PARK_ATMO_CULL_M
	var in_pond_140 := pond_center_dist <= PARK_ATMO_CULL_M

	# Pond ripples coupled to live wind vector (only updated when near Laurelhurst Park)
	if water_material != null and park_dist <= CULL_M + 60.0:
		water_material.set_shader_parameter("rain_intensity", rain if raining else 0.0)
		water_material.set_shader_parameter("wind_dir", wind)
		water_material.set_shader_parameter("wind_strength", clampf(wind_mps / 8.5, 0.0, 1.0))
		water_material.set_shader_parameter("wave_height", clampf(lerpf(0.24, 0.56, gust_norm) + (rain * 0.10 if raining else 0.0), 0.18, 0.68))
		water_material.set_shader_parameter("sky_reflection_tint", fog.lerp(Color(0.42, 0.55, 0.66), 0.4 * (1.0 - night)))
		_refresh_probe(cam_pos)
	if park_dist <= CULL_M:
		_update_lamps(cam_pos)
	else:
		for l in _lamp_lights:
			if l.visible:
				l.visible = false

	# Wind-coupled Firwood Lake mist ribbons strictly culled <= 140 m (0 ms away from park!)
	if _pond_mist != null:
		pond_mist_active = in_pond_140
		_set_emitting(_pond_mist, pond_mist_active)
		if pond_mist_active:
			var t := weather_ctrl.time_of_day
			var dawn := clampf(1.0 - absf(t - 6.8) / 2.4, 0.0, 1.0)
			var thick := clampf(maxf(maxf(dawn, night * 0.65), maxf(rain * 0.7, weather_ctrl.cloud_cover * 0.45)), 0.18, 1.0)
			_pond_mist.amount_ratio = lerpf(0.45, 1.0, thick)
			if _pond_mist_pm != null:
				_pond_mist_pm.direction = Vector3(wind.x, 0.02, wind.y).normalized()
				_pond_mist_pm.initial_velocity_min = clampf(0.05 + wind_mps * 0.018, 0.05, 0.22)
				_pond_mist_pm.initial_velocity_max = clampf(0.12 + wind_mps * 0.042, 0.12, 0.42)
				_pond_mist_pm.turbulence_noise_strength = lerpf(0.16, 0.42, gust_norm)
			_tint(_pond_mist_mat, amb, glow, 0.062 * thick)

	if _water_mist != null:
		var t_wm := weather_ctrl.time_of_day
		var morning_f := clampf(1.0 - absf(t_wm - 6.6) / 3.0, 0.0, 1.0)
		var dusk_f := clampf(1.0 - absf(t_wm - 19.4) / 2.4, 0.0, 1.0)
		var rain_mist_f := rain if raining else 0.0
		var wm_strength := clampf(maxf(maxf(morning_f, dusk_f), rain_mist_f * 0.90), 0.0, 1.0)
		water_mist_active = in_pond_140 and wm_strength > 0.08
		_set_emitting(_water_mist, water_mist_active)
		if water_mist_active:
			_water_mist.amount_ratio = lerpf(0.42, 1.0, wm_strength)
			if _water_mist_pm != null:
				_water_mist_pm.direction = Vector3(wind.x, 0.01, wind.y).normalized()
				_water_mist_pm.initial_velocity_min = clampf(0.04 + wind_mps * 0.015, 0.04, 0.18)
				_water_mist_pm.initial_velocity_max = clampf(0.09 + wind_mps * 0.038, 0.09, 0.34)
				_water_mist_pm.turbulence_noise_strength = lerpf(0.18, 0.44, gust_norm)
			var warm_twilight := Color(0.96, 0.86, 0.78)
			var mist_col := amb.lerp(warm_twilight, clampf(maxf(morning_f, dusk_f) * 0.42, 0.0, 0.45))
			_tint(_water_mist_mat, mist_col, glow, lerpf(0.032, 0.062, wm_strength))

	# Soaring park birds strictly distance-culled <= 140 m
	if _park_birds_mmi != null:
		var birds_vis := (
			cam_pos.distance_to(_birds_anchor) <= PARK_ATMO_CULL_M
			and night < 0.62
			and rain < 0.55
			and weather_ctrl.weather != WeatherLightingController.Weather.HEAVY_FOG
		)
		_birds_in_range = birds_vis
		_park_birds_mmi.visible = birds_vis

	# Rain mist & splashes around the camera
	_set_emitting(_rain_mist, raining)
	_set_emitting(_splash, raining)
	if raining:
		var ground := world_data.sample_height(cam_pos.x, cam_pos.z)
		_rain_mist.position = Vector3(cam_pos.x, ground + 1.1, cam_pos.z)
		_rain_mist.amount_ratio = lerpf(0.4, 1.0, rain)
		_rain_mist_pm.direction = Vector3(wind.x, 0.06, wind.y)
		_rain_mist_pm.initial_velocity_max = 0.8 + wind_mps * 0.35
		_tint(_rain_mist_mat, amb, glow, lerpf(0.045, 0.10, rain))
		_splash.amount_ratio = lerpf(0.25, 1.0, rain)
		_tint(_splash_mat, amb, glow * 1.05, 0.42)
		if Vector2(cam_pos.x - _splash_anchor.x, cam_pos.z - _splash_anchor.z).length() > 4.0:
			_scatter_splashes(cam_pos)
	_tint(_spray_mat, amb, glow * 1.05, 0.30)
	_tint(_exhaust_mat, amb, glow * 0.62, lerpf(0.10, 0.15, clampf(rain + weather_ctrl.cloud_cover * 0.4, 0.0, 1.0)))

	# Wind-coupled falling Bigleaf Maple leaves, cherry blossoms & Douglas-fir needles (strictly <= 140 m!)
	var here := Vector2(cam_pos.x, cam_pos.z)
	var in_st9_140 := here.length() <= PARK_ATMO_CULL_M
	var drifting := (in_park_140 or in_st9_140) and not raining and night < 0.75 and weather_ctrl.weather != WeatherLightingController.Weather.HEAVY_FOG
	fir_needles_active = in_park_140 and rain < 0.45 and night < 0.80 and weather_ctrl.weather != WeatherLightingController.Weather.HEAVY_FOG
	var lead := wind * minf(wind_mps, 6.0) * 1.45               # spawn upwind so drift crosses the view
	for p: GPUParticles3D in [_leaves, _petals]:
		_set_emitting(p, drifting)
		if drifting:
			p.position = cam_pos + Vector3(-lead.x, 2.2, -lead.y)
			p.amount_ratio = clampf(0.45 + gust_norm * 0.55, 0.40, 1.0)
	if _fir_needles != null:
		_set_emitting(_fir_needles, fir_needles_active)
		if fir_needles_active:
			_fir_needles.position = cam_pos + Vector3(-lead.x, 3.2, -lead.y)
			_fir_needles.amount_ratio = clampf(0.38 + gust_norm * 0.62, 0.35, 1.0)
	if drifting or fir_needles_active:
		var drift_xz := wind * clampf(0.28 + wind_mps * 0.28, 0.28, 3.2)
		var drift_y := clampf(_live_wind_vec.y * 0.26, -0.35, 0.55)
		for i in range(_drift_mats.size()):
			var m := _drift_mats[i]
			m.set_shader_parameter("wind", Vector3(drift_xz.x, drift_y, drift_xz.y))
			if i < _drift_base_flutters.size():
				m.set_shader_parameter("flutter", _drift_base_flutters[i] * lerpf(0.90, 1.65, gust_norm))


func _refresh_probe(cam_pos: Vector3) -> void:
	## An UPDATE_ONCE probe re-captures when it moves, so nudge it by a hair whenever the light really changes.
	if _probe == null or cam_pos.distance_to(pond_center) > 320.0:
		return
	var key := Vector3(weather_ctrl.time_of_day, weather_ctrl.cloud_cover, weather_ctrl.night_factor)
	if absf(key.x - _probe_key.x) < 0.4 and absf(key.y - _probe_key.y) < 0.15 and absf(key.z - _probe_key.z) < 0.12:
		return
	_probe_key = key
	_probe.position.y = pond_center.y + (0.01 if _probe.position.y <= pond_center.y else 0.0)
