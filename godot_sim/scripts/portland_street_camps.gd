class_name PortlandStreetCamps
extends Node3D
## V9 PORTLAND STREET CAMPS: tents, tarps, loaded carts, debris, residents & warming fires at 14 verified sites.
##   - 7 camp props as chunked MultiMeshes (placement + models: scripts/build_v9_portland_camps.py)
##   - Warming-fire VFX per active fire: flame plume, wind-driven smoke column and rising embers
##   - 4 pooled, flickering OmniLights that cross-fade onto the nearest active fires
##
## Usage (after WeatherLightingController is in the tree):
##   var camps := PortlandStreetCamps.new()
##   add_child(camps)
##   camps.setup(world_data, weather_ctrl)

const DATA_PATH: String = "res://data/portland_camps.json"
const ASSET_DIR: String = "res://assets_v4/"

## Engine 9's mirror cameras use cull_mask 1 | 2, so layer value 8 is skipped there and drawn by every main camera.
const PROP_LAYER: int = 1
const VFX_LAYER: int = 8
## Extra tag on the props: firelight renders only these into its shadow maps, not the whole city mesh every frame.
const CASTER_LAYER: int = 1 << 18

const CULL_M: float = 220.0
const CULL_MARGIN: float = 15.0
const CHUNK_M: float = 160.0

## V16 Phase 1C: Solid Layer-5 camp prop colliders & interactive pushable shopping carts!
const COLLIDER_STREAM_IN_M: float = 35.0
const COLLIDER_STREAM_OUT_M: float = 44.0
const COLLIDER_LAYER_5: int = 16
const CART_COLLISION_MASK: int = 1 | 2 | 4 | 8 | 16
const CART_MASS_KG: float = 22.0
const CART_FRICTION: float = 0.22
const CART_LINEAR_DAMP: float = 0.9
const CART_ANGULAR_DAMP: float = 2.0

## Exact GLB AABB fallback dimensions (metres) for headless / unimported mesh safety
const PROP_FALLBACK_AABB: Dictionary = {
	"camp_dome_tent_blue":  AABB(Vector3(-1.10, 0.0, -1.00), Vector3(2.20, 1.25, 2.00)),
	"camp_dome_tent_green": AABB(Vector3(-1.05, 0.0, -0.90), Vector3(2.10, 1.20, 1.80)),
	"camp_tarp_shelter":    AABB(Vector3(-1.40, 0.0, -1.10), Vector3(2.80, 1.45, 2.20)),
	"camp_shopping_cart":   AABB(Vector3(-0.29, 0.0, -0.475), Vector3(0.58, 0.98, 0.95)),
	"camp_trash_pile":      AABB(Vector3(-0.80, 0.0, -0.65), Vector3(1.60, 0.58, 1.30)),
	"camp_fire_ring":       AABB(Vector3(-0.375, 0.0, -0.375), Vector3(0.75, 0.33, 0.75)),
	"camp_seated_person":   AABB(Vector3(-0.324, 0.0, -0.418), Vector3(0.648, 1.08, 0.837)),
}

const FLAME_RANGE_M: float = 170.0
const EMBER_RANGE_M: float = 90.0
const SMOKE_RANGE_M: float = 340.0
const RANGE_HYSTERESIS_M: float = 12.0

const LIGHT_POOL: int = 4
const LIGHT_RANGE_M: float = 95.0
const LIGHT_FADE_START_M: float = 72.0
const LIGHT_FADE_PER_SEC: float = 1.6
const LIGHT_HEIGHT: float = 0.62
const LIGHT_DAY_ENERGY: float = 0.7
const LIGHT_NIGHT_ENERGY: float = 4.0

const COAL_HEIGHT: float = 0.10
const SMOKE_LIFE: float = 8.0
const MPH_TO_MS: float = 0.44704

## [GLB / JSON key, casts directional shadows]
const PROP_SPECS: Array[Array] = [
	["camp_dome_tent_blue", true],
	["camp_dome_tent_green", true],
	["camp_tarp_shelter", true],
	["camp_shopping_cart", true],
	["camp_trash_pile", true],
	["camp_fire_ring", false],
	["camp_seated_person", true],
]

const NOISE_GLSL: String = "
float hash21(vec2 p) {
	p = fract(p * vec2(123.34, 456.21));
	p += dot(p, p + 45.32);
	return fract(p.x * p.y);
}
float vnoise(vec2 p) {
	vec2 i = floor(p);
	vec2 f = fract(p);
	f = f * f * (3.0 - 2.0 * f);
	return mix(mix(hash21(i), hash21(i + vec2(1.0, 0.0)), f.x),
			mix(hash21(i + vec2(0.0, 1.0)), hash21(i + vec2(1.0, 1.0)), f.x), f.y);
}
"

