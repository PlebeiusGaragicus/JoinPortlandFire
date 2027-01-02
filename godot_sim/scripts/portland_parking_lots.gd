class_name PortlandParkingLots
extends Node3D
## Every real OpenStreetMap surface parking lot in FMA 09: draped asphalt, painted stalls, kerbs, LED poles, parked cars.
##
## Usage:  var lots := PortlandParkingLots.new(); add_child(lots); lots.setup(world_data, weather_ctrl)
##
## scripts/build_v15_parking_lots.py bakes the lots into 16 one-material chunks. Cars and poles are MultiMeshes that
## hold only what is near the camera, so their draw calls and their culling do not depend on how many the city has.
## Collision exists only around the player:
##   layer 1  the slab itself with its wheel stops and islands (the 22 m terrain collider is up to 0.4 m off it)
##   layer 3  parked cars, as in NightCityLifeController
##   layer 5  light poles
## Wheel stops stay off layer 5 on purpose: Engine 9 collides with that layer and would stop dead on a 14 cm kerb.
##
## V16 (Wave 8A): the fleet adds the sculpted Tesla Model Y, Cybertruck and Cybercab. The bake names each car's model
## (8th field of a car record); an older GLB without that field, or without a template, falls back to a random loaded
## model. As a runtime safety net no car or light pole is kept within HERO_PAD of any mounted V16 hero footprint
## (PortlandV16HeroLandmarks.HERO_SPECS shell_cut / shell_cuts), even for heroes added after the lots were baked.

const LOTS_GLB: String = "res://assets_v4/v15_parking_lots.glb"
const LOT_VIS_END: float = 340.0
const CAR_CULL: float = 140.0
const POLE_CULL: float = 240.0
const REFRESH_STEP: float = 10.0           # metres the camera moves before the pools are refilled
const BODY_RADIUS: float = 45.0
const BODY_FREE_RADIUS: float = 60.0
const WALK_RADIUS: float = 30.0
const POLE_KEY: int = 10000                # body keys: cars from 0, poles and walk meshes from these
const WALK_KEY: int = 20000
const LAYER_WALK: int = 1
const LAYER_VEHICLE: int = 4
const LAYER_PROP: int = 16
const HERO_PAD: float = 1.5                # wall buffer around a V16 hero footprint
const POLE_HEAD_REACH: float = 1.35        # the LED heads hang this far off the pole
const CAR_NODES: Array[String] = [
	"ParkedCar_Subaru",
	"ParkedCar_Prius",
	"ParkedCar_CRV",
	"ParkedCar_Rivian",
	"ParkedCar_F150",
	"ParkedCar_ModelY",
	"ParkedCar_Cybertruck",
	"ParkedCar_Cybercab",
]
# Collision box per template (width, height, length), same order as CAR_NODES
const CAR_BOX: Array[Vector3] = [
	Vector3(1.88, 1.68, 4.86),
	Vector3(1.76, 1.47, 4.57),
	Vector3(1.87, 1.68, 4.69),
	Vector3(2.02, 1.87, 5.10),
	Vector3(2.03, 1.96, 5.88),
	Vector3(1.92, 1.62, 4.75),     # Model Y
	Vector3(2.03, 1.79, 5.68),     # Cybertruck
	Vector3(1.88, 1.44, 4.35),     # Cybercab
]
# 16-color Pacific Northwest automotive palette (linear RGB for MultiMesh INSTANCE_CUSTOM)
const PAINTS: Array[Color] = [
	Color(0.83, 0.85, 0.87),     # Pearl White
	Color(0.51, 0.54, 0.59),     # Metallic Silver
	Color(0.095, 0.18, 0.32),    # Slate Blue
	Color(0.028, 0.135, 0.052),  # Forest Green
	Color(0.51, 0.014, 0.012),   # Crimson Red
	Color(0.012, 0.033, 0.148),  # Midnight Navy
	Color(0.055, 0.064, 0.078),  # Charcoal Graphite
	Color(0.018, 0.020, 0.025),  # Obsidian Black
	Color(0.16, 0.009, 0.016),   # Deep Burgundy
	Color(0.34, 0.21, 0.105),    # Warm Bronze / Sandstone
	Color(0.54, 0.085, 0.014),   # Burnt Copper
	Color(0.15, 0.23, 0.155),    # Sage Green
	Color(0.018, 0.108, 0.42),   # Ocean Blue
	Color(0.23, 0.24, 0.26),     # Pewter Metallic
	Color(0.69, 0.71, 0.75),     # Glacier Silver-White
	Color(0.42, 0.285, 0.095),   # Autumn Gold / Champagne
]
# Tesla factory colours, repeated by how often they turn up on SE Portland streets
const TESLA_Y_PAINTS: Array[Color] = [
	Color(0.80, 0.81, 0.80),     # Pearl White Multi-Coat
	Color(0.80, 0.81, 0.80),
	Color(0.80, 0.81, 0.80),
	Color(0.115, 0.122, 0.13),   # Midnight Silver Metallic
	Color(0.115, 0.122, 0.13),
	Color(0.062, 0.066, 0.072),  # Stealth Grey
	Color(0.062, 0.066, 0.072),
	Color(0.50, 0.010, 0.016),   # Ultra Red
	Color(0.010, 0.011, 0.013),  # Solid Black
	Color(0.016, 0.055, 0.19),   # Deep Blue Metallic
	Color(0.40, 0.41, 0.43),     # Quicksilver
]
# Raw brushed 30X stainless: the template marks it bare metal (UV2.x 0.75), so no clearcoat and only a faint tint
const CYBERTRUCK_FINISHES: Array[Color] = [
	Color(0.56, 0.57, 0.58),
	Color(0.54, 0.55, 0.565),
	Color(0.58, 0.585, 0.59),
]
const CYBERCAB_PAINTS: Array[Color] = [
	Color(0.53, 0.41, 0.23),     # Champagne Gold
	Color(0.50, 0.39, 0.22),
	Color(0.56, 0.44, 0.26),
]

