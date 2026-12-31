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
var _pond_mist_mat: StandardMaterial3D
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
var _drift_mats: Array[ShaderMaterial] = []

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
		_build_lamp_pool()
		_build_pond_mist(data)
		_hide_placeholder_pond.call_deferred()

	_build_rain_layer()
	_build_engine_fx()
	_build_drift_layer()
	_slow_update(_camera_position())
	print("  LaurelhurstCinematicVFX: ", layer_counts)


func _process(delta: float) -> void:
	if not _is_setup:
		return
	var cam_pos := _camera_position()
	_animate_ducks(delta, cam_pos)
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
	_duck_t += delta
	if cam_pos.distance_squared_to(pond_center) < (CULL_M + 60.0) * (CULL_M + 60.0):
		_pose_ducks()


func _pose_ducks() -> void:
	for i in range(_duck_rows.size()):
		var r: Array = _duck_rows[i]
		var a := float(r[6])
		var w := float(r[7])
		var t := fposmod(_duck_t / maxf(float(r[8]), 1.0) + float(r[9]) / TAU, 1.0) * TAU
		var frame := Basis(Vector3.UP, float(r[3]))
		var p := frame * Vector3(a * sin(t), 0.0, w * sin(2.0 * t))
		var d := frame * Vector3(a * cos(t), 0.0, 2.0 * w * cos(2.0 * t))
		var bob := sin(_duck_t * 1.7 + float(i) * 2.1)
		var pos := Vector3(float(r[0]) + p.x, float(r[1]) - DUCK_DRAFT + bob * 0.006, float(r[2]) + p.z)
		# The mesh faces -Z
		var b := Basis(Vector3.UP, atan2(-d.x, -d.z)) * Basis(Vector3.RIGHT, bob * 0.018)
		var s := float(r[4])
		_duck_mm.set_instance_transform(i, Transform3D(b.scaled(Vector3(s, s, s)), pos))


func _hide_placeholder_pond() -> void:
	## landmarks_v4.glb carries an older elliptical pond disc ~0.3 m above the true water level. It shares a mesh
	## with Coe Circle, so only that one surface is blanked, on the instance and at runtime.
	if not is_inside_tree():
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
		for s in range(mi.mesh.get_surface_count()):
			var mat := mi.mesh.surface_get_material(s)
			if mat != null and mat.resource_name.begins_with("Laurelhurst_Pond_Water"):
				mi.set_surface_override_material(s, blank)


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
	# Emit only from points over open water, never over the banks
	var src: Array = (data.get("pond_mesh", {}) as Dictionary).get("verts", [])
	var pts := PackedVector3Array()
	for v: Array in src:
		if float(v[2]) > 2.5:
			pts.append(Vector3(float(v[0]) - pond_center.x, _rng.randf_range(0.25, 0.8), float(v[1]) - pond_center.z))
	if pts.is_empty():
		return
	var pm := ParticleProcessMaterial.new()
	_set_emission_points(pm, ImageTexture.create_from_image(_points_image(pts)), pts.size())
	pm.direction = Vector3(1.0, 0.05, 0.3)
	pm.spread = 180.0
	pm.flatness = 0.9
	pm.initial_velocity_min = 0.04
	pm.initial_velocity_max = 0.16
	pm.gravity = Vector3.ZERO
	pm.scale_min = 0.75
	pm.scale_max = 1.5
	pm.angle_min = -180.0
	pm.angle_max = 180.0
	pm.color_ramp = _fade_ramp(0.30, 0.65)
	_pond_mist_mat = _puff_material(Color(0.8, 0.86, 0.9, 0.10), 1.6, 3.0, 9.0)
	_pond_mist = _emitter("Pond_Mist", 90, 16.0, pm, _quad(Vector2(9.0, 3.2), _pond_mist_mat),
		AABB(Vector3(-pond_rx - 8.0, -3.0, -pond_rz - 8.0), Vector3(pond_rx * 2.0 + 16.0, 8.0, pond_rz * 2.0 + 16.0)))
	_pond_mist.position = pond_center
	_pond_mist.preprocess = 12.0
	_pond_mist.visibility_range_end = CULL_M
	add_child(_pond_mist)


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
	# Bigleaf-maple silhouette (half outline, mirrored) and a cupped petal; metres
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