## Upright additive tongues: noise eats each one away from the tip as it ages.
const FLAME_SHADER: String = "
shader_type spatial;
render_mode blend_add, unshaded, cull_disabled, depth_draw_never, shadows_disabled, fog_disabled;
uniform float energy = 2.2;
varying float age;
varying float seed;
" + NOISE_GLSL + "
void vertex() {
	age = INSTANCE_CUSTOM.y;
	seed = float(INSTANCE_ID % 61) * 3.17;
	vec3 centre = MODEL_MATRIX[3].xyz;
	vec3 to_cam = CAMERA_POSITION_WORLD - centre;
	vec3 right = normalize(cross(vec3(0.0, 1.0, 0.0), to_cam + vec3(0.0001, 0.0, 0.0)));
	float s = length(MODEL_MATRIX[1].xyz);
	vec3 world = centre + right * VERTEX.x * s + vec3(0.0, VERTEX.y * s, 0.0);
	VERTEX = (VIEW_MATRIX * vec4(world, 1.0)).xyz;
	MODELVIEW_MATRIX = mat4(1.0);
	NORMAL = vec3(0.0, 0.0, 1.0);
}
void fragment() {
	float h = 1.0 - UV.y;
	float n = vnoise(vec2(UV.x * 3.5 + seed, h * 2.6 - TIME * 2.9 + seed)) * 0.65
			+ vnoise(vec2(UV.x * 8.0 - seed, h * 6.0 - TIME * 4.7)) * 0.35;
	float x = (UV.x - 0.5) * 2.0 + (n - 0.5) * 0.95 * h;
	float width = 0.80 * pow(max(1.0 - h, 0.0), 0.72) * smoothstep(0.0, 0.16, h) + 0.001;
	float body = 1.0 - smoothstep(0.15, 1.0, abs(x) / width);
	body *= smoothstep(0.05, 0.60, n + 0.62 - h * 0.60 - age * 0.55);
	float heat = clamp(body * (1.25 - h * 0.70 - age * 0.45), 0.0, 1.0);
	vec3 col = mix(vec3(0.85, 0.09, 0.008), vec3(1.0, 0.36, 0.045), smoothstep(0.05, 0.50, heat));
	col = mix(col, vec3(1.0, 0.74, 0.28), smoothstep(0.50, 0.95, heat));
	float edge = smoothstep(0.0, 0.05, UV.x) * smoothstep(1.0, 0.95, UV.x) * smoothstep(1.0, 0.93, h);
	ALBEDO = col * energy;
	ALPHA = clamp(body * COLOR.a * edge, 0.0, 1.0);
}
"

## Camera-facing puffs with torn edges. Unlit, so the script feeds it a tint that follows day, night and overcast.
const SMOKE_SHADER: String = "
shader_type spatial;
render_mode blend_mix, unshaded, cull_disabled, depth_draw_never, shadows_disabled;
uniform vec3 smoke_color : source_color = vec3(0.6);
uniform vec3 fire_glow : source_color = vec3(1.0, 0.62, 0.34);
uniform float glow_amount = 0.1;
uniform float density = 1.0;
varying float age;
varying float seed;
" + NOISE_GLSL + "
void vertex() {
	age = INSTANCE_CUSTOM.y;
	seed = float(INSTANCE_ID % 97) * 1.73;
	float a = INSTANCE_CUSTOM.x;
	float s = length(MODEL_MATRIX[1].xyz);
	vec2 q = mat2(vec2(cos(a), sin(a)), vec2(-sin(a), cos(a))) * VERTEX.xy * s;
	VERTEX = (VIEW_MATRIX * vec4(MODEL_MATRIX[3].xyz, 1.0)).xyz + vec3(q, 0.0);
	MODELVIEW_MATRIX = mat4(1.0);
	NORMAL = vec3(0.0, 0.0, 1.0);
}
void fragment() {
	vec2 p = UV * 2.0 - 1.0;
	float n = vnoise(UV * 3.2 + seed) * 0.62 + vnoise(UV * 7.5 - seed + age * 1.5) * 0.38;
	float puff = smoothstep(1.0, 0.10, length(p) + (n - 0.5) * 0.75);
	puff *= smoothstep(1.0, 0.82, length(p));
	vec3 col = smoke_color * (0.80 + 0.40 * n);
	col += fire_glow * glow_amount * (1.0 - smoothstep(0.0, 0.16, age));
	ALBEDO = col;
	ALPHA = clamp(puff * COLOR.a * density, 0.0, 1.0);
}
"

var world_data: WorldData
var weather_ctrl: WeatherLightingController

## One entry per burning fire: {"id", "name", "pos": Vector3 at ground level, "flames", "smoke", "embers"}
var active_fires: Array[Dictionary] = []
var instance_counts: Dictionary = {}
var chunk_nodes: Array[MultiMeshInstance3D] = []

var _lights: Array[OmniLight3D] = []
var _light_fire: PackedInt32Array = PackedInt32Array()       # index into active_fires, -1 = free
var _light_weight: PackedFloat32Array = PackedFloat32Array()
var _light_wanted: PackedByteArray = PackedByteArray()
var _coal_mats: Array[StandardMaterial3D] = []
var _coal_energy: float = 3.0
var _flame_mat: ShaderMaterial
var _smoke_mat: ShaderMaterial
var _ember_mat: StandardMaterial3D
var _flame_pm: ParticleProcessMaterial
var _smoke_pm: ParticleProcessMaterial
var _ember_pm: ParticleProcessMaterial
var _time: float = 0.0
var _tick: float = 0.0
var _collider_tick: float = 0.0
var _is_setup: bool = false