const LOT_SHADER: String = "
shader_type spatial;
render_mode cull_back, diffuse_burley, specular_schlick_ggx;
uniform sampler2D atlas_albedo : source_color, filter_linear_mipmap_anisotropic, repeat_disable;
uniform sampler2D atlas_normal : hint_normal, filter_linear_mipmap_anisotropic, repeat_disable;
uniform sampler2D atlas_orm : hint_default_white, filter_linear_mipmap_anisotropic, repeat_disable;
uniform float wetness : hint_range(0.0, 1.0) = 0.16;
uniform float night : hint_range(0.0, 1.0) = 0.0;
uniform vec3 lamp_color : source_color = vec3(1.0, 0.90, 0.74);
varying vec3 world_pos;

float hash21(vec2 p) {
	p = fract(p * vec2(127.1, 311.7));
	p += dot(p, p + 34.23);
	return fract(p.x * p.y);
}

float vnoise(vec2 p) {
	vec2 i = floor(p);
	vec2 f = fract(p);
	f = f * f * (3.0 - 2.0 * f);
	return mix(mix(hash21(i), hash21(i + vec2(1.0, 0.0)), f.x), mix(hash21(i + vec2(0.0, 1.0)), hash21(i + vec2(1.0, 1.0)), f.x), f.y);
}

void vertex() {
	world_pos = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
}

void fragment() {
	// UV2: x = pole light baked per vertex, y = 0 asphalt .. 0.35 paint .. 0.7 concrete .. 1 bark
	vec2 p = world_pos.xz;
	float patches = vnoise(p * 0.045) * 0.6 + vnoise(p * 0.19 + 7.3) * 0.4;
	float ground = 1.0 - smoothstep(0.40, 0.65, UV2.y);
	float soak = 1.0 - smoothstep(0.75, 0.95, UV2.y);
	vec3 col = texture(atlas_albedo, UV).rgb * COLOR.rgb * mix(1.0, mix(0.80, 1.20, patches), ground);
	float puddle = smoothstep(0.50, 0.70, vnoise(p * 0.16 + 3.1) * 0.65 + vnoise(p * 0.47) * 0.35) * smoothstep(0.30, 0.85, wetness) * ground;
	float paint = smoothstep(0.1, 0.3, UV2.y) * ground;
	col *= mix(1.0, mix(0.58, 0.80, paint), clamp(wetness * 0.75 + puddle * 0.3, 0.0, 1.0));
	float dry = texture(atlas_orm, UV).g;
	float wet = mix(0.34, 0.05, puddle);
	ALBEDO = col;
	ROUGHNESS = mix(dry, wet, smoothstep(0.15, 0.85, wetness) * soak);
	SPECULAR = mix(0.35, 0.75, wetness * soak);
	NORMAL_MAP = mix(texture(atlas_normal, UV).rgb, vec3(0.5, 0.5, 1.0), puddle * 0.92);
	NORMAL_MAP_DEPTH = 0.8;
	EMISSION = col * lamp_color * (UV2.x * night * 1.5);
}
"