func _drift_emitter(nm: String, amount: int, life: float, sh: Shader, mesh: ArrayMesh, a: Color, b: Color,
		fall: float, flutter: float) -> GPUParticles3D:
	var pm := ShaderMaterial.new()
	pm.shader = sh
	pm.set_shader_parameter("col_a", a)
	pm.set_shader_parameter("col_b", b)
	pm.set_shader_parameter("fall_speed", fall)
	pm.set_shader_parameter("flutter", flutter)
	_drift_mats.append(pm)
	var mat := StandardMaterial3D.new()
	mat.vertex_color_use_as_albedo = true
	mat.vertex_color_is_srgb = false
	mat.cull_mode = BaseMaterial3D.CULL_DISABLED
	mat.roughness = 0.75
	mat.backlight_enabled = true
	mat.backlight = Color(0.35, 0.28, 0.2)
	mesh.surface_set_material(0, mat)
	var p := _emitter(nm, amount, life, pm, mesh, AABB(Vector3(-40, -14, -40), Vector3(80, 28, 80)))
	p.preprocess = life * 0.6
	add_child(p)
	return p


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


func _wind_xz() -> Vector2:
	# wind_dir_deg is where the wind blows FROM; +X = East, -Z = North
	var a := deg_to_rad(weather_ctrl.wind_dir_deg + 180.0)
	return Vector2(sin(a), -cos(a))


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
	var wind := _wind_xz()
	var wind_mps := weather_ctrl.wind_speed_mph * 0.44704

	# Unshaded puffs must follow the scene's own light level or they glow after dark
	var fog := weather_ctrl.env.fog_light_color if weather_ctrl.env != null else Color(0.66, 0.79, 0.94)
	var amb := fog.lerp(Color(0.86, 0.89, 0.92), 0.45 * (1.0 - night))
	var glow := lerpf(0.95, 0.75, night)

	# Pond
	if water_material != null:
		water_material.set_shader_parameter("rain_intensity", rain if raining else 0.0)
		water_material.set_shader_parameter("wind_dir", wind)
		water_material.set_shader_parameter("wind_strength", clampf(wind_mps / 9.0, 0.0, 1.0))
		water_material.set_shader_parameter("sky_reflection_tint", fog.lerp(Color(0.42, 0.55, 0.66), 0.4 * (1.0 - night)))
		_refresh_probe(cam_pos)
	_update_lamps(cam_pos)
	if _pond_mist != null:
		var near_pond := cam_pos.distance_to(pond_center) < CULL_M + 80.0
		_set_emitting(_pond_mist, near_pond)
		if near_pond:
			var t := weather_ctrl.time_of_day
			var dawn := clampf(1.0 - absf(t - 6.8) / 2.4, 0.0, 1.0)
			var thick := clampf(maxf(maxf(dawn, night * 0.65), maxf(rain * 0.7, weather_ctrl.cloud_cover * 0.45)), 0.18, 1.0)
			_pond_mist.amount_ratio = lerpf(0.45, 1.0, thick)
			_tint(_pond_mist_mat, amb, glow, 0.15 * thick)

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

	# Leaves & petals: dry daylight or sunset, around Station 9 and the park
	var here := Vector2(cam_pos.x, cam_pos.z)
	var in_zone := here.length() < 170.0 or (_park_rect.has_area() and _park_rect.grow(60.0).has_point(here))
	var drifting := in_zone and not raining and night < 0.75 and weather_ctrl.weather != WeatherLightingController.Weather.HEAVY_FOG
	for p: GPUParticles3D in [_leaves, _petals]:
		_set_emitting(p, drifting)
		if drifting:
			var lead := wind * minf(wind_mps, 5.0) * 1.5       # spawn upwind so the drift crosses the view
			p.position = cam_pos + Vector3(-lead.x, 2.2, -lead.y)
	var drift := wind * clampf(0.25 + wind_mps * 0.22, 0.25, 2.4)
	for m in _drift_mats:
		m.set_shader_parameter("wind", Vector3(drift.x, 0.0, drift.y))


func _refresh_probe(cam_pos: Vector3) -> void:
	## An UPDATE_ONCE probe re-captures when it moves, so nudge it by a hair whenever the light really changes.
	if _probe == null or cam_pos.distance_to(pond_center) > 320.0:
		return
	var key := Vector3(weather_ctrl.time_of_day, weather_ctrl.cloud_cover, weather_ctrl.night_factor)
	if absf(key.x - _probe_key.x) < 0.4 and absf(key.y - _probe_key.y) < 0.15 and absf(key.z - _probe_key.z) < 0.12:
		return
	_probe_key = key
	_probe.position.y = pond_center.y + (0.01 if _probe.position.y <= pond_center.y else 0.0)