## V16 Phase 1C: Streamed Layer-5 camp prop records & physics roots
class CampColliderRecord:
	var prop: String
	var world_pos: Vector3
	var yaw: float
	var scale_f: float
	var mesh_aabb: AABB
	var mesh: Mesh
	var mmi: MultiMeshInstance3D
	var inst_idx: int = -1
	var is_cart: bool = false
	var static_body: StaticBody3D
	var cart_body: RigidBody3D

var _collider_records: Array[CampColliderRecord] = []
var _active_static_count: int = 0
var _active_cart_count: int = 0
var _collider_root: Node3D
var _cart_phys_mat: PhysicsMaterial


func setup(wd: WorldData, wx: WeatherLightingController) -> void:
	if _is_setup:
		return
	_is_setup = true
	name = "Portland_Street_Camps"
	world_data = wd
	weather_ctrl = wx
	_collider_root = Node3D.new()
	_collider_root.name = "CampColliders_Layer5"
	add_child(_collider_root)
	_cart_phys_mat = PhysicsMaterial.new()
	_cart_phys_mat.friction = CART_FRICTION
	_cart_phys_mat.bounce = 0.04
	var camps := _load_camps()
	if camps.is_empty():
		return
	_build_props(camps)
	_build_fires(camps)
	_build_light_pool()
	_slow_update()
	update_colliders_around(_actor_or_camera_position())
	print("  PortlandStreetCamps V9+1C: %d camps, %d warming fires, %d chunks, %d solid camp collider records (%d pushable carts) %s" % [
		camps.size(), active_fires.size(), chunk_nodes.size(), _collider_records.size(),
		int(instance_counts.get("camp_shopping_cart", 0)), instance_counts])


func _process(delta: float) -> void:
	if not _is_setup:
		return
	_collider_tick += delta
	if _collider_tick >= 0.15:
		_collider_tick = 0.0
		update_colliders_around(_actor_or_camera_position())
	if active_fires.is_empty():
		return
	_time += delta
	_tick += delta
	if _tick >= 0.25:
		_tick = 0.0
		_slow_update()
	_update_lights(delta)


func _physics_process(_delta: float) -> void:
	if _active_cart_count <= 0 or world_data == null:
		return
	# Safety floor guard: prevent a pushed shopping cart from ever tunneling below Layer-1 DEM terrain
	for rec: CampColliderRecord in _collider_records:
		if rec.cart_body == null or not is_instance_valid(rec.cart_body):
			continue
		var p: Vector3 = rec.cart_body.global_position
		var gy: float = world_data.sample_height(p.x, p.z)
		if p.y < gy - 0.35:
			rec.cart_body.global_position = Vector3(p.x, gy + 0.04, p.z)
			rec.cart_body.linear_velocity.y = maxf(rec.cart_body.linear_velocity.y, 0.0)


# ---------------------------------------------------------------------------------------
# DATA & MESH HELPERS
# ---------------------------------------------------------------------------------------
func _load_camps() -> Array:
	if not FileAccess.file_exists(DATA_PATH):
		push_warning("PortlandStreetCamps: missing " + DATA_PATH + " (run scripts/build_v9_portland_camps.py)")
		return []
	var parsed: Variant = JSON.parse_string(FileAccess.get_file_as_string(DATA_PATH))
	if not parsed is Dictionary:
		push_warning("PortlandStreetCamps: invalid JSON in " + DATA_PATH)
		return []
	return (parsed as Dictionary).get("camps", [])


func _load_mesh(prop: String) -> Mesh:
	var path := ASSET_DIR + prop + ".glb"
	if not ResourceLoader.exists(path):
		push_warning("PortlandStreetCamps: missing " + path + " (reimport the project after building assets)")
		return null
	var scene := load(path) as PackedScene
	if scene == null:
		return null
	var root := scene.instantiate()
	var found: Mesh = null
	var stack: Array[Node] = [root]
	while found == null and not stack.is_empty():
		var node: Node = stack.pop_back()
		if node is MeshInstance3D:
			found = (node as MeshInstance3D).mesh
		stack.append_array(node.get_children())
	root.free()
	if found == null:
		return null
	var mesh := found.duplicate() as Mesh
	for s: int in mesh.get_surface_count():
		var src := mesh.surface_get_material(s) as StandardMaterial3D
		if src == null:
			continue
		var mat := src.duplicate() as StandardMaterial3D
		if "tent" in prop or "tarp" in prop:
			# Thin nylon and poly tarp: sun and firelight bleed through to the far side
			mat.backlight_enabled = true
			mat.backlight = Color(0.16, 0.16, 0.16)
		if mat.emission_enabled:
			_coal_energy = mat.emission_energy_multiplier
			_coal_mats.append(mat)
		mesh.surface_set_material(s, mat)
	return mesh