const PROP_SHADER: String = "
shader_type spatial;
render_mode cull_back, diffuse_burley, specular_schlick_ggx;
uniform float night : hint_range(0.0, 1.0) = 0.0;
varying flat vec4 inst;

void vertex() {
	inst = INSTANCE_CUSTOM;
}

void fragment() {
	// UV = roughness/metallic, UV2 = body paint mask/LED mask, instance colour = car paint or LED tint.
	// UV2.x: 1.0 clear-coated paint, 0.75 bare brushed metal (Cybertruck stainless), 0 everything else.
	float is_paint = step(0.5, UV2.x);
	float coat = step(0.9, UV2.x);
	ALBEDO = mix(COLOR.rgb, inst.rgb, is_paint);
	ROUGHNESS = UV.x;
	METALLIC = UV.y;
	CLEARCOAT = 0.75 * coat;
	CLEARCOAT_ROUGHNESS = mix(0.5, 0.14, coat);
	EMISSION = inst.rgb * (step(0.5, UV2.y) * night * 9.0);
}
"

## Set before setup() to draw the lot inside the Hawthorne Fred Meyer block as well.
var include_fred_meyer_hero: bool = false

var _wd: WorldData
var _wx: WeatherLightingController
var _lot_mat: ShaderMaterial
var _prop_mat: ShaderMaterial
var _chunks: Array[MeshInstance3D] = []
var _lots: Array = []
var _cars: Array[Dictionary] = []          # {xf, pos, paint, model}
var _poles: Array[Dictionary] = []         # {xf, pos, tint}
var _walk: Array = []                      # baked walk meshes: {lo, hi, v, i}
var _walk_faces: Array[PackedVector3Array] = []   # the same decoded, filled by a worker thread
var _walk_task: int = -1
var _walk_queue: Array[int] = []           # lots waiting for their collider, one built per frame
var _walk_tm: Array[TriangleMesh] = []
var _car_mm: Array[MultiMeshInstance3D] = []
var _active_car_indices: Array[int] = []   # indices into CAR_NODES present in the loaded GLB (graceful fallback)
var _pole_mm: MultiMeshInstance3D
var _hero_rects: Array[Rect2] = []         # footprints of the V16 heroes that are on disk
var _hero_cars_removed: int = 0
var _hero_poles_removed: int = 0
var _bodies: Dictionary = {}               # key -> StaticBody3D
var _last_cam := Vector3(INF, INF, INF)
var _tick: float = 0.0
var _ready_ok: bool = false


func setup(wd: WorldData, wx: WeatherLightingController = null) -> void:
	if _ready_ok:
		return
	_wd = wd
	_wx = wx
	if not ResourceLoader.exists(LOTS_GLB):
		push_warning("PortlandParkingLots: missing " + LOTS_GLB)
		return
	var packed := load(LOTS_GLB) as PackedScene
	if packed == null:
		return
	var root := packed.instantiate() as Node3D
	var info := _read_info(root)
	if info.is_empty():
		push_warning("PortlandParkingLots: no lot data in " + LOTS_GLB)
		root.free()
		return
	var shader := Shader.new()
	shader.code = PROP_SHADER
	_prop_mat = ShaderMaterial.new()
	_prop_mat.shader = shader
	_mount_lots(root)
	_detect_car_models(root)
	_read_items(info)
	_build_pools(root)
	root.free()
	_ready_ok = true
	_apply_night()
	var s := get_parking_lot_stats()
	print("  PortlandParkingLots: %d lots (%d m2), %d stalls (%d ADA), %d parked cars, %d light poles | %d chunks + %d MultiMeshes | %d hero footprints kept clear (%d cars, %d poles dropped)" % [
		s["lots"], int(s["area_m2"]), s["stalls"], s["ada_stalls"], s["parked_cars"], s["light_poles"], s["lot_draw_calls"], s["multimesh_draw_calls"],
		s["hero_footprints"], s["hero_cars_removed"], s["hero_poles_removed"]])