func _camera_position() -> Vector3:
	var cam := get_viewport().get_camera_3d() if is_inside_tree() else null
	return cam.global_position if cam else Vector3.ZERO


func _actor_or_camera_position() -> Vector3:
	var p := get_parent()
	if p != null:
		var eng: Variant = p.get("engine9")
		if eng is Node3D and eng.get("is_driven") == true:
			return (eng as Node3D).global_position
		var pl: Variant = p.get("player")
		if pl is Node3D and is_instance_valid(pl):
			return (pl as Node3D).global_position
	return _camera_position()


# ---------------------------------------------------------------------------------------
# 1. CAMP PROPS + V16 PHASE 1C SOLID LAYER-5 STREAMED COLLIDERS & PUSHABLE CARTS
# ---------------------------------------------------------------------------------------
func _build_props(camps: Array) -> void:
	for spec: Array in PROP_SPECS:
		var prop: String = spec[0]
		var buckets: Dictionary = {}       # Vector2i -> Array of [Transform3D, yaw, sc]
		var count := 0
		for camp: Dictionary in camps:
			for row: Array in (camp["props"] as Dictionary).get(prop, []):
				var yaw := float(row[3])
				var sc := float(row[4])
				var pos := Vector3(float(row[0]), float(row[1]), float(row[2]))
				var xf := Transform3D(Basis(Vector3.UP, yaw).scaled(Vector3(sc, sc, sc)), pos)
				var key := Vector2i(floori(pos.x / CHUNK_M), floori(pos.z / CHUNK_M))
				if not buckets.has(key):
					buckets[key] = []
				(buckets[key] as Array).append([xf, yaw, sc])
				count += 1
		if count == 0:
			continue
		var mesh := _load_mesh(prop)
		var fallback_ab: AABB = PROP_FALLBACK_AABB.get(prop, AABB(Vector3(-0.5, 0.0, -0.5), Vector3(1.0, 1.0, 1.0)))
		var mesh_ab: AABB = mesh.get_aabb() if mesh != null else fallback_ab
		var is_cart := (prop == "camp_shopping_cart")
		for key: Vector2i in buckets:
			var entries: Array = buckets[key]
			var xforms: Array = []
			for e: Array in entries:
				xforms.append(e[0])
			var mmi: MultiMeshInstance3D = null
			if mesh != null:
				mmi = _spawn_chunk("Camp_%s_%d_%d" % [prop, key.x, key.y], mesh, xforms, bool(spec[1]))
			for i: int in entries.size():
				var e: Array = entries[i]
				var xf: Transform3D = e[0]
				var rec := CampColliderRecord.new()
				rec.prop = prop
				rec.world_pos = xf.origin
				rec.yaw = float(e[1])
				rec.scale_f = float(e[2])
				rec.mesh_aabb = mesh_ab
				rec.mesh = mesh
				rec.mmi = mmi
				rec.inst_idx = i
				rec.is_cart = is_cart
				_collider_records.append(rec)
		instance_counts[prop] = count


func _spawn_chunk(chunk_name: String, mesh: Mesh, xforms: Array, cast_shadows: bool) -> MultiMeshInstance3D:
	var bounds := AABB((xforms[0] as Transform3D).origin, Vector3.ZERO)
	for xf: Transform3D in xforms:
		bounds = bounds.expand(xf.origin)
	var origin := bounds.get_center()
	var mm := MultiMesh.new()
	mm.transform_format = MultiMesh.TRANSFORM_3D
	mm.mesh = mesh
	mm.instance_count = xforms.size()
	for i: int in xforms.size():
		var xf: Transform3D = xforms[i]
		mm.set_instance_transform(i, Transform3D(xf.basis, xf.origin - origin))
	var mmi := MultiMeshInstance3D.new()
	mmi.name = chunk_name
	mmi.multimesh = mm
	mmi.position = origin
	mmi.layers = PROP_LAYER | CASTER_LAYER
	# Visibility range is measured to the chunk's centre, so pad it by the chunk radius
	mmi.visibility_range_end = CULL_M + bounds.size.length() * 0.5
	mmi.visibility_range_end_margin = CULL_MARGIN
	mmi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_ON if cast_shadows else GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	add_child(mmi)
	chunk_nodes.append(mmi)
	return mmi


## Streams solid Layer-5 StaticBody3Ds for all camp tents/tarps/trash/fire-rings/residents and
## interactive pushable/rollable RigidBody3Ds for camp shopping carts within 35 m (free beyond 44 m).
func update_colliders_around(actor_pos: Vector3) -> void:
	if _collider_root == null or _collider_records.is_empty():
		return
	var r_in2: float = COLLIDER_STREAM_IN_M * COLLIDER_STREAM_IN_M
	var r_out2: float = COLLIDER_STREAM_OUT_M * COLLIDER_STREAM_OUT_M
	for rec: CampColliderRecord in _collider_records:
		var pos: Vector3 = rec.cart_body.global_position if (rec.cart_body != null and is_instance_valid(rec.cart_body)) else rec.world_pos
		var dx: float = pos.x - actor_pos.x
		var dz: float = pos.z - actor_pos.z
		var d2: float = dx * dx + dz * dz
		if rec.is_cart:
			if rec.cart_body == null and d2 <= r_in2:
				_spawn_cart_body(rec)
			elif rec.cart_body != null and d2 > r_out2:
				_despawn_cart_body(rec)
		else:
			if rec.static_body == null and d2 <= r_in2:
				_spawn_static_camp_body(rec)
			elif rec.static_body != null and d2 > r_out2:
				_despawn_static_camp_body(rec)


func _spawn_static_camp_body(rec: CampColliderRecord) -> void:
	var sb := StaticBody3D.new()
	sb.name = "Solid_%s_%d" % [rec.prop, _active_static_count]
	sb.collision_layer = COLLIDER_LAYER_5
	sb.collision_mask = 0xFFFFF
	sb.transform = Transform3D(Basis(Vector3.UP, rec.yaw), rec.world_pos)
	var cs := CollisionShape3D.new()
	var box := BoxShape3D.new()
	box.size = Vector3(
		maxf(rec.mesh_aabb.size.x * rec.scale_f, 0.28),
		maxf(rec.mesh_aabb.size.y * rec.scale_f, 0.28),
		maxf(rec.mesh_aabb.size.z * rec.scale_f, 0.28),
	)
	cs.shape = box
	cs.position = Vector3(
		rec.mesh_aabb.get_center().x * rec.scale_f,
		rec.mesh_aabb.get_center().y * rec.scale_f,
		rec.mesh_aabb.get_center().z * rec.scale_f,
	)
	sb.add_child(cs)
	_collider_root.add_child(sb)
	rec.static_body = sb
	_active_static_count += 1


func _despawn_static_camp_body(rec: CampColliderRecord) -> void:
	if rec.static_body != null and is_instance_valid(rec.static_body):
		rec.static_body.queue_free()
	rec.static_body = null
	_active_static_count = maxi(0, _active_static_count - 1)


func _spawn_cart_body(rec: CampColliderRecord) -> void:
	var rb := RigidBody3D.new()
	rb.name = "Pushable_CampShoppingCart_%d" % _active_cart_count
	rb.mass = CART_MASS_KG
	rb.continuous_cd = true
	rb.physics_material_override = _cart_phys_mat
	rb.linear_damp = CART_LINEAR_DAMP
	rb.angular_damp = CART_ANGULAR_DAMP
	rb.lock_rotation = false
	rb.center_of_mass_mode = RigidBody3D.CENTER_OF_MASS_MODE_CUSTOM
	rb.center_of_mass = Vector3(0.0, 0.14 * rec.scale_f, 0.0)
	rb.collision_layer = COLLIDER_LAYER_5
	rb.collision_mask = CART_COLLISION_MASK
	rb.set_meta("no_pickup", true)
	rb.set_meta("camp_prop", "camp_shopping_cart")

	var spawn_pos := rec.world_pos
	if world_data != null:
		spawn_pos.y = maxf(spawn_pos.y, world_data.sample_height(spawn_pos.x, spawn_pos.z)) + 0.02
	else:
		spawn_pos.y += 0.02
	rb.transform = Transform3D(Basis(Vector3.UP, rec.yaw), spawn_pos)

	var cs := CollisionShape3D.new()
	var box := BoxShape3D.new()
	box.size = Vector3(
		maxf(rec.mesh_aabb.size.x * rec.scale_f, 0.45),
		maxf(rec.mesh_aabb.size.y * rec.scale_f, 0.75),
		maxf(rec.mesh_aabb.size.z * rec.scale_f, 0.70),
	)
	cs.shape = box
	cs.position = Vector3(
		rec.mesh_aabb.get_center().x * rec.scale_f,
		rec.mesh_aabb.get_center().y * rec.scale_f,
		rec.mesh_aabb.get_center().z * rec.scale_f,
	)
	rb.add_child(cs)

	if rec.mesh != null:
		var mi := MeshInstance3D.new()
		mi.name = "CartMesh"
		mi.mesh = rec.mesh
		mi.scale = Vector3.ONE * rec.scale_f
		mi.layers = PROP_LAYER | CASTER_LAYER
		mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_ON
		rb.add_child(mi)

	# Hide static MultiMesh copy while dynamic RigidBody3D owns the visual + physics
	if rec.mmi != null and rec.mmi.multimesh != null and rec.inst_idx >= 0 and rec.inst_idx < rec.mmi.multimesh.instance_count:
		rec.mmi.multimesh.set_instance_transform(
			rec.inst_idx,
			Transform3D(Basis().scaled(Vector3.ZERO), rec.world_pos - rec.mmi.position)
		)

	_collider_root.add_child(rb)
	rec.cart_body = rb
	_active_cart_count += 1