func _read_info(root: Node) -> Dictionary:
	var n := root.find_child("ParkingLots_Data", true, false)
	if n == null or not n.has_meta("extras"):
		return {}
	var extras: Dictionary = n.get_meta("extras")
	var parsed: Variant = JSON.parse_string(str(extras.get("parking_json", "")))
	return parsed if parsed is Dictionary else {}


func _mount_lots(root: Node3D) -> void:
	for n: Node in root.get_children():
		var src := n as MeshInstance3D
		if src == null or not src.name.begins_with("ParkingLots_"):
			continue
		if src.name == "ParkingLots_FredMeyerHero" and not include_fred_meyer_hero:
			continue
		if _lot_mat == null:
			_lot_mat = _make_lot_material(src.mesh.surface_get_material(0) as BaseMaterial3D)
		var mi := MeshInstance3D.new()
		mi.name = src.name
		mi.mesh = src.mesh
		mi.transform = src.transform
		mi.material_override = _lot_mat
		mi.layers = 1
		mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		mi.visibility_range_end = LOT_VIS_END
		mi.visibility_range_end_margin = 45.0
		mi.lod_bias = 16.0                 # simplified chunks smear the stripes
		add_child(mi)
		_chunks.append(mi)
	if _wx != null and _lot_mat != null:
		_wx.wet_terrain_shaders.append(_lot_mat)
		_lot_mat.set_shader_parameter(&"wetness", _wx.road_wetness)


func _make_lot_material(src: BaseMaterial3D) -> ShaderMaterial:
	var sh := Shader.new()
	sh.code = LOT_SHADER
	var m := ShaderMaterial.new()
	m.resource_name = "ParkingLot_WetAsphalt"
	m.shader = sh
	if src != null:
		m.set_shader_parameter(&"atlas_albedo", src.albedo_texture)
		m.set_shader_parameter(&"atlas_normal", src.normal_texture)
		m.set_shader_parameter(&"atlas_orm", src.roughness_texture)
	return m


func _detect_car_models(root: Node3D) -> void:
	_active_car_indices.clear()
	for i in range(CAR_NODES.size()):
		if root.get_node_or_null(CAR_NODES[i]) is MeshInstance3D:
			_active_car_indices.append(i)
	if _active_car_indices.size() < CAR_NODES.size():
		push_warning("PortlandParkingLots: loaded %d/%d car templates from %s (fallback active)" % [
			_active_car_indices.size(), CAR_NODES.size(), LOTS_GLB])


func _read_items(info: Dictionary) -> void:
	var rng := RandomNumberGenerator.new()
	rng.seed = 1509
	_collect_hero_rects()
	for lot: Dictionary in info["lots"]:
		if include_fred_meyer_hero or int(lot["hero"]) == 0:
			_lots.append(lot)
	var n_models: int = _active_car_indices.size()
	for c: Array in info["cars"]:           # x, y, z, yaw, slope normal x, z, hero[, model node]
		var model: int = -1
		if c.size() > 7:
			model = _active_car_indices.find(CAR_NODES.find(str(c[7])))
		if model < 0 and n_models > 0:
			model = rng.randi() % n_models     # an older GLB, or a model this GLB has no template for
		if model < 0 or (int(c[6]) == 1 and not include_fred_meyer_hero):
			continue
		var node_index: int = _active_car_indices[model]
		var paint: Color = _paint_for(node_index, rng)
		var box: Vector3 = CAR_BOX[node_index]
		var up := Vector3(float(c[4]), 1.0, float(c[5])).normalized()
		var back := Vector3(0.0, 0.0, 1.0).rotated(Vector3.UP, float(c[3]))
		var right := up.cross(back).normalized()
		back = right.cross(up)
		var pos := Vector3(float(c[0]), float(c[1]), float(c[2]))
		var xf := Transform3D(Basis(right, up, back), pos)
		if _car_in_hero(xf, box):
			_hero_cars_removed += 1
			continue
		_cars.append({
			"xf": xf,
			"pos": pos,
			"paint": paint,
			"model": model,
			"box": box,
		})
	for p: Array in info["poles"]:
		if int(p[4]) == 1 and not include_fred_meyer_hero:
			continue
		var pos := Vector3(float(p[0]), float(p[1]), float(p[2]))
		# Mostly newer neutral-white heads, some older warm ones
		var tint := Color(1.0, 0.72, 0.42) if rng.randf() < 0.3 else Color(0.90, 0.95, 1.0)
		if _in_hero(Vector2(pos.x, pos.z), HERO_PAD + POLE_HEAD_REACH):
			_hero_poles_removed += 1
			continue
		_poles.append({"xf": Transform3D(Basis(Vector3.UP, float(p[3])), pos), "pos": pos, "tint": tint})
	_walk = info["walk"]
	_walk_tm.resize(_walk.size())
	_walk_faces.resize(_walk.size())
	_walk_task = WorkerThreadPool.add_task(_decode_walk, false, "Parking lot walk meshes")