func _despawn_cart_body(rec: CampColliderRecord) -> void:
	if rec.cart_body != null and is_instance_valid(rec.cart_body):
		var settled_tf: Transform3D = rec.cart_body.global_transform
		rec.world_pos = settled_tf.origin
		rec.yaw = settled_tf.basis.get_euler().y
		if rec.mmi != null and rec.mmi.multimesh != null and rec.inst_idx >= 0 and rec.inst_idx < rec.mmi.multimesh.instance_count:
			var restored_basis := settled_tf.basis.orthonormalized().scaled(Vector3.ONE * rec.scale_f)
			rec.mmi.multimesh.set_instance_transform(
				rec.inst_idx,
				Transform3D(restored_basis, rec.world_pos - rec.mmi.position)
			)
		rec.cart_body.queue_free()
	rec.cart_body = null
	_active_cart_count = maxi(0, _active_cart_count - 1)


func get_collider_stats() -> Dictionary:
	return {
		"total_records": _collider_records.size(),
		"active_static_bodies": _active_static_count,
		"active_cart_bodies": _active_cart_count,
		"stream_in_m": COLLIDER_STREAM_IN_M,
		"stream_out_m": COLLIDER_STREAM_OUT_M,
	}


# ---------------------------------------------------------------------------------------
# 2. WARMING-FIRE PARTICLES
# ---------------------------------------------------------------------------------------
func _build_fires(camps: Array) -> void:
	_build_fire_materials()
	var flame_quad := QuadMesh.new()
	flame_quad.size = Vector2(0.42, 0.66)
	flame_quad.center_offset = Vector3(0.0, 0.27, 0.0)
	flame_quad.material = _flame_mat
	var smoke_quad := QuadMesh.new()
	smoke_quad.size = Vector2.ONE
	smoke_quad.material = _smoke_mat
	var ember_quad := QuadMesh.new()
	ember_quad.size = Vector2(0.016, 0.016)
	ember_quad.material = _ember_mat

	for camp: Dictionary in camps:
		if not bool(camp["has_fire"]):
			continue
		var f: Array = camp["fire"]
		var pos := Vector3(float(f[0]), float(f[1]), float(f[2]))
		var flames := _emitter("Flames", 22, 0.72, _flame_pm, flame_quad, AABB(Vector3(-1.2, -0.2, -1.2), Vector3(2.4, 2.2, 2.4)))
		flames.position = pos + Vector3(0.0, COAL_HEIGHT, 0.0)
		var smoke := _emitter("Smoke", 52, SMOKE_LIFE, _smoke_pm, smoke_quad, AABB(Vector3(-30, -1, -30), Vector3(60, 18, 60)))
		smoke.position = pos + Vector3(0.0, 0.62, 0.0)
		smoke.preprocess = SMOKE_LIFE     # the column is already standing when it comes into range
		var embers := _emitter("Embers", 18, 1.9, _ember_pm, ember_quad, AABB(Vector3(-4, -0.5, -4), Vector3(8, 5, 8)))
		embers.position = pos + Vector3(0.0, COAL_HEIGHT + 0.08, 0.0)
		active_fires.append({"id": String(camp["id"]), "name": String(camp["name"]), "pos": pos,
				"flames": flames, "smoke": smoke, "embers": embers})


func _emitter(kind: String, amount: int, life: float, pm: ParticleProcessMaterial, mesh: Mesh, box: AABB) -> GPUParticles3D:
	var p := GPUParticles3D.new()
	p.name = "CampFire_%s_%d" % [kind, active_fires.size()]
	p.layers = VFX_LAYER
	p.amount = amount
	p.lifetime = life
	p.process_material = pm
	p.draw_pass_1 = mesh
	p.visibility_aabb = box
	p.local_coords = false
	p.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	p.emitting = false
	add_child(p)
	return p


func _build_fire_materials() -> void:
	_flame_mat = _shader_material(FLAME_SHADER)
	_smoke_mat = _shader_material(SMOKE_SHADER)
	_smoke_mat.render_priority = -1          # flames draw over their own smoke
	_ember_mat = StandardMaterial3D.new()
	_ember_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	_ember_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	_ember_mat.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
	_ember_mat.billboard_mode = BaseMaterial3D.BILLBOARD_PARTICLES
	_ember_mat.vertex_color_use_as_albedo = true
	_ember_mat.disable_fog = true
	_ember_mat.albedo_color = Color(2.0, 2.0, 2.0)

	_flame_pm = ParticleProcessMaterial.new()
	_flame_pm.emission_shape = ParticleProcessMaterial.EMISSION_SHAPE_SPHERE
	_flame_pm.emission_sphere_radius = 0.15
	_flame_pm.direction = Vector3.UP
	_flame_pm.spread = 10.0
	_flame_pm.initial_velocity_min = 0.18
	_flame_pm.initial_velocity_max = 0.46
	_flame_pm.scale_min = 0.55
	_flame_pm.scale_max = 1.05
	_flame_pm.scale_curve = _curve([Vector2(0.0, 0.45), Vector2(0.25, 1.0), Vector2(1.0, 0.50)])
	_flame_pm.color_ramp = _ramp([0.0, 0.15, 0.55, 1.0], [Color(1, 1, 1, 0), Color(1, 1, 1, 0.85), Color(1, 1, 1, 0.7), Color(1, 1, 1, 0)])

	_smoke_pm = ParticleProcessMaterial.new()
	_smoke_pm.emission_shape = ParticleProcessMaterial.EMISSION_SHAPE_SPHERE
	_smoke_pm.emission_sphere_radius = 0.10
	_smoke_pm.direction = Vector3.UP
	_smoke_pm.spread = 7.0
	_smoke_pm.initial_velocity_min = 0.85
	_smoke_pm.initial_velocity_max = 1.20
	_smoke_pm.angle_min = -180.0
	_smoke_pm.angle_max = 180.0
	_smoke_pm.angular_velocity_min = -14.0
	_smoke_pm.angular_velocity_max = 14.0
	_smoke_pm.scale_min = 0.80
	_smoke_pm.scale_max = 1.20
	_smoke_pm.scale_curve = _curve([Vector2(0.0, 0.34), Vector2(0.25, 0.95), Vector2(1.0, 3.0)])
	_smoke_pm.color_ramp = _ramp([0.0, 0.07, 0.35, 1.0], [Color(1, 1, 1, 0), Color(1, 1, 1, 0.55), Color(1, 1, 1, 0.46), Color(1, 1, 1, 0)])
	_smoke_pm.turbulence_enabled = true
	_smoke_pm.turbulence_noise_strength = 0.5
	_smoke_pm.turbulence_noise_scale = 2.5
	_smoke_pm.turbulence_influence_min = 0.002      # higher values brake the rise and the column stalls
	_smoke_pm.turbulence_influence_max = 0.008

	_ember_pm = ParticleProcessMaterial.new()
	_ember_pm.emission_shape = ParticleProcessMaterial.EMISSION_SHAPE_SPHERE
	_ember_pm.emission_sphere_radius = 0.16
	_ember_pm.direction = Vector3.UP
	_ember_pm.spread = 16.0
	_ember_pm.initial_velocity_min = 0.7
	_ember_pm.initial_velocity_max = 1.7
	_ember_pm.scale_min = 0.5
	_ember_pm.scale_max = 1.2
	_ember_pm.lifetime_randomness = 0.5
	_ember_pm.color_ramp = _ramp([0.0, 0.35, 0.75, 1.0], [Color(1.0, 0.72, 0.30, 1), Color(1.0, 0.42, 0.08, 1), Color(0.8, 0.14, 0.02, 0.8), Color(0.3, 0.03, 0.0, 0)])
	_ember_pm.turbulence_enabled = true
	_ember_pm.turbulence_noise_strength = 1.6
	_ember_pm.turbulence_noise_scale = 1.6
	_ember_pm.turbulence_influence_min = 0.02
	_ember_pm.turbulence_influence_max = 0.07


func _shader_material(code: String) -> ShaderMaterial:
	var sh := Shader.new()
	sh.code = code
	var mat := ShaderMaterial.new()
	mat.shader = sh
	return mat


func _curve(points: Array[Vector2]) -> CurveTexture:
	var c := Curve.new()
	c.max_value = 4.0
	for p: Vector2 in points:
		c.add_point(p)
	var tex := CurveTexture.new()
	tex.curve = c
	return tex


func _ramp(offsets: PackedFloat32Array, colors: PackedColorArray) -> GradientTexture1D:
	var g := Gradient.new()
	g.offsets = offsets
	g.colors = colors
	var tex := GradientTexture1D.new()
	tex.gradient = g
	return tex


# ---------------------------------------------------------------------------------------
# 3. WEATHER, RANGE & LIGHT POOL
# ---------------------------------------------------------------------------------------
func _slow_update() -> void:
	_apply_weather()
	var cam_pos := _camera_position()
	var near: Array[Vector2] = []            # (distance, fire index)
	for i: int in active_fires.size():
		var fire: Dictionary = active_fires[i]
		var d := cam_pos.distance_to(fire["pos"])
		_set_in_range(fire["flames"], d, FLAME_RANGE_M)
		_set_in_range(fire["embers"], d, EMBER_RANGE_M)
		_set_in_range(fire["smoke"], d, SMOKE_RANGE_M)
		if d < LIGHT_RANGE_M:
			near.append(Vector2(d, i))
	near.sort()
	_assign_lights(near)


func _set_in_range(p: GPUParticles3D, dist: float, limit: float) -> void:
	# Assigning emitting every tick would restart the system; the hysteresis stops flicker at the boundary
	var on := dist < (limit + RANGE_HYSTERESIS_M if p.emitting else limit)
	if p.emitting != on:
		p.emitting = on