func _paint_for(node_index: int, rng: RandomNumberGenerator) -> Color:
	var palette: Array[Color] = PAINTS
	match CAR_NODES[node_index]:
		"ParkedCar_ModelY":
			palette = TESLA_Y_PAINTS
		"ParkedCar_Cybertruck":
			palette = CYBERTRUCK_FINISHES
		"ParkedCar_Cybercab":
			palette = CYBERCAB_PAINTS
	return palette[rng.randi() % palette.size()]


## Footprints of the V16 heroes whose GLB is on disk, as the landmark controller cuts them: `shell_cuts` when a spec
## has that list, else its single `shell_cut`; empty rects are skipped.
func _collect_hero_rects() -> void:
	_hero_rects.clear()
	for spec: Dictionary in PortlandV16HeroLandmarks.HERO_SPECS:
		var glb_path := String(spec.get("glb", ""))
		if glb_path == "" or not ResourceLoader.exists(glb_path):
			continue
		var cuts: Array = []
		if spec.has("shell_cuts"):
			cuts = spec["shell_cuts"]
		elif spec.has("shell_cut"):
			cuts.append(spec["shell_cut"])
		for r in cuts:
			if r is Rect2 and (r as Rect2).has_area():
				_hero_rects.append(r as Rect2)


func _in_hero(p: Vector2, pad: float) -> bool:
	for r: Rect2 in _hero_rects:
		if r.grow(pad).has_point(p):
			return true
	return false


## True when any part of the car's plan box (mirrors included) comes within HERO_PAD of a hero footprint.
func _car_in_hero(xf: Transform3D, box: Vector3) -> bool:
	if _hero_rects.is_empty():
		return false
	var hx: float = box.x * 0.5 + 0.08
	var hz: float = box.z * 0.5
	for sx: float in [-1.0, 0.0, 1.0]:
		for sz: float in [-1.0, -0.6, -0.2, 0.2, 0.6, 1.0]:
			var w: Vector3 = xf * Vector3(hx * sx, 0.0, hz * sz)
			if _in_hero(Vector2(w.x, w.z), HERO_PAD):
				return true
	return false


func _decode_walk() -> void:
	for i in range(_walk.size()):
		_walk_faces[i] = _decode_faces(i)


## Blocks only if something asks for a lot in the first moments after setup().
func _faces_of(i: int) -> PackedVector3Array:
	if _walk_task >= 0:
		WorkerThreadPool.wait_for_task_completion(_walk_task)
		_walk_task = -1
	return _walk_faces[i]


func _exit_tree() -> void:
	if _walk_task >= 0:
		WorkerThreadPool.wait_for_task_completion(_walk_task)
		_walk_task = -1


func _build_pools(root: Node3D) -> void:
	var per_model: Array[int] = []
	per_model.resize(_active_car_indices.size())
	per_model.fill(0)
	for c in _cars:
		per_model[int(c["model"])] += 1
	for i in range(_active_car_indices.size()):
		var pool := _make_pool(root, CAR_NODES[_active_car_indices[i]], per_model[i])
		if pool != null:
			_car_mm.append(pool)
	_pole_mm = _make_pool(root, "LotLightPole", _poles.size())