func _apply_weather() -> void:
	var night := 0.0
	var overcast := 0.3
	var rain := 0.0
	var blow := Vector3.ZERO
	if weather_ctrl:
		night = weather_ctrl.night_factor
		overcast = weather_ctrl.cloud_cover
		rain = clampf(weather_ctrl.rain_intensity, 0.0, 1.0)
		# wind_dir_deg is where the wind comes FROM (0 = N, 90 = E); +X is east and -Z is north
		var a := deg_to_rad(weather_ctrl.wind_dir_deg + 180.0)
		blow = Vector3(sin(a), 0.0, -cos(a)) * minf(weather_ctrl.wind_speed_mph, 30.0) * MPH_TO_MS
	# Particles keep their launch speed, so wind is a gentle sideways acceleration that bends the column downwind
	_smoke_pm.gravity = blow * 0.11 + Vector3(0.0, 0.015, 0.0)
	_flame_pm.gravity = blow * 0.16 + Vector3(0.0, 0.55, 0.0)
	_ember_pm.gravity = blow * 0.28 + Vector3(0.0, 0.10, 0.0)

	var day_gray := Color(0.61, 0.62, 0.64).lerp(Color(0.46, 0.47, 0.49), overcast)
	_smoke_mat.set_shader_parameter("smoke_color", day_gray.lerp(Color(0.235, 0.24, 0.26), night))
	_smoke_mat.set_shader_parameter("glow_amount", lerpf(0.02, 0.15, night))
	_smoke_mat.set_shader_parameter("density", 1.0 + rain * 0.35)      # wet wood smokes more
	_flame_mat.set_shader_parameter("energy", lerpf(2.6, 1.9, night))


func _build_light_pool() -> void:
	for i: int in mini(LIGHT_POOL, active_fires.size()):
		var l := OmniLight3D.new()
		l.name = "CampFire_Light_%d" % i
		l.light_color = Color(1.0, 0.57, 0.25)
		l.light_energy = 0.0
		l.light_size = 0.12
		l.omni_range = 11.0
		l.omni_attenuation = 1.15
		l.shadow_enabled = true
		l.shadow_caster_mask = CASTER_LAYER
		l.shadow_bias = 0.06
		l.omni_shadow_mode = OmniLight3D.SHADOW_DUAL_PARABOLOID
		# Shadow maps only render close up; farther fires stay lit without them
		l.distance_fade_enabled = true
		l.distance_fade_shadow = 24.0
		l.distance_fade_begin = LIGHT_RANGE_M
		l.distance_fade_length = 8.0
		l.visible = false
		add_child(l)
		_lights.append(l)
		_light_fire.append(-1)
		_light_weight.append(0.0)
		_light_wanted.append(0)


func _assign_lights(near: Array[Vector2]) -> void:
	_light_wanted.fill(0)
	var unlit: Array[int] = []
	for k: int in mini(near.size(), _lights.size()):
		var fire := int(near[k].y)
		var slot := _light_fire.find(fire)
		if slot >= 0:
			_light_wanted[slot] = 1
		else:
			unlit.append(fire)
	# A light only moves once it has faded out completely, so nothing pops
	for fire: int in unlit:
		var slot := _light_fire.find(-1)
		if slot < 0:
			break
		_light_fire[slot] = fire
		_light_wanted[slot] = 1


func _update_lights(delta: float) -> void:
	var night := weather_ctrl.night_factor if weather_ctrl else 0.0
	var base := lerpf(LIGHT_DAY_ENERGY, LIGHT_NIGHT_ENERGY, night)
	var cam_pos := _camera_position()
	for i: int in _lights.size():
		var fire := _light_fire[i]
		if fire < 0:
			continue
		var l := _lights[i]
		_light_weight[i] = move_toward(_light_weight[i], float(_light_wanted[i]), delta * LIGHT_FADE_PER_SEC)
		if _light_weight[i] <= 0.0 and _light_wanted[i] == 0:
			_light_fire[i] = -1
			l.visible = false
			continue
		var pos: Vector3 = active_fires[fire]["pos"]
		var t := _time + float(fire) * 7.31
		var near_fade := 1.0 - smoothstep(LIGHT_FADE_START_M, LIGHT_RANGE_M, cam_pos.distance_to(pos))
		l.visible = true
		l.light_energy = base * _flicker(t) * _light_weight[i] * near_fade
		# The flame's bright spot wanders, which makes the shadows dance
		l.position = pos + Vector3(sin(t * 7.3) * 0.030 + sin(t * 12.7) * 0.015, LIGHT_HEIGHT + sin(t * 9.1) * 0.035, cos(t * 6.1) * 0.030)
	for mat: StandardMaterial3D in _coal_mats:
		mat.emission_energy_multiplier = _coal_energy * lerpf(0.9, 1.1, night) * lerpf(0.75, 1.15, _flicker(_time * 0.35))


func _flicker(t: float) -> float:
	## Incommensurate sines plus an occasional dip: 0.6 .. 1.2, averaging about 1
	var f := 0.95 + 0.10 * sin(t * 8.7) + 0.07 * sin(t * 14.9 + 1.3) + 0.05 * sin(t * 23.3 + 4.1)
	return f - 0.16 * smoothstep(0.80, 1.0, sin(t * 1.9) * sin(t * 3.1 + 0.7))