func _make_pool(root: Node3D, template: String, count: int) -> MultiMeshInstance3D:
	var src := root.get_node_or_null(template) as MeshInstance3D
	if src == null:
		return null
	var mm := MultiMesh.new()
	mm.transform_format = MultiMesh.TRANSFORM_3D
	mm.use_custom_data = true
	mm.mesh = src.mesh
	mm.instance_count = count
	mm.visible_instance_count = 0
	var mmi := MultiMeshInstance3D.new()
	mmi.name = "Lot_" + template
	mmi.multimesh = mm
	mmi.material_override = _prop_mat
	mmi.layers = 1
	mmi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	add_child(mmi)
	return mmi


func _process(delta: float) -> void:
	if not _ready_ok:
		return
	if not _walk_queue.is_empty():
		var w: int = _walk_queue.pop_front()
		if _lot_distance(w, _last_cam) < WALK_RADIUS:
			_add_body(WALK_KEY + w, _make_walk_body(w))
	_tick -= delta
	if _tick > 0.0:
		return
	_tick = 0.2
	_apply_night()
	var cam := get_viewport().get_camera_3d()
	if cam != null:
		refresh_around(cam.global_position)


func _apply_night() -> void:
	var n := clampf(_wx.night_factor, 0.0, 1.0) if _wx != null else 0.0
	_prop_mat.set_shader_parameter(&"night", n)
	if _lot_mat != null:
		_lot_mat.set_shader_parameter(&"night", n)


## Refills the car and pole pools and the colliders for a viewer at `at`. Runs by itself as the camera moves.
func refresh_around(at: Vector3) -> void:
	if not _ready_ok or at.distance_squared_to(_last_cam) < REFRESH_STEP * REFRESH_STEP:
		return
	_last_cam = at
	var used: Array[int] = []
	used.resize(_car_mm.size())
	used.fill(0)
	for c in _cars:
		if at.distance_squared_to(c["pos"]) < CAR_CULL * CAR_CULL:
			var m: int = c["model"]
			if m >= 0 and m < _car_mm.size():
				_car_mm[m].multimesh.set_instance_transform(used[m], c["xf"])
				_car_mm[m].multimesh.set_instance_custom_data(used[m], c["paint"])
				used[m] += 1
	for m in range(_car_mm.size()):
		_finish_pool(_car_mm[m], used[m], at, CAR_CULL)
	if _pole_mm != null:
		var n := 0
		for p in _poles:
			if at.distance_squared_to(p["pos"]) < POLE_CULL * POLE_CULL:
				_pole_mm.multimesh.set_instance_transform(n, p["xf"])
				_pole_mm.multimesh.set_instance_custom_data(n, p["tint"])
				n += 1
		_finish_pool(_pole_mm, n, at, POLE_CULL)
	_stream_bodies(at)


func _finish_pool(mmi: MultiMeshInstance3D, used: int, at: Vector3, reach: float) -> void:
	mmi.multimesh.visible_instance_count = used
	mmi.visible = used > 0
	var half := Vector3.ONE * (reach + 10.0)
	mmi.custom_aabb = AABB(at - half, half * 2.0)


func _stream_bodies(at: Vector3) -> void:
	for key: int in _bodies.keys():
		if _body_distance(key, at) > BODY_FREE_RADIUS:
			(_bodies[key] as StaticBody3D).queue_free()
			_bodies.erase(key)
	var r2 := BODY_RADIUS * BODY_RADIUS
	for i in range(_cars.size()):
		if at.distance_squared_to(_cars[i]["pos"]) < r2 and not _bodies.has(i):
			_add_body(i, _make_car_body(i))
	for i in range(_poles.size()):
		if at.distance_squared_to(_poles[i]["pos"]) < r2 and not _bodies.has(POLE_KEY + i):
			_add_body(POLE_KEY + i, _make_pole_body(i))
	_walk_queue.clear()
	for i in range(_walk.size()):
		if not _bodies.has(WALK_KEY + i) and _lot_distance(i, at) < WALK_RADIUS:
			_walk_queue.append(i)
	_walk_queue.sort_custom(func(a: int, b: int) -> bool: return _lot_distance(a, at) < _lot_distance(b, at))


func _body_distance(key: int, at: Vector3) -> float:
	if key >= WALK_KEY:
		return _lot_distance(key - WALK_KEY, at)
	return at.distance_to(_poles[key - POLE_KEY]["pos"] if key >= POLE_KEY else _cars[key]["pos"])


func _add_body(key: int, b: StaticBody3D) -> void:
	if _bodies.has(key):
		b.free()
		return
	b.name = "ParkingLotBody_%d" % key
	b.collision_mask = 0
	_bodies[key] = b
	add_child(b)


func _make_car_body(i: int) -> StaticBody3D:
	var size: Vector3 = _cars[i]["box"]
	var shape := BoxShape3D.new()
	shape.size = size
	return _solid(shape, _cars[i]["xf"], Vector3(0.0, size.y * 0.5, 0.0), LAYER_VEHICLE)


func _make_pole_body(i: int) -> StaticBody3D:
	var shape := CylinderShape3D.new()
	shape.radius = 0.28
	shape.height = 7.6
	return _solid(shape, _poles[i]["xf"], Vector3(0.0, 3.8, 0.0), LAYER_PROP)


func _make_walk_body(i: int) -> StaticBody3D:
	var shape := ConcavePolygonShape3D.new()
	shape.backface_collision = true
	shape.set_faces(_faces_of(i))
	return _solid(shape, Transform3D.IDENTITY, Vector3.ZERO, LAYER_WALK)


func _solid(shape: Shape3D, xf: Transform3D, offset: Vector3, layer: int) -> StaticBody3D:
	var b := StaticBody3D.new()
	b.transform = xf
	b.collision_layer = layer
	var cs := CollisionShape3D.new()
	cs.shape = shape
	cs.position = offset
	b.add_child(cs)
	return b


func _decode_faces(i: int) -> PackedVector3Array:
	var v := Marshalls.base64_to_raw(_walk[i]["v"]).to_float32_array()
	var idx := Marshalls.base64_to_raw(_walk[i]["i"]).to_int32_array()
	var faces := PackedVector3Array()
	faces.resize(idx.size())
	for k in range(idx.size()):
		var j := idx[k] * 3
		faces[k] = Vector3(v[j], v[j + 1], v[j + 2])
	return faces


func _lot_distance(i: int, at: Vector3) -> float:
	var lo: Array = _walk[i]["lo"]
	var hi: Array = _walk[i]["hi"]
	return Vector2(maxf(maxf(float(lo[0]) - at.x, at.x - float(hi[0])), 0.0), maxf(maxf(float(lo[2]) - at.z, at.z - float(hi[2])), 0.0)).length()


## Height of the lot surface at (gx, gz), or NAN where there is no lot.
func sample_lot_height(gx: float, gz: float) -> float:
	for i in range(_walk.size()):
		if _lot_distance(i, Vector3(gx, 0.0, gz)) > 0.0:
			continue
		if _walk_tm[i] == null:
			_walk_tm[i] = TriangleMesh.new()
			_walk_tm[i].create_from_faces(_faces_of(i))
		var hit := _walk_tm[i].intersect_ray(Vector3(gx, float(_walk[i]["hi"][1]) + 5.0, gz), Vector3.DOWN)
		if not hit.is_empty():
			return (hit["position"] as Vector3).y
	return NAN


func get_parking_lot_stats() -> Dictionary:
	var area := 0.0
	var stalls := 0
	var ada := 0
	for l: Dictionary in _lots:
		area += float(l["area"])
		stalls += int(l["stalls"])
		ada += int(l["ada"])
	var near := 0
	for m in _car_mm:
		near += m.multimesh.visible_instance_count
	var by_model: Dictionary = {}
	for c in _cars:
		var nm: String = CAR_NODES[_active_car_indices[int(c["model"])]]
		by_model[nm] = int(by_model.get(nm, 0)) + 1
	return {
		"lots": _lots.size(), "area_m2": area, "stalls": stalls, "ada_stalls": ada,
		"parked_cars": _cars.size(), "parked_cars_near": near, "light_poles": _poles.size(),
		"light_poles_near": _pole_mm.multimesh.visible_instance_count if _pole_mm != null else 0,
		"lot_draw_calls": _chunks.size(), "multimesh_draw_calls": _car_mm.size() + (1 if _pole_mm != null else 0),
		"active_bodies": _bodies.size(), "fred_meyer_hero": include_fred_meyer_hero,
		"car_templates": _active_car_indices.size(), "parked_cars_by_model": by_model,
		"hero_footprints": _hero_rects.size(), "hero_cars_removed": _hero_cars_removed,
		"hero_poles_removed": _hero_poles_removed,
	}
